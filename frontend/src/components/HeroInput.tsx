"use client";

import React, { useState, useRef } from "react";
import { motion, AnimatePresence } from "framer-motion";
import {
  ClipboardPaste,
  Sparkles,
  ArrowRight,
  Loader2,
  CheckCircle2,
  X,
  Link2
} from "lucide-react";
import {
  YoutubeIcon,
  InstagramIcon,
  TikTokIcon,
  TwitterXIcon,
  FacebookIcon,
  PinterestIcon
} from "@/components/BrandIcons";
import { PlatformInfo } from "@/types/media";
import { sanitizeMediaUrl } from "@/lib/url";
import { playClickSound, playPasteSound } from "@/lib/sounds";

interface HeroInputProps {
  url: string;
  setUrl: (url: string) => void;
  detectedPlatform: PlatformInfo | null;
  isAnalyzing: boolean;
  onAnalyze: (targetUrl?: string) => void;
  onPaste: () => Promise<string | null>;
  autoPasteNotification?: string | null;
}

/** Extracts the first http(s) URL from shared mobile text like "Mira este reel https://..." */
function extractFirstUrl(raw: string): string | null {
  const match = (raw || "").match(/https?:\/\/[^\s"'<>]+/i);
  return match ? match[0].trim() : null;
}

export function HeroInput({
  url,
  setUrl,
  detectedPlatform,
  isAnalyzing,
  onAnalyze,
  onPaste,
  autoPasteNotification
}: HeroInputProps) {
  const [copiedSuccess, setCopiedSuccess] = useState(false);
  const [mobilePasteHint, setMobilePasteHint] = useState(false);
  const [isFocused, setIsFocused] = useState(false);
  const inputRef = useRef<HTMLInputElement | null>(null);

  const handleKeyDown = (e: React.KeyboardEvent<HTMLInputElement>) => {
    if (e.key === "Enter" && url.trim()) {
      playClickSound();
      onAnalyze();
    }
  };

  const handleInputChange = (val: string) => {
    setMobilePasteHint(false);
    // If user pasted text via iOS/Android native menu containing a URL, clean it automatically
    const extracted = extractFirstUrl(val);
    if (extracted && val.length > extracted.length + 3) {
      const cleanUrl = sanitizeMediaUrl(extracted);
      setUrl(cleanUrl);
      playPasteSound();
      return;
    }
    setUrl(val);
  };

  const handleNativePaste = (e: React.ClipboardEvent<HTMLInputElement>) => {
    const raw = e.clipboardData.getData("text").trim();
    const extracted = extractFirstUrl(raw);
    if (extracted) {
      e.preventDefault();
      const cleanUrl = sanitizeMediaUrl(extracted);
      setUrl(cleanUrl);
      setMobilePasteHint(false);
      setCopiedSuccess(true);
      playPasteSound();
      setTimeout(() => setCopiedSuccess(false), 2200);
      onAnalyze(cleanUrl);
    }
  };

  const handleSmartPaste = async () => {
    playClickSound();
    const pasted = await onPaste();
    if (pasted) {
      setMobilePasteHint(false);
      setCopiedSuccess(true);
      playPasteSound();
      setTimeout(() => setCopiedSuccess(false), 2200);
    } else {
      // iOS Safari / Android WebView often blocks navigator.clipboard.readText() outside native paste menu.
      // Focus the input immediately and display a clear 1-tap hint so mobile users never get stuck.
      setMobilePasteHint(true);
      if (inputRef.current) {
        inputRef.current.focus();
        inputRef.current.select();
      }
      setTimeout(() => setMobilePasteHint(false), 5500);
    }
  };

  const getPlatformIcon = (id?: string) => {
    switch (id) {
      case "youtube":
        return <YoutubeIcon className="w-5 h-5 text-red-500 animate-pulse" />;
      case "instagram":
        return <InstagramIcon className="w-5 h-5 text-pink-500 animate-pulse" />;
      case "tiktok":
        return <TikTokIcon className="w-5 h-5 text-cyan-400 animate-pulse" />;
      case "twitter":
        return <TwitterXIcon className="w-4 h-4 text-sky-400 animate-pulse" />;
      case "facebook":
        return <FacebookIcon className="w-5 h-5 text-blue-500 animate-pulse" />;
      case "pinterest":
        return <PinterestIcon className="w-5 h-5 text-rose-500 animate-pulse" />;
      default:
        return <Sparkles className="w-5 h-5 text-violet-400" />;
    }
  };

  const exampleLinks = [
    { label: "YouTube 4K / Music", url: "https://www.youtube.com/watch?v=dQw4w9WgXcQ" },
    { label: "Instagram Reel", url: "https://www.instagram.com/reel/example" },
    { label: "TikTok Clip", url: "https://www.tiktok.com/@example/video/123456" },
    { label: "X / Twitter", url: "https://x.com/SpaceX/status/12345" }
  ];

  return (
    <div className="w-full max-w-4xl mx-auto flex flex-col items-center">
      {/* Auto Paste Toast Banner (referencias.png Panel 2: "Enlace Detectado ✓") */}
      <AnimatePresence>
        {(autoPasteNotification || copiedSuccess) && (
          <motion.div
            initial={{ opacity: 0, y: -10, scale: 0.96 }}
            animate={{ opacity: 1, y: 0, scale: 1 }}
            exit={{ opacity: 0, y: -8, scale: 0.96 }}
            transition={{ duration: 0.25 }}
            className="mb-3.5 w-full max-w-xl"
          >
            <div className="flex items-center justify-between gap-3 px-4 py-2.5 rounded-2xl bg-gradient-to-r from-violet-600/30 via-indigo-600/30 to-cyan-500/30 border border-cyan-400/45 text-violet-100 text-xs shadow-xl shadow-violet-950/40">
              <div className="flex items-center gap-2.5 overflow-hidden">
                <span className="relative flex h-2.5 w-2.5 flex-shrink-0">
                  <span className="animate-ping absolute inline-flex h-full w-full rounded-full bg-emerald-400 opacity-75"></span>
                  <span className="relative inline-flex rounded-full h-2.5 w-2.5 bg-emerald-400"></span>
                </span>
                <div className="truncate">
                  <span className="font-bold text-white tracking-wide flex items-center gap-1.5">
                    <Link2 className="w-3.5 h-3.5 text-cyan-300" />
                    <span>Enlace Detectado ✓</span>
                  </span>
                  {autoPasteNotification && (
                    <span className="text-gray-300 font-mono text-[11px] truncate block max-w-sm">
                      {autoPasteNotification}
                    </span>
                  )}
                </div>
              </div>
              <div className="flex items-center gap-1.5 px-2.5 py-1 rounded-lg bg-emerald-500/20 text-emerald-300 font-semibold text-[10px] tracking-wider uppercase flex-shrink-0 border border-emerald-400/30">
                <CheckCircle2 className="w-3 h-3 text-emerald-300" />
                <span>Listo</span>
              </div>
            </div>
          </motion.div>
        )}
      </AnimatePresence>

      {/* Search Input Container (referencias.png Panel 2: dashed luminous frame when active/pasting) */}
      <div className="relative w-full group">
        {/* Ambient Gradient Glow Background (desktop only for 0-lag mobile) */}
        <div
          className="hidden sm:block absolute -inset-1 rounded-3xl bg-gradient-to-r from-violet-600 via-indigo-600 to-cyan-500 opacity-25 blur-xl group-hover:opacity-50 transition duration-500"
        />

        <div
          className={`relative flex flex-col sm:flex-row items-stretch sm:items-center glass-panel-glow rounded-3xl p-2 sm:p-2.5 transition-all duration-300 gap-2 sm:gap-1.5 shadow-2xl border-2 border-dashed ${
            isFocused || mobilePasteHint || copiedSuccess || Boolean(detectedPlatform)
              ? "border-cyan-400/75 paste-glow-active"
              : "border-indigo-400/35 hover:border-cyan-400/55"
          }`}
        >
          {/* Main Input Row */}
          <div className="flex items-center flex-1 min-w-0">
            {/* Platform Icon or Link2 Badge (referencias.png Panel 2) */}
            <div className="flex items-center pl-2 sm:pl-3 pr-1 py-1 text-gray-400 flex-shrink-0">
              {detectedPlatform ? (
                <div className="flex items-center gap-1.5 px-2.5 py-1 rounded-xl bg-white/5 border border-white/10 text-xs font-semibold tracking-wide">
                  {getPlatformIcon(detectedPlatform.id)}
                  <span className="text-xs font-semibold hidden sm:inline" style={{ color: detectedPlatform.hex_color }}>
                    {detectedPlatform.name}
                  </span>
                </div>
              ) : (
                <div className="w-8 h-8 rounded-xl bg-indigo-500/15 border border-indigo-400/30 flex items-center justify-center text-cyan-300">
                  <Link2 className="w-4 h-4" />
                </div>
              )}
            </div>

            {/* Input Element with 16px font to prevent iOS/Android zoom */}
            <input
              ref={inputRef}
              id="hero-url-input"
              type="text"
              inputMode="url"
              autoCapitalize="none"
              autoCorrect="off"
              spellCheck="false"
              value={url}
              onFocus={() => setIsFocused(true)}
              onBlur={() => setIsFocused(false)}
              onChange={(e) => handleInputChange(e.target.value)}
              onKeyDown={handleKeyDown}
              onPaste={handleNativePaste}
              placeholder="Pega el enlace de video o audio..."
              className="w-full min-w-0 bg-transparent border-none text-white placeholder-gray-500 font-normal px-2.5 py-3 focus:outline-none focus:ring-0 selection:bg-violet-500 selection:text-white"
              style={{ fontSize: "16px" }}
            />

            {/* Clear Button */}
            {url && (
              <button
                type="button"
                onClick={() => {
                  playClickSound();
                  setUrl("");
                }}
                className="p-2 rounded-xl text-gray-400 hover:text-white hover:bg-white/10 transition flex-shrink-0"
                title="Borrar enlace"
              >
                <X className="w-4 h-4" />
              </button>
            )}

            {/* Smart Paste Button (referencias.png Panel 2: glowing PEGAR ENLACE pill) */}
            <button
              type="button"
              onClick={handleSmartPaste}
              className={`relative flex items-center gap-1.5 px-3.5 py-2.5 rounded-xl border text-xs font-extrabold tracking-wide transition active:scale-95 flex-shrink-0 min-h-[42px] ${
                copiedSuccess
                  ? "bg-emerald-500/20 border-emerald-400/60 text-emerald-300 shadow-[0_0_18px_rgba(16,185,129,0.35)]"
                  : "bg-gradient-to-r from-violet-600/35 via-indigo-500/35 to-cyan-500/30 hover:from-violet-600/55 hover:to-cyan-500/45 border-cyan-400/45 text-white shadow-[0_0_16px_rgba(99,102,241,0.3)]"
              }`}
              title="Pegar enlace desde el portapapeles"
            >
              {copiedSuccess ? (
                <>
                  <CheckCircle2 className="w-4 h-4 text-emerald-400" />
                  <span>Detectado ✓</span>
                </>
              ) : (
                <>
                  <ClipboardPaste className="w-4 h-4 text-cyan-300" />
                  <span className="hidden xs:inline sm:inline">Pegar</span>
                </>
              )}
            </button>
          </div>

          {/* Action Button: Full width on mobile for thumb, inline on desktop */}
          <button
            type="button"
            disabled={isAnalyzing || !url.trim()}
            onClick={() => {
              playClickSound();
              onAnalyze();
            }}
            className="flex items-center justify-center gap-2 w-full sm:w-auto px-6 py-3.5 sm:py-3 rounded-2xl bg-gradient-to-r from-violet-600 via-indigo-600 to-cyan-500 hover:from-violet-500 hover:to-cyan-400 disabled:opacity-40 disabled:cursor-not-allowed text-white font-bold text-sm tracking-wide shadow-lg shadow-violet-600/30 active:scale-[0.98] transition-all min-h-[48px] flex-shrink-0"
          >
            {isAnalyzing ? (
              <>
                <Loader2 className="w-4 h-4 animate-spin text-white" />
                <span>Analizando...</span>
              </>
            ) : (
              <>
                <span>Extraer</span>
                <ArrowRight className="w-4 h-4" />
              </>
            )}
          </button>
        </div>
      </div>

      {/* Mobile iOS/Android Native Paste Helper (shown only if browser blocked Clipboard API) */}
      <AnimatePresence>
        {mobilePasteHint && (
          <motion.div
            initial={{ opacity: 0, y: -6 }}
            animate={{ opacity: 1, y: 0 }}
            exit={{ opacity: 0, y: -6 }}
            className="mt-2.5 w-full max-w-xl px-3.5 py-2.5 rounded-2xl bg-cyan-500/12 border border-cyan-400/35 text-[11px] sm:text-xs text-cyan-200 text-center font-medium"
          >
            📱 Tu navegador protege el portapapeles: <strong>toca y mantén presionado</strong> el campo de arriba y elige <strong>&quot;Pegar&quot;</strong> (se extraerá automáticamente).
          </motion.div>
        )}
      </AnimatePresence>

      {/* Extracting Animation Card (referencias.png Panel 3: "Analizando Video... Procesando") */}
      <AnimatePresence>
        {isAnalyzing && (
          <motion.div
            initial={{ opacity: 0, y: 8, scale: 0.98 }}
            animate={{ opacity: 1, y: 0, scale: 1 }}
            exit={{ opacity: 0, y: -6, scale: 0.98 }}
            transition={{ duration: 0.25 }}
            className="mt-5 w-full max-w-xl glass-panel-glow rounded-2xl p-4 sm:p-5 border border-cyan-400/30 shadow-xl"
          >
            <div className="flex items-center gap-4">
              {/* Dual orbital spinner */}
              <div className="relative w-11 h-11 flex-shrink-0 flex items-center justify-center">
                <span className="absolute inset-0 rounded-full border-2 border-cyan-400/25 border-t-cyan-400 animate-spin" />
                <span className="absolute inset-1.5 rounded-full border-2 border-violet-400/25 border-b-violet-400 animate-[spin_1.4s_linear_infinite_reverse]" />
                <Sparkles className="w-4 h-4 text-cyan-300 animate-pulse" />
              </div>

              <div className="flex-1 min-w-0">
                <div className="flex items-center justify-between gap-2">
                  <p className="text-sm font-bold text-white tracking-wide">
                    Analizando Video...
                  </p>
                  <div className="flex items-center gap-1">
                    {[0, 1, 2, 3].map((i) => (
                      <motion.span
                        key={i}
                        animate={{ opacity: [0.3, 1, 0.3], scale: [0.85, 1.2, 0.85] }}
                        transition={{ duration: 1.1, repeat: Infinity, delay: i * 0.16 }}
                        className="w-1.5 h-1.5 rounded-full bg-gradient-to-r from-violet-400 to-cyan-300"
                      />
                    ))}
                  </div>
                </div>
                <p className="text-[11px] text-cyan-200/80 mt-0.5">
                  Detectando resoluciones reales, códecs H.264/AAC y pistas de audio…
                </p>
                {/* Animated plasma scanline */}
                <div className="mt-2.5 w-full h-1.5 rounded-full bg-black/50 overflow-hidden">
                  <div className="h-full w-2/3 rounded-full plasma-progress animate-pulse" />
                </div>
              </div>
            </div>
          </motion.div>
        )}
      </AnimatePresence>

      {/* Auto-detect info pill */}
      <div className="flex items-center justify-center gap-2 mt-3 text-[11px] text-gray-400 font-medium px-2 text-center">
        <span className="relative flex h-2 w-2 flex-shrink-0">
          <span className="animate-ping absolute inline-flex h-full w-full rounded-full bg-emerald-400 opacity-75"></span>
          <span className="relative inline-flex rounded-full h-2 w-2 bg-emerald-500"></span>
        </span>
        <span>Detección inteligente activa:</span>
        <span className="text-cyan-400 font-semibold">Copia cualquier enlace y pulsa &quot;Pegar&quot;</span>
      </div>

      {/* Quick Example Suggestions */}
      <div className="w-full flex flex-wrap items-center justify-center gap-1.5 sm:gap-2 mt-3 px-2">
        <span className="text-xs text-gray-500 font-medium mr-1">Probar con:</span>
        {exampleLinks.map((ex, idx) => (
          <button
            key={idx}
            type="button"
            onClick={() => {
              playClickSound();
              setUrl(ex.url);
              onAnalyze(ex.url);
            }}
            className="text-[11px] sm:text-xs px-2.5 py-1.5 rounded-xl bg-white/[0.04] hover:bg-white/[0.09] active:bg-white/15 border border-white/5 text-gray-300 hover:text-cyan-300 transition active:scale-95"
          >
            {ex.label}
          </button>
        ))}
      </div>
    </div>
  );
}
