"""PostgreSQL/PostGIS persistence layer using psycopg 3 with parameterised SQL and transactions."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Any, Protocol
from uuid import UUID

import psycopg
from psycopg import errors as pg_errors
from psycopg import sql
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from .config import GatewaySettings
from .models import DatabaseHealth, GeoJSONGeometry, NormalisedEntry, SavedObservation
from .security import redact_database_url


class DatabaseUnavailableError(RuntimeError):
    """Raised when PostgreSQL/PostGIS cannot be reached or fails at runtime."""


class DuplicateObservationError(RuntimeError):
    """Raised when an approved observation violates duplicate-detection uniqueness constraints."""


class ObservationRepository(Protocol):
    """Persistence contract for confirmed observations."""

    def health_check(self) -> DatabaseHealth: ...

    def inspect_schema(self) -> dict[str, Any]: ...

    def save_approved_observation(
        self,
        entry: NormalisedEntry,
        *,
        approved_by: str,
        approved_at: datetime,
    ) -> SavedObservation: ...

    def list_observations(
        self,
        *,
        limit: int = 100,
        offset: int = 0,
        category: str | None = None,
        source_name: str | None = None,
    ) -> list[SavedObservation]: ...

    def list_geospatial_observations(
        self,
        *,
        limit: int = 500,
        offset: int = 0,
        category: str | None = None,
    ) -> list[SavedObservation]: ...


def _row_to_observation(row: dict[str, Any]) -> SavedObservation:
    geom_raw = row.get("geom_geojson")
    geometry: GeoJSONGeometry | None = None
    if geom_raw is not None:
        geom_obj = json.loads(geom_raw) if isinstance(geom_raw, str) else geom_raw
        geometry = GeoJSONGeometry.model_validate(geom_obj)

    metadata_raw = row.get("metadata")
    metadata: dict[str, Any] = dict(metadata_raw) if isinstance(metadata_raw, dict) else {}

    def _to_utc(dt: datetime | None) -> datetime | None:
        if dt is None:
            return None
        if dt.tzinfo is None:
            return dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc)

    return SavedObservation(
        id=UUID(str(row["id"])),
        source_name=row.get("source_name"),
        source_url=row["source_url"],
        external_id=row.get("external_id"),
        title=row.get("title"),
        description=row.get("description"),
        article_url=row.get("article_url"),
        published_at=_to_utc(row.get("published_at")),
        retrieved_at=_to_utc(row["retrieved_at"]),  # type: ignore[arg-type]
        category=row.get("category"),
        geographic_description=row.get("geographic_description"),
        geometry=geometry,
        content_sha256=row["content_sha256"].strip(),
        approval_status="approved",
        approved_at=_to_utc(row["approved_at"]),  # type: ignore[arg-type]
        approved_by=row["approved_by"],
        metadata=metadata,
    )


class PostgresObservationRepository:
    """psycopg 3 repository for PostgreSQL/PostGIS (SRID 4326)."""

    def __init__(
        self,
        settings: GatewaySettings,
        *,
        connect_fn: Any = psycopg.connect,
    ) -> None:
        self._settings = settings
        self._table = sql.Identifier(settings.observations_table)
        self._connect_fn = connect_fn

    def _connect(self) -> psycopg.Connection[dict[str, Any]]:
        if not self._settings.database_url:
            raise DatabaseUnavailableError("DATABASE_URL is not configured")
        try:
            return self._connect_fn(
                self._settings.database_url,
                connect_timeout=self._settings.db_connect_timeout_seconds,
                row_factory=dict_row,
            )
        except psycopg.Error as exc:
            safe_msg = redact_database_url(str(exc), self._settings.database_url)
            raise DatabaseUnavailableError(f"Database connection failed: {safe_msg}") from exc

    def health_check(self) -> DatabaseHealth:
        if not self._settings.database_url:
            return DatabaseHealth(connected=False, error="DATABASE_URL is not configured")
        try:
            with self._connect() as conn:
                with conn.cursor() as cur:
                    cur.execute("SELECT 1 AS ok")
                    cur.fetchone()

                    postgis_version: str | None = None
                    try:
                        cur.execute("SELECT PostGIS_Version() AS v")
                        row = cur.fetchone()
                        postgis_version = row["v"] if row else None
                    except psycopg.Error:
                        conn.rollback()
                        postgis_version = None

                    cur.execute("SELECT to_regclass(%s) IS NOT NULL AS exists", (self._settings.observations_table,))
                    tbl_row = cur.fetchone()
                    table_exists = bool(tbl_row["exists"]) if tbl_row else False

            return DatabaseHealth(
                connected=True,
                postgis_version=postgis_version,
                table_exists=table_exists,
            )
        except DatabaseUnavailableError as exc:
            return DatabaseHealth(connected=False, error=str(exc))
        except psycopg.Error as exc:
            safe_msg = redact_database_url(str(exc), self._settings.database_url)
            return DatabaseHealth(connected=False, error=f"Database health check failed: {safe_msg}")

    def inspect_schema(self) -> dict[str, Any]:
        """Read-only inspection of existing PostgreSQL/PostGIS tables and extensions."""
        try:
            with self._connect() as conn:
                with conn.cursor() as cur:
                    cur.execute(
                        """
                        SELECT extname, extversion
                        FROM pg_extension
                        ORDER BY extname
                        """
                    )
                    extensions = cur.fetchall()

                    cur.execute(
                        """
                        SELECT table_schema, table_name, table_type
                        FROM information_schema.tables
                        WHERE table_schema NOT IN ('pg_catalog', 'information_schema')
                        ORDER BY table_schema, table_name
                        """
                    )
                    tables = cur.fetchall()

                    cur.execute(
                        """
                        SELECT table_schema, table_name, column_name, data_type, udt_name, is_nullable
                        FROM information_schema.columns
                        WHERE table_schema NOT IN ('pg_catalog', 'information_schema')
                        ORDER BY table_schema, table_name, ordinal_position
                        """
                    )
                    columns = cur.fetchall()

                    geometry_cols: list[dict[str, Any]] = []
                    try:
                        cur.execute(
                            """
                            SELECT f_table_schema, f_table_name, f_geometry_column, srid, type
                            FROM geometry_columns
                            ORDER BY f_table_schema, f_table_name
                            """
                        )
                        geometry_cols = cur.fetchall()
                    except psycopg.Error:
                        conn.rollback()

            return {
                "target_table": self._settings.observations_table,
                "target_table_exists": any(
                    t["table_name"] == self._settings.observations_table for t in tables
                ),
                "extensions": extensions,
                "tables": tables,
                "columns": columns,
                "geometry_columns": geometry_cols,
            }
        except psycopg.Error as exc:
            safe_msg = redact_database_url(str(exc), self._settings.database_url)
            raise DatabaseUnavailableError(f"Schema inspection failed: {safe_msg}") from exc

    def save_approved_observation(
        self,
        entry: NormalisedEntry,
        *,
        approved_by: str,
        approved_at: datetime,
    ) -> SavedObservation:
        """Persist an explicitly approved observation inside a single database transaction."""
        geom_json = (
            json.dumps(entry.geometry.model_dump(mode="json")) if entry.geometry is not None else None
        )

        insert_stmt = sql.SQL(
            """
            INSERT INTO {table} (
                id,
                source_name,
                source_url,
                external_id,
                title,
                description,
                article_url,
                published_at,
                retrieved_at,
                category,
                geographic_description,
                geom,
                content_sha256,
                approval_status,
                approved_at,
                approved_by,
                metadata
            )
            VALUES (
                %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s,
                CASE WHEN %s::text IS NOT NULL
                    THEN ST_SetSRID(ST_GeomFromGeoJSON(%s::text), 4326)
                    ELSE NULL
                END,
                %s, 'approved', %s, %s, %s
            )
            RETURNING
                id,
                source_name,
                source_url,
                external_id,
                title,
                description,
                article_url,
                published_at,
                retrieved_at,
                category,
                geographic_description,
                ST_AsGeoJSON(geom) AS geom_geojson,
                content_sha256,
                approval_status,
                approved_at,
                approved_by,
                metadata
            """
        ).format(table=self._table)

        params = (
            entry.id,
            entry.source_name,
            entry.source_url,
            entry.external_id,
            entry.title,
            entry.description,
            entry.article_url,
            entry.published_at,
            entry.retrieved_at,
            entry.category,
            entry.geographic_description,
            geom_json,
            geom_json,
            entry.content_sha256,
            approved_at,
            approved_by,
            Jsonb(entry.metadata),
        )

        try:
            with self._connect() as conn:
                with conn.transaction():
                    with conn.cursor() as cur:
                        cur.execute(insert_stmt, params)
                        row = cur.fetchone()
                        if row is None:
                            raise DatabaseUnavailableError("Insert did not return a saved observation row")
                        return _row_to_observation(row)
        except pg_errors.UniqueViolation as exc:
            raise DuplicateObservationError(
                "Observation already exists in the database (duplicate source + content checksum or external ID)"
            ) from exc
        except DatabaseUnavailableError:
            raise
        except psycopg.Error as exc:
            safe_msg = redact_database_url(str(exc), self._settings.database_url)
            raise DatabaseUnavailableError(f"Failed to write observation: {safe_msg}") from exc

    def list_observations(
        self,
        *,
        limit: int = 100,
        offset: int = 0,
        category: str | None = None,
        source_name: str | None = None,
    ) -> list[SavedObservation]:
        clauses: list[sql.Composable] = []
        params: list[Any] = []

        if category is not None:
            clauses.append(sql.SQL("category = %s"))
            params.append(category)
        if source_name is not None:
            clauses.append(sql.SQL("source_name = %s"))
            params.append(source_name)

        where_sql = sql.SQL(" WHERE ") + sql.SQL(" AND ").join(clauses) if clauses else sql.SQL("")
        params.extend([limit, offset])

        query = sql.SQL(
            """
            SELECT
                id,
                source_name,
                source_url,
                external_id,
                title,
                description,
                article_url,
                published_at,
                retrieved_at,
                category,
                geographic_description,
                ST_AsGeoJSON(geom) AS geom_geojson,
                content_sha256,
                approval_status,
                approved_at,
                approved_by,
                metadata
            FROM {table}
            {where_clause}
            ORDER BY approved_at DESC, id ASC
            LIMIT %s OFFSET %s
            """
        ).format(table=self._table, where_clause=where_sql)

        try:
            with self._connect() as conn:
                with conn.cursor() as cur:
                    cur.execute(query, params)
                    rows = cur.fetchall()
            return [_row_to_observation(r) for r in rows]
        except DatabaseUnavailableError:
            raise
        except psycopg.Error as exc:
            safe_msg = redact_database_url(str(exc), self._settings.database_url)
            raise DatabaseUnavailableError(f"Failed to query observations: {safe_msg}") from exc

    def list_geospatial_observations(
        self,
        *,
        limit: int = 500,
        offset: int = 0,
        category: str | None = None,
    ) -> list[SavedObservation]:
        clauses: list[sql.Composable] = [sql.SQL("geom IS NOT NULL")]
        params: list[Any] = []

        if category is not None:
            clauses.append(sql.SQL("category = %s"))
            params.append(category)

        where_sql = sql.SQL(" WHERE ") + sql.SQL(" AND ").join(clauses)
        params.extend([limit, offset])

        query = sql.SQL(
            """
            SELECT
                id,
                source_name,
                source_url,
                external_id,
                title,
                description,
                article_url,
                published_at,
                retrieved_at,
                category,
                geographic_description,
                ST_AsGeoJSON(geom) AS geom_geojson,
                content_sha256,
                approval_status,
                approved_at,
                approved_by,
                metadata
            FROM {table}
            {where_clause}
            ORDER BY approved_at DESC, id ASC
            LIMIT %s OFFSET %s
            """
        ).format(table=self._table, where_clause=where_sql)

        try:
            with self._connect() as conn:
                with conn.cursor() as cur:
                    cur.execute(query, params)
                    rows = cur.fetchall()
            return [_row_to_observation(r) for r in rows]
        except DatabaseUnavailableError:
            raise
        except psycopg.Error as exc:
            safe_msg = redact_database_url(str(exc), self._settings.database_url)
            raise DatabaseUnavailableError(f"Failed to query geospatial observations: {safe_msg}") from exc
