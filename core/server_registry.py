"""
SSL Control Center - Server Registry
CRUD operations for the server inventory with credential encryption.
"""

from typing import List, Optional, Tuple

from core.credentials import CredentialStore
from core.ssh_manager import SSHManager
from database.db import (
    add_server,
    get_all_servers,
    get_server,
    get_server_by_name,
    update_server,
    delete_server,
    log_action,
)


class ServerRegistry:
    """Manages the server inventory with secure credential storage."""

    @staticmethod
    def add(
        name: str,
        hostname: str,
        ip_address: str = "",
        ssh_port: int = 22,
        username: str = "root",
        auth_type: str = "password",
        credential: str = "",
        tags: str = "",
        notes: str = "",
        cert_manager: str = "caddy",
        web_server: str = "caddy",
        jump_host: str = "",
        jump_port: int = 22,
        jump_user: str = "",
    ) -> Tuple[bool, str, int]:
        """Add a server. Returns (success, message, server_id)."""
        if get_server_by_name(name):
            return False, f"Server '{name}' already exists", 0

        encrypted = CredentialStore.encrypt(credential) if credential else ""
        srv_id = add_server(
            name=name, hostname=hostname, ip_address=ip_address,
            ssh_port=ssh_port, username=username, auth_type=auth_type,
            encrypted_credential=encrypted, tags=tags, notes=notes,
            cert_manager=cert_manager, web_server=web_server,
            jump_host=jump_host, jump_port=jump_port, jump_user=jump_user,
        )
        log_action("ServerAdd", server_name=name, level="INFO",
                   result=f"Added server (id={srv_id})")
        return True, f"Server '{name}' added", srv_id

    @staticmethod
    def update(
        server_id: int,
        name: str,
        hostname: str,
        ip_address: str = "",
        ssh_port: int = 22,
        username: str = "root",
        auth_type: str = "password",
        credential: str = "",
        tags: str = "",
        notes: str = "",
        cert_manager: str = "caddy",
        web_server: str = "caddy",
        jump_host: str = "",
        jump_port: int = 22,
        jump_user: str = "",
    ) -> Tuple[bool, str]:
        """Update a server record."""
        existing = get_server(server_id)
        if not existing:
            return False, "Server not found"
        if existing["name"] != name:
            SSHManager.disconnect(server_id)

        encrypted = CredentialStore.encrypt(credential) if credential else ""
        update_server(
            server_id=server_id, name=name, hostname=hostname,
            ip_address=ip_address, ssh_port=ssh_port, username=username,
            auth_type=auth_type, encrypted_credential=encrypted,
            tags=tags, notes=notes,
            cert_manager=cert_manager, web_server=web_server,
            jump_host=jump_host, jump_port=jump_port, jump_user=jump_user,
        )
        log_action("ServerUpdate", server_name=name, level="INFO",
                   result="Server updated")
        return True, f"Server '{name}' updated"

    @staticmethod
    def delete(server_id: int) -> Tuple[bool, str]:
        """Remove a server and its associated domains/certs."""
        server = get_server(server_id)
        if not server:
            return False, "Server not found"
        name = server["name"]
        SSHManager.disconnect(server_id)
        delete_server(server_id)
        log_action("ServerDelete", server_name=name, level="INFO",
                    result="Server deleted")
        return True, f"Server '{name}' deleted"

    @staticmethod
    def get_all() -> List[dict]:
        """Return all servers."""
        return get_all_servers()

    @staticmethod
    def get(server_id: int) -> Optional[dict]:
        """Return a single server."""
        return get_server(server_id)

    @staticmethod
    def test_connection(server_id: int) -> Tuple[bool, str]:
        """Test SSH connectivity for a server."""
        return SSHManager.test_connection(server_id)