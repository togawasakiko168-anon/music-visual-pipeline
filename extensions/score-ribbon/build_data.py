"""从 DancingNotes 的对齐结果生成谱带扩展所需的数据文件（window.SCORE）。

数据契约（见本目录 README 第 2 节）：
    window.SCORE = { svg, timemap:[{on:[],off:[],qstamp,tstamp}], clipEnd, renderEnd }

时间口径：tstamp 用**音频域 audioSec**（秒 × 1000），来自 prepare_render_data.py 生成的
render-data.json；与三维事件、camera 同一 mapC 结果。母版帧 0 = audioSec −5/60 s。
"""
import json, pathlib, sys

ROOT = pathlib.Path(__file__).resolve().parent          # extensions/score-ribbon
PIPE = ROOT.parents[1] / "pipeline" / "DancingNotes"    # pipeline/DancingNotes

svg_path = PIPE / "output" / "engraved_line" / "page-1.svg"
data_path = PIPE / "src" / "render-data.json"
out = ROOT / "build" / "data.js"

svg = svg_path.read_text(encoding="utf-8")
d = json.load(open(data_path, encoding="utf-8"))
ev = d["events"]

# 同一时刻的起音/收尾各自聚合成一条 timemap 事件
def key(t):
    return round(t * 1000, 1)

on, off = {}, {}
for e in ev:
    on.setdefault(key(e["audioSec"]), []).append(e["scoreId"])
    off.setdefault(key(e["audioSec"] + (e.get("durationAudioSec") or 0.0)), []).append(e["scoreId"])

stamps = sorted(set(on) | set(off))
timemap = [{"on": on.get(ts, []), "off": off.get(ts, []), "qstamp": i, "tstamp": ts}
           for i, ts in enumerate(stamps)]

clip_end = round(max(e["audioSec"] + (e.get("durationAudioSec") or 0.0) for e in ev), 3)
render_end = round(d["audio"]["durationSec"], 3)      # 谱带渲染到成片长度；末音之后只是保持
if render_end < clip_end:
    render_end = clip_end

data = {"svg": svg, "timemap": timemap, "clipEnd": clip_end, "renderEnd": render_end}
out.parent.mkdir(parents=True, exist_ok=True)
out.write_text("window.SCORE = " + json.dumps(data, ensure_ascii=False) + ";\n",
               encoding="utf-8")

print(f"svg {len(svg)} B, 事件 {len(ev)}, timemap {len(timemap)} 条, "
      f"clipEnd {clip_end}, renderEnd {render_end}, data.js {out.stat().st_size} B")
print("首音 tstamp:", stamps[0], "ms; 末音收尾:", stamps[-1], "ms")
