# 第三方来源与许可

本仓库的流程、脚本与文档基于以下项目，许可原文见 [`licenses/`](licenses/)：

| 项目 | 版权 | 许可 | 原文 |
|---|---|---|---|
| [SyanChen7/dancing-notes](https://github.com/SyanChen7/dancing-notes) | © 2026 言说新事 (SyanChen7) | MIT | `licenses/LICENSE-dancing-notes.txt` |
| [Qiushuii/score-sync-guide](https://github.com/Qiushuii/score-sync-guide) | © 2026 Qiushuii | MIT | `licenses/LICENSE-score-sync-guide.txt` |
| [tofucurd/score-sync-video](https://github.com/tofucurd/score-sync-video) | © 2026 tofucurd | MIT | `licenses/LICENSE-score-sync-video.txt` |

**用到的部分**

- **DancingNotes**：三维场景、Performer、Trail 的原始实现来自其模板。
- **score-sync-guide**：DmP 侧的对齐算法、`render_frames.py` 的 CDP 截图思路；其 `template/align/vendor_ssv/` 目录代码 © 2026 tofucurd（MIT）。
- **score-sync-video**：单行谱带渲染与封面生成的工程化做法。

## 运行期依赖（未 vendored 进本仓库）

| 依赖 | 许可 | 备注 |
|---|---|---|
| Verovio | LGPL-3.0 | MusicXML → SVG 制谱。动态链接调用，未修改源码；如静态分发需附 LGPL 全文 |
| Remotion / @remotion/three | Remotion License | 个人与 ≤3 人团队可免费使用（含商用），见[官方条款](https://www.remotion.dev/docs/license/pricing)；更大组织需 Company License |
| three.js | MIT | 三维渲染 |
| music21 / librosa / numpy / Pillow | BSD / ISC / BSD | 分析与图像处理 |

## 本项目新增

`voiceColors.ts`、`Trail`（单条三角带）、贴谱面的星芒（`mesh + plane` + `getStarTexture`）、`performance.ts`（运动状态机、`isFrozenWindow`、`jumpInside`）、`_build_voicealign.py`（逐声部加权 DP，定稿）、`scripts/regression.test.mjs`，以及全部文档。

`ribbon.html`（单行谱带页）与成片合成脚本属于上游 DmP，**未包含在本仓库**。

## 示例素材

`examples/praeludium/` 的作曲与录音为 **平山orz** 本人作品，演奏由谱面导出的 MIDI 生成，
以 **CC BY 4.0** 随本仓库分发（https://creativecommons.org/licenses/by/4.0/ ）。
再分发或公开演出时请保留署名：`Praeludium in D minore——Flos inter paginas positus — 平山orz`。

请保留上述项目的版权声明；重新分发代码时不要移除本文件。

## 代码目录的逐文件来源

`pipeline/DancingNotes/` 下的代码以 MIT 发布，其中部分文件源自上游 MIT 项目。
逐文件的来源、许可与依赖清单见 [pipeline/DancingNotes/ATTRIBUTION.md](pipeline/DancingNotes/ATTRIBUTION.md)。
