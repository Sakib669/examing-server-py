import asyncio
import base64
import hashlib
import hmac
import json
import secrets
from typing import Any

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError

_hasher = PasswordHasher(time_cost=2, memory_cost=19456, parallelism=1, hash_len=32, salt_len=16)


def b64url_encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def b64url_decode(text: str) -> bytes:
    padding = "=" * (-len(text) % 4)
    return base64.urlsafe_b64decode(text + padding)


def safe_equal(a: str, b: str) -> bool:
    return hmac.compare_digest(a.encode("utf-8"), b.encode("utf-8"))


def _sign(data: str, secret: str) -> str:
    return b64url_encode(hmac.new(secret.encode("utf-8"), data.encode("utf-8"), hashlib.sha256).digest())


def sign_payload(payload: Any, secret: str) -> str:
    body = b64url_encode(json.dumps(payload, separators=(",", ":"), ensure_ascii=False).encode("utf-8"))
    return f"{body}.{_sign(body, secret)}"


def verify_signed_payload(token: str, secret: str) -> Any | None:
    parts = token.split(".")
    if len(parts) != 2:
        return None
    body, signature = parts
    if not body or not signature:
        return None
    if not safe_equal(_sign(body, secret), signature):
        return None
    try:
        return json.loads(b64url_decode(body).decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        return None


def hmac_hex(data: str, secret: str) -> str:
    return hmac.new(secret.encode("utf-8"), data.encode("utf-8"), hashlib.sha256).hexdigest()


def sha256_hex(data: str | bytes) -> str:
    if isinstance(data, str):
        data = data.encode("utf-8")
    return hashlib.sha256(data).hexdigest()


def random_hex(num_bytes: int = 16) -> str:
    return secrets.token_hex(num_bytes)


async def hash_password(password: str) -> str:
    return await asyncio.to_thread(_hasher.hash, password)


async def verify_password(password_hash: str, password: str) -> bool:
    try:
        return await asyncio.to_thread(_hasher.verify, password_hash, password)
    except (VerifyMismatchError, VerificationError, InvalidHashError):
        return False
