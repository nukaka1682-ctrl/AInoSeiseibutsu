"""名所の専用の形。写真は貼らず、測った寸法（窓・柱・帯の位置）から部品で組む。
capitole(G, sky) … 市庁舎（キャピトル）の広場側の正面。座標は広場の (u, v)（u = 市庁舎の方、v = 北）と、高さ z（海抜 − 130 m）
devant(c, WL) … その正面と重なる、ふつうの作り方の壁か（True なら作らない）"""
import math, os, json, base64, numpy as np, shapely, shapely.geometry as sg, mapbox_earcut as ec
W = os.environ['WORK']; A = math.radians(7.75); CA, SA = math.cos(A), math.sin(A); AX, PN, PS, END = -12.66, 32.2, -57.52, 41.05
uv = lambda x, y: ((x - 285) * CA + (y - 620) * SA, -(x - 285) * SA + (y - 620) * CA)
xy = lambda u, v: np.array([285 + u * CA - v * SA, 620 + u * SA + v * CA])
_g = [(PN, 47.74), (28.4, 47.74), (27.5, 48.25), (26.1, 49.0), (25.0, 49.72), (24.4, 50.15), (4.1, 50.15), (3.5, 49.95), (-.35, 50.1), (-1.0, 49.2), (-1.7, 48.65), (-2.38, 48.6), (-2.42, 47.72)]
_w = [(PN, 48.2), (28.4, 48.2), (27.4, 48.67), (26.1, 49.3), (25.0, 50.13), (24.2, 50.7), (4.1, 50.7), (3.4, 50.4), (-.45, 50.42), (-1.2, 49.5), (-1.6, 49.15), (-2.0, 49.02)]
def _plan(g): h = [(2 * PN - a, b) for a, b in g[1:] if a > 23.3] + g; return np.array(sorted(h + [(2 * AX - a, b) for a, b in h]))
PLAN, PLAN2 = _plan(_g), _plan(_w)                                            # 壁の平面の線: 1 階 / 2 階より上（少し奥）
at = lambda v, z=0: np.interp(v, *(PLAN2 if z >= 19.3 else PLAN).T)
PIER = [(END, 39.47), (36.97, 33.31), (31.09, 27.43), (24.93, 23.33), (20.77, 19.15), (16.58, 15.03), (12.41, 10.90), (8.21, 6.72), (4.04, 1.90), (-1.01, -5.32), (-8.07, -10.45), (-14.87, -17.22), (-19.97, -24.31), (-27.24, -29.38), (-32.20, -33.62), (-36.40, -37.87), (-40.60, -42.10), (-44.80, -46.28), (-48.97, -50.30), (-52.83, -56.22), (-58.80, -62.21), (-64.74, 2 * AX - END)]
W1 = [(39.0, 37.1), (33.32, 31.12), (27.30, 25.40), (23.23, 21.07), (19.03, 16.87), (14.85, 12.72), (10.67, 8.52), (6.50, 4.36), (1.47, -.73), (-5.63, -7.75), (-17.51, -19.67), (-24.66, -26.78), (-29.78, -31.90), (-42.42, -44.53), (-46.60, -48.72), (-50.80, -52.70), (-62.34, -64.24)]
D1 = [(-33.62, -36.40), (-37.87, -40.60), (-56.22, -58.80)]; MD = (-10.95, -14.36)
W2 = [(38.98, 37.15), (33.32, 31.07), (27.25, 25.42), (23.32, 21.10), (19.10, 16.88), (14.90, 12.70), (10.73, 8.53), (6.55, 4.37), (1.45, -.77), (-5.62, -7.78), (-17.55, -19.67), (-24.60, -26.78), (-29.77, -31.93), (-33.98, -36.18), (-38.23, -40.45), (-42.42, -44.62), (-46.62, -48.83), (-50.80, -52.68), (-56.55, -58.75), (-62.36, -64.24)]
PIL = [(40.64, 39.47), (36.80, 35.05), (34.77, 33.64), (30.62, 29.57), (29.27, 27.58), (24.93, 23.76), (20.57, 19.54), (16.37, 15.37), (12.19, 11.20), (8.02, 7.03), (3.75, 2.13), (-1.38, -2.72), (-22.60, -23.95), (-27.50, -29.17), (-32.50, -33.45), (-36.70, -37.68), (-40.93, -41.93), (-45.12, -46.13), (-49.30, -50.33), (-53.08, -54.76), (-55.10, -56.11), (-59.15, -60.27), (-60.56, -62.35), (-65.74, -64.74)]
COL = [-3.22, -4.47, -8.72, -10.12, -15.20, -16.60, -20.85, -22.10]
BRIQUE, PIERRE, GRIS, CORN, BLEU, FER, OR, MARBRE, ROUGE = ((170, 108, 86), (212, 202, 184), (150, 145, 136), (158, 152, 142), (104, 134, 154), (52, 66, 82), (196, 156, 70), (202, 146, 128), (112, 58, 50))

def devant(w):
    """壁の面 w が、専用に作る正面の場所にあるか"""
    b = w['vis'].bounds
    if not b: return False
    for t in np.linspace(b[0], b[2], 5):
        p = w['d'] * t + w['n'] * w['c']; u, v = uv(p[0], p[1])
        if not (2 * AX - END - .6 < v < END + .6 and 46.4 < u < 52.9): return False
    return b[3] > 14

def arc(a, b, zs, za, n=10): t = np.linspace(-1, 1, n + 1); return np.c_[a + (b - a) * (t + 1) / 2, zs + (za - zs) * np.sqrt(np.maximum(1 - t * t, 0))]
def porte(a, b, z0, zs, za): return sg.Polygon(np.r_[[(a, z0)], arc(a, b, zs, za), [(b, z0)]])
def tri(p):
    R = [np.array(r.coords)[:-1] for r in [p.exterior, *p.interiors]]; V = np.concatenate(R); I = ec.triangulate_float64(V, np.cumsum([len(r) for r in R]).astype(np.uint32)).reshape(-1, 3); a = V[I]; f = (a[:, 1, 0] - a[:, 0, 0]) * (a[:, 2, 1] - a[:, 0, 1]) - (a[:, 2, 0] - a[:, 0, 0]) * (a[:, 1, 1] - a[:, 0, 1]); I = I[f != 0]; f = f[f != 0]; I[f < 0] = I[f < 0][:, ::-1]; return V, I
polys = lambda g: [p for p in getattr(g, 'geoms', [g]) if p.geom_type == 'Polygon' and p.area > .004]

def capitole(G, sky, Face, M):
    # v の 2 点の間の面。壁の上の横の座標は「面のはじめからの長さ」ではなく、s = −v を使い、面ごとに置き直す
    def face(a, b, e=0., z=0):
        """v = a（大きい方）〜 b の間の面。戻り値: 面, (v → 面の横の座標)"""
        P, Q = xy(at(a, z) - e, a), xy(at(b, z) - e, b); d = (Q - P) / np.linalg.norm(Q - P); n = np.array([d[1], -d[0]]); t0, t1 = P @ d, Q @ d; return Face(d, n, P @ n, (t0 + t1) / 2), lambda v: t0 + (a - v) / (a - b) * (t1 - t0)
    lum = {}
    def al(f, t, z):
        k = (round(float(t)), round(float(z) / 2), round(f.d[0], 1)); lum[k] = lum.get(k) or float(np.mean(sky(f.p([t], z, .3), f.n))); return lum[k]
    def bt(a, b, z0, z1, o0, o1, m, c, loin=True, e=0., bot=True, top=True):                       # 箱（v の範囲で）
        f, s = face(a, b, e, z0); g = G(f.p([s((a + b) / 2)], z0, 0)[0]); x = al(f, s((a + b) / 2), (z0 + z1) / 2); f.box(g[0], s(a), z0, s(b), z1, o0, o1, M[m], c, bot, top, x)
        if loin: f.box(g[2], s(a), z0, s(b), z1, o0, o1, M[m], c, False, top, x)
    def qd(a, b, z0, z1, o, m, c, uvs=None, loin=True, k=1.):
        f, s = face(a, b, 0, z0); g = G(f.p([s((a + b) / 2)], z0, 0)[0]); x = al(f, s((a + b) / 2), (z0 + z1) / 2) * k; f.quad(g[0], s(a), z0, s(b), z1, o, M[m], c, uvs, x)
        if loin: f.quad(g[2], s(a), z0, s(b), z1, max(o, .03) if o < 0 else o, M[m], c, uvs, x)
    def pl(p, o, m, c, loin=True, seg=True):                                                       # 多角形 (v, z) を壁の面に。平面の折れ目で分ける
        x0, zz, x1, _ = p.bounds; C = np.unique(np.r_[x0, [v for v in (PLAN2 if zz >= 19.3 else PLAN)[:, 0] if x0 + .02 < v < x1 - .02], x1]) if seg else np.array([x0, x1])
        for b, a in zip(C[:-1], C[1:]):
            f, s = face(a, b, 0, zz); f.c += o
            for q in polys(p.intersection(sg.box(b, -99, a, 99))) if len(C) > 2 else polys(p):
                V, I = tri(q); V = np.c_[s(V[:, 0]), V[:, 1]]; I = I[:, ::-1] if np.sign((V[I[0, 1], 0] - V[I[0, 0], 0]) * (V[I[0, 2], 1] - V[I[0, 0], 1]) - (V[I[0, 2], 0] - V[I[0, 0], 0]) * (V[I[0, 1], 1] - V[I[0, 0], 1])) < 0 else I; g = G(f.p([V[:, 0].mean()], V[:, 1].mean(), 0)[0]); x = np.array([al(f, t, z) for t, z in V])
                g[0].mur(f, V, I, M[m], c, x); (g[2].mur(f, V, I, M[m], c, x) if loin else None)
    U = [[0, 0], [1, 0], [1, 1], [0, 1]]
    def trait(a, z0, b, z1, w, o0, o1, m, c, loin=False):                                          # ななめの棒（切妻の縁・文字・時計の針）。v, z の 2 点
        f, s = face(AX + 9, AX - 9, 0, z0) if abs(a - AX) < 12 else face(*((PN + 3.5, PN - 3.5) if a > 0 else (PS + 3.5, PS - 3.5)), 0, z0); p, q = np.array([s(a), z0]), np.array([s(b), z1]); d = (q - p) / max(np.linalg.norm(q - p), 1e-6); n = np.array([-d[1], d[0]])
        if n[1] < 0 or (abs(n[1]) < 1e-6 and n[0] < 0): n = -n
        R = [p - n * w / 2, q - n * w / 2, q + n * w / 2, p + n * w / 2]; R = R if (R[1] - R[0])[0] * (R[2] - R[0])[1] - (R[2] - R[0])[0] * (R[1] - R[0])[1] > 0 else R[::-1]; g = G(f.p([p[0]], z0, 0)[0]); x = al(f, p[0], z0); H = lambda i, o: f.p([R[i][0]], R[i][1], o)[0]
        for gg in (g[0], g[2]) if loin else (g[0],):
            gg.add([H(i, o1) for i in range(4)], f.n, np.array(R), M[m], c, [[0, 1, 2], [0, 2, 3]], x)
            for i in range(4) if o1 - o0 > .05 else ():
                j = (i + 1) % 4; e = R[j] - R[i]; k = f.d * e[1] + np.array([0, 0, -e[0]]); k = k / max(np.linalg.norm(k), 1e-9); gg.add([H(i, o0), H(j, o0), H(j, o1), H(i, o1)], k, [[0, 0], [np.linalg.norm(e), 0], [np.linalg.norm(e), o1 - o0], [0, o1 - o0]], M[m], c, [[0, 1, 2], [0, 2, 3]], x)
    lo, hi = 2 * AX - END, END; seg_ = lambda P: [(min(a, hi), max(b, lo)) for a, b in zip(np.r_[P[1:, 0], 99], P[:, 0]) if a > lo and b < hi and a - b > .02] + [(P[0, 0], lo)] * int(P[0, 0] > lo); segs, segs2 = seg_(PLAN), seg_(PLAN2)
    def joue(h, o):                                                           # 窓や扉の奥行き: 両わきと上
        b, z0, a, z1 = h.bounds; bt(a + .1, a, z0 - .1, z1, o, -.01, 'lisse', PIERRE, False); bt(b, b - .1, z0 - .1, z1, o, -.01, 'lisse', PIERRE, False); bt(a, b, z1, z1 + .1, o, -.01, 'lisse', PIERRE, False)
    # ---- 1 階
    o1 = [porte(b + .28, a - .28, 14.68, 17.33, 17.83) for a, b in W1]; od = [porte(b + .3, a - .3, 12.0, 16.9, 17.8) for a, b in D1]; om = porte(MD[1] + .35, MD[0] - .35, 12.0, 18.0, 18.45)
    wall = sg.box(lo, 11.4, hi, 18.78).difference(shapely.unary_union(o1 + od + [om])); pl(wall, 0, 'brique', BRIQUE)
    for h, o in [(h, -.34) for h in o1] + [(h, -.51) for h in od] + [(om, -.61)]: joue(h, o)
    for (a, b), h in zip(W1, o1):
        pl(porte(b, a, 14.4, 17.45, 18.1).difference(h), .07, 'lisse', PIERRE); qd(a - .2, b + .2, 14.6, 17.95, -.33, 'fen2', BLEU, U); bt((a + b) / 2 + .3, (a + b) / 2 - .3, 17.75, 18.6, 0, .2, 'lisse', PIERRE, False)
        for k in range(5): bt(a - .3 - (a - b - .6) * (k + .5) / 5 + .015, a - .3 - (a - b - .6) * (k + .5) / 5 - .015, 14.7, 17.7, -.16, -.13, 'metal', FER, False)
        for k in range(1, 7): bt(a - .28, b + .28, 14.7 + k * .43, 14.73 + k * .43, -.16, -.13, 'metal', FER, False)
    for (a, b), h in zip(D1, od): pl(porte(b, a, 12.0, 17.0, 18.1).difference(h), .07, 'lisse', PIERRE); qd(a - .2, b + .2, 11.6, 18.0, -.5, 'porte2', (66, 46, 38), U); bt((a + b) / 2 + .3, (a + b) / 2 - .3, 17.75, 18.6, 0, .2, 'lisse', PIERRE, False)
    pl(porte(MD[1] - .15, MD[0] + .15, 12.0, 18.2, 18.78).difference(om), .16, 'lisse', PIERRE); qd(MD[0] - .25, MD[1] + .25, 11.6, 18.6, -.6, 'porte2', (52, 40, 36), U)
    for a, b in PIER:
        for a, b in [(a, b)] if not any(b + .05 < v < a - .05 for v in PLAN[:, 0]) else [(x, y) for y, x in zip(*(lambda C: (C[:-1], C[1:]))(sorted({a, b, *[v for v in PLAN[:, 0] if b + .05 < v < a - .05]})))]:
            bt(a, b, 11.4, 13.85, 0, .16, 'granit', GRIS); bt(a, b, 13.85, 18.78, 0, .10, 'brique', BRIQUE, False, top=False)
            for z0, z1 in ((13.87, 14.6), (15.0, 15.38), (15.84, 16.2), (16.6, 16.96), (17.36, 17.73), (18.12, 18.5)): bt(a, b, z0, z1, 0, .14, 'lisse', PIERRE)
    for a, b in segs: bt(a, b, 11.4, 13.5, 0, .05, 'granit', GRIS, False); bt(a, b, 18.78, 19.05, 0, .2, 'lisse', CORN); bt(a, b, 19.05, 19.32, 0, .42, 'lisse', CORN)
    # ---- 2・3 階
    o2 = [porte(b + .3, a - .3, 19.3, 23.74, 24.05) for a, b in W2]; o3 = [porte(b + .29, a - .29, 25.62, 27.62, 27.93) for a, b in W2]; ow = porte(AX - 1.18, AX + 1.18, 20.0, 23.95, 25.12)
    pl(sg.box(lo, 19.3, hi, 30.0).difference(shapely.unary_union(o2 + o3 + [ow])), 0, 'brique', BRIQUE)
    for h in (*o2, *o3, ow): joue(h, -.35)
    for (a, b), h, k in zip(W2, o2, o3):
        c = (a + b) / 2; pl(porte(b, a, 19.3, 23.95, 24.42).difference(h), .07, 'lisse', PIERRE); pl(porte(b, a, 25.36, 28.02, 28.36).difference(k), .07, 'lisse', PIERRE); qd(a - .22, b + .22, 19.35, 24.2, -.33, 'fen2', BLEU, U); qd(a - .22, b + .22, 25.55, 28.05, -.33, 'fen2', BLEU, U)
        bt(c + .36, c - .36, 24.15, 24.95, 0, .2, 'lisse', PIERRE, False); bt(c + .2, c - .2, 28.0, 28.5, 0, .18, 'lisse', PIERRE, False)
        bt(a + .25, b - .25, 19.32, 19.42, 0, .5, 'lisse', CORN, False); qd(a + .22, b - .22, 19.42, 20.35, .46, 'fer2', FER, [[0, 0], [2.6, 0], [2.6, 1], [0, 1]]); bt(a + .25, b - .25, 20.33, 20.39, .42, .5, 'metal', FER, False); [bt(c + x + .17, c + x - .17, 19.68, 20.04, .47, .5, 'metal', OR, False) for x in (-.75, 0, .75)]
    pl(porte(AX - 1.55, AX + 1.55, 20.0, 23.95, 25.55).difference(ow), .1, 'lisse', PIERRE); qd(AX + 1.4, AX - 1.4, 19.9, 25.3, -.34, 'fen2', BLEU, U); bt(AX + .4, AX - .4, 25.3, 26.1, 0, .25, 'lisse', PIERRE, False); bt(AX + 1.95, AX - 1.95, 19.3, 19.5, 0, .75, 'lisse', PIERRE); qd(AX + 1.95, AX - 1.95, 19.5, 20.5, .72, 'fer2', FER, [[0, 0], [3.9, 0], [3.9, 1], [0, 1]])
    for a, b in PIL:
        bt(a + .12, b - .12, 19.32, 20.45, 0, .34, 'lisse', PIERRE, top=True); bt(a + .05, b - .05, 20.45, 20.75, 0, .32, 'lisse', PIERRE, False); bt(a, b, 20.75, 27.7, 0, .22, 'pierre', PIERRE); bt(a + .04, b - .04, 27.7, 28.2, 0, .3, 'lisse', PIERRE, False)
        for x in (a + .02, b + .32): bt(x + .05, x - .35, 28.12, 28.42, 0, .42, 'lisse', PIERRE, False)
        bt(a + .14, b - .14, 28.42, 28.57, 0, .44, 'lisse', PIERRE)
    for a, b in ((-2.5, -5.2), (-8.0, -10.85), (-14.5, -17.35), (-20.1, -22.85)): bt(a, b, 19.32, 20.5, 0, 1.3, 'lisse', PIERRE); bt(a - .9, b + .9, 20.5, 28.5, 0, .12, 'pierre', (186, 178, 164))
    f, s = face(AX + 9, AX - 9, 0, 24)
    for v in COL:                                                             # 桃色の大理石の丸い柱
        c = f.p([s(v)], 0, .72)[0]; g = G(c); x = al(f, s(v), 24); n = 14; an = np.arange(n + 1) * 2 * math.pi / n; cs = np.c_[np.cos(an), np.sin(an)]
        for r0, z0, r1, z1, m, k in ((.66, 20.5, .66, 20.62, 'lisse', PIERRE), (.64, 20.62, .54, 20.9, 'lisse', PIERRE), (.52, 20.9, .52, 23.4, 'lisse', MARBRE), (.52, 23.4, .45, 27.62, 'lisse', MARBRE), (.47, 27.62, .6, 28.2, 'lisse', PIERRE)):
            P = np.r_[np.c_[c[0] + cs[:, 0] * r0, c[1] + cs[:, 1] * r0, np.full(n + 1, z0)], np.c_[c[0] + cs[:, 0] * r1, c[1] + cs[:, 1] * r1, np.full(n + 1, z1)]]; N = np.c_[np.r_[cs, cs], np.zeros(2 * n + 2)]; i = np.arange(n); I = np.r_[np.c_[i, i + 1, i + n + 2], np.c_[i, i + n + 2, i + n + 1]]; vr = .88 + .12 * np.sin(an * 2 + v); [q.add(P, N, np.c_[np.r_[an, an] * r0, P[:, 2]], M[m], k, I, x * np.r_[vr, vr]) for q in (g[0], g[2])]
        bt(v + .66, v - .66, 28.14, 28.42, .1, 1.36, 'lisse', PIERRE, False); bt(v + .6, v - .6, 28.42, 28.57, .1, 1.3, 'lisse', PIERRE)
        for q in (-.52, .52): bt(v + q + .16, v + q - .16, 27.98, 28.3, .2, 1.42, 'lisse', PIERRE, False)
    # ---- 上の帯と軒。まん中は柱の上へ張り出す
    mid = (AX + 10.6, AX - 10.6); ss = [(a, b) for a, b in segs2 if b >= mid[0] - .3 or a <= mid[1] + .3]
    def corniche(a, b, e):
        bt(a, b, 28.55, 29.1, 0, e + .14, 'lisse', PIERRE); bt(a, b, 29.1, 29.82, 0, e + .04, 'lisse' if e > .5 else 'brique', ROUGE if e > .5 else BRIQUE); bt(a, b, 29.82, 30.12, 0, e + .24, 'lisse', (176, 158, 124)); bt(a, b, 30.12, 30.5, 0, e + .85, 'lisse', CORN); bt(a, b, 30.5, 30.86, 0, e + .62, 'zinc', (150, 150, 148))
        n = max(1, int((a - b) / .5)); [bt(a - (i + .25) * (a - b) / n, a - (i + .75) * (a - b) / n, 29.9, 30.1, e + .2, e + .42, 'lisse', (196, 176, 138), False) for i in range(n)]
    for a, b in ss: corniche(a, b, 0)
    corniche(*mid, 1.25)
    L = dict(C=[(1, .85, .6, 1, .2, 1, 0, .7, 0, .3, .2, 0, .6, 0, 1, .15)], A=[(0, 0, .5, 1, 1, 0), (.2, .35, .8, .35)], P=[(0, 0, 0, 1, .7, 1, .9, .78, .7, .5, 0, .5)], I=[(0, 0, 0, 1)], T=[(0, 1, 1, 1), (.5, 1, .5, 0)], O=[(.25, 0, 0, .3, 0, .7, .25, 1, .75, 1, 1, .7, 1, .3, .75, 0, .25, 0)], L=[(0, 1, 0, 0, .8, 0)], U=[(0, 1, 0, .25, .25, 0, .7, 0, .95, .25, .95, 1)], M=[(0, 0, .1, 1, .5, .2, .9, 1, 1, 0)])
    x = AX + 3.75
    for ch in 'CAPITOLIUM':
        w = .07 if ch == 'I' else .46
        for q in L[ch]: [trait(x - q[i] * w, 29.22 + q[i + 1] * .46, x - q[i + 2] * w, 29.22 + q[i + 3] * .46, .07, 1.29, 1.33, 'metal', OR) for i in range(0, len(q) - 2, 2)]
        x -= w + .36
    # ---- まん中の切妻
    zb, za, hw = 30.86, 35.2, 10.9; T = sg.Polygon([(AX - hw + .6, zb), (AX + hw - .6, zb), (AX, za - .35)]); pl(T, 1.25, 'brique', BRIQUE, seg=False)
    for k in (-1, 1): trait(AX + k * (hw + .55), zb + .05, AX, za + .05, .5, 0, 2.1, 'lisse', CORN, True); trait(AX + k * (hw - .2), zb - .05, AX, za - .42, .26, 1.0, 1.55, 'lisse', (176, 158, 124), True); trait(AX + k * (hw + .6), zb + .32, AX, za + .36, .1, 0, 2.15, 'zinc', (150, 150, 148), True)
    an = np.linspace(0, 2 * math.pi, 25)[:-1]; ro = lambda r, z, k=1.: sg.Polygon(np.c_[AX + np.cos(an) * r, z + np.sin(an) * r * k]); rel = sg.Polygon([(AX - 4.9, 31.0), (AX + 4.9, 31.0), (AX + 4.9, 31.4), (AX + 3.6, 31.6), (AX + 3.2, 32.6), (AX + 1.5, 33.0), (AX, 33.6), (AX - 1.5, 33.0), (AX - 3.2, 32.6), (AX - 3.6, 31.6), (AX - 4.9, 31.4)])
    pl(rel, 1.34, 'lisse', (196, 184, 164), seg=False); pl(ro(1.05, 32.25), 1.46, 'lisse', PIERRE, seg=False); pl(ro(.8, 32.25), 1.48, 'lisse', (176, 164, 146), False, False)
    # ---- 時計
    pl(ro(1.13, 27.35), .1, 'lisse', (168, 164, 156), seg=False); pl(ro(.98, 27.35), .12, 'lisse', (240, 240, 234), seg=False); pl(ro(.5, 27.35), .125, 'lisse', (226, 224, 214), False, False)
    for i in range(12): c, q = math.cos(i * math.pi / 6), math.sin(i * math.pi / 6); trait(AX + c * .62, 27.35 + q * .62, AX + c * .9, 27.35 + q * .9, .07, .1, .14, 'metal', (40, 44, 60))
    trait(AX, 27.35, AX + .5, 27.55, .09, .1, .16, 'metal', (30, 32, 40)); trait(AX, 27.35, AX + .62, 27.05, .06, .1, .16, 'metal', (30, 32, 40))
    # ---- 両はしの弓形の切妻と、手すり壁
    for c in (PN, PS):
        w = 5.3; A_ = arc(c - w, c + w, 30.86, 33.0, 12); pl(sg.Polygon(np.r_[A_, [(c + w, 30.8), (c - w, 30.8)]]).buffer(0), .1, 'brique', BRIQUE, seg=False); pl(sg.box(c - 1.3, 31.2, c + 1.3, 32.2), .2, 'lisse', PIERRE, False, False)
        for p, q in zip(A_[:-1], A_[1:]): trait(p[0], p[1] + .1, q[0], q[1] + .1, .5, -.5, .95, 'lisse', CORN, True)
    post = sorted([(a + b) / 2 for a, b in PIL if AX + 11 < (a + b) / 2 < PN - 5 or PS + 5 < (a + b) / 2 < AX - 11])
    for a, b in ss:
        if b > PN - 5.4 and a < PN + 5.4 or b > PS - 5.4 and a < PS + 5.4: continue
        bt(a, b, 30.8, 31.15, -.5, .05, 'lisse', PIERRE); bt(a, b, 32.42, 32.64, -.55, .1, 'lisse', PIERRE)
        if 3.2 < b and a < 23.5 or -28.9 > a and b > -49: n = int((a - b) / .42); [bt(a - (i + .2) * (a - b) / n, a - (i + .7) * (a - b) / n, 31.15, 32.42, -.38, -.12, 'lisse', PIERRE, False, bot=False, top=False) for i in range(n) if all(abs(a - (i + .45) * (a - b) / n - p) > .62 for p in post)]; qd(a, b, 31.15, 32.42, -.45, 'lisse', (120, 116, 108), None, True)
        else: bt(a, b, 31.15, 32.42, -.45, 0, 'lisse', PIERRE)
    for p in post: bt(p + .55, p - .55, 30.8, 32.7, -.55, .12, 'lisse', PIERRE)
    statues(G, M)

def statues(G, M):
    """屋根の上の像: 前の版で測った形を、0.26 m の升にまとめて軽くした物"""
    J = json.load(open(W + '/out/game/v2/capi.json')); D = lambda k, t: np.frombuffer(base64.b64decode(J[k]), t); P = D('p', '<i2').reshape(-1, 3) / J['u']; I = D('i', '<u4').reshape(-1, 3)
    u, v, z = 49 + P[:, 0], AX + P[:, 1], J['o'][2] + P[:, 2]; X = np.c_[285 + u * CA - v * SA, 620 + u * SA + v * CA, z]
    r = np.abs(v - AX); haut = np.where(r < 11.6, np.maximum(35.65 - r * .3985, 32.72), np.where(np.minimum(abs(v - PN), abs(v - PS)) < 5.6, 30.9 + 2.5 * np.sqrt(np.maximum(0, 1 - (np.minimum(abs(v - PN), abs(v - PS)) / 5.6) ** 2)), 32.72)); ok = (z > haut)[I].all(1); T = X[I[ok]]
    k = np.round(T.reshape(-1, 3) / .26).astype(int); K, inv = np.unique(k, axis=0, return_inverse=True); inv = inv.ravel(); C = np.stack([np.bincount(inv, T.reshape(-1, 3)[:, a]) / np.bincount(inv) for a in range(3)], 1); I = inv.reshape(-1, 3); I = I[(I[:, 0] != I[:, 1]) & (I[:, 1] != I[:, 2]) & (I[:, 0] != I[:, 2])]; _, j = np.unique(np.sort(I, 1), axis=0, return_index=True); I = I[j]
    n = np.cross(C[I[:, 1]] - C[I[:, 0]], C[I[:, 2]] - C[I[:, 0]]); q = n @ [CA, SA, 0] > 0; I[q] = I[q][:, ::-1]; n[q] *= -1; N = np.zeros_like(C); [np.add.at(N, I[:, a], n) for a in range(3)]; N /= np.maximum(np.linalg.norm(N, axis=1, keepdims=True), 1e-9); m = C[I].mean(1); tl = np.floor(m[:, :2] / 125).astype(int)
    for t in np.unique(tl, axis=0):
        q = I[(tl == t).all(1)]; w, iv = np.unique(q, return_inverse=True); g = G(np.r_[(t + .5) * 125, 20]); iv = iv.reshape(-1, 3); x = .62 + .38 * np.clip(-(N[w] @ [CA, SA, 0]) + .35 * N[w, 2] + .2, 0, 1)
        for k in (0, 2): g[k].add(C[w], N[w], C[w, :2], M['lisse'], (200, 190, 172), iv, x); g[k].add(C[w], -N[w], C[w, :2], M['lisse'], (200, 190, 172), iv[:, ::-1], .7)
    return len(I)

def place(t, g, M):
    """広場の石の格子と十字: 地面の種類の図（0.25 m、行 0 = 北）に描き足す"""
    import capitole as C
    n = g.shape[0]; x, y = np.meshgrid((np.arange(n) + .5) * .25 + t[0] * 125, t[1] * 125 + 125 - (np.arange(n) + .5) * .25); u, v = C.uv(x, y); w = (u > -42.9) & (u < 46.5) & (v > -62.9) & (v < 38.1)
    if not w.any(): return g
    c = C.pattern(u, v, .13).mean(-1); g = g.copy(); g[w & (c >= 105)] = M['dalle']; g[w & (c < 105) & (c >= 74)] = M['pavage']; g[w & (c < 74)] = M['route']; return g

def fleche(o, cin):
    """開口の上の弓形の高さ（0 = 四角）。れんがの浅い弓形"""
    w, h = o[3] - o[1], o[4] - o[2]
    if cin == 3: return w / 2 if h > w * .8 else 0                                # 教会の丸いアーチ
    return w * .13 if cin and o[0] == 'w' and w < 2.6 and h > 1. else 0
def arcade(w):
    """広場の西側の、1 階がアーチの柱廊になった建物の正面か（専用に作るので、ふつうの壁は作らない）"""
    b = w['vis'].bounds
    if not b: return False
    for t in np.linspace(b[0], b[2], 5):
        p = w['d'] * t + w['n'] * w['c']; u, v = uv(p[0], p[1])
        if not (-43.4 < u < -41.6 and -65.2 < v < 40.6): return False
    return w['n'][0] > .5

FOSSE = lambda u, v: (u > -48) & (u < -33) & (v > -52) & (v < 24)                # 測定に、本当には無いくぼみがある所（広場の西のふち）
def comble(T, t):
    """広場の西のふちのくぼみをうめる（地面の三角形。高さの格子は sol_h が合わせる）"""
    import fmt, base64
    if t not in ((1, 4), (1, 5), (2, 4), (2, 5)): return
    P = fmt.undelta(T['t']['p'], 3); u, v = uv(P[:, 0] / 100. + t[0] * 125, P[:, 1] / 100. + t[1] * 125); P = np.where((FOSSE(u, v) & (P[:, 2] > -150))[:, None], np.maximum(P, [-10 ** 6, -10 ** 6, 1304]), P); T['t']['p'] = fmt.enc(np.diff(P, axis=0, prepend=P[:1] * 0))

def sol(p):
    """地面の高さ"""
    import fmt
    t = (int(p[0] // 125), int(p[1] // 125)); T = sol.T.get(t) or sol.T.setdefault(t, fmt.tile(W + '/out/game/v2', *t)); h = T['h']; n = h['n']; H = fmt.undelta(h['d'], 1).reshape(n, n) / 100.; k = 125 / (n - 1); u, v = uv(*p); z = float(H[int(round((p[1] - t[1] * 125) / k)), int(round((p[0] - t[0] * 125) / k))]); return max(z, 13.04) if FOSSE(u, v) else z
sol.T = {}

def ouest(G, sky, Face, M, B0=(-64.55, 40.05), N=30):
    """広場の西側の長い正面: れんがのアーチの柱廊と、同じ窓がならぶ 2 階・3 階（1 枚の正面写真から測った寸法）"""
    P, Q = xy(-42.25, B0[0]), xy(-42.95, B0[1]); L = float(np.linalg.norm(Q - P)); d = (Q - P) / L; n = np.array([d[1], -d[0]]); st = L / N; br, br2, pi, ve = (170, 116, 94), (150, 98, 78), (206, 194, 172), (198, 204, 206); U = [[0, 0], [1, 0], [1, 1], [0, 1]]; PR = 4.2
    zs = [np.median([sol(P + d * (i + .5) * st + n * o) for o in (.6, 1.5, 2.5, 3.5)]) for i in range(N)]; zs = np.array([np.median(zs[max(0, i - 2):i + 3]) for i in range(N)]); ze = np.interp(np.arange(N + 1) - .5, np.arange(N), zs)
    for i in range(N):
        t0 = float(P @ d) + i * st; c, t1 = t0 + st / 2, t0 + st; f = Face(d, n, P @ n, c); m = f.p([c], 20, 0)[0]; gn, gf, gl = G(m); zg = float(zs[i]); a = [float(np.mean(sky(f.p([c], z, .3), n))) for z in (15, 18, 22, 26, 29)]
        bx = lambda x0, x1, z0, z1, o0, o1, k, col, q=2, loin=False, **K: [f.box(g, x0, z0, x1, z1, o0, o1, M[k], col, a=a[q], **K) for g in ((gn, gl) if loin else (gn,))]
        ar = porte(c - 1.32, c + 1.32, zg - .5, 17.35, 18.7); w1, w2 = sg.box(c - .62, 20.68, c + .62, 23.35), sg.box(c - .62, 25.12, c + .62, 27.35)
        for g, H in ((gn, (ar, w1, w2)), (gl, (ar,))):
            for p in polys(sg.box(t0, zg - .5, t1, 29.9).difference(shapely.unary_union(H))): V, I = tri(p); g.mur(f, V, I, M['brique'], br, np.array([float(np.interp(z, (15, 18, 22, 26, 29), a)) for z in V[:, 1]]))
        # アーチの厚み・柱・天井・奥の店
        A_ = arc(c - 1.32, c + 1.32, 17.35, 18.7, 10); fo = f.c
        for p, q in zip(A_[:-1], A_[1:]):
            e = (q - p) / np.linalg.norm(q - p); k = d * e[1]; N3 = np.array([k[0], k[1], -e[0]]); gn.add([f.p([p[0]], p[1], 0)[0], f.p([p[0]], p[1], -.75)[0], f.p([q[0]], q[1], -.75)[0], f.p([q[0]], q[1], 0)[0]], N3, [[0, 0], [.75, 0], [.75, .4], [0, .4]], M['brique'], br, [[0, 1, 2], [0, 2, 3]], a[1] * .7)
        for r0, r1, o in ((1.32, 1.58, .05), (1.58, 1.68, .1)):                     # アーチのふち
            f.c = fo + o
            for p in polys(porte(c - r1, c + r1, 17.35, 17.35, 17.35 + r1 * 1.023).difference(porte(c - r0, c + r0, 17, 17.35, 17.35 + r0 * 1.023)).intersection(sg.box(t0, 0, t1, 99))): V, I = tri(p); gn.mur(f, V, I, M['brique'], br2 if o > .06 else br, np.full(len(V), a[1]))
            f.c = fo
        for x0, x1 in ((t0, c - 1.32), (c + 1.32, t1)):
            bx(x0, x1, zg - .5, zg + .7, -.75, .07, 'pierre', pi, 0, True); bx(x0, x1, zg + .7, 16.95, -.75, .03, 'brique', br, 0); bx(x0, x1, 16.95, 17.35, -.8, .1, 'lisse', pi, 1, True)
        k = [float(np.mean(a[:2])) * x for x in (.62, .5, .42)]; f.quad(gn, t0, zg, t1, 18.9, -PR, M['enduit'], (196, 170, 140), None, k[1]); f.quad(gl, t0, zg, t1, 18.9, -PR, M['enduit'], (170, 146, 120), None, k[2])
        sc = [(40, 44, 48), (34, 52, 72), (70, 34, 32), (38, 62, 52), (92, 84, 74), (24, 24, 26)][i * 7 % 6]; f.quad(gn, c - 1.35, zg + .03, c + 1.35, zg + 2.9, -PR + .06, M['vitrine'], sc, [[i * .5, 0], [i * .5 + 1, 0], [i * .5 + 1, 1], [i * .5, 1]], 1.); li = (i * 5 % 8) / 8; f.box(gn, c - 1.4, zg + 2.9, c + 1.4, zg + 3.5, -PR, -PR + .14, M['enseigne'], sc, a=.9, uvf=[[.15, li], [.85, li], [.85, li + .125], [.15, li + .125]])
        gn.add(f.p([t0, t1, t1, t0], [18.9] * 4, [0, 0, -PR, -PR]), (0, 0, -1), [[0, 0], [st, 0], [st, PR], [0, PR]], M['enduit'], (190, 176, 156), [[0, 2, 1], [0, 3, 2]], k[1]); gn.add(f.p([t0, t1, t1, t0], np.array([ze[i], ze[i + 1], ze[i + 1], ze[i]]) + .03, [.0, .0, -PR, -PR]), (0, 0, 1), f.p([t0, t1, t1, t0], [0] * 4, [0, 0, -PR, -PR])[:, :2], M['dalle'], (170, 160, 148), [[0, 1, 2], [0, 2, 3]], k[0])
        # 2 階: 手すり子つきの窓とひさし、3 階: ふちつきの窓
        for z0, z1, q in ((20.68, 23.35, 2), (25.12, 27.35, 3)):
            gn.cmd(f, 2 | 4, c - .62, z0, c + .62, z1, -.24, 0, M['brique'], br2, a[q]); f.quad(gn, c - .62, z0, c + .62, z1, -.24, M['fen2'], ve, U, a[q]); f.quad(gl, c - .62, z0, c + .62, z1, .03, M['fen2'], ve, U, a[q])
            for x0, x1 in ((c - .88, c - .7), (c + .7, c + .88)): bx(x0, x1, z0, z1 + .08, 0, .07, 'brique', br2, q, top=False, bot=False)
            bx(c - .88, c + .88, z1 + .08, z1 + .28, 0, .08, 'brique', br2, q)
        bx(c - .76, c + .76, 25.0, 25.12, 0, .16, 'lisse', pi, 3); bx(c - 1.2, c + 1.2, 24.08, 24.22, 0, .22, 'brique', br2, 2); bx(c - 1.28, c + 1.28, 24.22, 24.4, 0, .36, 'lisse', br2, 2, True)
        for x in (c - 1.02, c + 1.02): bx(x - .09, x + .09, 23.35, 24.08, 0, .2, 'lisse', br2, 2)
        bx(c - .8, c + .8, 19.88, 20.0, 0, .22, 'lisse', pi, 2); bx(c - .8, c + .8, 20.56, 20.68, 0, .24, 'lisse', pi, 2, True)
        for q in range(7): x = c - .66 + q * .22; bx(x - .055, x + .055, 20.0, 20.56, .06, .18, 'lisse', pi, 2, top=False, bot=False)
        # 帯と軒
        for z0, z1, o, co in ((19.38, 19.52, .1, br2), (19.52, 19.66, .2, pi), (20.58, 20.66, .04, br2), (24.92, 25.02, .08, br2), (28.0, 28.12, .07, br2), (28.4, 28.55, .1, br2), (29.3, 29.5, .18, br2), (29.5, 29.68, .34, pi), (29.68, 29.9, .5, pi)):
            for x0, x1 in ((t0, t1),) if z0 > 20.7 or z0 < 20 else ((t0, c - .82), (c + .82, t1)): bx(x0, x1, z0, z1, 0, o, 'lisse' if co is pi or o > .1 else 'brique', co, 2 if z0 < 24 else 4, z0 > 29.6 or 19.5 < z0 < 19.6)
        bx(t0, t1, 29.9, 30.12, -.35, .1, 'lisse', pi, 4, True); bx(t0, t1, 30.72, 30.9, -.35, .08, 'lisse', pi, 4, True); bx(t0 - .3, t0 + .3, 30.12, 31.0, -.38, .1, 'lisse', pi, 4, True)          # 屋根のふちの手すり
        for q in range(8): x = t0 + .5 + q * (st - 1.) / 7; bx(x - .07, x + .07, 30.12, 30.72, -.25, -.1, 'lisse', pi, 4, top=False, bot=False)
        if i % 3 == 0: bx(t0 - .05, t0 + .05, zg, 29.4, .03, .13, 'zinc', (120, 116, 110), 2)

mitre = lambda x, z, r, z0, k=1.3: sg.Polygon([(x - r, z0), (x + r, z0), (x + r, z), (x, z + r * k), (x - r, z)])
losange = lambda x, z, r, k=1.2: sg.Polygon([(x - r, z), (x, z - r * k), (x + r, z), (x, z + r * k)])
CLOCHER = dict(sernin1=(4.47, 1, 1.), sernin2=(4.47, 1, 1.), sernin3=(3.89, 2, 1.), sernin4=(3.89, 2, .74), jacobins=(3.2, 2, 1.), augustins=(3.4, 2, .62), nicolas=(3.9, 2, .95))      # 基準の幅、1 円いアーチ / 2 山形のアーチ、窓の段の割合

def clochers(G, sky, Face, M, X, Y):
    """八角の鐘楼の段: 二つならびのアーチ窓・白い石の細い柱・ひし形・水切りを浮き彫りで足す（形は tours.T_ の測った段）"""
    import tours as TO
    st_, no, br = (214, 200, 176), (38, 34, 34), (150, 92, 72)
    for t in TO.T_:
        if 'st' not in t or t['k'] != 8 or not (X <= 574000 + t['c'][0] < X + 250 and Y <= 6279000 + t['c'][1] < Y + 250): continue
        zb = [t['st'][0][1] - 6.] + [z for _, z in t['st']]; C = np.array(t['c'])
        for j, (r, zt) in enumerate(t['st']):
            im = t['im'].get(r, ''); a0, a1 = zb[j], zt
            if isinstance(im, tuple): im, a0, a1 = im
            if im not in CLOCHER: continue
            lo = next((q[1] for q in t.get('corn', []) if a0 + 1 < q[1] <= a1 + .1), a1); H = lo - a0; W0, kind, part = CLOCHER[im]; wd = 2 * r * math.tan(math.pi / 8); m = wd / W0
            for i in range(8):
                an = math.radians(t['f'] + i * 45); n = np.array([math.cos(an), math.sin(an)]); d = np.array([-n[1], n[0]]); c = float(C @ d); f = Face(d, n, float(C @ n) + r, c); gn, gf, gl = G(f.p([c], a0, 0)[0]); al = float(np.mean(sky(f.p([c], a0 + H / 2, .3), n)))
                def pl(p, o, k, col, loin=False):
                    f.c += o
                    for q in polys(p): V, I = tri(q); V = V + [c, a0]; [g.mur(f, V, I, M[k], col, np.full(len(V), al)) for g in ((gn, gl) if loin else (gn,))]
                    f.c -= o
                bx = lambda x0, x1, z0, z1, o, col=st_, o0=0, loin=False, **K: [f.box(g, c + x0, a0 + z0, c + x1, a0 + z1, o0, o, M['lisse'], col, a=al, **K) for g in ((gn, gl) if loin else (gn,))]
                T = H * part
                if kind == 1: x, rr, zs, z0 = .735 * m, .31 * m, .58 * T, .115 * T; F = lambda x, r_, z0: porte(x - r_, x + r_, z0, zs, zs + r_)
                else: x, rr, zs, z0 = .19 * wd, .078 * wd, .50 * T, .10 * T; F = lambda x, r_, z0: mitre(x, zs, r_, z0)
                for s in (-1, 1):
                    pl(F(s * x, rr, z0), .02, 'lisse', no, True); pl(F(s * x, rr + .16, z0).difference(F(s * x, rr, z0 - 1)), .05, 'brique', br); pl(F(s * x, rr + .36, zs).difference(F(s * x, rr + .16, zs - 1)), .13, 'lisse', st_, True)
                for q, w in [(-x + rr + .1, .2), (x - rr - .1, .2), (-x - rr - .15, .2), (x + rr + .15, .2)]: bx(q - w / 2, q + w / 2, z0 + .1, zs - .2, .17, top=False, bot=False); bx(q - w * .8, q + w * .8, zs - .2, zs, .22, top=False); bx(q - w * .75, q + w * .75, z0 - .04, z0 + .1, .2, bot=False)
                if kind == 2:
                    zc = zs + (rr + .4) * 1.3 + .22 * T / 4.5 + .2; e = min(.34 * m, .4); pl(losange(0, zc, e * .5), .02, 'lisse', no, True); pl(losange(0, zc, e + .15).difference(losange(0, zc, e * .5)), .1, 'lisse', st_)
                    if part < .9: bx(-wd / 2, wd / 2, T, T + .14, .12); bx(-wd / 2, wd / 2, .88 * H, .88 * H + .14, .14); [bx(q - .2, q + .2, T + .45, .88 * H - .3, .02, no, top=False, bot=False) for q in np.linspace(-.38, .38, 4) * wd]
                bx(-wd / 2, wd / 2, z0 - .2, z0 - .04, .1); bx(-wd / 2, wd / 2, .93 * T, .93 * T + .17, .16, loin=True)
                for q in range(9): y = (q - 4) * wd / 9; bx(y - .07, y + .07, .93 * T - .16, .93 * T, .1, top=False)
                for s in (-1, 1): bx(s * (wd / 2 - .1) - .12, s * (wd / 2 - .1) + .12, 0, H, .07, top=False, bot=False, loin=True)

def eglise(c, WL, o, off):
    """教会の壁の開口: 高いアーチ窓を等しい間隔で。円い礼拝堂のように折れた壁は、広い面のまん中に 1 つずつ"""
    zg = c['zg']; R = []; F = []
    for i in c['walls']:
        w = WL[i]
        if w['vis'].is_empty: continue
        b = w['vis'].bounds; h = b[3] - b[1]; L = b[2] - b[0]; d = float(w['a'] @ w['d']) - w['so']
        if h < 3. or L < 1.05: continue
        ba = b[1] < zg + 1.; z0 = b[1] + (h * .42 if ba and h > 7 else 2. if ba else h * .22); z1 = min(b[3] - max(.7, h * .12), z0 + (13. if h > 18 else 6.))
        if z1 - z0 < 1.1: continue
        n = max(1, round(L / 5.4)) if L > 2.6 else 1; ww = min(1.35, L / n * .36, (z1 - z0) * .5) if L > 2.6 else L * .5; z1 = min(z1, z0 + ww * (8 if h > 18 else 3.4))
        if L < 2.6 and len(c['walls']) > 2: F.append((L, [(b[0] + b[2]) / 2 - d, z0, z1, ww]))
        else: R += [['w', b[0] - d + (k + .5) * L / n - ww / 2, z0, b[0] - d + (k + .5) * L / n + ww / 2, z1, None] for k in range(n)]
    F.sort(key=lambda a: a[1][0]); R += [['w', m - w / 2, z0, m + w / 2, z1, None] for _, (m, z0, z1, w) in F[len(F) // 5 if len(F) > 2 else 0::2 if len(F) < 6 else 3]]
    D = [d for d in (o or {}).get('o', []) if d[0] == 'd' and d[5] > .3 and d[2] < zg + 1. and 1.2 < d[3] - d[1] < 4.5 and 2. < d[4] - d[2] < 6.5][:1]
    for d in D: R = [e for e in R if e[3] < d[1] - .3 or e[1] > d[3] + .3 or e[2] > d[4] + .5]
    return [['d', d[1], zg + .02, d[3], d[4]] for d in D], R, [], None

FRONTS = {                                                                      # 教会の正面: 点, 外向きの向き, 地面の高さ, 入口 [(横, 半幅, 肩の高さ, とがり?)], ばら窓 (横, 高さ, 半径), 小さいアーチの列の高さ, 窓を消す円の半径, 奥の壁
    (574000, 6280000): dict(q=(135.85, 1028.3), n=(-.87, -.5), z=12.5, po=[(-1.75, 1.15, 3.6, 0), (1.75, 1.15, 3.6, 0)], ros=(0, 16.2, 2.3), gal=8.2, r=6, fond=16),
    (574750, 6279000): dict(q=(797.0, 81.2), n=(-.99, -.12), z=13.83, po=[(-3.1, 1.5, 4.4, 1)], ros=(0, 15.6, 3.3), gal=None, r=4, fond=0),
    (574000, 6278750): dict(q=(186.75, -139.05), n=(-1., .01), z=12.2, po=[(-1.05, .8, 3.3, 0), (1.05, .8, 3.3, 0)], ros=(0, 17.5, 2.55), gal=None, r=3, fond=0, tym=(0, 5.3, 2.3)),      # ダルバード教会: 2 つの入口の上に、青い焼き物の半円の絵
}
def fronton(G, sky, Face, M, X, Y):
    """教会の正面の入口とばら窓（浮き彫りで足す）"""
    t = FRONTS[X, Y]; n = np.array(t['n']); n = n / np.linalg.norm(n); d = np.array([-n[1], n[0]]); q = np.array(t['q']); f = Face(d, n, float(q @ n) + .03, float(q @ d)); c = float(q @ d); gn, gf, gl = G(q); z = t['z']; st_, no, br = (206, 194, 172), (40, 38, 42), (150, 92, 72); al = float(np.mean(sky(f.p([c], z + 12, .5), n)))
    def pl(p, o, k, col, loin=True, a=1.):
        f.c += o
        for r in polys(p): V, I = tri(r); V = V + [c, z]; [g.mur(f, V, I, M[k], col, np.full(len(V), al * a)) for g in ((gn, gl) if loin else (gn,))]
        f.c -= o
    bx = lambda x0, x1, z0, z1, o, loin=False: [f.box(g, c + x0, z + z0, c + x1, z + z1, 0, o, M['lisse'], st_, a=al) for g in ((gn, gl) if loin else (gn,))]
    for x, w, zs, og in t['po']:
        A_ = (lambda r, z0: mitre(x, zs, r, z0, 1.35)) if og else (lambda r, z0: porte(x - r, x + r, z0, zs, zs + r)); pl(A_(w, -.5), .02, 'lisse', (54, 40, 32))
        for r0, r1, o, k, col in ((w, w + .2, .08, 'lisse', st_), (w + .2, w + .4, .16, 'lisse' if og else 'brique', (186, 172, 150) if og else br), (w + .4, w + .6, .26, 'lisse', st_)): pl(A_(r1, -.5).difference(A_(r0, -1)), o, k, col, r0 == w)
        for y in (x - w - .1, x + w + .1): bx(y - .13, y + .13, zs - .5, zs, .32)
        if og: pl(sg.Polygon([(x - w - 1., zs + .6), (x, zs + w * 2.9), (x + w + 1., zs + .6), (x + w + .55, zs + .6), (x, zs + w * 2.5), (x - w - .55, zs + .6)]), .2, 'lisse', st_); [bx(y - .28, y + .28, 0, zs + 2.4, .5, True) for y in (x - w - 1.1, x + w + 1.1)]
    if t['gal']:
        h = t['gal']; bx(-4.2, 4.2, 5.7, 5.95, .35, True); bx(-4, 4, h - .3, h - .1, .2)
        for k in range(-2, 3): x = k * 1.5; pl(porte(x - .42, x + .42, h, h + 2.4, h + 2.82), .02, 'lisse', no); pl(porte(x - .62, x + .62, h, h + 2.4, h + 3.02).difference(porte(x - .42, x + .42, h - 1, h + 2.4, h + 2.82)), .1, 'lisse', st_, False)
    if t.get('tym'):
        x, h, R = t['tym']; d_ = lambda r: porte(x - r, x + r, h, h, h + r); pl(d_(R), .03, 'lisse', (58, 98, 158)); pl(d_(R + .32).difference(d_(R)), .2, 'lisse', (206, 178, 96)); pl(d_(R + .75).difference(d_(R + .32)), .3, 'lisse', st_); bx(x - R - .75, x + R + .75, h - .5, h, .34, True)
        an_ = np.linspace(0, 2 * math.pi, 15)[:-1]; ov = lambda u, v, a, b: sg.Polygon(np.c_[x + u + np.cos(an_) * a, h + v + np.sin(an_) * b])          # 2 人の人物と、まわりの天使（ごく簡単な形）
        for u, v, a, b, k in ((-.62, .62, .42, .6, (226, 218, 206)), (.62, .58, .42, .56, (196, 70, 62)), (-.5, 1.32, .17, .2, (224, 184, 150)), (.5, 1.24, .17, .2, (224, 184, 150)), (0, 1.9, .2, .2, (236, 206, 110)), (-1.6, .45, .26, .4, (220, 196, 120)), (1.6, .45, .26, .4, (220, 196, 120))): pl(ov(u, v, a, b), .05, 'lisse', k, a > .2)
        for y in (x - R - .55, x + R + .55, x): bx(y - .2, y + .2, 0, h - .5, .36, True)
    xr, zr, R = t['ros']; an = np.linspace(0, 2 * math.pi, 33)[:-1]; ro = lambda r: sg.Polygon(np.c_[xr + np.cos(an) * r, zr + np.sin(an) * r]); pl(ro(R), .02, 'lisse', no)
    for r0, r1, o, k, col in ((R, R + .2, .08, 'lisse', st_), (R + .2, R + .55, .14, 'brique', br), (R + .55, R + .72, .2, 'lisse', st_), (.28, .46, .07, 'lisse', st_), (R * .6, R * .6 + .1, .06, 'lisse', st_)): pl(ro(r1).difference(ro(r0)), o, k, col, r0 >= R)
    for k in range(12):
        a = k * math.pi / 6; u, v = np.array([math.cos(a), math.sin(a)]), np.array([-math.sin(a), math.cos(a)]) * .05; o = [xr, zr]; pl(sg.Polygon([u * .44 - v + o, u * (R + .02) - v + o, u * (R + .02) + v + o, u * .44 + v + o]), .05, 'lisse', st_, False)
    if t['fond']: pl(sg.box(-t['fond'], -1, t['fond'], 5), -1.6, 'brique', br, True, .6)          # 通りぬけて見える入口のおく

def bord(p, n):
    """キャピトル広場に面した壁か（どれも同じ赤れんがの建物）"""
    u, v = uv(*p); k = n @ [CA, SA], n @ [-SA, CA]; return (-48 < u < 52 and (36 < v < 52 and k[1] < -.7 or -80 < v < -60 and k[1] > .7)) or (-54 < u < -38 and -66 < v < 42 and k[0] > .7)

def pontneuf(G, sky, M, X, Y):
    """ポン・ヌフの側面: アーチの石の輪、抜き穴のまわりの石、軒の下の石の帯、橋脚の水切り（れんがは三角の所だけ）。寸法は側面の図から測った物"""
    import pontneuf as P
    st_, st2 = (196, 184, 160), (178, 166, 144); H0 = 130.; E = np.array([574000., 6279000.])
    dans = lambda a: (lambda q: X <= q[0] < X + 250 and Y <= q[1] < Y + 250)(P.xy(np.array([a]), np.array([0.]))[0][:2])
    for side, sg_ in (('N', 1), ('S', -1)):
        ar, ho = P.outline(side)[:len(P.arch(side))], P.outline(side)[len(P.arch(side)):]; vide = shapely.unary_union([sg.Polygon(np.r_[o, [[o[-1, 0], 125.], [o[0, 0], 125.]]]).buffer(0) for o in ar] + [sg.Polygon(o).buffer(0) for o in ho]); n = P.N * sg_; n3 = np.array([n[0], n[1], 0.])
        def ajoute(g, o, col, k='pierre', pas=5.):
            """(橋にそった長さ, 海抜) の多角形を、壁から o だけ前に出して貼る"""
            x0, _, x1, _ = g.bounds
            for a in np.arange(math.floor(x0 / pas) * pas, x1, pas):
                if not dans(a + pas / 2): continue
                for q in polys(g.intersection(sg.box(a, 0, a + pas, 999))):
                    V, I = tri(q); xy_ = P.xy(V[:, 0], sg_ * (P.depth(side, V[:, 0], V[:, 1]) + o))[:, :2] - E; W_ = np.c_[xy_, V[:, 1] - H0]; t = W_[I[:, 1]] - W_[I[:, 0]]; u = W_[I[:, 2]] - W_[I[:, 0]]; J = np.where((np.cross(t, u) @ n3 > 0)[:, None], I, I[:, ::-1]); e = G(W_[:, :2].mean(0)); [e[z].add(W_, n3, V * [sg_, 1], M[k], col, J, 1.) for z in (0, 2)]
        xs = np.arange(-113.5, 111.7, 1.5); dk = P.deck(xs); mur = sg.Polygon(np.r_[np.c_[xs, dk - .56], [[xs[-1], 132.3], [xs[0], 132.3]]]); pierre = [sg.Polygon(np.r_[o, [[o[-1, 0], 132.], [o[0, 0], 132.]]]).buffer(0).buffer(1.65, join_style=1) for o in ar]
        for o in ho: x0, z0, x1, z1 = o[:, 0].min(), o[:, 1].min(), o[:, 0].max(), o[:, 1].max(); pierre.append(sg.box(x0 - 1.15, z0 - .3, x1 + 1.15, z1 + 1.5)); pierre.append(sg.box(x0 - 1.9, 130, x1 + 1.9, z0 + .4))
        pierre.append(sg.Polygon(np.r_[np.c_[xs, dk - .56], np.c_[xs, dk - 1.25][::-1]])); ajoute(shapely.unary_union(pierre).intersection(mur).difference(vide), .05, st_)
        for o in ar:                                                                  # 輪の外がわの細いふち
            q = sg.Polygon(np.r_[o, [[o[-1, 0], 132.], [o[0, 0], 132.]]]).buffer(0); ajoute(q.buffer(1.72).difference(q.buffer(1.55)).intersection(mur).difference(vide), .12, st2)
        for c, hw, L, ze, za, bw, bl in P.CAP[side]:                                 # 水切り: とがった胴・段のある屋根・広い台
            if not dans(c): continue
            b = float(P.depth(side, np.array([c]), np.array([ze]))[0]); pt = lambda a, r, z: np.r_[P.xy(np.array([c + a]), np.array([sg_ * (b + r)]))[0][:2] - E, z - H0]; e = G(pt(0, 1, ze)[:2])
            def quad(A, col, k='pierre'):
                A = np.array(A); nn = np.cross(A[1] - A[0], A[2] - A[0]); nn /= max(np.linalg.norm(nn), 1e-9); m = A.mean(0) - pt(0, -2, ze - 2)
                if nn @ m < 0: A, nn = A[::-1], -nn
                l = np.r_[0, np.cumsum(np.linalg.norm(np.diff(A, axis=0), axis=1))]; h = A[1] - A[0]; h = h / max(np.linalg.norm(h), 1e-9); w_ = np.cross(nn, h); [e[z].add(A, nn, np.c_[(A - A[0]) @ h, (A - A[0]) @ w_], M[k], col, [[0, i, i + 1] for i in range(1, len(A) - 1)], 1.) for z in (0, 2)]
            for w_, r_, z0, z1, k in ((bw, bl, 130.8, 132.9, .9), (hw + .15, L + .2, 132.9, ze - .35, 1.), (hw + .45, L + .5, ze - .35, ze, 1.05)):
                Q = [(-w_, -.4), (-w_, r_ * .25), (-w_ * .55, r_ * .72), (0, r_), (w_ * .55, r_ * .72), (w_, r_ * .25), (w_, -.4)]; cc = tuple(int(v * k) for v in st_)
                for p, q in zip(Q[:-1], Q[1:]): quad([pt(*p, z0), pt(*q, z0), pt(*q, z1), pt(*p, z1)], cc)
                quad([pt(*p, z1) for p in Q], cc)
            for j in range(3):                                                        # 屋根（3 段）
                f0, f1 = 1 - j / 3, 1 - (j + 1) / 3; z0, z1 = ze + (za - ze) * j / 3, ze + (za - ze) * (j + 1) / 3; w0, r0 = hw + .3, L + .3; Q = [(-w0, 0), (-w0, r0 * .25), (-w0 * .55, r0 * .72), (0, r0), (w0 * .55, r0 * .72), (w0, r0 * .25), (w0, 0)]
                for p, q in zip(Q[:-1], Q[1:]): quad([pt(p[0] * f0, p[1] * f0, z0), pt(q[0] * f0, q[1] * f0, z0), pt(q[0] * (f1 + .08), q[1] * (f1 + .08), z1), pt(p[0] * (f1 + .08), p[1] * (f1 + .08), z1)][:4], (188, 172, 146))
    for qn, qs, f in [(a, b, P.arch_line) for a, b in zip(P.arch('N'), P.arch('S'))] + [(a, b, P.hole_line) for a, b in zip(P.hole('N'), P.hole('S'))]:      # アーチの天井と抜き穴の内がわ（北から南へ通す）
        ln, ls = np.array(f(qn)), np.array(f(qs)); m = max(len(ln), len(ls))
        if f is P.hole_line: ln, ls = np.r_[ln, ln[:1]], np.r_[ls, ls[:1]]
        re_ = lambda l: (lambda c: np.c_[np.interp(np.linspace(0, c[-1], m), c, l[:, 0]), np.interp(np.linspace(0, c[-1], m), c, l[:, 1])])(np.r_[0, np.cumsum(np.hypot(*np.diff(l, axis=0).T))]); ln, ls = re_(ln), re_(ls); cz = (ln.mean(0) + ls.mean(0)) / 2
        if f is P.arch_line: cz[1] = 133.
        for i in range(m - 1):
            (a0, z0), (a1, z1), (b0, y0), (b1, y1) = ln[i], ln[i + 1], ls[i], ls[i + 1]; c_ = (a0 + a1) / 2
            if not dans(c_): continue
            w = lambda a, z, sd: np.r_[P.xy(np.array([a]), np.array([(1 if sd == 'N' else -1) * float(P.depth(sd, np.array([a]), np.array([z]))[0])]))[0][:2] - E, z - H0]
            A = np.array([w(a0, z0, 'N'), w(a1, z1, 'N'), w(b1, y1, 'S'), w(b0, y0, 'S')]); nn = np.cross(A[1] - A[0], A[3] - A[0]); nn /= max(np.linalg.norm(nn), 1e-9); d = np.r_[P.xy(np.array([cz[0]]), np.array([0.]))[0][:2] - E, cz[1] - H0] - A.mean(0)
            J = [[0, 1, 2], [0, 2, 3]]
            if nn @ d < 0: nn = -nn; J = [[0, 2, 1], [0, 3, 2]]
            l = float(np.linalg.norm(A[2] - A[1])); t = float(np.linalg.norm(A[1] - A[0])); e = G(A[:, :2].mean(0)); ao = [.8, .8, .8, .8] if f is P.arch_line else [.6] * 4; [e[z].add(A, nn, [[0, i * t], [0, i * t + t], [l, i * t + t], [l, i * t]], M['brique'], (150, 104, 84), J, np.array(ao)) for z in (0, 2)]
