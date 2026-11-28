"""Pydantic schemas for CriticalLink Tactical Game (Multi-Leg, Active Verification, Coordinator, Daily).

Strictly isolated synthetic exercises; never touches operational EIP stores or core/ engine rules.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from core.graph import EvidenceGraph
from core.models import AssessmentResponse, Evidence
from core.spatial import GeoJSONGeometry, LineStringGeometry

GameModeType = Literal[
    "historical_replay",
    "lifeline",
    "investigator",
    "escape",
    "coordinator",
    "evacuation",
    "daily",
]
VehicleClass = Literal["van", "rescue_4x4", "civilian", "coach_bus", "accessible_shuttle"]
OsnmaCheckMode = Literal["genuine", "tampered"]
VerificationStamp = Literal[
    "accept",
    "flag_stale",
    "flag_correlated",
    "flag_unverified",
]
EdgeHazardType = Literal["clear", "shallow_flood", "flooded", "washed_out", "closed_bridge"]
DispatchCategory = Literal[
    "satellite_imagery",
    "official_notice",
    "hydrometric_gauge",
    "meteorological_station",
    "social_media",
    "eyewitness_report",
    "automated_sensor",
]


class JunctionNode(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    label: str
    role: Literal["origin", "junction", "destination"] = "junction"
    coordinates: list[float] = Field(..., min_length=2, max_length=2)
    elevation_note: str = ""


class UnitDefinition(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    name: str
    vehicle_class: VehicleClass = "van"
    icon: str = "🚐"
    can_ford_shallow_flood: bool = False
    accessible: bool = False
    passenger_capacity: int = 0
    starting_node_id: str
    starting_fuel: int = 10


class UnitState(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    name: str
    vehicle_class: VehicleClass = "van"
    icon: str = "🚐"
    can_ford_shallow_flood: bool = False
    accessible: bool = False
    passenger_capacity: int = 0
    passengers_onboard: int = 0
    current_node_id: str
    fuel: int
    starting_fuel: int
    integrity_pct: int = 100
    visited_node_ids: list[str] = Field(default_factory=list)
    traversed_edge_ids: list[str] = Field(default_factory=list)


class EvacGroupDefinition(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    label: str
    node_id: str
    count: int = Field(..., ge=1)
    requires_accessible: bool = False


class EvacGroupView(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    label: str
    node_id: str
    node_label: str
    initial_count: int
    remaining_count: int
    requires_accessible: bool


class ShelterDefinition(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    label: str
    node_id: str
    capacity: int = Field(..., ge=1)


class ShelterView(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    label: str
    node_id: str
    capacity: int
    occupied: int


class OsnmaCryptoCheckView(BaseModel):
    """Real local 4-layer Galileo OSNMA assessment result attached to a dispatch."""

    model_config = ConfigDict(extra="forbid")

    dispatch_id: str
    policy_version: str
    status: str
    reasons: list[str]
    tag0_summary: str
    tamper_note: str | None = None
    scope_disclosure: str
    synthetic_tamper: bool = False


class DistressCallDefinition(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    code: str
    title: str
    summary: str
    target_node_id: str
    arrives_at_phase: int = Field(default=1, ge=1, le=4)
    deadline_min: int
    required_unit_class: Literal["any", "van", "rescue_4x4"] = "any"


class DistressCallView(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    code: str
    title: str
    summary: str
    target_node_id: str
    target_node_label: str
    arrives_at_phase: int
    deadline_min: int
    required_unit_class: Literal["any", "van", "rescue_4x4"]
    status: Literal["active", "completed", "expired"]
    completed_by_unit_id: str | None = None


class TacticalEdgeDefinition(BaseModel):
    """Server-side road edge with dynamic hazard state by storm phase (1..4)."""

    model_config = ConfigDict(extra="forbid")

    id: str
    from_node: str
    to_node: str
    label: str
    distance_km: float
    travel_time_min: int
    fuel_cost: int = Field(..., ge=1, le=5)
    geometry: LineStringGeometry
    hazard_by_phase: dict[int, EdgeHazardType]
    hazard_narrative: str = ""


class PublicEdgeView(BaseModel):
    """Client-visible road edge (no hidden ground truth leaked)."""

    model_config = ConfigDict(extra="forbid")

    id: str
    from_node: str
    to_node: str
    label: str
    distance_km: float
    travel_time_min: int
    fuel_cost: int
    geometry: LineStringGeometry
    discovered_hazard: EdgeHazardType | None = None
    drone_verified: bool = False
    eip_status: str = "insufficient_evidence"
    eip_reasons: list[str] = Field(default_factory=list)


class TacticalDispatchDefinition(BaseModel):
    """Server-side incoming intelligence dispatch (contains expected stamp hidden from player)."""

    model_config = ConfigDict(extra="forbid")

    id: str
    title: str
    sender: str
    category: DispatchCategory
    arrives_at_phase: int = Field(default=1, ge=1, le=4)
    reported_timestamp: str | None = None
    body: str
    affected_edge_ids: list[str] = Field(default_factory=list)
    is_eip_evidence: bool = True
    evidence_record: Evidence | None = None
    phase_evidence_records: dict[int, Evidence] = Field(default_factory=dict)
    overlay_geometry: GeoJSONGeometry | None = None
    valid_stamps: list[VerificationStamp]
    canonical_stamp: VerificationStamp
    verification_explanation: str
    is_critical_warning: bool = False
    osnma_check_mode: OsnmaCheckMode | None = None


class PublicDispatchView(BaseModel):
    """Spoiler-free intelligence card shown in the player's Inbox."""

    model_config = ConfigDict(extra="forbid")

    id: str
    title: str
    sender: str
    category: DispatchCategory
    arrives_at_phase: int
    reported_timestamp: str | None = None
    body: str
    affected_edge_ids: list[str]
    is_eip_evidence: bool
    raw_observed_at: str | None = None
    raw_available_at: str | None = None
    raw_authentication: str | None = None
    raw_publisher: str | None = None
    raw_original_source: str | None = None
    raw_upstream_datasets: list[str] = Field(default_factory=list)
    raw_derived_from: list[str] = Field(default_factory=list)
    raw_attributes: dict[str, object] = Field(default_factory=dict)
    has_coverage_polygon: bool = False
    player_stamp: VerificationStamp | None = None
    stamp_correct: bool | None = None
    verification_feedback: str | None = None
    supports_osnma_check: bool = False
    osnma_result: OsnmaCryptoCheckView | None = None
    evidence_record: Evidence | None = None
    overlay_geometry: GeoJSONGeometry | None = None


class TacticalMissionDefinition(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    code: str
    title: str
    subtitle: str
    mode: GameModeType
    mode_label: str
    location_label: str
    vehicle_name: str
    mission_time_utc: str
    time_budget_min: int
    starting_fuel: int
    starting_drones: int = 2
    briefing: str
    lesson: str
    daily_seed: str | None = None
    historical_replay: bool = False
    phase_thresholds_min: list[int] = Field(default_factory=lambda: [0, 9, 18, 27])
    phase_labels: list[str] = Field(
        default_factory=lambda: [
            "Phase 1 · Rising Water",
            "Phase 2 · River Cresting",
            "Phase 3 · Peak Surge",
            "Phase 4 · Extreme Inundation",
        ]
    )
    origin_node_id: str
    destination_node_id: str
    nodes: list[JunctionNode]
    edges: list[TacticalEdgeDefinition]
    dispatches: list[TacticalDispatchDefinition]
    units: list[UnitDefinition] = Field(default_factory=list)
    distress_calls: list[DistressCallDefinition] = Field(default_factory=list)
    evac_groups: list[EvacGroupDefinition] = Field(default_factory=list)
    shelters: list[ShelterDefinition] = Field(default_factory=list)
    phase_flood_polygons: dict[int, GeoJSONGeometry] = Field(default_factory=dict)


class CommsLogEntry(BaseModel):
    model_config = ConfigDict(extra="forbid")

    time_min: int
    tone: Literal["info", "warning", "hazard", "verified"]
    message: str


class TacticalRunState(BaseModel):
    """Serializable client-held state passed on every tactical step (stateless REST)."""

    model_config = ConfigDict(extra="forbid")

    mission_id: str
    current_node_id: str
    active_unit_id: str | None = None
    units: list[UnitState] = Field(default_factory=list)
    completed_call_ids: dict[str, str] = Field(default_factory=dict)  # call_id -> unit_id
    evac_remaining: dict[str, int] = Field(default_factory=dict)  # group_id -> waiting count
    shelter_occupied: dict[str, int] = Field(default_factory=dict)  # shelter_id -> sheltered count
    osnma_checked_ids: list[str] = Field(default_factory=list)
    elapsed_min: int = 0
    fuel: int
    integrity_pct: int = 100
    drone_charges: int = 2
    visited_node_ids: list[str] = Field(default_factory=list)
    traversed_edge_ids: list[str] = Field(default_factory=list)
    discovered_hazards: dict[str, EdgeHazardType] = Field(default_factory=dict)
    drone_verified_edges: dict[str, EdgeHazardType] = Field(default_factory=dict)
    stamps: dict[str, VerificationStamp] = Field(default_factory=dict)
    hazard_hits: int = 0
    status: Literal["active", "victory", "failed_integrity", "failed_fuel", "failed_time"] = "active"
    comms_log: list[CommsLogEntry] = Field(default_factory=list)


class TacticalActionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    state: TacticalRunState
    action: Literal["move", "stamp", "drone", "tick", "inspect_edge", "select_unit", "verify_osnma"]
    edge_id: str | None = None
    dispatch_id: str | None = None
    stamp: VerificationStamp | None = None
    unit_id: str | None = None
    tick_minutes: int = Field(default=1, ge=1, le=5)


class TacticalScoreComponent(BaseModel):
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


class TacticalDebrief(BaseModel):
    model_config = ConfigDict(extra="forbid")

    total_score: int = Field(..., ge=0, le=100)
    rank_label: str
    outcome_summary: str
    lesson: str
    score_breakdown: list[TacticalScoreComponent]
    share_text: str
    true_flood_geometry: GeoJSONGeometry | None = None


class LastMoveAnimation(BaseModel):
    model_config = ConfigDict(extra="forbid")

    unit_id: str | None = None
    edge_id: str
    from_node: str
    to_node: str
    coordinates: list[list[float]]
    hit_hazard: bool = False
    hazard_type: EdgeHazardType = "clear"


class TacticalSnapshotResponse(BaseModel):
    """Complete live view returned on mission start and after every tactical action."""

    model_config = ConfigDict(extra="forbid")

    mission_id: str
    code: str
    title: str
    subtitle: str
    mode: GameModeType
    mode_label: str
    location_label: str
    vehicle_name: str
    mission_time_utc: str
    daily_seed: str | None = None
    historical_replay: bool = False
    time_budget_min: int
    starting_fuel: int
    starting_drones: int
    briefing: str
    storm_phase: int
    storm_phase_label: str
    origin_node_id: str
    destination_node_id: str
    nodes: list[JunctionNode]
    edges: list[PublicEdgeView]
    reachable_edge_ids: list[str]
    dispatches: list[PublicDispatchView]
    distress_calls: list[DistressCallView] = Field(default_factory=list)
    evac_groups: list[EvacGroupView] = Field(default_factory=list)
    shelters: list[ShelterView] = Field(default_factory=list)
    total_evacuated: int = 0
    total_evac_target: int = 0
    state: TacticalRunState
    focused_edge_id: str | None = None
    focused_assessment: AssessmentResponse | None = None
    focused_graph: EvidenceGraph | None = None
    last_move: LastMoveAnimation | None = None
    debrief: TacticalDebrief | None = None
    synthetic: bool = True
    operational_data_isolated: bool = True


class TacticalMissionSummary(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    code: str
    title: str
    subtitle: str
    mode: GameModeType
    mode_label: str
    location_label: str
    vehicle_name: str
    time_budget_min: int
    junction_count: int
    road_count: int
    unit_count: int = 1
    historical_replay: bool = False
    synthetic: bool = True
