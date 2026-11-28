"""Deterministic seeded Procedural Daily Challenge generator for CriticalLink.

Every UTC date (or custom seed string) generates a fresh, guaranteed-solvable 9-junction
synthetic flood puzzle with expanding storm phases, fog-of-war uncertainty, and spoiler-free
EIP evidence traps (stale imagery, correlated derivatives, failed-auth sensors, social rumors).
"""

from __future__ import annotations

import hashlib
import random
from datetime import datetime, timezone

from core.models import Evidence
from game.geometry_utils import smooth_road_line
from game.tactical_models import (
    JunctionNode,
    TacticalDispatchDefinition,
    TacticalEdgeDefinition,
    TacticalMissionDefinition,
)

_REGIONS = [
    ("Shannon Reach (Synthetic)", -8.12, 53.48, "West Depot", "East Relief Hub"),
    ("Erne Floodplain (Synthetic)", -7.65, 54.34, "South Logistics Yard", "North Aid Centre"),
    ("Suck Basin (Synthetic)", -8.28, 53.36, "Ballina Outpost", "Hillcrest Shelter"),
    ("Barrow Crossing (Synthetic)", -6.95, 52.84, "Milltown Staging", "Highfield Clinic"),
]

_VEHICLES = [
    "Cold-Chain Medical Van",
    "Emergency Supply Sprinter",
    "Mobile Triage Unit",
    "Civilian Relief Convoy",
]


def _poly(coords: list[list[float]]) -> dict:
    return {"type": "Polygon", "coordinates": [coords]}


def _line(coords: list[list[float]]) -> dict:
    seed = "|".join(f"{p[0]:.4f},{p[1]:.4f}" for p in coords)
    return smooth_road_line(coords, curve_seed=seed, subdivisions=4, wiggle=0.00055)


def _point(lon: float, lat: float) -> dict:
    return {"type": "Point", "coordinates": [lon, lat]}


def default_daily_seed() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d")


def generate_daily_mission(seed: str | None = None) -> TacticalMissionDefinition:
    """Deterministically build a fresh solvable Daily Challenge from a date or custom seed."""
    clean_seed = (seed or default_daily_seed()).strip() or default_daily_seed()
    digest = hashlib.sha256(f"criticallink-daily-v1:{clean_seed}".encode("utf-8")).hexdigest()
    rng = random.Random(int(digest[:16], 16))

    region_name, base_lon, base_lat, origin_label, dest_label = rng.choice(_REGIONS)
    vehicle_name = rng.choice(_VEHICLES)

    # Mirror north vs south safe corridor randomly so players can never memorize "always go north"!
    safe_corridor = rng.choice(["north", "south"])
    fog_is_clear = rng.choice([True, False])  # Fog-of-war corridor is genuinely uncertain!
    trap_style = rng.choice(["correlated_pair", "failed_auth_sensor"])

    # Build 9 jittered junctions with clean topology
    def j(dlon: float, dlat: float) -> list[float]:
        return [
            round(base_lon + dlon + rng.uniform(-0.002, 0.002), 4),
            round(base_lat + dlat + rng.uniform(-0.0015, 0.0015), 4),
        ]

    n_origin = JunctionNode(id="origin", label=origin_label, role="origin", coordinates=j(-0.044, 0.0))
    n_mid_w = JunctionNode(id="mid_w", label="River Bend Cross", coordinates=j(-0.022, 0.0))
    n_north_w = JunctionNode(id="north_w", label="North Spur", coordinates=j(-0.024, 0.020))
    n_north_c = JunctionNode(id="north_c", label="North Ridge", coordinates=j(0.002, 0.026))
    n_mid_c = JunctionNode(id="mid_c", label="Low Causeway", coordinates=j(0.000, 0.008 if safe_corridor == "south" else -0.008))
    n_south_w = JunctionNode(id="south_w", label="South Meadow", coordinates=j(-0.024, -0.020))
    n_south_c = JunctionNode(id="south_c", label="South Culvert", coordinates=j(0.002, -0.026))
    n_east_j = JunctionNode(id="east_j", label="East Junction", coordinates=j(0.026, 0.012 if safe_corridor == "north" else -0.012))
    n_dest = JunctionNode(id="dest", label=dest_label, role="destination", coordinates=j(0.044, 0.0))

    nodes = [n_origin, n_mid_w, n_north_w, n_north_c, n_mid_c, n_south_w, n_south_c, n_east_j, n_dest]
    c = {n.id: n.coordinates for n in nodes}

    # Valley floor floods immediately; causeway floods in Phase 2
    # Fog corridor is on the OPPOSITE side from safe_corridor
    north_safe = safe_corridor == "north"
    fog_hazard = "clear" if fog_is_clear else "washed_out"

    # Flood polygons centred on the river valley, shifting slightly toward the non-safe side
    shift = -0.003 if north_safe else 0.003
    flood_p1 = _poly([
        [round(base_lon - 0.018, 4), round(base_lat - 0.006 + shift, 4)],
        [round(base_lon + 0.018, 4), round(base_lat - 0.006 + shift, 4)],
        [round(base_lon + 0.018, 4), round(base_lat + 0.006 + shift, 4)],
        [round(base_lon - 0.018, 4), round(base_lat + 0.006 + shift, 4)],
        [round(base_lon - 0.018, 4), round(base_lat - 0.006 + shift, 4)],
    ])
    flood_p2 = _poly([
        [round(base_lon - 0.022, 4), round(base_lat - 0.012 + shift, 4)],
        [round(base_lon + 0.022, 4), round(base_lat - 0.012 + shift, 4)],
        [round(base_lon + 0.022, 4), round(base_lat + 0.012 + shift, 4)],
        [round(base_lon - 0.022, 4), round(base_lat + 0.012 + shift, 4)],
        [round(base_lon - 0.022, 4), round(base_lat - 0.012 + shift, 4)],
    ])
    flood_p3 = _poly([
        [round(base_lon - 0.026, 4), round(base_lat - 0.016 + shift, 4)],
        [round(base_lon + 0.026, 4), round(base_lat - 0.016 + shift, 4)],
        [round(base_lon + 0.026, 4), round(base_lat + 0.016 + shift, 4)],
        [round(base_lon - 0.026, 4), round(base_lat + 0.016 + shift, 4)],
        [round(base_lon - 0.026, 4), round(base_lat - 0.016 + shift, 4)],
    ])

    # Fresh SAR coverage encloses the safe side + valley floor, leaves the opposite side OUTSIDE_COVERAGE!
    if north_safe:
        sar_cov = _poly([
            [round(base_lon - 0.052, 4), round(base_lat - 0.012, 4)],
            [round(base_lon + 0.052, 4), round(base_lat - 0.012, 4)],
            [round(base_lon + 0.052, 4), round(base_lat + 0.036, 4)],
            [round(base_lon - 0.052, 4), round(base_lat + 0.036, 4)],
            [round(base_lon - 0.052, 4), round(base_lat - 0.012, 4)],
        ])
    else:
        sar_cov = _poly([
            [round(base_lon - 0.052, 4), round(base_lat - 0.036, 4)],
            [round(base_lon + 0.052, 4), round(base_lat - 0.036, 4)],
            [round(base_lon + 0.052, 4), round(base_lat + 0.012, 4)],
            [round(base_lon - 0.052, 4), round(base_lat + 0.012, 4)],
            [round(base_lon - 0.052, 4), round(base_lat - 0.036, 4)],
        ])

    full_cov = _poly([
        [round(base_lon - 0.055, 4), round(base_lat - 0.038, 4)],
        [round(base_lon + 0.055, 4), round(base_lat - 0.038, 4)],
        [round(base_lon + 0.055, 4), round(base_lat + 0.038, 4)],
        [round(base_lon - 0.055, 4), round(base_lat + 0.038, 4)],
        [round(base_lon - 0.055, 4), round(base_lat - 0.038, 4)],
    ])
    tiny_pool = _poly([
        [round(base_lon - 0.002, 4), round(base_lat + 0.001, 4)],
        [round(base_lon + 0.002, 4), round(base_lat + 0.001, 4)],
        [round(base_lon + 0.002, 4), round(base_lat + 0.003, 4)],
        [round(base_lon - 0.002, 4), round(base_lat + 0.003, 4)],
        [round(base_lon - 0.002, 4), round(base_lat + 0.001, 4)],
    ])

    def _edge(
        eid: str, a: str, b: str, label: str, dist: float, mins: int, fuel: int,
        haz: dict[int, str], narr: str = "",
    ) -> TacticalEdgeDefinition:
        return TacticalEdgeDefinition(
            id=eid, from_node=a, to_node=b, label=label,
            distance_km=dist, travel_time_min=mins, fuel_cost=fuel,
            geometry=_line([c[a], c[b]]),
            hazard_by_phase=haz,  # type: ignore[arg-type]
            hazard_narrative=narr,
        )

    clear_all = {1: "clear", 2: "clear", 3: "clear", 4: "clear"}
    flood_all = {1: "flooded", 2: "flooded", 3: "flooded", 4: "flooded"}
    flood_p2_plus = {1: "clear", 2: "flooded", 3: "flooded", 4: "flooded"}
    fog_map = {1: fog_hazard, 2: fog_hazard, 3: fog_hazard, 4: fog_hazard}

    edges = [
        _edge("d-e1", "origin", "mid_w", "Origin → River Bend", 2.2, 4, 1, clear_all),
        _edge("d-e2", "origin", "north_w", "Origin → North Spur", 3.0, 5, 2, clear_all),
        _edge("d-e3", "origin", "south_w", "Origin → South Meadow", 3.0, 5, 2, clear_all),
        _edge("d-valley", "mid_w", "dest", "Valley Direct Bridge", 5.2, 8, 2, flood_all, "Active river flooding submerged Valley Direct Bridge!"),
        _edge("d-causeway-1", "mid_w", "mid_c", "Bend → Low Causeway", 2.3, 4, 1, flood_p2_plus, "Rising floodwater overtopped Low Causeway in Phase 2!"),
        _edge("d-causeway-2", "mid_c", "east_j", "Causeway → East Junction", 2.6, 4, 1, flood_p2_plus, "Eastern causeway deck submerged by flood crest!"),
        _edge("d-mid-north", "mid_w", "north_w", "Bend → North Spur", 2.5, 5, 1, clear_all),
        _edge("d-mid-south", "mid_w", "south_w", "Bend → South Meadow", 2.5, 5, 1, clear_all),
        _edge(
            "d-north-leg", "north_w", "north_c", "North Spur → North Ridge", 3.3, 6, 2,
            clear_all if north_safe else fog_map,
            "" if north_safe or fog_is_clear else "Unmonitored North Ridge culvert washed out!",
        ),
        _edge(
            "d-north-exit", "north_c", "east_j" if north_safe else "dest",
            "North Ridge → East Exit", 3.2, 5, 2, clear_all,
        ),
        _edge(
            "d-south-leg", "south_w", "south_c", "South Meadow → South Culvert", 3.3, 6, 2,
            fog_map if north_safe else clear_all,
            "" if (not north_safe) or fog_is_clear else "Unmonitored South Culvert collapsed under runoff!",
        ),
        _edge(
            "d-south-exit", "south_c", "dest" if north_safe else "east_j",
            "South Culvert → East Exit", 3.2, 5, 2, clear_all,
        ),
        _edge("d-east-dest", "east_j", "dest", "East Junction → Destination", 2.2, 4, 1, clear_all),
    ]

    mission_time = "2026-04-20T12:00:00Z"

    def _sar(eid: str, prod: str, obs: str, poly: dict) -> Evidence:
        return Evidence.model_validate({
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
                "original_source": f"Daily SAR Pass ({clean_seed})",
                "publishing_organisation": "Daily Emergency Mapping Exercise",
                "upstream_datasets": [prod],
                "derived_from": [],
                "measurement_method": "SAR flood mask",
                "shared_dependencies": [],
            },
            "authentication": "unknown",
            "limitations": ["Synthetic daily puzzle SAR swath; opposite corridor outside footprint."],
            "synthetic": True,
        })

    ev_sar_1 = _sar(f"daily-{clean_seed}-sar-p1", f"DAILY_SAR_{clean_seed}_P1", "2026-04-20T10:30:00Z", flood_p1)
    ev_sar_2 = _sar(f"daily-{clean_seed}-sar-p2", f"DAILY_SAR_{clean_seed}_P2", "2026-04-20T12:10:00Z", flood_p2)
    ev_sar_3 = _sar(f"daily-{clean_seed}-sar-p3", f"DAILY_SAR_{clean_seed}_P3", "2026-04-20T12:20:00Z", flood_p3)

    ev_stale = Evidence.model_validate({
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
        "limitations": ["Archived optical baseline."],
        "synthetic": True,
    })

    dispatches: list[TacticalDispatchDefinition] = [
        TacticalDispatchDefinition(
            id="daily-sar",
            title="Daily SAR Flood Swath",
            sender="Daily Emergency Mapping Exercise",
            category="satellite_imagery",
            arrives_at_phase=1,
            reported_timestamp="2026-04-20T10:30:00Z",
            body="Direct SAR flood acquisition covering the valley floor and one upland ridge; opposite flank lies outside swath.",
            affected_edge_ids=["d-valley", "d-causeway-1", "d-north-leg", "d-south-leg"],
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
            body="Full-basin optical map showing dry conditions across Valley Direct Bridge.",
            affected_edge_ids=["d-valley"],
            is_eip_evidence=True,
            evidence_record=ev_stale,
            valid_stamps=["flag_stale"],
            canonical_stamp="flag_stale",
            verification_explanation="Observed 52 hours before mission time (>24h EIP freshness window).",
        ),
    ]

    if trap_style == "correlated_pair":
        ev_mirror = Evidence.model_validate({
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
        })
        dispatches.append(
            TacticalDispatchDefinition(
                id="daily-trap",
                title="Partner Flood App 'Corroboration'",
                sender="Partner Flood App",
                category="satellite_imagery",
                arrives_at_phase=1,
                reported_timestamp="2026-04-18T08:00:00Z",
                body="Second map layer agreeing that Valley Direct Bridge looks clear.",
                affected_edge_ids=["d-valley"],
                is_eip_evidence=True,
                evidence_record=ev_mirror,
                valid_stamps=["flag_correlated", "flag_stale"],
                canonical_stamp="flag_correlated",
                verification_explanation="Correlated copy derived from the same stale 48h upstream dataset!",
            )
        )
    else:
        ev_tampered = Evidence.model_validate({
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
            "limitations": ["Origin authentication failed."],
            "synthetic": True,
        })
        dispatches.append(
            TacticalDispatchDefinition(
                id="daily-trap",
                title="Automated Road-Clear Telemetry",
                sender="Unauthenticated Relay",
                category="automated_sensor",
                arrives_at_phase=1,
                reported_timestamp="2026-04-20T11:45:00Z",
                body="Automated feed declaring all river bridges clear (signature_check: HMAC_MISMATCH).",
                affected_edge_ids=["d-valley"],
                is_eip_evidence=True,
                evidence_record=ev_tampered,
                valid_stamps=["flag_unverified"],
                canonical_stamp="flag_unverified",
                verification_explanation="authentication='failed' (HMAC_MISMATCH) — must be flagged and rejected.",
            )
        )

    dispatches.append(
        TacticalDispatchDefinition(
            id="daily-social",
            title="Local Chat: 'Shortcut Looks Fine'",
            sender="@basin_driver (Unverified Social)",
            category="social_media",
            arrives_at_phase=1,
            reported_timestamp="2026-04-20T11:50:00Z",
            body="'Just heard Valley Direct Bridge is open — skip the detour!' (No media or timestamped proof.)",
            affected_edge_ids=["d-valley"],
            is_eip_evidence=False,
            overlay_geometry=_point(base_lon, base_lat),
            valid_stamps=["flag_unverified"],
            canonical_stamp="flag_unverified",
            verification_explanation="Unverified rumor without provenance.",
        )
    )
    dispatches.append(
        TacticalDispatchDefinition(
            id="daily-phase2-alert",
            title="URGENT: Phase 2 Crest Alert",
            sender="Basin Flood Operations",
            category="official_notice",
            arrives_at_phase=2,
            reported_timestamp="2026-04-20T12:10:00Z",
            body="Water crest has overtopped Low Causeway! Stay on elevated corridors.",
            affected_edge_ids=["d-causeway-1", "d-causeway-2"],
            is_eip_evidence=False,
            overlay_geometry=_point(c["mid_c"][0], c["mid_c"][1]),
            valid_stamps=["accept"],
            canonical_stamp="accept",
            verification_explanation="Authoritative live storm update confirming Phase 2 surge.",
            is_critical_warning=True,
        )
    )

    return TacticalMissionDefinition(
        id=f"daily-{clean_seed}",
        code=f"DAILY · {clean_seed}",
        title="Daily Routing Challenge",
        subtitle=f"{region_name} · Seed {clean_seed}",
        mode="daily",
        mode_label="Daily Challenge",
        location_label=region_name,
        vehicle_name=vehicle_name,
        mission_time_utc=mission_time,
        daily_seed=clean_seed,
        time_budget_min=32,
        starting_fuel=10,
        starting_drones=2,
        briefing=(
            f"Daily seeded emergency across {region_name}. Safe corridors, fog-of-war washouts, "
            "and intel traps change every day — verify raw metadata and fly your Scout Drone!"
        ),
        lesson="Every emergency has different coverage gaps and misleading reports — rely on fresh verified evidence, not habits.",
        origin_node_id="origin",
        destination_node_id="dest",
        nodes=nodes,
        edges=edges,
        dispatches=dispatches,
        phase_flood_polygons={1: flood_p1, 2: flood_p2, 3: flood_p3, 4: flood_p3},
    )
