"""
SSL Control Center - Server Health Tab
Shows CPU, RAM, Disk, Uptime, Caddy status, live Caddy logs, and Docker containers.
"""

import re

from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QFrame,
    QPushButton, QTableWidget, QTableWidgetItem, QHeaderView,
    QScrollArea, QAbstractItemView, QProgressBar, QTextEdit, QComboBox,
)
from PySide6.QtCore import Qt, Signal, QThread, QObject

from services.health_service import HealthService
from services.docker_service import DockerService
from services.caddy_service import CaddyService
from core.ssh_manager import SSHManager
from ui.themes import (
    TEXT, SUBTEXT0, BLUE, GREEN, PEACH, RED, YELLOW,
    SURFACE0, SURFACE1, SURFACE2, BASE, BORDER, BORDER_EM,
)


class MetricCard(QFrame):
    """A metric card with value label and optional percentage progress bar."""

    def __init__(self, title: str, value: str, color: str):
        super().__init__()
        self.setStyleSheet(f"""
            QFrame {{
                background: {SURFACE0};
                border: 1px solid {BORDER};
                border-radius: 8px;
                min-width: 180px;
            }}
        """)
        layout = QVBoxLayout(self)
        layout.setSpacing(6)
        layout.setContentsMargins(16, 14, 16, 14)

        title_lbl = QLabel(title.upper())
        title_lbl.setStyleSheet(
            f"color: {SUBTEXT0}; font-size: 10px; font-weight: 700; "
            f"letter-spacing: 0.8px; background: transparent;"
        )
        layout.addWidget(title_lbl)

        self._value_lbl = QLabel(value)
        self._value_lbl.setStyleSheet(
            f"color: {color}; font-size: 26px; font-weight: 700; background: transparent;"
        )
        layout.addWidget(self._value_lbl)

        self._progress = QProgressBar()
        self._progress.setRange(0, 100)
        self._progress.setTextVisible(False)
        self._progress.setFixedHeight(3)
        self._progress.setVisible(False)
        self._progress.setStyleSheet(f"""
            QProgressBar {{ background: {SURFACE2}; border: none; border-radius: 1px; }}
            QProgressBar::chunk {{ background: {color}; border-radius: 1px; }}
        """)
        layout.addWidget(self._progress)
        self._color = color

    def set_value(self, value: str, color: str = None):
        self._value_lbl.setText(value)
        bar_color = color or self._color

        m = re.search(r"(\d+(?:\.\d+)?)%", value)
        if m:
            pct = float(m.group(1))
            self._progress.setValue(int(pct))
            bar_color = RED if pct >= 90 else (YELLOW if pct >= 70 else GREEN)
            self._progress.setStyleSheet(f"""
                QProgressBar {{ background: {SURFACE2}; border: none; border-radius: 1px; }}
                QProgressBar::chunk {{ background: {bar_color}; border-radius: 1px; }}
            """)
            self._progress.setVisible(True)
        else:
            self._progress.setVisible(False)

        if color:
            self._value_lbl.setStyleSheet(
                f"color: {color}; font-size: 26px; font-weight: 700; background: transparent;"
            )


class ServerHealthTab(QWidget):
    """Server health metrics, Caddy status, live logs, and Docker tab."""

    def __init__(self, main_window=None):
        super().__init__()
        self._main = main_window
        self._server_id = None
        self._setup_ui()

    def _setup_ui(self):
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setStyleSheet(f"QScrollArea {{ border: none; background: {BASE}; }}")

        content = QWidget()
        layout = QVBoxLayout(content)
        layout.setSpacing(20)
        layout.setContentsMargins(28, 24, 28, 28)

        # ── Header ───────────────────────────────────────────
        self._server_lbl = QLabel("Select a server from the sidebar")
        self._server_lbl.setStyleSheet(
            f"font-size: 20px; font-weight: 700; color: {TEXT}; background: transparent;"
        )
        layout.addWidget(self._server_lbl)

        # ── Metrics ──────────────────────────────────────────
        layout.addWidget(self._section("SERVER METRICS"))

        self._metrics_row = QHBoxLayout()
        self._metrics_row.setSpacing(12)

        self._cpu_card    = MetricCard("CPU Usage",  "--", BLUE)
        self._ram_card    = MetricCard("RAM Usage",  "--", PEACH)
        self._disk_card   = MetricCard("Disk Usage", "--", GREEN)
        self._uptime_card = MetricCard("Uptime",     "--", SUBTEXT0)

        for card in [self._cpu_card, self._ram_card, self._disk_card, self._uptime_card]:
            self._metrics_row.addWidget(card)
        self._metrics_row.addStretch()
        layout.addLayout(self._metrics_row)

        btn_row = QHBoxLayout()
        self._refresh_btn = self._btn("Refresh Metrics")
        self._refresh_btn.clicked.connect(self._refresh_metrics)
        btn_row.addWidget(self._refresh_btn)
        btn_row.addStretch()
        layout.addLayout(btn_row)

        layout.addWidget(self._divider())

        # ── Caddy Status ──────────────────────────────────────
        layout.addWidget(self._section("CADDY STATUS"))

        self._caddy_frame = QFrame()
        self._caddy_frame.setStyleSheet(f"""
            QFrame {{
                background: {SURFACE0}; border: 1px solid {BORDER}; border-radius: 8px;
            }}
        """)
        caddy_inner = QVBoxLayout(self._caddy_frame)
        caddy_inner.setContentsMargins(14, 12, 14, 12)
        self._caddy_text = QLabel("Select a server to view Caddy status.")
        self._caddy_text.setStyleSheet(
            f"color: {SUBTEXT0}; font-size: 12px; background: transparent; font-family: monospace;"
        )
        self._caddy_text.setWordWrap(True)
        caddy_inner.addWidget(self._caddy_text)
        layout.addWidget(self._caddy_frame)

        layout.addWidget(self._divider())

        # ── Caddy Logs ────────────────────────────────────────
        layout.addWidget(self._section("CADDY LOGS"))

        log_ctrl = QHBoxLayout()
        log_ctrl.setSpacing(8)

        self._log_lines_combo = QComboBox()
        self._log_lines_combo.addItems(["50 lines", "100 lines", "200 lines"])
        self._log_lines_combo.setCurrentIndex(1)
        self._log_lines_combo.setFixedWidth(110)
        log_ctrl.addWidget(self._log_lines_combo)

        self._load_logs_btn = self._btn("Load Logs")
        self._load_logs_btn.clicked.connect(self._load_caddy_logs)
        log_ctrl.addWidget(self._load_logs_btn)

        log_ctrl.addStretch()
        layout.addLayout(log_ctrl)

        self._log_view = QTextEdit()
        self._log_view.setReadOnly(True)
        self._log_view.setMinimumHeight(220)
        self._log_view.setMaximumHeight(380)
        self._log_view.setStyleSheet(f"""
            QTextEdit {{
                background: {BASE}; color: {TEXT};
                border: 1px solid {BORDER}; border-radius: 8px;
                font-family: 'Consolas', 'Courier New', monospace;
                font-size: 11px; padding: 10px;
                line-height: 1.5;
            }}
        """)
        self._log_view.setPlaceholderText("Click 'Load Logs' to fetch recent Caddy journal entries.")
        layout.addWidget(self._log_view)

        layout.addWidget(self._divider())

        # ── Docker ────────────────────────────────────────────
        layout.addWidget(self._section("DOCKER CONTAINERS"))

        self._docker_table = QTableWidget(0, 6)
        self._docker_table.setHorizontalHeaderLabels(
            ["Container", "Image", "Status", "Net I/O", "Ports", "ID"]
        )
        self._docker_table.horizontalHeader().setStretchLastSection(True)
        self._docker_table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
        self._docker_table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self._docker_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        h = self._docker_table.horizontalHeader()
        h.resizeSection(0, 170)
        h.resizeSection(1, 160)
        h.resizeSection(2, 90)
        h.resizeSection(3, 130)
        h.resizeSection(4, 180)
        # Set tooltip on "Net I/O" header section via a workaround
        self._docker_table.horizontalHeaderItem(3) if self._docker_table.horizontalHeaderItem(3) else None
        layout.addWidget(self._docker_table)

        layout.addStretch()
        scroll.setWidget(content)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(scroll)

    # ── Helpers ───────────────────────────────────────────────

    def _section(self, text: str) -> QLabel:
        lbl = QLabel(text)
        lbl.setStyleSheet(
            f"color: {SUBTEXT0}; font-size: 10px; font-weight: 700; "
            f"letter-spacing: 1px; background: transparent;"
        )
        return lbl

    def _divider(self) -> QFrame:
        line = QFrame()
        line.setFixedHeight(1)
        line.setStyleSheet(f"background: {BORDER};")
        return line

    def _btn(self, text: str) -> QPushButton:
        btn = QPushButton(text)
        btn.setStyleSheet(f"""
            QPushButton {{
                background: {SURFACE0}; color: {TEXT};
                border: 1px solid {BORDER}; border-radius: 6px;
                padding: 7px 16px; font-size: 13px; font-weight: 500;
            }}
            QPushButton:hover {{ background: {SURFACE1}; border-color: {BORDER_EM}; }}
            QPushButton:disabled {{ color: {SUBTEXT0}; }}
        """)
        return btn

    # ── Data loading ──────────────────────────────────────────

    def refresh_for_server(self, server_id: int = None):
        self._server_id = server_id
        if not server_id:
            self._server_lbl.setText("Select a server from the sidebar")
            self._log_view.clear()
            return

        from database.db import get_server
        server = get_server(server_id)
        if server:
            self._server_lbl.setText(
                f"{server['name']}  "
                f"<span style='color:{SUBTEXT0}; font-size:13px; font-weight:400;'>"
                f"{server.get('hostname', '')}:{server.get('ssh_port', 22)}</span>"
            )
            self._server_lbl.setTextFormat(Qt.TextFormat.RichText)
        self._refresh_metrics()

    def _refresh_metrics(self):
        if not self._server_id:
            return
        self._refresh_btn.setEnabled(False)
        self._caddy_text.setText("Loading...")

        class _Worker(QObject):
            finished = Signal(dict, dict, dict)
            def run(self, sid):
                health     = HealthService.gather_metrics(sid)
                docker_cnt = DockerService.get_container_count(sid)
                containers = DockerService.list_containers(sid)
                net_stats  = DockerService.get_container_stats(sid)
                caddy      = CaddyService.get_status(sid)
                self.finished.emit(
                    health,
                    {"count": docker_cnt, "containers": containers, "stats": net_stats},
                    caddy,
                )

        self._health_thread = QThread()
        self._health_worker = _Worker()
        self._health_worker.moveToThread(self._health_thread)
        self._health_thread.started.connect(lambda: self._health_worker.run(self._server_id))
        self._health_worker.finished.connect(self._on_metrics_loaded)
        self._health_worker.finished.connect(self._health_thread.quit)
        self._health_thread.finished.connect(self._health_thread.deleteLater)
        self._health_thread.start()

    def _on_metrics_loaded(self, health: dict, docker_info: dict, caddy: dict):
        self._refresh_btn.setEnabled(True)

        self._cpu_card.set_value(health.get("cpu_usage", "N/A"))
        self._ram_card.set_value(health.get("ram_usage", "N/A"))
        self._disk_card.set_value(health.get("disk_usage", "N/A"))
        self._uptime_card.set_value(health.get("uptime", "N/A"))

        caddy_lines = [
            f"Status:   {caddy.get('status_text', 'Unknown')}",
            f"Version:  {caddy.get('version', 'N/A')}",
            f"PID:      {caddy.get('pid', 'N/A')}",
            f"Uptime:   {caddy.get('uptime', 'N/A')}",
        ]
        status_text = caddy.get("status_text", "").lower()
        color = GREEN if ("active" in status_text or "running" in status_text) else RED
        self._caddy_text.setStyleSheet(
            f"color: {color}; font-size: 12px; background: transparent; font-family: monospace;"
        )
        self._caddy_text.setText("\n".join(caddy_lines))

        from PySide6.QtGui import QColor
        containers = docker_info.get("containers", [])
        net_stats  = docker_info.get("stats", {})
        self._docker_table.setRowCount(len(containers))
        for i, c in enumerate(containers):
            name = c.get("name", "")
            self._docker_table.setItem(i, 0, QTableWidgetItem(name))
            self._docker_table.setItem(i, 1, QTableWidgetItem(c.get("image", "")))

            status_item = QTableWidgetItem(c.get("status", ""))
            if "up" in c.get("status", "").lower():
                status_item.setForeground(QColor(GREEN))
            else:
                status_item.setForeground(QColor(RED))
            self._docker_table.setItem(i, 2, status_item)

            # Net I/O from docker stats
            s = net_stats.get(name, {})
            net_item = QTableWidgetItem(s.get("net_io", "—"))
            net_item.setForeground(QColor(SUBTEXT0))
            net_item.setToolTip(
                f"Network I/O  (received / sent)\n"
                f"CPU: {s.get('cpu', '—')}   Mem: {s.get('mem_perc', '—')}"
            )
            self._docker_table.setItem(i, 3, net_item)

            self._docker_table.setItem(i, 4, QTableWidgetItem(c.get("ports", "")))
            self._docker_table.setItem(i, 5, QTableWidgetItem(c.get("container_id", "")))

    # ── Caddy log viewer ──────────────────────────────────────

    def _load_caddy_logs(self):
        if not self._server_id:
            self._log_view.setPlaceholderText("Select a server first.")
            return

        self._load_logs_btn.setEnabled(False)
        self._log_view.setHtml(
            f"<span style='color:{SUBTEXT0}; font-family:monospace;'>Loading logs…</span>"
        )

        lines_text = self._log_lines_combo.currentText()
        try:
            lines = int(lines_text.split()[0])
        except (ValueError, IndexError):
            lines = 100

        class _LogThread(QThread):
            done = Signal(str)
            def __init__(self, sid, n):
                super().__init__()
                self._sid = sid
                self._n = n
            def run(self):
                log_text = CaddyService.view_logs(self._sid, self._n)
                self.done.emit(log_text)

        self._log_thread = _LogThread(self._server_id, lines)

        def _on_done(text: str):
            self._load_logs_btn.setEnabled(True)
            self._log_view.setHtml(self._colorize_logs(text))
            # Scroll to bottom to show most recent entries
            sb = self._log_view.verticalScrollBar()
            sb.setValue(sb.maximum())

        self._log_thread.done.connect(_on_done)
        self._log_thread.finished.connect(self._log_thread.deleteLater)
        self._log_thread.start()

    @staticmethod
    def _colorize_logs(text: str) -> str:
        """Convert plain Caddy log text to HTML with colored lines."""
        if not text or not text.strip():
            return f"<span style='color:{SUBTEXT0}; font-family:monospace;'>No log output returned.</span>"

        lines_html = []
        for raw_line in text.split("\n"):
            escaped = (
                raw_line
                .replace("&", "&amp;")
                .replace("<", "&lt;")
                .replace(">", "&gt;")
                .replace(" ", "&nbsp;")
            )
            low = raw_line.lower()
            if any(k in low for k in ("error", "failed", "fatal", "panic", "acme: failed")):
                color = RED
            elif any(k in low for k in ("warn", "warning", "ratelimit", "rate limit")):
                color = YELLOW
            elif "acme" in low and "certificate" in low:
                color = BLUE
            else:
                color = SUBTEXT0
            lines_html.append(
                f"<span style='color:{color}; font-family:\"Consolas\",monospace; font-size:11px;'>"
                f"{escaped}</span>"
            )

        return (
            f"<div style='background:{BASE}; padding:4px;'>"
            + "<br>".join(lines_html)
            + "</div>"
        )
