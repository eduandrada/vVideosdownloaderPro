import base64
import ipaddress
import os
import shutil
from pathlib import Path
from urllib.parse import urlparse

# Single source of truth for backend version
APP_VERSION = "2.0.0 Beta Edition"

# Environment detection (Local PC vs Cloud Render)
IS_CLOUD_ENV = os.getenv("RENDER", "").lower() == "true"
SUPPORTED_LOCAL_BROWSERS = ("chrome", "edge", "brave", "firefox")

# Paths
BASE_DIR = Path(__file__).resolve().parent
TEMP_DIR = BASE_DIR / "temp"
TEMP_DIR.mkdir(parents=True, exist_ok=True)
_cookies_env = os.getenv("COOKIES_PATH", "").strip()
COOKIES_FILE = Path(_cookies_env) if _cookies_env else BASE_DIR / "cookies.txt"
COOKIES_FILE.parent.mkdir(parents=True, exist_ok=True)
USER_AGENT_FILE = BASE_DIR / "cookies_ua.txt"

# TTL for temporary files (in seconds) - 15 minutes default
FILE_TTL_SECONDS = int(os.getenv("FILE_TTL_SECONDS", "900"))

# Limits
MAX_COOKIES_SIZE_BYTES = int(os.getenv("MAX_COOKIES_SIZE_BYTES", str(2 * 1024 * 1024)))
MAX_CONCURRENT_TASKS = int(os.getenv("MAX_CONCURRENT_TASKS", "3"))

# Allowed origins for CORS (comma-separated via env var)
_DEFAULT_ORIGINS = [
    "http://localhost:3000",
    "http://127.0.0.1:3000",
    "http://localhost:5173",
    "http://127.0.0.1:5173",
]
_env_origins = os.getenv("ALLOWED_ORIGINS", "").strip()
if _env_origins:
    ALLOWED_ORIGINS = [o.strip() for o in _env_origins.split(",") if o.strip()]
else:
    ALLOWED_ORIGINS = _DEFAULT_ORIGINS

# User agent rotation list for anti-blocking
USER_AGENTS = [
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/133.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/132.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:135.0) Gecko/20100101 Firefox/135.0",
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/132.0.0.0 Safari/537.36",
    "Mozilla/5.0 (iPhone; CPU iPhone OS 18_2 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/18.2 Mobile/15E148 Safari/604.1",
]


def is_safe_public_url(url: str) -> bool:
    """Validate URL uses http/https and does not target private/loopback hosts."""
    if not url or not isinstance(url, str):
        return False
    try:
        parsed = urlparse(url.strip())
    except Exception:
        return False

    if parsed.scheme not in ("http", "https"):
        return False

    host = (parsed.hostname or "").strip().lower()
    if not host:
        return False

    if host in ("localhost", "0.0.0.0") or host.endswith(".local") or host.endswith(".internal"):
        return False

    try:
        ip = ipaddress.ip_address(host)
        if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved or ip.is_multicast:
            return False
    except ValueError:
        # Hostname is a domain name, not a raw IP literal.
        pass

    return True


def get_ffmpeg_path() -> str:
    """Find system ffmpeg or fallback to imageio_ffmpeg bundled binary."""
    system_ffmpeg = shutil.which("ffmpeg")
    if system_ffmpeg:
        return system_ffmpeg

    try:
        import imageio_ffmpeg
        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:
        pass

    return "ffmpeg"


def detect_js_runtimes() -> dict[str, dict[str, str]]:
    """Auto-detect installed JS runtimes (Deno, Node.js, QuickJS) for yt-dlp 2026 YouTube EJS."""
    runtimes: dict[str, dict[str, str]] = {}

    deno_candidates = [
        BASE_DIR / ".deno" / "bin" / "deno",
        BASE_DIR / ".deno" / "bin" / "deno.exe",
        Path.home() / ".deno" / "bin" / "deno",
        Path.home() / ".deno" / "bin" / "deno.exe",
    ]
    deno_path = shutil.which("deno")
    if not deno_path:
        for cand in deno_candidates:
            if cand.exists() and cand.is_file():
                deno_path = str(cand)
                break
    if deno_path:
        runtimes["deno"] = {"path": deno_path}

    node_path = shutil.which("node")
    if node_path:
        runtimes["node"] = {"path": node_path}

    qjs_path = shutil.which("qjs") or shutil.which("quickjs")
    if qjs_path:
        runtimes["quickjs"] = {"path": qjs_path}

    return runtimes


def bootstrap_cookies_from_env() -> bool:
    """Optionally load cookies from private COOKIES_TXT_B64 env var into encrypted vault on cold start."""
    b64_val = os.getenv("COOKIES_TXT_B64", "").strip()
    if not b64_val:
        return False
    try:
        from services.cookie_vault import save_encrypted_cookies, vault_exists_and_nonempty
        from services.session_checker import filter_and_deduplicate_netscape_cookies

        has_vault, _ = vault_exists_and_nonempty()
        if has_vault:
            return False

        raw_text = base64.b64decode(b64_val).decode("utf-8", errors="ignore")
        cleaned, stats = filter_and_deduplicate_netscape_cookies(raw_text)
        if stats["kept"] == 0:
            return False
        save_encrypted_cookies(cleaned)
        print(
            f"[cookies] Bootstrap encriptado desde COOKIES_TXT_B64 completado: "
            f"{stats['kept']} cookies activas (descartadas: {stats['dropped_unrelated']} ajenas, "
            f"{stats['dropped_expired']} expiradas, {stats['dropped_duplicates']} duplicadas)."
        )
        return True
    except Exception as exc:
        print(f"[cookies] Aviso: no se pudo cargar COOKIES_TXT_B64 ({exc.__class__.__name__}).")
        return False
