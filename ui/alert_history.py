"""
SSL Control Center - Alert History Tab
View all fired alerts with level, channel, and message.
"""

from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QTableView, QHeaderView,
    QLineEdit, QPushButton, QLabel, QComboBox, QAbstractItemView,
    QMenu, QApplication,
)
from PySide6.QtCore import Qt, QAbstractTableModel, QModelIndex
from PySide6.QtGui import QColor

from database.db import get_recent_alerts
from ui.themes import (
    TEXT, SUBTEXT0, BLUE, GREEN, RED, PEACH, YELLOW,
    SURFACE0, SURFACE1, SURFACE2, BASE, BORDER, BORDER_EM,
)


class AlertTableModel(QAbstractTableModel):
    COLUMNS = ["Date", "Server", "Domain", "Level", "Type", "Message", "Channels"]

    def __init__(self, parent=None):
        super().__init__(parent)
        self._data = []
        self._all_data = []
        self._text_filter = ""
        self._level_filter = "All"

    def rowCount(self, parent=QModelIndex()):
        return len(self._data)

    def columnCount(self, parent=QModelIndex()):
        return len(self.COLUMNS)

    def headerData(self, section, orientation, role):
        if orientation == Qt.Orientation.Horizontal and role == Qt.ItemDataRole.DisplayRole:
            return self.COLUMNS[section]
        return None

    def data(self, index, role):
        if not index.isValid():
            return None
        row = self._data[index.row()]
        col = index.column()

        if role == Qt.ItemDataRole.DisplayRole:
            if col == 0:
                ts = row.get("created_at") or ""
                return ts[:16].replace("T", " ")
            elif col == 1:
                return row.get("server_name", "") or ""
            elif col == 2:
                return row.get("domain", "") or ""
            elif col == 3:
                return (row.get("level") or "INFO").upper()
            elif col == 4:
                return row.get("alert_type", "") or ""
            elif col == 5:
                msg = row.get("message", "") or ""
                return msg[:100] + ("…" if len(msg) > 100 else "")
            elif col == 6:
                return row.get("channels", "") or ""

        if role == Qt.ItemDataRole.ForegroundRole:
            level = (row.get("level") or "INFO").upper()
            if col == 3:
                if level == "ERROR":
                    return QColor(RED)
                if level == "WARNING":
                    return QColor(YELLOW)
                return QColor(GREEN)
            return QColor(TEXT)

        if role == Qt.ItemDataRole.UserRole:
            return row

        return None

    def set_alerts(self, rows: list):
        self.beginResetModel()
        self._all_data = rows
        self._apply_filter()
        self.endResetModel()

    def set_text_filter(self, text: str):
        self._text_filter = text.lower()
        self.beginResetModel()
        self._apply_filter()
        self.endResetModel()

    def set_level_filter(self, level: str):
        self._level_filter = level
        self.beginResetModel()
        self._apply_filter()
        self.endResetModel()

    def _apply_filter(self):
        rows = self._all_data
        if self._text_filter:
            rows = [
                r for r in rows
                if self._text_filter in (
                    (r.get("domain") or "") + (r.get("server_name") or "") +
                    (r.get("message") or "")
                ).lower()
            ]
        if self._level_filter != "All":
            rows = [
                r for r in rows
                if (r.get("level") or "INFO").upper() == self._level_filter.upper()
            ]
        self._data = rows

    def get_row(self, row: int) -> dict:
        if 0 <= row < len(self._data):
            return self._data[row]
        return {}


class AlertHistoryTab(QWidget):
    """Alert history viewer — all fired alert events."""

    def __init__(self, main_window=None):
        super().__init__()
        self._main = main_window
        self._server_id = None
        self._setup_ui()
        self.refresh_for_server()

    def _setup_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(28, 24, 28, 16)
        layout.setSpacing(16)

        hdr_row = QHBoxLayout()
        title = QLabel("Alert History")
        title.setStyleSheet(
            f"font-size: 20px; font-weight: 700; color: {TEXT}; background: transparent;"
        )
        hdr_row.addWidget(title)
        hdr_row.addStretch()
        layout.addLayout(hdr_row)

        note = QLabel(
            "All alerts fired by the background monitor. "
            "Alerts are sent through configured channels (Discord, desktop) and logged here."
        )
        note.setStyleSheet(f"color: {SUBTEXT0}; font-size: 11px; background: transparent;")
        layout.addWidget(note)

        # Toolbar
        toolbar = QHBoxLayout()
        toolbar.setSpacing(8)

        self._search = QLineEdit()
        self._search.setPlaceholderText("Search domain, server, or message...")
        self._search.setStyleSheet(f"""
            QLineEdit {{
                background: {SURFACE0}; color: {TEXT}; border: 1px solid {BORDER};
                border-radius: 6px; padding: 7px 12px; font-size: 13px; min-width: 280px;
            }}
            QLineEdit:focus {{ border-color: {BLUE}; background: {SURFACE1}; }}
        """)
        self._search.textChanged.connect(self._on_search)
        toolbar.addWidget(self._search)

        self._level_combo = QComboBox()
        self._level_combo.addItems(["All", "INFO", "WARNING", "ERROR"])
        self._level_combo.setFixedWidth(110)
        self._level_combo.currentTextChanged.connect(self._on_level_filter)
        toolbar.addWidget(self._level_combo)

        self._refresh_btn = QPushButton("Refresh")
        self._refresh_btn.setStyleSheet(f"""
            QPushButton {{
                background: {SURFACE0}; color: {TEXT}; border: 1px solid {BORDER};
                border-radius: 6px; padding: 7px 16px; font-size: 13px; font-weight: 500;
            }}
            QPushButton:hover {{ background: {SURFACE1}; border-color: {BORDER_EM}; }}
        """)
        self._refresh_btn.clicked.connect(lambda: self.refresh_for_server(self._server_id))
        toolbar.addWidget(self._refresh_btn)

        toolbar.addStretch()
        layout.addLayout(toolbar)

        # Table
        self._table = QTableView()
        self._table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self._table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self._table.horizontalHeader().setStretchLastSection(True)

        self._model = AlertTableModel()
        self._table.setModel(self._model)

        h = self._table.horizontalHeader()
        h.resizeSection(0, 140)
        h.resizeSection(1, 110)
        h.resizeSection(2, 170)
        h.resizeSection(3, 72)
        h.resizeSection(4, 72)
        h.resizeSection(5, 260)

        self._table.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self._table.customContextMenuRequested.connect(self._context_menu)

        layout.addWidget(self._table)

        self._count_lbl = QLabel("0 alerts")
        self._count_lbl.setStyleSheet(
            f"color: {SUBTEXT0}; font-size: 11px; background: transparent;"
        )
        layout.addWidget(self._count_lbl)

    def refresh_for_server(self, server_id: int = None):
        self._server_id = server_id
        rows = get_recent_alerts(500)
        if server_id:
            # Filter by matching server_id OR server_name
            from database.db import get_server
            server = get_server(server_id)
            server_name = server["name"] if server else ""
            rows = [
                r for r in rows
                if r.get("server_id") == server_id
                or (server_name and r.get("server_name") == server_name)
            ]
        self._model.set_alerts(rows)
        n = self._model.rowCount()
        self._count_lbl.setText(f"{n} alert{'s' if n != 1 else ''}")

    def _on_search(self, text: str):
        self._model.set_text_filter(text)
        n = self._model.rowCount()
        self._count_lbl.setText(f"{n} alert{'s' if n != 1 else ''}")

    def _on_level_filter(self, level: str):
        self._model.set_level_filter(level)
        n = self._model.rowCount()
        self._count_lbl.setText(f"{n} alert{'s' if n != 1 else ''}")

    def _get_selected(self) -> dict:
        idx = self._table.currentIndex()
        return self._model.get_row(idx.row()) if idx.isValid() else {}

    def _context_menu(self, pos):
        row = self._get_selected()
        if not row:
            return
        menu = QMenu(self)
        menu.setStyleSheet(f"""
            QMenu {{ background: {SURFACE1}; color: {TEXT}; border: 1px solid {BORDER};
                     border-radius: 8px; padding: 4px; }}
            QMenu::item {{ padding: 7px 24px; border-radius: 4px; }}
            QMenu::item:selected {{ background: {SURFACE2}; }}
        """)
        menu.addAction("Copy Message",
                       lambda: QApplication.clipboard().setText(row.get("message", "")))
        menu.addAction("Copy Domain",
                       lambda: QApplication.clipboard().setText(row.get("domain", "") or ""))
        menu.exec(self._table.viewport().mapToGlobal(pos))
