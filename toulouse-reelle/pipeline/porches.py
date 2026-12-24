"""建物の下を通り抜ける道（ポーチ）。BD TOPO の道の線が建物をくぐる所を探し、壁に口をあけ、中の側面と天井を作る。
find() … [dict(c 中心線 (n,2), w 幅, h 高さ, z 両端の地面 (2,), p 通り道の多角形)]（原点からの m）。$OUT/porch.pkl に置く"""
import sys, os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import numpy as np, pickle, glob, shapely, shapely.ops, shapely.affinity, shapely.geometry as sg
from common import *
# 実際の写真を壁の面に引きのばして読み取った口の形。(x, y): 線の真ん中。
# off = (始点側, 終点側) 口の中心のずれ（外から見て右が正）、w 幅、h 高さ、top = 天井の形 cham 角を落とす / arc 半円 / round 角が丸い、r = その大きさ、ok = 写真で通れると確かめた、skip = 門が閉まっている・建物の入口で道ではない
FIX = {(-212, 465): dict(skip='門'), (-664, -185): dict(off=(2., -2.), w=3.4, h=3.15), (-158, 682): dict(w=4., h=4.), (-183, 698): dict(off=(-4., 4.), w=2.7, h=3.2), (-126, 558): dict(w=3.6, h=3.6),
       (749, 285): dict(off=(-.25, .25), w=5.1, h=5.5), (797, 284): dict(off=(.45, -1.4), w=5., h=5.3), (837, 225): dict(h=3.4), (-888, 696): dict(w=8.6, h=5.95, post=[(.03, -3.4, .33), (.03, 3.1, .36), (.97, -3.1, .35), (.97, 3.4, .35)]), (863, 378): dict(off=(-1.4, 1.4), w=8.2, h=3.6, post=[(.04, -.45, .25), (.5, -.45, .25), (.96, -.45, .25)]),
       (1019, 371): dict(w=3.2, h=3.5), (-1336, -79): dict(skip='車庫'), (-155, 1349): dict(off=(-.3, .3), w=4.6, h=5.3), (-943, 1127): dict(off=(-4.6, 4.6), w=4.2, h=4.3), (1234, 394): dict(skip='門'), (-260, -1372): dict(skip='ひさし'),
       (1366, -209): dict(h=4.1), (-17, -1509): dict(w=4.4, h=3.6), (-736, 1532): dict(off=(.7, -.7), w=4.6, h=5.4, top='cham', r=1.4), (4, -1565): dict(off=(.6, -.6), w=7.2, h=5.2), (-1809, -363): dict(off=(.5, -.5), w=8.4, h=3.9),
       (-1968, 395): dict(off=(-.15, .15), w=8.6, h=4.4, post=[(.1, .1, .1), (.5, .1, .1), (.9, .1, .1)]), (-1844, -764): dict(h=4.3), (-219, 2013): dict(off=(-2.8, 3.9), w=2.5, h=2.7), (-1122, 1899): dict(w=5.), (1693, -1187): dict(w=5.6, h=6.4, top='arc', r=2.8),
       (-820, 2358): dict(off=(-.4, .2), w=5., h=2.7), (1102, 2153): dict(h=4.6), (1236, 2094): dict(off=(.5, -.5), w=7.4, h=4.5), (-483, 2525): dict(off=(2.7, -2.7), w=5., h=3.7), (1439, 2042): dict(w=9.4, h=4.85, top='round', r=1.3), (-1911, -1782): dict(w=5.6, h=3.1),
       (-351, 1340): dict(off=(-.9, .9), w=14., h=9.5), (1291, 1254): dict(off=(.25, -.25), w=14.5, h=24.6, z=(20.2, 20.4)), (-476, 117): dict(ok=1, off=(-1.4, 1.), w=4.8, h=5.1, top='cham', r=.65)}

def _bld(R):
    import decks as DK; B = []
    for f in glob.glob(OUT + '/bld/*_*.pkl'):
        X, Y = map(int, os.path.basename(f)[:-4].split('_'))
        if math.hypot(X + 125 - PONT_NEUF[0], Y + 125 - PONT_NEUF[1]) > R + 180: continue
        for r in pickle.load(open(f, 'rb')):
            if DK.hit(r) or not r.get('meshes'): continue
            B.append((shapely.affinity.translate(shapely.from_wkb(r['poly']), -E0, -N0).buffer(0), r['h'] or 0, r['id']))
    return B

def find(R=2700., say=False):
    import civil as CV, facades as F
    B = _bld(R); T = shapely.STRtree([b[0] for b in B]); L = []; O = []
    for f in CV.vec('BDTOPO_V3_troncon_de_route'):
        p = f['properties']; g = shapely.affinity.translate(shapely.force_2d(sg.shape(f['geometry'])), -E0, -N0)
        if str(p.get('position_par_rapport_au_sol') or '0').startswith('-') or p.get('nature') == 'Escalier' or math.hypot(g.centroid.x + E0 - PONT_NEUF[0], g.centroid.y + N0 - PONT_NEUF[1]) > R: continue
        q = [i for i in T.query(g) if B[i][0].intersection(g).length > .4]
        if not q: continue
        s = g.intersection(shapely.union_all([B[i][0].buffer(.35, join_style='mitre') for i in q]).buffer(-.35, join_style='mitre'))
        for c in (s.geoms if hasattr(s, 'geoms') else [s]):
            if c.geom_type == 'LineString' and c.length > .5: L.append((c, p))
    # つながる切れはしをまとめ、両端が外に出ているものだけ残す
    M = shapely.ops.linemerge([c for c, _ in L]); M = list(M.geoms) if hasattr(M, 'geoms') else [M]; tr = shapely.STRtree([c for c, _ in L])
    for c in M:
        if c.length < 2.5: continue
        P = max((L[i][1] for i in tr.query(c.buffer(.2)) if L[i][0].intersection(c.buffer(.2)).length > .4), key=lambda p: p.get('nature') != 'Sentier'); q = [i for i in T.query(c) if B[i][0].intersection(c).length > .4]; u = shapely.union_all([B[i][0].buffer(.35, join_style='mitre') for i in q]).buffer(-.35, join_style='mitre'); a, b = np.array(c.coords[0]), np.array(c.coords[-1]); m = c.interpolate(.5, normalized=True)
        why = None; d = (b - a) / max(np.hypot(*(b - a)), 1e-6); n = np.array([-d[1], d[0]]); ends = [u.boundary.distance(sg.Point(v)) < .5 for v in (a, b)]; car = P.get('nature') != 'Sentier'
        if np.hypot(*(b - a)) < .7 * c.length: why = '折れ曲がり'
        if not all(ends): why = '途中で終わる'
        # 地面と屋根の高さ
        x0, y0 = math.floor((min(a[0], b[0]) + E0) / 2) * 2 - 12, math.floor((min(a[1], b[1]) + N0) / 2) * 2 - 12; x1, y1 = math.ceil((max(a[0], b[0]) + E0) / 2) * 2 + 12, math.ceil((max(a[1], b[1]) + N0) / 2) * 2 + 12; g = ras_window('gnd', x0, y0, x1, y1); k = ras_window('bld', x0, y0, x1, y1); rg, rk = (y1 - y0) / g.shape[0], (y1 - y0) / k.shape[0]; at = lambda A, r, p: A[min(max(int((y1 - N0 - p[1]) / r), 0), A.shape[0] - 1), min(max(int((p[0] - x0 + E0) / r), 0), A.shape[1] - 1)]
        if not np.isfinite(g).any(): continue
        gf = F.fill_nan(g.copy()); z = np.array([at(gf, rg, a - d * 2.), at(gf, rg, b + d * 2.)]) - H0; S = [np.array(c.interpolate(t, normalized=True).coords[0]) for t in np.linspace(.12, .88, 13)]; o = n * .8; zk = np.array([at(k, rk, s + e) for s in S for e in (0 * o, o, -o)]) - H0; zg = np.array([at(g, rg, s) for s in S])
        if why is None and np.isfinite(zg).mean() > .5: why = '上が開いている（地面が見えている）'
        if why is None and (np.isfinite(zk).mean() < .3 or np.nanmedian(zk) < z.max() + 3.4): why = '屋根が低い・ない'
        # 幅: 道の上だけにかかる細い建物なら、その全部。大きな建物なら、道の幅
        w = 3.2 if not car else max(4.2, (float(P.get('largeur_de_chaussee') or 0)) + .8); full = []
        for i in q:
            if B[i][0].intersection(c).length < .35 * c.length: continue
            t = [np.array(e.coords) @ n for e in [B[i][0].exterior]] if B[i][0].geom_type == 'Polygon' else []
            if t: lo, hi = t[0].min() - m.x * n[0] - m.y * n[1], t[0].max() - m.x * n[0] - m.y * n[1]; full.append((hi - lo, lo, hi, any(j != i and B[j][0].distance(B[i][0]) < .5 for j in T.query(B[i][0].buffer(1.)))))
        off = 0.; wide = None
        if full:
            e = max(full, key=lambda e: e[0])
            if e[0] < 15.5 and e[3] and -e[1] > 1.2 and e[2] > 1.2: w = e[0] - .7; off = (e[1] + e[2]) / 2; wide = True
        h = 4.2 if car else 3.3
        fx = next((v for (x, y), v in FIX.items() if math.hypot(m.x - x, m.y - y) < 4), None)
        if fx is None:
            if not car: why = why or '写真で確かめていない歩道'
            w = min(w, 6.) if w < 9.6 else w; h = 3.6 if w < 7 else h; off = off if wide and w > 6 else 0.
        else: h = fx.get('h', h); w = fx.get('w', w); off = 0. if 'off' in fx or 'w' in fx else off; why = fx.get('skip') or (None if fx.get('ok') else why); z = np.array(fx['z'], float) if 'z' in fx else z
        h = min(h, float(np.nanmedian(zk)) - float(z.mean()) - .5) if np.isfinite(zk).any() else h
        if why is None and min(u.boundary.distance(m), 9) < 1.1: why = '建物の端をかすめるだけ'
        cc = np.array(c.simplify(.3).coords) + n * off
        if fx and 'off' in fx: rt = np.array([d[1], -d[0]]); s_ = np.linspace(0, 1, len(cc))[:, None]; cc = cc + rt * (fx['off'][0] * (1 - s_) - fx['off'][1] * s_)
        r = dict(top=(fx or {}).get('top'), r=(fx or {}).get('r', 0.), post=(fx or {}).get('post', []), c=cc, w=float(w), h=float(h), z=z, wide=wide, name=P.get('nom_collaboratif_gauche') or P.get('nom_voie_ban_gauche'), nat=P.get('nature'), why=why, len=c.length, at=(m.x, m.y)); O.append(r)
    for r in O: r['p'] = sg.LineString(r['c']).buffer(r['w'] / 2, cap_style='flat', join_style='mitre')
    return O

_P = None
def all_():
    global _P
    if _P is None:
        f = OUT + '/porch.pkl'
        if not os.path.exists(f): r = find(); t = f'{f}.{os.getpid()}'; pickle.dump(r, open(t, 'wb')); os.replace(t, f)
        _P = [r for r in pickle.load(open(f, 'rb')) if r['why'] is None]
        for r in _P:                                                                                       # 両端を少しのばして、壁を確実に抜く
            c = r['c']; a, b = c[0] - c[1], c[-1] - c[-2]; q = np.r_[[c[0] + a / np.hypot(*a) * .6], c, [c[-1] + b / np.hypot(*b) * .6]]; r['q'] = sg.LineString(q).buffer(r['w'] / 2, cap_style='flat', join_style='mitre'); r['L'] = sg.LineString(c)
    return _P

def near(x0, y0, x1, y1): b = sg.box(x0, y0, x1, y1); return [r for r in all_() if r['q'].intersects(b)]

def ground(r, x, y):
    """通り道の地面の高さ（両端のあいだ）"""
    t = r['L'].project(sg.Point(x, y), normalized=True); return float(r['z'][0] + (r['z'][1] - r['z'][0]) * t)

def profile(r):
    """口の形 (u, z): 左下 → 右下。u は中心線からの横のずれ、z は地面から"""
    a, h, k = r['w'] / 2, r['h'], r.get('r') or 0.; B = [(-a, -.4)], [(a, -.4)]
    if r.get('top') == 'cham': m = [(-a, h - k), (-a + k, h), (a - k, h), (a, h - k)]
    elif r.get('top') in ('arc', 'round'):
        t = np.linspace(0, np.pi / 2, 7); m = [(-a + k - k * math.cos(v), h - k + k * math.sin(v)) for v in t] + [(a - k + k * math.sin(v), h - k + k * math.cos(v)) for v in t[1 if a - k < .05 else 0:]]
    else: m = [(-a, h), (a, h)]
    return np.array(B[0] + m + B[1])

def hole(q, d):
    """壁の面 q (点 (k,3))、向き d に、あける口の多角形 (s, z) の一覧"""
    a, b = q[np.argmin(q[:, :2] @ d)][:2], q[np.argmax(q[:, :2] @ d)][:2]
    if np.hypot(*(b - a)) < .05: return []
    l = sg.LineString([a, b]); R = []
    for r in near(min(a[0], b[0]) - .1, min(a[1], b[1]) - .1, max(a[0], b[0]) + .1, max(a[1], b[1]) + .1):
        c = r['c']; t = c[-1] - c[0]; t = t / np.hypot(*t); n = np.array([-t[1], t[0]]); par = abs(t @ d) > .85; i = l.intersection(r['q'].buffer(-.6) if par else r['q'])
        if i.is_empty or i.length < .05: continue
        E = np.array([p for e in (i.geoms if hasattr(i, 'geoms') else [i]) if e.geom_type == 'LineString' for p in e.coords]); s = E @ d; j0, j1 = int(s.argmin()), int(s.argmax()); m = E.mean(0); z = ground(r, *m)
        def u(p): e = r['L'].project(sg.Point(p)); o = np.array(r['L'].interpolate(e).coords[0]); return float((p - o) @ n)
        u0, u1 = u(E[j0]), u(E[j1])
        if par or abs(u1 - u0) < .3: R.append(sg.box(s[j0], -60, s[j1], z + r['h'])); continue
        P = profile(r); P[[0, -1], 1] = -60; R.append(sg.Polygon(np.c_[s[j0] + (P[:, 0] - u0) / (u1 - u0) * (s[j1] - s[j0]), P[:, 1] + z]).buffer(0).intersection(sg.box(s[j0], -99, s[j1], 99)))
    return R

_G = {}
def _floor(r):
    """両端の外の地面の色から、床の種類を選ぶ: 1 灰色の舗装 2 赤い舗装 3 明るい石"""
    import cv2, pack as PK; v = []
    for e, o in ((r['c'][0], r['c'][0] - r['c'][1]), (r['c'][-1], r['c'][-1] - r['c'][-2])):
        o = o / np.hypot(*o)
        for k in np.arange(2.5, 7, .5):
            for u in np.linspace(-.3, .3, 5) * r['w']:
                x, y = e + o * k + np.array([-o[1], o[0]]) * u + [E0, N0]; X, Y = int(x // 250 * 250), int(y // 250 * 250)
                if (X, Y) not in _G: f = f'{OUT}/gnd/{X}_{Y}.webp'; I = cv2.imread(f) if os.path.exists(f) else None; _G[X, Y] = None if I is None else cv2.resize(I, (1000, 1000), interpolation=cv2.INTER_AREA)
                I = _G[X, Y]
                if I is not None: v.append(PK.grade(I[min(int((Y + 250 - y) * 4), 999), min(int((x - X) * 4), 999)][None, None])[0, 0])
    if not v: return 1
    b, g, q = np.median(np.array(v), 0); return 2 if q - b > 30 and q < 175 else 3 if q > 150 else 1

def solid(bx):
    """中の側面・天井・床・柱 [(V (4,3), 横, 高さ, 種類の数 (4,))] と、柱の当たりの線。
    種類 120〜130 しっくい・コンクリート、140〜 灰色の舗装、160〜 赤い舗装、180〜 明るい石。下の桁 0〜10 = 口からの深さ（暗さ）"""
    R = []; GD = []; ins = lambda m: bx[0] <= m[0] < bx[2] and bx[1] <= m[1] < bx[3]
    for r in near(*bx):
        L = r['L']; T = L.length; P = profile(r); cum = np.r_[0, np.cumsum(np.hypot(*np.diff(P, axis=0).T))]; size = .9 * math.sqrt(r['w'] * r['h']); v = [L.project(sg.Point(p)) for p in r['c']]; h = [k for k in (0, .8, 2., 4., 7., 11., 16., 22.) if k < T / 2]; S = np.unique(np.round(np.r_[v, h, T - np.array(h), T / 2], 2)); S = S[np.r_[True, np.diff(S) > .15]]; S[-1] = T; fl = 100 + 20 * (1 + _floor(r)); A = []
        for s in S:
            p = np.array(L.interpolate(s).coords[0]); a, b = np.array(L.interpolate(max(s - .3, 0)).coords[0]), np.array(L.interpolate(min(s + .3, T)).coords[0]); d = (b - a) / max(np.hypot(*(b - a)), 1e-9); A.append((p, np.array([-d[1], d[0]]), ground(r, *p), int(round(10 * (1 - math.exp(-min(s, T - s) / size))))))
        X = lambda k, q: np.array([*(A[k][0] + A[k][1] * q[0]), A[k][2] + q[1]])
        for k in range(len(S) - 1):
            m = (A[k][0] + A[k + 1][0]) / 2
            if not ins(m): continue
            ax = np.array([*m, (A[k][2] + A[k + 1][2]) / 2 + r['h'] * .45]); K = np.array([A[k][3], A[k + 1][3], A[k + 1][3], A[k][3]]); sp = [float(S[k]), float(S[k + 1])]
            for j in range(len(P) - 1):
                V = np.array([X(k, P[j]), X(k + 1, P[j]), X(k + 1, P[j + 1]), X(k, P[j + 1])]); N = np.cross(V[2] - V[0], V[3] - V[1]); H = [float(cum[j]), float(cum[j + 1])]
                if N @ (ax - V.mean(0)) < 0: R.append((V[[1, 0, 3, 2]], sp[::-1], H, 120 + K[[1, 0, 3, 2]]))
                else: R.append((V, sp, H, 120 + K))
            a = r['w'] / 2; V = np.array([X(k, (-a, .03)), X(k + 1, (-a, .03)), X(k + 1, (a, .03)), X(k, (a, .03))]); N = np.cross(V[2] - V[0], V[3] - V[1])
            if N[2] < 0: R.append((V[[1, 0, 3, 2]], sp[::-1], [0, 2 * a], fl + K[[1, 0, 3, 2]]))
            else: R.append((V, sp, [0, 2 * a], fl + K))
        for t, u, w in r.get('post', []):
            p = np.array(L.interpolate(t, normalized=True).coords[0]); a, b = np.array(L.interpolate(max(t * T - .3, 0)).coords[0]), np.array(L.interpolate(min(t * T + .3, T)).coords[0]); d = (b - a) / np.hypot(*(b - a)); n = np.array([-d[1], d[0]]); c = p - n * u; z = ground(r, *p); lv = int(round(10 * (1 - math.exp(-min(t, 1 - t) * T / size))))          # u は始点側から見て右が正
            if not ins(c): continue
            Q = [c + d * w - n * w, c + d * w + n * w, c - d * w + n * w, c - d * w - n * w]
            for e, f in zip(Q, Q[1:] + Q[:1]): R.append((np.array([[*e, z - .3], [*f, z - .3], [*f, z + r['h']], [*e, z + r['h']]]), [0, 2 * w], [0, r['h'] + .3], np.full(4, 120 + lv))); GD.append((*e, *f, float(z + 2.5)))
    return R, GD

if __name__ == '__main__':
    O = find(float(sys.argv[1]) if len(sys.argv) > 1 else 2700.); pickle.dump(O, open(OUT + '/porch.pkl', 'wb'))
    for r in sorted(O, key=lambda r: (r['why'] or '', -r['len'])): print(round(r['len'], 1), 'm', tuple(round(v) for v in r['at']), r['nat'], r['name'], '幅', round(r['w'], 1), '全幅' if r['wide'] else '', '高さ', round(r['h'], 1), '地面', r['z'].round(1).tolist(), r['why'] or 'OK')
    print(sum(r['why'] is None for r in O), len(O))
