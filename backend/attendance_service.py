"""Attendance Service — Session validation, duplicate prevention, atomic persistence, & outcomes."""
from __future__ import annotations

import sqlite3
from datetime import date, datetime
from typing import Any


def get_active_attendance_session(
    conn: sqlite3.Connection,
    department: str | None = None,
) -> dict[str, Any] | None:
    """Return today's active attendance session matching the student's department (if any)."""
    today_str = date.today().isoformat()
    row = conn.execute(
        """SELECT * FROM attendance_sessions
           WHERE is_active = 1 AND session_date = ?
             AND (department = 'All Departments' OR department = ?)
           ORDER BY id DESC LIMIT 1""",
        (today_str, department or "All Departments"),
    ).fetchone()
    return dict(row) if row else None


def determine_attendance_status(settings: dict[str, Any], now_dt: datetime | None = None) -> str:
    """Return 'Present' by default; 'Late' only when enforce_late_cutoff is enabled."""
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


def record_attendance(
    conn: sqlite3.Connection,
    *,
    student_id: int,
    status: str,
    method: str,
    verification_status: str,
    confidence: float | None,
    l2_distance: float | None,
    note: str,
    marked_by: str,
    cooldown_minutes: int,
    att_date: str | None = None,
    session_id: int | None = None,
) -> dict[str, Any]:
    """Atomically record attendance after enforcing duplicate/cooldown prevention."""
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
                    "verification_status": "Duplicate Prevented",
                    "message": f"Attendance already recorded ({existing['status']} at {prev_dt.strftime('%H:%M:%S')}).",
                }
        except ValueError:
            pass

    if existing and att_date is not None:
        conn.execute(
            """UPDATE attendance_records
               SET status = ?, method = ?, timestamp = ?, matrix_op_note = ?,
                   marked_by = ?, verification_status = ?, is_demo = 0
               WHERE id = ?""",
            (status, method, now_dt.isoformat(), note, marked_by, verification_status, existing["id"]),
        )
        return {
            "recorded": True,
            "updated": True,
            "status": status,
            "verification_status": verification_status,
            "message": f"Attendance updated to {status}.",
        }

    conn.execute(
        """INSERT INTO attendance_records
           (student_id, attendance_date, timestamp, status, method, confidence, l2_distance,
            matrix_op_note, marked_by, is_demo, session_id, verification_status)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?, ?)""",
        (
            student_id,
            target_date,
            now_dt.isoformat(),
            status,
            method,
            confidence,
            l2_distance,
            note,
            marked_by,
            session_id,
            verification_status,
        ),
    )
    return {
        "recorded": True,
        "already_marked": False,
        "status": status,
        "method": method,
        "verification_status": verification_status,
        "message": "Attendance recorded successfully.",
    }


def get_verification_outcomes_summary(conn: sqlite3.Connection) -> dict[str, Any]:
    """Aggregate GPS geofence & biometric verification outcomes for Admin Settings."""
    loc_verified = conn.execute(
        "SELECT COUNT(*) FROM recognition_logs WHERE geofence_status = 'verified'"
    ).fetchone()[0]
    outside_campus = conn.execute(
        "SELECT COUNT(*) FROM recognition_logs WHERE geofence_status = 'outside'"
    ).fetchone()[0]
    gps_inaccurate = conn.execute(
        "SELECT COUNT(*) FROM recognition_logs WHERE geofence_status IN ('inaccurate', 'stale', 'invalid')"
    ).fetchone()[0]
    face_failed = conn.execute(
        """SELECT COUNT(*) FROM recognition_logs
           WHERE matched = 0
             AND (geofence_status IS NULL OR geofence_status IN ('verified', 'disabled'))
             AND source IN ('student-portal', 'attendance-verify', 'webcam')"""
    ).fetchone()[0]
    attendance_recorded = conn.execute(
        "SELECT COUNT(*) FROM attendance_records WHERE is_demo = 0"
    ).fetchone()[0]

    recent_rows = conn.execute(
        """SELECT rl.id, rl.timestamp, rl.matched, rl.geofence_status, rl.failure_reason,
                  rl.source, s.roll_number, s.full_name
           FROM recognition_logs rl
           LEFT JOIN students s ON s.id = rl.student_id
           WHERE rl.geofence_status IS NOT NULL OR rl.source IN ('student-portal', 'attendance-verify')
           ORDER BY rl.id DESC LIMIT 12"""
    ).fetchall()

    recent = []
    for r in recent_rows:
        gs = r["geofence_status"]
        if r["matched"]:
            label = "Attendance successfully recorded"
            tone = "success"
        elif gs == "outside":
            label = "Outside campus"
            tone = "danger"
        elif gs in ("inaccurate", "stale", "invalid"):
            label = "GPS accuracy insufficient"
            tone = "warning"
        elif gs == "verified":
            label = "Face recognition failed"
            tone = "danger"
        else:
            label = r["failure_reason"] or "Face recognition failed"
            tone = "warning"
        recent.append(
            {
                "id": r["id"],
                "timestamp": r["timestamp"],
                "roll_number": r["roll_number"] or "—",
                "full_name": r["full_name"] or "Unknown",
                "outcome": label,
                "tone": tone,
                "geofence_status": gs,
            }
        )

    return {
        "counts": {
            "location_verified": int(loc_verified),
            "outside_campus": int(outside_campus),
            "gps_accuracy_insufficient": int(gps_inaccurate),
            "face_recognition_failed": int(face_failed),
            "attendance_recorded": int(attendance_recorded),
        },
        "recent": recent,
    }
