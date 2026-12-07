/**
 * 唯一的 audioSec ⇌ renderFrame 换算（P2 v1.3 契约 §9/§10）。
 *
 * 单位与零点：
 *   audioSec     音频文件内的秒，0 = 第 0 个采样。
 *   renderFrame  输出视频的帧号，0 = 第一帧。
 *   fps          帧率（帧/秒）。
 *   introFrames  画面前置帧数；frame 0 对应 audioSec = -introFrames / fps。
 *
 * 公式（契约唯一形式）：
 *   renderFrame = floor(audioSec * fps + 0.5) + introFrames
 *   audioSec    = (renderFrame - introFrames) / fps          ← 该帧的起点时刻
 *
 * 说明：
 *   1. 舍入为「取最近帧」；平局（恰好半帧）一律朝 +∞ 方向取整，
 *      负数半帧同理（例：-2.5 帧 → -2 帧，-0.5 帧 → 0 帧）。这是既定数学规则，
 *      不是日常意义的「四舍五入」。
 *   2. 反向换算是严格逆运算：对任意整数帧 f，audioSecToFrame(frameToAudioSec(f)) === f。
 *   3. audioSec < -introFrames/fps 时返回负帧号。**负帧号只是时间轴坐标**，
 *      表示「第一帧之前」，不得直接作为渲染任务的帧号；渲染入口必须自行断言
 *      frame >= 0。本模块只做数学映射，不做钳制，也不承担渲染边界职责。
 *   4. 除本模块外，任何地方不得再写 frame 与秒的换算。
 */
export type TimeAxis = {
  fps: number;
  introFrames: number;
};

const assertAxis = (axis: TimeAxis): void => {
  if (!Number.isFinite(axis.fps) || axis.fps <= 0) {
    throw new Error(`invalid fps: ${axis.fps}`);
  }
  if (!Number.isInteger(axis.introFrames) || axis.introFrames < 0) {
    throw new Error(`invalid introFrames: ${axis.introFrames}`);
  }
};

/** audioSec → 帧号（最近帧，半帧向上） */
export const audioSecToFrame = (audioSec: number, axis: TimeAxis): number => {
  assertAxis(axis);
  if (!Number.isFinite(audioSec)) {
    throw new Error(`invalid audioSec: ${audioSec}`);
  }
  return Math.floor(audioSec * axis.fps + 0.5) + axis.introFrames;
};

/** 帧号 → 该帧起点对应的 audioSec（严格逆运算） */
export const frameToAudioSec = (frame: number, axis: TimeAxis): number => {
  assertAxis(axis);
  if (!Number.isInteger(frame)) {
    throw new Error(`frame must be an integer: ${frame}`);
  }
  return (frame - axis.introFrames) / axis.fps;
};

/** 一帧的时长（秒） */
export const frameDurationSec = (axis: TimeAxis): number => {
  assertAxis(axis);
  return 1 / axis.fps;
};
