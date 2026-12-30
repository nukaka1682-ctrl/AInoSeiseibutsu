"""Hôtel-Dieu の川側に残る、昔の「ポン・ド・ラ・ドラード」の橋脚とアーチ。
輪郭は LiDAR の水面の欠け、高さと形は Pont Neuf から撮られた全方位写真（22 px/m）から読み取った。"""
import math, numpy as np, shapely, shapely.geometry as sg
from common import *
WL = 132.52 - H0                                                                          # 水面
PIER = np.array([[-200.0, 126.6], [-194.2, 125.4], [-193.0, 129.6], [-197.8, 137.0], [-202.3, 137.9], [-203.0, 131.6]])   # 最後の辺（F→A）がアーチの側
S1, N1 = np.array([-206.3, 121.7]), np.array([-210.4, 127.8]); TOP, SPR, CRN = 8.05, 2.7, 5.9    # 上面、アーチの付け根と頂（水面から）
AREA = sg.Polygon([S1, *PIER, N1]); GAP = sg.Polygon([S1, PIER[0], PIER[-1], N1])
MID = np.array([-201., 130.5])

def hit(r):
    """この場所の、自動で作った箱（建物・護岸）"""
    if r.get('attr', {}).get('src') not in ('lid', 'civ') or not abs(r['key'][0] - 573750) <= 250: return False
    p = shapely.from_wkb(r['poly']) if isinstance(r['poly'], bytes) else r['poly']
    c = p.centroid; x, y = (c.x - E0, c.y - N0) if c.x > 1e5 else (c.x, c.y); return AREA.buffer(1.5).contains(sg.Point(x, y)) and p.area < 400

def faces(bx):
    """[(V (4,3), 横, 高さ, 種類)]。種類 108 = 古いれんが（足元は石、上の縁は石）"""
    if not (bx[0] <= MID[0] < bx[2] and bx[1] <= MID[1] < bx[3]): return []
    R = []; z = lambda h: WL + h; Q = lambda a, b, h0, h1, h2, h3, s, k: R.append((np.array([[*a, z(h0)], [*b, z(h1)], [*b, z(h2)], [*a, z(h3)]]), s, [min(h0, h1), max(h2, h3)], k)); s = 0.
    n = len(PIER)
    for i in range(n - 1): a, b = PIER[i], PIER[i + 1]; l = float(np.hypot(*(b - a))); Q(a, b, -1.2, -1.2, TOP, TOP, [s, s + l], 108); s += l
    F, A = PIER[-1], PIER[0]; l = float(np.hypot(*(A - F))); Q(F, A, -1.2, -1.2, SPR + .1, SPR + .1, [s, s + l], 108); arch = lambda t: SPR + (CRN - SPR) * math.sqrt(max(0., 1 - (2 * t - 1) ** 2)); T = (1 - np.cos(np.linspace(0, math.pi, 19))) / 2
    for a, b in ((S1, A), (N1, F)):
        l = float(np.hypot(*(b - a)))
        for t0, t1 in zip(T[:-1], T[1:]): p, q = a + (b - a) * t0, a + (b - a) * t1; Q(p, q, arch(t0), arch(t1), TOP, TOP, [l * t0, l * t1], 108)
    d = 0.
    for t0, t1 in zip(T[:-1], T[1:]):
        p0, p1, q0, q1 = S1 + (A - S1) * t0, S1 + (A - S1) * t1, N1 + (F - N1) * t0, N1 + (F - N1) * t1; e = math.hypot(np.hypot(*(p1 - p0)), arch(t1) - arch(t0)); R.append((np.array([[*p0, z(arch(t0))], [*p1, z(arch(t1))], [*q1, z(arch(t1))], [*q0, z(arch(t0))]]), [0, 7.2], [d, d + e], 106)); R[-1] = (R[-1][0][[0, 3, 2, 1]], [0, 7.2], [d, d + e], 106); d += e
    for t in shapely.constrained_delaunay_triangles(AREA).geoms: V = np.array(t.exterior.coords)[:3]; R.append((np.c_[V, np.full(3, z(TOP))], None, None, 105))
    E = [(PIER[i], PIER[i + 1]) for i in range(n - 1)] + [(S1, A), (F, N1)]; s = 0.
    for a, b in E: l = float(np.hypot(*(b - a))); R.append((np.array([[*a, z(TOP)], [*b, z(TOP)], [*b, z(TOP + 1.0)], [*a, z(TOP + 1.0)]]), [s, s + l], [0, 1.0], 102)); s += l
    return R
