# SSL Control Center

A professional desktop application for managing SSL/TLS certificates across multiple remote Linux servers over SSH. Built with PySide6.

Supports **Caddy** (built-in ACME), **certbot**, and **acme.sh** — with Cloudflare API integration, auto-renewal, backup management, real-time diagnostics, and Discord alerting.

---

## Screenshots

<table>
  <tr>
    <td align="center">
      <img src="screenshots/dashboard.png" alt="Dashboard" width="100%"/><br/>
      <sub><b>Dashboard</b> — Overview cards, quick actions, and per-server stats</sub>
    </td>
    <td align="center">
      <img src="screenshots/settings.png" alt="Settings" width="100%"/><br/>
      <sub><b>Settings</b> — Alerts, Discord webhook, Caddy config, and Cloudflare integration</sub>
    </td>
  </tr>
</table>

---

## Features

### Certificate Management
- **Discover certificates** automatically from Caddy, certbot (`/etc/letsencrypt/live/`), and acme.sh (`~/.acme.sh/`)
- **View full cert details** — issuer, subject, SANs, fingerprint, serial, algorithm, expiry
- **Compare local vs public cert** — detects mismatches and Cloudflare proxy certs
- **Force renew** with a complete safe workflow: backup → remove → restart → ACME → verify
- **Auto-renew** per domain — background monitor triggers renewal automatically when expiring
- **Rate limit detection** — reads Caddy logs, stores retry-after date, shows it in the UI

### Cloudflare Integration
- Show real-time CF proxy status (orange / gray cloud) for all domains
- Toggle proxy on/off from the Domains tab
- **Auto-toggle during renewal** — disable proxy before ACME challenge, re-enable after
- Validate API token inline (uses `GET /zones`, not the legacy verify endpoint)

### Multi-Server SSH
- Manage any number of remote Linux servers
- Password, RSA key, or Ed25519 key authentication
- **Generate SSH key pairs** directly in the app — shows public key for copy to `authorized_keys`
- **Jump host / bastion support** — connect through an intermediate server transparently
- **Test connection** before saving server credentials
- SSH connection pool with auto-reconnect

### Pre-flight Diagnostics (Before Any Renewal)
- **Port 80 check** — verifies something is listening on port 80 before deleting the cert
- **DNS validation** — confirms the domain resolves to this server's IP
- **HTTP redirect check** — verifies port 80 returns a redirect to HTTPS, not 200 OK

### Monitoring & Alerting
- Background monitoring service (hourly / every 6h / daily)
- **Discord webhooks** — error and optional warning-level alerts with a Test button
- **Desktop notifications** via system tray
- Alert History tab — full log of every fired alert
- Configurable expiry threshold (7 / 14 / 21 / 30 / 45 / 60 / 90 days)

### Server Health
- CPU, RAM, Disk usage with progress bars
- Caddy status (version, PID, uptime)
- **Live Caddy log viewer** — color-coded (errors red, warnings yellow, ACME events blue)
- Docker container list with **network I/O stats** (per-container rx/tx)

### History & Backups
- **Renewal History tab** — every renewal attempt with status, old/new expiry, full result
- **Backup Manager tab** — view all cert backups, restore with one click + Caddy restart
- Backups stored as `.tar.gz` on the remote server at `/tmp/`

### Domains Tab
- Sort by any column (Days Left sorts numerically)
- **Quick filter presets**: All · Expiring · Rate Limited · CF Proxied · Auto-Renew
- Free-text search across domain, server, issuer
- Right-click context menu with all actions
- Column header tooltips explaining every field

---


## Requirements

| Dependency | Version |
|---|---|
| Python | 3.11+ |
| PySide6 | 6.5+ |
| paramiko | 3.4+ |
| cryptography | 41.0+ |
| requests | 2.31+ |

### Remote server requirements
- Linux with SSH access (password or key)
- One of: Caddy ≥ 2.x, certbot, or acme.sh
- `curl` and `dig` / `host` for diagnostics
- `ss` or `netstat` for port checks
- `docker` (optional, for container stats)

---

## Installation

### Option A — Pre-built Windows Executable

Download `SSLControlCenter.exe` from [Releases](https://github.com/fleames/ssl-control-center/releases) and run it directly. No Python required.

### Option B — From Source

```bash
git clone https://github.com/fleames/ssl-control-center.git
cd ssl-control-center
pip install -r requirements.txt
python main.py
```

### Option C — Build Your Own Executable

```bash
pip install pyinstaller
python build_installer.py
# Output: dist/SSLControlCenter.exe
```

---

## Quick Start

1. **Add a server** — Click `+` in the sidebar. Fill in hostname, SSH port, username, and credential. Use the **Test Connection** button to verify before saving.

2. **Scan domains** — Click **Scan All Domains** at the bottom of the sidebar (or right-click a server → Scan Domains). The app discovers every certificate in the configured cert path.

3. **Review the Domains tab** — Certs are sorted by days remaining. Expiring ones float to the top. Click any column header to sort.

4. **Set up Cloudflare** (if applicable) — Go to `File → Settings → Cloudflare Integration`. Enter your API token (Zone:DNS:Edit permission) and enable auto-toggle.

5. **Configure alerts** — In Settings, set your alert threshold and Discord webhook URL. Click **Test** to verify the webhook.

6. **Enable auto-renew** — Right-click a domain → Enable Auto-Renew. The background monitor handles the rest.

---

## Configuration

All settings are stored in `%APPDATA%\SSLControlCenter\ssl.db` (SQLite).

| Setting | Default | Description |
|---|---|---|
| Alert Threshold | 30 days | Domains below this are flagged as expiring |
| Monitoring Interval | daily | How often the background check runs |
| Certificate Path | `/var/lib/caddy/...` | Root cert directory on remote servers |
| Reload Command | `systemctl reload caddy` | Graceful reload after config changes |
| Restart Command | `systemctl restart caddy` | Full restart during force-renewal |
| Discord Webhook | — | Webhook URL for expiry/error alerts |
| Cloudflare Token | — | API token for proxy management |
| Minimize to Tray | Off | Hide to tray on close instead of quitting |

---

## Cert Manager Support

| Cert Manager | Discovery Path | Renewal Command |
|---|---|---|
| **Caddy** (default) | Configured cert path | Delete dir → restart Caddy → ACME |
| **certbot** | `/etc/letsencrypt/live/` | `certbot renew --force-renewal` |
| **acme.sh** | `~/.acme.sh/` or `/root/.acme.sh/` | `acme.sh --renew --force` |

Set the cert manager and web server per-server in the **Certificates** tab of Add/Edit Server.

---

## Force Renew Workflow (Caddy)

The full workflow, with safety checks at each step:

```
0. Pre-flight  ─ CF proxy status · Port 80 listening · DNS resolves to this server
1. Record      ─ Note current fingerprint
2. Backup      ─ tar.gz of cert dir → /tmp/ on the server
3. Remove      ─ Delete cert directory
4. Restart     ─ Caddy restart triggers ACME HTTP-01 challenge
5. Poll        ─ Wait up to 120s for new .crt to appear
6. Restart     ─ Second restart to flush TLS cache
7. Stabilize   ─ Wait for Caddy active + OCSP stapling
8. Verify      ─ Read new cert, compare fingerprint
9. Public      ─ Check what Caddy is actually serving from localhost
   Always      ─ Re-enable Cloudflare proxy if it was disabled
```

---

## Keyboard Shortcuts

| Shortcut | Action | Where |
|---|---|---|
| `F1` | Help & Documentation | Global |
| `F5` | Refresh domain list | Domains tab |
| `Ctrl+R` | Scan all servers | Global |
| `Ctrl+,` | Open Settings | Global |
| `Enter` | Open cert viewer for selected row | Domains tab |
| `Double-click` | Open cert viewer | Domains tab |
| `Double-click` | View full renewal details | Renewal History tab |
| `Right-click` | Full context menu | Domains, Renewal History, Backups |

---

## Project Structure

```
ssl-control-center/
├── main.py                        # Entry point
├── requirements.txt
├── build_installer.py             # PyInstaller build script
│
├── core/
│   ├── ssh_manager.py             # SSH connection pool + jump host
│   ├── server_registry.py         # Server CRUD
│   └── credentials.py             # Encrypted credential storage
│
├── services/
│   ├── cert_manager_service.py    # Caddy / certbot / acme.sh dispatcher
│   ├── renewal_service.py         # Full Caddy force-renew workflow
│   ├── ssl_service.py             # Certificate parsing (local + public)
│   ├── cloudflare_service.py      # Cloudflare API v4 integration
│   ├── monitoring_service.py      # Background cert monitor + alerting
│   ├── caddy_service.py           # Caddy control (restart, reload, logs)
│   ├── backup_service.py          # Remote cert backup + restore
│   ├── diagnostics_service.py     # DNS + HTTP redirect checks
│   ├── health_service.py          # CPU, RAM, Disk, Uptime via SSH
│   └── docker_service.py          # Docker container + network stats
│
├── database/
│   ├── schema.sql                 # SQLite schema
│   └── db.py                      # All DB operations + migrations
│
├── config/
│   └── settings.py
│
├── alerts/
│   └── notifier.py                # Multi-channel alert dispatcher
│
└── ui/
    ├── themes.py                  # Professional dark theme
    ├── main_window.py             # Main window + server sidebar
    ├── dashboard.py               # Overview cards + quick actions
    ├── domains.py                 # Domains table with filter presets
    ├── server_health.py           # Metrics + Caddy logs + Docker
    ├── renewal_history.py         # Past renewal attempts
    ├── backup_manager.py          # Backup viewer + restore
    ├── alert_history.py           # Alert event log
    ├── logs_viewer.py             # Activity log
    ├── cert_viewer.py             # Detailed cert viewer dialog
    ├── settings_dialog.py         # App settings
    ├── help_dialog.py             # In-app documentation
    └── widgets/
        └── toast.py               # Toast notification overlay
```

---

## License

MIT License — see [LICENSE](LICENSE) for details.

---

## Contributing

Pull requests are welcome. For major changes, open an issue first to discuss what you'd like to change.

1. Fork the repo
2. Create a feature branch (`git checkout -b feature/my-feature`)
3. Commit your changes
4. Push and open a Pull Request
