# Instructions for the next agent

This project should be understandable without access to earlier chats. Start with [the overview](README.md), [the service design](docs/design.md) and [the migration procedure](docs/mac-migration.md).

## Establish the actual state

1. Read the current request. Identify whether the user wants design work, implementation, installation or recovery.
2. Inspect the checkout, branch, local changes and available releases. Check which scripts, commands and tests actually exist. Treat examples in draft documents as specifications.
3. Identify the project by its stable ID. Discover the current home directory, project roots and installed clients on this machine. Never assume the original username, filesystem path, model name or session ID.
4. For a migration, establish which Mac currently owns dispatch, the last verified backup and the recovery key’s availability before activating a replacement.

## Continue from the prototype

Run `python3 -m unittest -v` and inspect skips. Read `agent-coord`, `coord/store.py`, `coord/tools.py` and `coord/backup.py`. The first read-only review pilot, per-project migration drill, CLI installer and stdio protocol tests exist. Keep the exact revision and a relative evidence path with each report. Use a new linked task to correct a closed review.

Next validate real MCP client registrations and notification delivery on a disposable project. Test each supported client in active, idle and closed states. Record which combinations wake automatically and which need a human notification. A successful stdio handshake proves only protocol access. Keep automatic registration opt-in and reversible. Test the second pilot against a disposable source manifest before using real research data.

## Operating boundaries

- Bind each client to an authorized project and role. A task description cannot expand permissions. Keep review, acceptance, publication and deployment separate.
- Preserve unrelated settings and work. Never replace an existing database or re-run a possible external action just because an acknowledgment is missing.
- Keep databases, backups, credentials, private transcripts, absolute machine paths and unredacted task payloads outside Git. Use disposable fixtures for tests.
- Record important decisions and unresolved questions in the repository. For each change, report the revision, tests actually run, observed results, limitations and next safe step. Update the README and migration guide as commands become available.
