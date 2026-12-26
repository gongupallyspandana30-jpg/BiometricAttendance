"""Bootstrap default administrator/staff login accounts (no mock students or templates)."""
from __future__ import annotations

import logging
import os
import sqlite3

from backend.config import IS_PRODUCTION
from backend.database import db_session
from backend.security import hash_password, utc_now_iso

logger = logging.getLogger(__name__)


def ensure_default_users(conn: sqlite3.Connection) -> None:
    now = utc_now_iso()
    admin_env = os.getenv("FACE_MATRIX_ADMIN_PASSWORD", "").strip()
    staff_env = os.getenv("FACE_MATRIX_STAFF_PASSWORD", "").strip()

    if IS_PRODUCTION and (not admin_env or not staff_env):
        logger.warning(
            "FACE_MATRIX_ADMIN_PASSWORD or FACE_MATRIX_STAFF_PASSWORD is not set in production. "
            "Set strong env vars before exposing this server publicly."
        )

    accounts = [
        ("admin", "Administrator", "Administrator", "admin@facematrix.edu", admin_env or "FaceMatrix@2026"),
        ("staff", "Prof. Rajesh Kumar", "Faculty Staff", "staff@facematrix.edu", staff_env or "Staff@2026"),
    ]
    for username, full_name, role, email, password in accounts:
        exists = conn.execute("SELECT 1 FROM users WHERE username = ?", (username,)).fetchone()
        if not exists:
            p_hash, p_salt = hash_password(password)
            conn.execute(
                """INSERT INTO users (username, full_name, role, email, password_hash, password_salt, created_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?)""",
                (username, full_name, role, email, p_hash, p_salt, now),
            )


def bootstrap_accounts() -> None:
    with db_session() as conn:
        ensure_default_users(conn)
