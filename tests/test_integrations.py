import json
import subprocess
import tempfile
from contextlib import nullcontext

from tracelens.git import references
from tracelens.models import Settings
from tracelens.service import run
from tracelens.storage import Store


def test_aliased_temp_directory(tmp_path, monkeypatch):
    # Simulate a TEMP spelling that changes during resolve(), even without 8.3 names.
    project = tmp_path / "source"
    project.mkdir()
    (project / "main.py").write_text("print(42)")
    alias = project / ".." / "workspace"
    alias.mkdir()
    monkeypatch.setattr(tempfile, "TemporaryDirectory", lambda: nullcontext(str(alias)))
    with Store(tmp_path / "db") as db:
        report = run(db, [project], Settings())
        assert report["runs"]["a"]["stdout"].strip() == "42"


def test_dirty_tree(tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir()

    def git(*args):
        return subprocess.check_output(["git", "-C", str(repo), *args], text=True)

    git("init", "-b", "main")
    app = repo / "main.py"
    for i in [1, 2]:
        app.write_text(f"print({i})")
        git("add", "main.py")
        git(
            "-c",
            "user.name=TraceLens Fixture",
            "-c",
            "user.email=test@example.invalid",
            "-c",
            "commit.gpgsign=false",
            "commit",
            "-m",
            str(i),
        )
    app.write_text("print(3)")
    (repo / "untracked.txt").write_text("leave intact")
    state = git("status", "--porcelain")
    assert len(references(repo)["commits"]) == 2
    with Store(tmp_path / "db") as db:
        for i, pair in enumerate([("HEAD~1", "main"), ("HEAD", "WORKTREE")], 1):
            report = run(db, [], Settings(), repo=repo, refs=pair)
            assert report["runs"]["a"]["stdout"].strip() == str(i)
            assert report["runs"]["b"]["stdout"].strip() == str(i + 1)
            assert report["violations"]
    assert git("status", "--porcelain") == state
    assert (repo / "untracked.txt").read_text() == "leave intact"
    assert app.read_text() == "print(3)"


def test_pytest_cli(tmp_path):
    config = tmp_path / "demo.toml"
    config.write_text('watch=["cart.items","receipt.items"]')
    p = subprocess.run(
        [
            "tracelens",
            "--db",
            str(tmp_path / "db"),
            "compare",
            "examples/checkout/baseline.py",
            "examples/checkout/candidate.py",
            "--test",
            "::test_checkout_preserves_receipt",
            "--config",
            str(config),
            "--ci",
            "--json",
        ],
        capture_output=True,
        text=True,
    )
    assert p.returncode == 1, p.stderr
    report = json.loads(p.stdout)
    assert list(report["runs"]["a"]["tests"].values()) == ["passed"]
    assert list(report["runs"]["b"]["tests"].values()) == ["failed"]
    assert report["diagnosis"]["category"] == "mutable aliasing"
    assert report["test_regressions"] == ["::test_checkout_preserves_receipt"]
