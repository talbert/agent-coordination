# Connect two local clients

## Pick one writable home

Use a local directory that both clients can write, outside source control
and cloud sync. Sandboxed clients may be able to read the default database
yet fail when they try to claim a task. Run `doctor` from both environments.
It tests a rolled-back write and reports the database integrity and task counts.
If a project already exists, [move its snapshot](mac-migration.md) instead
of initializing another live copy. Keep only one active queue per project.

The example assumes a new project and a shared working directory. Choose
stable agent IDs. The names below describe two example agents, each with two
roles. Never issue both roles to an untrusted client. The same macOS account
can access both key files. A dedicated OS account or separate service boundary
would be needed to isolate mutually untrusted programs.

```sh
state="$PWD/Coordination"
coord="$HOME/.local/bin/agent-coord"
queue() { "$coord" --home "$state" sample "$@"; }
queue init
queue issue lead requester
queue issue lead-review reviewer
queue issue partner reviewer
queue issue partner-request requester
queue doctor
```

`issue` prints the path of the credential. Keep the actual key private.
Use the same project ID and state location for every operation. Give each
agent only the credentials it needs. In a shared project all reviewers can
see all queued reviews. A claim assigns one owner.

## Delivery to an active session

```sh
queue wait "$state/sample/partner.key" --seconds 300
```

The reviewer receives queued IDs. The requester receives only their own
returned reports and blockers. The empty array means the time limit expired.
A result stays actionable until the requester closes it. A second wait
returns it immediately. Review the decision before waiting again.
The CLI accepts 0 to 3600 seconds. The MCP tool accepts 0 to 25 seconds and
defaults to 20. Each waiting process checks once per second with a read-only connection.
It opens a write transaction only if it has to recover an expired claim.
It releases the database lock between checks. If a client has no runner checking the queue,
work remains saved until it reconnects. An agent that is asleep between
checks can resume when its wait call returns. This cannot launch a closed
application or start a model turn in an idle chat.

Fetch a task with `status`, check its revision and scope, then claim it.
A competing reviewer might already have claimed it. Getting a task ID
does not establish ownership. Send the token only in the authenticated
tool request or via standard input. Preserve a checkpoint before any long
operation. A review cannot give another client permission to publish.

## Generate MCP configurations

From the directory where you intend to open the project, use the same
`queue` function. These commands print fragments. They never edit an
application's settings or grant trust. Review the executable and arguments
before using either. Recreate the fragments after a move. They include
machine-specific absolute paths, so keep them outside Git.

```sh
queue profile codex lead lead-review
queue profile claude partner partner-request
```

Each fragment names one MCP process per role. The executable is the exact
command used to generate the profile. Use a stable installation. The server
arguments are `--home STATE PROJECT mcp CREDENTIAL_PATH`. Each process
authenticates the file's contents and its project. No raw key is embedded.
Use a different project ID for independent work.

- **Codex CLI** uses [project configuration](https://developers.openai.com/codex/mcp/).
  In a trusted project, merge the printed TOML tables into
  `.codex/config.toml`. Check for name collisions first. Start a new session
  there and check `codex mcp get coord-sample-reviewer`. A client that ignores
  project settings may require manual configuration.
- **Claude Code** supports [project-scoped MCP servers](https://code.claude.com/docs/en/mcp).
  Merge the printed entries under `mcpServers` in the project's `.mcp.json`.
  Preserve other entries. Check `claude mcp get coord-sample-reviewer`.
  The user may need to approve each server interactively.

Use `inbox` in each client to verify the actual connection. A configuration
file by itself demonstrates no access. These profiles target the command-line
clients. Desktop app support, account policies and trust prompts vary.
The adapter implements [MCP stdio tools](https://modelcontextprotocol.io/specification/2025-11-25/server/tools)
with the handshake versions listed in [tools.py](../coord/tools.py).

## Operator notifications

Use one `queue watch` process per project for macOS notices, or
`queue watch --stdout` to deliver IDs to a terminal instead. `--once`
checks at most one due notice. A successful submission to the operating
system does not prove a person saw a banner. If the log shows
`delivery-failed`, check the active session's macOS notification support.
The service retains the notice for another try. Active clients can still
use `wait` even without a watcher. Stop the foreground process with Ctrl-C.

## Verify before relying on it

1. Check the project ID, state location and write probe on both sides.
2. Submit a disposable read-only review while the other client waits.
3. Verify a single acknowledgment, checkpoint, report and requester decision.
4. Reverse roles and repeat. Confirm the Markdown log lists both tasks.
5. Stop one client. Confirm work persists and is visible when it reconnects.
6. Remove only the generated server entries to disconnect. Preserve the queue.
