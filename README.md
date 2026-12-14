# Local agent coordination

**Design stage.** This repository describes a proposed service for coordinating agents on one Mac. It contains documentation only. There is no installer, running service or released `agent-coord` command yet.

## Start here

- **Implementing the service or resuming work in a new model session?** Read [AGENTS.md](AGENTS.md) first. It explains how to establish the current state and what to build next.
- **Installing or moving to another Mac?** Read [Installation and migration](docs/mac-migration.md). The command examples define the intended interface.
- **Implementing delivery or recovery?** Read [How the service works](docs/design.md) for task states, failure handling and acceptance tests.

## What problem does it solve?

A shared Markdown file preserves a request even when the recipient has stopped watching it. The sender needs to distinguish “saved,” “acknowledged,” and “finished.” A local service would record those events, retry missed notifications and tell the operator when a task needs attention.

The same service should handle independent projects. A podcast team could ask one agent to compare feed identifiers before and after a restore. A research team could ask a reviewer to verify a revised source package without giving that reviewer permission to accept the work.

## What travels with a clone?

| Location | Contents |
| --- | --- |
| This Git repository | Design and migration instructions. Future releases should add source, installer, database migrations, example configuration and tests. |
| Each project’s repository | Its working materials and reviewed, redacted `COORDINATION.md` history, if the project chooses to track it. |
| Encrypted backup kept off the Mac | Project registry, consistent SQLite snapshots, tasks, events, checkpoints and pending notifications. |
| Local credential store | Machine-specific credentials. Reauthorize clients on the destination. Keep backup recovery material independently accessible. |

**A clone alone cannot resume pending work.** A successful migration needs the software, the project files, a recoverable state backup and access to the destination accounts.
