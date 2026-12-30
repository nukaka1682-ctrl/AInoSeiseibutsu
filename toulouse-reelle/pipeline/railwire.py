"""鉄道の架線を、LiDAR の点から起こす: 線路ごとの電線（吊り線は実測の高さと位置、その下に電車の触れる線）と、線路をまたぐ門の形の柱。
使い方: python3 railwire.py <並列> [X,Y …]   出力 $OUT/rwire/X_Y.json : [[太さ（半径 mm）, [x, y, z], …], …]（ゲームの座標、z は標高 − H0）"""
import os, sys, json, math, numpy as np, shapely
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import *
from scipy.spatial import cKDTree
_C = {}
def tracks():
    if 't' not in _C:
        J = json.load(open(f'{RAW}/vec/osm_ways.json'))['elements']; _C['t'] = [(shapely.LineString([np.subtract(to_l93(g['lon'], g['lat']), (E0, N0)) for g in e['geometry']]), e['tags']) for e in J if e.get('tags', {}).get('railway') == 'rail' and e.get('geometry')]
    return _C['t']

def points(X, Y, m, U):
    from laspy.copc import CopcReader, Bounds
    P = []
    for kx in range(int((X - m) // 1000), int((X + 250 + m) // 1000) + 1):
        for ky in range(int((Y - m) // 1000), int((Y + 250 + m) // 1000) + 1):
            f = lidar_path(kx * 1000 + 1, ky * 1000 + 1)
            if not os.path.exists(f): continue
            a, b = np.maximum([X - m, Y - m], [kx * 1000, ky * 1000]), np.minimum([X + 250 + m, Y + 250 + m], [kx * 1000 + 1000, ky * 1000 + 1000])
            q = CopcReader.open(f).query(Bounds(mins=a.astype(float), maxs=b.astype(float))); c = np.asarray(q.classification); k = np.isin(c, (1, 64, 65, 66)); P.append(np.c_[np.asarray(q.x)[k] - E0, np.asarray(q.y)[k] - N0, np.asarray(q.z)[k] - H0])
    P = np.concatenate(P) if P else np.zeros((0, 3)); return P[shapely.distance(shapely.points(P[:, :2]), U) < 14.] if len(P) else P

def cell(X, Y, m=40):
    b = shapely.box(X - E0 - m, Y - N0 - m, X - E0 + 250 + m, Y - N0 + 250 + m); T = [(g.intersection(b), t) for g, t in tracks() if g.intersects(b)]; E = [g for g, t in T if t.get('electrified') == 'contact_line' and not t.get('tunnel')]
    if not E: return []
    import tramway as TW
    U = shapely.union_all(E); P = points(X, Y, m, U)
    if len(P) < 30: return []
    lv = TW.level(X, Y, m + 2 + (m % 2)); h = P[:, 2] - lv(P[:, :2]); k = (h > 4.4) & (h < 13.); P, h = P[k], h[k]; inn = lambda p: 0 <= p[0] + E0 - X < 250 and 0 <= p[1] + N0 - Y < 250; out = []
    L = shapely.line_merge(U); L = [g for g in getattr(L, 'geoms', [L]) if g.length > 5]; t = cKDTree(P[:, :2]); q = shapely.points(P[:, :2])
    D = np.array([shapely.distance(q, g) for g in L]); n = D.argmin(0); S = np.zeros(len(P)); d = np.zeros((len(P), 2))
    for i, g in enumerate(L):
        k = n == i
        if k.any(): S[k] = shapely.line_locate_point(g, q[k]); a, e = [shapely.get_coordinates(shapely.line_interpolate_point(g, np.clip(S[k] + v, 0, g.length))) for v in (-1, 1)]; d[k] = (e - a) / np.maximum(np.hypot(*(e - a).T), 1e-6)[:, None]
    # 点ごとに、まわり 1.3 m の並ぶ向き: 線路と同じ向きなら電線、横切る向きなら門の形の柱
    o = np.zeros(len(P))                                                                       # 正: 横切る、負: 線路に沿う
    for i, w in enumerate(t.query_ball_point(P[:, :2], 1.3)):
        if len(w) < 4: continue
        v = P[w, :2] - P[w, :2].mean(0); e, V = np.linalg.eigh(v.T @ v); c = abs(V[:, 1] @ d[i])
        if e[1] > 6 * e[0]: o[i] = 1 if c < .5 else -1 if c > .86 else 0
    c = o > 0
    if c.sum() > 8:                                                                            # 横切る点のかたまり → 梁
        I = np.flatnonzero(c); tt = cKDTree(P[I, :2]); lab = np.full(len(I), -1); nl = 0
        for s in range(len(I)):
            if lab[s] >= 0: continue
            st = [s]; lab[s] = nl
            while st:
                a = st.pop()
                for e in tt.query_ball_point(P[I[a], :2], 1.6):
                    if lab[e] < 0 and abs(P[I[e], 2] - P[I[a], 2]) < 1.2: lab[e] = nl; st.append(e)
            nl += 1
        G = []
        for l in range(nl):
            Q = P[I[lab == l]]
            if len(Q) < 8: continue
            c0 = Q[:, :2].mean(0); e, V = np.linalg.eigh((Q[:, :2] - c0).T @ (Q[:, :2] - c0)); s = (Q[:, :2] - c0) @ V[:, 1]; w = np.abs((Q[:, :2] - c0) @ V[:, 0])
            if np.ptp(s) > 1.5 and np.percentile(w, 80) < .75: G.append(Q)
        def axis(Q): c0 = Q[:, :2].mean(0); e, V = np.linalg.eigh((Q[:, :2] - c0).T @ (Q[:, :2] - c0)); s = (Q[:, :2] - c0) @ V[:, 1]; a, z = np.percentile(s, [.5, 99.5]); return c0, V[:, 1], V[:, 0], a, z, np.abs((Q[:, :2] - c0) @ V[:, 0]), float(np.percentile(Q[:, 2], 85))
        go = True
        while go:                                                                              # 電線と交わる所で切れた梁を、つなぎ直す
            go = False; G.sort(key=len, reverse=True)
            for i in range(len(G)):
                A = axis(G[i])
                for j in range(i + 1, len(G)):
                    B = axis(G[j]); r = np.array([B[0] + B[1] * B[3], B[0] + B[1] * B[4]]) - A[0]; s, w = r @ A[1], r @ A[2]
                    if A[4] - A[3] > 2.5 and np.abs(w).max() < .8 and abs(A[6] - B[6]) < 1. and max(s.min() - A[4], A[3] - s.max()) < 6.: G[i] = np.concatenate([G[i], G[j]]); del G[j]; go = True; break
                if go: break
        for Q in G:
            c0, v, nv, a, z, w, zt = axis(Q); k = np.abs((P[:, :2] - c0) @ nv) < .55; k &= np.abs(P[:, 2] - zt) < .8; s = np.sort((P[k, :2] - c0) @ v)       # 端は、同じ線の上の点が続く所まで
            for _ in range(20):
                e = s[(s > z) & (s < z + 1.6)]; f = s[(s < a) & (s > a - 1.6)]
                if not len(e) and not len(f): break
                z, a = max([z, *e]), min([a, *f])
            if z - a < 3.5 or len(Q) < 12: continue
            wd = float(np.clip(np.percentile(w, 85), .10, .45)); A, B = c0 + v * a, c0 + v * z
            if not inn((A + B) / 2): continue
            g0, g1 = lv(np.array([A, B])); dp = .55 if z - a > 9 else .28
            for sd in ((-1, 1) if wd > .22 else (0,)):                                         # 梁: 上と下の材と、ななめの材
                f = nv * wd * sd; out.append([38, [*(A + f), zt], [*(B + f), zt]]); out.append([38, [*(A + f), zt - dp], [*(B + f), zt - dp]]); K = max(2, int((z - a) / (dp * 1.7)))
                out.append([16, *[[*(A + f + (B - A) * i / K), zt - (dp if i % 2 else 0)] for i in range(K + 1)]])
            ft = [U.distance(shapely.Point(p)) for p in (A, B)]
            for p, g, e, o_ in ((A, g0, ft[0], ft[1]), (B, g1, ft[1], ft[0])):                    # 足: 線路の上には立たない。短いものは、線路から遠い端だけ（腕の形）
                if zt - g > 4 and e > 1.5 and (z - a > 8 or e > o_): out.append([95 if z - a > 9 else 70, [*p, float(g)], [*p, zt + .2]])
    for i, g in enumerate(L):                                                                  # 線路ごとの電線
        k = (D[i] < 1.7) & (o < 0) & (h < 9.5); N = max(1, round(g.length / 9.)); s = np.linspace(0, g.length, N + 1); R = shapely.get_coordinates(shapely.line_interpolate_point(g, s)); a, e = [shapely.get_coordinates(shapely.line_interpolate_point(g, np.clip(s + v, 0, g.length))) for v in (-1, 1)]; v = (e - a) / np.maximum(np.hypot(*(e - a).T), 1e-6)[:, None]; nn = np.c_[-v[:, 1], v[:, 0]]; zr = lv(R); zr = np.convolve(np.pad(zr, 2, mode='edge'), np.ones(5) / 5, 'valid'); Z, O = np.full(N + 1, np.nan), np.full(N + 1, np.nan)
        if k.sum() < 12: continue
        ps = shapely.line_locate_point(g, q[k]); pp = P[k]; off = None
        for a in range(N + 1):
            w = np.abs(ps - s[a]) < 5.
            if w.sum() >= 3: Z[a] = np.median(pp[w, 2]); O[a] = np.median((pp[w, :2] - R[a]) @ nn[a])
        ok = np.isfinite(Z)
        if ok.sum() < 2: continue
        x = np.arange(N + 1); far = np.abs(x[:, None] - x[ok][None]).min(1) <= 5; Z = np.interp(x, x[ok], Z[ok]); O = np.interp(x, x[ok], O[ok]); M = R + nn * O[:, None]; Z = np.maximum(Z, zr + 5.7)
        for a in range(N):
            if far[a] and far[a + 1] and inn((M[a] + M[a + 1]) / 2):
                c0, c1 = min(zr[a] + 5.6, Z[a] - .15), min(zr[a + 1] + 5.6, Z[a + 1] - .15); out.append([7, [*M[a], Z[a]], [*M[a + 1], Z[a + 1]]]); out.append([6, [*M[a], c0], [*M[a + 1], c1]]); out.append([3, [*M[a], Z[a]], [*M[a], c0]])
    return [[w[0]] + [[round(float(v), 2) for v in p] for p in w[1:]] for w in out]

def run(a):
    X, Y = a; p = f'{OUT}/rwire/{X}_{Y}.json'
    if os.path.exists(p): return a, 0
    r = cell(X, Y); json.dump(r, open(p + '.tmp', 'w'), separators=(',', ':')); os.replace(p + '.tmp', p); return a, len(r)

if __name__ == '__main__':
    from multiprocessing import Pool
    import fetch_ortho as FO
    os.makedirs(OUT + '/rwire', exist_ok=True); L = [tuple(map(int, a.split(','))) for a in sys.argv[2:]]
    if not L: U = shapely.union_all([g for g, t in tracks() if t.get('electrified') == 'contact_line' and not t.get('tunnel')]); L = [c for c in FO.cells(573886, 6279052, 5000) if U.distance(shapely.box(c[0] - E0, c[1] - N0, c[0] - E0 + 250, c[1] - N0 + 250)) < 14]; print(len(L), 'cells', flush=True)
    with Pool(int(sys.argv[1])) as p:
        for r in p.imap_unordered(run, L): print(*r, flush=True)
