"""
SSL Control Center - SSL Service
Certificate parsing, local/public comparison, and verification.
Works with remote certificates fetched via SSH.
"""

import ssl as _ssl
import socket
import hashlib
from datetime import datetime, timezone
from typing import Optional, Dict, Any, List

from cryptography import x509
from cryptography.x509.oid import NameOID
from cryptography.hazmat.primitives import hashes

from core.ssh_manager import SSHManager
from config.settings import AppSettings


class SSLService:
    """Certificate parsing and verification service."""

    @staticmethod
    def parse_certificate_data(cert_data: bytes) -> Optional[Dict[str, Any]]:
        """Parse PEM certificate bytes and extract metadata."""
        try:
            cert = x509.load_pem_x509_certificate(cert_data)

            fingerprint = cert.fingerprint(hashes.SHA256()).hex().upper()
            fp_formatted = ":".join(
                fingerprint[i:i + 2] for i in range(0, len(fingerprint), 2)
            )

            issuer_attr = cert.issuer.get_attributes_for_oid(NameOID.COMMON_NAME)
            issuer = issuer_attr[0].value if issuer_attr else "Unknown"

            subject_attr = cert.subject.get_attributes_for_oid(NameOID.COMMON_NAME)
            subject = subject_attr[0].value if subject_attr else "Unknown"

            sans = []
            try:
                san_ext = cert.extensions.get_extension_for_class(
                    x509.SubjectAlternativeName
                )
                sans = san_ext.value.get_values_for_type(x509.DNSName)
            except x509.ExtensionNotFound:
                pass

            algorithm = cert.signature_algorithm_oid._name

            issued_date = cert.not_valid_before_utc
            expiry_date = cert.not_valid_after_utc
            now = datetime.now(timezone.utc)
            days_remaining = (expiry_date - now).days

            serial = format(cert.serial_number, "X")

            return {
                "fingerprint": fingerprint,
                "fingerprint_formatted": fp_formatted,
                "issuer": issuer,
                "subject": subject,
                "sans": sans,
                "algorithm": algorithm,
                "issued_date": issued_date.strftime("%Y-%m-%d %H:%M:%S"),
                "expiry_date": expiry_date.strftime("%Y-%m-%d %H:%M:%S"),
                "days_remaining": days_remaining,
                "serial_number": serial,
                "status": "healthy" if days_remaining > 0 else "expired",
            }
        except Exception:
            return None

    @classmethod
    def get_remote_cert_info(
        cls, server_id: int, domain: str, cert_file: str = None
    ) -> Optional[Dict[str, Any]]:
        """Get certificate info from a remote server via SSH.

        cert_file overrides the default Caddy path — pass it when using certbot/acme.sh.
        """
        if cert_file is None:
            cert_path = AppSettings.get("caddy_cert_path", "")
            cert_file = f"{cert_path}/{domain}/{domain}.crt"
        crt_file = cert_file
        stdout, stderr, exit_code = SSHManager.run_command(
            server_id, f"cat {crt_file} 2>/dev/null", timeout=10
        )
        if exit_code != 0 or not stdout:
            return None
        result = cls.parse_certificate_data(stdout.encode("utf-8"))
        if result:
            result["cert_path"] = crt_file
        return result

    @staticmethod
    def get_public_cert_info(
        domain: str, port: int = 443, timeout: int = 10
    ) -> Optional[Dict[str, Any]]:
        """Retrieve public SSL certificate by connecting to the domain from local machine."""
        try:
            context = _ssl.create_default_context()
            context.check_hostname = True
            context.verify_mode = _ssl.CERT_REQUIRED

            sock = socket.create_connection((domain, port), timeout=timeout)
            with context.wrap_socket(sock, server_hostname=domain) as ssock:
                cert_bin = ssock.getpeercert(binary_form=True)
                if not cert_bin:
                    return None

                cert_dict = ssock.getpeercert()
                cert = x509.load_der_x509_certificate(cert_bin)

                fingerprint = cert.fingerprint(hashes.SHA256()).hex().upper()
                fp_formatted = ":".join(
                    fingerprint[i:i + 2] for i in range(0, len(fingerprint), 2)
                )

                issuer_parts = []
                for item in cert_dict.get("issuer", []):
                    for k, v in item:
                        issuer_parts.append(f"{k}={v}")
                issuer_str = ", ".join(issuer_parts) if issuer_parts else "Unknown"

                subject_parts = []
                for item in cert_dict.get("subject", []):
                    for k, v in item:
                        subject_parts.append(f"{k}={v}")
                subject_str = ", ".join(subject_parts) if subject_parts else "Unknown"

                sans = [
                    val for entry in cert_dict.get("subjectAltName", [])
                    for _, val in [entry]
                ]

                import time as _time
                issued_ts = _ssl.cert_time_to_seconds(
                    cert_dict.get("notBefore", "Jan 1 00:00:00 1970 GMT")
                )
                expiry_ts = _ssl.cert_time_to_seconds(
                    cert_dict.get("notAfter", "Jan 1 00:00:00 1970 GMT")
                )
                from datetime import datetime as dt
                issued_dt = dt.fromtimestamp(issued_ts, tz=timezone.utc)
                expiry_dt = dt.fromtimestamp(expiry_ts, tz=timezone.utc)
                now = dt.now(timezone.utc)
                days_remaining = (expiry_dt - now).days

                algorithm = cert.signature_algorithm_oid._name

                return {
                    "fingerprint": fingerprint,
                    "fingerprint_formatted": fp_formatted,
                    "issuer": issuer_str,
                    "subject": subject_str,
                    "sans": sans,
                    "algorithm": algorithm,
                    "issued_date": issued_dt.strftime("%Y-%m-%d %H:%M:%S"),
                    "expiry_date": expiry_dt.strftime("%Y-%m-%d %H:%M:%S"),
                    "days_remaining": days_remaining,
                    "serial_number": format(cert.serial_number, "X"),
                    "status": "healthy" if days_remaining > 0 else "expired",
                }
        except Exception as e:
            return {
                "fingerprint": "ERROR",
                "fingerprint_formatted": "ERROR",
                "issuer": "Connection Error",
                "subject": str(e)[:200],
                "sans": [],
                "algorithm": "N/A",
                "issued_date": "N/A",
                "expiry_date": "N/A",
                "days_remaining": 0,
                "serial_number": "N/A",
                "status": "error",
                "error": str(e),
            }

    @classmethod
    def compare_certificates(
        cls, server_id: int, domain: str
    ) -> Dict[str, Any]:
        """Compare local (remote Caddy) and public certificates."""
        local = cls.get_remote_cert_info(server_id, domain)
        public = cls.get_public_cert_info(domain)

        result = {
            "domain": domain,
            "local": local,
            "public": public,
            "match": False,
            "status": "unknown",
            "differences": [],
        }

        if not local and not public:
            result["status"] = "error"
            result["differences"].append("No certificate data available")
            return result

        if not local:
            result["status"] = "error"
            result["differences"].append("Remote certificate not found")
            return result

        if not public or public.get("status") == "error":
            result["status"] = "warning"
            result["differences"].append(
                f"Public check failed: {public.get('error', 'Unknown error')}"
            )
            return result

        # If the public cert is from Cloudflare, comparisons are meaningless —
        # Cloudflare terminates TLS and serves its own cert.
        cf_issuer = (public.get("issuer", "") or "").lower()
        behind_cloudflare = "cloudflare" in cf_issuer
        if behind_cloudflare:
            result["status"] = "cloudflare"
            result["differences"].append(
                "Cloudflare proxy detected — public cert is Cloudflare's, not the origin cert. "
                "Use 'View Certificate' to inspect the origin cert via SSH."
            )
            return result

        if local.get("fingerprint") == public.get("fingerprint"):
            result["match"] = True
            result["status"] = "matched"
        else:
            result["status"] = "mismatch"
            result["differences"].append(
                f"Fingerprint mismatch:\n  Local:  {local.get('fingerprint_formatted', 'N/A')}\n  Public: {public.get('fingerprint_formatted', 'N/A')}"
            )

        if local.get("expiry_date") != public.get("expiry_date"):
            result["differences"].append(
                f"Expiry differs: Local={local.get('expiry_date')} vs Public={public.get('expiry_date')}"
            )

        return result

    @staticmethod
    def is_behind_cloudflare(domain: str) -> bool:
        """Return True if the domain's public cert is issued by Cloudflare (proxy is on)."""
        try:
            context = _ssl.create_default_context()
            sock = socket.create_connection((domain, 443), timeout=8)
            with context.wrap_socket(sock, server_hostname=domain) as ssock:
                cert_bin = ssock.getpeercert(binary_form=True)
                if not cert_bin:
                    return False
                cert = x509.load_der_x509_certificate(cert_bin)
                issuer_attr = cert.issuer.get_attributes_for_oid(NameOID.COMMON_NAME)
                issuer = issuer_attr[0].value if issuer_attr else ""
                org_attr = cert.issuer.get_attributes_for_oid(NameOID.ORGANIZATION_NAME)
                org = org_attr[0].value if org_attr else ""
                return "cloudflare" in issuer.lower() or "cloudflare" in org.lower()
        except Exception:
            return False

    @classmethod
    def get_server_side_cert(
        cls, server_id: int, domain: str
    ) -> Optional[Dict[str, Any]]:
        """
        Check the certificate the server is ACTUALLY serving by connecting
        to localhost:443 from the server itself via SSH. This bypasses any
        CDN, proxy, or DNS caching and shows what Caddy is truly serving.
        """
        cmd = (
            f"echo | openssl s_client -connect localhost:443 "
            f"-servername {domain} 2>/dev/null | "
            f"openssl x509 -outform PEM 2>/dev/null"
        )
        stdout, stderr, rc = SSHManager.run_command(
            server_id, cmd, timeout=15
        )
        if rc != 0 or not stdout or "BEGIN CERTIFICATE" not in stdout:
            return None
        result = cls.parse_certificate_data(stdout.encode("utf-8"))
        return result

    @staticmethod
    def get_status_color(days_remaining: int, threshold: int = 30) -> str:
        if days_remaining is None:
            return "#6C7086"
        if days_remaining <= 0:
            return "#F38BA8"
        if days_remaining <= 7:
            return "#F38BA8"
        if days_remaining <= threshold:
            return "#FAB387"
        return "#A6E3A1"

    @staticmethod
    def get_status_label(days_remaining: int, threshold: int = 30) -> str:
        if days_remaining is None:
            return "Unknown"
        if days_remaining <= 0:
            return "Expired"
        if days_remaining <= 7:
            return "Critical"
        if days_remaining <= threshold:
            return "Expiring Soon"
        return "Healthy"