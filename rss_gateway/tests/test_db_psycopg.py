"""Unit tests for psycopg 3 SQL generation, transactions, PostGIS SRID 4326, and error handling."""

from __future__ import annotations

import json
import os
from datetime import datetime, timezone
from typing import Any
from uuid import uuid4

import psycopg
import pytest
from psycopg import errors as pg_errors
from psycopg.types.json import Jsonb

from app.config import GatewaySettings
from app.db import (
    DatabaseUnavailableError,
    DuplicateObservationError,
    PostgresObservationRepository,
)
from app.models import GeoJSONGeometry, NormalisedEntry


class _FakeCursor:
    def __init__(self, *, rows: list[dict[str, Any]] | None = None, error: Exception | None = None):
        self.executed: list[tuple[Any, Any]] = []
        self._rows = list(rows or [])
        self._error = error

    def __enter__(self) -> "_FakeCursor":
        return self

    def __exit__(self, *args: Any) -> None:
        return None

    def execute(self, query: Any, params: Any = None) -> None:
        self.executed.append((query, params))
        if self._error is not None:
            raise self._error

    def fetchone(self) -> dict[str, Any] | None:
        return self._rows.pop(0) if self._rows else None

    def fetchall(self) -> list[dict[str, Any]]:
        out = list(self._rows)
        self._rows.clear()
        return out


class _FakeTransaction:
    def __init__(self, conn: "_FakeConnection") -> None:
        self._conn = conn

    def __enter__(self) -> "_FakeTransaction":
        self._conn.in_transaction = True
        self._conn.transaction_started = True
        return self

    def __exit__(self, exc_type: Any, exc: Any, tb: Any) -> None:
        self._conn.in_transaction = False
        if exc_type is not None:
            self._conn.rolled_back = True


class _FakeConnection:
    def __init__(self, cursor: _FakeCursor) -> None:
        self.cursor_obj = cursor
        self.in_transaction = False
        self.transaction_started = False
        self.rolled_back = False

    def __enter__(self) -> "_FakeConnection":
        return self

    def __exit__(self, *args: Any) -> None:
        return None

    def cursor(self) -> _FakeCursor:
        return self.cursor_obj

    def transaction(self) -> _FakeTransaction:
        return _FakeTransaction(self)

    def rollback(self) -> None:
        self.rolled_back = True


def _sample_entry(with_geometry: bool = True) -> NormalisedEntry:
    return NormalisedEntry(
        id=uuid4(),
        source_name="Met Eireann",
        source_url="https://www.met.ie/warningsxml/rss.xml",
        external_id="met-001",
        title="Flood Warning",
        description="Rising river level",
        article_url="https://www.met.ie/warnings/1",
        published_at=datetime(2026, 11, 27, 8, 30, tzinfo=timezone.utc),
        retrieved_at=datetime(2026, 11, 27, 9, 0, tzinfo=timezone.utc),
        category="flood_warning",
        geographic_description="Lough Funshinagh" if with_geometry else None,
        geometry=GeoJSONGeometry(type="Point", coordinates=[-8.095, 53.516])
        if with_geometry
        else None,
        content_sha256="a" * 64,
        approval_status="pending",
        metadata={"feed_format": "rss"},
    )


def test_psycopg_save_uses_transaction_srid_4326_and_parameterised_sql():
    entry = _sample_entry(with_geometry=True)
    approved_at = datetime(2026, 11, 27, 9, 5, tzinfo=timezone.utc)
    returned_row = {
        "id": entry.id,
        "source_name": entry.source_name,
        "source_url": entry.source_url,
        "external_id": entry.external_id,
        "title": entry.title,
        "description": entry.description,
        "article_url": entry.article_url,
        "published_at": entry.published_at,
        "retrieved_at": entry.retrieved_at,
        "category": entry.category,
        "geographic_description": entry.geographic_description,
        "geom_geojson": json.dumps({"type": "Point", "coordinates": [-8.095, 53.516]}),
        "content_sha256": entry.content_sha256,
        "approval_status": "approved",
        "approved_at": approved_at,
        "approved_by": "alice@criticallink.org",
        "metadata": {"feed_format": "rss"},
    }
    cursor = _FakeCursor(rows=[returned_row])
    conn = _FakeConnection(cursor)
    settings = GatewaySettings(database_url="postgresql://user:secretpw@db.local:5432/criticallink")
    repo = PostgresObservationRepository(settings, connect_fn=lambda *a, **kw: conn)

    saved = repo.save_approved_observation(
        entry, approved_by="alice@criticallink.org", approved_at=approved_at
    )

    assert conn.transaction_started is True
    assert saved.id == entry.id
    assert saved.approved_by == "alice@criticallink.org"
    assert saved.geometry == GeoJSONGeometry(type="Point", coordinates=[-8.095, 53.516])

    query_obj, params = cursor.executed[0]
    rendered_sql = query_obj.as_string(None)
    assert "ST_SetSRID(ST_GeomFromGeoJSON(%s::text), 4326)" in rendered_sql
    assert "ST_AsGeoJSON(geom) AS geom_geojson" in rendered_sql
    assert "Flood Warning" not in rendered_sql  # Parameterised — never interpolated into SQL
    assert isinstance(params[-1], Jsonb)


def test_psycopg_unique_violation_raises_duplicate_observation_error():
    entry = _sample_entry(with_geometry=False)
    cursor = _FakeCursor(error=pg_errors.UniqueViolation("duplicate key value"))
    conn = _FakeConnection(cursor)
    settings = GatewaySettings(database_url="postgresql://user:secretpw@db.local:5432/criticallink")
    repo = PostgresObservationRepository(settings, connect_fn=lambda *a, **kw: conn)

    with pytest.raises(DuplicateObservationError):
        repo.save_approved_observation(
            entry,
            approved_by="alice@criticallink.org",
            approved_at=datetime.now(timezone.utc),
        )
    assert conn.rolled_back is True


def test_psycopg_connection_error_redacts_password():
    settings = GatewaySettings(
        database_url="postgresql://user:SuperSecretPassword123@db.local:5432/criticallink"
    )

    def failing_connect(*args: Any, **kwargs: Any) -> Any:
        raise psycopg.OperationalError(
            "could not connect to postgresql://user:SuperSecretPassword123@db.local:5432/criticallink"
        )

    repo = PostgresObservationRepository(settings, connect_fn=failing_connect)

    health = repo.health_check()
    assert health.connected is False
    assert health.error is not None
    assert "SuperSecretPassword123" not in health.error

    with pytest.raises(DatabaseUnavailableError) as exc_info:
        repo.list_observations()
    assert "SuperSecretPassword123" not in str(exc_info.value)


@pytest.mark.integration
def test_live_postgis_roundtrip():
    """Optional live PostgreSQL/PostGIS test enabled when TEST_DATABASE_URL is set."""
    test_db_url = os.getenv("TEST_DATABASE_URL")
    if not test_db_url:
        pytest.skip("Set TEST_DATABASE_URL to run live PostGIS integration tests")

    settings = GatewaySettings(database_url=test_db_url)
    repo = PostgresObservationRepository(settings)
    health = repo.health_check()
    assert health.connected is True
    assert health.postgis_version is not None
    assert health.table_exists is True

    entry = _sample_entry(with_geometry=True)
    approved_at = datetime.now(timezone.utc)
    saved = repo.save_approved_observation(
        entry, approved_by="integration-test@criticallink.org", approved_at=approved_at
    )
    assert saved.id == entry.id
    assert saved.geometry == entry.geometry

    with pytest.raises(DuplicateObservationError):
        repo.save_approved_observation(
            entry, approved_by="integration-test@criticallink.org", approved_at=approved_at
        )

    # Clean up test row
    with psycopg.connect(test_db_url) as conn:
        with conn.cursor() as cur:
            cur.execute("DELETE FROM rss_observations WHERE id = %s", (entry.id,))
        conn.commit()
