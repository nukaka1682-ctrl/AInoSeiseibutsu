"""遠くの街: 半径 5 km ぶんの建物・地面・木を、ごく少ない形で 1 つのファイルにする。近くのタイルが出ている所は、遊ぶ側で消す。
建物: 本物の外形を少しならし、本物の高さで立てる（塔や教会など高い建物は、本物の屋根の形のまま）。500 m 四方ごとに、大きい建物から順に並べる（遠い所は前の方だけ描けばよい）。
使い方: python3 fond.py <並列> cellules      → $WORK/d3/fond/X_Y.pkl
        python3 fond.py <並列> assemble      → $SORTIE/fond.webp"""
import sys, os, json, math, pickle
for k in ('OMP_NUM_THREADS', 'OPENBLAS_NUM_THREADS'): os.environ.setdefault(k, '1')
W = os.environ['WORK']; sys.path[:0] = [W + '/dev/pipeline', os.path.dirname(os.path.abspath(__file__))]
import numpy as np, cv2, shapely, shapely.geometry as sg, mapbox_earcut as ec
from common import *
import fmt
FO = W + '/d3/fond'; RAS = W + '/out/ras'; V = W + '/out/game/v5'; R_ = 5000
def style(c, key, use):
    """測った壁の色 → 模様と、日の当たり方をならした色（近くのタイルを作っていない所だけで使う）"""
    from construire import rnd
    r = rnd(key); c = np.maximum(np.nan_to_num(np.array(c, float)), 8); y = c @ [.299, .587, .114]; q = c / max(y, 20); q[2] = np.clip(q[2], q[1] * .76, q[1] * .90); q[0] = np.clip(q[0], q[1] * (1.07 + .065 * np.clip((.88 - q[2] / q[1]) / .08, 0, 1)), 1.36); red = q[0] - q[2] if q[0] > q[1] * 1.13 else min(q[0] - q[2], .2); W3 = np.array([.299, .587, .114])
    L = np.clip(y, 95, 195) * .6 + 150 * .4
    if red > .40 and y < 168: m = 'brique'; q = q * .5 + np.array([1.30, .91, .75]) * .5; L = L * .5 + 130 * .5 + 16 * (r - .5)
    elif red > .24: m = 'brique' if y < 128 or r < .3 else 'enduit'; k = .62 if m == 'brique' else .35; q = q * (1 - k) + np.array([1.24, .93, .78]) * k; L = L * .5 + 132 * .5 + 14 * (r - .5) if m == 'brique' else L + 12
    elif red > .07: m = 'enduit'; q = q * .8 + np.array([1.12, .97, .83]) * .2; L += 18
    else: m = 'beton' if r < .3 else 'enduit'; q = q * .5 + np.array([1.06, .99, .9]) * .5; L += 14
    if m == 'enduit': L = L * .3 + .7 * float(np.interp(y, [40, 80, 107, 144, 224], [150, 168, 181, 194, 210]))    # 日かげで撮れた壁を、ほかと同じ明るさにもどす
    q = q / (q @ W3)
    return m, np.clip(q * L, 20, 245)

def cel():
    L = []
    for f in os.listdir(W + '/out/bld'):
        if f.endswith('.pkl'): L.append(tuple(map(int, f[:-4].split('_'))))
    return sorted(L)
def ras(X, Y, k, n, c=None):
    """250 m の升の分（行 0 = 北）"""
    p = f'{RAS}/{X // 1000}_{Y // 1000}_{k}.png'
    if not os.path.exists(p): return None
    a = CACHE.get(p)
    if a is None: CACHE.clear() if len(CACHE) > 8 else 0; a = CACHE[p] = cv2.imread(p, -1)
    s = a.shape[0] // 1000; x, y = (X % 1000) * s, (Y % 1000) * s; return a[a.shape[0] - y - 250 * s:a.shape[0] - y, x:x + 250 * s]
CACHE = {}
def toit(code): return 1 if code == '2' else 2 if code == '3' else 0 if code in ('1', '', '0') else 3
def cellule(a):
    import charts as CH, construire as CO; X, Y = a; out = []; PL = []; q = f'{W}/d3/col/{X}_{Y}.json'; col = json.load(open(q)) if os.path.exists(q) else {}              # construire.py が決めた壁の色
    PAL = []; o = f'{W}/d3/ouv/{X}_{Y}.json'
    if os.path.exists(o): PAL = [v['c'] for v in json.load(open(o)).values() if v['q'] > .4]
    for r in CH.load_cells(X, Y, 0, False):
        at = r.get('attr') or {}; ms = r['meshes'] if r['meshes'] else (CH.new_box(r) if r.get('new') else None)
        if not ms or at.get('src') == 'fen': continue
        p = shapely.affinity.translate(shapely.from_wkb(r['poly']), -E0, -N0); zs, ar, hi = [], [], -99; TR = []
        for m in ms:
            for f in m:
                f = [np.asarray(k, float) for k in f]; n, s = CH.normal(f[0])
                if s < .05 or n[2] < -.1: continue
                TR.append((f, n, s)); hi = max(hi, f[0][:, 2].max())
                if n[2] > .1: zs.append(float(f[0][:, 2].mean())); ar.append(s)
        if not zs: continue
        z1 = float(np.average(zs, weights=ar)); zg = float(r['zg']); H = z1 - zg
        if H < 2.2 or p.area < 25: continue
        c = col.get(str(r['id'])); rn = CO.rnd(r['id'], 'c')
        if c is None: c = PAL[int(rn * len(PAL))] if PAL else [(190, 130, 100), (214, 178, 148), (204, 186, 162), (186, 120, 92), (222, 200, 172)][int(rn * 5)]
        c = np.array(c, float) if str(r['id']) in col else style(c, r['id'], at.get('use'))[1]; t = toit(str(at.get('toit') or '')[:1]); t = 3 if t == 0 and len(zs) == 1 and p.area > 350 else t
        if hi - z1 > 5.5 or CH.HOLY & {at.get('nat')} or at.get('use') == 'Religieux':       # 教会・塔など、高さに差がある建物: 3 m ごとの段に分けて立てる
            ET = {}
            for f, n, s in TR:
                if n[2] > .1 and s > .4: ET.setdefault(round((float(f[0][:, 2].mean()) - zg) / 3), []).append(f)
            for e, F in sorted(ET.items()):
                if e < 1: continue
                u = shapely.unary_union([sg.Polygon(f[0][:, :2]).buffer(.15, join_style='mitre') for f in F if len(f[0]) > 2]).buffer(-.1, join_style='mitre').simplify(.7)
                for q in getattr(u, 'geoms', [u]):
                    if q.geom_type == 'Polygon' and q.area > (5 if e > 6 else 14): PL.append((sg.Polygon(q.exterior), zg - 1.2, float(np.mean([f[0][:, 2].mean() for f in F])), c, t))
            continue
        out.append([p, zg - 1.2, z1, c, t])
    import oeuvres as OE; g_ = OE.GRAVE; q = E0 + g_['c'][0], N0 + g_['c'][1]
    if X <= q[0] < X + 250 and Y <= q[1] < Y + 250:                                 # ラ・グラーヴの青緑の丸屋根: 円い段を重ねる
        for z0, z1, r_, t_, c_ in ((22, 38.6, 12.9, 4, g_['col']), (38, 42, 12.3, 4, (112, 138, 126)), (42, 46, 11., 4, (112, 138, 126)), (46, 49.5, 8.6, 4, (112, 138, 126)), (49.5, 52, 5.4, 4, (112, 138, 126)), (52, 60, 2.3, 4, (112, 128, 118))): PL.append((sg.Point(*g_['c']).buffer(r_, 4), z0, z1, np.array(c_, float), t_))
    # となりどうしで高さと屋根が近い建物は、1 つにまとめる
    out.sort(key=lambda v: -v[0].area); tr = shapely.STRtree([v[0] for v in out]) if out else None; used = set(); G = []
    for i, v in enumerate(out):
        if i in used: continue
        used.add(i); g = [v]
        for k in tr.query(v[0].buffer(.4), predicate='intersects'):
            w = out[k]
            if k not in used and abs(w[2] - v[2]) < 1.3 and w[4] == v[4] and sum(abs(w[3] - v[3])) < 40: used.add(k); g.append(w)
        ar = [q[0].area for q in g]; u = shapely.unary_union([q[0].buffer(.35, join_style='mitre') for q in g]).buffer(-.35, join_style='mitre').simplify(.9)
        for p in getattr(u, 'geoms', [u]):
            if p.geom_type == 'Polygon' and p.area > 25:
                p = sg.Polygon(p.exterior, [h for h in p.interiors if sg.Polygon(h).area > 40]); G.append((p, min(q[1] for q in g), float(np.average([q[2] for q in g], weights=ar)), np.average([q[3] for q in g], axis=0, weights=ar), g[0][4]))
    # 木: 16 m ごとに、こずえの高さと広さ
    T = []; ve, gd, it = ras(X, Y, 'veg', 1), ras(X, Y, 'gnd', 1), ras(X, Y, 'int', 1)
    if ve is not None and gd is not None:
        z = cv2.resize(gd.astype(np.float32), (1000, 1000), interpolation=cv2.INTER_NEAREST); ok = z > 0; zm = np.median(z[ok]) if ok.any() else 0; z = np.where(ok, z, zm); h = (ve - z) / 100.; big = (ve > 0) & (h > 3.5) & (h < 40); n = 16
        for j in range(n):
            for i in range(n):
                y0, x0 = int(j * 62.5), int(i * 62.5); w = big[y0:y0 + 62, x0:x0 + 62]; s = w.mean()
                if s < .16: continue
                yy, xx = np.nonzero(w); hh = h[y0:y0 + 62, x0:x0 + 62][w]; T.append((X - E0 + (x0 + xx.mean()) / 4, Y - N0 + 250 - (y0 + yy.mean()) / 4, float(np.median(z[y0:y0 + 62, x0:x0 + 62])) / 100 - 40, float(np.percentile(hh, 88)), float(min(9.5, 15.6 * math.sqrt(s) * .62))))
    # 地面: 31.25 m ごとの高さと色（芝 = 点群の反射が強い所）
    S = np.zeros((8, 8, 3), np.uint8); Z = np.full((8, 8), np.nan)
    if gd is not None:
        g = gd.astype(np.float32)
        for j in range(8):
            for i in range(8):
                w = g[int(j * 62.5):int((j + 1) * 62.5), int(i * 62.5):int((i + 1) * 62.5)]; w = w[w > 0]; Z[7 - j, i] = np.median(w) / 100 - 40 if len(w) > 8 else np.nan; v = 0
                if it is not None: k = it[int(j * 125):int((j + 1) * 125), int(i * 125):int((i + 1) * 125)]; m = (k[..., 1] > 20); v = float((k[..., 0][m] > 118).mean()) if m.sum() > 50 else 0
                v = min(1, max(0, v * 1.5 - .15)); S[7 - j, i] = np.array([134, 126, 116]) * (1 - v) + np.array([96, 112, 58]) * v
    wa = []; dk = []
    for i in (0, 1):
        for j in (0, 1):
            t = (int((X - E0) // 125) + i, int((Y - N0) // 125) + j); q = fmt.tile(V, *t)
            if not q: continue
            O = np.array([t[0] * 125, t[1] * 125, 0.])
            if q.get('wa'): wa.append((fmt.undelta(q['wa']['p'], 3) / 100. + O)[fmt.unhwm(q['wa']['i']).reshape(-1, 3)])
            if q.get('d') and q.get('wa'): dk.append((fmt.undelta(q['d']['p'], 3) / 100. + O)[fmt.unhwm(q['d']['i']).reshape(-1, 3)])
    os.makedirs(FO, exist_ok=True); pickle.dump(dict(G=[(shapely.to_wkb(p), *v) for p, *v in G + PL], T=T, Z=Z, S=S, wa=wa, dk=dk), open(f'{FO}/{X}_{Y}.pkl', 'wb'), 4); return a, len(G), len(PL), len(T)

ROOF = [(178, 122, 92), (96, 96, 102), (152, 158, 162), (158, 154, 146), (112, 138, 126)]
def assemble():
    import emballer as EM; L = cel(); D = {c: pickle.load(open(f'{FO}/{c[0]}_{c[1]}.pkl', 'rb')) for c in L if os.path.exists(f'{FO}/{c[0]}_{c[1]}.pkl')}; B = {}
    for (X, Y), d in D.items(): B.setdefault((int((X - E0) // 500), int((Y - N0) // 500)), []).append(((X, Y), d))
    # 地面の高さは全体で 1 枚にして、すき間をうめる
    n = 2 * R_ // 250 * 8 + 32; x0 = y0 = -(n // 2); Z = np.full((n, n), np.nan); S = np.zeros((n, n, 3), np.float32)
    for (X, Y), d in D.items(): i, j = int((X - E0) / 31.25) - x0, int((Y - N0) / 31.25) - y0; Z[j:j + 8, i:i + 8] = d['Z']; S[j:j + 8, i:i + 8] = d['S']
    wm = np.zeros((n, n), np.uint8); wz = np.full((n, n), np.nan)
    for d in D.values():
        for t in d['wa']:
            for q in t: cv2.fillConvexPoly(wm, np.round((q[:, :2] / 31.25 - [x0, y0] - .5) * 16).astype(np.int32), 1, shift=4)
    Z[(wm > 0)] = np.nan; ok = ~np.isnan(Z); _, lb = cv2.distanceTransformWithLabels((~ok).astype(np.uint8), cv2.DIST_L2, 5, labelType=cv2.DIST_LABEL_PIXEL); v = np.zeros(lb.max() + 1); v[lb[ok]] = Z[ok]; c = np.zeros((lb.max() + 1, 3)); c[lb[ok]] = S[ok]; Z = v[lb]; S = np.where(ok[..., None], S, c[lb]).astype(np.float32); S = cv2.GaussianBlur(S, (0, 0), .7)
    Z = np.where(wm > 0, Z - 9, Z)                                              # 川底（水面は別の形）
    nod = lambda M: (M[:-1, :-1] + M[1:, :-1] + M[:-1, 1:] + M[1:, 1:]) / 4.
    ZN = nod(Z); SN = nod(S); out = []; tot = [0, 0, 0]; N_ = {}
    for (I, J), cs in sorted(B.items()):
        O = np.array([I * 500, J * 500]); E = []; tri = []; A = {}
        for (X, Y), d in cs:
            for w, z0, z1, col, t in d['G']: p = shapely.from_wkb(w); E.append((p.area * .2 + (z1 - z0) ** 2 * 3, p, z0, z1, col, t))
        E.sort(key=lambda e: -e[0]); V_, nr, H, CC, ix, ni, tt = [], [], [], [], [], [], []
        for _, p, z0, z1, col, t in E:
            R = [np.array(r.coords)[:-1] for r in [sg.polygon.orient(p).exterior, *sg.polygon.orient(p).interiors]]; V = np.round((np.concatenate(R) - O) * 8).astype(int); e = np.cumsum([len(r) for r in R]); K = ec.triangulate_int32(V.astype(np.int32), e.astype(np.uint32)).reshape(-1, 3); a = V[K]; f = (a[:, 1, 0] - a[:, 0, 0]) * (a[:, 2, 1] - a[:, 0, 1]) - (a[:, 2, 0] - a[:, 0, 0]) * (a[:, 1, 1] - a[:, 0, 1]); K = K[f != 0]; f = f[f != 0]; K[f < 0] = K[f < 0][:, ::-1]
            c = p.representative_point(); V_.append(V); nr.append([len(r) for r in R]); H.append((round(z0 * 10), round(z1 * 10))); CC.append((*np.clip(np.round(col / 6) * 6, 0, 255), t)); ix.append(K.ravel()); ni.append(len(K)); tt.append((int((c.x - O[0]) // 125) & 3) | (int((c.y - O[1]) // 125) & 3) << 2)
        if V_: V = np.concatenate(V_); A['G.x'] = V[:, 0].astype(np.int16); A['G.y'] = V[:, 1].astype(np.int16); A['G.r'] = np.array([v for q in nr for v in q], np.uint16); A['G.n'] = np.array([len(q) for q in nr], np.uint8); h = np.array(H); A['G.b'] = h[:, 0].astype(np.int16); A['G.h'] = h[:, 1].astype(np.int16); A['G.c'] = np.array(CC, np.uint8).T.ravel(); A['G.px'] = np.concatenate(ix).astype(np.uint16); A['G.k'] = np.array(ni, np.uint16); A['G.t'] = np.array(tt, np.uint8)
        q = []; qc = []; qt = []
        for T, up, col, t in tri:
            q.append(T - [*O, 0]); qc += [(*np.clip(ROOF[t] if u else np.asarray(col), 0, 255),) for u in up]; m = T[:, :, :2].mean((0, 1)) - O; qt += [(int(m[0] // 125) & 3) | (int(m[1] // 125) & 3) << 2] * len(T)
        for (X, Y), d in cs:
            for T in d['dk']:
                e = T[:, 1] - T[:, 0]; f = T[:, 2] - T[:, 0]; w = np.abs(np.cross(e, f)[:, 2]) > 3; T = T[w]; q.append(T - [*O, 0]); qc += [(150, 142, 132)] * len(T); m = T.mean(1)[:, :2] - O; qt += [(int(a // 125) & 3) | (int(b // 125) & 3) << 2 for a, b in m]
        q = [a for a in q if len(a)]
        if q: q = np.round(np.concatenate(q) * 10).astype(np.int16); A['P.p'] = q.reshape(-1, 3).T.ravel(); A['P.c'] = np.array(qc, np.uint8).T.ravel(); A['P.t'] = np.array(qt, np.uint8)
        T = np.array([t for _, d in cs for t in d['T']])
        if len(T): T = T[np.argsort(-T[:, 4] * T[:, 3])]; k = np.random.RandomState(1).permutation(len(T)); T = T[k]; A['T.p'] = np.round(np.c_[(T[:, 0] - O[0]) * 10, (T[:, 1] - O[1]) * 10, T[:, 2] * 10, T[:, 3] * 10, T[:, 4] * 10]).astype(np.int16).T.ravel()
        i, j = int(I * 16 - x0) - 1, int(J * 16 - y0) - 1; z = ZN[j:j + 17, i:i + 17]; A['S.h'] = np.round(z * 10).astype(np.int16).ravel(); A['S.c'] = SN[j:j + 17, i:i + 17].round().astype(np.uint8).transpose(2, 0, 1).ravel(); e = wm[j + 1:j + 17, i + 1:i + 17]; A['S.w'] = e.astype(np.uint8).ravel()
        W_ = [t for _, d in cs for t in d['wa']]
        if W_:
            T = np.concatenate(W_); u = shapely.unary_union([sg.Polygon(q[:, :2] - O).buffer(.05) for q in T]).simplify(1.5); x = []; k = []; b = 0
            for p in getattr(u, 'geoms', [u]):
                if p.geom_type != 'Polygon' or p.area < 60: continue
                p = sg.polygon.orient(p); R = [np.array(r.coords)[:-1] for r in [p.exterior, *p.interiors]]; V = np.round(np.concatenate(R) * 8).astype(int); K = ec.triangulate_int32(V.astype(np.int32), np.cumsum([len(r) for r in R]).astype(np.uint32)).reshape(-1, 3); a = V[K]; f = (a[:, 1, 0] - a[:, 0, 0]) * (a[:, 2, 1] - a[:, 0, 1]) - (a[:, 2, 0] - a[:, 0, 0]) * (a[:, 1, 1] - a[:, 0, 1]); K = K[f != 0]; f = f[f != 0]; K[f < 0] = K[f < 0][:, ::-1]; c = Z_ = np.median(T[:, :, 2]); x.append(np.c_[V, np.full(len(V), round(Z_ * 10))]); k.append(K + b); b += len(V)
            if x: x = np.concatenate(x); A['W.p'] = x.astype(np.int16).T.ravel(); A['W.px'] = np.concatenate(k).ravel().astype(np.uint16)
        here = {(int((X - E0) // 250), int((Y - N0) // 250)) for (X, Y), _ in cs}; A['S.v'] = np.array([(I * 2 + a // 2, J * 2 + b // 2) in here for b in range(4) for a in range(4)], np.uint8)
        tot[0] += len(E); tot[1] += len(A.get('P.t', [])); tot[2] += len(T); out.append((f'{I}_{J}', EM.paquet(dict(i=I, j=J), A)))
    od = os.environ.get('SORTIE', W + '/d3/web'); EM.boite(od + '/fond.webp', out); print(len(out), tot, os.path.getsize(od + '/fond.webp') // 1024, 'Ko')
if __name__ == '__main__':
    from multiprocessing import Pool
    if sys.argv[2] == 'assemble': assemble()
    else:
        L = [c for c in cel() if not os.path.exists(f'{FO}/{c[0]}_{c[1]}.pkl')] if sys.argv[2] == 'cellules' else [tuple(map(int, a.split(','))) for a in sys.argv[2:]]
        with Pool(int(sys.argv[1])) as p:
            for r in p.imap_unordered(cellule, L): print(r, flush=True)
