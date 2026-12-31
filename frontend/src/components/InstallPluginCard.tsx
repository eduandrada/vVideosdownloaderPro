"use client";

import React, { useEffect, useState } from "react";
import { Download, Puzzle, Smartphone, Share, CheckCircle2 } from "lucide-react";

interface BeforeInstallPromptEvent extends Event {
  prompt: () => Promise<void>;
  userChoice: Promise<{ outcome: "accepted" | "dismissed" }>;
}

type DeviceType = "ios" | "android" | "desktop";

function detectDevice(): DeviceType {
  if (typeof navigator === "undefined") return "desktop";
  const ua = navigator.userAgent.toLowerCase();
  if (/iphone|ipad|ipod/.test(ua)) return "ios";
  if (/android/.test(ua)) return "android";
  return "desktop";
}

export function InstallPluginCard({ compact = false }: { compact?: boolean }) {
  const [device] = useState<DeviceType>(() => detectDevice());
  const [deferredPrompt, setDeferredPrompt] = useState<BeforeInstallPromptEvent | null>(null);
  const [installed, setInstalled] = useState(false);

  useEffect(() => {
    const onBeforeInstall = (e: Event) => {
      e.preventDefault();
      setDeferredPrompt(e as BeforeInstallPromptEvent);
    };
    const onInstalled = () => {
      setInstalled(true);
      setDeferredPrompt(null);
    };
    window.addEventListener("beforeinstallprompt", onBeforeInstall);
    window.addEventListener("appinstalled", onInstalled);
    return () => {
      window.removeEventListener("beforeinstallprompt", onBeforeInstall);
      window.removeEventListener("appinstalled", onInstalled);
    };
  }, []);

  const handleInstallAndroid = async () => {
    if (!deferredPrompt) return;
    await deferredPrompt.prompt();
    const choice = await deferredPrompt.userChoice;
    if (choice.outcome === "accepted") {
      setInstalled(true);
    }
    setDeferredPrompt(null);
  };

  return (
    <div
      className={`rounded-2xl bg-gradient-to-br from-violet-500/[0.08] via-indigo-500/[0.04] to-cyan-500/[0.08] border border-cyan-500/20 ${
        compact ? "p-4 space-y-3" : "p-5 sm:p-6 flex flex-col md:flex-row items-start md:items-center justify-between gap-4"
      }`}
    >
      <div className="flex items-start gap-3">
        <div className="p-2.5 rounded-xl bg-cyan-500/15 text-cyan-300 border border-cyan-500/30 flex-shrink-0">
          {device === "desktop" ? (
            <Puzzle className="w-5 h-5" />
          ) : (
            <Smartphone className="w-5 h-5" />
          )}
        </div>
        <div>
          <h4 className="text-sm font-bold text-white">
            {device === "ios"
              ? "Instalar en iPhone (App Web)"
              : device === "android"
              ? "Instalar App en Android"
              : "Plugin Detector de Sesión (Chrome / Edge / Brave)"}
          </h4>
          {device === "ios" && (
            <p className="text-xs text-gray-300 mt-1 leading-relaxed">
              En Safari toca <Share className="w-3.5 h-3.5 inline text-cyan-400 mx-0.5" />{" "}
              <strong>Compartir</strong> → <strong>Añadir a pantalla de inicio</strong> para usarlo como app nativa.
            </p>
          )}
          {device === "android" && (
            <p className="text-xs text-gray-300 mt-1 leading-relaxed">
              Instálalo en tu celular para abrir y compartir enlaces de YouTube, TikTok o Instagram directamente.
            </p>
          )}
          {device === "desktop" && (
            <p className="text-xs text-gray-400 mt-1 leading-relaxed">
              Detecta automáticamente en qué plataformas tienes sesión iniciada y abre el video con un clic.
              <br />
              Instalación: <code className="text-cyan-300">chrome://extensions</code> → Modo desarrollador → Cargar descomprimida.
            </p>
          )}
        </div>
      </div>

      <div className="flex flex-wrap items-center gap-2 w-full md:w-auto flex-shrink-0">
        {device === "android" && deferredPrompt && !installed && (
          <button
            type="button"
            onClick={handleInstallAndroid}
            className="flex-1 md:flex-none flex items-center justify-center gap-2 px-4 py-2.5 rounded-xl bg-gradient-to-r from-emerald-500 to-teal-500 hover:from-emerald-400 hover:to-teal-400 text-white font-bold text-xs shadow-lg shadow-emerald-500/20 active:scale-95 transition min-h-[42px]"
          >
            <Smartphone className="w-4 h-4" />
            <span>Instalar App</span>
          </button>
        )}

        {installed && (
          <span className="inline-flex items-center gap-1.5 px-3 py-2 rounded-xl bg-emerald-500/15 border border-emerald-500/30 text-emerald-300 text-xs font-semibold">
            <CheckCircle2 className="w-4 h-4" />
            ¡App instalada!
          </span>
        )}

        {device === "desktop" && (
          <a
            href="/vVideosdownloaderPro-extension.zip"
            download="vVideosdownloaderPro-extension.zip"
            className="flex-1 md:flex-none flex items-center justify-center gap-2 px-4 py-2.5 rounded-xl bg-gradient-to-r from-violet-600 to-cyan-500 hover:from-violet-500 hover:to-cyan-400 text-white font-bold text-xs shadow-lg shadow-cyan-500/20 active:scale-95 transition min-h-[42px] whitespace-nowrap"
          >
            <Download className="w-4 h-4" />
            <span>Descargar Plugin (.zip)</span>
          </a>
        )}
      </div>
    </div>
  );
}
