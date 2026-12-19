"""Static statement evidence for navigation. AST reads are possibilities."""

import ast

from .models import Data

type SourceIndex = dict[tuple[str, int], Data]


def analyze(sources: dict[str, str]) -> SourceIndex:
    index: SourceIndex = {}
    for file, body in sources.items():
        try:
            tree = ast.parse(body)
        except (ValueError, SyntaxError, RecursionError):
            continue
        lines = body.splitlines()
        for node in ast.walk(tree):
            if not isinstance(node, ast.stmt):
                continue
            kind = type(node).__name__
            branch = isinstance(node, (ast.If, ast.While, ast.For))
            parts = (
                [node]
                if not isinstance(
                    node,
                    (
                        ast.ClassDef,
                        ast.FunctionDef,
                        ast.AsyncFunctionDef,
                        ast.If,
                        ast.For,
                        ast.While,
                        ast.Try,
                        ast.With,
                    ),
                )
                else [n for n in ast.iter_child_nodes(node) if not isinstance(n, ast.stmt)]
            )
            names = [
                c
                for part in parts
                for c in ast.walk(part)
                if isinstance(c, (ast.Name, ast.Attribute))
            ]
            reads = sorted({ast.unparse(c) for c in names if isinstance(c.ctx, ast.Load)})
            writes = sorted({ast.unparse(c) for c in names if isinstance(c.ctx, ast.Store)})
            signature = kind + ":" + (",".join(writes) or "|".join(ast.dump(p) for p in parts))
            index.setdefault((file, node.lineno), {}).update(
                signature=signature,
                kind=kind,
                text=lines[node.lineno - 1].strip(),
                reads=reads,
                writes=writes,
                branch=branch,
            )
            if branch:
                for child in ast.walk(node):
                    if child is not node and isinstance(child, ast.stmt):
                        index.setdefault((file, child.lineno), {})["control"] = node.lineno
    return index


def dependencies(info: Data, delta: Data, kind: str) -> list[Data]:
    edges: list[Data] = []
    for label, key in [("READS_FROM", "reads"), ("WRITES_TO", "writes")]:
        edges.extend(dict(relation=label, target=k, basis="AST") for k in info.get(key, []))
    if "control" in info:
        edges.append(dict(relation="CONTROL_DEPENDS_ON", target=info["control"], basis="AST"))
    for name, d in delta.items():
        if d["kind"] == "mutated":
            edges.append(dict(relation="MUTATES", target=name, basis="observed state change"))
        if "ref" in d["after"]:
            edges.append(
                dict(relation="REFERENCES", target=d["after"]["ref"], source=name, basis="observed")
            )
        if kind == "call":
            edges.append(dict(relation="PASSES_ARGUMENT", target=name, basis="entry local"))
        if name == "$return":
            edges.append(dict(relation="RETURNS", target=name, basis="observed"))
    return edges
