import asyncio
import io
import json
import mimetypes
import os
import uuid
import zipfile
from pathlib import Path
from typing import Optional

import httpx
from fastapi import APIRouter, BackgroundTasks, File, Header, HTTPException, UploadFile
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from pydantic import BaseModel

from config import APP_VERSION, COOKIES_FILE, IS_CLOUD_ENV, MAX_COOKIES_SIZE_BYTES, SUPPORTED_LOCAL_BROWSERS, USER_AGENT_FILE, is_safe_public_url
from services.converter import converter, kill_active_ffmpeg, sanitize_filename
from services.cookie_vault import clear_encrypted_cookies, save_encrypted_cookies
from services.diagnostics import classify_raw_error
from services.extractor import ExtractionError, extractor, get_last_diagnostic, get_local_browser_source, set_local_browser_source
from services.runtime_probe import probe_runtime_capabilities
from services.session_checker import filter_and_deduplicate_netscape_cookies, inspect_cookies_file
from services.task_manager import task_manager
from services.url_sanitizer import sanitize_media_url
from services.validator import is_path_within_temp, validate_media_file

router = APIRouter(prefix="/api", tags=["Media Downloader"])


class AnalyzeRequest(BaseModel):
    url: str


class DownloadRequest(BaseModel):
    url: str
    mode: str = "video"  # "video", "audio", "image"
    format_id: Optional[str] = None
    output_format: Optional[str] = "mp4"
    bitrate: Optional[str] = "320k"
    preset: Optional[str] = None  # "discord_25mb", "whatsapp_16mb"
    trim_start: Optional[float] = None
    trim_end: Optional[float] = None
    title: Optional[str] = None
    uploader: Optional[str] = None
    duration: Optional[float] = None
    thumbnail: Optional[str] = None


class WatermarkBBox(BaseModel):
    x: int
    y: int
    width: int
    height: int
    pct_x: Optional[float] = None
    pct_y: Optional[float] = None
    pct_w: Optional[float] = None
    pct_h: Optional[float] = None


class WatermarkDelogoRequest(BaseModel):
    url: str
    box: WatermarkBBox
    start_time: Optional[float] = None
    end_time: Optional[float] = None
    title: Optional[str] = None
    duration: Optional[float] = None


class WatermarkInpaintRequest(BaseModel):
    url: str
    box: WatermarkBBox
    start_time: Optional[float] = None
    end_time: Optional[float] = None
    title: Optional[str] = None
    duration: Optional[float] = None
    subvideo_length: Optional[int] = 40


def _validate_url_or_400(url: str) -> str:
    clean = sanitize_media_url(url)
    if not is_safe_public_url(clean):
        raise HTTPException(
            status_code=400,
            detail="URL inválida o no permitida. Ingresa un enlace público http(s).",
        )
    return clean


def _save_and_verify_cookies(raw_text: str, user_agent: Optional[str] = None) -> tuple[int, dict, dict]:
    """Filter to media domains only, deduplicate, persist with 0o600, and validate Netscape cookies.txt."""
    normalized = (raw_text or "").replace("\r\n", "\n").replace("\r", "\n")
    if not normalized.strip():
        raise HTTPException(status_code=400, detail="El archivo cookies.txt está vacío.")
    encoded = normalized.encode("utf-8")
    if len(encoded) > MAX_COOKIES_SIZE_BYTES:
        raise HTTPException(status_code=413, detail="El archivo excede el tamaño máximo permitido (2 MB).")
    if "# Netscape HTTP Cookie File" not in normalized and "# HTTP Cookie File" not in normalized:
        raise HTTPException(
            status_code=400,
            detail="Falta la cabecera obligatoria '# Netscape HTTP Cookie File' o '# HTTP Cookie File'.",
        )

    cleaned_netscape, filter_stats = filter_and_deduplicate_netscape_cookies(normalized)
    if filter_stats["kept"] == 0:
        raise HTTPException(
            status_code=400,
            detail=(
                "No se encontraron cookies activas de plataformas soportadas "
                "(YouTube, Instagram, Facebook, TikTok, X o Pinterest). "
                "Las cookies de otros sitios se descartan automáticamente por seguridad."
            ),
        )

    bytes_written = save_encrypted_cookies(cleaned_netscape)

    if user_agent and user_agent.strip():
        clean_ua = user_agent.replace("\r", "").replace("\n", "").strip()[:512]
        USER_AGENT_FILE.write_text(clean_ua, encoding="utf-8", newline="\n")

    session_status = inspect_cookies_file(COOKIES_FILE)
    print(
        f"[cookies] Bóveda encriptada guardada ({bytes_written} bytes cifrados) | "
        f"kept={filter_stats['kept']} dropped_unrelated={filter_stats['dropped_unrelated']} "
        f"dropped_expired={filter_stats['dropped_expired']} dropped_dup={filter_stats['dropped_duplicates']} | "
        f"status={session_status['status']} yt_session={session_status['youtube_session_detected']} | "
        f"plataformas={session_status['authenticated_platforms']}"
    )
    return bytes_written, session_status, filter_stats


def _make_download_progress_cb(task_id: str, start_pct: float, span_pct: float):
    async def dl_progress(pct: float, msg: str, speed: str = "", eta: str = ""):
        overall = start_pct + (pct * span_pct)
        await task_manager.update_task(
            task_id,
            progress=round(overall, 1),
            speed=speed,
            eta=eta,
            message=msg,
        )

    return dl_progress


def _make_transcode_progress_cb(task_id: str, start_pct: float, span_pct: float):
    async def tc_progress(pct: float, msg: str):
        overall = start_pct + (pct * span_pct)
        await task_manager.update_task(
            task_id,
            progress=round(overall, 1),
            message=msg,
        )

    return tc_progress


@router.post("/analyze")
@router.post("/analyze/")
@router.post("/info")
@router.post("/info/")
@router.post("/extract")
@router.post("/extract/")
async def analyze_url(payload: AnalyzeRequest):
    """Analyze/extract URL metadata without downloading, returning structured HTTP 422/502/504 errors."""
    clean_url = _validate_url_or_400(payload.url)
    try:
        data = await extractor.analyze_url(clean_url)
        return {"success": True, "data": data}
    except ExtractionError as ee:
        return JSONResponse(
            status_code=ee.http_status,
            content={
                "success": False,
                "error_code": ee.error_code,
                "detail": ee.message,
                "diagnostic": ee.diagnostic,
            },
        )
    except ValueError as ve:
        err_code, _, structured = classify_raw_error(str(ve))
        return JSONResponse(
            status_code=422,
            content={
                "success": False,
                "error_code": err_code,
                "detail": str(ve),
                "diagnostic": {**get_last_diagnostic(), "structured": structured},
            },
        )
    except Exception as e:
        return JSONResponse(
            status_code=500,
            content={
                "success": False,
                "error_code": "internal_error",
                "detail": f"Fallo en la extracción: {str(e)}",
                "diagnostic": get_last_diagnostic(),
            },
        )


async def process_media_pipeline(task_id: str, req: DownloadRequest):
    """Transactional pipeline: format analysis -> download -> merge/convert -> FFprobe validation -> completed."""
    thumb_path: Optional[Path] = None
    source_file: Optional[Path] = None
    final_file: Optional[Path] = None
    try:
        async with task_manager.semaphore:
            if task_manager.is_cancelled(task_id):
                return

            await task_manager.update_task(
                task_id,
                status="analyzing_format",
                progress=4,
                step="Análisis de formato",
                message="Verificando pistas disponibles y preparando descarga...",
            )

            await task_manager.update_task(
                task_id,
                status="downloading",
                progress=8,
                step="Descargando",
                message="Descargando pistas multimedia desde origen...",
            )

            is_audio = req.mode == "audio"
            source_file, info = await extractor.download_media(
                url=req.url,
                format_id=req.format_id,
                extract_audio=is_audio,
                progress_callback=_make_download_progress_cb(task_id, 8.0, 0.54),
            )

            if task_manager.is_cancelled(task_id):
                return

            effective_duration = float(req.duration or info.get("duration") or 0)
            effective_title = req.title or info.get("title") or "vvideo_media"
            effective_uploader = (
                req.uploader or info.get("uploader") or info.get("channel") or info.get("creator")
            )
            effective_thumbnail = req.thumbnail or info.get("thumbnail")

            await task_manager.update_task(
                task_id,
                status="converting",
                progress=66,
                step="Unión y conversión",
                message="Combinando pistas, optimizando códecs y metadatos con FFmpeg...",
            )

            clean_title = sanitize_filename(effective_title)
            if not clean_title.lower().startswith("vvideosdownloader-"):
                clean_title = f"vVideosdownloader-{clean_title}"[:120]
            tc_cb = _make_transcode_progress_cb(task_id, 66.0, 0.24)

            if is_audio:
                target_fmt = (req.output_format or "mp3").lower()
                if target_fmt in ("mp3", "m4a") and effective_thumbnail:
                    thumb_path = await extractor.download_thumbnail(effective_thumbnail, source_file.stem)
                final_file = await converter.convert_audio(
                    input_path=source_file,
                    output_format=target_fmt,
                    bitrate=req.bitrate or "320k",
                    metadata={
                        "title": effective_title,
                        "uploader": effective_uploader,
                        "duration": effective_duration,
                    },
                    thumbnail_path=thumb_path,
                    start_time=req.trim_start,
                    end_time=req.trim_end,
                    progress_callback=tc_cb,
                    task_id=task_id,
                )
                final_filename = f"{clean_title}.{target_fmt}"
            else:
                target_fmt = (req.output_format or "mp4").lower()
                final_file = await converter.convert_video(
                    input_path=source_file,
                    output_format=target_fmt,
                    target_preset=req.preset,
                    start_time=req.trim_start,
                    end_time=req.trim_end,
                    duration_estimate=effective_duration,
                    progress_callback=tc_cb,
                    task_id=task_id,
                )
                final_filename = f"{clean_title}.{target_fmt}"

            if task_manager.is_cancelled(task_id):
                return

            # Mandatory integrity check before marking COMPLETED
            await task_manager.update_task(
                task_id,
                status="validating",
                progress=93,
                step="Validación FFprobe",
                message="Verificando integridad, pistas, duración y firma SHA-256...",
            )

            validation = await validate_media_file(
                final_file,
                expect_video=not is_audio,
                expect_audio=is_audio,
                compute_hash=True,
            )

            await task_manager.update_task(
                task_id,
                status="completed",
                progress=100,
                step="Archivo disponible",
                message="¡Archivo verificado con FFprobe y listo para descargar!",
                file_path=str(final_file),
                filename=final_filename,
                file_size=validation["size_bytes"],
                sha256=validation.get("sha256"),
                validation=validation,
            )
    except Exception as e:
        err_code, _, structured = classify_raw_error(str(e))
        await task_manager.update_task(
            task_id,
            status="failed",
            error_code=err_code,
            diagnostic=structured,
            error=f"{structured['what_happened']} {structured['user_action']}",
            message=f"{structured['what_happened']} ({err_code})",
        )
    finally:
        if thumb_path and thumb_path.exists():
            try:
                thumb_path.unlink(missing_ok=True)
            except Exception:
                pass
        # Immediately free intermediate source file once verified final_file is ready (50% less disk/RAM pressure)
        if source_file and final_file and source_file != final_file and final_file.exists() and source_file.exists():
            try:
                source_file.unlink(missing_ok=True)
            except Exception:
                pass


@router.post("/download")
async def enqueue_download(req: DownloadRequest, background_tasks: BackgroundTasks):
    """Enqueue media processing job (with active deduplication) and return task_id for SSE tracking."""
    req.url = _validate_url_or_400(req.url)
    dedup_key = f"{req.url}|{req.mode}|{req.format_id or ''}|{req.output_format or ''}|{req.bitrate or ''}|{req.preset or ''}|{req.trim_start or ''}|{req.trim_end or ''}"
    existing = await task_manager.find_active_duplicate(dedup_key)
    if existing:
        return {
            "success": True,
            "task_id": existing["id"],
            "deduplicated": True,
            "message": "Reutilizando tarea activa para este mismo formato.",
        }

    task_id = str(uuid.uuid4())
    await task_manager.create_task(task_id, req.model_dump(), dedup_key=dedup_key)
    background_tasks.add_task(process_media_pipeline, task_id, req)
    return {
        "success": True,
        "task_id": task_id,
        "deduplicated": False,
        "message": "Tarea encolada correctamente.",
    }


@router.get("/tasks/{task_id}")
async def get_task_status(task_id: str):
    """Return latest known state of a task (used for SSE reconnect / recovery)."""
    task = await task_manager.get_task(task_id)
    if not task:
        raise HTTPException(status_code=404, detail="Tarea no encontrada o expirada.")
    return {
        "id": task.get("id"),
        "status": task.get("status"),
        "progress": task.get("progress"),
        "speed": task.get("speed"),
        "eta": task.get("eta"),
        "step": task.get("step"),
        "message": task.get("message"),
        "filename": task.get("filename"),
        "file_size": task.get("file_size"),
        "sha256": task.get("sha256"),
        "validation": task.get("validation"),
        "error": task.get("error"),
        "error_code": task.get("error_code"),
        "diagnostic": task.get("diagnostic"),
    }


@router.post("/tasks/{task_id}/cancel")
async def cancel_task_endpoint(task_id: str):
    """Cancel an in-flight download/transcoding task and immediately kill active FFmpeg."""
    kill_active_ffmpeg(task_id)
    task = await task_manager.cancel_task(task_id)
    if not task:
        raise HTTPException(status_code=404, detail="Tarea no encontrada.")
    return {"success": True, "task_id": task_id, "status": task.get("status")}


@router.get("/progress/{task_id}")
async def get_progress_sse(task_id: str):
    """Server-Sent Events endpoint streaming real-time task status, heartbeats & validation metadata."""
    async def event_generator():
        async for data in task_manager.subscribe(task_id):
            if data.get("heartbeat"):
                yield ": heartbeat\n\n"
                continue
            clean_data = {
                "id": data.get("id"),
                "status": data.get("status"),
                "progress": data.get("progress"),
                "speed": data.get("speed"),
                "eta": data.get("eta"),
                "step": data.get("step"),
                "message": data.get("message"),
                "filename": data.get("filename"),
                "file_size": data.get("file_size"),
                "sha256": data.get("sha256"),
                "validation": data.get("validation"),
                "error": data.get("error"),
                "error_code": data.get("error_code"),
                "diagnostic": data.get("diagnostic"),
            }
            yield f"data: {json.dumps(clean_data)}\n\n"
            if data.get("status") in ("completed", "failed", "cancelled", "not_found"):
                break

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


@router.get("/file/{task_id}")
async def download_file(task_id: str):
    """Serve the verified final file with path-traversal protection, Range support, and SHA-256 header."""
    task = await task_manager.get_task(task_id)
    if not task:
        raise HTTPException(status_code=404, detail="Tarea no encontrada.")
    if task.get("status") != "completed":
        raise HTTPException(status_code=400, detail="El archivo aún no ha terminado de procesarse y validarse.")

    file_path_str = task.get("file_path")
    if not file_path_str:
        raise HTTPException(status_code=404, detail="Ruta de archivo no registrada.")
    file_path = Path(file_path_str)
    if not is_path_within_temp(file_path):
        raise HTTPException(status_code=403, detail="Acceso denegado: ruta fuera del almacenamiento temporal aislado.")
    if not file_path.exists() or file_path.stat().st_size <= 0:
        raise HTTPException(
            status_code=404,
            detail="El archivo expiró o fue eliminado del disco efímero (STORAGE_UNAVAILABLE).",
        )

    await task_manager.update_task(task_id, delivered_count=int(task.get("delivered_count") or 0) + 1)

    filename = task.get("filename", "download")
    guessed_mime, _ = mimetypes.guess_type(filename)
    media_type = guessed_mime or "application/octet-stream"
    headers = {
        "Cache-Control": "no-store",
        "Accept-Ranges": "bytes",
    }
    if task.get("sha256"):
        headers["X-File-SHA256"] = str(task["sha256"])

    return FileResponse(
        path=file_path,
        filename=filename,
        media_type=media_type,
        headers=headers,
    )


@router.get("/plugin/download")
async def download_extension_plugin():
    """Package and serve the Manifest V3 browser extension as a ready-to-install ZIP."""
    ext_dir = Path(__file__).resolve().parent.parent.parent / "extension"
    if not ext_dir.exists():
        raise HTTPException(status_code=404, detail="Carpeta de extensión no encontrada.")

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for file_path in sorted(ext_dir.rglob("*")):
            if file_path.is_file():
                zf.write(file_path, arcname=f"vVideosdownloaderPro-extension/{file_path.relative_to(ext_dir)}")
    buf.seek(0)
    return StreamingResponse(
        buf,
        media_type="application/zip",
        headers={
            "Content-Disposition": 'attachment; filename="vVideosdownloaderPro-extension.zip"',
            "Cache-Control": "no-store",
        },
    )


@router.post("/cookies")
async def upload_cookies(
    file: UploadFile = File(...),
    x_admin_token: Optional[str] = Header(default=None),
):
    """Upload a Netscape cookies.txt file for authenticated extraction (Meta/YouTube)."""
    required_token = os.getenv("COOKIES_ADMIN_TOKEN", "").strip()
    if required_token and x_admin_token != required_token:
        raise HTTPException(status_code=403, detail="Token de administración inválido.")

    filename = (file.filename or "").lower()
    if not filename.endswith(".txt"):
        raise HTTPException(status_code=400, detail="Solo se permiten archivos .txt en formato Netscape.")

    try:
        content = await file.read()
        raw_text = content.decode("utf-8", errors="ignore")
        bytes_written, session_status, filter_stats = _save_and_verify_cookies(raw_text)
        return {
            "success": True,
            "message": (
                f"Cookies filtradas y guardadas ({filter_stats['kept']} activas; "
                f"{filter_stats['dropped_unrelated']} dominios ajenos descartados por seguridad)."
            ),
            "bytes_written": bytes_written,
            "filter_stats": filter_stats,
            "session": session_status,
        }
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"No se pudo guardar cookies.txt: {e}")


class CookiesSyncRequest(BaseModel):
    netscape_cookies: str
    domains: Optional[list[str]] = None
    user_agent: Optional[str] = None


@router.post("/cookies/sync")
async def sync_cookies_json(
    payload: CookiesSyncRequest,
    x_admin_token: Optional[str] = Header(default=None),
):
    """Receive Netscape cookies directly from the Chrome/Edge extension as JSON."""
    required_token = os.getenv("COOKIES_ADMIN_TOKEN", "").strip()
    if required_token and x_admin_token != required_token:
        raise HTTPException(status_code=403, detail="Token de administración inválido.")

    try:
        bytes_written, session_status, filter_stats = _save_and_verify_cookies(
            payload.netscape_cookies,
            user_agent=payload.user_agent,
        )
        return {
            "success": True,
            "message": (
                f"Cookies sincronizadas ({filter_stats['kept']} activas; "
                f"{filter_stats['dropped_unrelated']} dominios ajenos descartados)."
            ),
            "bytes_written": bytes_written,
            "filter_stats": filter_stats,
            "session": session_status,
        }
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"No se pudo guardar cookies.txt: {e}")


@router.post("/cookies/test")
async def test_cookies_endpoint():
    """Run a fast live diagnostic check of the saved cookies.txt against YouTube."""
    session = inspect_cookies_file(COOKIES_FILE)
    if not session["loaded"] or not session["valid_format"]:
        return {
            "success": False,
            "status": "no_cookies",
            "message": "No hay un cookies.txt válido cargado en el servidor.",
            "session": session,
        }

    test_url = "https://www.youtube.com/watch?v=jNQXAC9IVRw"
    try:
        data = await extractor.analyze_url(test_url, bypass_cache=True)
        return {
            "success": True,
            "status": "ok",
            "message": f"Cookies operativas: extracción verificada ('{data.get('title', 'OK')}').",
            "session": session,
            "last_diagnostic": get_last_diagnostic(),
        }
    except Exception as e:
        msg = str(e)
        lower = msg.lower()
        if "datacenter" in lower or "ip" in lower or "bot" in lower:
            status = "datacenter_blocked"
        elif "expirad" in lower or "sign in" in lower or "iniciar sesión" in lower:
            status = "cookies_expired"
        else:
            status = "error"
        return {
            "success": False,
            "status": status,
            "message": msg[:300],
            "session": session,
            "last_diagnostic": get_last_diagnostic(),
        }


@router.get("/cookies/status")
async def cookies_status():
    """Return per-platform session status, environment mode, and last diagnostic without exposing cookie values."""
    return {
        "success": True,
        "environment": "cloud" if IS_CLOUD_ENV else "local",
        "local_browser_source": get_local_browser_source(),
        "supported_browsers": list(SUPPORTED_LOCAL_BROWSERS),
        "session": inspect_cookies_file(COOKIES_FILE),
        "last_diagnostic": get_last_diagnostic(),
    }


@router.delete("/cookies")
async def delete_cookies(x_admin_token: Optional[str] = Header(default=None)):
    """Securely wipe the encrypted cookie vault and reset browser cookie source."""
    required_token = os.getenv("COOKIES_ADMIN_TOKEN", "").strip()
    if required_token and x_admin_token != required_token:
        raise HTTPException(status_code=403, detail="Token de administración inválido.")

    removed = clear_encrypted_cookies()
    set_local_browser_source(None)
    if USER_AGENT_FILE.exists():
        try:
            USER_AGENT_FILE.unlink(missing_ok=True)
        except Exception:
            pass
    return {
        "success": True,
        "removed": removed,
        "message": "Sesión y bóveda de cookies eliminadas de forma segura.",
        "session": inspect_cookies_file(COOKIES_FILE),
    }


class BrowserCookiesRequest(BaseModel):
    browser: Optional[str] = None  # "chrome", "edge", "brave", "firefox", or None to disable


@router.post("/cookies/browser")
async def configure_local_browser_cookies(payload: BrowserCookiesRequest):
    """Enable or disable yt-dlp --cookies-from-browser when running on Local PC."""
    if IS_CLOUD_ENV:
        raise HTTPException(
            status_code=400,
            detail="La lectura directa del navegador (--cookies-from-browser) solo está disponible en el Motor Local PC.",
        )
    selected = set_local_browser_source(payload.browser)
    return {
        "success": True,
        "local_browser_source": selected,
        "message": (
            f"Lectura automática activada para {selected.capitalize()} (con fallback seguro si la base está bloqueada)."
            if selected
            else "Lectura directa de navegador desactivada."
        ),
    }


# =========================================================================
# WATERMARK REMOVAL MODULE (LEVEL 2 & LEVEL 3)
# =========================================================================


async def process_delogo_pipeline(task_id: str, req: WatermarkDelogoRequest):
    """Level 2 Watermark Remover Pipeline: Fast FFmpeg Delogo."""
    try:
        async with task_manager.semaphore:
            await task_manager.update_task(
                task_id,
                status="downloading",
                progress=10,
                step="Descargando",
                message="Extrayendo stream para eliminación de marca...",
            )

            source_file, info = await extractor.download_media(
                url=req.url,
                progress_callback=_make_download_progress_cb(task_id, 10.0, 0.45),
            )
            effective_duration = float(req.duration or info.get("duration") or 0)
            effective_title = req.title or info.get("title") or "video"

            await task_manager.update_task(
                task_id,
                status="transcoding",
                progress=60,
                step="Delogo FFmpeg",
                message="Interpolando píxeles circundantes sobre la marca de agua...",
            )

            final_file = await converter.delogo_video(
                input_path=source_file,
                box=req.box.model_dump(),
                start_time=req.start_time,
                end_time=req.end_time,
                duration=effective_duration,
                progress_callback=_make_transcode_progress_cb(task_id, 60.0, 0.35),
            )

            clean_title = sanitize_filename(f"clean_{effective_title}")
            final_filename = f"{clean_title}_delogo.mp4"
            file_size = final_file.stat().st_size if final_file.exists() else 0

            await task_manager.update_task(
                task_id,
                status="completed",
                progress=100,
                step="Completado",
                message="¡Marca de agua eliminada con éxito (FFmpeg Express)!",
                file_path=str(final_file),
                filename=final_filename,
                file_size=file_size,
            )
    except Exception as e:
        await task_manager.update_task(
            task_id,
            status="failed",
            error=str(e),
            message=f"Error al eliminar marca de agua: {str(e)}",
        )


async def process_inpaint_pipeline(task_id: str, req: WatermarkInpaintRequest):
    """Level 3 Watermark Remover Pipeline: Async ProPainter worker with FFmpeg Delogo fallback."""
    try:
        async with task_manager.semaphore:
            await task_manager.update_task(
                task_id,
                status="downloading",
                progress=5,
                step="Descargando",
                message="Descargando stream de alta resolución...",
            )

            source_file, info = await extractor.download_media(
                url=req.url,
                progress_callback=_make_download_progress_cb(task_id, 5.0, 0.35),
            )
            effective_duration = float(req.duration or info.get("duration") or 0)
            effective_title = req.title or info.get("title") or "video"

            propainter_url = os.getenv("PROPAINTER_API_URL", "http://localhost:8001").rstrip("/")
            use_remote_service = False

            async with httpx.AsyncClient(timeout=10.0) as client:
                try:
                    r = await client.get(f"{propainter_url}/docs", timeout=1.5)
                    use_remote_service = r.status_code == 200
                except Exception:
                    use_remote_service = False

                if use_remote_service:
                    await task_manager.update_task(
                        task_id,
                        status="transcoding",
                        progress=45,
                        step="Inpainting Neuronal",
                        message="Enviando al microservicio ProPainter (Flow-guided Optical Flow)...",
                    )
                    inpaint_payload = {
                        "video_path": str(source_file.resolve()),
                        "bbox": req.box.model_dump(),
                        "subvideo_length": req.subvideo_length or 40,
                    }
                    resp = await client.post(
                        f"{propainter_url}/api/v1/inpaint",
                        json=inpaint_payload,
                        timeout=30.0,
                    )
                    resp.raise_for_status()
                    worker_task_id = resp.json().get("task_id")

                    for step_num in range(1, 60):
                        await asyncio.sleep(2)
                        st_resp = await client.get(
                            f"{propainter_url}/api/v1/status/{worker_task_id}",
                            timeout=10.0,
                        )
                        st_data = st_resp.json()
                        st_status = st_data.get("status")

                        pct = 45.0 + min(50.0, step_num * 1.5)
                        await task_manager.update_task(
                            task_id,
                            progress=round(pct, 1),
                            message=f"Inpainting neuronal: {st_status}...",
                        )

                        if st_status == "completed":
                            final_file = Path(st_data["result_path"])
                            break
                        if st_status == "failed":
                            raise RuntimeError(f"ProPainter falló: {st_data.get('error')}")
                    else:
                        raise TimeoutError("Tiempo de espera agotado en microservicio ProPainter.")

                    done_message = "¡Inpainting neuronal (ProPainter) finalizado con éxito!"
                else:
                    await task_manager.update_task(
                        task_id,
                        status="transcoding",
                        progress=50,
                        step="Delogo Adaptativo",
                        message=(
                            "Microservicio ProPainter no conectado; "
                            "aplicando interpolación espacial FFmpeg Delogo..."
                        ),
                    )
                    final_file = await converter.delogo_video(
                        input_path=source_file,
                        box=req.box.model_dump(),
                        start_time=req.start_time,
                        end_time=req.end_time,
                        duration=effective_duration,
                        progress_callback=_make_transcode_progress_cb(task_id, 50.0, 0.45),
                    )
                    done_message = (
                        "¡Marca de agua procesada con FFmpeg Delogo! "
                        "(Conecta PROPAINTER_API_URL para inpainting neuronal completo.)"
                    )

            clean_title = sanitize_filename(f"inpaint_{effective_title}")
            final_filename = f"{clean_title}_clean.mp4"
            file_size = final_file.stat().st_size if final_file.exists() else 0

            await task_manager.update_task(
                task_id,
                status="completed",
                progress=100,
                step="Completado",
                message=done_message,
                file_path=str(final_file),
                filename=final_filename,
                file_size=file_size,
            )
    except Exception as e:
        await task_manager.update_task(
            task_id,
            status="failed",
            error=str(e),
            message=f"Error en inpainting neuronal: {str(e)}",
        )


@router.post("/watermark/delogo")
async def remove_watermark_delogo(req: WatermarkDelogoRequest, background_tasks: BackgroundTasks):
    """Level 2 Fast Delogo Watermark Removal."""
    _validate_url_or_400(req.url)
    task_id = str(uuid.uuid4())
    await task_manager.create_task(task_id, req.model_dump())
    background_tasks.add_task(process_delogo_pipeline, task_id, req)
    return {
        "success": True,
        "task_id": task_id,
        "method": "ffmpeg_delogo",
        "message": "Tarea de eliminación de marca de agua (FFmpeg Delogo) encolada.",
    }


@router.post("/watermark/ai-inpaint")
async def remove_watermark_inpaint(req: WatermarkInpaintRequest, background_tasks: BackgroundTasks):
    """Level 3 Neural Video Inpainting (ProPainter / LaMa)."""
    _validate_url_or_400(req.url)
    task_id = str(uuid.uuid4())
    await task_manager.create_task(task_id, req.model_dump())
    background_tasks.add_task(process_inpaint_pipeline, task_id, req)
    return {
        "success": True,
        "task_id": task_id,
        "method": "ai_propainter",
        "message": "Tarea de inpainting neuronal (ProPainter) encolada.",
    }


@router.get("/health")
async def health_check():
    """Return verified runtime capabilities (yt-dlp, EJS, Deno/Node, FFmpeg/FFprobe, PO Token) and encrypted vault status."""
    session = inspect_cookies_file(COOKIES_FILE)
    runtime = probe_runtime_capabilities()
    return {
        "status": "online",
        "version": APP_VERSION,
        "environment": "cloud" if IS_CLOUD_ENV else "local",
        "local_browser_source": get_local_browser_source(),
        "yt_dlp_version": runtime["yt_dlp_version"],
        "js_runtimes": runtime["working_js_runtime_names"],
        "runtime": runtime,
        "ffmpeg": runtime["ffmpeg"]["path"],
        "cookies_loaded": session["loaded"] and session["valid_format"],
        "cookies_encrypted": bool(session.get("encrypted")),
        "authenticated_platforms": session["authenticated_platforms"],
        "last_diagnostic": get_last_diagnostic(),
        "platform": f"vVideosdownloaderPro v{APP_VERSION} Auto-Hybrid Verified Engine",
    }
