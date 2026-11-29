"""Subsea cable corridor integrity assessment policy (policy_version: subsea-cable-0.1).

Evaluates synthetic/demonstration claims asserting a subsea fiber-optic cable
corridor (`subsea_cable_corridor_clear`, GeoJSON LineString) is free of
mapped vessel/anchor-drag interference using:
- Direct spatial evidence (`sar_vessel_detection`, Polygon/MultiPolygon):
  can establish `potential_conflict` (`SAR_VESSEL_OVER_CABLE`) or
  `no_mapped_overlap` (`NO_MAPPED_VESSEL_OVERLAP`, when documented swath
  coverage encloses the full cable segment).
- Optional independent indirect/contextual evidence (`cable_otdr_fault`,
  `ais_track_anomaly`, Point geometries): enrich corroboration and source
  independence (`contextual_support` / `contextual_neutral`), but NEVER alone
  establish `potential_conflict` or `no_mapped_overlap`.
"""

from __future__ import annotations

import math

from shapely.geometry import Point

from core.models import (
    ClaimRequest,
    Evidence,
    EvidenceFinding,
    IndependenceSummary,
    PolicySpec,
)
from core.policy import (
    AssessmentContext,
    ClaimValidationError,
    EvidenceContext,
    PolicyDecision,
)
from core.spatial import evaluate_spatial_relation, to_shapely

POLICY_ID = "subsea-cable"
POLICY_VERSION = "subsea-cable-0.1"
DEFAULT_MAX_AGE_HOURS = 12.0
DEFAULT_OTDR_RADIUS_KM = 15.0
DEFAULT_AIS_RADIUS_KM = 25.0

DIRECT_EVIDENCE_KINDS = ("sar_vessel_detection",)
OPTIONAL_CONTEXTUAL_KINDS = ("cable_otdr_fault", "ais_track_anomaly")


def _haversine_km(lon1: float, lat1: float, lon2: float, lat2: float) -> float:
    r_km = 6371.0088
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlambda = math.radians(lon2 - lon1)
    a = (
        math.sin(dphi / 2.0) ** 2
        + math.cos(phi1) * math.cos(phi2) * math.sin(dlambda / 2.0) ** 2
    )
    return 2.0 * r_km * math.atan2(math.sqrt(a), math.sqrt(1.0 - a))


def _min_distance_point_to_line_km(pt_lon: float, pt_lat: float, claim_geom) -> float:
    nearest = claim_geom.interpolate(claim_geom.project(Point(pt_lon, pt_lat)))
    return _haversine_km(pt_lon, pt_lat, nearest.x, nearest.y)


class SubseaCablePolicy:
    """Evaluates subsea cable corridor clearance claims against SAR vessel & contextual sensors."""

    def __init__(
        self,
        max_age_hours: float = DEFAULT_MAX_AGE_HOURS,
        otdr_radius_km: float = DEFAULT_OTDR_RADIUS_KM,
        ais_radius_km: float = DEFAULT_AIS_RADIUS_KM,
    ) -> None:
        self._max_age_hours = max_age_hours
        self._otdr_radius_km = otdr_radius_km
        self._ais_radius_km = ais_radius_km
        self._spec = PolicySpec(
            policy_id=POLICY_ID,
            policy_version=POLICY_VERSION,
            name="Subsea Cable Corridor vs SAR Vessel & Sensor Corroboration",
            description=(
                "Evaluates whether direct maritime SAR vessel/anchor-zone detections overlap a "
                "claimed subsea fiber-optic cable LineString within a configured freshness window, "
                "enriched with optional independent indirect sensors (cable landing station OTDR "
                "fiber reflectometry and coastal AIS transponder-gap alerts)."
            ),
            supported_claim_types=["subsea_cable_corridor_clear"],
            required_evidence_kinds=list(DIRECT_EVIDENCE_KINDS),
            optional_evidence_kinds=list(OPTIONAL_CONTEXTUAL_KINDS),
            evidence_relevance_criteria=[
                "Direct evidence: kind equals 'sar_vessel_detection' with valid WGS84 Polygon/MultiPolygon.",
                f"Optional indirect evidence: 'cable_otdr_fault' within {otdr_radius_km:g} km of the cable segment.",
                f"Optional indirect evidence: 'ais_track_anomaly' within {ais_radius_km:g} km of the cable segment.",
                f"Observation timestamp within {max_age_hours:g} hours of claimed_at.",
                "In decision_time mode, evidence must be observed and demonstrably available on or before decision_time.",
            ],
            assessment_rules_summary=[
                "Intersecting fresh direct sar_vessel_detection -> potential_conflict (SAR_VESSEL_OVER_CABLE).",
                "Non-intersecting fresh direct sar_vessel_detection whose documented swath coverage encloses the entire cable -> no_mapped_overlap (NO_MAPPED_VESSEL_OVERLAP).",
                "Indirect observations (cable_otdr_fault, ais_track_anomaly) produce contextual_support/contextual_neutral findings only and NEVER alone trigger potential_conflict or no_mapped_overlap.",
                "If only indirect contextual sensors qualify without direct SAR coverage -> insufficient_evidence (INDIRECT_EVIDENCE_ONLY).",
            ],
            thresholds={
                "max_age_hours": max_age_hours,
                "otdr_radius_km": otdr_radius_km,
                "ais_radius_km": ais_radius_km,
            },
            possible_outcomes=[
                "potential_conflict",
                "no_mapped_overlap",
                "insufficient_evidence",
            ],
            reason_explanations={
                "SAR_VESSEL_OVER_CABLE": (
                    "Qualifying direct SAR vessel/anchor-drag detection overlaps the claimed subsea cable corridor."
                ),
                "NO_MAPPED_VESSEL_OVERLAP": (
                    "Fresh direct SAR acquisition with documented swath coverage enclosing the cable shows no mapped vessel overlap (NOT proof of cable integrity)."
                ),
                "OTDR_ATTENUATION_ANOMALY": (
                    "Cable landing station OTDR recorded elevated optical attenuation spike (>= 2.5 dB); indirect context only."
                ),
                "OTDR_NOMINAL": (
                    "Cable landing station OTDR optical trace is within nominal limits; indirect context only."
                ),
                "AIS_DARK_VESSEL_ANOMALY": (
                    "Coastal maritime receiver logged a >= 20 minute AIS blackout/track jump near the corridor; indirect context only."
                ),
                "AIS_NOMINAL": (
                    "Coastal AIS traffic near the subsea corridor appears nominal; indirect context only."
                ),
                "INDIRECT_EVIDENCE_ONLY": (
                    "Only indirect contextual sensors (OTDR/AIS) qualified; direct spatial SAR evidence is required to evaluate corridor overlap."
                ),
                "OBSERVATION_STALE": (
                    f"Absolute time difference between observation and claim exceeds {max_age_hours:g} hours."
                ),
                "OBSERVATION_TIME_UNKNOWN": (
                    "Evidence record has no documented acquisition timestamp (observed_at is null)."
                ),
                "COVERAGE_UNKNOWN": (
                    "No documented SAR swath coverage polygon is present, so a negative finding cannot be made."
                ),
                "OUTSIDE_COVERAGE": (
                    "Part or all of the claimed cable lies outside documented SAR coverage or sensor relevance radius."
                ),
                "NO_EVIDENCE": "No relevant maritime SAR or contextual subsea evidence records were available.",
                "AUTHENTICATION_FAILED": (
                    "Evidence item failed cryptographic authentication and was excluded from conflict determination."
                ),
                "NOT_AVAILABLE_AT_DECISION_TIME": (
                    "Evidence was observed or became available after the specified decision_time."
                ),
                "AVAILABILITY_TIME_UNKNOWN": (
                    "Evidence lacks a documented available_at timestamp for decision-time verification."
                ),
            },
            known_limitations=[
                "SAR vessel overlap indicates a potential interference/anchor-drag conflict only; it does NOT prove deliberate sabotage or physical cable severance.",
                "Absence of mapped SAR vessel overlap does NOT prove cable integrity or rule out subsurface/stealth activity or unmonitored time gaps.",
                "OTDR reflectometry and AIS anomaly feeds are indirect contextual indicators and never substitute for direct seabed/maritime inspection.",
                f"The {max_age_hours:g}-hour freshness window is a configurable demonstration policy threshold.",
            ],
        )

    @property
    def spec(self) -> PolicySpec:
        return self._spec

    def validate_claim(self, claim: ClaimRequest) -> None:
        if claim.geometry is None or claim.geometry.type != "LineString":
            raise ClaimValidationError(
                "subsea_cable_corridor_clear claims require a valid WGS84 GeoJSON LineString geometry.",
                field_path="geometry",
            )

    def is_evidence_relevant(self, claim: ClaimRequest, evidence: Evidence) -> bool:
        return evidence.kind in DIRECT_EVIDENCE_KINDS or evidence.kind in OPTIONAL_CONTEXTUAL_KINDS

    def _evaluate_direct_sar(
        self,
        claim: ClaimRequest,
        evidence: Evidence,
        age_hours: float,
    ) -> EvidenceFinding:
        if evidence.geometry is None or evidence.geometry.type not in ("Polygon", "MultiPolygon"):
            return EvidenceFinding(
                evidence_id=evidence.id,
                status="insufficient_evidence",
                age_hours=age_hours,
                reasons=["COVERAGE_UNKNOWN"],
            )

        claim_geom = to_shapely(claim.geometry)  # type: ignore[arg-type]
        vessel_geom = to_shapely(evidence.geometry)
        cov_geom = to_shapely(evidence.coverage) if evidence.coverage is not None else None
        spatial = evaluate_spatial_relation(claim_geom, vessel_geom, cov_geom)

        if spatial.has_coverage and not spatial.intersects_coverage:
            return EvidenceFinding(
                evidence_id=evidence.id,
                status="insufficient_evidence",
                age_hours=age_hours,
                reasons=["OUTSIDE_COVERAGE"],
            )

        if spatial.intersects_observation:
            return EvidenceFinding(
                evidence_id=evidence.id,
                status="potential_conflict",
                age_hours=age_hours,
                reasons=["SAR_VESSEL_OVER_CABLE"],
            )

        if not spatial.has_coverage:
            return EvidenceFinding(
                evidence_id=evidence.id,
                status="insufficient_evidence",
                age_hours=age_hours,
                reasons=["COVERAGE_UNKNOWN"],
            )

        if spatial.fully_within_coverage:
            return EvidenceFinding(
                evidence_id=evidence.id,
                status="no_mapped_overlap",
                age_hours=age_hours,
                reasons=["NO_MAPPED_VESSEL_OVERLAP"],
            )

        return EvidenceFinding(
            evidence_id=evidence.id,
            status="insufficient_evidence",
            age_hours=age_hours,
            reasons=["OUTSIDE_COVERAGE"],
        )

    def _evaluate_contextual_sensor(
        self,
        claim: ClaimRequest,
        evidence: Evidence,
        age_hours: float,
    ) -> EvidenceFinding:
        if evidence.geometry is None or evidence.geometry.type != "Point":
            return EvidenceFinding(
                evidence_id=evidence.id,
                status="insufficient_evidence",
                age_hours=age_hours,
                reasons=["OUTSIDE_COVERAGE"],
            )

        claim_geom = to_shapely(claim.geometry)  # type: ignore[arg-type]
        lon, lat = evidence.geometry.coordinates[0], evidence.geometry.coordinates[1]
        dist_km = _min_distance_point_to_line_km(lon, lat, claim_geom)
        radius_km = (
            self._otdr_radius_km
            if evidence.kind == "cable_otdr_fault"
            else self._ais_radius_km
        )
        if dist_km > radius_km:
            return EvidenceFinding(
                evidence_id=evidence.id,
                status="insufficient_evidence",
                age_hours=age_hours,
                reasons=["OUTSIDE_COVERAGE"],
            )

        if evidence.kind == "cable_otdr_fault":
            attenuation_db = float(evidence.attributes.get("attenuation_spike_db", 0.0))
            if attenuation_db >= 2.5:
                return EvidenceFinding(
                    evidence_id=evidence.id,
                    status="contextual_support",
                    age_hours=age_hours,
                    reasons=["OTDR_ATTENUATION_ANOMALY"],
                )
            return EvidenceFinding(
                evidence_id=evidence.id,
                status="contextual_neutral",
                age_hours=age_hours,
                reasons=["OTDR_NOMINAL"],
            )

        ais_dark_min = float(evidence.attributes.get("ais_dark_minutes", 0.0))
        if ais_dark_min >= 20.0:
            return EvidenceFinding(
                evidence_id=evidence.id,
                status="contextual_support",
                age_hours=age_hours,
                reasons=["AIS_DARK_VESSEL_ANOMALY"],
            )
        return EvidenceFinding(
            evidence_id=evidence.id,
            status="contextual_neutral",
            age_hours=age_hours,
            reasons=["AIS_NOMINAL"],
        )

    def evaluate_evidence(
        self,
        claim: ClaimRequest,
        evidence: Evidence,
        context: EvidenceContext,
    ) -> EvidenceFinding:
        temporal = context.temporal
        if temporal.age_hours is None:
            return EvidenceFinding(
                evidence_id=evidence.id,
                status="insufficient_evidence",
                age_hours=None,
                reasons=["OBSERVATION_TIME_UNKNOWN"],
            )

        if temporal.age_hours > self._max_age_hours:
            return EvidenceFinding(
                evidence_id=evidence.id,
                status="insufficient_evidence",
                age_hours=temporal.age_hours,
                reasons=["OBSERVATION_STALE"],
            )

        if evidence.kind in DIRECT_EVIDENCE_KINDS:
            return self._evaluate_direct_sar(claim, evidence, temporal.age_hours)
        return self._evaluate_contextual_sensor(claim, evidence, temporal.age_hours)

    def aggregate(
        self,
        claim: ClaimRequest,
        findings: list[EvidenceFinding],
        evidence_items: list[Evidence],
        independence: IndependenceSummary,
        context: AssessmentContext,
    ) -> PolicyDecision:
        if not findings:
            return PolicyDecision(
                status="insufficient_evidence",
                reasons=["NO_EVIDENCE"],
                limitations=list(self._spec.known_limitations),
            )

        ev_by_id = {ev.id: ev for ev in evidence_items}
        direct_findings = [
            f for f in findings
            if ev_by_id.get(f.evidence_id) is not None
            and ev_by_id[f.evidence_id].kind in DIRECT_EVIDENCE_KINDS
        ]
        contextual_findings = [
            f for f in findings
            if ev_by_id.get(f.evidence_id) is not None
            and ev_by_id[f.evidence_id].kind in OPTIONAL_CONTEXTUAL_KINDS
        ]

        direct_statuses = [f.status for f in direct_findings]
        if "potential_conflict" in direct_statuses:
            status = "potential_conflict"
        elif "no_mapped_overlap" in direct_statuses:
            status = "no_mapped_overlap"
        else:
            status = "insufficient_evidence"

        reasons: list[str] = []
        for f in findings:
            for code in f.reasons:
                if code not in reasons:
                    reasons.append(code)

        has_qualifying_direct = any(
            f.status in ("potential_conflict", "no_mapped_overlap") for f in direct_findings
        )
        has_qualifying_contextual = any(
            f.status in ("contextual_support", "contextual_neutral") for f in contextual_findings
        )
        if not has_qualifying_direct and has_qualifying_contextual:
            if "INDIRECT_EVIDENCE_ONLY" not in reasons:
                reasons.insert(0, "INDIRECT_EVIDENCE_ONLY")

        limitations = list(self._spec.known_limitations)
        if independence.status == "shared_dependencies_detected":
            limitations.append(
                "Correlated/shared upstream dependencies detected among subsea maritime sources."
            )

        return PolicyDecision(
            status=status,
            reasons=reasons or ["NO_EVIDENCE"],
            limitations=limitations,
        )
