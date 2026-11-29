"""Tests for the live deterministic EIP Self-Verification endpoint (/v1/verify/self-check)."""

from __future__ import annotations

from fastapi.testclient import TestClient

from api.main import create_app


def test_self_check_runs_all_ten_live_checks_without_mutating_operational_store() -> None:
    app = create_app()
    client = TestClient(app)

    before_ev = client.get("/v1/evidence").json()

    res = client.post("/v1/verify/self-check")
    assert res.status_code == 200
    assert "X-EIP-Assessed-At" in res.headers

    body = res.json()
    assert body["overall_status"] == "all_passed"
    assert body["total_count"] == 10
    assert body["passed_count"] == 10
    assert body["failed_count"] == 0
    assert body["genuine_artifacts_verified"] >= 4
    assert len(body["report_sha256"]) == 64
    assert len(body["scope_disclosures"]) >= 3

    check_ids = {c["id"] for c in body["checks"]}
    assert {
        "local-artifact-sha256",
        "core-domain-independence",
        "galileo-osnma-genuine",
        "galileo-osnma-tamper",
        "galileo-position-scope-guard",
        "engine-determinism",
        "temporal-decision-time-guard",
        "source-independence-analysis",
        "auth-exclusion-and-coverage",
        "operational-store-isolation",
    } == check_ids

    # Operational store must be completely untouched after running self-checks
    after_ev = client.get("/v1/evidence").json()
    assert after_ev == before_ev
