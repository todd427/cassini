"""FastAPI application for the CriticalLink RSS-to-PostGIS Gateway."""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from typing import Literal
from uuid import UUID

from fastapi import Depends, FastAPI, Header, HTTPException, Query, Request, Response, status
from fastapi.responses import HTMLResponse, JSONResponse

from . import __version__
from .config import GatewaySettings
from .db import (
    DatabaseUnavailableError,
    DuplicateObservationError,
    ObservationRepository,
    PostgresObservationRepository,
)
from .fetcher import FeedFetcher, FeedFetchError
from .models import (
    ApprovalStatus,
    ApproveResponse,
    FetchFeedRequest,
    FetchFeedResponse,
    GeoJSONFeature,
    GeoJSONFeatureCollection,
    HealthResponse,
    NormalisedEntry,
    ObservationsListResponse,
    PendingListResponse,
    PendingPatchRequest,
    RejectResponse,
)
from .parser import MalformedFeedError, parse_feed
from .pending_store import (
    BoundedPendingStore,
    PendingEntryNotFoundError,
    PendingEntryStateError,
)
from .security import (
    UnapprovedSourceError,
    UnsafeFeedURLError,
    authenticate_reviewer,
)

_TEMPLATE_PATH = Path(__file__).resolve().parent / "templates" / "review.html"


def create_app(
    *,
    settings: GatewaySettings | None = None,
    fetcher: FeedFetcher | None = None,
    pending_store: BoundedPendingStore | None = None,
    repository: ObservationRepository | None = None,
) -> FastAPI:
    """Create and wire a standalone RSS-to-PostGIS Gateway FastAPI instance."""
    cfg = settings or GatewaySettings.from_env()
    feed_fetcher = fetcher or FeedFetcher(cfg)
    store = pending_store or BoundedPendingStore(max_entries=cfg.max_pending_entries)
    repo: ObservationRepository = repository or PostgresObservationRepository(cfg)

    app = FastAPI(
        title="CriticalLink RSS-to-PostGIS Gateway",
        version=__version__,
        description=(
            "Standalone REST API that retrieves approved RSS/Atom feeds, normalises entries "
            "into canonical JSON for human review, and writes explicitly confirmed observations "
            "into PostgreSQL/PostGIS (SRID 4326). No observations are persisted prior to explicit "
            "authenticated reviewer approval."
        ),
    )

    # Expose wired components on app.state for inspection/testing
    app.state.settings = cfg
    app.state.fetcher = feed_fetcher
    app.state.pending_store = store
    app.state.repository = repo

    @app.middleware("http")
    async def add_security_headers(request: Request, call_next):
        response: Response = await call_next(request)
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "no-referrer")
        return response

    def require_reviewer(authorization: str | None = Header(default=None)) -> str:
        return authenticate_reviewer(authorization, cfg)

    @app.get("/", response_class=HTMLResponse, tags=["UI"], include_in_schema=False)
    def review_ui() -> HTMLResponse:
        html_content = _TEMPLATE_PATH.read_text(encoding="utf-8")
        return HTMLResponse(
            content=html_content,
            headers={
                "Content-Security-Policy": (
                    "default-src 'self'; script-src 'self' 'unsafe-inline'; "
                    "style-src 'self' 'unsafe-inline'; object-src 'none'; "
                    "base-uri 'none'; frame-ancestors 'none'; connect-src 'self'"
                )
            },
        )

    @app.get(
        "/health",
        response_model=HealthResponse,
        tags=["Health"],
        summary="API and PostgreSQL/PostGIS health check",
    )
    def health() -> JSONResponse:
        db_health = repo.health_check()
        overall: Literal["ok", "degraded"] = "ok" if db_health.connected else "degraded"
        payload = HealthResponse(
            status=overall,
            version=__version__,
            database=db_health,
            pending_count=store.count(status="pending"),
        )
        http_status = status.HTTP_200_OK if db_health.connected else status.HTTP_503_SERVICE_UNAVAILABLE
        return JSONResponse(status_code=http_status, content=payload.model_dump(mode="json"))

    @app.post(
        "/feeds/fetch",
        response_model=FetchFeedResponse,
        tags=["Feeds"],
        summary="Retrieve and normalise an approved RSS or Atom feed into the pending queue",
    )
    async def fetch_feed(
        payload: FetchFeedRequest,
        authorization: str | None = Header(default=None),
    ) -> FetchFeedResponse:
        if cfg.require_auth_for_fetch:
            authenticate_reviewer(authorization, cfg)

        try:
            fetched = await feed_fetcher.fetch(payload.url)
        except UnapprovedSourceError as exc:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc
        except UnsafeFeedURLError as exc:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
        except FeedFetchError as exc:
            raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc

        try:
            parsed = parse_feed(fetched, source_name_override=payload.source_name)
        except MalformedFeedError as exc:
            raise HTTPException(
                status_code=getattr(status, "HTTP_422_UNPROCESSABLE_CONTENT", 422),
                detail=str(exc),
            ) from exc

        stored_entries = store.add_many(parsed.entries)
        return FetchFeedResponse(
            source_url=parsed.source_url,
            source_name=parsed.source_name,
            feed_format=parsed.feed_format,
            retrieved_at=parsed.retrieved_at,
            count=len(stored_entries),
            persisted=False,
            entries=stored_entries,
        )

    @app.get(
        "/pending",
        response_model=PendingListResponse,
        tags=["Review Queue"],
        summary="List entries awaiting human confirmation",
    )
    def list_pending(
        entry_status: Literal["pending", "approved", "rejected", "all"] = Query(
            default="pending",
            alias="status",
            description="Filter temporary review queue by status (default: pending)",
        ),
    ) -> PendingListResponse:
        filter_status: ApprovalStatus | None = None if entry_status == "all" else entry_status
        entries = store.list_entries(status=filter_status)
        return PendingListResponse(
            count=len(entries),
            max_capacity=store.max_capacity,
            entries=entries,
        )

    @app.patch(
        "/pending/{entry_id}",
        response_model=NormalisedEntry,
        tags=["Review Queue"],
        summary="Amend classification, geographic description, or geometry on a pending entry",
    )
    def patch_pending(
        entry_id: UUID,
        patch_req: PendingPatchRequest,
        _reviewer: str = Depends(require_reviewer),
    ) -> NormalisedEntry:
        try:
            return store.patch(entry_id, patch_req)
        except PendingEntryNotFoundError as exc:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
        except PendingEntryStateError as exc:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc

    @app.post(
        "/pending/{entry_id}/approve",
        response_model=ApproveResponse,
        status_code=status.HTTP_201_CREATED,
        tags=["Review Queue"],
        summary="Explicitly confirm a pending entry and persist it to PostgreSQL/PostGIS",
    )
    def approve_pending(
        entry_id: UUID,
        reviewer: str = Depends(require_reviewer),
    ) -> ApproveResponse:
        entry = store.get(entry_id)
        if entry is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Pending entry {entry_id} not found",
            )
        if entry.approval_status != "pending":
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Entry {entry_id} cannot be approved because status is {entry.approval_status!r}",
            )

        approved_at = datetime.now(timezone.utc)
        try:
            saved = repo.save_approved_observation(
                entry,
                approved_by=reviewer,
                approved_at=approved_at,
            )
        except DuplicateObservationError as exc:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
        except DatabaseUnavailableError as exc:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail=str(exc),
            ) from exc

        store.mark_approved(entry_id)
        return ApproveResponse(
            observation_id=saved.id,
            approved_at=saved.approved_at,
            approved_by=saved.approved_by,
            observation=saved,
        )

    @app.post(
        "/pending/{entry_id}/reject",
        response_model=RejectResponse,
        tags=["Review Queue"],
        summary="Discard a pending entry without writing to PostgreSQL",
    )
    def reject_pending(
        entry_id: UUID,
        reviewer: str = Depends(require_reviewer),
    ) -> RejectResponse:
        try:
            store.mark_rejected(entry_id)
        except PendingEntryNotFoundError as exc:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
        except PendingEntryStateError as exc:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc

        return RejectResponse(
            entry_id=entry_id,
            rejected_by=reviewer,
            rejected_at=datetime.now(timezone.utc),
            persisted=False,
        )

    @app.get(
        "/observations",
        response_model=ObservationsListResponse,
        tags=["Observations"],
        summary="Retrieve confirmed observations saved in PostgreSQL",
    )
    def get_observations(
        limit: int = Query(default=100, ge=1, le=500),
        offset: int = Query(default=0, ge=0),
        category: str | None = Query(default=None, max_length=128),
        source_name: str | None = Query(default=None, max_length=255),
    ) -> ObservationsListResponse:
        try:
            items = repo.list_observations(
                limit=limit,
                offset=offset,
                category=category,
                source_name=source_name,
            )
        except DatabaseUnavailableError as exc:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail=str(exc),
            ) from exc

        return ObservationsListResponse(
            count=len(items),
            limit=limit,
            offset=offset,
            observations=items,
        )

    @app.get(
        "/observations/geojson",
        response_model=GeoJSONFeatureCollection,
        tags=["Observations"],
        summary="Retrieve saved geospatial observations as an RFC 7946 GeoJSON FeatureCollection",
    )
    def get_observations_geojson(
        limit: int = Query(default=500, ge=1, le=1000),
        offset: int = Query(default=0, ge=0),
        category: str | None = Query(default=None, max_length=128),
    ) -> GeoJSONFeatureCollection:
        try:
            items = repo.list_geospatial_observations(
                limit=limit,
                offset=offset,
                category=category,
            )
        except DatabaseUnavailableError as exc:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail=str(exc),
            ) from exc

        features: list[GeoJSONFeature] = []
        for obs in items:
            if obs.geometry is None:
                continue
            props = obs.model_dump(mode="json", exclude={"id", "geometry"})
            features.append(
                GeoJSONFeature(
                    id=str(obs.id),
                    geometry=obs.geometry,
                    properties=props,
                )
            )
        return GeoJSONFeatureCollection(features=features)

    return app


app = create_app()
