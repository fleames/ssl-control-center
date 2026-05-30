"""
SSL Control Center - SSH Manager
Paramiko-based SSH connection pool for remote Linux server management.

Handles password, RSA, and Ed25519 key authentication.
All remote commands execute through this manager.
"""

import io
import sys
import threading
import time
from typing import Optional, Tuple, Dict, Any
from datetime import datetime

import paramiko
from paramiko import RSAKey, Ed25519Key, SSHException, AuthenticationException

from core.credentials import CredentialStore
from database.db import get_server, update_server_connection_status, log_action


class SSHConnection:
    """Wraps a single Paramiko SSH connection with metadata."""

    def __init__(self, server_id: int, hostname: str, port: int, username: str):
        self.server_id = server_id
        self.hostname = hostname
        self.port = port
        self.username = username
        self.client: Optional[paramiko.SSHClient] = None
        self.connected_at: Optional[datetime] = None
        self.last_used: Optional[datetime] = None

    def is_alive(self) -> bool:
        if self.client is None:
            return False
        transport = self.client.get_transport()
        if transport is None or not transport.is_active():
            return False
        return True

    def close(self):
        if self.client:
            try:
                self.client.close()
            except Exception:
                pass
            self.client = None


class SSHManager:
    """SSH connection pool for multi-server operations."""

    _lock = threading.Lock()
    _connections: Dict[int, SSHConnection] = {}

    @classmethod
    def _get_key(cls, key_data: str, auth_type: str) -> Optional[Any]:
        """Parse a private key from decrypted string data."""
        try:
            key_file = io.StringIO(key_data)
            if auth_type == "ed25519_key":
                return Ed25519Key.from_private_key(key_file)
            elif auth_type in ("ssh_key", "rsa_key"):
                return RSAKey.from_private_key(key_file)
        except Exception as e:
            print(f"[SSHManager] Key parse error: {e}", file=sys.stderr)
        return None

    @classmethod
    def connect(cls, server_id: int) -> Tuple[bool, str]:
        """
        Establish an SSH connection to a server.
        Returns (success, message).
        """
        server = get_server(server_id)
        if not server:
            return False, "Server not found in database"

        with cls._lock:
            # Reuse existing connection if alive
            existing = cls._connections.get(server_id)
            if existing is not None and existing.is_alive():
                existing.last_used = datetime.now()
                update_server_connection_status(server_id, "connected")
                return True, "Already connected"

            # Clean up dead connection
            if existing is not None:
                existing.close()
                del cls._connections[server_id]

        hostname = server.get("ip_address") or server["hostname"]
        if not hostname:
            return False, "No hostname or IP configured"

        port = server.get("ssh_port", 22)
        username = server.get("username", "root")
        auth_type = server.get("auth_type", "password")
        encrypted_cred = server.get("encrypted_credential", "")
        server_name = server.get("name", f"id:{server_id}")

        # Decrypt credential
        credential = ""
        if encrypted_cred:
            credential = CredentialStore.decrypt(encrypted_cred)
            if not credential:
                return False, "Failed to decrypt stored credential"

        if auth_type == "password" and not credential:
            return False, "No password configured"

        if auth_type in ("ssh_key", "rsa_key", "ed25519_key") and not credential:
            return False, "No SSH key configured"

        # ── Jump host (bastion) setup ────────────────────────
        jump_host = (server.get("jump_host") or "").strip()
        jump_port = int(server.get("jump_port") or 22)
        jump_user = (server.get("jump_user") or username).strip() or username
        sock = None

        if jump_host:
            try:
                bastion = paramiko.SSHClient()
                bastion.set_missing_host_key_policy(paramiko.AutoAddPolicy())
                if auth_type == "password":
                    bastion.connect(
                        hostname=jump_host, port=jump_port, username=jump_user,
                        password=credential, timeout=15, allow_agent=False, look_for_keys=False,
                    )
                else:
                    pkey_b = cls._get_key(credential, auth_type)
                    if pkey_b is None:
                        return False, f"Failed to parse SSH key for jump host — check format"
                    bastion.connect(
                        hostname=jump_host, port=jump_port, username=jump_user,
                        pkey=pkey_b, timeout=15, allow_agent=False, look_for_keys=False,
                    )
                transport = bastion.get_transport()
                sock = transport.open_channel(
                    "direct-tcpip", (hostname, port), ("127.0.0.1", 0)
                )
                log_action("SSHConnect", server_name=server_name, level="INFO",
                           result=f"Jump host {jump_host} tunnel established")
            except Exception as e:
                return False, f"Jump host {jump_host} connection failed: {e}"

        client = paramiko.SSHClient()
        client.set_missing_host_key_policy(paramiko.AutoAddPolicy())

        try:
            connect_kwargs = dict(
                hostname=hostname, port=port, username=username,
                timeout=15, banner_timeout=15, auth_timeout=15,
                allow_agent=False, look_for_keys=False, compress=True,
            )
            if sock is not None:
                connect_kwargs["sock"] = sock

            if auth_type == "password":
                client.connect(password=credential, **connect_kwargs)
            elif auth_type in ("ssh_key", "rsa_key", "ed25519_key"):
                pkey = cls._get_key(credential, auth_type)
                if pkey is None:
                    return False, f"Failed to parse SSH {auth_type} key — check format"
                client.connect(pkey=pkey, **connect_kwargs)
            else:
                return False, f"Unknown authentication type: {auth_type}"

            conn = SSHConnection(server_id, hostname, port, username)
            conn.client = client
            conn.connected_at = datetime.now()
            conn.last_used = datetime.now()

            with cls._lock:
                cls._connections[server_id] = conn

            update_server_connection_status(server_id, "connected")
            log_action("SSHConnect", server_name=server_name,
                       level="INFO", result=f"Connected to {hostname}:{port}")
            return True, f"Connected to {hostname}:{port} as {username}"

        except AuthenticationException as e:
            update_server_connection_status(server_id, "auth_failed")
            log_action("SSHConnect", server_name=server_name,
                       level="ERROR", result="Authentication failed")
            return False, f"Authentication failed — wrong username/password/key"

        except paramiko.SSHException as e:
            update_server_connection_status(server_id, "error")
            log_action("SSHConnect", server_name=server_name,
                       level="ERROR", result=str(e))
            return False, f"SSH error: {e}"

        except OSError as e:
            update_server_connection_status(server_id, "error")
            log_action("SSHConnect", server_name=server_name,
                       level="ERROR", result=str(e))
            return False, f"Network error — cannot reach {hostname}:{port}: {e}"

        except Exception as e:
            update_server_connection_status(server_id, "error")
            log_action("SSHConnect", server_name=server_name,
                       level="ERROR", result=str(e))
            return False, f"Connection failed: {e}"

    @classmethod
    def disconnect(cls, server_id: int) -> None:
        """Close and remove a connection."""
        with cls._lock:
            conn = cls._connections.pop(server_id, None)
            if conn:
                conn.close()
        update_server_connection_status(server_id, "disconnected")

    @classmethod
    def disconnect_all(cls) -> None:
        """Close all connections."""
        with cls._lock:
            for conn in list(cls._connections.values()):
                conn.close()
            cls._connections.clear()

    @classmethod
    def run_command(
        cls, server_id: int, command: str, timeout: int = 30
    ) -> Tuple[str, str, int]:
        """
        Execute a command on a remote server.
        Returns (stdout, stderr, exit_code).
        Auto-connects if needed.
        """
        ok, msg = cls.connect(server_id)
        if not ok:
            return "", msg, -1

        with cls._lock:
            conn = cls._connections.get(server_id)

        if conn is None or not conn.is_alive():
            return "", "SSH connection lost. Try reconnecting.", -1

        try:
            conn.last_used = datetime.now()
            transport = conn.client.get_transport()
            if transport is None or not transport.is_active():
                conn.close()
                with cls._lock:
                    cls._connections.pop(server_id, None)
                return "", "SSH transport died. Reconnect needed.", -1

            stdin, stdout, stderr = conn.client.exec_command(command, timeout=timeout)
            exit_code = stdout.channel.recv_exit_status()
            out_str = stdout.read().decode("utf-8", errors="replace").strip()
            err_str = stderr.read().decode("utf-8", errors="replace").strip()
            return out_str, err_str, exit_code

        except SSHException as e:
            conn.close()
            with cls._lock:
                cls._connections.pop(server_id, None)
            update_server_connection_status(server_id, "error")
            return "", f"SSH error: {e}", -1
        except OSError as e:
            return "", f"Connection error: {e}", -1
        except Exception as e:
            return "", str(e), -1

    @classmethod
    def is_connected(cls, server_id: int) -> bool:
        """Check if a server has an active connection."""
        with cls._lock:
            conn = cls._connections.get(server_id)
            return conn is not None and conn.is_alive()

    @classmethod
    def test_connection(cls, server_id: int) -> Tuple[bool, str]:
        """Test if a server can be connected to, then disconnect."""
        ok, msg = cls.connect(server_id)
        if ok:
            cls.disconnect(server_id)
        return ok, msg