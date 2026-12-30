"""
Post-download media integrity validator for vVideosdownloaderPro v4.0.0.
Verifies physical existence, size > 0, TEMP_DIR containment, real streams/duration
via FFprobe (with FFmpeg stderr fallback), and computes streaming SHA-256 hash.
"""

import asyncio
import hashlib
import json
import re
from pathlib import Path
from typing import Any, Dict

from config import TEMP_DIR, get_ffmpeg_path
from services.runtime_probe import get_ffprobe_path


def is_path_within_temp(file_path: Path) -> bool:
    """Strictly prevent path traversal outside TEMP_DIR."""
    try:
        resolved = file_path.resolve()
        temp_root = TEMP_DIR.resolve()
        return resolved.is_relative_to(temp_root) and resolved != temp_root
    except Exception:
        return False


def compute_sha256_streaming(file_path: Path, chunk_size: int = 1024 * 1024) -> str:
    """Compute SHA-256 without loading large media files into RAM."""
    h = hashlib.sha256()
    with file_path.open("rb") as fh:
        while True:
            chunk = fh.read(chunk_size)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest()


async def _probe_with_ffprobe(file_path: Path, ffprobe_exe: str) -> Dict[str, Any]:
    proc = await asyncio.create_subprocess_exec(
        ffprobe_exe,
        "-v", "error",
        "-show_format",
        "-show_streams",
        "-of", "json",
        str(file_path),
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    stdout_bytes, stderr_bytes = await proc.communicate()
    if proc.returncode != 0:
        err = stderr_bytes.decode("utf-8", errors="replace").strip()
        raise RuntimeError(f"FFprobe devolvió código {proc.returncode}: {err[:250]}")

    payload = json.loads(stdout_bytes.decode("utf-8", errors="replace") or "{}")
    streams = payload.get("streams") or []
    fmt = payload.get("format") or {}

    v_stream = next((s for s in streams if s.get("codec_type") == "video" and s.get("disposition", {}).get("attached_pic") != 1), None)
    a_stream = next((s for s in streams if s.get("codec_type") == "audio"), None)

    duration = 0.0
    try:
        duration = float(fmt.get("duration") or (v_stream or a_stream or {}).get("duration") or 0.0)
    except Exception:
        duration = 0.0

    return {
        "probe_tool": "ffprobe",
        "container": fmt.get("format_name") or file_path.suffix.lstrip("."),
        "duration": round(duration, 2),
        "has_video": v_stream is not None,
        "has_audio": a_stream is not None,
        "vcodec": (v_stream or {}).get("codec_name"),
        "acodec": (a_stream or {}).get("codec_name"),
        "width": (v_stream or {}).get("width"),
        "height": (v_stream or {}).get("height"),
    }


async def _probe_with_ffmpeg_fallback(file_path: Path) -> Dict[str, Any]:
    """Fallback media stream parser when bundled imageio-ffmpeg has no standalone ffprobe binary."""
    ffmpeg_exe = get_ffmpeg_path()
    proc = await asyncio.create_subprocess_exec(
        ffmpeg_exe, "-v", "info", "-i", str(file_path),
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    _, stderr_bytes = await proc.communicate()
    text = stderr_bytes.decode("utf-8", errors="replace")

    if "Invalid data found when processing input" in text or "No such file" in text:
        raise RuntimeError(f"Archivo multimedia inválido o corrupto: {text[-240:]}")

    dur_match = re.search(r"Duration:\s*(\d+):(\d+):(\d+\.\d+)", text)
    duration = 0.0
    if dur_match:
        h, m, s = dur_match.groups()
        duration = round(int(h) * 3600 + int(m) * 60 + float(s), 2)

    v_match = re.search(r"Stream #.*Video:\s*([a-zA-Z0-9_]+)", text)
    # Ignore attached cover art (mjpeg attached pic) in MP3/M4A
    vcodec = v_match.group(1).lower() if v_match and "(attached pic)" not in text.splitlines()[0] else None
    if v_match and "attached pic" in text.lower() and file_path.suffix.lower() in (".mp3", ".m4a", ".flac", ".wav"):
        vcodec = None

    a_match = re.search(r"Stream #.*Audio:\s*([a-zA-Z0-9_]+)", text)
    acodec = a_match.group(1).lower() if a_match else None

    dim_match = re.search(r"Video:.*,\s*(\d{2,5})x(\d{2,5})", text)
    width = int(dim_match.group(1)) if dim_match and vcodec else None
    height = int(dim_match.group(2)) if dim_match and vcodec else None

    return {
        "probe_tool": "ffmpeg",
        "container": file_path.suffix.lstrip(".").lower(),
        "duration": duration,
        "has_video": bool(vcodec),
        "has_audio": bool(acodec),
        "vcodec": vcodec,
        "acodec": acodec,
        "width": width,
        "height": height,
    }


async def validate_media_file(
    file_path: Path,
    *,
    expect_video: bool = True,
    expect_audio: bool = False,
    compute_hash: bool = True,
) -> Dict[str, Any]:
    """
    Strictly verify a generated media file before marking any download task COMPLETED.
    Raises RuntimeError with diagnostic details if the file is missing, empty, or malformed.
    """
    if not file_path.exists() or not file_path.is_file():
        raise RuntimeError("Validación fallida: el archivo final no existe en disco.")

    size_bytes = file_path.stat().st_size
    if size_bytes <= 0:
        raise RuntimeError("Validación fallida: el archivo generado tiene 0 bytes.")

    ffprobe_exe = get_ffprobe_path()
    if ffprobe_exe:
        probe = await _probe_with_ffprobe(file_path, ffprobe_exe)
    else:
        probe = await _probe_with_ffmpeg_fallback(file_path)

    is_gif = file_path.suffix.lower() == ".gif"
    if expect_video and not probe["has_video"]:
        raise RuntimeError("Validación FFprobe fallida: no se detectó pista de video en el archivo final.")
    if expect_audio and not is_gif and not probe["has_audio"]:
        raise RuntimeError("Validación FFprobe fallida: no se detectó pista de audio en el archivo final.")
    if not is_gif and probe["duration"] <= 0 and size_bytes < 1024:
        raise RuntimeError("Validación FFprobe fallida: duración inválida y archivo demasiado pequeño.")

    sha256 = await asyncio.to_thread(compute_sha256_streaming, file_path) if compute_hash else None

    return {
        "valid": True,
        "size_bytes": size_bytes,
        "sha256": sha256,
        **probe,
    }
