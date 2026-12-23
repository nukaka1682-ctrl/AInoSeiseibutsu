"""ポン・ヌフ（1632 年完成、れんがと石の 7 連アーチ）の専用の形。
側面の形（アーチ・橋脚の上の抜き穴）は、川岸の写真を正面向きに直して測った。A = 橋の軸に沿った距離（東が +）、z = 標高"""
import sys, os, math, json, numpy as np
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import *
import shapely, shapely.affinity, shapely.geometry as sg
C0 = np.array([573933.872, 6279056.039]); D = np.array([.9740261, .2264358]); N = np.array([-D[1], D[0]]); HW = 10.72        # 軸の中心・向き・幅の半分
DECK = np.array([[-114, 141.95], [-108, 142.19], [-96, 142.65], [-84, 143.13], [-72, 143.62], [-60, 144.10], [-48, 144.58], [-36, 145.06], [-24, 145.56], [-12, 146.04], [0, 146.53], [12, 146.98], [24, 146.88], [36, 146.63], [48, 146.35], [60, 146.07], [72, 145.80], [84, 145.56], [96, 145.33], [108, 145.14]])
PIER = dict(N=np.array([-94.8, -72.0, -43.2, -6.2, 35.8, 76.5]), S=np.array([-94.7, -70.5, -41.8, -5.8, 36.0, 77.2]))          # 橋脚の中心（点群の水切りの頂点）。南北で少しずれている
deck = lambda a: np.interp(a, DECK[:, 0], DECK[:, 1])
xy = lambda a, n: C0 + D * np.asarray(a)[..., None] + N * np.asarray(n)[..., None]
# 写真ごとの目印: 橋脚の上の石の枠の中心 (絵で読んだ A, 本当の A)、胸壁の上の縁 (A, 絵で読んだ z)
PICK = dict(N={'b373a5e8': ([(-96.4, -94.8), (-72.75, -72.), (-43.4, -43.2), (-6.4, -6.2)], [(-10, 147.25), (-50, 145.5), (-100, 143.65)]),
               '6ed21b23': ([(-68.7, -72.), (-40.4, -43.2), (-4.93, -6.2), (36.17, 35.8)], [(-10, 146.9), (-50, 145.5), (-80, 144.1), (40, 147.5)]),
               'f72afd84': ([(-4.2, -6.2), (38.33, 35.8), (76.67, 76.5)], [(90, 146.6), (50, 147.2)]),
               '958d850b': ([(75.33, 76.5), (34.17, 35.8), (-8.83, -6.2), (-46., -43.2), (-75.25, -72.), (-98.3, -94.8)], [(100, 148.), (60, 147.8), (0, 146.9), (-60, 141.5), (-100, 138.5)]),
               '7133b4fc': ([(75.8, 76.5), (35.2, 35.8), (-5.83, -6.2)], [(100, 145.4), (60, 145.4), (20, 146.2), (-10, 144.75)])},
            S={'2be8d9af': ([(-101.8, -94.7), (-77., -70.5), (-46.3, -41.8), (-8.8, -5.8)], [(-110, 144.4), (-60, 145.6), (-10, 147.4)]),
               '2c3d3129': ([(35.3, 36.), (76.7, 77.2)], [(10, 147.7), (50, 147.0)]),
               '1f09ab95': ([(38.3, 36.), (78.3, 77.2)], [(10, 146.7), (50, 146.5), (80, 146.2)])})
_POSE = None

def poses():
    """目印に合わせて直した写真の姿勢 {id: (C, R, 側)}"""
    global _POSE
    if _POSE is not None: return _POSE
    f = OUT + '/pose/pontneuf.json'
    if os.path.exists(f): _POSE = {k: (np.array(v[0]), np.array(v[1]).reshape(3, 3), v[2]) for k, v in json.load(open(f)).items()}; return _POSE
    import panolib as PL, pose as PO, poses_run as PR
    from scipy.optimize import least_squares
    P = PL.panos(); ids = [m['id'] for m in P['M']]; _POSE = {}
    for side, Q in PICK.items():
        s = 1 if side == 'N' else -1
        for k, (pa, pz) in Q.items():
            i = next(j for j in ids if j.startswith(k)); r = PR.one(P['idx'][i]); C = np.array(r['C0']) + r['q'][:3]; R = PO.small_rot(*r['q'][3:]) @ rot_pano(*r['hpr']); wall = lambda a, z: np.r_[C0 + D * a + N * s * HW, z]
            ray = lambda a, z: (wall(a, z) - C) @ R                       # 絵で読んだ所の、カメラから見た向き
            rays = [(ray(a, 141.5), t, None) for a, t in pa] + [(ray(a, z), None, a) for a, z in pz]
            def hit(p, v):
                Rn = PO.small_rot(*p[3:]) @ R; Cn = C + p[:3]; d = Rn @ v; n = N * s; t = (HW - (Cn[:2] - C0) @ n) / (d[:2] @ n); q = Cn + d * t; return (q[:2] - C0) @ D, q[2]
            def res(p):
                e = []
                for v, t, a in rays:
                    A, z = hit(p, v); e.append((A - t) / .25 if t is not None else (z - deck(A) - .95) / .12)
                return np.r_[e, p / np.array([.8, .8, .15, 1., .4, .4] if r['kind'] == 'X' else [4., 4., .5, 10., 6., 6.])]
            o = least_squares(res, np.zeros(6), x_scale=[1, 1, .2, .5, .2, .2]); p = o.x; e = res(p)[:len(rays)]; print(side, k, 'med', round(r['inf']['med'], 2), 'p', p.round(2).tolist(), 'err', np.round(e * np.array([.25 if t is not None else .12 for _, t, _ in rays]), 2).tolist())
            _POSE[i] = (C + p[:3], PO.small_rot(*p[3:]) @ R, side)
    json.dump({k: (v[0].tolist(), v[1].ravel().tolist(), v[2]) for k, v in _POSE.items()}, open(f, 'w')); return _POSE

def elevation(pid, a0, a1, z0, z1, d, off=0.):
    """写真 1 枚 → 側面の正面の絵（左から右は、外から見た向き）。d = px/m"""
    import cv2, panolib as PL
    P = PL.panos(); C, R, side = poses()[pid]; s = 1 if side == 'N' else -1; im = cv2.imread(PL.get_pano(P['M'][P['idx'][pid]], 'hd')); w, h = int(round((a1 - a0) * d)), int(round((z1 - z0) * d)); a = a0 + (np.arange(w) + .5) / d; a = a[::-1] if s > 0 else a; A, Z = np.meshgrid(a, z1 - (np.arange(h) + .5) / d)
    X = np.concatenate([xy(A, np.full(A.shape, s * (HW + off))), Z[..., None]], -1).reshape(-1, 3); u, v, _ = project_equirect(X, C, R, im.shape[1], im.shape[1] // 2); return cv2.remap(im, (u - .5).reshape(h, w).astype(np.float32), (v - .5).reshape(h, w).astype(np.float32), cv2.INTER_LINEAR, borderMode=cv2.BORDER_WRAP)

# アーチ（内側の線）: 西の端, 東の端, 頂点の高さ, 楕円の底の高さ, 丸みの指数
ARCH = [(-110.2, -99.3, 139.9, 133.6, 2.0), (-90.9, -76.3, 140.95, 133.4, 2.0), (-67.6, -47.8, 142.0, 133.2, 2.0), (-38.6, -10.8, 143.3, 133.0, 2.0), (-1.9, 29.9, 144.55, 132.8, 2.0), (41.9, 71.0, 143.6, 132.9, 2.0), (82.2, 110.0, 142.6, 133.0, 2.0)]
# 抜き穴: 中心, 幅の半分, 上, 下
HOLE = [(-94.8, 2.0, 140.3, 137.7), (-72.0, 2.4, 141.1, 137.9), (-43.2, 2.3, 142.0, 138.4), (-6.2, 2.75, 143.1, 139.3), (35.8, 2.8, 143.4, 139.3), (76.5, 2.4, 142.7, 139.0)]
def arch_line(q, n=28):
    a0, a1, zc, zb, p = q; t = np.linspace(0, np.pi, n); c, s = -np.cos(t), np.sin(t); return np.c_[(a0 + a1) / 2 + (a1 - a0) / 2 * np.sign(c) * np.abs(c) ** (2 / p), zb + (zc - zb) * s ** (2 / p)]
def hole_line(q):
    c, w, zt, zb = q; h = zt - zb; return np.array([[c + x * w, zb + y * h] for x, y in ((-.96, .97), (-1., .72), (-.96, .5), (-.82, .3), (-.6, .13), (-.3, .02), (0, 0), (.3, .02), (.6, .13), (.82, .3), (.96, .5), (1., .72), (.96, .97), (.5, 1.), (0, 1.03), (-.5, 1.))])
ARCH_S = [(-110.2, -97.6, 140.1, 133.6, 2.0), (-90.8, -74.2, 141.2, 133.4, 2.0), (-66.0, -45.3, 142.3, 133.2, 2.0), (-37.2, -9.0, 143.6, 133.0, 2.0), (-1.6, 31.6, 144.95, 132.8, 2.0), (42.1, 72.3, 144.0, 132.9, 2.0), (82.9, 110.0, 142.9, 133.0, 2.0)]
def arch(side): return ARCH if side == 'N' else ARCH_S
def hole(side): return [(PIER[side][i], *q[1:]) for i, q in enumerate(HOLE)]
def outline(side): return [arch_line(q) for q in arch(side)] + [np.r_[h, h[:1]] for h in map(hole_line, hole(side))]

# ---------------------------------------------------------------- 形
ZB = 131.4; PH = .95; TW = .45                                                                        # 側面の下端、胸壁の高さと厚さ
CUT = dict(N=[-113.4, -94.8, -72., -43.2, -24.7, -6.2, 14., 35.8, 56.5, 76.5, 96., 111.6], S=[-113.4, -94.7, -70.5, -41.8, -23.1, -5.8, 15., 36., 57.2, 77.2, 97., 111.6])
WID = dict(N=[2.9, 3.0, 3.4, 3.4, 5.4, 4.6], S=[2.7, 3.2, 3.0, 3.2, 4.5, 5.0]); CAPZ = [135.5, 135.6, 136.1, 136.5, 137.1, 136.8]

def face(side):
    """側面の多角形 (A, z)。アーチと抜き穴をくり抜き、写真の絵に合わせて分ける"""
    a = np.unique(np.r_[CUT[side], DECK[:, 0]]); a = a[(a >= CUT[side][0]) & (a <= CUT[side][-1])]; g = sg.Polygon(np.r_[np.c_[a, deck(a) + PH], [[a[-1], ZB], [a[0], ZB]]])
    for q in arch(side): l = arch_line(q); g = g.difference(sg.Polygon(np.r_[l, [[l[-1, 0], ZB - 1], [l[0, 0], ZB - 1]]]).buffer(0))
    for q in hole(side): g = g.difference(sg.Polygon(hole_line(q)).buffer(0))
    R = []
    for a0, a1 in zip(CUT[side][:-1], CUT[side][1:]):
        c = g.intersection(sg.box(a0, 0, a1, 999)); R.append((a0, a1, [p for p in (c.geoms if hasattr(c, 'geoms') else [c]) if p.geom_type == 'Polygon' and p.area > .05]))
    return R

def records():
    """建物と同じ形の記録。側面（外の面）と胸壁（内の面・天端）。{(X, Y): [記録]}"""
    O = np.array([E0, N0]); out = {}
    P3 = lambda ring, n: np.array([[*(xy(a, n) - O), z - H0] for a, z in ring])
    for side in 'NS':
        s = 1 if side == 'N' else -1
        for a0, a1, ps in face(side):
            c = xy((a0 + a1) / 2, s * HW); key = (int(c[0] // 250 * 250), int(c[1] // 250 * 250)); R = out.setdefault(key, []); F = []
            for p in ps:
                rings = []
                for r, ccw in [(p.exterior, True)] + [(q, False) for q in p.interiors]:
                    q = np.array(r.coords)[:-1]; q = q if (sg.LinearRing(q).is_ccw == ccw) else q[::-1]; q = q if s < 0 else q[::-1]          # 外から見て反時計回り（S の面は A が右、N の面は A が左）
                    rings.append(P3(q, s * HW))
                F.append(rings)
            band = lambda n0, n1: sg.Polygon([xy(a0, s * n0), xy(a1, s * n0), xy(a1, s * n1), xy(a0, s * n1)]).buffer(0)
            R.append(dict(id=-4, attr=dict(src='civ', pn=side), poly=shapely.to_wkb(band(HW - .15, HW)), zg=132.6 - H0, zmin=ZB - H0, cov=1., meshes=[F], h=12., opt=dict(pn=side, D=TD)))
            k = np.unique(np.r_[a0, a1, DECK[(DECK[:, 0] > a0) & (DECK[:, 0] < a1), 0]]); F = []; zt = deck(k) + PH - H0; zd = deck(k) - .25 - H0; v = lambda a, n, z: [*(xy(a, s * n) - O), z]
            for i in range(len(k) - 1):
                q = np.array([v(k[i], HW - TW, zd[i]), v(k[i + 1], HW - TW, zd[i + 1]), v(k[i + 1], HW - TW, zt[i + 1]), v(k[i], HW - TW, zt[i])]); F.append([q if s > 0 else q[::-1]]); q = np.array([v(k[i], HW - TW, zt[i]), v(k[i + 1], HW - TW, zt[i + 1]), v(k[i + 1], HW, zt[i + 1]), v(k[i], HW, zt[i])]); F.append([q if s > 0 else q[::-1]])
            R.append(dict(id=-4, attr=dict(src='civ', quay=True, ph=PH), poly=shapely.to_wkb(band(HW - TW, HW - .16)), zg=float(zd.mean()) + .25, zmin=float(zd.min()), cov=1., meshes=[F], h=1.2))
    return out

def solid(bx):
    """写真のない所: アーチの天井・抜き穴の内側・橋脚の水切り。[(V (4,3), 横 m, 高さ m, 種類)]（原点からの座標）"""
    R = []; O = np.array([E0, N0]); X0 = sg.box(*bx); g = shapely.affinity.translate(sg.Polygon([xy(-125, -22), xy(120, -22), xy(120, 22), xy(-125, 22)]), -E0, -N0)
    if not g.intersects(X0): return R
    def quad(p, s, h, k, out):                                                                              # p = [(A, n, z)] × 4、out = 見える側の向き (A, n, z)
        V = np.array([[*(xy(a, n) - O), z - H0] for a, n, z in p]); m = V.mean(0)
        if not (bx[0] <= m[0] < bx[2] and bx[1] <= m[1] < bx[3]): return
        c = np.cross(V[1] - V[0], V[2] - V[0]); c = c if np.abs(c).sum() > 1e-6 else np.cross(V[2] - V[0], V[3] - V[0]); o = np.array([*(D * out[0] + N * out[1]), out[2]])
        R.append((V, s, h, k) if c @ o > 0 else (V[[1, 0, 3, 2]], [s[1], s[0]], h, k))
    ns = np.linspace(-HW, HW, 6)
    for qn, qs in zip(ARCH, ARCH_S):
        L = [arch_line([n + (m - n) * (HW - k) / (2 * HW) for n, m in zip(qn, qs)], 25) for k in ns]
        L = [np.r_[[[l[0, 0], ZB]], l, [[l[-1, 0], ZB]]] for l in L]; t = np.r_[0, np.cumsum(np.hypot(*np.diff(L[2], axis=0).T))]; c = np.array([(qn[0] + qn[1]) / 2, 134.])
        for j in range(len(ns) - 1):
            for i in range(len(t) - 1): a, b, e, f = L[j][i], L[j][i + 1], L[j + 1][i + 1], L[j + 1][i]; o = c - (a + b) / 2; quad([(a[0], ns[j], a[1]), (b[0], ns[j], b[1]), (e[0], ns[j + 1], e[1]), (f[0], ns[j + 1], f[1])], [t[i], t[i + 1]], [ns[j] + HW, ns[j + 1] + HW], 106, (o[0], 0, o[1]))
    for qn, qs in zip(hole('N'), hole('S')):
        a, b = hole_line(qn), hole_line(qs); t = np.r_[0, np.cumsum(np.hypot(*np.diff(np.r_[a, a[:1]], axis=0).T))]; c = np.array([qn[0], (qn[2] + qn[3]) / 2])
        for i in range(len(a)):
            j = (i + 1) % len(a); m = (a[i] + a[j]) / 2
            for u, v in ((0, .5), (.5, 1)): w = lambda k, x: (a[k] + (b[k] - a[k]) * x); p0, p1, p2, p3 = w(i, u), w(j, u), w(j, v), w(i, v); y0, y1 = HW - 2 * HW * u, HW - 2 * HW * v; quad([(p0[0], y0, p0[1]), (p1[0], y0, p1[1]), (p2[0], y1, p2[1]), (p3[0], y1, p3[1])], [t[i], t[i + 1]], [HW - y0, HW - y1], 107, (c[0] - m[0], 0, c[1] - m[1]))
    for side in 'NS':
        s = 1 if side == 'N' else -1
        for c, w, zc in zip(PIER[side], WID[side], CAPZ):
            ln = 5.0; ze = zc - 1.45; P = [(c - w, HW), (c - w, HW + .9), (c, HW + ln + .6), (c + w, HW + .9), (c + w, HW)]; d = 0.
            for (a0, n0), (a1, n1) in zip(P[:-1], P[1:]):
                l = math.hypot(a1 - a0, n1 - n0); m = np.array([(a0 + a1) / 2 - c, ((n0 + n1) / 2 - HW - 1.5) * s]); quad([(a0, s * n0, ZB), (a1, s * n1, ZB), (a1, s * n1, ze), (a0, s * n0, ze)], [d, d + l], [0, ze - ZB], 105, (m[0], m[1], 0)); d += l
            for (a0, n0), (a1, n1) in zip(P[:-1], P[1:]): l = math.hypot(a1 - a0, n1 - n0); quad([(a0, s * n0, ze), (a1, s * n1, ze), (c, s * (HW - .02), zc), (c, s * (HW - .02), zc)], [0, l], [0, 2.4], 105, (0, 0, 1))
            # 水面すれすれの低い台
            Q = [(c - w - .5, HW), (c - w - .5, HW + 1.2), (c, HW + 8.2), (c + w + .5, HW + 1.2), (c + w + .5, HW)]
            for (a0, n0), (a1, n1) in zip(Q[:-1], Q[1:]): l = math.hypot(a1 - a0, n1 - n0); quad([(a0, s * n0, ZB), (a1, s * n1, ZB), (a1, s * n1, 132.95), (a0, s * n0, 132.95)], [0, l], [0, 1.55], 105, ((a0 + a1) / 2 - c, s, 0)); quad([(a0, s * n0, 132.95), (a1, s * n1, 132.95), (c, s * HW, 132.96), (c, s * HW, 132.96)], [0, l], [0, 3.], 105, (0, 0, 1))
    return R
# 写真ごとの使える範囲: A の区間と、手前の塀の上の線（A, z を結ぶ折れ線。これより上だけ使う）。先頭ほど優先
VALID = dict(N=[('6ed21b23', [(-86, 57.5)], [(-88, 131), (-50, 131.5), (-14, 135.3), (62.8, 143.3)]), ('b373a5e8', [(-114, -9)], [(-114, 131), (-60, 131.4), (-4, 136.8)]), ('7133b4fc', [(-16, 112)], [(-16, 131), (112, 131)]), ('958d850b', [(-114, 112)], [(-114, 131), (112, 131)])],
             S=[('2be8d9af', [(-114, 37.)], [(-114, 131), (-9, 131.5), (-7.3, 132.7), (38.7, 139.5)]), ('2c3d3129', [(6.2, 58.6), (64.8, 88)], [(5.3, 131.7), (44.7, 137.2), (72, 141.8), (90, 144.1)]), ('1f09ab95', [(55, 91)], [(54.7, 140.1), (95.3, 144.4)]), ('2be8d9af', [(37, 72)], [(38.7, 139.5), (69.3, 142.2)])])
TD = 16.; TA = (-114.5, 112.5); TZ = (131.2, 148.4)                                                      # 仕上げの絵の細かさ (px/m)、範囲

def parapet_fix(im, side):
    """胸壁の上の縁のずれ e(A) を絵の中の横の線から測って、上の方だけ上下に直す"""
    import cv2
    h, w = im.shape[:2]; g = cv2.GaussianBlur(cv2.cvtColor(im, cv2.COLOR_BGR2GRAY).astype(np.float32), (0, 0), 1.); a = TA[0] + (np.arange(w) + .5) / TD; top = (TZ[1] - deck(a) - PH) * TD; E = np.arange(-1.3, 1.31, 1 / TD); G = []
    for e in E: y = (top - e * TD).astype(np.float32)[None]; x = np.arange(w, dtype=np.float32)[None]; f = lambda d: cv2.remap(g, x, y + d, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)[0]; G.append(np.abs(f(1.6) - f(-1.6)))
    G = cv2.GaussianBlur(np.array(G, np.float32), (0, 0), sigmaX=6 * TD, sigmaY=1.); G = G / np.maximum(G.max(0), 1e-3) - .10 * np.abs(E)[:, None]; e = E[G.argmax(0)]; e = cv2.GaussianBlur(cv2.medianBlur(e.astype(np.float32)[None], 5), (0, 0), 5 * TD)[0]
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32); k = np.clip((yy - top[None]) / (4.5 * TD), 0, 1); return cv2.remap(im, xx, (yy - e[None].astype(np.float32) * TD * (1 - k)).astype(np.float32), cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE), e

def texture(side):
    """側面全体の絵（左 = 西 = A が小さい方、上 = TZ[1]）。$OUT/pontneuf_N.png に置く"""
    import cv2, facades as F
    f = f'{OUT}/pontneuf_{side}.png'
    if os.path.exists(f): return cv2.imread(f)
    w, h = int((TA[1] - TA[0]) * TD), int((TZ[1] - TZ[0]) * TD); A = TA[0] + (np.arange(w) + .5) / TD; Z = TZ[1] - (np.arange(h) + .5) / TD; acc = np.zeros((h, w, 3), np.float32); am = np.zeros((h, w), np.float32); I = []; L = np.full((h, w), -1); below = Z[:, None] < deck(A)[None] + PH - .08
    for j, (k, rg, ln) in enumerate(VALID[side]):
        i = next(q for q in poses() if q.startswith(k)); im = elevation(i, *TA, *TZ, TD); im = im if side == 'S' else im[:, ::-1]; im, e = parapet_fix(im, side); ln = np.array(ln); m = np.any([(A > a) & (A < b) for a, b in rg], axis=0)[None] & (Z[:, None] > np.interp(A, ln[:, 0], ln[:, 1])[None]) & below; im = im.astype(np.float32); nm = 0
        if j and (m & (am > .5)).sum() > 2000:
            g0, g1 = F.hp(np.clip(acc, 0, 255), 6), F.hp(im, 6); H, nm, er = F.fit_shift(g0.astype(np.float32), g1.astype(np.float32), am > .5, m, TD, rng=.9, patch=4.)
            if H is not None: im = cv2.warpPerspective(im, H, (w, h), flags=cv2.INTER_LINEAR | cv2.WARP_INVERSE_MAP, borderMode=cv2.BORDER_REPLICATE)
        o = (m & (am > .5)).astype(np.float32)
        if o.sum() > 2000: r = np.log((acc + 6) / (im + 6)); g = np.array([np.median(r[..., c][o > .5]) for c in range(3)]); q, ww = F.blur_m(np.clip(r - g, -.7, .7), o, 3 * TD); q = cv2.GaussianBlur(g + q * np.clip(ww * 4, 0, 1)[..., None], (0, 0), TD); im = (im + 6) * np.exp(np.clip(q, -1.4, 1.4)) - 6
        t = m & (L < 0); L[t] = j; I.append(np.clip(im, 0, 255)); acc[t] = I[-1][t]; am = np.maximum(am, m.astype(np.float32)); print(side, k, 'e', np.round(e[::400], 2).tolist(), 'match', nm, 'px', int(t.sum()))
    if side == 'S':                                                                                      # 南側で塀に隠れて見えない所: 北側の絵を橋脚の位置に合わせて借りる
        n = texture('N').astype(np.float32); x = np.interp(A, np.r_[TA[0], PIER['S'], TA[1]], np.r_[TA[0], PIER['N'], TA[1]]); xx = np.tile(((x - TA[0]) * TD - .5).astype(np.float32)[None], (h, 1)); yy = np.tile((np.arange(h) + .3 * TD * 0).astype(np.float32)[:, None], (1, w)); n = cv2.remap(n, xx, yy, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE); o = (am > .5) & (A > 20)[None] & below & (Z > 137)[:, None]; g = np.array([np.median(np.log((acc[..., c][o] + 6) / (n[..., c][o] + 6))) for c in range(3)]); I.append(np.clip((n + 6) * np.exp(g) - 6, 0, 255)); L[(L < 0) & below] = len(I) - 1
    s = L < 0; L[s] = L.max(); o = F.multiband(I, [cv2.GaussianBlur((L == j).astype(np.float32), (0, 0), 2.) for j in range(len(I))], 4); o = np.clip(o, 0, 255)
    top = ((TZ[1] - deck(A) - PH + .10) * TD).astype(int); yy = np.maximum(np.arange(h)[:, None], top[None]); o = recolor(o[yy, np.arange(w)[None]], side); cv2.imwrite(f, o.astype(np.uint8)); return o.astype(np.uint8)

def recolor(im, side):
    """石とレンガの色を、くもりの日の光で見た色に寄せる（北側は青い日かげと露出オーバー、南側は日なたで撮れているため）"""
    import cv2
    h, w = im.shape[:2]; m = np.zeros((h, w), np.uint8); f = lambda r: np.array([[(a - TA[0]) * TD, (TZ[1] - z) * TD] for a, z in np.array(r.coords)]).astype(np.int32)
    for _, _, ps in face(side):
        for p in ps:
            q = np.zeros((h, w), np.uint8); cv2.fillPoly(q, [f(p.exterior)], 1)
            for i in p.interiors: cv2.fillPoly(q, [f(i)], 0)
            m |= q
    A = TA[0] + (np.arange(w) + .5) / TD; Z = TZ[1] - (np.arange(h) + .5) / TD; m = cv2.erode(m, np.ones((5, 5), np.uint8)) * (Z[:, None] > 137) * (Z[:, None] < deck(A)[None] + PH - .3); L = cv2.cvtColor((im / 255).astype(np.float32), cv2.COLOR_BGR2Lab); T = []; xs = np.arange(-108, 110, 8.)
    for x in xs:
        c0, c1 = max(0, int((x - 10 - TA[0]) * TD)), min(w, int((x + 10 - TA[0]) * TD)); v = L[:, c0:c1][m[:, c0:c1] > 0]; hi, lo = np.percentile(v[:, 1], 78), np.percentile(v[:, 1], 40); b, t = np.median(v[v[:, 1] >= hi], 0), np.median(v[v[:, 1] <= lo], 0); T.append(np.r_[t, b])
    T = np.array(T); T = np.stack([cv2.GaussianBlur(T[:, i].astype(np.float32)[None], (0, 0), 1.2)[0] for i in range(6)], 1); g = np.stack([np.interp(A, xs, T[:, i]) for i in range(6)], 1)[None]; C = cv2.GaussianBlur(L[..., 1:], (0, 0), 1.6); o = L.copy(); da = np.maximum(g[..., 4] - g[..., 1], 1.); ka = np.clip((17. if side == 'N' else 15.) / da, 1., 3.4); kb = np.clip(ka * .55, .8, 1.6); o[..., 1] = 1.5 + (C[..., 0] - g[..., 1]) * ka; o[..., 2] = 11 + (C[..., 1] - g[..., 2]) * kb
    if side == 'N': kl = np.clip(20 / np.maximum(g[..., 0] - g[..., 3], 4), .9, 1.5); o[..., 0] = 72 + (L[..., 0] - g[..., 0]) * kl
    else: y = cv2.GaussianBlur(L[..., 0] * (m > 0), (0, 0), 3 * TD) / np.maximum(cv2.GaussianBlur((m > 0).astype(np.float32), (0, 0), 3 * TD), 1e-3); o[..., 0] = 62 + (L[..., 0] - y) + (y - 62) * .35
    o[..., 1] = np.clip(o[..., 1], -6, 30); o[..., 2] = np.clip(o[..., 2], -4, 34); o[..., 0] = np.clip(o[..., 0], 3, 97); return np.clip(cv2.cvtColor(o.astype(np.float32), cv2.COLOR_Lab2BGR) * 255, 0, 255)

def chart_image(c, side, z0, z1, D):
    """チャート（charts.py）の範囲を、仕上げの絵から切り出す"""
    import cv2, facades as F
    L = c['len']; w, h = max(4, int(round(L * D))), max(4, int(round((z1 - z0) * D))); P, _ = F.chart_points(c, (np.arange(w) + .5) / D, np.zeros(w)); a = (P[:, :2] + np.array([E0, N0]) - C0) @ globals()['D']; z = z1 + H0 - (np.arange(h) + .5) / D; x = np.tile(((a - TA[0]) * TD - .5).astype(np.float32)[None], (h, 1)); y = np.tile(((TZ[1] - z) * TD - .5).astype(np.float32)[:, None], (1, w)); return cv2.remap(texture(side), x, y, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)

def guards(bx):
    """胸壁の内側の線（自転車が落ちないように）"""
    R = []; O = np.array([E0, N0])
    for s in (1, -1):
        for a in np.arange(-113.4, 111.6, 5.):
            u, v = xy(a, s * (HW - TW)) - O, xy(min(a + 5, 111.6), s * (HW - TW)) - O; m = (u + v) / 2
            if bx[0] <= m[0] < bx[2] and bx[1] <= m[1] < bx[3]: R.append((*u, *v, float(deck(a + 2.5) - H0)))
    return R

if __name__ == '__main__': r = records(); print({k: len(v) for k, v in r.items()}, sum(len(p) for s in 'NS' for _, _, p in face(s)))
