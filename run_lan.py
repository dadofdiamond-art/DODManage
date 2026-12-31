"""Run DODManage / Moren Studio / Prideaux on all local network adapters (Ethernet + Wi-Fi + localhost)."""

from __future__ import annotations

import os
import subprocess

from dotenv import load_dotenv
from waitress import serve

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
load_dotenv(os.path.join(BASE_DIR, ".env"))

from app import app  # noqa: E402


def detect_lan_ipv4_list() -> list[tuple[str, str]]:
    """Return active (InterfaceAlias, IPv4) pairs for Ethernet and Wi-Fi adapters."""
    ps_cmd = (
        "Get-NetIPAddress -AddressFamily IPv4 | "
        "Where-Object { $_.IPAddress -notlike '169.254.*' -and $_.IPAddress -ne '127.0.0.1' } | "
        "ForEach-Object { \"$($_.InterfaceAlias)|$($_.IPAddress)\" }"
    )
    try:
        out = subprocess.check_output(
            ["powershell", "-NoProfile", "-Command", ps_cmd],
            text=True,
            timeout=10,
        ).strip()
        pairs: list[tuple[str, str]] = []
        for line in out.splitlines():
            if "|" in line:
                alias, ip = line.split("|", 1)
                pairs.append((alias.strip(), ip.strip()))
        return pairs
    except Exception:
        return []


def main() -> None:
    port = int(os.environ.get("FLASK_PORT", "5000"))
    lan_ips = detect_lan_ipv4_list()

    print("=" * 60)
    print(" DODManage — LAN Server (Ethernet + Wi-Fi + Localhost)")
    print("=" * 60)
    print(f" Local PC URL : http://127.0.0.1:{port}/")
    if lan_ips:
        for alias, ip in lan_ips:
            print(f" {alias:<12} : http://{ip}:{port}/")
    else:
        print(f" LAN Access   : Listening on all interfaces (0.0.0.0:{port})")
    print("=" * 60)

    serve(app, host="0.0.0.0", port=port, threads=16)


if __name__ == "__main__":
    main()
