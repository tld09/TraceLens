# Contributing to TraceLens

Start with the [source setup](README.md#try-it) and build the browser interface. Use the checked-in dependency locks. Reproduce the smallest failing case before running the full suite.

```sh
uv run ruff check src tests benchmarks scripts
uv run ruff format --check src tests benchmarks scripts
uv run mypy
uv run playwright install chromium
uv run pytest --cov=tracelens --cov-report=term-missing
```

For interface changes, run `pnpm --dir frontend run format`, rebuild the frontend and check that the [browser test](tests/e2e/test_browser.py) ran. It can skip locally if the browser or interface is missing.

## Reviewing a change

- Keep Python instrumentation independent of the server and graphical clients.
- Include a failing example and an equivalent refactor as a negative control for a new diagnostic. Identify which findings are inferred. Object identifiers only have meaning within one run.
- Include a migration and upgrade fixture when changing the SQLite schema.
- Use temporary projects and repositories in integration tests. Keep private recordings, environment files and downloaded dependencies out of commits.
- Document the workload, platform and measurements for [performance changes](docs/guide.md#verify-and-benchmark).

## Windows packaging

Use a clean x64 CPython 3.12 distribution for the [Windows build](docs/guide.md#windows-desktop-build). The launcher bundles standard library files from the build interpreter. Avoid repackaging another application's runtime. Run `uv run python -m pytest scripts/windows/verify.py -q` and inspect the embedded archive before distribution.
