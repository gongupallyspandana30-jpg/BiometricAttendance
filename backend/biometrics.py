"""Genuine pretrained face detection, alignment, liveness & recognition engine.

Uses OpenCV Zoo ONNX models locally on CPU (no cloud calls, no mock fallbacks):
1. YuNet (face_detection_yunet_2023mar.onnx) — real-time face detection + 5 facial landmarks
2. SFace (face_recognition_sface_2021dec.onnx) — aligned 128-D deep face embedding extraction

If either model file is missing or OpenCV cannot load them, explicit exceptions are raised
so the API returns a genuine error (HTTP 503). There is NO simulation or random fallback.
"""
from __future__ import annotations

import base64
import io
import threading
import time
from typing import Any

import numpy as np
from PIL import Image, ImageOps, UnidentifiedImageError

try:
    import cv2
except ImportError:  # pragma: no cover - surfaced explicitly via model_status()
    cv2 = None  # type: ignore[assignment]

from backend.config import (
    DEFAULT_FACE_DETECT_SCORE,
    DEFAULT_L2_THRESHOLD,
    DEFAULT_SIMILARITY_THRESHOLD,
    EMBEDDING_DIM,
    RECOGNITION_MODEL_NAME,
    SFACE_MODEL_PATH,
    YUNET_MODEL_PATH,
)

# Thread lock because cv2.FaceDetectorYN.setInputSize mutates detector state.
_MODEL_LOCK = threading.Lock()
_DETECTOR = None
_RECOGNIZER = None
_LOAD_ERROR: str | None = None

MIN_IMAGE_WIDTH = 160
MIN_IMAGE_HEIGHT = 160
MIN_FACE_SIZE_PX = 64
ALLOWED_IMAGE_FORMATS = {"JPEG", "JPG", "PNG", "WEBP", "BMP"}


class BiometricModelUnavailableError(RuntimeError):
    """Raised when real OpenCV face detection/recognition models are unavailable."""


class FaceProcessingError(ValueError):
    """Raised with a structured status code when an image cannot be used for recognition."""

    def __init__(self, code: str, message: str, details: dict[str, Any] | None = None) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.details = details or {}


def get_model_status() -> dict[str, Any]:
    """Check whether OpenCV and both pretrained ONNX model files are ready."""
    cv2_ok = cv2 is not None
    yunet_ok = YUNET_MODEL_PATH.is_file() and YUNET_MODEL_PATH.stat().st_size > 10_000
    sface_ok = SFACE_MODEL_PATH.is_file() and SFACE_MODEL_PATH.stat().st_size > 1_000_000
    ready = cv2_ok and yunet_ok and sface_ok and (_LOAD_ERROR is None)
    reason = None
    if not cv2_ok:
        reason = "OpenCV (opencv-python) is not installed."
    elif not yunet_ok:
        reason = f"YuNet detector model missing at {YUNET_MODEL_PATH.name}."
    elif not sface_ok:
        reason = f"SFace recognition model missing at {SFACE_MODEL_PATH.name}."
    elif _LOAD_ERROR:
        reason = _LOAD_ERROR
    return {
        "ready": ready,
        "model_name": RECOGNITION_MODEL_NAME,
        "detector": "YuNet (face_detection_yunet_2023mar.onnx)" if yunet_ok else "MISSING",
        "recognizer": "SFace (face_recognition_sface_2021dec.onnx)" if sface_ok else "MISSING",
        "opencv_version": getattr(cv2, "__version__", None) if cv2_ok else None,
        "embedding_dim": EMBEDDING_DIM,
        "official_cosine_threshold": 0.363,
        "official_l2_threshold": 1.128,
        "error": reason,
    }


def _ensure_models_loaded():
    global _DETECTOR, _RECOGNIZER, _LOAD_ERROR
    if _DETECTOR is not None and _RECOGNIZER is not None:
        return _DETECTOR, _RECOGNIZER
    status = get_model_status()
    if not status["ready"] and status["error"] != _LOAD_ERROR:
        raise BiometricModelUnavailableError(status["error"] or "Face recognition models are unavailable.")
    if cv2 is None:
        raise BiometricModelUnavailableError("OpenCV (opencv-python) is not installed.")
    try:
        detector = cv2.FaceDetectorYN.create(
            str(YUNET_MODEL_PATH),
            "",
            (320, 320),
            DEFAULT_FACE_DETECT_SCORE,
            0.3,
            5000,
        )
        recognizer = cv2.FaceRecognizerSF.create(str(SFACE_MODEL_PATH), "")
        _DETECTOR = detector
        _RECOGNIZER = recognizer
        _LOAD_ERROR = None
        return _DETECTOR, _RECOGNIZER
    except Exception as exc:
        _LOAD_ERROR = f"Failed to initialize OpenCV DNN face models: {exc}"
        raise BiometricModelUnavailableError(_LOAD_ERROR) from exc


def decode_image_b64(data_url: str) -> tuple[np.ndarray, Image.Image, str]:
    """Decode and strictly validate a base64 image payload into BGR ndarray + PIL Image."""
    if not data_url or not isinstance(data_url, str):
        raise FaceProcessingError("invalid_image", "Empty or invalid image payload.")
    b64 = data_url
    if "," in data_url and data_url.startswith("data:"):
        header, b64 = data_url.split(",", 1)
        if not header.lower().startswith("data:image/"):
            raise FaceProcessingError("invalid_file_type", "Only valid image files (JPEG, PNG, WEBP, BMP) are accepted.")
    try:
        raw = base64.b64decode(b64, validate=False)
    except Exception as exc:
        raise FaceProcessingError("invalid_image", "Image data could not be decoded.") from exc

    if len(raw) < 256:
        raise FaceProcessingError("invalid_image", "Image file is empty or too small.")

    try:
        pil_img = Image.open(io.BytesIO(raw))
        pil_img.load()
    except (UnidentifiedImageError, OSError) as exc:
        raise FaceProcessingError("invalid_file_type", "Uploaded file is not a valid readable image.") from exc

    fmt = (pil_img.format or "").upper()
    if fmt and fmt not in ALLOWED_IMAGE_FORMATS:
        raise FaceProcessingError(
            "invalid_file_type",
            f"Unsupported image format '{fmt}'. Please use JPEG, PNG, WEBP, or BMP.",
        )

    pil_img = ImageOps.exif_transpose(pil_img).convert("RGB")
    w, h = pil_img.size
    if w < MIN_IMAGE_WIDTH or h < MIN_IMAGE_HEIGHT:
        raise FaceProcessingError(
            "low_resolution",
            f"Image resolution ({w}×{h}) is too low. Minimum required is {MIN_IMAGE_WIDTH}×{MIN_IMAGE_HEIGHT} px.",
            {"width": w, "height": h},
        )
    # Cap huge phone photos to prevent OOM spikes on constrained cloud containers (512 MB RAM).
    if max(w, h) > 1280:
        pil_img.thumbnail((1280, 1280), Image.Resampling.LANCZOS)

    rgb = np.asarray(pil_img, dtype=np.uint8)
    bgr = rgb[:, :, ::-1].copy()
    return bgr, pil_img, fmt or "IMAGE"


def _resize_for_detection(bgr: np.ndarray, max_dim: int = 960) -> tuple[np.ndarray, float]:
    h, w = bgr.shape[:2]
    largest = max(h, w)
    if largest <= max_dim:
        return bgr, 1.0
    scale = max_dim / float(largest)
    new_w = max(1, int(round(w * scale)))
    new_h = max(1, int(round(h * scale)))
    resized = cv2.resize(bgr, (new_w, new_h), interpolation=cv2.INTER_AREA)
    return resized, scale


def _parse_face_row(row: np.ndarray, scale: float) -> dict[str, Any]:
    inv = 1.0 / scale
    x, y, w, h = [float(v * inv) for v in row[:4]]
    lm = []
    for i in range(5):
        lx = float(row[4 + i * 2] * inv)
        ly = float(row[4 + i * 2 + 1] * inv)
        lm.append([round(lx, 1), round(ly, 1)])
    score = float(row[14])
    return {
        "bbox": [round(x, 1), round(y, 1), round(w, 1), round(h, 1)],
        "landmarks": lm,
        "score": round(score, 4),
    }


def detect_faces_raw(bgr: np.ndarray, score_threshold: float = DEFAULT_FACE_DETECT_SCORE) -> tuple[list[dict[str, Any]], np.ndarray]:
    """Run YuNet face detection and return parsed face dicts + raw YuNet rows in original image coordinates."""
    with _MODEL_LOCK:
        detector, _ = _ensure_models_loaded()
        det_img, scale = _resize_for_detection(bgr, max_dim=960)
        dh, dw = det_img.shape[:2]
        detector.setScoreThreshold(float(score_threshold))
        detector.setInputSize((dw, dh))
        _, faces = detector.detect(det_img)

    if faces is None or len(faces) == 0:
        return [], np.zeros((0, 15), dtype=np.float32)

    # Convert coordinates back to original image dimensions
    raw_rows = faces.astype(np.float32).copy()
    if scale != 1.0:
        inv = 1.0 / scale
        raw_rows[:, :14] *= inv

    # Clamp score sort descending so largest/highest-confidence face is first
    order = np.argsort(-raw_rows[:, 14])
    raw_rows = raw_rows[order]
    parsed = [_parse_face_row(raw_rows[i], 1.0) for i in range(len(raw_rows))]
    return parsed, raw_rows


def detect_faces_b64(data_url: str, score_threshold: float = DEFAULT_FACE_DETECT_SCORE) -> dict[str, Any]:
    """Lightweight real-time face detection endpoint helper for webcam bounding-box overlay."""
    t0 = time.perf_counter()
    bgr, _, _ = decode_image_b64(data_url)
    h, w = bgr.shape[:2]
    parsed, _ = detect_faces_raw(bgr, score_threshold=score_threshold)
    return {
        "image_width": w,
        "image_height": h,
        "face_count": len(parsed),
        "faces": parsed,
        "calc_time_ms": round((time.perf_counter() - t0) * 1000.0, 2),
    }


def _crop_face_region(bgr: np.ndarray, bbox: list[float], pad_ratio: float = 0.22) -> np.ndarray:
    img_h, img_w = bgr.shape[:2]
    x, y, w, h = bbox
    pad_x = w * pad_ratio
    pad_y = h * pad_ratio
    x1 = max(0, int(round(x - pad_x)))
    y1 = max(0, int(round(y - pad_y)))
    x2 = min(img_w, int(round(x + w + pad_x)))
    y2 = min(img_h, int(round(y + h + pad_y)))
    if x2 <= x1 or y2 <= y1:
        return bgr
    return bgr[y1:y2, x1:x2]


def analyze_face_quality(bgr: np.ndarray, bbox: list[float]) -> dict[str, Any]:
    """Validate real face crop quality: face size, framing, lighting, contrast, sharpness."""
    img_h, img_w = bgr.shape[:2]
    x, y, w, h = bbox
    face_crop = _crop_face_region(bgr, bbox, pad_ratio=0.08)
    gray = cv2.cvtColor(face_crop, cv2.COLOR_BGR2GRAY).astype(np.float64)

    brightness = float(np.mean(gray))
    contrast = float(np.std(gray))
    sharpness = float(cv2.Laplacian(gray.astype(np.uint8), cv2.CV_64F).var())

    issues: list[str] = []
    if w < MIN_FACE_SIZE_PX or h < MIN_FACE_SIZE_PX:
        issues.append(f"Face is too small ({int(w)}×{int(h)} px). Move closer to the camera.")
    if x < -w * 0.15 or y < -h * 0.15 or (x + w) > img_w * 1.15 or (y + h) > img_h * 1.15:
        issues.append("Face is partially cut off — center your face in the frame.")
    if brightness < 38:
        issues.append("Face is too dark — improve lighting.")
    elif brightness > 230:
        issues.append("Face is overexposed — reduce direct glare.")
    if contrast < 17:
        issues.append("Low facial contrast detected.")
    if sharpness < 24:
        issues.append("Face image is blurry — hold still and refocus.")

    b_score = max(0.0, 1.0 - abs(brightness - 128.0) / 128.0)
    c_score = min(1.0, contrast / 55.0)
    s_score = min(1.0, sharpness / 180.0)
    sz_score = min(1.0, min(w, h) / 160.0)
    quality_score = round(float(100.0 * (0.25 * b_score + 0.20 * c_score + 0.30 * s_score + 0.25 * sz_score)), 1)

    return {
        "face_width_px": int(round(w)),
        "face_height_px": int(round(h)),
        "brightness": round(brightness, 2),
        "contrast": round(contrast, 2),
        "sharpness": round(sharpness, 2),
        "quality_score": quality_score,
        "acceptable": len(issues) == 0,
        "issues": issues,
    }


def make_face_thumbnail_b64(bgr: np.ndarray, bbox: list[float], size: int = 160) -> str:
    """Create a real JPEG thumbnail cropped around the detected face."""
    crop_bgr = _crop_face_region(bgr, bbox, pad_ratio=0.35)
    crop_rgb = crop_bgr[:, :, ::-1]
    img = Image.fromarray(crop_rgb, mode="RGB")
    thumb = ImageOps.fit(img, (size, size), method=Image.Resampling.LANCZOS)
    buf = io.BytesIO()
    thumb.save(buf, format="JPEG", quality=85)
    return "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode("ascii")


def analyze_passive_spoof_signals(bgr: np.ndarray, bbox: list[float]) -> dict[str, Any]:
    """Heuristic passive anti-spoof indicators (screen glare / flatness / moiré spectrum).

    Note: Software RGB heuristics are NOT a replacement for dedicated IR/3D depth hardware,
    so they are combined with live multi-frame motion checks for webcam attendance.
    """
    crop_bgr = _crop_face_region(bgr, bbox, pad_ratio=0.05)
    resized = cv2.resize(crop_bgr, (128, 128), interpolation=cv2.INTER_AREA)
    hsv = cv2.cvtColor(resized, cv2.COLOR_BGR2HSV)
    ycrcb = cv2.cvtColor(resized, cv2.COLOR_BGR2YCrCb)
    gray = cv2.cvtColor(resized, cv2.COLOR_BGR2GRAY).astype(np.float64)

    # High-frequency FFT ratio detects strong screen pixel grids / moiré patterns
    fft = np.fft.fftshift(np.fft.fft2(gray - np.mean(gray)))
    mag = np.abs(fft)
    yy, xx = np.ogrid[:128, :128]
    dist = np.sqrt((xx - 64) ** 2 + (yy - 64) ** 2)
    high_energy = float(np.mean(mag[dist > 36]))
    mid_energy = float(np.mean(mag[(dist > 8) & (dist <= 36)])) + 1e-6
    hf_ratio = high_energy / mid_energy

    # Specular glare fraction (screen/glossy photo reflections)
    glare_ratio = float(np.mean(hsv[:, :, 2] >= 252))
    # Color richness in Cr/Cb (printed/washed-out screens often have collapsed chroma variance)
    chroma_std = float(np.std(ycrcb[:, :, 1]) + np.std(ycrcb[:, :, 2])) / 2.0

    flags: list[str] = []
    if hf_ratio > 0.42:
        flags.append("Unusual high-frequency pattern (possible screen moiré).")
    if glare_ratio > 0.14:
        flags.append("Excessive specular glare detected (possible glossy photo/screen).")
    if chroma_std < 3.0:
        flags.append("Very low skin color variance (possible grayscale print).")

    return {
        "passed": len(flags) == 0,
        "hf_ratio": round(hf_ratio, 3),
        "glare_ratio": round(glare_ratio, 3),
        "chroma_std": round(chroma_std, 2),
        "flags": flags,
    }


def verify_multi_frame_liveness(frames_info: list[dict[str, Any]]) -> dict[str, Any]:
    """Compare a short live webcam burst (2+ frames) to detect frozen/static replay attacks."""
    if len(frames_info) < 2:
        return {
            "checked": False,
            "passed": False,
            "reason": "Multi-frame live capture required for liveness verification.",
        }

    embs = [np.asarray(f["embedding"], dtype=np.float64) for f in frames_info]
    sims = [float(np.dot(embs[0], e)) for e in embs[1:]]
    min_sim = min(sims)

    # Landmark movement (in normalized pixels relative to face size)
    l_first = np.asarray(frames_info[0]["face"]["landmarks"], dtype=np.float64)
    face_scale = max(1.0, float(frames_info[0]["face"]["bbox"][2]))
    max_lm_shift = 0.0
    max_pixel_diff = 0.0
    for f in frames_info[1:]:
        l_cur = np.asarray(f["face"]["landmarks"], dtype=np.float64)
        shift = float(np.mean(np.linalg.norm(l_cur - l_first, axis=1))) / face_scale
        max_lm_shift = max(max_lm_shift, shift)
        p0 = np.asarray(frames_info[0]["gray_norm"], dtype=np.float64)
        p1 = np.asarray(f["gray_norm"], dtype=np.float64)
        pdiff = float(np.mean(np.abs(p1 - p0)))
        max_pixel_diff = max(max_pixel_diff, pdiff)

    same_subject = min_sim >= 0.45
    # A completely frozen image/virtual frame has ~0 pixel diff and ~0 landmark shift
    has_live_signal = (max_pixel_diff >= 1.2) or (max_lm_shift >= 0.004)
    passive_ok = any(f["passive_spoof"]["passed"] for f in frames_info)

    reasons: list[str] = []
    if not same_subject:
        reasons.append("Different face detected across live capture frames.")
    if not has_live_signal:
        reasons.append("Frames appear completely static — possible photo/screen replay attack.")
    if not passive_ok:
        reasons.extend(frames_info[0]["passive_spoof"]["flags"])

    passed = same_subject and has_live_signal and passive_ok
    return {
        "checked": True,
        "frames_analyzed": len(frames_info),
        "same_subject_min_sim": round(min_sim, 4),
        "landmark_shift_ratio": round(max_lm_shift, 4),
        "pixel_delta": round(max_pixel_diff, 2),
        "passive_ok": passive_ok,
        "passed": passed,
        "reason": "Live multi-frame checks passed." if passed else "; ".join(reasons),
    }


def process_face_image(
    data_url: str,
    require_single_face: bool = True,
    enforce_quality: bool = True,
    score_threshold: float = DEFAULT_FACE_DETECT_SCORE,
) -> dict[str, Any]:
    """Decode image, detect real face via YuNet, align via 5 landmarks, extract SFace 128-D embedding."""
    t0 = time.perf_counter()
    bgr, _, img_format = decode_image_b64(data_url)
    img_h, img_w = bgr.shape[:2]

    parsed_faces, raw_rows = detect_faces_raw(bgr, score_threshold=score_threshold)
    if len(parsed_faces) == 0:
        raise FaceProcessingError(
            "no_face",
            "No face detected. Ensure your face is clearly visible, centered, and well-lit.",
            {"face_count": 0, "image_width": img_w, "image_height": img_h},
        )
    if require_single_face and len(parsed_faces) > 1:
        raise FaceProcessingError(
            "multiple_faces",
            f"Multiple faces detected ({len(parsed_faces)}). Please ensure only one person is in frame.",
            {"face_count": len(parsed_faces), "faces": parsed_faces, "image_width": img_w, "image_height": img_h},
        )

    face = parsed_faces[0]
    raw_row = raw_rows[0]
    quality = analyze_face_quality(bgr, face["bbox"])
    if enforce_quality and not quality["acceptable"]:
        raise FaceProcessingError(
            "poor_quality",
            "Image quality check failed: " + " ".join(quality["issues"]),
            {"quality": quality, "face": face, "image_width": img_w, "image_height": img_h},
        )

    with _MODEL_LOCK:
        _, recognizer = _ensure_models_loaded()
        aligned = recognizer.alignCrop(bgr, raw_row)
        feat = recognizer.feature(aligned)

    emb = np.asarray(feat, dtype=np.float64).reshape(-1)
    if emb.shape[0] != EMBEDDING_DIM:
        raise BiometricModelUnavailableError(
            f"Unexpected SFace embedding dimension {emb.shape[0]} (expected {EMBEDDING_DIM})."
        )
    norm = float(np.linalg.norm(emb))
    if norm < 1e-8 or not np.isfinite(norm):
        raise FaceProcessingError("extraction_failed", "Failed to extract a valid facial embedding.")
    emb = emb / norm

    # Aligned grayscale matrix (for optional compact profile preview & liveness pixel diff)
    aligned_gray = cv2.cvtColor(aligned, cv2.COLOR_BGR2GRAY)
    preview_16 = cv2.resize(aligned_gray, (16, 16), interpolation=cv2.INTER_AREA).astype(np.int32).tolist()
    matrix_8 = cv2.resize(aligned_gray, (8, 8), interpolation=cv2.INTER_AREA).astype(np.int32).tolist()
    gray_norm = cv2.resize(aligned_gray, (64, 64), interpolation=cv2.INTER_AREA).astype(np.float32)

    passive_spoof = analyze_passive_spoof_signals(bgr, face["bbox"])
    thumb_b64 = make_face_thumbnail_b64(bgr, face["bbox"])
    elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)

    return {
        "model_name": RECOGNITION_MODEL_NAME,
        "image_format": img_format,
        "image_width": img_w,
        "image_height": img_h,
        "face_count": len(parsed_faces),
        "face": face,
        "quality": quality,
        "passive_spoof": passive_spoof,
        "embedding": emb.tolist(),
        "embedding_dim": int(emb.shape[0]),
        "embedding_norm": round(float(np.linalg.norm(emb)), 6),
        "preview_16x16": preview_16,
        "matrix_8x8": matrix_8,
        "gray_norm": gray_norm,
        "thumbnail_b64": thumb_b64,
        "processing_ms": elapsed_ms,
        "pixel_shape": list(aligned_gray.shape),
        "pixel_matrix_stats": {
            "min": int(np.min(aligned_gray)),
            "max": int(np.max(aligned_gray)),
            "mean": round(float(np.mean(aligned_gray)), 2),
            "std": round(float(np.std(aligned_gray)), 2),
            "frobenius_norm": round(float(np.linalg.norm(aligned_gray.astype(np.float64), "fro")), 2),
            "rank": int(np.linalg.matrix_rank(aligned_gray.astype(np.float64))),
        },
    }


def fuse_embeddings(embeddings: list[list[float]]) -> np.ndarray:
    """Average multiple enrollment sample embeddings and L2-normalize into a master template."""
    arr = np.asarray(embeddings, dtype=np.float64)
    mean_vec = np.mean(arr, axis=0)
    norm = float(np.linalg.norm(mean_vec))
    if norm > 1e-8:
        mean_vec = mean_vec / norm
    return mean_vec


def match_embedding(
    query: np.ndarray,
    gallery_students: list[dict[str, Any]],
    gallery_matrix: np.ndarray,
    threshold: float = DEFAULT_SIMILARITY_THRESHOLD,
    l2_threshold: float = DEFAULT_L2_THRESHOLD,
    ridge_lambda: float = 0.15,
) -> dict[str, Any]:
    """Compare query embedding q against enrolled SFace template matrix E using cosine & L2 distance.

    When multiple templates belong to the same student (multi-angle enrollment + fused centroid),
    each student's score is the best (maximum) cosine similarity across their stored templates.
    """
    t0 = time.perf_counter()
    q = np.asarray(query, dtype=np.float64)
    q_norm = float(np.linalg.norm(q))
    if q_norm > 1e-8:
        q = q / q_norm
        q_norm = float(np.linalg.norm(q))

    n_templates = len(gallery_students)
    if n_templates == 0 or gallery_matrix.size == 0:
        return {
            "matched": False,
            "reason": "No enrolled SFace face templates found in the database. Enroll students first.",
            "calc_time_ms": round((time.perf_counter() - t0) * 1000.0, 3),
            "query_norm": round(q_norm, 6),
            "matrix_shape": [0, int(q.shape[0])],
            "threshold_used": threshold,
            "l2_threshold_used": l2_threshold,
            "candidates": [],
        }

    # Matrix-vector cosine similarity s = E q  and Euclidean distance d_i = ||e_i - q||_2
    scores = gallery_matrix @ q
    diffs = gallery_matrix - q[np.newaxis, :]
    distances = np.linalg.norm(diffs, axis=1)
    angles = np.degrees(np.arccos(np.clip(scores, -1.0, 1.0)))

    # Aggregate to unique students (keep best template per student)
    per_student: dict[int, dict[str, Any]] = {}
    for i in range(n_templates):
        st = gallery_students[i]
        sid = int(st["id"])
        sc = float(scores[i])
        dist = float(distances[i])
        ang = float(angles[i])
        existing = per_student.get(sid)
        if existing is None or sc > existing["similarity"]:
            per_student[sid] = {
                "student": st,
                "student_id": sid,
                "roll_number": st["roll_number"],
                "full_name": st["full_name"],
                "department": st["department"],
                "similarity": sc,
                "l2_distance": dist,
                "angle_deg": ang,
            }

    ranked = sorted(per_student.values(), key=lambda x: -x["similarity"])
    best = ranked[0]
    best_score = best["similarity"]
    best_l2 = best["l2_distance"]

    # Verified only if BOTH cosine similarity >= threshold AND L2 distance <= l2_threshold
    matched = (best_score >= threshold) and (best_l2 <= l2_threshold)
    # Require a minimal margin if multiple students are enrolled and score is borderline
    ambiguous = False
    if matched and len(ranked) > 1:
        runner_up = ranked[1]["similarity"]
        if (best_score - runner_up) < 0.04 and best_score < (threshold + 0.08):
            matched = False
            ambiguous = True

    top_candidates = []
    for item in ranked[:5]:
        # Scale display percentage cleanly from raw cosine similarity [-1,1] -> [0,100] (never faked!)
        top_candidates.append(
            {
                "student_id": item["student_id"],
                "roll_number": item["roll_number"],
                "full_name": item["full_name"],
                "department": item["department"],
                "similarity": round(item["similarity"], 5),
                "confidence_pct": round(max(0.0, min(100.0, item["similarity"] * 100.0)), 2),
                "l2_distance": round(item["l2_distance"], 5),
                "angle_deg": round(item["angle_deg"], 2),
                "passed_threshold": bool(item["similarity"] >= threshold and item["l2_distance"] <= l2_threshold),
            }
        )

    calc_ms = (time.perf_counter() - t0) * 1000.0
    best_student = best["student"] if matched else None

    if matched:
        reason = "Face verified against enrolled biometric template."
    elif ambiguous:
        reason = "Ambiguous match between two enrolled students — please rescan clearly."
    else:
        reason = "UNKNOWN FACE — similarity below configured verification threshold."

    return {
        "matched": matched,
        "status": "verified" if matched else ("ambiguous" if ambiguous else "unknown_face"),
        "reason": reason,
        "student": best_student,
        "best_match_candidate": top_candidates[0],
        "confidence_pct": round(max(0.0, min(100.0, best_score * 100.0)), 2),
        "similarity": round(best_score, 5),
        "l2_distance": round(best_l2, 5),
        "angle_deg": round(best["angle_deg"], 2),
        "threshold_used": threshold,
        "l2_threshold_used": l2_threshold,
        "model_name": RECOGNITION_MODEL_NAME,
        "templates_compared": n_templates,
        "students_compared": len(ranked),
        "query_norm": round(q_norm, 6),
        "query_sample": [round(float(x), 4) for x in q[:16]],
        "matrix_shape": [int(gallery_matrix.shape[0]), int(gallery_matrix.shape[1])],
        "calc_time_ms": round(calc_ms, 3),
        "candidates": top_candidates,
        "equation": f"cosine s = E({n_templates}×{gallery_matrix.shape[1]}) · q → max(s) = {best_score:.4f}, L2 = {best_l2:.4f}",
    }
