"use client";

import React, { useEffect, useRef, useState, useCallback } from "react";
import { motion, AnimatePresence } from "framer-motion";
import { Sparkles, SkipForward } from "lucide-react";

interface IntroSplashProps {
  onLogoLanded: () => void;
}

const SESSION_KEY = "vvideo_intro_seen_v7";

export function IntroSplash({ onLogoLanded }: IntroSplashProps) {
  const [phase, setPhase] = useState<"hidden" | "playing" | "syncing">("hidden");
  const [videoFailed, setVideoFailed] = useState(false);
  const [targetRect, setTargetRect] = useState<{ x: number; y: number; size: number } | null>(null);
  const videoRef = useRef<HTMLVideoElement | null>(null);
  const landedRef = useRef(false);

  const triggerSyncToHeader = useCallback(() => {
    if (landedRef.current) return;
    landedRef.current = true;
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
      const isMobile = typeof window !== "undefined" && window.innerWidth < 640;
      setTargetRect({
        x: isMobile ? 36 : 56,
        y: isMobile ? 36 : 44,
        size: isMobile ? 36 : 44,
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
    try {
      if (sessionStorage.getItem(SESSION_KEY) === "1") {
        onLogoLanded();
        return;
      }
    } catch {}

    // Show intro on first visit of the session
    const showTimer = window.setTimeout(() => {
      setPhase("playing");
    }, 0);

    // Safety ceiling so splash can never stall even if video codec/autoplay is blocked
    const safetyTimer = window.setTimeout(() => {
      triggerSyncToHeader();
    }, 10500);

    return () => {
      window.clearTimeout(showTimer);
      window.clearTimeout(safetyTimer);
    };
  }, [onLogoLanded, triggerSyncToHeader]);

  useEffect(() => {
    if (phase !== "playing") return;
    const vid = videoRef.current;
    if (!vid) return;
    const playPromise = vid.play();
    if (playPromise && typeof playPromise.catch === "function") {
      playPromise.catch(() => {
        // Autoplay blocked (e.g., iOS Low Power Mode): switch cleanly to animated logo fallback
        setVideoFailed(true);
        window.setTimeout(() => triggerSyncToHeader(), 2000);
      });
    }
  }, [phase, triggerSyncToHeader]);

  if (phase === "hidden") return null;

  const isMobile = typeof window !== "undefined" && window.innerWidth < 640;
  const startSize = isMobile ? 112 : 144;
  const vw = typeof window !== "undefined" ? window.innerWidth : 390;
  const vh = typeof window !== "undefined" ? window.innerHeight : 844;
  const dx = targetRect ? targetRect.x - vw / 2 : 0;
  const dy = targetRect ? targetRect.y - vh / 2 : -vh / 2 + 40;
  const scaleToHeader = targetRect ? targetRect.size / startSize : 0.3;

  return (
    <AnimatePresence>
      <motion.div
        key="intro-splash"
        initial={{ opacity: 1 }}
        animate={{ opacity: phase === "syncing" ? 0 : 1 }}
        transition={{ duration: 0.65, ease: [0.22, 1, 0.36, 1] }}
        className="fixed inset-0 z-[100] flex flex-col items-center justify-center bg-[#05060B] overflow-hidden select-none"
      >
        {/* Subtle orbital ambient glow */}
        <div className="pointer-events-none absolute inset-0 flex items-center justify-center">
          <div className="w-[320px] h-[320px] sm:w-[480px] sm:h-[480px] rounded-full bg-gradient-to-tr from-violet-600/25 via-indigo-500/15 to-cyan-400/25 blur-3xl animate-pulse" />
        </div>

        {/* Phase 1: Intro Video or Animated Logo Fallback */}
        {phase === "playing" && (
          <div className="relative z-10 flex flex-col items-center justify-center w-full px-5">
            {!videoFailed ? (
              <motion.div
                initial={{ opacity: 0, scale: 0.94 }}
                animate={{ opacity: 1, scale: 1 }}
                transition={{ duration: 0.45, ease: "easeOut" }}
                className="relative w-full max-w-[360px] sm:max-w-[540px] aspect-video rounded-3xl overflow-hidden border border-white/15 shadow-[0_0_60px_rgba(56,189,248,0.25)] bg-black"
              >
                <video
                  ref={videoRef}
                  src="/intro.mp4"
                  autoPlay
                  muted
                  playsInline
                  preload="auto"
                  onEnded={triggerSyncToHeader}
                  onError={() => {
                    setVideoFailed(true);
                    window.setTimeout(() => triggerSyncToHeader(), 1800);
                  }}
                  className="w-full h-full object-cover"
                />
                {/* Soft edge vignette */}
                <div className="pointer-events-none absolute inset-0 ring-1 ring-inset ring-white/15 rounded-3xl" />
              </motion.div>
            ) : (
              /* Fallback Orbital Logo Intro (matches referencias.png Panel 1) */
              <div className="relative flex flex-col items-center">
                <div className="relative flex items-center justify-center w-40 h-40 sm:w-48 sm:h-48">
                  <div className="absolute inset-0 rounded-full border-2 border-cyan-400/40 border-t-violet-500 animate-spin" />
                  <div className="absolute inset-3 rounded-full border border-violet-400/30 border-b-cyan-400 animate-[spin_2.4s_linear_infinite_reverse]" />
                  <img
                    src="/logo-mark.png"
                    alt="vVideosdownloaderPro"
                    className="w-28 h-28 sm:w-36 sm:h-36 object-contain drop-shadow-[0_0_24px_rgba(56,189,248,0.65)]"
                  />
                </div>
              </div>
            )}

            {/* Welcome Pill (referencias.png Panel 1) */}
            <motion.div
              initial={{ opacity: 0, y: 12 }}
              animate={{ opacity: 1, y: 0 }}
              transition={{ delay: 0.25, duration: 0.4 }}
              className="mt-6 flex flex-col items-center gap-3"
            >
              <div className="inline-flex items-center gap-2 px-5 py-2 rounded-2xl bg-gradient-to-r from-violet-600/30 via-indigo-600/30 to-cyan-500/30 border border-cyan-400/40 shadow-[0_0_24px_rgba(56,189,248,0.28)]">
                <Sparkles className="w-4 h-4 text-cyan-300 animate-pulse" />
                <span className="text-xs sm:text-sm font-black tracking-widest uppercase text-white">
                  ¡BIENVENIDO!
                </span>
              </div>

              <button
                type="button"
                onClick={triggerSyncToHeader}
                className="inline-flex items-center gap-1.5 px-4 py-2 rounded-xl bg-white/[0.06] hover:bg-white/[0.14] border border-white/15 text-xs font-semibold text-gray-300 hover:text-white transition active:scale-95"
              >
                <span>Saltar intro</span>
                <SkipForward className="w-3.5 h-3.5 text-cyan-300" />
              </button>
            </motion.div>
          </div>
        )}

        {/* Phase 2: Synchronized Logo Morph flying into the exact Navbar header logo slot */}
        {phase === "syncing" && (
          <motion.div
            initial={{ x: 0, y: 0, scale: 1, opacity: 1, rotate: -6 }}
            animate={{ x: dx, y: dy, scale: scaleToHeader, opacity: 0.95, rotate: 0 }}
            transition={{ duration: 0.62, ease: [0.22, 1, 0.36, 1] }}
            style={{ width: startSize, height: startSize }}
            className="fixed left-1/2 top-1/2 -ml-[56px] -mt-[56px] sm:-ml-[72px] sm:-mt-[72px] z-[110] pointer-events-none flex items-center justify-center"
          >
            <div className="absolute inset-0 rounded-full bg-cyan-400/30 blur-2xl animate-pulse" />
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
