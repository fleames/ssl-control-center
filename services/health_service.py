"""
SSL Control Center - Health Service
Remote server health metrics via SSH: CPU, RAM, Disk, Uptime.
"""

from typing import Dict, Any

from core.ssh_manager import SSHManager


class HealthService:
    """Gathers server health metrics via SSH."""

    @staticmethod
    def gather_metrics(server_id: int) -> Dict[str, Any]:
        """Collect CPU, RAM, Disk, and Uptime from a remote server."""
        metrics = {
            "cpu_usage": "N/A",
            "ram_usage": "N/A",
            "ram_total": "N/A",
            "disk_usage": "N/A",
            "disk_total": "N/A",
            "uptime": "N/A",
            "load_average": "N/A",
            "error": "",
        }

        # Uptime
        stdout, _, rc = SSHManager.run_command(
            server_id, "uptime 2>&1", timeout=10
        )
        if rc == 0 and stdout:
            metrics["uptime"] = stdout.strip()
            # Extract load average
            if "load average:" in stdout:
                load_part = stdout.split("load average:")[-1].strip()
                metrics["load_average"] = load_part.rstrip(",")

        # CPU usage
        stdout, _, rc = SSHManager.run_command(
            server_id,
            "top -bn1 | grep 'Cpu(s)' | awk '{print 100 - $8}' 2>/dev/null",
            timeout=10,
        )
        if rc == 0 and stdout.strip():
            try:
                cpu = float(stdout.strip())
                metrics["cpu_usage"] = f"{cpu:.1f}%"
            except ValueError:
                metrics["cpu_usage"] = stdout.strip()

        # RAM
        stdout, _, rc = SSHManager.run_command(
            server_id,
            "free -m | awk '/^Mem:/{print $3, $2, $3/$2*100}' 2>/dev/null",
            timeout=10,
        )
        if rc == 0 and stdout.strip():
            parts = stdout.strip().split()
            if len(parts) >= 3:
                used_mb = int(parts[0]) if parts[0].isdigit() else 0
                total_mb = int(parts[1]) if parts[1].isdigit() else 0
                try:
                    pct = float(parts[2])
                except ValueError:
                    pct = 0
                metrics["ram_usage"] = f"{pct:.1f}%"
                metrics["ram_total"] = f"{total_mb} MB"

        # Disk usage for /
        stdout, _, rc = SSHManager.run_command(
            server_id,
            "df -h / | awk 'NR==2{print $3, $2, $5}' 2>/dev/null",
            timeout=10,
        )
        if rc == 0 and stdout.strip():
            parts = stdout.strip().split()
            if len(parts) >= 3:
                metrics["disk_usage"] = parts[2]
                metrics["disk_total"] = parts[1]

        return metrics