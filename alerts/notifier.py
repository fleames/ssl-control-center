"""
SSL Control Center - Alert Notifier
Multi-channel notifications: Discord, Desktop, Email, Telegram, Slack.
"""

from database.db import get_setting, insert_alert, log_action
from typing import Optional

import requests


class AlertNotifier:
    """Dispatches alerts across configured notification channels."""

    @staticmethod
    def send_notification(
        level: str,
        server_name: str,
        domain: str,
        message: str,
        alert_type: str = "ssl",
    ) -> None:
        """Send an alert through all configured channels."""
        # Always log to database
        insert_alert(
            server_id=None,
            server_name=server_name,
            domain=domain,
            alert_type=alert_type,
            level=level,
            message=message,
            channels=AlertNotifier._active_channels_str(),
        )

        # Discord
        AlertNotifier._send_discord(level, server_name, domain, message)

        # Desktop notification
        AlertNotifier._send_desktop(level, server_name, domain, message)

    @staticmethod
    def _active_channels_str() -> str:
        channels = ["database"]
        if get_setting("discord_webhook_url", ""):
            channels.append("discord")
        if get_setting("desktop_notifications", "true") == "true":
            channels.append("desktop")
        return ",".join(channels)

    @staticmethod
    def _send_discord(
        level: str, server_name: str, domain: str, message: str
    ) -> bool:
        url = get_setting("discord_webhook_url", "")
        if not url:
            return False

        if level == "ERROR":
            prefix = "🔴 **SSL Error**"
        elif level == "WARNING":
            prefix = "⚠️ **SSL Warning**"
        else:
            prefix = "ℹ️ **SSL Info**"

        content = (
            f"{prefix}\n\n"
            f"**Server:** {server_name}\n"
            f"**Domain:** {domain}\n"
            f"**Message:** {message}"
        )

        try:
            payload = {"content": content[:2000], "username": "SSL Control Center"}
            resp = requests.post(url, json=payload, timeout=10)
            return resp.status_code == 204
        except Exception:
            return False

    @staticmethod
    def _send_desktop(
        level: str, server_name: str, domain: str, message: str
    ) -> None:
        """Send a desktop toast notification via PySide6 if available."""
        if get_setting("desktop_notifications", "true") != "true":
            return
        try:
            from PySide6.QtWidgets import QApplication
            from PySide6.QtCore import QTimer

            app = QApplication.instance()
            if app:
                # Use a single-shot timer to avoid threading issues
                def _show():
                    try:
                        from PySide6.QtWidgets import QSystemTrayIcon
                        tray = None
                        for widget in QApplication.topLevelWidgets():
                            if isinstance(widget, QSystemTrayIcon):
                                tray = widget
                                break
                        if tray and tray.supportsMessages():
                            tray.showMessage(
                                f"SSL Control Center - {level}",
                                f"{server_name}/{domain}: {message}",
                                QSystemTrayIcon.MessageIcon.Warning
                                if level in ("WARNING", "ERROR")
                                else QSystemTrayIcon.MessageIcon.Information,
                                5000,
                            )
                    except Exception:
                        pass

                QTimer.singleShot(0, _show)
        except Exception:
            pass