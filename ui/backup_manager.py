"""
SSL Control Center - Backup Manager Tab
View and restore certificate backups across all servers.
"""

from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QTableView, QHeaderView,
    QLineEdit, QPushButton, QLabel, QAbstractItemView,
    QMenu, QMessageBox, QDialog, QTextEdit,
)
from PySide6.QtCore import Qt, QAbstractTableModel, QModelIndex, Signal, QThread
from PySide6.QtGui import QColor

from services.backup_service import BackupService
from ui.themes import (
    TEXT, SUBTEXT0, BLUE, GREEN, RED, PEACH,
    SURFACE0, SURFACE1, SURFACE2, BASE, BORDER, BORDER_EM,
)


class BackupTableModel(QAbstractTableModel):
    COLUMNS = ["Date", "Server", "Domain", "Backup Path", "Type", "Status"]

    def __init__(self, parent=None):
        super().__init__(parent)
        self._data = []
        self._all_data = []
        self._filter_text = ""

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
                return row.get("domain", "")
            elif col == 3:
                path = row.get("backup_path", "")
                # Show just the filename, not full path
                return path.split("/")[-1] if "/" in path else path
            elif col == 4:
                return (row.get("backup_type") or "manual").capitalize()
            elif col == 5:
                return (row.get("status") or "completed").upper()

        if role == Qt.ItemDataRole.ForegroundRole:
            status = (row.get("status") or "").lower()
            if col == 5:
                if status == "completed":
                    return QColor(GREEN)
                return QColor(RED)
            return QColor(TEXT)

        if role == Qt.ItemDataRole.ToolTipRole:
            if col == 3:
                return row.get("backup_path", "")

        if role == Qt.ItemDataRole.UserRole:
            return row

        return None

    def set_backups(self, rows: list):
        self.beginResetModel()
        self._all_data = rows
        self._apply_filter()
        self.endResetModel()

    def set_filter(self, text: str):
        self._filter_text = text.lower()
        self.beginResetModel()
        self._apply_filter()
        self.endResetModel()

    def _apply_filter(self):
        if not self._filter_text:
            self._data = self._all_data
        else:
            self._data = [
                r for r in self._all_data
                if self._filter_text in (
                    (r.get("domain") or "") + (r.get("server_name") or "")
                ).lower()
            ]

    def get_row(self, row: int) -> dict:
        if 0 <= row < len(self._data):
            return self._data[row]
        return {}


class BackupManagerTab(QWidget):
    """Backup manager tab — view and restore remote cert backups."""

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
        title = QLabel("Backup Manager")
        title.setStyleSheet(
            f"font-size: 20px; font-weight: 700; color: {TEXT}; background: transparent;"
        )
        hdr_row.addWidget(title)
        hdr_row.addStretch()
        layout.addLayout(hdr_row)

        # Info note
        note = QLabel(
            "Backups are stored as .tar.gz archives on the remote server at /tmp/. "
            "Right-click a backup to restore it."
        )
        note.setStyleSheet(f"color: {SUBTEXT0}; font-size: 11px; background: transparent;")
        note.setWordWrap(True)
        layout.addWidget(note)

        # Toolbar
        toolbar = QHBoxLayout()
        toolbar.setSpacing(8)

        self._search = QLineEdit()
        self._search.setPlaceholderText("Filter by domain or server...")
        self._search.setStyleSheet(f"""
            QLineEdit {{
                background: {SURFACE0}; color: {TEXT};
                border: 1px solid {BORDER}; border-radius: 6px;
                padding: 7px 12px; font-size: 13px; min-width: 260px;
            }}
            QLineEdit:focus {{ border-color: {BLUE}; background: {SURFACE1}; }}
        """)
        self._search.textChanged.connect(lambda t: self._model.set_filter(t))
        toolbar.addWidget(self._search)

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
        self._table.horizontalHeader().setStretchLastSection(False)

        self._model = BackupTableModel()
        self._table.setModel(self._model)

        h = self._table.horizontalHeader()
        h.resizeSection(0, 140)
        h.resizeSection(1, 110)
        h.resizeSection(2, 190)
        h.resizeSection(3, 260)
        h.resizeSection(4, 80)
        h.setStretchLastSection(True)

        self._table.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self._table.customContextMenuRequested.connect(self._context_menu)

        layout.addWidget(self._table)

        self._count_lbl = QLabel("0 backups")
        self._count_lbl.setStyleSheet(
            f"color: {SUBTEXT0}; font-size: 11px; background: transparent;"
        )
        layout.addWidget(self._count_lbl)

    def refresh_for_server(self, server_id: int = None):
        self._server_id = server_id
        all_backups = BackupService.list_backups()
        if server_id:
            all_backups = [b for b in all_backups if b.get("server_id") == server_id]
        self._model.set_backups(all_backups)
        n = self._model.rowCount()
        self._count_lbl.setText(f"{n} backup{'s' if n != 1 else ''}")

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
            QMenu::separator {{ height: 1px; background: {BORDER}; margin: 4px 8px; }}
        """)
        menu.addAction("Restore This Backup", lambda: self._restore(row))
        menu.addSeparator()
        from PySide6.QtWidgets import QApplication
        menu.addAction("Copy Backup Path", lambda: QApplication.clipboard().setText(
            row.get("backup_path", "")
        ))
        menu.addAction("Copy Domain", lambda: QApplication.clipboard().setText(
            row.get("domain", "")
        ))
        menu.exec(self._table.viewport().mapToGlobal(pos))

    def _restore(self, row: dict):
        server_id = row.get("server_id")
        server_name = row.get("server_name", "Unknown Server")
        domain = row.get("domain", "")
        backup_path = row.get("backup_path", "")

        if not server_id:
            QMessageBox.warning(
                self, "Restore Failed",
                "The server for this backup no longer exists in the database.\n"
                "Cannot restore without a valid server connection."
            )
            return

        if not backup_path:
            QMessageBox.warning(self, "Restore Failed", "No backup path recorded for this entry.")
            return

        reply = QMessageBox.question(
            self, "Restore Backup",
            f"Restore certificate for:\n\n"
            f"  Domain:  {domain}\n"
            f"  Server:  {server_name}\n"
            f"  Backup:  {backup_path}\n\n"
            f"This will OVERWRITE the current certificate directory.\n"
            f"A Caddy restart will be performed after restore.\n\n"
            f"Continue?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if reply != QMessageBox.StandardButton.Yes:
            return

        self._run_restore(server_id, server_name, domain, backup_path)

    def _run_restore(self, server_id: int, server_name: str, domain: str, backup_path: str):
        from PySide6.QtWidgets import QProgressDialog
        from PySide6.QtCore import QCoreApplication

        progress = QProgressDialog(self._main or self)
        progress.setWindowTitle("Restore Backup")
        progress.setWindowModality(Qt.WindowModality.WindowModal)
        progress.setLabelText(f"Restoring {domain}...")
        progress.setCancelButton(None)
        progress.setMinimumDuration(0)
        progress.setRange(0, 0)
        progress.setValue(0)
        progress.setStyleSheet(f"""
            QProgressDialog {{ background: {BASE}; color: {TEXT}; font-size: 13px; }}
            QProgressDialog QLabel {{ color: {TEXT}; background: transparent; }}
            QProgressBar {{ background: {SURFACE0}; border: 1px solid {BORDER};
                border-radius: 4px; height: 4px; }}
            QProgressBar::chunk {{ background: {BLUE}; border-radius: 4px; }}
        """)
        progress.show()
        QCoreApplication.processEvents()

        class _RestoreThread(QThread):
            done = Signal(bool, str)

            def __init__(self, sid, sname, dom, path):
                super().__init__()
                self._sid = sid
                self._sname = sname
                self._dom = dom
                self._path = path

            def run(self):
                ok, msg = BackupService.restore_backup(
                    self._sid, self._sname, self._path, self._dom
                )
                self.done.emit(ok, msg)

        self._restore_thread = _RestoreThread(server_id, server_name, domain, backup_path)

        def _on_done(ok: bool, msg: str):
            progress.accept()
            if ok:
                reply = QMessageBox.question(
                    self, "Restore Complete",
                    f"{msg}\n\nRestart Caddy on {server_name} to activate the restored certificate?",
                    QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                    QMessageBox.StandardButton.Yes,
                )
                if reply == QMessageBox.StandardButton.Yes:
                    self._restart_caddy(server_id)
            else:
                QMessageBox.critical(self, "Restore Failed", msg)

        self._restore_thread.done.connect(_on_done)
        self._restore_thread.finished.connect(self._restore_thread.deleteLater)
        self._restore_thread.start()

    def _restart_caddy(self, server_id: int):
        from PySide6.QtWidgets import QProgressDialog
        from PySide6.QtCore import QCoreApplication
        from services.caddy_service import CaddyService

        progress = QProgressDialog(self._main or self)
        progress.setWindowTitle("Restarting Caddy")
        progress.setWindowModality(Qt.WindowModality.WindowModal)
        progress.setLabelText("Restarting Caddy...")
        progress.setCancelButton(None)
        progress.setRange(0, 0)
        progress.setMinimumDuration(0)
        progress.show()
        QCoreApplication.processEvents()

        class _CaddyThread(QThread):
            done = Signal(bool, str)
            def run(self):
                ok, msg = CaddyService.restart(server_id)
                self.done.emit(ok, msg)

        self._caddy_thread = _CaddyThread()

        def _on_done(ok, msg):
            progress.accept()
            if ok:
                from ui.widgets.toast import ToastNotification
                ToastNotification.show_toast(self, f"Caddy restarted — {msg}", "success")
            else:
                QMessageBox.warning(self, "Caddy Restart", f"Restart may have failed:\n{msg}")

        self._caddy_thread.done.connect(_on_done)
        self._caddy_thread.finished.connect(self._caddy_thread.deleteLater)
        self._caddy_thread.start()
