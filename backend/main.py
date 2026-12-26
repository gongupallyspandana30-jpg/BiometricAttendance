"""FACE MATRIX — FastAPI Backend Server & REST API (Real OpenCV YuNet + SFace)."""
from __future__ import annotations

import csv
import io
import json
import sqlite3
import tempfile
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone
from typing import Any

import numpy as np
from fastapi import Depends, FastAPI, Header, HTTPException, Query, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from backend.biometrics import (
    BiometricModelUnavailableError,
    FaceProcessingError,
    detect_faces_b64,
    fuse_embeddings,
    get_model_status,
    match_embedding,
    process_face_image,
    verify_multi_frame_liveness,
)
from backend.config import (
    APP_ENV,
    APP_NAME,
    APP_TAGLINE,
    APP_VERSION,
    DB_PATH,
    DEFAULT_L2_THRESHOLD,
    DEFAULT_SETTINGS,
    DEFAULT_SIMILARITY_THRESHOLD,
    DEPARTMENTS,
    DEPT_SHORT,
    EMBEDDING_DIM,
    FRONTEND_DIR,
    IS_POSTGRES,
    RECOGNITION_MODEL_NAME,
    get_allowed_origins,
    get_wifi_env_config,
)
from backend.database import check_db_connected, db_session, get_database_backend, get_settings, init_db, log_audit
from backend.matrix_engine import execute_operation
from backend.security import (
    generate_reset_code,
    generate_session_token,
    hash_password,
    hash_token,
    session_expiry,
    utc_now_iso,
    verify_password,
)
from backend.seed_data import bootstrap_accounts
from backend.attendance_service import (
    determine_attendance_status,
    get_active_attendance_session,
    get_verification_outcomes_summary,
    record_attendance,
)
from backend.face_service import verify_student_face_frames
from backend.gps_service import (
    check_rate_limit,
    consume_location_challenge,
    get_campus_config,
    issue_location_challenge,
    update_campus_config,
    verify_location_against_campus,
)
from backend.geofence import verify_campus_geofence
from backend.wifi_auth import get_client_ip, verify_college_wifi, verify_webhook_secret

app = FastAPI(title=APP_NAME, version=APP_VERSION)

_cors_origins = get_allowed_origins()
_cors_credentials = "*" not in _cors_origins

app.add_middleware(
    CORSMiddleware,
    allow_origins=_cors_origins,
    allow_credentials=_cors_credentials,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.middleware("http")
async def security_and_cache_headers(request: Request, call_next):
    response = await call_next(request)
    path = request.url.path
    if path == "/" or path.startswith("/js/") or path.startswith("/css/"):
        response.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
        response.headers["Pragma"] = "no-cache"
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
    response.headers.setdefault("Permissions-Policy", "camera=(self), geolocation=(self)")
    return response


@app.on_event("startup")
def on_startup() -> None:
    init_db()
    bootstrap_accounts()


# ---------------------------------------------------------------------------
# Auth helpers
# ---------------------------------------------------------------------------
def _extract_token(authorization: str | None) -> str | None:
    if not authorization:
        return None
    parts = authorization.strip().split(" ", 1)
    if len(parts) == 2 and parts[0].lower() == "bearer":
        return parts[1].strip()
    return authorization.strip()


def get_current_user(authorization: str | None = Header(default=None)) -> dict[str, Any]:
    token = _extract_token(authorization)
    if not token:
        raise HTTPException(status_code=401, detail="Authentication required.")
    t_hash = hash_token(token)
    now = datetime.now(timezone.utc).isoformat()
    with db_session() as conn:
        row = conn.execute(
            """SELECT u.id, u.username, u.full_name, u.role, u.email, u.student_id, u.last_login, s.expires_at, s.token_hash
               FROM sessions s
               JOIN users u ON u.id = s.user_id
               WHERE s.token_hash = ?""",
            (t_hash,),
        ).fetchone()
        if not row:
            raise HTTPException(status_code=401, detail="Invalid or expired session.")
        try:
            exp_dt = datetime.fromisoformat(str(row["expires_at"]))
            if exp_dt.tzinfo is None:
                exp_dt = exp_dt.replace(tzinfo=timezone.utc)
            is_expired = datetime.now(timezone.utc) > exp_dt
        except ValueError:
            is_expired = str(row["expires_at"]) < now
        if is_expired:
            conn.execute("DELETE FROM sessions WHERE token_hash = ?", (t_hash,))
            raise HTTPException(status_code=401, detail="Session expired. Please sign in again.")
        return dict(row)


# ---------------------------------------------------------------------------
# Pydantic request schemas
# ---------------------------------------------------------------------------
class LoginRequest(BaseModel):
    username: str
    password: str
    remember_me: bool = False


class ForgotPasswordRequest(BaseModel):
    username: str


class ResetPasswordRequest(BaseModel):
    username: str
    reset_code: str
    new_password: str = Field(min_length=6)


class BiometricPreviewRequest(BaseModel):
    image_b64: str


class BiometricDetectRequest(BaseModel):
    image_b64: str


class StudentEnrollRequest(BaseModel):
    roll_number: str
    full_name: str
    department: str
    course: str
    academic_year: str
    section: str
    email: str
    phone: str
    consent_given: bool = False
    alt_attendance_opt_in: bool = False
    samples_b64: list[str] = Field(default_factory=list)
    source: str = "webcam"


class StudentReenrollRequest(BaseModel):
    samples_b64: list[str] = Field(min_length=1)
    consent_given: bool = False
    source: str = "webcam"


class StudentSelfEnrollRequest(BaseModel):
    samples_b64: list[str] = Field(min_length=1)
    consent_given: bool = False
    source: str = "webcam"


class AdminCreateStudentRequest(BaseModel):
    roll_number: str
    full_name: str
    department: str
    course: str
    academic_year: str
    section: str
    email: str
    phone: str = ""
    alt_attendance_opt_in: bool = False
    portal_password: str = ""


class AdminEnrollmentStatusRequest(BaseModel):
    status: str
    note: str = ""


class AdminResetStudentPasswordRequest(BaseModel):
    new_password: str = Field(min_length=6)


class StudentUpdateRequest(BaseModel):
    full_name: str
    department: str
    course: str
    academic_year: str
    section: str
    email: str
    phone: str
    consent_given: bool = True
    alt_attendance_opt_in: bool = False


class RecognizeRequest(BaseModel):
    image_b64: str | None = None
    frames_b64: list[str] = Field(default_factory=list)
    source: str = "webcam"
    auto_mark: bool | None = None
    latitude: float | None = None
    longitude: float | None = None
    accuracy_m: float | None = None
    timestamp_ms: float | None = None
    challenge_token: str | None = None


class LocationVerifyRequest(BaseModel):
    latitude: float | None = None
    longitude: float | None = None
    accuracy_m: float | None = None
    timestamp_ms: float | None = None


class CampusLocationUpdateRequest(BaseModel):
    institution_name: str | None = None
    campus_latitude: float | None = None
    campus_longitude: float | None = None
    geofence_radius_m: float = 100.0
    max_gps_accuracy_m: float = 50.0
    location_timeout_sec: int = 15
    require_geofence: bool = True


class ManualAttendanceRequest(BaseModel):
    student_id: int
    status: str = "Present"
    method: str = "Alternative ID (Consent)"
    attendance_date: str | None = None
    note: str = ""


class MatrixCalcRequest(BaseModel):
    operation: str
    matrix_a: list[list[float]]
    matrix_b: list[list[float]] | None = None
    scalar: float = 2.0


class SettingsUpdateRequest(BaseModel):
    updates: dict[str, Any]


class ProfileUpdateRequest(BaseModel):
    full_name: str
    email: str = ""


class ChangePasswordRequest(BaseModel):
    current_password: str
    new_password: str = Field(min_length=6)


class CreateUserRequest(BaseModel):
    username: str = Field(min_length=3)
    full_name: str
    email: str = ""
    role: str = "Faculty Staff"
    password: str = Field(min_length=6)


class ConfirmPurgeRequest(BaseModel):
    confirm_text: str


class WifiConfigUpdateRequest(BaseModel):
    wifi_mode: str = "disabled"
    wifi_gateway_url: str = ""
    wifi_gateway_token: str = ""
    wifi_webhook_secret: str = ""
    wifi_allowed_ssids: list[str] = Field(default_factory=list)
    wifi_allowed_nas_ips: list[str] = Field(default_factory=list)
    wifi_timeout_sec: int = 6
    wifi_trust_proxy_ip: bool = False


class RadiusSessionEvent(BaseModel):
    session_id: str
    username: str
    framed_ip_address: str
    nas_ip_address: str = ""
    ssid: str = ""
    ap_name: str = ""
    acct_status: str = "Start"  # Start | Interim-Update | Stop


class AttendanceSessionCreateRequest(BaseModel):
    title: str
    department: str = "All Departments"
    session_date: str = ""
    start_time: str = ""
    end_time: str = ""


def _log_verification_attempt(
    conn,
    student_id: int | None,
    matched: bool,
    source: str,
    wifi_result: dict[str, Any] | None,
    failure_reason: str | None,
    confidence: float | None = None,
    l2_distance: float | None = None,
    threshold_used: float | None = None,
    query_norm: float | None = None,
    calc_time_ms: float | None = None,
    summary_json: str | None = None,
    geofence_status: str | None = None,
) -> None:
    conn.execute(
        """INSERT INTO recognition_logs
           (student_id, timestamp, matched, confidence, l2_distance, threshold_used,
            query_norm, calc_time_ms, source, is_demo, matrix_summary_json,
            wifi_status, wifi_detail, failure_reason, geofence_status)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?, ?, ?, ?, ?)""",
        (
            student_id,
            datetime.now().isoformat(),
            int(bool(matched)),
            confidence,
            l2_distance,
            threshold_used,
            query_norm,
            calc_time_ms,
            source,
            summary_json,
            wifi_result.get("status") if wifi_result else None,
            wifi_result.get("message") if wifi_result else None,
            failure_reason,
            geofence_status,
        ),
    )


def _get_active_attendance_session(conn, department: str | None = None) -> dict[str, Any] | None:
    today_str = date.today().isoformat()
    row = conn.execute(
        """SELECT * FROM attendance_sessions
           WHERE is_active = 1 AND session_date = ?
             AND (department = 'All Departments' OR department = ?)
           ORDER BY id DESC LIMIT 1""",
        (today_str, department or "All Departments"),
    ).fetchone()
    return dict(row) if row else None


def _get_departments(conn) -> list[str]:
    settings = get_settings(conn)
    depts = settings.get("departments")
    if isinstance(depts, list) and depts:
        return [str(d).strip() for d in depts if str(d).strip()]
    return list(DEPARTMENTS)


def _require_admin(user: dict[str, Any]) -> None:
    if str(user.get("role", "")).lower() != "administrator":
        raise HTTPException(status_code=403, detail="Administrator privileges required for this action.")


def _require_staff(user: dict[str, Any]) -> None:
    if str(user.get("role", "")).lower() not in ("administrator", "faculty staff", "staff"):
        raise HTTPException(status_code=403, detail="Staff or Administrator privileges required.")


def _require_student(user: dict[str, Any]) -> int:
    if str(user.get("role", "")).lower() != "student" or not user.get("student_id"):
        raise HTTPException(status_code=403, detail="Student account required.")
    return int(user["student_id"])


class StudentActivateRequest(BaseModel):
    roll_number: str
    email: str
    password: str = Field(min_length=6)
    remember_me: bool = False


# ---------------------------------------------------------------------------
# Internal biometric gallery loader (strictly real SFace templates only)
# ---------------------------------------------------------------------------
def _load_gallery(conn, exclude_student_id: int | None = None) -> tuple[list[dict[str, Any]], np.ndarray]:
    params: list[Any] = [RECOGNITION_MODEL_NAME]
    extra_clause = ""
    if exclude_student_id is not None:
        extra_clause = "AND s.id != ?"
        params.append(exclude_student_id)

    rows = conn.execute(
        f"""SELECT s.id, s.roll_number, s.full_name, s.department, s.course,
                   s.academic_year, s.section, s.thumbnail_b64,
                   s.consent_given, s.alt_attendance_opt_in, s.enrollment_status,
                   bt.embedding_json, bt.quality_score, bt.embedding_dim, bt.is_fused
            FROM students s
            JOIN biometric_templates bt ON bt.student_id = s.id
            WHERE bt.model_name = ? AND s.enrollment_status = 'Enrolled' {extra_clause}
            ORDER BY s.roll_number ASC, bt.is_fused DESC, bt.id DESC""",
        params,
    ).fetchall()

    students = []
    vectors = []
    for r in rows:
        try:
            emb = json.loads(r["embedding_json"])
        except (ValueError, TypeError):
            continue
        if len(emb) != EMBEDDING_DIM:
            continue
        vec = np.asarray(emb, dtype=np.float64)
        norm = float(np.linalg.norm(vec))
        if norm < 1e-8 or not np.isfinite(norm):
            continue
        vec /= norm
        vectors.append(vec)
        students.append(
            {
                "id": r["id"],
                "roll_number": r["roll_number"],
                "full_name": r["full_name"],
                "department": r["department"],
                "course": r["course"],
                "academic_year": r["academic_year"],
                "section": r["section"],
                "thumbnail_b64": r["thumbnail_b64"],
                "consent_given": bool(r["consent_given"]),
                "alt_attendance_opt_in": bool(r["alt_attendance_opt_in"]),
                "quality_score": r["quality_score"],
            }
        )

    matrix = np.vstack(vectors) if vectors else np.zeros((0, EMBEDDING_DIM), dtype=np.float64)
    return students, matrix


def _record_attendance_if_eligible(
    conn,
    student_id: int,
    status: str,
    method: str,
    confidence: float | None,
    l2_distance: float | None,
    note: str,
    marked_by: str,
    cooldown_minutes: int,
    att_date: str | None = None,
    session_id: int | None = None,
) -> dict[str, Any]:
    target_date = att_date or date.today().isoformat()
    now_dt = datetime.now()
    existing = conn.execute(
        """SELECT id, timestamp, status FROM attendance_records
           WHERE student_id = ? AND attendance_date = ?
           ORDER BY id DESC LIMIT 1""",
        (student_id, target_date),
    ).fetchone()

    if existing and cooldown_minutes > 0 and att_date is None:
        try:
            prev_dt = datetime.fromisoformat(existing["timestamp"])
            diff_min = (now_dt - prev_dt).total_seconds() / 60.0
            if diff_min < cooldown_minutes:
                return {
                    "recorded": False,
                    "already_marked": True,
                    "status": existing["status"],
                    "message": f"Already marked {existing['status']} at {prev_dt.strftime('%H:%M:%S')} (cooldown active).",
                }
        except ValueError:
            pass

    if existing and att_date is not None:
        conn.execute(
            """UPDATE attendance_records
               SET status = ?, method = ?, timestamp = ?, matrix_op_note = ?, marked_by = ?, is_demo = 0
               WHERE id = ?""",
            (status, method, now_dt.isoformat(), note, marked_by, existing["id"]),
        )
        return {"recorded": True, "updated": True, "status": status, "message": f"Attendance updated to {status}."}

    conn.execute(
        """INSERT INTO attendance_records
           (student_id, attendance_date, timestamp, status, method, confidence, l2_distance,
            matrix_op_note, marked_by, is_demo, session_id)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?)""",
        (student_id, target_date, now_dt.isoformat(), status, method, confidence, l2_distance, note, marked_by, session_id),
    )
    return {"recorded": True, "already_marked": False, "status": status, "message": f"Attendance marked as {status}."}


def _get_attendance_status(settings: dict[str, Any], now_dt: datetime | None = None) -> str:
    """Return 'Present' by default; mark 'Late' only if enforce_late_cutoff is enabled."""
    if not settings.get("enforce_late_cutoff", False):
        return "Present"
    now = now_dt or datetime.now()
    cutoff = str(settings.get("late_cutoff_time", "09:20")).strip()
    try:
        ch, cm = [int(x) for x in cutoff.split(":", 1)]
        if now.hour > ch or (now.hour == ch and now.minute > cm):
            return "Late"
    except (ValueError, TypeError):
        pass
    return "Present"


def _error_response(status_code: int, code: str, message: str, extra: dict[str, Any] | None = None) -> JSONResponse:
    payload = {"detail": message, "code": code, **(extra or {})}
    return JSONResponse(status_code=status_code, content=payload)


# ---------------------------------------------------------------------------
# Public endpoints & Auth
# ---------------------------------------------------------------------------
@app.get("/api/health")
def health_check() -> dict[str, Any]:
    ms = get_model_status()
    return {
        "status": "online" if ms["ready"] else "degraded",
        "app": APP_NAME,
        "tagline": APP_TAGLINE,
        "version": APP_VERSION,
        "environment": APP_ENV,
        "database_backend": get_database_backend(),
        "database_connected": check_db_connected(),
        "recognition_model": ms,
    }


@app.get("/api/biometrics/model-status")
def biometric_model_status(user: dict[str, Any] = Depends(get_current_user)) -> dict[str, Any]:
    ms = get_model_status()
    with db_session() as conn:
        active_students = conn.execute(
            "SELECT COUNT(DISTINCT student_id) AS c FROM biometric_templates WHERE model_name = ?",
            (RECOGNITION_MODEL_NAME,),
        ).fetchone()["c"]
        active_templates = conn.execute(
            "SELECT COUNT(*) AS c FROM biometric_templates WHERE model_name = ?",
            (RECOGNITION_MODEL_NAME,),
        ).fetchone()["c"]
        legacy_students = conn.execute(
            """SELECT COUNT(DISTINCT student_id) AS c FROM biometric_templates
               WHERE model_name != ?
                 AND student_id NOT IN (SELECT student_id FROM biometric_templates WHERE model_name = ?)""",
            (RECOGNITION_MODEL_NAME, RECOGNITION_MODEL_NAME),
        ).fetchone()["c"]
    return {
        **ms,
        "active_sface_students": active_students,
        "active_sface_templates": active_templates,
        "legacy_students_needing_reenroll": legacy_students,
    }


@app.post("/api/auth/login")
def login(payload: LoginRequest) -> dict[str, Any]:
    identifier = payload.username.strip()
    with db_session() as conn:
        user = conn.execute(
            "SELECT * FROM users WHERE LOWER(username) = LOWER(?)",
            (identifier,),
        ).fetchone()
        if not user or not verify_password(payload.password, user["password_hash"], user["password_salt"]):
            log_audit(conn, identifier or "unknown", "LOGIN_FAILED", "auth", "Invalid credentials")
            raise HTTPException(status_code=401, detail="Invalid username/roll number or password.")

        token = generate_session_token()
        t_hash = hash_token(token)
        exp = session_expiry(payload.remember_me)
        now = utc_now_iso()
        conn.execute(
            "INSERT INTO sessions (token_hash, user_id, remember_me, expires_at, created_at) VALUES (?, ?, ?, ?, ?)",
            (t_hash, user["id"], int(payload.remember_me), exp, now),
        )
        conn.execute("UPDATE users SET last_login = ? WHERE id = ?", (now, user["id"]))
        log_audit(conn, user["username"], "LOGIN_SUCCESS", "auth", f"role={user['role']}, remember_me={payload.remember_me}")

        return {
            "token": token,
            "expires_at": exp,
            "user": {
                "id": user["id"],
                "username": user["username"],
                "full_name": user["full_name"],
                "role": user["role"],
                "email": user["email"],
                "student_id": user["student_id"],
            },
        }


@app.post("/api/auth/student/activate")
def activate_student_account(payload: StudentActivateRequest) -> dict[str, Any]:
    roll = payload.roll_number.strip().upper()
    email = payload.email.strip().lower()
    if not roll or not email:
        raise HTTPException(status_code=400, detail="Roll number and registered email are required.")
    with db_session() as conn:
        st = conn.execute(
            "SELECT * FROM students WHERE UPPER(roll_number) = ? AND LOWER(email) = ?",
            (roll, email),
        ).fetchone()
        if not st:
            raise HTTPException(
                status_code=404,
                detail="No enrolled student matches that roll number and registered email.",
            )
        existing = conn.execute(
            "SELECT id FROM users WHERE student_id = ? OR LOWER(username) = LOWER(?)",
            (st["id"], roll),
        ).fetchone()
        if existing:
            raise HTTPException(
                status_code=409,
                detail="A login account already exists for this student. Please sign in instead.",
            )
        p_hash, p_salt = hash_password(payload.password)
        now = utc_now_iso()
        cur = conn.execute(
            """INSERT INTO users (username, full_name, role, email, student_id, password_hash, password_salt, created_at, last_login)
               VALUES (?, ?, 'Student', ?, ?, ?, ?, ?, ?)""",
            (roll.lower(), st["full_name"], st["email"], st["id"], p_hash, p_salt, now, now),
        )
        uid = int(cur.lastrowid)
        token = generate_session_token()
        exp = session_expiry(payload.remember_me)
        conn.execute(
            "INSERT INTO sessions (token_hash, user_id, remember_me, expires_at, created_at) VALUES (?, ?, ?, ?, ?)",
            (hash_token(token), uid, int(payload.remember_me), exp, now),
        )
        log_audit(conn, roll.lower(), "STUDENT_ACCOUNT_ACTIVATED", roll, "Student portal password set")
        return {
            "token": token,
            "expires_at": exp,
            "user": {
                "id": uid,
                "username": roll.lower(),
                "full_name": st["full_name"],
                "role": "Student",
                "email": st["email"],
                "student_id": st["id"],
            },
        }


@app.post("/api/auth/logout")
def logout(user: dict[str, Any] = Depends(get_current_user)) -> dict[str, str]:
    with db_session() as conn:
        conn.execute("DELETE FROM sessions WHERE token_hash = ?", (user["token_hash"],))
        log_audit(conn, user["username"], "LOGOUT", "auth", "Session terminated")
    return {"status": "logged_out"}


@app.get("/api/auth/me")
def get_me(user: dict[str, Any] = Depends(get_current_user)) -> dict[str, Any]:
    return {
        "user": {
            "id": user["id"],
            "username": user["username"],
            "full_name": user["full_name"],
            "role": user["role"],
            "email": user["email"],
            "student_id": user.get("student_id"),
            "last_login": user["last_login"],
        }
    }


@app.post("/api/auth/forgot-password")
def forgot_password(payload: ForgotPasswordRequest) -> dict[str, Any]:
    username = payload.username.strip()
    with db_session() as conn:
        user = conn.execute("SELECT id, username FROM users WHERE username = ?", (username,)).fetchone()
        if not user:
            return {"message": "If the account exists, a local recovery code has been issued.", "reset_code": None}
        code = generate_reset_code()
        exp = (datetime.now(timezone.utc) + timedelta(minutes=15)).isoformat()
        conn.execute(
            "UPDATE users SET reset_code_hash = ?, reset_expires_at = ? WHERE id = ?",
            (hash_token(code), exp, user["id"]),
        )
        log_audit(conn, username, "PASSWORD_RESET_REQUEST", "auth", "Recovery code generated")
        return {
            "message": "Local offline recovery code generated (valid 15 min). In production this is emailed.",
            "reset_code": code,
        }


@app.post("/api/auth/reset-password")
def reset_password(payload: ResetPasswordRequest) -> dict[str, Any]:
    username = payload.username.strip()
    with db_session() as conn:
        user = conn.execute("SELECT * FROM users WHERE username = ?", (username,)).fetchone()
        if not user or not user["reset_code_hash"] or not user["reset_expires_at"]:
            raise HTTPException(status_code=400, detail="No active reset code for this account.")
        if user["reset_expires_at"] < utc_now_iso():
            raise HTTPException(status_code=400, detail="Reset code has expired.")
        if hash_token(payload.reset_code.strip()) != user["reset_code_hash"]:
            raise HTTPException(status_code=400, detail="Invalid reset code.")
        p_hash, p_salt = hash_password(payload.new_password)
        conn.execute(
            """UPDATE users SET password_hash = ?, password_salt = ?,
               reset_code_hash = NULL, reset_expires_at = NULL WHERE id = ?""",
            (p_hash, p_salt, user["id"]),
        )
        conn.execute("DELETE FROM sessions WHERE user_id = ?", (user["id"],))
        log_audit(conn, username, "PASSWORD_RESET_SUCCESS", "auth", "Password updated")
        return {"message": "Password reset successfully. Please sign in with your new password."}


# ---------------------------------------------------------------------------
# Dashboard & Analytics (real database records only)
# ---------------------------------------------------------------------------
@app.get("/api/dashboard")
def get_dashboard(user: dict[str, Any] = Depends(get_current_user)) -> dict[str, Any]:
    _require_staff(user)
    today_str = date.today().isoformat()
    ms = get_model_status()
    with db_session() as conn:
        total_students = conn.execute("SELECT COUNT(*) AS c FROM students").fetchone()["c"]
        templates_count = conn.execute(
            "SELECT COUNT(*) AS c FROM biometric_templates WHERE model_name = ?",
            (RECOGNITION_MODEL_NAME,),
        ).fetchone()["c"]
        enrolled_face_students = conn.execute(
            "SELECT COUNT(DISTINCT student_id) AS c FROM biometric_templates WHERE model_name = ?",
            (RECOGNITION_MODEL_NAME,),
        ).fetchone()["c"]

        present_today = conn.execute(
            "SELECT COUNT(DISTINCT student_id) AS c FROM attendance_records WHERE attendance_date = ? AND status IN ('Present','Late')",
            (today_str,),
        ).fetchone()["c"]
        late_today = conn.execute(
            "SELECT COUNT(DISTINCT student_id) AS c FROM attendance_records WHERE attendance_date = ? AND status = 'Late'",
            (today_str,),
        ).fetchone()["c"]
        absent_today = max(0, total_students - present_today)
        attendance_rate = round((present_today / total_students * 100.0), 1) if total_students else 0.0

        verifications_ok = conn.execute("SELECT COUNT(*) AS c FROM recognition_logs WHERE matched = 1").fetchone()["c"]
        verifications_total = conn.execute("SELECT COUNT(*) AS c FROM recognition_logs").fetchone()["c"]

        date_rows = conn.execute(
            """SELECT attendance_date, COUNT(DISTINCT student_id) AS present_cnt
               FROM attendance_records
               WHERE status IN ('Present','Late')
               GROUP BY attendance_date
               ORDER BY attendance_date DESC
               LIMIT 14"""
        ).fetchall()
        daily_series = [
            {
                "date": r["attendance_date"],
                "label": r["attendance_date"][5:],
                "present": r["present_cnt"],
                "absent": max(0, total_students - r["present_cnt"]),
                "rate": round(r["present_cnt"] / total_students * 100.0, 1) if total_students else 0.0,
            }
            for r in reversed(date_rows)
        ]

        dept_rows = conn.execute(
            """SELECT s.department,
                      COUNT(DISTINCT s.id) AS total,
                      COUNT(DISTINCT a.student_id) AS present
               FROM students s
               LEFT JOIN attendance_records a
                 ON a.student_id = s.id
                 AND a.attendance_date = ?
                 AND a.status IN ('Present','Late')
               GROUP BY s.department
               ORDER BY total DESC""",
            (today_str,),
        ).fetchall()
        dept_chart = [
            {
                "department": r["department"],
                "short": DEPT_SHORT.get(r["department"], r["department"][:6]),
                "total": r["total"],
                "present": r["present"],
                "rate": round(r["present"] / r["total"] * 100.0, 1) if r["total"] else 0.0,
            }
            for r in dept_rows
        ]

        weekly = daily_series[-7:]

        recent_rows = conn.execute(
            """SELECT r.id, r.timestamp, r.matched, r.confidence, r.l2_distance,
                      r.calc_time_ms, r.source,
                      s.full_name, s.roll_number, s.department, s.thumbnail_b64
               FROM recognition_logs r
               LEFT JOIN students s ON s.id = r.student_id
               ORDER BY r.id DESC
               LIMIT 8"""
        ).fetchall()
        recent_recs = [dict(r) for r in recent_rows]

        yday_rate = daily_series[-2]["rate"] if len(daily_series) >= 2 else attendance_rate
        rate_delta = round(attendance_rate - yday_rate, 1)

        # Enrollment status summary for admin monitoring
        enr_rows = conn.execute(
            "SELECT enrollment_status, COUNT(*) AS c FROM students GROUP BY enrollment_status"
        ).fetchall()
        enrollment_counts = {"Enrolled": 0, "Enrollment Pending": 0, "Not Enrolled": 0, "Re-enrollment Required": 0}
        for er in enr_rows:
            enrollment_counts[er["enrollment_status"]] = er["c"]

        return {
            "summary": {
                "total_students": total_students,
                "enrolled_face_students": enrolled_face_students,
                "present_today": present_today,
                "late_today": late_today,
                "absent_today": absent_today,
                "attendance_rate": attendance_rate,
                "rate_delta": rate_delta,
                "verifications_ok": verifications_ok,
                "verifications_total": verifications_total,
                "verification_accuracy": round(verifications_ok / verifications_total * 100.0, 1) if verifications_total else 0.0,
            },
            "enrollment_counts": enrollment_counts,
            "charts": {
                "daily": daily_series,
                "doughnut": {
                    "present": max(0, present_today - late_today),
                    "late": late_today,
                    "absent": absent_today,
                },
                "departments": dept_chart,
                "weekly": weekly,
            },
            "recent_recognitions": recent_recs,
            "system_health": {
                "camera": "Browser MediaDevices API",
                "engine": f"OpenCV YuNet + SFace ({'Ready' if ms['ready'] else 'ERROR'})",
                "engine_ready": ms["ready"],
                "engine_error": ms["error"],
                "database": "SQLite WAL Connected",
                "biometric_storage": f"{templates_count} SFace Templates ({enrolled_face_students} students)",
                "db_size_kb": round(DB_PATH.stat().st_size / 1024.0, 1) if DB_PATH.exists() else 0.0,
            },
        }


@app.get("/api/analytics")
def get_analytics(user: dict[str, Any] = Depends(get_current_user)) -> dict[str, Any]:
    _require_staff(user)
    with db_session() as conn:
        students = conn.execute("SELECT id, roll_number, full_name, department FROM students ORDER BY roll_number").fetchall()
        dates = [
            r["attendance_date"]
            for r in conn.execute("SELECT DISTINCT attendance_date FROM attendance_records ORDER BY attendance_date ASC").fetchall()
        ]
        total_days = max(1, len(dates))

        per_student = conn.execute(
            """SELECT s.id, s.roll_number, s.full_name, s.department,
                      SUM(CASE WHEN a.status = 'Present' THEN 1 ELSE 0 END) AS present_days,
                      SUM(CASE WHEN a.status = 'Late' THEN 1 ELSE 0 END) AS late_days,
                      AVG(a.confidence) AS avg_conf
               FROM students s
               LEFT JOIN attendance_records a ON a.student_id = s.id
               GROUP BY s.id
               ORDER BY s.roll_number"""
        ).fetchall()

        consistency = []
        dept_agg: dict[str, dict[str, Any]] = defaultdict(lambda: {"present": 0, "possible": 0, "students": 0})
        for r in per_student:
            attended = int(r["present_days"] or 0) + int(r["late_days"] or 0)
            pct = round(attended / total_days * 100.0, 1) if dates else 0.0
            consistency.append(
                {
                    "id": r["id"],
                    "roll_number": r["roll_number"],
                    "full_name": r["full_name"],
                    "department": r["department"],
                    "short_dept": DEPT_SHORT.get(r["department"], r["department"][:6]),
                    "present_days": int(r["present_days"] or 0),
                    "late_days": int(r["late_days"] or 0),
                    "absent_days": max(0, len(dates) - attended),
                    "rate": pct,
                    "avg_confidence": round(float(r["avg_conf"]), 1) if r["avg_conf"] else None,
                }
            )
            dept_agg[r["department"]]["present"] += attended
            dept_agg[r["department"]]["possible"] += len(dates) if dates else 1
            dept_agg[r["department"]]["students"] += 1

        dept_summary = [
            {
                "department": d,
                "short": DEPT_SHORT.get(d, d[:6]),
                "students": v["students"],
                "avg_rate": round(v["present"] / v["possible"] * 100.0, 1) if (v["possible"] and dates) else 0.0,
            }
            for d, v in sorted(dept_agg.items(), key=lambda item: -item[1]["students"])
        ]

        daily = conn.execute(
            """SELECT attendance_date,
                      COUNT(DISTINCT CASE WHEN status IN ('Present','Late') THEN student_id END) AS present,
                      COUNT(DISTINCT CASE WHEN status = 'Late' THEN student_id END) AS late,
                      AVG(confidence) AS avg_conf
               FROM attendance_records
               GROUP BY attendance_date
               ORDER BY attendance_date ASC"""
        ).fetchall()

        method_rows = conn.execute(
            "SELECT method, COUNT(*) AS cnt FROM attendance_records GROUP BY method"
        ).fetchall()

        return {
            "total_students": len(students),
            "total_days": len(dates),
            "date_range": [dates[0], dates[-1]] if dates else [],
            "department_summary": dept_summary,
            "student_consistency": sorted(consistency, key=lambda x: -x["rate"]),
            "daily_trend": [
                {
                    "date": r["attendance_date"],
                    "label": r["attendance_date"][5:],
                    "present": r["present"],
                    "late": r["late"],
                    "rate": round(r["present"] / max(1, len(students)) * 100.0, 1),
                    "avg_conf": round(float(r["avg_conf"]), 1) if r["avg_conf"] else 0.0,
                }
                for r in daily
            ],
            "methods": [dict(r) for r in method_rows],
            "at_risk_students": [s for s in consistency if dates and s["rate"] < 75.0],
        }


# ---------------------------------------------------------------------------
# Real-time Face Detection, Preview & Enrollment
# ---------------------------------------------------------------------------
@app.post("/api/biometrics/detect")
def biometric_detect(payload: BiometricDetectRequest, user: dict[str, Any] = Depends(get_current_user)):
    try:
        return detect_faces_b64(payload.image_b64)
    except BiometricModelUnavailableError as exc:
        return _error_response(503, "model_unavailable", str(exc))
    except FaceProcessingError as exc:
        return _error_response(422, exc.code, exc.message, exc.details)
    except Exception as exc:
        return _error_response(500, "detection_error", f"Face detection failed: {exc}")


@app.post("/api/biometrics/preview")
def biometric_preview(payload: BiometricPreviewRequest, user: dict[str, Any] = Depends(get_current_user)):
    try:
        result = process_face_image(payload.image_b64, require_single_face=True, enforce_quality=True)
        return {
            "model_name": result["model_name"],
            "pixel_shape": result["pixel_shape"],
            "pixel_matrix_stats": result["pixel_matrix_stats"],
            "preview_16x16": result["preview_16x16"],
            "matrix_8x8": result["matrix_8x8"],
            "embedding_dim": result["embedding_dim"],
            "embedding_norm": result["embedding_norm"],
            "embedding_sample": [round(float(x), 4) for x in result["embedding"][:16]],
            "face": result["face"],
            "quality": result["quality"],
            "passive_spoof": result["passive_spoof"],
            "thumbnail_b64": result["thumbnail_b64"],
            "processing_ms": result["processing_ms"],
        }
    except BiometricModelUnavailableError as exc:
        return _error_response(503, "model_unavailable", str(exc))
    except FaceProcessingError as exc:
        return _error_response(422, exc.code, exc.message, exc.details)
    except Exception as exc:
        return _error_response(400, "processing_error", f"Failed to process image: {exc}")


def _validate_enrollment_samples(samples_b64: list[str]) -> list[dict[str, Any]]:
    processed = []
    for idx, img_b64 in enumerate(samples_b64, start=1):
        try:
            proc = process_face_image(img_b64, require_single_face=True, enforce_quality=True)
            processed.append(proc)
        except FaceProcessingError as exc:
            raise FaceProcessingError(
                exc.code,
                f"Sample #{idx}: {exc.message}",
                {"sample": idx, **exc.details},
            ) from exc

    # Verify all enrollment samples belong to the same person
    if len(processed) > 1:
        ref = np.asarray(processed[0]["embedding"], dtype=np.float64)
        for idx, p in enumerate(processed[1:], start=2):
            cur = np.asarray(p["embedding"], dtype=np.float64)
            sim = float(np.dot(ref, cur))
            if sim < 0.36:
                raise FaceProcessingError(
                    "inconsistent_samples",
                    f"Sample #{idx} does not appear to match Sample #1 (cosine={sim:.3f}). Capture the same student in all samples.",
                    {"sample": idx, "similarity": round(sim, 4)},
                )
    return processed


@app.post("/api/students/enroll")
def enroll_student(payload: StudentEnrollRequest, user: dict[str, Any] = Depends(get_current_user)):
    _require_staff(user)
    roll = payload.roll_number.strip().upper()
    name = payload.full_name.strip()
    if not roll or not name:
        raise HTTPException(status_code=400, detail="Student name and roll number are required.")
    if not payload.consent_given and not payload.alt_attendance_opt_in:
        raise HTTPException(
            status_code=400,
            detail="Informed biometric consent is required, or opt in to alternative ID attendance.",
        )

    with db_session() as conn:
        dup = conn.execute("SELECT id FROM students WHERE roll_number = ?", (roll,)).fetchone()
        if dup:
            raise HTTPException(status_code=409, detail=f"A student with roll number {roll} is already enrolled.")

        if payload.alt_attendance_opt_in and not payload.samples_b64:
            now = utc_now_iso()
            cur = conn.execute(
                """INSERT INTO students
                   (roll_number, full_name, department, course, academic_year, section, email, phone,
                    consent_given, consent_timestamp, alt_attendance_opt_in, is_demo, thumbnail_b64,
                    created_at, updated_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1, 0, NULL, ?, ?)""",
                (
                    roll, name, payload.department, payload.course, payload.academic_year,
                    payload.section, payload.email, payload.phone,
                    int(payload.consent_given), now if payload.consent_given else None, now, now,
                ),
            )
            sid = int(cur.lastrowid)
            log_audit(conn, user["username"], "ENROLL_ALT_ONLY", roll, "Enrolled with alternative attendance option")
            return {
                "student_id": sid,
                "roll_number": roll,
                "full_name": name,
                "mode": "alternative_only",
                "enrolled_at": now,
            }

        if not payload.samples_b64:
            raise HTTPException(status_code=400, detail="At least one real biometric face sample is required.")

        try:
            processed_samples = _validate_enrollment_samples(payload.samples_b64)
        except BiometricModelUnavailableError as exc:
            return _error_response(503, "model_unavailable", str(exc))
        except FaceProcessingError as exc:
            return _error_response(422, exc.code, exc.message, exc.details)

        settings = get_settings(conn)
        threshold = float(settings.get("similarity_threshold", DEFAULT_SIMILARITY_THRESHOLD))
        l2_threshold = float(settings.get("l2_threshold", DEFAULT_L2_THRESHOLD))
        auto_mark = bool(settings.get("auto_mark_attendance", True))
        allow_upload_att = bool(settings.get("allow_upload_attendance", False))

        fused = fuse_embeddings([p["embedding"] for p in processed_samples])

        # Prevent duplicate face enrollment under a different student ID
        existing_students, existing_matrix = _load_gallery(conn)
        if existing_students:
            dup_check = match_embedding(
                fused,
                existing_students,
                existing_matrix,
                threshold=max(threshold + 0.08, 0.50),
                l2_threshold=min(l2_threshold, 1.00),
            )
            if dup_check["matched"] and dup_check.get("student"):
                other = dup_check["student"]
                raise HTTPException(
                    status_code=409,
                    detail=(
                        f"Duplicate face detected! This face already matches enrolled student "
                        f"{other['full_name']} ({other['roll_number']}) with cosine similarity "
                        f"{dup_check['similarity']:.4f}."
                    ),
                )

        avg_quality = round(float(np.mean([p["quality"]["quality_score"] for p in processed_samples])), 1)
        thumb = processed_samples[0]["thumbnail_b64"]
        preview_16 = processed_samples[0]["preview_16x16"]
        now = utc_now_iso()

        cur = conn.execute(
            """INSERT INTO students
               (roll_number, full_name, department, course, academic_year, section, email, phone,
                consent_given, consent_timestamp, alt_attendance_opt_in, is_demo, thumbnail_b64,
                created_at, updated_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?, ?, ?)""",
            (
                roll, name, payload.department, payload.course, payload.academic_year,
                payload.section, payload.email, payload.phone,
                int(payload.consent_given), now if payload.consent_given else None,
                int(payload.alt_attendance_opt_in), thumb, now, now,
            ),
        )
        sid = int(cur.lastrowid)

        # Store individual SFace sample embeddings + fused centroid template
        for idx, p in enumerate(processed_samples, start=1):
            conn.execute(
                """INSERT INTO biometric_templates
                   (student_id, embedding_json, pixel_preview_json, quality_score, sample_index,
                    embedding_dim, model_name, is_fused, created_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, 0, ?)""",
                (
                    sid,
                    json.dumps([round(float(x), 6) for x in p["embedding"]]),
                    json.dumps(p["preview_16x16"]),
                    p["quality"]["quality_score"],
                    idx,
                    EMBEDDING_DIM,
                    RECOGNITION_MODEL_NAME,
                    now,
                ),
            )

        conn.execute(
            """INSERT INTO biometric_templates
               (student_id, embedding_json, pixel_preview_json, quality_score, sample_index,
                embedding_dim, model_name, is_fused, created_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, 1, ?)""",
            (
                sid,
                json.dumps([round(float(x), 6) for x in fused]),
                json.dumps(preview_16),
                avg_quality,
                len(processed_samples),
                EMBEDDING_DIM,
                RECOGNITION_MODEL_NAME,
                now,
            ),
        )

        # Verify against updated SFace gallery using real extracted embedding
        students_g, gallery_matrix = _load_gallery(conn)
        probe_vec = np.asarray(processed_samples[0]["embedding"], dtype=np.float64)
        verification = match_embedding(
            probe_vec,
            students_g,
            gallery_matrix,
            threshold=threshold,
            l2_threshold=l2_threshold,
        )
        verification["timestamp"] = datetime.now().isoformat()

        is_live_source = payload.source == "webcam"
        attendance_outcome = None
        if verification["matched"] and verification.get("student") and verification["student"]["id"] == sid:
            if auto_mark and (is_live_source or allow_upload_att):
                att_status = _get_attendance_status(settings)
                attendance_outcome = _record_attendance_if_eligible(
                    conn,
                    student_id=sid,
                    status=att_status,
                    method="SFace Live Enrollment" if is_live_source else "SFace Photo Enrollment",
                    confidence=verification["confidence_pct"],
                    l2_distance=verification["l2_distance"],
                    note=verification["equation"],
                    marked_by=user["username"],
                    cooldown_minutes=0,
                )
            elif not is_live_source:
                attendance_outcome = {
                    "recorded": False,
                    "already_marked": False,
                    "message": "Template stored from uploaded photo. Use live webcam verification to mark attendance.",
                }

        n_total = conn.execute("SELECT COUNT(*) AS c FROM students").fetchone()["c"]
        log_audit(
            conn,
            user["username"],
            "ENROLL_STUDENT",
            roll,
            f"Model={RECOGNITION_MODEL_NAME}, Samples={len(processed_samples)}, Source={payload.source}, Q={avg_quality}",
        )

        return {
            "student_id": sid,
            "roll_number": roll,
            "full_name": name,
            "department": payload.department,
            "course": payload.course,
            "academic_year": payload.academic_year,
            "section": payload.section,
            "email": payload.email,
            "phone": payload.phone,
            "thumbnail_b64": thumb,
            "quality_score": avg_quality,
            "samples_used": len(processed_samples),
            "embedding_dim": EMBEDDING_DIM,
            "model_name": RECOGNITION_MODEL_NAME,
            "embedding_norm": round(float(np.linalg.norm(fused)), 6),
            "embedding_sample": [round(float(x), 4) for x in fused[:16]],
            "pixel_shape": processed_samples[0]["pixel_shape"],
            "pixel_matrix_stats": processed_samples[0]["pixel_matrix_stats"],
            "preview_16x16": preview_16,
            "matrix_8x8": processed_samples[0]["matrix_8x8"],
            "enrolled_total": n_total,
            "enrolled_at": now,
            "verification": verification,
            "attendance": attendance_outcome,
        }


@app.post("/api/students/{student_id}/reenroll")
def reenroll_student_face(
    student_id: int,
    payload: StudentReenrollRequest,
    user: dict[str, Any] = Depends(get_current_user),
):
    # Allow staff/admin for any student, or a student strictly for their own linked record
    if str(user.get("role", "")).lower() == "student":
        if int(user.get("student_id") or 0) != student_id:
            raise HTTPException(status_code=403, detail="You can only update your own face profile.")
    else:
        _require_staff(user)
    with db_session() as conn:
        st = conn.execute("SELECT * FROM students WHERE id = ?", (student_id,)).fetchone()
        if not st:
            raise HTTPException(status_code=404, detail="Student not found.")

        try:
            processed_samples = _validate_enrollment_samples(payload.samples_b64)
        except BiometricModelUnavailableError as exc:
            return _error_response(503, "model_unavailable", str(exc))
        except FaceProcessingError as exc:
            return _error_response(422, exc.code, exc.message, exc.details)

        settings = get_settings(conn)
        threshold = float(settings.get("similarity_threshold", DEFAULT_SIMILARITY_THRESHOLD))
        l2_threshold = float(settings.get("l2_threshold", DEFAULT_L2_THRESHOLD))
        fused = fuse_embeddings([p["embedding"] for p in processed_samples])

        # Check duplicate face against OTHER students only (stricter margin avoids false blocks)
        other_students, other_matrix = _load_gallery(conn, exclude_student_id=student_id)
        if other_students:
            dup_check = match_embedding(
                fused,
                other_students,
                other_matrix,
                threshold=max(threshold + 0.18, 0.65),
                l2_threshold=min(l2_threshold, 0.84),
            )
            if dup_check["matched"] and dup_check.get("student"):
                other = dup_check["student"]
                raise HTTPException(
                    status_code=409,
                    detail=f"This face matches another enrolled student: {other['full_name']} ({other['roll_number']}) [cosine={dup_check['similarity']:.2f}, L2={dup_check['l2_distance']:.2f}].",
                )

        now = utc_now_iso()
        avg_quality = round(float(np.mean([p["quality"]["quality_score"] for p in processed_samples])), 1)
        thumb = processed_samples[0]["thumbnail_b64"]
        preview_16 = processed_samples[0]["preview_16x16"]

        conn.execute("DELETE FROM biometric_templates WHERE student_id = ?", (student_id,))
        for idx, p in enumerate(processed_samples, start=1):
            conn.execute(
                """INSERT INTO biometric_templates
                   (student_id, embedding_json, pixel_preview_json, quality_score, sample_index,
                    embedding_dim, model_name, is_fused, created_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, 0, ?)""",
                (
                    student_id,
                    json.dumps([round(float(x), 6) for x in p["embedding"]]),
                    json.dumps(p["preview_16x16"]),
                    p["quality"]["quality_score"],
                    idx,
                    EMBEDDING_DIM,
                    RECOGNITION_MODEL_NAME,
                    now,
                ),
            )
        conn.execute(
            """INSERT INTO biometric_templates
               (student_id, embedding_json, pixel_preview_json, quality_score, sample_index,
                embedding_dim, model_name, is_fused, created_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, 1, ?)""",
            (
                student_id,
                json.dumps([round(float(x), 6) for x in fused]),
                json.dumps(preview_16),
                avg_quality,
                len(processed_samples),
                EMBEDDING_DIM,
                RECOGNITION_MODEL_NAME,
                now,
            ),
        )
        conn.execute(
            "UPDATE students SET thumbnail_b64 = ?, consent_given = 1, consent_timestamp = ?, updated_at = ? WHERE id = ?",
            (thumb, now, now, student_id),
        )
        log_audit(conn, user["username"], "REENROLL_FACE", st["roll_number"], f"Samples={len(processed_samples)}, Q={avg_quality}")
        return {
            "student_id": student_id,
            "roll_number": st["roll_number"],
            "full_name": st["full_name"],
            "samples_used": len(processed_samples),
            "quality_score": avg_quality,
            "model_name": RECOGNITION_MODEL_NAME,
            "thumbnail_b64": thumb,
        }


# ---------------------------------------------------------------------------
# Real Biometric Recognition & Live Attendance (NO DEMO OR SIMULATION)
# ---------------------------------------------------------------------------
@app.post("/api/recognize")
def recognize_face(request: Request, payload: RecognizeRequest, user: dict[str, Any] = Depends(get_current_user)):
    _require_staff(user)
    source = payload.source if payload.source in ("webcam", "image-upload") else "webcam"
    raw_frames = list(payload.frames_b64) if payload.frames_b64 else ([payload.image_b64] if payload.image_b64 else [])
    if not raw_frames:
        return _error_response(400, "missing_image", "No image frame provided. Capture a webcam frame or upload a photo.")

    ms = get_model_status()
    if not ms["ready"]:
        return _error_response(503, "model_unavailable", ms["error"] or "Face recognition model is unavailable.")

    with db_session() as conn:
        settings = get_settings(conn)
        threshold = float(settings.get("similarity_threshold", DEFAULT_SIMILARITY_THRESHOLD))
        l2_threshold = float(settings.get("l2_threshold", DEFAULT_L2_THRESHOLD))
        cooldown = int(settings.get("duplicate_cooldown_minutes", 15))
        auto_mark = bool(settings.get("auto_mark_attendance", True)) if payload.auto_mark is None else payload.auto_mark
        liveness_enabled = bool(settings.get("liveness_check_enabled", True))
        allow_upload_attendance = bool(settings.get("allow_upload_attendance", False))

        # 1. Process every frame through YuNet detection + alignment + quality + SFace extraction
        processed_frames: list[dict[str, Any]] = []
        try:
            for idx, frame_b64 in enumerate(raw_frames[:4]):
                proc = process_face_image(
                    frame_b64,
                    require_single_face=True,
                    enforce_quality=True,
                )
                processed_frames.append(proc)
        except BiometricModelUnavailableError as exc:
            return _error_response(503, "model_unavailable", str(exc))
        except FaceProcessingError as exc:
            return _error_response(422, exc.code, exc.message, exc.details)
        except Exception as exc:
            return _error_response(500, "recognition_error", f"Recognition processing error: {exc}")

        primary = processed_frames[0]

        # 2. Presentation-attack / liveness check
        if source == "image-upload":
            liveness = {
                "checked": False,
                "passed": False,
                "reason": "Uploaded photograph is not proof of a live person. Live webcam verification is required for automatic attendance.",
                "passive_signals": primary["passive_spoof"],
            }
        elif liveness_enabled:
            if len(processed_frames) >= 2:
                liveness = verify_multi_frame_liveness(processed_frames)
            else:
                liveness = {
                    "checked": False,
                    "passed": False,
                    "reason": "Multi-frame live webcam burst required for liveness verification.",
                    "passive_signals": primary["passive_spoof"],
                }
        else:
            liveness = {
                "checked": False,
                "passed": True,
                "reason": "Liveness verification disabled in settings.",
            }

        # 3. Load real SFace templates from SQLite
        students, gallery_matrix = _load_gallery(conn)
        if not students:
            return _error_response(
                404,
                "no_templates",
                "No real SFace biometric templates are enrolled in the database yet. Enroll a student first.",
            )

        # Average embeddings across the live burst for cleaner query stability
        query_vec = fuse_embeddings([f["embedding"] for f in processed_frames]) if len(processed_frames) > 1 else np.asarray(primary["embedding"], dtype=np.float64)

        # 4. Compare query embedding against enrolled SFace templates
        result = match_embedding(
            query_vec,
            students,
            gallery_matrix,
            threshold=threshold,
            l2_threshold=l2_threshold,
        )
        result["source"] = source
        result["face"] = primary["face"]
        result["image_width"] = primary["image_width"]
        result["image_height"] = primary["image_height"]
        result["quality"] = primary["quality"]
        result["liveness"] = liveness
        result["preview_16x16"] = primary["preview_16x16"]
        result["processing_ms"] = round(sum(f["processing_ms"] for f in processed_frames), 2)
        result["frames_analyzed"] = len(processed_frames)
        result["timestamp"] = datetime.now().isoformat()

        matched_student = result.get("student")
        attendance_outcome = None
        wifi_result = None

        # 5. Record attendance strictly when BOTH live face AND College Wi-Fi verify
        if result["matched"] and matched_student:
            if source == "image-upload" and not allow_upload_attendance:
                attendance_outcome = {
                    "recorded": False,
                    "already_marked": False,
                    "message": "Identity matched from uploaded photo. Attendance NOT marked automatically — use live webcam verification.",
                }
            elif liveness_enabled and source == "webcam" and not liveness["passed"]:
                result["matched"] = False
                result["status"] = "liveness_failed"
                result["reason"] = f"Liveness check failed: {liveness['reason']}"
                result["student"] = None
                attendance_outcome = {
                    "recorded": False,
                    "already_marked": False,
                    "message": f"Attendance blocked — liveness check failed ({liveness['reason']}).",
                }
            elif auto_mark:
                wifi_cfg = get_wifi_env_config()
                client_ip = get_client_ip(
                    request.client.host if request.client else None,
                    request.headers.get("x-forwarded-for"),
                    bool(wifi_cfg.get("wifi_trust_proxy_ip", False)),
                )
                wifi_result = verify_college_wifi(
                    conn,
                    wifi_cfg,
                    username=matched_student["roll_number"].lower(),
                    roll_number=matched_student["roll_number"],
                    client_ip=client_ip,
                )
                result["wifi"] = wifi_result
                if not wifi_result["verified"]:
                    result["matched"] = False
                    result["status"] = "wifi_unavailable" if wifi_result["status"] == "unavailable" else "wifi_unauthorized"
                    result["reason"] = wifi_result["message"]
                    attendance_outcome = {
                        "recorded": False,
                        "already_marked": False,
                        "message": f"Attendance blocked — {wifi_result['message']}",
                    }
                else:
                    active_sess = _get_active_attendance_session(conn, matched_student.get("department"))
                    att_status = _get_attendance_status(settings)
                    attendance_outcome = _record_attendance_if_eligible(
                        conn,
                        student_id=matched_student["id"],
                        status=att_status,
                        method="College Wi-Fi + SFace",
                        confidence=result["confidence_pct"],
                        l2_distance=result["l2_distance"],
                        note=f"Wi-Fi: {wifi_result.get('ssid') or wifi_result['mode']} | {result['equation']}",
                        marked_by=user["username"],
                        cooldown_minutes=cooldown,
                        session_id=active_sess["id"] if active_sess else None,
                    )

        summary_json = json.dumps(
            {
                "model_name": RECOGNITION_MODEL_NAME,
                "matrix_shape": result["matrix_shape"],
                "equation": result.get("equation"),
                "angle_deg": result.get("angle_deg"),
                "liveness_passed": liveness.get("passed"),
                "wifi_status": wifi_result.get("status") if wifi_result else None,
                "top3": result.get("candidates", [])[:3],
            }
        )
        logged_student_id = result["student"]["id"] if result.get("student") else None
        fail_reason = None if result["matched"] else (result.get("reason") or result.get("status"))
        _log_verification_attempt(
            conn,
            student_id=logged_student_id,
            matched=bool(result["matched"]),
            source=source,
            wifi_result=wifi_result,
            failure_reason=fail_reason,
            confidence=result.get("confidence_pct"),
            l2_distance=result.get("l2_distance"),
            threshold_used=threshold,
            query_norm=result.get("query_norm"),
            calc_time_ms=result.get("processing_ms"),
            summary_json=summary_json,
        )

        result["attendance"] = attendance_outcome
        return result


@app.get("/api/attendance/live")
def get_live_attendance(user: dict[str, Any] = Depends(get_current_user)) -> dict[str, Any]:
    _require_staff(user)
    today_str = date.today().isoformat()
    with db_session() as conn:
        rows = conn.execute(
            """SELECT s.id, s.roll_number, s.full_name, s.department, s.course,
                      s.academic_year, s.section, s.thumbnail_b64,
                      s.alt_attendance_opt_in,
                      a.status AS today_status, a.timestamp AS marked_at,
                      a.method, a.confidence, a.l2_distance, a.matrix_op_note
               FROM students s
               LEFT JOIN (
                   SELECT ar.* FROM attendance_records ar
                   INNER JOIN (
                       SELECT student_id, MAX(id) AS max_id
                       FROM attendance_records
                       WHERE attendance_date = ?
                       GROUP BY student_id
                   ) latest ON latest.max_id = ar.id
               ) a ON a.student_id = s.id
               ORDER BY s.roll_number ASC""",
            (today_str,),
        ).fetchall()

        records = [dict(r) for r in rows]
        for r in records:
            if not r["today_status"]:
                r["today_status"] = "Absent"

        present = sum(1 for r in records if r["today_status"] == "Present")
        late = sum(1 for r in records if r["today_status"] == "Late")
        absent = sum(1 for r in records if r["today_status"] == "Absent")

        return {
            "date": today_str,
            "summary": {
                "total": len(records),
                "present": present,
                "late": late,
                "absent": absent,
                "rate": round((present + late) / max(1, len(records)) * 100.0, 1) if records else 0.0,
            },
            "records": records,
        }


@app.post("/api/attendance/manual")
def mark_manual_attendance(payload: ManualAttendanceRequest, user: dict[str, Any] = Depends(get_current_user)) -> dict[str, Any]:
    _require_staff(user)
    with db_session() as conn:
        student = conn.execute("SELECT id, roll_number, full_name FROM students WHERE id = ?", (payload.student_id,)).fetchone()
        if not student:
            raise HTTPException(status_code=404, detail="Student not found.")
        outcome = _record_attendance_if_eligible(
            conn,
            student_id=student["id"],
            status=payload.status,
            method=payload.method,
            confidence=None,
            l2_distance=None,
            note=payload.note or f"Manual override by {user['username']}",
            marked_by=user["username"],
            cooldown_minutes=0,
            att_date=payload.attendance_date or date.today().isoformat(),
        )
        log_audit(conn, user["username"], "MANUAL_ATTENDANCE", student["roll_number"], f"{payload.status} ({payload.method})")
        return {"student": dict(student), **outcome}


# ---------------------------------------------------------------------------
# Student Management
# ---------------------------------------------------------------------------
@app.post("/api/admin/students")
def admin_create_student(payload: AdminCreateStudentRequest, user: dict[str, Any] = Depends(get_current_user)):
    """Admin creates a student account without capturing biometric face samples."""
    _require_staff(user)
    roll = payload.roll_number.strip().upper()
    name = payload.full_name.strip()
    email = payload.email.strip()
    if not roll or not name or not email:
        raise HTTPException(status_code=400, detail="Full name, roll number, and email are required.")
    if payload.portal_password and len(payload.portal_password) < 6:
        raise HTTPException(status_code=400, detail="Portal login password must be at least 6 characters.")

    with db_session() as conn:
        dup = conn.execute("SELECT id FROM students WHERE roll_number = ?", (roll,)).fetchone()
        if dup:
            raise HTTPException(status_code=409, detail=f"A student with roll number {roll} already exists.")
        if payload.portal_password:
            dup_u = conn.execute("SELECT id FROM users WHERE LOWER(username) = LOWER(?)", (roll,)).fetchone()
            if dup_u:
                raise HTTPException(status_code=409, detail=f"A login account for {roll} already exists.")

        now = utc_now_iso()
        cur = conn.execute(
            """INSERT INTO students
               (roll_number, full_name, department, course, academic_year, section, email, phone,
                consent_given, consent_timestamp, alt_attendance_opt_in,
                enrollment_status, account_status, enrollment_note, is_demo, thumbnail_b64,
                created_at, updated_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, 0, NULL, ?, 'Not Enrolled', 'Active', NULL, 0, NULL, ?, ?)""",
            (
                roll, name, payload.department, payload.course, payload.academic_year,
                payload.section, email, payload.phone.strip(),
                int(payload.alt_attendance_opt_in), now, now,
            ),
        )
        sid = int(cur.lastrowid)

        account_created = False
        if payload.portal_password:
            p_hash, p_salt = hash_password(payload.portal_password)
            conn.execute(
                """INSERT INTO users (username, full_name, role, email, student_id, password_hash, password_salt, created_at)
                   VALUES (?, ?, 'Student', ?, ?, ?, ?, ?)""",
                (roll.lower(), name, email, sid, p_hash, p_salt, now),
            )
            account_created = True

        log_audit(conn, user["username"], "CREATE_STUDENT_ACCOUNT", roll, f"Portal login created={account_created}")
        return {
            "student_id": sid,
            "roll_number": roll,
            "full_name": name,
            "email": email,
            "department": payload.department,
            "enrollment_status": "Not Enrolled",
            "account_created": account_created,
            "created_at": now,
        }


@app.post("/api/admin/students/{student_id}/enrollment-status")
def admin_update_enrollment_status(
    student_id: int,
    payload: AdminEnrollmentStatusRequest,
    user: dict[str, Any] = Depends(get_current_user),
):
    _require_staff(user)
    valid = {"Enrolled", "Enrollment Pending", "Not Enrolled", "Re-enrollment Required"}
    if payload.status not in valid:
        raise HTTPException(status_code=400, detail=f"Invalid enrollment status. Allowed: {', '.join(sorted(valid))}")
    with db_session() as conn:
        st = conn.execute("SELECT id, roll_number FROM students WHERE id = ?", (student_id,)).fetchone()
        if not st:
            raise HTTPException(status_code=404, detail="Student not found.")
        if payload.status == "Enrolled":
            cnt = conn.execute(
                "SELECT COUNT(*) AS c FROM biometric_templates WHERE student_id = ? AND model_name = ?",
                (student_id, RECOGNITION_MODEL_NAME),
            ).fetchone()["c"]
            if cnt == 0:
                raise HTTPException(status_code=400, detail="Cannot approve as Enrolled — student has not uploaded SFace face templates yet.")
        conn.execute(
            "UPDATE students SET enrollment_status = ?, enrollment_note = ?, updated_at = ? WHERE id = ?",
            (payload.status, payload.note.strip() or None, utc_now_iso(), student_id),
        )
        log_audit(conn, user["username"], "ENROLLMENT_STATUS_CHANGE", st["roll_number"], f"Status={payload.status} ({payload.note.strip()})")
        return {"student_id": student_id, "enrollment_status": payload.status, "note": payload.note.strip()}


@app.post("/api/admin/students/{student_id}/approve-account")
def admin_approve_student_account(student_id: int, user: dict[str, Any] = Depends(get_current_user)):
    _require_staff(user)
    with db_session() as conn:
        st = conn.execute("SELECT id, roll_number FROM students WHERE id = ?", (student_id,)).fetchone()
        if not st:
            raise HTTPException(status_code=404, detail="Student not found.")
        conn.execute("UPDATE students SET account_status = 'Active', updated_at = ? WHERE id = ?", (utc_now_iso(), student_id))
        log_audit(conn, user["username"], "APPROVE_STUDENT_ACCOUNT", st["roll_number"], "Account set Active")
        return {"student_id": student_id, "account_status": "Active"}


@app.post("/api/admin/students/{student_id}/reset-password")
def admin_reset_student_password(
    student_id: int,
    payload: AdminResetStudentPasswordRequest,
    user: dict[str, Any] = Depends(get_current_user),
):
    _require_staff(user)
    with db_session() as conn:
        st = conn.execute("SELECT * FROM students WHERE id = ?", (student_id,)).fetchone()
        if not st:
            raise HTTPException(status_code=404, detail="Student not found.")
        p_hash, p_salt = hash_password(payload.new_password)
        now = utc_now_iso()
        u = conn.execute("SELECT id FROM users WHERE student_id = ? OR LOWER(username) = LOWER(?)", (student_id, st["roll_number"])).fetchone()
        if u:
            conn.execute(
                "UPDATE users SET password_hash = ?, password_salt = ?, student_id = ?, role = 'Student' WHERE id = ?",
                (p_hash, p_salt, student_id, u["id"]),
            )
            conn.execute("DELETE FROM sessions WHERE user_id = ?", (u["id"],))
        else:
            conn.execute(
                """INSERT INTO users (username, full_name, role, email, student_id, password_hash, password_salt, created_at)
                   VALUES (?, ?, 'Student', ?, ?, ?, ?, ?)""",
                (st["roll_number"].lower(), st["full_name"], st["email"], student_id, p_hash, p_salt, now),
            )
        log_audit(conn, user["username"], "ADMIN_RESET_STUDENT_PW", st["roll_number"], "Portal password set/reset by staff")
        return {"student_id": student_id, "username": st["roll_number"].lower(), "status": "password_updated"}


@app.get("/api/students")
def list_students(
    search: str = Query(default=""),
    department: str = Query(default=""),
    enrollment_status: str = Query(default=""),
    user: dict[str, Any] = Depends(get_current_user),
) -> dict[str, Any]:
    _require_staff(user)
    with db_session() as conn:
        clauses = []
        params: list[Any] = [RECOGNITION_MODEL_NAME, RECOGNITION_MODEL_NAME]
        if search.strip():
            like = f"%{search.strip()}%"
            clauses.append("(s.full_name LIKE ? OR s.roll_number LIKE ? OR s.email LIKE ?)")
            params.extend([like, like, like])
        if department.strip():
            clauses.append("s.department = ?")
            params.append(department.strip())
        if enrollment_status.strip():
            clauses.append("s.enrollment_status = ?")
            params.append(enrollment_status.strip())
        where_sql = ("WHERE " + " AND ".join(clauses)) if clauses else ""

        rows = conn.execute(
            f"""SELECT s.id, s.roll_number, s.full_name, s.department, s.course,
                       s.academic_year, s.section, s.email, s.phone,
                       s.consent_given, s.alt_attendance_opt_in,
                       s.enrollment_status, s.account_status, s.enrollment_note,
                       s.thumbnail_b64, s.created_at,
                       MAX(CASE WHEN bt.model_name = ? THEN bt.quality_score END) AS quality_score,
                       MAX(CASE WHEN bt.model_name = ? THEN bt.embedding_dim END) AS embedding_dim,
                       SUM(CASE WHEN bt.model_name = ? THEN 1 ELSE 0 END) AS sface_template_count,
                       COUNT(DISTINCT bt.id) AS template_count,
                       (SELECT COUNT(*) FROM users u WHERE u.student_id = s.id) AS has_login_account,
                       (SELECT COUNT(DISTINCT attendance_date) FROM attendance_records a
                        WHERE a.student_id = s.id AND a.status IN ('Present','Late')) AS days_present
                FROM students s
                LEFT JOIN biometric_templates bt ON bt.student_id = s.id
                {where_sql}
                GROUP BY s.id
                ORDER BY s.roll_number ASC""",
            [RECOGNITION_MODEL_NAME] + params,
        ).fetchall()

        total_days = max(1, conn.execute("SELECT COUNT(DISTINCT attendance_date) AS c FROM attendance_records").fetchone()["c"])
        items = []
        for r in rows:
            d = dict(r)
            d["attendance_rate"] = round((d["days_present"] or 0) / total_days * 100.0, 1)
            d["consent_given"] = bool(d["consent_given"])
            d["alt_attendance_opt_in"] = bool(d["alt_attendance_opt_in"])
            d["has_sface_template"] = int(d["sface_template_count"] or 0) > 0
            d["has_login_account"] = int(d["has_login_account"] or 0) > 0
            items.append(d)

        return {"students": items, "departments": _get_departments(conn), "total": len(items)}


@app.get("/api/students/{student_id}")
def get_student_detail(student_id: int, user: dict[str, Any] = Depends(get_current_user)) -> dict[str, Any]:
    _require_staff(user)
    with db_session() as conn:
        st = conn.execute("SELECT * FROM students WHERE id = ?", (student_id,)).fetchone()
        if not st:
            raise HTTPException(status_code=404, detail="Student not found.")
        tmpl = conn.execute(
            """SELECT embedding_json, pixel_preview_json, quality_score, sample_index, embedding_dim, model_name, created_at
               FROM biometric_templates
               WHERE student_id = ?
               ORDER BY CASE WHEN model_name = ? THEN 0 ELSE 1 END, is_fused DESC, id DESC
               LIMIT 1""",
            (student_id, RECOGNITION_MODEL_NAME),
        ).fetchone()
        att = conn.execute(
            "SELECT * FROM attendance_records WHERE student_id = ? ORDER BY attendance_date DESC, id DESC LIMIT 30",
            (student_id,),
        ).fetchall()

        bio = None
        if tmpl:
            emb = json.loads(tmpl["embedding_json"])
            bio = {
                "quality_score": tmpl["quality_score"],
                "sample_index": tmpl["sample_index"],
                "embedding_dim": tmpl["embedding_dim"],
                "model_name": tmpl["model_name"],
                "is_active_model": tmpl["model_name"] == RECOGNITION_MODEL_NAME,
                "embedding_norm": round(float(np.linalg.norm(emb)), 6),
                "embedding_sample": [round(float(x), 4) for x in emb[:24]],
                "preview_16x16": json.loads(tmpl["pixel_preview_json"]) if tmpl["pixel_preview_json"] else None,
                "created_at": tmpl["created_at"],
            }

        return {"student": dict(st), "biometric": bio, "attendance": [dict(a) for a in att]}


@app.put("/api/students/{student_id}")
def update_student(student_id: int, payload: StudentUpdateRequest, user: dict[str, Any] = Depends(get_current_user)) -> dict[str, Any]:
    _require_staff(user)
    with db_session() as conn:
        st = conn.execute("SELECT id, roll_number FROM students WHERE id = ?", (student_id,)).fetchone()
        if not st:
            raise HTTPException(status_code=404, detail="Student not found.")
        conn.execute(
            """UPDATE students SET full_name=?, department=?, course=?, academic_year=?,
               section=?, email=?, phone=?, consent_given=?, alt_attendance_opt_in=?, updated_at=?
               WHERE id=?""",
            (
                payload.full_name.strip(), payload.department, payload.course, payload.academic_year,
                payload.section, payload.email, payload.phone, int(payload.consent_given),
                int(payload.alt_attendance_opt_in), utc_now_iso(), student_id,
            ),
        )
        log_audit(conn, user["username"], "UPDATE_STUDENT", st["roll_number"], "Profile updated")
        return {"status": "updated"}


@app.delete("/api/students/{student_id}")
def delete_student(student_id: int, user: dict[str, Any] = Depends(get_current_user)) -> dict[str, Any]:
    _require_staff(user)
    with db_session() as conn:
        st = conn.execute("SELECT id, roll_number FROM students WHERE id = ?", (student_id,)).fetchone()
        if not st:
            raise HTTPException(status_code=404, detail="Student not found.")
        conn.execute("DELETE FROM students WHERE id = ?", (student_id,))
        log_audit(conn, user["username"], "DELETE_STUDENT", st["roll_number"], "Student & biometric template purged")
        return {"status": "deleted"}


# ---------------------------------------------------------------------------
# Attendance History & Export
# ---------------------------------------------------------------------------
@app.get("/api/attendance/history")
def attendance_history(
    search: str = Query(default=""),
    department: str = Query(default=""),
    status: str = Query(default=""),
    date_from: str = Query(default=""),
    date_to: str = Query(default=""),
    limit: int = Query(default=250, ge=1, le=1000),
    user: dict[str, Any] = Depends(get_current_user),
) -> dict[str, Any]:
    _require_staff(user)
    with db_session() as conn:
        clauses = []
        params: list[Any] = []
        if search.strip():
            like = f"%{search.strip()}%"
            clauses.append("(s.full_name LIKE ? OR s.roll_number LIKE ?)")
            params.extend([like, like])
        if department.strip():
            clauses.append("s.department = ?")
            params.append(department.strip())
        if status.strip():
            clauses.append("a.status = ?")
            params.append(status.strip())
        if date_from.strip():
            clauses.append("a.attendance_date >= ?")
            params.append(date_from.strip())
        if date_to.strip():
            clauses.append("a.attendance_date <= ?")
            params.append(date_to.strip())

        where_sql = ("WHERE " + " AND ".join(clauses)) if clauses else ""
        rows = conn.execute(
            f"""SELECT a.id, a.attendance_date, a.timestamp, a.status, a.method,
                       a.confidence, a.l2_distance, a.matrix_op_note, a.marked_by,
                       s.roll_number, s.full_name, s.department, s.section
                FROM attendance_records a
                JOIN students s ON s.id = a.student_id
                {where_sql}
                ORDER BY a.attendance_date DESC, a.timestamp DESC
                LIMIT ?""",
            params + [limit],
        ).fetchall()
        return {"records": [dict(r) for r in rows], "departments": _get_departments(conn)}


@app.get("/api/export/attendance.csv")
def export_attendance_csv(user: dict[str, Any] = Depends(get_current_user)) -> StreamingResponse:
    _require_staff(user)
    with db_session() as conn:
        rows = conn.execute(
            """SELECT a.attendance_date, a.timestamp, s.roll_number, s.full_name,
                      s.department, s.section, a.status, a.method, a.confidence, a.l2_distance
               FROM attendance_records a
               JOIN students s ON s.id = a.student_id
               ORDER BY a.attendance_date DESC, s.roll_number ASC"""
        ).fetchall()

    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(["Date", "Timestamp", "Roll Number", "Student Name", "Department", "Section", "Status", "Method", "Confidence %", "L2 Distance"])
    for r in rows:
        writer.writerow([r["attendance_date"], r["timestamp"], r["roll_number"], r["full_name"], r["department"], r["section"], r["status"], r["method"], r["confidence"] or "", r["l2_distance"] or ""])
    output.seek(0)
    return StreamingResponse(
        iter([output.getvalue()]),
        media_type="text/csv",
        headers={"Content-Disposition": "attachment; filename=face_matrix_attendance.csv"},
    )


@app.get("/api/export/students.csv")
def export_students_csv(user: dict[str, Any] = Depends(get_current_user)) -> StreamingResponse:
    _require_staff(user)
    with db_session() as conn:
        rows = conn.execute(
            "SELECT roll_number, full_name, department, course, academic_year, section, email, phone, consent_given, alt_attendance_opt_in FROM students ORDER BY roll_number"
        ).fetchall()
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(["Roll Number", "Full Name", "Department", "Course", "Year", "Section", "Email", "Phone", "Consent", "Alt Attendance"])
    for r in rows:
        writer.writerow([r["roll_number"], r["full_name"], r["department"], r["course"], r["academic_year"], r["section"], r["email"], r["phone"], "Yes" if r["consent_given"] else "No", "Yes" if r["alt_attendance_opt_in"] else "No"])
    output.seek(0)
    return StreamingResponse(
        iter([output.getvalue()]),
        media_type="text/csv",
        headers={"Content-Disposition": "attachment; filename=face_matrix_students.csv"},
    )


# ---------------------------------------------------------------------------
# Interactive Matrix Calculator
# ---------------------------------------------------------------------------
@app.post("/api/matrix/calculate")
def matrix_calculate(payload: MatrixCalcRequest, user: dict[str, Any] = Depends(get_current_user)) -> dict[str, Any]:
    try:
        return execute_operation(
            operation=payload.operation,
            matrix_a=payload.matrix_a,
            matrix_b=payload.matrix_b,
            scalar=payload.scalar,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Matrix calculation error: {exc}") from exc


# ---------------------------------------------------------------------------
# Settings, Privacy & Security, Global Search & Notifications
# ---------------------------------------------------------------------------
@app.get("/api/settings")
def read_settings(user: dict[str, Any] = Depends(get_current_user)) -> dict[str, Any]:
    with db_session() as conn:
        s = get_settings(conn)
        if not isinstance(s.get("departments"), list) or not s.get("departments"):
            s["departments"] = list(DEPARTMENTS)
        # Do not expose legacy unused keys or Wi-Fi secrets in the general settings payload
        for secret_key in ("ridge_lambda", "camera_resolution", "academic_term", "wifi_gateway_token", "wifi_webhook_secret"):
            s.pop(secret_key, None)
        return {"settings": s}


@app.put("/api/settings")
def update_settings(payload: SettingsUpdateRequest, user: dict[str, Any] = Depends(get_current_user)) -> dict[str, Any]:
    _require_staff(user)
    allowed_keys = set(DEFAULT_SETTINGS.keys())
    geofence_keys = {
        "campus_latitude",
        "campus_longitude",
        "geofence_radius_m",
        "max_gps_accuracy_m",
        "location_timeout_sec",
        "require_geofence",
    }
    updates = {k: v for k, v in payload.updates.items() if k in allowed_keys and k not in geofence_keys}
    if "departments" in updates:
        if not isinstance(updates["departments"], list):
            raise HTTPException(status_code=400, detail="Departments must be a list of names.")
        cleaned = [str(d).strip() for d in updates["departments"] if str(d).strip()]
        if not cleaned:
            raise HTTPException(status_code=400, detail="At least one department is required.")
        updates["departments"] = cleaned
    if "similarity_threshold" in updates:
        thr = float(updates["similarity_threshold"])
        if not (0.25 <= thr <= 0.85):
            raise HTTPException(status_code=400, detail="Similarity threshold must be between 0.25 and 0.85.")
        updates["similarity_threshold"] = round(thr, 3)
    if "recognition_timeout_sec" in updates:
        to_sec = int(updates["recognition_timeout_sec"])
        if not (5 <= to_sec <= 60):
            raise HTTPException(status_code=400, detail="Recognition timeout must be between 5 and 60 seconds.")
        updates["recognition_timeout_sec"] = to_sec
    if "retention_days" in updates:
        rd = int(updates["retention_days"])
        if not (30 <= rd <= 1825):
            raise HTTPException(status_code=400, detail="Retention period must be between 30 and 1825 days.")
        updates["retention_days"] = rd
    if "duplicate_cooldown_minutes" in updates:
        cd = int(updates["duplicate_cooldown_minutes"])
        if not (0 <= cd <= 180):
            raise HTTPException(status_code=400, detail="Duplicate cooldown must be between 0 and 180 minutes.")
        updates["duplicate_cooldown_minutes"] = cd

    now = utc_now_iso()
    with db_session() as conn:
        for k, v in updates.items():
            conn.execute(
                "INSERT INTO settings (key, value_json, updated_at) VALUES (?, ?, ?) ON CONFLICT(key) DO UPDATE SET value_json=excluded.value_json, updated_at=excluded.updated_at",
                (k, json.dumps(v), now),
            )
        log_audit(conn, user["username"], "UPDATE_SETTINGS", "settings", ", ".join(updates.keys()))
        s = get_settings(conn)
        for legacy_key in ("ridge_lambda", "camera_resolution", "academic_term"):
            s.pop(legacy_key, None)
        return {"settings": s, "status": "saved"}


# ---------------------------------------------------------------------------
# Account Settings & Admin Data Management
# ---------------------------------------------------------------------------
@app.put("/api/account/profile")
def update_profile(payload: ProfileUpdateRequest, user: dict[str, Any] = Depends(get_current_user)) -> dict[str, Any]:
    name = payload.full_name.strip()
    if not name:
        raise HTTPException(status_code=400, detail="Full name cannot be empty.")
    with db_session() as conn:
        conn.execute(
            "UPDATE users SET full_name = ?, email = ? WHERE id = ?",
            (name, payload.email.strip(), user["id"]),
        )
        log_audit(conn, user["username"], "UPDATE_PROFILE", user["username"], f"Updated profile name/email")
        updated = conn.execute(
            "SELECT id, username, full_name, role, email, last_login FROM users WHERE id = ?",
            (user["id"],),
        ).fetchone()
        return {"user": dict(updated), "status": "updated"}


@app.post("/api/account/change-password")
def change_password(payload: ChangePasswordRequest, user: dict[str, Any] = Depends(get_current_user)) -> dict[str, Any]:
    with db_session() as conn:
        row = conn.execute("SELECT * FROM users WHERE id = ?", (user["id"],)).fetchone()
        if not row or not verify_password(payload.current_password, row["password_hash"], row["password_salt"]):
            raise HTTPException(status_code=400, detail="Current password is incorrect.")
        p_hash, p_salt = hash_password(payload.new_password)
        conn.execute(
            "UPDATE users SET password_hash = ?, password_salt = ? WHERE id = ?",
            (p_hash, p_salt, user["id"]),
        )
        # Keep current session active, revoke all other sessions for security
        conn.execute(
            "DELETE FROM sessions WHERE user_id = ? AND token_hash != ?",
            (user["id"], user["token_hash"]),
        )
        log_audit(conn, user["username"], "CHANGE_PASSWORD", user["username"], "Password changed; other sessions revoked")
        return {"status": "password_changed", "message": "Password updated successfully."}


@app.get("/api/admin/users")
def list_users(user: dict[str, Any] = Depends(get_current_user)) -> dict[str, Any]:
    _require_admin(user)
    with db_session() as conn:
        rows = conn.execute(
            "SELECT id, username, full_name, role, email, created_at, last_login FROM users ORDER BY id ASC"
        ).fetchall()
        return {"users": [dict(r) for r in rows]}


@app.post("/api/admin/users")
def create_user(payload: CreateUserRequest, user: dict[str, Any] = Depends(get_current_user)) -> dict[str, Any]:
    _require_admin(user)
    uname = payload.username.strip().lower()
    if " " in uname:
        raise HTTPException(status_code=400, detail="Username cannot contain spaces.")
    role = payload.role if payload.role in ("Administrator", "Faculty Staff") else "Faculty Staff"
    with db_session() as conn:
        dup = conn.execute("SELECT 1 FROM users WHERE username = ?", (uname,)).fetchone()
        if dup:
            raise HTTPException(status_code=409, detail=f"Username '{uname}' already exists.")
        p_hash, p_salt = hash_password(payload.password)
        now = utc_now_iso()
        cur = conn.execute(
            """INSERT INTO users (username, full_name, role, email, password_hash, password_salt, created_at)
               VALUES (?, ?, ?, ?, ?, ?, ?)""",
            (uname, payload.full_name.strip(), role, payload.email.strip(), p_hash, p_salt, now),
        )
        log_audit(conn, user["username"], "CREATE_USER", uname, f"Role={role}")
        return {
            "user": {
                "id": int(cur.lastrowid),
                "username": uname,
                "full_name": payload.full_name.strip(),
                "role": role,
                "email": payload.email.strip(),
                "created_at": now,
                "last_login": None,
            }
        }


@app.delete("/api/admin/users/{target_user_id}")
def delete_user(target_user_id: int, user: dict[str, Any] = Depends(get_current_user)) -> dict[str, Any]:
    _require_admin(user)
    if target_user_id == user["id"]:
        raise HTTPException(status_code=400, detail="You cannot delete your own active account.")
    with db_session() as conn:
        target = conn.execute("SELECT id, username, role FROM users WHERE id = ?", (target_user_id,)).fetchone()
        if not target:
            raise HTTPException(status_code=404, detail="User account not found.")
        if target["role"] == "Administrator":
            admin_cnt = conn.execute("SELECT COUNT(*) AS c FROM users WHERE role = 'Administrator'").fetchone()["c"]
            if admin_cnt <= 1:
                raise HTTPException(status_code=400, detail="Cannot delete the last Administrator account.")
        conn.execute("DELETE FROM users WHERE id = ?", (target_user_id,))
        log_audit(conn, user["username"], "DELETE_USER", target["username"], f"Deleted {target['role']} account")
        return {"status": "deleted"}


@app.get("/api/admin/backup")
def download_db_backup(user: dict[str, Any] = Depends(get_current_user)) -> Response:
    _require_admin(user)
    if IS_POSTGRES:
        with db_session() as conn:
            snapshot = {
                "exported_at": utc_now_iso(),
                "backend": "postgresql",
                "tables": {},
            }
            for tbl in ("students", "biometric_templates", "attendance_records", "campus", "settings", "attendance_sessions", "audit_logs"):
                rows = conn.execute(f"SELECT * FROM {tbl}").fetchall()
                snapshot["tables"][tbl] = [dict(r) for r in rows]
            data = json.dumps(snapshot, indent=2).encode("utf-8")
            log_audit(conn, user["username"], "DB_BACKUP", "database", f"Downloaded JSON backup ({len(data)} bytes)")
        filename = f"face_matrix_backup_{date.today().isoformat()}.json"
        return Response(
            content=data,
            media_type="application/json",
            headers={"Content-Disposition": f"attachment; filename={filename}"},
        )
    if not DB_PATH.exists():
        raise HTTPException(status_code=404, detail="Database file not found.")
    with tempfile.NamedTemporaryFile(suffix=".db", delete=False) as tmp:
        tmp_path = tmp.name
    try:
        src = sqlite3.connect(str(DB_PATH))
        dst = sqlite3.connect(tmp_path)
        try:
            src.backup(dst)
        finally:
            dst.close()
            src.close()
        with open(tmp_path, "rb") as f:
            data = f.read()
    finally:
        try:
            import os
            os.remove(tmp_path)
        except OSError:
            pass
    with db_session() as conn:
        log_audit(conn, user["username"], "DB_BACKUP", "database", f"Downloaded backup ({len(data)} bytes)")
    filename = f"face_matrix_backup_{date.today().isoformat()}.db"
    return Response(
        content=data,
        media_type="application/octet-stream",
        headers={"Content-Disposition": f"attachment; filename={filename}"},
    )


@app.post("/api/admin/data/purge-old-logs")
def purge_old_logs(user: dict[str, Any] = Depends(get_current_user)) -> dict[str, Any]:
    _require_admin(user)
    with db_session() as conn:
        settings = get_settings(conn)
        days = int(settings.get("retention_days", 365))
        cutoff_date = (date.today() - timedelta(days=days)).isoformat()
        cutoff_iso = (datetime.now() - timedelta(days=days)).isoformat()
        del_att = conn.execute("DELETE FROM attendance_records WHERE attendance_date < ?", (cutoff_date,)).rowcount
        del_rec = conn.execute("DELETE FROM recognition_logs WHERE timestamp < ?", (cutoff_iso,)).rowcount
        log_audit(conn, user["username"], "PURGE_OLD_LOGS", "database", f"Removed {del_att} attendance and {del_rec} recognition logs older than {days}d")
        return {
            "retention_days": days,
            "attendance_deleted": del_att,
            "recognition_logs_deleted": del_rec,
        }


@app.post("/api/admin/data/purge-biometrics")
def purge_all_biometrics(payload: ConfirmPurgeRequest, user: dict[str, Any] = Depends(get_current_user)) -> dict[str, Any]:
    _require_admin(user)
    if payload.confirm_text.strip() != "DELETE":
        raise HTTPException(status_code=400, detail="Type DELETE exactly to confirm permanent biometric template removal.")
    with db_session() as conn:
        del_tmpls = conn.execute("DELETE FROM biometric_templates").rowcount
        conn.execute("UPDATE students SET consent_given = 0, consent_timestamp = NULL, thumbnail_b64 = NULL")
        log_audit(conn, user["username"], "PURGE_BIOMETRICS", "biometric_templates", f"Permanently deleted {del_tmpls} biometric templates")
        return {"templates_deleted": del_tmpls, "status": "purged"}


@app.get("/api/privacy/overview")
def privacy_overview(user: dict[str, Any] = Depends(get_current_user)) -> dict[str, Any]:
    _require_staff(user)
    with db_session() as conn:
        settings = get_settings(conn)
        total = conn.execute("SELECT COUNT(*) AS c FROM students").fetchone()["c"]
        consented = conn.execute("SELECT COUNT(*) AS c FROM students WHERE consent_given = 1").fetchone()["c"]
        alt_opt = conn.execute("SELECT COUNT(*) AS c FROM students WHERE alt_attendance_opt_in = 1").fetchone()["c"]
        templates = conn.execute(
            "SELECT COUNT(*) AS c FROM biometric_templates WHERE model_name = ?",
            (RECOGNITION_MODEL_NAME,),
        ).fetchone()["c"]
        logs = conn.execute("SELECT * FROM audit_logs ORDER BY id DESC LIMIT 40").fetchall()
        consent_ledger = conn.execute(
            "SELECT id, roll_number, full_name, department, consent_given, consent_timestamp, alt_attendance_opt_in FROM students ORDER BY roll_number"
        ).fetchall()

        return {
            "metrics": {
                "total_students": total,
                "consented_count": consented,
                "consent_rate": round(consented / max(1, total) * 100.0, 1) if total else 0.0,
                "alt_attendance_opt_in": alt_opt,
                "stored_templates": templates,
                "retention_days": settings.get("retention_days", 365),
            },
            "security_posture": [
                {"control": "Password Hashing", "status": "Active", "detail": "Salted PBKDF2-HMAC-SHA256 (180,000 iterations)"},
                {"control": "Session Tokens", "status": "Active", "detail": "256-bit random tokens, SHA-256 hashed at rest"},
                {"control": "Local Biometric Engine", "status": "Active", "detail": "On-device OpenCV YuNet + SFace ONNX models; zero cloud API uploads"},
                {"control": "Liveness Protection", "status": "Active" if settings.get("liveness_check_enabled", True) else "Off", "detail": "Multi-frame motion & passive anti-spoof checks; uploaded photos never auto-mark attendance"},
                {"control": "Informed Consent Gate", "status": "Enforced", "detail": "Enrollment requires explicit consent or alternative ID opt-in"},
                {"control": "Audit Trail", "status": "Active", "detail": "Immutable log of logins, enrollments, edits, deletions, overrides"},
            ],
            "audit_logs": [dict(l) for l in logs],
            "consent_ledger": [dict(c) for c in consent_ledger],
        }


@app.get("/api/search")
def global_search(q: str = Query(default=""), user: dict[str, Any] = Depends(get_current_user)) -> dict[str, Any]:
    _require_staff(user)
    term = q.strip()
    if len(term) < 2:
        return {"students": [], "pages": []}
    like = f"%{term}%"
    with db_session() as conn:
        students = conn.execute(
            "SELECT id, roll_number, full_name, department FROM students WHERE full_name LIKE ? OR roll_number LIKE ? OR department LIKE ? LIMIT 8",
            (like, like, like),
        ).fetchall()
    return {"students": [dict(s) for s in students]}


@app.get("/api/notifications")
def get_notifications(user: dict[str, Any] = Depends(get_current_user)) -> dict[str, Any]:
    _require_staff(user)
    with db_session() as conn:
        recs = conn.execute(
            """SELECT r.id, r.timestamp, r.matched, r.confidence, s.full_name, s.roll_number
               FROM recognition_logs r
               LEFT JOIN students s ON s.id = r.student_id
               ORDER BY r.id DESC LIMIT 6"""
        ).fetchall()
        notes = []
        for r in recs:
            if r["matched"]:
                notes.append({
                    "type": "success",
                    "title": f"Verified: {r['full_name']}",
                    "detail": f"{r['roll_number']} · {r['confidence']}% SFace cosine score",
                    "timestamp": r["timestamp"],
                })
            else:
                notes.append({
                    "type": "warning",
                    "title": "Unknown Face / Rejected",
                    "detail": f"Best cosine similarity {r['confidence']}% below threshold",
                    "timestamp": r["timestamp"],
                })
        return {"notifications": notes}


# ---------------------------------------------------------------------------
# Student Self-Service Portal (strictly scoped to the logged-in student)
# ---------------------------------------------------------------------------
def _build_student_daywise_attendance(conn, sid: int) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Build complete day-wise attendance (including Absent rows on session dates with no check-in)."""
    session_dates = [
        r["attendance_date"]
        for r in conn.execute(
            "SELECT DISTINCT attendance_date FROM attendance_records ORDER BY attendance_date DESC"
        ).fetchall()
    ]
    own_rows = conn.execute(
        """SELECT attendance_date, timestamp, status, method, confidence, l2_distance
           FROM attendance_records
           WHERE student_id = ?
           ORDER BY attendance_date DESC, id DESC""",
        (sid,),
    ).fetchall()

    by_date: dict[str, dict[str, Any]] = {}
    for r in own_rows:
        d = r["attendance_date"]
        if d not in by_date:
            by_date[d] = dict(r)

    all_dates = sorted(set(session_dates) | set(by_date.keys()), reverse=True)
    daywise: list[dict[str, Any]] = []
    present_cnt = 0
    late_cnt = 0
    absent_cnt = 0
    for d in all_dates:
        rec = by_date.get(d)
        if rec:
            if rec["status"] == "Present":
                present_cnt += 1
            elif rec["status"] == "Late":
                late_cnt += 1
            else:
                absent_cnt += 1
            daywise.append(rec)
        else:
            absent_cnt += 1
            daywise.append(
                {
                    "attendance_date": d,
                    "timestamp": None,
                    "status": "Absent",
                    "method": "—",
                    "confidence": None,
                    "l2_distance": None,
                }
            )

    total_days = len(all_dates)
    attended = present_cnt + late_cnt
    rate = round(attended / total_days * 100.0, 1) if total_days > 0 else 0.0
    stats = {
        "present_days": present_cnt,
        "late_days": late_cnt,
        "absent_days": absent_cnt,
        "total_days": total_days,
        "attendance_rate": rate,
    }
    return daywise, stats


@app.get("/api/student-portal/me")
def student_portal_me(user: dict[str, Any] = Depends(get_current_user)) -> dict[str, Any]:
    sid = _require_student(user)
    today_str = date.today().isoformat()
    with db_session() as conn:
        st = conn.execute("SELECT * FROM students WHERE id = ?", (sid,)).fetchone()
        if not st:
            raise HTTPException(status_code=404, detail="Linked student profile not found.")
        settings = get_settings(conn)
        sface_cnt = conn.execute(
            "SELECT COUNT(*) AS c FROM biometric_templates WHERE student_id = ? AND model_name = ?",
            (sid, RECOGNITION_MODEL_NAME),
        ).fetchone()["c"]
        latest_tmpl = conn.execute(
            """SELECT quality_score, embedding_dim, model_name, created_at
               FROM biometric_templates
               WHERE student_id = ?
               ORDER BY CASE WHEN model_name = ? THEN 0 ELSE 1 END, is_fused DESC, id DESC
               LIMIT 1""",
            (sid, RECOGNITION_MODEL_NAME),
        ).fetchone()
        daywise, stats = _build_student_daywise_attendance(conn, sid)
        today_row = conn.execute(
            "SELECT status, timestamp, method, confidence FROM attendance_records WHERE student_id = ? AND attendance_date = ? ORDER BY id DESC LIMIT 1",
            (sid, today_str),
        ).fetchone()

        return {
            "student": dict(st),
            "institution": {
                "name": settings.get("institution_name", ""),
                "academic_year": settings.get("academic_year", ""),
                "semester": settings.get("semester", ""),
            },
            "biometric": {
                "has_sface_template": sface_cnt > 0,
                "sface_template_count": sface_cnt,
                "enrollment_status": st["enrollment_status"],
                "enrollment_note": st["enrollment_note"],
                "account_status": st["account_status"],
                "latest_quality": latest_tmpl["quality_score"] if latest_tmpl else None,
                "latest_model": latest_tmpl["model_name"] if latest_tmpl else None,
                "updated_at": latest_tmpl["created_at"] if latest_tmpl else None,
            },
            "summary": {
                "today_status": today_row["status"] if today_row else "Not Marked",
                "today_marked_at": today_row["timestamp"] if today_row else None,
                "today_method": today_row["method"] if today_row else None,
                **stats,
            },
            "attendance": daywise,
            "model_status": get_model_status(),
            "camera_id": settings.get("preferred_camera_id", ""),
            "recognition_timeout_sec": settings.get("recognition_timeout_sec", 15),
            "geofence": get_campus_config(conn, include_coords=False),
        }


@app.post("/api/student-portal/enroll-face")
def student_portal_enroll_face(payload: StudentSelfEnrollRequest, user: dict[str, Any] = Depends(get_current_user)):
    """Student self-enrollment: strictly authenticated student_id, never trusted from client body."""
    sid = _require_student(user)
    if not payload.consent_given:
        raise HTTPException(
            status_code=400,
            detail="Explicit informed biometric consent is required before saving face templates.",
        )

    with db_session() as conn:
        st = conn.execute("SELECT * FROM students WHERE id = ?", (sid,)).fetchone()
        if not st:
            raise HTTPException(status_code=404, detail="Linked student profile not found.")

        try:
            processed_samples = _validate_enrollment_samples(payload.samples_b64)
        except BiometricModelUnavailableError as exc:
            return _error_response(503, "model_unavailable", str(exc))
        except FaceProcessingError as exc:
            return _error_response(422, exc.code, exc.message, exc.details)

        settings = get_settings(conn)
        threshold = float(settings.get("similarity_threshold", DEFAULT_SIMILARITY_THRESHOLD))
        l2_threshold = float(settings.get("l2_threshold", DEFAULT_L2_THRESHOLD))
        require_approval = bool(settings.get("require_enrollment_approval", False))
        fused = fuse_embeddings([p["embedding"] for p in processed_samples])

        # Prevent duplicate face enrollment under a different student ID (stricter margin avoids false blocks)
        other_students, other_matrix = _load_gallery(conn, exclude_student_id=sid)
        if other_students:
            dup_check = match_embedding(
                fused,
                other_students,
                other_matrix,
                threshold=max(threshold + 0.18, 0.65),
                l2_threshold=min(l2_threshold, 0.84),
            )
            if dup_check["matched"] and dup_check.get("student"):
                other = dup_check["student"]
                raise HTTPException(
                    status_code=409,
                    detail=f"This face already matches another enrolled student ({other['roll_number']}) [cosine={dup_check['similarity']:.2f}, L2={dup_check['l2_distance']:.2f}]. Contact an administrator.",
                )

        now = utc_now_iso()
        avg_quality = round(float(np.mean([p["quality"]["quality_score"] for p in processed_samples])), 1)
        thumb = processed_samples[0]["thumbnail_b64"]
        preview_16 = processed_samples[0]["preview_16x16"]
        new_status = "Enrollment Pending" if require_approval else "Enrolled"

        conn.execute("DELETE FROM biometric_templates WHERE student_id = ?", (sid,))
        for idx, p in enumerate(processed_samples, start=1):
            conn.execute(
                """INSERT INTO biometric_templates
                   (student_id, embedding_json, pixel_preview_json, quality_score, sample_index,
                    embedding_dim, model_name, is_fused, created_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, 0, ?)""",
                (
                    sid,
                    json.dumps([round(float(x), 6) for x in p["embedding"]]),
                    json.dumps(p["preview_16x16"]),
                    p["quality"]["quality_score"],
                    idx,
                    EMBEDDING_DIM,
                    RECOGNITION_MODEL_NAME,
                    now,
                ),
            )
        conn.execute(
            """INSERT INTO biometric_templates
               (student_id, embedding_json, pixel_preview_json, quality_score, sample_index,
                embedding_dim, model_name, is_fused, created_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, 1, ?)""",
            (
                sid,
                json.dumps([round(float(x), 6) for x in fused]),
                json.dumps(preview_16),
                avg_quality,
                len(processed_samples),
                EMBEDDING_DIM,
                RECOGNITION_MODEL_NAME,
                now,
            ),
        )
        conn.execute(
            """UPDATE students
               SET thumbnail_b64 = ?, consent_given = 1, consent_timestamp = ?,
                   enrollment_status = ?, enrollment_note = NULL, updated_at = ?
               WHERE id = ?""",
            (thumb, now, new_status, now, sid),
        )
        log_audit(
            conn,
            user["username"],
            "STUDENT_SELF_ENROLL",
            st["roll_number"],
            f"Samples={len(processed_samples)}, Q={avg_quality}, Status={new_status}, Source={payload.source}",
        )
        return {
            "roll_number": st["roll_number"],
            "full_name": st["full_name"],
            "enrollment_status": new_status,
            "samples_used": len(processed_samples),
            "quality_score": avg_quality,
            "model_name": RECOGNITION_MODEL_NAME,
            "thumbnail_b64": thumb,
            "message": (
                "Face enrollment submitted and pending administrator approval."
                if require_approval
                else "Face enrolled successfully! You can now mark live attendance."
            ),
        }


@app.delete("/api/student-portal/my-biometrics")
def student_delete_my_biometrics(user: dict[str, Any] = Depends(get_current_user)):
    """Let a student delete their own biometric templates and revoke consent."""
    sid = _require_student(user)
    with db_session() as conn:
        st = conn.execute("SELECT roll_number FROM students WHERE id = ?", (sid,)).fetchone()
        del_cnt = conn.execute("DELETE FROM biometric_templates WHERE student_id = ?", (sid,)).rowcount
        conn.execute(
            """UPDATE students
               SET consent_given = 0, consent_timestamp = NULL, thumbnail_b64 = NULL,
                   enrollment_status = 'Not Enrolled', enrollment_note = NULL, updated_at = ?
               WHERE id = ?""",
            (utc_now_iso(), sid),
        )
        log_audit(conn, user["username"], "STUDENT_DELETE_BIOMETRICS", st["roll_number"] if st else str(sid), f"Deleted {del_cnt} templates")
        return {"templates_deleted": del_cnt, "enrollment_status": "Not Enrolled"}


@app.get("/api/student-portal/wifi-status")
def student_portal_wifi_status(request: Request, user: dict[str, Any] = Depends(get_current_user)) -> dict[str, Any]:
    sid = _require_student(user)
    with db_session() as conn:
        st = conn.execute("SELECT roll_number, department FROM students WHERE id = ?", (sid,)).fetchone()
        wifi_cfg = get_wifi_env_config()
        client_ip = get_client_ip(
            request.client.host if request.client else None,
            request.headers.get("x-forwarded-for"),
            bool(wifi_cfg.get("wifi_trust_proxy_ip", False)),
        )
        wifi_res = verify_college_wifi(
            conn,
            wifi_cfg,
            username=user["username"],
            roll_number=st["roll_number"] if st else None,
            client_ip=client_ip,
        )
        active_sess = _get_active_attendance_session(conn, st["department"] if st else None)
        return {
            "configured": wifi_res["configured"],
            "verified": wifi_res["verified"],
            "status": wifi_res["status"],
            "message": wifi_res["message"],
            "active_session": active_sess,
        }


@app.post("/api/wifi/gateway/accounting")
def ingest_radius_accounting(
    payload: RadiusSessionEvent,
    x_wifi_gateway_key: str | None = Header(default=None),
):
    """Server-to-server webhook for campus FreeRADIUS / NAC 802.1X accounting events."""
    wifi_cfg = get_wifi_env_config()
    secret = str(wifi_cfg.get("wifi_webhook_secret", "")).strip()
    if not secret:
        return _error_response(503, "webhook_not_configured", "College Wi-Fi verification is currently unavailable.")
    if not verify_webhook_secret(x_wifi_gateway_key, secret):
        raise HTTPException(status_code=401, detail="Invalid X-WiFi-Gateway-Key header.")

    status = payload.acct_status.strip()
    if status not in ("Start", "Interim-Update", "Stop"):
        raise HTTPException(status_code=400, detail="acct_status must be Start, Interim-Update, or Stop.")
    now = utc_now_iso()
    stopped_at = now if status == "Stop" else None
    with db_session() as conn:
        conn.execute(
            """INSERT INTO wifi_sessions
               (session_id, username, framed_ip_address, nas_ip_address, ssid, ap_name, acct_status, started_at, updated_at, stopped_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
               ON CONFLICT(session_id) DO UPDATE SET
                 framed_ip_address = excluded.framed_ip_address,
                 nas_ip_address = excluded.nas_ip_address,
                 ssid = excluded.ssid,
                 ap_name = excluded.ap_name,
                 acct_status = excluded.acct_status,
                 updated_at = excluded.updated_at,
                 stopped_at = excluded.stopped_at""",
            (
                payload.session_id.strip(),
                payload.username.strip().lower(),
                payload.framed_ip_address.strip(),
                payload.nas_ip_address.strip() or None,
                payload.ssid.strip() or None,
                payload.ap_name.strip() or None,
                status,
                now,
                now,
                stopped_at,
            ),
        )
        return {"ok": True, "session_id": payload.session_id, "acct_status": status}


@app.get("/api/admin/wifi/sessions")
def admin_list_wifi_sessions(user: dict[str, Any] = Depends(get_current_user)) -> dict[str, Any]:
    _require_staff(user)
    with db_session() as conn:
        rows = conn.execute(
            "SELECT * FROM wifi_sessions ORDER BY updated_at DESC LIMIT 100"
        ).fetchall()
        return {"sessions": [dict(r) for r in rows]}


@app.get("/api/admin/attendance-sessions")
def admin_list_attendance_sessions(user: dict[str, Any] = Depends(get_current_user)) -> dict[str, Any]:
    _require_staff(user)
    with db_session() as conn:
        rows = conn.execute(
            """SELECT s.*,
                      (SELECT COUNT(*) FROM attendance_records a WHERE a.session_id = s.id) AS marked_count
               FROM attendance_sessions s
               ORDER BY s.session_date DESC, s.id DESC
               LIMIT 100"""
        ).fetchall()
        return {"sessions": [dict(r) for r in rows], "departments": _get_departments(conn)}


@app.post("/api/admin/attendance-sessions")
def admin_create_attendance_session(payload: AttendanceSessionCreateRequest, user: dict[str, Any] = Depends(get_current_user)) -> dict[str, Any]:
    _require_staff(user)
    title = payload.title.strip()
    if not title:
        raise HTTPException(status_code=400, detail="Session title is required.")
    s_date = payload.session_date.strip() or date.today().isoformat()
    now = utc_now_iso()
    with db_session() as conn:
        cur = conn.execute(
            """INSERT INTO attendance_sessions (title, department, session_date, start_time, end_time, is_active, created_by, created_at)
               VALUES (?, ?, ?, ?, ?, 1, ?, ?)""",
            (title, payload.department or "All Departments", s_date, payload.start_time.strip() or None, payload.end_time.strip() or None, user["username"], now),
        )
        log_audit(conn, user["username"], "CREATE_ATT_SESSION", title, f"{s_date} ({payload.department})")
        row = conn.execute("SELECT * FROM attendance_sessions WHERE id = ?", (cur.lastrowid,)).fetchone()
        return {"session": dict(row)}


@app.post("/api/admin/attendance-sessions/{session_id}/toggle")
def admin_toggle_attendance_session(session_id: int, user: dict[str, Any] = Depends(get_current_user)) -> dict[str, Any]:
    _require_staff(user)
    with db_session() as conn:
        row = conn.execute("SELECT * FROM attendance_sessions WHERE id = ?", (session_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Attendance session not found.")
        new_state = 0 if row["is_active"] else 1
        conn.execute("UPDATE attendance_sessions SET is_active = ? WHERE id = ?", (new_state, session_id))
        return {"id": session_id, "is_active": bool(new_state)}


@app.delete("/api/admin/attendance-sessions/{session_id}")
def admin_delete_attendance_session(session_id: int, user: dict[str, Any] = Depends(get_current_user)) -> dict[str, Any]:
    _require_staff(user)
    with db_session() as conn:
        conn.execute("DELETE FROM attendance_sessions WHERE id = ?", (session_id,))
        return {"status": "deleted"}


@app.get("/api/admin/verification-failures")
def admin_verification_failures(limit: int = Query(default=100, ge=1, le=500), user: dict[str, Any] = Depends(get_current_user)) -> dict[str, Any]:
    _require_staff(user)
    with db_session() as conn:
        rows = conn.execute(
            """SELECT r.id, r.timestamp, r.source, r.confidence, r.l2_distance,
                      r.wifi_status, r.wifi_detail, r.failure_reason,
                      s.roll_number, s.full_name
               FROM recognition_logs r
               LEFT JOIN students s ON s.id = r.student_id
               WHERE r.matched = 0 OR (r.wifi_status IS NOT NULL AND r.wifi_status != 'verified')
               ORDER BY r.id DESC
               LIMIT ?""",
            (limit,),
        ).fetchall()
        return {"failures": [dict(r) for r in rows]}


@app.get("/api/admin/campus-location")
def admin_get_campus_location(user: dict[str, Any] = Depends(get_current_user)) -> dict[str, Any]:
    _require_staff(user)
    with db_session() as conn:
        s = get_settings(conn)
        cfg = get_campus_config(conn, include_coords=True)
        return {
            **cfg,
            "auto_mark_attendance": bool(s.get("auto_mark_attendance", True)),
            "duplicate_cooldown_minutes": int(s.get("duplicate_cooldown_minutes", 15)),
        }


@app.get("/api/admin/verification-outcomes")
def admin_verification_outcomes(user: dict[str, Any] = Depends(get_current_user)) -> dict[str, Any]:
    _require_staff(user)
    with db_session() as conn:
        return get_verification_outcomes_summary(conn)


@app.put("/api/admin/campus-location")
def admin_update_campus_location(
    payload: CampusLocationUpdateRequest,
    user: dict[str, Any] = Depends(get_current_user),
) -> dict[str, Any]:
    _require_admin(user)
    if payload.campus_latitude is None or payload.campus_longitude is None:
        raise HTTPException(status_code=400, detail="Provide both campus latitude and campus longitude.")
    with db_session() as conn:
        try:
            updated = update_campus_config(
                conn,
                campus_name=payload.institution_name,
                latitude=payload.campus_latitude,
                longitude=payload.campus_longitude,
                radius_meters=payload.geofence_radius_m,
                max_gps_accuracy=payload.max_gps_accuracy_m,
                location_timeout_sec=payload.location_timeout_sec,
                require_geofence=payload.require_geofence,
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        log_audit(
            conn,
            user["username"],
            "UPDATE_CAMPUS_LOCATION",
            "campus",
            f"lat={updated['latitude']}, lon={updated['longitude']}, radius={updated['radius_meters']}m, max_acc={updated['max_gps_accuracy']}m",
        )
    return updated


@app.get("/api/location/config")
def location_config(user: dict[str, Any] = Depends(get_current_user)) -> dict[str, Any]:
    """Return campus geofence config (full coordinates for staff/admin, policy summary for students)."""
    is_staff = str(user.get("role", "")).lower() != "student"
    with db_session() as conn:
        return get_campus_config(conn, include_coords=is_staff)


@app.post("/api/location/verify")
@app.post("/api/student-portal/verify-location")
def verify_student_location(
    payload: LocationVerifyRequest,
    user: dict[str, Any] = Depends(get_current_user),
) -> dict[str, Any]:
    """Validate GPS location via Haversine, accuracy, freshness & rate limit; issue single-use challenge."""
    sid = _require_student(user)
    if not check_rate_limit(f"loc:{sid}", max_calls=20, window_sec=60):
        raise HTTPException(status_code=429, detail="Too many location verification attempts. Please wait a minute and retry.")

    with db_session() as conn:
        settings = get_settings(conn)
        campus = get_campus_config(conn, include_coords=True)
        st = conn.execute("SELECT department FROM students WHERE id = ?", (sid,)).fetchone()
        max_age = int(settings.get("location_max_age_sec", 60))
        ttl_sec = int(settings.get("location_challenge_ttl_sec", 120))

        geo = verify_location_against_campus(
            campus,
            payload.latitude,
            payload.longitude,
            payload.accuracy_m,
            timestamp_ms=payload.timestamp_ms,
            max_age_sec=max_age,
        )
        active_sess = get_active_attendance_session(conn, st["department"] if st else None)

        challenge_token = None
        challenge_expires_at = None
        if geo["verified"]:
            challenge_token, challenge_expires_at = issue_location_challenge(
                conn,
                student_id=sid,
                distance_m=geo.get("distance_m"),
                accuracy_m=geo.get("accuracy_m"),
                geofence_status=geo["status"],
                ttl_sec=ttl_sec,
            )
            _log_verification_attempt(
                conn,
                student_id=sid,
                matched=False,
                source="location-verify",
                wifi_result=None,
                failure_reason=None,
                geofence_status=geo["status"],
            )
        else:
            _log_verification_attempt(
                conn,
                student_id=sid,
                matched=False,
                source="location-verify",
                wifi_result=None,
                failure_reason=geo["message"],
                geofence_status=geo["status"],
            )

        return {
            **geo,
            "challenge_token": challenge_token,
            "challenge_expires_at": challenge_expires_at,
            "active_session": active_sess,
        }


@app.post("/api/attendance/verify")
@app.post("/api/student-portal/verify-attendance")
def student_portal_verify_attendance(request: Request, payload: RecognizeRequest, user: dict[str, Any] = Depends(get_current_user)):
    """Enforce BOTH (1) Fixed Campus GPS Geofencing AND (2) Real Live SFace Face Recognition."""
    sid = _require_student(user)
    if not check_rate_limit(f"att:{sid}", max_calls=15, window_sec=60):
        return _error_response(429, "rate_limited", "Too many verification attempts. Please wait a minute and retry.")

    if payload.source != "webcam":
        return _error_response(400, "live_required", "Students must use live webcam verification to mark attendance.")
    raw_frames = list(payload.frames_b64) if payload.frames_b64 else ([payload.image_b64] if payload.image_b64 else [])
    if not raw_frames:
        return _error_response(400, "missing_image", "No webcam frames captured.")

    with db_session() as conn:
        settings = get_settings(conn)
        campus = get_campus_config(conn, include_coords=True)
        st_row = conn.execute(
            "SELECT roll_number, department, enrollment_status, enrollment_note FROM students WHERE id = ?",
            (sid,),
        ).fetchone()
        if not st_row:
            return _error_response(404, "not_found", "Student record not found.")
        if st_row["enrollment_status"] != "Enrolled":
            msg = (
                "Your face enrollment is pending administrator approval."
                if st_row["enrollment_status"] == "Enrollment Pending"
                else f"Re-enrollment required before marking attendance.{(' ' + st_row['enrollment_note']) if st_row['enrollment_note'] else ''}"
                if st_row["enrollment_status"] == "Re-enrollment Required"
                else "Complete 'My Face Enrollment' first before marking attendance."
            )
            return _error_response(403, "not_enrolled", msg)

        # ---- STEP 1: BACKEND GPS COLLEGE GEOFENCING (single-use challenge OR fresh Haversine check) ----
        geo_res: dict[str, Any] | None = None
        if payload.challenge_token:
            consumed = consume_location_challenge(
                conn,
                challenge_token=payload.challenge_token,
                student_id=sid,
            )
            if consumed:
                geo_res = {
                    **consumed,
                    "required": campus["require_geofence"],
                    "configured": True,
                    "radius_m": campus["radius_meters"],
                    "max_accuracy_m": campus["max_gps_accuracy"],
                    "message": "Location verified. Starting face recognition...",
                }
        if geo_res is None:
            geo_res = verify_location_against_campus(
                campus,
                payload.latitude,
                payload.longitude,
                payload.accuracy_m,
                timestamp_ms=payload.timestamp_ms,
                max_age_sec=int(settings.get("location_max_age_sec", 60)),
            )

        if not geo_res["verified"]:
            _log_verification_attempt(
                conn,
                student_id=sid,
                matched=False,
                source="attendance-verify",
                wifi_result=None,
                failure_reason=geo_res["message"],
                geofence_status=geo_res["status"],
            )
            if geo_res["status"] == "not_configured":
                return _error_response(503, "location_not_configured", geo_res["message"], {"location": geo_res})
            if geo_res["status"] == "outside":
                return _error_response(403, "outside_geofence", "You are outside the campus attendance area.", {"location": geo_res})
            return _error_response(422, f"location_{geo_res['status']}", geo_res["message"], {"location": geo_res})

        # ---- STEP 2: REAL LIVE FACE RECOGNITION (OpenCV YuNet + SFace + liveness) ----
        face_out = verify_student_face_frames(
            conn,
            student_id=sid,
            raw_frames=raw_frames,
            settings=settings,
        )
        if not face_out["ok"]:
            if face_out["error_status"] == 422:
                _log_verification_attempt(
                    conn,
                    student_id=sid,
                    matched=False,
                    source="attendance-verify",
                    wifi_result=None,
                    failure_reason=face_out["error_message"],
                    geofence_status=geo_res["status"],
                )
            return _error_response(
                face_out["error_status"],
                face_out["error_code"],
                face_out["error_message"],
                {**(face_out.get("details") or {}), "location": geo_res},
            )

        result = face_out["result"]
        liveness = face_out["liveness"]
        threshold = face_out["threshold"]
        cooldown = int(settings.get("duplicate_cooldown_minutes", 15))
        result["location"] = geo_res

        attendance_outcome = None
        if result["matched"]:
            active_sess = get_active_attendance_session(conn, st_row["department"])
            att_status = determine_attendance_status(settings)
            dist_note = f"{round(geo_res['distance_m'])}m" if geo_res.get("distance_m") is not None else "n/a"
            ver_status = "Location & Face Verified" if geo_res.get("required") else "Face Verified (Geofence Off)"
            attendance_outcome = record_attendance(
                conn,
                student_id=sid,
                status=att_status,
                method="GPS Geofence + SFace" if geo_res.get("required") else "SFace Live Webcam",
                verification_status=ver_status,
                confidence=result["confidence_pct"],
                l2_distance=result["l2_distance"],
                note=f"GPS {dist_note} | {result['equation']}",
                marked_by=user["username"],
                cooldown_minutes=cooldown,
                session_id=active_sess["id"] if active_sess else None,
            )

        _log_verification_attempt(
            conn,
            student_id=sid,
            matched=bool(result["matched"]),
            source="attendance-verify",
            wifi_result=None,
            failure_reason=None if result["matched"] else result.get("reason"),
            confidence=result.get("confidence_pct"),
            l2_distance=result.get("l2_distance"),
            threshold_used=threshold,
            query_norm=result.get("query_norm"),
            calc_time_ms=result.get("processing_ms"),
            summary_json=json.dumps({
                "model_name": RECOGNITION_MODEL_NAME,
                "liveness_passed": liveness.get("passed"),
                "geofence_status": geo_res.get("status"),
            }),
            geofence_status=geo_res.get("status"),
        )
        result["attendance"] = attendance_outcome
        return result


@app.get("/api/student-portal/attendance.csv")
def student_portal_export_csv(user: dict[str, Any] = Depends(get_current_user)) -> StreamingResponse:
    sid = _require_student(user)
    with db_session() as conn:
        st = conn.execute("SELECT roll_number, full_name FROM students WHERE id = ?", (sid,)).fetchone()
        daywise, _ = _build_student_daywise_attendance(conn, sid)
    roll = st["roll_number"] if st else ""
    name = st["full_name"] if st else ""
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(["Date", "Timestamp", "Roll Number", "Student Name", "Status", "Method", "Confidence %", "L2 Distance"])
    for r in daywise:
        writer.writerow([r["attendance_date"], r["timestamp"] or "", roll, name, r["status"], r["method"], r["confidence"] if r["confidence"] is not None else "", r["l2_distance"] if r["l2_distance"] is not None else ""])
    output.seek(0)
    return StreamingResponse(
        iter([output.getvalue()]),
        media_type="text/csv",
        headers={"Content-Disposition": "attachment; filename=my_attendance.csv"},
    )


# ---------------------------------------------------------------------------
# Static Frontend Serving (SPA)
# ---------------------------------------------------------------------------
if FRONTEND_DIR.exists():
    app.mount("/css", StaticFiles(directory=str(FRONTEND_DIR / "css")), name="css")
    app.mount("/js", StaticFiles(directory=str(FRONTEND_DIR / "js")), name="js")


@app.get("/")
def serve_index() -> FileResponse:
    return FileResponse(str(FRONTEND_DIR / "index.html"))


@app.get("/{full_path:path}")
def serve_spa_fallback(full_path: str) -> Response:
    if full_path.startswith("api/"):
        raise HTTPException(status_code=404, detail="API endpoint not found.")
    candidate = FRONTEND_DIR / full_path
    if candidate.is_file():
        return FileResponse(str(candidate))
    return FileResponse(str(FRONTEND_DIR / "index.html"))
