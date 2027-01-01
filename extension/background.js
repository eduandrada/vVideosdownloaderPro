/**
 * vVideosdownloaderPro MV3 Service Worker (background.js)
 * - Conserva exportación/sincronización manual existente (EXPORT_COOKIES / SYNC_COOKIES)
 * - Añade sincronización automática Admin cada 6h (chrome.alarms) + acción SYNC_NOW hacia /admin/update-cookies
 */

const DEFAULT_API_URL = "https://vvideosdownloaderpro-1.onrender.com";
const API_URL = "https://vvideosdownloaderpro-1.onrender.com/admin/update-cookies";
const ADMIN_ALARM_NAME = "autoSyncCookies";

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

const ADMIN_TARGET_URLS = [
  "https://www.youtube.com",
  "https://www.instagram.com",
  "https://www.tiktok.com",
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

function toNetscapeFormat(cookies) {
  const lines = ["# Netscape HTTP Cookie File"];
  for (const cookie of cookies) {
    lines.push(formatCookieLine(cookie));
  }
  return lines.join("\n") + "\n";
}

/**
 * Lee cookies para uno o varios dominios y genera un archivo Netscape válido.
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

  return {
    netscape: toNetscapeFormat(collected),
    count: collected.length,
    countsByDomain,
  };
}

/**
 * Envía cookies formateadas en Netscape al endpoint POST /api/cookies/sync del backend.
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
    throw new Error(data.detail || `Error HTTP ${resp.status}`);
  }

  return {
    ...data,
    count: exported.count,
    countsByDomain: exported.countsByDomain,
  };
}

/**
 * Sincronización automática Admin hacia POST /admin/update-cookies usando X-Admin-Token.
 * @param {boolean} forceManual - si es true (botón "Sincronizar ahora"), ejecuta aunque autoSyncEnabled sea false.
 */
async function syncAllCookies(forceManual = false) {
  const localData = await chrome.storage.local.get(["adminToken", "autoSyncEnabled"]);
  const adminToken = (localData.adminToken || "").trim();
  const autoSyncEnabled = Boolean(localData.autoSyncEnabled);

  if (!adminToken) {
    if (forceManual) throw new Error("Configura primero el Admin Token.");
    return { skipped: true, reason: "no_token" };
  }
  if (!forceManual && !autoSyncEnabled) {
    return { skipped: true, reason: "disabled" };
  }

  // Allow syncing to custom saved backend API URL or default Render backend
  const syncStore = await chrome.storage.sync.get(["apiUrl"]).catch(() => ({}));
  const customBase = (syncStore.apiUrl || "").trim().replace(/\/+$/, "").replace(/\/api$/i, "");
  const targetEndpoint = customBase ? `${customBase}/admin/update-cookies` : API_URL;

  const seen = new Set();
  const collected = [];
  for (const url of ADMIN_TARGET_URLS) {
    const list = await chrome.cookies.getAll({ url });
    for (const c of list) {
      const key = `${c.domain}|${c.path}|${c.name}`;
      if (!seen.has(key)) {
        seen.add(key);
        collected.push(c);
      }
    }
  }
  // Include Google auth tokens needed for YouTube authenticated sessions
  const googleList = await chrome.cookies.getAll({ domain: ".google.com" });
  for (const c of googleList) {
    const key = `${c.domain}|${c.path}|${c.name}`;
    if (!seen.has(key)) {
      seen.add(key);
      collected.push(c);
    }
  }

  if (collected.length === 0) {
    throw new Error("No se encontraron cookies activas en YouTube, Instagram o TikTok.");
  }

  const netscapeText = toNetscapeFormat(collected);
  const resp = await fetch(targetEndpoint, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      "X-Admin-Token": adminToken,
    },
    body: JSON.stringify({ cookies_txt: netscapeText }),
  });

  const data = await resp.json().catch(() => ({}));
  if (!resp.ok) {
    throw new Error(data.detail || `Error HTTP ${resp.status}`);
  }

  const nowStr = new Date().toLocaleString();
  await chrome.storage.local.set({ lastSync: nowStr });
  return { ok: true, lastSync: nowStr, cookies_cargadas: data.cookies_cargadas ?? 1, count: collected.length };
}

chrome.runtime.onInstalled.addListener(() => {
  chrome.alarms.create(ADMIN_ALARM_NAME, { periodInMinutes: 360 });
});

chrome.alarms.onAlarm.addListener((alarm) => {
  if (alarm && alarm.name === ADMIN_ALARM_NAME) {
    syncAllCookies(false).catch((err) => {
      console.warn("[vVideoPlugin] autoSyncCookies omitido/error:", err?.message || err);
    });
  }
});

chrome.runtime.onMessage.addListener((message, _sender, sendResponse) => {
  if (!message) return false;

  if (message.action === "SYNC_NOW") {
    syncAllCookies(true)
      .then((res) => sendResponse({ ok: true, ...res }))
      .catch((err) => sendResponse({ ok: false, error: err.message || String(err) }));
    return true;
  }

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
