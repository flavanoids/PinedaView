// SPDX-License-Identifier: Apache-2.0
/**
 * The game boot intro's sound (components/BootIntro), synthesised with Web
 * Audio, no samples: an homage to a 90s console start-up, not a copy of it.
 *
 *   0.0 s  a glassy swell rising out of nothing (detuned saws, opening filter,
 *          an airy noise sweep under it)
 *   1.5 s  a crystal chord as the diamond lands (FM bells, sparkling down)
 *   3.2 s  the deep "bwong" as the mark breathes (low inharmonic FM bell,
 *          a sub under it, a high glint over it)
 *
 * Everything runs through one long synthetic reverb. `level` is linear gain.
 */

export interface Chime {
  /** Fade it out over `seconds`, then let the audio go. */
  stop(seconds?: number): void;
}

/*
 * The reverb's impulse and the air's noise are a few hundred thousand random
 * samples: built per launch they held the Pi's main thread ~200 ms just as
 * the intro faded up. They're built once (or ahead, by warmBootChime while
 * the controller menu is open) and copied into each launch's buffers.
 */
const REVERB_S = 3.5;
const NOISE_S = 2.2;
/** The envelope is worked out once per this many samples: 64 is ~1.3 ms. */
const STEP = 64;
type Samples = Float32Array<ArrayBuffer>;
let made: { rate: number; reverb: Samples[]; noise: Samples } | null = null;

function samples(rate: number): NonNullable<typeof made> {
  if (made?.rate === rate) return made;
  const tail = (): Samples => {
    const n = Math.floor(rate * REVERB_S);
    const d = new Float32Array(n);
    for (let i = 0; i < n; i += STEP) {
      const env = Math.pow(1 - i / n, 3.2);
      const end = Math.min(n, i + STEP);
      for (let j = i; j < end; j++) d[j] = (Math.random() * 2 - 1) * env;
    }
    return d;
  };
  const air = new Float32Array(Math.floor(rate * NOISE_S));
  for (let i = 0; i < air.length; i++) air[i] = Math.random() * 2 - 1;
  made = { rate, reverb: [tail(), tail()], noise: air };
  return made;
}

/** Build the chime's samples ahead (an idle moment before a game starts). */
export function warmBootChime(rate = 48_000): void {
  samples(rate);
}

/** A reverb tail: decaying stereo noise as the impulse. */
function reverb(a: AudioContext): ConvolverNode {
  const src = samples(a.sampleRate).reverb;
  const buf = a.createBuffer(2, src[0]!.length, a.sampleRate);
  src.forEach((d, ch) => buf.copyToChannel(d, ch));
  const c = a.createConvolver();
  c.buffer = buf;
  return c;
}

function noise(a: AudioContext): AudioBufferSourceNode {
  const src = samples(a.sampleRate).noise;
  const buf = a.createBuffer(1, src.length, a.sampleRate);
  buf.copyToChannel(src, 0);
  const s = a.createBufferSource();
  s.buffer = buf;
  return s;
}

/** An FM bell: `ratio` sets how inharmonic, `index` how bright the strike. */
function bell(
  a: AudioContext,
  out: AudioNode,
  t: number,
  freq: number,
  decay: number,
  level: number,
  ratio = 3.5,
  index = 2.2,
): void {
  const car = a.createOscillator();
  const mod = a.createOscillator();
  const modGain = a.createGain();
  const amp = a.createGain();
  car.frequency.value = freq;
  mod.frequency.value = freq * ratio;
  modGain.gain.setValueAtTime(freq * index, t);
  modGain.gain.exponentialRampToValueAtTime(freq * 0.05, t + decay * 0.6);
  amp.gain.setValueAtTime(0.0001, t);
  amp.gain.exponentialRampToValueAtTime(level, t + 0.008);
  amp.gain.exponentialRampToValueAtTime(0.0001, t + decay);
  mod.connect(modGain).connect(car.frequency);
  car.connect(amp).connect(out);
  car.start(t);
  mod.start(t);
  car.stop(t + decay + 0.05);
  mod.stop(t + decay + 0.05);
}

/** `delay` (s): when the sound starts, so it lands with the animation. */
export function playBootChime(level = 0.5, delay = 0): Chime | null {
  if (typeof AudioContext === "undefined") return null;
  const a = new AudioContext();
  if (a.state === "suspended") void a.resume();
  const t0 = a.currentTime + 0.05 + delay;

  const master = a.createGain();
  master.gain.value = level;
  master.connect(a.destination);
  const dry = a.createGain();
  dry.gain.value = 0.7;
  dry.connect(master);
  const wet = a.createGain();
  wet.gain.value = 0.55;
  const verb = reverb(a);
  verb.connect(wet).connect(master);
  const bus = a.createGain();
  bus.connect(dry);
  bus.connect(verb);

  // 1. The swell: a D major-ish cluster of detuned saws, filter opening.
  const swellEnd = t0 + 1.55;
  const swellF = a.createBiquadFilter();
  swellF.type = "lowpass";
  swellF.Q.value = 6;
  swellF.frequency.setValueAtTime(180, t0);
  swellF.frequency.exponentialRampToValueAtTime(5200, swellEnd);
  swellF.frequency.exponentialRampToValueAtTime(900, swellEnd + 2.2);
  const swellG = a.createGain();
  swellG.gain.setValueAtTime(0.0001, t0);
  swellG.gain.exponentialRampToValueAtTime(0.16, swellEnd);
  swellG.gain.exponentialRampToValueAtTime(0.0001, swellEnd + 2.6);
  swellF.connect(swellG).connect(bus);
  for (const f of [146.83, 220, 293.66, 369.99, 440]) {
    for (const cents of [-9, 0, 8]) {
      const o = a.createOscillator();
      o.type = "sawtooth";
      o.frequency.setValueAtTime(f * 0.5, t0);
      o.frequency.exponentialRampToValueAtTime(f, swellEnd - 0.2);
      o.detune.value = cents;
      const g = a.createGain();
      g.gain.value = 0.06;
      o.connect(g).connect(swellF);
      o.start(t0);
      o.stop(swellEnd + 2.8);
    }
  }
  // The air under it: noise through a band sweeping up.
  const air = noise(a);
  const airF = a.createBiquadFilter();
  airF.type = "bandpass";
  airF.Q.value = 2.5;
  airF.frequency.setValueAtTime(400, t0);
  airF.frequency.exponentialRampToValueAtTime(7000, swellEnd);
  const airG = a.createGain();
  airG.gain.setValueAtTime(0.0001, t0);
  airG.gain.exponentialRampToValueAtTime(0.09, swellEnd - 0.1);
  airG.gain.exponentialRampToValueAtTime(0.0001, swellEnd + 0.5);
  air.connect(airF).connect(airG).connect(bus);
  air.start(t0);

  // 2. The crystal chord as the diamond lands, then sparkles falling.
  for (const [f, lv] of [
    [1174.66, 0.09],
    [1760, 0.07],
    [2349.32, 0.05],
    [2959.96, 0.035],
  ] as const) {
    bell(a, bus, swellEnd, f, 3.4, lv, 3.01, 1.4);
  }
  const sparkle = [3520, 2959.96, 2637.02, 2349.32, 1975.53, 1760];
  sparkle.forEach((f, i) => {
    bell(a, bus, swellEnd + 0.12 + i * 0.09, f, 1.6, 0.025, 4.2, 1.1);
  });

  // 3. The deep bwong as the mark breathes.
  const tb = t0 + 3.2;
  bell(a, bus, tb, 73.42, 5.5, 0.32, 1.41, 3.2);
  bell(a, bus, tb, 146.83, 4.5, 0.12, 2.76, 1.8);
  bell(a, bus, tb + 0.01, 1174.66, 3, 0.03, 3.5, 0.8);
  const sub = a.createOscillator();
  sub.frequency.setValueAtTime(55, tb);
  sub.frequency.exponentialRampToValueAtTime(36.71, tb + 4);
  const subG = a.createGain();
  subG.gain.setValueAtTime(0.0001, tb);
  subG.gain.exponentialRampToValueAtTime(0.28, tb + 0.03);
  subG.gain.exponentialRampToValueAtTime(0.0001, tb + 4.5);
  sub.connect(subG).connect(dry);
  sub.start(tb);
  sub.stop(tb + 4.6);

  let stopped = false;
  return {
    stop(seconds = 0.25) {
      if (stopped) return;
      stopped = true;
      const t = a.currentTime;
      master.gain.cancelScheduledValues(t);
      master.gain.setValueAtTime(master.gain.value, t);
      master.gain.linearRampToValueAtTime(0, t + seconds);
      setTimeout(() => void a.close().catch(() => {}), seconds * 1000 + 150);
    },
  };
}
