/**
 * Procedural Web Audio synthesizer for the micro-kart:
 * engine RPM buzz, drift tire screech, turbo boost whoosh, jump landing thud, and race beeps.
 */
export class KartAudio {
  private ctx: AudioContext | null = null;
  private masterGain: GainNode | null = null;
  private oscMain: OscillatorNode | null = null;
  private oscSub: OscillatorNode | null = null;
  private engineFilter: BiquadFilterNode | null = null;
  private engineGain: GainNode | null = null;
  private driftFilter: BiquadFilterNode | null = null;
  private driftGain: GainNode | null = null;
  public muted = false;
  private started = false;
  private silent = true;

  public unlock(): void {
    if (this.started) {
      if (this.ctx?.state === 'suspended') {
        void this.ctx.resume();
      }
      return;
    }
    const AudioCtx = window.AudioContext || (window as unknown as { webkitAudioContext: typeof AudioContext }).webkitAudioContext;
    if (!AudioCtx) return;

    this.ctx = new AudioCtx();
    this.masterGain = this.ctx.createGain();
    this.masterGain.gain.value = this.muted ? 0 : 0.34;
    this.masterGain.connect(this.ctx.destination);

    // Engine dual-oscillator synth
    this.engineFilter = this.ctx.createBiquadFilter();
    this.engineFilter.type = 'lowpass';
    this.engineFilter.frequency.value = 340;
    this.engineFilter.Q.value = 3.0;

    this.engineGain = this.ctx.createGain();
    this.engineGain.gain.value = 0.0;

    this.oscMain = this.ctx.createOscillator();
    this.oscMain.type = 'sawtooth';
    this.oscMain.frequency.value = 68;

    this.oscSub = this.ctx.createOscillator();
    this.oscSub.type = 'triangle';
    this.oscSub.frequency.value = 136;

    this.oscMain.connect(this.engineFilter);
    this.oscSub.connect(this.engineFilter);
    this.engineFilter.connect(this.engineGain);
    this.engineGain.connect(this.masterGain);

    this.oscMain.start();
    this.oscSub.start();

    // Drift noise loop
    const bufferSize = this.ctx.sampleRate * 1.5;
    const noiseBuf = this.ctx.createBuffer(1, bufferSize, this.ctx.sampleRate);
    const data = noiseBuf.getChannelData(0);
    for (let i = 0; i < bufferSize; i++) {
      data[i] = Math.random() * 2 - 1;
    }
    const noiseSrc = this.ctx.createBufferSource();
    noiseSrc.buffer = noiseBuf;
    noiseSrc.loop = true;

    this.driftFilter = this.ctx.createBiquadFilter();
    this.driftFilter.type = 'bandpass';
    this.driftFilter.frequency.value = 1650;
    this.driftFilter.Q.value = 4.5;

    this.driftGain = this.ctx.createGain();
    this.driftGain.gain.value = 0.0;

    noiseSrc.connect(this.driftFilter);
    this.driftFilter.connect(this.driftGain);
    this.driftGain.connect(this.masterGain);
    noiseSrc.start();

    this.started = true;
  }

  public setMuted(muted: boolean): void {
    this.muted = muted;
    if (this.masterGain && this.ctx) {
      this.masterGain.gain.setTargetAtTime(muted ? 0 : 0.34, this.ctx.currentTime, 0.04);
    }
  }

  /** Hard-silence kart engine & drift screech when exiting Racing Mode into Drone Mode */
  public setSilent(silent: boolean): void {
    const changed = this.silent !== silent;
    this.silent = silent;
    if (!changed || !this.started || !this.ctx || !this.engineGain || !this.driftGain) return;
    if (silent) {
      const now = this.ctx.currentTime;
      this.engineGain.gain.setTargetAtTime(0.0, now, 0.025);
      this.driftGain.gain.setTargetAtTime(0.0, now, 0.025);
    }
  }

  public updateEngine(speedNorm: number, throttle: number, drifting: boolean, boostActive: boolean, grounded: boolean): void {
    if (!this.started || !this.ctx || !this.oscMain || !this.oscSub || !this.engineFilter || !this.engineGain || !this.driftGain) {
      return;
    }
    const now = this.ctx.currentTime;
    if (this.silent) {
      this.engineGain.gain.setTargetAtTime(0.0, now, 0.025);
      this.driftGain.gain.setTargetAtTime(0.0, now, 0.025);
      return;
    }
    const rpm = Math.min(1.45, Math.abs(speedNorm) * 0.95 + throttle * 0.28 + (boostActive ? 0.35 : 0) + (grounded ? 0 : 0.18));
    const baseFreq = 62 + rpm * 155;
    this.oscMain.frequency.setTargetAtTime(baseFreq, now, 0.04);
    this.oscSub.frequency.setTargetAtTime(baseFreq * 1.99, now, 0.04);
    this.engineFilter.frequency.setTargetAtTime(260 + rpm * 1100 + (boostActive ? 500 : 0), now, 0.05);
    this.engineGain.gain.setTargetAtTime(0.08 + throttle * 0.10 + Math.abs(speedNorm) * 0.08, now, 0.05);

    const screechTarget = drifting && grounded && Math.abs(speedNorm) > 0.25 ? Math.min(0.16, Math.abs(speedNorm) * 0.16) : 0.0;
    this.driftGain.gain.setTargetAtTime(screechTarget, now, 0.04);
  }

  public playBoost(): void {
    if (!this.started || !this.ctx || !this.masterGain || this.muted) return;
    const now = this.ctx.currentTime;
    const osc = this.ctx.createOscillator();
    const g = this.ctx.createGain();
    osc.type = 'sawtooth';
    osc.frequency.setValueAtTime(240, now);
    osc.frequency.exponentialRampToValueAtTime(860, now + 0.32);
    g.gain.setValueAtTime(0.22, now);
    g.gain.exponentialRampToValueAtTime(0.001, now + 0.38);
    osc.connect(g);
    g.connect(this.masterGain);
    osc.start(now);
    osc.stop(now + 0.4);
  }

  public playBump(intensity: number): void {
    if (!this.started || !this.ctx || !this.masterGain || this.muted) return;
    const now = this.ctx.currentTime;
    const osc = this.ctx.createOscillator();
    const g = this.ctx.createGain();
    osc.type = 'triangle';
    osc.frequency.setValueAtTime(135, now);
    osc.frequency.exponentialRampToValueAtTime(42, now + 0.14);
    const vol = Math.min(0.35, 0.08 + intensity * 0.25);
    g.gain.setValueAtTime(vol, now);
    g.gain.exponentialRampToValueAtTime(0.001, now + 0.16);
    osc.connect(g);
    g.connect(this.masterGain);
    osc.start(now);
    osc.stop(now + 0.17);
  }

  public playBeep(high = false): void {
    if (!this.started || !this.ctx || !this.masterGain || this.muted) return;
    const now = this.ctx.currentTime;
    const osc = this.ctx.createOscillator();
    const g = this.ctx.createGain();
    osc.type = 'sine';
    osc.frequency.setValueAtTime(high ? 880 : 440, now);
    g.gain.setValueAtTime(0.24, now);
    g.gain.exponentialRampToValueAtTime(0.001, now + (high ? 0.35 : 0.18));
    osc.connect(g);
    g.connect(this.masterGain);
    osc.start(now);
    osc.stop(now + (high ? 0.38 : 0.2));
  }

  public playLapChime(isFinish = false): void {
    if (!this.started || !this.ctx || !this.masterGain || this.muted) return;
    const notes = isFinish ? [523.25, 659.25, 783.99, 1046.5] : [587.33, 880.0];
    const now = this.ctx.currentTime;
    notes.forEach((freq, i) => {
      if (!this.ctx || !this.masterGain) return;
      const osc = this.ctx.createOscillator();
      const g = this.ctx.createGain();
      osc.type = 'triangle';
      osc.frequency.setValueAtTime(freq, now + i * 0.09);
      g.gain.setValueAtTime(0.22, now + i * 0.09);
      g.gain.exponentialRampToValueAtTime(0.001, now + i * 0.09 + 0.28);
      osc.connect(g);
      g.connect(this.masterGain);
      osc.start(now + i * 0.09);
      osc.stop(now + i * 0.09 + 0.3);
    });
  }
}
