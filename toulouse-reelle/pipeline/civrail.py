"""地下道・地下駐車場の入口・川べりなどの段差のふち（civil.py の壁の ph = 上の地面より上に出た部分）が、石やれんがの胸壁か、
向こうが透ける柵かを、360° 写真の領域分けで決める。
使い方: python3 civrail.py <並列> <X,Y> …  → $OUT/crail/X_Y.json {rec の番号: [写真の数, 柵・壁の割合, 写真の数, 建物・道や空の割合, たての棒のくり返し（平均・最大）]}。charts.load_cells が swap() で使う"""
import sys, os, json, pickle, time
for k in ('OMP_NUM_THREADS', 'OPENBLAS_NUM_THREADS'): os.environ.setdefault(k, '1')
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import numpy as np, shapely, shapely.wkb, shapely.affinity, shapely.geometry as sg
from common import *
CV_ = os.environ.get('CIV', 'civ'); CR = OUT + '/crail' + CV_[3:]; _D = {}; PH = .55

HAND = {(574500, 6279000, 0): 1}                                                                 # 写真で確かめて決めた物（サン・テティエンヌ通りの駐車場の入口）
_E = {}
def raw(X, Y):
    """升目の胸壁の一覧 {番号: (両はしと 3 m おきの点 (n, 2), 判定か None)}"""
    if (X, Y) not in _E:
        f = f'{CR}/{X}_{Y}.json'; p = f'{OUT}/{CV_}/{X}_{Y}.pkl'; J = json.load(open(f)) if os.path.exists(f) else {}; D = {}
        for k, r in enumerate(pickle.load(open(p, 'rb'))['rec'] if os.path.exists(p) else []):
            e = edge(r)
            if e is not None: D[k] = (e[0][[0, -1], :2], J.get(str(k)))
        _E[X, Y] = D
    return _E[X, Y]

def sure(v):
    """写真の判定から: 柵 1、壁 0、わからない None"""
    if not v: return None
    _, f, w, k, b, o, g, g9 = v
    if f > .3 and f + .5 * o > 1.3 * w + .25 * b or g > .25 and w < .3 or g9 > .45 and f > .3 and w < .5: return 1
    return None if k < 3 and w < .3 or w < .1 and f > .04 else 0

def flags(X, Y):
    """柵と決まった胸壁の番号。写真で決まらない物は、つながっている（3.5 m 以内の）胸壁が柵なら柵にする"""
    if (X, Y) not in _D:
        D = raw(X, Y); S = {k for k, (_, v) in D.items() if HAND.get((X, Y, k), sure(v)) == 1}; U = [k for k, (_, v) in D.items() if (X, Y, k) not in HAND and sure(v) is None]
        if U:
            Q = [e for i in (-250, 0, 250) for j in (-250, 0, 250) for e, v in raw(X + i, Y + j).values() if sure(v) == 1]
            if Q: Q = np.concatenate(Q); S |= {k for k in U if np.hypot(*(D[k][0][:, None] - Q[None]).transpose(2, 0, 1)).min() < 3.5}
        _D[X, Y] = S
    return _D[X, Y]

def edge(r):
    """記録 → 外がわの線 N、内がわの線 M、上の端の高さ（それぞれ (n, 3)）。壁でなければ None"""
    a = r['attr']
    if a.get('src') != 'civ' or 'water' not in a or (a.get('ph') or 0) < PH: return None
    F = r['meshes'][0]; n = (len(F) - 2) // 3
    if n < 1 or len(F) != 3 * n + 2: return None
    N = np.array([F[3 * i][0][3] for i in range(n)] + [F[3 * n - 3][0][2]]); M = np.array([F[3 * i + 1][0][2] for i in range(n)] + [F[3 * n - 2][0][3]]); return N, M

def swap(r):
    """柵と分かった胸壁: 壁を上の地面の高さ（+ 笠石 10 cm）まで下げ、その上に柵を立てる → 記録の一覧"""
    if r.get('id') != -3 or not isinstance(r.get('key'), tuple) or len(r['key']) != 4 or r['key'][2] != 'c': return [r]
    if r['key'][3] not in flags(*r['key'][:2]): return [r]
    e = edge(r)
    if e is None: return [r]
    N, M = e; ph = r['attr']['ph']; dn = ph - .10; L = [[np.array(p, float).copy() for p in q] for q in r['meshes'][0]]; tz = {(round(float(p[0]), 3), round(float(p[1]), 3)): float(p[2]) for p in np.r_[N, M]}
    for q in L:
        for p in q:
            for c in p:
                if abs(c[2] - tz.get((round(float(c[0]), 3), round(float(c[1]), 3)), 1e9)) < .01: c[2] -= dn
    A = N + (M - N) * .42; B = N + (M - N) * .52; F = []; n = len(N) - 1; w = lambda p, z: [p[0], p[1], z]
    for i in range(n):
        j = i + 1; a, b = N[i, 2] - dn, N[j, 2] - dn; c, d = N[i, 2], N[j, 2]; F += [[np.array([w(A[i], a), w(A[j], b), w(A[j], d), w(A[i], c)])], [np.array([w(B[j], b), w(B[i], a), w(B[i], c), w(B[j], d)])], [np.array([w(A[i], c), w(A[j], d), w(B[j], d), w(B[i], c)])]]
    F += [[np.array([w(B[0], N[0, 2] - dn), w(A[0], N[0, 2] - dn), w(A[0], N[0, 2]), w(B[0], N[0, 2])])], [np.array([w(A[n], N[n, 2] - dn), w(B[n], N[n, 2] - dn), w(B[n], N[n, 2]), w(A[n], N[n, 2])])]]
    pg = sg.Polygon(np.r_[A[:, :2], B[::-1, :2]]); pg = pg if pg.is_valid else pg.buffer(0); zu = float(np.median(N[:, 2])) - dn; lo = dict(r, meshes=[L], h=(r.get('h') or 0) - dn, attr=dict(r['attr'], ph=.10, cr=1))
    return [lo, dict(id=-4, attr=dict(src='fen', kind=2, zb=.1), poly=shapely.wkb.dumps(shapely.affinity.translate(pg, E0, N0)), zg=zu, zmin=float(N[:, 2].min()) - dn, cov=1., meshes=[F], h=dn, key=(*r['key'][:3], r['key'][3] + 1000), own=r.get('own', True))] if pg.area > .01 else [r]

def judge(V, r, BR=None):
    """写真の領域: 柵（向こうの道・空も）と、壁・建物の割合"""
    e = edge(r)
    if e is None: return None
    N, M = e; ph = r['attr']['ph']; d = np.hypot(*np.diff(N[:, :2], axis=0).T); s = np.r_[0, np.cumsum(d)]; m = max(1, int(round(s[-1] / 2.4))); hs = np.arange(.28, ph - .1, .12); S = np.zeros(4); T = 0.; k = 0; I = []; Z = []
    for i in range(m):
        t = s[-1] * (i + (np.arange(8) + .5) / 8) / m; P = np.stack([np.interp(t, s, N[:, c]) for c in range(3)], 1); Q = np.concatenate([np.c_[P[:, :2], P[:, 2] - ph + h] for h in hs]); a, b = P[0, :2], P[-1, :2]
        if BR is not None and np.hypot(*(b - a)) > .8:                                          # たての棒のくり返し
            a_, b_ = [np.array([np.interp(v, s, N[:, c]) for c in range(3)]) for v in (s[-1] * i / m, s[-1] * (i + 1) / m)]
            for p, q in ((b_, a_), (a_, b_)):
                g = BR.piece(p[:2], q[:2], p[2] - ph, q[2] - ph, 1.8)
                if g: u = g[0][2:max(3, int((ph - .1) / .15))]; Z.append((float(np.mean(np.sort(u)[-3:])), g[1]))
        for side, w0 in (((b, a), 1.), ((a, b), .6)):                                              # 上の地面の側から見た写真を重く見る
            for day, dist, l in V.labels(Q, rmax=16., rmin=2., kmax=6, side=side):
                u = l < 11
                if u.mean() < .35: continue
                w = w0 * u.mean() / (1 + (dist / 7) ** 2); S += w * np.array([(l[u] == 4).mean(), (l[u] == 3).mean(), (l[u] == 2).mean(), np.isin(l[u], (0, 1, 9, 10)).mean()]); T += w; k += 1; I.append((round(dist, 1), day))
    if T < .25: return None
    f, w, b, o = S / T; g = float(np.average([z[0] for z in Z], weights=[z[1] for z in Z])) if Z else 0.; g9 = max([z[0] for z in Z], default=0.); return [k, round(float(f), 2), round(float(w), 2), k, round(float(b), 2), round(float(o), 2), round(g, 2), round(g9, 2)]

def cell(a):
    import votes, charts as CH
    X, Y = a; f = f'{CR}/{X}_{Y}.json'
    if os.path.exists(f): return a, 'skip'
    t = time.time(); p = f'{OUT}/{CV_}/{X}_{Y}.pkl'; R = pickle.load(open(p, 'rb'))['rec'] if os.path.exists(p) else []; K = [k for k, r in enumerate(R) if edge(r) is not None]; D = {}
    if K:
        import fences as FE; V = votes.Votes(X, Y, [dict(T=np.concatenate([CH.tri([np.asarray(k, float) for k in q]) for m in r['meshes'] for q in m] or [np.zeros((0, 3, 3))])) for r in CH.load_cells(X, Y, fen=False) if r['meshes']]); BR = FE.Bars(V) if V.on else None
        for k in K if V.on else []:
            v = judge(V, R[k], BR)
            if v: D[str(k)] = v
    os.makedirs(CR, exist_ok=True); json.dump(D, open(f + '~', 'w')); os.replace(f + '~', f); return a, len(K), 'walls', len(D), 'seen', sum(sure(v) == 1 for v in D.values()), 'rails', round(time.time() - t, 1), 's'

if __name__ == '__main__':
    from multiprocessing import Pool
    L = [tuple(map(int, a.split(','))) for a in sys.argv[2:]]
    with Pool(int(sys.argv[1])) as p:
        for r in p.imap_unordered(cell, L): print(*r, flush=True)
