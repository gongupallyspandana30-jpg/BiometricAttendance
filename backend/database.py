"""Dual-engine Database Layer — PostgreSQL (`DATABASE_URL`) in production, SQLite locally.

When `DATABASE_URL` is configured (e.g. Neon, Supabase, or Render Postgres), all accounts,
students, enrolled 128-D SFace embeddings, thumbnails, campus coordinates, sessions, and
attendance records persist permanently across container restarts and redeploys.
When `DATABASE_URL` is unset, local SQLite at `DB_PATH` is used seamlessly.
"""
from __future__ import annotations

import json
import re
import sqlite3
import time
from contextlib import contextmanager
from typing import Any, Iterator

from backend.config import (
    DATABASE_URL,
    DATA_DIR,
    DB_PATH,
    DEFAULT_GEOFENCE_RADIUS_M,
    DEFAULT_LOCATION_TIMEOUT_SEC,
    DEFAULT_MAX_GPS_ACCURACY_M,
    DEFAULT_SETTINGS,
    FIXED_CAMPUS_LATITUDE,
    FIXED_CAMPUS_LONGITUDE,
    IS_POSTGRES,
    RECOGNITION_MODEL_NAME,
)
from backend.security import utc_now_iso

_SERIAL_ID_TABLES = frozenset({
    "users",
    "students",
    "biometric_templates",
    "attendance_records",
    "recognition_logs",
    "audit_logs",
    "wifi_sessions",
    "attendance_sessions",
})

_INSERT_TABLE_RE = re.compile(r"^\s*INSERT\s+INTO\s+([a-zA-Z_][a-zA-Z0-9_]*)\b", re.IGNORECASE)
_LIKE_RE = re.compile(r"\bLIKE\b", re.IGNORECASE)


class _HybridRow:
    """sqlite3.Row-compatible row supporting both row[0] and row['col'] plus dict(row)."""

    __slots__ = ("_values", "_cols", "_index")

    def __init__(self, values: tuple[Any, ...], cols: list[str]) -> None:
        self._values = values
        self._cols = cols
        self._index = {c: i for i, c in enumerate(cols)}

    def keys(self) -> list[str]:
        return list(self._cols)

    def get(self, key: str, default: Any = None) -> Any:
        idx = self._index.get(key)
        return self._values[idx] if idx is not None else default

    def __getitem__(self, key: int | slice | str) -> Any:
        if isinstance(key, (int, slice)):
            return self._values[key]
        return self._values[self._index[key]]

    def __iter__(self) -> Iterator[Any]:
        return iter(self._values)

    def __len__(self) -> int:
        return len(self._values)

    def __contains__(self, item: object) -> bool:
        return item in self._index or item in self._values

    def __repr__(self) -> str:
        return f"_HybridRow({dict(self)!r})"


def _translate_sql_for_pg(sql: str) -> tuple[str, bool]:
    """Translate SQLite-flavored SQL to PostgreSQL (`%s` placeholders, `ILIKE`, `RETURNING id`)."""
    out: list[str] = []
    in_quote = False
    i = 0
    n = len(sql)
    while i < n:
        ch = sql[i]
        if ch == "'":
            out.append(ch)
            if in_quote and i + 1 < n and sql[i + 1] == "'":
                out.append("'")
                i += 2
                continue
            in_quote = not in_quote
        elif not in_quote and ch == "?":
            out.append("%s")
        elif not in_quote and ch == "%":
            out.append("%%")
        else:
            out.append(ch)
        i += 1
    translated = "".join(out)
    # Match SQLite's case-insensitive LIKE semantics
    translated = _LIKE_RE.sub("ILIKE", translated)

    wants_returning_id = False
    m = _INSERT_TABLE_RE.match(translated)
    if m and m.group(1).lower() in _SERIAL_ID_TABLES:
        stripped = translated.rstrip().rstrip(";")
        if "RETURNING" not in stripped.upper():
            translated = f"{stripped} RETURNING id"
            wants_returning_id = True
    return translated, wants_returning_id


class _PgCursorWrapper:
    def __init__(self, cur: Any, cols: list[str] | None, lastrowid: int | None = None) -> None:
        self._cur = cur
        self._cols = cols or []
        self.lastrowid = lastrowid
        self.rowcount = getattr(cur, "rowcount", -1)

    def fetchone(self) -> _HybridRow | None:
        row = self._cur.fetchone()
        if row is None:
            return None
        return _HybridRow(tuple(row), self._cols)

    def fetchall(self) -> list[_HybridRow]:
        rows = self._cur.fetchall()
        return [_HybridRow(tuple(r), self._cols) for r in rows]


class _PgCompatConnection:
    """Thin psycopg v3 wrapper exposing the exact sqlite3.Connection API used by FACE MATRIX."""

    def __init__(self, raw_conn: Any) -> None:
        self._conn = raw_conn
        self.is_postgres = True

    def execute(self, sql: str, params: tuple[Any, ...] | list[Any] = ()) -> _PgCursorWrapper:
        pg_sql, wants_id = _translate_sql_for_pg(sql)
        cur = self._conn.cursor()
        if params:
            cur.execute(pg_sql, tuple(params))
        else:
            cur.execute(pg_sql)
        if wants_id:
            ret = cur.fetchone()
            last_id = int(ret[0]) if ret and ret[0] is not None else None
            return _PgCursorWrapper(cur, ["id"], lastrowid=last_id)
        cols = [d.name for d in cur.description] if cur.description else []
        return _PgCursorWrapper(cur, cols)

    def executescript(self, script: str) -> None:
        cur = self._conn.cursor()
        for stmt in script.split(";"):
            s = stmt.strip()
            if s:
                cur.execute(s)

    def commit(self) -> None:
        self._conn.commit()

    def rollback(self) -> None:
        self._conn.rollback()

    def close(self) -> None:
        self._conn.close()


def get_database_backend() -> str:
    return "postgresql" if IS_POSTGRES else "sqlite"


def get_connection() -> Any:
    if IS_POSTGRES:
        try:
            import psycopg
        except ImportError as exc:
            raise RuntimeError(
                "DATABASE_URL is set, but psycopg is not installed. Run: pip install 'psycopg[binary]>=3.2.0'"
            ) from exc
        last_err: Exception | None = None
        for attempt in range(3):
            try:
                raw = psycopg.connect(DATABASE_URL, connect_timeout=10)
                return _PgCompatConnection(raw)
            except Exception as exc:
                last_err = exc
                if attempt < 2:
                    time.sleep(1.5 * (attempt + 1))
        raise RuntimeError(f"Could not connect to PostgreSQL after 3 attempts: {last_err}") from last_err

    DATA_DIR.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(DB_PATH), check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    conn.execute("PRAGMA journal_mode = WAL;")
    return conn


@contextmanager
def db_session() -> Iterator[Any]:
    conn = get_connection()
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def check_db_connected() -> bool:
    try:
        with db_session() as conn:
            conn.execute("SELECT 1").fetchone()
        return True
    except Exception:
        return False


def _column_exists(conn: Any, table: str, column: str) -> bool:
    if IS_POSTGRES:
        row = conn.execute(
            """SELECT 1 FROM information_schema.columns
               WHERE table_schema = 'public' AND table_name = ? AND column_name = ?""",
            (table, column),
        ).fetchone()
        return row is not None
    rows = conn.execute(f"PRAGMA table_info({table})").fetchall()
    return any(r["name"] == column for r in rows)


_SQLITE_SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    username TEXT UNIQUE NOT NULL,
    full_name TEXT NOT NULL,
    role TEXT NOT NULL DEFAULT 'staff',
    email TEXT,
    student_id INTEGER,
    password_hash TEXT NOT NULL,
    password_salt TEXT NOT NULL,
    reset_code_hash TEXT,
    reset_expires_at TEXT,
    created_at TEXT NOT NULL,
    last_login TEXT
);

CREATE TABLE IF NOT EXISTS sessions (
    token_hash TEXT PRIMARY KEY,
    user_id INTEGER NOT NULL,
    remember_me INTEGER NOT NULL DEFAULT 0,
    expires_at TEXT NOT NULL,
    created_at TEXT NOT NULL,
    FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS students (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    roll_number TEXT UNIQUE NOT NULL,
    full_name TEXT NOT NULL,
    department TEXT NOT NULL,
    course TEXT NOT NULL,
    academic_year TEXT NOT NULL,
    section TEXT NOT NULL,
    email TEXT NOT NULL,
    phone TEXT NOT NULL,
    consent_given INTEGER NOT NULL DEFAULT 0,
    consent_timestamp TEXT,
    alt_attendance_opt_in INTEGER NOT NULL DEFAULT 0,
    enrollment_status TEXT NOT NULL DEFAULT 'Not Enrolled',
    account_status TEXT NOT NULL DEFAULT 'Active',
    enrollment_note TEXT,
    is_demo INTEGER NOT NULL DEFAULT 0,
    thumbnail_b64 TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS biometric_templates (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    student_id INTEGER NOT NULL,
    embedding_json TEXT NOT NULL,
    pixel_preview_json TEXT,
    quality_score REAL NOT NULL DEFAULT 0.0,
    sample_index INTEGER NOT NULL DEFAULT 1,
    embedding_dim INTEGER NOT NULL DEFAULT 128,
    model_name TEXT NOT NULL DEFAULT 'sface_2021dec',
    is_fused INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    FOREIGN KEY (student_id) REFERENCES students(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS attendance_records (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    student_id INTEGER NOT NULL,
    attendance_date TEXT NOT NULL,
    timestamp TEXT NOT NULL,
    status TEXT NOT NULL,
    method TEXT NOT NULL,
    confidence REAL,
    l2_distance REAL,
    matrix_op_note TEXT,
    marked_by TEXT,
    is_demo INTEGER NOT NULL DEFAULT 0,
    session_id INTEGER,
    verification_status TEXT,
    FOREIGN KEY (student_id) REFERENCES students(id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_attendance_date ON attendance_records(attendance_date);
CREATE INDEX IF NOT EXISTS idx_attendance_student ON attendance_records(student_id);

CREATE TABLE IF NOT EXISTS recognition_logs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    student_id INTEGER,
    timestamp TEXT NOT NULL,
    matched INTEGER NOT NULL,
    confidence REAL,
    l2_distance REAL,
    threshold_used REAL,
    query_norm REAL,
    calc_time_ms REAL,
    source TEXT NOT NULL DEFAULT 'webcam',
    is_demo INTEGER NOT NULL DEFAULT 0,
    matrix_summary_json TEXT,
    wifi_status TEXT,
    wifi_detail TEXT,
    failure_reason TEXT,
    geofence_status TEXT,
    FOREIGN KEY (student_id) REFERENCES students(id) ON DELETE SET NULL
);

CREATE TABLE IF NOT EXISTS settings (
    key TEXT PRIMARY KEY,
    value_json TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS audit_logs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    actor TEXT NOT NULL,
    action TEXT NOT NULL,
    target TEXT,
    details TEXT,
    timestamp TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS wifi_sessions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id TEXT UNIQUE NOT NULL,
    username TEXT NOT NULL,
    framed_ip_address TEXT NOT NULL,
    nas_ip_address TEXT,
    ssid TEXT,
    ap_name TEXT,
    acct_status TEXT NOT NULL DEFAULT 'Start',
    started_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    stopped_at TEXT
);

CREATE INDEX IF NOT EXISTS idx_wifi_username ON wifi_sessions(username);
CREATE INDEX IF NOT EXISTS idx_wifi_ip ON wifi_sessions(framed_ip_address);

CREATE TABLE IF NOT EXISTS attendance_sessions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    title TEXT NOT NULL,
    department TEXT NOT NULL DEFAULT 'All Departments',
    session_date TEXT NOT NULL,
    start_time TEXT,
    end_time TEXT,
    is_active INTEGER NOT NULL DEFAULT 1,
    created_by TEXT,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS campus (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    campus_name TEXT NOT NULL,
    latitude REAL NOT NULL,
    longitude REAL NOT NULL,
    radius_meters REAL NOT NULL DEFAULT 100.0,
    max_gps_accuracy REAL NOT NULL DEFAULT 50.0,
    location_timeout_sec INTEGER NOT NULL DEFAULT 15,
    require_geofence INTEGER NOT NULL DEFAULT 1,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS verification_challenges (
    token_hash TEXT PRIMARY KEY,
    student_id INTEGER NOT NULL,
    distance_m REAL,
    accuracy_m REAL,
    geofence_status TEXT NOT NULL,
    issued_at TEXT NOT NULL,
    expires_at TEXT NOT NULL,
    used_at TEXT,
    FOREIGN KEY (student_id) REFERENCES students(id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_vc_student ON verification_challenges(student_id);
"""

_POSTGRES_SCHEMA = re.sub(
    r"\bREAL\b",
    "DOUBLE PRECISION",
    _SQLITE_SCHEMA.replace("INTEGER PRIMARY KEY AUTOINCREMENT", "SERIAL PRIMARY KEY"),
)


def init_db() -> None:
    """Create all normalized tables and apply safe forward migrations on SQLite or PostgreSQL."""
    with db_session() as conn:
        conn.executescript(_POSTGRES_SCHEMA if IS_POSTGRES else _SQLITE_SCHEMA)

        # Forward migrations for pre-existing databases
        migrations = [
            ("users", "student_id", "INTEGER"),
            ("biometric_templates", "model_name", "TEXT NOT NULL DEFAULT 'legacy_qr'"),
            ("biometric_templates", "is_fused", "INTEGER NOT NULL DEFAULT 0"),
            ("students", "enrollment_status", "TEXT NOT NULL DEFAULT 'Not Enrolled'"),
            ("students", "account_status", "TEXT NOT NULL DEFAULT 'Active'"),
            ("students", "enrollment_note", "TEXT"),
            ("recognition_logs", "wifi_status", "TEXT"),
            ("recognition_logs", "wifi_detail", "TEXT"),
            ("recognition_logs", "failure_reason", "TEXT"),
            ("recognition_logs", "geofence_status", "TEXT"),
            ("attendance_records", "session_id", "INTEGER"),
            ("attendance_records", "verification_status", "TEXT"),
        ]
        for table, col, ddl in migrations:
            if not _column_exists(conn, table, col):
                conn.execute(f"ALTER TABLE {table} ADD COLUMN {col} {ddl}")

        # Sync existing students who already enrolled real SFace templates
        conn.execute(
            """UPDATE students
               SET enrollment_status = 'Enrolled'
               WHERE enrollment_status = 'Not Enrolled'
                 AND id IN (SELECT DISTINCT student_id FROM biometric_templates WHERE model_name = ?)""",
            (RECOGNITION_MODEL_NAME,),
        )

        now = utc_now_iso()
        for key, value in DEFAULT_SETTINGS.items():
            conn.execute(
                "INSERT INTO settings (key, value_json, updated_at) VALUES (?, ?, ?) "
                "ON CONFLICT (key) DO NOTHING",
                (key, json.dumps(value), now),
            )

        # Seed the single fixed campus record ONLY if it does not yet exist.
        campus_row = conn.execute("SELECT id, latitude, longitude FROM campus WHERE id = 1").fetchone()
        inst_row = conn.execute("SELECT value_json FROM settings WHERE key = 'institution_name'").fetchone()
        campus_name = DEFAULT_SETTINGS["institution_name"]
        if inst_row:
            try:
                parsed_name = json.loads(inst_row["value_json"])
                if isinstance(parsed_name, str) and parsed_name.strip():
                    campus_name = parsed_name.strip()
            except (ValueError, TypeError):
                pass
        if not campus_row:
            conn.execute(
                """INSERT INTO campus
                   (id, campus_name, latitude, longitude, radius_meters, max_gps_accuracy,
                    location_timeout_sec, require_geofence, updated_at)
                   VALUES (1, ?, ?, ?, ?, ?, ?, 1, ?)""",
                (
                    campus_name,
                    FIXED_CAMPUS_LATITUDE,
                    FIXED_CAMPUS_LONGITUDE,
                    DEFAULT_GEOFENCE_RADIUS_M,
                    DEFAULT_MAX_GPS_ACCURACY_M,
                    DEFAULT_LOCATION_TIMEOUT_SEC,
                    now,
                ),
            )
            for k, v in (
                ("campus_latitude", FIXED_CAMPUS_LATITUDE),
                ("campus_longitude", FIXED_CAMPUS_LONGITUDE),
                ("geofence_radius_m", DEFAULT_GEOFENCE_RADIUS_M),
                ("max_gps_accuracy_m", DEFAULT_MAX_GPS_ACCURACY_M),
                ("location_timeout_sec", DEFAULT_LOCATION_TIMEOUT_SEC),
                ("require_geofence", True),
            ):
                conn.execute(
                    "INSERT INTO settings (key, value_json, updated_at) VALUES (?, ?, ?) "
                    "ON CONFLICT (key) DO UPDATE SET value_json = EXCLUDED.value_json, updated_at = EXCLUDED.updated_at",
                    (k, json.dumps(v), now),
                )

        # Backfill verification_status for pre-existing attendance rows
        conn.execute(
            "UPDATE attendance_records SET verification_status = 'Verified' WHERE verification_status IS NULL"
        )

        # One-time threshold migration if DB still holds the old legacy QR threshold (0.72)
        thr_row = conn.execute("SELECT value_json FROM settings WHERE key = 'similarity_threshold'").fetchone()
        migrated_flag = conn.execute("SELECT value_json FROM settings WHERE key = 'sface_migrated'").fetchone()
        if not migrated_flag:
            if thr_row:
                try:
                    cur_thr = float(json.loads(thr_row["value_json"]))
                    if abs(cur_thr - 0.72) < 1e-6:
                        conn.execute(
                            "UPDATE settings SET value_json = ?, updated_at = ? WHERE key = 'similarity_threshold'",
                            (json.dumps(DEFAULT_SETTINGS["similarity_threshold"]), now),
                        )
                except (ValueError, TypeError):
                    pass
            conn.execute(
                "INSERT INTO settings (key, value_json, updated_at) VALUES ('sface_migrated', ?, ?) "
                "ON CONFLICT (key) DO UPDATE SET value_json = EXCLUDED.value_json, updated_at = EXCLUDED.updated_at",
                (json.dumps(RECOGNITION_MODEL_NAME), now),
            )


def get_settings(conn: Any) -> dict[str, Any]:
    rows = conn.execute("SELECT key, value_json FROM settings").fetchall()
    merged = dict(DEFAULT_SETTINGS)
    for row in rows:
        try:
            merged[row["key"]] = json.loads(row["value_json"])
        except (ValueError, TypeError):
            pass
    return merged


def log_audit(conn: Any, actor: str, action: str, target: str = "", details: str = "") -> None:
    conn.execute(
        "INSERT INTO audit_logs (actor, action, target, details, timestamp) VALUES (?, ?, ?, ?, ?)",
        (actor, action, target, details, utc_now_iso()),
    )
