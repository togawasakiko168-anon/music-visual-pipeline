# Music Score Visualizer · Double Pipeline

把 **MusicXML 乐谱 + MIDI 演奏 + 录音** 做成一部「二维同步谱带 + 三维音符舞台」的音乐可视化短片。
两条渲染管线各自成熟，最后按统一时间轴合成，音频只加一次。

![cover](docs/cover.jpg)

> 仓库内代码与文档为 MIT；`examples/praeludium/` 的谱面、MIDI、录音为作者本人作品，以 **CC BY 4.0** 分发。

## 效果

- 上层：横向滚动的透明五线谱带，固定播放线，正在发声的音符暖金发光
- 下层：倾斜的三维谱面舞台，按声部着色的发光球沿真实符头跳跃，带连续丝带尾迹
- 输出：1920×1080 / 60fps / H.264 + AAC，120.45 s

## 视频

> 成片 93.8 MB，不进 git 历史（二进制膨胀无法回头）。
> 下载成片：**[Release v1.0.0](https://github.com/togawasakiko168-anon/music-visual-pipeline/releases/tag/v1.0.0)**（1080p60 / 120.45 s / 94.7 MB）
>
> 在线观看：B 站（待发布）
>
> 待填时可用 `examples/praeludium/` 自行渲染出同一条成片。

## 架构

```
MusicXML ──► DmP (Python + CDP)          ──► 透明 PNG 序列 ┐
   │          analyze → align → align3                    │
   │          build_score(单行) → ribbon.html → render     │
   │                                                      ├─► ffmpeg ─► final.mp4
MIDI ──────► DancingNotes (Remotion + Three)              │   (PNG 延后 5 帧)
              读谱 → 制谱 → 坐标 → 三轮映射 → GPU 渲染 ──► silent.mp4 ┘   + 单路音频
```

## 环境

| 组件 | 版本 / 位置建议 |
|---|---|
| Node | 22.x（系统 Node 太老会装不上 Remotion） |
| Python | 3.10+，建议 venv（verovio / music21 / librosa / numpy / scipy / numba） |
| ffmpeg | 6+ |
| 浏览器 | Edge（DmP 截图）、Chrome Headless Shell（Remotion 自动下载） |

Windows 注意：用 `npm.cmd`、渲染前把 `TEMP/TMP` 指到项目内、从国内装包可用 `--registry=https://registry.npmmirror.com`。

## 快速开始

完整步骤见 [`skills/dancing-notes-gpu/SKILL.md`](skills/dancing-notes-gpu/SKILL.md)，包含：

1. DmP 上游：体检 → 逐小节对齐 → 三级对齐 → 单行排谱
2. DancingNotes：读谱 → Verovio 制谱 → 符头坐标 → 音符映射
3. GPU 渲染（`--gl=angle --bundle-cache=false`）
4. ffmpeg 合成（PNG 序列延后 `INTRO_FRAMES`）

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
- 曲名说明：`Praeludium in D minore` 是巴洛克时期常见体裁标题，Böhm、Buxtehude（BuxWV 140）、Scheidemann 均有同名作品。**本曲为原创，与上述作品无关。**
- 成片体积大，不进仓库，见上文「视频」。

## 许可

- 代码与文档：MIT，见 [`LICENSE`](LICENSE)
- 示例音乐（`examples/praeludium/`）：CC BY 4.0，见 [`examples/README.md`](examples/README.md)
- 上游依赖的完整许可原文：[`licenses/`](licenses/)；归属说明见 [`NOTICE.md`](NOTICE.md)

## 实测数据（Praeludium，120.45 s）

| 项 | 数值 |
|---|---|
| 3D 渲染 | 7,232 帧 / **5.2 分钟**（Remotion `--gl=angle`，concurrency 2） |
| 谱带合成 | 7,227 张透明 PNG + 单路音频，**42 秒** |
| 成片 | 1920×1080 / 60fps / 120.45 s / 94.7 MB |
| 音画同步 | 音频延迟 **+82.99 ms**，等于 PNG 延后的 5 帧（83.33 ms），实测互相关 0.9997 |
| 尾迹断点 | 区间事件边界检测；全片 1,850,368 个采样对，漏判 0 |

> 注意：短片段渲染会被固定建包时间（20–40 s）主导，不能用来外推长任务耗时。

## Author

Created by **平山orz** (Creator / Developer).

## 免责

`examples/praeludium/` 之外，仓库不含任何音乐、乐谱、录音或成片。使用本仓库处理他人素材前，请自行确认版权与授权。
