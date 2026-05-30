"""
SSL Control Center - Credential Store
Encrypted credential storage using Windows DPAPI with AES-256-GCM fallback.

Private keys and passwords are NEVER stored in plaintext.
"""

import os
import sys
import json
import base64
import hashlib
import ctypes
from typing import Optional, Tuple

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

import sys

def _get_appdata_dir() -> str:
    appdata = os.environ.get("APPDATA", os.path.expanduser("~"))
    path = os.path.join(appdata, "SSLControlCenter")
    os.makedirs(path, exist_ok=True)
    return path

APP_DATA_DIR = _get_appdata_dir()
RAW_SALT = b"SSLCC_2026_Credential_Vault_Salt_Value"
CRED_FILE = os.path.join(APP_DATA_DIR, "credentials.enc")


def _machine_fingerprint() -> bytes:
    """Derive a machine-specific 32-byte key from system identifiers."""
    try:
        import uuid
        machine = str(uuid.getnode()).encode()
    except Exception:
        import platform
        machine = platform.node().encode()
    return hashlib.sha256(machine + RAW_SALT).digest()


# ── Windows DPAPI ────────────────────────────────────────────────────────

def _dpapi_encrypt(data: bytes) -> Optional[bytes]:
    """Encrypt data using Windows Data Protection API."""
    if sys.platform != "win32":
        return None
    try:
        crypt32 = ctypes.windll.crypt32
        kernel32 = ctypes.windll.kernel32

        class DATA_BLOB(ctypes.Structure):
            _fields_ = [("cbData", ctypes.c_uint32), ("pbData", ctypes.POINTER(ctypes.c_byte))]

        blob_in = DATA_BLOB(len(data), ctypes.cast(
            ctypes.create_string_buffer(data), ctypes.POINTER(ctypes.c_byte)))
        blob_out = DATA_BLOB()

        if crypt32.CryptProtectData(
            ctypes.byref(blob_in),
            "SSL Control Center Credential",
            None, None, None, 0x01,
            ctypes.byref(blob_out)
        ):
            result = ctypes.string_at(blob_out.pbData, blob_out.cbData)
            kernel32.LocalFree(blob_out.pbData)
            return base64.b64encode(result)
        return None
    except Exception:
        return None


def _dpapi_decrypt(encrypted_b64: bytes) -> Optional[bytes]:
    """Decrypt data using Windows Data Protection API."""
    if sys.platform != "win32":
        return None
    try:
        crypt32 = ctypes.windll.crypt32
        kernel32 = ctypes.windll.kernel32

        class DATA_BLOB(ctypes.Structure):
            _fields_ = [("cbData", ctypes.c_uint32), ("pbData", ctypes.POINTER(ctypes.c_byte))]

        raw = base64.b64decode(encrypted_b64)
        blob_in = DATA_BLOB(len(raw), ctypes.cast(
            ctypes.create_string_buffer(raw), ctypes.POINTER(ctypes.c_byte)))
        blob_out = DATA_BLOB()

        if crypt32.CryptUnprotectData(
            ctypes.byref(blob_in), None, None, None, None, 0x01,
            ctypes.byref(blob_out)
        ):
            result = ctypes.string_at(blob_out.pbData, blob_out.cbData)
            kernel32.LocalFree(blob_out.pbData)
            return result
        return None
    except Exception:
        return None


# ── AES-GCM fallback ─────────────────────────────────────────────────────

def _aes_encrypt(data: bytes) -> str:
    """AES-256-GCM encrypt with machine-derived key."""
    key = _machine_fingerprint()
    aesgcm = AESGCM(key)
    nonce = os.urandom(12)
    ct = aesgcm.encrypt(nonce, data, None)
    combined = nonce + ct
    return base64.b64encode(combined).decode()


def _aes_decrypt(encrypted: str) -> Optional[bytes]:
    """AES-256-GCM decrypt with machine-derived key."""
    key = _machine_fingerprint()
    aesgcm = AESGCM(key)
    raw = base64.b64decode(encrypted)
    nonce, ct = raw[:12], raw[12:]
    try:
        return aesgcm.decrypt(nonce, ct, None)
    except Exception:
        return None


# ── CredentialStore ──────────────────────────────────────────────────────

class CredentialStore:
    """Encrypted credential vault for SSH keys and passwords."""

    @staticmethod
    def encrypt(plaintext: str) -> str:
        """Encrypt a credential string. Returns encoded ciphertext."""
        if not plaintext:
            return ""
        data = plaintext.encode("utf-8")
        # Try Windows DPAPI first
        dpapi_result = _dpapi_encrypt(data)
        if dpapi_result:
            return "DPAPI:" + dpapi_result.decode()
        # Fallback to AES-256-GCM
        return "AESGCM:" + _aes_encrypt(data)

    @staticmethod
    def decrypt(ciphertext: str) -> str:
        """Decrypt a credential string. Returns plaintext."""
        if not ciphertext:
            return ""
        if ciphertext.startswith("DPAPI:"):
            result = _dpapi_decrypt(ciphertext[6:].encode())
            if result:
                return result.decode("utf-8")
        if ciphertext.startswith("AESGCM:"):
            result = _aes_decrypt(ciphertext[7:])
            if result:
                return result.decode("utf-8")
        # Legacy fallback: try AESGCM without prefix
        result = _aes_decrypt(ciphertext)
        if result:
            return result.decode("utf-8")
        return ""  # Could not decrypt

    @staticmethod
    def is_encrypted(text: str) -> bool:
        """Check if a string has been encrypted by this store."""
        return text.startswith("DPAPI:") or text.startswith("AESGCM:")

    @staticmethod
    def store_key_file(key_path: str) -> str:
        """Read a private key file and return encrypted contents."""
        if not os.path.isfile(key_path):
            return ""
        with open(key_path, "rb") as f:
            key_data = f.read()
        return CredentialStore.encrypt(key_data.decode("utf-8", errors="replace"))

    @staticmethod
    def decrypt_key_to_string(ciphertext: str) -> str:
        """Decrypt and return key data as string (for Paramiko)."""
        return CredentialStore.decrypt(ciphertext)