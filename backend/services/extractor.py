import asyncio
import datetime
import os
import random
import re
import time
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Callable, Dict, Iterator, List, Optional, Tuple
from urllib.parse import parse_qs, urlparse

import httpx
import yt_dlp

from config import (
    COOKIES_FILE,
    IS_CLOUD_ENV,
    SUPPORTED_LOCAL_BROWSERS,
    TEMP_DIR,
    USER_AGENTS,
    USER_AGENT_FILE,
    detect_js_runtimes,
    get_ffmpeg_path,
    is_safe_public_url,
)
from cookies_manager import cookies_manager
from crypto_cookies import crypto_cookies
from services.cookie_vault import temporary_cookiefile, vault_exists_and_nonempty
from services.diagnostics import build_diagnostic_error, classify_raw_error
from services.runtime_probe import probe_runtime_capabilities
from services.session_checker import inspect_cookies_file
from services.url_sanitizer import extract_cache_key, sanitize_media_url

# Lightweight in-memory metadata cache (TTL 5 minutes, strictly bounded for low RAM)
_METADATA_CACHE: Dict[str, Tuple[float, Dict[str, Any]]] = {}
_CACHE_TTL_SECONDS = 300
_CACHE_MAX_ENTRIES = 64
_IS_CLOUD_LOW_RAM = os.getenv("RENDER", "").lower() == "true" or os.getenv("LOW_RAM_MODE", "0") == "1"

# Optional local browser cookie source (--cookies-from-browser) for Local PC only
_LOCAL_BROWSER_SOURCE: Optional[str] = (
    os.getenv("YTDLP_COOKIES_BROWSER", "").strip().lower() or None
)
if _LOCAL_BROWSER_SOURCE not in SUPPORTED_LOCAL_BROWSERS:
    _LOCAL_BROWSER_SOURCE = None


def get_local_browser_source() -> Optional[str]:
    return None if IS_CLOUD_ENV else _LOCAL_BROWSER_SOURCE


def set_local_browser_source(browser: Optional[str]) -> Optional[str]:
    global _LOCAL_BROWSER_SOURCE
    if IS_CLOUD_ENV or not browser:
        _LOCAL_BROWSER_SOURCE = None
        return None
    clean = browser.strip().lower()
    _LOCAL_BROWSER_SOURCE = clean if clean in SUPPORTED_LOCAL_BROWSERS else None
    return _LOCAL_BROWSER_SOURCE


def _requires_instagram_auth(url: str) -> bool:
    lower = (url or "").lower()
    return "instagram.com/stories/" in lower or "instagram.com/s/" in lower


@contextmanager
def _isolated_cookiefile(use_cookies: bool) -> Iterator[Optional[str]]:
    """
    Use CookiesManager rotating pool (/tmp/ytdlp_cookies_<uuid4>.txt) when populated,
    then Fernet-encrypted cookies.enc (ephemeral decrypted file), falling back to legacy vault.
    """
    if not use_cookies:
        yield None
        return
    if cookies_manager.has_cookies():
        with cookies_manager.temp_cookie_file() as pool_ck:
            yield pool_ck
        return
    if crypto_cookies.has_cookies():
        try:
            with crypto_cookies.ephemeral_cookie_file() as enc_ck:
                yield enc_ck
            return
        except Exception as exc:
            print(f"[extractor] AVISO descifrando cookies.enc: {exc}")
    with temporary_cookiefile() as vault_ck:
        yield vault_ck
_LAST_DIAGNOSTIC: Dict[str, Any] = {
    "timestamp": None,
    "status": "idle",
    "error_code": None,
    "player_client": None,
    "used_cookiefile": False,
    "cookie_file_bytes": 0,
    "proxy_configured": False,
    "attempts": [],
    "message": "Sin extracciones recientes.",
}


def get_last_diagnostic() -> Dict[str, Any]:
    return dict(_LAST_DIAGNOSTIC)


def _record_diagnostic(
    status: str,
    message: str,
    error_code: Optional[str] = None,
    player_client: Optional[str] = None,
    used_cookiefile: bool = False,
    cookie_file_bytes: int = 0,
    proxy_configured: bool = False,
    attempts: Optional[List[Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    _LAST_DIAGNOSTIC.update({
        "timestamp": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "status": status,
        "error_code": error_code,
        "player_client": player_client,
        "used_cookiefile": used_cookiefile,
        "cookie_file_bytes": cookie_file_bytes,
        "proxy_configured": proxy_configured,
        "attempts": attempts or [],
        "message": (message or "")[:300],
    })
    return dict(_LAST_DIAGNOSTIC)


class ExtractionError(Exception):
    def __init__(self, message: str, error_code: str = "extraction_error", http_status: int = 422, diagnostic: Optional[Dict[str, Any]] = None):
        super().__init__(message)
        self.message = message
        self.error_code = error_code
        self.http_status = http_status
        self.diagnostic = diagnostic or get_last_diagnostic()

# Regex definitions for major platforms
PLATFORM_PATTERNS = {
    "youtube": r"(?:https?:\/\/)?(?:www\.|m\.|music\.)?(?:youtube\.com|youtu\.be)",
    "instagram": r"(?:https?:\/\/)?(?:www\.)?instagram\.com",
    "tiktok": r"(?:https?:\/\/)?(?:www\.|vm\.|vt\.)?tiktok\.com",
    "twitter": r"(?:https?:\/\/)?(?:www\.|mobile\.)?(?:twitter\.com|x\.com)",
    "facebook": r"(?:https?:\/\/)?(?:www\.|web\.|m\.|mbasic\.)?(?:facebook\.com|fb\.watch)",
    "pinterest": r"(?:https?:\/\/)?(?:www\.|[a-z]{2}\.)?pinterest\.(?:com|[a-z]{2,3}(?:\.[a-z]{2})?)|(?:https?:\/\/)?pin\.it",
}

AUDIO_ONLY_HINTS = (
    "music.youtube.com",
    "soundcloud.com",
    "spotify.com",
    "bandcamp.com",
    "mixcloud.com",
    "audiomack.com",
)

SHORT_OR_SHARE_HOSTS = (
    "fb.watch",
    "vm.tiktok.com",
    "vt.tiktok.com",
    "pin.it",
    "t.co",
)

# Modern desktop Chrome headers (consistent UA prevents Facebook /share/v/ 404 mismatches)
DESKTOP_UA = USER_AGENTS[0]
DEFAULT_BROWSER_HEADERS = {
    "User-Agent": DESKTOP_UA,
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,*/*;q=0.8",
    "Accept-Language": "es-ES,es;q=0.9,en-US;q=0.8,en;q=0.7",
    "Sec-Fetch-Mode": "navigate",
}


def _detect_impersonate_target() -> Optional[Any]:
    """Return a yt-dlp ImpersonateTarget if curl_cffi is installed, else None."""
    try:
        import curl_cffi  # noqa: F401
        from yt_dlp.networking.impersonate import ImpersonateTarget
        return ImpersonateTarget.from_str("chrome")
    except Exception:
        return None


_IMPERSONATE_TARGET = _detect_impersonate_target()


def detect_platform(url: str) -> Dict[str, str]:
    """Detect platform name and visual color/icon identifier from URL."""
    url_lower = (url or "").lower()
    name_map = {
        "youtube": ("YouTube", "red", "#FF0000"),
        "instagram": ("Instagram", "pink", "#E1306C"),
        "tiktok": ("TikTok", "cyan", "#00F2FE"),
        "twitter": ("X (Twitter)", "slate", "#1DA1F2"),
        "facebook": ("Facebook", "blue", "#1877F2"),
        "pinterest": ("Pinterest", "rose", "#E60023"),
    }
    for platform, pattern in PLATFORM_PATTERNS.items():
        if re.search(pattern, url_lower):
            name, badge_color, hex_color = name_map[platform]
            return {
                "id": platform,
                "name": name,
                "badge_color": badge_color,
                "hex_color": hex_color,
            }
    return {
        "id": "generic",
        "name": "Web Universal",
        "badge_color": "violet",
        "hex_color": "#8B5CF6",
    }


def build_embed_url(url: str, info: Dict[str, Any]) -> Optional[str]:
    """Build a privacy-friendly embeddable preview URL when supported."""
    extractor_key = (info.get("extractor_key") or info.get("extractor") or "").lower()
    vid = info.get("id")
    if not vid:
        return None
    if "youtube" in extractor_key:
        return f"https://www.youtube-nocookie.com/embed/{vid}"
    if "vimeo" in extractor_key:
        return f"https://player.vimeo.com/video/{vid}"
    if "dailymotion" in extractor_key:
        return f"https://www.dailymotion.com/embed/video/{vid}"
    return None


def _needs_redirect_expansion(url: str) -> bool:
    """Detect ephemeral share/short links that should be resolved to canonical URLs first."""
    try:
        parsed = urlparse(url)
        host = (parsed.netloc or "").lower().removeprefix("www.")
        path = (parsed.path or "").lower()
    except Exception:
        return False

    if host in SHORT_OR_SHARE_HOSTS:
        return True
    if ("facebook.com" in host or "instagram.com" in host) and "/share/" in path:
        return True
    return False


def _build_candidate_urls(primary_url: str, original_url: str) -> List[str]:
    """Build ordered retry candidates (e.g. Facebook canonical -> original -> m.facebook)."""
    candidates: List[str] = []
    for u in (primary_url, original_url):
        if u and u not in candidates:
            candidates.append(u)

    for u in list(candidates):
        if "www.facebook.com/" in u:
            alt = u.replace("www.facebook.com/", "m.facebook.com/")
            if alt not in candidates:
                candidates.append(alt)
        elif "m.facebook.com/" in u:
            alt = u.replace("m.facebook.com/", "www.facebook.com/")
            if alt not in candidates:
                candidates.append(alt)
        elif "music.youtube.com/" in u:
            alt = u.replace("music.youtube.com/", "www.youtube.com/")
            if alt not in candidates:
                candidates.append(alt)

    return candidates


def _get_synced_user_agent() -> str:
    """Return the real browser User-Agent synced by the extension, if available."""
    try:
        if USER_AGENT_FILE.exists():
            ua = USER_AGENT_FILE.read_text(encoding="utf-8", errors="ignore").strip()
            if ua:
                return ua
    except Exception:
        pass
    return DESKTOP_UA


class MediaExtractor:
    def __init__(self):
        self.proxy_pool: List[str] = [
            p.strip() for p in os.getenv("PROXY_POOL", "").split(",") if p.strip()
        ]

    def _get_random_proxy(self) -> Optional[str]:
        direct = os.getenv("YTDLP_PROXY", "").strip()
        if direct:
            return direct
        if self.proxy_pool:
            return random.choice(self.proxy_pool)
        return os.getenv("HTTP_PROXY") or os.getenv("HTTPS_PROXY")

    def _get_base_ydl_opts(
        self,
        extra: Optional[Dict[str, Any]] = None,
        use_desktop_ua: bool = True,
        use_impersonate: bool = True,
        youtube_clients: Optional[List[str]] = None,
        include_cookies: bool = True,
        cookiefile_path: Optional[str] = None,
        socket_timeout: int = 8,
        retries: int = 0,
    ) -> Dict[str, Any]:
        user_agent = _get_synced_user_agent() if use_desktop_ua else random.choice(USER_AGENTS)
        has_cookies = bool(include_cookies and cookiefile_path and os.path.exists(cookiefile_path))

        extractor_args: Dict[str, Any] = {
            "tiktok": {
                "api_hostname": "api16-normal-c-useast1a.tiktokv.com",
            },
            "instagram": {
                "api_hostname": "i.instagram.com",
            },
        }
        # Only pin YouTube player_client when explicitly requested;
        # when None, let yt-dlp 2026 use its native default clients (visionos/web + EJS JS runtime).
        if youtube_clients is not None:
            extractor_args["youtube"] = {
                "player_client": youtube_clients,
                "skip": ["translated_subs"],
            }
        else:
            extractor_args["youtube"] = {
                "skip": ["translated_subs"],
            }

        opts: Dict[str, Any] = {
            "quiet": True,
            "no_warnings": True,
            "cachedir": False,
            "user_agent": user_agent,
            "http_headers": {
                **DEFAULT_BROWSER_HEADERS,
                "User-Agent": user_agent,
            },
            "nocheckcertificate": os.getenv("YTDLP_NO_CHECK_CERT", "0") == "1",
            "noplaylist": True,
            "socket_timeout": socket_timeout,
            "retries": retries,
            "fragment_retries": max(1, retries),
            "concurrent_fragment_downloads": 4 if _IS_CLOUD_LOW_RAM else 8,
            "http_chunk_size": (4 if _IS_CLOUD_LOW_RAM else 10) * 1024 * 1024,
            "buffersize": (256 if _IS_CLOUD_LOW_RAM else 1024) * 1024,
            "geo_bypass": True,
            "ffmpeg_location": get_ffmpeg_path(),
            "extractor_args": extractor_args,
        }

        if use_impersonate and _IMPERSONATE_TARGET is not None:
            opts["impersonate"] = _IMPERSONATE_TARGET

        if has_cookies and cookiefile_path:
            opts["cookiefile"] = cookiefile_path
        elif include_cookies and not IS_CLOUD_ENV and _LOCAL_BROWSER_SOURCE:
            # Local PC automatic browser cookie extraction (--cookies-from-browser)
            opts["cookiesfrombrowser"] = (_LOCAL_BROWSER_SOURCE,)

        runtime_info = probe_runtime_capabilities()
        working_js = runtime_info.get("working_js_runtimes_opts") or detect_js_runtimes()
        if working_js:
            opts["js_runtimes"] = working_js
            opts["remote_components"] = ["ejs:github"]

        proxy = self._get_random_proxy()
        if proxy:
            opts["proxy"] = proxy

        if extra:
            opts.update(extra)

        return opts

    async def _expand_share_redirect(self, url: str) -> str:
        """Follow HTTP redirects on share/short links to get the permanent canonical URL."""
        if not _needs_redirect_expansion(url):
            return url
        try:
            async with httpx.AsyncClient(
                timeout=12.0,
                follow_redirects=True,
                headers=DEFAULT_BROWSER_HEADERS,
            ) as client:
                resp = await client.get(url)
                final_url = str(resp.url)
                # Ignore redirects to login walls
                if any(block in final_url.lower() for block in ("/login", "checkpoint", "challenge")):
                    return url
                if is_safe_public_url(final_url):
                    return final_url
        except Exception:
            pass
        return url

    def _resolve_youtube_sync(self, url: str) -> str:
        """Turn YouTube search / playlist / channel links into a single video URL quickly."""
        try:
            parsed = urlparse(url)
            host = (parsed.netloc or "").lower()
            qs = parse_qs(parsed.query)
        except Exception:
            return url

        is_youtube = "youtube.com" in host or "youtu.be" in host
        if not is_youtube:
            return url

        target: Optional[str] = None
        if parsed.path.startswith("/results") and qs.get("search_query"):
            target = f"ytsearch1:{qs['search_query'][0]}"
        elif qs.get("v"):
            return f"https://www.youtube.com/watch?v={qs['v'][0]}"
        elif (
            parsed.path.startswith("/playlist")
            or parsed.path.startswith("/@")
            or parsed.path.startswith("/channel")
            or parsed.path.startswith("/c/")
        ):
            target = url

        if not target:
            return url

        opts = self._get_base_ydl_opts({
            "extract_flat": "in_playlist",
            "playlistend": 1,
            "skip_download": True,
        })
        with yt_dlp.YoutubeDL(opts) as ydl:
            info = ydl.extract_info(target, download=False)

        for entry in (info or {}).get("entries") or []:
            if not isinstance(entry, dict):
                continue
            vid = entry.get("id")
            entry_url = entry.get("url") or ""
            if entry_url.startswith("http") and "watch" in entry_url:
                return entry_url
            if vid and len(vid) == 11:
                return f"https://www.youtube.com/watch?v={vid}"
        raise ValueError(
            "No se encontraron videos en esa búsqueda o lista. Copia el enlace directo del video."
        )

    async def resolve_url(self, url: str) -> str:
        if not is_safe_public_url(url):
            raise ValueError("URL inválida o no permitida.")
        expanded = await self._expand_share_redirect(url)
        loop = asyncio.get_running_loop()
        return await loop.run_in_executor(None, self._resolve_youtube_sync, expanded)

    async def download_thumbnail(self, thumb_url: Optional[str], stem: str) -> Optional[Path]:
        """Safely download thumbnail image for embedding into MP3/M4A files."""
        if not thumb_url or not is_safe_public_url(thumb_url):
            return None
        try:
            async with httpx.AsyncClient(timeout=10.0, follow_redirects=True) as client:
                resp = await client.get(thumb_url, headers=DEFAULT_BROWSER_HEADERS)
                if resp.status_code != 200 or not resp.content:
                    return None
                ctype = (resp.headers.get("content-type") or "").lower()
                if "image" not in ctype:
                    return None
                ext = "png" if "png" in ctype else "webp" if "webp" in ctype else "jpg"
                out_path = TEMP_DIR / f"{stem}_thumb.{ext}"
                out_path.write_bytes(resp.content)
                return out_path
        except Exception:
            return None

    async def analyze_url(self, url: str, bypass_cache: bool = False) -> Dict[str, Any]:
        """Extract metadata without downloading, using URL sanitization, TTL cache and anti-bot fallbacks."""
        clean_url = sanitize_media_url(url)
        cache_key = extract_cache_key(clean_url)
        now = time.time()

        if not bypass_cache and cache_key in _METADATA_CACHE:
            ts, cached_data = _METADATA_CACHE[cache_key]
            if now - ts < _CACHE_TTL_SECONDS:
                print(f"[extractor] CACHE HIT key={cache_key}")
                return cached_data
            _METADATA_CACHE.pop(cache_key, None)

        platform_info = detect_platform(clean_url)
        resolved_url = await self.resolve_url(clean_url)
        candidates = _build_candidate_urls(resolved_url, clean_url)
        cookie_report = inspect_cookies_file(COOKIES_FILE)
        local_browser = get_local_browser_source()

        # Pre-flight auth check: avoid raw yt-dlp error on Instagram Stories when no session is configured
        if _requires_instagram_auth(clean_url):
            ig_authed = bool(cookie_report.get("platforms", {}).get("instagram", {}).get("authenticated"))
            if not ig_authed and not local_browser and not cookies_manager.has_cookies():
                http_status, structured = build_diagnostic_error(
                    "AUTH_REQUIRED",
                    detail="Instagram Stories requiere una sesión autenticada de Instagram (cookies sessionid/ds_user_id).",
                )
                user_msg = f"{structured['what_happened']} {structured['user_action']}"
                diag = _record_diagnostic(
                    status="auth_required",
                    message=user_msg,
                    error_code="AUTH_REQUIRED",
                    player_client="preflight",
                    used_cookiefile=False,
                    cookie_file_bytes=0,
                    proxy_configured=bool(self._get_random_proxy()),
                )
                diag["structured"] = structured
                raise ExtractionError(user_msg, error_code="AUTH_REQUIRED", http_status=http_status, diagnostic=diag)

        def _build_attempts(cand_list: List[str], is_yt: bool) -> List[Tuple[str, bool, bool, Optional[List[str]], bool, float]]:
            # Each tuple: (url, desktop_ua, use_impersonate, youtube_clients, use_cookies, per_attempt_timeout_s)
            cfg = crypto_cookies.get_settings()
            primary_clients = cfg.get("youtube_player_clients") or ["android_vr", "ios", "web"]
            fallback_clients = cfg.get("youtube_fallback_clients") or ["tv", "web_safari", "mweb"]
            use_imp_cfg = bool(cfg.get("use_impersonate", True))
            prefer_no_ck = bool(cfg.get("prefer_no_cookies_first", True))
            per_timeout_cfg = float(min(20, max(8, int(cfg.get("socket_timeout", 15)))))

            pool_rotations = max(1, len(cookies_manager._raw_pool))
            has_any_cookies = (
                cookies_manager.has_cookies()
                or crypto_cookies.has_cookies()
                or (cookie_report["loaded"] and cookie_report["youtube_session_detected"])
            )
            if is_yt:
                plan: List[Tuple[str, bool, bool, Optional[List[str]], bool, float]] = []
                if prefer_no_ck:
                    # Step 1 (No cookies — preserves sessions)
                    plan.append((cand_list[0], False, False, primary_clients, False, per_timeout_cfg))
                if has_any_cookies:
                    for rot_idx in range(pool_rotations):
                        clients = None if rot_idx == 0 else fallback_clients
                        plan.append((cand_list[0], rot_idx == 0, False, clients, True, per_timeout_cfg))
                if not prefer_no_ck:
                    plan.append((cand_list[0], False, False, primary_clients, False, per_timeout_cfg))
                elif not has_any_cookies:
                    plan.append((cand_list[0], True, False, None, False, per_timeout_cfg))
                return plan

            # Non-YouTube platforms: Step 1 direct, Step 2 rotating cookies fallback
            plan_other: List[Tuple[str, bool, bool, Optional[List[str]], bool, float]] = [
                (cand_list[0], True, use_imp_cfg, None, False, per_timeout_cfg),
            ]
            for rot_idx in range(pool_rotations):
                cand = cand_list[min(rot_idx, len(cand_list) - 1)]
                plan_other.append((cand, True, use_imp_cfg, None, True, per_timeout_cfg))
            return plan_other

        is_youtube = platform_info["id"] == "youtube"
        proxy_configured = bool(self._get_random_proxy())
        _, cookie_bytes = vault_exists_and_nonempty()
        if cookie_bytes == 0 and cookies_manager.has_cookies():
            cookie_bytes = len(cookies_manager._raw_pool[0].encode("utf-8"))
        winning_client = "auto"
        used_cookies_final = False
        attempts_log: List[Dict[str, Any]] = []

        def _run_single_attempt(
            cand_url: str,
            desktop_ua: bool,
            use_imp: bool,
            yt_clients: Optional[List[str]],
            use_cookies: bool,
            sock_timeout: int,
        ) -> Optional[Dict[str, Any]]:
            with _isolated_cookiefile(use_cookies) as ck_path:
                ydl_opts = self._get_base_ydl_opts(
                    {"skip_download": True},
                    use_desktop_ua=desktop_ua,
                    use_impersonate=use_imp,
                    youtube_clients=yt_clients,
                    include_cookies=use_cookies,
                    cookiefile_path=ck_path if use_cookies else None,
                    socket_timeout=sock_timeout,
                    retries=0,
                )
                try:
                    with yt_dlp.YoutubeDL(ydl_opts) as ydl:
                        return ydl.extract_info(cand_url, download=False)
                except Exception as browser_exc:
                    # Graceful fallback if Windows browser SQLite DB is locked while browser is open
                    if ydl_opts.get("cookiesfrombrowser") and any(
                        tok in str(browser_exc).lower()
                        for tok in ("could not copy", "database", "locked", "dpapi", "permission")
                    ):
                        print(f"[extractor] cookiesfrombrowser bloqueado ({str(browser_exc)[:90]}), reintentando sin DB local...")
                        ydl_opts.pop("cookiesfrombrowser", None)
                        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
                            return ydl.extract_info(cand_url, download=False)
                    raise

        print(
            f"[extractor] analyze url={resolved_url} | cookies_bytes={cookie_bytes} "
            f"yt_auth={cookie_report['youtube_session_detected']} proxy={proxy_configured} | platform={platform_info['id']}"
        )

        info: Optional[Dict[str, Any]] = None
        last_err: Optional[Exception] = None
        timed_out_count = 0
        attempts_plan = _build_attempts(candidates, is_youtube)

        for idx, (cand_url, desktop_ua, use_imp, yt_clients, use_cookies, per_timeout) in enumerate(
            attempts_plan, start=1
        ):
            client_label = ",".join(yt_clients) if yt_clients else "auto"
            t0 = time.monotonic()
            sock_timeout = max(5, int(per_timeout - 2))
            try:
                result = await asyncio.wait_for(
                    asyncio.to_thread(
                        _run_single_attempt,
                        cand_url,
                        desktop_ua,
                        use_imp,
                        yt_clients,
                        use_cookies,
                        sock_timeout,
                    ),
                    timeout=per_timeout,
                )
                elapsed = round(time.monotonic() - t0, 2)
                if result:
                    info = result
                    winning_client = client_label
                    used_cookies_final = bool(use_cookies and cookie_bytes > 0)
                    attempts_log.append({
                        "attempt": idx,
                        "client": client_label,
                        "cookies": used_cookies_final,
                        "elapsed_s": elapsed,
                        "result": "ok",
                    })
                    print(f"[extractor] OK attempt#{idx} clients={client_label} cookies={used_cookies_final} ({elapsed}s)")
                    break
            except asyncio.TimeoutError:
                elapsed = round(time.monotonic() - t0, 2)
                timed_out_count += 1
                attempts_log.append({
                    "attempt": idx,
                    "client": client_label,
                    "cookies": bool(use_cookies and cookie_bytes > 0),
                    "elapsed_s": elapsed,
                    "result": f"timeout_{int(per_timeout)}s",
                })
                print(f"[extractor] TIMEOUT attempt#{idx} clients={client_label} cookies={use_cookies} ({elapsed}s)")
            except Exception as exc:
                elapsed = round(time.monotonic() - t0, 2)
                last_err = exc
                attempts_log.append({
                    "attempt": idx,
                    "client": client_label,
                    "cookies": bool(use_cookies and cookie_bytes > 0),
                    "elapsed_s": elapsed,
                    "result": str(exc)[:120],
                })
                print(f"[extractor] FAIL attempt#{idx} clients={client_label} cookies={use_cookies} ({elapsed}s): {str(exc)[:180]}")

        if info is None:
            if last_err is None and timed_out_count > 0:
                msg = (
                    f"Tiempo de espera agotado tras {len(attempts_plan)} motores ({', '.join(a['client'] for a in attempts_log)}). "
                    "La IP compartida de Render está siendo limitada por YouTube o las cookies expiraron."
                )
                diag = _record_diagnostic(
                    status="timeout",
                    message=msg,
                    error_code="timeout",
                    player_client=",".join(a["client"] for a in attempts_log),
                    used_cookiefile=cookie_bytes > 0,
                    cookie_file_bytes=cookie_bytes,
                    proxy_configured=proxy_configured,
                    attempts=attempts_log,
                )
                raise ExtractionError(msg, error_code="timeout", http_status=504, diagnostic=diag)

            msg = str(last_err or "No se obtuvo información multimedia del enlace.")
            runtime_info = probe_runtime_capabilities()
            po_ready = bool(runtime_info.get("po_token_provider", {}).get("installed"))
            err_code, http_status, structured = classify_raw_error(
                msg,
                cookies_loaded=bool(cookie_report["loaded"]),
                yt_session_detected=bool(cookie_report["youtube_session_detected"]),
                po_token_provider_available=po_ready,
            )
            user_msg = f"{structured['what_happened']} {structured['user_action']}"
            diag = _record_diagnostic(
                status=err_code.lower(),
                message=user_msg,
                error_code=err_code,
                player_client=",".join(a["client"] for a in attempts_log) if attempts_log else None,
                used_cookiefile=cookie_bytes > 0,
                cookie_file_bytes=cookie_bytes,
                proxy_configured=proxy_configured,
                attempts=attempts_log,
            )
            diag["structured"] = structured
            raise ExtractionError(user_msg, error_code=err_code, http_status=http_status, diagnostic=diag)

        # Preserve carousel entries before flattening
        original_entries = info.get("entries") if isinstance(info.get("entries"), list) else None

        if original_entries:
            for entry in original_entries:
                if isinstance(entry, dict) and entry.get("formats"):
                    info = entry
                    break

        canonical_url = info.get("webpage_url") or resolved_url
        if not is_safe_public_url(canonical_url):
            canonical_url = resolved_url

        duration = int(info.get("duration") or 0)
        title = info.get("title") or "Sin título"
        uploader = info.get("uploader") or info.get("channel") or info.get("creator") or "Desconocido"
        thumbnail = info.get("thumbnail") or ""
        view_count = info.get("view_count")
        upload_date = info.get("upload_date")

        raw_formats = info.get("formats") or []

        video_formats: List[Dict[str, Any]] = []
        audio_formats: List[Dict[str, Any]] = []
        image_formats: List[Dict[str, Any]] = []

        # 1. Process Video Formats (prefer H.264/avc1 at same resolution for 100% iPhone/WhatsApp playback & 0-CPU remux)
        seen_res: Dict[Tuple[int, int, str, bool], int] = {}
        for f in raw_formats:
            vcodec = f.get("vcodec") or "none"
            acodec = f.get("acodec") or "none"
            height = f.get("height")
            ext = f.get("ext") or "mp4"
            filesize = f.get("filesize") or f.get("filesize_approx") or 0
            fps = int(f.get("fps") or 30)
            format_id = str(f.get("format_id") or "")
            format_note = str(f.get("format_note") or "")

            is_watermarked = "watermark" in format_note.lower() and "no" not in format_note.lower()

            if vcodec != "none" and height and height >= 144 and not is_watermarked:
                badge = f"{height}p"
                if height >= 2160:
                    badge = f"4K Ultra HD{' 60fps' if fps >= 50 else ''}"
                elif height >= 1440:
                    badge = f"2K QHD{' 60fps' if fps >= 50 else ''}"
                elif height >= 1080:
                    badge = f"1080p Full HD{' 60fps' if fps >= 50 else ''}"
                elif height >= 720:
                    badge = f"720p HD{' 60fps' if fps >= 50 else ''}"

                if not filesize and duration and f.get("tbr"):
                    filesize = int((f["tbr"] * 1024 / 8) * duration)
                size_mb = round(filesize / (1024 * 1024), 1) if filesize else None

                has_audio = acodec != "none"
                vcodec_short = vcodec.split(".")[0].lower()
                is_h264 = vcodec_short in ("avc1", "h264")
                unique_key = (height, 60 if fps >= 50 else 30, ext, has_audio)
                entry = {
                    "format_id": format_id,
                    "quality_label": badge,
                    "height": height,
                    "fps": fps,
                    "ext": ext,
                    "vcodec": vcodec_short,
                    "acodec": acodec.split(".")[0] if has_audio else "none",
                    "size_mb": size_mb,
                    "has_audio": has_audio,
                    "needs_merge": not has_audio,
                    "note": format_note or ext.upper(),
                    "url": f.get("url") if has_audio else None,
                }
                if unique_key not in seen_res:
                    seen_res[unique_key] = len(video_formats)
                    video_formats.append(entry)
                elif is_h264:
                    # Replace non-H.264 (e.g. AV1/VP9) with H.264 at the exact same resolution for universal mobile playback
                    prev_idx = seen_res[unique_key]
                    if video_formats[prev_idx].get("vcodec") not in ("avc1", "h264"):
                        video_formats[prev_idx] = entry

        if not video_formats:
            for f in raw_formats:
                vcodec = f.get("vcodec") or "none"
                height = f.get("height") or 0
                if vcodec != "none" and height >= 144:
                    acodec = f.get("acodec") or "none"
                    ext = f.get("ext") or "mp4"
                    video_formats.append({
                        "format_id": str(f.get("format_id") or ""),
                        "quality_label": f"{height}p",
                        "height": height,
                        "fps": int(f.get("fps") or 30),
                        "ext": ext,
                        "size_mb": None,
                        "has_audio": acodec != "none",
                        "note": str(f.get("format_note") or ext.upper()),
                        "url": f.get("url") if acodec != "none" else None,
                    })

        video_formats.sort(
            key=lambda x: (
                x["height"],
                1 if x["fps"] >= 50 else 0,
                1 if x["ext"] == "mp4" else 0,
                1 if x["has_audio"] else 0,
            ),
            reverse=True,
        )

        # 2. Process Audio Formats
        audio_presets = [
            {"label": "MP3 Studio Master", "bitrate": "320k", "ext": "mp3", "kbps": 320},
            {"label": "MP3 High Fidelity", "bitrate": "256k", "ext": "mp3", "kbps": 256},
            {"label": "MP3 Estándar", "bitrate": "192k", "ext": "mp3", "kbps": 192},
            {"label": "M4A / AAC Nativo", "bitrate": "160k", "ext": "m4a", "kbps": 160},
            {"label": "FLAC Sin Pérdida", "bitrate": "lossless", "ext": "flac", "kbps": 900},
            {"label": "WAV Sin Comprimir", "bitrate": "lossless", "ext": "wav", "kbps": 1411},
        ]
        for preset in audio_presets:
            est_size = (
                round((preset["kbps"] * 1000 / 8 * duration) / (1024 * 1024), 1)
                if duration
                else None
            )
            audio_formats.append({
                "label": preset["label"],
                "ext": preset["ext"],
                "bitrate": preset["bitrate"],
                "size_mb": est_size,
            })

        # 3. Process Images / Thumbnails / Carousel items
        if original_entries:
            for idx, entry in enumerate(original_entries):
                if not isinstance(entry, dict):
                    continue
                img_url = entry.get("url") or entry.get("thumbnail")
                if img_url and is_safe_public_url(img_url):
                    image_formats.append({
                        "label": f"Imagen Carrusel #{idx + 1}",
                        "url": img_url,
                        "ext": "jpg",
                        "width": entry.get("width"),
                        "height": entry.get("height"),
                    })
        elif thumbnail:
            image_formats.append({
                "label": "Miniatura Original HD",
                "url": thumbnail,
                "ext": "jpg",
                "width": 1920,
                "height": 1080,
            })

        # 4. Smart preview object
        progressive_mp4 = next(
            (vf["url"] for vf in video_formats if vf.get("has_audio") and vf.get("url") and vf.get("ext") == "mp4"),
            None,
        )
        direct_video_url = progressive_mp4 or next(
            (vf["url"] for vf in video_formats if vf.get("has_audio") and vf.get("url")),
            None,
        )
        embed_url = build_embed_url(canonical_url, info)

        if direct_video_url:
            preview = {"type": "video", "direct_video_url": direct_video_url, "embed_url": embed_url}
        elif embed_url:
            preview = {"type": "embed", "direct_video_url": None, "embed_url": embed_url}
        else:
            preview = {"type": "image", "direct_video_url": None, "embed_url": None}

        # 5. Smart mode detection (audio / image / video)
        lower_url = url.lower()
        if any(hint in lower_url for hint in AUDIO_ONLY_HINTS) or (not video_formats and audio_formats):
            suggested_mode = "audio"
        elif not video_formats and image_formats:
            suggested_mode = "image"
        else:
            suggested_mode = "video"

        ok_diag = _record_diagnostic(
            status="ok",
            message=f"Extracción exitosa ({title[:80]})",
            error_code=None,
            player_client=winning_client,
            used_cookiefile=used_cookies_final,
            cookie_file_bytes=cookie_bytes,
            proxy_configured=proxy_configured,
            attempts=attempts_log,
        )

        payload = {
            "canonical_url": canonical_url,
            "title": title,
            "uploader": uploader,
            "duration": duration,
            "duration_formatted": self._format_duration(duration),
            "thumbnail": thumbnail,
            "platform": platform_info,
            "view_count": view_count,
            "upload_date": upload_date,
            "video_formats": video_formats[:10],
            "audio_formats": audio_formats,
            "image_formats": image_formats,
            "is_direct_streamable": bool(direct_video_url),
            "preview": preview,
            "suggested_mode": suggested_mode,
            "diagnostic": ok_diag,
        }

        if len(_METADATA_CACHE) >= _CACHE_MAX_ENTRIES:
            oldest_key = min(_METADATA_CACHE, key=lambda k: _METADATA_CACHE[k][0])
            _METADATA_CACHE.pop(oldest_key, None)
        _METADATA_CACHE[cache_key] = (time.time(), payload)
        return payload

    def _format_duration(self, seconds: int) -> str:
        if not seconds:
            return "00:00"
        m, s = divmod(int(seconds), 60)
        h, m = divmod(m, 60)
        if h > 0:
            return f"{h:02d}:{m:02d}:{s:02d}"
        return f"{m:02d}:{s:02d}"

    async def download_media(
        self,
        url: str,
        format_id: Optional[str] = None,
        extract_audio: bool = False,
        progress_callback: Optional[Callable] = None,
    ) -> Tuple[Path, Dict[str, Any]]:
        """Download requested stream (always merging audio for video) with multi-candidate retries."""
        loop = asyncio.get_running_loop()
        clean_url = sanitize_media_url(url)
        resolved_url = await self.resolve_url(clean_url)
        candidates = _build_candidate_urls(resolved_url, clean_url)
        out_template = str(TEMP_DIR / "%(id)s.%(ext)s")

        def hook(d):
            if not progress_callback:
                return
            try:
                status = d.get("status")
                if status == "downloading":
                    total = d.get("total_bytes") or d.get("total_bytes_estimate") or 0
                    downloaded = d.get("downloaded_bytes") or 0
                    pct = (downloaded / total * 100.0) if total > 0 else 0
                    speed = d.get("_speed_str", "")
                    eta = d.get("_eta_str", "")
                    asyncio.run_coroutine_threadsafe(
                        progress_callback(pct, f"Descargando: {pct:.1f}% ({speed})", speed, eta),
                        loop,
                    )
                elif status == "finished":
                    asyncio.run_coroutine_threadsafe(
                        progress_callback(100.0, "Descarga completada. Preparando procesamiento..."),
                        loop,
                    )
            except Exception:
                pass

        ydl_opts: Dict[str, Any] = {
            "outtmpl": out_template,
            "progress_hooks": [hook],
            "merge_output_format": "mp4",
        }

        if extract_audio:
            ydl_opts["format"] = "bestaudio[ext=m4a]/bestaudio/best"
        elif format_id:
            # Prefer single progressive stream when format_id already includes audio (much faster for 720p/480p/360p!)
            ydl_opts["format"] = (
                f"{format_id}[acodec!=none]/"
                f"{format_id}+bestaudio[ext=m4a]/"
                f"{format_id}+bestaudio/"
                f"{format_id}/"
                "bestvideo[ext=mp4]+bestaudio[ext=m4a]/best[ext=mp4]/best"
            )
        else:
            # Prefer H.264 + AAC MP4 so videos play natively in iPhone Photos, Android & WhatsApp with 0-CPU remux
            ydl_opts["format"] = (
                "best[format_id*=no-watermark]/"
                "bestvideo[ext=mp4][vcodec^=avc1]+bestaudio[ext=m4a]/"
                "bestvideo[ext=mp4]+bestaudio[ext=m4a]/"
                "bestvideo+bestaudio/"
                "best[ext=mp4]/best"
            )

        is_youtube = detect_platform(clean_url)["id"] == "youtube"

        def _run_dl() -> Tuple[Path, Dict[str, Any]]:
            last_err: Optional[Exception] = None
            pool_rotations = max(1, len(cookies_manager._raw_pool))
            if is_youtube:
                # Step 1 (No cookies — preserves sessions): android_vr, ios, web
                attempts: List[Tuple[str, bool, bool, Optional[List[str]], bool]] = [
                    (candidates[0], False, False, ["android_vr", "ios", "web"], False),
                ]
                # Step 2 (Fallback with circular cookie rotation per attempt)
                for rot_idx in range(pool_rotations):
                    clients = None if rot_idx == 0 else ["tv", "web_safari", "mweb"]
                    attempts.append((candidates[0], rot_idx == 0, False, clients, True))
            else:
                attempts = [(candidates[0], True, True, None, False)]
                for rot_idx in range(pool_rotations):
                    cand = candidates[min(rot_idx, len(candidates) - 1)]
                    attempts.append((cand, True, True, None, True))

            for cand_url, desktop_ua, use_imp, yt_clients, use_cookies in attempts:
                with _isolated_cookiefile(use_cookies) as ck_path:
                    try:
                        full_opts = self._get_base_ydl_opts(
                            ydl_opts,
                            use_desktop_ua=desktop_ua,
                            use_impersonate=use_imp,
                            youtube_clients=yt_clients,
                            include_cookies=use_cookies,
                            cookiefile_path=ck_path if use_cookies else None,
                            socket_timeout=15,
                            retries=2,
                        )
                        with yt_dlp.YoutubeDL(full_opts) as ydl:
                            info = ydl.extract_info(cand_url, download=True)
                            if isinstance(info, dict) and info.get("entries"):
                                for entry in info["entries"]:
                                    if isinstance(entry, dict):
                                        info = entry
                                        break
                            filename = ydl.prepare_filename(info)
                            base, _ = os.path.splitext(filename)
                            for candidate in (
                                filename,
                                f"{base}.mp4",
                                f"{base}.mkv",
                                f"{base}.webm",
                                f"{base}.m4a",
                            ):
                                if os.path.exists(candidate):
                                    return Path(candidate), info
                            return Path(filename), info
                    except Exception as exc:
                        last_err = exc
            if last_err:
                raise last_err
            raise RuntimeError("No se pudo descargar el contenido multimedia.")

        return await loop.run_in_executor(None, _run_dl)


extractor = MediaExtractor()
