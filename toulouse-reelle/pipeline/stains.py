"""地面の絵に焼きついた、小さな影のしみを消す。

近くの写真で描き直した路面には、信号機・標識・人などの影が、黒っぽいしみとして残ることがある。
写真は 1 日分しかない所が多いので、2 種類の航空写真（5 cm と 20 cm、別の日）のどちらにもない暗い所だけを、まわりの明るさまで持ち上げる。
マンホールや舗装のつぎはぎ（航空写真にも写っている物）と、細いひびは残す。
木もれ日などが白くぬけて残った明るい所も、同じように、まわりの明るさまで下げる（白い標示は残す）。"""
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
        a = cv2.GaussianBlur(np.log(o.astype(np.float32) + 6).mean(-1), (0, 0), .09 / r); e = cv2.morphologyEx(a, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * int(round(.75 / r)) + 1,) * 2)) - a; e = np.where(e > .55, 0, e); c = np.maximum(c, cv2.dilate(e, K)); seen |= o.max(-1) > 0      # 1.5 m より小さい暗い所だけ（木や建物の影のふちは数えない）
    u = np.clip(d - 1.25 * np.maximum(c, 0) - .05, 0, 1); core = (u > .10).astype(np.uint8); core = cv2.morphologyEx(core, cv2.MORPH_OPEN, np.ones((2, 2), np.uint8))
    if core.sum() < 4: return g
    k, lb, st, _ = cv2.connectedComponentsWithStats(core, connectivity=8); ok = np.zeros(k, bool); ok[1:] = (st[1:, 4] * r * r > .03) & (st[1:, 4] * r * r < 3.2); el = lambda q: cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * int(round(q / r)) + 1,) * 2)
    m = ok[lb].astype(np.uint8)
    for _ in range(2): m = cv2.dilate(m, el(.30)) & (u > .03).astype(np.uint8) | m                  # しみにつながる、うすい所まで広げる
    w = cv2.GaussianBlur((cv2.dilate(m, el(.16)) * seen * np.clip(s(road.astype(np.float32)) * 1.3 - .15, 0, 1)).astype(np.float32), (0, 0), .06 / r); M = np.stack([depth(G[..., j], r)[1] for j in range(3)], -1); f = lambda a: cv2.resize(a, (n, n), interpolation=cv2.INTER_LINEAR); L = np.log(g.astype(np.float32) + 6); D = np.maximum(f(M) - L, 0)
    return np.clip(np.exp(L + .92 * D * f(w)[..., None]) - 6, 0, 255).astype(np.uint8)

def level(L, m, r, R):
    """同じ種類の地面（m）だけで取った、半径 R m の中央の明るさ"""
    w = m.astype(np.float32); k = (int(R / r) * 2 + 1,) * 2; f = np.where(m, L, 0); n = cv2.blur(w, k); f = cv2.blur(f, k) / np.maximum(n, 1e-3); q = np.where(m, L, f); lo, hi = 2.3, 5.75; a = cv2.medianBlur(np.uint8(np.clip((q - lo) / (hi - lo) * 255, 0, 255)), k[0] if k[0] < 256 else 255).astype(np.float32) / 255 * (hi - lo) + lo; return cv2.GaussianBlur(a, (0, 0), .2 / r), n > .12

def dim(g, orthos, cls, res):
    """g の中の、航空写真にない明るい所を下げる。cls: 0.25 m の地面の種類（1 車道 2 歩道 3 土・草、行 0 = 北）"""
    n = g.shape[0]; h = n // 2; r = res * 2; s = lambda a: cv2.resize(a, (h, h), interpolation=cv2.INTER_AREA); G = np.log(s(g).astype(np.float32) + 6); a = cv2.GaussianBlur(G.mean(-1), (0, 0), .08 / r); C = cv2.resize(cls, (h, h), interpolation=cv2.INTER_NEAREST); el = lambda q: cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * int(round(q / r)) + 1,) * 2); c = np.zeros((h, h), np.float32); seen = np.zeros((h, h), bool)
    for o in orthos:
        o = s(o)
        if not o.any(): continue
        b = cv2.GaussianBlur(np.log(o.astype(np.float32) + 6).mean(-1), (0, 0), .08 / r); t = b - cv2.morphologyEx(b, cv2.MORPH_OPEN, el(1.4)); hi = np.percentile(b[(C == 1) | (C == 2)], 70) if ((C == 1) | (C == 2)).sum() > 99 else 9.; c = np.maximum(c, cv2.dilate(np.where(t > .75, 0, t), el(.35))); seen |= (o.max(-1) > 0) & (b > hi - .75)
    W = np.zeros((h, h), np.float32); T = np.zeros_like(G)
    for k, top in ((1, .30), (2, .70)):
        m = C == k
        if m.sum() < 400: continue
        M, ok = level(a, m, r, 1.9); ok &= cv2.erode(m.astype(np.uint8), el(.30)) > 0; b = (a - M) * ok; u = b - 1.1 * np.maximum(c, 0) - .06 - .05 * ~seen; q = cv2.morphologyEx((u > .06).astype(np.uint8), cv2.MORPH_OPEN, el(.17))
        if q.sum() < 6: continue
        N, lb, st, _ = cv2.connectedComponentsWithStats(q, connectivity=8); ar = st[:, 4] * r * r; good = (ar > .09) & (ar < 9.); good[0] = False
        for i in np.flatnonzero(good): x, y, w, hh = st[i, :4]; z = b[y:y + hh, x:x + w][lb[y:y + hh, x:x + w] == i]; good[i] = np.percentile(z, 88) < top
        z = good[lb].astype(np.uint8)
        if not z.any(): continue
        for _ in range(3): z = cv2.dilate(z, el(.25)) & (u > .015).astype(np.uint8) | z
        w = cv2.GaussianBlur((cv2.dilate(z, el(.10)) * m).astype(np.float32), (0, 0), .07 / r); f = w > W; W = np.maximum(W, w); X = np.dstack([level(G[..., j], m, r, 1.9)[0] for j in range(3)]); T = np.where(f[..., None], X, T)
    if W.max() < .1: return g
    f = lambda q: cv2.resize(q, (n, n), interpolation=cv2.INTER_LINEAR); L = np.log(g.astype(np.float32) + 6); D = np.maximum(L.mean(-1) - f(T).mean(-1), 0) * f(W); ch = (f(T) - f(T).mean(-1)[..., None]) - (L - L.mean(-1)[..., None]); return np.clip(np.exp(L - .9 * D[..., None] + ch * np.clip(D / .1, 0, 1)[..., None] * f(W)[..., None] * .7) - 6, 0, 255).astype(np.uint8)
