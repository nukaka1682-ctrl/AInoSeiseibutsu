"""いまの写真では無くなっている塀・柵を外す: 塀の足元（地面から .15〜.8 m）の点を近くの写真に映し、ほとんどの写真で「地面」が見えているなら、そこに塀は無い。
使い方: python3 fengone.py <並列> <X,Y> …  → $OUT/fgone/X_Y.json {記録の番号: [地面の割合, 塀・柵・建物の割合, 写真の数, 最後の日, 長さ, 高さ, x, y, 種類]}。charts.load_cells が hit() で読む"""
import sys, os, json, pickle, math
for k in ('OMP_NUM_THREADS', 'OPENBLAS_NUM_THREADS'): os.environ.setdefault(k, '1')
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import numpy as np, shapely
from common import *
GD = OUT + '/fgone'; _D = {}
GONE = [(538.1, 187.1)]                                                                      # 写真で確かめた、もう無い塀（真ん中の位置）

def out(L):
    """同じ場所の記録（下の壁と、その上の柵）をまとめて判定する。L = [(値, 種類), …]"""
    g, w, n = np.mean([v[0] for v, _ in L]), np.mean([v[1] for v, _ in L]), max(v[2] for v, _ in L); K = {k for _, k in L}; H = max(v[5] for v, _ in L)
    if any(k == 1 and v[5] >= .4 and v[0] >= .88 and v[1] <= .12 for v, k in L): return True     # 足元の壁がはっきり無い
    if K == {2}: return bool(g >= .9 and w <= .05 and n >= 3)
    return bool(g >= .9 and w <= .05) if H < .35 else bool(g >= .7 and w <= .23 and n >= 2 or g >= .88 and w <= .12)

def load(X, Y):
    """外す記録の番号"""
    f = f'{GD}/{X}_{Y}.json'; J = json.load(open(f)) if os.path.exists(f) else {}; q = {}
    for k, v in J.items(): q.setdefault((v[6], v[7]), []).append((k, v))
    return {int(k) for L in q.values() if out([(v[:8], v[8]) for _, v in L]) for k, _ in L}

def hit(r):
    """この塀を外すか（charts.load_cells から）"""
    if r.get('id') != -4: return False
    X, Y, _, k = r['key']; b = shapely.from_wkb(r['poly']).centroid
    if any(abs(b.x - E0 - x) < 2.5 and abs(b.y - N0 - y) < 2.5 for x, y in GONE): return True
    if (X, Y) not in _D: _D[X, Y] = load(X, Y)
    return k in _D[X, Y]

def cell(a):
    import charts as CH, ghosts as GH, votes, fences as FE
    X, Y = a; f = f'{OUT}/fen/{X}_{Y}.pkl'; o = f'{GD}/{X}_{Y}.json'; R = {}; L = pickle.load(open(f, 'rb'))['L'] if os.path.exists(f) else []
    if L:
        V = votes.Votes(X, Y, GH._tab([b for b in CH.load_cells(X, Y, fen=False)], set()), m=18, n=40); k = 0
        for d in L:
            P = np.asarray(d['P'], float); l = np.hypot(*np.diff(P, axis=0).T); z = np.asarray(d['z'], float); H = np.asarray(d['H'], float); zb = d.get('zb') or 0.; k0 = 0; n = len(P) - 1
            for _ in range(len(FE.record(d))):                                                  # record() と同じ切り方
                k1 = k0 + 1
                while k1 < n and l[k0:k1 + 1].sum() <= 42: k1 += 1
                if V.on and d.get('kind') in (1, 2): v = look(V, P[k0:k1 + 1], z[k0:k1], H[k0:k1], zb); R.update({str(k): v + [int(d['kind'])]} if v else {})
                k += 1; k0 = k1
    json.dump(R, open(o, 'w')); return a, len(L), 'lines', len(load(X, Y)), 'gone'

def look(V, P, z, H, zb):
    T = []; S = np.r_[0, np.cumsum(np.hypot(*np.diff(P, axis=0).T))]; L = S[-1]
    if L < .6: return None
    n = max(1, int(round(L / 4))); q = {}
    for c in range(n):                                                                       # 4 m ごとに、よく見える写真で数える
        s = (c + (np.arange(9) + .5) / 9) / n * L; i = np.clip(np.searchsorted(S, s, 'right') - 1, 0, len(z) - 1); t = (s - S[i]) / np.maximum(S[i + 1] - S[i], 1e-6); p = P[i] + (P[i + 1] - P[i]) * t[:, None]; z0 = z[i, 0] + (z[i, 1] - z[i, 0]) * t + zb; h = H[i]
        pts = np.concatenate([np.c_[p, z0 + np.minimum(u, h * v)] for u, v in ((.18, .3), (.35, .45), (.55, .65), (.75, .85))])
        for day, e, g in V.labels(pts, rmax=15., rmin=1.6, kmax=6):
            m = g[(g < 19)]; m = m[~np.isin(m, (11, 12, 13, 14, 15, 16, 17, 18))]
            if len(m) < .45 * len(g): continue
            q.setdefault(c, []).append((day, np.isin(m, (0, 1, 9)).mean(), np.isin(m, (2, 3, 4)).mean(), (1 + 2 * (day >= '2025')) / (3 + e)))
    if not q: return None
    G = [np.average([(a, b) for _, a, b, _ in v], axis=0, weights=[w for *_, w in v]) for v in q.values()]
    if len(q) < .5 * n: return None
    m = np.median(np.array(G), 0); c = (P[0] + P[-1]) / 2; return [round(float(m[0]), 2), round(float(m[1]), 2), int(np.median([len(v) for v in q.values()])), max(d for v in q.values() for d, *_ in v), round(float(L), 1), round(float(np.median(H) + zb), 2), round(float(c[0]), 1), round(float(c[1]), 1)]

def safe(a):
    try: return cell(a)
    except Exception as e:
        import traceback; traceback.print_exc(); return a, 'ERR', repr(e)[:200]

if __name__ == '__main__':
    from multiprocessing import Pool
    os.makedirs(GD, exist_ok=True); L = [tuple(map(int, a.split(','))) for a in sys.argv[2:]]
    with Pool(int(sys.argv[1]), maxtasksperchild=8) as p:
        for r in p.imap_unordered(safe, L): print(*r, flush=True)
