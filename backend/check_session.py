#!/usr/bin/env python3
"""
Verificador local de sesión (cookies.txt en formato Netscape) para vVideosdownloaderPro.

Comprueba que tu propio archivo cookies.txt contenga cookies de sesión vigentes
(sin imprimir ni exponer ningún valor secreto) para evitar errores de inicio de
sesión / verificación en YouTube, Instagram, Facebook, TikTok y X.

Uso:
    python backend/check_session.py
    python backend/check_session.py ruta/a/cookies.txt
"""
import sys
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(BASE_DIR))

from services.session_checker import inspect_cookies_file  # noqa: E402


def main() -> int:
    target = Path(sys.argv[1]) if len(sys.argv) > 1 else BASE_DIR / "cookies.txt"
    print(f"Revisando archivo: {target}")
    report = inspect_cookies_file(target)

    if not report["loaded"]:
        print("[!] No se encontró cookies.txt o está vacío.")
        print("    Exporta tus cookies desde tu navegador (formato Netscape) y colócalo en backend/cookies.txt")
        return 1

    if not report["valid_format"]:
        print("[!] El archivo no parece tener formato Netscape válido (columnas separadas por tabulación).")
        return 1

    print(
        f"Cookies totales: {report['total_cookies']} "
        f"(activas: {report['active_cookies']}, expiradas: {report['expired_cookies']})\n"
    )

    any_auth = False
    for _, info in report["platforms"].items():
        if info["authenticated"]:
            any_auth = True
            status = "OK - Sesión activa"
        elif info["expired"]:
            status = "EXPIRADA - Re-exportar cookies"
        elif info["has_cookies"]:
            status = "PARCIAL - Faltan cookies de inicio de sesión"
        else:
            status = "SIN COOKIES"
        print(f"  - {info['label']:12s}: {status}")

    print()
    if any_auth:
        print("Listo: puedes subir este cookies.txt en el menú Anti-Bloqueos de vVideosdownloaderPro.")
        return 0
    print("No se detectó ninguna sesión autenticada activa.")
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
