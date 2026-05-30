"""
SSL Control Center - Backup Service
Remote certificate backup via SSH. Creates tar archives of cert directories
and optionally downloads them to local storage.
"""

import os
import json
from datetime import datetime
from typing import Tuple, List, Optional

from core.ssh_manager import SSHManager
from config.settings import AppSettings, BACKUP_DIR
from database.db import log_action, execute_insert, execute


class BackupService:
    """Service for backing up and restoring remote SSL certificates."""

    @classmethod
    def _get_date_dir(cls) -> str:
        today = datetime.now().strftime("%Y-%m-%d")
        date_dir = os.path.join(BACKUP_DIR, today)
        os.makedirs(date_dir, exist_ok=True)
        return date_dir

    @classmethod
    def backup_domain(
        cls, server_id: int, server_name: str, domain: str
    ) -> Tuple[bool, str, str]:
        """
        Backup a single domain's certificates from the remote server.
        Creates a tar archive on the remote server and records the backup path.
        Returns (success, backup_path, message).
        """
        cert_path = AppSettings.get("caddy_cert_path", "")
        domain_dir = f"{cert_path}/{domain}"
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        backup_name = f"{domain}_{timestamp}.tar.gz"
        remote_backup_path = f"/tmp/{backup_name}"

        # If the cert directory doesn't exist there is nothing to back up.
        # This happens when a previous renewal deleted the dir but ACME failed.
        stdout, _, rc = SSHManager.run_command(
            server_id,
            f"test -d {domain_dir} && echo EXISTS || echo MISSING",
            timeout=5,
        )
        if "MISSING" in stdout:
            log_action("Backup", domain, "INFO",
                       "Cert directory missing — skipping backup (nothing to back up)",
                       server_name=server_name)
            return True, "", "No existing cert directory — backup skipped"

        # Create tar backup on remote
        stdout, stderr, rc = SSHManager.run_command(
            server_id,
            f"tar -czf {remote_backup_path} -C {cert_path} {domain} 2>&1",
            timeout=30,
        )
        if rc != 0:
            return False, "", f"Remote tar failed: {stderr or stdout}"

        # Record in database
        try:
            execute_insert(
                """INSERT INTO backups (server_id, server_name, domain, backup_path,
                   file_list, status, backup_type)
                   VALUES (?, ?, ?, ?, ?, 'completed', 'manual')""",
                (server_id, server_name, domain, remote_backup_path,
                 f"Remote: {remote_backup_path}"),
            )
        except Exception:
            pass

        log_action("Backup", domain, "INFO", f"Remote backup: {remote_backup_path}",
                   server_name=server_name)
        return True, remote_backup_path, f"Backup created at {remote_backup_path}"

    @classmethod
    def backup_all_domains(
        cls, server_id: int, server_name: str, domains: List[str],
        progress_callback=None,
    ) -> Tuple[int, int, List[str]]:
        """Backup multiple domains on a remote server."""
        success_count = 0
        fail_count = 0
        errors = []

        for i, domain in enumerate(domains):
            if progress_callback:
                progress_callback(f"Backing up {domain} ({i + 1}/{len(domains)})...")
            ok, path, msg = cls.backup_domain(server_id, server_name, domain)
            if ok:
                success_count += 1
            else:
                fail_count += 1
                errors.append(f"{domain}: {msg}")

        log_action("BackupAll", None, "INFO",
                   f"Backed up {success_count}/{len(domains)} domains, {fail_count} failed",
                   server_name=server_name)
        return success_count, fail_count, errors

    @classmethod
    def restore_backup(
        cls, server_id: int, server_name: str, backup_path: str, domain: str
    ) -> Tuple[bool, str]:
        """
        Restore a domain's certificates from a remote tar backup.
        """
        cert_path = AppSettings.get("caddy_cert_path", "")
        domain_dir = f"{cert_path}/{domain}"

        # Remove existing directory
        SSHManager.run_command(server_id, f"rm -rf {domain_dir} 2>&1")

        # Extract backup
        stdout, stderr, rc = SSHManager.run_command(
            server_id,
            f"tar -xzf {backup_path} -C {cert_path} 2>&1",
            timeout=30,
        )
        if rc != 0:
            return False, f"Restore failed: {stderr or stdout}"

        log_action("Restore", domain, "INFO", f"Restored from {backup_path}",
                   server_name=server_name)
        return True, f"Restored {domain} from {backup_path}"

    @classmethod
    def list_backups(cls) -> List[dict]:
        rows = execute("SELECT * FROM backups ORDER BY created_at DESC")
        return [dict(r) for r in rows]

    @classmethod
    def get_backups_for_domain(cls, domain: str) -> List[dict]:
        rows = execute(
            "SELECT * FROM backups WHERE domain = ? ORDER BY created_at DESC",
            (domain,),
        )
        return [dict(r) for r in rows]