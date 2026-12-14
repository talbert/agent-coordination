import json
import shutil
import time
from unittest.mock import patch
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from coord import backup, store

ROOT = Path(__file__).resolve().parents[1]
CLI = str(ROOT / "agent-coord")
REQUEST = dict(key="unique", revision="a1bc234", prompt="PRIVATE prompt")
REPORT = dict(revision=REQUEST["revision"], state="reported",
              evidence="reviews/feed.md", result="PRIVATE result")


class Queue(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name).resolve() / "review"
        store.initialize(self.folder)
        self.cli = [CLI, "--home", str(self.folder.parent), "review"]
        self.keys = {}
        for actor, role in (("alice", "requester"), ("bob", "reviewer"),
                            ("carol", "reviewer"), ("dave", "requester")):
            self.keys[actor] = Path(store.issue(self.folder, actor, role)).read_text()
        self.now = 100000
        self.send = []
        self.task = self.call("alice", "submit", **REQUEST)["id"]

    def call(self, actor, op, **args):
        return store.call(self.folder, self.keys[actor], op, args, lambda: self.now)

    def tick(self):
        return store.tick(self.folder, lambda *args: self.send.append(args), lambda: self.now)

    def command(self, actor, op):
        return self.cli + ["call", str(self.folder / (actor + ".key")), op]

    def test_issue_rollback_and_existing_key(self):
        keyfile = self.folder / "eve.key"
        with patch("coord.store.os.fsync", side_effect=OSError("disk full")):
            with self.assertRaises(OSError):
                store.issue(self.folder, "eve", "reviewer")
        self.assertFalse(keyfile.exists())
        keyfile.write_text("existing private file")
        with self.assertRaises(FileExistsError):
            store.issue(self.folder, "eve", "reviewer")
        self.assertEqual(keyfile.read_text(), "existing private file")
        keyfile.unlink()
        store.issue(self.folder, "eve", "reviewer")
        self.assertEqual(keyfile.stat().st_mode & 0o777, 0o600)

    def test_audit_failure_does_not_lose_claim(self):
        audit = self.folder / "COORDINATION.md"
        self.assertIn("submitted", audit.read_text())
        with patch("coord.store.os.replace", side_effect=OSError("busy")):
            with self.assertLogs(level="WARNING"):
                row = self.call("bob", "claim", id=self.task)
        self.assertIn("token", row)
        self.assertNotIn("acknowledged", audit.read_text())
        self.call("bob", "renew", id=self.task, token=row["token"])
        self.assertIn("acknowledged", audit.read_text())
        self.assertIn("renewed", audit.read_text())

    def test_overdue_reminders_coalesce(self):
        self.now += 3600
        self.assertTrue(self.tick())
        self.now += 30
        self.assertFalse(self.tick())
        self.now += 30
        self.assertTrue(self.tick())
        self.assertTrue(self.send[-1][-1])
        self.assertFalse(self.tick())

    def test_competing_processes(self):
        procs = [subprocess.Popen(self.command(a, "claim"), stdin=subprocess.PIPE,
                                  stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
                 for a in ["bob", "carol"]]
        for child in procs:
            child.stdin.write(json.dumps(dict(id=self.task)))
            child.stdin.close()
            child.stdin = None
        answers = [child.communicate(timeout=10) for child in procs]
        self.assertEqual(sorted(c.returncode for c in procs), [0, 1], answers)
        self.assertEqual(sum("token" in out for out, err in answers), 1)
        self.assertIn("task unavailable", "".join(e for o,e in answers))

    def test_crash_after_commit_before_delivery(self):
        # Separate producer process sends SIGKILL to itself after submit returns.
        code = """
import os,signal,sys,json
from pathlib import Path
from coord import backup, store
p = Path(sys.argv[1])
store.call(p,(p/'alice.key').read_text(),'submit',json.loads(sys.argv[2]))
os.kill(os.getpid(),signal.SIGKILL)
"""
        request = dict(REQUEST, key="after-crash")
        self.call("bob", "claim", id=self.task)
        # Leave the unrelated test claim live during a real-clock restart.
        with store.transaction(self.folder) as db:
            db.execute("UPDATE tasks SET expires=9999999999 WHERE id=?", (self.task,))
        res = subprocess.run([sys.executable, "-c", code, str(self.folder), json.dumps(request)],
                             cwd=ROOT, timeout=10)
        self.assertEqual(res.returncode, -9)
        cmd = self.cli + ["watch", "--once", "--stdout"]
        notice = json.loads(subprocess.check_output(cmd))
        self.assertEqual(set(notice), {"task", "project", "alert"})
        replay = self.call("alice", "submit", **request)
        self.assertEqual(replay["id"], notice["task"])
        self.assertEqual(len(self.call("alice", "inbox")), 2)
        self.assertEqual(subprocess.check_output(cmd), b"")

    def test_retry_schedule_and_acknowledgment(self):
        base = self.now
        for offset in [0, 60, 300, 900, 1200]:
            self.now = base + offset
            self.assertTrue(self.tick())
            self.assertFalse(self.tick())
        self.assertEqual([alert for _,_,alert in self.send], [False]*4 + [True])
        self.call("bob", "claim", id=self.task)
        self.assertFalse(self.tick())

    def test_failed_sender(self):
        def fail(*args):
            raise OSError("offline")
        self.assertFalse(store.tick(self.folder, fail, lambda: self.now))
        self.assertFalse(self.tick())
        self.now += 60
        self.assertTrue(self.tick())

    def test_expiry_recovery_and_decision(self):
        first = self.call("bob", "claim", id=self.task)
        old = dict(id=self.task, token=first["token"])
        self.now += 120
        self.call("bob", "renew", **old, checkpoint="PRIVATE checkpoint")
        self.now += 480
        self.assertFalse(self.tick())
        self.now += 120
        with self.assertRaises(store.Error):
            self.call("bob", "report", **old, **REPORT)
        self.assertTrue(self.tick())
        second = self.call("carol", "claim", id=self.task)
        self.assertEqual(second["checkpoint"], "PRIVATE checkpoint")
        with self.assertRaises(store.Error):
            self.call("bob", "renew", **old)
        new = dict(id=self.task, token=second["token"])
        with self.assertRaises(store.Error):
            self.call("carol", "report", **new, **dict(REPORT, revision="b"*40))
        self.call("carol", "report", **new, **REPORT)
        self.assertTrue(self.tick())
        with self.assertRaises(store.Error):
            self.call("dave", "close", id=self.task, decision="accepted")
        self.call("alice", "close", id=self.task, decision="accepted")
        self.now += 1200
        self.assertFalse(self.tick())
        self.assertEqual(self.call("alice", "inbox"), [])
        audit = Path(store.audit(self.folder)).read_text()
        self.assertNotIn("PRIVATE", audit)
        self.assertNotIn(first["token"], audit)
        self.assertIn("rejected-stale-report", audit)
        self.assertIn("reviews/feed.md", audit)
        self.assertEqual(audit, Path(store.audit(self.folder)).read_text())
        linked = self.call("alice", "submit", key="new", parent=self.task,
                           prompt="rereview", revision="b"*40)
        self.assertEqual(linked["parent"], self.task)
        self.assertTrue((self.folder / "COORDINATION.md").read_text().splitlines()[-1]
                        .endswith(self.task + " |"))

    def test_replay_and_scope(self):
        self.assertEqual(self.task, self.call("alice", "submit", **REQUEST)["id"])
        with self.assertRaises(store.Error):
            self.call("alice", "submit", **dict(REQUEST, prompt="changed"))
        with self.assertRaises(store.Error):
            self.call("alice", "claim", id=self.task)
        with self.assertRaises(store.Error):
            self.call("bob", "submit", **REQUEST)
        with self.assertRaises(store.Error):
            self.call("bob", "inbox", role="requester")
        with self.assertRaises(store.Error):
            self.call("dave", "status", id=self.task)
        other = self.folder.parent / "other"
        store.initialize(other)
        with self.assertRaises(store.Error):
            store.call(other, self.keys["alice"], "inbox", {})
        self.assertIsNone(self.call("bob", "inbox")[0]["owner"])

    def test_blocker_and_evidence(self):
        token = self.call("bob", "claim", id=self.task)["token"]
        for bad in ("/tmp/file", "docs/../key", "docs/file|injection", "docs//bad"):
            with self.assertRaises(store.Error):
                self.call("bob", "report", id=self.task, token=token, **dict(REPORT, evidence=bad))
        self.call("bob", "report", id=self.task, token=token, **dict(REPORT, state="blocked"))
        with self.assertRaises(store.Error):
            self.call("alice", "close", id=self.task, decision="accepted")
        self.call("alice", "close", id=self.task, decision="changes-requested")

    def test_mcp_two_role_bound_stdio_sessions(self):
        def run(actor, calls):
            cmd = self.cli + ["mcp", str(self.folder / (actor + ".key"))]
            msgs = [dict(id=0, method="initialize", params={"protocolVersion":"2025-11-25"}),
                    dict(method="notifications/initialized"), dict(id=1, method="tools/list")]
            msgs.extend(dict(id=i, method="tools/call", params=dict(name=op, arguments=args))
                        for i, (op,args) in enumerate(calls,2))
            data = "".join(json.dumps(dict(jsonrpc="2.0", **m))+"\n" for m in msgs)
            output = subprocess.check_output(cmd, input=data, text=True, timeout=10)
            return [json.loads(line)["result"] for line in output.splitlines()]
        init, listing, forbidden, claim = run("bob", [("submit", REQUEST), ("claim", {"id":self.task})])
        self.assertEqual(init["protocolVersion"], "2025-11-25")
        self.assertEqual({t["name"] for t in listing["tools"]}, set(store.ROLES["reviewer"]))
        self.assertTrue(forbidden["isError"])
        self.assertFalse(claim["isError"])
        _, _, status = run("alice", [("status", {"id": self.task})])
        row = json.loads(status["content"][0]["text"])
        self.assertEqual(row["owner"], "bob")
        self.assertNotIn("token", row)
        self.assertNotIn("lease", row)

    def test_wrong_owner_using_live_token(self):
        token = self.call("bob", "claim", id=self.task)["token"]
        with self.assertRaises(store.Error):
            self.call("carol", "report", id=self.task, token=token, **REPORT)
        self.now += store.LEASE
        self.call("carol", "claim", id=self.task)
        with self.assertRaises(store.Error):
            self.call("carol", "report", id=self.task, token=token, **REPORT)
        self.assertEqual(self.call("alice", "status", id=self.task)["state"], "claimed")

    def test_bad_cli_json_and_doctor(self):
        bad = subprocess.run(self.command("bob", "claim"), input="{", text=True, capture_output=True)
        self.assertNotEqual(bad.returncode, 0)
        self.assertNotIn("Traceback", bad.stderr)
        health = json.loads(subprocess.check_output(self.cli + ["doctor"]))
        self.assertEqual(health["integrity"], "ok")
        self.assertEqual(health["tasks"], {"queued": 1})
        self.folder.rename(self.folder.parent / "renamed")
        with self.assertRaisesRegex(store.Error, "wrong project"):
            with store.transaction(self.folder.parent / "renamed"):
                pass

    def test_install_twice_and_run_outside_checkout(self):
        install = [str(ROOT / "install.sh"), str(self.folder.parent / "bin")]
        dest = subprocess.check_output(install, text=True).strip()
        self.assertEqual(dest, subprocess.check_output(install, text=True).strip())
        health = subprocess.check_output([dest] + self.cli[1:] + ["doctor"],
                                         cwd=self.folder.parent, text=True)
        self.assertEqual(json.loads(health)["integrity"], "ok")
        Path(dest).write_text("different executable")
        self.assertNotEqual(subprocess.run(install, capture_output=True).returncode, 0)
        self.assertEqual(Path(dest).read_text(), "different executable")

    @unittest.skipUnless(shutil.which("gpg"), "GnuPG required for backup drill")
    def test_encrypted_move(self):
        self.now = int(time.time())
        old = self.call("bob", "claim", id=self.task)["token"]
        self.call("bob", "renew", id=self.task, token=old, checkpoint="resume here")
        for label in ("blocked", "closed"):
            tid = self.call("alice", "submit", **dict(REQUEST, key=label))["id"]
            token = self.call("carol", "claim", id=tid)["token"]
            state = "reported" if label == "closed" else "blocked"
            self.call("carol", "report", id=tid, token=token, **dict(REPORT,state=state))
            if label == "closed":
                self.call("alice", "close", id=tid, decision="accepted")
        bundle = self.folder.parent / "backup.gpg"
        target = self.folder.parent / "new-home" / "review"
        password = "synthetic test passphrase never used elsewhere"
        backup.export(self.folder, bundle, password)
        self.assertNotIn(b"PRIVATE", bundle.read_bytes())
        with self.assertRaises(store.Error):
            backup.restore(target, bundle, "wrong password")
        self.assertFalse(target.exists())
        with self.assertRaises(store.Error):
            backup.restore(target.with_name("wrong"), bundle, password)
        backup.restore(target, bundle, password)
        with self.assertRaises(store.Error):
            backup.restore(target, bundle, password)
        with self.assertRaises(store.Error):
            store.call(target, self.keys["alice"], "inbox", {})
        alice = (target / "alice.key").read_text()
        bob = (target / "bob.key").read_text()
        rows = store.call(target, alice, "inbox", {})
        self.assertEqual([r["state"] for r in rows], ["queued", "blocked"])
        self.assertEqual(rows[0]["checkpoint"], "resume here")
        self.assertEqual(store.call(target, alice, "status", dict(id=tid))["decision"], "accepted")
        store.call(target, bob, "claim", {"id": self.task})
        with self.assertRaises(store.Error):
            store.call(target, bob, "renew", dict(id=self.task, token=old))
        self.assertTrue(store.tick(target, lambda *args: self.send.append(args)))

    def test_expected_evidence_is_bound_to_request(self):
        request = dict(REQUEST,key="bound",expected_evidence="review/item_result.md")
        tid = self.call("alice", "submit", **request)["id"]
        with self.assertRaises(store.Error):
            self.call("alice", "submit", **dict(request,expected_evidence="other.md"))
        token = self.call("bob", "claim", id=tid)["token"]
        with self.assertRaisesRegex(store.Error, "evidence differs"):
            self.call("bob", "report", id=tid, token=token, **REPORT)
        row = self.call("bob", "report", id=tid, token=token,
                        **dict(REPORT, evidence="review/item_result.md"))
        self.assertEqual(row["state"], "reported")

    def test_wait_is_scoped_and_non_claiming(self):
        self.assertEqual(self.call("alice", "wait", seconds=0), [])
        self.assertEqual(self.call("bob", "wait", seconds=0),
                         [dict(id=self.task, state="queued")])
        token = self.call("bob", "claim", id=self.task)["token"]
        self.assertEqual(self.call("carol", "wait", seconds=0), [])
        self.call("bob", "report", id=self.task, token=token, **REPORT)
        self.assertEqual(self.call("bob", "wait", seconds=0), [])
        self.assertEqual(self.call("dave", "wait", seconds=0), [])
        self.assertEqual(self.call("alice", "wait", seconds=0),
                         [dict(id=self.task, state="reported")])
        for seconds in (-1, True, "9", 26, {}):
            with self.assertRaises(store.Error):
                self.call("alice", "wait", seconds=seconds)

    def test_wait_releases_database_between_polls(self):
        # Exercise a second process arriving while the requester is asleep.
        self.now = int(time.time())
        task = self.call("bob", "claim", id=self.task)
        cmd = self.cli + ["wait", str(self.folder / "alice.key"), "--seconds", "6"]
        with subprocess.Popen(cmd, stdout=subprocess.PIPE, text=True) as child:
            time.sleep(0.3)
            self.assertIsNone(child.poll())
            self.call("bob", "report", id=self.task, token=task["token"], **REPORT)
            result, _ = child.communicate(timeout=4)
        self.assertEqual(json.loads(result), [dict(id=self.task, state="reported")])

    def test_profile_uses_bound_roles_without_secrets(self):
        conf = subprocess.check_output(self.cli + ["profile", "claude", "bob", "alice"], text=True)
        servers = json.loads(conf)["mcpServers"]
        self.assertEqual(set(servers), {"coord-review-requester", "coord-review-reviewer"})
        for secret in self.keys.values():
            self.assertNotIn(secret, conf)
        server = servers["coord-review-reviewer"]
        self.assertEqual(server["command"], CLI)
        self.assertEqual(server["args"], ["--home", str(self.folder.parent), "review",
                                         "mcp", str(self.folder / "bob.key")])
        config = subprocess.check_output(self.cli + ["profile", "codex", "bob"], text=True)
        self.assertIn("[mcp_servers.coord-review-reviewer]", config)
        if sys.version_info >= (3, 11):
            import tomllib
            self.assertEqual(tomllib.loads(config)["mcp_servers"]["coord-review-reviewer"], server)
        fail = subprocess.run(self.cli+["profile", "claude", "bob", "carol"], capture_output=True)
        self.assertNotEqual(fail.returncode, 0)
        self.assertFalse(fail.stdout)

    def test_wait_over_mcp(self):
        cmd = self.cli + ["mcp", str(self.folder / "bob.key")]
        data = [dict(method="initialize", params=dict(protocolVersion="2025-11-25")),
                dict(method="tools/call", params=dict(name="wait", arguments={"seconds":0}))]
        payload = "".join(json.dumps(dict(item, id=n, jsonrpc="2.0"))+"\n" for n,item in enumerate(data))
        reply = subprocess.check_output(cmd, input=payload, text=True, timeout=5).splitlines()
        result = json.loads(reply[-1])["result"]
        self.assertFalse(result["isError"])
        self.assertEqual(json.loads(result["content"][0]["text"]),
                         [dict(id=self.task, state="queued")])

    def test_wait_can_read_while_another_writer_has_reserved_the_database(self):
        # A second BEGIN IMMEDIATE would block here. A snapshot reader can
        # still see the last committed queue while a writer prepares a change.
        with store.transaction(self.folder) as db:
            db.execute("UPDATE tasks SET state='closed' WHERE id=?", (self.task,))
            self.assertEqual(self.call("bob", "wait", seconds=0),
                             [dict(id=self.task, state="queued")])
            db.rollback()

    def test_wait_expiry_updates_log_and_fences_old_owner(self):
        first = self.call("bob", "claim", id=self.task)
        self.now += store.LEASE
        self.assertEqual(self.call("carol", "wait", seconds=0),
                         [dict(id=self.task, state="queued")])
        self.assertIn("expired", (self.folder/"COORDINATION.md").read_text())
        with self.assertRaises(store.Error):
            self.call("bob", "renew", id=self.task, token=first["token"])
