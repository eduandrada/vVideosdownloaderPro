import asyncio
import os
import re
import shutil
import subprocess
import sys
from collections import deque
from pathlib import Path
from typing import Any, Callable, Dict, Optional

from config import TEMP_DIR, get_ffmpeg_path

# Cap FFmpeg threads so transcoding never freezes the host OS/browser (override via FFMPEG_THREADS)
_IS_CLOUD_LOW_RAM = os.getenv("RENDER", "").lower() == "true" or os.getenv("LOW_RAM_MODE", "0") == "1"
_MAX_AUTO_THREADS = 2 if _IS_CLOUD_LOW_RAM else 4
_DEFAULT_THREADS = str(max(1, min(_MAX_AUTO_THREADS, (os.cpu_count() or 2) // 2)))
FFMPEG_THREADS = os.getenv("FFMPEG_THREADS", _DEFAULT_THREADS).strip() or _DEFAULT_THREADS

# Active FFmpeg subprocess registry for instant cancellation (no orphan CPU hogs)
_ACTIVE_PROCESSES: Dict[str, asyncio.subprocess.Process] = {}


def kill_active_ffmpeg(task_id: str) -> bool:
    """Immediately terminate an active FFmpeg subprocess for a cancelled task."""
    proc = _ACTIVE_PROCESSES.pop(task_id, None)
    if proc and proc.returncode is None:
        try:
            proc.kill()
            return True
        except Exception:
            pass
    return False


# H.264 (avc1) and HEVC (h265 with hvc1 tag) play natively on iPhone Photos, WhatsApp, Android & PC at 0% CPU.
# AV1/VP9 cause black-screen playback on iOS WhatsApp & older iPhones, so they transcode fast with ultrafast preset.
_MP4_COPY_VIDEO_CODECS = {"h264", "avc1", "hevc", "h265"}
_MP4_COPY_AUDIO_CODECS = {"aac", "mp3", "mp4a", ""}
_FFMPEG_TIMEOUT_SECONDS = int(os.getenv("FFMPEG_TIMEOUT_SECONDS", "180"))


def sanitize_filename(name: str) -> str:
    """Sanitize string to be safe for filenames across operating systems."""
    cleaned = re.sub(r'[\\/*?:"<>|]', "", name or "")
    cleaned = cleaned.strip().replace("\n", " ").replace("\r", " ")
    if not cleaned:
        cleaned = "download"
    return cleaned[:120]


def parse_time_seconds(time_val: Optional[Any]) -> Optional[float]:
    if time_val is None:
        return None
    if isinstance(time_val, (int, float)):
        return float(time_val)
    parts = str(time_val).strip().split(":")
    try:
        if len(parts) == 3:
            return float(parts[0]) * 3600 + float(parts[1]) * 60 + float(parts[2])
        if len(parts) == 2:
            return float(parts[0]) * 60 + float(parts[1])
        return float(parts[0])
    except Exception:
        return None


async def run_ffmpeg_command(
    cmd: list[str],
    total_duration: float = 0,
    progress_callback: Optional[Callable[[float, str], Any]] = None,
    task_id: Optional[str] = None,
) -> tuple[int, str]:
    """
    Execute ffmpeg as an async subprocess with BELOW_NORMAL priority on Windows,
    bounded CPU threads, real-time CR/LF progress parsing, and instant cancellation support.
    """
    ffmpeg_exe = get_ffmpeg_path()
    full_cmd = [ffmpeg_exe, "-nostdin", "-y", "-hide_banner"] + cmd

    extra_kwargs: Dict[str, Any] = {}
    if sys.platform == "win32":
        extra_kwargs["creationflags"] = getattr(subprocess, "BELOW_NORMAL_PRIORITY_CLASS", 0x00004000)

    process = await asyncio.create_subprocess_exec(
        *full_cmd,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
        **extra_kwargs,
    )
    if task_id:
        _ACTIVE_PROCESSES[task_id] = process

    stderr_chunks: deque[str] = deque(maxlen=80)
    time_regex = re.compile(r"time=(\d+):(\d+):(\d+\.\d+)")
    dur_regex = re.compile(r"Duration:\s*(\d+):(\d+):(\d+\.\d+)")
    effective_duration = float(total_duration or 0)
    buf = ""
    last_reported_pct = -1.0

    try:
        assert process.stderr is not None
        deadline = asyncio.get_running_loop().time() + _FFMPEG_TIMEOUT_SECONDS
        while True:
            remaining = deadline - asyncio.get_running_loop().time()
            if remaining <= 0:
                try:
                    process.kill()
                except Exception:
                    pass
                return -9, f"FFmpeg excedió el tiempo máximo ({_FFMPEG_TIMEOUT_SECONDS}s) y fue detenido para proteger la memoria."
            try:
                raw = await asyncio.wait_for(process.stderr.read(512), timeout=min(15.0, remaining))
            except asyncio.TimeoutError:
                continue
            if not raw:
                break
            text = raw.decode("utf-8", errors="replace")
            stderr_chunks.append(text)
            buf += text

            # FFmpeg writes progress separated by \r (not \n), so split on both!
            if "\r" in buf or "\n" in buf:
                parts = re.split(r"[\r\n]+", buf)
                buf = parts.pop() if parts else ""
                for line in parts:
                    # Auto-detect duration from FFmpeg header when metadata duration was missing (prevents stuck 66%!)
                    if effective_duration <= 0:
                        dm = dur_regex.search(line)
                        if dm:
                            dh, dmin, ds = dm.groups()
                            effective_duration = float(dh) * 3600 + float(dmin) * 60 + float(ds)
                    if progress_callback and effective_duration > 0:
                        match = time_regex.search(line)
                        if match:
                            hours, mins, secs = match.groups()
                            current_secs = float(hours) * 3600 + float(mins) * 60 + float(secs)
                            pct = min(99.0, max(0.0, (current_secs / effective_duration) * 100.0))
                            if pct - last_reported_pct >= 1.5 or last_reported_pct < 0:
                                last_reported_pct = pct
                                if asyncio.iscoroutinefunction(progress_callback):
                                    await progress_callback(pct, f"Optimizando con FFmpeg: {pct:.0f}%")
                                else:
                                    progress_callback(pct, f"Optimizando con FFmpeg: {pct:.0f}%")

        await process.wait()
        return process.returncode, "".join(stderr_chunks)
    finally:
        if task_id:
            _ACTIVE_PROCESSES.pop(task_id, None)


async def get_video_dimensions(input_path: Path) -> tuple[int, int]:
    """Retrieve actual width and height of video file via fast ffmpeg probe."""
    ffmpeg_exe = get_ffmpeg_path()
    extra_kwargs: Dict[str, Any] = {}
    if sys.platform == "win32":
        extra_kwargs["creationflags"] = getattr(subprocess, "BELOW_NORMAL_PRIORITY_CLASS", 0x00004000)
    try:
        proc = await asyncio.create_subprocess_exec(
            ffmpeg_exe, "-nostdin", "-i", str(input_path),
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            **extra_kwargs,
        )
        _, stderr_bytes = await proc.communicate()
        stderr_text = stderr_bytes.decode("utf-8", errors="replace")

        match = re.search(r"Video:.*,\s*(\d{2,5})x(\d{2,5})", stderr_text)
        if match:
            return int(match.group(1)), int(match.group(2))

        match2 = re.search(r"\b(\d{3,5})x(\d{3,5})\b", stderr_text)
        if match2:
            return int(match2.group(1)), int(match2.group(2))
    except Exception:
        pass
    return 1280, 720


async def _probe_codecs(input_path: Path) -> tuple[str, str]:
    """Quickly detect primary video and audio codecs from ffmpeg stderr."""
    ffmpeg_exe = get_ffmpeg_path()
    extra_kwargs: Dict[str, Any] = {}
    if sys.platform == "win32":
        extra_kwargs["creationflags"] = getattr(subprocess, "BELOW_NORMAL_PRIORITY_CLASS", 0x00004000)
    try:
        proc = await asyncio.create_subprocess_exec(
            ffmpeg_exe, "-nostdin", "-i", str(input_path),
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            **extra_kwargs,
        )
        _, stderr_bytes = await proc.communicate()
        text = stderr_bytes.decode("utf-8", errors="replace")
        v_match = re.search(r"Stream #.*Video:\s*([a-zA-Z0-9_]+)", text)
        a_match = re.search(r"Stream #.*Audio:\s*([a-zA-Z0-9_]+)", text)
        return (
            v_match.group(1).lower() if v_match else "",
            a_match.group(1).lower() if a_match else "",
        )
    except Exception:
        return "", ""


class MediaConverter:
    def __init__(self):
        self.ffmpeg_path = get_ffmpeg_path()

    async def convert_audio(
        self,
        input_path: Path,
        output_format: str = "mp3",
        bitrate: str = "320k",
        metadata: Optional[Dict[str, Any]] = None,
        thumbnail_path: Optional[Path] = None,
        start_time: Optional[float] = None,
        end_time: Optional[float] = None,
        progress_callback: Optional[Callable] = None,
        task_id: Optional[str] = None,
    ) -> Path:
        """Convert input file to specified audio format with ID3 metadata & cover embedding."""
        fmt = (output_format or "mp3").lower()
        base_name = input_path.stem
        output_file = TEMP_DIR / f"{base_name}_audio.{fmt}"

        # Normalize invalid bitrate values for lossy codecs
        safe_bitrate = bitrate if bitrate and bitrate != "lossless" else "320k"

        duration = 0.0
        if metadata and metadata.get("duration"):
            duration = float(metadata["duration"])
        if start_time is not None and end_time is not None and end_time > start_time:
            duration = max(1.0, end_time - start_time)

        cmd: list[str] = []

        if start_time is not None and start_time > 0:
            cmd.extend(["-ss", str(start_time)])
        if end_time is not None and end_time > (start_time or 0):
            cmd.extend(["-to", str(end_time)])

        cmd.extend(["-i", str(input_path)])

        has_thumbnail = bool(thumbnail_path and thumbnail_path.exists())
        if has_thumbnail and fmt in ("mp3", "m4a"):
            cmd.extend(["-i", str(thumbnail_path)])

        if metadata:
            if metadata.get("title"):
                cmd.extend(["-metadata", f"title={metadata['title']}"])
            author = metadata.get("uploader") or metadata.get("artist")
            if author:
                cmd.extend(["-metadata", f"artist={author}"])
                cmd.extend(["-metadata", f"album_artist={author}"])

        if fmt == "mp3":
            af_args = [] if _IS_CLOUD_LOW_RAM else ["-af", "loudnorm=I=-16:TP=-1.5:LRA=11"]
            cmd.extend([*af_args, "-c:a", "libmp3lame", "-b:a", safe_bitrate, "-threads", FFMPEG_THREADS])
            if has_thumbnail:
                cmd.extend(["-map", "0:a:0?", "-map", "1:0", "-c:v", "mjpeg", "-id3v2_version", "3"])
                cmd.extend(["-metadata:s:v", "title=Album cover", "-metadata:s:v", "comment=Cover (front)"])
            else:
                cmd.extend(["-map", "0:a:0?"])
        elif fmt == "wav":
            cmd.extend(["-c:a", "pcm_s16le", "-map", "0:a:0?"])
        elif fmt == "aac":
            cmd.extend(["-af", "loudnorm=I=-16:TP=-1.5:LRA=11", "-c:a", "aac", "-b:a", safe_bitrate, "-map", "0:a:0?"])
        elif fmt == "flac":
            cmd.extend(["-c:a", "flac", "-map", "0:a:0?"])
        elif fmt == "m4a":
            has_trim = (start_time is not None and start_time > 0) or (end_time is not None and end_time > 0)
            _, acodec = await _probe_codecs(input_path)
            if acodec == "aac" and not has_trim and not has_thumbnail:
                cmd.extend(["-c:a", "copy", "-map", "0:a:0?"])
            else:
                cmd.extend(["-c:a", "aac", "-b:a", safe_bitrate])
                if has_thumbnail:
                    cmd.extend(["-map", "0:a:0?", "-map", "1:0", "-c:v", "mjpeg", "-disposition:v", "attached_pic"])
                else:
                    cmd.extend(["-map", "0:a:0?"])
        else:
            cmd.extend(["-c:a", "libmp3lame", "-b:a", "320k", "-map", "0:a:0?"])

        cmd.append(str(output_file))

        code, err = await run_ffmpeg_command(cmd, total_duration=duration, progress_callback=progress_callback, task_id=task_id)
        if code != 0 or not output_file.exists():
            raise RuntimeError(f"Ffmpeg audio error (code {code}): {err[-400:]}")

        return output_file

    async def convert_video(
        self,
        input_path: Path,
        output_format: str = "mp4",
        target_preset: Optional[str] = None,
        start_time: Optional[float] = None,
        end_time: Optional[float] = None,
        duration_estimate: float = 0,
        progress_callback: Optional[Callable] = None,
        task_id: Optional[str] = None,
    ) -> Path:
        """Convert, trim, remux or compress video — prioritizing zero-CPU stream copy whenever possible."""
        fmt = (output_format or "mp4").lower()
        base_name = input_path.stem
        output_file = TEMP_DIR / f"{base_name}_converted.{fmt}"

        duration = float(duration_estimate or 0)
        if start_time is not None and end_time is not None and end_time > start_time:
            duration = max(1.0, end_time - start_time)

        has_trim = (start_time is not None and start_time > 0) or (end_time is not None and end_time > 0)
        has_preset = target_preset in ("discord_25mb", "whatsapp_16mb")

        # Ultra-fast zero-CPU path for MP4/MOV when no trim/size-preset is requested!
        if fmt in ("mp4", "mov") and not has_trim and not has_preset:
            vcodec, acodec = await _probe_codecs(input_path)
            # Instant 0-ms bypass when source is ALREADY a compatible H.264+AAC MP4!
            if (
                fmt == "mp4"
                and input_path.suffix.lower() == ".mp4"
                and vcodec in ("h264", "avc1")
                and acodec in _MP4_COPY_AUDIO_CODECS
            ):
                if progress_callback:
                    if asyncio.iscoroutinefunction(progress_callback):
                        await progress_callback(100.0, "Formato MP4 H.264 nativo listo (0% CPU)")
                    else:
                        progress_callback(100.0, "Formato MP4 H.264 nativo listo (0% CPU)")
                return input_path

            if vcodec in _MP4_COPY_VIDEO_CODECS:
                tag_args = ["-tag:v", "hvc1"] if vcodec in ("hevc", "h265") else []
                if acodec in _MP4_COPY_AUDIO_CODECS:
                    copy_cmd = [
                        "-i", str(input_path),
                        "-map", "0:v:0", "-map", "0:a:0?",
                        "-c", "copy",
                        *tag_args,
                        "-movflags", "+faststart",
                        str(output_file),
                    ]
                else:
                    # Copy video stream with 0% CPU and only transcode tiny audio track (e.g. opus -> aac)
                    copy_cmd = [
                        "-i", str(input_path),
                        "-map", "0:v:0", "-map", "0:a:0?",
                        "-c:v", "copy",
                        *tag_args,
                        "-c:a", "aac", "-b:a", "192k", "-threads", FFMPEG_THREADS,
                        "-movflags", "+faststart",
                        str(output_file),
                    ]
                code, _ = await run_ffmpeg_command(
                    copy_cmd,
                    total_duration=duration,
                    progress_callback=progress_callback,
                    task_id=task_id,
                )
                if code == 0 and output_file.exists() and output_file.stat().st_size > 0:
                    return output_file

        cmd: list[str] = []

        if start_time is not None and start_time > 0:
            cmd.extend(["-ss", str(start_time)])
        if end_time is not None and end_time > (start_time or 0):
            cmd.extend(["-to", str(end_time)])

        cmd.extend(["-i", str(input_path)])

        if fmt == "gif":
            cmd.extend([
                "-vf", "fps=15,scale=480:-1:flags=lanczos,split[s0][s1];[s0]palettegen[p];[s1][p]paletteuse",
                "-loop", "0", "-threads", FFMPEG_THREADS,
            ])
        elif has_preset and duration > 0:
            target_mb = 24.0 if target_preset == "discord_25mb" else 15.0
            total_kbits = target_mb * 8192 * 0.95
            audio_kbits = 96 * duration
            video_kbits = max(200.0, (total_kbits - audio_kbits) / duration)
            cmd.extend([
                "-map", "0:v:0", "-map", "0:a:0?",
                "-vf", "scale=trunc(iw/2)*2:trunc(ih/2)*2",
                "-c:v", "libx264", "-pix_fmt", "yuv420p",
                "-b:v", f"{int(video_kbits)}k",
                "-maxrate", f"{int(video_kbits * 1.3)}k",
                "-bufsize", f"{int(video_kbits * 2)}k",
                "-c:a", "aac", "-b:a", "96k",
                "-preset", "superfast", "-threads", FFMPEG_THREADS,
                "-movflags", "+faststart",
            ])
        elif fmt == "webm":
            cmd.extend([
                "-map", "0:v:0", "-map", "0:a:0?",
                "-c:v", "libvpx-vp9", "-crf", "32", "-b:v", "0",
                "-deadline", "realtime", "-cpu-used", "5", "-row-mt", "1", "-threads", FFMPEG_THREADS,
                "-c:a", "libopus", "-b:a", "128k",
            ])
        elif fmt == "avi":
            cmd.extend([
                "-map", "0:v:0", "-map", "0:a:0?",
                "-c:v", "mpeg4", "-qscale:v", "3", "-threads", FFMPEG_THREADS,
                "-c:a", "libmp3lame", "-b:a", "192k",
            ])
        elif fmt == "mov":
            cmd.extend([
                "-map", "0:v:0", "-map", "0:a:0?",
                "-vf", "scale=trunc(iw/2)*2:trunc(ih/2)*2",
                "-c:v", "libx264", "-pix_fmt", "yuv420p", "-preset", "superfast", "-crf", "22", "-threads", FFMPEG_THREADS,
                "-c:a", "aac", "-b:a", "192k",
                "-movflags", "+faststart",
            ])
        else:  # mp4 fallback (AV1/VP9 -> universal H.264 High@4.1 yuv420p for 100% iPhone/WhatsApp playback)
            vf_scale = (
                "scale='min(960,iw)':-2,scale=trunc(iw/2)*2:trunc(ih/2)*2"
                if _IS_CLOUD_LOW_RAM
                else "scale=trunc(iw/2)*2:trunc(ih/2)*2"
            )
            crf_val = "26" if _IS_CLOUD_LOW_RAM else "23"
            cmd.extend([
                "-map", "0:v:0", "-map", "0:a:0?",
                "-vf", vf_scale,
                "-c:v", "libx264", "-profile:v", "high", "-level", "4.1",
                "-pix_fmt", "yuv420p", "-preset", "ultrafast", "-tune", "fastdecode", "-crf", crf_val, "-threads", FFMPEG_THREADS,
                "-c:a", "aac", "-b:a", "160k",
                "-max_muxing_queue_size", "1024",
                "-movflags", "+faststart",
            ])

        cmd.append(str(output_file))

        code, err = await run_ffmpeg_command(cmd, total_duration=duration, progress_callback=progress_callback, task_id=task_id)
        if code != 0 or not output_file.exists():
            raise RuntimeError(f"Ffmpeg video error (code {code}): {err[-400:]}")

        return output_file

    async def delogo_video(
        self,
        input_path: Path,
        box: Dict[str, Any],
        start_time: Optional[float] = None,
        end_time: Optional[float] = None,
        duration: float = 0,
        progress_callback: Optional[Callable] = None,
    ) -> Path:
        """Fast Level 2 Watermark Remover using FFmpeg delogo with automatic frame scaling."""
        base_name = input_path.stem
        output_file = TEMP_DIR / f"{base_name}_delogo.mp4"

        video_w, video_h = await get_video_dimensions(input_path)

        if all(box.get(k) is not None for k in ("pct_x", "pct_y", "pct_w", "pct_h")):
            x = int((float(box["pct_x"]) / 100.0) * video_w)
            y = int((float(box["pct_y"]) / 100.0) * video_h)
            w = int((float(box["pct_w"]) / 100.0) * video_w)
            h = int((float(box["pct_h"]) / 100.0) * video_h)
        else:
            raw_x = float(box.get("x", 0))
            raw_y = float(box.get("y", 0))
            raw_w = float(box.get("width", 50))
            raw_h = float(box.get("height", 50))
            if raw_x + raw_w > video_w or raw_y + raw_h > video_h:
                scale_x = video_w / 1920.0
                scale_y = video_h / 1080.0
                x = int(raw_x * scale_x)
                y = int(raw_y * scale_y)
                w = int(raw_w * scale_x)
                h = int(raw_h * scale_y)
            else:
                x, y, w, h = int(raw_x), int(raw_y), int(raw_w), int(raw_h)

        # Strict clamping: FFmpeg delogo requires at least 1px border on all sides
        x = max(1, min(x, max(1, video_w - 5)))
        y = max(1, min(y, max(1, video_h - 5)))
        w = max(2, min(w, max(2, video_w - x - 2)))
        h = max(2, min(h, max(2, video_h - y - 2)))

        delogo_filter = f"delogo=x={x}:y={y}:w={w}:h={h}:show=0"
        if start_time is not None or end_time is not None:
            st = float(start_time or 0.0)
            et = float(end_time if (end_time and end_time > st) else (duration or 999999.0))
            delogo_filter += f":enable='between(t,{st:.2f},{et:.2f})'"

        cmd = [
            "-i", str(input_path),
            "-map", "0:v:0", "-map", "0:a:0?",
            "-vf", f"{delogo_filter},scale=trunc(iw/2)*2:trunc(ih/2)*2",
            "-c:v", "libx264", "-pix_fmt", "yuv420p",
            "-preset", "superfast", "-crf", "19", "-threads", FFMPEG_THREADS,
            "-c:a", "copy",
            "-movflags", "+faststart",
            str(output_file),
        ]

        code, _ = await run_ffmpeg_command(cmd, total_duration=duration, progress_callback=progress_callback)
        if code != 0 or not output_file.exists():
            blur_filter = (
                f"[0:v]split[main][crop];"
                f"[crop]crop={w}:{h}:{x}:{y},boxblur=12:4[blurred];"
                f"[main][blurred]overlay={x}:{y}"
            )
            if start_time is not None or end_time is not None:
                st = float(start_time or 0.0)
                et = float(end_time if (end_time and end_time > st) else (duration or 999999.0))
                blur_filter += f":enable='between(t,{st:.2f},{et:.2f})'"

            fallback_cmd = [
                "-i", str(input_path),
                "-map", "0:v:0", "-map", "0:a:0?",
                "-filter_complex", blur_filter,
                "-c:v", "libx264", "-pix_fmt", "yuv420p",
                "-preset", "veryfast", "-crf", "19",
                "-c:a", "copy",
                "-movflags", "+faststart",
                str(output_file),
            ]
            fcode, _ = await run_ffmpeg_command(fallback_cmd, total_duration=duration, progress_callback=progress_callback)
            if fcode != 0 or not output_file.exists():
                shutil.copy2(input_path, output_file)

        return output_file


converter = MediaConverter()
