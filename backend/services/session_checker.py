import time
from pathlib import Path
from typing import Any, Dict, List

# Only cookie *names* and expiry are inspected; values are never exposed or logged.
PLATFORM_AUTH_COOKIES: Dict[str, Dict[str, Any]] = {
    "youtube": {
        "label": "YouTube",
        "domains": ("youtube.com", ".youtube.com", "google.com", ".google.com"),
        "auth_names": (
            "SID",
            "HSID",
            "SSID",
            "APISID",
            "SAPISID",
            "__Secure-1PSID",
            "__Secure-3PSID",
            "LOGIN_INFO",
        ),
    },
    "instagram": {
        "label": "Instagram",
        "domains": ("instagram.com", ".instagram.com"),
        "auth_names": ("sessionid", "ds_user_id"),
    },
    "facebook": {
        "label": "Facebook",
        "domains": ("facebook.com", ".facebook.com"),
        "auth_names": ("c_user", "xs"),
    },
    "tiktok": {
        "label": "TikTok",
        "domains": ("tiktok.com", ".tiktok.com"),
        "auth_names": ("sessionid", "sid_tt", "uid_tt"),
    },
    "twitter": {
        "label": "X (Twitter)",
        "domains": ("x.com", ".x.com", "twitter.com", ".twitter.com"),
        "auth_names": ("auth_token", "ct0"),
    },
}

_VALID_HEADERS = ("# Netscape HTTP Cookie File", "# HTTP Cookie File")


def inspect_cookies_file(cookies_path: Path) -> Dict[str, Any]:
    """Strictly validate a Netscape cookies.txt file and report per-platform session status."""
    now = time.time()
    result: Dict[str, Any] = {
        "status": "missing",
        "loaded": False,
        "valid_format": False,
        "has_netscape_header": False,
        "total_cookies": 0,
        "active_cookies": 0,
        "expired_cookies": 0,
        "file_size_bytes": 0,
        "youtube_session_detected": False,
        "platforms_detected": [],
        "platforms": {},
        "authenticated_platforms": [],
    }

    for key, spec in PLATFORM_AUTH_COOKIES.items():
        result["platforms"][key] = {
            "label": spec["label"],
            "has_cookies": False,
            "authenticated": False,
            "expired": False,
            "matched_auth_names": [],
        }

    if not cookies_path.exists():
        return result

    size = cookies_path.stat().st_size
    result["file_size_bytes"] = size
    if size == 0:
        result["status"] = "empty"
        return result

    result["loaded"] = True
    try:
        raw_text = cookies_path.read_text(encoding="utf-8", errors="ignore")
    except Exception:
        result["status"] = "unreadable"
        return result

    lines = raw_text.splitlines()
    has_header = any(line.strip().startswith(h) for line in lines[:5] for h in _VALID_HEADERS)
    result["has_netscape_header"] = has_header

    found_auth_active: Dict[str, set[str]] = {k: set() for k in PLATFORM_AUTH_COOKIES}
    found_auth_expired: Dict[str, set[str]] = {k: set() for k in PLATFORM_AUTH_COOKIES}

    for raw_line in lines:
        line = raw_line.strip()
        if not line:
            continue
        if line.startswith("#") and not line.startswith("#HttpOnly_"):
            continue
        if line.startswith("#HttpOnly_"):
            line = line[len("#HttpOnly_"):]

        parts = line.split("\t")
        if len(parts) < 7:
            continue

        domain = parts[0].strip().lower()
        expiry_raw = parts[4].strip()
        name = parts[5].strip()
        value = parts[6].strip()
        if not domain or not name or not value:
            continue

        result["total_cookies"] += 1

        try:
            expiry = int(float(expiry_raw))
        except ValueError:
            expiry = 0

        is_expired = expiry > 0 and expiry < now
        if is_expired:
            result["expired_cookies"] += 1
        else:
            result["active_cookies"] += 1

        for key, spec in PLATFORM_AUTH_COOKIES.items():
            if any(domain == d or domain.endswith(d) for d in spec["domains"]):
                result["platforms"][key]["has_cookies"] = True
                if name in spec["auth_names"]:
                    if is_expired:
                        found_auth_expired[key].add(name)
                    else:
                        found_auth_active[key].add(name)

    result["valid_format"] = has_header and result["total_cookies"] > 0

    authenticated: List[str] = []
    platforms_detected: List[str] = []
    for key, spec in PLATFORM_AUTH_COOKIES.items():
        active_names = sorted(found_auth_active[key])
        expired_names = sorted(found_auth_expired[key])
        is_auth = len(active_names) > 0
        if key == "facebook" and active_names:
            is_auth = "c_user" in active_names and "xs" in active_names
        elif key == "youtube" and active_names:
            # Require at least one strong authenticated YouTube/Google token to avoid false-positive "YT OK"
            strong = {"SAPISID", "__Secure-1PSID", "__Secure-3PSID", "LOGIN_INFO"}
            is_auth = bool(strong.intersection(active_names))
        result["platforms"][key]["authenticated"] = is_auth
        result["platforms"][key]["expired"] = not is_auth and len(expired_names) > 0
        result["platforms"][key]["matched_auth_names"] = active_names
        if result["platforms"][key]["has_cookies"]:
            platforms_detected.append(key)
        if is_auth:
            authenticated.append(key)

    result["platforms_detected"] = platforms_detected
    result["authenticated_platforms"] = authenticated
    result["youtube_session_detected"] = "youtube" in authenticated

    if not result["valid_format"]:
        result["status"] = "invalid_format"
    elif authenticated:
        result["status"] = "ok"
    elif result["expired_cookies"] > 0 and result["active_cookies"] == 0:
        result["status"] = "expired"
    else:
        result["status"] = "no_session"

    return result
