/**
 * vVideosdownloaderPro v2.0.0 Beta Edition — In-Page Smart Media Detector (SaveFrom-style)
 * Detects watchable video/reel/short pages on YouTube, Instagram, Facebook, TikTok & X
 * and injects an isolated Shadow DOM quick-download widget (zero CSS conflicts).
 */
(() => {
  const APP_BASE = "https://vvideosdownloaderpro.onrender.com";
  const HOST_ID = "vvideopro-floating-widget-host";

  let lastUrl = "";
  let dismissedForUrl = "";

  function isDownloadableMediaUrl(rawUrl) {
    try {
      const u = new URL(rawUrl);
      const host = u.hostname.toLowerCase().replace(/^www\./, "").replace(/^m\./, "");
      const path = u.pathname.toLowerCase();

      if (host === "youtube.com" || host === "music.youtube.com") {
        return (
          (path === "/watch" && Boolean(u.searchParams.get("v"))) ||
          path.startsWith("/shorts/") ||
          path.startsWith("/live/")
        );
      }
      if (host === "youtu.be") return path.length > 2;
      if (host === "instagram.com") {
        return path.startsWith("/reel/") || path.startsWith("/reels/") || path.startsWith("/p/") || path.startsWith("/stories/");
      }
      if (host === "facebook.com" || host === "fb.watch") {
        return path.includes("/watch") || path.includes("/reel/") || path.includes("/videos/") || path.includes("/share/");
      }
      if (host === "tiktok.com") {
        return path.includes("/video/") || path.includes("/photo/");
      }
      if (host === "x.com" || host === "twitter.com") {
        return path.includes("/status/");
      }
    } catch {
      return false;
    }
    return false;
  }

  function removeWidget() {
    const existing = document.getElementById(HOST_ID);
    if (existing) existing.remove();
  }

  function openInApp(preset) {
    const currentUrl = window.location.href;
    const params = new URLSearchParams({ url: currentUrl });
    if (preset) params.set("autodl", preset);
    window.open(`${APP_BASE}/?${params.toString()}`, "_blank", "noopener");
  }

  function mountWidget() {
    if (document.getElementById(HOST_ID)) return;

    const host = document.createElement("div");
    host.id = HOST_ID;
    host.style.cssText = "position:fixed;bottom:20px;right:20px;z-index:2147483646;font-family:system-ui,-apple-system,Segoe UI,Roboto,sans-serif;";
    const shadow = host.attachShadow({ mode: "open" });

    shadow.innerHTML = `
      <style>
        .wrap { position: relative; display: flex; flex-direction: column; align-items: flex-end; gap: 8px; }
        .menu {
          display: none;
          flex-direction: column;
          gap: 6px;
          padding: 10px;
          border-radius: 16px;
          background: rgba(11, 13, 22, 0.96);
          border: 1px solid rgba(56, 189, 248, 0.35);
          box-shadow: 0 16px 40px rgba(0, 0, 0, 0.55);
          backdrop-filter: blur(12px);
          min-width: 210px;
        }
        .menu.open { display: flex; }
        .menu-title {
          font-size: 11px;
          font-weight: 700;
          color: #94a3b8;
          text-transform: uppercase;
          letter-spacing: 0.06em;
          padding: 0 4px 4px;
          border-bottom: 1px solid rgba(255,255,255,0.08);
        }
        .opt {
          display: flex;
          align-items: center;
          justify-content: space-between;
          width: 100%;
          border: 1px solid rgba(255,255,255,0.08);
          background: rgba(255,255,255,0.04);
          color: #f8fafc;
          font-size: 12px;
          font-weight: 600;
          padding: 8px 10px;
          border-radius: 10px;
          cursor: pointer;
          transition: background 0.15s, border-color 0.15s;
        }
        .opt:hover { background: rgba(34, 211, 238, 0.16); border-color: rgba(34, 211, 238, 0.5); }
        .tag { font-size: 10px; color: #38bdf8; font-weight: 700; }
        .pill {
          display: flex;
          align-items: center;
          gap: 6px;
          padding: 6px;
          border-radius: 999px;
          background: rgba(11, 13, 22, 0.92);
          border: 1px solid rgba(16, 185, 129, 0.45);
          box-shadow: 0 10px 28px rgba(0, 0, 0, 0.45);
          backdrop-filter: blur(10px);
        }
        .main-btn {
          border: none;
          border-radius: 999px;
          padding: 8px 14px;
          background: linear-gradient(135deg, #10b981, #06b6d4);
          color: #031510;
          font-size: 12px;
          font-weight: 800;
          cursor: pointer;
          display: flex;
          align-items: center;
          gap: 6px;
          letter-spacing: 0.01em;
        }
        .main-btn:hover { filter: brightness(1.08); }
        .drop-btn, .close-btn {
          border: 1px solid rgba(255,255,255,0.12);
          background: rgba(255,255,255,0.06);
          color: #e2e8f0;
          width: 28px;
          height: 28px;
          border-radius: 999px;
          cursor: pointer;
          font-size: 12px;
          font-weight: 700;
          display: flex;
          align-items: center;
          justify-content: center;
        }
        .drop-btn:hover, .close-btn:hover { background: rgba(255,255,255,0.15); }
      </style>
      <div class="wrap">
        <div class="menu" id="vv-menu">
          <div class="menu-title">vVideosdownloaderPro v2.0.0 Beta</div>
          <button class="opt" data-preset="fast720"><span>⚡ MP4 720p Rápido</span><span class="tag">1-Clic</span></button>
          <button class="opt" data-preset="best"><span>🎬 Máxima Calidad (HD/4K)</span><span class="tag">MP4</span></button>
          <button class="opt" data-preset="mp3"><span>🎵 Solo Audio Studio</span><span class="tag">MP3 320k</span></button>
          <button class="opt" data-preset=""><span>🎛️ Elegir formato en la App</span><span class="tag">Abrir</span></button>
        </div>
        <div class="pill">
          <button class="main-btn" id="vv-quick" title="Descarga rápida MP4 con vVideosdownloaderPro">
            <span>⬇</span><span>Descargar</span>
          </button>
          <button class="drop-btn" id="vv-toggle" title="Elegir calidad o MP3">▾</button>
          <button class="close-btn" id="vv-close" title="Ocultar en este video">×</button>
        </div>
      </div>
    `;

    const menu = shadow.getElementById("vv-menu");
    shadow.getElementById("vv-quick").addEventListener("click", () => openInApp("fast720"));
    shadow.getElementById("vv-toggle").addEventListener("click", () => menu.classList.toggle("open"));
    shadow.getElementById("vv-close").addEventListener("click", () => {
      dismissedForUrl = window.location.href;
      removeWidget();
    });
    shadow.querySelectorAll(".opt").forEach((btn) => {
      btn.addEventListener("click", () => {
        menu.classList.remove("open");
        openInApp(btn.getAttribute("data-preset") || "");
      });
    });

    document.documentElement.appendChild(host);
  }

  function syncWidget() {
    const currentUrl = window.location.href;
    if (currentUrl !== lastUrl) {
      lastUrl = currentUrl;
      if (dismissedForUrl && dismissedForUrl !== currentUrl) {
        dismissedForUrl = "";
      }
    }

    if (dismissedForUrl === currentUrl || !isDownloadableMediaUrl(currentUrl)) {
      removeWidget();
      return;
    }
    mountWidget();
  }

  window.addEventListener("yt-navigate-finish", syncWidget);
  window.addEventListener("popstate", syncWidget);
  setInterval(syncWidget, 1500);
  syncWidget();
})();
