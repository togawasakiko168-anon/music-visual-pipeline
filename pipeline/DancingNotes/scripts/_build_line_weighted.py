"""加权全局序列对齐（候选实验）：
匹配得分 = pitch 相等 ? max(0, 1 - residual/W) : 0，允许跳过，回溯保序。
锚点沿用同拍中位数预测。输出候选文件，不覆盖正式数据。"""
import json, pathlib, statistics
from collections import defaultdict
ROOT = pathlib.Path(r"C:\Users\21420\Documents\deepseek-harness\default-workspace\DancingNotes")
A = json.load(open(ROOT/"output/analysis/music-analysis.json", encoding="utf-8"))
G = json.load(open(ROOT/"output/geometry_line.json", encoding="utf-8"))
geo = G["notes"]
score = [n for n in A["score"]["notes"] if not n["rest"] and not n["grace"] and n.get("pitch") is not None and n["id"] in geo]
score.sort(key=lambda n: (n["measure"], n["beat"]))
midi = sorted(A["midi"]["events"], key=lambda e: e["time"])
n, m = len(score), len(midi)

# --- 基线 LCS（仅用于建立锚点） ---
dp0 = [[0]*(m+1) for _ in range(n+1)]
for i in range(1, n+1):
    pi = score[i-1]["pitch"]; dpi = dp0[i]; dpp = dp0[i-1]
    for j in range(1, m+1):
        best = dpp[j] if dpp[j] > dpi[j-1] else dpi[j-1]
        if pi == midi[j-1]["pitch"]: best = max(best, dpp[j-1] + 1)
        dpi[j] = best
i, j = n, m; pairs = []
while i > 0 and j > 0:
    if score[i-1]["pitch"] == midi[j-1]["pitch"] and dp0[i][j] == dp0[i-1][j-1] + 1:
        pairs.append((score[i-1], midi[j-1])); i -= 1; j -= 1
    elif dp0[i-1][j] >= dp0[i][j-1]: i -= 1
    else: j -= 1
pairs.reverse()
bykey = defaultdict(list)
for sn, ev in pairs: bykey[(sn["measure"], sn["beat"])].append(ev["time"])
keys = sorted(bykey); bk = [k[0]*100+k[1] for k in keys]; bt = [statistics.median(bykey[k]) for k in keys]
def beat_time(key):
    if key <= bk[0]: return bt[0]
    if key >= bk[-1]: return bt[-1]
    lo, hi = 0, len(bk)-1
    while hi-lo > 1:
        mid = (lo+hi)//2
        if bk[mid] <= key: lo = mid
        else: hi = mid
    f = (key-bk[lo])/max(1e-6, bk[hi]-bk[lo])
    return bt[lo] + (bt[hi]-bt[lo])*f
pred = [beat_time(sn["measure"]*100 + sn["beat"]) for sn in score]

# --- 用基线匹配的残差确定窗口 W ---
res = [abs(ev["time"] - beat_time(sn["measure"]*100 + sn["beat"])) for sn, ev in pairs]
res.sort()
p50, p90, p95 = res[len(res)//2], res[int(len(res)*0.9)], res[int(len(res)*0.95)]
W = round(min(0.8, max(0.30, p95)), 3)
print(f"基线残差 P50={p50:.3f} P90={p90:.3f} P95={p95:.3f} → 选定 W={W}s")

# --- 加权 DP ---
NEG = -1e18
dp = [[0.0]*(m+1) for _ in range(n+1)]
bt_dp = [[0]*(m+1) for _ in range(n+1)]  # 0=skip score, 1=skip midi, 2=match
for i in range(1, n+1):
    pi = score[i-1]["pitch"]; pi_pred = pred[i-1]
    dpi = dp[i]; dpp = dp[i-1]; bpi = bt_dp[i]
    for j in range(1, m+1):
        best = dpp[j]; move = 0
        if dpi[j-1] > best: best = dpi[j-1]; move = 1
        if pi == midi[j-1]["pitch"]:
            r = abs(midi[j-1]["time"] - pi_pred)
            if r < W:
                s = dpp[j-1] + (1.0 - r / W)
                if s > best: best = s; move = 2
        dpi[j] = best; bpi[j] = move
i, j = n, m; match = []
while i > 0 and j > 0:
    mv = bt_dp[i][j]
    if mv == 2: match.append((score[i-1], midi[j-1])); i -= 1; j -= 1
    elif mv == 1: j -= 1
    else: i -= 1
match.reverse()

def col(sn): return sn["measure"]*100 + sn["beat"]
seq = sorted(match, key=lambda p: p[1]["time"])
inv = 0
for q in range(1, len(seq)):
    if col(seq[q][0]) < col(seq[q-1][0]): inv += 1
unmatched = [sn for sn in score if sn["id"] not in {s["id"] for s, _ in match}]
r2 = sorted(abs(ev["time"] - beat_time(sn["measure"]*100 + sn["beat"])) for sn, ev in match)
def q(a, p): return a[min(len(a)-1, int(len(a)*p))] if a else 0
print(f"\n加权 DP：匹配 {len(match)}  未匹配 {len(unmatched)}  列倒退 {inv}")
print(f"残差 P50={q(r2,.5):.3f} P90={q(r2,.9):.3f} P95={q(r2,.95):.3f} max={max(r2):.3f}")
for th in (0.1,0.25,0.5,1.0): print(f"  残差 >{th}s: {sum(1 for x in r2 if x>th)}")
by = defaultdict(lambda: [0,0])
ids = {s["id"] for s,_ in match}
for sn in score:
    k = f"{sn['staff']}|{sn['voice']}"
    if sn["id"] in ids: by[k][0]+=1
    else: by[k][1]+=1
print("按声部 匹配/未匹配:", {k: tuple(v) for k,v in sorted(by.items())})
seen = defaultdict(int)
for sn, ev in match: seen[id(ev)] += 1
print("重复分配 MIDI 事件:", sum(v-1 for v in seen.values() if v>1))

t0 = min(ev["time"] for _, ev in match)
events = []
for k, (sn, ev) in enumerate(seq):
    g = geo[sn["id"]]
    events.append({"time": round(ev["time"]-t0,4), "x": round(g["x"],2), "y": round(g["y"],2),
                   "staff": sn["staff"], "voice": sn["voice"], "pitch": sn["pitch"], "velocity": ev["velocity"],
                   "duration": round(ev["duration"],4), "scoreId": sn["id"], "kind":"attack", "system":0,
                   "eventId": "e%04d" % k})
cy = statistics.median([e["y"] for e in events])
cam=[]; t=0.0
while t <= 120.45 + 1e-9:
    w2=[e for e in events if t-1.0<=e["time"]<=t+1.0]
    x=statistics.median([e["x"] for e in w2]) if w2 else (events[0]["x"] if events else G["width"]/2)
    cam.append({"time":round(t,2),"x":round(x,2),"y":round(cy,2)}); t+=0.5
data={"title":"Praeludium in D minore——Flos inter paginas positus","subtitle":"","composer":"saten ruiok",
      "svgPath":"score/score.svg","audioPath":"score/piano.wav",
      "width":G["width"],"height":G["height"],"musicDuration":120.45,
      "events":events,"activations":events,"camera":cam}
(ROOT/"src/score-data.weighted.json").write_text(json.dumps(data,ensure_ascii=False,indent=1),encoding="utf-8")

print("\n重点音符:")
mp = {sn["id"]: (sn, ev) for sn, ev in match}
for sid in ["m4n17","m4n12","m10n6","m9n22","m9n23","m1n24","m1n27"]:
    if sid in mp:
        sn, ev = mp[sid]
        r = abs(ev["time"]-beat_time(col(sn)))
        print(f"  {sid}: m{sn['measure']} b{sn['beat']} p{sn['pitch']} pred={beat_time(col(sn)):.3f} "
              f"t={ev['time']:.3f} 残差={r:.3f} x={geo[sid]['x']:.0f}")
    else:
        print(f"  {sid}: 未匹配")
