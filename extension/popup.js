const DEFAULT_API_URL = "https://vvideosdownloaderpro-1.onrender.com";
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

async function renderSessionStatuses() {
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

    const row = document.createElement("div");
    row.className = "session-row";
    row.innerHTML = `
      <span>${p.label}</span>
      <span class="${isAuthed ? "session-ok" : "session-off"}">
        ${isAuthed ? "● Sesión activa" : "○ Sin sesión"}
      </span>
    `;
    container.appendChild(row);
  }
}

async function init() {
  const stored = await chrome.storage.sync.get(["apiUrl"]);
  document.getElementById("api-url").value = stored.apiUrl || DEFAULT_API_URL;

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

  await renderSessionStatuses();

  openBtn.addEventListener("click", () => {
    const target = `${DEFAULT_WEB_URL}/?url=${encodeURIComponent(activeTabUrl)}`;
    chrome.tabs.create({ url: target });
  });

  document.getElementById("btn-save-api").addEventListener("click", async () => {
    const apiUrl = getApiUrl();
    await chrome.storage.sync.set({ apiUrl });
    setStatus(`API guardada: ${apiUrl}`);
  });

  document.getElementById("btn-sync-cookies").addEventListener("click", async () => {
    const btn = document.getElementById("btn-sync-cookies");
    const apiUrl = getApiUrl();
    btn.disabled = true;
    btn.textContent = "Sincronizando...";

    try {
      const allDomains = [...new Set(PLATFORMS.flatMap((p) => p.domains))];
      const cookies = await getCookiesForDomains(allDomains);
      if (cookies.length === 0) {
        setStatus("No se encontraron cookies en las plataformas soportadas.", true);
        return;
      }

      const netscapeText = toNetscapeFormat(cookies);
      const blob = new Blob([netscapeText], { type: "text/plain" });
      const formData = new FormData();
      formData.append("file", blob, "cookies.txt");

      const resp = await fetch(`${apiUrl}/api/cookies`, {
        method: "POST",
        body: formData,
      });
      const data = await resp.json().catch(() => ({}));
      if (!resp.ok) {
        throw new Error(data.detail || `Error HTTP ${resp.status}`);
      }

      const authed = data?.session?.authenticated_platforms || [];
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
}

document.addEventListener("DOMContentLoaded", () => {
  init().catch((err) => setStatus(`Error: ${err.message}`, true));
});
