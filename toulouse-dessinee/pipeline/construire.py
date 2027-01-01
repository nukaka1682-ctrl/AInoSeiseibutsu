"""写真を使わない街: 壁に本物の位置の窓・扉・店を切り抜き、枠・よろい戸・まぐさ・バルコニーなどを立体の部品で付けて、125 m のタイルごとに書き出す。
形（建物の外周・高さ・屋根・軒・地面・縁石）は前の版の測量データ、窓の位置と壁の色は ouvertures.py の測定値を使う。
使い方: python3 construire.py <並列> X,Y …   → d3/web/t{i}_{j}.bin（gzip。JSON の見出し + 配列）"""
import sys, os, json, math, pickle, gzip, hashlib, zlib
for k in ('OMP_NUM_THREADS', 'OPENBLAS_NUM_THREADS'): os.environ.setdefault(k, '1')
W = os.environ['WORK']; sys.path.insert(0, W + '/dev/pipeline')
import numba, numpy as np, cv2, shapely, shapely.geometry as sg, shapely.affinity, mapbox_earcut as ec
from common import *
import fmt
from code_ import Cmd
import monuments as MO, ponts as PO, oeuvres as OE, sols as SO, metro as MTO, reperes as RE, parois as FA, terre as TER
OD = os.environ.get('SORTIE', W + '/d3/web'); TS = 125
# ---- 模様の番号（web/js/motifs.js と同じ）
M = dict(enduit=0, brique=1, pierre=2, lisse=3, tuile=4, ardoise=5, zinc=6, plat=7, beton=8, route=9, trottoir=10, pave=11, dalle=12, pavage=13, sable=14, herbe=15, galet=16, bois=17, volet=18, fen=19, fen2=20, fenmod=21, vitrine=22, porte=23, porte2=24, rideau=25, fer=26, fer2=27, metal=28, feuille=29, ecorce=30, enseigne=31, eau=32, granit=33, galets=34, sol=63, brique2=35, fen1=36, fen1i=37, fen22=38, fen4=39)
TR = lambda *c: np.array(c, float)
STONE, CREAM, IRON = TR(206, 194, 172), TR(222, 212, 192), TR(38, 42, 46)

class Geo:
    """三角形の入れ物。p (x, y, z) m・n 法線・uv m・m 模様・c 色・a 明るさ（くぼみは暗い）"""
    def __init__(s): s.P, s.N, s.U, s.M, s.C, s.I, s.n = [], [], [], [], [], [], 0
    def add(s, P, N, U, m, c, I, a=1.):
        k = len(P); P = np.asarray(P, float); N = np.broadcast_to(np.asarray(N, float), (k, 3)); s.P.append(P); s.N.append(N); s.U.append(np.asarray(U, float)); s.M.append(np.full(k, m)); s.C.append(np.c_[np.broadcast_to(np.asarray(c, float), (k, 3)), np.broadcast_to(np.asarray(a, float) * 255, (k,))]); s.I.append(np.asarray(I).reshape(-1, 3) + s.n); s.n += k
    def out(s):
        if not s.n: return None
        return [np.concatenate(x) for x in (s.P, s.N, s.U, s.M, s.C, s.I)]

QI = np.array([[0, 1, 2], [0, 2, 3]])
class Face:
    """壁の 1 面の上の座標（s = 外から見て右、z = 高さ、o = 外へ出る量）"""
    def __init__(s, d, n, c, t0): s.d, s.n, s.c, s.t0 = np.r_[d, 0], np.r_[n, 0], c, t0
    def p(s, t, z, o): t, z, o = np.broadcast_arrays(np.asarray(t, float), z, o); return np.outer(t, s.d) + np.outer(s.c + o, s.n) + np.outer(z, [0, 0, 1])
    def quad(s, g, t0, z0, t1, z1, o, m, c, uv=None, a=1.):
        if isinstance(g, Cmd): g.cmd(s, 0, t0, z0, t1, z1, o, o, m, c, a, uv); return
        g.add(s.p([t0, t1, t1, t0], [z0, z0, z1, z1], o), s.n, [[t0, z0], [t1, z0], [t1, z1], [t0, z1]] if uv is None else uv, m, c, QI, a)
    def box(s, g, t0, z0, t1, z1, o0, o1, m, c, bot=True, top=True, a=1., uvf=None):
        """壁から出っぱる箱（裏の面はなし）"""
        if isinstance(g, Cmd): g.cmd(s, 1 | bot * 4 | top * 8, t0, z0, t1, z1, o0, o1, m, c, a, uvf); return
        s.quad(g, t0, z0, t1, z1, o1, m, c, uvf, a); dd = o1 - o0
        for t, sg_ in ((t0, -1), (t1, 1)):
            P = s.p([t, t, t, t], [z0, z0, z1, z1], [o0, o1, o1, o0] if sg_ < 0 else [o1, o0, o0, o1]); g.add(P, s.d * sg_, [[0, z0], [dd, z0], [dd, z1], [0, z1]], m, c, QI, a * .92)
        if top: g.add(s.p([t0, t1, t1, t0], z1, [o1, o1, o0, o0]), [0, 0, 1], [[t0, 0], [t1, 0], [t1, dd], [t0, dd]], m, c, QI, a)
        if bot: g.add(s.p([t0, t1, t1, t0], z0, [o0, o0, o1, o1]), [0, 0, -1], [[t0, 0], [t1, 0], [t1, dd], [t0, dd]], m, c, QI, a * .7)

def polys(g): return [p for p in getattr(g, 'geoms', [g]) if p.geom_type == 'Polygon' and p.area > .01]
def earcut(p):
    R = [np.array(r.coords)[:-1] for r in [p.exterior, *p.interiors]]; V = np.concatenate(R); I = ec.triangulate_float64(V, np.cumsum([len(r) for r in R]).astype(np.uint32)).reshape(-1, 3); e = V[I]; f = (e[:, 1, 0] - e[:, 0, 0]) * (e[:, 2, 1] - e[:, 0, 1]) - (e[:, 2, 0] - e[:, 0, 0]) * (e[:, 1, 1] - e[:, 0, 1]); I[f < 0] = I[f < 0][:, ::-1]; return V, I
def rnd(*k): return zlib.crc32(repr(k).encode()) / 2 ** 32
def hsv(c): return cv2.cvtColor(np.uint8([[c]]), cv2.COLOR_RGB2HSV)[0, 0].astype(float)

# ---------------------------------------------------------------- 空の見え方（通りの暗さ）
@numba.njit(cache=True)
def ciel(h, R, x, y, z, D, x0, y0):
    n = h.shape[0]; o = np.zeros(len(x))
    for k in range(len(x)):
        for d in range(len(D)):
            m = 0.
            for r in R: i = min(max(int(x[k] + D[d, 0] * r - x0), 0), n - 1); j = min(max(int(y[k] + D[d, 1] * r - y0), 0), n - 1); m = max(m, (h[j, i] - z[k]) / r)
            o[k] += 1 - m / math.sqrt(1 + m * m)
        o[k] /= max(len(D), 1)
    return o

class Sky:
    """建物の高さの図（1 m）から、点ごとに空の見える割合を出す"""
    def __init__(s, B, X, Y, m=60):
        s.x0, s.y0, n = X - E0 - m, Y - N0 - m, 250 + 2 * m; s.n = n; s.h = np.full((n, n), -99, np.float32)
        for b in B:
            for t in b['T']:
                if abs((t[1, 0] - t[0, 0]) * (t[2, 1] - t[0, 1]) - (t[1, 1] - t[0, 1]) * (t[2, 0] - t[0, 0])) < .3: continue
                q = ((t[:, :2] - [s.x0, s.y0]) * 16).astype(np.int32)
                if q.max() < 0 or q.min() > n * 16: continue
                tmp = np.zeros((1, 1)); x0, y0 = np.maximum(t[:, :2].min(0) - [s.x0, s.y0], 0).astype(int); x1, y1 = np.minimum(t[:, :2].max(0) - [s.x0, s.y0] + 2, n).astype(int)
                if x1 <= x0 or y1 <= y0: continue
                mk = np.zeros((y1 - y0, x1 - x0), np.uint8); cv2.fillConvexPoly(mk, q - np.array([x0, y0]) * 16 - 8, 1, shift=4); r = s.h[y0:y1, x0:x1]; r[mk > 0] = np.maximum(r[mk > 0], t[:, 2].mean())
        s.D = [(math.cos(a), math.sin(a)) for a in np.arange(16) * math.pi / 8]; s.R = np.array([2, 4, 6.5, 10, 15, 22, 32, 46.])
    def at(s, x, y, z, D):
        x = np.ascontiguousarray(x, np.float64).ravel(); k = len(x); return ciel(s.h, s.R, x, np.ascontiguousarray(y, np.float64).ravel(), np.ascontiguousarray(np.broadcast_to(np.asarray(z, np.float64), (k,))), np.array(D, np.float64).reshape(-1, 2), float(s.x0), float(s.y0))
    def wall(s, P, n):
        D = [d for d in s.D if d[0] * n[0] + d[1] * n[1] > .3]; return .5 + .5 * np.clip(s.at(P[:, 0], P[:, 1], P[:, 2], D), 0, 1)

# ---------------------------------------------------------------- 地面の区画の図
def bande(g, e, x0, y1):
    """縁石の線にそって、車道側は路面、歩道側は歩道の模様にそろえる（ふちのぎざぎざを消す）。(x0, y1) = 図の左上（m）"""
    px = lambda p: (np.array([(p[0] - x0) * 4, (y1 - p[1]) * 4]) * 16).astype(np.int32); rt = M['route']
    L = [v for v in np.unique(g) if v in (M['trottoir'], M['pave'], M['dalle'], M['pavage'], M['beton'])]
    for route in (False, True):
        mk = np.zeros(g.shape, np.uint8)
        for p, q, n in e: k = n * (-.8 if route else .8); cv2.fillConvexPoly(mk, np.array([px(p), px(q), px(q + k), px(p + k)]), 1, shift=4)
        if route: g[(mk > 0)] = rt
        else:
            w = (mk > 0) & (g == rt)
            if w.any() and L: S_ = np.stack([cv2.blur((g == v).astype(np.float32), (41, 41)) for v in L]); g[w] = np.array(L)[S_.argmax(0)][w]
    return g

RT = []
def chaussee(x0, y1, n):
    """道の線と幅から作った車道の図（0.25 m、n×n、左上 = (x0, y1)）"""
    if not RT:
        J = json.load(open(W + '/out/game/v2/city.json')); q = J['n']; G = []
        for a in J['e']:
            p = [[q[a[0] * 2], q[a[0] * 2 + 1]]]
            for i in range(8, len(a) - 1, 2): p.append([p[-1][0] + a[i], p[-1][1] + a[i + 1]])
            p.append([q[a[1] * 2], q[a[1] * 2 + 1]])
            if a[3] in (1, 2, 3): G.append(shapely.LineString(np.array(p) / 10.).buffer(max(a[4], 30) / 20., cap_style='flat'))
        RT.extend([G, shapely.STRtree(G)])
    c = np.zeros((n, n), np.uint8)
    for i in RT[1].query(sg.box(x0, y1 - n / 4, x0 + n / 4, y1)):
        for p in polys(RT[0][i]): cv2.fillPoly(c, [np.int32((np.array(r.coords) - [x0, y1]) * [4, -4] * 16) for r in [p.exterior, *p.interiors]], 1, shift=4)
    return c

def sol_simple(X, Y):
    """地面の種類の図がない升: 道の線と幅から車道を、点群の反射の強さから芝を決める"""
    c = chaussee(X - E0, Y - N0 + 250, 1000); g = np.where(c > 0, M['route'], M['trottoir']).astype(np.uint8); q = f'{W}/out/ras/{X // 1000}_{Y // 1000}_int.png'
    if os.path.exists(q):
        a = cv2.imread(q); s = a.shape[0] // 1000; u, v = (X % 1000) * s, (Y % 1000) * s; a = a[a.shape[0] - v - 250 * s:a.shape[0] - v, u:u + 250 * s]; w = (a[..., 1] > 20).astype(np.float32); f = cv2.GaussianBlur((a[..., 0] > 118).astype(np.float32) * w, (0, 0), 4) / np.maximum(cv2.GaussianBlur(w, (0, 0), 4), .05); g[(cv2.resize(f, (1000, 1000)) > .55) & (c == 0)] = M['herbe']
    u = np.unique(g)
    for _ in range(4): g = TER.vote(g, u, 3.)
    return g

TN = {'route': (.142, .136, .130), 'trottoir': (.205, .178, .164), 'pave': (.27, .245, .22), 'dalle': (.255, .222, .192), 'pavage': (.25, .185, .152), 'sable': (.235, .198, .150), 'herbe': (.078, .094, .040), 'galet': (.34, .29, .24), 'bois': (.150, .128, .112), 'beton': (.31, .293, .268)}
def ground_map(t, sk, foot, e=()):
    """0.25 m の升目ごとの 区画の番号・空の見え方（B = 空, R = 番号）と、区画の一覧 [[模様, 向き, r, g, b]…]"""
    n, H = TS * 4, TER.H; x0, y0 = t[0] * TS, t[1] * TS; s = np.s_[H:-H, H:-H]; r = TER.types(t, M, chaussee(x0 - H / 4, y0 + TS + H / 4, n + 2 * H) > 0); nom = {v: k for k, v in M.items()}
    if r is None:
        X, Y = int((x0 + E0) // 250 * 250), int((y0 + N0) // 250 * 250); g = sol_simple(X, Y); i0, j0 = int(x0 + E0 - X) * 4, int(y0 + N0 - Y) * 4; g = SO.carte(t, g[1000 - j0 - n:1000 - j0, i0:i0 + n], M); u = np.unique(g); z = np.searchsorted(u, g).astype(np.uint8); P = [[int(v), 0, *TN[nom[v]]] for v in u]
    else:
        g, d, LAB, out = r; g = bande(g, e, x0 - H / 4, y0 + TS + H / 4); g, d = SO.alsace(x0 - H / 4, y0 + TS + H / 4, g, d, M); q = SO.carte(t, g[s], M); fx = np.zeros(g.shape, bool); fx[s] = q != g[s]; g[s] = q
        for v in np.unique(g[fx]): LAB[fx & (g == v)] = TER.vers_lab(TN[nom[v]])
        z, P = TER.zones(g, d, LAB, M, out, fx); z = z[s]
    z, P = SO.capitole(t, z, P, M)                                            # 広場の石の格子と十字（図は 0.125 m になる）
    x, y = np.meshgrid(np.arange(TS) + .5 + x0, np.arange(TS)[::-1] + .5 + y0); h = foot['z'](x.ravel(), y.ravel()); a = sk.at(x.ravel(), y.ravel(), h + .2, sk.D).reshape(TS, TS); a = cv2.resize(cv2.GaussianBlur(np.float32(a), (0, 0), 1.), (n, n))
    X, Y = int((x0 + E0) // 250 * 250), int((y0 + N0) // 250 * 250); i0, j0 = int(x0 + E0 - X) * 4, int(y0 + N0 - Y) * 4; f = foot['m'][1000 - j0 - n:1000 - j0, i0:i0 + n]; near = cv2.GaussianBlur(f.astype(np.float32), (0, 0), 2.6); a = np.clip(a, 0, 1) * (1 - .55 * np.clip(near * 1.6, 0, 1))
    if len(z) != n: a = cv2.resize(a, z.shape[::-1])
    return np.dstack([(np.clip(a, 0, 1) * 255).astype(np.uint8), np.zeros(z.shape, np.uint8), z.astype(np.uint8)]), P

ROOF = dict(tuile=(150, 108, 90), ardoise=(88, 88, 92), zinc=(146, 152, 156), plat=(150, 146, 138))
def roofs(T, t, B, tree, G, Gn, sk):
    """屋根・軒（前の版で点群から作った形）に、模様と色を付ける"""
    O = np.array([t[0] * TS, t[1] * TS, 0.])
    for k in ('r', 'e'):
        g = T.get(k)
        if not g: continue
        P = fmt.undelta(g['p'], 3) / 100. + O; I = fmt.unhwm(g['i']); Q = P[I]; n = np.cross(Q[:, 1] - Q[:, 0], Q[:, 2] - Q[:, 0]); a = np.linalg.norm(n, axis=1); ok = (a > 1e-3) & ~(OE.efface_toit(Q.mean(1)) | SO.efface(Q.mean(1))); Q, n = Q[ok], n[ok] / a[ok, None]; c = Q.mean(1); ix = tree.query(shapely.points(c[:, :2]), predicate='within'); bi = np.full(len(Q), -1); bi[ix[0]] = ix[1]
        kk = fmt.undelta(g['k'], 1)[I][ok, 0, 0] if 'k' in g else np.zeros(len(Q), int)
        if k == 'e':
            near = tree.query_nearest(shapely.points(c[:, :2]), max_distance=2.); bi[near[0]] = near[1]
        for q, nn, b, kc in zip(Q, n, bi, kk):
            at = B[b]['rec']['attr'] if b >= 0 else {}; code = str(at.get('toit') or '')[:1]; s = nn[2]; r = rnd(B[b]['rec']['id'], 'r') if b >= 0 else .5
            m = 'plat' if s > .992 and k != 'e' else 'ardoise' if code == '2' or (0 <= s < .55 and k == 'r') else 'zinc' if code == '3' else 'tuile' if code in ('1', '', '0') or k == 'e' else 'plat'
            if k == 'd': m = 'beton'
            col = np.array(ROOF.get(m, (150, 146, 138)), float) * (.88 + .24 * r) * np.array([1, .97 + .08 * rnd(b, 2), .94 + .14 * rnd(b, 3)]); mm = M[m]; al = .55 + .45 * np.clip(sk.at(q[:, 0], q[:, 1], q[:, 2] + .1, sk.D), 0, 1)
            if k == 'e' and s < .25: mm = M['lisse']; col = np.array([196, 176, 150.]) if s > -.5 else np.array([170, 128, 100.]); al = al * (.8 if s < -.5 else 1)
            h = np.array([-nn[1], nn[0], 0]); l = np.linalg.norm(h); h = h / l if l > .05 else np.array([1., 0, 0]); u = np.cross(nn, h); (Gn if k == 'e' and s < .25 else G).add(q, nn, np.c_[q @ h, q @ u], mm, col, [[0, 1, 2]], al)

def sol_h(T, h):
    """高さの格子を、見えている地面の三角形に合わせる（河岸などで、格子だけが下の段を指している所がある）"""
    P = fmt.undelta(T['t']['p'], 3) / 100.; Q = P[fmt.unhwm(T['t']['i']).reshape(-1, 3)]; n = h.shape[0]; m = np.full_like(h, -999.)
    D = (Q[:, 1, 0] - Q[:, 0, 0]) * (Q[:, 2, 1] - Q[:, 0, 1]) - (Q[:, 2, 0] - Q[:, 0, 0]) * (Q[:, 1, 1] - Q[:, 0, 1]); k = (np.abs(D) > .02) & (Q[:, :, 2].max(1) - Q[:, :, 2].min(1) < 1.5) & (Q[:, :, 2].min(1) > -20)
    for q, d in zip(Q[k], D[k]):
        x = np.arange(max(0, math.ceil(q[:, 0].min() - .01)), min(n - 1, math.floor(q[:, 0].max() + .01)) + 1); y = np.arange(max(0, math.ceil(q[:, 1].min() - .01)), min(n - 1, math.floor(q[:, 1].max() + .01)) + 1)
        if not len(x) or not len(y): continue
        X, Y = np.meshgrid(x, y); b = ((X - q[0, 0]) * (q[2, 1] - q[0, 1]) - (q[2, 0] - q[0, 0]) * (Y - q[0, 1])) / d; c = ((q[1, 0] - q[0, 0]) * (Y - q[0, 1]) - (X - q[0, 0]) * (q[1, 1] - q[0, 1])) / d; ok = (b > -.01) & (c > -.01) & (b + c < 1.01)
        if ok.any(): z = q[0, 2] + b * (q[1, 2] - q[0, 2]) + c * (q[2, 2] - q[0, 2]); m[Y[ok], X[ok]] = np.maximum(m[Y[ok], X[ok]], z[ok])
    bad = (m > -900) & (m > h + .6); h = np.where(bad, m, h); vide = h < -1.5                # 高さのない所（建物の中など）は、いちばん近い高さでうめる
    if vide.any() and not vide.all():
        grow = cv2.dilate(vide.astype(np.uint8), np.ones((3, 3), np.uint8)) > 0; grow = grow if not grow.all() else vide; _, lb = cv2.distanceTransformWithLabels(grow.astype(np.uint8), cv2.DIST_L2, 5, labelType=cv2.DIST_LABEL_PIXEL); v = np.zeros(lb.max() + 1); v[lb[~grow]] = h[~grow]; h = np.where(grow, v[lb], h)
    return h, int(bad.sum())

def boucher(P, I, eau, h, foot, O):
    """建物の下で地面がぬけている所（柱廊・通りぬけの下など）を、4 m の面でふさぐ"""
    c = np.zeros((500, 500), np.uint8); n = h.shape[0]; V, J = [], []
    for p, i in [(P, I)] + eau:
        for q in p[i.reshape(-1, 3)][:, :, :2]: cv2.fillConvexPoly(c, np.round(q / 25. * 16).astype(np.int32), 1, shift=4)
    K, L, S, _ = cv2.connectedComponentsWithStats((c == 0).astype(np.uint8)); petit = (c == 0) & (S[L, 4] < 120 * 16) & (L > 0)                       # 道のまん中の小さな穴もふさぐ。ただし地下鉄の階段は残す
    for q in MTO.near(O[0], O[1], O[0] + TS, O[1] + TS): cv2.fillPoly(c, [np.int32((np.array(MTO.rect(q).exterior.coords) - O) * 4)], 1); petit &= c == 0
    vide = petit | (c == 0) & (cv2.dilate(foot[::-1], np.ones((9, 9), np.uint8)) > 0); vide = cv2.morphologyEx(vide.astype(np.uint8), cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))
    def carre(x0, y0, s_):
        if not vide[y0 * 4:(y0 + s_) * 4, x0 * 4:(x0 + s_) * 4].any(): return
        x1, y1 = min(x0 + s_, n - 1), min(y0 + s_, n - 1); H = h[y0:y1 + 1, x0:x1 + 1]
        if s_ > 1 and np.ptp(H) > .5: [carre(x, y, 1) for x in range(x0, x1) for y in range(y0, y1)]; return
        if np.ptp(H) > 1.2 or H.min() < -15: return
        k = len(P) + len(V); V.extend([x * 100, y * 100, round(h[y, x] * 100) - 8] for x, y in ((x0, y0), (x1, y0), (x1, y1), (x0, y1))); J.extend([k, k + 1, k + 2, k, k + 2, k + 3])
    [carre(x, y, 4) for x in range(0, n - 1, 4) for y in range(0, n - 1, 4)]
    return (np.r_[P, np.array(V, P.dtype)], np.r_[I.reshape(-1, 3), np.array(J, I.dtype).reshape(-1, 3)]) if V else (P, I)

def dkz(dk, z, t):
    """高さ: 橋の床があればその上、なければ地面"""
    if dk is None: return z
    P = dk['p'].astype(float) / 100; x, y, h = P[:, 0] + t[0] * TS, -P[:, 2] + t[1] * TS, P[:, 1]; I = dk['i'].reshape(-1, 3); A, B, C = (np.c_[x, y, h][I[:, k]] for k in range(3)); D = (B[:, 0] - A[:, 0]) * (C[:, 1] - A[:, 1]) - (C[:, 0] - A[:, 0]) * (B[:, 1] - A[:, 1]); D[np.abs(D) < 1e-9] = 1e9
    def f(X, Y):
        o = z(X, Y).astype(float)
        for i, (u, v) in enumerate(zip(X, Y)):
            b = ((u - A[:, 0]) * (C[:, 1] - A[:, 1]) - (C[:, 0] - A[:, 0]) * (v - A[:, 1])) / D; c = ((B[:, 0] - A[:, 0]) * (v - A[:, 1]) - (u - A[:, 0]) * (B[:, 1] - A[:, 1])) / D; k = np.nonzero((b > -1e-3) & (c > -1e-3) & (b + c < 1.001))[0]
            if len(k): h_ = (A[k, 2] + b[k] * (B[k, 2] - A[k, 2]) + c[k] * (C[k, 2] - A[k, 2])).max(); o[i] = h_ if h_ > o[i] - .5 else o[i]
        return o
    return f

def bords(T, t, G):
    """橋の床のふち: 車道と歩道の段のすき間を、縁石でうめる"""
    if not T.get('d'): return []
    P = fmt.undelta(T['d']['p'], 3) / 100. + [t[0] * TS, t[1] * TS, 0]; I = fmt.unhwm(T['d']['i']).reshape(-1, 3); K = np.round(P * 50).astype(int); _, ix = np.unique(K, axis=0, return_inverse=True); J = ix.ravel()[I]; cnt = {}
    for t_, j in zip(I, J):
        for a, b in ((0, 1), (1, 2), (2, 0)): k = (min(j[a], j[b]), max(j[a], j[b])); cnt.setdefault(k, []).append((t_[a], t_[b], t_[3 - a - b]))
    R = []; mids = {}
    E = [v[0] for v in cnt.values() if len(v) == 1]; LS = [shapely.LineString([P[a], P[b]]) for a, b, _ in E]; TR = shapely.STRtree(LS); col = np.array([176, 170, 160.])
    for a, b, c in E:
        p, q, r_ = P[a], P[b], P[c]; d = (q - p)[:2]; l = np.linalg.norm(d)
        if l < .02: continue
        d = d / l; n = np.array([d[1], -d[0]])
        if (r_[:2] - p[:2]) @ n > 0: n = -n                                     # 外向き
        m_ = (p + q) / 2; near = []
        for k_ in TR.query(sg.Point(m_[:2]).buffer(.7)):
            u_ = LS[k_]; c_ = np.array(u_.interpolate(u_.project(sg.Point(m_[:2]))).coords[0]); near += [c_[2]] if .05 < abs(c_[2] - m_[2]) < .4 and (c_[:2] - m_[:2]) @ n > -.02 and np.linalg.norm(c_[:2] - m_[:2]) < .7 else []
        if len(near): R.append((p[:2], q[:2], (-n if near[0] < m_[2] else n) * 4.))                     # 向き n = 歩道の側
        o = np.r_[n * .02, 0]; w = np.r_[n * .17, 0]; G.add([p + o * 0, q, q + w - [0, 0, .004], p + w - [0, 0, .004]], [0, 0, 1], [[0, 0], [l, 0], [l, .17], [0, .17]], M['granit'], col, QI if np.cross(np.r_[q - p], np.r_[w])[2] > 0 else QI[:, ::-1], .9)
        V = np.array([p + w, q + w, q + w - [0, 0, .5], p + w - [0, 0, .5]]); G.add(V, np.r_[n, 0], [[0, 0], [l, 0], [l, .5], [0, .5]], M['granit'], col, QI if np.cross(V[1] - V[0], V[2] - V[0]) @ np.r_[n, 0] > 0 else QI[:, ::-1], .75)
    return R

def traits(X, Y, t, z, zo, ZP, kb):
    """横断歩道のしま・白線（測った位置・向き）・はめ込みの石を、四角い塗りにする"""
    P, C, I = [], [], []; x0, y0 = t[0] * TS, t[1] * TS; p = f'{W}/out/zebra/{X}_{Y}.json'
    def rect(cx, cy, a, l, w, col):
        d, n = np.array([math.cos(a), math.sin(a)]), np.array([-math.sin(a), math.cos(a)]); k = max(1, int(l / 1.6)); b = len(P)
        for q in range(k + 1):
            for e in (-1, 1): v = np.array([cx, cy]) + d * (q / k - .5) * l + n * e * w / 2; P.append([v[0], v[1], float(z(np.array([np.clip(v[0], x0, x0 + TS)]), np.array([np.clip(v[1], y0, y0 + TS)]))[0]) + .04]); C.append(col)
        for q in range(k): j = b + q * 2; I.extend([[j, j + 2, j + 1], [j + 1, j + 2, j + 3]])
    q_ = f'{W}/d3/mar/{X}_{Y}.json'; kt = shapely.STRtree(kb) if kb else None
    for m in json.load(open(q_))['b'] if os.path.exists(q_) else []:          # 測った白線（縁石の光った角は除く）
        Q = np.array(m[1:]).reshape(-1, 2); ls = shapely.LineString(Q)
        if kt is not None and np.median([min([kb[k].distance(sg.Point(u)) for k in kt.query(sg.Point(u).buffer(.6))] + [9]) for u in Q]) < .45: continue
        for u, v in zip(Q[:-1], Q[1:]):
            c_ = (u + v) / 2
            if x0 <= c_[0] < x0 + TS and y0 <= c_[1] < y0 + TS and not SO.dalles(c_): e = v - u; rect(*c_, math.atan2(e[1], e[0]), np.linalg.norm(e) + .01, m[0], [222, 220, 212])
    for c in json.load(open(p)) if os.path.exists(p) else []:
        if not (x0 <= c['c'][0] < x0 + TS and y0 <= c['c'][1] < y0 + TS): continue
        d, n = np.array([math.cos(c['a']), math.sin(c['a'])]), np.array([-math.sin(c['a']), math.cos(c['a'])])
        for u, v0, v1, k in c['s']: q = np.array(c['c']) + n * u + d * (v0 + v1) / 2; rect(*q, c['a'], v1 - v0, c['w'], [226, 224, 216])
    def teinte(x, y): k = len(zo) / TS; return np.array(ZP[zo[min(len(zo) - 1, int((y0 + TS - y) * k)), min(len(zo) - 1, int((x - x0) * k))]][2:5])
    for x, y, a, l, w, f in SO.incruste(x0, y0): rect(x, y, a, l, w, (np.clip(teinte(x, y) * f / .9, 0, 1) ** (1 / 2.2) * 255).round().astype(int).tolist())
    if not P: return None
    P = np.array(P) - [x0, y0, 0]; return dict(p=np.round(P[:, [0, 2, 1]] * [100, 100, -100]).astype(np.int16), c=np.array(C, np.uint8), i=np.array(I, np.uint16))

# ---------------------------------------------------------------- 書き出し
def packgeo(g, O, H):
    """頂点をまとめ、整数にする"""
    q = g.out()
    if q is None: return None
    P, N, U, mm, C, I = q; U = np.stack([U[:, 0], U[:, 1]], 1)
    for ax in (0, 1):                                                          # 模様のくり返し（24 m）の中に収める
        T = U[I][:, :, ax]; sh = np.floor(T.min(1) / 24) * 24; lo = np.full(len(U), np.inf); np.minimum.at(lo, I.ravel(), np.repeat(sh, 3)); U[:, ax] -= lo
    a = np.c_[np.round((P - O) * 100), np.round(N * 127), np.clip(np.round(U * 256), -32768, 32767), mm, np.clip(np.round(C), 0, 255)].astype(np.int32); u, ix = np.unique(a, axis=0, return_inverse=True); I = ix.ravel()[I]; I = I[(I[:, 0] != I[:, 1]) & (I[:, 1] != I[:, 2]) & (I[:, 0] != I[:, 2])]
    od = np.full(len(u), -1); fl = I.ravel(); _, fi = np.unique(fl, return_index=True); se = fl[np.sort(fi)]; od[se] = np.arange(len(se)); u = u[se]; I = od[I]                       # 使う順に並べる
    return dict(p=u[:, [0, 2, 1]].astype(np.int16) * np.array([1, 1, -1], np.int16), m=u[:, 8].astype(np.uint8), n=(u[:, [3, 5, 4]] * [1, 1, -1]).astype(np.int8), u=u[:, 6:8].astype(np.int16), c=u[:, 9:13].astype(np.uint8), i=I.astype(np.uint32 if len(u) > 65535 else np.uint16))

def write(path, head, arr):
    off = 0; bufs = []; head['a'] = {}
    for k, g in arr.items():
        if g is None: continue
        for q, a in g.items():
            d = a
            if q == 'i': d = a.ravel()
            b = np.ascontiguousarray(d); head['a'][f'{k}.{q}'] = [off, int(b.size), b.dtype.str[1:]]; by = (b.T if b.ndim == 2 else b).tobytes(); bufs.append(by + b'\0' * (-len(by) % 4)); off += len(bufs[-1])
    j = json.dumps(head, separators=(',', ':')).encode(); j += b' ' * (-len(j) % 4)
    with open(path, 'wb') as f: f.write(gzip.compress(len(j).to_bytes(4, 'little') + j + b''.join(bufs), 7, mtime=0))

NOMS = []
def cell(X, Y):
    import charts as CH, tours as TO
    cp = f'{W}/d3/ch/{X}_{Y}.pkl'
    if os.path.exists(cp): B, WL, C = pickle.load(open(cp, 'rb'))
    else:
        B, WL, C = CH.build(X, Y)
        if os.environ.get('GARDE'): os.makedirs(W + '/d3/ch', exist_ok=True); pickle.dump((B, WL, C), open(cp, 'wb'), 4)       # 直しの時だけ（1 升 45 MB）
    q = f'{W}/d3/rel/{X}_{Y}.json'; REL = json.load(open(q)) if os.path.exists(q) else {}; q = f'{W}/d3/coul/{X}_{Y}.json'; COUL = json.load(open(q)) if os.path.exists(q) else {}; RL = RE.relie(X, Y, C) if REL else {}; sk = Sky(B, X, Y); tree = shapely.STRtree([b['poly'] for b in B]); NO = NOMS[0] if NOMS else NOMS.append(FA.Noms()) or NOMS[0]; NO.pris = set()
    x0, y0 = (X - E0) // TS, (Y - N0) // TS; TL = {(int(x0) + i, int(y0) + j): (Cmd(Geo()), Cmd(Geo()), Cmd(Geo()), Geo()) for i in (0, 1) for j in (0, 1)}
    G = lambda p: (lambda k: TL.get(k) or TL[min(TL, key=lambda a: abs(a[0] - k[0]) + abs(a[1] - k[1]))])((int(p[0] // TS), int(p[1] // TS)))[:3]
    TT = {}                                                                     # 地面の高さ
    for t in TL:
        T = fmt.tile(W + '/out/game/v2', *t) or fmt.tile(W + '/out/game/v5', *t)
        if T is None: continue
        MO.comble(T, t); hz = T['h']; n = hz['n']; h, nb = sol_h(T, fmt.undelta(hz['d'], 1).reshape(n, n) / 100.); TT[t] = (T, h, n, nb)
    def sol(p):
        q = TT.get((int(p[0] // TS), int(p[1] // TS)))
        if q is None: return None
        v = float(cv2.remap(q[1].astype(np.float32), np.float32([[p[0] % TS]]), np.float32([[p[1] % TS]]), cv2.INTER_LINEAR)[0, 0]); return v if v > -20 else None
    PN = {i: FA.pans(RL.get(i), REL, c['len'], COUL) for i, c in enumerate(C)}; BA = FA.Batiments(B, C, PN); PORTE = {c['b'] for i, c in enumerate(C) if any(p.r['p'] or p.r['b'] for p in PN[i])}; CO = {}; MC = {}
    for i, c in enumerate(C):
        b = B[c['b']]; rec = b['rec']; w0 = max((WL[k] for k in c['walls']), key=lambda w: w['vis'].area, default=None); at = rec.get('attr', {}); src = at.get('src'); P = PN[i]; key = (rec['id'], i)
        if w0 is not None: m_ = w0['d'] * ((w0['vis'].bounds[0] + w0['vis'].bounds[2]) / 2 if not w0['vis'].is_empty else 0) + w0['n'] * w0['c']
        ouvert = w0 is not None and not w0['vis'].is_empty and c['len'] > 3 and all(len(tree.query(sg.Point(*(m_ + w0['n'] * q)), predicate='within')) == 0 for q in (2.5, 5., 8.)); c['src'] = src; c['own'] = b['own']; c['zg'] = float(rec['zg']); c['nu'] = c['egl'] = False; capi = {(574250, 6279500): MO.devant, (574000, 6279500): MO.arcade}.get((X, Y))
        if src in ('fen',) or CH.rail(b) or not b['own']: continue
        if c['base'] and src != 'civ':                                           # 壁ごとの地面: 測定票、なければ地形
            z = float(np.average([p.r['zg'] for p in P], weights=[p.s1 - p.s0 for p in P])) if P else sol(m_ + w0['n'] * 1.3) if w0 is not None else None
            if z is not None and abs(z - c['zg']) < 8 and z < c['z1'] - 1.5: c['zg'] = z
        c['H'] = c['z1'] - c['zg']; c['street'] = (bool(P) or ouvert) and c['base']; c['blind'] = not c['base'] or (not P and not ouvert and rnd(X, Y, i) < .35); vieux = FA.ancien(at, c['H']); ba = BA.de(c['b']); Z = FA.couleurs(c, P, ba, vieux); egl = at.get('use') == 'Religieux' and src != 'civ'; force = None
        if src == 'civ' and not P: force = ('pierre', np.array([182, 166, 146.])) if c['H'] < 3.2 or c['zg'] > 12 else ('brique', np.array([172, 122, 98.]))
        if egl: c['egl'] = True; force = None if sum(p.w for p in P) > 12 else ('brique', np.array([178, 116, 90.]) + 8 * (rnd(rec['id'], 'eg') - .5))
        if src != 'civ' and not P and w0 is not None and (X, Y) in ((574250, 6279500), (574000, 6279500), (574000, 6279250), (574250, 6279250)) and MO.bord(m_, w0['n']): force = 'brique', np.array([170, 116, 94.]) + 8 * (rnd(rec['id'], 'pl') - .5)
        q = MO.FRONTS.get((X, Y))
        if c['egl'] and q and np.hypot(*(m_ - q['q'])) < q['r'] and w0['n'] @ q['n'] > .8: c['egl'] = False; c['nu'] = True             # 正面は monuments.fronton
        if src != 'civ' and w0 is not None and (q_ := OE.mur(c, m_, [WL[k] for k in c['walls']], w0, rec['id'])):
            if q_[0] is None: continue                                            # oeuvres.py が描く壁
            force = q_
        if TO.face(C[i]): force, c['nu'] = ('brique', np.array([176, 112, 86.])), True          # 塔の壁: 窓や飾りは monuments.clochers
        if force: Z = [(0., c['len'], -99., 999., *force)]
        # 置く物
        if c['nu'] or src == 'civ': O = {k: [] for k in 'wdsngre'}
        elif c['egl']:
            O = FA.plan(c, P, key, vieux); d_ = [['d', *e[1:5], 1.] for e in O['d']]; D, R, _, _ = MO.eglise(c, WL, dict(o=d_), 0); O = {**{k: [] for k in 'wdsngre'}, 'd': [e for e in O['d'] if any(abs(e[1] - d[1]) < .01 for d in D)], 'w': [['w', *e[1:5], dict(egl=True, arc=.5, fm=0., fc=None, vo=None, cad=None, tr=None)] for e in R]}
        elif P: O = FA.plan(c, P, key, vieux); FA.complete(c, P, O, key)
        else: O = FA.seul(c, key, ba['cad'], ba['tr'], c['street'] and c['b'] not in PORTE); PORTE.add(c['b']) if O['d'] else None
        if w0 is not None and not OE.boutique(m_): O['s'], O['n'], O['e'] = [], [], []
        c['so'] = None if force or src == 'civ' else FA.socle(c, P, vieux); mat, col = max(Z, key=lambda q: min(q[3], c['z1']) - max(q[2], c['zg']))[4:6]; k = str(rec['id']); MC.setdefault(c['b'], (mat, col))
        if src != 'civ': CO[k] = max(CO.get(k, (0,)), (float(c['area']), *(int(v) for v in col)))
        FA.murs(c, WL, Z, O, key, G, sk.wall, Face, M, NO, not vieux, capi or (lambda w: False))
    pris = {k for c in C for k in c['walls']}                                  # どのチャートにも入らない細い壁（幅 0.6 m 以下の出っぱりなど）は、同じ色でうめる
    for k, w in enumerate(WL):
        v = w['vis']
        if k in pris or v.is_empty or w['b'] not in MC or v.area < .12 or OE.petit(w, B[w['b']]['rec']['id']) or ((X, Y) == (574250, 6279500) and MO.devant(w)) or ((X, Y) == (574000, 6279500) and MO.arcade(w)): continue
        mat, col = MC[w['b']]; q = v.bounds; f = Face(w['d'], w['n'], w['c'], (q[0] + q[2]) / 2); gn, gf, gl = G(f.p([(q[0] + q[2]) / 2], q[1], 0)[0])
        for p in polys(v.simplify(.02)): V, I = earcut(p); a = sk.wall(f.p(V[:, 0], V[:, 1], 0), w['n']); [g.mur(f, V, I, M[mat], col, a) for g in ((gn, gl) if v.area > 2 else (gn,))]
    os.makedirs(W + '/d3/col', exist_ok=True); json.dump({k: v[1:] for k, v in CO.items()}, open(f'{W}/d3/col/{X}_{Y}.json', 'w'))     # 遠くの街（fond.py）用
    if (X, Y) == (574250, 6279500): MO.capitole(G, sk.wall, Face, M)               # 市庁舎の正面
    if (X, Y) == (574000, 6279500): MO.ouest(G, sk.wall, Face, M)                  # 広場の西側のアーケード
    MO.clochers(G, sk.wall, Face, M, X, Y); OE.dessine(G, sk.wall, Face, M, X, Y); SO.dessine(G, sk.wall, Face, M, X, Y)
    if (X, Y) in ((573750, 6279000), (574000, 6279000), (573750, 6278750), (574000, 6278750)): MO.pontneuf(G, sk.wall, M, X, Y)
    if (X, Y) in MO.FRONTS: MO.fronton(G, sk.wall, Face, M, X, Y)
    foot = np.zeros((1000, 1000), np.uint8)
    for b in B:
        if b['rec'].get('attr', {}).get('src') in ('civ', 'fen'): continue
        for p in polys(b['poly']): cv2.fillPoly(foot, [np.int32(((np.array(r.coords)[:, :2] - [X - E0, Y - N0]) * [4, -4] + [0, 1000]) * 16) for r in [p.exterior, *p.interiors]], 1, shift=4)
    os.makedirs(OD, exist_ok=True); rep = []
    for t, (gn, gf, gl, gr) in TL.items():
        if t not in TT: continue
        T, h, n, nb = TT[t]; foot_ = dict(m=foot, z=lambda x, y, h=h, t=t: cv2.remap(h.astype(np.float32), np.float32(x - t[0] * TS)[None], np.float32(y - t[1] * TS)[None], cv2.INTER_LINEAR)[0])
        PO.dessine(t, TS, gf, gn, gl, M)
        roofs(T, t, B, tree, gr, gn, sk); bd = bords(T, t, gn) + [(p, q, n_) for k in (fmt.undelta(k, 4) for k in T.get('kb') or []) for p, q in zip(k[:-1, :2] / 100. + [t[0] * TS, t[1] * TS], k[1:, :2] / 100. + [t[0] * TS, t[1] * TS]) if np.linalg.norm(q - p) > .01 for n_ in [np.array([-(q - p)[1], (q - p)[0]]) / np.linalg.norm(q - p)]]; O = np.array([t[0] * TS, t[1] * TS, 0.]); gm, ZP = ground_map(t, sk, foot_, bd)
        arr = dict(near=packgeo(gn.raw, O, 0), fer=packgeo(gf.raw, O, 0), far=packgeo(gl.raw, O, 0), N=gn.out(O), R=gf.out(O), L=gl.out(O), toit=packgeo(gr, O, 0), h=dict(h=(h * 100).round().astype(np.int16).ravel()))
        P = fmt.undelta(T['t']['p'], 3); lo = P[:, 2] < -150; P[lo, 2] = np.round(h[np.clip(np.round(P[lo, 1] / 100).astype(int), 0, n - 1), np.clip(np.round(P[lo, 0] / 100).astype(int), 0, n - 1)] * 100); i0, j0 = int(t[0] * TS + E0 - X) * 4, int(t[1] * TS + N0 - Y) * 4; P, I = boucher(P, fmt.unhwm(T['t']['i']), [(fmt.undelta(T['wa']['p'], 3), fmt.unhwm(T['wa']['i']))] if T.get('wa') else [], h, foot[1000 - j0 - 500:1000 - j0, i0:i0 + 500], np.array([t[0] * TS, t[1] * TS]))
        arr['sol'] = dict(p=(P[:, [0, 2, 1]] * [1, 1, -1]).astype(np.int16), i=I.astype(np.uint16))
        if T.get('wa'): P = fmt.undelta(T['wa']['p'], 3); arr['eau'] = dict(p=(P[:, [0, 2, 1]] * [1, 1, -1]).astype(np.int16), i=fmt.unhwm(T['wa']['i']).astype(np.uint16))
        P, I = SO.tabliers(t, *((PO.sol_pont(fmt.undelta(T['d']['p'], 3), t, TS), fmt.unhwm(T['d']['i'])) if T.get('d') else (None, None)))
        if P is not None: arr['dk'] = dict(p=(P[:, [0, 2, 1]] * [1, 1, -1]).astype(np.int16), i=np.reshape(I, -1).astype(np.uint16))
        kerb = [k for k in (fmt.undelta(k, 4) for k in T.get('kb') or []) if len(k) > 1]
        tr = traits(X, Y, t, dkz(arr.get('dk'), foot_['z'], t), gm[..., 2], ZP, [shapely.LineString(np.array(k).reshape(-1, 4)[:, :2] / 100 + np.array([t[0] * TS, t[1] * TS])) for k in kerb])
        if tr: arr['trait'] = tr
        if gm is not None: arr['png'] = dict(d=np.frombuffer(cv2.imencode('.png', gm, [cv2.IMWRITE_PNG_COMPRESSION, 9])[1].tobytes(), np.uint8))
        head = dict(o=[t[0] * TS, t[1] * TS], n=n, zo=[v for q in ZP for v in (q[0], int(round(q[1] * 8)) % 256, *(int(round(min(c, 1.) ** .5 * 255)) for c in q[2:5]))], kb=SO.contours([fmt.undelta(k, 4) for k in T.get('kb') or []], t), tr=T.get('tr') or [], pr=T.get('pr') or {}, c=SO.contours([fmt.undelta(k, 2) for k in T.get('c') or []], t) + SO.barres(t), gd=[q for q in T.get('gd') or [] if not SO.libre(np.array(q[:2]) / 100 + np.array(t) * TS, np.array(q[2:4]) / 100 + np.array(t) * TS)])
        if getattr(gn, 'txt', None): head['tx'] = [[round(q[0] - O[0], 2), round(q[2], 2), round(-(q[1] - O[1]), 2), round(q[3], 3), round(q[4], 2), round(q[5], 2), q[6], q[7], q[8]] for q in gn.txt]          # 看板の文字
        write(f'{OD}/t{t[0]}_{t[1]}.bin', head, arr); rep.append((t, nb, *(0 if arr[k] is None else len(arr[k]['i']) for k in ('near', 'toit', 'sol')), len(gn.K), len(gf.K), len(gl.K), os.path.getsize(f'{OD}/t{t[0]}_{t[1]}.bin') // 1024))
    return (X, Y), rep

def job(a):
    try: return cell(*a)
    except Exception: import traceback; return 'ERREUR', a, traceback.format_exc()[-600:]
if __name__ == '__main__':
    from multiprocessing import Pool
    with Pool(int(sys.argv[1])) as p:
        for r in p.imap_unordered(job, [tuple(map(int, a.split(','))) for a in sys.argv[2:]]): print(r, flush=True)
