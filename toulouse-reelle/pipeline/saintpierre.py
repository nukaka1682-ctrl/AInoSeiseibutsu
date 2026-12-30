"""サン＝ピエール橋と、その西の取り付き道路（2026 年の姿）。
2022 年に車を止めて、南東の半分が絵の描かれた歩行者の帯、北西の半分が 2 方向の自転車道になった。取り付き道路の北西の歩道は、車道だった所まで広げた明るいコンクリート。
点群（2022 年春）と 5 cm の航空写真（2019 年）は工事の前なので、360°写真（2026-05-07）と 20 cm の航空写真（2022 年夏）を、欄干を手がかりに平らにして、位置と色を測った。
t = 橋の長さ方向（rivers.py と同じ。橋そのものは 48〜286、取り付き道路は -80〜48）、w = 横（北西が +）、高さは車道の中心線から。"""
import math, json, os, numpy as np, cv2, shapely, shapely.geometry as sg
from common import *

A_, B_ = np.array([-486.8, 233.4]), np.array([-348.2, 485.2]); D_ = (B_ - A_) / np.hypot(*(B_ - A_)); N_ = np.array([-D_[1], D_[0]])
_J = json.load(open(os.path.dirname(os.path.abspath(__file__)) + '/saintpierre.json')); ZT, Z0 = np.float64(_J['z']), _J['t0']      # 車道の中心線の高さ（点群）。t = t0 から 2 m ごと
TA, TE, TW = -80., 305.6, -101.5                                                                               # 描く範囲: 車道 TA〜TE、北西の歩道 TW〜
def zc(t): return np.interp(t, Z0 + 2. * np.arange(len(ZT)), ZT)
def tw(x, y): return (np.asarray(x) - A_[0]) * D_[0] + (np.asarray(y) - A_[1]) * D_[1], (np.asarray(x) - A_[0]) * N_[0] + (np.asarray(y) - A_[1]) * N_[1]
def xy(t, w): t, w = np.asarray(t, float), np.asarray(w, float); return np.stack([A_[0] + D_[0] * t + N_[0] * w, A_[1] + D_[1] * t + N_[1] * w], -1)
_BOX = sg.Polygon([xy(t, w) for t, w in ((-104, -11.5), (315, -11.5), (315, 11), (-104, 11))])
def near(x0, y0, x1, y1): return _BOX.intersects(sg.box(x0, y0, x1, y1))

# ---- 断面 ------------------------------------------------------------------------------------------------------
def wse(t): return np.interp(t, [-80, -28, -12, 8, 24, 48], [-4.0, -4.0, -4.2, -4.2, -4.38, -4.38])           # 南東の縁石・低い壁の足もと
def wnw(t): return np.interp(t, [31.5, 37., 48, 50], [2.15, 4.5, 4.5, 4.5])                                   # 北西の縁石（t = 31.5〜37 はななめ）・低い壁の足もと
_S = np.float64([(-100, .11, .13), (-80, .11, .12), (-70, .11, .16), (-60, .12, .16), (-50, .09, .13), (-35, .10, .12), (-20, .08, .11), (-10, .08, .10), (0, .07, .10), (13., .07, .10), (15.6, -.03, .05), (20.6, -.03, .05), (23.5, .06, .09), (30, .08, .10), (35, .27, .27), (40, .41, .40), (45, .47, .51), (48, .57, .59), (50, .60, .61), (284, .59, .62), (287, .59, .61), (290, .54, .57), (295, .42, .45), (300, .27, .32), (305, .12, .15)])
_N = np.float64([(-100, .13, .24), (-80, .13, .26), (-60, .13, .24), (-45, .14, .24), (-20, .13, .21), (0, .12, .18), (13., .12, .18), (15.6, .03, .16), (20.6, .03, .16), (24, .12, .19), (31, .13, .19), (35, .15, .20), (37., .20, .27), (40, .30, .37), (45, .58, .67), (48, .70, .78), (50, .745, .82), (284, .75, .82), (287, .74, .81), (290, .65, .72), (295, .51, .58), (300, .33, .41), (305, .13, .18)])
def se(t, w): f = np.clip((-4.4 - w) / 1.9, 0, 1); return np.interp(t, _S[:, 0], _S[:, 1]) * (1 - f) + np.interp(t, _S[:, 0], _S[:, 2]) * f          # 南東の歩道の高さ（中心線から）
def nw(t, w): u = wnw(t); f = np.clip((w - u) / np.maximum(6.4 - u, .5), 0, 1); return np.interp(t, _N[:, 0], _N[:, 1]) * (1 - f) + np.interp(t, _N[:, 0], _N[:, 2]) * f
def road(t, w): return np.interp(w, [-4.4, -3.4, -2., 0, 1.5, 4.5], [-.075, -.05, -.025, 0, .015, .035])
def zd(t, w):
    """面の高さ（原点から）"""
    t, w = np.asarray(t, float), np.asarray(w, float); return zc(t) + np.where(w < wse(t), se(t, w), np.where(w > wnw(t), nw(t, w), road(t, w)))

# ---- 路面の絵 ----------------------------------------------------------------------------------------------------
# 模様は 41.32 m のくり返し。(p, w) の折れ線（p は T0 からの距離）。2022 年の航空写真で 6 周期を重ねて読んだ平均
T0, PER = 42.25, 41.32
def cr(P, n=12):
    P = np.asarray(P, float); Q = np.r_[P[:1] * 2 - P[1:2], P, P[-1:] * 2 - P[-2:-1]]; o = []; u = np.linspace(0, 1, n, endpoint=False)[:, None]
    for i in range(1, len(Q) - 2): a, b, c, d = Q[i - 1:i + 3]; o.append(.5 * (2 * b + (c - a) * u + (2 * a - 5 * b + 4 * c - d) * u * u + (3 * b - 3 * c + d - a) * u ** 3))
    return np.vstack(o + [Q[-2:-1]]) + [0, .2]
L = lambda *v: np.float64(v).reshape(-1, 2)
_ocB = L(3.3,1.7, 3.05,.3, 3.0,-.8, 3.25,-1.8, 3.9,-2.55, 4.7,-2.75, 5.5,-2.4, 6.0,-1.7, 5.95,-1.0, 5.45,-.5, 4.9,-.45); _ocO = L(4.9,-.45, 5.3,.2, 6.1,.62, 7.0,.6, 7.9,.1, 8.5,-.8, 8.6,-1.8, 8.2,-2.9, 7.5,-3.7, 7.0,-4.4)
_A = L(9.6,1.7, 9.95,.9, 10.0,.2, 9.75,-.7, 9.4,-1.6, 9.35,-2.4, 9.7,-3.4, 9.9,-4.4); _B = L(11.0,1.7, 11.15,.6, 10.9,-.5, 10.5,-1.6, 10.55,-2.6, 10.9,-3.6, 11.0,-4.4)
_V0 = L(12.2,1.7, 12.95,.8, 13.2,0, 12.8,-.9, 12.1,-1.9, 11.85,-2.7, 12.15,-3.6, 12.5,-4.4); _V1 = L(14.3,1.7, 14.95,.7, 15.05,-.2, 14.65,-1.2, 13.95,-2.1, 13.75,-2.8, 14.05,-3.7, 14.4,-4.4)
_O0 = L(16.85,1.7, 16.9,.5, 17.25,-.5, 17.95,-1.6, 18.25,-2.6, 17.95,-3.6, 17.45,-4.4); _O1 = L(18.5,1.7, 18.3,.5, 18.75,-.5, 19.45,-1.6, 19.7,-2.6, 19.4,-3.6, 19.0,-4.4)
_C0 = L(21.9,1.7, 21.0,.9, 20.8,.1, 21.15,-.95, 21.65,-1.8, 21.85,-2.6, 21.6,-3.5, 21.1,-4.4); _C1 = L(25.3,1.7, 25.9,.9, 26.5,0, 26.7,-.9, 26.4,-1.7, 25.8,-2.35, 24.95,-2.6, 24.15,-2.35, 23.7,-1.7); _C2 = L(23.7,-1.7, 24.4,-1.25, 24.85,-.8, 24.95,-.2, 24.6,.4, 23.8,.68, 23.0,.45, 22.4,-.15, 22.45,-.95, 22.95,-1.8, 23.35,-2.7, 23.35,-3.5, 23.05,-4.4)
_K0 = L(27.6,1.7, 27.95,.9, 28.35,-.1, 28.5,-1.2, 28.35,-2.2, 28.0,-3.1, 27.3,-4.4); _K1 = L(28.8,1.7, 29.15,.9, 29.6,0, 30.05,-.9, 30.45,-1.9, 30.6,-2.9, 30.4,-3.7, 30.1,-4.4)
_C = L(31.35,1.7, 31.3,.6, 31.6,-.5, 32.1,-1.6, 32.15,-2.6, 31.9,-3.5, 31.9,-4.4); _D = L(33.35,1.7, 33.2,.6, 33.6,-.4, 34.0,-1.4, 33.9,-2.4, 33.65,-3.3, 33.7,-4.4)
_P0 = L(35.5,1.6, 36.15,.85, 36.1,.15, 35.5,-.6, 35.2,-1.2, 35.6,-1.95, 36.2,-2.75, 36.15,-3.35, 35.55,-4.3); _P1 = L(37.5,1.6, 38.2,.9, 38.25,.3, 37.65,-.45, 37.3,-1.15, 37.6,-1.9, 38.25,-2.6, 38.35,-3.25, 37.85,-4.3); _E = L(39.4,1.7, 39.4,.7, 39.9,-.2, 40.2,-1.1, 39.9,-2.1, 39.7,-3.1, 39.85,-4.4)
# 日なたの写真で測った明るさ（線形 BGR）× .62 = ほかの道と合う明るさ
_l = lambda *v: np.float32(v) * np.float32([.655, .690, .655])                       # 写真の色 → ゲームの色（明るさと、ゲームの光の色のずれの直し）
def _s(*v): v = np.float32(v); g = v.mean(); return _l(*(g * (v / g) ** 1.14))      # 絵の具の色は、少しあざやかに
COL = dict(new=_l(.150, .137, .126), old=_l(.350, .356, .368), teal=_s(.362, .352, .262), ochre=_s(.248, .340, .432), violet=_s(.312, .245, .262), orange=_s(.215, .290, .432), pale=_l(.53, .55, .54), white=_l(.70, .72, .72), walk=_l(.395, .415, .440), conc=_l(.505, .530, .535), kerb=_l(.44, .46, .46), sew=_l(.415, .435, .45), brown=_l(.285, .298, .325), lane=_s(.405, .400, .315), seal=_l(.05, .05, .05), hatch=_l(.085, .083, .085))
PICT = [(54.95, 2.33, .8), (54.98, 1.08, 1.), (87.02, 2.42, .9), (87.26, 1.14, 1.), (120.18, 2.35, .6), (120.12, 1.05, .8), (171.78, 2.32, .75), (171.69, 1.05, 1.), (200.38, 2.32, .75), (200.24, 1.05, 1.), (228.16, 2.31, .6), (228.11, 1.02, 1.), (256.29, 2.30, .6), (256.14, 1.02, .9), (280.21, 2.35, .85), (280.08, 1.06, 1.), (12.4, 1.55, .9), (12.3, .10, .9), (21.9, 1.6, .9), (21.8, .1, .9), (30.2, 1.6, .85), (30.1, .1, .9), (42.0, 2.65, .8), (289.8, 1.06, .9), (289.9, 2.35, .7)]      # 自転車の印（左はし t、横のまん中、こさ）
GHOST = [(58.6, -2.6, 0), (99.7, -2.5, 1), (140.6, -2.7, 0), (181.8, -2.4, 1), (223.5, -2.6, 0), (264.9, -2.6, 1)]                                          # うすい色の小さな絵（なしの形・耳のある形）
RES, WT, WB = .02, 6.96, -6.80

def _nz(h, w, s, rng):
    """大きさ s 画素のなめらかなむら（平均 0、標準偏差 1）"""
    a = cv2.resize(rng.standard_normal((int(h / s) + 3, int(w / s) + 3)).astype(np.float32), None, fx=s, fy=s, interpolation=cv2.INTER_CUBIC)[:h, :w]; return (a - a.mean()) / max(a.std(), 1e-6)

class Pic:
    """t = ta〜tb の、平らに見た絵（行 0 = w が WT の側、線形 BGR）"""
    def __init__(s, ta, tb): s.ta, s.tb = ta, tb; s.n = int(round((tb - ta) / RES)); s.m = int(round((WT - WB) / RES)); s.C = np.zeros((s.m, s.n, 3), np.float32); s.w = WT - (np.arange(s.m) + .5) * RES; s.t = ta + (np.arange(s.n) + .5) * RES
    def _al(s, f, P):
        P = [np.asarray(p, float) for p in P]; Q = np.vstack(P); c0, c1 = int((Q[:, 0].min() - s.ta) / RES) - 12, int((Q[:, 0].max() - s.ta) / RES) + 13; r0, r1 = int((WT - Q[:, 1].max()) / RES) - 12, int((WT - Q[:, 1].min()) / RES) + 13; c0, r0, c1, r1 = max(c0, 0), max(r0, 0), min(c1, s.n), min(r1, s.m)
        if c1 - c0 < 1 or r1 - r0 < 1: return None
        M = np.zeros((r1 - r0, c1 - c0), np.uint8); f(M, [np.round(np.c_[(p[:, 0] - s.ta) / RES - .5 - c0, (WT - p[:, 1]) / RES - .5 - r0] * 16).astype(np.int32) for p in P]); return np.s_[r0:r1, c0:c1], M.astype(np.float32) / 255
    def _mix(s, q, col, a, clip):
        if q is None: return
        k, M = q; M = M * a
        if clip is not None: M = M * clip(s.t[k[1]][None], s.w[k[0]][:, None])
        s.C[k] += M[..., None] * (np.float32(col) - s.C[k])
    def fill(s, P, col, a=1., clip=None): s._mix(s._al(lambda M, p: cv2.fillPoly(M, p, 255, cv2.LINE_AA, 4), [P]), col, a, clip)
    def line(s, P, wd, col, a=1., clip=None): s._mix(s._al(lambda M, p: cv2.polylines(M, p, False, 255, max(1, int(round(wd / RES))), cv2.LINE_AA, 4), [P]), col, a, clip)
    def rect(s, t0, t1, w0, w1, col, a=1.):
        i = (s.w > w0) & (s.w < w1); j = (s.t > t0) & (s.t < t1)
        if i.any() and j.any(): k = np.s_[np.flatnonzero(i)[0]:np.flatnonzero(i)[-1] + 1, np.flatnonzero(j)[0]:np.flatnonzero(j)[-1] + 1]; s.C[k] += a * (np.float32(col) - s.C[k])
    def zone(s, f, col): s.C[f(s.t[None], s.w[:, None])] = col

def _bike(s, t, w, a):
    """自転車の印: 平たいだ円の車輪 2 つと、ななめに走る人（写真の印をなぞった形。長さ 1.27 m）"""
    f = lambda x, y: (t - .06 + x * .0025, w + (208 - y) * .0025); el = lambda x, y, rx, ry: [f(x + rx * math.cos(v), y + ry * math.sin(v)) for v in np.linspace(0, 2 * math.pi, 28, endpoint=False)]; c = COL['white']
    s.fill(el(195, 110, 118, 62), c, a); s.fill(el(194, 308, 118, 63), c, a); s.fill(el(575, 180, 49, 22), c, a); s.fill([f(*p) for p in ((118, 214), (225, 204), (300, 222), (318, 180), (300, 178), (290, 196), (250, 194), (246, 178), (295, 156), (330, 158), (348, 222), (450, 180), (372, 140), (362, 122), (380, 118), (470, 164), (505, 180), (545, 172), (545, 194), (505, 212), (440, 240), (352, 272), (300, 256), (225, 228), (120, 234))], c, a)

def canvas(ta, tb):
    s = Pic(ta, tb); K = COL; rng = np.random.default_rng(int(ta * 7) + 90001)
    # 下地
    s.zone(lambda t, w: np.broadcast_to(True, (s.m, s.n)), K['old']); s.zone(lambda t, w: (t < 46.2) & (w < 99), K['brown'])
    s.zone(lambda t, w: (w > -.07) & (w < 1.76) & (t > 45.9) & (t < 287.5), K['new']); s.zone(lambda t, w: (w > 1.02) & (w < 1.95) & (t < 31.) & ((t < 15) | (t > 21)), K['new'] * 1.12)
    ST = lambda t, w: np.where(t < 31, (w > -4.12) & (w < -.86), (w > -4.17) & (w < -.07)) & (t > TA) & ((t < 45.) | (t > 46.25))
    s.zone(lambda t, w: ST(t, w) & (t < 287.5), K['teal']); s.zone(lambda t, w: ST(t, w) & (t < 31.), K['lane']); s.zone(lambda t, w: (t > 288.) & (t < TE - .6) & (w > -4.1) & (w < -.02), K['teal'])
    up = lambda t, w: ((t > 45.) & (w < -.07)) | ((t <= 45.) & (t > 31.) & (w < -.07))                                                                    # 模様は帯の中だけ
    s.fill([(31, -.5), (41.4, 2.25), (45., 2.25), (45., -.07), (31, -.07)], K['old'] * 1.28); clip = lambda t, w: up(t, w) & (t < 287.5)
    for k in range(-1, 6):
        o = T0 + PER * k
        if o + PER + 3 < ta or o - 1 > tb: continue
        q = lambda P: cr(P) + [o, 0]; jo = lambda a, b: np.vstack([q(a), q(b)[::-1]]); ln = lambda P: s.line(q(P), .125, K['pale'], .95, clip); lo = max(31.05, 0) if k < 0 else -1e9; c2 = lambda t, w: clip(t, w) & (t > lo)
        fil = lambda P, c: s.fill(P, c, 1., c2)
        ob = np.vstack([[[o + .42, 1.9]], q(_ocB), q(_ocO)[1:], [[o + .42, -4.4]]]); fil(ob, K['ochre']); fil(jo(_V0, _V1), K['violet']); fil(jo(_O0, _O1), K['orange']); fil(np.vstack([q(_C0), q(_C2)[::-1], q(_C1)[::-1]]), K['violet']); fil(jo(_K0, _K1), K['ochre']); fil(jo(_P0, _P1), K['violet'] if k == 0 else K['orange'])
        for P in (_ocB, _ocO, _A, _B, _V0, _V1, _O0, _O1, _C0, _C1, _C2, _K0, _K1, _C, _D, _P0, _P1, _E):
            if k >= 0 or (P[:, 0].min() + o > 31.4): ln(P)
        s.line([(o + .42, 1.9), (o + .42, -4.4)], .125, K['pale'], .95, clip)
        s.fill(np.c_[o + 34.65 + .55 * np.cos(np.linspace(0, 6.283, 24)) * np.interp(np.linspace(0, 6.283, 24), [0, 3.14, 6.283], [1, .75, 1]), .75 + .95 * np.sin(np.linspace(0, 6.283, 24))], K['pale'], .95, c2)
    for t, w, e in GHOST:                                                                                                                                 # 小さな絵
        u = np.linspace(0, 2 * math.pi, 40, endpoint=False); r = .40 + .06 * np.sin(u); s.fill(np.c_[t + .62 * np.cos(u) * (1 - .18 * np.cos(u)), w + r * np.sin(u)], K['pale'], .85, clip)
        for v in ((-1, 1) if e else ()): s.fill([(t + .42, w + v * .05), (t + .80, w + v * .26), (t + .40, w + v * .36)], K['pale'], .85, clip)
        for v in (-.13, .13): s.fill(np.c_[t + .18 + .05 * np.cos(u), w + v + .05 * np.sin(u)], K['violet'], .8, clip)
    # 白い線: 橋の上は 2 本、西の自転車道は中心の点線
    for a, b in ((.015, .145), (.355, .505)): s.rect(46.3, 287.4, a, b, K['white']); [s.rect(t, t + .9, a, b, K['white'], .9) for t in np.arange(288.4, 304, 1.8)]
    s.rect(46.3, 287.4, .145, .355, K['new'] * .9)
    for i in range(24):
        t = -76.6 + 3.5 * i
        if t < 11.5: s.rect(t, t + 1., .86, .96, K['white'], .9)
    for t in (24.4, 27.9): s.rect(t, t + 1., .86, .96, K['white'], .9)
    # 横断歩道
    s.zone(lambda t, w: (t > 15.2) & (t < 21.) & (w > -.86) & (w < 2.15), K['new'] * 1.05)
    for w in (1.1, 0., -1.02): s.rect(15.4, 20.8, w - .25, w + .25, K['white'], .95)
    for w in (-2.15, -3.2): s.rect(15.4, 20.8, w - .25, w + .25, K['pale'], .55)
    for t, w, a in PICT: _bike(s, t, w, a)
    for t, w, r in ((30., -2.5, .75), (48.4, -2.6, .62)):                                                                                                  # 「20」のだ円
        u = np.linspace(0, 2 * math.pi, 48); s.line(np.c_[t + r * 1.45 * np.cos(u), w + r * np.sin(u)], .12, K['white'], .9); g = lambda x, y: (t + x * r * 1.0, w + y * r); s.line([g(*p) for p in ((.45, .55), (.62, .42), (.62, .18), (.30, .1), (-.45, .55), (-.45, .08))], .10, K['white'], .9); s.line(np.c_[t + r * .55 * np.cos(u), w - r * .33 + r * .20 * np.sin(u)], .09, K['white'], .9)
    # 東の端: 5 × 10 の丸と 2 本の波
    for i in range(10):
        for j in range(5): u = np.linspace(0, 2 * math.pi, 26); s.fill(np.c_[289.1 + .85 * i + .29 * np.cos(u), -.5 - .78 * j + .29 * np.sin(u)], [K['pale'], K['ochre'], K['violet'], K['old'] * [1.0, .86, .78]][(i + 2 * j) % 4], .92)
    for t in (299.4, 302.0): s.line(np.c_[t + .35 * np.sin(np.linspace(0, 5.4, 30)), np.linspace(0, -4.1, 30)], .125, K['pale'], .95)
    s.rect(TE - .6, TE + .1, -4.2, 4.4, K['conc'])
    # つぎ目（鉄のくし）
    for a, b in ((45.0, 46.3), (287.3, 288.0)): s.rect(a, b, -4.4, 4.5, K['old'] * 1.05); s.rect((a + b) / 2 + (.0 if b > 200 else .0), (a + b) / 2 + .36, -4.4, 4.5, K['hatch'])
    for t in np.arange(45.66, 46.02, .06): s.rect(t, t + .03, -4.4, 4.5, K['old'] * .7)
    s.rect(282.7, 288., 1.8, 2.9, K['old'] * 1.15, .8); s.rect(282.7, 287.3, -2.6, -.7, K['pale'], .45)
    # ひび割れ（取り付き道路の古い舗装）
    for i in range(60):
        t, w, h = rng.uniform(-80, 31), rng.uniform(-.5, 1.), rng.uniform(-.5, .5); P = [(t, w)]
        for _ in range(int(rng.uniform(8, 26))): h += rng.normal(0, .35); h *= .92; t += .16 * math.cos(h); w = float(np.clip(w + .16 * math.sin(h), -.5, 1.8)); P.append((t, w))
        s.line(P, .02, K['new'] * .7, .55)
    # 歩道
    e0, e1 = wse(s.t), wnw(s.t); W = s.w[:, None]
    m = np.broadcast_to(W < e0, (s.m, s.n)); s.C[m] = np.where((np.broadcast_to(s.t, (s.m, s.n))[m] < 31.)[:, None], K['sew'], K['walk'])
    m = np.broadcast_to(W > e1, (s.m, s.n)); s.C[m] = np.where((np.broadcast_to(s.t, (s.m, s.n))[m] < 37.)[:, None], K['conc'], K['walk'])
    g = np.clip(1 - np.abs(W - (e0 - .08)) / .10, 0, 1) * (s.t < 31); s.C += (g[..., None] > .2) * (K['kerb'] - s.C); g = ((W < e1) & (W > e1 - .27) & (s.t < 33.)); s.C += g[..., None] * (K['conc'] * .82 - s.C)     # 南東の縁石、北西のコンクリートの側溝
    for t in np.arange(-98.4, 37, 4.6): s.C += ((np.abs(s.t - t) < .012)[None] & (W > e1))[..., None] * (.55 * s.C - s.C)                                      # 歩道のつぎ目
    for t0, t1, w0, w1 in ((-13.7, -12.4, 5.35, 5.85), (24.4, 26., 5.2, 5.65), (43.8, 45.1, 5.15, 5.5)): s.rect(t0, t1, w0, w1, K['hatch'])
    for t0, t1, w0, w1 in ((15.4, 18., -5.35, -4.75), (15.6, 17.8, 2.75, 3.25), (18.5, 20.7, 2.75, 3.25)): s.rect(t0, t1, w0, w1, K['white'], .9)               # 横断歩道の前の白い板
    # よごれ・すり減り・粒
    n1, n2, n3 = _nz(s.m, s.n, 150, rng), _nz(s.m, s.n, 28, rng), _nz(s.m, s.n, 7, rng); f = rng.standard_normal((s.m, s.n)).astype(np.float32); f1 = cv2.GaussianBlur(f, (0, 0), .8); f1 /= f1.std(); v = .045 * n1 + .035 * n2 + .025 * n3 + .075 * f1
    inn = (W > e0) & (W < e1); ed = np.minimum(np.abs(W - e0), np.abs(W - e1)); v = v * np.where(inn, 1., .62) - np.where(inn & (s.t > 31), .32 * np.exp(-(ed / .13) ** 2), .16 * np.exp(-(ed / .07) ** 2)); pt = ST(s.t[None], W); v = v - .20 * (pt & (f1 > 1.75)); s.C *= np.exp(v)[..., None].astype(np.float32); return s

# ---- 地面の絵・種類・縁石・高さ（pack.py から呼ぶ）-----------------------------------------------------------------------
_lo = lambda t: np.interp(t, [-14.7, -14.6, 37.9, 38., 48.9, 49., 286., 287.], [-5.98, -6.5, -6.5, -9.2, -9.2, -6.66, -6.66, -6.8])          # 絵を描く横の範囲（壁の内側まで）
_hi = lambda t: np.interp(t, [-13.7, -13.6, 48., 49., 286., 287.], [6.2, 6.62, 6.62, 6.86, 6.86, 6.95])
_CV = None
def _pic():
    """全体の絵（2 cm ごと、行 0 = 北西、sRGB の BGR）。1 度だけ作って $OUT に置く"""
    global _CV
    if _CV is None:
        f = f'{OUT}/saintpierre.npy'; h = os.path.dirname(os.path.abspath(__file__)); new = max(os.path.getmtime(f'{h}/saintpierre.{e}') for e in ('py', 'json'))
        if not os.path.exists(f) or os.path.getmtime(f) < new:
            c = cv2.GaussianBlur(canvas(TW, TE + .1).C, (0, 0), 1.3); c = np.clip(c, 0, 1); c = np.where(c <= .0031308, 12.92 * c, 1.055 * np.maximum(c, 1e-9) ** (1 / 2.4) - .055); np.save(f + f'.{os.getpid()}.npy', np.round(c * 255).astype(np.uint8)); os.replace(f + f'.{os.getpid()}.npy', f)
        _CV = np.load(f, mmap_mode='r')
    return _CV

def _grid(n, x0, y1, res, m=0.):
    """格子の点の (t, w) と、橋にかかる行・列の範囲"""
    q = _BOX.intersection(sg.box(x0, y1 - n * res, x0 + n * res, y1).buffer(m))
    if q.is_empty: return None
    a, b, c, d = q.bounds; j0, j1 = max(0, int((a - x0) / res) - 1), min(n, int((c - x0) / res) + 2); i0, i1 = max(0, int((y1 - d) / res) - 1), min(n, int((y1 - b) / res) + 2)
    if j1 - j0 < 2 or i1 - i0 < 2: return None
    k = np.s_[i0:i1, j0:j1]; return (k, *tw((x0 + (np.arange(j0, j1) + .5) * res)[None], (y1 - (np.arange(i0, i1) + .5) * res)[:, None]))

def paint(g, x0, y1, res):
    """地面の絵 g（行 0 = 北、左上が (x0, y1)）に、測った絵を描く"""
    q = _grid(g.shape[0], x0, y1, res)
    if q is None: return g
    k, t, w = q; C = _pic(); lo = np.where(t < TA, 1.95, _lo(t)); a = np.clip(np.minimum(np.minimum(t - TW, TE - t), np.minimum(w - lo, _hi(t) - w)) / .08 + .5, 0, 1).astype(np.float32)[..., None]
    if not a.any(): return g
    c0, c1 = max(0, int((t.min() - TW) / RES) - 4), min(C.shape[1], int((t.max() - TW) / RES) + 5); p = cv2.remap(cv2.GaussianBlur(np.ascontiguousarray(C[:, c0:c1]), (0, 0), max(res / RES * .42, .01)), ((t - TW) / RES - .5 - c0).astype(np.float32), ((WT - w) / RES - .5).astype(np.float32), cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE).astype(np.float32); g = g.copy(); g[k] = np.clip(np.round(g[k] * (1 - a) + p * a), 0, 255).astype(np.uint8); return g

def mat(a, x0, y1, res=.25):
    """舗装の種類: 車道と南東の古い歩道はアスファルト、北西の広い歩道と橋の歩道はコンクリート"""
    q = _grid(a.shape[0], x0, y1, res)
    if q is None: return a
    k, t, w = q; m = (t > TW) & (t < TE) & (w > np.where(t < TA, 2.15, _lo(t))) & (w < _hi(t)); con = (w > wnw(t)) | ((w < wse(t)) & (t > 31)); a = a.copy(); a[k] = np.where(m, np.where(con, 4 * 32, 0), a[k]).astype(np.uint8); return a

def level(g, x0, y1, res=.5):
    """地面の高さの図（標高）: 工事で変わった歩道を、測った断面にする。(x0, y1) = 図の左上"""
    q = _grid(max(g.shape), x0, y1, res)
    if q is None: return g
    k, t, w = q; H, W = g.shape; k = np.s_[k[0].start:min(k[0].stop, H), k[1].start:min(k[1].stop, W)]; t, w = t[:k[0].stop - k[0].start, :k[1].stop - k[1].start], w[:k[0].stop - k[0].start, :k[1].stop - k[1].start]
    lo = np.where(t < TA + 3, 1.9, np.where(t < -14.6, -5.9, -6.9)); hi = np.where(t < -13.6, 6.3, 7.1); a = np.where((w > lo) & (w < hi), np.clip(np.minimum((t - TW) / 2.5, (307. - t) / 2.5), 0, 1), 0.); a = np.where((t > 1.) & (t < 286.6), 0, a); g = g.copy(); g[k] = g[k] * (1 - a) + (zd(t, np.clip(w, -6.4, 6.4)) + H0) * a; return g

def _cross(t, f, O, TS):
    P = xy(t, f(t)) - O; u = [t]
    for k in (0, 1):
        for v in (0., TS): a, b = P[:-1, k] - v, P[1:, k] - v; i = np.flatnonzero(a * b < 0); u.append(t[i] + a[i] / (a[i] - b[i]) * (t[i + 1] - t[i]))
    return np.unique(np.concatenate(u))
def kerb(R, O, TS):
    """縁石の線（pack.kerb_runs の形: 升目の m、高い側への向き、低い方・高い方の高さ）: 古い線を消して、いまの線を入れる"""
    if not near(O[0], O[1], O[0] + TS, O[1] + TS): return R
    keep = []
    for P, N, zl, zh in R:
        t, w = tw(P[:, 0] + O[0], P[:, 1] + O[1]); bad = (t > TW - 1.5) & (t < 309) & (w < 6.4) & (w > np.where(t < TA, -.6, -6.6)); i = 0
        while i < len(P):
            j = i
            while j + 1 < len(P) and bad[j + 1] == bad[i]: j += 1
            if not bad[i] and j > i: keep.append((P[i:j + 1], N[i:j + 1], zl[i:j + 1], zh[i:j + 1]))
            i = j + 1
    for a, b, f, sd, up in ((TW, -.6, wnw, 1, nw), (TA, -.6, wse, -1, se), (287.4, 306.5, wse, -1, se), (287.4, 306.5, wnw, 1, nw)):
        t = np.arange(a, b + .01, .5); t = _cross(t, f, O, TS); w = f(t); P = xy(t, w) - O; i = (P > -1e-4).all(1) & (P < TS + 1e-4).all(1); e = np.clip(np.minimum(t - a, 306.5 - t) / 1.5, .15, 1)
        if i.sum() > 1: z = zc(t); lo = z + road(t, w - sd * .05); keep.append((np.clip(P[i], 0, TS), np.repeat(N_[None] * sd, i.sum(), 0), lo[i], (lo + (z + up(t, w + sd * .1) - lo) * e)[i]))
    return keep

def breakline(t): return None

# ---- 床 ---------------------------------------------------------------------------------------------------------
D0, D1 = -.6, 287.4                                                                                             # 橋の床で作る範囲（その外は地面）
_CUT = np.unique(np.r_[D0, np.arange(0, 287, 2.), 13., 15.6, 20.6, 23.5, 31.5, 35., 37., 41., 43.4, 47.99, 48.01, D1])
def decks(bx):
    """床の面 [(V, I)]（原点から）。段の所で分ける"""
    if not near(*bx): return []
    import civil as CV
    bb = sg.box(*bx); R = []; out = lambda t: -6.42 if t < 48 else -6.63; ouN = lambda t: 6.56 if t < 48 else 6.80
    def add(P, f):
        p = sg.Polygon(xy(*np.float64(P).T)).intersection(bb)
        for q in (p.geoms if hasattr(p, 'geoms') else [p]):
            if q.geom_type == 'Polygon' and q.area > 1e-3: V, I = CV.tris(sg.polygon.orient(q)); t, w = tw(V[:, 0], V[:, 1]); R.append((np.c_[V, zc(t) + f(t, w) + .015], np.asarray(I)))
    for a, b in zip(_CUT[:-1], _CUT[1:]):
        c = (a + b) / 2
        if not bb.intersects(sg.Polygon(xy([a, b, b, a], [-9.3, -9.3, 7, 7]))): continue
        sa, sb, na, nb = float(wse(a)), float(wse(b)), float(wnw(a)), float(wnw(b)); add([(a, out(c)), (b, out(c)), (b, sb), (a, sa)], se); add([(a, na), (b, nb), (b, ouN(c)), (a, ouN(c))], nw); v = [(sa, sb), (-3.4, -3.4), (-2., -2.), (0., 0.), (1.5, 1.5), (na, nb)]
        for (p, q), (r, u) in zip(v[:-1], v[1:]):
            if r - p > .01 or u - q > .01: add([(a, p), (b, q), (b, u), (a, r)], road)
        if 41. <= a and b <= 43.4: add([(a, -8.85), (b, -8.85), (b, -6.42), (a, -6.42)], lambda t, w: .36 + 0 * t)
    return R

# ---- 壁（civil.py から呼ぶ）-----------------------------------------------------------------------------------------
_top = lambda *p: (lambda t: np.interp(t, *np.float64(p).reshape(-1, 2).T))
HS, HN = _top(-14.6, 1.24, -13, 1.24, 0, 1.31, 10, 1.28, 20, 1.27, 30, 1.34, 36, 1.42, 38.5, 1.48), _top(-13.6, 1.38, 0, 1.36, 10, 1.37, 20, 1.38, 30, 1.40, 45, 1.42, 47.3, 1.47)       # 石の欄干の上の端（中心線から）
ES, EN = _top(288, 1.79, 290, 1.71, 293, 1.66, 295, 1.59, 298, 1.53, 301, 1.46, 306, 1.34, 309, 1.32), _top(288, 1.99, 290, 1.89, 293, 1.79, 295, 1.72, 297, 1.69, 299, 1.59, 301, 1.48, 306, 1.27, 311, 1.20)
HW = _top(-99, 3.5, -85, 3.7, -78, 3.45, -70, 3.25, -62, 3.05, -53.2, 2.8)                                              # 北西の古い高い壁
WALL = [(-53.2, -99., 6.42, HW), (-13.6, -52.3, 6.42, lambda t: 0 * t + 1.37), (0., -13.6, 6.5, None), (-68., -57.5, -6.42, lambda t: 0 * t + 1.5), (-44., -20.5, -6.42, _top(-44, 1.42, -40, 1.27, -20, 1.2)), (-13.3, 0., -6.42, None), (287.5, 306.8, -6.74, None), (308.4, 287.5, 6.96, None)]
_BAND = sg.Polygon(xy([-100, 309.5, 309.5, -100], [-7.6, -7.6, 7.6, 7.6]))
def dropped(P): l = sg.LineString(P); return l.intersection(_BAND).length > .55 * l.length                               # この帯の中にある、点群から自動で作った壁・柵は使わない
def walls():
    """護岸と同じ形の壁の列（左が上の段 = 道の側）。t0 → t1 の向き、外の面の w、上の端（なければ欄干の台だけ）"""
    R = []
    for t0, t1, w, top in WALL:
        n = max(2, int(math.ceil(abs(t1 - t0)))); u = (np.arange(n) + .5) / n; t = t0 + (t1 - t0) * u; o = np.sign(w); zu = zc(t) + (nw(t, w) if o > 0 else se(t, w)); X = np.stack([xy(t, w + o * d) for d in (.7, 1.2, 1.8)]); a = np.floor((X.reshape(-1, 2).min(0) + O_)/ 2) * 2 - 4; b = np.ceil((X.reshape(-1, 2).max(0) + O_) / 2) * 2 + 4; g = ras_window('gnd', int(a[0]), int(a[1]), int(b[0]), int(b[1]))
        v = np.stack([g[((b[1] - x[:, 1] - N0) / .5).astype(int), ((x[:, 0] + E0 - a[0]) / .5).astype(int)] for x in X]) - H0; zl = np.nanmin(np.where(np.isfinite(v), v, np.nan), 0); ok = np.isfinite(zl); zl = np.interp(np.arange(n), np.flatnonzero(ok), zl[ok]); zl = np.minimum(zl, zu - .05)
        d = dict(P=xy([t0, t1], [w, w]), s=float(abs(t1 - t0)), t=u * abs(t1 - t0), zu=zu, zl=zl, ph=0., water=False, nog=1)
        if top is not None: d['pt'] = zc(t) + top(t) - zu; d['ph'] = float(np.median(d['pt']))
        R.append(d)
    return R
O_ = np.array([E0, N0], float)

# ---- 立体（civil.sides から呼ぶ）--------------------------------------------------------------------------------------
LAMP = (48.0, 64.6, 78.6, 91.4, 105.4, 119.5, 133.5, 146.4, 160.4, 174.4, 188.5, 201.4, 215.3, 229.5, 243.6, 256.3, 270.4, 286.8); TOWER = (85., 140., 195., 250.); RED = ((256.8, 269.9), (272.7, 285.6))
def lampz(t, o): return float(zc(t)) + {48.0: (2.07, 2.24), 286.8: (2.05, 2.21)}.get(t, (1.74, 1.92))[int(o > 0)]            # 街灯の足もと
def _steps(a, b, m): n = max(1, int(math.ceil((b - a) / m - 1e-6))); return list(zip(np.linspace(a, b, n + 1)[:-1], np.linspace(a, b, n + 1)[1:]))

def solid(bx):
    """石の欄干・鉄の手すり・低い壁・街灯の台・エレベーター [(V (4,3), 横, 高さ, 種類)] と、落ちないための線"""
    import rivers as RV
    if not _BOX.buffer(3).intersects(sg.box(*bx)): return [], []
    s = RV.Kit.__new__(RV.Kit); s.q = dict(o=A_, d=D_, n=N_); s.bx, s.R, s.GD = bx, [], []; s.zd = zc; code, bars = RV.code, RV.bars; z_ = lambda t, d: float(zc(t)) + d
    COPE, PLIN, PANL, BLOC, LOW, KERB, TURQ, IRON, IRO2 = code(156, 148, 132), code(132, 123, 107), code(140, 132, 115), code(156, 148, 132), code(148, 140, 132), code(156, 156, 148), code(66, 158, 150), code(146, 166, 172), code(164, 182, 186)
    lin = lambda a, b, f: (float(zc(a) + f(a)), float(zc(b) + f(b)))
    def guard(t0, t1, w, m=5.):
        for a, b in _steps(t0, t1, m):
            p, q = xy(a, w), xy(b, w); c = (p + q) / 2
            if bx[0] <= c[0] < bx[2] and bx[1] <= c[1] < bx[3]: s.GD.append((*p, *q, z_((a + b) / 2, 0)))
    def balus(w, o, t0, t1, big, small, H, base):
        """石の欄干: 台（plinth）・笠石・大きな台・小さな柱と、その間の丸い柱（mats.js の 115）"""
        for a, b in _steps(t0, t1, 2.): z0, z1 = lin(a, b, H); s.box(a, b, w - .245, w + .245, (z0 - .18, z1 - .18), (z0, z1), COPE, 'wWzZ'); s.box(a, b, w - .225, w + .225, lin(a, b, base), (z0 - .73, z1 - .73), PLIN, 'wWZ'); v0, v1 = sorted((w + o * .225, w + o * .37)); s.box(a, b, v0, v1, lin(a, b, lambda t: -.16), lin(a, b, lambda t: .10), COPE, 'wWzZ')
        for t in big:
            zt = z_(t, H(t)); lo = z_(t, float(base(t))); s.box(t - .31, t + .31, w - .285, w + .285, lo, zt - .12, PLIN, 'tTwW'); s.box(t - .36, t + .36, w - .33, w + .33, zt - .12, zt + .05, COPE)
            for d in (-1, 1): s.quad((t - .20, w + d * .29, lo + .22), (t + .20, w + d * .29, lo + .22), (t + .20, w + d * .29, zt - .22), (t - .20, w + d * .29, zt - .22), (0, d, 0), PANL)
        for t in small: zt = z_(t, H(t)); s.box(t - .20, t + .20, w - .20, w + .20, zt - .75, zt - .16, PLIN, 'tTwW')
        E = sorted([(t0, t0)] + [(t - .31, t + .31) for t in big if t0 - .4 < t < t1 + .4] + [(t - .2, t + .2) for t in small] + [(t1, t1)])
        for (_, a), (b, _) in zip(E[:-1], E[1:]):
            if b - a < .16: continue
            n = max(1, round((b - a) / .28)); z0, z1 = lin(a, b, H); s.quad((a, w, z0 - .73), (b, w, z1 - .73), (b, w, z1 - .18), (a, w, z0 - .18), (0, o, 0), 115, [0., n * .28], [0., .55])
    def curve(P, H, o):
        """たもとの、外へ曲がるれんがの壁と笠石"""
        P = np.float64(P); d = np.gradient(P, axis=0); d /= np.hypot(*d.T)[:, None]; m = np.c_[-d[:, 1], d[:, 0]]; k = np.r_[0, np.cumsum(np.hypot(*np.diff(P, axis=0).T))]
        for i in range(len(P) - 1):
            z0, z1 = z_(P[i, 0], H(P[i, 0])), z_(P[i + 1, 0], H(P[i + 1, 0]))
            for e in (-1, 1):
                N = (*(m[i] + m[i + 1]) * e / 2, 0); a, b = P[i] + m[i] * e * .20, P[i + 1] + m[i + 1] * e * .20; c, g = P[i] + m[i] * e * .26, P[i + 1] + m[i + 1] * e * .26; s.quad((*a, z0 - 1.6), (*b, z1 - 1.6), (*b, z1 - .26), (*a, z0 - .26), N, code(148, 99, 82), [k[i], k[i + 1]], [0., 1.34]); s.quad((*c, z0 - .26), (*g, z1 - .26), (*g, z1), (*c, z0), N, COPE, [k[i], k[i + 1]])
            s.quad((*(P[i] - m[i] * .26), z0), (*(P[i + 1] - m[i + 1] * .26), z1), (*(P[i + 1] + m[i + 1] * .26), z1), (*(P[i] + m[i] * .26), z0), (0, 0, 1), COPE)
            p, q = xy(*P[i]), xy(*P[i + 1]); c = (p + q) / 2
            if bx[0] <= c[0] < bx[2] and bx[1] <= c[1] < bx[3]: s.GD.append((*p, *q, z0 - H(P[i, 0])))
        for j, (dt, dw, h) in enumerate(((0., .34, .06), (.02, .93, -.02))):                                              # 端の 2 つの台
            t, w = P[-1] + [dt, o * dw]; zt = z_(t, H(t)) + h; s.box(t - .30, t + .30, w - .30, w + .30, zt - 1.7, zt - .16, PLIN, 'tTwW'); s.box(t - .37, t + .37, w - .35, w + .35, zt - .16, zt, COPE); s.box(t - .28, t + .28, w - .26, w + .26, zt, zt + .07, COPE, 'tTwWZ')
    # 西の高架の欄干
    k = lambda a, d, i, j: [a + d * n for n in range(i, j)]; vb = lambda t: 0 * np.asarray(t, float) + .02
    balus(-6.321, -1, -13.35, 37.6, k(2.15, 8.42, -1, 5), [t for t in k(2.15 + 4.21, 8.42, -2, 4)], HS, vb); s.box(-14.6, -13.3, -6.72, -5.92, z_(-14, -.2), z_(-14, 1.30), PLIN, 'tTwW'); s.box(-14.68, -13.22, -6.80, -5.84, z_(-14, 1.30), z_(-14, 1.46), COPE)
    balus(6.555, 1, -13.6, 47.2, k(3.12, 8.36, -2, 6), k(3.12 + 4.18, 8.36, -2, 5), HN, vb)
    # 東のたもとの欄干と、曲がった端
    eb = lambda t: np.interp(t, [287, 290, 295, 300, 306], [.55, .5, .4, .25, .05]); balus(-6.42, -1, 288., 306.6, [296.6, 304.9], [292.3, 300.8], ES, eb); balus(6.60, 1, 288., 308.1, [296.6, 304.9], [292.3, 300.8], EN, eb)
    curve([(306.6, -6.42), (307.2, -6.55), (307.7, -6.92), (308.0, -7.4), (308.15, -8.0)], ES, -1); curve([(308.1, 6.60), (308.9, 6.86), (309.5, 7.34), (310.0, 8.0), (310.25, 8.75)], EN, 1)
    # 歩道の縁石・低い壁（橋の床の所）
    for a, b in _steps(D0, 287.4, 2.):
        for f, g, o in ((wse, se, 1), (wnw, nw, -1)):
            p, q = float(f(a)), float(f(b)); v = .03 if (a + b) / 2 < (31 if o > 0 else 37) else .10; hi = [float(zc(t) + g(t, u - o * .1)) for t, u in ((a, p), (b, q))]; lo = [float(zc(t) + road(t, u)) for t, u in ((a, p), (b, q))]
            s.quad((a, p, lo[0] - .03), (b, q, lo[1] - .03), (b, q - o * v, hi[1] + .03), (a, p - o * v, hi[0] + .03), (0, o, 0), KERB if v < .05 else LOW, [a, b]); s.quad((a, p - o * v, hi[0] + .03), (b, q - o * v, hi[1] + .03), (b, q - o * (v + .14), hi[1] + .025), (a, p - o * (v + .14), hi[0] + .025), (0, 0, 1), KERB if v < .05 else LOW, [a, b])
    # 車道と歩道の間の手すり（118）
    for w, o, t0, t1, g in ((-4.56, 1, 30.5, 297.5, se), (4.74, -1, 42.5, 299.5, nw)):
        for a, b in _steps(t0, t1, 1.58): z0, z1 = [float(zc(t) + g(t, w)) for t in (a, b)]; s.quad((a, w, z0), (b, w, z1), (b, w, z1 + 1.02), (a, w, z0 + 1.02), (0, o, 0), 118, [0., 1.575], [0., 1.02]); s.box(a, b, w - .05, w + .05, (z0 + 1.015, z1 + 1.015), (z0 + 1.06, z1 + 1.06), TURQ, 'wWzZ')
        guard(t0, t1, w + o * .15)
    guard(37., 42.5, 4.5)
    # 橋の外がわの手すり（116 青緑・117 赤）と、街灯の台
    for w, o, g, h in ((-6.37, -1, se, 1.67), (6.58, 1, nw, 1.87)):
        E = sorted([(48.9, 48.9), (286.3, 286.3)] + [(t - .46, t + .46) for t in LAMP[1:-1]] + [(t - 1.1, t + 1.1) for t in TOWER])
        for (_, a), (b, _) in zip(E[:-1], E[1:]):
            n = max(1, round((b - a) / 1.65))
            for i in range(n):
                p, q = a + (b - a) * i / n, a + (b - a) * (i + 1) / n; m = (p + q) / 2; z0, z1 = lin(p, q, lambda t: h); red = o < 0 and any(u < m < v for u, v in RED); s.quad((p, w, z0 - .98), (q, w, z1 - .98), (q, w, z1 - .05), (p, w, z0 - .05), (0, o, 0), 117 if red else 116, [0., 1.65], [.93, 0.]); s.box(p, q, w - .06, w + .06, (z0 - .05, z1 - .05), (z0, z1), TURQ, 'wWzZ')
            for p, q in _steps(a, b, 4.): z0, z1 = lin(p, q, lambda t: h); s.box(p, q, w - .13, w + .13, (z0 - 1.10, z1 - 1.10), (z0 - .955, z1 - .955), KERB, 'wWZ')
        for t in LAMP[1:-1]: z = z_(t, h - 1.06); s.box(t - .52, t + .52, w - .31, w + .31, z, z + .16, IRO2, 'tTwWZ'); s.box(t - .44, t + .44, w - .24, w + .24, z + .16, z + .98, IRON, 'tTwW'); s.box(t - .53, t + .53, w - .32, w + .32, z + .98, z + 1.13, IRO2); [s.quad((t - .32, w + d * .245, z + .28), (t + .32, w + d * .245, z + .28), (t + .32, w + d * .245, z + .86), (t - .32, w + d * .245, z + .86), (0, d, 0), IRO2) for d in (-1, 1)]
        guard(48.9, 286.3, w - o * .16)
    for t0, t1, w0, w1, t, o in ((47.2, 48.9, 5.95, 7.05, 48., 1), (47.2, 48.9, -6.94, -5.80, 48., -1), (286.3, 288., 5.93, 7.11, 286.8, 1), (286.3, 288., -6.95, -5.83, 286.8, -1)):       # 両端の大きな石の台
        zt = z_(t, {48.: (2.07, 2.24), 286.8: (2.05, 2.21)}[t][o > 0]); s.box(t0 + .06, t1 - .06, w0 + .06, w1 - .06, zt - 3.2, zt - .24, BLOC, 'tTwW'); s.box(t0, t1, w0, w1, zt - .24, zt, BLOC)
    # 低いコンクリートの分離帯
    for a, b in _steps(-80., 15., 2.5): s.box(a + .02, b - .02, -.85, -.55, lin(a, b, lambda t: -.06), lin(a, b, lambda t: .11), code(188, 185, 176), 'tTwWZ')
    # 北西の古い壁の端の、渦巻きのあるれんがの柱
    s.box(-53.2, -52.3, 5.92, 6.5, z_(-52.7, -.1), z_(-52.7, 2.75), code(166, 104, 80), 'tTwWZ'); z = z_(-52, 0); [s.quad((-52.3, w, z + 1.2), (-51.5, w, z + 1.2), (-51.7, w, z + 1.6), (-52.3, w, z + 2.3), (0, d, 0), code(166, 104, 80)) for w, d in ((5.96, -1), (6.46, 1))]; s.quad((-51.7, 5.96, z + 1.6), (-51.7, 6.46, z + 1.6), (-52.3, 6.46, z + 2.3), (-52.3, 5.96, z + 2.3), (1, 0, .8), code(166, 104, 80)); s.quad((-51.5, 5.96, z + 1.2), (-51.5, 6.46, z + 1.2), (-51.7, 6.46, z + 1.6), (-51.7, 5.96, z + 1.6), (1, 0, .3), code(166, 104, 80))
    lift(s, code, bars, z_); guard(-13.6, 47.2, 6.3); guard(-14., 48.9, -6.05); guard(288., 306.6, -6.15); guard(288., 308.1, 6.35)
    # 南東の中庭の、茶色い鉄の門と柵
    for a, b in _steps(-57.5, -44., 2.25): z0, z1 = z_(a, .13), z_(b, .13); s.quad((a, -6.05, z0), (b, -6.05, z1), (b, -6.05, z1 + 2.1), (a, -6.05, z0 + 2.1), (0, 1, 0), bars(82, 62, 56), [a, b], [2.1, 0.])
    for t in (-57.45, -51.9, -50.4, -48.95, -44.05): s.box(t - .055, t + .055, -6.11, -5.99, z_(t, 0), z_(t, 2.5 if t == -50.4 else 2.35), code(74, 56, 52), 'tTwWZ')
    guard(-57.5, -44., -5.95)
    # 植えこみの低い杭の柵
    for t0, t1 in ((-93.3, -79.5), (-74.5, -51.5)):
        for a, b in _steps(t0, t1, 2.): z0, z1 = lin(a, b, lambda t: float(nw(t, 4.7))); s.quad((a, 4.75, z0), (b, 4.75, z1), (b, 4.75, z1 + .5), (a, 4.75, z0 + .5), (0, 1, 0), bars(104, 86, 66), [a, b], [.5, 0.])
    return s.R, s.GD

def lift(s, code, bars, z_):
    """西の岸へ下りるガラスのエレベーター・踊り場・階段・道しるべ"""
    FR, LV, SS, BR, ST, GL = code(140, 158, 160), code(138, 152, 158), code(150, 166, 164), code(164, 102, 78), code(178, 170, 154), 119; z0 = z_(39.5, 0); rail = bars(110, 114, 116); g0 = 4.6
    t0, t1, w0, w1 = 38.2, 40.9, -9.2, -6.42
    for t in (t0, t1 - .16):
        for w in (w0, w1 - .16): s.box(t, t + .16, w, w + .16, g0, z0 + 4.5, FR, 'tTwW')
    for z in (g0 + .1, 7.6, z0 + .02, z0 + 2.5): [s.box(t0, t1, w, w + .16, z, z + .16, FR) for w in (w0, w1 - .16)]; [s.box(t, t + .16, w0, w1, z, z + .16, FR) for t in (t0, t1 - .16)]
    s.box(t0 - .04, t1 + .04, w0 - .04, w1 + .04, z0 + 3.95, z0 + 4.5, LV); s.box(39., 40.2, -8.6, -7.5, z0 + 2.75, z0 + 3.55, code(104, 118, 124)); s.box(38.7, 39., -8.2, -7.6, z0 + 2.75, z0 + 3.3, code(40, 62, 96))
    for za, zb in ((g0 + .26, 7.6), (7.76, z0 + .02), (z0 + .18, z0 + 2.5), (z0 + 2.66, z0 + 3.95)):
        for w, o in ((w0 + .08, -1), (w1 - .08, 1)): s.quad((t0 + .16, w, za), (t1 - .16, w, za), (t1 - .16, w, zb), (t0 + .16, w, zb), (0, o, 0), GL)
        for t, o in ((t0 + .08, -1), (t1 - .08, 1)): s.quad((t, w0 + .16, za), (t, w1 - .16, za), (t, w1 - .16, zb), (t, w0 + .16, zb), (o, 0, 0), GL)
    s.box(38.75, 40.35, w1 - .14, w1 + .03, z0 + .1, z0 + 2.45, SS, 'tTWZ'); s.box(39.54, 39.56, w1 + .03, w1 + .035, z0 + .12, z0 + 2.2, code(90, 90, 88), 'W'); s.box(t0 + .3, t1 - .3, w0 + .3, w1 - .3, z0 - .02, z0 + .10, code(120, 122, 120), 'tTwWzZ')
    # 踊り場と階段（れんがの台の上）
    zl = z_(42.2, .36); s.box(40.95, 48.9, -8.9, -8.85, g0 - .5, 4.7, BR, 'w'); q = [(43.4, 0.), (49.0, -3.62)]; f = lambda t: zl + float(np.interp(t, *np.float64(q).T)); T = np.linspace(43.4, 49., 22)
    s.quad((40.95, -8.88, g0 - .5), (43.4, -8.88, g0 - .5), (43.4, -8.88, zl + .02), (40.95, -8.88, zl + .02), (0, -1, 0), BR); s.quad((43.4, -8.88, g0 - .5), (49., -8.88, g0 - .5), (49., -8.88, f(49.) + .02), (43.4, -8.88, zl + .02), (0, -1, 0), BR); s.quad((40.95, -8.88, g0 - .5), (40.95, -6.42, g0 - .5), (40.95, -6.42, zl), (40.95, -8.88, zl), (-1, 0, 0), BR)
    for a, b in zip(T[:-1], T[1:]): z = f(b) + .02; s.box(a, b + .02, -8.88, -6.44, z - .2, z, ST, 'TZ')
    for w in (-8.88, -6.56): s.quad((40.95 if w < -8 else 43.4, w, zl), (43.4 if w < -8 else 43.42, w, zl), (43.4 if w < -8 else 43.42, w, zl + 1.02), (40.95 if w < -8 else 43.4, w, zl + 1.02), (0, -1, 0), rail, None, [1.02, 0.]); s.quad((43.4, w, zl), (49., w, f(49.)), (49., w, f(49.) + 1.0), (43.4, w, zl + 1.02), (0, -1, 0), rail, [0., 5.6], [1.0, 0.])
    # 道しるべ
    z = z_(42.5, .5); s.box(42.455, 42.545, -5.945, -5.855, z, z + 3.0, code(34, 44, 44)); s.box(42.47, 42.53, -6.0, -5.80, z + 3.0, z + 3.32, code(30, 32, 34))
    for w, h, c in ((-6.92, 2.72, (30, 92, 62)), (-6.90, 2.49, (138, 38, 42)), (-6.90, 2.27, (134, 40, 44)), (-6.66, 2.05, (44, 56, 60))): s.box(42.485, 42.515, w, -5.95, z + h, z + h + .17, code(*c))

# ---- 小物（pack.py から呼ぶ）------------------------------------------------------------------------------------------
_BLUE = ((-77.3, 6.15), (-50.3, 6.12), (-23.2, 6.15), (-1.7, 6.12), (27.8, 6.15)); _BAR = (-80.3, -75.2, -70.3, -65.5, -61.2, -56.4, -51.5, -48., -42.8, -37.9, -34., -31.6, -28.9)
def apply(X, Y, J):
    """街灯・柵・車を、いまの姿に直す"""
    if not near(X - E0 - 4, Y - N0 - 4, X - E0 + 254, Y - N0 + 254): return J
    J = {k: list(v) if isinstance(v, list) else v for k, v in J.items()}; at = lambda x, y: tw(x - E0, y - N0); ins = lambda p: X <= p[0] + E0 < X + 250 and Y <= p[1] + N0 < Y + 250; up = lambda t, z: z - H0 > float(zc(t)) - 1.2
    def keep(k, i, bad): J[k] = [p for p in J.get(k, []) if not bad(*at(p[i], p[i + 1]), p)]
    ln = lambda t, w, p: 47 < t < 288 and p[6] == 14
    keep('lamp', 0, lambda t, w, p: -86 < t < 311 and abs(w) < 8.2 and not ln(t, w, p) and (up(t, p[2]) or abs(w) < 7.4)); keep('mast', 0, lambda t, w, p: -89 < t < 309 and -5.9 < w < 7 and p[3] > 5.); keep('car', 0, lambda t, w, p: -99 < t < 37 and 2. < w < 7 or -80 < t < 309 and -4.2 < w < 2.4)
    keep('post', 0, lambda t, w, p: -79.5 < t < 309 and abs(w) < 7.2 and up(t, p[2])); keep('barr', 0, lambda t, w, p: -82.5 < t < -25 and -5.5 < w < -3); keep('item', 1, lambda t, w, p: -12 < t < 309 and abs(w) < 7. and up(t, p[3]) and str(p[0]) in ('velo0', 'velo1', 'arceau', 'table', 'chair'))
    r = lambda v: round(float(v), 2); D = float(np.degrees(np.arctan2(D_[1], D_[0])))
    for i, p in enumerate(J['lamp']):                                                                                   # 橋の街灯: 台の高さと、うすい青の色
        t, w = at(p[0], p[1])
        if ln(t, w, p): p = list(p) + [0] * (9 - len(p)); p[2] = r(lampz(min(LAMP, key=lambda v: abs(v - t)), w) + H0); p[8] = 8; J['lamp'][i] = p
    for t, w in _BLUE:
        p = xy(t, w)
        if ins(p): J['lamp'].append([r(p[0] + E0), r(p[1] + N0), r(zc(t) + nw(t, 6.) + H0), 9.6, r(-N_[0] * 2.05), r(-N_[1] * 2.05), 0, 0, 9])
    for t, w in ((313.4, 4.9), (313.0, -6.0)):
        p = xy(t, w)
        if ins(p): J['lamp'].append([r(p[0] + E0), r(p[1] + N0), r(11.68 + H0), 5.3, 0., 0., 4, 0, 3])
    for t in _BAR:
        p = xy(t, -4.32)
        if ins(p): J['barr'].append([r(p[0] + E0), r(p[1] + N0), r(zc(t) + se(t, -4.4) + H0), round(D, 1), 1.5, 1.0])
    for t, w in ((14.6, 2.45), (21.5, 2.45), (21.6, -4.5)):                                                                # 横断歩道のわきの細い柱
        p = xy(t, w)
        if ins(p): J['post'].append([r(p[0] + E0), r(p[1] + N0), r(zc(t) + (nw(t, w) if w > 0 else se(t, w)) + H0), 1.0, .4])
    return J
def gone(r):
    """charts.load_cells から: この帯の中に、点群から自動で作った塀（欄干とだぶる物・門を低い壁とまちがえた物）は使わない"""
    if (r.get('attr') or {}).get('src') != 'fen': return False
    c = shapely.from_wkb(r['poly']).centroid; t, w = tw(c.x - E0, c.y - N0); return abs(w) < 7.4 and (-14.5 < t < 309 or -53 < t < -48 and w < -5)
def push(r):
    """charts.load_cells から: 高架の欄干の線に重なっている建物（ラ・グラーヴの門番小屋。地籍の線が 40 cm ほどずれている）の壁を、欄干の外へずらす"""
    if (r.get('attr') or {}).get('src') in ('fen', 'civ') or not r.get('meshes'): return r
    p = shapely.from_wkb(r['poly'])
    if not p.intersects(_PUSH): return r
    def mv(P):
        P = np.array(P, float); t, w = tw(P[:, 0], P[:, 1]); k = (t > -16) & (t < 52) & (np.abs(w) < 6.92) & (np.abs(w) > 4.5)
        if k.any(): P[k, :2] = xy(t[k], np.sign(w[k]) * 6.92)
        return P
    q = shapely.transform(p, lambda c: np.c_[mv(np.c_[c[:, 0] - E0, c[:, 1] - N0])[:, :2] + O_]); q = q if q.is_valid else q.buffer(0); return dict(r, meshes=[[[mv(g) for g in fc] for fc in m] for m in r['meshes']], poly=shapely.to_wkb(q))
_PUSH = sg.Polygon(xy([-14, 50, 50, -14], [-6.85, -6.85, 6.85, 6.85]) + O_).difference(sg.Polygon(xy([-14, 50, 50, -14], [-4.5, -4.5, 4.5, 4.5]) + O_))
def screen(x0, y0, x1, y1):
    """facades.Scene から: 写真のじゃまになる石の欄干（向こうの壁に、欄干の絵が写りこまないように）。[(n, 3, 3)]"""
    if not near(x0, y0, x1, y1): return []
    R = []
    for w, a, b, H in ((-6.321, -14.6, 37.6, HS), (6.555, -13.6, 47.2, HN), (-6.42, 288., 306.6, ES), (6.60, 288., 308.1, EN)):
        t = np.arange(a, b + 1.9, 2.).clip(a, b); P = xy(t, np.full(len(t), w)); lo, hi = np.c_[P, zc(t) - .1], np.c_[P, zc(t) + H(t)]; a_, b_, c_, d_ = lo[:-1], lo[1:], hi[1:], hi[:-1]; R += [np.stack([a_, b_, c_], 1), np.stack([a_, c_, d_], 1)]
    return R
