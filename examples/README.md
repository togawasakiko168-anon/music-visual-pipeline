# 示例：Praeludium in D minore——Flos inter paginas positus

作者本人的完整示例（谱面 + MIDI + 录音），可端到端跑通整条管线。

| 文件 | 说明 |
|---|---|
| `Praeludium.musicxml` | 原始 MusicXML（MuseScore 导出），108 小节中实写前 30 小节，后 5 小节空白（未完成稿） |
| `Praeludium.mid` | 由同谱导出的钢琴演奏 MIDI |
| `Praeludium.mp3` | 对应录音，120.48 s / 48 kHz / 320 kbps |

## 版权与许可

- 作曲、录音：**平山orz**；演奏由谱面导出的 MIDI 生成。随本仓库以 **CC BY 4.0** 分发。
- 使用时请保留署名：`Praeludium in D minore——Flos inter paginas positus — 平山orz`。

## 怎么用

```powershell
# read-music.py 只接受 zip 格式的 MXL，先从 musicxml 打包
python ..\examples\make_mxl.py Praeludium.musicxml Praeludium.mxl

python scripts\read-music.py Praeludium.mxl Praeludium.mid output\analysis
```

（`examples/make_mxl.py` 是通用小工具；此前这里写的是 bash heredoc，在 PowerShell 下不可用。）

注意：后 5 小节是空的，直接整曲对齐会导致时间表末尾非严格递增——按技能文档第六节第 7 条处理（裁到前 30 小节，或人工补递增时刻）。

## 另一个样例

`examples/bwv578/` 是一首公有领域的古典曲目（Bach BWV 578，Isidor Philipp 钢琴编配），用来验证"换一首别人的曲子"的路径，规模与上例不同（68 小节 / 187.69 s）。版权分层、署名与实测数据见 [bwv578/README.md](bwv578/README.md)。