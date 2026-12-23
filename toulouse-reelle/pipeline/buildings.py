"""建物の形（壁と本物の屋根）を点群から作る。roofer（TU Delft / 3DGI、GPLv3）の Python モジュールを使う。
使い方: <roofer の入った python> buildings.py <x0> <y0> <x1> <y1> <並列数>     （250 m の升目に合わせる）
出力: $OUT/bld/<X>_<Y>.pkl  = [dict(id, src, poly(wkb), zg, h, attr, meshes)]。座標は E0, N0, H0 からの相対（東, 北, 上）"""
import sys, os, json, numpy as np, pickle, time, math
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import *
import shapely, shapely.wkb, shapely.geometry as sg
from shapely.strtree import STRtree
sys.path.insert(0, WORK + '/tools/roofer_build/rooferpy')

BD = OUT + '/bld'; T = 250

def _cache(name, fn):
    p = f'{OUT}/{name}.pkl'
    if os.path.exists(p): return pickle.load(open(p, 'rb'))
    v = fn(); pickle.dump(v, open(p, 'wb')); return v

def clean(p, tol=0.03):
    """ほぼ直線上の点を除き、自己交差を直す"""
    p = shapely.set_precision(shapely.make_valid(p), 0.01)
    if p.geom_type != 'Polygon':
        q = [g for g in getattr(p, 'geoms', []) if g.geom_type == 'Polygon']
        if not q: return None
        p = max(q, key=lambda g: g.area)
    p = p.simplify(tol)
    if p.is_empty or p.geom_type != 'Polygon' or p.area < 3: return None
    return sg.polygon.orient(p, 1)

def footprints():
    """公図の建物 + 公図にない BD TOPO の建物。属性は BD TOPO から重なりの大きいものを移す"""
    C = []; CA = []
    for ft in json.load(open(RAW + '/vec/CADASTRALPARCELS.PARCELLAIRE_EXPRESS_batiment.json')):
        light = 'gère' in (ft['properties'].get('type') or '')
        for r in ft['geometry']['coordinates']:
            p = clean(sg.Polygon([q[:2] for q in r[0]], [[q[:2] for q in h] for h in r[1:]]))
            if p is not None: C.append(p); CA.append(dict(src='cad', light=light))
    B = []; BA = []
    for ft in json.load(open(RAW + '/vec/BDTOPO_V3_batiment.json')):
        a = ft['properties']
        for r in ft['geometry']['coordinates']:
            p = clean(sg.Polygon([q[:2] for q in r[0]], [[q[:2] for q in h] for h in r[1:]]))
            if p is not None:
                B.append(p); BA.append(dict(src='bdt', nat=a['nature'], use=a['usage_1'], light=bool(a['construction_legere']), date=(a['date_d_apparition'] or '')[:4], lv=a['nombre_d_etages'],
                    mur=a['materiaux_des_murs'], toit=a['materiaux_de_la_toiture'], h=a['hauteur'], zs=a['altitude_minimale_sol'], zt=a['altitude_maximale_toit'], st=a['etat_de_l_objet']))
    tr = STRtree(C); tb = STRtree(B)
    for i, p in enumerate(C):
        best = (0, None)
        for j in tb.query(p):
            a = p.intersection(B[j]).area
            if a > best[0]: best = (a, j)
        if best[1] is not None and best[0] > .3 * p.area: CA[i] = {**BA[best[1]], **CA[i], 'light': CA[i]['light'] or BA[best[1]]['light']}
    out = list(zip(C, CA)); nadd = 0
    for j, p in enumerate(B):
        k = tr.query(p); cov = sum(p.intersection(C[i]).area for i in k)
        if cov < .35 * p.area:
            q = p if cov < .02 * p.area else p.difference(shapely.unary_union([C[i].buffer(.02) for i in k]))
            for g in ([q] if q.geom_type == 'Polygon' else getattr(q, 'geoms', [])):
                if g.geom_type == 'Polygon':
                    g = clean(g)
                    if g is not None and g.area > 8 and g.buffer(-.4).area > 0: out.append((g, BA[j])); nadd += 1
    print('footprints: cadastre', len(C), '+ bdtopo', nadd, flush=True)
    return out

def lidar_extra(x0, y0, x1, y1, polys):
    """外形図にないが点群に建物として写っているもの（売店・新しい建物・上屋など）"""
    import cv2
    m = 4; b = ras_window('bld', x0 - m, y0 - m, x1 + m, y1 + m); g = ras_window('gnd', x0 - m, y0 - m, x1 + m, y1 + m); g = np.kron(g, np.ones((2, 2)))
    H, W = b.shape; r = .25
    z0 = np.where(np.isnan(g), np.nanmedian(g) if (~np.isnan(g)).any() else 140, g)
    M = (~np.isnan(b) & (np.nan_to_num(b, nan=0) - z0 > 1.8)).astype(np.uint8); M = cv2.morphologyEx(M, cv2.MORPH_CLOSE, np.ones((3, 3), np.uint8))
    F = np.zeros_like(M)
    for p in polys:
        q = p.buffer(1.0)
        a = np.array(q.exterior.coords); cv2.fillPoly(F, [np.round(np.c_[(a[:, 0] - x0 + m) / r - .5, (y1 + m - a[:, 1]) / r - .5] * 16).astype(np.int32)], 1, cv2.LINE_8, 4)
    M[F > 0] = 0; M = cv2.morphologyEx(M, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (5, 5)))
    n, lab, st, cen = cv2.connectedComponentsWithStats(M, connectivity=4); out = []
    for i in range(1, n):
        ar = st[i, 4] * r * r
        cx, cy = x0 - m + (cen[i][0] + .5) * r, y1 + m - (cen[i][1] + .5) * r
        if ar < 8 or not (x0 <= cx < x1 and y0 <= cy < y1): continue
        c, _ = cv2.findContours((lab == i).astype(np.uint8), cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE); c = max(c, key=cv2.contourArea)
        (ux, uy), (w, h), ang = cv2.minAreaRect(c)
        if w * h > 0 and st[i, 4] / ((w + 1) * (h + 1)) > .8: k = cv2.boxPoints(((ux, uy), (w + 1, h + 1), ang))
        else: k = cv2.approxPolyDP(c, 2.2, True)[:, 0].astype(float)
        if len(k) < 3: continue
        p = clean(sg.Polygon(np.c_[x0 - m + (k[:, 0] + .5) * r, y1 + m - (k[:, 1] + .5) * r]))
        if p is not None and p.area > 6: out.append((p, dict(src='lid', light=ar < 60)))
    return out

def cell(a):
    import roofer, laspy
    X, Y = a; out = f'{BD}/{X}_{Y}.pkl'
    if os.path.exists(out): return X, Y, 'cached'
    t0 = time.time(); FP = _fp(); x0, y0, x1, y1 = X, Y, X + T, Y + T
    ii = FP['tree'].query(sg.box(x0, y0, x1, y1))
    own = [i for i in ii if x0 <= FP['cx'][i] < x1 and y0 <= FP['cy'][i] < y1]
    L = [(FP['p'][i], FP['a'][i], int(i)) for i in own]
    ex = lidar_extra(x0, y0, x1, y1, [FP['p'][i] for i in FP['tree'].query(sg.box(x0 - 5, y0 - 5, x1 + 5, y1 + 5))])
    L += [(p, at, -1) for p, at in ex]
    if not L: pickle.dump([], open(out, 'wb')); return X, Y, 0
    bx = np.array([p.bounds for p, _, _ in L]); wx0, wy0, wx1, wy1 = bx[:, 0].min() - 3, bx[:, 1].min() - 3, bx[:, 2].max() + 3, bx[:, 3].max() + 3
    PT = []; CL = []
    for tx in range(int(wx0 // 1000), int(wx1 // 1000) + 1):
        for ty in range(int(wy0 // 1000), int(wy1 // 1000) + 1):
            f = lidar_path(tx * 1000 + 1, ty * 1000 + 1)
            if not os.path.exists(f): continue
            c = laspy.CopcReader.open(f); q = c.query(laspy.copc.Bounds(mins=np.array([wx0, wy0]), maxs=np.array([wx1, wy1])))
            k = np.asarray(q.classification); s = np.isin(k, (6, 67, 2, 1))
            PT.append(np.c_[np.asarray(q.x)[s], np.asarray(q.y)[s], np.asarray(q.z)[s]]); CL.append(k[s])
    if not PT: return X, Y, 'no lidar'
    P = np.concatenate(PT); C = np.concatenate(CL); O = np.array([E0, N0, H0])
    B = P[(C == 6) | (C == 67)]; G = P[C == 2]; U = P[C == 1]; del P, C
    # 1 m の升目の索引で早く取り出す
    def index(Q):
        k = ((Q[:, 0] - wx0) // 2).astype(np.int64) * 100000 + ((Q[:, 1] - wy0) // 2).astype(np.int64); o = np.argsort(k, kind='stable'); return Q[o], k[o]
    B, kb = index(B); G, kg = index(G); U, ku = index(U)
    def grab(Q, k, b):
        r = []
        a0, a1 = int((b[0] - wx0) // 2), int((b[2] - wx0) // 2); c0, c1 = int((b[1] - wy0) // 2), int((b[3] - wy0) // 2)
        for u in range(a0, a1 + 1):
            i, j = np.searchsorted(k, [u * 100000 + c0, u * 100000 + c1 + 1]); r.append(Q[i:j])
        return np.concatenate(r) if r else Q[:0]
    rng = np.random.default_rng(X * 7 + Y); res = []; ng = 0
    for p, at, fid in L:
        b = p.bounds; shapely.prepare(p); pts = grab(B, kb, b); pts = pts[shapely.contains_xy(p, pts[:, 0], pts[:, 1])]
        g = grab(G, kg, (b[0] - 3, b[1] - 3, b[2] + 3, b[3] + 3)); zg = float(np.percentile(g[:, 2], 10)) if len(g) > 5 else float(at.get('zs') or np.nan)
        zmin = float(np.percentile(g[:, 2], 1)) if len(g) > 5 else zg
        cells = len(np.unique((pts[:, 0] * 2).astype(np.int64) * 10000019 + (pts[:, 1] * 2).astype(np.int64))) * .25 if len(pts) else 0
        cov = cells / p.area
        rec = dict(id=fid, attr=at, poly=shapely.wkb.dumps(p), zg=zg - H0, zmin=zmin - H0, cov=round(cov, 2), meshes=None)
        if np.isnan(zg): continue
        if cov < .35 or len(pts) < 20:
            # 点群（2022 年）に写っていない: 新しい建物か、なくなった建物
            u = grab(U, ku, b); u = u[shapely.contains_xy(p, u[:, 0], u[:, 1])]; u = u[u[:, 2] > zg + 2]
            rec['new'] = True; rec['h'] = at.get('h'); res.append(rec); continue
        if len(pts) > 25 * p.area: pts = pts[rng.choice(len(pts), int(25 * p.area), replace=False)]
        try:
            c = roofer.ReconstructionConfig(); c.floor_elevation = float(zmin - 1.0 - H0); c.override_with_floor_elevation = True; c.reconstruction.clip_terrain = False
            o2 = np.array([p.centroid.x, p.centroid.y]); ring = lambda r_: [[x - o2[0], y - o2[1], zmin - 1.0 - H0] for x, y in np.array(r_.coords)[:-1]]
            q = pts - np.array([o2[0], o2[1], H0]); ms = roofer.reconstruct(q.tolist(), [ring(p.exterior)] + [ring(h) for h in p.interiors], c)
            d = np.array([o2[0] - E0, o2[1] - N0, 0.0])
            rec['meshes'] = [[[np.asarray(r_, np.float64) + d for r_ in poly] for poly in m] for m in ms]
            z = np.concatenate([np.concatenate(poly) for m in ms for poly in m])[:, 2]; rec['h'] = float(z.max() - rec['zg'])
        except Exception as e:
            ng += 1; rec['err'] = str(e)[:100]; rec['h'] = float(np.percentile(pts[:, 2], 80) - zg)
        res.append(rec)
    pickle.dump(res, open(out, 'wb')); return X, Y, len(res), 'extra', len(ex), 'new', sum(1 for r in res if r.get('new')), 'ng', ng, round(time.time() - t0, 1), 's'

_FP = None
def _fp():
    global _FP
    if _FP is None:
        L = _cache('footprints', footprints); p = [a for a, _ in L]
        c = shapely.centroid(np.array(p, object)); _FP = dict(p=p, a=[b for _, b in L], tree=STRtree(p), cx=shapely.get_x(c), cy=shapely.get_y(c))
    return _FP

if __name__ == '__main__':
    os.makedirs(BD, exist_ok=True); x0, y0, x1, y1 = [int(float(v) // T) * T for v in sys.argv[1:5]]; n = int(sys.argv[5]) if len(sys.argv) > 5 else 2
    _fp()
    R = float(sys.argv[6]) if len(sys.argv) > 6 else 1e9
    cells = [(X, Y) for X in range(x0, x1, T) for Y in range(y0, y1, T) if math.hypot(X + T / 2 - PONT_NEUF[0], Y + T / 2 - PONT_NEUF[1]) < R]
    cells.sort(key=lambda c: math.hypot(c[0] + T / 2 - PONT_NEUF[0], c[1] + T / 2 - PONT_NEUF[1]))
    from multiprocessing import Pool
    with Pool(n) as pool:
        for r in pool.imap_unordered(cell, cells): print(*r, flush=True)
    print('ALLDONE', len(cells))
