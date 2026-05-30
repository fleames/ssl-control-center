"""
SSL Control Center - Database Module
SQLite database management with multi-server support.
"""

import sqlite3
import os
import threading
from typing import Optional, Any, List
from datetime import datetime

import sys

def _get_appdata_dir() -> str:
    """Get persistent data directory in user's AppData/Roaming."""
    appdata = os.environ.get("APPDATA", os.path.expanduser("~"))
    path = os.path.join(appdata, "SSLControlCenter")
    os.makedirs(path, exist_ok=True)
    return path

# Database lives in AppData for persistence across runs
APP_DATA_DIR = _get_appdata_dir()
DB_PATH = os.path.join(APP_DATA_DIR, "ssl.db")

# Schema is bundled next to this file (works in dev and PyInstaller)
if getattr(sys, 'frozen', False):
    # PyInstaller bundle — schema is in the extracted temp dir under database/
    BUNDLE_DIR = sys._MEIPASS
    SCHEMA_PATH = os.path.join(BUNDLE_DIR, "database", "schema.sql")
    SCHEMA_ROOT_PATH = os.path.join(BUNDLE_DIR, "schema.sql")
else:
    BUNDLE_DIR = os.path.dirname(os.path.abspath(__file__))
    SCHEMA_PATH = os.path.join(BUNDLE_DIR, "schema.sql")

SCHEMA_FALLBACK_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "schema.sql")

_local = threading.local()


def _get_connection() -> sqlite3.Connection:
    if not hasattr(_local, "conn") or _local.conn is None:
        _local.conn = sqlite3.connect(DB_PATH)
        _local.conn.row_factory = sqlite3.Row
        _local.conn.execute("PRAGMA journal_mode=WAL")
        _local.conn.execute("PRAGMA foreign_keys=ON")
    return _local.conn


def initialize_database() -> None:
    """Create tables if they don't exist. Uses bundled schema.sql."""
    conn = _get_connection()
    for schema_file in [SCHEMA_PATH, SCHEMA_FALLBACK_PATH]:
        if os.path.exists(schema_file):
            with open(schema_file, "r", encoding="utf-8") as f:
                schema_sql = f.read()
            conn.executescript(schema_sql)
            conn.commit()
            break
    # Migrations for columns added after initial schema
    _migrate(conn)


def _migrate(conn: sqlite3.Connection) -> None:
    """Add new columns to existing databases without breaking old installs."""
    migrations = [
        "ALTER TABLE domains ADD COLUMN rate_limit_until TEXT",
        "ALTER TABLE domains ADD COLUMN auto_renew INTEGER DEFAULT 0",
        "ALTER TABLE servers ADD COLUMN cert_manager TEXT DEFAULT 'caddy'",
        "ALTER TABLE servers ADD COLUMN web_server TEXT DEFAULT 'caddy'",
        "ALTER TABLE servers ADD COLUMN jump_host TEXT DEFAULT ''",
        "ALTER TABLE servers ADD COLUMN jump_port INTEGER DEFAULT 22",
        "ALTER TABLE servers ADD COLUMN jump_user TEXT DEFAULT ''",
    ]
    for sql in migrations:
        try:
            conn.execute(sql)
            conn.commit()
        except sqlite3.OperationalError:
            pass  # Column already exists


def execute(sql: str, params: tuple = (), fetch: bool = True) -> Optional[Any]:
    conn = _get_connection()
    cursor = conn.execute(sql, params)
    conn.commit()
    if fetch:
        return cursor.fetchall()
    return None


def execute_one(sql: str, params: tuple = ()) -> Optional[sqlite3.Row]:
    conn = _get_connection()
    cursor = conn.execute(sql, params)
    conn.commit()
    return cursor.fetchone()


def execute_insert(sql: str, params: tuple = ()) -> int:
    conn = _get_connection()
    cursor = conn.execute(sql, params)
    conn.commit()
    return cursor.lastrowid


def log_action(
    action: str,
    domain: Optional[str] = None,
    level: str = "INFO",
    result: Optional[str] = None,
    details: Optional[str] = None,
    server_name: Optional[str] = None,
) -> None:
    execute_insert(
        """INSERT INTO logs (action, domain, level, result, details, server_name)
           VALUES (?, ?, ?, ?, ?, ?)""",
        (action, domain, level, result, details, server_name),
    )


# ── Settings ─────────────────────────────────────────────────────────────

def get_setting(key: str, default: str = "") -> str:
    row = execute_one("SELECT value FROM settings WHERE key = ?", (key,))
    if row:
        return row["value"]
    return default


def set_setting(key: str, value: str) -> None:
    execute(
        """INSERT INTO settings (key, value, updated_at)
           VALUES (?, ?, datetime('now'))
           ON CONFLICT(key) DO UPDATE SET value = excluded.value,
           updated_at = datetime('now')""",
        (key, value),
    )


def get_all_settings() -> dict:
    rows = execute("SELECT key, value FROM settings")
    return {row["key"]: row["value"] for row in rows}


# ── Servers ──────────────────────────────────────────────────────────────

def add_server(
    name: str,
    hostname: str,
    ip_address: Optional[str] = None,
    ssh_port: int = 22,
    username: str = "root",
    auth_type: str = "password",
    encrypted_credential: Optional[str] = None,
    tags: Optional[str] = None,
    notes: Optional[str] = None,
    cert_manager: str = "caddy",
    web_server: str = "caddy",
    jump_host: str = "",
    jump_port: int = 22,
    jump_user: str = "",
) -> int:
    return execute_insert(
        """INSERT INTO servers (name, hostname, ip_address, ssh_port, username,
           auth_type, encrypted_credential, tags, notes,
           cert_manager, web_server, jump_host, jump_port, jump_user)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (name, hostname, ip_address or "", ssh_port, username,
         auth_type, encrypted_credential or "", tags or "", notes or "",
         cert_manager, web_server, jump_host, jump_port, jump_user),
    )


def get_all_servers() -> List[dict]:
    rows = execute("SELECT * FROM servers ORDER BY name ASC")
    return [dict(r) for r in rows]


def get_server(server_id: int) -> Optional[dict]:
    row = execute_one("SELECT * FROM servers WHERE id = ?", (server_id,))
    if row:
        return dict(row)
    return None


def get_server_by_name(name: str) -> Optional[dict]:
    row = execute_one("SELECT * FROM servers WHERE name = ?", (name,))
    if row:
        return dict(row)
    return None


def update_server(
    server_id: int,
    name: str,
    hostname: str,
    ip_address: Optional[str] = None,
    ssh_port: int = 22,
    username: str = "root",
    auth_type: str = "password",
    encrypted_credential: Optional[str] = None,
    tags: Optional[str] = None,
    notes: Optional[str] = None,
    cert_manager: str = "caddy",
    web_server: str = "caddy",
    jump_host: str = "",
    jump_port: int = 22,
    jump_user: str = "",
) -> None:
    execute(
        """UPDATE servers SET name = ?, hostname = ?, ip_address = ?,
           ssh_port = ?, username = ?, auth_type = ?,
           encrypted_credential = COALESCE(NULLIF(?, ''), encrypted_credential),
           tags = ?, notes = ?,
           cert_manager = ?, web_server = ?,
           jump_host = ?, jump_port = ?, jump_user = ?,
           updated_at = datetime('now')
           WHERE id = ?""",
        (name, hostname, ip_address or "", ssh_port, username, auth_type,
         encrypted_credential or "", tags or "", notes or "",
         cert_manager, web_server, jump_host, jump_port, jump_user,
         server_id),
    )


def delete_server(server_id: int) -> None:
    execute("DELETE FROM servers WHERE id = ?", (server_id,))
    execute("DELETE FROM domains WHERE server_id = ?", (server_id,))
    execute("DELETE FROM certificates WHERE server_id = ?", (server_id,))


def update_server_connection_status(server_id: int, status: str) -> None:
    execute(
        """UPDATE servers SET connection_status = ?,
           last_connected = CASE WHEN ? = 'connected' THEN datetime('now')
           ELSE last_connected END,
           updated_at = datetime('now') WHERE id = ?""",
        (status, status, server_id),
    )


def get_servers_with_status() -> List[dict]:
    return get_all_servers()


# ── Domains ──────────────────────────────────────────────────────────────

def upsert_domain(
    domain: str,
    server_id: Optional[int] = None,
    server_name: Optional[str] = None,
    cert_path: Optional[str] = None,
    issuer: Optional[str] = None,
    subject: Optional[str] = None,
    sans: Optional[str] = None,
    fingerprint: Optional[str] = None,
    algorithm: Optional[str] = None,
    issued_date: Optional[str] = None,
    expiry_date: Optional[str] = None,
    days_remaining: Optional[int] = None,
    local_status: str = "unknown",
    public_status: str = "unknown",
    public_fingerprint: Optional[str] = None,
    mismatch_detected: int = 0,
) -> None:
    execute(
        """INSERT INTO domains (
               server_id, server_name, domain, cert_path, issuer, subject,
               sans, fingerprint, algorithm, issued_date, expiry_date,
               days_remaining, local_status, public_status, public_fingerprint,
               mismatch_detected, last_checked, updated_at
           ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, datetime('now'), datetime('now'))
           ON CONFLICT(server_id, domain) DO UPDATE SET
               server_name = excluded.server_name,
               cert_path = excluded.cert_path,
               issuer = excluded.issuer,
               subject = excluded.subject,
               sans = excluded.sans,
               fingerprint = excluded.fingerprint,
               algorithm = excluded.algorithm,
               issued_date = excluded.issued_date,
               expiry_date = excluded.expiry_date,
               days_remaining = excluded.days_remaining,
               local_status = excluded.local_status,
               public_status = excluded.public_status,
               public_fingerprint = excluded.public_fingerprint,
               mismatch_detected = excluded.mismatch_detected,
               last_checked = datetime('now'),
               updated_at = datetime('now')""",
        (server_id, server_name, domain, cert_path, issuer, subject,
         sans, fingerprint, algorithm, issued_date, expiry_date,
         days_remaining, local_status, public_status, public_fingerprint,
         mismatch_detected),
    )


def get_all_domains(server_id: Optional[int] = None) -> List[dict]:
    if server_id:
        rows = execute(
            "SELECT * FROM domains WHERE server_id = ? ORDER BY days_remaining ASC",
            (server_id,),
        )
    else:
        rows = execute("SELECT * FROM domains ORDER BY days_remaining ASC")
    return [dict(r) for r in rows]


def set_domain_auto_renew(server_id: int, domain: str, enabled: bool) -> None:
    execute(
        "UPDATE domains SET auto_renew = ? WHERE server_id = ? AND domain = ?",
        (1 if enabled else 0, server_id, domain),
    )


def set_domain_rate_limit(server_id: int, domain: str, until: str) -> None:
    execute(
        "UPDATE domains SET rate_limit_until = ? WHERE server_id = ? AND domain = ?",
        (until, server_id, domain),
    )


def clear_domain_rate_limit(server_id: int, domain: str) -> None:
    execute(
        "UPDATE domains SET rate_limit_until = NULL WHERE server_id = ? AND domain = ?",
        (server_id, domain),
    )


def get_expiring_domain_count(threshold_days: int = 30) -> int:
    row = execute_one(
        "SELECT COUNT(*) as c FROM domains WHERE days_remaining IS NOT NULL AND days_remaining <= ? AND days_remaining >= 0",
        (threshold_days,),
    )
    return row["c"] if row else 0


def get_recent_renewals(limit: int = 300, server_id: int = None) -> List[dict]:
    if server_id:
        rows = execute(
            "SELECT * FROM renewals WHERE server_id = ? ORDER BY completed_at DESC LIMIT ?",
            (server_id, limit),
        )
    else:
        rows = execute(
            "SELECT * FROM renewals ORDER BY completed_at DESC LIMIT ?",
            (limit,),
        )
    return [dict(r) for r in (rows or [])]


def get_domain(domain: str, server_id: Optional[int] = None) -> Optional[dict]:
    if server_id:
        row = execute_one(
            "SELECT * FROM domains WHERE domain = ? AND server_id = ?",
            (domain, server_id),
        )
    else:
        row = execute_one("SELECT * FROM domains WHERE domain = ?", (domain,))
    if row:
        return dict(row)
    return None


def get_domain_summary(server_id: Optional[int] = None) -> dict:
    threshold = int(get_setting("alert_threshold_days", "30"))
    if server_id:
        rows = execute(
            "SELECT days_remaining, local_status, public_status FROM domains WHERE server_id = ?",
            (server_id,),
        )
    else:
        rows = execute(
            "SELECT days_remaining, local_status, public_status FROM domains"
        )
    total = len(rows)
    healthy = 0
    expiring_soon = 0
    expired = 0
    mismatch = 0
    for row in rows:
        dr = row["days_remaining"]
        if dr is not None:
            if dr <= 0:
                expired += 1
            elif dr <= threshold:
                expiring_soon += 1
            else:
                healthy += 1
        if row["local_status"] == "error" or row["public_status"] == "error":
            mismatch += 1
    return {
        "total": total,
        "healthy": healthy,
        "expiring_soon": expiring_soon,
        "expired": expired,
        "mismatch": mismatch,
    }


def get_global_summary() -> dict:
    """Summary across ALL servers."""
    server_rows = execute("SELECT COUNT(*) as cnt FROM servers")
    total_servers = server_rows[0]["cnt"] if server_rows else 0
    domain_summary = get_domain_summary()
    domain_summary["total_servers"] = total_servers
    return domain_summary


# ── Alerts ───────────────────────────────────────────────────────────────

def insert_alert(
    server_id: Optional[int],
    server_name: Optional[str],
    domain: Optional[str],
    alert_type: str,
    level: str,
    message: str,
    channels: Optional[str] = None,
) -> int:
    return execute_insert(
        """INSERT INTO alerts (server_id, server_name, domain, alert_type,
           level, message, channels) VALUES (?, ?, ?, ?, ?, ?, ?)""",
        (server_id, server_name, domain, alert_type, level, message, channels),
    )


def get_recent_alerts(limit: int = 50) -> List[dict]:
    rows = execute(
        "SELECT * FROM alerts ORDER BY created_at DESC LIMIT ?",
        (limit,),
    )
    return [dict(r) for r in rows]


# ── Logs ─────────────────────────────────────────────────────────────────

def get_recent_logs(limit: int = 200) -> List[dict]:
    rows = execute(
        "SELECT * FROM logs ORDER BY timestamp DESC LIMIT ?",
        (limit,),
    )
    return [dict(r) for r in rows]


def get_logs_for_server(server_name: str, limit: int = 100) -> List[dict]:
    rows = execute(
        "SELECT * FROM logs WHERE server_name = ? ORDER BY timestamp DESC LIMIT ?",
        (server_name, limit),
    )
    return [dict(r) for r in rows]