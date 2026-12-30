"""ポン・ヌフ（1632 年完成、れんがと石の 7 連アーチ）の専用の形。
側面の形（アーチ・橋脚の上の抜き穴）は、川岸の写真を正面向きに直して測った。A = 橋の軸に沿った距離（東が +）、z = 標高"""
import sys, os, math, json, numpy as np
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import *
import shapely, shapely.affinity, shapely.geometry as sg
C0 = np.array([573933.872, 6279056.039]); D = np.array([.9745889, .2239999]); D /= np.hypot(*D); N = np.array([-D[1], D[0]]); HW = 10.70        # 軸の中心・向き・幅の半分（向きは水切りの根もとの点群から）
DECK = np.array([[-114, 141.95], [-108, 142.19], [-96, 142.65], [-84, 143.13], [-72, 143.62], [-60, 144.10], [-48, 144.58], [-36, 145.06], [-24, 145.56], [-12, 146.04], [0, 146.53], [12, 146.98], [24, 146.88], [36, 146.63], [48, 146.35], [60, 146.07], [72, 145.80], [84, 145.56], [96, 145.33], [108, 145.14]])
deck = lambda a: np.interp(a, DECK[:, 0], DECK[:, 1])
xy = lambda a, n: C0 + D * np.asarray(a)[..., None] + N * np.asarray(n)[..., None]
# 断面（点群から）: 胸壁の内と外、軒の上の段・下の段の縁。軸からの距離 = c + k·A。東の端では、川岸の通りへ向かって外へ広がる
SEC = dict(N=((9.44, .0012), (10.09, .0010), (10.73, .0012), (11.13, .0010)), S=((9.83, -.0012), (10.50, -.0015), (11.12, -.0015), (11.60, -.0015)))
ZP, ZL1, ZL2, ZW = .96, -.03, -.30, -.55                                                                 # 床からの高さ: 胸壁の上、軒の上の段、下の段、軒の下（= 壁の上の端）
FA = np.array([97, 97.5, 99, 100.5, 102, 103.5, 105, 106.5, 108, 109, 110, 111.6]); FL = dict(N=np.array([0, .06, .18, .51, .84, 1.36, 2.07, 2.64, 3.64, 4.6, 5.0, 5.6]), S=np.array([0, .02, .10, .25, .66, 1.21, 1.76, 2.35, 3.19, 4.1, 4.65, 5.3]))
flare = lambda side, a: np.interp(a, FA, FL[side], left=0.)
def sec(side, i, a): c, k = SEC[side][i]; return c + k * np.asarray(a, float) + flare(side, a)
def extrados(side, a):
    """いちばん東のアーチの、石の輪の外の線の高さ"""
    l = arch_line(arch(side)[6], 60); t = np.gradient(l, axis=0); t /= np.linalg.norm(t, axis=1)[:, None]; o = l + np.c_[-t[:, 1], t[:, 0]] * 1.7; k = np.argsort(o[:, 0]); return np.interp(a, o[k, 0], o[k, 1], right=133.)
def depth(side, A, Z):
    """側面の点 (A, z) の、軸からの距離。写真を貼る時に使う"""
    A, Z = np.asarray(A, float), np.asarray(Z, float); d = deck(A); h = Z - d; e = extrados(side, A); t = np.clip((Z - e) / np.maximum(d + ZW - e, .3), 0, 1); return np.where(h > ZL1, sec(side, 1, A), np.where(h > ZL2, sec(side, 2, A), np.where(h > ZW, sec(side, 3, A), HW + flare(side, A) * t * t * (3 - 2 * t))))

# アーチ（内側の線）: 西の端, 東の端, 頂点の高さ, 楕円の底の高さ, 丸みの指数
_SH = json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'pontneuf_side.json')))['shape']     # 側面の絵から測った値（pontneuf_side.py shape）
ARCH, ARCH_S = _SH['N']['arch'], _SH['S']['arch']; HOLE = {q: _SH[q]['hole'] for q in 'NS'}              # アーチ: 西の端, 東の端, 頂点, 楕円の底, 丸み  抜き穴: 中心, 幅の半分, 上, 下
# 水切り（点群から）: 中心, 幅の半分, 先までの長さ, 屋根のふち, 頂点, 台の幅の半分, 台の長さ
CAP = dict(N=[(-94.89, 2.51, 2.89, 134.37, 135.32, 3.7, 7.0), (-71.80, 2.53, 2.76, 134.49, 135.50, 3.6, 6.6), (-42.93, 2.74, 3.12, 134.58, 135.92, 3.9, 7.0), (-6.15, 3.23, 3.39, 134.90, 136.52, 4.3, 6.8), (36.09, 4.59, 4.83, 135.07, 137.08, 5.9, 7.7), (76.53, 4.24, 4.22, 134.82, 136.68, 5.4, 6.9)],
           S=[(-94.69, 2.01, 2.17, 134.65, 135.42, 3.5, 6.7), (-70.97, 2.08, 2.10, 134.77, 135.64, 3.9, 7.0), (-41.84, 2.08, 2.21, 134.97, 135.90, 3.5, 6.9), (-5.63, 2.36, 2.48, 135.26, 136.50, 3.9, 7.6), (35.96, 4.11, 4.40, 135.41, 137.15, 5.6, 8.0), (76.88, 3.69, 3.93, 135.10, 136.65, 5.4, 7.8)])
def arch_line(q, n=28):
    a0, a1, zc, zb, p = q; t = np.linspace(0, np.pi, n); c, s = -np.cos(t), np.sin(t); return np.c_[(a0 + a1) / 2 + (a1 - a0) / 2 * np.sign(c) * np.abs(c) ** (2 / p), zb + (zc - zb) * s ** (2 / p)]
def hole_line(q):
    c, w, zt, zb = q; h = zt - zb; return np.array([[c + x * w, zb + y * h] for x, y in ((-.96, .97), (-1., .72), (-.96, .5), (-.82, .3), (-.6, .13), (-.3, .02), (0, 0), (.3, .02), (.6, .13), (.82, .3), (.96, .5), (1., .72), (.96, .97), (.5, 1.), (0, 1.03), (-.5, 1.))])
def arch(side): return ARCH if side == 'N' else ARCH_S
def hole(side): return HOLE[side]
def outline(side): return [arch_line(q) for q in arch(side)] + [np.r_[h, h[:1]] for h in map(hole_line, hole(side))]

# ---------------------------------------------------------------- 形
ZB = 131.4; PH = ZP                                                                                      # 側面の下の端、胸壁の高さ
CUT = [-113.4, -94.8, -72., -43.2, -24.7, -6.2, 14., 35.8, 56.5, 76.5, 97., 111.6]; FN = [97., 98.5, 100., 101.5, 103., 104.5, 106., 107.5, 109., 110.3, 111.6]

def face(side):
    """壁の多角形 (A, z)。アーチと抜き穴をくり抜き、写真の絵に合わせて分ける。東の端は石の輪まで（その上は外へ広がる）"""
    a = np.unique(np.r_[CUT, DECK[:, 0], np.linspace(97, 111.6, 25)]); a = a[(a >= CUT[0]) & (a <= CUT[-1])]; top = deck(a) + ZW; top = np.where(a > 97., np.minimum(top, extrados(side, a)), top); g = sg.Polygon(np.r_[np.c_[a, top], [[a[-1], ZB], [a[0], ZB]]])
    for q in arch(side): l = arch_line(q); g = g.difference(sg.Polygon(np.r_[l, [[l[-1, 0], ZB - 1], [l[0, 0], ZB - 1]]]).buffer(0))
    for q in hole(side): g = g.difference(sg.Polygon(hole_line(q)).buffer(0))
    R = []
    for a0, a1 in zip(CUT[:-1], CUT[1:]):
        c = g.intersection(sg.box(a0, 0, a1, 999)); R.append((a0, a1, [p for p in (c.geoms if hasattr(c, 'geoms') else [c]) if p.geom_type == 'Polygon' and p.area > .05]))
    return R

def records():
    """建物と同じ形の記録。側面の壁・軒の 2 段・胸壁の外の面（写真の絵を貼る）と、胸壁の内の面・天端。{(X, Y): [記録]}"""
    O = np.array([E0, N0]); out = {}; P3 = lambda ring, n: np.array([[*(xy(a, n) - O), z - H0] for a, z in ring])
    for side in 'NS':
        s = 1 if side == 'N' else -1; cell = lambda a: out.setdefault(tuple(int(v // 250 * 250) for v in xy(a, s * HW)), []); v = lambda a, n, z: [*(xy(a, s * n) - O), z - H0]; band = lambda k, n0, n1: sg.Polygon([xy(a, s * float(n0(a))) for a in k] + [xy(a, s * float(n1(a))) for a in k[::-1]]).buffer(0); S = lambda i, o=0.: (lambda a: sec(side, i, a) + o)
        out_ = lambda q: np.array(q if s < 0 else q[::-1])                                               # 外から見て反時計回り（S の面は A が右、N の面は A が左）
        for a0, a1, ps in face(side):
            R = cell((a0 + a1) / 2); F = []
            for p in ps:
                rings = []
                for r, ccw in [(p.exterior, True)] + [(q, False) for q in p.interiors]: q = np.array(r.coords)[:-1]; q = q if (sg.LinearRing(q).is_ccw == ccw) else q[::-1]; rings.append(P3(q if s < 0 else q[::-1], s * HW))
                F.append(rings)
            R.append(dict(id=-4, attr=dict(src='civ', pn=side), poly=shapely.to_wkb(band([a0, a1], lambda a: HW - .15, lambda a: HW)), zg=132.6 - H0, zmin=ZB - H0, cov=1., meshes=[F], h=12., opt=dict(pn=side, D=TD)))
            k = np.array(FN) if a0 >= 97 else np.unique(np.r_[a0, a1, DECK[(DECK[:, 0] > a0) & (DECK[:, 0] < a1), 0]]); d = deck(k); F = []
            for i in range(len(k) - 1):
                for j, z0, z1 in ((1, ZL1, ZP), (2, ZL2, ZL1), (3, ZW, ZL2)): F.append([out_([v(k[i], S(j)(k[i]), d[i] + z0), v(k[i + 1], S(j)(k[i + 1]), d[i + 1] + z0), v(k[i + 1], S(j)(k[i + 1]), d[i + 1] + z1), v(k[i], S(j)(k[i]), d[i] + z1)])])
            R.append(dict(id=-4, attr=dict(src='civ', pn=side, gen=105), poly=shapely.to_wkb(band(k, S(0, .3), S(1))), zg=float(d.mean()) - H0, zmin=float(d.min()) + ZW - H0, cov=1., meshes=[F], h=1.5, opt=dict(pn=side, D=TD))); F = []
            for i in range(len(k) - 1):
                f = lambda j0, j1, z0, z1: np.array([v(k[i], S(j0)(k[i]), d[i] + z0), v(k[i + 1], S(j0)(k[i + 1]), d[i + 1] + z0), v(k[i + 1], S(j1)(k[i + 1]), d[i + 1] + z1), v(k[i], S(j1)(k[i]), d[i] + z1)]); F += [[q if s > 0 else q[::-1]] for q in (f(0, 0, -.25, ZP), f(0, 1, ZP, ZP), f(1, 2, ZL1, ZL1), f(2, 3, ZL2, ZL2))]      # 内の面、天端、軒の上
            R.append(dict(id=-4, attr=dict(src='civ', quay=True, ph=PH, gen=109), poly=shapely.to_wkb(band(k, S(0), S(1, -.16))), zg=float(d.mean()) - H0, zmin=float(d.min()) - .25 - H0, cov=1., meshes=[F], h=1.2))
    return out

def solid(bx):
    """写真のない所: アーチの天井・抜き穴の内側・水切り・東の端の張り出し・軒の下。[(V (4,3), 横 m, 高さ m, 種類)]（原点からの座標）"""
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
        for c, w, ln, ze, zc, bw, bl in CAP[side]:
            P = [(c - w, HW), (c, HW + ln), (c + w, HW)]; st = lambda f: [(c + (a - c) * f, HW + (n - HW) * f) for a, n in P]; n = max(2, round((zc - ze) / .30)); dz = (zc - ze) / n; d = 0.
            def ring(p, z0, z1, d=0.):                                                                      # 三角の柱の横の面
                for (a0, n0), (a1, n1) in zip(p[:-1], p[1:]): l = math.hypot(a1 - a0, n1 - n0); quad([(a0, s * n0, z0), (a1, s * n1, z0), (a1, s * n1, z1), (a0, s * n0, z1)], [d, d + l], [0, z1 - z0], 105, ((a0 + a1) / 2 - c, s * .8, 0)); d += l
            ring(P, ZB, ze)
            for i in range(n):                                                                              # 段のついた屋根（下の段ほど大きい）
                f0, f1 = 1 - i / n, 1 - (i + 1) / n; p, q = st(f0 + (.06 if i == 0 else 0)), st(max(f1, .02)); z0 = ze + i * dz; ring(p, z0, z0 + dz)
                for (u0, u1, v0, v1) in ((p[0], p[1], q[0], q[1]), (p[1], p[2], q[1], q[2])): quad([(u0[0], s * u0[1], z0 + dz), (u1[0], s * u1[1], z0 + dz), (v1[0], s * v1[1], z0 + dz), (v0[0], s * v0[1], z0 + dz)], [0, math.hypot(u1[0] - u0[0], u1[1] - u0[1])], [.05, .35], 105, (0, 0, 1))
            Q = [(c - bw, HW), (c - bw, HW + .8), (c, HW + bl), (c + bw, HW + .8), (c + bw, HW)]            # 水面すれすれの低い台
            ring(Q, ZB, 132.95)
            for (a0, n0), (a1, n1) in zip(Q[:-1], Q[1:]): l = math.hypot(a1 - a0, n1 - n0); quad([(a0, s * n0, 132.95), (a1, s * n1, 132.95), (c, s * HW, 132.96), (c, s * HW, 132.96)], [0, l], [0, 3.], 105, (0, 0, 1))
        for a0, a1 in zip(np.arange(CUT[0], CUT[-1] - .1, 4.5), np.arange(CUT[0] + 4.5, CUT[-1] + 4.4, 4.5)): p, q = [(a, float(mid(a)) + s * 4.965) for a in (a0, min(a1, CUT[-1]))]; quad([(*p, deck(p[0]) - .11), (*q, deck(q[0]) - .11), (*q, deck(q[0]) + .042), (*p, deck(p[0]) + .042)], [0, 4.5], [0, .15], KERB, (0, -s, 0))      # 縁石の立った面
        k = np.unique(np.r_[np.arange(CUT[0], 97, 12.), FN])                                                # 軒の下の面と、東の端の張り出し（れんが）
        for a0, a1 in zip(k[:-1], k[1:]):
            z0, z1 = deck(a0) + ZW, deck(a1) + ZW; quad([(a0, s * (HW + flare(side, a0)), z0), (a1, s * (HW + flare(side, a1)), z1), (a1, s * sec(side, 3, a1), z1), (a0, s * sec(side, 3, a0), z0)], [0, a1 - a0], [0, .5], 105, (0, 0, -1))
            if a0 < 97: continue
            T = np.linspace(0, 1, 6); g_ = lambda a: [(a, s * float(depth(side, a, e)), e) for e in (min(extrados(side, a), deck(a) + ZW - .05) + t * (deck(a) + ZW - .005 - min(extrados(side, a), deck(a) + ZW - .05)) for t in T)]; p, q = g_(a0), g_(a1)
            for i in range(5): quad([p[i], q[i], q[i + 1], p[i + 1]], [a0, a1], [p[i][2] - 134, p[i + 1][2] - 134], 104, (0, s, -.3))
    return R

KERB = -1 - (18 << 10 | 17 << 5 | 15)                                                                     # 縁石の色（ベージュの石。壁の種類の番号の負の数 = 無地）
TD = 24.; TA = (-114.5, 112.5); TZ = (131.2, 148.4)                                                      # 側面の絵の細かさ (px/m)、範囲
def texture(side):
    """側面全体の絵（左 = 西 = A が小さい方、上 = TZ[1]）。pontneuf_side.py が作って $OUT/pontneuf_N.png に置く"""
    import cv2; f = f'{OUT}/pontneuf_{side}.png'
    if not os.path.exists(f): import pontneuf_side as PS; PS.make(side)
    return cv2.imread(f)

def chart_image(c, side, z0, z1, D):
    """チャート（charts.py）の範囲を、仕上げの絵から切り出す"""
    import cv2, facades as F
    L = c['len']; w, h = max(4, int(round(L * D))), max(4, int(round((z1 - z0) * D))); P, _ = F.chart_points(c, (np.arange(w) + .5) / D, np.zeros(w)); a = (P[:, :2] + np.array([E0, N0]) - C0) @ globals()['D']; z = z1 + H0 - (np.arange(h) + .5) / D; x = np.tile(((a - TA[0]) * TD - .5).astype(np.float32)[None], (h, 1)); y = np.tile(((TZ[1] - z) * TD - .5).astype(np.float32)[:, None], (1, w)); return cv2.remap(texture(side), x, y, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)

def floor():
    """橋の床の形（胸壁の内の面まで。東の端は広がる）"""
    k = np.unique(np.r_[CUT[0], CUT[-2], FN]); return sg.Polygon([xy(a, -float(sec('S', 0, a))) for a in k] + [xy(a, float(sec('N', 0, a))) for a in k[::-1]])

# 床の横の断面（LiDAR の点の中央の値）: 車道の中心からの横 w（北が +）, 軸の床からの高さ。車道はまん中が高く、歩道は 12 cm 高い。車道の中心は、東へ行くほど少し北へ寄る
PROF = np.array([(-14, .10), (-9.5, .062), (-7, .050), (-4.97, .020), (-4.97, -.098), (-4.3, -.098), (-3.3, -.068), (-2, -.038), (-.8, -.015), (.1, -.003), (1, -.022), (2.2, -.050), (3.5, -.072), (4.3, -.092), (4.96, -.092), (4.96, .028), (5.5, .050), (7.5, .060), (9.5, .072), (14, .10)])
mid = lambda a: -.155 + .0022 * np.asarray(a, float)
def zt(x, y):
    """床の面の高さ（標高）。x, y は L93"""
    d = np.stack([np.asarray(x, float) - C0[0], np.asarray(y, float) - C0[1]], -1); a, w = d @ D, d @ N; p = PROF; return deck(a) + np.interp(w - mid(a), p[:, 0] + np.r_[0, np.diff(p[:, 0]) == 0] * 1e-6, p[:, 1])

def strips(bx, m=.25):
    """床の面を、断面の帯に分けて [(V (n,3), I)]（原点から）"""
    import civil as CV; O = np.array([E0, N0]); g = shapely.affinity.translate(floor().buffer(m, join_style='mitre'), -E0, -N0); R = []; k = np.linspace(CUT[0] - 1, CUT[-1] + 1, 20)
    if not g.intersects(sg.box(*bx)): return R
    for (w0, z0), (w1, z1) in zip(PROF[:-1], PROF[1:]):
        if w1 - w0 < 1e-6: continue
        q = g.intersection(sg.Polygon([xy(a, w0 + mid(a)) - O for a in k] + [xy(a, w1 + mid(a)) - O for a in k[::-1]]))
        for V, I in CV.grid_cut(q, bx, 6.25) if not q.is_empty else []: d = V + O - C0; a = d @ D; w = d @ N - mid(a); R.append((np.c_[V, deck(a) - H0 + z0 + (z1 - z0) * np.clip((w - w0) / (w1 - w0), 0, 1) + .015], I))
    return R

def guards(bx):
    """胸壁の内側の線（自転車が落ちないように）"""
    R = []; O = np.array([E0, N0])
    for s in (1, -1):
        for a in np.r_[np.arange(-113.4, 96.7, 5.), np.arange(96.6, 111.5, 1.5)]:
            b = min(a + (5. if a < 91.7 else 96.6 - a if a < 96.5 else 1.5), 111.6); sd = 'N' if s > 0 else 'S'; u, v = xy(a, s * float(sec(sd, 0, a))) - O, xy(b, s * float(sec(sd, 0, b))) - O; m = (u + v) / 2
            if bx[0] <= m[0] < bx[2] and bx[1] <= m[1] < bx[3]: R.append((*u, *v, float(deck(a + 2.5) - H0)))
    return R

if __name__ == '__main__': r = records(); print({k: len(v) for k, v in r.items()}, sum(len(p) for s in 'NS' for _, _, p in face(s)))
