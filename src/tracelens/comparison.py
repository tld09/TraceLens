from collections.abc import Callable, Iterator, Sequence
from fnmatch import fnmatchcase

from .alignment import align
from .analysis import SourceIndex
from .models import Data, Event, Settings

PATH_LIMIT = 2000


def paths(snapshot: Data) -> Data:
    result: Data = {}

    def walk(path: str, item: Data, seen: set[str]) -> None:
        if len(result) >= PATH_LIMIT:
            return
        oid = item.get("ref")
        if not oid:
            result[path] = item
            return
        node = snapshot["objects"][oid]
        result[path] = {**{k: v for k, v in node.items() if k != "fields"}, "ref": oid}
        if oid in seen:
            return
        for key, child in node["fields"].items():
            walk(path + key, child, seen | {oid})

    for key, value in snapshot["roots"].items():
        walk(key, value, set())
    return result


def watched(path: str, cfg: Settings) -> bool:
    return any(path == w or path.startswith((w + ".", w + "[")) for w in cfg.watch)


def differences(a: Data, b: Data, cfg: Settings, event: Event) -> list[Data]:
    changes: list[Data] = []
    uncertain = {key for graph in (a, b) for key, v in graph.items() if "unknown" in v}
    for key in sorted(a.keys() | b.keys()):
        if any(fnmatchcase(key, p) or key.startswith((p + ".", p + "[")) for p in cfg.ignore):
            continue
        x, y = a.get(key, {}), b.get(key, {})
        if (
            "unknown" in x
            or "unknown" in y
            or (
                (not x or not y)
                and any(key.startswith((prefix + ".", prefix + "[")) for prefix in uncertain)
            )
        ):
            continue
        before = x.get("value", x.get("size"))
        after = y.get("value", y.get("size"))
        if not x or not y:
            kind = "added" if not x else "missing"
        elif x["type"] != y["type"]:
            kind = "type"
            before, after = x["type"], y["type"]
        elif before == after or (
            x["type"] == "float"
            and isinstance(before, float)
            and isinstance(after, float)
            and abs(before - after) <= cfg.tolerance
        ):
            continue
        else:
            kind = "size" if "size" in x else "value"
        contract = (
            (
                event.kind == "checkpoint"
                and "checkpoint" in cfg.contracts
                and (not cfg.watch or watched(key, cfg))
            )
            or ("watch" in cfg.contracts and watched(key, cfg))
            or ("return" in cfg.contracts and key.startswith("$return"))
            or ("exception" in cfg.contracts and key.startswith(("$exception", "$args")))
        )
        changes.append(dict(path=key, kind=kind, before=before, after=after, contract=contract))
    return changes


def aliases(a: Data, b: Data, cfg: Settings) -> list[Data]:
    keys = sorted(
        [
            key
            for key in a.keys() & b.keys()
            if a[key].get("ref")
            and b[key].get("ref")
            and "unknown" not in a[key]
            and "unknown" not in b[key]
            and b[key]["type"] not in ("tuple", "frozenset")
            and not any(fnmatchcase(key, p) for p in cfg.ignore)
        ]
    )
    result = []
    from collections import defaultdict

    groups: dict[tuple[str, str], set[str]] = defaultdict(set)
    for k in keys:
        groups["a", a[k]["ref"]].add(k)
        groups["b", b[k]["ref"]].add(k)
    for x in keys:
        candidates = groups["a", a[x]["ref"]] ^ groups["b", b[x]["ref"]]
        for y in sorted(candidates):
            if y <= x:
                continue
            old = a[x]["ref"] == a[y]["ref"]
            new = b[x]["ref"] == b[y]["ref"]
            if old != new:
                result.append(
                    dict(
                        kind="alias",
                        path=y,
                        other=x,
                        before=old,
                        after=new,
                        contract="alias" in cfg.contracts,
                    )
                )
                if len(result) >= 64:
                    return result
    return result


def compare(
    left: Sequence[Event],
    right: Sequence[Event],
    cfg: Settings,
    load: Callable[[str, int], Data] | None = None,
    sources: tuple[SourceIndex, SourceIndex] | None = None,
) -> Iterator[Data]:
    for a, b, method, confidence in align(left, right, cfg.window, sources):
        event = b or a
        assert event
        changes: list[Data] = []
        if a and b:
            first = load("a", a.seq) if load else a.snapshot
            second = load("b", b.seq) if load else b.snapshot
            x, y = paths(first), paths(second)
            if not (
                first.get("unknown")
                or second.get("unknown")
                or len(x) >= PATH_LIMIT
                or len(y) >= PATH_LIMIT
            ):
                changes = differences(x, y, cfg, event) + aliases(x, y, cfg)
        elif event.checkpoint or event.kind == "exception" or "flow" in cfg.contracts:
            changes = [
                dict(
                    kind=method,
                    path=event.checkpoint or event.kind,
                    before=a is not None,
                    after=b is not None,
                    contract=(
                        "checkpoint"
                        if event.checkpoint
                        else "exception"
                        if event.kind == "exception"
                        else "flow"
                    )
                    in cfg.contracts,
                )
            ]
        current = sources[int(bool(b))].get((event.file, event.line), {}) if sources else {}
        yield dict(
            kind=event.kind,
            frame=event.frame,
            location=event.line,
            statement=sources[int(bool(b))].get((event.file, event.previous or 0), {}).get("text")
            if sources
            else None,
            current=current.get("kind"),
            writes=current.get("writes", []),
            writer=event.previous,
            file=event.file,
            a=a.seq if a else None,
            b=b.seq if b else None,
            method=method,
            confidence=confidence,
            checkpoint=event.checkpoint,
            changes=changes,
            violation=any(d["contract"] for d in changes),
        )
