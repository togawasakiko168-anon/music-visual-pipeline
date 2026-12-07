// renderContract.ts 的运行时断言测试（D 组）。
// 与 timeAxis.test.mjs 同法：用 typescript 在内存里转译，直接 node 运行。
import {test} from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import {fileURLToPath} from 'node:url';
import ts from 'typescript';

const source = fs.readFileSync(
  fileURLToPath(new URL('../src/renderContract.ts', import.meta.url)), 'utf8');
const compiled = ts.transpileModule(source, {
  compilerOptions: {module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022},
}).outputText;
const mod = {exports: {}};
new Function('exports', 'module', compiled)(mod.exports, mod);
const {assertRenderable, RenderContractError} = mod.exports;

const baseDoc = () => ({
  schemaVersion: 'p2-v1.3',
  fps: 60,
  introFrames: 5,
  audio: {durationSec: 10.0},
  provenance: {eventsSha256: 'a'.repeat(64), eventCount: 2},
  events: [
    {eventId: 'e0', performanceSec: 1.0, audioSec: 1.05},
    {eventId: 'e1', performanceSec: 2.0, audioSec: 2.05},
  ],
  camera: [{performanceSec: 1.5, audioSec: 1.55}],
  mapC: {
    type: 'affine',
    segments: [{p0: 0, a: 1, b: 0.05}],
    comparability: 'verified',
    mapConfidence: {value: 0.9, source: 'fixture', calibratorVersion: 'calib-1.0.0'},
    evidence: {
      evidenceVersion: '1.1',
      inputs: {audioSha256: 'a'.repeat(64), eventsSha256: 'a'.repeat(64), eventCount: 2},
      thresholds: {
        coverageMin: 0.9,
        minAnchors: 200,
        residualP95MaxSec: 0.03,
        validationResidualP95MaxSec: 0.03,
        slopeAcceptedRange: [0.95, 1.05],
        maxSegments: 8,
      },
      splitIds: {fit: ['e0'], valA: ['e1'], valB: []},
    },
  },
});

const manifest = () => ({
  gate: 'passed',
  schemaVersion: 'p2-v1.3',
  inputs: {eventsSha256: 'a'.repeat(64), audioSha256: 'a'.repeat(64), eventCount: 2},
  output: {dataSha256: '0'.repeat(64)},
});

const codeOf = (fn) => {
  try {
    fn();
    return null;
  } catch (error) {
    return error.code;
  }
};

test('合法 verified 数据通过（含 manifest）', () => {
  assertRenderable(baseDoc(), manifest());
});

test('旧 schema 拒绝', () => {
  const doc = baseDoc();
  delete doc.schemaVersion;
  assert.equal(codeOf(() => assertRenderable(doc)), 'LEGACY_SCHEMA');
});

test('legacy-unverified 拒绝', () => {
  const doc = baseDoc();
  doc.mapC.comparability = 'legacy-unverified';
  assert.equal(codeOf(() => assertRenderable(doc)), 'UNVERIFIED_CALIBRATION');
});

test('audioSec 被篡改拒绝', () => {
  const doc = baseDoc();
  doc.events[0].audioSec = 1.5;
  assert.equal(codeOf(() => assertRenderable(doc, manifest())), 'AUDIO_SEC_INCONSISTENT');
});

test('performanceSec 冒充 audioSec 拒绝', () => {
  const doc = baseDoc();
  doc.events.forEach((event) => { event.audioSec = event.performanceSec; });
  assert.equal(codeOf(() => assertRenderable(doc, manifest())), 'AUDIO_SEC_INCONSISTENT');
});

test('splitIds 交集拒绝', () => {
  const doc = baseDoc();
  doc.mapC.evidence.splitIds = {fit: ['e0'], valA: ['e0'], valB: ['e1']};
  assert.equal(codeOf(() => assertRenderable(doc)), 'EVIDENCE_INVALID');
});

test('阈值与冻结值不符拒绝', () => {
  const doc = baseDoc();
  doc.mapC.evidence.thresholds.residualP95MaxSec = 0.06;
  assert.equal(codeOf(() => assertRenderable(doc)), 'EVIDENCE_INVALID');
});

test('manifest 输入哈希不符拒绝', () => {
  const doc = baseDoc();
  const bad = manifest();
  bad.inputs.eventsSha256 = 'b'.repeat(64);
  assert.equal(codeOf(() => assertRenderable(doc, bad)), 'INPUT_IDENTITY_MISMATCH');
});

test('manifest 未通过门禁拒绝', () => {
  const doc = baseDoc();
  const bad = manifest();
  bad.gate = 'failed';
  assert.equal(codeOf(() => assertRenderable(doc, bad)), 'GATE_NOT_PASSED');
});

test('piecewise p0 非递增拒绝', () => {
  const doc = baseDoc();
  doc.mapC.type = 'piecewise-affine';
  doc.mapC.segments = [{p0: 0, a: 1, b: 0.05}, {p0: 5, a: 1, b: 0.05}, {p0: 4, a: 1, b: 0.05}];
  assert.equal(codeOf(() => assertRenderable(doc)), 'EVIDENCE_INVALID');
});

test('piecewise 节点不连续拒绝', () => {
  const doc = baseDoc();
  doc.mapC.type = 'piecewise-affine';
  doc.mapC.segments = [{p0: 0, a: 1, b: 0.05}, {p0: 5, a: 1, b: 0.06}];
  assert.equal(codeOf(() => assertRenderable(doc)), 'EVIDENCE_INVALID');
});

test('manifest 缺少 dataSha256 拒绝', () => {
  const doc = baseDoc();
  const bad = manifest();
  delete bad.output;
  assert.equal(codeOf(() => assertRenderable(doc, bad)), 'EVIDENCE_INVALID');
});

test('manifest 缺省拒绝', () => {
  assert.equal(codeOf(() => assertRenderable(baseDoc(), undefined)), 'GATE_NOT_PASSED');
});

test('splitIds 组内重复拒绝', () => {
  const doc = baseDoc();
  doc.mapC.evidence.splitIds = {fit: ['e0', 'e0'], valA: ['e1'], valB: []};
  assert.equal(codeOf(() => assertRenderable(doc, manifest())), 'EVIDENCE_INVALID');
});

test('audioSec 超出音频范围拒绝', () => {
  const doc = baseDoc();
  doc.events[0].audioSec = 11.0;
  assert.equal(codeOf(() => assertRenderable(doc, manifest())), 'AUDIO_SEC_INCONSISTENT');
});

test('分段数超过 maxSegments 拒绝', () => {
  const doc = baseDoc();
  doc.mapC.type = 'piecewise-affine';
  doc.mapC.segments = Array.from({length: 9}, (_, i) => ({p0: i, a: 1, b: 0.05}));
  assert.equal(codeOf(() => assertRenderable(doc, manifest())), 'EVIDENCE_INVALID');
});

test('inputs SHA 非 64-hex 拒绝', () => {
  const doc = baseDoc();
  doc.mapC.evidence.inputs.eventsSha256 = 'not-a-hash';
  assert.equal(codeOf(() => assertRenderable(doc, manifest())), 'EVIDENCE_INVALID');
});

test('eventCount 非正整数拒绝', () => {
  const doc = baseDoc();
  doc.mapC.evidence.inputs.eventCount = 2.5;
  assert.equal(codeOf(() => assertRenderable(doc, manifest())), 'EVIDENCE_INVALID');
});

test('eventCount 与实际事件数不符拒绝', () => {
  const doc = baseDoc();
  doc.mapC.evidence.inputs.eventCount = 3;
  doc.provenance.eventCount = 3;
  const bad = manifest();
  bad.inputs.eventCount = 3;
  assert.equal(codeOf(() => assertRenderable(doc, bad)), 'INPUT_IDENTITY_MISMATCH');
});

test('fps=0 拒绝', () => {
  const doc = baseDoc();
  doc.fps = 0;
  assert.equal(codeOf(() => assertRenderable(doc, manifest())), 'INPUT_INVALID');
});

test('introFrames=-1 拒绝', () => {
  const doc = baseDoc();
  doc.introFrames = -1;
  assert.equal(codeOf(() => assertRenderable(doc, manifest())), 'INPUT_INVALID');
});

test('introFrames=0 允许', () => {
  const doc = baseDoc();
  doc.introFrames = 0;
  assertRenderable(doc, manifest());
});
