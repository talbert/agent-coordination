# How the service works

## Local architecture

A per-user background service owns a local project registry and one SQLite database per project. Each Model Context Protocol (MCP) adapter authenticates the client and restricts operations to its assigned project and role. Agents can change without changing the project ID or the meaning of a task.

| Operation | Durable effect |
| --- | --- |
| `submit` | In one transaction, add the task, its first event and a pending notification. A unique project and request key lets the sender retry and receive the original task ID. |
| `inbox` and `status` | Return work, owner, last checkpoint and outstanding decisions visible to this client. Reading a task leaves it queued. |
| `claim` | Atomically acknowledge receipt, record one owner and issue a time-limited claim token. Only one client can succeed. |
| `renew` | Extend a valid claim and optionally save a checkpoint. Reject an expired or superseded token. |
| `report` | Record a blocker or a result with evidence references and the exact input revision. Notify the requester. |
| `close` | Record the requester's review of the result. A revised input receives a linked task with its own decision. |

## Delivery and recovery

A notification contains only the project and task IDs. Send it after the transaction commits. Retry the same notification until acknowledgment or escalation. Suggested pilot settings are retries at one, five and fifteen minutes after submission, followed by one operator alert if still unclaimed. A late acknowledgment cancels queued reminders.

Use a supported client wake-up mechanism when available. Otherwise show a local macOS notification and retain the task until the agent checks its inbox. Do not automatically type into an active conversation. Test each adapter with the app active, idle and closed before advertising unattended delivery.

Start with ten-minute claims renewed every two minutes. On startup or wake, scan for missed notices and expired claims. Reassign read-only work from the last checkpoint. Block uncertain writes until an operator verifies what happened. Reject stale completions and record the reason. A repeated message must never grant a second agent authority to perform the same external action.

## Markdown history

Write a chronological event for every transition. Regenerate each project's `COORDINATION.md` in event order using a temporary file and an atomic rename. Track the last exported event sequence. Preserve manual notes in a separate file. Review the generated log before committing it to the project's repository.

A log entry should include UTC time, task ID, actor, input revision, decision and a relative evidence reference. Keep private source text and credentials out of the log. SQLite remains authoritative for live work.

## Pilot tests

**SpokenPod.** Compare a saved feed and a restored feed. Verify episode IDs, audio URLs, dates and order, and report file-length changes separately. A review task cannot republish anything.

**Taking Their Land.** Assign an independent review of a revised source package. Bind the task to its manifest hash and retain the original repair request. Record the rereview and evidence as a linked result. Verifying a repair cannot grant Main acceptance, change the ledger or publish a release.

**Recovery drill.** Race two claims, interrupt notification delivery, expire a claim and restore an encrypted snapshot on a machine with a different home directory. Verify that only one owner is active, completed work stays closed, blocked work remains visible, cross-project reads fail and regenerated Markdown preserves event order.
