"""
SSL Control Center - Theme
Professional dark theme.
"""

# ── Color Palette ─────────────────────────────────────────────
BASE     = "#0D1117"    # App canvas
SURFACE0 = "#161B22"    # Panel / card surface
SURFACE1 = "#21262D"    # Elevated within panels
SURFACE2 = "#2D333B"    # Hover / active state
OVERLAY0 = "#6E7681"    # Muted text
OVERLAY1 = "#7D8590"    # Slightly less muted
TEXT     = "#E6EDF3"    # Primary text
SUBTEXT0 = "#8B949E"    # Secondary text
SUBTEXT1 = "#6E7681"    # Tertiary / muted text
BORDER   = "#30363D"    # Default border
BORDER_EM= "#6E7681"    # Emphasized / hover border

BLUE     = "#388BFD"    # Primary accent
GREEN    = "#3FB950"    # Success / healthy
YELLOW   = "#D29922"    # Warning
PEACH    = "#DB6D28"    # Caution / orange
RED      = "#F85149"    # Error / danger
MAUVE    = "#BC8CFF"    # Purple / info alt
PINK     = "#F778BA"
TEAL     = "#39C5CF"
LAVENDER = "#79C0FF"

# Semantic aliases
HEALTHY  = GREEN
WARNING  = YELLOW
CRITICAL = RED
EXPIRED  = RED
NEUTRAL  = OVERLAY0
INFO     = BLUE


def status_color(days_remaining, threshold=30):
    if days_remaining is None:
        return NEUTRAL
    if days_remaining <= 0:
        return CRITICAL
    if days_remaining <= 7:
        return CRITICAL
    if days_remaining <= threshold:
        return WARNING
    return HEALTHY


# ── Global Application Stylesheet ─────────────────────────────
GLOBAL_STYLESHEET = f"""
/* ── Base ───────────────────────────────────────────────── */
QWidget {{
    background-color: {BASE};
    color: {TEXT};
    font-family: 'Inter', 'Segoe UI', 'SF Pro Text', system-ui, sans-serif;
    font-size: 13px;
    outline: none;
}}
QMainWindow {{
    background-color: {BASE};
}}
QFrame {{
    border: none;
    background: transparent;
}}

/* ── Scrollbar ──────────────────────────────────────────── */
QScrollBar:vertical {{
    background: transparent;
    width: 6px;
    margin: 0;
}}
QScrollBar::handle:vertical {{
    background: {SURFACE2};
    border-radius: 3px;
    min-height: 24px;
}}
QScrollBar::handle:vertical:hover {{
    background: {BORDER_EM};
}}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{
    height: 0;
}}
QScrollBar:horizontal {{
    background: transparent;
    height: 6px;
}}
QScrollBar::handle:horizontal {{
    background: {SURFACE2};
    border-radius: 3px;
    min-width: 24px;
}}
QScrollBar::handle:horizontal:hover {{
    background: {BORDER_EM};
}}
QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal {{
    width: 0;
}}

/* ── Tab Widget ─────────────────────────────────────────── */
QTabWidget::pane {{
    border: none;
    background: {BASE};
    top: -1px;
}}
QTabBar {{
    background: transparent;
    border-bottom: 1px solid {BORDER};
}}
QTabBar::tab {{
    background: transparent;
    color: {SUBTEXT0};
    padding: 10px 22px;
    border: none;
    border-bottom: 2px solid transparent;
    margin-right: 2px;
    font-weight: 500;
    font-size: 13px;
}}
QTabBar::tab:selected {{
    background: transparent;
    color: {TEXT};
    border-bottom: 2px solid {BLUE};
}}
QTabBar::tab:hover:!selected {{
    color: {TEXT};
    background: transparent;
}}

/* ── Table ──────────────────────────────────────────────── */
QTableView, QTableWidget {{
    background: {SURFACE0};
    border: 1px solid {BORDER};
    border-radius: 8px;
    gridline-color: transparent;
    selection-background-color: {SURFACE2};
    selection-color: {TEXT};
    alternate-background-color: transparent;
}}
QHeaderView {{
    background: {SURFACE0};
    border-radius: 8px 8px 0 0;
}}
QHeaderView::section {{
    background: {SURFACE0};
    color: {SUBTEXT0};
    padding: 0 12px;
    height: 36px;
    border: none;
    border-bottom: 1px solid {BORDER};
    font-weight: 600;
    font-size: 11px;
    letter-spacing: 0.5px;
    text-transform: uppercase;
}}
QHeaderView::section:first {{
    border-top-left-radius: 8px;
}}
QHeaderView::section:last {{
    border-top-right-radius: 8px;
}}
QTableView::item, QTableWidget::item {{
    padding: 0 12px;
    height: 40px;
    border-bottom: 1px solid {BORDER};
}}
QTableView::item:selected, QTableWidget::item:selected {{
    background: {SURFACE2};
    color: {TEXT};
}}

/* ── Input Fields ────────────────────────────────────────── */
QLineEdit, QTextEdit, QPlainTextEdit {{
    background: {SURFACE0};
    color: {TEXT};
    border: 1px solid {BORDER};
    border-radius: 6px;
    padding: 8px 12px;
    selection-background-color: {BLUE};
    selection-color: {BASE};
}}
QLineEdit:focus, QTextEdit:focus, QPlainTextEdit:focus {{
    border-color: {BLUE};
    background: {SURFACE1};
}}

/* ── ComboBox ────────────────────────────────────────────── */
QComboBox {{
    background: {SURFACE0};
    color: {TEXT};
    border: 1px solid {BORDER};
    border-radius: 6px;
    padding: 6px 12px;
    min-height: 20px;
}}
QComboBox:hover {{ border-color: {BORDER_EM}; }}
QComboBox:focus {{ border-color: {BLUE}; }}
QComboBox::drop-down {{
    border: none;
    padding-right: 8px;
    width: 20px;
}}
QComboBox QAbstractItemView {{
    background: {SURFACE1};
    color: {TEXT};
    selection-background-color: {SURFACE2};
    border: 1px solid {BORDER};
    border-radius: 6px;
    padding: 4px;
}}

/* ── SpinBox ─────────────────────────────────────────────── */
QSpinBox {{
    background: {SURFACE0};
    color: {TEXT};
    border: 1px solid {BORDER};
    border-radius: 6px;
    padding: 6px 12px;
}}
QSpinBox:focus {{ border-color: {BLUE}; }}

/* ── Checkbox ────────────────────────────────────────────── */
QCheckBox {{
    color: {TEXT};
    spacing: 8px;
}}
QCheckBox::indicator {{
    width: 15px;
    height: 15px;
    border: 1px solid {BORDER_EM};
    border-radius: 3px;
    background: {SURFACE0};
}}
QCheckBox::indicator:checked {{
    background: {BLUE};
    border-color: {BLUE};
}}
QCheckBox::indicator:hover {{
    border-color: {BLUE};
}}

/* ── Group Box ───────────────────────────────────────────── */
QGroupBox {{
    border: 1px solid {BORDER};
    border-radius: 8px;
    margin-top: 14px;
    padding-top: 18px;
    font-weight: 600;
    color: {SUBTEXT0};
    font-size: 11px;
    letter-spacing: 0.5px;
}}
QGroupBox::title {{
    subcontrol-origin: margin;
    left: 12px;
    padding: 0 6px;
    color: {SUBTEXT0};
}}

/* ── Progress Bar ────────────────────────────────────────── */
QProgressBar {{
    background: {SURFACE1};
    border: none;
    border-radius: 3px;
    height: 4px;
    text-align: center;
    color: transparent;
}}
QProgressBar::chunk {{
    background: {BLUE};
    border-radius: 3px;
}}

/* ── Tooltip ─────────────────────────────────────────────── */
QToolTip {{
    background: {SURFACE1};
    color: {TEXT};
    border: 1px solid {BORDER};
    border-radius: 6px;
    padding: 6px 10px;
    font-size: 12px;
}}

/* ── Menu ────────────────────────────────────────────────── */
QMenu {{
    background: {SURFACE1};
    color: {TEXT};
    border: 1px solid {BORDER};
    border-radius: 8px;
    padding: 4px;
}}
QMenu::item {{
    padding: 7px 24px;
    border-radius: 4px;
    font-size: 13px;
}}
QMenu::item:selected {{
    background: {SURFACE2};
    color: {TEXT};
}}
QMenu::separator {{
    height: 1px;
    background: {BORDER};
    margin: 4px 8px;
}}

/* ── MenuBar ─────────────────────────────────────────────── */
QMenuBar {{
    background: {SURFACE0};
    color: {TEXT};
    border-bottom: 1px solid {BORDER};
    padding: 2px;
    font-size: 13px;
}}
QMenuBar::item {{
    background: transparent;
    padding: 5px 12px;
    border-radius: 4px;
}}
QMenuBar::item:selected {{
    background: {SURFACE1};
}}
QMenuBar::item:pressed {{
    background: {SURFACE2};
}}

/* ── Status Bar ──────────────────────────────────────────── */
QStatusBar {{
    background: {SURFACE0};
    color: {SUBTEXT0};
    border-top: 1px solid {BORDER};
    font-size: 12px;
    padding: 0 8px;
}}

/* ── Splitter ────────────────────────────────────────────── */
QSplitter::handle {{
    background: {BORDER};
    width: 1px;
}}

/* ── Label ───────────────────────────────────────────────── */
QLabel {{
    color: {TEXT};
    background: transparent;
}}

/* ── Dialog ──────────────────────────────────────────────── */
QDialog {{
    background: {BASE};
}}
QDialogButtonBox QPushButton {{
    min-width: 80px;
    padding: 6px 16px;
    background: {SURFACE0};
    color: {TEXT};
    border: 1px solid {BORDER};
    border-radius: 6px;
    font-size: 13px;
}}
QDialogButtonBox QPushButton:hover {{
    background: {SURFACE1};
    border-color: {BORDER_EM};
}}
QDialogButtonBox QPushButton:default {{
    background: {BLUE};
    color: {BASE};
    border-color: {BLUE};
    font-weight: 600;
}}
QDialogButtonBox QPushButton:default:hover {{
    background: #5A9CF8;
}}

/* ── Scroll Area ─────────────────────────────────────────── */
QScrollArea {{
    border: none;
    background: transparent;
}}

/* ── List Widget ─────────────────────────────────────────── */
QListWidget {{
    background: {SURFACE0};
    border: none;
    outline: none;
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

/* ── Tree Widget ─────────────────────────────────────────── */
QTreeWidget {{
    background: {SURFACE0};
    border: none;
    color: {TEXT};
    outline: none;
}}
QTreeWidget::item {{
    padding: 6px 8px;
    border-radius: 4px;
    margin: 1px 4px;
}}
QTreeWidget::item:hover {{
    background: {SURFACE1};
}}
QTreeWidget::item:selected {{
    background: {SURFACE2};
    color: {TEXT};
}}
"""
