import json
import random
import runpy
import sys
from pathlib import Path

from .instrumentation import Recorder
from .models import Settings


def main() -> None:
    root, entry, channel = map(Path, sys.argv[1:4])
    cfg = Settings.model_validate_json(sys.stdin.readline())
    random.seed(cfg.seed)
    sys.path.insert(0, str(entry.parent if entry.is_file() else root))
    sys.path.insert(1, str(root))
    sys.argv = [str(entry), *cfg.args]
    with channel.open("w", encoding="ascii", newline="", buffering=1) as stream:
        results: dict[str, str] = {}
        recorder = Recorder(root, cfg, stream)
        try:
            with recorder:
                if cfg.test or cfg.collect:
                    from .pytest_runner import invoke

                    raise SystemExit(invoke(root, entry, cfg, results))
                runpy.run_path(str(entry), run_name="__main__")
        finally:
            channel.with_suffix(".json").write_text(
                json.dumps({"limit": recorder.limit, "count": recorder.seq, "tests": results}),
                encoding="utf8",
            )


if __name__ == "__main__":
    main()
