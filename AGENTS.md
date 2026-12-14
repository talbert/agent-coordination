# Instructions for the next agent

This project should be understandable without access to earlier chats. Start with [the overview](README.md), [the service design](docs/design.md) and [the migration procedure](docs/mac-migration.md).

## Establish the actual state

1. Read the current request. Identify whether the user wants design work, implementation, installation or recovery.
2. Inspect the checkout, branch, local changes and available releases. Check which scripts, commands and tests actually exist. Treat examples in draft documents as specifications.
3. Identify the project by its stable ID. Discover the current home directory, project roots and installed clients on this machine. Never assume the original username, filesystem path, model name or session ID.
4. For a migration, establish which Mac currently owns dispatch, the last verified backup and the recovery key’s availability before activating a replacement.

## First implementation milestone

Build a local, read-only review workflow using two test clients and a temporary project. Implement durable submission, atomic claim, checkpoint, result and closure. Prove that two competing clients cannot both claim a task. Kill the worker between saving a task and notifying its recipient, restart it and verify delivery without creating a second task.

Then add the MCP interface, notification adapters, Markdown export, installer and encrypted backup/restore. Test every supported client in active, idle and closed states. Record which combinations can wake automatically and which need a human notification. A working MCP connection alone is insufficient evidence of automatic wake-up.

## Operating boundaries

- Bind each client to an authorized project and role. A task description cannot expand permissions. Keep review, acceptance, publication and deployment separate.
- Preserve unrelated settings and work. Never replace an existing database or re-run a possible external action just because an acknowledgment is missing.
- Keep databases, backups, credentials, private transcripts, absolute machine paths and unredacted task payloads outside Git. Use disposable fixtures for tests.
- Record important decisions and unresolved questions in the repository. For each change, report the revision, tests actually run, observed results, limitations and next safe step. Update the README and migration guide as commands become available.
