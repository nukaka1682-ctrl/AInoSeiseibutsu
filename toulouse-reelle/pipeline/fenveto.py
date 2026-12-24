"""敷地の境目から推定した塀（fences.py の src = par）のうち、本当は無い物を外す。建物の壁の写真を「手前の塀」と見まちがえた物が多い。
  1. 点群で、線の両側 1.6 m に何も無く、地面が見えている  2. 建物のすぐ前（3 m 以内）に平行に立ち、写真の視差では奥の建物の面が本物
使い方: python3 fenveto.py <並列> <X,Y> [X,Y ...]  → $OUT/fveto/X_Y.json（外す rec の番号）。charts.load_cells が読む"""
import sys, os, json, pickle
for k in ('OMP_NUM_THREADS', 'OPENBLAS_NUM_THREADS'): os.environ.setdefault(k, '1')
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import numpy as np, shapely, shapely.geometry as sg
from common import *
VD = OUT + '/fveto'; _D = {}

def hit(r):
    """この塀を外すか（charts.load_cells から）"""
    if r.get('id') != -4: return False
    X, Y, _, k = r['key']
    if (X, Y) not in _D: f = f'{VD}/{X}_{Y}.json'; _D[X, Y] = set(json.load(open(f))) if os.path.exists(f) else set()
    return k in _D[X, Y]

def pts(X, Y, m):
    from laspy import CopcReader, Bounds
    P = []; x0, y0, x1, y1 = X - m, Y - m, X + 250 + m, Y + 250 + m
    for kx in range(int(x0 // 1000), int(x1 // 1000) + 1):
        for ky in range(int(y0 // 1000), int(y1 // 1000) + 1):
            f = lidar_path(kx * 1000 + 1, ky * 1000 + 1)
            if not os.path.exists(f): continue
            a, b = np.maximum([x0, y0], [kx * 1000, ky * 1000]), np.minimum([x1, y1], [kx * 1000 + 1000, ky * 1000 + 1000]); q = CopcReader.open(f).query(Bounds(mins=a.astype(float), maxs=b.astype(float))); s = ~np.isin(np.asarray(q.classification), (7, 18)); P.append(np.c_[np.asarray(q.x)[s], np.asarray(q.y)[s], np.asarray(q.z)[s]])
    return np.concatenate(P) if P else np.zeros((0, 3))

def band(d, P, T):
    """線の両側 1.6 m: (高さの合う点が続く、いちばん多い列の割合, 地面が見える割合)"""
    V = np.asarray(d['P'], float); l = np.r_[0, np.cumsum(np.hypot(*np.diff(V, axis=0).T))]; n = max(2, int(l[-1] / .5)); t = (np.arange(n) + .5) / n * l[-1]; q = np.c_[np.interp(t, l, V[:, 0]), np.interp(t, l, V[:, 1])] + [E0, N0]; z = np.asarray(d['z'], float); zz = np.interp(t, np.repeat(l, 2)[1:-1] + np.tile([1e-6, -1e-6], len(l) - 1), z.ravel()) + H0; H = float(np.max(d['H'])) + (d.get('zb') or 0)
    e = np.gradient(q, axis=0); e /= np.maximum(np.hypot(*e.T), 1e-9)[:, None]; nn = np.c_[-e[:, 1], e[:, 0]]; A = np.zeros((n, 17), bool); G = np.zeros((n, 17), bool)
    for i, J in enumerate(T.query_ball_point(q, 1.9)):
        if not J: continue
        w = P[J, :2] - q[i]; u = np.abs(w @ e[i]) < .3; h = P[J, 2] - zz[i]; c = ((w @ nn[i] + 1.7) / .2).astype(int); k = u & (c >= 0) & (c < 17); A[i, c[k & (h > .35) & (h < H + .9)]] = True; G[i, c[k & (np.abs(h) < .35)]] = True
    A |= np.roll(A, 1, 1) | np.roll(A, -1, 1); return float(A.mean(0).max()), float(G.mean())

def front(d, FP):
    """建物の外形がすぐ前後（3 m 以内）にある長さの割合"""
    s = sg.LineString(np.asarray(d['P'], float) + [E0, N0]); n = max(2, int(s.length)); c = 0
    for t in (np.arange(n) + .5) / n * s.length:
        p = np.array(s.interpolate(t).coords[0]); e = np.array(s.interpolate(min(t + .2, s.length)).coords[0]) - np.array(s.interpolate(max(t - .2, 0)).coords[0]); e /= max(np.hypot(*e), 1e-9); m = np.array([-e[1], e[0]]); r = sg.LineString([p - m * 3, p + m * 3]); c += any(FP['p'][i].intersects(r) for i in FP['tree'].query(r))
    return c / n

def cell(a):
    import fences as FE, buildings as BL
    from scipy.spatial import cKDTree
    X, Y = a; f = f'{OUT}/fen/{X}_{Y}.pkl'; o = f'{VD}/{X}_{Y}.json'
    if os.path.exists(o): return a, 'skip'
    L = pickle.load(open(f, 'rb'))['L'] if os.path.exists(f) else []; ix = []; k = 0
    for d in L: n = len(FE.record(d)); ix.append(range(k, k + n)); k += n
    C_ = [i for i, d in enumerate(L) if d['src'] == 'par']; bad = {}
    if C_:
        P = pts(X, Y, 8); T = cKDTree(P[:, :2]); FP = BL._fp(); near = []
        for i in C_:
            d = L[i]; H = float(np.max(d['H'])) + (d.get('zb') or 0)
            if H < 2.6: continue                                             # 低い塀や柵は細くて点群に写りにくいが、写真で見るとほとんど本物。まちがいは、奥の建物の壁を見て高さが上限になった物
            b, g = band(d, P, T)
            if g > .45 and b < (.25 if d['sc'] < .45 else .16): bad[i] = 'none'
            elif d['kind'] == 1 and front(d, FP) > .7: near.append(i)
        del P, T
        if near:
            import facades as F, charts as CH, scaff as SF
            B, W, C = CH.build(X, Y); sc = F.Scene(B, X, Y); img = F.Images(nsd=40, nhd=1)
            for i in near:
                best = None
                for c in C:
                    k = B[c['b']]['rec']['key']
                    if k[:3] != (X, Y, 'f') or k[3] not in ix[i] or c['len'] < 1.2: continue
                    r = SF.depth(c, sc, img, 2.6, F)
                    if r and (best is None or c['area'] * r[1] > best[0]): best = (c['area'] * r[1], r)
                if best is None: bad.update({i: '?'} if L[i]['sc'] < .6 else {}); continue
                q, s, s0, _ = best[1]
                if q >= .6 and (s - s0 >= .03 or q >= 1.2 and s >= .4): bad[i] = f'behind {q:.1f}'
    json.dump(sorted(k for i in bad for k in ix[i]), open(o, 'w')); slim(); return a, len(L), 'fences', len(bad), 'out', sorted(bad.values())[:6]

if __name__ == '__main__':
    from multiprocessing import Pool
    import buildings as BL
    os.makedirs(VD, exist_ok=True); BL._fp(); L = [tuple(map(int, a.split(','))) for a in sys.argv[2:]]
    with Pool(int(sys.argv[1]), maxtasksperchild=6) as p:
        for r in p.imap_unordered(cell, L): print(*r, flush=True)
