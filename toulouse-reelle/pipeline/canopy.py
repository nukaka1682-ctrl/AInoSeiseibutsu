"""柱だけで下が通れる大きな屋根（バスターミナル、地下鉄の入口、市場の軒など）を、開いた形にする。
点群からは「屋根から地面までつまった箱」になるので、壁を軒の厚みだけ残して切り（load_cells の段階で直すので、写真の貼りつけや地面の写真からも奥が見えるようになる）、
下面・柱・床を足し、当たりは柱だけにする。場所と形は canopy.json（360° 写真を見て書いた表）:
  at [x, y] 真ん中、t 軒の厚み、col 柱の色、w 柱の太さ、rows 柱の列（外接長方形の短いほうの半分を 1 とした、中心線からのずれ）、step 柱の間、end 端からの余白、
  base [太さ, 高さ] 柱の足元のコンクリート、under 下面の色、keep [[x0, y0, x1, y1]…] 本当に壁がある部分、posts [[x, y]…] 柱を手で決める時（空なら柱なし = 壁から張り出したひさし）、
  box [{p: [[x, y]…], col}] 屋根の下の小さな囲い（エレベーターなど）、floor 床の種類（1 灰色の舗装 2 赤い舗装 3 明るい石）"""
import os, json, math
import numpy as np, shapely, shapely.geometry as sg, shapely.affinity
from common import *
_T = None; _S = None

def table():
    global _T
    if _T is None: _T = json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'canopy.json')))
    return _T

def which(r):
    k = r.get('key')
    if k is not None and (len(k) != 3 or not isinstance(k[2], (int, np.integer))) or not r.get('meshes'): return None
    b = shapely.from_wkb(r['poly']).centroid; x, y = b.x - E0, b.y - N0
    for c in table():
        if abs(x - c['at'][0]) < 2.5 and abs(y - c['at'][1]) < 2.5: return c
    return None

def normal(r): q = np.roll(r, -1, 0); c = np.cross(r - r[0], q - r[0]).sum(0); a = np.linalg.norm(c); return c / max(a, 1e-9), a / 2
def polys(g): return [p for p in getattr(g, 'geoms', [g]) if p.geom_type == 'Polygon' and p.area > 1e-3]
def kept(c, m): return any(a - .3 <= m[0] <= u + .3 and b - .3 <= m[1] <= v + .3 for a, b, u, v in c.get('keep', []))

def swap(r):
    """開いた屋根なら、壁を軒の厚みだけにした写しを返す"""
    c = which(r)
    if c is None: return r
    M = []
    for m in r['meshes']:
        o = []
        for q in m:
            R = [np.asarray(k, float) for k in q]; n, a = normal(R[0])
            if a < 1e-4 or n[2] < -.1: continue                                              # 底は使わない
            if abs(n[2]) > .1 or kept(c, R[0][:, :2].mean(0)): o.append(q); continue
            d = np.array([-n[1], n[0]]) / max(np.hypot(*n[:2]), 1e-9); O = R[0][0, :2]; L = [np.c_[(k[:, :2] - O) @ d, k[:, 2]] for k in R]; g = sg.Polygon(L[0], L[1:]).buffer(0); g = g.difference(shapely.affinity.translate(g, 0, -c['t']))
            for p in polys(g):
                e = []
                for k in (p.exterior, *p.interiors): v = np.array(k.coords)[:-1]; e.append(np.c_[O + v[:, :1] * d, v[:, 1]])
                if normal(e[0])[0] @ n < 0: e = [v[::-1] for v in e]
                o.append(e)
        M.append(o)
    return dict(r, meshes=M, canopy=c['at'])

def shapes():
    """[(表の行, 外形（原点からの m）, 軒の下の高さ, 地面の高さ)]"""
    global _S
    if _S is None:
        import pickle
        _S = []
        for c in table():
            X, Y = int((c['at'][0] + E0) // 250 * 250), int((c['at'][1] + N0) // 250 * 250); f = f'{OUT}/bld/{X}_{Y}.pkl'; L = []
            for i in (0, -250, 250):
                for j in (0, -250, 250):
                    f = f'{OUT}/bld/{X + i}_{Y + j}.pkl'
                    if os.path.exists(f) and not L: L = [r for r in pickle.load(open(f, 'rb')) if which(r) is c]
            if not L: print('canopy: 建物が見つからない', c['at'], flush=True); continue
            r = max(L, key=lambda r: shapely.from_wkb(r['poly']).area); g = shapely.affinity.translate(shapely.from_wkb(r['poly']), -E0, -N0); zt = []; wt = []
            for m in r['meshes']:
                for q in m:
                    k = np.asarray(q[0], float); n, a = normal(k)
                    if abs(n[2]) <= .1 and a > .3: zt.append(k[:, 2].max()); wt.append(np.ptp(k[:, :2] @ np.array([-n[1], n[0]])))
            o = np.argsort(zt); w = np.cumsum(np.array(wt)[o]); z = float(np.array(zt)[o][np.searchsorted(w, w[-1] * .3)]) if len(zt) else r['zg'] + (r['h'] or 3); _S.append((c, g, z - c['t'] + .02, float(r['zg'])))
    return _S

def gz(x, y, zg):
    v = np.asarray(ground_at(np.atleast_1d(x) + E0, np.atleast_1d(y) + N0), float) - H0; return np.where(np.isfinite(v) & (abs(v - zg) < 1.6), v, zg)

def open_(bx):
    """当たりの外形から抜く形"""
    B = sg.box(*bx); R = []
    for c, g, *_ in shapes():
        if g.intersects(B): R.append(g.difference(shapely.union_all([sg.box(*k) for k in c['keep']])) if c.get('keep') else g)
    return R

def _floor(c, g, zg):
    import cv2, pack as PK; import porches as PO; v = []; e = g.exterior if g.geom_type == 'Polygon' else max(g.geoms, key=lambda a: a.area).exterior; o = g.centroid
    for t in np.linspace(0, 1, 40, endpoint=False):
        p = np.array(e.interpolate(t, normalized=True).coords[0]); d = p - [o.x, o.y]; d /= max(np.hypot(*d), 1e-9)
        for k in (1.2, 2., 3.):
            x, y = p + d * k + [E0, N0]; X, Y = int(x // 250 * 250), int(y // 250 * 250)
            if (X, Y) not in PO._G: f = f'{OUT}/gnd/{X}_{Y}.webp'; I = cv2.imread(f) if os.path.exists(f) else None; PO._G[X, Y] = None if I is None else cv2.resize(I, (1000, 1000), interpolation=cv2.INTER_AREA)
            I = PO._G[X, Y]
            if I is not None: v.append(PK.grade(I[min(int((Y + 250 - y) * 4), 999), min(int((x - X) * 4), 999)][None, None])[0, 0])
    if not v: return 1
    b, _, q = np.median(np.array(v), 0); return 2 if q - b > 30 and q < 175 else 3 if q > 150 else 1

def col(c): r, g, b = [int(round(v / 255 * 31)) for v in c]; return -1 - (r << 10 | g << 5 | b)

def solid(bx):
    """porches.solid と同じ形: 下面・床・柱 [(V, 横, 高さ, 種類)] と、柱の当たりの線"""
    import pack as PK; R = []; GD = []; B = sg.box(*bx); ins = lambda m: bx[0] <= m[0] < bx[2] and bx[1] <= m[1] < bx[3]
    for c, g, zu, zg in shapes():
        if not g.intersects(B): continue
        kp = shapely.union_all([sg.box(*k) for k in c['keep']]) if c.get('keep') else None; q = g if kp is None else g.difference(kp); fl = 100 + 20 * (1 + (c.get('floor') or _floor(c, g, zg))); e = g.boundary; un = np.array(c.get('under', [70, 74, 72]), float)
        x0, y0, x1, y1 = q.bounds
        for a in np.arange(math.floor(x0 / 4) * 4, x1, 4.):                                   # 床と下面: 4 m のますに分けて、端ほど明るくする
            for b in np.arange(math.floor(y0 / 4) * 4, y1, 4.):
                if not ins((a + 2, b + 2)): continue
                for p in polys(q.intersection(sg.box(a, b, a + 4, b + 4))):
                    V, I = PK.earcut(p); d = shapely.distance(e, shapely.points(V)); s = np.exp(-d / (.8 * max(zu - zg, 2.))); lv = np.round(7 * (1 - s)).astype(int); zf = gz(V[:, 0], V[:, 1], zg) + .03
                    for t in np.asarray(I).reshape(-1, 3):
                        F_ = np.c_[V[t], zf[t]]; F_ = F_ if np.cross(F_[1] - F_[0], F_[2] - F_[0])[2] > 0 else F_[::-1]; k = lv[t] if F_[0] @ F_[0] == np.r_[V[t][0], zf[t][0]] @ np.r_[V[t][0], zf[t][0]] else lv[t][::-1]; R.append((F_, None, None, fl + k))
                        U_ = np.c_[V[t], np.full(3, zu)]; U_ = U_ if np.cross(U_[1] - U_[0], U_[2] - U_[0])[2] < 0 else U_[::-1]; R.append((U_, None, None, np.full(3, col(un * (.62 + .38 * s[t].mean())))))
        P = [tuple(p) for p in c.get('posts', [])]; m = np.array(sg.Polygon(g.exterior if g.geom_type == 'Polygon' else max(g.geoms, key=lambda a: a.area).exterior).minimum_rotated_rectangle.exterior.coords)[:4]; l = [np.hypot(*(m[(k + 1) % 4] - m[k])) for k in range(2)]; ax = (m[1] - m[0]) / l[0] if l[0] >= l[1] else (m[2] - m[1]) / l[1]; ay = np.array([-ax[1], ax[0]]); o = m.mean(0); L, W = max(l), min(l)
        if 'posts' not in c:
            n = max(1, int(round((L - 2 * c.get('end', 1.)) / c.get('step', 6.)))); us = np.linspace(-L / 2 + c.get('end', 1.), L / 2 - c.get('end', 1.), n + 1)
            for v in c.get('rows', [-.8, .8]):
                for u in us: p = o + ax * u + ay * v * W / 2; P.append(tuple(p)) if q.buffer(-.1).contains(sg.Point(p)) else None
        for p in P:
            if not ins(p): continue
            z = float(gz(p[0], p[1], zg)[0]); hw = c.get('w', .2) / 2
            for hh, z0, z1, cc in [(hw, z - .2, zu + .03, c.get('col', [60, 62, 64]))] + ([(c['base'][0] / 2, z - .2, z + c['base'][1], [150, 146, 138])] if c.get('base') else []):
                n = 4 if hh > .16 or c.get('square') else 6; an = [math.atan2(ax[1], ax[0]) + math.pi / n + 2 * math.pi * k / n for k in range(n)]; rr = hh / math.cos(math.pi / n); Q = [np.array([p[0] + rr * math.cos(t), p[1] + rr * math.sin(t)]) for t in an]
                for e0, e1 in zip(Q, Q[1:] + Q[:1]): R.append((np.array([[*e0, z0], [*e1, z0], [*e1, z1], [*e0, z1]]), [0, float(np.hypot(*(e1 - e0)))], [0, z1 - z0], np.full(4, col(cc))))
                if hh > hw: V = np.array([[*v, z1] for v in Q]); R += [(V[[0, k, k + 1]], None, None, np.full(3, col(cc))) for k in range(1, n - 1)]
            hb = c['base'][0] / 2 if c.get('base') else hw; GD += [(p[0] - hb, p[1] - hb, p[0] + hb, p[1] + hb, z + 2.), (p[0] - hb, p[1] + hb, p[0] + hb, p[1] - hb, z + 2.)]
        for w in c.get('box', []):
            Q = np.array(w['p'], float); Q = Q if sg.LinearRing(Q).is_ccw else Q[::-1]
            if not ins(Q.mean(0)): continue
            for e0, e1 in zip(Q, np.roll(Q, -1, 0)): z = float(gz(e0[0], e0[1], zg)[0]); R.append((np.array([[*e0, z - .2], [*e1, z - .2], [*e1, zu], [*e0, zu]]), [0, float(np.hypot(*(e1 - e0)))], [0, zu - z], np.full(4, col(w['col'])))); GD.append((*map(float, e0), *map(float, e1), z + 2.))
    return R, GD
