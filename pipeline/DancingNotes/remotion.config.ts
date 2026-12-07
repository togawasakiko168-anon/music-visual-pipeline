/**
 * Remotion 构建期强校验（D 组 D4）。
 *
 * 直接 `npx remotion render` 也会加载本配置；只要 render-data.json 与
 * render-manifest.json 不匹配（被篡改、缺失、门禁未通过），构建阶段直接抛错，
 * 不进入打包/渲染。
 *
 * 这里重算 SHA-256，不信任 manifest 里的标签。
 */
import {createHash} from 'node:crypto';
import {readFileSync} from 'node:fs';
import path from 'node:path';

const root = process.cwd();
const dataPath = path.join(root, 'src', 'render-data.json');
const manifestPath = path.join(root, 'src', 'render-manifest.json');

const verify = (): void => {
  let data: Buffer;
  let manifest: any;
  try {
    data = readFileSync(dataPath);
  } catch {
    throw new Error(
      '[render-gate] src/render-data.json 缺失：请先运行 scripts/render_final.py 通过门禁生成',
    );
  }
  try {
    manifest = JSON.parse(readFileSync(manifestPath, 'utf8'));
  } catch {
    throw new Error('[render-gate] src/render-manifest.json 缺失或不可解析');
  }
  const actual = createHash('sha256').update(data).digest('hex');
  if (manifest?.gate !== 'passed') {
    throw new Error(`[render-gate] manifest.gate=${manifest?.gate}`);
  }
  if (manifest?.output?.dataSha256 !== actual) {
    throw new Error(
      `[render-gate] render-data SHA-256 不符：${actual} != ${manifest?.output?.dataSha256}`,
    );
  }
  if (!manifest?.inputs?.eventsSha256 || !manifest?.inputs?.audioSha256) {
    throw new Error('[render-gate] manifest 缺少输入 SHA');
  }
};

verify();
