# Installation and migration between Macs

**Proposed procedure.** Only the Git commands below are standard commands. The installer and `agent-coord` commands describe the intended interface and have not been built or tested. Before using a future release, verify its documented prerequisites, supported backup versions and bundled commands.

## Choose a path

| Situation | Starting point |
| --- | --- |
| First installation | Install on the destination, register each project and verify the service. Skip restore. |
| Old Mac available | Pause the old service, make a final export and verify it before transferring ownership. |
| Old Mac unavailable | Use the latest verified off-device backup. Review any work since its timestamp before resuming. |
| No usable backup or recovery key | Recover project files and reviewed Markdown history from Git. Reconcile open work manually. Do not manufacture task ownership or treat missing records as completed tasks. |

## 1. Prepare the source Mac

For a planned move, record the service revision, schema version, project IDs, last event sequence per project, open task counts by state and outstanding external actions. Pause dispatch and let active tasks finish or checkpoint. Keep the old service paused through cutover.

```sh
# Proposed commands on the old Mac
agent-coord status
agent-coord export
```

The export should snapshot each database consistently, include the registry and a versioned manifest, then encrypt and authenticate the bundle. Include pending notifications and the last exported Markdown sequence. Exclude credentials, session tokens and machine-specific launch settings. Avoid copying a live SQLite database file in isolation because committed changes may still be in its write-ahead log.

Store the encrypted bundle off the machine and keep the recovery key separately. Test decryption and database integrity on a disposable copy. Move project repositories and any uncommitted work separately. Record the backup timestamp and a checksum for transfer verification.

## 2. Install on the destination

Use a clean directory. Substitute the actual repository URL if the project moved. For a migration, select a release compatible with the backup before running its installer.

```sh
git clone https://github.com/talbert/agent-coordination.git
cd agent-coordination
# Proposed installer, unavailable in the design draft
./install.sh
```

The installer should detect installed clients, register the per-user background service, configure local MCP adapters and offer to enable notifications. It should preserve unrelated settings, show any permission requests, and make repeat runs safe. A migration starts with dispatch paused. A fresh installation can register new projects with the proposed `agent-coord project add <project-id>` command.

## 3. Restore and reconnect

```sh
# Proposed commands on the new Mac
agent-coord restore
agent-coord doctor
agent-coord status
```

Restore should prompt for the bundle and recovery material without exposing secrets in shell history. Authenticate the backup, check version compatibility and restore into a temporary location. Reject a damaged or unsupported bundle before changing active state. If a destination database already exists, preserve a verified copy and require an explicit conflict decision.

Map stable project IDs to the new checkout paths. Reauthorize clients and issue fresh session identities. Invalidate old claims. Requeue safe read-only work from its checkpoint. Flag any task that may already have changed an external system for reconciliation before retrying. If the old Mac was lost, revoke its access where possible and ensure it cannot resume dispatch on reconnect.

## 4. Verify before switching over

- Compare project IDs, event sequences and task counts with the export manifest. Explain any state changes caused by expired claims.
- Run integrity checks on each restored database. Regenerate the Markdown log and compare its final event with the database.
- Confirm each authorized client can see its own inbox and cannot access another project. Test a harmless request through acknowledgment, completion and closure.
- Restart the service and verify that the completed request stays closed. Test a missed notification and confirm that the recipient or operator receives the retry.
- Enable normal dispatch on the new Mac only after the preceding checks pass and the old dispatcher is inactive.

## If verification fails

Keep the destination paused and preserve its diagnostics. If it has processed no real work, return ownership to the intact source after disabling the destination. Otherwise reconcile the new events and any external effects before choosing one authoritative copy. Never let two Macs dispatch the same queue independently.

## Prepare for an unexpected loss

Schedule encrypted off-device backups whenever the service is in use. Retain multiple versions and periodically restore one into a temporary profile. Document the most recent successful restore test and the time range of work that a lost machine could leave unrecoverable.
