"""
SSL Control Center - Renewal History Tab
View past force-renewal attempts with status, expiry changes, and full result.
"""

from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QTableView, QHeaderView,
    QLineEdit, QPushButton, QLabel, QComboBox, QAbstractItemView,
    QMenu, QDialog, QTextEdit,
)
from PySide6.QtCore import Qt, QAbstractTableModel, QModelIndex, QSortFilterProxyModel
from PySide6.QtGui import QColor

from database.db import get_recent_renewals
from ui.themes import (
    TEXT, SUBTEXT0, BLUE, GREEN, RED, PEACH, YELLOW,
    SURFACE0, SURFACE1, SURFACE2, BASE, BORDER, BORDER_EM,
)


class RenewalTableModel(QAbstractTableModel):
    COLUMNS = ["Completed", "Server", "Domain", "Status", "Old Expiry", "New Expiry", "Result"]

    def __init__(self, parent=None):
        super().__init__(parent)
        self._data = []
        self._all_data = []
        self._text_filter = ""
        self._status_filter = "All"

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
                ts = row.get("completed_at") or row.get("started_at") or ""
                return ts[:16].replace("T", " ")
            elif col == 1:
                return row.get("server_name", "") or ""
            elif col == 2:
                return row.get("domain", "")
            elif col == 3:
                return (row.get("status") or "").upper()
            elif col == 4:
                dt = row.get("old_expiry") or ""
                return dt[:10] if dt else "—"
            elif col == 5:
                dt = row.get("new_expiry") or ""
                return dt[:10] if dt else "—"
            elif col == 6:
                result = row.get("result") or row.get("error_message") or ""
                return result[:80] + ("…" if len(result) > 80 else "")

        if role == Qt.ItemDataRole.ForegroundRole:
            status = (row.get("status") or "").lower()
            if col == 3:
                if status == "success":
                    return QColor(GREEN)
                if status == "failed":
                    return QColor(RED)
                return QColor(YELLOW)
            if col == 6:
                status = (row.get("status") or "").lower()
                if status == "failed":
                    return QColor(RED)
                return QColor(SUBTEXT0)
            return QColor(TEXT)

        if role == Qt.ItemDataRole.UserRole:
            return row

        return None

    def set_renewals(self, rows: list):
        self.beginResetModel()
        self._all_data = rows
        self._apply_filter()
        self.endResetModel()

    def set_text_filter(self, text: str):
        self._text_filter = text.lower()
        self.beginResetModel()
        self._apply_filter()
        self.endResetModel()

    def set_status_filter(self, status: str):
        self._status_filter = status
        self.beginResetModel()
        self._apply_filter()
        self.endResetModel()

    def _apply_filter(self):
        rows = self._all_data
        if self._text_filter:
            rows = [
                r for r in rows
                if self._text_filter in (
                    (r.get("domain") or "") + (r.get("server_name") or "")
                ).lower()
            ]
        if self._status_filter != "All":
            rows = [
                r for r in rows
                if (r.get("status") or "").lower() == self._status_filter.lower()
            ]
        self._data = rows

    def get_row(self, row: int) -> dict:
        if 0 <= row < len(self._data):
            return self._data[row]
        return {}


class RenewalHistoryTab(QWidget):
    """Renewal history viewer tab."""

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

        # Header
        hdr_row = QHBoxLayout()
        title = QLabel("Renewal History")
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
        self._search.setPlaceholderText("Search domain or server...")
        self._search.setStyleSheet(f"""
            QLineEdit {{
                background: {SURFACE0}; color: {TEXT};
                border: 1px solid {BORDER}; border-radius: 6px;
                padding: 7px 12px; font-size: 13px; min-width: 260px;
            }}
            QLineEdit:focus {{ border-color: {BLUE}; background: {SURFACE1}; }}
        """)
        self._search.textChanged.connect(self._on_search)
        toolbar.addWidget(self._search)

        self._status_combo = QComboBox()
        self._status_combo.addItems(["All", "Success", "Failed"])
        self._status_combo.setFixedWidth(110)
        self._status_combo.currentTextChanged.connect(self._on_status_filter)
        toolbar.addWidget(self._status_combo)

        self._refresh_btn = QPushButton("Refresh")
        self._refresh_btn.setStyleSheet(f"""
            QPushButton {{
                background: {SURFACE0}; color: {TEXT};
                border: 1px solid {BORDER}; border-radius: 6px;
                padding: 7px 16px; font-size: 13px; font-weight: 500;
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

        self._model = RenewalTableModel()
        self._table.setModel(self._model)

        h = self._table.horizontalHeader()
        h.resizeSection(0, 140)
        h.resizeSection(1, 110)
        h.resizeSection(2, 190)
        h.resizeSection(3, 80)
        h.resizeSection(4, 100)
        h.resizeSection(5, 100)

        self._table.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self._table.customContextMenuRequested.connect(self._context_menu)
        self._table.doubleClicked.connect(self._view_details)

        layout.addWidget(self._table)

        self._count_lbl = QLabel("0 entries")
        self._count_lbl.setStyleSheet(
            f"color: {SUBTEXT0}; font-size: 11px; background: transparent;"
        )
        layout.addWidget(self._count_lbl)

    def refresh_for_server(self, server_id: int = None):
        self._server_id = server_id
        rows = get_recent_renewals(300, server_id)
        self._model.set_renewals(rows)
        self._count_lbl.setText(f"{self._model.rowCount()} entr{'y' if self._model.rowCount() == 1 else 'ies'}")

    def _on_search(self, text: str):
        self._model.set_text_filter(text)
        self._count_lbl.setText(f"{self._model.rowCount()} entr{'y' if self._model.rowCount() == 1 else 'ies'}")

    def _on_status_filter(self, status: str):
        self._model.set_status_filter(status)
        self._count_lbl.setText(f"{self._model.rowCount()} entr{'y' if self._model.rowCount() == 1 else 'ies'}")

    def _get_selected(self) -> dict:
        idx = self._table.currentIndex()
        if idx.isValid():
            return self._model.get_row(idx.row())
        return {}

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
        menu.addAction("View Full Details", self._view_details)
        from PySide6.QtWidgets import QApplication
        menu.addAction("Copy Domain", lambda: QApplication.clipboard().setText(row.get("domain", "")))
        menu.addAction("Copy Result", lambda: QApplication.clipboard().setText(row.get("result", "") or ""))
        menu.exec(self._table.viewport().mapToGlobal(pos))

    def _view_details(self):
        row = self._get_selected()
        if not row:
            return

        dlg = QDialog(self._main or self)
        dlg.setWindowTitle(f"Renewal Details — {row.get('domain', '')}")
        dlg.setMinimumSize(660, 460)

        layout = QVBoxLayout(dlg)
        layout.setContentsMargins(20, 20, 20, 16)
        layout.setSpacing(12)

        status = (row.get("status") or "").lower()
        color = GREEN if status == "success" else RED
        status_lbl = QLabel(
            f"{row.get('domain', '')}  —  "
            f"<span style='color:{color}; font-weight:700;'>{status.upper()}</span>"
        )
        status_lbl.setTextFormat(Qt.TextFormat.RichText)
        status_lbl.setStyleSheet(f"font-size: 14px; color: {TEXT}; background: transparent;")
        layout.addWidget(status_lbl)

        lines = [
            f"Server:        {row.get('server_name', 'N/A')}",
            f"Domain:        {row.get('domain', 'N/A')}",
            f"Started:       {(row.get('started_at') or 'N/A')[:19]}",
            f"Completed:     {(row.get('completed_at') or 'N/A')[:19]}",
            f"",
            f"Old Expiry:    {row.get('old_expiry') or 'N/A'}",
            f"New Expiry:    {row.get('new_expiry') or 'N/A'}",
            f"",
            f"Old Fingerprint: {row.get('old_fingerprint') or 'N/A'}",
            f"New Fingerprint: {row.get('new_fingerprint') or 'N/A'}",
            f"",
            f"Backup Path:   {row.get('backup_path') or 'None'}",
            f"",
            f"Result:",
            row.get("result") or "(no result)",
        ]
        if row.get("error_message"):
            lines += ["", "Error:", row["error_message"]]

        text = QTextEdit()
        text.setReadOnly(True)
        text.setPlainText("\n".join(lines))
        text.setStyleSheet(f"""
            QTextEdit {{
                background: {SURFACE1}; color: {TEXT};
                border: 1px solid {BORDER}; border-radius: 6px;
                font-family: 'Consolas', monospace; font-size: 12px; padding: 8px;
            }}
        """)
        layout.addWidget(text)

        btn_row = QHBoxLayout()
        btn_row.addStretch()
        from PySide6.QtWidgets import QApplication
        copy_btn = QPushButton("Copy")
        copy_btn.setStyleSheet(f"""
            QPushButton {{
                background: {SURFACE1}; color: {BLUE}; border: 1px solid {BORDER};
                border-radius: 6px; padding: 6px 18px; font-size: 12px; font-weight: 600;
            }}
            QPushButton:hover {{ background: {SURFACE2}; border-color: {BLUE}; }}
        """)
        copy_btn.clicked.connect(lambda: QApplication.clipboard().setText(text.toPlainText()))
        btn_row.addWidget(copy_btn)

        close_btn = QPushButton("Close")
        close_btn.setStyleSheet(f"""
            QPushButton {{
                background: {SURFACE1}; color: {TEXT}; border: 1px solid {BORDER};
                border-radius: 6px; padding: 6px 18px; font-size: 12px; font-weight: 500;
            }}
            QPushButton:hover {{ background: {SURFACE2}; border-color: {BORDER_EM}; }}
        """)
        close_btn.clicked.connect(dlg.accept)
        btn_row.addWidget(close_btn)
        layout.addLayout(btn_row)

        dlg.exec()
