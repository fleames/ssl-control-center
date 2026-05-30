"""
SSL Control Center - Docker Service
Remote Docker container management via SSH.
"""

from typing import List, Dict, Any, Tuple

from core.ssh_manager import SSHManager


class DockerService:
    """Manages Docker containers on remote servers via SSH."""

    @classmethod
    def list_containers(cls, server_id: int) -> List[Dict[str, Any]]:
        """List all Docker containers on a remote server."""
        stdout, stderr, rc = SSHManager.run_command(
            server_id,
            "docker ps --format '{{.ID}}|{{.Image}}|{{.Names}}|{{.Status}}|{{.Ports}}' --all 2>&1",
            timeout=15,
        )
        containers = []
        if rc == 0 and stdout:
            for line in stdout.split("\n"):
                line = line.strip()
                if not line:
                    continue
                parts = line.split("|", 4)
                if len(parts) >= 4:
                    containers.append({
                        "container_id": parts[0][:12],
                        "image": parts[1],
                        "name": parts[2],
                        "status": parts[3],
                        "ports": parts[4] if len(parts) > 4 else "",
                    })
        return containers

    @classmethod
    def restart_container(cls, server_id: int, container_name: str) -> Tuple[bool, str]:
        """Restart a Docker container on a remote server."""
        stdout, stderr, rc = SSHManager.run_command(
            server_id,
            f"docker restart {container_name} 2>&1",
            timeout=30,
        )
        success = rc == 0
        message = stdout if success else (stderr or f"Exit code: {rc}")
        return success, message

    @classmethod
    def view_container_logs(
        cls, server_id: int, container_name: str, lines: int = 50
    ) -> str:
        """Get recent logs from a Docker container."""
        stdout, stderr, rc = SSHManager.run_command(
            server_id,
            f"docker logs --tail {lines} {container_name} 2>&1",
            timeout=15,
        )
        return stdout if rc == 0 else (stderr or "Unable to retrieve logs")

    @classmethod
    def get_container_stats(cls, server_id: int) -> Dict[str, Dict[str, str]]:
        """
        Fetch live per-container resource stats (no-stream snapshot).
        Returns {container_name: {net_io, cpu, mem_perc}}.
        """
        stdout, _, rc = SSHManager.run_command(
            server_id,
            "docker stats --no-stream --format "
            "'{{.Name}}|||{{.NetIO}}|||{{.CPUPerc}}|||{{.MemPerc}}' 2>/dev/null",
            timeout=20,
        )
        stats: Dict[str, Dict[str, str]] = {}
        if rc == 0 and stdout:
            for line in stdout.split("\n"):
                line = line.strip()
                if not line:
                    continue
                parts = line.split("|||")
                if len(parts) >= 2:
                    name = parts[0].strip()
                    stats[name] = {
                        "net_io":   parts[1].strip() if len(parts) > 1 else "—",
                        "cpu":      parts[2].strip() if len(parts) > 2 else "—",
                        "mem_perc": parts[3].strip() if len(parts) > 3 else "—",
                    }
        return stats

    @classmethod
    def get_container_count(cls, server_id: int) -> Dict[str, int]:
        """Get count of running and total containers."""
        stdout, _, rc = SSHManager.run_command(
            server_id,
            "docker ps -q 2>/dev/null | wc -l && docker ps -aq 2>/dev/null | wc -l",
            timeout=10,
        )
        running = 0
        total = 0
        if rc == 0 and stdout:
            lines = stdout.strip().split("\n")
            if len(lines) >= 2:
                try:
                    running = int(lines[0].strip())
                    total = int(lines[1].strip())
                except ValueError:
                    pass
        return {"running": running, "total": total}