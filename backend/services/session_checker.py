import time
from pathlib import Path
from typing import Any, Dict, List

# Only cookie *names* and expiry are inspected; values are never exposed or logged.
PLATFORM_AUTH_COOKIES: Dict[str, Dict[str, Any]] = {
    "youtube": {
        "label": "YouTube",
        "domains": ("youtube.com", ".youtube.com", "google.com", ".google.com"),
        "auth_names": ("LOGIN_INFO", "SAPISID", "__Secure-1PSID", "__Secure-3PSID", "SID"),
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


def inspect_cookies_file(cookies_path: Path) -> Dict[str, Any]:
    """Validate a Netscape cookies.txt file and report per-platform session status."""
    now = time.time()
    result: Dict[str, Any] = {
        "loaded": False,
        "valid_format": False,
        "total_cookies": 0,
        "active_cookies": 0,
        "expired_cookies": 0,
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

    if not cookies_path.exists() or cookies_path.stat().st_size == 0:
        return result

    result["loaded"] = True
    try:
        raw_text = cookies_path.read_text(encoding="utf-8", errors="ignore")
    except Exception:
        return result

    lines = raw_text.splitlines()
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
        if not domain or not name:
            continue

        result["valid_format"] = True
        result["total_cookies"] += 1

        try:
            expiry = int(expiry_raw)
        except ValueError:
            expiry = 0

        # expiry == 0 indicates a session cookie (treated as active until browser closes).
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

    authenticated: List[str] = []
    for key, spec in PLATFORM_AUTH_COOKIES.items():
        active_names = sorted(found_auth_active[key])
        expired_names = sorted(found_auth_expired[key])
        is_auth = len(active_names) > 0
        # Require both c_user & xs for Facebook if present, or at least one active session cookie.
        if key == "facebook" and active_names:
            is_auth = ("c_user" in active_names and "xs" in active_names)
        result["platforms"][key]["authenticated"] = is_auth
        result["platforms"][key]["expired"] = (not is_auth and len(expired_names) > 0)
        result["platforms"][key]["matched_auth_names"] = active_names
        if is_auth:
            authenticated.append(key)

    result["authenticated_platforms"] = authenticated
    return result
