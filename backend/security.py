"""Cryptographic password hashing and session token utilities."""
import hashlib
import hmac
import secrets
from datetime import datetime, timedelta, timezone

from backend.config import PBKDF2_ITERATIONS, REMEMBER_ME_TTL_DAYS, SESSION_TTL_HOURS


def hash_password(password: str, salt: str | None = None) -> tuple[str, str]:
    """Hash password with salted PBKDF2-HMAC-SHA256."""
    if salt is None:
        salt = secrets.token_hex(16)
    dk = hashlib.pbkdf2_hmac(
        "sha256",
        password.encode("utf-8"),
        bytes.fromhex(salt),
        PBKDF2_ITERATIONS,
    )
    return dk.hex(), salt


def verify_password(password: str, stored_hash: str, salt: str) -> bool:
    """Constant-time PBKDF2 password verification."""
    candidate, _ = hash_password(password, salt)
    return hmac.compare_digest(candidate, stored_hash)


def generate_session_token() -> str:
    """Generate a high-entropy bearer session token."""
    return secrets.token_urlsafe(32)


def hash_token(token: str) -> str:
    """Hash a session token before persisting in SQLite."""
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def generate_reset_code() -> str:
    """Generate a 6-digit password reset verification code."""
    return f"{secrets.randbelow(1_000_000):06d}"


def session_expiry(remember_me: bool = False) -> str:
    now = datetime.now(timezone.utc)
    delta = timedelta(days=REMEMBER_ME_TTL_DAYS) if remember_me else timedelta(hours=SESSION_TTL_HOURS)
    return (now + delta).isoformat()


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def local_now() -> datetime:
    return datetime.now()
