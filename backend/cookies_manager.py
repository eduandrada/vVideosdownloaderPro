import itertools
import os
import tempfile
import threading
import uuid
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator, List, Optional

COOKIE_SPLIT_DELIMITER = "---COOKIE_SPLIT---"
NETSCAPE_HEADER = "# Netscape HTTP Cookie File"


class CookiesManager:
    """
    Thread-safe, in-memory cookie pool with circular rotation and per-request
    isolated temporary files (/tmp/ytdlp_cookies_<uuid4>.txt) for yt-dlp.
    """

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._raw_pool: List[str] = []
        self._cycle: Optional[Iterator[str]] = None
        initial = os.getenv("COOKIES_CONTENT", "")
        if initial and initial.strip():
            self.update_cookies(initial)

    @staticmethod
    def _normalize_block(block: str) -> str:
        text = (block or "").replace("\r\n", "\n").strip()
        if not text:
            return ""
        if not text.startswith(NETSCAPE_HEADER):
            text = f"{NETSCAPE_HEADER}\n{text}"
        return text + "\n"

    def update_cookies(self, cookies_text: str) -> int:
        """Hot-reload cookie blocks in memory (supports ---COOKIE_SPLIT--- delimiter)."""
        raw_parts = (cookies_text or "").split(COOKIE_SPLIT_DELIMITER)
        blocks: List[str] = []
        for part in raw_parts:
            normalized = self._normalize_block(part)
            # Ensure block has at least one non-comment cookie line
            has_cookie_line = any(
                line.strip() and not line.lstrip().startswith("#") and "\t" in line
                for line in normalized.splitlines()
            )
            if normalized and has_cookie_line:
                blocks.append(normalized)

        with self._lock:
            self._raw_pool = blocks
            self._cycle = itertools.cycle(self._raw_pool) if self._raw_pool else None
            return len(self._raw_pool)

    def has_cookies(self) -> bool:
        with self._lock:
            return len(self._raw_pool) > 0

    def get_next_cookie_content(self) -> Optional[str]:
        """Return next cookie block in circular order to distribute load across accounts."""
        with self._lock:
            if not self._cycle or not self._raw_pool:
                return None
            return next(self._cycle)

    @contextmanager
    def temp_cookie_file(self) -> Iterator[Optional[str]]:
        """
        Create an isolated temporary Netscape cookie file for a single yt-dlp request,
        guaranteeing removal in finally even on errors or concurrent downloads.
        """
        content = self.get_next_cookie_content()
        if not content:
            yield None
            return

        if not content.startswith(NETSCAPE_HEADER):
            content = f"{NETSCAPE_HEADER}\n{content}"

        # Use /tmp on Linux/Render and system temp dir on Windows
        tmp_dir = Path("/tmp") if os.name != "nt" and Path("/tmp").exists() else Path(tempfile.gettempdir())
        tmp_path = tmp_dir / f"ytdlp_cookies_{uuid.uuid4().hex}.txt"

        try:
            tmp_path.write_text(content, encoding="utf-8", newline="\n")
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


# Global singleton instance
cookies_manager = CookiesManager()
