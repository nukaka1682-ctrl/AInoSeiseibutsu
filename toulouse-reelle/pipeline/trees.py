"""街路樹・庭木・生け垣を、LiDAR の点（2022 年 5〜6 月、葉のある時期）から一本ずつ作る。
樹冠の形は本物の点の集まり（升目）、樹種は市の樹木台帳（なければ OSM）、葉の色は航空写真から。
使い方: python3 trees.py <並列> <X,Y> [X,Y ...]   （250 m の升目の南西の角、L93）
出力 $OUT/tree/X_Y.json : [[種類, x, y, z(根元の標高 m), 高さ m, 幹の太さ cm, 升目 cm, [原点の升目 x,y,z], [大きさ nx,ny,nz], '升目の番号（差分、base64）', [r,g,b]], ...]
種類: 0 プラタナス 1 広葉 2 切れ込みのある葉 3 羽状の葉 4 松 5 針葉（杉・糸杉） 6 ヤシ 7 低木・生け垣（幹なし）"""
import sys, os
for k in ('OMP_NUM_THREADS', 'OPENBLAS_NUM_THREADS'): os.environ.setdefault(k, '1')
import json, time, base64, numpy as np, cv2, laspy
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import *
import facades as F, fetch_ortho as FO
from scipy.spatial import cKDTree
from scipy.ndimage import maximum_filter, gaussian_filter, map_coordinates
cv2.setNumThreads(1)
MG = 14
YOUNG = lambda s, h: int(s) == 1 and h < 9          # 台帳で「若木」
GEN = {0: 'Platanus', 2: 'Quercus Acer Liquidambar Ginkgo Broussonetia Ficus Vitis Crataegus', 3: 'Robinia Fraxinus Gleditsia Styphnolobium Sophora Koelreuteria Melia Juglans Ailanthus Albizia Sorbus Pterocarya Carya Gymnocladus Tipuana Phellodendron Sambucus Tamarix Acacia',
       4: 'Pinus', 5: 'Cedrus Cupressus Thuja Taxus Abies Picea Sequoia Sequoiadendron Metasequoia Taxodium Calocedrus Chamaecyparis Cupressocyparis Juniperus Cryptomeria Pseudotsuga Larix Araucaria Thujopsis Cunninghamia', 6: 'Trachycarpus Phoenix Washingtonia Chamaerops Butia Cordyline Musa Yucca'}
GEN = {g: k for k, v in GEN.items() for g in v.split()}
_K = None
def known():
    """市の台帳と OSM の木。[x, y, 種類, 台帳の高さ, 若さ]"""
    global _K
    if _K is not None: return _K
    p = OUT + '/known_trees.npy'
    if not os.path.exists(p):
        R = []
        for f in json.load(open(RAW + '/vec/city_arbres-urbains.json'))['features']:
            q = f['properties']; g = (q['genre'] or '').strip(); h = {'1': 5, '2': 9.5, '3': 15, '4': 22}.get((q['hauteur_approx_forestry'] or '0')[0], 0); s = (q['stade_dev'] or '0')[0]
            R.append((*f['geometry']['coordinates'][:2], GEN.get(g, 1), h, int(s) if s.isdigit() else 0))
        n = len(R); J = json.load(open(RAW + '/vec/osm_poi.json')); J = J['elements'] if 'elements' in J else J['features']
        for e in J:
            t = e.get('tags') or e.get('properties') or {}
            if t.get('natural') != 'tree': continue
            lon, lat = (e['lon'], e['lat']) if 'lon' in e else e['geometry']['coordinates'][:2]; g = (t.get('genus') or t.get('species') or t.get('taxon') or '').split(' ')[0]; k = GEN.get(g, 5 if t.get('leaf_type') == 'needleleaved' else 1)
            try: h = float(str(t.get('height', 0)).split(' ')[0].replace(',', '.'))
            except ValueError: h = 0
            R.append((lon, lat, k, h, 0))
        A = np.float64(R); A[:, 0], A[:, 1] = to_l93(A[:, 0], A[:, 1]); d, _ = cKDTree(A[:n, :2]).query(A[n:, :2]); A = np.r_[A[:n], A[n:][d > 2.0]]; np.save(p + '.tmp.npy', A); os.replace(p + '.tmp.npy', p)
    _K = np.load(p); return _K

EVER = 'Ligustrum Laurus Eriobotrya Phillyrea Arbutus Photinia Viburnum Elaeagnus Pittosporum Camellia Ilex Citrus Buxus'.split(); EVS = {('Magnolia', 'grandiflora'), ('Magnolia', 'sp.'), ('Quercus', 'ilex'), ('Quercus', 'suber'), ('Prunus', 'laurocerasus'), ('Prunus', 'lusitanica')}
_E = None
def evergreen(x, y):
    """この木は、つやのある濃い緑の常緑樹か（タイサンボク・セイヨウヒイラギガシ・トウネズミモチなど）。x, y = L93 の配列"""
    global _E
    if _E is None:
        p = OUT + '/evergreen.npy'
        if not os.path.exists(p):
            R = [(*f['geometry']['coordinates'][:2], f['properties']['genre'] in EVER or (f['properties']['genre'], f['properties']['espece']) in EVS) for f in json.load(open(RAW + '/vec/city_arbres-urbains.json'))['features']]; J = json.load(open(RAW + '/vec/osm_poi.json')); J = J['elements'] if 'elements' in J else J['features']
            for e in J:
                t = e.get('tags') or e.get('properties') or {}
                if t.get('natural') != 'tree': continue
                lon, lat = (e['lon'], e['lat']) if 'lon' in e else e['geometry']['coordinates'][:2]; g = ((t.get('species') or t.get('taxon') or t.get('genus') or '') + ' ').split(' ')
                if g[0]: R.append((lon, lat, g[0] in EVER or (g[0], g[1]) in EVS))
            A = np.float64(R); A[:, 0], A[:, 1] = to_l93(A[:, 0], A[:, 1]); np.save(p + '.tmp.npy', A); os.replace(p + '.tmp.npy', p)
        A = np.load(p); _E = (cKDTree(A[:, :2]), A[:, 2] > 0)
    d, i = _E[0].query(np.c_[x, y]); return (d < 3.7) & _E[1][i]

def points_ras(X, Y, m):
    """LiDAR の原本を持っていない所（外がわ）: 格子（木の最高点 0.25 m・最低点 0.5 m、未分類の最高点 0.25 m）から、点のかわりを作る。樹冠の表・裏・横と、中の少し"""
    w = (X - m, Y - m, X + 250 + m, Y + 250 + m); v, o, lo = (ras_window(k, *w).astype(np.float32) for k in ('veg', 'oth', 'vlo')); H, W = v.shape; x, y = X - m + (np.arange(W) + .5) * .25, Y + 250 + m - (np.arange(H) + .5) * .25; P = []
    for A, c in ((v, 5), (o, 1)): j, i = np.nonzero(np.isfinite(A)); P.append(np.c_[x[i], y[j], A[j, i], np.full(len(i), c)])
    q = np.where(np.isfinite(v), v, -1e4).reshape(H // 2, 2, W // 2, 2).max((1, 3)); has = (q > 0) & np.isfinite(lo); b = np.where(has, lo, 1e4); q = np.where(has, q, -1e4); X2, Y2 = np.meshgrid(x[::2] + .125, y[::2] - .125); rng = np.random.default_rng(X * 7 + Y); P.append(np.c_[X2[has], Y2[has], b[has], np.full(has.sum(), 4)])
    for k in range(1, 60):
        z = b + .55 * k; on = has & (z < q - .25)
        if not on.any(): break
        inn = np.ones_like(on)
        for a, e in ((0, 1), (0, -1), (1, 1), (1, -1)): qn, bn = np.roll(q, e, a), np.roll(b, e, a); inn &= (bn <= z) & (qn >= z)
        s = on & (~inn | (rng.random(on.shape) < .05)); P.append(np.c_[X2[s], Y2[s], z[s], np.full(s.sum(), 4)])
    return np.concatenate(P)

RASTER = bool(int(os.environ.get('RASTREE', '0')))                                             # 1: 点群の原本のかわりに、格子を使う
def points(X, Y, m, ter=()):
    """窓の中の LiDAR の点（植物と未分類）。ter: この多角形の中は、「建物」の点も未分類として入れる（テラスの日よけ）"""
    if RASTER: return points_ras(X, Y, m)
    from laspy import CopcReader, Bounds
    P = []; x0, y0, x1, y1 = X - m, Y - m, X + 250 + m, Y + 250 + m
    for kx in range(int(x0 // 1000), int(x1 // 1000) + 1):
        for ky in range(int(y0 // 1000), int(y1 // 1000) + 1):
            f = lidar_path(kx * 1000 + 1, ky * 1000 + 1)
            if not os.path.exists(f): continue
            a, b = np.maximum([x0, y0], [kx * 1000, ky * 1000]), np.minimum([x1, y1], [kx * 1000 + 1000, ky * 1000 + 1000])
            q = CopcReader.open(f).query(Bounds(mins=a.astype(float), maxs=b.astype(float))); k = np.asarray(q.classification); s = (k == 1) | ((k >= 3) & (k <= 5)); P.append(np.c_[np.asarray(q.x)[s], np.asarray(q.y)[s], np.asarray(q.z)[s], k[s]])
            if len(ter): import shapely; i = np.nonzero(k == 6)[0]; i = i[np.any([shapely.contains_xy(g.buffer(.2), np.asarray(q.x)[i], np.asarray(q.y)[i]) for g in ter], 0)]; P.append(np.c_[np.asarray(q.x)[i], np.asarray(q.y)[i], np.asarray(q.z)[i], np.ones(len(i))])
    return np.concatenate(P) if P else np.zeros((0, 4))

def vint(a):
    o = bytearray()
    for v in a.tolist():
        while v > 127: o.append(v & 127 | 128); v >>= 7
        o.append(v)
    return base64.b64encode(bytes(o)).decode()

def ortho(kind, X, Y, m, res):
    """航空写真（まわりの升目も）を窓で"""
    n = int(round((250 + 2 * m) / res)); A = np.zeros((n, n, 3), np.uint8); c = int(round(250 / res))
    for i in (-1, 0, 1):
        for j in (-1, 0, 1):
            ax, ay = int(round((i * 250 + m) / res)), int(round((m - j * 250) / res))
            if ax >= n or ay >= n or ax + c <= 0 or ay + c <= 0: continue
            p = FO.get(kind, X + i * 250, Y + j * 250); T = cv2.imread(p) if p else None
            if T is None: continue
            if T.shape[0] != c: T = cv2.resize(T, (c, c), interpolation=cv2.INTER_AREA)
            sx, sy = max(0, -ax), max(0, -ay); w, h = min(c, n - ax) - sx, min(c, n - ay) - sy; A[ay + sy:ay + sy + h, ax + sx:ax + sx + w] = T[sy:sy + h, sx:sx + w]
    return A

def cell(X, Y):
    m = MG; P = points(X, Y, m); K = known(); K = K[(K[:, 0] > X - m) & (K[:, 0] < X + 250 + m) & (K[:, 1] > Y - m) & (K[:, 1] < Y + 250 + m)]
    g = F.fill_nan(ras_window('gnd', X - m - 2, Y - m - 2, X + 252 + m, Y + 252 + m)).astype(np.float32); gz = lambda x, y: map_coordinates(g, [(Y + 252 + m - np.asarray(y)) / .5 - .5, (np.asarray(x) - X + m + 2) / .5 - .5], order=1, mode='nearest')
    hr, ir = ortho('hr', X, Y, m, .2), ortho('irc', X, Y, m, .2); nir, red = ir[..., 2].astype(np.float32), ir[..., 1].astype(np.float32); nd = cv2.dilate((nir - red) / (nir + red + 8), np.ones((5, 5), np.uint8)); pr = ortho('pcrs', X, Y, m, .2).astype(np.float32); ex = cv2.dilate(2 * pr[..., 1] - pr[..., 0] - pr[..., 2], np.ones((5, 5), np.uint8))
    px = lambda x, y: (np.clip(((Y + 250 + m - y) / .2).astype(int), 0, nd.shape[0] - 1), np.clip(((x - X + m) / .2).astype(int), 0, nd.shape[1] - 1))
    h = P[:, 2] - gz(P[:, 0], P[:, 1]); veg = (P[:, 3] >= 3) & (h > .35) & (h < 45) & (nd[px(P[:, 0], P[:, 1])] > .06); oth = P[(P[:, 3] == 1) | (P[:, 3] >= 3)]; ho = h[(P[:, 3] == 1) | (P[:, 3] >= 3)]; V, hv = P[veg, :3], h[veg]
    # 離れ小島の点（雑音）を捨てる
    if len(V) > 50: d, _ = cKDTree(V).query(V, k=6); ok = d[:, 5] < 1.3; V, hv = V[ok], hv[ok]
    # 樹冠の高さの図 → てっぺん
    n = int((250 + 2 * m) / .5); H = np.zeros((n, n), np.float32); ix, iy = np.clip(((V[:, 0] - X + m) / .5).astype(int), 0, n - 1), np.clip(((V[:, 1] - Y + m) / .5).astype(int), 0, n - 1); np.maximum.at(H, (iy, ix), hv.astype(np.float32)); Hs = gaussian_filter(H, 1.6)
    tops = []
    for r, lo, hi in ((3, 2.2, 6), (5, 6, 11), (8, 11, 18), (11, 18, 60)): mx = (maximum_filter(Hs, 2 * r + 1) == Hs) & (H >= lo) & (H < hi); a = np.argwhere(mx); tops += [(X - m + (q[1] + .5) * .5, Y - m + (q[0] + .5) * .5, float(H[q[0], q[1]])) for q in a]
    # 種: 台帳の木 + 台帳にない樹冠のてっぺん
    S = []; at = lambda x, y, r=3: float(H[max(0, int((y - Y + m) / .5) - r):int((y - Y + m) / .5) + r + 1, max(0, int((x - X + m) / .5) - r):int((x - X + m) / .5) + r + 1].max(initial=0))
    for x, y, k, hh, s in K: S.append([x, y, min(at(x, y), 6.5) if YOUNG(s, hh) else at(x, y), int(k), hh, int(s), 1])
    kt = cKDTree(K[:, :2]) if len(K) else None
    for x, y, hh in sorted(tops, key=lambda t: -t[2]):
        rr = max(2.2, .33 * hh)
        if kt is not None and kt.query((x, y))[0] < rr: continue
        if any(q[6] == 0 and np.hypot(q[0] - x, q[1] - y) < rr * .9 for q in S): continue
        S.append([x, y, hh, -1, 0, 0, 0])
    if not S: S = [[X - 99, Y - 99, 1, 7, 0, 0, 0]]
    S = np.array(S, float); lone = S[:, 2] < 1.6; A = np.where(lone, 1e4, 1.0)
    # 点 → 木。水平の距離を木の大きさで割って比べる
    own = np.full(len(V), -1); 
    if len(V):
        W = .18 * S[:, 2] + 1.0; W[lone] = .01; best = np.full(len(V), 1e9); t = cKDTree(S[:, :2]); kk = min(6, len(S)); d, i = t.query(V[:, :2], k=kk); d, i = d.reshape(len(V), kk), i.reshape(len(V), kk); c = d / W[i]; yg = np.array([q[6] > 0 and YOUNG(q[5], q[4]) for q in S]); c[yg[i] & ((hv[:, None] > 7.5) | (d > 2.4))] = 1e6; b = c.argmin(1); own = i[np.arange(len(V)), b]; dd = d[np.arange(len(V)), b]; far = (dd > np.maximum(2.5, .55 * S[own, 2])) | (c.min(1) > 1e5) | ((hv < 1.6) & (dd > .8)); own[far] = -1
        for _ in range(4):                                                                        # 枝先（地面から離れた点）は、つながっている木の物にする
            f = np.nonzero((own < 0) & (hv > 1.5))[0]; a = np.nonzero(own >= 0)[0]
            if not len(f) or not len(a): break
            dd, j = cKDTree(V[a]).query(V[f], distance_upper_bound=1.5); q = np.isfinite(dd); q[q] &= ~((yg[own[a[j[q]]]]) & (hv[f[q]] > 7.5))
            if not q.any(): break
            own[f[q]] = own[a[j[q]]]
    out = []; trk = cKDTree(oth[:, :2]) if len(oth) and not RASTER else None
    def emit(k, x, y, z, hh, dia, vs, pts, col):
        q = np.floor(pts / vs).astype(np.int64); u, cn = np.unique(q, axis=0, return_counts=True)
        if len(u) > 12: d, _ = cKDTree(u).query(u, k=3); u = u[d[:, 2] < 1.8]
        if len(u) < 3: return
        lo = u.min(0); D = u.max(0) - lo + 1; w = u - lo; ids = np.sort(w[:, 2] * D[0] * D[1] + w[:, 1] * D[0] + w[:, 0]); out.append([int(k), round(x, 2), round(y, 2), round(z, 2), round(hh, 1), int(dia), int(round(vs * 100)), lo.tolist(), D.tolist(), vint(np.diff(ids, prepend=0)), [int(v) for v in col]])
    def tint(pts):
        a, b = px(pts[:, 0], pts[:, 1]); top = pts[:, 2] > np.percentile(pts[:, 2], 55); c = hr[a[top], b[top]].astype(np.float32)
        if not len(c) or c.max() == 0: return (92, 104, 62)
        l = c.sum(1); return c[l >= np.percentile(l, 55)].mean(0)[::-1]
    for s in range(len(S)):
        x, y, hh, k, hk, st, kn = S[s]
        if not (X <= x < X + 250 and Y <= y < Y + 250): continue
        pts = V[own == s]; z = float(gz(np.array([x]), np.array([y]))[0]); k = int(k)
        if len(pts) >= 12 and hh >= 1.8:
            a, b = px(pts[:, 0], pts[:, 1]); green = (ex[a, b] > 6).mean()                     # 新しい航空写真で、いまも緑があるか
            if pr.max() > 0 and green < .12 and k != 0 and kn == 0: continue
            top = pts[:, 2].max() - z; ext = np.ptp(pts[:, :2], axis=0).max()
            if k < 0: k = 1 if top > 3.2 else 7
            if trk is not None and top > 3:                                                   # 幹の点があれば、そこに根元を合わせる
                rs = 3.6 if top > 9 else 1.9; j = np.array([q for q in trk.query_ball_point((x, y), rs + 1.2) if .4 < ho[q] < min(2.8, top * .35)], int)
                if len(j) >= 4:
                    q = oth[j]; dq = np.hypot(q[:, None, 0] - q[None, :, 0], q[:, None, 1] - q[None, :, 1]); n0, n1 = (dq < .42).sum(1), ((dq > .6) & (dq < 1.15)).sum(1); ex_ = np.array([np.ptp(q[dq[u] < .42, 2]) for u in range(len(q))]); dc = np.hypot(q[:, 0] - x, q[:, 1] - y)
                    sc = np.where((n0 >= 4) & (ex_ > .8) & (n1 < .7 * n0) & (dc < rs), np.minimum(n0, 14) * np.exp(-dc ** 2 / (2 * (.5 * rs) ** 2)), 0); u = sc.argmax()
                    if sc[u] > 0: x, y = q[dq[u] < .42, :2].mean(0)
            dia = np.clip((.9 * top ** 1.12 + 1.1 * ext) * (1.5 if k == 0 else 1.0), 5, 130) if k != 7 else 0; vs = .4 if top < 4 else .5 if top < 9 else .65 if top < 16 else .8; vs = round(vs * (1.2 if RASTER else 1), 2); emit(k, x, y, z, top, dia, vs, pts, tint(pts))
        elif kn and k >= 0:                                                                   # 台帳にあるが LiDAR に写っていない（あとから植えた若木）
            hh = hk if hk else {1: 4.0, 2: 6.0, 3: 8.0}.get(int(st), 4.5); hh = min(hh, 6.5); a, b = px(np.array([x]), np.array([y])); r = 1 if hh < 5 else 2
            if pr.max() > 0 and ex[max(0, a[0] - 4):a[0] + 5, max(0, b[0] - 4):b[0] + 5].max(initial=0) < 14: continue      # 写真に緑がない → もうない木
            rng = np.random.default_rng(int(abs(x * 13 + y * 7))); q = rng.normal(size=(220, 3)); q /= np.linalg.norm(q, axis=1)[:, None]; q *= rng.uniform(.55, 1, (220, 1)); rad = .23 * hh; q = q * [rad, rad, .33 * hh] + [x, y, z + .66 * hh]; emit(k, x, y, z, hh, 6 + hh, .4, q, tint(q))
    # どの木にも属さない緑（生け垣・低木・つた）は、8 m の区画ごとに
    R = V[own < 0]; R = R[(R[:, 0] >= X) & (R[:, 0] < X + 250) & (R[:, 1] >= Y) & (R[:, 1] < Y + 250)]
    if len(R):
        q = np.floor(R[:, :2] / 8).astype(np.int64); key = q[:, 0] * 100003 + q[:, 1]
        for v in np.unique(key):
            pts = R[key == v]
            if len(pts) < 14: continue
            a, b = px(pts[:, 0], pts[:, 1])
            if pr.max() > 0 and (ex[a, b] > 6).mean() < .2: continue
            hh = pts[:, 2] - gz(pts[:, 0], pts[:, 1])
            if np.percentile(hh, 10) > 1.3: continue                                             # 木からも地面からも離れた点
            c = pts.mean(0); z = float(gz(c[:1], c[1:2])[0]); emit(7, c[0], c[1], z, pts[:, 2].max() - z, 0, .4, pts, tint(pts))
    return out

def run(a):
    X, Y = a; p = f'{OUT}/tree/{X}_{Y}.json'
    if os.path.exists(p): return a, 0
    t = time.time(); o = cell(X, Y); json.dump(o, open(p + '.tmp', 'w'), separators=(',', ':')); os.replace(p + '.tmp', p); return a, len(o), sum(q[0] == 7 for q in o), os.path.getsize(p), round(time.time() - t, 1)

if __name__ == '__main__':
    from multiprocessing import Pool
    os.makedirs(OUT + '/tree', exist_ok=True); known(); L = [tuple(map(int, a.split(','))) for a in sys.argv[2:]]
    with Pool(int(sys.argv[1])) as p:
        for r in p.imap_unordered(run, L): print(*r, flush=True)
