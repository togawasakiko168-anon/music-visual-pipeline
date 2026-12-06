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
import argparse, json, pathlib, statistics
from collections import defaultdict

ROOT = pathlib.Path(__file__).resolve().parents[1]
p = argparse.ArgumentParser()
p.add_argument("--duration", type=float, default=120.45, help="录音时长（秒），决定视频帧数")
p.add_argument("--title", default="Praeludium in D minore——Flos inter paginas positus")
p.add_argument("--composer", default="saten ruiok")
args = p.parse_args()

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

A = json.load(open(ROOT / "output/analysis/music-analysis.json", encoding="utf-8"))
G = json.load(open(ROOT / "output/geometry_line.json", encoding="utf-8"))
geo = G["notes"]
W_, H_ = G["width"], G["height"]

score_all = [n for n in A["score"]["notes"]
             if not n["rest"] and not n["grace"]
             and n.get("pitch") is not None and n["id"] in geo]
score_all.sort(key=lambda n: (n["measure"], n["beat"], n["pitch"]))
midi = sorted(A["midi"]["events"], key=lambda e: (e["time"], e["pitch"]))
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
                       "scoreId": n["id"], "kind": "attack", "system": 0})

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
    prev_t = max([gmax[s2] for s2 in msi if s2 < si], default=-9.0)
    next_t = min([gmin[s2] for s2 in msi if s2 > si], default=999.0)
    lo = max(tg - RESCUE, prev_t + 1e-4)
    hi = min(tg + RESCUE, next_t - 1e-4)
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
                   "scoreId": n["id"], "kind": "attack", "system": 0})
    rescued += 1

events.sort(key=lambda e: (e["time"], e["scoreId"]))
for k, e in enumerate(events):
    e["eventId"] = "e%04d" % k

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
    cam.append({"time": round(t, 2), "x": round(x, 2), "y": round(cy, 2)})
    t += 0.5

data = {"title": TITLE, "subtitle": "", "composer": COMPOSER,
        "svgPath": "score/score.svg", "audioPath": "score/piano.wav",
        "width": W_, "height": H_, "musicDuration": MUSIC_DURATION,
        "timeBase": "absolute", "audioLeadIn": round(min(e["time"] for e in events), 4),
        "events": events, "activations": events, "camera": cam}
outp = ROOT / "src/score-data.voicealign.json"
outp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")

# ---------- 报告 ----------
byid = {n["id"]: n for n in score_all}
print(f"MIDI 发声组 {MG}，谱面拍组 {S}，事件 {len(events)}/{len(score_all)}"
      f"（{100*len(events)/len(score_all):.1f}%），其中救援补入 {rescued} 个")
res = sorted(abs(e["time"] - pred[gi[(byid[e["scoreId"]]["measure"], byid[e["scoreId"]]["beat"])]])
             for e in events)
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
             for n in score_all if n["id"] not in matched]
(ROOT / "output/analysis/unmatched-notes.json").write_text(
    json.dumps(unmatched, ensure_ascii=False, indent=1), encoding="utf-8")
cov = len(events) / len(score_all)
print(f"未匹配 {len(unmatched)} 个（已写入 output/analysis/unmatched-notes.json）")
if cov < 0.90:
    print(f"!! 覆盖率仅 {cov*100:.1f}%，低于 90%：先检查 music-analysis.json 的 staff/voice "
          f"与 MIDI 是否同一演奏，不要直接拿去渲染。")

old = json.load(open(ROOT / "src/score-data.json", encoding="utf-8"))["activations"]
old_ids = {e["scoreId"] for e in old} & {e["scoreId"] for e in events}
if old_ids:
    old_t = {e["scoreId"]: e["time"] for e in old if e["scoreId"] in old_ids}
    new_t = {e["scoreId"]: e["time"] for e in events if e["scoreId"] in old_ids}
    chg = sorted(abs(old_t[s] - new_t[s]) for s in old_ids)
    print(f"\n与现有数据共有 scoreId {len(old_ids)} 个，时间变动 P50={q(chg,.5):.3f}s max={chg[-1]:.3f}s")
