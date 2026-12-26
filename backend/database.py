"""SQLite database initialization, schema migration, and repository helpers."""
import json
import sqlite3
from contextlib import contextmanager
from typing import Any, Iterator

from backend.config import (
    DATA_DIR,
    DB_PATH,
    DEFAULT_GEOFENCE_RADIUS_M,
    DEFAULT_LOCATION_TIMEOUT_SEC,
    DEFAULT_MAX_GPS_ACCURACY_M,
    DEFAULT_SETTINGS,
    FIXED_CAMPUS_LATITUDE,
    FIXED_CAMPUS_LONGITUDE,
    RECOGNITION_MODEL_NAME,
)
from backend.security import utc_now_iso


def get_connection() -> sqlite3.Connection:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(DB_PATH), check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    conn.execute("PRAGMA journal_mode = WAL;")
    return conn


@contextmanager
def db_session() -> Iterator[sqlite3.Connection]:
    conn = get_connection()
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def _column_exists(conn: sqlite3.Connection, table: str, column: str) -> bool:
    rows = conn.execute(f"PRAGMA table_info({table})").fetchall()
    return any(r["name"] == column for r in rows)


def init_db() -> None:
    """Create all normalized tables and apply safe forward migrations."""
    with db_session() as conn:
        conn.executescript(
            """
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
        )

        # Forward migrations for pre-existing databases created before SFace / Student Portal integration
        if not _column_exists(conn, "users", "student_id"):
            conn.execute("ALTER TABLE users ADD COLUMN student_id INTEGER")
        if not _column_exists(conn, "biometric_templates", "model_name"):
            conn.execute(
                "ALTER TABLE biometric_templates ADD COLUMN model_name TEXT NOT NULL DEFAULT 'legacy_qr'"
            )
        if not _column_exists(conn, "biometric_templates", "is_fused"):
            conn.execute(
                "ALTER TABLE biometric_templates ADD COLUMN is_fused INTEGER NOT NULL DEFAULT 0"
            )
        if not _column_exists(conn, "students", "enrollment_status"):
            conn.execute(
                "ALTER TABLE students ADD COLUMN enrollment_status TEXT NOT NULL DEFAULT 'Not Enrolled'"
            )
        if not _column_exists(conn, "students", "account_status"):
            conn.execute(
                "ALTER TABLE students ADD COLUMN account_status TEXT NOT NULL DEFAULT 'Active'"
            )
        if not _column_exists(conn, "students", "enrollment_note"):
            conn.execute("ALTER TABLE students ADD COLUMN enrollment_note TEXT")
        if not _column_exists(conn, "recognition_logs", "wifi_status"):
            conn.execute("ALTER TABLE recognition_logs ADD COLUMN wifi_status TEXT")
        if not _column_exists(conn, "recognition_logs", "wifi_detail"):
            conn.execute("ALTER TABLE recognition_logs ADD COLUMN wifi_detail TEXT")
        if not _column_exists(conn, "recognition_logs", "failure_reason"):
            conn.execute("ALTER TABLE recognition_logs ADD COLUMN failure_reason TEXT")
        if not _column_exists(conn, "attendance_records", "session_id"):
            conn.execute("ALTER TABLE attendance_records ADD COLUMN session_id INTEGER")
        if not _column_exists(conn, "attendance_records", "verification_status"):
            conn.execute("ALTER TABLE attendance_records ADD COLUMN verification_status TEXT")
        if not _column_exists(conn, "recognition_logs", "geofence_status"):
            conn.execute("ALTER TABLE recognition_logs ADD COLUMN geofence_status TEXT")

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
                "INSERT OR IGNORE INTO settings (key, value_json, updated_at) VALUES (?, ?, ?)",
                (key, json.dumps(value), now),
            )

        # Seed the single fixed campus record ONLY if it does not yet exist.
        # Existing admin-updated coordinates are NEVER overwritten on restart or by student requests.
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
            # Keep settings table synchronized for initial fixed seed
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
                    "ON CONFLICT(key) DO UPDATE SET value_json=excluded.value_json, updated_at=excluded.updated_at",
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
                "INSERT OR REPLACE INTO settings (key, value_json, updated_at) VALUES ('sface_migrated', ?, ?)",
                (json.dumps(RECOGNITION_MODEL_NAME), now),
            )


def get_settings(conn: sqlite3.Connection) -> dict[str, Any]:
    rows = conn.execute("SELECT key, value_json FROM settings").fetchall()
    merged = dict(DEFAULT_SETTINGS)
    for row in rows:
        try:
            merged[row["key"]] = json.loads(row["value_json"])
        except (ValueError, TypeError):
            pass
    return merged


def log_audit(conn: sqlite3.Connection, actor: str, action: str, target: str = "", details: str = "") -> None:
    conn.execute(
        "INSERT INTO audit_logs (actor, action, target, details, timestamp) VALUES (?, ?, ?, ?, ?)",
        (actor, action, target, details, utc_now_iso()),
    )
