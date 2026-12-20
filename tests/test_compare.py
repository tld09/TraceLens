from pathlib import Path

from tracelens.alignment import align
from tracelens.comparison import compare
from tracelens.execution import execute
from tracelens.models import Settings


def checkout(tmp_path, mode="checkpoint"):
    cfg = Settings(mode=mode, watch=["cart.items", "receipt.items"])
    a, b = [
        execute(Path(f"examples/checkout/{side}.py"), cfg, tmp_path / side)
        for side in ("baseline", "candidate")
    ]
    assert a.run.code == 0 and b.run.code == 1, (a.run.stderr, b.run.stderr)
    assert "AssertionError" in b.run.stderr
    return list(a.events()), list(b.events()), cfg


def test_checkout(tmp_path):
    a, b, cfg = checkout(tmp_path)
    assert len(a) == len(b) == 3
    assert a[0].snapshot == b[0].snapshot
    rows = list(compare(a, b, cfg))
    assert rows[-1]["checkpoint"] == "cart.cleared"
    assert any(
        d["path"] == "receipt.items" and d["before"] == 2 and d["after"] == 0
        for d in rows[-1]["changes"]
    )
    assert not any(row["violation"] for row in rows[:2])


def test_repeated(tmp_path):
    (tmp_path / "app.py").write_text(
        "from tracelens import checkpoint\nfor i in range(3): checkpoint('step',watch={'n':i})"
    )
    rec = execute(tmp_path / "app.py", Settings(), tmp_path.parent / "repeated-run")
    events = list(rec.events())
    assert [e.occurrence for e in events if e.checkpoint] == [1, 2, 3]
    assert (
        len([p for p in align(events, [e for e in events if e.checkpoint]) if p[0] and p[1]]) == 3
    )
    assert not any(r["changes"] for r in compare(events, events, Settings()))
    shorter = [e for e in events if e.occurrence != 3]
    paired = [r for r in compare(events, shorter, Settings()) if r["method"] == "checkpoint"]
    assert len(paired) == 2 and all(r["confidence"] == "low" for r in paired)


def test_alias(tmp_path):
    from tracelens.diagnostics import diagnose, investigate

    a, b, cfg = checkout(tmp_path, "detailed")
    result = diagnose(compare(a, b, cfg))
    assert result["category"] == "mutable aliasing"
    assert result["explanation"].startswith("Length of receipt.items changed from 2 to 0.")
    assert result["evidence"][0]["event"] < result["event"]
    changes = [
        (e.previous, d)
        for e, d in investigate(b)
        if d.get("receipt.items", {}).get("kind") == "mutated"
    ]
    assert changes[0][0] == 20
    assert changes[0][1]["cart.items"]["kind"] == "mutated"


def test_lifetimes():
    from tracelens.diagnostics import delta
    from tracelens.identity import Identities

    ids = Identities(2)
    a = []
    assert ids.identify(a) == ids.identify(a) == "o1"
    del a
    assert ids.identify([]) == "o2"
    assert ids.identify([]) is None
    assert delta({"x": {"ref": "o1"}}, {"x": {"ref": "o2"}})["x"]["kind"] == "reassigned"
