"""Tests for CriticalLink Tactical v2: multi-leg junction navigation, rising flood,
Scout Drone recon, and spoiler-free 'Papers, Please' active evidence verification.
"""

from __future__ import annotations

from fastapi.testclient import TestClient

from api.main import create_app
from core.store import InMemoryEvidenceStore


def _client() -> TestClient:
    return TestClient(create_app(store=InMemoryEvidenceStore([])))


def test_tactical_missions_list_and_start_hide_ground_truth_and_spoilers() -> None:
    client = _client()
    res = client.get("/v1/game/tactical/missions")
    assert res.status_code == 200
    body = res.json()
    assert body["synthetic"] is True
    assert body["operational_data_isolated"] is True
    ids = [m["id"] for m in body["items"]]
    assert ids[0].startswith("daily-")
    assert ids[1:] == [
        "mission-000",
        "mission-001",
        "mission-002",
        "mission-003",
        "mission-004",
        "mission-005",
        "mission-006",
    ]

    snap = client.post("/v1/game/tactical/missions/mission-001/start").json()
    assert snap["storm_phase"] == 1
    assert snap["state"]["current_node_id"] == "depot"
    assert snap["state"]["integrity_pct"] == 100
    assert snap["state"]["drone_charges"] == 2
    assert len(snap["nodes"]) == 9
    assert len(snap["edges"]) == 12
    # Phase 2 urgent surge dispatch must NOT be visible yet at Phase 1
    dispatch_ids = [d["id"] for d in snap["dispatches"]]
    assert "d-m1-surge-update" not in dispatch_ids

    for ed in snap["edges"]:
        assert "hazard_by_phase" not in ed
        assert ed["discovered_hazard"] is None

    for d in snap["dispatches"]:
        assert "valid_stamps" not in d
        assert "canonical_stamp" not in d
        assert d["verification_feedback"] is None
        assert d["evidence_record"] is None


def test_active_verification_stamps_drone_recon_hazard_retreat_and_storm_escalation() -> None:
    client = _client()
    snap = client.post("/v1/game/tactical/missions/mission-001/start").json()
    state = snap["state"]

    # 1) Stamp fresh SAR -> Accept (correct, feeds EIP!)
    snap = client.post(
        "/v1/game/tactical/missions/mission-001/action",
        json={"state": state, "action": "stamp", "dispatch_id": "d-m1-recent-sar", "stamp": "accept"},
    ).json()
    state = snap["state"]
    edges = {e["id"]: e for e in snap["edges"]}
    assert edges["e-mill-relief"]["eip_status"] == "potential_conflict"
    assert "FLOOD_EXTENT_INTERSECTS" in edges["e-mill-relief"]["eip_reasons"]
    assert edges["e-north-ridge"]["eip_status"] == "no_mapped_overlap"
    assert edges["e-south-culvert"]["eip_status"] == "insufficient_evidence"
    assert "OUTSIDE_COVERAGE" in edges["e-south-culvert"]["eip_reasons"]

    # 2) Stamp 54h optical map -> Flag Stale (correct)
    snap = client.post(
        "/v1/game/tactical/missions/mission-001/action",
        json={"state": state, "action": "stamp", "dispatch_id": "d-m1-optical-archive", "stamp": "flag_stale"},
    ).json()
    state = snap["state"]
    d_opt = next(d for d in snap["dispatches"] if d["id"] == "d-m1-optical-archive")
    assert d_opt["stamp_correct"] is True

    # 3) Deploy Scout Drone on uncovered e-south-culvert -> reveals washed_out hazard & updates EIP
    snap = client.post(
        "/v1/game/tactical/missions/mission-001/action",
        json={"state": state, "action": "drone", "edge_id": "e-south-culvert"},
    ).json()
    state = snap["state"]
    assert state["drone_charges"] == 1
    edges = {e["id"]: e for e in snap["edges"]}
    assert edges["e-south-culvert"]["drone_verified"] is True
    assert edges["e-south-culvert"]["discovered_hazard"] == "washed_out"
    assert edges["e-south-culvert"]["eip_status"] == "potential_conflict"

    # 4) Drive Depot -> Mill Crossroads, then recklessly drive into flooded Valley Bridge -> hazard hit + retreat!
    snap = client.post(
        "/v1/game/tactical/missions/mission-001/action",
        json={"state": state, "action": "move", "edge_id": "e-depot-mill"},
    ).json()
    state = snap["state"]
    assert state["current_node_id"] == "mill_cross"

    snap = client.post(
        "/v1/game/tactical/missions/mission-001/action",
        json={"state": state, "action": "move", "edge_id": "e-mill-relief"},
    ).json()
    state = snap["state"]
    assert snap["last_move"]["hit_hazard"] is True
    assert state["current_node_id"] == "mill_cross"  # forced retreat!
    assert state["integrity_pct"] == 65
    assert state["hazard_hits"] == 1
    # Time has now crossed Phase 2 threshold (>=9 min) -> storm escalates & urgent surge dispatch arrives!
    assert snap["storm_phase"] >= 2
    assert any(d["id"] == "d-m1-surge-update" for d in snap["dispatches"])

    # Operational store remains completely empty (zero synthetic leakage)
    assert client.get("/v1/evidence").json()["items"] == []


def test_full_multi_leg_victory_mission_001_002_and_003() -> None:
    client = _client()

    # --- Mission 001 clean High Ridge victory ---
    snap = client.post("/v1/game/tactical/missions/mission-001/start").json()
    for d_id, st in [
        ("d-m1-recent-sar", "accept"),
        ("d-m1-optical-archive", "flag_stale"),
        ("d-m1-social-bridge", "flag_unverified"),
        ("d-m1-south-gauge", "accept"),
    ]:
        snap = client.post(
            "/v1/game/tactical/missions/mission-001/action",
            json={"state": snap["state"], "action": "stamp", "dispatch_id": d_id, "stamp": st},
        ).json()

    for edge_id in ["e-depot-north", "e-north-ridge", "e-ridge-east", "e-east-relief"]:
        snap = client.post(
            "/v1/game/tactical/missions/mission-001/action",
            json={"state": snap["state"], "action": "move", "edge_id": edge_id},
        ).json()
        # Accept Phase 2 surge dispatch once it arrives mid-journey!
        if snap["state"]["status"] == "active" and any(
            d["id"] == "d-m1-surge-update" and d["player_stamp"] is None for d in snap["dispatches"]
        ):
            snap = client.post(
                "/v1/game/tactical/missions/mission-001/action",
                json={
                    "state": snap["state"],
                    "action": "stamp",
                    "dispatch_id": "d-m1-surge-update",
                    "stamp": "accept",
                },
            ).json()

    assert snap["state"]["status"] == "victory"
    assert snap["debrief"] is not None
    assert snap["debrief"]["total_score"] >= 88
    assert snap["debrief"]["rank_label"] == "Verified Navigator"
    assert sum(c["weight_pct"] for c in snap["debrief"]["score_breakdown"]) == 100

    # --- Mission 002 clean West Upland victory ---
    s2 = client.post("/v1/game/tactical/missions/mission-002/start").json()
    for d_id, st in [
        ("d-m2-vendor-a", "flag_stale"),
        ("d-m2-vendor-b", "flag_correlated"),
        ("d-m2-council-closure", "accept"),
        ("d-m2-eyewitness", "flag_unverified"),
        ("d-m2-fresh-csg", "accept"),
    ]:
        s2 = client.post(
            "/v1/game/tactical/missions/mission-002/action",
            json={"state": s2["state"], "action": "stamp", "dispatch_id": d_id, "stamp": st},
        ).json()
    for edge_id in ["m2-yard-west", "m2-west-upland", "m2-upland-sub"]:
        s2 = client.post(
            "/v1/game/tactical/missions/mission-002/action",
            json={"state": s2["state"], "action": "move", "edge_id": edge_id},
        ).json()
    assert s2["state"]["status"] == "victory"
    assert s2["debrief"]["total_score"] >= 88

    # --- Mission 003 clean Quarry Ridge victory ---
    s3 = client.post("/v1/game/tactical/missions/mission-003/start").json()
    for d_id, st in [
        ("d-m3-fresh-s1", "accept"),
        ("d-m3-failed-sensor", "flag_unverified"),
    ]:
        s3 = client.post(
            "/v1/game/tactical/missions/mission-003/action",
            json={"state": s3["state"], "action": "stamp", "dispatch_id": d_id, "stamp": st},
        ).json()
    for edge_id in ["m3-cot-quarry", "m3-quarry-ridge", "m3-quarry-shelter"]:
        s3 = client.post(
            "/v1/game/tactical/missions/mission-003/action",
            json={"state": s3["state"], "action": "move", "edge_id": edge_id},
        ).json()
    assert s3["state"]["status"] == "victory"
    assert s3["debrief"]["total_score"] >= 85


def test_coordinator_mode_multi_unit_shallow_fording_and_distress_calls() -> None:
    client = _client()
    snap = client.post("/v1/game/tactical/missions/mission-004/start").json()
    assert snap["mode"] == "coordinator"
    assert len(snap["state"]["units"]) == 2
    assert snap["state"]["active_unit_id"] == "van-1"
    # Phase 1: SOS #1 (clinic) and SOS #2 (ford) active; SOS #3 (tower) arrives at Phase 2
    assert [c["id"] for c in snap["distress_calls"]] == ["sos-clinic", "sos-ford"]

    # Verify all 3 dispatches cleanly
    for d_id, st in [
        ("d-m4-sar", "accept"),
        ("d-m4-stale", "flag_stale"),
        ("d-m4-ford-advisory", "accept"),
    ]:
        snap = client.post(
            "/v1/game/tactical/missions/mission-004/action",
            json={"state": snap["state"], "action": "stamp", "dispatch_id": d_id, "stamp": st},
        ).json()

    # Switch to 4x4 Rescue Truck and ford shallow floodwater cleanly to Mill Ford -> resolves SOS #2!
    snap = client.post(
        "/v1/game/tactical/missions/mission-004/action",
        json={"state": snap["state"], "action": "select_unit", "unit_id": "truck-4x4"},
    ).json()
    assert snap["state"]["active_unit_id"] == "truck-4x4"

    snap = client.post(
        "/v1/game/tactical/missions/mission-004/action",
        json={"state": snap["state"], "action": "move", "edge_id": "m4-fire-ford"},
    ).json()
    assert snap["last_move"]["hit_hazard"] is False
    assert snap["last_move"]["hazard_type"] == "shallow_flood"
    assert snap["state"]["hazard_hits"] == 0
    assert snap["state"]["completed_call_ids"].get("sos-ford") == "truck-4x4"
    # Elapsed time is now 3 + 7 = 10 min -> Storm Phase 2 triggered -> SOS #3 (North Tower) arrives!
    assert snap["storm_phase"] >= 2
    assert any(c["id"] == "sos-tower" for c in snap["distress_calls"])

    # Switch back to Medical Van and route via high ground: Hospital -> North Ridge -> North Tower (SOS #3) -> East Clinic (SOS #1)
    snap = client.post(
        "/v1/game/tactical/missions/mission-004/action",
        json={"state": snap["state"], "action": "select_unit", "unit_id": "van-1"},
    ).json()
    for edge_id in ["m4-hosp-ridge", "m4-ridge-tower", "m4-tower-clinic"]:
        snap = client.post(
            "/v1/game/tactical/missions/mission-004/action",
            json={"state": snap["state"], "action": "move", "edge_id": edge_id},
        ).json()

    assert snap["state"]["status"] == "victory"
    assert set(snap["state"]["completed_call_ids"].keys()) == {"sos-clinic", "sos-ford", "sos-tower"}
    assert snap["debrief"]["rank_label"] == "Verified Commander"
    assert snap["debrief"]["total_score"] >= 88


def test_procedural_daily_challenge_determinism_and_solvability() -> None:
    from collections import deque

    client = _client()
    a1 = client.post("/v1/game/tactical/missions/daily-2026-11-28/start").json()
    a2 = client.post("/v1/game/tactical/missions/daily-2026-11-28/start").json()
    b1 = client.post("/v1/game/tactical/missions/daily-2026-11-29/start").json()

    assert a1["mode"] == "daily"
    assert a1["daily_seed"] == "2026-11-28"
    assert "OSM" in a1["location_label"]
    assert a1["nodes"] == a2["nodes"]
    assert a1["edges"] == a2["edges"]
    assert a1["daily_seed"] != b1["daily_seed"]

    # Confirm guaranteed solvable safe corridor across multiple seeds & multiple real OSM towns!
    towns_seen: set[str] = set()
    for seed in ("2026-11-28", "2026-11-29", "2026-11-30", "custom-test-77", "seed-athlone-99"):
        snap = client.post(f"/v1/game/tactical/missions/daily-{seed}/start").json()
        towns_seen.add(snap["location_label"])
        snap = client.post(
            f"/v1/game/tactical/missions/daily-{seed}/action",
            json={"state": snap["state"], "action": "stamp", "dispatch_id": "daily-sar", "stamp": "accept"},
        ).json()

        # Verify at least one road is flagged potential_conflict by the fresh SAR pass
        assert any(e["eip_status"] == "potential_conflict" for e in snap["edges"])

        # BFS across ONLY no_mapped_overlap real OSM streets from origin -> destination
        origin = snap["origin_node_id"]
        dest = snap["destination_node_id"]
        adj: dict[str, list[tuple[str, str]]] = {}
        for e in snap["edges"]:
            if e["eip_status"] == "no_mapped_overlap":
                adj.setdefault(e["from_node"], []).append((e["to_node"], e["id"]))
                adj.setdefault(e["to_node"], []).append((e["from_node"], e["id"]))

        q = deque([(origin, [])])
        visited = {origin}
        safe_path: list[str] = []
        while q:
            cur, p = q.popleft()
            if cur == dest:
                safe_path = p
                break
            for nxt, eid in adj.get(cur, []):
                if nxt not in visited:
                    visited.add(nxt)
                    q.append((nxt, p + [eid]))

        assert safe_path, f"Daily seed '{seed}' must have a guaranteed SAR-clear OSM route!"
        for edge_id in safe_path:
            snap = client.post(
                f"/v1/game/tactical/missions/daily-{seed}/action",
                json={"state": snap["state"], "action": "move", "edge_id": edge_id},
            ).json()
        assert snap["state"]["status"] == "victory"
        assert snap["state"]["hazard_hits"] == 0
        assert f"CriticalLink Daily · {seed}" in snap["debrief"]["share_text"]
    assert len(towns_seen) >= 2


def test_mission_005_evacuation_accessibility_shelter_overflow_and_galileo_osnma() -> None:
    client = _client()
    snap = client.post("/v1/game/tactical/missions/mission-005/start").json()
    assert snap["mode"] == "evacuation"
    assert snap["total_evac_target"] == 16
    assert snap["total_evacuated"] == 0
    assert len(snap["evac_groups"]) == 3
    assert len(snap["shelters"]) == 2

    # 1) Run REAL local 4-layer Galileo OSNMA verifier on BOTH spoofed & genuine dispatches!
    snap = client.post(
        "/v1/game/tactical/missions/mission-005/action",
        json={"state": snap["state"], "action": "verify_osnma", "dispatch_id": "d-m5-osnma-spoof"},
    ).json()
    d_spoof = next(d for d in snap["dispatches"] if d["id"] == "d-m5-osnma-spoof")
    assert d_spoof["osnma_result"]["policy_version"] == "galileo-osnma-0.1"
    assert d_spoof["osnma_result"]["status"] == "authentication_failed"
    assert "AUTHENTICATION_FAILED" in d_spoof["osnma_result"]["reasons"]
    assert snap["focused_assessment"]["policy_version"] == "galileo-osnma-0.1"

    snap = client.post(
        "/v1/game/tactical/missions/mission-005/action",
        json={"state": snap["state"], "action": "verify_osnma", "dispatch_id": "d-m5-osnma-genuine"},
    ).json()
    d_gen = next(d for d in snap["dispatches"] if d["id"] == "d-m5-osnma-genuine")
    assert d_gen["osnma_result"]["status"] == "authenticated"
    assert "OSNMA_LOCALLY_VERIFIED" in d_gen["osnma_result"]["reasons"]
    assert "188/188" in d_gen["osnma_result"]["tag0_summary"]

    # Stamp all 3 dispatches accurately
    for d_id, st in [
        ("d-m5-sar", "accept"),
        ("d-m5-osnma-spoof", "flag_unverified"),
        ("d-m5-osnma-genuine", "accept"),
    ]:
        snap = client.post(
            "/v1/game/tactical/missions/mission-005/action",
            json={"state": snap["state"], "action": "stamp", "dispatch_id": d_id, "stamp": st},
        ).json()

    # 2) Verify Standard Coach CANNOT board mobility-assisted St. Brigid Care Home
    # First send Standard Coach (bus-1, 8 seats): Depot -> Terrace (boards 6) -> School (boards 2, full 8/8!) -> East Hall (drops 8 -> 8/10)
    for edge_id in ["m5-depot-terrace", "m5-terrace-school", "m5-school-east"]:
        snap = client.post(
            "/v1/game/tactical/missions/mission-005/action",
            json={"state": snap["state"], "action": "move", "edge_id": edge_id},
        ).json()
    assert snap["total_evacuated"] == 8
    east_sh = next(s for s in snap["shelters"] if s["id"] == "shelter-east")
    assert east_sh["occupied"] == 8

    # Return Standard Coach to School (boards remaining 4) -> East Hall (drops 2 -> 10/10 FULL, 2 stay onboard!) -> North Ridge (drops 2!)
    for edge_id in ["m5-school-east", "m5-school-east", "m5-north-east"]:
        snap = client.post(
            "/v1/game/tactical/missions/mission-005/action",
            json={"state": snap["state"], "action": "move", "edge_id": edge_id},
        ).json()
    east_sh = next(s for s in snap["shelters"] if s["id"] == "shelter-east")
    north_sh = next(s for s in snap["shelters"] if s["id"] == "shelter-north")
    assert east_sh["occupied"] == 10  # Shelter capacity limit enforced!
    assert north_sh["occupied"] == 2  # Overflow successfully diverted!

    # 3) Switch to Accessible Mini-Bus (shuttle-1, 4 seats + wheelchair lift): Depot -> Care Home (boards 4) -> North Ridge (drops 4 -> 16/16 VICTORY!)
    snap = client.post(
        "/v1/game/tactical/missions/mission-005/action",
        json={"state": snap["state"], "action": "select_unit", "unit_id": "shuttle-1"},
    ).json()
    for edge_id in ["m5-depot-care", "m5-care-north"]:
        snap = client.post(
            "/v1/game/tactical/missions/mission-005/action",
            json={"state": snap["state"], "action": "move", "edge_id": edge_id},
        ).json()

    assert snap["state"]["status"] == "victory"
    assert snap["total_evacuated"] == 16
    assert snap["debrief"]["rank_label"] == "Verified Evacuation Lead"
    assert snap["debrief"]["total_score"] >= 88


def test_mission_000_real_emsr718_historical_replay_uses_genuine_archived_evidence() -> None:
    client = _client()
    snap = client.post("/v1/game/tactical/missions/mission-000/start").json()
    assert snap["mode"] == "historical_replay"
    assert snap["historical_replay"] is True

    # Accept the 3 genuine archived provider records + flag the synthetic social trap
    for d_id, st in [
        ("d-m0-real-cems", "accept"),
        ("d-m0-real-gsi", "accept"),
        ("d-m0-real-met", "accept"),
        ("d-m0-synth-rumor", "flag_unverified"),
    ]:
        snap = client.post(
            "/v1/game/tactical/missions/mission-000/action",
            json={"state": snap["state"], "action": "stamp", "dispatch_id": d_id, "stamp": st},
        ).json()

    # Genuine records retain synthetic=False and unmodified provenance!
    d_cems = next(d for d in snap["dispatches"] if d["id"] == "d-m0-real-cems")
    assert d_cems["evidence_record"]["synthetic"] is False
    assert (
        d_cems["evidence_record"]["sha256"]
        == "2f2039bd645de3f8f1a120ea717287bb3640e421f94e107dc98a9353b95ab947"
    )

    edges = {e["id"]: e for e in snap["edges"]}
    # Ballagh East crosses the REAL April 15 2024 COSMO-SkyMed flood extent -> potential_conflict
    assert edges["em-ballaghw-ballaghe"]["eip_status"] == "potential_conflict"
    assert "FLOOD_EXTENT_INTERSECTS" in edges["em-ballaghw-ballaghe"]["eip_reasons"]
    # Four Roads North ridge lies inside AOI02 with ZERO flood intersection -> no_mapped_overlap
    assert edges["em-ballaghw-fourroads"]["eip_status"] == "no_mapped_overlap"
    assert edges["em-fourroads-lecarrow-n"]["eip_status"] == "no_mapped_overlap"
    # Athlone Approach lies OUTSIDE genuine AOI02 coverage -> insufficient_evidence (OUTSIDE_COVERAGE)
    assert edges["em-eastridge-athlone"]["eip_status"] == "insufficient_evidence"
    assert "OUTSIDE_COVERAGE" in edges["em-eastridge-athlone"]["eip_reasons"]

    # Drive the real-data dry northern corridor to Lecarrow Relief Point -> Victory!
    for edge_id in [
        "em-rahara-ballaghw",
        "em-ballaghw-fourroads",
        "em-fourroads-lecarrow-n",
        "em-lecarrow-n-dest",
    ]:
        snap = client.post(
            "/v1/game/tactical/missions/mission-000/action",
            json={"state": snap["state"], "action": "move", "edge_id": edge_id},
        ).json()

    assert snap["state"]["status"] == "victory"
    assert snap["debrief"]["total_score"] >= 88
    assert snap["focused_assessment"]["independence"]["independent_group_count"] == 3
