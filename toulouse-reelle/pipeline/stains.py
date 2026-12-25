"""地面の絵に焼きついた、小さな影のしみを消す。

近くの写真で描き直した路面には、信号機・標識・人などの影が、黒っぽいしみとして残ることがある。
写真は 1 日分しかない所が多いので、2 種類の航空写真（5 cm と 20 cm、別の日）のどちらにもない暗い所だけを、まわりの明るさまで持ち上げる。
マンホールや舗装のつぎはぎ（航空写真にも写っている物）と、細いひびは残す。"""
import cv2, numpy as np, math
from common import *

def depth(L, r):
    """まわり（2 m 四方）の中央の明るさより、どれだけ暗いか。L: 対数の明るさ、r: 1 画素の m"""
    a = cv2.GaussianBlur(L, (0, 0), .09 / r); k = int(1.0 / r) * 2 + 1; lo, hi = 2.5, 5.7; q = np.uint8(np.clip((a - lo) / (hi - lo) * 255, 0, 255)); m = cv2.GaussianBlur(cv2.medianBlur(q, min(k, 41)).astype(np.float32), (0, 0), .15 / r) / 255 * (hi - lo) + lo; return m - a, m

def lift(g, orthos, road, res):
    """g: 絵（BGR 0〜255）、orthos: 同じ範囲の航空写真、road: 舗装の度合い（0〜1、g と同じ大きさ）、res: 1 画素の m"""
    n = g.shape[0]; h = n // 2; r = res * 2; s = lambda a: cv2.resize(a, (h, h), interpolation=cv2.INTER_AREA); G = np.log(s(g).astype(np.float32) + 6); d, _ = depth(G.mean(-1), r); c = np.zeros((h, h), np.float32); K = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * int(round(.32 / r)) + 1,) * 2); seen = np.zeros((h, h), bool)
    for o in orthos:
        o = s(o)
        if not o.any(): continue
        a = cv2.GaussianBlur(np.log(o.astype(np.float32) + 6).mean(-1), (0, 0), .09 / r); e = cv2.morphologyEx(a, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * int(round(.75 / r)) + 1,) * 2)) - a; c = np.maximum(c, cv2.dilate(e, K)); seen |= o.max(-1) > 0      # 1.5 m より小さい暗い所だけ（木や建物の影のふちは数えない）
    u = np.clip(d - 1.25 * np.maximum(c, 0) - .05, 0, 1); core = (u > .10).astype(np.uint8); core = cv2.morphologyEx(core, cv2.MORPH_OPEN, np.ones((2, 2), np.uint8))
    if core.sum() < 4: return g
    k, lb, st, _ = cv2.connectedComponentsWithStats(core, connectivity=8); ok = np.zeros(k, bool); ok[1:] = (st[1:, 4] * r * r > .03) & (st[1:, 4] * r * r < 3.2); el = lambda q: cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * int(round(q / r)) + 1,) * 2)
    m = ok[lb].astype(np.uint8)
    for _ in range(2): m = cv2.dilate(m, el(.30)) & (u > .03).astype(np.uint8) | m                  # しみにつながる、うすい所まで広げる
    w = cv2.GaussianBlur((cv2.dilate(m, el(.16)) * seen * np.clip(s(road.astype(np.float32)) * 1.3 - .15, 0, 1)).astype(np.float32), (0, 0), .06 / r); M = np.stack([depth(G[..., j], r)[1] for j in range(3)], -1); f = lambda a: cv2.resize(a, (n, n), interpolation=cv2.INTER_LINEAR); L = np.log(g.astype(np.float32) + 6); D = np.maximum(f(M) - L, 0)
    return np.clip(np.exp(L + .92 * D * f(w)[..., None]) - 6, 0, 255).astype(np.uint8)
