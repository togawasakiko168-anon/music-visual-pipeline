# 可选谱带扩展（Score Ribbon）

把一段单行乐谱渲染成**透明的横向滚动谱带**，叠在三维舞台成片上。独立运行、独立交付：

- 主项目：三维舞台母版（`out.mp4`，`--muted`）
- 本扩展：透明谱带 PNG 序列（`frames/%05d.png`）
- 合成：可选步骤，用 ffmpeg 把两层叠起来并加音频

不改主项目任何代码，不依赖主项目的渲染管线。

---

## 1. 依赖

| 项 | 说明 |
|---|---|
| 浏览器 | Edge（默认路径 `C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe`），可用环境变量 `SCORE_RIBBON_BROWSER` 指向别的 Chromium |
| Python | 3.10+，**只用标准库**（WebSocket 直连 CDP，不需要 Playwright/Node） |
| 输入数据 | `build/data.js`（`window.SCORE`），由本仓库的 `build_data.py` 从 `pipeline/DancingNotes/src/render-data.json` 生成（时间口径 `audioSec`）。**本扩展不含排谱与对齐流水线**；上游 `score-sync-guide` 的 `build_score.py` 是独立历史工具，不再作为本项目正式谱带入口 |

> 为什么不自带排谱：排谱/对齐属于上游，自带一份会立刻产生版本漂移。这里只消费它产出的 `data.js`。

---

## 2. 数据契约

```js
window.SCORE = {
  svg: "<svg …>",          // 单行谱，宽度可能数万像素
  timemap: [{ on: [...], off: [...], qstamp: 0, tstamp: 0.0 }],  // tstamp 单位 ms
  clipEnd: 176.388,        // 播放器停止点：故意少一个小节，留给播放页展示后续谱面
  renderEnd: 184.438       // 谱面覆盖终点：谱带必须渲染到这里
}
```

规则（渲染器会强制检查）：

1. `renderEnd >= clipEnd`
2. `renderEnd` 覆盖最后一个小节（含其完整时值，不是最后音符的起音）
3. 缺少 `renderEnd` → **默认报错**；旧数据需显式 `--allow-legacy-clip-end` 才回退到 `clipEnd`
4. `clipEnd` 语义不变，渲染过程**不会**写回它

`renderEnd` 与 `clipEnd` 混用是已知坑：前者是谱面范围，后者是播放控制。

---

## 3. 运行

```powershell
cd extensions/score-ribbon
$env:DMP_ALPHA = "1"                      # 透明背景截图
$env:DMP_FPS   = "60"

python render_frames.py --page ribbon.html --data build/data.js `
  --frames frames --t-start 0 --t-end 184.438
```

- 不传 `--t-end` 时，渲染器读取 `SCORE.renderEnd`
- 输出 `frames/00000.png …`，`RGBA 1920×1080`
- 实测速率约 **11.5 帧/秒**（10,500 帧 ≈ 15 分钟）

页面参数（`ribbon.html` 顶部常量）：

| 常量 | 当前值 | 含义 |
|---|---|---|
| `SCALE` | `280 / VBH` | 谱面缩放到 280px 高（`VBH` 缺失 viewBox 时读 `height` 属性） |
| `PLAY_X` | `384` | 播放线在画面宽度的 20% 处 |
| `TOP` | `38` | 谱带距画面顶部；`#band` 高 352px，上下各留 30–38px 余白 |

`ribbon.html` 内置输入检查：`VBW/VBH/SCALE` 任一非有限正数即报错并把原因写进 `document.title`，避免产出空帧。

---

## 4. 与主项目合成

最终成片统一走主项目的唯一正式入口 `render_final.py`：它先跑 prepare/verify 门禁，再调用 `mux.py` 合成。**不要在别处手写 ffmpeg 合成命令，也不要单独调 `mux.py` 出正式成片。**

```powershell
# 先按第 3 节生成 frames/ 目录
cd ..\..\pipeline\DancingNotes
python scripts/render_final.py `
  --events EVENTS.json --mapc output/calibration/mapc.json `
  --audio AUDIO.wav --frames ..\..\extensions\score-ribbon\frames `
  --out out_with_ribbon.mp4
```

`--frames` 只叠加已生成的帧，不负责生成谱带；谱带数据与帧序列必须先由 `build_data.py` 和 `render_frames.py` 准备好。

下面三件事由 `render_final.py` 内部的 `mux.py` 自动处理，**不需要手填**：

| 事项 | 处理方式 |
|---|---|
| 谱带帧与母版对齐 | 两者帧 0 同源，直接按帧号叠加 |
| 音频延迟 | 由 `settings.json` 的 `introFrames / fps` 推导（当前 `5/60 = 83 ms`） |
| 视频短于音频 | 冻结尾帧补足；**不截断音频** |

`mux.py` 会拒绝 `afade` / `atrim` / `atempo` / `-t` / `-shortest`，并在合成前后校验源音频 SHA-256。

---

## 5. 已知边界

- 单行谱、单系统；多系统谱面这个页面不处理
- `renderAt(t)` 接收**片段内绝对时间**：`render_frames.py` 传入 `T_START + f/FPS`，而 `T_START = -introFrames/fps` 来自与三维同源的 `settings.json`。换曲时不需要再手工计算起点
- 未做：播放线之外的时间轴控件、多页谱拼接、4K

---

## 6. 来源

`ribbon.html` 与 `render_frames.py` 源自本项目 DmP 的谱带实现（v1.1 成片所用），此次整理时补了两处：SVG 尺寸回退（无 `viewBox` 的谱面）与 `renderEnd`/`clipEnd` 分离。
