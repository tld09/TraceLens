# Changelog

## 0.1.0 · Development preview

### Recording and comparison

- Record trusted Python scripts and pytest cases in separate child interpreters, including Git revisions and working copies.
- Align events using named checkpoints, call context and statement structure. Flag ambiguous matches and incomplete traces.
- Inspect shared references, variable histories, test regressions and possible writers.

### Workspace and storage

- Explore recordings through a browser or the Windows desktop launcher. Navigate source, reference graphs and timelines with keyboard controls.
- Persist sessions in SQLite, export and reimport JSON, and compare stored executions.
- Run bundled examples with separate demo history and browse local API documentation.

### Verification

- Include [regression examples](examples), [automated tests](tests), an [installed wheel check](scripts/smoke.py) and a [benchmark](benchmarks/run.py).

See the [current limitations](docs/guide.md#limits-and-further-reading) and [roadmap](ROADMAP.md).
