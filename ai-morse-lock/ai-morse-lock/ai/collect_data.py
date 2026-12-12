"""
Thu dataset cu chi tay (landmark) de train bo phan loai.
Chay:  python collect_data.py                                   (webcam)
       python collect_data.py --src http://172.20.10.3:81/stream --no-flip   (ESP32-CAM)
Phim:  1..8 chon nhan   SPACE bat/tat ghi   d xoa 20 mau cuoi cua nhan dang chon   q luu & thoat
Goi y: moi nhan ~200 mau, ghi o NHIEU dieu kien: sang / toi (tat bot den) / xa-gan / ca 2 tay / nghieng tay.
"""
import argparse
import csv
import os
import time

import cv2
import numpy as np

from gesture_features import LABELS
from hand_tracker import HandTracker, draw_hand
from lowlight import Enhancer
from morse_ai import Camera, text, panel, YELLOW, GREEN, RED, WHITE

HERE = os.path.dirname(os.path.abspath(__file__))
HINT = {"ONE": "1 ngon tro", "TWO": "2 ngon (V)", "OPEN": "xoe tay", "THUMB_UP": "like",
        "THREE": "3 ngon", "ROCK": "tro + ut", "FIST": "nam tay", "OTHER": "tu the bat ky khac"}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--src", default="0")
    ap.add_argument("--no-flip", action="store_true")
    ap.add_argument("--out", default=os.path.join(HERE, "dataset", "gestures.csv"))
    ap.add_argument("--enhance", choices=["auto", "on", "off"], default="auto")
    ap.add_argument("--rate", type=float, default=8, help="so mau/giay khi dang ghi")
    args = ap.parse_args()

    os.makedirs(os.path.dirname(args.out), exist_ok=True)
    new_file = not os.path.exists(args.out)
    counts = {k: 0 for k in LABELS}
    rows = []
    if not new_file:
        with open(args.out, newline="", encoding="utf-8") as f:
            for r in csv.DictReader(f):
                counts[r["label"]] = counts.get(r["label"], 0) + 1
                rows.append(r)

    cam, tracker, enh = Camera(args.src), HandTracker(), Enhancer(args.enhance)
    cur, rec, last_t, session = 0, False, 0.0, time.strftime("%Y%m%d_%H%M%S")
    win = "Thu dataset cu chi - N01"
    cv2.namedWindow(win, cv2.WINDOW_NORMAL)
    header = ["label", "light", "session", "w", "h"] + [f"{a}{i}" for i in range(21) for a in "xyz"]
    newrows = []

    while True:
        frame, _ = cam.read()
        if frame is None:
            blank = np.zeros((480, 800, 3), np.uint8)
            text(blank, f"Dang mo camera... {cam.status}"[:70], 20, 240, 0.6, YELLOW, 1)
            cv2.imshow(win, blank)
            if cv2.waitKey(100) & 0xFF == ord("q"):
                break
            continue
        if not args.no_flip:
            frame = cv2.flip(frame, 1)
        img = enh(frame)
        hands = tracker.process(img)
        lm = hands[0] if hands else None
        h, w = img.shape[:2]
        label = LABELS[cur]
        if rec and lm is not None and time.time() - last_t >= 1.0 / args.rate:
            last_t = time.time()
            newrows.append([label, round(enh.level, 1), session, w, h] + [round(float(v), 2) for v in lm.ravel()])
            counts[label] += 1
        view = img.copy()
        if lm is not None:
            draw_hand(view, lm, GREEN if rec else YELLOW)
        panel(view, 0, 0, w, 70, 0.7)
        text(view, f"NHAN: [{cur + 1}] {label} - {HINT[label]}", 10, 28, 0.7, YELLOW, 2)
        text(view, ("DANG GHI" if rec else "tam dung (SPACE de ghi)") + f" | sang {enh.level:.0f}" +
             (" (da tang sang)" if enh.active else ""), 10, 58, 0.55, RED if rec else WHITE, 1)
        panel(view, 0, h - 30 - 22 * len(LABELS), 260, h, 0.6)
        for i, k in enumerate(LABELS):
            c = counts.get(k, 0)
            text(view, f"{i + 1} {k:<9}{c:>5}", 10, h - 20 - 22 * (len(LABELS) - 1 - i), 0.5,
                 YELLOW if i == cur else (GREEN if c >= 200 else WHITE), 1)
        if lm is None:
            text(view, "Khong thay tay", w - 220, 100, 0.6, RED, 2)
        cv2.imshow(win, view)
        k = cv2.waitKey(1) & 0xFF
        if k == ord("q") or k == 27:
            break
        if ord("1") <= k <= ord(str(len(LABELS))):
            cur, rec = k - ord("1"), False
        elif k == 32:
            rec = not rec
        elif k == ord("d"):
            removed = 0
            for i in range(len(newrows) - 1, -1, -1):
                if newrows[i][0] == label and removed < 20:
                    newrows.pop(i)
                    removed += 1
            counts[label] = max(0, counts[label] - removed)

    cam.release()
    tracker.close()
    cv2.destroyAllWindows()
    if newrows:
        with open(args.out, "a", newline="", encoding="utf-8") as f:
            wr = csv.writer(f)
            if new_file:
                wr.writerow(header)
            wr.writerows(newrows)
    print(f"[DATA] them {len(newrows)} mau -> {args.out}")
    print("[DATA] tong:", {k: v for k, v in counts.items() if v})


if __name__ == "__main__":
    main()
