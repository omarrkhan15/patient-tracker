"""Encrypted, complete backup and isolated restore drill for the small Compose demo."""

import argparse
import base64
import getpass
import json
import os
import secrets
import subprocess
from pathlib import Path
from cryptography.fernet import Fernet
from cryptography.hazmat.primitives.kdf.scrypt import Scrypt

KEY_FILES = ("clinical", "session", "push.pem", "push.public")
MAGIC = b"PTRK1"
ROOT = Path(__file__).resolve().parents[1]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["backup", "verify"])
    parser.add_argument("file", type=Path)
    parser.add_argument("--project", default="patient-tracker")
    args = parser.parse_args()
    password = os.getenv("TRACKER_BACKUP_PASSPHRASE") or getpass.getpass(
        "Backup passphrase (at least 16 characters): "
    )
    if len(password) < 16:
        parser.error("Use a passphrase of at least 16 characters.")
    compose = ["docker", "compose", "-p", args.project]

    def run(parts, body=None):
        return subprocess.run(
            [*compose, *parts], input=body, stdout=subprocess.PIPE, check=True, cwd=ROOT
        ).stdout

    def db(*args, body=None):
        return run(["exec", "-T", "db", *args], body)

    def cipher(salt):
        raw = Scrypt(salt=salt, length=32, n=2**17, r=8, p=1).derive(password.encode())
        return Fernet(base64.urlsafe_b64encode(raw))

    if args.action == "backup":
        dump = db("pg_dump", "-Fc", "-U", "tracker", "-d", "patient_tracker_demo")
        keys = {
            name: base64.b64encode(run(["exec", "-T", "web", "cat", "/keys/" + name])).decode()
            for name in KEY_FILES
        }
        payload = json.dumps({"dump": base64.b64encode(dump).decode(), "keys": keys}).encode()
        salt = secrets.token_bytes(16)
        args.file.parent.mkdir(parents=True, exist_ok=True)
        with args.file.open("xb") as file:
            os.chmod(args.file, 0o600)
            file.write(MAGIC + salt + cipher(salt).encrypt(payload))
        print("Encrypted database and deployment keys saved.")
        return
    envelope = args.file.read_bytes()
    if not envelope.startswith(MAGIC):
        parser.error("Unknown backup format.")
    bundle = json.loads(cipher(envelope[5:21]).decrypt(envelope[21:]))
    # Always create a new database. The live and classroom databases are never restore targets.
    name = "pt_restore_" + secrets.token_hex(8)
    db("createdb", "-U", "tracker", name)
    try:
        db(
            "pg_restore",
            "--exit-on-error",
            "--no-owner",
            "-U",
            "tracker",
            "-d",
            name,
            body=base64.b64decode(bundle["dump"]),
        )
        verifier = """import base64,json,os,pathlib,sys
root=pathlib.Path(os.environ['KEY_DIR'])
root.mkdir(mode=0o700)
for name,encoded in json.load(sys.stdin).items():
    if name not in ('clinical','session','push.pem','push.public'): raise ValueError('Unexpected key')
    (root/name).write_bytes(base64.b64decode(encoded))
os.execvp('python',['python','manage.py','record_digest'])"""
        result = run(
            [
                "run",
                "--no-deps",
                "--rm",
                "-T",
                "-e",
                "PGDATABASE=" + name,
                "-e",
                "KEY_DIR=/tmp/restored-keys",
                "web",
                "python",
                "-c",
                verifier,
            ],
            json.dumps(bundle["keys"]).encode(),
        )
        print("Restored copy:", result.decode().strip())
    finally:
        db("dropdb", "-U", "tracker", name)


if __name__ == "__main__":
    main()
