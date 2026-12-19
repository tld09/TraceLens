"""Loopback HTTP adapter. Project selection and interpreter stay under CLI control."""

import json
import os
import threading
import time
import uuid
from collections.abc import AsyncIterator, Iterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated, Literal

from fastapi import FastAPI, Header, HTTPException, Query
from fastapi.responses import FileResponse, RedirectResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict
from starlette.middleware.trustedhost import TrustedHostMiddleware

from .analysis import analyze, dependencies
from .comparison import paths
from .execution import ignored, inside
from .models import Data, Settings
from .service import run
from .storage import Store

type Side = Literal["a", "b"]
type Offset = Annotated[int, Query(ge=0)]
type Limit = Annotated[int, Query(ge=1, le=500)]


class Start(BaseModel):
    model_config = ConfigDict(extra="forbid")
    baseline: str
    candidate: str | None = None
    config: Settings = Settings()
    trusted: Literal[True]
    git: bool = False


def project_files(root: Path) -> Iterator[str]:
    for folder, dirs, files in os.walk(root):
        dirs[:] = sorted(set(dirs) - ignored(folder, dirs))
        for name in sorted(files):
            path = Path(folder) / name
            if name.endswith(".py") and not path.is_symlink():
                yield path.relative_to(root).as_posix()


def calls(db: Store, sid: str, side: Side) -> list[Data]:
    nodes: dict[str, Data] = {}
    starts: dict[int, int] = {}
    for (raw,) in db.db.execute(
        "SELECT meta FROM events WHERE s=? AND side=? AND kind IN ('call','return','unwind','yield','exception') ORDER BY n",
        (sid, side),
    ):
        e = json.loads(raw)
        key = " → ".join(e["stack"])
        node = nodes.setdefault(
            key,
            dict(
                id=key,
                parent=" → ".join(e["stack"][:-1]),
                name=e["name"],
                count=0,
                ns=0,
                exceptions=0,
                seq=e["seq"],
            ),
        )
        if e["kind"] == "call":
            starts[e["frame"]] = e["ns"]
            node["count"] += 1
        elif e["kind"] == "exception":
            node["exceptions"] += 1
        elif e["frame"] in starts:
            node["ns"] += e["ns"] - starts.pop(e["frame"])
            if e["kind"] == "return":
                node["return_seq"] = e["seq"]
    for node in list(nodes.values())[:300]:
        if "return_seq" in node:
            snap = db.event(sid, side, node["return_seq"])["snapshot"]
            node["returned"] = snap["roots"].get("$return")
            node["result"] = {
                k: {field: value for field, value in v.items() if field != "ref"}
                for k, v in paths(snap).items()
                if k.startswith("$return")
            }
    return list(nodes.values())


def export_chunks(database: Path, sid: str) -> Iterator[str]:
    # StreamingResponse can call next() on different pool threads. This iterator
    # exclusively owns its connection and advances it serially, never concurrently.
    with Store(database, stream_handoff=True) as db:
        db.db.execute("BEGIN")
        yield from db.export(sid)


def create_app(root: Path, database: Path) -> FastAPI:
    root = root.resolve(strict=True)
    if not root.is_dir():
        raise ValueError("Select a directory")
    jobs: dict[str, Data] = {}
    lock = threading.Lock()
    closing = threading.Event()

    def stop_recorders() -> None:
        with lock:
            closing.set()
            active = [job for job in jobs.values() if not job.get("done")]
            for job in active:
                job["cancel"].set()
        deadline = time.monotonic() + 4
        while any(not job.get("done") for job in active) and time.monotonic() < deadline:
            time.sleep(0.025)

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        closing.clear()
        try:
            yield
        finally:
            stop_recorders()

    # Serve bundled docs only. Default interactive docs load external scripts.
    app = FastAPI(
        title="TraceLens", version="0.1.0", docs_url=None, redoc_url=None, lifespan=lifespan
    )
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost", "[::1]"])
    app.state.stop_recorders = stop_recorders

    def authorize(value: str) -> None:
        if value != "local":
            raise HTTPException(403, "Missing local client header")

    def get_job(key: str) -> Data:
        if key not in jobs:
            raise HTTPException(404, "Unknown job")
        return jobs[key]

    @app.get("/api/project")
    def project(offset: Offset = 0, limit: Limit = 500) -> Data:
        from itertools import islice

        return dict(
            root=str(root),
            files=list(islice(project_files(root), offset, offset + limit)),
            defaults=Settings().model_dump(exclude={"env", "interpreter"}),
        )

    @app.get("/api/git")
    def refs() -> Data:
        from .git import references

        if not (root / ".git").exists():
            raise HTTPException(404, "Select a repository root")
        try:
            return references(root)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc

    @app.post("/api/sessions", status_code=202)
    def start(body: Start, x_tracelens: Annotated[str, Header()]) -> Data:
        authorize(x_tracelens)
        cfg = body.config
        if {"interpreter", "env", "retention"} & cfg.model_fields_set:
            raise HTTPException(403, "CLI-only option")
        try:
            if body.git and (not body.candidate or not (root / ".git").exists()):
                raise ValueError("Select two refs and a repository root")
            targets = (
                [root]
                if body.git
                else [inside(root, p) for p in (body.baseline, body.candidate) if p]
            )
            if not body.baseline or any(
                not t.exists() or t.is_file() and t.suffix != ".py" for t in targets
            ):
                raise ValueError("Select Python files or project directories")
            for t in targets:
                inside(t if t.is_dir() else t.parent, cfg.cwd)
                inside(t if t.is_dir() else t.parent, cfg.entry)
        except (ValueError, OSError) as exc:
            raise HTTPException(422, str(exc)) from exc
        with lock:
            if closing.is_set():
                raise HTTPException(503, "Recorder is shutting down")
            if any(not j.get("done") for j in jobs.values()):
                raise HTTPException(409, "A run is already active")
            key = uuid.uuid4().hex
            cancel = threading.Event()
            state: Data = {"status": "queued", "cancel": cancel}
            jobs[key] = state
            if len(jobs) > 100:
                jobs.pop(next(iter(jobs)))

        def worker() -> None:
            try:
                with Store(database) as db:
                    r = run(
                        db,
                        targets,
                        cfg,
                        cancel,
                        lambda step: state.update(status=step),
                        repo=root if body.git else None,
                        refs=(body.baseline, body.candidate or "") if body.git else None,
                    )
                    state.update(status="cancelled" if cancel.is_set() else "complete", id=r["id"])
            except Exception as exc:
                state.update(status="error", error=str(exc))
            finally:
                state.update(done=True)

        threading.Thread(target=worker, daemon=True).start()
        return dict(job=key)

    @app.get("/api/jobs/{key}")
    def status(key: str) -> Data:
        return {k: v for k, v in get_job(key).copy().items() if k != "cancel"}

    @app.post("/api/jobs/{key}/cancel")
    def cancel(key: str, x_tracelens: Annotated[str, Header()]) -> Data:
        authorize(x_tracelens)
        get_job(key)["cancel"].set()
        return status(key)

    @app.get("/api/jobs/{key}/stream")
    def stream(key: str) -> StreamingResponse:
        get_job(key)

        def messages() -> Iterator[str]:
            while True:
                data = status(key)
                yield "data: " + json.dumps(data) + "\n\n"
                if data.get("done"):
                    break
                time.sleep(0.25)

        return StreamingResponse(messages(), media_type="text/event-stream")

    @app.get("/api/sessions")
    def sessions(offset: Offset = 0, limit: Limit = 100) -> list[Data]:
        with Store(database) as db:
            return [
                dict(
                    id=i,
                    created=t,
                    project=p,
                    baseline=a,
                    candidate=b,
                    failed=bool(failed),
                    incomplete=bool(incomplete),
                    violations=violations,
                )
                for i, t, p, a, b, failed, incomplete, violations in db.db.execute(
                    """SELECT id, created, project, json_extract(a.data,'$.target'),
                              json_extract(b.data,'$.target'),
                              json_extract(a.data,'$.code') OR json_extract(b.data,'$.code'),
                              json_extract(report,'$.incomplete'), json_extract(report,'$.violations')
                       FROM sessions
                       JOIN runs a ON a.s=id AND a.side='a'
                       LEFT JOIN runs b ON b.s=id AND b.side='b'
                       ORDER BY created DESC LIMIT ? OFFSET ?""",
                    (limit, offset),
                )
            ]

    base = "/api/sessions/{sid}"

    @app.get(base)
    def summary(sid: str) -> Data:
        with Store(database) as db:
            try:
                data = db.summary(sid)
                sources = {side: db.sources(sid, side) for side in data["runs"]}
                data["files"] = {side: list(files) for side, files in sources.items()}
                data["changed"] = sorted(
                    k
                    for k in set(sources["a"]) | set(sources.get("b", {}))
                    if "b" in sources and sources["a"].get(k) != sources["b"].get(k)
                )
                return data
            except KeyError as exc:
                raise HTTPException(404, "Unknown session") from exc

    @app.get(base + "/divergence")
    def adjacent(sid: str, index: int, direction: Literal["next", "previous"]) -> Data:
        clause = "n>? ORDER BY n" if direction == "next" else "n<? ORDER BY n DESC"
        with Store(database) as db:
            row = db.db.execute(
                "SELECT n FROM alignment WHERE s=? AND violation=1 AND " + clause + " LIMIT 1",
                (sid, index),
            ).fetchone()
            return dict(index=row[0] if row else None)

    @app.get(base + "/timeline")
    def timeline(
        sid: str, offset: Offset = 0, limit: Limit = 100, only: bool = False
    ) -> list[Data]:
        with Store(database) as db:
            rows = list(db.rows(sid, offset, limit, only))
            for row in rows:
                for side in ("a", "b"):
                    if n := row[side]:
                        meta, delta = db.db.execute(
                            "SELECT meta,delta FROM events WHERE s=? AND side=? AND n=?",
                            (sid, side, n),
                        ).fetchone()
                        e = json.loads(meta)
                        row[side + "Meta"] = {
                            k: e[k] for k in ("name", "kind", "file", "line", "seq")
                        }
                        row[side + "Meta"]["changed"] = list(json.loads(delta))
            return rows

    @app.get(base + "/event/{side}/{n}")
    def event(sid: str, side: Side, n: int) -> Data:
        with Store(database) as db:
            try:
                e = db.event(sid, side, n)
            except KeyError as exc:
                raise HTTPException(404, "Unknown event") from exc
            info = analyze(db.sources(sid, side)).get((e["file"], e["previous"]), {})
            e["dependencies"] = dependencies(info, e["delta"], e["kind"])
            e["index"] = db.db.execute(
                "SELECT n FROM alignment WHERE s=? AND " + side + "=?", (sid, n)
            ).fetchone()[0]
            return e

    @app.get(base + "/history/{side}")
    def history(
        sid: str, side: Side, name: str, offset: Offset = 0, limit: Limit = 100
    ) -> list[Data]:
        with Store(database) as db:
            return [
                dict(seq=n, change=json.loads(d)[name], file=file, line=line)
                for n, d, file, line in db.db.execute(
                    "SELECT n,delta,file,line FROM history JOIN events USING(s,side,n) WHERE s=? AND side=? AND name=? ORDER BY n LIMIT ? OFFSET ?",
                    (sid, side, name, limit, offset),
                )
            ]

    @app.get(base + "/source/{side}")
    def source(sid: str, side: Side, file: str) -> Data:
        with Store(database) as db:
            row = db.db.execute(
                "SELECT body FROM sources WHERE s=? AND side=? AND file=?", (sid, side, file)
            ).fetchone()
            if not row:
                raise HTTPException(404, "Source not archived")
            return dict(text=row[0])

    @app.get(base + "/graph/{side}/{n}")
    def graph(sid: str, side: Side, n: int) -> Data:
        return dict(event(sid, side, n)["snapshot"])

    @app.get(base + "/calls/{side}")
    def call_graph(sid: str, side: Side, offset: Offset = 0, limit: Limit = 300) -> list[Data]:
        with Store(database) as db:
            return calls(db, sid, side)[offset : offset + limit]

    @app.get(base + "/export")
    def export(sid: str) -> StreamingResponse:
        summary(sid)

        return StreamingResponse(
            export_chunks(database, sid),
            media_type="application/json",
            headers={"Content-Disposition": "attachment; filename=tracelens.json"},
        )

    dist = Path(__file__).resolve().parent / "static"
    if not dist.is_dir():
        dist = Path(__file__).resolve().parents[2] / "frontend" / "dist"

    @app.get("/docs", include_in_schema=False)
    @app.get("/redoc", include_in_schema=False)
    def documentation() -> Response:
        page = dist / "docs.html"
        return FileResponse(page) if page.is_file() else RedirectResponse("/openapi.json")

    if dist.is_dir():
        app.mount("/", StaticFiles(directory=dist, html=True), name="workspace")
    return app
