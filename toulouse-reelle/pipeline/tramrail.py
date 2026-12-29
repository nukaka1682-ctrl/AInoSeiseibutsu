"""トラムのレール。OSM の線路（30〜60 cm ずれている）を、5 cm 航空写真に写った 2 本の細い黒い線（レールの溝、間かく 1.5 m）に合わせ直す。
使い方: python3 tramrail.py build [半径 m]   出力 pipeline/tramrail.json : {gauge: みぞの間かく, line: [[x, y, 橋の上か] …（まん中の線、1 m ごと）]}（ゲームの座標）
pack.py が rails(タイル) で地面に置き、clean() で地面の絵に残ったレールのかげ・光を消す"""
import os, sys, json, math, time, numpy as np, cv2, shapely
import shapely.ops
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import *
cv2.setNumThreads(1); PATH = os.path.dirname(os.path.abspath(__file__)) + '/tramrail.json'; _C = {}
DS, DU, UM = .5, .025, 2.4                                                                      # 線路に沿うきざみ、横のきざみ、横の幅

def lines(R):
    """つながった線路ごとの折れ線（分かれ目で切る）と、分かれ目の点"""
    import tramway as TW
    c = shapely.Point(573886 - E0, 6279052 - N0).buffer(R); G = [g.intersection(c) for g, t in TW.tracks() if g.intersects(c) and t.get('railway') == 'tram' and not t.get('abandoned')]
    G = [q for g in G for q in getattr(g, 'geoms', [g]) if q.geom_type == 'LineString']; U = shapely.line_merge(shapely.union_all(G)); L = [g for g in getattr(U, 'geoms', [U]) if g.length > 2.]; return L

def frame(g):
    """0.5 m ごとの点と、右から左への向き（まがりかどをならしたもの）"""
    n = max(4, int(round(g.length / DS))); s = np.linspace(0, g.length, n + 1); P = shapely.get_coordinates(shapely.line_interpolate_point(g, s)); k = 7; Q = np.r_[2 * P[:1] - P[k:0:-1], P, 2 * P[-1:] - P[-2:-k - 2:-1]] if n > k + 1 else P
    if len(Q) > len(P): Q = np.stack([np.convolve(Q[:, i], np.hanning(2 * k + 3)[1:-1] / np.hanning(2 * k + 3)[1:-1].sum(), 'valid') for i in (0, 1)], 1)
    T = np.gradient(Q, axis=0); T /= np.maximum(np.hypot(*T.T), 1e-9)[:, None]; return Q, np.c_[-T[:, 1], T[:, 0]], s

def section(P, N):
    """線路を横切る明るさ（対数）の断面 [s, u]"""
    import pack as PK
    u = np.arange(-UM, UM + 1e-6, DU); O = np.full((len(P), len(u)), np.nan, np.float32); st = 80
    for i in range(0, len(P), st):
        p, q = P[i:i + st], N[i:i + st]; X, Y = p[:, :1] + q[:, :1] * u, p[:, 1:] + q[:, 1:] * u; x0, y0 = np.floor(X.min() - 1), np.floor(Y.min() - 1); x1, y1 = np.ceil(X.max() + 1), np.ceil(Y.max() + 1); w, h = int((x1 - x0) / .05), int((y1 - y0) / .05); m = max(w, h)
        g = PK.ortho_tile(x0 + E0, y0 + N0, x0 + E0 + m * .05, y0 + N0 + m * .05, m, 'pcrs'); g = np.log(cv2.cvtColor(g, cv2.COLOR_BGR2GRAY).astype(np.float32) + 8); O[i:i + st] = cv2.remap(g, ((X - x0) / .05 - .5).astype(np.float32), (m - (Y - y0) / .05 - .5).astype(np.float32), cv2.INTER_LINEAR)
    return O, u

def groove(S):
    """細い線の強さ（黒いみぞでも、光るレールでもよい）: 両どなり（12〜25 cm はなれた所）の両方と、どれだけちがうか。線路に沿って 6 m ならす"""
    b = lambda a, w: cv2.blur(a, (w, 1)); c = b(S, 3); s = b(S, 5); k = int(.17 / DU); l, r = np.roll(s, k, 1), np.roll(s, -k, 1); D = np.maximum(np.minimum(l, r) - c, .8 * (c - np.maximum(l, r))); D = np.clip(D, -.01, .10); D[:, :k + 3] = 0; D[:, -k - 3:] = 0; return cv2.GaussianBlur(D, (1, 25), 0, sigmaY=5.)

def fit(D, u, g, lam=.10, prior=None):
    """まん中の線の横ずれ（m）。2 本の線の強さの和が大きく、曲がり方がゆっくり変わる道（かたむき 1/40 きざみの状態つき）"""
    D = D[::2]; n = len(D); f = np.arange(-1.2, 1.2 + 1e-6, DU / 2); at = lambda v: np.stack([np.interp(f + v, u, d) for d in D]); a, b = at(-g / 2), at(g / 2); A = np.minimum(a, .06) + np.minimum(b, .06) + 2.5 * np.clip(np.minimum(a, b), 0, .05) - .006 * np.abs(f)
    if prior is not None: A = A * .6 - .25 * np.minimum(np.abs(f - prior[0][:, None]), .4) * prior[1][:, None]
    K = np.arange(-5, 6); m = len(f); V = np.repeat(A[0][None], len(K), 0); B = np.zeros((n, len(K), m), np.int8); C = -lam * .1 * np.abs(K[:, None] - K[None]) ** .8
    for i in range(1, n):
        q = V[None] + C[:, :, None]; j = q.argmax(1); W = np.take_along_axis(q, j[:, None], 1)[:, 0]; B[i] = j; V = np.stack([np.r_[np.full(max(0, k), -9.), W[a_, max(0, -k):m - max(0, k)], np.full(max(0, -k), -9.)] for a_, k in enumerate(K)]) + A[i]
        if i % 50 == 0: V -= V.max()
    p = np.zeros(n, int); k, c = np.unravel_index(V.argmax(), V.shape)
    for i in range(n - 1, -1, -1):
        p[i] = c
        if i: c0 = c - K[k]; k = B[i, k, c0]; c = c0
    r = np.arange(n); t = np.arange(len(D)); up = lambda q: np.interp(np.arange(2 * n) / 2, t, q); return up(f[p]), up(a[r, p]), up(b[r, p])

def smooth(a, w, s):
    k = np.exp(-.5 * (np.arange(-12, 13) / s) ** 2); p = lambda q: np.convolve(np.pad(q, 12, 'reflect', reflect_type='odd'), k, 'valid'); q = lambda q: np.convolve(np.pad(q, 12, 'reflect'), k, 'valid'); return q(a * w) / np.maximum(q(w), 1e-6)

def one(g):
    P, N, s = frame(g)
    if len(P) < 14: return P, np.zeros(len(P)), np.zeros(len(P))
    S, u = section(P, N); D = groove(S); c, a, b = [q[:len(P)] for q in fit(D, u, _C.get('g', 1.5))]; w = np.clip(np.minimum(a, b) / .03, .03, 1.); c = smooth(c, w, 4.); return P + N * c[:, None], np.minimum(a, b), c

def job(b): return one(shapely.from_wkb(b))

def build(R):
    from multiprocessing import Pool
    L = lines(R); t = time.time(); print(len(L), '本', round(sum(g.length for g in L)), 'm', flush=True)
    G = np.arange(1.36, 1.56, .0125); e = np.zeros(len(G))                                       # 本当の間かく（まっすぐで長い線路で測る）
    for g in sorted(L, key=lambda g: -g.length)[:4]:
        P, N, s = frame(g); P, N = P[:600], N[:600]; S, u = section(P, N); D = groove(S); e += [np.minimum(*fit(D, u, q)[1:]).mean() for q in G]
    k = int(e.argmax()); print('間かくごとの強さ', dict(zip(G.round(3).tolist(), (e / 4).round(4).tolist()))); _C['g'] = float(G[k])
    with Pool(2) as p: Z = p.map(job, [shapely.to_wkb(g) for g in L], 1)
    # 分かれ目: 枝のはじを、まっすぐ続く本線の上にのせる（10 m かけて寄せる）
    ends = {}
    for i, g in enumerate(L):
        for j in (0, -1): ends.setdefault(tuple(np.round(g.coords[j], 1)), []).append((i, j))
    Q = [z[0].copy() for z in Z]; F = [z[1] for z in Z]
    for q, v in ends.items():
        if len(v) < 2: continue
        d = {(i, j): (lambda p: (p[min(8, len(p) - 1)] - p[0]) / max(1e-6, np.hypot(*(p[min(8, len(p) - 1)] - p[0]))))(Q[i] if j == 0 else Q[i][::-1]) for i, j in v}; best = min(((float(d[a] @ d[b]), a, b) for x, a in enumerate(v) for b in v[x + 1:]), key=lambda t: t[0])
        pt = lambda a: Q[a[0]][a[1]]; wt = lambda a: float(F[a[0]][:20].mean() if a[1] == 0 else F[a[0]][-20:].mean()) + 1e-3; a, b = best[1:]; J = (pt(a) * wt(a) + pt(b) * wt(b)) / (wt(a) + wt(b))
        for c in v:
            p = Q[c[0]]; n = len(p); r = np.clip(1 - np.arange(n) / 20, 0, 1); r = r if c[1] == 0 else r[::-1]; Q[c[0]] = p + (J - p[c[1]]) * (r * r * (3 - 2 * r))[:, None]
    import tramway as TW
    W = [g for g, t in TW.tracks() if t.get('bridge', 'no') != 'no']; W = shapely.union_all(W).buffer(1.3, cap_style='flat') if W else shapely.Point(1e9, 0)
    O = [[[round(float(x), 3), round(float(y), 3), int(b)] for (x, y), b in zip(e, shapely.contains(W, shapely.points(e)))] for e in (np.r_[q[:-1:2], q[-1:]] for q in Q)]; print('橋の上', sum(p[2] for l in O for p in l), 'm'); json.dump(dict(gauge=_C['g'], line=O), open(PATH + '.tmp', 'w'), separators=(',', ':')); os.replace(PATH + '.tmp', PATH)
    f = np.concatenate(F); c = np.concatenate([z[2] for z in Z]); print('間かく', _C['g'], '線がはっきり見える割合', round(float((f > .02).mean()), 3), 'ずれの大きさ（中央・9 割）', np.percentile(np.abs(c), [50, 90]).round(3), round(time.time() - t, 1), 's')

# ---------------------------------------------------------------- タイルに置く
HEAD, OUTER, INNER = .7455, .045, .095                                                         # まん中の線からレールの頭のまん中まで（軌間 1.435 m）、レールの帯の外がわ・内がわの幅

def data():
    if 'd' not in _C:
        _C['d'] = []
        for l in (json.load(open(PATH))['line'] if os.path.exists(PATH) else []):
            a = np.array(l, float)
            if len(a) < 3: continue
            T = np.gradient(a[:, :2], axis=0); T /= np.maximum(np.hypot(*T.T), 1e-9)[:, None]; _C['d'].append((a[:, :2], np.c_[-T[:, 1], T[:, 0]], a[:, 2]))
    return _C['d']

def clip(Q, lo, hi):
    """折れ線のうち、四角の中にある所。小数つきの番号の列のリスト"""
    a, d = Q[:-1], np.diff(Q, axis=0); d = np.where(np.abs(d) < 1e-12, 1e-12, d); t0, t1 = (lo - a) / d, (hi - a) / d; s, e = np.maximum(np.minimum(t0, t1).max(1), 0), np.minimum(np.maximum(t0, t1).min(1), 1); O = []
    for i in np.nonzero(e > s + 1e-9)[0]:
        if O and abs(O[-1][-1] - (i + s[i])) < 1e-6: O[-1].append(i + e[i])
        else: O.append([i + s[i], i + e[i]])
    return [np.array(o) for o in O]

def rails(O, TS, m=0.):
    """タイル（左下 O）にかかるレール: [頭のまん中の点（タイルの座標）, 内がわへの向き, 橋の上か]"""
    lo, hi = np.asarray(O, float) - m, np.asarray(O, float) + TS + m; o = []
    for P, N, b in data():
        if (P.max(0) < lo - 1).any() or (P.min(0) > hi + 1).any(): continue
        for s in (1, -1):
            Q = P + N * s * HEAD; r = np.arange(len(P))
            for k in clip(Q, lo, hi): o.append((np.stack([np.interp(k, r, Q[:, j]) for j in (0, 1)], 1) - O, np.stack([np.interp(k, r, -s * N[:, j]) for j in (0, 1)], 1), np.interp(k, r, b) > .5))
    return o

def mesh(O, TS, zg):
    """地面（橋の上では橋の床）にぴったり乗るレールの帯: 頂点 [x, y, z, たて m, よこ m, 種類 4]・三角形。よこは頭のまん中から内がわが正。zg(点, 橋の上か) = 高さ"""
    V, I, c = [], [], 0
    for q, n, b in rails(O, TS):
        if len(q) < 2: continue
        n = n / np.maximum(np.hypot(*n.T), 1e-9)[:, None]; A, B = q - n * OUTER, q + n * INNER; f = lambda p: zg(np.clip(p, .01, TS - .01), b); za, zb = f(A), f(B); d = np.r_[0, np.cumsum(np.hypot(*np.diff(q, axis=0).T))]; ok = np.isfinite(za) & np.isfinite(zb); K = np.c_[A, za, B, zb]; i = 0; use = [0]
        while i < len(q) - 1:                                                                    # まっすぐで平らな所は、まとめて 1 枚（ずれ 4 mm まで）
            j = i + 1
            while j + 1 < len(q) and j - i < 24:
                t = ((d[i:j + 2] - d[i]) / max(d[j + 1] - d[i], 1e-9))[:, None]; e = np.abs(K[i] * (1 - t) + K[j + 1] * t - K[i:j + 2])
                if not e.max() < .004: break
                j += 1
            use.append(j); i = j
        u = np.array(use); k = len(u); V.append(np.r_[np.c_[A[u], za[u] + .012, d[u], np.full(k, -OUTER), np.full(k, 4)], np.c_[B[u], zb[u] + .012, d[u], np.full(k, INNER), np.full(k, 4)]]); a = np.arange(k - 1); a = a[ok[u][:-1] & ok[u][1:]]; left = (n[0, 0] * -(q[1] - q[0])[1] + n[0, 1] * (q[1] - q[0])[0]) > 0
        T = np.r_[np.c_[a, a + 1, a + k + 1], np.c_[a, a + k + 1, a + k]]; I.append((T if left else T[:, ::-1]) + c); c += 2 * k
    if not V: return None
    V = np.concatenate(V); return np.where(np.isfinite(V), V, 0), np.concatenate(I)

def clean(g, O, TS):
    """地面の絵に残った、レールの黒い線・光・直しあとを消す: レールから 17 cm までを、すぐ外がわの路面の絵で置きかえる"""
    R = rails(O, TS, 1.); n = g.shape[0]; r = TS / n
    if not R: return g
    A = np.zeros((n, n), np.float32); D = np.full((n, n), 9., np.float32); mx, my = np.meshgrid(np.arange(n, dtype=np.float32), np.arange(n, dtype=np.float32)); yy, xx = np.mgrid[-5:6, -5:6]
    for q, w, _ in R:
        d = np.r_[0, np.cumsum(np.hypot(*np.diff(q, axis=0).T))]; u = np.arange(0, d[-1], r * .8); p = np.stack([np.interp(u, d, q[:, j]) for j in (0, 1)], 1); m = np.stack([np.interp(u, d, w[:, j]) for j in (0, 1)], 1); i, j = ((TS - p[:, 1]) / r - .5), (p[:, 0] / r - .5); a, b = np.round(i).astype(int), np.round(j).astype(int)
        for dy, dx in zip(yy.ravel(), xx.ravel()):
            e, f = a + dy, b + dx; k = (e >= 0) & (e < n) & (f >= 0) & (f < n); x, y = (f[k] - j[k]) * r, -(e[k] - i[k]) * r; v = x * m[k, 0] + y * m[k, 1]; h = np.hypot(x, y); e, f = e[k], f[k]; t = h < D[e, f] - 1e-6; e, f, v, h, mk = e[t], f[t], v[t], h[t], m[k][t]; D[e, f] = h; c = v - .02; g_ = np.sign(np.where(c == 0, 1, c)) * .32; A[e, f] = np.clip((.21 - np.abs(c)) / .05, 0, 1); mx[e, f] = f + mk[:, 0] * g_ / r; my[e, f] = e - mk[:, 1] * g_ / r
    A = cv2.GaussianBlur(A, (3, 3), .6)[..., None]; return np.clip(g * (1 - A) + cv2.remap(g, mx, my, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE) * A, 0, 255).astype(np.uint8)

if __name__ == '__main__': build(float(sys.argv[2]) if len(sys.argv) > 2 else 5200.)
