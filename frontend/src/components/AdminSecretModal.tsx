"use client";

import React, { useEffect, useState, useCallback } from "react";
import { Lock, Shield, Sliders, UploadCloud, Trash2, LogOut, X, CheckCircle2, AlertTriangle } from "lucide-react";
import { apiFetch } from "@/lib/api";

interface AntiBlockSettings {
  impersonate_browser: string;
  use_impersonate: boolean;
  youtube_player_clients: string[];
  youtube_fallback_clients: string[];
  max_retries: number;
  socket_timeout: number;
  prefer_no_cookies_first: boolean;
}

interface AdminStatusResponse {
  has_cookies: boolean;
  pool_blocks: number;
  updated_at: string | null;
  master_key_ready: boolean;
  master_key_warning: string | null;
  anti_block_settings: AntiBlockSettings;
  runtime_info: {
    version: string;
    environment: string;
    yt_dlp_version: string;
    curl_cffi_available: boolean;
    js_runtimes: string[];
    ffmpeg_ready: boolean;
  };
}

const SESSION_TOKEN_KEY = "vvideo_admin_jwt_ephemeral";

function isStrictDesktopPC(): boolean {
  if (typeof window === "undefined" || typeof navigator === "undefined") return false;
  const finePointer = window.matchMedia && window.matchMedia("(pointer: fine)").matches;
  const wideEnough = window.innerWidth >= 768;
  const mobileUA = /iPhone|iPad|iPod|Android|Mobile|BlackBerry|IEMobile|Opera Mini/i.test(navigator.userAgent);
  return Boolean(finePointer && wideEnough && !mobileUA);
}

/**
 * Hidden PC-only administration console triggered strictly via Ctrl + Q.
 * Zero visible triggers, links, or hints in the public UI; disabled completely on mobile/touch devices.
 */
export function AdminSecretModal() {
  const [isOpen, setIsOpen] = useState(false);
  const [token, setToken] = useState<string>("");
  const [pinInput, setPinInput] = useState("");
  const [authLoading, setAuthLoading] = useState(false);
  const [authError, setAuthError] = useState<string | null>(null);

  const [activeTab, setActiveTab] = useState<"cookies" | "settings">("cookies");
  const [statusData, setStatusData] = useState<AdminStatusResponse | null>(null);
  const [cookiesText, setCookiesText] = useState("");
  const [busy, setBusy] = useState(false);
  const [feedback, setFeedback] = useState<{ ok: boolean; text: string } | null>(null);

  // Editable anti-block settings form state
  const [useImpersonate, setUseImpersonate] = useState(true);
  const [impersonateBrowser, setImpersonateBrowser] = useState("chrome");
  const [preferNoCookies, setPreferNoCookies] = useState(true);
  const [primaryClientsStr, setPrimaryClientsStr] = useState("android_vr, ios, web");
  const [fallbackClientsStr, setFallbackClientsStr] = useState("tv, web_safari, mweb");
  const [maxRetries, setMaxRetries] = useState(2);
  const [socketTimeout, setSocketTimeout] = useState(15);

  const loadStatus = useCallback(async (authToken: string) => {
    try {
      const data = await apiFetch<AdminStatusResponse>("/api/admin/status", {
        method: "GET",
        headers: { Authorization: `Bearer ${authToken}` },
        timeoutMs: 10000,
      });
      setStatusData(data);
      const s = data.anti_block_settings;
      if (s) {
        setUseImpersonate(Boolean(s.use_impersonate));
        setImpersonateBrowser(s.impersonate_browser || "chrome");
        setPreferNoCookies(Boolean(s.prefer_no_cookies_first));
        setPrimaryClientsStr((s.youtube_player_clients || []).join(", "));
        setFallbackClientsStr((s.youtube_fallback_clients || []).join(", "));
        setMaxRetries(Number(s.max_retries ?? 2));
        setSocketTimeout(Number(s.socket_timeout ?? 15));
      }
    } catch {
      // Session expired -> return to PIN screen
      setToken("");
      try {
        sessionStorage.removeItem(SESSION_TOKEN_KEY);
      } catch {}
    }
  }, []);

  // Global Ctrl + Q interceptor (strictly PC only)
  useEffect(() => {
    if (!isStrictDesktopPC()) return;

    const handleKeyDown = (e: KeyboardEvent) => {
      if (e.ctrlKey && !e.altKey && e.key.toLowerCase() === "q") {
        e.preventDefault();
        e.stopPropagation();
        if (!isStrictDesktopPC()) return;
        setIsOpen((prev) => {
          const next = !prev;
          if (next) {
            setAuthError(null);
            setFeedback(null);
            try {
              const saved = sessionStorage.getItem(SESSION_TOKEN_KEY) || "";
              if (saved) {
                setToken(saved);
                void loadStatus(saved);
              }
            } catch {}
          }
          return next;
        });
      } else if (e.key === "Escape") {
        setIsOpen(false);
      }
    };

    window.addEventListener("keydown", handleKeyDown, { capture: true });
    return () => window.removeEventListener("keydown", handleKeyDown, { capture: true });
  }, [loadStatus]);

  if (!isOpen || !isStrictDesktopPC()) return null;

  const handlePinSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!pinInput.trim()) return;
    setAuthLoading(true);
    setAuthError(null);
    try {
      const resp = await apiFetch<{ ok: boolean; token: string }>("/api/admin/auth", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ pin: pinInput.trim() }),
        timeoutMs: 10000,
      });
      setToken(resp.token);
      setPinInput("");
      try {
        sessionStorage.setItem(SESSION_TOKEN_KEY, resp.token);
      } catch {}
      await loadStatus(resp.token);
    } catch (err: unknown) {
      setAuthError(err instanceof Error ? err.message : "PIN inválido.");
    } finally {
      setAuthLoading(false);
    }
  };

  const handleFileLoad = (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;
    const reader = new FileReader();
    reader.onload = () => setCookiesText(String(reader.result || ""));
    reader.readAsText(file);
  };

  const handleSaveCookies = async () => {
    if (!cookiesText.trim()) {
      setFeedback({ ok: false, text: "Pega o carga un archivo cookies.txt primero." });
      return;
    }
    setBusy(true);
    setFeedback(null);
    try {
      const resp = await apiFetch<{
        ok: boolean;
        cookie_lines: number;
        discarded_non_media_lines?: number;
        pool_blocks: number;
      }>("/api/admin/cookies", {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          Authorization: `Bearer ${token}`,
        },
        body: JSON.stringify({ cookies_txt: cookiesText }),
        timeoutMs: 15000,
      });
      setCookiesText("");
      const discarded = resp.discarded_non_media_lines ?? 0;
      const discardedNote = discarded > 0 ? `, ${discarded} ajenas descartadas por privacidad` : "";
      setFeedback({
        ok: true,
        text: `Cookies cifradas con MASTER_KEY y aplicadas en caliente (${resp.cookie_lines} multimedia${discardedNote}, ${resp.pool_blocks} bloque/s).`,
      });
      await loadStatus(token);
    } catch (err: unknown) {
      setFeedback({ ok: false, text: err instanceof Error ? err.message : "Error al cifrar cookies." });
    } finally {
      setBusy(false);
    }
  };

  const handleClearCookies = async () => {
    setBusy(true);
    setFeedback(null);
    try {
      await apiFetch("/api/admin/cookies", {
        method: "DELETE",
        headers: { Authorization: `Bearer ${token}` },
        timeoutMs: 10000,
      });
      setFeedback({ ok: true, text: "cookies.enc y pool en memoria eliminados." });
      await loadStatus(token);
    } catch (err: unknown) {
      setFeedback({ ok: false, text: err instanceof Error ? err.message : "No se pudo limpiar." });
    } finally {
      setBusy(false);
    }
  };

  const handleSaveSettings = async () => {
    setBusy(true);
    setFeedback(null);
    try {
      const parseList = (s: string) =>
        s.split(",").map((v) => v.trim().toLowerCase()).filter(Boolean);
      await apiFetch("/api/admin/settings", {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          Authorization: `Bearer ${token}`,
        },
        body: JSON.stringify({
          use_impersonate: useImpersonate,
          impersonate_browser: impersonateBrowser,
          prefer_no_cookies_first: preferNoCookies,
          youtube_player_clients: parseList(primaryClientsStr),
          youtube_fallback_clients: parseList(fallbackClientsStr),
          max_retries: maxRetries,
          socket_timeout: socketTimeout,
        }),
        timeoutMs: 10000,
      });
      setFeedback({ ok: true, text: "Ajustes anti-bloqueo aplicados en caliente." });
      await loadStatus(token);
    } catch (err: unknown) {
      setFeedback({ ok: false, text: err instanceof Error ? err.message : "Error al guardar ajustes." });
    } finally {
      setBusy(false);
    }
  };

  const handleLogout = async () => {
    try {
      if (token) {
        await apiFetch("/api/admin/logout", {
          method: "POST",
          headers: { Authorization: `Bearer ${token}` },
          timeoutMs: 5000,
        });
      }
    } catch {}
    setToken("");
    setStatusData(null);
    setFeedback(null);
    try {
      sessionStorage.removeItem(SESSION_TOKEN_KEY);
    } catch {}
    setIsOpen(false);
  };

  return (
    <div
      onClick={() => setIsOpen(false)}
      className="fixed inset-0 z-[120] flex items-center justify-center p-4 bg-black/85 backdrop-blur-md"
    >
      <div
        onClick={(e) => e.stopPropagation()}
        className="w-full max-w-2xl bg-[#0B0E18] border border-cyan-500/25 rounded-3xl shadow-2xl overflow-hidden text-gray-100"
      >
        {/* Header */}
        <div className="flex items-center justify-between px-6 py-4 border-b border-white/10 bg-white/[0.02]">
          <div className="flex items-center gap-3">
            <div className="p-2 rounded-xl bg-violet-500/15 border border-violet-400/30 text-violet-300">
              <Lock className="w-4 h-4" />
            </div>
            <div>
              <h3 className="text-sm font-black tracking-wide text-white">
                Consola Centralizada Admin (Fernet AES)
              </h3>
              <p className="text-[11px] text-gray-400">
                Acceso oculto PC • Cifrado en caliente sin reinicio
              </p>
            </div>
          </div>
          <div className="flex items-center gap-2">
            {token && (
              <button
                type="button"
                onClick={handleLogout}
                className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-xl bg-red-500/10 hover:bg-red-500/20 border border-red-500/30 text-red-300 text-xs font-semibold transition"
              >
                <LogOut className="w-3.5 h-3.5" />
                <span>Cerrar sesión</span>
              </button>
            )}
            <button
              type="button"
              onClick={() => setIsOpen(false)}
              className="p-2 rounded-xl bg-white/5 hover:bg-white/15 text-gray-300 hover:text-white transition"
              aria-label="Cerrar consola"
            >
              <X className="w-4 h-4" />
            </button>
          </div>
        </div>

        {/* Body */}
        <div className="p-6 max-h-[80vh] overflow-y-auto space-y-5">
          {!token ? (
            <form onSubmit={handlePinSubmit} className="space-y-4 max-w-sm mx-auto py-4">
              <div className="text-center space-y-1">
                <p className="text-sm font-bold text-white">Autenticación de Administrador</p>
                <p className="text-xs text-gray-400">Ingresa tu ADMIN_PIN para desbloquear la bóveda.</p>
              </div>
              <input
                type="password"
                autoFocus
                value={pinInput}
                onChange={(e) => setPinInput(e.target.value)}
                placeholder="PIN de acceso..."
                className="w-full px-4 py-3 rounded-xl bg-black/60 border border-white/15 text-center text-white tracking-[0.25em] font-mono focus:outline-none focus:border-cyan-400"
              />
              {authError && (
                <p className="text-xs text-red-300 text-center bg-red-500/10 border border-red-500/25 rounded-xl py-2 px-3">
                  {authError}
                </p>
              )}
              <button
                type="submit"
                disabled={authLoading || !pinInput.trim()}
                className="w-full py-3 rounded-xl bg-gradient-to-r from-violet-600 to-cyan-500 hover:brightness-110 disabled:opacity-40 text-white font-bold text-sm transition"
              >
                {authLoading ? "Verificando..." : "Desbloquear"}
              </button>
            </form>
          ) : (
            <>
              {/* Tabs */}
              <div className="grid grid-cols-2 gap-2 p-1 rounded-2xl bg-black/50 border border-white/10">
                <button
                  type="button"
                  onClick={() => { setActiveTab("cookies"); setFeedback(null); }}
                  className={`flex items-center justify-center gap-2 py-2 rounded-xl text-xs font-bold transition ${
                    activeTab === "cookies"
                      ? "bg-gradient-to-r from-violet-600 to-cyan-500 text-white"
                      : "text-gray-400 hover:text-white"
                  }`}
                >
                  <Shield className="w-3.5 h-3.5" />
                  <span>Cookies Cifradas</span>
                </button>
                <button
                  type="button"
                  onClick={() => { setActiveTab("settings"); setFeedback(null); }}
                  className={`flex items-center justify-center gap-2 py-2 rounded-xl text-xs font-bold transition ${
                    activeTab === "settings"
                      ? "bg-gradient-to-r from-violet-600 to-cyan-500 text-white"
                      : "text-gray-400 hover:text-white"
                  }`}
                >
                  <Sliders className="w-3.5 h-3.5" />
                  <span>Anti-bloqueo / Ajustes</span>
                </button>
              </div>

              {/* Runtime Summary Strip */}
              {statusData && (
                <div className="grid grid-cols-2 sm:grid-cols-4 gap-2 text-[11px]">
                  <div className="p-2.5 rounded-xl bg-white/[0.03] border border-white/10">
                    <span className="text-gray-500 block">Cookies</span>
                    <strong className={statusData.has_cookies ? "text-emerald-400" : "text-amber-400"}>
                      {statusData.has_cookies ? `Activas (${statusData.pool_blocks})` : "Sin cargar"}
                    </strong>
                  </div>
                  <div className="p-2.5 rounded-xl bg-white/[0.03] border border-white/10">
                    <span className="text-gray-500 block">MASTER_KEY</span>
                    <strong className={statusData.master_key_ready ? "text-emerald-400" : "text-red-400"}>
                      {statusData.master_key_ready ? "Fernet OK" : "Falta/Inválida"}
                    </strong>
                  </div>
                  <div className="p-2.5 rounded-xl bg-white/[0.03] border border-white/10">
                    <span className="text-gray-500 block">yt-dlp</span>
                    <strong className="text-cyan-300">{statusData.runtime_info.yt_dlp_version}</strong>
                  </div>
                  <div className="p-2.5 rounded-xl bg-white/[0.03] border border-white/10">
                    <span className="text-gray-500 block">curl-cffi</span>
                    <strong className={statusData.runtime_info.curl_cffi_available ? "text-emerald-400" : "text-gray-400"}>
                      {statusData.runtime_info.curl_cffi_available ? "Disponible" : "No instalado"}
                    </strong>
                  </div>
                </div>
              )}

              {statusData?.master_key_warning && (
                <div className="p-3 rounded-xl bg-amber-500/10 border border-amber-500/30 text-amber-200 text-xs flex items-start gap-2">
                  <AlertTriangle className="w-4 h-4 flex-shrink-0 mt-0.5 text-amber-400" />
                  <span>{statusData.master_key_warning}</span>
                </div>
              )}

              {activeTab === "cookies" ? (
                <div className="space-y-3">
                  <label className="flex items-center justify-center gap-2 p-4 rounded-2xl border-2 border-dashed border-white/15 hover:border-cyan-400/50 bg-white/[0.02] cursor-pointer text-xs text-gray-300 transition">
                    <UploadCloud className="w-4 h-4 text-cyan-400" />
                    <span>Cargar archivo cookies.txt (Netscape)</span>
                    <input type="file" accept=".txt" onChange={handleFileLoad} className="hidden" />
                  </label>

                  <textarea
                    rows={6}
                    value={cookiesText}
                    onChange={(e) => setCookiesText(e.target.value)}
                    placeholder="# Netscape HTTP Cookie File&#10;.youtube.com	TRUE	/	TRUE	...&#10;(Usa ---COOKIE_SPLIT--- para múltiples cuentas)"
                    className="w-full p-3 rounded-2xl bg-black/60 border border-white/15 text-xs font-mono text-gray-200 placeholder-gray-500 focus:outline-none focus:border-cyan-400"
                  />

                  <div className="flex items-center gap-2">
                    <button
                      type="button"
                      disabled={busy}
                      onClick={handleSaveCookies}
                      className="flex-1 py-2.5 px-4 rounded-xl bg-gradient-to-r from-violet-600 to-cyan-500 hover:brightness-110 disabled:opacity-50 text-white font-bold text-xs transition"
                    >
                      {busy ? "Cifrando..." : "Cifrar con MASTER_KEY y Aplicar"}
                    </button>
                    <button
                      type="button"
                      disabled={busy}
                      onClick={handleClearCookies}
                      className="inline-flex items-center gap-1.5 py-2.5 px-4 rounded-xl bg-red-500/10 hover:bg-red-500/20 border border-red-500/30 text-red-300 font-semibold text-xs transition"
                    >
                      <Trash2 className="w-3.5 h-3.5" />
                      <span>Limpiar</span>
                    </button>
                  </div>
                </div>
              ) : (
                <div className="space-y-3 text-xs">
                  <div className="grid grid-cols-2 gap-3">
                    <label className="flex items-center gap-2 p-3 rounded-xl bg-white/[0.03] border border-white/10 cursor-pointer">
                      <input
                        type="checkbox"
                        checked={useImpersonate}
                        onChange={(e) => setUseImpersonate(e.target.checked)}
                        className="accent-cyan-400"
                      />
                      <span>Activar curl-cffi impersonate</span>
                    </label>
                    <label className="flex items-center gap-2 p-3 rounded-xl bg-white/[0.03] border border-white/10 cursor-pointer">
                      <input
                        type="checkbox"
                        checked={preferNoCookies}
                        onChange={(e) => setPreferNoCookies(e.target.checked)}
                        className="accent-cyan-400"
                      />
                      <span>Intentar primero sin cookies</span>
                    </label>
                  </div>

                  <div className="grid grid-cols-3 gap-3">
                    <div>
                      <label className="text-[11px] text-gray-400 block mb-1">Impersonate</label>
                      <select
                        value={impersonateBrowser}
                        onChange={(e) => setImpersonateBrowser(e.target.value)}
                        className="w-full px-3 py-2 rounded-xl bg-black/60 border border-white/15 text-white"
                      >
                        <option value="chrome">chrome</option>
                        <option value="safari">safari</option>
                        <option value="edge">edge</option>
                        <option value="firefox">firefox</option>
                      </select>
                    </div>
                    <div>
                      <label className="text-[11px] text-gray-400 block mb-1">Reintentos</label>
                      <input
                        type="number"
                        min={0}
                        max={5}
                        value={maxRetries}
                        onChange={(e) => setMaxRetries(Number(e.target.value))}
                        className="w-full px-3 py-2 rounded-xl bg-black/60 border border-white/15 text-white"
                      />
                    </div>
                    <div>
                      <label className="text-[11px] text-gray-400 block mb-1">Timeout (s)</label>
                      <input
                        type="number"
                        min={5}
                        max={60}
                        value={socketTimeout}
                        onChange={(e) => setSocketTimeout(Number(e.target.value))}
                        className="w-full px-3 py-2 rounded-xl bg-black/60 border border-white/15 text-white"
                      />
                    </div>
                  </div>

                  <div>
                    <label className="text-[11px] text-gray-400 block mb-1">
                      YouTube player_clients (Paso 1, separados por coma)
                    </label>
                    <input
                      type="text"
                      value={primaryClientsStr}
                      onChange={(e) => setPrimaryClientsStr(e.target.value)}
                      className="w-full px-3 py-2 rounded-xl bg-black/60 border border-white/15 text-white font-mono"
                    />
                  </div>

                  <div>
                    <label className="text-[11px] text-gray-400 block mb-1">
                      YouTube fallback_clients (Paso 2 con cookies, separados por coma)
                    </label>
                    <input
                      type="text"
                      value={fallbackClientsStr}
                      onChange={(e) => setFallbackClientsStr(e.target.value)}
                      className="w-full px-3 py-2 rounded-xl bg-black/60 border border-white/15 text-white font-mono"
                    />
                  </div>

                  <button
                    type="button"
                    disabled={busy}
                    onClick={handleSaveSettings}
                    className="w-full py-2.5 rounded-xl bg-gradient-to-r from-violet-600 to-cyan-500 hover:brightness-110 disabled:opacity-50 text-white font-bold transition"
                  >
                    {busy ? "Guardando..." : "Guardar Ajustes Anti-bloqueo"}
                  </button>
                </div>
              )}

              {feedback && (
                <div
                  className={`p-3 rounded-xl text-xs flex items-center gap-2 border ${
                    feedback.ok
                      ? "bg-emerald-500/10 border-emerald-500/30 text-emerald-200"
                      : "bg-red-500/10 border-red-500/30 text-red-200"
                  }`}
                >
                  {feedback.ok ? <CheckCircle2 className="w-4 h-4 text-emerald-400" /> : <AlertTriangle className="w-4 h-4 text-red-400" />}
                  <span>{feedback.text}</span>
                </div>
              )}
            </>
          )}
        </div>
      </div>
    </div>
  );
}
