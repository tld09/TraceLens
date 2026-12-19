"""Transactional session store. Read large snapshots only at selected coordinates."""

import json
import os
import sqlite3
import time
import uuid
from collections.abc import Iterable, Iterator
from dataclasses import asdict, replace
from pathlib import Path

from .analysis import analyze
from .comparison import compare
from .diagnostics import diagnose, investigate
from .models import Data, Event, Run, Settings
from .snapshots import digest, encode

SCHEMA = """
CREATE TABLE IF NOT EXISTS projects(path TEXT PRIMARY KEY);
CREATE TABLE IF NOT EXISTS sessions(id TEXT PRIMARY KEY, created REAL, project TEXT REFERENCES projects, config TEXT, report TEXT);
CREATE TABLE IF NOT EXISTS runs(s TEXT REFERENCES sessions ON DELETE CASCADE, side TEXT, data TEXT, PRIMARY KEY(s,side));
CREATE TABLE IF NOT EXISTS sources(s TEXT REFERENCES sessions ON DELETE CASCADE, side TEXT,file TEXT, body TEXT, PRIMARY KEY(s,side,file));
CREATE TABLE IF NOT EXISTS snapshots(hash TEXT PRIMARY KEY, body TEXT);
CREATE TABLE IF NOT EXISTS events(s TEXT REFERENCES sessions ON DELETE CASCADE,side TEXT,n INTEGER,kind TEXT,file TEXT,line INTEGER,checkpoint TEXT,meta TEXT,hash TEXT REFERENCES snapshots,delta TEXT,PRIMARY KEY(s,side,n));
CREATE INDEX IF NOT EXISTS location ON events(s,side,file,line);
CREATE INDEX IF NOT EXISTS checkpoints ON events(s,checkpoint);
CREATE TABLE IF NOT EXISTS history(s TEXT REFERENCES sessions ON DELETE CASCADE,side TEXT,n INTEGER,name TEXT);
CREATE INDEX IF NOT EXISTS variable ON history(s,side,name,n);
CREATE TABLE IF NOT EXISTS objects(hash TEXT REFERENCES snapshots ON DELETE CASCADE,id TEXT,type TEXT,PRIMARY KEY(hash,id));
CREATE TABLE IF NOT EXISTS edges(hash TEXT REFERENCES snapshots ON DELETE CASCADE,parent TEXT,label TEXT,child TEXT);
CREATE INDEX IF NOT EXISTS graph ON edges(hash);
CREATE TABLE IF NOT EXISTS alignment(s TEXT REFERENCES sessions ON DELETE CASCADE,n INTEGER,a INTEGER,b INTEGER,violation INTEGER,detail TEXT,PRIMARY KEY(s,n));
CREATE INDEX IF NOT EXISTS divergences ON alignment(s,violation,n);
CREATE INDEX IF NOT EXISTS baseline ON alignment(s,a);
CREATE INDEX IF NOT EXISTS candidate ON alignment(s,b);
PRAGMA user_version=1;
"""


class Store:
    def __init__(self, path: Path, *, stream_handoff: bool = False):
        path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        if os.name == "posix" and str(path) != ":memory:":
            # Restrict new files from creation, without changing an existing user's permissions.
            try:
                fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
            except FileExistsError:
                pass
            else:
                os.close(fd)
        self.db = sqlite3.connect(path, timeout=20, check_same_thread=not stream_handoff)
        self.db.execute("PRAGMA foreign_keys=ON")
        version = self.db.execute("PRAGMA user_version").fetchone()[0]
        if version == 0:
            self.db.executescript("BEGIN;" + SCHEMA + "COMMIT;")
            version = 1
        if version == 1:
            self.db.executescript("""
            BEGIN;
            CREATE INDEX IF NOT EXISTS snapshot_use ON events(hash);
            CREATE INDEX IF NOT EXISTS session_order ON sessions(created DESC);
            CREATE INDEX IF NOT EXISTS calls_by_kind ON events(s,side,kind,n);
            PRAGMA user_version=2;
            COMMIT;""")
        elif version != 2:
            self.db.close()
            raise ValueError(f"Unknown schema {version}")

    def __enter__(self) -> "Store":
        return self

    def __exit__(self, *args: object) -> None:
        self.db.close()

    def create(self, project: str, cfg: Settings) -> str:
        sid = uuid.uuid4().hex[:16]
        self.db.execute("INSERT OR IGNORE INTO projects VALUES(?)", (project,))
        self.db.execute(
            "INSERT INTO sessions VALUES (?,?,?,?,?)",
            (sid, time.time(), project, encode(cfg.model_dump(exclude={"env", "args"})), "{}"),
        )
        return sid

    def snapshot(self, snap: Data) -> str:
        key = digest(snap)
        if self.db.execute(
            "INSERT OR IGNORE INTO snapshots VALUES(?,?)", (key, encode(snap))
        ).rowcount:
            self.db.executemany(
                "INSERT INTO objects VALUES(?,?,?)",
                ((key, k, v["type"]) for k, v in snap["objects"].items()),
            )
            refs = {"": snap["roots"], **{k: v["fields"] for k, v in snap["objects"].items()}}
            self.db.executemany(
                "INSERT INTO edges VALUES(?,?,?,?)",
                (
                    (key, p, n, v["ref"])
                    for p, f in refs.items()
                    for n, v in f.items()
                    if "ref" in v
                ),
            )
        return key

    def ingest(
        self, sid: str, side: str, run: Run, sources: dict[str, str], events: Iterable[Event]
    ) -> None:
        self.db.executemany(
            "INSERT INTO sources VALUES(?,?,?,?)", ((sid, side, k, v) for k, v in sources.items())
        )
        count = 0
        batch = []
        for e, changes in investigate(events):
            count += 1
            if not isinstance(e.snapshot, dict) or not all(
                isinstance(e.snapshot.get(k), dict) for k in ("roots", "objects")
            ):
                raise ValueError("Invalid snapshot")
            if count != e.seq:
                raise ValueError("Invalid event sequence")
            snap = e.snapshot
            key = self.snapshot(snap)
            if snap.get("unknown") and "snapshot" not in run.limited:
                run.limited.append("snapshot")
            if "snapshot" not in run.limited:
                nodes = [*snap["roots"].values(), *snap["objects"].values()]
                for value in snap["objects"].values():
                    nodes.extend(value["fields"].values())
                if any(v.get("unknown") not in (None, "opaque", "redacted") for v in nodes):
                    run.limited.append("snapshot")
            batch.append(
                (
                    sid,
                    side,
                    e.seq,
                    e.kind,
                    e.file,
                    e.line,
                    e.checkpoint,
                    encode(asdict(replace(e, snapshot={}))),
                    key,
                    encode(changes),
                )
            )
            self.db.executemany(
                "INSERT INTO history VALUES(?,?,?,?)", ((sid, side, e.seq, k) for k in changes)
            )
            if len(batch) >= 256:
                self.db.executemany("INSERT INTO events VALUES(?,?,?,?,?,?,?,?,?,?)", batch)
                batch.clear()
        self.db.executemany("INSERT INTO events VALUES(?,?,?,?,?,?,?,?,?,?)", batch)
        run.count = count
        self.db.execute("INSERT INTO runs VALUES(?,?,?)", (sid, side, encode(asdict(run))))

    def event(self, sid: str, side: str, n: int) -> Data:
        row = self.db.execute(
            "SELECT meta,body,delta FROM events JOIN snapshots USING(hash) WHERE s=? AND side=? AND n=?",
            (sid, side, n),
        ).fetchone()
        if not row:
            raise KeyError("Unknown event")
        return {**json.loads(row[0]), "snapshot": json.loads(row[1]), "delta": json.loads(row[2])}

    def events(self, sid: str, side: str) -> Iterator[Event]:
        for meta, snap in self.db.execute(
            "SELECT meta,body FROM events JOIN snapshots USING(hash) WHERE s=? AND side=? ORDER BY n",
            (sid, side),
        ):
            yield Event(**{**json.loads(meta), "snapshot": json.loads(snap)})

    def sources(self, sid: str, side: str) -> dict[str, str]:
        return dict(
            self.db.execute("SELECT file,body FROM sources WHERE s=? AND side=?", (sid, side))
        )

    def summary(self, sid: str) -> Data:
        row = self.db.execute(
            "SELECT created,project,config,report FROM sessions WHERE id=?", (sid,)
        ).fetchone()
        if not row:
            raise KeyError("Unknown session")
        runs = {
            side: json.loads(data)
            for side, data in self.db.execute("SELECT side,data FROM runs WHERE s=?", (sid,))
        }
        return dict(
            id=sid,
            created=row[0],
            project=row[1],
            config=json.loads(row[2]),
            runs=runs,
            **json.loads(row[3]),
        )

    def rows(
        self, sid: str, offset: int = 0, limit: int = 100, only: bool = False
    ) -> Iterator[Data]:
        for n, d in self.db.execute(
            "SELECT n,detail FROM alignment WHERE s=? AND violation>=? ORDER BY n LIMIT ? OFFSET ?",
            (sid, int(only), limit, offset),
        ):
            yield dict(index=n, **json.loads(d))

    def analyze(self, sid: str, cfg: Settings) -> Data:
        started = time.perf_counter()
        summary = self.summary(sid)
        runs = summary["runs"]

        def metadata(side: str) -> list[Event]:
            return [
                Event(**json.loads(m))
                for (m,) in self.db.execute(
                    "SELECT meta FROM events WHERE s=? AND side=? ORDER BY n", (sid, side)
                )
            ]

        def load(side: str, n: int) -> Data:
            return dict(self.event(sid, side, n)["snapshot"])

        def generate() -> Iterator[Data]:
            if "b" not in runs:
                for e in metadata("a"):
                    yield dict(
                        a=e.seq,
                        b=None,
                        method="record",
                        confidence="observed",
                        changes=[],
                        violation=False,
                        checkpoint=e.checkpoint,
                    )
                return
            yield from compare(
                metadata("a"),
                metadata("b"),
                cfg,
                load,
                (analyze(self.sources(sid, "a")), analyze(self.sources(sid, "b"))),
            )
            changes = []
            for key, contract in [
                ("stdout", "stdout"),
                ("stderr", "stderr"),
                ("code", "exit"),
                ("tests", "tests"),
            ]:
                x, y = runs["a"][key], runs["b"][key]
                if key == "stdout" and (cfg.test or cfg.collect):
                    continue
                if x != y:
                    changes.append(
                        dict(
                            kind=contract,
                            path=key,
                            before=x,
                            after=y,
                            contract=contract in cfg.contracts,
                        )
                    )
            if changes:
                yield dict(
                    a=None,
                    b=None,
                    method="outcome",
                    confidence="observed",
                    checkpoint=None,
                    changes=changes,
                    violation=any(d["contract"] for d in changes),
                )

        self.db.executemany(
            "INSERT INTO alignment VALUES(?,?,?,?,?,?)",
            (
                (sid, i, r["a"], r["b"], int(r["violation"]), encode(r))
                for i, r in enumerate(generate())
            ),
        )
        count, violations, first = self.db.execute(
            "SELECT count(*),sum(violation),min(CASE WHEN violation THEN n END) FROM alignment WHERE s=?",
            (sid,),
        ).fetchone()
        diagnosis = diagnose(self.rows(sid, limit=-1)) if violations else {}
        tests_failed = [
            k
            for k, v in runs.get("a", {}).get("tests", {}).items()
            if v == "passed" and runs.get("b", {}).get("tests", {}).get(k) == "failed"
        ]
        report = dict(
            test_regressions=tests_failed,
            total=count,
            violations=violations or 0,
            first=first,
            diagnosis=diagnosis,
            analysis_seconds=time.perf_counter() - started,
            incomplete=any(r["limited"] or r["status"] != "finished" for r in runs.values()),
        )
        self.db.execute("UPDATE sessions SET report=? WHERE id=?", (encode(report), sid))
        self.db.execute(
            "DELETE FROM sessions WHERE id IN (SELECT id FROM sessions ORDER BY created DESC LIMIT -1 OFFSET ?)",
            (cfg.retention,),
        )
        self.gc()
        return {**summary, **report}

    def gc(self) -> None:
        self.db.execute("DELETE FROM snapshots WHERE hash NOT IN (SELECT hash FROM events)")

    def delete(self, sid: str) -> None:
        with self.db:
            self.db.execute("DELETE FROM sessions WHERE id=?", (sid,))
            self.gc()

    def export(self, sid: str) -> Iterator[str]:
        summary = self.summary(sid)
        yield '{"version":1,"summary":' + encode(summary) + ',"data":{'
        for i, side in enumerate(summary["runs"]):
            if i:
                yield ","
            yield encode(side) + ':{"sources":' + encode(self.sources(sid, side)) + ',"events":['
            for j, e in enumerate(self.events(sid, side)):
                yield ("," if j else "") + encode(asdict(e))
            yield "]}"
        yield '},"alignment":['
        for i, r in enumerate(self.rows(sid, limit=-1)):
            yield ("," if i else "") + encode(r)
        yield "]}"

    def restore(self, data: Data) -> Data:
        if type(data.get("version")) is not int or data["version"] != 1:
            raise ValueError("Unsupported export")
        summary = data["summary"]
        sides = set(data["data"])
        if sides not in ({"a"}, {"a", "b"}) or sides != set(summary["runs"]):
            raise ValueError("Invalid run set")
        cfg = Settings.model_validate(summary["config"])
        # Importing evidence must never evict existing local sessions.
        cfg.retention = max(
            cfg.retention, self.db.execute("SELECT COUNT(*) FROM sessions").fetchone()[0] + 1
        )
        with self.db:
            sid = self.create(summary["project"], cfg)
            for side, item in data["data"].items():
                run = Run(**summary["runs"][side])
                if not isinstance(item["events"], list) or len(item["events"]) != run.count:
                    raise ValueError(
                        f"Event count mismatch for run {side}. Export the session again."
                    )
                self.ingest(
                    sid,
                    side,
                    run,
                    item["sources"],
                    (Event(**e) for e in item["events"]),
                )
            return self.analyze(sid, cfg)
