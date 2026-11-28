-- =============================================================================
-- Proposed Migration 001: Create rss_observations table (PostgreSQL / PostGIS)
-- =============================================================================
-- IMPORTANT:
--   1. Inspect the existing CriticalLink database schema BEFORE applying:
--        python scripts/inspect_schema.py
--   2. This migration ONLY creates a dedicated `rss_observations` table and its
--      indexes. It does NOT alter or drop any existing tables.
--   3. Obtain team approval before running against shared environments.
-- =============================================================================

BEGIN;

-- Ensure PostGIS is enabled (skip or run as superuser if already installed)
CREATE EXTENSION IF NOT EXISTS postgis;

CREATE TABLE IF NOT EXISTS rss_observations (
    id                      UUID PRIMARY KEY,
    source_name             TEXT,
    source_url              TEXT NOT NULL,
    external_id             TEXT,
    title                   TEXT,
    description             TEXT,
    article_url             TEXT,
    published_at            TIMESTAMPTZ,
    retrieved_at            TIMESTAMPTZ NOT NULL,
    category                TEXT,
    geographic_description  TEXT,
    geom                    GEOMETRY(Geometry, 4326),
    content_sha256          CHAR(64) NOT NULL,
    approval_status         TEXT NOT NULL DEFAULT 'approved'
                            CHECK (approval_status = 'approved'),
    approved_at             TIMESTAMPTZ NOT NULL,
    approved_by             TEXT NOT NULL,
    metadata                JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at              TIMESTAMPTZ NOT NULL DEFAULT NOW(),

    -- Basic integrity checks
    CONSTRAINT chk_rss_observations_sha256_hex
        CHECK (content_sha256 ~ '^[0-9a-f]{64}$'),
    CONSTRAINT chk_rss_observations_geom_srid
        CHECK (geom IS NULL OR ST_SRID(geom) = 4326)
);

-- GiST spatial index on PostGIS geometry (SRID 4326)
CREATE INDEX IF NOT EXISTS idx_rss_observations_geom
    ON rss_observations USING GIST (geom);

-- Duplicate detection: prevent saving the same normalised item twice from a source
CREATE UNIQUE INDEX IF NOT EXISTS uq_rss_observations_source_checksum
    ON rss_observations (source_url, content_sha256);

-- Duplicate detection: prevent saving duplicate external entry IDs per feed source
CREATE UNIQUE INDEX IF NOT EXISTS uq_rss_observations_source_external_id
    ON rss_observations (source_url, external_id)
    WHERE external_id IS NOT NULL;

-- Operational query indexes
CREATE INDEX IF NOT EXISTS idx_rss_observations_approved_at
    ON rss_observations (approved_at DESC);

CREATE INDEX IF NOT EXISTS idx_rss_observations_category
    ON rss_observations (category)
    WHERE category IS NOT NULL;

CREATE INDEX IF NOT EXISTS idx_rss_observations_metadata_gin
    ON rss_observations USING GIN (metadata);

COMMENT ON TABLE rss_observations IS
    'Human-confirmed RSS/Atom observations ingested via CriticalLink RSS-to-PostGIS Gateway.';

COMMIT;
