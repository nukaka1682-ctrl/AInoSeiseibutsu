"""正面を組み立てる道具: 壁に穴をあけ、窓・飾り・紋章・時計・文字・丸みのある屋根を、本物の寸法で描く。写真は貼らない"""
import math, numpy as np, shapely, shapely.geometry as sg
from monuments import tri, polys, porte, arc
A_ = np.array
BLANC, GRIS_, PLOMB, FER = (226, 220, 206), (150, 150, 146), (128, 132, 132), (52, 54, 56)
# 1 画ずつの文字（横 0〜1、縦 0〜1）
ALPHA = dict(A=[(0, 0, .5, 1), (.5, 1, 1, 0), (.2, .36, .8, .36)], B=[(0, 0, 0, 1), (0, 1, .75, 1), (.75, 1, .85, .78), (.85, .78, .7, .54), (.7, .54, 0, .54), (.7, .54, 1, .3), (1, .3, .85, 0), (.85, 0, 0, 0)], C=[(1, .82, .72, 1), (.72, 1, .28, 1), (.28, 1, 0, .72), (0, .72, 0, .28), (0, .28, .28, 0), (.28, 0, .72, 0), (.72, 0, 1, .18)], D=[(0, 0, 0, 1), (0, 1, .62, 1), (.62, 1, 1, .68), (1, .68, 1, .32), (1, .32, .62, 0), (.62, 0, 0, 0)], E=[(0, 0, 0, 1), (0, 1, .9, 1), (0, .52, .75, .52), (0, 0, .9, 0)], F=[(0, 0, 0, 1), (0, 1, .9, 1), (0, .52, .7, .52)], G=[(1, .82, .72, 1), (.72, 1, .28, 1), (.28, 1, 0, .72), (0, .72, 0, .28), (0, .28, .28, 0), (.28, 0, 1, 0), (1, 0, 1, .46), (1, .46, .6, .46)], H=[(0, 0, 0, 1), (1, 0, 1, 1), (0, .52, 1, .52)], I=[(.5, 0, .5, 1)], J=[(.8, 1, .8, .25), (.8, .25, .5, 0), (.5, 0, .1, .15)], L=[(0, 1, 0, 0), (0, 0, .9, 0)], M=[(0, 0, .08, 1), (.08, 1, .5, .2), (.5, .2, .92, 1), (.92, 1, 1, 0)], N=[(0, 0, 0, 1), (0, 1, 1, 0), (1, 0, 1, 1)], O=[(.28, 1, .72, 1), (.72, 1, 1, .7), (1, .7, 1, .3), (1, .3, .72, 0), (.72, 0, .28, 0), (.28, 0, 0, .3), (0, .3, 0, .7), (0, .7, .28, 1)], P=[(0, 0, 0, 1), (0, 1, .75, 1), (.75, 1, 1, .76), (1, .76, .75, .48), (.75, .48, 0, .48)], R=[(0, 0, 0, 1), (0, 1, .75, 1), (.75, 1, 1, .76), (1, .76, .75, .48), (.75, .48, 0, .48), (.5, .48, 1, 0)], S=[(.95, .84, .7, 1), (.7, 1, .25, 1), (.25, 1, .03, .76), (.03, .76, .25, .55), (.25, .55, .75, .45), (.75, .45, .97, .24), (.97, .24, .75, 0), (.75, 0, .25, 0), (.25, 0, .02, .18)], T=[(.5, 0, .5, 1), (0, 1, 1, 1)], U=[(0, 1, 0, .28), (0, .28, .28, 0), (.28, 0, .72, 0), (.72, 0, 1, .28), (1, .28, 1, 1)], V=[(0, 1, .5, 0), (.5, 0, 1, 1)], X=[(0, 0, 1, 1), (0, 1, 1, 0)], Y=[(0, 1, .5, .5), (1, 1, .5, .5), (.5, .5, .5, 0)], Z=[(0, 1, 1, 1), (1, 1, 0, 0), (0, 0, 1, 0)])
ALPHA['Q'] = ALPHA['O'] + [(.6, .3, 1, 0)]

class Plan:
    """正面 1 枚の座標: a → b は外から見て左 → 右。t = 横（m、t0 が a の所の値）、z = 高さ、o = 外へ出る量"""
    def __init__(s, G, sky, Face, M, a, b, t0=0.):
        a, b = A_(a, float), A_(b, float); s.L = float(np.hypot(*(b - a))); s.d = (b - a) / s.L; s.n = A_([s.d[1], -s.d[0]]); s.G, s.sky, s.M, s.a = G, sky, M, a; s.s0 = float(a @ s.d) - t0; s.c = float(a @ s.n); s.Face = Face; s.lum = {}; s.t0, s.t1 = t0, t0 + s.L
    def f(s, t): return s.Face(s.d, s.n, s.c, s.s0 + t)
    def p(s, t, z, o): t, z, o = np.broadcast_arrays(A_(t, float), z, o); q = (t + s.s0)[..., None] * s.d + (s.c + o)[..., None] * s.n; return np.concatenate([q, z[..., None]], -1)
    def v(s, e): return A_([*(s.d * e[0] + s.n * e[2]), e[1]])                  # 向き (横, 上, 外) → 世界
    def al(s, t, z):
        k = round(float(t) / 1.5), round(float(z) / 2)
        if k not in s.lum: s.lum[k] = float(np.mean(s.sky(s.p([k[0] * 1.5], k[1] * 2., .3), np.r_[s.n, 0])))
        return s.lum[k]
    def bt(s, t0, t1, z0, z1, o0, o1, m, c, loin=True, bot=True, top=True, k=1., uv=None):      # 箱
        f = s.f((t0 + t1) / 2); g = s.G(s.p((t0 + t1) / 2, z0, 0)[:2]); x = s.al((t0 + t1) / 2, (z0 + z1) / 2) * k; q = s.s0; f.box(g[0], q + t0, z0, q + t1, z1, o0, o1, s.M[m], c, bot, top, x, uv)
        if loin: f.box(g[2], q + t0, z0, q + t1, z1, max(o0, 0), max(o1, .02), s.M[m], c, False, top, x, uv)
    def qd(s, t0, t1, z0, z1, o, m, c, uv=None, loin=True, k=1.):                # 四角
        f = s.f((t0 + t1) / 2); g = s.G(s.p((t0 + t1) / 2, z0, 0)[:2]); x = s.al((t0 + t1) / 2, (z0 + z1) / 2) * k; q = s.s0; f.quad(g[0], q + t0, z0, q + t1, z1, o, s.M[m], c, uv, x)
        if loin: f.quad(g[2], q + t0, z0, q + t1, z1, max(o, .04), s.M[m], c, uv, x)
    def pl(s, poly, o, m, c, loin=True, pas=20., k=1., near=True):                          # 多角形（横, 高さ）
        x0, _, x1, _ = poly.bounds; n = max(1, math.ceil((x1 - x0) / pas)); e = np.linspace(x0, x1, n + 1)
        for a, b in zip(e[:-1], e[1:]):
            for q in polys(poly.intersection(sg.box(a, -99, b, 99)) if n > 1 else poly):
                V, I = tri(q); f = s.Face(s.d, s.n, s.c + o, s.s0 + (a + b) / 2); g = s.G(s.p((a + b) / 2, 0, 0)[:2]); x = A_([s.al(*w) for w in V]) * k; W = V + [s.s0, 0]
                for h in ((g[0],) if near else ()) + ((g[2],) if loin else ()): h.mur(f, W, I, s.M[m], c, x)
    def add(s, P, n, k, c, loin=True, a=None, uv=None):
        """座標 (横, 高さ, 外) の四角・多角形（凸）を 1 枚。n = 向き（同じ座標系）か None"""
        P = A_(P, float); Q = s.p(P[:, 0], P[:, 1], P[:, 2]); N = np.cross(P[1] - P[0], P[2] - P[0]) if n is None else A_(n, float); N = N / max(np.linalg.norm(N, axis=-1).max() if N.ndim > 1 else np.linalg.norm(N), 1e-9); W = A_([s.v(e) for e in N]) if N.ndim > 1 else s.v(N)
        n0 = W.mean(0) if W.ndim > 1 else W; I = A_([[0, i, i + 1] for i in range(1, len(P) - 1)])
        if np.cross(Q[1] - Q[0], Q[2] - Q[0]) @ n0 < 0: I = I[:, ::-1]
        if uv is None: u = Q[1] - Q[0]; u = u / max(np.linalg.norm(u), 1e-9); w = np.cross(n0, u); uv = np.c_[Q @ u % 24 if 0 else (Q - Q[0]) @ u, (Q - Q[0]) @ w]
        g = s.G(Q.mean(0)[:2]); x = s.al(P[:, 0].mean(), P[:, 1].mean()) if a is None else a
        for h in (g[0], g[2]) if loin else (g[0],): h.add(Q, W, uv, s.M[k], c, I, x)
    def trait(s, t0, z0, t1, z1, w, o0, o1, m, c, loin=False):                   # ななめの棒
        p, q = A_([t0, z0], float), A_([t1, z1], float); d = (q - p) / max(np.linalg.norm(q - p), 1e-6); n = A_([-d[1], d[0]]) * w / 2; R = [p - n, q - n, q + n, p + n]; s.add([[*r, o1] for r in R], (0, 0, 1), m, c, loin)
        if o1 - o0 > .03:
            for i in range(4): j = (i + 1) % 4; e = R[j] - R[i]; s.add([[*R[i], o0], [*R[j], o0], [*R[j], o1], [*R[i], o1]], (e[1], -e[0], 0), m, c, loin)
    def texte(s, mot, t, z, h, w, o0, o1, c, esp=.34, loin=False, gras=.13):                # 文字（t = 中央）
        L = sum((.3 if ch == 'I' else .5 if ch == ' ' else 1) * w + esp * w for ch in mot) - esp * w; x = t - L / 2
        for ch in mot:
            b = (.3 if ch == 'I' else .5 if ch == ' ' else 1) * w
            for a in ALPHA.get(ch, []): s.trait(x + a[0] * b, z + a[1] * h, x + a[2] * b, z + a[3] * h, h * gras, o0, o1, 'lisse', c, loin)
            x += b + esp * w
    def disque(s, t, z, r, o, m, c, n=24, r0=0., loin=True, k=1.):
        a = np.linspace(0, 2 * math.pi, n + 1)[:-1]; P = sg.Polygon(np.c_[t + r * np.cos(a), z + r * np.sin(a)]); P = P.difference(sg.Polygon(np.c_[t + r0 * np.cos(a), z + r0 * np.sin(a)])) if r0 else P; s.pl(P, o, m, c, loin, k=k)
    def bosse(s, t, z, rt, rz, o, ro, c, k=7, l=3):                               # ふくらみ（彫刻・飾りのかたまり）
        for j in range(l):
            e0, e1 = j / l * math.pi / 2, (j + 1) / l * math.pi / 2
            for i in range(k):
                a0, a1 = 2 * math.pi * i / k, 2 * math.pi * (i + 1) / k; q = lambda a, e: (A_([math.cos(a) * math.cos(e), math.sin(a) * math.cos(e), math.sin(e)])); N = [q(a0, e0), q(a1, e0), q(a1, e1), q(a0, e1)][:3 if j == l - 1 else 4]; s.add([[t + n[0] * rt, z + n[1] * rz, o + n[2] * ro] for n in N], N, 'lisse', c, False)
    def joue(s, L, o0, o1, m, c, k=.85, loin=False):                              # 穴のふちの厚み。L = 穴の線（左まわり）
        C = A_(L).mean(0)
        for p, q in zip(L[:-1], L[1:]):
            e = A_(q) - p; n = A_([-e[1], e[0]]); n = n if n @ (C - p) > 0 else -n
            if np.hypot(*e) > .01: s.add([[*p, o1], [*q, o1], [*q, o0], [*p, o0]], (*n, 0), m, c, loin, s.al(p[0], p[1]) * k)
    def croisee(s, h, o, vitre, cadre, nx, zs=(), e=.07, k=.8, mat='lisse'):
        """穴 h（多角形）に、ガラスと桟。nx = たての区切りの数、zs = 横の桟の高さ [(下, 上) か z]"""
        b = h.bounds; s.pl(h, o, mat, vitre, True, k=k); T = np.linspace(b[0], b[2], nx + 1); f = lambda g: s.pl(g.intersection(h), o + .05, 'metal', cadre, False, k=.95); q = [sg.box(t - e / 2, b[1], t + e / 2, b[3]) for t in T[1:-1]] + [sg.box(b[0], *(z if np.ndim(z) else (z - e / 2, z + e / 2))[:1], b[2], (z if np.ndim(z) else (z - e / 2, z + e / 2))[1]) for z in zs] + [h.difference(h.buffer(-e, join_style='mitre'))]; f(shapely.unary_union(q))
    def corniche(s, t0, t1, z, prof, m, c, mod=0., loin=True):
        """軒: prof = [(下, 上, 出)]、mod = 持ち送りの間隔"""
        for z0, z1, o in prof: s.bt(t0 - o * .7, t1 + o * .7, z + z0, z + z1, 0, o, m, c, loin)
        if mod:
            n = round((t1 - t0) / mod); o = max(p[2] for p in prof); zb = min(p[0] for p in prof if p[2] > o * .8)
            for i in range(n + 1): x = t0 + (t1 - t0) * i / n; s.bt(x - .11, x + .11, z + zb - .22, z + zb, 0, o * .78, m, c, False, top=False)
    def blason(s, t, z, w, h, o, c, ecu, motif=(226, 200, 90)):
        """紋章: 台の板・巻き飾り・盾・かんむり"""
        s.bt(t - w * .62, t + w * .62, z - h * .62, z + h * .66, o, o + .05, 'lisse', c, False); E = lambda k: sg.Polygon([(t - w * .30 * k, z + h * .30 * k), (t + w * .30 * k, z + h * .30 * k), (t + w * .30 * k, z - h * .12 * k), (t + w * .20 * k, z - h * .28 * k), (t, z - h * .38 * k), (t - w * .20 * k, z - h * .28 * k), (t - w * .30 * k, z - h * .12 * k)])
        s.pl(E(1.42), o + .14, 'lisse', c, False); s.joue(list(E(1.42).exterior.coords), o, o + .14, 'lisse', c, .9); s.pl(E(1.), o + .15, 'lisse', ecu, True); s.pl(E(.42), o + .16, 'lisse', motif, False)
        for e in (-1, 1): [s.bosse(t + e * w * x, z + h * y, w * .13, h * .13, o + .04, .16, c, 6, 2) for x, y in ((.46, .30), (.48, -.05), (.34, -.34))]
        s.bt(t - w * .30, t + w * .30, z + h * .44, z + h * .54, o, o + .2, 'lisse', c, False); [s.bosse(t + x * w, z + h * .58, w * .10, h * .09, o + .05, .15, c, 6, 2) for x in (-.24, 0, .24)]; s.bosse(t, z - h * .54, w * .15, h * .12, o + .03, .15, c, 6, 2)
    def dome4(s, t0, t1, o0, o1, prof, k, c, arete=None, faces='fdgb'):
        """四角い土台の、丸みのある屋根。prof = [(内へ入る量, 高さ)]。arete = かどの帯の色"""
        pr = A_(prof, float); d = np.diff(pr, axis=0); nn = np.c_[d[:, 1], d[:, 0]]; nn /= np.linalg.norm(nn, axis=1)[:, None]; l = np.r_[0, np.cumsum(np.hypot(*d.T))]; C = lambda i: [(t0 + pr[i, 0], o1 - pr[i, 0]), (t1 - pr[i, 0], o1 - pr[i, 0]), (t1 - pr[i, 0], o0 + pr[i, 0]), (t0 + pr[i, 0], o0 + pr[i, 0])]; D = dict(f=(0, 1, (0, 1)), d=(1, 2, (1, 0)), b=(2, 3, (0, -1)), g=(3, 0, (-1, 0)))
        for j in range(len(d)):
            lis = [(nn[j] + (nn[j + e] if 0 <= j + e < len(d) and nn[j] @ nn[j + e] > .9 else nn[j])) for e in (-1, 1)]; A, B = C(j), C(j + 1); z0, z1 = pr[j, 1], pr[j + 1, 1]
            for q in faces:
                a, b, h = D[q]; N = [(h[0] * e[0], e[1], h[1] * e[0]) for e in (lis[0], lis[0], lis[1], lis[1])]; w0, w1 = math.dist(A[a], A[b]), math.dist(B[a], B[b]); s.add([[A[a][0], z0, A[a][1]], [A[b][0], z0, A[b][1]], [B[b][0], z1, B[b][1]], [B[a][0], z1, B[a][1]]], N, k, c, True, 1., [[-w0 / 2, l[j]], [w0 / 2, l[j]], [w1 / 2, l[j + 1]], [-w1 / 2, l[j + 1]]])
            if arete is not None:
                for i, (e, h) in enumerate(((-1, 1), (1, 1), (1, -1), (-1, -1))):
                    w = .13; u = .05; P0, P1 = A[i], B[i]; s.add([[P0[0] - e * w + e * u, z0, P0[1] + h * u], [P0[0] + e * u, z0, P0[1] - h * w + h * u], [P1[0] + e * u, z1, P1[1] - h * w + h * u], [P1[0] - e * w + e * u, z1, P1[1] + h * u]], (e * lis[0][0], lis[0][1] * 1.4, h * lis[0][0]), 'lisse', arete, False, 1.)
    def lucarne(s, t, z0, z1, w, o0, o1, c, vitre=(70, 78, 88), fronton='arc', cadre=(206, 200, 188), toit=(104, 106, 112)):
        """屋根の小窓: ガラス・両わき・かざりの屋根"""
        h = porte(t - w / 2, t + w / 2, z0, z1 - w * .42, z1) if fronton == 'arc' else sg.box(t - w / 2, z0, t + w / 2, z1); E = porte(t - w * .84, t + w * .84, z0 - .08, z1 - w * .2, z1 + w * .36) if fronton == 'arc' else sg.box(t - w * .84, z0 - .08, t + w * .84, z1 + .28); s.pl(E.difference(h), o1, 'lisse', c, True); s.croisee(h, o1 - .14, vitre, cadre, 2, [z0 + (z1 - z0) * .55], .06); L = list(E.exterior.coords); s.joue([p for p in L], o0, o1, 'lisse', c, 1.02)
        for p, q in zip(L[:-1], L[1:]):
            e = A_(q) - p; n = A_([-e[1], e[0]]); n = n if n @ (A_(E.centroid.coords[0]) - p) < 0 else -n
            if n[1] > -.01 or abs(e[0]) < .02: s.add([[*p, o0], [*q, o0], [*q, o1], [*p, o1]], (*n, 0), 'lisse', toit if n[1] > .05 else c, True)
        if fronton != 'arc': s.bt(t - w, t + w, z1 + .28, z1 + .42, o0, o1 + .12, 'lisse', c); R = porte(t - w, t + w, z1 + .42, z1 + .43, z1 + .42 + w * .42); s.pl(R, o1 + .06, 'lisse', c); s.joue(list(R.exterior.coords), o0, o1 + .12, 'lisse', c, 1.); [s.add([[*p, o0], [*q, o0], [*q, o1 + .12], [*p, o1 + .12]], (p[1] - q[1] if 0 else (p[0] + q[0]) / 2 - t, .6, 0), 'lisse', toit) for p, q in zip(arc(t - w, t + w, z1 + .43, z1 + .42 + w * .42)[:-1], arc(t - w, t + w, z1 + .43, z1 + .42 + w * .42)[1:])]
