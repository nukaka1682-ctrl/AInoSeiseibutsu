"""建物でも塀でもない、街に 1 つだけの低い箱（地下鉄の明かり取りなど）。LiDAR の点の断面から寸法を読んで、手で組み立てる。
建物と同じ形の記録にして charts.load_cells が足すので、側面には 360° 写真、上の面には航空写真が貼られ、地面の写真からも奥が隠れ、通り抜けもできなくなる。
座標: 原点 o（ゲームの x, y）から、向き a（東から左回りの度）に u、その左に v。高さは H0 から"""
import math, numpy as np, shapely, shapely.geometry as sg
from common import *

class Bati:
    def __init__(s, o, a): t = math.radians(a); s.o = np.array(o, float); s.e = np.array([math.cos(t), math.sin(t)]); s.n = np.array([-s.e[1], s.e[0]]); s.F = []; s.G = []
    def p(s, u, v): return s.o + s.e * u + s.n * v
    def face(s, *q): s.F.append([np.array([[*s.p(u, v), z] for u, v, z in q])])
    def side(s, Q, top, bot, inn=False):
        """輪 Q（左回り）の側面。inn = 内向き（穴の壁）"""
        for a, b in zip(Q, Q[1:] + Q[:1]): a, b = (b, a) if inn else (a, b); s.face((*a, bot(a)), (*b, bot(b)), (*b, top(b)), (*a, top(a)))
    def lid(s, Q, top, holes=()): s.F.append([np.array([[*s.p(u, v), top((u, v))] for u, v in Q])] + [np.array([[*s.p(u, v), top((u, v))] for u, v in h[::-1]]) for h in holes])
    def rec(s, foot, zg, h, **at):
        pg = sg.Polygon([s.p(u, v) + [E0, N0] for u, v in foot]); return dict(id=-3, attr=dict(src='civ', box=1, **at), poly=shapely.to_wkb(pg), zg=float(zg), zmin=float(zg), cov=1., meshes=[s.F], h=float(h))

def cyprien():
    """サン＝シプリアン＝レピュブリック駅の明かり取り: れんがの箱（西の半分は深い吹き抜け、東の半分はガラスの屋根）と、西がわの、れんが色の坂"""
    S = lambda u: -3.417 + .0135 * u; N = lambda u: 2.870 + .0089 * u; top = lambda q: 9.366 - .0286 * q[0]; k = lambda z: (lambda q: z); U0, U1, W = 1.1, 37.65, .62; o = (-697., -89.2); R = []
    B = Bati(o, 12.2); Q = [(U0, S(U0)), (U1, S(U1)), (U1, N(U1)), (U0, N(U0))]; cut = lambda a, b: [(a, S(a) + W), (b, S(b) + W), (b, N(b) - W), (a, N(a) - W)]; H = [cut(2.7, 8.75), cut(9.2, 13.75), cut(14.2, 18.8), cut(20.4, U1 - .5)]
    B.side(Q, top, k(7.0)); B.lid(Q, top, H)
    for h, z in zip(H, (7.78, 7.70, 7.77, None)): zf = k(z) if z else (lambda q: top(q) - .11); B.side(h, top, zf, True); B.lid(h, zf)
    R.append(B.rec(Q, 7.6, 1.75)); B = Bati(o, 12.2); D = -17.35; rim = lambda q: max(7.30, 8.30 + .0553 * q[0]); inn = lambda q: rim(q) - .11; Q = [(D, S(D)), (U0 - .02, S(U0)), (U0 - .02, N(U0)), (D, N(D))]; h = [(D + .3, S(D) + .42), (U0 - .02, S(U0) + .42), (U0 - .02, N(U0) - .42), (D + .3, N(D) - .42)]
    B.side(Q, rim, k(7.0)); B.lid(Q[:2] + [h[1], h[0]], rim); B.lid([h[3], h[2]] + Q[2:], rim); B.lid([Q[0], h[0], h[3], Q[3]], rim); B.side(h, rim, inn, True); B.lid(h, inn); R.append(B.rec(Q, 7.35, .95)); return R

ALL = dict(cyprien=(cyprien, (573250, 6278750)))
_D = {}
def records(X, Y):
    """この升の箱の記録（charts.load_cells から）"""
    r = []
    for n, (f, c) in ALL.items():
        if c != (X, Y): continue
        if n not in _D: _D[n] = f()
        r += [dict(q) for q in _D[n]]
    return r
def area(m=0.): return shapely.union_all([shapely.from_wkb(r['poly']).buffer(m) for n, (f, c) in ALL.items() for r in records(*c)])
