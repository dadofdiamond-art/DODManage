"""Run DODManage / Moren Studio exclusively on the Ethernet LAN adapter + localhost (never Wi-Fi)."""

from __future__ import annotations

import os
import subprocess
import sys

from dotenv import load_dotenv
from waitress import serve

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
load_dotenv(os.path.join(BASE_DIR, ".env"))

from app import app  # noqa: E402


def detect_ethernet_ipv4() -> str | None:
    """Return the active IPv4 address of the Ethernet adapter on Windows, or None."""
    ps_cmd = (
        "Get-NetIPAddress -AddressFamily IPv4 | "
        "Where-Object { $_.InterfaceAlias -like '*Ethernet*' -and $_.IPAddress -notlike '169.254.*' -and $_.IPAddress -ne '127.0.0.1' } | "
        "Select-Object -First 1 -ExpandProperty IPAddress"
    )
    try:
        out = subprocess.check_output(
            ["powershell", "-NoProfile", "-Command", ps_cmd],
            text=True,
            timeout=10,
        ).strip()
        return out or None
    except Exception:
        return None


def main() -> None:
    port = int(os.environ.get("FLASK_PORT", "5000"))
    ethernet_ip = (os.environ.get("ETHERNET_HOST") or "").strip() or detect_ethernet_ipv4()

    if not ethernet_ip:
        print("ERROR: Could not detect an active Ethernet IPv4 address. Connect an Ethernet LAN cable or set ETHERNET_HOST in .env.")
        sys.exit(1)

    listen_targets = f"{ethernet_ip}:{port} 127.0.0.1:{port}"
    print("=" * 60)
    print(" Dad Of Diamond / Moren Studio — Ethernet LAN Server")
    print("=" * 60)
    print(f" Local PC URL      : http://127.0.0.1:{port}/")
    print(f" Ethernet LAN URL  : http://{ethernet_ip}:{port}/")
    print(" Wi-Fi Access      : DISABLED (bound only to Ethernet + localhost)")
    print("=" * 60)

    serve(app, listen=listen_targets, threads=8)


if __name__ == "__main__":
    main()
