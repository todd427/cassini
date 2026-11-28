/**
 * Zero-dependency Web Audio API procedural sound synthesizer for CriticalLink Tactical Mode.
 * Offline-first, graceful no-op in headless/unsupported browsers, and user-mutable.
 */

class TacticalSfxEngine {
  private ctx: AudioContext | null = null;
  private muted = false;

  isMuted(): boolean {
    return this.muted;
  }

  setMuted(next: boolean): void {
    this.muted = next;
  }

  private ensureContext(): AudioContext | null {
    if (this.muted || typeof window === "undefined") return null;
    const AudioCtx =
      window.AudioContext ||
      (window as unknown as { webkitAudioContext?: typeof AudioContext }).webkitAudioContext;
    if (!AudioCtx) return null;
    try {
      if (!this.ctx) {
        this.ctx = new AudioCtx();
      }
      if (this.ctx.state === "suspended") {
        void this.ctx.resume();
      }
      return this.ctx;
    } catch {
      return null;
    }
  }

  private playTone(
    freqStart: number,
    freqEnd: number,
    durationSec: number,
    type: OscillatorType,
    gainPeak: number,
    delaySec = 0,
  ): void {
    const ctx = this.ensureContext();
    if (!ctx) return;
    const now = ctx.currentTime + delaySec;
    const osc = ctx.createOscillator();
    const gain = ctx.createGain();
    osc.type = type;
    osc.frequency.setValueAtTime(freqStart, now);
    if (freqEnd !== freqStart) {
      osc.frequency.exponentialRampToValueAtTime(Math.max(20, freqEnd), now + durationSec);
    }
    gain.gain.setValueAtTime(0.0001, now);
    gain.gain.linearRampToValueAtTime(gainPeak, now + 0.012);
    gain.gain.exponentialRampToValueAtTime(0.0001, now + durationSec);

    osc.connect(gain);
    gain.connect(ctx.destination);
    osc.start(now);
    osc.stop(now + durationSec + 0.02);
  }

  private playNoise(durationSec: number, filterFreq: number, gainPeak: number, delaySec = 0): void {
    const ctx = this.ensureContext();
    if (!ctx) return;
    const now = ctx.currentTime + delaySec;
    const sampleRate = ctx.sampleRate;
    const length = Math.max(1, Math.floor(sampleRate * durationSec));
    const buffer = ctx.createBuffer(1, length, sampleRate);
    const data = buffer.getChannelData(0);
    for (let i = 0; i < length; i++) {
      data[i] = Math.random() * 2 - 1;
    }

    const src = ctx.createBufferSource();
    src.buffer = buffer;

    const filter = ctx.createBiquadFilter();
    filter.type = "bandpass";
    filter.frequency.setValueAtTime(filterFreq, now);
    filter.Q.setValueAtTime(1.4, now);

    const gain = ctx.createGain();
    gain.gain.setValueAtTime(0.0001, now);
    gain.gain.linearRampToValueAtTime(gainPeak, now + 0.02);
    gain.gain.exponentialRampToValueAtTime(0.0001, now + durationSec);

    src.connect(filter);
    filter.connect(gain);
    gain.connect(ctx.destination);
    src.start(now);
    src.stop(now + durationSec + 0.02);
  }

  playStamp(confirmed: boolean): void {
    // Tactile desk stamp thud
    this.playTone(135, 48, 0.09, "triangle", 0.16, 0);
    if (confirmed) {
      this.playTone(520, 520, 0.08, "sine", 0.07, 0.05);
      this.playTone(780, 780, 0.12, "sine", 0.07, 0.11);
    } else {
      this.playTone(240, 175, 0.16, "sawtooth", 0.06, 0.06);
    }
  }

  playDrive(): void {
    this.playTone(110, 148, 0.22, "triangle", 0.08, 0);
    this.playNoise(0.2, 420, 0.035, 0.02);
  }

  playShallowFord(): void {
    // Water wading swoosh + steady engine torque
    this.playNoise(0.45, 780, 0.09, 0);
    this.playTone(95, 130, 0.35, "sawtooth", 0.05, 0.04);
  }

  playHazardHit(): void {
    // Impact crunch + double warning klaxon
    this.playNoise(0.28, 320, 0.14, 0);
    this.playTone(340, 190, 0.16, "sawtooth", 0.11, 0.02);
    this.playTone(260, 140, 0.22, "sawtooth", 0.11, 0.2);
  }

  playDroneScan(hazardDetected: boolean): void {
    // Radar sweep ping + telemetry lock
    this.playTone(420, 1180, 0.24, "sine", 0.07, 0);
    this.playNoise(0.18, 1900, 0.03, 0.04);
    if (hazardDetected) {
      this.playTone(620, 440, 0.16, "square", 0.06, 0.26);
    } else {
      this.playTone(880, 1100, 0.14, "sine", 0.07, 0.26);
    }
  }

  playStormEscalation(): void {
    // Distant thunder rumble + radio squelch
    this.playNoise(0.65, 140, 0.12, 0);
    this.playNoise(0.09, 2400, 0.04, 0.18);
  }

  playRadioSelect(): void {
    this.playTone(660, 740, 0.045, "sine", 0.05, 0);
    this.playNoise(0.035, 2200, 0.025, 0);
  }

  playSosResolved(): void {
    this.playTone(523.25, 523.25, 0.1, "triangle", 0.09, 0);
    this.playTone(659.25, 659.25, 0.1, "triangle", 0.09, 0.09);
    this.playTone(783.99, 783.99, 0.18, "triangle", 0.1, 0.18);
  }

  playOsnmaVerify(passed: boolean): void {
    // 4-layer cryptographic verification cadence
    this.playTone(580, 680, 0.06, "sine", 0.06, 0);
    this.playTone(720, 840, 0.06, "sine", 0.06, 0.07);
    if (passed) {
      this.playTone(960, 1080, 0.14, "sine", 0.08, 0.14);
    } else {
      this.playTone(300, 180, 0.24, "sawtooth", 0.1, 0.14);
    }
  }

  playVictory(): void {
    const notes = [523.25, 659.25, 783.99, 1046.5];
    notes.forEach((n, idx) => {
      this.playTone(n, n, idx === notes.length - 1 ? 0.36 : 0.12, "triangle", 0.1, idx * 0.1);
    });
  }

  playFailure(): void {
    this.playTone(311.13, 277.18, 0.22, "sawtooth", 0.08, 0);
    this.playTone(233.08, 174.61, 0.4, "sawtooth", 0.08, 0.24);
  }
}

export const tacticalSfx = new TacticalSfxEngine();
