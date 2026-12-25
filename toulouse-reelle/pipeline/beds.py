"""点群（2022 年）のあとに植えられた物を、いまの 360° 写真から見つける: 花壇・植えこみ（低い緑）と、若い木。
.5 m の升目ごとに、地面からの高さ別の点を近くの写真に映して「木・草」の割合を数え、いくつもの向きから緑に見える所を残す。点群にもともと緑がある所は除く。
使い方: python3 beds.py <並列> [prune] X,Y …   → $OUT/bed/X_Y.json（trees.py と同じ形。種類 7 = 花壇、1 = 若い木）。prune: できている升目の若い木だけ確かめなおす"""
import sys, os, json, math, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import numpy as np, cv2, shapely
from common import *
from civil import nn_fill
H_ = np.array([0., .25, .5, .8, 1.15, 1.6, 2.2, 2.9, 3.7, 4.6, 5.6, 6.8]); R1 = 14.; RES = .5

def votes3(X, Y, V, zg, skip):
    """升目 × 高さごとの、緑の割合 (L, 500, 500)、重み、見た向きの数"""
    import panolib as PL
    n = zg.shape[0]; S = np.zeros((len(H_), n * n), np.float32); W = np.zeros_like(S); A = np.zeros(n * n, np.uint16); G = np.zeros(n * n, np.float32); Q = np.full(n * n, 99., np.float32); x = X - E0 + (np.arange(n) + .5) * RES; y = Y + 250 - N0 - (np.arange(n) + .5) * RES; r = int(R1 / RES) + 1; dj, di = np.meshgrid(np.arange(-r, r + 1), np.arange(-r, r + 1)); dd = np.hypot(dj, di) * RES; k = (dd < R1) & (dd > 1.7); dj, di = dj[k], di[k]
    for j in range(len(V.C)):
        c = V.C[j]; j0, i0 = int((c[0] - x[0]) / RES + .5), int((y[0] - c[1]) / RES + .5); jj, ii = j0 + dj, i0 + di; q = (jj >= 0) & (jj < n) & (ii >= 0) & (ii < n); jj, ii = jj[q], ii[q]; q = ~skip[ii, jj]; jj, ii = jj[q], ii[q]
        if not len(ii): continue
        z = zg[ii, jj]; P = np.stack([x[jj], y[ii]], -1); T = np.c_[P, z + 1.]; b = V.scene.blocked(np.repeat(c[None], len(T), 0), T, eps=.4); jj, ii, P, z = jj[~b], ii[~b], P[~b], z[~b]
        if not len(ii): continue
        a = V.seg(j); d = np.hypot(*(P - c[:2]).T); w = 1 / (1 + (d / 6) ** 2); o = ii * n + jj; az = np.degrees(np.arctan2(P[:, 0] - c[0], P[:, 1] - c[1])) % 360; A[o] |= (1 << (az // 30).astype(np.uint16)).astype(np.uint16); Q[o] = np.minimum(Q[o], d)
        for l, h in enumerate(H_):
            u = (np.c_[P, z + h] - c) @ V.R[j]; v = np.linalg.norm(u, axis=1); g = a[np.clip(((.5 - np.arcsin(np.clip(u[:, 2] / v, -1, 1)) / np.pi) * PL.SEG_W / 2).astype(int), 0, PL.SEG_W // 2 - 1), ((np.arctan2(u[:, 0], u[:, 1]) / (2 * np.pi) + .5) * PL.SEG_W).astype(int) % PL.SEG_W]
            t = np.where(g == 8, 1., np.where((g == 9) & (h < 1.), .9, 0.)); f = np.where(g > 18, 0, np.where((g >= 11) | (g == 5), .35, 1.)) * w; S[l, o] += (t * f).astype(np.float32); W[l, o] += f.astype(np.float32)
            if l == 2: G[o] += ((g == 8) * f).astype(np.float32)
    B = np.array([bin(i).count('1') for i in range(4096)], np.uint8); return (S / np.maximum(W, 1e-6)).reshape(-1, n, n), W.reshape(-1, n, n), B[A].reshape(n, n), (G / np.maximum(W[2], 1e-6)).reshape(n, n), Q.reshape(n, n)

def setup(X, Y):
    import charts as CH, ghosts as GH, votes
    B = CH.load_cells(X, Y, fen=False); V = votes.Votes(X, Y, GH._tab(B, set()), m=15, n=30); g = ras_window('gnd', X, Y, X + 250, Y + 250) - H0; n = g.shape[0]; bl = np.zeros((n, n), np.uint8)
    for b in B:
        p = b['poly']; p = shapely.from_wkb(p) if isinstance(p, bytes) else p
        for q in getattr(p, 'geoms', [p]):
            if q.geom_type == 'Polygon': cv2.fillPoly(bl, [np.round((np.array(q.exterior.coords)[:, :2] - [X, Y]) * [1, -1] / RES + [0, 250 / RES] - .5).astype(np.int32)], 1)
    zg = nn_fill(g).astype(np.float32); low = [ras_window(k, X, Y, X + 250, Y + 250) for k in ('vlo', 'veg')]; low = [v if v.shape[0] == n else np.fmax(np.fmax(v[::2, ::2], v[1::2, ::2]), np.fmax(v[::2, 1::2], v[1::2, 1::2])) for v in low]; low = [np.isfinite(v) & (v - H0 - zg > t) for v, t in zip(low, (.3, 1.))]; return V, zg, bl > 0, low

def unvint(t):
    import base64; o = []; v = k = a = 0
    for c in base64.b64decode(t):
        v |= (c & 127) << k; k += 7
        if not c & 128: a += v; o.append(a); v = k = 0
    return np.array(o, np.int64)

def drawn(X, Y, zg, top=1.7):
    """点群からの緑（trees.py）のうち、地面から top m より下にもう描かれている所。高い木の枝の下は、空いているとみなす"""
    n = zg.shape[0]; m = np.zeros((n, n), bool)
    for u in (-250, 0, 250):
        for v in (-250, 0, 250):
            f = f'{OUT}/tree/{X + u}_{Y + v}.json'
            if not os.path.exists(f): continue
            for q in json.load(open(f)):
                vs, lo, D = q[6] / 100, q[7], q[8]
                if (lo[0] + D[0]) * vs < X or lo[0] * vs > X + 250 or (lo[1] + D[1]) * vs < Y or lo[1] * vs > Y + 250: continue
                i = unvint(q[9]); z = (i // (D[0] * D[1]) + lo[2]) * vs - H0; w = i % (D[0] * D[1]); x, y = (w % D[0] + lo[0] + .5) * vs, (w // D[0] + lo[1] + .5) * vs; a, b = ((Y + 250 - y) / RES).astype(int), ((x - X) / RES).astype(int); k = (a >= 0) & (b >= 0) & (a < n) & (b < n); a, b, z = a[k], b[k], z[k]; k = z < zg[a, b] + top; m[a[k], b[k]] = True
    return m

def blob(m, lo): k, lab, st, cen = cv2.connectedComponentsWithStats(m.astype(np.uint8), connectivity=4); return [(lab == i, st[i, 4] * RES * RES) for i in range(1, k) if st[i, 4] * RES * RES >= lo]

def ndvi(X, Y, n=500):
    """新しい航空写真（赤外）の緑の強さ"""
    import trees as TR; I = TR.ortho('irc', X, Y, 0, .2).astype(np.float32); v = (I[..., 2] - I[..., 1]) / np.maximum(I[..., 2] + I[..., 1], 1.); return cv2.resize(v, (n, n), interpolation=cv2.INTER_AREA)

def find(X, Y, V, zg, bl, low, dbg=None):
    """花壇 [[升目の (i, j) と高さ], …] と、若い木 [[x, y, 下枝, 高さ, 半径, 写真の向きの数], …]"""
    S, W, A, G, Q = votes3(X, Y, V, zg, bl); ND = ndvi(X, Y); S = np.stack([cv2.blur(np.nan_to_num(q * (w > .15)), (3, 3)) / np.maximum(cv2.blur((w > .15).astype(np.float32), (3, 3)), .3) for q, w in zip(S, W)]); old = cv2.dilate(drawn(X, Y, zg).astype(np.uint8), np.ones((3, 3), np.uint8)) > 0; see = (W[2] > .3) & (A >= 2) & ~bl
    B = []; m = (S[2] > .55) & (S[1] > .55) & see & ~old; m = cv2.morphologyEx(m.astype(np.uint8), cv2.MORPH_OPEN, np.ones((3, 3), np.uint8)) > 0
    for q, a in blob(m, 2.):
        flat = float((S[0][q] < .35).mean()); nv = float(np.median(A[q])); hs = [float((S[l][q] > .5).mean()) for l in range(6)]
        top = np.full(q.shape, 0., np.float32); go = q.copy()
        for l in range(1, 7): go &= S[l] > .5; top[go] = H_[l]
        top = np.where(low[1], np.minimum(top, .5), top)                                       # 高い木の下: 上の方の緑は奥の枝かもしれないので、低いつた・下草とみなす
        B.append((q, a, flat, nv, hs, cv2.GaussianBlur(top, (0, 0), .8) * q, round(float(G[q].mean()), 2), round(float(np.median(ND[q])), 2), round(float(Q[q].min()), 1), round(float(np.median(S[2][q])), 2)))
    T = []; U = S[6:9].mean(0) * (W[7] > .25) * (A >= 3) * ~cv2.dilate(low[1].astype(np.uint8), np.ones((5, 5), np.uint8)).astype(bool); vis = (W[7] > .25) & ~bl; wall = cv2.distanceTransform((~bl).astype(np.uint8), cv2.DIST_L2, 5) * RES; U_ = S[6:9].mean(0); far = cv2.distanceTransform((~low[1]).astype(np.uint8), cv2.DIST_L2, 5) * RES
    for q, a in blob(U > .72, .7):
        if a > 40: continue
        i, j = np.nonzero(q); w = U[i, j]; ci, cj = float((i * w).sum() / w.sum()), float((j * w).sum() / w.sum()); r = math.sqrt(a / math.pi); d = cv2.distanceTransform((~q).astype(np.uint8), cv2.DIST_L2, 5) * RES; k = (d > .9) & (d < 2.6) & vis; ring = float(U_[k].mean()) if k.sum() > 8 else 1.; hi = float((U_[k] > .6).mean()) if k.sum() > 8 else 1.; low_ = float(np.mean([(S[l][q] > .5).mean() for l in (1, 2, 3)]))
        T.append([cj, ci, a, float(w.max()), float(np.median(A[q])), [round(float(S[l][q].mean()), 2) for l in range(len(H_))], round(ring, 2), round(hi, 2), round(float(wall[int(ci), int(cj)]), 1), round(float(k.sum() / max(1, ((d > .9) & (d < 2.6)).sum())), 2), round(low_, 2), round(float(far[int(ci), int(cj)]), 1)])
    if dbg is not None: dbg.update(S=S, W=W, A=A, old=old, U=U)
    return B, T

def keep_bed(b):
    q, a, flat, nv, hs, top, g8, nd, near, s2 = b
    return flat <= .1 and (g8 >= .3 or near <= 6 and nd < .1) and not (near > 8.5 and nv <= 2 and a > 10 and hs[5] > .9)

def keep_tree(t):
    j, i, a, w, nv, p, ring, hi, wl, vs, lo, od = t
    return ring < .5 and hi < .3 and wl > .8 and (lo >= .5 or od > 6 and (w >= .83 or a >= 2))

def beside(V, x, y, z):
    """若い木の候補を、写真ごとに「木の所」と「左右 3 m」で見くらべる → (木の所の緑, 左右の緑, 写真の数, 左右より緑が濃い写真の数, その向きの広がり [度])。遠くの大木を見まちがえた物は、左右も緑になる"""
    import panolib as PL
    o = []; p = np.array([x, y]); r = np.hypot(*(np.array(V.C)[:, :2] - p).T)
    for j in np.nonzero((r < 15) & (r > 2.2))[0]:
        c = V.C[j]; e = (p - c[:2]) / r[j]; n = np.array([-e[1], e[0]]); f = []
        if V.scene.blocked(c[None], np.array([[x, y, z + 2.6]]), eps=.5)[0]: continue
        a = V.seg(j)
        for off in ((-.3, 0, .3), (-3.4, -2.9, -2.4), (2.4, 2.9, 3.4)):
            u = (np.array([[*(p + n * q), z + w] for q in off for w in (2.6, 3.2, 3.8)]) - c) @ V.R[j]; l = np.linalg.norm(u, axis=1); g = a[np.clip(((.5 - np.arcsin(u[:, 2] / l) / np.pi) * PL.SEG_W / 2).astype(int), 0, PL.SEG_W // 2 - 1), ((np.arctan2(u[:, 0], u[:, 1]) / (2 * np.pi) + .5) * PL.SEG_W).astype(int) % PL.SEG_W]; k = g < 19; f.append((g[k] == 8).mean() if k.sum() > 3 else np.nan)
        if np.isfinite(f).all(): o.append((*f, 1 / (1 + (r[j] / 7) ** 2), np.degrees(np.arctan2(*e)) % 180))
    if not o: return 0., 1., 0, 0, 0.
    A = np.array(o); s = (A[:, 1] + A[:, 2]) / 2; g = A[:, 0] - s > .4; z_ = A[g, 4]; return float(np.average(A[:, 0], weights=A[:, 3])), float(np.average(s, weights=A[:, 3])), len(A), int(g.sum()), max([min(abs(a - b), 180 - abs(a - b)) for a in z_ for b in z_], default=0.)

def true_trees(V, L):
    """L = [(x, y, z), …]（原点からの m）→ 残す番号。はっきりした木と、その 16 m 以内に並ぶ少し弱い木"""
    B = [beside(V, *q) for q in L]; st = [a >= .85 and g >= 2 and g >= .6 * n and w >= 45 for a, s, n, g, w in B]
    return [i for i, (a, s, n, g, w) in enumerate(B) if st[i] or a >= .77 and g >= 1 and s <= .6 and any(st[k] and np.hypot(L[k][0] - L[i][0], L[k][1] - L[i][1]) < 16 for k in range(len(L)))]

def tint(V, P, z):
    """近くの写真に写った葉の色（明るさは決まった値にそろえ、色あいだけ半分まぜる）"""
    import panolib as PL
    base = np.float64([92, 110, 62]); i = np.array(V.t.query_ball_point(P.mean(0), 14.), int); c = []
    for j in sorted(i, key=lambda j: np.hypot(*(V.C[j, :2] - P.mean(0))))[:5]:
        I = cv2.imread(PL.get_pano(V.M['M'][V.M['idx'][V.id[j]]], 'sd')); u = (np.c_[P, z] - V.C[j]) @ V.R[j]; l = np.linalg.norm(u, axis=1); y, x = .5 - np.arcsin(np.clip(u[:, 2] / l, -1, 1)) / np.pi, np.arctan2(u[:, 0], u[:, 1]) / (2 * np.pi) + .5; g = V.seg(j)[np.clip((y * PL.SEG_W / 2).astype(int), 0, PL.SEG_W // 2 - 1), (x * PL.SEG_W).astype(int) % PL.SEG_W]; k = np.isin(g, (8, 9))
        if I is None or k.sum() < 4: continue
        v = I[np.clip((y[k] * I.shape[0]).astype(int), 0, I.shape[0] - 1), (x[k] * I.shape[1]).astype(int) % I.shape[1]][:, ::-1].astype(np.float64); v = v[(v.max(1) < 245) & (v.max(1) > 25)]
        if len(v) > 3: v = np.median(v, 0); c.append(v / v.mean())
    if not c: return base
    c = np.median(np.array(c), 0) * base.mean(); c = base * .5 + c * .5; return c if c[1] >= c[0] * .97 and c[1] > c[2] else base

def entry(kind, P, vs, root, h, trunk, col):
    """点 P（L93 と標高、m）→ trees.py と同じ形の 1 本"""
    import trees as TR
    I = np.floor(P * 100 / vs + 1e-6).astype(np.int64); lo = I.min(0); D = I.max(0) - lo + 1; i = np.unique(((I[:, 2] - lo[2]) * D[1] + I[:, 1] - lo[1]) * D[0] + I[:, 0] - lo[0]); return [kind, round(float(root[0]), 2), round(float(root[1]), 2), round(float(root[2]), 2), round(float(h), 2), trunk, vs, [int(v) for v in lo], [int(v) for v in D], TR.vint(np.diff(i, prepend=0)), [int(np.clip(v, 0, 255)) for v in col]]

def cell(X, Y):
    V, zg, bl, low = setup(X, Y); o = []
    if not V.on: return o
    B, T = find(X, Y, V, zg, bl, low); g = np.random.default_rng(X * 7 + Y); vs = 25; K = 2
    for b in filter(keep_bed, B):
        q, top = b[0], b[5]; i, j = np.nonzero(q); i0, i1, j0, j1 = i.min() - 1, i.max() + 2, j.min() - 1, j.max() + 2; i0, j0 = max(i0, 0), max(j0, 0); m = q[i0:i1, j0:j1].astype(np.float32); t = np.where(q, np.maximum(top, .3), 0)[i0:i1, j0:j1].astype(np.float32); sz = (m.shape[1] * K, m.shape[0] * K); M = cv2.resize(m, sz, interpolation=cv2.INTER_LINEAR); H = cv2.resize(cv2.dilate(t, np.ones((3, 3), np.uint8)) * (1 - m) + t, sz, interpolation=cv2.INTER_LINEAR); G = cv2.resize(zg[i0:i1, j0:j1], sz, interpolation=cv2.INTER_LINEAR); M = M + g.normal(0, .12, M.shape) > .5; H = np.clip(H * g.uniform(.8, 1.18, H.shape) + .12, .25, 2.2)
        ii, jj = np.nonzero(M); x, y = X + (j0 + (jj + .5) / K) * RES, Y + 250 - (i0 + (ii + .5) / K) * RES; c = tint(V, np.c_[x - E0, y - N0][::7], (G[ii, jj] + H[ii, jj] * .6)[::7])
        for bx in np.unique(np.c_[x // 8, y // 8], axis=0):                                    # 8 m の区画ごとに 1 つ
            k = (x // 8 == bx[0]) & (y // 8 == bx[1]); P = []
            for l in range(int(2.2 / .25) + 1): v = k & (H[ii, jj] > (l + .45) * .25) & (g.random(len(x)) < .93); P.append(np.c_[x[v], y[v], G[ii, jj][v] + H0 + (l + .5) * .25])
            P = np.concatenate(P)
            if len(P) >= 4: o.append(entry(7, P, vs, (x[k].mean(), y[k].mean(), float(G[ii, jj][k].mean()) + H0), float(np.percentile(P[:, 2], 98) - G[ii, jj][k].mean() - H0) + .12, 2, c + g.integers(-8, 9)))
    n = 0; T = list(filter(keep_tree, T)); T = [T[i] for i in true_trees(V, [(X + (t[0] + .5) * RES - E0, Y + 250 - (t[1] + .5) * RES - N0, float(zg[int(t[1]), int(t[0])])) for t in T])] if T else T
    for t in T:
        j, i, a, w, nv, p = t[:6]; x, y = X + (j + .5) * RES, Y + 250 - (i + .5) * RES; z = float(zg[int(i), int(j)]) + H0; r = float(np.clip(.55 + .75 * math.sqrt(a / math.pi), .9, 2.)); pk = 6 + int(np.argmax(p[6:9])); l = pk
        while l + 1 < len(H_) and p[l + 1] >= .4: l += 1
        h = H_[l] + .45; lo = 1.75 if t[10] >= .5 or p[5] < .5 else 1.2; lo = min(lo, h - 1.6); e = .3; n_ = int(math.ceil(2 * r / e)) + 1; P = []
        for wz in np.arange(lo + e / 2, h, e):
            f = (wz - lo) / (h - lo); rr = r * min(1., 1.25 * math.sin(math.pi * min(.97, .16 + .8 * f)) ** .7)
            u = (np.arange(n_) - (n_ - 1) / 2) * e; uu, vv = np.meshgrid(u, u); d = np.hypot(uu, vv); k = (d < rr * g.uniform(.82, 1.1, d.shape)) & (g.random(d.shape) < np.where(d > rr * .45, .8, .45)); P.append(np.c_[x + uu[k], y + vv[k], np.full(k.sum(), z + wz)])
        P = np.concatenate(P); o.append(entry(1, P, 30, (x, y, z), h, 7, tint(V, P[::9, :2] - [E0, N0], P[::9, 2] - H0) + g.integers(-7, 8))); n += 1
    return o, n

def safe(a):
    t = time.time(); p = f'{OUT}/bed/{a[0]}_{a[1]}.json'
    try: r = cell(*a); o, n = r if isinstance(r, tuple) else (r, 0); json.dump(o, open(p + '~', 'w'), separators=(',', ':')); os.replace(p + '~', p); return a, 'beds', len(o) - n, 'trees', n, round(time.time() - t, 1), 's'
    except Exception as e:
        import traceback; traceback.print_exc(); return a, 'ERR', repr(e)[:200]

def prune(a):
    """できている升目の若い木だけを、もう一度たしかめる"""
    p = f'{OUT}/bed/{a[0]}_{a[1]}.json'; J = json.load(open(p)); T = [q for q in J if q[0] == 1]
    if not T: return a, 0, 0
    V = setup(*a)[0]; k = true_trees(V, [(q[1] - E0, q[2] - N0, q[3] - H0) for q in T]); json.dump([q for q in J if q[0] != 1] + [T[i] for i in k], open(p + '~', 'w'), separators=(',', ':')); os.replace(p + '~', p); return a, len(T), len(k)

if __name__ == '__main__':
    from multiprocessing import Pool
    os.makedirs(OUT + '/bed', exist_ok=True); pr = sys.argv[2] == 'prune'; L = [tuple(map(int, q.split(','))) for q in sys.argv[2 + pr:]]
    with Pool(int(sys.argv[1])) as p:
        for r in p.imap_unordered(prune if pr else safe, L): print(*r, flush=True)
