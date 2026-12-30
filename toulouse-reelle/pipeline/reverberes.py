"""市の街灯の点（地面に落とした灯の位置。実物の柱とは 1〜4 m ずれる）の 1 つずつについて、写真と点群から、灯の頭・柱の足もと（か壁）・腕の長さと形・色を決める。
  1. 写真 3〜6 枚で、学習済みの物体検出（lanterns.detect）が囲んだ街灯の枠から、灯の頭の位置を出す（2 枚以上の交点、または LiDAR の点の塊）。同じ通りの灯の高さも手がかりにする
  2. 頭のまわりで、いくつもの写真の細い縦線が合う所を、柱の足もととする
  3. 腕の形（曲がり柱・まっすぐな腕の傾き 4 とおり）を、写真の線との合い方でくらべる
決めるのは書き出しの時（apply）: 同じ通りの確かな灯とくらべてそろえ、見えない所をおぎなう。
使い方: python3 reverberes.py n X,Y …   出力 $OUT/reverb/X_Y.json = [dict(k 市の点, nv 写真の数, vg 葉の割合, ex 柱, la 見つけた灯, t 道の向き, v 車道への向き, …), …]"""
import os, sys, json, math, time, cv2, numpy as np, shapely, shapely.ops
from common import *
import panolib as PL, troncs as TC
from scipy.spatial import cKDTree
D = OUT + '/reverb'; W, HH = PL.SEG_W, PL.SEG_W // 2; DEG = 360. / W; E0_, E1_ = 52., -46.; NR = int(round((E0_ - E1_) / DEG)); row = lambda e: int(round((E0_ - e) / DEG)); EL = np.radians(E0_ - (np.arange(NR) + .5) * DEG); AZ = np.radians((np.arange(W) + .5) * DEG)
_dir = np.stack([np.sin(AZ)[None] * np.cos(EL)[:, None], np.cos(AZ)[None] * np.cos(EL)[:, None], np.repeat(np.sin(EL)[:, None], W, 1)], -1).astype(np.float32)

def level(V, j):
    """領域分けの図を、水平にそろえる（横 = 北から時計回りの向き、縦 = 仰角 +52°〜−46°）"""
    u = _dir @ V.R[j].astype(np.float32); a = V.seg(j); return a[np.clip(((.5 - np.arcsin(np.clip(u[..., 2], -1, 1)) / np.pi) * HH).astype(int), 0, HH - 1), ((np.arctan2(u[..., 0], u[..., 1]) / (2 * np.pi) + .5) * W).astype(int) % W]

def posts(V, j, zf):
    """1 枚の写真に写る、たてに 5° 以上続く柱 → [(向き rad, 足もとまでの距離か nan, 足もとが見えるか, 太さ rad, 確かさ, 写真の番号)]"""
    a = level(V, j); C = V.C[j]; h0 = float(C[2] - zf(C[0], C[1])[0]); O = []
    if not .8 < h0 < 4: return O
    p0 = np.isin(a, (5, 6, 7)); p = cv2.dilate(p0.astype(np.uint8), np.ones((1, 3), np.uint8)); p = cv2.morphologyEx(p, cv2.MORPH_CLOSE, np.ones((7, 1), np.uint8)); m = int(5.2 / DEG); q = cv2.morphologyEx(p, cv2.MORPH_OPEN, np.ones((m, 1), np.uint8)); hz = slice(row(30), row(1)); ok = q[hz].sum(0) > 3.6 / DEG          # 5° 以上続く縦すじが、目の高さより上に 3.6° 以上ある列
    if ok.all() or not ok.any(): return O
    s = int(np.argmin(ok)); e = np.flatnonzero(np.diff(np.r_[0, np.roll(ok, -s).astype(np.int8), 0]))
    for i, k in zip(e[::2], e[1::2]):
        ix = (np.arange(i, k) + s) % W
        if k - i > 40: continue                                                                # 7° より太い物は、柱ではない
        r = np.nonzero(q[:, ix].any(1))[0]; t, b = r[0], r[-1]; w = p0[t:b + 1][:, ix].sum(0) + 1e-3; az = math.radians(DEG) * (float(np.average(np.arange(i, k), weights=w)) + s + .5)
        c = p[:, ix].any(1); g = 0; r = b
        while r < NR and g < 4: g = 0 if c[r] else g + 1; b = r if c[r] else b; r += 1
        el = math.radians(E0_ - (b + 1) * DEG); un = a[min(b + 2, NR - 1):min(b + 7, NR), ix[len(ix) // 2]] if b + 2 < NR else np.zeros(0); d = np.nan
        if el < -math.radians(2.6):
            d = h0 / math.tan(-el)
            for _ in range(3): d = float(C[2] - zf(C[0] + math.sin(az) * min(d, 40), C[1] + math.cos(az) * min(d, 40))[0]) / math.tan(-el)
        seen = np.isfinite(d) and 1.4 < d < 24 and len(un) and np.isin(un, (0, 1, 9)).mean() > .5; O.append((az, d if seen else np.nan, int(seen), max(1, k - i - 2) * math.radians(DEG), float(np.clip((b - t) * DEG / 11., .4, 1.)), j))
    return O

def fuse(P, x, y, R0=4.4):
    """写真ごとの柱の向き（と足もとまでの距離）P = [(カメラ x, y, 向き, 距離か nan, 足もとが見えるか, 太さ rad, 割合, 写真)] から、市の点 (x, y) のまわり R0 m で、いちばん多くの線が合う所 → (点数, x, y, 写真の数, 線の開き 度)"""
    P = np.array(P, float); C, E = P[:, :2], np.stack([np.sin(P[:, 2]), np.cos(P[:, 2])], -1); d = np.nan_to_num(P[:, 3], nan=0.); seen = P[:, 4] > 0; Q = [C[i] + E[i] * d[i] for i in np.nonzero(seen)[0]]
    for i in range(len(P)):
        for k in range(i):
            if P[i, 7] == P[k, 7]: continue
            D = E[i, 0] * E[k, 1] - E[i, 1] * E[k, 0]
            if abs(D) < .17: continue
            t = C[k] - C[i]; a = (t[0] * E[k, 1] - t[1] * E[k, 0]) / D; b = (t[0] * E[i, 1] - t[1] * E[i, 0]) / D
            if 1.5 < a < 23 and 1.5 < b < 23: Q.append(C[i] + E[i] * a)
    if not Q: return None
    Q = np.array(Q); Q = Q[np.hypot(Q[:, 0] - x, Q[:, 1] - y) < R0]
    if not len(Q): return None
    def score(q):
        t = q[:, None] - C[None]; al = (t * E[None]).sum(-1); cr = t[..., 0] * E[None, :, 1] - t[..., 1] * E[None, :, 0]; m = np.exp(-.5 * (cr / (.13 + .013 * np.abs(al))) ** 2) * (al > 1.4); g = np.abs(al - d); f = np.where(seen, np.where(g > .45 * al + 1, .2, .45 + .55 * np.exp(-.5 * (g / (.35 + .07 * al)) ** 2)), .75); return m * f / (1 + (al / 13.) ** 2) * P[:, 6], m, al
    s, m, al = score(Q); ph = P[:, 7].astype(int); U = np.unique(ph); S = np.stack([s[:, ph == u].max(1) for u in U], 1); T = S.sum(1) - .05 * np.hypot(Q[:, 0] - x, Q[:, 1] - y); k = int(T.argmax()); q = Q[k]
    for _ in range(4):                                                                          # 合う線に、いちばん近い点へよせる
        s, m, al = score(q[None]); w = s[0]; A = np.zeros((2, 2)); b = np.zeros(2)
        for i in np.nonzero(w > .05)[0]:
            n = np.array([E[i, 1], -E[i, 0]]); M = np.outer(n, n) / (.13 + .013 * al[0, i]) ** 2 * w[i]; A += M; b += M @ C[i]
            if seen[i]: M = np.outer(E[i], E[i]) / (.5 + .1 * al[0, i]) ** 2 * w[i]; A += M; b += M @ (C[i] + E[i] * d[i])
        A += np.eye(2) * .02; b += .02 * q; q = np.linalg.solve(A, b)
    s, m, al = score(q[None]); g = m[0] > .3; a = P[g, 2]; op = max([abs((i - k + np.pi) % (2 * np.pi) - np.pi) for i in a for k in a], default=0.); return sum(s[0, ph == u].max() for u in U), float(q[0]), float(q[1]), len(np.unique(ph[g])), math.degrees(min(op, np.pi - op) if op > np.pi / 2 else op), al[0][g]

def laser(X, Y, m=5):
    """LiDAR の、分類のない点（柱と灯）: (木, 点, 地面からの高さ, 種類)"""
    import trees as TR, facades as F
    w = (X - m, Y - m, X + 250 + m, Y + 250 + m); g = F.fill_nan(ras_window('top', *w)); T = TR.points(X, Y, m); h = T[:, 2] - g[np.clip(((Y + 250 + m - T[:, 1]) / .5).astype(int), 0, g.shape[0] - 1), np.clip(((T[:, 0] - X + m) / .5).astype(int), 0, g.shape[1] - 1)]; k = (h > 2.5) & (h < 12.5); T, h = T[k], h[k]; return cKDTree(T[:, :2] - (E0, N0)), T[:, :2] - (E0, N0), h, T[:, 3]

def heads(L, x, y, r):
    """(x, y) のまわり r m の、街灯の頭らしい点の塊 → [(x, y, 高さ, 点の数, まわりの木や建物の点の数)]"""
    t, P, h, c = L; j = np.array(t.query_ball_point((x, y), r), int); j = j[(c[j] == 1) & (h[j] > 4.6)] if len(j) else j; O = []
    while len(j) >= 2:
        k = max(j, key=lambda i: ((np.hypot(*(P[j] - P[i]).T) < .8) & (np.abs(h[j] - h[i]) < .8)).sum()); g = j[(np.hypot(*(P[j] - P[k]).T) < .8) & (np.abs(h[j] - h[k]) < .8)]
        if len(g) < 2: break
        q = np.median(P[g], 0); z = float(np.median(h[g])); a = np.array(t.query_ball_point(q, 1.5), int); a = a[(np.abs(h[a] - z) < 1.2)]; O.append((float(q[0]), float(q[1]), z, len(g), int((c[a] != 1).sum()), int((c[a] == 1).sum()) - len(g))); j = np.setdiff1d(j, g)
    return O

WD = ('street light', 'lamp post', 'lamp', 'lantern', 'light fixture', 'wall lamp', 'light'); SZ = 640; FL = SZ / 2 / math.tan(math.radians(38.))

def wide(I, C, R, x, y):
    """写真 I から、(x, y) の方を向いた広い絵（横 ±38°、下 −14°〜上 +51°）を切り出す → (絵, 向きの基底 e, r)"""
    az = math.atan2(x - C[0], y - C[1]); e = np.array([math.sin(az), math.cos(az), 0.]); r = np.array([e[1], -e[0], 0.]); u = (np.arange(SZ) + .5 - SZ / 2) / FL; v = (SZ * .80 - np.arange(SZ) - .5) / FL; D = (e + u[None, :, None] * r + v[:, None, None] * np.array([0, 0, 1.])) @ R; H, W_ = I.shape[:2]; l = np.linalg.norm(D, axis=-1)
    a = cv2.remap(I, ((np.arctan2(D[..., 0], D[..., 1]) / (2 * np.pi) + .5) * W_ - .5).astype(np.float32), ((.5 - np.arcsin(D[..., 2] / l) / np.pi) * H - .5).astype(np.float32), cv2.INTER_LINEAR, borderMode=cv2.BORDER_WRAP); return a, e, r

def proj(P, C, e, r):
    d = np.asarray(P) - C; al = d @ e; al = np.where(al < .3, np.nan, al); return SZ / 2 + FL * (d @ r) / al, SZ * .80 - FL * d[..., 2] / al, al

def order(V, js, x, y):
    """見る写真の順: 5〜13 m くらいはなれ、向きのちがう物から"""
    js = [int(j) for j in js]; d = {j: float(np.hypot(V.C[j, 0] - x, V.C[j, 1] - y)) for j in js}; a = {j: math.degrees(math.atan2(x - V.C[j, 0], y - V.C[j, 1])) for j in js}; O = []
    while js: k = max(js, key=lambda j: math.exp(-((d[j] - 9.) / 6.) ** 2) - .5 * sum(math.exp(-(((a[j] - a[i] + 180) % 360 - 180) / 28.) ** 2) for i in O)); O.append(k); js.remove(k)
    return O

def see(V, js, x, y, im_):
    """市の点の方を向いた絵で、学習済みモデルが見つけた街灯 → [(写真, カメラ, e, r, [(x0, y0, x1, y1, 点数, 縦長か)])]"""
    import lanterns as LA
    O = []
    for j in js:
        if j not in im_:
            while len(im_) > 40: im_.pop(next(iter(im_)))
            m = V.M['M'][V.M['idx'][V.id[j]]]; f = PL.get_pano(m, 'sd'); im_[j] = cv2.imread(f) if f else None
        if im_[j] is None: continue
        a, e, r = wide(im_[j], V.C[j], V.R[j], x, y); g = a.mean(); a_ = np.clip(255 * (a / 255.) ** (.72 if g < 80 else .85 if g < 105 else 1.), 0, 255).astype(np.uint8); B = [(q[0], q[1], q[2], q[3], q[4], int(q[3] - q[1] > 2.3 * (q[2] - q[0])), q[5]) for q in LA.detect(a_, WD, .05, iou=.75) if q[4] > .45 * q[6]]; O.append((int(j), V.C[j].copy(), e, r, B, a))
    return O

def prep(O):
    """縦長の枠の中の柱の縦線をさがし、灯の頭（柱と反対の端）の位置を決める。O の各枠を (x0, y0, x1, y1, 点数, 縦長か, 言葉, 頭の横, 頭のたて, 横のあいまいさ px, 柱の横 か nan, 柱の強さ) に"""
    P = []
    for j, C, e, r, B, a in O:
        G = np.log(a.astype(np.float32).mean(-1) + 8.); N = []
        for x0, y0, x1, y1, s, tall, wd in (q[:7] for q in B):
            w, h = x1 - x0, y1 - y0; uh, vh, su, sv, up, st = (x0 + x1) / 2, (y0 + y1) / 2, .22 * w + 2, .2 * h, np.nan, 0.
            if tall or h > 1.12 * w and h > 22:                                                  # 腕と柱の一部だけを囲んだ枠も、柱と反対の上の角を頭とする
                k = h / 8. if tall else w / 2.; ra, rb = int(max(0, y0 + (.28 if tall else .45) * h)), int(min(SZ, y1 - .05 * h)); ca, cb = int(np.clip(x0 - 3, 8, SZ - 9)), int(np.clip(x1 + 4, 8, SZ - 9))
                if tall: vh, sv = y0 + .018 * h, 0.
                if rb - ra > 9 and cb - ca > 2:
                    for q in (.09, .15):
                        g = cv2.GaussianBlur(G[ra:rb, ca - 8:cb + 8], (0, 0), max(.7, .32 * q * k), sigmaY=1.5); d = int(min(8, math.ceil(q * k / 2 + 1.3))); M, A, Z = g[:, 8:-8], g[:, 8 - d:g.shape[1] - 8 - d], g[:, 8 + d:g.shape[1] - 8 + d]; t = np.maximum(np.clip(np.minimum(A, Z) - M, -.06, .24).mean(0), np.clip(M - np.maximum(A, Z), -.06, .24).mean(0)); i = int(t.argmax())
                        if t[i] / .07 > st: st = float(min(t[i] / .07, 1.)); up = float(ca + i)
                if st > .3 and w > .55 * k:
                    f = (up - x0) / w; d = min(.32 * k, .4 * w); uh, su = (x0 + d, .20 * k + 2) if f > .62 else (x1 - d, .20 * k + 2) if f < .38 else (uh, .25 * w + 2)
                    if not tall and not .38 <= f <= .62: vh, sv = y0 + .06 * h, .05 * h
            N.append((x0, y0, x1, y1, s, tall, wd, uh, vh, su, up, st, sv))
        P.append((j, C, e, r, N, a))
    return P

def sup(O, Q, zg):
    """灯の頭の候補 Q (n, 3: x, y, 高さ)、地面 zg (n) の、写真の枠との合い方 → (点数の合計, 合った写真の数, 縦長の枠の点数のいちばん高い物)"""
    T = np.zeros(len(Q)); N = np.zeros(len(Q)); L = np.zeros(len(Q)); P = np.c_[Q[:, :2], Q[:, 2] + zg]
    for j, C, e, r, B, _ in O:
        u, v, al = proj(P, C, e, r); k = FL / al; vg = SZ * .80 - k * (zg - C[2]); ok = np.isfinite(al) & (al > 2) & (u > -20) & (u < SZ + 20) & (v > -40); b = np.zeros(len(Q))
        for x0, y0, x1, y1, s, tall, wd, uh, vh, su, up, st, sv in B:
            f = np.exp(-.5 * (((u - uh) / (su + .10 * k)) ** 2 + ((v - vh) / (.17 * k + 3 + sv)) ** 2))
            if tall: q = (y1 - vg) / k; f = f * np.exp(-.5 * (np.maximum(0, q - .35) / .45) ** 2) * (.6 + .4 * np.exp(-.5 * (np.maximum(0, -q - 2.4) / 1.1) ** 2) if y1 < SZ - 4 else 1.)
            f = np.where(ok, np.nan_to_num(f), 0.) * s; b = np.maximum(b, f)
            if tall: L = np.maximum(L, f)
        T += b; N += b > .035
    return T, N, L

def lamp(O, x, y, zg, HD, gz, ex=None, hp=None):
    """検出の枠 O（prep ずみ）と LiDAR の灯の頭 HD から、灯の頭の 3D の位置を決める → dict(p, H, 点数, 写真の数, 縦長の枠の点数, lid) か None。ex = すでに写真で見つけた柱 (x, y, 高さ)"""
    import lanterns as LA
    Q = [(q[0], q[1], q[2], .12 + .10 * min(q[3], 10) / 10 - .02 * min(q[4] + q[5], 10), q[3]) for q in HD]; RY = [(j, C, (lambda d: d / np.linalg.norm(d))(e + (b[7] + .5 - SZ / 2) / FL * r + np.array([0, 0, (SZ * .80 - b[8]) / FL])), b[4], b[5]) for j, C, e, r, B, _ in O for b in B if b[1] > 3 or not b[5]]
    for i in range(len(RY)):
        for k in range(i):
            if RY[i][0] == RY[k][0]: continue
            c = LA.cross(RY[i][1], RY[i][2], RY[k][1], RY[k][2])
            if c is None or c[1] > 1.1: continue
            p = c[0]; h = p[2] - gz(p[0], p[1])
            if 3. < h < 12.5 and math.hypot(p[0] - x, p[1] - y) < 4.6: Q.append((p[0], p[1], h, -.15 * c[1], 0))
    for j, C, d, s, tall in RY:                                                                 # 1 枚だけ: 市の点（あれば柱）にいちばん近い所
        for gx, gy in [(x, y)] + ([(ex[0], ex[1])] if ex is not None else []):
            t = float(((gx, gy) - C[:2]) @ d[:2]) / float(d[:2] @ d[:2])
            if t > 2: p = C + d * t; h = p[2] - gz(p[0], p[1]); Q += [(p[0], p[1], h, -.06, 0)] if 3. < h < 12.5 and math.hypot(p[0] - gx, p[1] - gy) < 3.4 else []
    if not Q: return None
    Q = np.array(Q, float); zq = np.array([gz(a, b) for a, b in Q[:, :2]])
    def val(Q, zq):
        t, n, l = sup(O, Q[:, :3], zq); dd = np.hypot(Q[:, 0] - x, Q[:, 1] - y); v = t + Q[:, 3] - .05 * dd - np.where(Q[:, 2] < 4.2, .10, 0) - np.where((Q[:, 2] < 3.3) | (Q[:, 2] > 12.6), 9., 0)
        if hp is not None: v = v - .16 * np.clip(np.abs(Q[:, 2] - hp[0]) - .5, 0, 3) * hp[1]
        if ex is not None: d = np.hypot(Q[:, 0] - ex[0], Q[:, 1] - ex[1]); v = v - .25 * np.clip(d - 2.2, 0, 2) - .12 * np.clip(np.abs(Q[:, 2] - ex[2]) - .8, 0, 3)
        return v, t, n, l
    v, t, n, l = val(Q, zq); k = int(np.argmax(np.where(t > .06, v, -9)))
    if t[k] <= .06: return None
    q = Q[k]; lid = int(q[4])
    if not lid:                                                                                 # 点群がない時は、枠にいちばん合う所へ、少しずつ動かす
        for st_ in (.4, .2, .1):
            g = np.array([(q[0] + a * st_, q[1] + b * st_, q[2] + c * st_, q[3], 0) for a in (-1, 0, 1) for b in (-1, 0, 1) for c in (-1, 0, 1)])
            for _ in range(4):
                v_, *_r = val(g, np.full(len(g), gz(q[0], q[1]))); i = int(v_.argmax())
                if i == 13: break
                q = g[i]; g = np.array([(q[0] + a * st_, q[1] + b * st_, q[2] + c * st_, q[3], 0) for a in (-1, 0, 1) for b in (-1, 0, 1) for c in (-1, 0, 1)])
    v, t, n, l = val(q[None], np.array([gz(q[0], q[1])])); return dict(p=[round(float(q[0]), 2), round(float(q[1]), 2)], H=round(float(q[2]), 2), s=round(float(t[0]), 2), v=round(float(v[0]), 2), n=int(n[0]), tall=round(float(l[0]), 2), lid=lid)

def words(O, p, H):
    """灯の頭 p に重なる枠の、言葉ごとのいちばん高い点数（写真ごとの合計）→ {言葉: 合計}"""
    D = {}
    for j, C, e, r, B, _ in O:
        u, v, al = proj(p, C, e, r)
        if not np.isfinite(al) or al < 2: continue
        b = {}; m = 7 + .35 * FL / al
        for x0, y0, x1, y1, s, tall, wd in (q[:7] for q in B):
            if x0 - m < u < x1 + m and y0 - m < v < (y1 if not tall else y0 + .22 * (y1 - y0)) + m: k = wd + ('+' if tall else ''); b[k] = max(b.get(k, 0), s)
        for k, v_ in b.items(): D[k] = D.get(k, 0) + v_
    return {k: round(v, 2) for k, v in sorted(D.items(), key=lambda q: -q[1])}

def lines(o, hx, hy, zg, H, ra=3.0):
    """1 枚の絵の中で、灯の頭 (hx, hy, H) の左右 ra m にある細い縦線の強さ → (列の番号の初め, 強さ 0〜1 の列, 頭までの距離)。まわりの両側と比べて暗い（明るい）線だけを数えるので、建物の角は入らない"""
    j, C, e, r, B, a = o; u, v, al = proj((hx, hy, zg + H), C, e, r)
    if not np.isfinite(al) or al < 2.2 or not -60 < u < SZ + 60: return None
    k = FL / al; r0 = int(np.clip(SZ * .80 - k * (zg + H - 1.1 - C[2]), 0, SZ - 1)); r1 = int(np.clip(SZ * .80 - k * (zg + 2.3 - C[2]), 0, SZ)); w3 = [max(1.2, d * k) for d in (.07, .11, .18, .30)]
    if r1 - r0 < 24: return None
    c0, c1 = int(np.clip(u - ra * k - 6, 0, SZ - 1)), int(np.clip(u + ra * k + 6, 0, SZ))
    if c1 - c0 < 12: return None
    G = np.log(a[r0:r1].astype(np.float32).mean(-1) + 8.); best = None
    for w in w3:
        g = cv2.GaussianBlur(G, (0, 0), max(.7, .32 * w), sigmaY=1.5); q = int(math.ceil(w / 2 + 1.3)); g = cv2.copyMakeBorder(g, 0, 0, q, q, cv2.BORDER_REPLICATE); M, A, Z = g[:, q:-q], g[:, :-2 * q], g[:, 2 * q:]; h = len(M) // 2; f = [np.clip(np.minimum(A, Z) - M, -.06, .24), np.clip(M - np.maximum(A, Z), -.06, .24)]
        u_ = []
        for i in (slice(0, h), slice(h, None)): t = np.maximum(f[0][i].mean(0), f[1][i].mean(0)); n_ = np.maximum((f[0][i] > .02).mean(0), (f[1][i] > .02).mean(0)); u_.append(np.clip(t / .07, 0, 1) * np.clip((n_ - .35) / .4, 0, 1))
        t = np.maximum((u_[0] + u_[1]) / 2, .8 * u_[0]) * (.85 if w > .25 * k else 1.); best = t if best is None else np.maximum(best, t)          # 下の半分は、生け垣や車で隠れることがある
    return c0, best[c0:c1], al

def foot(O, hx, hy, H, gz, n, wall, pole=None):
    """柱の足もと: 灯の頭から、車道と反対の向き n へ 0〜3 m の所で、いちばん多くの写真の縦線が合う点 → (x, y, 合った強さの平均, 見た写真の数)。wall(x, y) = いちばん近い建物の壁までの距離（中は負）"""
    zg = gz(hx, hy); LN = [(o, l) for o in O if (l := lines(o, hx, hy, zg, H)) is not None]; a0 = math.atan2(n[1], n[0]); Q = [(0., 0.)] + [(t, d) for t in np.arange(.2, 3.01, .1) for d in np.radians(np.arange(-90, 91, 10))]; T = np.array([t for t, _ in Q]); A = np.array([d for _, d in Q]); X_ = hx + np.cos(a0 + A) * T; Y_ = hy + np.sin(a0 + A) * T; S = np.zeros(len(Q)); W_ = 0.; per = []
    for (j, C, e, r, B, _), (c0, f, al) in LN:
        uh, vh, _a = proj((hx, hy, zg + H), C, e, r); k_ = FL / al; f = f.copy()
        for b in B:                                                                             # この灯の枠の中で見つけた柱の線
            if b[11] > .3 and abs(uh - b[7]) < 2.2 * (b[9] + .1 * k_) and abs(vh - b[8]) < .5 * k_ + 4 and 0 <= int(round(b[10])) - c0 < len(f): i = int(round(b[10])) - c0; f[max(0, i - 1):i + 2] = np.maximum(f[max(0, i - 1):i + 2], min(1., .55 + b[4]) * b[11])
        d = np.stack([X_ - C[0], Y_ - C[1]], 1); l = d @ e[:2]; u = SZ / 2 + FL * (d @ r[:2]) / np.maximum(l, .5); tol = .07 * FL / al + 2.2; k = int(3 * tol); g = np.pad(f, k); m = np.max([np.roll(g, -i) * math.exp(-.5 * (i / tol) ** 2) for i in range(-k, k + 1)], 0)[k:-k] if len(f) > 2 * k else f; i = np.round(u).astype(int) - c0; ok = (i >= 0) & (i < len(m)) & (l > 1.5); v = np.where(ok, m[np.clip(i, 0, len(m) - 1)], 0.); w = 1 / (1 + (al / 12.) ** 2); S += w * v; W_ += w; per.append((w, v))
    if not W_: return None
    dw = wall(X_, Y_); P = S / W_ - .10 * np.abs(A) ** 2 - .05 * np.abs(T - 1.2) - np.where(dw < .10, .8, np.where(dw < .22, .1, 0.)); k = int(P.argmax()); return float(X_[k]), float(Y_[k]), float(S[k] / W_), len(LN)

SHP = ('C', 'S0', 'S1', 'S2', 'S3')                                                             # 腕の形: 曲がり柱 / まっすぐな腕（0°・12°・25°・40° 上がり）
RISE = (0., .21, .47, .84); ARC = math.radians(70.)                                              # 曲がり柱: 高さ .88 L、70° の弧（写真の線にいちばん合った形）

def path(i, L, H, n=26):
    """形 i の、柱の上の部分（高さ H − 2.6 m から）と腕の線 → (腕の向きの距離, 高さ)"""
    lo = H - max(2.6, 1.25 * L)
    if i == 0: c = .88 * L; z0 = H - c; t = np.linspace(0, ARC, 18); s, z = np.r_[np.zeros(9), L * (1 - np.cos(t)) / (1 - math.cos(ARC))], np.r_[np.linspace(lo, z0, 10)[:-1], z0 + c * np.sin(t) / math.sin(ARC)]
    else: z0 = H - RISE[i - 1] * L; s, z = np.r_[0., 0., L], np.r_[lo, z0, H]
    d = np.r_[0, np.cumsum(np.hypot(np.diff(s), np.diff(z)))]; u = np.linspace(0, d[-1], n); return np.interp(u, d, s), np.interp(u, d, z)

def ribbon(G, u, v, nx, ny, d):
    """なめらかにした絵 G の、線 (u, v) の上と、両どなり（法線 nx, ny の向きに d px）の明るさの差 → 線らしさ（暗い線・明るい線の大きい方）"""
    f = lambda a, b: cv2.remap(G, a.astype(np.float32).reshape(1, -1), b.astype(np.float32).reshape(1, -1), cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)[0]; M, A, Z = f(u, v), f(u + nx * d, v + ny * d), f(u - nx * d, v - ny * d); return np.clip(np.minimum(A, Z) - M, -.06, .24), np.clip(M - np.maximum(A, Z), -.06, .24)

def arm(O, fx, fy, hx, hy, H, zg):
    """腕の形ごとの、写真の線との合い方（0〜1）→ ([点数 × 5], 重みの合計)。写真の位置のずれは、たて・よこ数 px まで許す"""
    L = math.hypot(hx - fx, hy - fy); S = np.zeros(5); W_ = 0.
    if L < .5: return None, 0.
    ax = np.array([(hx - fx) / L, (hy - fy) / L])
    for j, C, e, r, B, a in O:
        c = np.array([(fx + hx) / 2, (fy + hy) / 2]) - C[:2]; D = float(np.hypot(*c)); sn = abs(float(ax[0] * c[1] - ax[1] * c[0])) / max(D, .1)
        if D < 3.4 or D > 21 or L * sn / D < math.radians(1.6): continue
        k = FL / D; G = np.log(a.astype(np.float32).mean(-1) + 8.); G = cv2.GaussianBlur(G, (0, 0), max(.7, .030 * k)); d = max(1.8, .055 * k + 1.2); o = []; top = 0
        for i in range(5):
            t, z = path(i, L, H); u, v, al = proj(np.c_[fx + ax[0] * t, fy + ax[1] * t, zg + z], C, e, r)
            if not np.isfinite(u).all() or u.min() < 8 or u.max() > SZ - 9 or v.min() < 6: o = []; break
            tu, tv = np.gradient(u), np.gradient(v); q = np.hypot(tu, tv) + 1e-6; nx, ny = -tv / q, tu / q; b = 0.; R_ = int(max(4, .16 * k)); st = max(1, R_ // 4)
            for du in range(-R_, R_ + 1, st):
                for dv in range(-R_, R_ + 1, st):
                    p, m = ribbon(G, u + du, v + dv, nx, ny, d); p, m = np.clip(p / .06, 0, 1), np.clip(m / .06, 0, 1); g = sum(max(p[h].mean(), m[h].mean()) for h in (slice(0, 9), slice(9, 18), slice(18, 26))) / 3; b = max(b, g - .10 * math.hypot(du, dv) / R_)
            o.append(b)
        if o: w = L * sn / D * 10 / (1 + (D / 13.) ** 2); S += w * np.array(o); W_ += w
    return ([round(float(v), 2) for v in S / W_] if W_ > .15 else None), round(W_, 2)

def tint(O, fx, fy, H, zg):
    """柱の色: 近い写真で、柱のまん中の画素の色 → [rgb, …]"""
    T = []
    for j, C, e, r, B, a in O:
        l = lines((j, C, e, r, B, a), fx, fy, zg, H, ra=.5)
        if l is None or l[2] > 13.5 or not len(l[1]) or l[1].max() < .3: continue
        c = l[0] + int(l[1].argmax()); k = FL / l[2]; r0, r1 = int(np.clip(SZ * .80 - k * (zg + H - 1.6 - C[2]), 0, SZ - 1)), int(np.clip(SZ * .80 - k * (zg + 1.8 - C[2]), 1, SZ)); q = a[r0:r1, max(0, c - 1):c + 2].astype(np.float32)
        if len(q) < 12: continue
        d = max(3, int(.09 * k + 2)); bg = (a[r0:r1, max(0, c - d)].astype(np.float32).mean(-1) + a[r0:r1, min(SZ - 1, c + d)].astype(np.float32).mean(-1)) / 2; m = q.mean(-1); i = np.abs(m - bg[:, None]).argmax(1); T.append([int(v) for v in np.median(q[np.arange(len(q)), i], 0)[::-1]])
    return T

def glint(O, hx, hy, H, zg):
    """灯の頭の色（下から見た画素の色）→ [[r, g, b, まわりとの差], …]"""
    T = []
    for j, C, e, r, B, a in O:
        u, v, al = proj((hx, hy, zg + H), C, e, r)
        if not np.isfinite(al) or not 3 < al < 16: continue
        k = FL / al; q = [b for b in B if abs(u - b[7]) < 1.6 * (b[9] + .1 * k) and abs(v - b[8]) < .4 * k + 4]
        if not q: continue
        b = max(q, key=lambda b: b[4]); w, h = max(5, .42 * k), max(4, .24 * k); x0, x1, y0, y1 = int(b[7] - w), int(b[7] + w) + 1, int(b[8] - h), int(b[8] + h) + 1
        if x0 < 0 or y0 < 0 or x1 > SZ or y1 > SZ: continue
        c = a[y0:y1, x0:x1].astype(np.float32); g = np.median(np.concatenate([c[0], c[:, 0], c[:, -1]]), 0); m = np.abs(c - g).sum(-1); t = np.percentile(m, 97); m = m > .55 * t
        if t > 30 and .03 < m.mean() < .75: T.append([int(i) for i in np.median(c[m], 0)[::-1]] + [int(t)])
    return T[:4]

def hide(O, hx, hy, H, zg):
    """灯の頭 (hx, hy, H) に合う枠をのぞいた O（同じ柱の、もう 1 つの灯をさがす時）"""
    R = []
    for j, C, e, r, B, a in O:
        u, v, al = proj((hx, hy, zg + H), C, e, r); k = FL / al if np.isfinite(al) else 0.; R.append((j, C, e, r, [b for b in B if not (k and abs(u - b[7]) < 1.6 * (b[9] + .1 * k) and abs(v - b[8]) < .4 * k + 4)], a))
    return R

def cell(X, Y, dbg=None, only=None):
    """升の中の、市の街灯の点ごとに、灯の頭・柱の足もと（か壁の付け根）・腕の形・色を、写真と点群から決める"""
    import facades_run as FR, votes as VO, ground as GR, props as PR, poles as PO, shapely
    K = PR.lamps(); K = K[(K[:, 0] >= X) & (K[:, 0] < X + 250) & (K[:, 1] >= Y) & (K[:, 1] < Y + 250)] - (E0, N0)
    if only is not None: K = K[cKDTree(np.array(only)).query(K)[0] < .3]
    elif len(K):                                                                                # 壁の灯として、もう写真で見つけた物（lanterns.py）はのぞく
        import lanterns as LA
        q = [o['k'] for o in LA.load(X, Y) or [] if o['p']]
        if q: K = K[cKDTree(np.float64(q) - (E0, N0)).query(K)[0] > .06]
    if not len(K): return []
    B = FR.charts_of(X, Y)[0]; V = VO.Votes(X, Y, B, n=400); zf0 = GR.dtm(X, Y); zf = lambda a, b: zf0(np.atleast_2d(a), np.atleast_2d(b)).ravel(); gz = lambda a, b: float(zf(a, b)[0]); R = []; RD = PR.roads(); RD = RD[RD[:, 4] > 0] if RD.shape[1] > 4 else RD; RT = cKDTree(RD[:, :2]); L = laser(X, Y); U = shapely.STRtree([shapely.make_valid(shapely.Polygon(p)) for p in PO.foot(X, Y)]); im_ = {}; QP = PO.load(X, Y); MT = PO.match(K, QP); OO = []; A = []
    def wall(x, y):
        p = shapely.points(np.c_[np.ravel(x) + E0, np.ravel(y) + N0]); o = np.full(len(p), 99.)
        if not len(U.geometries): return o
        i, d = U.query_nearest(p, return_distance=True, all_matches=False); o[i[0]] = d; k = np.flatnonzero(o < 1e-6)
        if len(k): g = U.geometries[U.nearest(p[k])]; o[k] = -shapely.distance(shapely.boundary(g), p[k])
        return o
    for (x, y), m in zip(K, MT):                                                               # 1 回目: 1 本ずつ
        z = gz(x, y); js = TC.cams(V, x, y, z, 22., 14) if V.on else []; HD = [q for q in heads(L, x, y, 5.) if q[4] <= 2 and q[5] < 1.5 * q[3] + 3]; js = order(V, js, x, y); ex = QP[m] if m >= 0 else None; ex = None if ex is None else (ex['x'], ex['y'], ex['H']); O = prep(see(V, js[:3], x, y, im_)) if len(js) else []; la = lamp(O, x, y, z, HD, gz, ex) if O else None
        if len(js) > 3 and not (la and la['n'] >= 2 and la['s'] > .8): O += prep(see(V, js[3:6], x, y, im_)); la = lamp(O, x, y, z, HD, gz, ex)
        d_, i_ = RT.query((x + E0, y + N0)); t_ = RD[i_, 2]; v_ = np.array([np.sin(t_), -np.cos(t_)]); v_ = v_ if (RD[i_, :2] - (x + E0, y + N0)) @ v_ > 0 else -v_; vg = 0.
        if len(js): P = np.array([[(x + a, y + b, z + h) for a in (-1.2, 0, 1.2) for b in (-1.2, 0, 1.2)] for h in (5.5, 6.5, 7.5)]).reshape(-1, 3); vg = float(np.mean([(PO.look(V, j, P[None]) == 8).mean() for j in js[:6]]))
        o = dict(k=[round(float(x), 2), round(float(y), 2)], nv=len(js), vg=round(vg, 2), hd=[[round(v, 1) for v in e] for e in HD], ex=None if ex is None else [round(ex[0], 2), round(ex[1], 2), round(ex[2], 2), PO.tone(QP[m])], la=la, t=round(float(t_), 3), rd=round(float(d_), 1), v=[round(float(c), 3) for c in v_], wk=round(float(wall(x, y)[0]), 2)); R.append(o); OO.append(O); A.append((z, HD, ex, v_, t_))
    G = [(r['k'], r['la'], a[4]) for r, a in zip(R, A) if r['la'] and r['la']['H'] > 5.2 and (r['la']['n'] >= 2 and r['la']['s'] > .45 or r['la']['lid'] >= 5)]
    for o, O, (z, HD, ex, v_, t_) in zip(R, OO, A):                                             # 2 回目: 同じ通りの街灯の高さを手がかりに
        (x, y), la = o['k'], o['la']
        if not O: continue
        N = [(g[1]['H'], min(g[1]['s'], 1.5) * math.exp(-math.hypot(g[0][0] - x, g[0][1] - y) / 70.) * (1. if abs(math.sin(g[2] - t_)) < .35 else .3)) for g in G if 1 < math.hypot(g[0][0] - x, g[0][1] - y) < 170]; w = sum(q[1] for q in N)
        if w > .5: N.sort(); c = np.cumsum([q[1] for q in N]); hp = (N[int(np.searchsorted(c, w / 2))][0], min(1., w / 1.5)); la = o['la'] = lamp(O, x, y, z, HD, gz, ex, hp); o['hp'] = [round(hp[0], 2), round(hp[1], 2)]
    I = {i: o for i, o in enumerate(R) if o['la']}
    for i in list(I):                                                                           # 市の点が 2 つあるのに、同じ灯を見つけた時: 点から遠い方は、もう 1 つの灯をさがす
        for k in list(I):
            if k <= i or not R[i]['la'] or not R[k]['la'] or math.hypot(R[i]['k'][0] - R[k]['k'][0], R[i]['k'][1] - R[k]['k'][1]) > 6: continue
            p, q = R[i]['la'], R[k]['la']
            if math.hypot(p['p'][0] - q['p'][0], p['p'][1] - q['p'][1]) > .8 or abs(p['H'] - q['H']) > .9: continue
            w, l = (i, k) if math.dist(R[i]['k'], p['p']) <= math.dist(R[k]['k'], q['p']) else (k, i); P = R[w]['la']; x, y = R[l]['k']; z, HD, ex, v_, t_ = A[l]; n = lamp(hide(OO[l], *P['p'], P['H'], gz(*P['p'])), x, y, z, [h for h in HD if math.hypot(h[0] - P['p'][0], h[1] - P['p'][1]) > .8 or abs(h[2] - P['H']) > .9], gz, ex) if OO[l] else None
            R[l]['dup'] = w; R[l]['la'] = n if n and n['s'] > .3 and n['n'] >= 2 and (math.hypot(n['p'][0] - P['p'][0], n['p'][1] - P['p'][1]) > .6 or abs(n['H'] - P['H']) > .9) else None
    for o, O, (z, HD, ex, v_, t_) in zip(R, OO, A):
        (x, y), la = o['k'], o['la']
        if not la: continue
        hx, hy = la['p']; zh = gz(hx, hy); la['w'] = words(O, np.array([hx, hy, zh + la['H']]), la['H']); la['dw'] = round(float(wall(hx, hy)[0]), 2); la['hc'] = glint(O, hx, hy, la['H'], zh); f = foot(O, hx, hy, la['H'], gz, -v_, wall)
        if f is not None:
            la['foot'] = [round(f[0], 2), round(f[1], 2), round(f[2], 2), f[3]]; fx, fy = f[:2]
            if ex is not None and math.hypot(ex[0] - fx, ex[1] - fy) < 1.5: fx, fy = ex[:2]; la['foot'][:2] = [round(fx, 2), round(fy, 2)]; la['foot'].append(1)
            la['sh'], la['shw'] = arm(O, fx, fy, hx, hy, la['H'], gz(fx, fy)); la['rgb'] = tint(O, fx, fy, la['H'], gz(fx, fy))[:4]
        if dbg is not None: dbg.setdefault('O', {})[tuple(o['k'])] = O
    if dbg is not None: dbg.update(V=V, K=K, zf=zf, wall=wall, O={tuple(r['k']): O for r, O in zip(R, OO)})
    return R

# ---- 決める（書き出しの時）: 同じ通りには同じ街灯が並ぶので、近くの確かな灯とくらべて、高さ・腕の長さ・形・色をそろえ、写真に写らない所をおぎなう
_RAW = {}
def raw(X, Y):
    if (X, Y) not in _RAW: p = f'{D}/{X}_{Y}.json'; _RAW[(X, Y)] = json.load(open(p)) if os.path.exists(p) else None
    return _RAW[(X, Y)]

def judge(o):
    """見つけた灯は確かか → 'w' 壁付け / 'p' 柱 / None"""
    l = o['la']
    if not l or 'w' not in l or l['dw'] < -.7: return None
    a, b = (sum(v for k, v in l['w'].items() if k.endswith('+') == t) for t in (True, False)); hp = o.get('hp'); near = hp and hp[1] > .5 and abs(l['H'] - hp[0]) < .8; ex = o['ex']
    if not (l['n'] >= 2 and l['s'] >= .42 or l['s'] >= .28 and (near and (l['n'] >= 2 or l['s'] >= .5 or o['nv'] < 3 or o['vg'] >= .35) or l['lid'] >= 4 or ex and abs(ex[2] - l['H']) < 1.2)): return None
    return 'w' if a <= .55 * (a + b) and l['H'] < 8.6 and l['dw'] <= 1.6 else 'p'

def wmed(v, w):
    i = np.argsort(v); c = np.cumsum(np.asarray(w)[i]); return float(np.asarray(v)[i][np.searchsorted(c, c[-1] / 2)])

def hue(C, W):
    """柱の色の投票 → props.js の TONE の番号（0 黒 1 灰 2 明るい灰 3 白 4 茶 5 緑）"""
    V = {}
    for c, w in zip(C, W):
        c = np.float64(c[:3]); m = c.mean(); t = 4 if m > 36 and c[0] - c[2] > .24 * m and c[0] > 1.14 * c[1] else 5 if m > 30 and c[1] > 1.10 * c[0] and c[1] > 1.10 * c[2] else 0 if m < 74 else 1 if m < 118 else 2 if m < 196 else 3; V[t] = V.get(t, 0) + w
    if V.get(4, 0) > .38 * sum(V.values()): return 4
    return max(V, key=V.get) if V else 0

# 市の点が 1.6〜1.9 m はなれて 2 つずつならぶ通り = 黒い円柱の灯（バイヤール通り、68 本。写真で 1 本ずつ見て確かめた）: (はじめ, おわり, 幅, 高さ, 組のまん中から柱までのずれ)
RUE = [((540., 1005.), (1030., 1370.), 16., 4.8, (-.08, .24))]

def columns(X, Y):
    """→ [(柱 x, y, 高さ, (市の点 2 つ))]"""
    import props as PR, poles as PO
    K = PR.lamps()[:, :2] - (E0, N0); K = K[(np.abs(K[:, 0] + E0 - X - 125) < 135) & (np.abs(K[:, 1] + N0 - Y - 125) < 135)]; O = []
    for a, b, w, H, e in RUE:
        a, b = np.array(a), np.array(b); l = np.hypot(*(b - a)); u = (b - a) / l; s, t = (K - a) @ u, (K - a) @ (-u[1], u[0]); P = K[(s > 0) & (s < l) & (np.abs(t) < w)]
        if len(P) < 2: continue
        d, i = cKDTree(P).query(P, 2); Q = PO.load(X, Y)
        for k in range(len(P)):
            j = i[k, 1]
            if k < j and i[j, 1] == k and 1.5 < d[k, 1] < 2.: m = (P[k] + P[j]) / 2 + e; q = min(Q, key=lambda q: math.dist((q['x'], q['y']), m), default=None); m = (q['x'], q['y']) if q and math.dist((q['x'], q['y']), m) < .6 else m; O.append((float(m[0]), float(m[1]), H, (P[k], P[j])))
    return [o for o in O if X <= o[0] + E0 < X + 250 and Y <= o[1] + N0 < Y + 250]

def decide(X, Y, NP=None, NH=None):
    """升の市の点ごとに → [(市の点, 'new', dict(x, y（柱の足もと、原点から）, H, L, a 腕の向き, i 形, tn, hd)) か 'wall' / 'old' / 'drop']"""
    import poles as PO, shapely
    M = raw(X, Y)
    if M is None: return None
    R = [o for i in (0, -250, 250) for k in (0, -250, 250) for o in raw(X + i, Y + k) or []]; J = [judge(o) for o in R]; G = []
    for o, j in zip(R, J):
        if j != 'p' or not o['la'].get('foot'): continue
        l = o['la']; f = l['foot']; d = np.subtract(l['p'], f[:2]); G.append(dict(o=o, k=o['k'], t=o['t'], H=l['H'], f=f[2], L=float(np.hypot(*d)), s=min(l['s'], 1.5), of=np.subtract(f[:2], o['k'])))
    W_ = [dict(o=o, k=o['k'], t=o['t'], H=o['la']['H']) for o, j in zip(R, J) if j == 'w']
    def near(o, H=None, r=150.):
        N = [(g, math.exp(-math.dist(g['k'], o['k']) / 60.) * (1. if abs(math.sin(g['t'] - o['t'])) < .35 else .2) * (1. if H is None or abs(g['H'] - H) < 1. else .12) * g['s']) for g in G if g['o'] is not o and math.dist(g['k'], o['k']) < r]; return N
    U = shapely.STRtree([shapely.make_valid(shapely.Polygon(p)) for p in PO.foot(X, Y)]); O = []; QP = PO.load(X, Y); AK = cKDTree(np.array([o['k'] for o in R])) if R else None; NP = np.zeros((0, 2)) if NP is None else NP
    def pylon(x, y, r):
        """近くの電柱 → (x, y, 高さ)"""
        if not len(NP): return None
        d = np.hypot(*(NP - (x, y)).T); i = int(np.argmin(d)); return (float(NP[i][0]), float(NP[i][1]), float(NH[i])) if d[i] < r else None
    def wall(x, y):
        """(x, y) にいちばん近い建物の壁の点と、距離（中は負）"""
        if not len(U.geometries): return None, 99.
        q = shapely.Point(x + E0, y + N0); g = U.geometries[U.nearest(q)]; b = shapely.ops.nearest_points(g.boundary, q)[0]; d = q.distance(b); return (b.x - E0, b.y - N0), -d if g.contains(q) else d
    def build(o, x, y, H, N, own=None, ex=None):
        """柱の灯: 頭 (x, y) か足もと ex から、腕の長さ・形・色を決める"""
        v = np.array(o['v']); w = sum(q[1] for q in N if q[0]['f'] >= .4); Lm = wmed([q[0]['L'] for q in N if q[0]['f'] >= .4], [q[1] for q in N if q[0]['f'] >= .4]) if w > .25 else None; l = own or {}; f = l.get('foot'); L = a = None
        if f and f[2] >= .4: d = np.subtract((x, y), f[:2]); L = float(np.hypot(*d)); a = math.atan2(d[1], d[0]) if L > .3 else None; L = Lm if Lm is not None and w > 1.2 and abs(L - Lm) > .7 and len(f) < 5 and f[2] < .62 else L
        if L is None: L = Lm if Lm is not None else 1.1
        if a is None: a = math.atan2(v[1], v[0])
        if ex is not None: fx, fy = ex[:2]
        elif f and f[2] >= .4 and abs(L - float(np.hypot(*np.subtract((x, y), f[:2])))) < .05: fx, fy = f[:2]
        else: fx, fy = x - math.cos(a) * L, y - math.sin(a) * L
        S = np.zeros(5); sw = 0.
        for g, q in [(dict(o=o), 2.)] * bool(l.get('sh')) + N:
            z = g['o']['la']
            if z.get('sh'): c = q * min(z['shw'], 2.); S += c * np.array(z['sh']); sw += c
        i = int(np.argmax(S / sw + [0, .03, .02, 0, 0])) if sw > .3 else 1 if L < 1.3 else 2; i = i if L > .75 else 1
        c = [(q[:3], 2.) for q in l.get('rgb') or []] + [(q[:3], w_) for g, w_ in N for q in (g['o']['la'].get('rgb') or [])[:2]]; tn = o['ex'][3] if not c and o['ex'] else hue(*zip(*c)) if c else 0
        h = [(np.mean(q[:3]), 2.) for q in l.get('hc') or []] + [(np.mean(q[:3]), w_) for g, w_ in N for q in (g['o']['la'].get('hc') or [])[:2]]; hd = int(bool(h) and wmed([q[0] for q in h], [q[1] for q in h]) > 60)      # 0 = 黒っぽい板の灯（LED）、1 = 明るい灰色のだ円の灯
        return dict(x=float(fx), y=float(fy), H=float(H), L=float(np.clip(L, .3, 3.2)), a=a, i=i, tn=tn, hd=hd)
    for o in M:
        j = judge(o); l = o['la']; x, y = o['k']; hid = o['nv'] < 2 or o['vg'] >= .35
        if j == 'w':
            b, d = wall(*l['p'])
            if b is not None and d < 2.3: a = math.atan2(l['p'][1] - b[1], l['p'][0] - b[0]) + (np.pi if d < 0 else 0); O.append((o['k'], 'wall', dict(x=b[0], y=b[1], H=l['H'], L=float(np.clip(abs(d), .5, 2.2)), a=a))); continue
            j = 'p'
        if j == 'p': O.append((o['k'], 'new', build(o, *l['p'], l['H'], near(o, l['H']), l, o['ex'] if o['ex'] and l.get('foot') and (math.dist(o['ex'][:2], l['foot'][:2]) < 1.6 or l['foot'][2] < .62 and math.dist(o['ex'][:2], l['p']) < 3.2 and abs(o['ex'][2] - l['H']) < 1.8) else None))); continue
        if 'dup' in o: O.append((o['k'], 'drop', None)); continue
        if o['ex']:
            q = min(QP, key=lambda q: math.dist((q['x'], q['y']), o['ex'][:2]), default=None); q = q if q and math.dist((q['x'], q['y']), o['ex'][:2]) < .3 else None
            if q and not hid and 2.8 < q['h'] < 5.6 and not q['lid']:                            # 2 枚以上の写真によく写るのに、灯の頭が見つからない、低い柱 = 柱そのものが光る灯
                t = PO.style(*o['ex'][:2], min(q['h'], 5.), o['ex'][3], .2); O.append((o['k'], 'col', dict(x=o['ex'][0], y=o['ex'][1], H=4.7, t=t if t in (4, 10) else 4, tn=o['ex'][3]))); continue
            if o['ex'][2] >= 5.7:
                H = o['ex'][2]; N = near(o); q = pylon(*o['ex'][:2], 1.); H = min(H, q[2] - .8) if q else H; Hm = wmed([q[0]['H'] for q in N], [q[1] for q in N]) if sum(q[1] for q in N) > .4 else None; H = Hm if Hm and (q or abs(Hm - H) < 1.6) else max(H, 8.) if H < 7.2 else min(H, 11.); r = build(o, 0, 0, H, near(o, H), None, o['ex']); O.append((o['k'], 'new', r))
            else: O.append((o['k'], 'old', None))
            continue
        if not hid: O.append((o['k'], 'drop', None)); continue
        if len(AK.query_ball_point(o['k'], 7.)) >= 3: O.append((o['k'], 'old' if o['nv'] < 2 else 'drop', None)); continue      # 3 つ以上かたまった点 = 建物や木を照らす灯
        N = near(o); w = sum(q[1] for q in N); q = pylon(x, y, 4.6)
        if q and o['nv'] >= 2:                                                                  # 葉にかくれた、電柱に付いた灯
            H = wmed([p[0]['H'] for p in N], [p[1] for p in N]) if w > .5 else 8.; H = min(H, q[2] - .8); O.append((o['k'], 'new', build(o, 0, 0, H, near(o, H), None, q[:2]))); continue
        n_ = sum(g['f'] >= .4 and math.dist(g['k'], o['k']) < 85 and abs(math.sin(g['t'] - o['t'])) < .35 for g, _ in N); ww = sum(math.exp(-math.dist(g['k'], o['k']) / 60.) * (1. if abs(math.sin(g['t'] - o['t'])) < .35 else .2) for g in W_)
        Hm = wmed([p[0]['H'] for p in N], [p[1] for p in N]) if N else 0; un = sum(q[1] for q in N if abs(q[0]['H'] - Hm) < .6) > .75 * w      # 同じ高さの灯がならぶ通りだけ
        if n_ >= 3 and un and w > .5 and w > 1.5 * ww:                                                            # 写真で見えない所: 同じ通りの灯と同じ形で、市の点からの平均のずれの所へ
            v = np.array(o['v']); e = np.array([-v[1], v[0]]); q = [(float(g['of'] @ np.array(g['o']['v'])), g['H'], w_) for g, w_ in N if g['f'] >= .4]
            if q:
                H = wmed([p[1] for p in q], [p[2] for p in q]); c = wmed([p[0] for p in q], [p[2] for p in q]); fx, fy = np.array([x, y]) + v * c; b, d = wall(fx, fy)
                if d < .3 and b is not None: fx, fy = b[0] + v[0] * .35, b[1] + v[1] * .35
                O.append((o['k'], 'new', build(o, 0, 0, H, near(o, H), None, (fx, fy)))); continue
        O.append((o['k'], 'old', None))
    return O

def apply(X, Y, J):
    """升の小物 J の街灯を、写真で確かめた物に置きかえる（手本のある形 3・4・6〜9・11〜15 と、壁の灯で確かめた物はそのまま）"""
    NP = np.float64([n[:2] for n in J.get('np', [])]).reshape(-1, 2) - (E0, N0); NH = [n[3] for n in J.get('np', [])]; Q = decide(X, Y, NP, NH)
    if not Q: return J
    import lanterns as LA, props as PR, poles as PO
    J = dict(J); CO = columns(X, Y); CP = np.float64([c[:2] for c in CO]).reshape(-1, 2); K = np.float64([q[0] for q in Q]); T = cKDTree(K); LP = [o['p'] for o in LA.load(X, Y) or [] if o['p']]; keep = []; st = [q[1] for q in Q]; inn = lambda x, y: X <= x + E0 < X + 250 and Y <= y + N0 < Y + 250
    for q in J['lamp']:
        x, y = q[0] - E0, q[1] - N0
        if q[6] in (1, 5): h = (x + q[4] * math.cos(math.radians(q[7])), y + q[4] * math.sin(math.radians(q[7]))); ok = any(math.dist(h, p[:2]) < 1.3 for p in LP)
        else: ok = q[6] not in (0, 10, 17)
        d, i = T.query((x, y))
        if ok:
            keep.append(q)
            if q[6] not in (1, 5):
                for i in T.query_ball_point((x, y), 4.8):
                    if st[i] != 'done' and Q[i][1] in ('new', 'old', 'drop', 'col') and (Q[i][1] != 'new' or math.dist((x, y), (Q[i][2]['x'], Q[i][2]['y'])) < 2.6): st[i] = 'done'      # 手本のある灯が、もう立っている
        elif d > 5.6 or st[i] == 'old': keep.append(q)
    A = []; top = PR.ground(X, Y); gz = lambda x, y: float(top(x + E0, y + N0))
    for x, y, H, k in CO:
        if any(q[6] == 4 and math.dist((x + E0, y + N0), q[:2]) < 2.2 for q in keep): continue
        A.append([round(x + E0, 2), round(y + N0, 2), round(gz(x, y), 2), H, 0, 0, 4, 0, 0])
    if CO: KC = cKDTree(np.array([p for c in CO for p in c[3]])); st = ['done' if KC.query(q[0])[0] < .1 else s for q, s in zip(Q, st)]; keep = [q for q in keep if q[6] in (1, 4, 5) or KC.query((q[0] - E0, q[1] - N0))[0] > 1.6]
    for (k, t, r), s in zip(Q, st):
        if t not in ('new', 'wall', 'col') or s == 'done': continue
        z = gz(r['x'], r['y']); z = z if z == z else gz(*k)
        if z != z: continue
        if t == 'col':
            if not any(q[6] in (4, 10) and math.dist((r['x'] + E0, r['y'] + N0), q[:2]) < 1.2 for q in A + keep): A.append([round(r['x'] + E0, 2), round(r['y'] + N0, 2), round(z, 2), r['H'], 0, 0, r['t'], 0, r['tn']])
            continue
        if t == 'wall':                                                                         # 形（1 昔のランタン / 5 今の灯）は、まわりの壁の灯と同じに
            W = [(math.exp(-math.dist((r['x'] + E0, r['y'] + N0), q[:2]) / 40.), q[6]) for q in J['lamp'] if q[6] in (1, 5)]; w1, w5 = (sum(w for w, k_ in W if k_ == c) for c in (1, 5)); c = 1 if w1 > w5 else 5 if w5 > w1 else 1 if math.hypot(r['x'] + 114, r['y'] - 52) < 900 else 5
            c = PO.wallstyle(r['x'], r['y'], c); A.append([round(r['x'] + E0, 2), round(r['y'] + N0, 2), round(z, 2), round(r['H'] + .13 * (c == 1), 2), round(min(r['L'], 1.6) if c == 1 else r['L'], 2), 0, c, round(math.degrees(r['a']), 1)]); continue
        x, y, L, ty = r['x'], r['y'], r['L'], 21 if r['i'] == 0 else 20
        if len(NP):                                                                             # 電柱に付いた灯: 腕だけ
            hx, hy = x + math.cos(r['a']) * L, y + math.sin(r['a']) * L; d = np.hypot(*(NP - (x, y)).T); dh = np.hypot(*(NP - (hx, hy)).T); i = int(np.argmin(np.minimum(d, dh * .5 + .4)))
            if (d[i] < 1.2 or dh[i] < 2.4 and d[i] < 2.4) and NH[i] > r['H'] - 1.2: x, y = NP[i]; e = (hx - x, hy - y); n_ = math.hypot(*e); L, r['a'] = (min(n_, 2.6), math.atan2(e[1], e[0])) if n_ > .5 else (L, r['a']); ty = 22
        if any(q[6] in (20, 21, 22) and math.dist((x, y), (q[0] - E0, q[1] - N0)) < .8 for q in A):      # 同じ柱の 2 つめの灯
            q = next(q for q in A if q[6] in (20, 21, 22) and math.dist((x, y), (q[0] - E0, q[1] - N0)) < .8); x, y = q[0] - E0, q[1] - N0
            if abs(math.atan2(math.sin(r['a'] - math.atan2(q[5], q[4])), math.cos(r['a'] - math.atan2(q[5], q[4])))) < .5 and abs(q[3] - r['H']) < 1: continue
            ty = 22 if ty != 21 else 21
        A.append([round(x + E0, 2), round(y + N0, 2), round(z, 2), round(r['H'], 2), round(math.cos(r['a']) * L, 2), round(math.sin(r['a']) * L, 2), ty, max(0, r['i'] - 1) + 10 * r['hd'], r['tn']])
    keep = [q for q in keep if q[6] not in (0, 10, 17) or all(math.dist(q[:2], a[:2]) > 1.6 for a in A)]; P = np.float64([a[:2] for a in A if a[6] in (4, 20, 21)]).reshape(-1, 2)
    if len(P): t = cKDTree(P); J['mast'] = [m for m in J.get('mast', []) if t.query(m[:2])[0] > .8]; J['post'] = [m for m in J['post'] if t.query(m[:2])[0] > .35]
    J['lamp'] = keep + A; return J

def run(a):
    X, Y = a; p = f'{D}/{X}_{Y}.json'; t = time.time()
    if os.path.exists(p) and not os.environ.get('REDO'): return
    os.makedirs(D, exist_ok=True); R = cell(X, Y); json.dump(R, open(p + '.tmp', 'w'), separators=(',', ':')); os.replace(p + '.tmp', p); print(X, Y, len(R), 'lamps', sum(bool(r['la']) for r in R), 'seen', round(time.time() - t, 1), 's', flush=True)

if __name__ == '__main__':
    n, J = int(sys.argv[1]), [tuple(map(int, a.split(','))) for a in sys.argv[2:]]
    if n > 1:
        import multiprocessing as mp
        with mp.get_context('spawn').Pool(n, maxtasksperchild=4) as P: list(P.imap_unordered(run, J))
    else: [run(a) for a in J]
