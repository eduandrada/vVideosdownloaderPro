# Extensión vVideosdownloaderPro v7.3.0 — Detector, Descarga 1-Clic & Sync Admin

Plugin Manifest V3 para Chrome / Edge / Brave que:
1. Inserta el botón de descarga 1-clic estilo SaveFrom dentro de **YouTube, Instagram, Facebook, TikTok y X** (`content.js`).
2. Detecta sesiones activas en tu navegador y permite sincronizar cookies manualmente o descargar `cookies.txt`.
3. Incluye **Sync Cookies (Admin)** con alarma automática cada **6 horas** (`chrome.alarms`) y sincronización manual (`Sincronizar ahora`) contra `POST /admin/update-cookies`.

## Instalación local (Modo desarrollador)

1. Abre `chrome://extensions` (o `edge://extensions` / `brave://extensions`).
2. Activa **Modo de desarrollador** (esquina superior derecha).
3. Pulsa **Cargar descomprimida** y selecciona la carpeta `extension/`.
4. Abre el popup, ingresa tu `Admin Token` en **Sync Cookies (Admin)** y activa **Auto-sync cada 6 horas**.

## Variables de entorno en Render (Backend)

| Variable | Obligatoria | Descripción |
| --- | --- | --- |
| `ADMIN_TOKEN` | Sí (para `/admin/update-cookies`) | Token secreto validado en el header `X-Admin-Token` (responde `403` si no coincide). |
| `COOKIES_CONTENT` | Opcional | Pool inicial de cookies en formato Netscape. Admite múltiples cuentas separadas por `---COOKIE_SPLIT---`. |

## Actualización desde celular (iPhone / Android)

Si necesitas actualizar el pool de cookies desde el teléfono sin PC, abre:
- `https://vvideosdownloaderpro-1.onrender.com/admin/cookies-ui`

Ingresa tu `ADMIN_TOKEN`, carga o pega tu archivo `cookies.txt` (puedes separar varias cuentas con `---COOKIE_SPLIT---`) y pulsa **Actualizar Cookies en Caliente**.

## Privacidad y seguridad
- Cada petición de `yt-dlp` usa un archivo temporal aislado `/tmp/ytdlp_cookies_<uuid4>.txt` que se elimina automáticamente en `finally`.
- El usuario final nunca ve ni interactúa con cookies.
- Nunca se exponen valores de cookies en logs ni en el frontend.
