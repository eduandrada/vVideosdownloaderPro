"use client";

import React, { useState, useEffect, useCallback } from "react";
import {
  X,
  ShieldCheck,
  UploadCloud,
  Server,
  CheckCircle2,
  AlertTriangle,
  FileText,
  Cpu,
  Globe
} from "lucide-react";
import {
  apiFetch,
  getApiBaseUrl,
  setCustomApiUrl,
  getCustomApiUrl,
  getEngineMode,
  setEngineMode,
  EngineMode,
  LOCAL_ENGINE_URL,
  CLOUD_ENGINE_URL,
  probeLocalEngine,
  resolveAutoEngine,
  isMobileDevice,
  getSavedLanUrl,
} from "@/lib/api";
import { InstallPluginCard } from "@/components/InstallPluginCard";
import { APP_VERSION } from "@/lib/version";

interface SettingsModalProps {
  isOpen: boolean;
  onClose: () => void;
}

interface PlatformSessionStatus {
  label: string;
  has_cookies: boolean;
  authenticated: boolean;
  expired: boolean;
  matched_auth_names: string[];
}

interface CookieSessionReport {
  status?: string;
  loaded: boolean;
  valid_format: boolean;
  total_cookies: number;
  active_cookies: number;
  expired_cookies: number;
  youtube_session_detected?: boolean;
  platforms_detected?: string[];
  platforms: Record<string, PlatformSessionStatus>;
  authenticated_platforms: string[];
}

interface LastDiagnostic {
  timestamp?: string | null;
  status?: string;
  error_code?: string | null;
  player_client?: string | null;
  used_cookiefile?: boolean;
  cookie_file_bytes?: number;
  proxy_configured?: boolean;
  message?: string;
}

interface HealthData {
  status?: string;
  version?: string;
  environment?: "local" | "cloud";
  local_browser_source?: string | null;
  yt_dlp_version?: string;
  js_runtimes?: string[];
  ffmpeg?: string;
  cookies_loaded?: boolean;
  cookies_encrypted?: boolean;
  authenticated_platforms?: string[];
  last_diagnostic?: LastDiagnostic;
  platform?: string;
}

export function SettingsModal({ isOpen, onClose }: SettingsModalProps) {
  const [health, setHealth] = useState<HealthData | null>(null);
  const [sessionReport, setSessionReport] = useState<CookieSessionReport | null>(null);
  const [lastDiagnostic, setLastDiagnostic] = useState<LastDiagnostic | null>(null);
  const [uploading, setUploading] = useState(false);
  const [uploadStatus, setUploadStatus] = useState<string | null>(null);
  const [pasteMode, setPasteMode] = useState(false);
  const [pastedCookies, setPastedCookies] = useState("");
  const [testingCookies, setTestingCookies] = useState(false);
  const [testResult, setTestResult] = useState<{ success: boolean; status: string; message: string } | null>(null);
  const [apiUrlInput, setApiUrlInput] = useState<string>("");
  const [saveUrlSuccess, setSaveUrlSuccess] = useState(false);
  const [localEngineDetected, setLocalEngineDetected] = useState(false);
  const [engineMode, setEngineModeState] = useState<EngineMode>("auto");
  const [browserSource, setBrowserSource] = useState<string>("");
  const [clearingCookies, setClearingCookies] = useState(false);
  const [prevOpen, setPrevOpen] = useState(isOpen);
  const mobile = isMobileDevice();

  if (isOpen !== prevOpen) {
    setPrevOpen(isOpen);
    if (isOpen) {
      setEngineModeState(getEngineMode());
      setApiUrlInput(getCustomApiUrl() || getApiBaseUrl());
    }
  }

  const checkHealth = useCallback((signal?: AbortSignal) => {
    apiFetch<HealthData>("/api/health", { timeoutMs: 8000, signal })
      .then((data) => {
        if (!signal?.aborted) setHealth(data);
      })
      .catch(() => {
        if (!signal?.aborted) setHealth({ status: "offline" });
      });
    apiFetch<{
      success: boolean;
      environment?: "local" | "cloud";
      local_browser_source?: string | null;
      session: CookieSessionReport;
      last_diagnostic?: LastDiagnostic;
    }>("/api/cookies/status", { timeoutMs: 8000, signal })
      .then((data) => {
        if (signal?.aborted) return;
        setSessionReport(data.session);
        setBrowserSource(data.local_browser_source || "");
        if (data.last_diagnostic) setLastDiagnostic(data.last_diagnostic);
      })
      .catch(() => {
        if (!signal?.aborted) setSessionReport(null);
      });
  }, []);

  useEffect(() => {
    if (!isOpen) return;
    const ac = new AbortController();
    checkHealth(ac.signal);
    probeLocalEngine()
      .then((ok) => {
        if (!ac.signal.aborted) setLocalEngineDetected(ok);
      })
      .catch(() => {
        if (!ac.signal.aborted) setLocalEngineDetected(false);
      });
    return () => ac.abort();
  }, [isOpen, checkHealth]);

  const handleSwitchMode = async (mode: EngineMode) => {
    setEngineMode(mode);
    setEngineModeState(mode);
    if (mode === "auto") {
      await resolveAutoEngine(true);
    }
    setApiUrlInput(getCustomApiUrl() || getApiBaseUrl());
    checkHealth();
  };

  const handleQuickSwitch = (targetUrl: string) => {
    setEngineMode("manual");
    setEngineModeState("manual");
    setApiUrlInput(targetUrl);
    setCustomApiUrl(targetUrl);
    setSaveUrlSuccess(true);
    setTimeout(() => setSaveUrlSuccess(false), 2000);
    checkHealth();
  };

  const handleSaveApiUrl = () => {
    let clean = apiUrlInput.trim();
    if (clean.endsWith(".onrender.")) {
      clean = clean + "com";
      setApiUrlInput(clean);
    } else if (clean.endsWith(".onrender")) {
      clean = clean + ".com";
      setApiUrlInput(clean);
    }
    setCustomApiUrl(clean);
    setSaveUrlSuccess(true);
    setTimeout(() => setSaveUrlSuccess(false), 2500);
    checkHealth();
  };

  const handleSelectBrowserSource = async (browser: string) => {
    setBrowserSource(browser);
    try {
      const resp = await apiFetch<{ message?: string; local_browser_source?: string | null }>(
        "/api/cookies/browser",
        {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ browser: browser || null }),
        }
      );
      setUploadStatus(resp?.message || "Preferencia de navegador guardada.");
      checkHealth();
    } catch (err: unknown) {
      const msg = err instanceof Error ? err.message : "No se pudo configurar el navegador.";
      setUploadStatus(`Error: ${msg}`);
    }
  };

  const handleClearCookies = async () => {
    setClearingCookies(true);
    try {
      const resp = await apiFetch<{ message?: string }>("/api/cookies", { method: "DELETE" });
      setUploadStatus(resp?.message || "Sesión y cookies eliminadas.");
      setTestResult(null);
      setBrowserSource("");
      checkHealth();
    } catch (err: unknown) {
      const msg = err instanceof Error ? err.message : "No se pudo limpiar la sesión.";
      setUploadStatus(`Error: ${msg}`);
    } finally {
      setClearingCookies(false);
    }
  };

  const handleTestCookies = async () => {
    setTestingCookies(true);
    setTestResult(null);
    try {
      const data = await apiFetch<{
        success: boolean;
        status: string;
        message: string;
        session?: CookieSessionReport;
        last_diagnostic?: LastDiagnostic;
      }>(
        "/api/cookies/test",
        { method: "POST", timeoutMs: 32000 }
      );
      setTestResult({ success: data.success, status: data.status, message: data.message });
      if (data.session) setSessionReport(data.session);
      if (data.last_diagnostic) setLastDiagnostic(data.last_diagnostic);
    } catch (err: unknown) {
      const msg = err instanceof Error ? err.message : "No se pudo probar las cookies.";
      setTestResult({ success: false, status: "error", message: msg });
    } finally {
      setTestingCookies(false);
    }
  };

  useEffect(() => {
    if (!isOpen) return;
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose();
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [isOpen, onClose]);

  if (!isOpen) return null;

  const handleFileUpload = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;

    setUploading(true);
    setUploadStatus(null);

    const formData = new FormData();
    formData.append("file", file);

    try {
      const resp = await apiFetch<{ message?: string }>("/api/cookies", {
        method: "POST",
        body: formData
      });
      setUploadStatus(resp?.message || "¡Archivo cookies.txt importado y filtrado con éxito!");
      checkHealth();
    } catch (err: unknown) {
      const msg = err instanceof Error ? err.message : "Error al conectar con la API.";
      setUploadStatus(`Error: ${msg}`);
    } finally {
      setUploading(false);
    }
  };

  const handlePasteCookiesSync = async () => {
    const trimmed = pastedCookies.trim();
    if (!trimmed) {
      setUploadStatus("Error: pega el contenido Netscape antes de guardar.");
      return;
    }
    setUploading(true);
    setUploadStatus(null);
    try {
      const resp = await apiFetch<{ message?: string }>("/api/cookies/sync", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          netscape_cookies: trimmed,
          user_agent: typeof navigator !== "undefined" ? navigator.userAgent : undefined,
        }),
      });
      setUploadStatus(resp?.message || "¡Cookies sincronizadas y filtradas con éxito!");
      setPastedCookies("");
      setPasteMode(false);
      checkHealth();
    } catch (err: unknown) {
      const msg = err instanceof Error ? err.message : "Error al sincronizar cookies.";
      setUploadStatus(`Error: ${msg}`);
    } finally {
      setUploading(false);
    }
  };

  return (
    <div
      onClick={onClose}
      className="fixed inset-0 z-50 flex items-end sm:items-center justify-center sm:p-4 bg-black/85 sm:backdrop-blur-md"
    >
      <div
        onClick={(e) => e.stopPropagation()}
        className="w-full sm:max-w-xl bg-[#0D101B] sm:glass-panel-glow rounded-t-3xl sm:rounded-3xl border-t sm:border border-white/15 relative max-h-[90dvh] flex flex-col overflow-hidden shadow-2xl"
      >
        {/* Sticky Mobile App Header (zero backdrop-blur lag on iOS Safari for instant close!) */}
        <div className="sticky top-0 z-20 bg-[#0D101B] border-b border-white/10 px-5 pt-3 pb-3.5 sm:px-7 sm:pt-5 sm:pb-4 flex-shrink-0">
          <div className="w-10 h-1 rounded-full bg-white/20 mx-auto mb-3 sm:hidden" />
          <div className="flex items-center justify-between gap-3">
            <div className="flex items-center gap-3 min-w-0">
              <div className="p-2.5 rounded-2xl bg-cyan-500/10 text-cyan-400 border border-cyan-500/20 flex-shrink-0">
                <ShieldCheck className="w-5 h-5" />
              </div>
              <div className="min-w-0">
                <h3 className="text-base sm:text-xl font-bold text-white truncate">
                  vVideosdownloaderPro v{APP_VERSION}
                </h3>
                <p className="text-[11px] text-gray-400 truncate">
                  Motor Híbrido Inteligente • Bóveda Encriptada (AES)
                </p>
              </div>
            </div>
            <button
              type="button"
              onClick={onClose}
              aria-label="Cerrar configuración"
              className="flex items-center justify-center min-w-[44px] min-h-[44px] rounded-2xl bg-white/10 active:bg-white/25 sm:hover:bg-white/20 border border-white/15 text-white flex-shrink-0 touch-manipulation select-none"
            >
              <X className="w-5 h-5" />
            </button>
          </div>
        </div>

        {/* Scrollable Body */}
        <div className="overflow-y-auto px-5 py-5 sm:px-7 sm:py-6 pb-safe">

          {/* Automatic vs Manual Mode Toggle */}
          <div className="p-1.5 rounded-2xl bg-black/50 border border-white/10 grid grid-cols-2 gap-1.5 mb-5">
            <button
              type="button"
              onClick={() => handleSwitchMode("auto")}
              className={`py-2.5 px-2.5 sm:px-3 rounded-xl text-xs font-bold transition flex flex-col sm:flex-row items-center justify-center gap-0.5 sm:gap-1.5 ${engineMode === "auto"
                  ? "bg-gradient-to-r from-violet-600 to-cyan-500 text-white shadow-lg shadow-cyan-500/20"
                  : "text-gray-400 hover:text-white hover:bg-white/5"
                }`}
            >
              <span>⚡ Automático</span>
              <span className="text-[10px] opacity-80">Recomendado</span>
            </button>
            <button
              type="button"
              onClick={() => handleSwitchMode("manual")}
              className={`py-2.5 px-2.5 sm:px-3 rounded-xl text-xs font-bold transition flex flex-col sm:flex-row items-center justify-center gap-0.5 sm:gap-1.5 ${engineMode === "manual"
                  ? "bg-white/15 text-white border border-white/20"
                  : "text-gray-400 hover:text-white hover:bg-white/5"
                }`}
            >
              <span>⚙️ Manual</span>
              <span className="text-[10px] opacity-80">Avanzado</span>
            </button>
          </div>

          {/* Automatic Mode Clean Summary (hides URLs & technical fields) */}
          {engineMode === "auto" && (
            <div className="p-4 rounded-2xl bg-emerald-500/[0.06] border border-emerald-500/20 space-y-2 mb-6">
              <div className="flex items-center justify-between">
                <span className="text-xs font-bold text-emerald-300">
                  ⚡ Modo Automático Inteligente Activo
                </span>
                <span className={`text-[11px] font-semibold px-2 py-0.5 rounded-full ${health?.status === "online"
                    ? "bg-emerald-500/20 text-emerald-300 border border-emerald-500/30"
                    : "bg-amber-500/20 text-amber-300 border border-amber-500/30"
                  }`}>
                  {health?.status === "online"
                    ? localEngineDetected ? "● Motor Local PC" : "● Nube Optimizada"
                    : "○ Conectando..."}
                </span>
              </div>
              <p className="text-[11px] text-gray-300 leading-relaxed">
                {mobile
                  ? "Modo Móvil Inteligente: detecta automáticamente si estás en casa con tu PC encendida o fuera de casa en 4G/5G (Nube Render) para descargar sin cortes en Facebook, Instagram, TikTok, X y YouTube."
                  : "El sistema detecta automáticamente si tu PC tiene el motor local activo (0 bloqueos en YouTube) o cambia sin interrupciones a la nube en iPhone/Android y otras PCs. Tus cookies se almacenan cifradas con Fernet AES y nunca se exponen en la web."}
              </p>
            </div>
          )}

          {/* Smart Plugin & Mobile App Install */}
          <div className="mb-6">
            <InstallPluginCard compact />
          </div>

          {/* Backend API Connection Box (Visible only in Manual Mode) */}
          {engineMode === "manual" && (
            <div className="p-4 rounded-2xl bg-white/[0.03] border border-white/10 space-y-3 mb-6">
              <div className="flex items-center justify-between">
                <h4 className="text-xs font-semibold text-gray-300 uppercase tracking-wider flex items-center gap-2">
                  <Server className="w-4 h-4 text-cyan-400" />
                  <span>Conexión con el Servidor Backend</span>
                </h4>
                <span className={`text-[11px] font-semibold px-2 py-0.5 rounded-full ${health?.status === "online"
                    ? "bg-emerald-500/20 text-emerald-300 border border-emerald-500/30"
                    : "bg-amber-500/20 text-amber-300 border border-amber-500/30"
                  }`}>
                  {health?.status === "online" ? "● Conectado" : "○ Sin conexión"}
                </span>
              </div>

              <div className="grid grid-cols-2 gap-2">
                {mobile ? (
                  <button
                    type="button"
                    onClick={() => handleQuickSwitch(getSavedLanUrl() || "http://192.168.100.2:8000")}
                    className={`px-3 py-2 rounded-xl border text-[11px] font-semibold transition text-left flex items-center justify-between gap-1 ${/^http:\/\/(192\.168\.|10\.|172\.)/.test(apiUrlInput)
                        ? "bg-emerald-500/15 border-emerald-400/50 text-emerald-200"
                        : "bg-white/[0.03] border-white/10 text-gray-300 hover:bg-white/[0.07]"
                      }`}
                  >
                    <span>📶 Wi-Fi PC Casa</span>
                    <span className="text-[10px] text-emerald-300">LAN</span>
                  </button>
                ) : (
                  <button
                    type="button"
                    onClick={() => handleQuickSwitch(LOCAL_ENGINE_URL)}
                    className={`px-3 py-2 rounded-xl border text-[11px] font-semibold transition text-left flex items-center justify-between gap-1 ${apiUrlInput.includes("127.0.0.1") || apiUrlInput.includes("localhost")
                        ? "bg-emerald-500/15 border-emerald-400/50 text-emerald-200"
                        : "bg-white/[0.03] border-white/10 text-gray-300 hover:bg-white/[0.07]"
                      }`}
                  >
                    <span>🏠 Motor Local PC</span>
                    <span className={`text-[10px] px-1.5 py-0.5 rounded-full ${localEngineDetected ? "bg-emerald-500/20 text-emerald-300" : "bg-white/5 text-gray-500"}`}>
                      {localEngineDetected ? "Activo" : "0 Bloq."}
                    </span>
                  </button>
                )}
                <button
                  type="button"
                  onClick={() => handleQuickSwitch(CLOUD_ENGINE_URL)}
                  className={`px-3 py-2 rounded-xl border text-[11px] font-semibold transition text-left flex items-center justify-between gap-1 ${apiUrlInput.includes("onrender.com")
                      ? "bg-cyan-500/15 border-cyan-400/50 text-cyan-200"
                      : "bg-white/[0.03] border-white/10 text-gray-300 hover:bg-white/[0.07]"
                    }`}
                >
                  <span>☁️ Nube Render</span>
                  <span className="text-[10px] text-gray-400">4G/5G</span>
                </button>
              </div>

              <p className="text-[11px] text-gray-400">
                {mobile
                  ? "En iPhone/Android usa Nube Render (funciona con Wi-Fi y 4G/5G fuera de casa) o ingresa la IP Wi-Fi de tu PC (ej. http://192.168.100.2:8000) nunca 127.0.0.1."
                  : <>Para YouTube 4K sin bloqueos de IP de datacenter en PC, ejecuta <code className="text-emerald-300">Iniciar_Motor_Local.bat</code> y selecciona <strong>Motor Local PC</strong>.</>}
              </p>

              <div className="flex flex-col sm:flex-row gap-2">
                <input
                  type="text"
                  value={apiUrlInput}
                  onChange={(e) => setApiUrlInput(e.target.value)}
                  placeholder="https://vvideosdownloaderpro-1.onrender.com"
                  className="w-full sm:flex-1 bg-black/50 border border-white/10 rounded-xl px-3 py-2.5 text-xs text-white placeholder-gray-500 focus:outline-none focus:border-cyan-400/60 font-mono min-w-0"
                />
                <button
                  type="button"
                  onClick={handleSaveApiUrl}
                  className="w-full sm:w-auto px-4 py-2.5 rounded-xl bg-cyan-500 hover:bg-cyan-400 text-black font-bold text-xs transition active:scale-95 flex-shrink-0 min-h-[42px]"
                >
                  {saveUrlSuccess ? "¡Guardado!" : "Guardar & Probar"}
                </button>
              </div>

              {health?.status !== "online" && (
                <div className="p-2.5 rounded-xl bg-amber-500/10 border border-amber-500/20 text-[11px] text-amber-200 mt-2">
                  💡 <strong>Tip móvil Wi-Fi:</strong> Si inicias <code className="bg-black/40 px-1 py-0.5 rounded text-cyan-300">Iniciar_Motor_Local.bat</code> en tu PC, puedes ingresar la IP Wi-Fi local (ej. <code className="bg-black/40 px-1 py-0.5 rounded text-cyan-300">http://192.168.1.X:8000</code>) desde tu iPhone o Android en la misma red.
                </div>
              )}
            </div>
          )}

          {/* System Health Section */}
          <div className="p-4 rounded-2xl bg-white/[0.02] border border-white/5 space-y-3 mb-6">
            <h4 className="text-xs font-semibold text-gray-300 uppercase tracking-wider flex items-center gap-2">
              <Cpu className="w-4 h-4 text-violet-400" />
              <span>Diagnóstico del Sistema</span>
            </h4>
            <div className="grid grid-cols-2 gap-3 text-xs">
              <div className="p-3 rounded-xl bg-black/40 border border-white/5">
                <span className="text-gray-500 block">Backend API:</span>
                <span className="font-semibold text-emerald-400 flex items-center gap-1.5 mt-1">
                  <span className={`w-2 h-2 rounded-full ${health?.status === "online" ? "bg-emerald-400 animate-pulse" : "bg-amber-400"}`} />
                  {health?.status === "online" ? "En Línea (FastAPI)" : "Desconectado"}
                </span>
              </div>
              <div className="p-3 rounded-xl bg-black/40 border border-white/5">
                <span className="text-gray-500 block">Motor FFmpeg & JS:</span>
                <span className="font-semibold text-cyan-300 flex items-center gap-1.5 mt-1">
                  <Cpu className="w-3.5 h-3.5" />
                  {health?.ffmpeg
                    ? `Listo${health.js_runtimes?.length ? ` • ${health.js_runtimes.join("/")}` : ""}`
                    : "Detectando..."}
                </span>
              </div>
              <div className="p-3 rounded-xl bg-black/40 border border-white/5 col-span-2 space-y-2">
                <span className="text-gray-500 block">Estado de sesión verificada (cookies.txt):</span>
                <span className={`font-semibold flex items-center gap-1.5 ${health?.cookies_loaded ? "text-emerald-400" : "text-amber-400"}`}>
                  {health?.cookies_loaded ? (
                    <>
                      <CheckCircle2 className="w-3.5 h-3.5" />
                      <span>
                        Cargadas ({sessionReport?.active_cookies ?? 0} activas / {sessionReport?.expired_cookies ?? 0} expiradas)
                      </span>
                    </>
                  ) : (
                    <>
                      <AlertTriangle className="w-3.5 h-3.5" />
                      <span>No cargadas (YouTube puede pedir verificar inicio de sesión)</span>
                    </>
                  )}
                </span>

                {sessionReport && sessionReport.loaded && (
                  <div className="space-y-2 pt-1">
                    <div className="grid grid-cols-2 sm:grid-cols-3 gap-2">
                      {Object.entries(sessionReport.platforms).map(([key, info]) => (
                        <div
                          key={key}
                          className={`px-2.5 py-1.5 rounded-lg border text-[11px] font-medium flex items-center justify-between gap-1 ${info.authenticated
                              ? "bg-emerald-500/10 border-emerald-500/30 text-emerald-300"
                              : info.expired
                                ? "bg-red-500/10 border-red-500/30 text-red-300"
                                : "bg-white/[0.03] border-white/10 text-gray-400"
                            }`}
                        >
                          <span className="truncate">{info.label}</span>
                          <span>
                            {info.authenticated ? "OK" : info.expired ? "Expirada" : "Sin sesión"}
                          </span>
                        </div>
                      ))}
                    </div>

                    <div className="flex flex-wrap items-center justify-between gap-2 pt-1">
                      <span className="text-[11px] text-gray-400">
                        Formato Netscape: <strong className={sessionReport.valid_format ? "text-emerald-300" : "text-red-300"}>{sessionReport.valid_format ? "Válido" : "Inválido"}</strong>
                        {" • "}YouTube: <strong className={sessionReport.youtube_session_detected ? "text-emerald-300" : "text-amber-300"}>{sessionReport.youtube_session_detected ? "Sesión OK" : "Sin sesión"}</strong>
                      </span>
                      <div className="flex items-center gap-1.5">
                        <button
                          type="button"
                          disabled={testingCookies}
                          onClick={handleTestCookies}
                          className="px-3 py-1.5 rounded-lg bg-cyan-500/15 hover:bg-cyan-500/25 border border-cyan-400/40 text-cyan-300 text-[11px] font-semibold transition active:scale-95 disabled:opacity-50"
                        >
                          {testingCookies ? "Probando..." : "Probar Cookies"}
                        </button>
                        <button
                          type="button"
                          disabled={clearingCookies}
                          onClick={handleClearCookies}
                          className="px-3 py-1.5 rounded-lg bg-red-500/10 hover:bg-red-500/20 border border-red-400/30 text-red-300 text-[11px] font-semibold transition active:scale-95 disabled:opacity-50"
                        >
                          {clearingCookies ? "..." : "Limpiar sesión"}
                        </button>
                      </div>
                    </div>

                    {testResult && (
                      <div
                        className={`p-2.5 rounded-xl border text-[11px] leading-relaxed ${testResult.success
                            ? "bg-emerald-500/10 border-emerald-500/30 text-emerald-200"
                            : "bg-red-500/10 border-red-500/30 text-red-200"
                          }`}
                      >
                        <strong>{testResult.success ? "Verificación OK:" : `Aviso (${testResult.status}):`}</strong>{" "}
                        {testResult.message}
                      </div>
                    )}

                    {lastDiagnostic && lastDiagnostic.timestamp && (
                      <div className="p-2.5 rounded-xl bg-white/[0.02] border border-white/10 text-[10px] text-gray-400 space-y-0.5">
                        <div>
                          <strong className="text-gray-300">Última extracción:</strong>{" "}
                          {new Date(lastDiagnostic.timestamp).toLocaleString()} •{" "}
                          <span className={lastDiagnostic.status === "ok" ? "text-emerald-300" : "text-amber-300"}>
                            {lastDiagnostic.status}
                          </span>
                        </div>
                        <div>
                          client: <code className="text-cyan-300">{lastDiagnostic.player_client || "n/a"}</code> •
                          cookiefile: <code className="text-cyan-300">{lastDiagnostic.used_cookiefile ? "sí" : "no"}</code> ({lastDiagnostic.cookie_file_bytes ?? 0} B) •
                          proxy: <code className="text-cyan-300">{lastDiagnostic.proxy_configured ? "sí" : "no"}</code>
                        </div>
                        {lastDiagnostic.message && (
                          <div className="truncate text-gray-300">{lastDiagnostic.message}</div>
                        )}
                      </div>
                    )}
                  </div>
                )}
              </div>
            </div>
          </div>

          {/* Local PC Browser Cookies Selector (--cookies-from-browser) */}
          {health?.environment === "local" && (
            <div className="p-4 rounded-2xl bg-violet-500/[0.06] border border-violet-500/25 space-y-2.5 mb-6">
              <div className="flex items-center justify-between gap-2">
                <span className="text-xs font-bold text-violet-200">
                  🖥️ Lectura directa del navegador (Motor Local PC)
                </span>
                <span className="text-[10px] px-2 py-0.5 rounded-full bg-violet-500/20 text-violet-300">
                  --cookies-from-browser
                </span>
              </div>
              <p className="text-[11px] text-gray-400 leading-relaxed">
                Permite que tu Motor Local lea directamente tu sesión de Instagram Stories / YouTube sin subir cookies a la nube (si Chrome bloquea la base en Windows, usa el Plugin o Firefox/Edge).
              </p>
              <div className="flex flex-wrap gap-1.5">
                {[
                  { id: "", label: "Desactivado" },
                  { id: "chrome", label: "Chrome" },
                  { id: "edge", label: "Edge" },
                  { id: "brave", label: "Brave" },
                  { id: "firefox", label: "Firefox" },
                ].map((b) => (
                  <button
                    key={b.id || "off"}
                    type="button"
                    onClick={() => handleSelectBrowserSource(b.id)}
                    className={`px-3 py-1.5 rounded-xl text-[11px] font-semibold border transition ${browserSource === b.id
                        ? "bg-violet-500/25 border-violet-400 text-white"
                        : "bg-black/40 border-white/10 text-gray-400 hover:text-white"
                      }`}
                  >
                    {b.label}
                  </button>
                ))}
              </div>
            </div>
          )}

          {/* Cookies.txt Upload Section */}
          <div className="space-y-4">
            <div>
              <h4 className="text-sm font-bold text-white flex items-center gap-2">
                <FileText className="w-4 h-4 text-cyan-400" />
                <span>Importar Archivo cookies.txt</span>
              </h4>
              <p className="text-xs text-gray-400 mt-1 leading-relaxed">
                Para extraer historias de Instagram o contenido privado, importa tus cookies en formato Netscape.{" "}
                <strong className="text-emerald-300">Bóveda cifrada AES:</strong> solo se conservan dominios multimedia y nunca se exponen en logs ni en la web.
              </p>
              {health?.environment === "cloud" && (
                <div className="mt-2 p-2.5 rounded-xl bg-amber-500/10 border border-amber-500/25 text-[11px] text-amber-200 leading-relaxed">
                  ⚠️ <strong>Aviso de privacidad (Nube Render):</strong> evita subir cookies de cuentas personales críticas a servidores remotos; para máxima seguridad usa el <strong>Motor Local PC</strong> o una cuenta secundaria y usa <em>Limpiar sesión</em> al terminar.
                </div>
              )}
            </div>

            <label className="flex flex-col items-center justify-center p-6 border-2 border-dashed border-white/10 hover:border-cyan-400/50 rounded-2xl bg-white/[0.01] hover:bg-white/[0.03] cursor-pointer transition group">
              <UploadCloud className="w-8 h-8 text-gray-500 group-hover:text-cyan-400 transition-colors mb-2" />
              <span className="text-xs font-semibold text-gray-300 group-hover:text-white">
                {uploading ? "Subiendo y filtrando..." : "Selecciona o arrastra tu cookies.txt"}
              </span>
              <span className="text-[11px] text-gray-500 mt-1">Formato Netscape Cookie File (*.txt)</span>
              <input
                type="file"
                accept=".txt"
                className="hidden"
                disabled={uploading}
                onChange={handleFileUpload}
              />
            </label>

            {/* Mobile-friendly paste option */}
            <div className="space-y-2">
              <button
                type="button"
                onClick={() => setPasteMode((prev) => !prev)}
                className="w-full py-2 px-3 rounded-xl bg-white/[0.04] hover:bg-white/[0.08] border border-white/10 text-xs font-semibold text-cyan-300 transition"
              >
                {pasteMode ? "Ocultar pegado manual" : "📱 ¿Desde celular / iPhone? Pegar cookies Netscape aquí"}
              </button>

              {pasteMode && (
                <div className="space-y-2 p-3 rounded-2xl bg-black/50 border border-white/10">
                  <textarea
                    value={pastedCookies}
                    onChange={(e) => setPastedCookies(e.target.value)}
                    rows={4}
                    placeholder="# Netscape HTTP Cookie File&#10;.youtube.com	TRUE	/	TRUE	..."
                    className="w-full bg-black/60 border border-white/10 rounded-xl p-2.5 text-[11px] text-gray-200 font-mono placeholder-gray-500 focus:outline-none focus:border-cyan-400/60"
                  />
                  <button
                    type="button"
                    disabled={uploading}
                    onClick={handlePasteCookiesSync}
                    className="w-full py-2 rounded-xl bg-cyan-500 hover:bg-cyan-400 text-black font-bold text-xs transition active:scale-95 disabled:opacity-50"
                  >
                    {uploading ? "Filtrando y guardando..." : "Guardar cookies (filtradas)"}
                  </button>
                </div>
              )}
            </div>

            {uploadStatus && (
              <p className="text-xs text-center font-medium text-cyan-300">
                {uploadStatus}
              </p>
            )}

            {/* Proxy Guidance Notice */}
            <div className="p-4 rounded-2xl bg-cyan-500/[0.04] border border-cyan-500/20 text-xs text-cyan-200 space-y-1">
              <div className="font-semibold flex items-center gap-1.5 text-cyan-300">
                <Globe className="w-3.5 h-3.5" />
                <span>Rotación de Proxies Residenciales</span>
              </div>
              <p className="text-gray-400 leading-relaxed text-[11px]">
                vVideosdownloaderPro soporta la variable de entorno <code className="text-cyan-300 bg-white/5 px-1 py-0.5 rounded">PROXY_POOL</code> con IPs separadas por comas. El motor selecciona una IP aleatoria por petición para distribuir el tráfico y prevenir limitaciones de cuota.
              </p>
            </div>
            {/* Mobile-friendly Bottom Close Button */}
            <button
              type="button"
              onClick={onClose}
              className="w-full py-3 rounded-2xl bg-white/10 hover:bg-white/15 border border-white/15 text-white font-bold text-sm transition active:scale-95 mt-2"
            >
              Listo / Cerrar
            </button>
          </div>
        </div>
      </div>
    </div>
  );
}
