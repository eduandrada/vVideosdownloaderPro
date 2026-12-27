# Extensión vVideosdownloaderPro — Detector de Sesión (Chrome / Edge / Brave)

Plugin Manifest V3 que:
1. Detecta en qué plataformas tienes **sesión iniciada** en tu navegador (**YouTube, Instagram, Facebook, TikTok y X**).
2. Permite abrir el video/historia/reel de la pestaña actual directamente en **vVideosdownloaderPro** (`?url=...`).
3. Permite **sincronizar explícitamente** tus propias cookies en formato Netscape con tu backend (`POST /api/cookies`) solo cuando pulsas **"Sincronizar cookies de mi sesión"**.

## Instalación local (Modo desarrollador)

1. Abre `chrome://extensions` (o `edge://extensions` / `brave://extensions`).
2. Activa **Modo de desarrollador** (esquina superior derecha).
3. Pulsa **Cargar descomprimida** y selecciona la carpeta `extension/` de este repositorio.
4. Fija el icono en la barra del navegador y ábrelo en cualquier video o historia.

## Privacidad y seguridad
- Nunca envía cookies en segundo plano.
- Solo lee cookies de las plataformas listadas y solo las sube al backend que tú configures cuando pulsas **Sincronizar cookies de mi sesión**.
- No almacena ni imprime valores de cookies en la interfaz ni en logs.
