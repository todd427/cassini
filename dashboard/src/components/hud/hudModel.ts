import {
  INDEPENDENCE_LABELS,
  STATUS_META,
  type AssessmentResponse,
  type AssessmentStatus,
  type Evidence,
} from "../../types/contract";
import type { TacticalSnapshotResponse } from "../../types/game";

export type ViewportLayoutMode = "plan" | "split" | "hud";
export type HudTone = "conflict" | "danger" | "neutral" | "muted" | "water";

export interface HudAnnunciator {
  id: string;
  label: string;
  value: string;
  tone: HudTone;
  detail?: string;
}

export interface HudGauge {
  id: string;
  label: string;
  valueText: string;
  subtext: string;
  pct: number | null;
  thresholdPct?: number | null;
  tone: HudTone;
}

export interface HudFeedRow {
  id: string;
  name: string;
  roleLabel: string;
  statusLabel: string;
  tone: HudTone;
  observedAt: string | null;
  ageText: string;
  authLabel: string;
  provenanceNote: string;
  sha256Short: string | null;
  synthetic: boolean;
}

export interface HudCorridorRow {
  id: string;
  hotkey: number | null;
  label: string;
  destination: string;
  distanceKm: number;
  travelTimeMin: number;
  fuelCost: number;
  eipStatusLabel: string;
  eipTone: HudTone;
  hazardLabel: string | null;
  droneVerified: boolean;
  reasons: string[];
  canDrive: boolean;
  canDrone: boolean;
  isFocused: boolean;
}

export interface HudAlertLine {
  timeLabel: string;
  tone: "info" | "warning" | "hazard" | "verified";
  text: string;
}

export interface OperationalHudModel {
  contextLabel: string;
  contextBadgeTone: "synthetic" | "replay";
  title: string;
  subtitle: string;
  utcClock: string;
  modeTag: string;
  verdictLabel: string;
  verdictCode: string;
  verdictTone: HudTone;
  verdictCaution: string;
  annunciators: HudAnnunciator[];
  gauges: HudGauge[];
  feeds: HudFeedRow[];
  corridors: HudCorridorRow[];
  limitations: string[];
  alerts: HudAlertLine[];
  traceabilityLine: string | null;
  busy?: boolean;
  onDriveEdge?: (edgeId: string) => void;
  onDroneEdge?: (edgeId: string) => void;
  onInspectEdge?: (edgeId: string) => void;
}

function clampPct(value: number): number {
  return Math.max(0, Math.min(100, Math.round(value)));
}

function formatUtcShort(ts: string | null | undefined): string {
  if (!ts) return "Unknown (null)";
  if (ts.length >= 16) {
    return `${ts.slice(0, 16).replace("T", " ")}Z`;
  }
  return ts;
}

function mapStatusToHudTone(status: string | null | undefined): HudTone {
  if (!status) return "muted";
  if (status === "authentication_failed" || status === "evidence_unsuitable") {
    return "danger";
  }
  if (status === "potential_conflict") return "conflict";
  if (status === "no_mapped_overlap" || status === "authenticated") return "neutral";
  return "muted";
}

function formatAgeDelta(observedAt: string | null | undefined, refAt: string): string {
  if (!observedAt) return "Unknown";
  const obsMs = Date.parse(observedAt);
  const refMs = Date.parse(refAt);
  if (Number.isNaN(obsMs) || Number.isNaN(refMs)) return "Unknown";
  const diffHours = (refMs - obsMs) / 36e5;
  if (Math.abs(diffHours) < 0.05) return "0.0 h";
  return diffHours >= 0 ? `+${diffHours.toFixed(1)} h` : `${diffHours.toFixed(1)} h`;
}

export interface GameHudAdapterCallbacks {
  busy: boolean;
  onDriveEdge: (edgeId: string) => void;
  onDroneEdge: (edgeId: string) => void;
  onInspectEdge: (edgeId: string) => void;
}

export function buildGameHudModel(
  snapshot: TacticalSnapshotResponse,
  callbacks: GameHudAdapterCallbacks,
): OperationalHudModel {
  const nodeById = new Map(snapshot.nodes.map((n) => [n.id, n]));
  const activeUnit =
    snapshot.state.units.find((u) => u.id === snapshot.state.active_unit_id) ??
    snapshot.state.units[0] ??
    null;
  const currentNode = nodeById.get(
    activeUnit ? activeUnit.current_node_id : snapshot.state.current_node_id,
  );
  const reachableEdges = snapshot.edges.filter((e) =>
    snapshot.reachable_edge_ids.includes(e.id),
  );
  const focusedEdge =
    snapshot.edges.find((e) => e.id === snapshot.focused_edge_id) ?? reachableEdges[0] ?? null;

  const stampedCount = snapshot.dispatches.filter((d) => d.player_stamp !== null).length;
  const acceptedDispatches = snapshot.dispatches.filter((d) => d.player_stamp === "accept");
  const flaggedCount = snapshot.dispatches.filter(
    (d) => d.player_stamp !== null && d.player_stamp !== "accept",
  ).length;

  // Determine headline verdict from focused edge assessment or reachable corridor consensus
  const focusedStatus = snapshot.focused_assessment?.status ?? focusedEdge?.eip_status ?? null;
  const statusMeta = focusedStatus
    ? STATUS_META[focusedStatus as AssessmentStatus] ?? STATUS_META.insufficient_evidence
    : null;

  const verdictLabel = statusMeta ? statusMeta.label : "Corridor Standing By";
  const verdictCode = focusedStatus ?? "standby";
  const verdictTone = mapStatusToHudTone(focusedStatus);
  const verdictCaution =
    statusMeta?.caution ??
    "Inspect raw UTC metadata, verify intel dispatches, and deploy Scout Drone on unmonitored corridors. Never infer safety from missing evidence.";

  // Galileo OSNMA annunciator state across dispatches
  const osnmaDispatches = snapshot.dispatches.filter((d) => d.supports_osnma_check);
  let osnmaValue = "NO BEACON";
  let osnmaTone: HudTone = "muted";
  let osnmaDetail = "No GNSS beacon in mission";
  if (osnmaDispatches.length > 0) {
    const failed = osnmaDispatches.find(
      (d) => d.osnma_result?.status === "authentication_failed",
    );
    const verified = osnmaDispatches.find((d) => d.osnma_result?.status === "authenticated");
    const unchecked = osnmaDispatches.filter((d) => !d.osnma_result).length;
    if (failed) {
      osnmaValue = "AUTH FAILED";
      osnmaTone = "danger";
      osnmaDetail = "1-bit ephemeris tamper detected";
    } else if (verified && unchecked === 0) {
      osnmaValue = "NAV AUTH OK";
      osnmaTone = "neutral";
      osnmaDetail = "Nav bits verified (not road safety)";
    } else {
      osnmaValue = `${unchecked} UNCHECKED`;
      osnmaTone = "conflict";
      osnmaDetail = "Run local 4-layer OSNMA audit";
    }
  }

  // Independence annunciator
  const indep = snapshot.focused_assessment?.independence;
  let indepValue = `${acceptedDispatches.length} ACCEPTED`;
  let indepTone: HudTone = acceptedDispatches.length > 0 ? "neutral" : "muted";
  let indepDetail = "Stamp intel to feed EIP";
  if (indep) {
    if (indep.status === "shared_dependencies_detected") {
      indepValue = "CORRELATED";
      indepTone = "conflict";
      indepDetail = `${indep.independent_group_count ?? "?"} grp / ${indep.assessed_source_count} src`;
    } else if (indep.status === "distinct_declared_sources") {
      indepValue = `${indep.independent_group_count ?? "?"} GRP / ${indep.assessed_source_count} SRC`;
      indepTone = "neutral";
      indepDetail = "Distinct declared sources";
    } else if (indep.status === "single_source") {
      indepValue = "1 SOURCE";
      indepTone = "muted";
      indepDetail = "Single active source";
    } else {
      indepValue = "UNKNOWN";
      indepTone = "muted";
      indepDetail = `${indep.assessed_source_count} source(s) checked`;
    }
  }

  const annunciators: HudAnnunciator[] = [
    {
      id: "eip-verdict",
      label: "Focused EIP",
      value: verdictLabel,
      tone: verdictTone,
      detail: focusedEdge ? focusedEdge.label : "No focused leg",
    },
    {
      id: "intel-audit",
      label: "Intel Audit",
      value: `${stampedCount} / ${snapshot.dispatches.length}`,
      tone: stampedCount < snapshot.dispatches.length ? "conflict" : "neutral",
      detail: `${acceptedDispatches.length} accepted · ${flaggedCount} flagged`,
    },
    {
      id: "osnma-lock",
      label: "Galileo OSNMA",
      value: osnmaValue,
      tone: osnmaTone,
      detail: osnmaDetail,
    },
    {
      id: "independence",
      label: "Independence",
      value: indepValue,
      tone: indepTone,
      detail: indepDetail,
    },
  ];

  // Telemetry gauges: storm clock, vehicle integrity, fuel, drones/objectives + any real sensor readings
  const timePct = clampPct((snapshot.state.elapsed_min / Math.max(1, snapshot.time_budget_min)) * 100);
  const fuelVal = activeUnit ? activeUnit.fuel : snapshot.state.fuel;
  const fuelMax = Math.max(1, activeUnit ? activeUnit.starting_fuel : snapshot.starting_fuel);
  const fuelPct = clampPct((fuelVal / fuelMax) * 100);
  const integrityVal = activeUnit ? activeUnit.integrity_pct : snapshot.state.integrity_pct;

  const unitCapability = activeUnit
    ? activeUnit.accessible
      ? "Wheelchair Lift"
      : snapshot.mode_label === "Maritime"
        ? activeUnit.can_ford_shallow_flood
          ? "All-Weather Swell"
          : "Calm Sea Lanes"
        : activeUnit.can_ford_shallow_flood
          ? "Fords Shallow Flood"
          : activeUnit.passenger_capacity > 0
            ? `Coach (${activeUnit.passengers_onboard}/${activeUnit.passenger_capacity} seats)`
            : "Dry Road Only"
    : snapshot.vehicle_name;

  const gauges: HudGauge[] = [
    {
      id: "storm-clock",
      label: "Storm Clock",
      valueText: `${snapshot.state.elapsed_min} / ${snapshot.time_budget_min} min`,
      subtext: snapshot.storm_phase_label,
      pct: timePct,
      thresholdPct: 80,
      tone:
        snapshot.state.elapsed_min >= snapshot.time_budget_min - 6
          ? "danger"
          : snapshot.storm_phase >= 3
            ? "conflict"
            : "water",
    },
    {
      id: "vehicle-integrity",
      label: activeUnit ? `${activeUnit.icon} ${activeUnit.name}` : "Vehicle Integrity",
      valueText: `${integrityVal}%`,
      subtext: `At ${currentNode?.label ?? snapshot.state.current_node_id} · ${unitCapability}`,
      pct: clampPct(integrityVal),
      tone: integrityVal < 70 ? "danger" : "neutral",
    },
    {
      id: "fuel-reserve",
      label: "Fuel Reserve",
      valueText: `${fuelVal} / ${fuelMax}`,
      subtext: `Hazards hit: ${snapshot.state.hazard_hits}`,
      pct: fuelPct,
      tone: fuelPct <= 25 ? "conflict" : "neutral",
    },
    {
      id: "recon-drones",
      label: "Scout Drone",
      valueText: `${snapshot.state.drone_charges} / ${snapshot.starting_drones} bat`,
      subtext:
        snapshot.evac_groups.length > 0
          ? `Evacuated: ${snapshot.total_evacuated}/${snapshot.total_evac_target} sheltered`
          : snapshot.distress_calls.length > 0
            ? `SOS resolved: ${Object.keys(snapshot.state.completed_call_ids).length}/${snapshot.distress_calls.length}`
            : "Scans OUTSIDE_COVERAGE links (+2m)",
      pct: clampPct(
        (snapshot.state.drone_charges / Math.max(1, snapshot.starting_drones)) * 100,
      ),
      tone: snapshot.state.drone_charges === 0 ? "muted" : "water",
    },
  ];

  // Dynamic sensor gauges from accepted dispatches (bridges Mission 000 / Game -> Inspector!)
  for (const d of acceptedDispatches) {
    if (typeof d.raw_attributes.stage_maod === "number") {
      const stage = d.raw_attributes.stage_maod;
      const p95 =
        typeof d.raw_attributes.historical_p95_maod === "number"
          ? d.raw_attributes.historical_p95_maod
          : null;
      const maxVal =
        typeof d.raw_attributes.historical_max_maod === "number"
          ? d.raw_attributes.historical_max_maod
          : p95
            ? p95 + 1.5
            : stage + 1;
      const minVal =
        typeof d.raw_attributes.historical_median_maod === "number"
          ? d.raw_attributes.historical_median_maod - 1.5
          : stage - 3;
      const span = Math.max(0.5, maxVal - minVal);
      gauges.push({
        id: `sensor-stage-${d.id}`,
        label: "Hydrometric Gauge",
        valueText: `${stage.toFixed(2)} mAOD`,
        subtext: p95 ? `p95 threshold: ${p95.toFixed(2)} mAOD (indirect)` : "Indirect gauge telemetry",
        pct: clampPct(((stage - minVal) / span) * 100),
        thresholdPct: p95 ? clampPct(((p95 - minVal) / span) * 100) : null,
        tone: p95 && stage >= p95 ? "conflict" : "water",
      });
    }
    if (typeof d.raw_attributes.rain_mm === "number") {
      const rain = d.raw_attributes.rain_mm;
      const cum5 = d.raw_attributes.cumulative_5day_rain_mm;
      gauges.push({
        id: `sensor-rain-${d.id}`,
        label: "Regional Rainfall",
        valueText: `${rain.toFixed(1)} mm/day`,
        subtext:
          typeof cum5 === "number"
            ? `5-day cumulative: ${cum5.toFixed(1)} mm (indirect)`
            : "Indirect weather telemetry",
        pct: clampPct((rain / 30) * 100),
        tone: rain >= 10 ? "conflict" : "water",
      });
    }
  }

  // Interactive reachable corridor rows
  const corridors: HudCorridorRow[] = reachableEdges.map((edge, idx) => {
    const destId =
      edge.from_node === snapshot.state.current_node_id ? edge.to_node : edge.from_node;
    const dest = nodeById.get(destId);
    const edgeMeta =
      STATUS_META[edge.eip_status as AssessmentStatus] ?? STATUS_META.insufficient_evidence;
    const isHazard = edge.discovered_hazard && edge.discovered_hazard !== "clear";
    const hazardLabel =
      edge.discovered_hazard === "shallow_flood"
        ? "SHALLOW FLOOD (4×4)"
        : isHazard
          ? edge.discovered_hazard?.replace("_", " ").toUpperCase() ?? null
          : null;

    return {
      id: edge.id,
      hotkey: idx < 4 ? idx + 1 : null,
      label: edge.label,
      destination: dest?.label ?? destId,
      distanceKm: edge.distance_km,
      travelTimeMin: edge.travel_time_min,
      fuelCost: edge.fuel_cost,
      eipStatusLabel: edgeMeta.label,
      eipTone: mapStatusToHudTone(edge.eip_status),
      hazardLabel,
      droneVerified: edge.drone_verified,
      reasons: edge.eip_reasons,
      canDrive: snapshot.state.status === "active" && fuelVal >= edge.fuel_cost,
      canDrone:
        snapshot.state.status === "active" &&
        snapshot.state.drone_charges > 0 &&
        !edge.drone_verified,
      isFocused: snapshot.focused_edge_id === edge.id,
    };
  });

  // Intel & evidence feeds matrix
  const feeds: HudFeedRow[] = snapshot.dispatches.map((d) => {
    const isAccepted = d.player_stamp === "accept";
    const isFlagged = d.player_stamp !== null && !isAccepted;
    const statusLabel = isAccepted
      ? "ACCEPTED"
      : isFlagged
        ? d.player_stamp?.replace("flag_", "FLAG: ").toUpperCase() ?? "FLAGGED"
        : "UNSTAMPED";
    const tone: HudTone =
      d.osnma_result?.status === "authentication_failed" || d.raw_authentication === "failed"
        ? "danger"
        : isAccepted
          ? "neutral"
          : isFlagged
            ? "muted"
            : "conflict";

    const authLabel = d.osnma_result
      ? d.osnma_result.status === "authenticated"
        ? "OSNMA Verified (Nav Only)"
        : d.osnma_result.status
      : d.raw_authentication ?? "unknown";

    const upstream =
      d.raw_upstream_datasets.length > 0
        ? `Upstream: ${d.raw_upstream_datasets.join(", ")}`
        : d.raw_derived_from.length > 0
          ? `Derived: ${d.raw_derived_from.join(", ")}`
          : d.raw_publisher ?? d.sender;

    return {
      id: d.id,
      name: d.title,
      roleLabel: d.is_eip_evidence ? "EIP Feed" : "Unverified Report",
      statusLabel,
      tone,
      observedAt: d.raw_observed_at ?? d.reported_timestamp,
      ageText: formatAgeDelta(d.raw_observed_at ?? d.reported_timestamp, snapshot.mission_time_utc),
      authLabel,
      provenanceNote: upstream,
      sha256Short: d.evidence_record?.sha256 ? d.evidence_record.sha256.slice(0, 12) : null,
      synthetic: d.evidence_record ? d.evidence_record.synthetic : snapshot.synthetic,
    };
  });

  const alerts: HudAlertLine[] = [...snapshot.state.comms_log]
    .reverse()
    .slice(0, 6)
    .map((entry) => ({
      timeLabel: `T+${entry.time_min}m`,
      tone: entry.tone,
      text: entry.message,
    }));

  const limitations =
    snapshot.focused_assessment?.limitations.slice(0, 3) ?? [
      "Training exercise runs on an isolated in-memory EIP store; never operational emergency alerts.",
      "Absence of mapped flood overlap is NOT proof of road safety.",
    ];

  return {
    contextLabel: snapshot.historical_replay
      ? `HISTORICAL REPLAY · ${snapshot.code}`
      : `SYNTHETIC EXERCISE · ${snapshot.code}`,
    contextBadgeTone: snapshot.historical_replay ? "replay" : "synthetic",
    title: `${snapshot.title} — Operational HUD`,
    subtitle: `${snapshot.location_label} · ${snapshot.mode_label}`,
    utcClock: formatUtcShort(snapshot.mission_time_utc),
    modeTag: snapshot.storm_phase_label,
    verdictLabel,
    verdictCode,
    verdictTone,
    verdictCaution,
    annunciators,
    gauges,
    feeds,
    corridors,
    limitations,
    alerts,
    traceabilityLine: snapshot.focused_assessment?.traceability
      ? `Policy ${snapshot.focused_assessment.traceability.policy_version} · SHA ${snapshot.focused_assessment.traceability.input_fingerprint.slice(0, 16)}…`
      : null,
    busy: callbacks.busy,
    onDriveEdge: callbacks.onDriveEdge,
    onDroneEdge: callbacks.onDroneEdge,
    onInspectEdge: callbacks.onInspectEdge,
  };
}

export interface InspectorHudAdapterInput {
  domain: "environmental" | "subsea" | "galileo";
  claimId: string;
  claimType: string;
  claimedAt: string;
  assessmentMode: "retrospective" | "decision_time";
  decisionTime: string;
  assessedAtHeader: string | null;
  assessment: AssessmentResponse | null;
  evidenceItems: Evidence[];
  activePresetLabel: string | null;
  anySynthetic: boolean;
  mockMode: boolean;
}

export function buildInspectorHudModel(input: InspectorHudAdapterInput): OperationalHudModel {
  const {
    domain,
    claimId,
    claimType,
    claimedAt,
    assessmentMode,
    decisionTime,
    assessment,
    evidenceItems,
    activePresetLabel,
    anySynthetic,
    mockMode,
  } = input;

  const policyWindowHours = domain === "galileo" ? 1 : domain === "subsea" ? 12 : 24;
  const baseMeta = assessment ? STATUS_META[assessment.status] : null;

  let verdictCaution =
    baseMeta?.caution ??
    "Submit or update a claim to run deterministic EIP assessment. Never infer safety or authenticity from missing evidence.";
  if (domain === "subsea" && assessment) {
    if (assessment.status === "potential_conflict") {
      verdictCaution =
        "A SAR overlap is a potential anchor-drag/interference conflict — NOT proof of physical cable severance or sabotage.";
    } else if (assessment.status === "no_mapped_overlap") {
      verdictCaution =
        "No mapped vessel overlap is NOT proof of seabed cable integrity or absence of subsurface activity.";
    } else if (assessment.status === "insufficient_evidence") {
      verdictCaution = "Insufficient evidence cannot certify cable corridor safety or integrity.";
    }
  }

  const verdictLabel = baseMeta ? baseMeta.label : "Ready to Assess";
  const verdictCode = assessment?.status ?? "pending";
  const verdictTone = mapStatusToHudTone(assessment?.status);

  // Temporal gating annunciator
  const excludedCount =
    (assessment?.temporal_context?.excluded_not_available_ids.length ?? 0) +
    (assessment?.temporal_context?.unknown_availability_ids.length ?? 0);
  const temporalAnnunciator: HudAnnunciator = {
    id: "temporal-gate",
    label: "Temporal Gate",
    value: assessmentMode === "decision_time" ? "DECISION-TIME" : "RETROSPECTIVE",
    tone: excludedCount > 0 ? "conflict" : "water",
    detail:
      assessmentMode === "decision_time"
        ? excludedCount > 0
          ? `${excludedCount} excluded at ${formatUtcShort(decisionTime)}`
          : `Cutoff ${formatUtcShort(decisionTime)}`
        : `${policyWindowHours}h relevance window`,
  };

  // Independence annunciator
  const indep = assessment?.independence;
  const indepAnnunciator: HudAnnunciator = {
    id: "independence",
    label: "Independence",
    value: !indep
      ? `${evidenceItems.length} LOADED`
      : indep.status === "shared_dependencies_detected"
        ? "CORRELATED"
        : indep.independent_group_count !== null
          ? `${indep.independent_group_count} GRP / ${indep.assessed_source_count} SRC`
          : "UNKNOWN",
    tone: !indep
      ? "muted"
      : indep.status === "shared_dependencies_detected"
        ? "conflict"
        : indep.status === "distinct_declared_sources"
          ? "neutral"
          : "muted",
    detail: indep ? INDEPENDENCE_LABELS[indep.status] : "Pending assessment",
  };

  // Authentication annunciator
  const failedAuthCount = evidenceItems.filter((e) => e.authentication === "failed").length;
  const verifiedAuthCount = evidenceItems.filter((e) => e.authentication === "verified").length;
  const authAnnunciator: HudAnnunciator = {
    id: "auth-state",
    label: "Auth / Crypto",
    value:
      failedAuthCount > 0
        ? `${failedAuthCount} FAILED`
        : verifiedAuthCount > 0
          ? `${verifiedAuthCount} LOCAL VERIFIED`
          : "UNVERIFIED",
    tone: failedAuthCount > 0 ? "danger" : verifiedAuthCount > 0 ? "neutral" : "muted",
    detail:
      failedAuthCount > 0
        ? "Excluded by integrity engine"
        : verifiedAuthCount > 0
          ? "Local cryptographic verification"
          : "Provider auth unknown (SHA = bytes only)",
  };

  const annunciators: HudAnnunciator[] = [
    {
      id: "eip-verdict",
      label: "EIP Verdict",
      value: verdictLabel,
      tone: verdictTone,
      detail: claimType,
    },
    temporalAnnunciator,
    indepAnnunciator,
    authAnnunciator,
  ];

  // Telemetry gauges
  const gauges: HudGauge[] = [];

  // 1. Temporal freshness gauge from findings
  const ages = (assessment?.findings ?? [])
    .map((f) => f.age_hours)
    .filter((a): a is number => typeof a === "number");
  if (ages.length > 0) {
    const maxAge = Math.max(...ages);
    const minAge = Math.min(...ages);
    const stale = maxAge > policyWindowHours;
    gauges.push({
      id: "freshness-window",
      label: "Observation Freshness",
      valueText:
        ages.length > 1
          ? `${minAge.toFixed(1)}–${maxAge.toFixed(1)} h`
          : `${maxAge.toFixed(2)} h`,
      subtext: `Policy window: ${policyWindowHours} h (${stale ? "exceeds window" : "within window"})`,
      pct: clampPct((maxAge / (policyWindowHours * 1.25)) * 100),
      thresholdPct: 80,
      tone: stale ? "conflict" : "water",
    });
  } else {
    gauges.push({
      id: "freshness-window",
      label: "Observation Freshness",
      valueText: "Awaiting eval",
      subtext: `Policy window: ${policyWindowHours} h`,
      pct: null,
      tone: "muted",
    });
  }

  // 2. Source independence & artifact digest coverage
  const hashedCount = evidenceItems.filter((e) => Boolean(e.sha256)).length;
  gauges.push({
    id: "artifact-digests",
    label: "Raw Artifact SHA-256",
    valueText: `${hashedCount} / ${evidenceItems.length}`,
    subtext: "Local byte integrity only (not source authenticity)",
    pct: evidenceItems.length > 0 ? clampPct((hashedCount / evidenceItems.length) * 100) : 0,
    tone: hashedCount > 0 ? "neutral" : "muted",
  });

  // 3. Domain-specific real sensor & crypto telemetry extracted directly from Evidence.attributes
  for (const ev of evidenceItems) {
    const attrs = ev.attributes ?? {};
    if (typeof attrs.stage_maod === "number") {
      const stage = attrs.stage_maod;
      const median =
        typeof attrs.historical_median_maod === "number" ? attrs.historical_median_maod : stage - 2;
      const p95 = typeof attrs.historical_p95_maod === "number" ? attrs.historical_p95_maod : null;
      const p99 = typeof attrs.historical_p99_maod === "number" ? attrs.historical_p99_maod : null;
      const maxVal =
        typeof attrs.historical_max_maod === "number" ? attrs.historical_max_maod : stage + 0.5;
      const minVal = median - 1.0;
      const span = Math.max(0.5, maxVal - minVal);
      gauges.push({
        id: `gauge-stage-${ev.id}`,
        label: "GSI Water Level",
        valueText: `${stage.toFixed(2)} mAOD`,
        subtext: `Median ${median.toFixed(2)} · p99 ${p99?.toFixed(2) ?? "?"} · max ${maxVal.toFixed(2)}`,
        pct: clampPct(((stage - minVal) / span) * 100),
        thresholdPct: p95 ? clampPct(((p95 - minVal) / span) * 100) : null,
        tone: p95 && stage >= p95 ? "conflict" : "water",
      });
    }
    if (typeof attrs.rain_mm === "number") {
      const rain = attrs.rain_mm;
      const cum5 = attrs.cumulative_5day_rain_mm;
      gauges.push({
        id: `gauge-rain-${ev.id}`,
        label: "Met Éireann Rainfall",
        valueText: `${rain.toFixed(1)} mm/day`,
        subtext:
          typeof cum5 === "number"
            ? `5-day cumulative: ${cum5.toFixed(1)} mm (indirect)`
            : "Indirect meteorological reading",
        pct: clampPct((rain / 30) * 100),
        tone: rain >= 10 ? "conflict" : "water",
      });
    }
    if (typeof attrs.attenuation_spike_db === "number") {
      const db = attrs.attenuation_spike_db;
      const kmPost = attrs.fault_km_post;
      gauges.push({
        id: `gauge-otdr-${ev.id}`,
        label: "Dublin CLS OTDR",
        valueText: `+${db.toFixed(1)} dB`,
        subtext:
          typeof kmPost === "number"
            ? `Attenuation spike @ km ${kmPost} (indirect)`
            : "Optical backscatter anomaly (indirect)",
        pct: clampPct((db / 10) * 100),
        thresholdPct: 30,
        tone: db >= 3.0 ? "conflict" : "water",
      });
    }
    if (typeof attrs.ais_dark_minutes === "number") {
      const mins = attrs.ais_dark_minutes;
      gauges.push({
        id: `gauge-ais-${ev.id}`,
        label: "Howth VHF AIS",
        valueText: `${mins} min dark`,
        subtext:
          typeof attrs.anomaly_type === "string"
            ? attrs.anomaly_type
            : "Coastal AIS transponder blackout",
        pct: clampPct((mins / 60) * 100),
        thresholdPct: 25,
        tone: mins >= 15 ? "conflict" : "water",
      });
    }
    if (
      typeof attrs.tag0_verified_count === "number" &&
      typeof attrs.tag0_checked_count === "number"
    ) {
      const ver = attrs.tag0_verified_count;
      const chk = attrs.tag0_checked_count;
      const tesla = attrs.tesla_verified_subframes;
      const failed = ver < chk || ev.authentication === "failed";
      gauges.push({
        id: `gauge-osnma-${ev.id}`,
        label: "OSNMA ADKD=0 Tags",
        valueText: `${ver} / ${chk}`,
        subtext: `TESLA subframes: ${String(tesla ?? "?")} · PKID ${String(attrs.pkid ?? "?")}`,
        pct: chk > 0 ? clampPct((ver / chk) * 100) : 0,
        tone: failed ? "danger" : "neutral",
      });
    }
  }

  // Feed rows combining loaded Evidence + Assessment findings
  const findingById = new Map((assessment?.findings ?? []).map((f) => [f.evidence_id, f]));
  const feeds: HudFeedRow[] = evidenceItems.map((ev) => {
    const finding = findingById.get(ev.id);
    const isIndirect =
      ev.attributes?.evidence_role === "indirect_contextual" ||
      ev.kind === "hydrometric_water_level" ||
      ev.kind === "meteorological_rainfall" ||
      ev.kind === "cable_otdr_fault" ||
      ev.kind === "ais_track_anomaly";
    const roleLabel =
      ev.kind === "gnss_osnma_auth"
        ? "OSNMA Crypto"
        : isIndirect
          ? "Indirect Context"
          : "Direct Spatial";
    const statusLabel = finding ? finding.status : "LOADED";
    const tone: HudTone =
      ev.authentication === "failed" || finding?.status === "authentication_failed"
        ? "danger"
        : finding?.status === "potential_conflict" || finding?.status === "contextual_support"
          ? "conflict"
          : finding?.status === "no_mapped_overlap" || finding?.status === "authenticated"
            ? "neutral"
            : "muted";

    return {
      id: ev.id,
      name: ev.product_id ?? ev.id,
      roleLabel,
      statusLabel,
      tone,
      observedAt: ev.observed_at,
      ageText:
        finding && finding.age_hours !== null
          ? `${finding.age_hours.toFixed(2)} h`
          : formatAgeDelta(ev.observed_at, claimedAt),
      authLabel:
        ev.authentication === "verified"
          ? "Verified (local)"
          : ev.authentication === "failed"
            ? "Failed (excluded)"
            : "Unknown",
      provenanceNote: ev.provenance?.publishing_organisation ?? ev.source,
      sha256Short: ev.sha256 ? ev.sha256.slice(0, 12) : null,
      synthetic: ev.synthetic,
    };
  });

  const alerts: HudAlertLine[] = (assessment?.reasons ?? []).map((code) => ({
    timeLabel: assessment?.policy_version ?? "EIP",
    tone:
      code.includes("FAILED") || code.includes("UNSUITABLE")
        ? "hazard"
        : code.includes("INTERSECTS") ||
            code.includes("OVER_CABLE") ||
            code.includes("STALE") ||
            code.includes("OUTSIDE") ||
            code.includes("NOT_AVAILABLE")
          ? "warning"
          : code.includes("VERIFIED")
            ? "verified"
            : "info",
    text: code,
  }));

  const contextLabel = mockMode
    ? "MOCK MODE · SYNTHETIC FIXTURE"
    : domain === "subsea"
      ? "SYNTHETIC SCENARIO · IRISH SEA SUBSEA"
      : domain === "galileo"
        ? "HISTORICAL REPLAY · GALILEO OSNMA"
        : anySynthetic
          ? "HISTORICAL REPLAY · SYNTHETIC CLAIM"
          : "HISTORICAL REPLAY · OPERATIONAL EIP";

  return {
    contextLabel,
    contextBadgeTone: mockMode || domain === "subsea" ? "synthetic" : "replay",
    title: activePresetLabel ? `${activePresetLabel}` : `Claim ${claimId}`,
    subtitle: `${claimType} · ${evidenceItems.length} source(s) in active store`,
    utcClock: formatUtcShort(claimedAt),
    modeTag: assessmentMode === "decision_time" ? "DECISION-TIME AUDIT" : "RETROSPECTIVE REPLAY",
    verdictLabel,
    verdictCode,
    verdictTone,
    verdictCaution,
    annunciators,
    gauges,
    feeds,
    corridors: [],
    limitations: assessment?.limitations ?? [
      "EIP provides deterministic evidence consistency assessment — never a truth oracle or safety certification.",
    ],
    alerts,
    traceabilityLine: assessment?.traceability
      ? `Policy ${assessment.traceability.policy_id} (${assessment.traceability.policy_version}) · SHA ${assessment.traceability.input_fingerprint.slice(0, 16)}…`
      : null,
  };
}
