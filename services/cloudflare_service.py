"""
SSL Control Center - Cloudflare Service
Manages Cloudflare DNS proxy toggling via the Cloudflare API v4.
Used during certificate renewal to temporarily disable the proxy
so Let's Encrypt HTTP-01 challenges reach the origin server.
"""

from typing import Optional
import requests

from config.settings import AppSettings


class CloudflareService:
    API_BASE = "https://api.cloudflare.com/client/v4"
    TIMEOUT = 10

    @classmethod
    def _headers(cls, token: str) -> dict:
        return {
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
        }

    @classmethod
    def get_token(cls) -> str:
        return AppSettings.get("cloudflare_api_token", "")

    @classmethod
    def auto_toggle_enabled(cls) -> bool:
        return AppSettings.get("cloudflare_auto_proxy", "false") == "true"

    # ── Token validation ────────────────────────────────────────────────────

    @classmethod
    def validate_token(cls, token: str) -> tuple[bool, str]:
        """
        Validate a Cloudflare API token by listing zones.
        Using /user/tokens/verify is unreliable for scoped tokens that lack
        the User:API Tokens:Read permission — this approach tests the actual
        permission we need (Zone:DNS:Edit).
        """
        try:
            r = requests.get(
                f"{cls.API_BASE}/zones",
                headers=cls._headers(token),
                params={"per_page": 1},
                timeout=cls.TIMEOUT,
            )
            data = r.json()
            if r.ok and data.get("success"):
                count = data.get("result_info", {}).get("total_count", 0)
                return True, f"Token valid — {count} zone(s) accessible"
            errors = data.get("errors", [])
            if errors:
                code = errors[0].get("code", "")
                msg = errors[0].get("message", "Unknown error")
                if code == 9109:
                    return False, "Invalid token (code 9109)"
                if r.status_code == 403:
                    return False, f"Token lacks Zone:Read permission: {msg}"
                return False, f"API error {code}: {msg}"
            return False, f"HTTP {r.status_code}"
        except Exception as e:
            return False, str(e)

    # ── Zone lookup ─────────────────────────────────────────────────────────

    @classmethod
    def find_zone(cls, token: str, domain: str) -> tuple[Optional[str], Optional[str], str]:
        """
        Walk up the domain hierarchy to find the Cloudflare zone that owns it.
        Returns (zone_id, zone_name, error). zone_id/zone_name are None on failure.
        """
        parts = domain.rstrip(".").split(".")
        # Try from the most specific (full domain) down to apex (last 2 labels)
        candidates = [
            ".".join(parts[i:]) for i in range(len(parts) - 1)
        ]
        for candidate in candidates:
            try:
                r = requests.get(
                    f"{cls.API_BASE}/zones",
                    headers=cls._headers(token),
                    params={"name": candidate, "status": "active"},
                    timeout=cls.TIMEOUT,
                )
                data = r.json()
                if r.ok and data.get("success") and data.get("result"):
                    zone = data["result"][0]
                    return zone["id"], zone["name"], ""
            except Exception as e:
                return None, None, str(e)
        return None, None, f"No Cloudflare zone found for {domain}"

    # ── DNS record operations ────────────────────────────────────────────────

    @classmethod
    def get_proxied_records(
        cls, token: str, zone_id: str, domain: str
    ) -> tuple[list[dict], str]:
        """
        Return all proxied A/AAAA/CNAME records for the given domain name.
        Returns (records, error). Records have 'id', 'type', 'name', 'proxied'.
        """
        try:
            r = requests.get(
                f"{cls.API_BASE}/zones/{zone_id}/dns_records",
                headers=cls._headers(token),
                params={"name": domain},
                timeout=cls.TIMEOUT,
            )
            data = r.json()
            if not r.ok or not data.get("success"):
                errors = data.get("errors", [])
                msg = errors[0].get("message", "API error") if errors else "API error"
                return [], msg
            proxied = [
                rec for rec in data.get("result", [])
                if rec.get("proxied") and rec.get("type") in ("A", "AAAA", "CNAME")
            ]
            return proxied, ""
        except Exception as e:
            return [], str(e)

    @classmethod
    def set_proxied(
        cls, token: str, zone_id: str, record_id: str, proxied: bool
    ) -> tuple[bool, str]:
        """Enable or disable the Cloudflare proxy for a single DNS record."""
        try:
            r = requests.patch(
                f"{cls.API_BASE}/zones/{zone_id}/dns_records/{record_id}",
                headers=cls._headers(token),
                json={"proxied": proxied},
                timeout=cls.TIMEOUT,
            )
            data = r.json()
            if r.ok and data.get("success"):
                return True, ""
            errors = data.get("errors", [])
            msg = errors[0].get("message", "API error") if errors else "API error"
            return False, msg
        except Exception as e:
            return False, str(e)

    # ── High-level toggle ────────────────────────────────────────────────────

    @classmethod
    def disable_proxy(
        cls, token: str, domain: str
    ) -> tuple[bool, str, list[dict]]:
        """
        Disable Cloudflare proxy for all proxied records on domain.
        Returns (success, message, snapshot) where snapshot is the list of
        records that were disabled — pass it to enable_proxy to restore.
        """
        zone_id, zone_name, err = cls.find_zone(token, domain)
        if not zone_id:
            return False, f"Zone lookup failed: {err}", []

        records, err = cls.get_proxied_records(token, zone_id, domain)
        if err:
            return False, f"DNS lookup failed: {err}", []
        if not records:
            return True, "No proxied records found (already gray cloud)", []

        failed = []
        for rec in records:
            ok, msg = cls.set_proxied(token, zone_id, rec["id"], False)
            if not ok:
                failed.append(f"{rec['name']} ({rec['type']}): {msg}")
            else:
                rec["zone_id"] = zone_id  # Store for re-enable

        if failed:
            return False, "Failed to disable proxy: " + "; ".join(failed), []

        return True, f"Proxy disabled on {zone_name} ({len(records)} record(s))", records

    @classmethod
    def enable_proxy(
        cls, token: str, snapshot: list[dict]
    ) -> tuple[bool, str]:
        """
        Re-enable proxy for all records in the snapshot returned by disable_proxy.
        Always called even if renewal failed to avoid leaving site unprotected.
        """
        if not snapshot:
            return True, "Nothing to restore"

        failed = []
        for rec in snapshot:
            zone_id = rec.get("zone_id", "")
            if not zone_id:
                continue
            ok, msg = cls.set_proxied(token, zone_id, rec["id"], True)
            if not ok:
                failed.append(f"{rec['name']}: {msg}")

        if failed:
            return False, "Failed to re-enable proxy: " + "; ".join(failed)
        return True, f"Proxy re-enabled ({len(snapshot)} record(s))"

    @classmethod
    def get_proxy_status_bulk(
        cls, token: str, domains: list[str]
    ) -> dict[str, bool | None]:
        """
        Return proxy status for multiple domains in as few API calls as possible.
        Values: True = proxied, False = direct (gray cloud), None = not in Cloudflare.
        Algorithm: list all zones once, then list DNS records per zone that
        contains at least one of the requested domains.
        """
        result: dict[str, bool | None] = {d: None for d in domains}

        try:
            r = requests.get(
                f"{cls.API_BASE}/zones",
                headers=cls._headers(token),
                params={"per_page": 100, "status": "active"},
                timeout=cls.TIMEOUT,
            )
            data = r.json()
            if not r.ok or not data.get("success"):
                return result
            zones = data.get("result", [])
        except Exception:
            return result

        for zone in zones:
            zone_id = zone["id"]
            zone_name = zone["name"]
            relevant = [
                d for d in domains
                if d == zone_name or d.endswith("." + zone_name)
            ]
            if not relevant:
                continue

            page = 1
            while True:
                try:
                    r = requests.get(
                        f"{cls.API_BASE}/zones/{zone_id}/dns_records",
                        headers=cls._headers(token),
                        params={"per_page": 100, "page": page},
                        timeout=cls.TIMEOUT,
                    )
                    data = r.json()
                    if not r.ok or not data.get("success"):
                        break
                    for rec in data.get("result", []):
                        name = rec.get("name", "")
                        if name in result and rec.get("type") in ("A", "AAAA", "CNAME"):
                            # Proxied wins — if any record is proxied, domain is proxied
                            if result[name] is None or rec.get("proxied"):
                                result[name] = rec.get("proxied", False)
                    info = data.get("result_info", {})
                    if page >= info.get("total_pages", 1):
                        break
                    page += 1
                except Exception:
                    break

        return result

    @classmethod
    def set_proxy_for_domain(
        cls, token: str, domain: str, proxied: bool
    ) -> tuple[bool, str]:
        """
        Enable or disable Cloudflare proxy for all A/AAAA/CNAME records on domain.
        Unlike disable_proxy (which only touches currently-proxied records), this
        sets all eligible records to the requested state regardless of current state.
        """
        zone_id, zone_name, err = cls.find_zone(token, domain)
        if not zone_id:
            return False, f"Zone lookup failed: {err}"

        try:
            r = requests.get(
                f"{cls.API_BASE}/zones/{zone_id}/dns_records",
                headers=cls._headers(token),
                params={"name": domain},
                timeout=cls.TIMEOUT,
            )
            data = r.json()
            if not r.ok or not data.get("success"):
                errors = data.get("errors", [])
                msg = errors[0].get("message", "API error") if errors else "API error"
                return False, msg
            records = [
                rec for rec in data.get("result", [])
                if rec.get("type") in ("A", "AAAA", "CNAME")
            ]
        except Exception as e:
            return False, str(e)

        if not records:
            return False, f"No A/AAAA/CNAME records found for {domain} in zone {zone_name}"

        failed = []
        for rec in records:
            ok, msg = cls.set_proxied(token, zone_id, rec["id"], proxied)
            if not ok:
                failed.append(f"{rec['name']} ({rec['type']}): {msg}")

        state = "enabled" if proxied else "disabled"
        if failed:
            return False, "Partial failure: " + "; ".join(failed)
        return True, f"Proxy {state} on {zone_name} ({len(records)} record(s))"
