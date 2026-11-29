"""FastAPI service implementing EIP API (Contract v0.1 compatible + v0.2/v0.5 extensions)."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, Response
from fastapi.middleware.cors import CORSMiddleware

from core.engine import AssessmentEngine
from core.graph import AssessmentGraphResponse, build_evidence_graph
from core.models import (
    CONTRACT_V02_VERSION,
    CONTRACT_VERSION,
    AssessmentResponse,
    CapabilitiesResponse,
    ClaimRequest,
    EvidenceListResponse,
    HealthResponse,
    PolicyListResponse,
)
from core.policy import (
    ClaimValidationError,
    PolicyRegistry,
    UnknownPolicyError,
    UnsupportedClaimTypeError,
)
from core.store import REPO_ROOT, EvidenceStore, FileEvidenceStore
from policies import build_default_registry

ALLOWED_ORIGINS = [
    "http://localhost:5173",
    "http://127.0.0.1:5173",
]

DEFAULT_CONTEXT_PATH = REPO_ROOT / "sample_data" / "context" / "lough_funshinagh_context.json"
SUBSEA_SCENARIO_PATH = REPO_ROOT / "sample_data" / "synthetic" / "irish_sea_subsea_cable.json"


def _dispatch_assessment(
    engine: AssessmentEngine,
    claim: ClaimRequest,
    items,
) -> AssessmentResponse:
    try:
        return engine.assess(claim, items)
    except UnsupportedClaimTypeError as exc:
        raise HTTPException(
            status_code=422,
            detail={
                "error": "unsupported_claim_type",
                "message": str(exc),
                "claim_type": exc.claim_type,
                "supported_claim_types": exc.supported_claim_types,
            },
        ) from exc
    except UnknownPolicyError as exc:
        raise HTTPException(
            status_code=422,
            detail={
                "error": "unknown_policy",
                "message": str(exc),
                "policy_id": exc.policy_id,
                "registered_policy_ids": exc.registered_policy_ids,
            },
        ) from exc
    except ClaimValidationError as exc:
        raise HTTPException(
            status_code=422,
            detail={
                "error": "claim_validation_error",
                "message": exc.message,
                "field": exc.field_path,
            },
        ) from exc


def create_app(
    evidence_path: str | Path | None = None,
    registry: PolicyRegistry | None = None,
    store: EvidenceStore | None = None,
) -> FastAPI:
    """Create the EIP FastAPI application with pluggable policy registry and store."""
    active_registry = registry if registry is not None else build_default_registry()
    active_store = store if store is not None else FileEvidenceStore(evidence_path)
    engine = AssessmentEngine(active_registry)

    application = FastAPI(
        title="Evidence Integrity Platform (EIP) API",
        version="0.6.0",
        description=(
            "Domain-independent, deterministic evidence assessment API "
            "(Contract v0.1 compatible; extended with policy discovery, "
            "temporal integrity modes, source independence analysis, "
            "evidence graphs, and local Galileo OSNMA verification). "
            "Not a truth oracle or operational safety service."
        ),
    )

    application.add_middleware(
        CORSMiddleware,
        allow_origins=ALLOWED_ORIGINS,
        allow_credentials=False,
        allow_methods=["GET", "POST", "OPTIONS"],
        allow_headers=["Content-Type", "Accept"],
        expose_headers=["X-EIP-Assessed-At"],
    )

    @application.get("/health", response_model=HealthResponse, tags=["system"])
    def get_health() -> HealthResponse:
        return HealthResponse(status="ok", contract_version=CONTRACT_VERSION)

    @application.get(
        "/v1/capabilities",
        response_model=CapabilitiesResponse,
        tags=["discovery"],
    )
    def get_capabilities() -> CapabilitiesResponse:
        return CapabilitiesResponse(
            contract_version=CONTRACT_V02_VERSION,
            supported_claim_types=active_registry.supported_claim_types(),
            supported_evidence_kinds=active_registry.supported_evidence_kinds(),
            registered_policy_ids=active_registry.registered_policy_ids(),
        )

    @application.get(
        "/v1/policies",
        response_model=PolicyListResponse,
        tags=["discovery"],
    )
    def get_policies() -> PolicyListResponse:
        return PolicyListResponse(
            contract_version=CONTRACT_V02_VERSION,
            policies=active_registry.list_specs(),
        )

    @application.get(
        "/v1/evidence",
        response_model=EvidenceListResponse,
        tags=["evidence"],
    )
    def get_evidence() -> EvidenceListResponse:
        items = active_store.load_all()
        return EvidenceListResponse(items=items)

    @application.post(
        "/v1/assess",
        response_model=AssessmentResponse,
        tags=["assessment"],
    )
    def post_assess(claim: ClaimRequest, response: Response) -> AssessmentResponse:
        items = active_store.load_all()
        result = _dispatch_assessment(engine, claim, items)
        assessed_header = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        response.headers["X-EIP-Assessed-At"] = assessed_header
        return result

    @application.post(
        "/v1/assess/graph",
        response_model=AssessmentGraphResponse,
        tags=["assessment"],
    )
    def post_assess_graph(
        claim: ClaimRequest,
        response: Response,
    ) -> AssessmentGraphResponse:
        items = active_store.load_all()
        result = _dispatch_assessment(engine, claim, items)
        ev_by_id = {ev.id: ev for ev in items}
        assessed_ev = [ev_by_id[eid] for eid in result.evidence_ids if eid in ev_by_id]
        graph = build_evidence_graph(claim, assessed_ev, result)
        assessed_header = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        response.headers["X-EIP-Assessed-At"] = assessed_header
        return AssessmentGraphResponse(
            assessment=result,
            evidence=assessed_ev,
            graph=graph,
        )

    @application.post("/v1/galileo/tamper-demo", tags=["galileo"])
    def post_galileo_tamper_demo(response: Response) -> dict[str, Any]:
        """Run controlled offline 1-bit tamper comparison against recorded Galileo SBF."""
        from connectors.galileo_osnma import (
            GalileoOsnmaConnector,
            build_tampered_galileo_evidence,
        )

        original_items = GalileoOsnmaConnector(
            retrieved_at="2026-11-27T16:58:00Z"
        ).load_evidence()
        tampered_ev, tamper_details = build_tampered_galileo_evidence()

        svid = int(tamper_details["svid"])
        demo_claim = ClaimRequest.model_validate(
            {
                "claim_id": f"galileo-tamper-comparison-e{svid:02d}",
                "claim_type": "gnss_nav_message_authenticated",
                "geometry": None,
                "claimed_at": "2023-08-27T20:10:00Z",
                "source_label": (
                    f"Controlled offline tamper test comparing original vs 1-bit modified Galileo E{svid:02d} I/NAV"
                ),
                "synthetic": True,
                "attributes": {"svid": svid},
            }
        )

        orig_assessment = engine.assess(demo_claim, original_items)
        tampered_assessment = engine.assess(demo_claim, [tampered_ev])
        orig_graph = build_evidence_graph(demo_claim, original_items, orig_assessment)
        tampered_graph = build_evidence_graph(demo_claim, [tampered_ev], tampered_assessment)

        response.headers["X-EIP-Assessed-At"] = datetime.now(timezone.utc).strftime(
            "%Y-%m-%dT%H:%M:%SZ"
        )
        return {
            "tamper_details": tamper_details,
            "disclaimer": (
                "Controlled offline demonstration: the modified copy is explicitly synthetic/tampered "
                "test evidence (1 bit flipped in memory in Word Type 1 ephemeris with recomputed SBF CRC). "
                "The preserved original recording is untouched."
            ),
            "original": AssessmentGraphResponse(
                assessment=orig_assessment,
                evidence=original_items,
                graph=orig_graph,
            ).model_dump(mode="json"),
            "tampered": AssessmentGraphResponse(
                assessment=tampered_assessment,
                evidence=[tampered_ev],
                graph=tampered_graph,
            ).model_dump(mode="json"),
        }

    @application.get("/v1/context/lough-funshinagh", tags=["context"])
    def get_lough_funshinagh_context() -> dict[str, Any]:
        """Serve display-only local geographical context derived from licensed EMSR718 archive."""
        if not DEFAULT_CONTEXT_PATH.exists():
            return {"display_only": True, "baseline_water_extent": None, "landmarks": None}
        return json.loads(DEFAULT_CONTEXT_PATH.read_text(encoding="utf-8"))

    # ------------------------------------------------------------------
    # Synthetic Irish Sea Subsea Cable Scenario API (strictly isolated)
    # ------------------------------------------------------------------

    subsea_store = FileEvidenceStore(SUBSEA_SCENARIO_PATH)

    @application.get("/v1/scenarios/subsea-cable", tags=["scenarios"])
    def get_subsea_cable_scenario() -> dict[str, Any]:
        """Return isolated synthetic Irish Sea subsea cable evidence & maritime landmarks."""
        items = subsea_store.load_all()
        return {
            "synthetic": True,
            "operational_data_isolated": True,
            "corridor": "Irish Sea — Dublin / Howth ↔ Holyhead Transatlantic Cable Corridor",
            "count": len(items),
            "items": [ev.model_dump(mode="json") for ev in items],
            "context": {
                "display_only": True,
                "baseline_water_extent": None,
                "landmarks": {
                    "type": "FeatureCollection",
                    "features": [
                        {
                            "type": "Feature",
                            "properties": {"name": "Howth Cable Landing Station", "kind": "gauge"},
                            "geometry": {"type": "Point", "coordinates": [-6.065, 53.388]},
                        },
                        {
                            "type": "Feature",
                            "properties": {"name": "Kish Bank Cable Splice (km 18.4)", "kind": "water"},
                            "geometry": {"type": "Point", "coordinates": [-5.902, 53.321]},
                        },
                        {
                            "type": "Feature",
                            "properties": {"name": "Codling Bank Buoy", "kind": "met_station"},
                            "geometry": {"type": "Point", "coordinates": [-5.81, 53.21]},
                        },
                        {
                            "type": "Feature",
                            "properties": {"name": "Irish Sea Mid-Channel", "kind": "water"},
                            "geometry": {"type": "Point", "coordinates": [-5.64, 53.32]},
                        },
                    ],
                },
            },
        }

    @application.post(
        "/v1/scenarios/subsea-cable/assess",
        response_model=AssessmentResponse,
        tags=["scenarios"],
    )
    def post_subsea_cable_assess(
        claim: ClaimRequest,
        response: Response,
    ) -> AssessmentResponse:
        """Assess a subsea_cable_corridor_clear claim against the isolated Irish Sea fixture store."""
        items = subsea_store.load_all()
        result = _dispatch_assessment(engine, claim, items)
        response.headers["X-EIP-Assessed-At"] = datetime.now(timezone.utc).strftime(
            "%Y-%m-%dT%H:%M:%SZ"
        )
        return result

    @application.post(
        "/v1/scenarios/subsea-cable/assess/graph",
        response_model=AssessmentGraphResponse,
        tags=["scenarios"],
    )
    def post_subsea_cable_assess_graph(
        claim: ClaimRequest,
        response: Response,
    ) -> AssessmentGraphResponse:
        """Return assessment + domain-independent Evidence Graph for the Irish Sea subsea scenario."""
        items = subsea_store.load_all()
        result = _dispatch_assessment(engine, claim, items)
        graph = build_evidence_graph(claim, items, result)
        response.headers["X-EIP-Assessed-At"] = datetime.now(timezone.utc).strftime(
            "%Y-%m-%dT%H:%M:%SZ"
        )
        return AssessmentGraphResponse(assessment=result, evidence=items, graph=graph)

    @application.post("/v1/verify/self-check", tags=["verification"])
    def post_verify_self_check(response: Response) -> dict[str, Any]:
        """Run live deterministic EIP integrity, crypto, invariant, and isolation self-checks."""
        from api.self_check import run_eip_self_check

        report = run_eip_self_check(
            engine=engine,
            store=active_store,
            registry=active_registry,
        )
        response.headers["X-EIP-Assessed-At"] = report.verified_at_utc
        return report.model_dump(mode="json")

    # ------------------------------------------------------------------
    # CriticalLink Synthetic Game Mode API (strictly isolated from active_store)
    # ------------------------------------------------------------------

    @application.get("/v1/game/missions", tags=["game"])
    def get_game_missions() -> dict[str, Any]:
        """List synthetic CriticalLink training missions (isolated from operational evidence)."""
        from game.missions import list_missions

        return {
            "synthetic": True,
            "operational_data_isolated": True,
            "items": [m.model_dump(mode="json") for m in list_missions()],
        }

    @application.get("/v1/game/missions/{mission_id}", tags=["game"])
    def get_game_mission(mission_id: str) -> dict[str, Any]:
        """Return public briefing for a synthetic mission (ground truth withheld)."""
        from game.missions import get_mission, to_public_mission

        mission = get_mission(mission_id)
        if mission is None:
            raise HTTPException(
                status_code=404,
                detail={"error": "unknown_mission", "message": f"Mission '{mission_id}' not found."},
            )
        return to_public_mission(mission).model_dump(mode="json")

    @application.post("/v1/game/missions/{mission_id}/inspect", tags=["game"])
    def post_game_inspect(
        mission_id: str,
        payload: dict[str, Any],
        response: Response,
    ) -> dict[str, Any]:
        """Inspect selected mission evidence and run isolated EIP assessment on candidate routes."""
        from game.missions import get_mission
        from game.models import InspectEvidenceRequest
        from game.scoring import inspect_mission_evidence

        mission = get_mission(mission_id)
        if mission is None:
            raise HTTPException(
                status_code=404,
                detail={"error": "unknown_mission", "message": f"Mission '{mission_id}' not found."},
            )
        try:
            req = InspectEvidenceRequest.model_validate(payload)
            result = inspect_mission_evidence(
                mission=mission,
                inspected_evidence_ids=req.inspected_evidence_ids,
                engine=engine,
            )
        except Exception as exc:
            raise HTTPException(
                status_code=422,
                detail={"error": "game_inspection_error", "message": str(exc)},
            ) from exc

        response.headers["X-EIP-Assessed-At"] = datetime.now(timezone.utc).strftime(
            "%Y-%m-%dT%H:%M:%SZ"
        )
        return result.model_dump(mode="json")

    @application.post("/v1/game/missions/{mission_id}/evaluate", tags=["game"])
    def post_game_evaluate(
        mission_id: str,
        payload: dict[str, Any],
        response: Response,
    ) -> dict[str, Any]:
        """Commit to a route and return deterministic weighted scoring + EIP debrief."""
        from game.missions import get_mission
        from game.models import EvaluateMissionRequest
        from game.scoring import evaluate_mission_run

        mission = get_mission(mission_id)
        if mission is None:
            raise HTTPException(
                status_code=404,
                detail={"error": "unknown_mission", "message": f"Mission '{mission_id}' not found."},
            )
        try:
            req = EvaluateMissionRequest.model_validate(payload)
            result = evaluate_mission_run(
                mission=mission,
                selected_route_id=req.selected_route_id,
                inspected_evidence_ids=req.inspected_evidence_ids,
                engine=engine,
            )
        except Exception as exc:
            raise HTTPException(
                status_code=422,
                detail={"error": "game_evaluation_error", "message": str(exc)},
            ) from exc

        response.headers["X-EIP-Assessed-At"] = datetime.now(timezone.utc).strftime(
            "%Y-%m-%dT%H:%M:%SZ"
        )
        return result.model_dump(mode="json")

    # ------------------------------------------------------------------
    # CriticalLink Tactical Multi-Leg + Active Verification API (/v1/game/tactical/*)
    # ------------------------------------------------------------------

    @application.get("/v1/game/tactical/missions", tags=["game"])
    def get_tactical_missions() -> dict[str, Any]:
        """List multi-leg tactical CriticalLink missions."""
        from game.tactical_missions import list_tactical_missions

        return {
            "synthetic": True,
            "operational_data_isolated": True,
            "items": [m.model_dump(mode="json") for m in list_tactical_missions()],
        }

    @application.post("/v1/game/tactical/missions/{mission_id}/start", tags=["game"])
    def post_tactical_start(mission_id: str, response: Response) -> dict[str, Any]:
        """Start a fresh multi-leg tactical mission run."""
        from game.tactical_engine import start_tactical_mission
        from game.tactical_missions import get_tactical_mission

        mission = get_tactical_mission(mission_id)
        if mission is None:
            raise HTTPException(
                status_code=404,
                detail={"error": "unknown_mission", "message": f"Mission '{mission_id}' not found."},
            )
        snap = start_tactical_mission(mission, engine=engine)
        response.headers["X-EIP-Assessed-At"] = datetime.now(timezone.utc).strftime(
            "%Y-%m-%dT%H:%M:%SZ"
        )
        return snap.model_dump(mode="json")

    @application.post("/v1/game/tactical/missions/{mission_id}/action", tags=["game"])
    def post_tactical_action(
        mission_id: str,
        payload: dict[str, Any],
        response: Response,
    ) -> dict[str, Any]:
        """Execute a tactical action (stamp intel, deploy scout drone, drive road leg, or clock tick)."""
        from game.tactical_engine import step_tactical_mission
        from game.tactical_missions import get_tactical_mission
        from game.tactical_models import TacticalActionRequest

        mission = get_tactical_mission(mission_id)
        if mission is None:
            raise HTTPException(
                status_code=404,
                detail={"error": "unknown_mission", "message": f"Mission '{mission_id}' not found."},
            )
        try:
            req = TacticalActionRequest.model_validate(payload)
            snap = step_tactical_mission(mission, req, engine=engine)
        except Exception as exc:
            raise HTTPException(
                status_code=422,
                detail={"error": "tactical_action_error", "message": str(exc)},
            ) from exc

        response.headers["X-EIP-Assessed-At"] = datetime.now(timezone.utc).strftime(
            "%Y-%m-%dT%H:%M:%SZ"
        )
        return snap.model_dump(mode="json")

    return application


app = create_app()
