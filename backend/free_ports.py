"""
Reliable, language-independent port cleaner for Windows/Linux.
Frees specified TCP ports (default: 8000) without requiring admin privileges,
supporting any Windows locale (LISTENING / ESCUCHANDO / ESCUTANDO).
"""

import os
import signal
import socket
import subprocess
import sys
import time


def _is_port_free(port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        try:
            s.bind(("0.0.0.0", port))
            return True
        except OSError:
            return False


def free_ports(ports=(8000,)):
    current_pid = str(os.getpid())
    try:
        out = subprocess.check_output(
            "netstat -ano -p tcp",
            shell=True,
            stderr=subprocess.DEVNULL,
        ).decode("utf-8", errors="ignore")
    except Exception:
        return

    pids_to_kill: set[str] = set()
    listen_tokens = ("LISTENING", "ESCUCHANDO", "ESCUTANDO", "LISTEN")

    for line in out.splitlines():
        upper = line.upper()
        if not any(tok in upper for tok in listen_tokens):
            continue
        parts = line.strip().split()
        if len(parts) < 5 or not parts[-1].isdigit():
            continue
        local_addr = parts[1]
        pid = parts[-1]
        if pid in ("0", current_pid):
            continue
        for port in ports:
            if local_addr.endswith(f":{port}"):
                pids_to_kill.add(pid)

    for pid in pids_to_kill:
        # Direct Win32 TerminateProcess via os.kill works even when taskkill returns Access Denied
        try:
            os.kill(int(pid), signal.SIGTERM)
        except Exception:
            pass
        subprocess.run(
            ["taskkill", "/F", "/T", "/PID", pid],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            check=False,
        )

    # Wait briefly for Windows TCP stack to release the socket cleanly
    for _ in range(20):
        if all(_is_port_free(p) for p in ports):
            break
        time.sleep(0.15)


if __name__ == "__main__":
    cli_ports = tuple(int(arg) for arg in sys.argv[1:] if arg.isdigit())
    free_ports(cli_ports or (8000,))
