from pathlib import Path

import pytest

from tracelens.analysis import analyze, dependencies
from tracelens.models import Settings
from tracelens.service import run
from tracelens.storage import Store


@pytest.mark.parametrize(
    "demo,category",
    [
        ("checkout", "mutable aliasing"),
        ("shallow_copy", "shallow copy regression"),
        ("off_by_one", "off-by-one error"),
        ("conditional", "conditional regression"),
        ("argument_mutation", "accidental mutation"),
        ("missing_update", "missing state update"),
        ("exception", "exception regression"),
        ("equivalent_refactor", None),
    ],
)
def test_rules(demo, category, tmp_path):
    with Store(tmp_path / "db") as db:
        cfg = Settings(
            watch=["cart.items", "receipt.items"] if demo == "checkout" else ["result", "source"]
        )
        r = run(
            db,
            [Path("examples") / demo / (side + ".py") for side in ("baseline", "candidate")],
            cfg,
        )
        assert r["diagnosis"].get("category") == category, r["diagnosis"]
        if demo == "checkout":
            assert r["diagnosis"]["line"] == 20
            assert r["diagnosis"]["evidence"][0]["line"] == 18
        if category is None:
            assert r["violations"] == 0
            assert any(row["method"] == "inserted" for row in db.rows(r["id"]))


def test_rewritten_assignment_with_partial_watches(tmp_path):
    with Store(tmp_path / "db") as db:
        demo = Path("examples/shallow_copy")
        report = run(db, [demo / "baseline.py", demo / "candidate.py"], Settings(watch=["result"]))
    assert report["violations"]
    assert report["diagnosis"]["category"] == "unknown behavioral divergence"


def test_ast():
    stmt = analyze({"app": "if ready:\n    x = y"})["app", 2]
    assert {e["relation"] for e in dependencies(stmt, {}, "line")} == {
        "READS_FROM",
        "WRITES_TO",
        "CONTROL_DEPENDS_ON",
    }
