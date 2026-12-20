# TraceLens

**Find where two Python runs first disagree.** TraceLens records a script or pytest case twice, lines up the executions, and lets you step backward through the values and object references that led to a regression.

[Try it](#try-it) · [Case study](docs/more-itertools-1336.md) · [User guide](docs/guide.md) · [Architecture](ARCHITECTURE.md) · [Benchmarks](docs/guide.md#verify-and-benchmark) · [CI runs](https://github.com/tld09/TraceLens/actions/workflows/test.yml)

## Explain it like I'm five

Imagine two people baking a cake from almost identical recipes. One cake rises perfectly. The other comes out flat. Looking at the finished cakes, can you tell which step went wrong?

Now imagine watching both bakers side by side. You rewind until you see one reach for the baking powder while the other skips straight to mixing.

**TraceLens is a flight recorder for Python programs.** It records two runs so you can rewind, compare what happened at each step and look for the decision that explains the different results.

Take an online store where emptying your cart also erases your receipt. TraceLens lets you look back at the moment the receipt was created. That's when you can see that the cart and the receipt share the same shopping list. Clearing one empties both.

![TraceLens compares checkout implementations side by side, highlighting the missing copy, the changed receipt, and the first divergence on the timeline](docs/images/checkout.png)

**[How did an empty list turn into `[None]`?](docs/more-itertools-1336.md)** Replay a real bug in `more-itertools` 11.1.0. Follow one unexpected value back to its source, then verify the upstream fix against 886 tests.

## Why did clearing the cart erase the receipt?

A [checkout refactor](examples/checkout/candidate.py#L18-L21) drops a single call to `.copy()`. The receipt looks correct when it's created. The test only fails later, after the cart has been cleared.

```diff
- receipt = Receipt(items=cart.items.copy())
+ receipt = Receipt(items=cart.items)
  checkpoint("receipt.created")
  cart.items.clear()
```

At `receipt.created`, both receipts contain `["apple", "orange"]`. The [reference graph](docs/images/references.png) already shows the difference. The baseline has two lists. In the candidate, the cart and receipt point to the same list.

The next recorded line after `clear()` shows **two items in the baseline receipt and zero in the candidate**. TraceLens links that observation back to the assignment on line 18 and flags line 20 as the likely writer. Restoring the copy makes [the test pass](examples/checkout/candidate_fixed.py#L16-L30).

## Try it

Use [uv](https://docs.astral.sh/uv/) and CPython 3.12–3.15. Run the example from a fresh clone.

```sh
git clone https://github.com/tld09/TraceLens.git
cd TraceLens
uv sync --locked --python 3.12
uv run tracelens compare examples/checkout/baseline.py examples/checkout/candidate.py --config examples/checkout/tracelens.toml
```

Look for `mutable aliasing` and `Possible writer candidate.py 20 cart.items.clear()`. Replace `candidate.py` with `candidate_fixed.py` and run again. Both tests should pass with `No observed contract differences.`

### Explore the recording in a browser

Build the interface with Node.js 24 and pnpm 11. The CLI works without them.

```sh
pnpm --dir frontend install --frozen-lockfile
pnpm --dir frontend run build
uv run tracelens serve --demo --port 0
```

Open the printed local URL. The demo has its own history. Choose **Run comparison** and review the trust prompt. Select **First divergence**, then **Earlier evidence**. Open **References** at `receipt.created` to see the shared list.

> **Development preview · 0.1.0**
>
> Run trusted code only. Child processes have your account's permissions. Recordings can include source, output and secrets. Read the [security notes](SECURITY.md) before opening a project.

## How it works

| Engineering problem | Implementation |
| --- | --- |
| A later mutation can erase earlier evidence. | The [recorder](src/tracelens/instrumentation.py) captures bounded [object graphs](src/tracelens/snapshots.py) that preserve sharing and cycles at each observation. |
| Line numbers move during a refactor. | [Alignment](src/tracelens/alignment.py) finds the longest ordered chain of matching checkpoints, then compares statement signatures and call context in bounded windows. |
| A changed value can have several possible causes. | [Diagnostics](src/tracelens/diagnostics.py) distinguish observed differences from inferred writers and link back to earlier evidence. |
| Investigations need to survive a restart. | [SQLite storage](src/tracelens/storage.py) keeps archived source and deduplicated snapshots. A [FastAPI server](src/tracelens/api.py) feeds the [React and TypeScript workspace](frontend/src). |

Matching between checkpoints is approximate. A clean comparison only covers the observations and checks you selected. See the [design trade-offs](docs/decisions.md) and [known limits](docs/guide.md#limits-and-further-reading).

## Verification

The [test suite](tests) covers object identity, trace limits, Git revisions, pytest execution, and browser navigation. The [benchmark](benchmarks/run.py) measures four recording modes on the same workload. To reproduce the checks after building the interface, run

```sh
uv run playwright install chromium
uv run pytest --cov=tracelens
uv run python benchmarks/run.py
```

[CLI and Git usage](docs/guide.md#cli-reference) · [Windows desktop build](docs/guide.md#windows-desktop-build) · [Contributing](CONTRIBUTING.md) · [MIT license](LICENSE)
