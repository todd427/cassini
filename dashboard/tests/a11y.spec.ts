import { expect, test, type Page } from "@playwright/test";

interface ContrastFailure {
  selector: string;
  text: string;
  fg: string;
  bg: string;
  ratio: number;
  required: number;
  fontSize: number;
  fontWeight: number;
}

interface A11yAuditReport {
  checkedCount: number;
  contrastFailures: ContrastFailure[];
  missingAccessibleNames: string[];
}

async function auditWcagAA(page: Page): Promise<A11yAuditReport> {
  return page.evaluate(() => {
    function parseRgba(str: string): [number, number, number, number] | null {
      const m = str.match(
        /rgba?\(\s*([\d.]+)\s*,\s*([\d.]+)\s*,\s*([\d.]+)(?:\s*,\s*([\d.]+))?\s*\)/,
      );
      if (!m) return null;
      return [
        Number(m[1]),
        Number(m[2]),
        Number(m[3]),
        m[4] !== undefined ? Number(m[4]) : 1,
      ];
    }

    function composite(
      fg: [number, number, number, number],
      bg: [number, number, number],
    ): [number, number, number] {
      const a = fg[3];
      return [
        fg[0] * a + bg[0] * (1 - a),
        fg[1] * a + bg[1] * (1 - a),
        fg[2] * a + bg[2] * (1 - a),
      ];
    }

    function luminance([r, g, b]: [number, number, number]): number {
      const ch = [r, g, b].map((v) => {
        const s = v / 255;
        return s <= 0.03928 ? s / 12.92 : Math.pow((s + 0.055) / 1.055, 2.4);
      });
      return 0.2126 * ch[0] + 0.7152 * ch[1] + 0.0722 * ch[2];
    }

    function contrastRatio(
      c1: [number, number, number],
      c2: [number, number, number],
    ): number {
      const l1 = luminance(c1);
      const l2 = luminance(c2);
      const lighter = Math.max(l1, l2);
      const darker = Math.min(l1, l2);
      return (lighter + 0.05) / (darker + 0.05);
    }

    function effectiveBackground(el: Element): [number, number, number] {
      const layers: Array<[number, number, number, number]> = [];
      let cur: Element | null = el;
      while (cur) {
        const style = window.getComputedStyle(cur);
        const bg = parseRgba(style.backgroundColor);
        if (bg && bg[3] > 0) {
          layers.push(bg);
          if (bg[3] >= 0.999) break;
        }
        cur = cur.parentElement;
      }
      const rootTheme = document.documentElement.dataset.theme;
      let rgb: [number, number, number] =
        rootTheme === "light" ? [238, 242, 246] : [11, 14, 19];
      for (let i = layers.length - 1; i >= 0; i--) {
        rgb = composite(layers[i], rgb);
      }
      return rgb;
    }

    function hasDirectVisibleText(el: Element): string {
      let text = "";
      for (const node of el.childNodes) {
        if (node.nodeType === Node.TEXT_NODE && node.textContent) {
          text += node.textContent;
        }
      }
      return text.replace(/\s+/g, " ").trim();
    }

    function describeEl(el: Element): string {
      const tag = el.tagName.toLowerCase();
      const testId = el.getAttribute("data-testid");
      const cls =
        typeof el.className === "string" && el.className.trim()
          ? `.${el.className.trim().split(/\s+/).slice(0, 3).join(".")}`
          : "";
      return testId ? `${tag}[data-testid="${testId}"]${cls}` : `${tag}${cls}`;
    }

    function isHiddenOrDisabled(el: Element): boolean {
      let cur: Element | null = el;
      while (cur) {
        const style = window.getComputedStyle(cur);
        if (
          style.display === "none" ||
          style.visibility === "hidden" ||
          Number(style.opacity) === 0
        ) {
          return true;
        }
        if (cur.getAttribute("aria-hidden") === "true") return true;
        // Skip off-screen visually hidden skip links when unfocused
        if (cur.classList.contains("skip-link") && document.activeElement !== cur) {
          return true;
        }
        // WCAG 2.1 SC 1.4.3 explicitly exempts inactive/disabled UI controls
        if (cur.hasAttribute("disabled") || cur.getAttribute("aria-disabled") === "true") {
          return true;
        }
        // MapLibre internal controls/attribution
        if (cur.classList.contains("maplibregl-ctrl")) return true;
        cur = cur.parentElement;
      }
      const rect = el.getBoundingClientRect();
      return rect.width === 0 || rect.height === 0;
    }

    const contrastFailures: ContrastFailure[] = [];
    const missingAccessibleNames: string[] = [];
    let checkedCount = 0;

    // 1. Check all visible text-bearing elements for WCAG 2.1 AA contrast
    for (const el of document.querySelectorAll("*")) {
      if (isHiddenOrDisabled(el)) continue;
      const directText = hasDirectVisibleText(el);
      if (!directText) continue;

      const style = window.getComputedStyle(el);
      const fgRgba = parseRgba(style.color);
      if (!fgRgba) continue;

      const bgRgb = effectiveBackground(el);
      const fgRgb = composite(fgRgba, bgRgb);
      const ratio = contrastRatio(fgRgb, bgRgb);

      const fontSize = parseFloat(style.fontSize) || 14;
      const fontWeight = parseInt(style.fontWeight, 10) || 400;
      const isLargeText = fontSize >= 24 || (fontSize >= 18.66 && fontWeight >= 700);
      const required = isLargeText ? 3.0 : 4.5;

      checkedCount++;
      if (ratio < required) {
        contrastFailures.push({
          selector: describeEl(el),
          text: directText.slice(0, 60),
          fg: `rgb(${fgRgb.map((n) => Math.round(n)).join(",")})`,
          bg: `rgb(${bgRgb.map((n) => Math.round(n)).join(",")})`,
          ratio: Number(ratio.toFixed(2)),
          required,
          fontSize: Number(fontSize.toFixed(1)),
          fontWeight,
        });
      }
    }

    // 2. Check every visible interactive control has an accessible name
    for (const el of document.querySelectorAll("button, a, input, select, textarea")) {
      if (isHiddenOrDisabled(el)) continue;
      const ariaLabel = el.getAttribute("aria-label")?.trim();
      const ariaLabelledBy = el.getAttribute("aria-labelledby")?.trim();
      const text = el.textContent?.replace(/\s+/g, " ").trim();
      const id = el.getAttribute("id");
      const labelEl = id ? document.querySelector(`label[for="${CSS.escape(id)}"]`) : null;
      const wrappedInLabel = el.closest("label");
      const title = el.getAttribute("title")?.trim();
      if (!ariaLabel && !ariaLabelledBy && !text && !labelEl && !wrappedInLabel && !title) {
        missingAccessibleNames.push(describeEl(el));
      }
    }

    return { checkedCount, contrastFailures, missingAccessibleNames };
  });
}

async function setTheme(page: Page, target: "dark" | "light") {
  const current = await page.locator("html").getAttribute("data-theme");
  if (current !== target) {
    await page.getByTestId("theme-toggle").click();
    await expect(page.locator("html")).toHaveAttribute("data-theme", target);
    await page.waitForTimeout(150);
  }
}

test.describe("WCAG 2.1 AA Contrast & Accessibility Audit (Dark Ops + Daylight)", () => {
  test("passes WCAG 2.1 AA contrast & accessible name checks across Inspector, Galileo OSNMA, and CriticalLink Game Mode in BOTH dark and light themes", async ({
    page,
  }) => {
    test.setTimeout(60_000);
    await page.goto("/");

    // Skip link & main landmark check
    await expect(page.getByTestId("skip-link")).toHaveAttribute("href", "#main-content");
    await expect(page.locator("#main-content")).toBeVisible();

    // Wait for initial live assessment to populate
    await expect(page.getByTestId("assessment-status")).toBeVisible();

    // 1. Evidence Inspector (Environmental + Technical Mode + Decision-Time Bar) — Dark & Light
    await page.getByTestId("view-technical").click();
    await page.getByTestId("mode-decision-time").click();
    for (const theme of ["dark", "light"] as const) {
      await setTheme(page, theme);
      const report = await auditWcagAA(page);
      expect(report.checkedCount).toBeGreaterThan(20);
      expect(
        report.missingAccessibleNames,
        `Inspector Environmental (${theme}) missing accessible names`,
      ).toEqual([]);
      expect(
        report.contrastFailures,
        `Inspector Environmental (${theme}) WCAG AA contrast failures`,
      ).toEqual([]);
    }
    await page.getByTestId("view-presentation").click();
    await page.getByTestId("mode-retrospective").click();

    // 2. Evidence Inspector (Subsea Cable — Irish Sea Corridor) — Dark & Light
    await page.getByTestId("tab-subsea").click();
    await expect(page.getByTestId("active-policy-version")).toContainText("subsea-cable-0.1");
    await expect(page.getByTestId("assessment-status")).toContainText("Potential conflict");
    for (const theme of ["dark", "light"] as const) {
      await setTheme(page, theme);
      const report = await auditWcagAA(page);
      expect(
        report.missingAccessibleNames,
        `Inspector Subsea Cable (${theme}) missing accessible names`,
      ).toEqual([]);
      expect(
        report.contrastFailures,
        `Inspector Subsea Cable (${theme}) WCAG AA contrast failures`,
      ).toEqual([]);
      if (theme === "dark") {
        await page.waitForTimeout(350);
        await page.screenshot({
          path: "test-results/subsea-cable-inspector-dark.png",
          fullPage: false,
        });
      }
    }

    // 3. Evidence Inspector (Galileo OSNMA + Tamper Comparison) — Dark & Light
    await page.getByTestId("tab-galileo").click();
    await expect(page.getByTestId("run-tamper-demo-button")).toBeVisible();
    await page.getByTestId("run-tamper-demo-button").click();
    await expect(page.getByTestId("tamper-comparison-result")).toBeVisible();
    for (const theme of ["dark", "light"] as const) {
      await setTheme(page, theme);
      const report = await auditWcagAA(page);
      expect(
        report.missingAccessibleNames,
        `Inspector Galileo (${theme}) missing accessible names`,
      ).toEqual([]);
      expect(
        report.contrastFailures,
        `Inspector Galileo (${theme}) WCAG AA contrast failures`,
      ).toEqual([]);
    }

    // 3. CriticalLink Game Mode (Mission 001: Stamped Filed Dossiers + Unstamped Cards + Quick Guide) — Dark & Light
    await page.getByTestId("mode-game").click();
    await expect(page.getByTestId("game-workspace")).toBeVisible();
    await page.getByTestId("stamp-d-m1-recent-sar-accept").click();
    await expect(page.getByTestId("stamp-feedback-d-m1-recent-sar")).toContainText("Confirmed");
    for (const theme of ["dark", "light"] as const) {
      await setTheme(page, theme);
      const report = await auditWcagAA(page);
      expect(
        report.missingAccessibleNames,
        `Game Mission 001 (${theme}) missing accessible names`,
      ).toEqual([]);
      expect(
        report.contrastFailures,
        `Game Mission 001 (${theme}) WCAG AA contrast failures`,
      ).toEqual([]);
    }

    // 4. CriticalLink Game Mode (Mission 005: Evacuation + Galileo OSNMA Crypto Audit + Docked Rails) — Dark & Light
    await page.getByTestId("mission-tab-mission-005").click();
    await expect(page.getByTestId("evacuation-panel")).toBeVisible();
    await page.getByTestId("osnma-check-btn-d-m5-osnma-spoof").click();
    await expect(page.getByTestId("osnma-result-d-m5-osnma-spoof")).toContainText(
      "authentication_failed",
    );
    await page.getByTestId("osnma-check-btn-d-m5-osnma-genuine").click();
    await expect(page.getByTestId("osnma-result-d-m5-osnma-genuine")).toContainText("188/188");
    for (const theme of ["dark", "light"] as const) {
      await setTheme(page, theme);
      const report = await auditWcagAA(page);
      expect(
        report.missingAccessibleNames,
        `Game Mission 005 (${theme}) missing accessible names`,
      ).toEqual([]);
      expect(
        report.contrastFailures,
        `Game Mission 005 (${theme}) WCAG AA contrast failures`,
      ).toEqual([]);
    }

    // Also audit Focus Map docked rails + Medal Board in both themes
    await page.getByTestId("focus-map-toggle").click();
    await page.getByTestId("medal-board-toggle").click();
    await expect(page.getByTestId("medal-board")).toBeVisible();
    for (const theme of ["dark", "light"] as const) {
      await setTheme(page, theme);
      const report = await auditWcagAA(page);
      expect(
        report.contrastFailures,
        `Game Focus Map Rails + Medal Board (${theme}) WCAG AA contrast failures`,
      ).toEqual([]);
    }
    // Restore side panels & close medal board before auditing Mission 004/000/006 dispatches
    await page.getByTestId("medal-board-toggle").click();
    await page.getByTestId("focus-map-toggle").click();

    // 5. Coordinator Mode (Mission 004: Fleet Switcher + SOS Distress Cards) — Dark & Light
    await page.getByTestId("mission-tab-mission-004").click();
    await expect(page.getByTestId("coordinator-panel")).toBeVisible();
    for (const theme of ["dark", "light"] as const) {
      await setTheme(page, theme);
      const report = await auditWcagAA(page);
      expect(
        report.contrastFailures,
        `Game Mission 004 Coordinator (${theme}) WCAG AA contrast failures`,
      ).toEqual([]);
    }

    // 6. Real EMSR718 Historical Replay (mission-000) — Dark & Light
    await page.getByTestId("mission-tab-mission-000").click();
    await expect(page.getByTestId("game-mission-title")).toContainText("Lough Funshinagh");
    for (const theme of ["dark", "light"] as const) {
      await setTheme(page, theme);
      const report = await auditWcagAA(page);
      expect(
        report.contrastFailures,
        `Game Mission 000 EMSR718 Replay (${theme}) WCAG AA contrast failures`,
      ).toEqual([]);
    }

    // 6b. Mission 006: Irish Sea Cable Watch (Maritime Patrol + Local Galileo OSNMA) — Dark & Light
    await page.getByTestId("mission-tab-mission-006").click();
    await expect(page.getByTestId("game-mission-title")).toContainText("MISSION 006: Cable Watch");
    await expect(page.getByTestId("fleet-unit-cutter-1")).toBeVisible();
    await expect(page.getByTestId("fleet-unit-cable-ship")).toBeVisible();
    await page.getByTestId("osnma-check-btn-d-m6-osnma-spoof").click();
    await expect(page.getByTestId("osnma-result-d-m6-osnma-spoof")).toContainText(
      "authentication_failed",
    );
    for (const theme of ["dark", "light"] as const) {
      await setTheme(page, theme);
      const report = await auditWcagAA(page);
      expect(
        report.contrastFailures,
        `Game Mission 006 Subsea Cable (${theme}) WCAG AA contrast failures`,
      ).toEqual([]);
      if (theme === "dark") {
        await page.waitForTimeout(350);
        await page.screenshot({
          path: "test-results/subsea-cable-game-m6-dark.png",
          fullPage: false,
        });
      }
    }

    // 7. Mock Mode Banner & Notice — Dark & Light
    const mockCheckbox = page.getByLabel("Toggle Mock Mode");
    await mockCheckbox.check();
    await expect(page.getByTestId("mock-banner")).toBeVisible();
    for (const theme of ["dark", "light"] as const) {
      await setTheme(page, theme);
      const report = await auditWcagAA(page);
      expect(
        report.contrastFailures,
        `Mock Mode Banner (${theme}) WCAG AA contrast failures`,
      ).toEqual([]);
    }
    await mockCheckbox.uncheck();

    // 8. Live System Verification Workspace (10 Live Backend Checks + WCAG AA) — Dark & Light
    await page.getByTestId("mode-verify").click();
    await expect(page.getByTestId("verification-workspace")).toBeVisible();
    await expect(page.getByTestId("verification-pass-count")).toContainText("10 / 10");
    await expect(page.getByTestId("verification-artifacts-count")).toContainText("SHA-256 Verified");
    await expect(page.getByTestId("verify-check-local-artifact-sha256")).toContainText("PASS");
    await expect(page.getByTestId("verify-check-galileo-osnma-tamper")).toContainText("PASS");
    for (const theme of ["dark", "light"] as const) {
      await setTheme(page, theme);
      const report = await auditWcagAA(page);
      expect(
        report.missingAccessibleNames,
        `System Verification (${theme}) missing accessible names`,
      ).toEqual([]);
      expect(
        report.contrastFailures,
        `System Verification (${theme}) WCAG AA contrast failures`,
      ).toEqual([]);
      await page.screenshot({
        path: `test-results/eip-self-verification-${theme}.png`,
        fullPage: false,
      });
    }

    // 9. Dual Plan + Operational HUD Split View (Inspector & Game Mode) — WCAG AA Dark & Light
    await page.getByTestId("mode-inspector").click();
    await expect(page.getByTestId("inspector-viewport-mode-split")).toBeVisible();
    await page.getByTestId("inspector-viewport-mode-split").click();
    await expect(page.getByTestId("inspector-operational-hud")).toBeVisible();
    for (const theme of ["dark", "light"] as const) {
      await setTheme(page, theme);
      const report = await auditWcagAA(page);
      expect(
        report.missingAccessibleNames,
        `Inspector Split Plan+HUD (${theme}) missing accessible names`,
      ).toEqual([]);
      expect(
        report.contrastFailures,
        `Inspector Split Plan+HUD (${theme}) WCAG AA contrast failures`,
      ).toEqual([]);
    }

    await page.getByTestId("mode-game").click();
    await expect(page.getByTestId("game-viewport-mode-split")).toBeVisible();
    await page.getByTestId("game-viewport-mode-split").click();
    await expect(page.getByTestId("game-operational-hud")).toBeVisible();
    for (const theme of ["dark", "light"] as const) {
      await setTheme(page, theme);
      const report = await auditWcagAA(page);
      expect(
        report.missingAccessibleNames,
        `Game Split Plan+HUD (${theme}) missing accessible names`,
      ).toEqual([]);
      expect(
        report.contrastFailures,
        `Game Split Plan+HUD (${theme}) WCAG AA contrast failures`,
      ).toEqual([]);
    }
  });
});
