"""Tests for CriticalLink Scope 1 Game Mode: isolated missions, live EIP evaluation, and scoring."""

from __future__ import annotations

from fastapi.testclient import TestClient

from api.main import create_app
from core.store import InMemoryEvidenceStore
from game.scoring import SCORING_WEIGHTS


def _make_client() -> TestClient:
    # Empty operational store proves game endpoints never depend on or mutate operational data
    app = create_app(store=InMemoryEvidenceStore([]))
    return TestClient(app)


def test_game_missions_list_and_public_briefing_hide_ground_truth() -> None:
    client = _make_client()

    res = client.get("/v1/game/missions")
    assert res.status_code == 200
    body = res.json()
    assert body["synthetic"] is True
    assert body["operational_data_isolated"] is True
    ids = [m["id"] for m in body["items"]]
    assert ids == ["mission-001", "mission-002", "mission-003"]

    for mission_id in ids:
        detail = client.get(f"/v1/game/missions/{mission_id}")
        assert detail.status_code == 200
        payload = detail.json()
        assert payload["synthetic"] is True
        assert payload["operational_data_isolated"] is True
        assert len(payload["routes"]) == 3
        for route in payload["routes"]:
            assert "ground_truth_outcome" not in route
            assert "safety_score_raw" not in route
            assert "mission_completed" not in route
        for teaser in payload["evidence_teasers"]:
            assert "evidence_record" not in teaser
            assert "detail" not in teaser


def test_game_mode_is_strictly_isolated_from_operational_store() -> None:
    client = _make_client()

    # Before playing: operational store is empty
    assert client.get("/v1/evidence").json()["items"] == []

    # Inspect & evaluate Mission 001
    insp = client.post(
        "/v1/game/missions/mission-001/inspect",
        json={"inspected_evidence_ids": ["game-m001-recent-sar", "game-m001-south-gauge"]},
    )
    assert insp.status_code == 200
    ev = client.post(
        "/v1/game/missions/mission-001/evaluate",
        json={
            "selected_route_id": "route-b",
            "inspected_evidence_ids": ["game-m001-recent-sar", "game-m001-south-gauge"],
        },
    )
    assert ev.status_code == 200

    # After playing: operational store STILL empty — zero synthetic game leakage
    assert client.get("/v1/evidence").json()["items"] == []


def test_mission_001_the_last_delivery_eip_mechanics_and_scoring() -> None:
    client = _make_client()

    # 1) Zero sources inspected -> NO_EVIDENCE across all routes
    r0 = client.post("/v1/game/missions/mission-001/inspect", json={"inspected_evidence_ids": []})
    assert r0.status_code == 200
    d0 = r0.json()
    assert d0["inspection_time_min"] == 0
    for rid in ("route-a", "route-b", "route-c"):
        assert d0["route_assessments"][rid]["assessment"]["status"] == "insufficient_evidence"
        assert d0["route_assessments"][rid]["assessment"]["reasons"] == ["NO_EVIDENCE"]

    # 2) Historical 54h baseline only -> OBSERVATION_STALE across all routes
    r_stale = client.post(
        "/v1/game/missions/mission-001/inspect",
        json={"inspected_evidence_ids": ["game-m001-historical-baseline"]},
    )
    assert r_stale.status_code == 200
    d_stale = r_stale.json()
    assert d_stale["inspection_time_min"] == 2
    for rid in ("route-a", "route-b", "route-c"):
        assert d_stale["route_assessments"][rid]["assessment"]["status"] == "insufficient_evidence"
        assert "OBSERVATION_STALE" in d_stale["route_assessments"][rid]["assessment"]["reasons"]

    # 3) Inspect Recent SAR + South Gauge -> live deterministic EIP differentiation
    r_key = client.post(
        "/v1/game/missions/mission-001/inspect",
        json={"inspected_evidence_ids": ["game-m001-recent-sar", "game-m001-south-gauge"]},
    )
    assert r_key.status_code == 200
    d_key = r_key.json()
    assert d_key["inspection_time_min"] == 7  # 4 + 3

    # Route A: flooded valley -> potential_conflict
    ra = d_key["route_assessments"]["route-a"]["assessment"]
    assert ra["status"] == "potential_conflict"
    assert "FLOOD_EXTENT_INTERSECTS" in ra["reasons"]

    # Route B: northern ridge inside swath -> no_mapped_overlap
    rb = d_key["route_assessments"]["route-b"]["assessment"]
    assert rb["status"] == "no_mapped_overlap"
    assert "NO_MAPPED_OVERLAP" in rb["reasons"]

    # Route C: outside SAR swath + elevated indirect gauge -> insufficient_evidence
    rc = d_key["route_assessments"]["route-c"]["assessment"]
    assert rc["status"] == "insufficient_evidence"
    assert "OUTSIDE_COVERAGE" in rc["reasons"]
    assert "CONTEXTUAL_WATER_LEVEL_ELEVATED" in rc["reasons"]

    # 4) Commit to Route B with key evidence -> Verified Navigator, high score
    eval_good = client.post(
        "/v1/game/missions/mission-001/evaluate",
        json={
            "selected_route_id": "route-b",
            "inspected_evidence_ids": ["game-m001-recent-sar", "game-m001-south-gauge"],
        },
    )
    assert eval_good.status_code == 200
    good = eval_good.json()
    assert good["mission_completed"] is True
    assert good["within_time_budget"] is True
    assert good["total_score"] >= 85
    assert good["rank_label"] == "Verified Navigator"
    assert sum(c["weight_pct"] for c in good["score_breakdown"]) == 100
    assert {c["key"]: c["weight_pct"] for c in good["score_breakdown"]} == SCORING_WEIGHTS
    # Share card is spoiler-free (must not name the winning route)
    assert "Route B" not in good["share_text"]
    assert "North Ridge" not in good["share_text"]

    # 5) Reckless rush on shortest Route A with zero inspection -> very low score
    eval_bad = client.post(
        "/v1/game/missions/mission-001/evaluate",
        json={"selected_route_id": "route-a", "inspected_evidence_ids": []},
    )
    assert eval_bad.status_code == 200
    bad = eval_bad.json()
    assert bad["mission_completed"] is False
    assert bad["total_score"] < 25
    assert bad["total_score"] < good["total_score"]


def test_mission_002_detects_shared_upstream_dependencies_and_official_closure() -> None:
    client = _make_client()

    # Inspecting Vendor Alpha + Vendor Beta derived maps exposes shared upstream Sentinel-1 pass
    res = client.post(
        "/v1/game/missions/mission-002/inspect",
        json={"inspected_evidence_ids": ["game-m002-derived-map-1", "game-m002-derived-map-2"]},
    )
    assert res.status_code == 200
    rb_assess = res.json()["route_assessments"]["route-b"]["assessment"]
    assert rb_assess["status"] == "insufficient_evidence"
    assert "OBSERVATION_STALE" in rb_assess["reasons"]
    assert rb_assess["independence"]["status"] == "shared_dependencies_detected"
    assert rb_assess["independence"]["independent_group_count"] == 1

    # Fresh X-Band SAR flags Route B conflict and clears Route C inside coverage
    res2 = client.post(
        "/v1/game/missions/mission-002/inspect",
        json={"inspected_evidence_ids": ["game-m002-fresh-csg", "game-m002-official-closure"]},
    )
    assert res2.status_code == 200
    assert res2.json()["route_assessments"]["route-b"]["assessment"]["status"] == "potential_conflict"
    assert res2.json()["route_assessments"]["route-c"]["assessment"]["status"] == "no_mapped_overlap"

    # Committing to Route A (closed bridge) fails; Route C succeeds
    eval_a = client.post(
        "/v1/game/missions/mission-002/evaluate",
        json={
            "selected_route_id": "route-a",
            "inspected_evidence_ids": ["game-m002-fresh-csg"],
        },
    ).json()
    assert eval_a["mission_completed"] is False
    assert eval_a["ground_truth_outcome"] == "closed_blocked"

    eval_c = client.post(
        "/v1/game/missions/mission-002/evaluate",
        json={
            "selected_route_id": "route-c",
            "inspected_evidence_ids": ["game-m002-fresh-csg", "game-m002-official-closure"],
        },
    ).json()
    assert eval_c["mission_completed"] is True
    assert eval_c["total_score"] >= 85


def test_mission_003_excludes_failed_auth_sensor_and_flags_outside_coverage() -> None:
    client = _make_client()

    res = client.post(
        "/v1/game/missions/mission-003/inspect",
        json={"inspected_evidence_ids": ["game-m003-fresh-sar", "game-m003-tampered-sensor"]},
    )
    assert res.status_code == 200
    assessments = res.json()["route_assessments"]

    # Route A: outside SAR swath AND tampered feed excluded via AUTHENTICATION_FAILED
    ra = assessments["route-a"]["assessment"]
    assert ra["status"] == "insufficient_evidence"
    assert "OUTSIDE_COVERAGE" in ra["reasons"]
    assert "AUTHENTICATION_FAILED" in ra["reasons"]

    # Route B: Quarry High Road -> no_mapped_overlap
    assert assessments["route-b"]["assessment"]["status"] == "no_mapped_overlap"
    # Route C: Canal Towpath -> potential_conflict
    assert assessments["route-c"]["assessment"]["status"] == "potential_conflict"

    ev_b = client.post(
        "/v1/game/missions/mission-003/evaluate",
        json={
            "selected_route_id": "route-b",
            "inspected_evidence_ids": ["game-m003-fresh-sar", "game-m003-tampered-sensor"],
        },
    ).json()
    assert ev_b["mission_completed"] is True
    assert ev_b["total_score"] >= 85


def test_game_error_handling_for_unknown_mission_route_and_evidence() -> None:
    client = _make_client()

    assert client.get("/v1/game/missions/mission-999").status_code == 404
    assert (
        client.post(
            "/v1/game/missions/mission-999/inspect",
            json={"inspected_evidence_ids": []},
        ).status_code
        == 404
    )
    assert (
        client.post(
            "/v1/game/missions/mission-001/inspect",
            json={"inspected_evidence_ids": ["nonexistent-ev"]},
        ).status_code
        == 422
    )
    assert (
        client.post(
            "/v1/game/missions/mission-001/evaluate",
            json={"selected_route_id": "route-z", "inspected_evidence_ids": []},
        ).status_code
        == 422
    )
