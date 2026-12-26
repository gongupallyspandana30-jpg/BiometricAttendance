"""Application configuration and constants for FACE MATRIX."""
import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = Path(os.getenv("FACE_MATRIX_DATA_DIR", str(BASE_DIR / "data")))
MODELS_DIR = BASE_DIR / "models"
FRONTEND_DIR = BASE_DIR / "frontend"
DB_PATH = Path(os.getenv("FACE_MATRIX_DB_PATH", str(DATA_DIR / "face_matrix.db")))

# Optional PostgreSQL connection string (e.g., Neon / Supabase / Render Postgres).
# When unset, FACE MATRIX uses local SQLite at DB_PATH.
_raw_db_url = os.getenv("DATABASE_URL", "").strip()
if _raw_db_url.startswith("postgres://"):
    _raw_db_url = "postgresql://" + _raw_db_url[len("postgres://"):]
DATABASE_URL = _raw_db_url
IS_POSTGRES = bool(DATABASE_URL and DATABASE_URL.startswith("postgresql://"))

APP_ENV = os.getenv("FACE_MATRIX_ENV", "development").strip().lower()
IS_PRODUCTION = APP_ENV == "production"


def get_allowed_origins() -> list[str]:
    """Read allowed CORS origins from ALLOWED_ORIGINS env var (comma-separated)."""
    raw = os.getenv("ALLOWED_ORIGINS", "").strip()
    if raw:
        return [o.strip() for o in raw.split(",") if o.strip()]
    return ["http://127.0.0.1:8000", "http://localhost:8000"]

YUNET_MODEL_PATH = MODELS_DIR / "face_detection_yunet_2023mar.onnx"
SFACE_MODEL_PATH = MODELS_DIR / "face_recognition_sface_2021dec.onnx"
RECOGNITION_MODEL_NAME = "sface_2021dec"

APP_NAME = "FACE MATRIX"
APP_TAGLINE = "INTELLIGENCE BEHIND EVERY IDENTITY."
APP_VERSION = "3.0.0"

EMBEDDING_DIM = 128
# OpenCV SFace official cosine threshold is 0.363 (L2: 1.128).
# 0.42 reduces false accepts for real-world webcam attendance.
DEFAULT_SIMILARITY_THRESHOLD = 0.42
DEFAULT_L2_THRESHOLD = 1.077
DEFAULT_FACE_DETECT_SCORE = 0.72
DEFAULT_MIN_SAMPLES_ENROLLMENT = 3

SESSION_TTL_HOURS = 12
REMEMBER_ME_TTL_DAYS = 14
PBKDF2_ITERATIONS = 180_000

DEPARTMENTS = [
    "Computer Science & Engineering",
    "Artificial Intelligence & Data Science",
    "Electronics & Communication",
    "Information Technology",
    "Mechanical Engineering",
    "Civil Engineering",
]

DEPT_SHORT = {
    "Computer Science & Engineering": "CSE",
    "Artificial Intelligence & Data Science": "AI & DS",
    "Electronics & Communication": "ECE",
    "Information Technology": "IT",
    "Mechanical Engineering": "MECH",
    "Civil Engineering": "CIVIL",
}

DEFAULT_SETTINGS = {
    "similarity_threshold": DEFAULT_SIMILARITY_THRESHOLD,
    "l2_threshold": DEFAULT_L2_THRESHOLD,
    "embedding_dim": EMBEDDING_DIM,
    "min_samples_enrollment": DEFAULT_MIN_SAMPLES_ENROLLMENT,
    "preferred_camera_id": "",
    "recognition_timeout_sec": 15,
    "auto_mark_attendance": True,
    "allow_upload_attendance": False,
    "require_enrollment_approval": False,
    "enforce_late_cutoff": False,
    "late_cutoff_time": "09:20",
    "duplicate_cooldown_minutes": 15,
    "allow_alternative_attendance": True,
    "retention_days": 365,
    "institution_name": "National Institute of Technology & AI",
    "academic_year": "2026-27",
    "semester": "Odd Semester",
    "departments": list(DEPARTMENTS),
    "liveness_check_enabled": True,
    # Fixed Campus GPS Geofencing Reference (only administrators can update via Settings)
    "require_geofence": True,
    "campus_latitude": 17.53974595771374,
    "campus_longitude": 78.91668390161175,
    "geofence_radius_m": 100,
    "max_gps_accuracy_m": 50,
    "location_timeout_sec": 15,
    "location_max_age_sec": 60,
    "location_challenge_ttl_sec": 120,
}

FIXED_CAMPUS_LATITUDE = 17.53974595771374
FIXED_CAMPUS_LONGITUDE = 78.91668390161175
DEFAULT_GEOFENCE_RADIUS_M = 100.0
DEFAULT_MAX_GPS_ACCURACY_M = 50.0
DEFAULT_LOCATION_TIMEOUT_SEC = 15
DEFAULT_LOCATION_MAX_AGE_SEC = 60
DEFAULT_CHALLENGE_TTL_SEC = 120


def get_wifi_env_config() -> dict:
    """Load campus College Wi-Fi (RADIUS / NAC Gateway) configuration strictly from server env vars.

    Secrets are never stored in browser-readable settings or exposed in any frontend API response.
    """
    ssids_raw = os.getenv("FACE_MATRIX_WIFI_ALLOWED_SSIDS", "")
    nas_raw = os.getenv("FACE_MATRIX_WIFI_ALLOWED_NAS_IPS", "")
    return {
        "wifi_mode": os.getenv("FACE_MATRIX_WIFI_MODE", "disabled").strip().lower(),
        "wifi_gateway_url": os.getenv("FACE_MATRIX_WIFI_GATEWAY_URL", "").strip(),
        "wifi_gateway_token": os.getenv("FACE_MATRIX_WIFI_GATEWAY_TOKEN", "").strip(),
        "wifi_webhook_secret": os.getenv("FACE_MATRIX_WIFI_WEBHOOK_SECRET", "").strip(),
        "wifi_allowed_ssids": [x.strip() for x in ssids_raw.split(",") if x.strip()],
        "wifi_allowed_nas_ips": [x.strip() for x in nas_raw.split(",") if x.strip()],
        "wifi_timeout_sec": int(os.getenv("FACE_MATRIX_WIFI_TIMEOUT_SEC", "6") or "6"),
        "wifi_trust_proxy_ip": os.getenv("FACE_MATRIX_WIFI_TRUST_PROXY_IP", "false").strip().lower() in ("1", "true", "yes"),
    }
