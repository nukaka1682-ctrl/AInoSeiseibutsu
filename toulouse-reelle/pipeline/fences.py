"""敷地の塀・柵を、点群（建物でも木でもない点）と、地籍の境目・OSM の塀の線から作る。
線のまわり ±1.6 m で点が細く並ぶ所を探し、高さは点から、いまもあるかは 360° 写真で確かめる（votes.py）。
使い方: python3 fences.py <並列> <X,Y> [X,Y ...]
出力 $OUT/fen/X_Y.pkl : dict(L=[dict(P, t, zu, zl, kind)], rec=[建物と同じ形の記録])  左 = 敷地の内側、右 = 道の側"""
import sys, os
for k in ('OMP_NUM_THREADS', 'OPENBLAS_NUM_THREADS'): os.environ.setdefault(k, '1')
import json, time, math, pickle, numpy as np, cv2, shapely, shapely.wkb, shapely.geometry as sg, shapely.affinity, shapely.ops
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import *
cv2.setNumThreads(1); FD = OUT + '/fen'; O = np.array([E0, N0], float); _D = {}; LOW = False                  # LOW: 測量の点から見つけた低い塀（murets.py）を調べるとき

def tree(name, fn):
    """L93 の形の一覧と索引（1 度だけ読み込む）"""
    if name not in _D:
        p = f'{OUT}/geo_{name}.pkl'
        if not os.path.exists(p): G, A = fn(); pickle.dump(([shapely.wkb.dumps(g) for g in G], A), open(p + '.tmp', 'wb')); os.replace(p + '.tmp', p)
        G, A = pickle.load(open(p, 'rb')); G = [shapely.wkb.loads(g) for g in G]; _D[name] = (shapely.STRtree(G), G, A)
    return _D[name]
def feats(f): J = json.load(open(f'{RAW}/vec/{f}.json')); return J['features'] if isinstance(J, dict) and 'features' in J else J['elements'] if isinstance(J, dict) else J
def parcels():
    def rd():
        G = []
        for f in feats('CADASTRALPARCELS.PARCELLAIRE_EXPRESS_parcelle'):
            g = shapely.geometry.shape(f['geometry']); c = g.bounds; g = shapely.ops.transform(lambda x, y, z=None: to_l93(np.asarray(x), np.asarray(y)), g) if abs(c[0]) < 90 else g; g = g if g.is_valid else g.buffer(0)
            G += [q for q in (g.geoms if hasattr(g, 'geoms') else [g]) if q.geom_type == 'Polygon' and q.area > 1]
        return G, None
    return tree('parcel', rd)
def barriers():
    def rd():
        G = []; A = []
        for e in feats('osm_ways') + feats('osm_areas'):
            t = e.get('tags') or {}; b = t.get('barrier')
            if b not in ('wall', 'fence', 'city_wall', 'retaining_wall', 'gate') or not e.get('geometry'): continue
            c = np.array([[p['lon'], p['lat']] for p in e['geometry'] if p]); 
            if len(c) < 2: continue
            G.append(sg.LineString(np.c_[to_l93(c[:, 0], c[:, 1])])); A.append((b, t.get('height'), t.get('fence_type')))
        return G, A
    return tree('barrier', rd)

def points(X, Y, m):
    """建物・木・地面でない点（1 未分類、64 地上の動かない物、67 その他の構造物）と、建物（6）"""
    from laspy import CopcReader, Bounds
    P = []; x0, y0, x1, y1 = X - m, Y - m, X + 250 + m, Y + 250 + m
    for kx in range(int(x0 // 1000), int(x1 // 1000) + 1):
        for ky in range(int(y0 // 1000), int(y1 // 1000) + 1):
            f = lidar_path(kx * 1000 + 1, ky * 1000 + 1)
            if not os.path.exists(f): continue
            a, b = np.maximum([x0, y0], [kx * 1000, ky * 1000]), np.minimum([x1, y1], [kx * 1000 + 1000, ky * 1000 + 1000]); q = CopcReader.open(f).query(Bounds(mins=a.astype(float), maxs=b.astype(float))); k = np.asarray(q.classification); s = np.isin(k, (1, 6, 64, 67)); P.append(np.c_[np.asarray(q.x)[s], np.asarray(q.y)[s], np.asarray(q.z)[s], k[s]])
    return np.concatenate(P) if P else np.zeros((0, 4))

DS, DD, RW = .5, .1, 1.6
def trace(V, P, h, idx):
    """折れ線 V に沿って、点の細い並びを探す。戻り値: 0.5 m ごとの (位置, ずれ, 高さ, 点の数, すいた度合い)"""
    n = int(round(2 * RW / DD)); out = []; L = np.r_[0, np.cumsum(np.hypot(*np.diff(V, axis=0).T))]
    for i in range(len(V) - 1):
        a, b = V[i], V[i + 1]; l = L[i + 1] - L[i]
        if l < .3: continue
        e = (b - a) / l; nn = np.array([-e[1], e[0]]); k = idx(np.minimum(a, b) - RW - .2, np.maximum(a, b) + RW + .2); d = P[k, :2] - a; s, t = d @ e, d @ nn; q = (s > -.6) & (s < l + .6) & (np.abs(t) < RW); k, s, t = k[q], s[q], t[q]; ns = max(1, int(round(l / DS))); u = l / ns
        M = np.zeros((ns + 2, n), np.float32); np.add.at(M, (np.clip((s / u).astype(int) + 1 if len(s) else np.zeros(0, int), 0, ns + 1), np.clip(((t + RW) / DD).astype(int), 0, n - 1)), 1); C = cv2.blur(M, (3, 3), borderType=cv2.BORDER_REPLICATE)[1:-1] * 9 if ns > 0 else M[1:-1]
        # ずれをなめらかにたどる（動的計画法）
        c = np.minimum(C, 12.) - .16 * np.abs((np.arange(n) + .5) * DD - RW); B = np.zeros((ns, n), int); S = c[0].copy()
        for j in range(1, ns):
            Q = np.stack([np.r_[np.full(r, -1e9), S[:n - r]] if r > 0 else np.r_[S[-r:], np.full(-r, -1e9)] if r < 0 else S for r in (-1, 0, 1)]) - np.array([[.9], [0], [.9]]); w = Q.argmax(0); B[j] = np.clip(np.arange(n) - (w - 1), 0, n - 1); S = Q.max(0) + c[j]
        o = np.zeros(ns, int); o[-1] = S.argmax()
        for j in range(ns - 1, 0, -1): o[j - 1] = B[j, o[j]]
        for j in range(ns):
            q = np.abs(s - (j + .5) * u) < .8; ok = q & (np.abs(t - ((o[j] + .5) * DD - RW)) < .22); f = ok.sum(); w_ = np.abs(t - ((o[j] + .5) * DD - RW)); r = (q & (w_ > .3) & (w_ < .95)).sum()       # r: すぐ両わきの点（車や植え込みなら多い）
            out.append((L[i] + (j + .5) * u, *(a + e * (j + .5) * u + nn * ((o[j] + .5) * DD - RW)), float(np.percentile(P[k[ok], 2], 92)) if f >= 3 else np.nan, f, r, float(np.percentile(h[k[ok]], 92)) if f >= 3 else 0, i, (o[j] + .5) * DD - RW))
    return np.array(out).reshape(-1, 9)

def cands(X, Y, ft):
    """塀のありそうな線: OSM の塀・柵、つながった敷地の外の境目（建物の所を除く）。敷地は左、道は右"""
    import props as PR
    bx = sg.box(X, Y, X + 250, Y + 250); T, G, _ = parcels(); U = shapely.union_all([G[i].buffer(.08, join_style='mitre') for i in T.query(bx.buffer(20))]); C = []
    for p in (U.geoms if hasattr(U, 'geoms') else [U]):
        if p.is_empty: continue
        p = sg.polygon.orient(p); C += [('par', r) for r in [p.exterior] + list(p.interiors)]
    T, G, A = barriers(); RD = PR.roads(); RD = RD[(np.abs(RD[:, 0] - X - 125) < 220) & (np.abs(RD[:, 1] - Y - 125) < 220)]; from scipy.spatial import cKDTree; RT = cKDTree(RD[:, :2]) if len(RD) else None
    C = [('osm', G[i], A[i][0]) for i in T.query(bx) if A[i][0] != 'gate'] + C; done = []; R = []
    for c in C:
        l = c[1].intersection(bx).difference(ft)
        if done: l = l.difference(shapely.union_all(done))
        l = shapely.ops.linemerge(l) if l.geom_type == 'MultiLineString' else l; new = []
        for s in (l.geoms if hasattr(l, 'geoms') else [l]):
            if s.geom_type != 'LineString' or s.length < 1.6: continue
            V = np.array(s.simplify(.15).coords)[:, :2]
            if c[0] == 'osm' and RT is not None:                                             # 道が右に来る向きにそろえる
                j = s.interpolate(.5, normalized=True); q = RD[RT.query((j.x, j.y))[1], :2]; k = min(range(len(V) - 1), key=lambda k: np.hypot(*(V[k] + V[k + 1]) / 2 - (j.x, j.y))); e = V[k + 1] - V[k]; d = q - V[k]
                if e[0] * d[1] - e[1] * d[0] > 0: V = V[::-1]
            R.append((c[0], c[2] if len(c) > 2 else None, V)); new.append(s.buffer(1.1)) if c[0] == 'osm' else None
        done += new
    return R

HS = np.arange(20) * .15 + .15                                                                # 高さの候補 .15 〜 3.0 m
def feat(V, S, A, B, z0, z1, q):
    """線の一区間 A → B の手がかり。q = trace の行"""
    L = float(np.hypot(*(B - A))); f = dict(L=L); ok = (q[:, 4] >= 3) & (q[:, 5] < .9 * q[:, 4]) & (q[:, 6] > (.25 if LOW else .6)) if len(q) else np.zeros(0, bool); f['lf'] = float(ok.mean()) if len(q) else 0.
    if ok.any(): f['lh'] = float(np.nanpercentile(q[ok, 6], 70)); f['lo'] = float(np.median(q[ok, 8]))
    f['st'] = S.piece(A, B, z0, z1) if S.on and L > .9 else None
    n = max(3, int(round(L / .3))); t = (np.arange(n) + .5) / n; p = A + (B - A) * t[:, None]; zg = z0 + (z1 - z0) * t; P = np.concatenate([np.c_[p, zg + h] for h in HS]); lb = V.labels(P, rmax=20., rmin=2., kmax=8, side=(A, B)); f['n'] = len(lb)
    if len(lb):
        a = np.stack([v[2] for v in lb]).reshape(len(lb), len(HS), n); u = (a < 11); w = u.mean((1, 2)); k = lambda *c: np.where(u.sum((0, 2)) > 0, (np.isin(a, c) & u).sum((0, 2)) / np.maximum(u.sum((0, 2)), 1), np.nan); f['g'] = k(0, 1, 9); f['w'] = k(3); f['f'] = k(4); f['b'] = k(2); f['v'] = k(8); f['s'] = k(10); f['o'] = float(u.mean()); f['days'] = len({v[0] for v in lb})
    return f

def railtop(f):
    """低い壁の上の、すき間の多い柵の上端（m）。点群には下の壁しか写らないが、写真の領域では、壁の上に「柵」の帯があって、その上で終わる。なければ 0"""
    if not f['n']: return 0.
    F_, S_ = np.nan_to_num(f['f']), np.nan_to_num(f['w']); k0 = int(round(f['lh'] / .15)); e = np.convolve(np.r_[F_[0], F_, F_[-1]], (.25, .5, .25), 'valid'); g = np.convolve(np.r_[S_[0], S_, S_[-1]], (.25, .5, .25), 'valid')
    if not .3 < f['lh'] < 1.7 or k0 >= len(HS) - 2: return 0.
    k = max(0, k0 - 1); k = k if e[k] > .18 else k + 1; k = k if e[k] > .18 else k + 1; t = k                    # 壁の上の端のすぐ上から始まる
    while t < len(HS) and e[t] > .18 and e[t] + .8 * g[t] > .35: t += 1
    return (t * .15) if t - k0 >= 2 and t * .15 < 2.6 and e[k:t].mean() > .27 else 0.

def unary(f):
    """高さの候補 HS ごとの点数。領域（塀・柵 → 空・木）、視差、横の線、点群"""
    U = np.zeros(len(HS)); W = 0.
    if f['n']:
        a = np.nan_to_num(f['w'] + f['f'] + .35 * f['b'] - f['s'] - .8 * f['v'] - f['g'] * .3); e = np.nan_to_num(f['w'] + f['f']); lo = np.r_[0, np.maximum.accumulate(np.convolve(np.r_[e[0], e, e[-1]], (1 / 3,) * 3, 'valid'))[:-1]]; a = np.where((lo > .5) & (e < .3) & (np.nan_to_num(f['b']) > .55), -.6, a); c = np.cumsum(a - 0.02)       # 塀・柵の上に建物が見えてきたら、そこが上の端; w = min(1, f['n'] / 3) * min(1, f['o'] * 1.4); U += .30 * w * c; W += w
    t = f['st']
    if t:
        a = np.interp(HS, (np.arange(NB) + .5) * BH, np.clip(t['p'] - np.maximum(t['q'], .22), -.3, .3)); U += .45 * np.cumsum(a); g = np.interp(np.arange(len(HS) * 4) * .0375 + .15, np.arange(len(t['g'])) / DP, t['g']); g = np.array([g[max(0, 4 * i - 2):4 * i + 3].max() for i in range(len(HS))]); U += .55 * np.minimum(g / max(.12, np.percentile(g, 97)), 1) * min(1, g.max() / .06)
    if f['lf'] > .25: h1 = railtop(f); U += -np.minimum(np.maximum(np.maximum(f['lh'] - HS, HS - max(h1, f['lh'])), 0) * 2.2, 1.6) * min(1, f['lf'] * 1.5) - .25 * (h1 > 0) * (HS < h1 - .2)
    U -= .10 * np.abs(HS - 1.5); return U

def judge(f):
    """塀・柵・門があるか。戻り値 (点数, 種類)。点数 > 0 = ある"""
    e = -1.; v = 0.; wf = 0.; b = 0.
    if f['n']:
        k = (HS > .3) & (HS < .95); e = 1 - np.nanmean(f['g'][k]); v = np.nanmean(f['v'][k]); wf = np.nanmean((f['w'] + f['f'])[k]); b = np.nanmean(f['b'][k])
    t = f['st']; p = (np.nanmean(t['p'][1:4]) - max(np.nanmean(t['q'][1:4]), .15)) if t else 0.; f['e'], f['V'], f['wf'], f['Bl'], f['P'] = [round(float(x), 2) for x in (e, v, wf, b, p)]
    if not f['n']: return (f['lf'] - .55 if f.get('lh', 9) < 3.4 else -1), 0
    s = 1.6 * (e - .66) + 1.1 * (wf - .25) + 1.0 * p + .7 * (f['lf'] - .25) + .25 * b - .9 * max(0, v - .45) * (1 if f['lf'] < .4 else .3)
    if not np.isfinite(s): return (0. if f['lf'] < .3 or f['lh'] > 3.3 else f['lf'] - .3), 0
    if s < -.12 and e > .85 and v > .45 and p > -.12: s = -.12                                    # 緑におおわれた塀かもしれない: 両わきが塀なら、つなげる
    return float(s), 2 if np.nansum(f['f'][1:10]) > np.nansum((f['w'] + .5 * f['b'])[1:10]) else 1

OF = np.r_[np.arange(-.9, .91, .15), 1.4, 2.0, 2.8, 4.0, 6.0, 9.0]; NN = 13; BH = .25; NB = 12; DP = 16.          # 奥行きの候補（+ = 敷地の内側へ。後ろの 6 つは背景）、帯の高さ、帯の数、px/m
class Stereo:
    """撮影車の写真どうしの視差で、線の上に立つ面（塀・柵・生け垣）があるか、どこまで高いかを測る"""
    def __init__(s, X, Y, V):
        import facades as F
        s.V = V; s.img = F.Images(nsd=70); s.on = V.on and (V.kind == 'X').any(); s.k = np.nonzero(V.kind == 'X')[0] if V.on else []; s.g = {}
        if s.on: from scipy.spatial import cKDTree; s.t = cKDTree(V.C[s.k, :2])
    def gray(s, i):
        """明るさの細かい模様（対数、周りの平均を引く）と、使える所"""
        if i not in s.g:
            P = s.img.get(s.V.id[i], 'sd'); a = None
            if P is not None: L = np.log(cv2.cvtColor(P[0], cv2.COLOR_BGR2GRAY).astype(np.float32) + 8); L -= cv2.blur(L, (61, 61)); q = s.V.seg(i); a = (L, ((q < 11) & (q != 10)).astype(np.float32))
            if len(s.g) > 60: s.g.pop(next(iter(s.g)))
            s.g[i] = a
        return s.g[i]
    def piece(s, A, B, z0, z1):
        """A → B（原点からの m、右が道）の区間。z0, z1 = 両端の足元の高さ。戻り値 (ずれ, 高さ, 確かさ) か None"""
        L = float(np.hypot(*(B - A))); e = (B - A) / L; n = np.array([e[1], -e[0]]); m = (A + B) / 2; c = s.k[s.t.query_ball_point(m, 17.)]
        if len(c) < 2: return None
        C = s.V.C[c]; d = (C[:, :2] - m) @ n; a = (C[:, :2] - m) @ e; q = (d > 2.0) & (np.abs(a) < 1.35 * d + L * .3); c, d, a = c[q], d[q], a[q]
        if len(c) < 2: return None
        o = np.argsort(np.hypot(d, a * .8))[:7]; c, a, d = c[o], a[o], d[o]; v = ~s.V.scene.blocked(s.V.C[c], np.repeat(np.r_[m + n * .3, (z0 + z1) / 2 + 1.2][None], len(c), 0), eps=.5); c, a, d = c[v], a[v], d[v]
        if len(c) < 2: return None
        w = int(round(L * DP)); hh = int(round(NB * BH * DP)); u = (np.arange(w) + .5) / DP; h = (np.arange(hh) + .5) / DP; uu, hv = np.meshgrid(u, h); zg = z0 + (z1 - z0) * uu / L; I = []
        for i in c:
            G = s.gray(i)
            if G is None: continue
            R, Ci = s.V.R[i], s.V.C[i]; W = G[0].shape[1]; P = np.stack([A[0] + e[0] * uu, A[1] + e[1] * uu, zg + hv], -1)[None] - np.r_[n, 0][None, None, None] * OF[:, None, None, None] - Ci; q = P @ R; l = np.linalg.norm(q, axis=-1); x = (np.arctan2(q[..., 0], q[..., 1]) / (2 * np.pi) + .5) * W - .5; y = (.5 - np.arcsin(q[..., 2] / l) / np.pi) * W / 2 - .5; sh = x.shape; x = x.reshape(-1, w).astype(np.float32); y = y.reshape(-1, w).astype(np.float32); I.append((cv2.remap(G[0], x, y, cv2.INTER_LINEAR, borderMode=cv2.BORDER_WRAP).reshape(sh), cv2.remap(G[1], x, y, cv2.INTER_NEAREST, borderMode=cv2.BORDER_WRAP).reshape(sh)))
        nb = max(1, int(round(L / 1.6))); xs = np.linspace(0, w, nb + 1).astype(int); r = int(BH * DP); T = []; full = r * (xs[1] - xs[0]); f = lambda a: np.add.reduceat(np.add.reduceat(a, np.arange(0, hh - r // 2, r)[:NB], axis=1), xs[:-1], axis=2)
        for i in range(len(I)):
            for j in range(i + 1, len(I)):
                if not 2.0 < np.hypot(*(s.V.C[c[i], :2] - s.V.C[c[j], :2])) < 13: continue
                b_ = None; x, mi = I[i][0], I[i][1]
                for dx in (-2, -1, 0, 1, 2):                                                   # 姿勢のわずかな誤差は、小さなずれとして許す
                    y, mj = (np.roll(q, dx, 2) for q in I[j]); m_ = mi * mj; N = f(m_) + 1e-6; mx, my = f(x * m_) / N, f(y * m_) / N; vx, vy, vv = f(x * x * m_) / N - mx ** 2, f(y * y * m_) / N - my ** 2, f(x * y * m_) / N - mx * my; g = np.where(N > .55 * full, vv / np.sqrt(np.maximum(vx, 4e-4) * np.maximum(vy, 4e-4)), np.nan); b_ = g if b_ is None else np.fmax(b_, g - .02 * abs(dx))
                T.append(b_)
        ln = []                                                                               # 横に通る線: 行ごとの明るさの段差を、横に平均して残る強さ
        for x, m_ in I:
            G, m0 = x[6], m_[6]; d = cv2.GaussianBlur(G, (0, 0), 1.); d = d[2:] - d[:-2]; q = m0[1:-1]; g = np.add.reduceat(d * q, xs[:-1], axis=1) / (np.add.reduceat(q, xs[:-1], axis=1) + 4); ln.append(np.where(np.add.reduceat(q, xs[:-1], axis=1) > .5 * (xs[1] - xs[0]), g, np.nan))
        import warnings
        with warnings.catch_warnings(): warnings.simplefilter('ignore'); g = np.nan_to_num(np.abs(np.nanmedian(np.concatenate(ln, 1), 1)))
        g = np.r_[0, g, 0]; r0, r1 = int(.7 * DP), int(2.75 * DP); e_ = np.median(g[r0:r1]) + 1e-3; pk = [k for k in range(r0, r1) if g[k] >= g[max(0, k - 2):k + 3].max() and g[k] > max(3.2 * e_, .035)]; top = max(pk) / DP if pk else 0.
        if not T: return None
        with warnings.catch_warnings(): warnings.simplefilter('ignore'); T = np.stack(T); T = np.sort(np.nan_to_num(T, nan=-1), 0)[-2:]; S = np.where(T[-1] < -.99, np.nan, np.where(T[0] < -.99, T[-1] * .85, T.mean(0)) if len(T) > 1 else T[-1] * .85); S = np.nanmean(S, 2)      # (ずれ, 帯)
        if np.isnan(S).all(): return None
        S = np.nan_to_num(S, nan=0.); P_ = S[:NN]; lo = P_[:, 1:6].mean(1) - .05 * np.abs(OF[:NN]); b = int(lo.argmax()); p = np.maximum(P_[b], np.maximum(P_[max(0, b - 1)], P_[min(NN - 1, b + 1)])); q = S[NN:].max(0); on = (p > .30) & (p > q - .03); t = 0; run = 0.
        for k in range(NB):                                                                    # 面の上にある帯を下から数える（1 つまで抜けてもよい）
            if on[k]: t = k + 1
            elif k - t >= 2: break
        return dict(o=float(OF[b]), h=t * BH, s=float(p[1:5].mean()), top=top, g=g[:int(3.1 * DP)], p=p, q=q, lo=lo, n=len(I))

LGT = np.log(np.arange(256, dtype=np.float32) + 10); BD = 64
class Bars:
    """たての棒のくり返し（9〜20 cm おき）の強さを、15 cm の帯ごとに測る。棒の柵なら .3 以上、壁なら .1 前後"""
    def __init__(s, V): s.V = V; s.C = np.array(V.C) if V.on else None; s.g = {}
    def load(s, j):
        if j not in s.g:
            import posts as PT
            if len(s.g) > 70: s.g.pop(next(iter(s.g)))
            I = PT.load(s.V, j); s.g[j] = None if I is None else LGT[I]
        return s.g[j]
    def piece(s, A, B, z0, z1, top=3.6):
        L = float(np.hypot(*(B - A)))
        if s.C is None or L < 1.: return None
        e = (B - A) / L; n = np.array([e[1], -e[0]]); m = (A + B) / 2; d = (s.C[:, :2] - m) @ n; a = (s.C[:, :2] - m) @ e; q = np.flatnonzero((d > 1.6) & (d < 11) & (np.abs(a) < 1.4 * d)); q = q[np.argsort(np.hypot(d[q], a[q]))][:4]; w, h = int(L * BD), int(top * BD); u = (np.arange(w) + .5) / BD; v = top - (np.arange(h) + .5) / BD; uu, vv = np.meshgrid(u, v); T = []; b = int(.15 * BD); nb = int(top / .15)
        for j in q:
            I = s.load(j)
            if I is None: continue
            P = np.stack([A[0] + e[0] * uu, A[1] + e[1] * uu, z0 + (z1 - z0) * uu / L + vv], -1) - s.C[j]; r = P @ s.V.R[j]; l = np.linalg.norm(r, axis=-1); H, W = I.shape; g = cv2.remap(I, ((np.arctan2(r[..., 0], r[..., 1]) / (2 * np.pi) + .5) * W - .5).astype(np.float32), ((.5 - np.arcsin(r[..., 2] / l) / np.pi) * H - .5).astype(np.float32), cv2.INTER_LINEAR, borderMode=cv2.BORDER_WRAP); o = []
            for k in range(nb):
                x = g[h - (k + 1) * b:h - k * b].mean(0); x = x - cv2.blur(x[None], (17, 1), borderType=cv2.BORDER_REFLECT)[0]; vr = float((x * x).mean())
                if vr < 2e-4: o.append(0.); continue
                x = np.clip(x / math.sqrt(vr), -2.5, 2.5); p = float((x * x).mean()); c = np.array([(x[t:] * x[:-t]).mean() for t in range(1, 14)]) / p; t = 5 + int(c[5:13].argmax()); o.append(float(c[t] - max(0, c[(t + 1) // 2 - 1])))
            T.append(o)
        return (np.percentile(np.array(T), 65, axis=0), len(T)) if T else None

def lines(X, Y, m=6, dbg=False, C=None):
    import facades as F, buildings as BL, civil as CV, votes, charts as CH
    P = points(X, Y, m); w = (X - m - 4, Y - m - 4, X + 254 + m, Y + 254 + m); g = F.fill_nan(ras_window('gnd', *w)).astype(np.float32); gz = lambda x, y: g[np.clip(((w[3] - np.asarray(y)) / .5).astype(int), 0, g.shape[0] - 1), np.clip(((np.asarray(x) - w[0]) / .5).astype(int), 0, g.shape[1] - 1)]
    h = P[:, 2] - gz(P[:, 0], P[:, 1]); k = (h > (.22 if LOW else .5)) & (h < 4.2); P, h = P[k], h[k]; gs = 2.; ix = ((P[:, 0] - w[0]) / gs).astype(int); iy = ((P[:, 1] - w[1]) / gs).astype(int); nx = int((w[2] - w[0]) / gs) + 1; key = iy * nx + ix; od = np.argsort(key, kind='stable'); st = np.searchsorted(key[od], np.arange(nx * (nx + 1) + 1))
    def idx(lo, hi):
        a, b = np.maximum(((lo - w[:2]) / gs).astype(int), 0), np.minimum(((hi - w[:2]) / gs).astype(int), nx - 1); r = [od[st[y * nx + a[0]]:st[y * nx + b[0] + 1]] for y in range(a[1], b[1] + 1)]; return np.concatenate(r) if r else np.zeros(0, int)
    FP = BL._fp(); ft = [shapely.union_all([FP['p'][i] for i in FP['tree'].query(sg.box(X - 12, Y - 12, X + 262, Y + 262))]).buffer(.7)] + [sg.LineString(v['P'] + O).buffer(1.6) for v in CV.near_walls(X - E0, Y - N0, X + 250 - E0, Y + 250 - N0)]
    B = [dict(T=np.concatenate([CH.tri([np.asarray(k, float) for k in q]) for m in r['meshes'] for q in m] or [np.zeros((0, 3, 3))])) for r in CH.load_cells(X, Y, fen=LOW) if r['meshes']]; V = votes.Votes(X, Y, B); S = Stereo(X, Y, V); BR = Bars(V); R = []
    for src, osm, v in cands(X, Y, shapely.union_all(ft)) if C is None else C(shapely.union_all(ft)):
        Q = trace(v, P, h, idx); pc = []; s0 = 0.
        for i in range(len(v) - 1):
            a, b = v[i], v[i + 1]; l = np.hypot(*(b - a)); n = max(1, int(round(l / 2.6))); e = (b - a) / max(l, 1e-9); nr = np.array([e[1], -e[0]])
            for j in range(n):
                A, Bb = a + (b - a) * j / n, a + (b - a) * (j + 1) / n; z = [float(np.min([gz(*(q + nr * d)) for d in (.8, 1.3)])) - H0 for q in (A, Bb)]; q = Q[(Q[:, 0] >= s0 + l * j / n) & (Q[:, 0] < s0 + l * (j + 1) / n)]
                f = feat(V, S, A - O, Bb - O, z[0], z[1], q); f['bar'] = BR.piece(A - O, Bb - O, *z) if f['L'] > 1. and (f['lf'] > .2 or f['n']) else None; f.update(A=A - O, B=Bb - O, z=z, seg=i); f['score'], f['kind'] = judge(f); f['U'] = unary(f); pc.append(f)
            s0 += l
        R.append(dict(src=src, osm=osm, v=v - O, pc=pc))
    return (R, V, S) if dbg else R

def split(pc, H):
    """まっすぐな一続きの塀について、下の壁と上の柵の境目の高さを、領域の割合から決める。戻り値: 境目の高さ（inf = 全部が壁、0 = 全部が柵）、None = 写真がない"""
    q = [(f, h) for f, h in zip(pc, H) if f['n'] or f['bar']]
    if not q: return None, None
    lw = np.array([f['L'] for f, _ in q]); w = np.array([f['L'] * min(1, f['n'] / 2) * max(f['o'], .05) if f['n'] else 0. for f, _ in q]); K = max(1, min(len(HS), int(round(np.average([h for _, h in q], weights=lw) / .15)))); m = lambda k: np.nansum(np.stack([np.nan_to_num(f[k]) if f['n'] else np.zeros(len(HS)) for f, _ in q]) * w[:, None], 0) / max(w.sum(), 1e-6)
    S, U, F, G, V = m('w'), m('b'), m('f'), m('s'), m('v'); bw = np.array([f['L'] * min(1, f['bar'][1] / 2) if f['bar'] else 0. for f, _ in q]); B = np.sum(np.stack([f['bar'][0][:len(HS)] if f['bar'] else np.zeros(len(HS)) for f, _ in q]) * bw[:, None], 0) / max(bw.sum(), 1e-6); B = np.convolve(np.r_[B[0], B, B[-1]], (.25, .5, .25), 'valid') if bw.sum() else np.full(len(HS), .16)
    lo, up = S + .55 * U - 1.5 * F - 2.4 * (B - .16), 2.6 * F + .35 * G - .5 * S - .15 * U - .1 * V + 2.4 * (B - .16);      # 「建物」は柵の向こうに見える建物かもしれないので、弱めに数える
    c = np.array([lo[:k].sum() + up[k:K].sum() for k in range(K + 1)]); k = int(c.argmax())
    if k == K or (F[k:K].mean() < .15 or bw.sum() and B[k:K].max() < .12) and B[k:K].mean() < .21 or (K - k) * .15 < .3 or c[k] - c[K] < .5: return np.inf, None
    t = None                                                                                 # 棒の上の端が、点群の高さよりはっきり低ければ、そちらを使う（木の枝などの点）
    if B[k:].max() > .3:
        t = k + int(B[k:].argmax())
        while t + 1 < len(HS) and B[t + 1] > .45 * B[k:].max(): t += 1
        t = (t + 1) * .15 + .03; t = t if t < K * .15 - .2 else None
    return (0. if k < 2 else k * .15), t

def level(h, l):
    """柵の高さのでこぼこを、ならす。ほとんど同じなら、ひとつの高さに。ちがう高さの所があれば、前後 2 区間の中央値"""
    if len(h) < 2: return h
    o = np.argsort(h); w = np.cumsum(l[o]) / l.sum(); q = lambda t: h[o][min(np.searchsorted(w, t), len(h) - 1)]
    if q(.85) - q(.15) < .45: m = q(.5); return np.where(np.abs(h - m) < .55, m, h)
    e = np.r_[h[1::-1][:2] if len(h) > 1 else h[:1], h, h[:-3:-1]]; return np.array([np.median(e[i:i + 5]) for i in range(len(h))])

def solve(R):
    """区間ごとの判定を、線に沿ってなめらかにつなぐ → 塀の一覧（折れ線と、区間ごとの高さ）"""
    out = []
    for r in R:
        pc = r['pc']; n = len(pc); L = np.array([f['L'] for f in pc]); u = np.clip([f['score'] for f in pc], -1.1, 1.1) * np.minimum(L / 1.6, 1.4); b = .55
        a, c = [np.zeros((n, 2)) for _ in 'ab']; a[0] = [0, u[0]]; c = c.astype(int)                # ある・ない（切り替わりに b の罰）
        for i in range(1, n):
            for k in (0, 1): v = a[i - 1] - b * (np.arange(2) != k); c[i, k] = v.argmax(); a[i, k] = v.max() + (u[i] if k else 0)
        on = np.zeros(n, bool); k = int(a[-1].argmax())
        for i in range(n - 1, -1, -1): on[i] = k; k = c[i, k]
        for i in range(n):                                                                        # 長い不在（写真でも点でも確か）は残さない
            if on[i] and u[i] < -.8: on[i] = False
        k = np.nonzero(on)[0]
        for g in (np.split(k, np.nonzero(np.diff(k) > 1)[0] + 1) if len(k) else []):
            if L[g].sum() < 2.2 or max(pc[i]['score'] for i in g) < .25: continue
            U = np.stack([pc[i]['U'] for i in g]); m = len(HS); D = np.minimum(np.abs(HS[:, None] - HS[None]) * .55, .5); a = U[0].copy(); bk = []                                        # 高さ
            for i in range(1, len(g)): v = a[:, None] - D; bk.append(v.argmax(0)); a = v.max(0) + U[i]
            h = [int(a.argmax())]
            for v in bk[::-1]: h.append(int(v[h[-1]]))
            H = HS[np.array(h[::-1])].copy()
            for q, i in enumerate(g):
                f = pc[i]
                if f['lf'] > .5 and abs(f['lh'] - H[q]) < .35 and not railtop(f): H[q] = f['lh']
            for q in range(1, len(H) - 1):
                if abs(H[q - 1] - H[q + 1]) < .2 and abs(H[q] - H[q - 1]) < .35: H[q] = (H[q - 1] + H[q + 1]) / 2
            if np.average(H, weights=L[g]) < (.28 if LOW else .55) or H.max() < (.3 if LOW else .7): continue
            # ずれ: まっすぐな区間ごとに 1 つ。点群、つぎに視差、なければ 0
            sg_ = np.array([pc[i]['seg'] for i in g]); of = {}; al = []
            for t in np.unique(sg_):
                v, w = [], []
                for i in g[sg_ == t]:
                    f = pc[i]
                    if f['lf'] > .3: v.append(f['lo']); w.append(3 * f['lf'] * f['L'])
                    if f['st'] and f['st']['s'] > .3: v.append(f['st']['o']); w.append(f['st']['s'] * f['L'])
                    v.append(0.); w.append(.35 * f['L'])
                o = np.argsort(v); v, w = np.array(v)[o], np.array(w)[o]; of[t] = float(v[np.searchsorted(np.cumsum(w), w.sum() / 2)])
            P = []; T = []; ln = [(pc[i]['A'], pc[i]['B'], of[t]) for i, t in zip(g, sg_)]; nr = [np.array([-(B - A)[1], (B - A)[0]]) / max(np.hypot(*(B - A)), 1e-9) for A, B, _ in ln]
            for q in range(len(ln) + 1):                                                          # 節: 隣りあう線をずらして交わる所
                if q == 0: P.append(ln[0][0] + nr[0] * ln[0][2]); continue
                if q == len(ln): P.append(ln[-1][1] + nr[-1] * ln[-1][2]); continue
                a, b_ = ln[q - 1], ln[q]; na, nb = nr[q - 1], nr[q]; M = np.array([na, nb]); d = np.linalg.det(M); v = np.linalg.solve(M, [na @ a[1] + a[2], nb @ b_[0] + b_[2]]) if abs(d) > .12 else (a[1] + na * a[2] + b_[0] + nb * b_[2]) / 2
                P.append(v if np.hypot(*(v - a[1])) < 1.6 else a[1] + (na * a[2] + nb * b_[2]) / 2)
            P = np.array(P); z = np.array([[pc[i]['z'][0], pc[i]['z'][1]] for i in g]); kd = int(np.bincount([pc[i]['kind'] for i in g], minlength=3)[1:].argmax()) + 1 if any(pc[i]['kind'] for i in g) else 0; md = {t: split([pc[i] for i in g[sg_ == t]], H[sg_ == t]) for t in np.unique(sg_)}; tp = {t: v[1] for t, v in md.items()}; md = np.array([(np.inf if kd < 2 else .5) if md[t][0] is None else md[t][0] for t in sg_]); H = np.array([min(h, tp[t]) if tp[t] else h for h, t in zip(H, sg_)])
            for a in np.split(np.arange(len(g)), np.flatnonzero(np.diff(np.where(np.isinf(md), 99, md)) != 0) + 1):          # 壁だけ・柵だけ・壁の上に柵、で分ける
                hl = md[a[0]]; d = dict(P=P[a[0]:a[-1] + 2], z=z[a], src=r['src'], osm=r['osm'], s=float(L[g[a]].sum()), sc=float(np.average([pc[i]['score'] for i in g[a]], weights=L[g[a]])), seen=int(sum(pc[i]['n'] > 0 for i in g[a])))
                if np.isinf(hl): out.append(dict(d, H=H[a], kind=min(kd, 1))); continue
                r_ = H[a] - hl; on_ = r_ > .25                                                          # 柵が半分より長く続く所の、写真が足りない切れ目は、両どなりの高さでつなぐ
                if hl > .1 and on_.any() and np.average(on_, weights=L[g[a]]) > .5: x_ = np.arange(len(a)); H[a] = hl + np.where(on_, r_, np.interp(x_, x_[on_], r_[on_]))
                if hl > .1: out.append(dict(d, H=np.minimum(H[a], hl), kind=1))
                r_ = level(H[a] - hl, L[g[a]]); on_ = r_ > .25                                         # 柵の高さは、ひと続きの中ではだいたい同じ。低すぎる切れ目には立てない
                for c_ in np.split(np.arange(len(a)), np.flatnonzero(np.diff(on_.astype(int))) + 1):
                    if on_[c_[0]]: out.append(dict(d, P=P[a[c_[0]]:a[c_[-1]] + 2], z=z[a[c_]], s=float(L[g[a[c_]]].sum()), H=r_[c_], kind=2, zb=hl))
    return out

def record(w):
    """塀 1 本 → 建物と同じ形の記録（道の面・敷地の面・天端・段の小口）。40 m ごとに切る"""
    P = w['P']; n = len(P) - 1; zb = w.get('zb'); TH = .03 if zb is not None else .18                 # zb: 柵の足元（下の壁の上の端）の高さ
    e = np.diff(P, axis=0); l = np.hypot(*e.T); e = e / np.maximum(l, 1e-9)[:, None]; nn = np.c_[-e[:, 1], e[:, 0]]; M = np.zeros_like(P); z = w['z']; H = w['H']; out = []; v = lambda p, q: [p[0], p[1], q]
    for i in range(n + 1): a = nn[max(i - 1, 0)]; b = nn[min(i, n - 1)]; c = a + b; c = c / max(np.hypot(*c), 1e-6); M[i] = P[i] + c * min(TH / max(c @ a, .35), .5)
    zn = np.array([np.median([z[max(i - 1, 0), 1 if i else 0], z[min(i, n - 1), 0 if i < n else 1]]) for i in range(n + 1)]); zn = zn + (zb or 0.); lo_ = .7 if zb is None else 0. if zb else .05; top = np.stack([zn[:-1] + H, zn[1:] + H], 1)
    for i in range(1, n):                                                                        # 高さがほぼ同じ隣どうしは、上の線をつなげる
        if abs(H[i] - H[i - 1]) < .22: top[i - 1, 1] = top[i, 0] = (top[i - 1, 1] + top[i, 0]) / 2
    k0 = 0
    while k0 < n:
        k1 = k0 + 1
        while k1 < n and l[k0:k1 + 1].sum() <= 42: k1 += 1
        F = []; pg = sg.Polygon(np.r_[P[k0:k1 + 1], M[k0:k1 + 1][::-1]]); pg = pg if pg.is_valid else pg.buffer(0)
        if pg.area > (.1 if zb is None else .015) and pg.geom_type in ('Polygon', 'MultiPolygon'):
            for i in range(k0, k1):
                j = i + 1; a, b = zn[i] - lo_, zn[j] - lo_; F.append([np.array([v(P[i], a), v(P[j], b), v(P[j], top[i, 1]), v(P[i], top[i, 0])])]); F.append([np.array([v(M[j], b), v(M[i], a), v(M[i], top[i, 0]), v(M[j], top[i, 1])])]); F.append([np.array([v(P[i], top[i, 0]), v(P[j], top[i, 1]), v(M[j], top[i, 1]), v(M[i], top[i, 0])])])
                if j < k1 and abs(top[i, 1] - top[j, 0]) > .01:
                    lo, hi = sorted((top[i, 1], top[j, 0])); F.append([np.array([v(P[j], lo), v(M[j], lo), v(M[j], hi), v(P[j], hi)] if top[i, 1] > top[j, 0] else [v(M[j], lo), v(P[j], lo), v(P[j], hi), v(M[j], hi)])])
            F.append([np.array([v(M[k0], zn[k0] - lo_), v(P[k0], zn[k0] - lo_), v(P[k0], top[k0, 0]), v(M[k0], top[k0, 0])])]); F.append([np.array([v(P[k1], zn[k1] - lo_), v(M[k1], zn[k1] - lo_), v(M[k1], top[k1 - 1, 1]), v(P[k1], top[k1 - 1, 1])])])
            out.append(dict(id=-4, attr=dict(src='fen', kind=w.get('kind', 0), zb=zb), poly=shapely.wkb.dumps(shapely.affinity.translate(pg, E0, N0)), zg=float(np.median(zn[k0:k1 + 1])), zmin=float(zn[k0:k1 + 1].min()), cov=1., meshes=[F], h=float(H[k0:k1].max())))
        k0 = k1
    return out

def run(a):
    X, Y = a; f = f'{FD}/{X}_{Y}.pkl'
    if os.path.exists(f): return a, 'skip'
    t = time.time(); L = solve(lines(X, Y)); D = dict(L=L, rec=[r for w in L for r in record(w)]); pickle.dump(D, open(f + '.tmp', 'wb')); os.replace(f + '.tmp', f); import murets as MU; print(*MU.run(a), flush=True); return a, len(L), 'walls', round(sum(w['s'] for w in L)), 'm', len(D['rec']), 'rec', round(time.time() - t, 1), 's'

if __name__ == '__main__':
    from multiprocessing import Pool
    os.makedirs(FD, exist_ok=True); parcels(); barriers(); import props; props.roads(); L = [tuple(map(int, a.split(','))) for a in sys.argv[2:]]
    with Pool(int(sys.argv[1])) as p:
        for r in p.imap_unordered(run, L): print(*r, flush=True)
