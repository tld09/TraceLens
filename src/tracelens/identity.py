"""Exact identity for the retained prefix. Never recycle a logical ID."""


class Identities:
    def __init__(self, limit: int = 30000):
        self.limit = limit
        self.entries: dict[int, tuple[object, str]] = {}

    def identify(self, obj: object) -> str | None:
        address = id(obj)
        if address in self.entries:
            return self.entries[address][1]
        if len(self.entries) >= self.limit:
            return None
        key = f"o{len(self.entries) + 1}"
        self.entries[address] = (obj, key)
        return key
