"""Run with python -m pytest scripts/windows/verify.py after building TraceLens.exe."""

import os
import subprocess
import time
from contextlib import contextmanager
from pathlib import Path

import httpx
import pytest
from playwright.sync_api import expect, sync_playwright

EXE = Path(__file__).resolve().parents[2] / "dist/TraceLens.exe"


@contextmanager
def packaged(folder, project=""):
    db = folder / "test history.sqlite"
    env = os.environ.copy()
    for key in ("VIRTUAL_ENV", "PYTHONHOME", "PYTHONPATH"):
        env.pop(key, None)
    env["PATH"] = os.pathsep.join(
        p for p in env["PATH"].split(os.pathsep) if ".venv" not in p and "python" not in p.lower()
    )
    with subprocess.Popen(
        [EXE, "--headless", project, db],
        cwd=folder,
        env=env,
        text=True,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    ) as process:
        try:
            url = process.stdout.readline().strip()
            assert url.startswith("http://127.0.0.1:"), process.stderr.read()
            with httpx.Client(
                base_url=url, trust_env=False, timeout=15, headers={"x-tracelens": "local"}
            ) as client:
                yield client
        finally:
            _, err = process.communicate("\n", timeout=12)
            assert process.returncode == 0, err


@pytest.fixture(scope="module")
def server(tmp_path_factory):
    with packaged(tmp_path_factory.mktemp("portable test")) as client:
        yield client


def test_missing_project(tmp_path):
    p = subprocess.run(
        [EXE, "--headless", tmp_path / "absent folder", tmp_path / "history.sqlite"],
        cwd=tmp_path,
        input="",
        capture_output=True,
        text=True,
        timeout=40,
    )
    assert p.returncode == 1
    assert "Could not start" in p.stderr and not p.stdout


def submit(client, baseline, candidate=None, git=False, **config):
    r = client.post(
        "api/sessions",
        json=dict(trusted=True, baseline=baseline, candidate=candidate, config=config, git=git),
    )
    return r.raise_for_status().json()["job"]


def wait(client, job, expected="complete"):
    for _ in range(300):
        state = client.get("api/jobs/" + job).raise_for_status().json()
        if state.get("done"):
            assert state["status"] == expected, state
            return client.get("api/sessions/" + state["id"]).raise_for_status().json()
        time.sleep(0.1)
    pytest.fail("Recorder did not finish")


@pytest.mark.parametrize(
    ("demo", "diagnosis"),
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
def test_comparisons(server, demo, diagnosis):
    watches = {
        "checkout": ["cart.items", "receipt.items"],
        "shallow_copy": ["result", "source"],
        "off_by_one": ["result", "i"],
    }.get(demo, ["result"])
    r = wait(server, submit(server, demo + "/baseline.py", demo + "/candidate.py", watch=watches))
    assert not r["incomplete"], r["runs"]
    assert r["diagnosis"].get("category") == diagnosis, r["diagnosis"]
    assert bool(r["violations"]) == bool(diagnosis)
    base = "api/sessions/" + r["id"]
    timeline = server.get(base + "/timeline").raise_for_status().json()
    assert len(timeline) == r["total"]
    if diagnosis:
        assert next(row["index"] for row in timeline if row["violation"]) == r["first"]
    if demo == "off_by_one":
        assert r["first"] == 14
        assert [x["stdout"].strip() for x in r["runs"].values()] == ["4", "5"]
    if demo in ("checkout", "shallow_copy"):
        fixed = wait(
            server,
            submit(server, demo + "/baseline.py", demo + "/candidate_fixed.py", watch=watches),
        )
        assert not fixed["incomplete"] and fixed["violations"] == 0
        assert fixed["runs"]["b"]["code"] == 0


@pytest.mark.parametrize("mode", ["detailed", "watch", "function", "checkpoint"])
def test_modes(server, mode):
    r = wait(server, submit(server, "off_by_one/baseline.py", mode=mode, watch=["result"]))
    assert list(r["runs"]) == ["a"]
    assert r["runs"]["a"]["stdout"].strip() == "4" and r["runs"]["a"]["count"] > 0
    assert not r["incomplete"]


def test_pytest(server):
    node = "::test_checkout_preserves_receipt"
    for filename, outcome in [("candidate.py", "failed"), ("candidate_fixed.py", "passed")]:
        r = wait(
            server,
            submit(
                server,
                "checkout/baseline.py",
                "checkout/" + filename,
                test=node,
                watch=["cart.items", "receipt.items"],
            ),
        )
        assert not r["incomplete"], r["runs"]
        assert r["runs"]["a"]["tests"][node] == "passed"
        assert r["runs"]["b"]["tests"][node] == outcome


def test_project_and_restart(tmp_path):
    project = tmp_path / "example folder"
    project.mkdir()
    (project / "slow.py").write_text("import time\ntime.sleep(30)")
    (project / "main.py").write_text("print(42)")
    with packaged(tmp_path, project) as client:
        job = submit(client, "slow.py")
        assert (
            client.post("api/sessions", json={"trusted": True, "baseline": "main.py"}).status_code
            == 409
        )
        client.post("api/jobs/" + job + "/cancel").raise_for_status()
        assert wait(client, job, "cancelled")["incomplete"]
        r = wait(client, submit(client, "."))
        assert r["runs"]["a"]["stdout"].strip() == "42"
    with packaged(tmp_path, project) as client:
        assert client.get("api/sessions").json()[0]["id"] == r["id"]


def test_close_during_recording(tmp_path):
    project = tmp_path / "shutdown"
    project.mkdir()
    marker = tmp_path / "started"
    (project / "main.py").write_text(
        f"import time\nfrom pathlib import Path\nPath({str(marker)!r}).touch()\ntime.sleep(30)",
        encoding="utf-8",
    )
    with packaged(tmp_path, project) as client:
        submit(client, "main.py", timeout=45)
        for _ in range(100):
            if marker.exists():
                break
            time.sleep(0.1)
        assert marker.exists()
    with packaged(tmp_path, project) as client:
        sid = client.get("api/sessions").json()[0]["id"]
        report = client.get("api/sessions/" + sid).json()
        assert report["runs"]["a"]["status"] == "cancelled"


def test_git(tmp_path):
    repo = tmp_path / "git project"
    repo.mkdir()

    def git(*args):
        subprocess.run(["git", "-C", str(repo), *args], check=True)

    git("init", "-b", "main")
    source = repo / "main.py"
    source.write_text("print(1)")
    git("add", "main.py")
    git(
        "-c",
        "user.name=TraceLens",
        "-c",
        "user.email=test@example.invalid",
        "-c",
        "commit.gpgsign=false",
        "commit",
        "-m",
        "fixture",
    )
    source.write_text("print(2)")
    with packaged(tmp_path, repo) as client:
        assert client.get("api/git").raise_for_status().json()["branches"] == ["main"]
        r = wait(client, submit(client, "HEAD", "WORKTREE", git=True))
        assert r["violations"] and not r["incomplete"]
        assert r["runs"]["a"]["stdout"].strip() == "1"
        assert r["runs"]["b"]["stdout"].strip() == "2"
        assert source.read_text() == "print(2)"


def test_browser(tmp_path):
    with packaged(tmp_path) as client, sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=os.environ.get("TRACELENS_CHROME"))
        page = browser.new_page(viewport={"width": 1520, "height": 920})
        page.set_default_timeout(10000)
        errors = []
        page.on("pageerror", lambda e: errors.append(e.stack or str(e)))
        page.goto(str(client.base_url))

        def click(name):
            page.get_by_role("button", name=name, exact=True).click()

        assert client.get("tracelens.ico").content[:4] == b"\x00\x00\x01\x00"
        expect(page.locator(".brand img")).to_be_visible()
        page.get_by_label("Baseline", exact=True).select_option(label="off_by_one/baseline.py")
        page.get_by_label("Candidate", exact=True).select_option(label="off_by_one/candidate.py")
        click("Run comparison")
        expect(page.get_by_label("Watched paths, comma separated")).to_have_value("result, i")
        click("Trust and run")
        expect(page.locator(".diagnosis")).to_contain_text("off-by-one error", timeout=20000)
        expect(page.locator(".monaco-diff-editor")).to_be_visible()
        pos = page.locator("nav code")
        expect(pos).to_have_text("15 / 19")
        expect(page.get_by_title("result · 5", exact=True)).to_be_visible()
        page.keyboard.press("Alt+ArrowLeft")
        expect(pos).to_have_text("14 / 19")
        page.keyboard.press("Alt+ArrowRight")
        click("Next divergence")
        expect(pos).to_have_text("16 / 19")
        click("Previous divergence")
        expect(pos).to_have_text("15 / 19")
        click("Pin result")
        click("result")
        page.get_by_text("Show variable history", exact=False).click()
        expect(page.locator("aside").last.locator("button.list").first).to_be_visible()
        click("Stack")
        expect(page.locator("aside").last).to_contain_text("Frame 1")
        click("Dependencies")
        expect(page.locator("aside").last.locator(".list").first).to_be_visible()
        click("Variables")
        click("Trace")
        page.get_by_placeholder("Find function or variable").fill("result")
        expect(page.locator("section button.list").first).to_be_visible()
        page.get_by_placeholder("Find function or variable").clear()
        click("Timeline")
        page.locator(".toolbar select").select_option("checkpoint")
        expect(page.locator(".lane button")).to_have_count(2)
        click("Terminal")
        expect(page.locator("section pre")).to_have_text(["4", "5"])
        click("Performance")
        expect(page.locator("section pre").first).to_contain_text("16 events")
        click("Log")
        expect(page.locator("section pre").last).to_contain_text("finished")
        with page.expect_download() as download:
            page.get_by_text("Export JSON").click()
            expect(page.get_by_role("dialog")).to_contain_text("may contain secrets")
            page.get_by_role("link", name="Download JSON").click()
        assert download.value.path().stat().st_size > 1000
        page.get_by_label("Baseline", exact=True).select_option(label="exception/baseline.py")
        page.get_by_label("Candidate", exact=True).select_option(label="exception/candidate.py")
        click("Run comparison")
        click("Trust and run")
        expect(page.locator(".diagnosis")).to_contain_text("exception regression")
        click("Exceptions")
        expect(page.locator("section button.list").first).to_contain_text("exception")
        page.locator("header").get_by_title("History", exact=True).click()
        page.locator(".dialog button.list").filter(has_text="off_by_one").click()
        expect(page.locator(".diagnosis")).to_contain_text("off-by-one error")
        expect(page.get_by_label("Baseline", exact=True)).to_have_value("off_by_one/baseline.py")
        page.get_by_label("Baseline", exact=True).select_option(label="shallow_copy/baseline.py")
        page.get_by_label("Candidate", exact=True).select_option(label="shallow_copy/candidate.py")
        click("Run comparison")
        expect(page.get_by_label("Watched paths, comma separated")).to_have_value("result, source")
        click("Trust and run")
        expect(page.locator(".diagnosis")).to_contain_text("shallow copy regression")
        click("References")
        expect(page.locator(".graph").first.locator(".react-flow__node")).to_have_count(6)
        expect(page.locator(".graph").last.locator(".react-flow__node")).to_have_count(5)
        click("Calls")
        click("Call tree")
        expect(page.locator(".graph summary").first).to_be_visible()
        click("Source")
        page.get_by_text("Earlier evidence", exact=False).first.click()
        expect(page.locator(".focusLine").first).to_be_visible()
        assert not errors, errors
        browser.close()
