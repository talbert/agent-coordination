#!/bin/sh
# Install an isolated Python zip application. No account changes.
set -eu
umask 077
cd "$(dirname "$0")"
python3 - "${1:-$HOME/.local/bin}" <<'PY'
import os
from pathlib import Path
import shutil
import sys
import tempfile
import zipapp

if sys.version_info < (3, 10):
    sys.exit("Python 3.10 or newer required")
dest = Path(sys.argv[1]).expanduser().absolute()
dest.mkdir(mode=0o700, parents=True, exist_ok=True)
target = dest / "agent-coord"
with tempfile.TemporaryDirectory(dir=dest) as stage:
    root = Path(stage) / "src"
    (root / "coord").mkdir(parents=True)
    shutil.copyfile("agent-coord", root / "__main__.py")
    for name in ("__init__.py", "store.py", "tools.py", "backup.py"):
        shutil.copyfile(Path("coord") / name, root / "coord" / name)
    for path in root.rglob("*"):
        os.utime(path, (946684800, 946684800))
    exe = Path(stage) / "agent-coord"
    zipapp.create_archive(root, exe, interpreter=sys.executable)
    exe.chmod(0o700)
    try:
        os.link(exe, target)
    except FileExistsError:
        if target.is_symlink() or not target.is_file() or target.read_bytes() != exe.read_bytes():
            sys.exit("Existing executable differs. Install to a new directory to test upgrades.")
print(target)
PY
