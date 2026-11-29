# CriticalLink Game Mode — Tactical Navigation & Evidence Verification

**CriticalLink: Find a way. Save the day. · Practise finding safety before you need to.**

CriticalLink Game Mode gamifies the **Evidence Integrity Platform (EIP)** as an interactive emergency navigation and intelligence-verification exercise powered by both **Copernicus SAR** flood extents and **local 4-layer Galileo OSNMA cryptographic verification**—while remaining strictly isolated from operational EIP data.

---

## 1. Architectural Isolation Guarantees

- **`core/` is completely untouched:** Zero game logic, scoring formulas, or domain literals exist inside `core/`.
- **Strict Operational Store Isolation:** All game routes (`/v1/game/tactical/*` and `/v1/game/missions*`) evaluate mission evidence against an isolated per-request in-memory list passed to `AssessmentEngine(build_default_registry())`. Operational endpoints (`GET /v1/evidence`, `POST /v1/assess`, `POST /v1/assess/graph`) never see or ingest synthetic game hazards.
- **Honest Non-Oracle Verdicts:** Every EIP corridor evaluation uses the real deterministic `flood-road-0.1` and `galileo-osnma-0.1` policies, preserving explicit non-oracle labels (`potential_conflict`, `no_mapped_overlap`, `insufficient_evidence`, `authentication_failed`, `authenticated`) with zero green "safe" verdicts.
- **Explicit Context Badges:** Synthetic exercises display `SYNTHETIC GAME EXERCISE` + `ISOLATED FROM OPERATIONAL DATA`; the April 2024 Lough Funshinagh replay displays `HISTORICAL REPLAY EXERCISE` + `GENUINE ARCHIVED EMSR718 DATA`.

---

## 2. Seven Playable Experiences

| Tab / ID | Mode | Core EIP & Gameplay Lesson |
|---|---|---|
| **`★ DAILY PUZZLE`** (`daily-YYYY-MM-DD`) | Procedural Daily | Fresh deterministic seeded 9-junction basin every day (plus custom seed shuffle & shareable links). Safe flank, fog-of-war washout, and intel traps rotate per seed. |
| **`REAL DATA · EMSR718`** (`mission-000`) | Historical Replay | Read-only genuine archived **Copernicus EMSR718 COSMO-SkyMed SAR** + **GSI gauge (69.37 mAOD)** + **Met Éireann rainfall (6.1 mm/day)** (`synthetic: false`, unmodified SHA-256) vs. a simulated social media rumor trap. |
| **`MISSION 001`** (`mission-001`) | Lifeline | *The Last Delivery* — Rising Phase 1→4 flood polygons submerge Mid-Valley Causeway mid-journey; stale 54h optical map & unmonitored southern culvert (`OUTSIDE_COVERAGE`). |
| **`MISSION 002`** (`mission-002`) | Investigator | *Fog of Reports* — Two commercial flood layers share one stale upstream Sentinel-1 pass (`shared_dependencies_detected`); authoritative County Council structural bridge closure overrides dry SAR pixels. |
| **`MISSION 003`** (`mission-003`) | Escape | *Outrun the Crest* — Failed-authentication automated road sensor exposed via local 4-layer Galileo OSNMA crypto audit + unmonitored meadow shortcut. |
| **`MISSION 004`** (`mission-004`) | Coordinator | *Storm Command* — Simultaneous 2-unit fleet dispatch (**Medical Van** dry-road-only + **4×4 Rescue Truck** fording shallow floodwater) resolving 3 live SOS distress calls (including Phase 2 surge call). |
| **`MISSION 005`** (`mission-005`) | Evacuation | *Last Bus Out* — Evacuate 16 residents across 3 towns using **Standard Coach (8 seats)** + **Accessible Mini-Bus (4 seats, ♿ wheelchair lift)** with shelter capacity caps (`10/10 FULL` overflow) and live local Galileo OSNMA spoofing audit. |

---

## 3. Core Gameplay Mechanics

1. **Spoiler-Free *"Papers, Please"* Intel Verification:** Incoming dispatches expose only raw UTC `observed_at`, publisher, `upstream_datasets`, `derived_from`, and `authentication`. Players actively stamp **`Accept`**, **`Flag: Stale`**, **`Flag: Correlated`**, or **`Flag: Unverified / Tampered`**. Only accepted sources plot on the tactical map and feed EIP.
2. **Local 4-Layer Galileo OSNMA Crypto Audit (`verify_osnma`):** On GNSS beacon dispatches (Missions 003 & 005), players run EIP's actual local 4-layer verifier (GSC Merkle Tree + ECDSA P-256 + TESLA SHA-256 + HMAC-SHA-256 Tag0) to catch a controlled 1-bit ephemeris tamper (`authentication_failed`) or verify genuine broadcast nav data bits (`188/188` ADKD=0 tags).
3. **Scout Drone Fog-of-War Recon (`drone`):** Limited drone batteries scan uncovered corridors (`OUTSIDE_COVERAGE`), animating a radar-ringed drone flyover and injecting a fresh direct observation into EIP's engine & Provenance Graph.
4. **Rising Flood & Animated Multi-Leg Driving (`move`):** Flood polygons expand across Storm Phases 1→4 (turn-based or optional `⚡ Live Clock ON`). Hitting an active hazard shakes the map, deals `-35%` vehicle integrity, and forces a retreat.
5. **Safety-First Weighted Scoring:** **Safety (40%)**, **Evidence Verification (25%)**, **Mission Completion (20%)**, **Resource Efficiency (10%)**, **Travel Time (5%)** — with spoiler-free Wordle-style share cards, shareable deep links (`/?mode=game&mission=...`), and a persistent local **Campaign Medal Board**.
6. **Command-Center Map UX & Hotkeys (`v0.8.0`):**
   - **Obsidian Dark Ops & Daylight Projector** themes (`T`), **Collapsible Side Panels** (`[` / `]`) + one-click **Expand Map** (`F`), **Interactive Hover Telemetry Callouts** on roads/junctions/flood polygons, **Offline Label De-Collision**, **Canvas Storm FX** (3-depth rain, splashes, mist, Phase 3–4 lightning), and a live **`20%–100%` OSM Basemap Brightness Slider**.
   - **Keyboard Shortcuts:** `F` Expand/Restore Map · `[` / `]` Toggle Left/Right Panels · `T` Dark/Daylight Theme · `R` Reset View · `M` Mute SFX · `1`–`4` Drive Reachable Leg.

![CriticalLink Tactical Workspace](screenshots/criticallink-dark-ops.png)
![CriticalLink Expand Map Focus Mode](screenshots/criticallink-focus-map.png)

---

## 4. Isolated Tactical REST API

- `GET /v1/game/tactical/missions` — List today's Daily Challenge + Missions `000`–`005`.
- `POST /v1/game/tactical/missions/{mission_id}/start` — Start a mission (`mission-000`..`mission-005`, `daily`, or `daily-<seed>`).
- `POST /v1/game/tactical/missions/{mission_id}/action` — Execute one stateless action (`stamp`, `verify_osnma`, `drone`, `move`, `select_unit`, `inspect_edge`, `tick`) and receive the updated map state, live EIP assessment, Evidence Graph, and debrief.

---

## 5. 2-Minute Live Demo Walkthrough

1. Launch `./start.sh` and open **`http://127.0.0.1:5173/?mode=game&mission=mission-000`** (*Real April 2024 Lough Funshinagh Replay*).
2. Stamp **Accept** on the 3 genuine archived sources (**Copernicus EMSR718**, **GSI Gauge**, **Met Éireann**) and **Flag: Unverified** on the rumor post — point out the real COSMO-SkyMed MultiPolygon on the map and the **3 independent source groups** in the Evidence Graph below.
3. Click **`MISSION 005 · Last Bus Out`** (`Evacuation`): click **`🔐 Run Local Galileo OSNMA Crypto Check`** on the spoofed South Causeway beacon to watch the real 4-layer OSNMA verifier catch the 1-bit ephemeris tamper live (`authentication_failed`), then switch between the Standard Coach and Accessible Mini-Bus (`♿`) to shelter evacuees while respecting the `10/10` shelter capacity cap.
4. Click **`★ DAILY PUZZLE`** → **`🎲 Generate New Procedural Seed`** → **`🔗 Share Link`** to show instant endless replayability and head-to-head challenge links.
