---
name: dancing-notes-gpu
description: 在 Windows 上把「二维同步谱带 + 三维音符舞台」合成为一部音乐可视化短片。含 DmP 对齐/排谱/透明 PNG 谱带、DancingNotes(Remotion/Three) 三维场景、声部金蓝配色、贴谱面四芒星、连续丝带尾迹、GPU(ANGLE) 渲染与 ffmpeg 单路音频合成。用于"3D 音符""谱面同步视频""音乐可视化"类需求。
---

# DancingNotes · 三维音乐舞台定稿实操记录

完整流程由 **DmP** 上游谱带分析、**DancingNotes** 三维舞台（Remotion+Three）和最终合成组成。本仓库不含 DmP 上游分析，但提供 `render_final.py` 正式入口，把校准门禁、数据哈希验证、Remotion 渲染、音频合成和成片探测串成一条受控流程；可选谱带须由上游提供帧目录。本文所有数值均在 `Praeludium in D minore——Flos inter paginas positus` 上实测；换曲需重跑映射。

## 零、Scope（先读这条，它决定你能交付什么）

**Scope:** 本仓库包含 DancingNotes 三维舞台及正式渲染编排入口。给定规范化事件、有效 mapC 和原始录音，可以生成带音频的正式视频；如需顶部谱带，还需另行提供谱带帧目录。DmP 的上游分析、排谱与谱带帧生成仍不在本仓库。

| 能力 | 状态 | 依据 |
|---|---|---|
| 用仓库自带样例渲染三维母版 | 已具备 | `src/score-data.json`、`public/score/score.svg` 等中间产物随仓库提供 |
| 换一首曲子，生成三维母版 | 可行，需重跑本文第 4.2 节 + 第五节 | 输入：MXL、MIDI、录音、标题；时长由录音决定（见 4.2.1） |
| 换一首曲子，生成三维正式视频 | 可行，需准备规范化事件、通过门禁的 mapC 和原始录音 | 由 `pipeline/DancingNotes/scripts/render_final.py` 串联门禁、渲染、合成与探测 |
| 换一首曲子，生成带谱带的完整成片 | 有条件 | 还需外部 DmP 产出的谱带帧目录，并通过 `--frames` 传入 |

**给 agent 的硬约束：**

1. 不要在本仓库里搜索 DmP 的脚本（`analyze.py`、`align\*.py`、`build_score.py`、DmP 版 `render_frames.py`、`credits_data.js`）——它们不存在。第 4.1 和 4.3 后半是**存档**，只用来理解上游谱带的构成，**不可执行**。正式成片使用第 4.4 节的 `render_final.py`。
2. `npx remotion render` 只产出静音三维母版；正式带音频视频走第 4.4 节 `render_final.py`，不要自行拼接母版与录音。
3. 换曲先按第 4.2 节 + 第五节准备规范化事件和标定，再用第 4.4 节正式渲染入口。**不要**从第一节或第二节里找脚本路径。

## 一、环境

下表按**换曲流程实际需要**列，不再沿用上游实验环境的那一套：

| 项 | 是否必需 | 说明 |
|---|---|---|
| Node | 必需 | 22.x（实测 v22.14.0）；老 Node 如 v6 不能用，装 Node 22 并放到 PATH 最前 |
| npm 依赖 | 必需 | `npm install` 一次；锁定 `verovio 6.3.0`、`remotion 4.0.518`、`three 0.180.0`（见 `package.json`） |
| Python | 必需，但**只用到标准库** | 3.10+；`read-music.py` 用 `pathlib/argparse/zipfile/xml.etree/struct/json`，`_build_voicealign.py` 用 `json/pathlib/statistics/collections`。**不需要 venv，不需要 music21 / verovio / librosa / numpy / partitura** |
| ffmpeg + ffprobe | 正式成片必需 | `render_final.py` 调用 `mux.py` 合成并用 `ffprobe` 验证音视频流；三维静音母版渲染本身不用它们。日常通过正式入口调用，不手写 ffmpeg 命令 |
| Chrome | 必需（自动） | 由 Remotion 首次下载到 `node_modules\.remotion\chrome-headless-shell`；`engrave` 步骤不需要，但 `note-geometry.mjs` 一调用就会触发下载 |
| Edge | 不需要 | 仅上游 DmP 的 CDP 截图用，本仓库换曲流程不涉及 |

历史实验期的 `verovio/music21/librosa/numpy/scipy/numba/partitura/parangonar` 属于 DmP 上游，**不要按那张表去建 venv**。

约定：`npm.cmd`/`npx.cmd`（禁 `npm.ps1`）；先 `$env:PATH="$node;$env:PATH"`；渲染前 `TEMP/TMP` 指到项目内；装包用 `--registry=https://registry.npmmirror.com`。

## 二、项目结构

**A. 仓库自带、clone/ZIP 后立刻存在**（换曲时只需要在这里找脚本）：

```
pipeline\DancingNotes\
  src\MusicScoreVisualizer.tsx        场景/材质/Performer/Trail/星芒/后期
  src\performance.ts                  起落、轨迹、ring（无状态纯函数）
  src\compositions.tsx                帧数 = ceil(musicDuration×fps) + INTRO_FRAMES（自动跟随数据）
  src\config.ts settings.json         fps / introFrames / scoreScale / 全部视觉参数
  src\voiceColors.ts                  唯一声部色源
  src\score-data.json                 样例正式数据（1,181 事件 + camera 关键帧）
  scripts\read-music.py               MXL + MIDI → analysis（写 @id，见 4.2）
  scripts\engrave.mjs                 Verovio（npm 包）排单行谱 → page-N.svg
  scripts\note-geometry.mjs           SVG 符头坐标 → geometry json（要 Chrome）
  scripts\_build_voicealign.py        定稿对齐：逐声部加权 DP → 候选 score-data
  scripts\regression.test.mjs         运动核心回归测试（npm test）
  scripts\legacy\                     已归档实验脚本，**不是入口**
  public\score\score.svg              样例谱面纹理（单页单行）
```

**B. 换曲过程中才会生成的文件**（一开始**不存在**，不要因为它们缺失就判断仓库不完整）：

```
  output\analysis\music-analysis.json  第 1 步产物
  output\analysis\identified.musicxml  第 1 步产物（带 @id）
  output\engraved_line\page-1.svg      第 2 步产物
  output\geometry_line.json            第 3 步产物
  src\score-data.voicealign.json       第 4 步产物（候选，需人工核对）
  public\score\piano.wav               录音转码产物，见 4.2.1
```

`examples\praeludium\` 里的 `Praeludium.musicxml / .mid / .mp3` 是**样例素材**，属于 A 类，随仓库提供。

上游 DmP（`analyze.py`、`build_score.py`、DmP 版 `ribbon.html`、`render_frames.py`）**不在本仓库**；第 4.1 节仅为存档说明。本仓库的正式视频渲染入口见第 4.4 节。

## 三、定稿参数

**画布与时间**：1920×1080、60fps、`INTRO_FRAMES=5`。
3D 帧 0 = 音乐 −5/60s，帧 5 = 音乐 0s；DmP 帧 0 = 音乐 0s。
正式合成由第 4.4 节的 `render_final.py` 编排，底层统一调用 `pipeline/DancingNotes/scripts/mux.py`：PNG 序列从帧 0 起与母版逐帧对齐，音频延迟由 `settings.json` 的 `introFrames / fps` **自动推导**（当前 `5/60 = 83 ms`），不要手填。

**声部配色**（`voiceColors.ts`）

| 键 | 色值 | 名称 |
|---|---|---|
| `1\|1` | `#e8c686` | 香槟金（高音） |
| `1\|2` | `#c4964f` | 古铜金（中音） |
| `2\|5` | `#4f7dc4` | 灰蓝（低音） |
| `2\|6` | `#88a7d7` | 淡钢蓝（次低） |

**球体**：`sphereGeometry(0.0955)`，白混 `0.10`，亮度倍率 **落地 1.28 / 其他 1.02**（>1.5 三通道饱和变白）。

**星芒**：`<mesh position={[0,0.004,0]} rotation={[-π/2,0,0]}>` + **`planeGeometry(1,1)`**（原位 1×1，不要再写 0.62/0.82——那组数字从未生效），
凹曲线四芒贴图（竖 116px / 横 74px），`opacity 0.72 × sparkle`，生命周期 **0.95s**，衰减指数 **0.85**；
触发 `velocity ≥ 72 且 duration ≥ 0.26`，判定对象必须是**刚落地的那个音**（`motion.departing ? motion.from : motion.to`）。

**运动（定稿值，`src/performance.ts`）**

| 项 | 值 | 说明 |
|---|---|---|
| x/z | 三次 Hermite（端点切线 = 邻音中心差分） | 曲线会轻度离开弦 |
| 弧高 | `4·h·u·(1−u)`（**抛物线**） | 端点斜率 4 → 有"起跳/落地"感；不要用四次 `16h·u²(1−u)²`（端点斜率为 0，看起来是"飘"） |
| 跳高 | `0.27 + min(0.13, 0.045·弦长)` × `clamp(间隔/0.22, 0.18, 1)` | 峰值 ≈ 0.27–0.40 |
| 切线限幅 | `TANGENT_LAMBDA = Infinity`（关闭） | 1.5 会影响 13.5% 节点，视觉差异 0.00–0.01%，不采用 |
| 和弦合并 | `CHORD_WINDOW_SECONDS = 0`（关闭） | 0.020 会把同列 2–20ms 的音并成一个落点，落点 1139→1000，弹跳明显变少 |

**尾迹**：一次生成的相机对齐三角带（64 采样、2 顶点/点、逐顶点 RGBA），
宽 `0.022×(0.12+0.88·smoothstep(u))`，alpha `0.8·smoothstep(u)^1.3·atten`，
`atten = 1/(1+0.12·max(0,n−8))`；断点由 `jumpInside`（区间事件边界 + ε 探针）判定，**不是**采样点距离 >0.45。

**场景**：背景 `#0c0a09`，雾 `[26,78]`，半球光 `['#ffe9c9','#3a2b1c',0.55]`，纸面 `#f2e2c4`，exposure `1.04`，cameraDistance `0.95`。

**谱带**：`#band` 高 259px（24%），`filter: sepia(.22) saturate(.92) brightness(1.16) contrast(1.05)`，播放线 `#b58a56` 2px，径向 + 上下线性 `mask-image`。

## 四、完整流程

### 4.1 DmP 上游（**存档，不可执行**：这些脚本不在本仓库）

以下命令只用于说明成片是怎么来的。仓库里没有 `analyze.py` / `align\` / `build_score.py`，在本仓库执行必然失败——需要的话只能去 DmP 原项目获取。

```powershell
$py = "<你的 venv>\Scripts\python.exe"   # 换成自己建的那个 venv
cd DmP
$env:TEMP="$PWD\out\tmp_fresh"; $env:TMP=$env:TEMP   # music21 缓存必须落可写目录
# manifest.json 里写 score / audio / structure / audio_duration_sec
& $py -X utf8 analyze.py <谱>.musicxml
& $py -X utf8 align\align.py --movement 1
& $py -X utf8 align\align3.py 1 --guide align\m1_measures.json --out align\v3 --improved
# 空小节会破坏时间严格递增：手工把尾部小节时刻写成递增（如 116.03→117.60→119.17→119.97→120.27）
$env:TIMEMAP="off"   # 跳过按旧小节表算的 ssv 指纹检查
& $py -X utf8 demo\build_score.py --movement 1 --range 1-<末小节> --out demo\build
```

`build_score.py` 必须加 `"svgViewBox": True`（上游当时用 Verovio 6.4.1，默认不给外层 viewBox，否则播放页坐标全错）。

### 4.2 DancingNotes 素材（**换曲的正规入口**）

在 `pipeline\DancingNotes\` 下按顺序执行。每一步的产物是下一步的输入，跳步必失败。

```powershell
# 0. 前置：Node 22 + npm install；Python 3.10+（两个 .py 只用标准库）；Chrome 在第 3 步首次自动下载（约 150 MB）
#    engrave.mjs 用 npm 的 verovio 6.3.0（package.json 锁定），与 Python 的 verovio 包无关
cd pipeline\DancingNotes

# 1. 解析谱面与演奏 —— 只吃 MXL（zip + META-INF/container.xml），普通 .musicxml 先打成 .mxl
#    产物：output\analysis\identified.musicxml（给每个音符写入 @id="m<小节>n<序号>"）
#          output\analysis\music-analysis.json（score.notes / midi.events）
python scripts\read-music.py <曲>.mxl <曲>.mid output\analysis

# 2. 排单行谱 —— 脚本内已固定 scale:40 pageWidth:30000 pageHeight:900 breaks:'none' svgViewBox:true
#    产物：output\engraved_line\page-1.svg（单行谱应为 1 页；出现 page-2 说明触发了换行，见第八节）
node scripts\engrave.mjs output\analysis\identified.musicxml output\engraved_line

# 3. 量符头坐标 —— 内部用 @remotion/renderer 的 openBrowser('chrome')，此处就会下载 Chrome
#    产物：output\geometry_line.json（{width, height, notes:{ "m1n0": {x,y}, ... }}）
node scripts\note-geometry.mjs output\engraved_line\page-1.svg output\geometry_line.json

# 4. 音符→演奏对齐（详见第五节）
#    产物：src\score-data.voicealign.json —— **候选文件，不覆盖 score-data.json**
python scripts\_build_voicealign.py

# 5. 谱面纹理换成本曲
Copy-Item output\engraved_line\page-1.svg public\score\score.svg

# 6. 人工核对候选后，才替换正式数据（第 4 步会打印覆盖率/残差/列倒退）
Copy-Item src\score-data.voicealign.json src\score-data.json

# 7. 渲染三维母版
npx.cmd remotion render src/index.ts MusicScoreVisualizer out.mp4 --muted --gl=angle --bundle-cache=false
```

**三条硬前提**（`read-music.py` 会直接 assert 失败）：

- 只支持**单钢琴声部**（`len(part)==1`）；多声部谱面需要先拆分。
- 单行谱、单页 SVG；`system` 固定为 0。
- 谱面纹理宽高来自 `geometry_line.json`，会被 `_build_voicealign.py` 写进数据，不需要手改。

### 4.2.1 录音与时长（两条容易漏的口径）

**录音 → `public\score\piano.wav`。** `02_install.bat` 只对**样例**自动化，它把源文件硬编码成 `..\..\examples\praeludium\Praeludium.mp3`。换曲没有脚本会自动换上你的录音，必须手工转：

```powershell
ffmpeg -v error -y -i <新录音>.mp3 -ar 48000 -ac 2 -c:a pcm_s16le public\score\piano.wav
```

格式照抄：48 kHz / 立体声 / pcm_s16le。放置路径也固定——`_build_voicealign.py` 里写死了 `audioPath: "score/piano.wav"`（相对 `public\`），改路径就改那处常量，`settings.json` 里没有这个项。

**`musicDuration` 不从任何数据里读。** 它既不由 `music-analysis.json` 推出，也不由 ffprobe 读出，就是脚本里写死的 `120.45`，必须人工填成新录音的时长（秒，两位小数）。

**时间基准是绝对的。** 事件时间保留 MIDI/录音的原始原点，**不减首事件时间**；`t0` 以 `audioLeadIn` 写出，含义是「首事件在原始时间轴上的位置」，不是合成时要再叠加的延迟。合成因此由 `scripts/mux.py` 统一处理：音频延迟恒为 `introFrames / fps`，除此之外不再有任何按曲子计算的裁剪量。旧数据没有 `timeBase` 字段，属于归一化口径（首事件 = 0）；重新生成会整体前移一个 `audioLeadIn`，两套数据不要混用。BWV 578 的对照：减 t0 时画面比声音早 0.518 s，改绝对时间后首音差 17.5 ms（mp3 编码器预填充，1 帧内）。

**为什么音频不参与渲染、却仍必须对齐：** 母版用 `--muted`，音轨不进入渲染；但 `musicDuration` 决定 `durationInFrames = ceil(musicDuration×fps) + INTRO_FRAMES`（`src\compositions.tsx:9`）。填错一秒，母版长度就和录音对不上，别人拿母版合成时会整体错位。

**验证口径（不要用"和录音只差 1 帧"去量）：** 母版时长 = `durationInFrames / FPS`，其中 `durationInFrames` **包含入场帧**，因此必然比录音长 `INTRO_FRAMES` 帧左右。以样例核对：`120.45×60 = 7227` → `ceil = 7227` → `+5 = 7232` 帧 → `7232/60 = 120.5333 s`，比录音 120.45 s 多 5 帧（≈83 ms），**这是正常的**。

正确判据（对称处理正负偏差）：

```
abs((durationInFrames − INTRO_FRAMES) / FPS − 录音时长) ≤ 1 / FPS
```

理论上 `ceil` 只产生 `[0, 1/FPS)` 的正误差，但验收时用绝对值更稳：实现变化或测量误差都可能让偏差落到负方向，单向不等式会漏判。先扣掉 5 帧入场再比；直接比 `durationInFrames/FPS` 会永远差 5–6 帧，误判成"时长错了"。

### 4.3 渲染（第一段可执行；第二段是 DmP 谱带，**存档，不可执行**）

```powershell
$env:TEMP="$PWD\output\tmp"; $env:TMP=$env:TEMP
npx.cmd remotion render src/index.ts MusicScoreVisualizer output\silent_full.mp4 `
  --muted --concurrency=2 --codec=h264 --crf=17 --gl=angle --bundle-cache=false
```

上面这条是本仓库可执行的渲染命令，产物 `output\silent_full.mp4` 就是三维母版。

**以下为 DmP 谱带逐帧截图，存档，不可执行**（`render_frames.py`、`ribbon.html` 不在本仓库）：

```powershell
cd ..\DmP
$env:DMP_FPS="60"; $env:DMP_ALPHA="1"; $env:TEMP="$PWD\out\tmp_fresh"; $env:TMP=$env:TEMP
& $py -X utf8 demo\render_frames.py --data build/data.js --page ribbon.html `
  --t-start 0 --t-end 120.45 --frames demo\frames_ribbon_full --out demo\ribbon_full.mp4
```

注意：`render_frames.py --page` 会读 `demo\credits_data.js`，不存在会崩——先放一个 `window.CREDITS = {refs:[]};`。

### 4.4 正式渲染入口（`pipeline/DancingNotes/scripts/render_final.py`）

日常完整渲染使用项目根目录的 `pipeline/DancingNotes/03_render.bat`，传入四个位置参数：

```powershell
03_render.bat <EVENTS.json> <MAPC.json> <AUDIO.wav> <OUT.mp4>
```

四个参数依次是规范化事件、已通过验收的 mapC、原始录音和目标视频路径。需要叠加谱带时，可直接调用 `render_final.py` 并额外传 `--frames <谱带帧目录>`；普通三维视频不传此项。也可直接调用入口：

```powershell
python scripts\render_final.py --events <规范化事件.json> `
  --mapc output\calibration\mapc.json --audio <录音.wav> --out <成片.mp4>
```

入口按顺序执行以下门禁与步骤；任一步失败都会以退出码 2 结束，不报告成功，也不会留下可误认为本次成片的旧输出：

1. `prepare_render_data.py` 检查证据与时间映射，生成 `src\render-data.json`
2. `verify_render_bundle.py` 重算 SHA-256，验证数据与 manifest 绑定
3. Remotion 构建时由 `remotion.config.ts` 再校验哈希
4. 调用 `mux.py` 合成；音频只读，不裁剪
5. `ffprobe` 检查最终文件同时包含有效视频流和音频流

**覆盖提醒：**入口会先清除目标位置已有的旧成片和默认 master 文件，再开始运行。请为 `OUT.mp4` 选择新路径，或先备份需要保留的同名文件。它不会清除事件、mapC、录音或谱带帧输入。

### 4.5 合成步骤（由正式入口调用：`scripts/mux.py`）

`mux.py` 是底层合成实现，由第 4.4 节的正式入口调用；日常使用不要直接调用它，也不要绕过门禁手写 ffmpeg。它负责谱带帧叠加（帧 0 与母版对齐）、音频延迟（`introFrames/fps`，不手填）和视频不足时冻结尾帧补足；拒绝 `afade`/`atrim`/`atempo`/`-t`/`-shortest` 等会改动音频的参数，并在合成前后校验源音频 SHA-256。

正式入口默认生成带录音的三维视频；提供 `--frames` 时再叠加谱带帧。谱带分析和帧目录生成仍由仓库外的 DmP 上游负责。

### 4.6 可选谱带扩展（`extensions/score-ribbon/`）

主流程交付的是**三维母版**（`--muted`）。要让成片带上顶部滚动谱带，用仓库内的可选扩展，不要把谱带塞回主链路：

```powershell
cd extensions/score-ribbon
$env:DMP_ALPHA = "1"; $env:DMP_FPS = "60"
python render_frames.py --page ribbon.html --data build/data.js --frames frames
```

数据契约（`build/data.js` 里的 `window.SCORE`）：

| 字段 | 含义 | 谁用 |
|---|---|---|
| `svg` / `timemap` | 单行谱与事件时间 | 谱带渲染 |
| `clipEnd` | **播放器停止点**，故意少一个小节 | 播放页，不可当渲染终点 |
| `renderEnd` | **谱面覆盖终点**，由数据端按最后一个小节结束时刻计算 | 谱带渲染 |

三条硬规则：

1. `render_frames.py` 默认只认 `renderEnd`，缺失直接报错；旧数据须显式 `--allow-legacy-clip-end`，且不得写回 `clipEnd`
2. `renderEnd` 必须覆盖最后一个小节的**完整时值**，不是最后一个音符的起音
3. 谱带帧与母版逐帧同源（两者帧 0 都对应音乐 `−introFrames/fps`）；正式成片走第 4.4 节入口，不手填延迟

已知坑：**没有 `viewBox` 的谱面**会让 `SCALE = 200 / VBH` 得到 `Infinity`、宽高变 `NaN`、整张谱面不渲染；`ribbon.html` 已回退到读 `width/height` 属性并加了有限性检查。把 `clipEnd` 当渲染终点用，会丢掉最后两小节（BWV 578 实测差 8 秒）。

## 五、音符 → 演奏时间的对齐（`scripts\_build_voicealign.py`，定稿）

**这是全片最容易出错的一步。** 做错的表现不是数值难看，是球在谱面上"往回飞"。

```powershell
python scripts\_build_voicealign.py      # 无命令行参数，全部路径相对 pipeline\DancingNotes\
```

### 5.0 真实接口（照抄，不要猜）

| 项 | 值 |
|---|---|
| 入口 | `scripts\_build_voicealign.py` |
| 参数 | **无**。`ROOT = Path(__file__).resolve().parents[1]`，即 `pipeline\DancingNotes\` |
| 输入 1 | `output\analysis\music-analysis.json`（第 4.2 节第 1 步产物） |
| 输入 2 | `output\geometry_line.json`（第 4.2 节第 3 步产物） |
| 输入 3 | `src\score-data.json`（**仅用于末尾打印新旧差异**，新曲目下这段对比无意义） |
| 输出 | `src\score-data.voicealign.json`（候选，**不覆盖** `score-data.json`） |
| 副作用 | 无。不改输入、不改运动参数 |

输出字段：`title / subtitle / composer / svgPath / audioPath / width / height / musicDuration / events / activations / camera`，`events` 每项含 `time, x, y, staff, voice, pitch, velocity, duration, scoreId, kind, system, eventId`。

另有两个时间轴元数据：`timeBase`（新数据为 `"absolute"`；缺省表示旧的归一化口径）与 `audioLeadIn`（首事件在原始时间轴上的位置，仅供核对，不参与合成计算）。

**换曲参数走命令行**（不再手改脚本里的数字）：`--duration <音频时长秒> --title "<曲名>" --composer "<署名>"`，缺省值是样例曲。时长同时决定视频帧数与相机关键帧上界，但「覆盖时长 ≠ 镜头合适」——新曲目没有旧 camera 可沿用，生成后必须单独审一遍镜头运动（见 5.4）。

另有一处 `"system":0` 是单行谱的结构假设，不要"顺手改成 1"——数据层没有分系统的能力（见第八节）。

### 5.1 定稿算法：拍组保序 + 组内按音高配对

2026-12-07 起，`_build_voicealign.py` 不再逐音符对齐，改为**拍组级**：

```python
# 1) 谱面按 (measure, beat) 分组；MIDI 按时间聚类成发声组（相邻事件间隔 <= 40ms 算同组）
# 2) 组与组之间做保序 DP：得分 = 组内同音高音符数 × (1 - |t_group - pred| / W)
#    W_SEED=0.60（首轮锚点粗）→ 用首轮结果重建锚点 → W_FINAL=0.35（次轮）
# 3) 组内按音高一一配对，不要求 MIDI 触发顺序与谱面书写顺序一致
# 4) 受约束救援：DP 跳过的音，在同拍预测时间 ±0.15s 内找未占用、同音高、
#    且不越过前后已匹配组的事件
```

- **锚点**：`(measure, beat)` 收集**全部**匹配时间后取**中位数**，再迭代一轮。
- **MIDI 事件全局唯一**：两条路径共用一个 `used` 集合，一个 note-on 只配一个音符。
- **组内无序**：同一瞬间的落点没有「先后」，组内顺序不进入约束。
- **未匹配如实保留**：写入 `output/analysis/unmatched-notes.json`，不伪造事件。
- **自检输出**：覆盖率、残差 P50/P90/P95/max、各声部跨拍时间倒退、scoreId 唯一性；覆盖率 <90% 时打印显著警告。

### 5.2 为什么旧的逐音符保序会掉音

旧版把某个声部的谱面音符按 `(measure, beat)` 排序，与全部 MIDI 事件做**逐音符保序 DP**。问题在于：**它把「谱面书写顺序」当成了「演奏先后顺序」。**

同一拍的和弦，MusicXML 里按书写顺序排列，MIDI 里每个音的 note-on 时刻却可以相差 5–20 ms，而且先后与书写顺序无关。实测：

```
第 1 小节第一拍   谱面书写：77 → 81 → 86
                  MIDI 触发：86(0.493s) → 77(0.502s) → 81(0.502s)
```

DP 先给 77、81 配上 0.502 的事件，轮到 86 时只能找 ≥0.502 的事件——86 在 0.493，被判「顺序冲突」直接丢掉。

在 1339 个谱面音符、1332 个 MIDI note-on 的实测曲目上：

| 做法 | 事件数 | 覆盖率 | 缺音中「手边就有未用同音高事件」的比例 |
|---|---|---|---|
| 旧：逐声部逐音符保序 DP | 1181 | 88.2% | 169 个缺音中 136 个（80%） |
| 新：拍组保序 + 组内配对 | **1314** | **98.1%** | 25 个缺音 |

**覆盖率不是越高越好。** 错误落点比没有落点更糟：没有落点诚实地表示数据缺失，错误落点会破坏音乐与画面的对应。因此剩余音符一律如实保留、不强行就近匹配。

### 5.3 定稿结果（实测曲目：`song and smile`，1339 音符 / 1332 MIDI note-on）

```
事件 1314 / 谱面 1339（98.1%），未匹配 25 个（如实保留，不做假匹配）
残差 P50 2.3ms / P90 11.4ms / P95 15.9ms / max 69.3ms
按声部 1|1 520、1|2 165、2|5 565、2|6 64
跨拍时间倒退 0；MIDI 重复分配 0；同拍同音高歧义 0
每个事件时间都能在 MIDI 里找到同音高、同 tick 的 note-on
```

覆盖率上限由素材决定（MIDI 只有 1332 个 note-on，谱面 1339 个音），理论最高 99.5%；剩余 25 个不再扩大窗口强配。

### 5.4 相机

**做样例数据修复时**：必须沿用上一版 camera 数组，不要用新数据重算。事件分布改变会让相机 x 最大偏 30.6 单位、y 偏 7.2，把数据修复和镜头变化混在一起。

**换新曲时**：没有旧 camera 可沿用，`_build_voicealign.py` 会按 0.5s 间隔、以 ±1s 内事件 x 的中位数生成一条。这条只是"跟着音符走"的基线，不保证构图；生成后先在 Remotion Studio 里过一遍全片，确认镜头没有长时间停在一角或频繁横向抽动，再决定是否调参数。

**曲终镜头开关（`CAMERA_TAIL_HOLD`，脚本顶部常量）**

曲子结束到视频结束之间有一段没有音符的空窗（BWV 578 实测约 7 s）。这段窗口怎么处理，由开关决定：

| 值 | 行为 | 结果 |
|---|---|---|
| `True`（默认） | 窗口内无事件时**保持上一个机位** | 镜头停在最后一小节；需要纸尾配合，否则末端之外是空场 |
| `False` | 旧行为：回落到 `events[0].x` | 曲终镜头被一把**甩回第一小节**——在 BWV 578 上，`t=184` 那一帧拍到的是开头第一小节，不是结尾 |

开关只影响尾部采样，曲中每一帧的结果与旧版逐字节相同（`lastx` 只在窗口有事件时更新）。

配套的**纸尾**是数据字段 `paperTail`（SVG 单位，`_build_voicealign.py` 的 `data` 里写，BWV 578 用 `1200`）：把纸面纹理画布和纸面几何一起加宽，最后一个小节之后就是一列空白的纸。**缺省不写 = 0 = 场景与原来完全一致**，所以纯样例工程不受任何影响。

注意别用"再加一块纯色平面"的方式补纸尾——同一光照下，贴图材质与纯色材质叠出来的颜色不一样，交界处会出现一条明显的色差斜线（实测可见）。必须是同一张纹理、同一块几何。

自查两条：
- 相机尾部关键帧应当彼此相等（BWV 578：`t=186.0/186.5/187.0/187.5` 全是 `x=14903.47`）；相邻帧跳变应在百像素量级，出现数千像素的跳变就是回跳没关掉或数据没重建。
- 结尾抽一帧：纸面应一直铺到画面外；若看到大片空场，先查 `paperTail` 有没有写进 `score-data.json`，再查场景是否用了带纸尾的版本。

### 5.5 输出

`events/activations`（`system: 0`）、`musicDuration`、camera 关键帧（0.5s 间隔），写入 `src\score-data.voicealign.json`。**渲染前必须手动复制到 `src\score-data.json`，否则渲染的还是旧曲数据。**

## 六、踩过的坑

1. **谱面整片空白** → Verovio（**上游实验期为 6.4.1；本仓库 npm 包定版 6.3.0**）外层无 `viewBox`、内层无宽高 → `svgViewBox:True`；仍不适配「单系统」版面，最终自写 `ribbon.html`（只平移 + 染色）。
2. **球体发白** → `multiplyScalar(1.9)` 三通道饱和 → 降 1.28/1.02。
3. **星芒不可见** → ① 判定用了 `motion.to`（连奏时指向下一个音）；② 射线 5px 半宽缩放后被抗锯齿抹平。
4. **十字像贴纸** → `Sprite` 永远正对相机 → 改 `mesh+plane`，`rotation=[-π/2,0,0]` 共面。
5. **星芒生硬** → 0.42→0.95s，指数 1.6→0.85。
6. **尾迹折断/翻面** → 5 段 Tube 拼接 → 单条三角带 + 侧向量符号继承。
7. **空小节时间轴非递增** → 手写递增时刻。
8. **music21 缓存被沙箱拒** → TEMP 指项目内。
9. **JSON BOM** → `[System.IO.File]::WriteAllText(..., UTF8Encoding($false))`。
10. **`npm run render` 复用旧包** → 一律 `npx ... --bundle-cache=false`。
11. **沙箱 EPERM: spawn** → 渲染要完整权限 + TEMP 在项目内。
12. **`.musicxml` 直接喂 read-music** → `BadZipFile`，必须先打成 MXL。
13. **球在谱面上往回飞（折返）** → 先查对齐，不要先改插值。实测 51 处后退全部来自匹配错误：全局单序列 DP 跨声部强制保序 + 兜底匹配不限 used。改成逐声部加权 DP 后降到 7 处（均在 2|5）。
14. **锚点被字典覆盖** → `{(m,b): time}` 只留最后一个，同拍和弦的声音会丢；必须收齐取中位数。
15. **兜底匹配不限顺序** → 近同时的音（2–20ms）会各自抢"最近的同音高事件"，把 DP 建好的顺序搅乱；55 处倒退全部来自这一步。
16. **以为改弧高形状能换弹跳感** → 抛物线↔四次曲线峰值相同，只差起落 1–2 帧，实测逐帧差异 <0.7/255，肉眼无法分辨。要"跳得明显"只能改**跳高**，不能只改形状。
17. **相机跟着数据变** → 换数据后必须显式沿用旧 camera，否则整体构图偏移，A/B 全部失真。（**仅样例数据修复场景**；换新曲没有旧 camera 可沿用，见 5.4）

## 七、验证方法

- **帧号**：`frame = t×fps + INTRO_FRAMES`；t=2.100s → 帧 131。
- **Alpha**：读 PNG `mode` 与 alpha 统计（非零像素数、max），不看 CSS。
- **逐帧扫描**：`ffmpeg -vf scale=480:270` 抽全帧，统计亮度均值/逐帧差/近白占比。
  ⚠️ 本文件此前的「亮度 72.8–80.5」是**换金蓝配色之前**测得，配色与倍率改动后**未复测**；下一版必须先重跑再引用。
- **ffprobe**：宽高/帧率与配置一致；时长按 4.2.1 的口径核对（先扣 `INTRO_FRAMES`，再与录音比，差 ≤1 帧）。
- **音频唯一性**：只用一次录音；合成走 `scripts/mux.py`（延迟由 `introFrames/fps` 推导），不要用 DmP 自带混音的 mp4

## 八、已知边界

**排谱形态固定为单行单页。** `engrave.mjs:10` 的参数是 `pageWidth:30000, pageHeight:900, breaks:'none', svgViewBox:true`；数据层 `system` 恒为 0。样例谱面纹理为 **9530×327**。

- 单页 SVG；多页需拼接并同步变换坐标（未做）。
- 声部来自 MusicXML `<voice>`；换曲必须重跑映射。
- **覆盖率 98.1%（1314/1339）**：25 个音符找不到可信对应，如实标记未匹配、不做假匹配（清单在 `output/analysis/unmatched-notes.json`）。画面表现为这些音符没有落点，未设计"静态显示"方案。仓库内随附的样例 `score-data.json` 仍是旧算法（88.2%）产物，重跑第 4 步即可更新。
- **2.5s 处保留一处折返**：两个音符相隔约 11ms、谱面位置相距约 0.72 列，属于音符时间与谱面几何本身的关系，逐声部对齐未改变其时间关系。定性为运动表现，不再修改数据去消除。
- 逐声部匹配的前提是 `music-analysis.json` 的 `staff/voice` 正确；MIDI 数据只有 `track=1 / channel=0`，没有声部信息，声部归属完全依赖谱面。
- 4K/60 未验证；定稿 1080p60，成片 120.45s。
- **地面尺寸跟谱纸走。** 场景地面横向取 `max(1000, 2 × (width×scale − 22 + 58))`，纵向固定 1000。样例谱纸 381 单位时仍为 1000（几何不变）；BWV 578 的 599.5 单位会扩到 1271——不扩的话，曲尾镜头走到 x≈596 会看到地面边缘之外的空场（实测大片纯黑）。

### 长曲目的单行谱宽度风险（**风险推断，不是已知故障**）

- 谱面高度固定 900，**宽度随曲目内容线性增长**；`breaks:'none'` 表示不会自动换行。
- WebGL 有 `MAX_TEXTURE_SIZE`，由设备决定（常见 8192 或 16384）。超过上限时纹理通常无法正常上传，表现为纸面贴图缺失、整块发黑或渲染直接报错。
- **未实测**：多长的曲子会超过某台机器的上限、超限时的确切报错形态，都没有验证过。样例 120.45 s / 9530 px 远低于常见上限，但**不构成对长曲的保证**。
- Agent 自查（`engrave` 之后、渲染之前做）：若 `output\engraved_line\` 出现 `page-2.svg` 及以上，或 `output\geometry_line.json` 的 `width` 接近设备 `MAX_TEXTURE_SIZE`，按"当前流程不支持"处理，不要硬渲。
- 超限后的出路（均未实现）：多行排谱、分页渲染后拼接、按时间分段渲染再合成。

## 通用化执行纪律（v1.0，2026-12-08；2026-12-10 按可读记录重建）

本仓库已进入「通用化」阶段：任何 agent 接手先读本纪律，细则见仓库 `docs/stage-a-audit.md`、`docs/stage-b-plan.md`。

1. 先审计、后设计；先审方案、后改代码。方案未获批不得实施。
2. 最小改动：一次只解决一个问题，不改冻结算法、不放宽门禁、不动 1251 产物。
3. 证据分层：事实（有文件/日志/行号）、推断、假设、未知；禁止把推断写成事实、把渲染成功写成音画同步正确。
4. 阶段冻结：A 调查 → B 上游参数化 → C provenance → D 双模式契约 → E 完整入口 → F 多曲目验证；上一阶段未 PASS 不得进入下一阶段。
5. 不覆盖原始素材；不通过改素材解决同步问题；不改写 `score-data.json`/`render-data.json` 等冻结数据，除非方案明确授权。
6. 改完必须给：逐文件 diff、测试命令与真实输出、回归影响、未完成项、风险、明确裁决（PASS/FAIL/BLOCKED/PARTIAL）。
7. 未经授权不得 commit、push 或清理工作区。
8. 同源优先：若音频确由同一 MIDI 导出，斜率必须锁 1.0，只按开头起音对齐；异源（演奏/转写）才允许全曲标定，且不得在 valB 上拟合。


## 自主推进纪律（强制，2026-12-10，用户明确要求）

**本项目的不足就是你的任务。能力范围内的问题自己修完，不要停下来让用户一个一个说「继续」。**

1. **缺陷自查自修**：成片空白段、纹理接缝、门禁误判（如 Verovio 的 `<tie type="stop">` 被当成未匹配符头）、`staticFile()` 因绝对路径抛错这类可定位、可复现、可验证的工程缺陷，属于执行阶段的份内工作，直接修到通过验证再交付。
2. **只在这三种情况下停**：(a) 缺只有用户能给的素材/规格；(b) 需要不可逆或高成本操作且无既有授权；(c) 同一问题已用两条真正不同的技术路线仍失败。
3. **换路线而不是换措辞**：外层 `viewBox` 裁剪不出内容 → 改裁剪内层 `definition-scale` 的 viewBox；音频绝对路径被 `staticFile()` 拒绝 → 放进 `public/` 用 webPath。禁止用近义参数重试同一条路。
4. **与上文治理规则并存**：本纪律只覆盖「已批准方案内的实现与缺陷修复」；方案级变更、`score-data.json`/`render-data.json` 等冻结数据的改写、commit/push，仍按治理规则取得授权。
5. **交付前自证**：抽帧核对谱面与小球、ffprobe 核对流/时长、门禁脚本核对计数；结论只引用本次命令的真实输出。

一句话：**能自己做到的，不要停下来问；停下来只能是因为真的做不了，或者必须由用户定规格。**
