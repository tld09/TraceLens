"""Private desktop server. The TraceLens window owns stdin and receives the bound port."""

import socket
import sys
import threading
from pathlib import Path

import uvicorn

from tracelens.api import create_app
from tracelens.storage import Store


def main():
    root, db = map(Path, sys.argv[1:])
    with Store(db):
        pass
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        app = create_app(root, db)
        server = uvicorn.Server(uvicorn.Config(app, log_level="warning", access_log=False))

        def supervise():
            import time

            while not server.started:
                time.sleep(0.025)
            print(sock.getsockname()[1], flush=True)
            sys.stdin.readline()
            app.state.stop_recorders()
            server.should_exit = True

        threading.Thread(target=supervise, daemon=True).start()
        server.run(sockets=[sock])


if __name__ == "__main__":
    main()
