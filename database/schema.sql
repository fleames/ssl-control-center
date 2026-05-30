-- SSL Control Center Database Schema

CREATE TABLE IF NOT EXISTS servers (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL UNIQUE,
    hostname TEXT NOT NULL,
    ip_address TEXT,
    ssh_port INTEGER DEFAULT 22,
    username TEXT NOT NULL DEFAULT 'root',
    auth_type TEXT NOT NULL DEFAULT 'password',
    encrypted_credential TEXT,
    tags TEXT,
    notes TEXT,
    last_connected TEXT,
    connection_status TEXT DEFAULT 'unknown',
    created_at TEXT DEFAULT (datetime('now')),
    updated_at TEXT DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS domains (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    server_id INTEGER,
    server_name TEXT,
    domain TEXT NOT NULL,
    cert_path TEXT,
    issuer TEXT,
    subject TEXT,
    sans TEXT,
    fingerprint TEXT,
    algorithm TEXT,
    issued_date TEXT,
    expiry_date TEXT,
    days_remaining INTEGER,
    local_status TEXT DEFAULT 'unknown',
    public_status TEXT DEFAULT 'unknown',
    public_fingerprint TEXT,
    mismatch_detected INTEGER DEFAULT 0,
    rate_limit_until TEXT,
    auto_renew INTEGER DEFAULT 0,
    last_checked TEXT,
    created_at TEXT DEFAULT (datetime('now')),
    updated_at TEXT DEFAULT (datetime('now')),
    FOREIGN KEY (server_id) REFERENCES servers(id) ON DELETE CASCADE,
    UNIQUE(server_id, domain)
);

CREATE TABLE IF NOT EXISTS certificates (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    server_id INTEGER,
    domain_id INTEGER,
    domain TEXT NOT NULL,
    issuer TEXT,
    subject TEXT,
    sans TEXT,
    fingerprint TEXT,
    algorithm TEXT,
    serial_number TEXT,
    issued_date TEXT,
    expiry_date TEXT,
    cert_type TEXT DEFAULT 'local',
    file_path TEXT,
    created_at TEXT DEFAULT (datetime('now')),
    FOREIGN KEY (domain_id) REFERENCES domains(id) ON DELETE CASCADE,
    FOREIGN KEY (server_id) REFERENCES servers(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS renewals (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    server_id INTEGER,
    server_name TEXT,
    domain TEXT NOT NULL,
    status TEXT NOT NULL,
    old_expiry TEXT,
    new_expiry TEXT,
    old_fingerprint TEXT,
    new_fingerprint TEXT,
    backup_path TEXT,
    result TEXT,
    error_message TEXT,
    started_at TEXT DEFAULT (datetime('now')),
    completed_at TEXT,
    FOREIGN KEY (server_id) REFERENCES servers(id) ON DELETE SET NULL
);

CREATE TABLE IF NOT EXISTS backups (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    server_id INTEGER,
    server_name TEXT,
    domain TEXT NOT NULL,
    backup_path TEXT NOT NULL,
    file_list TEXT,
    size_bytes INTEGER,
    status TEXT DEFAULT 'completed',
    backup_type TEXT DEFAULT 'manual',
    created_at TEXT DEFAULT (datetime('now')),
    FOREIGN KEY (server_id) REFERENCES servers(id) ON DELETE SET NULL
);

CREATE TABLE IF NOT EXISTS alerts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    server_id INTEGER,
    server_name TEXT,
    domain TEXT,
    alert_type TEXT NOT NULL,
    level TEXT NOT NULL,
    message TEXT NOT NULL,
    channels TEXT,
    delivery_status TEXT DEFAULT 'pending',
    created_at TEXT DEFAULT (datetime('now')),
    FOREIGN KEY (server_id) REFERENCES servers(id) ON DELETE SET NULL
);

CREATE TABLE IF NOT EXISTS logs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    timestamp TEXT DEFAULT (datetime('now')),
    server_name TEXT,
    action TEXT NOT NULL,
    domain TEXT,
    level TEXT DEFAULT 'INFO',
    result TEXT,
    details TEXT
);

CREATE TABLE IF NOT EXISTS settings (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL,
    updated_at TEXT DEFAULT (datetime('now'))
);

-- Default settings
INSERT OR IGNORE INTO settings (key, value) VALUES
    ('alert_threshold_days', '30'),
    ('monitoring_interval', 'daily'),
    ('discord_webhook_url', ''),
    ('discord_warnings', 'false'),
    ('email_alerts_enabled', 'false'),
    ('email_recipient', ''),
    ('desktop_notifications', 'true'),
    ('caddy_cert_path', '/var/lib/caddy/.local/share/caddy/certificates/acme-v02.api.letsencrypt.org-directory/'),
    ('caddy_reload_command', 'systemctl reload caddy'),
    ('caddy_restart_command', 'systemctl restart caddy'),
    ('caddy_validate_command', 'caddy validate'),
    ('backup_retention_days', '90');

CREATE INDEX IF NOT EXISTS idx_servers_name ON servers(name);
CREATE INDEX IF NOT EXISTS idx_domains_domain ON domains(domain);
CREATE INDEX IF NOT EXISTS idx_domains_server ON domains(server_id);
CREATE INDEX IF NOT EXISTS idx_domains_expiry ON domains(expiry_date);
CREATE INDEX IF NOT EXISTS idx_certificates_domain ON certificates(domain);
CREATE INDEX IF NOT EXISTS idx_renewals_domain ON renewals(domain);
CREATE INDEX IF NOT EXISTS idx_backups_domain ON backups(domain);
CREATE INDEX IF NOT EXISTS idx_alerts_server ON alerts(server_id);
CREATE INDEX IF NOT EXISTS idx_logs_level ON logs(level);
CREATE INDEX IF NOT EXISTS idx_logs_timestamp ON logs(timestamp);