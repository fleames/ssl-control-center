"""
SSL Control Center - Main Window
Central application window with sidebar server list and tabbed content area.
"""

from PySide6.QtWidgets import (
    QMainWindow, QWidget, QHBoxLayout, QVBoxLayout, QSplitter,
    QListWidget, QListWidgetItem, QTabWidget, QLabel, QPushButton,
    QFrame, QStatusBar, QMenu, QMessageBox, QDialog, QFormLayout,
    QLineEdit, QComboBox, QTextEdit, QDialogButtonBox, QSpinBox,
    QProgressBar, QApplication, QHeaderView, QSystemTrayIcon, QSizePolicy,
)
from PySide6.QtCore import Qt, Signal, QThread, QObject, QTimer, QSize
from PySide6.QtGui import QAction, QFont, QIcon, QPixmap, QPainter, QColor, QFont as QGuiFont

from ui.themes import (
    GLOBAL_STYLESHEET, TEXT, SUBTEXT0, BLUE, GREEN, RED, PEACH,
    SURFACE0, SURFACE1, SURFACE2, BASE, BORDER, BORDER_EM, OVERLAY0,
)
from ui.widgets.toast import ToastNotification
from ui.dashboard import DashboardTab
from ui.domains import DomainsTab
from ui.server_health import ServerHealthTab
from ui.cert_viewer import CertViewerDialog
from ui.settings_dialog import SettingsDialog
from ui.logs_viewer import LogsTab
from ui.renewal_history import RenewalHistoryTab
from ui.backup_manager import BackupManagerTab
from ui.alert_history import AlertHistoryTab
from ui.help_dialog import HelpDialog

from database.db import get_all_servers, initialize_database, get_expiring_domain_count
from core.server_registry import ServerRegistry
from core.ssh_manager import SSHManager
from core.credentials import CredentialStore
from services.caddy_service import CaddyService
from services.monitoring_service import MonitoringService


# ── Server List Item Widget ───────────────────────────────────

class ServerListItem(QWidget):
    """Custom widget for each server entry in the sidebar list."""

    def __init__(self, server_data: dict, domain_count: int = 0, parent=None):
        super().__init__(parent)
        self.setFixedHeight(58)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(14, 0, 12, 0)
        layout.setSpacing(10)

        # Status dot
        connected = server_data.get("connection_status") == "connected"
        dot_color = GREEN if connected else OVERLAY0
        dot = QLabel("●")
        dot.setFixedWidth(10)
        dot.setStyleSheet(f"color: {dot_color}; font-size: 9px; background: transparent;")
        layout.addWidget(dot)

        # Name + host
        info_col = QVBoxLayout()
        info_col.setSpacing(2)
        info_col.setContentsMargins(0, 0, 0, 0)

        name_lbl = QLabel(server_data.get("name", "Unknown"))
        name_lbl.setStyleSheet(f"color: {TEXT}; font-size: 13px; font-weight: 600; background: transparent;")
        info_col.addWidget(name_lbl)

        host = server_data.get("hostname", "")
        port = server_data.get("ssh_port", 22)
        host_lbl = QLabel(f"{host}:{port}")
        host_lbl.setStyleSheet(f"color: {SUBTEXT0}; font-size: 10px; background: transparent;")
        info_col.addWidget(host_lbl)

        layout.addLayout(info_col)
        layout.addStretch()

        # Domain count badge
        if domain_count >= 0:
            badge = QLabel(str(domain_count))
            badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
            badge.setFixedSize(28, 18)
            badge.setStyleSheet(f"""
                background: {SURFACE2}; color: {SUBTEXT0};
                border-radius: 9px; font-size: 10px; font-weight: 600;
            """)
            layout.addWidget(badge)


# ── Add / Edit Server Dialog ──────────────────────────────────

class AddServerDialog(QDialog):
    """Tabbed dialog for adding or editing a server."""

    def __init__(self, server=None, parent=None):
        super().__init__(parent)
        self.server = server
        self.setWindowTitle("Edit Server" if server else "Add Server")
        self.setMinimumSize(520, 480)
        self._setup_ui()
        if server:
            self._populate(server)

    # ── Build UI ──────────────────────────────────────────────

    def _setup_ui(self):
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 12)
        outer.setSpacing(0)

        tabs = QTabWidget()
        tabs.setStyleSheet(f"""
            QTabWidget::pane {{ border: none; background: {BASE}; }}
            QTabBar {{ background: {SURFACE0}; border-bottom: 1px solid {BORDER}; }}
            QTabBar::tab {{
                background: transparent; color: {SUBTEXT0};
                padding: 9px 18px; border: none;
                border-bottom: 2px solid transparent; font-size: 12px;
            }}
            QTabBar::tab:selected {{ color: {TEXT}; border-bottom: 2px solid {BLUE}; }}
            QTabBar::tab:hover:!selected {{ color: {TEXT}; }}
        """)
        outer.addWidget(tabs)

        # ── Tab 1: Connection ─────────────────────────────────
        conn_tab = QWidget()
        conn_form = QFormLayout(conn_tab)
        conn_form.setSpacing(10)
        conn_form.setContentsMargins(20, 16, 20, 16)

        self.name_edit = self._field("Production-01", "Friendly name shown in the sidebar")
        self.host_edit = self._field("192.168.1.10 or hostname",
                                     "Hostname or IP used for the SSH connection")
        self.ip_edit   = self._field("192.168.1.10",
                                     "Public IP — used for DNS match checking during diagnostics")

        self.port_spin = QSpinBox()
        self.port_spin.setRange(1, 65535)
        self.port_spin.setValue(22)
        self.port_spin.setToolTip("SSH port (default 22)")

        self.user_edit = self._field("root", "SSH username")
        self.user_edit.setText("root")

        self.auth_combo = QComboBox()
        self.auth_combo.addItems(["password", "ssh_key", "ed25519_key", "rsa_key"])
        self.auth_combo.setToolTip("Authentication method")

        # Credential row with Show + Generate Key buttons
        cred_row = QHBoxLayout()
        self.cred_edit = QLineEdit()
        self.cred_edit.setEchoMode(QLineEdit.EchoMode.Password)
        self.cred_edit.setPlaceholderText("Password or paste private key")
        self.cred_edit.setToolTip("Password, or paste the full private key text including header lines")
        cred_row.addWidget(self.cred_edit)

        self._show_cred_btn = QPushButton("Show")
        self._show_cred_btn.setFixedWidth(48)
        self._show_cred_btn.setCheckable(True)
        self._show_cred_btn.setToolTip("Toggle credential visibility")
        self._show_cred_btn.toggled.connect(
            lambda on: self.cred_edit.setEchoMode(
                QLineEdit.EchoMode.Normal if on else QLineEdit.EchoMode.Password
            )
        )
        self._show_cred_btn.setStyleSheet(self._small_btn_style())
        cred_row.addWidget(self._show_cred_btn)

        self._gen_key_btn = QPushButton("Generate Key")
        self._gen_key_btn.setFixedWidth(94)
        self._gen_key_btn.setToolTip(
            "Generate a new ed25519 SSH key pair.\n"
            "The private key is stored here; you'll be shown the public key to add to the server."
        )
        self._gen_key_btn.clicked.connect(self._generate_ssh_key)
        self._gen_key_btn.setStyleSheet(self._small_btn_style(accent=True))
        cred_row.addWidget(self._gen_key_btn)

        # Test connection row
        test_row = QHBoxLayout()
        self._test_btn = QPushButton("Test Connection")
        self._test_btn.setToolTip("Verify these SSH credentials before saving")
        self._test_btn.clicked.connect(self._test_connection)
        self._test_btn.setStyleSheet(self._small_btn_style())
        test_row.addWidget(self._test_btn)
        self._test_lbl = QLabel("")
        self._test_lbl.setStyleSheet(f"font-size: 11px; background: transparent;")
        test_row.addWidget(self._test_lbl)
        test_row.addStretch()

        conn_form.addRow("Name:", self.name_edit)
        conn_form.addRow("Hostname / IP:", self.host_edit)
        conn_form.addRow("IP Address:", self.ip_edit)
        conn_form.addRow("SSH Port:", self.port_spin)
        conn_form.addRow("Username:", self.user_edit)
        conn_form.addRow("Auth Type:", self.auth_combo)
        conn_form.addRow("Credential:", cred_row)
        conn_form.addRow("", test_row)
        tabs.addTab(conn_tab, "Connection")

        # ── Tab 2: Certificates ───────────────────────────────
        cert_tab = QWidget()
        cert_form = QFormLayout(cert_tab)
        cert_form.setSpacing(10)
        cert_form.setContentsMargins(20, 16, 20, 16)

        self.cert_manager_combo = QComboBox()
        self.cert_manager_combo.addItems(["caddy", "certbot", "acme.sh"])
        self.cert_manager_combo.setToolTip(
            "Which tool manages ACME certificates on this server.\n\n"
            "• caddy — Caddy's built-in automatic ACME (default)\n"
            "• certbot — EFF certbot, certs in /etc/letsencrypt/live/\n"
            "• acme.sh — acme.sh client, certs in ~/.acme.sh/"
        )

        self.web_server_combo = QComboBox()
        self.web_server_combo.addItems(["caddy", "nginx", "apache", "other"])
        self.web_server_combo.setToolTip(
            "The web server running on this host.\n"
            "Used to issue the correct reload command after certbot/acme.sh renewals."
        )

        cert_note = QLabel(
            "For certbot and acme.sh, the app discovers certificates from their\n"
            "standard directories and triggers renewal using their native commands."
        )
        cert_note.setStyleSheet(f"color: {SUBTEXT0}; font-size: 11px; background: transparent;")
        cert_note.setWordWrap(True)

        cert_form.addRow("Cert Manager:", self.cert_manager_combo)
        cert_form.addRow("Web Server:", self.web_server_combo)
        cert_form.addRow("", cert_note)
        tabs.addTab(cert_tab, "Certificates")

        # ── Tab 3: Advanced ───────────────────────────────────
        adv_tab = QWidget()
        adv_form = QFormLayout(adv_tab)
        adv_form.setSpacing(10)
        adv_form.setContentsMargins(20, 16, 20, 16)

        jump_note = QLabel(
            "Jump Host (Bastion): if this server is only reachable through an\n"
            "intermediate SSH server, configure it here."
        )
        jump_note.setStyleSheet(f"color: {SUBTEXT0}; font-size: 11px; background: transparent;")
        jump_note.setWordWrap(True)

        self.jump_host_edit = self._field("bastion.example.com",
                                          "Hostname of the jump/bastion server (leave blank if not needed)")
        self.jump_port_spin = QSpinBox()
        self.jump_port_spin.setRange(1, 65535)
        self.jump_port_spin.setValue(22)
        self.jump_port_spin.setToolTip("SSH port of the jump host (default 22)")

        self.jump_user_edit = self._field("root",
                                          "SSH username for the jump host (leave blank to use same as target)")

        self.tags_edit  = self._field("production, web, vps", "Comma-separated tags for grouping")
        self.notes_edit = QTextEdit()
        self.notes_edit.setMaximumHeight(72)
        self.notes_edit.setPlaceholderText("Optional notes about this server...")
        self.notes_edit.setToolTip("Free-form notes — displayed on hover in the sidebar")

        adv_form.addRow("", jump_note)
        adv_form.addRow("Jump Host:", self.jump_host_edit)
        adv_form.addRow("Jump Port:", self.jump_port_spin)
        adv_form.addRow("Jump User:", self.jump_user_edit)
        adv_form.addRow("Tags:", self.tags_edit)
        adv_form.addRow("Notes:", self.notes_edit)
        tabs.addTab(adv_tab, "Advanced")

        # ── Buttons ───────────────────────────────────────────
        btn_bar = QWidget()
        btn_bar.setStyleSheet(f"background: {BASE}; border-top: 1px solid {BORDER};")
        btn_layout = QHBoxLayout(btn_bar)
        btn_layout.setContentsMargins(16, 8, 16, 0)
        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        btn_layout.addWidget(buttons)
        outer.addWidget(btn_bar)

    # ── Helpers ───────────────────────────────────────────────

    def _field(self, placeholder: str = "", tooltip: str = "") -> QLineEdit:
        f = QLineEdit()
        f.setPlaceholderText(placeholder)
        if tooltip:
            f.setToolTip(tooltip)
        return f

    def _small_btn_style(self, accent: bool = False) -> str:
        if accent:
            return f"""
                QPushButton {{
                    background: {SURFACE1}; color: {BLUE}; border: 1px solid {BORDER};
                    border-radius: 5px; padding: 4px 8px; font-size: 11px; font-weight: 600;
                }}
                QPushButton:hover {{ background: {SURFACE2}; border-color: {BLUE}; }}
            """
        return f"""
            QPushButton {{
                background: {SURFACE1}; color: {TEXT}; border: 1px solid {BORDER};
                border-radius: 5px; padding: 4px 8px; font-size: 11px;
            }}
            QPushButton:hover {{ background: {SURFACE2}; border-color: #6E7681; }}
        """

    def _populate(self, s: dict):
        self.name_edit.setText(s.get("name", ""))
        self.host_edit.setText(s.get("hostname", ""))
        self.ip_edit.setText(s.get("ip_address", ""))
        self.port_spin.setValue(s.get("ssh_port", 22))
        self.user_edit.setText(s.get("username", "root"))
        idx = self.auth_combo.findText(s.get("auth_type", "password"))
        if idx >= 0:
            self.auth_combo.setCurrentIndex(idx)

        cm_idx = self.cert_manager_combo.findText(s.get("cert_manager", "caddy"))
        if cm_idx >= 0:
            self.cert_manager_combo.setCurrentIndex(cm_idx)
        ws_idx = self.web_server_combo.findText(s.get("web_server", "caddy"))
        if ws_idx >= 0:
            self.web_server_combo.setCurrentIndex(ws_idx)

        self.jump_host_edit.setText(s.get("jump_host", "") or "")
        self.jump_port_spin.setValue(int(s.get("jump_port") or 22))
        self.jump_user_edit.setText(s.get("jump_user", "") or "")
        self.tags_edit.setText(s.get("tags", ""))
        self.notes_edit.setPlainText(s.get("notes", ""))

    # ── Actions ───────────────────────────────────────────────

    def _generate_ssh_key(self):
        try:
            from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
            from cryptography.hazmat.primitives.serialization import (
                Encoding, PrivateFormat, PublicFormat, NoEncryption,
            )
            priv = Ed25519PrivateKey.generate()
            priv_pem = priv.private_bytes(
                Encoding.PEM, PrivateFormat.OpenSSH, NoEncryption()
            ).decode()
            pub_key = priv.public_key().public_bytes(
                Encoding.OpenSSH, PublicFormat.OpenSSH
            ).decode()
        except Exception as e:
            QMessageBox.critical(self, "Key Generation Failed", str(e))
            return

        self.cred_edit.setText(priv_pem)
        idx = self.auth_combo.findText("ed25519_key")
        if idx >= 0:
            self.auth_combo.setCurrentIndex(idx)

        dlg = QDialog(self)
        dlg.setWindowTitle("New ed25519 Key — Add Public Key to Server")
        dlg.setMinimumWidth(560)
        dlg_layout = QVBoxLayout(dlg)
        dlg_layout.setContentsMargins(16, 16, 16, 12)
        dlg_layout.setSpacing(10)

        info = QLabel(
            "Key pair generated. Add this public key to your server's\n"
            "~/.ssh/authorized_keys file, then click OK."
        )
        info.setStyleSheet(f"color: {TEXT}; font-size: 13px; background: transparent;")
        dlg_layout.addWidget(info)

        pub_box = QTextEdit()
        pub_box.setReadOnly(True)
        pub_box.setPlainText(pub_key)
        pub_box.setFixedHeight(70)
        pub_box.setStyleSheet(f"""
            QTextEdit {{
                background: {SURFACE1}; color: {GREEN}; border: 1px solid {BORDER};
                border-radius: 6px; font-family: 'Consolas', monospace; font-size: 12px; padding: 6px;
            }}
        """)
        dlg_layout.addWidget(pub_box)

        btn_row = QHBoxLayout()
        from PySide6.QtWidgets import QApplication as _App
        copy_btn = QPushButton("Copy Public Key")
        copy_btn.setStyleSheet(f"""
            QPushButton {{
                background: {SURFACE1}; color: {BLUE}; border: 1px solid {BORDER};
                border-radius: 6px; padding: 6px 16px; font-size: 12px; font-weight: 600;
            }}
            QPushButton:hover {{ background: {SURFACE2}; border-color: {BLUE}; }}
        """)
        copy_btn.clicked.connect(lambda: (_App.clipboard().setText(pub_key), copy_btn.setText("Copied!")))
        btn_row.addWidget(copy_btn)
        btn_row.addStretch()
        ok_btn = QPushButton("OK")
        ok_btn.setStyleSheet(f"""
            QPushButton {{
                background: {SURFACE1}; color: {TEXT}; border: 1px solid {BORDER};
                border-radius: 6px; padding: 6px 16px; font-size: 12px;
            }}
            QPushButton:hover {{ background: {SURFACE2}; }}
        """)
        ok_btn.clicked.connect(dlg.accept)
        btn_row.addWidget(ok_btn)
        dlg_layout.addLayout(btn_row)
        dlg.exec()

    def _test_connection(self):
        hostname = self.host_edit.text().strip() or self.ip_edit.text().strip()
        port = self.port_spin.value()
        username = self.user_edit.text().strip()
        auth_type = self.auth_combo.currentText()
        credential = self.cred_edit.text()

        if not hostname:
            self._test_lbl.setText("Enter a hostname first")
            self._test_lbl.setStyleSheet(f"font-size: 11px; color: {RED}; background: transparent;")
            return

        self._test_btn.setEnabled(False)
        self._test_lbl.setText("Connecting...")
        self._test_lbl.setStyleSheet(f"font-size: 11px; color: {SUBTEXT0}; background: transparent;")
        from PySide6.QtCore import QCoreApplication
        QCoreApplication.processEvents()

        class _TestThread(QThread):
            done = Signal(bool, str)
            def __init__(self, h, p, u, at, cr):
                super().__init__()
                self._h, self._p, self._u, self._at, self._cr = h, p, u, at, cr
            def run(self):
                import paramiko, io
                client = paramiko.SSHClient()
                client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
                try:
                    kw = dict(hostname=self._h, port=self._p, username=self._u,
                              timeout=10, allow_agent=False, look_for_keys=False)
                    if self._at == "password":
                        client.connect(password=self._cr, **kw)
                    else:
                        from paramiko import Ed25519Key, RSAKey
                        kf = io.StringIO(self._cr)
                        pkey = Ed25519Key.from_private_key(kf) if "ed25519" in self._at \
                               else RSAKey.from_private_key(kf)
                        client.connect(pkey=pkey, **kw)
                    client.close()
                    self.done.emit(True, f"Connected to {self._h}:{self._p}")
                except Exception as exc:
                    self.done.emit(False, str(exc)[:100])

        self._test_thread = _TestThread(hostname, port, username, auth_type, credential)

        def _on_done(ok, msg):
            self._test_btn.setEnabled(True)
            color = GREEN if ok else RED
            self._test_lbl.setStyleSheet(f"font-size: 11px; color: {color}; background: transparent;")
            self._test_lbl.setText(msg)

        self._test_thread.done.connect(_on_done)
        self._test_thread.finished.connect(self._test_thread.deleteLater)
        self._test_thread.start()

    # ── Data ──────────────────────────────────────────────────

    def get_data(self) -> dict:
        return {
            "name":         self.name_edit.text().strip(),
            "hostname":     self.host_edit.text().strip(),
            "ip_address":   self.ip_edit.text().strip(),
            "ssh_port":     self.port_spin.value(),
            "username":     self.user_edit.text().strip(),
            "auth_type":    self.auth_combo.currentText(),
            "credential":   self.cred_edit.text(),
            "cert_manager": self.cert_manager_combo.currentText(),
            "web_server":   self.web_server_combo.currentText(),
            "jump_host":    self.jump_host_edit.text().strip(),
            "jump_port":    self.jump_port_spin.value(),
            "jump_user":    self.jump_user_edit.text().strip(),
            "tags":         self.tags_edit.text().strip(),
            "notes":        self.notes_edit.toPlainText().strip(),
        }


# ── Main Window ───────────────────────────────────────────────

class MainWindow(QMainWindow):
    """SSL Control Center main application window."""

    toast_signal = Signal(str, str)
    status_signal = Signal(str)

    def __init__(self):
        super().__init__()
        self.setWindowTitle("SSL Control Center")
        self.setMinimumSize(1280, 800)
        self.resize(1440, 900)
        self.setStyleSheet(GLOBAL_STYLESHEET)

        initialize_database()

        self._setup_sidebar()
        self._setup_content()
        self._setup_statusbar()
        self._setup_menu()

        self.toast_signal.connect(self._show_toast_safe)
        self.status_signal.connect(self._set_status)

        self.refresh_server_tree()
        self._setup_tray()

    # ── Layout ────────────────────────────────────────────────

    def _setup_sidebar(self):
        """Left sidebar with server list."""
        sidebar = QFrame()
        sidebar.setFixedWidth(260)
        sidebar.setStyleSheet(f"background: {SURFACE0}; border-right: 1px solid {BORDER};")
        sidebar_layout = QVBoxLayout(sidebar)
        sidebar_layout.setContentsMargins(0, 0, 0, 0)
        sidebar_layout.setSpacing(0)

        # Sidebar header
        header = QFrame()
        header.setFixedHeight(52)
        header.setStyleSheet(f"background: {SURFACE0}; border-bottom: 1px solid {BORDER};")
        header_layout = QHBoxLayout(header)
        header_layout.setContentsMargins(16, 0, 10, 0)

        title_lbl = QLabel("SERVERS")
        title_lbl.setStyleSheet(
            f"color: {SUBTEXT0}; font-size: 10px; font-weight: 700; "
            f"letter-spacing: 1px; background: transparent;"
        )
        header_layout.addWidget(title_lbl)
        header_layout.addStretch()

        add_btn = QPushButton("+")
        add_btn.setFixedSize(28, 28)
        add_btn.setToolTip("Add a new server (SSH connection)")
        add_btn.setStyleSheet(f"""
            QPushButton {{
                background: transparent; color: {SUBTEXT0};
                border: 1px solid {BORDER}; border-radius: 6px;
                font-size: 16px; font-weight: 400; line-height: 1;
            }}
            QPushButton:hover {{
                background: {SURFACE1}; color: {TEXT}; border-color: {BORDER_EM};
            }}
        """)
        add_btn.clicked.connect(self._add_server)
        header_layout.addWidget(add_btn)

        sidebar_layout.addWidget(header)

        # Server list
        self.server_list = QListWidget()
        self.server_list.setStyleSheet(f"""
            QListWidget {{
                background: {SURFACE0};
                border: none;
                outline: none;
                padding: 6px 0;
            }}
            QListWidget::item {{
                border-radius: 6px;
                padding: 0;
                margin: 1px 6px;
                border: none;
            }}
            QListWidget::item:hover {{
                background: {SURFACE1};
            }}
            QListWidget::item:selected, QListWidget::item:selected:active {{
                background: {SURFACE2};
                border-left: 2px solid {BLUE};
            }}
        """)
        self.server_list.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.server_list.customContextMenuRequested.connect(self._server_context_menu)
        self.server_list.itemClicked.connect(self._on_server_item_clicked)
        sidebar_layout.addWidget(self.server_list)

        # Bottom actions
        bottom = QFrame()
        bottom.setStyleSheet(f"background: {SURFACE0}; border-top: 1px solid {BORDER};")
        bottom_layout = QVBoxLayout(bottom)
        bottom_layout.setContentsMargins(10, 8, 10, 10)
        bottom_layout.setSpacing(4)

        scan_btn = QPushButton("Scan All Domains")
        scan_btn.setToolTip(
            "Connect to all servers and discover certificates from the Caddy cert directory.\n"
            "Updates the Domains tab with current expiry info for every domain found."
        )
        scan_btn.setStyleSheet(f"""
            QPushButton {{
                background: {SURFACE1}; color: {TEXT};
                border: 1px solid {BORDER}; border-radius: 6px;
                padding: 8px; font-size: 12px; font-weight: 500;
            }}
            QPushButton:hover {{
                background: {SURFACE2}; border-color: {BORDER_EM};
            }}
        """)
        scan_btn.clicked.connect(self._scan_all_servers)
        bottom_layout.addWidget(scan_btn)

        sidebar_layout.addWidget(bottom)

        self._splitter = QSplitter(Qt.Orientation.Horizontal)
        self._splitter.addWidget(sidebar)

    def _setup_content(self):
        """Right content area with tabs."""
        self.tabs = QTabWidget()
        self.tabs.setStyleSheet(f"""
            QTabWidget::pane {{ border: none; background: {BASE}; }}
            QTabBar {{ background: {SURFACE0}; border-bottom: 1px solid {BORDER}; }}
            QTabBar::tab {{
                background: transparent; color: {SUBTEXT0};
                padding: 12px 22px; border: none;
                border-bottom: 2px solid transparent;
                font-weight: 500; font-size: 13px;
            }}
            QTabBar::tab:selected {{
                color: {TEXT}; border-bottom: 2px solid {BLUE};
            }}
            QTabBar::tab:hover:!selected {{ color: {TEXT}; }}
        """)

        self.dashboard_tab = DashboardTab(self)
        self.domains_tab   = DomainsTab(self)
        self.health_tab    = ServerHealthTab(self)
        self.renewal_tab   = RenewalHistoryTab(self)
        self.backup_tab    = BackupManagerTab(self)
        self.alert_tab     = AlertHistoryTab(self)
        self.logs_tab      = LogsTab(self)

        self.tabs.addTab(self.dashboard_tab, "Dashboard")
        self.tabs.addTab(self.domains_tab,   "Domains")
        self.tabs.addTab(self.health_tab,    "Server Health")
        self.tabs.addTab(self.renewal_tab,   "Renewal History")
        self.tabs.addTab(self.backup_tab,    "Backups")
        self.tabs.addTab(self.alert_tab,     "Alerts")
        self.tabs.addTab(self.logs_tab,      "Logs")

        self._splitter.addWidget(self.tabs)
        self._splitter.setSizes([260, 1180])
        self.setCentralWidget(self._splitter)

    def _setup_statusbar(self):
        self.status_bar = QStatusBar()
        self.status_bar.showMessage("Ready")
        self.setStatusBar(self.status_bar)

        self.status_progress = QProgressBar()
        self.status_progress.setMaximumWidth(150)
        self.status_progress.setMaximumHeight(4)
        self.status_progress.setVisible(False)
        self.status_bar.addPermanentWidget(self.status_progress)

    def _setup_menu(self):
        menu_bar = self.menuBar()

        file_menu = menu_bar.addMenu("File")
        settings_action = QAction("Settings", self)
        settings_action.setShortcut("Ctrl+,")
        settings_action.triggered.connect(self._open_settings)
        file_menu.addAction(settings_action)
        file_menu.addSeparator()
        exit_action = QAction("Exit", self)
        exit_action.triggered.connect(self.close)
        file_menu.addAction(exit_action)

        tools_menu = menu_bar.addMenu("Tools")
        scan_action = QAction("Scan All Domains", self)
        scan_action.setShortcut("Ctrl+R")
        scan_action.triggered.connect(self._scan_all_servers)
        tools_menu.addAction(scan_action)

        mon_action = QAction("Run Monitor Check", self)
        mon_action.triggered.connect(self._run_monitor)
        tools_menu.addAction(mon_action)

        help_menu = menu_bar.addMenu("Help")
        help_action = QAction("Help & Documentation", self)
        help_action.setShortcut("F1")
        help_action.triggered.connect(self._show_help)
        help_menu.addAction(help_action)
        help_menu.addSeparator()
        about_action = QAction("About", self)
        about_action.triggered.connect(self._show_about)
        help_menu.addAction(about_action)

    # ── Server List ───────────────────────────────────────────

    def refresh_server_tree(self):
        self.server_list.clear()
        self._current_server_id = None
        servers = get_all_servers()

        from database.db import get_all_domains
        for srv in servers:
            domains = get_all_domains(srv["id"])
            domain_count = len(domains)

            item = QListWidgetItem(self.server_list)
            item.setData(Qt.ItemDataRole.UserRole, srv["id"])
            item.setSizeHint(QSize(240, 58))

            widget = ServerListItem(srv, domain_count)
            self.server_list.addItem(item)
            self.server_list.setItemWidget(item, widget)

    def _on_server_item_clicked(self, item):
        server_id = item.data(Qt.ItemDataRole.UserRole)
        if server_id:
            self._current_server_id = server_id
            self.dashboard_tab.refresh_for_server(server_id)
            self.domains_tab.refresh_for_server(server_id)
            self.health_tab.refresh_for_server(server_id)
            self.renewal_tab.refresh_for_server(server_id)
            self.backup_tab.refresh_for_server(server_id)
            self.alert_tab.refresh_for_server(server_id)
            self.logs_tab.refresh_for_server(server_id)

    def _server_context_menu(self, pos):
        item = self.server_list.itemAt(pos)
        if not item:
            return
        server_id = item.data(Qt.ItemDataRole.UserRole)
        if not server_id:
            return
        server = ServerRegistry.get(server_id)
        if not server:
            return

        menu = QMenu(self)
        connect_action    = menu.addAction("Connect")
        disconnect_action = menu.addAction("Disconnect")
        scan_action       = menu.addAction("Scan Domains")
        menu.addSeparator()
        edit_action   = menu.addAction("Edit")
        delete_action = menu.addAction("Delete")

        action = menu.exec(self.server_list.mapToGlobal(pos))

        if action == connect_action:
            self._connect_server(server_id)
        elif action == disconnect_action:
            SSHManager.disconnect(server_id)
            self.refresh_server_tree()
            self._toast("Disconnected", "info")
        elif action == scan_action:
            self._scan_server(server_id, server["name"])
        elif action == edit_action:
            self._edit_server(server_id)
        elif action == delete_action:
            self._delete_server(server_id)

    # ── Server CRUD ───────────────────────────────────────────

    def _add_server(self):
        dialog = AddServerDialog(parent=self)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            data = dialog.get_data()
            ok, msg, _ = ServerRegistry.add(**data)
            self.refresh_server_tree()
            self._toast(msg, "success" if ok else "error")

    def _edit_server(self, server_id):
        server = ServerRegistry.get(server_id)
        if not server:
            return
        dialog = AddServerDialog(server=server, parent=self)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            data = dialog.get_data()
            ok, msg = ServerRegistry.update(server_id, **data)
            self.refresh_server_tree()
            self._toast(msg, "success" if ok else "error")

    def _delete_server(self, server_id):
        server = ServerRegistry.get(server_id)
        if not server:
            return
        reply = QMessageBox.question(
            self, "Delete Server",
            f"Delete '{server['name']}' and all its certificate data?\nThis cannot be undone.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if reply == QMessageBox.StandardButton.Yes:
            ok, msg = ServerRegistry.delete(server_id)
            self.refresh_server_tree()
            self._toast(msg, "success" if ok else "error")

    # ── Server Actions ────────────────────────────────────────

    def _connect_server(self, server_id):
        self._set_status("Connecting...")
        self.status_progress.setVisible(True)

        class _Worker(QObject):
            finished = Signal(int, bool, str)
            def run(self, sid):
                ok, msg = SSHManager.connect(sid)
                self.finished.emit(sid, ok, msg)

        self._conn_thread = QThread()
        self._conn_worker = _Worker()
        self._conn_worker.moveToThread(self._conn_thread)
        self._conn_thread.started.connect(lambda: self._conn_worker.run(server_id))
        self._conn_worker.finished.connect(self._on_connected)
        self._conn_worker.finished.connect(self._conn_thread.quit)
        self._conn_thread.finished.connect(self._conn_thread.deleteLater)
        self._conn_thread.start()

    def _on_connected(self, server_id, ok, msg):
        self.status_progress.setVisible(False)
        self._set_status(msg)
        self.refresh_server_tree()
        self._toast(msg, "success" if ok else "error")
        if ok:
            self.dashboard_tab.refresh_for_server(server_id)

    def _scan_server(self, server_id, server_name):
        self._set_status(f"Scanning {server_name}...")
        self.status_progress.setVisible(True)

        class _Worker(QObject):
            finished = Signal(int, list)
            def run(self, sid, sname):
                from services.cert_manager_service import CertManagerService
                from services.ssl_service import SSLService
                from database.db import upsert_domain
                domains = CertManagerService.discover_domains(sid)
                for d in domains:
                    try:
                        info = SSLService.get_remote_cert_info(
                            sid, d["domain"], cert_file=d.get("crt_file")
                        )
                        if info:
                            upsert_domain(
                                domain=d["domain"], server_id=sid, server_name=sname,
                                cert_path=d.get("cert_path"),
                                issuer=info.get("issuer"),
                                subject=info.get("subject"),
                                sans=", ".join(info.get("sans", [])),
                                fingerprint=info.get("fingerprint"),
                                algorithm=info.get("algorithm"),
                                issued_date=info.get("issued_date"),
                                expiry_date=info.get("expiry_date"),
                                days_remaining=info.get("days_remaining"),
                                local_status=info.get("status", "healthy"),
                            )
                        else:
                            upsert_domain(
                                domain=d["domain"], server_id=sid, server_name=sname,
                                cert_path=d.get("cert_path"), local_status="error",
                            )
                    except Exception:
                        pass
                self.finished.emit(sid, [d["domain"] for d in domains])

        self._scan_thread = QThread()
        self._scan_worker = _Worker()
        self._scan_worker.moveToThread(self._scan_thread)
        self._scan_thread.started.connect(lambda: self._scan_worker.run(server_id, server_name))
        self._scan_worker.finished.connect(self._on_scan_done)
        self._scan_worker.finished.connect(self._scan_thread.quit)
        self._scan_thread.finished.connect(self._scan_thread.deleteLater)
        self._scan_thread.start()

    def _on_scan_done(self, server_id, domains):
        self.status_progress.setVisible(False)
        self._set_status(f"Found {len(domains)} domain(s)")
        self.refresh_server_tree()
        self.domains_tab.refresh_for_server(server_id)
        self.dashboard_tab.refresh_for_server(server_id)
        self._toast(f"Scan complete — {len(domains)} domain(s) found", "success")

    def _scan_all_servers(self):
        servers = get_all_servers()
        if not servers:
            self._toast("No servers configured", "warning")
            return
        self._toast(f"Scanning {len(servers)} server(s)...", "info")
        for srv in servers:
            self._scan_server(srv["id"], srv["name"])

    def _run_monitor(self):
        self._set_status("Running monitor check...")
        self.status_progress.setVisible(True)

        class _Worker(QObject):
            finished = Signal(list)
            def run(self):
                alerts = MonitoringService.run_check()
                self.finished.emit(alerts)

        self._mon_thread = QThread()
        self._mon_worker = _Worker()
        self._mon_worker.moveToThread(self._mon_thread)
        self._mon_thread.started.connect(self._mon_worker.run)
        self._mon_worker.finished.connect(self._on_monitor_done)
        self._mon_worker.finished.connect(self._mon_thread.quit)
        self._mon_thread.finished.connect(self._mon_thread.deleteLater)
        self._mon_thread.start()

    def _on_monitor_done(self, alerts):
        self.status_progress.setVisible(False)
        if not alerts:
            self._set_status("Monitor check — all clear")
            self._toast("All certificates healthy", "success")
        else:
            errors   = sum(1 for a in alerts if a["level"] == "ERROR")
            warnings = sum(1 for a in alerts if a["level"] == "WARNING")
            self._set_status(f"Monitor: {errors} error(s), {warnings} warning(s)")
            self._toast(f"{errors} error(s), {warnings} warning(s)", "error" if errors else "warning")
        self.dashboard_tab.refresh_all()

    # ── Settings ──────────────────────────────────────────────

    def _open_settings(self):
        SettingsDialog(self).exec()

    # ── Helpers ───────────────────────────────────────────────

    def _show_help(self):
        HelpDialog(self).exec()

    def _show_about(self):
        QMessageBox.about(
            self, "SSL Control Center",
            "<h2>SSL Control Center</h2>"
            "<p>Multi-Server Remote SSL Management Platform</p>"
            "<p>Version 1.0.0</p>"
            "<p>Manages SSL certificates across Linux servers via SSH with Caddy integration.</p>"
        )

    def _toast(self, message: str, level: str = "info"):
        self.toast_signal.emit(message, level)

    def _show_toast_safe(self, message: str, level: str):
        ToastNotification.show_toast(self, message, level)

    def _set_status(self, text: str):
        self.status_bar.showMessage(text)

    # ── System Tray ───────────────────────────────────────────

    def _make_tray_icon(self, count: int) -> QIcon:
        size = 32
        pix = QPixmap(size, size)
        pix.fill(QColor(0, 0, 0, 0))
        painter = QPainter(pix)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        painter.setBrush(QColor(BASE))
        painter.setPen(QColor(BLUE))
        painter.drawEllipse(1, 1, size - 2, size - 2)

        font = QGuiFont("Segoe UI", 12, QGuiFont.Weight.Bold)
        painter.setFont(font)
        painter.setPen(QColor(TEXT))
        painter.drawText(pix.rect(), Qt.AlignmentFlag.AlignCenter, "S")

        if count > 0:
            painter.setBrush(QColor(RED))
            painter.setPen(Qt.PenStyle.NoPen)
            painter.drawEllipse(18, 0, 14, 14)
            badge_font = QGuiFont("Segoe UI", 7, QGuiFont.Weight.Bold)
            painter.setFont(badge_font)
            painter.setPen(QColor("white"))
            from PySide6.QtCore import QRect
            painter.drawText(QRect(18, 0, 14, 14), Qt.AlignmentFlag.AlignCenter,
                             str(min(count, 99)))
        painter.end()
        return QIcon(pix)

    def _setup_tray(self):
        if not QSystemTrayIcon.isSystemTrayAvailable():
            return
        self._tray = QSystemTrayIcon(self)
        self._tray.setIcon(self._make_tray_icon(0))
        self._tray.setToolTip("SSL Control Center")

        tray_menu = QMenu()
        tray_menu.setStyleSheet(f"""
            QMenu {{ background: {SURFACE1}; color: {TEXT}; border: 1px solid {BORDER}; border-radius: 8px; padding: 4px; }}
            QMenu::item {{ padding: 7px 24px; border-radius: 4px; }}
            QMenu::item:selected {{ background: {SURFACE2}; }}
        """)

        show_action = QAction("Show", self)
        show_action.triggered.connect(self._tray_show)
        tray_menu.addAction(show_action)

        check_action = QAction("Run Check Now", self)
        check_action.triggered.connect(self._run_monitor)
        tray_menu.addAction(check_action)

        tray_menu.addSeparator()
        quit_action = QAction("Quit", self)
        quit_action.triggered.connect(QApplication.quit)
        tray_menu.addAction(quit_action)

        self._tray.setContextMenu(tray_menu)
        self._tray.activated.connect(
            lambda reason: self._tray_show()
            if reason == QSystemTrayIcon.ActivationReason.DoubleClick else None
        )
        self._tray.show()

        self._tray_timer = QTimer(self)
        self._tray_timer.timeout.connect(self._update_tray)
        self._tray_timer.start(300_000)
        self._update_tray()

    def _update_tray(self):
        if not hasattr(self, "_tray"):
            return
        try:
            from database.db import get_setting
            threshold = int(get_setting("alert_threshold_days", "30"))
        except Exception:
            threshold = 30
        count = get_expiring_domain_count(threshold)
        self._tray.setIcon(self._make_tray_icon(count))
        tip = (f"SSL Control Center — {count} domain(s) expiring soon"
               if count else "SSL Control Center — all clear")
        self._tray.setToolTip(tip)

    def _tray_show(self):
        self.showNormal()
        self.raise_()
        self.activateWindow()

    def closeEvent(self, event):
        from database.db import get_setting
        minimize_to_tray = get_setting("minimize_to_tray", "false") == "true"
        if minimize_to_tray and hasattr(self, "_tray") and self._tray.isVisible():
            self.hide()
            self._tray.showMessage(
                "SSL Control Center",
                "Running in the background. Double-click the tray icon to reopen.",
                QSystemTrayIcon.MessageIcon.Information,
                3000,
            )
            event.ignore()
            return
        SSHManager.disconnect_all()
        MonitoringService.stop()
        super().closeEvent(event)
