/**
 * CI 专用：typecheck 需要 `src/render-data.json` / `src/render-manifest.json`，
 * 但它们由 prepare_render_data.py 生成、且已加入 .gitignore，干净检出时不存在。
 *
 * 本脚本只在文件缺失时写入最小合法桩，让 `tsc --noEmit` 能检查类型；
 * 不参与渲染，也不会覆盖真实产物（存在即跳过）。
 * 桩的形状必须与 loadRenderData.ts / compositions.tsx 读取的字段一致。
 */
import {existsSync, writeFileSync} from 'node:fs';

const renderData = {
  schemaVersion: 'p2-v1.3',
  fps: 60,
  introFrames: 5,
  audio: {path: '', webPath: '', durationSec: 1, sampleRate: 48000, channels: 1, bits: 16, sha256: ''},
  score: {title: '', subtitle: '', composer: '', svgPath: '', width: 1, height: 1, paperTail: 0},
  events: [],
  activations: [],
  camera: [],
};

const renderManifest = {
  gate: 'passed',
  tool: 'ci-stub',
  version: '0.0.0',
  createdAt: '1970-01-01T00:00:00+00:00',
  schemaVersion: 'p2-v1.3',
  inputs: {eventsPath: '', eventsSha256: '', audioPath: '', audioSha256: '', eventCount: 0, cameraCount: 0},
  output: {dataPath: '', dataSha256: '', manifestVersion: 1},
};

const targets = [
  ['src/render-data.json', renderData],
  ['src/render-manifest.json', renderManifest],
];

for (const [file, value] of targets) {
  if (existsSync(file)) {
    console.log(`[ci-stub] exists, skip: ${file}`);
    continue;
  }
  writeFileSync(file, JSON.stringify(value, null, 2) + '\n', 'utf8');
  console.log(`[ci-stub] wrote: ${file}`);
}
