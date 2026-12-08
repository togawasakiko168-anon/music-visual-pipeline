# 阶段 A 现状调查与基线冻结（审计报告）

日期：2026-12-08　执行：DeepSeek　裁决：**PASS（调查范围）**

> 本阶段只读调查，未修改任何代码、未 commit、未 push。

## 1. 本阶段目标

查明当前单曲化入口的真实结构：哪些路径写死、哪些资产专属 1251、哪些模块通用、哪些数据会被覆盖、哪些验证只验结构不验来源、正式入口完整调用链。

## 2. 调查发现

### 2.1 事实（有文件/行号支持）

**上游两个脚本**

- `pipeline/DancingNotes/scripts/read-music.py`（77 行）
  - 位置参数：`mxl`、`midi`、`output`（第 4-6 行），三者**均由调用方指定**，这一点本身不单曲化。
  - 写死的是输出文件名：`identified.musicxml`（第 37 行）、`music-analysis.json`（第 76 行，`OUT/` 下）。
  - MIDI 直接从命令行给的路径解析（第 38 行 `midi.read_bytes()`），tempo map 取自 MIDI 自身（第 52、65-71 行），事件时间由 `sec(tick)` 依 tempo map 换算。**它不校验 MIDI 与 MXL 是否同一演奏**，也不记录输入文件的 SHA-256。
  - 只接受单 part 的 MXL（第 12 行 assert）；注释明确"不做 onset 匹配、不截断时间"（第 1 行）。

- `pipeline/DancingNotes/scripts/_build_voicealign.py`（387 行）
  - 写死输入：`ROOT/output/analysis/music-analysis.json`（第 60 行）、`ROOT/output/geometry_line.json`（第 61 行）；第 381 行还读 `ROOT/src/score-data.json` 仅用于打印新旧差异。
  - correspondence 资产里的来源哈希也只覆盖这两份写死文件（第 318-319 行），**不含 MIDI/WAV 身份**。
  - 命令行参数：`--duration` 默认 120.45（第 22 行，写死的 1251 时长）、`--title`/`--composer` 默认 1251 信息（第 23-24 行）、`--out`、`--correspondence-out`。
  - `--time-scale`/`--time-offset` 非 1.0/0.0 会直接拒绝（第 44-45 行），注释要求"保留 MIDI 演奏时间，由 calibrate_mapc.py 唯一映射到 WAV"。
  - 输出：`--out` 事件 JSON、同目录 `unmatched-notes.json`（第 373 行）、correspondence JSON（第 342 行）；相机关键帧在这里生成，0.5s 间隔（第 289-300 行），`CAMERA_TAIL_HOLD=True`。

**调用方**

- `_build_voicealign.py`：唯一代码调用方是 `scripts/_run_build_final.py`（UTF-8 包装器，第 7 行）；另在 `skills/dancing-notes-gpu/SKILL.md` 第 2 步、README 示例中以 shell 命令形式出现。
- `read-music.py`：仓库内**无 Python 调用方**，只有 `examples/make_mxl.py`、`examples/README.md`、`README.md`、`skills/.../SKILL.md` 的文档/命令引用。即入口靠人按文档调用。
- 下游消费：`prepare_render_data.py --events/--mapc/--audio` → `src/render-data.json` + `src/render-manifest.json`；`render_final.py` 再调 Remotion + mux + ffprobe；`verify_render_bundle.py` 校验哈希/阈值/evidence。

**下游写死路径**

- `render_final.py`：`DATA/MANIFEST = PIPE/src/render-data.json / render-manifest.json`（本次接手时已核实）。
- `prepare_render_data.py`：输出到 `PIPE/src/`，manifest 记录 events/audio/analysis/geometry 哈希与 `syncMode`（本次己方改动）。
- Remotion 通过 `staticFile()`/import 读 `src/render-data.json`，`MusicScoreVisualizer.tsx:594-598` 用 `<Audio>` 且只接受相对 `public/` 路径（本轮已用 `--web-audio` 规避）。

**当前可覆盖/易混用点（事实）**

- `music-analysis.json` 被 `read-music.py` 直接覆盖写；没有任何地方在生成时校验它与哪份 MIDI 对应。
- `score-data.voicealign.json` 是候选文件；SKILL.md 第 170 行要求**人工** `Copy-Item` 覆盖 `src/score-data.json`——这是人工步骤，最容易把曲目数据混到一起。
- `src/render-data.json` / `render-manifest.json` 是 CI 桩文件（`verify_render_bundle.py` 靠它们做结构回归）；真实渲染会覆盖它们，二者共用同一路径。
- `docs/score-midi-correspondence-root-cause.md:24` 明确写过"新曲遇到无法消歧时，应让门禁拒绝并列出未匹配项，不能静默猜配"。

### 2.2 推断（有间接证据，未直接验证）

- 1251 事件表（`music-analysis.json` 的 `midi.events`）的 `time` 与用户后来提供的 `.mid` 不是同一条时间轴（首差 0.45s、末差 1.37s、音数均 1332），说明该 analysis 是用**另一份** MIDI（或另一条导出路径）生成的；`read-music.py` 本身只按 tempo map 换算，未发现运算错误。
- `run3-mapc` 的 `a=0.9981754644, b=-0.4632952145` 由 `calibrate_mapc.py` 用录音 onset 对 `performanceSec` 拟合得出；若喂入的 MIDI 与 WAV 异源，该拟合会把异源偏差吸收进参数——这正是"参数能拟合、但物理上说不通"的来源。

### 2.3 假设（待验证）

- 用户的 1251 WAV 确实由那首 MIDI 的"神经网络渲染后导出的 MIDI"导出（用户陈述，尚未有导出记录佐证）；若成立，配合 `/midi_wav_check` 的 1:1 结果，可用恒等映射。
- `geometry_line.json` 与 `score-data.json` 由 DmP 上游生成（仓库内 `legacy/_build_line.py` 会写 `src/score-data.json`，但正式生成链不在本仓库）。

### 2.4 未知

- 1251 原始素材之间的真实来源关系（无导出日志/MIDI 哈希）。
- `output/geometry_line.json`、`src/score-data.json` 的正式生成命令与版本（本仓库只含 legacy 版本）。
- 历史上每次 `prepare_render_data.py` 实际用的 `--events/--audio` 组合（未留调用日志）。

## 3. 固定路径清单

| 位置 | 路径 | 性质 |
|---|---|---|
| read-music.py | `<OUT>/identified.musicxml`、`<OUT>/music-analysis.json` | 输出名写死 |
| _build_voicealign.py | `output/analysis/music-analysis.json`、`output/geometry_line.json`、`src/score-data.json` | 输入写死 |
| _build_voicealign.py | `unmatched-notes.json`（与 --out 同目录） | 输出名写死 |
| render_final.py | `src/render-data.json`、`src/render-manifest.json` | 数据/清单位置写死 |
| prepare_render_data.py | 输出到 `src/` | 位置写死 |
| SKILL.md | `Copy-Item src/score-data.voicealign.json src/score-data.json` | 人工步骤 |

## 4. 数据生成与消费关系

```
MXL ─┐
     ├─ read-music.py ─► output/analysis/music-analysis.json ─┐
MIDI ┘                                                     ├─ _build_voicealign.py ─► score-data.voicealign.json（候选）
engrave.mjs ─► engraved_line/page-*.svg ─► note-geometry.mjs ─► output/geometry_line.json ─┘
                                                                        │
        score-data.json（人工 Copy-Item 后成为正式数据）─► MusicScoreVisualizer.tsx
                                                                        │
events JSON + mapC + WAV ─► prepare_render_data.py ─► src/render-data.json + manifest
                                                                        │
                          render_final.py ─► Remotion（--muted）─► mux(ffmpeg) ─► ffprobe
                                                                        │
                             verify_render_bundle.py（哈希/阈值/evidence）◄┘
```

## 5. 参数化影响面

- 改 `read-music.py` 输出路径：影响 `_build_voicealign.py` 的默认输入、SKILL/README 命令、CI 回归脚本（若引用 analysis 路径）。
- 改 `_build_voicealign.py` 输入/输出：影响 `_run_build_final.py`、`prepare_render_data.py --events`、correspondence 校验脚本 `verify_score_midi_correspondence.py`。
- 改 `render_final.py` 数据位置：影响 Remotion 的 `render-data.json` 导入路径、`renderContract.ts` 的哈希校验、`verify_render_bundle.py` 的 `--data/--manifest` 参数（已有）。
- 任何改动都必须先跑 `node scripts/regression.test.mjs` 与 `npm run lint`（CI 现有范围）。

## 6. 风险

1. **来源不可追溯**：analysis 与 MIDI 之间无哈希绑定，重跑 `read-music.py` 会静默替换。
2. **人工复制步骤**：`score-data.voicealign.json → score-data.json` 无门禁，易混曲。
3. **CI 桩与真实数据同路径**：`src/render-data.json` 被 CI 与真实渲染共用。
4. **默认值单曲化**：`--duration 120.45`、标题/作曲默认值会悄悄把新曲当成 1251。
5. **拟合可吸收错误**：`calibrate_mapc.py` 在没有同源证据时会"修好"表面数字。

## 7. 阶段裁决

**PASS（仅限阶段 A 调查范围）**：两个脚本的全部路径、调用方、下游消费者与覆盖行为均已查明；三处未知（1251 素材来源、geometry/score 正式生成链、历史调用参数）已如实标注。

**下一步（等待审查）**：阶段 B 只改 `read-music.py` 与 `_build_voicealign.py` 的输入/输出参数，不改算法、不碰 1251 产物；方案先行，不实施。
