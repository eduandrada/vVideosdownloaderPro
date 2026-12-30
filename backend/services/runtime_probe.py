"""
Real runtime environment verification for vVideosdownloaderPro v4.0.0.
Executes actual subprocess probes (cached briefly) to verify yt-dlp, yt-dlp-ejs,
Deno, Node.js, QuickJS, FFmpeg, FFprobe, and optional PO Token providers.
"""

import importlib.util
import os
import shutil
import subprocess
import time
from pathlib import Path
from typing import Any, Dict, Optional, Tuple

import yt_dlp

from config import BASE_DIR, detect_js_runtimes, get_ffmpeg_path

_PROBE_CACHE_TS: float = 0.0
_PROBE_CACHE_DATA: Optional[Dict[str, Any]] = None
_PROBE_TTL_SECONDS = 60.0


def _exec_version(cmd: list[str], timeout: float = 3.0) -> Tuple[bool, str]:
    try:
        proc = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
        out = (proc.stdout or proc.stderr or "").strip()
        first_line = out.splitlines()[0].strip() if out else ""
        return proc.returncode == 0, first_line[:160]
    except Exception as exc:
        return False, exc.__class__.__name__


def get_ffprobe_path() -> Optional[str]:
    """Locate ffprobe binary alongside system PATH or ffmpeg directory."""
    sys_probe = shutil.which("ffprobe")
    if sys_probe:
        return sys_probe
    ffmpeg_path = Path(get_ffmpeg_path())
    for name in ("ffprobe", "ffprobe.exe"):
        cand = ffmpeg_path.parent / name
        if cand.exists() and cand.is_file():
            return str(cand)
    return None


def _module_exists(name: str) -> bool:
    try:
        return importlib.util.find_spec(name) is not None
    except (ModuleNotFoundError, ValueError, ImportError):
        return False


def _detect_po_token_provider() -> Dict[str, Any]:
    """
    Detect whether a compatible yt-dlp PO Token provider is installed/configured.
    Never fabricates or fakes tokens.
    """
    bgutil_installed = (
        _module_exists("yt_dlp_plugins.extractor.getpot_bgutil")
        or _module_exists("bgutil_ytdlp_pot_provider")
    )
    provider_url = os.getenv("YTDLP_PO_TOKEN_PROVIDER_URL", "").strip()
    return {
        "installed": bool(bgutil_installed or provider_url),
        "bgutil_plugin": bgutil_installed,
        "provider_url_configured": bool(provider_url),
        "status": "ready" if (bgutil_installed or provider_url) else "not_configured",
    }


def probe_runtime_capabilities(force: bool = False) -> Dict[str, Any]:
    """Run real executable checks for yt-dlp, EJS, JS runtimes, FFmpeg/FFprobe, and PO Token provider."""
    global _PROBE_CACHE_TS, _PROBE_CACHE_DATA
    now = time.time()
    if not force and _PROBE_CACHE_DATA is not None and (now - _PROBE_CACHE_TS) < _PROBE_TTL_SECONDS:
        return _PROBE_CACHE_DATA

    # 1. JS Runtimes (execute --version to prove binary actually runs)
    detected_map = detect_js_runtimes()
    js_details: Dict[str, Dict[str, Any]] = {}
    working_js_runtimes: Dict[str, Dict[str, str]] = {}

    for name, cfg in detected_map.items():
        exe = cfg.get("path", name)
        ver_flag = "--version" if name in ("deno", "node") else "-h"
        ok, version_line = _exec_version([exe, ver_flag])
        js_details[name] = {
            "path": exe,
            "executable": ok,
            "version": version_line if ok else None,
        }
        if ok:
            working_js_runtimes[name] = {"path": exe}

    # 2. yt-dlp & yt-dlp-ejs
    ejs_installed = _module_exists("yt_dlp_ejs")

    # 3. FFmpeg & FFprobe
    ffmpeg_exe = get_ffmpeg_path()
    ffmpeg_ok, ffmpeg_ver = _exec_version([ffmpeg_exe, "-version"])
    ffprobe_exe = get_ffprobe_path()
    ffprobe_ok, ffprobe_ver = (_exec_version([ffprobe_exe, "-version"]) if ffprobe_exe else (False, ""))

    # 4. PO Token provider
    po_token = _detect_po_token_provider()

    # 5. Missing dependency warnings
    warnings: list[str] = []
    if not working_js_runtimes:
        warnings.append("YOUTUBE_JS_RUNTIME_MISSING")
    if not ffmpeg_ok:
        warnings.append("FFMPEG_MISSING")

    report: Dict[str, Any] = {
        "yt_dlp_version": yt_dlp.version.__version__,
        "ejs_package_installed": ejs_installed,
        "ejs_remote_enabled": bool(working_js_runtimes),
        "js_runtimes": js_details,
        "working_js_runtime_names": list(working_js_runtimes.keys()),
        "working_js_runtimes_opts": working_js_runtimes,
        "ffmpeg": {
            "path": ffmpeg_exe,
            "executable": ffmpeg_ok,
            "version": ffmpeg_ver if ffmpeg_ok else None,
        },
        "ffprobe": {
            "path": ffprobe_exe,
            "executable": ffprobe_ok,
            "version": ffprobe_ver if ffprobe_ok else None,
        },
        "po_token_provider": po_token,
        "warnings": warnings,
        "checked_at": int(now),
    }
    _PROBE_CACHE_DATA = report
    _PROBE_CACHE_TS = now
    return report
