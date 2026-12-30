"""地面の舗装の種類と、目地の向きの地図（0.25 m）。OpenStreetMap の surface と、写真から決めた車道・歩道・土の区別を合わせる。
使い方: python3 mater.py <並列> <X,Y> …   出力 $OUT/gnd/X_Y_m.png : 上 3 bit = 種類、下 5 bit = 向き（東から反時計、π/32 きざみ）
種類: 0 アスファルト 1 小さなでこぼこの敷石（pavés） 2 大きな板石（dalles） 3 平らな長方形の敷石（17×28 cm くらい） 4 コンクリート 5 砂・砂利 6 草 7 丸石（galets）
OSM の paving_stones は、板石・平らな敷石・アスファルトがまじっているので、360° 写真を真上から見た絵を目で見分けた表（pave_labels.json: [x, y, 種類]）で直す"""
import sys, os
for k in ('OMP_NUM_THREADS', 'OPENBLAS_NUM_THREADS'): os.environ.setdefault(k, '1')
import json, math, pickle, time, numpy as np, cv2, shapely
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import *
cv2.setNumThreads(1)
SURF = dict(asphalt=0, chipseal=0, paved=0, sett=1, cobblestone=1, paving_stones=2, tiles=2, bricks=3, brick=3, concrete=4, metal=4, plastic=0, wood=2, compacted=5, fine_gravel=5, gravel=5, dirt=5, ground=5, unpaved=5, sand=5, grass=6, grass_paver=6, unhewn_cobblestone=7, pebblestone=7)
SURF.update({'concrete:plates': 4, 'concrete:lanes': 4, 'paving_stones:lanes': 2}); PED = ('footway', 'path', 'cycleway', 'steps', 'platform', 'corridor', 'bridleway')
_W = None; _L = None

def labels():
    """目で見分けた舗装の表を、いちばん近い道（3 m 以内）に結びつける。{道の番号: [(道のりの位置 m, 種類)]} と、点の KD 木"""
    global _L
    if _L is None:
        from scipy.spatial import cKDTree
        q = np.array(json.load(open(os.path.dirname(os.path.abspath(__file__)) + '/pave_labels.json')), float); q[:, :2] += [E0, N0]; W, T, A, TA = ways(); D = {}
        for x, y, k in q:
            pt = shapely.Point(x, y); c = [i for i in T.query(pt, predicate='dwithin', distance=3.)]
            if c: i = min(c, key=lambda i: shapely.LineString(W[i][0]).distance(pt) + (0 if W[i][2] > 0 else 1.5)); D.setdefault(int(i), []).append((float(shapely.line_locate_point(shapely.LineString(W[i][0]), pt)), int(k)))
        _L = (D, cKDTree(q[:, :2]), q)
    return _L

def true_kind(i, s, at, xy):
    """道 i の at m の所の本当の種類。同じ道の見分け（60 m 以内）→ 同じ種類の札の道で近い見分け（90 m 以内）→ paving_stones は平らな敷石"""
    D, KT, q = labels()
    if i in D: d, k = min((abs(t - at), k) for t, k in D[i]); s = k if d < 60 else s
    elif s in (2, 3):
        d, j = KT.query(xy, k=5, distance_upper_bound=90); o = [int(q[a, 2]) for a, b in zip(np.atleast_1d(j), np.atleast_1d(d)) if np.isfinite(b) and q[a, 2] in (2, 3)]; s = o[0] if o else 3
    return s

def area_kind(g, s):
    """広場の舗装: 中にある見分けの多数決。無ければ、近くの同じ札の見分け"""
    if s not in (1, 2, 3, 7): return s
    D, KT, q = labels(); c = g.centroid; r = math.sqrt(g.area) + 60; J = [j for j in KT.query_ball_point((c.x, c.y), r) if g.buffer(1.).contains(shapely.Point(q[j, 0], q[j, 1]))]
    if J: v = np.bincount(q[J, 2].astype(int), minlength=8); return int(v.argmax())
    return true_kind(-1, s, 0, (c.x, c.y))

def ways():
    """[(折れ線, 歩行者用か, 種類 or -1, 歩道の種類 or -1)] と [(面, 種類)]"""
    global _W
    if _W is not None: return _W
    p = OUT + '/pt_surf.pkl'
    if not os.path.exists(p):
        W, A = [], []
        for f in ('osm_ways', 'osm_areas'):
            J = json.load(open(f'{RAW}/vec/{f}.json'))
            for e in J['elements'] if isinstance(J, dict) else J:
                t = e.get('tags') or {}; g = e.get('geometry'); h = t.get('highway')
                if not g or not (h or t.get('area:highway') or t.get('place') == 'square' or t.get('amenity') == 'parking') or t.get('tunnel') in ('yes',) or h in ('construction', 'proposed'): continue
                a = np.array([(q['lon'], q['lat']) for q in g if q], float)
                if len(a) < 2: continue
                xy = np.c_[to_l93(a[:, 0], a[:, 1])]; s = SURF.get(t.get('surface', ''), -1); cl = len(xy) > 3 and np.hypot(*(xy[0] - xy[-1])) < .1
                if cl and (t.get('area') == 'yes' or t.get('area:highway') or t.get('place') == 'square' or t.get('amenity') == 'parking'):
                    if s >= 0: A.append((shapely.make_valid(shapely.Polygon(xy)), s))
                elif h: sw = next((SURF.get(t[k], -1) for k in ('sidewalk:both:surface', 'sidewalk:right:surface', 'sidewalk:left:surface', 'footway:surface') if k in t), -1); W.append((xy, h in PED, s, sw if h not in ('pedestrian', 'living_street') else s))
        pickle.dump((W, A), open(p + f'.{os.getpid()}', 'wb')); os.replace(p + f'.{os.getpid()}', p)
    W, A = pickle.load(open(p, 'rb')); _W = (W, shapely.STRtree([shapely.LineString(w[0]) for w in W]), A, shapely.STRtree([a[0] for a in A])); return _W

PR0 = {0: (.93, .02, .01, .04), 1: (.14, .50, .05, .31), 2: (.09, .03, .58, .30), 3: (.10, .11, .10, .69), 4: (.60, .02, .06, .12), 5: (.30, .03, .08, .15), 6: (.2, .02, .03, .05), 7: (.10, .20, .02, .08), -1: (.62, .10, .07, .21)}   # 地図の種類が m のとき、本当の種類が 0〜3 である割合（写真の票との食い違い 2.4 万か所から）
PVK = dict(a=.62, s=6., wide=.10, sw=12., h=5.)
def seen(X, Y, C, M, U):
    """360° 写真の見分け（pavenet.py）の票で、車道・歩道それぞれの種類を直す。票ごとの確からしさの対数を、近さの重み（σ 6 m、とおくは σ 12 m で弱く）をつけて足し、
    地図の札から決めた種類は、当たる割合ぶんだけ足す。目で見分けた所の近くは、それに合わせる。U = 地図に種類の書いてない所"""
    import pavenet as PN
    G = PN.points(X, Y, 40)
    if G is None: return M
    q = labels()[2]; q = q[(np.abs(q[:, 0] - X - 125) < 145) & (np.abs(q[:, 1] - Y - 125) < 145)]; n = 330; KD = (0, 1, 2, 3, 5); M = M.copy(); m = M[2::4, 2::4]; u = U[2::4, 2::4]; m = np.where(u, -1, m); P0 = np.zeros((8, 250, 250), np.float32) + math.log(.02); cl = C[2::4, 2::4]
    for k, r in PR0.items():
        for j in range(4): P0[j][m == k] = math.log(r[j])
        if k > 3: P0[k][m == k] = math.log(max(.03, 1 - sum(r)))
    bl = lambda a, sg: cv2.GaussianBlur(a, (0, 0), sg, borderType=cv2.BORDER_CONSTANT) * (2 * math.pi * sg * sg)
    for c in (1, 2):
        A = np.zeros((8, n, n), np.float32); W = np.zeros((n, n), np.float32)
        for x, y, w, p in G[c]:                                                                 # p: 種類ごとの確からしさ（0, 1, 2, 3, 5 の順）
            i, j = int(Y + 290 - y), int(x - X + 40)
            if 0 <= i < n and 0 <= j < n:
                W[i, j] += w
                for k, v in zip(KD, p): A[k, i, j] += w * math.log(v + .03)
                for k in (4, 6, 7): A[k, i, j] += w * math.log(.25 * p[0] + .3 * (p[4] if k == 6 else p[1] if k == 7 else 0) + .05)
        sm = lambda a: (bl(a, PVK['s']) + PVK['wide'] * bl(a, PVK['sw']))[40:290, 40:290]; t = sm(W); S = P0 + PVK['a'] * np.stack([sm(a) for a in A]) / np.maximum(1., t / 6.)          # 票が多くても 6 票ぶんまで
        for x, y, k in q:
            i, j = int(Y + 250 - y), int(x - X)
            if (cl[min(249, max(0, i)), min(249, max(0, j))] == 2) != (c == 2) and 0 <= i < 250 and 0 <= j < 250: continue
            yy, xx = np.mgrid[0:250, 0:250]; S[int(k)] += PVK['h'] * np.exp(-((yy - i) ** 2 + (xx - j) ** 2) / 98.)
        S = np.stack([cv2.resize(cv2.GaussianBlur(a, (0, 0), 1.), (1000, 1000), interpolation=cv2.INTER_LINEAR) for a in S]); b = S.argmax(0); s = (C == c) & (cv2.resize(t, (1000, 1000)) > .05) & ~(U & np.isin(b, (4, 6, 7))); M[s] = b[s]
    return M

def cell(X, Y):
    import kerbs as K
    C = K.classes(X, Y)
    if C is None: return None
    from scipy.ndimage import distance_transform_edt as edt
    m, r = 20, .5; n = int((250 + 2 * m) / r); W, T, A, TA = ways(); bx = shapely.box(X - m, Y - m, X + 250 + m, Y + 250 + m); px = lambda q: np.round(np.c_[(q[:, 0] - X + m) / r - .5, (Y + 250 + m - q[:, 1]) / r - .5] * 16).astype(np.int32); L = [np.zeros((n, n), np.int32), np.zeros((n, n), np.int32)]; S = [(0, -1, -1)]
    for i in T.query(bx):
        xy, ped, s, sw = W[i]; d = np.r_[0, np.cumsum(np.hypot(*np.diff(xy, axis=0).T))]; k = max(1, int(round(d[-1] / 25)))
        for a, b in zip(np.linspace(0, d[-1], k + 1)[:-1], np.linspace(0, d[-1], k + 1)[1:]):                                             # 25 m ごとに 1 つの向き
            u = np.r_[a, d[(d > a) & (d < b)], b]; q = np.c_[np.interp(u, d, xy[:, 0]), np.interp(u, d, xy[:, 1])]; v = q[-1] - q[0]; s_ = true_kind(int(i), s, (a + b) / 2, q.mean(0)); S.append((math.atan2(v[1], v[0]) % math.pi, s_, s_ if sw == s and s > 0 else sw)); cv2.polylines(L[int(ped)], [px(q)], False, len(S) - 1, 2, cv2.LINE_8, 4)
    S = np.float64(S); D, I = [], []
    for l in L:
        if (l > 0).any(): d, (i, j) = edt(l == 0, return_indices=True); D.append(d * r); I.append(l[i, j])
        else: D.append(np.full((n, n), 99.)); I.append(np.zeros((n, n), int))
    c = np.s_[int(m / r):-int(m / r), int(m / r):-int(m / r)]; up = lambda a, it=cv2.INTER_NEAREST: cv2.resize(a, (1000, 1000), interpolation=it); Dv, Dp = [up(d[c].astype(np.float32), cv2.INTER_LINEAR) for d in D]; Iv, Ip = [up(i[c].astype(np.float32)).astype(int) for i in I]
    ang, sv, ss, sp = S[:, 0], S[:, 1], S[:, 2], S[:, 1]; M = np.zeros((1000, 1000), int); useP = np.where(C == 1, (Dv > 9) & (Dp < Dv), (Dp < 4.) | (Dv > 14)); a = np.where(useP, ang[Ip], ang[Iv]); q = np.where(useP, sp[Ip], np.where(C == 1, sv[Iv], ss[Iv])); q = np.where((C != 1) & ~useP & (q < 0), 0, q); q[(np.where(useP, Dp, Dv) > 25)] = -1; U = (q < 0) | (C != 1) & ~useP & (np.where(C == 1, sv[Iv], ss[Iv]) < 0); q[q < 0] = 0; M = q
    px2 = lambda q: np.round(np.c_[(q[:, 0] - X) / .25 - .5, (Y + 250 - q[:, 1]) / .25 - .5] * 16).astype(np.int32); Z = np.full((1000, 1000), -1, np.int16)
    for i in sorted(TA.query(bx), key=lambda i: -A[i][0].area):
        for g in getattr(A[i][0], 'geoms', [A[i][0]]):
            if g.geom_type == 'Polygon': o = np.zeros((1000, 1000), np.uint8); cv2.fillPoly(o, [px2(np.array(g.exterior.coords))] + [px2(np.array(h.coords)) for h in g.interiors], 1, cv2.LINE_8, 4); Z[o > 0] = area_kind(A[i][0], A[i][1])
    U &= Z < 0
    M = np.where((Z >= 0) & ((C != 1) | (Dv > 3.5)), Z, M); M = seen(X, Y, C, M, U); f = f'{OUT}/gnd/{X}_{Y}.webp'; g = cv2.resize(cv2.imread(f), (1000, 1000), interpolation=cv2.INTER_AREA).astype(np.float32); g = cv2.GaussianBlur(g, (0, 0), 3); gr = (2 * g[..., 1] - g[..., 0] - g[..., 2]) / (g.sum(-1) + 20)
    M = np.where(C == 3, np.where(gr > .035, 6, 5), np.where((M == 6) & (gr < .02), 5, M)); s_ = cv2.medianBlur(M.astype(np.uint8), 5); k = np.round(a / math.pi * 32).astype(int) % 32; return (s_.astype(int) * 32 + np.where((s_ == 0) | (s_ == 5) | (s_ == 6), 0, k)).astype(np.uint8)

def get(X, Y):
    p, f = f'{OUT}/gnd/{X}_{Y}_m.png', f'{OUT}/gnd/{X}_{Y}_c.png'; import kerbs as K; K.classes(X, Y); dep = [q for q in (f, f'{OUT}/kerb/{X}_{Y}.json', f'{OUT}/gnd/{X}_{Y}_k.png', f'{OUT}/pave/{X}_{Y}.json') if os.path.exists(q)]
    if os.path.exists(p) and all(os.path.getmtime(p) >= os.path.getmtime(q) for q in dep): return cv2.imread(p, -1)
    a = cell(X, Y)
    if a is not None: cv2.imwrite(p + f'.{os.getpid()}.png', a); os.replace(p + f'.{os.getpid()}.png', p)
    return a

if __name__ == '__main__':
    from multiprocessing import Pool
    J = [tuple(map(int, a.split(','))) for a in sys.argv[2:]]; ways()
    def go(a): t = time.time(); m = get(*a); return a, None if m is None else np.bincount((m >> 5).ravel(), minlength=8).tolist(), round(time.time() - t, 1)
    with Pool(int(sys.argv[1])) as p:
        for q in p.imap_unordered(go, J): print(*q, flush=True)
