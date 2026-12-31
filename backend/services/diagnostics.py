"""
Centralized error diagnostic engine for vVideosdownloaderPro v4.0.0.
Maps raw extractor, FFmpeg, storage, and network failures to structured,
actionable diagnostic payloads without exposing sensitive cookie values.
"""

from typing import Any, Dict, Optional, Tuple

ERROR_CATALOG: Dict[str, Dict[str, Any]] = {
    "AUTH_REQUIRED": {
        "http_status": 422,
        "what_happened": "Esta publicación o historia requiere inicio de sesión autenticado (ej. Instagram Stories o contenido privado).",
        "probable_cause": "No hay cookies activas y vigentes para esta plataforma en el motor actual.",
        "auto_resolvable": True,
        "user_action": "Sincroniza automáticamente con el Motor Local PC / Plugin, o carga tus cookies.txt manualmente en Anti-Bloqueos.",
        "retryable": True,
    },
    "YOUTUBE_JS_RUNTIME_MISSING": {
        "http_status": 503,
        "what_happened": "No se encontró un entorno JavaScript operativo (Deno o Node.js) para YouTube.",
        "probable_cause": "yt-dlp 2026 requiere Deno o Node.js para resolver firmas de reproductor (EJS).",
        "auto_resolvable": False,
        "user_action": "Instala Deno o Node.js en el servidor/PC y reinicia el motor.",
        "retryable": False,
    },
    "YOUTUBE_EJS_MISSING": {
        "http_status": 503,
        "what_happened": "Faltan componentes EJS necesarios para extraer formatos completos de YouTube.",
        "probable_cause": "El paquete yt-dlp-ejs o los scripts EJS remotos no están disponibles.",
        "auto_resolvable": True,
        "user_action": "Actualiza yt-dlp y verifica acceso a GitHub para componentes EJS.",
        "retryable": True,
    },
    "YOUTUBE_PO_TOKEN_REQUIRED": {
        "http_status": 502,
        "what_happened": "YouTube exigió un PO Token para entregar este formato desde esta IP.",
        "probable_cause": "La IP del servidor (Render/datacenter) requiere prueba de cliente (PO Token).",
        "auto_resolvable": False,
        "user_action": "Usa el Motor Local PC (Iniciar_Motor_Local.bat) o configura un proveedor PO Token / YTDLP_PROXY.",
        "retryable": True,
    },
    "YOUTUBE_PO_TOKEN_PROVIDER_MISSING": {
        "http_status": 502,
        "what_happened": "Se requiere un proveedor de PO Token, pero no hay ninguno instalado o activo.",
        "probable_cause": "No se detectó bgutil-ytdlp-pot-provider ni YTDLP_PO_TOKEN_PROVIDER_URL.",
        "auto_resolvable": False,
        "user_action": "Usa el Motor Local PC o configura un proveedor compatible de PO Token.",
        "retryable": False,
    },
    "YOUTUBE_COOKIES_INVALID": {
        "http_status": 422,
        "what_happened": "El archivo cookies.txt cargado es inválido o no contiene tokens de sesión de YouTube.",
        "probable_cause": "Faltan cookies de autenticación (SAPISID, __Secure-1PSID, __Secure-3PSID o LOGIN_INFO).",
        "auto_resolvable": False,
        "user_action": "Inicia sesión en YouTube y vuelve a sincronizar cookies desde Anti-Bloqueos o la extensión.",
        "retryable": False,
    },
    "YOUTUBE_COOKIES_EXPIRED": {
        "http_status": 422,
        "what_happened": "Las cookies de sesión de YouTube han expirado o fueron revocadas.",
        "probable_cause": "La sesión del navegador caducó o YouTube invalidó los tokens.",
        "auto_resolvable": False,
        "user_action": "Abre YouTube en tu navegador, verifica que estés logueado y re-sincroniza cookies.",
        "retryable": True,
    },
    "YOUTUBE_VIDEO_PRIVATE": {
        "http_status": 422,
        "what_happened": "El video es privado o requiere autorización específica del propietario.",
        "probable_cause": "El autor restringió el acceso del video.",
        "auto_resolvable": False,
        "user_action": "Solo puedes descargarlo si tienes permiso y sincronizas tu sesión autorizada.",
        "retryable": False,
    },
    "YOUTUBE_VIDEO_UNAVAILABLE": {
        "http_status": 422,
        "what_happened": "El video no está disponible o fue eliminado por la plataforma.",
        "probable_cause": "El enlace es incorrecto, fue borrado o tiene restricción geográfica.",
        "auto_resolvable": False,
        "user_action": "Verifica que el enlace abra correctamente en tu navegador.",
        "retryable": False,
    },
    "YOUTUBE_FORMAT_UNAVAILABLE": {
        "http_status": 422,
        "what_happened": "El formato o resolución solicitada no está disponible para este video.",
        "probable_cause": "YouTube no ofrece esa combinación exacta de resolución/códec para este enlace.",
        "auto_resolvable": True,
        "user_action": "Selecciona otra resolución disponible en la tarjeta de formatos.",
        "retryable": True,
    },
    "YOUTUBE_HTTP_403": {
        "http_status": 502,
        "what_happened": "La plataforma rechazó la descarga con HTTP 403 (Forbidden).",
        "probable_cause": "Token de stream expirado, IP limitada o firma de reproductor desactualizada.",
        "auto_resolvable": True,
        "user_action": "Reintenta el análisis o cambia al Motor Local PC desde Anti-Bloqueos.",
        "retryable": True,
    },
    "YOUTUBE_IP_RESTRICTED": {
        "http_status": 502,
        "what_happened": "YouTube restringió la IP del servidor (bloqueo de IP de datacenter).",
        "probable_cause": "Las IPs compartidas de nube (Render/AWS) reciben verificación anti-bot estricta.",
        "auto_resolvable": False,
        "user_action": "Activa el Motor Local PC (Iniciar_Motor_Local.bat) o configura YTDLP_PROXY residencial.",
        "retryable": True,
    },
    "NETWORK_TIMEOUT": {
        "http_status": 504,
        "what_happened": "Se agotó el tiempo de espera al consultar la plataforma.",
        "probable_cause": "Latencia alta, limitación de IP en nube o caída temporal de red.",
        "auto_resolvable": True,
        "user_action": "Reintenta en unos segundos o cambia al Motor Local PC.",
        "retryable": True,
    },
    "FFMPEG_MISSING": {
        "http_status": 503,
        "what_happened": "No se encontró el binario FFmpeg operativo en el servidor.",
        "probable_cause": "FFmpeg no está instalado o no tiene permisos de ejecución.",
        "auto_resolvable": False,
        "user_action": "Instala FFmpeg o reinstala imageio-ffmpeg en el entorno del backend.",
        "retryable": False,
    },
    "FFMPEG_CONVERSION_FAILED": {
        "http_status": 500,
        "what_happened": "FFmpeg falló al combinar pistas o convertir el archivo multimedia.",
        "probable_cause": "Stream corrupto, códec incompatible o espacio temporal insuficiente.",
        "auto_resolvable": False,
        "user_action": "Intenta con formato MP4 estándar o selecciona otra calidad de origen.",
        "retryable": True,
    },
    "FILE_VALIDATION_FAILED": {
        "http_status": 500,
        "what_happened": "El archivo generado no superó la verificación de integridad (FFprobe).",
        "probable_cause": "La descarga resultó incompleta, vacía o sin pistas válidas de audio/video.",
        "auto_resolvable": False,
        "user_action": "Reintenta la descarga seleccionando otra calidad.",
        "retryable": True,
    },
    "STORAGE_UNAVAILABLE": {
        "http_status": 507,
        "what_happened": "El almacenamiento temporal no está disponible o el archivo expiró.",
        "probable_cause": "Reinicio del contenedor efímero de Render o limpieza automática por TTL.",
        "auto_resolvable": False,
        "user_action": "Vuelve a ejecutar la descarga para generar un archivo nuevo.",
        "retryable": True,
    },
    "DOWNLOAD_INTERRUPTED": {
        "http_status": 499,
        "what_happened": "La descarga fue cancelada o interrumpida antes de finalizar.",
        "probable_cause": "Cancelación del usuario, desconexión de red o tiempo máximo excedido.",
        "auto_resolvable": False,
        "user_action": "Puedes iniciar la descarga nuevamente desde la tarjeta del video.",
        "retryable": True,
    },
}


def build_diagnostic_error(code: str, detail: Optional[str] = None) -> Tuple[int, Dict[str, Any]]:
    """Build a structured error response dict + HTTP status from a known diagnostic code."""
    spec = ERROR_CATALOG.get(code)
    if not spec:
        return 502, {
            "code": code,
            "what_happened": detail or "Error durante la extracción o procesamiento.",
            "probable_cause": "Fallo reportado por el extractor o plataforma de origen.",
            "auto_resolvable": False,
            "user_action": "Verifica el enlace y vuelve a intentarlo.",
            "retryable": True,
        }
    payload = {
        "code": code,
        "what_happened": spec["what_happened"],
        "probable_cause": spec["probable_cause"],
        "auto_resolvable": spec["auto_resolvable"],
        "user_action": spec["user_action"],
        "retryable": spec["retryable"],
    }
    if detail:
        payload["technical_detail"] = detail[:300]
    return int(spec["http_status"]), payload


def classify_raw_error(
    raw_message: str,
    *,
    cookies_loaded: bool = False,
    yt_session_detected: bool = False,
    po_token_provider_available: bool = False,
) -> Tuple[str, int, Dict[str, Any]]:
    """Classify an arbitrary exception message into one of the canonical v4.0.0 error codes."""
    msg = (raw_message or "").strip()
    lower = msg.lower()

    if "po token" in lower or "potoken" in lower:
        code = "YOUTUBE_PO_TOKEN_REQUIRED" if po_token_provider_available else "YOUTUBE_PO_TOKEN_PROVIDER_MISSING"
    elif "no supported javascript runtime" in lower or "js runtime" in lower:
        code = "YOUTUBE_JS_RUNTIME_MISSING"
    elif "ejs" in lower and ("missing" in lower or "not found" in lower):
        code = "YOUTUBE_EJS_MISSING"
    elif "you need to log in" in lower or "login required" in lower or "cookies-from-browser" in lower or "logged-in" in lower or "instagram:story" in lower:
        code = "AUTH_REQUIRED"
    elif "private video" in lower or "video is private" in lower:
        code = "YOUTUBE_VIDEO_PRIVATE"
    elif "requested format is not available" in lower or "format is not available" in lower:
        code = "YOUTUBE_FORMAT_UNAVAILABLE"
    elif "timed out" in lower or "timeout" in lower or "tiempo de espera" in lower:
        code = "NETWORK_TIMEOUT"
    elif "sign in to confirm" in lower or "not a bot" in lower:
        if cookies_loaded and yt_session_detected:
            code = "YOUTUBE_IP_RESTRICTED"
        elif cookies_loaded and not yt_session_detected:
            code = "YOUTUBE_COOKIES_INVALID"
        else:
            code = "YOUTUBE_IP_RESTRICTED"
    elif "cookies" in lower and ("expired" in lower or "expirad" in lower):
        code = "YOUTUBE_COOKIES_EXPIRED"
    elif "403" in lower or "forbidden" in lower:
        code = "YOUTUBE_HTTP_403"
    elif "video unavailable" in lower or "not available" in lower or "404" in lower or "not found" in lower:
        code = "YOUTUBE_VIDEO_UNAVAILABLE"
    elif "ffmpeg" in lower and ("not found" in lower or "no such file" in lower):
        code = "FFMPEG_MISSING"
    elif "ffmpeg" in lower:
        code = "FFMPEG_CONVERSION_FAILED"
    elif "validación" in lower or "ffprobe" in lower or "integridad" in lower:
        code = "FILE_VALIDATION_FAILED"
    elif "cancelad" in lower or "interrump" in lower:
        code = "DOWNLOAD_INTERRUPTED"
    else:
        code = "EXTRACTION_ERROR"

    http_status, diag = build_diagnostic_error(code, detail=msg)
    return code, http_status, diag
