# 第二个样例：Fugue in G minor, BWV 578

- **作品**：Johann Sebastian Bach, *Fugue in G minor, BWV 578*
- **编配**：Isidor Philipp（1863–1958）钢琴独奏版
- **谱面来源**：MuseScore 社区上该编配的公开乐谱
- **MIDI / 录音**：作者本人从该谱面在 MuseScore 中导出，**没有第三方演奏者**

选用这首曲子的目的：`examples/praeludium/` 是原创作品，这首是公有领域古典曲目，用来验证"换一首别人的曲子能不能跑通"，并覆盖与样例不同的规模（68 小节 / 187.69 s / 谱面纹理 14,988 px）。

| 文件 | 体积 | 说明 |
|---|---|---|
| `BWV578.mxl` | 29 KB | 单 part、68 小节，可直接喂 `scripts/read-music.py` |
| `BWV578.mid` | 18 KB | 同一谱面导出的 MIDI，1,878 个 note-on，末事件 187.693 s |
| `BWV578.mp3` | 7.54 MB | 同源导出，320 kbps / 48 kHz / 187.69 s。**超过 1.5 MB 阈值，不入库**，从 Release 取 |

原始 `.musicxml` 可从 `BWV578.mxl` 解出（`score.xml` 条目）。

## 版权与署名

| 层 | 权利人 | 状态 |
|---|---|---|
| 作品 | J. S. Bach（1685–1750） | 公有领域 |
| 编配 | Isidor Philipp（1863–1958） | 中国：保护期 2008 年底届满（终生 + 50 年），已进入公有领域；欧盟：终生 + 70 年，2029-01-01 届满；美国：视首次出版年份 |
| 录音 | 无真人演奏者 | MuseScore 合成导出，不产生表演者权 / 录音制作者权，也不会与任何商业唱片录音指纹匹配 |
| MIDI | 本项目作者导出 | 与谱面数据同源 |

推荐署名（视频简介、文章、再分发时照抄）：

> 作曲 J.S. Bach，编配 Isidor Philipp（1863–1958）

**注意**：编配在欧盟 2029 年前仍受保护。面向欧盟观众时，直接使用该编配或它的乐谱文件需谨慎；面向中国与已过保护期的地区不受影响。

## 复现

```powershell
cd pipeline\DancingNotes
python scripts\read-music.py ..\..\examples\bwv578\BWV578.mxl ..\..\examples\bwv578\BWV578.mid output\analysis
# 按 SKILL 4.2.1 把 scripts\_build_voicealign.py 里的 musicDuration 改成 187.69、标题换成曲名，再：
python scripts\_build_voicealign.py
```

实测结果（Windows / Node 20.11 / 一次完整跑通）：

| 指标 | 数值 |
|---|---|
| 谱面音符（非休止、非倚音） | 1,912 |
| MIDI 事件 | 1,878 |
| 对齐事件 / 覆盖率 | 1,782 / 93.2% |
| 时间残差 P50 / P95 | 1.1 ms / 27.3 ms |
| 声部内列倒退 | 0 |
| 谱面纹理 | 14,988 × 262 px |
| 母版帧数 | 11,267 帧（187.69 × 60 + 5） |

> 谱面纹理宽度 14,988 px 已接近常见 `MAX_TEXTURE_SIZE`（16384），这只说明本曲仍可用，不构成对更长曲目的保证，见 `skills/dancing-notes-gpu/SKILL.md` 第八节。
