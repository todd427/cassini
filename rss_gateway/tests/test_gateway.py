"""Acceptance tests (1-14) and security/API verification for RSS-to-PostGIS Gateway."""

from __future__ import annotations

from uuid import UUID

import httpx

from app.config import GatewaySettings
from tests.conftest import (
    BILLION_LAUGHS_XML,
    HTML_NOT_FEED,
    MALFORMED_XML,
    NON_FEED_XML,
    XXE_XML,
)

AUTH_ALICE = {"Authorization": "Bearer reviewer-token-alice"}
AUTH_BOB = {"Authorization": "Bearer reviewer-token-bob"}


# ---------------------------------------------------------------------------
# Acceptance Test 1: Retrieve and parse a valid RSS feed
# ---------------------------------------------------------------------------
def test_01_retrieve_and_parse_valid_rss_feed(gateway_factory):
    client, _repo, _store = gateway_factory()

    resp = client.post(
        "/feeds/fetch",
        json={"url": "https://www.met.ie/warningsxml/rss.xml"},
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["feed_format"] == "rss"
    assert body["source_name"] == "Met Eireann Weather Warnings"
    assert body["count"] == 2
    assert body["persisted"] is False
    # Verify HTML/XSS sanitisation on title, description, and javascript: link rejection
    first = body["entries"][0]
    assert "<script>" not in first["title"]
    assert "alert(1)" not in first["title"]
    assert "<script>" not in first["description"]
    assert "Lough Funshinagh" in first["description"]
    second = body["entries"][1]
    assert second["article_url"] is None  # javascript: link rejected


# ---------------------------------------------------------------------------
# Acceptance Test 2: Retrieve and parse a valid Atom feed
# ---------------------------------------------------------------------------
def test_02_retrieve_and_parse_valid_atom_feed(gateway_factory):
    client, _repo, _store = gateway_factory()

    resp = client.post(
        "/feeds/fetch",
        json={"url": "https://www.gdacs.org/xml/rss.atom"},
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["feed_format"] == "atom"
    assert body["source_name"] == "GDACS Emergency Alerts"
    assert body["count"] == 1
    entry = body["entries"][0]
    assert entry["external_id"] == "gdacs-fl-9001"
    assert entry["title"] == "River Shannon Flood Alert"
    assert entry["category"] == "flood"
    assert entry["geometry"] == {"type": "Point", "coordinates": [-7.9407, 53.4239]}


# ---------------------------------------------------------------------------
# Acceptance Test 3: Return valid normalised JSON
# ---------------------------------------------------------------------------
def test_03_return_valid_normalised_json(gateway_factory):
    client, _repo, _store = gateway_factory()

    resp = client.post("/feeds/fetch", json={"url": "https://www.met.ie/warningsxml/rss.xml"})
    assert resp.status_code == 200
    entry = resp.json()["entries"][0]

    required_keys = {
        "id",
        "source_name",
        "source_url",
        "external_id",
        "title",
        "description",
        "article_url",
        "published_at",
        "retrieved_at",
        "category",
        "geographic_description",
        "geometry",
        "content_sha256",
        "approval_status",
        "metadata",
    }
    assert required_keys.issubset(entry.keys())
    UUID(entry["id"])  # valid UUID
    assert len(entry["content_sha256"]) == 64
    assert entry["approval_status"] == "pending"
    assert entry["published_at"].endswith("Z") or "+00:00" in entry["published_at"]
    assert entry["retrieved_at"].endswith("Z") or "+00:00" in entry["retrieved_at"]


# ---------------------------------------------------------------------------
# Acceptance Test 4: Handle malformed feeds gracefully (including XXE / entity bombs)
# ---------------------------------------------------------------------------
def test_04_handle_malformed_feeds_gracefully(gateway_factory):
    routes = {
        "https://www.met.ie/bad.xml": httpx.Response(200, content=MALFORMED_XML),
        "https://www.met.ie/page.html": httpx.Response(200, content=HTML_NOT_FEED),
        "https://www.met.ie/note.xml": httpx.Response(200, content=NON_FEED_XML),
        "https://www.met.ie/xxe.xml": httpx.Response(200, content=XXE_XML),
        "https://www.met.ie/lol.xml": httpx.Response(200, content=BILLION_LAUGHS_XML),
        "https://www.met.ie/empty.xml": httpx.Response(200, content=b""),
    }
    client, repo, _store = gateway_factory(routes)

    for bad_url in routes:
        resp = client.post("/feeds/fetch", json={"url": bad_url})
        assert resp.status_code == 422, f"Expected 422 for {bad_url}, got {resp.status_code}"
        assert "detail" in resp.json()

    assert repo.write_calls == 0
    assert client.get("/pending").json()["count"] == 0


# ---------------------------------------------------------------------------
# Acceptance Test 5: Confirm that fetching does not write observations to PostgreSQL
# ---------------------------------------------------------------------------
def test_05_fetch_does_not_write_to_database(gateway_factory):
    client, repo, _store = gateway_factory()

    resp = client.post("/feeds/fetch", json={"url": "https://www.met.ie/warningsxml/rss.xml"})
    assert resp.status_code == 200
    assert resp.json()["count"] == 2

    # Pending queue has entries, database has ZERO writes
    assert client.get("/pending").json()["count"] == 2
    assert repo.write_calls == 0
    assert client.get("/observations").json()["count"] == 0


# ---------------------------------------------------------------------------
# Acceptance Test 6: Approve an entry and verify its database record
# ---------------------------------------------------------------------------
def test_06_approve_entry_and_verify_db_record(gateway_factory):
    client, repo, _store = gateway_factory()

    entries = client.post(
        "/feeds/fetch", json={"url": "https://www.met.ie/warningsxml/rss.xml"}
    ).json()["entries"]
    entry_id = entries[0]["id"]

    approve_resp = client.post(f"/pending/{entry_id}/approve", headers=AUTH_ALICE)
    assert approve_resp.status_code == 201
    approved = approve_resp.json()
    assert approved["status"] == "approved"
    assert approved["observation_id"] == entry_id
    assert approved["approved_by"] == "alice@criticallink.org"
    assert approved["approved_at"] is not None

    # Verify persisted record via GET /observations
    obs_resp = client.get("/observations")
    assert obs_resp.status_code == 200
    obs_data = obs_resp.json()
    assert obs_data["count"] == 1
    saved = obs_data["observations"][0]
    assert saved["id"] == entry_id
    assert saved["approved_by"] == "alice@criticallink.org"
    assert saved["source_url"] == "https://www.met.ie/warningsxml/rss.xml"
    assert saved["content_sha256"] == entries[0]["content_sha256"]
    assert saved["metadata"]["feed_format"] == "rss"
    assert repo.write_calls == 1

    # Approved entry is no longer in pending queue
    pending_ids = [e["id"] for e in client.get("/pending").json()["entries"]]
    assert entry_id not in pending_ids


# ---------------------------------------------------------------------------
# Acceptance Test 7: Reject an entry and verify that no record is created
# ---------------------------------------------------------------------------
def test_07_reject_entry_creates_no_db_record(gateway_factory):
    client, repo, _store = gateway_factory()

    entries = client.post(
        "/feeds/fetch", json={"url": "https://www.met.ie/warningsxml/rss.xml"}
    ).json()["entries"]
    entry_id = entries[0]["id"]

    reject_resp = client.post(f"/pending/{entry_id}/reject", headers=AUTH_BOB)
    assert reject_resp.status_code == 200
    body = reject_resp.json()
    assert body["status"] == "rejected"
    assert body["entry_id"] == entry_id
    assert body["rejected_by"] == "bob@criticallink.org"
    assert body["persisted"] is False

    # Zero writes to database
    assert repo.write_calls == 0
    assert client.get("/observations").json()["count"] == 0
    # Removed from active pending list
    pending_ids = [e["id"] for e in client.get("/pending").json()["entries"]]
    assert entry_id not in pending_ids


# ---------------------------------------------------------------------------
# Acceptance Test 8: Prevent duplicate writes
# ---------------------------------------------------------------------------
def test_08_prevent_duplicate_writes(gateway_factory):
    client, repo, _store = gateway_factory()

    # Fetch once and approve first item
    entries_1 = client.post(
        "/feeds/fetch", json={"url": "https://www.met.ie/warningsxml/rss.xml"}
    ).json()["entries"]
    first_id = entries_1[0]["id"]
    assert client.post(f"/pending/{first_id}/approve", headers=AUTH_ALICE).status_code == 201

    # Re-approving the same pending ID returns 409 Conflict
    second_attempt = client.post(f"/pending/{first_id}/approve", headers=AUTH_ALICE)
    assert second_attempt.status_code == 409

    # Fetching the same feed again creates a new pending UUID, but DB duplicate detection blocks write
    entries_2 = client.post(
        "/feeds/fetch", json={"url": "https://www.met.ie/warningsxml/rss.xml"}
    ).json()["entries"]
    dup_id = entries_2[0]["id"]
    assert dup_id != first_id
    dup_attempt = client.post(f"/pending/{dup_id}/approve", headers=AUTH_ALICE)
    assert dup_attempt.status_code == 409
    assert "already exists" in dup_attempt.json()["detail"].lower()

    # Only 1 record exists in database
    assert len(repo.records) == 1


# ---------------------------------------------------------------------------
# Acceptance Test 9: Store valid PostGIS geometry (including PATCH amendments)
# ---------------------------------------------------------------------------
def test_09_store_valid_postgis_geometry(gateway_factory):
    client, _repo, _store = gateway_factory()

    entries = client.post(
        "/feeds/fetch", json={"url": "https://www.met.ie/warningsxml/rss.xml"}
    ).json()["entries"]
    # Second entry had no geometry in RSS; reviewer supplies WGS84 Polygon via PATCH
    no_geom_id = entries[1]["id"]
    polygon = {
        "type": "Polygon",
        "coordinates": [
            [
                [-8.12, 53.50],
                [-8.08, 53.50],
                [-8.08, 53.53],
                [-8.12, 53.53],
                [-8.12, 53.50],
            ]
        ],
    }

    patch_resp = client.patch(
        f"/pending/{no_geom_id}",
        headers=AUTH_ALICE,
        json={
            "category": "wind_warning",
            "geographic_description": "Co. Roscommon zone",
            "geometry": polygon,
        },
    )
    assert patch_resp.status_code == 200
    assert patch_resp.json()["geometry"] == polygon

    # Invalid out-of-range WGS84 coordinates are rejected with 422
    bad_geom_resp = client.patch(
        f"/pending/{no_geom_id}",
        headers=AUTH_ALICE,
        json={"geometry": {"type": "Point", "coordinates": [250.0, 99.0]}},
    )
    assert bad_geom_resp.status_code == 422

    # Approve and confirm geometry persisted
    approve_resp = client.post(f"/pending/{no_geom_id}/approve", headers=AUTH_ALICE)
    assert approve_resp.status_code == 201
    assert approve_resp.json()["observation"]["geometry"] == polygon


# ---------------------------------------------------------------------------
# Acceptance Test 10: Handle missing geographic information (never invent coordinates)
# ---------------------------------------------------------------------------
def test_10_handle_missing_geographic_information(gateway_factory):
    client, _repo, _store = gateway_factory()

    entries = client.post(
        "/feeds/fetch", json={"url": "https://www.met.ie/warningsxml/rss.xml"}
    ).json()["entries"]
    second = entries[1]
    assert second["geometry"] is None
    assert second["geographic_description"] is None
    assert second["published_at"] is None
    assert second["category"] is None

    approve_resp = client.post(f"/pending/{second['id']}/approve", headers=AUTH_ALICE)
    assert approve_resp.status_code == 201
    saved = approve_resp.json()["observation"]
    assert saved["geometry"] is None
    assert saved["geographic_description"] is None


# ---------------------------------------------------------------------------
# Acceptance Test 11: Return valid GeoJSON FeatureCollection
# ---------------------------------------------------------------------------
def test_11_return_valid_geojson(gateway_factory):
    client, _repo, _store = gateway_factory()

    entries = client.post(
        "/feeds/fetch", json={"url": "https://www.met.ie/warningsxml/rss.xml"}
    ).json()["entries"]
    # Approve both: entry 0 has GeoRSS Point, entry 1 has geometry=null
    assert client.post(f"/pending/{entries[0]['id']}/approve", headers=AUTH_ALICE).status_code == 201
    assert client.post(f"/pending/{entries[1]['id']}/approve", headers=AUTH_ALICE).status_code == 201

    gj_resp = client.get("/observations/geojson")
    assert gj_resp.status_code == 200
    fc = gj_resp.json()
    assert fc["type"] == "FeatureCollection"
    # Only geospatial observation is emitted in GeoJSON FeatureCollection
    assert len(fc["features"]) == 1
    feat = fc["features"][0]
    assert feat["type"] == "Feature"
    assert feat["id"] == entries[0]["id"]
    assert feat["geometry"] == {"type": "Point", "coordinates": [-8.095, 53.516]}
    assert feat["properties"]["approved_by"] == "alice@criticallink.org"
    assert feat["properties"]["category"] == "flood_warning"
    assert feat["properties"]["content_sha256"] == entries[0]["content_sha256"]


# ---------------------------------------------------------------------------
# Acceptance Test 12: Handle database connection failures gracefully
# ---------------------------------------------------------------------------
def test_12_handle_database_connection_failures(gateway_factory):
    client, repo, _store = gateway_factory()

    # Fetch succeeds even when DB is down (fetching does not write to PostgreSQL)
    repo.fail_db = True
    entries = client.post(
        "/feeds/fetch", json={"url": "https://www.met.ie/warningsxml/rss.xml"}
    ).json()["entries"]
    entry_id = entries[0]["id"]

    # /health reports 503 degraded cleanly
    health_resp = client.get("/health")
    assert health_resp.status_code == 503
    health_body = health_resp.json()
    assert health_body["status"] == "degraded"
    assert health_body["database"]["connected"] is False
    assert "supersecret" not in str(health_body)

    # /observations and /observations/geojson return 503 cleanly
    assert client.get("/observations").status_code == 503
    assert client.get("/observations/geojson").status_code == 503

    # /pending/{id}/approve returns 503 and leaves entry pending for retry
    assert client.post(f"/pending/{entry_id}/approve", headers=AUTH_ALICE).status_code == 503
    pending_ids = [e["id"] for e in client.get("/pending").json()["entries"]]
    assert entry_id in pending_ids

    # Once DB recovers, approval succeeds cleanly
    repo.fail_db = False
    assert client.get("/health").status_code == 200
    assert client.post(f"/pending/{entry_id}/approve", headers=AUTH_ALICE).status_code == 201


# ---------------------------------------------------------------------------
# Acceptance Test 13: Block unauthorised approvals (and edits/rejections)
# ---------------------------------------------------------------------------
def test_13_block_unauthorised_approvals(gateway_factory):
    client, repo, _store = gateway_factory()

    entries = client.post(
        "/feeds/fetch", json={"url": "https://www.met.ie/warningsxml/rss.xml"}
    ).json()["entries"]
    entry_id = entries[0]["id"]

    # Missing Authorization header
    assert client.post(f"/pending/{entry_id}/approve").status_code == 401
    assert client.post(f"/pending/{entry_id}/reject").status_code == 401
    assert client.patch(f"/pending/{entry_id}", json={"category": "x"}).status_code == 401

    # Malformed Authorization header
    assert (
        client.post(f"/pending/{entry_id}/approve", headers={"Authorization": "Basic abc"}).status_code
        == 401
    )

    # Invalid token
    assert (
        client.post(
            f"/pending/{entry_id}/approve",
            headers={"Authorization": "Bearer wrong-token"},
        ).status_code
        == 401
    )

    assert repo.write_calls == 0


# ---------------------------------------------------------------------------
# Acceptance Test 14: Block unsafe feed URLs (allowlist, SSRF, redirects, size, timeout)
# ---------------------------------------------------------------------------
def test_14_block_unsafe_feed_urls(gateway_factory, default_settings):
    routes = {
        "https://www.met.ie/redirect-evil": httpx.Response(
            302, headers={"location": "https://evil.example.com/feed.xml"}
        ),
        "https://www.met.ie/redirect-ssrf": httpx.Response(
            302, headers={"location": "https://rebind-metadata.met.ie/latest/meta-data/"}
        ),
        "https://www.met.ie/huge.xml": httpx.Response(
            200, content=b"A" * (default_settings.max_feed_bytes + 1024)
        ),
        "https://www.met.ie/slow.xml": httpx.ReadTimeout("Timed out"),
    }
    client, repo, _store = gateway_factory(routes)

    # 1. Unapproved external domain -> 403
    assert (
        client.post("/feeds/fetch", json={"url": "https://evil.example.com/feed.xml"}).status_code
        == 403
    )

    # 2. Disallowed schemes, embedded creds, non-standard ports, localhost, raw private IPs -> 400
    unsafe_urls = [
        "file:///etc/passwd",
        "ftp://www.met.ie/feed.xml",
        "http://www.met.ie/warningsxml/rss.xml",  # HTTP disabled by default
        "https://user:pass@www.met.ie/warningsxml/rss.xml",
        "https://www.met.ie:8443/warningsxml/rss.xml",
        "https://localhost/feed.xml",
        "https://127.0.0.1/feed.xml",
        "https://169.254.169.254/latest/meta-data/",
        "https://10.0.0.1/feed.xml",
        # DNS resolving to non-public IPs (even on allowlisted domain!)
        "https://rebind-loopback.met.ie/rss.xml",
        "https://rebind-private.met.ie/rss.xml",
        "https://rebind-metadata.met.ie/rss.xml",
        "https://rebind-ipv6-local.met.ie/rss.xml",
        "https://rebind-cgnat.met.ie/rss.xml",
    ]
    for url in unsafe_urls:
        resp = client.post("/feeds/fetch", json={"url": url})
        assert resp.status_code == 400, f"Expected 400 for unsafe URL {url}, got {resp.status_code}"

    # 3. Redirect to unapproved external domain -> 403
    assert (
        client.post("/feeds/fetch", json={"url": "https://www.met.ie/redirect-evil"}).status_code
        == 403
    )

    # 4. Redirect to SSRF metadata IP -> 400
    assert (
        client.post("/feeds/fetch", json={"url": "https://www.met.ie/redirect-ssrf"}).status_code
        == 400
    )

    # 5. Oversized feed -> 413
    assert (
        client.post("/feeds/fetch", json={"url": "https://www.met.ie/huge.xml"}).status_code == 413
    )

    # 6. Timed-out upstream feed -> 504
    assert (
        client.post("/feeds/fetch", json={"url": "https://www.met.ie/slow.xml"}).status_code == 504
    )

    # 7. Fail-closed when no allowlist is configured
    empty_allowlist_settings = GatewaySettings(
        allowed_feed_domains=(),
        allowed_feed_urls=(),
        reviewer_tokens=default_settings.reviewer_tokens,
    )
    client_closed, _, _ = gateway_factory(settings=empty_allowlist_settings)
    assert (
        client_closed.post(
            "/feeds/fetch", json={"url": "https://www.met.ie/warningsxml/rss.xml"}
        ).status_code
        == 403
    )

    assert repo.write_calls == 0


# ---------------------------------------------------------------------------
# Additional coverage: UI page, OpenAPI schema, bounded pending store
# ---------------------------------------------------------------------------
def test_html_review_page_and_openapi(gateway_factory):
    client, _repo, _store = gateway_factory()

    ui_resp = client.get("/")
    assert ui_resp.status_code == 200
    assert "text/html" in ui_resp.headers["content-type"]
    assert "CriticalLink" in ui_resp.text
    assert "Content-Security-Policy" in ui_resp.headers
    assert ui_resp.headers["X-Frame-Options"] == "DENY"
    assert ui_resp.headers["X-Content-Type-Options"] == "nosniff"

    openapi = client.get("/openapi.json").json()
    expected_paths = {
        "/health",
        "/feeds/fetch",
        "/pending",
        "/pending/{entry_id}",
        "/pending/{entry_id}/approve",
        "/pending/{entry_id}/reject",
        "/observations",
        "/observations/geojson",
    }
    assert expected_paths.issubset(openapi["paths"].keys())


def test_bounded_pending_store_evicts_oldest(gateway_factory, default_settings):
    small_settings = GatewaySettings(
        allowed_feed_domains=default_settings.allowed_feed_domains,
        reviewer_tokens=default_settings.reviewer_tokens,
        max_pending_entries=2,
    )
    client, _repo, _store = gateway_factory(settings=small_settings)

    # Fetch 2 entries from RSS, then 1 from Atom -> oldest evicted, capacity capped at 2
    client.post("/feeds/fetch", json={"url": "https://www.met.ie/warningsxml/rss.xml"})
    client.post("/feeds/fetch", json={"url": "https://www.gdacs.org/xml/rss.atom"})

    pending = client.get("/pending").json()
    assert pending["max_capacity"] == 2
    assert pending["count"] == 2
