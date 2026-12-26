"""Face Recognition Service — Real OpenCV YuNet + SFace verification for authenticated students."""
from __future__ import annotations

import json
import sqlite3
from datetime import datetime
from typing import Any

import numpy as np

from backend.biometrics import (
    BiometricModelUnavailableError,
    FaceProcessingError,
    fuse_embeddings,
    get_model_status,
    match_embedding,
    process_face_image,
    verify_multi_frame_liveness,
)
from backend.config import (
    DEFAULT_L2_THRESHOLD,
    DEFAULT_SIMILARITY_THRESHOLD,
    RECOGNITION_MODEL_NAME,
)


def load_student_templates(
    conn: sqlite3.Connection,
    student_id: int,
) -> tuple[list[dict[str, Any]], np.ndarray]:
    """Load real SFace biometric templates strictly for the authenticated student."""
    rows = conn.execute(
        """SELECT s.id, s.roll_number, s.full_name, s.department, s.course,
                  s.academic_year, s.section, s.thumbnail_b64, s.consent_given, s.alt_attendance_opt_in,
                  bt.embedding_json, bt.quality_score
           FROM students s
           JOIN biometric_templates bt ON bt.student_id = s.id
           WHERE s.id = ? AND bt.model_name = ?""",
        (student_id, RECOGNITION_MODEL_NAME),
    ).fetchall()
    students: list[dict[str, Any]] = []
    vecs: list[np.ndarray] = []
    for r in rows:
        vec = np.asarray(json.loads(r["embedding_json"]), dtype=np.float64)
        norm = float(np.linalg.norm(vec))
        if norm > 1e-8:
            vecs.append(vec / norm)
            students.append(dict(r))
    if not vecs:
        return [], np.zeros((0, 128), dtype=np.float64)
    return students, np.vstack(vecs)


def verify_student_face_frames(
    conn: sqlite3.Connection,
    *,
    student_id: int,
    raw_frames: list[str],
    settings: dict[str, Any],
) -> dict[str, Any]:
    """Run real YuNet detection, SFace embedding extraction, liveness check, and template matching.

    Returns a structured dict containing `ok: bool`, optional `error_status` / `error_code` /
    `error_message` on hard errors, or `result` with genuine cosine similarity, L2 distance,
    liveness outcome, and `matched`.
    """
    ms = get_model_status()
    if not ms["ready"]:
        return {
            "ok": False,
            "error_status": 503,
            "error_code": "model_unavailable",
            "error_message": ms["error"] or "Face recognition model is unavailable.",
        }

    own_students, own_matrix = load_student_templates(conn, student_id)
    if not own_students:
        return {
            "ok": False,
            "error_status": 404,
            "error_code": "no_templates",
            "error_message": "No enrolled SFace face templates found. Complete 'My Face Enrollment' first.",
        }

    try:
        processed_frames = [
            process_face_image(frame_b64, require_single_face=True, enforce_quality=True)
            for frame_b64 in raw_frames[:4]
        ]
    except BiometricModelUnavailableError as exc:
        return {
            "ok": False,
            "error_status": 503,
            "error_code": "model_unavailable",
            "error_message": str(exc),
        }
    except FaceProcessingError as exc:
        return {
            "ok": False,
            "error_status": 422,
            "error_code": exc.code,
            "error_message": exc.message,
            "details": exc.details,
        }

    threshold = float(settings.get("similarity_threshold", DEFAULT_SIMILARITY_THRESHOLD))
    l2_threshold = float(settings.get("l2_threshold", DEFAULT_L2_THRESHOLD))
    liveness_enabled = bool(settings.get("liveness_check_enabled", True))

    primary = processed_frames[0]
    if liveness_enabled:
        liveness = (
            verify_multi_frame_liveness(processed_frames)
            if len(processed_frames) >= 2
            else {
                "checked": False,
                "passed": False,
                "reason": "Multi-frame live webcam burst required for liveness check.",
            }
        )
    else:
        liveness = {"checked": False, "passed": True, "reason": "Liveness check disabled in settings."}

    query_vec = (
        fuse_embeddings([f["embedding"] for f in processed_frames])
        if len(processed_frames) > 1
        else np.asarray(primary["embedding"], dtype=np.float64)
    )
    result = match_embedding(query_vec, own_students, own_matrix, threshold=threshold, l2_threshold=l2_threshold)
    result["source"] = "webcam"
    result["liveness"] = liveness
    result["quality"] = primary["quality"]
    result["processing_ms"] = round(sum(f["processing_ms"] for f in processed_frames), 2)
    result["frames_analyzed"] = len(processed_frames)
    result["timestamp"] = datetime.now().isoformat()

    if result["matched"] and liveness_enabled and not liveness["passed"]:
        result["matched"] = False
        result["status"] = "liveness_failed"
        result["reason"] = f"Face verification failed: {liveness['reason']}"
        result["student"] = None
    elif not result["matched"]:
        result["reason"] = "Face verification failed."

    return {"ok": True, "result": result, "liveness": liveness, "threshold": threshold}
