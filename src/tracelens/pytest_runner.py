"""Isolated pytest plugin for collection and phase outcomes."""

from pathlib import Path

import pytest

from .models import Settings


def invoke(root: Path, entry: Path, cfg: Settings, results: dict[str, str]) -> int:
    def key(node: str) -> str:
        return (
            "::" + node.split("::", 1)[1]
            if cfg.test and cfg.test.startswith("::") and "::" in node
            else node
        )

    class Outcomes:
        def pytest_collection_finish(self, session: pytest.Session) -> None:
            for item in session.items:
                results[key(item.nodeid)] = "collected"

        def pytest_runtest_logreport(self, report: pytest.TestReport) -> None:
            if report.when == "call" or report.outcome != "passed":
                results[key(report.nodeid)] = report.outcome

    suffix = (cfg.test or "").partition("::")[2]
    node = str(entry) + ("::" + suffix if suffix else "")
    args = ["-q", "-p", "no:cacheprovider", "--rootdir", str(root), node]
    if cfg.collect:
        args.append("--collect-only")
    return int(pytest.main(args, plugins=[Outcomes()]))
