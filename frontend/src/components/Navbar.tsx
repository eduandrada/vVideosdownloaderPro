"use client";

import React, { useState, useEffect, useRef } from "react";
import { Zap, ShieldCheck, Volume2, VolumeX } from "lucide-react";
import { apiFetch, getApiBaseUrl, getEngineMode, isUsingLocalEngine, resolveAutoEngine } from "@/lib/api";
import { APP_VERSION } from "@/lib/version";
import { areSoundsEnabled, playClickSound, setSoundsEnabled } from "@/lib/sounds";

interface NavbarProps {
  onOpenSettings: () => void;
}

export function Navbar({ onOpenSettings }: NavbarProps) {
  const [isLive, setIsLive] = useState(false);
  const [ytReady, setYtReady] = useState<boolean | null>(null);
  const [isLocal, setIsLocal] = useState(false);
  const [soundOn, setSoundOn] = useState<boolean>(() => areSoundsEnabled());
  const lastBaseUrlRef = useRef<string>("");

  const toggleSound = () => {
    const next = !soundOn;
    setSoundsEnabled(next);
    setSoundOn(next);
    if (next) playClickSound();
  };

  useEffect(() => {
    const checkHealth = async () => {
      if (typeof document !== "undefined" && document.visibilityState === "hidden") return;
      if (getEngineMode() === "auto") {
        await resolveAutoEngine();
      }
      const currentBase = getApiBaseUrl();
      const switchedTarget = lastBaseUrlRef.current !== "" && lastBaseUrlRef.current !== currentBase;
      lastBaseUrlRef.current = currentBase;
      setIsLocal(isUsingLocalEngine());
      if (switchedTarget) {
        setIsLive(false);
        setYtReady(null);
      }
      apiFetch<{ status: string; authenticated_platforms?: string[] }>("/api/health", { timeoutMs: 8000 })
        .then((d) => {
          setIsLive(d.status === "online");
          setYtReady(Boolean(d.authenticated_platforms?.includes("youtube")));
        })
        .catch(() => {
          setIsLive(false);
        });
    };

    const onVisibility = () => {
      if (document.visibilityState === "visible") {
        void checkHealth();
      }
    };

    void checkHealth();
    const timer = setInterval(() => void checkHealth(), 30000);
    document.addEventListener("visibilitychange", onVisibility);
    return () => {
      clearInterval(timer);
      document.removeEventListener("visibilitychange", onVisibility);
    };
  }, []);

  return (
    <header className="w-full fixed top-0 left-0 z-40 px-3 sm:px-8 pt-safe pb-2 sm:py-4">
      <div className="max-w-7xl mx-auto flex items-center justify-between gap-2 bg-[#080A11]/88 backdrop-blur-2xl rounded-2xl px-3 sm:px-5 py-2.5 sm:py-3 border border-white/12 shadow-[inset_0_1px_0_rgba(255,255,255,0.08),0_12px_32px_rgba(0,0,0,0.45)]">
        {/* Brand Logo */}
        <div className="flex items-center gap-2 sm:gap-3 min-w-0">
          <div className="w-8 h-8 sm:w-9 sm:h-9 rounded-xl bg-gradient-to-tr from-violet-600 via-indigo-500 to-cyan-400 flex items-center justify-center shadow-lg shadow-violet-500/30 flex-shrink-0">
            <Zap className="w-4 h-4 sm:w-5 sm:h-5 text-white fill-white" />
          </div>
          <div className="min-w-0">
            <div className="flex items-center gap-1.5 sm:gap-2">
              <span className="font-black text-sm sm:text-xl tracking-tight text-white truncate">
                vVideos<span className="text-gradient">downloaderPro</span>
              </span>
              <span className="hidden xs:inline-block sm:inline-block px-1.5 py-0.5 rounded-full bg-violet-500/20 text-cyan-300 border border-violet-500/30 text-[9px] sm:text-[10px] font-bold tracking-wider uppercase flex-shrink-0">
                v{APP_VERSION}
              </span>
            </div>
          </div>
        </div>

        {/* Right Controls */}
        <div className="flex items-center gap-1.5 sm:gap-3 flex-shrink-0">
          {/* Status Badge */}
          <div className="hidden sm:flex items-center gap-2 px-3 py-1.5 rounded-xl bg-white/[0.03] border border-white/5 text-xs text-gray-300">
            <span
              className={`w-2 h-2 rounded-full ${
                !isLive
                  ? "bg-amber-400"
                  : ytReady
                  ? "bg-emerald-400 animate-pulse shadow-sm shadow-emerald-400"
                  : "bg-amber-400"
              }`}
            />
            <span>
              {!isLive
                ? isLocal
                  ? "Motor Local apagado"
                  : "Conectando..."
                : isLocal
                ? "Motor Local • 0 Bloq."
                : ytReady
                ? "Motor Activo • YT OK"
                : "Sin cookies YT"}
            </span>
          </div>

          {/* Subtle UI Sound Toggle */}
          <button
            type="button"
            onClick={toggleSound}
            className="flex items-center justify-center w-9 h-9 rounded-xl bg-white/[0.05] hover:bg-white/[0.12] border border-white/10 text-gray-300 hover:text-cyan-300 transition active:scale-95"
            title={soundOn ? "Silenciar sonidos UI" : "Activar sonidos UI"}
            aria-label="Alternar sonidos"
          >
            {soundOn ? <Volume2 className="w-4 h-4 text-cyan-400" /> : <VolumeX className="w-4 h-4 text-gray-500" />}
          </button>

          {/* Engine Settings / Cookies Modal */}
          <button
            type="button"
            onClick={() => {
              playClickSound();
              onOpenSettings();
            }}
            className="flex items-center gap-1.5 sm:gap-2 px-2.5 py-2 sm:px-3.5 sm:py-1.5 min-h-[38px] rounded-xl bg-white/[0.06] hover:bg-white/[0.12] border border-white/10 text-xs font-semibold text-gray-200 hover:text-white transition shadow-sm active:scale-95 whitespace-nowrap"
            title="Ajustes Anti-Bloqueos & Cookies"
          >
            <span className={`sm:hidden w-2 h-2 rounded-full flex-shrink-0 ${isLive ? "bg-emerald-400" : "bg-amber-400"}`} />
            <ShieldCheck className="w-4 h-4 text-cyan-400 flex-shrink-0" />
            <span className="sm:hidden text-[11px]">Ajustes</span>
            <span className="hidden sm:inline text-xs">Anti-Bloqueos</span>
          </button>
        </div>
      </div>
    </header>
  );
}
