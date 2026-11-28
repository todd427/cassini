"""Safe asynchronous HTTPX feed retrieval with SSRF-checked redirects, timeouts, and size caps."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from urllib.parse import urljoin

import httpx

from .config import GatewaySettings
from .security import DNSResolver, default_dns_resolver, validate_feed_url

_REDIRECT_STATUSES = {301, 302, 303, 307, 308}


class FeedFetchError(RuntimeError):
    """Raised when retrieving a remote feed fails (timeout, HTTP error, size limit, redirects)."""

    def __init__(self, message: str, status_code: int = 502) -> None:
        super().__init__(message)
        self.status_code = status_code


@dataclass(frozen=True)
class FetchedFeed:
    """Raw feed bytes and HTTP provenance returned by FeedFetcher."""

    requested_url: str
    final_url: str
    content: bytes
    content_type: str | None
    status_code: int
    etag: str | None
    last_modified: str | None
    retrieved_at: datetime


class FeedFetcher:
    """Retrieves RSS/Atom feeds via HTTPX with strict SSRF, redirect, timeout, and size guards."""

    def __init__(
        self,
        settings: GatewaySettings,
        *,
        transport: httpx.AsyncBaseTransport | None = None,
        dns_resolver: DNSResolver = default_dns_resolver,
    ) -> None:
        self._settings = settings
        self._transport = transport
        self._dns_resolver = dns_resolver

    async def fetch(self, url: str) -> FetchedFeed:
        """Validate and fetch the feed URL, re-validating every redirect hop."""
        requested_url = validate_feed_url(url, self._settings, dns_resolver=self._dns_resolver)
        current_url = requested_url

        timeout = httpx.Timeout(
            timeout=self._settings.fetch_timeout_seconds,
            connect=self._settings.fetch_timeout_seconds,
        )
        headers = {
            "User-Agent": self._settings.user_agent,
            "Accept": "application/rss+xml, application/atom+xml, application/xml, text/xml;q=0.9, */*;q=0.1",
        }

        async with httpx.AsyncClient(
            timeout=timeout,
            follow_redirects=False,
            transport=self._transport,
        ) as client:
            for hop in range(self._settings.max_redirects + 1):
                try:
                    async with client.stream("GET", current_url, headers=headers) as response:
                        if response.status_code in _REDIRECT_STATUSES:
                            location = response.headers.get("location")
                            if not location:
                                raise FeedFetchError(
                                    f"Redirect response ({response.status_code}) missing Location header",
                                    status_code=502,
                                )
                            if hop >= self._settings.max_redirects:
                                raise FeedFetchError(
                                    f"Exceeded maximum redirects ({self._settings.max_redirects})",
                                    status_code=502,
                                )
                            next_url = urljoin(current_url, location.strip())
                            current_url = validate_feed_url(
                                next_url, self._settings, dns_resolver=self._dns_resolver
                            )
                            continue

                        if response.status_code >= 400:
                            raise FeedFetchError(
                                f"Upstream feed returned HTTP {response.status_code}",
                                status_code=502,
                            )

                        content_length_hdr = response.headers.get("content-length")
                        if content_length_hdr is not None:
                            try:
                                declared_len = int(content_length_hdr)
                            except ValueError:
                                declared_len = -1
                            if declared_len > self._settings.max_feed_bytes:
                                raise FeedFetchError(
                                    f"Feed exceeds maximum allowed size of {self._settings.max_feed_bytes} bytes",
                                    status_code=413,
                                )

                        buf = bytearray()
                        async for chunk in response.aiter_bytes():
                            buf.extend(chunk)
                            if len(buf) > self._settings.max_feed_bytes:
                                raise FeedFetchError(
                                    f"Feed exceeded maximum allowed size of {self._settings.max_feed_bytes} bytes",
                                    status_code=413,
                                )

                        return FetchedFeed(
                            requested_url=requested_url,
                            final_url=current_url,
                            content=bytes(buf),
                            content_type=response.headers.get("content-type"),
                            status_code=response.status_code,
                            etag=response.headers.get("etag"),
                            last_modified=response.headers.get("last-modified"),
                            retrieved_at=datetime.now(timezone.utc),
                        )
                except httpx.TimeoutException as exc:
                    raise FeedFetchError(
                        f"Feed retrieval timed out after {self._settings.fetch_timeout_seconds}s",
                        status_code=504,
                    ) from exc
                except httpx.HTTPError as exc:
                    raise FeedFetchError(f"Failed to retrieve feed: {exc}", status_code=502) from exc

        raise FeedFetchError("Feed retrieval failed after redirects", status_code=502)
