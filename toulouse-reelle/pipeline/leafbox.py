"""点群で「建物」に分類されてしまった、生け垣・木・つたの固まり。箱にはせず、葉の固まりとして置く。
見分け方: 点群だけから見つけた箱（lid）のうち、赤外の新しい航空写真で屋根が緑で、その上に木の点が重なっていない物（木の下の小屋は残す）。写真で壁が見えている物も残す。
使い方: python3 leafbox.py <並列> [X,Y …]  → $OUT/leaf/X_Y.json {no: [箱の記録の番号 …], tr: [trees.py と同じ形の木 …]}。ghosts.hit() が no を、pack.py が tr を読む"""
import sys, os, json, math, glob, pickle
for k in ('OMP_NUM_THREADS', 'OPENBLAS_NUM_THREADS'): os.environ.setdefault(k, '1')
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import numpy as np, cv2, shapely
from common import *
LD = OUT + '/leaf'; _D = {}

def load(X, Y):
    if (X, Y) not in _D: f = f'{LD}/{X}_{Y}.json'; _D[X, Y] = json.load(open(f)) if os.path.exists(f) else dict(no=[], tr=[])
    return _D[X, Y]

def hit(k): return int(k[2]) in load(k[0], k[1])['no']

def mask(p, X, Y, m, res, n):
    M = np.zeros((n, n), np.uint8)
    for g in getattr(p, 'geoms', [p]):
        if g.geom_type == 'Polygon' and not g.is_empty: cv2.fillPoly(M, [np.round((np.array(g.exterior.coords)[:, :2] - [X - m, Y - m]) * [1, -1] / res + [0, n] - .5).astype(np.int32)], 1)
    return M > 0

def raw(p):
    """多角形の中の、地面と雑音のほかの点"""
    from laspy import CopcReader, Bounds
    q = p.buffer(.15); x0, y0, x1, y1 = q.bounds; o = []
    for kx in range(int(x0 // 1000), int(x1 // 1000) + 1):
        for ky in range(int(y0 // 1000), int(y1 // 1000) + 1):
            f = lidar_path(kx * 1000 + 1, ky * 1000 + 1)
            if not os.path.exists(f): continue
            a, b = np.maximum([x0, y0], [kx * 1000, ky * 1000]), np.minimum([x1, y1], [kx * 1000 + 1000, ky * 1000 + 1000]); r = CopcReader.open(f).query(Bounds(mins=a.astype(float), maxs=b.astype(float))); c = np.asarray(r.classification); k = np.isin(c, (1, 3, 4, 5, 6)); P = np.c_[np.asarray(r.x), np.asarray(r.y), np.asarray(r.z)][k]; o.append(P[shapely.contains_xy(q, P[:, 0], P[:, 1])] if len(P) else P)
    return np.concatenate(o) if o else np.zeros((0, 3))

def leaves(P, z0, hr, X, Y):
    """点 → 葉の升目。上の面と、外がわの側面を葉でうめる（中は空）"""
    import trees as TR
    h = P[:, 2] - z0; P, h = P[h > .3], h[h > .3]
    if len(P) < 6: return None
    top = float(np.percentile(h, 97)); vs = .3 if top < 3.2 else .4 if top < 5 else .5 if top < 9 else .65; ij = np.floor(P[:, :2] / vs).astype(np.int64); lo = ij.min(0) - 1; n = ij.max(0) - lo + 2; H = np.zeros((n[1], n[0]), np.float32); np.maximum.at(H, (ij[:, 1] - lo[1], ij[:, 0] - lo[0]), h.astype(np.float32))
    M = cv2.morphologyEx((H > 0).astype(np.uint8), cv2.MORPH_CLOSE, np.ones((3, 3), np.uint8)) > 0; H = np.where(H > 0, H, cv2.dilate(H, np.ones((3, 3), np.uint8)) * M); base = .05 if top < 3.6 else max(.8, .3 * top); g = np.random.default_rng(int(P[0, 0] * 7) % 2 ** 31); I = []
    for j, i in zip(*np.nonzero(M)):
        k1 = int(max(H[j, i], base + vs) / vs); k0 = int(base / vs); low = min(H[v, u] for v, u in ((j - 1, i), (j + 1, i), (j, i - 1), (j, i + 1)) if 0 <= v < H.shape[0] and 0 <= u < H.shape[1])
        for k in range(k0, k1 + 1):
            if (k >= k1 - 1 or k * vs > low - vs) and g.random() < .92: I.append((i, j, k))
    I = np.array(I, np.int64)
    if len(I) < 4: return None
    kz = int(math.floor(z0 / vs)); a = I.min(0); D = I.max(0) - a + 1; w = I - a; ids = np.sort(w[:, 2] * D[0] * D[1] + w[:, 1] * D[0] + w[:, 0]); r, c = np.clip(((Y + 260 - P[:, 1]) / .2).astype(int), 0, hr.shape[0] - 1), np.clip(((P[:, 0] - X + 10) / .2).astype(int), 0, hr.shape[1] - 1); q = hr[r, c].astype(np.float32); l = q.sum(1); col = q[l >= np.percentile(l, 55)].mean(0)[::-1]
    if not col[1] >= max(col[0] * .97, col[2] * .97): col = np.array([92., 106., 66.])
    x, y = P[:, :2].mean(0); return [7 if top < 3.6 else 1, round(float(x), 2), round(float(y), 2), round(z0, 2), round(top, 1), 0 if top < 3.6 else int(np.clip(2.2 * top, 6, 40)), int(round(vs * 100)), [int(lo[0] + a[0]), int(lo[1] + a[1]), int(kz + a[2])], [int(v) for v in D], TR.vint(np.diff(ids, prepend=0)), [int(v) for v in col]]

def cell(a):
    import trees as TR, canopy as CN
    X, Y = a; f = f'{OUT}/bld/{X}_{Y}.pkl'; o = dict(no=[], tr=[]); R = pickle.load(open(f, 'rb')) if os.path.exists(f) else []; L = [(k, r) for k, r in enumerate(R) if r['id'] == -1 and r.get('attr', {}).get('src') == 'lid' and r.get('meshes')]
    if L:
        I = TR.ortho('irc', X, Y, 10, .2).astype(np.float32); nd = (I[..., 2] - I[..., 1]) / np.maximum(I[..., 2] + I[..., 1], 1.); veg = ras_window('veg', X - 10, Y - 10, X + 260, Y + 260); hr = None; e = f'{OUT}/exist/{X}_{Y}.json'; E = json.load(open(e)) if os.path.exists(e) else {}
        for k, r in L:
            p = shapely.from_wkb(r['poly']); q = p.buffer(-.4); m = mask(q if not q.is_empty else p, X, Y, 10, .2, nd.shape[0]); v = nd[m]
            if len(v) < 5 or np.median(v) < .2 or (v > .15).mean() < .75: continue
            t = veg[mask(p, X, Y, 10, 270 / veg.shape[0], veg.shape[0])]; s = E.get(str(k)); top = float(np.max([np.asarray(q[0])[:, 2].max() for u in r['meshes'] for q in u]))
            if len(t) and (t - H0 > top + .4).mean() > .3 or s and s[1] >= .5 and s[3] >= 2 or CN.which(dict(r, key=(X, Y, k))): continue
            if hr is None: hr = TR.ortho('hr', X, Y, 10, .2)
            o['no'].append(k); w = leaves(raw(p), r['zg'] + H0, hr, X, Y); o['tr'] += [w] if w else []
    json.dump(o, open(f'{LD}/{X}_{Y}.json~', 'w'), separators=(',', ':')); os.replace(f'{LD}/{X}_{Y}.json~', f'{LD}/{X}_{Y}.json'); return a, 'boxes', len(L), 'green', len(o['no']), 'trees', len(o['tr'])

def safe(a):
    try: return cell(a)
    except Exception as e:
        import traceback; traceback.print_exc(); return a, 'ERR', repr(e)[:200]

if __name__ == '__main__':
    from multiprocessing import Pool
    os.makedirs(LD, exist_ok=True); L = [tuple(map(int, a.split(','))) for a in sys.argv[2:]] or [tuple(map(int, os.path.basename(f)[:-4].split('_'))) for f in sorted(glob.glob(OUT + '/bld/*.pkl'))]
    with Pool(int(sys.argv[1]), maxtasksperchild=20) as p:
        for r in p.imap_unordered(safe, L): print(*r, flush=True)
