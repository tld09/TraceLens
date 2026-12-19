from dataclasses import dataclass
from pathlib import Path

import pytest
from hypothesis import given
from hypothesis import strategies as st

from tracelens.alignment import align
from tracelens.comparison import differences, paths
from tracelens.execution import execute
from tracelens.identity import Identities
from tracelens.models import Event, Settings
from tracelens.snapshots import Capture, capture_snapshot, encode


def script(tmp_path: Path, text: str, **settings):
    src = tmp_path / "source"
    src.mkdir()
    (src / "main.py").write_text(text)
    return execute(src, Settings(**settings), tmp_path / "run")


def test_timeout(tmp_path):
    r = script(tmp_path, "import time; time.sleep(20)", timeout=0.7)
    assert r.run.status == "timeout"
    assert r.run.duration < 8


def test_output_limit(tmp_path):
    r = script(
        tmp_path, "print('a'*500000)\nfor i in range(100): pass", max_output=50, max_events=3
    )
    assert r.run.limited == ["events", "stdout"]
    assert len(r.run.stdout) == 50
    assert len(list(r.events())) == 3


def test_trace_modes(tmp_path):
    r = script(
        tmp_path,
        """import threading
def recurse(n):
    if n: return recurse(n-1)
    return 17
def gen():
    yield recurse(3)
def work():
    for item in gen():
        try:
            raise ValueError('bad')
        except ValueError:
            print(item)
t=threading.Thread(target=work)
t.start()
t.join()
""",
    )
    events = list(r.events())
    assert r.run.code == 0 and r.run.stdout.strip() == "17", r.run.stderr
    assert len({e.thread for e in events}) == 2
    assert len({e.frame for e in events if e.name == "recurse"}) == 4
    assert any(
        e.kind == "exception" and e.snapshot["roots"]["$exception"]["value"] == "ValueError"
        for e in events
    )
    assert any(e.kind == "yield" for e in events)


def test_watch_filter(tmp_path):
    rec = script(
        tmp_path,
        "g=7\ndef add(a):\n    a.append(g)\n    a.append(g)\nadd([])",
        watch=["a"],
        globals=["g"],
        functions=["add"],
        mode="watch",
    )
    events = list(rec.events())
    assert [e.name for e in events] == ["add"] * 3
    assert all(e.snapshot["roots"]["g"]["value"] == 7 for e in events)
    assert events[1].previous == 3


def test_opcode(tmp_path):
    rec = script(tmp_path, "x=123", opcodes=True, events=["opcode"])
    events = list(rec.events())
    assert events and all(e.kind == "opcode" and e.offset is not None for e in events)


def test_limits_nested():
    @dataclass(slots=True)
    class Node:
        items: list

    nested = Node([{"api_key": "sensitive", "x": [1, 2]}, b"hi", frozenset({1, 3}), None])
    snapshot = capture_snapshot(nested)
    assert "sensitive" not in encode(snapshot)
    assert paths(snapshot)["value.items[1]"]["value"] == "6869"
    assert paths(snapshot)["value.items[2][0]"]["value"] == 1
    assert "limit" in encode(Capture(Settings(depth=1), Identities()).freeze({"v": nested}))
    assert "truncated" in encode(Capture(Settings(width=1), Identities()).freeze({"v": nested}))
    assert capture_snapshot({3, 2, 1}) == capture_snapshot({1, 2, 3})
    assert "size" in encode(capture_snapshot(1 << 5000))


def point(i: int, label: str | None = None) -> Event:
    return Event(
        i,
        i,
        "checkpoint" if label else "line",
        "file.py",
        i,
        "f",
        "f",
        1,
        1,
        ["f"],
        None,
        {},
        label,
        i if label else 0,
    )


@given(st.lists(st.integers(), max_size=30))
def test_equivalence(values):
    left = paths(capture_snapshot(values))
    right = paths(capture_snapshot(list(values)))
    assert not differences(left, right, Settings(), point(0))


@given(st.integers(1, 40))
def test_insertion(n):
    pts = [point(i, "tick") for i in range(1, 10)]
    pairs = list(align(pts, [*pts[:4], *[point(i) for i in range(n)], *pts[4:]]))
    assert [(a, b) for a, b, _, _ in pairs if a] == list(zip(pts, pts, strict=True))
    assert len(pairs) == 9 + n


def test_numeric():
    cfg = Settings(tolerance=0.01)

    def diff(a, b):
        return differences(
            paths(capture_snapshot(a)), paths(capture_snapshot(b)), cfg, point(1, "check")
        )

    assert diff(1.0, 1.005) == []
    assert diff(1, 1.0)[0]["kind"] == "type"


def test_malformed():
    with pytest.raises(ValueError):
        Settings(timeout=-2)
    with pytest.raises(ValueError):
        Settings.model_validate({"misspelled": 5})
    with pytest.raises(ValueError):
        Settings(tolerance=float("nan"))


def test_cancel(tmp_path):
    import threading

    root = tmp_path / "project"
    root.mkdir()
    (root / "main.py").write_text("import time; time.sleep(20)")
    cancel = threading.Event()
    cancel.set()
    rec = execute(root, Settings(), tmp_path / "isolated", cancel)
    assert rec.run.status == "cancelled"


def test_environment_and_seed(tmp_path, monkeypatch):
    monkeypatch.setenv("TRACELENS_PRIVATE", "hidden")
    src = tmp_path / "project"
    src.mkdir()
    (src / "main.py").write_text("""import random,sys,os
assert 'TRACELENS_PRIVATE' not in os.environ
print(sys.argv[1], os.environ['PUBLIC_TEST'],random.random(),hash('apple'))
open('edited','w').close()
""")
    cfg = Settings(args=["ok"], env={"PUBLIC_TEST": "public"})
    a, b = [execute(src, cfg, tmp_path / side) for side in "ab"]
    assert a.run.code == b.run.code == 0
    assert a.run.stdout == b.run.stdout
    assert "ok public" in a.run.stdout
    assert not (src / "edited").exists()


def test_statement_and_exception(tmp_path):
    rec = script(tmp_path, "def f():\n    raise RuntimeError(42)\nf()", mode="function")
    events = [e for e in rec.events() if e.name == "f"]
    assert [e.kind for e in events] == ["call", "exception", "unwind"]
    assert paths(events[1].snapshot)["$args[0]"]["value"] == 42


def test_missing_due_to_truncation():
    a = paths(capture_snapshot([1, 2]))
    b = paths(Capture(Settings(width=1), Identities()).freeze({"value": [1, 2]}))
    assert not differences(a, b, Settings(), point(0, "test"))


def test_shared_subgraphs_exhaust_comparison_budget(tmp_path):
    from tracelens.service import run
    from tracelens.storage import Store

    src = tmp_path / "main.py"
    src.write_text("row=list(range(50))\nresult=[row]*50\n")
    with Store(tmp_path / "db") as db:
        report = run(db, [src, src], Settings(watch=["result"]))
        assert report["incomplete"]
        assert "snapshot" in report["runs"]["a"]["limited"]


def test_copy_skips_linked_folders(tmp_path):
    import subprocess
    import sys

    project = tmp_path / "project"
    project.mkdir()
    other = tmp_path / "other"
    other.mkdir()
    (other / "outside.py").write_text("value = 1")
    link = project / "linked"
    if sys.platform == "win32":
        subprocess.run(["cmd.exe", "/d", "/c", "mklink", "/J", link, other], check=True)
    else:
        link.symlink_to(other, target_is_directory=True)
    (project / "main.py").write_text("print(1)")
    rec = execute(project, Settings(), tmp_path / "run")
    assert not (rec.root / "linked").exists()
    assert list(rec.sources) == ["main.py"]
