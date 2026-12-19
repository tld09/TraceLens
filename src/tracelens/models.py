from __future__ import annotations

import sys
from dataclasses import dataclass, field
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

type Data = dict[str, Any]


class Settings(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    mode: Literal["detailed", "function", "checkpoint", "watch"] = "detailed"
    watch: list[str] = []
    globals: list[str] = []
    redact: list[str] = ["*password*", "*secret*", "*token*", "*api_key*"]
    include: list[str] = []
    exclude: list[str] = []
    functions: list[str] = []
    modules: list[str] = []
    threads: list[str] = []
    events: list[
        Literal["call", "line", "return", "yield", "unwind", "checkpoint", "exception", "opcode"]
    ] = []
    opcodes: bool = False
    timeout: float = Field(15, gt=0, le=3600)
    max_events: int = Field(20000, ge=1, le=500000)
    max_bytes: int = Field(32_000_000, ge=512, le=512_000_000)
    max_output: int = Field(100000, ge=32, le=5000000)
    depth: int = Field(6, ge=1, le=20)
    width: int = Field(50, ge=1, le=500)
    snapshot_bytes: int = Field(32768, ge=256, le=1000000)
    max_objects: int = Field(30000, ge=1, le=500000)
    args: list[str] = []
    env: dict[str, str] = {}
    interpreter: str = sys.executable
    entry: str = "main.py"
    cwd: str = "."
    seed: int = Field(42, ge=0, le=4294967295)
    test: str | None = None
    collect: bool = False
    contracts: list[
        Literal[
            "watch",
            "checkpoint",
            "return",
            "exception",
            "stdout",
            "stderr",
            "exit",
            "tests",
            "flow",
            "alias",
        ]
    ] = ["checkpoint", "watch", "stdout", "exit", "tests"]
    ignore: list[str] = []
    tolerance: float = Field(0, ge=0)
    window: int = Field(128, ge=8, le=2048)
    retention: int = Field(100, ge=1)


@dataclass(slots=True)
class Event:
    seq: int
    ns: int
    kind: str
    file: str
    line: int
    function: str
    name: str
    frame: int
    thread: int
    stack: list[str]
    previous: int | None
    snapshot: Data
    checkpoint: str | None = None
    occurrence: int = 0
    offset: int | None = None


@dataclass(slots=True)
class Run:
    target: str
    code: int
    duration: float
    stdout: str
    stderr: str
    status: str
    count: int = 0
    limited: list[str] = field(default_factory=list)
    tests: dict[str, str] = field(default_factory=dict)
