"""Public URL validation for knowledge website ingestion (SSRF mitigation)."""

from __future__ import annotations

import ipaddress
from urllib.parse import urlparse

from modules.knowledge.exceptions import CrawlerValidationError


def validate_public_website_url(url: str) -> None:
    """Reject hosts that are local-only or non-public (SSRF mitigation)."""

    parsed = urlparse(url)
    host = (parsed.hostname or parsed.netloc or "").strip()
    if not host:
        raise CrawlerValidationError("website_url must include a host")

    reason = _non_public_host_reason(host)
    if reason:
        raise CrawlerValidationError(
            f"website_url is not allowed: {reason}. "
            "Only publicly reachable websites may be crawled."
        )


def _non_public_host_reason(host: str) -> str | None:
    host = host.strip().lower()
    if host.startswith("["):
        host = host.split("]", 1)[0].lstrip("[")
    elif ":" in host and host.count(":") == 1:
        host = host.split(":", 1)[0]

    if not host:
        return "missing host"
    if host in ("localhost",) or host.endswith(".local") or host.endswith(
        ".localhost"
    ):
        return f"'{host}' is a local-only host"
    if host in ("metadata.google.internal", "metadata"):
        return f"'{host}' is not allowed"

    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        if "." not in host:
            return f"'{host}' is not a public fully-qualified domain"
        return None

    if (
        ip.is_loopback
        or ip.is_private
        or ip.is_link_local
        or ip.is_reserved
        or ip.is_unspecified
        or ip.is_multicast
    ):
        return f"'{host}' is a private or non-public IP address"
    return None
