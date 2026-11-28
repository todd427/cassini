"""Pydantic schemas for CriticalLink Game Mode missions, inspection, and scoring.

All game scenarios are explicitly synthetic exercises isolated from operational EIP stores.
"""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from core.graph import EvidenceGraph
from core.models import AssessmentResponse, Evidence
from core.spatial import (
    GeoJSONGeometry,
    LineStringGeometry,
)

GameModeType = Literal["lifeline", "investigator", "escape"]
SourceCategory = Literal[
    "recent_satellite",
    "historical_satellite",
    "official_closure",
    "social_media",
    "conflicting_eyewitness",
    "hydrometric_gauge",
    "meteorological_station",
    "tampered_sensor",
]
RouteGroundTruth = Literal[
    "passable_clear",
    "flooded_hazard",
    "unknown_risk_hazard",
    "closed_blocked",
]


class MapMarker(BaseModel):
    model_config = ConfigDict(extra="forbid")

    label: str
    role: Literal["origin", "destination", "landmark"]
    coordinates: list[float] = Field(..., min_length=2, max_length=2)


class MissionRouteOption(BaseModel):
    """Full server-side route definition including hidden ground-truth outcome."""

    model_config = ConfigDict(extra="forbid")

    id: str
    short_label: str
    label: str
    distance_km: float
    travel_time_min: int
    resource_cost: int = Field(..., ge=1, le=10)
    summary: str
    geometry: LineStringGeometry
    ground_truth_outcome: RouteGroundTruth
    ground_truth_narrative: str
    safety_score_raw: int = Field(..., ge=0, le=100)
    mission_completed: bool


class PublicRouteOption(BaseModel):
    """Client-visible route option before mission completion (no ground truth leaked)."""

    model_config = ConfigDict(extra="forbid")

    id: str
    short_label: str
    label: str
    distance_km: float
    travel_time_min: int
    resource_cost: int
    summary: str
    geometry: LineStringGeometry


class MissionEvidenceItem(BaseModel):
    """Full server-side mission intelligence item (EIP Evidence or supplemental report)."""

    model_config = ConfigDict(extra="forbid")

    id: str
    title: str
    source_category: SourceCategory
    source_category_label: str
    inspection_cost_min: int = Field(..., ge=0, le=15)
    teaser: str
    detail: str
    reliability_note: str
    key_verification: bool = False
    is_eip_evidence: bool = True
    affected_route_ids: list[str] = Field(default_factory=list)
    evidence_record: Evidence | None = None
    overlay_geometry: GeoJSONGeometry | None = None
    synthetic: bool = True


class PublicEvidenceTeaser(BaseModel):
    """Uninspected evidence card shown in the mission desk before player inspects it."""

    model_config = ConfigDict(extra="forbid")

    id: str
    title: str
    source_category: SourceCategory
    source_category_label: str
    inspection_cost_min: int
    teaser: str
    is_eip_evidence: bool
    affected_route_ids: list[str]
    synthetic: bool = True


class InspectedEvidenceDetail(BaseModel):
    """Unlocked evidence item returned after player spends simulated time inspecting it."""

    model_config = ConfigDict(extra="forbid")

    id: str
    title: str
    source_category: SourceCategory
    source_category_label: str
    inspection_cost_min: int
    detail: str
    reliability_note: str
    is_eip_evidence: bool
    affected_route_ids: list[str]
    evidence_record: Evidence | None = None
    overlay_geometry: GeoJSONGeometry | None = None
    synthetic: bool = True


class MissionDefinition(BaseModel):
    """Complete server-side mission definition."""

    model_config = ConfigDict(extra="forbid")

    id: str
    code: str
    title: str
    subtitle: str
    mode: GameModeType
    mode_label: str
    location_label: str
    claimed_at: str
    time_budget_min: int = Field(..., ge=10, le=120)
    briefing: str
    objective: str
    lesson: str
    origin: MapMarker
    destination: MapMarker
    routes: list[MissionRouteOption]
    evidence_items: list[MissionEvidenceItem]
    synthetic: bool = True


class PublicMissionSummary(BaseModel):
    """Compact mission metadata for mission picker."""

    model_config = ConfigDict(extra="forbid")

    id: str
    code: str
    title: str
    subtitle: str
    mode: GameModeType
    mode_label: str
    location_label: str
    time_budget_min: int
    route_count: int
    evidence_count: int
    synthetic: bool = True


class PublicMissionView(BaseModel):
    """Mission briefing view served to the client prior to completion."""

    model_config = ConfigDict(extra="forbid")

    id: str
    code: str
    title: str
    subtitle: str
    mode: GameModeType
    mode_label: str
    location_label: str
    claimed_at: str
    time_budget_min: int
    briefing: str
    objective: str
    origin: MapMarker
    destination: MapMarker
    routes: list[PublicRouteOption]
    evidence_teasers: list[PublicEvidenceTeaser]
    synthetic: bool = True
    operational_data_isolated: bool = True
    disclaimer: str = (
        "Synthetic geography, travel times, hazards, outcomes, and scoring for training exercise "
        "purposes only. Completely isolated from operational EIP evidence."
    )


class RouteAssessmentSnapshot(BaseModel):
    """Live EIP deterministic assessment for a single candidate route."""

    model_config = ConfigDict(extra="forbid")

    route_id: str
    assessment: AssessmentResponse
    graph: EvidenceGraph


class InspectEvidenceRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    inspected_evidence_ids: list[str] = Field(default_factory=list)


class InspectEvidenceResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    mission_id: str
    inspected_items: list[InspectedEvidenceDetail]
    inspection_time_min: int
    remaining_time_min: int
    route_assessments: dict[str, RouteAssessmentSnapshot]
    synthetic: bool = True
    operational_data_isolated: bool = True


class EvaluateMissionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    selected_route_id: str
    inspected_evidence_ids: list[str] = Field(default_factory=list)


class ScoreComponent(BaseModel):
    model_config = ConfigDict(extra="forbid")

    key: Literal[
        "safety",
        "evidence_verification",
        "mission_completion",
        "resource_efficiency",
        "travel_time",
    ]
    label: str
    weight_pct: int
    raw_score: int = Field(..., ge=0, le=100)
    weighted_points: float
    explanation: str


class RouteDebriefItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    route_id: str
    short_label: str
    label: str
    distance_km: float
    travel_time_min: int
    ground_truth_outcome: RouteGroundTruth
    ground_truth_narrative: str
    full_evidence_status: str
    full_evidence_reasons: list[str]
    selected: bool


class MissionResultResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    mission_id: str
    mission_code: str
    mission_title: str
    selected_route_id: str
    selected_route_label: str
    ground_truth_outcome: RouteGroundTruth
    ground_truth_narrative: str
    mission_completed: bool
    inspection_time_min: int
    route_travel_time_min: int
    total_time_min: int
    time_budget_min: int
    within_time_budget: bool
    total_score: int = Field(..., ge=0, le=100)
    rank_label: str
    score_breakdown: list[ScoreComponent]
    lesson: str
    route_debrief: list[RouteDebriefItem]
    share_text: str
    synthetic: bool = True
    operational_data_isolated: bool = True
    metadata: dict[str, Any] = Field(default_factory=dict)
