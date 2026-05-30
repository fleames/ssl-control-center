"""
SSL Control Center - Dashboard Tab
Overview with summary cards, Caddy controls, and quick actions.
"""

from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QFrame, QLabel, QPushButton,
    QScrollArea,
)
from PySide6.QtCore import Qt, Signal, QThread, QObject

from database.db import get_global_summary, get_domain_summary
from services.caddy_service import CaddyService
from services.monitoring_service import MonitoringService
from config.settings import AppSettings, get_alert_threshold
from ui.themes import (
    TEXT, SUBTEXT0, BLUE, GREEN, PEACH, RED, MAUVE,
    SURFACE0, SURFACE1, SURFACE2, BASE, BORDER, BORDER_EM,
)
from ui.widgets.toast import ToastNotification


class SummaryCard(QFrame):
    """A summary statistic card with accent left border."""

    def __init__(self, title: str, value: str, color: str):
        super().__init__()
        self.setObjectName("summaryCard")
        self._color = color
        self._apply_style(False)
        layout = QVBoxLayout(self)
        layout.setSpacing(8)
        layout.setContentsMargins(16, 14, 16, 14)

        title_lbl = QLabel(title.upper())
        title_lbl.setStyleSheet(
            f"color: {SUBTEXT0}; font-size: 10px; font-weight: 700; "
            f"letter-spacing: 0.8px; background: transparent;"
        )
        layout.addWidget(title_lbl)

        self._value_lbl = QLabel(str(value))
        self._value_lbl.setStyleSheet(
            f"color: {color}; font-size: 32px; font-weight: 700; background: transparent;"
        )
        layout.addWidget(self._value_lbl)

    def _apply_style(self, hovered: bool):
        border_left_color = self._color if hovered else BORDER
        self.setStyleSheet(f"""
            #summaryCard {{
                background: {SURFACE0};
                border: 1px solid {BORDER};
                border-left: 3px solid {border_left_color};
                border-radius: 8px;
                min-width: 140px;
            }}
        """)

    def enterEvent(self, event):
        self._apply_style(True)
        super().enterEvent(event)

    def leaveEvent(self, event):
        self._apply_style(False)
        super().leaveEvent(event)

    def set_value(self, value: str, color: str = None):
        self._value_lbl.setText(str(value))
        if color:
            self._color = color
            self._apply_style(False)
            self._value_lbl.setStyleSheet(
                f"color: {color}; font-size: 32px; font-weight: 700; background: transparent;"
            )


class DashboardTab(QWidget):
    """Dashboard overview tab."""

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
        layout.setSpacing(24)
        layout.setContentsMargins(28, 24, 28, 28)

        # ── Header ──────────────────────────────────────────
        header_row = QHBoxLayout()

        title_col = QVBoxLayout()
        title_col.setSpacing(4)

        title = QLabel("Dashboard")
        title.setStyleSheet(
            f"font-size: 20px; font-weight: 700; color: {TEXT}; background: transparent;"
        )
        title_col.addWidget(title)

        self._server_label = QLabel("All Servers")
        self._server_label.setStyleSheet(
            f"font-size: 12px; color: {SUBTEXT0}; background: transparent;"
        )
        title_col.addWidget(self._server_label)
        header_row.addLayout(title_col)
        header_row.addStretch()
        layout.addLayout(header_row)

        # ── Summary Cards ────────────────────────────────────
        section_lbl = QLabel("OVERVIEW")
        section_lbl.setStyleSheet(
            f"color: {SUBTEXT0}; font-size: 10px; font-weight: 700; "
            f"letter-spacing: 1px; background: transparent;"
        )
        layout.addWidget(section_lbl)

        cards_layout = QHBoxLayout()
        cards_layout.setSpacing(12)

        self._card_servers = SummaryCard("Servers",       "0", BLUE)
        self._card_domains  = SummaryCard("Total Domains", "0", BLUE)
        self._card_healthy  = SummaryCard("Healthy",       "0", GREEN)
        self._card_warning  = SummaryCard("Expiring",      "0", PEACH)
        self._card_expired  = SummaryCard("Expired",       "0", RED)
        self._card_failed   = SummaryCard("Failed",        "0", RED)

        for card in [
            self._card_servers, self._card_domains, self._card_healthy,
            self._card_warning, self._card_expired, self._card_failed,
        ]:
            cards_layout.addWidget(card)
        cards_layout.addStretch()
        layout.addLayout(cards_layout)

        # ── Divider ──────────────────────────────────────────
        divider = QFrame()
        divider.setFixedHeight(1)
        divider.setStyleSheet(f"background: {BORDER};")
        layout.addWidget(divider)

        # ── Quick Actions ────────────────────────────────────
        actions_lbl = QLabel("QUICK ACTIONS")
        actions_lbl.setStyleSheet(
            f"color: {SUBTEXT0}; font-size: 10px; font-weight: 700; "
            f"letter-spacing: 1px; background: transparent;"
        )
        layout.addWidget(actions_lbl)

        btn_layout = QHBoxLayout()
        btn_layout.setSpacing(8)

        self._btn_refresh = self._btn_primary("Refresh Stats")
        self._btn_refresh.clicked.connect(self.refresh_all)

        self._btn_monitor = self._btn_secondary("Run Monitor Check")
        self._btn_monitor.clicked.connect(self._run_monitor)

        self._btn_restart = self._btn_secondary("Restart Caddy")
        self._btn_restart.clicked.connect(self._restart_caddy)

        self._btn_reload = self._btn_secondary("Reload Caddy")
        self._btn_reload.clicked.connect(self._reload_caddy)

        btn_layout.addWidget(self._btn_refresh)
        btn_layout.addWidget(self._btn_monitor)
        btn_layout.addWidget(self._btn_restart)
        btn_layout.addWidget(self._btn_reload)
        btn_layout.addStretch()
        layout.addLayout(btn_layout)

        # ── Status ───────────────────────────────────────────
        self._status_lbl = QLabel("")
        self._status_lbl.setStyleSheet(
            f"color: {SUBTEXT0}; font-size: 12px; background: transparent;"
        )
        layout.addWidget(self._status_lbl)

        layout.addStretch()
        scroll.setWidget(content)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(scroll)

    def _btn_primary(self, text: str) -> QPushButton:
        btn = QPushButton(text)
        btn.setStyleSheet(f"""
            QPushButton {{
                background: {BLUE}; color: {BASE};
                border: none; border-radius: 6px;
                padding: 8px 18px; font-size: 13px; font-weight: 600;
            }}
            QPushButton:hover {{ background: #5A9CF8; }}
            QPushButton:disabled {{ background: {SURFACE2}; color: {SUBTEXT0}; }}
        """)
        return btn

    def _btn_secondary(self, text: str) -> QPushButton:
        btn = QPushButton(text)
        btn.setStyleSheet(f"""
            QPushButton {{
                background: {SURFACE0}; color: {TEXT};
                border: 1px solid {BORDER}; border-radius: 6px;
                padding: 8px 18px; font-size: 13px; font-weight: 500;
            }}
            QPushButton:hover {{ background: {SURFACE1}; border-color: {BORDER_EM}; }}
            QPushButton:disabled {{ color: {SUBTEXT0}; }}
        """)
        return btn

    # ── Data ─────────────────────────────────────────────────

    def refresh_all(self):
        self._server_id = None
        self._server_label.setText("All Servers")
        self._do_refresh(None)

    def refresh_for_server(self, server_id: int):
        self._server_id = server_id
        from database.db import get_server
        server = get_server(server_id)
        name = server["name"] if server else f"Server #{server_id}"
        self._server_label.setText(name)
        self._do_refresh(server_id)

    def _do_refresh(self, server_id):
        summary = get_domain_summary(server_id) if server_id else get_global_summary()
        total_servers = summary.get("total_servers", 0)

        self._card_servers.set_value(str(total_servers), BLUE)
        self._card_domains.set_value(str(summary["total"]), BLUE)
        self._card_healthy.set_value(str(summary["healthy"]), GREEN)
        self._card_warning.set_value(str(summary["expiring_soon"]), PEACH)
        self._card_expired.set_value(str(summary["expired"]), RED)
        self._card_failed.set_value(str(summary["mismatch"]), RED)

        threshold = get_alert_threshold()
        self._status_lbl.setText(f"Alert threshold: {threshold} days before expiry")

    # ── Caddy ─────────────────────────────────────────────────

    def _run_monitor(self):
        if self._main:
            self._main._run_monitor()

    def _get_active_server_id(self):
        if self._server_id:
            return self._server_id
        if self._main and hasattr(self._main, "_current_server_id"):
            sid = self._main._current_server_id
            if sid:
                return sid
        return None

    def _restart_caddy(self):
        server_id = self._get_active_server_id()
        if not server_id:
            ToastNotification.show_toast(self, "Select a server from the sidebar first", "warning")
            return

        from PySide6.QtWidgets import QMessageBox
        reply = QMessageBox.question(
            self, "Restart Caddy",
            "Restart Caddy on this server?\n\nActive connections will be briefly interrupted.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if reply != QMessageBox.StandardButton.Yes:
            return

        self._btn_restart.setEnabled(False)
        self._status_lbl.setText("Restarting Caddy...")

        class _Worker(QObject):
            finished = Signal(bool, str)
            def run(self, sid):
                ok, msg = CaddyService.restart(sid)
                self.finished.emit(ok, msg)

        self._caddy_thread = QThread()
        self._caddy_worker = _Worker()
        self._caddy_worker.moveToThread(self._caddy_thread)
        self._caddy_thread.started.connect(lambda: self._caddy_worker.run(server_id))
        self._caddy_worker.finished.connect(self._on_caddy_action_done)
        self._caddy_worker.finished.connect(self._caddy_thread.quit)
        self._caddy_thread.finished.connect(self._caddy_thread.deleteLater)
        self._caddy_thread.start()

    def _reload_caddy(self):
        server_id = self._get_active_server_id()
        if not server_id:
            ToastNotification.show_toast(self, "Select a server from the sidebar first", "warning")
            return

        from PySide6.QtWidgets import QMessageBox
        reply = QMessageBox.question(
            self, "Reload Caddy",
            "Reload Caddy configuration?\nThis is a graceful reload — active connections are not interrupted.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if reply != QMessageBox.StandardButton.Yes:
            return

        self._btn_reload.setEnabled(False)
        self._status_lbl.setText("Reloading Caddy...")

        class _Worker(QObject):
            finished = Signal(bool, str)
            def run(self, sid):
                ok, msg = CaddyService.reload(sid)
                self.finished.emit(ok, msg)

        self._caddy_thread = QThread()
        self._caddy_worker = _Worker()
        self._caddy_worker.moveToThread(self._caddy_thread)
        self._caddy_thread.started.connect(lambda: self._caddy_worker.run(server_id))
        self._caddy_worker.finished.connect(self._on_caddy_action_done)
        self._caddy_worker.finished.connect(self._caddy_thread.quit)
        self._caddy_thread.finished.connect(self._caddy_thread.deleteLater)
        self._caddy_thread.start()

    def _on_caddy_action_done(self, success: bool, message: str):
        self._btn_restart.setEnabled(True)
        self._btn_reload.setEnabled(True)
        if success:
            self._status_lbl.setText(message)
            self._status_lbl.setStyleSheet(
                f"color: {GREEN}; font-size: 12px; background: transparent;"
            )
            ToastNotification.show_toast(self, message, "success")
        else:
            self._status_lbl.setText(message)
            self._status_lbl.setStyleSheet(
                f"color: {RED}; font-size: 12px; background: transparent;"
            )
            ToastNotification.show_toast(self, message, "error")
