"""
SSL Control Center - Logs Viewer Tab
Activity log viewer with search and level filtering.
"""

from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QTableView, QHeaderView,
    QLineEdit, QPushButton, QLabel, QComboBox, QAbstractItemView,
)
from PySide6.QtCore import Qt, QAbstractTableModel, QModelIndex
from PySide6.QtGui import QColor

from database.db import get_recent_logs, get_logs_for_server
from ui.themes import (
    TEXT, SUBTEXT0, BLUE, GREEN, RED, PEACH, YELLOW,
    SURFACE0, SURFACE1, BASE, BORDER, BORDER_EM,
)


class LogsTableModel(QAbstractTableModel):
    COLUMNS = ["Timestamp", "Server", "Action", "Domain", "Level", "Result"]

    def __init__(self, parent=None):
        super().__init__(parent)
        self._data = []
        self._filter_text = ""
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

        if role == Qt.ItemDataRole.DisplayRole:
            col = index.column()
            if col == 0:
                return row.get("timestamp", "")
            elif col == 1:
                return row.get("server_name", "") or ""
            elif col == 2:
                return row.get("action", "")
            elif col == 3:
                return row.get("domain", "") or ""
            elif col == 4:
                return row.get("level", "INFO")
            elif col == 5:
                return row.get("result", "") or ""

        if role == Qt.ItemDataRole.ForegroundRole:
            level = row.get("level", "INFO")
            if level == "ERROR":
                return QColor(RED)
            if level == "WARNING":
                return QColor(YELLOW)
            if level == "INFO":
                return QColor(SUBTEXT0)
            return QColor(GREEN)

        return None

    def set_logs(self, logs: list):
        self.beginResetModel()
        filtered = []
        for log in logs:
            parts = [
                log.get("action") or "",
                log.get("domain") or "",
                log.get("result") or "",
                log.get("server_name") or "",
            ]
            text = "".join(parts).lower()
            if self._filter_text and self._filter_text not in text:
                continue
            if self._level_filter != "All" and (log.get("level") or "INFO") != self._level_filter:
                continue
            filtered.append(log)
        self._data = filtered
        self.endResetModel()

    def clear(self):
        self.beginResetModel()
        self._data = []
        self.endResetModel()

    def set_filter(self, text: str):
        self._filter_text = text.lower()

    def set_level(self, level: str):
        self._level_filter = level


class LogsTab(QWidget):
    """Logs viewer tab."""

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

        # Header row
        hdr_row = QHBoxLayout()
        title = QLabel("Activity Logs")
        title.setStyleSheet(
            f"font-size: 20px; font-weight: 700; color: {TEXT}; background: transparent;"
        )
        hdr_row.addWidget(title)
        hdr_row.addStretch()
        layout.addLayout(hdr_row)

        # Toolbar
        toolbar = QHBoxLayout()
        toolbar.setSpacing(8)

        self._search = QLineEdit()
        self._search.setPlaceholderText("Search logs...")
        self._search.setStyleSheet(f"""
            QLineEdit {{
                background: {SURFACE0}; color: {TEXT};
                border: 1px solid {BORDER}; border-radius: 6px;
                padding: 7px 12px; font-size: 13px; min-width: 280px;
            }}
            QLineEdit:focus {{ border-color: {BLUE}; background: {SURFACE1}; }}
        """)
        self._search.textChanged.connect(self._on_search)
        toolbar.addWidget(self._search)

        self._level_combo = QComboBox()
        self._level_combo.addItems(["All", "INFO", "WARNING", "ERROR"])
        self._level_combo.setFixedWidth(110)
        self._level_combo.currentTextChanged.connect(self._on_level_change)
        toolbar.addWidget(self._level_combo)

        self._refresh_btn = QPushButton("Refresh")
        self._refresh_btn.setStyleSheet(f"""
            QPushButton {{
                background: {SURFACE0}; color: {TEXT};
                border: 1px solid {BORDER}; border-radius: 6px;
                padding: 7px 16px; font-size: 13px; font-weight: 500;
            }}
            QPushButton:hover {{ background: {SURFACE1}; border-color: {BORDER_EM}; }}
        """)
        self._refresh_btn.clicked.connect(self._refresh_logs)
        toolbar.addWidget(self._refresh_btn)

        toolbar.addStretch()
        layout.addLayout(toolbar)

        # Table
        self._table = QTableView()
        self._table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self._table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self._table.horizontalHeader().setStretchLastSection(True)

        self._model = LogsTableModel()
        self._table.setModel(self._model)

        header_view = self._table.horizontalHeader()
        header_view.resizeSection(0, 160)
        header_view.resizeSection(1, 110)
        header_view.resizeSection(2, 130)
        header_view.resizeSection(3, 170)
        header_view.resizeSection(4, 72)

        layout.addWidget(self._table)

        self._count_lbl = QLabel("0 entries")
        self._count_lbl.setStyleSheet(
            f"color: {SUBTEXT0}; font-size: 11px; background: transparent;"
        )
        layout.addWidget(self._count_lbl)

    def refresh_for_server(self, server_id: int = None):
        self._server_id = server_id
        self._refresh_logs()

    def _refresh_logs(self):
        if self._server_id:
            from database.db import get_server
            server = get_server(self._server_id)
            server_name = server["name"] if server else ""
            logs = get_logs_for_server(server_name, 200)
        else:
            logs = get_recent_logs(200)
        self._model.set_logs(logs)
        self._count_lbl.setText(f"{self._model.rowCount()} entries")

    def _on_search(self, text: str):
        self._model.set_filter(text)
        self._refresh_logs()

    def _on_level_change(self, level: str):
        self._model.set_level(level)
        self._refresh_logs()
