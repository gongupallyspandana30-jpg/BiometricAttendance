"""GPS Geofencing Service — Fixed Campus Reference, Haversine, Challenges & Rate Limiting.

Key guarantees:
- Fixed college coordinates live in the `campus` table (id = 1) and are NEVER modified by
  student verification requests. Only authenticated Administrators can update them.
- Raw student latitude/longitude are evaluated strictly in memory and are NEVER persisted
  as location history.
- Location readings must include valid coordinates, acceptable GPS accuracy, and a recent
  timestamp. Passing checks issue a short-lived, single-use challenge token bound to the
  authenticated student's ID.
- Note on browser GPS: Client-side Geolocation cannot guarantee immunity against OS-level
  mock-location apps or DevTools overrides. Server-side Haversine validation, freshness
  checks, single-use challenges, and rate limiting raise the bar against casual abuse.
"""
from __future__ import annotations

import json
import math
import secrets
import sqlite3
import threading
import time
from collections import defaultdict, deque
from datetime import datetime, timedelta, timezone
from typing import Any

from backend.config import (
    DEFAULT_CHALLENGE_TTL_SEC,
    DEFAULT_GEOFENCE_RADIUS_M,
    DEFAULT_LOCATION_MAX_AGE_SEC,
    DEFAULT_LOCATION_TIMEOUT_SEC,
    DEFAULT_MAX_GPS_ACCURACY_M,
    DEFAULT_SETTINGS,
    FIXED_CAMPUS_LATITUDE,
    FIXED_CAMPUS_LONGITUDE,
)
from backend.security import hash_token, utc_now_iso

EARTH_RADIUS_M = 6_371_000.0

_rate_lock = threading.Lock()
_rate_buckets: dict[str, deque[float]] = defaultdict(deque)


def check_rate_limit(bucket_key: str, max_calls: int = 20, window_sec: int = 60) -> bool:
    """Return True if the call is allowed under the sliding-window rate limit."""
    now = time.monotonic()
    cutoff = now - window_sec
    with _rate_lock:
        dq = _rate_buckets[bucket_key]
        while dq and dq[0] < cutoff:
            dq.popleft()
        if len(dq) >= max_calls:
            return False
        dq.append(now)
        return True


def haversine_distance_m(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Compute great-circle distance in metres between two WGS-84 coordinates."""
    phi1 = math.radians(lat1)
    phi2 = math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlambda = math.radians(lon2 - lon1)
    a = (
        math.sin(dphi / 2.0) ** 2
        + math.cos(phi1) * math.cos(phi2) * math.sin(dlambda / 2.0) ** 2
    )
    c = 2.0 * math.atan2(math.sqrt(a), math.sqrt(max(0.0, 1.0 - a)))
    return EARTH_RADIUS_M * c


def _is_finite_number(val: Any) -> bool:
    if val is None or isinstance(val, bool):
        return False
    try:
        return math.isfinite(float(val))
    except (ValueError, TypeError):
        return False


def get_campus_config(conn: sqlite3.Connection, include_coords: bool = True) -> dict[str, Any]:
    """Read the authoritative fixed campus configuration from the `campus` table."""
    row = conn.execute("SELECT * FROM campus WHERE id = 1").fetchone()
    if row:
        cfg = {
            "id": int(row["id"]),
            "campus_name": row["campus_name"],
            "latitude": float(row["latitude"]),
            "longitude": float(row["longitude"]),
            "radius_meters": float(row["radius_meters"]),
            "max_gps_accuracy": float(row["max_gps_accuracy"]),
            "location_timeout_sec": int(row["location_timeout_sec"]),
            "require_geofence": bool(row["require_geofence"]),
            "updated_at": row["updated_at"],
            "configured": True,
        }
    else:
        cfg = {
            "id": 1,
            "campus_name": DEFAULT_SETTINGS["institution_name"],
            "latitude": FIXED_CAMPUS_LATITUDE,
            "longitude": FIXED_CAMPUS_LONGITUDE,
            "radius_meters": DEFAULT_GEOFENCE_RADIUS_M,
            "max_gps_accuracy": DEFAULT_MAX_GPS_ACCURACY_M,
            "location_timeout_sec": DEFAULT_LOCATION_TIMEOUT_SEC,
            "require_geofence": True,
            "updated_at": utc_now_iso(),
            "configured": True,
        }
    if not include_coords:
        return {
            "campus_name": cfg["campus_name"],
            "radius_meters": cfg["radius_meters"],
            "radius_m": cfg["radius_meters"],
            "max_gps_accuracy": cfg["max_gps_accuracy"],
            "max_accuracy_m": cfg["max_gps_accuracy"],
            "location_timeout_sec": cfg["location_timeout_sec"],
            "require_geofence": cfg["require_geofence"],
            "required": cfg["require_geofence"],
            "configured": cfg["configured"],
            "updated_at": cfg["updated_at"],
        }
    return {
        **cfg,
        # Aliases for existing frontend/admin API compatibility
        "institution_name": cfg["campus_name"],
        "campus_latitude": cfg["latitude"],
        "campus_longitude": cfg["longitude"],
        "geofence_radius_m": cfg["radius_meters"],
        "max_gps_accuracy_m": cfg["max_gps_accuracy"],
        "required": cfg["require_geofence"],
    }


def update_campus_config(
    conn: sqlite3.Connection,
    *,
    campus_name: str | None = None,
    latitude: float,
    longitude: float,
    radius_meters: float,
    max_gps_accuracy: float,
    location_timeout_sec: int,
    require_geofence: bool = True,
) -> dict[str, Any]:
    """Admin-only persistence of campus coordinates and geofence rules."""
    if not _is_finite_number(latitude) or not (-90.0 <= float(latitude) <= 90.0):
        raise ValueError("Campus latitude must be between -90 and 90.")
    if not _is_finite_number(longitude) or not (-180.0 <= float(longitude) <= 180.0):
        raise ValueError("Campus longitude must be between -180 and 180.")
    if not (10.0 <= float(radius_meters) <= 5000.0):
        raise ValueError("Geofence radius must be between 10 and 5000 metres.")
    if not (5.0 <= float(max_gps_accuracy) <= 5000.0):
        raise ValueError("Maximum accepted GPS accuracy must be between 5 and 5000 metres.")
    if not (5 <= int(location_timeout_sec) <= 60):
        raise ValueError("Location timeout must be between 5 and 60 seconds.")

    current = get_campus_config(conn, include_coords=True)
    name = (campus_name or "").strip() or current["campus_name"]
    now = utc_now_iso()
    lat_val = float(latitude)
    lon_val = float(longitude)
    rad_val = round(float(radius_meters), 1)
    acc_val = round(float(max_gps_accuracy), 1)
    timeout_val = int(location_timeout_sec)
    req_val = bool(require_geofence)

    conn.execute(
        """INSERT INTO campus
           (id, campus_name, latitude, longitude, radius_meters, max_gps_accuracy,
            location_timeout_sec, require_geofence, updated_at)
           VALUES (1, ?, ?, ?, ?, ?, ?, ?, ?)
           ON CONFLICT(id) DO UPDATE SET
               campus_name = excluded.campus_name,
               latitude = excluded.latitude,
               longitude = excluded.longitude,
               radius_meters = excluded.radius_meters,
               max_gps_accuracy = excluded.max_gps_accuracy,
               location_timeout_sec = excluded.location_timeout_sec,
               require_geofence = excluded.require_geofence,
               updated_at = excluded.updated_at""",
        (name, lat_val, lon_val, rad_val, acc_val, timeout_val, int(req_val), now),
    )

    # Mirror into settings table for backwards compatibility
    for key, val in (
        ("institution_name", name),
        ("campus_latitude", lat_val),
        ("campus_longitude", lon_val),
        ("geofence_radius_m", rad_val),
        ("max_gps_accuracy_m", acc_val),
        ("location_timeout_sec", timeout_val),
        ("require_geofence", req_val),
    ):
        conn.execute(
            "INSERT INTO settings (key, value_json, updated_at) VALUES (?, ?, ?) "
            "ON CONFLICT(key) DO UPDATE SET value_json = excluded.value_json, updated_at = excluded.updated_at",
            (key, json.dumps(val), now),
        )

    return get_campus_config(conn, include_coords=True)


def verify_location_against_campus(
    campus: dict[str, Any],
    latitude: float | None,
    longitude: float | None,
    accuracy_m: float | None,
    timestamp_ms: int | float | None = None,
    max_age_sec: int = DEFAULT_LOCATION_MAX_AGE_SEC,
) -> dict[str, Any]:
    """Validate GPS coordinates, accuracy, and reading freshness against fixed campus coordinates."""
    require_geofence = bool(campus.get("require_geofence", True))
    campus_lat = campus.get("latitude")
    campus_lon = campus.get("longitude")
    radius_m = float(campus.get("radius_meters", DEFAULT_GEOFENCE_RADIUS_M))
    max_accuracy_m = float(campus.get("max_gps_accuracy", DEFAULT_MAX_GPS_ACCURACY_M))

    base = {
        "required": require_geofence,
        "configured": _is_finite_number(campus_lat) and _is_finite_number(campus_lon),
        "radius_m": round(radius_m, 1),
        "max_accuracy_m": round(max_accuracy_m, 1),
        "browser_gps_note": "Browser GPS cannot fully prevent OS-level location spoofing; server-side Haversine, freshness, challenge tokens, and rate limiting are enforced.",
    }

    if not require_geofence:
        return {
            **base,
            "verified": True,
            "status": "disabled",
            "distance_m": None,
            "accuracy_m": round(float(accuracy_m), 1) if _is_finite_number(accuracy_m) else None,
            "message": "GPS geofencing is disabled by administrator settings.",
        }

    if not base["configured"]:
        return {
            **base,
            "verified": False,
            "status": "not_configured",
            "distance_m": None,
            "accuracy_m": round(float(accuracy_m), 1) if _is_finite_number(accuracy_m) else None,
            "message": "Campus location is not configured yet. Ask an administrator to set college coordinates in Settings.",
        }

    if not (_is_finite_number(latitude) and _is_finite_number(longitude)):
        return {
            **base,
            "verified": False,
            "status": "invalid",
            "distance_m": None,
            "accuracy_m": None,
            "message": "Invalid or missing GPS coordinates. Location unavailable.",
        }

    lat = float(latitude)  # type: ignore[arg-type]
    lon = float(longitude)  # type: ignore[arg-type]
    if not (-90.0 <= lat <= 90.0) or not (-180.0 <= lon <= 180.0):
        return {
            **base,
            "verified": False,
            "status": "invalid",
            "distance_m": None,
            "accuracy_m": None,
            "message": "GPS coordinates are out of valid geographic range.",
        }

    # Check reading freshness when browser provides a timestamp
    if timestamp_ms is not None:
        if not _is_finite_number(timestamp_ms):
            return {
                **base,
                "verified": False,
                "status": "stale",
                "distance_m": None,
                "accuracy_m": None,
                "message": "Invalid GPS timestamp. Please retry location detection.",
            }
        now_ms = time.time() * 1000.0
        age_sec = (now_ms - float(timestamp_ms)) / 1000.0
        if age_sec > max_age_sec or age_sec < -15.0:
            return {
                **base,
                "verified": False,
                "status": "stale",
                "distance_m": None,
                "accuracy_m": round(float(accuracy_m), 1) if _is_finite_number(accuracy_m) else None,
                "message": "Location reading is stale or invalid. Please click Verify Location again.",
            }

    if not _is_finite_number(accuracy_m) or float(accuracy_m) <= 0:  # type: ignore[arg-type]
        return {
            **base,
            "verified": False,
            "status": "inaccurate",
            "distance_m": None,
            "accuracy_m": None,
            "message": "GPS accuracy is insufficient. Please retry.",
        }

    acc = float(accuracy_m)  # type: ignore[arg-type]
    distance = haversine_distance_m(lat, lon, float(campus_lat), float(campus_lon))  # type: ignore[arg-type]

    if acc > max_accuracy_m:
        return {
            **base,
            "verified": False,
            "status": "inaccurate",
            "distance_m": round(distance, 1),
            "accuracy_m": round(acc, 1),
            "message": "GPS accuracy is insufficient. Please retry.",
        }

    if distance > radius_m:
        return {
            **base,
            "verified": False,
            "status": "outside",
            "distance_m": round(distance, 1),
            "accuracy_m": round(acc, 1),
            "message": "You are outside the campus attendance area.",
        }

    return {
        **base,
        "verified": True,
        "status": "verified",
        "distance_m": round(distance, 1),
        "accuracy_m": round(acc, 1),
        "message": "Location verified. Starting face recognition...",
    }


def issue_location_challenge(
    conn: sqlite3.Connection,
    *,
    student_id: int,
    distance_m: float | None,
    accuracy_m: float | None,
    geofence_status: str,
    ttl_sec: int = DEFAULT_CHALLENGE_TTL_SEC,
) -> tuple[str, str]:
    """Issue a short-lived, single-use location verification challenge bound to student_id."""
    now_dt = datetime.now(timezone.utc)
    exp_dt = now_dt + timedelta(seconds=ttl_sec)
    raw_token = secrets.token_urlsafe(32)
    token_hash = hash_token(raw_token)

    # Clean up expired challenges for hygiene
    conn.execute("DELETE FROM verification_challenges WHERE expires_at < ?", (now_dt.isoformat(),))
    conn.execute(
        """INSERT INTO verification_challenges
           (token_hash, student_id, distance_m, accuracy_m, geofence_status, issued_at, expires_at, used_at)
           VALUES (?, ?, ?, ?, ?, ?, ?, NULL)""",
        (
            token_hash,
            student_id,
            distance_m,
            accuracy_m,
            geofence_status,
            now_dt.isoformat(),
            exp_dt.isoformat(),
        ),
    )
    return raw_token, exp_dt.isoformat()


def consume_location_challenge(
    conn: sqlite3.Connection,
    *,
    challenge_token: str,
    student_id: int,
) -> dict[str, Any] | None:
    """Validate and atomically consume a single-use challenge token for the authenticated student."""
    if not challenge_token:
        return None
    token_hash = hash_token(challenge_token)
    row = conn.execute(
        "SELECT * FROM verification_challenges WHERE token_hash = ?",
        (token_hash,),
    ).fetchone()
    if not row:
        return None
    if int(row["student_id"]) != int(student_id):
        return None
    if row["used_at"] is not None:
        return None
    now_dt = datetime.now(timezone.utc)
    try:
        exp_dt = datetime.fromisoformat(row["expires_at"])
        if exp_dt.tzinfo is None:
            exp_dt = exp_dt.replace(tzinfo=timezone.utc)
        if now_dt > exp_dt:
            return None
    except ValueError:
        return None

    conn.execute(
        "UPDATE verification_challenges SET used_at = ? WHERE token_hash = ?",
        (now_dt.isoformat(), token_hash),
    )
    return {
        "verified": True,
        "status": row["geofence_status"],
        "distance_m": row["distance_m"],
        "accuracy_m": row["accuracy_m"],
        "via_challenge": True,
    }
