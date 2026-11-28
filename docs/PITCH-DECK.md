# CriticalLink + EIP v0.7.0 — 3-Minute CASSINI Hackathon Pitch Deck & Demo Script

**Tagline:** *CriticalLink: Safe routes in emergencies. Practise finding safety before you need to.*  
**Underlying Infrastructure:** *Evidence Integrity Platform (EIP) — Domain-independent Copernicus + Galileo evidence verification.*

---

## Slide-by-Slide Pitch Structure (3 Minutes Exact)

### Slide 1 · The Hook & Problem (`0:00 – 0:35`)
- **Visual:** Split screen — a flooded Irish rural road (Lough Funshinagh, April 2024) vs. a confident green "Route Clear" map pin.
- **Speaker Notes:**
  > "During the April 2024 floods in Co. Roscommon, emergency responders and civilians faced a deadly information problem: outdated maps, conflicting social media posts, and unverified feeds all looked equally trustworthy. Even worse, conventional routing apps suffer from two fatal flaws: they show a false green 'safe' checkmark when data is simply missing, and nobody opens an emergency app until the flood is already at their door."

### Slide 2 · The Solution: EIP + CriticalLink (`0:35 – 1:00`)
- **Visual:** Clean 2-layer architecture diagram:
  - **Bottom Layer (Enterprise Core):** **Evidence Integrity Platform (EIP)** — deterministic, zero-LLM, auditable REST API & Python SDK combining **Copernicus SAR** + **Galileo OSNMA** + in-situ gauges with strict temporal gating and source-independence lineage graphs.
  - **Top Layer (Consumer & Training):** **CriticalLink Tactical Game Mode** — turns EIP's evidence verification into a 3-minute daily routing game (*Wordle meets emergency navigation*), teaching people how to spot stale maps, correlated duplicates, and spoofed GNSS before an emergency happens.

### Slide 3 · Live Demo Part 1: Real April 2024 Flood Replay (`1:00 – 1:35`)
- **Direct URL:** `http://127.0.0.1:5173/?mode=game&mission=mission-000`
- **Live Actions:**
  1. Point to the explicit **`HISTORICAL REPLAY EXERCISE`** + **`GENUINE ARCHIVED EMSR718 DATA`** badges (zero mixing with operational alerts).
  2. Stamp **Accept** on the **3 genuine independent provider datasets** (`Copernicus EMSR718 COSMO-SkyMed SAR`, `GSI Lough Funshinagh Gauge 69.37 mAOD`, `Met Éireann Mt Dillon 6.1 mm/day`) and **Flag: Unverified** on the simulated rumor post.
  3. Scroll briefly to show the **Provenance & Evidence Graph** confirming **3 genuinely independent source groups** (`synthetic: false`, unmodified SHA-256) and real `FLOOD_EXTENT_INTERSECTS` on Ballagh East vs. `NO_MAPPED_OVERLAP` on Four Roads North (*explicitly never labelled "safe"*).

### Slide 4 · Live Demo Part 2: Real Local Galileo OSNMA Crypto Audit + Evacuation (`1:35 – 2:10`)
- **Click:** `MISSION 005 · Last Bus Out` (`Evacuation`)
- **Live Actions:**
  1. Point to the spoofed GNSS road beacon claiming South Causeway is dry.
  2. Click **`🔐 Run Local Galileo OSNMA Crypto Check`** — watch EIP run our **real local 4-layer OSNMA cryptographic verifier** (GSC Merkle Tree + ECDSA P-256 + TESLA SHA-256 + HMAC-SHA-256 Tag0) on a controlled 1-bit ephemeris-tampered Galileo E27 broadcast and flag **`authentication_failed`** live!
  3. Switch between the **Standard Coach (8 seats)** and **Accessible Mini-Bus (♿ wheelchair lift)** to show real accessibility & shelter capacity constraints (`10/10 FULL`).

### Slide 5 · Live Demo Part 3: Real OpenStreetMap Daily Challenge (`2:10 – 2:30`)
- **Click:** `★ DAILY PUZZLE` → **`🎲 Generate New Procedural Seed`** → **`🔗 Share Link`**
- **Speaker Notes:**
  > "Every day, CriticalLink drops players onto real OpenStreetMap street networks—Athlone, Carrick-on-Shannon, Ballinasloe, Ennis—with fresh rising floods and intel traps. Safety is 40% of your score, Evidence Verification is 25%, and speed is only 5%. Recklessness is never rewarded, and players share Wordle-style spoiler-free results."

### Slide 6 · Business Model, Dual-Use Impact & Readiness (`2:30 – 3:00`)
- **Two Synergistic Revenue Pillars:**
  1. **B2B / Enterprise EIP Infrastructure (`eip_sdk` + REST API):** Licensed to insurers (decision-time claims auditing), utilities, civil protection authorities, and logistics operators—plug-in domain policies without touching `core/`.
  2. **Consumer & Municipal Preparedness (CriticalLink):** Daily challenges + council/school flood-readiness packs keep citizens engaged year-round so the operational app is already installed and understood when the game stops being a game.
- **Built & Verified Today:** Offline-first FastAPI + React/MapLibre + Python SDK + `rss_gateway` human-in-the-loop PostGIS ingestor, **84 automated backend tests** (`65` EIP/Game + `19` RSS Gateway) and **8 Playwright E2E browser tests** passing cleanly.

---

## Technical Judge Q&A Cheat Sheet

- **Q: Is any LLM deciding whether a road is flooded?**
  - **A:** Zero LLMs and zero opaque "truth scores." Every verdict is 100% deterministic Shapely geometry + UTC temporal gating + cryptographic OSNMA verification, with a SHA-256 `input_fingerprint` for audit replay.
- **Q: Can synthetic game emergencies leak into operational alerts?**
  - **A:** Architecturally impossible. `/v1/game/*` uses an isolated per-request in-memory evidence list and never touches `FileEvidenceStore` (`sample_data/evidence.json`) or `/v1/assess`. Verified by automated isolation tests.
- **Q: Does Galileo OSNMA prove the user's car position is accurate?**
  - **A:** No—and EIP explicitly enforces that boundary! Submitting `gnss_position_accurate` returns `evidence_unsuitable` (`NAV_AUTH_INSUFFICIENT_FOR_POSITIONING`). OSNMA authenticates broadcast satellite navigation data bits only.
- **Q: Does it require live internet during a disaster or demo?**
  - **A:** Completely offline-first. Genuine Copernicus EMSR718 archives, recorded Septentrio Galileo SBF files, and preserved OpenStreetMap (`ODbL`) town road bundles all run locally with zero external API calls.
