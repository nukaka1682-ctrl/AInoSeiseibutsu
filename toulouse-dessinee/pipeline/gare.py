"""マタビオ駅（1905 年）の正面: 中央の時計・左右 6 間ずつの大窓・22 の紋章・両端の塔。位置と高さは点群と 360°写真から測った物"""
import math, numpy as np, shapely, shapely.geometry as sg, shapely.affinity as sa
from outils import *
A0, B0 = (1119.9, 1392.6), (1133.7, 1308.6); CEL = (575000, 6280250); SOLZ = 15.7
PIERRE, CLAIR, ZINC, ARD, CADRE, VITRE, JOINT = (200, 187, 166), (208, 196, 175), (142, 147, 150), (84, 86, 92), (134, 134, 122), (62, 70, 76), (184, 172, 154)
D_ = A_(B0) - A0; D_ = D_ / np.hypot(*D_); N_ = A_([D_[1], -D_[0]]); C_ = (A_(A0) + B0) / 2
PAV = [((1102.6, 1402.3), (1104.6, 1390.6)), ((1119.6, 1305.7), (1121.8, 1293.3))]          # 両端の塔の正面（北、南）
def tu(p): q = A_(p, float)[..., :2] - C_; return q @ D_, q @ N_                # 横（南が正）, 外（西が正）
def _pav(t, u): return ((np.abs(t) > 41.2) & (np.abs(t) < 57.5) & (u > 3.5) & (u < 16.9))
def efface_toit(c):
    t, u = tu(c); z = c[:, 2]
    return ((np.abs(t) < 43) & (u > -1.) & (u < 7) & (z < 21.5) & (z > 17.5)) | ((np.abs(t) < 9.2) & (u > -10.2) & (u < 1) & (z > 32.9)) | (_pav(t, u) & (z > 32.95)) | ((np.abs(t) < 42.8) & (u > -1.15) & (u < 1) & (z > 32.2))
def efface_mur(c, w0, m, rid):
    t, u = tu(m); n = w0['n'] @ N_
    if abs(t) > 58 or u > 17.5 or u < -11: return False
    if rid == 104500: return True                                               # ガラスのひさしの箱
    if n > .7: return (abs(t) < 42.6 and u > -3.2) or (abs(t) < 9.2 and c['z1'] > 33) or (abs(t) > 41 and u > 12)
    if abs(t) < 9.4 and c['z1'] > 36.2: return True
    return abs(t) > 41 and u > -.5 and abs(n) < .5 and (c['z1'] > 32 and (abs(abs(t) - 42.4) < 1.6 or abs(t) > 53 or c['z1'] > 37)) or (abs(t) > 41 and u > 2.5 and c['z1'] > 33.5)

ECU = [(62, 84, 124), (176, 154, 86), (146, 62, 58), (86, 112, 90), (214, 210, 198), (74, 74, 80)]
def paire(P, t, zs=28.2, zh=30.45, n=2, e=.94, w=.58):
    """上の階の 2 連（3 連）窓と、間の持ち送りつきの柱"""
    X = [t + e * (2 * i - n + 1) for i in range(n)]
    for x in X:
        h = sg.box(x - w, zs, x + w, zh); P.croisee(h, -.28, VITRE, (196, 192, 180), 2, [zs + .95], .08); P.joue(list(h.exterior.coords)[::-1], -.28, 0, 'lisse', PIERRE)
        P.qd(x - w, x + w, zs + .05, zs + .85, -.06, 'fer2', FER, [[0, 0], [2 * w, 0], [2 * w, 1], [0, 1]], False)
    for a, b in zip(X[:-1], X[1:]): m = (a + b) / 2; P.bt(m - .2, m + .2, zs - .2, zh, 0, .09, 'lisse', CLAIR, False); P.bt(m - .26, m + .26, zh - .62, zh - .05, 0, .30, 'lisse', CLAIR); P.bosse(m, zh - .78, .2, .2, .02, .2, CLAIR, 6, 2)
    P.bt(X[0] - w - .14, X[-1] + w + .14, zs - .16, zs, 0, .16, 'lisse', CLAIR, False)
def trou(P, t, zs=28.2, zh=30.45, n=2, e=.94, w=.58): return [sg.box(x - w, zs, x + w, zh) for x in [t + e * (2 * i - n + 1) for i in range(n)]]
def grande(P, h, zb, zt, nx=4, porte_=True):
    """下の階の大きな弓形の窓: 鉄の横帯・こまかい桟・入口の扉"""
    b = h.bounds; P.croisee(h, -.5, VITRE, CADRE, nx, [(zt - 1.95, zt - 1.3), 19.7, 20.5, zt - 2.6], .09); P.joue(list(h.exterior.coords)[::-1], -.5, 0, 'pierre', PIERRE, loin=False); w = b[2] - b[0]
    P.bt(b[0], b[2], zt - 1.98, zt - 1.28, -.5, -.34, 'lisse', CADRE, True, bot=False); P.bt(b[0], b[2], 19.55, 20.45, -.5, -.3, 'lisse', CADRE); m = (b[0] + b[2]) / 2
    if porte_: P.bt(b[0], m - w * .26, zb, zb + 1.05, -.5, -.42, 'bois', CADRE, False); P.bt(m + w * .26, b[2], zb, zb + 1.05, -.5, -.42, 'bois', CADRE, False); P.bt(m - w * .26, m + w * .26, zb + 2.5, zb + 2.62, -.5, -.36, 'metal', CADRE, False); [P.bt(x - .05, x + .05, zb, zb + 2.55, -.5, -.38, 'metal', CADRE, False) for x in (m - w * .26, m, m + w * .26)]
def cle(P, t, z, h=.85):  # かなめ石
    P.bt(t - .24, t + .24, z - .15, z + h, 0, .16, 'lisse', CLAIR)
def etage(P, t0, t1):
    """階の境の太い帯と、上の大きな軒"""
    P.bt(t0, t1, 26.75, 27.0, 0, .08, 'lisse', CLAIR, False); P.bt(t0, t1, 27.25, 27.5, 0, .22, 'lisse', CLAIR); P.bt(t0, t1, 27.5, 27.72, 0, .34, 'lisse', CLAIR, False)
    P.bt(t0, t1, 30.62, 30.8, 0, .10, 'lisse', CLAIR, False); P.corniche(t0, t1, 31.5, [(0, .18, .18), (.42, .62, .62), (.62, .82, .72), (.82, .96, .80)], 'lisse', CLAIR, .62); P.bt(t0, t1, 32.46, 33.05, 0, .30, 'lisse', CLAIR)
def mur(P, t0, t1, trous, z0=12.4, z1=32.5):
    P.pl(sg.box(t0, z0, t1, z1).difference(shapely.unary_union(trous)) if trous else sg.box(t0, z0, t1, z1), 0, 'pierre', PIERRE, True)

def dessine(G, sky, Face, M, X, Y):
    if (X, Y) != CEL: return
    P = Plan(G, sky, Face, M, A0, B0, -float(np.hypot(*(A_(B0) - A0))) / 2); H = P.t1; PAS = 5.46; AX = [e * (11.7 + PAS * k) for e in (-1, 1) for k in range(6)]; AC = [-4.62, 0, 4.62]
    G1 = [porte(x - 1.8, x + 1.8, SOLZ, 25.1, 25.75) for x in AX]; G2 = [porte(x - 1.62, x + 1.62, SOLZ, 25.1, 25.75) for x in AC]; mur(P, -H, H, G1 + G2 + sum((trou(P, x) for x in AX + AC), []))
    for x, h in zip(AX + AC, G1 + G2): grande(P, h, SOLZ, 25.75); paire(P, x); cle(P, x, 25.75)
    for x, h in zip(AX + AC, G1 + G2): b = h.bounds; E = porte(b[0] - .28, b[2] + .28, 25.0, 25.12, 26.02).difference(h); P.pl(E, .09, 'lisse', CLAIR, True); P.joue(list(E.exterior.coords)[1:-1], 0, .09, 'lisse', CLAIR)
    bords = sorted([(h.bounds[0], h.bounds[2]) for h in G1 + G2]); L = [(-H, bords[0][0])] + [(a[1], b[0]) for a, b in zip(bords[:-1], bords[1:])] + [(bords[-1][1], H)]
    for a, b in L: P.bt(a, b, 24.15, 24.3, 0, .10, 'lisse', CLAIR, False); P.bt(a, b, 24.55, 24.8, 0, .17, 'lisse', CLAIR); P.bt(a, b, 24.8, 24.98, 0, .10, 'lisse', CLAIR, False); P.bt(a, b, SOLZ - 1, SOLZ + 1.15, 0, .12, 'pierre', JOINT)       # 柱の帯と腰石
    etage(P, -H, H); [P.bt(x - .32, x + .32, SOLZ, 32.4, 0, .10, 'pierre', PIERRE, True) for x in (-8.55, 8.55)]; [P.bt(x - .07, x + .07, SOLZ, 31.4, .10, .24, 'metal', (196, 192, 182), False) for x in (-8.95, 8.95)]                        # 雨どい
    bl = [e * (11.7 + PAS * (k + .5)) for e in (-1, 1) for k in range(5)] + [-7.15, 7.15]
    for i, x in enumerate(sorted(bl)): P.blason(x, 29.35, 1.45, 1.9, 0, CLAIR, ECU[i * 5 % 6], ECU[(i * 5 + 3) % 6])
    P.texte('CHEMINS DE FER DU MIDI', 0, 30.92, .42, .3, 0, .05, (150, 142, 128), .3, gras=.16)
    # ---- 屋根裏の階: スレートの斜面・丸い小窓
    for a, b in ((-H, -8.5), (8.5, H)):
        P.add([[a, 33.0, -.55], [b, 33.0, -.55], [b, 35.55, -1.15], [a, 35.55, -1.15]], (0, .25, 1), 'ardoise', ARD); P.bt(a, b, 35.5, 35.95, -1.6, -.85, 'lisse', (168, 152, 132)); P.bt(a, b, 35.95, 36.08, -1.8, -.72, 'zinc', ZINC)
    for x in AX: P.lucarne(x, 33.1, 34.95, .98, -1.1, -.3, CLAIR)
    for x in [e * (11.7 + PAS * (k + .5)) for e in (-1, 1) for k in range(5)]: P.bosse(x, 32.95, .34, .26, .28, .24, CLAIR, 7, 2)            # 軒のライオンの頭
    # ---- まん中: 丸みのある屋根・切れた丸い破風・大時計
    dome(P, -8.35, 8.35, -9.4, -.35, [(0, 33.0), (.05, 34.2), (.3, 35.5), (.85, 36.9), (1.65, 38.1), (2.6, 39.1), (3.0, 39.45)], 39.45, 41.0)
    R = 14.08; zc = 32.75 - math.sqrt(R * R - 9.1 ** 2); ar = lambda r, x0, x1, n=9: [(x, zc + math.sqrt(r * r - x * x)) for x in np.linspace(x0, x1, n)]
    for e in (-1, 1):
        I_, O_ = ar(R - .5, e * 8.75, e * 2.0), ar(R + .12, e * 9.35, e * 2.0); T_ = sg.Polygon([(e * 8.9, 32.5), *I_, (e * 2.0, 32.5)]); P.pl(T_, .02, 'pierre', PIERRE); B_ = sg.Polygon(O_ + I_[::-1]); P.pl(B_, .62, 'lisse', CLAIR); P.joue(list(B_.exterior.coords), -.3, .62, 'lisse', CLAIR, 1., True)
        for (x0, z0), (x1, z1) in zip(O_[:-1], O_[1:]): P.add([[x0, z0, -.6], [x1, z1, -.6], [x1, z1, .66], [x0, z0, .66]], (e * .3, 1, 0), 'zinc', ZINC)
        for x, z in ar(R - .62, e * 8.3, e * 2.5, 12): P.bt(x - .13, x + .13, z - .16, z + .1, 0, .46, 'lisse', CLAIR, False)
        P.disque(e * 3.75, 33.75, .62, .28, 'lisse', CLAIR, 16, .46, False); [P.trait(e * 3.75, 33.75, e * 3.75 + .55 * math.cos(a), 33.75 + .55 * math.sin(a), .09, .05, .26, 'lisse', CLAIR) for a in np.arange(0, 6.2, math.pi / 4)]; P.bosse(e * 3.75, 33.75, .18, .18, .1, .28, CLAIR, 6, 2)      # つばさのある車輪（鉄道のしるし）
        for k, (x, z, a, b) in enumerate(((2.75, 33.3, .5, .55), (2.9, 34.4, .45, .5), (4.7, 33.3, .6, .42), (5.0, 33.9, .55, .32), (5.7, 33.15, .55, .36), (6.5, 33.0, .5, .24), (7.2, 32.85, .4, .16), (3.9, 32.95, .8, .25), (4.3, 34.55, .5, .2))): P.bosse(e * x, z, a, b, .03, .30, tuple(int(v * (.96 - .03 * (k % 3))) for v in CLAIR), 7, 2)
    P.bt(-2.05, 2.05, 32.5, 36.85, -1.2, .42, 'pierre', PIERRE); [P.bt(e * 1.85 - .28, e * 1.85 + .28, 32.5, 36.6, .42, .56, 'lisse', CLAIR) for e in (-1, 1)]; P.bt(-2.3, 2.3, 32.48, 32.95, 0, .74, 'lisse', CLAIR)
    for e in (-1, 1): P.add([[e * 2.05, 32.6, .3], [e * 2.75, 32.6, .3], [e * 2.3, 34.4, .3], [e * 2.05, 36.4, .3]], (0, 0, 1), 'lisse', CLAIR); P.bosse(e * 2.45, 33.1, .4, .5, .25, .3, CLAIR, 7, 2)
    for z0, z1, o in ((36.75, 36.95, .62), (36.95, 37.15, .8), (37.15, 37.3, .95)): P.bt(-2.1 - o * .45, 2.1 + o * .45, z0, z1, -1.2, o, 'lisse', CLAIR)
    F_ = arc(-2.45, 2.45, 37.3, 38.45, 12); P.pl(sg.Polygon([*F_]), .55, 'pierre', PIERRE); E_ = sg.Polygon([*F_, *[(x * .86, 37.3 + (z - 37.3) * .74) for x, z in F_[::-1]]]); P.pl(E_, .92, 'lisse', CLAIR); P.joue(list(E_.exterior.coords), .5, .92, 'lisse', CLAIR, 1.); [P.add([[*p, -1.6], [*q, -1.6], [*q, .95], [*p, .95]], ((p[0] + q[0]) / 2 * .5, 1, 0), 'zinc', ZINC) for p, q in zip(F_[:-1], F_[1:])]
    ZH = 34.6; P.disque(0, ZH, 1.72, .52, 'lisse', CLAIR, 28, 1.30); P.joue([(1.72 * math.cos(a), ZH + 1.72 * math.sin(a)) for a in np.linspace(0, 2 * math.pi, 25)][::-1], .42, .52, 'lisse', CLAIR); P.disque(0, ZH, 1.34, .46, 'lisse', (206, 222, 220), 28); P.disque(0, ZH, .78, .47, 'lisse', (188, 208, 208), 20, .74, False)
    for k in range(12): a = math.pi * k / 6; P.trait(1.0 * math.sin(a), ZH + 1.0 * math.cos(a), 1.22 * math.sin(a), ZH + 1.22 * math.cos(a), .11 if k % 3 else .17, .46, .48, 'lisse', (40, 44, 52), k % 3 == 0)
    for a, l, w in ((math.radians(315), .68, .12), (math.radians(60), 1.05, .08)): P.trait(-.15 * math.sin(a), ZH - .15 * math.cos(a), l * math.sin(a), ZH + l * math.cos(a), w, .48, .51, 'lisse', (26, 28, 34), True)       # 10 時 10 分ごろ
    for x, z, a, b in ((0, 36.45, .55, .3), (-.75, 36.3, .45, .24), (.75, 36.3, .45, .24), (-1.3, 36.0, .25, .3), (1.3, 36.0, .25, .3), (0, 32.85, .3, .22)): P.bosse(x, z, a, b, .45, .30, CLAIR, 7, 2)
    # ---- ガラスのひさし（鉄の骨組み）
    gr = (118, 128, 122); dep = 3.6
    for z, n_, c_ in ((20.35, 1, (150, 164, 162)), (20.33, -1, (122, 134, 132))): P.add([[-H + .3, z, 0], [H - .3, z, 0], [H - .3, z - .25, dep], [-H + .3, z - .25, dep]], (0, n_, .06 * n_), 'lisse', c_)
    P.bt(-H + .3, H - .3, 19.85, 20.25, dep - .14, dep, 'metal', gr); P.bt(-H + .3, H - .3, 20.2, 20.42, 0, .12, 'metal', gr, False)
    for x in np.arange(-H + .5, H - .3, 1.365): P.bt(x - .035, x + .035, 19.9, 20.3, 0, dep, 'metal', gr, False, top=False)
    for a, b in L: x = (a + b) / 2; P.trait(x, 19.9, x, 18.2, .12, 0, .14, 'metal', gr); P.add([[x, 18.3, .05], [x, 18.45, .05], [x, 19.95, dep * .8], [x, 19.75, dep * .8]], (1, 0, 0), 'metal', gr, False); P.add([[x, 18.3, .05], [x, 18.45, .05], [x, 19.95, dep * .8], [x, 19.75, dep * .8]], (-1, 0, 0), 'metal', gr, False)
    P.texte('TOULOUSE MATABIAU', 0, 20.45, .95, .62, dep - .35, dep - .2, (244, 244, 244), .38, True, .17); P.bt(11.6, 13.4, 20.45, 21.45, dep - .4, dep - .1, 'lisse', (170, 24, 70)); P.texte('SNCF', 12.5, 20.72, .44, .26, dep - .1, dep - .07, (250, 250, 250), .34, False, .2)
    # ---- 両端の塔
    for i, (a, b) in enumerate(PAV): pavillon(G, sky, Face, M, a, b, i)

def dome(P, t0, t1, o0, o1, prof, zc, zt, c=ARD):
    """スレートの丸みのある屋根と、上の小さな軒・亜鉛の屋根・先かざり"""
    P.dome4(t0, t1, o0, o1, prof, 'ardoise', c, (150, 152, 156)); k = prof[-1][0]; a, b, e, f = t0 + k, t1 - k, o0 + k, o1 - k; P.dome4(a - .1, b + .1, e - .1, f + .1, [(0, zc - .15), (0, zc + .3)], 'lisse', (176, 160, 140)); P.dome4(a - .5, b + .5, e - .5, f + .5, [(0, zc + .3), (0, zc + .55)], 'lisse', (150, 138, 122)); m = min(b - a, f - e) / 2 + .5
    P.dome4(a - .5, b + .5, e - .5, f + .5, [(0, zc + .55), (m - .02, zt)], 'zinc', ZINC); P.add([[a - .5, zc + .3, f + .5], [b + .5, zc + .3, f + .5], [b + .5, zc + .3, e - .5], [a - .5, zc + .3, e - .5]], (0, -1, 0), 'lisse', (130, 118, 104)); t, o = (a + b) / 2, (e + f) / 2
    for z, r, h in ((zt, .30, .35), (zt + .35, .2, .5), (zt + .85, .05, 1.5)): P.dome4(t - r, t + r, o - r, o + r, [(0, z - .1), (r * .35, z + h)], 'lisse', ZINC)

def pavillon(G, sky, Face, M, a, b, i):
    P = Plan(G, sky, Face, M, a, b, -math.dist(a, b) / 2); H = P.t1; zs = SOLZ; h = porte(-2.35, 2.35, zs, 24.7, 25.6); T3 = trou(P, 0, 28.35, 30.6, 3, 1.72 / 2 * 1.0, .5)
    mur(P, -H, H, [h] + T3); grande(P, h, zs, 25.6, 4); paire(P, 0, 28.35, 30.6, 3, .86, .5); cle(P, 0, 25.6, 1.0); P.bosse(0, 26.2, .3, .4, .14, .16, CLAIR); E = porte(-2.7, 2.7, 24.6, 24.72, 25.95).difference(h); P.pl(E, .1, 'lisse', CLAIR)
    for p, q in ((-H, -2.7), (2.7, H)): P.bt(p, q, 24.1, 24.28, 0, .1, 'lisse', CLAIR, False); P.bt(p, q, 24.55, 24.85, 0, .18, 'lisse', CLAIR)
    for p, q in ((-H, -2.35), (2.35, H)): P.bt(p, q, zs - 1, zs + 1.15, 0, .12, 'pierre', JOINT)
    for e in (-1, 1): P.blason(e * 3.75, 29.5, 1.5, 2.0, 0, CLAIR, ECU[(i * 2 + (e > 0)) % 6], ECU[(i + 3) % 6]); P.bt(e * (H - .35) - .35, e * (H - .35) + .35, zs, 31.5, 0, .1, 'pierre', PIERRE)
    etage(P, -H, H); P.texte('TOULOUSE', 0, 30.98, .4, .3, 0, .05, (150, 142, 128), .5, gras=.17)
    dome(P, -H + .35, H - .35, -10.2, -.35, [(0, 32.9), (.04, 34.1), (.25, 35.5), (.7, 36.9), (1.45, 38.2), (2.3, 39.2), (2.6, 39.5)], 39.5, 40.95)
    P.lucarne(0, 33.3, 35.5, 1.3, -1.7, -.1, CLAIR, fronton='fronton'); [P.bosse(e * 3.9 + x, z, a_, b_, -.1, .4, CLAIR, 7, 2) for e in (-1, 1) for x, z, a_, b_ in ((0, 33.6, .5, .55), (-.55, 33.3, .4, .35), (.55, 33.3, .4, .35), (0, 34.2, .28, .25))]
    for x, z in ((-1.7, 37.7), (1.7, 37.7)): P.disque(x, z, .24, -1.25, 'lisse', CLAIR, 12, 0, False); P.disque(x, z, .15, -1.24, 'lisse', (50, 50, 56), 10, 0, False)
    # 横の面: 中庭がわ（窓あり）と外がわ
    d, n = P.d, P.n; L = 15.6; pa, pb = A_(a), A_(b)
    for cote in (-1, 1):                                                        # -1 = 正面の左（北）の横, 1 = 右（南）の横
        cour = (cote > 0) == (i == 0); l = L if cour else 11.
        q0, q1 = (pb, pb - n * l) if cote > 0 else (pa - n * l, pa); S = Plan(G, sky, Face, M, q0, q1, 0 if cote > 0 else -l); s = 1 if cote > 0 else -1          # t = 0 が正面のかど
        if cour: g1 = porte(min(s * 9.3, s * 12.3), max(s * 9.3, s * 12.3), zs, 25.1, 25.75); g2 = sg.box(min(s * 4., s * 4.7), 20.2, max(s * 4., s * 4.7), 25.); X_ = [s * 4.4, s * 9.9]; B2 = [s * 1.6, s * 7.15, s * 12.65]
        else: g1 = None; g2 = sg.box(min(s * 4.9, s * 6.1), 19.5, max(s * 4.9, s * 6.1), 25.); X_ = [s * 5.5]; B2 = [s * 2.5, s * 8.5]
        mur(S, S.t0, S.t1, [g for g in (g1, g2) if g is not None] + sum((trou(S, x) for x in X_), [])); etage(S, S.t0, S.t1); S.croisee(g2, -.35, VITRE, CADRE, 2, [21.5, 23.2], .07); S.joue(list(g2.exterior.coords)[::-1], -.35, 0, 'pierre', PIERRE)
        if g1 is not None: grande(S, g1, zs, 25.75, 3)
        for x in X_: paire(S, x)
        for k, x in enumerate(B2): S.blason(x, 29.35, 1.45, 1.9, 0, CLAIR, ECU[(k + i * 3 + 1) % 6], ECU[(k + i) % 6])
        S.bt(S.t0, S.t1, zs - 1, zs + 1.15, 0, .12, 'pierre', JOINT)
        S.lucarne(s * 5.3, 33.3, 35.5, 1.3, -1.7, -.1, CLAIR, fronton='fronton')
