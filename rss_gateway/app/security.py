"""Security controls: URL allowlisting, SSRF defence, HTML sanitisation, and reviewer auth."""

from __future__ import annotations

import hmac
import html
import ipaddress
import re
import socket
from html.parser import HTMLParser
from typing import Callable
from urllib.parse import urlsplit

from fastapi import HTTPException, status

from .config import GatewaySettings

IPAddress = ipaddress.IPv4Address | ipaddress.IPv6Address
DNSResolver = Callable[[str, int], list[IPAddress]]

_CGNAT_NET = ipaddress.ip_network("100.64.0.0/10")
_WHITESPACE_RE = re.compile(r"\s+")


class UnsafeFeedURLError(ValueError):
    """Raised when a feed URL fails scheme, SSRF, or structural safety checks."""


class UnapprovedSourceError(ValueError):
    """Raised when a feed URL is not in the configured approved sources allowlist."""


def default_dns_resolver(hostname: str, port: int) -> list[IPAddress]:
    """Resolve hostname to IP addresses via system DNS."""
    try:
        infos = socket.getaddrinfo(hostname, port, type=socket.SOCK_STREAM)
    except OSError as exc:
        raise UnsafeFeedURLError(f"Could not resolve feed host {hostname!r}") from exc

    ips: list[IPAddress] = []
    seen: set[str] = set()
    for _family, _type, _proto, _canonname, sockaddr in infos:
        ip_str = sockaddr[0]
        if ip_str not in seen:
            seen.add(ip_str)
            ips.append(ipaddress.ip_address(ip_str))
    return ips


def is_public_ip(ip: IPAddress) -> bool:
    """Return True only if an IP address is globally routable (not loopback/private/link-local/metadata)."""
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped is not None:
        ip = ip.ipv4_mapped

    if isinstance(ip, ipaddress.IPv4Address) and ip in _CGNAT_NET:
        return False

    if (
        ip.is_private
        or ip.is_loopback
        or ip.is_link_local
        or ip.is_multicast
        or ip.is_reserved
        or ip.is_unspecified
    ):
        return False

    return bool(ip.is_global)


def _is_host_allowed(hostname: str, allowed_domains: tuple[str, ...]) -> bool:
    host = hostname.lower().rstrip(".")
    for domain in allowed_domains:
        dom = domain.lower().rstrip(".")
        if host == dom or host.endswith(f".{dom}"):
            return True
    return False


def _is_url_explicitly_allowed(url: str, allowed_urls: tuple[str, ...]) -> bool:
    target = urlsplit(url)
    for allowed in allowed_urls:
        prefix = urlsplit(allowed)
        if (
            target.scheme.lower() == prefix.scheme.lower()
            and (target.hostname or "").lower() == (prefix.hostname or "").lower()
            and target.port == prefix.port
        ):
            target_path = target.path or "/"
            prefix_path = prefix.path or "/"
            if target_path == prefix_path or target_path.startswith(prefix_path.rstrip("/") + "/"):
                if not prefix.query or target.query == prefix.query:
                    return True
    return False


def validate_feed_url(
    raw_url: str,
    settings: GatewaySettings,
    dns_resolver: DNSResolver = default_dns_resolver,
) -> str:
    """Validate feed URL against scheme rules, approved source allowlist, and SSRF IP checks."""
    url = raw_url.strip()
    if not url or any(ch in url for ch in ("\r", "\n", "\x00")):
        raise UnsafeFeedURLError("Feed URL is empty or contains control characters")

    parsed = urlsplit(url)
    scheme = parsed.scheme.lower()
    allowed_schemes = {"https", "http"} if settings.allow_http_feeds else {"https"}
    if scheme not in allowed_schemes:
        if scheme == "http":
            raise UnsafeFeedURLError("Only HTTPS feed URLs are permitted unless ALLOW_HTTP_FEEDS=true")
        raise UnsafeFeedURLError(f"Disallowed URL scheme: {scheme!r}")

    if parsed.username is not None or parsed.password is not None:
        raise UnsafeFeedURLError("Feed URL must not contain embedded credentials")

    hostname = (parsed.hostname or "").strip().lower()
    if not hostname:
        raise UnsafeFeedURLError("Feed URL must include a valid hostname")

    if hostname in {"localhost", "localhost.localdomain"} or hostname.endswith(".local") or hostname.endswith(".internal"):
        raise UnsafeFeedURLError(f"Local or internal hostnames are not permitted: {hostname!r}")

    port = parsed.port
    default_port = 443 if scheme == "https" else 80
    if port is not None and port != default_port:
        raise UnsafeFeedURLError(f"Non-standard port {port} is not permitted for feed retrieval")

    # Block raw IP addresses that are non-public immediately (before allowlist ambiguity)
    try:
        literal_ip = ipaddress.ip_address(hostname)
    except ValueError:
        literal_ip = None

    if literal_ip is not None and not is_public_ip(literal_ip):
        raise UnsafeFeedURLError(f"Non-public IP address is not permitted: {hostname}")

    # Enforce approved feed source allowlist (fail-closed)
    if not settings.allowed_feed_domains and not settings.allowed_feed_urls:
        raise UnapprovedSourceError(
            "No approved feed sources are configured (set ALLOWED_FEED_DOMAINS or ALLOWED_FEED_URLS)"
        )

    approved = _is_host_allowed(hostname, settings.allowed_feed_domains) or _is_url_explicitly_allowed(
        url, settings.allowed_feed_urls
    )
    if not approved:
        raise UnapprovedSourceError(f"Feed host {hostname!r} is not in the approved feed sources list")

    # Resolve DNS and verify every resolved address is publicly routable (SSRF defence)
    resolved_ips = [literal_ip] if literal_ip is not None else dns_resolver(hostname, default_port)
    if not resolved_ips:
        raise UnsafeFeedURLError(f"DNS lookup returned no addresses for {hostname!r}")

    for ip in resolved_ips:
        if not is_public_ip(ip):
            raise UnsafeFeedURLError(
                f"Resolved address for {hostname!r} is not globally routable (blocked by SSRF policy)"
            )

    return url


class _PlainTextHTMLStripper(HTMLParser):
    """Strip all HTML tags while discarding script/style block contents."""

    _SKIP_TAGS = {"script", "style", "iframe", "object", "embed", "noscript"}

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self._chunks: list[str] = []
        self._skip_depth = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag.lower() in self._SKIP_TAGS:
            self._skip_depth += 1
        elif tag.lower() in {"p", "br", "div", "li", "tr", "h1", "h2", "h3", "h4"}:
            self._chunks.append(" ")

    def handle_endtag(self, tag: str) -> None:
        if tag.lower() in self._SKIP_TAGS and self._skip_depth > 0:
            self._skip_depth -= 1

    def handle_data(self, data: str) -> None:
        if self._skip_depth == 0:
            self._chunks.append(data)

    def get_text(self) -> str:
        return _WHITESPACE_RE.sub(" ", "".join(self._chunks)).strip()


def sanitise_text(raw: str | None, max_length: int = 10_000) -> str | None:
    """Convert untrusted feed HTML/text into safe, tag-free plain text."""
    if raw is None:
        return None
    stripper = _PlainTextHTMLStripper()
    stripper.feed(raw)
    stripper.close()
    cleaned = stripper.get_text()
    if not cleaned:
        return None
    return cleaned[:max_length]


def escape_html(raw: str | None) -> str:
    """Escape untrusted text for safe HTML rendering."""
    return html.escape(raw or "", quote=True)


def sanitise_article_url(raw: str | None) -> str | None:
    """Permit only valid http(s) article URLs; reject javascript:, data:, file:, etc."""
    if not raw:
        return None
    candidate = raw.strip()
    if not candidate or any(ch in candidate for ch in ("\r", "\n", "\x00")):
        return None
    parsed = urlsplit(candidate)
    if parsed.scheme.lower() not in {"http", "https"} or not parsed.hostname:
        return None
    return candidate


def redact_database_url(message: str, database_url: str | None) -> str:
    """Ensure credentials from DATABASE_URL never appear in logs or HTTP error bodies."""
    redacted = message
    if database_url:
        redacted = redacted.replace(database_url, "<redacted-database-url>")
        parsed = urlsplit(database_url)
        if parsed.password:
            redacted = redacted.replace(parsed.password, "<redacted>")
    return redacted


def authenticate_reviewer(authorization: str | None, settings: GatewaySettings) -> str:
    """Validate Bearer token using constant-time comparison and return reviewer identity."""
    if not settings.reviewer_tokens:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Reviewer authentication is not configured (REVIEWER_TOKENS is empty)",
            headers={"WWW-Authenticate": "Bearer"},
        )

    if not authorization:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing Authorization Bearer token",
            headers={"WWW-Authenticate": "Bearer"},
        )

    parts = authorization.strip().split(" ", 1)
    if len(parts) != 2 or parts[0].lower() != "bearer" or not parts[1].strip():
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid Authorization header; expected 'Bearer <token>'",
            headers={"WWW-Authenticate": "Bearer"},
        )

    presented = parts[1].strip()
    matched_identity: str | None = None
    for configured_token, identity in settings.reviewer_tokens.items():
        if hmac.compare_digest(presented, configured_token):
            matched_identity = identity

    if matched_identity is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid reviewer token",
            headers={"WWW-Authenticate": "Bearer"},
        )

    return matched_identity
