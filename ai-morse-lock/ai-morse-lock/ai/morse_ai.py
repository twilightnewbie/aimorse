"""
AI MORSE LOCK - Middleware AI (PC)
Webcam / ESP32-CAM -> MediaPipe Hands -> phan loai cu chi -> Debounce FSM -> ky hieu Morse -> MQTT -> ESP32

Chay:  python morse_ai.py                       (webcam 0, che do cu chi)
       python morse_ai.py --mode pinch          (che do phim telegraph bang cham 2 ngon)
       python morse_ai.py --src http://IP:81/stream   (ESP32-CAM)
Phim:  z=dot  x=dash  space=het chu  enter=gui  backspace=xoa1  c=xoa het
       m=doi che do  p=chup anh  h=an/hien huong dan  q/esc=thoat
"""
import argparse
import json
import os
import threading
import time
from collections import deque

import cv2
import numpy as np

import config as C
from hand_tracker import HandTracker, draw_hand
from lowlight import Enhancer, FlashController, brightness
from morse_core import (LEGEND, GestureDebouncer, MorseBuffer, PinchKeyer, classify)

FONT = cv2.FONT_HERSHEY_SIMPLEX
BLUE, YELLOW, GREEN, RED, ORANGE, WHITE, GRAY = (170, 91, 0), (0, 210, 255), (60, 180, 60), (40, 40, 220), (0, 140, 255), (255, 255, 255), (160, 160, 160)
CAP_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "captures")


# ---------------------------------------------------------------- camera
class Camera:
    """Doc khung hinh o luong rieng.
    - Webcam: OpenCV VideoCapture.
    - URL http (ESP32-CAM): tu doc MJPEG bang requests (khong can FFmpeg cua OpenCV), tu ket noi lai."""

    def __init__(self, src: str, width=1280, height=720):
        self.src = int(src) if src.isdigit() else src
        self.width, self.height = width, height
        self.frame, self.seq, self.lock, self.running = None, 0, threading.Lock(), True
        self.status = "dang ket noi..."
        self.cap = None
        self.paused = False
        target = self._loop_http if isinstance(self.src, str) and self.src.startswith("http") else self._loop_cv
        threading.Thread(target=target, daemon=True).start()

    def pause(self, p: bool):
        """Che do cho: ngat stream / tat webcam de tiet kiem nang luong."""
        if p != self.paused:
            self.paused = p
            self.status = "tam dung (che do cho)" if p else "dang ket noi..."

    def _push(self, f):
        with self.lock:
            self.frame, self.seq = f, self.seq + 1

    # ---------- ESP32-CAM / MJPEG qua HTTP
    def _loop_http(self):
        import requests
        while self.running:
            if self.paused:
                time.sleep(0.2)
                continue
            try:
                print(f"[CAM] ket noi {self.src} ...")
                with requests.get(self.src, stream=True, timeout=(5, 10)) as r:
                    r.raise_for_status()
                    buf, first = b"", True
                    for chunk in r.iter_content(chunk_size=8192):
                        if not self.running:
                            return
                        if self.paused:
                            print("[CAM] che do cho -> ngat stream")
                            break
                        buf += chunk
                        a = buf.find(b"\xff\xd8")
                        b = buf.find(b"\xff\xd9", a + 2)
                        if a != -1 and b != -1:
                            jpg, buf = buf[a:b + 2], buf[b + 2:]
                            f = cv2.imdecode(np.frombuffer(jpg, np.uint8), cv2.IMREAD_COLOR)
                            if f is not None:
                                if first:
                                    print(f"[CAM] OK {f.shape[1]}x{f.shape[0]}")
                                    first = False
                                self.status = "OK"
                                self._push(f)
                        if len(buf) > 2_000_000:
                            buf = b""
            except Exception as e:
                msg = str(e)
                if "Max retries" in msg or "timed out" in msg or "ConnectTimeout" in type(e).__name__:
                    msg = "khong ket noi duoc (sai IP / laptop chua vao cung hotspot / ESP32-CAM dang stream cho trinh duyet khac)"
                self.status = msg[:120]
                print(f"[CAM] loi: {self.status} -> thu lai sau 2s")
                time.sleep(2)

    # ---------- webcam
    def _open_cv(self):
        if isinstance(self.src, int) and os.name == "nt":
            self.cap = cv2.VideoCapture(self.src, cv2.CAP_DSHOW)
        else:
            self.cap = cv2.VideoCapture(self.src)
        if isinstance(self.src, int):
            self.cap.set(cv2.CAP_PROP_FRAME_WIDTH, self.width)
            self.cap.set(cv2.CAP_PROP_FRAME_HEIGHT, self.height)
        self.cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)
        self.status = "OK" if self.cap.isOpened() else "khong mo duoc camera"

    def _loop_cv(self):
        self._open_cv()
        fails = 0
        while self.running:
            if self.paused:
                if self.cap is not None and self.cap.isOpened():
                    self.cap.release()
                time.sleep(0.2)
                continue
            if self.cap is None or not self.cap.isOpened():
                self._open_cv()
            ok, f = self.cap.read()
            if not ok:
                fails += 1
                time.sleep(0.05)
                if fails > 40:          # mat hinh ~2s -> mo lai
                    self.status = "mat hinh, dang mo lai camera..."
                    self.cap.release()
                    time.sleep(1)
                    self._open_cv()
                    fails = 0
                continue
            fails = 0
            self._push(f)

    def read(self):
        with self.lock:
            return self.frame, self.seq

    def release(self):
        self.running = False
        time.sleep(0.1)
        if self.cap is not None:
            self.cap.release()


# ---------------------------------------------------------------- MQTT
class Link:
    def __init__(self, enabled: bool, mode_name: str):
        self.enabled, self.connected = enabled, False
        self.state, self.state_ts, self.esp = {}, 0.0, "?"
        self.pres_ts = 0.0                     # lan cuoi IR thay nguoi
        self.events = deque(maxlen=5)
        self.snap_reasons = deque()
        self._lock = threading.Lock()
        if not enabled:
            return
        self.cli = C.make_mqtt("n01-ai")
        self.cli.will_set(C.T_AI_STATUS, "offline", qos=1, retain=True)
        self.cli.on_connect = self._on_connect
        self.cli.on_disconnect = lambda *a: setattr(self, "connected", False)
        self.cli.on_message = self._on_message
        self.cli.reconnect_delay_set(1, 10)
        self.mode_name = mode_name
        self.cli.connect_async(C.BROKER, C.PORT, keepalive=30)
        self.cli.loop_start()

    def _on_connect(self, client, userdata, flags, rc, *args):
        self.connected = C.rc_ok(rc)
        if self.connected:
            client.subscribe([(C.T_STATE, 1), (C.T_EVENT, 1), (C.T_STATUS, 1), (C.T_AI_CMD, 1)])
            client.publish(C.T_AI_STATUS, "online", qos=1, retain=True)
            client.publish(C.T_CMD, json.dumps({"cmd": "status"}), qos=1)
            print(f"[MQTT] da ket noi {C.BROKER}  base={C.BASE}")

    def _on_message(self, client, userdata, msg):
        try:
            if msg.topic == C.T_STATE:
                self.state, self.state_ts = json.loads(msg.payload), time.time()
                self.esp = "online"
                if self.state.get("presence"):
                    self.pres_ts = time.time()
            elif msg.topic == C.T_STATUS:
                self.esp = msg.payload.decode(errors="ignore")
            elif msg.topic == C.T_EVENT:
                e = json.loads(msg.payload)
                if e.get("type") in ("PRESENCE", "INTRUDER"):
                    self.pres_ts = time.time()
                with self._lock:
                    self.events.appendleft((time.strftime("%H:%M:%S"), e.get("type", "?"), e.get("src", "")))
                    if e.get("type") in C.SNAP_EVENTS:
                        self.snap_reasons.append(e["type"].lower())
            elif msg.topic == C.T_AI_CMD:
                cmd = msg.payload.decode(errors="ignore")
                if cmd.startswith("snap"):
                    with self._lock:
                        self.snap_reasons.append(cmd.split(":", 1)[1] if ":" in cmd else "request")
        except Exception as ex:
            print("[MQTT] loi xu ly:", ex)

    def presence_age(self):
        """Giay tu lan cuoi IR thay nguoi; 0 = dang co nguoi; None = khong biet (ESP32 offline)."""
        if not self.esp_live():
            return None
        if self.state.get("presence"):
            return 0.0
        return time.time() - self.pres_ts if self.pres_ts else float("inf")

    def has_snap(self):
        return bool(self.snap_reasons)

    def pop_snap(self):
        with self._lock:
            return self.snap_reasons.popleft() if self.snap_reasons else None

    def send_sym(self, s: str):
        if self.enabled and self.connected:
            self.cli.publish(C.T_SYM, s, qos=1)

    def send_snapshot(self, jpg: bytes, reason: str):
        if self.enabled and self.connected:
            self.cli.publish(f"{C.T_SNAPSHOT}/{reason}", jpg, qos=1)

    def esp_live(self) -> bool:
        # Song neu vua nhan trang thai (ESP32 gui moi 10s). Khong tin co "offline" retained cu (LWT phien truoc).
        return self.enabled and self.connected and time.time() - self.state_ts < 25

    def close(self):
        if self.enabled:
            try:
                self.cli.publish(C.T_AI_STATUS, "offline", qos=1, retain=True).wait_for_publish(2)
            except Exception:
                pass
            self.cli.loop_stop()
            self.cli.disconnect()


# ---------------------------------------------------------------- HUD
def panel(img, x1, y1, x2, y2, alpha=0.55, color=(25, 25, 25)):
    sub = img[y1:y2, x1:x2]
    img[y1:y2, x1:x2] = cv2.addWeighted(sub, 1 - alpha, np.full_like(sub, color), alpha, 0)


def text(img, s, x, y, scale=0.6, color=WHITE, th=1):
    cv2.putText(img, s, (x + 2, y + 2), FONT, scale, (0, 0, 0), th, cv2.LINE_AA)
    cv2.putText(img, s, (x, y), FONT, scale, color, th, cv2.LINE_AA)


def draw_hud(img, ctx):
    h, w = img.shape[:2]
    panel(img, 0, 0, w, 44, 0.75, BLUE)
    cv2.rectangle(img, (0, 44), (w, 48), YELLOW, -1)
    text(img, "AI MORSE SMART LOCK - N01 HUIT", 12, 30, 0.75, WHITE, 2)
    mq = "MQTT OK" if ctx["link"].connected else ("MQTT ..." if ctx["link"].enabled else "OFFLINE")
    info = f"{ctx['mode'].upper()} | {ctx['fps']:.0f} FPS | {mq} | ESP32 {'online' if ctx['link'].esp_live() else 'offline'}"
    (tw, _), _ = cv2.getTextSize(info, FONT, 0.55, 1)
    if w - tw - 12 > 470:
        text(img, info, w - tw - 12, 30, 0.55)
    else:
        text(img, info, w - tw - 12, 72, 0.55, YELLOW)

    # trang thai khoa tu ESP32
    st = ctx["link"].state if ctx["link"].esp_live() else {}
    lock = st.get("lock", "N/A")
    lockout = int(st.get("lockout", 0)) - int(time.time() - ctx["link"].state_ts) if st else 0
    if lockout > 0:
        badge, col = f"LOCKOUT {lockout}s", ORANGE
    elif lock == "UNLOCKED":
        badge, col = "UNLOCKED", GREEN
    elif lock == "LOCKED":
        badge, col = "LOCKED", RED
    else:
        badge, col = "ESP32 ?", GRAY
    (bw, _), _ = cv2.getTextSize(badge, FONT, 1.0, 2)
    cv2.rectangle(img, (12, 60), (32 + bw, 104), col, -1)
    text(img, badge, 22, 94, 1.0, WHITE, 2)
    if st:
        text(img, f"Cua: {st.get('door', '?')}   PIR: {'CO' if st.get('presence') else '--'}   "
                  f"Sai: {st.get('fails', 0)}/{st.get('maxFails', 3)}   Away: {'ON' if st.get('away') else 'OFF'}",
             12, 130, 0.55, WHITE)

    # vung nhap
    panel(img, 0, h - 120, w, h, 0.65)
    if st:
        typed, cur = st.get("input", ""), st.get("sym", "")
    else:
        typed, cur = ctx["buf"].text, ctx["buf"].cur
    text(img, "MA:", 14, h - 75, 0.8, YELLOW, 2)
    text(img, (typed or "") + (" [" + cur + "]" if cur else ""), 80, h - 72, 1.3, WHITE, 3)
    flash = ctx["flash"]
    if flash and time.time() - flash[1] < 0.6:
        text(img, f"+ {flash[0]}", w - 160, h - 70, 1.6, YELLOW, 3)
    text(img, ctx["status_line"], 14, h - 22, 0.6, GRAY)
    # thanh tien trinh giu cu chi / nhan phim
    pr = ctx["progress"]
    if pr > 0:
        cv2.rectangle(img, (14, h - 45), (14 + int((w - 28) * pr), h - 37), YELLOW if pr < 1 else GREEN, -1)

    # huong dan + log
    if ctx["show_help"]:
        x0, y0 = w - 250, (60 if w >= 1000 else 84)
        panel(img, x0, y0, w - 10, y0 + 26 * (len(LEGEND) + 1) + 10, 0.6)
        if ctx["mode"] == "gesture":
            text(img, "CU CHI -> LENH", x0 + 10, y0 + 24, 0.55, YELLOW)
            for k, (g, a) in enumerate(LEGEND):
                text(img, f"{g:<11}{a}", x0 + 10, y0 + 50 + 26 * k, 0.5)
        else:
            text(img, "PINCH (cai+tro cham)", x0 + 10, y0 + 24, 0.55, YELLOW)
            for k, s in enumerate(["cham ngan = DOT", "cham dai  = DASH", "nha 1s    = het chu",
                                   "nha 3s    = GUI", "giu 2s    = XOA HET", "bo tay ra = GUI"]):
                text(img, s, x0 + 10, y0 + 50 + 26 * k, 0.5)
    ev = list(ctx["link"].events)
    if ev:
        y0 = h - 130 - 22 * len(ev)
        panel(img, w - 330, y0 - 18, w - 10, h - 126, 0.55)
        for k, (t, typ, src) in enumerate(ev):
            c = GREEN if typ == "UNLOCK" else RED if typ in ("WRONG_CODE", "LOCKOUT", "FORCED_OPEN", "INTRUDER") else WHITE
            text(img, f"{t} {typ} {src}"[:34], w - 322, y0 + 22 * k, 0.5, c)


# ---------------------------------------------------------------- main
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--src", default="0", help="0/1.. = webcam, hoac URL MJPEG cua ESP32-CAM")
    ap.add_argument("--mode", choices=["gesture", "pinch"], default="gesture")
    ap.add_argument("--no-mqtt", action="store_true", help="chay offline, chi hien thi")
    ap.add_argument("--no-flip", action="store_true", help="khong lat guong (ESP32-CAM)")
    ap.add_argument("--hold", type=int, default=350, help="ms giu cu chi de xac nhan")
    ap.add_argument("--enhance", choices=["auto", "on", "off"], default="auto", help="tang sang khi thieu sang")
    ap.add_argument("--no-flash", action="store_true", help="khong tu bat den flash ESP32-CAM")
    ap.add_argument("--clf", default=os.path.join(os.path.dirname(os.path.abspath(__file__)), "models", "gesture_clf.joblib"),
                    help="model cu chi da train (khong co thi dung luat)")
    ap.add_argument("--conf", type=float, default=0.6, help="nguong tin cay cua model")
    ap.add_argument("--no-ir-gate", action="store_true", help="nhan cu chi ca khi IR khong thay nguoi")
    ap.add_argument("--no-standby", action="store_true", help="khong vao che do cho khi vang nguoi")
    ap.add_argument("--standby-after", type=float, default=2, help="giay sau khi ESP32 ngu -> AI vao che do cho")
    args = ap.parse_args()

    os.makedirs(CAP_DIR, exist_ok=True)
    tracker = HandTracker()
    cam = Camera(args.src)
    enh = Enhancer(args.enhance)
    flash = FlashController(args.src, enabled=not args.no_flash and str(args.src).startswith("http"))
    gmodel = None
    if args.clf and os.path.exists(args.clf):
        try:
            from gesture_features import GestureModel
            gmodel = GestureModel(args.clf, args.conf)
            print(f"[AI] dung model cu chi da train: {gmodel.name} (val acc {gmodel.acc})")
        except Exception as ex:
            print("[AI] khong nap duoc model, dung luat:", ex)
    else:
        print("[AI] chua co model train -> dung luat hinh hoc (chay collect_data.py + train_gesture.py de train)")
    link = Link(not args.no_mqtt, args.mode)
    deb = GestureDebouncer(hold_ms=args.hold)
    keyer = PinchKeyer()
    buf = MorseBuffer()
    ctx = {"mode": args.mode, "fps": 0.0, "link": link, "buf": buf, "flash": None, "progress": 0.0,
           "status_line": "", "show_help": True}
    win = "AI Morse Lock - N01"
    cv2.namedWindow(win, cv2.WINDOW_NORMAL)
    last_seq, t_prev = -1, time.time()
    GATE_S = 5.0                                    # IR het thay nguoi qua 5s -> bo qua cu chi
    wake_until, standby, resume_seq, last_view = 0.0, False, -1, None

    def emit(s, why):
        link.send_sym(s)
        buf.feed(s)
        ctx["flash"] = (s, time.time())
        print(f"[SYM] {s!r:5} ({why})")

    def snapshot(frame, reason):
        ok, jpg = cv2.imencode(".jpg", cv2.resize(frame, (640, int(640 * frame.shape[0] / frame.shape[1]))),
                               [cv2.IMWRITE_JPEG_QUALITY, 75])
        if not ok:
            return
        path = os.path.join(CAP_DIR, f"{time.strftime('%Y%m%d_%H%M%S')}_{reason}.jpg")
        with open(path, "wb") as f:
            f.write(jpg.tobytes())
        link.send_snapshot(jpg.tobytes(), reason)
        print(f"[SNAP] {reason} -> {path}")

    try:
        while True:
            age = link.presence_age()
            ir_known = age is not None
            present = args.no_ir_gate or not ir_known or age <= GATE_S
            active = (args.no_standby or not ir_known or age <= args.standby_after
                      or time.time() < wake_until or link.has_snap())
            if not active:                              # ---- CHE DO CHO
                if not standby:
                    standby = True
                    cam.pause(True)
                    flash.off(block=False)
                    deb.reset()
                    print("[AI] khong co nguoi -> che do cho (tat stream, tat den, dung nhan dien)")
                view = (last_view // 3) if last_view is not None else np.zeros((540, 960, 3), np.uint8)
                vh, vw = view.shape[:2]
                panel(view, 0, vh // 2 - 70, vw, vh // 2 + 70, 0.7)
                text(view, "CHE DO CHO - khong co nguoi truoc cua", 30, vh // 2 - 20, 0.9, YELLOW, 2)
                text(view, "Cam bien IR thay nguoi se tu bat lai camera  |  w = bat ngay  |  q = thoat",
                     30, vh // 2 + 25, 0.55, WHITE, 1)
                cv2.imshow(win, view)
                k = cv2.waitKey(150) & 0xFF
                if k in (27, ord("q")):
                    break
                if k == ord("w"):
                    wake_until = time.time() + 30
                if cv2.getWindowProperty(win, cv2.WND_PROP_VISIBLE) < 1:
                    break
                continue
            if standby:
                standby = False
                cam.pause(False)
                resume_seq = cam.read()[1]
                print("[AI] co nguoi -> bat lai camera")
            frame, seq = cam.read()
            if frame is None:
                blank = np.zeros((480, 800, 3), np.uint8)
                text(blank, f"Dang mo camera: {args.src}", 30, 220, 0.7, YELLOW, 2)
                text(blank, cam.status[:60], 30, 260, 0.6, WHITE, 1)
                text(blank, cam.status[60:120], 30, 290, 0.6, WHITE, 1)
                cv2.imshow(win, blank)
                if cv2.waitKey(100) & 0xFF in (27, ord("q")):
                    break
                continue
            if seq == last_seq:
                time.sleep(0.003)
                if cv2.waitKey(1) & 0xFF in (27, ord("q")):
                    break
                continue
            last_seq = seq
            if not args.no_flip:
                frame = cv2.flip(frame, 1)
            flash.update(brightness(frame))
            frame = enh(frame)                            # tang sang neu thieu sang
            clean = frame.copy()
            now_ms = time.monotonic() * 1000

            hands = tracker.process(frame)
            lm = hands[0] if hands else None
            if frame.shape[1] < 960:                      # anh nho (ESP32-CAM) -> phong to de HUD de doc
                k = 960 / frame.shape[1]
                frame = cv2.resize(frame, (960, int(frame.shape[0] * k)))
                clean = cv2.resize(clean, (960, int(clean.shape[0] * k)))
                if lm is not None:
                    lm = lm * np.array([k, k, k], dtype=np.float32)
            irtxt = " | IR: ?" if not ir_known else (" | IR: CO NGUOI" if age <= GATE_S else " | IR: trong -> bo qua cu chi")
            light = irtxt + f" | sang {enh.level:.0f}" + (f" +tang x{enh.gamma:.1f}" if enh.active else "") + (f" | den {flash.duty}" if flash.enabled else "")
            if ctx["mode"] == "gesture":
                if gmodel is not None:
                    g, conf = gmodel.predict(lm)
                    gtxt = f"{g} {conf:.0%}"
                else:
                    g = classify(lm)
                    gtxt = g
                if present:
                    s = deb.update(g, now_ms)
                    if s:
                        emit(s, g)
                else:
                    deb.reset()
                ctx["progress"] = deb.progress(now_ms)
                ctx["status_line"] = f"Cu chi: {gtxt:<13} FSM: {deb.state}" + light
            else:
                for s in keyer.update(lm if present else None, now_ms):
                    emit(s, "pinch")
                ctx["progress"] = keyer.progress(now_ms)
                r = f"{keyer.ratio:.2f}" if keyer.ratio is not None else "--"
                ctx["status_line"] = f"Pinch ratio: {r}   Phim: {'NHAN' if keyer.down else 'NHA'}" + light
            if lm is not None:
                draw_hand(frame, lm, GREEN if ctx["progress"] >= 1 else YELLOW)

            if seq > resume_seq + 3:                   # doi vai khung sau khi bat lai camera (anh moi, da on dinh sang)
                reason = link.pop_snap()
                if reason:
                    snapshot(clean, reason)

            dt = time.time() - t_prev
            t_prev = time.time()
            ctx["fps"] = 0.9 * ctx["fps"] + 0.1 * (1 / dt if dt > 0 else 0)
            draw_hud(frame, ctx)
            last_view = frame
            cv2.imshow(win, frame)

            k = cv2.waitKeyEx(1)
            kk = k & 0xFF if k != -1 else -1
            if kk in (27, ord("q")):
                break
            keymap = {ord("z"): ".", ord("x"): "-", 32: "/", 13: "#", 8: "<", ord("c"): "C"}
            if kk in keymap:
                emit(keymap[kk], "phim")
            elif kk == ord("m"):
                ctx["mode"] = "pinch" if ctx["mode"] == "gesture" else "gesture"
                deb.reset()
                print("[AI] che do:", ctx["mode"])
            elif kk == ord("p"):
                snapshot(clean, "manual")
            elif kk == ord("h"):
                ctx["show_help"] = not ctx["show_help"]
            if cv2.getWindowProperty(win, cv2.WND_PROP_VISIBLE) < 1:
                break
    finally:
        flash.off()
        cam.release()
        tracker.close()
        link.close()
        cv2.destroyAllWindows()


if __name__ == "__main__":
    main()
