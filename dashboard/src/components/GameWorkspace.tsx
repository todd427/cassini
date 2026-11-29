import { useCallback, useEffect, useMemo, useState } from "react";
import {
  API_BASE_URL,
  ApiError,
  fetchTacticalMissions,
  sendTacticalAction,
  startTacticalMission,
} from "../api/client";
import { tacticalSfx } from "../audio/sfx";
import {
  INDEPENDENCE_LABELS,
  REASON_EXPLANATIONS,
  STATUS_META,
} from "../types/contract";
import type {
  TacticalMissionSummary,
  TacticalSnapshotResponse,
  VerificationStamp,
} from "../types/game";
import { EvidenceGraphView } from "./EvidenceGraphView";
import { GameMap } from "./GameMap";
import { OperationalHud } from "./OperationalHud";
import { PlanHudViewport } from "./PlanHudViewport";
import { buildGameHudModel, type ViewportLayoutMode } from "./hud/hudModel";

interface GameWorkspaceProps {
  mockMode: boolean;
  theme?: "dark" | "light";
}

interface MissionMedal {
  bestScore: number;
  rank: string;
  completed: boolean;
}

interface CampaignProgress {
  completedDailySeeds: string[];
  bestDailyScoreBySeed: Record<string, number>;
  medalsByMission: Record<string, MissionMedal>;
}

const CAMPAIGN_STORAGE_KEY = "criticallink_campaign_progress_v2";

function loadCampaignProgress(): CampaignProgress {
  try {
    const raw = window.localStorage.getItem(CAMPAIGN_STORAGE_KEY);
    if (!raw) {
      return { completedDailySeeds: [], bestDailyScoreBySeed: {}, medalsByMission: {} };
    }
    const parsed = JSON.parse(raw) as Partial<CampaignProgress>;
    return {
      completedDailySeeds: Array.isArray(parsed.completedDailySeeds)
        ? parsed.completedDailySeeds
        : [],
      bestDailyScoreBySeed:
        parsed.bestDailyScoreBySeed && typeof parsed.bestDailyScoreBySeed === "object"
          ? parsed.bestDailyScoreBySeed
          : {},
      medalsByMission:
        parsed.medalsByMission && typeof parsed.medalsByMission === "object"
          ? parsed.medalsByMission
          : {},
    };
  } catch {
    return { completedDailySeeds: [], bestDailyScoreBySeed: {}, medalsByMission: {} };
  }
}

function recordCampaignResult(
  missionId: string,
  dailySeed: string | null,
  score: number,
  rank: string,
  victory: boolean,
): CampaignProgress {
  const prev = loadCampaignProgress();
  const nextDailySeeds = new Set(prev.completedDailySeeds);
  const nextDailyBest = { ...prev.bestDailyScoreBySeed };
  const nextMedals = { ...prev.medalsByMission };

  if (dailySeed) {
    nextDailyBest[dailySeed] = Math.max(nextDailyBest[dailySeed] ?? 0, score);
    if (victory) nextDailySeeds.add(dailySeed);
  } else {
    const existing = nextMedals[missionId];
    const improved = !existing || score >= existing.bestScore;
    nextMedals[missionId] = {
      bestScore: Math.max(existing?.bestScore ?? 0, score),
      rank: improved ? rank : existing.rank,
      completed: Boolean(existing?.completed || victory),
    };
  }

  const next: CampaignProgress = {
    completedDailySeeds: Array.from(nextDailySeeds),
    bestDailyScoreBySeed: nextDailyBest,
    medalsByMission: nextMedals,
  };
  try {
    window.localStorage.setItem(CAMPAIGN_STORAGE_KEY, JSON.stringify(next));
  } catch {
    // ignore storage errors
  }
  return next;
}

function syncMissionUrl(missionId: string): void {
  if (typeof window === "undefined") return;
  const url = new URL(window.location.href);
  url.searchParams.set("mode", "game");
  url.searchParams.set("mission", missionId);
  window.history.replaceState({}, "", url.toString());
}

const STAMP_LABELS: Record<VerificationStamp, string> = {
  accept: "✓ Accept",
  flag_stale: "▲ Stale",
  flag_correlated: "⇄ Correlated",
  flag_unverified: "✕ Unverified",
};

const CATEGORY_LABELS: Record<string, string> = {
  satellite_imagery: "Satellite Imagery",
  official_notice: "Official Notice",
  hydrometric_gauge: "Hydrometric Gauge",
  meteorological_station: "Weather Station",
  social_media: "Social Media Post",
  eyewitness_report: "Eyewitness Call",
  automated_sensor: "Automated Feed",
};

export function GameWorkspace({ mockMode, theme = "dark" }: GameWorkspaceProps) {
  const [missions, setMissions] = useState<TacticalMissionSummary[]>([]);
  const [activeMissionId, setActiveMissionId] = useState<string>("mission-001");
  const [snapshot, setSnapshot] = useState<TacticalSnapshotResponse | null>(null);
  const [expandedFiledIds, setExpandedFiledIds] = useState<Record<string, boolean>>({});
  const [leftCollapsed, setLeftCollapsed] = useState(false);
  const [rightCollapsed, setRightCollapsed] = useState(false);
  const [viewportLayout, setViewportLayout] = useState<ViewportLayoutMode>("plan");
  const [resetViewSignal, setResetViewSignal] = useState(0);
  const [liveClockEnabled, setLiveClockEnabled] = useState(false);
  const [sfxMuted, setSfxMuted] = useState(false);
  const [droneScanEdgeId, setDroneScanEdgeId] = useState<string | null>(null);
  const [mapToast, setMapToast] = useState<{
    id: number;
    tone: "info" | "warning" | "hazard" | "verified";
    text: string;
  } | null>(null);
  const [campaignProgress, setCampaignProgress] = useState<CampaignProgress>(() =>
    loadCampaignProgress(),
  );
  const [showMedalBoard, setShowMedalBoard] = useState(false);
  const [showHowToPlay, setShowHowToPlay] = useState<boolean>(() => {
    try {
      return window.localStorage.getItem("criticallink_guide_dismissed_v1") !== "1";
    } catch {
      return false;
    }
  });
  const [linkCopied, setLinkCopied] = useState(false);
  const [seedCounter, setSeedCounter] = useState(1);

  const dismissHowToPlay = () => {
    setShowHowToPlay(false);
    try {
      window.localStorage.setItem("criticallink_guide_dismissed_v1", "1");
    } catch {
      // ignore storage errors
    }
  };

  const showToast = useCallback(
    (tone: "info" | "warning" | "hazard" | "verified", text: string) => {
      setMapToast({ id: Date.now(), tone, text });
    },
    [],
  );

  useEffect(() => {
    if (!mapToast) return;
    const t = window.setTimeout(() => setMapToast(null), 3200);
    return () => window.clearTimeout(t);
  }, [mapToast]);

  const handleToggleSfx = () => {
    const nextMuted = !sfxMuted;
    setSfxMuted(nextMuted);
    tacticalSfx.setMuted(nextMuted);
    if (!nextMuted) tacticalSfx.playRadioSelect();
  };

  const [loading, setLoading] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [copied, setCopied] = useState(false);

  const loadMission = useCallback(async (missionId: string) => {
    setLoading(true);
    setError(null);
    setCopied(false);
    setLiveClockEnabled(false);
    setExpandedFiledIds({});
    try {
      const snap = await startTacticalMission(missionId);
      setSnapshot(snap);
      setActiveMissionId(snap.mission_id);
      syncMissionUrl(snap.mission_id);
    } catch (err) {
      setSnapshot(null);
      if (err instanceof ApiError) {
        setError(err.details.length > 0 ? `${err.message}: ${err.details.join("; ")}` : err.message);
      } else {
        setError(
          `Could not reach CriticalLink Tactical API at ${API_BASE_URL}. Ensure the live EIP backend is running.`,
        );
      }
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    if (mockMode) return;
    let cancelled = false;
    setLoading(true);
    fetchTacticalMissions()
      .then((res) => {
        if (cancelled) return;
        setMissions(res.items);
        // Honor shareable URL ?mission=... deep link if present, otherwise default to mission-001
        const urlMission =
          typeof window !== "undefined"
            ? new URLSearchParams(window.location.search).get("mission")
            : null;
        const defaultId =
          urlMission &&
          (urlMission.startsWith("daily") || res.items.some((m) => m.id === urlMission))
            ? urlMission
            : res.items.find((m) => m.id === "mission-001")?.id ?? res.items[0]?.id ?? "mission-001";
        void loadMission(defaultId);
      })
      .catch((err) => {
        if (cancelled) return;
        setLoading(false);
        setError(
          err instanceof Error
            ? `CriticalLink Tactical API unreachable at ${API_BASE_URL} (${err.message}).`
            : `CriticalLink Tactical API unreachable at ${API_BASE_URL}.`,
        );
      });
    return () => {
      cancelled = true;
    };
  }, [mockMode, loadMission]);

  const dispatchAction = useCallback(
    async (
      action:
        | "move"
        | "stamp"
        | "drone"
        | "tick"
        | "inspect_edge"
        | "select_unit"
        | "verify_osnma",
      extra: {
        edge_id?: string;
        dispatch_id?: string;
        stamp?: VerificationStamp;
        unit_id?: string;
        tick_minutes?: number;
      } = {},
    ) => {
      if (!snapshot) return;
      setBusy(true);
      setError(null);
      try {
        const prev = snapshot;
        const next = await sendTacticalAction(snapshot.mission_id, {
          state: snapshot.state,
          action,
          ...extra,
        });
        setSnapshot(next);

        // Trigger crisp Web Audio synth feedback & map tactical toast callouts!
        const escalated = next.storm_phase > prev.storm_phase;
        const newlyResolvedSos =
          Object.keys(next.state.completed_call_ids).length >
          Object.keys(prev.state.completed_call_ids).length;

        if (action === "verify_osnma" && extra.dispatch_id) {
          const audited = next.dispatches.find((d) => d.id === extra.dispatch_id);
          const failed = audited?.osnma_result?.status === "authentication_failed";
          tacticalSfx.playOsnmaVerify(!failed);
          showToast(
            failed ? "hazard" : "verified",
            failed
              ? "🔐 GALILEO OSNMA FAILED: 1-bit ephemeris tamper / HMAC mismatch detected!"
              : "🔐 GALILEO OSNMA VERIFIED: Broadcast nav bits authentic (not road safety).",
          );
        } else if (action === "stamp" && extra.dispatch_id) {
          const stamped = next.dispatches.find((d) => d.id === extra.dispatch_id);
          tacticalSfx.playStamp(Boolean(stamped?.stamp_correct));
          if (stamped) {
            showToast(
              stamped.stamp_correct ? "verified" : "warning",
              stamped.stamp_correct
                ? `✓ STAMP CONFIRMED: ${stamped.title}`
                : `⚠ AUDIT MISMATCH: Check raw metadata on ${stamped.title}`,
            );
          }
        } else if (action === "drone" && extra.edge_id) {
          setDroneScanEdgeId(extra.edge_id);
          const scanned = next.edges.find((e) => e.id === extra.edge_id);
          const haz = scanned?.discovered_hazard && scanned.discovered_hazard !== "clear";
          tacticalSfx.playDroneScan(Boolean(haz));
          showToast(
            haz ? "hazard" : "verified",
            haz
              ? `✦ DRONE RECON: ${scanned?.discovered_hazard?.replace("_", " ").toUpperCase()} ON ${scanned?.label}`
              : `✦ DRONE RECON: NO VISIBLE FLOODING ON ${scanned?.label ?? "CORRIDOR"}`,
          );
        } else if (action === "select_unit") {
          tacticalSfx.playRadioSelect();
        } else if (action === "move" && next.last_move) {
          if (next.last_move.hit_hazard) {
            tacticalSfx.playHazardHit();
            showToast(
              "hazard",
              `⚠ HAZARD HIT (${next.last_move.hazard_type.replace("_", " ").toUpperCase()}) · -35% INTEGRITY · RETREATING!`,
            );
          } else if (next.last_move.hazard_type === "shallow_flood") {
            tacticalSfx.playShallowFord();
            showToast("verified", "≈ 4×4 FORDED SHALLOW FLOODWATER (+2 min wading)");
          } else {
            tacticalSfx.playDrive();
          }
        }

        if (newlyResolvedSos && next.state.status === "active") {
          tacticalSfx.playSosResolved();
          showToast("verified", "✓ DISTRESS CALL RESOLVED!");
        } else if (escalated && next.state.status === "active") {
          tacticalSfx.playStormEscalation();
          showToast("warning", `⚡ ${next.storm_phase_label.toUpperCase()} — FLOODWATERS EXPANDING!`);
        }

        if (next.state.status !== "active") {
          setLiveClockEnabled(false);
          if (next.state.status === "victory") {
            tacticalSfx.playVictory();
            showToast("verified", `★ ${next.debrief?.rank_label ?? "MISSION COMPLETE"}!`);
          } else {
            tacticalSfx.playFailure();
            showToast("hazard", "⚠ CONVOY STRANDED — MISSION ENDED");
          }
          if (next.debrief) {
            setCampaignProgress(
              recordCampaignResult(
                next.mission_id,
                next.daily_seed,
                next.debrief.total_score,
                next.debrief.rank_label,
                next.state.status === "victory",
              ),
            );
          }
        }
      } catch (err) {
        if (err instanceof ApiError) {
          setError(err.details.length > 0 ? `${err.message}: ${err.details.join("; ")}` : err.message);
        } else {
          setError(err instanceof Error ? err.message : "Tactical action failed.");
        }
      } finally {
        setBusy(false);
      }
    },
    [snapshot, showToast],
  );

  useEffect(() => {
    if (!liveClockEnabled || !snapshot || snapshot.state.status !== "active" || busy) return;
    const timer = window.setInterval(() => {
      void dispatchAction("tick", { tick_minutes: 1 });
    }, 3500);
    return () => window.clearInterval(timer);
  }, [liveClockEnabled, snapshot, busy, dispatchAction]);

  const handleShuffleDailySeed = () => {
    const nextCount = seedCounter + 1;
    setSeedCounter(nextCount);
    const customSeed = `custom-${nextCount}-${Math.floor(100 + Math.random() * 899)}`;
    void loadMission(`daily-${customSeed}`);
  };

  const handleCopyChallengeLink = async () => {
    if (!snapshot || typeof window === "undefined") return;
    const url = new URL(window.location.href);
    url.searchParams.set("mode", "game");
    url.searchParams.set("mission", snapshot.mission_id);
    try {
      await navigator.clipboard.writeText(url.toString());
      setLinkCopied(true);
      showToast("verified", `🔗 Copied shareable link for ${snapshot.code}`);
      setTimeout(() => setLinkCopied(false), 2500);
    } catch {
      setLinkCopied(false);
    }
  };

  const handleCopyShare = async () => {
    if (!snapshot?.debrief) return;
    try {
      await navigator.clipboard.writeText(snapshot.debrief.share_text);
      setCopied(true);
      setTimeout(() => setCopied(false), 2500);
    } catch {
      setCopied(false);
    }
  };

  const nodeById = useMemo(() => {
    return new Map((snapshot?.nodes ?? []).map((n) => [n.id, n]));
  }, [snapshot]);

  const reachableEdges = useMemo(() => {
    if (!snapshot) return [];
    const set = new Set(snapshot.reachable_edge_ids);
    return snapshot.edges.filter((e) => set.has(e.id));
  }, [snapshot]);

  const activeUnit = useMemo(() => {
    if (!snapshot || snapshot.state.units.length === 0) return null;
    return (
      snapshot.state.units.find((u) => u.id === snapshot.state.active_unit_id) ??
      snapshot.state.units[0]
    );
  }, [snapshot]);

  const currentNode = snapshot ? nodeById.get(snapshot.state.current_node_id) : null;
  const destNode = snapshot ? nodeById.get(snapshot.destination_node_id) : null;
  const focusedEdge = snapshot?.edges.find((e) => e.id === snapshot.focused_edge_id) ?? null;

  const verifiedCount = useMemo(() => {
    if (!snapshot) return 0;
    return snapshot.dispatches.filter((d) => d.player_stamp !== null).length;
  }, [snapshot]);
  const unverifiedCount = snapshot ? snapshot.dispatches.length - verifiedCount : 0;
  const isMapFocused = leftCollapsed && rightCollapsed;
  const handleToggleMapFocus = useCallback(() => {
    if (leftCollapsed && rightCollapsed) {
      setLeftCollapsed(false);
      setRightCollapsed(false);
    } else {
      setLeftCollapsed(true);
      setRightCollapsed(true);
    }
  }, [leftCollapsed, rightCollapsed]);

  // Tactical keyboard shortcuts (F, [, ], R, M, 1-4)
  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.ctrlKey || e.metaKey || e.altKey) return;
      const target = e.target as HTMLInputElement | null;
      const isTextInput =
        target &&
        ((target.tagName === "INPUT" &&
          !["checkbox", "radio", "range", "button", "submit"].includes(target.type)) ||
          target.tagName === "TEXTAREA" ||
          target.tagName === "SELECT" ||
          target.isContentEditable);
      if (isTextInput) {
        return;
      }

      const key = e.key.toLowerCase();
      if (key === "f") {
        e.preventDefault();
        handleToggleMapFocus();
      } else if (key === "h") {
        e.preventDefault();
        setViewportLayout((prev) =>
          prev === "plan" ? "split" : prev === "split" ? "hud" : "plan",
        );
      } else if (e.key === "[") {
        e.preventDefault();
        setLeftCollapsed((v) => !v);
      } else if (e.key === "]") {
        e.preventDefault();
        setRightCollapsed((v) => !v);
      } else if (key === "r") {
        e.preventDefault();
        setResetViewSignal((n) => n + 1);
      } else if (key === "m") {
        e.preventDefault();
        setSfxMuted((prev) => {
          const nextMuted = !prev;
          tacticalSfx.setMuted(nextMuted);
          if (!nextMuted) tacticalSfx.playRadioSelect();
          return nextMuted;
        });
      } else if (
        ["1", "2", "3", "4"].includes(key) &&
        snapshot &&
        snapshot.state.status === "active" &&
        !busy &&
        !loading
      ) {
        const idx = Number(key) - 1;
        const edge = reachableEdges[idx];
        const availFuel = activeUnit ? activeUnit.fuel : snapshot.state.fuel;
        if (edge && availFuel >= edge.fuel_cost) {
          e.preventDefault();
          void dispatchAction("move", { edge_id: edge.id });
        }
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [handleToggleMapFocus, snapshot, busy, loading, reachableEdges, activeUnit, dispatchAction]);

  const gameHudModel = useMemo(() => {
    if (!snapshot) return null;
    return buildGameHudModel(snapshot, {
      busy,
      onDriveEdge: (edgeId) => void dispatchAction("move", { edge_id: edgeId }),
      onDroneEdge: (edgeId) => void dispatchAction("drone", { edge_id: edgeId }),
      onInspectEdge: (edgeId) => void dispatchAction("inspect_edge", { edge_id: edgeId }),
    });
  }, [snapshot, busy, dispatchAction]);

  const campaignMissions = useMemo(
    () => missions.filter((m) => m.mode !== "daily"),
    [missions],
  );
  const clearedCampaignCount = useMemo(
    () =>
      campaignMissions.filter((m) => campaignProgress.medalsByMission[m.id]?.completed).length,
    [campaignMissions, campaignProgress],
  );

  if (mockMode) {
    return (
      <section className="game-mock-notice" data-testid="game-mock-notice">
        <h2>CriticalLink Tactical Mode requires the Live Isolated EIP API</h2>
        <p>
          Every road leg, fleet dispatch, and Scout Drone sortie is evaluated through the real
          deterministic EIP <code>AssessmentEngine</code> on an isolated in-memory store (
          <code>/v1/game/tactical/*</code>).
        </p>
        <p className="muted-note">
          Switch off <strong>Mock Mode</strong> in the top-right bar to launch missions against{" "}
          <code>{API_BASE_URL}</code>.
        </p>
      </section>
    );
  }

  return (
    <div className="game-shell" data-testid="game-workspace">
      {/* Top Mission & Telemetry HUD */}
      <section className="game-hero" aria-label="CriticalLink tactical mission HUD">
        <div className="game-hero-top">
          <div className="game-eyebrow-row">
            <div className="context-ribbon-group">
              <span className="exec-eyebrow">CriticalLink</span>
              {snapshot?.historical_replay ? (
                <>
                  <span className="pill pill-replay">HISTORICAL REPLAY EXERCISE</span>
                  <span className="pill pill-api-ok">GENUINE ARCHIVED EMSR718 DATA</span>
                </>
              ) : (
                <>
                  <span className="pill pill-synthetic">SYNTHETIC GAME EXERCISE</span>
                  <span className="pill pill-replay">ISOLATED FROM OPERATIONAL DATA</span>
                </>
              )}
            </div>
            <div className="utility-ribbon-group">
              <button
                type="button"
                className={`mini-toggle-btn ${showMedalBoard ? "mini-toggle-sfx-on" : ""}`}
                onClick={() => setShowMedalBoard((v) => !v)}
                data-testid="medal-board-toggle"
              >
                ★ Medals: {clearedCampaignCount}/{campaignMissions.length || 6}
                {campaignProgress.completedDailySeeds.length > 0
                  ? ` · Daily: ${campaignProgress.completedDailySeeds.length}`
                  : ""}
              </button>
              <button
                type="button"
                className="mini-toggle-btn"
                onClick={() => void handleCopyChallengeLink()}
                disabled={!snapshot}
                data-testid="copy-link-button"
              >
                {linkCopied ? "✓ Link Copied" : "↗ Share"}
              </button>
              <button
                type="button"
                className={`mini-toggle-btn ${showHowToPlay ? "mini-toggle-sfx-on" : ""}`}
                onClick={() => setShowHowToPlay((v) => !v)}
                data-testid="how-to-play-toggle"
              >
                ? Guide
              </button>
              <button
                type="button"
                className={`mini-toggle-btn ${!sfxMuted ? "mini-toggle-sfx-on" : ""}`}
                onClick={handleToggleSfx}
                data-testid="sfx-toggle-button"
              >
                {sfxMuted ? "✕ SFX Muted" : "♪ SFX ON"}
              </button>
            </div>
          </div>

          <div className="game-hero-header-row">
            <div className="game-title-block">
              <h2 className="game-title" data-testid="game-mission-title">
                {snapshot ? `${snapshot.code}: ${snapshot.title}` : "Loading CriticalLink Mission…"}
              </h2>
              <p className="game-tagline">
                {snapshot
                  ? `${snapshot.vehicle_name} · UTC ${snapshot.mission_time_utc.slice(0, 16).replace("T", " ")}Z${
                      snapshot.distress_calls.length > 0
                        ? ` · Active SOS: ${snapshot.distress_calls.filter((c) => c.status === "active").length}`
                        : ` · Target: ${destNode?.label ?? ""}`
                    }`
                  : "Practise finding safety before you need to."}
              </p>
            </div>
          </div>

          <div className="mission-selector" role="tablist" aria-label="Select tactical mission">
            {missions.map((m) => {
              const isSelected =
                m.id === activeMissionId ||
                (m.mode === "daily" && snapshot?.mode === "daily");
              const medal = campaignProgress.medalsByMission[m.id];
              const shortCode =
                m.mode === "daily"
                  ? "★ DAILY"
                  : m.historical_replay
                    ? "◉ EMSR718"
                    : m.code.replace("MISSION 00", "M");
              return (
                <button
                  key={m.id}
                  type="button"
                  role="tab"
                  aria-selected={isSelected}
                  title={`${m.code}: ${m.title} (${m.mode_label})`}
                  className={`mission-tab ${isSelected ? "mission-tab-active" : ""} ${
                    m.mode === "daily"
                      ? "mission-tab-daily"
                      : m.historical_replay
                        ? "mission-tab-real"
                        : ""
                  }`}
                  onClick={() => void loadMission(m.id)}
                  data-testid={m.mode === "daily" ? "mission-tab-daily" : `mission-tab-${m.id}`}
                >
                  <span className="mission-tab-code">{shortCode}</span>
                  <strong>{m.mode === "daily" ? m.code.replace("DAILY · ", "") : m.title}</strong>
                  {medal?.completed && (
                    <span className="mission-tab-medal">★{medal.bestScore}</span>
                  )}
                </button>
              );
            })}
          </div>
        </div>

        {/* Non-blocking 10-Second Quick-Start Guide */}
        {showHowToPlay && (
          <div className="quick-guide-bar" data-testid="how-to-play-guide">
            <div className="quick-guide-steps">
              <span>
                <strong>1. Verify Intel (Left):</strong> Inspect raw UTC timestamps (&gt;24h =
                Stale), shared upstream IDs (Correlated), and run{" "}
                <strong>Local Galileo OSNMA Crypto</strong> on suspicious GNSS beacons before
                stamping <em>Accept</em> or <em>Flag</em>.
              </span>
              <span>
                <strong>2. Recon Fog-of-War (Right):</strong> Routes outside satellite swaths are
                unknown—fly your <strong>Scout Drone (+2m)</strong> before gambling your convoy.
              </span>
              <span>
                <strong>3. Outrun the Storm (Map):</strong> Click glowing roads/junctions to drive
                as floodwaters expand (Phases 1→4). Hotkeys: <kbd className="hotkey-kbd">H</kbd>{" "}
                Plan/Split/HUD · <kbd className="hotkey-kbd">F</kbd> Expand Map ·{" "}
                <kbd className="hotkey-kbd">[</kbd>/<kbd className="hotkey-kbd">]</kbd> Panels ·{" "}
                <kbd className="hotkey-kbd">T</kbd> Theme · <kbd className="hotkey-kbd">1</kbd>–
                <kbd className="hotkey-kbd">4</kbd> Drive Leg.
              </span>
            </div>
            <button
              type="button"
              className="btn-ghost"
              onClick={dismissHowToPlay}
              data-testid="dismiss-guide-button"
            >
              Got it ✕
            </button>
          </div>
        )}

        {/* Collapsible Campaign & Daily Medal Board */}
        {showMedalBoard && (
          <div className="medal-board" data-testid="medal-board">
            <div className="medal-board-header">
              <strong>
                🏅 Campaign Medal Board ({clearedCampaignCount}/{campaignMissions.length} missions
                cleared · {campaignProgress.completedDailySeeds.length} daily puzzle(s) solved)
              </strong>
              <span className="muted-note">Saved locally in your browser</span>
            </div>
            <div className="medal-grid">
              {campaignMissions.map((m) => {
                const medal = campaignProgress.medalsByMission[m.id];
                return (
                  <button
                    key={m.id}
                    type="button"
                    className={`medal-card ${medal?.completed ? "medal-card-cleared" : ""}`}
                    onClick={() => {
                      setShowMedalBoard(false);
                      void loadMission(m.id);
                    }}
                    data-testid={`medal-card-${m.id}`}
                  >
                    <span className="mission-tab-code">
                      {m.code} · {m.mode_label}
                    </span>
                    <strong>{m.title}</strong>
                    <span className="medal-status">
                      {medal?.completed
                        ? `★ ${medal.bestScore}/100 · ${medal.rank}`
                        : medal
                          ? `Best ${medal.bestScore}/100 (Attempted)`
                          : "Not attempted yet"}
                    </span>
                  </button>
                );
              })}
            </div>
          </div>
        )}

        {/* Daily Challenge Seed Controls */}
        {snapshot?.mode === "daily" && (
          <div className="daily-bar" data-testid="daily-challenge-bar">
            <span>
              <strong>Daily Seed:</strong> <code>{snapshot.daily_seed}</code> ·{" "}
              {snapshot.location_label}
              {snapshot.daily_seed && campaignProgress.bestDailyScoreBySeed[snapshot.daily_seed]
                ? ` · Best Score: ${campaignProgress.bestDailyScoreBySeed[snapshot.daily_seed]}/100`
                : " · Unsolved today"}
            </span>
            <div className="daily-bar-actions">
              <button
                type="button"
                className="btn-ghost"
                onClick={() => void handleCopyChallengeLink()}
              >
                {linkCopied ? "✓ Link Copied" : "🔗 Copy Seed Link"}
              </button>
              <button
                type="button"
                className="btn-secondary"
                onClick={handleShuffleDailySeed}
                disabled={loading || busy}
                data-testid="shuffle-daily-seed-button"
              >
                🎲 Generate New Procedural Seed
              </button>
            </div>
          </div>
        )}

        {/* Multi-Unit Fleet Command Strip & Objectives (Coordinator OR Evacuation Mode) */}
        {snapshot && snapshot.state.units.length > 1 && (
          <div className="coordinator-strip" data-testid="coordinator-panel">
            <div className="fleet-switcher" role="group" aria-label="Select active fleet unit">
              {snapshot.state.units.map((u) => {
                const isActive = u.id === snapshot.state.active_unit_id;
                const uNode = nodeById.get(u.current_node_id);
                return (
                  <button
                    key={u.id}
                    type="button"
                    disabled={busy}
                    className={`fleet-unit-card ${isActive ? "fleet-unit-active" : ""}`}
                    onClick={() => void dispatchAction("select_unit", { unit_id: u.id })}
                    data-testid={`fleet-unit-${u.id}`}
                  >
                    <div className="fleet-unit-top">
                      <strong>
                        {u.icon} {u.name}
                      </strong>
                      <span className="mini-badge">
                        {u.accessible
                          ? "♿ Wheelchair Lift"
                          : snapshot.mode_label === "Maritime"
                            ? u.can_ford_shallow_flood
                              ? "All-Weather Swell"
                              : "Calm Sea Lanes"
                            : u.can_ford_shallow_flood
                              ? "Fords Shallow Flood"
                              : u.passenger_capacity > 0
                                ? "Standard Coach"
                                : "Dry Road Only"}
                      </span>
                    </div>
                    <div className="fleet-unit-meta">
                      <span>At: {uNode?.label ?? u.current_node_id}</span>
                      <span>
                        {u.passenger_capacity > 0
                          ? `Seats: ${u.passengers_onboard}/${u.passenger_capacity} · `
                          : ""}
                        Fuel: {u.fuel}/{u.starting_fuel} · Integrity: {u.integrity_pct}%
                      </span>
                    </div>
                  </button>
                );
              })}
            </div>

            {snapshot.evac_groups.length > 0 ? (
              <div className="evac-strip" data-testid="evacuation-panel">
                <div className="evac-summary-box">
                  <div className="sos-top">
                    <strong>Evacuation Progress</strong>
                    <span className="mini-badge" data-testid="evac-progress-badge">
                      {snapshot.total_evacuated} / {snapshot.total_evac_target} Sheltered
                    </span>
                  </div>
                  <div className="score-track">
                    <div
                      className="score-fill score-fill-high"
                      style={{
                        width: `${Math.round(
                          (snapshot.total_evacuated / Math.max(1, snapshot.total_evac_target)) * 100,
                        )}%`,
                      }}
                    />
                  </div>
                  <div className="evac-shelters-row">
                    {snapshot.shelters.map((s) => (
                      <span
                        key={s.id}
                        className={`mini-badge ${
                          s.occupied >= s.capacity ? "intel-badge-caution" : "intel-badge-direct"
                        }`}
                        data-testid={`shelter-badge-${s.id}`}
                      >
                        🏠 {s.label}: {s.occupied}/{s.capacity}
                        {s.occupied >= s.capacity ? " FULL" : ""}
                      </span>
                    ))}
                  </div>
                </div>
                <div className="evac-groups-row">
                  {snapshot.evac_groups.map((g) => (
                    <div
                      key={g.id}
                      className={`sos-card ${g.remaining_count === 0 ? "sos-completed" : ""}`}
                      data-testid={`evac-group-${g.id}`}
                    >
                      <div className="sos-top">
                        <strong>
                          {g.requires_accessible ? "♿ " : "👥 "}
                          {g.label}
                        </strong>
                        <span className="mini-badge">
                          {g.remaining_count === 0 ? "CLEARED ✓" : `${g.remaining_count} waiting`}
                        </span>
                      </div>
                      <p className="sos-body">
                        {g.requires_accessible
                          ? "Requires Accessible Mini-Bus (wheelchair lift)"
                          : "Any passenger vehicle"}
                      </p>
                    </div>
                  ))}
                </div>
              </div>
            ) : (
              <div className="sos-strip" data-testid="distress-calls-strip">
                {snapshot.distress_calls.map((call) => (
                  <div
                    key={call.id}
                    className={`sos-card sos-${call.status}`}
                    data-testid={`sos-card-${call.id}`}
                  >
                    <div className="sos-top">
                      <strong>
                        {call.code}: {call.title}
                      </strong>
                      <span className="mini-badge">
                        {call.status === "completed"
                          ? "RESOLVED ✓"
                          : `Due T+${call.deadline_min}m`}
                      </span>
                    </div>
                    <p className="sos-body">{call.summary}</p>
                  </div>
                ))}
              </div>
            )}
          </div>
        )}

        {snapshot && (
          <div className="tactical-hud-grid" data-testid="tactical-hud">
            <div
              className={`hud-stat ${
                snapshot.state.elapsed_min >= snapshot.time_budget_min - 6 ? "hud-stat-warn" : ""
              }`}
              data-testid="hud-storm-clock"
            >
              <div className="hud-stat-top">
                <span>Storm Clock</span>
                <strong>
                  {snapshot.state.elapsed_min} / {snapshot.time_budget_min} min
                </strong>
              </div>
              <div className="score-track">
                <div
                  className={`score-fill ${
                    snapshot.state.elapsed_min >= snapshot.time_budget_min - 6
                      ? "score-fill-mid"
                      : "score-fill-high"
                  }`}
                  style={{
                    width: `${Math.min(
                      100,
                      Math.round((snapshot.state.elapsed_min / snapshot.time_budget_min) * 100),
                    )}%`,
                  }}
                />
              </div>
              <div className="hud-stat-foot">
                <span>{snapshot.storm_phase_label}</span>
                {snapshot.state.status === "active" && (
                  <button
                    type="button"
                    className={`mini-toggle-btn ${liveClockEnabled ? "mini-toggle-active" : ""}`}
                    onClick={() => setLiveClockEnabled((v) => !v)}
                    data-testid="live-clock-toggle"
                  >
                    {liveClockEnabled ? "⚡ Live Clock ON" : "⚡ Live Clock OFF"}
                  </button>
                )}
              </div>
            </div>

            <div
              className={`hud-stat ${snapshot.state.integrity_pct < 70 ? "hud-stat-danger" : ""}`}
              data-testid="hud-integrity"
            >
              <div className="hud-stat-top">
                <span>{activeUnit ? "Fleet Avg Integrity" : "Vehicle Integrity"}</span>
                <strong>{snapshot.state.integrity_pct}%</strong>
              </div>
              <div className="score-track">
                <div
                  className={`score-fill ${
                    snapshot.state.integrity_pct >= 70 ? "score-fill-high" : "score-fill-mid"
                  }`}
                  style={{ width: `${snapshot.state.integrity_pct}%` }}
                />
              </div>
              <span className="hud-sub">
                {activeUnit ? `${activeUnit.icon} ${activeUnit.name} @ ` : "Location: "}
                <strong>{currentNode?.label ?? snapshot.state.current_node_id}</strong>
              </span>
            </div>

            <div className="hud-stat" data-testid="hud-fuel">
              <div className="hud-stat-top">
                <span>{activeUnit ? `${activeUnit.name} Fuel` : "Fuel Reserve"}</span>
                <strong>
                  {activeUnit
                    ? `${activeUnit.fuel} / ${activeUnit.starting_fuel}`
                    : `${snapshot.state.fuel} / ${snapshot.starting_fuel}`}
                </strong>
              </div>
              <div className="score-track">
                <div
                  className="score-fill score-fill-high"
                  style={{
                    width: `${Math.round(
                      ((activeUnit ? activeUnit.fuel : snapshot.state.fuel) /
                        Math.max(
                          1,
                          activeUnit ? activeUnit.starting_fuel : snapshot.starting_fuel,
                        )) *
                        100,
                    )}%`,
                  }}
                />
              </div>
              <span className="hud-sub">Hazards hit: {snapshot.state.hazard_hits}</span>
            </div>

            <div className="hud-stat" data-testid="hud-drones">
              <div className="hud-stat-top">
                <span>Scout Drone &amp; Intel</span>
                <strong>
                  {snapshot.state.drone_charges} / {snapshot.starting_drones} batteries
                </strong>
              </div>
              <span className="hud-sub">
                Dispatches stamped: <strong>{verifiedCount}/{snapshot.dispatches.length}</strong>
              </span>
              <span className="hud-sub">
                Use Drone (+2 min) on unmonitored fog-of-war links
              </span>
            </div>
          </div>
        )}
      </section>

      {error && (
        <div className="banner banner-error" role="alert" data-testid="game-error-banner">
          <span>{error}</span>
          <button
            type="button"
            className="btn-ghost"
            onClick={() => void loadMission(activeMissionId)}
          >
            Restart Mission
          </button>
        </div>
      )}

      {/* Mission Completion / Failure Debrief */}
      {snapshot?.debrief && (
        <section
          className={`debrief-panel ${
            snapshot.state.status === "victory" ? "debrief-victory" : "debrief-failed"
          }`}
          aria-label="Tactical mission debrief"
          data-testid="mission-debrief"
        >
          <div className="debrief-header">
            <div>
              <span className="exec-eyebrow">
                {snapshot.code} · Tactical Debrief (Synthetic Exercise)
              </span>
              <h2 className="debrief-title">
                {snapshot.debrief.rank_label} — {snapshot.debrief.outcome_summary}
              </h2>
            </div>
            <div className="debrief-score-badge" data-testid="debrief-total-score">
              <span className="score-number">{snapshot.debrief.total_score}</span>
              <span className="score-denom">/ 100</span>
            </div>
          </div>

          <div className="debrief-grid">
            <div className="debrief-card">
              <div className="lesson-callout">
                <strong>Key EIP Takeaway:</strong> {snapshot.debrief.lesson}
              </div>

              <h3>Weighted Score Breakdown</h3>
              <div className="score-bars" data-testid="score-breakdown">
                {snapshot.debrief.score_breakdown.map((comp) => (
                  <div key={comp.key} className="score-row">
                    <div className="score-row-top">
                      <span>
                        <strong>{comp.label}</strong> ({comp.weight_pct}%)
                      </span>
                      <span>
                        {comp.raw_score}% → <strong>{comp.weighted_points.toFixed(1)} pts</strong>
                      </span>
                    </div>
                    <div className="score-track">
                      <div
                        className={`score-fill ${
                          comp.raw_score >= 80
                            ? "score-fill-high"
                            : comp.raw_score >= 45
                              ? "score-fill-mid"
                              : "score-fill-low"
                        }`}
                        style={{ width: `${comp.raw_score}%` }}
                      />
                    </div>
                    <p className="score-note">{comp.explanation}</p>
                  </div>
                ))}
              </div>
            </div>

            <div className="debrief-card">
              <h3>Share Result (Spoiler-Free)</h3>
              <pre className="share-box" data-testid="share-result-text">
                {snapshot.debrief.share_text}
              </pre>
              <div className="form-actions">
                <button
                  type="button"
                  className="btn-secondary"
                  onClick={() => void handleCopyShare()}
                  data-testid="copy-share-button"
                >
                  {copied ? "Copied!" : "Copy Result"}
                </button>
                <button
                  type="button"
                  className="btn-secondary"
                  onClick={() => void loadMission(snapshot.mission_id)}
                  data-testid="replay-mission-button"
                >
                  Replay Mission
                </button>
                {snapshot.mode === "daily" ? (
                  <button
                    type="button"
                    className="btn-primary"
                    onClick={handleShuffleDailySeed}
                    data-testid="next-daily-seed-button"
                  >
                    Play Another Seed →
                  </button>
                ) : (
                  missions.length > 1 && (
                    <button
                      type="button"
                      className="btn-primary"
                      onClick={() => {
                        const idx = missions.findIndex((m) => m.id === snapshot.mission_id);
                        const next = missions[(idx + 1) % missions.length];
                        void loadMission(next.id);
                      }}
                      data-testid="next-mission-button"
                    >
                      Next Mission →
                    </button>
                  )
                )}
              </div>
            </div>
          </div>
        </section>
      )}

      {/* Main 3-Column Tactical Workspace */}
      {snapshot && (
        <>
          <main
            id="main-content"
            className={`workspace-grid ${leftCollapsed ? "left-collapsed" : ""} ${
              rightCollapsed ? "right-collapsed" : ""
            }`}
          >
            {/* Left Column: Spoiler-Free 'Papers, Please' Intel Verification Desk */}
            {leftCollapsed ? (
              <button
                type="button"
                className="panel-rail"
                onClick={() => setLeftCollapsed(false)}
                aria-label="Expand Intel Verification Inbox"
                aria-expanded={false}
                data-testid="toggle-left-panel"
              >
                <span className="panel-rail-icon">»</span>
                <span
                  className={`panel-rail-badge ${
                    unverifiedCount > 0 ? "panel-rail-badge-alert" : ""
                  }`}
                >
                  {verifiedCount}/{snapshot.dispatches.length}
                </span>
                <span className="panel-rail-label">1. Verify Intel Inbox</span>
              </button>
            ) : (
            <section
              className="panel side-panel"
              aria-label="Intel verification inbox"
              data-testid="evidence-desk"
            >
              <div className="panel-header">
                <h2>1. Verify Intel Inbox</h2>
                <div className="panel-header-actions">
                  <span className="panel-tag">
                    UTC: {snapshot.mission_time_utc.slice(0, 16).replace("T", " ")}Z
                  </span>
                  <button
                    type="button"
                    className="panel-collapse-btn"
                    onClick={() => setLeftCollapsed(true)}
                    title="Collapse Intel Inbox"
                    aria-label="Collapse Intel Verification Inbox"
                    aria-expanded={true}
                    data-testid="toggle-left-panel"
                  >
                    «
                  </button>
                </div>
              </div>

              <p className="field-help">
                Inspect the <strong>raw timestamps, upstream datasets, and authentication</strong>{" "}
                below. Stamp <strong>Accept</strong> to plot trusted data in EIP, or{" "}
                <strong>Flag</strong> stale (&gt;24h), correlated, or unverified/tampered traps
                (+1 min per check).
              </p>

              <div className="intel-list">
                {snapshot.dispatches.map((d) => {
                  const isStamped = d.player_stamp !== null;
                  const isFiled = d.stamp_correct === true;
                  const isCollapsed = isFiled && !expandedFiledIds[d.id];
                  const toggleFiled = () =>
                    setExpandedFiledIds((prev) => ({ ...prev, [d.id]: !prev[d.id] }));

                  if (isCollapsed) {
                    return (
                      <article
                        key={d.id}
                        className="intel-card intel-card-confirmed intel-card-filed"
                        data-testid={`dispatch-card-${d.id}`}
                      >
                        <button
                          type="button"
                          className="intel-filed-header"
                          onClick={toggleFiled}
                          aria-expanded={false}
                          data-testid={`toggle-filed-${d.id}`}
                        >
                          <span className="intel-filed-left">
                            <span className="mini-badge">✓ FILED</span>
                            <span className="intel-filed-title">{d.title}</span>
                          </span>
                          <span className="intel-filed-toggle">
                            {d.player_stamp ? STAMP_LABELS[d.player_stamp] : ""} · Inspect ▾
                          </span>
                        </button>
                        {d.verification_feedback && (
                          <p
                            className="stamp-feedback stamp-feedback-ok"
                            data-testid={`stamp-feedback-${d.id}`}
                          >
                            {d.verification_feedback}
                          </p>
                        )}
                      </article>
                    );
                  }

                  return (
                    <article
                      key={d.id}
                      className={`intel-card ${
                        isStamped
                          ? d.stamp_correct
                            ? "intel-card-confirmed"
                            : "intel-card-mismatch"
                          : ""
                      }`}
                      data-testid={`dispatch-card-${d.id}`}
                    >
                      <div className="finding-header">
                        <div className="badge-row">
                          <span className="mini-badge">
                            {CATEGORY_LABELS[d.category] ?? d.category}
                          </span>
                          {d.arrives_at_phase > 1 && (
                            <span className="mini-badge intel-badge-caution">
                              NEW · PHASE {d.arrives_at_phase}
                            </span>
                          )}
                        </div>
                        {isFiled && (
                          <button
                            type="button"
                            className="mini-toggle-btn"
                            onClick={toggleFiled}
                            aria-expanded={true}
                            data-testid={`toggle-filed-${d.id}`}
                          >
                            Collapse ▴
                          </button>
                        )}
                      </div>
                      <h3 className="intel-title">{d.title}</h3>
                      <p className="intel-body">{d.body}</p>

                      <dl className="raw-intel-grid">
                        <div>
                          <dt>Sender</dt>
                          <dd>{d.raw_publisher ?? d.sender}</dd>
                        </div>
                        <div>
                          <dt>Observed (UTC)</dt>
                          <dd>
                            <code className="utc-code">
                              {d.raw_observed_at ?? d.reported_timestamp ?? "None"}
                            </code>
                          </dd>
                        </div>
                        {d.raw_authentication && (
                          <div>
                            <dt>Auth Status</dt>
                            <dd>
                              <code
                                className={
                                  d.raw_authentication === "failed" ? "auth-failed-code" : ""
                                }
                              >
                                {d.raw_authentication}
                              </code>
                            </dd>
                          </div>
                        )}
                        {d.raw_upstream_datasets.length > 0 && (
                          <div className="span-2">
                            <dt>Upstream Dataset</dt>
                            <dd>
                              <code>{d.raw_upstream_datasets.join(", ")}</code>
                            </dd>
                          </div>
                        )}
                        {d.raw_derived_from.length > 0 && (
                          <div className="span-2">
                            <dt>Derived From</dt>
                            <dd>
                              <code>{d.raw_derived_from.join(", ")}</code>
                            </dd>
                          </div>
                        )}
                        {typeof d.raw_attributes.stage_maod === "number" && (
                          <div className="span-2">
                            <dt>Sensor Telemetry</dt>
                            <dd>
                              <code>
                                {String(d.raw_attributes.stage_maod)} mAOD (p95:{" "}
                                {String(d.raw_attributes.historical_p95_maod ?? "?")} mAOD)
                              </code>
                            </dd>
                          </div>
                        )}
                        {typeof d.raw_attributes.signature_check === "string" && (
                          <div className="span-2">
                            <dt>Signature Check</dt>
                            <dd>
                              <code className="auth-failed-code">
                                {d.raw_attributes.signature_check}
                              </code>
                            </dd>
                          </div>
                        )}
                      </dl>

                      {/* Real 4-Layer Local Galileo OSNMA Crypto Audit */}
                      {d.supports_osnma_check && (
                        <div className="osnma-inline-box">
                          {!d.osnma_result ? (
                            <button
                              type="button"
                              className="btn-osnma"
                              disabled={busy || loading || snapshot.state.status !== "active"}
                              onClick={() =>
                                void dispatchAction("verify_osnma", { dispatch_id: d.id })
                              }
                              data-testid={`osnma-check-btn-${d.id}`}
                            >
                              🔐 Run Local Galileo OSNMA Crypto Check (+1 min)
                            </button>
                          ) : (
                            <div
                              className={`osnma-audit-card ${
                                d.osnma_result.status === "authentication_failed"
                                  ? "osnma-audit-fail"
                                  : "osnma-audit-ok"
                              }`}
                              data-testid={`osnma-result-${d.id}`}
                            >
                              <div className="finding-header">
                                <strong>Galileo OSNMA ({d.osnma_result.policy_version})</strong>
                                <span className="mini-badge">{d.osnma_result.status}</span>
                              </div>
                              <p className="osnma-summary">{d.osnma_result.tag0_summary}</p>
                              {d.osnma_result.tamper_note && (
                                <p className="osnma-tamper-note">{d.osnma_result.tamper_note}</p>
                              )}
                              <p className="osnma-scope">{d.osnma_result.scope_disclosure}</p>
                            </div>
                          )}
                        </div>
                      )}

                      <div className="stamp-grid">
                        {(
                          [
                            "accept",
                            "flag_stale",
                            "flag_correlated",
                            "flag_unverified",
                          ] as VerificationStamp[]
                        ).map((st) => (
                          <button
                            key={st}
                            type="button"
                            disabled={busy || loading || snapshot.state.status !== "active"}
                            className={`stamp-btn stamp-${st} ${
                              d.player_stamp === st ? "stamp-btn-active" : ""
                            }`}
                            onClick={() =>
                              void dispatchAction("stamp", { dispatch_id: d.id, stamp: st })
                            }
                            data-testid={`stamp-${d.id}-${st}`}
                          >
                            {STAMP_LABELS[st]}
                          </button>
                        ))}
                      </div>

                      {d.verification_feedback && (
                        <p
                          className={`stamp-feedback ${
                            d.stamp_correct ? "stamp-feedback-ok" : "stamp-feedback-warn"
                          }`}
                          data-testid={`stamp-feedback-${d.id}`}
                        >
                          {d.verification_feedback}
                        </p>
                      )}
                    </article>
                  );
                })}
              </div>
            </section>
            )}

            {/* Center Column: Dual Plan View + Operational HUD + Live Radio Comms Feed */}
            <div className="center-tactical-col">
              <PlanHudViewport
                layoutMode={viewportLayout}
                onLayoutModeChange={setViewportLayout}
                planTitle="Tactical Plan View"
                hudTitle="Operational HUD"
                testIdPrefix="game-viewport"
                planSlot={
                  <GameMap
                    snapshot={snapshot}
                    busy={busy}
                    droneScanEdgeId={droneScanEdgeId}
                    mapToast={mapToast}
                    theme={theme}
                    isMapFocused={isMapFocused}
                    resetViewSignal={resetViewSignal}
                    onToggleMapFocus={handleToggleMapFocus}
                    onDriveEdge={(edgeId) => void dispatchAction("move", { edge_id: edgeId })}
                    onFocusEdge={(edgeId) =>
                      void dispatchAction("inspect_edge", { edge_id: edgeId })
                    }
                    onSelectUnit={(unitId) =>
                      void dispatchAction("select_unit", { unit_id: unitId })
                    }
                  />
                }
                hudSlot={
                  gameHudModel ? (
                    <OperationalHud model={gameHudModel} testId="game-operational-hud" />
                  ) : null
                }
              />

              <section className="panel comms-panel" aria-label="Live radio comms feed" data-testid="comms-log">
                <div className="panel-header">
                  <h2>Live Convoy Radio</h2>
                  <button
                    type="button"
                    className="btn-ghost"
                    onClick={() => void loadMission(snapshot.mission_id)}
                  >
                    Restart
                  </button>
                </div>
                <ul className="comms-list">
                  {[...snapshot.state.comms_log].reverse().slice(0, 6).map((entry, idx) => (
                    <li key={idx} className={`comms-item comms-${entry.tone}`}>
                      <span className="comms-time">T+{entry.time_min}m</span>
                      <span>{entry.message}</span>
                    </li>
                  ))}
                </ul>
              </section>
            </div>

            {/* Right Column: Convoy Next-Leg Navigation & Scout Drone Controls */}
            {rightCollapsed ? (
              <button
                type="button"
                className="panel-rail"
                onClick={() => setRightCollapsed(false)}
                aria-label="Expand Drive and Recon Panel"
                aria-expanded={false}
                data-testid="toggle-right-panel"
              >
                <span className="panel-rail-icon">«</span>
                <span className="panel-rail-badge">{reachableEdges.length}</span>
                <span className="panel-rail-label">2. Drive / Recon Next Leg</span>
              </button>
            ) : (
            <section
              className="panel side-panel"
              aria-label="Convoy navigation and scout drone"
              data-testid="nav-panel"
            >
              <div className="panel-header">
                <h2>
                  2. Drive{" "}
                  {activeUnit ? `${activeUnit.icon} ${activeUnit.name}` : "/ Recon Next Leg"}
                </h2>
                <div className="panel-header-actions">
                  <span className="panel-tag">
                    At: {currentNode?.label ?? snapshot.state.current_node_id}
                  </span>
                  <button
                    type="button"
                    className="panel-collapse-btn"
                    onClick={() => setRightCollapsed(true)}
                    title="Collapse Drive & Recon Panel"
                    aria-label="Collapse Drive and Recon Panel"
                    aria-expanded={true}
                    data-testid="toggle-right-panel"
                  >
                    »
                  </button>
                </div>
              </div>

              {snapshot.state.status !== "active" ? (
                <div className="empty-state">
                  <p>
                    Mission concluded — inspect your score breakdown in the debrief banner above or
                    replay to improve your score.
                  </p>
                </div>
              ) : (
                <div className="route-card-list">
                  {reachableEdges.map((edge, legIdx) => {
                    const destId =
                      edge.from_node === snapshot.state.current_node_id
                        ? edge.to_node
                        : edge.from_node;
                    const dest = nodeById.get(destId);
                    const meta =
                      STATUS_META[edge.eip_status as keyof typeof STATUS_META] ??
                      STATUS_META.insufficient_evidence;
                    const isShallow = edge.discovered_hazard === "shallow_flood";
                    const isHazard =
                      edge.discovered_hazard && edge.discovered_hazard !== "clear";
                    const availFuel = activeUnit ? activeUnit.fuel : snapshot.state.fuel;

                    return (
                      <article
                        key={edge.id}
                        className={`leg-card ${
                          snapshot.focused_edge_id === edge.id ? "route-card-selected" : ""
                        }`}
                        data-testid={`leg-card-${edge.id}`}
                      >
                        <div className="route-card-top">
                          <strong>
                            {legIdx < 4 && (
                              <kbd className="hotkey-kbd" title={`Press ${legIdx + 1} to drive`}>
                                {legIdx + 1}
                              </kbd>
                            )}{" "}
                            → {dest?.label ?? destId}
                          </strong>
                          <span className="route-metrics">
                            +{edge.travel_time_min} min · -{edge.fuel_cost} fuel
                          </span>
                        </div>
                        <p className="route-summary">
                          {edge.label} ({edge.distance_km} km)
                        </p>
                        <div className="route-status-row">
                          <span className={`mini-badge route-badge-${meta.tone}`}>
                            EIP: {meta.label}
                          </span>
                          {isShallow ? (
                            <span className="mini-badge intel-badge-caution">
                              SHALLOW FLOOD (4×4 FORDABLE)
                            </span>
                          ) : isHazard ? (
                            <span className="mini-badge intel-badge-closure">
                              HAZARD: {edge.discovered_hazard?.replace("_", " ").toUpperCase()}
                            </span>
                          ) : null}
                          {edge.drone_verified && !isHazard && (
                            <span className="mini-badge intel-badge-direct">DRONE SCANNED</span>
                          )}
                        </div>
                        <div className="route-reasons">
                          <code>{edge.eip_reasons.join(" · ")}</code>
                        </div>
                        <div className="leg-actions">
                          <button
                            type="button"
                            className="btn-primary"
                            disabled={busy || availFuel < edge.fuel_cost}
                            onClick={() => void dispatchAction("move", { edge_id: edge.id })}
                            data-testid={`drive-btn-${edge.id}`}
                          >
                            {activeUnit ? `Drive ${activeUnit.icon} →` : "Drive Leg →"}
                          </button>
                          <button
                            type="button"
                            className="btn-secondary"
                            disabled={
                              busy ||
                              snapshot.state.drone_charges <= 0 ||
                              edge.drone_verified
                            }
                            onClick={() => void dispatchAction("drone", { edge_id: edge.id })}
                            data-testid={`drone-btn-${edge.id}`}
                          >
                            {edge.drone_verified ? "Scanned" : "Drone (+2m)"}
                          </button>
                          <button
                            type="button"
                            className="btn-ghost"
                            disabled={busy}
                            onClick={() =>
                              void dispatchAction("inspect_edge", { edge_id: edge.id })
                            }
                            data-testid={`focus-btn-${edge.id}`}
                          >
                            EIP
                          </button>
                        </div>
                      </article>
                    );
                  })}
                </div>
              )}

              {focusedEdge && snapshot.focused_assessment && (
                <div className="selected-eip-box" data-testid="selected-route-eip">
                  <h3>Live EIP Audit — {focusedEdge.label}</h3>
                  <p className="status-caution">
                    {
                      STATUS_META[
                        snapshot.focused_assessment.status as keyof typeof STATUS_META
                      ]?.caution
                    }
                  </p>
                  <ul className="reason-list">
                    {snapshot.focused_assessment.reasons.map((code) => (
                      <li key={code} className="reason-item">
                        <code>{code}</code>
                        <span>{REASON_EXPLANATIONS[code] ?? code}</span>
                      </li>
                    ))}
                  </ul>
                  {snapshot.focused_assessment.independence && (
                    <p className="muted-note" data-testid="game-independence-note">
                      <strong>Source Independence:</strong>{" "}
                      {INDEPENDENCE_LABELS[snapshot.focused_assessment.independence.status]} (
                      {snapshot.focused_assessment.independence.independent_group_count ?? "?"}{" "}
                      group(s) / {snapshot.focused_assessment.independence.assessed_source_count}{" "}
                      source(s))
                    </p>
                  )}
                </div>
              )}
            </section>
            )}
          </main>

          <section className="visualisation-band" aria-label="Live EIP provenance graph for focused corridor">
            <EvidenceGraphView graph={snapshot.focused_graph} />
            <section className="panel">
              <div className="panel-header">
                <h2>Tactical Briefing &amp; Rules</h2>
                <span className="panel-tag">Safety 40% · Verify 25%</span>
              </div>
              <p className="field-help">{snapshot.briefing}</p>
              <dl className="meta-grid">
                <div>
                  <dt>1. Stamp Intel</dt>
                  <dd>
                    Check raw timestamps (&gt;24h = Stale), shared upstream IDs (Correlated), and
                    auth status (Failed = Tampered).
                  </dd>
                </div>
                <div>
                  <dt>2. Deploy Scout Drone</dt>
                  <dd>
                    Roads outside SAR coverage are unknown fog-of-war. Scan before risking vehicle
                    integrity!
                  </dd>
                </div>
                <div>
                  <dt>3. Match Vehicle to Hazard</dt>
                  <dd>
                    In Coordinator Mode, the 🚒 4×4 Rescue Truck can ford shallow water (+2 min),
                    while the 🚐 Medical Van requires dry high ground.
                  </dd>
                </div>
                <div>
                  <dt>4. Zero Operational Mixing</dt>
                  <dd>
                    Synthetic training exercise running on an isolated EIP store — never operational
                    alerts or safety guarantees.
                  </dd>
                </div>
              </dl>
            </section>
          </section>
        </>
      )}
    </div>
  );
}
