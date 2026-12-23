"""ゲーム用のタイル（125 m 四方）を書き出す。
使い方: python3 pack.py <並列> <出力フォルダ> <X,Y> [X,Y ...]     （X,Y は 250 m の升目の南西の角、L93）"""
import sys, os
for k in ('OMP_NUM_THREADS', 'OPENBLAS_NUM_THREADS'): os.environ.setdefault(k, '1')
import json, pickle, time, math, numpy as np, cv2
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import *
import facades as F, facades_run as FR, tone as T, mesh as M
import shapely, shapely.affinity, shapely.geometry as sg, mapbox_earcut as ec
from scipy.ndimage import distance_transform_edt
cv2.setNumThreads(1)
TS, SH, PAD, UVQ = 125., 2048, 6, 4                                       # タイルの大きさ、紙の大きさ、余白、UV の細かさ（1/4 px）
TOP = 2048                                                               # 地面・屋根の絵の大きさ
C100 = lambda a: np.round(np.asarray(a) * 100).astype(np.int64)

def polys(g):
    if g.is_empty: return []
    if g.geom_type == 'Polygon': return [g]
    return [p for q in getattr(g, 'geoms', []) for p in polys(q)]

def earcut(p):
    """shapely の多角形 → 頂点 (n,2), 三角形 (m,3)（反時計回り）"""
    p = sg.polygon.orient(p); R = [np.array(r.coords)[:-1] for r in [p.exterior] + list(p.interiors)]; V = np.concatenate(R); e = np.cumsum([len(r) for r in R]).astype(np.uint32); t = ec.triangulate_float64(V.copy(), e).reshape(-1, 3).astype(int)
    if len(t): a, b, c = V[t[:, 0]], V[t[:, 1]], V[t[:, 2]]; k = (b[:, 0] - a[:, 0]) * (c[:, 1] - a[:, 1]) - (b[:, 1] - a[:, 1]) * (c[:, 0] - a[:, 0]) < 0; t[k] = t[k][:, ::-1]
    return V, t

class Geo:
    """頂点（整数の列）と三角形をためる"""
    def __init__(s): s.V = []; s.I = []; s.n = 0
    def add(s, V, I):
        if len(I): s.V.append(np.asarray(V)); s.I.append(np.asarray(I) + s.n); s.n += len(V)
    def out(s, cols):
        """cols: 列の区切り {'p': 3, 'u': 2 ...}。差分にした整数の列"""
        if not s.V: return None
        V, inv = M.weld(np.concatenate(s.V)); I = inv[np.concatenate(s.I)]; k = (I[:, 0] != I[:, 1]) & (I[:, 1] != I[:, 2]) & (I[:, 0] != I[:, 2]); I = I[k]; V, inv = weld_order(V, I); r = {}; j = 0
        for c, n in cols.items(): r[c] = M.delta(V[:, j:j + n]); j += n
        r['i'] = hwm(inv.ravel()); return r

def weld_order(V, I):
    u, i = np.unique(I.ravel(), return_index=True); o = u[np.argsort(i)]; m = np.zeros(len(V), int); m[o] = np.arange(len(o)); return V[o], m[I]

def hwm(i):
    """番号を「これまでの最大 + 1 との差」にする（小さい数になる）"""
    i = np.asarray(i); h = np.r_[0, np.maximum.accumulate(i)[:-1] + 1]; return (h - i).tolist()

# ---------------------------------------------------------------- 壁
def master(r, W=None):
    """壁の絵を 8 px/m で 1 枚につなぐ（色の計算用）"""
    w = max(2, int(r['len'] * T.DT)); I = []; K = []
    for b in r['b']:
        h = max(2, int(round((b['zt'] - b['zb']) * T.DT))); b['a'] = cv2.imdecode(np.frombuffer(b['im'], np.uint8), 1); I.append(cv2.resize(b['a'], (w, h), interpolation=cv2.INTER_AREA)); K.append(cv2.resize(cv2.imdecode(np.frombuffer(b['cov'], np.uint8), 0), (w, h), interpolation=cv2.INTER_AREA) / 255.)
    return np.vstack(I), np.vstack(K), (I[-1].shape[0] if len(I) > 1 else 0)

def toned(r, target=math.log(160)):
    """光をならした帯の絵のリスト"""
    a, ok, hl = master(r); G, mr, ch = T.wall_gain(a, ok, hl, target=target, keep=.45, cc=.30); y = 0; o = []
    for b in r['b']:
        im = b.pop('a').astype(np.float32); h = max(2, int(round((b['zt'] - b['zb']) * T.DT))); g = cv2.resize(G[y:y + h], (im.shape[1], im.shape[0]), interpolation=cv2.INTER_LINEAR); y += h; o.append(np.clip(T.soft_clip((im + 6) * np.exp(g) - 6), 0, 255).astype(np.uint8))
    return o

def eave_width(w, bld, bx, by, res=.25):
    """軒の出: 壁の外側に、屋根と同じ高さの点があるかを点群の格子で測る"""
    return 0.

def cell_walls(X, Y, dens=(48., 28.)):
    """250 m の升目の壁 → タイルごとの (紙のリスト, 形)"""
    B, W, C = FR.charts_of(X, Y); R = pickle.load(open(f'{FR.FD}/{X}_{Y}.pkl', 'rb')); tiles = {}
    for i, c in enumerate(C):
        m, _ = F.chart_points(c, np.array([c['len'] / 2]), np.array([0.])); t = (int(m[0, 0] // TS), int(m[0, 1] // TS)); r = R.get(i); r = r if r and 'b' in r and r['miss'] < .5 and r['q'] > .12 else None; tiles.setdefault(t, []).append((i, c, r))
    nr = {}
    for i, w in enumerate(W):                                               # 外周の輪に乗らない壁（段差など）
        if w['own'] and not w['vis'].is_empty and w['vis'].area > .02 and w.get('ring', -1) < 0: q = w['q'][0][:, :2].mean(0); nr.setdefault((int(q[0] // TS), int(q[1] // TS)), []).append(w)
    out = {}
    for t in set(tiles) | set(nr):
        O = np.array([t[0] * TS, t[1] * TS]); P = []; gen = Geo()
        for i, c, r in tiles.get(t, []):
            if r is None:
                for wi in c['walls']: generic(gen, W[wi], O, B, c['base'])
                continue
            ims = toned(r)
            for b, im in zip(r['b'], ims):
                D = min(b['D'], dens[0] if b['D'] > 40 else dens[1]); wpx, hpx = int(round(c['len'] * D)), max(4, int(round((b['zt'] - b['zb']) * D))); mx = SH - 2 * PAD; k = max(1, math.ceil(wpx / mx)); e = np.linspace(0, c['len'], k + 1)
                if D < b['D']: im = cv2.resize(im, (max(4, wpx), hpx), interpolation=cv2.INTER_AREA)
                f = im.shape[1] / c['len']; vf = im.shape[0] / (b['zt'] - b['zb'])
                for s0, s1 in zip(e[:-1], e[1:]):
                    x0, x1 = int(round(s0 * f)), int(round(s1 * f)); x1 = max(x1, x0 + 2); P.append(dict(c=c, im=im[:min(im.shape[0], mx), x0:x1], s=(s0 if s0 > 0 else -9, s1 if s1 < c['len'] - 1e-6 else 1e4), z=(b['zb'] if b is not r['b'][-1] else -1e4, b['zt'] if b is not r['b'][0] else 1e4), o=(x0 / f, b['zt']), f=(f, vf)))
        pos, n = M.pack_rects([(p['im'].shape[1], p['im'].shape[0]) for p in P], SH, PAD) if P else ([], 0); sheets = [np.full((SH, SH, 3), 128, np.uint8) for _ in range(n)]; geo = [Geo() for _ in range(n)]
        for p, (sh, px, py) in zip(P, pos):
            im = p['im']; h, w = im.shape[:2]; sheets[sh][py - PAD:py + h + PAD, px - PAD:px + w + PAD] = cv2.copyMakeBorder(im, PAD, PAD, PAD, PAD, cv2.BORDER_REPLICATE); bx = sg.box(p['s'][0], p['z'][0], p['s'][1], p['z'][1])
            for wi in p['c']['walls']:
                wl = W[wi]; g = shapely.affinity.translate(wl['vis'], wl['so'] - float(wl['a'] @ wl['d']), 0).intersection(bx)
                for q in polys(g):
                    if q.area < .01: continue
                    V, I = earcut(q.simplify(.01)); xy = wl['a'] + wl['d'] * (V[:, :1] - wl['so']) - O; u = np.clip((V[:, 0] - p['o'][0]) * p['f'][0], 0, w); v = np.clip((p['o'][1] - V[:, 1]) * p['f'][1], 0, h)
                    geo[sh].add(np.c_[C100(xy), C100(V[:, 1:]), np.round((px + u) * UVQ).astype(int), np.round((py + v) * UVQ).astype(int)], I)
        for w in nr.get(t, []): generic(gen, w, O, B, False)
        out[t] = dict(sheets=sheets, w=[g.out(dict(p=3, u=2)) for g in geo], g=gen.out(dict(p=3, u=2, k=1)))
    return out, B, W, C

def generic(gen, w, O, B, base):
    """写真のない壁: 位置 + (横 m, 高さ m) + 種類"""
    b = B[w['b']]; zg = b['rec']['zg']; k = (int(abs(hash((round(float(b['poly'].centroid.x)), round(float(b['poly'].centroid.y)))))) % 97)
    for q in polys(w['vis']):
        if q.area < .02: continue
        V, I = earcut(q.simplify(.01)); xy = np.outer(V[:, 0], w['d']) + w['n'] * float(w['q'][0][:, :2].mean(0) @ w['n']) - O; gen.add(np.c_[C100(xy), C100(V[:, 1:]), C100(V[:, :1] - w['sz'].bounds[0]), C100(V[:, 1:] - zg), np.full(len(V), k)], I)

# ---------------------------------------------------------------- 屋根・軒
def roofs(t, B, W):
    O = np.array([t[0] * TS, t[1] * TS]); bx = sg.box(O[0], O[1], O[0] + TS, O[1] + TS); g = Geo()
    for b in B:
        a = b['poly'].bounds
        if a[0] > O[0] + TS or a[2] < O[0] or a[1] > O[1] + TS or a[3] < O[1]: continue
        for q, n, ar in b['roofs']:
            if n[2] < .06: continue
            p = sg.Polygon(q[0][:, :2], [h[:, :2] for h in q[1:]]); p = p if p.is_valid else p.buffer(0); p = p.intersection(bx); d = float(q[0].mean(0) @ n)
            for r in polys(p):
                if r.area < .01: continue
                V, I = earcut(r); z = (d - V @ n[:2]) / n[2]; g.add(np.c_[C100(V - O), C100(z)], I)
    return g.out(dict(p=3))

# ---------------------------------------------------------------- 地形
def terrain(t, foot):
    x0, y0 = t[0] * TS + E0, t[1] * TS + N0; m = 8; g = ras_window('gnd', x0 - m, y0 - m, x0 + TS + m, y0 + TS + m); bad = np.isnan(g); g = F.fill_nan(g).astype(np.float32); g = cv2.medianBlur(g, 5); fb = cv2.resize(foot.astype(np.float32), (g.shape[1], g.shape[0]), interpolation=cv2.INTER_AREA) if foot is not None else np.zeros_like(g)
    s = cv2.GaussianBlur(g, (0, 0), 1.2); e = np.abs(cv2.GaussianBlur(g, (0, 0), 2) - g) > .35; s = np.where(e, g, s); in_b = (fb > .95); wt = (~in_b).astype(np.float32); lo = cv2.GaussianBlur(s * wt, (0, 0), 6) / np.maximum(cv2.GaussianBlur(wt, (0, 0), 6), 1e-3); s = np.where(cv2.erode(in_b.astype(np.uint8), np.ones((5, 5), np.uint8)) > 0, lo - .25, s)
    n = 257; k = np.arange(n) / (n - 1) * TS; X, Y = np.meshgrid(k, k); z = cv2.remap(s.astype(np.float32), ((X + m) / .5 - .5).astype(np.float32), ((TS + m - Y) / .5 - .5).astype(np.float32), cv2.INTER_LINEAR) - H0
    P, I = M.rtin(z, .035); V = np.c_[P * TS / (n - 1), z[P[:, 1], P[:, 0]]]; G = Geo(); G.add(C100(V), I)
    # 縁のスカート（隣とのすき間を隠す）
    for ax, v in ((0, 0), (0, n - 1), (1, 0), (1, n - 1)):
        e = np.nonzero(P[:, ax] == v)[0]; e = e[np.argsort(P[e, 1 - ax])]; a = V[e]; lo = a - [0, 0, .6]; k = len(e); I2 = np.array([[j, j + 1, k + j] for j in range(k - 1)] + [[j + 1, k + j + 1, k + j] for j in range(k - 1)]); G.add(C100(np.r_[a, lo]), I2 if (ax == 1) == (v == 0) else I2[:, ::-1])
    return G.out(dict(p=3)), z

# ---------------------------------------------------------------- 地面と屋根の絵
def foot_mask(x0, y0, x1, y1, res, B, grow=0.):
    """建物の外形の塗りつぶし（行 0 = 北）"""
    H, Wd = int(round((y1 - y0) / res)), int(round((x1 - x0) / res)); m = np.zeros((H, Wd), np.uint8)
    for b in B:
        p = b['poly'] if not grow else b['poly'].buffer(grow)
        for q in polys(p):
            f = lambda r: np.round(np.c_[(np.array(r.coords)[:, 0] + E0 - x0) / res, (y1 - np.array(r.coords)[:, 1] - N0) / res] * 16).astype(np.int32)
            cv2.fillPoly(m, [f(q.exterior)] + [f(r) for r in q.interiors], 1, shift=4)
    return m

def ortho_tile(x0, y0, x1, y1, n, kind='pcrs'):
    """航空写真を任意の範囲で切り出す（250 m の升目から）"""
    import fetch_ortho as FO
    res = FO.LAY[kind][1]; H, Wd = int(round((y1 - y0) / res)), int(round((x1 - x0) / res)); A = np.zeros((H, Wd, 3), np.uint8)
    for X in range(int(x0 // 250) * 250, int(math.ceil(x1 / 250)) * 250, 250):
        for Y in range(int(y0 // 250) * 250, int(math.ceil(y1 / 250)) * 250, 250):
            f = FO.path(kind, X, Y)
            if not os.path.exists(f): continue
            a = cv2.imread(f); k = a.shape[0]; ax, ay = int(round((X - x0) / res)), int(round((y1 - Y - 250) / res)); sx0, sx1, sy0, sy1 = max(0, -ax), min(k, Wd - ax), max(0, -ay), min(k, H - ay)
            if sx0 < sx1 and sy0 < sy1: A[sy0 + ay:sy1 + ay, sx0 + ax:sx1 + ax] = a[sy0:sy1, sx0:sx1]
    return cv2.resize(A, (n, n), interpolation=cv2.INTER_AREA) if n else A

def top_tex(t, B):
    x0, y0 = t[0] * TS + E0, t[1] * TS + N0; m = 16; k = int(TOP * (TS + 2 * m) / TS); a = ortho_tile(x0 - m, y0 - m, x0 + TS + m, y0 + TS + m, k); f = foot_mask(x0 - m, y0 - m, x0 + TS + m, y0 + TS + m, (TS + 2 * m) / k, B)
    if a.max() == 0: return np.full((TOP, TOP, 3), 120, np.uint8)
    a = flat_top(a, f); c = int(round(m * TOP / TS)); return a[c:c + TOP, c:c + TOP]

def flat_top(a, f):
    """航空写真の影と日なたの差を縮める（屋根と地面を別々に）"""
    s = 4; lo = cv2.resize(a, None, fx=1 / s, fy=1 / s, interpolation=cv2.INTER_AREA); fl = cv2.resize(f.astype(np.float32), (lo.shape[1], lo.shape[0]), interpolation=cv2.INTER_AREA) > .5; L = np.log(lo.astype(np.float32) + 6); G = np.zeros_like(L)
    for m, c, k, tg in ((fl, .55, 21, math.log(118)), (~fl, .30, 31, math.log(128))):
        if m.sum() < 50: continue
        i = distance_transform_edt(~m, return_distances=False, return_indices=True); q = L[tuple(i)]; Y = q.mean(-1); MM = np.stack([T.big_median(q[..., j], k) for j in range(3)], -1); MM = np.stack([T.guided(Y, MM[..., j], 3, .01) for j in range(3)], -1); MY = MM.mean(-1); mr = np.median(MY[m]); ch = np.median((MM - MY[..., None])[m], 0); g = (tg - mr) * .8 - (1 - c) * (MY - mr); g = g[..., None] - .5 * ((MM - MY[..., None]) - ch); G[m] = g[m]
    G = cv2.resize(np.clip(G, -1.2, 1.6), (a.shape[1], a.shape[0]), interpolation=cv2.INTER_LINEAR); return np.clip(T.soft_clip((a.astype(np.float32) + 6) * np.exp(G) - 6), 0, 255).astype(np.uint8)

# ---------------------------------------------------------------- 書き出し
def write_cell(a):
    X, Y, out, q = a; t0 = time.time(); os.makedirs(out, exist_ok=True); tl, B, W, C = cell_walls(X, Y); st = []
    for i in range(int((X - E0) // TS), int((X - E0) // TS) + 2):
        for j in range(int((Y - N0) // TS), int((Y - N0) // TS) + 2):
            t = (i, j); d = tl.get(t, dict(sheets=[], w=[], g=None)); x0, y0 = i * TS + E0, j * TS + N0; ft = foot_mask(x0 - 8, y0 - 8, x0 + TS + 8, y0 + TS + 8, .5, B); ter, z = terrain(t, ft); J = dict(v=1, o=[i * TS, j * TS], sh=len(d['sheets']), w=d['w'], g=d['g'], r=roofs(t, B, W), t=ter); n = f'{out}/{i}_{j}'; sz = 0
            for k, s in enumerate(d['sheets']):
                cv2.imwrite(f'{n}_w{k}.webp', s, [cv2.IMWRITE_WEBP_QUALITY, q]); sz += os.path.getsize(f'{n}_w{k}.webp')
            tp = top_tex(t, B); cv2.imwrite(f'{n}_t.webp', tp, [cv2.IMWRITE_WEBP_QUALITY, q]); s2 = os.path.getsize(f'{n}_t.webp')
            lo = [cv2.resize(s, (512, 512), interpolation=cv2.INTER_AREA) for s in d['sheets']] + [cv2.resize(tp, (512, 512), interpolation=cv2.INTER_AREA)]; cv2.imwrite(f'{n}_l.webp', np.hstack(lo), [cv2.IMWRITE_WEBP_QUALITY, q]); s3 = os.path.getsize(f'{n}_l.webp'); json.dump(J, open(n + '.json', 'w'), separators=(',', ':')); import gzip; s4 = len(gzip.compress(open(n + '.json', 'rb').read(), 6)); st.append((t, len(d['sheets']), sz, s2, s3, s4))
    print(X, Y, round(time.time() - t0, 1), 's', [(a, b, *[round(v / 1e3) for v in r]) for a, b, *r in st], flush=True); return st

if __name__ == '__main__':
    from multiprocessing import Pool
    L = [(*map(int, a.split(',')), sys.argv[2], 60) for a in sys.argv[3:]]
    with Pool(min(int(sys.argv[1]), len(L))) as p: p.map(write_cell, L, chunksize=1)
