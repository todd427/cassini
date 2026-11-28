"""Shared pytest fixtures, feed payloads, mock HTTP transport, and fake PostGIS repo."""

from __future__ import annotations

import ipaddress
from datetime import datetime
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient

from app.config import GatewaySettings
from app.db import DatabaseUnavailableError, DuplicateObservationError
from app.fetcher import FeedFetcher
from app.main import create_app
from app.models import DatabaseHealth, NormalisedEntry, SavedObservation
from app.pending_store import BoundedPendingStore
from app.security import IPAddress

VALID_RSS_XML = b"""<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0" xmlns:georss="http://www.georss.org/georss">
  <channel>
    <title>Met Eireann Weather Warnings</title>
    <link>https://www.met.ie/warnings</link>
    <description>Official weather and flood advisories</description>
    <item>
      <guid>met-warn-001</guid>
      <title>Status Orange Flood Warning &lt;script&gt;alert(1)&lt;/script&gt;</title>
      <link>https://www.met.ie/warnings/orange-001</link>
      <description>&lt;p&gt;Heavy rainfall near &lt;b&gt;Lough Funshinagh&lt;/b&gt;.&lt;/p&gt;&lt;script&gt;evil()&lt;/script&gt;</description>
      <pubDate>Thu, 27 Nov 2026 08:30:00 GMT</pubDate>
      <category>flood_warning</category>
      <georss:featurename>Lough Funshinagh, Co. Roscommon</georss:featurename>
      <georss:point>53.516 -8.095</georss:point>
    </item>
    <item>
      <guid>met-warn-002</guid>
      <title>General Wind Advisory</title>
      <link>javascript:alert(1)</link>
      <description>Strong gusts expected across coastal counties.</description>
    </item>
  </channel>
</rss>
"""

VALID_ATOM_XML = b"""<?xml version="1.0" encoding="UTF-8"?>
<feed xmlns="http://www.w3.org/2005/Atom" xmlns:georss="http://www.georss.org/georss">
  <title>GDACS Emergency Alerts</title>
  <id>urn:gdacs:alerts</id>
  <updated>2026-11-27T10:00:00Z</updated>
  <entry>
    <id>gdacs-fl-9001</id>
    <title>River Shannon Flood Alert</title>
    <link href="https://www.gdacs.org/report.aspx?eventid=9001" rel="alternate" />
    <updated>2026-11-27T09:15:00Z</updated>
    <summary type="html">&lt;div&gt;Water levels rising near Athlone.&lt;/div&gt;</summary>
    <category term="flood" />
    <georss:point>53.4239 -7.9407</georss:point>
  </entry>
</feed>
"""

MALFORMED_XML = b"<rss><channel><item><title>Broken"
HTML_NOT_FEED = b"<html><body><h1>Not a feed</h1></body></html>"
NON_FEED_XML = b'<?xml version="1.0"?><note><to>Team</to><body>Hello</body></note>'
XXE_XML = b"""<?xml version="1.0"?>
<!DOCTYPE foo [ <!ENTITY xxe SYSTEM "file:///etc/passwd"> ]>
<rss version="2.0"><channel><title>&xxe;</title></channel></rss>
"""
BILLION_LAUGHS_XML = b"""<?xml version="1.0"?>
<!DOCTYPE lolz [
  <!ENTITY lol "lol">
  <!ENTITY lol2 "&lol;&lol;&lol;&lol;&lol;&lol;&lol;&lol;&lol;&lol;">
]>
<rss version="2.0"><channel><title>&lol2;</title></channel></rss>
"""


def mock_dns_resolver(hostname: str, _port: int) -> list[IPAddress]:
    """Deterministic DNS resolver for testing public and private SSRF cases."""
    mapping: dict[str, list[str]] = {
        "www.met.ie": ["93.184.216.34"],
        "met.ie": ["93.184.216.34"],
        "www.gdacs.org": ["93.184.216.35"],
        "rebind-loopback.met.ie": ["127.0.0.1"],
        "rebind-private.met.ie": ["10.0.0.12"],
        "rebind-metadata.met.ie": ["169.254.169.254"],
        "rebind-ipv6-local.met.ie": ["::1"],
        "rebind-cgnat.met.ie": ["100.64.0.5"],
        "evil.example.com": ["93.184.216.99"],
    }
    addrs = mapping.get(hostname.lower(), ["93.184.216.34"])
    return [ipaddress.ip_address(a) for a in addrs]


class FakeObservationRepository:
    """In-memory test double mirroring PostgreSQL/PostGIS uniqueness & failure behaviour."""

    def __init__(self, *, fail_db: bool = False) -> None:
        self.fail_db = fail_db
        self.records: list[SavedObservation] = []
        self.write_calls: int = 0
        self._checksum_keys: set[tuple[str, str]] = set()
        self._external_id_keys: set[tuple[str, str]] = set()

    def _check_available(self) -> None:
        if self.fail_db:
            raise DatabaseUnavailableError("Database connection failed: connection refused")

    def health_check(self) -> DatabaseHealth:
        if self.fail_db:
            return DatabaseHealth(connected=False, error="Database connection failed: connection refused")
        return DatabaseHealth(connected=True, postgis_version="3.4 USE_GEOS=1", table_exists=True)

    def inspect_schema(self) -> dict[str, Any]:
        self._check_available()
        return {"target_table": "rss_observations", "target_table_exists": True, "tables": []}

    def save_approved_observation(
        self,
        entry: NormalisedEntry,
        *,
        approved_by: str,
        approved_at: datetime,
    ) -> SavedObservation:
        self.write_calls += 1
        self._check_available()

        checksum_key = (entry.source_url, entry.content_sha256)
        if checksum_key in self._checksum_keys:
            raise DuplicateObservationError(
                "Observation already exists in the database (duplicate source + content checksum)"
            )
        if entry.external_id is not None:
            ext_key = (entry.source_url, entry.external_id)
            if ext_key in self._external_id_keys:
                raise DuplicateObservationError(
                    "Observation already exists in the database (duplicate source + external ID)"
                )

        saved = SavedObservation(
            **entry.model_dump(exclude={"approval_status"}),
            approval_status="approved",
            approved_at=approved_at,
            approved_by=approved_by,
        )
        self.records.append(saved)
        self._checksum_keys.add(checksum_key)
        if entry.external_id is not None:
            self._external_id_keys.add((entry.source_url, entry.external_id))
        return saved

    def list_observations(
        self,
        *,
        limit: int = 100,
        offset: int = 0,
        category: str | None = None,
        source_name: str | None = None,
    ) -> list[SavedObservation]:
        self._check_available()
        items = list(reversed(self.records))
        if category is not None:
            items = [i for i in items if i.category == category]
        if source_name is not None:
            items = [i for i in items if i.source_name == source_name]
        return items[offset : offset + limit]

    def list_geospatial_observations(
        self,
        *,
        limit: int = 500,
        offset: int = 0,
        category: str | None = None,
    ) -> list[SavedObservation]:
        self._check_available()
        items = [i for i in reversed(self.records) if i.geometry is not None]
        if category is not None:
            items = [i for i in items if i.category == category]
        return items[offset : offset + limit]


def make_mock_transport(routes: dict[str, httpx.Response | Exception]) -> httpx.MockTransport:
    def handler(request: httpx.Request) -> httpx.Response:
        target = routes.get(str(request.url))
        if target is None:
            return httpx.Response(404, text="Not Found")
        if isinstance(target, Exception):
            raise target
        return target

    return httpx.MockTransport(handler)


@pytest.fixture
def default_settings() -> GatewaySettings:
    return GatewaySettings(
        database_url="postgresql://user:supersecret@localhost:5432/criticallink",
        allowed_feed_domains=("met.ie", "gdacs.org"),
        allowed_feed_urls=(),
        allow_http_feeds=False,
        reviewer_tokens={
            "reviewer-token-alice": "alice@criticallink.org",
            "reviewer-token-bob": "bob@criticallink.org",
        },
        fetch_timeout_seconds=5.0,
        max_feed_bytes=100_000,
        max_redirects=3,
        max_pending_entries=50,
    )


@pytest.fixture
def fake_repo() -> FakeObservationRepository:
    return FakeObservationRepository()


@pytest.fixture
def gateway_factory(default_settings: GatewaySettings, fake_repo: FakeObservationRepository):
    def _build(
        routes: dict[str, httpx.Response | Exception] | None = None,
        *,
        settings: GatewaySettings | None = None,
        repo: FakeObservationRepository | None = None,
    ) -> tuple[TestClient, FakeObservationRepository, BoundedPendingStore]:
        cfg = settings or default_settings
        repository = repo or fake_repo
        default_routes: dict[str, httpx.Response | Exception] = {
            "https://www.met.ie/warningsxml/rss.xml": httpx.Response(
                200,
                content=VALID_RSS_XML,
                headers={"content-type": "application/rss+xml", "etag": '"v1"'},
            ),
            "https://www.gdacs.org/xml/rss.atom": httpx.Response(
                200,
                content=VALID_ATOM_XML,
                headers={"content-type": "application/atom+xml"},
            ),
        }
        if routes:
            default_routes.update(routes)

        fetcher = FeedFetcher(
            cfg,
            transport=make_mock_transport(default_routes),
            dns_resolver=mock_dns_resolver,
        )
        store = BoundedPendingStore(max_entries=cfg.max_pending_entries)
        app = create_app(
            settings=cfg,
            fetcher=fetcher,
            pending_store=store,
            repository=repository,
        )
        return TestClient(app), repository, store

    return _build
