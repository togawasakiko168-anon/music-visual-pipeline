# 来源说明（Attribution）

本目录是《Praeludium in D minore——Flos inter paginas positus》成片实际使用的渲染工程。
代码以 MIT 发布（见仓库根目录 `LICENSE`），但其中部分文件源自上游 MIT 项目，说明如下。

## 逐文件来源

| 路径 | 来源 | 许可 |
|---|---|---|
| `src/MusicScoreVisualizer.tsx` | **本项目原创**（场景结构早期受 DancingNotes 模板启发，后经大量重写：尾迹三角带、断点检测、星芒、Bloom/DOF、相机驱动均为本项目实现） | MIT |
| `src/performance.ts` | **本项目原创**（演奏状态机、Hermite 轨迹、抛物线弧高、`jumpInside` 断点检测、落点分组） | MIT |
| `src/camera.ts`、`src/config.ts`、`src/voiceColors.ts`、`src/types.ts`、`src/compositions.tsx`、`src/index.ts`、`src/settings.json` | **本项目原创** | MIT |
| `src/score-data.json` | **本项目数据**（由作者本人的谱面与演奏生成，不含第三方内容） | 随仓库 MIT；音乐素材 CC BY 4.0 |
| `scripts/_build_line.py` | **本项目原创** | MIT |
| `scripts/_build_line_weighted.py` | **本项目原创** | MIT |
| `scripts/_build_voicealign.py` | **本项目原创**（定稿对齐算法） | MIT |
| `scripts/read-music.py` | 沿用上游 **score-sync-guide** 的流程与脚本 | MIT |
| `scripts/engrave.mjs`、`scripts/note-geometry.mjs` | 沿用上游脚本（Verovio 排谱 / 音符头坐标提取），本项目做过参数调整。**具体隶属哪个上游未逐文件确认**——可能是 DancingNotes、score-sync-guide 或 score-sync-video 之一；三者均为 MIT，许可原文均已随仓库分发 | MIT |

## 上游项目

| 项目 | 用途 | 许可 | 许可原文 |
|---|---|---|---|
| DancingNotes（SyanChen7） | 三维舞台的结构与初始实现 | MIT | `../../licenses/LICENSE-dancing-notes.txt` |
| score-sync-guide（Qiushuii） | 乐谱同步与 `read-music.py` 流程 | MIT | `../../licenses/LICENSE-score-sync-guide.txt` |
| score-sync-video（tofucurd） | 参考用的同步视频工具链 | MIT | `../../licenses/LICENSE-score-sync-video.txt` |

三个上游项目的许可证原文随仓库分发，保留其版权声明。

> 若你对某个具体文件的上游归属有疑问，以本表为准；表中未列出的文件均为本项目原创。

## 运行时依赖

| 依赖 | 许可 | 说明 |
|---|---|---|
| Remotion / @remotion/cli / @remotion/three / @remotion/renderer | **Remotion License（非 OSI）** | 个人与 ≤3 人团队免费（含商用），更大组织需付费；本仓库不打包 Remotion，仅作为依赖声明 |
| React / react-dom | MIT | |
| three | MIT | |
| @react-three/fiber | MIT | |
| verovio（npm） | **LGPL-3.0** | `scripts/engrave.mjs` 通过 `import` 使用，本仓库不分发其二进制 |
| Verovio（Python）/ music21 / librosa / numpy / scipy / partitura / parangonar | 见各自上游 | 仅用于离线数据处理，未随仓库分发 |

完整依赖清单（含 257 个 npm 包与 52 个 Python 包的许可统计）见仓库根目录 `THIRD_PARTY_NOTICES.md`。

## 音乐素材

`examples/praeludium/` 的谱面、MIDI、录音为 **平山orz** 本人作品，以 **CC BY 4.0** 随仓库分发。
再分发或公开演出时请保留署名：`Praeludium in D minore——Flos inter paginas positus — 平山orz`。
