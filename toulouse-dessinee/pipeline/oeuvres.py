"""名所の専用の形（その 2）: 円い塔と丸屋根など。寸法は点群と写真から測った物。写真は貼らない"""
import math, numpy as np, shapely, shapely.geometry as sg, shapely.affinity as sa
from monuments import tri, polys, porte
import gare, halle
AUTRES = [gare, halle]                                                                  # 1 つずつのファイルに分けた名所
A_ = np.array
PIERRE, SOMBRE, PLOMB = (204, 192, 168), (44, 44, 50), (120, 122, 126)

class Rond:
    """円い物を描く道具。c = 中心 (x, y)、a = 東から左まわりの角度（ラジアン）、r = 半径、z = 高さ。loin = 遠くでも描く"""
    def __init__(s, G, c, M): s.G, s.c, s.M = G, np.r_[A_(c, float), 0.], M
    def p(s, r, a, z): r, a, z = np.broadcast_arrays(A_(r, float), a, z); return np.stack([r * np.cos(a), r * np.sin(a), z], -1) + s.c
    def add(s, P, N, U, k, col, I, a=1., loin=True):
        g = s.G(P.mean(0)[:2]); [g[z].add(P, N, U, s.M[k], col, I, a) for z in ((0, 2) if loin else (0,))]
    def revo(s, prof, n, k, col, a0=0., a1=2 * math.pi, loin=True, teinte=None, ao=1., cote=8):
        """輪郭 [(r, z) …]（下から上へ）を回した面。cote 枚ごとに 1 つの組にする"""
        pr = A_(prof, float); d = np.diff(pr, axis=0); L = np.hypot(*d.T); nn = np.c_[d[:, 1], -d[:, 0]] / np.maximum(L, 1e-9)[:, None]; l = np.r_[0, np.cumsum(L)]; an = np.linspace(a0, a1, n + 1)
        for q in range(0, n, cote):
            w = an[q:q + cote + 1]; m = len(w)
            for j in range(len(d)):
                lis = lambda e: nn[j] + nn[j + e] if 0 <= j + e < len(d) and nn[j] @ nn[j + e] > .86 else nn[j]
                P, N, U = [], [], []
                for (r, z), e, v in ((pr[j], lis(-1), l[j]), (pr[j + 1], lis(1), l[j + 1])): e = e / np.linalg.norm(e); P.append(s.p(r, w, z)); N.append(np.c_[np.cos(w) * e[0], np.sin(w) * e[0], np.full(m, e[1])]); U.append(np.c_[w * max(pr[j, 0], pr[j + 1, 0]), np.full(m, v)])
                i = np.arange(m - 1)
                if teinte is None: s.add(np.vstack(P), np.vstack(N), np.vstack(U), k, col, np.c_[i, i + 1, i + 1 + m, i, i + 1 + m, i + m].reshape(-1, 3), ao, loin)
                else:
                    for x in i: f = [x, x + 1]; s.add(np.vstack([P[0][f], P[1][f[::-1]]]), np.vstack([N[0][f], N[1][f[::-1]]]), np.vstack([U[0][f], U[1][f[::-1]]]), k, teinte(q + x, j), [[0, 1, 2], [0, 2, 3]], ao, loin)
    def mur(s, g, r, k, col, ao=1., loin=True, pas=1.2):
        """(まわりの長さ, 高さ) の多角形を、半径 r の壁に巻き付ける"""
        x0, _, x1, _ = g.bounds; n = max(1, math.ceil((x1 - x0) / pas)); e = np.linspace(x0, x1, n + 1)
        for a, b in zip(e[:-1], e[1:]):
            for q in polys(g.intersection(sg.box(a, -999, b, 999))): V, I = tri(q); w = V[:, 0] / s.R0; s.add(s.p(r, w, V[:, 1]), np.c_[np.cos(w), np.sin(w), w * 0], V, k, col, I, ao, loin)
    def chant(s, ligne, r0, r1, k, col, ao=.8, loin=False):
        """開口のふちの厚み（r0 → r1）。線は開口の内がわを左に見る向き"""
        L = A_(ligne, float)
        for p, q in zip(L[:-1], L[1:]):
            a, b = p[0] / s.R0, q[0] / s.R0; P = np.vstack([s.p(r0, a, p[1]), s.p(r0, b, q[1]), s.p(r1, b, q[1]), s.p(r1, a, p[1])]); n = np.cross(P[1] - P[0], P[2] - P[0]); n = n / max(np.linalg.norm(n), 1e-9); m = s.p(r0, s.ax / s.R0, s.az)[None][0] - P.mean(0); f = n @ m < 0; l = np.hypot(*(q - p))
            s.add(P[::-1] if f else P, -n if f else n, A_([[0, 0], [l, 0], [l, abs(r1 - r0)], [0, abs(r1 - r0)]])[::-1 if f else 1], k, col, [[0, 1, 2], [0, 2, 3]], ao, loin)
    def boite(s, a, w, z0, z1, r0, r1, k, col, loin=True, ao=1., dessus=True, dessous=True):
        """壁から出る箱（角度 a を中心に幅 w）"""
        u, v = A_([math.cos(a), math.sin(a), 0]), A_([-math.sin(a), math.cos(a), 0]); q = lambda x, z, r: s.c + u * r + v * x + [0, 0, z]; h = w / 2; F = [(u, [(-h, z0, r1), (h, z0, r1), (h, z1, r1), (-h, z1, r1)]), (-v, [(-h, z0, r0), (-h, z0, r1), (-h, z1, r1), (-h, z1, r0)]), (v, [(h, z0, r1), (h, z0, r0), (h, z1, r0), (h, z1, r1)])]
        if dessus: F.append((A_([0, 0, 1]), [(-h, z1, r1), (h, z1, r1), (h, z1, r0), (-h, z1, r0)]))
        if dessous: F.append((A_([0, 0, -1]), [(-h, z0, r0), (h, z0, r0), (h, z0, r1), (-h, z0, r1)]))
        for n, Q in F: P = A_([q(*e) for e in Q]); e1 = P[1] - P[0]; l1 = np.linalg.norm(e1); l2 = np.linalg.norm(P[3] - P[0]); s.add(P, n, [[0, 0], [l1, 0], [l1, l2], [0, l2]], k, col, [[0, 1, 2], [0, 2, 3]], ao, loin)
    def boule(s, r, z, k, col, n=10): t = np.linspace(-math.pi / 2, math.pi / 2, 7); s.revo(np.c_[np.maximum(r * np.cos(t), .001), z + r * np.sin(t)], n, k, col, cote=n)

# ---------------------------------------------------------------- ラ・グラーヴの丸屋根
GRAVE = dict(c=(-556.9, 229.8), r=12.95, rb=25., z=24.8, col=(198, 126, 92))
def dans(d, p, r): return math.hypot(p[0] - d['c'][0], p[1] - d['c'][1]) < r
def efface_toit(c):
    """前の版の屋根の三角形のうち、ここで描き直すので消す物（c = 重心 n×3）"""
    x = (np.hypot(c[:, 0] - GRAVE['c'][0], c[:, 1] - GRAVE['c'][1]) < GRAVE['r']) & (c[:, 2] > GRAVE['z'] + .4)
    for a in AUTRES: x |= a.efface_toit(c)
    return x
def grave(G, M):
    s = Rond(G, GRAVE['c'], M); s.R0 = R = 11.9; br = GRAVE['col']; br2 = tuple(int(v * .90) for v in br); az = math.radians(90 - 72); pas = math.pi / 4; an = [az + k * pas for k in range(8)]
    zs, zr, rw = 26.95, 33.2, 1.5; mur = sg.box(az * R - pas * R / 2, GRAVE['z'] - .6, az * R + pas * R * 7.5, 37.0); fen = [sa.translate(porte(-rw, rw, zs, zr, zr + rw), a * R, 0) for a in an]
    s.mur(mur.difference(shapely.unary_union(fen)), R, 'enduit', br)
    for a, f in zip(an, fen):
        x = a * R; s.ax, s.az = x, zr - 2; s.mur(f, R - .55, 'lisse', (62, 64, 70), .8); s.chant(np.r_[np.array(f.exterior.coords)], R, R - .55, 'enduit', br, .75, True)
        g = lambda w0, w1, o, k, col, loin=False: (lambda q: s.mur(q, R + o, k, col, 1., loin))(sa.translate(porte(-w1, w1, zr, zr, zr + w1), x, 0).difference(sa.translate(porte(-w0, w0, zr - 1, zr, zr + w0), x, 0)))
        g(rw + .02, rw + .34, .16, 'enduit', br2, True); g(rw + .34, rw + .50, .26, 'lisse', br)                                      # アーチのふち
        s.boite(a, 2 * rw + .5, zs - .28, zs, R - .1, R + .20, 'lisse', PIERRE)                                                     # 窓台
        for k in range(1, 6): s.boite(a - rw / R + k * rw / 3 / R, .045, zs, zr + rw * math.sin(math.acos(abs(k - 3) / 3)), R - .6, R - .50, 'lisse', (96, 98, 102), False, dessus=False, dessous=False)     # 鉛の桟
        for z in np.arange(zs + .62, zr + 1.2, .62): w = rw if z < zr else math.sqrt(max(rw ** 2 - (z - zr) ** 2, 0)); s.boite(a, 2 * w, z, z + .05, R - .6, R - .50, 'lisse', (96, 98, 102), False, dessus=False, dessous=False)
        t = np.linspace(0, 2 * math.pi, 17); s.mur(sg.Polygon(np.c_[x + np.cos(t) * .52, zr + .55 + np.sin(t) * .52]).difference(sg.Polygon(np.c_[x + np.cos(t) * .40, zr + .55 + np.sin(t) * .40])), R - .48, 'lisse', (112, 112, 114), 1., False)
        for e in (-1, 1):
            b = a + e * math.radians(17.3); s.boite(b, 1.35, 26.3, 35.1, R - .1, R + .30, 'enduit', br, dessus=False, dessous=False)        # 付け柱
            s.boite(b, 1.62, 25.9, 26.25, R - .1, R + .46, 'lisse', PIERRE); s.boite(b, 1.50, 26.25, 26.5, R - .1, R + .38, 'lisse', PIERRE, False)
            s.boite(b, 1.50, 35.1, 35.28, R - .1, R + .40, 'lisse', PIERRE); s.boite(b, 1.62, 35.28, 35.75, R - .1, R + .46, 'lisse', PIERRE, False); s.boite(b, 1.78, 35.75, 35.95, R - .1, R + .54, 'lisse', PIERRE)
            for h in (-1, 1): s.boite(b + h * .74 / R, .30, 35.12, 35.72, R - .1, R + .58, 'lisse', PIERRE, False)                       # うずまきの柱頭
            for z in (32.75, 33.15): w = (17.3 - 3.3) / 57.3 * R - rw - .55; c_ = a + e * (rw + .5 + w / 2) / R; s.boite(c_, w, z, z + .14, R - .1, R + .14, 'lisse', br2, False)                                  # 窓の肩の帯
    s.revo([(R, 36.0), (R + .18, 36.0), (R + .18, 36.45), (R + .34, 36.5), (R + .34, 37.0), (R + .30, 37.15), (R + .62, 37.5), (R + .62, 37.7), (R + 1.0, 38.0), (R + 1.05, 38.3), (R + .35, 38.55), (R + .3, 38.7)], 48, 'lisse', br2)       # 大きな軒
    s.revo([(R + .2, GRAVE['z'] - .5), (R + .2, 25.6), (R + .05, 25.75)], 48, 'enduit', br)
    ru = np.random.default_rng(7).random(400); cu = lambda q, j: tuple(int(v) for v in A_([112, 136, 124]) * (.90 + .20 * ru[q % 40]) + (A_([26, -2, -10]) * max(0, 1 - j / 2.2) * (.5 + ru[40 + q % 40])))
    dome = [(12.1, 38.6), (11.75, 40.2), (11.25, 42.1), (10.5, 44.1), (9.45, 46.05), (8.0, 48.05), (6.1, 50.0), (4.6, 51.1)]; s.revo(dome, 40, 'lisse', (110, 140, 128), teinte=cu)
    for q in range(40):                                                          # 銅板のつなぎ目のひだ
        a = q * math.pi / 20
        for (r0, z0), (r1, z1) in zip(dome[:-1], dome[1:]):
            n = A_([z1 - z0, r0 - r1]); n = n / np.linalg.norm(n); t = .07; P = [s.p(r0 + n[0] * .09, a - t / r0, z0 + n[1] * .09), s.p(r0 + n[0] * .09, a + t / r0, z0 + n[1] * .09), s.p(r1 + n[0] * .09, a + t / r1, z1 + n[1] * .09), s.p(r1 + n[0] * .09, a - t / r1, z1 + n[1] * .09)]; s.add(A_(P), [n[0] * math.cos(a), n[0] * math.sin(a), n[1]], [[0, 0], [.1, 0], [.1, 2], [0, 2]], 'lisse', (84, 112, 102), [[0, 1, 2], [0, 2, 3]], 1., False)
    vt = (112, 128, 118); s.revo([(4.7, 51.0), (4.7, 51.35), (3.3, 51.45), (3.0, 51.9), (2.55, 52.1), (2.35, 52.3)], 24, 'lisse', (104, 118, 110)); s.revo([(1.55, 52.2), (1.55, 57.0)], 12, 'lisse', SOMBRE, ao=.6)                    # 頂の小さな塔
    for q in range(8): a = q * pas + az; s.boite(a, .62, 52.2, 56.6, 1.4, 2.3, 'lisse', vt); s.boite(a, .80, 56.3, 56.7, 1.4, 2.42, 'lisse', PIERRE, False)
    for q in range(8):
        a = q * pas + az + pas / 2; w = 2 * 2.05 * math.tan(pas / 2) - .5; s.boite(a, w, 52.2, 52.95, 1.5, 2.1, 'lisse', vt, False); s.boite(a, w, 56.0, 56.8, 1.5, 2.1, 'lisse', vt)
    s.revo([(2.2, 56.7), (2.55, 56.8), (2.85, 57.1), (2.9, 57.35), (2.3, 57.5), (2.22, 58.2), (2.05, 59.2), (1.65, 60.3), (1.0, 61.1), (.35, 61.5), (.18, 61.9)], 24, 'lisse', (108, 134, 122)); s.boule(.32, 62.1, 'lisse', (150, 130, 70)); s.boite(0, .09, 62.3, 63.5, -.045, .045, 'fer2', (60, 62, 66)); s.boite(0, .62, 62.95, 63.04, -.045, .045, 'fer2', (60, 62, 66), False)

SANS = [(-705, 120, -470, 335), (-300, -5, -195, 130), (560, 20, 800, 130)]       # 店のない所（病院・大聖堂のまわり）: 西, 南, 東, 北
SOCLE = []
def boutique(m): return not any(a <= m[0] <= c and b <= m[1] <= d for a, b, c, d in SANS)
def petit(w, rid):
    """チャートに入らない細い壁のうち、ここで描き直す所"""
    b = w['vis'].bounds; m = w['d'] * (b[0] + b[2]) / 2 + w['n'] * w['c']; return any(a.efface_mur(dict(z1=b[3]), w, m, rid) for a in AUTRES)
def mur(c, m, W_, w0, rid):
    """前の版の壁 1 面 → None（そのまま）/ (None, None)（ここで描くので消す）/ (模様, 色)"""
    if dans(GRAVE, m, 13.6) and c['z1'] > 26 or any(a.efface_mur(c, w0, m, rid) for a in AUTRES): return None, None
    if dans(GRAVE, m, GRAVE['rb']) and c['z1'] > 17: c['egl'] = False; c['nu'] = True; c['street'] = False; c['zg'] -= 5; SOCLE.extend(W_); return 'enduit', A_(GRAVE['col'], float)
def socle(G, Face, M):
    """丸屋根の土台の壁: 軒の帯・かさ石・手すりの飾り"""
    co = A_(GRAVE['col'], float)
    for w in SOCLE:
        for v in polys(w['vis']):
            x0, z0, x1, z1 = v.bounds
            if x1 - x0 < .4 or z1 < 19: continue
            f = Face(w['d'], w['n'], w['c'], (x0 + x1) / 2); g = G(f.p([(x0 + x1) / 2], z1, 0)[0]); ok = lambda a, b, c, d: v.buffer(.03).contains(sg.box(a, b, c, d))
            for dz, h, o in ((3.0, .22, .14), (2.78, .2, .26), (2.58, .24, .40), (.42, .2, .12), (.22, .24, .26)):
                if ok(x0, z1 - dz, x1, min(z1, z1 - dz + h) - .05): [f.box(g[k], x0 - o * .4, z1 - dz, x1 + o * .4, z1 - dz + h, 0, o, M['lisse'], co * (.96 if dz != .22 else 1) if dz > .3 else A_([176, 164, 144]), a=1.) for k in (0, 2)]
            n = int((x1 - x0) // 7.5)
            for q in range(n):
                m = x0 + (x1 - x0) * (q + .5) / n; f.quad(g[0], m - 2.3, z1 - 1.75, m + 2.3, z1 - .7, .012, M['lisse'], (112, 66, 48)); f.quad(g[2], m - 2.3, z1 - 1.75, m + 2.3, z1 - .7, .03, M['lisse'], (132, 78, 56)); f.box(g[0], m - 2.4, z1 - 1.87, m + 2.4, z1 - 1.75, 0, .14, M['lisse'], co); f.box(g[0], m - 2.4, z1 - .7, m + 2.4, z1 - .6, 0, .14, M['lisse'], co)
                for k in range(13): y = m + (k - 6) * .36; f.box(g[0], y - .07, z1 - 1.75, y + .07, z1 - .7, .0, .07, M['lisse'], co, top=False, bot=False); f.box(g[0], y - .11, z1 - 1.5, y + .11, z1 - 1.18, .0, .12, M['lisse'], co)
    SOCLE.clear()
def dessine(G, sky, Face, M, X, Y):
    if X <= 574000 + GRAVE['c'][0] < X + 250 and Y <= 6279000 + GRAVE['c'][1] < Y + 250: grave(G, M)
    if SOCLE: socle(G, Face, M)
    for a in AUTRES: a.dessine(G, sky, Face, M, X, Y)
