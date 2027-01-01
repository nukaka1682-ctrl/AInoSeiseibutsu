"""地面の手直し: 測定が古い所・材料がまちがっている所を、航空写真で確かめた形で描き直す（写真は貼らない）"""
import math, numpy as np, cv2, shapely, shapely.geometry as sg
import mapbox_earcut as ec
TS = 125
# 広場の石だたみなど: (範囲, 置きかえる模様 … か None = 道路のほか全部, 新しい模様)
SOLS = [
    (sg.Polygon([(1030, 1412), (1062, 1432), (1104, 1432), (1121, 1393), (1135, 1308), (1121, 1290), (1104, 1284), (1094, 1304), (1083, 1322), (1066, 1322), (1050, 1318), (1028, 1380)]), None, 'dalle'),     # マタビオ駅の前
]
# 川や運河の上に新しくできた床: 範囲, 模様, 手すりを付ける辺 [(始, 終)], 手すりの色
_a = np.linspace(np.radians(198), np.radians(18), 14)
PONTS = [
    (sg.Polygon([(64.2 + 1000, 1329.6), (1053.3, 1362.3), *[(1062.9 + 9.9 * np.cos(a), 1366.4 + 9.9 * np.sin(a)) for a in _a], (1082.2, 1335.3)]), 'bois', [((1064.2, 1329.6), (1082.2, 1335.3))], (92, 62, 50)),        # 駅前の運河の上の、木の広場
]
def carte(t, g, M):
    """地面の模様の図（0.25 m、行 0 = 北）に描き足す"""
    b = sg.box(t[0] * TS, t[1] * TS, t[0] * TS + TS, t[1] * TS + TS); n = g.shape[0]; h = None
    for p, de, mo in SOLS + [(q[0].buffer(.3), (), q[1]) for q in PONTS]:
        if not p.intersects(b): continue
        h = g.copy() if h is None else h; m = np.zeros((n, n), np.uint8); cv2.fillPoly(m, [np.int32(((np.array(p.exterior.coords) - [t[0] * TS, t[1] * TS]) * [4, -4] + [0, n]) * 16)], 1, shift=4)
        w = m > 0; w &= (h != M['route']) & (h != M['bois']) if de is None else np.isin(h, [M[v] for v in de]) if de else True; h[w] = M[mo]
    return g if h is None else h
def _plan(p):
    """まわりの地面に合わせた床の面 z = a x + b y + c（中心から）"""
    import monuments as MO
    c = np.array(p.centroid.coords[0]); L = p.buffer(2.5).exterior; Q = np.array([L.interpolate(s, normalized=True).coords[0] for s in np.linspace(0, 1, 60)]); z = np.array([MO.sol(q) for q in Q]); w = z > np.median(z) - 1.; w = z > np.median(z[z > z.max() - 2.5]) - .5; A = np.c_[Q - c, np.ones(len(Q))]; s = np.linalg.lstsq(A[w], z[w], rcond=None)[0]; return lambda P: (np.asarray(P, float)[..., :2] - c) @ s[:2] + s[2] + .03
def tabliers(t, P, I):
    """新しい床を、橋の床の形（cm、x y z）に足す"""
    b = sg.box(t[0] * TS, t[1] * TS, t[0] * TS + TS, t[1] * TS + TS)
    for p, *_ in PONTS:
        q = p.intersection(b)
        if q.area < .5: continue
        f = _plan(p); V = np.array(shapely.segmentize(sg.polygon.orient(q), 12.).exterior.coords)[:-1]; K = ec.triangulate_float64(V, np.array([len(V)], np.uint32)).reshape(-1, 3); e = V[K]; s = (e[:, 1, 0] - e[:, 0, 0]) * (e[:, 2, 1] - e[:, 0, 1]) - (e[:, 2, 0] - e[:, 0, 0]) * (e[:, 1, 1] - e[:, 0, 1]); K = K[s != 0]; s = s[s != 0]; K[s < 0] = K[s < 0][:, ::-1]
        W = np.round((np.c_[V, f(V)] - [t[0] * TS, t[1] * TS, 0]) * 100).astype(int); I = np.vstack([np.reshape(I, (-1, 3)), K + len(P)]) if I is not None else K; P = np.vstack([P, W]) if P is not None else W
    return P, I
def efface(c):
    """床の下にかくれる石垣の上の面など（c = 三角形の重心 n×3）"""
    x = np.zeros(len(c), bool)
    for p, *_ in PONTS:
        b = p.bounds; w = np.nonzero((c[:, 0] > b[0] - 1) & (c[:, 0] < b[2] + 1) & (c[:, 1] > b[1] - 1) & (c[:, 1] < b[3] + 1))[0]
        if len(w): f = _plan(p); w = w[shapely.contains_xy(p.buffer(.2), c[w, 0], c[w, 1])]; x[w[np.abs(c[w, 2] - f(c[w])) < .8]] = True
    return x
def dalles(p):
    """石だたみの広場の中か（白線に見えた明るい石を除く）"""
    return any(q.contains(sg.Point(*p)) for q, *_ in SOLS + PONTS)
def libre(a, b):
    """その線分（m）は、新しい床の上か（当たり・柵を消す）"""
    m = (np.asarray(a) + b) / 2; return any(p.buffer(.9).contains(sg.Point(*m)) and not any(sg.LineString(r).distance(sg.Point(*m)) < .5 for r in rs) for p, _, rs, _ in PONTS)
def contours(C, t):
    """当たりの折れ線（cm）から、新しい床の上の所を切り取る"""
    O = np.array(t) * TS
    if not any(p.buffer(2).intersects(sg.box(*O, *(O + TS))) for p, *_ in PONTS): return [c.ravel().tolist() for c in C]
    R = []
    for c in C:
        q = [c[0]]
        for a, b in zip(c[:-1], c[1:]):
            n = max(1, int(np.hypot(*(b - a)[:2]) // 150)) if any(p.buffer(2).intersects(sg.LineString([a[:2] / 100 + O, b[:2] / 100 + O])) for p, *_ in PONTS) else 1
            for k in range(n):
                u, v = a + (b - a) * k / n, a + (b - a) * (k + 1) / n
                if libre(u[:2] / 100 + O, v[:2] / 100 + O):
                    if len(q) > 1: R.append(np.round(q).astype(int).ravel().tolist())
                    q = [v]
                else: q.append(v)
        if len(q) > 1: R.append(np.round(q).astype(int).ravel().tolist())
    return R
def barres(t):
    """床のふちの手すりの当たり（cm）"""
    b = sg.box(t[0] * TS, t[1] * TS, t[0] * TS + TS, t[1] * TS + TS); R = []
    for p, _, rs, _ in PONTS:
        for r in rs:
            q = sg.LineString(r).intersection(b)
            if q.length > .2: R.append([int(round((v - o) * 100)) for u in np.array(q.coords)[[0, -1]] for v, o in zip(u, (t[0] * TS, t[1] * TS))])
    return R
def dessine(G, sky, Face, M, X, Y):
    """床のふちの側面と手すり"""
    from outils import Plan
    for p, _, rs, c in PONTS:
        f = _plan(p)
        for a, b in rs:
            m = (np.array(a) + b) / 2
            if not (X - 574000 <= m[0] < X - 573750 and Y - 6279000 <= m[1] < Y - 6278750): continue
            P = Plan(G, sky, Face, M, a, b); z = float(f(m)); L = P.L; P.bt(0, L, z - .9, z - .02, -.3, .02, 'metal', c); P.bt(0, L, z + 1.02, z + 1.10, -.12, .02, 'metal', c); P.bt(0, L, z + .12, z + .17, -.07, -.02, 'metal', c, False)
            for x in np.arange(0, L + .1, L / round(L / 1.8)): P.bt(x - .05, x + .05, z - .02, z + 1.04, -.12, .0, 'metal', c)
            for x in np.arange(.15, L, .15): P.bt(x - .012, x + .012, z + .15, z + 1.03, -.06, -.035, 'metal', c, False, False, False)


# ---------------------------------------------------------------- 石の並べ方が決まっている広場・通り（形は前の版で航空写真と 360° 写真から測った物）
def capitole(t, z, P, M):
    """キャピトル広場: 18 m ごとの太い帯と細い帯、市松に向きを変える小さな敷石、オック十字。0.125 m の図にする"""
    import capitole as C
    x0, y0 = t[0] * TS, t[1] * TS
    if not C.near(x0, y0, x0 + TS, y0 + TS): return z, P
    n = 1000; x, y = np.meshgrid(x0 + (np.arange(n) + .5) * .125, y0 + TS - (np.arange(n) + .5) * .125); u, v = C.uv(x, y); w = (u > C.U0) & (u < C.U1) & (v > C.V0) & (v < C.V1)
    if not w.any(): return z, P
    c = C.ramp_paint(C.pattern(u, v, .0625), u, v, .0625)[w]; K = np.float32([C.SETT, C.SLAB, C.SLAB * (C.SLAB / C.SETT) ** .25, (51, 56, 63), (148, 160, 170), (42, 48, 55), (53, 51, 50), (85, 96, 110), (64, 66, 66), (158, 166, 172)]); L = np.log(np.float32(c)); i = np.argmin(np.stack([np.abs(L - np.log(q)).sum(-1) for q in K]), 0); a = math.degrees(C.A) / 180 * 32
    st = (v > C.kn(u)) & (v < C.km(u)) | (v < C.ks(u)) & (v > C.kt(u)); g, h = (u - 11.71) % 18., (v - 14.50) % 18.01; al = (np.floor((u - 11.71) / 18.) * 3 + (g > 5.08) + (g > 12.92) + np.floor((v - 14.50) / 18.01) * 3 + (h > 5.08) + (h > 12.93)) % 2 > .5; i = np.where((i == 0) & al[w] & ~st[w], len(K), i)
    Q = [(M['pavage'], a + 16), (M['dalle'], a), (M['dalle'], a), (M['dalle'], a), (M['dalle'], a), (M['dalle'], a), (M['pave'], a), (M['route'], 0), (M['lisse'], 0), (M['lisse'], 0), (M['pavage'], a)]; K = np.vstack([K, C.SETT[None]]); K[6] = (74, 73, 72)
    z = cv2.resize(z, (n, n), interpolation=cv2.INTER_NEAREST); u_ = np.unique(z[~w]); t_ = np.zeros(256, np.uint8); t_[u_] = np.arange(len(u_)); o = t_[z]; R = [P[k] for k in u_]; j = np.unique(i); t2 = np.zeros(len(K), np.uint8); t2[j] = len(R) + np.arange(len(j)); o[w] = t2[i]; G = (np.float64(K)[:, ::-1] / 255) ** 2.2 * 1.05; return o, (R + [[Q[k][0], Q[k][1] % 32, *G[k]] for k in j])[:64]

def alsace(x0, y1, g, d, M):
    """アルザス＝ロレーヌ通り: 車道は小さな敷石、ほかは大きな敷石。目地の向きは帯石にそろえる"""
    import alsace as A
    n = len(g); q = A.mat(np.zeros((n, n), np.uint8), x0, y1, .25); w = q > 0
    if w.any(): g, d = g.copy(), d.copy(); g[w] = np.where(q[w] >> 5 == 1, M['pavage'], M['dalle']); d[w] = q[w] & 31
    return g, d

def incruste(x0, y0):
    """通りにはめ込まれた石: [(中心 x, y, 向き, 長さ, 幅, まわりの石との色の比 RGB)…]"""
    import alsace as A
    if not A.near(x0, y0, x0 + TS, y0 + TS): return
    J = A._data(); dans = lambda x, y: x0 <= x < x0 + TS and y0 <= y < y0 + TS
    for a, b, c, d in J['strip']:                                                # 桃色の帯石
        m = ((a + c) / 2, (b + d) / 2)
        if dans(*m) and A.Y0 + 8 < m[1] < A.Y1 - 12 and np.hypot(*(A.SEATS - m).T).min() > 1.5: yield (*m, math.atan2(d - b, c - a), math.hypot(c - a, d - b), .126, np.array([1.36, 1.13, 1.03]))
    for x, y in J['mark']:                                                       # 橙色の、自転車の道の印
        if dans(x, y): yield (x, y, math.pi / 2, .5, .24, np.array([2.25, 1.13, .70]))
    for q in J['band']:                                                          # 車道のふちの明るい帯
        q = np.float64(q); q = q[np.argsort(q[:, 0])]; Y = np.arange(q[0, 0], q[-1, 0], 1.); X = A.band(Y, q)
        for a, b, c, d in zip(X[:-1], Y[:-1], X[1:], Y[1:]):
            if dans((a + c) / 2, (b + d) / 2): yield ((a + c) / 2 + .07, (b + d) / 2, math.atan2(d - b, c - a), math.hypot(c - a, d - b) + .01, .24, np.array([1.63, 1.60, 1.52]))
