import json
import os
import shutil
import signal
import subprocess
import sys
import threading
import time
import tokenize
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import BinaryIO

from .models import Event, Run, Settings


def inside(root: Path, path: str) -> Path:
    target = (root / path).resolve()
    if not target.is_relative_to(root):
        raise ValueError(f"Outside selected directory: {path}")
    return target


def ignored(folder: str, names: list[str]) -> set[str]:
    exclude = {
        ".git",
        ".venv",
        "venv",
        "node_modules",
        ".tools",
        ".pnpm-store",
        ".tracelens",
        "__pycache__",
        ".mypy_cache",
        ".pytest_cache",
        ".ruff_cache",
        ".hypothesis",
    }
    return {
        n
        for n in names
        if n in exclude or (Path(folder) / n).is_symlink() or (Path(folder) / n).is_junction()
    }


def stop(p: subprocess.Popen[bytes]) -> None:
    if sys.platform == "win32":
        try:
            subprocess.run(
                ["taskkill", "/PID", str(p.pid), "/T", "/F"],
                stdin=subprocess.DEVNULL,
                capture_output=True,
                creationflags=subprocess.CREATE_NO_WINDOW,
                timeout=5,
            )
        finally:
            if p.poll() is None:
                p.kill()
    else:
        try:
            os.killpg(p.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass


def drain(stream: BinaryIO, buffer: bytearray, size: int) -> None:
    with stream:
        while part := stream.read(8192):
            buffer.extend(part[: max(0, size + 1 - len(buffer))])


@dataclass
class Recording:
    run: Run
    path: Path
    root: Path
    sources: dict[str, str]

    def events(self) -> Iterator[Event]:
        if self.path.exists():
            with self.path.open(encoding="ascii") as stream:
                for line in stream:
                    if line.endswith("\n"):
                        yield Event(**json.loads(line))


def execute(
    target: Path, cfg: Settings, folder: Path, cancel: threading.Event | None = None
) -> Recording:
    target = target.resolve(strict=True)
    if not target.is_dir() and target.suffix not in (".py", ".pyw"):
        raise ValueError("Select a Python script or project directory")
    source = target if target.is_dir() else target.parent
    root = folder / "project"
    if root.resolve().is_relative_to(source):
        raise ValueError("Select a project below the temporary directory or outside it")
    shutil.copytree(source, root, ignore=ignored)
    entry = inside(root, cfg.entry if target.is_dir() else target.name)
    if cfg.test or cfg.collect:
        selection = (cfg.test or ".").split("::")[0]
        if selection.startswith("-"):
            raise ValueError("A pytest selection must be a path")
        if selection:
            entry = inside(root, selection)
        if not entry.exists():
            raise ValueError(f"Unknown test selection: {selection}")
    elif not entry.is_file():
        raise ValueError(f"Missing entry point: {entry.name}")
    sources: dict[str, str] = {}
    budget = 8_000_000
    for path in [entry, *root.rglob("*.py")]:
        if not path.is_file() or path.stat().st_size > min(budget, 1_000_000):
            continue
        name = path.relative_to(root).as_posix()
        if name in sources:
            continue
        try:
            with tokenize.open(path) as source_file:
                sources[name] = source_file.read()
            budget -= path.stat().st_size
        except (UnicodeError, SyntaxError):
            continue
    cwd = inside(root, cfg.cwd)
    channel = folder / "trace.ndjson"
    env = {
        k: v
        for k, v in os.environ.items()
        if k.upper()
        in {
            "PATH",
            "SYSTEMROOT",
            "WINDIR",
            "TEMP",
            "TMP",
            "LANG",
            "LC_ALL",
            "COMSPEC",
            "PATHEXT",
            "SYSTEMDRIVE",
        }
    }
    env.update(cfg.env)
    env.update(
        PYTHONHASHSEED=str(cfg.seed),
        PYTHONIOENCODING="utf-8",
        PYTHONNOUSERSITE="1",
        PYTEST_DISABLE_PLUGIN_AUTOLOAD="1",
    )
    bootstrap = (
        "import sys; sys.path.insert(0,sys.argv.pop(1)); from tracelens.worker import main; main()"
    )
    command = [
        cfg.interpreter,
        "-B",
        "-P",
        "-u",
        "-c",
        bootstrap,
        str(Path(__file__).resolve().parents[1]),
        str(root),
        str(entry),
        str(channel),
    ]
    start = time.monotonic()
    status = "finished"
    buffers = [bytearray(), bytearray()]
    with subprocess.Popen(
        command,
        cwd=cwd,
        env=env,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        start_new_session=os.name != "nt",
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    ) as p:
        assert p.stdin and p.stdout and p.stderr
        readers = [
            threading.Thread(target=drain, args=(s, b, cfg.max_output), daemon=True)
            for s, b in zip((p.stdout, p.stderr), buffers, strict=True)
        ]
        for t in readers:
            t.start()
        try:
            with p.stdin:
                p.stdin.write(cfg.model_dump_json().encode() + b"\n")
            while p.poll() is None:
                if cancel and cancel.is_set() or time.monotonic() - start > cfg.timeout:
                    status = "cancelled" if cancel and cancel.is_set() else "timeout"
                    stop(p)
                    break
                time.sleep(0.01)
            p.wait()
        finally:
            if p.poll() is None:
                stop(p)
            for t in readers:
                t.join(1)
    elapsed = time.monotonic() - start
    meta = channel.with_suffix(".json")
    info = json.loads(meta.read_text(encoding="utf8")) if meta.exists() else {}
    if (
        not info or (cfg.test or cfg.collect) and p.returncode not in (0, 1)
    ) and status == "finished":
        status = "incomplete"
    limited = [info["limit"]] if info.get("limit") else []
    for name, b in zip(("stdout", "stderr"), buffers, strict=True):
        if len(b) > cfg.max_output:
            limited.append(name)
    out, err = (b[: cfg.max_output].decode("utf8", "replace") for b in buffers)
    return Recording(
        Run(
            str(target),
            p.returncode,
            elapsed,
            out,
            err,
            status,
            info.get("count", 0),
            limited,
            info.get("tests", {}),
        ),
        channel,
        root,
        sources,
    )
