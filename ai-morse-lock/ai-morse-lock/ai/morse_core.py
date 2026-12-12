"""Loi AI: phan loai cu chi tay tu 21 landmark + Debounce FSM + Pinch keyer + bo dem Morse."""
import numpy as np

MORSE = {
    "A": ".-", "B": "-...", "C": "-.-.", "D": "-..", "E": ".", "F": "..-.", "G": "--.", "H": "....",
    "I": "..", "J": ".---", "K": "-.-", "L": ".-..", "M": "--", "N": "-.", "O": "---", "P": ".--.",
    "Q": "--.-", "R": ".-.", "S": "...", "T": "-", "U": "..-", "V": "...-", "W": ".--", "X": "-..-",
    "Y": "-.--", "Z": "--..", "0": "-----", "1": ".----", "2": "..---", "3": "...--", "4": "....-",
    "5": ".....", "6": "-....", "7": "--...", "8": "---..", "9": "----.",
}
DECODE = {v: k for k, v in MORSE.items()}


def decode(sym: str) -> str:
    return DECODE.get(sym, "?")


def encode(text: str) -> str:
    return " ".join(MORSE.get(c, "?") for c in text.upper())


# ---------------------------------------------------------------- cu chi
# Cu chi -> ky hieu gui xuong ESP32
GESTURE_TO_SYM = {
    "ONE": ".",       # 1 ngon tro            -> dot
    "TWO": "-",       # 2 ngon (V)            -> dash
    "OPEN": "/",      # xoe ban tay           -> het 1 chu
    "FOUR": "/",
    "THUMB_UP": "#",  # like                  -> gui ma
    "THREE": "<",     # 3 ngon                -> xoa ky hieu cuoi
    "ROCK": "C",      # ngon tro + ut         -> xoa het
}
NEUTRAL = {"FIST", "NONE"}   # nam tay / khong co tay = trang thai nghi (re-arm)
LEGEND = [("1 ngon", "DOT ."), ("2 ngon (V)", "DASH -"), ("Xoe tay", "HET CHU /"),
          ("Like", "GUI #"), ("3 ngon", "XOA 1 <"), ("Tro+Ut", "XOA HET C"), ("Nam tay", "NGHI")]

_PIP = {"index": 6, "middle": 10, "ring": 14, "pinky": 18}
_TIP = {"index": 8, "middle": 12, "ring": 16, "pinky": 20}


def _d(a, b) -> float:
    return float(np.hypot(a[0] - b[0], a[1] - b[1]))


def palm_size(lm) -> float:
    return _d(lm[0], lm[9]) + 1e-6


def finger_states(lm):
    """lm: mang (21,3) toa do PIXEL. Tra ve dict ngon nao duoi + kich thuoc long ban tay."""
    palm = palm_size(lm)
    up = {f: _d(lm[0], lm[_TIP[f]]) > _d(lm[0], lm[_PIP[f]]) * 1.15 for f in _TIP}
    # ngon cai duoi: dau ngon cai xa goc ngon giua va xa goc ngon tro
    up["thumb"] = _d(lm[4], lm[9]) / palm > 0.75 and _d(lm[4], lm[5]) / palm > 0.45
    return up, palm


def classify(lm) -> str:
    if lm is None:
        return "NONE"
    up, palm = finger_states(lm)
    i, m, r, p, t = up["index"], up["middle"], up["ring"], up["pinky"], up["thumb"]
    n = i + m + r + p
    if n == 0:
        # like: dau ngon cai cao hon han goc ngon tro va moi khop ngon khac (y anh nho hon = cao hon)
        if lm[4][1] < lm[5][1] - 0.35 * palm and lm[4][1] < lm[6:21, 1].min() - 0.1 * palm:
            return "THUMB_UP"
        return "FIST"
    if n == 1 and i:
        return "ONE"
    if n == 2 and i and m:
        return "TWO"
    if n == 3 and i and m and r:
        return "THREE"
    if n == 2 and i and p:
        return "ROCK"
    if n == 4:
        return "OPEN" if t else "FOUR"
    return "UNKNOWN"


# ---------------------------------------------------------------- Debounce FSM
class GestureDebouncer:
    """
    IDLE --(cu chi hop le)--> CANDIDATE --(giu on dinh >= hold_ms & >= min_frames)--> EMIT
      ^                          |  (lech > miss_tol khung)                              |
      |                          v                                                       v
      +------------- IDLE <------+            WAIT_RELEASE --(nam tay/khong tay >= release_ms)--> IDLE
    Chong rung khung hinh, chong phat lap khi giu nguyen cu chi.
    """
    IDLE, CANDIDATE, WAIT_RELEASE = "IDLE", "CANDIDATE", "WAIT_RELEASE"

    def __init__(self, hold_ms=350, min_frames=4, release_ms=200, miss_tol=2, hold_overrides=None):
        self.hold_ms, self.min_frames, self.release_ms, self.miss_tol = hold_ms, min_frames, release_ms, miss_tol
        self.hold_overrides = hold_overrides or {"THUMB_UP": 700, "ROCK": 700}
        self.reset()

    def reset(self):
        self.state, self.cand, self.t0, self.frames, self.miss, self.neutral_since = self.IDLE, None, 0.0, 0, 0, None

    def _start(self, g, now):
        self.state, self.cand, self.t0, self.frames, self.miss = self.CANDIDATE, g, now, 1, 0

    def hold_for(self, g):
        return self.hold_overrides.get(g, self.hold_ms)

    def progress(self, now) -> float:
        if self.state != self.CANDIDATE:
            return 0.0
        return min(1.0, (now - self.t0) / self.hold_for(self.cand))

    def update(self, gesture: str, now: float):
        """now: ms. Tra ve ky hieu (str) khi xac nhan, nguoc lai None."""
        sym = GESTURE_TO_SYM.get(gesture)
        if self.state == self.IDLE:
            if sym:
                self._start(gesture, now)
            return None
        if self.state == self.CANDIDATE:
            if gesture == self.cand:
                self.frames += 1
                self.miss = 0
                if now - self.t0 >= self.hold_for(gesture) and self.frames >= self.min_frames:
                    self.state, self.neutral_since = self.WAIT_RELEASE, None
                    return GESTURE_TO_SYM[gesture]
            else:
                self.miss += 1
                if self.miss > self.miss_tol:
                    if sym:
                        self._start(gesture, now)
                    else:
                        self.reset()
            return None
        # WAIT_RELEASE
        if gesture in NEUTRAL:
            if self.neutral_since is None:
                self.neutral_since = now
            if now - self.neutral_since >= self.release_ms:
                self.reset()
        else:
            self.neutral_since = None
        return None


# ---------------------------------------------------------------- Pinch keyer
class PinchKeyer:
    """Che do 'phim telegraph': cham ngon cai + ngon tro = nhan phim.
    Nhan ngan = dot, nhan dai = dash, nha > letter_gap = het chu, nha > submit_gap = gui, giu > clear_ms = xoa."""

    def __init__(self, on_thr=0.28, off_thr=0.42, dot_max_ms=300, letter_gap_ms=1000,
                 submit_gap_ms=3000, clear_ms=2000, confirm_frames=2):
        self.on_thr, self.off_thr = on_thr, off_thr
        self.dot_max, self.letter_gap, self.submit_gap, self.clear_ms = dot_max_ms, letter_gap_ms, submit_gap_ms, clear_ms
        self.confirm = confirm_frames
        self.down, self.t_down, self.t_up, self.cnt = False, 0.0, None, 0
        self.letter_pending = self.submit_pending = self.cleared = False
        self.ratio = None

    def progress(self, now) -> float:
        return min(1.0, (now - self.t_down) / self.dot_max) if self.down else 0.0

    def update(self, lm, now):
        out = []
        self.ratio = _d(lm[4], lm[8]) / palm_size(lm) if lm is not None else None
        want = self.down
        if self.ratio is None:
            want = False
        elif not self.down and self.ratio < self.on_thr:
            want = True
        elif self.down and self.ratio > self.off_thr:
            want = False
        if want != self.down:
            self.cnt += 1
            if self.cnt >= self.confirm:
                self.cnt = 0
                self.down = want
                if want:
                    self.t_down, self.cleared = now, False
                else:
                    dur = now - self.t_down
                    if not self.cleared and dur >= 60:
                        out.append("." if dur < self.dot_max else "-")
                        self.t_up = now
                        self.letter_pending = self.submit_pending = True
        else:
            self.cnt = 0
        if self.down and not self.cleared and now - self.t_down > self.clear_ms:
            self.cleared = True
            self.letter_pending = self.submit_pending = False
            out.append("C")
        if not self.down and self.t_up is not None:
            gap = now - self.t_up
            if self.letter_pending and gap >= self.letter_gap:
                self.letter_pending = False
                out.append("/")
            if self.submit_pending and gap >= self.submit_gap:
                self.submit_pending = False
                out.append("#")
        return out


# ---------------------------------------------------------------- bo dem local
class MorseBuffer:
    """Ban sao phia PC de hien thi khi khong co trang thai tu ESP32 (khong xac thuc)."""

    def __init__(self, max_len=12):
        self.text, self.cur, self.max_len, self.last = "", "", max_len, ""

    def feed(self, s: str):
        if s in ".-":
            if len(self.cur) < 6:
                self.cur += s
        elif s in "/ ":
            self._flush()
        elif s == "#":
            self._flush()
            self.last, self.text, self.cur = self.text, "", ""
        elif s == "<":
            if self.cur:
                self.cur = self.cur[:-1]
            else:
                self.text = self.text[:-1]
        elif s in "Cc":
            self.text, self.cur = "", ""

    def _flush(self):
        if self.cur:
            if len(self.text) < self.max_len:
                self.text += decode(self.cur)
            self.cur = ""
