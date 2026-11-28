# CriticalLink — RSS-to-PostGIS Gateway

Standalone REST API and minimal HTML review interface that retrieves approved RSS/Atom feeds, converts their entries into canonical JSON for human review, and writes **only explicitly confirmed** records into an existing PostgreSQL/PostGIS database (SRID 4326).

No observations are written to PostgreSQL during feed fetching, review, editing, or rejection.

---

## Architecture & Workflow

1. **Fetch (`POST /feeds/fetch`)**: Validates the URL against an approved source allowlist and SSRF rules, retrieves the RSS/Atom payload with HTTPX (timeout + streaming size cap + re-validated redirects), safely parses untrusted XML, and stores normalised JSON entries in a bounded in-memory pending queue (`persisted: false`).
2. **Review & Amend (`GET /pending`, `PATCH /pending/{id}`, or HTML UI at `/`)**: Reviewers inspect the normalised JSON and optionally add/amend `category`, `geographic_description`, `geometry` (WGS84 GeoJSON), or `metadata`. Missing fields remain `null` — geographic coordinates are never invented.
3. **Explicit Confirmation (`POST /pending/{id}/approve` or `/reject`)**:
   - **Approve** (authenticated reviewer Bearer token required): Executes a transactional, parameterised `INSERT` into PostgreSQL/PostGIS (`SRID 4326`) with UTC `approved_at`, `approved_by`, SHA-256 checksum, JSONB provenance metadata, and duplicate detection (`409 Conflict`).
   - **Reject** (authenticated reviewer Bearer token required): Discards the pending item with zero database writes.
4. **Consume (`GET /observations`, `GET /observations/geojson`)**: Downstream CriticalLink services read saved observations as JSON or RFC 7946 GeoJSON `FeatureCollection`.

---

## API Endpoints

| Method | Endpoint | Auth Required | Purpose |
|---|---|---|---|
| `GET` | `/` | No | Minimal HTML human-review interface |
| `GET` | `/health` | No | API and PostgreSQL/PostGIS health check (`200` ok / `503` degraded) |
| `POST` | `/feeds/fetch` | Optional (`REQUIRE_AUTH_FOR_FETCH`) | Retrieve & normalise an approved RSS/Atom feed into temporary pending queue |
| `GET` | `/pending` | No | List entries awaiting confirmation (`?status=pending\|approved\|rejected\|all`) |
| `PATCH` | `/pending/{id}` | Bearer Token | Amend classification, geographic description, GeoJSON geometry, or metadata |
| `POST` | `/pending/{id}/approve` | Bearer Token | Confirm and transactionally write to PostgreSQL/PostGIS |
| `POST` | `/pending/{id}/reject` | Bearer Token | Discard pending entry (no DB write) |
| `GET` | `/observations` | No | Retrieve confirmed observations from PostgreSQL |
| `GET` | `/observations/geojson` | No | Retrieve saved geospatial observations as GeoJSON `FeatureCollection` |
| `GET` | `/docs` / `/openapi.json` | No | Interactive Swagger UI and OpenAPI 3 schema |

---

## Installation & Local Setup

```bash
cd rss_gateway
python3.12 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
# Edit .env with your DATABASE_URL, ALLOWED_FEED_DOMAINS, and REVIEWER_TOKENS
```

### 1. Inspect Existing Database Schema First

Before creating or changing any table, inspect the team's existing PostgreSQL/PostGIS database (read-only):

```bash
python scripts/inspect_schema.py
```

This prints installed extensions (including PostGIS), existing tables, columns, and registered `geometry_columns` without modifying anything.

### 2. Apply Proposed Migration (After Team Approval)

If no suitable observations table exists, review and apply the proposed migration [`migrations/001_create_rss_observations.sql`](migrations/001_create_rss_observations.sql):

```bash
psql "$DATABASE_URL" -f migrations/001_create_rss_observations.sql
```

The migration creates only `rss_observations` with:
- `UUID` primary key
- UTC `TIMESTAMPTZ` columns (`published_at`, `retrieved_at`, `approved_at`, `created_at`)
- `GEOMETRY(Geometry, 4326)` column with `GiST` spatial index
- `JSONB` `metadata` column (with GIN index) preserving source provenance
- Unique indexes on `(source_url, content_sha256)` and `(source_url, external_id)` for duplicate detection
- No modifications to unrelated tables

### 3. Run the Gateway

```bash
uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
```

- HTML Review Interface: `http://127.0.0.1:8000/`
- OpenAPI Swagger UI: `http://127.0.0.1:8000/docs`
- OpenAPI JSON Schema: `http://127.0.0.1:8000/openapi.json`

---

## Running with Docker

```bash
cd rss_gateway
docker build -t criticallink-rss-gateway:0.1.0 .
docker run --rm -p 8000:8000 --env-file .env criticallink-rss-gateway:0.1.0
```

---

## Example `curl` Commands

Set convenience variables:

```bash
export GATEWAY="http://127.0.0.1:8000"
export TOKEN="replace-with-strong-random-token"
```

### Health Check

```bash
curl -sS "$GATEWAY/health" | jq .
```

### Fetch an Approved RSS or Atom Feed

```bash
curl -sS -X POST "$GATEWAY/feeds/fetch" \
  -H "Content-Type: application/json" \
  -d '{
    "url": "https://www.met.ie/warningsxml/rss.xml",
    "source_name": "Met Éireann Warnings"
  }' | jq .
```

### List Pending Entries Awaiting Human Confirmation

```bash
curl -sS "$GATEWAY/pending" | jq .
```

### Amend Classification and Add WGS84 GeoJSON Location (`PATCH`)

```bash
ENTRY_ID="<uuid-from-pending>"

curl -sS -X PATCH "$GATEWAY/pending/$ENTRY_ID" \
  -H "Authorization: Bearer $TOKEN" \
  -H "Content-Type: application/json" \
  -d '{
    "category": "flood_warning",
    "geographic_description": "Lough Funshinagh, Co. Roscommon",
    "geometry": {
      "type": "Point",
      "coordinates": [-8.095, 53.516]
    }
  }' | jq .
```

### Explicitly Approve and Persist to PostgreSQL/PostGIS

```bash
curl -sS -X POST "$GATEWAY/pending/$ENTRY_ID/approve" \
  -H "Authorization: Bearer $TOKEN" | jq .
```

### Reject a Pending Entry (No Database Write)

```bash
OTHER_ID="<another-uuid-from-pending>"

curl -sS -X POST "$GATEWAY/pending/$OTHER_ID/reject" \
  -H "Authorization: Bearer $TOKEN" | jq .
```

### Retrieve Saved Observations (JSON & GeoJSON)

```bash
# JSON list
curl -sS "$GATEWAY/observations?limit=25" | jq .

# RFC 7946 GeoJSON FeatureCollection
curl -sS "$GATEWAY/observations/geojson" | jq .
```

---

## Security Controls

- **Fail-closed source allowlist**: Only feeds matching `ALLOWED_FEED_DOMAINS` or `ALLOWED_FEED_URLS` may be fetched.
- **SSRF & redirect protection**: Blocks non-HTTP(S) schemes, embedded credentials, non-standard ports, localhost/internal hostnames, and private/loopback/link-local/CGNAT/metadata IPs (`127.0.0.0/8`, `10.0.0.0/8`, `172.16.0.0/12`, `192.168.0.0/16`, `169.254.0.0/16`, `::1`, `fe80::/10`, etc.). Automatic redirects are disabled; every redirect hop is re-validated against both the allowlist and SSRF DNS checks.
- **Timeouts & size caps**: Enforces `FETCH_TIMEOUT_SECONDS` and streaming `MAX_FEED_BYTES` limits.
- **Safe untrusted XML parsing**: Rejects `<!DOCTYPE` and `<!ENTITY` declarations (blocking XXE and entity-expansion attacks) and validates XML with `defusedxml` before `feedparser` normalisation.
- **HTML sanitisation & safe UI rendering**: Strips HTML tags and `<script>`/`<style>` blocks during normalisation, rejects `javascript:`/`data:` links, and renders all fields via DOM `textContent` in the review UI.
- **Parameterised SQL & transactional writes**: All psycopg 3 queries use parameterised placeholders and explicit transactions; database credentials are never hardcoded and are redacted from error messages.
- **Authenticated approval**: Constant-time Bearer token verification (`REVIEWER_TOKENS`) records authenticated `approved_by` on every persisted observation.

---

## Running Automated Tests

```bash
cd rss_gateway
pytest -v tests/
```

To also run the optional live PostgreSQL/PostGIS integration test against a test database (ensure migration `001_create_rss_observations.sql` has been applied to that test database):

```bash
TEST_DATABASE_URL="postgresql://user:pass@localhost:5432/criticallink_test" \
  pytest -v -m integration tests/
```
