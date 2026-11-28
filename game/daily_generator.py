"""Deterministic seeded Procedural Daily Challenge generator over real OpenStreetMap (ODbL) road graphs.

Loads preserved offline OpenStreetMap street networks from `sample_data/game_osm/*.json`
(Athlone, Carrick-on-Shannon, Ballinasloe, Ennis) with zero live external network calls at runtime.
Guarantees every generated daily puzzle has:
  - Authentic multi-vertex OpenStreetMap street names, distances, and travel times
  - At least one flood-free corridor enclosed inside fresh SAR coverage (`NO_MAPPED_OVERLAP`)
  - At least one directly flooded shortcut (`FLOOD_EXTENT_INTERSECTS`)
  - Spoiler-free EIP intel traps (stale map, correlated derivative or Galileo OSNMA spoofed beacon, social rumor)
"""

from __future__ import annotations

import hashlib
import heapq
import json
import random
from datetime import datetime, timezone
from functools import lru_cache
from pathlib import Path
from typing import Any

from shapely.geometry import LineString, box, shape

from core.models import Evidence
from game.tactical_models import (
    JunctionNode,
    TacticalDispatchDefinition,
    TacticalEdgeDefinition,
    TacticalMissionDefinition,
)

OSM_DIR = Path(__file__).resolve().parent.parent / "sample_data" / "game_osm"

_VEHICLES = [
    "Cold-Chain Medical Van",
    "Emergency Supply Sprinter",
    "Mobile Triage Unit",
    "Regional Aid Convoy",
]


def default_daily_seed() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d")


@lru_cache(maxsize=1)
def load_osm_basins() -> list[dict[str, Any]]:
    """Load all preserved offline OpenStreetMap road-network bundles sorted deterministically."""
    if not OSM_DIR.exists():
        return []
    basins: list[dict[str, Any]] = []
    for path in sorted(OSM_DIR.glob("*.json")):
        data = json.loads(path.read_text(encoding="utf-8"))
        if len(data.get("nodes", [])) >= 4 and len(data.get("edges", [])) >= 4:
            basins.append(data)
    return basins


def _shortest_path(
    edges: list[dict[str, Any]],
    src: str,
    dst: str,
    penalized_edge_ids: set[str] | None = None,
) -> list[str]:
    """Return list of edge IDs on the lowest-cost path from src to dst."""
    pen = penalized_edge_ids or set()
    adj: dict[str, list[tuple[str, str, float]]] = {}
    for ed in edges:
        w = float(ed["travel_time_min"]) + (50.0 if ed["id"] in pen else 0.0)
        adj.setdefault(ed["from_node"], []).append((ed["to_node"], ed["id"], w))
        adj.setdefault(ed["to_node"], []).append((ed["from_node"], ed["id"], w))

    dist: dict[str, float] = {src: 0.0}
    prev: dict[str, tuple[str, str]] = {}
    pq: list[tuple[float, str]] = [(0.0, src)]
    while pq:
        d, cur = heapq.heappop(pq)
        if cur == dst:
            break
        if d > dist.get(cur, 1e9):
            continue
        for nxt, eid, w in adj.get(cur, []):
            nd = d + w
            if nd < dist.get(nxt, 1e9):
                dist[nxt] = nd
                prev[nxt] = (cur, eid)
                heapq.heappush(pq, (nd, nxt))
    if dst not in prev:
        return []
    path: list[str] = []
    cur = dst
    while cur != src:
        p, eid = prev[cur]
        path.append(eid)
        cur = p
    path.reverse()
    return path


def _poly_from_box(minx: float, miny: float, maxx: float, maxy: float) -> dict[str, Any]:
    return {
        "type": "Polygon",
        "coordinates": [
            [
                [round(minx, 5), round(miny, 5)],
                [round(maxx, 5), round(miny, 5)],
                [round(maxx, 5), round(maxy, 5)],
                [round(minx, 5), round(maxy, 5)],
                [round(minx, 5), round(miny, 5)],
            ]
        ],
    }


def _best_separated_point(
    target_line: LineString,
    safe_lines: list[LineString],
) -> tuple[float, float, float]:
    """Find (x, y, min_dist_to_safe) along target_line maximizing separation from safe_lines."""
    best = (0.0, 0.0, -1.0)
    for frac in (0.2, 0.35, 0.5, 0.65, 0.8):
        pt = target_line.interpolate(frac, normalized=True)
        d = min((pt.distance(sl) for sl in safe_lines), default=0.01)
        if d > best[2]:
            best = (pt.x, pt.y, d)
    return best


def _safe_flood_poly(
    target_line: LineString,
    safe_lines: list[LineString],
    radius: float,
) -> dict[str, Any]:
    """Build a flood polygon intersecting target_line while staying strictly clear of safe_lines."""
    px, py, max_clear = _best_separated_point(target_line, safe_lines)
    # Cap radius strictly below Chebyshev separation so box NEVER touches any safe_lines!
    safe_cap = max(0.00015, max_clear * 0.45)
    r = min(radius, safe_cap)
    for _ in range(8):
        cand = box(px - r, py - r * 0.72, px + r, py + r * 0.72)
        if cand.intersects(target_line) and not any(cand.intersects(sl) for sl in safe_lines):
            return _poly_from_box(px - r, py - r * 0.72, px + r, py + r * 0.72)
        r *= 0.6
    r = max(0.0001, r)
    return _poly_from_box(px - r, py - r, px + r, py + r)


def generate_daily_mission(seed: str | None = None) -> TacticalMissionDefinition:
    """Deterministically build a fresh solvable Daily Challenge over a real offline OSM town."""
    clean_seed = (seed or default_daily_seed()).strip() or default_daily_seed()
    digest = hashlib.sha256(f"criticallink-daily-osm-v2:{clean_seed}".encode("utf-8")).hexdigest()
    rng = random.Random(int(digest[:16], 16))

    basins = load_osm_basins()
    if not basins:
        raise RuntimeError("No offline OpenStreetMap bundles found in sample_data/game_osm/.")

    basin = basins[int(digest[16:24], 16) % len(basins)]
    vehicle_name = rng.choice(_VEHICLES)
    trap_style = rng.choice(["correlated_pair", "osnma_spoof"])

    raw_nodes: list[dict[str, Any]] = basin["nodes"]
    raw_edges: list[dict[str, Any]] = basin["edges"]
    origin_id: str = basin["origin_node_id"]
    dest_id: str = basin["destination_node_id"]

    # Reverse travel direction on half the seeds for extra variety!
    if rng.choice([True, False]):
        origin_id, dest_id = dest_id, origin_id

    # Compute primary fastest route P1 and alternate safe route P2
    p1_edges = _shortest_path(raw_edges, origin_id, dest_id)
    p2_edges = _shortest_path(raw_edges, origin_id, dest_id, penalized_edge_ids=set(p1_edges))

    edge_by_id = {ed["id"]: ed for ed in raw_edges}
    line_by_id = {ed["id"]: shape(ed["geometry"]) for ed in raw_edges}

    # Identify a real street on P1 strictly separated from P2 to flood; keep safe path 100% clear!
    p2_set = set(p2_edges)
    p1_set = set(p1_edges)

    def _pick_separated_flood_edge(candidates: list[str], safe_ids: set[str]) -> str | None:
        s_lines = [line_by_id[eid] for eid in safe_ids]
        scored = [
            (eid, _best_separated_point(line_by_id[eid], s_lines)[2])
            for eid in candidates
            if eid not in safe_ids
        ]
        good = [eid for eid, sep in scored if sep > 0.0006]
        if good:
            return rng.choice(good)
        scored.sort(key=lambda item: item[1], reverse=True)
        return scored[0][0] if scored and scored[0][1] > 0.0001 else None

    p1_only = [eid for eid in p1_edges if eid not in p2_set]
    chosen = _pick_separated_flood_edge(p1_only, p2_set)
    if chosen is not None:
        flood_edge_id = chosen
        safe_edge_ids = p2_set
    else:
        non_p1 = [ed["id"] for ed in raw_edges if ed["id"] not in p1_set]
        flood_edge_id = _pick_separated_flood_edge(non_p1, p1_set) or raw_edges[0]["id"]
        safe_edge_ids = p1_set

    safe_lines = [line_by_id[eid] for eid in safe_edge_ids]

    # Pick an optional Phase-2 secondary edge (not on safe path) that floods as storm crests
    secondary_candidates = [
        ed["id"]
        for ed in raw_edges
        if ed["id"] not in safe_edge_ids and ed["id"] != flood_edge_id
    ]
    phase2_edge_id = rng.choice(secondary_candidates) if secondary_candidates else None

    flood_p1 = _safe_flood_poly(line_by_id[flood_edge_id], safe_lines, radius=0.0045)
    flood_p2 = _safe_flood_poly(line_by_id[flood_edge_id], safe_lines, radius=0.0072)
    flood_p3 = _safe_flood_poly(line_by_id[flood_edge_id], safe_lines, radius=0.0098)

    # Full coverage box enclosing all nodes + safe path
    all_lons = [c[0] for ed in raw_edges for c in ed["geometry"]["coordinates"]]
    all_lats = [c[1] for ed in raw_edges for c in ed["geometry"]["coordinates"]]
    full_cov = _poly_from_box(
        min(all_lons) - 0.008,
        min(all_lats) - 0.008,
        max(all_lons) + 0.008,
        max(all_lats) + 0.008,
    )

    # Build SAR swath enclosing the entire safe path + primary flooded street
    sar_coords = [
        c
        for eid in (safe_edge_ids | {flood_edge_id})
        for c in edge_by_id[eid]["geometry"]["coordinates"]
    ]
    sar_cov = _poly_from_box(
        min(c[0] for c in sar_coords) - 0.003,
        min(c[1] for c in sar_coords) - 0.003,
        max(c[0] for c in sar_coords) + 0.003,
        max(c[1] for c in sar_coords) + 0.003,
    )

    # Tiny dry-looking pond for stale/mirror traps strictly away from all roads
    tiny_pool = _poly_from_box(
        min(all_lons) - 0.006,
        min(all_lats) - 0.006,
        min(all_lons) - 0.005,
        min(all_lats) - 0.005,
    )

    flood_p1_shape = shape(flood_p1)
    flood_p2_shape = shape(flood_p2)
    flood_p3_shape = shape(flood_p3)

    # Build TacticalEdgeDefinitions with ground-truth hazards matching real spatial intersections!
    edges_out: list[TacticalEdgeDefinition] = []
    for ed in raw_edges:
        eid = ed["id"]
        ln = line_by_id[eid]
        if eid in safe_edge_ids:
            haz = {1: "clear", 2: "clear", 3: "clear", 4: "clear"}
            narr = ""
        elif eid == flood_edge_id or ln.intersects(flood_p1_shape):
            haz = {1: "flooded", 2: "flooded", 3: "flooded", 4: "flooded"}
            narr = f"Floodwater submerged {ed['label']} (flagged by fresh SAR pass)!"
        elif eid == phase2_edge_id or ln.intersects(flood_p2_shape) or ln.intersects(flood_p3_shape):
            haz = {1: "clear", 2: "flooded", 3: "flooded", 4: "flooded"}
            narr = f"Rising flood crest overtopped {ed['label']} in Phase 2!"
        else:
            haz = {1: "clear", 2: "clear", 3: "clear", 4: "clear"}
            narr = ""

        edges_out.append(
            TacticalEdgeDefinition(
                id=eid,
                from_node=ed["from_node"],
                to_node=ed["to_node"],
                label=ed["label"],
                distance_km=float(ed["distance_km"]),
                travel_time_min=int(ed["travel_time_min"]),
                fuel_cost=int(ed["fuel_cost"]),
                geometry=ed["geometry"],
                hazard_by_phase=haz,  # type: ignore[arg-type]
                hazard_narrative=narr,
            )
        )

    nodes_out = [
        JunctionNode(
            id=n["id"],
            label=n["label"],
            role="origin" if n["id"] == origin_id else "destination" if n["id"] == dest_id else "junction",
            coordinates=n["coordinates"],
            elevation_note=basin["county"],
        )
        for n in raw_nodes
    ]

    # Generous yet tense time & fuel budget computed directly from the safe path!
    safe_time = sum(int(edge_by_id[eid]["travel_time_min"]) for eid in safe_edge_ids)
    safe_fuel = sum(int(edge_by_id[eid]["fuel_cost"]) for eid in safe_edge_ids)
    time_budget = max(28, safe_time + 14)
    starting_fuel = max(9, safe_fuel + 4)

    mission_time = "2026-04-20T12:00:00Z"
    flood_road_name = edge_by_id[flood_edge_id]["label"]
    flood_mid = line_by_id[flood_edge_id].interpolate(0.5, normalized=True)

    def _sar(eid: str, prod: str, obs: str, poly: dict[str, Any]) -> Evidence:
        return Evidence.model_validate(
            {
                "id": eid,
                "source": "synthetic_copernicus_ems",
                "product_id": prod,
                "observed_at": obs,
                "available_at": obs,
                "retrieved_at": mission_time,
                "kind": "flood_extent",
                "geometry": poly,
                "coverage": sar_cov,
                "attributes": {"sensor_name": "Synthetic Daily SAR", "evidence_role": "direct_spatial"},
                "provenance": {
                    "original_source": f"Daily SAR Pass ({basin['slug']} · {clean_seed})",
                    "publishing_organisation": "Daily Emergency Mapping Exercise",
                    "upstream_datasets": [prod],
                    "derived_from": [],
                    "measurement_method": "SAR flood mask over OSM road network",
                    "shared_dependencies": [],
                },
                "authentication": "unknown",
                "limitations": ["Synthetic daily hazard overlay on real OpenStreetMap (ODbL) road geometry."],
                "synthetic": True,
            }
        )

    ev_sar_1 = _sar(f"daily-{clean_seed}-sar-p1", f"DAILY_SAR_{clean_seed}_P1", "2026-04-20T10:30:00Z", flood_p1)
    ev_sar_2 = _sar(f"daily-{clean_seed}-sar-p2", f"DAILY_SAR_{clean_seed}_P2", "2026-04-20T12:10:00Z", flood_p2)
    ev_sar_3 = _sar(f"daily-{clean_seed}-sar-p3", f"DAILY_SAR_{clean_seed}_P3", "2026-04-20T12:20:00Z", flood_p3)

    ev_stale = Evidence.model_validate(
        {
            "id": f"daily-{clean_seed}-stale",
            "source": "synthetic_archive",
            "product_id": f"DAILY_OPT_48H_{clean_seed}",
            "observed_at": "2026-04-18T08:00:00Z",
            "available_at": "2026-04-18T11:00:00Z",
            "retrieved_at": mission_time,
            "kind": "flood_extent",
            "geometry": tiny_pool,
            "coverage": full_cov,
            "attributes": {"evidence_role": "direct_spatial"},
            "provenance": {
                "original_source": "Archive Optical Pass (48h prior)",
                "publishing_organisation": "Public GeoMirror",
                "upstream_datasets": [f"SYNTH_OPT_{clean_seed}_OLD"],
                "derived_from": [],
                "measurement_method": "Archived optical mask",
                "shared_dependencies": [],
            },
            "authentication": "unknown",
            "limitations": ["Archived optical baseline (>24h)."],
            "synthetic": True,
        }
    )

    dispatches: list[TacticalDispatchDefinition] = [
        TacticalDispatchDefinition(
            id="daily-sar",
            title=f"Daily SAR Flood Swath ({basin['name']})",
            sender="Daily Emergency Mapping Exercise",
            category="satellite_imagery",
            arrives_at_phase=1,
            reported_timestamp="2026-04-20T10:30:00Z",
            body=f"Direct SAR acquisition over {basin['name']} flagging active flooding near {flood_road_name}.",
            affected_edge_ids=[flood_edge_id],
            is_eip_evidence=True,
            evidence_record=ev_sar_1,
            phase_evidence_records={1: ev_sar_1, 2: ev_sar_2, 3: ev_sar_3, 4: ev_sar_3},
            valid_stamps=["accept"],
            canonical_stamp="accept",
            verification_explanation="Fresh (1.5h old) direct SAR acquisition.",
            is_critical_warning=True,
        ),
        TacticalDispatchDefinition(
            id="daily-stale-map",
            title="Regional Portal Flood Layer",
            sender="Public GeoMirror",
            category="satellite_imagery",
            arrives_at_phase=1,
            reported_timestamp="2026-04-18T08:00:00Z",
            body=f"Full-town optical map showing dry conditions across {flood_road_name}.",
            affected_edge_ids=[flood_edge_id],
            is_eip_evidence=True,
            evidence_record=ev_stale,
            valid_stamps=["flag_stale"],
            canonical_stamp="flag_stale",
            verification_explanation="Observed 52 hours before mission time (>24h EIP freshness window).",
        ),
    ]

    if trap_style == "correlated_pair":
        ev_mirror = Evidence.model_validate(
            {
                "id": f"daily-{clean_seed}-mirror",
                "source": "synthetic_mirror",
                "product_id": f"DAILY_MIRROR_{clean_seed}",
                "observed_at": "2026-04-18T08:00:00Z",
                "available_at": "2026-04-18T12:00:00Z",
                "retrieved_at": mission_time,
                "kind": "flood_extent",
                "geometry": tiny_pool,
                "coverage": full_cov,
                "attributes": {"evidence_role": "direct_spatial"},
                "provenance": {
                    "original_source": "Archive Optical Pass (48h prior)",
                    "publishing_organisation": "Partner Flood App",
                    "upstream_datasets": [f"SYNTH_OPT_{clean_seed}_OLD"],
                    "derived_from": [f"daily-{clean_seed}-stale"],
                    "measurement_method": "Re-hosted mirror",
                    "shared_dependencies": [f"SYNTH_OPT_{clean_seed}_OLD"],
                },
                "authentication": "unknown",
                "limitations": ["Derived mirror."],
                "synthetic": True,
            }
        )
        dispatches.append(
            TacticalDispatchDefinition(
                id="daily-trap",
                title="Partner Flood App 'Corroboration'",
                sender="Partner Flood App",
                category="satellite_imagery",
                arrives_at_phase=1,
                reported_timestamp="2026-04-18T08:00:00Z",
                body=f"Second commercial layer agreeing that {flood_road_name} looks clear.",
                affected_edge_ids=[flood_edge_id],
                is_eip_evidence=True,
                evidence_record=ev_mirror,
                valid_stamps=["flag_correlated", "flag_stale"],
                canonical_stamp="flag_correlated",
                verification_explanation="Correlated copy derived from the same stale 48h upstream dataset!",
            )
        )
    else:
        ev_tampered = Evidence.model_validate(
            {
                "id": f"daily-{clean_seed}-tampered",
                "source": "synthetic_untrusted_relay",
                "product_id": f"DAILY_SENSOR_BADSIG_{clean_seed}",
                "observed_at": "2026-04-20T11:45:00Z",
                "available_at": "2026-04-20T11:46:00Z",
                "retrieved_at": mission_time,
                "kind": "flood_extent",
                "geometry": tiny_pool,
                "coverage": full_cov,
                "attributes": {"signature_check": "HMAC_MISMATCH", "evidence_role": "direct_spatial"},
                "provenance": {
                    "original_source": "Unknown Automated Road Sensor",
                    "publishing_organisation": "Unauthenticated Relay",
                    "upstream_datasets": [],
                    "derived_from": [],
                    "measurement_method": "Automated polygon",
                    "shared_dependencies": [],
                },
                "authentication": "failed",
                "limitations": ["Origin authentication failed — run local Galileo OSNMA crypto audit."],
                "synthetic": True,
            }
        )
        dispatches.append(
            TacticalDispatchDefinition(
                id="daily-trap",
                title=f"GNSS Road Beacon: '{flood_road_name} Clear'",
                sender="Unauthenticated Relay claiming Galileo OSNMA",
                category="automated_sensor",
                arrives_at_phase=1,
                reported_timestamp="2026-04-20T11:45:00Z",
                body=f"Automated telemetry declaring {flood_road_name} clear (signature_check: HMAC_MISMATCH). Audit with local Galileo OSNMA!",
                affected_edge_ids=[flood_edge_id],
                is_eip_evidence=True,
                evidence_record=ev_tampered,
                valid_stamps=["flag_unverified"],
                canonical_stamp="flag_unverified",
                verification_explanation="Failed local 4-layer Galileo OSNMA verification (HMAC_MISMATCH) — tampered feed rejected.",
                osnma_check_mode="tampered",
            )
        )

    dispatches.append(
        TacticalDispatchDefinition(
            id="daily-social",
            title=f"Local Chat: '{flood_road_name} Open!'",
            sender="@town_driver (Unverified Social)",
            category="social_media",
            arrives_at_phase=1,
            reported_timestamp="2026-04-20T11:50:00Z",
            body=f"'Just heard {flood_road_name} is passable — skip the detour!' (No media or timestamped proof.)",
            affected_edge_ids=[flood_edge_id],
            is_eip_evidence=False,
            overlay_geometry={"type": "Point", "coordinates": [round(flood_mid.x, 5), round(flood_mid.y, 5)]},
            valid_stamps=["flag_unverified"],
            canonical_stamp="flag_unverified",
            verification_explanation="Unverified rumor without provenance.",
        )
    )
    dispatches.append(
        TacticalDispatchDefinition(
            id="daily-phase2-alert",
            title="URGENT: Phase 2 River Crest Alert",
            sender="Basin Flood Operations",
            category="official_notice",
            arrives_at_phase=2,
            reported_timestamp="2026-04-20T12:10:00Z",
            body=f"Floodwater expanding around {flood_road_name} — stick to SAR-verified corridors!",
            affected_edge_ids=[flood_edge_id],
            is_eip_evidence=False,
            overlay_geometry={"type": "Point", "coordinates": [round(flood_mid.x, 5), round(flood_mid.y, 5)]},
            valid_stamps=["accept"],
            canonical_stamp="accept",
            verification_explanation="Authoritative live storm update confirming Phase 2 crest.",
            is_critical_warning=True,
        )
    )

    return TacticalMissionDefinition(
        id=f"daily-{clean_seed}",
        code=f"DAILY · {clean_seed}",
        title=f"Daily Challenge — {basin['name']}",
        subtitle=f"{basin['county']} · Real OpenStreetMap streets (© OSM ODbL) · Seed {clean_seed}",
        mode="daily",
        mode_label="Daily Challenge",
        location_label=f"{basin['name']} (© OSM ODbL)",
        vehicle_name=vehicle_name,
        mission_time_utc=mission_time,
        daily_seed=clean_seed,
        time_budget_min=time_budget,
        starting_fuel=starting_fuel,
        starting_drones=2,
        briefing=(
            f"Daily seeded emergency across real OpenStreetMap streets in {basin['name']} ({basin['county']}). "
            "Synthetic hazard overlays and intel traps change every day — verify raw metadata and route safely!"
        ),
        lesson="Real road networks have deceptive shortcuts — always verify freshness, lineage, and cryptographic integrity before trusting reports.",
        origin_node_id=origin_id,
        destination_node_id=dest_id,
        nodes=nodes_out,
        edges=edges_out,
        dispatches=dispatches,
        phase_flood_polygons={1: flood_p1, 2: flood_p2, 3: flood_p3, 4: flood_p3},
    )
