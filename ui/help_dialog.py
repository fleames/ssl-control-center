"""
SSL Control Center - Help Dialog
In-app documentation: overview, keyboard shortcuts, tips & troubleshooting.
"""

from PySide6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QTabWidget, QWidget,
    QTextBrowser, QPushButton, QLabel,
)
from PySide6.QtCore import Qt

from ui.themes import TEXT, SUBTEXT0, BLUE, GREEN, RED, PEACH, SURFACE0, SURFACE1, BASE, BORDER


def _html(body: str) -> str:
    """Wrap content in a styled HTML document."""
    return f"""<!DOCTYPE html>
<html><head><style>
  body  {{ background:{BASE}; color:{TEXT}; font-family:'Segoe UI',sans-serif;
           font-size:13px; margin:16px 20px; line-height:1.6; }}
  h2   {{ color:{BLUE}; font-size:15px; font-weight:700; margin:20px 0 6px; border-bottom:1px solid {BORDER}; padding-bottom:6px; }}
  h3   {{ color:{TEXT}; font-size:13px; font-weight:700; margin:14px 0 4px; }}
  p    {{ margin:4px 0 10px; color:{TEXT}; }}
  code {{ background:{SURFACE1}; color:{BLUE}; padding:1px 5px; border-radius:3px;
          font-family:Consolas,monospace; font-size:12px; }}
  table {{ border-collapse:collapse; width:100%; margin:8px 0; }}
  th   {{ background:{SURFACE1}; color:{SUBTEXT0}; font-size:10px; font-weight:700;
          letter-spacing:0.5px; text-transform:uppercase; padding:7px 12px; text-align:left; }}
  td   {{ padding:7px 12px; border-bottom:1px solid {BORDER}; color:{TEXT}; }}
  tr:hover td {{ background:{SURFACE0}; }}
  .ok  {{ color:{GREEN}; font-weight:700; }}
  .warn{{ color:{PEACH}; font-weight:700; }}
  .err {{ color:{RED};  font-weight:700; }}
  ul   {{ margin:4px 0 10px 20px; padding:0; }}
  li   {{ margin:3px 0; }}
  .muted {{ color:{SUBTEXT0}; font-size:11px; }}
</style></head><body>{body}</body></html>"""


_OVERVIEW = _html("""
<h2>Getting Started</h2>

<h3>1. Add a Server</h3>
<p>Click the <code>+</code> button in the sidebar (or <code>File → Settings</code> is not needed —
just use the <code>+</code> in the Servers panel). Fill in the hostname, SSH port, username,
and either a password or paste a private key.</p>

<h3>2. Scan Domains</h3>
<p>With a server selected, click <b>Scan All Domains</b> at the bottom of the sidebar,
or right-click the server and choose <b>Scan Domains</b>. The app discovers all certificate
directories inside the configured Caddy cert path and reads each <code>.crt</code> file via SSH.</p>

<h3>3. Check Certificate Status</h3>
<p>Switch to the <b>Domains</b> tab. You'll see every domain with its expiry date, days
remaining, issuer, local status, and public-facing status. Domains are sorted by days
remaining — expiring ones float to the top.</p>

<h3>4. Force Renew</h3>
<p>Right-click a domain → <b>Force Renew</b> (or select it and click the <code>Force Renew</code>
button). The workflow: backup → delete cert dir → restart Caddy → wait for ACME → restart
Caddy again → verify. The old cert is always backed up first.</p>

<h3>5. Auto-Renew</h3>
<p>Right-click a domain → <b>Enable Auto-Renew</b>. The background monitor will automatically
force-renew that domain when its days remaining fall below the alert threshold, as long as it
is not rate-limited and hasn't been renewed in the past 24 hours.</p>

<h3>6. Monitor & Alerts</h3>
<p>The background monitor runs on the interval set in <b>Settings</b> (hourly / every 6 hours / daily).
It re-checks all certificates and fires Discord webhooks for expiring or failed certs.
You can also trigger it manually via <b>Dashboard → Run Monitor Check</b>.</p>

<h2>Column Reference (Domains Tab)</h2>
<table>
  <tr><th>Column</th><th>Meaning</th></tr>
  <tr><td><b>Days Left</b></td><td>Days until certificate expires. Red ≤ 7, yellow ≤ threshold, green = healthy.</td></tr>
  <tr><td><b>Public Status</b></td><td>What's visible from the internet. CLOUDFLARE = Cloudflare proxy is on. HEALTHY = cert matches. MISMATCH = public cert differs from server cert.</td></tr>
  <tr><td><b>Local Status</b></td><td>Status of the cert file on the server (healthy / error / expired).</td></tr>
  <tr><td><b>Renewal Status</b></td><td>RATE LIMITED = LE has blocked this domain until the shown date. AUTO-RENEW = will renew automatically. OK = no action needed.</td></tr>
  <tr><td><b>CF Proxy</b></td><td>PROXIED = Cloudflare orange cloud is on. DIRECT = gray cloud / no proxy.</td></tr>
</table>
""")

_SHORTCUTS = _html("""
<h2>Keyboard Shortcuts</h2>
<table>
  <tr><th>Shortcut</th><th>Action</th><th>Where</th></tr>
  <tr><td><code>F5</code></td><td>Refresh domain list for current server</td><td>Domains tab</td></tr>
  <tr><td><code>Enter / Return</code></td><td>Open certificate viewer for selected domain</td><td>Domains tab</td></tr>
  <tr><td><code>Ctrl+R</code></td><td>Scan all domains across all servers</td><td>Global</td></tr>
  <tr><td><code>Ctrl+,</code></td><td>Open Settings</td><td>Global</td></tr>
  <tr><td><code>Double-click row</code></td><td>Open certificate viewer</td><td>Domains tab</td></tr>
  <tr><td><code>Double-click row</code></td><td>View full renewal details</td><td>Renewal History tab</td></tr>
  <tr><td><code>Right-click</code></td><td>Context menu with all actions</td><td>Domains, Renewal History, Backup Manager</td></tr>
</table>

<h2>Right-Click Actions (Domains)</h2>
<table>
  <tr><th>Action</th><th>Description</th></tr>
  <tr><td>View Certificate</td><td>Opens the full cert viewer showing local &amp; public cert details and comparison.</td></tr>
  <tr><td>Compare Certificates</td><td>Side-by-side comparison of the server cert vs the publicly-served cert.</td></tr>
  <tr><td>Refresh Public Cert</td><td>Fetches the live TLS cert from the domain right now and updates the public status row.</td></tr>
  <tr><td>Force Renew</td><td>Runs the full renewal workflow. Will check port 80 first.</td></tr>
  <tr><td>Enable / Disable CF Proxy</td><td>Toggle the Cloudflare orange/gray cloud for this domain via the API.</td></tr>
  <tr><td>Enable / Disable Auto-Renew</td><td>Mark this domain for automatic renewal by the background monitor.</td></tr>
  <tr><td>Copy Domain / Fingerprint / Expiry</td><td>Copies the field value to clipboard.</td></tr>
</table>
""")

_TIPS = _html("""
<h2>Cloudflare Proxy & ACME</h2>
<p>Let's Encrypt uses <b>HTTP-01 challenge</b> to verify domain ownership — it connects to
<code>http://yourdomain.com/.well-known/acme-challenge/&lt;token&gt;</code> on port 80.
If Cloudflare's orange cloud proxy is ON, this request hits Cloudflare's servers, not yours,
and the challenge fails.</p>
<p class="ok">Fix: Enable Cloudflare integration in Settings + check "Auto-toggle proxy during renewal."
The app will automatically switch to gray cloud before renewal and restore it after.</p>

<h2>Let's Encrypt Rate Limits</h2>
<p>Let's Encrypt enforces <b>5 duplicate certificates per registered domain per week</b>.
If you hit this, all renewals for that domain fail until the window resets. The app detects
the rate limit from Caddy logs and shows the exact retry date in the Renewal Status column
(<span class="err">RATE LIMITED until Jun 01 04:41 UTC</span>).</p>
<p class="warn">Avoid testing renewals repeatedly. Use the staging environment for testing
(not yet supported in-app — configure Caddy directly).</p>

<h2>Port 80 Requirement</h2>
<p>ACME HTTP-01 requires <b>port 80 to be open</b> and reachable from the internet.
Before any force-renew, the app checks whether port 80 is listening on the server.
If nothing is bound to port 80, the renewal is aborted before touching the certificate —
your existing cert is kept safe.</p>
<p>To open port 80: <code>ufw allow 80</code> or equivalent for your firewall.</p>

<h2>Force Renew Workflow</h2>
<table>
  <tr><th>Step</th><th>What Happens</th></tr>
  <tr><td>0. Pre-flight</td><td>Check Cloudflare proxy status. Check port 80 is listening.</td></tr>
  <tr><td>1. Record</td><td>Note the current certificate fingerprint for comparison later.</td></tr>
  <tr><td>2. Backup</td><td>Create a <code>.tar.gz</code> of the cert directory in <code>/tmp/</code> on the server.</td></tr>
  <tr><td>3. Remove</td><td>Delete the cert directory so Caddy treats the domain as new.</td></tr>
  <tr><td>4. Restart Caddy</td><td>Triggers the ACME challenge process.</td></tr>
  <tr><td>5. Poll</td><td>Wait up to 120 s for the new <code>.crt</code> file to appear.</td></tr>
  <tr><td>6. Restart again</td><td>Flushes Caddy's TLS cache so the new cert is served immediately.</td></tr>
  <tr><td>7–9. Verify</td><td>Compare new fingerprint vs old, check what Caddy is actually serving.</td></tr>
  <tr><td>Always</td><td>Re-enable Cloudflare proxy if it was disabled in step 0.</td></tr>
</table>

<h2>SSH Key Authentication</h2>
<p>Paste the <b>full private key</b> (including <code>-----BEGIN ... KEY-----</code> lines)
into the Credential field when adding a server, and set Auth Type to <code>ed25519_key</code>
or <code>rsa_key</code>. The key is stored encrypted in the local app database.</p>

<h2>Backup &amp; Restore</h2>
<p>Every force-renewal creates a backup automatically. You can also see all backups in the
<b>Backups</b> tab and right-click → <b>Restore</b> to restore any of them. Backups are stored
as <code>.tar.gz</code> archives in <code>/tmp/</code> on the remote server — they are NOT
downloaded locally. If <code>/tmp/</code> is cleared, backups stored there will be lost.</p>
""")


class HelpDialog(QDialog):
    """In-app help and documentation dialog."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Help — SSL Control Center")
        self.setMinimumSize(720, 560)
        self.resize(760, 600)
        self._setup_ui()

    def _setup_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 12)
        layout.setSpacing(0)

        tabs = QTabWidget()
        tabs.setStyleSheet(f"""
            QTabWidget::pane {{ border: none; background: {BASE}; }}
            QTabBar {{ background: {SURFACE0}; border-bottom: 1px solid {BORDER}; }}
            QTabBar::tab {{
                background: transparent; color: {SUBTEXT0};
                padding: 10px 22px; border: none; border-bottom: 2px solid transparent;
                font-weight: 500;
            }}
            QTabBar::tab:selected {{ color: {TEXT}; border-bottom: 2px solid {BLUE}; }}
            QTabBar::tab:hover:!selected {{ color: {TEXT}; }}
        """)

        for title, html in [
            ("Overview", _OVERVIEW),
            ("Shortcuts", _SHORTCUTS),
            ("Tips & Troubleshooting", _TIPS),
        ]:
            page = QWidget()
            page_layout = QVBoxLayout(page)
            page_layout.setContentsMargins(0, 0, 0, 0)
            browser = QTextBrowser()
            browser.setOpenExternalLinks(True)
            browser.setHtml(html)
            browser.setStyleSheet(f"""
                QTextBrowser {{
                    background: {BASE}; border: none;
                    font-family: 'Segoe UI', sans-serif;
                }}
                QScrollBar:vertical {{ background: transparent; width: 6px; }}
                QScrollBar::handle:vertical {{ background: #2D333B; border-radius: 3px; }}
            """)
            page_layout.addWidget(browser)
            tabs.addTab(page, title)

        layout.addWidget(tabs)

        # Footer
        footer = QHBoxLayout()
        footer.setContentsMargins(16, 0, 16, 0)

        version_lbl = QLabel("SSL Control Center  v1.0.0")
        version_lbl.setStyleSheet(f"color: {SUBTEXT0}; font-size: 11px; background: transparent;")
        footer.addWidget(version_lbl)
        footer.addStretch()

        close_btn = QPushButton("Close")
        close_btn.setStyleSheet(f"""
            QPushButton {{
                background: {SURFACE0}; color: {TEXT}; border: 1px solid {BORDER};
                border-radius: 6px; padding: 6px 20px; font-size: 13px;
            }}
            QPushButton:hover {{ background: {SURFACE1}; }}
        """)
        close_btn.clicked.connect(self.accept)
        footer.addWidget(close_btn)
        layout.addLayout(footer)
