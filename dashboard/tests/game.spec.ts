import { expect, test } from "@playwright/test";

test.describe("CriticalLink Tactical Game Mode E2E (Multi-Leg + Active Verification)", () => {
  test("verifies raw intel with stamps, deploys Scout Drone, drives multi-leg route through rising flood, and completes Mission 001", async ({
    page,
  }) => {
    test.setTimeout(60_000);
    const gameApiOrigin = process.env.GAME_API_ORIGIN;
    if (gameApiOrigin) {
      await page.route("**/v1/game/**", async (route) => {
        const reqUrl = new URL(route.request().url());
        const target = `${gameApiOrigin.replace(/\/+$/, "")}${reqUrl.pathname}${reqUrl.search}`;
        const response = await route.fetch({ url: target });
        await route.fulfill({ response });
      });
    }

    await page.goto("/");

    // Switch from Evidence Inspector to CriticalLink Game Mode
    await page.getByTestId("mode-game").click();
    await expect(page.getByTestId("game-workspace")).toBeVisible();
    await expect(page.getByText("SYNTHETIC GAME EXERCISE", { exact: true })).toBeVisible();
    await expect(page.getByText("ISOLATED FROM OPERATIONAL DATA", { exact: true })).toBeVisible();
    await expect(page.getByTestId("game-mission-title")).toContainText("MISSION 001: The Last Delivery");
    await expect(page.getByTestId("storm-fx-overlay")).toBeVisible();
    await expect(page.getByTestId("how-to-play-guide")).toBeVisible();
    await page.getByTestId("dismiss-guide-button").click();
    await expect(page.getByTestId("how-to-play-guide")).toHaveCount(0);
    await expect(page.getByTestId("sfx-toggle-button")).toContainText("SFX ON");
    await page.getByTestId("sfx-toggle-button").click();
    await expect(page.getByTestId("sfx-toggle-button")).toContainText("SFX Muted");
    await page.getByTestId("sfx-toggle-button").click();

    // Raw metadata visible WITHOUT pre-digested spoiler hints
    await expect(page.getByTestId("dispatch-card-d-m1-optical-archive")).toContainText(
      "2026-04-13T04:00:00Z",
    );
    await expect(page.getByTestId("stamp-feedback-d-m1-optical-archive")).toHaveCount(0);

    // Actively verify & stamp incoming dispatches ('Papers, Please' mechanic)
    await page.getByTestId("stamp-d-m1-recent-sar-accept").click();
    await expect(page.getByTestId("stamp-feedback-d-m1-recent-sar")).toContainText("Confirmed");
    // Confirmed dispatch auto-collapses into a compact filed dossier row and can be re-expanded
    await expect(page.getByTestId("toggle-filed-d-m1-recent-sar")).toContainText("Inspect");
    await page.getByTestId("toggle-filed-d-m1-recent-sar").click();
    await expect(page.getByTestId("toggle-filed-d-m1-recent-sar")).toContainText("Collapse");
    await page.getByTestId("toggle-filed-d-m1-recent-sar").click();
    await expect(page.getByTestId("toggle-filed-d-m1-recent-sar")).toContainText("Inspect");

    await page.getByTestId("stamp-d-m1-optical-archive-flag_stale").click();
    await expect(page.getByTestId("stamp-feedback-d-m1-optical-archive")).toContainText("Confirmed");

    // Capture above-the-fold Dark Ops and Daylight Projector screenshots after stamping
    await page.waitForTimeout(350);
    await page.screenshot({
      path: "test-results/criticallink-ui-v8-dark.png",
      fullPage: false,
    });
    await page.getByTestId("theme-toggle").click();
    await expect(page.locator("html")).toHaveAttribute("data-theme", "light");
    await page.waitForTimeout(450);
    await page.screenshot({
      path: "test-results/criticallink-ui-v8-light.png",
      fullPage: false,
    });
    await page.getByTestId("theme-toggle").click();
    await expect(page.locator("html")).toHaveAttribute("data-theme", "dark");

    // Collapsible side panels + 1-click Expand Map mode widen the tactical map dramatically
    const initialMapBox = await page.getByTestId("game-map").boundingBox();
    expect(initialMapBox).not.toBeNull();
    await page.getByTestId("toggle-left-panel").click();
    await expect(page.getByTestId("evidence-desk")).toHaveCount(0);
    await page.getByTestId("toggle-right-panel").click();
    await expect(page.getByTestId("nav-panel")).toHaveCount(0);
    await expect(page.getByTestId("focus-map-toggle")).toContainText("Show Panels");
    await page.waitForTimeout(300);
    const expandedMapBox = await page.getByTestId("game-map").boundingBox();
    expect(expandedMapBox).not.toBeNull();
    expect(expandedMapBox!.width).toBeGreaterThan(initialMapBox!.width + 350);
    await page.screenshot({
      path: "test-results/criticallink-ui-v9-focus-map.png",
      fullPage: false,
    });
    // One-click restore via Focus Map button
    await page.getByTestId("focus-map-toggle").click();
    await expect(page.getByTestId("evidence-desk")).toBeVisible();
    await expect(page.getByTestId("nav-panel")).toBeVisible();

    // Online OSM basemap is enabled by default with live brightness slider; unchecking hides slider
    const osmToggle = page.getByLabel("Online OSM basemap");
    await expect(osmToggle).toBeChecked();
    const brightnessSlider = page.getByTestId("osm-brightness-slider");
    await expect(brightnessSlider).toBeVisible();
    await expect(brightnessSlider).toHaveValue("75");
    await brightnessSlider.fill("90");
    await expect(brightnessSlider).toHaveValue("90");
    await osmToggle.uncheck();
    await expect(brightnessSlider).toHaveCount(0);
    await osmToggle.check();
    await expect(brightnessSlider).toBeVisible();

    // Tactical keyboard shortcuts: F toggles Expand Map, T toggles Daylight/Dark Ops theme
    await page.keyboard.press("f");
    await expect(page.getByTestId("evidence-desk")).toHaveCount(0);
    await expect(page.getByTestId("nav-panel")).toHaveCount(0);
    await page.keyboard.press("f");
    await expect(page.getByTestId("evidence-desk")).toBeVisible();
    await expect(page.getByTestId("nav-panel")).toBeVisible();
    await page.keyboard.press("t");
    await expect(page.locator("html")).toHaveAttribute("data-theme", "light");
    await page.keyboard.press("t");
    await expect(page.locator("html")).toHaveAttribute("data-theme", "dark");

    await page.getByTestId("stamp-d-m1-social-bridge-flag_unverified").click();
    await expect(page.getByTestId("stamp-feedback-d-m1-social-bridge")).toContainText("Confirmed");

    await page.getByTestId("stamp-d-m1-south-gauge-accept").click();
    await expect(page.getByTestId("stamp-feedback-d-m1-south-gauge")).toContainText("Confirmed");

    // Deploy Scout Drone on South Farm Gate leg (+2 min, consumes 1 drone battery)
    await page.getByTestId("drone-btn-e-depot-south").click();
    await expect(page.getByTestId("hud-drones")).toContainText("1 / 2 batteries");
    await expect(page.getByTestId("leg-card-e-depot-south")).toContainText("DRONE SCANNED");

    // Drive multi-leg High Ridge Bypass: Depot -> North Spur -> High Ridge Pass -> East Approach -> Relief Centre
    await page.getByTestId("drive-btn-e-depot-north").click();
    await expect(page.getByTestId("hud-integrity")).toContainText("North Spur");

    // Storm has escalated to Phase 2 -> new urgent Phase 2 surge dispatch appears!
    await expect(page.getByTestId("map-storm-phase")).toContainText("Phase 2");
    await expect(page.getByTestId("dispatch-card-d-m1-surge-update")).toBeVisible();
    await page.getByTestId("stamp-d-m1-surge-update-accept").click();

    await page.getByTestId("drive-btn-e-north-ridge").click();
    await expect(page.getByTestId("hud-integrity")).toContainText("High Ridge Pass");

    await page.getByTestId("drive-btn-e-ridge-east").click();
    await expect(page.getByTestId("hud-integrity")).toContainText("East Approach");

    await page.getByTestId("drive-btn-e-east-relief").click();

    // Victory debrief with 5-weight score breakdown & spoiler-free share card
    const debrief = page.getByTestId("mission-debrief");
    await expect(debrief).toBeVisible();
    await expect(debrief).toContainText("Verified Navigator");
    await expect(page.getByTestId("score-breakdown")).toContainText("Safety (40%)");
    await expect(page.getByTestId("score-breakdown")).toContainText("Evidence verification (25%)");
    await expect(page.getByTestId("score-breakdown")).toContainText("Mission completion (20%)");
    await expect(page.getByTestId("score-breakdown")).toContainText("Resource efficiency (10%)");
    await expect(page.getByTestId("score-breakdown")).toContainText("Travel time (5%)");
    await expect(page.getByTestId("evidence-graph")).toBeVisible();

    await page.waitForTimeout(750);
    await page.screenshot({
      path: "test-results/criticallink-tactical-v2.png",
      fullPage: true,
    });

    // Switch to Mission 002 and confirm raw shared upstream dataset metadata is exposed for player inspection
    await page.getByTestId("mission-tab-mission-002").click();
    await expect(page.getByTestId("game-mission-title")).toContainText("MISSION 002: Fog of Reports");
    await expect(page.getByTestId("dispatch-card-d-m2-vendor-b")).toContainText(
      "SYNTH_S1A_IW_20260415_0200",
    );
    await page.getByTestId("stamp-d-m2-vendor-b-flag_correlated").click();
    await expect(page.getByTestId("stamp-feedback-d-m2-vendor-b")).toContainText("Confirmed");

    // Switch to Daily Challenge (real offline OpenStreetMap streets!) & shuffle procedural seed
    await page.getByTestId("mission-tab-daily").click();
    await expect(page.getByTestId("daily-challenge-bar")).toBeVisible();
    await expect(page.getByTestId("daily-challenge-bar")).toContainText("OSM");
    const initialDailyTitle = await page.getByTestId("game-mission-title").innerText();
    await page.getByTestId("shuffle-daily-seed-button").click();
    await expect(page.getByTestId("game-mission-title")).not.toHaveText(initialDailyTitle);
    await page.waitForTimeout(450);
    await page.screenshot({
      path: "test-results/criticallink-daily-osm-v7.png",
      fullPage: true,
    });

    // Switch to Mission 004 (Coordinator Mode) — multi-unit fleet dispatch + shallow-water 4x4 fording!
    await page.getByTestId("mission-tab-mission-004").click();
    await expect(page.getByTestId("coordinator-panel")).toBeVisible();
    await expect(page.getByTestId("fleet-unit-van-1")).toBeVisible();
    await expect(page.getByTestId("fleet-unit-truck-4x4")).toBeVisible();

    // Verify all 3 Coordinator dispatches
    await page.getByTestId("stamp-d-m4-sar-accept").click();
    await page.getByTestId("stamp-d-m4-stale-flag_stale").click();
    await page.getByTestId("stamp-d-m4-ford-advisory-accept").click();

    // Switch to 4x4 Rescue Truck, ford shallow floodwater to Mill Ford -> resolves SOS #2 and triggers Phase 2 SOS #3!
    await page.getByTestId("fleet-unit-truck-4x4").click();
    await page.getByTestId("drive-btn-m4-fire-ford").click();
    await expect(page.getByTestId("sos-card-sos-ford")).toContainText("RESOLVED");
    await expect(page.getByTestId("sos-card-sos-tower")).toBeVisible();

    // Switch back to Medical Van and complete North Tower (SOS #3) + East Clinic (SOS #1)
    await page.getByTestId("fleet-unit-van-1").click();
    await page.getByTestId("drive-btn-m4-hosp-ridge").click();
    await page.getByTestId("drive-btn-m4-ridge-tower").click();
    await expect(page.getByTestId("sos-card-sos-tower")).toContainText("RESOLVED");
    await page.getByTestId("drive-btn-m4-tower-clinic").click();

    await expect(page.getByTestId("mission-debrief")).toContainText("Verified Commander");

    // Switch to Mission 005 (Evacuation Mode + Local Galileo OSNMA 4-Layer Crypto Audit!)
    await page.getByTestId("mission-tab-mission-005").click();
    await expect(page.getByTestId("evacuation-panel")).toBeVisible();
    await expect(page.getByTestId("evac-progress-badge")).toContainText("0 / 16 Sheltered");

    // Run real local 4-layer Galileo OSNMA crypto check on spoofed GNSS beacon -> detects 1-bit tamper!
    await page.getByTestId("osnma-check-btn-d-m5-osnma-spoof").click();
    await expect(page.getByTestId("osnma-result-d-m5-osnma-spoof")).toContainText(
      "authentication_failed",
    );
    await expect(page.getByTestId("osnma-result-d-m5-osnma-spoof")).toContainText("HMAC-SHA-256");

    // Run real local 4-layer Galileo OSNMA crypto check on genuine reference broadcast -> 188/188 tags!
    await page.getByTestId("osnma-check-btn-d-m5-osnma-genuine").click();
    await expect(page.getByTestId("osnma-result-d-m5-osnma-genuine")).toContainText("188/188");

    // Stamp all 3 dispatches
    await page.getByTestId("stamp-d-m5-sar-accept").click();
    await page.getByTestId("stamp-d-m5-osnma-spoof-flag_unverified").click();
    await page.getByTestId("stamp-d-m5-osnma-genuine-accept").click();

    // Evacuate with Standard Coach (8 seats) hitting East Hall 10/10 cap & diverting overflow to North Ridge
    await page.getByTestId("drive-btn-m5-depot-terrace").click();
    await page.getByTestId("drive-btn-m5-terrace-school").click();
    await page.getByTestId("drive-btn-m5-school-east").click();
    await expect(page.getByTestId("evac-progress-badge")).toContainText("8 / 16 Sheltered");
    await page.getByTestId("drive-btn-m5-school-east").click();
    await page.getByTestId("drive-btn-m5-school-east").click();
    await expect(page.getByTestId("shelter-badge-shelter-east")).toContainText("10/10 FULL");
    await page.getByTestId("drive-btn-m5-north-east").click();

    // Switch to Accessible Mini-Bus (♿) to evacuate St. Brigid Care Home -> 16/16 Victory!
    await page.getByTestId("fleet-unit-shuttle-1").click();
    await page.getByTestId("drive-btn-m5-depot-care").click();
    await page.getByTestId("drive-btn-m5-care-north").click();

    await expect(page.getByTestId("mission-debrief")).toContainText("Verified Evacuation Lead");
    await expect(page.getByTestId("evac-progress-badge")).toContainText("16 / 16 Sheltered");

    // Verify Campaign Medal Board recorded our cleared missions!
    await page.getByTestId("medal-board-toggle").click();
    await expect(page.getByTestId("medal-board")).toBeVisible();
    await expect(page.getByTestId("medal-card-mission-001")).toContainText("Verified Navigator");
    await expect(page.getByTestId("medal-card-mission-005")).toContainText(
      "Verified Evacuation Lead",
    );

    // Direct deep link into Real EMSR718 Historical Replay Mission (?mode=game&mission=mission-000)
    await page.goto("/?mode=game&mission=mission-000");
    await expect(page.getByTestId("game-workspace")).toBeVisible();
    await expect(page.getByText("HISTORICAL REPLAY EXERCISE", { exact: true })).toBeVisible();
    await expect(page.getByText("GENUINE ARCHIVED EMSR718 DATA", { exact: true })).toBeVisible();
    await expect(page.getByTestId("game-mission-title")).toContainText("Lough Funshinagh");

    await page.getByTestId("stamp-d-m0-real-cems-accept").click();
    await page.getByTestId("stamp-d-m0-real-gsi-accept").click();
    await page.getByTestId("stamp-d-m0-real-met-accept").click();
    await page.getByTestId("stamp-d-m0-synth-rumor-flag_unverified").click();
    await expect(page.getByTestId("game-independence-note")).toContainText(
      "3 group(s) / 3 source(s)",
    );

    await page.waitForTimeout(600);
    await page.screenshot({
      path: "test-results/criticallink-emsr718-replay-v5.png",
      fullPage: true,
    });

    // Return to Evidence Inspector -> untouched operational dashboard
    await page.getByTestId("mode-inspector").click();
    await expect(page.getByTestId("executive-summary")).toBeVisible();
  });

  test("operates CriticalLink side-by-side Split and expanded Operational HUD with direct corridor dispatch", async ({
    page,
  }) => {
    await page.goto("/?mode=game&mission=mission-001");
    await expect(page.getByTestId("game-workspace")).toBeVisible();
    await expect(page.getByTestId("game-mission-title")).toContainText("MISSION 001: The Last Delivery");

    // Open Split view (Tactical Plan View + Operational HUD side-by-side)
    await page.getByTestId("game-viewport-mode-split").click();
    await expect(page.getByTestId("game-viewport-container")).toHaveAttribute(
      "data-layout-mode",
      "split",
    );
    const planBox = await page.getByTestId("game-viewport-plan-pane").boundingBox();
    const hudBox = await page.getByTestId("game-viewport-hud-pane").boundingBox();
    expect(planBox).not.toBeNull();
    expect(hudBox).not.toBeNull();
    expect(hudBox!.x).toBeGreaterThan(planBox!.x + planBox!.width * 0.5);

    const hud = page.getByTestId("game-operational-hud");
    await expect(hud).toContainText("Storm Clock");
    await expect(hud).toContainText("Reachable Corridors");

    // Expand Operational HUD over Tactical Plan View and dispatch a leg directly from the HUD
    await page.getByTestId("game-viewport-pane-expand-hud").click();
    await expect(page.getByTestId("game-viewport-container")).toHaveAttribute(
      "data-layout-mode",
      "hud",
    );
    await page.getByTestId("game-operational-hud-drive-e-depot-north").click();
    await expect(page.getByTestId("hud-integrity")).toContainText("North Spur");

    // Restore Plan View via quick button
    await page.getByTestId("game-viewport-expand-plan").click();
    await expect(page.getByTestId("game-viewport-container")).toHaveAttribute(
      "data-layout-mode",
      "plan",
    );
    await expect(page.getByTestId("game-map")).toBeVisible();
  });
});
