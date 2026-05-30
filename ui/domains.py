"""
SSL Control Center - Domains Tab
Full domain table with search, sort, filter, and bulk actions.
"""

from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QTableView, QHeaderView,
    QLineEdit, QPushButton, QLabel, QAbstractItemView, QMenu,
    QMessageBox, QApplication,
)
from PySide6.QtCore import (
    Qt, QAbstractTableModel, QModelIndex, Signal, QThread,
    QSortFilterProxyModel,
)
from PySide6.QtGui import QColor, QKeySequence, QShortcut

from database.db import (
    get_all_domains, get_server, get_setting,
    set_domain_auto_renew, set_domain_rate_limit, clear_domain_rate_limit,
)
from services.ssl_service import SSLService
from services.renewal_service import RenewalService
from services.caddy_service import CaddyService
from services.cloudflare_service import CloudflareService
from services.diagnostics_service import DiagnosticsService
from ui.themes import (
    TEXT, SUBTEXT0, BLUE, GREEN, PEACH, RED, SURFACE0, SURFACE1, SURFACE2,
    BASE, BORDER, BORDER_EM, status_color,
)
from ui.widgets.status_badge import StatusBadge
from ui.cert_viewer import CertViewerDialog


class _NumericSortProxy(QSortFilterProxyModel):
    """Proxy that sorts the Days Left column numerically instead of lexicographically."""
    NUMERIC_COLS = {4}  # Days Left

    def lessThan(self, left, right):
        if left.column() in self.NUMERIC_COLS:
            try:
                lv = int(self.sourceModel().data(left, Qt.ItemDataRole.DisplayRole) or 9999)
                rv = int(self.sourceModel().data(right, Qt.ItemDataRole.DisplayRole) or 9999)
                return lv < rv
            except (ValueError, TypeError):
                pass
        return super().lessThan(left, right)


class DomainsTableModel(QAbstractTableModel):
    """Table model for domain certificate data."""

    COLUMNS = [
        "Server", "Domain", "Issuer", "Expiry", "Days Left",
        "Public Status", "Local Status", "Renewal Status", "CF Proxy"
    ]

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

        if role == Qt.ItemDataRole.DisplayRole:
            col = index.column()
            if col == 0:
                return row.get("server_name", "")
            elif col == 1:
                return row.get("domain", "")
            elif col == 2:
                return row.get("issuer", "Unknown")
            elif col == 3:
                return row.get("expiry_date", "N/A")
            elif col == 4:
                dr = row.get("days_remaining")
                return str(dr) if dr is not None else "?"
            elif col == 5:
                ps = row.get("public_status", "unknown").upper()
                pd = row.get("pub_days_remaining")
                if pd is not None:
                    return f"{ps} · {pd}d"
                return ps
            elif col == 6:
                return row.get("local_status", "unknown").upper()
            elif col == 7:
                from datetime import datetime, timezone
                rl = row.get("rate_limit_until")
                if rl:
                    try:
                        until = datetime.fromisoformat(rl.replace(" UTC", "+00:00"))
                        if until > datetime.now(timezone.utc):
                            return f"RATE LIMITED until {until.strftime('%b %d %H:%M UTC')}"
                    except Exception:
                        pass
                ar = row.get("auto_renew", 0)
                needs = (row.get("days_remaining") or 999) <= 30
                if needs and ar:
                    return "AUTO-RENEW"
                if needs:
                    return "Needs Renewal"
                return "AUTO" if ar else "OK"
            elif col == 8:
                ps = row.get("public_status", "")
                if ps == "cloudflare":
                    return "PROXIED"
                cf_off = row.get("cf_proxy_off", False)
                if cf_off:
                    return "DIRECT"
                return "—"

        if role == Qt.ItemDataRole.ForegroundRole:
            col = index.column()
            if col == 4:
                dr = row.get("days_remaining")
                return QColor(status_color(dr))
            if col == 5:
                ps = row.get("public_status", "")
                if ps == "error":
                    return QColor(RED)
                if ps == "cloudflare":
                    return QColor(PEACH)
                return QColor(GREEN)
            if col == 6:
                ls = row.get("local_status", "")
                if ls == "error":
                    return QColor(RED)
                return QColor(GREEN)
            if col == 7:
                from datetime import datetime, timezone
                rl = row.get("rate_limit_until")
                if rl:
                    try:
                        until = datetime.fromisoformat(rl.replace(" UTC", "+00:00"))
                        if until > datetime.now(timezone.utc):
                            return QColor(RED)
                    except Exception:
                        pass
                ar = row.get("auto_renew", 0)
                if ar:
                    return QColor(BLUE)
                if (row.get("days_remaining") or 999) <= 30:
                    return QColor(PEACH)
            if col == 8:
                ps = row.get("public_status", "")
                if ps == "cloudflare":
                    return QColor(PEACH)
                if row.get("cf_proxy_off"):
                    return QColor(SUBTEXT0)
                return QColor(SUBTEXT0)

        if role == Qt.ItemDataRole.UserRole:
            return row

        return None

    def set_domains(self, domains: list):
        self.beginResetModel()
        self._all_data = domains
        self._preset = "all"
        self._apply_filter()
        self.endResetModel()

    def set_filter(self, text: str):
        self._filter_text = text.lower()
        self.beginResetModel()
        self._apply_filter()
        self.endResetModel()

    def set_preset(self, preset: str):
        self._preset = preset
        self.beginResetModel()
        self._apply_filter()
        self.endResetModel()

    def _apply_filter(self):
        from datetime import datetime, timezone

        threshold = int(get_setting("alert_threshold_days", "30"))
        rows = self._all_data

        if self._filter_text:
            rows = [
                d for d in rows
                if self._filter_text in (
                    d.get("domain", "") + d.get("server_name", "") + d.get("issuer", "")
                ).lower()
            ]

        preset = getattr(self, "_preset", "all")
        if preset == "expiring":
            rows = [
                d for d in rows
                if (d.get("days_remaining") or 999) <= threshold
                and (d.get("days_remaining") or -1) >= 0
            ]
        elif preset == "rate_limited":
            now = datetime.now(timezone.utc)
            def _is_rate_limited(d):
                rl = d.get("rate_limit_until")
                if not rl:
                    return False
                try:
                    until = datetime.fromisoformat(rl.replace(" UTC", "+00:00"))
                    return until > now
                except Exception:
                    return False
            rows = [d for d in rows if _is_rate_limited(d)]
        elif preset == "cf_proxied":
            rows = [d for d in rows if d.get("public_status") == "cloudflare"]
        elif preset == "auto_renew":
            rows = [d for d in rows if d.get("auto_renew")]

        self._data = rows

    def get_row(self, row: int) -> dict:
        if 0 <= row < len(self._data):
            return self._data[row]
        return {}


class DomainsTab(QWidget):
    """Domains table tab with search, filter, and bulk actions."""

    def __init__(self, main_window=None):
        super().__init__()
        self._main = main_window
        self._server_id = None
        self._setup_ui()

    def _setup_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 12, 16, 12)
        layout.setSpacing(10)

        # Header
        header = QLabel("SSL Certificates")
        header.setStyleSheet("font-size: 18px; font-weight: 700; color: #CDD6F4; background: transparent;")
        layout.addWidget(header)

        # Toolbar
        toolbar = QHBoxLayout()

        self._search = QLineEdit()
        self._search.setPlaceholderText("Search domains, servers, issuers...")
        self._search.setStyleSheet(f"""
            QLineEdit {{
                background: {SURFACE0}; color: {TEXT}; border: 1px solid {BORDER};
                border-radius: 6px; padding: 8px 14px; font-size: 13px; min-width: 300px;
            }}
            QLineEdit:focus {{ border-color: {BLUE}; background: {SURFACE1}; }}
        """)
        self._search.textChanged.connect(self._on_search)
        toolbar.addWidget(self._search)

        self._btn_view = self._btn("View Certificate", BLUE)
        self._btn_view.setToolTip(
            "Open the certificate viewer showing full details for the selected domain.\n"
            "Shows local (server) cert and public-facing cert side by side.\n\n"
            "Shortcut: Enter / Double-click"
        )
        self._btn_view.clicked.connect(self._view_cert)
        toolbar.addWidget(self._btn_view)

        self._btn_compare = self._btn("Compare", PEACH)
        self._btn_compare.setToolTip(
            "Compare the certificate stored on the server against the one\n"
            "currently being served publicly. Detects mismatches and CDN certs."
        )
        self._btn_compare.clicked.connect(self._compare_cert)
        toolbar.addWidget(self._btn_compare)

        self._btn_renew = self._btn("Force Renew", RED)
        self._btn_renew.setToolTip(
            "Force-renew the certificate for the selected domain.\n\n"
            "Workflow: backup → delete cert → restart Caddy → wait for ACME → verify.\n"
            "Checks port 80 reachability and Cloudflare proxy status before starting.\n\n"
            "Warning: Let's Encrypt allows only 5 duplicate certs per week."
        )
        self._btn_renew.clicked.connect(self._force_renew)
        toolbar.addWidget(self._btn_renew)

        self._btn_cf_proxy = self._btn("CF Proxy", PEACH)
        self._btn_cf_proxy.setToolTip(
            "Toggle the Cloudflare proxy (orange/gray cloud) for the selected domain.\n"
            "Requires a Cloudflare API token configured in Settings."
        )
        self._btn_cf_proxy.clicked.connect(self._cf_proxy_action)
        toolbar.addWidget(self._btn_cf_proxy)

        toolbar.addStretch()
        layout.addLayout(toolbar)

        # ── Quick filter presets ─────────────────────────────
        presets_row = QHBoxLayout()
        presets_row.setSpacing(6)

        preset_lbl = QLabel("Filter:")
        preset_lbl.setStyleSheet(f"color: {SUBTEXT0}; font-size: 11px; background: transparent;")
        presets_row.addWidget(preset_lbl)

        self._preset_btns: dict = {}
        _presets = [
            ("all",          "All"),
            ("expiring",     "Expiring"),
            ("rate_limited", "Rate Limited"),
            ("cf_proxied",   "CF Proxied"),
            ("auto_renew",   "Auto-Renew"),
        ]
        for key, label in _presets:
            btn = QPushButton(label)
            btn.setCheckable(True)
            btn.setChecked(key == "all")
            btn.setStyleSheet(self._preset_btn_style(key == "all"))
            btn.clicked.connect(lambda _, k=key: self._set_preset(k))
            self._preset_btns[key] = btn
            presets_row.addWidget(btn)

        presets_row.addStretch()
        layout.addLayout(presets_row)

        # Table
        self._table = QTableView()
        self._table.setAlternatingRowColors(False)
        self._table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self._table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self._table.horizontalHeader().setStretchLastSection(True)
        self._table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
        self._table.setStyleSheet(f"""
            QTableView {{
                background: {SURFACE0}; border: 1px solid {BORDER}; border-radius: 8px;
                gridline-color: transparent; alternate-background-color: transparent;
            }}
            QTableView::item:selected {{
                background: {SURFACE2}; color: {TEXT};
            }}
            QTableView::item {{
                padding: 0 12px; height: 40px; border-bottom: 1px solid {BORDER};
            }}
        """)

        self._model = DomainsTableModel()
        self._proxy = _NumericSortProxy()
        self._proxy.setSourceModel(self._model)
        self._table.setModel(self._proxy)
        self._table.setSortingEnabled(True)
        self._table.sortByColumn(4, Qt.SortOrder.AscendingOrder)  # Default: Days Left asc
        self._table.doubleClicked.connect(self._view_cert)

        # Column widths
        header_view = self._table.horizontalHeader()
        header_view.resizeSection(0, 120)
        header_view.resizeSection(1, 200)
        header_view.resizeSection(2, 180)
        header_view.resizeSection(3, 180)
        header_view.resizeSection(4, 80)
        header_view.resizeSection(8, 90)

        # Column header tooltips
        _col_tips = [
            "The server this domain belongs to",
            "Domain name as discovered from the Caddy cert directory",
            "Certificate issuer (CA) — usually 'R10' for Let's Encrypt",
            "Date the certificate expires",
            "Days until expiry. Red ≤ 7, yellow ≤ threshold, green = healthy",
            "Status of the publicly-served cert (HEALTHY / CLOUDFLARE / MISMATCH / ERROR)\nAppends live days-left when 'Refresh Public Cert' has been run",
            "Status of the cert file on the server (HEALTHY / ERROR / EXPIRED)",
            "AUTO-RENEW = will renew automatically when expiring\nRATE LIMITED = LE has blocked this domain, shows retry date\nOK = no action needed",
            "Cloudflare proxy status: PROXIED = orange cloud on, DIRECT = gray cloud",
        ]
        for col, tip in enumerate(_col_tips):
            item = self._table.horizontalHeader()
            item.model().setHeaderData(col, Qt.Orientation.Horizontal, tip, Qt.ItemDataRole.ToolTipRole)

        self._table.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self._table.customContextMenuRequested.connect(self._show_context_menu)

        layout.addWidget(self._table)

        # Count
        self._count_lbl = QLabel("0 domains")
        self._count_lbl.setStyleSheet("color: #6C7086; font-size: 11px; background: transparent;")
        layout.addWidget(self._count_lbl)

        # Keyboard shortcuts
        QShortcut(QKeySequence("F5"), self).activated.connect(
            lambda: self.refresh_for_server(self._server_id)
        )
        QShortcut(QKeySequence("Return"), self._table).activated.connect(self._view_cert)
        QShortcut(QKeySequence("Enter"), self._table).activated.connect(self._view_cert)

    def _btn(self, text: str, color: str) -> QPushButton:
        btn = QPushButton(text)
        btn.setStyleSheet(f"""
            QPushButton {{
                background: {BASE}; color: {color}; border: 1px solid {BORDER};
                border-radius: 6px; padding: 6px 14px; font-size: 12px; font-weight: 500;
            }}
            QPushButton:hover {{ background: {SURFACE1}; border-color: {color}; }}
        """)
        return btn

    def _preset_btn_style(self, active: bool) -> str:
        if active:
            return f"""
                QPushButton {{
                    background: {BLUE}; color: #0D1117; border: none;
                    border-radius: 10px; padding: 3px 10px; font-size: 11px; font-weight: 600;
                }}
            """
        return f"""
            QPushButton {{
                background: {SURFACE1}; color: {SUBTEXT0}; border: 1px solid {BORDER};
                border-radius: 10px; padding: 3px 10px; font-size: 11px; font-weight: 500;
            }}
            QPushButton:hover {{ background: {SURFACE2}; color: {TEXT}; }}
        """

    def _set_preset(self, preset: str):
        for key, btn in self._preset_btns.items():
            is_active = (key == preset)
            btn.setChecked(is_active)
            btn.setStyleSheet(self._preset_btn_style(is_active))
        self._model.set_preset(preset)
        n = len(self._model._data)
        self._count_lbl.setText(f"{n} domain(s)")

    def refresh_for_server(self, server_id: int = None):
        self._server_id = server_id
        domains = get_all_domains(server_id)
        self._model.set_domains(domains)
        self._count_lbl.setText(f"{len(domains)} domain(s)")
        self._refresh_cf_status(domains)

    def _refresh_cf_status(self, domains: list):
        """Populate CF Proxy column using CF API if token available, else SSL check."""
        if not domains:
            return

        token = CloudflareService.get_token()

        class _CfScanThread(QThread):
            done = Signal(dict)  # {domain: public_status_str}

            def __init__(self, tok, rows):
                super().__init__()
                self._tok = tok
                self._rows = rows

            def run(self):
                domain_list = [r.get("domain", "") for r in self._rows if r.get("domain")]
                statuses: dict[str, str] = {}

                if self._tok:
                    # Fast path: single bulk CF API call
                    proxy_map = CloudflareService.get_proxy_status_bulk(self._tok, domain_list)
                    for domain, proxied in proxy_map.items():
                        if proxied is True:
                            statuses[domain] = "cloudflare"
                        elif proxied is False:
                            statuses[domain] = "direct"
                        # None = not a CF domain, leave unset (keep DB value)
                else:
                    # Slow path: SSL connection per domain
                    for row in self._rows:
                        domain = row.get("domain", "")
                        if not domain:
                            continue
                        try:
                            pub = SSLService.get_public_cert_info(domain)
                            issuer = (pub.get("issuer", "") or "").lower() if pub else ""
                            if not pub or pub.get("status") == "error":
                                statuses[domain] = "error"
                            elif "cloudflare" in issuer:
                                statuses[domain] = "cloudflare"
                            elif pub.get("fingerprint") == row.get("fingerprint"):
                                statuses[domain] = "healthy"
                            else:
                                statuses[domain] = "mismatch"
                        except Exception:
                            pass

                self.done.emit(statuses)

        self._cf_scan = _CfScanThread(token, list(domains))

        def _apply(statuses: dict):
            for row in self._model._all_data:
                domain = row.get("domain", "")
                if domain in statuses:
                    row["public_status"] = statuses[domain]
                    row["cf_proxy_off"] = statuses[domain] == "direct"
            self._model._apply_filter()
            self._model.layoutChanged.emit()

        self._cf_scan.done.connect(_apply)
        self._cf_scan.finished.connect(self._cf_scan.deleteLater)
        self._cf_scan.start()

    def _on_search(self, text: str):
        self._model.set_filter(text)

    def _get_selected(self):
        idx = self._table.currentIndex()
        if idx.isValid():
            src = self._proxy.mapToSource(idx)
            return self._model.get_row(src.row())
        return None

    def _view_cert(self):
        row = self._get_selected()
        if not row:
            return
        domain = row["domain"]
        server_id = row.get("server_id")
        server_name = row.get("server_name", "")

        if not server_id:
            QMessageBox.warning(self, "Error", "No server associated with this domain.")
            return

        dialog = CertViewerDialog(server_id, server_name, domain, self._main)
        dialog.exec()

    def _compare_cert(self):
        row = self._get_selected()
        if not row:
            return
        server_id = row.get("server_id")
        domain = row["domain"]
        if not server_id:
            return

        from PySide6.QtWidgets import QDialog, QVBoxLayout, QTextEdit

        class _CmpThread(QThread):
            done = Signal(dict)

            def __init__(self, sid, dom):
                super().__init__()
                self._sid = sid
                self._dom = dom

            def run(self):
                result = SSLService.compare_certificates(self._sid, self._dom)
                self.done.emit(result)

        dlg = QDialog(self._main or self)
        dlg.setWindowTitle(f"Certificate Comparison: {domain}")
        dlg.setMinimumSize(700, 500)
        dlg_layout = QVBoxLayout(dlg)
        text = QTextEdit()
        text.setReadOnly(True)
        text.setStyleSheet(f"background: {SURFACE1}; color: {TEXT}; font-family: 'Consolas', monospace; font-size: 12px; border: 1px solid {BORDER}; border-radius: 6px; padding: 8px;")
        dlg_layout.addWidget(text)

        self._cmp_thread = _CmpThread(server_id, domain)
        self._cmp_thread.done.connect(lambda r: self._on_compare_result(r, text))
        self._cmp_thread.finished.connect(self._cmp_thread.deleteLater)
        self._cmp_thread.start()

        dlg.exec()

    def _on_compare_result(self, result, text_widget):
        if not result:
            text_widget.setText("Failed to compare certificates.")
            return

        lines = []
        lines.append(f"Domain: {result.get('domain')}")
        lines.append(f"Status: {result.get('status', 'unknown')}")
        lines.append(f"Match: {'✅ YES' if result.get('match') else '❌ NO'}")
        lines.append("")

        local = result.get("local", {})
        if local:
            lines.append("── Local Certificate (Server) ──")
            lines.append(f"  Issuer:     {local.get('issuer', 'N/A')}")
            lines.append(f"  Subject:    {local.get('subject', 'N/A')}")
            lines.append(f"  Fingerprint: {local.get('fingerprint_formatted', 'N/A')}")
            lines.append(f"  Expiry:     {local.get('expiry_date', 'N/A')}")
            lines.append(f"  Days Left:  {local.get('days_remaining', 'N/A')}")
            lines.append("")

        public = result.get("public", {})
        if public:
            lines.append("── Public Certificate ──")
            lines.append(f"  Issuer:     {public.get('issuer', 'N/A')}")
            lines.append(f"  Subject:    {public.get('subject', 'N/A')}")
            lines.append(f"  Fingerprint: {public.get('fingerprint_formatted', 'N/A')}")
            lines.append(f"  Expiry:     {public.get('expiry_date', 'N/A')}")
            lines.append(f"  Days Left:  {public.get('days_remaining', 'N/A')}")
            lines.append("")

        diff = result.get("differences", [])
        if diff:
            lines.append("── Differences ──")
            for d in diff:
                lines.append(f"  ⚠ {d}")

        text_widget.setText("\n".join(lines))

    def _show_context_menu(self, pos):
        row = self._get_selected()
        if not row:
            return
        menu = QMenu(self)
        menu.setStyleSheet(f"""
            QMenu {{ background: {SURFACE1}; color: {TEXT}; border: 1px solid {BORDER}; border-radius: 8px; padding: 4px; }}
            QMenu::item {{ padding: 7px 24px; border-radius: 4px; }}
            QMenu::item:selected {{ background: {SURFACE2}; }}
            QMenu::separator {{ height: 1px; background: {BORDER}; margin: 4px 8px; }}
        """)

        menu.addAction("View Certificate", self._view_cert)
        menu.addAction("Compare Certificates", self._compare_cert)
        menu.addAction("Refresh Public Cert", lambda: self._refresh_public_cert_row(row))
        menu.addSeparator()
        menu.addAction("Check DNS", lambda: self._check_dns(row))
        menu.addAction("Check HTTP Redirect", lambda: self._check_http_redirect(row))
        menu.addSeparator()
        menu.addAction("Force Renew", self._force_renew)
        menu.addSeparator()

        ps = row.get("public_status", "")
        if ps == "cloudflare":
            menu.addAction("Disable CF Proxy (gray cloud)", lambda: self._run_cf_proxy(row, False))
        else:
            menu.addAction("Enable CF Proxy (orange cloud)", lambda: self._run_cf_proxy(row, True))

        menu.addSeparator()

        # Auto-renew toggle
        ar = row.get("auto_renew", 0)
        if ar:
            menu.addAction("Disable Auto-Renew", lambda: self._set_auto_renew(row, False))
        else:
            menu.addAction("Enable Auto-Renew", lambda: self._set_auto_renew(row, True))

        menu.addSeparator()

        # Copy items
        clipboard = QApplication.clipboard()
        domain = row.get("domain", "")
        fp = row.get("fingerprint", "")
        expiry = row.get("expiry_date", "")
        menu.addAction("Copy Domain", lambda: clipboard.setText(domain))
        if fp:
            menu.addAction("Copy Fingerprint", lambda: clipboard.setText(fp))
        if expiry:
            menu.addAction("Copy Expiry Date", lambda: clipboard.setText(expiry))

        menu.exec(self._table.viewport().mapToGlobal(pos))

    def _set_auto_renew(self, row: dict, enabled: bool):
        server_id = row.get("server_id")
        domain = row.get("domain", "")
        if not server_id or not domain:
            return
        set_domain_auto_renew(server_id, domain, enabled)
        row["auto_renew"] = 1 if enabled else 0
        self._model.layoutChanged.emit()
        state = "enabled" if enabled else "disabled"
        from ui.widgets.toast import ToastNotification
        ToastNotification.show_toast(self, f"Auto-renew {state} for {domain}", "success" if enabled else "info")

    def _refresh_public_cert_row(self, row: dict):
        """Fetch the live public-facing cert for a domain and update its row."""
        domain = row.get("domain", "")
        if not domain:
            return

        # Mark the cell as loading
        row["pub_days_remaining"] = None
        row["public_status"] = "checking"
        self._model.layoutChanged.emit()

        class _PubCertThread(QThread):
            done = Signal(dict)

            def __init__(self, dom):
                super().__init__()
                self._dom = dom

            def run(self):
                info = SSLService.get_public_cert_info(self._dom)
                self.done.emit(info or {})

        thread = _PubCertThread(domain)
        # Keep reference so it isn't garbage-collected
        if not hasattr(self, "_pub_cert_threads"):
            self._pub_cert_threads = []
        self._pub_cert_threads.append(thread)

        def _apply(info):
            self._pub_cert_threads = [t for t in self._pub_cert_threads if t is not thread]
            if not info or info.get("status") == "error":
                row["public_status"] = "error"
                row["pub_days_remaining"] = None
            else:
                issuer = (info.get("issuer", "") or "").lower()
                if "cloudflare" in issuer:
                    row["public_status"] = "cloudflare"
                else:
                    local_fp = row.get("fingerprint", "")
                    pub_fp = info.get("fingerprint", "")
                    row["public_status"] = "healthy" if local_fp and local_fp == pub_fp else "mismatch"
                row["pub_days_remaining"] = info.get("days_remaining")
                row["pub_expiry_date"] = info.get("expiry_date")
            self._model._apply_filter()
            self._model.layoutChanged.emit()

        thread.done.connect(_apply)
        thread.finished.connect(thread.deleteLater)
        thread.start()

    def _check_dns(self, row: dict):
        domain = row.get("domain", "")
        server_id = row.get("server_id")
        if not domain or not server_id:
            return

        class _DnsThread(QThread):
            done = Signal(bool, str)
            def __init__(self, sid, dom):
                super().__init__()
                self._sid = sid
                self._dom = dom
            def run(self):
                ok, msg, _ = DiagnosticsService.check_dns(self._sid, self._dom)
                self.done.emit(ok, msg)

        self._dns_thread = _DnsThread(server_id, domain)

        def _show(ok, msg):
            dlg = QMessageBox(self._main or self)
            dlg.setWindowTitle(f"DNS Check — {domain}")
            dlg.setText(msg)
            dlg.setIcon(
                QMessageBox.Icon.Information if ok else QMessageBox.Icon.Warning
            )
            dlg.exec()

        self._dns_thread.done.connect(_show)
        self._dns_thread.finished.connect(self._dns_thread.deleteLater)
        self._dns_thread.start()

    def _check_http_redirect(self, row: dict):
        domain = row.get("domain", "")
        server_id = row.get("server_id")
        if not domain or not server_id:
            return

        class _RedirectThread(QThread):
            done = Signal(bool, str)
            def __init__(self, sid, dom):
                super().__init__()
                self._sid = sid
                self._dom = dom
            def run(self):
                ok, msg = DiagnosticsService.check_http_redirect(self._sid, self._dom)
                self.done.emit(ok, msg)

        self._redirect_thread = _RedirectThread(server_id, domain)

        def _show(ok, msg):
            dlg = QMessageBox(self._main or self)
            dlg.setWindowTitle(f"HTTP Redirect Check — {domain}")
            dlg.setText(msg)
            dlg.setIcon(
                QMessageBox.Icon.Information if ok else QMessageBox.Icon.Warning
            )
            dlg.exec()

        self._redirect_thread.done.connect(_show)
        self._redirect_thread.finished.connect(self._redirect_thread.deleteLater)
        self._redirect_thread.start()

    def _cf_proxy_action(self):
        row = self._get_selected()
        if not row:
            QMessageBox.information(self, "CF Proxy", "Select a domain first.")
            return
        ps = row.get("public_status", "")
        currently_proxied = ps == "cloudflare"
        domain = row["domain"]
        action = "Disable" if currently_proxied else "Enable"
        reply = QMessageBox.question(
            self, "CF Proxy",
            f"{action} Cloudflare proxy for {domain}?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if reply == QMessageBox.StandardButton.Yes:
            self._run_cf_proxy(row, not currently_proxied)

    def _run_cf_proxy(self, row: dict, enable: bool):
        token = CloudflareService.get_token()
        if not token:
            QMessageBox.warning(
                self, "CF Proxy",
                "No Cloudflare API token configured.\nGo to Settings → Cloudflare Integration."
            )
            return

        domain = row["domain"]
        server_id = row.get("server_id")
        action = "Enabling" if enable else "Disabling"

        from PySide6.QtWidgets import QProgressDialog
        from PySide6.QtCore import QCoreApplication

        progress = QProgressDialog(self._main or self)
        progress.setWindowTitle("CF Proxy")
        progress.setWindowModality(Qt.WindowModality.WindowModal)
        progress.setLabelText(f"{action} proxy for {domain}...")
        progress.setCancelButton(None)
        progress.setMinimumDuration(0)
        progress.setRange(0, 0)
        progress.setValue(0)
        progress.setStyleSheet(f"""
            QProgressDialog {{ background: {BASE}; color: {TEXT}; font-size: 13px; }}
            QProgressDialog QLabel {{ color: {TEXT}; background: transparent; }}
            QProgressBar {{ background: {SURFACE0}; border: 1px solid {BORDER};
                border-radius: 4px; height: 4px; }}
            QProgressBar::chunk {{ background: {PEACH}; border-radius: 4px; }}
        """)
        progress.show()
        QCoreApplication.processEvents()

        class _CfThread(QThread):
            done = Signal(bool, str)

            def __init__(self, tok, dom, en):
                super().__init__()
                self._tok = tok
                self._dom = dom
                self._enable = en

            def run(self):
                ok, msg = CloudflareService.set_proxy_for_domain(
                    self._tok, self._dom, self._enable
                )
                self.done.emit(ok, msg)

        self._cf_thread = _CfThread(token, domain, enable)

        def _on_done(ok, msg):
            progress.accept()
            if ok:
                # Optimistically update the row so the column reflects the new state
                row["public_status"] = "cloudflare" if enable else "direct"
                row["cf_proxy_off"] = not enable
                self._model.layoutChanged.emit()
            QMessageBox.information(
                self, "CF Proxy",
                f"{'OK' if ok else 'Failed'}: {msg}"
            )
            if ok:
                self.refresh_for_server(server_id)

        self._cf_thread.done.connect(_on_done)
        self._cf_thread.finished.connect(self._cf_thread.deleteLater)
        self._cf_thread.start()

    def _force_renew(self):
        row = self._get_selected()
        if not row:
            return
        domain = row["domain"]
        server_id = row.get("server_id")
        server_name = row.get("server_name", "")

        if not server_id:
            QMessageBox.warning(self, "Error", "No server associated with this domain.")
            return

        # Rate limit warning
        reply = QMessageBox.warning(
            self, "Force Renew",
            RenewalService.get_rate_limit_warning() + f"\n\nRenew {domain} on {server_name}?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if reply != QMessageBox.StandardButton.Yes:
            return

        self._do_renew(server_id, server_name, domain)

    def _do_renew(self, server_id, server_name, domain):
        from PySide6.QtWidgets import QProgressDialog, QProgressBar, QLabel
        from PySide6.QtCore import QCoreApplication

        progress = QProgressDialog(self._main or self)
        progress.setWindowTitle("Force Renew")
        progress.setWindowModality(Qt.WindowModality.WindowModal)
        progress.setLabelText(f"Renewing {domain}...")
        progress.setCancelButtonText("Cancel")
        progress.setMinimumDuration(0)
        progress.setRange(0, 0)  # Indeterminate
        progress.setValue(0)

        # Force dark styling on the progress dialog
        progress.setStyleSheet(f"""
            QProgressDialog {{
                background: {BASE}; color: {TEXT}; font-size: 13px;
            }}
            QProgressDialog QLabel {{
                color: {TEXT}; font-size: 13px; background: transparent;
            }}
            QProgressBar {{
                background: {SURFACE0}; border: 1px solid {BORDER};
                border-radius: 4px; height: 4px;
            }}
            QProgressBar::chunk {{
                background: {BLUE}; border-radius: 4px;
            }}
            QPushButton {{
                background: {SURFACE1}; color: {TEXT}; border: 1px solid {BORDER};
                border-radius: 6px; padding: 6px 18px; font-size: 12px; font-weight: 500;
            }}
            QPushButton:hover {{ background: {SURFACE2}; border-color: {BORDER_EM}; }}
        """)
        progress.show()
        QCoreApplication.processEvents()

        self._renew_cancelled = False

        class _RenewThread(QThread):
            progress_signal = Signal(str)
            done = Signal(dict)

            def __init__(self, sid, dom):
                super().__init__()
                self._sid = sid
                self._dom = dom
                self.cancelled = False

            def run(self):
                def cb(msg):
                    if self.cancelled:
                        return
                    self.progress_signal.emit(msg)
                result = RenewalService.force_renew(self._sid, self._dom, progress_callback=cb)
                self.done.emit(result)

        self._renew_thread = _RenewThread(server_id, domain)

        def _update_label(msg):
            progress.setLabelText(msg)
            QCoreApplication.processEvents()
            if self._renew_cancelled:
                self._renew_thread.cancelled = True

        self._renew_thread.progress_signal.connect(_update_label)
        progress.canceled.connect(lambda: setattr(self, '_renew_cancelled', True))
        progress.canceled.connect(lambda: setattr(self._renew_thread, 'cancelled', True))

        self._renew_thread.done.connect(progress.accept)
        self._renew_thread.done.connect(lambda r: self._on_renew_done(server_id, r))
        self._renew_thread.finished.connect(self._renew_thread.deleteLater)
        self._renew_thread.start()

    def _on_renew_done(self, server_id, result):
        from PySide6.QtWidgets import QDialog, QVBoxLayout, QHBoxLayout, QTextEdit, QPushButton
        from PySide6.QtCore import QCoreApplication

        success = result.get("success", False)
        msg = result.get("message", "")
        if self._renew_cancelled:
            msg = "(Cancelled) " + msg

        dlg = QDialog(self._main or self)
        dlg.setWindowTitle("Renewal Result")
        dlg.setMinimumSize(680, 420)
        dlg.resize(720, 500)
        dlg.setStyleSheet(f"background: {BASE}; color: {TEXT};")

        layout = QVBoxLayout(dlg)
        layout.setContentsMargins(16, 16, 16, 12)
        layout.setSpacing(10)

        status_lbl = QLabel("Success" if success else "Failed")
        status_lbl.setStyleSheet(
            f"font-size: 15px; font-weight: 700; color: {GREEN if success else RED}; background: transparent;"
        )
        layout.addWidget(status_lbl)

        text = QTextEdit()
        text.setReadOnly(True)
        text.setPlainText(msg)
        text.setStyleSheet(f"""
            QTextEdit {{
                background: {SURFACE0}; color: {TEXT};
                border: 1px solid #313244; border-radius: 6px;
                font-family: Consolas, monospace; font-size: 11px;
                padding: 8px;
            }}
        """)
        layout.addWidget(text)

        btn_row = QHBoxLayout()
        btn_row.addStretch()

        copy_btn = QPushButton("Copy")
        copy_btn.setStyleSheet(f"""
            QPushButton {{
                background: {SURFACE1}; color: {BLUE}; border: 1px solid {BORDER};
                border-radius: 6px; padding: 6px 18px; font-size: 12px; font-weight: 600;
            }}
            QPushButton:hover {{ background: {SURFACE2}; border-color: {BLUE}; }}
        """)
        copy_btn.clicked.connect(lambda: (
            QCoreApplication.clipboard().setText(msg),
            copy_btn.setText("Copied!"),
        ))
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
        self.refresh_for_server(server_id)
