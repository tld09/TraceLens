from collections.abc import Iterable

from .comparison import PATH_LIMIT, paths
from .models import Data, Event


def delta(previous: Data, current: Data) -> Data:
    result: Data = {}
    for path in previous.keys() | current.keys():
        a, b = previous.get(path, {}), current.get(path, {})
        if a == b:
            continue
        change = (
            "assigned"
            if not a
            else "deleted"
            if not b
            else "reassigned"
            if a.get("ref") != b.get("ref")
            else "mutated"
            if b.get("ref")
            else "updated"
        )
        result[path] = {"kind": change, "before": a, "after": b}
        parent = path
        while "." in parent or "[" in parent:
            parent = parent[: max(parent.rfind("."), parent.rfind("["))]
            if (
                parent in previous
                and previous[parent] == current.get(parent)
                and previous[parent].get("ref")
            ):
                result.setdefault(
                    parent,
                    {"kind": "nested change", "before": previous[parent], "after": current[parent]},
                )
    return result


def investigate(events: Iterable[Event]) -> Iterable[tuple[Event, Data]]:
    frames: dict[int, Data] = {}
    for e in events:
        current = paths(e.snapshot)
        if len(current) >= PATH_LIMIT:
            e.snapshot.setdefault("unknown", "path limit")
        yield e, delta(frames.get(e.frame, {}), current)
        if e.kind in ("return", "unwind"):
            frames.pop(e.frame, None)
        else:
            frames[e.frame] = current


def diagnose(rows: Iterable[Data]) -> Data:
    shared: dict[tuple[int, str], Data] = {}
    clues: dict[str, Data] = {}
    # A rewritten assignment can appear as removed and inserted in the same gap.
    # Only infer a missing update if its destination was not also written there.
    removed: dict[str, Data] = {}
    missing: dict[str, Data] = {}
    inserted: set[str] = set()
    stream = iter(rows)
    for row in stream:
        kind = row.get("kind")
        method = row.get("method")
        if method in ("inserted", "removed"):
            if kind == "exception":
                clues["exception regression"] = row
            if row.get("current") == "If":
                clues["conditional regression"] = row
            if row.get("current") in ("For", "While"):
                clues["loop"] = row
            if row.get("current") in ("Assign", "AugAssign", "AnnAssign"):
                if method == "removed":
                    removed.update((name, row) for name in row.get("writes", []))
                else:
                    inserted.update(row.get("writes", []))
        else:
            for name, assignment in removed.items():
                if name not in inserted:
                    missing[name] = assignment
            removed.clear()
            inserted.clear()
        if kind == "call" and row.get("b"):
            clues["entry"] = row

        for change in row["changes"]:
            if change["kind"] == "alias" and change["after"]:
                for key in ("path", "other"):
                    shared.setdefault(
                        (row["frame"], change[key]),
                        dict(
                            change,
                            event=row["b"],
                            line=row.get("writer"),
                            file=row.get("file"),
                            statement=row.get("statement"),
                        ),
                    )
        if not row["violation"]:
            continue
        problem = next(c for c in row["changes"] if c["contract"])
        path = problem["path"]
        result: Data = dict(
            category="unknown behavioral divergence",
            confidence="low",
            event=row["b"],
            baseline=row["a"],
            checkpoint=row["checkpoint"],
            problem=problem,
            file=row.get("file"),
            line=row.get("writer"),
            evidence=[],
            limitation="The first observed difference may follow an earlier cause. Writer locations are inferred.",
        )
        result["explanation"] = (
            f"{path} changed from {problem['before']!r} to {problem['after']!r}."
        )
        if problem["kind"] == "size":
            result["explanation"] = (
                f"{path} contains {problem['after']} entries in the candidate and {problem['before']} in the baseline."
            )
        if row.get("statement"):
            result["statement"] = row["statement"]
        if problem["kind"] in ("removed", "inserted"):
            for nearby in stream:
                if nearby.get("a") and nearby.get("b"):
                    break
                if nearby.get("kind") == "exception":
                    clues["exception regression"] = nearby
                    break
        category = ""
        clue: Data = {}
        if problem["kind"] == "type":
            category = "type regression"
        elif "exception regression" in clues and (
            problem["kind"] in ("exit", "removed", "inserted") or path == "exception"
        ):
            category = "exception regression"
        elif (
            "loop" in clues
            and type(problem["before"]) is int
            and type(problem["after"]) is int
            and abs(problem["before"] - problem["after"]) == 1
        ):
            category = "off-by-one error"
            clue = clues["loop"]
        elif "conditional regression" in clues:
            category = "conditional regression"
        elif path in missing:
            category = "missing state update"
            clue = missing[path]
        elif path.startswith("$return"):
            category = "incorrect return value"
        elif problem["kind"] == "stdout" and sorted(problem["before"].splitlines()) == sorted(
            problem["after"].splitlines()
        ):
            category = "ordering regression"
        elif (
            problem["kind"] == "size"
            and clues.get("entry", {}).get("frame") == row.get("frame")
            and row.get("statement")
            and path.split(".")[0] in row["statement"]
        ):
            category = "accidental mutation"
        if category:
            clue = clue or clues.get(category) or row
            result.update(
                category=category,
                confidence="medium",
                evidence=[
                    dict(
                        event=clue.get("b"),
                        baseline=clue.get("a"),
                        file=clue.get("file"),
                        line=clue.get("location"),
                        method=clue["method"],
                        statement=row.get("statement"),
                    )
                ],
            )
        alias = shared.get((row.get("frame", -1), path))
        if (
            alias
            and row.get("b")
            and any(
                c["kind"] == "alias"
                and c["after"]
                and c["path"] == alias["path"]
                and c["other"] == alias["other"]
                for c in row["changes"]
            )
        ):
            nested = "[" in path and "[" in alias["other"]
            result.update(
                category="shallow copy regression" if nested else "mutable aliasing",
                confidence="medium" if nested else "high",
                evidence=[alias],
            )
            result["explanation"] += (
                f" {alias['other']} and {alias['path']} referenced one candidate object and separate baseline objects. A write through either path could affect both."
            )
        if row.get("method") == "checkpoint" and row.get("confidence") == "low":
            result["confidence"] = "low"
            result["limitation"] += (
                " Repeated checkpoint counts differ. Occurrences may represent different iterations."
            )
        return result
    return {}
