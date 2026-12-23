"""壁（チャート）に本物の写真を貼る。
1 枚の壁を見ている複数の 360° 写真を正面向きに直し、奥行きと細かなずれを合わせ、
車・人・木・柱などを「ほかの写真では見えている壁」で置き換えて、1 枚の絵にする。"""
import sys, os, json, numpy as np, cv2, time, pickle, math
from collections import OrderedDict
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import *
import panolib as PL, charts as CH
from embreex import rtcore_scene as rtcs
from embreex.mesh_construction import TriangleMesh
cv2.setNumThreads(1)
FD = OUT + '/fac'
BAD = np.zeros(20, np.float32); BAD[[0, 1, 9]] = .9; BAD[[4, 5, 6, 7, 8]] = 1; BAD[10] = 1; BAD[[11, 12, 13, 14, 15, 16, 17, 18]] = 1; BAD[3] = .3     # 壁でない度合い

_POSE = None
def poses():
    """補正済みの姿勢: ids, C (n,3), R (n,3,3), good, kind"""
    global _POSE
    if _POSE is None:
        F = json.load(open(OUT + '/pose/final.json')); ids = list(F)
        _POSE = dict(ids=ids, C=np.array([F[i]['C'] for i in ids]), R=np.array([F[i]['R'] for i in ids]).reshape(-1, 3, 3), good=np.array([F[i]['good'] for i in ids]), med=np.array([F[i]['med'] for i in ids]), kind=np.array([F[i]['kind'] for i in ids]), us=np.array([F[i]['us'] for i in ids]))
    return _POSE

class Scene:
    def __init__(s, B, X, Y, m=80):
        T = [b['T'] for b in B if len(b['T'])]
        # 地面（1 m 格子）
        x0, y0, x1, y1 = X - m, Y - m, X + 250 + m, Y + 250 + m; g = ras_window('gnd', x0, y0, x1, y1)[::2, ::2]; g = fill_nan(g)
        n, k = g.shape; xs = x0 + .25 + np.arange(k) - E0; ys = y1 - .25 - np.arange(n) - N0; XX, YY = np.meshgrid(xs, ys); V = np.stack([XX, YY, g - H0], -1).astype(np.float32)
        a, b, c, d = V[:-1, :-1], V[:-1, 1:], V[1:, :-1], V[1:, 1:]
        T += [np.stack([a, c, b], -2).reshape(-1, 3, 3), np.stack([b, c, d], -2).reshape(-1, 3, 3)]
        s.n_b = sum(len(t) for t in T[:-2]); s.tri = np.concatenate(T).astype(np.float32); s.sc = rtcs.EmbreeScene(); s.mesh = TriangleMesh(s.sc, s.tri)
    def blocked(s, P, C, eps=.35):
        """点 P (n,3) から C へ線を引いて、途中に何かあれば True"""
        d = C - P; L = np.linalg.norm(d, axis=1); d = d / L[:, None]; o = P + d * eps
        r = s.sc.run(o.astype(np.float32), d.astype(np.float32), query='OCCLUDED', dists=(L - eps).astype(np.float32))
        return r == 0 if r.dtype != bool else r

def fill_nan(g):
    m = np.isnan(g)
    if not m.any(): return g
    if m.all(): return np.zeros_like(g) + H0 + 15
    from scipy.ndimage import distance_transform_edt
    i = distance_transform_edt(m, return_distances=False, return_indices=True); return g[tuple(i)]

class Images:
    """HD 写真の使い回し（縮小の段つき）"""
    def __init__(s, n=10): s.d = OrderedDict(); s.n = n; P = PL.panos(); s.P = P
    def get(s, pid):
        if pid in s.d: s.d.move_to_end(pid); return s.d[pid]
        m = s.P['M'][s.P['idx'][pid]]; f = PL.get_pano(m, 'hd'); im = None
        if f: im = cv2.imread(f, cv2.IMREAD_REDUCED_COLOR_2 if m['cam'] == 'X' else cv2.IMREAD_COLOR)
        if im is None: s.d[pid] = None; return None
        L = [im]
        while L[-1].shape[1] > 1500: L.append(cv2.pyrDown(L[-1]))
        q = f"{PL.SEG}/{pid[:2]}/{pid}.png"; sg = cv2.imread(q, cv2.IMREAD_UNCHANGED)
        full = np.full((PL.SEG_W // 2, PL.SEG_W), 10, np.uint8); full[PL.SEG_Y0 + PL.SEG_H:] = 13          # 真下は撮影車
        if sg is not None: full[PL.SEG_Y0:PL.SEG_Y0 + PL.SEG_H] = sg
        bad = np.maximum(BAD[full], PL.self_mask(s.P['kind'][s.P['idx'][pid]])); bad = cv2.dilate(bad, np.ones((3, 3), np.uint8))
        s.d[pid] = (L, bad)
        while len(s.d) > s.n: s.d.popitem(last=False)
        return s.d[pid]

def chart_points(c, S, Z, off=0.0):
    """チャートの座標 (S, Z) → 世界の点。off = 外向きに動かす量"""
    seg = c['seg']; e = np.array([g[1] for g in seg[:-1]]) if len(seg) > 1 else np.zeros(0); k = np.searchsorted(e, S, side='right')
    A = np.array([g[2] for g in seg]); D = np.array([g[3] for g in seg]); N = np.array([g[4] for g in seg]); s0 = np.array([g[0] for g in seg])
    P = A[k] + D[k] * (S - s0[k])[..., None] + N[k] * off
    return np.concatenate([P, Z[..., None]], -1), N[k]

def uv_map(P, C, R, W, H):
    d = (P - C) @ R; r = np.linalg.norm(d, axis=-1); lon = np.arctan2(d[..., 0], d[..., 1]); lat = np.arcsin(np.clip(d[..., 2] / np.maximum(r, 1e-6), -1, 1))
    m = lon[lon.shape[0] // 2, lon.shape[1] // 2]; lon = m + (lon - m + np.pi) % (2 * np.pi) - np.pi                          # つなぎ目をまたがない
    return (lon / (2 * np.pi) + .5) * W, (.5 - lat / np.pi) * H, r

class View:
    pass

def rect(c, C, R, pyr, D, w, h, z1, off, step=16):
    """チャートを D px/m で切り出す（投影は粗い格子で計算して補間）"""
    gx = np.arange(0, w + step, step); gy = np.arange(0, h + step, step); S, T = np.meshgrid(gx / D, z1 - gy / D)
    P, _ = chart_points(c, np.clip(S, 0, None), T, off); W0 = pyr[0].shape[1]; u, v, r = uv_map(P, C, R, W0, W0 // 2)
    # 縮小の段を選ぶ
    sc = np.median(np.hypot(np.diff(u, axis=1), np.diff(v, axis=1))) / step; l = int(np.clip(np.floor(np.log2(max(sc, 1e-3)) + .35), 0, len(pyr) - 1)); im = pyr[l]; k = im.shape[1] / W0
    M = np.float32([[1 / step, 0, 0], [0, 1 / step, 0]]); fl = cv2.INTER_LINEAR | cv2.WARP_INVERSE_MAP
    mu = cv2.warpAffine((u * k - .5).astype(np.float32), M, (w, h), flags=fl, borderMode=cv2.BORDER_REPLICATE); mv = cv2.warpAffine((v * k - .5).astype(np.float32), M, (w, h), flags=fl, borderMode=cv2.BORDER_REPLICATE)
    if mu.min() < 1 or mu.max() > im.shape[1] - 2: im = np.concatenate([im[:, -im.shape[1] // 2:], im, im[:, :im.shape[1] // 2]], 1) if im.shape[1] < 4000 else im; mu = mu + (k * W0 / 2 if im.shape[1] > k * W0 + 1 else 0)
    if im.shape[1] > 32000 or mu.max() - mu.min() > 32000: pass
    return cv2.remap(im, mu, mv, cv2.INTER_LINEAR, borderMode=cv2.BORDER_WRAP), sc

def hp(g, s=6):
    g = g.astype(np.float32); g = cv2.cvtColor(g, cv2.COLOR_BGR2GRAY) if g.ndim == 3 else g; m = cv2.GaussianBlur(g, (0, 0), s); d = g - m; v = cv2.GaussianBlur(d * d, (0, 0), s * 2); return d / np.sqrt(v + 9)

def ncc(a, b, m):
    s = m.sum()
    if s < 200: return 0.0
    x, y = a[m], b[m]; x = x - x.mean(); y = y - y.mean(); return float((x * y).sum() / math.sqrt((x * x).sum() * (y * y).sum() + 1e-9))

def pick(c, scene, img, D, kmax=9, rmax=45.):
    """この壁をよく見ている写真を選ぶ"""
    P = poses(); L = c['len']; zb, zt = c['z0'], c['z1']; ns = max(3, int(L / 2.0)); nz = max(3, int((zt - zb) / 2.5))
    s = (np.arange(ns) + .5) / ns * L; z = zb + (np.arange(nz) + .5) / nz * (zt - zb); S, Z = np.meshgrid(s, z); Q, N = chart_points(c, S.ravel(), Z.ravel(), .0); N = np.c_[N, np.zeros(len(N))]
    mid = Q.mean(0); C = P['C'] - np.array([E0, N0, H0]); k = np.nonzero((np.hypot(C[:, 0] - mid[0], C[:, 1] - mid[1]) < rmax + L / 2) & P['good'])[0]
    out = []
    for i in k:
        d = C[i] - Q; r = np.linalg.norm(d, axis=1); dh = np.hypot(d[:, 0], d[:, 1]); cs = (d * N).sum(1) / np.maximum(dh, .1); f = {'X': 1074., 'Max': 916., 'osm': 916.}.get(P['kind'][i], 900.)
        ok = (cs > .22) & (r < rmax) & (r > 1.2)
        if ok.sum() < 2: continue
        dens = np.minimum(f / r * cs, f / r * dh / r)                 # 横・縦の画素の細かさ（px/m）
        if (dens[ok] > .25 * D).sum() < 2: continue
        vis = np.zeros(len(Q), bool); j = np.nonzero(ok)[0]; vis[j] = ~scene.blocked(Q[j] + N[j] * .25, np.broadcast_to(C[i], (len(j), 3)))
        if vis.sum() < 2: continue
        q = np.where(vis, np.minimum(dens / D, 1.0) * np.sqrt(np.clip(cs, 0, 1)) * (1.0 if P['kind'][i] == 'X' else .75), 0); out.append((i, q, vis))
    if not out: return [], None
    # 各点を良い写真 4 枚以上で見るように、順に選ぶ
    A = np.array([o[1] for o in out]); have = np.zeros((4, A.shape[1])); sel = []
    left = list(range(len(out)))
    while left and len(sel) < kmax:
        g = [np.maximum(A[j] - have.min(0), 0).sum() for j in left]; b = int(np.argmax(g))
        if g[b] < .04 * A.shape[1] and len(sel) >= 3: break
        if g[b] <= 0: break
        j = left.pop(b); sel.append(j); i0 = have.argmin(0); m = A[j] > have.min(0); have[i0[m], np.nonzero(m)[0]] = A[j][m]
    return [(out[j][0], A[j].reshape(nz, ns), out[j][2].reshape(nz, ns)) for j in sel], (ns, nz)

def fit_shift(ref, im, mr, mi, D, rng=.7, patch=2.6):
    """基準の絵に対する細かなずれ（升目ごとの一致探索 → 射影変換）"""
    h, w = ref.shape; p = int(patch * D / 2) * 2; r = int(rng * D); A = []; Bp = []; sc = []
    if h < p or w < p: p = min(h, w) // 2 * 2
    if p < 12: return None, 0
    ys = np.unique(np.linspace(0, h - p, max(2, int(h / p * 1.6))).astype(int)); xs = np.unique(np.linspace(0, w - p, max(2, int(w / p * 1.6))).astype(int))
    I = cv2.copyMakeBorder(im, r, r, r, r, cv2.BORDER_CONSTANT, value=0); Mi = cv2.copyMakeBorder(mi.astype(np.float32), r, r, r, r, cv2.BORDER_CONSTANT, value=0)
    for y in ys:
        for x in xs:
            if mr[y:y + p, x:x + p].mean() < .6 or Mi[y + r:y + p + r, x + r:x + p + r].mean() < .5: continue
            t = ref[y:y + p, x:x + p]
            if t.std() < .25: continue
            q = cv2.matchTemplate(I[y:y + p + 2 * r, x:x + p + 2 * r], t, cv2.TM_CCOEFF_NORMED); _, mx, _, lo = cv2.minMaxLoc(q)
            if mx < .32: continue
            dx, dy = lo[0] - r, lo[1] - r
            if 0 < lo[0] < 2 * r and 0 < lo[1] < 2 * r:                     # 小数の位置
                a, b, c_ = q[lo[1], lo[0] - 1], mx, q[lo[1], lo[0] + 1]; dx += .5 * (a - c_) / (a - 2 * b + c_ - 1e-9); a, c_ = q[lo[1] - 1, lo[0]], q[lo[1] + 1, lo[0]]; dy += .5 * (a - c_) / (a - 2 * b + c_ - 1e-9)
            else: continue
            A.append((x + p / 2, y + p / 2)); Bp.append((x + p / 2 + dx, y + p / 2 + dy)); sc.append(mx)
    if len(A) < 3: return None, len(A)
    A = np.float32(A); Bp = np.float32(Bp); d = Bp - A; md = np.median(d, 0); k = np.hypot(*(d - md).T) < .35 * D
    if k.sum() < 3: return None, int(k.sum())
    if k.sum() >= 8: H, _ = cv2.findHomography(A[k], Bp[k], cv2.RANSAC, .06 * D)
    else: H = None
    if H is None or not (.8 < H[0, 0] < 1.25 and .8 < H[1, 1] < 1.25 and abs(H[2, 0]) * w < .3 and abs(H[2, 1]) * h < .3):
        if k.sum() >= 5: M, _ = cv2.estimateAffine2D(A[k], Bp[k], method=cv2.RANSAC, ransacReprojThreshold=.07 * D)
        else: M = None
        if M is None or not (.85 < M[0, 0] < 1.18 and .85 < M[1, 1] < 1.18): m = np.median(d[k], 0); M = np.float64([[1, 0, m[0]], [0, 1, m[1]]])
        H = np.vstack([M, [0, 0, 1]])
    return H, int(k.sum())

def blend(I, W, lv=5):
    """重みつきの多段ブレンド。I: (k,h,w,3) float, W: (k,h,w)"""
    k, h, w = W.shape; lv = min(lv, int(math.log2(max(min(h, w), 8))) - 2); lv = max(lv, 1); acc = [None] * (lv + 1); wa = [None] * (lv + 1)
    for j in range(k):
        g = I[j]; m = W[j].astype(np.float32)
        for l in range(lv + 1):
            if l < lv: d = cv2.pyrDown(g); lap = g - cv2.pyrUp(d, dstsize=(g.shape[1], g.shape[0]))
            else: lap = g
            t = lap * m[..., None]; acc[l] = t if acc[l] is None else acc[l] + t; wa[l] = m if wa[l] is None else wa[l] + m
            if l < lv: g = d; m = cv2.pyrDown(m)
    out = acc[lv] / np.maximum(wa[lv], 1e-4)[..., None]
    for l in range(lv - 1, -1, -1): a = acc[l] / np.maximum(wa[l], 1e-4)[..., None]; out = cv2.pyrUp(out, dstsize=(a.shape[1], a.shape[0])) + a
    return out

def warp_h(im, H, D0, D1, size, fl=cv2.INTER_LINEAR):
    """D0 px/m で求めた射影変換を D1 px/m の絵に使う"""
    s = D1 / D0; S = np.diag([s, s, 1.0]); return cv2.warpPerspective(im, S @ H @ np.linalg.inv(S), size, flags=fl | cv2.WARP_INVERSE_MAP, borderMode=cv2.BORDER_REPLICATE)

def fuse(c, scene, img, D=40, dbg=None):
    """1 つのチャートの絵を作る。戻り値 dict(img, cov, ...)"""
    sel, shp = pick(c, scene, img, D)
    if not sel: return None
    P = poses(); O = np.array([E0, N0, H0]); L, z0, z1 = c['len'], c['z0'], c['z1']; w, h = max(8, int(round(L * D))), max(8, int(round((z1 - z0) * D)))
    V = []
    for i, q, vis in sel:
        z = img.get(P['ids'][i])
        if z is None: continue
        v = View(); v.i = i; v.pyr, v.bad = z; v.C = P['C'][i] - O; v.R = P['R'][i]; v.q = q; v.vis = vis; V.append(v)
    if not V: return None
    # 粗い絵（12 px/m）で奥行きを探す
    d1 = 12.; w1, h1 = max(6, int(L * d1)), max(6, int((z1 - z0) * d1))
    def low(v, off):
        a, _ = rect(c, v.C, v.R, v.pyr, d1, w1, h1, z1, off, step=6); return hp(a, 5)
    for v in V:
        v.m1 = cv2.resize(v.vis.astype(np.float32)[::-1], (w1, h1), interpolation=cv2.INTER_LINEAR) > .5
        b, _ = rect(c, v.C, v.R, [v.bad], d1, w1, h1, z1, 0, step=6); v.m1 &= b < .5
    V.sort(key=lambda v: -float((v.q * cv2.resize(v.m1.astype(np.float32)[::-1], (v.q.shape[1], v.q.shape[0]), interpolation=cv2.INTER_AREA)).sum())); top = V[:5]; offs = np.arange(-.8, .81, .1); best = (0.0, 0.0); prof = []
    if len(top) >= 2 and w1 >= 16 and h1 >= 16:
        for off in offs:
            G = [low(v, off) for v in top]; s = n = 0.
            for a in range(len(top)):
                for b in range(a + 1, len(top)):
                    m = top[a].m1 & top[b].m1; k = m.sum()
                    if k > 150: s += ncc(G[a], G[b], m) * k; n += k
            prof.append(s / n if n else 0)
        j = int(np.argmax(prof)); best = (prof[j] - np.median(prof), float(offs[j])) if prof[j] > .08 else (0., 0.)
        if 0 < j < len(offs) - 1 and best[0] > .03: a, b, e = prof[j - 1], prof[j], prof[j + 1]; best = (best[0], float(offs[j] + .05 * (a - e) / (a - 2 * b + e - 1e-9)))
        if best[0] < .03: best = (0., 0.)
    off = best[1]
    # 細かなずれ: いちばん良い写真を基準に
    G = [low(v, off) for v in V]; ref = V[0]; ref.H = np.eye(3); ref.nm = 99
    for v, g in zip(V[1:], G[1:]):
        H, n = fit_shift(G[0], g, ref.m1, v.m1, d1); v.H = H; v.nm = n
        if H is None: v.H = np.eye(3)
    # 本番の解像度
    I = np.zeros((len(V), h, w, 3), np.float32); Wt = np.zeros((len(V), h, w), np.float32); valid = np.zeros((len(V), h, w), np.float32)
    for k, v in enumerate(V):
        a, sc = rect(c, v.C, v.R, v.pyr, D, w, h, z1, off); b, _ = rect(c, v.C, v.R, [v.bad], D, w, h, z1, off)
        if k > 0 and v.nm >= 3:
            a = warp_h(a, v.H, d1, D, (w, h)); b = warp_h(b, v.H, d1, D, (w, h))
            # 2 回目: 細かい絵で ±12 cm
            d2 = min(D, 24.); w2, h2 = int(L * d2), int((z1 - z0) * d2)
            if w2 > 30 and h2 > 30:
                r2 = hp(cv2.resize(I[0], (w2, h2), interpolation=cv2.INTER_AREA), 8); a2 = hp(cv2.resize(a, (w2, h2), interpolation=cv2.INTER_AREA), 8); mr = cv2.resize(valid[0], (w2, h2), interpolation=cv2.INTER_AREA) > .5; ma = cv2.resize((b < .5).astype(np.float32), (w2, h2), interpolation=cv2.INTER_AREA) > .5
                H2, n2 = fit_shift(r2, a2, mr, ma, d2, rng=.16, patch=2.0)
                if H2 is not None: a = warp_h(a, H2, d2, D, (w, h)); b = warp_h(b, H2, d2, D, (w, h))
        I[k] = a; vis = cv2.resize(v.vis.astype(np.float32)[::-1], (w, h), interpolation=cv2.INTER_LINEAR); q = cv2.resize(v.q.astype(np.float32)[::-1], (w, h), interpolation=cv2.INTER_LINEAR)
        ok = np.clip((vis - .35) * 3, 0, 1) * np.clip(1 - b * 1.15, 0, 1)
        if k > 0 and v.nm < 3: ok = ok * .25                                       # ずれを確かめられなかった写真
        valid[k] = ok; Wt[k] = np.maximum(q, .02)
    # 色合わせ（重なる所の中央値の比）
    s = max(1, int(D / 10)); Is = I[:, ::s, ::s]; vs = valid[:, ::s, ::s] > .5
    gain = np.ones((len(V), 3), np.float32)
    done = [0]
    for k in range(1, len(V)):
        m = vs[k] & vs[0]
        if m.sum() < 60:
            u = np.zeros_like(m); acc = np.zeros(Is.shape[1:], np.float32)
            for j in done: t = vs[j] & ~u; acc[t] = Is[j][t] * gain[j]; u |= t
            m = vs[k] & u
            if m.sum() < 60: done.append(k); continue
            r = (acc[m] + 4) / (Is[k][m] + 4)
        else: r = (Is[0][m] + 4) / (Is[k][m] + 4)
        gain[k] = np.clip(np.median(r, 0), .35, 2.8); done.append(k)
    I *= gain[:, None, None, :]
    # 多数決: 中央値から外れた画素（車・人・標識・街灯・木）を落とす
    n = len(V); d3 = 10.; w3, h3 = max(4, int(L * d3)), max(4, int((z1 - z0) * d3)); J = np.stack([cv2.resize(cv2.GaussianBlur(np.clip(I[k], 0, 320), (0, 0), D / d3 * .5), (w3, h3), interpolation=cv2.INTER_AREA) for k in range(n)]); vj = np.stack([cv2.resize(valid[k], (w3, h3), interpolation=cv2.INTER_AREA) for k in range(n)])
    cnt = (vj > .5).sum(0); Jm = np.where(vj[..., None] > .5, J, np.nan)
    with np.errstate(all='ignore'):
        import warnings
        with warnings.catch_warnings(): warnings.simplefilter('ignore'); med = np.nanmedian(Jm, 0)
    agree = np.ones((n, h3, w3), np.float32)
    for k in range(n):
        e = np.abs(np.log((J[k] + 12) / (np.nan_to_num(med, nan=0) + 12))).max(-1); a = np.exp(-(e / .30) ** 2); agree[k] = np.where(cnt >= 3, a, np.where(cnt == 2, .5 + .5 * a, 1))
    for k in range(n): Wt[k] *= valid[k] * cv2.resize(cv2.GaussianBlur(agree[k], (0, 0), 1.2), (w, h), interpolation=cv2.INTER_LINEAR) ** 2
    # 写真の切り替わりを滑らかに: 重みをぼかして、ほぼ 1 枚を選ぶ
    sm = np.stack([cv2.resize(cv2.GaussianBlur(cv2.resize(Wt[k], (w3, h3), interpolation=cv2.INTER_AREA), (0, 0), 2.2), (w, h), interpolation=cv2.INTER_LINEAR) for k in range(n)]); sm[0] *= 1.25; sm *= np.clip(valid * 4, 0, 1)
    tot = sm.max(0); lab = sm.argmax(0); M = np.stack([(lab == k) & (tot > 1e-3) for k in range(n)]).astype(np.float32)
    # 有効でない所は後で埋める。ブレンドの前に、各写真の無効な所をほかの写真の値で埋めておく
    base = np.zeros((h, w, 3), np.float32); ok = tot > 1e-3
    for k in range(n): base += I[k] * M[k][..., None]
    for k in range(n): t = valid[k] < .3; I[k][t] = base[t]
    out = blend(I, M + 1e-6) if n > 1 else base
    cov = ok.astype(np.float32); out = np.clip(out, 0, 255)
    res = dict(img=out.astype(np.uint8), cov=cov, lab=lab.astype(np.uint8), ids=[P['ids'][v.i] for v in V], off=off, conf=float(best[0]), nm=[v.nm for v in V], gain=gain, D=D, q=float((tot * ok).sum() / max(ok.sum(), 1)))
    if dbg is not None: res['views'] = I / gain[:, None, None, :]; res['valid'] = valid
    return res
