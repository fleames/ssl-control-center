"""
SSL Control Center - Caddy Service
Remote Caddy management via SSH.
"""

from typing import Tuple, List, Optional

from core.ssh_manager import SSHManager
from config.settings import AppSettings
from database.db import log_action


class CaddyService:
    """Service layer for remote Caddy server management."""

    @classmethod
    def get_status(cls, server_id: int) -> dict:
        """Get Caddy service status from a remote server."""
        result = {
            "running": False,
            "version": "unknown",
            "pid": "unknown",
            "uptime": "unknown",
            "status_text": "Not Running",
        }

        # Check service status
        stdout, stderr, rc = SSHManager.run_command(
            server_id, "systemctl is-active caddy 2>&1", timeout=10
        )
        if rc == 0 and "active" in stdout:
            result["running"] = True
            result["status_text"] = "Running"

        # Version
        stdout, stderr, rc = SSHManager.run_command(
            server_id, "caddy version 2>&1", timeout=10
        )
        if rc == 0 and stdout:
            result["version"] = stdout.strip().split("\n")[0].replace("v", "")

        # PID
        stdout, stderr, rc = SSHManager.run_command(
            server_id,
            "systemctl show --property=MainPID --value caddy 2>&1",
            timeout=10,
        )
        if rc == 0 and stdout.strip() and stdout.strip() != "0":
            result["pid"] = stdout.strip()

        # Uptime
        if result["running"]:
            stdout, stderr, rc = SSHManager.run_command(
                server_id,
                "systemctl show --property=ActiveEnterTimestamp --value caddy 2>&1",
                timeout=10,
            )
            if rc == 0 and stdout.strip():
                try:
                    from datetime import datetime
                    active_since = datetime.strptime(
                        stdout.strip(), "%a %Y-%m-%d %H:%M:%S %Z"
                    )
                    delta = datetime.now() - active_since
                    days = delta.days
                    hours = delta.seconds // 3600
                    minutes = (delta.seconds % 3600) // 60
                    parts = []
                    if days:
                        parts.append(f"{days}d")
                    if hours:
                        parts.append(f"{hours}h")
                    if minutes or not parts:
                        parts.append(f"{minutes}m")
                    result["uptime"] = " ".join(parts)
                except Exception:
                    result["uptime"] = "N/A"

        return result

    @classmethod
    def reload(cls, server_id: int) -> Tuple[bool, str]:
        """Reload Caddy on a remote server."""
        cmd = AppSettings.get("caddy_reload_command", "systemctl reload caddy")
        stdout, stderr, rc = SSHManager.run_command(
            server_id, f"{cmd} 2>&1", timeout=30
        )
        success = rc == 0
        message = stdout if success else (stderr or f"Exit code: {rc}")
        return success, message

    @classmethod
    def restart(cls, server_id: int) -> Tuple[bool, str]:
        """Restart Caddy on a remote server."""
        cmd = AppSettings.get("caddy_restart_command", "systemctl restart caddy")
        stdout, stderr, rc = SSHManager.run_command(
            server_id, f"{cmd} 2>&1", timeout=30
        )
        success = rc == 0
        message = stdout if success else (stderr or f"Exit code: {rc}")
        return success, message

    @classmethod
    def validate_config(cls, server_id: int) -> Tuple[bool, str]:
        """Validate Caddy configuration on a remote server."""
        cmd = AppSettings.get("caddy_validate_command", "caddy validate")
        stdout, stderr, rc = SSHManager.run_command(
            server_id, f"{cmd} 2>&1", timeout=15
        )
        output = stdout + "\n" + stderr if stderr else stdout
        return rc == 0, output.strip()

    @classmethod
    def discover_domains(cls, server_id: int) -> List[dict]:
        """Discover domains from the remote Caddy certificate directory."""
        cert_path = AppSettings.get("caddy_cert_path", "")
        cmd = f"find {cert_path} -name '*.crt' -type f 2>/dev/null"
        stdout, stderr, rc = SSHManager.run_command(server_id, cmd, timeout=15)

        domains = {}
        for line in stdout.split("\n"):
            line = line.strip()
            if not line:
                continue
            # Extract domain from path: .../certificates/acme.../domain.com/domain.com.crt
            parts = line.rsplit("/", 2)
            if len(parts) >= 2:
                domain_name = parts[-2]  # the directory name is the domain
                if domain_name and "." in domain_name:
                    domains[domain_name] = {
                        "domain": domain_name,
                        "crt_file": line,
                        "cert_path": "/".join(line.split("/")[:-1]),
                    }

        return sorted(domains.values(), key=lambda d: d["domain"])

    @classmethod
    def view_logs(cls, server_id: int, lines: int = 100) -> str:
        """Return recent Caddy journal logs from a remote server."""
        stdout, stderr, rc = SSHManager.run_command(
            server_id,
            f"journalctl -u caddy --no-pager -n {lines} 2>&1",
            timeout=15,
        )
        return stdout if rc == 0 else (stderr or "Unable to retrieve logs")