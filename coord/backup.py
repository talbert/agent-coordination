"""Move one trusted project snapshot between Macs. Never restore in place."""
import getpass
import os
from pathlib import Path
import secrets
import sqlite3
import subprocess
import tempfile
import time

from . import store


def passphrase(confirm=False):
    with open("/dev/tty", "r"):
        value = getpass.getpass("Backup passphrase: ")
        if confirm:
            store.require(value == getpass.getpass("Repeat passphrase: "), "passphrases differ")
    return value


def crypt(src, dest, password, decrypt=False):
    store.require(password and "\n" not in password and "\r" not in password,
                  "invalid passphrase")
    with tempfile.TemporaryDirectory() as home:
        cmd = ["gpg", "--no-options", "--homedir", home, "--no-autostart", "--batch",
               "--no-tty", "--no-symkey-cache", "--pinentry-mode", "loopback",
               "--passphrase-fd", "0", "--output", str(dest)]
        if decrypt:
            cmd += ["--decrypt"]
        else:
            cmd += ["--cipher-algo", "AES256", "--s2k-count", "65011712", "--symmetric"]
        result = subprocess.run(cmd + [str(src)], input=(password + "\n").encode(),
                                capture_output=True, timeout=120)
        store.require(result.returncode == 0, "GnuPG failed. Check passphrase, file and GnuPG setup.")


def export(folder, archive, password):
    archive = archive.absolute()
    store.require(not archive.exists(), "archive exists")
    with tempfile.TemporaryDirectory(dir=folder) as private:
        snapshot = Path(private) / "snapshot"
        source = sqlite3.connect((folder / "queue.sqlite").as_uri() + "?mode=ro", uri=True)
        db = sqlite3.connect(snapshot)
        try:
            source.backup(db)
            store.require(db.execute("SELECT id FROM project").fetchone() == (folder.name,),
                          "project mismatch")
            db.execute("PRAGMA secure_delete=ON")
            db.execute("UPDATE clients SET digest=lower(hex(randomblob(32)))")
            db.execute("UPDATE tasks SET lease=NULL")
            db.commit()
            db.execute("VACUUM")
        finally:
            source.close()
            db.close()
        with tempfile.TemporaryDirectory(dir=archive.parent) as encrypted:
            bundle = Path(encrypted) / "snapshot.gpg"
            crypt(snapshot, bundle, password)
            os.link(bundle, archive)  # Exclusive, same filesystem. Never replace an archive.


def restore(folder, archive, password):
    store.require(not folder.exists(), "restore requires an unused project destination")
    folder.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=folder.parent) as stage:
        temp = Path(stage) / folder.name
        temp.mkdir(mode=0o700)
        raw = temp / "queue.sqlite"
        crypt(archive.absolute(), raw, password, decrypt=True)
        with store.transaction(temp) as db:
            db.execute("PRAGMA trusted_schema=OFF")
            store.require(db.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
                          and not db.execute("PRAGMA foreign_key_check").fetchall(),
                          "database check failed")
            for actor, role in db.execute("SELECT actor, role FROM clients").fetchall():
                store.require(role in store.ROLES, "invalid client role")
                token = secrets.token_hex(32)
                target = temp / (store.name(actor) + ".key")
                with target.open("x") as f:
                    os.fchmod(f.fileno(), 0o600)
                    f.write(token)
                db.execute("UPDATE clients SET digest=? WHERE actor=?", (store.digest(token), actor))
            now = int(time.time())
            db.execute("UPDATE tasks SET expires=0 WHERE state='claimed'")
            store.expire(db, now)
            for tid, in db.execute("SELECT id FROM tasks WHERE state!='closed'").fetchall():
                store.event(db, now, tid, "system", "restored", True)
        store.audit(temp)
        # Reserve the destination exclusively. Install the usable database last.
        folder.mkdir(mode=0o700)
        for path in [*temp.glob("*.key"), temp / "COORDINATION.md", raw]:
            os.link(path, folder / path.name)
