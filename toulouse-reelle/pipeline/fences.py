"""敷地の塀・柵を、点群（建物でも木でもない点）と、地籍の境目・OSM の塀の線から作る。
線のまわり ±1.6 m で点が細く並ぶ所を探し、高さは点から、いまもあるかは 360° 写真で確かめる（votes.py）。
使い方: python3 fences.py <並列> <X,Y> [X,Y ...]
出力 $OUT/fen/X_Y.pkl : dict(L=[dict(P, t, zu, zl, kind)], rec=[建物と同じ形の記録])  左 = 敷地の内側、右 = 道の側"""
import sys, os
for k in ('OMP_NUM_THREADS', 'OPENBLAS_NUM_THREADS'): os.environ.setdefault(k, '1')
import json, time, math, pickle, numpy as np, cv2, shapely, shapely.wkb, shapely.geometry as sg, shapely.affinity, shapely.ops
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import *
cv2.setNumThreads(1); FD = OUT + '/fen'; O = np.array([E0, N0], float); TH = .18; _D = {}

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
            out.append((L[i] + (j + .5) * u, *(a + e * (j + .5) * u + nn * ((o[j] + .5) * DD - RW)), float(np.percentile(P[k[ok], 2], 92)) if f >= 3 else np.nan, f, r, float(np.percentile(h[k[ok]], 92)) if f >= 3 else 0, i))
    return np.array(out).reshape(-1, 8)

def lines(X, Y, m=6):
    import facades as F, buildings as BL, props as PR, civil as CV
    P = points(X, Y, m); w = (X - m - 4, Y - m - 4, X + 254 + m, Y + 254 + m); g = F.fill_nan(ras_window('gnd', *w)).astype(np.float32); gz = lambda x, y: g[np.clip(((w[3] - np.asarray(y)) / .5).astype(int), 0, g.shape[0] - 1), np.clip(((np.asarray(x) - w[0]) / .5).astype(int), 0, g.shape[1] - 1)]
    h = P[:, 2] - gz(P[:, 0], P[:, 1]); k = (h > .5) & (h < 4.2); P, h = P[k], h[k]; gs = 2.; ix = ((P[:, 0] - w[0]) / gs).astype(int); iy = ((P[:, 1] - w[1]) / gs).astype(int); nx = int((w[2] - w[0]) / gs) + 1; key = iy * nx + ix; od = np.argsort(key, kind='stable'); st = np.searchsorted(key[od], np.arange(nx * (nx + 1) + 1))
    def idx(lo, hi):
        a, b = np.maximum(((lo - w[:2]) / gs).astype(int), 0), np.minimum(((hi - w[:2]) / gs).astype(int), nx - 1); r = [od[st[y * nx + a[0]]:st[y * nx + b[0] + 1]] for y in range(a[1], b[1] + 1)]; return np.concatenate(r) if r else np.zeros(0, int)
    bx = sg.box(X, Y, X + 250, Y + 250); FP = BL._fp(); ft = shapely.union_all([FP['p'][i] for i in FP['tree'].query(bx.buffer(12))]).buffer(.7); T, G, _ = parcels(); U = shapely.union_all([G[i].buffer(.08, join_style='mitre') for i in T.query(bx.buffer(20))]); C = []
    for p in (U.geoms if hasattr(U, 'geoms') else [U]):
        if p.is_empty: continue
        p = sg.polygon.orient(p); C += [('par', r) for r in [p.exterior] + list(p.interiors)]
    T, G, A = barriers(); RD = PR.roads(); RD = RD[(np.abs(RD[:, 0] - X - 125) < 220) & (np.abs(RD[:, 1] - Y - 125) < 220)]; from scipy.spatial import cKDTree; RT = cKDTree(RD[:, :2]) if len(RD) else None
    C = [('osm', G[i], A[i][0]) for i in T.query(bx) if A[i][0] != 'gate'] + C; qw = [sg.LineString(v['P'] + O).buffer(1.6) for v in CV.near_walls(X - E0, Y - N0, X + 250 - E0, Y + 250 - N0)]; ft = shapely.union_all([ft] + qw); done = None; R = []
    for c in C:
        l = c[1].intersection(bx).difference(ft)
        if done is not None: l = l.difference(done)
        l = shapely.ops.linemerge(l) if l.geom_type == 'MultiLineString' else l
        for s in (l.geoms if hasattr(l, 'geoms') else [l]):
            if s.geom_type != 'LineString' or s.length < 2.4: continue
            V = np.array(s.simplify(.2).coords)[:, :2]
            if c[0] == 'osm' and RT is not None:                                             # 道が右に来る向きにそろえる
                j = s.interpolate(.5, normalized=True); q = RD[RT.query((j.x, j.y))[1], :2]; k = min(range(len(V) - 1), key=lambda k: np.hypot(*(V[k] + V[k + 1]) / 2 - (j.x, j.y))); e = V[k + 1] - V[k]; d = q - V[k]
                if e[0] * d[1] - e[1] * d[0] > 0: V = V[::-1]
            Q = trace(V, P, h, idx)
            if not len(Q): continue
            bl = lambda a: np.convolve(np.pad(a, 3, 'edge'), np.ones(7) / 7, 'valid'); ok = (Q[:, 4] >= 3) & (bl(Q[:, 5]) < .8 * bl(Q[:, 4])) & (Q[:, 6] > .7) & (bl(Q[:, 4]) > 3.4); n = len(Q); mp = lambda a: np.split(np.nonzero(a)[0], np.nonzero(np.diff(np.nonzero(a)[0]) > 1)[0] + 1) if a.any() else []
            for r in mp(~ok):                                                                # 小さいすき間と、門（両わきが同じくらいの高さで 5 m まで）はつなぐ
                if r[0] == 0 or r[-1] == n - 1 or len(r) > (11 if c[0] == 'par' else 14): continue
                a, b = Q[r[0] - 1], Q[r[-1] + 1]
                if len(r) <= 3 or abs(a[3] - b[3]) < .7 and ok[max(0, r[0] - 5):r[0]].sum() >= 4 and ok[r[-1] + 1:r[-1] + 6].sum() >= 4: ok[r] = True; f = (np.arange(len(r)) + 1) / (len(r) + 1); Q[r, 1:4] = a[1:4] + (b[1:4] - a[1:4]) * f[:, None]
            for r in mp(ok):
                q = Q[r]; ln = np.hypot(*np.diff(q[:, 1:3], axis=0).T).sum()
                if ln < 2.6: continue
                a = q[:, 1:3].copy(); a[1:-1] = (a[:-2] + 2 * a[1:-1] + a[2:]) / 4; zt = q[:, 3]; zt = np.where(np.isnan(zt), np.nanmedian(zt), zt); zt = np.array([np.median(zt[max(0, i - 4):i + 5]) for i in range(len(zt))])
                # 角（元の線の折れ目）を残して、まっすぐな所をまとめる
                V2 = np.array(sg.LineString(a).simplify(.13).coords); s2 = sg.LineString(V2); t = np.array([s2.project(sg.Point(v)) for v in a]); e = np.diff(V2, axis=0); e /= np.maximum(np.hypot(*e.T), 1e-9)[:, None]; nr = np.array([e[min(len(e) - 1, max(0, np.searchsorted(np.r_[0, np.cumsum(np.hypot(*np.diff(V2, axis=0).T))], v, 'right') - 1))] for v in t]); rt = np.c_[nr[:, 1], -nr[:, 0]]
                zl = np.min([gz(*(a + rt * d).T) for d in (.8, 1.3)], 0); zl = np.array([np.median(zl[max(0, i - 4):i + 5]) for i in range(len(zl))]); hh = np.median(zt - zl)
                if not .65 < hh < (6.5 if c[0] == 'osm' else 3.4): continue
                R.append(dict(P=V2 - O, t=t, zu=np.maximum(zt, zl + .6) - H0, zl=zl - H0, src=c[0], osm=c[2] if len(c) > 2 else None, s=s2.length)); b = s2.buffer(1.1); done = b if done is None else done.union(b)
    return R

def look(X, Y, R):
    """写真の領域で確かめる: 塀・柵・建物・木が写っていなければ捨てる。kind = 1 塀 2 柵 0 分からない"""
    import votes, facades_run as FR, charts as CH
    B = [dict(T=np.concatenate([CH.tri([np.asarray(k, float) for k in q]) for m in r['meshes'] for q in m] or [np.zeros((0, 3, 3))])) for r in CH.load_cells(X, Y, fen=False) if r['meshes']]; V = votes.Votes(X, Y, B); K = []
    for w in R:
        s = sg.LineString(w['P']); n = max(1, int(round(s.length / 7))); f = np.zeros(19); c = 0
        for i in range(n):
            t = (i + np.linspace(.08, .92, 8)) / n * s.length; p = np.array([s.interpolate(v).coords[0] for v in t]); zu, zl = np.interp(t, w['t'], w['zu']), np.interp(t, w['t'], w['zl']); a = V.ask(np.concatenate([np.c_[p, zl + (zu - zl) * k] for k in (.35, .6, .85)]), rmax=30., rmin=2., kmax=5)
            for d, r, h in a: q = h.copy(); q[11:19] = 0; f += q; c += h[:11].sum()
        w['f'] = np.round(f / max(c, 1e-6), 3).tolist() if c > 1 else None
        if c > 1:
            f = f / c; good = f[2] + f[3] + f[4] + .6 * f[8] + .5 * f[5]
            if good < .34 or f[3] + f[4] < .04 and f[2] < .30 and w['src'] == 'par': continue
            if f[8] > .72 and f[2] + f[3] + f[4] < .20: continue                             # 生け垣は、木の方で描く
            w['kind'] = 2 if f[4] > f[3] + f[2] * .5 else 1
        else: w['kind'] = 0
        K.append(w)
    return K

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
            G = x[2] * m_[2] if False else x[6]; m0 = m_[6]; d = cv2.GaussianBlur(G, (0, 0), 1.); d = d[2:] - d[:-2]; q = m0[1:-1]; g = np.add.reduceat(d * q, xs[:-1], axis=1) / (np.add.reduceat(q, xs[:-1], axis=1) + 4); ln.append(np.where(np.add.reduceat(q, xs[:-1], axis=1) > .5 * (xs[1] - xs[0]), g, np.nan))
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
        return OF[b], t * BH, float(p[1:5].mean()), top, np.round(p, 2).tolist(), np.round(q, 2).tolist(), len(I)

GR = [0, 1, 9]
def exist(V, A, B, z0, z1):
    """線の上（高さ 0.35〜0.85 m）に、地面でない物が写っている割合。何もなければ、後ろの地面が写る"""
    t = np.linspace(.08, .92, 9); p = A + (B - A) * t[:, None]; zg = z0 + (z1 - z0) * t; e = []
    for d, r, h in V.ask(np.concatenate([np.c_[p, zg + k] for k in (.35, .6, .85)]), rmax=17., rmin=2., kmax=8):
        m = h[11:19].sum()
        if m < .5: e.append(((1 - m - h[GR].sum()) / (1 - m), 1 - m))
    return float(np.average([a for a, _ in e], weights=[b for _, b in e])) if e else -1.

def record(w):
    """塀 1 本 → 建物と同じ形の記録（道の面・敷地の面・天端）。40 m ごとに切る"""
    P = w['P']; L = np.r_[0, np.cumsum(np.hypot(*np.diff(P, axis=0).T))]; N = []; T = []
    for i in range(len(P) - 1):
        k = max(1, int(math.ceil((L[i + 1] - L[i]) / 5.)))
        for j in range(k): N.append(P[i] + (P[i + 1] - P[i]) * j / k); T.append(L[i] + (L[i + 1] - L[i]) * j / k)
    N.append(P[-1]); T.append(L[-1]); N = np.array(N); T = np.array(T); e = np.diff(N, axis=0); e /= np.maximum(np.hypot(*e.T), 1e-9)[:, None]; nn = np.c_[-e[:, 1], e[:, 0]]; M = np.zeros_like(N)
    for i in range(len(N)): a = nn[max(i - 1, 0)]; b = nn[min(i, len(nn) - 1)]; c = a + b; c = c / max(np.hypot(*c), 1e-6); M[i] = N[i] + c * min(TH / max(c @ a, .35), .5)
    zl = np.interp(T, w['t'], w['zl']); top = np.interp(T, w['t'], w['zu']); bot = zl - .7; out = []; k0 = 0; v = lambda p, z: [p[0], p[1], z]
    while k0 < len(N) - 1:
        k1 = k0 + 1
        while k1 < len(N) - 1 and T[k1 + 1] - T[k0] <= 42: k1 += 1
        F = []; pg = sg.Polygon(np.r_[N[k0:k1 + 1], M[k0:k1 + 1][::-1]]); pg = pg if pg.is_valid else pg.buffer(0)
        if pg.area > .1 and pg.geom_type == 'Polygon':
            for i in range(k0, k1): j = i + 1; F.append([np.array([v(N[i], bot[i]), v(N[j], bot[j]), v(N[j], top[j]), v(N[i], top[i])])]); F.append([np.array([v(M[j], bot[j]), v(M[i], bot[i]), v(M[i], top[i]), v(M[j], top[j])])]); F.append([np.array([v(N[i], top[i]), v(N[j], top[j]), v(M[j], top[j]), v(M[i], top[i])])])
            F.append([np.array([v(M[k0], bot[k0]), v(N[k0], bot[k0]), v(N[k0], top[k0]), v(M[k0], top[k0])])]); F.append([np.array([v(N[k1], bot[k1]), v(M[k1], bot[k1]), v(M[k1], top[k1]), v(N[k1], top[k1])])])
            out.append(dict(id=-4, attr=dict(src='fen', kind=w.get('kind', 0)), poly=shapely.wkb.dumps(shapely.affinity.translate(pg, E0, N0)), zg=float(np.median(zl[k0:k1 + 1])), zmin=float(zl[k0:k1 + 1].min()), cov=1., meshes=[F], h=float((top - zl)[k0:k1 + 1].max())))
        k0 = k1
    return out

def run(a):
    X, Y = a; f = f'{FD}/{X}_{Y}.pkl'
    if os.path.exists(f): return a, 'skip'
    t = time.time(); R = lines(X, Y); n = len(R); t1 = time.time(); R = look(X, Y, R); D = dict(L=R, rec=[r for w in R for r in record(w)]); pickle.dump(D, open(f + '.tmp', 'wb')); os.replace(f + '.tmp', f); return a, n, '->', len(R), round(sum(w['s'] for w in R)), 'm', round(t1 - t, 1), round(time.time() - t1, 1), 's'

if __name__ == '__main__':
    from multiprocessing import Pool
    os.makedirs(FD, exist_ok=True); parcels(); barriers(); import props; props.roads(); L = [tuple(map(int, a.split(','))) for a in sys.argv[2:]]
    with Pool(int(sys.argv[1])) as p:
        for r in p.imap_unordered(run, L): print(*r, flush=True)
