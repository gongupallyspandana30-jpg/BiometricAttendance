"""Real GPS college geofencing verifier using the Haversine formula.

Privacy-by-design: raw student latitude/longitude are used strictly in memory during
verification and are never persisted as location history.
"""
from __future__ import annotations

import math
from typing import Any

EARTH_RADIUS_M = 6_371_000.0


def haversine_distance_m(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Return great-circle distance in metres between two WGS-84 coordinates."""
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


def _is_valid_number(val: Any) -> bool:
    if val is None or isinstance(val, bool):
        return False
    try:
        f = float(val)
        return math.isfinite(f)
    except (ValueError, TypeError):
        return False


def verify_campus_geofence(
    settings: dict[str, Any],
    latitude: float | None,
    longitude: float | None,
    accuracy_m: float | None,
) -> dict[str, Any]:
    """Validate student GPS coordinates & accuracy against the admin-configured college boundary.

    Returns `verified: True` ONLY when campus coordinates are configured, the reading is
    valid and within the maximum accuracy limit, and the Haversine distance <= radius.
    """
    require_geofence = bool(settings.get("require_geofence", True))
    campus_lat = settings.get("campus_latitude")
    campus_lon = settings.get("campus_longitude")
    radius_m = float(settings.get("geofence_radius_m", 100.0))
    max_accuracy_m = float(settings.get("max_gps_accuracy_m", 50.0))

    if not require_geofence:
        return {
            "required": False,
            "configured": _is_valid_number(campus_lat) and _is_valid_number(campus_lon),
            "verified": True,
            "status": "disabled",
            "distance_m": None,
            "accuracy_m": round(float(accuracy_m), 1) if _is_valid_number(accuracy_m) else None,
            "radius_m": round(radius_m, 1),
            "max_accuracy_m": round(max_accuracy_m, 1),
            "message": "GPS geofencing is disabled by administrator settings.",
        }

    if not (_is_valid_number(campus_lat) and _is_valid_number(campus_lon)):
        return {
            "required": True,
            "configured": False,
            "verified": False,
            "status": "not_configured",
            "distance_m": None,
            "accuracy_m": round(float(accuracy_m), 1) if _is_valid_number(accuracy_m) else None,
            "radius_m": round(radius_m, 1),
            "max_accuracy_m": round(max_accuracy_m, 1),
            "message": "Campus location is not configured yet. Ask an administrator to set college coordinates in Settings.",
        }

    if not (_is_valid_number(latitude) and _is_valid_number(longitude)):
        return {
            "required": True,
            "configured": True,
            "verified": False,
            "status": "invalid",
            "distance_m": None,
            "accuracy_m": None,
            "radius_m": round(radius_m, 1),
            "max_accuracy_m": round(max_accuracy_m, 1),
            "message": "Invalid or missing GPS coordinates. Location unavailable.",
        }

    lat = float(latitude)  # type: ignore[arg-type]
    lon = float(longitude)  # type: ignore[arg-type]
    if not (-90.0 <= lat <= 90.0) or not (-180.0 <= lon <= 180.0):
        return {
            "required": True,
            "configured": True,
            "verified": False,
            "status": "invalid",
            "distance_m": None,
            "accuracy_m": None,
            "radius_m": round(radius_m, 1),
            "max_accuracy_m": round(max_accuracy_m, 1),
            "message": "GPS coordinates are out of valid geographic range.",
        }

    if not _is_valid_number(accuracy_m) or float(accuracy_m) <= 0:  # type: ignore[arg-type]
        return {
            "required": True,
            "configured": True,
            "verified": False,
            "status": "inaccurate",
            "distance_m": None,
            "accuracy_m": None,
            "radius_m": round(radius_m, 1),
            "max_accuracy_m": round(max_accuracy_m, 1),
            "message": "GPS accuracy reading is missing or invalid. Please move to an open area and retry.",
        }

    acc = float(accuracy_m)  # type: ignore[arg-type]
    distance = haversine_distance_m(lat, lon, float(campus_lat), float(campus_lon))  # type: ignore[arg-type]

    if acc > max_accuracy_m:
        return {
            "required": True,
            "configured": True,
            "verified": False,
            "status": "inaccurate",
            "distance_m": round(distance, 1),
            "accuracy_m": round(acc, 1),
            "radius_m": round(radius_m, 1),
            "max_accuracy_m": round(max_accuracy_m, 1),
            "message": f"GPS accuracy (±{round(acc)} m) exceeds the maximum allowed limit (±{round(max_accuracy_m)} m). Move near a window or outdoors and retry.",
        }

    if distance > radius_m:
        return {
            "required": True,
            "configured": True,
            "verified": False,
            "status": "outside",
            "distance_m": round(distance, 1),
            "accuracy_m": round(acc, 1),
            "radius_m": round(radius_m, 1),
            "max_accuracy_m": round(max_accuracy_m, 1),
            "message": "You are outside the permitted college attendance area.",
        }

    return {
        "required": True,
        "configured": True,
        "verified": True,
        "status": "verified",
        "distance_m": round(distance, 1),
        "accuracy_m": round(acc, 1),
        "radius_m": round(radius_m, 1),
        "max_accuracy_m": round(max_accuracy_m, 1),
        "message": f"Location verified — {round(distance)} m from campus center (within {round(radius_m)} m radius).",
    }
