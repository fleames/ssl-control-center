"""
SSL Control Center - Monitoring Service
Per-server background monitoring of SSL certificates with alerting.
"""

import sys
import time
import threading
from typing import Optional, Callable, List, Dict, Any

import requests

from core.ssh_manager import SSHManager
from services.ssl_service import SSLService
from services.caddy_service import CaddyService
from services.cert_manager_service import CertManagerService
from services.cloudflare_service import CloudflareService
from config.settings import AppSettings
from database.db import (
    log_action, get_setting, get_all_domains, get_all_servers,
    upsert_domain, get_domain_summary, execute_one,
)


class MonitoringService:
    """Background service for monitoring SSL health across all servers."""

    _instance = None
    _running = False
    _thread = None
    _callbacks: List[Callable] = []

    def __new__(cls):
        if cls._instance is None:
            cls._instance = super().__new__(cls)
        return cls._instance

    @classmethod
    def add_callback(cls, callback: Callable[[str, str, str, str], None]) -> None:
        """Register a callback: callback(level, server_name, domain, message)."""
        if callback not in cls._callbacks:
            cls._callbacks.append(callback)

    @classmethod
    def remove_callback(cls, callback: Callable) -> None:
        if callback in cls._callbacks:
            cls._callbacks.remove(callback)

    @classmethod
    def _notify_callbacks(cls, level: str, server_name: str, domain: str, message: str) -> None:
        for cb in cls._callbacks:
            try:
                cb(level, server_name, domain, message)
            except Exception:
                pass

    @classmethod
    def send_discord_webhook(cls, message: str) -> bool:
        url = get_setting("discord_webhook_url", "")
        if not url:
            return False
        try:
            payload = {"content": message[:2000], "username": "SSL Control Center"}
            resp = requests.post(url, json=payload, timeout=10)
            return resp.status_code == 204
        except Exception:
            return False

    @classmethod
    def _check_server_domains(cls, server_id: int, server_name: str) -> List[Dict[str, Any]]:
        """Check all domains on a single server."""
        threshold = int(get_setting("alert_threshold_days", "30"))
        alerts = []

        domains = CertManagerService.discover_domains(server_id)
        if not domains:
            return alerts

        # Build CF proxy map once per server check (single bulk API call)
        cf_token = CloudflareService.get_token()
        domain_names = [d["domain"] for d in domains]
        cf_proxy_map: dict[str, bool | None] = {}
        if cf_token:
            cf_proxy_map = CloudflareService.get_proxy_status_bulk(cf_token, domain_names)

        for dom in domains:
            domain = dom["domain"]
            try:
                local_info = SSLService.get_remote_cert_info(
                    server_id, domain, cert_file=dom.get("crt_file")
                )
                if not local_info:
                    alerts.append({
                        "level": "ERROR", "server_name": server_name,
                        "domain": domain, "message": "No certificate found",
                    })
                    upsert_domain(
                        domain=domain, server_id=server_id, server_name=server_name,
                        cert_path=dom.get("cert_path"), local_status="error",
                    )
                    continue

                days = local_info.get("days_remaining", 0)
                if days <= 0:
                    alerts.append({
                        "level": "ERROR", "server_name": server_name,
                        "domain": domain,
                        "message": f"CERTIFICATE EXPIRED ({abs(days)} days ago)",
                    })
                elif days <= threshold:
                    alerts.append({
                        "level": "WARNING", "server_name": server_name,
                        "domain": domain,
                        "message": f"Expires in {days} days",
                    })

                # Determine public/CF status
                cf_proxied = cf_proxy_map.get(domain)  # True/False/None
                if cf_proxied is True:
                    public_status = "cloudflare"
                    mismatch = 0
                elif cf_proxied is False:
                    public_status = "direct"
                    mismatch = 0
                else:
                    # No CF token or domain not in CF — fall back to SSL check
                    pub_info = SSLService.get_public_cert_info(domain)
                    pub_issuer = (pub_info.get("issuer", "") or "").lower() if pub_info else ""
                    if not pub_info or pub_info.get("status") == "error":
                        public_status = "error"
                        mismatch = 0
                    elif "cloudflare" in pub_issuer:
                        public_status = "cloudflare"
                        mismatch = 0
                    elif pub_info.get("fingerprint") == local_info.get("fingerprint"):
                        public_status = "healthy"
                        mismatch = 0
                    else:
                        public_status = "mismatch"
                        mismatch = 1

                upsert_domain(
                    domain=domain, server_id=server_id, server_name=server_name,
                    cert_path=dom.get("cert_path"),
                    issuer=local_info.get("issuer"),
                    subject=local_info.get("subject"),
                    sans=", ".join(local_info.get("sans", [])),
                    fingerprint=local_info.get("fingerprint"),
                    algorithm=local_info.get("algorithm"),
                    issued_date=local_info.get("issued_date"),
                    expiry_date=local_info.get("expiry_date"),
                    days_remaining=days,
                    local_status=local_info.get("status", "healthy"),
                    public_status=public_status, mismatch_detected=mismatch,
                )

                # Auto-renew: trigger if enabled, cert is expiring, not rate-limited,
                # and not already renewed successfully in the last 24 hours
                domain_row = execute_one(
                    "SELECT auto_renew, rate_limit_until FROM domains WHERE server_id = ? AND domain = ?",
                    (server_id, domain),
                )
                if domain_row and domain_row["auto_renew"] and days <= threshold:
                    rl = domain_row["rate_limit_until"]
                    rate_limited = False
                    if rl:
                        try:
                            from datetime import datetime, timezone
                            until = datetime.fromisoformat(rl.replace(" UTC", "+00:00"))
                            rate_limited = until > datetime.now(timezone.utc)
                        except Exception:
                            pass
                    if not rate_limited:
                        recent = execute_one(
                            """SELECT id FROM renewals WHERE domain = ? AND server_id = ?
                               AND status = 'success'
                               AND completed_at > datetime('now', '-24 hours')""",
                            (domain, server_id),
                        )
                        if not recent:
                            log_action("AutoRenew", domain, "INFO",
                                       f"Auto-renewing ({days} days left)",
                                       server_name=server_name)
                            CertManagerService.force_renew(server_id, domain)

            except Exception as e:
                alerts.append({
                    "level": "ERROR", "server_name": server_name,
                    "domain": domain, "message": f"Check failed: {e}",
                })

        return alerts

    @classmethod
    def run_check(cls) -> List[Dict[str, Any]]:
        """Execute a full monitoring check across all servers."""
        log_action("MonitorCheck", None, "INFO", "Starting global monitoring check")
        all_alerts = []

        servers = get_all_servers()
        for server in servers:
            server_id = server["id"]
            server_name = server["name"]
            try:
                alerts = cls._check_server_domains(server_id, server_name)
                all_alerts.extend(alerts)
            except Exception as e:
                all_alerts.append({
                    "level": "ERROR", "server_name": server_name,
                    "domain": "SYSTEM", "message": f"Server check failed: {e}",
                })

        log_action("MonitorCheck", None, "INFO",
                   f"Check complete. {len(all_alerts)} alert(s)")
        return all_alerts

    @classmethod
    def run_check_with_alerts(cls) -> List[Dict[str, Any]]:
        """Run check and send notifications."""
        alerts = cls.run_check()
        for alert in alerts:
            cls._notify_callbacks(
                alert["level"], alert.get("server_name", ""),
                alert["domain"], alert["message"],
            )
            if alert["level"] == "ERROR":
                cls.send_discord_webhook(
                    f"🔴 **SSL Alert**: {alert.get('server_name','')}/{alert['domain']}\n{alert['message']}"
                )
            elif alert["level"] == "WARNING":
                if get_setting("discord_warnings", "false") == "true":
                    cls.send_discord_webhook(
                        f"⚠️ **SSL Warning**: {alert.get('server_name','')}/{alert['domain']}\n{alert['message']}"
                    )
        return alerts

    @classmethod
    def _monitor_loop(cls) -> None:
        while cls._running:
            try:
                cls.run_check_with_alerts()
            except Exception as e:
                print(f"[Monitor] Error: {e}", file=sys.stderr)
            interval = cls._get_interval_seconds()
            for _ in range(min(interval, 60)):
                if not cls._running:
                    break
                time.sleep(1)

    @classmethod
    def _get_interval_seconds(cls) -> int:
        interval = get_setting("monitoring_interval", "daily")
        mapping = {"hourly": 3600, "every_6_hours": 21600, "daily": 86400}
        return mapping.get(interval, 86400)

    @classmethod
    def start(cls) -> None:
        if cls._running:
            return
        cls._running = True
        cls._thread = threading.Thread(
            target=cls._monitor_loop, daemon=True, name="SSL-Monitor"
        )
        cls._thread.start()
        log_action("MonitorService", None, "INFO", "Monitoring started")

    @classmethod
    def stop(cls) -> None:
        cls._running = False
        if cls._thread:
            cls._thread.join(timeout=5)
        cls._thread = None
        log_action("MonitorService", None, "INFO", "Monitoring stopped")

    @classmethod
    def is_running(cls) -> bool:
        return cls._running