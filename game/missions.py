"""Three hand-authored synthetic CriticalLink training missions.

All coordinates, emergency overlays, travel times, and evidence items are explicitly synthetic
(`synthetic=True`) and strictly isolated from operational EIP evidence stores.
"""

from __future__ import annotations

from core.models import Evidence
from game.models import (
    MapMarker,
    MissionDefinition,
    MissionEvidenceItem,
    MissionRouteOption,
    PublicEvidenceTeaser,
    PublicMissionSummary,
    PublicMissionView,
    PublicRouteOption,
)


def _poly(coords: list[list[float]]) -> dict:
    return {"type": "Polygon", "coordinates": [coords]}


def _line(coords: list[list[float]]) -> dict:
    return {"type": "LineString", "coordinates": coords}


def _point(lon: float, lat: float) -> dict:
    return {"type": "Point", "coordinates": [lon, lat]}


def _build_mission_001() -> MissionDefinition:
    """Mission 001: The Last Delivery (Lifeline Mode) — directly implements gamePRD §2."""
    # Synthetic valley centred near [-8.12, 53.49]
    claimed_at = "2026-04-15T10:00:00Z"

    # Recent SAR satellite covers Routes A and B, intentionally EXCLUDES Route C (south)
    recent_coverage = _poly(
        [
            [-8.165, 53.484],
            [-8.065, 53.484],
            [-8.065, 53.528],
            [-8.165, 53.528],
            [-8.165, 53.484],
        ]
    )
    # Flood polygon directly intersects Route A along the river valley [53.492]
    recent_flood = _poly(
        [
            [-8.132, 53.487],
            [-8.100, 53.487],
            [-8.100, 53.498],
            [-8.132, 53.498],
            [-8.132, 53.487],
        ]
    )

    # Historical satellite (54 hours old -> OBSERVATION_STALE in EIP) covers whole valley,
    # with only a tiny pre-storm pond far from routes — luring players who don't check timestamps!
    historical_coverage = _poly(
        [
            [-8.170, 53.462],
            [-8.060, 53.462],
            [-8.060, 53.530],
            [-8.170, 53.530],
            [-8.170, 53.462],
        ]
    )
    historical_pond = _poly(
        [
            [-8.120, 53.494],
            [-8.114, 53.494],
            [-8.114, 53.497],
            [-8.120, 53.497],
            [-8.120, 53.494],
        ]
    )

    ev_recent_sar = Evidence.model_validate(
        {
            "id": "game-m001-recent-sar",
            "source": "synthetic_copernicus_ems",
            "product_id": "SYNTH_SAR_GLENBAWN_T2H",
            "observed_at": "2026-04-15T08:00:00Z",
            "available_at": "2026-04-15T09:15:00Z",
            "retrieved_at": "2026-04-15T09:30:00Z",
            "kind": "flood_extent",
            "geometry": recent_flood,
            "coverage": recent_coverage,
            "attributes": {
                "sensor_name": "Synthetic SAR-X",
                "evidence_role": "direct_spatial",
            },
            "provenance": {
                "original_source": "Synthetic SAR-X Pass 08:00Z",
                "publishing_organisation": "Synthetic Emergency Mapping Exercise",
                "upstream_datasets": ["SYNTH_SARX_20260415_0800"],
                "derived_from": [],
                "measurement_method": "Synthetic SAR flood delineation",
                "shared_dependencies": [],
            },
            "authentication": "unknown",
            "limitations": [
                "Synthetic exercise overlay; southern valley lies outside this swath footprint."
            ],
            "synthetic": True,
        }
    )

    ev_historical_sat = Evidence.model_validate(
        {
            "id": "game-m001-historical-baseline",
            "source": "synthetic_optical_archive",
            "product_id": "SYNTH_OPTICAL_BASELINE_54H",
            "observed_at": "2026-04-13T04:00:00Z",
            "available_at": "2026-04-13T08:00:00Z",
            "retrieved_at": "2026-04-15T09:00:00Z",
            "kind": "flood_extent",
            "geometry": historical_pond,
            "coverage": historical_coverage,
            "attributes": {
                "sensor_name": "Synthetic Optical Archive",
                "evidence_role": "direct_spatial",
            },
            "provenance": {
                "original_source": "Synthetic Optical Pass 54h prior",
                "publishing_organisation": "Synthetic Archive Exercise",
                "upstream_datasets": ["SYNTH_OPT_20260413_0400"],
                "derived_from": [],
                "measurement_method": "Pre-storm optical water mask",
                "shared_dependencies": [],
            },
            "authentication": "unknown",
            "limitations": [
                "Acquired 54 hours before the current emergency — exceeds 24-hour freshness policy."
            ],
            "synthetic": True,
        }
    )

    ev_gauge = Evidence.model_validate(
        {
            "id": "game-m001-south-gauge",
            "source": "synthetic_hydrometric_network",
            "product_id": "SYNTH_GAUGE_SOUTH_CULVERT",
            "observed_at": "2026-04-15T09:00:00Z",
            "available_at": "2026-04-15T09:10:00Z",
            "retrieved_at": "2026-04-15T09:20:00Z",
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
                "original_source": "Synthetic Culvert Stage Logger #04",
                "publishing_organisation": "Synthetic River Watch Exercise",
                "upstream_datasets": ["SYNTH_GAUGE_04_20260415"],
                "derived_from": [],
                "measurement_method": "In-situ pressure transducer",
                "shared_dependencies": [],
            },
            "authentication": "unknown",
            "limitations": [
                "Indirect contextual gauge only — does not directly map road surface inundation."
            ],
            "synthetic": True,
        }
    )

    return MissionDefinition(
        id="mission-001",
        code="MISSION 001",
        title="The Last Delivery",
        subtitle="Essential medical supplies · Fictional exercise",
        mode="lifeline",
        mode_label="Lifeline",
        location_label="Glenbawn Floodplain (Synthetic)",
        claimed_at=claimed_at,
        time_budget_min=32,
        briefing=(
            "Severe overnight flooding has isolated the East Relief Centre. You must deliver "
            "cold-chain insulin and trauma kits from West Depot within 32 simulated minutes. "
            "Inspect available evidence carefully before committing to a route."
        ),
        objective="Select the most reliable route to deliver essential medical supplies safely.",
        lesson="The shortest route is not necessarily the safest route — and missing or stale imagery is never proof of safety.",
        origin=MapMarker(label="West Medical Depot", role="origin", coordinates=[-8.155, 53.492]),
        destination=MapMarker(
            label="East Relief Centre", role="destination", coordinates=[-8.075, 53.492]
        ),
        routes=[
            MissionRouteOption(
                id="route-a",
                short_label="Route A",
                label="Route A — Valley Bridge Direct",
                distance_km=8.0,
                travel_time_min=12,
                resource_cost=3,
                summary="Fastest direct road along the valley floor (8 km · 12 min).",
                geometry=_line(
                    [
                        [-8.155, 53.492],
                        [-8.130, 53.492],
                        [-8.105, 53.492],
                        [-8.075, 53.492],
                    ]
                ),
                ground_truth_outcome="flooded_hazard",
                ground_truth_narrative=(
                    "Valley Bridge was submerged under 0.7 m of fast-moving floodwater — exactly where "
                    "the fresh 08:00 UTC SAR satellite detected active flood overlap. The viral social "
                    "media post claiming it was clear had been reposted from yesterday afternoon."
                ),
                safety_score_raw=10,
                mission_completed=False,
            ),
            MissionRouteOption(
                id="route-b",
                short_label="Route B",
                label="Route B — North Ridge Bypass",
                distance_km=12.0,
                travel_time_min=19,
                resource_cost=5,
                summary="Longer upland detour across higher ground (12 km · 19 min).",
                geometry=_line(
                    [
                        [-8.155, 53.492],
                        [-8.145, 53.514],
                        [-8.115, 53.520],
                        [-8.085, 53.513],
                        [-8.075, 53.492],
                    ]
                ),
                ground_truth_outcome="passable_clear",
                ground_truth_narrative=(
                    "North Ridge Bypass stayed well above floodwaters and delivered the medical "
                    "supplies intact. Fresh SAR satellite coverage enclosed the entire route with "
                    "no mapped overlap (remembering that no mapped overlap warrants caution, not blind certainty)."
                ),
                safety_score_raw=100,
                mission_completed=True,
            ),
            MissionRouteOption(
                id="route-c",
                short_label="Route C",
                label="Route C — South Culvert Lane",
                distance_km=10.0,
                travel_time_min=16,
                resource_cost=4,
                summary="Mid-length southern rural road through low farmland (10 km · 16 min).",
                geometry=_line(
                    [
                        [-8.155, 53.492],
                        [-8.140, 53.473],
                        [-8.115, 53.469],
                        [-8.088, 53.474],
                        [-8.075, 53.492],
                    ]
                ),
                ground_truth_outcome="unknown_risk_hazard",
                ground_truth_narrative=(
                    "South Culvert Lane lay outside the fresh SAR swath footprint (EIP: OUTSIDE_COVERAGE) "
                    "and only appeared clear on a 54-hour-old historical baseline. Rising river stage "
                    "at the nearby gauge warned of elevated regional water; the culvert washed out mid-route."
                ),
                safety_score_raw=25,
                mission_completed=False,
            ),
        ],
        evidence_items=[
            MissionEvidenceItem(
                id="game-m001-recent-sar",
                title="Recent SAR Satellite Pass (08:00 UTC)",
                source_category="recent_satellite",
                source_category_label="Recent satellite observation",
                inspection_cost_min=4,
                teaser="Synthetic SAR flood delineation acquired 2 hours ago covering central & north valley.",
                detail=(
                    "Fresh 08:00 UTC SAR flood mask (within 24h EIP window). Documented swath encloses "
                    "Route A and Route B, showing direct flood overlap across Route A's valley floor "
                    "and no mapped overlap along Route B's northern ridge. Route C lies outside swath coverage."
                ),
                reliability_note=(
                    "Strong direct environmental evidence within policy freshness window, but note "
                    "its coverage boundary excludes the southern lane."
                ),
                key_verification=True,
                is_eip_evidence=True,
                affected_route_ids=["route-a", "route-b", "route-c"],
                evidence_record=ev_recent_sar,
            ),
            MissionEvidenceItem(
                id="game-m001-historical-baseline",
                title="Historical Satellite Baseline (54h ago)",
                source_category="historical_satellite",
                source_category_label="Historical satellite imagery",
                inspection_cost_min=2,
                teaser="Pre-storm optical satellite image covering the full valley from 2 days ago.",
                detail=(
                    "Optical water mask acquired 54 hours ago before peak rainfall. EIP marks this "
                    "observation OBSERVATION_STALE (>24h): useful baseline context, but it cannot "
                    "verify current road conditions."
                ),
                reliability_note=(
                    "Outdated baseline (>24h): EIP refuses to treat stale imagery as current evidence."
                ),
                key_verification=False,
                is_eip_evidence=True,
                affected_route_ids=["route-a", "route-b", "route-c"],
                evidence_record=ev_historical_sat,
            ),
            MissionEvidenceItem(
                id="game-m001-south-gauge",
                title="South Culvert Hydrometric Gauge",
                source_category="hydrometric_gauge",
                source_category_label="Hydrometric gauge (indirect)",
                inspection_cost_min=3,
                teaser="In-situ water level telemetry recorded 1 hour ago near the southern farmland road.",
                detail=(
                    "Recorded stage 71.4 mAOD — well above historical 95th percentile (68.5 mAOD). "
                    "EIP classifies this as indirect contextual support (CONTEXTUAL_WATER_LEVEL_ELEVATED): "
                    "it warns of heightened flood conditions near Route C without proving road inundation alone."
                ),
                reliability_note=(
                    "Independent in-situ contextual sensor. Combined with missing SAR coverage on Route C, "
                    "it underscores that unknown conditions are not safe conditions."
                ),
                key_verification=True,
                is_eip_evidence=True,
                affected_route_ids=["route-c"],
                evidence_record=ev_gauge,
            ),
            MissionEvidenceItem(
                id="game-m001-social-post",
                title="Social Media Post: 'Valley Road Open'",
                source_category="social_media",
                source_category_label="Social media report",
                inspection_cost_min=2,
                teaser="Unverified local post claiming cars just crossed Valley Bridge without trouble.",
                detail=(
                    "Unverified social post with no timestamped media or verifiable geolocation. "
                    "Metadata timestamps suggest the photo may have been taken the previous afternoon. "
                    "Never trust an unverified post over fresh direct satellite conflict."
                ),
                reliability_note=(
                    "Requires verification — unauthenticated social reports cannot override direct satellite evidence."
                ),
                key_verification=False,
                is_eip_evidence=False,
                affected_route_ids=["route-a"],
                overlay_geometry=_point(-8.116, 53.493),
            ),
        ],
    )


def _build_mission_002() -> MissionDefinition:
    """Mission 002: Fog of Reports (Investigator Mode) — shared upstream lineage + official closure."""
    claimed_at = "2026-04-16T14:00:00Z"

    full_cov = _poly(
        [
            [-8.260, 53.395],
            [-8.140, 53.395],
            [-8.140, 53.465],
            [-8.260, 53.465],
            [-8.260, 53.395],
        ]
    )
    east_flood = _poly(
        [
            [-8.190, 53.418],
            [-8.162, 53.418],
            [-8.162, 53.442],
            [-8.190, 53.442],
            [-8.190, 53.418],
        ]
    )
    stale_small_pool = _poly(
        [
            [-8.202, 53.428],
            [-8.196, 53.428],
            [-8.196, 53.433],
            [-8.202, 53.433],
            [-8.202, 53.428],
        ]
    )

    # Two derived stale maps sharing the EXACT same upstream Sentinel-1 pass -> EIP flags shared_dependencies_detected!
    ev_derived_1 = Evidence.model_validate(
        {
            "id": "game-m002-derived-map-1",
            "source": "synthetic_analytics_vendor_a",
            "product_id": "SYNTH_S1_REPROCESS_A_36H",
            "observed_at": "2026-04-15T02:00:00Z",
            "available_at": "2026-04-15T05:00:00Z",
            "retrieved_at": "2026-04-16T13:00:00Z",
            "kind": "flood_extent",
            "geometry": stale_small_pool,
            "coverage": full_cov,
            "attributes": {"evidence_role": "direct_spatial"},
            "provenance": {
                "original_source": "Synthetic Sentinel-1A Pass 36h ago",
                "publishing_organisation": "Vendor Alpha Flood Map (Synthetic)",
                "upstream_datasets": ["SYNTH_S1A_IW_20260415_0200"],
                "derived_from": [],
                "measurement_method": "Derived SAR classification",
                "shared_dependencies": ["SYNTH_S1A_IW_20260415_0200"],
            },
            "authentication": "unknown",
            "limitations": ["Stale 36h-old upstream pass; shares lineage with Vendor Beta mirror."],
            "synthetic": True,
        }
    )

    ev_derived_2 = Evidence.model_validate(
        {
            "id": "game-m002-derived-map-2",
            "source": "synthetic_analytics_vendor_b",
            "product_id": "SYNTH_S1_MIRROR_B_36H",
            "observed_at": "2026-04-15T02:00:00Z",
            "available_at": "2026-04-15T06:00:00Z",
            "retrieved_at": "2026-04-16T13:05:00Z",
            "kind": "flood_extent",
            "geometry": stale_small_pool,
            "coverage": full_cov,
            "attributes": {"evidence_role": "direct_spatial"},
            "provenance": {
                "original_source": "Synthetic Sentinel-1A Pass 36h ago",
                "publishing_organisation": "Vendor Beta Portal (Synthetic)",
                "upstream_datasets": ["SYNTH_S1A_IW_20260415_0200"],
                "derived_from": ["game-m002-derived-map-1"],
                "measurement_method": "Re-hosted SAR flood mask",
                "shared_dependencies": ["SYNTH_S1A_IW_20260415_0200"],
            },
            "authentication": "unknown",
            "limitations": [
                "Derived copy of Vendor Alpha map — NOT independent corroboration."
            ],
            "synthetic": True,
        }
    )

    ev_fresh_csg = Evidence.model_validate(
        {
            "id": "game-m002-fresh-csg",
            "source": "synthetic_copernicus_ems",
            "product_id": "SYNTH_CSG_CARRICKFORD_T1H",
            "observed_at": "2026-04-16T13:00:00Z",
            "available_at": "2026-04-16T13:30:00Z",
            "retrieved_at": "2026-04-16T13:45:00Z",
            "kind": "flood_extent",
            "geometry": east_flood,
            "coverage": full_cov,
            "attributes": {"evidence_role": "direct_spatial"},
            "provenance": {
                "original_source": "Synthetic COSMO-SkyMed Pass 13:00Z",
                "publishing_organisation": "Synthetic Rapid Mapping Cell",
                "upstream_datasets": ["SYNTH_CSG_20260416_1300"],
                "derived_from": [],
                "measurement_method": "High-res X-band SAR extraction",
                "shared_dependencies": [],
            },
            "authentication": "unknown",
            "limitations": ["Synthetic exercise flood extent; does not detect structural bridge closures."],
            "synthetic": True,
        }
    )

    ev_rainfall = Evidence.model_validate(
        {
            "id": "game-m002-met-station",
            "source": "synthetic_met_network",
            "product_id": "SYNTH_MET_WEST_UPLAND",
            "observed_at": "2026-04-16T12:30:00Z",
            "available_at": "2026-04-16T13:00:00Z",
            "retrieved_at": "2026-04-16T13:20:00Z",
            "kind": "meteorological_rainfall",
            "geometry": _point(-8.235, 53.438),
            "coverage": None,
            "attributes": {
                "rain_mm": 1.2,
                "cumulative_5day_rain_mm": 8.4,
                "evidence_role": "indirect_contextual",
            },
            "provenance": {
                "original_source": "Synthetic Upland Weather Station #12",
                "publishing_organisation": "Synthetic Met Exercise",
                "upstream_datasets": ["SYNTH_MET_12_20260416"],
                "derived_from": [],
                "measurement_method": "Tipping-bucket rain gauge",
                "shared_dependencies": [],
            },
            "authentication": "unknown",
            "limitations": ["Regional rainfall is indirect context only, not proof of road safety."],
            "synthetic": True,
        }
    )

    return MissionDefinition(
        id="mission-002",
        code="MISSION 002",
        title="Fog of Reports",
        subtitle="Conflicting intel & derived maps · Fictional exercise",
        mode="investigator",
        mode_label="Investigator",
        location_label="Carrickford Basin (Synthetic)",
        claimed_at=claimed_at,
        time_budget_min=36,
        briefing=(
            "Backup generator parts must reach North Substation within 36 simulated minutes. "
            "Multiple conflicting reports are circulating: two third-party maps appear to agree, "
            "eyewitnesses contradict each other at the town bridge, and a fresh satellite pass just arrived."
        ),
        objective="Separate independent, authoritative evidence from correlated or conflicting reports.",
        lesson="Derived maps sharing an upstream acquisition are not independent corroboration — and satellite water masks cannot replace official structural closures.",
        origin=MapMarker(label="South Works Yard", role="origin", coordinates=[-8.200, 53.405]),
        destination=MapMarker(
            label="North Substation", role="destination", coordinates=[-8.200, 53.456]
        ),
        routes=[
            MissionRouteOption(
                id="route-a",
                short_label="Route A",
                label="Route A — Town Stone Bridge",
                distance_km=7.0,
                travel_time_min=11,
                resource_cost=2,
                summary="Shortest straight shot through central Carrickford (7 km · 11 min).",
                geometry=_line(
                    [
                        [-8.200, 53.405],
                        [-8.200, 53.430],
                        [-8.200, 53.456],
                    ]
                ),
                ground_truth_outcome="closed_blocked",
                ground_truth_narrative=(
                    "Even though SAR imagery showed no standing water on the bridge deck, the County "
                    "Council had issued an authoritative structural closure due to pier scour. "
                    "Satellite water extent alone never detects non-flood structural hazards!"
                ),
                safety_score_raw=15,
                mission_completed=False,
            ),
            MissionRouteOption(
                id="route-b",
                short_label="Route B",
                label="Route B — East Causeway",
                distance_km=9.5,
                travel_time_min=15,
                resource_cost=4,
                summary="Eastern bypass across the lowland causeway (9.5 km · 15 min).",
                geometry=_line(
                    [
                        [-8.200, 53.405],
                        [-8.175, 53.416],
                        [-8.172, 53.435],
                        [-8.180, 53.450],
                        [-8.200, 53.456],
                    ]
                ),
                ground_truth_outcome="flooded_hazard",
                ground_truth_narrative=(
                    "The two third-party maps looked like 'two sources agreeing' that East Causeway "
                    "was dry, but EIP exposed both as stale (36h) products derived from the same upstream "
                    "Sentinel-1 pass. The fresh 13:00 UTC COSMO-SkyMed pass revealed active flood overlap."
                ),
                safety_score_raw=10,
                mission_completed=False,
            ),
            MissionRouteOption(
                id="route-c",
                short_label="Route C",
                label="Route C — West Upland Link",
                distance_km=11.5,
                travel_time_min=18,
                resource_cost=5,
                summary="Western hillside road climbing above the basin (11.5 km · 18 min).",
                geometry=_line(
                    [
                        [-8.200, 53.405],
                        [-8.232, 53.418],
                        [-8.240, 53.436],
                        [-8.228, 53.450],
                        [-8.200, 53.456],
                    ]
                ),
                ground_truth_outcome="passable_clear",
                ground_truth_narrative=(
                    "West Upland Link avoided both the structurally closed bridge and the flooded "
                    "east causeway. Fresh direct SAR imagery enclosed the entire route with no mapped "
                    "overlap, alongside an independent low-rainfall upland weather station."
                ),
                safety_score_raw=100,
                mission_completed=True,
            ),
        ],
        evidence_items=[
            MissionEvidenceItem(
                id="game-m002-official-closure",
                title="County Council Official Road Closure Notice",
                source_category="official_closure",
                source_category_label="Official road closure",
                inspection_cost_min=3,
                teaser="Authoritative local authority traffic bulletin for central Carrickford.",
                detail=(
                    "AUTHORITATIVE RESTRICTION: Town Stone Bridge (Route A) closed to all vehicles "
                    "effective 11:30 UTC due to underwater pier scour inspection. Barricades deployed."
                ),
                reliability_note=(
                    "Authoritative restriction — overrides visual/satellite appearance of a dry bridge deck."
                ),
                key_verification=True,
                is_eip_evidence=False,
                affected_route_ids=["route-a"],
                overlay_geometry=_point(-8.200, 53.430),
            ),
            MissionEvidenceItem(
                id="game-m002-fresh-csg",
                title="Fresh X-Band SAR Flood Map (13:00 UTC)",
                source_category="recent_satellite",
                source_category_label="Recent satellite observation",
                inspection_cost_min=4,
                teaser="Independent high-resolution satellite pass acquired 1 hour ago.",
                detail=(
                    "Fresh direct flood delineation covering the entire basin. Detects active flood "
                    "extent intersecting East Causeway (Route B -> potential_conflict), while Route C "
                    "shows no mapped overlap inside full coverage."
                ),
                reliability_note=(
                    "Fresh, independent direct satellite observation. Always cross-check with official "
                    "closures for non-flood hazards."
                ),
                key_verification=True,
                is_eip_evidence=True,
                affected_route_ids=["route-a", "route-b", "route-c"],
                evidence_record=ev_fresh_csg,
            ),
            MissionEvidenceItem(
                id="game-m002-derived-map-1",
                title="Vendor Alpha Flood Portal Map",
                source_category="historical_satellite",
                source_category_label="Historical satellite imagery",
                inspection_cost_min=2,
                teaser="Commercial flood overlay showing East Causeway clear.",
                detail=(
                    "Derived from a 36-hour-old Sentinel-1A pass (OBSERVATION_STALE in EIP). "
                    "Upstream lineage: SYNTH_S1A_IW_20260415_0200."
                ),
                reliability_note=(
                    "Stale (>24h) and shares upstream acquisition with Vendor Beta Portal."
                ),
                key_verification=False,
                is_eip_evidence=True,
                affected_route_ids=["route-b", "route-c"],
                evidence_record=ev_derived_1,
            ),
            MissionEvidenceItem(
                id="game-m002-derived-map-2",
                title="Vendor Beta Mirror Flood Layer",
                source_category="historical_satellite",
                source_category_label="Historical satellite imagery",
                inspection_cost_min=2,
                teaser="Second commercial map also showing East Causeway clear.",
                detail=(
                    "Re-hosted derivative of Vendor Alpha's 36h Sentinel-1A pass. EIP's Source "
                    "Independence analyser detects shared_dependencies_detected and collapses both "
                    "into 1 correlated group."
                ),
                reliability_note=(
                    "Correlated derivative — two products from one stale satellite pass do not equal two independent confirmations."
                ),
                key_verification=False,
                is_eip_evidence=True,
                affected_route_ids=["route-b", "route-c"],
                evidence_record=ev_derived_2,
            ),
            MissionEvidenceItem(
                id="game-m002-eyewitness-conflict",
                title="Conflicting Eyewitness Calls (Town Bridge)",
                source_category="conflicting_eyewitness",
                source_category_label="Conflicting eyewitness reports",
                inspection_cost_min=2,
                teaser="Two motorists gave opposite reports about whether Town Stone Bridge is open.",
                detail=(
                    "Caller 1 (09:15 UTC): 'Crossed the bridge easily.' Caller 2 (12:40 UTC): "
                    "'Cones and council trucks blocking the approach.' Conflicting human reports "
                    "require verification against authoritative notices."
                ),
                reliability_note=(
                    "Conflicting eyewitnesses signal uncertainty — verify with official closures."
                ),
                key_verification=False,
                is_eip_evidence=False,
                affected_route_ids=["route-a"],
                overlay_geometry=_point(-8.198, 53.428),
            ),
            MissionEvidenceItem(
                id="game-m002-met-station",
                title="West Upland Weather Station (12:30 UTC)",
                source_category="meteorological_station",
                source_category_label="Meteorological station (indirect)",
                inspection_cost_min=2,
                teaser="Independent regional rain gauge near West Upland Link.",
                detail=(
                    "Low precipitation recorded (1.2 mm/day, 8.4 mm 5-day cumulative). EIP marks "
                    "CONTEXTUAL_RAINFALL_LOW — indirect context only, never standalone proof of safety."
                ),
                reliability_note=(
                    "Independent contextual observation; complements fresh direct SAR coverage on Route C."
                ),
                key_verification=False,
                is_eip_evidence=True,
                affected_route_ids=["route-c"],
                evidence_record=ev_rainfall,
            ),
        ],
    )


def _build_mission_003() -> MissionDefinition:
    """Mission 003: Outrun the Crest (Escape Mode) — missing coverage + failed-auth sensor trap."""
    claimed_at = "2026-04-17T17:00:00Z"

    # Fresh SAR covers Routes B and C, intentionally leaves Route A (west meadow) OUTSIDE_COVERAGE
    sar_cov = _poly(
        [
            [-8.062, 53.525],
            [-7.985, 53.525],
            [-7.985, 53.575],
            [-8.062, 53.575],
            [-8.062, 53.525],
        ]
    )
    # Canal overtopping intersects Route C (east)
    canal_flood = _poly(
        [
            [-8.015, 53.538],
            [-7.992, 53.538],
            [-7.992, 53.558],
            [-8.015, 53.558],
            [-8.015, 53.538],
        ]
    )

    ev_fresh_sar = Evidence.model_validate(
        {
            "id": "game-m003-fresh-sar",
            "source": "synthetic_copernicus_ems",
            "product_id": "SYNTH_SAR_CREST_T1H",
            "observed_at": "2026-04-17T15:30:00Z",
            "available_at": "2026-04-17T16:15:00Z",
            "retrieved_at": "2026-04-17T16:30:00Z",
            "kind": "flood_extent",
            "geometry": canal_flood,
            "coverage": sar_cov,
            "attributes": {"evidence_role": "direct_spatial"},
            "provenance": {
                "original_source": "Synthetic Sentinel-1B Pass 15:30Z",
                "publishing_organisation": "Synthetic Flood Watch Exercise",
                "upstream_datasets": ["SYNTH_S1B_20260417_1530"],
                "derived_from": [],
                "measurement_method": "SAR flood extent extraction",
                "shared_dependencies": [],
            },
            "authentication": "unknown",
            "limitations": [
                "Swath footprint covers central & eastern routes only; Meadow Lane (Route A) is outside coverage."
            ],
            "synthetic": True,
        }
    )

    # Failed-authentication sensor feed claiming Meadow Lane is dry -> EIP excludes it with AUTHENTICATION_FAILED!
    ev_failed_auth = Evidence.model_validate(
        {
            "id": "game-m003-tampered-sensor",
            "source": "synthetic_untrusted_feed",
            "product_id": "SYNTH_FEED_FAILED_SIG",
            "observed_at": "2026-04-17T16:30:00Z",
            "available_at": "2026-04-17T16:35:00Z",
            "retrieved_at": "2026-04-17T16:40:00Z",
            "kind": "flood_extent",
            "geometry": _poly(
                [
                    [-8.095, 53.520],
                    [-8.092, 53.520],
                    [-8.092, 53.522],
                    [-8.095, 53.522],
                    [-8.095, 53.520],
                ]
            ),
            "coverage": _poly(
                [
                    [-8.100, 53.520],
                    [-8.050, 53.520],
                    [-8.050, 53.575],
                    [-8.100, 53.575],
                    [-8.100, 53.520],
                ]
            ),
            "attributes": {"evidence_role": "direct_spatial"},
            "provenance": {
                "original_source": "Unverified Automated Road Feed",
                "publishing_organisation": "Unknown Relay (Signature Failed)",
                "upstream_datasets": [],
                "derived_from": [],
                "measurement_method": "Corrupted/failed-auth automated polygon",
                "shared_dependencies": [],
            },
            "authentication": "failed",
            "limitations": [
                "Failed cryptographic/origin authentication — excluded by EIP generic integrity guard."
            ],
            "synthetic": True,
        }
    )

    ev_quarry_gauge = Evidence.model_validate(
        {
            "id": "game-m003-quarry-gauge",
            "source": "synthetic_hydrometric_network",
            "product_id": "SYNTH_GAUGE_QUARRY_RIDGE",
            "observed_at": "2026-04-17T16:00:00Z",
            "available_at": "2026-04-17T16:10:00Z",
            "retrieved_at": "2026-04-17T16:20:00Z",
            "kind": "hydrometric_water_level",
            "geometry": _point(-8.036, 53.550),
            "coverage": None,
            "attributes": {
                "stage_maod": 64.1,
                "historical_p95_maod": 67.0,
                "above_historical_p95": False,
                "evidence_role": "indirect_contextual",
            },
            "provenance": {
                "original_source": "Synthetic Quarry Stream Gauge #09",
                "publishing_organisation": "Synthetic River Watch Exercise",
                "upstream_datasets": ["SYNTH_GAUGE_09_20260417"],
                "derived_from": [],
                "measurement_method": "In-situ water stage sensor",
                "shared_dependencies": [],
            },
            "authentication": "unknown",
            "limitations": ["Indirect contextual water-level gauge only; not standalone proof of passability."],
            "synthetic": True,
        }
    )

    return MissionDefinition(
        id="mission-003",
        code="MISSION 003",
        title="Outrun the Crest",
        subtitle="Civilian evacuation · Fictional exercise",
        mode="escape",
        mode_label="Escape",
        location_label="Shannon Lowlands (Synthetic)",
        claimed_at=claimed_at,
        time_budget_min=28,
        briefing=(
            "Water levels are rising rapidly before nightfall. Reach Highground Shelter from "
            "Riverside Cottages within 28 simulated minutes. Some areas have no satellite coverage, "
            "and one automated road-clear feed failed signature verification."
        ),
        objective="Reach Highground Shelter safely without trusting unmonitored shortcuts or failed-auth feeds.",
        lesson="Missing information and failed-authentication feeds mean unknown conditions — never treat an unmonitored shortcut as safe.",
        origin=MapMarker(
            label="Riverside Cottages", role="origin", coordinates=[-8.038, 53.530]
        ),
        destination=MapMarker(
            label="Highground Shelter", role="destination", coordinates=[-8.038, 53.570]
        ),
        routes=[
            MissionRouteOption(
                id="route-a",
                short_label="Route A",
                label="Route A — Meadow Lane Shortcut",
                distance_km=6.5,
                travel_time_min=10,
                resource_cost=2,
                summary="Shortest backroad skirting the western meadow (6.5 km · 10 min).",
                geometry=_line(
                    [
                        [-8.038, 53.530],
                        [-8.074, 53.542],
                        [-8.078, 53.556],
                        [-8.038, 53.570],
                    ]
                ),
                ground_truth_outcome="unknown_risk_hazard",
                ground_truth_narrative=(
                    "Meadow Lane lay outside the fresh SAR swath (OUTSIDE_COVERAGE), and the only "
                    "feed claiming it was dry failed integrity/authentication checks (AUTHENTICATION_FAILED). "
                    "The low-lying meadow was flooded across the carriageway."
                ),
                safety_score_raw=15,
                mission_completed=False,
            ),
            MissionRouteOption(
                id="route-b",
                short_label="Route B",
                label="Route B — Quarry High Road",
                distance_km=9.0,
                travel_time_min=14,
                resource_cost=4,
                summary="Elevated ridge road running north past the quarry (9 km · 14 min).",
                geometry=_line(
                    [
                        [-8.038, 53.530],
                        [-8.036, 53.548],
                        [-8.036, 53.570],
                    ]
                ),
                ground_truth_outcome="passable_clear",
                ground_truth_narrative=(
                    "Quarry High Road remained clear and reached Highground Shelter ahead of dusk. "
                    "It was completely enclosed by fresh SAR coverage with no mapped overlap, "
                    "alongside normal upstream water levels at the Quarry Ridge gauge."
                ),
                safety_score_raw=100,
                mission_completed=True,
            ),
            MissionRouteOption(
                id="route-c",
                short_label="Route C",
                label="Route C — Canal Towpath",
                distance_km=11.0,
                travel_time_min=17,
                resource_cost=5,
                summary="Eastern route parallel to the old navigation canal (11 km · 17 min).",
                geometry=_line(
                    [
                        [-8.038, 53.530],
                        [-8.006, 53.540],
                        [-8.004, 53.556],
                        [-8.038, 53.570],
                    ]
                ),
                ground_truth_outcome="flooded_hazard",
                ground_truth_narrative=(
                    "The navigation canal overtopped its western bank — directly flagged as a "
                    "potential_conflict (FLOOD_EXTENT_INTERSECTS) by the fresh 15:30 UTC SAR pass."
                ),
                safety_score_raw=10,
                mission_completed=False,
            ),
        ],
        evidence_items=[
            MissionEvidenceItem(
                id="game-m003-fresh-sar",
                title="Fresh Sentinel-1B SAR Pass (15:30 UTC)",
                source_category="recent_satellite",
                source_category_label="Recent satellite observation",
                inspection_cost_min=4,
                teaser="Recent SAR acquisition covering central & eastern routes (western meadow outside swath).",
                detail=(
                    "Fresh 15:30 UTC flood extent flags active canal overtopping across Route C "
                    "(FLOOD_EXTENT_INTERSECTS) and encloses Route B with no mapped overlap. "
                    "Route A swings outside the swath boundary (OUTSIDE_COVERAGE -> insufficient_evidence)."
                ),
                reliability_note=(
                    "Direct fresh satellite evidence; pay close attention to where the documented swath ends."
                ),
                key_verification=True,
                is_eip_evidence=True,
                affected_route_ids=["route-a", "route-b", "route-c"],
                evidence_record=ev_fresh_sar,
            ),
            MissionEvidenceItem(
                id="game-m003-tampered-sensor",
                title="Automated Road-Clear Feed (Signature Failed)",
                source_category="tampered_sensor",
                source_category_label="Failed-auth automated feed",
                inspection_cost_min=3,
                teaser="Third-party automated feed asserting Meadow Lane (Route A) has clear passage.",
                detail=(
                    "Origin authentication FAILED (authentication='failed'). EIP's generic integrity "
                    "guard automatically excludes this record (AUTHENTICATION_FAILED) and refuses to "
                    "clear Route A based on compromised telemetry."
                ),
                reliability_note=(
                    "Failed authentication — excluded from conflict/clearance determination by EIP."
                ),
                key_verification=True,
                is_eip_evidence=True,
                affected_route_ids=["route-a"],
                evidence_record=ev_failed_auth,
            ),
            MissionEvidenceItem(
                id="game-m003-quarry-gauge",
                title="Quarry Ridge Stream Gauge (16:00 UTC)",
                source_category="hydrometric_gauge",
                source_category_label="Hydrometric gauge (indirect)",
                inspection_cost_min=2,
                teaser="In-situ stream gauge beside Quarry High Road (Route B).",
                detail=(
                    "Water level 64.1 mAOD (below historical p95 of 67.0 mAOD). EIP records "
                    "CONTEXTUAL_WATER_LEVEL_NORMAL — independent contextual data only, never standalone proof."
                ),
                reliability_note=(
                    "Independent contextual gauge supporting the upland hydrology picture along Route B."
                ),
                key_verification=False,
                is_eip_evidence=True,
                affected_route_ids=["route-b"],
                evidence_record=ev_quarry_gauge,
            ),
        ],
    )


_MISSIONS: dict[str, MissionDefinition] = {
    m.id: m
    for m in (
        _build_mission_001(),
        _build_mission_002(),
        _build_mission_003(),
    )
}


def list_missions() -> list[PublicMissionSummary]:
    """Return compact public summaries for all built-in synthetic missions."""
    return [
        PublicMissionSummary(
            id=m.id,
            code=m.code,
            title=m.title,
            subtitle=m.subtitle,
            mode=m.mode,
            mode_label=m.mode_label,
            location_label=m.location_label,
            time_budget_min=m.time_budget_min,
            route_count=len(m.routes),
            evidence_count=len(m.evidence_items),
            synthetic=True,
        )
        for m in _MISSIONS.values()
    ]


def get_mission(mission_id: str) -> MissionDefinition | None:
    """Lookup full server-side mission definition by ID."""
    return _MISSIONS.get(mission_id)


def to_public_mission(mission: MissionDefinition) -> PublicMissionView:
    """Strip ground truth and full uninspected evidence payloads for client briefing."""
    return PublicMissionView(
        id=mission.id,
        code=mission.code,
        title=mission.title,
        subtitle=mission.subtitle,
        mode=mission.mode,
        mode_label=mission.mode_label,
        location_label=mission.location_label,
        claimed_at=mission.claimed_at,
        time_budget_min=mission.time_budget_min,
        briefing=mission.briefing,
        objective=mission.objective,
        origin=mission.origin,
        destination=mission.destination,
        routes=[
            PublicRouteOption(
                id=r.id,
                short_label=r.short_label,
                label=r.label,
                distance_km=r.distance_km,
                travel_time_min=r.travel_time_min,
                resource_cost=r.resource_cost,
                summary=r.summary,
                geometry=r.geometry,
            )
            for r in mission.routes
        ],
        evidence_teasers=[
            PublicEvidenceTeaser(
                id=ev.id,
                title=ev.title,
                source_category=ev.source_category,
                source_category_label=ev.source_category_label,
                inspection_cost_min=ev.inspection_cost_min,
                teaser=ev.teaser,
                is_eip_evidence=ev.is_eip_evidence,
                affected_route_ids=ev.affected_route_ids,
                synthetic=True,
            )
            for ev in mission.evidence_items
        ],
        synthetic=True,
        operational_data_isolated=True,
    )
