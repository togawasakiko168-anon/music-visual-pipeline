/**
 * 正式渲染数据入口（D 组）。
 *
 * - 只 import 由 prepare_render_data.py 生成的 render-data.json；
 * - 模块加载即执行运行时契约断言；
 * - 把规范字段适配成现有渲染组件消费的 ScoreData（time 统一为 audioSec）。
 *
 * 没有生成文件 / 证据不完整 / 哈希不符时，这里会抛错，渲染不会产出。
 */
import rawData from './render-data.json';
import manifest from './render-manifest.json';
import {assertRenderable} from './renderContract';
import type {ScoreData} from './types';
import type {Activation} from './performance';

assertRenderable(rawData as any, manifest as any);
const source = rawData as any;

const events: Activation[] = (source.events ?? []).map((event: any) => ({
  time: event.audioSec,
  x: event.geometry?.x ?? 0,
  y: event.geometry?.y ?? 0,
  staff: event.staff ?? 0,
  voice: event.voice != null ? String(event.voice) : '1',
  pitch: event.pitch,
  velocity: event.velocity,
  duration: event.durationAudioSec ?? 0,
  scoreId: event.scoreId,
  kind: event.kind ?? 'attack',
  system: event.system ?? 0,
  eventId: event.eventId,
}));

export const renderData = rawData;

export const scoreData: ScoreData = {
  title: source.score?.title ?? '',
  subtitle: source.score?.subtitle ?? '',
  composer: source.score?.composer ?? '',
  svgPath: source.score?.svgPath ?? '',
  audioPath: source.audio.webPath ?? source.audio.path,
  width: source.score?.width ?? 0,
  height: source.score?.height ?? 0,
  musicDuration: source.audio.durationSec,
  events,
  activations: events,
  camera: (source.camera ?? []).map((point: any) => ({
    time: point.audioSec,
    x: point.x,
    y: point.y,
  })),
  paperTail: source.score?.paperTail ?? 0,
};
