"""生成候选数据 score-data.voicealign.json：按「拍组」对齐，而不是逐音符。

根因（旧版逐音符单调 DP 的缺陷）：
    DP 把「谱面书写顺序」当成「演奏先后顺序」。同一拍上的和弦，MusicXML 里
    音符顺序是书写顺序（例：m1 第一拍 77 / 81 / 86），而 MIDI 里三个音的
    note-on 时刻不同（86 在 0.493，77、81 在 0.502）。逐音符 DP 要求时间单调，
    于是 86 被判成「顺序冲突」直接跳过 —— 表现为画面上该音符永远不亮。
    实测旧版漏 158/1339（88.2%），其中 136 个在左侧窗口内有未使用的同音高事件。

修法：
    谱面按 (measure, beat) 分组，MIDI 按时间聚类成「发声组」；组与组之间保序，
    组内按音高一一配对，不再要求组内先后。组内顺序对画面无意义（同一瞬间落点）。
    再做一轮「同音高就近救援」，补 DP 跳过的组。

输出 score-data.voicealign.json（候选），不覆盖正式 score-data.json。
"""
import argparse, hashlib, json, pathlib, statistics
from collections import defaultdict

ROOT = pathlib.Path(__file__).resolve().parents[1]
p = argparse.ArgumentParser()
p.add_argument("--duration", type=float, default=120.45, help="录音时长（秒），决定视频帧数")
p.add_argument("--title", default="Praeludium in D minore——Flos inter paginas positus")
p.add_argument("--composer", default="saten ruiok")
p.add_argument("--time-scale", type=float, default=1.0,
               help="录音/MIDI 时间比例（录音更快 <1）；对事件时间做 t' = scale*t + offset")
p.add_argument("--time-offset", type=float, default=0.0,
               help="事件时间映射的常数项（秒）")
p.add_argument("--cut-after-video", type=float, default=None,
               help="实验性截断；会把输出标成不完整，正式渲染门禁将拒绝")
p.add_argument("--out", type=pathlib.Path,
               default=ROOT / "output/correspondence/score-data.voicealign.json",
               help="输出事件数据；默认写到隔离的 correspondence 目录")
p.add_argument("--correspondence-out", type=pathlib.Path, default=None,
               help="输出独立 score↔MIDI 对应资产；默认与 --out 同目录")
p.add_argument("--analysis", type=pathlib.Path, default=None,
               help="分析输入；默认 ROOT/output/analysis/music-analysis.json；显式相对路径按 CWD 解析")
p.add_argument("--geometry", type=pathlib.Path, default=None,
               help="排谱几何输入；默认 ROOT/output/geometry_line.json；显式相对路径按 CWD 解析")
p.add_argument("--compare-score-data", default=None,
               help="打印新旧差异用的 score-data.json；none=关闭；默认 ROOT/src/score-data.json")
args = p.parse_args()

def _resolve(explicit, default):
    if explicit is None:
        return default
    path = pathlib.Path(explicit)
    return path if path.is_absolute() else pathlib.Path.cwd() / path

ANALYSIS = _resolve(args.analysis, ROOT / "output/analysis/music-analysis.json")
GEOMETRY = _resolve(args.geometry, ROOT / "output/geometry_line.json")
for _label, _path in (("--analysis", ANALYSIS), ("--geometry", GEOMETRY)):
    if not _path.is_file():
        raise SystemExit(f"INPUT_MISSING: {_label} -> {_path}")

if args.compare_score_data == "none":
    COMPARE = None
else:
    COMPARE = _resolve(args.compare_score_data, ROOT / "src/score-data.json")
    if args.compare_score_data is not None and not COMPARE.is_file():
        raise SystemExit(f"INPUT_MISSING: --compare-score-data -> {COMPARE}")
if not (args.time_scale > 0 and args.time_scale == args.time_scale
        and abs(args.time_scale) != float("inf")):
    raise SystemExit("--time-scale 必须是有限正数")
if not (args.time_offset == args.time_offset and abs(args.time_offset) != float("inf")):
    raise SystemExit("--time-offset 必须是有限数")
if args.cut_after_video is not None:
    raise SystemExit("拒绝截断：截断会破坏谱面↔MIDI对应完整性；请修正对应关系")
if args.time_scale != 1.0 or args.time_offset != 0.0:
    raise SystemExit("拒绝预先缩放/平移事件时间；请保留 MIDI 演奏时间，由 calibrate_mapc.py 唯一映射到 WAV")
if args.correspondence_out is None:
    args.correspondence_out = args.out.with_suffix(".correspondence.json")

MUSIC_DURATION = args.duration
TITLE = args.title
COMPOSER = args.composer
CHORD_GAP = 0.04     # 同一发声组内 MIDI 事件的最大间隔
W_SEED = 0.60        # 第一轮时间窗（锚点还粗）
W_FINAL = 0.35       # 第二轮时间窗（锚点已由第一轮修正）
RESCUE = 0.15        # 救援时允许偏离本拍预测时间的上限
# 曲终之后仍有录音尾巴：True = 空窗内保持上一个机位（镜头停在最后一小节）；
# False = 回落到第一小节（旧行为，曲终会被甩回开头）。
CAMERA_TAIL_HOLD = True

A = json.load(open(ANALYSIS, encoding="utf-8"))
G = json.load(open(GEOMETRY, encoding="utf-8"))
geo = G["notes"]
W_, H_ = G["width"], G["height"]

def sha256_file(path):
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()

score_all = [n for n in A["score"]["notes"]
             if not n["rest"] and not n["grace"]
             and n.get("pitch") is not None and n["id"] in geo]
score_all.sort(key=lambda n: (n["measure"], n["beat"], n["pitch"]))
score_grace = [n for n in A["score"]["notes"]
               if not n["rest"] and n["grace"]
               and n.get("pitch") is not None and n["id"] in geo]
score_grace.sort(key=lambda n: (n["measure"], n["beat"], n["pitch"], n["id"]))
score_visual = score_all + score_grace
midi = sorted(
    [{"_sourceIndex": index, **event} for index, event in enumerate(A["midi"]["events"])],
    key=lambda e: (e["time"], e["pitch"], e.get("track", 0), e.get("tick", 0)),
)
for event in midi:
    event["midiEventId"] = f"midi-{event['_sourceIndex']:05d}"
m = len(midi)

# ---------- MIDI 发声组 ----------
mgroups, cur = [], []
for i, e in enumerate(midi):
    if cur and e["time"] - midi[cur[0]]["time"] > CHORD_GAP:
        mgroups.append(cur); cur = []
    cur.append(i)
if cur:
    mgroups.append(cur)
mg_time = [statistics.median(midi[i]["time"] for i in g) for g in mgroups]
mg_pitch = [[midi[i]["pitch"] for i in g] for g in mgroups]
MG = len(mgroups)

# ---------- 谱面拍组 ----------
sgroups = defaultdict(list)
for n in score_all:
    sgroups[(n["measure"], n["beat"])].append(n)
skeys = sorted(sgroups)
S = len(skeys)

# ---------- 初始锚点：先用旧算法（逐音符 LCS）粗对齐，只用来估 beat->time ----------
def baseline_pairs(score):
    n = len(score)
    d = [[0] * (m + 1) for _ in range(n + 1)]
    for i in range(1, n + 1):
        pi = score[i - 1]["pitch"]; dpi = d[i]; dpp = d[i - 1]
        for j in range(1, m + 1):
            best = dpp[j] if dpp[j] > dpi[j - 1] else dpi[j - 1]
            if pi == midi[j - 1]["pitch"]:
                best = max(best, dpp[j - 1] + 1)
            dpi[j] = best
    i, j, out = n, m, []
    while i > 0 and j > 0:
        if score[i - 1]["pitch"] == midi[j - 1]["pitch"] and d[i][j] == d[i - 1][j - 1] + 1:
            out.append((score[i - 1], midi[j - 1]["time"])); i -= 1; j -= 1
        elif d[i - 1][j] >= d[i][j - 1]:
            i -= 1
        else:
            j -= 1
    return out[::-1]

def build_anchors(pairs):
    bykey = defaultdict(list)
    for n, t in pairs:
        bykey[(n["measure"], n["beat"])].append(t)
    keys = sorted(bykey)
    return ([k[0] * 100 + k[1] for k in keys],
            [statistics.median(bykey[k]) for k in keys])

def beat_time(kk, tt, key):
    if key <= kk[0]:
        return tt[0]
    if key >= kk[-1]:
        return tt[-1]
    lo, hi = 0, len(kk) - 1
    while hi - lo > 1:
        mid_i = (lo + hi) // 2
        if kk[mid_i] <= key:
            lo = mid_i
        else:
            hi = mid_i
    f = (key - kk[lo]) / max(1e-6, kk[hi] - kk[lo])
    return tt[lo] + (tt[hi] - tt[lo]) * f

kk, tt = build_anchors(baseline_pairs(score_all))

# ---------- 拍组级 DP：组间保序，组内按音高配对 ----------
def dp_align(kk, tt, W):
    pred = [beat_time(kk, tt, k[0] * 100 + k[1]) for k in skeys]
    dp = [[0.0] * (MG + 1) for _ in range(S + 1)]
    bk = [[0] * (MG + 1) for _ in range(S + 1)]
    for i in range(1, S + 1):
        sp = [n["pitch"] for n in sgroups[skeys[i - 1]]]
        pr = pred[i - 1]
        dpi, dpp, bki = dp[i], dp[i - 1], bk[i]
        for j in range(1, MG + 1):
            best = dpp[j]; mv = 0
            if dpi[j - 1] > best:
                best = dpi[j - 1]; mv = 1
            dt = mg_time[j - 1] - pr
            if abs(dt) < W:
                mp = mg_pitch[j - 1]
                gain = sum((1.0 - abs(dt) / W) for q in sp if q in mp)
                if gain > 0:
                    s = dpp[j - 1] + gain
                    if s > best:
                        best = s; mv = 2
            dpi[j] = best; bki[j] = mv
    i, j, out = S, MG, []
    while i > 0 and j > 0:
        mv = bk[i][j]
        if mv == 2:
            out.append((i - 1, j - 1)); i -= 1; j -= 1
        elif mv == 1:
            j -= 1
        else:
            i -= 1
    return out[::-1], pred

pairs_g, pred1 = dp_align(kk, tt, W_SEED)
seed = []
for si, mj in pairs_g:
    for n in sgroups[skeys[si]]:
        for x in mgroups[mj]:
            if midi[x]["pitch"] == n["pitch"]:
                seed.append((n, midi[x]["time"]))
                break
kk2, tt2 = build_anchors(seed) if seed else (kk, tt)
pairs_g, pred = dp_align(kk2, tt2, W_FINAL)

# ---------- 组内配对 ----------
events = []
pair_map = {si: mj for si, mj in pairs_g}
used = set()
for si, mj in pairs_g:
    for n in sgroups[skeys[si]]:
        cand = [x for x in mgroups[mj] if midi[x]["pitch"] == n["pitch"] and x not in used]
        if not cand:
            continue
        x = min(cand, key=lambda x: abs(midi[x]["time"] - pred[si]))
        used.add(x)
        g = geo[n["id"]]
        e = midi[x]
        events.append({"time": round(e["time"], 4), "x": round(g["x"], 2), "y": round(g["y"], 2),
                       "staff": n["staff"], "voice": n["voice"], "pitch": n["pitch"],
                       "velocity": e["velocity"], "duration": round(e["duration"], 4),
                       "scoreId": n["id"], "midiEventId": e["midiEventId"],
                       "matchMethod": "group-dp", "kind": "attack", "system": 0})

# ---------- 救援：DP 跳过的组里，找同音高、未被占用、且不越过前后已匹配组的事件 ----------
matched_ids = {e["scoreId"] for e in events}
gi = {k: i for i, k in enumerate(skeys)}
msi = sorted(pair_map)
gmin = {s2: min(midi[x]["time"] for x in mgroups[pair_map[s2]]) for s2 in msi}
gmax = {s2: max(midi[x]["time"] for x in mgroups[pair_map[s2]]) for s2 in msi}
rescued = 0
for n in score_all:
    if n["id"] in matched_ids:
        continue
    si = gi[(n["measure"], n["beat"])]
    tg = mg_time[pair_map[si]] if si in pair_map else pred[si]
    lo, hi = tg - RESCUE, tg + RESCUE
    cand = [x for x in range(m) if x not in used and midi[x]["pitch"] == n["pitch"]
            and lo <= midi[x]["time"] <= hi]
    if not cand:
        continue
    x = min(cand, key=lambda x: abs(midi[x]["time"] - tg))
    used.add(x)
    g = geo[n["id"]]
    e = midi[x]
    events.append({"time": round(e["time"], 4), "x": round(g["x"], 2), "y": round(g["y"], 2),
                   "staff": n["staff"], "voice": n["voice"], "pitch": n["pitch"],
                   "velocity": e["velocity"], "duration": round(e["duration"], 4),
                   "scoreId": n["id"], "midiEventId": e["midiEventId"],
                   "matchMethod": "local-time-rescue", "kind": "attack", "system": 0})
    rescued += 1

# 精确同拍同音的跨声部 unison 可共享同一次 MIDI 起音；这是多对一关系，不伪造 MIDI 事件。
by_score_id = {n["id"]: n for n in score_all}
event_by_key = defaultdict(list)
for event in events:
    n = by_score_id[event["scoreId"]]
    event_by_key[(n["measure"], n["beat"], n["pitch"])].append(event)
for n in score_all:
    if n["id"] in {e["scoreId"] for e in events}:
        continue
    parents = event_by_key.get((n["measure"], n["beat"], n["pitch"]), [])
    if parents:
        for parent in parents:
            parent["matchMethod"] = "shared-unison"
        parent = min(parents, key=lambda e: abs(e["time"] - pred[gi[(n["measure"], n["beat"])] ]))
        g = geo[n["id"]]
        events.append({**parent, "eventId": None, "scoreId": n["id"],
                       "x": round(g["x"], 2), "y": round(g["y"], 2),
                       "staff": n["staff"], "voice": n["voice"],
                       "matchMethod": "shared-unison"})

# 倚音不占谱面拍位：在主音映射后，用剩余同音高 MIDI 事件按局部声部顺序配对。
used_midi_ids = {e["midiEventId"] for e in events}
grace_remaining = [n for n in score_grace]
for n in grace_remaining:
    candidates = [e for e in midi if e["midiEventId"] not in used_midi_ids and e["pitch"] == n["pitch"]]
    if not candidates:
        continue
    # 以最近已匹配的前后拍组界定倚音的局部时间窗；插值只用于同音候选的择近。
    target = beat_time(kk2, tt2, n["measure"] * 100 + n["beat"])
    e = min(candidates, key=lambda item: abs(item["time"] - target))
    used_midi_ids.add(e["midiEventId"])
    g = geo[n["id"]]
    events.append({"time": round(e["time"], 4), "x": round(g["x"], 2), "y": round(g["y"], 2),
                   "staff": n["staff"], "voice": n["voice"], "pitch": n["pitch"],
                   "velocity": e["velocity"], "duration": round(e["duration"], 4),
                   "scoreId": n["id"], "midiEventId": e["midiEventId"],
                   "matchMethod": "grace-pitch-order", "kind": "attack", "system": 0})

events.sort(key=lambda e: (e["time"], e["scoreId"]))
# 录音尾部若没有对应起音（例如导出被淡出/截断），这些落点会“有画面没声音”。
# 按最终视频时间截断，只保留录音里确实响过的音；素材本身不动。
for k, e in enumerate(events):
    e["eventId"] = "e%04d" % k
    # p2 轨迹契约：渲染侧按 performanceSec / durationPerfSec / geometry 读取。
    # 这里一次性写全，避免下游再靠外部脚本补字段。
    e.setdefault("performanceSec", e["time"])
    e.setdefault("durationPerfSec", e["duration"])
    e.setdefault("geometry", {"x": e["x"], "y": e["y"]})

# ---------- 相机（换曲时没有旧机位可沿用，这里只给跟随基线） ----------
cy = statistics.median([e["y"] for e in events])
cam = []
t = 0.0
lastx = events[0]["x"] if events else W_ / 2
while t <= MUSIC_DURATION + 1e-9:
    w2 = [e for e in events if t - 1.0 <= e["time"] <= t + 1.0]
    if w2:
        lastx = statistics.median([e["x"] for e in w2])
    x = lastx if CAMERA_TAIL_HOLD or w2 else (events[0]["x"] if events else W_ / 2)
    cam.append({"time": round(t, 2), "performanceSec": round(t, 2),
                "x": round(x, 2), "y": round(cy, 2)})
    t += 0.5

data = {"title": TITLE, "subtitle": "", "composer": COMPOSER,
        "svgPath": "score/score.svg", "audioPath": "score/piano.wav",
        "width": W_, "height": H_, "musicDuration": MUSIC_DURATION,
        "timeBase": "absolute", "audioLeadIn": round(min(e["time"] for e in events), 4),
        "score": {"title": TITLE, "subtitle": "", "composer": COMPOSER,
                  "svgPath": "score/score.svg", "width": W_, "height": H_,
                  "paperTail": 0},
        "events": events, "activations": events, "camera": cam}
outp = args.out
outp.parent.mkdir(parents=True, exist_ok=True)
outp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")

matched_rows = [e for e in events]
matched_score_ids = {e["scoreId"] for e in matched_rows}
unmatched_visual = [n for n in score_visual if n["id"] not in matched_score_ids]
byid = {n["id"]: n for n in score_visual}
pair_asset = {
    "schema": "score-midi-correspondence-v1", "status": "complete" if not unmatched_visual else "incomplete",
    "qualityGate": {"residualP95MaxSec": 0.15, "residualMaxSec": 0.35},
    "inputs": {"analysisSha256": sha256_file(ANALYSIS),
               "geometrySha256": sha256_file(GEOMETRY)},
    "counts": {"scoreVisual": len(score_visual), "scoreMapped": len(matched_score_ids),
               "midiUnique": len({e["midiEventId"] for e in matched_rows}),
               "sharedRows": sum(1 for e in matched_rows if e["matchMethod"] == "shared-unison"),
               "graceMapped": sum(1 for e in matched_rows if e["matchMethod"] == "grace-pitch-order"),
               "unmatchedScore": len(unmatched_visual)},
    "matches": [{"scoreId": e["scoreId"], "midiEventId": e["midiEventId"],
                 "pitch": e["pitch"], "performanceSec": e["time"], "method": e["matchMethod"],
                 "measure": by_n["measure"], "beat": by_n["beat"],
                 "staff": by_n["staff"], "voice": by_n["voice"],
                 "alignmentResidualSec": (None if by_n["grace"] else round(abs(
                     e["time"] - pred[gi[(by_n["measure"], by_n["beat"])] ]), 6))}
                for e in matched_rows for by_n in [byid.get(e["scoreId"], {})]],
    "unmatchedScore": [n["id"] for n in unmatched_visual],
}
pair_residuals = [m["alignmentResidualSec"] for m in pair_asset["matches"]
                  if m["alignmentResidualSec"] is not None]
pair_residuals.sort()
pair_asset["residuals"] = {"n": len(pair_residuals),
                           "p95Sec": pair_residuals[min(len(pair_residuals)-1, int(len(pair_residuals)*.95))],
                           "maxSec": pair_residuals[-1]}
pair_asset["eventsSha256"] = sha256_file(outp)
args.correspondence_out.parent.mkdir(parents=True, exist_ok=True)
args.correspondence_out.write_text(json.dumps(pair_asset, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

# ---------- 报告 ----------
print(f"MIDI 发声组 {MG}，谱面拍组 {S}，事件 {len(matched_score_ids)}/{len(score_visual)}"
      f"（{100*len(matched_score_ids)/len(score_visual):.1f}%），其中救援补入 {rescued} 个")
res = sorted(
    abs(e["time"] - pred[gi[(byid[e["scoreId"]]["measure"], byid[e["scoreId"]]["beat"])]])
    for e in events if e["scoreId"] in byid and not byid[e["scoreId"]]["grace"]
)
def q(a, x): return a[min(len(a) - 1, int(len(a) * x))]
print(f"对拍组预测时间残差 P50={q(res,.5):.4f}s P90={q(res,.9):.4f}s P95={q(res,.95):.4f}s max={res[-1]:.4f}s")
per = defaultdict(int)
for e in events:
    per[f"{e['staff']}|{e['voice']}"] += 1
print("按声部匹配:", dict(sorted(per.items())))
times = [e["time"] for e in events]
print("时间非递减:", all(times[i] <= times[i + 1] for i in range(len(times) - 1)),
      "| 负时间:", sum(1 for x in times if x < 0),
      "| 超时长:", sum(1 for x in times if x > MUSIC_DURATION),
      "| scoreId 唯一:", len({e["scoreId"] for e in events}) == len(events))
for k in sorted(per):
    seq = sorted([(byid[e["scoreId"]]["measure"] * 100 + byid[e["scoreId"]]["beat"], e["time"])
                  for e in events if f"{e['staff']}|{e['voice']}" == k])
    inv = sum(1 for i in range(1, len(seq)) if seq[i][1] < seq[i - 1][1] - 1e-4 and seq[i][0] != seq[i - 1][0])
    print(f"  {k}: 匹配 {len(seq)} 跨拍时间倒退 {inv}")

# ---------- 未匹配音符：如实记录，不伪造事件 ----------
matched = {e["scoreId"] for e in events}
unmatched = [{"scoreId": n["id"], "measure": n["measure"], "beat": n["beat"],
              "staff": n["staff"], "voice": n["voice"], "pitch": n["pitch"]}
             for n in score_visual if n["id"] not in matched]
(args.out.parent / "unmatched-notes.json").write_text(
    json.dumps(unmatched, ensure_ascii=False, indent=1), encoding="utf-8")
cov = len(matched_score_ids) / len(score_visual)
print(f"未匹配 {len(unmatched)} 个（已写入 {args.out.parent / 'unmatched-notes.json'}）")
if cov < 0.90:
    print(f"!! 覆盖率仅 {cov*100:.1f}%，低于 90%：先检查 music-analysis.json 的 staff/voice "
          f"与 MIDI 是否同一演奏，不要直接拿去渲染。")

if COMPARE is None or not COMPARE.is_file():
    print("skip: score-data 差异对比（--compare-score-data none 或默认文件缺失）")
else:
    old = json.load(open(COMPARE, encoding="utf-8"))["activations"]
    old_ids = {e["scoreId"] for e in old} & {e["scoreId"] for e in events}
    if old_ids:
        old_t = {e["scoreId"]: e["time"] for e in old if e["scoreId"] in old_ids}
        new_t = {e["scoreId"]: e["time"] for e in events if e["scoreId"] in old_ids}
        chg = sorted(abs(old_t[s] - new_t[s]) for s in old_ids)
        print(f"\n与现有数据共有 scoreId {len(old_ids)} 个，时间变动 P50={q(chg,.5):.3f}s max={chg[-1]:.3f}s")
