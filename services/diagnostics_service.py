"""
SSL Control Center - Diagnostics Service
DNS validation and HTTP redirect checks via SSH.
"""

import re
from typing import Tuple, Dict, Any

from core.ssh_manager import SSHManager


class DiagnosticsService:
    """Domain-level diagnostic checks: DNS resolution and HTTP redirect."""

    @classmethod
    def check_dns(cls, server_id: int, domain: str) -> Tuple[bool, str, Dict[str, Any]]:
        """
        Verify the domain resolves to this server's IP.
        Returns (ok, message, details).
        """
        from database.db import get_server
        server = get_server(server_id)
        server_ip = ""
        if server:
            server_ip = (server.get("ip_address") or server.get("hostname", "")).strip()

        stdout, _, _ = SSHManager.run_command(
            server_id,
            (
                f"dig +short {domain} A 2>/dev/null || "
                f"host {domain} 2>/dev/null | grep 'has address' | awk '{{print $NF}}'"
            ),
            timeout=12,
        )

        resolved = [
            ln.strip() for ln in stdout.split("\n")
            if ln.strip() and not ln.strip().startswith(";") and "." in ln.strip()
        ]

        if not resolved:
            return (
                False,
                f"Could not resolve {domain}.\n\n"
                f"The DNS record may not exist or hasn't propagated yet.",
                {"resolved": [], "server_ip": server_ip},
            )

        if not server_ip:
            return (
                True,
                f"{domain} resolves to: {', '.join(resolved)}\n\n"
                f"Tip: Set the IP Address field in Edit Server to enable match checking.",
                {"resolved": resolved, "server_ip": ""},
            )

        if server_ip in resolved:
            return (
                True,
                f"DNS OK\n\n"
                f"{domain} resolves to {resolved[0]}\n"
                f"This server's IP: {server_ip}\n\n"
                f"DNS is correctly pointed at this server.",
                {"resolved": resolved, "server_ip": server_ip},
            )

        return (
            False,
            f"DNS MISMATCH\n\n"
            f"{domain} resolves to:  {', '.join(resolved)}\n"
            f"This server's IP:      {server_ip}\n\n"
            f"Let's Encrypt reaches the resolved IP for the ACME challenge, "
            f"not this server. Renewal will fail until DNS is updated.",
            {"resolved": resolved, "server_ip": server_ip},
        )

    @classmethod
    def check_http_redirect(cls, server_id: int, domain: str) -> Tuple[bool, str]:
        """
        Verify HTTP port 80 redirects to HTTPS for this domain.
        Returns (ok, message).
        """
        stdout, _, _ = SSHManager.run_command(
            server_id,
            f"curl -sI --max-time 8 http://{domain}/ 2>&1 | head -10",
            timeout=14,
        )

        if not stdout.strip():
            return False, "No response from port 80 — connection timed out or port is blocked."

        lower = stdout.lower()
        lines = stdout.strip().split("\n")
        first_line = lines[0] if lines else ""

        if any(k in lower for k in ("connection refused", " (7)", "failed to connect", "couldn't connect")):
            return False, "Port 80 connection refused — nothing is listening on port 80."

        if any(k in lower for k in ("timed out", " (28)", "operation timed out")):
            return False, "Port 80 timed out — check firewall rules (ufw allow 80)."

        m = re.search(r"HTTP/[\d.]+ (\d+)", first_line)
        status = int(m.group(1)) if m else 0

        location = ""
        for line in lines:
            if line.lower().startswith("location:"):
                location = line[9:].strip()
                break

        if status in (301, 302, 307, 308):
            if location.lower().startswith("https://"):
                return (
                    True,
                    f"HTTP → HTTPS redirect is working.\n\n"
                    f"Status:   HTTP {status}\n"
                    f"Location: {location}",
                )
            return (
                False,
                f"HTTP {status} redirect returned, but target is not HTTPS.\n\n"
                f"Location: {location or '(not set)'}\n\n"
                f"Check your Caddyfile — it should redirect http:// to https://.",
            )

        if status == 200:
            return (
                False,
                f"Port 80 returns 200 OK instead of redirecting to HTTPS.\n\n"
                f"Caddy normally redirects all HTTP traffic to HTTPS automatically. "
                f"Check your Caddyfile.",
            )

        return False, f"Unexpected response from port 80:\n{stdout[:300]}"
