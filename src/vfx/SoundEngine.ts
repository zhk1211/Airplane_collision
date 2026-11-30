/**
 * Procedural Web Audio Synthesizer for the Oslo Freeport Hangar Crash:
 * - Night rain ambient bed
 * - 4-engine turbofan spool & approach rumble
 * - Sparkling high-frequency glass curtain wall shatter
 * - Deep sub-bass fuselage crunch & ignition boom
 */
export class SoundEngine {
  private ctx: AudioContext | null = null;
  private masterGain: GainNode | null = null;
  private rainGain: GainNode | null = null;
  private jetGain: GainNode | null = null;
  private jetOsc: OscillatorNode | null = null;
  private mediaDest: MediaStreamAudioDestinationNode | null = null;
  public enabled = false;

  public toggle(): boolean {
    this.enabled = !this.enabled;
    if (this.enabled) {
      this.ensureContext();
      if (this.ctx?.state === 'suspended') {
        this.ctx.resume();
      }
      if (this.masterGain && this.ctx) {
        this.masterGain.gain.setTargetAtTime(0.45, this.ctx.currentTime, 0.08);
      }
    } else if (this.masterGain && this.ctx) {
      this.masterGain.gain.setTargetAtTime(0.0, this.ctx.currentTime, 0.08);
    }
    return this.enabled;
  }

  private ensureContext(): void {
    if (this.ctx) return;
    const AudioCtx = window.AudioContext || (window as unknown as { webkitAudioContext: typeof AudioContext }).webkitAudioContext;
    this.ctx = new AudioCtx();

    this.masterGain = this.ctx.createGain();
    this.masterGain.gain.value = 0.0;
    this.masterGain.connect(this.ctx.destination);
    this.mediaDest = this.ctx.createMediaStreamDestination();
    this.masterGain.connect(this.mediaDest);

    // Continuous white-noise buffer for rain & jet rumble
    const bufSize = this.ctx.sampleRate * 2;
    const noiseBuf = this.ctx.createBuffer(1, bufSize, this.ctx.sampleRate);
    const data = noiseBuf.getChannelData(0);
    for (let i = 0; i < bufSize; i++) data[i] = Math.random() * 2 - 1;

    // 1. Subtle Rain Bed
    const rainSrc = this.ctx.createBufferSource();
    rainSrc.buffer = noiseBuf;
    rainSrc.loop = true;
    const rainFilter = this.ctx.createBiquadFilter();
    rainFilter.type = 'bandpass';
    rainFilter.frequency.value = 2400;
    rainFilter.Q.value = 0.6;
    this.rainGain = this.ctx.createGain();
    this.rainGain.gain.value = 0.08;
    rainSrc.connect(rainFilter).connect(this.rainGain).connect(this.masterGain);
    rainSrc.start();

    // 2. Jet Turbofan Whine & Rumble
    this.jetOsc = this.ctx.createOscillator();
    this.jetOsc.type = 'sawtooth';
    this.jetOsc.frequency.value = 95;
    const jetFilter = this.ctx.createBiquadFilter();
    jetFilter.type = 'lowpass';
    jetFilter.frequency.value = 340;
    this.jetGain = this.ctx.createGain();
    this.jetGain.gain.value = 0.0;
    this.jetOsc.connect(jetFilter).connect(this.jetGain).connect(this.masterGain);
    this.jetOsc.start();
  }

  public getRecordingAudioStream(): MediaStream | null {
    try {
      this.ensureContext();
      if (this.ctx?.state === 'suspended') {
        this.ctx.resume();
      }
      if (!this.enabled && this.masterGain && this.ctx) {
        this.enabled = true;
        this.masterGain.gain.setTargetAtTime(0.45, this.ctx.currentTime, 0.05);
      }
      return this.mediaDest?.stream ?? null;
    } catch {
      return null;
    }
  }

  public updateJetLevel(speedRatio: number, isPlaying: boolean): void {
    if (!this.ctx || !this.jetGain || !this.jetOsc) return;
    const target = this.enabled && isPlaying ? Math.min(0.28, speedRatio * 0.24) : 0;
    this.jetGain.gain.setTargetAtTime(target, this.ctx.currentTime, 0.1);
    this.jetOsc.frequency.setTargetAtTime(70 + speedRatio * 75, this.ctx.currentTime, 0.1);
  }

  public playGlassShatter(): void {
    if (!this.enabled) return;
    this.ensureContext();
    if (!this.ctx || !this.masterGain) return;
    const now = this.ctx.currentTime;

    // High-frequency crisp noise burst
    const dur = 1.25;
    const buf = this.ctx.createBuffer(1, Math.floor(this.ctx.sampleRate * dur), this.ctx.sampleRate);
    const ch = buf.getChannelData(0);
    for (let i = 0; i < ch.length; i++) {
      const env = Math.pow(1 - i / ch.length, 2.2);
      const tinkle = Math.sin(i * 0.21) * Math.sin(i * 0.073);
      ch[i] = ((Math.random() * 2 - 1) * 0.7 + tinkle * 0.3) * env;
    }
    const src = this.ctx.createBufferSource();
    src.buffer = buf;

    const hp = this.ctx.createBiquadFilter();
    hp.type = 'highpass';
    hp.frequency.value = 1800;

    const g = this.ctx.createGain();
    g.gain.setValueAtTime(0.65, now);
    g.gain.exponentialRampToValueAtTime(0.01, now + dur);

    src.connect(hp).connect(g).connect(this.masterGain);
    src.start(now);
  }

  public playHeavyImpact(): void {
    if (!this.enabled) return;
    this.ensureContext();
    if (!this.ctx || !this.masterGain) return;
    const now = this.ctx.currentTime;

    // Deep sub-bass impact thump
    const osc = this.ctx.createOscillator();
    osc.type = 'sine';
    osc.frequency.setValueAtTime(115, now);
    osc.frequency.exponentialRampToValueAtTime(24, now + 0.85);

    const g = this.ctx.createGain();
    g.gain.setValueAtTime(0.95, now);
    g.gain.exponentialRampToValueAtTime(0.005, now + 1.1);

    osc.connect(g).connect(this.masterGain);
    osc.start(now);
    osc.stop(now + 1.15);

    // Metallic crunch noise
    const dur = 0.9;
    const buf = this.ctx.createBuffer(1, Math.floor(this.ctx.sampleRate * dur), this.ctx.sampleRate);
    const ch = buf.getChannelData(0);
    for (let i = 0; i < ch.length; i++) {
      ch[i] = (Math.random() * 2 - 1) * Math.pow(1 - i / ch.length, 1.8);
    }
    const nSrc = this.ctx.createBufferSource();
    nSrc.buffer = buf;
    const lp = this.ctx.createBiquadFilter();
    lp.type = 'lowpass';
    lp.frequency.value = 620;
    const ng = this.ctx.createGain();
    ng.gain.setValueAtTime(0.6, now);
    ng.gain.exponentialRampToValueAtTime(0.01, now + dur);
    nSrc.connect(lp).connect(ng).connect(this.masterGain);
    nSrc.start(now);
  }
}
