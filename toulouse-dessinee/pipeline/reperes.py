"""写真から測った壁（前の版の番号）と、いまの壁の対応。番号は塀や屋根を直すと変わるので、位置・向き・幅・高さの目印（fac/X_Y.sig.npy）で結ぶ。
relie(X, Y, C) → {いまの壁の番号: [(前の番号, 幅の方向のずれ m), …]}（ずれ = 前の壁の左はしが、いまの壁の座標で何 m の所か）"""
import os, pickle, numpy as np
W = os.environ['WORK']

def relie(X, Y, C):
    p = f'{W}/out/fac/{X}_{Y}'
    if not os.path.exists(p + '.sig.npy'): return {}
    A = np.load(p + '.sig.npy'); F = pickle.load(open(p + '.pkl', 'rb')); K = np.array([i for i, v in F.items() if v and i < len(A) and v.get('b')], int); R = {}
    if not len(K): return R
    S = A[K]; M, N, L = S[:, :2].astype(float), S[:, 2:4].astype(float), S[:, 4].astype(float); D = np.c_[-N[:, 1], N[:, 0]]
    for j, c in enumerate(C):
        if c['len'] < .6: continue
        o = []; P = [(s0, s1, np.asarray(a, float)[:2], np.asarray(d, float)[:2], np.asarray(n, float)[:2]) for s0, s1, a, d, n in c['seg']]; mid = c['len'] / 2
        q = next((q for q in P if q[0] - .01 <= mid <= q[1] + .01), P[len(P) // 2]); m0 = q[2] + q[3] * (mid - q[0])
        same = np.flatnonzero((np.abs(M - m0).max(1) < .05) & (np.abs(L - c['len']) < .05) & (np.abs(N - q[4]).max(1) < .03))
        if len(same):                                                              # 形の変わっていない壁
            z = [abs(S[k, 5] - c['z0']) + abs(S[k, 6] - c['z1']) for k in same]; R[j] = [(int(K[same[int(np.argmin(z))]]), 0.)]; continue
        for s0, s1, a, d, n in P:
            w = s1 - s0
            if w < .4: continue
            t = (M - a) @ d; h = (M - a) @ n; ok = np.flatnonzero((N @ n > .97) & (np.abs(h) < 1.3) & (t + L / 2 > .3) & (t - L / 2 < w - .3) & (S[:, 6] > c['z0'] + .5) & (S[:, 5] < c['z1'] - .5))
            for k in ok: o.append((abs(h[k]) + .3 * abs(L[k] - c['len']) / max(L[k], 1), int(K[k]), float(s0 + t[k] - L[k] / 2), float(L[k])))
        if o:
            o.sort(); R[j] = []; u = []                                             # 近い面から。同じ範囲が 2 度入らないように
            for e, k, f, l in o:
                if any(k == r[0] for r in R[j]): continue
                R[j].append((k, f))
    return R

def porte(OU, R, C):
    """前の番号の測定値（ouvertures.py）を、いまの番号と座標に移す"""
    N = {}
    for j, r in R.items():
        L = C[j]['len']; S = []
        for k, f in r:
            o = OU.get(str(k))
            if not o: continue
            w = o['s'][0] / 48.; a, b = max(0., f), min(L, f + w)
            if b - a < .3 * min(L, w) and b - a < 2.: continue
            S.append((b - a, f, o))
        if not S: continue
        if len(S) == 1 and abs(S[0][1]) < 1e-6: N[j] = S[0][2]; continue
        S.sort(key=lambda q: -q[0] * q[2]['q']); q0 = sum(s[0] * s[2]['q'] for s in S); t = sum(s[0] for s in S); O = []; pris = []
        for w, f, o in S:
            for d in o['o']:
                e = [d[0], d[1] + f, d[2], d[3] + f, *d[4:]]; m = (e[1] + e[3]) / 2
                if not 0 < m < L or any(a < m < b for a, b in pris): continue
                O.append(e)
            pris.append((f, f + o['s'][0] / 48.))
        N[j] = dict(s=S[0][2]['s'], o=O, c=S[0][2]['c'], q=q0 / t * min(1., t / L), m=min(1., sum(s[0] * s[2]['m'] for s in S) / t + max(0., 1 - t / L)))
    return N
