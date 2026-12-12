"""
Train bo phan loai cu chi tu dataset landmark (dataset/gestures.csv) -> models/gesture_clf.joblib
Chay:  python train_gesture.py
So sanh RandomForest / MLP, chon model tot nhat theo do chinh xac tap kiem tra,
bao cao rieng do chinh xac tren mau THIEU SANG, luu ma tran nham lan (models/confusion_matrix.png).
"""
import argparse
import csv
import os
import time

import numpy as np
from sklearn.ensemble import RandomForestClassifier
from sklearn.metrics import accuracy_score, classification_report, confusion_matrix
from sklearn.model_selection import train_test_split
from sklearn.neural_network import MLPClassifier
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

from gesture_features import FEATURE_VERSION, augment, features

HERE = os.path.dirname(os.path.abspath(__file__))


def load(path):
    lms, ys, light = [], [], []
    with open(path, newline="", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            lm = np.array([[float(r[f"x{i}"]), float(r[f"y{i}"]), float(r[f"z{i}"])] for i in range(21)], np.float32)
            lms.append(lm)
            ys.append(r["label"])
            light.append(float(r.get("light") or 0))
    return lms, np.array(ys), np.array(light)


def build(lms, ys, rng, aug):
    X, Y = [], []
    for lm, y in zip(lms, ys):
        X.append(features(lm))
        Y.append(y)
        if aug:
            for a in augment(lm, rng, aug):
                X.append(features(a))
                Y.append(y)
    return np.stack(X), np.array(Y)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", default=os.path.join(HERE, "dataset", "gestures.csv"))
    ap.add_argument("--out", default=os.path.join(HERE, "models", "gesture_clf.joblib"))
    ap.add_argument("--aug", type=int, default=4, help="so mau tang cuong / mau goc")
    ap.add_argument("--dark", type=float, default=70, help="nguong do sang coi la thieu sang")
    args = ap.parse_args()
    rng = np.random.default_rng(42)

    lms, ys, light = load(args.data)
    labels, counts = np.unique(ys, return_counts=True)
    print(f"[DATA] {len(ys)} mau | " + ", ".join(f"{l}:{c}" for l, c in zip(labels, counts)))
    print(f"[DATA] mau thieu sang (<{args.dark:.0f}): {(light < args.dark).sum()}")
    if counts.min() < 20:
        print("[CANH BAO] co nhan < 20 mau -> nen thu them")

    idx = np.arange(len(ys))
    tr, te = train_test_split(idx, test_size=0.2, stratify=ys, random_state=42)
    Xtr, Ytr = build([lms[i] for i in tr], ys[tr], rng, args.aug)
    Xte, Yte = build([lms[i] for i in te], ys[te], rng, 0)
    dark_te = light[te] < args.dark

    cands = {
        "RandomForest": RandomForestClassifier(n_estimators=300, n_jobs=-1, random_state=42),
        "MLP": make_pipeline(StandardScaler(), MLPClassifier((128, 64), max_iter=800, early_stopping=True, random_state=42)),
    }
    res = {}
    for name, m in cands.items():
        t0 = time.time()
        m.fit(Xtr, Ytr)
        p = m.predict(Xte)
        acc = accuracy_score(Yte, p)
        acc_dark = accuracy_score(Yte[dark_te], p[dark_te]) if dark_te.any() else float("nan")
        res[name] = (acc, m, p)
        print(f"[{name:<12}] acc={acc:.4f}  acc_thieu_sang={acc_dark:.4f}  ({time.time() - t0:.1f}s)")

    best = max(res, key=lambda k: res[k][0])
    acc, model, pred = res[best]
    print(f"\n[BEST] {best}  acc={acc:.4f}\n")
    print(classification_report(Yte, pred, digits=3, zero_division=0))

    os.makedirs(os.path.dirname(args.out), exist_ok=True)
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
        cm = confusion_matrix(Yte, pred, labels=labels)
        fig, ax = plt.subplots(figsize=(7, 6))
        ax.imshow(cm, cmap="Blues")
        ax.set_xticks(range(len(labels)), labels, rotation=45, ha="right")
        ax.set_yticks(range(len(labels)), labels)
        for i in range(len(labels)):
            for j in range(len(labels)):
                ax.text(j, i, cm[i, j], ha="center", va="center", color="white" if cm[i, j] > cm.max() / 2 else "black")
        ax.set_xlabel("Du doan")
        ax.set_ylabel("Thuc te")
        ax.set_title(f"Ma tran nham lan - {best} (acc={acc:.3f})")
        fig.tight_layout()
        png = os.path.join(os.path.dirname(args.out), "confusion_matrix.png")
        fig.savefig(png, dpi=150)
        print("[SAVE]", png)
    except Exception as e:
        print("[WARN] khong ve duoc ma tran nham lan:", e)

    # train lai tren toan bo du lieu roi luu
    Xall, Yall = build(lms, ys, rng, args.aug)
    model.fit(Xall, Yall)
    import joblib
    joblib.dump({"model": model, "name": best, "val_acc": round(float(acc), 4), "labels": list(labels),
                 "feature_version": FEATURE_VERSION, "n_samples": int(len(ys)),
                 "created": time.strftime("%Y-%m-%d %H:%M:%S")}, args.out)
    print("[SAVE]", args.out)


if __name__ == "__main__":
    main()
