/** Stateless performance motion: arrival is at the MIDI onset, never delayed after it. */
export type Activation = {
  time: number;
  x: number;
  y: number;
  staff: number;
  voice?: string;
  pitch: number;
  velocity: number;
  duration: number;
  scoreId: string;
  kind: string;
  system: number;
  eventId: string;
};
import {FPS, INTRO_FRAMES, SCORE_SCALE} from './config';
export {INTRO_FRAMES, SCORE_SCALE};
export const INTRO_SECONDS = INTRO_FRAMES / FPS;
// Repeated noteheads keep the latest triggered ring, regardless of input order.
// Equal-time ties keep the later entry, matching the original sorted-data behavior.
// Per-scoreId index, built once per activation array. Keeps the original rule:
// a note is suppressed when a later-or-equal-time event of the same scoreId has already fired.
const ringIndex = new WeakMap<Activation[], Map<string, {time: number; idx: number}[]>>();
const getRingIndex = (notes: Activation[]) => {
  let m = ringIndex.get(notes);
  if (!m) {
    m = new Map();
    notes.forEach((n, i) => {
      const a = m!.get(n.scoreId) ?? [];
      a.push({time: n.time, idx: i});
      m!.set(n.scoreId, a);
    });
    m.forEach((a) => a.sort((x, y) => x.time - y.time || x.idx - y.idx));
    ringIndex.set(notes, m);
  }
  return m;
};
export const activeRingsAt = (notes: Activation[], t: number) => {
  const idx = getRingIndex(notes);
  const out: Activation[] = [];
  for (let i = 0; i < notes.length; i++) {
    const note = notes[i];
    if (t < note.time || t - note.time > 3.6) continue;
    const bucket = idx.get(note.scoreId)!;
    let lo = 0, hi = bucket.length - 1, last = -1;
    while (lo <= hi) {
      const mid = (lo + hi) >> 1;
      if (bucket[mid].time <= t) { last = mid; lo = mid + 1; } else hi = mid - 1;
    }
    if (last >= 0) {
      const e = bucket[last];
      if (e.time > note.time || (e.time === note.time && e.idx > i)) continue;
    }
    out.push(note);
  }
  return out;
};
/**
 * Experimental merge window (seconds) for rolled chords: notes that sit on the exact same
 * column and start within this window are treated as one landing. 0 restores the original
 * behaviour, where only notes with an identical onset are grouped.
 */
const CHORD_WINDOW_SECONDS = 0; // chord merge disabled: every landing keeps its own hop

export const groupLandings = (notes: Activation[], staff: number) => {
  const groups: Activation[][] = [];
  // The dataset defines the requested musical range; no piece-specific cutoff.
  for (const note of notes
    .filter((n) => n.staff === staff)
    .sort((a, b) => a.time - b.time)) {
    const last = groups[groups.length - 1];
    if (last) {
      const prev = last[last.length - 1];
      const sameOnset = Math.abs(last[0].time - note.time) < 1e-6;
      const sameColumn = Math.abs(prev.x - note.x) < 1e-6;
      const withinWindow =
        CHORD_WINDOW_SECONDS > 0 && sameColumn && note.time > prev.time && note.time - prev.time <= CHORD_WINDOW_SECONDS;
      if (sameOnset || withinWindow) {
        last.push(note);
        continue;
      }
    }
    groups.push([note]);
  }
  return groups.map(
    (group) =>
      [...group].sort(
        (a, b) =>
          (a.kind === 'attack' ? 0 : 1) - (b.kind === 'attack' ? 0 : 1) ||
          (staff === 1 ? b.pitch - a.pitch : a.pitch - b.pitch),
      )[0],
  );
};

export type MotionState = {
  i: number;
  current: Activation;
  next: Activation | undefined;
  age: number;
  landed: boolean;
  resting: boolean;
  enteringNext: boolean;
  departing: boolean;
  entryTarget: Activation;
};

/** All derived state of one instant. Single source of truth for perf/At, Trail breaks, diagnostics. */
export const stateAt = (targets: Activation[], t: number): MotionState => {
  let i = 0, lo = 0, hi = targets.length - 1;
  while (lo <= hi) {
    const mid = (lo + hi) >> 1;
    if (targets[mid].time <= t) { i = mid; lo = mid + 1; } else hi = mid - 1;
  }
  const current = targets[i], next = targets[i + 1];
  const age = t - current.time;
  const landed = age >= 0;
  const resting = !!next && (next.system !== current.system || next.time - current.time - current.duration > 0.65);
  const enteringNext = resting && t >= next.time - INTRO_SECONDS;
  const entryTarget = enteringNext ? next : current;
  const departing = !!next && landed && !resting;
  return {i, current, next, age, landed, resting, enteringNext, departing, entryTarget};
};

/**
 * Exact test: is the whole history window [t - T, t] motionless?
 *
 * Motion can only come from two places: `departing` (a flight between two notes) or an entry
 * (the INTRO drop onto the next note). Both need the note boundary at index i+1. So the window is
 * provably frozen iff no note boundary lies inside it, the current pair is a rest, and the entry
 * onto the next note has not started yet. O(log n) — no sampling, no heuristic sample points.
 */
export const isFrozenWindow = (targets: Activation[], t: number, T: number) => {
  if (t <= 0 || t < T) return false;              // truncated window: keep the geometry
  const sNow = stateAt(targets, t);
  const sBack = stateAt(targets, t - T);
  if (sNow.i !== sBack.i) return false;           // a note boundary lies inside the window
  if (!sNow.resting || !sNow.next) return false;  // departing would move the ball
  if (t >= sNow.next.time - INTRO_SECONDS) return false; // entry jump already inside the window
  return true;
};

/**
 * Interval-level discontinuity test.
 *
 * For a sample interval (t0, t1] we enumerate every event boundary that can change the轨迹:
 * each note's onset `time` and its entry start `time - INTRO_SECONDS`. At each one we probe the
 * position just before and just after. A real position jump shows up as a finite difference at ε→0;
 * continuous motion (even a very fast note change) gives ~0.
 *
 * This replaces endpoint state comparison: a state change can complete entirely between two samples.
 */
export const jumpInside = (targets: Activation[], t0: number, t1: number, eps = 1e-6) => {
  if (!(t1 > t0)) return false;
  const minT = t0 - INTRO_SECONDS;
  let lo = 0, hi = targets.length - 1, first = -1;
  while (lo <= hi) {
    const mid = (lo + hi) >> 1;
    if (targets[mid].time > minT) { first = mid; hi = mid - 1; } else lo = mid + 1;
  }
  if (first < 0) return false;
  // NOTE: the entry boundary of a note lies INTRO before its onset, so the scan must run to t1+INTRO.
  for (let k = first; k < targets.length && targets[k].time <= t1 + INTRO_SECONDS; k++) {
    const tn = targets[k].time, te = tn - INTRO_SECONDS;
    for (const tau of [te, tn]) {
      if (tau > t0 && tau <= t1) {
        const a = performanceAt(targets, tau - eps).position;
        const b = performanceAt(targets, tau + eps).position;
        const d = Math.hypot(b[0] - a[0], b[1] - a[1], b[2] - a[2]);
        if (d > 1e-3) return true;
      }
    }
  }
  return false;
};

/** v11 baseline: piecewise-linear lateral motion + independent parabolic hop. Kept for A/B diffs. */
export const arcPoint = (
  a: Activation,
  b: Activation,
  u: number,
): [number, number, number] => {
  const phase = Math.max(0, Math.min(1, u));
  const p = phase; // Constant lateral flight: no braking / rushing between contacts.
  const distance = Math.hypot(b.x - a.x, b.y - a.y) * SCORE_SCALE;
  // Every interval is one complete flight, including repeated identical positions.
  const interval = Math.max(0, b.time - a.time);
  const hopHeight = (0.27 + Math.min(0.13, distance * 0.045)) * Math.min(1, Math.max(0.18, interval / 0.22));
  return [
    (a.x + (b.x - a.x) * p) * SCORE_SCALE,
    0.097 + 4 * phase * (1 - phase) * hopHeight,
    (a.y + (b.y - a.y) * p) * SCORE_SCALE,
  ];
};

export const BASE_Y = 0.097;

const notePoint = (n: Activation): [number, number, number] => [n.x * SCORE_SCALE, BASE_Y, n.y * SCORE_SCALE];

const hopHeightFor = (a: Activation, b: Activation) => {
  const distance = Math.hypot(b.x - a.x, b.y - a.y) * SCORE_SCALE;
  const interval = Math.max(0, b.time - a.time);
  const base = 0.27 + Math.min(0.13, distance * 0.045);
  return base * Math.min(1, Math.max(0.18, interval / 0.22));
};

/**
 * Parabola (v11 shape): non-zero slope at both ends is what reads as a bounce.
 * The quartic 16h·u²(1−u)² flattened the take-off and landing, which looked like floating.
 */
const arcHeight = (h: number, u: number) => 4 * h * u * (1 - u);

/**
 * Shared-node tangent clamp. λ = Infinity keeps the original construction.
 * Because this is the single function that produces node k's tangent, both adjacent segments
 * automatically use the same clamped value — C1 is preserved by construction.
 * Limit is dimensionless: |v_k| <= λ · min(chord/D) over the neighbouring segments.
 */
const TANGENT_LAMBDA = Infinity; // A/B experiment: 1.5 = clamped variant

/** Central-difference tangent (world units / second), one-sided at the ends. */
const tangentAt = (targets: Activation[], k: number): [number, number, number] => {
  const left = targets[Math.max(0, k - 1)];
  const right = targets[Math.min(targets.length - 1, k + 1)];
  const dt = right.time - left.time;
  if (!(dt > 1e-9)) return [0, 0, 0];
  const a = notePoint(left), b = notePoint(right);
  const v: [number, number, number] = [(b[0] - a[0]) / dt, (b[1] - a[1]) / dt, (b[2] - a[2]) / dt];
  if (!isFinite(TANGENT_LAMBDA)) return v;
  const cand: number[] = [];
  if (k > 0) {
    const p0 = notePoint(targets[k - 1]), p1 = notePoint(targets[k]);
    const ch = Math.hypot(p1[0] - p0[0], p1[2] - p0[2]);
    const d = targets[k].time - targets[k - 1].time;
    if (ch > 1e-9 && d > 1e-9) cand.push(ch / d);
  }
  if (k + 1 < targets.length) {
    const p0 = notePoint(targets[k]), p1 = notePoint(targets[k + 1]);
    const ch = Math.hypot(p1[0] - p0[0], p1[2] - p0[2]);
    const d = targets[k + 1].time - targets[k].time;
    if (ch > 1e-9 && d > 1e-9) cand.push(ch / d);
  }
  if (!cand.length) return v;
  const lim = TANGENT_LAMBDA * Math.min(...cand);
  const nv = Math.hypot(v[0], v[1], v[2]);
  if (!(nv > lim)) return v;
  return [v[0] * lim / nv, v[1] * lim / nv, v[2] * lim / nv];
};

/**
 * v12: cubic Hermite from note i to note i+1 with shared endpoint tangents (C1 in time),
 * plus an arc height whose endpoint derivatives are zero.
 */
export const flightPoint = (
  targets: Activation[],
  i: number,
  u: number,
): [number, number, number] => {
  const a = targets[i], b = targets[i + 1];
  const P0 = notePoint(a), P1 = notePoint(b);
  const D = Math.max(1e-6, b.time - a.time);
  const t0 = tangentAt(targets, i), t1 = tangentAt(targets, i + 1);
  const M0: [number, number, number] = [t0[0] * D, t0[1] * D, t0[2] * D];
  const M1: [number, number, number] = [t1[0] * D, t1[1] * D, t1[2] * D];
  const ph = Math.max(0, Math.min(1, u));
  const ph2 = ph * ph, ph3 = ph2 * ph;
  const h00 = 2 * ph3 - 3 * ph2 + 1;
  const h10 = ph3 - 2 * ph2 + ph;
  const h01 = -2 * ph3 + 3 * ph2;
  const h11 = ph3 - ph2;
  const x = h00 * P0[0] + h10 * M0[0] + h01 * P1[0] + h11 * M1[0];
  const y = (h00 + h01) * BASE_Y + h10 * M0[1] + h11 * M1[1] + arcHeight(hopHeightFor(a, b), ph);
  const z = h00 * P0[2] + h10 * M0[2] + h01 * P1[2] + h11 * M1[2];
  return [x, y, z];
};

export type ArcMode = 'v11' | 'v12';
let ARC_MODE: ArcMode = 'v12';
export const setArcMode = (m: ArcMode) => { ARC_MODE = m; };
export const getArcMode = () => ARC_MODE;

export const performanceAt = (targets: Activation[], t: number) => {
  // Binary search: deterministic for any frame, no dependence on render order.
  const st = stateAt(targets, t);
  const {i, current, next, age, landed, resting, enteringNext, entryTarget, departing} = st;
  const entryPhase = Math.max(0, Math.min(1, (t - entryTarget.time + INTRO_SECONDS) / INTRO_SECONDS));
  const u = departing ? Math.max(0, Math.min(1, age / (next!.time - current.time))) : 1;
  const position: [number, number, number] = departing
    ? (ARC_MODE === 'v12' ? flightPoint(targets, i, u) : arcPoint(current, next!, u))
    : arcPoint(entryTarget, entryTarget, 1);
  let opacity = 1;
  if (!landed || enteringNext) {
    opacity = Math.min(1, entryPhase * 2.5);
    position[1] = .097 + .18 * (1 - entryPhase * entryPhase);
  } else if (resting || !next) {
    opacity = Math.max(0, Math.min(1, (current.time + current.duration + .18 - t) / .18));
  }
  const pulse = landed && !enteringNext ? Math.exp(-Math.max(0, age) / .1) : 0;
  const from = departing ? current : targets[Math.max(0, i - 1)];
  const to = departing ? next! : current;
  const trailOpacity = departing ? .7 : (from.system === to.system && i > 0 ? .5 * Math.max(0, 1 - age / .9) : 0);
  return {position, pulse, landed, opacity, from, to, u, trailOpacity, departing};
};
