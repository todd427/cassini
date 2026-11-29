import type { OperationalHudModel } from "./hud/hudModel";

interface OperationalHudProps {
  model: OperationalHudModel;
  testId?: string;
}

export function OperationalHud({ model, testId = "operational-hud" }: OperationalHudProps) {
  return (
    <section
      className="ops-hud-panel"
      aria-label={model.title}
      data-testid={testId}
    >
      {/* Top Instrument Strip */}
      <header className="ops-hud-header">
        <div className="ops-hud-title-block">
          <div className="ops-hud-badge-row">
            <span
              className={`pill ${
                model.contextBadgeTone === "synthetic" ? "pill-synthetic" : "pill-replay"
              }`}
            >
              {model.contextLabel}
            </span>
            <span className="ops-hud-mode-tag">{model.modeTag}</span>
          </div>
          <h2 className="ops-hud-title">{model.title}</h2>
          <p className="ops-hud-subtitle">{model.subtitle}</p>
        </div>
        <div className="ops-hud-clock-box" aria-label="Reference UTC clock">
          <span className="ops-hud-clock-label">REF UTC</span>
          <code className="ops-hud-clock-value">{model.utcClock}</code>
        </div>
      </header>

      {/* Primary Non-Oracle Verdict & Caution Banner */}
      <div
        className={`ops-hud-verdict ops-tone-${model.verdictTone}`}
        data-testid={`${testId}-verdict`}
      >
        <div className="ops-hud-verdict-top">
          <strong className="ops-hud-verdict-label">{model.verdictLabel}</strong>
          <code className="ops-hud-verdict-code">{model.verdictCode}</code>
        </div>
        <p className="ops-hud-verdict-caution">{model.verdictCaution}</p>
      </div>

      {/* 4-Cell Annunciator Strip */}
      <div className="ops-hud-annunciators" role="list" aria-label="Status annunciators">
        {model.annunciators.map((ann) => (
          <div
            key={ann.id}
            role="listitem"
            className={`ops-annunciator ops-tone-${ann.tone}`}
            data-testid={`${testId}-ann-${ann.id}`}
          >
            <span className="ops-ann-label">{ann.label}</span>
            <strong className="ops-ann-value">{ann.value}</strong>
            {ann.detail && <span className="ops-ann-detail">{ann.detail}</span>}
          </div>
        ))}
      </div>

      {/* Quantitative Telemetry & Sensor Gauges */}
      {model.gauges.length > 0 && (
        <div className="ops-hud-section">
          <div className="ops-hud-section-head">
            <h3>Telemetry &amp; Sensor Instruments</h3>
            <span className="ops-hud-section-count">{model.gauges.length} active</span>
          </div>
          <div className="ops-gauge-grid" data-testid={`${testId}-gauges`}>
            {model.gauges.map((g) => (
              <div key={g.id} className={`ops-gauge-card ops-tone-${g.tone}`}>
                <div className="ops-gauge-top">
                  <span className="ops-gauge-label">{g.label}</span>
                  <strong className="ops-gauge-value">{g.valueText}</strong>
                </div>
                <div className="ops-gauge-track" aria-hidden="true">
                  {g.pct !== null && (
                    <div
                      className={`ops-gauge-fill ops-fill-${g.tone}`}
                      style={{ width: `${g.pct}%` }}
                    />
                  )}
                  {typeof g.thresholdPct === "number" && (
                    <span
                      className="ops-gauge-threshold"
                      style={{ left: `${g.thresholdPct}%` }}
                    />
                  )}
                </div>
                <span className="ops-gauge-sub">{g.subtext}</span>
              </div>
            ))}
          </div>
        </div>
      )}

      {/* Interactive Tactical Corridors (Game Mode) */}
      {model.corridors.length > 0 && (
        <div className="ops-hud-section">
          <div className="ops-hud-section-head">
            <h3>Reachable Corridors (Direct Dispatch)</h3>
            <span className="ops-hud-section-count">{model.corridors.length} links</span>
          </div>
          <div className="ops-corridor-list" data-testid={`${testId}-corridors`}>
            {model.corridors.map((c) => (
              <div
                key={c.id}
                className={`ops-corridor-row ${c.isFocused ? "ops-corridor-focused" : ""}`}
              >
                <div className="ops-corridor-info">
                  <div className="ops-corridor-title-row">
                    <strong>
                      {c.hotkey !== null && <kbd className="hotkey-kbd">{c.hotkey}</kbd>}{" "}
                      → {c.destination}
                    </strong>
                    <span className="ops-corridor-metrics">
                      {c.distanceKm} km · +{c.travelTimeMin}m · -{c.fuelCost} fuel
                    </span>
                  </div>
                  <div className="ops-corridor-badges">
                    <span className={`ops-mini-pill ops-tone-${c.eipTone}`}>
                      {c.eipStatusLabel}
                    </span>
                    {c.hazardLabel && (
                      <span className="ops-mini-pill ops-tone-danger">{c.hazardLabel}</span>
                    )}
                    {c.droneVerified && !c.hazardLabel && (
                      <span className="ops-mini-pill ops-tone-water">DRONE SCANNED</span>
                    )}
                  </div>
                </div>
                <div className="ops-corridor-actions">
                  {model.onDriveEdge && (
                    <button
                      type="button"
                      className="btn-primary ops-btn-sm"
                      disabled={Boolean(model.busy) || !c.canDrive}
                      onClick={() => model.onDriveEdge?.(c.id)}
                      data-testid={`${testId}-drive-${c.id}`}
                    >
                      Drive →
                    </button>
                  )}
                  {model.onDroneEdge && (
                    <button
                      type="button"
                      className="btn-secondary ops-btn-sm"
                      disabled={Boolean(model.busy) || !c.canDrone}
                      onClick={() => model.onDroneEdge?.(c.id)}
                      data-testid={`${testId}-drone-${c.id}`}
                    >
                      {c.droneVerified ? "Scanned" : "Drone"}
                    </button>
                  )}
                  {model.onInspectEdge && (
                    <button
                      type="button"
                      className="btn-ghost ops-btn-sm"
                      disabled={Boolean(model.busy)}
                      onClick={() => model.onInspectEdge?.(c.id)}
                      data-testid={`${testId}-inspect-${c.id}`}
                    >
                      EIP
                    </button>
                  )}
                </div>
              </div>
            ))}
          </div>
        </div>
      )}

      {/* Evidence & Intel Feeds Matrix */}
      <div className="ops-hud-section">
        <div className="ops-hud-section-head">
          <h3>Evidence &amp; Intel Feeds</h3>
          <span className="ops-hud-section-count">{model.feeds.length} source(s)</span>
        </div>
        {model.feeds.length === 0 ? (
          <p className="ops-hud-empty">No evidence records loaded in active store.</p>
        ) : (
          <div className="ops-feed-list" data-testid={`${testId}-feeds`}>
            {model.feeds.map((feed) => (
              <div key={feed.id} className="ops-feed-row">
                <div className="ops-feed-top">
                  <strong className="ops-feed-name">{feed.name}</strong>
                  <div className="ops-feed-pills">
                    <span className="ops-mini-pill ops-tone-muted">{feed.roleLabel}</span>
                    <span className={`ops-mini-pill ops-tone-${feed.tone}`}>
                      {feed.statusLabel}
                    </span>
                  </div>
                </div>
                <div className="ops-feed-meta">
                  <span>
                    Obs: <code>{feed.observedAt ?? "Unknown (null)"}</code> ({feed.ageText})
                  </span>
                  <span>Auth: {feed.authLabel}</span>
                  <span>{feed.provenanceNote}</span>
                  {feed.sha256Short && (
                    <span>
                      SHA: <code>{feed.sha256Short}…</code>
                    </span>
                  )}
                </div>
              </div>
            ))}
          </div>
        )}
      </div>

      {/* Live Alerts / Reason Tape */}
      {model.alerts.length > 0 && (
        <div className="ops-hud-section">
          <div className="ops-hud-section-head">
            <h3>Active Reason Codes &amp; Alert Tape</h3>
            <span className="ops-hud-section-count">{model.alerts.length}</span>
          </div>
          <ul className="ops-alert-tape">
            {model.alerts.map((al, idx) => (
              <li key={idx} className={`ops-alert-item ops-alert-${al.tone}`}>
                <code className="ops-alert-time">{al.timeLabel}</code>
                <span>{al.text}</span>
              </li>
            ))}
          </ul>
        </div>
      )}

      {/* Limitations & Traceability Footer */}
      <footer className="ops-hud-footer">
        {model.limitations.length > 0 && (
          <ul className="ops-hud-limits">
            {model.limitations.slice(0, 2).map((lim, idx) => (
              <li key={idx}>{lim}</li>
            ))}
          </ul>
        )}
        {model.traceabilityLine && (
          <code className="ops-hud-trace">{model.traceabilityLine}</code>
        )}
      </footer>
    </section>
  );
}
