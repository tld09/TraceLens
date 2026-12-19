from pathlib import Path

from hypothesis import given
from hypothesis import strategies as st

from tracelens.execution import execute
from tracelens.identity import Identities
from tracelens.models import Settings
from tracelens.snapshots import Capture, capture_snapshot, encode


@given(st.lists(st.integers(), max_size=20))
def test_freeze(values):
    original = [values]
    before = capture_snapshot(original)
    raw = encode(before)
    values.clear()
    original.append(None)
    assert encode(before) == raw


def test_cycle():
    a = []
    a.append(a)
    s = capture_snapshot([a, a])
    assert s["objects"]["o2"]["fields"]["[0]"] == {"ref": "o2"}
    assert s["objects"]["o1"]["fields"]["[1]"] == {"ref": "o2"}


def test_safe():
    class Trap:
        def __repr__(self):
            raise AssertionError

        @property
        def name(self):
            raise AssertionError

    t = Trap()
    t.password = "hunter2"
    assert "hunter2" not in encode(capture_snapshot(t))
    assert "redacted" in encode(capture_snapshot(t))
    assert (
        len(
            encode(
                Capture(Settings(snapshot_bytes=256), Identities()).freeze({"t": list(range(999))})
            )
        )
        <= 256
    )


def test_record(tmp_path: Path):
    rec = execute(Path("examples/history/main.py"), Settings(), tmp_path)
    assert rec.run.code == 0, rec.run.stderr
    events = [e for e in rec.events() if e.name == "empty"]
    assert [e.kind for e in events] == ["call", "line", "line", "return"]
    assert events[2].previous == 2
    assert "apple" in encode(events[1].snapshot)
    assert "apple" not in encode(events[2].snapshot)
    assert events[-1].snapshot["roots"]["$return"]["value"] == 0
