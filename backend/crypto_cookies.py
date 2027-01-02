"""
Centralized encrypted cookie & anti-block settings store for vVideosdownloaderPro.
- Uses Fernet (AES-128-CBC + HMAC-SHA256) with MASTER_KEY from environment.
- Supports encrypting Netscape cookies.txt into cookies.enc (or memory) and decrypting
  exclusively in memory or isolated ephemeral temp files cleaned in finally.
- Never crashes FastAPI startup if MASTER_KEY is missing/invalid; logs a clear warning
  and only raises when an encrypted save/decrypt operation is explicitly requested.
"""

import base64
import datetime
import hashlib
import hmac
import json
import os
import secrets
import tempfile
import threading
import time
import uuid
from collections import defaultdict, deque
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Dict, Iterator, List, Optional, Tuple

from cryptography.fernet import Fernet, InvalidToken

from config import BASE_DIR, IS_CLOUD_ENV

ENCRYPTED_COOKIES_FILE = BASE_DIR / "cookies.enc"
SETTINGS_FILE = BASE_DIR / ".anti_block_settings.json"
NETSCAPE_HEADER = "# Netscape HTTP Cookie File"

# Strict allowlist: NEVER store or process cookies from banking, email, cloud (AWS/Render/GitHub), or unrelated sites
ALLOWED_MEDIA_DOMAIN_SUFFIXES = (
    "youtube.com",
    "youtu.be",
    "instagram.com",
    "facebook.com",
    "fb.watch",
    "tiktok.com",
    "x.com",
    "twitter.com",
    "pinterest.com",
    "reddit.com",
    "vimeo.com",
    "twitch.tv",
    "soundcloud.com",
    "dailymotion.com",
    "threads.net",
)

# Only allow specific Google auth/session cookies strictly required by YouTube on root .google.com (never Gmail/Drive/Cloud OSID/COMPASS)
ALLOWED_GOOGLE_YT_COOKIE_NAMES = {
    "SID", "HSID", "SSID", "APISID", "SAPISID", "SIDCC", "NID", "AEC",
    "__Secure-1PSID", "__Secure-3PSID", "__Secure-1PAPISID", "__Secure-3PAPISID",
    "__Secure-1PSIDTS", "__Secure-3PSIDTS", "__Secure-1PSIDCC", "__Secure-3PSIDCC",
}


def filter_media_only_netscape(raw_text: str) -> Tuple[str, int, int]:
    """
    Strip ALL non-media cookies (GitHub, AWS, Gmail, Render, PayPal, banks, etc.) and deduplicate
    entries by (domain, path, name) keeping the latest entry.
    Returns (clean_netscape_text, kept_count, discarded_count).
    """
    text = (raw_text or "").replace("\r\n", "\n")
    dedup: Dict[Tuple[str, str, str], str] = {}
    discarded = 0

    for line in text.splitlines():
        s = line.strip()
        if not s or s.startswith("#"):
            continue
        parts = line.split("\t")
        if len(parts) < 7:
            discarded += 1
            continue
        domain = parts[0].strip().lower()
        clean_dom = domain.lstrip(".")
        path = parts[2].strip() or "/"
        name = parts[5].strip()

        is_media = any(clean_dom == suf or clean_dom.endswith("." + suf) for suf in ALLOWED_MEDIA_DOMAIN_SUFFIXES)
        is_yt_google = (clean_dom in ("google.com", "google.com.ar") and path == "/" and name in ALLOWED_GOOGLE_YT_COOKIE_NAMES)

        if is_media or is_yt_google:
            dedup[(domain, path, name)] = "\t".join(parts[:7])
        else:
            discarded += 1

    lines = [NETSCAPE_HEADER, *dedup.values()]
    return "\n".join(lines) + "\n", len(dedup), discarded

# Default runtime anti-block settings (configurable live via POST /api/admin/settings)
DEFAULT_ANTI_BLOCK_SETTINGS: Dict[str, Any] = {
    "impersonate_browser": "chrome",
    "use_impersonate": True,
    "youtube_player_clients": ["android_vr", "ios", "web"],
    "youtube_fallback_clients": ["tv", "web_safari", "mweb"],
    "max_retries": 2,
    "socket_timeout": 15,
    "prefer_no_cookies_first": True,
}


class CryptoCookieError(RuntimeError):
    """Raised when MASTER_KEY is missing/invalid or encrypted cookie payload fails verification."""


class CryptoCookiesStore:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._fernet: Optional[Fernet] = None
        self._key_error: Optional[str] = None
        self._encrypted_blob: Optional[bytes] = None
        self._updated_at: Optional[str] = None
        self._settings: Dict[str, Any] = dict(DEFAULT_ANTI_BLOCK_SETTINGS)

        # In-memory brute-force protection for POST /api/admin/auth (max 5 fails / 5 min per IP)
        self._auth_failures: Dict[str, deque[float]] = defaultdict(deque)
        # Signed session tokens (token -> expiry epoch)
        self._sessions: Dict[str, float] = {}
        self._session_ttl_seconds = int(os.getenv("ADMIN_SESSION_TTL", "43200"))  # 12h default

        self._init_fernet()
        self._load_persisted_settings()

    def _init_fernet(self) -> None:
        try:
            from dotenv import load_dotenv
            load_dotenv(BASE_DIR / ".env", override=False)
            load_dotenv(BASE_DIR.parent / ".env", override=False)
        except Exception:
            pass
        raw_key = os.getenv("MASTER_KEY", "").strip().strip('"').strip("'")
        if not raw_key:
            self._fernet = None
            self._key_error = (
                "MASTER_KEY no está configurada en las variables de entorno. "
                "El servidor sigue operativo, pero el cifrado/descifrado de cookies.enc requiere MASTER_KEY."
            )
            print(f"[crypto_cookies] AVISO: {self._key_error}")
            return

        try:
            # 1) Native 32-byte url-safe base64 Fernet key
            self._fernet = Fernet(raw_key.encode("utf-8"))
            self._key_error = None
        except Exception:
            try:
                # 2) Deterministic SHA-256 -> Fernet key derivation for passphrase/custom MASTER_KEY
                derived = base64.urlsafe_b64encode(hashlib.sha256(raw_key.encode("utf-8")).digest())
                self._fernet = Fernet(derived)
                self._key_error = None
            except Exception as exc:
                self._fernet = None
                self._key_error = f"MASTER_KEY inválida: {exc}"
                print(f"[crypto_cookies] ERROR: {self._key_error}")

    def _require_fernet(self) -> Fernet:
        if self._fernet is None:
            # Re-check env in case it was injected dynamically during tests
            self._init_fernet()
        if self._fernet is None:
            raise CryptoCookieError(
                self._key_error or "MASTER_KEY no está configurada o es inválida."
            )
        return self._fernet

    def get_key_status(self) -> Tuple[bool, Optional[str]]:
        return self._fernet is not None, self._key_error

    # ------------------------------------------------------------------
    # Startup bootstrap (called from FastAPI lifespan)
    # ------------------------------------------------------------------
    def bootstrap_on_startup(self) -> Optional[str]:
        """
        Load existing cookies.enc into memory (if MASTER_KEY is valid) and return
        decrypted plaintext solely to warm CookiesManager in memory, never crashing boot.
        """
        if not ENCRYPTED_COOKIES_FILE.exists():
            return None
        try:
            blob = ENCRYPTED_COOKIES_FILE.read_bytes()
            if not blob:
                return None
            with self._lock:
                self._encrypted_blob = blob
                mtime = datetime.datetime.fromtimestamp(
                    ENCRYPTED_COOKIES_FILE.stat().st_mtime, tz=datetime.timezone.utc
                )
                self._updated_at = mtime.isoformat()
            return self.decrypt_to_memory()
        except Exception as exc:
            print(f"[crypto_cookies] AVISO en arranque al leer cookies.enc: {exc}")
            return None

    # ------------------------------------------------------------------
    # Netscape validation, Fernet encryption & ephemeral decryption
    # ------------------------------------------------------------------
    @staticmethod
    def validate_and_normalize_netscape(raw_text: str) -> Tuple[str, int, int]:
        text = (raw_text or "").replace("\r\n", "\n").strip()
        if not text:
            raise ValueError("El contenido de cookies.txt está vacío.")

        # Support multi-account blocks separated by ---COOKIE_SPLIT--- while filtering each block strictly
        blocks = text.split("---COOKIE_SPLIT---")
        clean_blocks: List[str] = []
        total_kept = 0
        total_discarded = 0
        for blk in blocks:
            cleaned, kept, discarded = filter_media_only_netscape(blk)
            total_discarded += discarded
            if kept > 0:
                clean_blocks.append(cleaned.strip())
                total_kept += kept

        if total_kept == 0:
            raise ValueError(
                "No se encontraron cookies válidas de plataformas multimedia (YouTube, Instagram, TikTok, Facebook, X, Pinterest)."
            )

        return ("\n---COOKIE_SPLIT---\n".join(clean_blocks) + "\n"), total_kept, total_discarded

    def encrypt_and_store(self, raw_netscape_text: str) -> Dict[str, Any]:
        """Filter to media-only cookies, validate Netscape format, encrypt with MASTER_KEY & persist cookies.enc."""
        normalized, kept_count, discarded_count = self.validate_and_normalize_netscape(raw_netscape_text)
        fernet = self._require_fernet()
        token_bytes = fernet.encrypt(normalized.encode("utf-8"))
        now_iso = datetime.datetime.now(datetime.timezone.utc).isoformat()

        with self._lock:
            self._encrypted_blob = token_bytes
            self._updated_at = now_iso

        try:
            ENCRYPTED_COOKIES_FILE.write_bytes(token_bytes)
            try:
                os.chmod(ENCRYPTED_COOKIES_FILE, 0o600)
            except OSError:
                pass
        except OSError as exc:
            print(f"[crypto_cookies] AVISO: no se pudo persistir cookies.enc en disco (queda en memoria): {exc}")

        return {
            "encrypted_bytes": len(token_bytes),
            "cookie_lines": kept_count,
            "discarded_lines": discarded_count,
            "updated_at": now_iso,
            "normalized_text": normalized,
        }

    def decrypt_to_memory(self) -> Optional[str]:
        """Decrypt cookies exclusively in memory; raises CryptoCookieError if MASTER_KEY is invalid."""
        with self._lock:
            blob = self._encrypted_blob
        if blob is None and ENCRYPTED_COOKIES_FILE.exists():
            try:
                blob = ENCRYPTED_COOKIES_FILE.read_bytes()
            except OSError:
                blob = None
        if not blob:
            return None

        fernet = self._require_fernet()
        try:
            return fernet.decrypt(blob).decode("utf-8")
        except InvalidToken as exc:
            raise CryptoCookieError(
                "No se pudo descifrar cookies.enc: MASTER_KEY no coincide o el archivo está corrupto."
            ) from exc

    @contextmanager
    def ephemeral_cookie_file(self) -> Iterator[Optional[str]]:
        """
        Decrypt cookies into an isolated ephemeral file for yt-dlp and guarantee deletion in finally.
        """
        plaintext = self.decrypt_to_memory()
        if not plaintext:
            yield None
            return

        tmp_dir = Path("/tmp") if os.name != "nt" and Path("/tmp").exists() else Path(tempfile.gettempdir())
        tmp_path = tmp_dir / f"ytdlp_enc_{uuid.uuid4().hex}.txt"
        try:
            tmp_path.write_text(plaintext, encoding="utf-8", newline="\n")
            try:
                os.chmod(tmp_path, 0o600)
            except OSError:
                pass
            yield str(tmp_path)
        finally:
            try:
                if tmp_path.exists():
                    tmp_path.unlink()
            except OSError:
                pass

    def clear_cookies(self) -> None:
        with self._lock:
            self._encrypted_blob = None
            self._updated_at = None
        try:
            if ENCRYPTED_COOKIES_FILE.exists():
                ENCRYPTED_COOKIES_FILE.unlink()
        except OSError:
            pass

    def has_cookies(self) -> bool:
        with self._lock:
            if self._encrypted_blob:
                return True
        return ENCRYPTED_COOKIES_FILE.exists() and ENCRYPTED_COOKIES_FILE.stat().st_size > 0

    def get_updated_at(self) -> Optional[str]:
        with self._lock:
            return self._updated_at

    # ------------------------------------------------------------------
    # PIN Authentication, Brute-Force Guard & Signed Sessions
    # ------------------------------------------------------------------
    def _signing_secret(self) -> bytes:
        secret = (
            os.getenv("ADMIN_TOKEN", "").strip()
            or os.getenv("MASTER_KEY", "").strip()
            or os.getenv("ADMIN_PIN", "").strip()
            or "vvideo-ephemeral-session"
        )
        return hashlib.sha256(secret.encode("utf-8")).digest()

    def verify_pin_with_ratelimit(self, pin: str, client_ip: str) -> Tuple[bool, str, int]:
        """Validate PIN against ADMIN_PIN with 5-attempts / 300s rate limit per IP."""
        expected_pin = os.getenv("ADMIN_PIN", "").strip()
        if not expected_pin:
            return False, "ADMIN_PIN no está configurado en el servidor.", 503

        now = time.monotonic()
        with self._lock:
            bucket = self._auth_failures[client_ip]
            while bucket and now - bucket[0] > 300.0:
                bucket.popleft()
            if len(bucket) >= 5:
                return False, "Demasiados intentos fallidos. Espera 5 minutos.", 429

        if not pin or not hmac.compare_digest(pin.strip(), expected_pin):
            with self._lock:
                self._auth_failures[client_ip].append(now)
            return False, "PIN incorrecto.", 401

        with self._lock:
            self._auth_failures.pop(client_ip, None)
        return True, "OK", 200

    def issue_session_token(self) -> str:
        nonce = secrets.token_urlsafe(24)
        exp = int(time.time()) + self._session_ttl_seconds
        payload = f"{nonce}.{exp}"
        sig = hmac.new(self._signing_secret(), payload.encode("utf-8"), hashlib.sha256).hexdigest()[:32]
        token = f"{payload}.{sig}"
        with self._lock:
            # Prune expired tokens
            now = time.time()
            self._sessions = {k: v for k, v in self._sessions.items() if v > now}
            self._sessions[token] = float(exp)
        return token

    def validate_session_or_admin_token(
        self,
        bearer_token: Optional[str] = None,
        cookie_token: Optional[str] = None,
        admin_header: Optional[str] = None,
    ) -> bool:
        # 1. Direct ADMIN_TOKEN header match (if configured)
        env_admin = os.getenv("ADMIN_TOKEN", "").strip()
        if env_admin and admin_header and hmac.compare_digest(admin_header.strip(), env_admin):
            return True

        # 2. Signed session token via Authorization Bearer or HttpOnly cookie
        candidate = (bearer_token or "").strip() or (cookie_token or "").strip()
        if not candidate:
            return False

        parts = candidate.split(".")
        if len(parts) != 3:
            return False
        nonce, exp_str, sig = parts
        try:
            exp_ts = int(exp_str)
        except ValueError:
            return False
        if time.time() > exp_ts:
            with self._lock:
                self._sessions.pop(candidate, None)
            return False

        expected_sig = hmac.new(
            self._signing_secret(), f"{nonce}.{exp_str}".encode("utf-8"), hashlib.sha256
        ).hexdigest()[:32]
        return hmac.compare_digest(sig, expected_sig)

    def revoke_session_token(self, token: Optional[str]) -> None:
        if not token:
            return
        with self._lock:
            self._sessions.pop(token.strip(), None)

    # ------------------------------------------------------------------
    # Anti-Block Runtime Settings
    # ------------------------------------------------------------------
    def _load_persisted_settings(self) -> None:
        if not SETTINGS_FILE.exists():
            return
        try:
            raw = json.loads(SETTINGS_FILE.read_text(encoding="utf-8"))
            if isinstance(raw, dict):
                self._settings.update(raw)
        except Exception:
            pass

    def get_settings(self) -> Dict[str, Any]:
        with self._lock:
            return dict(self._settings)

    def update_settings(self, updates: Dict[str, Any]) -> Dict[str, Any]:
        allowed_clients = {"android_vr", "ios", "web", "tv", "web_safari", "mweb", "android", "visionos", "web_creator"}
        allowed_impersonate = {"chrome", "chrome124", "safari", "edge", "firefox", "none", ""}

        with self._lock:
            if "use_impersonate" in updates and isinstance(updates["use_impersonate"], bool):
                self._settings["use_impersonate"] = updates["use_impersonate"]
            if "impersonate_browser" in updates and isinstance(updates["impersonate_browser"], str):
                b = updates["impersonate_browser"].strip().lower()
                if b in allowed_impersonate:
                    self._settings["impersonate_browser"] = b or "chrome"
            if "youtube_player_clients" in updates and isinstance(updates["youtube_player_clients"], list):
                cleaned = [str(c).strip().lower() for c in updates["youtube_player_clients"] if str(c).strip().lower() in allowed_clients]
                if cleaned:
                    self._settings["youtube_player_clients"] = cleaned
            if "youtube_fallback_clients" in updates and isinstance(updates["youtube_fallback_clients"], list):
                cleaned_fb = [str(c).strip().lower() for c in updates["youtube_fallback_clients"] if str(c).strip().lower() in allowed_clients]
                if cleaned_fb:
                    self._settings["youtube_fallback_clients"] = cleaned_fb
            if "max_retries" in updates:
                try:
                    self._settings["max_retries"] = max(0, min(5, int(updates["max_retries"])))
                except (TypeError, ValueError):
                    pass
            if "socket_timeout" in updates:
                try:
                    self._settings["socket_timeout"] = max(5, min(60, int(updates["socket_timeout"])))
                except (TypeError, ValueError):
                    pass
            if "prefer_no_cookies_first" in updates and isinstance(updates["prefer_no_cookies_first"], bool):
                self._settings["prefer_no_cookies_first"] = updates["prefer_no_cookies_first"]

            snapshot = dict(self._settings)

        try:
            SETTINGS_FILE.write_text(json.dumps(snapshot, indent=2), encoding="utf-8")
        except OSError:
            pass
        return snapshot


# Global singleton
crypto_cookies = CryptoCookiesStore()
