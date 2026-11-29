"""Three multi-leg dynamic CriticalLink tactical missions with expanding floods and raw intel traps."""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path

from core.models import Evidence
from game.daily_generator import default_daily_seed, generate_daily_mission
from game.geometry_utils import smooth_road_line
from game.tactical_models import (
    DistressCallDefinition,
    EvacGroupDefinition,
    JunctionNode,
    ShelterDefinition,
    TacticalDispatchDefinition,
    TacticalEdgeDefinition,
    TacticalMissionDefinition,
    TacticalMissionSummary,
    UnitDefinition,
)


def _poly(coords: list[list[float]]) -> dict:
    return {"type": "Polygon", "coordinates": [coords]}


def _line(coords: list[list[float]]) -> dict:
    seed = "|".join(f"{p[0]:.4f},{p[1]:.4f}" for p in coords)
    return smooth_road_line(coords, curve_seed=seed, subdivisions=4, wiggle=0.00055)


def _point(lon: float, lat: float) -> dict:
    return {"type": "Point", "coordinates": [lon, lat]}


def _build_tactical_mission_001() -> TacticalMissionDefinition:
    """MISSION 001: The Last Delivery (Lifeline) — Glenbawn Valley 8-junction network."""
    mission_time = "2026-04-15T10:00:00Z"

    # Expanding flood polygons as storm progresses from Phase 1 -> 2 -> 3 -> 4
    flood_p1 = _poly(
        [
            [-8.133, 53.488],
            [-8.101, 53.488],
            [-8.101, 53.497],
            [-8.133, 53.497],
            [-8.133, 53.488],
        ]
    )
    flood_p2 = _poly(
        [
            [-8.138, 53.483],
            [-8.094, 53.483],
            [-8.094, 53.504],
            [-8.138, 53.504],
            [-8.138, 53.483],
        ]
    )
    flood_p3 = _poly(
        [
            [-8.143, 53.476],
            [-8.086, 53.476],
            [-8.086, 53.511],
            [-8.143, 53.511],
            [-8.143, 53.476],
        ]
    )
    flood_p4 = _poly(
        [
            [-8.148, 53.471],
            [-8.082, 53.471],
            [-8.082, 53.516],
            [-8.148, 53.516],
            [-8.148, 53.471],
        ]
    )

    # Fresh SAR swath covers central & northern valley, leaves southern culvert road OUTSIDE coverage
    sar_cov = _poly(
        [
            [-8.165, 53.484],
            [-8.065, 53.484],
            [-8.065, 53.530],
            [-8.165, 53.530],
            [-8.165, 53.484],
        ]
    )

    full_cov = _poly(
        [
            [-8.170, 53.462],
            [-8.060, 53.462],
            [-8.060, 53.532],
            [-8.170, 53.532],
            [-8.170, 53.462],
        ]
    )
    stale_pond = _poly(
        [
            [-8.120, 53.493],
            [-8.114, 53.493],
            [-8.114, 53.496],
            [-8.120, 53.496],
            [-8.120, 53.493],
        ]
    )

    def _sar_ev(ev_id: str, prod: str, obs: str, avail: str, poly: dict) -> Evidence:
        return Evidence.model_validate(
            {
                "id": ev_id,
                "source": "synthetic_copernicus_ems",
                "product_id": prod,
                "observed_at": obs,
                "available_at": avail,
                "retrieved_at": "2026-04-15T09:50:00Z",
                "kind": "flood_extent",
                "geometry": poly,
                "coverage": sar_cov,
                "attributes": {"sensor_name": "Synthetic SAR-X", "evidence_role": "direct_spatial"},
                "provenance": {
                    "original_source": "Synthetic SAR-X",
                    "publishing_organisation": "Copernicus-Style Exercise Mapping Cell",
                    "upstream_datasets": [prod],
                    "derived_from": [],
                    "measurement_method": "X-band SAR flood mask",
                    "shared_dependencies": [],
                },
                "authentication": "unknown",
                "limitations": ["Synthetic exercise SAR swath; southern lane lies outside footprint."],
                "synthetic": True,
            }
        )

    ev_sar_p1 = _sar_ev("tac-m1-sar-p1", "SYNTH_SAR_0800Z", "2026-04-15T08:00:00Z", "2026-04-15T09:10:00Z", flood_p1)
    ev_sar_p2 = _sar_ev("tac-m1-sar-p2", "SYNTH_SAR_1010Z", "2026-04-15T10:10:00Z", "2026-04-15T10:12:00Z", flood_p2)
    ev_sar_p3 = _sar_ev("tac-m1-sar-p3", "SYNTH_SAR_1020Z", "2026-04-15T10:20:00Z", "2026-04-15T10:22:00Z", flood_p3)
    ev_sar_p4 = _sar_ev("tac-m1-sar-p4", "SYNTH_SAR_1030Z", "2026-04-15T10:30:00Z", "2026-04-15T10:32:00Z", flood_p4)

    ev_stale = Evidence.model_validate(
        {
            "id": "tac-m1-stale-optical",
            "source": "synthetic_optical_archive",
            "product_id": "SYNTH_OPT_ARCHIVE_13APR",
            "observed_at": "2026-04-13T04:00:00Z",
            "available_at": "2026-04-13T07:00:00Z",
            "retrieved_at": "2026-04-15T09:00:00Z",
            "kind": "flood_extent",
            "geometry": stale_pond,
            "coverage": full_cov,
            "attributes": {"sensor_name": "Optical Multi-Spectral", "evidence_role": "direct_spatial"},
            "provenance": {
                "original_source": "Synthetic Optical Satellite",
                "publishing_organisation": "Regional GeoPortal Mirror",
                "upstream_datasets": ["SYNTH_OPT_20260413_0400"],
                "derived_from": [],
                "measurement_method": "Optical water index",
                "shared_dependencies": [],
            },
            "authentication": "unknown",
            "limitations": ["Synthetic archived optical pass."],
            "synthetic": True,
        }
    )

    ev_gauge = Evidence.model_validate(
        {
            "id": "tac-m1-south-gauge",
            "source": "synthetic_hydrometric_network",
            "product_id": "SYNTH_GAUGE_CULVERT_04",
            "observed_at": "2026-04-15T09:30:00Z",
            "available_at": "2026-04-15T09:35:00Z",
            "retrieved_at": "2026-04-15T09:40:00Z",
            "kind": "hydrometric_water_level",
            "geometry": _point(-8.118, 53.471),
            "coverage": None,
            "attributes": {
                "stage_maod": 71.4,
                "historical_p95_maod": 68.5,
                "above_historical_p95": True,
                "evidence_role": "indirect_contextual",
            },
            "provenance": {
                "original_source": "Culvert Stage Logger #04",
                "publishing_organisation": "Synthetic River Watch",
                "upstream_datasets": ["SYNTH_GAUGE_04_20260415"],
                "derived_from": [],
                "measurement_method": "In-situ pressure transducer",
                "shared_dependencies": [],
            },
            "authentication": "unknown",
            "limitations": ["Indirect hydrometric reading only."],
            "synthetic": True,
        }
    )

    nodes = [
        JunctionNode(id="depot", label="West Medical Depot", role="origin", coordinates=[-8.158, 53.492], elevation_note="High bank"),
        JunctionNode(id="mill_cross", label="Mill Crossroads", coordinates=[-8.138, 53.492], elevation_note="Valley entry"),
        JunctionNode(id="north_spur", label="North Spur", coordinates=[-8.142, 53.512], elevation_note="Upland climb"),
        JunctionNode(id="south_ford", label="South Farm Gate", coordinates=[-8.139, 53.474], elevation_note="Low farmland"),
        JunctionNode(id="ridge_pass", label="High Ridge Pass", coordinates=[-8.112, 53.522], elevation_note="High ridge (+42m)"),
        JunctionNode(id="mid_causeway", label="Mid-Valley Causeway", coordinates=[-8.114, 53.503], elevation_note="Embankment (+4m)"),
        JunctionNode(id="culvert_bend", label="Culvert Bend", coordinates=[-8.112, 53.469], elevation_note="Low culvert"),
        JunctionNode(id="east_junction", label="East Approach", coordinates=[-8.086, 53.506], elevation_note="East bank"),
        JunctionNode(id="relief", label="East Relief Centre", role="destination", coordinates=[-8.072, 53.492], elevation_note="Shelter ground"),
    ]

    edges = [
        # From Depot
        TacticalEdgeDefinition(
            id="e-depot-mill", from_node="depot", to_node="mill_cross",
            label="Depot → Mill Crossroads", distance_km=2.1, travel_time_min=4, fuel_cost=1,
            geometry=_line([[-8.158, 53.492], [-8.138, 53.492]]),
            hazard_by_phase={1: "clear", 2: "clear", 3: "clear", 4: "clear"},
        ),
        TacticalEdgeDefinition(
            id="e-depot-north", from_node="depot", to_node="north_spur",
            label="Depot → North Spur", distance_km=3.2, travel_time_min=6, fuel_cost=2,
            geometry=_line([[-8.158, 53.492], [-8.150, 53.504], [-8.142, 53.512]]),
            hazard_by_phase={1: "clear", 2: "clear", 3: "clear", 4: "clear"},
        ),
        TacticalEdgeDefinition(
            id="e-depot-south", from_node="depot", to_node="south_ford",
            label="Depot → South Farm Gate", distance_km=2.8, travel_time_min=5, fuel_cost=1,
            geometry=_line([[-8.158, 53.492], [-8.149, 53.481], [-8.139, 53.474]]),
            hazard_by_phase={1: "clear", 2: "clear", 3: "clear", 4: "clear"},
        ),
        # Valley Floor (flooded from Phase 1!)
        TacticalEdgeDefinition(
            id="e-mill-relief", from_node="mill_cross", to_node="relief",
            label="Valley Bridge Direct", distance_km=5.4, travel_time_min=8, fuel_cost=2,
            geometry=_line([[-8.138, 53.492], [-8.116, 53.492], [-8.095, 53.492], [-8.072, 53.492]]),
            hazard_by_phase={1: "flooded", 2: "flooded", 3: "flooded", 4: "flooded"},
            hazard_narrative="Valley Bridge is submerged under 0.7 m of fast floodwater!",
        ),
        # Mid-Valley Causeway — SAFE in Phase 1, FLOODS in Phase 2+ as storm crests!
        TacticalEdgeDefinition(
            id="e-mill-causeway", from_node="mill_cross", to_node="mid_causeway",
            label="Mill → Mid-Valley Causeway", distance_km=2.4, travel_time_min=4, fuel_cost=1,
            geometry=_line([[-8.138, 53.492], [-8.126, 53.500], [-8.114, 53.503]]),
            hazard_by_phase={1: "clear", 2: "flooded", 3: "flooded", 4: "flooded"},
            hazard_narrative="Rising water overtopped Mid-Valley Causeway in Phase 2!",
        ),
        TacticalEdgeDefinition(
            id="e-causeway-east", from_node="mid_causeway", to_node="east_junction",
            label="Causeway → East Approach", distance_km=2.5, travel_time_min=4, fuel_cost=1,
            geometry=_line([[-8.114, 53.503], [-8.100, 53.505], [-8.086, 53.506]]),
            hazard_by_phase={1: "clear", 2: "flooded", 3: "flooded", 4: "flooded"},
            hazard_narrative="Floodwater surged across the eastern causeway deck!",
        ),
        # Escape link from Mill up to North Spur
        TacticalEdgeDefinition(
            id="e-mill-north", from_node="mill_cross", to_node="north_spur",
            label="Mill → North Spur Climb", distance_km=2.6, travel_time_min=5, fuel_cost=2,
            geometry=_line([[-8.138, 53.492], [-8.141, 53.503], [-8.142, 53.512]]),
            hazard_by_phase={1: "clear", 2: "clear", 3: "clear", 4: "clear"},
        ),
        # High Ridge Bypass (stays clear all phases!)
        TacticalEdgeDefinition(
            id="e-north-ridge", from_node="north_spur", to_node="ridge_pass",
            label="North Spur → High Ridge Pass", distance_km=3.4, travel_time_min=6, fuel_cost=2,
            geometry=_line([[-8.142, 53.512], [-8.127, 53.520], [-8.112, 53.522]]),
            hazard_by_phase={1: "clear", 2: "clear", 3: "clear", 4: "clear"},
        ),
        TacticalEdgeDefinition(
            id="e-ridge-east", from_node="ridge_pass", to_node="east_junction",
            label="High Ridge → East Approach", distance_km=3.3, travel_time_min=6, fuel_cost=2,
            geometry=_line([[-8.112, 53.522], [-8.097, 53.516], [-8.086, 53.506]]),
            hazard_by_phase={1: "clear", 2: "clear", 3: "clear", 4: "clear"},
        ),
        TacticalEdgeDefinition(
            id="e-east-relief", from_node="east_junction", to_node="relief",
            label="East Approach → Relief Centre", distance_km=2.2, travel_time_min=4, fuel_cost=1,
            geometry=_line([[-8.086, 53.506], [-8.078, 53.499], [-8.072, 53.492]]),
            hazard_by_phase={1: "clear", 2: "clear", 3: "clear", 4: "clear"},
        ),
        # Southern Culvert Route (outside SAR coverage! Washed out from Phase 1)
        TacticalEdgeDefinition(
            id="e-south-culvert", from_node="south_ford", to_node="culvert_bend",
            label="South Lane → Culvert Bend", distance_km=2.7, travel_time_min=5, fuel_cost=1,
            geometry=_line([[-8.139, 53.474], [-8.126, 53.470], [-8.112, 53.469]]),
            hazard_by_phase={1: "washed_out", 2: "washed_out", 3: "washed_out", 4: "washed_out"},
            hazard_narrative="Unmonitored southern culvert collapsed under high runoff!",
        ),
        TacticalEdgeDefinition(
            id="e-culvert-relief", from_node="culvert_bend", to_node="relief",
            label="Culvert Bend → Relief Centre", distance_km=4.1, travel_time_min=7, fuel_cost=2,
            geometry=_line([[-8.112, 53.469], [-8.091, 53.477], [-8.072, 53.492]]),
            hazard_by_phase={1: "clear", 2: "flooded", 3: "flooded", 4: "flooded"},
            hazard_narrative="South-east access lane flooded as the basin widened!",
        ),
    ]

    dispatches = [
        TacticalDispatchDefinition(
            id="d-m1-recent-sar",
            title="SAR-X Flood Delineation Swath",
            sender="Copernicus-Style Exercise Mapping Cell",
            category="satellite_imagery",
            arrives_at_phase=1,
            reported_timestamp="2026-04-15T08:00:00Z",
            body=(
                "Direct X-band SAR flood mask acquired 2 hours prior to dispatch. Swath covers "
                "central and northern Glenbawn valley; southern agricultural lane is outside swath."
            ),
            affected_edge_ids=["e-mill-relief", "e-mill-causeway", "e-north-ridge", "e-south-culvert"],
            is_eip_evidence=True,
            evidence_record=ev_sar_p1,
            phase_evidence_records={1: ev_sar_p1, 2: ev_sar_p2, 3: ev_sar_p3, 4: ev_sar_p4},
            valid_stamps=["accept"],
            canonical_stamp="accept",
            verification_explanation="Fresh (<24h) direct SAR observation — valid primary evidence for EIP.",
            is_critical_warning=True,
        ),
        TacticalDispatchDefinition(
            id="d-m1-optical-archive",
            title="GeoPortal 'Latest' Flood Overview Map",
            sender="Regional GeoPortal Mirror",
            category="satellite_imagery",
            arrives_at_phase=1,
            reported_timestamp="2026-04-13T04:00:00Z",
            body=(
                "Full-valley optical water layer hosted on the public portal showing minimal water "
                "across all roads including Valley Bridge and South Culvert Lane."
            ),
            affected_edge_ids=["e-mill-relief", "e-south-culvert"],
            is_eip_evidence=True,
            evidence_record=ev_stale,
            valid_stamps=["flag_stale"],
            canonical_stamp="flag_stale",
            verification_explanation="Observed 2026-04-13T04:00Z — 54 hours old (>24h EIP freshness policy).",
        ),
        TacticalDispatchDefinition(
            id="d-m1-social-bridge",
            title="Community Chat: 'Valley Bridge Clear!'",
            sender="@glenbawn_commuter (Unverified Social Post)",
            category="social_media",
            arrives_at_phase=1,
            reported_timestamp="2026-04-15T09:42:00Z",
            body=(
                "'Just saw a photo of trucks rolling straight over Valley Bridge — shortest road is "
                "wide open, don't waste time on the hills!' (No EXIF timestamp or geolocation attached.)"
            ),
            affected_edge_ids=["e-mill-relief"],
            is_eip_evidence=False,
            overlay_geometry=_point(-8.116, 53.492),
            valid_stamps=["flag_unverified"],
            canonical_stamp="flag_unverified",
            verification_explanation="Unverified social repost without provenance — contradicts fresh SAR.",
        ),
        TacticalDispatchDefinition(
            id="d-m1-south-gauge",
            title="Culvert Stage Logger #04 Telemetry",
            sender="Synthetic River Watch Network",
            category="hydrometric_gauge",
            arrives_at_phase=1,
            reported_timestamp="2026-04-15T09:30:00Z",
            body=(
                "In-situ stage reading 71.4 mAOD at South Culvert (historical 95th percentile: 68.5 mAOD). "
                "Indirect regional hydrology sensor located 200 m south of Culvert Bend."
            ),
            affected_edge_ids=["e-south-culvert"],
            is_eip_evidence=True,
            evidence_record=ev_gauge,
            valid_stamps=["accept"],
            canonical_stamp="accept",
            verification_explanation="Fresh independent in-situ gauge — valid indirect contextual warning.",
            is_critical_warning=True,
        ),
        # Mid-mission dynamic dispatch!
        TacticalDispatchDefinition(
            id="d-m1-surge-update",
            title="URGENT: Phase 2 SAR Rapid Re-Tasking",
            sender="Emergency Flood Watch Cell",
            category="official_notice",
            arrives_at_phase=2,
            reported_timestamp="2026-04-15T10:10:00Z",
            body=(
                "Flood crest accelerating faster than forecast! Mid-Valley Causeway embankment is now "
                "taking overtopping water. Only High Ridge Pass remains above projected surge line."
            ),
            affected_edge_ids=["e-mill-causeway", "e-causeway-east"],
            is_eip_evidence=False,
            overlay_geometry=_point(-8.114, 53.503),
            valid_stamps=["accept"],
            canonical_stamp="accept",
            verification_explanation="Authoritative live surge update explaining Phase 2 flood expansion.",
            is_critical_warning=True,
        ),
    ]

    return TacticalMissionDefinition(
        id="mission-001",
        code="MISSION 001",
        title="The Last Delivery",
        subtitle="Lifeline · Rising Valley Flood",
        mode="lifeline",
        mode_label="Lifeline",
        location_label="Glenbawn Valley (Synthetic)",
        vehicle_name="Cold-Chain Medical Van",
        mission_time_utc=mission_time,
        time_budget_min=32,
        starting_fuel=10,
        starting_drones=2,
        briefing=(
            "Deliver emergency insulin from West Medical Depot to East Relief Centre before the "
            "32-minute cold-chain window expires. Verify incoming intel carefully, watch the rising "
            "flood, and deploy your Scout Drone before gambling on uncovered roads."
        ),
        lesson="Inspect raw timestamps and coverage footprints before trusting maps — and never gamble on unmonitored roads when water is cresting.",
        origin_node_id="depot",
        destination_node_id="relief",
        nodes=nodes,
        edges=edges,
        dispatches=dispatches,
        phase_flood_polygons={1: flood_p1, 2: flood_p2, 3: flood_p3, 4: flood_p4},
    )


def _build_tactical_mission_002() -> TacticalMissionDefinition:
    """MISSION 002: Fog of Reports (Investigator) — Correlated derived maps + structural closure."""
    mission_time = "2026-04-16T14:00:00Z"

    full_cov = _poly(
        [
            [-8.260, 53.395],
            [-8.140, 53.395],
            [-8.140, 53.465],
            [-8.260, 53.465],
            [-8.260, 53.395],
        ]
    )
    east_p1 = _poly([[-8.188, 53.420], [-8.164, 53.420], [-8.164, 53.440], [-8.188, 53.440], [-8.188, 53.420]])
    east_p2 = _poly([[-8.192, 53.414], [-8.160, 53.414], [-8.160, 53.446], [-8.192, 53.446], [-8.192, 53.414]])
    east_p3 = _poly([[-8.196, 53.410], [-8.156, 53.410], [-8.156, 53.452], [-8.196, 53.452], [-8.196, 53.410]])
    stale_pool = _poly([[-8.203, 53.428], [-8.198, 53.428], [-8.198, 53.432], [-8.203, 53.432], [-8.203, 53.428]])

    ev_vendor_a = Evidence.model_validate(
        {
            "id": "tac-m2-vendor-a",
            "source": "synthetic_vendor_a",
            "product_id": "SYNTH_S1_VENDOR_A",
            "observed_at": "2026-04-15T02:00:00Z",
            "available_at": "2026-04-15T05:00:00Z",
            "retrieved_at": "2026-04-16T13:00:00Z",
            "kind": "flood_extent",
            "geometry": stale_pool,
            "coverage": full_cov,
            "attributes": {"evidence_role": "direct_spatial"},
            "provenance": {
                "original_source": "Sentinel-1A Pass 2026-04-15",
                "publishing_organisation": "Vendor Alpha Flood Map",
                "upstream_datasets": ["SYNTH_S1A_IW_20260415_0200"],
                "derived_from": [],
                "measurement_method": "Derived SAR flood mask",
                "shared_dependencies": ["SYNTH_S1A_IW_20260415_0200"],
            },
            "authentication": "unknown",
            "limitations": ["Synthetic commercial map."],
            "synthetic": True,
        }
    )

    ev_vendor_b = Evidence.model_validate(
        {
            "id": "tac-m2-vendor-b",
            "source": "synthetic_vendor_b",
            "product_id": "SYNTH_S1_VENDOR_B",
            "observed_at": "2026-04-15T02:00:00Z",
            "available_at": "2026-04-15T06:30:00Z",
            "retrieved_at": "2026-04-16T13:05:00Z",
            "kind": "flood_extent",
            "geometry": stale_pool,
            "coverage": full_cov,
            "attributes": {"evidence_role": "direct_spatial"},
            "provenance": {
                "original_source": "Sentinel-1A Pass 2026-04-15",
                "publishing_organisation": "Vendor Beta Portal",
                "upstream_datasets": ["SYNTH_S1A_IW_20260415_0200"],
                "derived_from": ["tac-m2-vendor-a"],
                "measurement_method": "Re-packaged SAR mask",
                "shared_dependencies": ["SYNTH_S1A_IW_20260415_0200"],
            },
            "authentication": "unknown",
            "limitations": ["Synthetic commercial mirror."],
            "synthetic": True,
        }
    )

    def _csg(ev_id: str, poly: dict) -> Evidence:
        return Evidence.model_validate(
            {
                "id": ev_id,
                "source": "synthetic_copernicus_ems",
                "product_id": "SYNTH_CSG_1300Z",
                "observed_at": "2026-04-16T13:00:00Z",
                "available_at": "2026-04-16T13:30:00Z",
                "retrieved_at": "2026-04-16T13:45:00Z",
                "kind": "flood_extent",
                "geometry": poly,
                "coverage": full_cov,
                "attributes": {"evidence_role": "direct_spatial"},
                "provenance": {
                    "original_source": "COSMO-SkyMed Pass 13:00Z",
                    "publishing_organisation": "Rapid Mapping Exercise Cell",
                    "upstream_datasets": ["SYNTH_CSG_20260416_1300"],
                    "derived_from": [],
                    "measurement_method": "High-res X-band SAR",
                    "shared_dependencies": [],
                },
                "authentication": "unknown",
                "limitations": ["Does not detect structural non-flood bridge closures."],
                "synthetic": True,
            }
        )

    ev_csg_p1 = _csg("tac-m2-csg-p1", east_p1)
    ev_csg_p2 = _csg("tac-m2-csg-p2", east_p2)
    ev_csg_p3 = _csg("tac-m2-csg-p3", east_p3)

    nodes = [
        JunctionNode(id="yard", label="South Works Yard", role="origin", coordinates=[-8.200, 53.404]),
        JunctionNode(id="town_south", label="Carrickford South", coordinates=[-8.200, 53.420]),
        JunctionNode(id="town_north", label="Carrickford North", coordinates=[-8.200, 53.442]),
        JunctionNode(id="east_gate", label="East Fen Gate", coordinates=[-8.174, 53.418]),
        JunctionNode(id="east_dyke", label="East Causeway", coordinates=[-8.172, 53.440]),
        JunctionNode(id="west_hill", label="West Hill Cross", coordinates=[-8.234, 53.420]),
        JunctionNode(id="upland_fork", label="Upland Crest", coordinates=[-8.236, 53.444]),
        JunctionNode(id="substation", label="North Substation", role="destination", coordinates=[-8.200, 53.458]),
    ]

    edges = [
        TacticalEdgeDefinition(
            id="m2-yard-town", from_node="yard", to_node="town_south",
            label="Yard → Carrickford South", distance_km=2.0, travel_time_min=4, fuel_cost=1,
            geometry=_line([[-8.200, 53.404], [-8.200, 53.420]]),
            hazard_by_phase={1: "clear", 2: "clear", 3: "clear", 4: "clear"},
        ),
        TacticalEdgeDefinition(
            id="m2-yard-east", from_node="yard", to_node="east_gate",
            label="Yard → East Fen Gate", distance_km=2.8, travel_time_min=5, fuel_cost=1,
            geometry=_line([[-8.200, 53.404], [-8.186, 53.411], [-8.174, 53.418]]),
            hazard_by_phase={1: "clear", 2: "flooded", 3: "flooded", 4: "flooded"},
            hazard_narrative="East Fen approaches flooded as basin water expanded!",
        ),
        TacticalEdgeDefinition(
            id="m2-yard-west", from_node="yard", to_node="west_hill",
            label="Yard → West Hill Cross", distance_km=3.4, travel_time_min=6, fuel_cost=2,
            geometry=_line([[-8.200, 53.404], [-8.219, 53.411], [-8.234, 53.420]]),
            hazard_by_phase={1: "clear", 2: "clear", 3: "clear", 4: "clear"},
        ),
        # Stone Bridge — Structurally closed despite looking dry on SAR!
        TacticalEdgeDefinition(
            id="m2-stone-bridge", from_node="town_south", to_node="town_north",
            label="Town Stone Bridge", distance_km=2.5, travel_time_min=4, fuel_cost=1,
            geometry=_line([[-8.200, 53.420], [-8.200, 53.431], [-8.200, 53.442]]),
            hazard_by_phase={1: "closed_bridge", 2: "closed_bridge", 3: "closed_bridge", 4: "closed_bridge"},
            hazard_narrative="County Council barricades block Town Stone Bridge (pier scour closure)!",
        ),
        TacticalEdgeDefinition(
            id="m2-town-west", from_node="town_south", to_node="west_hill",
            label="Carrickford → West Hill", distance_km=2.9, travel_time_min=5, fuel_cost=2,
            geometry=_line([[-8.200, 53.420], [-8.217, 53.420], [-8.234, 53.420]]),
            hazard_by_phase={1: "clear", 2: "clear", 3: "clear", 4: "clear"},
        ),
        # East Causeway — Flooded!
        TacticalEdgeDefinition(
            id="m2-east-causeway", from_node="east_gate", to_node="east_dyke",
            label="East Causeway Lowland", distance_km=2.6, travel_time_min=5, fuel_cost=1,
            geometry=_line([[-8.174, 53.418], [-8.173, 53.429], [-8.172, 53.440]]),
            hazard_by_phase={1: "flooded", 2: "flooded", 3: "flooded", 4: "flooded"},
            hazard_narrative="East Causeway is under active floodwater!",
        ),
        TacticalEdgeDefinition(
            id="m2-east-sub", from_node="east_dyke", to_node="substation",
            label="East Dyke → Substation", distance_km=3.0, travel_time_min=5, fuel_cost=1,
            geometry=_line([[-8.172, 53.440], [-8.184, 53.450], [-8.200, 53.458]]),
            hazard_by_phase={1: "clear", 2: "clear", 3: "flooded", 4: "flooded"},
            hazard_narrative="Flood crest reached the East Dyke exit!",
        ),
        # West Upland Link — Clear all phases
        TacticalEdgeDefinition(
            id="m2-west-upland", from_node="west_hill", to_node="upland_fork",
            label="West Hill → Upland Crest", distance_km=3.1, travel_time_min=6, fuel_cost=2,
            geometry=_line([[-8.234, 53.420], [-8.240, 53.432], [-8.236, 53.444]]),
            hazard_by_phase={1: "clear", 2: "clear", 3: "clear", 4: "clear"},
        ),
        TacticalEdgeDefinition(
            id="m2-upland-sub", from_node="upland_fork", to_node="substation",
            label="Upland Crest → Substation", distance_km=3.2, travel_time_min=6, fuel_cost=2,
            geometry=_line([[-8.236, 53.444], [-8.220, 53.453], [-8.200, 53.458]]),
            hazard_by_phase={1: "clear", 2: "clear", 3: "clear", 4: "clear"},
        ),
        TacticalEdgeDefinition(
            id="m2-town-north-sub", from_node="town_north", to_node="substation",
            label="Carrickford North → Substation", distance_km=2.0, travel_time_min=4, fuel_cost=1,
            geometry=_line([[-8.200, 53.442], [-8.200, 53.458]]),
            hazard_by_phase={1: "clear", 2: "clear", 3: "clear", 4: "clear"},
        ),
    ]

    dispatches = [
        TacticalDispatchDefinition(
            id="d-m2-vendor-a",
            title="Vendor Alpha Commercial Flood Map",
            sender="Vendor Alpha Analytics",
            category="satellite_imagery",
            arrives_at_phase=1,
            reported_timestamp="2026-04-15T02:00:00Z",
            body="Commercial flood layer indicating East Causeway and central approaches appear clear.",
            affected_edge_ids=["m2-east-causeway"],
            is_eip_evidence=True,
            evidence_record=ev_vendor_a,
            valid_stamps=["flag_stale", "flag_correlated"],
            canonical_stamp="flag_stale",
            verification_explanation="Observed 36 hours prior (2026-04-15T02:00Z > 24h window) and upstream of Vendor Beta.",
        ),
        TacticalDispatchDefinition(
            id="d-m2-vendor-b",
            title="Vendor Beta 'Independent' Flood Portal",
            sender="Vendor Beta Portal",
            category="satellite_imagery",
            arrives_at_phase=1,
            reported_timestamp="2026-04-15T02:00:00Z",
            body="Second commercial portal reporting dry pavement along East Causeway.",
            affected_edge_ids=["m2-east-causeway"],
            is_eip_evidence=True,
            evidence_record=ev_vendor_b,
            valid_stamps=["flag_correlated", "flag_stale"],
            canonical_stamp="flag_correlated",
            verification_explanation="Derived directly from Vendor Alpha (shared upstream SYNTH_S1A_IW_20260415_0200) AND stale!",
        ),
        TacticalDispatchDefinition(
            id="d-m2-council-closure",
            title="County Council Traffic Closure Bulletin #418",
            sender="County Roads Authority (Authoritative)",
            category="official_notice",
            arrives_at_phase=1,
            reported_timestamp="2026-04-16T11:30:00Z",
            body="Town Stone Bridge CLOSED to all traffic due to underwater pier scour. Physical barricades in place.",
            affected_edge_ids=["m2-stone-bridge"],
            is_eip_evidence=False,
            overlay_geometry=_point(-8.200, 53.431),
            valid_stamps=["accept"],
            canonical_stamp="accept",
            verification_explanation="Authoritative council notice — satellite flood maps cannot detect structural bridge closures.",
            is_critical_warning=True,
        ),
        TacticalDispatchDefinition(
            id="d-m2-eyewitness",
            title="Dispatch Call Log: Conflicting Bridge Reports",
            sender="Regional Switchboard (2 Anonymous Callers)",
            category="eyewitness_report",
            arrives_at_phase=1,
            reported_timestamp="2026-04-16T12:40:00Z",
            body="Caller 1 (09:15Z): 'Drove across Stone Bridge easily.' Caller 2 (12:40Z): 'Cones blocking bridge approach.'",
            affected_edge_ids=["m2-stone-bridge"],
            is_eip_evidence=False,
            overlay_geometry=_point(-8.198, 53.428),
            valid_stamps=["flag_unverified"],
            canonical_stamp="flag_unverified",
            verification_explanation="Conflicting eyewitness reports — defer to the authoritative Council Closure notice.",
        ),
        TacticalDispatchDefinition(
            id="d-m2-fresh-csg",
            title="COSMO-SkyMed High-Res SAR Pass",
            sender="Rapid Mapping Exercise Cell",
            category="satellite_imagery",
            arrives_at_phase=1,
            reported_timestamp="2026-04-16T13:00:00Z",
            body="Fresh X-band SAR pass acquired 1 hour ago covering the full Carrickford basin.",
            affected_edge_ids=["m2-east-causeway", "m2-west-upland", "m2-upland-sub"],
            is_eip_evidence=True,
            evidence_record=ev_csg_p1,
            phase_evidence_records={1: ev_csg_p1, 2: ev_csg_p2, 3: ev_csg_p3, 4: ev_csg_p3},
            valid_stamps=["accept"],
            canonical_stamp="accept",
            verification_explanation="Fresh (1h old), independent direct SAR observation.",
            is_critical_warning=True,
        ),
    ]

    return TacticalMissionDefinition(
        id="mission-002",
        code="MISSION 002",
        title="Fog of Reports",
        subtitle="Investigator · Correlated Maps & Bridge Closure",
        mode="investigator",
        mode_label="Investigator",
        location_label="Carrickford Basin (Synthetic)",
        vehicle_name="Utility Generator Truck",
        mission_time_utc=mission_time,
        time_budget_min=36,
        starting_fuel=10,
        starting_drones=2,
        briefing=(
            "Haul backup generator spares to North Substation. Untangle two look-alike commercial "
            "flood layers, conflicting bridge callers, and an official council notice before committing."
        ),
        lesson="Two maps derived from the same stale satellite pass are NOT independent corroboration — and dry SAR pixels never override structural closures.",
        origin_node_id="yard",
        destination_node_id="substation",
        nodes=nodes,
        edges=edges,
        dispatches=dispatches,
        phase_flood_polygons={1: east_p1, 2: east_p2, 3: east_p3, 4: east_p3},
    )


def _build_tactical_mission_003() -> TacticalMissionDefinition:
    """MISSION 003: Outrun the Crest (Escape) — Failed-auth sensor + missing coverage + rising canal."""
    mission_time = "2026-04-17T17:00:00Z"

    sar_cov = _poly(
        [
            [-8.055, 53.524],
            [-7.985, 53.524],
            [-7.985, 53.576],
            [-8.055, 53.576],
            [-8.055, 53.524],
        ]
    )
    canal_p1 = _poly([[-8.016, 53.540], [-7.994, 53.540], [-7.994, 53.556], [-8.016, 53.556], [-8.016, 53.540]])
    canal_p2 = _poly([[-8.022, 53.535], [-7.990, 53.535], [-7.990, 53.562], [-8.022, 53.562], [-8.022, 53.535]])
    canal_p3 = _poly([[-8.028, 53.532], [-7.988, 53.532], [-7.988, 53.568], [-8.028, 53.568], [-8.028, 53.532]])

    def _s1(ev_id: str, poly: dict) -> Evidence:
        return Evidence.model_validate(
            {
                "id": ev_id,
                "source": "synthetic_copernicus_ems",
                "product_id": "SYNTH_S1B_1530Z",
                "observed_at": "2026-04-17T15:30:00Z",
                "available_at": "2026-04-17T16:15:00Z",
                "retrieved_at": "2026-04-17T16:30:00Z",
                "kind": "flood_extent",
                "geometry": poly,
                "coverage": sar_cov,
                "attributes": {"evidence_role": "direct_spatial"},
                "provenance": {
                    "original_source": "Sentinel-1B Pass 15:30Z",
                    "publishing_organisation": "Flood Watch Exercise",
                    "upstream_datasets": ["SYNTH_S1B_20260417_1530"],
                    "derived_from": [],
                    "measurement_method": "C-band SAR delineation",
                    "shared_dependencies": [],
                },
                "authentication": "unknown",
                "limitations": ["West meadow lies outside swath coverage."],
                "synthetic": True,
            }
        )

    ev_s1_p1 = _s1("tac-m3-s1-p1", canal_p1)
    ev_s1_p2 = _s1("tac-m3-s1-p2", canal_p2)
    ev_s1_p3 = _s1("tac-m3-s1-p3", canal_p3)

    ev_failed_auth = Evidence.model_validate(
        {
            "id": "tac-m3-failed-sensor",
            "source": "synthetic_untrusted_relay",
            "product_id": "SYNTH_FEED_SIG_MISMATCH",
            "observed_at": "2026-04-17T16:40:00Z",
            "available_at": "2026-04-17T16:42:00Z",
            "retrieved_at": "2026-04-17T16:45:00Z",
            "kind": "flood_extent",
            "geometry": _poly([[-8.095, 53.520], [-8.092, 53.520], [-8.092, 53.522], [-8.095, 53.522], [-8.095, 53.520]]),
            "coverage": _poly([[-8.098, 53.520], [-8.045, 53.520], [-8.045, 53.576], [-8.098, 53.576], [-8.098, 53.520]]),
            "attributes": {"signature_check": "HMAC_MISMATCH", "evidence_role": "direct_spatial"},
            "provenance": {
                "original_source": "Unknown Automated Relay",
                "publishing_organisation": "Unauthenticated Feed Mirror",
                "upstream_datasets": [],
                "derived_from": [],
                "measurement_method": "Automated road polygon (signature check failed)",
                "shared_dependencies": [],
            },
            "authentication": "failed",
            "limitations": ["Origin cryptographic signature failed."],
            "synthetic": True,
        }
    )

    nodes = [
        JunctionNode(id="cottages", label="Riverside Cottages", role="origin", coordinates=[-8.038, 53.528]),
        JunctionNode(id="meadow_w", label="West Meadow Lane", coordinates=[-8.074, 53.544]),
        JunctionNode(id="meadow_n", label="North Fen Track", coordinates=[-8.070, 53.560]),
        JunctionNode(id="quarry_s", label="Quarry Approach", coordinates=[-8.038, 53.546]),
        JunctionNode(id="quarry_n", label="Quarry High Ridge", coordinates=[-8.036, 53.560]),
        JunctionNode(id="canal_s", label="Canal Lock South", coordinates=[-8.008, 53.542]),
        JunctionNode(id="canal_n", label="Canal Lock North", coordinates=[-8.006, 53.558]),
        JunctionNode(id="shelter", label="Highground Shelter", role="destination", coordinates=[-8.038, 53.572]),
    ]

    edges = [
        TacticalEdgeDefinition(
            id="m3-cot-meadow", from_node="cottages", to_node="meadow_w",
            label="Cottages → West Meadow", distance_km=2.5, travel_time_min=4, fuel_cost=1,
            geometry=_line([[-8.038, 53.528], [-8.058, 53.535], [-8.074, 53.544]]),
            hazard_by_phase={1: "clear", 2: "flooded", 3: "flooded", 4: "flooded"},
            hazard_narrative="Low meadow approach submerged by rising groundwater!",
        ),
        TacticalEdgeDefinition(
            id="m3-meadow-track", from_node="meadow_w", to_node="meadow_n",
            label="West Meadow Shortcut", distance_km=2.0, travel_time_min=3, fuel_cost=1,
            geometry=_line([[-8.074, 53.544], [-8.078, 53.552], [-8.070, 53.560]]),
            hazard_by_phase={1: "flooded", 2: "flooded", 3: "flooded", 4: "flooded"},
            hazard_narrative="Unmonitored Meadow Shortcut is submerged — failed-auth feed was wrong!",
        ),
        TacticalEdgeDefinition(
            id="m3-meadow-shelter", from_node="meadow_n", to_node="shelter",
            label="North Fen → Shelter", distance_km=2.3, travel_time_min=4, fuel_cost=1,
            geometry=_line([[-8.070, 53.560], [-8.054, 53.567], [-8.038, 53.572]]),
            hazard_by_phase={1: "clear", 2: "clear", 3: "clear", 4: "clear"},
        ),
        # Quarry Ridge (Clear all phases!)
        TacticalEdgeDefinition(
            id="m3-cot-quarry", from_node="cottages", to_node="quarry_s",
            label="Cottages → Quarry Approach", distance_km=2.8, travel_time_min=5, fuel_cost=2,
            geometry=_line([[-8.038, 53.528], [-8.038, 53.546]]),
            hazard_by_phase={1: "clear", 2: "clear", 3: "clear", 4: "clear"},
        ),
        TacticalEdgeDefinition(
            id="m3-quarry-ridge", from_node="quarry_s", to_node="quarry_n",
            label="Quarry High Ridge", distance_km=2.6, travel_time_min=5, fuel_cost=2,
            geometry=_line([[-8.038, 53.546], [-8.036, 53.560]]),
            hazard_by_phase={1: "clear", 2: "clear", 3: "clear", 4: "clear"},
        ),
        TacticalEdgeDefinition(
            id="m3-quarry-shelter", from_node="quarry_n", to_node="shelter",
            label="Quarry Ridge → Shelter", distance_km=2.1, travel_time_min=4, fuel_cost=1,
            geometry=_line([[-8.036, 53.560], [-8.038, 53.572]]),
            hazard_by_phase={1: "clear", 2: "clear", 3: "clear", 4: "clear"},
        ),
        # Cross link from West Meadow to Quarry
        TacticalEdgeDefinition(
            id="m3-meadow-quarry", from_node="meadow_w", to_node="quarry_s",
            label="Meadow → Quarry Connector", distance_km=2.7, travel_time_min=5, fuel_cost=1,
            geometry=_line([[-8.074, 53.544], [-8.055, 53.545], [-8.038, 53.546]]),
            hazard_by_phase={1: "clear", 2: "clear", 3: "flooded", 4: "flooded"},
            hazard_narrative="Connector flooded during Phase 3 surge!",
        ),
        # Canal Towpath (Flooded!)
        TacticalEdgeDefinition(
            id="m3-cot-canal", from_node="cottages", to_node="canal_s",
            label="Cottages → Canal Lock South", distance_km=3.0, travel_time_min=5, fuel_cost=1,
            geometry=_line([[-8.038, 53.528], [-8.020, 53.535], [-8.008, 53.542]]),
            hazard_by_phase={1: "clear", 2: "flooded", 3: "flooded", 4: "flooded"},
            hazard_narrative="Canal embankment breached onto southern approach!",
        ),
        TacticalEdgeDefinition(
            id="m3-canal-towpath", from_node="canal_s", to_node="canal_n",
            label="Canal Towpath", distance_km=2.5, travel_time_min=4, fuel_cost=1,
            geometry=_line([[-8.008, 53.542], [-8.005, 53.550], [-8.006, 53.558]]),
            hazard_by_phase={1: "flooded", 2: "flooded", 3: "flooded", 4: "flooded"},
            hazard_narrative="Canal Towpath is overtopped by surging canal water!",
        ),
        TacticalEdgeDefinition(
            id="m3-canal-shelter", from_node="canal_n", to_node="shelter",
            label="Canal North → Shelter", distance_km=3.1, travel_time_min=5, fuel_cost=2,
            geometry=_line([[-8.006, 53.558], [-8.022, 53.566], [-8.038, 53.572]]),
            hazard_by_phase={1: "clear", 2: "clear", 3: "clear", 4: "clear"},
        ),
    ]

    dispatches = [
        TacticalDispatchDefinition(
            id="d-m3-fresh-s1",
            title="Sentinel-1B SAR Flood Swath",
            sender="Flood Watch Exercise Cell",
            category="satellite_imagery",
            arrives_at_phase=1,
            reported_timestamp="2026-04-17T15:30:00Z",
            body="Recent C-band SAR pass covering central quarry ridge and eastern canal. Western meadow falls outside swath edge.",
            affected_edge_ids=["m3-canal-towpath", "m3-quarry-ridge", "m3-meadow-track"],
            is_eip_evidence=True,
            evidence_record=ev_s1_p1,
            phase_evidence_records={1: ev_s1_p1, 2: ev_s1_p2, 3: ev_s1_p3, 4: ev_s1_p3},
            valid_stamps=["accept"],
            canonical_stamp="accept",
            verification_explanation="Fresh (1.5h old) direct SAR acquisition — note its western coverage limit.",
            is_critical_warning=True,
        ),
        TacticalDispatchDefinition(
            id="d-m3-failed-sensor",
            title="Automated Road-Clear Feed (West Meadow)",
            sender="Unauthenticated Feed Mirror",
            category="automated_sensor",
            arrives_at_phase=1,
            reported_timestamp="2026-04-17T16:40:00Z",
            body="Automated telemetry polygon claiming Galileo-authenticated passage along West Meadow Shortcut (signature_check: HMAC_MISMATCH).",
            affected_edge_ids=["m3-meadow-track"],
            is_eip_evidence=True,
            evidence_record=ev_failed_auth,
            valid_stamps=["flag_unverified"],
            canonical_stamp="flag_unverified",
            verification_explanation="Local 4-layer Galileo OSNMA verification failed (HMAC Tag0 mismatch) — tampered/spoofed feed rejected.",
            osnma_check_mode="tampered",
        ),
        TacticalDispatchDefinition(
            id="d-m3-canal-breach",
            title="URGENT: Canal Lock Overtopping Alert",
            sender="Waterways Emergency Desk",
            category="official_notice",
            arrives_at_phase=2,
            reported_timestamp="2026-04-17T17:10:00Z",
            body="Canal Lock South bank has breached! Do not attempt eastern canal approaches.",
            affected_edge_ids=["m3-cot-canal", "m3-canal-towpath"],
            is_eip_evidence=False,
            overlay_geometry=_point(-8.008, 53.542),
            valid_stamps=["accept"],
            canonical_stamp="accept",
            verification_explanation="Authoritative waterways alert confirming Phase 2 breach.",
            is_critical_warning=True,
        ),
    ]

    return TacticalMissionDefinition(
        id="mission-003",
        code="MISSION 003",
        title="Outrun the Crest",
        subtitle="Escape · Failed-Auth Sensor & Rising Canal",
        mode="escape",
        mode_label="Escape",
        location_label="Shannon Lowlands (Synthetic)",
        vehicle_name="Civilian Hatchback",
        mission_time_utc=mission_time,
        time_budget_min=28,
        starting_fuel=9,
        starting_drones=2,
        briefing=(
            "Evacuate from Riverside Cottages to Highground Shelter before dusk. One automated "
            "sensor feed has a suspicious authentication status, and the western meadow has no satellite swath."
        ),
        lesson="Never trust failed-authentication feeds or assume unmonitored shortcuts are safe — verify with independent recon first.",
        origin_node_id="cottages",
        destination_node_id="shelter",
        nodes=nodes,
        edges=edges,
        dispatches=dispatches,
        phase_flood_polygons={1: canal_p1, 2: canal_p2, 3: canal_p3, 4: canal_p3},
    )


def _build_tactical_mission_004() -> TacticalMissionDefinition:
    """MISSION 004: Storm Command (Coordinator Mode) — 2 simultaneous units + 3 distress calls."""
    mission_time = "2026-04-18T15:00:00Z"

    full_cov = _poly([
        [-8.170, 53.455],
        [-8.055, 53.455],
        [-8.055, 53.540],
        [-8.170, 53.540],
        [-8.170, 53.455],
    ])
    sar_cov = _poly([
        [-8.165, 53.462],
        [-8.062, 53.462],
        [-8.062, 53.535],
        [-8.165, 53.535],
        [-8.165, 53.462],
    ])

    # Deep flood hits central bridge; shallow flood covers Mill Ford approach (4x4 can ford!)
    deep_p1 = _poly([[-8.126, 53.492], [-8.098, 53.492], [-8.098, 53.504], [-8.126, 53.504], [-8.126, 53.492]])
    deep_p2 = _poly([[-8.130, 53.488], [-8.094, 53.488], [-8.094, 53.508], [-8.130, 53.508], [-8.130, 53.488]])
    deep_p3 = _poly([[-8.134, 53.484], [-8.090, 53.484], [-8.090, 53.512], [-8.134, 53.512], [-8.134, 53.484]])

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
            "attributes": {"sensor_name": "Synthetic Coordinator SAR", "evidence_role": "direct_spatial"},
            "provenance": {
                "original_source": "COSMO-SkyMed Basin Sweep",
                "publishing_organisation": "Emergency Command Mapping Cell",
                "upstream_datasets": [prod],
                "derived_from": [],
                "measurement_method": "High-res X-band SAR",
                "shared_dependencies": [],
            },
            "authentication": "unknown",
            "limitations": ["Maps deep standing water; shallow street runoff requires ground/4x4 assessment."],
            "synthetic": True,
        })

    ev_sar_1 = _sar("tac-m4-sar-p1", "SYNTH_CMD_SAR_1400Z", "2026-04-18T14:00:00Z", deep_p1)
    ev_sar_2 = _sar("tac-m4-sar-p2", "SYNTH_CMD_SAR_1510Z", "2026-04-18T15:10:00Z", deep_p2)
    ev_sar_3 = _sar("tac-m4-sar-p3", "SYNTH_CMD_SAR_1520Z", "2026-04-18T15:20:00Z", deep_p3)

    ev_stale = Evidence.model_validate({
        "id": "tac-m4-stale",
        "source": "synthetic_archive",
        "product_id": "SYNTH_CMD_OLD_72H",
        "observed_at": "2026-04-15T14:00:00Z",
        "available_at": "2026-04-15T16:00:00Z",
        "retrieved_at": mission_time,
        "kind": "flood_extent",
        "geometry": _poly([[-8.114, 53.496], [-8.110, 53.496], [-8.110, 53.499], [-8.114, 53.499], [-8.114, 53.496]]),
        "coverage": full_cov,
        "attributes": {"evidence_role": "direct_spatial"},
        "provenance": {
            "original_source": "72h-old Optical Layer",
            "publishing_organisation": "Legacy Portal",
            "upstream_datasets": ["SYNTH_LEGACY_72H"],
            "derived_from": [],
            "measurement_method": "Archived optical mask",
            "shared_dependencies": [],
        },
        "authentication": "unknown",
        "limitations": ["72 hours old."],
        "synthetic": True,
    })

    nodes = [
        JunctionNode(id="hospital", label="Central Hospital", role="origin", coordinates=[-8.152, 53.516]),
        JunctionNode(id="fire_stn", label="Fire Station West", role="origin", coordinates=[-8.152, 53.478]),
        JunctionNode(id="north_ridge", label="North Ridge Cross", coordinates=[-8.114, 53.526]),
        JunctionNode(id="north_tower", label="North Radio Tower", role="destination", coordinates=[-8.082, 53.524]),
        JunctionNode(id="central_br", label="Central River Bridge", coordinates=[-8.114, 53.498]),
        JunctionNode(id="mill_ford", label="Mill Ford Cottages", role="destination", coordinates=[-8.114, 53.470]),
        JunctionNode(id="south_hill", label="South Hill Fork", coordinates=[-8.084, 53.476]),
        JunctionNode(id="east_clinic", label="East Field Clinic", role="destination", coordinates=[-8.072, 53.502]),
    ]

    edges = [
        # Northern high corridor (clear for Medical Van!)
        TacticalEdgeDefinition(
            id="m4-hosp-ridge", from_node="hospital", to_node="north_ridge",
            label="Hospital → North Ridge", distance_km=3.2, travel_time_min=5, fuel_cost=1,
            geometry=_line([[-8.152, 53.516], [-8.133, 53.523], [-8.114, 53.526]]),
            hazard_by_phase={1: "clear", 2: "clear", 3: "clear", 4: "clear"},
        ),
        TacticalEdgeDefinition(
            id="m4-ridge-tower", from_node="north_ridge", to_node="north_tower",
            label="North Ridge → Radio Tower", distance_km=2.8, travel_time_min=4, fuel_cost=1,
            geometry=_line([[-8.114, 53.526], [-8.098, 53.526], [-8.082, 53.524]]),
            hazard_by_phase={1: "clear", 2: "clear", 3: "clear", 4: "clear"},
        ),
        TacticalEdgeDefinition(
            id="m4-tower-clinic", from_node="north_tower", to_node="east_clinic",
            label="Radio Tower → East Clinic", distance_km=2.6, travel_time_min=4, fuel_cost=1,
            geometry=_line([[-8.082, 53.524], [-8.076, 53.513], [-8.072, 53.502]]),
            hazard_by_phase={1: "clear", 2: "clear", 3: "clear", 4: "clear"},
        ),
        # Central River Bridge (DEEP flood -> blocks both Van AND 4x4!)
        TacticalEdgeDefinition(
            id="m4-hosp-central", from_node="hospital", to_node="central_br",
            label="Hospital → Central Bridge", distance_km=3.1, travel_time_min=5, fuel_cost=1,
            geometry=_line([[-8.152, 53.516], [-8.133, 53.507], [-8.114, 53.498]]),
            hazard_by_phase={1: "flooded", 2: "flooded", 3: "flooded", 4: "flooded"},
            hazard_narrative="Deep standing water blocks Central River Bridge to all vehicles!",
        ),
        TacticalEdgeDefinition(
            id="m4-central-clinic", from_node="central_br", to_node="east_clinic",
            label="Central Bridge → East Clinic", distance_km=3.3, travel_time_min=5, fuel_cost=1,
            geometry=_line([[-8.114, 53.498], [-8.093, 53.500], [-8.072, 53.502]]),
            hazard_by_phase={1: "flooded", 2: "flooded", 3: "flooded", 4: "flooded"},
            hazard_narrative="Eastern bridge approach is under deep floodwater!",
        ),
        # Shallow flood corridor -> 4x4 Rescue Truck FORDS cleanly, Medical Van CANNOT!
        TacticalEdgeDefinition(
            id="m4-fire-ford", from_node="fire_stn", to_node="mill_ford",
            label="Fire Station → Mill Ford (Shallow Water)", distance_km=3.0, travel_time_min=5, fuel_cost=2,
            geometry=_line([[-8.152, 53.478], [-8.133, 53.472], [-8.114, 53.470]]),
            hazard_by_phase={1: "shallow_flood", 2: "shallow_flood", 3: "shallow_flood", 4: "shallow_flood"},
            hazard_narrative="0.35 m shallow floodwater covers Mill Ford road — requires 4×4 Rescue Truck!",
        ),
        TacticalEdgeDefinition(
            id="m4-fire-hosp", from_node="fire_stn", to_node="hospital",
            label="West Ring Road", distance_km=3.8, travel_time_min=5, fuel_cost=1,
            geometry=_line([[-8.152, 53.478], [-8.156, 53.497], [-8.152, 53.516]]),
            hazard_by_phase={1: "clear", 2: "clear", 3: "clear", 4: "clear"},
        ),
        TacticalEdgeDefinition(
            id="m4-ford-south", from_node="mill_ford", to_node="south_hill",
            label="Mill Ford → South Hill", distance_km=2.6, travel_time_min=4, fuel_cost=1,
            geometry=_line([[-8.114, 53.470], [-8.098, 53.472], [-8.084, 53.476]]),
            hazard_by_phase={1: "clear", 2: "shallow_flood", 3: "shallow_flood", 4: "shallow_flood"},
            hazard_narrative="Shallow runoff crossed South Hill approach — 4×4 required!",
        ),
        TacticalEdgeDefinition(
            id="m4-south-clinic", from_node="south_hill", to_node="east_clinic",
            label="South Hill → East Clinic", distance_km=2.9, travel_time_min=5, fuel_cost=1,
            geometry=_line([[-8.084, 53.476], [-8.077, 53.489], [-8.072, 53.502]]),
            hazard_by_phase={1: "clear", 2: "clear", 3: "clear", 4: "clear"},
        ),
    ]

    units = [
        UnitDefinition(
            id="van-1", name="Medical Van", vehicle_class="van", icon="🚐",
            can_ford_shallow_flood=False, starting_node_id="hospital", starting_fuel=10,
        ),
        UnitDefinition(
            id="truck-4x4", name="4×4 Rescue Truck", vehicle_class="rescue_4x4", icon="🚒",
            can_ford_shallow_flood=True, starting_node_id="fire_stn", starting_fuel=12,
        ),
    ]

    distress_calls = [
        DistressCallDefinition(
            id="sos-clinic", code="SOS #1", title="Insulin Delivery — East Clinic",
            summary="Send Medical Van (🚐) with cold-chain insulin to East Field Clinic.",
            target_node_id="east_clinic", arrives_at_phase=1, deadline_min=36, required_unit_class="van",
        ),
        DistressCallDefinition(
            id="sos-ford", code="SOS #2", title="Evacuate Family — Mill Ford",
            summary="Send 4×4 Rescue Truck (🚒) through shallow water to rescue stranded family at Mill Ford Cottages.",
            target_node_id="mill_ford", arrives_at_phase=1, deadline_min=36, required_unit_class="rescue_4x4",
        ),
        DistressCallDefinition(
            id="sos-tower", code="SOS #3", title="Relay Battery — North Tower",
            summary="URGENT: Send any unit to North Radio Tower to keep emergency comms online!",
            target_node_id="north_tower", arrives_at_phase=2, deadline_min=40, required_unit_class="any",
        ),
    ]

    dispatches = [
        TacticalDispatchDefinition(
            id="d-m4-sar",
            title="Basin X-Band SAR Sweep (14:00Z)",
            sender="Emergency Command Mapping Cell",
            category="satellite_imagery",
            arrives_at_phase=1,
            reported_timestamp="2026-04-18T14:00:00Z",
            body="Fresh SAR pass flags deep water across Central River Bridge. Northern ridge and southern hill remain above deep water.",
            affected_edge_ids=["m4-hosp-central", "m4-central-clinic", "m4-hosp-ridge"],
            is_eip_evidence=True,
            evidence_record=ev_sar_1,
            phase_evidence_records={1: ev_sar_1, 2: ev_sar_2, 3: ev_sar_3, 4: ev_sar_3},
            valid_stamps=["accept"],
            canonical_stamp="accept",
            verification_explanation="Fresh (1h old) direct SAR acquisition.",
            is_critical_warning=True,
        ),
        TacticalDispatchDefinition(
            id="d-m4-stale",
            title="Legacy Portal Flood Map (72h old)",
            sender="Legacy Portal",
            category="satellite_imagery",
            arrives_at_phase=1,
            reported_timestamp="2026-04-15T14:00:00Z",
            body="Archived basin map showing Central River Bridge dry.",
            affected_edge_ids=["m4-hosp-central"],
            is_eip_evidence=True,
            evidence_record=ev_stale,
            valid_stamps=["flag_stale"],
            canonical_stamp="flag_stale",
            verification_explanation="Observed 72 hours prior (>24h EIP window).",
        ),
        TacticalDispatchDefinition(
            id="d-m4-ford-advisory",
            title="Fire Chief Field Depth Check: Mill Ford",
            sender="County Fire Control (Authoritative)",
            category="official_notice",
            arrives_at_phase=1,
            reported_timestamp="2026-04-18T14:40:00Z",
            body="Measured 0.35 m standing water on Fire Station → Mill Ford road. Impassable to vans, fordable by high-clearance 4×4 Rescue Truck.",
            affected_edge_ids=["m4-fire-ford"],
            is_eip_evidence=False,
            overlay_geometry=_point(-8.133, 53.472),
            valid_stamps=["accept"],
            canonical_stamp="accept",
            verification_explanation="Authoritative depth measurement guiding 4×4 vs van dispatch.",
            is_critical_warning=True,
        ),
    ]

    return TacticalMissionDefinition(
        id="mission-004",
        code="MISSION 004",
        title="Storm Command",
        subtitle="Coordinator · Multi-Unit Fleet Dispatch",
        mode="coordinator",
        mode_label="Coordinator",
        location_label="Shannon Confluence (Synthetic)",
        vehicle_name="Fleet: Medical Van + 4×4 Rescue",
        mission_time_utc=mission_time,
        time_budget_min=40,
        starting_fuel=22,
        starting_drones=3,
        briefing=(
            "Coordinate two emergency units simultaneously! Route the Medical Van (🚐) along dry "
            "high ground to East Clinic, dispatch the 4×4 Rescue Truck (🚒) through shallow floodwater "
            "to Mill Ford, and respond to a Phase 2 relay alert at North Tower."
        ),
        lesson="Match vehicle capabilities to verified hazard severity — and coordinate multiple units under one shared storm clock.",
        origin_node_id="hospital",
        destination_node_id="east_clinic",
        nodes=nodes,
        edges=edges,
        dispatches=dispatches,
        units=units,
        distress_calls=distress_calls,
        phase_flood_polygons={1: deep_p1, 2: deep_p2, 3: deep_p3, 4: deep_p3},
    )


def _build_tactical_mission_005() -> TacticalMissionDefinition:
    """MISSION 005: Last Bus Out (Evacuation Mode) — Accessibility, shelter capacity & Galileo OSNMA spoofing."""
    mission_time = "2026-04-19T16:00:00Z"

    sar_cov = _poly([
        [-8.165, 53.462],
        [-8.060, 53.462],
        [-8.060, 53.535],
        [-8.165, 53.535],
        [-8.165, 53.462],
    ])
    # South causeway floods right away; Riverside Terrace low road floods in Phase 3!
    flood_p1 = _poly([[-8.132, 53.470], [-8.096, 53.470], [-8.096, 53.482], [-8.132, 53.482], [-8.132, 53.470]])
    flood_p2 = _poly([[-8.136, 53.468], [-8.092, 53.468], [-8.092, 53.486], [-8.136, 53.486], [-8.136, 53.468]])
    flood_p3 = _poly([[-8.144, 53.466], [-8.088, 53.466], [-8.088, 53.495], [-8.144, 53.495], [-8.144, 53.466]])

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
            "attributes": {"sensor_name": "Synthetic Evacuation SAR", "evidence_role": "direct_spatial"},
            "provenance": {
                "original_source": "Copernicus-Style Evacuation SAR",
                "publishing_organisation": "Civil Protection Mapping Cell",
                "upstream_datasets": [prod],
                "derived_from": [],
                "measurement_method": "X-band SAR flood extent",
                "shared_dependencies": [],
            },
            "authentication": "unknown",
            "limitations": ["Synthetic evacuation exercise overlay."],
            "synthetic": True,
        })

    ev_sar_1 = _sar("tac-m5-sar-p1", "SYNTH_EVAC_SAR_1500Z", "2026-04-19T15:00:00Z", flood_p1)
    ev_sar_2 = _sar("tac-m5-sar-p2", "SYNTH_EVAC_SAR_1612Z", "2026-04-19T16:12:00Z", flood_p2)
    ev_sar_3 = _sar("tac-m5-sar-p3", "SYNTH_EVAC_SAR_1624Z", "2026-04-19T16:24:00Z", flood_p3)

    ev_spoofed = Evidence.model_validate({
        "id": "tac-m5-spoofed-beacon",
        "source": "synthetic_gnss_beacon_relay",
        "product_id": "SYNTH_GALILEO_BEACON_SOUTH",
        "observed_at": "2026-04-19T15:45:00Z",
        "available_at": "2026-04-19T15:46:00Z",
        "retrieved_at": mission_time,
        "kind": "flood_extent",
        "geometry": _poly([[-8.160, 53.528], [-8.157, 53.528], [-8.157, 53.530], [-8.160, 53.530], [-8.160, 53.528]]),
        "coverage": sar_cov,
        "attributes": {"gnss_nav_claim": "OSNMA_BEACON_SOUTH", "signature_check": "PENDING_LOCAL_OSNMA"},
        "provenance": {
            "original_source": "Unverified GNSS Road Beacon #07",
            "publishing_organisation": "External Relay claiming Galileo OSNMA",
            "upstream_datasets": [],
            "derived_from": [],
            "measurement_method": "External beacon claiming authenticated road clearance",
            "shared_dependencies": [],
        },
        "authentication": "failed",
        "limitations": ["Run local 4-layer Galileo OSNMA cryptographic verifier to audit this feed."],
        "synthetic": True,
    })

    nodes = [
        JunctionNode(id="bus_depot", label="Town Bus Depot", role="origin", coordinates=[-8.152, 53.504]),
        JunctionNode(id="terrace", label="Riverside Terrace", coordinates=[-8.132, 53.492], elevation_note="Low bank"),
        JunctionNode(id="care_home", label="St. Brigid Care Home", coordinates=[-8.134, 53.516], elevation_note="Accessible pickup"),
        JunctionNode(id="school", label="Valley Primary School", coordinates=[-8.110, 53.504], elevation_note="Central town"),
        JunctionNode(id="south_causeway", label="South Causeway", coordinates=[-8.112, 53.476], elevation_note="Flooded lowland"),
        JunctionNode(id="north_centre", label="North Ridge Centre", role="destination", coordinates=[-8.096, 53.526], elevation_note="Shelter · Cap 10"),
        JunctionNode(id="east_hall", label="East Community Hall", role="destination", coordinates=[-8.074, 53.502], elevation_note="Shelter · Cap 10"),
    ]

    edges = [
        TacticalEdgeDefinition(
            id="m5-depot-terrace", from_node="bus_depot", to_node="terrace",
            label="Depot → Riverside Terrace", distance_km=2.2, travel_time_min=4, fuel_cost=1,
            geometry=_line([[-8.152, 53.504], [-8.142, 53.498], [-8.132, 53.492]]),
            hazard_by_phase={1: "clear", 2: "clear", 3: "flooded", 4: "flooded"},
            hazard_narrative="Floodwaters cut off Riverside Terrace road in Phase 3!",
        ),
        TacticalEdgeDefinition(
            id="m5-depot-care", from_node="bus_depot", to_node="care_home",
            label="Depot → St. Brigid Care Home", distance_km=2.3, travel_time_min=4, fuel_cost=1,
            geometry=_line([[-8.152, 53.504], [-8.144, 53.511], [-8.134, 53.516]]),
            hazard_by_phase={1: "clear", 2: "clear", 3: "clear", 4: "clear"},
        ),
        TacticalEdgeDefinition(
            id="m5-terrace-school", from_node="terrace", to_node="school",
            label="Riverside Terrace → Valley School", distance_km=2.5, travel_time_min=4, fuel_cost=1,
            geometry=_line([[-8.132, 53.492], [-8.121, 53.499], [-8.110, 53.504]]),
            hazard_by_phase={1: "clear", 2: "clear", 3: "clear", 4: "clear"},
        ),
        TacticalEdgeDefinition(
            id="m5-care-school", from_node="care_home", to_node="school",
            label="Care Home → Valley School", distance_km=2.6, travel_time_min=4, fuel_cost=1,
            geometry=_line([[-8.134, 53.516], [-8.122, 53.511], [-8.110, 53.504]]),
            hazard_by_phase={1: "clear", 2: "clear", 3: "clear", 4: "clear"},
        ),
        TacticalEdgeDefinition(
            id="m5-care-north", from_node="care_home", to_node="north_centre",
            label="Care Home → North Ridge Shelter", distance_km=3.2, travel_time_min=5, fuel_cost=1,
            geometry=_line([[-8.134, 53.516], [-8.115, 53.523], [-8.096, 53.526]]),
            hazard_by_phase={1: "clear", 2: "clear", 3: "clear", 4: "clear"},
        ),
        TacticalEdgeDefinition(
            id="m5-school-north", from_node="school", to_node="north_centre",
            label="Valley School → North Ridge Shelter", distance_km=2.8, travel_time_min=5, fuel_cost=1,
            geometry=_line([[-8.110, 53.504], [-8.103, 53.516], [-8.096, 53.526]]),
            hazard_by_phase={1: "clear", 2: "clear", 3: "clear", 4: "clear"},
        ),
        TacticalEdgeDefinition(
            id="m5-school-east", from_node="school", to_node="east_hall",
            label="Valley School → East Community Hall", distance_km=2.9, travel_time_min=4, fuel_cost=1,
            geometry=_line([[-8.110, 53.504], [-8.092, 53.503], [-8.074, 53.502]]),
            hazard_by_phase={1: "clear", 2: "clear", 3: "clear", 4: "clear"},
        ),
        TacticalEdgeDefinition(
            id="m5-north-east", from_node="north_centre", to_node="east_hall",
            label="North Ridge → East Hall Link", distance_km=3.1, travel_time_min=5, fuel_cost=1,
            geometry=_line([[-8.096, 53.526], [-8.084, 53.514], [-8.074, 53.502]]),
            hazard_by_phase={1: "clear", 2: "clear", 3: "clear", 4: "clear"},
        ),
        # Spoofed South Causeway Shortcut (FLOODED from Phase 1!)
        TacticalEdgeDefinition(
            id="m5-terrace-south", from_node="terrace", to_node="south_causeway",
            label="South Causeway Shortcut", distance_km=2.1, travel_time_min=3, fuel_cost=1,
            geometry=_line([[-8.132, 53.492], [-8.122, 53.483], [-8.112, 53.476]]),
            hazard_by_phase={1: "flooded", 2: "flooded", 3: "flooded", 4: "flooded"},
            hazard_narrative="South Causeway is submerged — the 'Galileo-authenticated' road beacon was spoofed!",
        ),
        TacticalEdgeDefinition(
            id="m5-south-east", from_node="south_causeway", to_node="east_hall",
            label="South Causeway → East Hall", distance_km=3.0, travel_time_min=4, fuel_cost=1,
            geometry=_line([[-8.112, 53.476], [-8.092, 53.486], [-8.074, 53.502]]),
            hazard_by_phase={1: "flooded", 2: "flooded", 3: "flooded", 4: "flooded"},
            hazard_narrative="Eastern causeway exit is underwater!",
        ),
    ]

    units = [
        UnitDefinition(
            id="bus-1", name="Standard Coach", vehicle_class="coach_bus", icon="🚌",
            can_ford_shallow_flood=False, accessible=False, passenger_capacity=8,
            starting_node_id="bus_depot", starting_fuel=12,
        ),
        UnitDefinition(
            id="shuttle-1", name="Accessible Mini-Bus", vehicle_class="accessible_shuttle", icon="🚐",
            can_ford_shallow_flood=False, accessible=True, passenger_capacity=4,
            starting_node_id="bus_depot", starting_fuel=12,
        ),
    ]

    evac_groups = [
        EvacGroupDefinition(
            id="pop-terrace", label="Riverside Terrace", node_id="terrace", count=6, requires_accessible=False,
        ),
        EvacGroupDefinition(
            id="pop-care", label="St. Brigid Care Home (Mobility-Assisted)", node_id="care_home", count=4, requires_accessible=True,
        ),
        EvacGroupDefinition(
            id="pop-school", label="Valley Primary School", node_id="school", count=6, requires_accessible=False,
        ),
    ]

    shelters = [
        ShelterDefinition(id="shelter-east", label="East Community Hall", node_id="east_hall", capacity=10),
        ShelterDefinition(id="shelter-north", label="North Ridge Centre", node_id="north_centre", capacity=10),
    ]

    dispatches = [
        TacticalDispatchDefinition(
            id="d-m5-sar",
            title="Civil Protection X-Band SAR (15:00Z)",
            sender="Civil Protection Mapping Cell",
            category="satellite_imagery",
            arrives_at_phase=1,
            reported_timestamp="2026-04-19T15:00:00Z",
            body="Fresh SAR pass maps active flooding across South Causeway. Northern ridge and school corridors show no mapped overlap.",
            affected_edge_ids=["m5-terrace-south", "m5-school-east", "m5-care-north"],
            is_eip_evidence=True,
            evidence_record=ev_sar_1,
            phase_evidence_records={1: ev_sar_1, 2: ev_sar_2, 3: ev_sar_3, 4: ev_sar_3},
            valid_stamps=["accept"],
            canonical_stamp="accept",
            verification_explanation="Fresh (1h old) direct SAR acquisition.",
            is_critical_warning=True,
        ),
        TacticalDispatchDefinition(
            id="d-m5-osnma-spoof",
            title="GNSS Road Beacon #07: 'South Causeway Dry'",
            sender="External Relay claiming Galileo OSNMA",
            category="automated_sensor",
            arrives_at_phase=1,
            reported_timestamp="2026-04-19T15:45:00Z",
            body="External telemetry relay claiming 'Galileo OSNMA authenticated' clear passage on South Causeway Shortcut. Run local 4-layer OSNMA cryptographic verification before trusting!",
            affected_edge_ids=["m5-terrace-south"],
            is_eip_evidence=True,
            evidence_record=ev_spoofed,
            valid_stamps=["flag_unverified"],
            canonical_stamp="flag_unverified",
            verification_explanation="Local 4-layer Galileo OSNMA verifier detected a 1-bit I/NAV Word Type 1 ephemeris tamper (HMAC Tag0 mismatch -> AUTHENTICATION_FAILED)!",
            osnma_check_mode="tampered",
        ),
        TacticalDispatchDefinition(
            id="d-m5-osnma-genuine",
            title="Galileo OSNMA Nav Broadcast (Reference Feed)",
            sender="Septentrio Local Receiver Log",
            category="automated_sensor",
            arrives_at_phase=1,
            reported_timestamp="2026-04-19T15:50:00Z",
            body="Local receiver I/NAV broadcast log available for cryptographic audit. Remember: OSNMA authenticates satellite navigation message bits only, NOT road safety.",
            affected_edge_ids=[],
            is_eip_evidence=False,
            valid_stamps=["accept"],
            canonical_stamp="accept",
            verification_explanation="Passed local 4-layer OSNMA verification (188/188 ADKD=0 tags), authenticating broadcast nav data bits only.",
            osnma_check_mode="genuine",
        ),
    ]

    return TacticalMissionDefinition(
        id="mission-005",
        code="MISSION 005",
        title="Last Bus Out",
        subtitle="Evacuation · Accessibility, Shelter Caps & Galileo OSNMA",
        mode="evacuation",
        mode_label="Evacuation",
        location_label="Glenbawn Borough (Synthetic)",
        vehicle_name="Fleet: Standard Coach (8) + Accessible Mini-Bus (4♿)",
        mission_time_utc=mission_time,
        time_budget_min=44,
        starting_fuel=24,
        starting_drones=2,
        phase_thresholds_min=[0, 12, 24, 34],
        briefing=(
            "Evacuate all 16 residents before floodwaters isolate the borough! St. Brigid Care Home "
            "(4 mobility-assisted residents) requires the Accessible Mini-Bus (♿), and each shelter "
            "holds at most 10 people. Audit the suspicious GNSS beacon with local Galileo OSNMA crypto!"
        ),
        lesson="Evacuation requires matching accessibility & shelter capacity—and locally verifying Galileo OSNMA cryptography rather than trusting externally reported claims.",
        origin_node_id="bus_depot",
        destination_node_id="east_hall",
        nodes=nodes,
        edges=edges,
        dispatches=dispatches,
        units=units,
        evac_groups=evac_groups,
        shelters=shelters,
        phase_flood_polygons={1: flood_p1, 2: flood_p2, 3: flood_p3, 4: flood_p3},
    )


_REPO_ROOT = Path(__file__).resolve().parent.parent


@lru_cache(maxsize=1)
def _load_real_emsr718_records() -> dict[str, Evidence]:
    """Load read-only genuine archived provider records from sample_data/evidence.json."""
    ev_path = _REPO_ROOT / "sample_data" / "evidence.json"
    if not ev_path.exists():
        return {}
    raw = json.loads(ev_path.read_text(encoding="utf-8"))
    items = raw["items"] if isinstance(raw, dict) else raw
    result: dict[str, Evidence] = {}
    for entry in items:
        ev = Evidence.model_validate(entry)
        result[ev.id] = ev
    return result


def _build_tactical_mission_000_emsr718() -> TacticalMissionDefinition:
    """MISSION 000: Lough Funshinagh (April 2024) — Historical Replay over genuine EMSR718 data."""
    real_records = _load_real_emsr718_records()
    ev_cems = real_records.get("cems-emsr718-aoi02-del-monit01-v2")
    ev_gsi = real_records.get("gsi-gwlevel-gsi-11-20240415t0600z")
    ev_met = real_records.get("met-eireann-1975-20240415")

    mission_time = "2024-04-15T08:00:00Z"

    nodes = [
        JunctionNode(id="rahara", label="Rahara Village", role="origin", coordinates=[-8.188, 53.466], elevation_note="South-West AOI02"),
        JunctionNode(id="ballagh_w", label="Ballagh West", coordinates=[-8.145, 53.494], elevation_note="Turlough margin"),
        JunctionNode(id="four_roads", label="Four Roads North", coordinates=[-8.135, 53.528], elevation_note="North ridge (dry)"),
        JunctionNode(id="lecarrow_n", label="Lecarrow North", coordinates=[-8.100, 53.528], elevation_note="North ridge (dry)"),
        JunctionNode(id="ballagh_e", label="Ballagh East", coordinates=[-8.095, 53.492], elevation_note="Flooded basin east"),
        JunctionNode(id="south_basin", label="Curraghboy Margin", coordinates=[-8.148, 53.474], elevation_note="Flooded south shore"),
        JunctionNode(id="east_ridge", label="Knockcroghery Ridge", coordinates=[-8.090, 53.484], elevation_note="East bank"),
        JunctionNode(id="athlone_out", label="Athlone Approach (Outside AOI)", coordinates=[-8.040, 53.498], elevation_note="Outside AOI02 swath"),
        JunctionNode(id="lecarrow", label="Lecarrow Relief Point", role="destination", coordinates=[-8.078, 53.516], elevation_note="Target destination"),
    ]

    # Ground-truth hazards directly mirror genuine CEMS EMSR718 COSMO-SkyMed SAR intersections!
    edges = [
        TacticalEdgeDefinition(
            id="em-rahara-ballaghw", from_node="rahara", to_node="ballagh_w",
            label="Rahara → Ballagh West", distance_km=4.2, travel_time_min=6, fuel_cost=2,
            geometry=_line([[-8.188, 53.466], [-8.145, 53.494]]),
            hazard_by_phase={1: "clear", 2: "clear", 3: "clear", 4: "clear"},
        ),
        TacticalEdgeDefinition(
            id="em-ballaghw-fourroads", from_node="ballagh_w", to_node="four_roads",
            label="Ballagh West → Four Roads North", distance_km=3.9, travel_time_min=6, fuel_cost=2,
            geometry=_line([[-8.145, 53.494], [-8.135, 53.528]]),
            hazard_by_phase={1: "clear", 2: "clear", 3: "clear", 4: "clear"},
        ),
        TacticalEdgeDefinition(
            id="em-fourroads-lecarrow-n", from_node="four_roads", to_node="lecarrow_n",
            label="Four Roads → Lecarrow North", distance_km=2.5, travel_time_min=5, fuel_cost=1,
            geometry=_line([[-8.135, 53.528], [-8.100, 53.528]]),
            hazard_by_phase={1: "clear", 2: "clear", 3: "clear", 4: "clear"},
        ),
        TacticalEdgeDefinition(
            id="em-lecarrow-n-dest", from_node="lecarrow_n", to_node="lecarrow",
            label="Lecarrow North → Relief Point", distance_km=2.1, travel_time_min=4, fuel_cost=1,
            geometry=_line([[-8.100, 53.528], [-8.078, 53.516]]),
            hazard_by_phase={1: "clear", 2: "clear", 3: "clear", 4: "clear"},
        ),
        # Real EMSR718 flooded crossings!
        TacticalEdgeDefinition(
            id="em-ballaghw-ballaghe", from_node="ballagh_w", to_node="ballagh_e",
            label="Ballagh East Basin Crossing", distance_km=3.4, travel_time_min=5, fuel_cost=1,
            geometry=_line([[-8.145, 53.494], [-8.095, 53.492]]),
            hazard_by_phase={1: "flooded", 2: "flooded", 3: "flooded", 4: "flooded"},
            hazard_narrative="Directly intersects the genuine 15 April 2024 Copernicus EMSR718 COSMO-SkyMed flood extent across Lough Funshinagh!",
        ),
        TacticalEdgeDefinition(
            id="em-ballaghe-lecarrow", from_node="ballagh_e", to_node="lecarrow",
            label="Ballagh East → Lecarrow", distance_km=2.9, travel_time_min=5, fuel_cost=1,
            geometry=_line([[-8.095, 53.492], [-8.078, 53.516]]),
            hazard_by_phase={1: "clear", 2: "clear", 3: "clear", 4: "clear"},
        ),
        TacticalEdgeDefinition(
            id="em-rahara-south", from_node="rahara", to_node="south_basin",
            label="Rahara → Curraghboy Margin", distance_km=2.9, travel_time_min=5, fuel_cost=1,
            geometry=_line([[-8.188, 53.466], [-8.148, 53.474]]),
            hazard_by_phase={1: "flooded", 2: "flooded", 3: "flooded", 4: "flooded"},
            hazard_narrative="Intersects genuine EMSR718 flooded turlough margin near Curraghboy!",
        ),
        TacticalEdgeDefinition(
            id="em-south-eastridge", from_node="south_basin", to_node="east_ridge",
            label="Curraghboy → Knockcroghery Ridge", distance_km=4.0, travel_time_min=6, fuel_cost=2,
            geometry=_line([[-8.148, 53.474], [-8.090, 53.484]]),
            hazard_by_phase={1: "clear", 2: "clear", 3: "clear", 4: "clear"},
        ),
        TacticalEdgeDefinition(
            id="em-eastridge-ballaghe", from_node="east_ridge", to_node="ballagh_e",
            label="Knockcroghery → Ballagh East", distance_km=1.4, travel_time_min=3, fuel_cost=1,
            geometry=_line([[-8.090, 53.484], [-8.095, 53.492]]),
            hazard_by_phase={1: "clear", 2: "clear", 3: "clear", 4: "clear"},
        ),
        # Real OUTSIDE_COVERAGE eastern approach toward Athlone
        TacticalEdgeDefinition(
            id="em-eastridge-athlone", from_node="east_ridge", to_node="athlone_out",
            label="Knockcroghery → Athlone Approach", distance_km=3.8, travel_time_min=6, fuel_cost=2,
            geometry=_line([[-8.090, 53.484], [-8.040, 53.498]]),
            hazard_by_phase={1: "clear", 2: "clear", 3: "clear", 4: "clear"},
        ),
        TacticalEdgeDefinition(
            id="em-athlone-lecarrow", from_node="athlone_out", to_node="lecarrow",
            label="Athlone Approach → Lecarrow", distance_km=3.4, travel_time_min=5, fuel_cost=1,
            geometry=_line([[-8.040, 53.498], [-8.078, 53.516]]),
            hazard_by_phase={1: "clear", 2: "clear", 3: "clear", 4: "clear"},
        ),
    ]

    dispatches: list[TacticalDispatchDefinition] = []
    if ev_cems is not None:
        dispatches.append(
            TacticalDispatchDefinition(
                id="d-m0-real-cems",
                title="GENUINE: Copernicus EMSR718 COSMO-SkyMed SAR",
                sender="Copernicus EMS Rapid Mapping (© European Union, 2024)",
                category="satellite_imagery",
                arrives_at_phase=1,
                reported_timestamp="2024-04-15T06:02:08Z",
                body=(
                    "Genuine archived EMSR718_AOI02_DEL_MONIT01_v2 SAR flood delineation (~2h prior to "
                    "08:00 UTC replay time). Preserves unmodified SHA-256 checksum and AOI02 coverage boundary."
                ),
                affected_edge_ids=["em-ballaghw-ballaghe", "em-rahara-south", "em-ballaghw-fourroads"],
                is_eip_evidence=True,
                evidence_record=ev_cems,
                valid_stamps=["accept"],
                canonical_stamp="accept",
                verification_explanation="Genuine (<24h) Copernicus EMSR718 direct SAR flood extent — primary spatial evidence.",
                is_critical_warning=True,
            )
        )
    if ev_gsi is not None:
        dispatches.append(
            TacticalDispatchDefinition(
                id="d-m0-real-gsi",
                title="GENUINE: GSI Lough Funshinagh Gauge (69.37 mAOD)",
                sender="Geological Survey Ireland (GSI_11_Lough_Funshinagh)",
                category="hydrometric_gauge",
                arrives_at_phase=1,
                reported_timestamp="2024-04-15T06:00:00Z",
                body=(
                    "Genuine archived groundwater stage reading of 69.37 mAOD on 15 April 2024 "
                    "(above historical 95th percentile). Independent in-situ contextual sensor."
                ),
                affected_edge_ids=["em-ballaghw-ballaghe"],
                is_eip_evidence=True,
                evidence_record=ev_gsi,
                valid_stamps=["accept"],
                canonical_stamp="accept",
                verification_explanation="Genuine independent GSI hydrometric observation — indirect contextual confirmation of elevated water.",
                is_critical_warning=True,
            )
        )
    if ev_met is not None:
        dispatches.append(
            TacticalDispatchDefinition(
                id="d-m0-real-met",
                title="GENUINE: Met Éireann Mt Dillon Rainfall (6.1 mm/day)",
                sender="Met Éireann Synoptic Archive (Station 1975)",
                category="meteorological_station",
                arrives_at_phase=1,
                reported_timestamp="2024-04-15T00:00:00Z",
                body=(
                    "Genuine archived daily precipitation at Mount Dillon (6.1 mm/day). Independent "
                    "regional meteorological context (does not alone prove specific road inundation)."
                ),
                affected_edge_ids=[],
                is_eip_evidence=True,
                evidence_record=ev_met,
                valid_stamps=["accept"],
                canonical_stamp="accept",
                verification_explanation="Genuine independent Met Éireann rainfall observation — indirect contextual evidence.",
            )
        )

    dispatches.append(
        TacticalDispatchDefinition(
            id="d-m0-synth-rumor",
            title="SIMULATED TRAP: Unverified Post 'Ballagh East Open'",
            sender="@roscommon_rumor (Synthetic Exercise Trap)",
            category="social_media",
            arrives_at_phase=1,
            reported_timestamp="2024-04-15T07:45:00Z",
            body=(
                "'Heard Ballagh East basin road is clear this morning — straight shot to Lecarrow!' "
                "(Simulated unverified post with zero provenance or photo metadata.)"
            ),
            affected_edge_ids=["em-ballaghw-ballaghe"],
            is_eip_evidence=False,
            overlay_geometry=_point(-8.118, 53.493),
            valid_stamps=["flag_unverified"],
            canonical_stamp="flag_unverified",
            verification_explanation="Unverified rumor directly contradicted by the genuine Copernicus EMSR718 COSMO-SkyMed SAR flood extent.",
        )
    )

    return TacticalMissionDefinition(
        id="mission-000",
        code="REAL DATA · EMSR718",
        title="Lough Funshinagh (Apr 2024)",
        subtitle="Historical Replay · Genuine Copernicus + GSI + Met Éireann",
        mode="historical_replay",
        mode_label="Real Data Replay",
        location_label="Lough Funshinagh, Co. Roscommon (Genuine EMSR718)",
        vehicle_name="Regional Aid Convoy (Simulated)",
        mission_time_utc=mission_time,
        historical_replay=True,
        time_budget_min=34,
        starting_fuel=12,
        starting_drones=2,
        phase_thresholds_min=[0, 12, 22, 30],
        briefing=(
            "HISTORICAL REPLAY EXERCISE: Navigate simulated aid corridors from Rahara Village to "
            "Lecarrow using the GENUINE archived 15 April 2024 Copernicus EMSR718 COSMO-SkyMed flood "
            "extent, GSI groundwater gauge (69.37 mAOD), and Met Éireann rainfall (6.1 mm/day)."
        ),
        lesson="Combining three genuinely independent sources (SAR satellite + GSI gauge + Met Éireann) exposes flooded turlough crossings while proving why unverified rumors must be rejected.",
        origin_node_id="rahara",
        destination_node_id="lecarrow",
        nodes=nodes,
        edges=edges,
        dispatches=dispatches,
        phase_flood_polygons={1: ev_cems.geometry, 2: ev_cems.geometry, 3: ev_cems.geometry, 4: ev_cems.geometry}
        if ev_cems and ev_cems.geometry
        else {},
    )


def _build_tactical_mission_006_subsea_cable() -> TacticalMissionDefinition:
    """MISSION 006: Cable Watch (Irish Sea Subsea Cable Patrol — Synthetic Maritime Exercise)."""
    mission_time = "2026-04-20T06:20:00Z"

    sar_cov = _poly([
        [-6.140, 53.210],
        [-5.820, 53.210],
        [-5.820, 53.415],
        [-6.140, 53.415],
        [-6.140, 53.210],
    ])
    full_cov = _poly([
        [-6.150, 53.200],
        [-5.810, 53.200],
        [-5.810, 53.420],
        [-6.150, 53.420],
        [-6.150, 53.200],
    ])

    # Expanding dark-vessel anchor-drag & exclusion zone over central Dublin–Holyhead trunk
    drag_p1 = _poly([[-6.012, 53.306], [-5.944, 53.306], [-5.944, 53.340], [-6.012, 53.340], [-6.012, 53.306]])
    drag_p2 = _poly([[-6.018, 53.300], [-5.938, 53.300], [-5.938, 53.346], [-6.018, 53.346], [-6.018, 53.300]])
    drag_p3 = _poly([[-6.024, 53.296], [-5.934, 53.296], [-5.934, 53.350], [-6.024, 53.350], [-6.024, 53.296]])

    def _maritime_sar(eid: str, prod: str, obs: str, poly: dict) -> Evidence:
        return Evidence.model_validate({
            "id": eid,
            "source": "synthetic_copernicus_sentinel1_maritime",
            "product_id": prod,
            "observed_at": obs,
            "available_at": obs,
            "retrieved_at": mission_time,
            "kind": "flood_extent",
            "geometry": poly,
            "coverage": sar_cov,
            "attributes": {
                "sensor_name": "Synthetic Sentinel-1A IW Maritime SAR Vessel/Hazard Mask",
                "evidence_role": "direct_spatial",
            },
            "provenance": {
                "original_source": "Copernicus Sentinel-1A Maritime Pass (Irish Sea Synthetic)",
                "publishing_organisation": "Irish Sea Maritime SAR Cell (Synthetic)",
                "upstream_datasets": [prod],
                "derived_from": [],
                "measurement_method": "C-band SAR dark-vessel & anchor-drag exclusion zone",
                "shared_dependencies": [],
            },
            "authentication": "unknown",
            "limitations": [
                "Synthetic maritime exercise: SAR exclusion zone marks uncooperative vessel drag risk; does not prove cable severance.",
            ],
            "synthetic": True,
        })

    ev_sar_1 = _maritime_sar("tac-m6-sar-p1", "SYNTH_IRISH_SEA_S1_0530Z", "2026-04-20T05:30:00Z", drag_p1)
    ev_sar_2 = _maritime_sar("tac-m6-sar-p2", "SYNTH_IRISH_SEA_S1_0630Z", "2026-04-20T06:30:00Z", drag_p2)
    ev_sar_3 = _maritime_sar("tac-m6-sar-p3", "SYNTH_IRISH_SEA_S1_0640Z", "2026-04-20T06:40:00Z", drag_p3)

    ev_stale_ais = Evidence.model_validate({
        "id": "tac-m6-stale-ais",
        "source": "synthetic_commercial_ais",
        "product_id": "SYNTH_AIS_ARCHIVE_52H",
        "observed_at": "2026-04-18T02:00:00Z",
        "available_at": "2026-04-18T03:00:00Z",
        "retrieved_at": mission_time,
        "kind": "flood_extent",
        "geometry": _poly([[-5.980, 53.318], [-5.974, 53.318], [-5.974, 53.324], [-5.980, 53.324], [-5.980, 53.318]]),
        "coverage": full_cov,
        "attributes": {"evidence_role": "direct_spatial"},
        "provenance": {
            "original_source": "Archived AIS Traffic Density Layer (52h Old)",
            "publishing_organisation": "Commercial Shipping Portal (Synthetic)",
            "upstream_datasets": ["SYNTH_AIS_ARCHIVE_52H"],
            "derived_from": [],
            "measurement_method": "Stale AIS heat map",
            "shared_dependencies": [],
        },
        "authentication": "unknown",
        "limitations": ["52 hours old — exceeds 24h freshness policy and ignores dark vessels."],
        "synthetic": True,
    })

    ev_otdr = Evidence.model_validate({
        "id": "tac-m6-otdr-km18",
        "source": "synthetic_dublin_cls_otdr",
        "product_id": "SYNTH_DUBLIN_CLS_OTDR_184",
        "observed_at": "2026-04-20T05:48:00Z",
        "available_at": "2026-04-20T05:50:00Z",
        "retrieved_at": mission_time,
        "kind": "hydrometric_water_level",
        "geometry": _point(-5.902, 53.321),
        "coverage": None,
        "attributes": {
            "station_name": "Howth / Dublin Cable Landing Station OTDR",
            "stage_maod": 6.4,
            "historical_p95_maod": 1.2,
            "attenuation_spike_db": 6.4,
            "fault_km_post": 18.4,
            "evidence_role": "indirect_contextual",
        },
        "provenance": {
            "original_source": "Dublin Transatlantic Cable Landing Station OTDR",
            "publishing_organisation": "Irish Sea Subsea Network Operations (Synthetic)",
            "upstream_datasets": ["SYNTH_CLS_OTDR_184"],
            "derived_from": [],
            "measurement_method": "1550 nm optical reflectometry attenuation spike",
            "shared_dependencies": [],
        },
        "authentication": "unknown",
        "limitations": ["Indirect optical fiber telemetry; corroborates cable stress at km 18.4."],
        "synthetic": True,
    })

    ev_spoof_buoy = Evidence.model_validate({
        "id": "tac-m6-osnma-spoof",
        "source": "synthetic_gnss_buoy_relay",
        "product_id": "SYNTH_KISH_GNSS_BUOY_TAMPERED",
        "observed_at": "2026-04-20T06:05:00Z",
        "available_at": "2026-04-20T06:06:00Z",
        "retrieved_at": mission_time,
        "kind": "flood_extent",
        "geometry": _poly([[-5.984, 53.318], [-5.978, 53.318], [-5.978, 53.322], [-5.984, 53.322], [-5.984, 53.318]]),
        "coverage": full_cov,
        "attributes": {
            "signature_check": "GALILEO_OSNMA_PENDING_LOCAL_AUDIT",
            "evidence_role": "direct_spatial",
        },
        "provenance": {
            "original_source": "Unverified Offshore GNSS Buoy Relay",
            "publishing_organisation": "Unknown VHF Relay",
            "upstream_datasets": ["SYNTH_KISH_BUOY_RELAY"],
            "derived_from": [],
            "measurement_method": "Claimed Galileo OSNMA-authenticated buoy telemetry",
            "shared_dependencies": [],
        },
        "authentication": "failed",
        "limitations": ["Run local 4-layer Galileo OSNMA cryptographic verification before trusting."],
        "synthetic": True,
    })

    nodes = [
        JunctionNode(id="howth_base", label="Howth Patrol Base", role="origin", coordinates=[-6.065, 53.385]),
        JunctionNode(id="dun_laoghaire", label="Dún Laoghaire Cable Pier", role="origin", coordinates=[-6.115, 53.298]),
        JunctionNode(id="north_channel", label="Lambay North Lane", coordinates=[-5.945, 53.395]),
        JunctionNode(id="kish_north", label="Kish Light Buoy", role="destination", coordinates=[-5.865, 53.368]),
        JunctionNode(id="mid_exclusion", label="Dark Vessel Drag Zone", coordinates=[-5.978, 53.322]),
        JunctionNode(id="kish_splice", label="Kish Bank Splice km 18.4", role="destination", coordinates=[-5.902, 53.321]),
        JunctionNode(id="bray_head", label="Bray Head Landing Buoy", coordinates=[-6.040, 53.238]),
        JunctionNode(id="codling_bank", label="Codling Bank Anchor Zone", role="destination", coordinates=[-5.940, 53.246]),
    ]

    edges = [
        # Northern clear maritime patrol corridor (Patrol Cutter LÉ Aoife)
        TacticalEdgeDefinition(
            id="m6-howth-lambay", from_node="howth_base", to_node="north_channel",
            label="Howth → Lambay North Lane", distance_km=8.2, travel_time_min=5, fuel_cost=1,
            geometry=_line([[-6.065, 53.385], [-6.005, 53.393], [-5.945, 53.395]]),
            hazard_by_phase={1: "clear", 2: "clear", 3: "clear", 4: "clear"},
        ),
        TacticalEdgeDefinition(
            id="m6-lambay-kishnorth", from_node="north_channel", to_node="kish_north",
            label="Lambay Lane → Kish Light Buoy", distance_km=6.1, travel_time_min=4, fuel_cost=1,
            geometry=_line([[-5.945, 53.395], [-5.902, 53.384], [-5.865, 53.368]]),
            hazard_by_phase={1: "clear", 2: "clear", 3: "clear", 4: "clear"},
        ),
        TacticalEdgeDefinition(
            id="m6-kishnorth-splice", from_node="kish_north", to_node="kish_splice",
            label="Kish Light Buoy → Cable Splice km 18.4", distance_km=5.8, travel_time_min=4, fuel_cost=1,
            geometry=_line([[-5.865, 53.368], [-5.882, 53.344], [-5.902, 53.321]]),
            hazard_by_phase={1: "clear", 2: "clear", 3: "clear", 4: "clear"},
        ),
        # Central shortcut straight into active dark-vessel drag hazard!
        TacticalEdgeDefinition(
            id="m6-howth-drag", from_node="howth_base", to_node="mid_exclusion",
            label="Howth Direct → Dark Vessel Drag Zone", distance_km=9.1, travel_time_min=5, fuel_cost=1,
            geometry=_line([[-6.065, 53.385], [-6.020, 53.354], [-5.978, 53.322]]),
            hazard_by_phase={1: "flooded", 2: "flooded", 3: "flooded", 4: "flooded"},
        ),
        TacticalEdgeDefinition(
            id="m6-drag-splice", from_node="mid_exclusion", to_node="kish_splice",
            label="Drag Zone → Kish Bank Splice", distance_km=5.1, travel_time_min=3, fuel_cost=1,
            geometry=_line([[-5.978, 53.322], [-5.940, 53.322], [-5.902, 53.321]]),
            hazard_by_phase={1: "flooded", 2: "flooded", 3: "flooded", 4: "flooded"},
        ),
        # Southern Cable Ship corridor with Heavy Gale Swell at Codling Bank (shallow_flood = heavy ship only!)
        TacticalEdgeDefinition(
            id="m6-pier-bray", from_node="dun_laoghaire", to_node="bray_head",
            label="Dún Laoghaire → Bray Head Buoy", distance_km=8.4, travel_time_min=5, fuel_cost=1,
            geometry=_line([[-6.115, 53.298], [-6.080, 53.266], [-6.040, 53.238]]),
            hazard_by_phase={1: "clear", 2: "clear", 3: "clear", 4: "clear"},
        ),
        TacticalEdgeDefinition(
            id="m6-bray-codling", from_node="bray_head", to_node="codling_bank",
            label="Bray Head → Codling Bank (Heavy Gale Swell)", distance_km=6.8, travel_time_min=5, fuel_cost=1,
            geometry=_line([[-6.040, 53.238], [-5.990, 53.241], [-5.940, 53.246]]),
            hazard_by_phase={1: "shallow_flood", 2: "shallow_flood", 3: "shallow_flood", 4: "shallow_flood"},
        ),
        TacticalEdgeDefinition(
            id="m6-codling-splice", from_node="codling_bank", to_node="kish_splice",
            label="Codling Bank → Kish Bank Splice", distance_km=8.7, travel_time_min=5, fuel_cost=1,
            geometry=_line([[-5.940, 53.246], [-5.920, 53.284], [-5.902, 53.321]]),
            hazard_by_phase={1: "clear", 2: "clear", 3: "clear", 4: "clear"},
        ),
    ]

    units = [
        UnitDefinition(
            id="cutter-1",
            name="Patrol Cutter LÉ Aoife",
            vehicle_class="van",
            icon="⚓",
            starting_node_id="howth_base",
            starting_fuel=10,
            can_ford_shallow_flood=False,
        ),
        UnitDefinition(
            id="cable-ship",
            name="Cable Ship Wave Sentinel",
            vehicle_class="rescue_4x4",
            icon="⛵",
            starting_node_id="dun_laoghaire",
            starting_fuel=10,
            can_ford_shallow_flood=True,
        ),
    ]

    distress_calls = [
        DistressCallDefinition(
            id="alert-kish",
            code="ALERT #1",
            title="Kish Bank Cable Splice (km 18.4)",
            target_node_id="kish_splice",
            arrives_at_phase=1,
            deadline_min=36,
            summary="Dublin CLS OTDR reports +6.4 dB optical stress at km 18.4 beside dark vessel SAR target.",
        ),
        DistressCallDefinition(
            id="alert-codling",
            code="ALERT #2",
            title="Codling Bank Anchor Zone (Heavy Swell)",
            target_node_id="codling_bank",
            arrives_at_phase=1,
            deadline_min=36,
            summary="Rough gale swell over Codling Bank cable crossing — requires heavy all-weather Cable Ship.",
        ),
        DistressCallDefinition(
            id="alert-buoy",
            code="ALERT #3",
            title="Kish Light Buoy — Phase 2 Drift",
            target_node_id="kish_north",
            arrives_at_phase=2,
            deadline_min=40,
            summary="Secondary AIS blackout reported off Kish Light Buoy; inspect northern lane before dusk.",
        ),
    ]

    dispatches = [
        TacticalDispatchDefinition(
            id="d-m6-sar-vessel",
            title="Sentinel-1A Maritime SAR Dark-Vessel Pass",
            sender="Irish Sea Maritime SAR Cell (Synthetic)",
            category="satellite_imagery",
            arrives_at_phase=1,
            reported_timestamp="2026-04-20T05:30:00Z",
            body="118 m dark bulk carrier loitering at 1.4 kn over central Dublin–Holyhead trunk with zero AIS broadcast.",
            affected_edge_ids=["m6-howth-drag", "m6-drag-splice"],
            is_eip_evidence=True,
            evidence_record=ev_sar_1,
            phase_evidence_records={1: ev_sar_1, 2: ev_sar_2, 3: ev_sar_3, 4: ev_sar_3},
            valid_stamps=["accept"],
            canonical_stamp="accept",
            verification_explanation="Fresh (50m old) direct Sentinel-1 SAR vessel/drag mask — valid primary evidence.",
            is_critical_warning=True,
        ),
        TacticalDispatchDefinition(
            id="d-m6-otdr-km18",
            title="Dublin CLS OTDR Fiber Attenuation Spike (km 18.4)",
            sender="Irish Sea Subsea Network Operations",
            category="hydrometric_gauge",
            arrives_at_phase=1,
            reported_timestamp="2026-04-20T05:48:00Z",
            body="Coherent 1550 nm OTDR measured +6.4 dB optical backscatter stress at km 18.4 (Kish Bank Splice).",
            affected_edge_ids=["m6-kishnorth-splice"],
            is_eip_evidence=True,
            evidence_record=ev_otdr,
            valid_stamps=["accept"],
            canonical_stamp="accept",
            verification_explanation="Independent terrestrial cable landing station OTDR telemetry corroborating Kish Bank interference.",
        ),
        TacticalDispatchDefinition(
            id="d-m6-osnma-spoof",
            title="Offshore GNSS Buoy Relay — 'Central Lane Clear'",
            sender="Unknown VHF Relay",
            category="automated_sensor",
            arrives_at_phase=1,
            reported_timestamp="2026-04-20T06:05:00Z",
            body="Claimed Galileo-authenticated buoy broadcast reporting zero vessel hazards in the central Dublin–Holyhead drag zone. Run local 4-layer Galileo OSNMA verification!",
            affected_edge_ids=["m6-howth-drag"],
            is_eip_evidence=True,
            evidence_record=ev_spoof_buoy,
            valid_stamps=["flag_unverified"],
            canonical_stamp="flag_unverified",
            verification_explanation="Local 4-layer Galileo OSNMA audit caught a 1-bit ephemeris tamper (HMAC-SHA-256 mismatch) — spoofed relay rejected!",
            osnma_check_mode="tampered",
        ),
        TacticalDispatchDefinition(
            id="d-m6-stale-ais",
            title="Commercial AIS Traffic Chart — 'Corridor Nominal'",
            sender="Commercial Shipping Portal",
            category="satellite_imagery",
            arrives_at_phase=1,
            reported_timestamp="2026-04-18T02:00:00Z",
            body="Automated shipping traffic heat map reporting light fishing traffic and clear passage across Kish Bank.",
            affected_edge_ids=["m6-howth-drag"],
            is_eip_evidence=True,
            evidence_record=ev_stale_ais,
            valid_stamps=["flag_stale"],
            canonical_stamp="flag_stale",
            verification_explanation="Observed 2026-04-18T02:00:00Z — 52 hours old (>24h EIP freshness policy) and blind to AIS-dark ships.",
        ),
    ]

    return TacticalMissionDefinition(
        id="mission-006",
        code="MISSION 006",
        title="Cable Watch",
        subtitle="Maritime · Irish Sea Subsea Cable Patrol & Galileo OSNMA",
        mode="coordinator",
        mode_label="Maritime",
        location_label="Irish Sea — Dublin / Kish Bank Corridor (Synthetic)",
        vehicle_name="2-Ship Maritime Patrol (Cutter + Cable Ship)",
        mission_time_utc=mission_time,
        time_budget_min=38,
        starting_fuel=10,
        starting_drones=2,
        briefing=(
            "Protect the Dublin–Holyhead transatlantic subsea fiber corridor during an Irish Sea squall. "
            "Verify Sentinel-1 SAR dark-vessel detections, terrestrial OTDR fiber alerts, and audit a suspicious "
            "GNSS buoy relay with local 4-layer Galileo OSNMA before routing Patrol Cutter LÉ Aoife (calm lanes) "
            "and heavy Cable Ship Wave Sentinel (capable of rough Codling Bank swell)."
        ),
        lesson=(
            "Protecting subsea cables requires fusing independent space & terrestrial evidence — SAR sees AIS-dark "
            "vessels, OTDR corroborates physical cable stress, and local Galileo OSNMA catches spoofed maritime GNSS relays."
        ),
        origin_node_id="howth_base",
        destination_node_id="kish_splice",
        nodes=nodes,
        edges=edges,
        dispatches=dispatches,
        phase_flood_polygons={1: drag_p1, 2: drag_p2, 3: drag_p3, 4: drag_p3},
        units=units,
        distress_calls=distress_calls,
    )


_TACTICAL_MISSIONS: dict[str, TacticalMissionDefinition] = {
    m.id: m
    for m in (
        _build_tactical_mission_000_emsr718(),
        _build_tactical_mission_001(),
        _build_tactical_mission_002(),
        _build_tactical_mission_003(),
        _build_tactical_mission_004(),
        _build_tactical_mission_005(),
        _build_tactical_mission_006_subsea_cable(),
    )
}


def list_tactical_missions() -> list[TacticalMissionSummary]:
    today_seed = default_daily_seed()
    daily = generate_daily_mission(today_seed)
    all_missions = [daily, *_TACTICAL_MISSIONS.values()]
    return [
        TacticalMissionSummary(
            id=m.id,
            code=m.code,
            title=m.title,
            subtitle=m.subtitle,
            mode=m.mode,
            mode_label=m.mode_label,
            location_label=m.location_label,
            vehicle_name=m.vehicle_name,
            time_budget_min=m.time_budget_min,
            junction_count=len(m.nodes),
            road_count=len(m.edges),
            unit_count=max(1, len(m.units)),
            historical_replay=m.historical_replay,
            synthetic=not m.historical_replay,
        )
        for m in all_missions
    ]


def get_tactical_mission(mission_id: str) -> TacticalMissionDefinition | None:
    if mission_id == "daily":
        return generate_daily_mission(default_daily_seed())
    if mission_id.startswith("daily-"):
        seed = mission_id.removeprefix("daily-").strip()
        return generate_daily_mission(seed or default_daily_seed())
    return _TACTICAL_MISSIONS.get(mission_id)
