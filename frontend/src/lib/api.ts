/**
 * vVideosdownloaderPro v4.0.0 API Client
 * Connects directly to FastAPI backend (bypassing Next.js proxy rewrite issues like ECONNRESET)
 * with automatic fallback and bulletproof error parsing.
 */

function normalizeBaseUrl(raw: string): string {
  let clean = (raw || "").trim();
  if (!clean) return "";
  if (!clean.startsWith("http://") && !clean.startsWith("https://")) {
    clean = `https://${clean}`;
  }
  // Strip trailing slashes and accidental "/api" suffix to prevent "/api/api/analyze" 404s
  clean = clean.replace(/\/+$/, "").replace(/\/api$/i, "");
  return clean;
}

export function getApiBaseUrl(): string {
  // 1. Client-side manual override (saved via Settings modal)
  if (typeof window !== "undefined") {
    const custom = localStorage.getItem("vvideo_custom_api_url");
    if (custom && custom.trim()) {
      return normalizeBaseUrl(custom);
    }
  }

  // 2. Next.js public environment variable
  if (process.env.NEXT_PUBLIC_API_URL) {
    return normalizeBaseUrl(process.env.NEXT_PUBLIC_API_URL);
  }

  // 3. Fallback based on current browser URL
  if (typeof window !== "undefined") {
    const hostname = window.location.hostname || "127.0.0.1";
    // If running on Render, automatically point to standard backend naming
    if (hostname.endsWith(".onrender.com")) {
      if (hostname.includes("vvideosdownloaderpro")) {
        return "https://vvideosdownloaderpro-1.onrender.com";
      }
      const prefix = hostname.replace(".onrender.com", "").replace(/-web$/, "");
      return `https://${prefix}-1.onrender.com`;
    }
    return `http://${hostname}:8000`;
  }
  return "http://127.0.0.1:8000";
}

export function setCustomApiUrl(url: string | null) {
  if (typeof window !== "undefined") {
    if (url && url.trim()) {
      localStorage.setItem("vvideo_custom_api_url", normalizeBaseUrl(url));
    } else {
      localStorage.removeItem("vvideo_custom_api_url");
    }
  }
}

export function getCustomApiUrl(): string {
  if (typeof window !== "undefined") {
    return localStorage.getItem("vvideo_custom_api_url") || "";
  }
  return "";
}

export const LOCAL_ENGINE_URL = "http://127.0.0.1:8000";
export const CLOUD_ENGINE_URL = "https://vvideosdownloaderpro-1.onrender.com";

export function isUsingLocalEngine(): boolean {
  const base = getApiBaseUrl();
  return base.includes("127.0.0.1") || base.includes("localhost");
}

export async function probeLocalEngine(timeoutMs = 1500): Promise<boolean> {
  if (typeof window === "undefined") return false;
  try {
    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), timeoutMs);
    const res = await fetch(`${LOCAL_ENGINE_URL}/api/health`, {
      signal: controller.signal,
    });
    clearTimeout(timer);
    return res.ok;
  } catch {
    return false;
  }
}

export function getApiUrl(endpoint: string): string {
  const base = getApiBaseUrl();
  const cleanEndpoint = endpoint.startsWith("/") ? endpoint : `/${endpoint}`;
  return `${base}${cleanEndpoint}`;
}

export interface ApiFetchOptions extends RequestInit {
  timeoutMs?: number;
}

export async function apiFetch<T = unknown>(
  endpoint: string,
  options?: ApiFetchOptions
): Promise<T> {
  const cleanEndpoint = endpoint.startsWith("/") ? endpoint : `/${endpoint}`;
  const usingLocal = isUsingLocalEngine();
  const directUrl = getApiUrl(cleanEndpoint);

  let res: Response;

  // 1. Direct backend connection (prioritizes Motor Local PC when selected or running locally)
  try {
    const controller = new AbortController();
    const timeout = setTimeout(() => controller.abort(), options?.timeoutMs || 120000);

    res = await fetch(directUrl, {
      ...options,
      signal: options?.signal || controller.signal,
    });
    clearTimeout(timeout);
  } catch (directErr) {
    if (directErr instanceof DOMException && directErr.name === "AbortError") {
      throw new Error(
        "El análisis tardó demasiado. Prueba con el enlace directo del video (no de búsqueda o lista)."
      );
    }

    // Never silently fall back to Next.js /api proxy when Motor Local PC is selected:
    // that masks an offline local server as a confusing "404 Not Found".
    if (usingLocal) {
      throw new Error(
        `El Motor Local PC (${LOCAL_ENGINE_URL}) está apagado o no responde. Ejecuta Iniciar_Motor_Local.bat en tu PC o cambia a "Nube Render" en Anti-Bloqueos.`
      );
    }

    // Only attempt Next.js relative proxy when running on localhost dev server
    const isBrowserLocalhost =
      typeof window !== "undefined" &&
      (window.location.hostname === "localhost" || window.location.hostname === "127.0.0.1");
    if (isBrowserLocalhost) {
      try {
        res = await fetch(cleanEndpoint, options);
      } catch {
        throw new Error(
          `No se pudo conectar con el servidor backend (${directUrl}). Verifica que el servicio esté encendido.`
        );
      }
    } else {
      throw new Error(
        `No se pudo conectar con el backend (${directUrl}). El servidor de Render puede estar iniciando (espera 30s) o la URL en Anti-Bloqueos es incorrecta.`
      );
    }
  }

  // 3. Bulletproof response parsing (never throws "Unexpected token in JSON")
  const rawText = await res.text();
  let data: unknown = null;

  if (rawText) {
    try {
      data = JSON.parse(rawText);
    } catch {
      data = rawText;
    }
  }

  // 4. Handle HTTP errors gracefully (clear 404 diagnostics instead of raw "Not Found")
  if (!res.ok) {
    let errorMessage = "Error en el servidor.";
    if (data && typeof data === "object" && "detail" in data) {
      const detail = (data as { detail: unknown }).detail;
      if (typeof detail === "string") {
        errorMessage = detail;
      } else if (Array.isArray(detail)) {
        errorMessage = detail
          .map((d: unknown) => {
            if (d && typeof d === "object" && "msg" in d) {
              return String((d as { msg: unknown }).msg);
            }
            return JSON.stringify(d);
          })
          .join(", ");
      } else {
        errorMessage = JSON.stringify(detail);
      }
    } else if (typeof data === "string" && data.trim()) {
      errorMessage = data.replace(/^<[^>]+>/g, "").slice(0, 300);
    } else {
      errorMessage = `Error del servidor (${res.status} ${res.statusText})`;
    }

    if (res.status === 404) {
      if (usingLocal) {
        errorMessage = `Ruta no encontrada (404) en Motor Local (${directUrl}). Verifica que sea el backend de vVideosdownloaderPro v4.0.0 en el puerto 8000.`;
      } else {
        errorMessage = `Ruta no encontrada (404) en ${directUrl}. Revisa la URL del backend en "Anti-Bloqueos" (no agregues /api al final).`;
      }
    } else if (errorMessage.toLowerCase().includes("internal server error")) {
      errorMessage = "El motor Backend (API de Python) no está respondiendo o aún no fue creado en Render. Ve al menú Anti-Bloqueos en la barra superior para verificar o configurar la URL de tu API.";
    }

    throw new Error(errorMessage);
  }

  return data as T;
}
