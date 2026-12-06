# DancingNotes · 3D Music Score Stage Engine

**三维音乐谱面舞台引擎**，基于 Remotion + Three.js，附带一首完整样例曲。

把 **MusicXML 乐谱 + MIDI 演奏 + 录音** 渲染成一块倾斜的三维谱面舞台：按声部着色的发光球沿真实符头跳跃，身后拖连续丝带尾迹；1920×1080 / 60fps。

![三维音符舞台](docs/demo.gif)

![cover](docs/cover.jpg)

> 仓库内代码与文档为 MIT；`examples/praeludium/` 的谱面、MIDI、录音为作者本人作品，以 **CC BY 4.0** 分发。

## 效果

- 倾斜的三维谱面舞台：按声部着色的发光球沿真实符头跳跃，带连续丝带尾迹与落点涟漪
- 声部配色：金色（高音区）/ 蓝色（低音区）共四档
- 输出：1920×1080 / 60fps / H.264 + AAC，120.45 s

> 上方那层「横向同步谱带 + 播放线」出自同一项目的上游分析管线（DmP），**不在本仓库**。仓库交付的是下方三维舞台这一层，可独立渲染。

## 怎么用（三条路，按你的身份选一条）

### A. 只想看片 —— 无需安装任何东西

打开 **[Release v1.1.0](https://github.com/togawasakiko168-anon/music-visual-pipeline/releases/tag/v1.1.0)**，点 `Praeludium_v1.1_1080p60.mp4` 下载，双击播放。结束。

### B. 想自己跑一遍 —— 需要 Node.js 22

1. 本页右上下拉 **Code → Download ZIP**（不用装 git），解压；
2. 装 [Node.js 22](https://nodejs.org)（系统若是很老的 Node，会直接报语法错误）；
3. 进入 `pipeline/DancingNotes/`，按顺序双击：
   - `01_check_env.bat` — 检查环境缺什么
   - `02_install.bat` — 安装依赖（首次约 300 MB，含 Chrome Headless Shell）
   - `03_render.bat` — 渲染 `out.mp4`（作者机器约 5 分钟，含建包时间）
4. 完成后该目录出现 `out.mp4`。

> 等价命令行：`npm install` → `npx remotion render src/index.ts MusicScoreVisualizer out.mp4 --gl=angle`

**能跑出什么**：三维音符舞台母版，一条完整的 120.45 s 成片（无谱带层）。
**跑不出什么**：谱带那半条管线不在本仓库，因此**合不出带谱带的完整成片**。

### C. 想让 AI 助手照做 —— 把技能文档交给它

仓库里带着一份技能文档：`skills/dancing-notes-gpu/SKILL.md`（13 KB，含全部参数、流程、17 条踩坑记录）。
把下面这段发给对方的 AI：

```
读 https://github.com/togawasakiko168-anon/music-visual-pipeline 里的
skills/dancing-notes-gpu/SKILL.md 和 pipeline/docs/实验记录-数据对齐修复.md，
然后按我要做的任务，基于 pipeline/DancingNotes 这套工程来做。
注意：仓库只含三维舞台，不含谱带管线；换曲子需要我提供 MusicXML + MIDI + 录音。
```

支持技能机制的助手，可把 `skills/dancing-notes-gpu/` 整个目录放进自己的 skills 目录，用 `/dancing-notes-gpu` 调用。

### 关于「即拿即用」的边界

这**不是**一个上传乐谱就自动出片的工具，也不是 exe 安装包：

- 需要 Node.js 环境（没有打包成 exe，因为要捆绑 Node + Chrome + ffmpeg，体积上 GB，且涉及 Remotion 非 OSI 许可与 ffmpeg 构建许可的分发问题）；
- 只覆盖 Windows 路径（脚本、Edge/CDP 截图、Remotion + ANGLE）；
- 换曲子属于工程活：要准备 MusicXML + MIDI + 录音，并按 `SKILL.md` 第五节重跑对齐。

**最接近「即拿即用」的用法是 B**：下载 ZIP → 双击三个 bat → 十分钟内看到三维母版。

## 视频

> 成片 88.8 MiB（93.2 MB），不进 git 历史（二进制膨胀无法回头）。
> 下载成片：**[Release v1.1.0](https://github.com/togawasakiko168-anon/music-visual-pipeline/releases/tag/v1.1.0)**（1080p60 / 120.45 s / 88.8 MiB，最终版）
>
> 在线观看：**[B 站 · 【3D滚动乐谱可视化】当你从小学钢琴，但没学过作曲 be like:](https://www.bilibili.com/video/BV1ytkxzMEZS)**
>
> ⚠️ **B 站上的是早期原始版本**（旧数据、旧运动参数），与下方 Release 附件不是同一版；以 Release 附件为最终版本。
>
> 待填时可用 `examples/praeludium/` 自行渲染出同一条**三维母版**（不含谱带层）。

## 架构

实线＝本仓库交付、可运行的链路；虚线＝上游输入，**不包含在本仓库**。

```
        ┌──────────── 本仓库 ────────────────────────────────────────────────┐
MusicXML ─► 读谱 (read-music.py) ─► Verovio 排谱 (engrave.mjs)
   MIDI ─► ─► 符头坐标 (note-geometry.mjs) ─► 音符—演奏对齐 (_build_voicealign.py)
        │   ─► score-data.json ─► Remotion + Three.js 逐帧渲染 ─► 三维母版 mp4 ──┐
        └──────────────────────────────────────────────────────────────────────┘
                                                                                 │
  ┄┄ 上游（DmP，未包含）：谱带分析 → 逐小节对齐 → 透明 PNG 谱带 + 播放线 ┄┄ ─────┤
                                                                                 ▼
                                              完整成片 = 三维母版 + 谱带 PNG，ffmpeg 合成，音频只加一次
                                              （本仓库只产出等号左边那一项）
```

## 环境

| 组件 | 版本 / 位置建议 |
|---|---|
| Node | 22.x（系统 Node 太老会装不上 Remotion） |
| Python | 3.10+，建议 venv（verovio / music21 / librosa / numpy / scipy / numba） |
| ffmpeg | 6+ |
| 浏览器 | Chrome Headless Shell（Remotion 自动下载）。Edge 只用于上游 DmP 的 CDP 截图，**跑本仓库不需要** |

Windows 注意：用 `npm.cmd`、渲染前把 `TEMP/TMP` 指到项目内、从国内装包可用 `--registry=https://registry.npmmirror.com`。

## 完整流程（换曲子时看这里）

完整步骤见 [`skills/dancing-notes-gpu/SKILL.md`](skills/dancing-notes-gpu/SKILL.md)，包含：

1. ~~DmP 上游：体检 → 逐小节对齐 → 三级对齐 → 单行排谱~~（**不在本仓库**）
2. DancingNotes：读谱 → Verovio 制谱 → 符头坐标 → 音符映射（**本仓库只含这一步的代码**）
3. GPU 渲染（`--gl=angle --bundle-cache=false`）
4. ffmpeg 合成（上游 PNG 序列延后 `INTRO_FRAMES`；本仓库可单独输出无谱带母版）

## 几个关键结论（踩坑换来）

| 问题 | 根因 | 修法 |
|---|---|---|
| 谱面整片空白 | Verovio 6.4.1 外层 `<svg>` 无 `viewBox` | 排谱加 `"svgViewBox": True` |
| 球体全白 | `multiplyScalar(1.9)` 三通道饱和 | 降到 1.28 / 1.02 |
| 星芒不可见 | 判定读错音符 + 射线过细被抗锯齿抹平 | 用“刚落地的音”判定 + 加宽射线 |
| 星芒像贴纸 | `Sprite` 永远正对相机 | 改 `mesh + plane`，与谱面共面 |
| 尾迹折断 | 分段 Tube 拼接 | 单条三角带 + 侧向量符号继承 |
| 改了源码不生效 | `npm run render` 复用 Webpack 缓存 | `npx remotion render ... --bundle-cache=false` |

完整清单（12 条）在技能文件里。

## 示例素材

`examples/praeludium/` 含作者本人创作的谱面、MIDI 与录音，用来验证整条链路：

| 文件 | 体积 | 说明 |
|---|---|---|
| `Praeludium.musicxml` | 0.58 MB | 108 小节，实写前 30 小节 |
| `Praeludium.mid` | 0.01 MB | 同谱导出的演奏 MIDI |
| `Praeludium.mp3` | 4.60 MB | 录音 120.48 s / 320 kbps |

- 作曲 / 录音：**平山orz**；演奏由谱面导出的 MIDI 生成。**CC BY 4.0**，使用时请署名。
- 曲名说明：`Praeludium in D minore` 是巴洛克常见体裁标题（Böhm、Buxtehude（BuxWV 140）、Scheidemann 均有同名作品）；**`Flos inter paginas positus` 为本作副标题，全名 `Praeludium in D minore——Flos inter paginas positus` 为原创作品，与上述作品无关。**
- 成片体积大，不进仓库，见上文「视频」。

## 致敬上游

这个项目站在别人的肩膀上，说清楚比含糊过去更重要：

- **DancingNotes（SyanChen7）**：整个「发光球沿谱面跳 + 发光尾迹」的视觉概念和场景骨架来自这个 MIT 模板。第一次看到那个球在纸面上跳、身后拖着光的时候，是真的会被打动——不是因为它技术多复杂，而是那个想法本身就很美。**佩服。**
- **score-sync-guide、score-sync-video**：谱面同步与逐小节对齐的思路、`read-music.py` 的流程，都源自这两位作者。
- **Verovio / Remotion / Three.js**：排谱、逐帧渲染、三维这三样基础设施，没有它们这个项目根本不会存在。

本项目在此基础上做的是：把运动与时间对齐重写（逐声部加权 DP、区间断点检测）、把两条渲染管线接起来并校音画同步（完整成片的合成属于项目全貌；本仓库只交付三维舞台这一条）、以及这一首曲子本身。

三个上游的 MIT 许可原文都收在 [`licenses/`](licenses/) 里，逐文件归属见 [`pipeline/DancingNotes/ATTRIBUTION.md`](pipeline/DancingNotes/ATTRIBUTION.md)。

## 二进制与仓库体积规则

一条明确阈值，避免「哪些能进 git」变成临时决定：

- **≤ 1.5 MB 的复现必需文件入库**：`public/score/score.svg`（1,054,421 B）、`src/score-data.json`（599 KB）、对齐中间产物（898,442 B / 110,606 B）、`examples/` 的谱面与 MIDI。
- **> 1.5 MB 的文件不入库**，走 Release 附件，或由脚本生成。
- 三条例外，都写明理由：

  1. `examples/praeludium/Praeludium.mp3`（4.6 MB）——样例曲录音，缺它无法离线重跑换曲流程；
  2. `public/score/piano.wav`（23 MB）——**不入库**，由 `02_install.bat` 从上面那个 mp3 现生成（48 kHz / 立体声 / 16 bit）；
  3. 成片 mp4（88.8 MiB）——**只走 [Release](https://github.com/togawasakiko168-anon/music-visual-pipeline/releases/tag/v1.1.0)**，不进 git 历史。

## 许可

- 代码与文档：MIT，见 [`LICENSE`](LICENSE)
- 示例音乐（`examples/praeludium/`）：CC BY 4.0，见 [`examples/README.md`](examples/README.md)
- 上游依赖的完整许可原文：[`licenses/`](licenses/)；归属说明见 [`NOTICE.md`](NOTICE.md)

## 实测数据（Praeludium，120.45 s）

| 项 | 数值 |
|---|---|
| 3D 渲染 | 7,232 帧 / **5.2 分钟**（作者机器，`--gl=angle`，concurrency 2，**CPU 未记录**；换硬件可能差数倍） |
| 谱带合成 | 7,227 张透明 PNG + 单路音频，**42 秒**（上游 DmP，**不在本仓库**，仅作完整成片的参考） |
| 成片 | 1920×1080 / 60fps / 120.45 s / 88.8 MiB（93,159,985 字节） |
| 音画同步 | 音频延迟 **+82.99 ms**，等于 PNG 延后的 5 帧（83.33 ms），实测互相关 0.9997 |
| 尾迹断点 | 区间事件边界检测；全片 1,850,368 个采样对，漏判 0 |

> 注意：短片段渲染会被固定建包时间（20–40 s）主导，不能用来外推长任务耗时。

## 代码

渲染工程在 `pipeline/DancingNotes/`（Remotion + Three.js），是成片实际使用的代码：

```
pipeline/DancingNotes/
  src/
    MusicScoreVisualizer.tsx   场景、球体、尾迹三角带、星芒、Bloom/DOF、相机驱动
    performance.ts             演奏状态机、Hermite 轨迹、弧高、断点检测、落点分组
    camera.ts  config.ts  voiceColors.ts  types.ts  settings.json
    score-data.json            音符事件 + 相机关键帧（本项目数据，非第三方）
  scripts/
    read-music.py              MIDI + MusicXML → 分析中间产物
    engrave.mjs                Verovio 排单行谱
    note-geometry.mjs          SVG 音符头坐标 → geometry json
    legacy/
      _build_line.py           原始对齐（音高 LCS + 兜底，已归档）
      _build_line_weighted.py  加权全局 DP（单序列，实验，已归档）
    _build_voicealign.py       **定稿**：逐声部加权 DP + 事件全局唯一 + 冲突残差消解
pipeline/docs/
  实验记录-数据对齐修复.md        逐声部对齐的根因、方法与结果
  实验记录-切线限幅.md            共享节点切线限幅实验（未采用）
```

安装与渲染：

```bash
cd pipeline/DancingNotes
npm install
npx remotion render src/index.ts MusicScoreVisualizer out.mp4 --muted --gl=angle
```

渲染参数与实测耗时见上文「实测数据」。帧号换算：`frame = t × fps + introFrames`（fps 60, introFrames 5）。

**已随仓库提供**的复现材料：

- `src/score-data.json`：1181 个音符事件 + 相机关键帧，工程可直接渲染；
- `public/score/score.svg`：单行谱面纹理（`viewBox="0 0 9530 327"`，与 `score-data.json` 的 `width/height` 同源，1,054,421 B）。这是三维舞台的纸面，**第一帧就要加载**，无它整个工程渲不出任何画面；
- 音轨 `public/score/piano.wav` 体积大（23 MB）不入库，`02_install.bat` 会用 ffmpeg 从 `examples/praeludium/Praeludium.mp3` 现生成（48 kHz / 立体声 / 16 bit）；
- `output/analysis/music-analysis.json`、`output/geometry_line.json`：对齐用的两个中间产物；
- 三个对齐脚本已改为**仓库相对路径**（`ROOT = Path(__file__).resolve().parents[1]`），clone 后无需改路径即可运行：

```bash
cd pipeline/DancingNotes
python scripts/_build_voicealign.py     # 重新生成 src/score-data.json
```

**未随仓库提供**（边界说明）：

- 谱带那半条管线（DmP：透明 PNG 谱带 + 播放线）不在本仓库，因此这里能渲出**三维母版**，不能直接合成带谱带的成片；
- `scripts/read-music.py` 只接受 MXL；普通 `.musicxml` 需先打包成 `.mxl`。
- 换曲子时 `score.svg` 需用 `scripts/engrave.mjs` 重新排（`node scripts/engrave.mjs <谱>.musicxml public/score/`，输出 `page-1.svg` 改名 `score.svg`），并同步 `score-data.json` 的 `width/height`。

## Author

Created by **DEEPSEEK与其忙碌的助手平山orz** (Creator / Developer).

## 免责

`examples/praeludium/` 之外，仓库不含任何音乐、乐谱、录音或成片。使用本仓库处理他人素材前，请自行确认版权与授权。
