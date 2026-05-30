"""
SSL Control Center - Main Entry Point
Multi-Server Remote SSL Management Platform

Launch with: python main.py
"""

import sys
import os

# Ensure the project root is on sys.path
PROJECT_ROOT = os.path.dirname(os.path.abspath(__file__))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

from PySide6.QtWidgets import QApplication
from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QFont

from database.db import initialize_database
from ui.main_window import MainWindow
from ui.themes import GLOBAL_STYLESHEET, BASE
from services.monitoring_service import MonitoringService


def main():
    # High-DPI support
    QApplication.setHighDpiScaleFactorRoundingPolicy(
        Qt.HighDpiScaleFactorRoundingPolicy.PassThrough
    )

    app = QApplication(sys.argv)
    app.setApplicationName("SSL Control Center")
    app.setOrganizationName("SSLCC")
    app.setStyleSheet(GLOBAL_STYLESHEET)

    # Use Segoe UI on Windows
    font = QFont("Segoe UI", 10)
    app.setFont(font)

    # Initialize database
    initialize_database()

    # Auto-start monitoring if configured
    from database.db import get_setting
    if get_setting("monitoring_auto_start", "false") == "true":
        MonitoringService.start()

    # Create and show main window
    window = MainWindow()
    window.show()

    # Clean shutdown
    def on_exit():
        MonitoringService.stop()

    app.aboutToQuit.connect(on_exit)

    sys.exit(app.exec())


if __name__ == "__main__":
    main()