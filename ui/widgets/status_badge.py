"""
SSL Control Center - Status Badge Widget
Colored pill status indicator.
"""

from PySide6.QtWidgets import QLabel
from PySide6.QtCore import Qt

from ui.themes import (
    HEALTHY, WARNING, CRITICAL, NEUTRAL, SURFACE0, TEXT, SURFACE1
)


class StatusBadge(QLabel):
    """A rounded pill label showing a status with color."""

    STATUS_COLORS = {
        "healthy":     (HEALTHY, "#1A3A1A"),
        "matched":     (HEALTHY, "#1A3A1A"),
        "running":     (HEALTHY, "#1A3A1A"),
        "up":          (HEALTHY, "#1A3A1A"),
        "expiring soon": (WARNING, "#3A2A1A"),
        "warning":     (WARNING, "#3A2A1A"),
        "critical":    (CRITICAL, "#3A1A1A"),
        "expired":     (CRITICAL, "#3A1A1A"),
        "mismatch":    (CRITICAL, "#3A1A1A"),
        "error":       (CRITICAL, "#3A1A1A"),
        "disconnected":(NEUTRAL, "#2A2A2A"),
        "unknown":     (NEUTRAL, "#2A2A2A"),
    }

    def __init__(self, status: str = "unknown", parent=None):
        super().__init__(parent)
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setFixedHeight(24)
        self.setMinimumWidth(80)
        self.set_status(status)

    def set_status(self, status: str):
        status_lower = status.lower()
        color, bg = self.STATUS_COLORS.get(
            status_lower, (NEUTRAL, "#2A2A2A")
        )
        self.setText(status.upper() if len(status) <= 8 else status.title())
        self.setStyleSheet(f"""
            QLabel {{
                background-color: {bg};
                color: {color};
                border: 1px solid {color};
                border-radius: 12px;
                padding: 2px 10px;
                font-size: 11px;
                font-weight: 700;
                letter-spacing: 0.5px;
            }}
        """)