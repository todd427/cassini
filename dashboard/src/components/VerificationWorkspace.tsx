import { useCallback, useEffect, useMemo, useState } from "react";
import {
  API_BASE_URL,
  ApiError,
  runEipSelfCheck,
  type SelfCheckItem,
  type SelfCheckReport,
} from "../api/client";

interface VerificationWorkspaceProps {
  mockMode: boolean;
}

const PILLAR_ORDER: Array<{ id: SelfCheckItem["pillar"]; title: string; subtitle: string }> = [
  {
    id: "integrity",
    title: "1. Artifact & Architectural Integrity",
    subtitle: "Re-hashes genuine archived provider files on disk and guards core/ boundaries.",
  },
  {
    id: "cryptography",
    title: "2. Local 4-Layer Galileo OSNMA Cryptography",
    subtitle: "Live Merkle, ECDSA P-256, TESLA, and HMAC-SHA-256 verification + 1-bit tamper test.",
  },
  {
    id: "invariants",
    title: "3. Deterministic Engine Invariants",
    subtitle: "Isolated checks for repeat-run determinism, decision-time leakage, independence & coverage.",
  },
  {
    id: "isolation",
    title: "4. Operational Isolation & Policy Contract",
    subtitle: "Confirms zero synthetic game leaks in operational store and full policy registration.",
  },
];

export function VerificationWorkspace({ mockMode }: VerificationWorkspaceProps) {
  const [report, setReport] = useState<SelfCheckReport | null>(null);
  const [running, setRunning] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const handleRunVerification = useCallback(async () => {
    setRunning(true);
    setError(null);
    try {
      const res = await runEipSelfCheck();
      setReport(res);
    } catch (err) {
      setReport(null);
      if (err instanceof ApiError) {
        setError(err.details.length > 0 ? `${err.message}: ${err.details.join("; ")}` : err.message);
      } else {
        setError(
          `Could not reach EIP Self-Verification API at ${API_BASE_URL}/v1/verify/self-check.`,
        );
      }
    } finally {
      setRunning(false);
    }
  }, []);

  useEffect(() => {
    if (mockMode) return;
    void handleRunVerification();
  }, [mockMode, handleRunVerification]);

  const checksByPillar = useMemo(() => {
    const map = new Map<SelfCheckItem["pillar"], SelfCheckItem[]>();
    for (const p of PILLAR_ORDER) map.set(p.id, []);
    for (const c of report?.checks ?? []) {
      const list = map.get(c.pillar);
      if (list) list.push(c);
    }
    return map;
  }, [report]);

  const handleDownloadJson = () => {
    if (!report) return;
    const blob = new Blob([JSON.stringify(report, null, 2)], { type: "application/json" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `eip-verification-report-${report.verified_at_utc.replace(/[:]/g, "-")}.json`;
    a.click();
    URL.revokeObjectURL(url);
  };

  if (mockMode) {
    return (
      <main id="main-content" className="verify-shell" data-testid="verification-workspace">
        <section className="game-mock-notice" data-testid="verification-mock-notice">
          <h2>Live EIP Self-Verification requires the Real Backend API</h2>
          <p>
            EIP never fabricates verification outcomes in Mock Mode. Switch off{" "}
            <strong>Mock Mode</strong> in the top-right bar to run live SHA-256 disk checks, 4-layer
            Galileo OSNMA cryptography, and engine invariant checks against{" "}
            <code>{API_BASE_URL}</code>.
          </p>
        </section>
      </main>
    );
  }

  return (
    <main id="main-content" className="verify-shell" data-testid="verification-workspace">
      <section className="verify-hero" aria-label="EIP live self-verification summary">
        <div className="verify-hero-top">
          <div>
            <div className="context-ribbon-group">
              <span className="exec-eyebrow">EIP Live Self-Verification Suite</span>
              <span className="pill pill-api-ok">LIVE BACKEND DIAGNOSTICS</span>
              <span className="pill pill-replay">ZERO OPERATIONAL MUTATION</span>
            </div>
            <h2 className="verify-title">
              Deterministic Integrity, Cryptography &amp; Policy Verification
            </h2>
            <p className="game-tagline">
              Runs live against <code>POST /v1/verify/self-check</code> — re-hashing archived
              provider files, verifying Galileo OSNMA cryptographically, and auditing engine
              invariants on isolated fixtures.
            </p>
          </div>
          <div className="verify-actions">
            <button
              type="button"
              className="btn-primary"
              onClick={() => void handleRunVerification()}
              disabled={running}
              data-testid="run-verification-btn"
            >
              {running ? "Running 10 Live Checks…" : "↻ Run Full Verification"}
            </button>
            <button
              type="button"
              className="btn-secondary"
              onClick={handleDownloadJson}
              disabled={!report || running}
              data-testid="download-audit-json"
            >
              ↓ Export Audit JSON
            </button>
          </div>
        </div>

        {report && (
          <div className="tactical-hud-grid" data-testid="verification-summary-grid">
            <div
              className={`hud-stat ${
                report.failed_count > 0 ? "hud-stat-danger" : ""
              }`}
              data-testid="verification-pass-count"
            >
              <div className="hud-stat-top">
                <span>Checks Passed</span>
                <strong>
                  {report.passed_count} / {report.total_count}
                </strong>
              </div>
              <div className="score-track">
                <div
                  className={`score-fill ${
                    report.failed_count === 0 ? "score-fill-high" : "score-fill-mid"
                  }`}
                  style={{
                    width: `${Math.round(
                      (report.passed_count / Math.max(1, report.total_count)) * 100,
                    )}%`,
                  }}
                />
              </div>
              <span className="hud-sub">
                Status:{" "}
                <strong>
                  {report.overall_status === "all_passed"
                    ? "ALL CHECKS PASSED"
                    : `${report.failed_count} ISSUE(S) DETECTED`}
                </strong>
              </span>
            </div>

            <div className="hud-stat" data-testid="verification-artifacts-count">
              <div className="hud-stat-top">
                <span>Genuine Local Artifacts</span>
                <strong>{report.genuine_artifacts_verified} SHA-256 Verified</strong>
              </div>
              <span className="hud-sub">
                Re-hashed raw files on disk against declared provenance digests
              </span>
            </div>

            <div className="hud-stat">
              <div className="hud-stat-top">
                <span>Total Execution Time</span>
                <strong>{report.total_duration_ms.toFixed(1)} ms</strong>
              </div>
              <span className="hud-sub">
                Verified UTC: <code className="utc-code">{report.verified_at_utc}</code>
              </span>
            </div>

            <div className="hud-stat">
              <div className="hud-stat-top">
                <span>Report Fingerprint</span>
                <strong>SHA-256</strong>
              </div>
              <span className="hud-sub">
                <code className="hash-code">{report.report_sha256.slice(0, 24)}…</code>
              </span>
            </div>
          </div>
        )}
      </section>

      {error && (
        <div className="banner banner-error" role="alert" data-testid="verification-error">
          <span>{error}</span>
          <button
            type="button"
            className="btn-ghost"
            onClick={() => void handleRunVerification()}
          >
            Retry
          </button>
        </div>
      )}

      {report && (
        <div className="verify-pillars-grid">
          {PILLAR_ORDER.map((pillar) => {
            const items = checksByPillar.get(pillar.id) ?? [];
            const pillarPassed = items.filter((c) => c.status === "pass").length;
            return (
              <section
                key={pillar.id}
                className="panel"
                aria-label={pillar.title}
                data-testid={`verify-pillar-${pillar.id}`}
              >
                <div className="panel-header">
                  <h2>{pillar.title}</h2>
                  <span className="panel-tag">
                    {pillarPassed}/{items.length} PASS
                  </span>
                </div>
                <p className="field-help">{pillar.subtitle}</p>

                <div className="verify-check-list">
                  {items.map((check) => (
                    <article
                      key={check.id}
                      className={`verify-check-card ${
                        check.status === "pass" ? "verify-check-pass" : "verify-check-fail"
                      }`}
                      data-testid={`verify-check-${check.id}`}
                    >
                      <div className="finding-header">
                        <div className="badge-row">
                          <span
                            className={`mini-badge ${
                              check.status === "pass" ? "verify-badge-pass" : "mini-danger"
                            }`}
                          >
                            {check.status === "pass" ? "✓ PASS" : "✕ FAIL"}
                          </span>
                          <span
                            className={`mini-badge ${
                              check.synthetic ? "mini-synth" : "mini-real"
                            }`}
                          >
                            {check.synthetic ? "ISOLATED SYNTHETIC INVARIANT" : "GENUINE ARTIFACT"}
                          </span>
                        </div>
                        <span className="verify-duration">{check.duration_ms.toFixed(1)} ms</span>
                      </div>

                      <h3 className="intel-title">{check.title}</h3>
                      <p className="intel-body">{check.summary}</p>

                      <details className="raw-json-details">
                        <summary>Inspect Verification Proof</summary>
                        <pre>{JSON.stringify(check.details, null, 2)}</pre>
                      </details>
                    </article>
                  ))}
                </div>
              </section>
            );
          })}
        </div>
      )}

      {report && (
        <section className="panel verify-scope-panel" aria-label="Verification scope disclosures">
          <div className="panel-header">
            <h2>Honest Verification Scope &amp; Non-Oracle Disclosures</h2>
            <span className="panel-tag">Epistemic Boundaries</span>
          </div>
          <ul className="limitations-list">
            {report.scope_disclosures.map((line, idx) => (
              <li key={idx}>{line}</li>
            ))}
          </ul>
        </section>
      )}
    </main>
  );
}
