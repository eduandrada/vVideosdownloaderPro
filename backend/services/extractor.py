import asyncio
import os
import random
import re
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple
from urllib.parse import parse_qs, urlparse

import httpx
import yt_dlp

from config import COOKIES_FILE, TEMP_DIR, USER_AGENTS, get_ffmpeg_path, is_safe_public_url

# Regex definitions for major platforms
PLATFORM_PATTERNS = {
    "youtube": r"(?:https?:\/\/)?(?:www\.|m\.|music\.)?(?:youtube\.com|youtu\.be)",
    "instagram": r"(?:https?:\/\/)?(?:www\.)?instagram\.com",
    "tiktok": r"(?:https?:\/\/)?(?:www\.|vm\.|vt\.)?tiktok\.com",
    "twitter": r"(?:https?:\/\/)?(?:www\.|mobile\.)?(?:twitter\.com|x\.com)",
    "facebook": r"(?:https?:\/\/)?(?:www\.|web\.|m\.)?(?:facebook\.com|fb\.watch)",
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


class MediaExtractor:
    def __init__(self):
        self.proxy_pool: List[str] = [
            p.strip() for p in os.getenv("PROXY_POOL", "").split(",") if p.strip()
        ]

    def _get_random_proxy(self) -> Optional[str]:
        if self.proxy_pool:
            return random.choice(self.proxy_pool)
        return os.getenv("HTTP_PROXY") or os.getenv("HTTPS_PROXY")

    def _get_base_ydl_opts(self, extra: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        user_agent = random.choice(USER_AGENTS)
        opts: Dict[str, Any] = {
            "quiet": True,
            "no_warnings": True,
            "user_agent": user_agent,
            "nocheckcertificate": os.getenv("YTDLP_NO_CHECK_CERT", "0") == "1",
            "noplaylist": True,
            "socket_timeout": 25,
            "retries": 3,
            "fragment_retries": 3,
            "concurrent_fragment_downloads": 4,
            "geo_bypass": True,
            "ffmpeg_location": get_ffmpeg_path(),
            "extractor_args": {
                "tiktok": {
                    "api_hostname": "api16-normal-c-useast1a.tiktokv.com",
                },
                "instagram": {
                    "api_hostname": "i.instagram.com",
                },
                "youtube": {
                    "player_client": ["android", "mweb", "web"],
                },
            },
        }

        if COOKIES_FILE.exists() and COOKIES_FILE.stat().st_size > 0:
            opts["cookiefile"] = str(COOKIES_FILE)

        proxy = self._get_random_proxy()
        if proxy:
            opts["proxy"] = proxy

        if extra:
            opts.update(extra)

        return opts

    def _resolve_url_sync(self, url: str) -> str:
        """Turn YouTube search / playlist / channel links into a single video URL quickly."""
        if not is_safe_public_url(url):
            raise ValueError("URL inválida o no permitida.")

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
        loop = asyncio.get_running_loop()
        return await loop.run_in_executor(None, self._resolve_url_sync, url)

    async def download_thumbnail(self, thumb_url: Optional[str], stem: str) -> Optional[Path]:
        """Safely download thumbnail image for embedding into MP3/M4A files."""
        if not thumb_url or not is_safe_public_url(thumb_url):
            return None
        try:
            async with httpx.AsyncClient(timeout=10.0, follow_redirects=True) as client:
                resp = await client.get(thumb_url, headers={"User-Agent": random.choice(USER_AGENTS)})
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

    async def analyze_url(self, url: str) -> Dict[str, Any]:
        """Extract metadata without downloading the media, grouped by formats."""
        platform_info = detect_platform(url)
        resolved_url = await self.resolve_url(url)

        def _extract():
            ydl_opts = self._get_base_ydl_opts({"skip_download": True})
            with yt_dlp.YoutubeDL(ydl_opts) as ydl:
                return ydl.extract_info(resolved_url, download=False)

        loop = asyncio.get_running_loop()
        try:
            info = await loop.run_in_executor(None, _extract)
        except Exception as e:
            msg = str(e)
            if "Private video" in msg:
                raise ValueError(
                    "Este video o publicación es privado o no está disponible públicamente. "
                    "Si tienes acceso, puedes cargar tu archivo cookies.txt en el menú Anti-Bloqueos."
                )
            if "Sign in to confirm" in msg or "bot" in msg.lower():
                raise ValueError(
                    "La plataforma requiere verificación anti-bot o inicio de sesión. "
                    "Carga tu archivo cookies.txt en el menú Anti-Bloqueos de la barra superior."
                )
            if "403" in msg or "Forbidden" in msg:
                raise ValueError(
                    "Acceso restringido por la plataforma (Error 403). "
                    "Se sugiere cargar cookies.txt en el menú superior o reintentar en unos segundos."
                )
            if "Video unavailable" in msg or "not available" in msg.lower():
                raise ValueError("El video o publicación no está disponible o fue eliminado por el autor.")

            clean_msg = re.sub(r"^(ERROR:\s*(\[[^\]]+\]\s*)?)+", "", msg).strip()
            raise ValueError(f"No se pudo extraer información: {clean_msg}")

        if not info:
            raise ValueError("No se obtuvo información multimedia del enlace.")

        # Preserve carousel entries before flattening
        original_entries = info.get("entries") if isinstance(info.get("entries"), list) else None

        if original_entries:
            for entry in original_entries:
                if isinstance(entry, dict) and entry.get("formats"):
                    info = entry
                    break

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

        # 1. Process Video Formats (preferring highest resolution & watermark-free)
        seen_res = set()
        for f in raw_formats:
            vcodec = f.get("vcodec") or "none"
            acodec = f.get("acodec") or "none"
            height = f.get("height")
            ext = f.get("ext") or "mp4"
            filesize = f.get("filesize") or f.get("filesize_approx") or 0
            fps = int(f.get("fps") or 30)
            format_id = str(f.get("format_id") or "")
            format_note = str(f.get("format_note") or "")

            # Skip watermarked TikTok variants when better alternatives exist
            is_watermarked = "watermark" in format_note.lower() and "no" not in format_note.lower()

            if vcodec != "none" and height and height >= 144:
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
                unique_key = (height, 60 if fps >= 50 else 30, ext, has_audio)
                if unique_key not in seen_res and not is_watermarked:
                    seen_res.add(unique_key)
                    video_formats.append({
                        "format_id": format_id,
                        "quality_label": badge,
                        "height": height,
                        "fps": fps,
                        "ext": ext,
                        "size_mb": size_mb,
                        "has_audio": has_audio,
                        "note": format_note or ext.upper(),
                        "url": f.get("url") if has_audio else None,
                    })

        # Fallback if every format was marked watermarked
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

        # Sort video formats descending by resolution, fps, mp4 preference, audio availability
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

        # 4. Smart preview object (prefer progressive MP4 URL, then embed, then image)
        progressive_mp4 = next(
            (vf["url"] for vf in video_formats if vf.get("has_audio") and vf.get("url") and vf.get("ext") == "mp4"),
            None,
        )
        direct_video_url = progressive_mp4 or next(
            (vf["url"] for vf in video_formats if vf.get("has_audio") and vf.get("url")),
            None,
        )
        embed_url = build_embed_url(resolved_url, info)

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

        return {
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
        }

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
        """Download requested stream (always merging audio for video) and return (path, info)."""
        loop = asyncio.get_running_loop()
        resolved_url = await self.resolve_url(url)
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
            ydl_opts["format"] = "bestaudio/best"
        elif format_id:
            # Always attempt to merge selected video stream with best audio.
            ydl_opts["format"] = (
                f"{format_id}+bestaudio[ext=m4a]/"
                f"{format_id}+bestaudio/"
                f"{format_id}/"
                "bestvideo[ext=mp4]+bestaudio[ext=m4a]/best[ext=mp4]/best"
            )
        else:
            ydl_opts["format"] = (
                "best[format_id*=no-watermark]/"
                "bestvideo[ext=mp4]+bestaudio[ext=m4a]/"
                "bestvideo+bestaudio/"
                "best[ext=mp4]/best"
            )

        full_opts = self._get_base_ydl_opts(ydl_opts)

        def _run_dl() -> Tuple[Path, Dict[str, Any]]:
            with yt_dlp.YoutubeDL(full_opts) as ydl:
                info = ydl.extract_info(resolved_url, download=True)
                if isinstance(info, dict) and info.get("entries"):
                    for entry in info["entries"]:
                        if isinstance(entry, dict):
                            info = entry
                            break
                filename = ydl.prepare_filename(info)
                base, _ = os.path.splitext(filename)
                for candidate in (filename, f"{base}.mp4", f"{base}.mkv", f"{base}.webm", f"{base}.m4a"):
                    if os.path.exists(candidate):
                        return Path(candidate), info
                return Path(filename), info

        return await loop.run_in_executor(None, _run_dl)


extractor = MediaExtractor()
