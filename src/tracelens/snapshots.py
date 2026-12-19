"""Copy only known storage layouts. No user iteration, equality or repr hooks."""

import hashlib
import json
import math
import types
from fnmatch import fnmatchcase
from itertools import islice
from typing import Any

from .identity import Identities
from .models import Data, Settings


def encode(value: object) -> str:
    return json.dumps(
        value, ensure_ascii=True, sort_keys=True, separators=(",", ":"), allow_nan=False
    )


def digest(value: object) -> str:
    return hashlib.sha256(encode(value).encode()).hexdigest()


def typename(cls: type) -> str:
    return str(type.__getattribute__(cls, "__qualname__"))[:160]


def attributes(value: object) -> Data | None:
    data: Data = {}
    found = False
    for base in type.__getattribute__(type(value), "__mro__"):
        namespace = type.__getattribute__(base, "__dict__")
        descriptor = namespace.get("__dict__")
        if type(descriptor) is types.GetSetDescriptorType:
            fields = descriptor.__get__(value, type(value))
            if type(fields) is dict:
                data.update(islice(fields.items(), 501))
                found = True
        for key, d in namespace.items():
            if type(d) is types.MemberDescriptorType:
                found = True
                try:
                    data[key] = d.__get__(value, type(value))
                except AttributeError:
                    pass
    return data if found else None


class Capture:
    def __init__(self, settings: Settings, ids: Identities):
        self.cfg = settings
        self.ids = ids
        self.objects: Data = {}
        self.remaining = settings.snapshot_bytes // 12

    def secret(self, name: str) -> bool:
        return any(fnmatchcase(name.lower(), p.lower()) for p in self.cfg.redact)

    def visit(self, x: Any, depth: int, name: str = "") -> Data:
        if self.secret(name):
            return {"unknown": "redacted"}
        self.remaining -= 1
        if self.remaining < 0 or depth > self.cfg.depth:
            return {"unknown": "limit"}
        cls = type(x)
        t = typename(cls)
        if x is None or cls is bool or cls is int or cls is str or cls is float or cls is bytes:
            if (
                cls is int
                and x.bit_length() > 4096
                or (cls is str or cls is bytes)
                and len(x) > min(4096, self.cfg.snapshot_bytes)
            ):
                return {"type": t, "unknown": "size"}
            if cls is bytes:
                x = x.hex()
            elif cls is float and not math.isfinite(x):
                x = str(x)
            self.remaining -= len(encode(x)) // 12
            return {"type": t, "value": x}
        if (
            cls is types.ModuleType
            or cls is types.FunctionType
            or isinstance(cls, type)
            and issubclass(cls, type)
        ):
            return {"type": t, "unknown": "opaque"}
        oid = self.ids.identify(x)
        if not oid:
            return {"unknown": "identity budget"}
        ref = {"ref": oid}
        if oid in self.objects:
            return ref
        node: Data = {"type": t, "fields": {}}
        self.objects[oid] = node
        fields = node["fields"]
        width = self.cfg.width
        if cls is list or cls is tuple or cls is set or cls is frozenset:
            node["size"] = len(x)
            values = list(islice(x, width))
            if cls is set or cls is frozenset:
                if all(
                    any(type(a) is safe for safe in (str, int, float, bool, bytes, type(None)))
                    and (type(a) is not int or a.bit_length() < 4096)
                    and (type(a) not in (str, bytes) or len(a) < 4096)
                    for a in values
                ):
                    values.sort(key=lambda a: (typename(type(a)), repr(a)[:4096]))
                else:
                    node["unknown"] = "unordered objects"
                    return ref
            for i, v in enumerate(values):
                if self.remaining < 0:
                    break
                fields[f"[{i}]"] = self.visit(v, depth + 1)
        else:
            mapping = x if cls is dict else attributes(x)
            if mapping is None:
                node["unknown"] = "opaque"
                return ref
            node["size"] = len(mapping)
            for k, v in islice(mapping.items(), width):
                if self.remaining < 0:
                    break
                if type(k) is str and len(k) < 512:
                    label = f"[{k!r}]" if cls is dict else "." + k
                elif type(k) is int and k.bit_length() < 1024 and cls is dict:
                    label = f"[{k}]"
                else:
                    node["unknown"] = "unsupported key"
                    continue
                fields[label] = self.visit(v, depth + 1, str(k))
        if len(fields) != node["size"]:
            node["unknown"] = "truncated"
        return ref

    def freeze(self, values: Data) -> Data:
        roots: Data = {}
        for key, value in islice(values.items(), self.cfg.width):
            if self.remaining < 0:
                break
            try:
                roots[key] = self.visit(value, 0, key)
            except (TypeError, ValueError, RuntimeError, AttributeError, OverflowError) as err:
                roots[key] = {"unknown": type(err).__name__}
        result: Data = {"roots": roots, "objects": self.objects}
        if len(roots) != len(values):
            result["unknown"] = "root limit"
        if len(encode(result)) > self.cfg.snapshot_bytes:
            return {"roots": {}, "objects": {}, "unknown": "snapshot size"}
        return result


def capture_snapshot(value: object) -> Data:
    return Capture(Settings(), Identities()).freeze({"value": value})
