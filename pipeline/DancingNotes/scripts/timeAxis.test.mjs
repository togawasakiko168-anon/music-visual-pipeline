// src/timeAxis.ts 的往返与边界测试（P2 第 1 步）。
// 与 regression.test.mjs 同法：用 typescript 在内存里转译，无需构建。
import {test} from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import {fileURLToPath} from 'node:url';
import ts from 'typescript';

const source = fs.readFileSync(
  fileURLToPath(new URL('../src/timeAxis.ts', import.meta.url)), 'utf8');
const compiled = ts.transpileModule(source, {
  compilerOptions: {module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022},
}).outputText;
const mod = {exports: {}};
new Function('exports', 'module', compiled)(mod.exports, mod);
const {audioSecToFrame, frameToAudioSec, frameDurationSec} = mod.exports;

const AX_60_5 = {fps: 60, introFrames: 5};
const AX_60_0 = {fps: 60, introFrames: 0};
const AX_30_3 = {fps: 30, introFrames: 3};

// ---------------------------------------------------------------- 往返
test('round trip: 任意整数帧 → 秒 → 帧，必须原样返回（intro=5）', () => {
  for (let f = 0; f <= 8000; f += 7) {
    const sec = frameToAudioSec(f, AX_60_5);
    assert.equal(audioSecToFrame(sec, AX_60_5), f, `frame ${f}`);
  }
});

test('round trip: intro=0 时同样严格可逆', () => {
  for (let f = 0; f <= 2000; f += 3) {
    assert.equal(audioSecToFrame(frameToAudioSec(f, AX_60_0), AX_60_0), f);
  }
});

test('round trip: 30 fps / intro=3 同样成立', () => {
  for (let f = 0; f <= 4000; f += 11) {
    assert.equal(audioSecToFrame(frameToAudioSec(f, AX_30_3), AX_30_3), f);
  }
});

// ---------------------------------------------------------------- 量化误差
test('quantization: 帧→秒→帧的误差不超过半帧', () => {
  const half = 0.5 / AX_60_5.fps;
  let worst = 0;
  for (let i = 0; i <= 20000; i++) {
    const sec = -0.2 + (i / 20000) * 120.2;          // 覆盖负音频时间到 120 s
    const back = frameToAudioSec(audioSecToFrame(sec, AX_60_5), AX_60_5);
    worst = Math.max(worst, Math.abs(back - sec));
  }
  assert.ok(worst <= half + 1e-9, `worst=${worst} > half=${half}`);
});

// ---------------------------------------------------------------- 舍入规则
test('rounding: 恰好半帧向上取整', () => {
  // 0.5 帧 = 0.5/60 s，落点应进到下一帧
  const halfFrame = 0.5 / AX_60_0.fps;
  assert.equal(audioSecToFrame(halfFrame, AX_60_0), 1);
  assert.equal(audioSecToFrame(halfFrame - 1e-9, AX_60_0), 0);
});

// ---------------------------------------------------------------- 零点与 intro
test('zero: audioSec=0 对应 frame=introFrames', () => {
  assert.equal(audioSecToFrame(0, AX_60_5), 5);
  assert.equal(audioSecToFrame(0, AX_60_0), 0);
});

test('zero: frame 0 对应 audioSec = -introFrames/fps（入场前）', () => {
  const sec = frameToAudioSec(0, AX_60_5);
  assert.equal(sec, -5 / 60);
  assert.equal(audioSecToFrame(sec, AX_60_5), 0);
});

test('negative audioSec: 第一帧之前返回负帧号，且可逆', () => {
  const f = audioSecToFrame(-0.2, AX_60_5);   // -12 + 5 = -7
  assert.equal(f, -7);
  assert.equal(frameToAudioSec(f, AX_60_5), Math.round(-0.2 * 60) / 60);
});

// ---------------------------------------------------------------- 片尾边界
test('tail: 最后一个合法帧的边界（不多算、不漏算）', () => {
  const duration = 120.4839;
  const last = audioSecToFrame(duration, AX_60_5);
  // 该帧仍落在音频内
  assert.ok(frameToAudioSec(last, AX_60_5) <= duration + 1e-12,
    `last frame starts after duration: ${frameToAudioSec(last, AX_60_5)}`);
  // 再后一帧已越界
  assert.ok(frameToAudioSec(last + 1, AX_60_5) > duration,
    `frame ${last + 1} should be past the end`);
  // 不能跳帧：前一帧仍然在音频内
  assert.ok(frameToAudioSec(last - 1, AX_60_5) <= duration);
});

test('rounding: 负数半帧同样朝 +∞ 取整', () => {
  const a = {fps: 60, introFrames: 0};
  assert.equal(audioSecToFrame(-0.5 / 60, a), 0);    // -0.5 帧 → 0
  assert.equal(audioSecToFrame(-1.5 / 60, a), -1);   // -1.5 帧 → -1
  assert.equal(audioSecToFrame(-2.5 / 60, a), -2);   // -2.5 帧 → -2
});

// ---------------------------------------------------------------- 输入校验
test('rejects invalid axis', () => {
  assert.throws(() => audioSecToFrame(0, {fps: 0, introFrames: 0}), /invalid fps/);
  assert.throws(() => audioSecToFrame(0, {fps: -60, introFrames: 0}), /invalid fps/);
  assert.throws(() => audioSecToFrame(0, {fps: 60, introFrames: -1}), /invalid introFrames/);
  assert.throws(() => audioSecToFrame(0, {fps: 60, introFrames: 1.5}), /invalid introFrames/);
});

test('rejects non-finite audioSec and non-integer frame', () => {
  assert.throws(() => audioSecToFrame(NaN, AX_60_5), /invalid audioSec/);
  assert.throws(() => audioSecToFrame(Infinity, AX_60_5), /invalid audioSec/);
  assert.throws(() => frameToAudioSec(1.5, AX_60_5), /integer/);
});

// ---------------------------------------------------------------- 一致性
test('frameDurationSec matches the axis', () => {
  assert.equal(frameDurationSec(AX_60_5), 1 / 60);
  assert.equal(frameDurationSec(AX_30_3), 1 / 30);
});

// ---------------------------------------------------------------- 契约实值校对
test('contract example: performanceSec 0.045 → frame 8（fps=60, intro=5）', () => {
  assert.equal(audioSecToFrame(0.045, AX_60_5), 8);
  assert.equal(frameToAudioSec(8, AX_60_5), 3 / 60);
});
