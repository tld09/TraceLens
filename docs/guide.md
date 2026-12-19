# TraceLens user guide

TraceLens is a local differential execution debugger for CPython. It runs two versions of a script or pytest case in separate child interpreters and records what each version actually did. A conventional debugger can stop at an assertion. TraceLens lets you step backward through both recordings to find where the values first differed and which references existed before that change.

**0.1.0 is a development preview.** The trace, storage, comparison and rule engines run locally. No account, external service, or AI model is required. Only run code you trust. Read [SECURITY.md](../SECURITY.md) before selecting a project.

Start with [the source quickstart](../README.md#try-it) for a fresh clone. Run all source commands from the repository root.

## Use a locally built wheel

The packaged Python wheel includes the debugger, examples and offline browser workspace. Use standard CPython 3.12–3.15. Python, Git for revision comparisons and a modern browser are the only tools needed after installation. The optional desktop launcher targets Windows x64.

From a directory containing the wheel, create a private environment on macOS or Linux.

```sh
python3 -m venv .venv
.venv/bin/python -m pip install ./tracelens-0.1.0-py3-none-any.whl
.venv/bin/tracelens serve --demo --port 0
```

On Windows use `.venv\Scripts\python.exe` and `.venv\Scripts\tracelens.exe`. The first install needs access to Python packages. Open the printed loopback address, choose **Run comparison** and review the trusted-code prompt. The demo has its own `~/.tracelens/demo.sqlite`. Stop the server with Ctrl+C. Closing a browser tab leaves it running.

For your own trusted code, use `.venv/bin/tracelens --db ~/.tracelens/my-project.sqlite serve --root "/path/to/project" --port 0`. Use a separate private database per project. All history in the selected database is visible to anyone able to reach that server locally. Keep the environment and history outside the project. Install any dependencies the project needs in the same environment.

## Windows desktop build

After building the launcher using the steps below, double-click `dist\TraceLens.exe` on 64-bit Windows 10 or 11 with .NET Framework 4.8 and the Microsoft Edge WebView2 Runtime. The debugger opens in a resizable desktop window with its own taskbar icon. The first launch unpacks the bundled Python runtime, debugger, interface and examples under `%LOCALAPPDATA%\TraceLens\runtime`. Allow a few seconds. The embedded interface connects to a local Python engine on an available loopback port. Closing the window cancels active recording and stops that engine.

Press **Ctrl+O** or click the folder icon to open a trusted Python project in another TraceLens window. You can also drop the folder on the executable. **Export JSON** opens a Windows Save dialog. Run history is kept in `%LOCALAPPDATA%\TraceLens\history.sqlite`, separate from the development database. The executable contains no personal recordings. Git comparisons require Git on PATH. The bundled interpreter includes pytest and TraceLens's dependencies. For code requiring an existing virtual environment, use the source CLI with `--interpreter`.

The desktop build is unsigned. Close the desktop app before rebuilding. Use Windows x64 CPython 3.12 and run the following commands from the repository root after installing the source dependencies below. The build downloads and checks the pinned WebView2 SDK from NuGet on first use. The icon generation step is optional if the existing assets are unchanged.

```powershell
.\scripts\windows\icon.ps1
pnpm --dir frontend run build
.\.venv\Scripts\python.exe scripts/windows/build.py
$env:TRACELENS_CHROME = 'C:\Program Files\Google\Chrome\Application\chrome.exe'
.\.venv\Scripts\python.exe -m pytest scripts/windows/verify.py -q
```

For separate desktop histories and WebView2 data, launch `dist\TraceLens.exe --profile "C:\path to private profile" "C:\path to trusted project"`. Choose a private profile directory outside any project. Windows opened from this one use the same profile. All projects in one profile share history and retention. The extracted runtime is shared across profiles.

## Install from source

Use CPython 3.12–3.15 and uv. The graphical workspace additionally needs Node 24 and pnpm 11 at build time. Run from the repository root.

```sh
uv sync --locked
uv run tracelens --help
pnpm --dir frontend install --frozen-lockfile
pnpm --dir frontend run build
```

The Python CLI works after the first command. For a distributable wheel with the built interface, run `uv run python scripts/package.py`. Install the wheel with `uv tool install dist/tracelens-0.1.0-py3-none-any.whl`. A plain Python build omits the UI. Ensure the target's dependencies are installed in the selected interpreter, including Pydantic and pytest for test mode.

The built workspace includes local interactive API documentation at `/docs` and `/redoc`. Both URLs use Swagger UI. Without the frontend build they redirect to the OpenAPI schema. The documentation and debugger use separate bundles.

## Investigate a disappearing receipt

```sh
uv run tracelens compare examples/checkout/baseline.py examples/checkout/candidate.py --config examples/checkout/tracelens.toml
uv run tracelens serve --root examples
```

Open [the workspace](http://127.0.0.1:8765) and select the session in History if necessary. The first command runs the same named test in both files. The baseline passes. The refactor removes a list copy and the candidate fails. Follow this sequence in the recording.

1. Select **checkout.started**. Both shopping carts contain apple and orange.
2. Select **receipt.created**, then **References**. Two baseline list nodes correspond to a single candidate list with two incoming edges. Object numbers have meaning only within their own run.
3. Choose **First divergence**. Expand receipt in **Variables**. Its items have length two on the left and zero on the right. Select items, then **History** to revisit earlier observations.
4. Choose **Earlier evidence** to inspect the assignment on candidate line 18. **Possible writer** takes you to line 20, where the cart was cleared. The recording establishes shared identity and changed contents. The proposed cause is an inference.
5. Inspect **Terminal**, **Calls** and **Dependencies**. Use Alt+Left and Alt+Right for historical steps. There is no live runtime rewind. **Export JSON** includes the sources, event graphs, output and analysis.

Detailed mode sees the change at the line event just before the cart.cleared checkpoint. In checkpoint mode the first changed checkpoint itself is cart.cleared. Add `--contracts alias` to investigate reference topology as its own contract.

The run dialog accepts paths under the project root and a pytest selector. Leave the selector empty for script execution. For the two checkout files, enter `::test_checkout_preserves_receipt` and watch `cart.items, receipt.items`. For directories, set the relative entry point. The server exposes [interactive API docs](http://127.0.0.1:8765/docs) and [OpenAPI](http://127.0.0.1:8765/openapi.json).

![The reference graph shows two distinct baseline lists and a single shared candidate list at receipt.created](images/references.png)

## CLI reference

```sh
uv run tracelens record examples/history/main.py --watch items --json
uv run tracelens compare examples/checkout/baseline.py examples/checkout/candidate.py --watch cart.items --watch receipt.items
uv run tracelens compare examples/equivalent_refactor/baseline.py examples/equivalent_refactor/candidate.py --watch result --ci
uv run tracelens collect examples/checkout --test baseline.py
uv run tracelens inspect SESSION_ID --side b --event 34
uv run tracelens inspect SESSION_ID --index 39
uv run tracelens explain SESSION_ID
uv run tracelens export SESSION_ID --format json > comparison.json
uv run tracelens import comparison.json
uv run tracelens compare-sessions FIRST_ID SECOND_ID
uv run tracelens delete SESSION_ID
```

Event sequences begin at 1 per run. Alignment indices start at 0 in JSON and the CLI. The UI displays their one-based positions. Replay compares the candidate of each stored pair, or the sole run of a recording, under the new invocation's settings. Imported reports are reanalyzed. Import only trusted reports.

History defaults to `~/.tracelens/history.sqlite`. Place `--db PATH` before the command to select another database. Each new recording retains the most recent 100 sessions by default. Change this with `--retention`. Use a separate database per project when privacy boundaries matter. The server exposes the entire selected history.

**Export JSON** displays a privacy warning before **Download JSON**. On desktop choose a destination in the Save dialog. Exports contain plaintext source and execution evidence. Import rejects mismatched run sets and event counts. This check cannot establish a file's origin. Use trusted reports only. Import defaults to a 64 MiB file limit. Increase it explicitly for larger trusted exports with `tracelens import comparison.json --max-import-mib 128`. Parsing may use several times the file size in memory.

Use Tab to focus the Explorer, Inspector or Timeline divider. Arrow keys move the divider, Shift increases the step and Home or End sets the minimum or maximum panel size. When the number of repeated checkpoints differs across runs, the timeline marks their ordinal matches as low confidence.

### Git and CI

Run in a Git repository with TraceLens installed, or add `--repo PATH` to select the repository root.

```sh
tracelens refs
tracelens compare-git HEAD~1 HEAD --entry app.py
tracelens compare-git HEAD WORKTREE --entry app.py --watch result
tracelens test-compare --baseline main --candidate refactor --test tests/test_checkout.py::test_checkout_preserves_receipt --ci --json
```

TraceLens reads commits with git archive. WORKTREE includes untracked and ignored project files except skipped caches and links. Review the project before running. The original checkout stays in place. Git submodule contents, symlink archives, and external Git LFS downloads are unsupported.

Exit 0 means the recording or analysis completed. A target exiting unsuccessfully is recorded as evidence. In CI mode exit 1 indicates an observed contract violation or a failed single recording. Exit 2 indicates a configuration, runner, or data completeness problem, including a timeout or trace limit. Two identical failing tests can have no differential violation. Run ordinary test gates as well. Progress goes to stderr. Use `--json` for scriptable summaries.

A snapshot that reaches the 2,000-path comparison limit is treated as incomplete. Narrow the watched values and record again. A successful differential comparison can still include two failing programs. Check both exit codes and test outcomes.

### Choose the contract

See [the checkout configuration](../examples/checkout/tracelens.toml) and [Settings](../src/tracelens/models.py). TOML is loaded only with `--config`. CLI overrides replace corresponding lists. Repeat list switches. The defaults cover explicit checkpoints, watched values, script stdout, exit status and pytest outcomes. Pytest console output contains runner timing and is excluded from stdout comparisons. Optional contracts include return, exception, alias, stderr and flow. A flow contract includes unmatched events. Internal changes remain inspectable even when outside the contract.

```python
from tracelens import checkpoint

checkpoint("receipt.created", watch={"items": receipt.items})
```

Pass a string label and an optional dictionary. Without a configured watch filter, an explicit dictionary selects the checkpoint values. A configured watch filter selects local roots and limits contract comparison to matching paths. Use simple paths like `receipt.items`, `items[0]` and `record['count']`. The engine never evaluates arbitrary watch expressions. Set `--tolerance` for absolute float tolerance and `--ignore` to exclude paths. File, function, module and thread filters accept shell globs.

Use `--args=value` for each script argument, `--env NAME=value` for each environment addition, `--cwd` relative to the copied root, and `--seed` for random and hash seeds. Python scripts use the file's parent as the project root. For sibling packages above that directory pass a project directory and `--entry`. Selected environment names and argument values are omitted from persisted configuration. They may still appear in the execution evidence.

## Verify and benchmark

```sh
uv run playwright install chromium
uv run pytest --cov=tracelens --cov-report=term-missing
uv run ruff check src tests benchmarks scripts
uv run ruff format --check src tests benchmarks scripts
uv run mypy
uv run python benchmarks/run.py
```

Build the UI before the browser test. Set TRACELENS_CHROME to a local Chrome executable as an alternative to the Playwright download. Without a built UI or browser the browser test is skipped.

A Windows 11 run on CPython 3.12.14 measured **0.3745 seconds** for the untraced median of five fresh processes. The table shows the mean of two separately recorded executions of the same 300-iteration workload, watching result. Child wall time includes interpreter and import startup. Short runs are noisy. These ratios should not be applied to longer applications.

| Mode | Events/run | Seconds/run | Relative | Events/s | Parent peak bytes | DB bytes | Snapshots reused | Alignment ms |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| checkpoint | 6 | 0.3980 | 1.06× | 15 | 124715 | 114688 | 50.0% | 0.016 |
| function | 10 | 0.4610 | 1.23× | 22 | 124319 | 118784 | 55.0% | 0.040 |
| watch | 310 | 0.4455 | 1.19× | 696 | 748056 | 720896 | 51.1% | 3.449 |
| detailed | 922 | 0.4450 | 1.19× | 2072 | 1708377 | 1536000 | 83.6% | 3.794 |

Peak means Python allocations measured by tracemalloc in the coordinator. Child RSS and SQLite native memory are outside that metric. Reuse counts identical graph encodings over both runs. Alignment timing excludes database reads and AST parsing. Checkpoint mode minimizes records, function mode includes boundaries and exceptions, watch mode suppresses unchanged line snapshots, and detailed mode offers the best writer location evidence.

## Limits and further reading

- This is a trusted-code developer tool. Child processes can access your account's resources. Source, output and exceptions may contain secrets even when variable redaction is enabled.
- Thread interleavings, clocks, files, external services and RNGs outside Python random can differ. Generator resumptions create additional call events. Async task identity, native internals, separate process instrumentation, dynamic source, and background threads surviving script exit are incomplete or unsupported.
- The alignment is bounded and approximate between named anchors. Reordering, extra iterations and ambiguous names can change matches. A missing observation cannot prove equivalence. Classification and static dependencies are suggestions.
- The UI displays windows of 100 rows, up to 500 divergence shortcuts and 100 graph nodes. Filters apply to the visible window. The details and history panels are bounded. The desktop layout needs roughly 1060 pixels of width.
- See [architecture](../ARCHITECTURE.md), [decisions](decisions.md), [roadmap](../ROADMAP.md) and [contributing](../CONTRIBUTING.md). The project uses the [MIT license](../LICENSE).
