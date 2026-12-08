"""逐帧渲染：用 Edge 无头模式打开 player.html，按时刻调用 renderAt(t) 并截图，再交给 ffmpeg 合成。

只用 Python 标准库，通过 Chrome DevTools 协议（WebSocket）控制浏览器，不需要装 Playwright/Node。
可续跑：已存在的帧会跳过；中断后重新运行即可从断点继续。

用法：
    python -X utf8 demo/render_frames.py            # 渲染全部帧并合成 mp4
    python -X utf8 demo/render_frames.py --probe 0 12 30   # 只截几个时刻的单帧，用于检查
"""
import argparse
import base64
import hashlib
import json
import os
import pathlib
import socket
import struct
import subprocess
import sys
import time
import urllib.request

ROOT = pathlib.Path(__file__).resolve().parent
PAGE = (ROOT / "player.html").as_uri()
FRAMES = ROOT / "frames"
EDGE = os.environ.get("SCORE_RIBBON_BROWSER") or r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"
PORT = 9333
# 时间轴来自与三维渲染相同的 settings.json；谱带不再维护自己的时间原点。
_SETTINGS_PATH = ROOT.parents[1] / "pipeline" / "DancingNotes" / "src" / "settings.json"
if not _SETTINGS_PATH.exists():
    raise SystemExit(f"找不到共享配置 {_SETTINGS_PATH}；谱带时间轴必须与三维同源，拒绝回退。")
_SETTINGS = json.loads(_SETTINGS_PATH.read_text(encoding="utf-8"))
FPS = int(_SETTINGS["render"]["fps"])
INTRO_FRAMES = int(_SETTINGS["render"]["introFrames"])
T_START = -INTRO_FRAMES / FPS      # 片段起点（秒）：帧 0 对应音乐 -intro/fps
T_END = 40.364                     # 数据里没有 clipEnd 时的旧数据回退值


def warn_deprecated_fps_env() -> None:
    """DMP_FPS 已弃用：帧率统一来自 settings.json，环境变量不再生效。"""
    value = os.environ.get("DMP_FPS")
    if value is None:
        return
    print(f"[deprecated] DMP_FPS={value} 已弃用：谱带帧率统一读取 settings.json 的 "
          f"render.fps={FPS}。")
    if value.strip() != str(FPS):
        print(f"[deprecated] 环境变量值 {value} 被忽略，实际使用 {FPS}。")


# ---------------- 极简 WebSocket 客户端（只够 DevTools 协议用） ----------------
class WS:
    def __init__(self, url: str):
        assert url.startswith("ws://")
        hostport, path = url[5:].split("/", 1)
        host, port = hostport.split(":")
        self.s = socket.create_connection((host, int(port)))
        key = base64.b64encode(os.urandom(16)).decode()
        req = (f"GET /{path} HTTP/1.1\r\nHost: {hostport}\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n"
               f"Sec-WebSocket-Key: {key}\r\nSec-WebSocket-Version: 13\r\n\r\n")
        self.s.sendall(req.encode())
        buf = b""
        while b"\r\n\r\n" not in buf:
            buf += self.s.recv(4096)
        if b" 101 " not in buf.split(b"\r\n")[0]:
            raise RuntimeError("WebSocket 握手失败：" + buf.decode(errors="replace"))
        self.rest = buf.split(b"\r\n\r\n", 1)[1]
        self.next_id = 0

    def _recv_exact(self, n: int) -> bytes:
        while len(self.rest) < n:
            chunk = self.s.recv(1 << 20)
            if not chunk:
                raise ConnectionError("连接已关闭")
            self.rest += chunk
        out, self.rest = self.rest[:n], self.rest[n:]
        return out

    def send(self, text: str) -> None:
        data = text.encode()
        head = bytearray([0x81])
        n = len(data)
        if n < 126:
            head.append(0x80 | n)
        elif n < 65536:
            head.append(0x80 | 126); head += struct.pack(">H", n)
        else:
            head.append(0x80 | 127); head += struct.pack(">Q", n)
        mask = os.urandom(4)
        self.s.sendall(bytes(head) + mask + bytes(b ^ mask[i % 4] for i, b in enumerate(data)))

    def recv(self) -> str:
        parts = []
        while True:
            b1, b2 = self._recv_exact(2)
            n = b2 & 0x7F
            if n == 126:
                n = struct.unpack(">H", self._recv_exact(2))[0]
            elif n == 127:
                n = struct.unpack(">Q", self._recv_exact(8))[0]
            payload = self._recv_exact(n)
            if (b1 & 0x0F) in (0x9, 0xA):      # ping/pong，忽略
                continue
            parts.append(payload)
            if b1 & 0x80:
                return b"".join(parts).decode()

    def call(self, method: str, **params):
        self.next_id += 1
        mid = self.next_id
        self.send(json.dumps({"id": mid, "method": method, "params": params}))
        while True:
            msg = json.loads(self.recv())
            if msg.get("id") == mid:
                if "error" in msg:
                    raise RuntimeError(f"{method}: {msg['error']}")
                return msg.get("result", {})


def evaluate(ws: WS, expr: str):
    r = ws.call("Runtime.evaluate", expression=expr, returnByValue=True, awaitPromise=True)
    if "exceptionDetails" in r:
        raise RuntimeError("页面脚本出错：" + json.dumps(r["exceptionDetails"], ensure_ascii=False)[:1500])
    return r.get("result", {}).get("value")


def start_browser() -> subprocess.Popen:
    prof = ROOT / (".edge-profile" if PORT == 9333 else f".edge-profile-{PORT}")   # 换端口时用另一个配置目录，可与正在跑的渲染并存
    proc = subprocess.Popen([
        EDGE, "--headless=new", f"--remote-debugging-port={PORT}", f"--user-data-dir={prof}",
        *(["--enable-gpu", "--ignore-gpu-blocklist", "--use-angle=d3d11", "--enable-gpu-rasterization", "--enable-zero-copy"]
          if os.environ.get("EDGE_GPU") == "1" else []),     # 2026-11-09 试验：让无头 Edge 用显卡画
        "--window-size=1920,1080", "--hide-scrollbars", "--force-device-scale-factor=1",
        "--force-color-profile=srgb", "--disable-lcd-text", "--disable-partial-raster",
        "--allow-file-access-from-files", "--no-first-run", "--disable-extensions", "about:blank",
    ], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    for _ in range(100):
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{PORT}/json/list", timeout=1) as r:
                pages = [p for p in json.load(r) if p.get("type") == "page"]
                if pages:
                    return proc, pages[0]["webSocketDebuggerUrl"]
        except OSError:
            pass
        time.sleep(0.2)
    proc.kill()
    raise RuntimeError("Edge 无头模式没有启动")


def open_page(ws: WS, data: str) -> None:
    ws.call("Emulation.setDeviceMetricsOverride", width=1920, height=1080, deviceScaleFactor=1, mobile=False)
    if os.environ.get('DMP_ALPHA') == '1':
        ws.call('Emulation.setDefaultBackgroundColorOverride', color={'r':0,'g':0,'b':0,'a':0})
    ws.call("Page.enable")
    # 旧页面复用保护：先导航到空白页，确保不会沿用上一次运行残留的 SCORE / 帧状态
    ws.call("Page.navigate", url="about:blank")
    time.sleep(0.1)
    ws.call("Page.navigate", url=PAGE + "?data=" + data + "&static=1")   # data：相对 demo/ 的数据文件路径；static=1 关过渡
    for _ in range(300):
        time.sleep(0.1)
        try:
            if evaluate(ws, "window.READY === true"):
                return
        except RuntimeError:
            pass
    raise RuntimeError("页面 60 秒内没有就绪：" + str(evaluate(ws, "document.title")))


PNG_SIG = b"\x89PNG\r\n\x1a\n"


def _png_ok(path) -> bool:
    """PNG 可解码性 + 尺寸校验：签名、IHDR、1920x1080。"""
    try:
        with open(path, "rb") as f:
            head = f.read(33)
    except OSError:
        return False
    if len(head) < 33 or head[:8] != PNG_SIG or head[12:16] != b"IHDR":
        return False
    w = int.from_bytes(head[16:20], "big")
    h = int.from_bytes(head[20:24], "big")
    return (w, h) == (1920, 1080)


def shot(ws: WS, t: float, path: pathlib.Path, jpeg: bool = False) -> None:
    # 等两帧 rAF 再截图：renderAt 只改 DOM，合成器要下一帧才把 transform/filter 画进 surface，
    # 否则会截到上一时刻的中间态（同 t 两次渲染得到不同像素）。
    evaluate(ws, f"renderAt({t:.5f}); new Promise(r => requestAnimationFrame(() => requestAnimationFrame(() => r(true))))")
    opts = {"format": "jpeg", "quality": 92} if jpeg else {"format": "png"}
    png = ws.call("Page.captureScreenshot", captureBeyondViewport=False, fromSurface=True, **opts)["data"]
    path.write_bytes(base64.b64decode(png))


def main() -> None:
    ap = argparse.ArgumentParser()
    warn_deprecated_fps_env()
    ap.add_argument("--probe", nargs="*", type=float, help="只截这些时刻的单帧到 demo/probe/")
    ap.add_argument("--data", default="build/data.js", help="数据文件，相对 demo/，如 build_m4/data.js")
    ap.add_argument("--query", default="", help="附加到页面地址的参数，如 opdemo=1（只用于检查版式）")
    ap.add_argument("--frames", default=None, help="帧目录（默认 demo/frames）")
    ap.add_argument("--port", type=int, default=None, help="浏览器调试端口（默认 9333）；与另一个渲染同时跑时换一个，如 9334")
    ap.add_argument("--page", default=None, help="换一个页面（相对 demo/），如 credits.html（片尾）；默认 player.html")
    ap.add_argument("--allow-legacy-clip-end", action="store_true",
                    help="数据缺少 renderEnd 时允许回退到 clipEnd（旧数据兼容，会打印警告）")
    ap.add_argument("--t-end",type=float, default=None, help="片段到第几秒结束（默认 clipEnd）；乐章结尾要留出谱面滚出、余响消散的时间时用")
    ap.add_argument("--jpeg",action="store_true", help="帧用 JPEG（质量 92）截图，比 PNG 快，用于审听用的合集")
    ap.add_argument("--expect-frames", type=int, default=None,
                    help="至少要渲染的帧数；用于与三维母版对齐（如 7235），不足时按帧号补足到该数")
    args = ap.parse_args()
    global FRAMES, PORT, PAGE
    if args.page:
        PAGE = (ROOT / args.page).as_uri()
    if args.frames:
        FRAMES = pathlib.Path(args.frames)
    if args.port:
        PORT = args.port
    ext = "jpg" if args.jpeg else "png"

    proc, url = start_browser()
    try:
        ws = WS(url)
        open_page(ws, args.data + (("&" + args.query) if args.query else ""))
        info = json.loads(evaluate(ws, "JSON.stringify({clipEnd: SCORE.clipEnd || null, renderEnd: SCORE.renderEnd || null, audio: SCORE.audio || null})"))
        # 谱面覆盖终点与播放器停止点是两件事：
        #   renderEnd  数据端算出的谱面覆盖终点（推荐）
        #   clipEnd    播放器停止点，只给播放页用，故意少一个小节
        # 默认只认 renderEnd；旧数据必须显式 --allow-legacy-clip-end 才回退，且不写回 clipEnd。
        if args.t_end is not None:
            t_end = args.t_end
        elif info.get("renderEnd") is not None:
            t_end = info["renderEnd"]
        elif args.allow_legacy_clip_end:
            print("警告：数据缺少 renderEnd，按 --allow-legacy-clip-end 回退到 clipEnd")
            t_end = info["clipEnd"] or T_END
        else:
            raise RuntimeError(
                "Missing renderEnd: refusing to use clipEnd as ribbon render boundary")
        audio = info.get("audio")               # {"file": 音轨, "offset": 片段 t=0 在音轨里的秒数}；可选
        if args.probe is not None:
            pdir = ROOT / "probe" / (pathlib.Path(args.page).stem if args.page else pathlib.Path(args.data).parent.name)
            pdir.mkdir(parents=True, exist_ok=True)
            for t in args.probe:
                shot(ws, t, pdir / f"t{t:+07.2f}.png")
                print("已截图", t)
            return

        FRAMES.mkdir(parents=True, exist_ok=True)
        # 续跑只在页面和数据没变时才有意义：记一个指纹，变了就清掉旧帧重来
        h = hashlib.sha256()
        for f in ((ROOT / args.page, ROOT / "credits_data.js") if args.page else (ROOT / "player.html", ROOT / args.data)):
            h.update(f.read_bytes())
        h.update(f"{T_START},{t_end},{FPS},{args.query},{ext},{args.expect_frames},{args.page or 'player.html'}".encode())
        stamp = FRAMES / "_stamp.txt"
        if not stamp.exists() or stamp.read_text() != h.hexdigest():
            old = list(FRAMES.glob("*.png")) + list(FRAMES.glob("*.jpg"))
            for p in old:
                p.unlink()
            if old:
                print(f"页面或数据有改动，已清除旧帧 {len(old)} 张")
            stamp.write_text(h.hexdigest())
        computed = int(round((t_end - T_START) * FPS))
        if args.expect_frames is not None:
            if computed > args.expect_frames:
                raise RuntimeError(
                    f"按 t_end 计算的帧数 {computed} 超过母版帧数 {args.expect_frames}；"
                    f"检查 --t-end 或 --expect-frames")
            n = args.expect_frames   # 严格等于母版帧数：不静默补、也不允许多
        else:
            n = computed
        t0 = time.time(); done = 0
        for f in range(n):
            p = FRAMES / f"{f:05d}.{ext}"
            if p.exists() and (ext != "png" or _png_ok(p)):
                continue
            tmp = p.with_suffix(".tmp")
            shot(ws, T_START + f / FPS, tmp, args.jpeg)
            tmp.replace(p)                      # 写完再改名，中断时不留半张图
            done += 1
            if done % 100 == 0:
                print(f"{f + 1}/{n} 帧，{done / (time.time() - t0):.1f} 帧/秒", flush=True)
        expected_names = {f"{f:05d}.{ext}" for f in range(n)}
        actual_names = {p.name for p in FRAMES.glob(f"*.{ext}")}
        if actual_names != expected_names:
            missing = sorted(expected_names - actual_names)[:5]
            extra = sorted(actual_names - expected_names)[:5]
            raise RuntimeError(
                f"帧序列不连续：缺 {len(expected_names - actual_names)} 张 {missing}，"
                f"多 {len(actual_names - expected_names)} 张 {extra}")
        for p in sorted(FRAMES.glob(f"*.{ext}")):
            if ext == "png" and not _png_ok(p):
                raise RuntimeError(f"帧无法解码或尺寸不符：{p.name}")
        print(f"帧渲染完成，共 {n} 帧（连续性与解码校验通过）")
    finally:
        proc.kill()

    # 合成已移出本脚本：唯一正式入口是 pipeline/DancingNotes/scripts/mux.py
    print(f"帧目录：{FRAMES}（{n} 帧）。合成请使用 scripts/mux.py。")


if __name__ == "__main__":
    main()
