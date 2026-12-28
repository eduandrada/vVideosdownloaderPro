import re
from urllib.parse import parse_qs, urlencode, urlparse, urlunparse

# Tracking / playlist parameters to remove per platform
YOUTUBE_STRIP_PARAMS = {
    "list",
    "start_radio",
    "index",
    "si",
    "pp",
    "feature",
    "t",
    "ab_channel",
    "kw",
}

SOCIAL_STRIP_PARAMS = {
    "igsh",
    "igshid",
    "fbclid",
    "s",
    "t",
    "mibextid",
    "ref",
    "ref_src",
    "ref_url",
    "share_id",
    "sender_device",
    "sender_web_id",
    "is_from_webapp",
}

_YT_ID_RE = re.compile(r"^[A-Za-z0-9_-]{11}$")


def _extract_first_http_url(raw: str) -> str:
    """Guard against accidentally concatenated URLs (e.g., double paste)."""
    text = (raw or "").strip()
    if not text:
        return ""
    match = re.search(r"https?://[^\s]+?(?=https?://|\s|$)", text)
    return match.group(0) if match else text


def sanitize_media_url(url: str) -> str:
    """
    Normalize and strip tracking/mix/playlist parameters from media URLs.
    - YouTube (youtube.com, youtu.be, music.youtube.com, /shorts/):
      rebuilds canonical https://www.youtube.com/watch?v={ID} or /shorts/{ID}.
    - Instagram, TikTok, X/Twitter, Facebook: removes tracking query parameters.
    """
    cleaned = _extract_first_http_url(url)
    if not cleaned:
        return ""

    try:
        parsed = urlparse(cleaned)
    except Exception:
        return cleaned

    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        return cleaned

    host = parsed.netloc.lower()
    bare_host = host.removeprefix("www.").removeprefix("m.").removeprefix("mobile.")
    path = parsed.path or ""
    qs = parse_qs(parsed.query, keep_blank_values=False)

    # 1. YouTube canonicalization
    if bare_host in ("youtu.be", "youtube.com", "music.youtube.com"):
        video_id = None
        is_short = False

        if bare_host == "youtu.be":
            seg = path.strip("/").split("/")[0] if path.strip("/") else ""
            if _YT_ID_RE.match(seg):
                video_id = seg
        elif path.startswith("/shorts/"):
            seg = path[len("/shorts/"):].strip("/").split("/")[0]
            if _YT_ID_RE.match(seg):
                video_id = seg
                is_short = True
        elif path.startswith("/live/"):
            seg = path[len("/live/"):].strip("/").split("/")[0]
            if _YT_ID_RE.match(seg):
                video_id = seg
        elif path.startswith("/embed/"):
            seg = path[len("/embed/"):].strip("/").split("/")[0]
            if _YT_ID_RE.match(seg):
                video_id = seg
        elif qs.get("v"):
            cand = qs["v"][0]
            if _YT_ID_RE.match(cand):
                video_id = cand

        if video_id:
            if is_short:
                return f"https://www.youtube.com/shorts/{video_id}"
            return f"https://www.youtube.com/watch?v={video_id}"

        # Non-video YouTube link (search, channel, playlist): just strip tracking params
        filtered = {
            k: v
            for k, v in qs.items()
            if k.lower() not in YOUTUBE_STRIP_PARAMS and not k.lower().startswith("utm_")
        }
        return urlunparse((parsed.scheme, parsed.netloc, path, "", urlencode(filtered, doseq=True), ""))

    # 2. Instagram / TikTok / X / Facebook tracking strip
    if any(d in bare_host for d in ("instagram.com", "tiktok.com", "x.com", "twitter.com", "facebook.com", "fb.watch")):
        filtered = {
            k: v
            for k, v in qs.items()
            if k.lower() not in SOCIAL_STRIP_PARAMS and not k.lower().startswith("utm_")
        }
        return urlunparse((parsed.scheme, parsed.netloc, path, "", urlencode(filtered, doseq=True), ""))

    # 3. Generic: strip utm_* only
    filtered = {k: v for k, v in qs.items() if not k.lower().startswith("utm_")}
    return urlunparse((parsed.scheme, parsed.netloc, path, "", urlencode(filtered, doseq=True), ""))


def extract_cache_key(url: str) -> str:
    """Return a compact, normalized cache key (e.g. 'yt:VIDEO_ID') for metadata caching."""
    clean = sanitize_media_url(url)
    try:
        parsed = urlparse(clean)
        bare_host = parsed.netloc.lower().removeprefix("www.")
        if bare_host == "youtube.com":
            if parsed.path.startswith("/shorts/"):
                return f"yt:{parsed.path[len('/shorts/'):].strip('/')}"
            qs = parse_qs(parsed.query)
            if qs.get("v"):
                return f"yt:{qs['v'][0]}"
    except Exception:
        pass
    return clean
