"""トラムの線路まわり。
 1. 線路のあいだや停留所の端に並ぶ、灰色の半球（車よけ）を 5 cm 航空写真から見つける。日なたの半球は「西が暗く東が明るい小さな丸」、
    日かげの半球は「まわりより暗い小さな丸」に写るので、2 つの型紙で探し、まっすぐ・等しい間隔で並ぶものだけを残す。並びの中の見落としと、両端の続きも、間隔から当てて足す
 2. 架線: 線路ごとの電線と、それを吊る柱・横の線（props.py から呼ぶ。柱は poles.py が写真で見つけたもの）
使い方: python3 tramway.py <並列> [X,Y …]   出力 $OUT/tram/X_Y.json : {d: [[x, y, z（標高）], …]}"""
import os, sys, json, math, numpy as np, cv2, shapely
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import *
cv2.setNumThreads(1); _C = {}

def tracks():
    """OSM の線路（1 本ずつ）。[(折れ線, 名札)]（ゲームの座標）"""
    if 't' not in _C:
        J = json.load(open(f'{RAW}/vec/osm_ways.json'))['elements']; o = []
        for e in J:
            t = e.get('tags', {})
            if t.get('railway') in ('tram', 'light_rail') and e.get('geometry'): o.append((shapely.LineString([np.subtract(to_l93(g['lon'], g['lat']), (E0, N0)) for g in e['geometry']]), t))
        _C['t'] = o
    return _C['t']

def snap(g):
    """OSM の線路（30〜60 cm ずれている）を、航空写真のレールに合わせた線（tramrail.json）に寄せる"""
    if 'fine' not in _C:
        f = os.path.dirname(os.path.abspath(__file__)) + '/tramrail.json'; _C['fine'] = shapely.STRtree([shapely.LineString(np.array(l)[:, :2]) for l in json.load(open(f))['line'] if len(l) > 1]) if os.path.exists(f) else None
    T = _C['fine']
    if T is None or g.length < 1: return g
    s = np.linspace(0, g.length, max(2, int(g.length / 2) + 1)); q = shapely.line_interpolate_point(g, s); P = shapely.get_coordinates(q); i, d = T.query_nearest(q, max_distance=1.2, return_distance=True, all_matches=False); D = np.zeros_like(P); ok = np.zeros(len(P), bool)
    if not len(i[0]): return g
    L = T.geometries[i[1]]; D[i[0]] = shapely.get_coordinates(shapely.line_interpolate_point(L, shapely.line_locate_point(L, q[i[0]]))) - P[i[0]]; ok[i[0]] = True; far = np.abs(s[:, None] - s[ok][None]).min(1); D = np.stack([np.interp(s, s[ok], D[ok, k]) for k in (0, 1)], 1) * np.clip(1 - far / 20, 0, 1)[:, None]
    if len(D) > 6: D = np.stack([np.convolve(np.pad(D[:, k], 2, mode='edge'), np.ones(5) / 5, 'valid') for k in (0, 1)], 1)
    return shapely.LineString(P + D)

def near(X, Y, m):
    b = shapely.box(X - E0 - m, Y - N0 - m, X - E0 + 250 + m, Y - N0 + 250 + m); return [(g.intersection(b), t) for g, t in tracks() if g.intersects(b)]

SUN = [0, 0, 0, 0, 1, 1, 2, 2, 2, 0, 0, 0, 0, 0, 0, 0, 2, 2, 2, 2, 2, 2, 2, 0, 0, 0, 0, 0, 2, 2, 2, 2, 1, 1, 1, 2, 2, 0, 0, 0, 3, 2, 1, 0, -2, -3, -3, -2, 0, 1, 2, 0, 4, 3, 1, -2, -5, -6, -6, -5, -3, -1, 1, 2, 2, 3, 2, -2, -6, -8, -8, -7, -4, -2, 1, 2, 3, 3, 3, 1, -3, -7, -9, -8, -5, -2, 0, 3, 5, 5, 4, 2, 1, -2, -6, -8, -7, -5, -2, 2, 5, 6, 5, 4, 2, 1, -1, -4, -6, -6, -5, -2, 1, 4, 5, 5, 3, 0, 2, 1, -1, -4, -5, -4, -2, 0, 2, 3, 3, 0, 0, 0, 2, 1, 0, -1, -2, -1, 0, 2, 2, 0, 0, 0, 0, 0, 2, 2, 1, 1, 1, 2, 2, 0, 0, 0, 0, 0, 0, 0, 2, 2, 2, 2, 2, 0, 0, 0, 0]
SHA = [0, 0, 0, 0, -1, -2, -1, 4, 7, 0, 0, 0, 0, 0, 0, 0, -2, -2, -2, 0, 4, 6, 5, 0, 0, 0, 0, 0, -1, -2, -3, -2, -1, 4, 6, 5, 3, 0, 0, 0, -1, 0, 0, -3, -4, -2, 1, 5, 5, 4, 3, 0, -1, 1, 3, 2, -2, -4, -5, -3, 1, 3, 3, 4, 3, 1, 5, 5, 3, 0, -2, -7, -8, -3, 2, 3, 3, 2, 2, 5, 5, 2, -1, -3, -7, -8, -5, 0, 2, 3, 3, 0, 4, 4, 2, -2, -5, -7, -7, -5, 0, 3, 4, 5, -2, 0, 1, -2, -5, -7, -7, -6, -3, 1, 3, 3, 4, 0, -3, -4, -6, -8, -9, -7, -2, 1, 3, 4, 3, 0, 0, 0, -5, -6, -7, -6, -4, 0, 4, 4, 3, 0, 0, 0, 0, 0, -2, -2, 0, 1, 2, 4, 4, 0, 0, 0, 0, 0, 0, 0, 3, 3, 3, 3, 4, 0, 0, 0, 0]                         # 日なた・日かげの半球の、実物の写り方の平均（13×13、1 画素 5 cm）

def disc(sun):
    k = np.hypot(*np.mgrid[-6:7, -6:7]) <= 6.4; T = np.float32(SUN if sun else SHA).reshape(13, 13); return np.where(k, T - T[k].mean(), 0).astype(np.float32), k.astype(np.float32)

def score(I, T, M):
    """型紙との相関（まわりの明るさと、こまかいむらの大きさで割る）"""
    I = I.astype(np.float32); n = float(M.sum()); mu = cv2.filter2D(I, -1, M) / n; sd = np.sqrt(np.maximum(cv2.filter2D(I * I, -1, M) / n - mu * mu, 0)); return cv2.filter2D(I, -1, T) / (np.sqrt((T * T).sum() * n) * np.maximum(sd, 2.2))

def domes(X, Y, dbg=False):
    import trees as TR
    L = near(X, Y, 12)
    if not L: return []
    U = shapely.union_all([g for g, _ in L]); I = TR.ortho('pcrs', X, Y, 12, .05); G = cv2.cvtColor(I, cv2.COLOR_BGR2GRAY); h, w = G.shape; Z = np.zeros((h, w), np.uint8); f = lambda q: np.round(np.c_[(q[:, 0] + E0 - X + 12) / .05, (Y + 262 - q[:, 1] - N0) / .05]).astype(np.int32)
    for g in getattr(U.buffer(6.), 'geoms', [U.buffer(6.)]): cv2.fillPoly(Z, [f(np.array(g.exterior.coords))], 1)
    S = np.maximum(score(G, *disc(True)), score(G, *disc(False))); S[Z == 0] = 0; pk = (S >= cv2.dilate(S, np.ones((13, 13), np.uint8))) & (S > .34); v, u = np.nonzero(pk); P = np.c_[u * .05 + X - 12 - E0 + .025, Y + 262 - N0 - v * .05 - .025]; s = S[v, u]
    if dbg: _C['dbg'] = (S, P, s)
    A = [g for g, _ in L if g.length > 3]; k = np.array([amid(A, q) for q in P]).reshape(-1, 3); q = k[:, 2] > 0; W = cv2.dilate(S, np.ones((5, 5), np.uint8)); at = lambda q: float(W[int(np.clip((Y + 262 - N0 - q[1]) / .05, 0, h - 1)), int(np.clip((q[0] + E0 - X + 12) / .05, 0, w - 1))])
    return link(chain(P[q], s[q], k[q, :2]), A, at)

def amid(A, q, r=7.):
    """2 本の線路のあいだにあるか。(線路の向き x, y, あいだなら 1)"""
    pt = shapely.Point(q); V = []
    for g in A:
        d = g.distance(pt)
        if d < r: t = g.project(pt); a = g.interpolate(t); b, c = g.interpolate(max(0, t - 1)), g.interpolate(min(g.length, t + 1)); V.append((d, a.x - q[0], a.y - q[1], c.x - b.x, c.y - b.y))
    if len(V) < 2: return 0, 0, 0
    V.sort(); d, x, y, a, b = V[0]; l = math.hypot(a, b) or 1; return a / l, b / l, float(d > .95 and any(x * v[1] + y * v[2] < -.6 * d * v[0] and v[0] > .95 for v in V[1:]))

def chain(P, s, D, strong=.58, weak=.42, step=(1.3, 1.95), tol=.2):
    """線路と同じ向き（±14°）に、同じ歩幅（1.3〜1.95 m）でまっすぐ並ぶもの（4 つ以上）だけ。ゆるい曲がりにはついていく。まん中の見落としは足す"""
    from scipy.spatial import cKDTree
    if len(P) < 4: return []
    t = cKDTree(P); used = np.zeros(len(P), bool); out = []
    for i in np.argsort(-s):
        if s[i] < strong: break
        if used[i]: continue
        best = None
        for j in t.query_ball_point(P[i], step[1]):
            d = P[j] - P[i]; l = math.hypot(*d)
            if j == i or l < step[0] or s[j] < weak or abs(d @ D[i]) < .92 * l: continue
            lean = abs(d @ D[i]) / l
            C, F = [i, j], []
            for a, b in ((i, j), (j, i)):                                                      # 両がわへ伸ばす
                pa, pb = P[a], P[b]; gap = []
                for _ in range(200):
                    q = pb + (pb - pa); k = [c for c in t.query_ball_point(q, tol * (1 + .4 * len(gap))) if s[c] > weak - .06]
                    if k: c = max(k, key=lambda c: s[c] - 1.2 * math.hypot(*(P[c] - q))); C.append(c); F += gap; gap = []; pa, pb = pb, P[c]
                    elif len(gap) < 2: gap.append(tuple(q)); pa, pb = pb, q
                    else: break
            n = len(set(C)); v = float(np.mean([s[c] for c in set(C)])) - .35 * len(F) / n
            if n >= 4 and v > (.7 if lean < .95 else .62 if lean < .985 or n < 7 else .54) and (best is None or n * (v - .45) > best[0]): best = (n * (v - .45), list(set(C)), F)
        if best is None: continue
        Q = np.array([P[c] for c in best[1]] + best[2]); Q = Q[np.argsort((Q - Q.mean(0)) @ d)] if (d := np.linalg.svd(Q - Q.mean(0))[2][0]) is not None else Q
        g = [max([s[c] for c in t.query_ball_point(q, .06)] or [0]) for q in Q]                   # 端の、あやしいものは落とす
        while len(Q) and g[0] < .52: Q, g = Q[1:], g[1:]
        while len(Q) and g[-1] < .52: Q, g = Q[:-1], g[:-1]
        if len(Q) < 4: used[i] = True; continue
        for q in Q: used[t.query_ball_point(q, 1.15)] = True
        out.append(Q)
    return out

def mids(A):
    """向かい合う 2 本の線路の、まん中の線（5 cm ごとの点）"""
    A = [g for g in getattr(shapely.line_merge(shapely.MultiLineString([p for g in A for p in getattr(g, 'geoms', [g])])), 'geoms', [])] or A; o = []
    for g in A:
        if g.length < 6: continue
        t = np.arange(0, g.length, .05); P = shapely.get_coordinates(shapely.line_interpolate_point(g, t)); D = np.gradient(P, axis=0); D /= np.maximum(np.hypot(*D.T), 1e-9)[:, None]; M = np.full((len(t), 2), np.nan); w = np.full(len(t), 99.)
        for h in A:                                                                            # 左がわにある、いちばん近い線路
            if h is g: continue
            u = shapely.line_locate_point(h, shapely.points(P)); Q = shapely.get_coordinates(shapely.line_interpolate_point(h, u)); v = Q - P; d = np.hypot(*v.T); k = (d > 2.4) & (d < 8.) & (np.abs((v * D).sum(1)) < .3 * d) & (D[:, 0] * v[:, 1] - D[:, 1] * v[:, 0] > 0) & (d < w); M[k] = (P + v / 2)[k]; w[k] = d[k]
        k = np.isfinite(M[:, 0]); i = 0
        while i < len(k):                                                                      # 途切れごとに分ける
            if not k[i]: i += 1; continue
            j = i
            while j < len(k) and k[j] and (j == i or math.hypot(*(M[j] - M[j - 1])) < .3): j += 1
            if j - i > 100: o.append(M[i:j])
            i = max(j, i + 1)
    return o

def line(M, R, at, base=.47):
    """まん中の線に沿って、歩幅 1.45〜1.75 m の並びとして、いちばんもっともらしい置き方を決める（日かげで 1 つ 1 つは弱くても、並びとしては分かる）。
    線からの横のずれ（±0.8 m）も、少しずつ変わってよいものとして一緒に決める"""
    if not any(np.hypot(*(M - q).T).min() < 1.2 for r in R for q in r[:1]): return []
    D = np.gradient(M, axis=0); D /= np.maximum(np.hypot(*D.T), 1e-9)[:, None]; N = np.c_[-D[:, 1], D[:, 0]]; O = np.arange(-8, 9) * .1; m = len(O); n = len(M)
    r = np.array([[at(M[a] + N[a] * o) for o in O] for a in range(n)]) - base; B = np.full((n, m), -9.); F = np.full((n, m, 2), -1); st = np.arange(29, 36)
    for a in range(n):
        best = np.full(m, -9.); arg = np.full((m, 2), -1)
        for d in st:
            c = a - d
            if c < 0: continue
            for e in (-1, 0, 1):
                v = np.full(m, -9.); lo, hi = max(0, -e), min(m, m - e); v[lo:hi] = B[c, lo + e:hi + e] - .015 * abs(d - 32) - .04 * abs(e); k = v > best; best[k] = v[k]; arg[k] = np.c_[np.full(m, c), np.arange(m) + e][k]
        k = best > -.6; B[a] = r[a] + np.where(k, best, -.6); F[a][k] = arg[k]
    out = []; U = np.zeros(n, bool)
    while True:                                                                                # いちばん良い並びから順に取り出す
        V = np.where(U[:, None], -9, B); a, o = np.unravel_index(int(V.argmax()), V.shape)
        if V[a, o] < .6: break
        C = []
        while a >= 0 and not U[a]: C.append((a, o)); a, o = F[a, o]
        for a, o in C: U[max(0, a - 22):a + 23] = True
        g = np.array([r[c] + base for c in C]); w = np.convolve(np.pad(g, 2, mode='edge'), np.ones(5) / 5, 'valid'); k = w > .46    # 続けて弱い所（踏切・停留所）は外す
        if k.sum() >= 5: out += [tuple(M[a] + N[a] * O[o]) for (a, o), q in zip(C, k) if q]
    return out

def link(R, A, at):
    out = [tuple(q) for r in R for q in r]
    for M in mids(A): out += line(M, R, at)
    r = []
    for q in out:
        if all(math.hypot(q[0] - k[0], q[1] - k[1]) > .8 for k in r): r.append(q)
    return r

def level(X, Y, m=30):
    """線路の高さ（標高 − H0）を返す関数。橋の上は橋の床、ほかは地面"""
    from scipy.ndimage import map_coordinates
    import facades as F
    w = (X - m, Y - m, X + 250 + m, Y + 250 + m); g = F.fill_nan(ras_window('gnd', *w)).astype(np.float32); b = ras_window('brg', *w)
    if np.isfinite(b).any(): q = np.where(np.isfinite(b), b, 1e4); q = np.minimum(np.minimum(q[::2, ::2], q[1::2, ::2]), np.minimum(q[::2, 1::2], q[1::2, 1::2])); q = cv2.erode(q, np.ones((5, 5), np.uint8)); g = np.where((q < 1e3) & (q > g + .5), q, g)
    return lambda P: map_coordinates(g, [(Y + 250 + m - N0 - P[:, 1]) / .5 - .5, (P[:, 0] + E0 - X + m) / .5 - .5], order=1, mode='nearest') - H0

CW, SP = 6.15, 6.75                                                                            # 線路の上の、電線の高さと、横の線のまん中の高さ（m）
def wires(X, Y, poles):
    """架線。poles: まわりの柱 [(x, y, 高さ m)]（ゲームの座標）。戻り値 [[太さ（半径 mm）, [x, y, z], …], …]"""
    L = [(snap(q), t) for g, t in near(X, Y, 28) for q in getattr(g, 'geoms', [g]) if q.geom_type == 'LineString' and q.length > 2 and 'tunnel' not in t]
    if not L: return []
    lv = level(X, Y); inn = lambda p: 0 <= p[0] + E0 - X < 250 and 0 <= p[1] + N0 - Y < 250; A = shapely.line_merge(shapely.union_all([g for g, _ in L])); A = [g for g in getattr(A, 'geoms', [A]) if g.length > 4]; out = []; bld = ras_window('bld', X - 28, Y - 28, X + 278, Y + 278)
    for g in A:                                                                                # 線路ごとの電線。まがりでは、吊る所ごとに折れた線になる
        n = max(1, round(g.length / 6.)); P = shapely.get_coordinates(shapely.line_interpolate_point(g, np.linspace(0, g.length, n + 1))); z = lv(P); z = np.convolve(np.pad(z, 2, mode='edge'), np.ones(5) / 5, 'valid') + CW
        for k in range(n):
            if inn((P[k] + P[k + 1]) / 2): out.append([6, [*P[k], z[k]], [*P[k + 1], z[k + 1]]])
    def wall(p, d, r0, r1, hm=7.3):                                                            # p から d の向きへ、高さ hm より高い壁に当たる所と、その高さ
        for r in np.arange(r0, r1, .25):
            q = p + d * r; i, j = int((Y + 278 - N0 - q[1]) / .25), int((q[0] + E0 - X + 28) / .25)
            if 0 <= i < bld.shape[0] and 0 <= j < bld.shape[1] and np.isfinite(bld[i, j]) and bld[i, j] - H0 - lv(q[None])[0] > hm: return q, bld[i, j] - H0 - lv(q[None])[0]
    U = shapely.union_all(A); C = []
    for x, y, H in poles:
        p = np.array([x, y], float); d = U.distance(shapely.Point(p))
        if H < 5.4 or not 1.1 < d < 10.5: continue
        g = min(A, key=lambda g: g.distance(shapely.Point(p))); s = g.project(shapely.Point(p)); q = shapely.get_coordinates(g.interpolate(s))[0]; C.append((H - .25 * abs(d - 4), p, q, d, H))
    C.sort(key=lambda c: -c[0]); used, mid_ = [], []
    for _, p, q, d, H in C:
        if any(np.hypot(*(p - u)) < 3. for u in used): continue
        v = (q - p) / d; X_ = []                                                               # v: 柱から線路へ。渡る線路ごとの交点
        for g in A:
            e = shapely.LineString([p, p + v * 15.]).intersection(g)
            for w in getattr(e, 'geoms', [e]):
                if not w.is_empty and w.geom_type == 'Point': X_.append(np.array([w.x, w.y]))
        if not X_: continue
        X_.sort(key=lambda w: (w - p) @ v); f = X_[-1]; rf = (f - p) @ v; z0 = lv(np.array([p, f])); c = np.array([-v[1], v[0]]); zp = z0[0] + min(H - .15, 7.6)
        if any(np.hypot(*(p + v * min(rf, 6.) - m)) < 13. and np.hypot(*(p - m)) < 15 for m in mid_): continue
        O = [o for o in C if o[1] is not p and rf + 1.1 < (o[1] - p) @ v < rf + 14. and abs((o[1] - p) @ c) < 4.2]; b = min(O, key=lambda o: abs((o[1] - p) @ c) * 2 + (o[1] - p) @ v)[1] if O else None; zb = None
        if b is not None: used.append(b); zb = lv(b[None])[0] + 7.4
        else:
            w = wall(p, v, rf + 1.4, rf + 15.) or (rf > 8.2 and wall(p, v, rf + 1.4, rf + 20., 5.2))      # 線路が遠い時は、低い家の壁の上のほうにも留める
            if w: b = w[0]; zb = lv(b[None])[0] + min(7.1, w[1] - .3)
        if b is None and rf > 8.2: continue                                                    # 8 m より長い腕はない（向かいがわの留め場所が分からない）
        used.append(p); mid_.append(p + v * min(rf, 6.))
        if not inn(p): continue
        if b is not None:                                                                      # 両がわから張った横の線
            K = [p + (b - p) * (((w - p) @ v) / ((b - p) @ v)) for w in X_]; out.append([5, [*p, zp]] + [[*k, float(z0[1]) + SP - .08 * abs(i - (len(K) - 1) / 2)] for i, k in enumerate(K)] + [[*b, float(zb)]])
        else:                                                                                  # 柱から出した腕と、それを引く斜めの線
            e = p + v * (rf + .35); za = float(z0[1]) + SP + .1; out.append([32, [*p, za], [*e, za]])
            if H > 7.6: out.append([7, [*p, z0[0] + min(H - .1, za - z0[0] + 1.5)], [*(p + v * (rf * .72)), za]]); K = X_
            else: K = X_
        for k in K: out.append([14, [*k, float(z0[1]) + SP], [*k, float(z0[1]) + CW]])          # 吊り金具
    return [[w[0]] + [[round(float(v), 2) for v in q] for q in w[1:]] for w in out]

def apply(X, Y, o):
    """props.py の結果に、線路の半球と架線を足す"""
    f = f'{OUT}/tram/{X}_{Y}.json'
    if os.path.exists(f):
        D = json.load(open(f))['d']
        if D:
            q = np.array(D)[:, :2] + [E0, N0]; o['post'] = [p for p in o['post'] if np.hypot(*(q - p[:2]).T).min() > .55]
            for x, y, z in D: o['item'].append(['dome', round(x + E0, 2), round(y + N0, 2), z, 0])
    G = near(X, Y, 12)
    for q in o['lamp']:                                                                         # 線路ぎわの高い灯は、架線の柱に灯が 2 つ付いた形（柱の高さの 7 割の所）
        if q[6] in (1, 5, 13, 14, 15) or q[3] < 9.3 or not G: continue
        c = shapely.Point(q[0] - E0, q[1] - N0); g = min((g for g, _ in G), key=lambda g: g.distance(c))
        if g.distance(c) > 8 or g.length < 2: continue
        a = g.project(c); u, v = g.interpolate(max(0, a - 2)), g.interpolate(min(g.length, a + 2)); e = np.array([u.y - v.y, v.x - u.x]); e = e / max(np.hypot(*e), 1e-6) * .3; q[4:8] = [round(float(e[0]), 2), round(float(e[1]), 2), 13, 0]; q[8:] = [7]
    if near(X, Y, 20):
        import poles as PO
        P = [(p['x'], p['y'], p['H']) for i in (-250, 0, 250) for j in (-250, 0, 250) for p in PO.load(X + i, Y + j)] + [(q[0] - E0, q[1] - N0, q[3]) for q in o['lamp'] if q[6] != 1 and q[6] != 5] + [(q[0] - E0, q[1] - N0, q[3]) for q in o.get('mast', [])]; o['wire'] = wires(X, Y, P)
    f = f'{OUT}/rwire/{X}_{Y}.json'                                                             # 鉄道の架線（railwire.py）
    if os.path.exists(f): o['wire'] = o.get('wire', []) + json.load(open(f))
    return o

def cell(a):
    X, Y = a; p = f'{OUT}/tram/{X}_{Y}.json'
    if os.path.exists(p): return a, 0
    D = [d for d in domes(X, Y) if 0 <= d[0] + E0 - X < 250 and 0 <= d[1] + N0 - Y < 250]; z = ground_at(np.array([d[0] for d in D]) + E0, np.array([d[1] for d in D]) + N0) if D else []
    json.dump(dict(d=[[round(x, 2), round(y, 2), round(float(h), 2)] for (x, y), h in zip(D, z) if np.isfinite(h)]), open(p, 'w')); return a, len(D)

if __name__ == '__main__':
    from multiprocessing import Pool
    import fetch_ortho as FO
    os.makedirs(OUT + '/tram', exist_ok=True); L = [tuple(map(int, a.split(','))) for a in sys.argv[2:]] or [c for c in FO.cells(573886, 6279052, 5000) if near(*c, 6)]
    with Pool(int(sys.argv[1])) as p:
        for r in p.imap_unordered(cell, L): print(*r, flush=True)
