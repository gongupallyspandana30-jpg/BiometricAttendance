"""Real backend College Wi-Fi Authentication verifier (NO browser SSID spoofing, NO public-IP shortcuts).

Supported genuine backend integrations:
1. 'gateway_api' — Queries an authorized campus network gateway / NAC controller API
   (e.g., Aruba ClearPass, Cisco ISE, UniFi, pfSense, custom gateway) using the
   authenticated student's username/roll number and server-observed client IP.
2. 'radius_sessions' — Checks an active, non-terminated 802.1X session in the SQLite
   `wifi_sessions` table populated solely by an authenticated campus FreeRADIUS/NAC webhook.
3. 'disabled' (default) — Honestly reports that College Wi-Fi verification is unavailable.
"""
from __future__ import annotations

import hmac
import json
import sqlite3
import urllib.error
import urllib.parse
import urllib.request
from typing import Any


def get_client_ip(request_client_host: str | None, x_forwarded_for: str | None, trust_proxy: bool) -> str:
    """Resolve the connecting client IP from the transport layer (ignore spoofable headers unless trusted)."""
    if trust_proxy and x_forwarded_for:
        first = x_forwarded_for.split(",", 1)[0].strip()
        if first:
            return first
    return (request_client_host or "").strip()


def mask_secret(value: str | None) -> str:
    if not value:
        return ""
    if len(value) <= 6:
        return "••••••"
    return value[:2] + "•" * (len(value) - 4) + value[-2:]


def verify_webhook_secret(provided: str | None, configured: str | None) -> bool:
    """Constant-time verification of the campus RADIUS/NAC webhook shared secret."""
    if not configured or not provided:
        return False
    return hmac.compare_digest(provided.strip(), configured.strip())


def _normalize_list(val: Any) -> list[str]:
    if isinstance(val, list):
        return [str(x).strip() for x in val if str(x).strip()]
    if isinstance(val, str):
        return [x.strip() for x in val.split(",") if x.strip()]
    return []


def verify_college_wifi(
    conn: sqlite3.Connection,
    settings: dict[str, Any],
    username: str,
    roll_number: str | None,
    client_ip: str,
) -> dict[str, Any]:
    """Perform genuine backend verification of the student's authorized college Wi-Fi connection.

    Never trusts a browser-claimed SSID or public IP alone. Returns `verified: True` ONLY when
    the configured campus authentication infrastructure explicitly confirms an active authorized session.
    """
    mode = str(settings.get("wifi_mode", "disabled")).strip().lower()
    allowed_ssids = [s.lower() for s in _normalize_list(settings.get("wifi_allowed_ssids", []))]
    allowed_nas = set(_normalize_list(settings.get("wifi_allowed_nas_ips", [])))
    timeout_sec = max(2, min(20, int(settings.get("wifi_timeout_sec", 6))))

    if mode not in ("gateway_api", "radius_sessions"):
        return {
            "configured": False,
            "verified": False,
            "status": "unavailable",
            "mode": "disabled",
            "message": "College Wi-Fi verification is currently unavailable.",
        }

    identities = {username.strip().lower()}
    if roll_number:
        identities.add(roll_number.strip().lower())

    if mode == "radius_sessions":
        placeholders = ",".join("?" for _ in identities)
        rows = conn.execute(
            f"""SELECT session_id, username, framed_ip_address, nas_ip_address, ssid, ap_name, acct_status, started_at, updated_at
                FROM wifi_sessions
                WHERE LOWER(username) IN ({placeholders})
                  AND stopped_at IS NULL
                  AND acct_status IN ('Start', 'Interim-Update')
                ORDER BY updated_at DESC""",
            list(identities),
        ).fetchall()

        if not rows:
            return {
                "configured": True,
                "verified": False,
                "status": "unauthorized",
                "mode": "radius_sessions",
                "client_ip": client_ip,
                "ssid": None,
                "ap_name": None,
                "message": "No active authenticated college Wi-Fi (802.1X / RADIUS) session found for your account.",
            }

        # Require client IP match + optional NAS IP / SSID policy match
        ip_matched = [r for r in rows if (r["framed_ip_address"] or "").strip() == client_ip]
        if not ip_matched:
            return {
                "configured": True,
                "verified": False,
                "status": "unauthorized",
                "mode": "radius_sessions",
                "client_ip": client_ip,
                "ssid": rows[0]["ssid"],
                "ap_name": rows[0]["ap_name"],
                "message": f"Your current device IP ({client_ip or 'unknown'}) does not match your authenticated Wi-Fi session.",
            }

        for r in ip_matched:
            if allowed_nas and (r["nas_ip_address"] or "").strip() not in allowed_nas:
                continue
            ssid_val = (r["ssid"] or "").strip()
            if allowed_ssids and ssid_val.lower() not in allowed_ssids:
                continue
            return {
                "configured": True,
                "verified": True,
                "status": "verified",
                "mode": "radius_sessions",
                "client_ip": client_ip,
                "ssid": ssid_val or None,
                "ap_name": r["ap_name"],
                "nas_ip": r["nas_ip_address"],
                "session_id": r["session_id"],
                "message": f"Authenticated college Wi-Fi verified via RADIUS ({ssid_val or 'Authorized Network'}).",
            }

        return {
            "configured": True,
            "verified": False,
            "status": "unauthorized",
            "mode": "radius_sessions",
            "client_ip": client_ip,
            "ssid": ip_matched[0]["ssid"],
            "ap_name": ip_matched[0]["ap_name"],
            "message": "Connected Wi-Fi SSID or NAS controller is not in the authorized college network policy.",
        }

    # mode == "gateway_api"
    gateway_url = str(settings.get("wifi_gateway_url", "")).strip()
    gateway_token = str(settings.get("wifi_gateway_token", "")).strip()
    if not gateway_url:
        return {
            "configured": False,
            "verified": False,
            "status": "unavailable",
            "mode": "gateway_api",
            "message": "College Wi-Fi verification is currently unavailable.",
        }

    parsed_url = urllib.parse.urlparse(gateway_url)
    if parsed_url.scheme not in ("http", "https"):
        return {
            "configured": False,
            "verified": False,
            "status": "unavailable",
            "mode": "gateway_api",
            "client_ip": client_ip,
            "ssid": None,
            "ap_name": None,
            "message": "Configured Wi-Fi gateway URL must use http:// or https://.",
        }

    payload = json.dumps(
        {
            "username": username,
            "roll_number": roll_number or username,
            "client_ip": client_ip,
        }
    ).encode("utf-8")
    headers = {"Content-Type": "application/json", "Accept": "application/json"}
    if gateway_token:
        headers["Authorization"] = f"Bearer {gateway_token}"

    req = urllib.request.Request(gateway_url, data=payload, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=timeout_sec) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
            data = json.loads(raw)
    except urllib.error.HTTPError:
        return {
            "configured": True,
            "verified": False,
            "status": "unavailable",
            "mode": "gateway_api",
            "message": "College Wi-Fi verification is currently unavailable.",
        }
    except Exception:
        return {
            "configured": True,
            "verified": False,
            "status": "unavailable",
            "mode": "gateway_api",
            "message": "College Wi-Fi verification is currently unavailable.",
        }

    is_auth = bool(data.get("authenticated", False))
    is_allowed = bool(data.get("authorized", is_auth))
    gw_user = str(data.get("username", "")).strip().lower()
    gw_ssid = str(data.get("ssid", "")).strip()
    gw_ap = data.get("ap_name") or None

    if not is_auth or not is_allowed:
        return {
            "configured": True,
            "verified": False,
            "status": "unauthorized",
            "mode": "gateway_api",
            "client_ip": client_ip,
            "ssid": gw_ssid or None,
            "ap_name": gw_ap,
            "message": str(data.get("message") or "Device is not authenticated on the authorized college Wi-Fi network."),
        }

    if gw_user and gw_user not in identities:
        return {
            "configured": True,
            "verified": False,
            "status": "unauthorized",
            "mode": "gateway_api",
            "client_ip": client_ip,
            "ssid": gw_ssid or None,
            "ap_name": gw_ap,
            "message": "Network gateway session belongs to a different user account.",
        }

    if allowed_ssids and gw_ssid.lower() not in allowed_ssids:
        return {
            "configured": True,
            "verified": False,
            "status": "unauthorized",
            "mode": "gateway_api",
            "client_ip": client_ip,
            "ssid": gw_ssid or None,
            "ap_name": gw_ap,
            "message": f"Connected SSID '{gw_ssid or 'unknown'}' is not authorized for attendance.",
        }

    return {
        "configured": True,
        "verified": True,
        "status": "verified",
        "mode": "gateway_api",
        "client_ip": client_ip,
        "ssid": gw_ssid or None,
        "ap_name": gw_ap,
        "message": f"Authenticated college Wi-Fi verified via network gateway ({gw_ssid or 'Authorized Network'}).",
    }
