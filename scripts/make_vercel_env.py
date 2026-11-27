"""Prints the secret environment variables to paste into Vercel. Run once and keep the output private."""

import base64
import secrets
from cryptography.fernet import Fernet
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec

key = ec.generate_private_key(ec.SECP256R1())
pem = key.private_bytes(
    serialization.Encoding.PEM,
    serialization.PrivateFormat.PKCS8,
    serialization.NoEncryption(),
)
public = key.public_key().public_bytes(
    serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint
)
print("SESSION_KEY=" + secrets.token_urlsafe(48))
print("CLINICAL_KEY=" + Fernet.generate_key().decode())
print("VAPID_PRIVATE_PEM_B64=" + base64.b64encode(pem).decode())
print("VAPID_PUBLIC_KEY=" + base64.urlsafe_b64encode(public).rstrip(b"=").decode())
print("CRON_SECRET=" + secrets.token_urlsafe(32))
