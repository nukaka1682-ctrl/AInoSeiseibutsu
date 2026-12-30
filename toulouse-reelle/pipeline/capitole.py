"""カピトール広場。石の格子（18 m ごとの太い帯と細い帯、市松に向きを変える小さな敷石、板石の間とオック十字）と、広場の家具（5 灯の街灯、木の植木箱、石のベンチと腰かけ、緑の日よけ）を、
航空写真・点群・360°写真で測った位置に置く。座標は広場の向きにそった (u, v)（m）: u = 市庁舎の方、v = 北の方。
paint(絵) … 地面の絵 / mat(…) … 舗装の種類の地図（種類の番号 1 = この広場の模様。mats.js の capi() が同じ式で描く） / items() … 家具"""
import math, numpy as np, cv2, shapely
from common import *
A = math.radians(7.75); CA, SA, CX, CY = math.cos(A), math.sin(A), 285., 620.
def uv(x, y): return (x - CX) * CA + (y - CY) * SA, -(x - CX) * SA + (y - CY) * CA
def xy(u, v): return CX + u * CA - v * SA, CY + u * SA + v * CA
def near(x0, y0, x1, y1): return x1 > 225 and x0 < 348 and y1 > 535 and y0 < 682
def inside(x, y): u, v = uv(x, y); return -42.9 < u < 46.5 and -62.9 < v < 38.1
U0, U1, V0, V1 = -42.9, 49.7, -73.2, 49.7                                                          # 広場と、北と南の通り（建物の面まで）
kn = lambda u: 38.15 + .0135 * np.maximum(u - 28, 0) ** 2                                          # 北の通りの南の縁
km = lambda u: 44.10 + .035 * np.maximum(u - 26, 0) ** 2                                           # 北の通りの北の縁
ks = lambda u: -63.0 - .025 * np.maximum(u - 29, 0) ** 2                                           # 南の通りの北の縁
kt = lambda u: -69.7 - .010 * np.maximum(u - 29, 0) ** 2                                           # 南の通りの南の縁
SETT, SLAB = np.float32([90, 94, 104]), np.float32([107, 113, 127])                               # B, G, R（くもりの日の正面写真で、白い石との比。水平な面は壁の 2 倍の光を受ける分を割り戻した）
CROSS = np.float64([(.64, .56), (2.04, .76), (3.64, 1.26), (4.74, 1.86), (5.74, 2.76), (5.64, 2.26), (5.84, 1.26), (6.24, .46), (6.54, 0)]); XC = (2.70, -12.48)

def _bx(x, h, f): return np.clip((np.minimum(x + f, h) - np.maximum(x - f, -h)) / (2 * f), 0, 1)
def pattern(u, v, f):
    """(u, v) の点の色（B, G, R）。f = 画素の半分の幅（m）。mats.js の capi() と同じ形"""
    a, b = (u - 11.71) % 18., (v - 14.50) % 18.01; m, n = 9 - np.abs(a - 9), 9 - np.abs(b - 9.005); st = (v > kn(u)) & (v < km(u)) | (v < ks(u)) & (v > kt(u)); wk = (v >= km(u)) | (v <= kt(u))
    s = 1 - (1 - _bx(m, 1.125, f)) * (1 - _bx(n, 1.125, f)) * (1 - _bx(m - 5.08, .27, f)) * (1 - _bx(n - 5.08, .27, f)); s = np.maximum(s, (np.abs(u - 2.71) < 7.9) & (np.abs(v + 12.515) < 7.9)); s = np.where(st, 0., np.where(wk, .85, s))
    for k in (kn(u) - .20, km(u) + .16, ks(u) + .20, kt(u) - .16): s = np.maximum(s, _bx(v - k, .17, f) * 1.25)
    c = np.log(SETT + 0.) + s[..., None] * (np.log(SLAB) - np.log(SETT)); p, q = np.abs(u - XC[0]), np.abs(v - XC[1]); p, q = np.maximum(p, q), np.minimum(p, q); k = p < 8.4
    if k.any():
        d = np.full(u.shape, 9.); P = np.stack([p[k], q[k]], -1); e = np.full(len(P), 9.)
        for g, h in zip(CROSS[:-1], CROSS[1:]): w = h - g; t = np.clip(((P - g) @ w) / (w @ w), 0, 1); e = np.minimum(e, np.hypot(*(P - g - t[:, None] * w).T))
        d[k] = e; o = np.minimum(np.hypot(p - 7., q), np.hypot(p - 6.03, q - 3.5)); li = _bx(d - .17, .05, f)[..., None]; dk = _bx(d, .12, f)[..., None]; ds = np.clip((.625 - o) / (2 * f) + .5, 0, 1)[..., None]; c = c * (1 - dk) + dk * np.log(np.float32([51, 56, 63])); c = c * (1 - li) + li * np.log(np.float32([148, 160, 170])); c = c * (1 - ds) + ds * np.log(np.float32([42, 48, 55]))
    for g, h in ((-12.2, -1.0), (16., 28.)): w = (_bx(u - (g + h) / 2, (h - g) / 2, f) * _bx(v - 30.15, .85, f))[..., None]; c = c * (1 - w) + w * np.log(np.float32([53, 51, 50]))
    return np.exp(c)

def ramp_paint(c, u, v, f):
    """車の坂の床: 茶色がかった床、排水の格子、白い線、歯のような白い三角"""
    for (a, b, lo, hi), (vl, G, tri) in zip([q[0] for q in RAMPS], ((-43.55, ((-44.25, -42.3), (-47.3, -46.0)), None), (-49.9, ((-52.4, -48.6),), (-5.15, -4.6)))):
        m = (u > a) & (u < b) & (v > lo) & (v < hi)
        if not m.any(): continue
        o = np.full(c.shape, 1., np.float32) * np.float32([85, 96, 110]); w = lambda k: k[..., None]
        for y0, y1 in G: k = w(_bx(u - 7.15, 1.9, f) * _bx(v - (y0 + y1) / 2, (y1 - y0) / 2, f)); g = np.float32([64, 66, 66]) * (1.35 - .55 * w(_bx(np.mod(u, .5) - .25, .22, f))); o = o * (1 - k) + g * k
        k = w(_bx(v - vl, .06, f) * _bx(np.mod(u, 2.2) - 1.1, 1.06, f)); o = o * (1 - k) + np.float32([158, 166, 172]) * k
        if tri: t = (u - tri[0]) / (tri[1] - tri[0]); p = np.mod(v, .7) - .35; k = w(np.clip((t * .30 - np.abs(p)) / (2 * f) + .5, 0, 1) * ((t > 0) & (t < 1)) * (v < -49.4) * (v > -53.6)); o = o * (1 - k) + np.float32([176, 182, 186]) * k
        c = np.where(m[..., None], o, c)
    return c

def paint(g, x0, y1, res):
    """地面の絵 g（行 0 = 北、左上が (x0, y1)）の、広場と前後の通りの分を描く"""
    n = g.shape[0]; w = n * res
    if not near(x0, y1 - w, x0 + w, y1): return g
    X, Y = np.meshgrid(x0 + (np.arange(n) + .5) * res, y1 - (np.arange(n) + .5) * res); u, v = uv(X, Y); k = (u > U0) & (u < U1) & (v > V0) & (v < V1)
    if not k.any(): return g
    i, j = np.nonzero(k.any(1))[0], np.nonzero(k.any(0))[0]; s = np.s_[i[0]:i[-1] + 1, j[0]:j[-1] + 1]; rng = np.random.default_rng(3); N = 220; q = np.zeros((N, N), np.float32)
    for m, a in ((9, .05), (31, .035), (90, .03)): q += a * cv2.resize(rng.normal(size=(m, m)).astype(np.float32), (N, N), interpolation=cv2.INTER_CUBIC)
    c = ramp_paint(pattern(u[s], v[s], res / 2), u[s], v[s], res / 2) * np.exp(cv2.remap(q, ((X[s] - 200) / 160 * N).astype(np.float32), ((Y[s] - 520) / 180 * N).astype(np.float32), cv2.INTER_LINEAR, borderMode=cv2.BORDER_REFLECT))[..., None]; m = np.clip(np.minimum(np.minimum(u[s] - U0, U1 - u[s]), np.minimum(v[s] - V0, V1 - v[s])) / .1, 0, 1)[..., None]; o = g.copy(); o[s] = np.clip(o[s] * (1 - m) + c * m, 0, 255).astype(np.uint8); return o

def mat(a, x0, y1, res=.25):
    n = a.shape[0]; w = n * res
    if not near(x0, y1 - w, x0 + w, y1): return a
    X, Y = np.meshgrid(x0 + (np.arange(n) + .5) * res, y1 - (np.arange(n) + .5) * res); u, v = uv(X, Y); o = np.where((u > U0) & (u < U1) & (v > V0) & (v < V1), 1, a)
    for q in RAMPS: o[(u > q[0][0]) & (u < q[0][1]) & (v > q[0][2]) & (v < q[0][3])] = 0
    return o.astype(np.uint8)

_G = None
def _ground():
    """広場の地面の高さ（点群の細かいでこぼこ = 市の日の屋台のあとを消す）。左上 (200, 712)、0.5 m"""
    global _G
    if _G is None:
        import facades as F
        g = ras_window('gnd', 200 + E0, 520 + N0, 372 + E0, 712 + N0).astype(np.float32); X, Y = np.meshgrid(200.25 + np.arange(g.shape[1]) * .5, 711.75 - np.arange(g.shape[0]) * .5); u, v = uv(X, Y)
        for a, b, c, d in [(-9.2, 17.6, -56.3, -40.3)] + [(q[0] - 1, q[1] + 1, min(q[2], q[3]) - 1, max(q[2], q[3]) + 1) for q in STAIRS]: g[(u > a) & (u < b) & (v > c) & (v < d)] = np.nan      # 坂と階段の穴はふさいでおく（sink で掘る）
        g = F.fill_nan(g).astype(np.float32); m = cv2.medianBlur(g, 5)
        for _ in range(3): m = cv2.medianBlur(m, 5)
        _G = cv2.GaussianBlur(m, (0, 0), 3.)
    return _G
def z(x, y):
    x, y = np.atleast_1d(np.float32(x)), np.atleast_1d(np.float32(y)); s, n = x.shape, x.size; w = min(n, 8192); p = -n % w          # remap は幅 32767 までなので折りたたむ
    q = lambda a, f: f(np.pad(a.ravel(), (0, p)).reshape(-1, w)).astype(np.float32); return cv2.remap(_ground(), q(x, lambda a: (a - 200) / .5 - .5), q(y, lambda a: (712 - a) / .5 - .5), cv2.INTER_LINEAR).ravel()[:n].reshape(s)
def _flat(u, v):
    """高さを均してよい所の重み（建物の壁ぎわは元のまま）"""
    return np.clip(np.minimum(np.minimum(u - U0 - 1.5, U1 - 2.2 - u), np.minimum(v - V0 - 2, V1 - 2 - v)) / 2., 0, 1)
def level(g, x0, y1, res=.5):
    H, W = g.shape
    if not near(x0, y1 - H * res, x0 + W * res, y1): return g
    X, Y = np.meshgrid(x0 + (np.arange(W) + .5) * res, y1 - (np.arange(H) + .5) * res); w = _flat(*uv(X, Y)); return (g * (1 - w) + z(X, Y) * w).astype(np.float32) if (w > 0).any() else g

# 地下駐車場の入口・出口の坂と、降りる階段 2 か所（点群の生の点から測った高さ、H0 からの m）
RAMPS = [((-8.2, 16.2, -48.05, -41.75), [(-8.2, 13.06), (-6, 12.80), (-4, 12.52), (-2, 12.25), (0, 12.0), (2, 11.78), (4, 11.55), (6, 11.30), (8, 11.04), (10, 10.80), (12, 10.54), (14, 10.30), (16.2, 10.06)]),
         ((-7.82, 17.0, -54.38, -48.05), [(-7.82, 10.08), (-5.5, 10.18), (-4, 10.34), (-2, 10.58), (0, 10.82), (2, 11.06), (4, 11.30), (6, 11.56), (8, 11.83), (10, 12.06), (12, 12.31), (14, 12.55), (16, 12.80), (17., 12.93)])]
STAIRS = [(44.2, 45.75, -44.05, -48.75, 12.66, 10.12, 12.72), (44.15, 45.8, 20.9, 25.2, 12.32, 9.85, 12.36)]     # u0, u1, 上の端 v, 下の端 v, 上の高さ, 下の高さ, まわりの高さ
def slope(q, u): return np.interp(u, *np.float64(q[1]).T)
def sink(x, y, z):
    """地面の高さ z（原点からの x, y）を、坂と階段の中だけ掘り下げる"""
    if not near(np.min(x), np.min(y), np.max(x), np.max(y)): return z
    u, v = uv(x, y); z = np.array(z, float)
    for q in RAMPS: a, b, c, d = q[0]; z = np.where((u > a) & (u < b) & (v > c) & (v < d), slope(q, u), z)
    for a, b, c, d, h0, h1, _ in STAIRS: z = np.where((u > a) & (u < b) & ((v - c) * (v - d) < 0), h0 - .3 + (h1 - h0) * (v - c) / (d - c), z)
    return z
def breaks(O, TS):
    """階段の穴のふち（縁石と同じ書式の、段差の線）"""
    R = []
    for a, b, c, d, h0, h1, hg in STAIRS:
        L = abs(d - c); n = int(L / .6) + 1; t = np.linspace(0, 1, n); vs = c + (d - c) * t; k = np.sign(d - c); us = np.linspace(a, b, 4)[1:-1]; U = np.r_[np.full(n, a), us, np.full(n, b)]; V = np.r_[vs, np.full(len(us), d), vs[::-1]]; T = np.r_[t, np.ones(len(us)), t[::-1]]
        Nu = np.r_[np.full(n - 1, -1.), -1, np.zeros(len(us)), 1, np.ones(n - 1)]; Nv = np.r_[np.zeros(n - 1), k, np.full(len(us), k), k, np.zeros(n - 1)]; x, y = xy(U, V); P = np.c_[x - O[0], y - O[1]]; N = np.c_[Nu * math.cos(A) - Nv * math.sin(A), Nu * math.sin(A) + Nv * math.cos(A)]
        if (P > .5).all() and (P < TS - .5).all(): R.append((P, N, h0 - .3 + (h1 - h0) * T, np.full(len(U), hg)))
    # 地下駐車場の坂のふち（石の台の中にかくれる線）: 坂 1 = 北・東・まんなか、坂 2 = 南・西・まんなか
    up = lambda u, v, n: z(*xy(u + n[0] * .7, v + n[1] * .7)) - H0
    for q, o_, L in ((RAMPS[0], RAMPS[1], ((-8.2, -42., 16.2, -42., (0, 1)), (16.2, -42., 16.2, -48.06, (1, 0)), (16.2, -48.06, 5.9, -48.06, (0, -1)))), (RAMPS[1], RAMPS[0], ((17., -54.38, -7.82, -54.38, (0, -1)), (-7.82, -54.38, -7.82, -48.06, (-1, 0)), (-7.82, -48.06, 4.7, -48.06, (0, 1))))):
        U, V, Q, H = [], [], [], []
        for i, (a, c, b, d, n) in enumerate(L):
            t = np.linspace(0, 1, int(max(abs(b - a), abs(d - c)) / .6) + 1)[(1 if i else 0):]; u, v = a + (b - a) * t, c + (d - c) * t; U.append(u); V.append(v); Q.append(np.tile(np.float64(n), (len(t), 1))); H.append(slope(o_, u) if i == 2 else up(u, v, n))
            if i < 2: Q[-1][-1] += L[i + 1][4]
        U, V, Q, H = map(np.concatenate, (U, V, Q, H)); x, y = xy(U, V); P = np.c_[x - O[0], y - O[1]]; N = np.c_[Q[:, 0] * CA - Q[:, 1] * SA, Q[:, 0] * SA + Q[:, 1] * CA]; lo = slope(q, U)
        if (P > .5).all() and (P < TS - .5).all(): R.append((P, N, lo, np.maximum(H, lo + .02)))
    return R
def guards(bx):
    """坂と階段の穴に落ちないための線 [(x0, y0, x1, y1, z)]。石の台と柵の外がわ。z = その線が効く床の高さ（±1.6 m）"""
    if not near(*bx): return []
    R = [(a, b, c, d, z_) for a, b, c, d in ((-8.22, 16.62, -42.22, -41.12), (-7.5, 15.9, -48.5, -47.62), (-7.5, 16.42, -54.8, -53.96), (-8.22, -7.42, -54.8, -47.62), (15.8, 16.62, -48.5, -41.15)) for z_ in (12.9, 10.3)] + [(2.92, 5.13, -56.03, -54.8, 13.)]
    for a, b, c, d, h0, h1, hg in STAIRS: k = np.sign(d - c); lo, hi = sorted((c - .1 * k, d + .3 * k)); R.append((a - .3, b + .22, lo, hi, hg + .2))
    o = []
    for a, b, c, d, z_ in R:
        q = [(a, c), (b, c), (b, d), (a, d), (a, c)]
        for (u0, v0), (u1, v1) in zip(q[:-1], q[1:]):
            n = max(1, int(math.hypot(u1 - u0, v1 - v0) / 4))
            for i in range(n):
                p, r = xy(u0 + (u1 - u0) * i / n, v0 + (v1 - v0) * i / n), xy(u0 + (u1 - u0) * (i + 1) / n, v0 + (v1 - v0) * (i + 1) / n); mx, my = (p[0] + r[0]) / 2, (p[1] + r[1]) / 2
                if bx[0] <= mx < bx[2] and bx[1] <= my < bx[3]: o.append((*p, *r, float(z_)))
    return o
def hit(r):
    """この広場で、点群から壁と読みちがえた物（傘・坂の台・階段の柵）か"""
    k = r.get('key', (0, 0, 0))
    if (r.get('attr') or {}).get('src') not in ('civ', 'fen', 'lid') or not (574000 <= k[0] <= 574250 and 6279250 <= k[1] <= 6279500): return False
    c = shapely.from_wkb(r['poly']).centroid; u, v = uv(c.x - E0, c.y - N0); return U0 + 1 < u < 47.5 and -62.9 < v < 38.1

def wall(P): u, v = uv(P[:, 0].mean(), P[:, 1].mean()); return U0 + 1 < u < 47.5 and -62.9 < v < 38.1

def kerb(R, O, TS):
    """北と南の通りの縁石: 写真で測ったなめらかな線に置きかえる（低い石、段差 4 cm）"""
    if not near(O[0], O[1], O[0] + TS, O[1] + TS): return R
    keep = []
    for P, N, zl, zh in R:
        u, v = uv(P[:, 0] + O[0], P[:, 1] + O[1]); k = (u > U0) & (u < 46) & ((v > 33) & (v < 47.5) | (v < -58) & (v > -73) | (u < 41) & (v > -63) & (v < 38)); i = 0
        while i < len(P):
            j = i
            while j + 1 < len(P) and k[j + 1] == k[i]: j += 1
            if not k[i] and j > i: keep.append((P[i:j + 1], N[i:j + 1], zl[i:j + 1], zh[i:j + 1]))
            i = j + 1
    for f, a, b, s in ((kn, -29., 44., -1), (km, -21., 34., 1), (ks, -29., 40., 1), (kt, -20., 40., -1)):    # s: 高い側の v の向き
        u = np.linspace(a, b, int((b - a) / 1.1) + 1); v = f(u); x, y = xy(u, v); P = np.c_[x - O[0], y - O[1]]; d = np.gradient(P, axis=0); d /= np.hypot(*d.T)[:, None]; N = np.c_[-d[:, 1], d[:, 0]] * s; g = z(x, y) - H0; e = np.clip(np.minimum(u - a, b - u) / 1.5, .06, 1) * .02; inn = (P > 0).all(1) & (P < TS).all(1); i = 0
        # タイルの縁を横切る所に点を足す
        while i < len(u):
            if not inn[i]: i += 1; continue
            j = i
            while j + 1 < len(u) and inn[j + 1]: j += 1
            Q, M_, G_, E_ = P[i:j + 1], N[i:j + 1], g[i:j + 1], e[i:j + 1]
            for side, o in ((0, i - 1), (1, j + 1)):
                if 0 <= o < len(u):
                    p, q = (P[i], P[o]) if side == 0 else (P[j], P[o]); t = [((0. if q[c] < 0 else TS) - p[c]) / (q[c] - p[c]) for c in (0, 1) if q[c] < 0 or q[c] > TS]; t = min(t); c = np.clip(p + (q - p) * t, 0, TS)[None]; r = (c, M_[:1], G_[:1], E_[:1]) if side == 0 else (c, M_[-1:], G_[-1:], E_[-1:])
                    if np.hypot(*(c[0] - p)) > .03: Q, M_, G_, E_ = [np.concatenate([a_, b_] if side == 0 else [b_, a_]) for a_, b_ in zip(r, (Q, M_, G_, E_))]
                    else: Q = Q.copy(); Q[0 if side == 0 else -1] = c[0]
            if len(Q) > 1: keep.append((Q, M_, G_ - E_, G_ + E_))
            i = j + 1
    return keep

# ---- 家具
POSTS = (25.4, 16.5, 9.3, -4., -12.5, -20., -27.5, -36.8); SPAN = [(25.4, 16.5), (16.5, 9.3), (-4., -12.5), (-12.5, -20.), (-20., -27.5), (-27.5, -36.8)]
def items():
    """[種類, u, v, 向き（u 軸から反時計まわりの度）, 大きさ x, y, z]"""
    L = [('cand5', u, v, 0, 1, 1, 1) for u in (-24.5, -6.3, 11.6, 29.6) for v in (32.5, -57.5)]
    for a, b in ((-17.9, -16.0), (-12.5, -10.6), (-7.2, -5.2), (6.4, 8.2), (13.8, 15.5), (17.3, 19.2), (21.3, 23.0)): L.append(('bac', (a + b) / 2, 46.05, 0, 1, 1, 1))                       # 青い植木箱（北の通りの北）
    for a, b in ((-18., -16.2), (-12.9, -11.1), (-7.5, -5.7), (-3.7, -1.9), (7.5, 9.3), (13.1, 14.9), (19.4, 21.2)): L.append(('bac2', (a + b) / 2, 36.45, 0, 1, 1, 1))                        # 緑がかった灰色の植木箱（南がわ）
    for a, b in ((-19.4, -17.6), (.3, 2.1), (8.0, 9.8), (12.3, 14.1), (18.1, 19.9), (24.4, 26.2)): L.append(('bac', (a + b) / 2, -61.35, 0, 1, 1, 1))
    for u in (-9.2, -4.8, .7, 10.9, 17.2, 25.7): L.append(('banc', u, 37.35, 0, 1, 1, 1))
    for u in (-3.3, 5.2, 16.2, 22.4): L.append(('banc', u, -61.95, 0, 1, 1, 1))
    for u in (-19.4, -17.5, -15.6, -13.7, -11.8, -10.0): L.append(('cube', u, -41.7, 0, 1, 1, 1))
    for u in (-22, -20.2, -18.3, -16.4, -14.6, -12.7, -10.9, -9, 16.9, 18.7, 20.6, 22.5, 24.4, 26.2): L.append(('cube', u, -48.1, 0, 1, 1, 1))
    for u, v, d in ((28., -48.7, 10), (29.8, -49.4, 20), (31.4, -50.3, 30), (32.9, -51.5, 40), (34.3, -52.7, 45), (35.3, -53.9, 50), (36.2, -55.5, 60), (36.9, -57.1, 70), (37.6, -58.7, 75), (-22.6, 34.4, 10), (-19.4, 37.3, 0), (-20.9, 37.2, 0), (-22.5, 37.1, 0)): L.append(('cube', u, v, d, 1, 1, 1))
    for v in (31.3, 27.8, 16.5, 13.9, .5, -2., -6.2, -18.1, -24.2, -33.6, -44.5, -55.4, -58.5, -60.4): L += [('cube', -25.15, v, 0, 1, 1, 1), ('cube', -30.35, v, 0, 1, 1, 1)]
    for v in (29.6, 25.6, 23.9, 22.1, 20.4, 11.8, 10.3, 7.2, 5.5, 3.8, -3.6, -8., -9.8, -11.6, -22.4, -28.1, -30., -31.6): L.append(('borne', -26.1, v, 0, 1, 1, 1))
    for u in (-13., -14.4, 4.2, 5.7, 22.9, 29.5): L.append(('borne', u, 37.75, 0, 1, 1, 1))
    for v in POSTS: L += [('socle', -22.2, v, 0, 1, 1, 1), ('socle', -8., v, 0, 1, 1, 1)]
    for a, b in SPAN: L.append(('ombr', -15.1, (a + b) / 2, 0, 1, 1, round((a - b) / 8., 3)))
    rng = np.random.default_rng(11); bad = [(q[1], q[2], 2.1 if q[0] == 'socle' else 1.2) for q in L if q[0] in ('socle', 'cand5')]
    for a, b, c, d, s in ((-24.3, -6.2, 8.6, 27.6, 2.35), (-24.3, -6.2, -40., -3.2, 2.35), (-42.2, -31.4, 8.6, 32., 2.4), (-42.2, -31.4, -59., -2.6, 2.4)):                                     # 喫茶店のテラスの席
        for u in np.arange(a + 1, b - .6, s):
            for v in np.arange(c + 1, d - .6, s):
                x, y = u + rng.uniform(-.25, .25), v + rng.uniform(-.25, .25)
                if rng.random() < .93 and all(abs(x - p) > r or abs(y - q) > r * .85 for p, q, r in bad): L.append(('table', x, y, rng.uniform(0, 360), 1, 1, 1))
    L.append(('totem', 40.8, -37.3, 90, 1, 1, 1)); return L
PARA = [(u, v, 3.6) for v0, v1 in ((8.6, 27.6), (-40., -3.2)) for u in (-20.4, -15.2, -10.) for v in np.arange(v0 + 2., v1 - 1.2, 3.9)]                                                       # 日よけの下の、白い傘（北のテラスは開き、南は半分たたむ）
BORNES = [(38.7, -61.), (39.8, -62.), (41., -63.5), (36.3, 37.6), (37.6, 37.9), (38.9, 38.2), (40.3, 38.7), (41.6, 39.2), (43., 39.8)]                                                          # 頭の赤い細い柱
def trees(x0, y0, TS):
    """植木箱の木（サルスベリのように、根元から扇形に広がる株立ち）。pack.trees と同じ形（位置は cm）"""
    import trees as TR
    o = []; vs = 28
    if not near(x0 - E0, y0 - N0, x0 + TS - E0, y0 + TS - N0): return o
    for n, q in enumerate([q for q in items() if q[0] in ('bac', 'bac2')]):
        x, y = xy(q[1], q[2])
        if not (x0 <= x + E0 < x0 + TS and y0 <= y + N0 < y0 + TS): continue
        rng = np.random.default_rng(100 + n); H, R = rng.uniform(3.1, 3.9), rng.uniform(1.45, 1.8); D = np.int64([int(2 * R * 100 / vs) + 3] * 2 + [int((H - .7) * 100 / vs) + 2]); k, j, i = np.meshgrid(*[np.arange(d) for d in D[::-1]], indexing='ij'); c = D / 2; f = cv2.resize(rng.normal(size=(5, 5)).astype(np.float32), (int(D[0]), int(D[1])), interpolation=cv2.INTER_CUBIC); t = (k + .5) / D[2]; r = np.hypot(i + .5 - c[0], j + .5 - c[1]) * vs / 100; rm = R * (.30 + .85 * np.sqrt(np.clip(t * 1.5, 0, 1))) * np.sqrt(np.clip(1.06 - (np.clip(t - .55, 0, 1) / .5) ** 2, 0, 1)) + f[None] * .16
        m = (r < rm) & (rng.random(r.shape) < np.where(r > rm - .5, .66, .30)); ids = np.flatnonzero(m.ravel()); zg = float(z(x, y)[0]) - H0 + 1.45; X, Y = (x + E0 - x0) * 100, (y + N0 - y0) * 100
        o.append([1, round(X), round(Y), round(zg * 100), round(H * 10), 9, vs, [round(X - c[0] * vs), round(Y - c[1] * vs), round((zg + .7) * 100)], D.tolist(), TR.vint(np.diff(ids, prepend=0)), [[84, 104, 62], [96, 108, 58], [78, 98, 60]][n % 3]])
    return o

def props(out, X, Y):
    """props.py の結果から、この広場にない物（市の日の屋台の傘、車と読みちがえた傘、実在しないトイレなど）を外し、家具を足す"""
    if not near(X - E0, Y - N0, X + 250 - E0, Y + 250 - N0): return out
    inn = lambda x, y: X <= x < X + 250 and Y <= y < Y + 250
    def at(q, i): u, v = uv(q[i] - E0, q[i + 1] - N0); return u, v
    sq = lambda u, v, m=0.: U0 - m < u < 47.2 and -62.9 < v < 38.1
    out['car'] = [q for q in out['car'] if not sq(*at(q, 0), 2)]
    out['para'] = [q for q in out['para'] if not sq(*at(q, 0)) or at(q, 0)[0] < -31]
    out['lamp'] = [q for q in out['lamp'] if not (sq(*at(q, 0)) and at(q, 0)[0] < 44)]
    fr = lambda u, v: 44 < u < 52 and -68 < v < 43                                             # 市庁舎の正面（capfront.py）の壁ぎわ: 街灯と石の腰掛けは正面の立体に入っている
    out['lamp'] = [q for q in out['lamp'] if not fr(*at(q, 0))]; out['item'] = [q for q in out['item'] if q[0] != 'bench' or not fr(*at(q, 1))]
    for k in ('post', 'mast'): out[k] = [q for q in out[k] if not sq(*at(q, 0))]
    out['item'] = [q for q in out['item'] if not sq(*at(q, 1)) or at(q, 1)[0] > 44 and q[0] != 'toilets']
    for k, u, v, d, *s in items():
        x, y = xy(u, v); x += E0; y += N0
        if inn(x, y): out['item'].append([k, round(x, 2), round(y, 2), round(float(z(x - E0, y - N0)[0]), 2), round((90 - 7.75 - d) % 360, 1)] + ([*s] if s != [1, 1, 1] else []))
    for u, v, w in PARA:
        x, y = xy(u, v); x += E0; y += N0
        if inn(x, y) and all(math.hypot(u - a, v - b) > 1.9 for a in (-22.2, -8.) for b in POSTS): out['para'].append([round(x, 2), round(y, 2), round(float(z(x - E0, y - N0)[0]), 2), 8, w, w, 2.75, [232, 226, 214]])
    for u, v in BORNES:
        x, y = xy(u, v); x += E0; y += N0
        if inn(x, y): out['post'].append([round(x, 2), round(y, 2), round(float(z(x - E0, y - N0)[0]), 2), .95, .25])
    return out
