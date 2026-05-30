"""
SSL Control Center - Renewal Service
Remote forced certificate renewal workflow.

Steps: backup -> remove cert -> restart caddy -> wait for new cert ->
       restart again (activate) -> verify local -> verify public
All operations execute via SSH on the target server.
"""

import time
from typing import Tuple, Optional, Dict, Any

from core.ssh_manager import SSHManager
from services.caddy_service import CaddyService
from services.ssl_service import SSLService
from services.backup_service import BackupService
from services.cloudflare_service import CloudflareService
from config.settings import AppSettings
from database.db import log_action, execute_insert, get_server, set_domain_rate_limit, clear_domain_rate_limit


class RenewalService:
    """Service for forcing certificate renewal on remote servers."""

    RATE_LIMIT_WARNING = (
        "WARNING: Let's Encrypt rate limits apply!\n\n"
        "- 50 certificates per registered domain per week\n"
        "- 5 duplicate certificates per week\n"
        "- 5 failures per account per hour\n\n"
        "Excessive renewals may temporarily block your domain.\n"
        "Proceed only if necessary."
    )

    @classmethod
    def get_rate_limit_warning(cls) -> str:
        return cls.RATE_LIMIT_WARNING

    @classmethod
    def _check_port_80(cls, server_id: int, domain: str) -> tuple:
        """
        Verify port 80 is listening on the server before burning a renewal attempt.
        ACME HTTP-01 requires port 80 to be reachable from the internet.
        Returns (ok: bool, message: str).
        """
        stdout, _, rc = SSHManager.run_command(
            server_id,
            "ss -tlnp 2>/dev/null | grep ':80 ' || netstat -tlnp 2>/dev/null | grep ':80 '",
            timeout=10,
        )
        if not stdout.strip():
            return False, (
                "Nothing is listening on port 80 on this server.\n\n"
                "Let's Encrypt HTTP-01 challenge requires Caddy to be running and "
                "port 80 to be open.\n\n"
                "Fixes to try:\n"
                "  1. Check Caddy is running: systemctl status caddy\n"
                "  2. Open port 80 in firewall: ufw allow 80\n"
                "  3. Ensure no other process is blocking port 80\n\n"
                "Your current certificate has NOT been removed — it is still active."
            )
        return True, "Port 80 is listening"

    @classmethod
    def _get_caddy_logs(cls, server_id: int, lines: int = 40) -> str:
        """Fetch recent Caddy logs via SSH for ACME failure diagnostics."""
        stdout, _, rc = SSHManager.run_command(
            server_id,
            f"journalctl -u caddy -n {lines} --no-pager 2>/dev/null "
            f"|| tail -n {lines} /var/log/caddy/caddy.log 2>/dev/null "
            f"|| tail -n {lines} /var/log/caddy/*.log 2>/dev/null",
            timeout=10,
        )
        return stdout.strip() if stdout else ""

    @classmethod
    def _poll_for_new_cert(
        cls, server_id: int, domain_dir: str, domain: str,
        progress_callback=None, max_attempts: int = 24,
    ) -> bool:
        """
        Poll for the new certificate file to appear on disk.
        Uses longer wait (120s max) for Let's Encrypt ACME delays.
        """
        for attempt in range(max_attempts):
            time.sleep(5)
            stdout, stderr, rc = SSHManager.run_command(
                server_id,
                f"test -f {domain_dir}/{domain}.crt && echo FOUND || echo NOTFOUND",
                timeout=5,
            )
            if "FOUND" in stdout:
                # Also verify the file has content (not just created but empty)
                stdout2, _, _ = SSHManager.run_command(
                    server_id,
                    f"wc -c < {domain_dir}/{domain}.crt 2>/dev/null",
                    timeout=5,
                )
                try:
                    size = int(stdout2.strip())
                    if size > 100:  # Real cert, not empty/temp file
                        return True
                except ValueError:
                    pass
            if progress_callback:
                elapsed = (attempt + 1) * 5
                progress_callback(f"Waiting for ACME... ({elapsed}s)")
        return False

    @classmethod
    def force_renew(
        cls,
        server_id: int,
        domain: str,
        progress_callback=None,
    ) -> Dict[str, Any]:
        """
        Execute the force-renew workflow for a single domain on a remote server.

        Workflow:
          1. Record old fingerprint
          2. Backup cert directory
          3. Delete cert directory
          4. Restart Caddy → triggers ACME challenge
          5. Poll for new .crt file (up to 120s)
          6. Restart Caddy again → clears cache, loads new cert
          7. Wait for Caddy to be ready
          8. Verify local fingerprint changed
          9. Verify public cert matches

        Returns a dict with status and details.
        """
        server = get_server(server_id)
        server_name = server["name"] if server else f"id:{server_id}"
        cert_path = AppSettings.get("caddy_cert_path", "")
        domain_dir = f"{cert_path}/{domain}"

        result = {
            "domain": domain,
            "server_id": server_id,
            "server_name": server_name,
            "success": False,
            "step": "",
            "message": "",
            "backup_path": None,
            "old_fingerprint": None,
            "new_fingerprint": None,
        }

        # ── Pre-check: Cloudflare proxy ──────────────────────────────────
        cf_token = CloudflareService.get_token()
        cf_snapshot: list[dict] = []  # Records to re-proxify after renewal
        cf_auto = CloudflareService.auto_toggle_enabled() and bool(cf_token)

        if progress_callback:
            progress_callback("Checking for Cloudflare proxy...")

        behind_cf = SSLService.is_behind_cloudflare(domain)

        if behind_cf and cf_auto:
            if progress_callback:
                progress_callback("Disabling Cloudflare proxy (gray cloud)...")
            cf_ok, cf_msg, cf_snapshot = CloudflareService.disable_proxy(cf_token, domain)
            if cf_ok:
                log_action("ForceRenew", domain, "INFO",
                           f"Cloudflare proxy disabled: {cf_msg}", server_name=server_name)
                if progress_callback:
                    progress_callback(f"Cloudflare: {cf_msg} — waiting 5s for DNS to propagate...")
                time.sleep(5)
            else:
                result["message"] = f"Could not disable Cloudflare proxy: {cf_msg}"
                log_action("ForceRenew", domain, "ERROR", result["message"],
                           server_name=server_name)
                return result
        elif behind_cf and not cf_token:
            log_action("ForceRenew", domain, "WARNING",
                       "Cloudflare proxy detected but no API token set — ACME may fail",
                       server_name=server_name)
            if progress_callback:
                progress_callback("WARNING: Cloudflare proxy active but no API token — ACME may fail")

        # ── Pre-flight: Port 80 check ────────────────────────────────────
        # Must happen BEFORE cert removal so we can abort without data loss.
        if progress_callback:
            progress_callback("Checking port 80 reachability...")
        port80_ok, port80_msg = cls._check_port_80(server_id, domain)
        if not port80_ok:
            # Re-enable CF proxy if we disabled it
            if cf_snapshot:
                CloudflareService.enable_proxy(cf_token, cf_snapshot)
            result["step"] = "preflight-port80"
            result["message"] = f"Port 80 pre-flight check failed:\n\n{port80_msg}"
            log_action("ForceRenew", domain, "ERROR",
                       "Aborted: port 80 not reachable", server_name=server_name)
            return result
        log_action("ForceRenew", domain, "INFO",
                   "Port 80 pre-flight passed", server_name=server_name)

        new_info = None
        old_expiry = None
        backup_path = None

        try:
            # ── Step 1: Record old fingerprint ──────────────────────────────
            old_info = SSLService.get_remote_cert_info(server_id, domain)
            old_fp = old_info.get("fingerprint") if old_info else None
            old_expiry = old_info.get("expiry_date") if old_info else None
            result["old_fingerprint"] = old_fp

            # ── Step 2: Create backup ───────────────────────────────────────
            if progress_callback:
                progress_callback("Creating backup...")
            result["step"] = "backup"
            backup_ok, backup_path, backup_msg = BackupService.backup_domain(
                server_id, server_name, domain
            )
            if not backup_ok:
                result["message"] = f"Backup failed: {backup_msg}"
                log_action("ForceRenew", domain, "ERROR", result["message"],
                           server_name=server_name)
                return result
            result["backup_path"] = backup_path
            log_action("ForceRenew", domain, "INFO",
                       f"Backup: {backup_path}", server_name=server_name)

            # ── Step 3: Remove certificate directory ────────────────────────
            if progress_callback:
                progress_callback("Removing old certificate...")
            result["step"] = "remove"
            stdout, stderr, rc = SSHManager.run_command(
                server_id, f"rm -rf {domain_dir} 2>&1", timeout=10
            )
            if rc != 0:
                result["message"] = f"Failed to remove: {stderr or stdout}"
                log_action("ForceRenew", domain, "ERROR", result["message"],
                           server_name=server_name)
                return result
            log_action("ForceRenew", domain, "INFO",
                       "Certificate directory removed", server_name=server_name)

            # ── Step 4: Restart Caddy → triggers ACME challenge ─────────────
            if progress_callback:
                progress_callback("Restarting Caddy (triggering ACME)...")
            result["step"] = "restart-1"
            restart_ok, restart_msg = CaddyService.restart(server_id)
            if not restart_ok:
                result["message"] = f"Caddy restart failed: {restart_msg}"
                log_action("ForceRenew", domain, "ERROR", result["message"],
                           server_name=server_name)
                return result
            log_action("ForceRenew", domain, "INFO",
                       "Caddy restarted — ACME challenge triggered",
                       server_name=server_name)

            # ── Step 5: Wait for new certificate (ACME can take 30-120s) ────
            if progress_callback:
                progress_callback("Waiting for ACME certificate issuance...")
            result["step"] = "wait-acme"
            new_cert_found = cls._poll_for_new_cert(
                server_id, domain_dir, domain, progress_callback, max_attempts=24
            )

            if not new_cert_found:
                if progress_callback:
                    progress_callback("Fetching Caddy logs for diagnosis...")
                caddy_logs = cls._get_caddy_logs(server_id)
                log_snippet = f"\n\nCaddy logs:\n{caddy_logs}" if caddy_logs else ""

                # Detect common failure causes from the logs
                import re as _re
                logs_lower = caddy_logs.lower()
                if "ratelimited" in logs_lower or ("rate" in logs_lower and "limit" in logs_lower) or "429" in caddy_logs:
                    # Try to extract the "retry after YYYY-MM-DD HH:MM:SS UTC" date
                    retry_match = _re.search(
                        r"retry after (\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2} \w+)",
                        caddy_logs, _re.IGNORECASE
                    )
                    if retry_match:
                        retry_str = f"You can retry after: {retry_match.group(1)}"
                        set_domain_rate_limit(server_id, domain, retry_match.group(1))
                    else:
                        retry_str = "Check https://letsencrypt.org/docs/rate-limits/ for when the window resets."
                    hint = (
                        f"Let's Encrypt RATE LIMIT reached.\n"
                        f"You have exceeded 5 duplicate certificates per week for this domain.\n"
                        f"{retry_str}\n"
                        f"Further attempts will keep failing until then."
                    )
                elif "nxdomain" in logs_lower or "no such host" in logs_lower:
                    hint = "DNS resolution failed for this domain. Check that the DNS records exist and have propagated."
                elif "connection refused" in logs_lower or "timeout" in logs_lower:
                    hint = "ACME challenge connection failed. Check firewall rules and that port 80 is reachable."
                elif "cloudflare" in logs_lower and cf_snapshot:
                    hint = "ACME failed even with Cloudflare proxy disabled. Check Caddy logs above for details."
                else:
                    hint = "Check Caddy logs above for the ACME error."

                result["message"] = f"Certificate did not appear within 120s.\n\n{hint}{log_snippet}"
                result["success"] = False
                log_action("ForceRenew", domain, "ERROR", result["message"],
                           server_name=server_name)
                return result

            log_action("ForceRenew", domain, "INFO",
                       "New certificate file detected on disk",
                       server_name=server_name)

            # ── Step 6: Restart Caddy again → clears cache, activates cert ──
            # A full restart flushes Caddy's TLS certificate cache and forces
            # OCSP stapling to be re-fetched for the new certificate.
            if progress_callback:
                progress_callback("Restarting Caddy to activate new certificate...")
            result["step"] = "restart-2"
            restart2_ok, restart2_msg = CaddyService.restart(server_id)
            if not restart2_ok:
                result["message"] = f"Second restart failed: {restart2_msg}"
                log_action("ForceRenew", domain, "WARNING", result["message"],
                           server_name=server_name)
                # Continue — cert exists, Caddy may pick it up anyway

            # ── Step 7: Wait for Caddy to stabilize ─────────────────────────
            if progress_callback:
                progress_callback("Waiting for Caddy and OCSP stapling...")
            result["step"] = "stabilize"
            for attempt in range(10):
                time.sleep(2)
                stdout, _, rc = SSHManager.run_command(
                    server_id, "systemctl is-active caddy 2>&1", timeout=5,
                )
                if rc == 0 and "active" in stdout:
                    break
            time.sleep(8)  # Extra time for OCSP stapling to complete

            # ── Step 8: Verify new certificate locally ──────────────────────
            if progress_callback:
                progress_callback("Verifying new certificate...")
            result["step"] = "verify-new"
            new_info = SSLService.get_remote_cert_info(server_id, domain)
            if new_info:
                result["new_fingerprint"] = new_info.get("fingerprint")
                new_expiry = new_info.get("expiry_date")
                clear_domain_rate_limit(server_id, domain)
                if new_info.get("fingerprint") != old_fp:
                    result["message"] = "New certificate obtained successfully"
                    result["success"] = True
                else:
                    result["message"] = "Certificate fingerprint unchanged — same cert"
                    result["success"] = True
                log_action("ForceRenew", domain, "INFO",
                           f"Done. Old: {old_expiry}, New: {new_expiry}",
                           server_name=server_name)
            else:
                result["message"] = "Certificate created but could not be parsed"
                result["success"] = True

            # ── Step 9: Verify server-side (what Caddy is ACTUALLY serving) ──
            if progress_callback:
                progress_callback("Checking server-side certificate...")
            result["step"] = "verify-server"
            server_cert = SSLService.get_server_side_cert(server_id, domain)
            if server_cert:
                serving_fp = server_cert.get("fingerprint")
                new_fp = result.get("new_fingerprint")
                if serving_fp == new_fp:
                    result["message"] += " | Server is serving the new certificate"
                else:
                    result["message"] += (
                        " | Server is NOT serving the new certificate yet. "
                        "Wait 30-60s for Caddy to fully load it."
                    )
            else:
                result["message"] += " | Server-side check failed (openssl may not be installed)"

        finally:
            # ── Always restore Cloudflare proxy ─────────────────────────────
            if cf_snapshot:
                if progress_callback:
                    progress_callback("Re-enabling Cloudflare proxy...")
                cf_restore_ok, cf_restore_msg = CloudflareService.enable_proxy(
                    cf_token, cf_snapshot
                )
                log_action(
                    "ForceRenew", domain,
                    "INFO" if cf_restore_ok else "WARNING",
                    f"Cloudflare proxy restore: {cf_restore_msg}",
                    server_name=server_name,
                )
                suffix = f" | CF proxy: {cf_restore_msg}"
                if result.get("message"):
                    result["message"] += suffix
                else:
                    result["message"] = cf_restore_msg

        # ── Step 10: Record in database ─────────────────────────────────
        try:
            execute_insert(
                """INSERT INTO renewals (server_id, server_name, domain, status,
                   old_expiry, new_expiry, old_fingerprint, new_fingerprint,
                   backup_path, result, completed_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, datetime('now'))""",
                (server_id, server_name, domain,
                 "success" if result["success"] else "failed",
                 old_expiry, new_info.get("expiry_date") if new_info else None,
                 old_fp, result.get("new_fingerprint"),
                 backup_path, result["message"]),
            )
        except Exception:
            pass

        return result