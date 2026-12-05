---
name: dancing-notes-gpu
description: 在 Windows 上把「二维同步谱带 + 三维音符舞台」合成为一部音乐可视化短片。含 DmP 对齐/排谱/透明 PNG 谱带、DancingNotes(Remotion/Three) 三维场景、声部金蓝配色、贴谱面四芒星、连续丝带尾迹、GPU(ANGLE) 渲染与 ffmpeg 单路音频合成。用于"3D 音符""谱面同步视频""音乐可视化"类需求。
---

# 音乐可视化双管线 · 定稿实操记录

两个渲染器：**DmP**（Python+CDP 出透明谱带 PNG）与 **DancingNotes**（Remotion+Three 出三维舞台），最后由 ffmpeg 合成，音频只加一次。本文所有数值均在 `Praeludium in D minore` 上实测；换曲需重跑映射。

## 一、环境

| 项 | 路径 / 值 |
|---|---|
| Node | `C:\Users\21420\.dsh\tools\node22`（v22.14.0；系统 Node 是 v6 不能用） |
| Python | `~/.dsh/skills/score-sync-guide/.venv`（verovio/music21/librosa/numpy/scipy/numba/partitura/parangonar） |
| ffmpeg | 9.0.2 |
| 浏览器 | Edge（DmP 截图）、Chrome Headless Shell（Remotion 首次自动下载） |

约定：`npm.cmd`/`npx.cmd`（禁 `npm.ps1`）；先 `$env:PATH="$node;$env:PATH"`；渲染前 `TEMP/TMP` 指到项目内；装包用 `--registry=https://registry.npmmirror.com`。

## 二、项目结构

```
DmP\                                  上层：同步谱带
  <曲>.musicxml  audio\  manifest.json
  out\<谱名>_structure.json            analyze.py 体检（小节/速度/play_order）
  align\m1_measures.json               逐小节 DTW → 三级对齐
  demo\build_score.py                  排单行 SVG + timemap → demo/build/data.js
  demo\ribbon.html                     透明谱带页（24% 高 / 羽化 / 古铜播放线）
  demo\render_frames.py                CDP 逐帧截图（DMP_FPS / DMP_ALPHA 开关）
  demo\frames_ribbon*\                 透明 PNG 序列

DancingNotes\                         下层：三维舞台
  src\MusicScoreVisualizer.tsx         场景/材质/Performer/Trail/星芒/后期
  src\performance.ts                   起落、轨迹、ring（已索引化）
  src\voiceColors.ts                   唯一声部色源
  src\settings.json                    fps / introFrames / exposure / cameraDistance
  scripts\read-music.py engrave.mjs note-geometry.mjs
  scripts\_build_line.py               本项目自建的映射脚本（不在上游仓库里，见第五节）
  public\score\score.svg  piano.wav
```

## 三、定稿参数

**画布与时间**：1920×1080、60fps、`INTRO_FRAMES=5`。
3D 帧 0 = 音乐 −5/60s，帧 5 = 音乐 0s；DmP 帧 0 = 音乐 0s。
合成时 PNG 序列延后 **5 帧**，音频 `adelay=83`。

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

**尾迹**：一次生成的相机对齐三角带（64 采样、2 顶点/点、逐顶点 RGBA），
宽 `0.022×(0.12+0.88·smoothstep(u))`，alpha `0.8·smoothstep(u)^1.3·atten`，
`atten = 1/(1+0.12·max(0,n−8))`，相邻采样距离 >0.45 才断开。

**场景**：背景 `#0c0a09`，雾 `[26,78]`，半球光 `['#ffe9c9','#3a2b1c',0.55]`，纸面 `#f2e2c4`，exposure `1.04`，cameraDistance `0.95`。

**谱带**：`#band` 高 259px（24%），`filter: sepia(.22) saturate(.92) brightness(1.16) contrast(1.05)`，播放线 `#b58a56` 2px，径向 + 上下线性 `mask-image`。

## 四、完整流程

### 4.1 DmP 上游（谱面 → 对齐 → 单行谱 + 时间表）

```powershell
$py = "C:\Users\21420\.dsh\skills\score-sync-guide\.venv\Scripts\python.exe"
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

`build_score.py` 必须加 `"svgViewBox": True`（Verovio 6.4.1 默认不给外层 viewBox，否则播放页坐标全错）。

### 4.2 DancingNotes 素材

```powershell
cd ..\DancingNotes
# read-music.py 只吃 MXL（zip + META-INF/container.xml）；普通 .musicxml 先打包
python scripts\read-music.py <曲>.mxl <曲>.mid output\analysis
node scripts\engrave.mjs output\analysis\identified.musicxml output\engraved_line
node scripts\note-geometry.mjs output\engraved_line\page-1.svg output\geometry_line.json
python scripts\_build_line.py
Copy-Item output\engraved_line\page-1.svg public\score\score.svg
```

`engrave.mjs` 的 options 必须改成单行：`pageWidth:30000, pageHeight:900, breaks:'none'`。

### 4.3 渲染

```powershell
$env:TEMP="$PWD\output\tmp"; $env:TMP=$env:TEMP
npx.cmd remotion render src/index.ts MusicScoreVisualizer output\silent_full.mp4 `
  --muted --concurrency=2 --codec=h264 --crf=17 --gl=angle --bundle-cache=false
```

```powershell
cd ..\DmP
$env:DMP_FPS="60"; $env:DMP_ALPHA="1"; $env:TEMP="$PWD\out\tmp_fresh"; $env:TMP=$env:TEMP
& $py -X utf8 demo\render_frames.py --data build/data.js --page ribbon.html `
  --t-start 0 --t-end 120.45 --frames demo\frames_ribbon_full --out demo\ribbon_full.mp4
```

注意：`render_frames.py --page` 会读 `demo\credits_data.js`，不存在会崩——先放一个 `window.CREDITS = {refs:[]};`。

### 4.4 合成

```powershell
ffmpeg -y -i $N\output\silent_full.mp4 -framerate 60 -start_number 0 `
  -i demo\frames_ribbon_full\%05d.png -i <录音>.mp3 `
  -filter_complex "[1:v]setpts=PTS-STARTPTS+5/60/TB[t];[0:v][t]overlay=0:0:shortest=1[v];[2:a]atrim=0:120.45,asetpts=PTS-STARTPTS,adelay=83|83[a]" `
  -map "[v]" -map "[a]" -t 120.45 -c:v libx264 -crf 16 -pix_fmt yuv420p -c:a aac -b:a 256k demo\final_full.mp4
```

（`-start_number 0` 与 `frames_ribbon_full\00000.png` 对应；写成 1 会整体错一帧。）

## 五、`_build_line.py` 的算法（脚本为本项目自建）

1. 谱面音符按 `(measure, beat)` 排；MIDI 事件按 `time` 排。
2. **LCS**：音高相等且时间单调的最长公共子序列。
3. 用匹配对的 `(measure*100+beat, time)` 线性插值出「拍→秒」映射。
4. **补配 ±1.5s**：同音高、未被使用的事件里取最近。
5. **复用 ±2s**：同音高重复时允许一个 MIDI 起音对应多个谱面音符（这一步才能补到 100%）。
6. 输出 `events/activations`（`system: 0`）、`musicDuration`、camera 关键帧（0.5s 间隔，x 跟随、y 取中位）。

实测：谱面 1339 个音 / MIDI 1332 个起音 → **1339 匹配**。

## 六、踩过的坑

1. **谱面整片空白** → Verovio 6.4.1 外层无 `viewBox`、内层无宽高 → `svgViewBox:True`；仍不适配「单系统」版面，最终自写 `ribbon.html`（只平移 + 染色）。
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

## 七、验证方法

- **帧号**：`frame = t×fps + INTRO_FRAMES`；t=2.100s → 帧 131。
- **Alpha**：读 PNG `mode` 与 alpha 统计（非零像素数、max），不看 CSS。
- **逐帧扫描**：`ffmpeg -vf scale=480:270` 抽全帧，统计亮度均值/逐帧差/近白占比。
  ⚠️ 本文件此前的「亮度 72.8–80.5」是**换金蓝配色之前**测得，配色与倍率改动后**未复测**；下一版必须先重跑再引用。
- **ffprobe**：宽高/帧率/时长与配置一致。
- **音频唯一性**：只用一次 mp3，`adelay=83`；不要用 DmP 自带混音的 mp4。

## 八、已知边界

- 单页 SVG；多页需拼接并同步变换坐标（未做）。
- 声部来自 MusicXML `<voice>`；换曲必须重跑映射。
- 谱面音符数 ≠ MIDI 起音数；三轮映射可补齐，但复用同一事件会产生同时刻重复落点。
- 4K/60 未验证；定稿 1080p60，成片 120.45s / 93.8MB。