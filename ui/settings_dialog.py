"""
SSL Control Center - Settings Dialog
Application settings: alerts, thresholds, webhooks, monitoring interval.
"""

from PySide6.QtWidgets import (
    QDialog, QVBoxLayout, QFormLayout, QLineEdit, QComboBox,
    QCheckBox, QPushButton, QDialogButtonBox, QLabel, QGroupBox,
    QHBoxLayout, QScrollArea, QWidget,
)
from PySide6.QtCore import Qt

from database.db import get_setting, set_setting, get_all_settings
from ui.themes import TEXT, SUBTEXT0, SURFACE0, SURFACE1, SURFACE2, BLUE, BASE, GREEN, RED, BORDER, BORDER_EM


class SettingsDialog(QDialog):
    """Application settings configuration dialog."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Settings")
        self.setMinimumWidth(540)
        self.resize(560, 680)
        self._setup_ui()
        self._load_settings()

    def _setup_ui(self):
        outer = QVBoxLayout(self)
        outer.setSpacing(0)
        outer.setContentsMargins(0, 0, 0, 0)

        # Scrollable content area
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setStyleSheet("QScrollArea { border: none; }")

        inner_widget = QWidget()
        layout = QVBoxLayout(inner_widget)
        layout.setSpacing(16)
        layout.setContentsMargins(20, 20, 20, 20)

        title = QLabel("Settings")
        title.setStyleSheet(
            f"font-size: 18px; font-weight: 700; color: {TEXT}; background: transparent;"
        )
        layout.addWidget(title)

        # ── Application ────────────────────────────────────────
        app_group = QGroupBox("Application")
        app_form = QFormLayout(app_group)
        app_form.setSpacing(8)

        self._minimize_to_tray = QCheckBox("Minimize to system tray on close")
        self._minimize_to_tray.setToolTip(
            "When checked, clicking the window's X button hides the app to the\n"
            "system tray instead of quitting. Double-click the tray icon to restore.\n\n"
            "When unchecked (default), the app exits normally on close."
        )
        app_form.addRow(self._minimize_to_tray)

        layout.addWidget(app_group)

        # ── Alert Settings ─────────────────────────────────────
        alert_group = QGroupBox("Alerts & Monitoring")
        alert_form = QFormLayout(alert_group)
        alert_form.setSpacing(8)

        self._threshold_combo = QComboBox()
        self._threshold_combo.addItems(["7", "14", "21", "30", "45", "60", "90"])
        self._threshold_combo.setToolTip(
            "Domains with fewer days remaining than this value will be highlighted\n"
            "as expiring soon and will trigger alert notifications."
        )
        alert_form.addRow("Alert Threshold (days):", self._threshold_combo)

        self._interval_combo = QComboBox()
        self._interval_combo.addItems(["hourly", "every_6_hours", "daily"])
        self._interval_combo.setToolTip(
            "How often the background monitoring service checks all servers\n"
            "for certificate expiry and sends alerts.\n\n"
            "• hourly — checks every hour\n"
            "• every_6_hours — checks four times a day\n"
            "• daily — checks once per day (recommended for most setups)"
        )
        alert_form.addRow("Monitoring Interval:", self._interval_combo)

        self._desktop_check = QCheckBox("Enable desktop notifications")
        self._desktop_check.setToolTip(
            "Show a Windows system notification (via the tray icon) when\n"
            "certificates are expiring soon or have errors."
        )
        alert_form.addRow(self._desktop_check)

        layout.addWidget(alert_group)

        # ── Discord Webhook ────────────────────────────────────
        discord_group = QGroupBox("Discord Integration")
        discord_form = QFormLayout(discord_group)
        discord_form.setSpacing(8)

        url_row = QHBoxLayout()
        self._discord_url = QLineEdit()
        self._discord_url.setPlaceholderText("https://discord.com/api/webhooks/...")
        self._discord_url.setToolTip(
            "Paste a Discord Incoming Webhook URL here to receive certificate\n"
            "expiry and error alerts in a Discord channel.\n\n"
            "Create one in Discord: Channel Settings → Integrations → Webhooks"
        )
        url_row.addWidget(self._discord_url)

        self._discord_test_btn = QPushButton("Test")
        self._discord_test_btn.setFixedWidth(54)
        self._discord_test_btn.setToolTip("Send a test message to verify this webhook URL works.")
        self._discord_test_btn.clicked.connect(self._test_discord_webhook)
        self._discord_test_btn.setStyleSheet(f"""
            QPushButton {{
                background: {SURFACE1}; color: {BLUE}; border: 1px solid {BORDER};
                border-radius: 5px; padding: 4px 8px; font-size: 11px; font-weight: 600;
            }}
            QPushButton:hover {{ background: {SURFACE2}; border-color: {BLUE}; }}
        """)
        url_row.addWidget(self._discord_test_btn)
        discord_form.addRow("Webhook URL:", url_row)

        self._discord_status_lbl = QLabel("")
        self._discord_status_lbl.setStyleSheet("font-size: 11px; background: transparent;")
        discord_form.addRow("", self._discord_status_lbl)

        self._discord_warnings = QCheckBox("Send warning-level alerts to Discord")
        self._discord_warnings.setToolTip(
            "When checked, Discord messages are also sent for certificates expiring soon\n"
            "(within the threshold). When unchecked, only ERROR-level events are sent\n"
            "(expired certs, failed checks)."
        )
        discord_form.addRow(self._discord_warnings)

        layout.addWidget(discord_group)

        # ── Caddy ──────────────────────────────────────────────
        caddy_group = QGroupBox("Caddy Configuration")
        caddy_form = QFormLayout(caddy_group)
        caddy_form.setSpacing(8)

        self._caddy_cert_path = QLineEdit()
        self._caddy_cert_path.setPlaceholderText(
            "/var/lib/caddy/.local/share/caddy/certificates/acme-v02..."
        )
        self._caddy_cert_path.setToolTip(
            "The root directory where Caddy stores ACME certificates on remote servers.\n\n"
            "Default for most Caddy installs:\n"
            "/var/lib/caddy/.local/share/caddy/certificates/\n"
            "  acme-v02.api.letsencrypt.org-directory/\n\n"
            "The app looks for <cert_path>/<domain>/<domain>.crt"
        )
        caddy_form.addRow("Certificate Path:", self._caddy_cert_path)

        self._caddy_reload = QLineEdit()
        self._caddy_reload.setPlaceholderText("systemctl reload caddy")
        self._caddy_reload.setToolTip(
            "SSH command used to gracefully reload Caddy's configuration.\n"
            "This does NOT drop active connections.\n\n"
            "Default: systemctl reload caddy"
        )
        caddy_form.addRow("Reload Command:", self._caddy_reload)

        self._caddy_restart = QLineEdit()
        self._caddy_restart.setPlaceholderText("systemctl restart caddy")
        self._caddy_restart.setToolTip(
            "SSH command used to fully restart Caddy.\n"
            "This briefly interrupts all connections while Caddy restarts.\n"
            "Used during force-renewal to trigger the ACME challenge.\n\n"
            "Default: systemctl restart caddy"
        )
        caddy_form.addRow("Restart Command:", self._caddy_restart)

        layout.addWidget(caddy_group)

        # ── Cloudflare ─────────────────────────────────────────
        cf_group = QGroupBox("Cloudflare Integration")
        cf_form = QFormLayout(cf_group)
        cf_form.setSpacing(8)

        token_row = QHBoxLayout()
        self._cf_token = QLineEdit()
        self._cf_token.setPlaceholderText("Cloudflare API Token (Zone:DNS Edit permission)")
        self._cf_token.setEchoMode(QLineEdit.EchoMode.Password)
        self._cf_token.setToolTip(
            "A Cloudflare API token with Zone:DNS:Edit permissions.\n\n"
            "Used to:\n"
            "  • Show real-time CF proxy status in the Domains tab\n"
            "  • Auto-toggle the orange cloud during certificate renewals\n\n"
            "Create one at: dash.cloudflare.com → My Profile → API Tokens\n"
            "Required permission: Zone → DNS → Edit"
        )
        token_row.addWidget(self._cf_token)

        self._cf_show_btn = QPushButton("Show")
        self._cf_show_btn.setFixedWidth(54)
        self._cf_show_btn.setCheckable(True)
        self._cf_show_btn.setToolTip("Toggle token visibility")
        self._cf_show_btn.toggled.connect(
            lambda on: self._cf_token.setEchoMode(
                QLineEdit.EchoMode.Normal if on else QLineEdit.EchoMode.Password
            )
        )
        self._cf_show_btn.setStyleSheet(f"""
            QPushButton {{
                background: {SURFACE1}; color: {TEXT}; border: 1px solid {BORDER};
                border-radius: 5px; padding: 4px 8px; font-size: 11px;
            }}
            QPushButton:checked {{ background: {SURFACE2}; border-color: {BORDER_EM}; }}
        """)
        token_row.addWidget(self._cf_show_btn)

        self._cf_test_btn = QPushButton("Test")
        self._cf_test_btn.setFixedWidth(50)
        self._cf_test_btn.setToolTip("Send a test request to the Cloudflare API to validate this token.")
        self._cf_test_btn.clicked.connect(self._test_cf_token)
        self._cf_test_btn.setStyleSheet(f"""
            QPushButton {{
                background: {SURFACE1}; color: {BLUE}; border: 1px solid {BORDER};
                border-radius: 5px; padding: 4px 8px; font-size: 11px; font-weight: 600;
            }}
            QPushButton:hover {{ background: {SURFACE2}; border-color: {BLUE}; }}
        """)
        token_row.addWidget(self._cf_test_btn)

        cf_form.addRow("API Token:", token_row)

        self._cf_status_lbl = QLabel("")
        self._cf_status_lbl.setStyleSheet("font-size: 11px; background: transparent;")
        cf_form.addRow("", self._cf_status_lbl)

        self._cf_auto_proxy = QCheckBox(
            "Auto-toggle proxy during renewal (disable before, re-enable after)"
        )
        self._cf_auto_proxy.setToolTip(
            "When checked, the app automatically switches the Cloudflare proxy to\n"
            "gray cloud (DNS-only) before starting a certificate renewal, and restores\n"
            "it to orange cloud after renewal completes.\n\n"
            "This is required for Let's Encrypt HTTP-01 challenge to work when the\n"
            "domain is behind Cloudflare's proxy."
        )
        cf_form.addRow(self._cf_auto_proxy)

        layout.addWidget(cf_group)

        layout.addStretch()
        scroll.setWidget(inner_widget)
        outer.addWidget(scroll)

        # ── Buttons (outside scroll) ───────────────────────────
        btn_bar = QWidget()
        btn_bar.setStyleSheet(f"background: {BASE}; border-top: 1px solid {BORDER};")
        btn_layout = QHBoxLayout(btn_bar)
        btn_layout.setContentsMargins(20, 10, 20, 10)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self._save_and_accept)
        buttons.rejected.connect(self.reject)
        btn_layout.addWidget(buttons)

        outer.addWidget(btn_bar)

    def _load_settings(self):
        settings = get_all_settings()

        self._minimize_to_tray.setChecked(
            settings.get("minimize_to_tray", "false") == "true"
        )

        threshold = settings.get("alert_threshold_days", "30")
        idx = self._threshold_combo.findText(threshold)
        if idx >= 0:
            self._threshold_combo.setCurrentIndex(idx)

        interval = settings.get("monitoring_interval", "daily")
        idx = self._interval_combo.findText(interval)
        if idx >= 0:
            self._interval_combo.setCurrentIndex(idx)

        self._desktop_check.setChecked(settings.get("desktop_notifications", "true") == "true")
        self._discord_url.setText(settings.get("discord_webhook_url", ""))
        self._discord_warnings.setChecked(settings.get("discord_warnings", "false") == "true")

        self._caddy_cert_path.setText(settings.get("caddy_cert_path", ""))
        self._caddy_reload.setText(settings.get("caddy_reload_command", ""))
        self._caddy_restart.setText(settings.get("caddy_restart_command", ""))

        self._cf_token.setText(settings.get("cloudflare_api_token", ""))
        self._cf_auto_proxy.setChecked(settings.get("cloudflare_auto_proxy", "false") == "true")

    def _save_and_accept(self):
        set_setting("minimize_to_tray", "true" if self._minimize_to_tray.isChecked() else "false")
        set_setting("alert_threshold_days", self._threshold_combo.currentText())
        set_setting("monitoring_interval", self._interval_combo.currentText())
        set_setting("desktop_notifications", "true" if self._desktop_check.isChecked() else "false")
        set_setting("discord_webhook_url", self._discord_url.text().strip())
        set_setting("discord_warnings", "true" if self._discord_warnings.isChecked() else "false")
        set_setting("caddy_cert_path", self._caddy_cert_path.text().strip())
        set_setting("caddy_reload_command", self._caddy_reload.text().strip())
        set_setting("caddy_restart_command", self._caddy_restart.text().strip())
        set_setting("cloudflare_api_token", self._cf_token.text().strip())
        set_setting("cloudflare_auto_proxy", "true" if self._cf_auto_proxy.isChecked() else "false")
        self.accept()

    def _test_discord_webhook(self):
        import requests
        url = self._discord_url.text().strip()
        if not url:
            self._discord_status_lbl.setStyleSheet(
                f"font-size: 11px; color: {RED}; background: transparent;"
            )
            self._discord_status_lbl.setText("Enter a webhook URL first")
            return
        self._discord_test_btn.setEnabled(False)
        self._discord_status_lbl.setStyleSheet(
            f"font-size: 11px; color: {SUBTEXT0}; background: transparent;"
        )
        self._discord_status_lbl.setText("Sending test message...")
        from PySide6.QtCore import QCoreApplication
        QCoreApplication.processEvents()
        try:
            payload = {
                "content": "SSL Control Center — webhook test. If you see this, it works.",
                "username": "SSL Control Center",
            }
            resp = requests.post(url, json=payload, timeout=10)
            ok = resp.status_code == 204
            msg = "Test message sent successfully" if ok else f"Failed — HTTP {resp.status_code}"
            color = GREEN if ok else RED
        except Exception as exc:
            ok = False
            msg = f"Error: {str(exc)[:80]}"
            color = RED
        self._discord_test_btn.setEnabled(True)
        self._discord_status_lbl.setStyleSheet(
            f"font-size: 11px; color: {color}; background: transparent; font-weight: 500;"
        )
        self._discord_status_lbl.setText(msg)

    def _test_cf_token(self):
        from services.cloudflare_service import CloudflareService
        token = self._cf_token.text().strip()
        if not token:
            self._cf_status_lbl.setStyleSheet(
                f"font-size: 11px; color: {RED}; background: transparent; font-weight: 500;"
            )
            self._cf_status_lbl.setText("Enter a token first")
            return
        self._cf_test_btn.setEnabled(False)
        self._cf_status_lbl.setStyleSheet(
            f"font-size: 11px; color: {SUBTEXT0}; background: transparent;"
        )
        self._cf_status_lbl.setText("Testing...")
        from PySide6.QtCore import QCoreApplication
        QCoreApplication.processEvents()
        ok, msg = CloudflareService.validate_token(token)
        self._cf_test_btn.setEnabled(True)
        color = GREEN if ok else RED
        self._cf_status_lbl.setStyleSheet(
            f"font-size: 11px; color: {color}; background: transparent;"
        )
        self._cf_status_lbl.setText(msg)
