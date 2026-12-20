"""Reproduce more-itertools #1336 on the verified 11.1.0 source release."""

import argparse
import hashlib
import io
import subprocess
import sys
import tarfile
import tempfile
from pathlib import Path
from urllib.request import urlopen

from tracelens.cli import describe
from tracelens.comparison import paths
from tracelens.models import Settings
from tracelens.service import run
from tracelens.storage import Store

RELEASE = "more_itertools-11.1.0"
URL = (
    "https://files.pythonhosted.org/packages/de/1d/"
    "f4da6f02cdffe04d6362210b807146a26044c88d839208aec273bb0d9184/"
    f"{RELEASE}.tar.gz"
)
SHA256 = "48e8f4d9e7e5878571ecf6f2b4e57634f93cd474cc8cfbd2376f2d11b396e30d"
DATABASE = Path(".tracelens/issue-1336.sqlite")
TEST = """from more_itertools import replace


def test_empty():
    calls = []

    def never(*values):
        calls.append(values)
        return False

    result = list(replace([], never, [9], window_size=WIDTH))
    assert (result, calls) == ([], [])


def test_padding():
    for width in (1, 2, 3):
        for match in (False, True):
            calls = []

            def predicate(*values):
                calls.append(values)
                return match

            assert list(replace([], predicate, [9], window_size=width)) == []
            assert calls == []
            expected = [9] if match else [None]
            assert list(replace([None], predicate, [9], window_size=width)) == expected
            assert calls == [(None,)]
"""


def sources(archive: Path | None) -> dict[str, bytes]:
    if archive:
        data = archive.read_bytes()
    else:
        with urlopen(URL, timeout=30) as response:
            data = response.read()
    if hashlib.sha256(data).hexdigest() != SHA256:
        raise ValueError(f"Unexpected SHA-256 for {RELEASE}.tar.gz")
    files = {}
    with tarfile.open(fileobj=io.BytesIO(data), mode="r:gz") as tar:
        for name in (
            "LICENSE",
            "more_itertools/__init__.py",
            "more_itertools/more.py",
            "more_itertools/recipes.py",
            "tests/__init__.py",
            "tests/test_more.py",
            "tests/test_recipes.py",
        ):
            with tar.extractfile(f"{RELEASE}/{name}") as stream:
                files[name] = stream.read()
    return files


def prepare(root: Path, files: dict[str, bytes], width: int, *, patch: bool = False) -> Path:
    for name, body in files.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        if patch and name == "more_itertools/more.py":
            old = b"    windows = windowed(it, window_size)\n"
            if body.count(old) != 1:
                raise ValueError("Expected exactly one replace() call site")
            body = body.replace(
                old, b"    windows = windowed(it, window_size, fillvalue=_marker)\n"
            )
        path.write_bytes(body)
    (root / "test_empty.py").write_text(TEST.replace("WIDTH", str(width)), encoding="utf-8")
    return root


def show_cause(store: Store, sid: str) -> None:
    """Read the recorded values, including the generator yield before the failure."""
    for side, label in (("a", "Repaired"), ("b", "Original")):
        print(label)
        events = list(store.events(sid, side))
        for function, key in (
            ("windowed", "$yield"),
            ("replace", "args"),
            ("test_empty", "result"),
        ):
            event = next(e for e in events if e.function == function and key in e.snapshot["roots"])
            values = paths(event.snapshot)
            items = [values[f"{key}[{i}]"] for i in range(values[key]["size"])]
            display = [
                repr(v["value"]) if "value" in v else f"<{v['type']} #{v['ref']}>" for v in items
            ]
            content = ", ".join(display)
            if values[key]["type"] == "tuple":
                content = "(" + content + ("," if len(items) == 1 else "") + ")"
            else:
                content = f"[{content}]"
            print(f"  #{event.seq} {function} {key} = {content}")
            if key == "$yield":
                if len(items) != 2 or "ref" not in items[0]:
                    raise RuntimeError("Missing padding object")
                if side == "a" and items[0]["ref"] != items[1].get("ref"):
                    raise RuntimeError("Expected identical padding objects")
                items = items[1:]
                if side == "a":
                    continue
            if [v["type"] for v in items] != ([] if side == "a" else ["NoneType"]):
                raise RuntimeError(f"Unexpected {key} in {label}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path, help="Local 11.1.0 source tarball for offline use")
    parser.add_argument("--suite", action="store_true", help="Run upstream tests on the repair")
    args = parser.parse_args()
    files = sources(args.archive)
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        control = prepare(root / "width-1", files, 1)
        original = prepare(root / "width-2", files, 2)
        repaired = prepare(root / "repaired", files, 2, patch=True)
        with Store(DATABASE) as store:
            for title, left, right, watch, fails in (
                (
                    "Reproduce",
                    control,
                    original,
                    ["result", "calls", "w", "args", "fillvalue"],
                    True,
                ),
                ("Verify", control, repaired, ["result", "calls"], False),
                ("Inspect padding", repaired, original, ["w", "args", "result", "calls"], True),
            ):
                print(f"\n{title} | {left.name} vs {right.name}")
                cfg = Settings(
                    test="test_empty.py::test_empty",
                    functions=["test_empty", "windowed", "replace"],
                    contracts=["watch", "tests", "exit"],
                    watch=watch,
                )
                report = run(store, [left, right], cfg)
                describe(report)
                if (
                    report["incomplete"]
                    or bool(report["test_regressions"]) != fails
                    or bool(report["diagnosis"]) != fails
                    or report["runs"]["a"]["code"] != 0
                    or report["runs"]["b"]["code"] != int(fails)
                ):
                    raise RuntimeError(f"Unexpected result in {title}")
            show_cause(store, report["id"])
        print("\nRegression checks on the repaired copy", flush=True)
        subprocess.run(
            [sys.executable, "-m", "pytest", "-q", "test_empty.py"], cwd=repaired, check=True
        )
        if args.suite:
            print("\nUpstream tests on the repaired copy", flush=True)
            subprocess.run(
                [sys.executable, "-m", "unittest", "discover", "-s", "tests", "-q"],
                cwd=repaired,
                check=True,
            )
    print(f"\nOpen history with uv run tracelens --db {DATABASE.as_posix()} serve --root examples")


if __name__ == "__main__":
    main()
