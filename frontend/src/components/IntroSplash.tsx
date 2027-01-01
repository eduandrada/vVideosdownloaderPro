"use client";

import React, { useEffect, useRef, useState, useCallback } from "react";
import { motion, AnimatePresence } from "framer-motion";
import { SkipForward } from "lucide-react";
import { resolveAutoEngine } from "@/lib/api";

interface IntroSplashProps {
  onLogoLanded: () => void;
}

const SESSION_KEY = "vvideo_intro_seen_v72";

function getIntroStatusLabel(pct: number): string {
  if (pct < 28) return "Iniciando motor multimedia 4K...";
  if (pct < 62) return "Verificando códecs H.264 / FFmpeg...";
  if (pct < 94) return "Sincronizando interfaz inteligente...";
  return "¡Listo para descargar!";
}

export function IntroSplash({ onLogoLanded }: IntroSplashProps) {
  const [phase, setPhase] = useState<"hidden" | "playing" | "syncing">("hidden");
  const [videoFailed, setVideoFailed] = useState(false);
  const [isMobileView, setIsMobileView] = useState(false);
  const [introPct, setIntroPct] = useState(0);
  const [targetRect, setTargetRect] = useState<{ x: number; y: number; size: number } | null>(null);
  const videoRef = useRef<HTMLVideoElement | null>(null);
  const landedRef = useRef(false);

  const triggerSyncToHeader = useCallback(() => {
    if (landedRef.current) return;
    landedRef.current = true;
    setIntroPct(100);
    try {
      sessionStorage.setItem(SESSION_KEY, "1");
    } catch {}

    // Measure exact Navbar logo slot for pixel-accurate responsive morph (Mobile & PC)
    const headerLogo = document.getElementById("navbar-brand-logo");
    if (headerLogo) {
      const rect = headerLogo.getBoundingClientRect();
      setTargetRect({
        x: rect.left + rect.width / 2,
        y: rect.top + rect.height / 2,
        size: Math.max(rect.width, rect.height, 36),
      });
    } else {
      const mobile = typeof window !== "undefined" && window.innerWidth < 640;
      setTargetRect({
        x: mobile ? 36 : 56,
        y: mobile ? 36 : 44,
        size: mobile ? 36 : 44,
      });
    }

    setPhase("syncing");
    window.setTimeout(() => {
      onLogoLanded();
    }, 520);
    window.setTimeout(() => {
      setPhase("hidden");
    }, 760);
  }, [onLogoLanded]);

  useEffect(() => {
    if (typeof window === "undefined") return;
    const mobile = window.innerWidth < 640 || window.innerHeight > window.innerWidth;
    try {
      if (sessionStorage.getItem(SESSION_KEY) === "1") {
        onLogoLanded();
        return;
      }
    } catch {}

    // Pre-warm the Auto Hybrid Engine silently while the intro plays so the app is ready at 100%
    void resolveAutoEngine(true).catch(() => {});

    const showTimer = window.setTimeout(() => {
      setIsMobileView(mobile);
      setPhase("playing");
    }, 0);

    // Safety ceiling so splash can never stall
    const safetyTimer = window.setTimeout(() => {
      triggerSyncToHeader();
    }, 10800);

    return () => {
      window.clearTimeout(showTimer);
      window.clearTimeout(safetyTimer);
    };
  }, [onLogoLanded, triggerSyncToHeader]);

  // Frame-accurate 60fps progress sync with the intro video (or smooth 2s ramp in fallback mode)
  useEffect(() => {
    if (phase !== "playing") return;
    let rafId = 0;
    const fallbackStart = performance.now();

    const tick = () => {
      if (landedRef.current) return;
      const vid = videoRef.current;
      if (!videoFailed && vid && vid.duration && Number.isFinite(vid.duration) && vid.duration > 0) {
        const pct = Math.min(100, Math.max(0, (vid.currentTime / vid.duration) * 100));
        setIntroPct(pct);
      } else if (videoFailed) {
        const elapsed = performance.now() - fallbackStart;
        const pct = Math.min(100, (elapsed / 2000) * 100);
        setIntroPct(pct);
        if (pct >= 100) {
          triggerSyncToHeader();
          return;
        }
      }
      rafId = window.requestAnimationFrame(tick);
    };

    rafId = window.requestAnimationFrame(tick);
    return () => window.cancelAnimationFrame(rafId);
  }, [phase, videoFailed, triggerSyncToHeader]);

  useEffect(() => {
    if (phase !== "playing" || videoFailed) return;
    const vid = videoRef.current;
    if (!vid) return;
    const playPromise = vid.play();
    if (playPromise && typeof playPromise.catch === "function") {
      playPromise.catch(() => {
        setVideoFailed(true);
      });
    }
  }, [phase, videoFailed]);

  if (phase === "hidden") return null;

  const startSize = isMobileView ? 108 : 148;
  const vw = typeof window !== "undefined" ? window.innerWidth : 390;
  const vh = typeof window !== "undefined" ? window.innerHeight : 844;
  const dx = targetRect ? targetRect.x - vw / 2 : 0;
  const dy = targetRect ? targetRect.y - vh / 2 : -vh / 2 + 40;
  const scaleToHeader = targetRect ? targetRect.size / startSize : 0.3;
  const roundedPct = Math.round(introPct);

  return (
    <AnimatePresence>
      <motion.div
        key="intro-splash"
        initial={{ opacity: 1 }}
        animate={{ opacity: phase === "syncing" ? 0 : 1 }}
        transition={{ duration: 0.65, ease: [0.22, 1, 0.36, 1] }}
        className="fixed inset-0 z-[100] bg-[#030408] overflow-hidden select-none"
      >
        {/* Phase 1: Full-Screen Frameless Ultra-Crisp Intro (PC 1080p / Mobile 9:16 Retina) */}
        {phase === "playing" && (
          <div className="relative w-full h-full flex items-center justify-center">
            {!videoFailed ? (
              <video
                ref={videoRef}
                src={isMobileView ? "/intro-mobile.mp4" : "/intro.mp4"}
                autoPlay
                muted
                playsInline
                preload="auto"
                onEnded={triggerSyncToHeader}
                onError={() => setVideoFailed(true)}
                className="fixed inset-0 w-full h-full object-cover [image-rendering:high-quality]"
              />
            ) : (
              /* Fallback Orbital Logo Intro (referencias.png Panel 1) */
              <div className="relative flex flex-col items-center justify-center w-full h-full">
                <div className="relative flex items-center justify-center w-44 h-44 sm:w-56 sm:h-56">
                  <div className="absolute inset-0 rounded-full border-2 border-cyan-400/40 border-t-violet-500 animate-spin" />
                  <div className="absolute inset-3 rounded-full border border-violet-400/30 border-b-cyan-400 animate-[spin_2.4s_linear_infinite_reverse]" />
                  <img
                    src="/logo-mark.png"
                    alt="vVideosdownloaderPro"
                    className="w-28 h-28 sm:w-36 sm:h-36 object-contain drop-shadow-[0_0_28px_rgba(56,189,248,0.75)]"
                  />
                </div>
              </div>
            )}

            {/* Synchronized Bottom HUD: Welcome Pill + Live Plasma Progress Bar & % Counter */}
            <motion.div
              initial={{ opacity: 0, y: 14 }}
              animate={{ opacity: 1, y: 0 }}
              transition={{ delay: 0.25, duration: 0.45 }}
              className="fixed bottom-[max(1.75rem,env(safe-area-inset-bottom))] sm:bottom-9 left-1/2 -translate-x-1/2 z-20 w-[86vw] max-w-[340px] sm:max-w-[420px] flex flex-col items-center gap-3 pointer-events-none"
            >
              {/* Welcome Badge */}
              <div className="px-5 py-1.5 rounded-2xl bg-[#070913]/60 backdrop-blur-md border border-cyan-400/30 shadow-[0_0_24px_rgba(56,189,248,0.22)] text-center">
                <div className="text-[11px] sm:text-xs font-black tracking-[0.22em] uppercase text-white">
                  ¡BIENVENIDO!
                </div>
                <div className="text-[9px] tracking-[0.26em] uppercase text-cyan-300/80">
                  WELCOME • 4K ENGINE
                </div>
              </div>

              {/* Synchronized Plasma Progress Bar + Live % Counter */}
              <div className="w-full space-y-1.5">
                <div className="flex items-center justify-between px-1 text-[10px] sm:text-[11px] font-semibold">
                  <span className="text-cyan-200/85 truncate">{getIntroStatusLabel(roundedPct)}</span>
                  <span className="font-mono font-black text-cyan-300 tabular-nums ml-2">
                    {roundedPct}%
                  </span>
                </div>

                <div className="relative w-full h-2.5 sm:h-3 rounded-full bg-[#090D18]/80 backdrop-blur-md border border-cyan-400/35 overflow-hidden p-[2px] shadow-[0_0_22px_rgba(56,189,248,0.28)]">
                  <div
                    className="relative h-full rounded-full plasma-progress overflow-hidden transition-[width] duration-75 ease-linear"
                    style={{ width: `${Math.max(3, introPct)}%` }}
                  >
                    <svg
                      className="absolute inset-0 w-full h-full opacity-75"
                      preserveAspectRatio="none"
                      viewBox="0 0 200 12"
                    >
                      <path
                        d="M0 6 Q 25 1, 50 6 T 100 6 T 150 6 T 200 6"
                        fill="none"
                        stroke="rgba(255,255,255,0.9)"
                        strokeWidth="1.4"
                      />
                    </svg>
                  </div>
                </div>
              </div>
            </motion.div>

            {/* Discreet Semi-Transparent Skip Button (top-right, safe-area aware) */}
            <button
              type="button"
              onClick={triggerSyncToHeader}
              aria-label="Saltar intro"
              className="fixed right-4 sm:right-6 top-[max(1rem,env(safe-area-inset-top))] z-30 inline-flex items-center gap-1.5 px-3.5 py-2 rounded-full bg-white/[0.08] hover:bg-white/[0.18] active:bg-white/[0.25] backdrop-blur-md border border-white/15 text-white/75 hover:text-white text-[11px] sm:text-xs font-semibold tracking-wide transition active:scale-95"
            >
              <span>Saltar</span>
              <SkipForward className="w-3.5 h-3.5 text-cyan-300/90" />
            </button>
          </div>
        )}

        {/* Phase 2: Synchronized Logo Morph flying into the exact Navbar header logo slot */}
        {phase === "syncing" && (
          <motion.div
            initial={{ x: 0, y: 0, scale: 1, opacity: 1, rotate: -6 }}
            animate={{ x: dx, y: dy, scale: scaleToHeader, opacity: 0.95, rotate: 0 }}
            transition={{ duration: 0.62, ease: [0.22, 1, 0.36, 1] }}
            style={{ width: startSize, height: startSize }}
            className="fixed left-1/2 top-1/2 -ml-[54px] -mt-[54px] sm:-ml-[74px] sm:-mt-[74px] z-[110] pointer-events-none flex items-center justify-center"
          >
            <div className="absolute inset-0 rounded-full bg-cyan-400/35 blur-2xl animate-pulse" />
            <img
              src="/logo-mark.png"
              alt="vVideosdownloaderPro"
              className="relative w-full h-full object-contain drop-shadow-[0_0_28px_rgba(56,189,248,0.85)] brightness-110 contrast-110"
            />
          </motion.div>
        )}
      </motion.div>
    </AnimatePresence>
  );
}
