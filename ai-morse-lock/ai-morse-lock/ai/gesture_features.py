"""Dac trung cu chi tu 21 landmark + mo hinh phan loai da train (dung chung cho thu data / train / chay that)."""
import numpy as np

FEATURE_VERSION = 1
LABELS = ["ONE", "TWO", "OPEN", "THUMB_UP", "THREE", "ROCK", "FIST", "OTHER"]
_EXT = [(4, 2), (8, 6), (12, 10), (16, 14), (20, 18)]
_TIPS = [(4, 8), (8, 12), (12, 16), (16, 20), (4, 12), (4, 20)]


def features(lm) -> np.ndarray:
    """lm: (21,3) toa do pixel. Tra ve 53 dac trung:
    - 42: toa do (x,y) so voi co tay, chia kich thuoc long ban tay (giu huong de phan biet LIKE)
    - 5 : ti le duoi ngon (khoang cach co tay->dau ngon / co tay->khop giua)
    - 6 : khoang cach giua cac dau ngon"""
    p = np.asarray(lm, np.float32)[:, :2]
    palm = float(np.linalg.norm(p[9] - p[0])) + 1e-6
    q = (p - p[0]) / palm
    d = lambda a, b: float(np.linalg.norm(p[a] - p[b])) / palm
    ext = [d(0, t) / (d(0, j) + 1e-6) for t, j in _EXT]
    tips = [d(a, b) for a, b in _TIPS]
    return np.concatenate([q.ravel(), ext, tips]).astype(np.float32)


def augment(lm, rng, n=4):
    """Sinh them mau: lat guong (tay trai/phai), xoay +-15 do, nhieu landmark (mo phong anh toi/nhieu)."""
    p = np.asarray(lm, np.float32)[:, :2]
    palm = float(np.linalg.norm(p[9] - p[0])) + 1e-6
    out = []
    for k in range(n):
        q = p - p[0]
        if k % 2 == 1:
            q[:, 0] *= -1
        a = np.deg2rad(rng.uniform(-15, 15))
        R = np.array([[np.cos(a), -np.sin(a)], [np.sin(a), np.cos(a)]], np.float32)
        q = q @ R.T + rng.normal(0, 0.03 * palm, q.shape).astype(np.float32)
        out.append(np.c_[q, np.zeros(21, np.float32)])
    return out


class GestureModel:
    """Bo phan loai da train (models/gesture_clf.joblib). predict -> (nhan, do tin cay)."""

    def __init__(self, path, min_conf=0.6):
        import joblib
        d = joblib.load(path)
        if d.get("feature_version") != FEATURE_VERSION:
            raise ValueError("Model train voi phien ban dac trung khac -> train lai")
        self.m, self.min_conf, self.name = d["model"], min_conf, d.get("name", "model")
        self.acc = d.get("val_acc")

    def predict(self, lm):
        if lm is None:
            return "NONE", 1.0
        prob = self.m.predict_proba(features(lm)[None])[0]
        i = int(prob.argmax())
        lab, conf = str(self.m.classes_[i]), float(prob[i])
        if lab == "OTHER" or conf < self.min_conf:
            return "UNKNOWN", conf
        return lab, conf
