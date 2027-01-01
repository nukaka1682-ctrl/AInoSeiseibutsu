"""アル・オー・グラン（昔の穀物市場、六角形の音楽堂）: れんがのアーチの列・丸石とれんがの壁・かどの小さな塔・入口の 2 つの棟"""
import math, numpy as np, shapely, shapely.geometry as sg, shapely.affinity as sa
from outils import *
RID = 101501; CEL = (575000, 6279000); ZS = 16.65
BR, BR2, ENDUIT, PIER, NOIR, BLEU, BOISB = (172, 108, 80), (158, 98, 72), (204, 184, 152), (206, 196, 176), (34, 34, 40), (36, 52, 72), (206, 202, 192)
GAL = (200, 190, 180)
MAIN = [((1154.8, 82.7), (1168.4, 68.0), 5), ((1173.7, 66.7), (1192.4, 70.7), 5), ((1200.8, 98.0), (1187.5, 112.8), 5), ((1182.6, 114.2), (1162.6, 110.0), 5), ((1158.1, 102.1), (1155.2, 91.5), 3)]
TOURS = [[(1168.4, 68.0), (1167.4, 64.3), (1172.4, 62.9), (1173.7, 66.7)], [(1192.4, 70.7), (1195.0, 68.3), (1198.4, 71.2), (1196.6, 74.4)], [(1204.9, 93.0), (1205.3, 93.5), (1204.5, 98.9), (1200.8, 98.0)], [(1187.5, 112.8), (1188.4, 116.0), (1183.7, 117.7), (1182.6, 114.2)]]
AILES = [[(1155.2, 91.5), (1147.7, 93.8), (1145.1, 85.8), (1154.8, 82.7)], [(1162.6, 110.0), (1153.2, 113.1), (1150.8, 104.5), (1158.1, 102.1)]]
def efface_toit(c): return np.zeros(len(c), bool)
def efface_mur(c, w0, m, rid):
    if rid != RID: return False
    b = w0['vis'].bounds
    if 1196.5 < m[0] and 72.5 < m[1] < 93.2: return False                          # 東の低い建物はそのまま
    return b[1] < 17 and b[3] < 28.6

def fenetre(P, t, z0, z1, w, c=BR, arc_=False, o=-.2, volet=False):
    h = porte(t - w / 2, t + w / 2, z0, z1 - w / 2, z1) if arc_ else sg.box(t - w / 2, z0, t + w / 2, z1); e = .2; E = porte(t - w / 2 - e, t + w / 2 + e, z0 - .02, z1 - w / 2, z1 + e) if arc_ else sg.box(t - w / 2 - e, z0 - .02, t + w / 2 + e, z1 + .3)
    P.pl(E.difference(h), .05, 'brique', c, True); P.joue(list(E.exterior.coords), 0, .05, 'lisse', c); P.joue(list(h.exterior.coords), o, .05, 'lisse', c)
    P.croisee(h, o, (64, 72, 80), BOISB, 2 if w > .8 else 1, [z0 + (z1 - z0) * .68] if w > .8 else [], .07); P.bt(t - w / 2 - .12, t + w / 2 + .12, z0 - .14, z0, 0, .12, 'lisse', PIER if arc_ else c, False); return h
def grand(P, n, z1):
    L = P.L; pas = L / n; X = [pas * (k + .5) for k in range(n)]; r = min(1.36, pas * .36); zc = 21.05; H = [porte(x - r, x + r, ZS - .5, zc, zc + r) for x in X]; U = [pas / 2 * (k + .5) for k in range(2 * n)]; F = [porte(u - .24, u + .24, 24.95, 25.85, 26.09) for u in U]
    bas = sg.box(0, 15.4, L, 23.3).difference(shapely.unary_union(H)); P.pl(bas, 0, 'enduit', ENDUIT); P.pl(sg.box(0, 23.3, L, z1).difference(shapely.unary_union(F)), 0, 'galets', GAL); [fenetre(P, u, 24.95, 26.09, .48, BR, True) for u in U]
    for k, (x, h) in enumerate(zip(X, H)):
        R = porte(x - r - .42, x + r + .42, ZS - .5, zc, zc + r + .42).difference(h); P.pl(R, .10, 'brique', BR); P.joue(list(porte(x - r - .42, x + r + .42, ZS, zc, zc + r + .42).exterior.coords), 0, .10, 'lisse', BR); P.joue(list(h.exterior.coords), -.45, .10, 'brique', BR2, loin=False)
        for a in np.linspace(.12, math.pi - .12, 13): P.trait(x + (r + .04) * math.cos(a), zc + (r + .04) * math.sin(a), x + (r + .40) * math.cos(a), zc + (r + .40) * math.sin(a), .03, .10, .115, 'lisse', (214, 176, 142))       # アーチの目地
        for e in (-1, 1): P.bt(x + e * (r + .21) - .25, x + e * (r + .21) + .25, zc - .22, zc, 0, .16, 'lisse', BR2, False)
        P.croisee(h, -.42, BLEU if n == 3 else NOIR, (70, 76, 84), 4, [zc, 18.9], .06); P.bt(x - .04, x + .04, ZS, 18.9, -.42, -.34, 'metal', (70, 76, 84), False)
    for k in range(n + 1):                                                       # 控え壁: 上がななめ
        x = min(max(pas * k, .45), L - .45); w = .44; P.bt(x - w, x + w, ZS - .6, 22.0, 0, .62, 'brique', BR); P.bt(x - w - .06, x + w + .06, ZS - .6, ZS + .32, 0, .72, 'lisse', ENDUIT); P.add([[x - w, 22.0, .66], [x + w, 22.0, .66], [x + w, 22.75, .02], [x - w, 22.75, .02]], (0, .6, .7), 'lisse', (134, 112, 96)); [P.add([[x + e * w, 22.0, 0], [x + e * w, 22.0, .62], [x + e * w, 22.75, 0]], (e, 0, 0), 'brique', BR) for e in (-1, 1)]
    P.bt(0, L, 23.0, 23.22, 0, .10, 'brique', BR); P.bt(0, L, 23.22, 23.4, 0, .18, 'lisse', BR2); P.bt(0, L, 24.05, 24.17, 0, .05, 'lisse', BR, False); P.bt(0, L, 24.72, 24.82, 0, .07, 'lisse', BR, False)
    P.bt(0, L, z1 - .62, z1 - .3, 0, .06, 'brique', BR); P.bt(0, L, z1 - .3, z1 - .12, 0, .16, 'lisse', BR2); P.bt(0, L, z1 - .12, z1 + .03, 0, .28, 'lisse', BR)
def chaine(P, t, e, z0, z1, w=.75):
    """かどの、れんがの柱（長い・短いの石積み風）と、石の柱頭"""
    a, b = (t, t + w) if e > 0 else (t - w, t); P.bt(a, b, z0, z1, 0, .09, 'brique', BR)
def tour(P, zt, pignon):
    L = P.L; h = []; z2 = 22.9
    if L > 2.6: h = [(L / 2, 19.3, 21.6, .85), (L / 2, 23.7, 24.75, .7)]
    T = sg.Polygon([(0, 15.4), (L, 15.4), (L, zt), (L / 2, zt + pignon), (0, zt)]); P.pl(T.difference(shapely.unary_union([sg.box(t - w / 2, a, t + w / 2, b) for t, a, b, w in h])) if h else T, 0, 'galets', GAL)
    for t, a, b, w in h: fenetre(P, t, a, b, w)
    P.bt(0, L, 15.4, ZS + 1.3, 0, .14, 'lisse', ENDUIT); P.bt(0, L, ZS + 1.3, ZS + 1.55, 0, .10, 'brique', BR, False)
    if L > 1.4: chaine(P, 0, 1, ZS + 1.3, zt); chaine(P, L, -1, ZS + 1.3, zt)
    P.bt(0, L, z2, z2 + .25, 0, .12, 'brique', BR); P.bt(0, L, z2 + .25, z2 + .4, 0, .2, 'lisse', BR2)
    if not pignon: P.bt(0, L, zt - .5, zt - .2, 0, .1, 'brique', BR); P.bt(0, L, zt - .2, zt + .02, 0, .24, 'lisse', BR2)
    else: bord(P, L, zt, pignon)
def bord(P, L, zt, dz):
    for a, b in ((0, L / 2), (L, L / 2)): P.trait(a, zt + .0, b, zt + dz, .34, 0, .26, 'lisse', BR2, True)
def aile(P, zt, pignon):
    """入口の両がわの棟: 下 2 階は丸石、3 階はれんが、正面は三角の切妻"""
    L = P.L; n = max(1, round(L / 3.7)); X = [L * (k + .5) / n for k in range(n)]; W = [(x, a, b) for x in X for a, b in ((17.75, 19.5), (20.45, 22.2), (24.1, 25.85))]; w = .95; T = sg.box(0, 15.4, L, 22.95); V = sg.Polygon([(0, 22.95), (L, 22.95), (L, zt), (L / 2, zt + pignon), (0, zt)]); O = shapely.unary_union([sg.box(x - w / 2, a, x + w / 2, b) for x, a, b in W])
    P.pl(T.difference(O), 0, 'galets', GAL); P.pl(V.difference(O), 0, 'brique', BR)
    for x, a, b in W: fenetre(P, x, a, b, w); P.qd(x - w / 2, x + w / 2, a + .05, a + .8, .02, 'fer2', FER, [[0, 0], [w, 0], [w, 1], [0, 1]], False) if a > 20 else None
    P.bt(0, L, 15.4, ZS + .95, 0, .14, 'lisse', ENDUIT); chaine(P, 0, 1, ZS + .95, zt - .3); chaine(P, L, -1, ZS + .95, zt - .3)
    for t, e in ((0, 1), (L, -1)): a, b = (t, t + .8) if e > 0 else (t - .8, t); P.bt(a, b, 22.3, 22.7, 0, .15, 'lisse', PIER)
    for z in (19.95, 22.72): P.bt(0, L, z, z + .22, 0, .08, 'brique', BR2); P.bt(0, L, z + .22, z + .36, 0, .18, 'lisse', BR2, z > 22)
    P.bt(0, L, zt - .25, zt, 0, .26, 'lisse', BR2)
    if pignon: bord(P, L, zt + .05, pignon); P.bt(L / 2 - .5, L / 2 + .5, zt + .22, zt + .22 + pignon * .5, 0, .1, 'lisse', PIER); P.bosse(L / 2, zt + .25 + pignon * .25, .36, .36, .1, .14, PIER, 8, 2)

def dessine(G, sky, Face, M, X, Y):
    if (X, Y) != CEL: return
    for a, b, n in MAIN: grand(Plan(G, sky, Face, M, a, b), n, 26.88)
    for T in TOURS:
        for i, (a, b) in enumerate(zip(T[:-1], T[1:])): tour(Plan(G, sky, Face, M, a, b), 25.25, .95 if i == 1 else 0)
    for T in AILES:
        for i, (a, b) in enumerate(zip(T[:-1], T[1:])): aile(Plan(G, sky, Face, M, a, b), 26.65, 1.5 if i == 1 else 0)
