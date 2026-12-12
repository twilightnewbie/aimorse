"""Boc MediaPipe Hands: tu dung API cu (mp.solutions) neu co, khong thi dung Tasks API (mediapipe >= 0.10.30)."""
import os
import time
import urllib.request

import cv2
import numpy as np

MODEL_URL = ("https://storage.googleapis.com/mediapipe-models/hand_landmarker/"
             "hand_landmarker/float16/latest/hand_landmarker.task")
MODEL_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "hand_landmarker.task")

HAND_CONNECTIONS = [(0, 1), (1, 2), (2, 3), (3, 4), (0, 5), (5, 6), (6, 7), (7, 8), (5, 9), (9, 10),
                    (10, 11), (11, 12), (9, 13), (13, 14), (14, 15), (15, 16), (13, 17), (17, 18),
                    (18, 19), (19, 20), (0, 17)]


class HandTracker:
    def __init__(self, max_hands=1, det_conf=0.5, track_conf=0.5, complexity=1):
        import sys
        # MediaPipe khong can TensorFlow. Chan import TF de tranh loi TF/protobuf lech phien ban (va khoi dong nhanh hon)
        sys.modules.setdefault("tensorflow", None)
        import mediapipe as mp
        self.mp = mp
        self.backend = None
        sol = getattr(mp, "solutions", None)
        if sol is not None and hasattr(sol, "hands"):
            self._hands = sol.hands.Hands(static_image_mode=False, max_num_hands=max_hands, model_complexity=complexity,
                                          min_detection_confidence=det_conf, min_tracking_confidence=track_conf)
            self.backend = "solutions"
        else:
            from mediapipe.tasks import python as mpt
            from mediapipe.tasks.python import vision
            if not os.path.exists(MODEL_PATH):
                print("[AI] Tai model hand_landmarker.task (~7.8MB)...")
                urllib.request.urlretrieve(MODEL_URL, MODEL_PATH)
            opts = vision.HandLandmarkerOptions(
                base_options=mpt.BaseOptions(model_asset_path=MODEL_PATH),
                running_mode=vision.RunningMode.VIDEO, num_hands=max_hands,
                min_hand_detection_confidence=det_conf, min_hand_presence_confidence=det_conf,
                min_tracking_confidence=track_conf)
            try:
                self._lm = vision.HandLandmarker.create_from_options(opts)
            except OSError as e:
                raise SystemExit(
                    f"[AI] Windows chan thu vien MediaPipe Tasks ({e}).\n"
                    "     Cai ban MediaPipe cu (dung API solutions, khong can DLL nay):\n"
                    "       pip uninstall -y mediapipe\n"
                    "       pip install mediapipe==0.10.21")
            self._t0 = time.monotonic()
            self._last_ts = -1
            self.backend = "tasks"
        print(f"[AI] MediaPipe {getattr(mp, '__version__', '?')} backend={self.backend}")

    def process(self, frame_bgr):
        """Tra ve list mang (21,3) toa do PIXEL (x, y, z*w)."""
        h, w = frame_bgr.shape[:2]
        rgb = cv2.cvtColor(frame_bgr, cv2.COLOR_BGR2RGB)
        hands = []
        if self.backend == "solutions":
            res = self._hands.process(rgb)
            for hl in (res.multi_hand_landmarks or []):
                hands.append(np.array([[p.x * w, p.y * h, p.z * w] for p in hl.landmark], dtype=np.float32))
        else:
            ts = int((time.monotonic() - self._t0) * 1000)
            if ts <= self._last_ts:
                ts = self._last_ts + 1
            self._last_ts = ts
            img = self.mp.Image(image_format=self.mp.ImageFormat.SRGB, data=np.ascontiguousarray(rgb))
            res = self._lm.detect_for_video(img, ts)
            for hl in (res.hand_landmarks or []):
                hands.append(np.array([[p.x * w, p.y * h, p.z * w] for p in hl], dtype=np.float32))
        return hands

    def close(self):
        try:
            (self._hands if self.backend == "solutions" else self._lm).close()
        except Exception:
            pass


def draw_hand(img, lm, color=(0, 210, 255)):
    pts = lm[:, :2].astype(int)
    for a, b in HAND_CONNECTIONS:
        cv2.line(img, tuple(pts[a]), tuple(pts[b]), (255, 255, 255), 2, cv2.LINE_AA)
    for i, p in enumerate(pts):
        cv2.circle(img, tuple(p), 5 if i in (4, 8, 12, 16, 20) else 3, color, -1, cv2.LINE_AA)
