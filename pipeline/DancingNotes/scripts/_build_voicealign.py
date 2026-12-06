"""生成候选数据 score-data.voicealign.json：逐声部加权 DP + MIDI 全局唯一 + 冲突按残差消解。
不覆盖正式 score-data.json，不改任何原始数据或运动参数。"""
import json, pathlib, statistics
from collections import defaultdict
ROOT = pathlib.Path(__file__).resolve().parents[1]  # 本目录（仓库内相对路径）
A = json.load(open(ROOT/"output/analysis/music-analysis.json", encoding="utf-8"))
G = json.load(open(ROOT/"output/geometry_line.json", encoding="utf-8"))
geo = G["notes"]; W_, H_ = G["width"], G["height"]
score_all = [n for n in A["score"]["notes"] if not n["rest"] and not n["grace"] and n.get("pitch") is not None and n["id"] in geo]
score_all.sort(key=lambda n: (n["measure"], n["beat"]))
midi = sorted(A["midi"]["events"], key=lambda e: e["time"])
m = len(midi)

def baseline_pairs(score):
    n=len(score); d=[[0]*(m+1) for _ in range(n+1)]
    for i in range(1,n+1):
        pi=score[i-1]["pitch"]; dpi=d[i]; dpp=d[i-1]
        for j in range(1,m+1):
            best=dpp[j] if dpp[j]>dpi[j-1] else dpi[j-1]
            if pi==midi[j-1]["pitch"]: best=max(best,dpp[j-1]+1)
            dpi[j]=best
    i,j=n,m; out=[]
    while i>0 and j>0:
        if score[i-1]["pitch"]==midi[j-1]["pitch"] and d[i][j]==d[i-1][j-1]+1:
            out.append((score[i-1],midi[j-1])); i-=1; j-=1
        elif d[i-1][j]>=d[i][j-1]: i-=1
        else: j-=1
    return out[::-1]

pairs0 = baseline_pairs(score_all)
bykey = defaultdict(list)
for sn,ev in pairs0: bykey[(sn["measure"],sn["beat"])].append(ev["time"])
keys=sorted(bykey); bk=[k[0]*100+k[1] for k in keys]; bt=[statistics.median(bykey[k]) for k in keys]
def beat_time(key):
    if key<=bk[0]: return bt[0]
    if key>=bk[-1]: return bt[-1]
    lo,hi=0,len(bk)-1
    while hi-lo>1:
        mid=(lo+hi)//2
        if bk[mid]<=key: lo=mid
        else: hi=mid
    f=(key-bk[lo])/max(1e-6,bk[hi]-bk[lo])
    return bt[lo]+(bt[hi]-bt[lo])*f
res0=sorted(abs(ev["time"]-beat_time(sn["measure"]*100+sn["beat"])) for sn,ev in pairs0)
W=round(min(0.8,max(0.30,res0[int(len(res0)*0.95)])),3)

def weighted_dp(score):
    n=len(score)
    pred=[beat_time(s["measure"]*100+s["beat"]) for s in score]
    dp=[[0.0]*(m+1) for _ in range(n+1)]; bd=[[0]*(m+1) for _ in range(n+1)]
    for i in range(1,n+1):
        pi=score[i-1]["pitch"]; pp=pred[i-1]; dpi=dp[i]; dpp=dp[i-1]; bpi=bd[i]
        for j in range(1,m+1):
            best=dpp[j]; mv=0
            if dpi[j-1]>best: best=dpi[j-1]; mv=1
            if pi==midi[j-1]["pitch"]:
                r=abs(midi[j-1]["time"]-pp)
                if r<W:
                    s=dpp[j-1]+(1.0-r/W)
                    if s>best: best=s; mv=2
            dpi[j]=best; bpi[j]=mv
    i,j=n,m; out=[]
    while i>0 and j>0:
        mv=bd[i][j]
        if mv==2: out.append((score[i-1],midi[j-1])); i-=1; j-=1
        elif mv==1: j-=1
        else: i-=1
    return out[::-1]

voices=defaultdict(list)
for s in score_all: voices[f"{s['staff']}|{s['voice']}"].append(s)
claims=[]
for k,ss in sorted(voices.items()):
    ss.sort(key=lambda n:(n["measure"],n["beat"]))
    for sn,ev in weighted_dp(ss):
        claims.append((k,sn,ev,abs(ev["time"]-beat_time(sn["measure"]*100+sn["beat"]))))

byev=defaultdict(list)
for c in claims: byev[id(c[2])].append(c)
final=[]; conflicts=0
for eid, lst in byev.items():
    lst.sort(key=lambda x: x[3])
    if len(lst)>1: conflicts+=1
    final.append(lst[0])
final.sort(key=lambda c: c[2]["time"])

# 事件时间保持 MIDI/录音的绝对时间轴，不减 t0。
# 减 t0 等于假设录音开头没有静音；录音一旦有前导静音（BWV578 实测 0.518s），
# 画面就会比声音早整整一个 t0，而且合成时必须按曲子手工裁剪才对得上。
# t0 只作为 audioLeadIn 元数据写出：它是「首事件在原始时间轴上的位置」，
# 不是要在合成时再叠加的延迟——合成只补入场 5 帧（adelay=83）。
t0=min(ev["time"] for _,_,ev,_ in final); t1=max(ev["time"]+ev["duration"] for _,_,ev,_ in final)
events=[]
for k,(vkey,sn,ev,r) in enumerate(final):
    g=geo[sn["id"]]
    events.append({"time": round(ev["time"],4), "x": round(g["x"],2), "y": round(g["y"],2),
                   "staff": sn["staff"], "voice": sn["voice"], "pitch": sn["pitch"], "velocity": ev["velocity"],
                   "duration": round(ev["duration"],4), "scoreId": sn["id"], "kind":"attack", "system":0,
                   "eventId": "e%04d" % k})
cy=statistics.median([e["y"] for e in events])

# 相机尾部策略（换曲时按需要拨）：
#   True  = 采样窗口内没有事件时保持上一个机位，曲终镜头停在最后一小节。
#   False = 旧行为：回落到 events[0].x，曲终会把镜头一把甩回第一小节。
# 影响范围不止曲终：只要某个 0.5s 窗口里没有事件，True 就沿用上一机位。
# 这个分支只改 x 的取值，不改 y、不改进出事件集，所以曲中空窗是否会变化，要看数据里
# 到底有没有空窗（用 _va_diff 之类的数组对比确认，不要凭注释推断）。
CAMERA_TAIL_HOLD = True

# 换曲只改这一处：相机关键帧生成到哪、结构检查判什么为超时长、写进 JSON 的 musicDuration，
# 三处共用同一个值，不要另设第二份。
MUSIC_DURATION = 120.45

cam=[]; t=0.0
lastx=(events[0]["x"] if events else W_/2)
while t<=MUSIC_DURATION+1e-9:
    w2=[e for e in events if t-1.0<=e["time"]<=t+1.0]
    if w2:
        lastx=statistics.median([e["x"] for e in w2])
    x = lastx if CAMERA_TAIL_HOLD or w2 else (events[0]["x"] if events else W_/2)
    cam.append({"time":round(t,2),"x":round(x,2),"y":round(cy,2)}); t+=0.5
data={"title":"Praeludium in D minore——Flos inter paginas positus","subtitle":"","composer":"saten ruiok",
      "svgPath":"score/score.svg","audioPath":"score/piano.wav",
      "width":W_,"height":H_,"musicDuration":MUSIC_DURATION,
      "timeBase":"absolute","audioLeadIn":round(t0,4),
      "events":events,"activations":events,"camera":cam}
outp=ROOT/"src/score-data.voicealign.json"
outp.write_text(json.dumps(data,ensure_ascii=False,indent=1),encoding="utf-8")

r_all=sorted(abs(ev["time"]-beat_time(sn["measure"]*100+sn["beat"])) for _,sn,ev,_ in final)
def q(a,p): return a[min(len(a)-1,int(len(a)*p))]
print(f"W={W}s  总事件 {len(events)}  覆盖率 {len(events)/len(score_all)*100:.1f}%  事件竞争 {conflicts} 处")
print(f"残差 P50={q(r_all,.5):.4f} P90={q(r_all,.9):.4f} P95={q(r_all,.95):.4f} max={r_all[-1]:.4f}")
per=defaultdict(int)
for _,sn,_,_ in final: per[f"{sn['staff']}|{sn['voice']}"]+=1
print("按声部匹配:", dict(sorted(per.items())))
print("重复分配:", sum(1 for v in byev.values() if len(v)>1) - conflicts)
# 声部内倒退
for k in sorted(voices):
    seq=sorted([(sn,ev) for _,sn,ev,_ in final if f"{sn['staff']}|{sn['voice']}"==k], key=lambda p:p[1]["time"])
    inv=sum(1 for i in range(1,len(seq)) if seq[i][0]["measure"]*100+seq[i][0]["beat"]<seq[i-1][0]["measure"]*100+seq[i-1][0]["beat"])
    print(f"  {k}: 匹配 {len(seq)} 倒退 {inv}")

# 与正式数据对比
old=json.load(open(ROOT/"src/score-data.json",encoding="utf-8"))["activations"]
old_ids={e["scoreId"] for e in old}; new_ids={e["scoreId"] for e in events}
old_t={e["scoreId"]:e["time"] for e in old}; new_t={e["scoreId"]:e["time"] for e in events}
print(f"\n与正式数据对比: 正式 {len(old)} 事件，候选 {len(events)}")
print(f"  候选新增 scoreId: {len(new_ids-old_ids)}   候选中缺失: {len(old_ids-new_ids)}")
chg=[abs(old_t[s]-new_t[s]) for s in (old_ids & new_ids)]
chg.sort()
if chg: print(f"  共有 scoreId 时间变动: P50={q(chg,.5):.3f}s  P90={q(chg,.9):.3f}s  max={chg[-1]:.3f}s")
print("\n结构检查:")
times=[e["time"] for e in events]
print("  时间非递减:", all(times[i]<=times[i+1] for i in range(len(times)-1)))
print("  负时间:", sum(1 for t in times if t<0), " 超时长:", sum(1 for t in times if t>MUSIC_DURATION))
need={"time","x","y","staff","voice","pitch","velocity","duration","scoreId","kind","system","eventId"}
print("  字段完整:", all(need<=set(e) for e in events))
print("  scoreId 唯一:", len(new_ids)==len(events))
