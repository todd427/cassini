"""Deterministic engine for CriticalLink Tactical Game Mode.

Supports:
- Single-vehicle missions (Lifeline, Investigator, Escape)
- Procedural Daily Challenges (daily-YYYY-MM-DD / custom seeds)
- Multi-unit Coordinator Mode (simultaneous Medical Van + 4x4 Rescue Truck + Distress Calls)
- Active 'Papers, Please' source verification stamping & Scout Drone recon
- Live isolated EIP AssessmentEngine + EvidenceGraph evaluation
"""

from __future__ import annotations

from core.engine import AssessmentEngine
from core.graph import build_evidence_graph
from core.models import ClaimRequest, Evidence
from game.scoring import SCORING_WEIGHTS
from game.tactical_models import (
    CommsLogEntry,
    DistressCallView,
    EdgeHazardType,
    EvacGroupView,
    LastMoveAnimation,
    OsnmaCryptoCheckView,
    PublicDispatchView,
    PublicEdgeView,
    ShelterView,
    TacticalActionRequest,
    TacticalDebrief,
    TacticalDispatchDefinition,
    TacticalEdgeDefinition,
    TacticalMissionDefinition,
    TacticalRunState,
    TacticalScoreComponent,
    TacticalSnapshotResponse,
    UnitState,
)
from policies import build_default_registry


def _compute_storm_phase(mission: TacticalMissionDefinition, elapsed_min: int) -> int:
    phase = 1
    for idx, threshold in enumerate(mission.phase_thresholds_min, start=1):
        if elapsed_min >= threshold:
            phase = idx
    return min(4, max(1, phase))


def _dispatch_evidence_for_phase(
    dispatch: TacticalDispatchDefinition,
    phase: int,
) -> Evidence | None:
    if dispatch.phase_evidence_records:
        if phase in dispatch.phase_evidence_records:
            return dispatch.phase_evidence_records[phase]
        lower = [p for p in dispatch.phase_evidence_records if p <= phase]
        if lower:
            return dispatch.phase_evidence_records[max(lower)]
    return dispatch.evidence_record


def _get_active_unit(state: TacticalRunState) -> UnitState | None:
    if not state.units:
        return None
    for u in state.units:
        if u.id == state.active_unit_id:
            return u
    return state.units[0]


def _sync_aggregate_state_from_units(state: TacticalRunState) -> None:
    """Keep top-level current_node_id, fuel, and integrity_pct synchronized with fleet units."""
    if not state.units:
        return
    active = _get_active_unit(state)
    if active is not None:
        state.active_unit_id = active.id
        state.current_node_id = active.current_node_id
    state.fuel = sum(u.fuel for u in state.units)
    state.integrity_pct = round(sum(u.integrity_pct for u in state.units) / len(state.units))


def _build_drone_evidence(
    mission: TacticalMissionDefinition,
    edge: TacticalEdgeDefinition,
    hazard: EdgeHazardType,
) -> Evidence:
    coords = edge.geometry.coordinates
    lons = [c[0] for c in coords]
    lats = [c[1] for c in coords]
    pad = 0.004
    cov_poly = {
        "type": "Polygon",
        "coordinates": [
            [
                [min(lons) - pad, min(lats) - pad],
                [max(lons) + pad, min(lats) - pad],
                [max(lons) + pad, max(lats) + pad],
                [min(lons) - pad, max(lats) + pad],
                [min(lons) - pad, min(lats) - pad],
            ]
        ],
    }

    if hazard in ("flooded", "washed_out", "shallow_flood"):
        mid = coords[len(coords) // 2]
        r = 0.0022
        geom_poly = {
            "type": "Polygon",
            "coordinates": [
                [
                    [mid[0] - r, mid[1] - r],
                    [mid[0] + r, mid[1] - r],
                    [mid[0] + r, mid[1] + r],
                    [mid[0] - r, mid[1] + r],
                    [mid[0] - r, mid[1] - r],
                ]
            ],
        }
    else:
        c_lon = min(lons) - pad + 0.0004
        c_lat = min(lats) - pad + 0.0004
        geom_poly = {
            "type": "Polygon",
            "coordinates": [
                [
                    [c_lon, c_lat],
                    [c_lon + 0.0003, c_lat],
                    [c_lon + 0.0003, c_lat + 0.0003],
                    [c_lon, c_lat + 0.0003],
                    [c_lon, c_lat],
                ]
            ],
        }

    return Evidence.model_validate(
        {
            "id": f"drone-recon-{edge.id}",
            "source": "synthetic_scout_drone",
            "product_id": f"SCOUT_DRONE_{edge.id.upper()}",
            "observed_at": mission.mission_time_utc,
            "available_at": mission.mission_time_utc,
            "retrieved_at": mission.mission_time_utc,
            "kind": "flood_extent",
            "geometry": geom_poly,
            "coverage": cov_poly,
            "attributes": {
                "sensor_name": "Scout Drone Optical Recon",
                "evidence_role": "direct_spatial",
                "drone_hazard_observation": hazard,
            },
            "provenance": {
                "original_source": "CriticalLink Scout Drone Unit-1",
                "publishing_organisation": "Tactical Field Recon (Synthetic)",
                "upstream_datasets": [f"DRONE_SORTIE_{edge.id.upper()}"],
                "derived_from": [],
                "measurement_method": "Direct low-altitude UAV corridor scan",
                "shared_dependencies": [],
            },
            "authentication": "unknown",
            "limitations": [
                "Synthetic UAV recon covers this single corridor only; conditions may worsen as storm progresses."
            ],
            "synthetic": True,
        }
    )


def _edge_claim(mission: TacticalMissionDefinition, edge: TacticalEdgeDefinition) -> ClaimRequest:
    return ClaimRequest.model_validate(
        {
            "claim_id": f"{mission.id}-{edge.id}",
            "claim_type": "road_passable",
            "geometry": edge.geometry.model_dump(mode="json"),
            "claimed_at": mission.mission_time_utc,
            "source_label": f"Tactical corridor claim ({edge.label})",
            "synthetic": True,
            "assessment_mode": "retrospective",
        }
    )


def _run_local_osnma_check(
    dispatch: TacticalDispatchDefinition,
    engine: AssessmentEngine,
) -> tuple[OsnmaCryptoCheckView, object, object]:
    """Run EIP's real local 4-layer Galileo OSNMA verifier (galileo-osnma-0.1) in-game!"""
    from connectors.galileo_osnma import (
        GalileoOsnmaConnector,
        build_tampered_galileo_evidence,
    )

    if dispatch.osnma_check_mode == "tampered":
        tampered_ev, tamper_details = build_tampered_galileo_evidence()
        svid = int(tamper_details["svid"])
        claim = ClaimRequest.model_validate(
            {
                "claim_id": f"game-osnma-{dispatch.id}",
                "claim_type": "gnss_nav_message_authenticated",
                "geometry": None,
                "claimed_at": "2023-08-27T20:10:00Z",
                "source_label": f"In-game local 4-layer OSNMA audit ({dispatch.title})",
                "synthetic": True,
                "attributes": {"svid": svid},
            }
        )
        assessment = engine.assess(claim, [tampered_ev])
        graph = build_evidence_graph(claim, [tampered_ev], assessment)
        view = OsnmaCryptoCheckView(
            dispatch_id=dispatch.id,
            policy_version=assessment.policy_version,
            status=assessment.status,
            reasons=assessment.reasons,
            tag0_summary="1 FAILED (HMAC-SHA-256 Tag0 mismatch detected on 1-bit modified I/NAV Word Type 1)",
            tamper_note=(
                f"Controlled 1-bit ephemeris modification on Galileo E{svid:02d} "
                f"(mask {tamper_details['bit_mask']}) failed local 4-layer OSNMA cryptographic verification."
            ),
            scope_disclosure=(
                "Controlled offline synthetic tamper exercise using EIP's real 4-layer OSNMA verifier. "
                "Failed navigation authentication proves this feed must not be trusted."
            ),
            synthetic_tamper=True,
        )
        return view, assessment, graph

    # Genuine local 4-layer verification of recorded Septentrio SBF
    genuine_items = GalileoOsnmaConnector(retrieved_at="2026-11-27T16:58:00Z").load_evidence()
    claim = ClaimRequest.model_validate(
        {
            "claim_id": f"game-osnma-{dispatch.id}",
            "claim_type": "gnss_nav_message_authenticated",
            "geometry": None,
            "claimed_at": "2023-08-27T20:10:00Z",
            "source_label": f"In-game local 4-layer OSNMA audit ({dispatch.title})",
            "synthetic": True,
            "attributes": {"svid": 27},
        }
    )
    assessment = engine.assess(claim, genuine_items)
    ev_map = {e.id: e for e in genuine_items}
    assessed_ev = [ev_map[eid] for eid in assessment.evidence_ids if eid in ev_map]
    graph = build_evidence_graph(claim, assessed_ev, assessment)
    attrs = genuine_items[0].attributes if genuine_items else {}
    v_cnt = attrs.get("tag0_verified_count", 188)
    c_cnt = attrs.get("tag0_checked_count", 188)
    view = OsnmaCryptoCheckView(
        dispatch_id=dispatch.id,
        policy_version=assessment.policy_version,
        status=assessment.status,
        reasons=assessment.reasons,
        tag0_summary=f"{v_cnt}/{c_cnt} ADKD=0 tags verified (GSC Merkle + ECDSA P-256 + TESLA + HMAC)",
        tamper_note=None,
        scope_disclosure=(
            "Authenticates broadcast Galileo navigation data bits ONLY — NOT user positioning "
            "accuracy, receiver integrity, or road passability."
        ),
        synthetic_tamper=False,
    )
    return view, assessment, graph


def _bar_square(raw: int) -> str:
    if raw >= 80:
        return "🟦"
    if raw >= 45:
        return "🟨"
    return "⬛"


def _compute_debrief(
    mission: TacticalMissionDefinition,
    state: TacticalRunState,
    storm_phase: int,
) -> TacticalDebrief:
    victory = state.status == "victory"
    is_coordinator = len(mission.distress_calls) > 0
    is_evacuation = len(mission.evac_groups) > 0

    # 1. Safety (40%)
    safety_raw = max(0, min(100, state.integrity_pct - (10 if not victory else 0)))
    if state.hazard_hits == 0 and victory:
        safety_note = "Zero hazard encounters — maintained 100% vehicle integrity throughout the storm."
    elif state.hazard_hits > 0:
        safety_note = (
            f"Encountered {state.hazard_hits} active road hazard(s), reducing fleet integrity to {state.integrity_pct}%."
        )
    else:
        safety_note = "Mission halted before all objectives were reached."

    # 2. Evidence Verification (25%)
    arrived_dispatches = [d for d in mission.dispatches if d.arrives_at_phase <= storm_phase]
    total_d = max(1, len(arrived_dispatches))
    correct_stamps = sum(
        1
        for d in arrived_dispatches
        if d.id in state.stamps and state.stamps[d.id] in d.valid_stamps
    )
    stamped_count = sum(1 for d in arrived_dispatches if d.id in state.stamps)
    wrong_stamps = stamped_count - correct_stamps
    if stamped_count == 0:
        ev_raw = 0
        ev_note = "No incoming intelligence dispatches were verified or flagged."
    else:
        ev_raw = max(0, min(100, round((correct_stamps / total_d) * 100 - wrong_stamps * 15)))
        ev_note = (
            f"Correctly classified {correct_stamps}/{total_d} arrived dispatch(es) "
            f"({wrong_stamps} misclassification(s))."
        )

    # 3. Mission Completion (20%)
    if is_evacuation:
        total_pop = sum(g.count for g in mission.evac_groups)
        evacuated = sum(state.shelter_occupied.values())
        comp_raw = round((evacuated / max(1, total_pop)) * 100)
        comp_note = f"Evacuated {evacuated}/{total_pop} simulated resident(s) safely into shelters."
    elif is_coordinator:
        total_calls = len(mission.distress_calls)
        done_calls = len(state.completed_call_ids)
        comp_raw = round((done_calls / max(1, total_calls)) * 100)
        comp_note = f"Completed {done_calls}/{total_calls} emergency distress call(s)."
    elif victory:
        comp_raw = 100
        comp_note = f"Reached destination cleanly within the {mission.time_budget_min}-min storm window."
    else:
        comp_raw = 0
        comp_note = f"Mission ended before destination ({state.status})."

    # 4. Resource Efficiency (10%)
    if victory:
        fuel_ratio = state.fuel / max(1, mission.starting_fuel)
        eff_raw = min(100, round(60 + fuel_ratio * 40))
        eff_note = f"Finished with {state.fuel}/{mission.starting_fuel} fuel and {state.drone_charges} drone charge(s) left."
    else:
        eff_raw = 15
        eff_note = f"Ended with {state.fuel} fuel remaining before mission completion."

    # 5. Travel Time (5%)
    if victory:
        slack = max(0, mission.time_budget_min - state.elapsed_min)
        time_raw = min(100, round(65 + (slack / max(1, mission.time_budget_min)) * 70))
        time_note = f"Completed in {state.elapsed_min}/{mission.time_budget_min} simulated minutes."
    else:
        time_raw = 10
        time_note = f"Elapsed {state.elapsed_min}/{mission.time_budget_min} min without completing objectives."

    raw_map = {
        "safety": (safety_raw, "Safety", safety_note),
        "evidence_verification": (ev_raw, "Evidence verification", ev_note),
        "mission_completion": (comp_raw, "Mission completion", comp_note),
        "resource_efficiency": (eff_raw, "Resource efficiency", eff_note),
        "travel_time": (time_raw, "Travel time", time_note),
    }

    breakdown: list[TacticalScoreComponent] = []
    weighted = 0.0
    for key, w in SCORING_WEIGHTS.items():
        r, lbl, exp = raw_map[key]
        pts = round(r * (w / 100.0), 2)
        weighted += pts
        breakdown.append(
            TacticalScoreComponent(
                key=key,  # type: ignore[arg-type]
                label=lbl,
                weight_pct=w,
                raw_score=r,
                weighted_points=pts,
                explanation=exp,
            )
        )

    total_score = min(100, max(0, round(weighted)))
    if victory and total_score >= 85:
        rank = (
            "Verified Evacuation Lead"
            if is_evacuation
            else "Verified Commander"
            if is_coordinator
            else "Verified Navigator"
        )
    elif victory and total_score >= 70:
        rank = "Field Responder"
    elif victory:
        rank = "Battered Arrival"
    else:
        rank = "Convoy Stranded"

    outcome_summary = {
        "victory": (
            f"All {sum(g.count for g in mission.evac_groups)} residents safely sheltered in {state.elapsed_min} min!"
            if is_evacuation
            else f"All {len(mission.distress_calls)} distress calls resolved in {state.elapsed_min} min!"
            if is_coordinator
            else f"Convoy reached destination safely in {state.elapsed_min} min (Phase {storm_phase})."
        ),
        "failed_integrity": "Vehicle disabled after repeated hazard impacts.",
        "failed_fuel": "Fleet ran out of fuel before completing objectives.",
        "failed_time": f"Storm window expired ({mission.time_budget_min} min limit reached).",
    }.get(state.status, "Mission concluded.")

    squares = "".join(_bar_square(c.raw_score) for c in breakdown)
    header = (
        f"CriticalLink Daily · {mission.daily_seed}"
        if mission.daily_seed
        else f"CriticalLink Tactical · {mission.code} ({mission.title})"
    )
    share_text = (
        f"{header}\n"
        f"{squares}  {total_score}/100 · {rank}\n"
        f"Integrity {state.integrity_pct}% · Verified {correct_stamps}/{total_d} · "
        f"Time {state.elapsed_min}/{mission.time_budget_min}m · Hazards hit: {state.hazard_hits}\n"
        f"Synthetic training exercise · EIP-powered"
    )

    return TacticalDebrief(
        total_score=total_score,
        rank_label=rank,
        outcome_summary=outcome_summary,
        lesson=mission.lesson,
        score_breakdown=breakdown,
        share_text=share_text,
        true_flood_geometry=mission.phase_flood_polygons.get(storm_phase),
    )


def _render_snapshot(
    mission: TacticalMissionDefinition,
    state: TacticalRunState,
    engine: AssessmentEngine,
    focused_edge_id: str | None = None,
    last_move: LastMoveAnimation | None = None,
    override_focus: tuple[object, object] | None = None,
) -> TacticalSnapshotResponse:
    _sync_aggregate_state_from_units(state)
    storm_phase = _compute_storm_phase(mission, state.elapsed_min)
    phase_label = mission.phase_labels[min(storm_phase - 1, len(mission.phase_labels) - 1)]
    node_by_id = {n.id: n for n in mission.nodes}
    edge_by_id = {e.id: e for e in mission.edges}

    active_eip_records: list[Evidence] = []
    public_dispatches: list[PublicDispatchView] = []
    for d in mission.dispatches:
        if d.arrives_at_phase > storm_phase:
            continue
        ev_rec = _dispatch_evidence_for_phase(d, storm_phase)
        player_stamp = state.stamps.get(d.id)
        stamp_correct: bool | None = None
        feedback: str | None = None

        if player_stamp is not None:
            stamp_correct = player_stamp in d.valid_stamps
            feedback = (
                f"Confirmed: {d.verification_explanation}"
                if stamp_correct
                else f"Audit mismatch (expected {d.canonical_stamp}): {d.verification_explanation}"
            )
            if player_stamp == "accept" and d.is_eip_evidence and ev_rec is not None:
                active_eip_records.append(ev_rec)

        osnma_view: OsnmaCryptoCheckView | None = None
        if d.osnma_check_mode is not None and d.id in state.osnma_checked_ids:
            osnma_view, _, _ = _run_local_osnma_check(d, engine)

        public_dispatches.append(
            PublicDispatchView(
                id=d.id,
                title=d.title,
                sender=d.sender,
                category=d.category,
                arrives_at_phase=d.arrives_at_phase,
                reported_timestamp=d.reported_timestamp,
                body=d.body,
                affected_edge_ids=d.affected_edge_ids,
                is_eip_evidence=d.is_eip_evidence,
                raw_observed_at=ev_rec.observed_at.strftime("%Y-%m-%dT%H:%M:%SZ")
                if ev_rec and ev_rec.observed_at
                else None,
                raw_available_at=ev_rec.available_at.strftime("%Y-%m-%dT%H:%M:%SZ")
                if ev_rec and ev_rec.available_at
                else None,
                raw_authentication=ev_rec.authentication if ev_rec else None,
                raw_publisher=(
                    ev_rec.provenance.publishing_organisation
                    if ev_rec and ev_rec.provenance
                    else d.sender
                ),
                raw_original_source=(
                    ev_rec.provenance.original_source
                    if ev_rec and ev_rec.provenance
                    else None
                ),
                raw_upstream_datasets=(
                    list(ev_rec.provenance.upstream_datasets)
                    if ev_rec and ev_rec.provenance
                    else []
                ),
                raw_derived_from=(
                    list(ev_rec.provenance.derived_from)
                    if ev_rec and ev_rec.provenance
                    else []
                ),
                raw_attributes=dict(ev_rec.attributes) if ev_rec else {},
                has_coverage_polygon=bool(ev_rec and ev_rec.coverage is not None),
                player_stamp=player_stamp,
                stamp_correct=stamp_correct,
                verification_feedback=feedback,
                supports_osnma_check=d.osnma_check_mode is not None,
                osnma_result=osnma_view,
                evidence_record=ev_rec
                if (player_stamp == "accept" or state.status != "active")
                else None,
                overlay_geometry=d.overlay_geometry
                if (player_stamp == "accept" or state.status != "active")
                else None,
            )
        )

    for edge_id, observed_hazard in state.drone_verified_edges.items():
        if edge_id in edge_by_id:
            active_eip_records.append(_build_drone_evidence(mission, edge_by_id[edge_id], observed_hazard))

    # Visible distress calls (Coordinator mode)
    distress_views: list[DistressCallView] = []
    for call in mission.distress_calls:
        if call.arrives_at_phase > storm_phase and call.id not in state.completed_call_ids:
            continue
        if call.id in state.completed_call_ids:
            call_status = "completed"
        elif state.elapsed_min > call.deadline_min:
            call_status = "expired"
        else:
            call_status = "active"
        distress_views.append(
            DistressCallView(
                id=call.id,
                code=call.code,
                title=call.title,
                summary=call.summary,
                target_node_id=call.target_node_id,
                target_node_label=node_by_id[call.target_node_id].label,
                arrives_at_phase=call.arrives_at_phase,
                deadline_min=call.deadline_min,
                required_unit_class=call.required_unit_class,
                status=call_status,  # type: ignore[arg-type]
                completed_by_unit_id=state.completed_call_ids.get(call.id),
            )
        )

    public_edges: list[PublicEdgeView] = []
    assessments_by_edge: dict[str, tuple[ClaimRequest, object]] = {}
    reachable_edge_ids: list[str] = []

    for edge in mission.edges:
        claim = _edge_claim(mission, edge)
        res = engine.assess(claim, active_eip_records)
        assessments_by_edge[edge.id] = (claim, res)

        is_adjacent = (
            state.status == "active"
            and (edge.from_node == state.current_node_id or edge.to_node == state.current_node_id)
        )
        if is_adjacent:
            reachable_edge_ids.append(edge.id)

        discovered = state.discovered_hazards.get(edge.id)
        if discovered is None and edge.id in state.drone_verified_edges:
            discovered = state.drone_verified_edges[edge.id]

        public_edges.append(
            PublicEdgeView(
                id=edge.id,
                from_node=edge.from_node,
                to_node=edge.to_node,
                label=edge.label,
                distance_km=edge.distance_km,
                travel_time_min=edge.travel_time_min,
                fuel_cost=edge.fuel_cost,
                geometry=edge.geometry,
                discovered_hazard=discovered,
                drone_verified=(edge.id in state.drone_verified_edges),
                eip_status=res.status,
                eip_reasons=res.reasons,
            )
        )

    chosen_focus = focused_edge_id if focused_edge_id in edge_by_id else (
        reachable_edge_ids[0] if reachable_edge_ids else mission.edges[0].id
    )
    if override_focus is not None:
        focus_res, focus_graph = override_focus
    else:
        focus_claim, focus_res = assessments_by_edge[chosen_focus]
        ev_by_id = {e.id: e for e in active_eip_records}
        assessed_ev = [ev_by_id[eid] for eid in focus_res.evidence_ids if eid in ev_by_id]
        focus_graph = build_evidence_graph(focus_claim, assessed_ev, focus_res)

    evac_views = [
        EvacGroupView(
            id=g.id,
            label=g.label,
            node_id=g.node_id,
            node_label=node_by_id[g.node_id].label,
            initial_count=g.count,
            remaining_count=state.evac_remaining.get(g.id, g.count),
            requires_accessible=g.requires_accessible,
        )
        for g in mission.evac_groups
    ]
    shelter_views = [
        ShelterView(
            id=s.id,
            label=s.label,
            node_id=s.node_id,
            capacity=s.capacity,
            occupied=state.shelter_occupied.get(s.id, 0),
        )
        for s in mission.shelters
    ]
    total_evac_target = sum(g.count for g in mission.evac_groups)
    total_evacuated = sum(state.shelter_occupied.values())

    debrief = (
        _compute_debrief(mission, state, storm_phase)
        if state.status != "active"
        else None
    )

    return TacticalSnapshotResponse(
        mission_id=mission.id,
        code=mission.code,
        title=mission.title,
        subtitle=mission.subtitle,
        mode=mission.mode,
        mode_label=mission.mode_label,
        location_label=mission.location_label,
        vehicle_name=mission.vehicle_name,
        mission_time_utc=mission.mission_time_utc,
        daily_seed=mission.daily_seed,
        historical_replay=mission.historical_replay,
        time_budget_min=mission.time_budget_min,
        starting_fuel=mission.starting_fuel,
        starting_drones=mission.starting_drones,
        briefing=mission.briefing,
        storm_phase=storm_phase,
        storm_phase_label=phase_label,
        origin_node_id=mission.origin_node_id,
        destination_node_id=mission.destination_node_id,
        nodes=mission.nodes,
        edges=public_edges,
        reachable_edge_ids=reachable_edge_ids,
        dispatches=public_dispatches,
        distress_calls=distress_views,
        evac_groups=evac_views,
        shelters=shelter_views,
        total_evacuated=total_evacuated,
        total_evac_target=total_evac_target,
        state=state,
        focused_edge_id=chosen_focus,
        focused_assessment=focus_res,
        focused_graph=focus_graph,
        last_move=last_move,
        debrief=debrief,
        synthetic=True,
        operational_data_isolated=True,
    )


def start_tactical_mission(
    mission: TacticalMissionDefinition,
    engine: AssessmentEngine | None = None,
) -> TacticalSnapshotResponse:
    """Initialise a fresh tactical run (single-unit, Daily, or multi-unit Coordinator)."""
    active_engine = engine if engine is not None else AssessmentEngine(build_default_registry())
    unit_states = [
        UnitState(
            id=u.id,
            name=u.name,
            vehicle_class=u.vehicle_class,
            icon=u.icon,
            can_ford_shallow_flood=u.can_ford_shallow_flood,
            accessible=u.accessible,
            passenger_capacity=u.passenger_capacity,
            passengers_onboard=0,
            current_node_id=u.starting_node_id,
            fuel=u.starting_fuel,
            starting_fuel=u.starting_fuel,
            integrity_pct=100,
            visited_node_ids=[u.starting_node_id],
            traversed_edge_ids=[],
        )
        for u in mission.units
    ]

    first_unit_id = unit_states[0].id if unit_states else None
    start_node = unit_states[0].current_node_id if unit_states else mission.origin_node_id
    evac_remaining = {g.id: g.count for g in mission.evac_groups}
    shelter_occupied = {s.id: 0 for s in mission.shelters}

    initial_state = TacticalRunState(
        mission_id=mission.id,
        current_node_id=start_node,
        active_unit_id=first_unit_id,
        units=unit_states,
        evac_remaining=evac_remaining,
        shelter_occupied=shelter_occupied,
        elapsed_min=0,
        fuel=mission.starting_fuel,
        integrity_pct=100,
        drone_charges=mission.starting_drones,
        visited_node_ids=[start_node],
        traversed_edge_ids=[],
        comms_log=[
            CommsLogEntry(
                time_min=0,
                tone="info",
                message=(
                    f"Evacuation fleet ready: {sum(g.count for g in mission.evac_groups)} residents awaiting pickup. "
                    "Match Accessible Mini-Bus (♿) to Care Home and watch Shelter capacity caps!"
                    if mission.evac_groups
                    else f"Command online: {len(unit_states)} emergency units ready. "
                    "Switch units to dispatch both vehicles & resolve all SOS distress calls!"
                    if unit_states
                    else f"Convoy ready at {mission.nodes[0].label}. "
                    "Verify incoming dispatches (Stamp Accept or Flag) before choosing your first leg."
                ),
            )
        ],
    )
    return _render_snapshot(mission, initial_state, active_engine)


def _check_distress_call_completions(
    mission: TacticalMissionDefinition,
    state: TacticalRunState,
    unit: UnitState | None,
    reached_node_id: str,
    storm_phase: int,
) -> None:
    if not mission.distress_calls:
        return
    for call in mission.distress_calls:
        if call.id in state.completed_call_ids:
            continue
        if call.arrives_at_phase > storm_phase:
            continue
        if call.target_node_id != reached_node_id:
            continue
        if state.elapsed_min > call.deadline_min:
            continue
        unit_class = unit.vehicle_class if unit else "van"
        if call.required_unit_class != "any" and call.required_unit_class != unit_class:
            state.comms_log.append(
                CommsLogEntry(
                    time_min=state.elapsed_min,
                    tone="warning",
                    message=(
                        f"Reached {call.title}, but this call requires a "
                        f"{call.required_unit_class.replace('_', ' ').upper()} unit!"
                    ),
                )
            )
            continue
        state.completed_call_ids[call.id] = unit.id if unit else "primary"
        state.comms_log.append(
            CommsLogEntry(
                time_min=state.elapsed_min,
                tone="verified",
                message=f"DISTRESS CALL RESOLVED ({call.code}): {call.title}!",
            )
        )


def _handle_evacuation_node_arrival(
    mission: TacticalMissionDefinition,
    state: TacticalRunState,
    unit: UnitState | None,
    reached_node_id: str,
) -> None:
    """Handle automatic boarding at evacuee pickup zones and disembarking at shelters."""
    if not unit or (not mission.evac_groups and not mission.shelters):
        return

    # 1) Board waiting evacuees at pickup zones
    for grp in mission.evac_groups:
        if grp.node_id != reached_node_id:
            continue
        waiting = state.evac_remaining.get(grp.id, 0)
        if waiting <= 0:
            continue
        if grp.requires_accessible and not unit.accessible:
            state.comms_log.append(
                CommsLogEntry(
                    time_min=state.elapsed_min,
                    tone="warning",
                    message=(
                        f"{unit.name} cannot board {grp.label} — requires an Accessible vehicle (wheelchair lift)!"
                    ),
                )
            )
            continue
        free_seats = max(0, unit.passenger_capacity - unit.passengers_onboard)
        if free_seats <= 0:
            state.comms_log.append(
                CommsLogEntry(
                    time_min=state.elapsed_min,
                    tone="warning",
                    message=f"{unit.name} is FULL ({unit.passengers_onboard}/{unit.passenger_capacity} seats) — drop off at a shelter first!",
                )
            )
            continue
        boarded = min(waiting, free_seats)
        unit.passengers_onboard += boarded
        state.evac_remaining[grp.id] = waiting - boarded
        state.comms_log.append(
            CommsLogEntry(
                time_min=state.elapsed_min,
                tone="verified",
                message=(
                    f"{unit.icon} {unit.name} boarded {boarded} resident(s) at {grp.label} "
                    f"({unit.passengers_onboard}/{unit.passenger_capacity} seats; {waiting - boarded} remaining)."
                ),
            )
        )

    # 2) Disembark passengers at shelters (respecting shelter capacity limits!)
    for shelter in mission.shelters:
        if shelter.node_id != reached_node_id or unit.passengers_onboard <= 0:
            continue
        occupied = state.shelter_occupied.get(shelter.id, 0)
        free_beds = max(0, shelter.capacity - occupied)
        if free_beds <= 0:
            state.comms_log.append(
                CommsLogEntry(
                    time_min=state.elapsed_min,
                    tone="warning",
                    message=(
                        f"{shelter.label} is AT CAPACITY ({occupied}/{shelter.capacity})! "
                        f"Divert {unit.passengers_onboard} onboard resident(s) to another shelter!"
                    ),
                )
            )
            continue
        dropped = min(unit.passengers_onboard, free_beds)
        unit.passengers_onboard -= dropped
        state.shelter_occupied[shelter.id] = occupied + dropped
        overflow_note = (
            f" {shelter.label} is now FULL — divert remaining {unit.passengers_onboard} resident(s)!"
            if unit.passengers_onboard > 0
            else ""
        )
        state.comms_log.append(
            CommsLogEntry(
                time_min=state.elapsed_min,
                tone="verified" if unit.passengers_onboard == 0 else "warning",
                message=(
                    f"SHELTERED {dropped} resident(s) at {shelter.label} "
                    f"({occupied + dropped}/{shelter.capacity}).{overflow_note}"
                ),
            )
        )


def step_tactical_mission(
    mission: TacticalMissionDefinition,
    req: TacticalActionRequest,
    engine: AssessmentEngine | None = None,
) -> TacticalSnapshotResponse:
    """Process one player action: select_unit, stamp, drone, move, tick, or inspect_edge."""
    active_engine = engine if engine is not None else AssessmentEngine(build_default_registry())
    state = req.state.model_copy(deep=True)
    if state.mission_id != mission.id:
        raise ValueError(f"State mission_id '{state.mission_id}' does not match '{mission.id}'.")

    edge_by_id = {e.id: e for e in mission.edges}
    dispatch_by_id = {d.id: d for d in mission.dispatches}
    node_by_id = {n.id: n for n in mission.nodes}

    if req.action == "inspect_edge":
        if not req.edge_id or req.edge_id not in edge_by_id:
            raise ValueError("inspect_edge requires a valid edge_id.")
        return _render_snapshot(mission, state, active_engine, focused_edge_id=req.edge_id)

    if req.action == "select_unit":
        if not req.unit_id or not any(u.id == req.unit_id for u in state.units):
            raise ValueError("select_unit requires a valid unit_id.")
        state.active_unit_id = req.unit_id
        _sync_aggregate_state_from_units(state)
        return _render_snapshot(mission, state, active_engine)

    if state.status != "active":
        return _render_snapshot(mission, state, active_engine, focused_edge_id=req.edge_id)

    if req.unit_id and any(u.id == req.unit_id for u in state.units):
        state.active_unit_id = req.unit_id
        _sync_aggregate_state_from_units(state)

    prev_phase = _compute_storm_phase(mission, state.elapsed_min)
    last_move: LastMoveAnimation | None = None
    focused_edge = req.edge_id
    override_focus: tuple[object, object] | None = None

    if req.action == "verify_osnma":
        if not req.dispatch_id or req.dispatch_id not in dispatch_by_id:
            raise ValueError("verify_osnma requires a valid dispatch_id.")
        dispatch = dispatch_by_id[req.dispatch_id]
        if dispatch.osnma_check_mode is None:
            raise ValueError(f"Dispatch '{dispatch.id}' has no Galileo OSNMA payload to verify.")
        if dispatch.id not in state.osnma_checked_ids:
            state.osnma_checked_ids.append(dispatch.id)
            state.elapsed_min += 1
        osnma_view, osnma_assessment, osnma_graph = _run_local_osnma_check(dispatch, active_engine)
        override_focus = (osnma_assessment, osnma_graph)
        failed = osnma_view.status == "authentication_failed"
        state.comms_log.append(
            CommsLogEntry(
                time_min=state.elapsed_min,
                tone="hazard" if failed else "verified",
                message=(
                    f"LOCAL GALILEO OSNMA AUDIT ({dispatch.title}): "
                    + (
                        "AUTHENTICATION FAILED (1-bit ephemeris tamper / HMAC mismatch detected)!"
                        if failed
                        else "AUTHENTICATED (Nav Message Bits Only — 188/188 ADKD=0 tags verified)."
                    )
                ),
            )
        )
        return _render_snapshot(
            mission,
            state,
            active_engine,
            focused_edge_id=focused_edge,
            override_focus=override_focus,
        )

    if req.action == "stamp":
        if not req.dispatch_id or req.dispatch_id not in dispatch_by_id:
            raise ValueError("stamp requires a valid dispatch_id.")
        if req.stamp is None:
            raise ValueError("stamp requires a VerificationStamp value.")
        dispatch = dispatch_by_id[req.dispatch_id]
        if dispatch.arrives_at_phase > prev_phase:
            raise ValueError("Cannot stamp a dispatch that has not arrived yet.")

        first_time = req.dispatch_id not in state.stamps
        state.stamps[req.dispatch_id] = req.stamp
        if first_time:
            state.elapsed_min += 1

        correct = req.stamp in dispatch.valid_stamps
        state.comms_log.append(
            CommsLogEntry(
                time_min=state.elapsed_min,
                tone="verified" if correct else "warning",
                message=(
                    f"Stamped '{dispatch.title}' as {req.stamp.upper()} — "
                    + (
                        "Verification confirmed."
                        if correct
                        else f"Check raw metadata! ({dispatch.verification_explanation})"
                    )
                ),
            )
        )
        if dispatch.affected_edge_ids:
            focused_edge = dispatch.affected_edge_ids[0]

    elif req.action == "drone":
        if not req.edge_id or req.edge_id not in edge_by_id:
            raise ValueError("drone requires a valid edge_id.")
        if state.drone_charges <= 0:
            raise ValueError("No Scout Drone battery charges remaining.")
        edge = edge_by_id[req.edge_id]
        state.drone_charges -= 1
        state.elapsed_min += 2
        cur_phase = _compute_storm_phase(mission, state.elapsed_min)
        hazard = edge.hazard_by_phase.get(cur_phase, "clear")
        state.drone_verified_edges[edge.id] = hazard
        state.discovered_hazards[edge.id] = hazard
        state.comms_log.append(
            CommsLogEntry(
                time_min=state.elapsed_min,
                tone="hazard" if hazard != "clear" else "verified",
                message=(
                    f"Scout Drone scanned {edge.label}: "
                    + (
                        "NO VISIBLE FLOODING / CLEAR CORRIDOR."
                        if hazard == "clear"
                        else f"HAZARD DETECTED ({hazard.replace('_', ' ').upper()})!"
                    )
                ),
            )
        )

    elif req.action == "tick":
        state.elapsed_min += req.tick_minutes

    elif req.action == "move":
        if not req.edge_id or req.edge_id not in edge_by_id:
            raise ValueError("move requires a valid edge_id.")
        edge = edge_by_id[req.edge_id]
        active_unit = _get_active_unit(state)
        origin_node = active_unit.current_node_id if active_unit else state.current_node_id

        if edge.from_node == origin_node:
            target_node = edge.to_node
            coords = list(edge.geometry.coordinates)
        elif edge.to_node == origin_node:
            target_node = edge.from_node
            coords = list(reversed(edge.geometry.coordinates))
        else:
            raise ValueError(
                f"Edge '{edge.id}' is not connected to current junction '{origin_node}'."
            )

        avail_fuel = active_unit.fuel if active_unit else state.fuel
        if avail_fuel < edge.fuel_cost:
            if not active_unit:
                state.status = "failed_fuel"
            state.comms_log.append(
                CommsLogEntry(
                    time_min=state.elapsed_min,
                    tone="hazard",
                    message=f"Insufficient fuel ({avail_fuel} left) for {edge.label} (needs {edge.fuel_cost}).",
                )
            )
            return _render_snapshot(mission, state, active_engine, focused_edge_id=edge.id)

        mid_time = state.elapsed_min + max(1, edge.travel_time_min // 2)
        traversal_phase = _compute_storm_phase(mission, mid_time)
        hazard = edge.hazard_by_phase.get(traversal_phase, "clear")
        can_ford = bool(active_unit and active_unit.can_ford_shallow_flood)

        # 4x4 Rescue Truck can ford shallow_flood cleanly (+2 min wading)!
        is_blocked = hazard != "clear" and not (hazard == "shallow_flood" and can_ford)

        if is_blocked:
            state.discovered_hazards[edge.id] = hazard
            state.hazard_hits += 1
            if active_unit:
                active_unit.integrity_pct = max(0, active_unit.integrity_pct - 35)
                active_unit.fuel = max(0, active_unit.fuel - 1)
            else:
                state.integrity_pct = max(0, state.integrity_pct - 35)
                state.fuel = max(0, state.fuel - 1)
            state.elapsed_min += max(3, edge.travel_time_min // 2)
            last_move = LastMoveAnimation(
                unit_id=active_unit.id if active_unit else None,
                edge_id=edge.id,
                from_node=origin_node,
                to_node=target_node,
                coordinates=coords,
                hit_hazard=True,
                hazard_type=hazard,
            )
            unit_lbl = f"{active_unit.name}: " if active_unit else ""
            state.comms_log.append(
                CommsLogEntry(
                    time_min=state.elapsed_min,
                    tone="hazard",
                    message=(
                        f"{unit_lbl}HAZARD HIT on {edge.label}: {edge.hazard_narrative or hazard} "
                        f"(-35% integrity, forced retreat to {node_by_id[origin_node].label}!)"
                    ),
                )
            )
        else:
            extra_min = 2 if hazard == "shallow_flood" else 0
            leg_time = edge.travel_time_min + extra_min
            state.elapsed_min += leg_time
            if hazard == "shallow_flood":
                state.discovered_hazards[edge.id] = "shallow_flood"
            if active_unit:
                active_unit.fuel -= edge.fuel_cost
                active_unit.current_node_id = target_node
                active_unit.visited_node_ids.append(target_node)
                active_unit.traversed_edge_ids.append(edge.id)
            else:
                state.fuel -= edge.fuel_cost
                state.current_node_id = target_node
            state.visited_node_ids.append(target_node)
            state.traversed_edge_ids.append(edge.id)
            last_move = LastMoveAnimation(
                unit_id=active_unit.id if active_unit else None,
                edge_id=edge.id,
                from_node=origin_node,
                to_node=target_node,
                coordinates=coords,
                hit_hazard=False,
                hazard_type=hazard,
            )
            unit_lbl = f"{active_unit.icon} {active_unit.name}" if active_unit else "Convoy"
            ford_note = " (forded shallow water!)" if hazard == "shallow_flood" else ""
            state.comms_log.append(
                CommsLogEntry(
                    time_min=state.elapsed_min,
                    tone="verified" if hazard == "shallow_flood" else "info",
                    message=(
                        f"{unit_lbl} reached {node_by_id[target_node].label} via {edge.label} "
                        f"(+{leg_time} min, -{edge.fuel_cost} fuel){ford_note}."
                    ),
                )
            )
            cur_phase_after = _compute_storm_phase(mission, state.elapsed_min)
            _check_distress_call_completions(
                mission, state, active_unit, target_node, cur_phase_after
            )
            _handle_evacuation_node_arrival(mission, state, active_unit, target_node)

    _sync_aggregate_state_from_units(state)

    next_phase = _compute_storm_phase(mission, state.elapsed_min)
    if next_phase > prev_phase:
        phase_lbl = mission.phase_labels[min(next_phase - 1, len(mission.phase_labels) - 1)]
        newly_arrived = [
            d.title
            for d in mission.dispatches
            if prev_phase < d.arrives_at_phase <= next_phase
        ]
        new_calls = [
            f"{c.code}: {c.title}"
            for c in mission.distress_calls
            if prev_phase < c.arrives_at_phase <= next_phase
        ]
        extras = []
        if newly_arrived:
            extras.append(f"New intel: {', '.join(newly_arrived)}")
        if new_calls:
            extras.append(f"NEW DISTRESS CALL: {', '.join(new_calls)}")
        extra_txt = f" {' · '.join(extras)}." if extras else ""
        state.comms_log.append(
            CommsLogEntry(
                time_min=state.elapsed_min,
                tone="warning",
                message=f"STORM ESCALATION → {phase_lbl}! Floodwaters expanding.{extra_txt}",
            )
        )

    # Check terminal win / loss conditions
    is_evacuation = len(mission.evac_groups) > 0
    is_coordinator = len(mission.distress_calls) > 0
    if is_evacuation:
        total_pop = sum(g.count for g in mission.evac_groups)
        sheltered_pop = sum(state.shelter_occupied.values())
        if sheltered_pop >= total_pop and state.elapsed_min <= mission.time_budget_min:
            state.status = "victory"
            state.comms_log.append(
                CommsLogEntry(
                    time_min=state.elapsed_min,
                    tone="verified",
                    message=f"EVACUATION COMPLETE — All {total_pop} residents safely sheltered!",
                )
            )
        elif any(u.integrity_pct <= 0 for u in state.units):
            state.status = "failed_integrity"
        elif state.elapsed_min > mission.time_budget_min:
            state.status = "failed_time"
    elif is_coordinator:
        if len(state.completed_call_ids) >= len(mission.distress_calls) and state.elapsed_min <= mission.time_budget_min:
            state.status = "victory"
            state.comms_log.append(
                CommsLogEntry(
                    time_min=state.elapsed_min,
                    tone="verified",
                    message="ALL DISTRESS CALLS RESOLVED — Storm Command mission complete!",
                )
            )
        elif any(u.integrity_pct <= 0 for u in state.units):
            state.status = "failed_integrity"
        elif state.elapsed_min > mission.time_budget_min:
            state.status = "failed_time"
    else:
        if state.current_node_id == mission.destination_node_id and state.elapsed_min <= mission.time_budget_min:
            state.status = "victory"
            state.comms_log.append(
                CommsLogEntry(
                    time_min=state.elapsed_min,
                    tone="verified",
                    message=f"DESTINATION REACHED: {node_by_id[mission.destination_node_id].label}!",
                )
            )
        elif state.integrity_pct <= 0:
            state.status = "failed_integrity"
        elif state.elapsed_min > mission.time_budget_min:
            state.status = "failed_time"
            state.comms_log.append(
                CommsLogEntry(
                    time_min=state.elapsed_min,
                    tone="hazard",
                    message=f"TIME EXPIRED ({state.elapsed_min}/{mission.time_budget_min} min) — storm cut off final approach!",
                )
            )
        elif state.fuel <= 0 and state.current_node_id != mission.destination_node_id:
            state.status = "failed_fuel"
            state.comms_log.append(
                CommsLogEntry(
                    time_min=state.elapsed_min,
                    tone="hazard",
                    message="FUEL EXHAUSTED — convoy stranded before destination!",
                )
            )

    return _render_snapshot(
        mission,
        state,
        active_engine,
        focused_edge_id=focused_edge,
        last_move=last_move,
    )
