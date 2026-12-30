"""壁に穴（アーチ・四角い入口）のある橋や高架。実際の写真を壁の面に引きのばして、穴の形と高さを読み取った。
壁は建物と同じ記録（写真が貼られる）、穴の中の天井と側面は civil.sides から描く。座標は原点からの m、高さは H0 から。"""
import numpy as np, shapely, shapely.ops, shapely.affinity, shapely.geometry as sg
from common import *

def seg(c, zc, hw, zs, zb, n=21):
    """低い弓形のアーチ: 真ん中 c、頂 zc、半分の幅 hw、付け根 zs、足元 zb"""
    f = zc - zs; R = (hw * hw + f * f) / (2 * f); t = np.linspace(-1, 1, n) * hw; return np.r_[[[c - hw, zb]], np.c_[c + t, zc - R + np.sqrt(np.maximum(R * R - t * t, 0))], [[c + hw, zb]]]
def par(c, zc, k, p, t0, t1, zb, n=21):
    """石のアーチ: zc - k |t - c|^p。t0〜t1 で切る"""
    t = np.linspace(t0, t1, n); return np.r_[[[t0, zb]], np.c_[t, np.maximum(zc - k * np.abs(t - c) ** p, zb + .02)], [[t1, zb]]]
def cham(t0, t1, zt, ch, zb):
    """角を落とした四角い入口（コンクリートの枠）"""
    return np.array([[t0, zb], [t0, zt - ch], [t0 + ch, zt], [t1 - ch, zt], [t1, zt - ch], [t1, zb]])

# line = 外から見て左の端 → 右の端。top = 床からの高さ（壁の上の端）、hole = 穴の輪郭（左下から右下へ）、z0 = 壁の下の端、rail = 上に柵を付けるか
# link = 穴のつながり (面 i の穴 a, 面 j の穴 b)。kind = 天井と側面の種類 (100 コンクリート, 106 れんが)
T = [
    dict(n='R DU PONT DE TOUNIS', at=(100, -141), kind=106, face=[
        dict(line=(85.6, -146.43, 113.5, -141.95), top=1.0, z0=4.6, hole=[par(5.3, 10.3, .072, 2, .25, 13.6, 4.6), par(27., 10.5, .0397, 2.5, 20., 27.9, 4.6)]),
        dict(line=(112.1, -134.7, 85.1, -139.03), top=1.0, z0=4.6, hole=[par(.8, 10.5, .0397, 2.5, .15, 7.8, 4.6), par(22.1, 10.0, .079, 2, 14.4, 27.0, 4.6)])],
        link=[(0, 0, 1, 1), (0, 1, 1, 0)], pier=[((99.5, -144.2), (105.5, -143.2), (102.3, -147.9), 10.7, 4.6), ((104.1, -136.), (98.0, -136.95), (100.4, -132.9), 10.4, 4.6)]),
    dict(n='R DU PONT SAINT-PIERRE', at=(-483, 241), kind=106, face=[
        dict(line=(-481.18, 230.30, -458.03, 272.35), top=.15, sp=1, z0=3.6, hole=[seg(7.4, 8.9, 4.3, 7.2, 3.6)]),
        dict(line=(-469.0, 279.42, -492.49, 236.53), top=.15, sp=1, z0=3.6, hole=[seg(42.4, 9.0, 4.3, 7.3, 3.6)])], link=[(0, 0, 1, 0)], cut=[(-484.5, 231.2, -473., 245.)]),
    dict(n='PONT SAINT-MICHEL', at=(141, -754), kind=100, face=[
        dict(line=(106.6, -762.85, 141.6, -767.05), top=.1, z0=5.6, rail=1, hole=[seg(26.0, 11.7, 8.1, 10.05, 5.6)]),
        dict(line=(159.4, -741.95, 109.4, -735.8), top=.1, z0=5.6, rail=1, hole=[seg(8.7, 11.3, 6.5, 10., 5.6)])], link=[(0, 0, 1, 0)]),
    dict(n='ALL CHARLES DE FITTE', at=(-960, 349), kind=100, face=[
        dict(line=(-943., 335.2, -950.6, 351.1), top=1.35, z0=2.6, hole=[cham(1.6, 14.8, 9.1, .8, 2.6)]),
        dict(line=(-983.4, 367.3, -977.9, 348.8), top=1.35, z0=3.4, hole=[cham(2.4, 13.4, 9.25, .8, 3.4)])], link=[(0, 0, 1, 0)]),
    dict(n='AV PAUL SEJOURNE', at=(-945, 661), kind=100, face=[
        dict(line=(-930.45, 653.4, -929.4, 665.2), top=1.1, z0=3.2, hole=[cham(1.6, 9.5, 9.0, .75, 3.2)]),
        dict(line=(-959.4, 666.6, -960.35, 655.6), top=1.1, z0=3.2, hole=[cham(1.0, 9.3, 8.75, .7, 3.2)])], link=[(0, 0, 1, 0)]),
    dict(n='QU DE TOUNIS', at=(39, -5), kind=106, face=[
        dict(line=(44.6, -19., 49.0, 9.0), top=.95, z0=4.4, hole=[seg(9.9, 10.2, 5.2, 7.2, 4.4)]),
        dict(line=(33.4, 10.8, 28.8, -18.6), top=.95, z0=2.4, hole=[seg(19.9, 9.9, 5.2, 7.0, 2.4)])], link=[(0, 0, 1, 0)]),
]
for q in T:
    for f in q['face']:
        a, b = np.array(f['line'][:2]), np.array(f['line'][2:]); f['len'] = float(np.hypot(*(b - a))); f['a'] = a; f['d'] = (b - a) / f['len']; f['n'] = np.array([f['d'][1], -f['d'][0]])

def deck(x, y):
    """その点の床の高さ（橋の格子）。床の外なら、いちばん近い所"""
    import civil as CV
    p = sg.Point(x, y); b = min(CV.all_bridges(), key=lambda b: CV.local(b).distance(p)); g = CV.local(b)
    if not g.contains(p): q = shapely.ops.nearest_points(g.buffer(-.4), p)[0]; x, y = q.x, q.y
    return float(CV._bil(b, [x], [y])[0])

def table(b):
    """この橋の項目（なければ None）"""
    import civil as CV
    g = CV.local(b)
    for q in T:
        if g.distance(sg.Point(q['at'])) < 1.: return q
    return None

def fit(B):
    """床の多角形を、壁の線にそろえる（すき間や、はみ出しをなくす）"""
    for b in B:
        q = None if b.get('special') else table(b)
        if q is None: continue
        g = shapely.affinity.translate(b['poly'], -E0, -N0); a = b['a']; n, m = b['m'].shape; xx, yy = np.meshgrid(a[0] + (np.arange(m) + .5) * .5 - E0, a[3] - (np.arange(n) + .5) * .5 - N0)
        for f in q['face']:
            e = f['a'] + f['d'] * f['len']; band = lambda u, v: sg.Polygon([f['a'] + f['n'] * u, e + f['n'] * u, e + f['n'] * v, f['a'] + f['n'] * v]); g = g.union(band(-3.2, -.02)).difference(band(-.02, 4.5))
        g = g.buffer(.01).buffer(-.01); g = max(g.geoms, key=lambda p: p.area) if hasattr(g, 'geoms') else g; b['poly'] = shapely.affinity.translate(g, E0, N0); b['m'] = shapely.contains_xy(g, xx, yy).astype(np.uint8)
    return B

def covered(q, p):
    """橋のふちの点 p が、この項目の壁に重なるか"""
    return any(abs((np.asarray(p) - f['a']) @ f['n']) < 2.2 and -.3 < (np.asarray(p) - f['a']) @ f['d'] < f['len'] + .3 for f in q['face'])

def P3(f, q, o=0.): q = np.asarray(q, float); return np.c_[f['a'] + q[:, :1] * f['d'] + o * f['n'], q[:, 1]]

def tops(f):
    """壁の上の端の折れ線 (t, z)"""
    t = np.linspace(0, f['len'], max(2, int(math.ceil(f['len'] / 3.)) + 1))
    if f.get('sp'): import saintpierre as SP; return np.c_[t, SP.zc(SP.tw(*(f['a'][:, None] + f['d'][:, None] * t))[0]) + f['top']]
    return np.array([[u, deck(*(f['a'] + u * f['d'] - f['n'] * .6)) + f['top']] for u in t])

def records():
    """建物と同じ形の記録 {(X, Y): [記録]}"""
    out = {}
    for q in T:
        for f in q['face']:
            u = tops(f); g = sg.Polygon(np.r_[u, [[f['len'], f['z0']], [0, f['z0']]]])
            for h in f['hole']: g = g.difference(sg.Polygon(np.r_[h, [[h[-1, 0], h[-1, 1] - 5], [h[0, 0], h[0, 1] - 5]]]).buffer(0))
            m = max(1, int(math.ceil(f['len'] / 36.)))
            for i in range(m):                                                                             # 長い壁は分ける
                t0, t1 = f['len'] * i / m, f['len'] * (i + 1) / m; c = g.intersection(sg.box(t0, -50, t1, 99)); F = []
                for p in (c.geoms if hasattr(c, 'geoms') else [c]):
                    if p.geom_type != 'Polygon' or p.area < .05: continue
                    r = np.array(sg.polygon.orient(p).exterior.coords)[:-1]; F.append([P3(f, r)])
                w = [np.interp(v, u[:, 0], u[:, 1]) for v in (t0, t1)]
                if f['top'] > .5:                                                                          # 胸壁: 内側の面と天端
                    a, b = P3(f, [[t0, w[0]], [t1, w[1]]]); c_, d_ = P3(f, [[t0, w[0]], [t1, w[1]]], -.35); dn = np.array([0, 0, f['top'] + .1]); F += [[np.array([a, b, d_, c_])], [np.array([d_ - dn, c_ - dn, c_, d_])]]
                po = sg.Polygon([P3(f, [[t, 0]], o)[0][:2] + [E0, N0] for t, o in ((t0, 0), (t1, 0), (t1, -.35), (t0, -.35))]); mid = f['a'] + f['d'] * (t0 + t1) / 2 + [E0, N0]
                out.setdefault((int(mid[0] // 250 * 250), int(mid[1] // 250 * 250)), []).append(dict(id=-5, attr=dict(src='civ', quay=True, water=False, ph=f['top'], arch=1), poly=shapely.to_wkb(po), zg=f['z0'] + .8, zmin=f['z0'], cov=1., meshes=[F], h=float(max(w) - f['z0'])))
        for a, b, c, z, zb in q.get('pier', []):                                                           # 三角の水切り
            a, b, c = (np.array(v, float) for v in (a, b, c)); F = [[np.array([[*p, zb], [*r, zb], [*r, z], [*p, z]])] for p, r in ((a, c), (c, b))] + [[np.array([[*a, z], [*c, z], [*b, z]])]]; o = (a + b + c) / 3 + [E0, N0]
            out.setdefault((int(o[0] // 250 * 250), int(o[1] // 250 * 250)), []).append(dict(id=-5, attr=dict(src='civ', quay=True, water=False, ph=0, arch=1), poly=shapely.to_wkb(sg.Polygon([v + [E0, N0] for v in (a, c, b)]).buffer(0)), zg=zb + .8, zmin=zb, cov=1., meshes=[F], h=z - zb))
    return out

def cuts():
    """護岸の壁を作らない所（通り抜けの口）"""
    return [sg.Polygon([f['a'] + f['d'] * h[0, 0] + f['n'] * 1.5, f['a'] + f['d'] * h[-1, 0] + f['n'] * 1.5, f['a'] + f['d'] * h[-1, 0] - f['n'] * 1.5, f['a'] + f['d'] * h[0, 0] - f['n'] * 1.5]) for q in T for f in q['face'] for h in f['hole']]

_F = None
def floors():
    """通り抜けの地面 [(多角形, 両端の点 (2,2), 高さ (2,))]。橋の下は点群に地面が無いので、口の外の地面を両側から結ぶ"""
    global _F
    if _F is None:
        _F = []
        for q in T:
            for i, a, j, b in q['link']:
                m = []; c = []; z = []
                for f, h in ((q['face'][i], q['face'][i]['hole'][a]), (q['face'][j], q['face'][j]['hole'][b])):
                    u0, u1 = h[0, 0], h[-1, 0]; m.append((f['a'] + f['d'] * (u0 - .15) + f['n'] * .3, f['a'] + f['d'] * (u1 + .15) + f['n'] * .3)); c.append(f['a'] + f['d'] * (u0 + u1) / 2)
                    P = np.array([f['a'] + f['d'] * (u0 + (u1 - u0) * s) + f['n'] * o for s in np.linspace(.2, .8, 7) for o in (1., 1.75, 2.5, 3.25)]); w = (math.floor(P[:, 0].min() + E0) - 1, math.floor(P[:, 1].min() + N0) - 1, math.ceil(P[:, 0].max() + E0) + 1, math.ceil(P[:, 1].max() + N0) + 1); g = ras_window('gnd', *w); v = g[((w[3] - P[:, 1] - N0) / .5).astype(int).clip(0, g.shape[0] - 1), ((P[:, 0] + E0 - w[0]) / .5).astype(int).clip(0, g.shape[1] - 1)]; v = v[np.isfinite(v)]; z.append(float(np.median(v)) - H0 if len(v) > 3 else None)
                z = [z[0] if z[0] is not None else z[1], z[1] if z[1] is not None else z[0]]
                if z[0] is not None: _F.append((sg.Polygon([m[0][0], m[0][1], m[1][0], m[1][1]]).buffer(0), np.array(c), np.array(z)))
    return _F

def solid(bx):
    """穴の中の天井と側面 [(V (4,3), 横, 高さ, 種類)] と、内側の壁の当たり [(x0, y0, x1, y1, z)]"""
    R = []; GD = []
    for q in T:
        for i, a, j, b in q['link']:
            f, g = q['face'][i], q['face'][j]; A = f['hole'][a]; B = g['hole'][b][::-1]
            def even(h, n=24):                                                                             # 両側で点の数をそろえる: 左の側面 1、天井 n、右の側面 1
                s = np.r_[0, np.cumsum(np.hypot(*np.diff(h[1:-1], axis=0).T))]; v = np.linspace(0, s[-1], n + 1); return np.r_[h[:1], np.c_[np.interp(v, s, h[1:-1, 0]), np.interp(v, s, h[1:-1, 1])], h[-1:]]
            A, B = P3(f, even(A)), P3(g, even(B)); L = float(np.hypot(*(A[:, :2].mean(0) - B[:, :2].mean(0)))); m = max(2, int(math.ceil(L / 6.))); c = (A.mean(0) + B.mean(0)) / 2; s = np.r_[0, np.cumsum(np.linalg.norm(np.diff(A, axis=0), axis=1))]
            for k in range(m):
                u0, u1 = k / m, (k + 1) / m; p, r = A + (B - A) * u0, A + (B - A) * u1; o = (p.mean(0) + r.mean(0)) / 2
                for t in range(len(A) - 1):
                    V = np.array([p[t], p[t + 1], r[t + 1], r[t]]); w = V.mean(0)
                    if not (bx[0] <= w[0] < bx[2] and bx[1] <= w[1] < bx[3]): continue
                    N = np.cross(V[2] - V[0], V[3] - V[1]); S, H = [s[t], s[t + 1]], [u0 * L, u1 * L]
                    if N @ (np.array([o[0], o[1], o[2] - 1.]) - w) < 0: V = V[[1, 0, 3, 2]]; S = S[::-1]
                    side = t in (0, len(A) - 2); R.append((V, H if side else S, [float(V[:, 2].min()), float(V[:, 2].max())] if side else H, q['kind']) if not side else (V[[0, 3, 2, 1]] if False else V, S, H, q['kind']))
            for h in (0, -1): GD.append((*A[h, :2], *B[h, :2], float(max(A[h, 2], B[h, 2]) + 2.5)))
    return R, GD
