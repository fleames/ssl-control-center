"""
SSL Control Center - Certificate Viewer Dialog
Displays detailed certificate information with local/public comparison.
"""

from PySide6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QTextEdit, QLabel, QPushButton,
    QTabWidget, QWidget, QScrollArea, QGroupBox, QGridLayout,
)
from PySide6.QtCore import Qt, Signal, QThread, QObject

from services.ssl_service import SSLService
from ui.themes import TEXT, SURFACE0, SURFACE1, BLUE, GREEN, RED, BASE, HEALTHY, WARNING, CRITICAL
from ui.widgets.status_badge import StatusBadge


class CertViewerDialog(QDialog):
    """Dialog showing detailed certificate info and comparison."""

    def __init__(self, server_id: int, server_name: str, domain: str, parent=None):
        super().__init__(parent)
        self._server_id = server_id
        self._server_name = server_name
        self._domain = domain

        self.setWindowTitle(f"Certificate: {domain}")
        self.setMinimumSize(750, 600)
        self.resize(800, 650)

        self._setup_ui()
        self._load_data()

    def _setup_ui(self):
        layout = QVBoxLayout(self)
        layout.setSpacing(12)

        # Title
        title = QLabel(f"🔒 {self._domain}")
        title.setStyleSheet("font-size: 18px; font-weight: 700; color: #CDD6F4; background: transparent;")
        layout.addWidget(title)

        subtitle = QLabel(f"Server: {self._server_name}  |  ID: {self._server_id}")
        subtitle.setStyleSheet("font-size: 12px; color: #6C7086; background: transparent;")
        layout.addWidget(subtitle)

        # Tab widget for local / public / compare
        self._tabs = QTabWidget()
        layout.addWidget(self._tabs)

        # Local tab
        self._local_tab = QWidget()
        local_layout = QVBoxLayout(self._local_tab)
        self._local_text = self._make_info_widget()
        local_layout.addWidget(self._local_text)
        self._tabs.addTab(self._local_tab, "Local Certificate")

        # Public tab
        self._public_tab = QWidget()
        public_layout = QVBoxLayout(self._public_tab)
        self._public_text = self._make_info_widget()
        public_layout.addWidget(self._public_text)
        self._tabs.addTab(self._public_tab, "Public Certificate")

        # Compare tab
        self._compare_tab = QWidget()
        compare_layout = QVBoxLayout(self._compare_tab)
        self._compare_text = QTextEdit()
        self._compare_text.setReadOnly(True)
        compare_layout.addWidget(self._compare_text)
        self._tabs.addTab(self._compare_tab, "Comparison")

        # Close button
        close_btn = QPushButton("Close")
        close_btn.clicked.connect(self.accept)
        close_btn.setStyleSheet(f"""
            QPushButton {{
                background: #313244; color: {TEXT}; border: 1px solid #45475A;
                border-radius: 6px; padding: 8px 24px; font-size: 13px;
            }}
            QPushButton:hover {{ background: #45475A; }}
        """)
        layout.addWidget(close_btn, alignment=Qt.AlignmentFlag.AlignRight)

    def _make_info_widget(self) -> QTextEdit:
        text = QTextEdit()
        text.setReadOnly(True)
        text.setStyleSheet(f"""
            QTextEdit {{
                background: {SURFACE0}; color: {TEXT};
                border: 1px solid #313244; border-radius: 6px;
                font-family: 'Consolas', 'Courier New', monospace;
                font-size: 13px; padding: 8px;
            }}
        """)
        return text

    def _load_data(self):
        class _Worker(QObject):
            finished = Signal(dict, dict)
            def run(self, sid, domain):
                local = SSLService.get_remote_cert_info(sid, domain)
                public = SSLService.get_public_cert_info(domain)
                self.finished.emit(local or {}, public or {})

        self._thread = QThread()
        self._worker = _Worker()
        self._worker.moveToThread(self._thread)
        self._thread.started.connect(lambda: self._worker.run(self._server_id, self._domain))
        self._worker.finished.connect(self._on_data_loaded)
        self._worker.finished.connect(self._thread.quit)
        self._thread.finished.connect(self._thread.deleteLater)
        self._thread.start()

    def _on_data_loaded(self, local: dict, public: dict):
        # Local
        local_lines = self._format_cert(local, "Local")
        self._local_text.setText("\n".join(local_lines))

        # Public
        public_lines = self._format_cert(public, "Public")
        self._public_text.setText("\n".join(public_lines))

        # Comparison
        compare_lines = self._format_comparison(local, public)
        self._compare_text.setText("\n".join(compare_lines))

    def _format_cert(self, cert: dict, label: str) -> list:
        if not cert:
            return [f"No {label} certificate data available."]

        status = cert.get("status", "unknown")
        days = cert.get("days_remaining")
        color = GREEN if status == "healthy" else (WARNING if status == "warning" else RED)

        return [
            f"{'═' * 50}",
            f"  {label} Certificate",
            f"{'═' * 50}",
            "",
            f"  Status:       {status.upper()}",
            f"  Domain:       {cert.get('subject', 'N/A')}",
            f"  Issuer:       {cert.get('issuer', 'N/A')}",
            f"  Issued:       {cert.get('issued_date', 'N/A')}",
            f"  Expires:      {cert.get('expiry_date', 'N/A')}",
            f"  Days Left:    {days if days is not None else 'N/A'}",
            f"  Algorithm:    {cert.get('algorithm', 'N/A')}",
            f"  Serial:       {cert.get('serial_number', 'N/A')}",
            "",
            f"  Fingerprint:",
            f"  {cert.get('fingerprint_formatted', 'N/A')}",
            "",
            f"  Subject Alternative Names:",
            "  " + ", ".join(cert.get("sans", [])) if cert.get("sans") else "  None",
            "",
            f"  Path: {cert.get('cert_path', 'N/A')}" if cert.get("cert_path") else "",
        ]

    def _format_comparison(self, local: dict, public: dict) -> list:
        lines = ["COMPARISON RESULT", "=" * 40, ""]

        if not local and not public:
            lines.append("❌ No data available for comparison.")
            return lines

        if not local:
            lines.append("❌ Local certificate not found on server.")
            return lines

        if not public or public.get("status") == "error":
            lines.append("⚠ Public certificate not reachable or has errors.")
            if public.get("error"):
                lines.append(f"   Error: {public['error']}")
            return lines

        local_fp = local.get("fingerprint", "")
        public_fp = public.get("fingerprint", "")

        if local_fp == public_fp:
            lines.append("✅ MATCH — Local and public certificates are identical.")
            lines.append(f"   Fingerprint: {local.get('fingerprint_formatted', 'N/A')}")
        else:
            lines.append("❌ MISMATCH — Certificates differ!")
            lines.append(f"   Local:  {local.get('fingerprint_formatted', 'N/A')}")
            lines.append(f"   Public: {public.get('fingerprint_formatted', 'N/A')}")

        lines.append("")
        lines.append("─" * 30)
        lines.append("  Expiry Comparison")
        lines.append(f"  Local:  {local.get('expiry_date', 'N/A')} ({local.get('days_remaining', '?')} days)")
        lines.append(f"  Public: {public.get('expiry_date', 'N/A')} ({public.get('days_remaining', '?')} days)")

        lines.append("")
        lines.append("─" * 30)
        lines.append("  Issuer Comparison")
        lines.append(f"  Local:  {local.get('issuer', 'N/A')}")
        lines.append(f"  Public: {public.get('issuer', 'N/A')}")

        return lines