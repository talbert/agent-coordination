# Local agent coordination

A local queue for one agent to request a read-only review from another. SQLite
stores the work and its history. A claim acknowledges receipt, a checkpoint
lets a replacement resume, and the original requester reviews the result.

**First working prototype.** Use the CLI or a role-bound MCP stdio process.
Each project has its own database, credentials, notifications and Markdown log.
The watcher runs in the foreground. This version does not edit application
settings, wake a closed agent, run tools named in a request or deploy changes.

## Try it in a temporary directory

Use Python 3.10 or newer on macOS. The queue has no Python package dependencies.
GnuPG is optional for the encrypted migration drill.

```sh
python3 -m unittest -v
demo=$(mktemp -d)
./agent-coord --home "$demo" sample init
sender=$(./agent-coord --home "$demo" sample issue sender requester)
reviewer=$(./agent-coord --home "$demo" sample issue reader reviewer)
echo '{"key":"example-1","revision":"abc1234","prompt":"Compare saved feeds","expected_evidence":"reports/feed.md"}' |
  ./agent-coord --home "$demo" sample call "$sender" submit
./agent-coord --home "$demo" sample watch --once --stdout
echo '{}' | ./agent-coord --home "$demo" sample call "$reviewer" inbox
./agent-coord --home "$demo" sample doctor
```

This leaves one queued example in the temporary directory. The application
prints the project path at initialization. Run `watch --stdout` without
`--once` for continuous ID-only notifications. On macOS, omit `--stdout`
to request system notifications via AppleScript. The operating system may
suppress them. An acknowledgment comes only from a successful claim.

## Use the queue

Choose a stable project ID. Give each participating agent a distinct key and
a single role. Project files stay outside the source checkout. The default
state location is `~/.agent-coord/PROJECT`. Treat that directory as private.

| Operation | Inputs | Who |
| --- | --- | --- |
| submit | Unique key, revision hash and prompt. Optional parent ID and expected_evidence path | Requester |
| inbox, status | Empty object for inbox, id for status | Either |
| claim | id of a queued task | Reviewer |
| renew | id, token and optional checkpoint | Owner |
| report | id, token, revision, state, result and evidence path | Owner |
| close | id and decision | Original requester |

Commands accept one JSON object on standard input. The schemas in
[tools.py](coord/tools.py) list the exact field names. Keep the claim token
in memory and send it over stdin. Avoid putting it in shell arguments, logs
or transcripts. A reviewer should filter the inbox for `queued` tasks.
Renew every two minutes during long work. Claims expire at ten minutes.

Use `reported` or `blocked` for a result. A requester can close it as
`accepted`, `changes-requested` or `dismissed`. A blocker cannot be accepted.
For a correction, close the old review and submit a new key with the prior
task ID as `parent`. The optional `expected_evidence` enforces a matching
relative path. The reviewer still needs to inspect the actual file and hash.
The service never opens user-supplied evidence paths.

## Connect a local MCP client

Start a separate process for each project and role. Configure the client's
stdio command as the absolute installed executable and supply these three
arguments in order. Substitute the actual paths on each Mac.

```text
sample mcp /absolute/path/to/reader.key
```

For a custom state
directory, prepend `--home` and its absolute path. Use the key file's path,
never its contents. The adapter supports the [2025-11-25 MCP tools protocol](https://modelcontextprotocol.io/specification/2025-11-25/server/tools)
and earlier handshake versions listed in the source. It exposes only the
assigned role's tools. Desktop app registration and unattended wake-up still
need testing. Polling an inbox from an active agent works independently of
desktop notifications.

## Trust and recovery

This is a cooperative, single-user tool. Anyone with unrestricted access to
the same OS account can read the local database and keys. The role checks
protect the API boundary. Keep clients with broader file access trusted.
Task text is untrusted input and carries no authority to execute instructions.
The service grants no external write operations. Check the generated
`COORDINATION.md` before sharing, especially actor IDs and evidence names.
Prompts, free-text results, checkpoints and tokens stay out of the log.

- [Install, back up and move between Macs](docs/mac-migration.md)
- [Delivery, failure handling and pilot tests](docs/design.md)
- [Instructions for a new agent](AGENTS.md)
