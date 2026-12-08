# DancingNotes · 3D Music Score Stage Engine

这是一个基于 **Remotion + Three.js** 做的**三维音乐谱面舞台引擎**，仓库里带了一首完整样例曲，可以直接复现出三维母版。

DancingNotes 能把 **MusicXML 乐谱、MIDI 演奏和录音**变成一座倾斜的三维谱面舞台：发光的音符球会沿着真实符头位置跳动，身后还会拖出连续的光带尾迹，样例默认输出是 1920×1080 / 60fps。

DancingNotes is a 3D music score stage engine built with Remotion and Three.js, accompanied by a complete sample performance. It transforms MusicXML scores, MIDI performances, and audio recordings into a rendered 3D stage, where glowing notes move along their engraved positions and leave flowing light trails. The rendering pipeline combines score engraving, note-to-performance alignment, and deterministic frame-by-frame rendering. The repository includes the stage engine and the materials needed to reproduce its sample performance. Start with the quick-start guide below to install the dependencies and render the project on Windows. DancingNotes is a personal technical artwork and rendering project, rather than a one-click, general-purpose score-to-video application.

> 仓库里的代码和文档走 MIT 许可；`examples/praeludium/` 下的谱面、MIDI 与录音是作者原创作品，采用 **CC BY 4.0** 许可。

## 效果

* **三维谱面舞台**：在倾斜的谱面上，发光音符球顺着真实符头位置跳跃，带着连续的丝带尾迹和落点涟漪。
* **声部配色**：以金色和蓝色为主，按音区划分成四档。
* **成片规格**：1920×1080 / 60fps / H.264 + AAC，时长 120.45 s。

## 怎么用

按你想做的事选一种方式就行。

### A. 只想看片：不用装环境

直接去 **[Release v1.1.0](https://github.com/togawasakiko168-anon/music-visual-pipeline/releases/tag/v1.1.0)** 下载 `Praeludium_v1.1_1080p60.mp4` 就能看。

### B. 想自己渲染：装好 Node.js 22

1. 点页面右上角的 **Code → Download ZIP**，把仓库下下来解压，不用装 Git。
2. 安装 [Node.js 22](https://nodejs.org)。
3. 打开 `pipeline/DancingNotes/`，按顺序双击这几个批处理脚本：

* `01_check_env.bat`：检查当前环境。
* `02_install.bat`：装依赖。第一次运行大概会下 300 MB 左右，里面包含 Chrome Headless Shell。
* `03_render.bat`：开始渲染，输出 `out.mp4`。

4. 跑完之后，`pipeline/DancingNotes/` 目录下就会出现 `out.mp4`。

**耗时参考**：依赖装好后，在作者自己的机器上跑完大约要 5.2 分钟，具体快慢还是看电脑配置。

等价命令行：

```
npm install
python scripts/render_final.py --events <迁移后的规范事件.json> --mapc output/calibration/mapc.json --audio "<录音>" --out out.mp4

```

这样渲染出来的是完整的三维音符舞台母版。

入口会先问你音频与 MIDI 是不是同源（录音就是从这份 MIDI 导出的）：同源用 `--sync-mode export`，时间轴按恒等处理（`a=1`），不做全曲拟合；异源（真人演奏转成 MIDI）用 `--sync-mode perform`，并用 `--mapc` 指定标定文件。非交互调用必须显式带 `--sync-mode`，选错会让整段球跑在声音前面或后面。

### C. 想要完整成片：叠加上可选谱带

主流程默认出的是三维母版（`--muted`）。如果想做「三维舞台 + 顶部谱带」的完整成片，可以走可选扩展。下面这些命令都在 `pipeline/DancingNotes/` 里执行，顺序别乱：

1. **先跑一次数据准备**，生成 `src/render-data.json`（谱带的 `data.js` 要用它；后面 `render_final.py` 还会再跑一次做正式门禁，不会降低安全检查）：

```
python scripts/prepare_render_data.py --events <规范事件.json> --mapc output/calibration/mapc.json --audio "<录音>.wav"

```

2. **生成谱带数据**：`python ../../extensions/score-ribbon/build_data.py`，会产出 `extensions/score-ribbon/build/data.js`（读取 `src/render-data.json`，时间统一用 `audioSec`）。
3. **渲染透明谱带序列**：参考 [extensions/score-ribbon/README.md](extensions/score-ribbon/README.md) 第 3 节，生成 `frames/00000.png …`。
4. **交给唯一正式入口叠加并合成**：

```
python scripts/render_final.py --events <规范事件.json> --mapc output/calibration/mapc.json `
  --audio "<录音>" --frames ..\..\extensions\score-ribbon\frames --out out.mp4

```

`render_final.py --frames` 只负责把**已经生成好**的帧叠进最终成片，不会自己生成谱带，所以前面第 1–3 步必须先做完。音频延迟会从 `settings.json` 的 `introFrames / fps` 自动算出来，谱带帧和母版逐帧对齐，不用自己手填延迟或时长。别绕过入口直接去调 `mux.py`。

谱带属于可选扩展；不装也完全不影响，仓库本身就是一个完整的三维舞台。

### D. 想让 AI 助手帮忙改代码：用项目技能文档

仓库里附带了一份 GPU 渲染技能文档：

`skills/dancing-notes-gpu/SKILL.md`

大约 27 KB，里面写了工程参数、操作流程，还有 17 条踩坑记录。

如果你用的 AI 助手能读 GitHub 仓库，可以把下面这段话发给它：

```
读取 https://github.com/togawasakiko168-anon/music-visual-pipeline 中的：
skills/dancing-notes-gpu/SKILL.md
pipeline/docs/实验记录-数据对齐修复.md

然后根据我的任务，基于 pipeline/DancingNotes 这套工程开展工作。

换曲子需要我提供 MusicXML、MIDI 和录音。

```

如果 AI 助手支持技能机制，也可以把整个 `skills/dancing-notes-gpu/` 目录放进它的 skills 目录，再用 `/dancing-notes-gpu` 唤起。

### 使用前提与限制

这不是那种丢一份乐谱就能一键出片的小工具，也不是打包好的独立 EXE。

* **运行环境**：需要配好 Node.js。之所以没打成 EXE，是因为把 Node.js、Chrome 和 ffmpeg 全塞进去包体会大很多，而且还会碰到 Remotion 与 ffmpeg 的许可和分发问题。
* **支持平台**：目前主要照顾 Windows 路径，批处理脚本、Remotion 和 ANGLE 渲染配置都是按这套环境写的。
* **换曲子**：得自己准备好 MusicXML、MIDI 和录音，再照着 `SKILL.md` 第五节把音符和演奏事件重新对齐。

想最快体验的话，直接走 **B** 就行：下 ZIP、装依赖、按顺序点三个 `.bat` 脚本。

## 视频

> 成片大小：88.8 MiB（93.2 MB；93,159,985 B），不放进 Git 历史。
> **最终版下载：[Release v1.1.0](https://github.com/togawasakiko168-anon/music-visual-pipeline/releases/tag/v1.1.0)**
> `Praeludium_v1.1_1080p60.mp4`，1080p60 / 120.45 s。
> 在线看：[B 站 · 【3D滚动乐谱可视化】当你从小学钢琴，但没学过作曲 be like:](https://www.bilibili.com/video/BV1ytkxzMEZS)
> **提醒一下：B 站上发的是早期原始版**，用的是旧数据和旧运动参数；真正确定下来的最终版在 Release 附件里。
> `examples/praeludium/` 放了复现样例用的素材，拿它就能重新渲染出对应的三维舞台母版。

## 架构

实线是仓库里能直接跑通的链路；虚线部分属于上游输入，**仓库里不包含**。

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

| 组件 | 版本 / 位置建议 |
| --- | --- |
| Node.js | 22.x |
| Python | **只有换曲子才需要**。3.10+，推荐建个 venv；依赖写在 `pipeline/DancingNotes/scripts/requirements.txt` 里（verovio / music21 / librosa / numpy / scipy / numba）。只渲三维母版用不到 Python |
| ffmpeg | 6+ |
| 浏览器 | Chrome Headless Shell，跑 Remotion 时会自动下 |

Edge 只在走上游 DmP 的 CDP 截图流程时才用得上，平时跑这个仓库不需要 Edge。

**Windows 上容易踩的坑：**

* 敲 npm 命令时用 `npm.cmd`。
* 渲染前最好把 `TEMP` 和 `TMP` 指到项目里面的目录。
* 国内网络装依赖慢的话，可以加上 `--registry=https://registry.npmmirror.com`。

## 完整流程

换新曲子或者想重跑样例时，建议先看一遍 `skills/dancing-notes-gpu/SKILL.md`。

整个处理链路大致是这样的：

1. 读入 MusicXML 和 MIDI。
2. 用 Verovio 排谱，生成 SVG 谱面。
3. 从 SVG 里把音符符头坐标抓出来。
4. 把谱面上的音符和实际演奏事件对应起来。
5. 用 Remotion + Three.js 逐帧做 GPU 渲染。

如果要做完整成片，还得把三维母版和上游生成的谱带 PNG 合在一起，再把音频统一混进去。

## 几个关键结论

调通整套东西的过程中，有几个坑印象比较深：

| 问题 | 根因 | 修法 |
| --- | --- | --- |
| 谱面整片空白 | Verovio 导出的外层 `<svg>` 少 `viewBox`（npm 侧定版 6.3.0；Python 侧 6.4.1，两个包版本不同） | 排谱时把 `"svgViewBox": True` 打开 |
| 球体全白 | `multiplyScalar(1.9)` 把 RGB 三通道全顶爆了 | 系数改成 1.28 / 1.02 |
| 星芒不可见 | 音符判定对象写错了，而且射线太细，抗锯齿直接抹掉了 | 改判刚落地的音符，顺便把射线加宽 |
| 星芒像贴纸 | `Sprite` 会一直对着相机 | 改成 `mesh + plane`，让它跟谱面共面 |
| 尾迹折断 | 拿分段 Tube 硬拼出来的 | 改成单条三角带，并且继承侧向量符号 |
| 改了源码却没变样 | `npx remotion render` 复用了 Webpack 缓存 | 加上 `--bundle-cache=false` 跑 |

全部 17 条问题记录都在技能文档里。

## 时间轴与帧门禁：这次踩过的坑

1. **谱面↔MIDI 的对应关系必须可验证。** 每个可视谱头都要绑定一个稳定的 `scoreId`（含小节、拍、音高）和一个 `midiEventId`，写成 `*.correspondence.json`；只按书写顺序对齐，会在和弦与重复音上静默错位，而且残差看不出来。
2. **同源音频不要拟合。** 录音就是从这份 MIDI 导出时，时间关系是恒等的（`a=1`）；`a=0.998` 这种斜率本身就是错误信号。同源只需把开头起音对齐（`b` 由首起音推出），异源才允许全曲标定。
3. **帧门禁要查集合，不是查数量。** `render_frames.py` 与 `mux.py` 都要求 `00000.png … 07234.png` 连续、每张能解码且为 1920×1080；「总数相等」挡不住缺一多一。
4. **负时间是真时间。** 谱带与三维共用 `settings.json` 的 `introFrames / fps`，帧 0 对应音乐 −0.0833 s；不要把它 clamp 到 0，否则两套时间轴会在开头错位。
5. **确定性只能做到像素噪声级。** Chromium 截图每次会有 3–9 个像素差 1–3 级；验收标准应是「文件名集合一致 + 没有 >16 px 的差异帧」，而不是字节级相同。
6. **谱带覆盖全片。** `renderEnd` 必须覆盖最后一个小节（含完整时值），否则结尾会出现「声音还在、谱带走完」的空档。

## 示例素材

`examples/praeludium/` 里放的是作者自己写的谱面、MIDI 和录音，方便拿来测整个链路。

| 文件 | 体积 | 说明 |
| --- | --- | --- |
| `Praeludium.musicxml` | 0.58 MB | 共 108 小节，实写前 30 小节 |
| `Praeludium.mid` | 0.01 MB | 由同一份谱面导出的演奏 MIDI |
| `Praeludium.mp3` | 4.60 MB | 录音 120.48 s / 320 kbps |

* 作曲 / 录音：**平山orz**。演奏音轨是用谱面导出的 MIDI 生成的。这组示例素材按 **CC BY 4.0** 授权，用的时候记得署名。
* 曲名说明：`Praeludium in D minore` 在巴洛克时期很常见，Böhm、Buxtehude（BuxWV 140）、Scheidemann 都写过同名曲子。**`Flos inter paginas positus` 是这首的副标题**；完整标题 `Praeludium in D minore——Flos inter paginas positus` 指的是这里的原创作品，跟上面几位作曲家的作品没有关系。
* 完整成片去上面的 Release 下载。

### 第二个样例：Fugue in G minor, BWV 578

`examples/bwv578/` 挑了一首公有领域的古典曲子，用来验证「换一首别人的曲子」这条路能不能跑通：Bach 原作，**Isidor Philipp（1863–1958）钢琴编配**，谱面来自 MuseScore，MIDI 和录音是作者拿这份谱面自己导出来的（没有用第三方演奏）。

| 文件 | 体积 | 说明 |
| --- | --- | --- |
| `BWV578.mxl` | 29 KB | 68 小节、单 part，可以直接喂给 `read-music.py` |
| `BWV578.mid` | 18 KB | 同源导出，1,878 个 note-on，187.693 s |
| `BWV578.mp3` | 7.54 MB | 同源导出；超过 1.5 MB 阈值没入库，去 Release 下 |

* **推荐署名**：`作曲 J.S. Bach，编配 Isidor Philipp（1863–1958）`。
* 这份编配在中国的保护期已经过了（2008 年底到期，终生 + 50 年），欧盟则到 2029-01-01；录音是合成导出的，不涉及表演者权和录音制作者权。
* 版权分层、复现命令和实测数据可以看 [examples/bwv578/README.md](examples/bwv578/README.md)。

## 致敬上游

这个项目是站在前人肩膀上拼出来的，把来源交代清楚比含糊带过更有意义。

* **DancingNotes（SyanChen7）**：发光球顺着谱面跳、身后拖出光尾迹的视觉想法和场景骨架，出自这个 MIT 模板。头一回看见那个球在纸面上跳着还拖着光的时候，确实挺让人触动的——倒不是技术有多花哨，而是那个点子本身就很抓人，很佩服。
* **[Qiushuii/score-sync-guide](https://github.com/Qiushuii/score-sync-guide)、[tofucurd/score-sync-video](https://github.com/tofucurd/score-sync-video)**：按小节同步谱面的思路，还有 `read-music.py` 的处理流程，都是从这两个仓库来的（技能文档里提到的 `score-sync-guide` / `score-sync-video` 就是它们）。
* **Verovio / Remotion / Three.js**：排谱、逐帧渲染和三维场景全靠它们撑着，没有这些基础库根本做不出来。

在这些基础上，这个仓库又补了下面几块：

* 重写了运动和时间对齐逻辑：改成逐声部加权动态规划（DP），保证演奏事件全局唯一，遇到冲突按时间残差消解。
* 改了尾迹断点判定：用区间级事件边界检测，不再只盯着离散采样点之间的距离。
* 搭了确定性逐帧渲染流程：时间全靠帧号和帧率算出来，不跟系统时钟走。
* 调通了样例曲的音画同步和三维舞台表现。

这三个上游项目的许可原文都原封不动收在 `licenses/` 里（本地文件跟上游 `LICENSE` 的 git blob sha 一致），每个文件的归属写在 `pipeline/DancingNotes/ATTRIBUTION.md`。其中 **score-sync-guide 的 LICENSE 主体是 MIT**，末尾还带了一段说明其 vendored 子目录归属的内容，GitHub 因此给它标了 `NOASSERTION`；具体以 `licenses/LICENSE-score-sync-guide.txt` 原文为准，别光看仓库页面标签替上游下结论。

## 二进制与仓库体积规则

为了不让“这文件到底放不放进仓库”每次都临时拍脑袋，这里定了一条统一的 **1.5 MB** 线。下面写的体积都是 **git 里实际存的字节数**（文本按 LF 归一化后，跟 clone 下来看到的大小一样）。

* **≤ 1.5 MB：复现必需文件入库。** 比如 `public/score/score.svg`（1,054,421 B）、`src/score-data.json`（565,274 B）、对齐中间产物（860,662 B / 110,606 B），还有 `examples/` 里的谱面和 MIDI。
* **> 1.5 MB：不入库。** 看用途走 Release 分发，或者让脚本现算。

有三个特殊文件单独处理：

1. `examples/praeludium/Praeludium.mp3`（4.6 MB）：样例曲录音。留在仓库里，方便离线重跑换曲流程。
2. `public/score/piano.wav`（23 MB）：不入库，跑 `02_install.bat` 时会拿上面的 MP3 转出来，规格是 48 kHz / 立体声 / 16 bit。
3. 成片 MP4（88.8 MiB）：**只放 [Release](https://github.com/togawasakiko168-anon/music-visual-pipeline/releases/tag/v1.1.0)**，不进 Git 历史。

## 许可

* 代码和文档：MIT，见 `LICENSE`。
* **MIT 只管本仓库自己写的代码。** 渲染链路用到了 Remotion（`remotion` / `@remotion/three` / `@remotion/cli`），它走的是 Remotion License：个人和 ≤3 人团队可以免费用（包含商用），更大团队需要买 Company License；排谱用的 Verovio 是 LGPL-3.0。完整依赖清单见 `NOTICE.md`。
* 示例音乐（`examples/praeludium/`）：CC BY 4.0，见 `examples/README.md`。
* 示例音乐（`examples/bwv578/`）：原作和编配都在公有领域（编配在中国已过期，欧盟到 2029 年），MIDI 和录音是作者导出的；再分发时请保留署名 `作曲 J.S. Bach，编配 Isidor Philipp（1863–1958）`，见 `examples/bwv578/README.md`。
* 上游依赖完整许可原文：`licenses/`；归属说明见 `NOTICE.md`。

## 实测数据

下面这组数字来自样例曲 Praeludium（总长 120.45 s）。

| 项目 | 数值 |
| --- | --- |
| 3D 渲染 | 7,232 帧 / **5.2 分钟**（作者机器，`--gl=angle`，concurrency 2，**CPU 没记**；换台机器耗时可能差好几倍） |
| 上游谱带处理 | 7,227 张透明 PNG / **42 秒** |
| 成片 | 1920×1080 / 60fps / 120.45 s / 88.8 MiB（93.2 MB；93,159,985 B） |
| 音画同步 | 音频延迟 **+82.99 ms**，对应 PNG 延后 5 帧（83.33 ms）；实测互相关 0.9997 |
| 尾迹断点 | 区间级事件边界检测；全片 1,850,368 个采样对，漏判 0 |

### 音符与演奏事件对齐

对齐是按**拍组**来做的：谱面按 `(measure, beat)` 分组，MIDI 按时间聚成发声组；组之间保持顺序，**组内按音高配对**，最后再做带约束的救援（同音高、±0.15 s、没被占用、不跨过前后组）。

以前那种逐音符单调 DP 的问题在于，把“谱面上的书写顺序”当成了“实际演奏顺序”；可同一个和弦里 MIDI 触发的先后往往跟谱面写法不一样（实测第 1 小节第一拍：谱面是 77/81/86，MIDI 却是 86→77→81），结果和弦音很容易被当成乱序给扔掉。

| 指标 | 旧算法（样例） | 现算法（实测） |
| --- | --- | --- |
| 对齐覆盖率 | 88.2% | **98.1%（1314/1339）** |
| 未匹配音符 | 158 | **25**（如实保留，不硬凑匹配） |
| 时间残差 P50 / P95 | 2.3 / 25.5 ms | **2.3 / 15.9 ms** |
| 跨拍时间倒退 | 0 | **0** |
| MIDI 重复占用 | 0 | **0** |

> 仓库里现成的 `src/score-data.json` 还是旧算法跑出来的；照着 `pipeline/DancingNotes` 第 4 步重跑一遍，就能用新算法重新生成。没对上的音符会写进 `output/analysis/unmatched-notes.json`，覆盖率不到 90% 时脚本会打警告。

> 顺便提一句：短片段渲染会被固定的建包耗时（大概 20–40 s）拉高占比，别拿短片段时间直接去推算长视频。

## 代码

渲染工程在 `pipeline/DancingNotes/` 下面，基于 Remotion + Three.js，最终成片用的就是这套代码。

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
    render_final.py            唯一正式入口：门禁 → prepare → verify → 渲染 → mux
    prepare_render_data.py     生成 render-data.json / manifest（含 sync-mode）
    verify_render_bundle.py    渲染数据门禁
    verify_score_midi_correspondence.py  谱面↔MIDI 对应关系门禁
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

渲染参数和实测耗时见上面的「实测数据」。

帧号换算公式：

```
frame = t × fps + introFrames

```

样例里的默认配置是 `fps = 60`、`introFrames = 5`。

### 仓库里已经带好的复现材料

* `src/score-data.json`：包含 1,181 个音符事件和相机关键帧，工程可以直接拿来渲染。
* `public/score/score.svg`：单行谱面纹理，`viewBox="0 0 9530 327"`，跟 `score-data.json` 里的 `width/height` 同源，大小是 **1,054,421 B**。这是三维舞台的纸面纹理，第一帧就得加载。
* `public/score/piano.wav`：大约 23 MB，不入库。运行 `02_install.bat` 时，会用 ffmpeg 从 `examples/praeludium/Praeludium.mp3` 转出来，格式是 48 kHz / 立体声 / 16 bit。
* `output/analysis/music-analysis.json`、`output/geometry_line.json`：做音符和演奏事件对齐要用到的两个中间产物。
* 三个对齐脚本都已经改成了**仓库相对路径**：`ROOT = Path(__file__).resolve().parents[1]`。clone 下来不用手动改路径就能跑。

重新生成 `score-data.json`：

```
cd pipeline/DancingNotes
python scripts/_build_voicealign.py

```

### 仓库里没带的部分

* 上游的**谱带分析**（逐小节对齐、小节起点计算）；透明 PNG 谱带渲染和播放线在 `extensions/score-ribbon/` 里，不过它吃的是上游产出的 `data.js`，本身不包含对齐流程。
* `scripts/read-music.py` 目前只认 MXL；普通的 `.musicxml` 文件得先打成 `.mxl`。
* 换曲子时，要用 `scripts/engrave.mjs` 重新排谱，还要把 `score-data.json` 里的 `width/height` 一起更新。比如：

```
node scripts/engrave.mjs <谱>.musicxml public/score/

```

脚本会生成 `page-1.svg` … `page-N.svg`。单行谱（`pageWidth: 30000`、`breaks: none`）通常只有一页：确认只有 `page-1.svg` 后改名叫 `score.svg`；要是出了多页，说明触发了换行，得先拼起来再用。

## Author

Created by **DEEPSEEK**、**GPT大人** 与 **GEMINI及其猫**，以及他们忙碌的穷鬼搬运工助手 **平山orz**。

## 免责

除了 `examples/praeludium/` 之外，仓库里不包含别的音乐、乐谱、录音或成片。拿这个仓库处理别人的素材前，请自己核对好相关版权和授权。
