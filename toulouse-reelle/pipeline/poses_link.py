"""空の線（poses_run.py）だけでは位置が決まらない写真（並木の下、開けた所など）を、となりの写真との見くらべで直す。
match: 近くの写真どうしで同じ点（SIFT）を探し、2 枚の位置関係に合うものだけを残す
solve: 全部の写真を同時に解く。見つけた点は建物の壁（公図の線）か地面の上にある、という条件で、縮尺と位置が決まる
使い方: python3 poses_link.py match <並列> [E N 半径]     → $OUT/pose/link/<X>_<Y>.npz
        python3 poses_link.py match2 <並列>               posefix.py が外した写真と poses_flip.py が向きを直した写真だけを、もう一度見くらべる → $OUT/pose/link2/
        python3 poses_link.py apply                       全部を同時に解いて final.json に入れる"""
import sys, os, json, math, time, numpy as np, cv2
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import *
import panolib as PL, facades as F
LD = OUT + '/pose/link'; KIND = ('X', 'Max', 'osm', 'imaj'); Y0, Y1 = 170, 720

def dirs(u, v):
    a = (np.asarray(u) - .5) * 2 * np.pi; e = (.5 - np.asarray(v)) * np.pi; return np.stack([np.sin(a) * np.cos(e), np.cos(a) * np.cos(e), np.sin(e)], -1)

_W = {}
def walls(X, Y, pad=70):
    """升目とまわりの建物の壁: 線分 (n,4)（局所座標、外側が右 = 時計と反対まわりの輪）、地面と上の高さ"""
    if (X, Y) not in _W:
        import pickle, shapely
        G = []; Z = []
        for a in (-250, 0, 250):
            for b in (-250, 0, 250):
                f = f'{OUT}/bld/{X + a}_{Y + b}.pkl'
                if not os.path.exists(f): continue
                for r in pickle.load(open(f, 'rb')):
                    g = shapely.from_wkb(r['poly']); h = r['h'] or 0
                    if h < 2.2: continue
                    for q in (g.geoms if g.geom_type == 'MultiPolygon' else [g]):
                        for c in (q.exterior, *q.interiors):
                            c = np.array(c.coords)[:, :2] - [E0, N0]; m = (c > [X - E0 - pad, Y - N0 - pad]).all(1) & (c < [X - E0 + 250 + pad, Y - N0 + 250 + pad]).all(1)
                            for k in range(len(c) - 1):
                                if m[k] or m[k + 1]: G.append((*c[k], *c[k + 1])); Z.append((r['zg'], r['zg'] + h))
        if len(_W) > 6: _W.clear()
        _W[X, Y] = (np.array(G).reshape(-1, 4), np.array(Z).reshape(-1, 2))
    return _W[X, Y]

def blocked(c, Q, G, skip=None):
    """平面で、点 c から点 Q (n,2) までの間に、ほかの壁 G (m,4) があるか"""
    if not len(G): return np.zeros(len(Q), bool)
    d = Q - c; e = G[:, 2:] - G[:, :2]; w = G[:, :2] - c; den = d[:, None, 0] * e[None, :, 1] - d[:, None, 1] * e[None, :, 0]; den = np.where(np.abs(den) < 1e-9, 1e-9, den)
    s = (w[None, :, 0] * e[None, :, 1] - w[None, :, 1] * e[None, :, 0]) / den; t = (w[None, :, 0] * d[:, None, 1] - w[None, :, 1] * d[:, None, 0]) / den; h = (s > .01) & (s < .985) & (t > .002) & (t < .998)
    if skip is not None: h[:, skip] = False
    return h.any(1)

_S = None; 
def sift(g, mask, nf):
    global _S
    if _S is None: _S = cv2.SIFT_create(nfeatures=0, contrastThreshold=.012, edgeThreshold=15)
    K = _S.detect(g, mask)
    if not K: return None
    K = sorted(K, key=lambda q: -q.response)[:nf]
    for q in K: q.angle = 0.                                                                    # 面に写した絵は傾かないので、向きをそろえて見分けやすくする
    K, D = _S.compute(g, K)
    if D is None or not len(K): return None
    D = np.sqrt(D / (D.sum(1, keepdims=True) + 1e-6)).astype(np.float32); return np.array([q.pt for q in K], np.float32), np.array([q.size for q in K], np.float32), D

def feat(m, kind, C, R, rmax=44., nmax=12):
    """1 枚の写真を、まわりの建物の壁と地面に写して特徴点をとる: {面の番号: (面の上の位置 m, 大きさ, 記述, カメラ座標の向き, 壁の線分)}"""
    p = PL.get_pano(m, 'sd'); im = cv2.imread(p, 0) if p else None
    if im is None: return None
    if im.shape[1] != 2048: im = cv2.resize(im, (2048, 1024), interpolation=cv2.INTER_AREA)
    sg = PL.seg(m); bad = np.ones((1024, 2048), np.uint8); bad[PL.SEG_Y0:PL.SEG_Y0 + PL.SEG_H] = (sg >= 10) | (sg == 8); bad = cv2.dilate(bad, np.ones((5, 5), np.uint8)) | (PL.self_mask(kind, 2048, m) > 0).astype(np.uint8)
    im = np.hstack([im, im[:, :2]]); bad = np.hstack([bad, bad[:, :2]]); X, Y = int((C[0] + E0) // 250 * 250), int((C[1] + N0) // 250 * 250); G, Z = walls(X, Y); O = {}; g0 = float(C[2]) - (2.29 if kind == 'X' else 1.95)
    def put(key, P, sh, uv, nf):
        d = P - C; q = d @ R; L = np.linalg.norm(q, axis=1); q /= L[:, None]; u = (np.arctan2(q[:, 0], q[:, 1]) / (2 * np.pi) + .5) % 1 * 2048 - .5; v = (.5 - np.arcsin(np.clip(q[:, 2], -1, 1)) / np.pi) * 1024 - .5; u, v = np.where(u < 0, u + 2048, u).reshape(sh).astype(np.float32), v.reshape(sh).astype(np.float32)
        g = cv2.remap(im, u, v, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE); b = cv2.remap(bad, u, v, cv2.INTER_NEAREST, borderMode=cv2.BORDER_CONSTANT, borderValue=1); return g, b, q
    if len(G):
        a, b = G[:, :2], G[:, 2:]; L = np.hypot(*(b - a).T); t = (b - a) / np.maximum(L, 1e-6)[:, None]; w = C[:2] - a; s = (w * t).sum(1); h = w[:, 0] * t[:, 1] - w[:, 1] * t[:, 0]; s_ = np.clip(s, 0, L); dist = np.hypot(h, s - s_); near = np.nonzero(dist < 60)[0]; N = G[near]
        cand = [k for k in near if L[k] > (2.5 if dist[k] < 20 else 5) and dist[k] < rmax and h[k] > 1.2]; val = []
        for k in cand:
            u0, u1 = max(0, s[k] - max(20, h[k] * 1.2)), min(L[k], s[k] + max(20, h[k] * 1.2)); px = .05 if dist[k] < 16 else .08
            if u1 - u0 < 2: continue
            q = np.arange(u0 + .3, u1, .6); Q = a[k] + q[:, None] * t[k]; v = ~blocked(C[:2], Q, N, np.nonzero(near == k)[0]); r = np.hypot(*(Q - C[:2]).T); inc = h[k] / r; v &= inc > .13
            if v.sum() >= 4: val.append((-(inc[v] / r[v]).sum(), k, u0, u1, q, v))
        for _, k, u0, u1, q, v in sorted(val, key=lambda z: z[0])[:nmax]:
            z0, z1 = Z[k, 0] - 1.2, min(Z[k, 1] + 1., Z[k, 0] + (15 if dist[k] < 20 else 20)); U = np.arange(u0 - 2.5, u1 + 2.5, px); V = np.arange(z1, z0, -px); uu, vv = np.meshgrid(U, V); P = np.stack([a[k, 0] + uu * t[k, 0], a[k, 1] + uu * t[k, 1], vv], -1).reshape(-1, 3); g, b, d = put(k, P, uu.shape, None, 0)
            ok = np.interp(U, q, cv2.blur(v.astype(np.float32)[None], (5, 1))[0], left=float(v[0]), right=float(v[-1])) > .3; mask = (b == 0).astype(np.uint8) * 255; mask[:, ~ok] = 0; r = np.hypot(P[:, 0] - C[0], P[:, 1] - C[1]).reshape(uu.shape); mask[h[k] / r < .12] = 0
            if (mask > 0).sum() < 3000: continue
            f = sift(g, mask, 450)
            if f is None: continue
            x, sz, D = f; xi = np.clip(np.round(x).astype(int), 0, [uu.shape[1] - 1, uu.shape[0] - 1]); ii = xi[:, 1] * uu.shape[1] + xi[:, 0]; key = tuple(np.round(np.r_[G[k], Z[k, 0]] * 10).astype(int).tolist())
            O[key] = (np.c_[U[0] + x[:, 0] * px, V[0] - x[:, 1] * px].astype(np.float32), sz * px, D, d[ii].astype(np.float32), G[k].copy(), float(dist[k]))
    r = 11.; q = np.arange(-r, r, .04); ox, oy = np.floor(C[:2] / .04) * .04; uu, vv = np.meshgrid(ox + q, oy - q); P = np.stack([uu, vv, np.full_like(uu, g0)], -1).reshape(-1, 3); g, b, d = put('g', P, uu.shape, None, 0); rr = np.hypot(uu - C[0], vv - C[1]); f = sift(g, ((b == 0) & (rr < r)).astype(np.uint8) * 255, 700)
    if f is not None: x, sz, D = f; xi = np.clip(np.round(x).astype(int), 0, [uu.shape[1] - 1, uu.shape[0] - 1]); O['g'] = (np.c_[ox - r + x[:, 0] * .04, oy + r - x[:, 1] * .04].astype(np.float32), sz * .04, D, d[xi[:, 1] * uu.shape[1] + xi[:, 0]].astype(np.float32), np.zeros(4), 8.)
    return O or None

def match(A, B, gate=5.5, gz=1.8, ratio=.84):
    """同じ面に写した特徴点どうしを合わせる。位置と大きさが近いものだけ"""
    a, b, f, w = [], [], [], []
    for k in A.keys() & B.keys():
        (x, s, D, d, _, h), (x2, s2, D2, d2, _, h2) = A[k], B[k]; gt = gate if k == 'g' else 2.8 + .16 * max(h, h2); S = D @ D2.T; e = np.abs(x[:, None] - x2[None]); g = (e[..., 0] < gt) & (e[..., 1] < (gate if k == 'g' else gz + .02 * h)) & (np.abs(np.log(s[:, None] / s2[None])) < .55); S = np.where(g, S, -1.)
        j = S.argmax(1); n = np.arange(len(x)); s1 = S[n, j].copy(); i = S.argmax(0); T = S.copy(); T[np.abs(x2[None, :] - x2[j][:, None]).max(2) < .12] = -1; q = T.max(1); d1, d3 = np.sqrt(np.maximum(2 - 2 * s1, 0)), np.sqrt(np.maximum(2 - 2 * q, 1e-9)); ok = (np.abs(x[i[j]] - x).max(1) < .12) & (d1 < ratio * d3) & (d1 < .85) & (s1 > 0)
        a.append(d[n[ok]]); b.append(d2[j[ok]]); f.append(np.full(ok.sum(), 1 if k == 'g' else 2, np.uint8)); w.append(np.repeat(np.float32([A[k][4]]), ok.sum(), 0))
    return (np.vstack(a), np.vstack(b), np.concatenate(f), np.vstack(w)) if a else (np.zeros((0, 3)), np.zeros((0, 3)), np.zeros(0, np.uint8), np.zeros((0, 4), np.float32))

def epi(a, b, t):
    """a, b = 世界の向き (n,3), t = a のカメラから b のカメラへの向き (…,3)。エピポーラ面からのずれ（rad のおおよそ）"""
    n = np.cross(a, b); q = np.abs(n @ t.T); la, lb = (np.sqrt(np.maximum(1 - (v @ t.T) ** 2, 0)) for v in (a, b)); return q / np.maximum(np.maximum(la, lb), 1e-3) / np.maximum(la + lb, 1e-3) * 2

def rot(w):
    a = np.linalg.norm(w)
    if a < 1e-12: return np.eye(3)
    k = w / a; K = np.array([[0, -k[2], k[1]], [k[2], 0, -k[0]], [-k[1], k[0], 0]]); return np.eye(3) + math.sin(a) * K + (1 - math.cos(a)) * K @ K

def relate(a, b, T, rng, yaw=18., first=math.radians(1.3), last=math.radians(.30)):
    """2 枚の世界の向き a, b（もとの姿勢で回したもの）と、もとの基線 T（a→b）から、合う点を選ぶ。戻り値: 合う点の番号, b の回転の直し, 基線の向き"""
    L = np.linalg.norm(T); t0 = T / max(L, 1e-6); lim = math.cos(math.radians(min(80, 25 + 170 / max(L, 1)))); best = (0, None)
    if len(a) < 12: return None
    A_, B_ = (a, b) if len(a) <= 260 else (lambda k: (a[k], b[k]))(rng.choice(len(a), 260, replace=False))      # 総当たりは一部の点だけで
    for ps in np.radians(np.arange(-yaw, yaw + .1, 2.)):
        c, s = math.cos(ps), math.sin(ps); bb = B_ @ np.array([[c, s, 0], [-s, c, 0], [0, 0, 1.]]); n = np.cross(A_, bb); l = np.linalg.norm(n, axis=1); k = np.nonzero(l > .06)[0]
        if len(k) < 8: continue
        i, j = rng.choice(k, 120), rng.choice(k, 120); t = np.cross(n[i], n[j]); q = np.linalg.norm(t, axis=1); t = t[q > 1e-5] / q[q > 1e-5, None]; t *= np.sign(t @ t0)[:, None]; t = t[(t @ t0 > lim) & (np.abs(t[:, 2]) < .35)]
        if not len(t): continue
        e = epi(A_, bb, t); w = np.minimum(l / .15, 1.); sc = (np.maximum(0, 1 - (e / first) ** 2) * w[:, None]).sum(0); m = int(sc.argmax())
        if sc[m] > best[0]: best = (sc[m], (ps, t[m]))
    if best[1] is None: return None
    ps, t = best[1]; c, s = math.cos(ps), math.sin(ps); R = np.array([[c, -s, 0], [s, c, 0], [0, 0, 1.]])                          # b_new = R @ b
    for it in range(12):
        g = first * (last / first) ** min(1, it / 8); bb = b @ R.T; n = np.cross(a, bb); u = np.cross(t, [0, 0, 1.]); u /= np.linalg.norm(u); v = np.cross(t, u)
        la, lb = np.linalg.norm(np.cross(a, t), axis=1), np.linalg.norm(np.cross(bb, t), axis=1); d = np.maximum(la, lb) * (la + lb) / 2 + 1e-3; r = n @ t / d
        J = np.c_[(np.cross(bb, np.cross(t, a))) / d[:, None], n @ u / d, n @ v / d]; w = 1 / (1 + (r / g) ** 2) ** 2; A = (J * w[:, None]).T @ J + np.diag([1e-3, 1e-3, 1e-4, 1e-4, 1e-4]) * len(a) * 1e-2; x = -np.linalg.solve(A, (J * w[:, None]).T @ r)
        R = rot(np.clip(x[:3], -.06, .06)) @ R; t = t + np.clip(x[3], -.2, .2) * u + np.clip(x[4], -.2, .2) * v; t /= np.linalg.norm(t)
    bb = b @ R.T; e = epi(a, bb, t[None])[:, 0]; k = e < last * 1.6
    # 前方にあること（2 本の視線がカメラの前で交わる）
    c_ = (a * bb).sum(1); at, bt = a @ t, bb @ t; den = np.maximum(1 - c_ ** 2, 1e-9); za = (at - c_ * bt) / den; zb = (c_ * at - bt) / den; par = np.sqrt(den); k &= (par < .02) | (za > 0) & (zb > 0)
    return np.nonzero(k)[0], R, t, par, za

def pairs(ids=None, near=4, more=4, rmax=27.):
    """直したい写真と、そのまわりの写真の組"""
    from scipy.spatial import cKDTree
    P = F.poses(); D = PL.panos(); M = D['M']; use, kind, C = P['use'], P['kind'], P['C'][:, :2]; ok = np.isin(kind, KIND); A = np.nonzero(ok & use)[0]; Q = np.nonzero(ok)[0]; Ta, Tq = cKDTree(C[A]), cKDTree(C[Q]); S = set(); seq = {}
    tgt = np.nonzero(ok & ~use)[0] if ids is None else [i for i in ids if ok[i]]
    for i in Q: m = M[D['idx'][P['ids'][i]]]; seq.setdefault(m['col'], []).append((m['rk'] or 0, int(i)))
    pos = {}
    for v in seq.values():
        v.sort()
        for k, (_, i) in enumerate(v): pos[i] = (v, k)
    for i in tgt:
        i = int(i); L = []
        for T, I, n in ((Ta, A, near), (Tq, Q, more)):
            d, k = T.query(C[i], n + 1, distance_upper_bound=rmax); L += [int(I[j]) for j, e in zip(k, d) if e < rmax and e > .6]
        v, k = pos[i]; L += [v[q][1] for q in (k - 1, k + 1) if 0 <= q < len(v) and np.hypot(*(C[v[q][1]] - C[i])) < 32]
        for j in set(L) - {i}: S.add((min(i, j), max(i, j)))
    return sorted(S)

def cell(a):
    key, L = a; f = f'{LD}/{key[0]}_{key[1]}.npz'
    if os.path.exists(f): return key, 'cached'
    t0 = time.time(); cv2.setNumThreads(1); P = F.poses(); D = PL.panos(); M = D['M']; C, R = P['C'], P['R']; FT = {}; rng = np.random.default_rng(1); O = []; last = {}
    for n, (i, j) in enumerate(L): last[i] = last[j] = n
    for n, (i, j) in enumerate(L):
        for q in (i, j):
            if q not in FT: FT[q] = feat(M[D['idx'][P['ids'][q]]], str(P['kind'][q]), C[q], R[q])
        A, B = FT[i], FT[j]
        if A is not None and B is not None:
            da, db, fl, sw = match(A, B); a, b = da @ R[i].T, db @ R[j].T; z = relate(a, b, C[j] - C[i], rng)
            if z is not None:
                k, Rb, t, par, za = z; k = k[np.argsort(-(par[k] > .05).astype(int), kind='stable')]
                if len(k) > 90: k = np.r_[k[:60], rng.permutation(k[60:])[:30]] if (par[k] > .05).sum() < 60 else rng.permutation(k[par[k] > .05])[:90]
                O.append((i, j, len(da), int((z[3][z[0]] > .05).sum()), da[k], db[k], fl[k], sw[k], t, Rb))
        for q in (i, j):
            if last[q] == n: FT.pop(q, None)
    os.makedirs(LD, exist_ok=True); ids = P['ids']
    np.savez_compressed(f + '.tmp.npz', a=np.array([ids[o[0]] for o in O]), b=np.array([ids[o[1]] for o in O]), nm=np.array([o[2] for o in O]), ni=np.array([o[3] for o in O]), n=np.array([len(o[4]) for o in O]), da=np.vstack([o[4] for o in O]) if O else np.zeros((0, 3), np.float32), db=np.vstack([o[5] for o in O]) if O else np.zeros((0, 3), np.float32), fl=np.concatenate([o[6] for o in O]) if O else np.zeros(0, np.uint8), sw=np.vstack([o[7] for o in O]) if O else np.zeros((0, 4), np.float32), t=np.array([o[8] for o in O]), R=np.array([o[9] for o in O]))
    os.replace(f + '.tmp.npz', f); return key, len(L), len(O), sum(o[3] >= 25 for o in O), round(time.time() - t0, 1)

def split(S):
    P = F.poses(); C = P['C']; G = {}
    for i, j in S: q = i if not P['use'][i] else j; G.setdefault((int((C[q, 0] + E0) // 250 * 250), int((C[q, 1] + N0) // 250 * 250)), []).append((i, j))
    for k, v in G.items(): v.sort(key=lambda p: (round((C[p[0], 0] + C[p[0], 1]) / 30), p))
    return G

def again():
    """もとの位置や向きを直したので、見くらべをやり直す写真（posefix.py が外したもの、poses_flip.py が向きを直したもの）"""
    A = set()
    for f in ('again', 'bad'):
        f = f'{OUT}/pose/{f}.json'
        if os.path.exists(f): A |= set(json.load(open(f)))
    return A

def lonely(ix, gap=10., sep=9.):
    """もう一度見くらべる写真: まだ使えず、位置の見当はついていて、近くに使える写真がなく、建物のそばにあるもの（多すぎると時間がかかるので）"""
    from scipy.spatial import cKDTree
    P = F.poses(); C = P['C'][:, :2]; T = cKDTree(C[P['use']]); q = np.nonzero(~P['use'] & np.isin(P['kind'], KIND))[0]; J = json.load(open(OUT + '/pose/final.json')); d = T.query(C[q])[0]
    q = [i for i, a in zip(q, d) if a > gap and P['ids'][i] in J and max(J[P['ids'][i]]['us'][:2]) < 2.6 and np.hypot(*(C[i] + [E0 - PONT_NEUF[0], N0 - PONT_NEUF[1]])) < 2620]; q.sort(key=lambda i: (int((C[i, 0] + E0) // 250), int((C[i, 1] + N0) // 250), max(J[P['ids'][i]]['us'][:2]))); kept = []; K = {}
    for i in q:
        X, Y = int((C[i, 0] + E0) // 250 * 250), int((C[i, 1] + N0) // 250 * 250); G = walls(X, Y)[0]
        if not len(G): continue
        m = (G[:, :2] + G[:, 2:]) / 2; k = np.hypot(*(m - C[i]).T) < 26
        if np.hypot(*(G[k, 2:] - G[k, :2]).T).sum() < 24: continue                                # 建物の壁が近くにほとんどない所（公園、河岸）
        a, b = int(C[i, 0] // 10), int(C[i, 1] // 10)
        if any(np.hypot(*(C[i] - C[j])) < sep for u in (-1, 0, 1) for v in (-1, 0, 1) for j in K.get((a + u, b + v), [])): continue      # たがいに近いものは 1 枚に
        K.setdefault((a, b), []).append(i); kept.append(int(i))
    return kept

def load():
    import glob
    P = F.poses(); ix = {q: k for k, q in enumerate(P['ids'])}; I, J, A, B, FL, SW, N, S = [], [], [], [], [], [], [], set()
    bad = again()
    for f in sorted(glob.glob(LD + '2/*_*.npz')) + sorted(glob.glob(LD + '/*_*.npz')):
        if f.endswith('.tmp.npz'): continue
        old = not os.path.dirname(f).endswith('2'); z = np.load(f); o = np.r_[0, np.cumsum(z['n'])].astype(int); a, b, ni = z['a'], z['b'], z['ni']; da, db, fl, sw = z['da'], z['db'], z['fl'], z['sw']
        for k in range(len(a)):
            if old and (str(a[k]) in bad or str(b[k]) in bad): continue                          # まちがった位置から決めた壁の線がついているので使わない
            i, j = ix.get(str(a[k])), ix.get(str(b[k]))
            if i is None or j is None or (i, j) in S or ni[k] < 14: continue
            s = slice(o[k], o[k + 1]); S.add((i, j)); I.append(i); J.append(j); A.append(da[s]); B.append(db[s]); FL.append(fl[s]); SW.append(sw[s]); N.append(o[k + 1] - o[k])
    return np.array(I), np.array(J), np.array(N), np.vstack(A).astype(float), np.vstack(B).astype(float), np.concatenate(FL), np.vstack(SW).astype(float)

def prior():
    """もとの位置と向き、その誤差の見こみ（m と rad）"""
    P = F.poses(); J = json.load(open(OUT + '/pose/' + ('final_nolink.json' if os.path.exists(OUT + '/pose/final_nolink.json') else 'final.json'))); n = len(P['ids']); sd = np.zeros((n, 6)); rad = math.radians
    for k, i in enumerate(P['ids']):
        us = np.array(J[i]['us'] if i in J else [.1, .1, .03, .1, .1, .1], float)
        if P['kind'][k] == 'X': sd[k] = np.r_[np.clip(us[:2], .05, .3), .025, [rad(max(.08, us[3]))], rad(.06), rad(.06)]
        elif P['use'][k]: sd[k] = np.r_[np.clip(us[:2], .12, .5), .06, rad(max(.25, us[3])), rad(.25), rad(.25)]
        else: sd[k] = np.r_[np.clip(us[:2] * 1.2, 1.2, 3.5), .12, rad(8), rad(2), rad(2)]
    return sd[:, [0, 1, 2, 4, 5, 3]]                                                            # C(3), 回転（東, 北, 上の軸）

def solve(sd, C0, R0, D, it=16, say=True, cov=None):
    """C0, R0 からの直しを、合う点（面の上にある）と、もとの位置の見こみから解く"""
    import scipy.sparse as sp, scipy.sparse.linalg as sl
    I, J, N, A, B, FL, SW = D; no = np.unique(np.r_[I, J]); mp = np.full(len(C0), -1); mp[no] = np.arange(len(no)); C, R = C0[no].copy(), R0[no].copy(); Rs = R.copy(); Cs = C.copy(); I, J = mp[I], mp[J]; pi, pj = np.repeat(I, N), np.repeat(J, N); o = np.r_[0, np.cumsum(N)]; sd = sd[no]
    t = SW[:, 2:] - SW[:, :2]; l = np.maximum(np.hypot(*t.T), 1e-6); nr = np.c_[t[:, 1] / l, -t[:, 0] / l, np.zeros(len(t))]; g = FL == 1; p0 = np.c_[SW[:, :2], np.zeros(len(SW))]
    # 地面: 写真ごとに、まわりの 5 点の高さから面を決める
    q = np.array([[0, 0], [5, 0], [-5, 0], [0, 5], [0, -5]]); z = np.array([ground_at(Cs[:, 0] + E0 + a, Cs[:, 1] + N0 + b) for a, b in q]).T - H0; z0 = np.where(np.isfinite(z[:, 0]), z[:, 0], Cs[:, 2] - 1.95); gx = np.clip(np.nan_to_num(z[:, 1] - z[:, 2]) / 10, -.12, .12); gy = np.clip(np.nan_to_num(z[:, 3] - z[:, 4]) / 10, -.12, .12)
    k = pi[g]; nr[g] = np.c_[-gx[k], -gy[k], np.ones(g.sum())] / np.sqrt(1 + gx[k] ** 2 + gy[k] ** 2)[:, None]; p0[g] = np.c_[Cs[k, :2], z0[k]]
    n = len(no); sa, sp_ = .0030, np.where(g, .05, .14); res = None; eff = np.minimum(1, 14 / N)[np.repeat(np.arange(len(N)), N)]                 # 1 組の点は互いに関係があるので、14 点ぶんまでに数える
    for step in range(it):
        c = 9 * (2.2 / 9) ** min(1, step / (it * .6)); ga, gb = np.einsum('nij,nj->ni', R[pi], A), np.einsum('nij,nj->ni', R[pj], B); ca, cb = (ga * nr).sum(1), (gb * nr).sum(1); sw = np.abs(cb) > np.abs(ca)          # 面に正面から当たるほうの写真から線をのばす
        s, o_ = np.where(sw, pj, pi), np.where(sw, pi, pj); gs, go = np.where(sw[:, None], gb, ga), np.where(sw[:, None], ga, gb); cs = np.where(sw, cb, ca); cs = np.where(np.abs(cs) < .05, np.where(cs < 0, -.05, .05), cs); lm = ((p0 - C[s]) * nr).sum(1) / cs; ok = (lm > .8) & (lm < 60); lm = np.clip(lm, .8, 60)
        e = C[s] + lm[:, None] * gs - C[o_]; L = np.maximum(np.linalg.norm(e, axis=1), .5); eh = e / L[:, None]; u = np.cross(go, np.where((np.abs(go[:, 2]) < .8)[:, None], [0, 0, 1.], [1., 0, 0])); u /= np.linalg.norm(u, axis=1)[:, None]; v = np.cross(go, u); ok &= (eh * go).sum(1) > .5; H = [None] * len(N); b = np.zeros((n, 6)); JJ, rr = [], []
        for w in (u, v):
            r = (w * eh).sum(1); a = (w - r[:, None] * eh) / L[:, None]; m = a - nr * ((a * gs).sum(1) / cs)[:, None]; js = np.c_[m, np.cross(gs, m) * lm[:, None]]; jo = np.c_[-a, np.cross(w, eh)]; sg = np.sqrt(sa ** 2 + (sp_ * (a * gs).sum(1) / cs) ** 2)
            JJ.append(np.where(sw[:, None], np.c_[jo, js], np.c_[js, jo]) / sg[:, None]); rr.append(r / sg)
        w = ok * eff / (1 + (rr[0] ** 2 + rr[1] ** 2) / c ** 2) ** 2; res = np.sqrt(rr[0] ** 2 + rr[1] ** 2); ang = np.degrees(np.arccos(np.clip((eh * go).sum(1), -1, 1)))
        ro, co, va = [], [], []; Hd = np.zeros((n, 6, 6)); rv = np.array([_log(R[k] @ Rs[k].T) for k in range(n)]); x0 = np.c_[C - Cs, rv]
        for k in range(len(N)):
            q = slice(o[k], o[k + 1]); a, d = JJ[0][q], JJ[1][q]; wq = w[q][:, None]; h = (a * wq).T @ a + (d * wq).T @ d; f = (a * wq).T @ rr[0][q] + (d * wq).T @ rr[1][q]; i, j = I[k], J[k]; Hd[i] += h[:6, :6]; Hd[j] += h[6:, 6:]; b[i] += f[:6]; b[j] += f[6:]; H[k] = h[:6, 6:]
        Hd[:, np.arange(6), np.arange(6)] += 1 / sd ** 2; b += x0 / sd ** 2; lam = 1e-3
        H = np.array(H); r6 = np.arange(6); a1 = (I[:, None, None] * 6 + r6[None, :, None] + 0 * H.astype(int)).ravel(); a2 = (J[:, None, None] * 6 + r6[None, None, :] + 0 * H.astype(int)).ravel(); d1 = (np.arange(n)[:, None, None] * 6 + r6[None, :, None] + 0 * Hd.astype(int)).ravel(); d2 = (np.arange(n)[:, None, None] * 6 + r6[None, None, :] + 0 * Hd.astype(int)).ravel()
        M = sp.csc_matrix((np.r_[H.ravel(), H.ravel(), Hd.ravel()], (np.r_[a1, a2, d1], np.r_[a2, a1, d2])), shape=(6 * n, 6 * n)); M = M + sp.diags(M.diagonal() * lam); lu = sl.splu(M.tocsc(), permc_spec='MMD_AT_PLUS_A', options=dict(SymmetricMode=True)); x = -lu.solve(b.ravel()).reshape(n, 6)
        x[:, :3] = np.clip(x[:, :3], -1.5, 1.5); x[:, 3:] = np.clip(x[:, 3:], -.12, .12); C += x[:, :3]
        for k in np.nonzero(np.abs(x[:, 3:]).max(1) > 1e-9)[0]: R[k] = rot(x[k, 3:]) @ R[k]
        if say: print(step, 'pairs', len(N), 'photos', n, 'step med %.4f max %.2f' % (np.median(np.hypot(*x[:, :2].T)), np.abs(x[:, :2]).max()), 'inlier share %.3f' % ((res < 3) & ok).mean(), 'angle med %.3f' % np.median(ang[ok & (res < 3)]), flush=True)
    good = ok & (res < 2.6); cnt = np.bincount(np.repeat(np.arange(len(N)), N), good, minlength=len(N)); out = dict(no=no, C=C, R=R, I=I, J=J, N=N, cnt=cnt, ang=ang, good=good, sd=None)
    if cov is not None:                                                                         # 残る誤差（位置の 3 成分と方位）
        q = mp[cov]; q = q[q >= 0]; S = np.full((n, 6), np.nan)
        for s in range(0, len(q), 64):
            t = q[s:s + 64]; E = np.zeros((6 * n, 6 * len(t))); c_ = np.arange(6 * len(t)); E[(t[:, None] * 6 + r6).ravel(), c_] = 1; X = lu.solve(E); S[t] = np.sqrt(np.maximum(X[(t[:, None] * 6 + r6).ravel(), c_], 0)).reshape(-1, 6)
        out['sd'] = S
    return out

def _log(R):
    c = np.clip((np.trace(R) - 1) / 2, -1, 1); a = math.acos(c); w = np.array([R[2, 1] - R[1, 2], R[0, 2] - R[2, 0], R[1, 0] - R[0, 1]]) / 2; return w if a < 1e-6 else w * a / math.sin(a)

def held(D, frac=.5, seed=2):
    """精度の確かめ: 空の線で位置が決まっている写真の一部を、わざと元の記録（GPS）に戻して解き、もとの答えと比べる"""
    P = F.poses(); K = PL.panos(); sd = prior(); C0, R0 = P['C'].copy(), P['R'].copy(); import poses_smooth as PS; raw = {r['id']: r for r in PS.load_raw()}; rng = np.random.default_rng(seed); no = np.unique(np.r_[D[0], D[1]]); q = np.array([k for k in no if P['use'][k] and P['kind'][k] == 'Max' and P['ids'][k] in raw]); q = q[rng.random(len(q)) < frac]
    for k in q: r = raw[P['ids'][k]]; C0[k] = np.array(r['C0']) - [E0, N0, H0]; R0[k] = rot_pano(*r['hpr']); sd[k] = [3, 3, .12, math.radians(2), math.radians(2), math.radians(8)]
    Z = solve(sd, C0, R0, D, cov=q); mp = {k: i for i, k in enumerate(Z['no'])}; i = np.array([mp[k] for k in q]); e = Z['C'][i] - P['C'][q]; e0 = C0[q] - P['C'][q]; yw = np.array([math.degrees(_log(Z['R'][a] @ P['R'][k].T)[2]) for a, k in zip(i, q)]); c = np.bincount(np.r_[Z['I'], Z['J']], np.r_[Z['cnt'], Z['cnt']], minlength=len(Z['no']))[i]; s = np.hypot(*Z['sd'][i, :2].T)
    print('held', len(q), 'before', np.percentile(np.hypot(*e0[:, :2].T), [50, 90]).round(2))
    for lo, hi in ((0, .15), (.15, .25), (.25, .4), (.4, .8), (.8, 9)):
        k = (s >= lo) & (s < hi) & (c > 30)
        if k.sum() > 3: d = np.hypot(*e[k, :2].T); print('sd %.2f-%.2f' % (lo, hi), 'n', k.sum(), 'xy p50/75/90', np.percentile(d, [50, 75, 90]).round(2), 'z', np.percentile(np.abs(e[k, 2]), [50, 90]).round(2), 'yaw', np.percentile(np.abs(yw[k]), [50, 90]).round(2))
    return Z, q

if __name__ == '__main__' and sys.argv[1] in ('match', 'match2'):
    from multiprocessing import Pool
    ids = None
    if sys.argv[1] == 'match2': LD += '2'; ix = {q: k for k, q in enumerate(F.poses()['ids'])}; ids = lonely(ix)
    n = int(sys.argv[2]); S = pairs(ids) if ids is None else pairs(ids, 3, 1); G = split(S); ce = lambda k: math.hypot(k[0] + 125 - PONT_NEUF[0], k[1] + 125 - PONT_NEUF[1]); L = sorted(G.items(), key=lambda t: ce(t[0])); print('pairs', len(S), 'cells', len(L), flush=True); t0 = time.time()
    if len(sys.argv) > 5: cx, cy, rr = map(float, sys.argv[3:6]); L = [q for q in L if math.hypot(q[0][0] + 125 - cx, q[0][1] + 125 - cy) < rr]
    with Pool(n) as p:
        for k, r in enumerate(p.imap_unordered(cell, L)): print(k + 1, len(L), *r, round(time.time() - t0), 's', flush=True)
    print('MATCH DONE', flush=True)

if __name__ == '__main__' and sys.argv[1] == 'test': held(load())

def apply(D, dry=False):
    """使えなかった写真に、つなぎ合わせで決まった位置と向きを入れる（もとの一覧は final_nolink.json に残す）。使えていた写真のうち、撮影車でないものは、誤差がはっきり小さくなったときだけ直す"""
    import shutil
    P = F.poses(); f0, f1 = OUT + '/pose/final_nolink.json', OUT + '/pose/final.json'; ids = P['ids']; C0, R0 = P['C'], P['R']; sd = prior(); no = np.unique(np.r_[D[0], D[1]]); q = np.array([k for k in no if P['kind'][k] != 'X']); Z = solve(sd, C0, R0, D, cov=q); mp = {k: i for i, k in enumerate(Z['no'])}; np_ = len(Z['no'])
    c = np.bincount(np.r_[Z['I'], Z['J']], np.r_[Z['cnt'], Z['cnt']], minlength=np_); k2 = np.bincount(np.r_[Z['I'], Z['J']], np.r_[Z['cnt'] >= 12, Z['cnt'] >= 12].astype(float), minlength=np_); gz = ground_at(Z['C'][:, 0] + E0, Z['C'][:, 1] + N0) - H0
    J = json.load(open(f0 if os.path.exists(f0) else f1)); new, fix, S = [], [], {}
    for k in q:
        i = mp[k]; s = float(np.hypot(*Z['sd'][i, :2])); dz = Z['C'][i, 2] - gz[i] - 1.9; yw = math.degrees(Z['sd'][i, 5]); mv = float(np.hypot(*(Z['C'][i, :2] - C0[k, :2])))
        ok = s < .3 and yw < .35 and c[i] >= 40 and k2[i] >= 2 and abs(np.nan_to_num(dz)) < .5; S.setdefault((bool(P['use'][k]), str(P['kind'][k])), []).append((ok, s, c[i], dz, mv))
        if not ok or (P['use'][k] and s > .75 * np.hypot(*sd[k, :2])): continue
        v = J.setdefault(ids[k], dict(kind=str(P['kind'][k]))); u = Z['sd'][i]; v.update(C=[float(a) for a in Z['C'][i] + [E0, N0, H0]], R=[float(a) for a in Z['R'][i].ravel()], us=[float(u[0]), float(u[1]), float(u[2]), math.degrees(u[5]), math.degrees(u[3]), math.degrees(u[4])], link=int(c[i])); (fix if P['use'][k] else new).append(ids[k]); v['good'] = True
    for a, v in S.items(): v = np.array(v, float); print('使えていた' if a[0] else '使えなかった', a[1], len(v), '枚 → 決まった', int(v[:, 0].sum()), '誤差 50/90 %', np.percentile(v[v[:, 0] > 0, 1], [50, 90]).round(2) if v[:, 0].any() else '', '動いた距離', np.percentile(v[v[:, 0] > 0, 4], [50, 90]).round(2) if v[:, 0].any() else '')
    print('new', len(new), 'fixed', len(fix))
    if dry: return Z, S
    if not os.path.exists(f0): shutil.copy(f1, f0)
    json.dump(J, open(f1 + '~', 'w')); os.replace(f1 + '~', f1); json.dump(dict(new=new, fix=fix), open(OUT + '/pose/linked.json', 'w'))

if __name__ == '__main__' and sys.argv[1] in ('apply', 'dry'): apply(load(), sys.argv[1] == 'dry')
