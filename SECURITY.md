# Security and privacy

TraceLens runs arbitrary Python with your account's permissions. **Use trusted projects only.** This includes historical Git revisions, test collection, pytest configuration and local plugins. A child process and a temporary copy isolate interpreter state. They provide no security boundary against malicious code.

- Use a disposable VM or a separately managed restricted container for unfamiliar code. TraceLens has no built-in sandbox. A target can read or write absolute paths, start other processes, contact the network, replace tracing hooks or falsify evidence.
- The worker uses a short environment allowlist. Explicit environment additions and interpreter selection are trusted CLI inputs. Do not select a privileged interpreter. The timeout terminates the child and attempts to stop its process group or Windows process tree. Detached processes and descendants left after a normal exit can survive.
- The copy skips Git metadata, symlinks, junctions and common dependency/cache directories. Other project files, including untracked files, may be copied. Use a narrowly scoped directory. A trace limit does not cap target memory or disk use.
- Snapshots redact matching names. Redaction does not trace information flow through aliases, return values, strings, exceptions, output, file names or archived source. Supplying your own patterns replaces the defaults. Sessions and exports contain plaintext. Inspect them before sharing. SQLite deletion does not guarantee secure erasure.
- Keep the server on loopback. Do not forward the port, proxy it to a network, or use a shared host with untrusted local users. Host checks and a custom request header restrict ordinary cross-site browser requests. They do not authenticate local processes. Use a separate database for unrelated projects.
- Do not accept untrusted JSON session files. Import loads the document in memory with a default file limit of 64 MiB. Increasing the limit increases memory risk. Structural checks cannot verify provenance.
- On macOS and Linux, TraceLens creates new database files with owner-only permissions. Existing files and directories keep their permissions. Check them before upgrading. Other processes running as your user can still read the database.
- Desktop windows share history within a profile. Choose a separate private folder with `--profile` for unrelated projects. Keep profiles and history databases outside source folders to avoid copying them into a run.

Report problems privately to the repository maintainer with a minimal synthetic reproducer and version details. Avoid public reports containing real secrets or private source.
