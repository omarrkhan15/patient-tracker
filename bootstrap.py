"""Run once before starting Django. Keep the persistent key directory private."""

import base64
import os
import secrets
from pathlib import Path
from cryptography.fernet import Fernet
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec


def create(path, data):
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    try:
        with path.open("xb") as file:
            os.chmod(path, 0o600)
            file.write(data)
    except FileExistsError:
        pass


if __name__ == "__main__":
    root = Path(os.environ.get("KEY_DIR", ".runtime/keys"))
    create(root / "session", secrets.token_urlsafe(48).encode())
    create(root / "clinical", Fernet.generate_key())
    create(
        Path(os.environ.get("PG_PASSWORD_FILE", ".runtime/db/password")),
        secrets.token_urlsafe(32).encode(),
    )
    key = ec.generate_private_key(ec.SECP256R1())
    create(
        root / "push.pem",
        key.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption(),
        ),
    )
    saved = serialization.load_pem_private_key((root / "push.pem").read_bytes(), None)
    public = saved.public_key().public_bytes(
        serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint
    )
    create(root / "push.public", base64.urlsafe_b64encode(public).rstrip(b"="))
