"""Live deterministic EIP self-verification suite exposed via POST /v1/verify/self-check.

Runs genuine local file SHA-256 checks, architectural boundary inspections, local
4-layer Galileo OSNMA cryptographic verification, controlled 1-bit tamper
rejection, temporal decision-time leakage guards, source-independence checks,
and operational/game store isolation checks without mutating operational data.
"""

from __future__ import annotations

import hashlib
import json
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, Field

from core.engine import AssessmentEngine
from core.integrity import verify_evidence_checksum
from core.models import ClaimRequest, Evidence, SourceProvenance
from core.policy import PolicyRegistry
from core.store import REPO_ROOT, EvidenceStore

PillarId = Literal["integrity", "cryptography", "invariants", "isolation"]
CheckStatus = Literal["pass", "fail"]


class SelfCheckItem(BaseModel):
    """Single deterministic verification check outcome."""

    id: str
    pillar: PillarId
    pillar_label: str
    title: str
    status: CheckStatus
    synthetic: bool
    duration_ms: float
    summary: str
    details: dict[str, Any] = Field(default_factory=dict)


class SelfCheckReport(BaseModel):
    """Complete live EIP self-verification report."""

    verified_at_utc: str
    overall_status: Literal["all_passed", "issues_detected"]
    passed_count: int
    failed_count: int
    total_count: int
    genuine_artifacts_verified: int
    total_duration_ms: float
    report_sha256: str
    checks: list[SelfCheckItem]
    scope_disclosures: list[str]


def _run_timed(fn):
    t0 = time.perf_counter()
    result = fn()
    dt = round((time.perf_counter() - t0) * 1000.0, 2)
    return result, dt


def _check_local_artifact_checksums(store: EvidenceStore) -> tuple[SelfCheckItem, int]:
    def _exec():
        items = store.load_all()
        genuine = [ev for ev in items if not ev.synthetic]
        results = [verify_evidence_checksum(ev, REPO_ROOT) for ev in genuine]
        verified = [r for r in results if r.status == "verified_local_bytes"]
        mismatches = [r for r in results if r.status != "verified_local_bytes"]
        ok = len(genuine) > 0 and len(mismatches) == 0
        return ok, genuine, results, verified, mismatches

    (ok, genuine, results, verified, mismatches), ms = _run_timed(_exec)
    return (
        SelfCheckItem(
            id="local-artifact-sha256",
            pillar="integrity",
            pillar_label="Artifact & Boundary Integrity",
            title="Genuine Provider Artifact SHA-256 Integrity",
            status="pass" if ok else "fail",
            synthetic=False,
            duration_ms=ms,
            summary=(
                f"Re-hashed {len(verified)}/{len(genuine)} genuine local provider artifact(s) on disk; "
                "all SHA-256 digests match recorded provenance."
                if ok
                else f"Checksum verification found {len(mismatches)} mismatch/missing artifact(s) out of {len(genuine)}."
            ),
            details={
                "artifacts": [
                    {
                        "evidence_id": r.evidence_id,
                        "status": r.status,
                        "sha256_prefix": (r.actual_sha256 or r.expected_sha256 or "")[:16],
                    }
                    for r in results
                ]
            },
        ),
        len(verified),
    )


def _check_core_domain_independence() -> SelfCheckItem:
    forbidden = ("flood_extent", "road_passable", "FLOOD_EXTENT_INTERSECTS", "openai", "anthropic")

    def _exec():
        core_dir = REPO_ROOT / "core"
        scanned: list[str] = []
        violations: list[str] = []
        for py in sorted(core_dir.glob("*.py")):
            scanned.append(py.name)
            src = py.read_text(encoding="utf-8")
            for term in forbidden:
                if term in src:
                    violations.append(f"{py.name}: contains '{term}'")
        return scanned, violations

    (scanned, violations), ms = _run_timed(_exec)
    ok = len(scanned) > 0 and len(violations) == 0
    return SelfCheckItem(
        id="core-domain-independence",
        pillar="integrity",
        pillar_label="Artifact & Boundary Integrity",
        title="Core Engine Domain-Independence Guard",
        status="pass" if ok else "fail",
        synthetic=False,
        duration_ms=ms,
        summary=(
            f"Scanned {len(scanned)} module(s) in core/; zero flood-road literals or LLM dependencies detected."
            if ok
            else f"Detected {len(violations)} architectural boundary violation(s) in core/."
        ),
        details={"scanned_modules": scanned, "violations": violations},
    )


def _check_galileo_osnma_and_tamper(
    engine: AssessmentEngine,
) -> tuple[SelfCheckItem, SelfCheckItem, SelfCheckItem]:
    from connectors.galileo_osnma import (
        GalileoOsnmaConnector,
        build_tampered_galileo_evidence,
    )

    # Check 3: Genuine 4-layer local OSNMA cryptographic verification
    def _exec_genuine():
        items = GalileoOsnmaConnector(retrieved_at="2026-11-27T16:58:00Z").load_evidence()
        claim = ClaimRequest.model_validate(
            {
                "claim_id": "selfcheck-galileo-genuine-e27",
                "claim_type": "gnss_nav_message_authenticated",
                "geometry": None,
                "claimed_at": "2023-08-27T20:10:00Z",
                "source_label": "Self-check genuine Galileo E27 I/NAV authentication",
                "synthetic": False,
                "attributes": {"svid": 27},
            }
        )
        res = engine.assess(claim, items)
        ev = items[0] if items else None
        attrs = ev.attributes if ev else {}
        ok = (
            res.status == "authenticated"
            and ev is not None
            and ev.authentication == "verified"
            and int(attrs.get("tag0_verified_count", 0)) == 188
            and int(attrs.get("tag0_failed_count", 1)) == 0
        )
        return ok, items, res, attrs

    (ok_gen, gen_items, gen_res, gen_attrs), ms_gen = _run_timed(_exec_genuine)
    check_genuine = SelfCheckItem(
        id="galileo-osnma-genuine",
        pillar="cryptography",
        pillar_label="Galileo OSNMA Local Cryptography",
        title="4-Layer Local Galileo OSNMA Verification (Genuine SBF)",
        status="pass" if ok_gen else "fail",
        synthetic=False,
        duration_ms=ms_gen,
        summary=(
            f"Verified Merkle + ECDSA P-256 + {gen_attrs.get('tesla_verified_subframes', 0)} TESLA subframes + "
            f"{gen_attrs.get('tag0_verified_count', 0)}/{gen_attrs.get('tag0_checked_count', 0)} HMAC-SHA-256 ADKD=0 tags."
            if ok_gen
            else f"Unexpected OSNMA verification outcome: {gen_res.status}."
        ),
        details={
            "assessment_status": gen_res.status,
            "policy_version": gen_res.policy_version,
            "tag0_verified": gen_attrs.get("tag0_verified_count"),
            "tag0_failed": gen_attrs.get("tag0_failed_count"),
            "tesla_subframes": gen_attrs.get("tesla_verified_subframes"),
        },
    )

    # Check 4: Controlled 1-bit ephemeris tamper rejection
    def _exec_tamper():
        tampered_ev, tamper_details = build_tampered_galileo_evidence()
        svid = int(tamper_details["svid"])
        claim = ClaimRequest.model_validate(
            {
                "claim_id": f"selfcheck-galileo-tamper-e{svid:02d}",
                "claim_type": "gnss_nav_message_authenticated",
                "geometry": None,
                "claimed_at": "2023-08-27T20:10:00Z",
                "source_label": "Self-check 1-bit ephemeris tamper rejection",
                "synthetic": True,
                "attributes": {"svid": svid},
            }
        )
        res = engine.assess(claim, [tampered_ev])
        ok = res.status == "authentication_failed" and "AUTHENTICATION_FAILED" in res.reasons
        return ok, res, tamper_details

    (ok_tamp, tamp_res, tamp_details), ms_tamp = _run_timed(_exec_tamper)
    check_tamper = SelfCheckItem(
        id="galileo-osnma-tamper",
        pillar="cryptography",
        pillar_label="Galileo OSNMA Local Cryptography",
        title="Controlled 1-Bit Ephemeris Tamper Rejection",
        status="pass" if ok_tamp else "fail",
        synthetic=True,
        duration_ms=ms_tamp,
        summary=(
            f"Flipped 1 bit in {tamp_details.get('svid_label', 'E27')} Word Type {tamp_details.get('word_type', 1)} "
            f"({tamp_details.get('original_word_hex')} → {tamp_details.get('tampered_word_hex')}); verifier rejected with {tamp_res.status}."
            if ok_tamp
            else f"Tamper test did not fail as expected (got {tamp_res.status})."
        ),
        details={
            "assessment_status": tamp_res.status,
            "reasons": tamp_res.reasons,
            "original_word_hex": tamp_details.get("original_word_hex"),
            "tampered_word_hex": tamp_details.get("tampered_word_hex"),
        },
    )

    # Check 5: Positioning-accuracy scope boundary guard
    def _exec_scope():
        claim = ClaimRequest.model_validate(
            {
                "claim_id": "selfcheck-galileo-pos-scope",
                "claim_type": "gnss_position_accurate",
                "geometry": None,
                "claimed_at": "2023-08-27T20:10:00Z",
                "source_label": "Self-check OSNMA non-positioning scope guard",
                "synthetic": True,
            }
        )
        res = engine.assess(claim, gen_items)
        ok = (
            res.status == "evidence_unsuitable"
            and "NAV_AUTH_INSUFFICIENT_FOR_POSITIONING" in res.reasons
        )
        return ok, res

    (ok_scope, scope_res), ms_scope = _run_timed(_exec_scope)
    check_scope = SelfCheckItem(
        id="galileo-position-scope-guard",
        pillar="cryptography",
        pillar_label="Galileo OSNMA Local Cryptography",
        title="Non-Oracle Positioning-Accuracy Scope Guard",
        status="pass" if ok_scope else "fail",
        synthetic=True,
        duration_ms=ms_scope,
        summary=(
            "Policy refused to certify user GNSS positioning accuracy from verified OSNMA nav bits "
            "(evidence_unsuitable + NAV_AUTH_INSUFFICIENT_FOR_POSITIONING)."
            if ok_scope
            else f"Unexpected positioning claim status: {scope_res.status}."
        ),
        details={"assessment_status": scope_res.status, "reasons": scope_res.reasons},
    )

    return check_genuine, check_tamper, check_scope


def _check_determinism(engine: AssessmentEngine, store: EvidenceStore) -> SelfCheckItem:
    def _exec():
        items = store.load_all()
        claim = ClaimRequest.model_validate(
            {
                "claim_id": "selfcheck-determinism-emsr718",
                "claim_type": "road_passable",
                "geometry": {
                    "type": "LineString",
                    "coordinates": [[-8.118, 53.505], [-8.095, 53.505]],
                },
                "claimed_at": "2024-04-15T12:00:00Z",
                "source_label": "Self-check deterministic EMSR718 evaluation",
                "synthetic": True,
            }
        )
        r1 = engine.assess(claim, items)
        r2 = engine.assess(claim, items)
        fp1 = r1.traceability.input_fingerprint if r1.traceability else None
        fp2 = r2.traceability.input_fingerprint if r2.traceability else None
        ok = (
            r1.status == r2.status
            and r1.reasons == r2.reasons
            and fp1 is not None
            and fp1 == fp2
        )
        return ok, r1, fp1

    (ok, r1, fp), ms = _run_timed(_exec)
    return SelfCheckItem(
        id="engine-determinism",
        pillar="invariants",
        pillar_label="Deterministic Engine Invariants",
        title="Repeat-Run Determinism & Input Fingerprinting",
        status="pass" if ok else "fail",
        synthetic=True,
        duration_ms=ms,
        summary=(
            f"Two consecutive evaluations produced identical status ({r1.status}), reason codes, "
            f"and SHA-256 fingerprint ({(fp or '')[:16]}…)."
            if ok
            else "Repeat-run evaluations diverged."
        ),
        details={
            "status": r1.status,
            "reasons": r1.reasons,
            "input_fingerprint": fp,
        },
    )


def _check_decision_time_leakage(engine: AssessmentEngine) -> SelfCheckItem:
    def _exec():
        future_ev = Evidence(
            id="selfcheck-future-sar",
            kind="flood_extent",
            source="Synthetic SAR Fixture",
            observed_at="2026-04-15T14:00:00Z",
            available_at="2026-04-15T16:00:00Z",
            retrieved_at="2026-04-15T16:05:00Z",
            geometry={
                "type": "Polygon",
                "coordinates": [[[-8.12, 53.50], [-8.09, 53.50], [-8.09, 53.51], [-8.12, 53.51], [-8.12, 53.50]]],
            },
            coverage={
                "type": "Polygon",
                "coordinates": [[[-8.15, 53.48], [-8.06, 53.48], [-8.06, 53.53], [-8.15, 53.53], [-8.15, 53.48]]],
            },
            synthetic=True,
        )
        claim = ClaimRequest.model_validate(
            {
                "claim_id": "selfcheck-decision-time",
                "claim_type": "road_passable",
                "geometry": {"type": "LineString", "coordinates": [[-8.11, 53.505], [-8.10, 53.505]]},
                "claimed_at": "2026-04-15T12:00:00Z",
                "assessment_mode": "decision_time",
                "decision_time": "2026-04-15T12:00:00Z",
                "source_label": "Self-check temporal leakage guard",
                "synthetic": True,
            }
        )
        res = engine.assess(claim, [future_ev])
        ok = (
            res.status == "insufficient_evidence"
            and "NOT_AVAILABLE_AT_DECISION_TIME" in res.reasons
        )
        return ok, res

    (ok, res), ms = _run_timed(_exec)
    return SelfCheckItem(
        id="temporal-decision-time-guard",
        pillar="invariants",
        pillar_label="Deterministic Engine Invariants",
        title="Decision-Time Future-Leakage Blocking",
        status="pass" if ok else "fail",
        synthetic=True,
        duration_ms=ms,
        summary=(
            "Evidence observed/published after decision_time (14:00Z > 12:00Z) was strictly excluded "
            "from decision-time assessment."
            if ok
            else f"Decision-time guard failed (status={res.status}, evidence_ids={res.evidence_ids})."
        ),
        details={"status": res.status, "reasons": res.reasons, "included_evidence": res.evidence_ids},
    )


def _check_source_independence(engine: AssessmentEngine, store: EvidenceStore) -> SelfCheckItem:
    def _exec():
        # 1. Genuine EMSR718 3-source independence check
        real_items = [ev for ev in store.load_all() if not ev.synthetic and ev.kind != "gnss_osnma_auth"]
        real_claim = ClaimRequest.model_validate(
            {
                "claim_id": "selfcheck-indep-real",
                "claim_type": "road_passable",
                "geometry": {"type": "LineString", "coordinates": [[-8.118, 53.505], [-8.095, 53.505]]},
                "claimed_at": "2024-04-15T12:00:00Z",
                "source_label": "Self-check genuine 3-source independence",
                "synthetic": True,
            }
        )
        real_res = engine.assess(real_claim, real_items)
        real_groups = real_res.independence.independent_group_count if real_res.independence else 0

        # 2. Correlated shared-upstream synthetic pair
        poly = {
            "type": "Polygon",
            "coordinates": [[[-8.12, 53.50], [-8.09, 53.50], [-8.09, 53.51], [-8.12, 53.51], [-8.12, 53.50]]],
        }
        cov = {
            "type": "Polygon",
            "coordinates": [[[-8.15, 53.48], [-8.06, 53.48], [-8.06, 53.53], [-8.15, 53.53], [-8.15, 53.48]]],
        }
        shared_a = Evidence(
            id="selfcheck-corr-a",
            kind="flood_extent",
            source="Vendor A",
            observed_at="2026-04-15T10:00:00Z",
            geometry=poly,
            coverage=cov,
            provenance=SourceProvenance(upstream_datasets=["SHARED_S1A_PASS_01"]),
            synthetic=True,
        )
        shared_b = Evidence(
            id="selfcheck-corr-b",
            kind="flood_extent",
            source="Vendor B",
            observed_at="2026-04-15T10:00:00Z",
            geometry=poly,
            coverage=cov,
            provenance=SourceProvenance(upstream_datasets=["SHARED_S1A_PASS_01"]),
            synthetic=True,
        )
        corr_claim = ClaimRequest.model_validate(
            {
                "claim_id": "selfcheck-indep-corr",
                "claim_type": "road_passable",
                "geometry": {"type": "LineString", "coordinates": [[-8.11, 53.505], [-8.10, 53.505]]},
                "claimed_at": "2026-04-15T12:00:00Z",
                "source_label": "Self-check correlated upstream detection",
                "synthetic": True,
            }
        )
        corr_res = engine.assess(corr_claim, [shared_a, shared_b])
        corr_status = corr_res.independence.status if corr_res.independence else "unknown"
        ok = real_groups >= 3 and corr_status == "shared_dependencies_detected"
        return ok, real_groups, corr_status

    (ok, real_groups, corr_status), ms = _run_timed(_exec)
    return SelfCheckItem(
        id="source-independence-analysis",
        pillar="invariants",
        pillar_label="Deterministic Engine Invariants",
        title="Source Independence & Shared-Upstream Detection",
        status="pass" if ok else "fail",
        synthetic=True,
        duration_ms=ms,
        summary=(
            f"Genuine EMSR718 evidence grouped into {real_groups} independent sources; correlated vendor pair "
            f"correctly flagged as '{corr_status}'."
            if ok
            else f"Independence check failed (real_groups={real_groups}, corr_status={corr_status})."
        ),
        details={
            "genuine_independent_groups": real_groups,
            "correlated_pair_status": corr_status,
        },
    )


def _check_failed_auth_and_outside_coverage(engine: AssessmentEngine) -> SelfCheckItem:
    def _exec():
        bad_auth_ev = Evidence(
            id="selfcheck-failed-auth",
            kind="flood_extent",
            source="Tampered Feed",
            observed_at="2026-04-15T10:00:00Z",
            authentication="failed",
            geometry={
                "type": "Polygon",
                "coordinates": [[[-8.12, 53.50], [-8.09, 53.50], [-8.09, 53.51], [-8.12, 53.51], [-8.12, 53.50]]],
            },
            coverage={
                "type": "Polygon",
                "coordinates": [[[-8.15, 53.48], [-8.06, 53.48], [-8.06, 53.53], [-8.15, 53.53], [-8.15, 53.48]]],
            },
            synthetic=True,
        )
        remote_cov_ev = Evidence(
            id="selfcheck-remote-cov",
            kind="flood_extent",
            source="Distant Swath",
            observed_at="2026-04-15T10:00:00Z",
            geometry={
                "type": "Polygon",
                "coordinates": [[[-7.10, 52.10], [-7.05, 52.10], [-7.05, 52.15], [-7.10, 52.15], [-7.10, 52.10]]],
            },
            coverage={
                "type": "Polygon",
                "coordinates": [[[-7.20, 52.00], [-7.00, 52.00], [-7.00, 52.20], [-7.20, 52.20], [-7.20, 52.00]]],
            },
            synthetic=True,
        )
        claim = ClaimRequest.model_validate(
            {
                "claim_id": "selfcheck-auth-and-cov",
                "claim_type": "road_passable",
                "geometry": {"type": "LineString", "coordinates": [[-8.11, 53.505], [-8.10, 53.505]]},
                "claimed_at": "2026-04-15T12:00:00Z",
                "source_label": "Self-check failed auth exclusion & outside coverage",
                "synthetic": True,
            }
        )
        res = engine.assess(claim, [bad_auth_ev, remote_cov_ev])
        ok = (
            res.status == "insufficient_evidence"
            and "AUTHENTICATION_FAILED" in res.reasons
            and "OUTSIDE_COVERAGE" in res.reasons
        )
        return ok, res

    (ok, res), ms = _run_timed(_exec)
    return SelfCheckItem(
        id="auth-exclusion-and-coverage",
        pillar="invariants",
        pillar_label="Deterministic Engine Invariants",
        title="Failed-Auth Exclusion & Non-Oracle Coverage Rule",
        status="pass" if ok else "fail",
        synthetic=True,
        duration_ms=ms,
        summary=(
            "Failed-authentication evidence excluded (AUTHENTICATION_FAILED) and uncovered road refused "
            "a false 'safe' verdict (insufficient_evidence + OUTSIDE_COVERAGE)."
            if ok
            else f"Guard failed (status={res.status}, reasons={res.reasons})."
        ),
        details={"status": res.status, "reasons": res.reasons},
    )


def _check_operational_isolation_and_policies(
    store: EvidenceStore,
    registry: PolicyRegistry,
) -> SelfCheckItem:
    def _exec():
        op_items = store.load_all()
        synthetic_in_op = [ev.id for ev in op_items if ev.synthetic or ev.id.startswith("game-")]
        policy_versions = sorted(spec.policy_version for spec in registry.list_specs())
        required_policies = {"flood-road-0.1", "galileo-osnma-0.1"}
        missing_policies = sorted(required_policies - set(policy_versions))
        ok = len(synthetic_in_op) == 0 and len(missing_policies) == 0
        return ok, len(op_items), synthetic_in_op, policy_versions, missing_policies

    (ok, op_count, synth_in_op, policy_ids, missing_pol), ms = _run_timed(_exec)
    return SelfCheckItem(
        id="operational-store-isolation",
        pillar="isolation",
        pillar_label="Operational Isolation & Contract",
        title="Operational Store Isolation & Policy Registry",
        status="pass" if ok else "fail",
        synthetic=False,
        duration_ms=ms,
        summary=(
            f"Operational store holds {op_count} genuine record(s) with 0 synthetic/game leaks; "
            f"registered policies: {', '.join(policy_ids)}."
            if ok
            else f"Isolation/policy check failed (leaks={synth_in_op}, missing_policies={missing_pol})."
        ),
        details={
            "operational_evidence_count": op_count,
            "synthetic_leaks_detected": synth_in_op,
            "registered_policies": policy_ids,
        },
    )


def run_eip_self_check(
    engine: AssessmentEngine,
    store: EvidenceStore,
    registry: PolicyRegistry,
) -> SelfCheckReport:
    """Execute all 10 live deterministic EIP verification checks without mutating state."""
    t_start = time.perf_counter()

    c_sha, genuine_verified = _check_local_artifact_checksums(store)
    c_core = _check_core_domain_independence()
    c_osnma_gen, c_osnma_tamp, c_osnma_scope = _check_galileo_osnma_and_tamper(engine)
    c_det = _check_determinism(engine, store)
    c_time = _check_decision_time_leakage(engine)
    c_indep = _check_source_independence(engine, store)
    c_cov = _check_failed_auth_and_outside_coverage(engine)
    c_iso = _check_operational_isolation_and_policies(store, registry)

    checks = [
        c_sha,
        c_core,
        c_osnma_gen,
        c_osnma_tamp,
        c_osnma_scope,
        c_det,
        c_time,
        c_indep,
        c_cov,
        c_iso,
    ]
    passed = sum(1 for c in checks if c.status == "pass")
    failed = len(checks) - passed
    total_ms = round((time.perf_counter() - t_start) * 1000.0, 2)
    verified_at = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    canonical_payload = json.dumps(
        [c.model_dump(mode="json") for c in checks],
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    report_sha = hashlib.sha256(canonical_payload).hexdigest()

    return SelfCheckReport(
        verified_at_utc=verified_at,
        overall_status="all_passed" if failed == 0 else "issues_detected",
        passed_count=passed,
        failed_count=failed,
        total_count=len(checks),
        genuine_artifacts_verified=genuine_verified,
        total_duration_ms=total_ms,
        report_sha256=report_sha,
        checks=checks,
        scope_disclosures=[
            "Local SHA-256 verification confirms local file byte integrity only — not upstream provider cryptographic signatures.",
            "Galileo OSNMA verification validates broadcast navigation data bits offline on the archived 2023 test-phase recording — not live anti-replay or user positioning accuracy.",
            "Deterministic invariant checks run on isolated per-request in-memory fixtures (synthetic: true) and never modify the operational evidence store.",
            "Passing all EIP self-checks verifies deterministic engine & artifact integrity — it does NOT certify real-world road safety or operational readiness.",
        ],
    )
