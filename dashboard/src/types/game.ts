import type {
  AssessmentResponse,
  Evidence,
  EvidenceGraph,
  LineStringGeometry,
  MultiPolygonGeometry,
  PointGeometry,
  PolygonGeometry,
} from "./contract";

export type GameModeType =
  | "historical_replay"
  | "lifeline"
  | "investigator"
  | "escape"
  | "coordinator"
  | "evacuation"
  | "daily";
export type VehicleClass =
  | "van"
  | "rescue_4x4"
  | "civilian"
  | "coach_bus"
  | "accessible_shuttle";

export type VerificationStamp =
  | "accept"
  | "flag_stale"
  | "flag_correlated"
  | "flag_unverified";

export type EdgeHazardType =
  | "clear"
  | "shallow_flood"
  | "flooded"
  | "washed_out"
  | "closed_bridge";

export type DispatchCategory =
  | "satellite_imagery"
  | "official_notice"
  | "hydrometric_gauge"
  | "meteorological_station"
  | "social_media"
  | "eyewitness_report"
  | "automated_sensor";

export interface JunctionNode {
  id: string;
  label: string;
  role: "origin" | "junction" | "destination";
  coordinates: [number, number];
  elevation_note: string;
}

export interface UnitState {
  id: string;
  name: string;
  vehicle_class: VehicleClass;
  icon: string;
  can_ford_shallow_flood: boolean;
  accessible: boolean;
  passenger_capacity: number;
  passengers_onboard: number;
  current_node_id: string;
  fuel: number;
  starting_fuel: number;
  integrity_pct: number;
  visited_node_ids: string[];
  traversed_edge_ids: string[];
}

export interface EvacGroupView {
  id: string;
  label: string;
  node_id: string;
  node_label: string;
  initial_count: number;
  remaining_count: number;
  requires_accessible: boolean;
}

export interface ShelterView {
  id: string;
  label: string;
  node_id: string;
  capacity: number;
  occupied: number;
}

export interface OsnmaCryptoCheckView {
  dispatch_id: string;
  policy_version: string;
  status: string;
  reasons: string[];
  tag0_summary: string;
  tamper_note: string | null;
  scope_disclosure: string;
  synthetic_tamper: boolean;
}

export interface DistressCallView {
  id: string;
  code: string;
  title: string;
  summary: string;
  target_node_id: string;
  target_node_label: string;
  arrives_at_phase: number;
  deadline_min: number;
  required_unit_class: "any" | "van" | "rescue_4x4";
  status: "active" | "completed" | "expired";
  completed_by_unit_id: string | null;
}

export interface PublicEdgeView {
  id: string;
  from_node: string;
  to_node: string;
  label: string;
  distance_km: number;
  travel_time_min: number;
  fuel_cost: number;
  geometry: LineStringGeometry;
  discovered_hazard: EdgeHazardType | null;
  drone_verified: boolean;
  eip_status: string;
  eip_reasons: string[];
}

export interface PublicDispatchView {
  id: string;
  title: string;
  sender: string;
  category: DispatchCategory;
  arrives_at_phase: number;
  reported_timestamp: string | null;
  body: string;
  affected_edge_ids: string[];
  is_eip_evidence: boolean;
  raw_observed_at: string | null;
  raw_available_at: string | null;
  raw_authentication: string | null;
  raw_publisher: string | null;
  raw_original_source: string | null;
  raw_upstream_datasets: string[];
  raw_derived_from: string[];
  raw_attributes: Record<string, unknown>;
  has_coverage_polygon: boolean;
  player_stamp: VerificationStamp | null;
  stamp_correct: boolean | null;
  verification_feedback: string | null;
  supports_osnma_check: boolean;
  osnma_result: OsnmaCryptoCheckView | null;
  evidence_record: Evidence | null;
  overlay_geometry: PointGeometry | PolygonGeometry | MultiPolygonGeometry | null;
}

export interface CommsLogEntry {
  time_min: number;
  tone: "info" | "warning" | "hazard" | "verified";
  message: string;
}

export interface TacticalRunState {
  mission_id: string;
  current_node_id: string;
  active_unit_id: string | null;
  units: UnitState[];
  completed_call_ids: Record<string, string>;
  evac_remaining: Record<string, number>;
  shelter_occupied: Record<string, number>;
  osnma_checked_ids: string[];
  elapsed_min: number;
  fuel: number;
  integrity_pct: number;
  drone_charges: number;
  visited_node_ids: string[];
  traversed_edge_ids: string[];
  discovered_hazards: Record<string, EdgeHazardType>;
  drone_verified_edges: Record<string, EdgeHazardType>;
  stamps: Record<string, VerificationStamp>;
  hazard_hits: number;
  status: "active" | "victory" | "failed_integrity" | "failed_fuel" | "failed_time";
  comms_log: CommsLogEntry[];
}

export interface TacticalActionRequest {
  state: TacticalRunState;
  action:
    | "move"
    | "stamp"
    | "drone"
    | "tick"
    | "inspect_edge"
    | "select_unit"
    | "verify_osnma";
  edge_id?: string | null;
  dispatch_id?: string | null;
  stamp?: VerificationStamp | null;
  unit_id?: string | null;
  tick_minutes?: number;
}

export interface TacticalScoreComponent {
  key:
    | "safety"
    | "evidence_verification"
    | "mission_completion"
    | "resource_efficiency"
    | "travel_time";
  label: string;
  weight_pct: number;
  raw_score: number;
  weighted_points: number;
  explanation: string;
}

export interface TacticalDebrief {
  total_score: number;
  rank_label: string;
  outcome_summary: string;
  lesson: string;
  score_breakdown: TacticalScoreComponent[];
  share_text: string;
  true_flood_geometry: PolygonGeometry | MultiPolygonGeometry | null;
}

export interface LastMoveAnimation {
  unit_id: string | null;
  edge_id: string;
  from_node: string;
  to_node: string;
  coordinates: [number, number][];
  hit_hazard: boolean;
  hazard_type: EdgeHazardType;
}

export interface TacticalSnapshotResponse {
  mission_id: string;
  code: string;
  title: string;
  subtitle: string;
  mode: GameModeType;
  mode_label: string;
  location_label: string;
  vehicle_name: string;
  mission_time_utc: string;
  daily_seed: string | null;
  historical_replay: boolean;
  time_budget_min: number;
  starting_fuel: number;
  starting_drones: number;
  briefing: string;
  storm_phase: number;
  storm_phase_label: string;
  origin_node_id: string;
  destination_node_id: string;
  nodes: JunctionNode[];
  edges: PublicEdgeView[];
  reachable_edge_ids: string[];
  dispatches: PublicDispatchView[];
  distress_calls: DistressCallView[];
  evac_groups: EvacGroupView[];
  shelters: ShelterView[];
  total_evacuated: number;
  total_evac_target: number;
  state: TacticalRunState;
  focused_edge_id: string | null;
  focused_assessment: AssessmentResponse | null;
  focused_graph: EvidenceGraph | null;
  last_move: LastMoveAnimation | null;
  debrief: TacticalDebrief | null;
  synthetic: boolean;
  operational_data_isolated: boolean;
}

export interface TacticalMissionSummary {
  id: string;
  code: string;
  title: string;
  subtitle: string;
  mode: GameModeType;
  mode_label: string;
  location_label: string;
  vehicle_name: string;
  time_budget_min: number;
  junction_count: number;
  road_count: number;
  unit_count: number;
  historical_replay: boolean;
  synthetic: boolean;
}

export interface TacticalMissionListResponse {
  synthetic: boolean;
  operational_data_isolated: boolean;
  items: TacticalMissionSummary[];
}
