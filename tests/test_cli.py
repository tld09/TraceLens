import json
import sys

import pytest

from tracelens.cli import main


def test_workflow(tmp_path, capsys, monkeypatch):
    def invoke(*args, code=0):
        monkeypatch.setattr(sys, "argv", ["tracelens", "--db", str(tmp_path / "db"), *args])
        with pytest.raises(SystemExit) as end:
            main()
        output = capsys.readouterr()
        assert end.value.code == code, output.err
        return output.out

    record = json.loads(
        invoke("record", "examples/history", "--json", "--watch", "items", "--env", "RUN=yes")
    )
    sid = record["id"]
    assert record["runs"]["a"]["stdout"].strip() == "0"
    assert json.loads(invoke("inspect", sid, "--event", "1"))["kind"] == "call"
    assert json.loads(invoke("inspect", sid, "--index", "0"))[0]["a"] == 1
    assert "No observed" in invoke("compare-sessions", sid, sid)
    assert "mutable aliasing" in invoke(
        "compare",
        "examples/checkout/baseline.py",
        "examples/checkout/candidate.py",
        "--watch",
        "cart.items",
        "--watch",
        "receipt.items",
        "--ci",
        code=1,
    )
    report = tmp_path / "report.json"
    report.write_text(invoke("export", sid), encoding="utf8")
    new = json.loads(invoke("import", str(report), "--json"))
    assert new["id"] != sid
    assert new["id"] in invoke("explain", new["id"])
    invoke("delete", sid)
    invoke("inspect", sid, code=2)
    invoke("record", "examples/history", "--max-events", "2", code=2)
    invoke("record", "examples/history", "--contracts", "bad", code=2)
    collected = json.loads(
        invoke("collect", "examples/checkout", "--test", "baseline.py", "--json")
    )
    assert list(collected["runs"]["a"]["tests"].values()) == ["collected"]


@pytest.mark.parametrize(
    ("data", "message"),
    [
        (b" " * (1024**2 + 1), "exceeds 1 MiB"),
        (b"[" * 5000, "Invalid report structure"),
        (b'{"version":true}', "Unsupported export"),
        (b"[]", "Invalid report structure"),
    ],
)
def test_import_limits(data, message, tmp_path, capsys, monkeypatch):
    report = tmp_path / "report.json"
    report.write_bytes(data)
    monkeypatch.setattr(
        sys,
        "argv",
        ["tracelens", "--db", str(tmp_path / "db"), "import", str(report), "--max-import-mib", "1"],
    )
    with pytest.raises(SystemExit) as end:
        main()
    assert end.value.code == 2
    assert message in capsys.readouterr().err


def test_demo_history(tmp_path, monkeypatch):
    from pathlib import Path

    from tracelens import cli

    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    monkeypatch.setattr(sys, "argv", ["tracelens", "serve", "--demo"])
    monkeypatch.setattr(cli, "dispatch", lambda args, store: 0)
    with pytest.raises(SystemExit) as end:
        main()
    assert end.value.code == 0
    assert (tmp_path / ".tracelens/demo.sqlite").is_file()
    assert not (tmp_path / ".tracelens/history.sqlite").exists()
