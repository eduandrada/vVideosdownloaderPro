import type { Metadata, Viewport } from "next";
import { Geist, Geist_Mono } from "next/font/google";
import "./globals.css";
import { APP_VERSION } from "@/lib/version";

const geistSans = Geist({
  variable: "--font-geist-sans",
  subsets: ["latin"],
});

const geistMono = Geist_Mono({
  variable: "--font-geist-mono",
  subsets: ["latin"],
});

export const viewport: Viewport = {
  width: "device-width",
  initialScale: 1,
  maximumScale: 1,
  userScalable: false,
  viewportFit: "cover",
  themeColor: "#06070B",
};

export const metadata: Metadata = {
  title: `vVideosdownloaderPro v${APP_VERSION} - Suite Multimedia 2027`,
  description: "Desarrollado por Eduardo Andrada / Catamarca / FastAPI, yt-dlp, FFmpeg & Next.js. Descarga y transcodifica videos 4K, audios en 320kbps y elimina marcas de agua.",
  authors: [{ name: "Eduardo Andrada (Catamarca)", url: "https://github.com/eduandrada/vVideosdownloaderPro" }],
  keywords: [
    "vVideosdownloaderPro",
    "Eduardo Andrada",
    "Catamarca",
    "video downloader",
    "youtube 4k",
    "instagram reels",
    "tiktok sin marca de agua",
    "ffmpeg converter",
    "audio 320k"
  ],
  icons: {
    icon: [
      { url: "/icon-192.png", sizes: "192x192", type: "image/png" },
      { url: "/icon-512.png", sizes: "512x512", type: "image/png" },
    ],
    apple: [{ url: "/apple-touch-icon.png", sizes: "180x180", type: "image/png" }],
  },
  manifest: "/manifest.json",
  appleWebApp: {
    capable: true,
    statusBarStyle: "black-translucent",
    title: "vVideosdownloaderPro",
  },
};

export default function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  return (
    <html
      lang="es"
      className={`${geistSans.variable} ${geistMono.variable} h-full antialiased dark`}
    >
      <body className="min-h-full flex flex-col bg-[#06070B] text-gray-100 antialiased overflow-x-hidden">
        {children}
      </body>
    </html>
  );
}
