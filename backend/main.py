import asyncio
import gc
import hmac
import os
import re as _re
import time
from collections import defaultdict, deque
from contextlib import asynccontextmanager

from fastapi import FastAPI, Header, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import HTMLResponse, JSONResponse
from pydantic import BaseModel

from config import ALLOWED_ORIGINS, APP_VERSION, COOKIES_FILE, TEMP_DIR, bootstrap_cookies_from_env
from cookies_manager import cookies_manager
from routers.download import router as download_router
from services.cookie_vault import save_encrypted_cookies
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


# ---------------------------------------------------------------------------
# Admin Hot-Reload Cookie Pool Endpoints (Extension + Mobile Panel)
# ---------------------------------------------------------------------------
class AdminUpdateCookiesRequest(BaseModel):
    cookies_txt: str


@app.post("/admin/update-cookies")
async def admin_update_cookies(
    payload: AdminUpdateCookiesRequest,
    x_admin_token: str = Header(default="", alias="X-Admin-Token"),
):
    expected_token = os.getenv("ADMIN_TOKEN", "").strip()
    if not expected_token or not hmac.compare_digest(x_admin_token.strip(), expected_token):
        raise HTTPException(status_code=403, detail="Token de administrador inválido o no configurado.")

    loaded_blocks = cookies_manager.update_cookies(payload.cookies_txt)
    # Keep encrypted vault synchronized with first block so /api/health & /api/cookies/status stay accurate
    first_block = cookies_manager.get_next_cookie_content()
    if first_block:
        try:
            save_encrypted_cookies(first_block.encode("utf-8"), COOKIES_FILE)
        except Exception:
            pass
    print(f"[admin] Pool de cookies actualizado en caliente: {loaded_blocks} bloque(s) cargado(s).")
    return {"status": "ok", "cookies_cargadas": loaded_blocks}


@app.get("/admin/cookies-ui", response_class=HTMLResponse)
async def admin_cookies_ui():
    return HTMLResponse(
        content=f"""<!DOCTYPE html>
<html lang="es">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0, viewport-fit=cover" />
  <title>Admin Cookies — vVideosdownloaderPro v{APP_VERSION}</title>
  <style>
    * {{ box-sizing: border-box; margin: 0; padding: 0; }}
    body {{
      font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
      background: #06070b; color: #f1f5f9; min-height: 100dvh;
      display: flex; align-items: center; justify-content: center;
      padding: max(16px, env(safe-area-inset-top)) 16px max(24px, env(safe-area-inset-bottom));
    }}
    .card {{
      width: 100%; max-width: 560px; background: #0d101b;
      border: 1px solid rgba(255,255,255,0.12); border-radius: 20px;
      padding: 20px; box-shadow: 0 20px 50px rgba(0,0,0,0.55);
      display: flex; flex-direction: column; gap: 14px;
    }}
    h1 {{ font-size: 18px; font-weight: 800; color: #fff; }}
    .sub {{ font-size: 12px; color: #94a3b8; line-height: 1.45; }}
    label {{ font-size: 11px; font-weight: 700; text-transform: uppercase; letter-spacing: .06em; color: #67e8f9; display: block; margin-bottom: 6px; }}
    input[type="password"], input[type="file"], textarea {{
      width: 100%; background: #060811; color: #f8fafc;
      border: 1px solid rgba(255,255,255,0.14); border-radius: 12px;
      padding: 12px; font-size: 16px; outline: none;
    }}
    input[type="password"]:focus, textarea:focus {{ border-color: #38bdf8; }}
    textarea {{
      min-height: 200px; resize: vertical;
      font-family: ui-monospace, SFMono-Regular, Menlo, monospace; font-size: 13px;
    }}
    button {{
      width: 100%; padding: 14px; border: none; border-radius: 14px; cursor: pointer;
      background: linear-gradient(90deg, #7c3aed, #06b6d4); color: #fff;
      font-size: 15px; font-weight: 800; letter-spacing: .02em;
    }}
    button:disabled {{ opacity: 0.5; cursor: not-allowed; }}
    .msg {{
      padding: 12px; border-radius: 12px; font-size: 13px; font-weight: 600;
      display: none; line-height: 1.4;
    }}
    .msg.ok {{ display: block; background: rgba(16,185,129,0.14); border: 1px solid rgba(52,211,153,0.4); color: #6ee7b7; }}
    .msg.err {{ display: block; background: rgba(239,68,68,0.14); border: 1px solid rgba(248,113,113,0.4); color: #fca5a5; }}
  </style>
</head>
<body>
  <div class="card">
    <div>
      <h1>🔐 Panel Admin de Cookies (v{APP_VERSION})</h1>
      <p class="sub">Actualiza en caliente el pool rotativo de cookies Netscape para yt-dlp sin reiniciar Render. Usa <code>---COOKIE_SPLIT---</code> para separar múltiples cuentas.</p>
    </div>

    <div>
      <label for="token">Admin Token (X-Admin-Token)</label>
      <input id="token" type="password" placeholder="Ingresa ADMIN_TOKEN" autocomplete="off" />
    </div>

    <div>
      <label for="fileInput">Cargar archivo cookies.txt (opcional)</label>
      <input id="fileInput" type="file" accept=".txt,text/plain" />
    </div>

    <div>
      <label for="cookiesText">Contenido Netscape HTTP Cookie File</label>
      <textarea id="cookiesText" placeholder="# Netscape HTTP Cookie File&#10;.youtube.com&#9;TRUE&#9;/&#9;TRUE&#9;..."></textarea>
    </div>

    <button id="submitBtn" type="button">Actualizar Cookies en Caliente</button>
    <div id="statusMsg" class="msg"></div>
  </div>

  <script>
    const fileInput = document.getElementById("fileInput");
    const cookiesText = document.getElementById("cookiesText");
    const tokenInput = document.getElementById("token");
    const submitBtn = document.getElementById("submitBtn");
    const statusMsg = document.getElementById("statusMsg");

    fileInput.addEventListener("change", (e) => {{
      const file = e.target.files && e.target.files[0];
      if (!file) return;
      const reader = new FileReader();
      reader.onload = () => {{ cookiesText.value = String(reader.result || ""); }};
      reader.readAsText(file);
    }});

    submitBtn.addEventListener("click", async () => {{
      const token = tokenInput.value.trim();
      const text = cookiesText.value.trim();
      statusMsg.className = "msg";
      if (!token) {{
        statusMsg.className = "msg err";
        statusMsg.textContent = "Ingresa el ADMIN_TOKEN.";
        return;
      }}
      if (!text) {{
        statusMsg.className = "msg err";
        statusMsg.textContent = "Pega o carga el contenido de cookies.txt.";
        return;
      }}
      submitBtn.disabled = true;
      submitBtn.textContent = "Enviando...";
      try {{
        const resp = await fetch("/admin/update-cookies", {{
          method: "POST",
          headers: {{
            "Content-Type": "application/json",
            "X-Admin-Token": token
          }},
          body: JSON.stringify({{ cookies_txt: text }})
        }});
        const data = await resp.json().catch(() => ({{}}));
        if (!resp.ok) {{
          throw new Error(data.detail || ("HTTP " + resp.status));
        }}
        statusMsg.className = "msg ok";
        statusMsg.textContent = "✅ Pool actualizado con éxito. Bloques de cookies cargados: " + data.cookies_cargadas;
      }} catch (err) {{
        statusMsg.className = "msg err";
        statusMsg.textContent = "❌ Error: " + (err.message || err);
      }} finally {{
        submitBtn.disabled = false;
        submitBtn.textContent = "Actualizar Cookies en Caliente";
      }}
    }});
  </script>
</body>
</html>"""
    )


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
