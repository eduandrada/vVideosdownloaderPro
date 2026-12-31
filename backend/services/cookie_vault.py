"""
Encrypted Cookie Vault for vVideosdownloaderPro v5.0.1.
Encrypts filtered Netscape cookies at rest using Fernet (AES-128-CBC + HMAC-SHA256)
so plaintext session tokens are NEVER stored persistently on Render or local disk.
Only materializes a 0o600 ephemeral temp file during active yt-dlp calls and shreds it immediately.
"""

import base64
import hashlib
import os
import tempfile
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator, Optional

from cryptography.fernet import Fernet, InvalidToken

from config import BASE_DIR, COOKIES_FILE

VAULT_FILE: Path = COOKIES_FILE.parent / "cookies.vault.enc"
_LOCAL_KEY_FILE: Path = BASE_DIR / "cookies.key"


def _get_fernet() -> Fernet:
    """Derive a Fernet key from COOKIES_SECRET_KEY env var (Render) or a 0o600 local key."""
    env_secret = os.getenv("COOKIES_SECRET_KEY", "").strip()
    if env_secret:
        digest = hashlib.sha256(env_secret.encode("utf-8")).digest()
        return Fernet(base64.urlsafe_b64encode(digest))

    if _LOCAL_KEY_FILE.exists():
        raw_key = _LOCAL_KEY_FILE.read_bytes().strip()
        if raw_key:
            return Fernet(raw_key)

    new_key = Fernet.generate_key()
    _LOCAL_KEY_FILE.write_bytes(new_key)
    try:
        os.chmod(_LOCAL_KEY_FILE, 0o600)
    except Exception:
        pass
    return Fernet(new_key)


def save_encrypted_cookies(netscape_text: str) -> int:
    """Encrypt and save Netscape cookies into the vault; remove any legacy plaintext cookies.txt."""
    f = _get_fernet()
    token = f.encrypt(netscape_text.encode("utf-8"))
    VAULT_FILE.write_bytes(token)
    try:
        os.chmod(VAULT_FILE, 0o600)
    except Exception:
        pass

    # Wipe legacy plaintext cookies.txt if present so credentials never sit unencrypted
    if COOKIES_FILE.exists():
        try:
            COOKIES_FILE.unlink(missing_ok=True)
        except Exception:
            pass
    return len(token)


def read_decrypted_cookies() -> Optional[str]:
    """Decrypt cookies from the vault in memory (or migrate legacy plaintext cookies.txt seamlessly)."""
    if VAULT_FILE.exists() and VAULT_FILE.stat().st_size > 0:
        try:
            f = _get_fernet()
            data = f.decrypt(VAULT_FILE.read_bytes())
            return data.decode("utf-8", errors="ignore")
        except InvalidToken:
            return None
        except Exception:
            return None

    # Seamless one-time migration from legacy plaintext cookies.txt into encrypted vault
    if COOKIES_FILE.exists() and COOKIES_FILE.stat().st_size > 0:
        try:
            raw = COOKIES_FILE.read_text(encoding="utf-8", errors="ignore")
            if raw.strip():
                save_encrypted_cookies(raw)
                return raw
        except Exception:
            return None

    return None


def vault_exists_and_nonempty() -> tuple[bool, int]:
    """Return (has_vault, encrypted_size_bytes) without decrypting."""
    if VAULT_FILE.exists() and VAULT_FILE.stat().st_size > 0:
        return True, VAULT_FILE.stat().st_size
    if COOKIES_FILE.exists() and COOKIES_FILE.stat().st_size > 0:
        return True, COOKIES_FILE.stat().st_size
    return False, 0


def clear_encrypted_cookies() -> bool:
    """Securely overwrite and delete stored encrypted vault and any legacy plaintext cookies."""
    removed = False
    for target in (VAULT_FILE, COOKIES_FILE):
        try:
            if target.exists():
                sz = target.stat().st_size
                target.write_bytes(b"\x00" * min(sz, 65536))
                target.unlink(missing_ok=True)
                removed = True
        except Exception:
            pass
    return removed


@contextmanager
def temporary_cookiefile() -> Iterator[Optional[str]]:
    """
    Materialize decrypted cookies into a 0o600 ephemeral temp file for yt-dlp,
    then overwrite and delete it immediately after use.
    """
    plaintext = read_decrypted_cookies()
    if not plaintext:
        yield None
        return

    fd, tmp_path = tempfile.mkstemp(prefix="vv_ck_", suffix=".txt")
    path_obj = Path(tmp_path)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(plaintext)
        try:
            os.chmod(path_obj, 0o600)
        except Exception:
            pass
        yield str(path_obj)
    finally:
        try:
            if path_obj.exists():
                size = path_obj.stat().st_size
                path_obj.write_bytes(b"\x00" * min(size, 65536))
                path_obj.unlink(missing_ok=True)
        except Exception:
            pass
