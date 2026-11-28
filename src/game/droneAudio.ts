/**
 * Procedural Web Audio synthesizer for an indoor Cinewhoop quadcopter:
 * 4 slightly detuned brushless rotor harmonics + soft ducted airflow noise.
 */
export class DroneAudio {
  private ctx: AudioContext | null = null;
  private masterGain: GainNode | null = null;
  private oscs: OscillatorNode[] = [];
  private motorFilter: BiquadFilterNode | null = null;
  private motorGain: GainNode | null = null;
  private airGain: GainNode | null = null;
  private airFilter: BiquadFilterNode | null = null;
  private bubbleGain: GainNode | null = null;
  private bubbleTimer = 0;
  private droneSilent = true;
  public muted = false;
  private started = false;

  public unlock(): void {
    if (this.started) {
      if (this.ctx?.state === 'suspended') void this.ctx.resume();
      return;
    }
    const AudioCtx =
      window.AudioContext || (window as unknown as { webkitAudioContext: typeof AudioContext }).webkitAudioContext;
    if (!AudioCtx) return;

    this.ctx = new AudioCtx();
    this.masterGain = this.ctx.createGain();
    this.masterGain.gain.value = this.muted ? 0 : 0.22;
    this.masterGain.connect(this.ctx.destination);

    this.motorFilter = this.ctx.createBiquadFilter();
    this.motorFilter.type = 'bandpass';
    this.motorFilter.frequency.value = 520;
    this.motorFilter.Q.value = 1.4;

    this.motorGain = this.ctx.createGain();
    this.motorGain.gain.value = 0.0;
    this.motorFilter.connect(this.motorGain);
    this.motorGain.connect(this.masterGain);

    // 4 slightly detuned rotors for authentic quadcopter shimmer
    const ratios = [1.0, 1.018, 0.986, 1.034];
    for (const r of ratios) {
      const osc = this.ctx.createOscillator();
      osc.type = 'sawtooth';
      osc.frequency.value = 185 * r;
      const g = this.ctx.createGain();
      g.gain.value = 0.25;
      osc.connect(g);
      g.connect(this.motorFilter);
      osc.start();
      this.oscs.push(osc);
    }

    // Soft ducted prop airflow noise
    const bufSize = this.ctx.sampleRate * 1.5;
    const buf = this.ctx.createBuffer(1, bufSize, this.ctx.sampleRate);
    const ch = buf.getChannelData(0);
    for (let i = 0; i < bufSize; i++) ch[i] = Math.random() * 2 - 1;
    const noise = this.ctx.createBufferSource();
    noise.buffer = buf;
    noise.loop = true;

    this.airFilter = this.ctx.createBiquadFilter();
    this.airFilter.type = 'bandpass';
    this.airFilter.frequency.value = 900;
    this.airFilter.Q.value = 0.9;

    this.airGain = this.ctx.createGain();
    this.airGain.gain.value = 0.0;
    noise.connect(this.airFilter);
    this.airFilter.connect(this.airGain);
    this.airGain.connect(this.masterGain);
    noise.start();

    // Soft filtered aquarium water-filter hum (spatial proximity gain)
    const aqFilter = this.ctx.createBiquadFilter();
    aqFilter.type = 'bandpass';
    aqFilter.frequency.value = 1150;
    aqFilter.Q.value = 1.8;
    this.bubbleGain = this.ctx.createGain();
    this.bubbleGain.gain.value = 0.0;
    noise.connect(aqFilter);
    aqFilter.connect(this.bubbleGain);
    this.bubbleGain.connect(this.masterGain);

    this.started = true;
  }

  public setMuted(muted: boolean): void {
    this.muted = muted;
    if (this.masterGain && this.ctx) {
      this.masterGain.gain.setTargetAtTime(muted ? 0 : 0.22, this.ctx.currentTime, 0.05);
    }
  }

  public update(rpmNorm: number, speedMps: number, landed: boolean): void {
    if (!this.started || !this.ctx || !this.motorFilter || !this.motorGain || !this.airGain || !this.airFilter) {
      return;
    }
    const now = this.ctx.currentTime;
    if (this.droneSilent) {
      this.motorGain.gain.setTargetAtTime(0.0, now, 0.025);
      this.airGain.gain.setTargetAtTime(0.0, now, 0.025);
      return;
    }
    const load = landed ? 0.15 : Math.min(1.5, 0.55 + rpmNorm * 0.75 + speedMps * 0.14);
    const ratios = [1.0, 1.018, 0.986, 1.034];
    const baseFreq = 135 + load * 155;
    this.oscs.forEach((osc, i) => {
      osc.frequency.setTargetAtTime(baseFreq * ratios[i], now, 0.05);
    });
    this.motorFilter.frequency.setTargetAtTime(320 + load * 620, now, 0.06);
    this.motorGain.gain.setTargetAtTime(landed ? 0.025 : 0.06 + load * 0.055, now, 0.06);
    this.airFilter.frequency.setTargetAtTime(650 + load * 950, now, 0.06);
    this.airGain.gain.setTargetAtTime(landed ? 0.01 : 0.04 + load * 0.06, now, 0.06);
  }

  /** Spatial gentle aquarium water-bubbling & filter sound when near the tank */
  public updateAquariumAmbience(dt: number, distToAquarium: number, active: boolean): void {
    if (!this.started || !this.ctx || !this.masterGain || !this.bubbleGain) return;
    const prox = active ? Math.max(0, 1.0 - distToAquarium / 2.2) : 0;
    const targetHum = prox * prox * 0.09;
    this.bubbleGain.gain.setTargetAtTime(targetHum, this.ctx.currentTime, 0.12);

    if (prox > 0.15 && !this.muted) {
      this.bubbleTimer -= dt;
      if (this.bubbleTimer <= 0) {
        this.bubbleTimer = 0.14 + Math.random() * 0.28;
        const now = this.ctx.currentTime;
        const osc = this.ctx.createOscillator();
        const g = this.ctx.createGain();
        const f0 = 320 + Math.random() * 340;
        osc.type = 'sine';
        osc.frequency.setValueAtTime(f0, now);
        osc.frequency.exponentialRampToValueAtTime(f0 * 2.1, now + 0.055);
        g.gain.setValueAtTime(prox * prox * 0.16, now);
        g.gain.exponentialRampToValueAtTime(0.001, now + 0.065);
        osc.connect(g);
        g.connect(this.masterGain);
        osc.start(now);
        osc.stop(now + 0.07);
      }
    }
  }

  /** Hard-silence drone rotors cleanly when switched to Racing Kart mode or Start Screen */
  public setDroneSilent(silent: boolean): void {
    const changed = this.droneSilent !== silent;
    this.droneSilent = silent;
    if (!changed || !this.started || !this.ctx || !this.motorGain || !this.airGain) return;
    if (silent) {
      const now = this.ctx.currentTime;
      this.motorGain.gain.setTargetAtTime(0.0, now, 0.025);
      this.airGain.gain.setTargetAtTime(0.0, now, 0.025);
    }
  }

  /** Crisp mechanical light/appliance toggle click */
  public playSwitchClick(isOn: boolean): void {
    this.unlock();
    if (!this.ctx || !this.masterGain || this.muted) return;
    const now = this.ctx.currentTime;
    const osc = this.ctx.createOscillator();
    const g = this.ctx.createGain();
    osc.type = 'triangle';
    osc.frequency.setValueAtTime(isOn ? 620 : 380, now);
    osc.frequency.exponentialRampToValueAtTime(isOn ? 1150 : 210, now + 0.055);
    g.gain.setValueAtTime(0.35, now);
    g.gain.exponentialRampToValueAtTime(0.001, now + 0.065);
    osc.connect(g);
    g.connect(this.masterGain);
    osc.start(now);
    osc.stop(now + 0.07);
  }

  /** Sparkling rising crystal pickup chime */
  public playCrystal(combo: number): void {
    this.unlock();
    if (!this.ctx || !this.masterGain || this.muted) return;
    const now = this.ctx.currentTime;
    const base = 740 * Math.pow(1.06, Math.min(combo, 8));
    const osc = this.ctx.createOscillator();
    const g = this.ctx.createGain();
    osc.type = 'sine';
    osc.frequency.setValueAtTime(base, now);
    osc.frequency.exponentialRampToValueAtTime(base * 1.5, now + 0.13);
    g.gain.setValueAtTime(0.45, now);
    g.gain.exponentialRampToValueAtTime(0.001, now + 0.18);
    osc.connect(g);
    g.connect(this.masterGain);
    osc.start(now);
    osc.stop(now + 0.19);
  }

  /** Energetic harmonic chord when flying through an FPV neon gate */
  public playGatePass(combo: number): void {
    this.unlock();
    if (!this.ctx || !this.masterGain || this.muted) return;
    const now = this.ctx.currentTime;
    const shift = Math.pow(1.06, Math.min(combo - 1, 8));
    const freqs = [523.25, 659.25, 783.99, 1046.5];
    freqs.forEach((f, idx) => {
      if (!this.ctx || !this.masterGain) return;
      const osc = this.ctx.createOscillator();
      const g = this.ctx.createGain();
      osc.type = 'triangle';
      const t0 = now + idx * 0.032;
      osc.frequency.setValueAtTime(f * shift, t0);
      g.gain.setValueAtTime(0.001, t0);
      g.gain.linearRampToValueAtTime(0.32, t0 + 0.02);
      g.gain.exponentialRampToValueAtTime(0.001, t0 + 0.28);
      osc.connect(g);
      g.connect(this.masterGain);
      osc.start(t0);
      osc.stop(t0 + 0.30);
    });
  }

  /** Round finished fanfare */
  public playFinish(): void {
    this.unlock();
    if (!this.ctx || !this.masterGain || this.muted) return;
    const now = this.ctx.currentTime;
    [523.25, 659.25, 783.99, 1046.5, 1318.5].forEach((f, i) => {
      if (!this.ctx || !this.masterGain) return;
      const osc = this.ctx.createOscillator();
      const g = this.ctx.createGain();
      osc.type = 'sine';
      const t0 = now + i * 0.06;
      osc.frequency.setValueAtTime(f, t0);
      g.gain.setValueAtTime(0.30, t0);
      g.gain.exponentialRampToValueAtTime(0.001, t0 + 0.42);
      osc.connect(g);
      g.connect(this.masterGain);
      osc.start(t0);
      osc.stop(t0 + 0.45);
    });
  }
}
