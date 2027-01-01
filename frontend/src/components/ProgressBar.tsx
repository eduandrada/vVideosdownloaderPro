"use client";

import React, { useState } from "react";
import { motion } from "framer-motion";
import { 
  Download, 
  CheckCircle2, 
  AlertCircle, 
  Cpu, 
  Clock, 
  Zap, 
  RotateCcw,
  FileCheck,
  Share2
} from "lucide-react";
import { TaskProgress } from "@/types/media";
import { getApiUrl } from "@/lib/api";
import { playClickSound } from "@/lib/sounds";

interface ProgressBarProps {
  progressData: TaskProgress | null;
  downloadError: string | null;
  onReset: () => void;
  onCancel?: () => void;
}

export function ProgressBar({ progressData, downloadError, onReset, onCancel }: ProgressBarProps) {
  const [busyAction, setBusyAction] = useState(false);

  if (!progressData && !downloadError) return null;

  const fileDownloadUrl = progressData?.id ? getApiUrl(`/api/file/${progressData.id}`) : "";
  const rawFilename = progressData?.filename || "video.mp4";
  const brandedFilename = rawFilename.toLowerCase().startsWith("vvideosdownloader-")
    ? rawFilename
    : `vVideosdownloader-${rawFilename}`;

  const triggerDirectDownload = () => {
    const a = document.createElement("a");
    a.href = fileDownloadUrl;
    a.download = brandedFilename;
    a.target = "_blank";
    a.rel = "noopener noreferrer";
    document.body.appendChild(a);
    a.click();
    document.body.removeChild(a);
  };

  /** Unified smart button: shares natively on iPhone/Android (Fotos / WhatsApp / Archivos) or downloads directly on PC. */
  const handleUnifiedDownloadOrShare = async () => {
    if (!fileDownloadUrl) return;
    playClickSound();
    const isMobile = typeof navigator !== "undefined" && /iPhone|iPad|iPod|Android/i.test(navigator.userAgent);
    const sizeBytes = progressData?.file_size || 0;
    const canTryNativeShare = isMobile && typeof navigator !== "undefined" && "share" in navigator && sizeBytes > 0 && sizeBytes <= 45 * 1024 * 1024;

    if (!canTryNativeShare) {
      triggerDirectDownload();
      return;
    }

    setBusyAction(true);
    try {
      const resp = await fetch(fileDownloadUrl);
      const blob = await resp.blob();
      const file = new File([blob], brandedFilename, { type: blob.type || "video/mp4" });
      if (navigator.canShare && navigator.canShare({ files: [file] })) {
        await navigator.share({ files: [file], title: brandedFilename });
      } else {
        triggerDirectDownload();
      }
    } catch {
      // Fallback to direct download if user cancels share sheet or browser blocks blob share
      triggerDirectDownload();
    } finally {
      setBusyAction(false);
    }
  };

  const status = progressData?.status || (downloadError ? "failed" : "queued");
  const progressPct = progressData?.progress ?? 0;
  const isCompleted = status === "completed";
  const isFailed = status === "failed" || status === "cancelled" || status === "not_found" || !!downloadError;

  // Transactional v4.0.0 step indicators
  const steps = [
    { id: "downloading", label: "Descargando" },
    { id: "converting", label: "Unión / FFmpeg" },
    { id: "validating", label: "Validando FFprobe" },
    { id: "completed", label: "Verificado" }
  ];

  const getStepIndex = () => {
    switch (status) {
      case "queued":
      case "received":
      case "analyzing":
      case "analyzing_format":
      case "downloading":
        return 0;
      case "merging":
      case "transcoding":
      case "converting":
        return 1;
      case "validating":
        return 2;
      case "completed":
        return 3;
      default:
        return 0;
    }
  };

  const currentStepIdx = getStepIndex();

  return (
    <motion.div
      id="progress-tracker"
      initial={{ opacity: 0, y: 12, scale: 0.99 }}
      animate={{ opacity: 1, y: 0, scale: 1 }}
      transition={{ duration: 0.25, ease: "easeOut" }}
      className="w-full max-w-4xl mx-auto mt-6 glass-panel-glow rounded-3xl p-6 sm:p-8 relative overflow-hidden scroll-mt-24"
    >
      {/* Top Header */}
      <div className="flex flex-col sm:flex-row items-start sm:items-center justify-between gap-4 mb-6">
        <div className="flex items-center gap-3.5">
          {isCompleted ? (
            /* referencias.png Panel 4: Radiating emerald check badge */
            <motion.div
              initial={{ scale: 0.65, rotate: -10 }}
              animate={{ scale: 1, rotate: 0 }}
              transition={{ type: "spring", stiffness: 280, damping: 16 }}
              className="relative p-3 rounded-2xl bg-gradient-to-br from-emerald-500/25 to-teal-400/20 text-emerald-300 border border-emerald-400/45 shadow-[0_0_24px_rgba(16,185,129,0.4)]"
            >
              <span className="pointer-events-none absolute -inset-1 rounded-2xl border border-emerald-400/35 animate-ping opacity-30" />
              <CheckCircle2 className="relative w-7 h-7 text-emerald-300" />
            </motion.div>
          ) : (
            <div className={`p-3 rounded-2xl ${
              isFailed 
                ? "bg-red-500/10 text-red-400 border border-red-500/20"
                : "bg-violet-500/10 text-violet-400 border border-violet-500/20 animate-pulse"
            }`}>
              {isFailed ? (
                <AlertCircle className="w-6 h-6" />
              ) : status === "transcoding" ? (
                <Cpu className="w-6 h-6 animate-spin" />
              ) : (
                <Download className="w-6 h-6 animate-bounce" />
              )}
            </div>
          )}
          <div>
            <div className="flex flex-wrap items-center gap-2">
              <h3 className={`text-lg font-extrabold tracking-wide ${isCompleted ? "text-emerald-300" : "text-white"}`}>
                {isCompleted ? "¡DESCARGA COMPLETADA!" : isFailed ? "Error en el Procesamiento" : "Procesando Multimedia..."}
              </h3>
              {isCompleted && (
                <span className="inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full bg-emerald-500/20 border border-emerald-400/40 text-emerald-200 text-[10px] font-bold uppercase tracking-wider">
                  ✓ ¡Listo para ver!
                </span>
              )}
            </div>
            <p className="text-xs sm:text-sm text-gray-400 mt-0.5">
              {progressData?.message || (downloadError ? downloadError : "Inicializando clúster de conversión...")}
            </p>
          </div>
        </div>

        {/* Live Circular Ring + Percentage Badge + Cancel Button (referencias.png Panel 3) */}
        {!isFailed && (
          <div className="flex items-center gap-2.5">
            <div className="flex items-center gap-2 px-3.5 py-1.5 rounded-full bg-white/[0.06] border border-white/12 text-sm font-bold text-cyan-300">
              <svg className="w-5 h-5 -rotate-90" viewBox="0 0 24 24">
                <circle cx="12" cy="12" r="9" fill="none" stroke="rgba(255,255,255,0.12)" strokeWidth="2.5" />
                <circle
                  cx="12"
                  cy="12"
                  r="9"
                  fill="none"
                  stroke={isCompleted ? "#34d399" : "#38bdf8"}
                  strokeWidth="2.5"
                  strokeLinecap="round"
                  strokeDasharray={56.55}
                  strokeDashoffset={56.55 - (56.55 * Math.min(100, Math.max(0, progressPct))) / 100}
                />
              </svg>
              <span className={isCompleted ? "text-emerald-300" : "text-cyan-300"}>{Math.round(progressPct)}%</span>
            </div>
            {!isCompleted && onCancel && (
              <button
                type="button"
                onClick={onCancel}
                className="px-3 py-1.5 rounded-full bg-red-500/10 hover:bg-red-500/20 border border-red-500/30 text-xs font-semibold text-red-300 transition"
              >
                Cancelar
              </button>
            )}
          </div>
        )}
      </div>

      {/* Progress Bar Track (referencias.png Panel 3: luminous plasma wave) */}
      <div className="relative w-full h-4 bg-black/50 rounded-full overflow-hidden p-0.5 border border-white/10 mb-6 shadow-inner">
        <div
          className={`h-full rounded-full transition-all duration-300 ${
            isCompleted
              ? "bg-gradient-to-r from-emerald-500 via-teal-400 to-emerald-300 shadow-[0_0_20px_rgba(16,185,129,0.6)]"
              : isFailed
              ? "bg-red-500"
              : "plasma-progress shadow-[0_0_18px_rgba(56,189,248,0.55)]"
          }`}
          style={{ width: `${Math.min(100, Math.max(isFailed ? 100 : 4, progressPct))}%` }}
        />
      </div>

      {/* Step Dots & Labels */}
      <div className="grid grid-cols-2 sm:grid-cols-4 gap-2 mb-6">
        {steps.map((st, i) => {
          const isPassed = currentStepIdx >= i && !isFailed;
          const isCurrent = currentStepIdx === i && !isCompleted && !isFailed;

          return (
            <div 
              key={st.id} 
              className={`flex items-center gap-2 p-2 rounded-xl text-xs font-medium border transition-all ${
                isPassed 
                  ? "bg-white/[0.04] border-white/10 text-gray-200" 
                  : "bg-transparent border-transparent text-gray-600"
              }`}
            >
              <div className={`w-2 h-2 rounded-full ${
                isPassed 
                  ? "bg-cyan-400 shadow-sm shadow-cyan-400" 
                  : isCurrent 
                  ? "bg-violet-400 animate-ping" 
                  : "bg-gray-700"
              }`} />
              <span className="truncate">{st.label}</span>
            </div>
          );
        })}
      </div>

      {/* Speed & ETA stats */}
      {(progressData?.speed || progressData?.eta) && !isCompleted && !isFailed && (
        <div className="flex flex-wrap items-center gap-4 text-xs text-gray-400 mb-6 bg-white/[0.02] p-3 rounded-xl border border-white/5">
          {progressData.speed && (
            <div className="flex items-center gap-1.5">
              <Zap className="w-3.5 h-3.5 text-yellow-400" />
              <span>Velocidad: <strong className="text-gray-200">{progressData.speed}</strong></span>
            </div>
          )}
          {progressData.eta && (
            <div className="flex items-center gap-1.5">
              <Clock className="w-3.5 h-3.5 text-cyan-400" />
              <span>Tiempo Estimado: <strong className="text-gray-200">{progressData.eta}</strong></span>
            </div>
          )}
        </div>
      )}

      {/* Completed State Actions + FFprobe Verification Summary */}
      {isCompleted && (
        <div className="space-y-3 p-4 rounded-2xl bg-emerald-500/[0.06] border border-emerald-500/20 overflow-hidden">
          <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
            <div className="flex items-start sm:items-center gap-2.5 text-xs sm:text-sm text-emerald-300 min-w-0 w-full sm:flex-1">
              <FileCheck className="w-5 h-5 text-emerald-400 flex-shrink-0 mt-0.5 sm:mt-0" />
              <div className="min-w-0 flex-1">
                <p className="font-medium truncate">
                  {progressData?.filename || "Archivo descargado"}
                </p>
                {progressData?.file_size ? (
                  <p className="text-gray-400 text-[11px] mt-0.5">
                    Tamaño real: {(progressData.file_size / (1024 * 1024)).toFixed(2)} MB
                  </p>
                ) : null}
              </div>
            </div>

            <div className="flex items-center gap-2 w-full sm:w-auto">
              <button
                type="button"
                disabled={busyAction}
                onClick={handleUnifiedDownloadOrShare}
                className="flex-1 sm:flex-none flex items-center justify-center gap-2 px-5 py-3 sm:py-2.5 rounded-2xl bg-gradient-to-r from-emerald-500 via-teal-400 to-cyan-400 hover:brightness-110 text-[#031510] text-xs sm:text-sm font-extrabold tracking-tight shadow-lg shadow-emerald-500/25 transition active:scale-95 min-h-[46px] disabled:opacity-60"
              >
                {busyAction ? (
                  <span>Preparando archivo...</span>
                ) : (
                  <>
                    <Download className="w-4 h-4" />
                    <Share2 className="w-3.5 h-3.5 opacity-80" />
                    <span>Descargar / Compartir</span>
                  </>
                )}
              </button>
              <button
                type="button"
                onClick={() => {
                  playClickSound();
                  onReset();
                }}
                className="p-3 sm:p-2.5 rounded-2xl bg-white/5 hover:bg-white/10 border border-white/10 text-gray-300 hover:text-white transition min-h-[46px]"
                title="Procesar otro enlace"
              >
                <RotateCcw className="w-4 h-4" />
              </button>
            </div>
          </div>

          {progressData?.validation && (
            <div className="flex flex-wrap items-center gap-2 pt-2 border-t border-emerald-500/15 text-[11px] text-gray-300">
              <span className="px-2 py-0.5 rounded-md bg-emerald-500/15 text-emerald-300 font-semibold">
                ✓ Integridad verificada ({progressData.validation.probe_tool})
              </span>
              {progressData.validation.width && progressData.validation.height && (
                <span>{progressData.validation.width}×{progressData.validation.height}</span>
              )}
              {progressData.validation.vcodec && (
                <span>Video: <code className="text-cyan-300">{progressData.validation.vcodec}</code></span>
              )}
              {progressData.validation.acodec && (
                <span>Audio: <code className="text-cyan-300">{progressData.validation.acodec}</code></span>
              )}
              {progressData.validation.duration > 0 && (
                <span>Duración: {progressData.validation.duration}s</span>
              )}
              {progressData.sha256 && (
                <span className="text-gray-400 font-mono">SHA-256: {progressData.sha256.slice(0, 12)}…</span>
              )}
            </div>
          )}
        </div>
      )}

      {/* Failed State Action */}
      {isFailed && (
        <div className="flex items-center justify-between gap-4 p-4 rounded-2xl bg-red-500/[0.06] border border-red-500/20">
          <p className="text-xs text-red-300">
            {downloadError || progressData?.error || "La descarga no pudo completarse. Comprueba el enlace o sube un archivo cookies.txt."}
          </p>
          <button
            type="button"
            onClick={onReset}
            className="flex items-center gap-1.5 px-4 py-2 rounded-xl bg-red-500/20 hover:bg-red-500/30 text-red-200 text-xs font-semibold border border-red-500/30 transition"
          >
            <RotateCcw className="w-3.5 h-3.5" />
            <span>Reintentar</span>
          </button>
        </div>
      )}
    </motion.div>
  );
}
