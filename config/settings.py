"""
SSL Control Center - Application Settings
Centralized configuration with database-backed persistence.
All data directories are in %%APPDATA%%\\SSLControlCenter for persistence.
"""

import os
import sys

def _get_appdata_dir() -> str:
    appdata = os.environ.get("APPDATA", os.path.expanduser("~"))
    path = os.path.join(appdata, "SSLControlCenter")
    os.makedirs(path, exist_ok=True)
    return path

APP_DATA_DIR = _get_appdata_dir()
BACKUP_DIR = os.path.join(APP_DATA_DIR, "backups")
LOG_DIR = os.path.join(APP_DATA_DIR, "logs")
EXPORT_DIR = os.path.join(APP_DATA_DIR, "exports")

for _d in [BACKUP_DIR, LOG_DIR, EXPORT_DIR]:
    os.makedirs(_d, exist_ok=True)

CADDY_CERT_PATH_DEFAULT = (
    "/var/lib/caddy/.local/share/caddy/certificates/"
    "acme-v02.api.letsencrypt.org-directory/"
)
CADDY_RELOAD_CMD = "systemctl reload caddy"
CADDY_RESTART_CMD = "systemctl restart caddy"
CADDY_VALIDATE_CMD = "caddy validate"


class AppSettings:
    _instance = None

    def __new__(cls):
        if cls._instance is None:
            cls._instance = super().__new__(cls)
        return cls._instance

    @staticmethod
    def get(key: str, default: str = "") -> str:
        try:
            from database.db import get_setting
            val = get_setting(key)
            if val:
                return val
        except Exception:
            pass
        env_val = os.environ.get(f"SSLCC_{key.upper()}", "")
        if env_val:
            return env_val
        defaults = {
            "caddy_cert_path": CADDY_CERT_PATH_DEFAULT,
            "caddy_reload_command": CADDY_RELOAD_CMD,
            "caddy_restart_command": CADDY_RESTART_CMD,
            "caddy_validate_command": CADDY_VALIDATE_CMD,
            "alert_threshold_days": "30",
            "monitoring_interval": "daily",
            "backup_retention_days": "90",
            "desktop_notifications": "true",
        }
        return defaults.get(key, default)

    @staticmethod
    def set(key: str, value: str) -> None:
        try:
            from database.db import set_setting
            set_setting(key, value)
        except Exception as e:
            print(f"[Settings] Failed to persist {key}: {e}", file=sys.stderr)

    @staticmethod
    def all_settings() -> dict:
        try:
            from database.db import get_all_settings
            return get_all_settings()
        except Exception:
            return {}


def get_caddy_cert_path() -> str:
    return AppSettings.get("caddy_cert_path", CADDY_CERT_PATH_DEFAULT)


def get_alert_threshold() -> int:
    return int(AppSettings.get("alert_threshold_days", "30"))