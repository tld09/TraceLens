"""Measure separate child runs and parent analysis. Includes interpreter startup."""

import json
import platform
import statistics
import subprocess
import sys
import tempfile
import time
import tracemalloc
from pathlib import Path

from tracelens.alignment import align
from tracelens.analysis import analyze
from tracelens.models import Settings
from tracelens.service import run
from tracelens.storage import Store


def main() -> None:
    target = Path(__file__).parent.resolve() / "workload" / "main.py"
    plain = []
    for _ in range(5):
        start = time.perf_counter()
        out = subprocess.check_output([sys.executable, "-B", str(target)], text=True)
        plain.append(time.perf_counter() - start)
    baseline = statistics.median(plain)
    print(
        json.dumps(
            dict(
                system=platform.platform(),
                python=platform.python_version(),
                untraced_seconds=baseline,
            )
        )
    )
    for mode in ("checkpoint", "function", "watch", "detailed"):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "history.sqlite"
            cfg = Settings.model_validate(dict(mode=mode, watch=["result"]))
            with Store(path) as db:
                tracemalloc.start()
                report = run(db, [target, target], cfg)
                _, peak = tracemalloc.get_traced_memory()
                tracemalloc.stop()
                assert not report["incomplete"] and not report["violations"]
                runs = report["runs"]
                assert all(
                    r["stdout"].strip() == out.strip() and r["code"] == 0 for r in runs.values()
                )
                seconds = statistics.mean(r["duration"] for r in runs.values())
                count = runs["a"]["count"]
                distinct = db.db.execute("SELECT COUNT(*) FROM snapshots").fetchone()[0]
                sid = report["id"]
                a, b = (list(db.events(sid, s)) for s in "ab")
                sources = analyze(db.sources(sid, "a"))
                start = time.perf_counter()
                pairs = sum(1 for _ in align(a, b, cfg.window, (sources, sources)))
                alignment = time.perf_counter() - start
                assert pairs == len(a) == len(b)
                print(
                    json.dumps(
                        dict(
                            mode=mode,
                            events=count,
                            seconds=round(seconds, 4),
                            relative=round(seconds / baseline, 2),
                            events_per_second=round(count / seconds),
                            parent_peak_bytes=peak,
                            db_bytes=path.stat().st_size,
                            unique_snapshots=distinct,
                            dedup_percent=round(100 * (1 - distinct / (2 * count)), 1),
                            alignment_ms=round(alignment * 1000, 3),
                        )
                    )
                )


if __name__ == "__main__":
    main()
