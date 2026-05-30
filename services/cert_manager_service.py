"""
SSL Control Center - Cert Manager Service
Abstraction layer over Caddy built-in ACME, certbot, and acme.sh.
Dispatches domain discovery and certificate renewal based on the server's
configured cert_manager field.
"""

from typing import List, Dict, Any, Optional, Callable

from core.ssh_manager import SSHManager
from database.db import get_server, log_action, execute_insert


class CertManagerService:
    """
    Dispatcher for certificate operations across different cert managers.
    Supported: caddy (default), certbot, acme.sh
    """

    # ── Discovery ─────────────────────────────────────────────

    @classmethod
    def discover_domains(cls, server_id: int) -> List[Dict[str, Any]]:
        """Discover all managed domains. Dispatches by server's cert_manager."""
        server = get_server(server_id)
        mgr = (server.get("cert_manager") or "caddy") if server else "caddy"

        if mgr == "certbot":
            return cls._discover_certbot(server_id)
        elif mgr == "acme.sh":
            return cls._discover_acmesh(server_id)
        else:
            from services.caddy_service import CaddyService
            return CaddyService.discover_domains(server_id)

    @classmethod
    def get_cert_file(cls, server_id: int, domain: str) -> str:
        """Return the path to the certificate .pem/.crt file for this domain."""
        server = get_server(server_id)
        mgr = (server.get("cert_manager") or "caddy") if server else "caddy"

        if mgr == "certbot":
            return f"/etc/letsencrypt/live/{domain}/cert.pem"
        elif mgr == "acme.sh":
            # acme.sh stores certs at either /root/.acme.sh or ~/.acme.sh
            return f"/root/.acme.sh/{domain}/{domain}.cer"
        else:
            from config.settings import AppSettings
            cert_path = AppSettings.get("caddy_cert_path", "")
            return f"{cert_path}/{domain}/{domain}.crt"

    @classmethod
    def _discover_certbot(cls, server_id: int) -> List[Dict[str, Any]]:
        stdout, _, rc = SSHManager.run_command(
            server_id,
            "ls -1 /etc/letsencrypt/live/ 2>/dev/null",
            timeout=10,
        )
        domains = []
        for line in stdout.split("\n"):
            line = line.strip()
            if line and "." in line and not line.upper().startswith("README"):
                domains.append({
                    "domain": line,
                    "crt_file": f"/etc/letsencrypt/live/{line}/cert.pem",
                    "cert_path": f"/etc/letsencrypt/live/{line}",
                })
        return sorted(domains, key=lambda d: d["domain"])

    @classmethod
    def _discover_acmesh(cls, server_id: int) -> List[Dict[str, Any]]:
        stdout, _, _ = SSHManager.run_command(
            server_id,
            (
                "find /root/.acme.sh /home/*/.acme.sh ~/.acme.sh "
                "-maxdepth 1 -mindepth 1 -type d 2>/dev/null | head -100"
            ),
            timeout=12,
        )
        domains = []
        seen: set = set()
        for line in stdout.split("\n"):
            line = line.strip().rstrip("/")
            if not line:
                continue
            domain = line.split("/")[-1]
            if "." in domain and domain not in seen and not domain.startswith("."):
                seen.add(domain)
                domains.append({
                    "domain": domain,
                    "crt_file": f"{line}/{domain}.cer",
                    "cert_path": line,
                })
        return sorted(domains, key=lambda d: d["domain"])

    # ── Renewal ───────────────────────────────────────────────

    @classmethod
    def force_renew(
        cls,
        server_id: int,
        domain: str,
        progress_callback: Optional[Callable] = None,
    ) -> Dict[str, Any]:
        """
        Renew a certificate. Dispatches to the correct cert manager.
        For Caddy, delegates to the full RenewalService workflow.
        For certbot/acme.sh, uses the native renew command.
        """
        server = get_server(server_id)
        mgr = (server.get("cert_manager") or "caddy") if server else "caddy"

        if mgr == "certbot":
            return cls._renew_certbot(server_id, domain, server, progress_callback)
        elif mgr == "acme.sh":
            return cls._renew_acmesh(server_id, domain, server, progress_callback)
        else:
            from services.renewal_service import RenewalService
            return RenewalService.force_renew(server_id, domain, progress_callback)

    @classmethod
    def _web_server_reload_cmd(cls, server: dict) -> str:
        ws = (server.get("web_server") or "nginx").lower()
        return {
            "nginx":  "systemctl reload nginx 2>&1",
            "apache": "systemctl reload apache2 2>&1",
            "caddy":  "systemctl reload caddy 2>&1",
        }.get(ws, "systemctl reload nginx 2>&1")

    @classmethod
    def _base_result(cls, server_id: int, domain: str, server: dict) -> Dict[str, Any]:
        return {
            "domain": domain,
            "server_id": server_id,
            "server_name": server.get("name", f"id:{server_id}") if server else f"id:{server_id}",
            "success": False,
            "step": "",
            "message": "",
            "backup_path": None,
            "old_fingerprint": None,
            "new_fingerprint": None,
        }

    @classmethod
    def _record_renewal(cls, server_id: int, server_name: str, domain: str, success: bool, message: str) -> None:
        try:
            execute_insert(
                """INSERT INTO renewals
                   (server_id, server_name, domain, status, result, completed_at)
                   VALUES (?, ?, ?, ?, ?, datetime('now'))""",
                (server_id, server_name, domain, "success" if success else "failed", message),
            )
        except Exception:
            pass

    @classmethod
    def _renew_certbot(
        cls,
        server_id: int,
        domain: str,
        server: dict,
        progress_callback: Optional[Callable],
    ) -> Dict[str, Any]:
        server_name = server.get("name", f"id:{server_id}") if server else f"id:{server_id}"
        result = cls._base_result(server_id, domain, server)

        if progress_callback:
            progress_callback("Running certbot renew --force-renewal...")
        result["step"] = "certbot-renew"
        log_action("ForceRenew", domain, "INFO",
                   "Starting certbot force-renewal", server_name=server_name)

        stdout, stderr, rc = SSHManager.run_command(
            server_id,
            f"certbot renew --cert-name {domain} --force-renewal 2>&1",
            timeout=120,
        )

        if rc != 0:
            result["message"] = f"certbot renew failed (exit {rc}):\n\n{stderr or stdout}"
            log_action("ForceRenew", domain, "ERROR", result["message"], server_name=server_name)
            cls._record_renewal(server_id, server_name, domain, False, result["message"])
            return result

        if progress_callback:
            progress_callback("Reloading web server...")
        result["step"] = "reload"
        SSHManager.run_command(server_id, cls._web_server_reload_cmd(server), timeout=20)

        if progress_callback:
            progress_callback("Verifying new certificate...")
        cert_file = f"/etc/letsencrypt/live/{domain}/cert.pem"
        cert_out, _, cert_rc = SSHManager.run_command(
            server_id, f"cat {cert_file} 2>/dev/null", timeout=10
        )
        if cert_rc == 0 and cert_out:
            from services.ssl_service import SSLService
            info = SSLService.parse_certificate_data(cert_out.encode())
            if info:
                result["new_fingerprint"] = info.get("fingerprint")

        result["success"] = True
        result["message"] = f"certbot renewal successful for {domain}\n\n{stdout[:500]}"
        log_action("ForceRenew", domain, "INFO", "certbot renewal succeeded", server_name=server_name)
        cls._record_renewal(server_id, server_name, domain, True, result["message"])
        return result

    @classmethod
    def _renew_acmesh(
        cls,
        server_id: int,
        domain: str,
        server: dict,
        progress_callback: Optional[Callable],
    ) -> Dict[str, Any]:
        server_name = server.get("name", f"id:{server_id}") if server else f"id:{server_id}"
        result = cls._base_result(server_id, domain, server)

        if progress_callback:
            progress_callback("Locating acme.sh...")
        result["step"] = "acmesh-locate"

        acme_bin_out, _, _ = SSHManager.run_command(
            server_id,
            "which acme.sh 2>/dev/null "
            "|| ls /root/.acme.sh/acme.sh 2>/dev/null "
            "|| ls ~/.acme.sh/acme.sh 2>/dev/null | head -1",
            timeout=8,
        )
        acme_bin = acme_bin_out.strip().split("\n")[0] if acme_bin_out.strip() else "/root/.acme.sh/acme.sh"

        if progress_callback:
            progress_callback(f"Running acme.sh --renew --force for {domain}...")
        result["step"] = "acmesh-renew"
        log_action("ForceRenew", domain, "INFO",
                   f"Starting acme.sh force-renewal via {acme_bin}", server_name=server_name)

        stdout, stderr, rc = SSHManager.run_command(
            server_id,
            f"{acme_bin} --renew -d {domain} --force 2>&1",
            timeout=120,
        )

        if rc not in (0, 2):  # acme.sh exits 2 for "already renewed recently" which is OK
            result["message"] = f"acme.sh renew failed (exit {rc}):\n\n{stderr or stdout}"
            log_action("ForceRenew", domain, "ERROR", result["message"], server_name=server_name)
            cls._record_renewal(server_id, server_name, domain, False, result["message"])
            return result

        if progress_callback:
            progress_callback("Reloading web server...")
        result["step"] = "reload"
        SSHManager.run_command(server_id, cls._web_server_reload_cmd(server), timeout=20)

        result["success"] = True
        result["message"] = f"acme.sh renewal successful for {domain}\n\n{stdout[:500]}"
        log_action("ForceRenew", domain, "INFO", "acme.sh renewal succeeded", server_name=server_name)
        cls._record_renewal(server_id, server_name, domain, True, result["message"])
        return result
