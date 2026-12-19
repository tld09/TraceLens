import json
from pathlib import Path

from tracelens.models import Settings
from tracelens.service import replay, run
from tracelens.storage import Store


def test_private_new_history(tmp_path):
    import os

    path = tmp_path / "history" / "test.sqlite"
    with Store(path):
        assert path.is_file()
        if os.name == "posix":
            assert path.stat().st_mode & 0o077 == 0
            assert path.parent.stat().st_mode & 0o077 == 0


def test_persistence(tmp_path):
    cfg = Settings(watch=["cart.items", "receipt.items"])
    db = tmp_path / "test.sqlite"
    with Store(db) as store:
        report = run(
            store, [Path("examples/checkout/" + x + ".py") for x in ("baseline", "candidate")], cfg
        )
        assert report["first"] is not None
        assert report["diagnosis"]["category"] == "mutable aliasing"
        assert store.db.execute("SELECT COUNT(*) FROM snapshots").fetchone()[0] < report["total"]
    with Store(db) as store:
        sid = report["id"]
        assert store.summary(sid) == report
        restored = store.restore(json.loads("".join(store.export(sid))))
        assert restored["diagnosis"] == report["diagnosis"]
        assert replay(store, sid, restored["id"], cfg)["violations"] == 0
        store.delete(sid)
        assert not list(store.events(sid, "a"))
        assert list(store.events(restored["id"], "a"))


def test_retention_and_migration(tmp_path):
    import sqlite3

    from tracelens.storage import SCHEMA

    path = tmp_path / "old.sqlite"
    conn = sqlite3.connect(path)
    conn.executescript(SCHEMA)
    conn.close()
    with Store(path) as db:
        assert db.db.execute("PRAGMA user_version").fetchone()[0] == 2
        cfg = Settings(retention=1)
        for _ in range(2):
            run(db, [Path("examples/history")], cfg)
        assert db.db.execute("SELECT COUNT(*) FROM sessions").fetchone()[0] == 1
        assert db.db.execute("PRAGMA foreign_key_check").fetchall() == []


def test_import_rollback(tmp_path):
    import pytest

    with Store(tmp_path / "db") as db:
        with pytest.raises(KeyError):
            db.restore(
                {"version": 1, "data": {"a": {}}, "summary": {"project": "test", "config": {}}}
            )
        assert db.db.execute("SELECT COUNT(*) FROM sessions").fetchone()[0] == 0


def test_inconsistent_export_preserves_history(tmp_path):
    import pytest

    with Store(tmp_path / "db") as db:
        original = run(db, [Path("examples/history")] * 2, Settings(retention=1))
        data = json.loads("".join(db.export(original["id"])))
        with pytest.raises(ValueError, match="Unsupported export"):
            db.restore({**data, "version": 99})
        with pytest.raises(ValueError, match="Invalid run set"):
            db.restore({**data, "data": {"a": data["data"]["a"]}})
        data["data"]["b"]["events"].clear()
        with pytest.raises(ValueError, match="Event count mismatch"):
            db.restore(data)
        assert db.summary(original["id"]) == original
        assert db.db.execute("SELECT COUNT(*) FROM sessions").fetchone()[0] == 1
