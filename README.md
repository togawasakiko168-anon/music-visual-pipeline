# DancingNotes · 3D Music Score Stage Engine

![tests](https://github.com/togawasakiko168-anon/music-visual-pipeline/actions/workflows/ci.yml/badge.svg)

**三维音乐谱面舞台引擎**，基于 Remotion + Three.js，附带一首完整样例曲（可复现为三维母版）。

DancingNotes 将 **MusicXML 乐谱、MIDI 演奏与录音**转化为一座倾斜的三维谱面舞台：发光音符球沿真实符头位置跳跃，身后拖出连续的丝带尾迹。样例输出为 1920×1080 / 60fps。

DancingNotes is a 3D music score stage engine built with Remotion and Three.js, accompanied by a complete sample performance. It transforms MusicXML scores, MIDI performances, and audio recordings into a rendered 3D stage, where glowing notes move along their engraved positions and leave flowing light trails. The rendering pipeline combines score engraving, note-to-performance alignment, and deterministic frame-by-frame rendering. The repository includes the stage engine and the materials needed to reproduce its sample performance. Start with the quick-start guide below to install the dependencies and render the project on Windows. DancingNotes is a personal technical artwork and rendering project, rather than a one-click, general-purpose score-to-video application.

![三维音符舞台](docs/demo.gif)

![cover](docs/cover.jpg)

> 仓库内代码与文档采用 MIT 许可；`examples/praeludium/` 中的谱面、MIDI 与录音为作者本人作品，采用 **CC BY 4.0** 许可。

## 效果

- **三维谱面舞台**：倾斜的谱面上，发光音符球沿真实符头位置跳跃，伴随连续丝带尾迹与落点涟漪。
- **声部配色**：金色与蓝色为主，按音区分为四档。
- **成片规格**：1920×1080 / 60fps / H.264 + AAC，时长 120.45 s。

## 怎么用

根据你的目的，选择下面一种方式。

### A. 只想看片：无需安装

打开 [**Release v1.1.0**](https://github.com/togawasakiko168-anon/music-visual-pipeline/releases/tag/v1.1.0)，下载 `Praeludium_v1.1_1080p60.mp4`，即可播放。

### B. 想自己渲染：需要 Node.js 22

1. 在本页右上方选择 **Code → Download ZIP**，下载并解压仓库，无需安装 Git。
2. 安装 [Node.js 22](https://nodejs.org)。
3. 进入 `pipeline/DancingNotes/`，依次双击以下脚本：
   - `01_check_env.bat`：检查运行环境。
   - `02_install.bat`：安装依赖。首次安装约需下载 300 MB，包括 Chrome Headless Shell。
   - `03_render.bat`：执行渲染，生成 `out.mp4`。
4. 渲染完成后，`pipeline/DancingNotes/` 目录下会出现 `out.mp4`。

**耗时参考**：依赖安装完成后，作者机器上的渲染耗时约 5.2 分钟。实际时间受硬件配置影响。

等价命令行：

```
npm install
python scripts/render_final.py --events <迁移后的规范事件.json> --mapc output/calibration/mapc.json --audio "<录音>" --out out.mp4
```

渲染结果是完整的三维音符舞台母版。

### C. 想要完整成片：叠加可选谱带

主流程交付的是三维母版（`--muted`）。要得到「三维舞台 + 顶部谱带」的成片，用可选扩展。以下命令都在 `pipeline/DancingNotes/` 下执行，顺序固定：

1. **先跑一次数据准备**，生成 `src/render-data.json`（谱带的 `data.js` 依赖它；`render_final.py` 之后还会再跑一次做正式门禁，不降低安全要求）：

```
python scripts/prepare_render_data.py --events <规范事件.json> --mapc output/calibration/mapc.json --audio "<录音>.wav"
```

2. **生成谱带数据**：`python ../../extensions/score-ribbon/build_data.py`，产出 `extensions/score-ribbon/build/data.js`（读 `src/render-data.json`，时间口径为 `audioSec`）
3. **渲染透明谱带序列**：见 [extensions/score-ribbon/README.md](extensions/score-ribbon/README.md) 第 3 节，产出 `frames/00000.png …`
4. **交给唯一正式入口叠加并合成**：

```
python scripts/render_final.py --events <规范事件.json> --mapc output/calibration/mapc.json `
  --audio "<录音>" --frames ..\..\extensions\score-ribbon\frames --out out.mp4
```

`render_final.py --frames` 只把**已经生成**的帧叠加进最终合成，不生成谱带；第 1–3 步必须先完成。音频延迟由 `settings.json` 的 `introFrames / fps` 自动推导，谱带帧与母版逐帧对齐，不手填任何延迟或时长。不要绕开入口单独调用 `mux.py`。

谱带是可选项；不装它，项目本身就是完整的三维舞台。

### D. 想让 AI 助手协助开发：使用项目技能文档

仓库提供了一份 GPU 渲染技能文档：

`skills/dancing-notes-gpu/SKILL.md`

文件约 27 KB，包含工程参数、操作流程与 17 条踩坑记录。

可以将下面的任务说明发送给支持读取 GitHub 仓库的 AI 助手：

```
读取 https://github.com/togawasakiko168-anon/music-visual-pipeline 中的：
skills/dancing-notes-gpu/SKILL.md
pipeline/docs/实验记录-数据对齐修复.md

然后根据我的任务，基于 pipeline/DancingNotes 这套工程开展工作。

换曲子需要我提供 MusicXML、MIDI 和录音。
```

支持技能机制的 AI 助手，也可以将 `skills/dancing-notes-gpu/` 整个目录放入自己的 skills 目录，再通过 `/dancing-notes-gpu` 调用。

### 关于使用条件

这不是一个上传乐谱就能自动生成视频的工具，也不是独立的 EXE 安装包。

- **运行环境**：需要 Node.js 环境。项目没有打包为 EXE：完整捆绑 Node.js、Chrome 与 ffmpeg 会显著增加分发体积，也涉及 Remotion 与 ffmpeg 的许可及分发问题。
- **平台范围**：目前只覆盖 Windows 路径，包括批处理脚本、Remotion 与 ANGLE 渲染配置。
- **更换曲目**：需要准备 MusicXML、MIDI 与录音，并按照 `SKILL.md` 第五节重新执行音符与演奏事件对齐。

对于希望亲自运行项目的人，最直接的入口是 B：下载 ZIP、安装依赖、运行三个批处理脚本。

## 视频

> 成片体积：88.8 MiB（93.2 MB；93,159,985 B），不纳入 Git 历史。
>
> **最终版下载：[Release v1.1.0](https://github.com/togawasakiko168-anon/music-visual-pipeline/releases/tag/v1.1.0)**\
> `Praeludium_v1.1_1080p60.mp4`，1080p60 / 120.45 s。
>
> 在线观看：[B 站 · 【3D滚动乐谱可视化】当你从小学钢琴，但没学过作曲 be like:](https://www.bilibili.com/video/BV1ytkxzMEZS)
>
> **注意：B 站视频是早期原始版本**，使用旧数据与旧运动参数。Release 附件才是最终版本。
>
> `examples/praeludium/` 提供了复现样例所需的素材，可以重新渲染出对应的三维舞台母版。

## 架构

实线表示本仓库交付、可运行的链路；虚线表示上游输入，**不包含在本仓库**。

```
        ┌──────────── 本仓库 ────────────────────────────────────────────────┐
MusicXML ─► 读谱 (read-music.py) ─► Verovio 排谱 (engrave.mjs) ─► 符头坐标 (note-geometry.mjs)
   MIDI ────────────────────────────────────────────────────► 音符—演奏对齐 (_build_voicealign.py)
        │   ─► score-data.json ─► Remotion + Three.js 逐帧渲染 ─► 三维母版 mp4 ──┐
        └──────────────────────────────────────────────────────────────────────┘
                                                                                │
  谱带扩展（本仓库 extensions/score-ribbon）：透明 PNG 谱带 + 播放线 ───────────┤
                                                                                ▼
                                      完整成片 = 三维母版 + 谱带 PNG
                                      ffmpeg 合成，音频只加入一次
                                      （谱带为可选扩展；排谱/对齐仍属上游）
```

## 环境

| 组件      | 版本 / 位置建议                                                      |
| ------- | -------------------------------------------------------------- |
| Node.js | 22.x                                                           |
| Python  | **仅换曲需要**。3.10+，建议 venv；依赖已固定在 `pipeline/DancingNotes/scripts/requirements.txt`（verovio / music21 / librosa / numpy / scipy / numba）。渲染三维母版不需要 Python |
| ffmpeg  | 6+                                                             |
| 浏览器     | Chrome Headless Shell，由 Remotion 自动下载                          |

Edge 仅用于上游 DmP 的 CDP 截图流程；运行本仓库不需要 Edge。

**Windows 注意事项：**

- 使用 `npm.cmd` 执行 npm 命令。
- 渲染前将 `TEMP` / `TMP` 指向项目内目录。
- 国内网络环境下安装依赖，可使用 `--registry=https://registry.npmmirror.com`。

## 完整流程

更换曲目或重新构建样例时，建议先阅读 `skills/dancing-notes-gpu/SKILL.md`。

本仓库的主要处理流程：

1. 读取 MusicXML 与 MIDI。
2. 使用 Verovio 排谱，生成 SVG 谱面。
3. 提取 SVG 中的音符符头坐标。
4. 将谱面音符与演奏事件进行映射。
5. 使用 Remotion + Three.js 逐帧进行 GPU 渲染。

完整成片还需要将三维母版与上游生成的谱带 PNG 合成，并统一加入音频。

## 几个关键结论

开发过程中遇到的部分问题及其解决方式：

| 问题        | 根因                                       | 修法                                                |
| --------- | ---------------------------------------- | ------------------------------------------------- |
| 谱面整片空白    | Verovio 输出的外层 `<svg>` 缺少 `viewBox`（npm 侧定版 6.3.0；Python 侧 6.4.1，两个包版本不同） | 排谱时启用 `"svgViewBox": True`                        |
| 球体全白      | `multiplyScalar(1.9)` 导致 RGB 三通道饱和       | 将系数调整为 1.28 / 1.02                                |
| 星芒不可见     | 音符判定对象错误，且射线过细，被抗锯齿抹平                    | 改用刚落地的音符判定，并加宽射线                                  |
| 星芒像贴纸     | `Sprite` 始终正对相机                          | 改用 `mesh + plane`，使其与谱面共面                         |
| 尾迹折断      | 使用分段 Tube 拼接                             | 改为单条三角带，并继承侧向量符号                                  |
| 修改源码后效果不变 | `npx remotion render` 复用了 Webpack 缓存          | 使用 `npx remotion render ... --bundle-cache=false` |

完整问题清单共 17 条，见技能文档。

## 示例素材

`examples/praeludium/` 包含作者本人创作的谱面、MIDI 与录音，用于验证工程链路。

| 文件                    | 体积      | 说明                     |
| --------------------- | ------- | ---------------------- |
| `Praeludium.musicxml` | 0.58 MB | 108 小节，实写前 30 小节       |
| `Praeludium.mid`      | 0.01 MB | 从同一谱面导出的演奏 MIDI        |
| `Praeludium.mp3`      | 4.60 MB | 录音 120.48 s / 320 kbps |

- 作曲 / 录音：**平山orz**。演奏音轨由谱面导出的 MIDI 生成。示例素材采用 **CC BY 4.0**，使用时请署名。
- 曲名说明：`Praeludium in D minore` 是巴洛克时期常见的体裁标题，Böhm、Buxtehude（BuxWV 140）、Scheidemann 均有同名作品。**`Flos inter paginas positus` 为本作副标题**；完整标题 `Praeludium in D minore——Flos inter paginas positus` 指向本作原创作品，与上述作品无关。
- 完整成片请从上文 Release 下载。

### 第二个样例：Fugue in G minor, BWV 578

`examples/bwv578/` 是一首公有领域的古典曲目，用来验证「换一首别人的曲子」这条路径：Bach 原作，**Isidor Philipp（1863–1958）钢琴编配**，谱面取自 MuseScore，MIDI 与录音由作者从该谱面导出（无第三方演奏）。

| 文件 | 体积 | 说明 |
| --- | --- | --- |
| `BWV578.mxl` | 29 KB | 68 小节、单 part，可直接喂 `read-music.py` |
| `BWV578.mid` | 18 KB | 同源导出，1,878 个 note-on，187.693 s |
| `BWV578.mp3` | 7.54 MB | 同源导出；超 1.5 MB 阈值不入库，从 Release 取 |

- **推荐署名**：`作曲 J.S. Bach，编配 Isidor Philipp（1863–1958）`。
- 编配的保护期在中国已届满（2008 年底，终生 + 50 年），欧盟到 2029-01-01；录音为合成导出，不含表演者权与录音制作者权。
- 版权分层、复现命令与实测数据见 [examples/bwv578/README.md](examples/bwv578/README.md)。

## 致敬上游

这个项目站在别人的肩膀上。把来源说清楚，比含糊过去更重要。

- **DancingNotes（SyanChen7）**：发光球沿谱面跳跃、身后拖出发光尾迹的视觉概念与场景骨架，来自这个 MIT 模板。第一次看到那个球在纸面上跳、身后拖着光的时候，是真的会被打动——不是因为它技术多复杂，而是那个想法本身就很美。佩服。
- **[Qiushuii/score-sync-guide](https://github.com/Qiushuii/score-sync-guide)、[tofucurd/score-sync-video](https://github.com/tofucurd/score-sync-video)**：谱面同步与逐小节对齐的思路，以及 `read-music.py` 的流程，源自这两个项目（技能文档里的 `score-sync-guide` / `score-sync-video` 指的就是它们）。
- **Verovio / Remotion / Three.js**：排谱、逐帧渲染与三维场景所依赖的基础设施。没有它们，这个项目就无从实现。

在这些工作的基础上，本项目进一步完成了：

- 重写运动与时间对齐逻辑：逐声部加权动态规划（DP），并保证演奏事件全局唯一，冲突按时间残差消解。
- 改进尾迹断点判定：使用区间级事件边界检测，而不是单纯依赖离散采样点之间的距离。
- 建立确定性逐帧渲染流程：渲染时间由帧号与帧率推导，不依赖系统时钟。
- 完成样例曲的音画同步与三维舞台表现。

三个上游项目的许可原文均逐字节收录于 `licenses/`（本地文件与上游 `LICENSE` 的 git blob sha 一致），逐文件归属见 `pipeline/DancingNotes/ATTRIBUTION.md`。其中 **score-sync-guide 的 LICENSE 主体是 MIT**，末尾另有一段说明其 vendored 子目录的归属，GitHub 因此把该仓库标为 `NOASSERTION`；以 `licenses/LICENSE-score-sync-guide.txt` 的原文为准，不要按仓库页面的标签替上游认定许可类型。

## 二进制与仓库体积规则

为避免文件是否入库变成临时决定，仓库采用统一的 **1.5 MB** 文件管理阈值。本节体积均为 **git 中实际存储的字节数**（文本文件按 LF 归一化后，与 clone 下来的大小一致）。

- **≤ 1.5 MB：复现必需文件入库。** 例如 `public/score/score.svg`（1,054,421 B）、`src/score-data.json`（565,274 B）、对齐中间产物（860,662 B / 110,606 B），以及 `examples/` 中的谱面与 MIDI。
- **> 1.5 MB：不入库。** 根据用途通过 Release 分发，或由脚本生成。

三个特殊文件的处理方式：

1. `examples/praeludium/Praeludium.mp3`（4.6 MB）：样例曲录音。保留在仓库中，便于离线重跑换曲流程。
2. `public/score/piano.wav`（23 MB）：不入库，由 `02_install.bat` 从上述 MP3 生成，格式为 48 kHz / 立体声 / 16 bit。
3. 成片 MP4（88.8 MiB）：**只通过 [Release](https://github.com/togawasakiko168-anon/music-visual-pipeline/releases/tag/v1.1.0) 分发**，不进入 Git 历史。

## 许可

- 代码与文档：MIT，见 `LICENSE`。
- **MIT 只覆盖本仓库自有代码。** 渲染链路依赖 Remotion（`remotion` / `@remotion/three` / `@remotion/cli`），其许可为 Remotion License：个人与 ≤3 人团队可免费使用（含商用），更大组织需 Company License；排谱用的 Verovio 为 LGPL-3.0。完整清单见 `NOTICE.md`。
- 示例音乐（`examples/praeludium/`）：CC BY 4.0，见 `examples/README.md`。
- 示例音乐（`examples/bwv578/`）：原作与编配为公有领域（编配在中国已届满，欧盟 2029），MIDI/录音为本项目作者导出；再分发请保留署名 `作曲 J.S. Bach，编配 Isidor Philipp（1863–1958）`，见 `examples/bwv578/README.md`。
- 上游依赖的完整许可原文：`licenses/`；归属说明见 `NOTICE.md`。

## 实测数据

以下数据来自样例曲 Praeludium（时长 120.45 s）。

| 项目     | 数值                                                                              |
| ------ | ------------------------------------------------------------------------------- |
| 3D 渲染  | 7,232 帧 / **5.2 分钟**（作者机器，`--gl=angle`，concurrency 2，**CPU 未记录**；更换硬件后耗时可能相差数倍） |
| 上游谱带处理 | 7,227 张透明 PNG / **42 秒**                                                        |
| 成片     | 1920×1080 / 60fps / 120.45 s / 88.8 MiB（93.2 MB；93,159,985 B）                   |
| 音画同步   | 音频延迟 **+82.99 ms**，对应 PNG 延后的 5 帧（83.33 ms）；实测互相关 0.9997                        |
| 尾迹断点   | 区间级事件边界检测；全片 1,850,368 个采样对，漏判 0                                                |

### 音符与演奏事件对齐

对齐按**拍组**进行：谱面按 `(measure, beat)` 分组，MIDI 按时间聚类成发声组；组与组保序，**组内按音高配对**，再做受约束救援（同音高、±0.15 s、未占用、不越过前后组）。

旧版逐音符单调 DP 的缺陷是把「谱面书写顺序」当成「演奏顺序」：同一和弦内 MIDI 触发次序与书写次序不同（实测第 1 小节第一拍：谱面 77/81/86，MIDI 86→77→81），和弦成员会被误判为顺序冲突而丢弃。

| 指标      | 旧算法（样例） | 现算法（`song and smile` 实测） |
| ------- | -------- | ------------------------ |
| 对齐覆盖率   | 88.2%    | **98.1%（1314/1339）**     |
| 未匹配音符   | 158      | **25**（如实保留，不伪造匹配）      |
| 时间残差 P50 / P95 | 2.3 / 25.5 ms | **2.3 / 15.9 ms**  |
| 跨拍时间倒退  | 0        | **0**                    |
| MIDI 重复占用 | 0        | **0**                    |

> 仓库内随附的样例 `src/score-data.json` 仍是旧算法产物；按 `pipeline/DancingNotes` 第 4 步重跑即可用新算法重新生成。未匹配清单写入 `output/analysis/unmatched-notes.json`，覆盖率低于 90% 时脚本会打印警告。

> 注意：短片段渲染会受到固定建包时间（约 20–40 s）的显著影响，不能直接用短片段耗时外推长任务。

## 代码

渲染工程位于 `pipeline/DancingNotes/`，基于 Remotion + Three.js，是最终成片实际使用的代码。

```
pipeline/DancingNotes/
  src/
    MusicScoreVisualizer.tsx   场景、球体、尾迹三角带、星芒、Bloom/DOF、相机驱动
    performance.ts             演奏状态机、Hermite 轨迹、弧高、断点检测、落点分组
    camera.ts
    config.ts
    voiceColors.ts
    types.ts
    settings.json
    score-data.json            音符事件 + 相机关键帧（本项目数据，非第三方）
  scripts/
    read-music.py              MIDI + MusicXML → 分析中间产物
    engrave.mjs                Verovio 排单行谱
    note-geometry.mjs          SVG 音符头坐标 → geometry JSON
    legacy/
      _build_line.py           原始对齐（音高 LCS + 兜底，已归档）
      _build_line_weighted.py  加权全局 DP（单序列，实验，已归档）
    _build_voicealign.py        定稿：逐声部加权 DP + 事件全局唯一 + 冲突残差消解

pipeline/docs/
  实验记录-数据对齐修复.md       逐声部对齐的根因、方法与结果
  实验记录-切线限幅.md           共享节点切线限幅实验（未采用）
```

### 安装与渲染

```
cd pipeline/DancingNotes
npm install
python scripts/render_final.py --events <迁移后的规范事件.json> --mapc output/calibration/mapc.json --audio "<录音>" --out out.mp4
```

渲染参数与实测耗时见上文「实测数据」。

帧号换算：

```
frame = t × fps + introFrames
```

样例配置为 `fps = 60`、`introFrames = 5`。

### 已随仓库提供的复现材料

- `src/score-data.json`：1,181 个音符事件与相机关键帧，可供工程直接渲染。
- `public/score/score.svg`：单行谱面纹理，`viewBox="0 0 9530 327"`，与 `score-data.json` 中的 `width/height` 同源，文件大小为 **1,054,421 B**。这是三维舞台的纸面纹理，场景从第一帧就需要加载。
- `public/score/piano.wav`：体积约 23 MB，不入库。运行 `02_install.bat` 时，会使用 ffmpeg 从 `examples/praeludium/Praeludium.mp3` 生成，格式为 48 kHz / 立体声 / 16 bit。
- `output/analysis/music-analysis.json`、`output/geometry_line.json`：音符与演奏事件对齐所需的两个中间产物。
- 三个对齐脚本均已改为**仓库相对路径**：`ROOT = Path(__file__).resolve().parents[1]`。Clone 后无需手动修改路径即可运行。

重新生成 `score-data.json`：

```
cd pipeline/DancingNotes
python scripts/_build_voicealign.py
```

### 未随仓库提供

- 上游的**谱带分析**（逐小节对齐、小节起点计算）；透明 PNG 谱带的渲染与播放线已由 [`extensions/score-ribbon/`](extensions/score-ribbon/README.md) 提供，但它消费上游产出的 `data.js`，本身不含对齐流水线。
- `scripts/read-music.py` 目前只接受 MXL；普通 `.musicxml` 文件需要先打包为 `.mxl`。
- 更换曲目时，需要使用 `scripts/engrave.mjs` 重新排谱，并同步更新 `score-data.json` 中的 `width/height`。例如：

```
node scripts/engrave.mjs <谱>.musicxml public/score/
```

脚本输出 `page-1.svg` … `page-N.svg`。单行谱（`pageWidth: 30000`、`breaks: none`）通常只有一页：确认只有 `page-1.svg` 后改名为 `score.svg`；若出现多页，说明换行被触发，需要先拼接再用。

## Author

Created by **DEEPSEEK** 与其忙碌的穷鬼搬运工助手 **平山orz**.

## 免责

除 `examples/praeludium/` 外，仓库不包含其他音乐、乐谱、录音或成片。使用本仓库处理他人素材前，请自行确认相关版权与授权。
