"""Verify the installed wheel outside the checkout with synthetic data only."""

import json
import os
import platform
import shutil
import signal
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from urllib.request import ProxyHandler, build_opener

import tracelens


def verify():
    cli = shutil.which("tracelens", path=str(Path(sys.executable).parent))
    if not cli:
        raise RuntimeError("Run with the Python interpreter where the wheel is installed")
    package = Path(tracelens.__file__).resolve().parent
    example = package / "examples/checkout"
    print(platform.system(), platform.machine(), platform.python_version(), flush=True)
    with tempfile.TemporaryDirectory(prefix="TraceLens check ") as tmp:
        folder = Path(tmp)
        db = folder / "history.sqlite"
        base = [cli, "--db", str(db)]

        def invoke(*args, expected=0):
            proc = subprocess.run([*base, *args], cwd=folder, capture_output=True, timeout=120)
            if proc.returncode != expected:
                if proc.stdout and args[0] == "compare":
                    for run in json.loads(proc.stdout)["runs"].values():
                        print(
                            run["status"],
                            run["duration"],
                            run["limited"],
                            run["stderr"][-400:],
                            flush=True,
                        )
                raise RuntimeError(f"{args[0]} returned {proc.returncode}: {proc.stderr[-500:]!r}")
            return json.loads(proc.stdout)

        for file, code in (("candidate.py", 1), ("candidate_fixed.py", 0)):
            result = invoke(
                "compare",
                example / "baseline.py",
                example / file,
                "--config",
                example / "tracelens.toml",
                "--json",
                "--ci",
                expected=code,
            )
            assert not result["incomplete"] and bool(result["violations"]) == bool(code)
            assert result["runs"]["a"]["code"] == 0 and result["runs"]["b"]["code"] == code
            if code:
                assert result["diagnosis"]["category"] == "mutable aliasing"
            exported = invoke("export", result["id"])
            report = folder / "report.json"
            report.write_text(json.dumps(exported), encoding="utf-8")
            restored = invoke("import", report, "--json")
            assert restored["first"] == result["first"]
            print(
                file, "exit", code, "violations", result["violations"], "round trip OK", flush=True
            )

        if os.name == "posix":
            assert db.stat().st_mode & 0o077 == 0
        log = folder / "startup.log"
        # A Windows venv launcher can spawn a second Python process. Ask the
        # interpreter that runs the server to shut down before cleaning the DB.
        bootstrap = "from tracelens.cli import main; main()"
        if os.name == "nt":
            bootstrap = (
                "import sys, threading, _thread; "
                "threading.Thread(target=lambda: (sys.stdin.readline(), _thread.interrupt_main()), daemon=True).start(); "
                + bootstrap
            )
        with (
            log.open("wb") as stream,
            subprocess.Popen(
                [
                    sys.executable,
                    "-c",
                    bootstrap,
                    *base[1:],
                    "serve",
                    "--demo",
                    "--port",
                    "0",
                ],
                cwd=folder,
                stdin=subprocess.PIPE,
                stdout=stream,
                stderr=stream,
            ) as server,
        ):
            try:
                import re

                deadline = time.monotonic() + 60
                while time.monotonic() < deadline and server.poll() is None:
                    match = re.search(
                        rb"Uvicorn running on (http://127\.0\.0\.1:\d+)", log.read_bytes()
                    )
                    if match:
                        break
                    time.sleep(0.05)
                else:
                    raise RuntimeError(log.read_text(errors="replace")[-500:])
                url = match[1].decode()
                client = build_opener(ProxyHandler({}))

                def get(path):
                    with client.open(url + path, timeout=10) as response:
                        return response.read()

                assert b"TraceLens" in get("/")
                assert b"swagger" in get("/docs").lower()
                assert "checkout/baseline.py" in json.loads(get("/api/project"))["files"]
                assert len(json.loads(get("/api/sessions"))) == 4
                print("Bundled UI, docs, demo and persisted sessions OK", flush=True)
            finally:
                if server.poll() is None:
                    if os.name == "posix":
                        server.send_signal(signal.SIGINT)
                    else:
                        assert server.stdin
                        server.stdin.close()
                    try:
                        server.wait(10)
                    except subprocess.TimeoutExpired:
                        server.kill()
                        raise
    print("TraceLens installed wheel verification passed")


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Assertions must be enabled")
    verify()
