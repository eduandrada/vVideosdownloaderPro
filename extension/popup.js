const DEFAULT_API_URL = "https://vvideosdownloaderpro-1.onrender.com";
const LOCAL_API_URL = "http://127.0.0.1:8000";
const DEFAULT_WEB_URL = "https://vvideosdownloaderpro.onrender.com";

const PLATFORMS = [
  {
    id: "youtube",
    label: "YouTube",
    domains: ["youtube.com", "google.com"],
    authCookies: ["LOGIN_INFO", "SAPISID", "__Secure-1PSID", "__Secure-3PSID", "SID"],
    urlMatch: /(youtube\.com|youtu\.be)/i,
  },
  {
    id: "instagram",
    label: "Instagram",
    domains: ["instagram.com"],
    authCookies: ["sessionid", "ds_user_id"],
    urlMatch: /instagram\.com/i,
  },
  {
    id: "facebook",
    label: "Facebook",
    domains: ["facebook.com"],
    authCookies: ["c_user", "xs"],
    requireAll: true,
    urlMatch: /(facebook\.com|fb\.watch)/i,
  },
  {
    id: "tiktok",
    label: "TikTok",
    domains: ["tiktok.com"],
    authCookies: ["sessionid", "sid_tt", "uid_tt"],
    urlMatch: /tiktok\.com/i,
  },
  {
    id: "twitter",
    label: "X (Twitter)",
    domains: ["x.com", "twitter.com"],
    authCookies: ["auth_token", "ct0"],
    urlMatch: /(x\.com|twitter\.com)/i,
  },
];

let activeTabUrl = "";

function setStatus(message, isError = false) {
  const el = document.getElementById("status-msg");
  el.textContent = message;
  el.classList.toggle("error", isError);
  el.hidden = false;
}

function getApiUrl() {
  const input = document.getElementById("api-url").value.trim() || DEFAULT_API_URL;
  return input.replace(/\/+$/, "");
}

function detectPlatformFromUrl(url) {
  for (const p of PLATFORMS) {
    if (p.urlMatch.test(url)) return p;
  }
  return null;
}

async function getCookiesForDomains(domains) {
  const seen = new Set();
  const cookies = [];
  for (const domain of domains) {
    const list = await chrome.cookies.getAll({ domain });
    for (const c of list) {
      const key = `${c.domain}|${c.path}|${c.name}`;
      if (!seen.has(key)) {
        seen.add(key);
        cookies.push(c);
      }
    }
  }
  return cookies;
}

function toNetscapeFormat(cookies) {
  const header = [
    "# Netscape HTTP Cookie File",
    "# Exported by vVideosdownloaderPro Extension on explicit user action",
    "",
  ];
  const lines = cookies.map((c) => {
    const includeSubdomains = c.domain.startsWith(".") ? "TRUE" : "FALSE";
    const secure = c.secure ? "TRUE" : "FALSE";
    const expiry = c.expirationDate ? Math.floor(c.expirationDate) : 0;
    const path = c.path || "/";
    return [c.domain, includeSubdomains, path, secure, expiry, c.name, c.value].join("\t");
  });
  return header.concat(lines).join("\n") + "\n";
}

async function fetchBackendAuthedPlatforms(apiUrl) {
  try {
    const resp = await fetch(`${apiUrl}/api/cookies/status`, { method: "GET" });
    if (!resp.ok) return new Set();
    const data = await resp.json();
    return new Set(data?.session?.authenticated_platforms || []);
  } catch {
    return new Set();
  }
}

async function buildNetscapeCookiesBlob() {
  const allDomains = [...new Set(PLATFORMS.flatMap((p) => p.domains))];
  // Prefer background.js service worker for centralized cookie export & logging
  if (chrome?.runtime?.sendMessage) {
    const res = await chrome.runtime.sendMessage({
      type: "EXPORT_COOKIES",
      domains: allDomains,
    });
    if (res?.ok && res.result?.count > 0) {
      return {
        blob: new Blob([res.result.netscape], { type: "text/plain" }),
        count: res.result.count,
      };
    }
  }
  const cookies = await getCookiesForDomains(allDomains);
  if (cookies.length === 0) return null;
  const netscapeText = toNetscapeFormat(cookies);
  return { blob: new Blob([netscapeText], { type: "text/plain" }), count: cookies.length };
}

async function syncCookiesToApi(apiUrl) {
  const allDomains = [...new Set(PLATFORMS.flatMap((p) => p.domains))];
  if (chrome?.runtime?.sendMessage) {
    const res = await chrome.runtime.sendMessage({
      type: "SYNC_COOKIES",
      apiUrl,
      domains: allDomains,
      userAgent: navigator.userAgent,
    });
    if (!res?.ok) {
      throw new Error(res?.error || "Error al sincronizar desde background.js");
    }
    return res.result?.session?.authenticated_platforms || [];
  }

  const built = await buildNetscapeCookiesBlob();
  if (!built) {
    throw new Error("No se encontraron cookies en las plataformas soportadas.");
  }
  const formData = new FormData();
  formData.append("file", built.blob, "cookies.txt");

  const resp = await fetch(`${apiUrl}/api/cookies`, {
    method: "POST",
    body: formData,
  });
  const data = await resp.json().catch(() => ({}));
  if (!resp.ok) {
    throw new Error(data.detail || `Error HTTP ${resp.status}`);
  }
  return data?.session?.authenticated_platforms || [];
}

async function renderSessionStatuses(apiAuthedSet) {
  const container = document.getElementById("sessions-list");
  container.innerHTML = "";
  const now = Date.now() / 1000;

  for (const p of PLATFORMS) {
    const cookies = await getCookiesForDomains(p.domains);
    const activeNames = new Set(
      cookies
        .filter((c) => !c.expirationDate || c.expirationDate > now)
        .map((c) => c.name)
    );

    const isAuthed = p.requireAll
      ? p.authCookies.every((name) => activeNames.has(name))
      : p.authCookies.some((name) => activeNames.has(name));
    const isSynced = apiAuthedSet.has(p.id);

    const row = document.createElement("div");
    row.className = "session-row";
    row.innerHTML = `
      <span>${p.label}</span>
      <span class="${isAuthed ? "session-ok" : "session-off"}">
        ${isAuthed ? (isSynced ? "● OK (API lista)" : "● Activa (falta sync)") : "○ Sin sesión"}
      </span>
    `;
    container.appendChild(row);
  }
}

async function detectBestApiUrl(savedUrl) {
  // Auto-detect Local PC Engine first so extension & web app stay 100% in sync!
  try {
    const ctrl = new AbortController();
    const timer = setTimeout(() => ctrl.abort(), 900);
    const resp = await fetch(`${LOCAL_API_URL}/api/health`, { signal: ctrl.signal });
    clearTimeout(timer);
    if (resp.ok) return LOCAL_API_URL;
  } catch {
    // Local engine offline -> fall back to saved or Render cloud
  }
  return (savedUrl || DEFAULT_API_URL).trim().replace(/\/+$/, "").replace(/\/api$/i, "");
}

async function init() {
  const stored = await chrome.storage.sync.get(["apiUrl"]);
  const resolvedApi = await detectBestApiUrl(stored.apiUrl);
  document.getElementById("api-url").value = resolvedApi;
  if (resolvedApi === LOCAL_API_URL) {
    setStatus("🏠 Motor Local PC detectado automáticamente (0 bloqueos).");
  }

  const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
  activeTabUrl = tab?.url || "";
  const platformEl = document.getElementById("current-platform");
  const urlEl = document.getElementById("current-url");
  const openBtn = document.getElementById("btn-open-app");

  const isAlreadyOnApp =
    activeTabUrl.includes("vvideosdownloaderpro.onrender.com") ||
    activeTabUrl.includes("vvideosdownloaderpro-1.onrender.com");

  if (isAlreadyOnApp) {
    platformEl.textContent = "App abierta";
    urlEl.textContent = activeTabUrl;
    openBtn.textContent = "Ya estás en vVideosdownloaderPro";
    openBtn.disabled = true;
  } else if (activeTabUrl.startsWith("http://") || activeTabUrl.startsWith("https://")) {
    const platform = detectPlatformFromUrl(activeTabUrl);
    platformEl.textContent = platform
      ? `${platform.label} detectado`
      : "Enlace web genérico";
    urlEl.textContent = activeTabUrl;
    openBtn.disabled = false;
  } else {
    platformEl.textContent = "Sin enlace compatible";
    urlEl.textContent = activeTabUrl || "Abre un video o historia en una pestaña.";
    openBtn.disabled = true;
  }

  const apiAuthedSet = await fetchBackendAuthedPlatforms(getApiUrl());
  await renderSessionStatuses(apiAuthedSet);

  // Admin Auto-Sync section initialization
  const adminTokenInput = document.getElementById("admin-token");
  const autoSyncToggle = document.getElementById("auto-sync-toggle");
  const lastSyncEl = document.getElementById("last-sync-val");
  const adminStore = await chrome.storage.local.get(["adminToken", "autoSyncEnabled", "lastSync"]);
  if (adminTokenInput && adminStore.adminToken) adminTokenInput.value = adminStore.adminToken;
  if (autoSyncToggle) autoSyncToggle.checked = Boolean(adminStore.autoSyncEnabled);
  if (lastSyncEl) lastSyncEl.textContent = adminStore.lastSync || "Nunca";

  document.getElementById("btn-save-admin")?.addEventListener("click", async () => {
    const token = (adminTokenInput?.value || "").trim();
    await chrome.storage.local.set({ adminToken: token });
    setStatus(token ? "Admin Token guardado localmente." : "Admin Token eliminado.");
  });

  autoSyncToggle?.addEventListener("change", async () => {
    const enabled = Boolean(autoSyncToggle.checked);
    await chrome.storage.local.set({ autoSyncEnabled: enabled });
    setStatus(enabled ? "Auto-sync cada 6h activado." : "Auto-sync desactivado.");
  });

  document.getElementById("btn-admin-sync-now")?.addEventListener("click", async () => {
    const btn = document.getElementById("btn-admin-sync-now");
    const token = (adminTokenInput?.value || "").trim();
    if (token) {
      await chrome.storage.local.set({ adminToken: token });
    }
    btn.disabled = true;
    btn.textContent = "Sincronizando...";
    try {
      const res = await chrome.runtime.sendMessage({ action: "SYNC_NOW" });
      if (!res?.ok) {
        throw new Error(res?.error || "Error al sincronizar.");
      }
      if (lastSyncEl && res.lastSync) lastSyncEl.textContent = res.lastSync;
      setStatus(`Sync Admin OK (${res.count || 0} cookies, ${res.cookies_cargadas || 1} bloque).`);
    } catch (err) {
      setStatus(`Error Admin Sync: ${err.message}`, true);
    } finally {
      btn.disabled = false;
      btn.textContent = "Sincronizar ahora";
    }
  });

  openBtn.addEventListener("click", async () => {
    const apiUrl = getApiUrl();
    const platform = detectPlatformFromUrl(activeTabUrl);
    if (platform && !apiAuthedSet.has(platform.id)) {
      try {
        await syncCookiesToApi(apiUrl);
      } catch {
        // Still open the web app even if sync fails
      }
    }
    const target = `${DEFAULT_WEB_URL}/?url=${encodeURIComponent(activeTabUrl)}`;
    chrome.tabs.create({ url: target });
  });

  document.getElementById("btn-save-api").addEventListener("click", async () => {
    const apiUrl = getApiUrl();
    await chrome.storage.sync.set({ apiUrl });
    const updatedSet = await fetchBackendAuthedPlatforms(apiUrl);
    await renderSessionStatuses(updatedSet);
    setStatus(`API guardada: ${apiUrl}`);
  });

  document.getElementById("btn-sync-cookies").addEventListener("click", async () => {
    const btn = document.getElementById("btn-sync-cookies");
    const apiUrl = getApiUrl();
    btn.disabled = true;
    btn.textContent = "Sincronizando...";

    try {
      const authed = await syncCookiesToApi(apiUrl);
      await renderSessionStatuses(new Set(authed));
      setStatus(
        authed.length > 0
          ? `Cookies sincronizadas. Sesiones activas en API: ${authed.join(", ")}.`
          : "Cookies sincronizadas, pero no se detectaron sesiones activas."
      );
    } catch (err) {
      setStatus(`Error al sincronizar: ${err.message}`, true);
    } finally {
      btn.disabled = false;
      btn.textContent = "Sincronizar cookies de mi sesión";
    }
  });

  document.getElementById("btn-download-cookies").addEventListener("click", async () => {
    try {
      const built = await buildNetscapeCookiesBlob();
      if (!built) {
        setStatus("No se encontraron cookies en las plataformas soportadas.", true);
        return;
      }
      const objectUrl = URL.createObjectURL(built.blob);
      const a = document.createElement("a");
      a.href = objectUrl;
      a.download = "cookies.txt";
      document.body.appendChild(a);
      a.click();
      document.body.removeChild(a);
      setTimeout(() => URL.revokeObjectURL(objectUrl), 1000);
      setStatus(`Archivo cookies.txt descargado (${built.count} cookies).`);
    } catch (err) {
      setStatus(`Error al exportar cookies.txt: ${err.message}`, true);
    }
  });
}

document.addEventListener("DOMContentLoaded", () => {
  init().catch((err) => setStatus(`Error: ${err.message}`, true));
});
