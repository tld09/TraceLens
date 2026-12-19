# Roadmap

The current release is a working preview. The next priorities follow the evidence from local testing.

1. Run the existing OS and Python matrix and address differences in tracing, subprocess cleanup, Git paths and browser startup. Add a native Windows job-object option and an external container runner.
2. Bound in-memory metadata for long sessions, support streaming import, improve watch-mode incremental capture and benchmark larger projects with child RSS and warm workloads. Reduce initial Monaco bundle cost.
3. Improve matching across shifted window boundaries, repeated checkpoints in concurrent calls, async task identity and one-to-many refactors. Evaluate a sys.monitoring backend against the same recorder tests.
4. Add transitive dependency slicing, explicit uncertainty for ambiguous writes, richer handled-exception comparisons and per-test reports for multi-case suites.
5. Expand graphical test discovery, project switching, cross-page search, graph paging and accessible small-screen navigation. Improve history separation between desktop projects.
