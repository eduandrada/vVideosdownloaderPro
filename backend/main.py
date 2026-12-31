import asyncio
import re as _re
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from config import ALLOWED_ORIGINS, APP_VERSION, bootstrap_cookies_from_env
from routers.download import router as download_router
from services.task_manager import task_manager


@asynccontextmanager
async def lifespan(app: FastAPI):
    bootstrap_cookies_from_env()

    async def periodic_cleanup():
        while True:
            await asyncio.sleep(300)  # every 5 minutes
            await task_manager.cleanup_expired_files()

    cleanup_task = asyncio.create_task(periodic_cleanup())
    yield
    cleanup_task.cancel()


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


@app.middleware("http")
async def private_network_access_middleware(request: Request, call_next):
    """Ensure Private Network Access header is also present on older Starlette versions."""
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
