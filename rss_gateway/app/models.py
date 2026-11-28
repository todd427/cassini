"""Pydantic v2 schemas for normalised RSS entries, GeoJSON geometry, and API payloads."""

from __future__ import annotations

import math
from datetime import datetime, timezone
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

ApprovalStatus = Literal["pending", "approved", "rejected"]
GeometryType = Literal[
    "Point",
    "LineString",
    "Polygon",
    "MultiPoint",
    "MultiLineString",
    "MultiPolygon",
]


def _validate_position(pos: Any) -> list[float]:
    if not isinstance(pos, (list, tuple)) or len(pos) not in (2, 3):
        raise ValueError("GeoJSON position must be [longitude, latitude] (optionally with elevation)")
    lon, lat = pos[0], pos[1]
    if isinstance(lon, bool) or isinstance(lat, bool):
        raise ValueError("GeoJSON coordinates must be numeric")
    try:
        lon_f = float(lon)
        lat_f = float(lat)
    except (TypeError, ValueError) as exc:
        raise ValueError("GeoJSON coordinates must be numeric") from exc

    if not (math.isfinite(lon_f) and math.isfinite(lat_f)):
        raise ValueError("GeoJSON coordinates must be finite numbers")
    if not (-180.0 <= lon_f <= 180.0):
        raise ValueError(f"Longitude {lon_f} out of WGS84 range [-180, 180]")
    if not (-90.0 <= lat_f <= 90.0):
        raise ValueError(f"Latitude {lat_f} out of WGS84 range [-90, 90]")

    if len(pos) == 3:
        if isinstance(pos[2], bool):
            raise ValueError("GeoJSON elevation must be numeric")
        elev_f = float(pos[2])
        if not math.isfinite(elev_f):
            raise ValueError("GeoJSON elevation must be finite")
        return [lon_f, lat_f, elev_f]
    return [lon_f, lat_f]


def _validate_line(coords: Any, min_points: int = 2) -> list[list[float]]:
    if not isinstance(coords, list) or len(coords) < min_points:
        raise ValueError(f"Expected at least {min_points} coordinate positions")
    return [_validate_position(p) for p in coords]


def _validate_ring(ring: Any) -> list[list[float]]:
    pts = _validate_line(ring, min_points=4)
    if pts[0][:2] != pts[-1][:2]:
        raise ValueError("Polygon linear ring must be closed (first and last positions must match)")
    return pts


def _validate_polygon(rings: Any) -> list[list[list[float]]]:
    if not isinstance(rings, list) or len(rings) < 1:
        raise ValueError("Polygon must contain at least one linear ring")
    return [_validate_ring(r) for r in rings]


class GeoJSONGeometry(BaseModel):
    """RFC 7946 WGS84 (SRID 4326) GeoJSON geometry."""

    model_config = ConfigDict(extra="forbid")

    type: GeometryType
    coordinates: Any

    @model_validator(mode="after")
    def validate_coordinates(self) -> "GeoJSONGeometry":
        geom_type = self.type
        coords = self.coordinates

        if geom_type == "Point":
            self.coordinates = _validate_position(coords)
        elif geom_type == "MultiPoint":
            self.coordinates = _validate_line(coords, min_points=1)
        elif geom_type == "LineString":
            self.coordinates = _validate_line(coords, min_points=2)
        elif geom_type == "MultiLineString":
            if not isinstance(coords, list) or len(coords) < 1:
                raise ValueError("MultiLineString must contain at least one LineString")
            self.coordinates = [_validate_line(line, min_points=2) for line in coords]
        elif geom_type == "Polygon":
            self.coordinates = _validate_polygon(coords)
        elif geom_type == "MultiPolygon":
            if not isinstance(coords, list) or len(coords) < 1:
                raise ValueError("MultiPolygon must contain at least one Polygon")
            self.coordinates = [_validate_polygon(poly) for poly in coords]
        return self


def _ensure_utc(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError("Timestamps must be timezone-aware UTC")
    return value.astimezone(timezone.utc)


class NormalisedEntry(BaseModel):
    """Canonical JSON representation of a retrieved RSS/Atom entry."""

    model_config = ConfigDict(extra="forbid")

    id: UUID
    source_name: str | None = None
    source_url: str
    external_id: str | None = None
    title: str | None = None
    description: str | None = None
    article_url: str | None = None
    published_at: datetime | None = None
    retrieved_at: datetime
    category: str | None = None
    geographic_description: str | None = None
    geometry: GeoJSONGeometry | None = None
    content_sha256: str = Field(..., pattern=r"^[0-9a-f]{64}$")
    approval_status: ApprovalStatus = "pending"
    metadata: dict[str, Any] = Field(default_factory=dict)

    @field_validator("published_at", "retrieved_at")
    @classmethod
    def validate_utc_timestamps(cls, v: datetime | None) -> datetime | None:
        return _ensure_utc(v)


class SavedObservation(NormalisedEntry):
    """Confirmed observation persisted in PostgreSQL/PostGIS."""

    approval_status: Literal["approved"] = "approved"
    approved_at: datetime
    approved_by: str

    @field_validator("approved_at")
    @classmethod
    def validate_approved_at(cls, v: datetime) -> datetime:
        result = _ensure_utc(v)
        assert result is not None
        return result


class FetchFeedRequest(BaseModel):
    """Request payload for POST /feeds/fetch."""

    model_config = ConfigDict(extra="forbid")

    url: str = Field(..., min_length=1, max_length=2048, description="Approved RSS or Atom feed URL")
    source_name: str | None = Field(
        default=None,
        max_length=255,
        description="Optional human-readable source name override",
    )


class FetchFeedResponse(BaseModel):
    """Response payload for POST /feeds/fetch."""

    source_url: str
    source_name: str | None
    feed_format: str
    retrieved_at: datetime
    count: int
    persisted: Literal[False] = False
    entries: list[NormalisedEntry]


class PendingListResponse(BaseModel):
    """Response payload for GET /pending."""

    count: int
    max_capacity: int
    entries: list[NormalisedEntry]


class PendingPatchRequest(BaseModel):
    """Request payload for PATCH /pending/{id} to amend classification or location."""

    model_config = ConfigDict(extra="forbid")

    category: str | None = Field(default=None, max_length=128)
    geographic_description: str | None = Field(default=None, max_length=512)
    geometry: GeoJSONGeometry | None = None
    metadata: dict[str, Any] | None = None

    @field_validator("category", "geographic_description")
    @classmethod
    def normalise_optional_text(cls, v: str | None) -> str | None:
        if v is None:
            return None
        cleaned = v.strip()
        return cleaned if cleaned else None


class ApproveResponse(BaseModel):
    """Response payload for POST /pending/{id}/approve."""

    status: Literal["approved"] = "approved"
    observation_id: UUID
    approved_at: datetime
    approved_by: str
    observation: SavedObservation


class RejectResponse(BaseModel):
    """Response payload for POST /pending/{id}/reject."""

    status: Literal["rejected"] = "rejected"
    entry_id: UUID
    rejected_by: str
    rejected_at: datetime
    persisted: Literal[False] = False


class ObservationsListResponse(BaseModel):
    """Response payload for GET /observations."""

    count: int
    limit: int
    offset: int
    observations: list[SavedObservation]


class GeoJSONFeature(BaseModel):
    """RFC 7946 GeoJSON Feature representing a saved geospatial observation."""

    type: Literal["Feature"] = "Feature"
    id: str
    geometry: GeoJSONGeometry
    properties: dict[str, Any]


class GeoJSONFeatureCollection(BaseModel):
    """RFC 7946 GeoJSON FeatureCollection returned by GET /observations/geojson."""

    type: Literal["FeatureCollection"] = "FeatureCollection"
    features: list[GeoJSONFeature]


class DatabaseHealth(BaseModel):
    """Database connectivity status exposed by GET /health."""

    connected: bool
    postgis_version: str | None = None
    table_exists: bool | None = None
    error: str | None = None


class HealthResponse(BaseModel):
    """Response payload for GET /health."""

    status: Literal["ok", "degraded"]
    service: str = "rss-to-postgis-gateway"
    version: str = "0.1.0"
    database: DatabaseHealth
    pending_count: int
