import type { ReactNode } from "react";
import type { ViewportLayoutMode } from "./hud/hudModel";

interface PlanHudViewportProps {
  layoutMode: ViewportLayoutMode;
  onLayoutModeChange: (mode: ViewportLayoutMode) => void;
  planTitle: string;
  hudTitle?: string;
  planSlot: ReactNode;
  hudSlot: ReactNode;
  testIdPrefix?: string;
}

export function PlanHudViewport({
  layoutMode,
  onLayoutModeChange,
  planTitle,
  hudTitle = "Operational HUD",
  planSlot,
  hudSlot,
  testIdPrefix = "viewport",
}: PlanHudViewportProps) {
  return (
    <div
      className={`plan-hud-viewport layout-${layoutMode}`}
      data-testid={`${testIdPrefix}-container`}
      data-layout-mode={layoutMode}
    >
      <div
        className="plan-hud-bar"
        role="toolbar"
        aria-label="Plan view and Operational HUD layout controls"
      >
        <div className="plan-hud-segmented" role="group" aria-label="Viewport display mode">
          <button
            type="button"
            className={`plan-hud-tab ${layoutMode === "plan" ? "plan-hud-tab-active" : ""}`}
            aria-pressed={layoutMode === "plan"}
            onClick={() => onLayoutModeChange("plan")}
            data-testid={`${testIdPrefix}-mode-plan`}
          >
            {planTitle}
          </button>
          <button
            type="button"
            className={`plan-hud-tab ${layoutMode === "split" ? "plan-hud-tab-active" : ""}`}
            aria-pressed={layoutMode === "split"}
            onClick={() => onLayoutModeChange("split")}
            data-testid={`${testIdPrefix}-mode-split`}
          >
            Split · Plan + HUD
          </button>
          <button
            type="button"
            className={`plan-hud-tab ${layoutMode === "hud" ? "plan-hud-tab-active" : ""}`}
            aria-pressed={layoutMode === "hud"}
            onClick={() => onLayoutModeChange("hud")}
            data-testid={`${testIdPrefix}-mode-hud`}
          >
            {hudTitle}
          </button>
        </div>

        <div className="plan-hud-bar-actions">
          <span className="plan-hud-hint">
            Easy → Real · <kbd className="hotkey-kbd">H</kbd> Cycle View
          </span>
          {layoutMode === "plan" && (
            <button
              type="button"
              className="btn-ghost plan-hud-quick-btn"
              onClick={() => onLayoutModeChange("split")}
              data-testid={`${testIdPrefix}-quick-split`}
            >
              ◫ Split HUD
            </button>
          )}
          {layoutMode === "split" && (
            <>
              <button
                type="button"
                className="btn-ghost plan-hud-quick-btn"
                onClick={() => onLayoutModeChange("plan")}
                title={`Expand ${planTitle} over ${hudTitle}`}
                data-testid={`${testIdPrefix}-expand-plan`}
              >
                ⤢ Expand Plan
              </button>
              <button
                type="button"
                className="btn-ghost plan-hud-quick-btn"
                onClick={() => onLayoutModeChange("hud")}
                title={`Expand ${hudTitle} over ${planTitle}`}
                data-testid={`${testIdPrefix}-expand-hud`}
              >
                ⤢ Expand HUD
              </button>
            </>
          )}
          {layoutMode === "hud" && (
            <>
              <button
                type="button"
                className="btn-ghost plan-hud-quick-btn"
                onClick={() => onLayoutModeChange("split")}
                data-testid={`${testIdPrefix}-restore-split`}
              >
                ◫ Split Plan + HUD
              </button>
              <button
                type="button"
                className="btn-ghost plan-hud-quick-btn"
                onClick={() => onLayoutModeChange("plan")}
                data-testid={`${testIdPrefix}-expand-plan`}
              >
                ↩ Plan View
              </button>
            </>
          )}
        </div>
      </div>

      <div className={`plan-hud-grid layout-${layoutMode}`}>
        {/* Keep Plan View mounted so MapLibre preserves zoom/pan across Plan <-> Split <-> HUD */}
        <div
          className={`plan-hud-pane plan-hud-pane-plan ${
            layoutMode === "hud" ? "plan-hud-pane-hidden" : ""
          }`}
          aria-hidden={layoutMode === "hud"}
          data-testid={`${testIdPrefix}-plan-pane`}
        >
          {layoutMode === "split" && (
            <div className="pane-mini-header">
              <span className="pane-mini-title">{planTitle}</span>
              <button
                type="button"
                className="pane-mini-expand"
                onClick={() => onLayoutModeChange("plan")}
                aria-label={`Expand ${planTitle} full width`}
                data-testid={`${testIdPrefix}-pane-expand-plan`}
              >
                ⤢ Expand
              </button>
            </div>
          )}
          {planSlot}
        </div>

        {layoutMode !== "plan" && (
          <div
            className="plan-hud-pane plan-hud-pane-hud"
            data-testid={`${testIdPrefix}-hud-pane`}
          >
            {layoutMode === "split" && (
              <div className="pane-mini-header">
                <span className="pane-mini-title">{hudTitle}</span>
                <button
                  type="button"
                  className="pane-mini-expand"
                  onClick={() => onLayoutModeChange("hud")}
                  aria-label={`Expand ${hudTitle} full width`}
                  data-testid={`${testIdPrefix}-pane-expand-hud`}
                >
                  ⤢ Expand
                </button>
              </div>
            )}
            {hudSlot}
          </div>
        )}
      </div>
    </div>
  );
}
