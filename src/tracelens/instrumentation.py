import dis
import inspect
import sys
import threading
import time
import types
from collections import Counter
from collections.abc import Sequence
from dataclasses import asdict
from fnmatch import fnmatchcase
from pathlib import Path
from types import FrameType
from typing import Any, TextIO

from .identity import Identities
from .models import Data, Event, Settings
from .snapshots import Capture, encode


def matches(value: str, patterns: Sequence[str]) -> bool:
    return not patterns or any(fnmatchcase(value, p) for p in patterns)


class Recorder:
    def __init__(self, root: Path, cfg: Settings, stream: TextIO):
        self.root = root
        self.cfg = cfg
        self.stream = stream
        self.ids = Identities(cfg.max_objects)
        self.files: dict[str, str | None] = {}
        self.frames: dict[FrameType, int] = {}
        self.injected: dict[FrameType, int] = {}
        self.lines: dict[int, int] = {}
        self.prior: dict[int, int] = {}
        self.last: dict[int, Data] = {}
        self.counts: Counter[tuple[str, str]] = Counter()
        self.seq = self.total = self.serial = 0
        self.limit = ""
        self.lock = threading.RLock()

    def source(self, f: FrameType) -> str | None:
        filename = f.f_code.co_filename
        if filename not in self.files:
            rel = None
            if not filename.startswith("<"):
                path = Path(filename).resolve()
                if path.is_relative_to(self.root):
                    relative = path.relative_to(self.root)
                    file = relative.as_posix()
                    if (
                        not set(relative.parts) & {"site-packages", ".venv", "venv"}
                        and matches(file, self.cfg.include)
                        and not any(fnmatchcase(file, p) for p in self.cfg.exclude)
                    ):
                        rel = file
            self.files[filename] = rel
        return self.files[filename]

    def accepts(self, f: FrameType) -> bool:
        return bool(
            self.source(f)
            and matches(f.f_code.co_qualname, self.cfg.functions)
            and matches(str(f.f_globals.get("__name__", "")), self.cfg.modules)
            and matches(threading.current_thread().name, self.cfg.threads)
        )

    def stack(self, f: FrameType | None) -> list[str]:
        names: list[str] = []
        while f and len(names) < 64:
            if self.source(f):
                names.append(f.f_code.co_qualname)
            f = f.f_back
        return names[::-1]

    def emit(self, f: FrameType, kind: str, extra: Data, label: str | None = None) -> None:
        with self.lock:
            if self.limit or not matches(kind, self.cfg.events):
                return
            if self.seq >= self.cfg.max_events:
                self.limit = "events"
                return
            if f not in self.frames:
                self.serial += 1
                self.frames[f] = self.serial
            fid = self.frames[f]
            roots = {s.split(".")[0].split("[")[0] for s in self.cfg.watch}
            values = {
                k: v
                for k, v in f.f_locals.items()
                if type(k) is str
                and (
                    k in roots
                    if roots
                    else not k.startswith("__")
                    and type(v) not in (types.ModuleType, types.FunctionType, type)
                )
            }
            for k in self.cfg.globals:
                if k in f.f_globals and k not in values:
                    values[k] = f.f_globals[k]
            if label and extra and not roots:
                values = {}
            values = {**extra, **{k: v for k, v in values.items() if k not in extra}}
            snap = Capture(self.cfg, self.ids).freeze(values)
            if self.cfg.mode == "watch":
                if self.last.get(fid) == snap and kind == "line":
                    return
                self.last[fid] = snap
            name = f.f_code.co_qualname
            occurrence = 0
            if label:
                self.counts[name, label] += 1
                occurrence = self.counts[name, label]
            event = Event(
                self.seq + 1,
                time.monotonic_ns(),
                kind,
                self.source(f) or "",
                f.f_lineno,
                f.f_code.co_name,
                name,
                fid,
                threading.get_ident(),
                self.stack(f),
                self.prior.get(fid) if kind == "checkpoint" else self.lines.get(fid),
                snap,
                label,
                occurrence,
                f.f_lasti if kind == "opcode" else None,
            )
            raw = encode(asdict(event)) + "\n"
            if self.total + len(raw) > self.cfg.max_bytes:
                self.limit = "bytes"
                return
            self.stream.write(raw)
            self.total += len(raw)
            self.seq += 1

    def trace(self, f: FrameType, event: str, arg: Any) -> Any:
        if self.limit:
            return None
        if event == "call":
            if not self.accepts(f):
                return None
            f.f_trace_lines = self.cfg.mode in ("detailed", "watch")
            if self.cfg.opcodes:
                # CPython 3.13 activates opcode tracing on an already traced frame.
                f.f_trace = self.trace
            f.f_trace_opcodes = self.cfg.opcodes
        kind = event
        extra: Data = {}
        if event == "exception":
            # close() and throw() can unwind at the same offset as a suspension.
            if f.f_code.co_flags & (
                inspect.CO_GENERATOR | inspect.CO_COROUTINE | inspect.CO_ASYNC_GENERATOR
            ):
                self.injected[f] = f.f_lasti
            extra["$exception"] = arg[0].__qualname__
            extra["$args"] = vars(BaseException)["args"].__get__(arg[1])
        if event == "return":
            code, offset = f.f_code.co_code, f.f_lasti
            op = dis.opname[code[offset]] if offset >= 0 else ""
            # 3.13 advances to the following RESUME before reporting a yield.
            suspended = op.startswith("YIELD") or (
                op == "RESUME" and offset >= 2 and dis.opname[code[offset - 2]].startswith("YIELD")
            )
            unwinding = self.injected.pop(f, None) == offset
            if suspended and not unwinding:
                kind = "yield"
            elif not op.startswith("RETURN"):
                kind = "unwind"
            if kind != "unwind":
                extra["$" + kind] = arg
        if self.cfg.mode != "checkpoint":
            self.emit(f, kind, extra)
        if event == "line" and self.injected:
            self.injected.pop(f, None)
        if event == "line" and f in self.frames:
            fid = self.frames[f]
            if fid in self.lines:
                self.prior[fid] = self.lines[fid]
            self.lines[fid] = f.f_lineno
        if event == "return" and kind != "yield":
            fid = self.frames.pop(f, 0)
            self.lines.pop(fid, None)
            self.prior.pop(fid, None)
            self.last.pop(fid, None)
        return self.trace

    def __enter__(self) -> "Recorder":
        global active
        if active is not None:
            raise RuntimeError("Nested recording is unsupported")
        self.previous_trace = sys.gettrace()
        self.previous_thread_trace = threading.gettrace()
        active = self
        # CPython 3.12 only enables opcode dispatch if an existing frame requests it.
        if self.cfg.opcodes:
            sys._getframe().f_trace_opcodes = True
        threading.settrace(self.trace)
        sys.settrace(self.trace)
        return self

    def __exit__(self, *args: object) -> None:
        global active
        sys.settrace(self.previous_trace)
        threading.settrace(self.previous_thread_trace)
        active = None


active: Recorder | None = None


def checkpoint(name: str, watch: Data | None = None) -> None:
    frame = inspect.currentframe()
    if active and frame and frame.f_back and active.accepts(frame.f_back):
        if not name or len(name) > 256:
            raise ValueError("Invalid checkpoint name")
        if watch is not None and (
            type(watch) is not dict or any(type(k) is not str for k in watch)
        ):
            raise ValueError("Checkpoint watches must have string keys")
        active.emit(frame.f_back, "checkpoint", watch or {}, name)
    del frame
