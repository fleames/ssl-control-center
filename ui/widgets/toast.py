"""
SSL Control Center - Toast Notification
Floating toast message overlay.
"""

from PySide6.QtWidgets import QLabel, QWidget, QVBoxLayout, QGraphicsOpacityEffect
from PySide6.QtCore import Qt, QTimer, QPropertyAnimation, QPoint, QEasingCurve
from PySide6.QtGui import QFont

from ui.themes import SURFACE0, SURFACE1, TEXT, GREEN, RED, PEACH, BLUE


class ToastNotification(QWidget):
    """A floating toast notification that appears briefly then fades."""

    COLORS = {
        "success": GREEN,
        "error": RED,
        "warning": PEACH,
        "info": BLUE,
    }

    _active_toasts = []

    def __init__(self, message: str, level: str = "info", duration: int = 4000, parent=None):
        super().__init__(parent)
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint |
            Qt.WindowType.Tool |
            Qt.WindowType.WindowStaysOnTopHint
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)

        color = self.COLORS.get(level, BLUE)
        bg = f"background-color: {SURFACE0}; border: 1px solid {color}; border-radius: 10px; padding: 14px 20px;"

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)

        self.label = QLabel(message)
        self.label.setStyleSheet(f"{bg} color: {TEXT}; font-size: 13px; font-weight: 500;")
        self.label.setWordWrap(True)
        self.label.setMaximumWidth(400)
        layout.addWidget(self.label)

        self.adjustSize()

        # Opacity effect
        self._opacity = QGraphicsOpacityEffect(self)
        self._opacity.setOpacity(0.0)
        self.setGraphicsEffect(self._opacity)

        # Fade in
        self._fade_in = QPropertyAnimation(self._opacity, b"opacity")
        self._fade_in.setDuration(300)
        self._fade_in.setStartValue(0.0)
        self._fade_in.setEndValue(1.0)
        self._fade_in.start()

        # Auto dismiss
        QTimer.singleShot(duration, self._fade_out)

        # Position at top-right
        self._position()

        self._active_toasts.append(self)
        self.show()

    def _fade_out(self):
        self._fade_anim = QPropertyAnimation(self._opacity, b"opacity")
        self._fade_anim.setDuration(400)
        self._fade_anim.setStartValue(1.0)
        self._fade_anim.setEndValue(0.0)
        self._fade_anim.finished.connect(self._on_fade_done)
        self._fade_anim.start()

    def _on_fade_done(self):
        if self in self._active_toasts:
            self._active_toasts.remove(self)
        self.close()
        self.deleteLater()

    def _position(self):
        if self.parent():
            pw = self.parent()
            parent_rect = pw.geometry()
            x = parent_rect.right() - self.width() - 20
        else:
            from PySide6.QtWidgets import QApplication
            screen = QApplication.primaryScreen()
            if screen:
                rect = screen.availableGeometry()
                x = rect.right() - self.width() - 20
            else:
                x = 1200

        y_offset = 20
        for toast in self._active_toasts:
            y_offset += toast.height() + 8
        self.move(x, y_offset)

    @staticmethod
    def show_toast(parent, message: str, level: str = "info", duration: int = 4000):
        return ToastNotification(message, level, duration, parent)