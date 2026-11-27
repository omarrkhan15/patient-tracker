"""Run after the browser rehearsal in the selected isolated Compose demo."""

import argparse
import json
import os
import secrets
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from urllib.request import urlopen

p = argparse.ArgumentParser()
p.add_argument("--project", required=True)
p.add_argument("--base", required=True)
p.add_argument("--output", type=Path, required=True)
args = p.parse_args()
root = Path(__file__).resolve().parents[1]
compose = ["docker", "compose", "-p", args.project]


def run(command, env=None):
    return subprocess.check_output(command, cwd=root, env=env, text=True).strip()


def digest():
    return run(compose + ["exec", "-T", "web", "python", "manage.py", "record_digest"])


before = digest()
with tempfile.TemporaryDirectory() as folder:
    backup = Path(folder) / "rehearsal.ptbak"
    env = {**os.environ, "TRACKER_BACKUP_PASSPHRASE": secrets.token_urlsafe(32)}
    helper = [sys.executable, str(root / "scripts/recovery.py")]
    run(helper + ["backup", str(backup), "--project", args.project], env)
    run(compose + ["restart", "db", "web", "worker"])
    for attempt in range(60):
        try:
            with urlopen(args.base + "/health", timeout=2) as response:
                if response.read() == b"ok":
                    break
        except OSError:
            pass
        time.sleep(1)
    after = digest()
    restored = run(helper + ["verify", str(backup), "--project", args.project], env).removeprefix(
        "Restored copy: "
    )
    result = {
        "before": before,
        "after_restart": after,
        "restored_with_recovered_keys": restored,
        "match": before == after == restored,
        "encrypted_backup_bytes": backup.stat().st_size,
    }
    args.output.write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(json.dumps(result))
    if not result["match"]:
        raise SystemExit("Restored records differ.")
