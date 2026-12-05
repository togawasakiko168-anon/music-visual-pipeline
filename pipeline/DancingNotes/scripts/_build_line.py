import json, pathlib, statistics
ROOT = pathlib.Path(r"C:\Users\21420\Documents\deepseek-harness\default-workspace\DancingNotes")
A = json.load(open(ROOT/"output/analysis/music-analysis.json", encoding="utf-8"))
G = json.load(open(ROOT/"output/geometry_line.json", encoding="utf-8"))
geo = G["notes"]; W, H = G["width"], G["height"]
score = [n for n in A["score"]["notes"] if not n["rest"] and not n["grace"] and n.get("pitch") is not None and n["id"] in geo]
score.sort(key=lambda n: (n["measure"], n["beat"]))
midi = sorted(A["midi"]["events"], key=lambda e: e["time"])
n, m = len(score), len(midi)
dp = [[0]*(m+1) for _ in range(n+1)]
for i in range(1, n+1):
    pi = score[i-1]["pitch"]; dpi = dp[i]; dpp = dp[i-1]
    for j in range(1, m+1):
        best = dpp[j] if dpp[j] > dpi[j-1] else dpi[j-1]
        if pi == midi[j-1]["pitch"]:
            v = dpp[j-1] + 1
            if v > best: best = v
        dpi[j] = best
i, j = n, m; pairs = []
while i > 0 and j > 0:
    if score[i-1]["pitch"] == midi[j-1]["pitch"] and dp[i][j] == dp[i-1][j-1] + 1:
        pairs.append((score[i-1], midi[j-1])); i -= 1; j -= 1
    elif dp[i-1][j] >= dp[i][j-1]: i -= 1
    else: j -= 1
pairs.reverse()
pts = sorted({(sn["measure"], sn["beat"]): ev["time"] for sn, ev in pairs}.items())
bk = [p[0][0]*100 + p[0][1] for p in pts]; bt = [p[1] for p in pts]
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
matched = {sn["id"]: ev for sn, ev in pairs}
used = {id(ev) for _, ev in pairs}
for win in (1.5,):
    for sn in score:
        if sn["id"] in matched: continue
        pred = beat_time(sn["measure"]*100 + sn["beat"])
        cands = [e for e in midi if e["pitch"] == sn["pitch"] and id(e) not in used and abs(e["time"]-pred) < win]
        if cands:
            best = min(cands, key=lambda e: abs(e["time"]-pred))
            used.add(id(best)); matched[sn["id"]] = best
for sn in score:
    if sn["id"] in matched: continue
    pred = beat_time(sn["measure"]*100 + sn["beat"])
    cands = [e for e in midi if e["pitch"] == sn["pitch"] and abs(e["time"]-pred) < 2.0]
    if cands:
        matched[sn["id"]] = min(cands, key=lambda e: abs(e["time"]-pred))
pairs2 = sorted([(sn, matched[sn["id"]]) for sn in score if sn["id"] in matched], key=lambda p: p[1]["time"])
print("score", len(score), "matched", len(pairs2))
t0 = min(ev["time"] for _, ev in pairs2)
t1 = max(ev["time"]+ev["duration"] for _, ev in pairs2)
dur = t1-t0
events = []
for k, (sn, ev) in enumerate(pairs2):
    g = geo[sn["id"]]
    events.append({"time": round(ev["time"]-t0,4), "x": round(g["x"],2), "y": round(g["y"],2),
                   "staff": sn["staff"], "voice": sn["voice"], "pitch": sn["pitch"], "velocity": ev["velocity"],
                   "duration": round(ev["duration"],4), "scoreId": sn["id"], "kind":"attack", "system":0,
                   "eventId": "e%04d" % k})
cy = statistics.median([e["y"] for e in events])
cam = []; t = 0.0
while t <= 120.45 + 1e-9:
    win = [e for e in events if t-1.0 <= e["time"] <= t+1.0]
    x = statistics.median([e["x"] for e in win]) if win else (events[0]["x"] if events else W/2)
    cam.append({"time": round(t,2), "x": round(x,2), "y": round(cy,2)})
    t += 0.5
data = {"title":"Praeludium in D minore——Flos inter paginas positus","subtitle":"","composer":"saten ruiok",
        "svgPath":"score/score.svg","audioPath":"score/piano.wav",
        "width":W,"height":H,"musicDuration":120.45,
        "events":events,"activations":events,"camera":cam}
(ROOT/"src/score-data.json").write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
print("events %d cam %d dur %.2f" % (len(events), len(cam), dur))