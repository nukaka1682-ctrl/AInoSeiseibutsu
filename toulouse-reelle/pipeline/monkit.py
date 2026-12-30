"""泉・像・記念碑を組み立てる部品。長さは m。x = 右（東）、y = 前（北）、z = 上。
ろくろ形（lathe）、角ばった台（box）、丸みのある像（Sculpt: 距離の場 → 面）。"""
import math, base64, numpy as np
KIND = dict(lime=0, grey=1, ochre=2, brick=3, marble=4, bronze=5, green=6, black=7, gold=8, water=9, red=10, concrete=11, sand=12, pink=13, patina=14, beige=15, trou=16, bleu=17, blanc=18, fonte=19, jet=20, pluie=21, clair=22, granit=23, gris=24, acier=25, orange=26, jaune=27, nuit=28, metal=29)

def rotz(d): a = math.radians(d); return np.array([[math.cos(a), -math.sin(a), 0], [math.sin(a), math.cos(a), 0], [0, 0, 1.]])

class Kit:
    def __init__(s): s.V, s.I, s.K, s.n = [], [], [], 0
    def add(s, V, I, k, at=(0, 0, 0), rot=0.):
        V = np.asarray(V, float); I = np.asarray(I, int)
        if rot: V = V @ rotz(rot).T
        s.V.append(V + np.asarray(at, float)); s.I.append(I + s.n); s.K.append(np.full(len(I), KIND[k] if isinstance(k, str) else k)); s.n += len(V)
    def lathe(s, prof, k, n=36, at=(0, 0, 0), rot=0., a0=0., a1=360., flat=False):
        """断面 prof = [(半径, 高さ) …]（下の外側から上へ、内側へ）を回した形。n = 角の数。flat = 半径を「辺までの長さ」とみなす（四角・八角の台）"""
        P = np.array(prof, float); q = 1 / math.cos(math.pi / n) if flat else 1.; full = a1 - a0 >= 359.9; m = n if full else n + 1; t = np.radians(a0 + (a1 - a0) * (np.arange(m) + (.5 if flat else 0)) / n); c, z = np.cos(t), np.sin(t); L = len(P)
        V = np.stack([np.outer(P[:, 0] * q, c), np.outer(P[:, 0] * q, z), np.repeat(P[:, 1:2], m, 1)], -1).reshape(-1, 3); I = []
        for j in range(L - 1):
            for i in range(n):
                b = (i + 1) % m; p, r, u, v = j * m + i, j * m + b, (j + 1) * m + b, (j + 1) * m + i
                if P[j, 0] > 1e-6: I.append((p, r, u if P[j + 1, 0] > 1e-6 else v))
                if P[j + 1, 0] > 1e-6: I.append((p, u, v))
        s.add(V, I, k, at, rot)
    def disc(s, r, z, k, n=36, at=(0, 0, 0), rot=0., flat=False): s.lathe([(r, z), (0, z)], k, n, at, rot, flat=flat)
    def box(s, w, d, z0, z1, k, at=(0, 0), rot=0., top=1.):
        """幅 w × 奥行 d の角柱。top = 上の面の縮み"""
        x, y = w / 2, d / 2; a = np.array([[-x, -y], [x, -y], [x, y], [-x, y]]); V = np.r_[np.c_[a, np.full(4, z0)], np.c_[a * top, np.full(4, z1)]]; I = [(i, (i + 1) % 4, (i + 1) % 4 + 4) for i in range(4)] + [(i, (i + 1) % 4 + 4, i + 4) for i in range(4)] + [(4, 5, 6), (4, 6, 7)]; s.add(V, I, k, (at[0], at[1], 0), rot)
    def steps(s, L, k, n=4, at=(0, 0, 0), rot=0., z0=-.3):
        """段々: L = [(辺までの長さ, 高さ) …] 下から。z0 = いちばん下"""
        p = [(0, z0)] if z0 > -.3 else []; z = z0
        for r, h in L: p += [(r, z), (r, h)]; z = h
        s.lathe(p + [(0, z)], k, n, at, rot, flat=n < 20)
    def beam(s, a, b, r, k, n=8, r1=None):
        """2 点を結ぶ棒"""
        a, b = np.array(a, float), np.array(b, float); w = (b - a) / np.linalg.norm(b - a); u = np.cross(w, [0, 0, 1.] if abs(w[2]) < .9 else [1., 0, 0]); u /= np.linalg.norm(u); v = np.cross(w, u); t = np.arange(n) * 2 * math.pi / n; c = np.outer(np.cos(t), u) + np.outer(np.sin(t), v); V = np.r_[a + c * r, b + c * (r if r1 is None else r1), a[None], b[None]]
        I = [(i, (i + 1) % n, n + (i + 1) % n) for i in range(n)] + [(i, n + (i + 1) % n, n + i) for i in range(n)] + [(2 * n, (i + 1) % n, i) for i in range(n)] + [(2 * n + 1, n + i, n + (i + 1) % n) for i in range(n)]; s.add(V, I, k)
    def put(s, sc, k, res=.03, tris=1500, at=(0, 0, 0), rot=0., size=1.): V, I = sc.mesh(res, tris); s.add(V * size, I, k, at, rot)
    def out(s): return np.concatenate(s.V), np.concatenate(s.I), np.concatenate(s.K)

class Sculpt:
    """丸みのある形: 太さの変わる棒・卵形・箱を、なめらかにつなぐ"""
    def __init__(s, k=.02): s.p = []; s.k = k
    def cone(s, a, b, ra, rb=None, fold=None): s.p.append(('c', np.array(a, float), np.array(b, float), ra, ra if rb is None else rb, fold)); return s
    def path(s, P, R):
        for i in range(len(P) - 1): s.cone(P[i], P[i + 1], R[i] if np.ndim(R) else R, R[i + 1] if np.ndim(R) else R)
        return s
    def ell(s, c, r, rot=None): s.p.append(('e', np.array(c, float), np.array(r, float), euler(rot))); return s
    def box(s, c, h, rot=None, r=.02): s.p.append(('b', np.array(c, float), np.array(h, float), euler(rot), r)); return s
    def merge(s, o, at=(0, 0, 0), rot=0., size=1.):
        """ほかの形を、向きと大きさを変えて足す"""
        M = rotz(rot); f = lambda q: M @ (q * size) + np.asarray(at, float)
        for p in o.p: s.p.append(('c', f(p[1]), f(p[2]), p[3] * size, p[4] * size, p[5] and (p[5][0] * size, p[5][1])) if p[0] == 'c' else ('e', f(p[1]), p[2] * size, M @ p[3]) if p[0] == 'e' else ('b', f(p[1]), p[2] * size, M @ p[3], p[4] * size))
        return s
    def bounds(s):
        a, b = [], []
        for p in s.p:
            if p[0] == 'c': r = max(p[3], p[4]) * 1.15; a.append(np.minimum(p[1], p[2]) - r); b.append(np.maximum(p[1], p[2]) + r)
            else: r = np.abs(p[3]) @ (p[2] + (p[4] if p[0] == 'b' else 0)); a.append(p[1] - r); b.append(p[1] + r)
        return np.min(a, 0), np.max(b, 0)
    def dist(s, Q):
        t = np.zeros(len(Q))
        for p in s.p:
            if p[0] == 'c':
                ab = p[2] - p[1]; h = np.clip((Q - p[1]) @ ab / max(ab @ ab, 1e-9), 0, 1); e = Q - p[1] - h[:, None] * ab; d = np.linalg.norm(e, axis=1) - (p[3] + h * (p[4] - p[3]))
                if p[5]: d += p[5][0] * np.sin(np.arctan2(e[:, 1], e[:, 0]) * p[5][1] + 2.2 * np.sin(h * 5)) * np.minimum(1, h * 3 + .2)      # 衣のひだ
            elif p[0] == 'e': q = (Q - p[1]) @ p[3]; k0 = np.linalg.norm(q / p[2], axis=1); d = k0 * (k0 - 1) / np.maximum(np.linalg.norm(q / p[2] ** 2, axis=1), 1e-9)
            else: q = np.abs((Q - p[1]) @ p[3]) - p[2]; d = np.linalg.norm(np.maximum(q, 0), axis=1) + np.minimum(q.max(1), 0) - p[4]
            t += np.exp(np.clip(-d / s.k, -60, 60))
        return -s.k * np.log(np.maximum(t, 1e-30))
    def mesh(s, res, tris):
        from skimage.measure import marching_cubes; import fast_simplification as FS
        a, b = s.bounds(); a = a - 2 * res; n = np.ceil((b - a) / res).astype(int) + 3; G = np.stack(np.meshgrid(*[a[i] + np.arange(n[i]) * res for i in range(3)], indexing='ij'), -1).reshape(-1, 3); D = np.concatenate([s.dist(G[i:i + 200000]) for i in range(0, len(G), 200000)]).reshape(n); V, I, _, _ = marching_cubes(D, 0., spacing=(res,) * 3); V = V + a; I = I[:, ::-1]
        if len(I) > tris: V, I = FS.simplify(V.astype(np.float32), I.astype(np.int32), target_count=tris)
        V = np.asarray(V, float); T = V[I]; g = np.cross(T[:, 1] - T[:, 0], T[:, 2] - T[:, 0]); c = T.mean(1); e = res * .5; u = g / np.maximum(np.linalg.norm(g, axis=1, keepdims=True), 1e-12); out = (s.dist(c + u * e) - s.dist(c - u * e)) > 0
        if out.mean() < .5: I = I[:, ::-1]
        return V, I

def euler(r):
    """(x 軸, y 軸, z 軸) まわりの角度 [°] → 行列（ローカル → 世界）"""
    if r is None: return np.eye(3)
    a, b, c = np.radians(r); X = np.array([[1, 0, 0], [0, math.cos(a), -math.sin(a)], [0, math.sin(a), math.cos(a)]]); Y = np.array([[math.cos(b), 0, math.sin(b)], [0, 1, 0], [-math.sin(b), 0, math.cos(b)]]); return rotz(math.degrees(c)) @ Y @ X

J0 = dict(hl=(-.052, 0, .50), hr=(.052, 0, .50), kl=(-.062, .02, .28), kr=(.07, .045, .28), fl=(-.07, -.01, .025), fr=(.09, .02, .025), sl=(-.108, 0, .80), sr=(.108, 0, .80), el=(-.15, -.02, .64), er=(.15, -.02, .64), al=(-.135, .06, .50), ar=(.135, .06, .50), nk=(0, 0, .83), hd=(0, .012, .93), ch=(0, 0, .70), pl=(0, 0, .515))
def figure(robe=0., legs=1, fat=1., head=1., **J):
    """高さ 1 の人の形（y = 前）。関節の場所は J で変える。robe = すその広がり"""
    j = {**J0, **J}; j = {a: np.array(b, float) for a, b in j.items()}; s = Sculpt(.012); c, p = j['ch'], j['pl']
    s.ell(c, (.098 * fat, .066 * fat, .118)); s.cone(p, c, .072 * fat, .078 * fat); s.ell(p, (.086 * fat, .066 * fat, .066)); s.cone(j['nk'], j['hd'] - [0, .01, .04], .03, .027); s.cone(j['nk'] - [0, 0, .025], c + [0, 0, .07], .045, .06); s.ell(j['hd'], (.045 * head, .056 * head, .066 * head)); s.ell(j['hd'] + np.array([0, -.016, .014]) * head, (.052 * head, .056 * head, .060 * head))
    for a in 'lr':
        s.path([j['s' + a], j['e' + a], j['a' + a]], [.036, .028, .019]); s.ell(j['a' + a], (.021, .021, .026)); s.cone(c + [0, 0, .07], j['s' + a], .045, .036)
        if legs: s.path([j['h' + a], j['k' + a], j['f' + a]], [.056 * fat, .038, .023]); s.cone(j['f' + a], j['f' + a] + [0, .07, -.006], .023, .017)
    if robe: s.cone(p + [0, 0, .04], [p[0], p[1], .03], .08, robe, (.010, 9))
    return s

def shade(V, I, K, crease=42., rays=48):
    """面の向き（角はとがったまま）と、くぼみの暗さを頂点ごとに求める。戻り値: 頂点, 向き, 暗さ, 種類, 三角形"""
    from embreex import rtcore_scene as rtcs; from embreex.mesh_construction import TriangleMesh
    T = V[I]; g = np.cross(T[:, 1] - T[:, 0], T[:, 2] - T[:, 0]); ar = np.linalg.norm(g, axis=1); ok = ar > 1e-9; I, K, T, g, ar = I[ok], K[ok], T[ok], g[ok], ar[ok]; u = g / ar[:, None]
    _, w = np.unique(np.c_[np.round(V[I].reshape(-1, 3) * 2000).astype(np.int64), np.repeat(K, 3)], axis=0, return_inverse=True); w = w.ravel(); f = np.repeat(np.arange(len(I)), 3); o = np.argsort(w, kind='stable'); st = np.r_[0, np.nonzero(np.diff(w[o]))[0] + 1, len(o)]; N = np.zeros((len(w), 3)); cc = math.cos(math.radians(crease))
    for a, b in zip(st[:-1], st[1:]):
        c = o[a:b]; F = f[c]; m = (u[F] @ u[F].T) > cc; N[c] = m @ (u[F] * ar[F][:, None])
    N /= np.maximum(np.linalg.norm(N, axis=1, keepdims=True), 1e-12); P = V[I].reshape(-1, 3); q = np.c_[np.round(P * 500), np.round(N * 60), np.repeat(K, 3)].astype(np.int64); _, i, inv = np.unique(q, axis=0, return_index=True, return_inverse=True); P, N, k = P[i], N[i], np.repeat(K, 3)[i]; I2 = inv.reshape(-1, 3)
    z0 = -.02; fl = np.array([[[-60, -60, z0], [60, -60, z0], [60, 60, z0]], [[-60, -60, z0], [60, 60, z0], [-60, 60, z0]]], np.float32); sc = rtcs.EmbreeScene(); TriangleMesh(sc, np.r_[(V[I[~np.isin(K, (20, 21))]]).astype(np.float32), fl]); r = np.random.default_rng(5); d = r.normal(size=(rays, 3)); d /= np.linalg.norm(d, axis=1, keepdims=True); vis = np.zeros(len(P)); wt = np.zeros(len(P))
    C = P[I2].mean(1); q = np.repeat(C, 3, 0) - P[I2].reshape(-1, 3); q *= np.minimum(.3, .35 / np.maximum(np.linalg.norm(q, axis=1), 1e-9))[:, None]; S = np.zeros_like(P); np.add.at(S, I2.ravel(), q); S = P + S / np.maximum(np.bincount(I2.ravel(), minlength=len(P)), 1)[:, None]; S[:, 2] = np.maximum(S[:, 2], .04)      # 角の真上でなく、少し面の内側で測る
    for e in d:
        e = np.array([e[0], e[1], abs(e[2])]); w_ = np.maximum(N @ e, 0); m = w_ > .02; h = sc.run((S[m] + N[m] * .012).astype(np.float32), np.broadcast_to(e, (m.sum(), 3)).astype(np.float32)); vis[m] += w_[m] * (h < 0); wt[m] += w_[m]
    return P, N, np.where(wt > 0, vis / np.maximum(wt, 1e-9), .35), k, I2
