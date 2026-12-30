/**
 * vVideosdownloaderPro MV3 Service Worker (background.js)
 * Captura y formatea cookies en formato Netscape HTTP Cookie File y las envía
 * al backend únicamente cuando el usuario lo solicita explícitamente desde el popup.
 */

const DEFAULT_API_URL = "https://vvideosdownloaderpro-1.onrender.com";

const SUPPORTED_DOMAINS = [
  ".youtube.com",
  "music.youtube.com",
  ".google.com",
  ".facebook.com",
  ".instagram.com",
  ".tiktok.com",
  ".x.com",
  ".twitter.com",
];

function formatCookieLine(cookie) {
  const domain = cookie.domain || "";
  const includeSubdomains = domain.startsWith(".") ? "TRUE" : "FALSE";
  const path = cookie.path || "/";
  const secure = cookie.secure ? "TRUE" : "FALSE";
  const expiry =
    typeof cookie.expirationDate === "number" && Number.isFinite(cookie.expirationDate)
      ? Math.max(0, Math.floor(cookie.expirationDate))
      : 0;
  return [domain, includeSubdomains, path, secure, expiry, cookie.name, cookie.value].join("\t");
}

/**
 * Lee cookies para uno o varios dominios y genera un archivo Netscape válido.
 * @param {string | string[]} domainsInput
 * @returns {Promise<{ netscape: string, count: number, countsByDomain: Record<string, number> }>}
 */
async function exportCookiesAsNetscape(domainsInput = SUPPORTED_DOMAINS) {
  const domains = Array.isArray(domainsInput) ? domainsInput : [domainsInput];
  const seen = new Set();
  const collected = [];
  const countsByDomain = {};

  for (const domain of domains) {
    const cleanDomain = String(domain || "").trim();
    if (!cleanDomain) continue;
    const list = await chrome.cookies.getAll({ domain: cleanDomain });
    countsByDomain[cleanDomain] = list.length;

    for (const c of list) {
      const key = `${c.domain}|${c.path}|${c.name}`;
      if (!seen.has(key)) {
        seen.add(key);
        collected.push(c);
      }
    }
  }

  console.log("[vVideoPlugin] Cookies capturadas por dominio:", countsByDomain);
  console.log(`[vVideoPlugin] Total cookies únicas exportadas: ${collected.length}`);

  const lines = ["# Netscape HTTP Cookie File"];
  for (const cookie of collected) {
    lines.push(formatCookieLine(cookie));
  }

  return {
    netscape: lines.join("\n") + "\n",
    count: collected.length,
    countsByDomain,
  };
}

/**
 * Envía cookies formateadas en Netscape al endpoint POST /api/cookies/sync del backend.
 * Seguridad v4.0.0: solo permite transporte HTTPS o localhost/127.0.0.1.
 */
async function syncCookiesToBackend(apiUrl, domains = SUPPORTED_DOMAINS, userAgent = "") {
  const cleanApi = (apiUrl || DEFAULT_API_URL).trim().replace(/\/+$/, "").replace(/\/api$/i, "");
  let parsedApi;
  try {
    parsedApi = new URL(cleanApi);
  } catch {
    throw new Error("URL de backend inválida.");
  }
  const isLocalHost = parsedApi.hostname === "127.0.0.1" || parsedApi.hostname === "localhost";
  if (parsedApi.protocol !== "https:" && !(parsedApi.protocol === "http:" && isLocalHost)) {
    throw new Error("Por seguridad, solo se permite enviar cookies por HTTPS o a localhost/127.0.0.1.");
  }

  const exported = await exportCookiesAsNetscape(domains);
  if (exported.count === 0) {
    throw new Error("No se encontraron cookies en los dominios soportados.");
  }

  const endpoint = `${cleanApi}/api/cookies/sync`;
  console.log(`[vVideoPlugin] Enviando ${exported.count} cookies a ${endpoint}...`);

  const resp = await fetch(endpoint, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      netscape_cookies: exported.netscape,
      domains: Array.isArray(domains) ? domains : [domains],
      user_agent: userAgent || navigator.userAgent || "",
    }),
  });

  const data = await resp.json().catch(() => ({}));
  if (!resp.ok) {
    console.error("[vVideoPlugin] Error al sincronizar cookies:", resp.status, data);
    throw new Error(data.detail || `Error HTTP ${resp.status}`);
  }

  console.log("[vVideoPlugin] Sincronización OK:", data);
  return {
    ...data,
    count: exported.count,
    countsByDomain: exported.countsByDomain,
  };
}

chrome.runtime.onMessage.addListener((message, _sender, sendResponse) => {
  if (!message || !message.type) return false;

  if (message.type === "EXPORT_COOKIES") {
    exportCookiesAsNetscape(message.domains || SUPPORTED_DOMAINS)
      .then((result) => sendResponse({ ok: true, result }))
      .catch((err) => sendResponse({ ok: false, error: err.message || String(err) }));
    return true;
  }

  if (message.type === "SYNC_COOKIES") {
    syncCookiesToBackend(message.apiUrl, message.domains || SUPPORTED_DOMAINS, message.userAgent)
      .then((result) => sendResponse({ ok: true, result }))
      .catch((err) => sendResponse({ ok: false, error: err.message || String(err) }));
    return true;
  }

  return false;
});
