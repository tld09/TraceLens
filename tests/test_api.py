import time
from pathlib import Path

from fastapi.testclient import TestClient

from tracelens.api import create_app


def test_local(tmp_path):
    with TestClient(
        create_app(Path("examples"), tmp_path / "test.sqlite"), base_url="http://127.0.0.1"
    ) as c:
        assert c.get("/api/project?offset=-1").status_code == 422
        assert c.get("/api/project", headers={"host": "untrusted.local"}).status_code == 400
        payload = {
            "baseline": "checkout/baseline.py",
            "candidate": "checkout/candidate.py",
            "trusted": True,
        }
        url = "/api/sessions"
        assert c.post(url, json=payload).status_code == 422
        c.headers.update({"x-tracelens": "local"})
        assert (
            c.post(url, json={**payload, "baseline": "../src/tracelens/worker.py"}).status_code
            == 422
        )
        assert c.post(url, json={**payload, "config": {"interpreter": "other"}}).status_code == 403
        job = c.post(url, json=payload).json()["job"]
        for _ in range(150):
            state = c.get("/api/jobs/" + job).json()
            if state.get("done"):
                break
            time.sleep(0.1)
        assert state["status"] == "complete", state
        recent = c.get(url).json()[0]
        assert recent["candidate"].endswith("candidate.py")
        assert recent["baseline"].endswith("baseline.py")
        assert recent["failed"] and recent["violations"] and not recent["incomplete"]
        url += "/" + state["id"]
        assert c.get(url + "/source/a?file=../README.md").status_code == 404
        assert c.get(url + "/calls/b").json()
        assert c.get(url + "/timeline?limit=1").json()[0]["index"] == 0
        assert c.get(url + "/history/b?name=cart.items").json()
        assert c.get(url + "/export").json()["version"] == 1


def test_export_handoff(tmp_path):
    import json
    from concurrent.futures import ThreadPoolExecutor

    from tracelens.api import export_chunks
    from tracelens.models import Settings
    from tracelens.service import run
    from tracelens.storage import Store

    path = tmp_path / "history.sqlite"
    with Store(path) as db:
        sid = run(db, [Path("examples/history")], Settings())["id"]
        expected = json.loads("".join(db.export(sid)))
    stream = export_chunks(path, sid)
    with ThreadPoolExecutor(1) as pool:
        prefix = next(stream)
        body = pool.submit(next, stream).result()
        assert json.loads(prefix + body + "".join(stream)) == expected


def test_lifespan_cancels_active_job(tmp_path, monkeypatch):
    import threading

    from tracelens import api

    started = threading.Event()
    stopped = threading.Event()

    def wait_for_shutdown(db, targets, cfg, cancel, *args, **kwargs):
        started.set()
        if cancel.wait(10):
            stopped.set()
        return {"id": "fixture"}

    monkeypatch.setattr(api, "run", wait_for_shutdown)
    with TestClient(
        create_app(Path("examples"), tmp_path / "test.sqlite"), base_url="http://127.0.0.1"
    ) as client:
        response = client.post(
            "/api/sessions",
            headers={"x-tracelens": "local"},
            json={"baseline": "checkout/baseline.py", "trusted": True},
        )
        assert response.status_code == 202
        assert started.wait(5)
    assert stopped.is_set()
