# TraceLens architecture

```mermaid
flowchart LR
  CLI --> Coordinator
  Browser --> API --> Coordinator
  Coordinator --> A[Baseline child]
  Coordinator --> B[Candidate child]
  A --> Spool
  B --> Spool
  Spool --> SQLite
  SQLite --> Alignment --> Comparison --> Evidence
  Evidence --> SQLite
  SQLite --> API
  SQLite --> CLI
```

The Python library owns data collection and analysis. Both clients call the same library. Children run with filtered environments in separate working copies. A private bounded event stream separates target output from observations. A parent validates and ingests completed observations. Running untrusted code still requires an external sandbox.

## Model contracts

- Run configuration describes roots, entry point, arguments, interpreter, inclusion and resource limits. A run records status, output, duration and a sequence of events. A session binds one or two runs to their archived sources and analysis.
- An event key combines run ID and sequence. Its timestamp is monotonic within that process. Location, qualified name, frame, thread, stack and checkpoint occurrence describe context. A line event describes state **before** its statement. The preceding line in the same frame is a possible writer, including effects of callees. Exception unwinds and generator yields require separate treatment.
- Each snapshot maps names to typed scalar nodes or logical references, with a table of object definitions. Redacted, opaque and truncated values carry explicit markers. Never invoke arbitrary repr, properties or pickling. Cycles become edges. Structural comparison follows edges with visited pairs. Identity is local to a run.
- Alignment pairs optional event IDs with method and confidence. Explicit checkpoints take precedence over inferred structural matches. Unmatched regions remain visible. A difference carries a path, before and after evidence and contract status. A diagnosis links observations to possible earlier writers. Temporal proximity alone cannot prove causality.

## Risks and verification

Strong references prevent address reuse but affect lifetime and memory. Bound the identity table and flag loss. Sorting unordered values, unstable names, missing checkpoints, thread scheduling, decorators and repeated statements complicate alignment. Never treat missing evidence as proof of equality. Exercise recursive graphs, mutation after capture, loop insertion, exceptions, timeouts and equivalent refactors. Keep source excerpts with sessions because the working tree may change. Redaction of variables cannot sanitize source and output. Avoid exposing arbitrary filesystem paths or interpreters through the browser.

## Runtime lifecycle

```mermaid
sequenceDiagram
    participant P as Parent
    participant C as Child
    participant T as Target
    participant D as SQLite
    P->>P: Copy project and archive Python source
    P->>C: Start interpreter with filtered environment
    P->>C: Send settings and close stdin
    C->>T: Start script or pytest
    loop Project events
        T->>C: CPython trace callback or explicit checkpoint
        C->>C: Select roots, freeze graph, append NDJSON
    end
    C->>P: Process status and bounded output
    P->>D: Ingest observations and deltas
    P->>D: Align metadata, load matched graphs, save evidence
```

The parent executes the baseline first and the candidate second. No module cache or Python heap crosses that boundary. The source copy lets normal relative file writes land in a disposable location. The parent continuously drains stdout and stderr with bounded buffers. A synchronous spool avoids an unbounded queue and keeps normal target output separate from trace records. The timeout covers the interpreter, including imports. Copying, Git extraction and analysis have separate costs. The trace limit stops recording while the target can continue. A timeout or forced stop can leave a partial last line, which is excluded from ingestion.

Every worker sets the standard random seed and PYTHONHASHSEED. Python dependencies come from the selected interpreter. The target receives no interactive stdin. Paths, process IDs, clocks, threads, external data sources and additional RNGs remain observable differences. The host can list threads by name for inclusion. The store uses numeric thread IDs only as run-local metadata.

## Reading an event

Consider a frame that executes `x = []`, `x.append(7)` and `return x`. The first line event may have no x. The second sees the empty list. The third sees the list containing 7. A return event additionally records the returned value. Attributing the append to the return line would move the investigation one statement too far. Recorder maintains the last and preceding line in each frame. At a checkpoint callback it skips the line that just invoked the checkpoint. Multiple statements on one line and side effects within the checkpoint call itself are ambiguous. A possible writer can also be the call into a mutating callee.

A return callback may indicate a suspended generator or an unwind. The recorder checks the current bytecode operation and labels yield, return or unwind. Exception observations include exception class and base exception arguments even when the exception is handled. This is CPython-dependent and should be tested when upgrading interpreters.

## Value graphs and identity

The root dictionary maps names to JSON scalar descriptors or references. A separate table holds each reachable compound object once per snapshot. Attributes use dot labels. Sequence entries use bracketed indices. String and integer mapping keys get distinct labels. A reference is registered before descending into fields, so a cycle terminates. The encoder reads built-in containers and concrete instance dictionaries and slots. Exact primitive sets are sorted with type-aware keys where possible. Unsupported keys, objects, cycles, redactions and budget limits have distinct representations. The detached data contains no live target values. Its canonical JSON is hashed using SHA-256. Equal encodings including logical IDs can reuse storage. Structurally equivalent values with different IDs may occupy separate rows.

Logical IDs are assigned on first encounter. The worker keeps a strong reference, preventing address reuse while recorded. When capacity is exhausted unknown identities remain unknown. Memory retention and delayed finalizers are real semantic costs. To compare sharing, group paths by logical ID separately on each side. The symmetric difference between the two groups for a path gives its changed alias neighbors. IDs from independent processes never establish correspondence. A structural walk visits each path, stopping on ancestor cycles and at 2,000 expanded paths. Alias output is limited to 64 differences per row. Equal but separately allocated primitive values have no tracked identity. A nested change propagates to its parent path's history without proving the parent itself was directly mutated.

## Correspondence and contracts

1. Index checkpoint names, qualified functions and occurrence numbers on the candidate. Replace matching baseline anchors with candidate positions. A longest increasing subsequence gives a noncrossing chain in O(k log k) time and O(k) space for k checkpoint occurrences. Repeated names use qualified-function counts across the run. Reordering or inserting another same-name observation can shift those counts.
2. Within each gap, use bounded windows and SequenceMatcher on event kind and trailing stack context. Lines additionally use AST statement keys with normalized assignment targets or syntax dumps. The alignment carries method and confidence. Calls, returns and repeated statements use observed order. Sequential windows bound matcher memory, with quadratic work possible inside a window. A shift larger than the window can prevent later matches until the next anchor.
3. For each match, read snapshots lazily and compare type, size, scalar and nested path evidence. Changed aliases are a separate signal. Missing checkpoint anchors and optional flow contracts can make unmatched events significant. Process outcomes follow the event stream as a separate row because exact write times of stdout and stderr are unknown. The first violation is the first aligned contract difference in this ordering.
4. The explanation pass maintains earlier alias observations within each candidate frame. An enduring changed relation can strengthen an alias diagnosis. Other rules use exception events, changed branch or loop observations, assignment omissions, return paths and output ordering. The classifier explains the first violation. It does not compute a minimal causal slice. A one-unit discrepancy plus a loop difference is a clue, not proof of an indexing error.
5. The event API combines AST read and write sets and lexical control parents with recorded deltas, references, entry locals and returns. Static edges represent possible dependencies. Runtime state transitions are observations. Entry locals may include closure variables and implicit arguments. Calls through descriptors, dispatch, intermediate C code and cross-thread writes can defeat attribution. The graph view shows concrete object edges and call paths. History and evidence links support manual backward investigation.

## Persistence and scaling

Schema migrations use PRAGMA user_version. Version 1 creates the following tables and version 2 adds snapshot, session time and event-kind indexes. A session, runs and alignments commit together. Watch histories index changed paths. Session deletion cascades, then unreferenced snapshot graphs are collected.

| Table | Contents and key |
| --- | --- |
| projects, sessions | Root path, ID, timestamp, non-secret configuration subset, outcome, earliest index, diagnosis, analysis duration |
| runs, sources | Session and side, output, exit code, test outcomes, wall time, file and archived text |
| events | Session, side and sequence, frame and stack metadata, location, checkpoint, graph hash and per-frame deltas |
| snapshots, objects, edges | Canonical graph by digest, logical object types and root or field relationships |
| history | Changed path to event coordinate |
| alignment | Zero-based row with optional sequences, confidence, changes, contract flag and writer hints |

Ingestion batches 256 event rows. Analysis uses both arrays of event metadata plus a bounded matcher and transient snapshots. Metadata still scales linearly. JSON export streams from SQLite, while import currently parses a complete document. Source capture is capped at 1 MB per Python file and 8 MB total per run. Default trace caps are 20,000 events, 32 MB of NDJSON and 100 KB per output stream. Snapshot defaults are depth 6, 50 fields or items per object and 32 KiB encoded. These limits cannot bound arbitrary target allocation, file output, native code or child processes.

## Interface boundary

The server supports a single CLI-selected project root per process. POST /api/sessions requires a trusted-code acknowledgment and X-TraceLens header with value local. A job ID identifies progress, an SSE stream and cancellation. The browser only requests archived source keys. No endpoint reads arbitrary source paths from the host. The server has no external authentication and must stay on loopback. A different UI can reuse the same request and event model.
