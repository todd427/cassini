import { useEffect, useRef } from "react";

interface StormFxCanvasProps {
  phase: number; // 1..4
  theme: "dark" | "light";
}

interface RainDrop {
  x: number;
  y: number;
  len: number;
  speed: number;
  width: number;
  alpha: number;
  layer: 0 | 1 | 2;
}

interface SplashRing {
  x: number;
  y: number;
  radius: number;
  maxRadius: number;
  alpha: number;
}

interface MistPuff {
  x: number;
  y: number;
  rx: number;
  ry: number;
  vx: number;
  alpha: number;
}

interface LightningState {
  flashAlpha: number;
  cooldownSec: number;
  pulseStep: number;
  boltPoints: Array<[number, number]>;
}

const PHASE_CONFIG: Record<
  number,
  {
    dropCount: number;
    speedScale: number;
    windRatio: number;
    alphaScale: number;
    splashRate: number;
    mistAlpha: number;
    lightningInterval: [number, number] | null;
  }
> = {
  1: {
    dropCount: 70,
    speedScale: 0.9,
    windRatio: -0.22,
    alphaScale: 0.65,
    splashRate: 0.08,
    mistAlpha: 0.03,
    lightningInterval: null,
  },
  2: {
    dropCount: 135,
    speedScale: 1.2,
    windRatio: -0.32,
    alphaScale: 0.85,
    splashRate: 0.22,
    mistAlpha: 0.06,
    lightningInterval: null,
  },
  3: {
    dropCount: 210,
    speedScale: 1.55,
    windRatio: -0.44,
    alphaScale: 1.0,
    splashRate: 0.42,
    mistAlpha: 0.1,
    lightningInterval: [6.5, 11.5],
  },
  4: {
    dropCount: 290,
    speedScale: 1.9,
    windRatio: -0.56,
    alphaScale: 1.15,
    splashRate: 0.68,
    mistAlpha: 0.14,
    lightningInterval: [3.6, 7.2],
  },
};

function spawnDrop(w: number, h: number, randomY: boolean): RainDrop {
  const roll = Math.random();
  const layer: 0 | 1 | 2 = roll < 0.48 ? 0 : roll < 0.84 ? 1 : 2;
  const baseLen = layer === 0 ? 12 : layer === 1 ? 21 : 32;
  const baseSpeed = layer === 0 ? 340 : layer === 1 ? 540 : 790;
  const baseWidth = layer === 0 ? 0.85 : layer === 1 ? 1.2 : 1.7;
  const baseAlpha = layer === 0 ? 0.22 : layer === 1 ? 0.36 : 0.56;

  return {
    x: Math.random() * (w + 260) - 60,
    y: randomY ? Math.random() * h : -Math.random() * 140 - 20,
    len: baseLen * (0.8 + Math.random() * 0.45),
    speed: baseSpeed * (0.85 + Math.random() * 0.35),
    width: baseWidth,
    alpha: baseAlpha,
    layer,
  };
}

function buildLightningBolt(w: number, h: number): Array<[number, number]> {
  const pts: Array<[number, number]> = [];
  let cx = w * (0.18 + Math.random() * 0.64);
  let cy = 0;
  pts.push([cx, cy]);
  const segments = 6 + Math.floor(Math.random() * 4);
  const maxY = h * (0.38 + Math.random() * 0.24);
  for (let i = 1; i <= segments; i++) {
    cx += (Math.random() - 0.52) * 56;
    cy = (maxY * i) / segments;
    pts.push([cx, cy]);
  }
  return pts;
}

export function StormFxCanvas({ phase, theme }: StormFxCanvasProps) {
  const canvasRef = useRef<HTMLCanvasElement | null>(null);
  const clampedPhase = Math.max(1, Math.min(4, Math.round(phase)));

  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas) return;
    const ctx = canvas.getContext("2d");
    if (!ctx) return;

    const cfg = PHASE_CONFIG[clampedPhase] ?? PHASE_CONFIG[1];
    const reducedMotion =
      typeof window !== "undefined" &&
      window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;

    let width = Math.max(1, canvas.clientWidth);
    let height = Math.max(1, canvas.clientHeight);
    let dpr = Math.min(window.devicePixelRatio || 1, 2);

    const syncSize = () => {
      width = Math.max(1, canvas.clientWidth);
      height = Math.max(1, canvas.clientHeight);
      dpr = Math.min(window.devicePixelRatio || 1, 2);
      canvas.width = Math.round(width * dpr);
      canvas.height = Math.round(height * dpr);
    };
    syncSize();

    const resizeObserver =
      typeof ResizeObserver !== "undefined" ? new ResizeObserver(syncSize) : null;
    resizeObserver?.observe(canvas);

    const drops: RainDrop[] = Array.from({ length: cfg.dropCount }, () =>
      spawnDrop(width, height, true),
    );
    const splashes: SplashRing[] = [];
    const mists: MistPuff[] = Array.from({ length: 5 }, (_, i) => ({
      x: (width / 4) * i,
      y: height * (0.12 + (i % 3) * 0.28),
      rx: 140 + (i % 3) * 55,
      ry: 46 + (i % 2) * 24,
      vx: -(18 + i * 7) * (0.6 + clampedPhase * 0.25),
      alpha: cfg.mistAlpha * (0.75 + (i % 2) * 0.4),
    }));

    const lightning: LightningState = {
      flashAlpha: 0,
      cooldownSec: cfg.lightningInterval
        ? cfg.lightningInterval[0] +
          Math.random() * (cfg.lightningInterval[1] - cfg.lightningInterval[0])
        : 999,
      pulseStep: 0,
      boltPoints: [],
    };

    const isLight = theme === "light";
    const rainRgb = isLight ? "3, 105, 161" : "186, 230, 253";
    const foregroundRgb = isLight ? "15, 23, 42" : "224, 242, 254";
    const mistRgb = isLight ? "51, 65, 85" : "148, 163, 184";
    const flashRgb = isLight ? "255, 255, 255" : "224, 242, 254";

    const drawFrame = (dtSec: number) => {
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
      ctx.clearRect(0, 0, width, height);

      // 1. Drifting storm mist puffs (Phases 2-4 atmospheric depth)
      if (cfg.mistAlpha > 0) {
        for (const m of mists) {
          m.x += m.vx * dtSec;
          if (m.x + m.rx < -40) {
            m.x = width + m.rx + 40;
          }
          const grad = ctx.createRadialGradient(m.x, m.y, 6, m.x, m.y, m.rx);
          grad.addColorStop(0, `rgba(${mistRgb}, ${m.alpha.toFixed(3)})`);
          grad.addColorStop(1, `rgba(${mistRgb}, 0)`);
          ctx.fillStyle = grad;
          ctx.beginPath();
          ctx.ellipse(m.x, m.y, m.rx, m.ry, 0, 0, Math.PI * 2);
          ctx.fill();
        }
      }

      // 2. Multi-depth slanted rain streaks
      ctx.lineCap = "round";
      const flashBoost = lightning.flashAlpha > 0.02 ? 1 + lightning.flashAlpha * 1.4 : 1;

      for (let i = 0; i < drops.length; i++) {
        const d = drops[i];
        const dy = d.speed * cfg.speedScale * dtSec;
        const dx = dy * cfg.windRatio;
        d.x += dx;
        d.y += dy;

        if (d.y - d.len > height || d.x < -120) {
          drops[i] = spawnDrop(width, height, false);
          continue;
        }

        const segDx = d.len * cfg.windRatio;
        const segDy = d.len;
        const a = Math.min(0.85, d.alpha * cfg.alphaScale * flashBoost);
        ctx.strokeStyle =
          d.layer === 2
            ? `rgba(${foregroundRgb}, ${a.toFixed(3)})`
            : `rgba(${rainRgb}, ${a.toFixed(3)})`;
        ctx.lineWidth = d.width;
        ctx.beginPath();
        ctx.moveTo(d.x, d.y);
        ctx.lineTo(d.x + segDx, d.y + segDy);
        ctx.stroke();
      }

      // 3. Raindrop surface splash ripples
      if (!reducedMotion && Math.random() < cfg.splashRate && splashes.length < 28) {
        splashes.push({
          x: Math.random() * width,
          y: height * 0.08 + Math.random() * height * 0.84,
          radius: 1.5,
          maxRadius: 8 + Math.random() * 9,
          alpha: isLight ? 0.34 : 0.42,
        });
      }

      for (let i = splashes.length - 1; i >= 0; i--) {
        const s = splashes[i];
        s.radius += dtSec * 36;
        s.alpha -= dtSec * 1.15;
        if (s.alpha <= 0 || s.radius >= s.maxRadius) {
          splashes.splice(i, 1);
          continue;
        }
        ctx.strokeStyle = `rgba(${rainRgb}, ${Math.max(0, s.alpha).toFixed(3)})`;
        ctx.lineWidth = 1;
        ctx.beginPath();
        ctx.ellipse(s.x, s.y, s.radius, s.radius * 0.42, 0, 0, Math.PI * 2);
        ctx.stroke();
      }

      // 4. Phase 3-4 realistic double-flicker sheet lightning & distant bolt
      if (cfg.lightningInterval && !reducedMotion) {
        lightning.cooldownSec -= dtSec;
        if (lightning.cooldownSec <= 0) {
          lightning.flashAlpha = clampedPhase === 4 ? 0.28 : 0.17;
          lightning.pulseStep = 1;
          lightning.boltPoints = clampedPhase === 4 ? buildLightningBolt(width, height) : [];
          lightning.cooldownSec =
            cfg.lightningInterval[0] +
            Math.random() * (cfg.lightningInterval[1] - cfg.lightningInterval[0]);
        }

        if (lightning.flashAlpha > 0.005) {
          ctx.fillStyle = `rgba(${flashRgb}, ${lightning.flashAlpha.toFixed(3)})`;
          ctx.fillRect(0, 0, width, height);

          if (lightning.boltPoints.length > 1 && lightning.flashAlpha > 0.11) {
            ctx.save();
            ctx.strokeStyle = `rgba(224, 242, 254, ${Math.min(0.85, lightning.flashAlpha * 3.2).toFixed(3)})`;
            ctx.lineWidth = 1.8;
            ctx.shadowColor = "#38bdf8";
            ctx.shadowBlur = 10;
            ctx.beginPath();
            ctx.moveTo(lightning.boltPoints[0][0], lightning.boltPoints[0][1]);
            for (let j = 1; j < lightning.boltPoints.length; j++) {
              ctx.lineTo(lightning.boltPoints[j][0], lightning.boltPoints[j][1]);
            }
            ctx.stroke();
            ctx.restore();
          }

          lightning.flashAlpha *= Math.pow(0.03, dtSec);
          if (lightning.pulseStep === 1 && lightning.flashAlpha < 0.05) {
            lightning.pulseStep = 2;
            lightning.flashAlpha = clampedPhase === 4 ? 0.2 : 0.12;
          }
        }
      }
    };

    if (reducedMotion) {
      drawFrame(0);
      return () => resizeObserver?.disconnect();
    }

    let rafId = 0;
    let lastTs = performance.now();
    const tick = (now: number) => {
      const dtSec = Math.min(0.05, Math.max(0.001, (now - lastTs) / 1000));
      lastTs = now;
      if (!document.hidden) {
        drawFrame(dtSec);
      }
      rafId = requestAnimationFrame(tick);
    };
    rafId = requestAnimationFrame(tick);

    return () => {
      cancelAnimationFrame(rafId);
      resizeObserver?.disconnect();
    };
  }, [clampedPhase, theme]);

  return (
    <div
      className={`storm-fx-layer storm-phase-${clampedPhase}`}
      aria-hidden="true"
      data-testid="storm-fx-overlay"
    >
      <canvas ref={canvasRef} className="storm-fx-canvas" />
    </div>
  );
}
