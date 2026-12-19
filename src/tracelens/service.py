import tempfile
import threading
from collections.abc import Callable
from pathlib import Path

from .execution import execute
from .models import Data, Run, Settings
from .storage import Store


def run(
    store: Store,
    targets: list[Path],
    cfg: Settings,
    cancel: threading.Event | None = None,
    progress: Callable[[str], None] | None = None,
    repo: Path | None = None,
    refs: tuple[str, str] | None = None,
) -> Data:
    with tempfile.TemporaryDirectory() as temp:
        # Windows TEMP can use an 8.3 alias while resolved entries use long names.
        workspace = Path(temp).resolve()
        labels: dict[Path, str] = {}
        if repo and refs:
            from .git import materialize

            targets = []
            for side, ref in zip("ab", refs, strict=True):
                project, label = materialize(repo, ref, workspace / ("git-" + side))
                labels[project] = label
                targets.append(project)
        recordings = {}
        for side, path in zip("ab", targets, strict=False):
            if progress:
                progress("baseline" if side == "a" else "candidate")
            recording = execute(path, cfg, workspace / side, cancel)
            if path in labels:
                recording.run.target = labels[path]
            recordings[side] = recording
            if cancel and cancel.is_set():
                break
        if progress:
            progress("analyzing")
        with store.db:
            sid = store.create(
                str(repo or (targets[0] if targets[0].is_dir() else targets[0].resolve().parent)),
                cfg,
            )
            for side, rec in recordings.items():
                store.ingest(sid, side, rec.run, rec.sources, rec.events())
            return store.analyze(sid, cfg)


def replay(store: Store, left: str, right: str, cfg: Settings) -> Data:
    with store.db:
        sid = store.create(store.summary(left)["project"], cfg)
        for side, key in zip("ab", (left, right), strict=True):
            runs = store.summary(key)["runs"]
            original = "b" if "b" in runs else "a"
            store.ingest(
                sid,
                side,
                Run(**runs[original]),
                store.sources(key, original),
                store.events(key, original),
            )
        return store.analyze(sid, cfg)
