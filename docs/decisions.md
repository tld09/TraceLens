# Architecture decisions

## 001 • Use CPython tracing in disposable child interpreters

A shared interpreter leaks imports and mutable globals. settrace provides frame locals and call events on supported interpreters. It adds substantial overhead. sys.monitoring may reduce this later. A child process provides a termination boundary, with no protection against hostile file or network access.

## 002 • Freeze graphs at observation time

Deepcopy and pickle may execute target hooks. A typed graph retains shared structure and cycles while allowing redaction, hard limits and explicit unknowns. Keep a bounded strong identity table per run because lists lack weak references and addresses can be reused. Accept changed finalizer timing.

## 003 • Prefer explicit observations to inferred matches

Line numbers drift and identical statements can repeat. Named checkpoints provide user-defined correspondence. Lower confidence matches help navigation. Default contracts focus on observed outputs and requested values. Include implementation changes separately.

## 004 • Local SQLite and an HTTP boundary

Use transactions, content hashes and indexed event coordinates for historical inspection. The browser and Windows desktop shell share one local web client. Browser execution needs an explicit trust action and a tightly scoped project root.
