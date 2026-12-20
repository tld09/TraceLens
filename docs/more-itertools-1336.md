# How did an empty list turn into `[None]`?

An empty list should give a replacement function nothing to replace. In [more-itertools 11.1.0](https://pypi.org/project/more-itertools/11.1.0/), changing the window size from one to two made the function call user code with a value nobody supplied.

```python
from more_itertools import replace

def never(*values):
    return False

list(replace([], never, [9], window_size=1))  # []
list(replace([], never, [9], window_size=2))  # [None]
```

This is a replay of [issue #1336](https://github.com/more-itertools/more-itertools/issues/1336). The upstream project [already fixed it](https://github.com/more-itertools/more-itertools/commit/af341af7fd98bd77246930eed7260ee64f83201e). The [replay script](../scripts/replay_more_itertools.py) runs the released library and applies the same one-line change to a temporary copy.

## Work backward from the failing assertion

The test records every call to `never` and checks that both the result and the call log stay empty. TraceLens runs the test twice on the original release. Width one passes. Width two returns `[None]` and the call log contains `[(None,)]`.

That call log rules out a bug confined to building the final list. The extra item already existed when `replace` called the predicate. In the width-two recording, step back from the assertion to the condition that calls it.

| Where to look in `more_itertools/more.py` | What the failing run recorded |
| --- | --- |
| Line 3435, just before calling the predicate | `args` is `(None,)`. A tuple with one item is truthy, even when the item is `None`. |
| Line 3427, where `args` is built | The filter removes a private padding object from the window. The second item survives. |
| Line 1057, where `windowed` yields that window | The pair contains the padding object and `None`. The generator filled a missing slot with its default value. |

With width two, `replace` adds one padding object to the empty input. That leaves a window one item short. The two functions use different padding values, and the filter recognizes only one of them.

## Fix the handoff

Use the same padding object in both functions at line 3421. Filtering out every `None` would silently drop a legitimate item from input like `[None]`.

```diff
-    windows = windowed(it, window_size)
+    windows = windowed(it, window_size, fillvalue=_marker)
```

Now hold the input **and** width constant. The screenshot compares the repaired code on the left with the original release on the right. Look at **Variables → w[1]**. On the left both slots point to the same object. On the right the second slot holds Python's `None`, displayed as `null`.

![TraceLens shows the repaired run with zero arguments and the original run with one null argument before the predicate call](images/more-itertools-1336.png)

| Recorded value at width two | Repaired | Original |
| --- | --- | --- |
| Window yielded by `windowed` | `(marker, marker)` | `(marker, None)` |
| Arguments after filtering | `()` | `(None,)` |
| Predicate calls | 0 | 1 |
| Result | `[]` | `[None]` |

TraceLens flags the change in argument count and suggests line 3427 as the possible writer. Its diagnosis has low confidence. Stepping back to the generator yield explains why the filter received different values and why the fix belongs at the call site.

## Replay it locally

From a [TraceLens source checkout](../README.md#try-it) with uv and CPython 3.12, run

```sh
uv run --locked python scripts/replay_more_itertools.py --suite
```

The command downloads the [11.1.0 source archive](https://pypi.org/project/more-itertools/11.1.0/#files), verifies its SHA-256 and runs third-party Python code with your account's permissions. Review the code before running it. For offline use with dependencies already installed, pass `--archive PATH_TO_TAR_GZ`. No copy of the library is installed into your environment.

**Two failures are intentional.** Both comparisons with the original width-two code should report a test regression. The width-one control and repaired width-two run should agree on the result and call log. The script checks the recorded values and exits with an error on unexpected results.

On Windows with CPython 3.12, both local regression tests and **886 upstream tests passed** on the repaired copy. The regression checks cover widths one through three, predicates that return either boolean, and the difference between empty input and a real `None` item.

### Explore the recording

After [building the browser interface](../README.md#explore-the-recording-in-a-browser), open the saved history with

```sh
uv run tracelens --db .tracelens/issue-1336.sqlite serve --root examples
```

The newest session opens at the comparison in the screenshot. Choose **First divergence**, inspect `args` and `w`, then use **Previous event** to reach the yield in `windowed`. In **History**, choose **width-1 → width-2** for the original failure or **width-1 → repaired** to verify the result. The temporary source trees are removed after the replay. The database retains the archived source and events.
