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
python - <<'PY'
import zipfile
with zipfile.ZipFile('Praeludium.mxl','w',zipfile.ZIP_DEFLATED) as z:
    z.writestr('META-INF/container.xml',
      '<container><rootfiles><rootfile full-path="score.musicxml"/></rootfiles></container>')
    z.writestr('score.musicxml', open('Praeludium.musicxml','rb').read())
PY

python scripts\read-music.py Praeludium.mxl Praeludium.mid output\analysis
```

注意：后 5 小节是空的，直接整曲对齐会导致时间表末尾非严格递增——按技能文档第六节第 7 条处理（裁到前 30 小节，或人工补递增时刻）。