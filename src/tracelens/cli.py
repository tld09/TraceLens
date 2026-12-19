import argparse
import json
import sqlite3
import subprocess
import sys
import tomllib
from pathlib import Path

from .models import Data, Settings
from .service import replay, run
from .snapshots import encode
from .storage import Store


def parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="tracelens",
        description="Execute trusted Python code only. Child processes are not sandboxes.",
    )
    p.add_argument("--db", type=Path, help="History database (default ~/.tracelens/history.sqlite)")
    subs = p.add_subparsers(dest="command", required=True)
    for name in (
        "record",
        "collect",
        "compare-git",
        "test-compare",
        "compare",
        "compare-sessions",
        "inspect",
        "explain",
        "export",
        "import",
        "delete",
    ):
        sub = subs.add_parser(
            name,
            description=(
                "Import trusted reports only. The entire JSON file is loaded into memory."
                if name == "import"
                else "Exports include source, output and local paths. Review for secrets before sharing."
                if name == "export"
                else p.description
            ),
        )
        if name == "test-compare":
            sub.add_argument("--baseline", dest="target", required=True)
            sub.add_argument("--candidate", required=True)
        else:
            sub.add_argument("target")
        if name in ("test-compare", "compare-git"):
            sub.add_argument("--repo", type=Path, default=Path.cwd())
        if name in ("compare", "compare-sessions", "compare-git"):
            sub.add_argument("candidate")
        if name in (
            "record",
            "compare",
            "compare-sessions",
            "test-compare",
            "compare-git",
            "collect",
        ):
            sub.add_argument("--test", required=name == "test-compare")
            sub.add_argument("--config", type=Path)
            sub.add_argument("--env", action="append")
            for key in (
                "watch",
                "include",
                "exclude",
                "functions",
                "threads",
                "globals",
                "modules",
                "events",
                "args",
                "redact",
                "ignore",
                "contracts",
            ):
                sub.add_argument("--" + key, action="append")
            for key in ("mode", "entry", "cwd", "interpreter"):
                sub.add_argument("--" + key)
            for key in (
                "max-events",
                "max-bytes",
                "max-output",
                "snapshot-bytes",
                "seed",
                "window",
                "retention",
            ):
                sub.add_argument("--" + key, type=int)
            for key in ("timeout", "tolerance"):
                sub.add_argument("--" + key, type=float)
            sub.add_argument("--opcodes", action="store_true", default=None)
            sub.add_argument("--ci", action="store_true")
        if name == "inspect":
            sub.add_argument("--event", type=int)
            sub.add_argument("--side", choices=["a", "b"], default="a")
            sub.add_argument("--index", type=int)
        sub.add_argument("--json", action="store_true")
        if name == "export":
            sub.add_argument("--format", choices=["json"], default="json")
        if name == "import":
            sub.add_argument(
                "--max-import-mib", type=int, default=64, help="File limit in MiB (default 64)"
            )
    refs = subs.add_parser("refs")
    refs.add_argument("--repo", type=Path, default=Path.cwd())
    serve = subs.add_parser("serve")
    project = serve.add_mutually_exclusive_group()
    project.add_argument("--root", type=Path, default=Path.cwd())
    project.add_argument(
        "--demo", action="store_true", help="Use bundled examples and separate demo history"
    )
    serve.add_argument("--port", type=int, default=8765)
    return p


def describe(report: Data) -> None:
    print("Session", report["id"])
    for side, r in report["runs"].items():
        print(
            f"  {side}  {r['target']}  {r['status']}  exit {r['code']}  {r['count']} events  {r['duration']:.3f}s"
        )
        for name, value in r["tests"].items():
            print("  ", name, value)
        if r["limited"]:
            print("  Limits reached", r["limited"])
        if r["stderr"]:
            print(r["stderr"][-800:])
    if report.get("test_regressions"):
        print("Verified test regressions", ", ".join(report["test_regressions"]))
    if report["incomplete"]:
        print("Incomplete observations. Conclusions are limited.")
    if d := report["diagnosis"]:
        location = d.get("checkpoint") or (
            f"candidate event #{d['event']}"
            if d.get("event")
            else f"baseline event #{d['baseline']}"
            if d.get("baseline")
            else "process outcome"
        )
        print(f"First observed contract difference at index {report['first']} ({location})")
        print(d["category"], "(" + d["confidence"] + ")", d["explanation"])
        for item in d["evidence"]:
            print("  Evidence", encode(item))
        if d.get("line"):
            print("Possible writer", d.get("file"), d["line"], d.get("statement", ""))
        print(d["limitation"])
    elif len(report["runs"]) == 2 and not report["incomplete"]:
        print("No observed contract differences.")


def dispatch(args: argparse.Namespace, store: Store) -> int:
    cmd = args.command
    if cmd == "refs":
        from .git import references

        print(encode(references(args.repo)))
        return 0
    if cmd == "serve":
        import uvicorn

        from .api import create_app

        if not 0 <= args.port <= 65535:
            raise ValueError("Choose a port from 0 to 65535. Use 0 for automatic selection.")
        if args.demo:
            package = Path(__file__).resolve().parent
            args.root = package / "examples"
            if not args.root.is_dir() and (package.parents[1] / "pyproject.toml").is_file():
                args.root = package.parents[1] / "examples"
            if not (args.root / "checkout/baseline.py").is_file():
                raise ValueError("Examples missing. Install the packaged TraceLens wheel.")
        uvicorn.run(create_app(args.root, args.db), host="127.0.0.1", port=args.port)
        return 0
    if cmd == "export":
        print(
            "Export includes source, output and paths. Review for secrets before sharing.",
            file=sys.stderr,
        )
        for chunk in store.export(args.target):
            sys.stdout.write(chunk)
        return 0
    if cmd == "delete":
        store.delete(args.target)
        return 0
    if cmd == "inspect" and args.event:
        print(encode(store.event(args.target, args.side, args.event)))
        return 0
    if cmd == "inspect" and args.index is not None:
        print(encode(list(store.rows(args.target, args.index, 1))))
        return 0
    if cmd in ("inspect", "explain"):
        result = store.summary(args.target)
    elif cmd == "import":
        print("Import trusted reports only. Reading the entire file into memory.", file=sys.stderr)
        path = Path(args.target)
        if not path.is_file() or not 1 <= args.max_import_mib <= sys.maxsize // (1 << 20):
            raise ValueError("Choose a regular file and a positive --max-import-mib limit.")
        limit = args.max_import_mib << 20
        with path.open("rb") as stream:
            raw = stream.read(limit + 1)
        if len(raw) > limit:
            raise ValueError(
                f"Report exceeds {args.max_import_mib} MiB. Increase --max-import-mib only for trusted files."
            )
        try:
            result = store.restore(json.loads(raw.decode("utf-8-sig")))
        except json.JSONDecodeError as err:
            raise ValueError(
                f"Invalid report structure. Check JSON at line {err.lineno}, column {err.colno}."
            ) from err
        except (
            KeyError,
            AttributeError,
            IndexError,
            TypeError,
            RecursionError,
            OverflowError,
        ) as err:
            raise ValueError(
                "Invalid report structure. Export the original session again."
            ) from err
    else:
        params = tomllib.loads(args.config.read_text(encoding="utf8")) if args.config else {}
        if not isinstance(params, dict):
            raise ValueError("Expected configuration table")
        if args.env:
            args.env = dict(item.split("=", 1) for item in args.env)
        if cmd == "collect":
            params["collect"] = True
        params.update(
            {k: v for k, v in vars(args).items() if k in Settings.model_fields and v is not None}
        )
        cfg = Settings.model_validate(params)
        if cmd in ("compare-git", "test-compare"):
            print("Executing trusted Git versions under your account.", file=sys.stderr)
            result = run(
                store,
                [],
                cfg,
                repo=args.repo.resolve(),
                refs=(args.target, args.candidate),
                progress=lambda step: print(step, file=sys.stderr),
            )
        elif cmd == "compare-sessions":
            result = replay(store, args.target, args.candidate, cfg)
        else:
            targets = [Path(args.target)]
            if cmd not in ("record", "collect"):
                targets.append(Path(args.candidate))
            print("Executing trusted code locally with your account permissions.", file=sys.stderr)
            result = run(store, targets, cfg, progress=lambda step: print(step, file=sys.stderr))
    if args.json:
        print(encode(result))
    else:
        describe(result)
    if result["incomplete"]:
        return 2
    if getattr(args, "ci", False) and (
        result["violations"] or (cmd == "record" and result["runs"]["a"]["code"])
    ):
        return 1
    return 0


def main() -> None:
    args = parser().parse_args()
    if args.db is None:
        filename = "demo.sqlite" if getattr(args, "demo", False) else "history.sqlite"
        args.db = Path.home() / ".tracelens" / filename
    try:
        with Store(args.db) as store:
            raise SystemExit(dispatch(args, store))
    except (
        OSError,
        ValueError,
        TypeError,
        KeyError,
        AttributeError,
        sqlite3.Error,
        subprocess.TimeoutExpired,
    ) as err:
        print(f"TraceLens: {err}", file=sys.stderr)
        raise SystemExit(2) from err
