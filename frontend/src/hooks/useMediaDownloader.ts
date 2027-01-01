"use client";

import { useState, useCallback, useEffect, useRef, useMemo } from "react";
import confetti from "canvas-confetti";
import { MediaMetadata, TaskProgress, DownloadOptions, PlatformInfo } from "@/types/media";
import { ApiError, apiFetch, getApiUrl } from "@/lib/api";
import { sanitizeMediaUrl } from "@/lib/url";
import { playErrorSound, playPasteSound, playReadySound, playSuccessSound } from "@/lib/sounds";

function extractUrlFromText(raw: string): string | null {
  const m = (raw || "").match(/https?:\/\/[^\s"'<>]+/i);
  return m ? m[0].trim() : null;
}

// Client-side quick platform detection regex
export function detectPlatformClient(url: string): PlatformInfo {
  const u = url.toLowerCase();
  if (u.includes("youtube.com") || u.includes("youtu.be")) {
    return { id: "youtube", name: "YouTube", badge_color: "bg-red-500/10 text-red-400 border-red-500/20", hex_color: "#EF4444" };
  }
  if (u.includes("instagram.com")) {
    return { id: "instagram", name: "Instagram", badge_color: "bg-pink-500/10 text-pink-400 border-pink-500/20", hex_color: "#EC4899" };
  }
  if (u.includes("tiktok.com")) {
    return { id: "tiktok", name: "TikTok", badge_color: "bg-cyan-500/10 text-cyan-300 border-cyan-500/20", hex_color: "#06B6D4" };
  }
  if (u.includes("twitter.com") || u.includes("x.com")) {
    return { id: "twitter", name: "X / Twitter", badge_color: "bg-sky-500/10 text-sky-400 border-sky-500/20", hex_color: "#38BDF8" };
  }
  if (u.includes("facebook.com") || u.includes("fb.watch")) {
    return { id: "facebook", name: "Facebook", badge_color: "bg-blue-600/10 text-blue-400 border-blue-500/20", hex_color: "#3B82F6" };
  }
  if (u.includes("pinterest.com") || u.includes("pin.it")) {
    return { id: "pinterest", name: "Pinterest", badge_color: "bg-rose-500/10 text-rose-400 border-rose-500/20", hex_color: "#F43F5E" };
  }
  return { id: "generic", name: "Universal Link", badge_color: "bg-violet-500/10 text-violet-400 border-violet-500/20", hex_color: "#8B5CF6" };
}

export function useMediaDownloader() {
  const [url, setUrl] = useState("");
  const detectedPlatform = useMemo<PlatformInfo | null>(() => {
    const trimmed = url.trim();
    if (trimmed.startsWith("http://") || trimmed.startsWith("https://")) {
      return detectPlatformClient(trimmed);
    }
    return null;
  }, [url]);
  const [isAnalyzing, setIsAnalyzing] = useState(false);
  const [metadata, setMetadata] = useState<MediaMetadata | null>(null);
  const [analysisError, setAnalysisError] = useState<string | null>(null);
  const [analysisErrorCode, setAnalysisErrorCode] = useState<string | null>(null);

  // Download Task state
  const [activeTaskId, setActiveTaskId] = useState<string | null>(null);
  const [progressData, setProgressData] = useState<TaskProgress | null>(null);
  const [isDownloading, setIsDownloading] = useState(false);
  const [downloadError, setDownloadError] = useState<string | null>(null);
  const [autoPasteNotification, setAutoPasteNotification] = useState<string | null>(null);

  const eventSourceRef = useRef<EventSource | null>(null);
  const lastClipboardUrlRef = useRef<string>("");
  const autoLoadedQueryRef = useRef<boolean>(false);

  const autoDownloadPresetRef = useRef<string | null>(null);

  // Cleanup event source on unmount
  useEffect(() => {
    return () => {
      if (eventSourceRef.current) {
        eventSourceRef.current.close();
      }
    };
  }, []);

  // Analyze URL via Backend (always sanitizes tracking/playlist params first)
  const analyzeUrl = useCallback(async (targetUrl?: string) => {
    const rawInput = (targetUrl || url).trim();
    if (!rawInput) return;
    const inputUrl = sanitizeMediaUrl(rawInput);
    if (inputUrl !== rawInput) {
      setUrl(inputUrl);
    }

    setIsAnalyzing(true);
    setAnalysisError(null);
    setAnalysisErrorCode(null);
    setMetadata(null);
    setProgressData(null);
    setActiveTaskId(null);

    try {
      const json = await apiFetch<{ success: boolean; data: MediaMetadata }>("/api/analyze", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ url: inputUrl }),
        timeoutMs: 30000,
      });

      setMetadata(json.data);
      playReadySound();
    } catch (err: unknown) {
      const msg = err instanceof Error ? err.message : "Error inesperado al contactar con el backend.";
      const code = err instanceof ApiError ? (err.errorCode || null) : null;
      setAnalysisError(msg);
      setAnalysisErrorCode(code);
      playErrorSound();
    } finally {
      setIsAnalyzing(false);
    }
  }, [url]);

  // Auto-load URL passed via ?url= query parameter (and optional ?autodl=fast720|best|mp3 from extension)
  useEffect(() => {
    if (autoLoadedQueryRef.current || typeof window === "undefined") return;
    const params = new URLSearchParams(window.location.search);
    const initialUrl = params.get("url")?.trim();
    const autodl = params.get("autodl")?.trim() || null;
    if (initialUrl && (initialUrl.startsWith("http://") || initialUrl.startsWith("https://"))) {
      autoLoadedQueryRef.current = true;
      autoDownloadPresetRef.current = autodl;
      const cleanUrl = sanitizeMediaUrl(initialUrl);
      // Remove dirty ?url= query parameter from browser address bar
      try {
        window.history.replaceState({}, "", window.location.pathname);
      } catch {}
      const timer = window.setTimeout(() => {
        setUrl(cleanUrl);
        void analyzeUrl(cleanUrl);
      }, 0);
      return () => window.clearTimeout(timer);
    }
  }, [analyzeUrl]);

  // Smart Paste Handler (extracts URLs even from mobile share text like "Mira este video https://...")
  const pasteFromClipboard = useCallback(async () => {
    try {
      if (typeof navigator !== "undefined" && navigator.clipboard && typeof navigator.clipboard.readText === "function") {
        const text = await navigator.clipboard.readText();
        const extracted = extractUrlFromText(text);
        if (extracted) {
          const cleanUrl = sanitizeMediaUrl(extracted);
          setUrl(cleanUrl);
          lastClipboardUrlRef.current = cleanUrl;
          setAutoPasteNotification(cleanUrl);
          playPasteSound();
          setTimeout(() => setAutoPasteNotification(null), 3500);
          analyzeUrl(cleanUrl);
          return cleanUrl;
        }
      }
    } catch {
      // Clipboard permission denied or unsupported (e.g. iOS Safari)
    }
    return null;
  }, [analyzeUrl]);

  // Automatic Clipboard Listener on Window Focus & Tab Switch
  useEffect(() => {
    const handleAutoDetectClipboard = async () => {
      try {
        if (typeof navigator !== "undefined" && navigator.clipboard) {
          const text = await navigator.clipboard.readText();
          const trimmed = (text || "").trim();
          
          // Check if valid URL and matches media domain
          const isUrl = trimmed.startsWith("http://") || trimmed.startsWith("https://");
          const isMedia = isUrl && (
            trimmed.includes("youtube.com") || 
            trimmed.includes("youtu.be") || 
            trimmed.includes("tiktok.com") || 
            trimmed.includes("instagram.com") || 
            trimmed.includes("twitter.com") || 
            trimmed.includes("x.com") || 
            trimmed.includes("facebook.com") || 
            trimmed.includes("fb.watch") || 
            trimmed.includes("pinterest.com") ||
            trimmed.includes("pin.it") ||
            trimmed.includes("reddit.com") ||
            trimmed.includes("vimeo.com") ||
            trimmed.includes("twitch.tv") ||
            trimmed.includes("soundcloud.com") ||
            trimmed.includes("threads.net") ||
            trimmed.includes("dailymotion.com") ||
            trimmed.includes("bilibili.com") ||
            trimmed.includes("spotify.com")
          );

          if (isMedia && trimmed !== lastClipboardUrlRef.current && trimmed !== url) {
            lastClipboardUrlRef.current = trimmed;
            setUrl(trimmed);
            setAutoPasteNotification(trimmed);
            setTimeout(() => setAutoPasteNotification(null), 4000);
            analyzeUrl(trimmed);
          }
        }
      } catch {
        // Silently skip if user hasn't granted clipboard focus permission yet
      }
    };

    window.addEventListener("focus", handleAutoDetectClipboard);
    
    const handleVisibilityChange = () => {
      if (document.visibilityState === "visible") {
        handleAutoDetectClipboard();
      }
    };
    document.addEventListener("visibilitychange", handleVisibilityChange);

    // Global Paste Listener (Ctrl+V anywhere on screen)
    const handleGlobalPaste = (e: ClipboardEvent) => {
      const target = e.target as HTMLElement;
      if (target && (target.tagName === "INPUT" || target.tagName === "TEXTAREA")) {
        return; // Handled directly by the input element
      }
      const raw = e.clipboardData?.getData("text")?.trim() || "";
      const extracted = extractUrlFromText(raw);
      if (extracted) {
        const cleanUrl = sanitizeMediaUrl(extracted);
        setUrl(cleanUrl);
        lastClipboardUrlRef.current = cleanUrl;
        setAutoPasteNotification(cleanUrl);
        playPasteSound();
        setTimeout(() => setAutoPasteNotification(null), 4000);
        analyzeUrl(cleanUrl);
      }
    };

    window.addEventListener("paste", handleGlobalPaste);

    return () => {
      window.removeEventListener("focus", handleAutoDetectClipboard);
      document.removeEventListener("visibilitychange", handleVisibilityChange);
      window.removeEventListener("paste", handleGlobalPaste);
    };
  }, [url, analyzeUrl]);

  // Shared SSE progress subscription helper with automatic reconnect & /api/tasks recovery
  const subscribeToTask = useCallback((
    taskId: string,
    fallbackFilename: string,
    fallbackError: string,
    confettiColors: string[]
  ) => {
    setActiveTaskId(taskId);
    if (eventSourceRef.current) {
      eventSourceRef.current.close();
    }

    let reconnectAttempts = 0;
    const maxReconnects = 3;

    const handleTerminal = (data: TaskProgress, es: EventSource) => {
      if (data.status === "completed") {
        es.close();
        setIsDownloading(false);
        playSuccessSound();
        try {
          confetti({
            particleCount: 90,
            spread: 75,
            origin: { y: 0.6 },
            colors: confettiColors
          });
        } catch {}

        const link = document.createElement("a");
        link.href = getApiUrl(`/api/file/${taskId}`);
        link.setAttribute("download", data.filename || fallbackFilename);
        document.body.appendChild(link);
        link.click();
        document.body.removeChild(link);

        const tracker = document.getElementById("progress-tracker");
        if (tracker) {
          tracker.scrollIntoView({ behavior: "smooth", block: "center" });
        }
        return true;
      }
      if (data.status === "failed" || data.status === "cancelled" || data.status === "not_found") {
        es.close();
        setIsDownloading(false);
        playErrorSound();
        setDownloadError(data.error || data.message || fallbackError);
        return true;
      }
      return false;
    };

    const connect = () => {
      const es = new EventSource(getApiUrl(`/api/progress/${taskId}`));
      eventSourceRef.current = es;

      es.onmessage = (event) => {
        try {
          reconnectAttempts = 0;
          const data: TaskProgress = JSON.parse(event.data);
          setProgressData(data);
          handleTerminal(data, es);
        } catch (e) {
          console.error("SSE parse error", e);
        }
      };

      es.onerror = async () => {
        es.close();
        // Recover latest state via REST before deciding to reconnect or fail
        try {
          const latest = await apiFetch<TaskProgress>(`/api/tasks/${taskId}`, { timeoutMs: 8000 });
          setProgressData(latest);
          if (handleTerminal(latest, es)) return;
        } catch {
          // Proceed to bounded SSE reconnect
        }

        if (reconnectAttempts < maxReconnects) {
          reconnectAttempts += 1;
          setTimeout(connect, 1500 * reconnectAttempts);
        } else {
          setIsDownloading(false);
          setDownloadError("Se perdió la conexión de progreso con el servidor tras 3 intentos de reconexión.");
        }
      };
    };

    connect();
  }, []);

  const cancelActiveTask = useCallback(async () => {
    if (!activeTaskId) return;
    try {
      await apiFetch(`/api/tasks/${activeTaskId}/cancel`, { method: "POST", timeoutMs: 8000 });
    } catch {
      // Ignore network errors on cancel
    } finally {
      if (eventSourceRef.current) {
        eventSourceRef.current.close();
      }
      setIsDownloading(false);
    }
  }, [activeTaskId]);

  // Start Download and connect to SSE stream
  const startDownload = useCallback(async (options: DownloadOptions) => {
    setIsDownloading(true);
    setDownloadError(null);
    setProgressData({
      id: "pending",
      status: "queued",
      progress: 2,
      step: "Encolando",
      message: "Enviando solicitud al clúster de procesamiento..."
    });

    try {
      const json = await apiFetch<{ success: boolean; task_id: string }>("/api/download", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(options)
      });

      subscribeToTask(
        json.task_id,
        "download",
        "Ocurrió un error en el procesamiento.",
        ["#8B5CF6", "#06B6D4", "#EC4899", "#10B981"]
      );
    } catch (err: unknown) {
      setIsDownloading(false);
      const msg = err instanceof Error ? err.message : "Error de conexión con el servidor.";
      setDownloadError(msg);
    }
  }, [subscribeToTask]);

  // Trigger instant 1-click download when opened from the in-page extension button (?autodl=...)
  useEffect(() => {
    const autoPreset = autoDownloadPresetRef.current;
    if (!autoPreset || !metadata) return;
    autoDownloadPresetRef.current = null;
    const timer = window.setTimeout(() => {
      if (autoPreset === "mp3") {
        void startDownload({
          url: metadata.canonical_url || url,
          mode: "audio",
          output_format: "mp3",
          bitrate: "320k",
          title: metadata.title,
          uploader: metadata.uploader,
          duration: metadata.duration,
          thumbnail: metadata.thumbnail,
        });
      } else if (metadata.video_formats.length > 0) {
        const picked =
          autoPreset === "fast720"
            ? metadata.video_formats.find((v) => v.height <= 720 && v.ext === "mp4") || metadata.video_formats[0]
            : metadata.video_formats[0];
        void startDownload({
          url: metadata.canonical_url || url,
          mode: "video",
          format_id: picked.format_id,
          output_format: "mp4",
          title: metadata.title,
          uploader: metadata.uploader,
          duration: metadata.duration,
          thumbnail: metadata.thumbnail,
        });
      }
    }, 0);
    return () => window.clearTimeout(timer);
  }, [metadata, url, startDownload]);

  // Process Watermark Removal (Delogo or AI Inpainting)
  const processWatermark = useCallback(async (params: {
    mode: "delogo" | "ai_inpaint";
    box: { x: number; y: number; width: number; height: number; pct_x?: number; pct_y?: number; pct_w?: number; pct_h?: number };
    startTime?: number;
    endTime?: number;
  }) => {
    setIsDownloading(true);
    setDownloadError(null);
    setProgressData({
      id: "pending",
      status: "queued",
      progress: 5,
      step: params.mode === "ai_inpaint" ? "Inpainting IA" : "Delogo FFmpeg",
      message: params.mode === "ai_inpaint"
        ? "Inicializando motor neuronal ProPainter..."
        : "Preparando interpolación algorítmica..."
    });

    try {
      const endpoint = params.mode === "ai_inpaint"
        ? "/api/watermark/ai-inpaint"
        : "/api/watermark/delogo";

      const json = await apiFetch<{ success: boolean; task_id: string }>(endpoint, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          url: metadata?.canonical_url || url,
          box: params.box,
          start_time: params.startTime,
          end_time: params.endTime,
          title: metadata?.title,
          duration: metadata?.duration
        })
      });

      subscribeToTask(
        json.task_id,
        "clean_video.mp4",
        "Ocurrió un error al remover la marca.",
        ["#06B6D4", "#8B5CF6", "#10B981"]
      );
    } catch (err: unknown) {
      setIsDownloading(false);
      const msg = err instanceof Error ? err.message : "Error al comunicar con el servidor.";
      setDownloadError(msg);
    }
  }, [url, metadata, subscribeToTask]);

  const resetAll = useCallback(() => {
    setUrl("");
    setMetadata(null);
    setAnalysisError(null);
    setAnalysisErrorCode(null);
    setProgressData(null);
    setActiveTaskId(null);
    setDownloadError(null);
    if (eventSourceRef.current) {
      eventSourceRef.current.close();
    }
  }, []);

  return {
    url,
    setUrl,
    detectedPlatform,
    isAnalyzing,
    metadata,
    analysisError,
    analysisErrorCode,
    activeTaskId,
    progressData,
    isDownloading,
    downloadError,
    pasteFromClipboard,
    analyzeUrl,
    startDownload,
    cancelActiveTask,
    processWatermark,
    autoPasteNotification,
    resetAll
  };
}
