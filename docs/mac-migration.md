# Installation and recovery on a new Mac

## 1. Install the program

Use Python 3.10 or newer. Install GnuPG with a `gpg` executable on both Macs
for encrypted backups. Run the tests and check that the encrypted move test
ran. It skips when GnuPG is unavailable.

```sh
git clone https://github.com/talbert/agent-coordination.git
cd agent-coordination
python3 -m unittest -v
./install.sh
coord="$HOME/.local/bin/agent-coord"
"$coord" --help
```

The installer builds a self-contained Python zip application using the
current interpreter. Run the installer again on each destination Mac.
It leaves existing applications, startup settings and shell profiles alone.
It refuses to overwrite a different executable. Pass a new absolute directory
to `./install.sh` to stage a different version. Keep the prior version and a
backup until you verify the upgrade.

**Choose the state location first.** If one client cannot write to the
default location, follow the [shared workspace instructions](clients.md).
Insert `--home "$state"` before the project ID in every command below.
The source and destination can use different state roots. Stop all users of
the old queue before moving and leave it inactive after cutover.

For a fresh project use `"$coord" sample init` and issue client credentials
as in the [quick start](../README.md). For a restore, leave the destination
project absent. Repeat the steps below for each stable project ID.

## 2. Prepare a snapshot

For a planned move, stop the watcher and client processes and pause new
submissions. Record the program commit, project IDs, current task counts,
last exported event and any external actions awaiting confirmation.
Choose an unused backup filename in a private directory outside Git.

```sh
coord="$HOME/.local/bin/agent-coord"
"$coord" sample audit
"$coord" sample doctor
"$coord" sample export "$HOME/sample-backup.gpg"
```

Supply a strong, unique passphrase at the terminal prompt. Keep it in a
separate recovery store. Export uses the SQLite backup API and GnuPG symmetric
encryption. It includes one project's task records, actors, roles, events,
checkpoints and delivery state. The snapshot strips live claim tokens and
client credential hashes. Plaintext staging files exist briefly in the private
project directory. Copy the encrypted backup off the machine and test restore
before relying on it. Back up working files, source repositories and evidence
separately. A clone alone cannot recover pending tasks.

If the old Mac is lost, start from the latest tested backup. Reconcile work
after its timestamp and prevent the old machine from resuming dispatch.
Without the backup or its passphrase, reconstruct open work manually from
reviewed records. The Markdown audit omits private task details.

## 3. Restore and verify before starting delivery

Restore only a trusted snapshot you created. Copy it to the new Mac first.
Use the same project ID and an empty destination. A temporary home directory
also works for a recovery drill.

```sh
coord="$HOME/.local/bin/agent-coord"
"$coord" sample restore "$HOME/sample-backup.gpg"
"$coord" sample doctor
"$coord" sample audit
```

Restore checks SQLite integrity, foreign keys, schema and project ID. It
generates fresh key files for the same roles, invalidates prior leases and
requeues unfinished read-only claims with their checkpoints. Reported or
blocked tasks remain available for review. Closed tasks stay closed. Pending
notifications restart for open tasks. No background service starts on restore.

Compare counts and event history with the source. Expect additional recovery
events. Review any work that could have had external effects before allowing
a repeat. Remap evidence paths and client registrations on the destination.
Reauthorize each app separately. Neither this program nor Git carries account
sessions between Macs.

Run a harmless review, verify it from a second client and test a restart.
Start the watcher on only one machine with `"$coord" sample watch`.
If any check fails, keep delivery paused. Preserve diagnostics and retry
in a fresh location. Never delete a working database to make room for a test.

## Remaining manual work

The current version uses per-project snapshots. Register MCP clients manually,
start a watcher per project and schedule your own off-device backups. Automatic
app discovery, login startup, multi-project backup manifests and automatic
cutover between machines are future work.
