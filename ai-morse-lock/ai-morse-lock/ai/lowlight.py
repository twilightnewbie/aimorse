"""Xu ly thieu sang: tang sang thich nghi (gamma + CLAHE + khu nhieu) va tu dieu khien den flash ESP32-CAM."""
import threading
import time
import urllib.request
from urllib.parse import urlparse

import cv2
import numpy as np


def brightness(frame) -> float:
    """Do sang trung binh 0..255 (tinh tren anh thu nho cho nhanh)."""
    small = cv2.resize(frame, (80, 60), interpolation=cv2.INTER_AREA)
    return float(cv2.cvtColor(small, cv2.COLOR_BGR2GRAY).mean())


class Enhancer:
    """Tang sang thich nghi.
    - Do sang < dark_thr: gamma (chon tu dong de dua do sang ve ~target) + CLAHE kenh L (LAB).
    - Rat toi (< 50): them loc bilateral de giam nhieu cam bien.
    mode: auto | on | off"""

    def __init__(self, mode="auto", dark_thr=90, target=120):
        self.mode, self.dark_thr, self.target = mode, dark_thr, target
        self.clahe = cv2.createCLAHE(clipLimit=2.5, tileGridSize=(8, 8))
        self._luts = {}
        self.active, self.level, self.gamma = False, 0.0, 1.0

    def _lut(self, g):
        k = round(g, 1)
        if k not in self._luts:
            self._luts[k] = np.array([((i / 255.0) ** (1.0 / k)) * 255 for i in range(256)], np.uint8)
        return self._luts[k]

    def __call__(self, frame):
        b = brightness(frame)
        self.level = b
        if self.mode == "off" or (self.mode == "auto" and b >= self.dark_thr):
            self.active, self.gamma = False, 1.0
            return frame
        self.active = True
        # gamma sao cho (b/255)^(1/g) ~ target/255
        g = np.log(max(b, 4) / 255.0) / np.log(self.target / 255.0)
        self.gamma = float(np.clip(g, 1.0, 3.0))
        out = cv2.LUT(frame, self._lut(self.gamma))
        lab = cv2.cvtColor(out, cv2.COLOR_BGR2LAB)
        l, a, bb = cv2.split(lab)
        out = cv2.cvtColor(cv2.merge((self.clahe.apply(l), a, bb)), cv2.COLOR_LAB2BGR)
        if b < 50:
            out = cv2.bilateralFilter(out, 5, 40, 40)
        return out


class FlashController:
    """Tu bat/giam den flash ESP32-CAM theo do sang (goi http://<ip>/led?v=0..255, cong 80).
    Gioi han max_duty de LED khong qua nong / choi mat."""

    def __init__(self, stream_url, enabled=True, max_duty=150):
        host = urlparse(stream_url).hostname if isinstance(stream_url, str) else None
        self.base = f"http://{host}" if host else None
        self.enabled = bool(enabled and self.base)
        self.max, self.duty, self.last, self.busy, self.ok = max_duty, 0, 0.0, False, None

    def update(self, b):
        if not self.enabled or self.busy or time.time() - self.last < 1.0:
            return
        if b < 70:
            new = min(self.max, self.duty + int((100 - b) * 0.8) + 10)
        elif b > 140 and self.duty > 0:
            new = max(0, self.duty - 30)
        else:
            return
        if abs(new - self.duty) >= 5:
            self.last = time.time()
            self._send(new)

    def _send(self, v, block=False):
        def run():
            self.busy = True
            try:
                urllib.request.urlopen(f"{self.base}/led?v={v}", timeout=2).read()
                self.duty, self.ok = v, True
            except Exception:
                self.ok = False
            finally:
                self.busy = False
        if block:
            run()
        else:
            threading.Thread(target=run, daemon=True).start()

    def off(self, block=True):
        if self.enabled and self.duty:
            self._send(0, block=block)
