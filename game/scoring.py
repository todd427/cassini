"""Deterministic scoring and isolated EIP evaluation for CriticalLink Game Mode.

Implements exact scoring weights from gamePRD.md Section 5:
- Safety:                40%
- Evidence verification: 25%
- Mission completion:    20%
- Resource efficiency:   10%
- Travel time:            5%
"""

from __future__ import annotations

from core.engine import AssessmentEngine
from core.graph import build_evidence_graph
from core.models import ClaimRequest, Evidence
from game.models import (
    InspectEvidenceResponse,
    InspectedEvidenceDetail,
    MissionDefinition,
    MissionResultResponse,
    RouteAssessmentSnapshot,
    RouteDebriefItem,
    ScoreComponent,
)
from policies import build_default_registry

SCORING_WEIGHTS: dict[str, int] = {
    "safety": 40,
    "evidence_verification": 25,
    "mission_completion": 20,
    "resource_efficiency": 10,
    "travel_time": 5,
}


def _route_claim(mission: MissionDefinition, route_id: str, geometry) -> ClaimRequest:
    return ClaimRequest.model_validate(
        {
            "claim_id": f"{mission.id}-{route_id}",
            "claim_type": "road_passable",
            "geometry": geometry.model_dump(mode="json"),
            "claimed_at": mission.claimed_at,
            "source_label": f"Synthetic CriticalLink exercise route ({mission.code} · {route_id})",
            "synthetic": True,
            "assessment_mode": "retrospective",
        }
    )


def inspect_mission_evidence(
    mission: MissionDefinition,
    inspected_evidence_ids: list[str],
    engine: AssessmentEngine | None = None,
) -> InspectEvidenceResponse:
    """Unlock inspected evidence items and run isolated EIP assessment across all mission routes."""
    active_engine = engine if engine is not None else AssessmentEngine(build_default_registry())
    ev_by_id = {item.id: item for item in mission.evidence_items}

    # Preserve deterministic mission order while deduplicating requested IDs
    requested_set = set(inspected_evidence_ids)
    unknown_ids = sorted(requested_set - set(ev_by_id.keys()))
    if unknown_ids:
        raise ValueError(f"Unknown evidence IDs for {mission.id}: {', '.join(unknown_ids)}")

    unlocked_items = [item for item in mission.evidence_items if item.id in requested_set]
    inspection_time_min = sum(item.inspection_cost_min for item in unlocked_items)
    remaining_time_min = max(0, mission.time_budget_min - inspection_time_min)

    # Isolated in-memory list of EIP Evidence records from unlocked items only
    eip_records: list[Evidence] = [
        item.evidence_record
        for item in unlocked_items
        if item.is_eip_evidence and item.evidence_record is not None
    ]

    route_assessments: dict[str, RouteAssessmentSnapshot] = {}
    for route in mission.routes:
        claim = _route_claim(mission, route.id, route.geometry)
        assessment = active_engine.assess(claim, eip_records)
        ev_map = {e.id: e for e in eip_records}
        assessed_ev = [ev_map[eid] for eid in assessment.evidence_ids if eid in ev_map]
        graph = build_evidence_graph(claim, assessed_ev, assessment)
        route_assessments[route.id] = RouteAssessmentSnapshot(
            route_id=route.id,
            assessment=assessment,
            graph=graph,
        )

    return InspectEvidenceResponse(
        mission_id=mission.id,
        inspected_items=[
            InspectedEvidenceDetail(
                id=item.id,
                title=item.title,
                source_category=item.source_category,
                source_category_label=item.source_category_label,
                inspection_cost_min=item.inspection_cost_min,
                detail=item.detail,
                reliability_note=item.reliability_note,
                is_eip_evidence=item.is_eip_evidence,
                affected_route_ids=item.affected_route_ids,
                evidence_record=item.evidence_record,
                overlay_geometry=item.overlay_geometry,
                synthetic=True,
            )
            for item in unlocked_items
        ],
        inspection_time_min=inspection_time_min,
        remaining_time_min=remaining_time_min,
        route_assessments=route_assessments,
        synthetic=True,
        operational_data_isolated=True,
    )


def _rank_for_score(score: int, completed: bool) -> str:
    if completed and score >= 85:
        return "Verified Navigator"
    if completed and score >= 70:
        return "Cautious Responder"
    if completed:
        return "Lucky Arrival"
    if score >= 45:
        return "Investigated, Wrong Turn"
    return "High-Risk Gamble"


def _bar_square(raw_score: int) -> str:
    """Spoiler-free Wordle-style indicator (no green 'safe' oracle squares)."""
    if raw_score >= 80:
        return "🟦"
    if raw_score >= 45:
        return "🟨"
    return "⬛"


def _build_share_text(
    mission: MissionDefinition,
    total_score: int,
    rank_label: str,
    breakdown: list[ScoreComponent],
    inspected_count: int,
) -> str:
    by_key = {c.key: c for c in breakdown}
    squares = "".join(
        _bar_square(by_key[k].raw_score)
        for k in (
            "safety",
            "evidence_verification",
            "mission_completion",
            "resource_efficiency",
            "travel_time",
        )
    )
    return (
        f"CriticalLink · {mission.code} ({mission.title})\n"
        f"{squares}  {total_score}/100 · {rank_label}\n"
        f"Safety {by_key['safety'].raw_score}% · "
        f"Evidence {by_key['evidence_verification'].raw_score}% ({inspected_count}/{len(mission.evidence_items)} sources) · "
        f"Completion {by_key['mission_completion'].raw_score}%\n"
        f"Synthetic training exercise · EIP-powered"
    )


def evaluate_mission_run(
    mission: MissionDefinition,
    selected_route_id: str,
    inspected_evidence_ids: list[str],
    engine: AssessmentEngine | None = None,
) -> MissionResultResponse:
    """Evaluate a player's route commitment and compute the weighted score & EIP debrief."""
    active_engine = engine if engine is not None else AssessmentEngine(build_default_registry())
    route_by_id = {r.id: r for r in mission.routes}
    if selected_route_id not in route_by_id:
        raise ValueError(f"Unknown route_id '{selected_route_id}' for {mission.id}")

    ev_by_id = {e.id: e for e in mission.evidence_items}
    requested_set = set(inspected_evidence_ids)
    unknown_ids = sorted(requested_set - set(ev_by_id.keys()))
    if unknown_ids:
        raise ValueError(f"Unknown evidence IDs for {mission.id}: {', '.join(unknown_ids)}")

    selected_route = route_by_id[selected_route_id]
    inspected_items = [e for e in mission.evidence_items if e.id in requested_set]
    inspection_time_min = sum(e.inspection_cost_min for e in inspected_items)
    total_time_min = inspection_time_min + selected_route.travel_time_min
    within_budget = total_time_min <= mission.time_budget_min

    # 1. Safety (40%) — strictly dominates scoring; recklessness is not rewarded
    safety_raw = selected_route.safety_score_raw
    if safety_raw >= 90 and len(inspected_items) == 0:
        # Guessed the right route without inspecting any evidence -> cap safety credit slightly
        safety_raw = 75
        safety_note = (
            "Route avoided hazards, but committing with zero evidence inspection carries unverified risk."
        )
    elif safety_raw >= 90:
        safety_note = "Selected a verified corridor with no mapped hazard conflict or official closure."
    elif selected_route.ground_truth_outcome == "closed_blocked":
        safety_note = "Route encountered an authoritative road closure — non-flood hazards require official checks."
    elif selected_route.ground_truth_outcome == "unknown_risk_hazard":
        safety_note = "Route entered unmonitored/unverified terrain; missing coverage is never proof of safety."
    else:
        safety_note = "Route entered an active mapped flood zone flagged by direct satellite evidence."

    # 2. Evidence Verification (25%)
    key_items = [e for e in mission.evidence_items if e.key_verification]
    key_inspected = [e for e in key_items if e.id in requested_set]
    key_ratio = (len(key_inspected) / len(key_items)) if key_items else 1.0
    total_ratio = (len(inspected_items) / len(mission.evidence_items)) if mission.evidence_items else 1.0
    if len(inspected_items) == 0:
        evidence_raw = 0
        evidence_note = "No evidence sources were inspected before committing to a route."
    else:
        # 80% credit for checking the critical authoritative/fresh sources + 20% breadth
        evidence_raw = min(100, round(key_ratio * 80 + total_ratio * 20))
        evidence_note = (
            f"Inspected {len(key_inspected)}/{len(key_items)} critical verification source(s) "
            f"and {len(inspected_items)}/{len(mission.evidence_items)} total sources."
        )

    # 3. Mission Completion (20%)
    if selected_route.mission_completed and within_budget:
        completion_raw = 100
        completion_note = "Mission completed cleanly within the operational time window."
    elif selected_route.mission_completed and not within_budget:
        completion_raw = 75
        completion_note = (
            f"Mission reached destination safely, but exceeded the {mission.time_budget_min}-minute "
            f"target window ({total_time_min} min total)."
        )
    else:
        completion_raw = 0
        completion_note = "Mission did not reach the destination due to route hazard or closure."

    # 4. Resource Efficiency (10%)
    passable_routes = [r for r in mission.routes if r.mission_completed]
    optimal_cost = min((r.resource_cost for r in passable_routes), default=selected_route.resource_cost)
    if selected_route.mission_completed:
        extra_cost = max(0, selected_route.resource_cost - optimal_cost)
        efficiency_raw = max(50, 100 - extra_cost * 15)
        efficiency_note = (
            f"Resource cost {selected_route.resource_cost}/10 units for completed delivery."
        )
    else:
        efficiency_raw = 20
        efficiency_note = (
            f"Spent {selected_route.resource_cost}/10 resource units on an impassable/blocked route."
        )

    # 5. Travel Time (5%)
    if selected_route.mission_completed:
        if within_budget:
            slack_ratio = (mission.time_budget_min - total_time_min) / max(1, mission.time_budget_min)
            time_raw = min(100, round(70 + slack_ratio * 60))
            time_note = (
                f"{total_time_min} min total ({inspection_time_min} min inspection + "
                f"{selected_route.travel_time_min} min travel) within {mission.time_budget_min} min budget."
            )
        else:
            over_min = total_time_min - mission.time_budget_min
            time_raw = max(20, 60 - over_min * 5)
            time_note = (
                f"{total_time_min} min total exceeded {mission.time_budget_min} min window by {over_min} min."
            )
    else:
        time_raw = 10
        time_note = (
            f"Route stalled after {selected_route.travel_time_min} min travel; speed never compensates for hazard."
        )

    raw_by_key = {
        "safety": (safety_raw, "Safety", safety_note),
        "evidence_verification": (evidence_raw, "Evidence verification", evidence_note),
        "mission_completion": (completion_raw, "Mission completion", completion_note),
        "resource_efficiency": (efficiency_raw, "Resource efficiency", efficiency_note),
        "travel_time": (time_raw, "Travel time", time_note),
    }

    breakdown: list[ScoreComponent] = []
    weighted_sum = 0.0
    for key, weight_pct in SCORING_WEIGHTS.items():
        raw_val, label, explanation = raw_by_key[key]
        pts = round(raw_val * (weight_pct / 100.0), 2)
        weighted_sum += pts
        breakdown.append(
            ScoreComponent(
                key=key,  # type: ignore[arg-type]
                label=label,
                weight_pct=weight_pct,
                raw_score=raw_val,
                weighted_points=pts,
                explanation=explanation,
            )
        )

    total_score = min(100, max(0, round(weighted_sum)))
    rank_label = _rank_for_score(total_score, selected_route.mission_completed)

    # Full-evidence EIP assessment across all 3 routes for transparent debrief
    all_eip_records: list[Evidence] = [
        item.evidence_record
        for item in mission.evidence_items
        if item.is_eip_evidence and item.evidence_record is not None
    ]
    route_debrief: list[RouteDebriefItem] = []
    for route in mission.routes:
        claim = _route_claim(mission, route.id, route.geometry)
        full_res = active_engine.assess(claim, all_eip_records)
        route_debrief.append(
            RouteDebriefItem(
                route_id=route.id,
                short_label=route.short_label,
                label=route.label,
                distance_km=route.distance_km,
                travel_time_min=route.travel_time_min,
                ground_truth_outcome=route.ground_truth_outcome,
                ground_truth_narrative=route.ground_truth_narrative,
                full_evidence_status=full_res.status,
                full_evidence_reasons=full_res.reasons,
                selected=(route.id == selected_route.id),
            )
        )

    share_text = _build_share_text(
        mission=mission,
        total_score=total_score,
        rank_label=rank_label,
        breakdown=breakdown,
        inspected_count=len(inspected_items),
    )

    return MissionResultResponse(
        mission_id=mission.id,
        mission_code=mission.code,
        mission_title=mission.title,
        selected_route_id=selected_route.id,
        selected_route_label=selected_route.label,
        ground_truth_outcome=selected_route.ground_truth_outcome,
        ground_truth_narrative=selected_route.ground_truth_narrative,
        mission_completed=selected_route.mission_completed,
        inspection_time_min=inspection_time_min,
        route_travel_time_min=selected_route.travel_time_min,
        total_time_min=total_time_min,
        time_budget_min=mission.time_budget_min,
        within_time_budget=within_budget,
        total_score=total_score,
        rank_label=rank_label,
        score_breakdown=breakdown,
        lesson=mission.lesson,
        route_debrief=route_debrief,
        share_text=share_text,
        synthetic=True,
        operational_data_isolated=True,
        metadata={
            "scoring_weights": SCORING_WEIGHTS,
            "inspected_evidence_ids": [e.id for e in inspected_items],
        },
    )
