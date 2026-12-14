"""Local review queue. No task can execute a command or open an evidence path."""
import hashlib
import logging
import os
import re
import secrets
import sqlite3
import tempfile
import time
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

LEASE = 600
REMINDERS = (0, 60, 300, 900, 1200)
ROLES = {"requester": ("submit", "inbox", "wait", "status", "close"),
         "reviewer": ("inbox", "wait", "status", "claim", "renew", "report")}
SCHEMA = """
PRAGMA user_version=2;
CREATE TABLE project(id TEXT PRIMARY KEY, exported INTEGER DEFAULT 0);
CREATE TABLE clients(actor TEXT PRIMARY KEY, role TEXT NOT NULL, digest TEXT UNIQUE NOT NULL);
CREATE TABLE tasks(
 id TEXT PRIMARY KEY, requester TEXT NOT NULL, request_key TEXT NOT NULL,
 revision TEXT NOT NULL, prompt TEXT NOT NULL, parent TEXT REFERENCES tasks, expected_evidence TEXT,
 state TEXT NOT NULL DEFAULT 'queued', owner TEXT, lease TEXT, expires INTEGER,
 checkpoint TEXT, result TEXT, evidence TEXT, decision TEXT,
 UNIQUE(requester,request_key));
CREATE TABLE events(seq INTEGER PRIMARY KEY, stamp INTEGER NOT NULL,
 task TEXT NOT NULL REFERENCES tasks, actor TEXT NOT NULL, action TEXT NOT NULL);
CREATE TABLE notices(task TEXT PRIMARY KEY REFERENCES tasks, created INTEGER NOT NULL,
 stage INTEGER DEFAULT 0, due INTEGER);
CREATE INDEX deadlines ON tasks(state,expires);
"""


class Error(ValueError):
    pass


def require(ok, message):
    if not ok:
        raise Error(message)


def name(value):
    require(isinstance(value, str) and re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9-]{0,63}", value),
            "expected a short alphanumeric ID with optional hyphens")
    return value


def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


def utc(stamp):
    return datetime.fromtimestamp(stamp, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


@contextmanager
def transaction(folder, *, write=True):
    mode = "rw" if write else "ro"
    db = sqlite3.connect((folder / "queue.sqlite").as_uri() + "?mode=" + mode,
                         uri=True, timeout=10, isolation_level=None)
    db.row_factory = sqlite3.Row
    try:
        db.execute("PRAGMA foreign_keys=ON")
        db.execute("BEGIN IMMEDIATE" if write else "BEGIN")
        version = db.execute("PRAGMA user_version").fetchone()[0]
        require(version in (1, 2), "unsupported schema")
        require(db.execute("SELECT id FROM project").fetchone()[0] == folder.name,
                "wrong project database")
        if version == 1 and write:
            db.execute("ALTER TABLE tasks ADD COLUMN expected_evidence TEXT")
            db.execute("PRAGMA user_version=2")
        yield db
        db.commit()
    finally:
        db.close()


def initialize(folder):
    name(folder.name)
    folder.mkdir(mode=0o700, parents=True, exist_ok=False)
    db = sqlite3.connect(folder / "queue.sqlite")
    try:
        db.executescript(SCHEMA)
        db.execute("INSERT INTO project(id) VALUES (?)", (folder.name,))
        db.commit()
    finally:
        db.close()


def issue(folder, actor, role):
    name(actor)
    require(role in ROLES, "unknown role")
    key = secrets.token_hex(32)
    target = folder / (actor + ".key")
    created = False
    try:
        with transaction(folder) as db:
            require(not db.execute("SELECT 1 FROM clients WHERE actor=?", (actor,)).fetchone(),
                    "client already registered")
            db.execute("INSERT INTO clients VALUES(?,?,?)", (actor, role, digest(key)))
            with target.open("x") as f:
                created = True
                os.fchmod(f.fileno(), 0o600)
                f.write(key)
                f.flush()
                os.fsync(f.fileno())
    except Exception:
        if created:
            target.unlink(missing_ok=True)
        raise
    return str(target)


def event(db, now, tid, actor, action, notify=False):
    db.execute("INSERT INTO events(stamp,task,actor,action) VALUES(?,?,?,?)",
               (now, tid, actor, action))
    if notify:
        db.execute("INSERT OR REPLACE INTO notices(task,created,due) VALUES(?,?,?)",
                   (tid, now, now))


def expire(db, now):
    rows = db.execute("SELECT id FROM tasks WHERE state='claimed' AND expires<=?", (now,))
    for row in rows.fetchall():
        db.execute("UPDATE tasks SET owner=NULL,lease=NULL,expires=NULL,state='queued' WHERE id=?",
                   (row["id"],))
        event(db, now, row["id"], "system", "expired", True)


def authenticate(db, key):
    client = db.execute("SELECT actor,role FROM clients WHERE digest=?", (digest(key),)).fetchone()
    require(client, "invalid project credential")
    return tuple(client)


def visible(row, actor, role):
    if role == "requester":
        return row["requester"] == actor
    return row["state"] == "queued" or row["owner"] == actor


def view(row):
    return {k: row[k] for k in row.keys() if k not in ("lease", "request_key")}


def ready_ids(db, actor, role):
    if role == "reviewer":
        rows = db.execute("SELECT id,state FROM tasks WHERE state='queued' ORDER BY rowid LIMIT 100")
    else:
        rows = db.execute("SELECT id,state FROM tasks WHERE requester=? "
                          "AND state IN ('reported','blocked') ORDER BY rowid LIMIT 100", (actor,))
    return [dict(row) for row in rows]


def wait_for_work(folder, key, timeout, clock=time.time):
    """Return actionable IDs. Idle waiters never request a write lock."""
    require(type(timeout) is int and 0 <= timeout <= 3600, "invalid timeout")
    deadline = time.monotonic() + timeout
    while True:
        with transaction(folder, write=False) as db:
            actor, role = authenticate(db, key)
            due = db.execute("SELECT 1 FROM tasks WHERE state='claimed' AND expires<=? LIMIT 1",
                             (int(clock()),)).fetchone()
            if not due:
                ready = ready_ids(db, actor, role)
        if due:
            # Start a separate transaction and recheck. Another worker might
            # have dealt with the expired claim while the read lock was released.
            with transaction(folder) as db:
                actor, role = authenticate(db, key)
                expire(db, int(clock()))
                changed = db.total_changes > 0
                ready = ready_ids(db, actor, role)
            if changed:
                refresh_audit(folder)
        left = deadline - time.monotonic()
        if ready or left <= 0:
            return ready
        time.sleep(min(left, 1.0))


def refresh_audit(folder):
    try:
        audit(folder)
    except (OSError, sqlite3.Error, Error):
        # Never lose the returned claim token over an export failure.
        logging.warning("Review saved. Retry the Markdown export with audit.")


def call(folder, key, op, args, clock=time.time):
    from .tools import validate
    validate(op, args)
    if op == "wait":
        return wait_for_work(folder, key, args.get("seconds", 20), clock)
    with transaction(folder) as db:
        actor, role = authenticate(db, key)
        require(op in ROLES[role], "operation outside role")
        now = int(clock())
        expire(db, now)
        result = operate(db, now, actor, role, op, **args)
        changed = db.total_changes > 0
    if changed:
        refresh_audit(folder)
    if result is None:  # Persist expiration and rejection even though this call fails.
        raise Error("expired, superseded or invalid claim")
    return result


def operate(db, now, actor, role, op, **a):
    if op == "inbox":
        rows = db.execute("SELECT * FROM tasks WHERE state!='closed' ORDER BY rowid")
        return [view(r) for r in rows if visible(r, actor, role)]
    if op == "submit":
        previous = db.execute("SELECT * FROM tasks WHERE requester=? AND request_key=?",
                              (actor, a["key"])).fetchone()
        if previous:
            require(all(previous[k] == a.get(k) for k in ("prompt", "revision", "parent", "expected_evidence")),
                    "request key already used with different input")
            return view(previous)
        if a.get("parent"):
            parent = db.execute("SELECT * FROM tasks WHERE id=? AND requester=?",
                                (a["parent"], actor)).fetchone()
            require(parent and parent["state"] == "closed", "close your prior review first")
        tid = secrets.token_hex(12)
        db.execute("""INSERT INTO tasks(id,requester,request_key,revision,prompt,parent,expected_evidence)
                      VALUES(?,?,?,?,?,?,?)""",
                   (tid, actor, a["key"], a["revision"], a["prompt"], a.get("parent"), a.get("expected_evidence")))
        event(db, now, tid, actor, "submitted", True)
    else:
        tid = a["id"]

    def task():
        return db.execute("SELECT * FROM tasks WHERE id=?", (tid,)).fetchone()

    row = task()
    if op in ("renew", "report"):
        if not (row and row["state"] == "claimed" and row["owner"] == actor
                and secrets.compare_digest(row["lease"], digest(a["token"]))):
            if row and (visible(row, actor, role) or db.execute(
                    "SELECT 1 FROM events WHERE task=? AND actor=? AND action='acknowledged'",
                    (tid, actor)).fetchone()):
                event(db, now, tid, actor, "rejected-stale-" + op)
            return None
    else:
        require(row and visible(row, actor, role), "task unavailable")
    if op == "claim":
        require(row["state"] == "queued", "task unavailable")
        token = secrets.token_hex(32)
        db.execute("UPDATE tasks SET owner=?,lease=?,expires=?,state='claimed' WHERE id=?",
                   (actor, digest(token), now + LEASE, tid))
        db.execute("DELETE FROM notices WHERE task=?", (tid,))
        event(db, now, tid, actor, "acknowledged")
        return dict(view(task()), token=token)
    if op == "renew":
        db.execute("UPDATE tasks SET expires=?,checkpoint=COALESCE(?,checkpoint) WHERE id=?",
                   (now + LEASE, a.get("checkpoint"), tid))
        event(db, now, tid, actor, "checkpoint" if "checkpoint" in a else "renewed")
    if op == "report":
        require(row["revision"] == a["revision"], "revision mismatch")
        require(not row["expected_evidence"] or a["evidence"] == row["expected_evidence"],
                "evidence differs from requested path")
        db.execute("UPDATE tasks SET state=?,result=?,evidence=?,lease=NULL,expires=NULL WHERE id=?",
                   (a["state"], a["result"], a["evidence"], tid))
        event(db, now, tid, actor, a["state"], True)
    if op == "close":
        require(row["state"] in ("reported", "blocked"), "no result to review")
        require(row["state"] != "blocked" or a["decision"] != "accepted",
                "cannot accept a blocked review")
        db.execute("UPDATE tasks SET state='closed',decision=? WHERE id=?", (a["decision"], tid))
        db.execute("DELETE FROM notices WHERE task=?", (tid,))
        event(db, now, tid, actor, a["decision"])
    return view(task())


def tick(folder, send, clock=time.time):
    """Serialize dispatch with acknowledgment. A crash after send can repeat a hint."""
    with transaction(folder) as db:
        now = int(clock())
        expire(db, now)
        item = db.execute("SELECT * FROM notices WHERE due<=? ORDER BY due,task LIMIT 1",
                          (now,)).fetchone()
        if not item:
            return False
        stage, tid = item["stage"], item["task"]
        alert = stage == len(REMINDERS) - 1
        try:
            send(folder.name, tid, alert)
        except OSError:
            db.execute("UPDATE notices SET due=? WHERE task=?", (now + 60, tid))
            event(db, now, tid, "system", "delivery-failed")
            return False
        # Coalesce missed reminders after a long sleep or failed delivery.
        while stage + 1 < len(REMINDERS) - 1 and item["created"] + REMINDERS[stage+1] <= now:
            stage += 1
        due = None if alert else max(now + 60, item["created"] + REMINDERS[stage+1])
        db.execute("UPDATE notices SET stage=?,due=? WHERE task=?", (stage + 1, due, tid))
        event(db, now, tid, "system", "escalated" if alert else "notified")
        return True


def audit(folder):
    """Only structural fields enter this private, regenerable Markdown copy."""
    with transaction(folder) as db:
        lines = ["# Review history for " + folder.name, "",
                 "| Event | UTC | Task | Actor | Action | Revision | Evidence | Parent |",
                 "| --- | --- | --- | --- | --- | --- | --- | --- |"]
        seq = 0
        for r in db.execute("""SELECT e.*,t.revision,t.evidence,t.parent FROM events e
                               JOIN tasks t ON t.id=e.task ORDER BY seq"""):
            seq = r["seq"]
            evidence = r["evidence"] if r["action"] in ("blocked", "reported") else ""
            lines.append(f"| {seq} | {utc(r['stamp'])} | {r['task']} | {r['actor']} | "
                         f"{r['action']} | {r['revision']} | {evidence} | {r['parent'] or ''} |")
        dest = folder / "COORDINATION.md"
        tmp = tempfile.NamedTemporaryFile(mode="w", dir=folder, delete=False)
        try:
            with tmp:
                tmp.write("\n".join(lines) + "\n")
                tmp.flush()
                os.fsync(tmp.fileno())
            os.replace(tmp.name, dest)
        finally:
            Path(tmp.name).unlink(missing_ok=True)
        db.execute("UPDATE project SET exported=?", (seq,))
        return str(dest)
