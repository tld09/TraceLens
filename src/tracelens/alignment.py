from bisect import bisect_left
from collections import Counter
from collections.abc import Iterator, Sequence
from difflib import SequenceMatcher

from .analysis import SourceIndex
from .models import Event

type Pair = tuple[Event | None, Event | None, str, str]


def anchors(left: Sequence[Event], right: Sequence[Event]) -> list[tuple[int, int]]:
    """Longest ordered chain of unique checkpoint occurrences in O(k log k)."""
    positions = {
        (e.checkpoint, e.name, e.occurrence): j for j, e in enumerate(right) if e.checkpoint
    }
    tails: list[int] = []
    links: list[int] = []
    chain: list[tuple[int, int, int]] = []
    for i, e in enumerate(left):
        if not e.checkpoint:
            continue
        j = positions.get((e.checkpoint, e.name, e.occurrence))
        if j is None:
            continue
        r = bisect_left(tails, j)
        chain.append((i, j, links[r - 1] if r else -1))
        tails[r : r + 1] = [j]
        links[r : r + 1] = [len(chain) - 1]
    result = []
    cursor = links[-1] if links else -1
    while cursor >= 0:
        i, j, cursor = chain[cursor]
        result.append((i, j))
    return result[::-1]


def align(
    left: Sequence[Event],
    right: Sequence[Event],
    window: int = 128,
    sources: tuple[SourceIndex, SourceIndex] | None = None,
) -> Iterator[Pair]:
    def key(e: Event, side: int) -> tuple[object, ...]:
        base = (e.kind, tuple(e.stack[-3:]))
        if e.checkpoint:
            return (side, e.seq)
        if e.kind in ("call", "return", "exception", "yield", "unwind"):
            return base
        stmt = sources[side].get((e.file, e.line)) if sources else None
        if not stmt:
            return (side, e.seq)
        return (*base, stmt["signature"], e.offset)

    counts = [
        Counter((e.checkpoint, e.name) for e in events if e.checkpoint) for events in (left, right)
    ]
    x = y = 0
    for u, v in [*anchors(left, right), (len(left), len(right))]:
        while x < u or y < v:
            a = left[x : min(x + window, u)]
            b = right[y : min(y + window, v)]
            matcher = SequenceMatcher(
                None, [key(e, 0) for e in a], [key(e, 1) for e in b], autojunk=False
            )
            i = j = 0
            for m, n, length in matcher.get_matching_blocks():
                for e in a[i:m]:
                    yield e, None, "removed", "unmatched"
                for e in b[j:n]:
                    yield None, e, "inserted", "unmatched"
                for k in range(length):
                    e = a[m + k]
                    method = "statement" if e.kind in ("line", "opcode") else "function"
                    yield e, b[n + k], method, "medium"
                i, j = m + length, n + length
            x += len(a)
            y += len(b)
        if u < len(left):
            label = left[u].checkpoint
            assert label is not None
            anchor = (label, left[u].name)
            # An extra iteration can shift every subsequent ordinal in this group.
            confidence = "high" if counts[0][anchor] == counts[1][anchor] else "low"
            yield left[u], right[v], "checkpoint", confidence
            x, y = u + 1, v + 1
