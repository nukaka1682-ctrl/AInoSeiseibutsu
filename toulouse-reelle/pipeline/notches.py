"""建物の外形図（公図・BD TOPO）の中で、点群では地面が見えている「切れ込み」を切り取る（道や広場から見える所だけ）。
使い方: python3 notches.py find <並列> <半径>  → $OUT/notch_find.pkl（候補）   python3 notches.py make <並列>  → $OUT/notch.pkl（切り取った形。charts.load_cells が差し替える）"""
import sys, os
for k in ('OMP_NUM_THREADS', 'OPENBLAS_NUM_THREADS'): os.environ.setdefault(k, '1')
import glob, math, pickle, time, numpy as np, cv2
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import *
import shapely, shapely.geometry as sg, shapely.affinity
NF, NP = OUT + '/notch_find.pkl', OUT + '/notch.pkl'; _N = None
KEEP = set()                                                                  # 新しい写真で、いまは建っていると分かった所（切らない）

def swap(r):
    """切り取った建物の記録に差し替える（charts.load_cells から）→ 記録のリスト（いくつかに分かれることがある）"""
    global _N
    if _N is None: _N = pickle.load(open(NP, 'rb')) if os.path.exists(NP) else {}
    q = _N.get(r['key']) if _N else None; return [dict(r, **v, key=(*r['key'][:2], r['key'][2] + 10000 * j)) for j, v in enumerate(q)] if q else [r]

def axis(p):
    """建物の辺の、いちばん多い向き（0〜90°）"""
    a = np.array(p.exterior.coords); d = np.diff(a, axis=0); l = np.hypot(*d.T); t = np.arctan2(d[:, 1], d[:, 0]) * 4; return math.atan2((l * np.sin(t)).sum(), (l * np.cos(t)).sum()) / 4

def square(c, th, tol=.42):
    """画素の輪郭 → 建物の向きにそろえた多角形"""
    R = np.array([[math.cos(th), math.sin(th)], [-math.sin(th), math.cos(th)]]); q = c @ R.T; k = cv2.approxPolyDP(q.astype(np.float32).reshape(-1, 1, 2), tol, True)[:, 0]
    if len(k) < 3: return None
    idx = [int(np.argmin(np.hypot(*(q - v).T))) for v in k]; E = []; n = len(q)
    for a, b in zip(idx, idx[1:] + idx[:1]):
        s = q[np.arange(a, b + 1 if b > a else b + n + 1) % n]; d = s[-1] - s[0]; l = np.hypot(*d); an = abs(math.degrees(math.atan2(d[1], d[0]))) % 180
        if an < 24 or an > 156: E.append((np.array([0., 1.]), float(np.median(s[:, 1])), l))
        elif 66 < an < 114: E.append((np.array([1., 0.]), float(np.median(s[:, 0])), l))
        else: m = np.array([-d[1], d[0]]) / max(l, 1e-9); E.append((m, float(np.median(s @ m)), l))
    ch = True
    while ch and len(E) > 3:                                                     # 同じ向きに続く辺は 1 本に
        ch = False
        for i in range(len(E)):
            a, b = E[i], E[(i + 1) % len(E)]
            if abs(a[0] @ b[0]) > .985:
                k_ = a if a[2] >= b[2] else b
                if abs(a[1] * np.sign(a[0] @ b[0]) - b[1]) > .7: E.insert(i + 1, (np.array([-a[0][1], a[0][0]]), None, 0)) if i + 1 <= len(E) and False else None
                E[i] = (k_[0], k_[1], a[2] + b[2]); del E[(i + 1) % len(E)]; ch = True; break
    if len(E) < 3: return None
    P = []
    for a, b in zip(E, E[1:] + E[:1]):
        M = np.array([a[0], b[0]])
        if abs(np.linalg.det(M)) < .15: return None
        P.append(np.linalg.solve(M, [a[1], b[1]]))
    g = sg.Polygon(np.array(P) @ R); return g if g.is_valid and g.area > 1 else None

def find(a):
    """升目の中の候補 → [(key, 建物の面積, 切れ込みの多角形, 面積)]"""
    import civil as CV, facades as F
    X, Y = a; f = f'{OUT}/bld/{X}_{Y}.pkl'; R = []; m = 40; r = .25
    if not os.path.exists(f): return a, R
    bx = (X - m, Y - m, X + 250 + m, Y + 250 + m); b = ras_window('bld', *bx); o = ras_window('oth', *bx); g = np.repeat(np.repeat(ras_window('gnd', *bx), 2, 0), 2, 1)[:b.shape[0], :b.shape[1]]; k3 = np.ones((3, 3), np.uint8); hb = cv2.dilate(np.isfinite(b).astype(np.uint8), k3) > 0; top = np.maximum(np.nan_to_num(b, nan=-1e3), np.nan_to_num(o, nan=-1e3))
    P = F.poses(); C = P['C'][P['use']]; C = C[(C[:, 0] + E0 > bx[0] + 1) & (C[:, 0] + E0 < bx[2] - 1) & (C[:, 1] + N0 > bx[1] + 1) & (C[:, 1] + N0 < bx[3] - 1)]
    if not len(C): return a, R
    n, LB = cv2.connectedComponents(cv2.erode((~hb).astype(np.uint8), k3)); st = np.zeros(n, bool); st[np.unique(LB[((bx[3] - C[:, 1] - N0) / r).astype(int), ((C[:, 0] + E0 - bx[0]) / r).astype(int)])] = True; st[0] = False; ST = cv2.dilate(st[LB].astype(np.uint8), np.ones((5, 5), np.uint8)) > 0          # 写真を撮った道から、地面づたいに行ける所
    for i, q in enumerate(pickle.load(open(f, 'rb'))):
        p = shapely.from_wkb(q['poly']); u = p.bounds
        if q.get('new') or not q['meshes'] or p.area < 25 or u[0] < bx[0] or u[1] < bx[1] or u[2] > bx[2] or u[3] > bx[3]: continue
        s = np.s_[max(0, int((bx[3] - u[3]) / r) - 6):int((bx[3] - u[1]) / r) + 7, max(0, int((u[0] - bx[0]) / r) - 6):int((u[2] - bx[0]) / r) + 7]; x0, y1 = bx[0] + s[1].start * r, bx[3] - s[0].start * r; h, w = b[s].shape; M = CV.fill_poly(p, x0, y1, r, h, w) > 0; zg = q['zg'] + H0
        low = M & ~hb[s] & (g[s] < zg + 1.5) & (top[s] < zg + 2.)
        if low.sum() < 48: continue
        L = cv2.morphologyEx(low.astype(np.uint8), cv2.MORPH_CLOSE, np.ones((5, 5), np.uint8)) & M; L = cv2.morphologyEx(L.astype(np.uint8), cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (7, 7))); n, lab, sa, _ = cv2.connectedComponentsWithStats(L); G = []; th = axis(p)
        for t in range(1, n):
            v = (lab == t).astype(np.uint8)
            if sa[t, 4] * r * r < 3. or not (ST[s] & (cv2.dilate(v, k3) > 0)).any(): continue
            v = cv2.dilate(v, k3); c, _ = cv2.findContours(v, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE); c = max(c, key=cv2.contourArea)[:, 0].astype(float)
            # 輪郭は画素の中心を通るので、半画素ふくらませる
            e = square(np.c_[x0 + (c[:, 0] + .5) * r, y1 - (c[:, 1] + .5) * r], th); e = e.buffer(r / 2, join_style='mitre') if e is not None else None; z = sg.Polygon(np.c_[x0 + (c[:, 0] + .5) * r, y1 - (c[:, 1] + .5) * r]).buffer(r / 2)
            if e is None or e.intersection(z).area < .72 * e.union(z).area: e = z.simplify(.3)
            G.append(e)
        if G:
            U = shapely.union_all(G)
            if U.intersection(p).area < .5 * p.area: R.append(((X, Y, i), p.area, U, round(U.intersection(p).area, 1)))
    return a, R

def cutout(p, U):
    """外形 p から U を切る。細い切れはしは残さない。→ 多角形のリスト（大きい順）"""
    q = p.difference(U); n = U.buffer(1.3); o = q.buffer(-.35, join_style='mitre').buffer(.35, join_style='mitre').intersection(q); q = shapely.set_precision(shapely.make_valid(shapely.union_all([q.difference(n), o.intersection(n)])).buffer(.01).buffer(-.01), .01); return sorted([sg.polygon.orient(g.simplify(.06), 1) for g in getattr(q, 'geoms', [q]) if g.geom_type == 'Polygon' and g.area > 8 and not g.buffer(-.6).is_empty], key=lambda g: -g.area)

def make(c):
    """1 棟: 切り取った外形で、屋根と壁を作り直す"""
    import buildings as BL, roofer, laspy
    key, area, U, _ = c; X, Y, i = key; q = pickle.load(open(f'{OUT}/bld/{X}_{Y}.pkl', 'rb'))[i]; b = shapely.from_wkb(q['poly']).bounds; bx = (b[0] - 3, b[1] - 3, b[2] + 3, b[3] + 3); PT = []
    for f in {lidar_path(x, y) for x in (bx[0], bx[2]) for y in (bx[1], bx[3])}:
        if os.path.exists(f):
            v = laspy.CopcReader.open(f).query(laspy.copc.Bounds(mins=np.array(bx[:2]), maxs=np.array(bx[2:]))); s = np.isin(np.asarray(v.classification), (6, 67)); PT.append(np.c_[np.asarray(v.x)[s], np.asarray(v.y)[s], np.asarray(v.z)[s]])
    A = np.concatenate(PT) if PT else np.zeros((0, 3)); z0 = q['zmin'] - 1.; Q = []
    for p in cutout(shapely.from_wkb(q['poly']), U):
        P = A[shapely.contains_xy(p, A[:, 0], A[:, 1])]
        if len(P) < 20 or len(np.unique((P[:, :2] * 2).astype(int), axis=0)) * .25 < .3 * p.area: continue                          # 屋根の点がない部分は、建っていない
        if len(P) > 25 * p.area: P = P[np.random.default_rng(i).choice(len(P), int(25 * p.area), replace=False)]
        try:
            k = roofer.ReconstructionConfig(); k.floor_elevation = float(z0); k.override_with_floor_elevation = True; k.reconstruction.clip_terrain = False; o = np.array([p.centroid.x, p.centroid.y]); ring = lambda l: [[x - o[0], y - o[1], z0] for x, y in np.array(l.coords)[:-1]]
            ms = roofer.reconstruct((P - np.array([*o, H0])).tolist(), [ring(p.exterior)] + [ring(h) for h in p.interiors], k); d = np.array([o[0] - E0, o[1] - N0, 0.]); ms = [[[np.asarray(l, np.float64) + d for l in y] for y in m] for m in ms]; z = np.concatenate([np.concatenate(y) for m in ms for y in m])[:, 2]
            Q.append(dict(poly=shapely.wkb.dumps(p), meshes=ms, h=float(z.max() - q['zg']), notch=True))
        except Exception as ex: return key, str(ex)[:80]
    return key, Q or None

if __name__ == '__main__':
    from multiprocessing import Pool
    n = int(sys.argv[2]); t0 = time.time()
    if sys.argv[1] == 'find':
        R = float(sys.argv[3]); L = [tuple(map(int, os.path.basename(f)[:-4].split('_'))) for f in glob.glob(OUT + '/bld/*_*.pkl')]; L = sorted(c for c in L if math.hypot(c[0] + 125 - PONT_NEUF[0], c[1] + 125 - PONT_NEUF[1]) < R); A = []
        with Pool(n) as po:
            for _, r in po.imap_unordered(find, L): A += r
        A.sort(key=lambda c: c[0]); pickle.dump(A, open(NF, 'wb')); print(len(L), 'cells', len(A), 'buildings', round(sum(c[3] for c in A)), 'm2', round(time.time() - t0), 's')
    else:
        A = [c for c in pickle.load(open(NF, 'rb')) if c[0] not in KEEP]; D = {}; bad = []
        with Pool(n) as po:
            for k, r in po.imap_unordered(make, A, chunksize=4):
                if isinstance(r, list): D[k] = r
                else: bad.append((k, r))
        pickle.dump(D, open(NP + '.new', 'wb')); print(len(D), 'made', sum(map(len, D.values())), 'parts', len(bad), 'left as they are', bad[:6], round(time.time() - t0), 's →', NP + '.new（確かめてから名前を変える）')
