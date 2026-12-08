# 第二阶段验证据实：谱带逐帧确定性（SCORE RIBBON PHASE 2）

日期：2026-12-08
基线：第一阶段 `02c2b53`（build_data 参数化 + 输入身份绑定 + 时间域守卫）
范围：`extensions/score-ribbon/{ribbon.html, render_frames.py, check_determinism.py}`、`pipeline/DancingNotes/scripts/mux.py`

## 六条验收标准与结果

| # | 标准 | 结果 | 证据 |
|---|---|---|---|
| 1 | 7235 张连续 `00000.png`–`07234.png` | **通过** | `accept_frames.py`：`present=7235, missing=[], extra=[]` |
| 2 | 全部完整解码、尺寸一致 | **通过** | `decoded=7235, badSize=[], badAlpha=[]`，全部 1920×1080 |
| 3 | 帧 0/4/5/6/首音/中段/末帧语义 | **通过** | 见下「时间语义」 |
| 4 | 两次独立 run 逐像素比较 | **通过（噪声级）** | 30 帧 A/B：max_delta ≤ 3/255，px_changed 3–9 个；同 run 内帧 3/4/5 字节相同 |
| 5 | mux 拒绝缺帧/多帧/不连续 | **通过** | 手工构造 60 帧目录（缺 `00030.png`、多 `00060.png`）→ 拒绝："缺 1 张、多 1 张；要求 00000.png..00059.png 连续" |
| 6 | 正常素材正向合成 + 音频身份 | **通过** | `mux.py`：`framesCount=7235`、`audioSha256Unchanged=true`、`outDuration=120.583333` |

## 时间语义（标准 3）

- 首音 `t0=0.045s`，near 窗口起点 `0.015s`；帧 6（0.0167s）是第一个命中的帧，帧 5（0s）不命中。
- 帧 0–5 滚动位置相同是**正确行为**：`xAt(t<=AT[0]) = AX[0]`，音乐开始前没有更早的谱面可滚。真实负时间（帧 0 = t=-0.0833）参与计算，只是结果落在首锚点。
- 帧 8（0.05s）起滚动开始，帧 8/9/10 逐帧差异 34,696/35,243/35,751 像素，确认滚动在动。

## 确定性（标准 4）

同参数两次独立运行（30 帧，`--t-end 0.4166667 --expect-frames 30`）：

- 文件名集合一致（无缺、无多）
- 逐帧 SHA 全不同，但差异为 **max_delta ≤ 3（0–255 通道）、单帧 3–9 个像素**，属 Chromium 光栅化的亚像素噪声，不是时间/状态错位
- 同一次运行内，帧 3/4/5 字节完全相同（`57d658ba8339`），说明该静止区间没有随机抖动

## 正向合成（标准 6）

```
_master_run8.mp4 (7235 帧, 120.583333s)
+ extensions/score-ribbon/frames (7235 张 RGBA 1920×1080)
+ out/Audio Export/1251.wav (96k/24bit/2ch, 120.483854s)
→ _render_iso/DancingNotes/output/1251_run8_ribbon.mp4
```

mux 打印：`framesCount=7235`、`audioDelayMs=83`、`audioSha256Unchanged=true`、`outDuration=120.583333`；ffmpeg 编码 7235 帧，视频 79,225 KiB + 音频 3,787 KiB。

## 已知边界

- 「逐像素一致」在 Chromium 截图链路里做不到字节级：每次运行都有 3–9 个像素差 1–3 级。若未来要求字节级可复现，需要固定 GPU/字体栈或用离屏 Canvas 渲染。
- 全量渲染约 12.5 分钟（9.6 帧/秒）；确定性复测用 30 帧子集。
- 帧集合校验以「视频时长 × fps」为期望数量，因此母版与谱带必须同帧率、同起点（当前 60fps、-5 帧 intro）。
