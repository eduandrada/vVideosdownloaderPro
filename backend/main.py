import asyncio
import gc
import os
import re as _re
import time
from collections import defaultdict, deque
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import JSONResponse

from config import ALLOWED_ORIGINS, APP_VERSION, TEMP_DIR, bootstrap_cookies_from_env
from routers.download import router as download_router
from services.task_manager import task_manager

# Anti-traffic & memory guard settings
_RATE_LIMIT_PER_MIN = int(os.getenv("RATE_LIMIT_PER_MIN", "30"))
_MAX_TEMP_MB = int(os.getenv("MAX_TEMP_MB", "400" if os.getenv("RENDER") else "2000"))
_AUTO_SHUTDOWN_MINUTES = int(os.getenv("AUTO_SHUTDOWN_MINUTES", "0"))
_IP_REQUEST_LOG: dict[str, deque[float]] = defaultdict(deque)


def _enforce_temp_quota():
    """Evict oldest temporary files when TEMP_DIR exceeds MAX_TEMP_MB to prevent disk/RAM exhaustion."""
    try:
        files = [
            p for p in TEMP_DIR.glob("*")
            if p.is_file() and p.name not in (".gitkeep", ".tasks_state.json")
        ]
        total_bytes = sum(p.stat().st_size for p in files)
        limit_bytes = _MAX_TEMP_MB * 1024 * 1024
        if total_bytes <= limit_bytes:
            return
        files.sort(key=lambda p: p.stat().st_mtime)
        for p in files:
            if total_bytes <= limit_bytes * 0.7:
                break
            sz = p.stat().st_size
            p.unlink(missing_ok=True)
            total_bytes -= sz
        gc.collect()
    except Exception:
        pass


@asynccontextmanager
async def lifespan(app: FastAPI):
    bootstrap_cookies_from_env()

    async def periodic_cleanup():
        while True:
            await asyncio.sleep(180)  # every 3 minutes
            await task_manager.cleanup_expired_files()
            _enforce_temp_quota()
            gc.collect()

    cleanup_task = asyncio.create_task(periodic_cleanup())

    shutdown_task = None
    if _AUTO_SHUTDOWN_MINUTES > 0:
        async def auto_shutdown_timer():
            print(f"[timer] Temporizador activo: el motor se detendra automaticamente en {_AUTO_SHUTDOWN_MINUTES} minutos.")
            await asyncio.sleep(_AUTO_SHUTDOWN_MINUTES * 60)
            print("[timer] Tiempo cumplido. Apagando Motor Local limpiamente...")
            os._exit(0)
        shutdown_task = asyncio.create_task(auto_shutdown_timer())

    yield
    cleanup_task.cancel()
    if shutdown_task:
        shutdown_task.cancel()


app = FastAPI(
    title=f"vVideosdownloaderPro v{APP_VERSION} API",
    description=(
        "Motor híbrido automático con bóveda encriptada (Fernet AES), FFmpeg H.264 universal y descarga verificable. "
        "Desarrollado por Eduardo Andrada / Catamarca."
    ),
    version=APP_VERSION,
    lifespan=lifespan,
)

# CORS: avoid pairing wildcard "*" with allow_credentials=True.
# Always allow Render production origins, local PC & Wi-Fi LAN origins (iPhone/Android),
# and Chrome Private Network Access (HTTPS Render -> http://127.0.0.1:8000).
import inspect as _inspect

_allow_all = "*" in ALLOWED_ORIGINS
_cors_kwargs = {
    "allow_origins": ["*"] if _allow_all else ALLOWED_ORIGINS,
    "allow_origin_regex": None if _allow_all else r"^https://.*\.onrender\.com$|^http://(localhost|127\.0\.0\.1|192\.168\.\d+\.\d+|10\.\d+\.\d+\.\d+)(:\d+)?$",
    "allow_credentials": not _allow_all,
    "allow_methods": ["*"],
    "allow_headers": ["*"],
}
if "allow_private_network" in _inspect.signature(CORSMiddleware.__init__).parameters:
    _cors_kwargs["allow_private_network"] = True
app.add_middleware(CORSMiddleware, **_cors_kwargs)
app.add_middleware(GZipMiddleware, minimum_size=1024)


@app.middleware("http")
async def private_network_access_and_rate_limit_middleware(request: Request, call_next):
    """Enforce per-IP anti-traffic protection on heavy endpoints and PNA headers for local engine."""
    path = request.url.path
    if request.method == "POST" and path.startswith(("/api/analyze", "/api/info", "/api/extract", "/api/download")):
        client_ip = (request.headers.get("x-forwarded-for") or (request.client.host if request.client else "local")).split(",")[0].strip()
        now = time.monotonic()
        if len(_IP_REQUEST_LOG) > 1000:
            stale_ips = [ip for ip, dq in _IP_REQUEST_LOG.items() if not dq or now - dq[-1] > 120.0]
            for ip in stale_ips:
                _IP_REQUEST_LOG.pop(ip, None)
        bucket = _IP_REQUEST_LOG[client_ip]
        while bucket and now - bucket[0] > 60.0:
            bucket.popleft()
        if len(bucket) >= _RATE_LIMIT_PER_MIN:
            return JSONResponse(
                status_code=429,
                content={"detail": f"Protección anti-tráfico activa: espera unos segundos (máximo {_RATE_LIMIT_PER_MIN} solicitudes/min)."},
            )
        bucket.append(now)

    response = await call_next(request)
    if request.headers.get("access-control-request-private-network") == "true" or request.method == "OPTIONS":
        response.headers.setdefault("Access-Control-Allow-Private-Network", "true")
    return response

# Mount routes
app.include_router(download_router)


@app.exception_handler(Exception)
async def unhandled_exception_handler(request: Request, exc: Exception):
    """Always answer with JSON so the frontend can show a readable message."""
    msg = _re.sub(r"^(ERROR:\s*(\[[^\]]+\]\s*)?)+", "", str(exc)).strip() or exc.__class__.__name__
    origin = request.headers.get("origin")
    headers = {}
    if _allow_all:
        headers["Access-Control-Allow-Origin"] = "*"
    elif origin and (origin in ALLOWED_ORIGINS or origin.endswith(".onrender.com")):
        headers["Access-Control-Allow-Origin"] = origin
        headers["Access-Control-Allow-Credentials"] = "true"

    return JSONResponse(
        status_code=500,
        content={"detail": f"Error interno del motor: {msg[:400]}"},
        headers=headers,
    )


@app.get("/")
def read_root():
    return {
        "service": f"vVideosdownloaderPro v{APP_VERSION} Auto-Hybrid Media Engine",
        "version": APP_VERSION,
        "developer": "Eduardo Andrada / Catamarca",
        "status": "active",
        "docs": "/docs",
        "health": "/api/health",
    }


if __name__ == "__main__":
    import uvicorn
    uvicorn.run("main:app", host="0.0.0.0", port=8000, reload=True)
