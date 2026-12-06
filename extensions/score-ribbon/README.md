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
| 输入数据 | `build/data.js`（`window.SCORE`），由 `score-sync-guide` 的 `build_score.py` 产出。**本扩展不含排谱与对齐流水线** |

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
| `SCALE` | `200 / VBH` | 谱面缩放到 200px 高（`VBH` 缺失 viewBox 时读 `height` 属性） |
| `PLAY_X` | `384` | 播放线在画面宽度的 20% 处 |
| `TOP` | `30` | 谱带距画面顶部 |

`ribbon.html` 内置输入检查：`VBW/VBH/SCALE` 任一非有限正数即报错并把原因写进 `document.title`，避免产出空帧。

---

## 4. 与主项目合成

```powershell
# MASTER  主项目三维母版（--muted）
# FRAMES  本扩展产出的透明序列目录
# AUDIO   录音
ffmpeg -y -i MASTER -framerate 60 -i FRAMES/%05d.png -i AUDIO `
  -filter_complex "[1:v]setpts=PTS+0.633333/TB[b];[0:v][b]overlay=0:0:format=auto:eof_action=pass[ov];[2:a]adelay=83|83[a]" `
  -map "[ov]" -map "[a]" -t 187.783333 `
  -c:v libx264 -crf 18 -pix_fmt yuv420p -c:a aac -b:a 256k out_with_ribbon.mp4
```

三个数字不是随手写的：

| 参数 | 值 | 含义 |
|---|---|---|
| 谱带延迟 | `0.633333` s | = 片段起点（音频绝对时间，BWV 578 为 0.546–0.55）+ `5/60` 入场 |
| 音频延迟 | `83` ms | 母版帧 0 = 音乐 −5/60 s |
| `-t` | `187.783333` | 成片时长，与母版一致 |

`eof_action=pass`：谱带数据结束后不再叠加，后面只有三维舞台（不冻结、不拉伸）。

---

## 5. 已知边界

- 单行谱、单系统；多系统谱面这个页面不处理
- `renderAt(t)` 目前接收**片段内相对时间**（以 `data.js` 自身的 0 为原点）。全链路绝对时间契约尚未落地，换曲时仍要按数据端给出的起点计算延迟
- 未做：播放线之外的时间轴控件、多页谱拼接、4K

---

## 6. 来源

`ribbon.html` 与 `render_frames.py` 源自本项目 DmP 的谱带实现（v1.1 成片所用），此次整理时补了两处：SVG 尺寸回退（无 `viewBox` 的谱面）与 `renderEnd`/`clipEnd` 分离。
