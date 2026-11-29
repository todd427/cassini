"""Tests for the Irish Sea Subsea Cable policy (subsea-cable-0.1), scenario API, and Mission 006."""

from __future__ import annotations

from fastapi.testclient import TestClient

from api.main import create_app
from core.engine import AssessmentEngine
from core.models import ClaimRequest, Evidence
from policies import build_default_registry


def test_subsea_cable_policy_registered_and_isolated_from_operational_store() -> None:
    client = TestClient(create_app())

    caps = client.get("/v1/capabilities").json()
    assert "subsea_cable_corridor_clear" in caps["supported_claim_types"]

    pols = client.get("/v1/policies").json()
    versions = {p["policy_version"] for p in pols["policies"]}
    assert "subsea-cable-0.1" in versions

    # Operational store remains 100% genuine (no synthetic subsea records leaked)
    op_items = client.get("/v1/evidence").json()["items"]
    assert all(not ev["synthetic"] for ev in op_items)
    assert all(ev["kind"] != "sar_vessel_detection" for ev in op_items)

    # Isolated subsea scenario endpoint serves the 3 synthetic Irish Sea sources
    sc = client.get("/v1/scenarios/subsea-cable").json()
    assert sc["synthetic"] is True
    assert sc["operational_data_isolated"] is True
    assert sc["count"] == 3


def test_subsea_cable_three_outcomes_and_graph_independence() -> None:
    client = TestClient(create_app())

    # 1. Dublin–Holyhead trunk crosses SAR dark-vessel polygon + OTDR + AIS blackout
    conflict_claim = {
        "claim_id": "test-subsea-conflict",
        "claim_type": "subsea_cable_corridor_clear",
        "geometry": {
            "type": "LineString",
            "coordinates": [[-6.065, 53.345], [-5.902, 53.321], [-5.78, 53.318]],
        },
        "claimed_at": "2026-04-20T06:15:00Z",
        "source_label": "Synthetic test claim (Dublin–Holyhead)",
        "synthetic": True,
    }
    res_conflict = client.post("/v1/scenarios/subsea-cable/assess/graph", json=conflict_claim)
    assert res_conflict.status_code == 200
    body = res_conflict.json()
    assert body["assessment"]["policy_version"] == "subsea-cable-0.1"
    assert body["assessment"]["status"] == "potential_conflict"
    assert "SAR_VESSEL_OVER_CABLE" in body["assessment"]["reasons"]
    assert "OTDR_ATTENUATION_ANOMALY" in body["assessment"]["reasons"]
    assert "AIS_DARK_VESSEL_ANOMALY" in body["assessment"]["reasons"]
    assert body["assessment"]["independence"]["independent_group_count"] == 3
    assert body["graph"]["independent_group_count"] == 3

    # 2. Lambay North backup cable inside SAR swath with zero vessel overlap
    clear_claim = {
        "claim_id": "test-subsea-covered-clear",
        "claim_type": "subsea_cable_corridor_clear",
        "geometry": {
            "type": "LineString",
            "coordinates": [[-6.07, 53.425], [-5.92, 53.422], [-5.72, 53.418]],
        },
        "claimed_at": "2026-04-20T06:15:00Z",
        "source_label": "Synthetic test claim (Lambay North Backup)",
        "synthetic": True,
    }
    res_clear = client.post("/v1/scenarios/subsea-cable/assess", json=clear_claim)
    assert res_clear.status_code == 200
    clear_body = res_clear.json()
    assert clear_body["status"] == "no_mapped_overlap"
    assert "NO_MAPPED_VESSEL_OVERLAP" in clear_body["reasons"]

    # 3. St. George's deep leg outside SAR swath coverage
    outside_claim = {
        "claim_id": "test-subsea-outside",
        "claim_type": "subsea_cable_corridor_clear",
        "geometry": {
            "type": "LineString",
            "coordinates": [[-5.75, 53.08], [-5.52, 53.05]],
        },
        "claimed_at": "2026-04-20T06:15:00Z",
        "source_label": "Synthetic test claim (Outside SAR Swath)",
        "synthetic": True,
    }
    res_outside = client.post("/v1/scenarios/subsea-cable/assess", json=outside_claim)
    assert res_outside.status_code == 200
    out_body = res_outside.json()
    assert out_body["status"] == "insufficient_evidence"
    assert "OUTSIDE_COVERAGE" in out_body["reasons"]


def test_subsea_indirect_only_never_asserts_conflict_and_blocks_future_decision_time() -> None:
    engine = AssessmentEngine(build_default_registry())
    otdr_only = Evidence.model_validate(
        {
            "id": "otdr-only",
            "source": "synthetic_cls",
            "observed_at": "2026-04-20T05:48:00Z",
            "available_at": "2026-04-20T05:50:00Z",
            "kind": "cable_otdr_fault",
            "geometry": {"type": "Point", "coordinates": [-5.902, 53.321]},
            "attributes": {"attenuation_spike_db": 7.0, "fault_km_post": 18.4},
            "synthetic": True,
        }
    )
    claim = ClaimRequest.model_validate(
        {
            "claim_id": "test-indirect-only",
            "claim_type": "subsea_cable_corridor_clear",
            "geometry": {"type": "LineString", "coordinates": [[-6.06, 53.34], [-5.80, 53.32]]},
            "claimed_at": "2026-04-20T06:15:00Z",
            "source_label": "Indirect-only test",
            "synthetic": True,
        }
    )
    res = engine.assess(claim, [otdr_only])
    assert res.status == "insufficient_evidence"
    assert "INDIRECT_EVIDENCE_ONLY" in res.reasons

    # Decision-time before available_at (05:30Z < 05:50Z) must exclude OTDR record
    dt_claim = ClaimRequest.model_validate(
        {
            "claim_id": "test-dt-block",
            "claim_type": "subsea_cable_corridor_clear",
            "geometry": {"type": "LineString", "coordinates": [[-6.06, 53.34], [-5.80, 53.32]]},
            "claimed_at": "2026-04-20T05:30:00Z",
            "assessment_mode": "decision_time",
            "decision_time": "2026-04-20T05:30:00Z",
            "source_label": "Decision-time test",
            "synthetic": True,
        }
    )
    dt_res = engine.assess(dt_claim, [otdr_only])
    assert dt_res.status == "insufficient_evidence"
    assert "NOT_AVAILABLE_AT_DECISION_TIME" in dt_res.reasons


def test_mission_006_irish_sea_cable_patrol_osnma_and_victory() -> None:
    client = TestClient(create_app())

    missions = client.get("/v1/game/tactical/missions").json()["items"]
    assert any(m["id"] == "mission-006" and m["title"] == "Cable Watch" for m in missions)

    snap = client.post("/v1/game/tactical/missions/mission-006/start").json()
    assert snap["code"] == "MISSION 006"
    assert len(snap["state"]["units"]) == 2
    assert len(snap["distress_calls"]) == 2  # Phase 1 alerts; ALERT #3 arrives at Phase 2

    def act(payload: dict) -> dict:
        nonlocal snap
        res = client.post(
            "/v1/game/tactical/missions/mission-006/action",
            json={"state": snap["state"], **payload},
        )
        assert res.status_code == 200
        snap = res.json()
        return snap

    # Run real local 4-layer Galileo OSNMA crypto audit on spoofed buoy relay
    act({"action": "verify_osnma", "dispatch_id": "d-m6-osnma-spoof"})
    buoy_dispatch = next(d for d in snap["dispatches"] if d["id"] == "d-m6-osnma-spoof")
    assert buoy_dispatch["osnma_result"]["status"] == "authentication_failed"

    # Stamp all 4 maritime dispatches
    act({"action": "stamp", "dispatch_id": "d-m6-sar-vessel", "stamp": "accept"})
    act({"action": "stamp", "dispatch_id": "d-m6-otdr-km18", "stamp": "accept"})
    act({"action": "stamp", "dispatch_id": "d-m6-osnma-spoof", "stamp": "flag_unverified"})
    act({"action": "stamp", "dispatch_id": "d-m6-stale-ais", "stamp": "flag_stale"})

    # Route Cable Ship Wave Sentinel through rough Codling Bank swell -> resolves ALERT #2!
    act({"action": "select_unit", "unit_id": "cable-ship"})
    act({"action": "move", "edge_id": "m6-pier-bray"})
    act({"action": "move", "edge_id": "m6-bray-codling"})
    assert "alert-codling" in snap["state"]["completed_call_ids"]

    # Route Patrol Cutter LÉ Aoife along calm Lambay North lane -> resolves ALERT #3 & ALERT #1 -> Victory!
    act({"action": "select_unit", "unit_id": "cutter-1"})
    act({"action": "move", "edge_id": "m6-howth-lambay"})
    act({"action": "move", "edge_id": "m6-lambay-kishnorth"})
    act({"action": "move", "edge_id": "m6-kishnorth-splice"})

    assert snap["state"]["status"] == "victory"
    assert snap["debrief"]["total_score"] >= 90
