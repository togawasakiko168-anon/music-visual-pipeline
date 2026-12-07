import {test} from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import {fileURLToPath} from 'node:url';
import ts from 'typescript';

// Pure-math regression tests for the motion core. No build step, no bundle, no WebGL:
// performance.ts is transpiled in-memory and its config import is stubbed with the real
// settings.json values, so the tested numbers are the numbers the renderer uses.
const settings = JSON.parse(
  fs.readFileSync(fileURLToPath(new URL('../src/settings.json', import.meta.url)), 'utf8'),
);
const config = {
  FPS: settings.render.fps,
  INTRO_FRAMES: settings.render.introFrames,
  ENTRY_SECONDS: settings.style.entrySeconds,
  SCORE_SCALE: settings.render.scoreScale,
};

const motion = {exports: {}};
const compiled = ts.transpileModule(
  fs.readFileSync(fileURLToPath(new URL('../src/performance.ts', import.meta.url)), 'utf8'),
  {compilerOptions: {module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022}},
).outputText;
new Function('require', 'exports', compiled)(() => config, motion.exports);
const {stateAt, jumpInside, isFrozenWindow, performanceAt} = motion.exports;

const INTRO = config.ENTRY_SECONDS; // 入场动画时长（秒），不再由 INTRO_FRAMES/FPS 派生
const S = config.SCORE_SCALE;

const note = (over = {}) => ({
  eventId: 'e0', time: 0, x: 100, y: 100, staff: 1, voice: '1',
  pitch: 60, velocity: 80, duration: 0.4, scoreId: 'head', kind: 'attack',
  system: 0, ...over,
});

// ---------------------------------------------------------------------------
// stateAt: one instant of derived state, shared by Performer / Trail / diagnostics
// ---------------------------------------------------------------------------

test('stateAt: at a note onset the state is landed, age zero, and the pair is departing', () => {
  const a = note({time: 0, scoreId: 'a'});
  const b = note({time: 1, scoreId: 'b', x: 300});
  const s = stateAt([a, b], 0);
  assert.equal(s.i, 0);
  assert.equal(s.current.eventId, 'e0');
  assert.equal(s.next.time, 1);
  assert.equal(s.age, 0);
  assert.equal(s.landed, true);
  assert.equal(s.resting, false); // gap 0.6 s <= 0.65 s -> still one continuous flight
  assert.equal(s.departing, true); // landed + a next note + not resting
  assert.equal(s.entryTarget.time, 0);
});

test('stateAt: the last note of the piece is landed but never departing', () => {
  const a = note({time: 0, scoreId: 'a'});
  const b = note({time: 1, scoreId: 'b'});
  const s = stateAt([a, b], 1);
  assert.equal(s.i, 1);
  assert.equal(s.landed, true);
  assert.equal(s.next, undefined);
  assert.equal(s.departing, false);
});

test('stateAt: a gap longer than 0.65 s is a rest, and the entry leads in by INTRO', () => {
  const a = note({time: 0, scoreId: 'a'});
  const b = note({time: 2, scoreId: 'b', x: 300});

  const rest = stateAt([a, b], 1.2);
  assert.equal(rest.i, 0);
  assert.equal(rest.resting, true); // 2.0 - 0.0 - 0.4 = 1.6 s > 0.65 s
  assert.equal(rest.departing, false);
  assert.equal(rest.enteringNext, false);
  assert.equal(rest.entryTarget.eventId, 'e0');

  const leadIn = stateAt([a, b], 2 - INTRO + 1e-6);
  assert.equal(leadIn.enteringNext, true);
  assert.equal(leadIn.entryTarget.time, 2); // the ball leaves early, aimed at the next note

  assert.equal(stateAt([a, b], 2 - INTRO - 1e-6).enteringNext, false);
});

test('stateAt: a system change forces a rest even when the notes are close together', () => {
  const a = note({time: 0, scoreId: 'a', system: 0, duration: 0.4});
  const b = note({time: 0.5, scoreId: 'b', system: 1});
  const s = stateAt([a, b], 0.45);
  assert.equal(s.resting, true); // 0.5 - 0.0 - 0.4 = 0.1 s, but next.system !== current.system
  assert.equal(s.departing, false);
});

test('stateAt: before the first note the ball has not landed', () => {
  const s = stateAt([note({time: 0.5})], 0.1);
  assert.equal(s.i, 0);
  assert.equal(s.landed, false);
  assert.equal(s.departing, false);
});

// ---------------------------------------------------------------------------
// isFrozenWindow: can the whole history window [t-T, t] be proven motionless?
// ---------------------------------------------------------------------------

test('isFrozenWindow: a rest with no boundary and no entry inside the window is frozen', () => {
  const targets = [note({time: 0, scoreId: 'a'}), note({time: 2, scoreId: 'b', x: 300})];
  assert.equal(isFrozenWindow(targets, 1.5, 0.5), true);
});

test('isFrozenWindow: an entry that has already started is not frozen', () => {
  const targets = [note({time: 0, scoreId: 'a'}), note({time: 2, scoreId: 'b', x: 300})];
  assert.equal(isFrozenWindow(targets, 2 - INTRO + 1e-6, 0.5), false);
});

test('isFrozenWindow: a note boundary inside the window is not frozen', () => {
  const targets = [
    note({time: 0, scoreId: 'a'}),
    note({time: 0.8, scoreId: 'b'}),
    note({time: 2, scoreId: 'c'}),
  ];
  assert.equal(isFrozenWindow(targets, 1.2, 0.2), true); // same note index at both ends
  assert.equal(isFrozenWindow(targets, 1.2, 1.0), false); // 0.2 s..1.2 s spans note b at 0.8 s
});

test('isFrozenWindow: a departing pair is never frozen, and truncated windows keep the geometry', () => {
  const targets = [note({time: 0, scoreId: 'a'}), note({time: 1, scoreId: 'b'})];
  assert.equal(isFrozenWindow(targets, 0.9, 0.2), false); // departing, not resting
  assert.equal(isFrozenWindow(targets, 0.3, 0.5), false); // t < T: no history yet
  assert.equal(isFrozenWindow(targets, 0, 0.5), false);
});

// ---------------------------------------------------------------------------
// jumpInside: interval-level discontinuity, independent of sampling density
// ---------------------------------------------------------------------------

test('jumpInside: an entry boundary inside the interval is a real position jump', () => {
  // Reproduces the documented failure mode: two notes separated by a rest + a large
  // lateral move. The ball teleports sideways at t = next.time - INTRO.
  const targets = [note({time: 0, scoreId: 'a', x: 100}), note({time: 2, scoreId: 'b', x: 300})];
  const t0 = 1.8, t1 = 1.95, te = 2 - INTRO;
  assert.ok(te > t0 && te < t1, 'entry boundary must lie inside the tested interval');

  // Both endpoints report the SAME current note: comparing endpoint state alone would miss it.
  assert.equal(stateAt(targets, t0).i, stateAt(targets, t1).i);
  assert.equal(jumpInside(targets, t0, t1), true);
});

test('jumpInside: continuous flight into the next onset does not produce a jump', () => {
  const targets = [note({time: 0, scoreId: 'a', x: 100}), note({time: 1, scoreId: 'b', x: 300})];
  // Landing at t = 1 is continuous: the flight arrives exactly at the next note position.
  assert.equal(jumpInside(targets, 0.99, 1.01), false);
  // And a window entirely inside one flight is continuous too.
  assert.equal(jumpInside(targets, 0.4, 0.6), false);
});

test('jumpInside: degenerate and boundary-touching intervals never report a jump', () => {
  const targets = [note({time: 0, scoreId: 'a'}), note({time: 1, scoreId: 'b'})];
  assert.equal(jumpInside(targets, 1, 1), false); // empty interval
  assert.equal(jumpInside(targets, 1, 0.9), false); // reversed interval
  assert.equal(jumpInside(targets, 0, 0.05), false); // starts at the onset itself
});

// ---------------------------------------------------------------------------
// determinism: the property the whole pipeline relies on
// ---------------------------------------------------------------------------

test('performanceAt is a pure function of (targets, t)', () => {
  const targets = [note({time: 0, scoreId: 'a'}), note({time: 0.7, scoreId: 'b', x: 180}), note({time: 2, scoreId: 'c', x: 300})];
  for (const t of [0, 0.35, 0.7, 1.2, 2 - INTRO / 2, 3]) {
    const a = performanceAt(targets, t);
    const b = performanceAt(targets, t);
    assert.deepEqual(a.position, b.position);
    assert.equal(a.opacity, b.opacity);
    assert.equal(a.trailOpacity, b.trailOpacity);
  }
  // Entry starts exactly INTRO before the onset, in world units scaled by SCORE_SCALE.
  const atEntry = performanceAt(targets, 2 - INTRO);
  assert.ok(Math.abs(atEntry.position[0] - 300 * S) < 1e-9);
  assert.ok(Math.abs(atEntry.position[2] - 100 * S) < 1e-9);
});
