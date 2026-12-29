"""写真の位置と向きの仕上げ: 1 枚ごとに決めた位置（空の線）に、次の 3 つを足して、全部の写真を同時に解く。
  1. となりの写真との見くらべ（poses_link.py の点。いままで調べていなかった組を足す）
  2. 地面の模様を、5 cm と 20 cm の航空写真に合わせた時のずれ
  3. 測量の点で位置の分かっている柱が、写真に写っている向き
使い方: python3 poses_net.py match <並列>      → $OUT/pose/link3/<X>_<Y>.npz"""
import pickle, sys, os, json, math, time, glob
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
for k in ('OMP_NUM_THREADS', 'OPENBLAS_NUM_THREADS'): os.environ.setdefault(k, '1')
import numpy as np
from common import *
import facades as F, poses_link as PK

def known():
    """もう見くらべた組（あとで位置を直した写真のものは除く）"""
    P = F.poses(); ix = {str(q): k for k, q in enumerate(P['ids'])}; bad = PK.again(); S = set()
    for d in ('link', 'link2'):
        for f in glob.glob(f'{OUT}/pose/{d}/*_*.npz'):
            z = np.load(f)
            for a, b in zip(z['a'], z['b']):
                if d == 'link' and (str(a) in bad or str(b) in bad): continue
                i, j = ix.get(str(a)), ix.get(str(b))
                if i is not None and j is not None: S.add((min(i, j), max(i, j)))
    return S

def match(n):
    from multiprocessing import Pool
    P = F.poses(); C = P['C']; r = np.hypot(C[:, 0] + E0 - PONT_NEUF[0], C[:, 1] + N0 - PONT_NEUF[1]); ids = [int(i) for i in np.nonzero((P['kind'] == 'Max') & P['use'] & (r < 2700))[0]]; S = sorted(set(PK.pairs(ids, 4, 1)) - known()); PK.LD = OUT + '/pose/link3'
    G = {}
    for i, j in S: G.setdefault((int((C[i, 0] + E0) // 250 * 250), int((C[i, 1] + N0) // 250 * 250)), []).append((i, j))
    for v in G.values(): v.sort(key=lambda p: (round((C[p[0], 0] + C[p[0], 1]) / 30), p))
    L = sorted(G.items(), key=lambda t: math.hypot(t[0][0] + 125 - PONT_NEUF[0], t[0][1] + 125 - PONT_NEUF[1])); print('pairs', len(S), 'cells', len(L), flush=True); t0 = time.time()
    with Pool(n) as p:
        for k, q in enumerate(p.imap_unordered(PK.cell, L)): print(k + 1, len(L), *q, round(time.time() - t0), 's', flush=True)
    print('MATCH DONE', flush=True)

_CN = {}
def corners(X, Y, pad=40):
    """升とまわりの建物の、縦の角の線: (n, 6) = x, y, 地面, 上の高さ, 前の壁の向き, 次の壁の向き（rad。外がわは進む向きの右）と、見えるかを調べるための壁 (m, 4)"""
    import pickle, shapely
    if (X, Y) in _CN: return _CN[X, Y]
    K = []; G = []
    for a in (-250, 0, 250):
        for b in (-250, 0, 250):
            f = f'{OUT}/bld/{X + a}_{Y + b}.pkl'
            if not os.path.exists(f): continue
            for r in pickle.load(open(f, 'rb')):
                h = r['h'] or 0
                if h < 2.4: continue
                g = shapely.from_wkb(r['poly'])
                for q in (g.geoms if g.geom_type == 'MultiPolygon' else [g]):
                    for c in (q.exterior, *q.interiors):
                        c = np.array(shapely.simplify(c, .06).coords)[:-1, :2] - [E0, N0]; m = (c > [X - E0 - pad, Y - N0 - pad]).all(1) & (c < [X - E0 + 250 + pad, Y - N0 + 250 + pad]).all(1)
                        if not m.any() or len(c) < 3: continue
                        n = np.roll(c, -1, 0); d = n - c; t = np.arctan2(d[:, 1], d[:, 0]); pv = np.roll(t, 1); G += [(*c[k], *n[k]) for k in range(len(c)) if m[k] or m[(k + 1) % len(c)]]; tn = np.abs((t - pv + np.pi) % (2 * np.pi) - np.pi)
                        for k in np.flatnonzero(m & (tn > .42)): K.append((*c[k], r['zg'], r['zg'] + h, pv[k], t[k]))
    if len(_CN) > 6: _CN.clear()
    _CN[X, Y] = (np.array(K).reshape(-1, 6), np.array(G).reshape(-1, 4)); return _CN[X, Y]

OW = np.arange(-1.35, 1.351, .03); SL = (-.022, 0., .022)
def lines(i, rmax=24., nmax=22, C=None, R=None):
    """写真 i から見える建物の角ごとに、そのまわりの縦の線（色の境目）を拾う → [(方位 rad, 距離, [(横のずれ m, 強さ)…], 種類)]。種類: 2 = 壁の終わり（うしろが遠い）, 1 = 両がわとも見える角や、となりの家との境"""
    import cv2, poles as PO, panolib as PL
    P = F.poses(); C = P['C'][i] if C is None else C; R = P['R'][i] if R is None else R; X, Y = int((C[0] + E0) // 250 * 250), int((C[1] + N0) // 250 * 250); K, G = corners(X, Y)
    if not len(K): return []
    d = np.hypot(K[:, 0] - C[0], K[:, 1] - C[1]); k = (d > 2.6) & (d < rmax); K, d = K[k], d[k]
    if not len(K): return []
    e = (K[:, :2] - C[:2]) / d[:, None]; face = lambda t: e[:, 0] * np.sin(t) - e[:, 1] * np.cos(t)             # 壁の外向き (sin t, -cos t) と視線の向きの内積: 負なら、こちらを向いた壁
    a, b = face(K[:, 4]) < -.05, face(K[:, 5]) < -.05; k = a | b; K, d, e, a, b = K[k], d[k], e[k], a[k], b[k]
    if not len(K): return []
    near = np.hypot((G[:, 0] + G[:, 2]) / 2 - C[0], (G[:, 1] + G[:, 3]) / 2 - C[1]) < rmax + 25; N = G[near]; v = ~PK.blocked(C[:2], K[:, :2] - e * .10, N); K, d, e, a, b = K[v], d[v], e[v], a[v], b[v]
    o = np.argsort(d); done = []; L = []; id = str(P['ids'][i]); im = cv2.imread(f'{PL.PANO}/sd/{id[:2]}/{id}.jpg') if hasattr(PL, 'PANO') else None
    if im is None: p = PL.get_pano(PL.panos()['M'][PL.panos()['idx'][id]], 'sd'); im = cv2.imread(p) if p else None
    if im is None: return []
    class V_: pass
    V = V_(); V.C, V.R = C[None], R[None]; bad = (PL.self_mask(str(P['kind'][i]), 2048, PL.panos()['M'][PL.panos()['idx'][id]]) > 0).astype(np.uint8); im = im if im.shape[1] == 2048 else cv2.resize(im, (2048, 1024), interpolation=cv2.INTER_AREA)
    sg = np.zeros((1024, 2048), np.uint8); sg[PL.SEG_Y0:PL.SEG_Y0 + PL.SEG_H] = PL.seg(PL.panos()['M'][PL.panos()['idx'][id]]); bad |= ((sg == 8) | (sg == 11) | (sg == 13) | (sg == 14) | (sg == 15)).astype(np.uint8)      # 木・人・車
    for q in o:
        x, y, z0, z1 = K[q, :4]; near_ = [w for w in done if math.hypot(w[0] - x, w[1] - y) < .3]
        if near_: near_[0][2][0] = 1; continue                                                   # となりの家の角と同じ所 = 家の境目
        h1 = min(z1 - z0 - .45, 9.); h0 = max(1.5, h1 * .28)
        if h1 - h0 < .8: continue
        H = np.arange(h0, h1, .08); S = PO.strip(V, 0, x, y, z0, OW, H); A = PO.samp(im, V, 0, S).astype(np.float32); M = PO.samp(bad, V, 0, S) < .5; w = max(2, int(round((.07 + .0035 * d[q]) / .03))); T = np.log(cv2.GaussianBlur(A, (0, 0), 1.) + 12); T = T @ np.float32([[.333, -.5, .0], [.333, .0, -.5], [.333, .5, .5]]); T[..., 1:] *= 1.6; wd = 2 * w
        B = cv2.blur(T, (wd, 1), borderType=cv2.BORDER_REPLICATE); D = np.roll(B, -w - 1, 1) - np.roll(B, w, 1); D[:, :wd + 1] = 0; D[:, -wd - 1:] = 0; ok = cv2.erode(M.astype(np.uint8), np.ones((1, wd + 1), np.uint8)); best = []
        for sl in SL:
            sh = np.round(sl * (H - H.mean()) / .03).astype(int); Q = np.stack([np.roll(D[r], -sh[r], 0) for r in range(len(H))]); O_ = np.stack([np.roll(ok[r], -sh[r], 0) for r in range(len(H))]).astype(np.float32); n = O_.sum(0); m = (Q * O_[..., None]).sum(0) / np.maximum(n, 1)[:, None]; s = np.linalg.norm(m, axis=1); c = ((Q * m).sum(-1) > .25 * s ** 2).astype(np.float32); c = (c * O_).sum(0) / np.maximum(n, 1); s = s * np.clip((c - .45) / .4, 0, 1) * (n > max(5, .35 * len(H))) * (1 - 3 * abs(sl)); best.append(s)
        s = np.max(best, 0); pk = [r for r in range(2, len(s) - 2) if s[r] > .035 and s[r] == s[r - 2:r + 3].max()]; pk = sorted(pk, key=lambda r: -s[r]); keep = []
        for r in pk:
            if all(abs(OW[r] - OW[u]) > .13 for u in keep): keep.append(r)
            if len(keep) >= 7: break
        kd = [2 if a[q] != b[q] else 1]; done.append((x, y, kd))
        if keep: L.append((math.atan2(e[q, 0], e[q, 1]), float(d[q]), [(float(OW[r]), float(s[r])) for r in keep], kd, (float(x), float(y))))
        if len(L) >= nmax: break
    return L

def fit(L, sd, say=False):
    """角の線がいちばんそろう、写真のずれ（dx, dy, 向き）を探す。sd = もとの誤差の見こみ (m, m, rad) → dict(p, sc もとの点, 点, 情報行列, 数) か None"""
    if len(L) < 3: return None
    A = np.array([[math.cos(a), -math.sin(a), e] for a, e, *_ in L]); nm = max(len(q[2]) for q in L); O = np.full((len(L), nm), 99.); S = np.zeros((len(L), nm))
    for k, q in enumerate(L):
        for m, (o, s) in enumerate(q[2]): O[k, m], S[k, m] = o, min(s / .16, 1.) ** .7
    sg = np.sqrt(.085 ** 2 + (.0045 * A[:, 2]) ** 2); wk = 1 / (1 + (A[:, 2] / 16) ** 2)
    def score(p, soft=1.):
        r = O[None] + (np.atleast_2d(p) @ A.T)[..., None]; return (np.max(S[None] * np.exp(-(r / (sg[None, :, None] * soft)) ** 2 / 2), -1) * wk).sum(-1) - .10 * ((np.atleast_2d(p) / sd) ** 2).sum(-1)
    g = np.arange(-1.2, 1.21, .1); ps = np.radians(np.arange(-2.4, 2.41, .3)); U = np.stack(np.meshgrid(g, g, ps, indexing='ij'), -1).reshape(-1, 3); U = U[((U / sd) ** 2).sum(1) < 14]; v = np.concatenate([score(U[k:k + 4000], 1.5) for k in range(0, len(U), 4000)]); o = np.argsort(-v)[:12]; best = None
    for p in U[o]:
        p = p.copy()
        for soft in (1.5, 1.2, 1., 1.):
            r = O + (A @ p)[:, None]; e = S * np.exp(-(r / (sg[:, None] * soft)) ** 2 / 2); m = e.argmax(1); w = e[np.arange(len(L)), m] * wk / (sg * soft) ** 2; r = O[np.arange(len(L)), m]; H = (A * w[:, None]).T @ A + np.diag(.2 / np.array(sd) ** 2); p = -np.linalg.solve(H, (A * w[:, None]).T @ r)
        s = float(score(p)[0])
        if best is None or s > best[0]: best = (s, p, H, e.max(1))
    alt = v[(np.hypot(*(U[:, :2] - best[1][:2]).T) > .45)]; return dict(p=best[1], s=best[0], s0=float(score(np.zeros(3))[0]), alt=float(alt.max()) if len(alt) else 0., H=best[2], hit=best[3], n=len(L))

GP, GRAD = .1, 6.6
def gb(a, s):
    import cv2; return cv2.GaussianBlur(a, (0, 0), s, borderType=cv2.BORDER_REPLICATE)
def nb(a, w, s): v = gb(w, s); return gb(a * (w[..., None] if a.ndim == 3 else w), s) / np.maximum(v, 1e-3)[..., None] if a.ndim == 3 else gb(a * w, s) / np.maximum(v, 1e-3)
def bands(L, w):
    """明るさと色みの、こまかい模様（10 cm〜1.5 m）だけを残す: (n, n, 2)"""
    l = L.mean(-1); c = (L[..., 2] - L[..., 0]) * .9; O = []
    for a, k in ((l, 1.), (c, 1.)): f = nb(a, w, 1.2) - nb(a, w, 12.); O.append(np.clip(f, -.35, .35) * k)
    return np.stack(O, -1).astype(np.float32)

class Ref:
    """升のまわりの航空写真 2 種類（0.1 m）の模様と、使える所"""
    def __init__(s, X, Y, m=12):
        import cv2, pack as PA, ground as GR, shapely
        s.x0, s.y1, s.n = X - m - E0, Y + 250 + m - N0, int(round((250 + 2 * m) / GP)); s.z = GR.dtm(X, Y); q = int(2 * (250 + 2 * m)); fit_ = lambda a, it=cv2.INTER_AREA: a if a.shape[0] == q else cv2.resize(a.astype(np.float32), (q, q), interpolation=it); W = lambda k: ras_window(k, X - m, Y - m, X + 250 + m, Y + 250 + m).astype(np.float32); gn = fit_(F.fill_nan(W('gnd'))); hi = lambda k: fit_(np.nan_to_num(W(k), nan=-99.), cv2.INTER_NEAREST) - gn > 1.9; vh, bd = hi('veg'), hi('bld')
        up = lambda a: cv2.resize(a.astype(np.float32), (s.n, s.n), interpolation=cv2.INTER_LINEAR); s.R = {}
        for k in ('pcrs', 'hr'):
            a = PA.ortho_tile(X - m, Y - m, X + 250 + m, Y + 250 + m, s.n, k); L = np.log(a.astype(np.float32) + 8); bad = cv2.dilate((vh | bd).astype(np.uint8), np.ones((3, 3) if k == 'pcrs' else (5, 5), np.uint8)); w = (a.max(-1) > 0) * (1 - np.clip(up(bad) * 1.6, 0, 1)); s.R[k] = (bands(L, w.astype(np.float32)), w.astype(np.float32))

def gpatch(i, z, C=None, R=None):
    """写真 i の足元の地面を、上から見た絵にする（0.1 m）"""
    import cv2, ground as GR, panolib as PL
    P = F.poses(); C = (P['C'][i] if C is None else C).copy(); R = P['R'][i] if R is None else R; id = str(P['ids'][i]); m = PL.panos()['M'][PL.panos()['idx'][id]]; p = PL.get_pano(m, 'sd'); im = cv2.imread(p) if p else None
    if im is None: return None
    n = int(2 * GRAD / GP); x0 = round((C[0] - GRAD) / GP) * GP; y1 = round((C[1] + GRAD) / GP) * GP; a = GR.ipm(C, R, im, x0, y1, n, n, GP, z, 6); full = np.full((PL.SEG_W // 2, PL.SEG_W), 13, np.uint8); full[PL.SEG_Y0:PL.SEG_Y0 + PL.SEG_H] = PL.seg(m); ok = np.isin(full, (0, 1, 9)).astype(np.uint8); ok = ok & (PL.self_mask(str(P['kind'][i]), PL.SEG_W, m) < .5); ok = cv2.erode(ok.astype(np.uint8), np.ones((5, 5), np.uint8)); w = GR.ipm(C, R, ok * 255, x0, y1, n, n, GP, z, 6).astype(np.float32) / 255; gx = x0 + (np.arange(n) + .5) * GP - C[0]; gy = y1 - (np.arange(n) + .5) * GP - C[1]; r = np.hypot(*np.meshgrid(gx, gy)); w = np.where((r < GRAD) & (r > .8), w, 0) * np.clip(1.25 - (r / GRAD) ** 2 * .6, 0, 1); w[w < .5] = 0
    if w.sum() < 900: return None
    return dict(f=bands(np.log(a.astype(np.float32) + 8), w), w=w, x0=x0, y1=y1, n=n, C=C, a=a)

YW = np.arange(-2.5, 2.51, .5); SC = (.93, 1., 1.07); SH = 14
def gfit(i, ref, C=None, R=None, dbg=False):
    """足元の絵を、少しずつ動かして航空写真に重ねる → dict(p=(dx, dy, 向き rad), sc 倍率, q 合い方, alt 2 番めの山, H 情報行列, n) か None"""
    import cv2
    v = gpatch(i, ref.z, C, R)
    if v is None: return None
    n = v['n']; c0, r0 = int(round((v['x0'] - ref.x0) / GP)), int(round((ref.y1 - v['y1']) / GP)); a, b = r0 - SH, c0 - SH
    if a < 0 or b < 0 or a + n + 2 * SH > ref.n or b + n + 2 * SH > ref.n: return None
    cu, cv_ = (v['C'][0] - v['x0']) / GP - .5, (v['y1'] - v['C'][1]) / GP - .5; T = {}; mt = lambda A, B: cv2.matchTemplate(np.ascontiguousarray(A, np.float32), np.ascontiguousarray(B, np.float32), cv2.TM_CCORR); TOT = 0.; NEF = 0.
    ks = [k for k in ('pcrs', 'hr') if ref.R[k][1][a:a + n + 2 * SH, b:b + n + 2 * SH].mean() > .25]
    if not ks: return None
    S = np.zeros((len(YW), len(SC), 2 * SH + 1, 2 * SH + 1), np.float32)
    for iy, yw in enumerate(YW):
        for is_, sc in enumerate(SC):
            M = cv2.getRotationMatrix2D((cu, cv_), -yw, sc); f = cv2.warpAffine(v['f'], M, (n, n)); w = cv2.warpAffine(v['w'], M, (n, n)); fw = f * w[..., None]
            for k in ks:
                rf, rw = ref.R[k]; rf, rw = rf[a:a + n + 2 * SH, b:b + n + 2 * SH], rw[a:a + n + 2 * SH, b:b + n + 2 * SH]; num = sum(mt(rf[..., q] * rw, fw[..., q]) for q in (0, 1)); e1 = mt(rw, w * (f ** 2).sum(-1)); e2 = mt(rw * (rf ** 2).sum(-1), w); cov = mt(rw, w); ncc = num / np.sqrt(np.maximum(e1 * e2, 1e-6)); S[iy, is_] += np.where(cov > 700, np.clip(ncc, 0, 1) ** 2 * np.sqrt(np.maximum(cov, 0) / 4000.), 0) * (1. if k == 'pcrs' else .8)
    j = np.unravel_index(S.argmax(), S.shape); q = float(S[j]); dx, dy = (j[3] - SH) * GP, -(j[2] - SH) * GP; B = S.max((0, 1)); yy, xx = np.mgrid[-SH:SH + 1, -SH:SH + 1]; far = np.hypot(xx - (j[3] - SH), yy - (j[2] - SH)) > 4.5; alt = float(B[far].max())
    # 山のとがり方（向きと倍率も動かしたうえでの、いちばんよい値）から、どの方向がよく決まるか
    g = lambda u, w: float(B[np.clip(j[2] + w, 0, 2 * SH), np.clip(j[3] + u, 0, 2 * SH)]); k = 3; xxd = (2 * q - g(k, 0) - g(-k, 0)) / (k * GP) ** 2; yyd = (2 * q - g(0, k) - g(0, -k)) / (k * GP) ** 2; xyd = -(g(k, -k) + g(-k, k) - g(k, k) - g(-k, -k)) / (4 * (k * GP) ** 2)
    return dict(p=(dx, dy, math.radians(float(YW[j[0]]))), sc=SC[j[1]], q=q, alt=alt, D=(xxd, yyd, xyd), n=float(v['w'].sum()), edge=bool(j[2] in (0, 2 * SH) or j[3] in (0, 2 * SH)))

def residual(PO, dsm, S, W, C, Rd, sk=None):
    """空の線の点ごとの、角度のずれ（度）と、m にしたずれ、重み、計算用の値"""
    sk = PO.skyline(dsm.B, dsm.V, dsm.x0, dsm.y1, C[0], C[1], C[2], PO.NAZ, 180) if sk is None else sk; Q = PO.model_points(sk, C); th, ph, q, D = PO.angles(Q, C, Rd); r, gu, gv = PO.sample(S, th, ph); w = W[np.clip(((PO.PH1 - ph) / PO.DEG).astype(int), 0, PO.NPH - 1), (th / PO.DEG).astype(int) % PO.NAZ]; return Q, th, ph, q, D, r, gu, gv, w

def descend(PO, dsm, S, W, C0, p0, sig, scales):
    """p0 から、空の線のずれを小さくする（ずれは角度と m の両方で見る）→ p, 情報行列（空の線だけのぶん）, (合う割合 fm, 中央値 mm, fr, med, 数)"""
    p = np.array(p0, float); pr = p.copy(); sig = np.array(sig, float); eps = .05
    for it, sc in enumerate(scales):
        C = C0 + p[:3]; Q = PO.model_points(PO.skyline(dsm.B, dsm.V, dsm.x0, dsm.y1, C[0], C[1], C[2], PO.NAZ, 180), C)
        if len(Q) < 60: return None
        for inner in range(3):
            Rd = PO.small_rot(*p[3:]); C = C0 + p[:3]; th, ph, q, D = PO.angles(Q, C, Rd); r, gu, gv = PO.sample(S, th, ph); w0 = W[np.clip(((PO.PH1 - ph) / PO.DEG).astype(int), 0, PO.NPH - 1), (th / PO.DEG).astype(int) % PO.NAZ]; d = np.hypot(D, q[:, 2]); tol = np.clip(np.degrees(.16 / np.maximum(d, 1.)), .30, 1.6); u = r / tol; w = w0 / (1 + (u / (sc / .35)) ** 2) ** 2; J = np.zeros((len(Q), 6))
            for k in range(6):
                p2 = p.copy(); p2[k] += eps; t2, f2, _, _ = PO.angles(Q, C0 + p2[:3], PO.small_rot(*p2[3:]) if k >= 3 else Rd); J[:, k] = (gu * ((t2 - th + 180) % 360 - 180) + gv * (f2 - ph)) / eps / tol
            m = max(len(Q) / 40., 1.); A = (J * w[:, None]).T @ J / m; g = (J * w[:, None]).T @ u / m; dp = -np.linalg.solve(A + np.diag(1 / sig ** 2), g + (p - pr) / sig ** 2); dp = np.clip(dp, -.8, .8); p = p + dp
            if np.abs(dp).max() < .004: break
    C = C0 + p[:3]; Q, th, ph, q, D, r, gu, gv, w0 = residual(PO, dsm, S, W, C, PO.small_rot(*p[3:])); g = w0 > 0
    if g.sum() < 60: return None
    ar = np.abs(r[g]); am = np.radians(ar) * np.hypot(D[g], q[g, 2]); return p, A, (float(((am < .25) | (ar < .6)).mean()), float(np.median(am)), float((ar < .7).mean()), float(np.median(ar)), int(g.sum()))

def sky(i, C=None, R=None, rad=2.2, step=.55, nk=4):
    """写真 i の空の線を、いまの位置のまわりの細かい出発点から合わせ直す → [いまの位置の合い方, [(ずれ 6, 情報行列, 合い方), …よい順]]"""
    import pose as PO, poses_run as PR, panolib as PL
    P = F.poses(); C0 = (P['C'][i] if C is None else C) + [E0, N0, H0]; R0 = P['R'][i] if R is None else R; sg = PR.prep(PL.panos()['idx'][str(P['ids'][i])]); dsm = PR.dsm_for(C0[0], C0[1]); S, W, _ = PO.sky_sdf(PO.level_labels(sg, R0)); Q, th, ph, q, D, r, gu, gv, w = residual(PO, dsm, S, W, C0, np.eye(3)); g = w > 0
    if g.sum() < 60: return None
    ar = np.abs(r[g]); am = np.radians(ar) * np.hypot(D[g], q[g, 2]); now = (float(((am < .25) | (ar < .6)).mean()), float(np.median(am)), float((ar < .7).mean()), float(np.median(ar)), int(g.sum())); n = int(rad / step); B = []; YW_ = np.arange(-3, 3.01, .75)
    for a in range(-n, n + 1):
        for b in range(-n, n + 1):
            if a * a + b * b > n * n + 1: continue
            C1 = C0 + (a * step, b * step, 0); ix, iy = int((C1[0] - dsm.x0) * 4), int((dsm.y1 - C1[1]) * 4)
            if dsm.B[iy, ix] > -1e8: continue
            sk = PO.skyline(dsm.B, dsm.V, dsm.x0, dsm.y1, C1[0], C1[1], C1[2], 360, 120); tb, tv = sk[:, 0], sk[:, 3]; ok = (tb > .05) & (tv < tb - .01)
            if ok.sum() < 40: continue
            t_ = np.nonzero(ok)[0].astype(float); f_ = np.degrees(np.arctan(tb[ok])); jv = np.clip(((PO.PH1 - f_) / PO.DEG).astype(int), 0, PO.NPH - 1); u = (((t_[None] - YW_[:, None]) % 360) / PO.DEG).astype(int) % PO.NAZ; tol = np.clip(np.degrees(.3 / np.maximum(sk[ok, 1] * np.hypot(1, tb[ok]), 1.)), .5, 4); e = np.minimum(np.abs(S[jv[None], u]) / tol, 4.); w_ = W[jv[None], u]; c = (e * w_).sum(1) / np.maximum(w_.sum(1), 40); B += [(float(c[k]), a * step, b * step, float(YW_[k])) for k in np.argsort(c)[:2]]
    B.sort(); K = []
    for q in B:
        if all(math.hypot(q[1] - k[1], q[2] - k[2]) > .8 or abs(q[3] - k[3]) > 2 for k in K): K.append(q)
        if len(K) >= nk: break
    O = []
    for q in [(0, 0., 0., 0.)] + K:
        o = descend(PO, dsm, S, W, C0, [q[1], q[2], 0, q[3], 0, 0.], (1., 1., .10, 2., 1., 1.), (1.2, .7, .45, .35))
        if o is None: continue
        ix, iy = int((C0[0] + o[0][0] - dsm.x0) * 4), int((dsm.y1 - C0[1] - o[0][1]) * 4)
        if dsm.B[iy, ix] > -1e8: continue
        if all(math.hypot(o[0][0] - k[0][0], o[0][1] - k[0][1]) > .12 or abs(o[0][3] - k[0][3]) > .6 for k in O): O.append(o)
    O.sort(key=lambda o: -(o[2][0] - o[2][1] * .6)); return now, O

SF = OUT + '/pose/sky2.jsonl'
def _sky(i):
    P = F.poses(); id = str(P['ids'][i])
    try:
        z = sky(i, rad=2.2 if P['use'][i] else 4., step=.55 if P['use'][i] else .8, nk=4 if P['use'][i] else 6)
        if z is None: return dict(id=id, none=1)
        return dict(id=id, C=np.round(P['C'][i], 4).tolist(), R=np.round(P['R'][i], 7).ravel().tolist(), now=np.round(z[0], 4).tolist(), O=[[np.round(p, 4).tolist(), np.round(A, 3)[np.triu_indices(6)].tolist(), np.round(m, 4).tolist()] for p, A, m in z[1][:6]])
    except Exception as e: return dict(id=id, err=repr(e)[:160])

def skyrun(n, rmax=2700., every=False):
    """撮影車（X）以外の写真の空の線を、全部合わせ直す（途中で止めても続きから）→ $OUT/pose/sky2.jsonl"""
    from multiprocessing import Pool
    P = F.poses(); C = P['C']; r = np.hypot(C[:, 0] + E0 - PONT_NEUF[0], C[:, 1] + N0 - PONT_NEUF[1]); m = (P['kind'] != 'X') & (r < rmax) & (np.ones(len(r), bool) if every else (P['use'] | P['near'])); done = set()
    if os.path.exists(SF):
        for l in open(SF):
            if l.endswith('}\n'): done.add(json.loads(l)['id'])
    I = [int(i) for i in np.nonzero(m)[0] if str(P['ids'][i]) not in done]; I.sort(key=lambda i: (int((C[i, 0] + E0) // 250), int((C[i, 1] + N0) // 250))); print('photos', len(I), 'done', len(done), flush=True); t0 = time.time()
    with Pool(n) as p, open(SF, 'a') as f:
        for k, z in enumerate(p.imap(_sky, I, chunksize=12)):
            f.write(json.dumps(z) + '\n')
            if k % 200 == 0: f.flush(); print(k, len(I), round(time.time() - t0), 's', flush=True)
    print('SKY DONE', flush=True)

D2 = math.pi / 180
TT = np.zeros((6, 6)); TT[[0, 1, 2], [0, 1, 2]] = 1; TT[3, 5] = -1 / D2; TT[4, 3] = 1 / D2; TT[5, 4] = 1 / D2           # (dx, dy, dz, 方位°, 東の軸°, 北の軸°) = TT @ (dx, dy, dz, 東, 北, 上の軸 rad)
TI = np.linalg.inv(TT)
def load_sky():
    """sky2.jsonl → {写真の番号: [(ずれ 6（m, rad）, 情報行列, 合う割合), …]}、もとの位置"""
    P = F.poses(); ix = {str(q): k for k, q in enumerate(P['ids'])}; O = {}; now = {}; iu = np.triu_indices(6)
    for l in open(SF):
        if not l.endswith('}\n'): continue
        z = json.loads(l); i = ix.get(z['id'])
        if i is None or 'O' not in z: continue
        L = []
        for p, a, m in z['O']: A = np.zeros((6, 6)); A[iu] = a; A = A + A.T - np.diag(np.diag(A)); L.append((TI @ np.array(p), TT.T @ A @ TT, m[0], m[1]))
        O[i] = L; now[i] = z['now']

    if os.path.exists(SG):                                                                      # 解いた位置のまわりで、もう一度合わせた候補（もとの位置からのずれに直して加える）
        for l in open(SG):
            if not l.endswith('}\n'): continue
            z = json.loads(l); i = ix.get(z['id'])
            if i is None or not z.get('O'): continue
            c, r = np.array(z['C']) - P['C'][i], np.array(z['R']).reshape(3, 3); L = O.setdefault(i, []); now.setdefault(i, z['now'])
            for p, a, m in z['O']:
                A = np.zeros((6, 6)); A[iu] = a; A = A + A.T - np.diag(np.diag(A)); y = TI @ np.array(p); x = np.r_[c + y[:3], PK._log(turn(y[3:], r) @ P['R'][i].T)]; q = (x, TT.T @ A @ TT, m[0], m[1]); k = [k for k, w in enumerate(L) if np.hypot(*(w[0][:2] - x[:2])) < .15 and abs(w[0][5] - x[5]) < .009]
                if not k: L.append(q)
                elif q[2] > L[k[0]][2]: L[k[0]] = q
    return O, now

SG = OUT + '/pose/sky3.jsonl'
def _more(a):
    i, C, R = a; id = str(F.poses()['ids'][i])
    try:
        z = sky(i, C, R, rad=1.05, step=.35, nk=3)
        if z is None: return dict(id=id, none=1)
        return dict(id=id, C=np.round(C, 4).tolist(), R=np.round(R, 7).ravel().tolist(), now=np.round(z[0], 4).tolist(), O=[[np.round(p, 4).tolist(), np.round(A, 3)[np.triu_indices(6)].tolist(), np.round(m, 4).tolist()] for p, A, m in z[1][:4]])
    except Exception as e: return dict(id=id, err=repr(e)[:160])

def skymore(n):
    """となりの写真とのつながりで動いた写真の空の線を、解いた位置（net_state.pkl）のまわりで合わせ直す → sky3.jsonl"""
    from multiprocessing import Pool
    P = F.poses(); Z = pickle.load(open(OUT + '/pose/net_state.pkl', 'rb')); V = json.load(open(OUT + '/pose/net.json')); T = []
    for k, i in enumerate(Z['no']):
        i = int(i); v = V.get(str(P['ids'][i]))
        if P['kind'][i] == 'X' or v is None or not Z['cand'][k]: continue
        if Z['d2'][k] > 5 or not v['good'] and v['s'] < 3 or v['s'] > .3 and v['s'] < 3: T.append((i, Z['C'][k], Z['R'][k]))
    T.sort(key=lambda t: (int((t[1][0] + E0) // 250), int((t[1][1] + N0) // 250))); print('photos', len(T), flush=True); t0 = time.time()
    with Pool(n) as p, open(SG, 'w') as f:
        for k, z in enumerate(p.imap(_more, T, chunksize=12)):
            f.write(json.dumps(z) + '\n')
            if k % 200 == 0: f.flush(); print(k, len(T), round(time.time() - t0), 's', flush=True)
    print('SKY DONE', flush=True)

def turn(w, R): return PK.rot(w) @ R

def rank(L, u0=1.6):
    """候補のよさ（負の対数）: 合う割合と、もとの位置からの遠さ"""
    b = max(q[2] - .5 * q[3] for q in L); return np.array([24 * (b - q[2] + .5 * q[3]) + .5 * (q[0][:2] @ q[0][:2]) / u0 ** 2 + .5 * (q[0][5] / .06) ** 2 for q in L])

def best_poses(O):
    """空の線だけで選んだ、いちばんよい候補の位置"""
    P = F.poses(); C, R = P['C'].copy(), P['R'].copy()
    for i, L in O.items():
        if L: x = L[int(rank(L).argmin())][0]; C[i] = C[i] + x[:3]; R[i] = turn(x[3:], R[i])
    return C, R

def rays(Ci, Ri, Cj, Rj, A, B, fl, sw, gz):
    """2 枚に写った同じ点（壁か地面の上）が、たがいの写真でどれだけずれるか（rad と m）。片方の視線を面まで延ばして、もう片方の写真に写す"""
    ga, gb_ = A @ Ri.T, B @ Rj.T; t = sw[:, 2:] - sw[:, :2]; l = np.maximum(np.hypot(*t.T), 1e-6); nr = np.c_[t[:, 1] / l, -t[:, 0] / l, np.zeros(len(t))]; g = fl == 1; p0 = np.c_[sw[:, :2], np.zeros(len(sw))]; nr[g] = (0, 0, 1.); p0[g] = (Ci[0], Ci[1], gz)
    ca, cb = (ga * nr).sum(1), (gb_ * nr).sum(1); s = np.abs(cb) > np.abs(ca); gs, go = np.where(s[:, None], gb_, ga), np.where(s[:, None], ga, gb_); Cs, Co = np.where(s[:, None], Cj, Ci), np.where(s[:, None], Ci, Cj); cs = np.where(s, cb, ca); cs = np.where(np.abs(cs) < .05, np.where(cs < 0, -.05, .05), cs); lm = ((p0 - Cs) * nr).sum(1) / cs; ok = (lm > .8) & (lm < 60); lm = np.clip(lm, .8, 60); e = Cs + lm[:, None] * gs - Co; L = np.maximum(np.linalg.norm(e, axis=1), .5); a = np.linalg.norm(np.cross(e / L[:, None], go), axis=1); a = np.where((e * go).sum(1) > 0, a, 1.); return np.where(ok, a, 1.), L

def choose(O, D, C0, R0, say=True):
    """写真ごとの候補のうち、となりの写真とのつじつまも合う組み合わせを選ぶ（確率伝播）→ {写真: 候補の番号}、組ごとの一致"""
    I, J, N, A, B, FL, SW = D; o = np.r_[0, np.cumsum(N)]; gz = ground_at(C0[:, 0] + E0, C0[:, 1] + N0) - H0; gz = np.where(np.isfinite(gz), gz, C0[:, 2] - 1.95); lab = lambda i: O.get(i) or [(np.zeros(6), None, 0, 0)]; U = {}; E = []; pose = {}
    for i in set(I.tolist()) | set(J.tolist()):
        L = lab(i); U[i] = rank(L) if O.get(i) else np.zeros(1); pose[i] = [(C0[i] + q[0][:3], turn(q[0][3:], R0[i])) for q in L]
    for k in range(len(N)):
        i, j = int(I[k]), int(J[k]); s = slice(o[k], o[k + 1]); a, b, f, w = A[s], B[s], FL[s], SW[s]; M = np.zeros((len(pose[i]), len(pose[j])))
        for u, (Ci, Ri) in enumerate(pose[i]):
            for v, (Cj, Rj) in enumerate(pose[j]): r, L = rays(Ci, Ri, Cj, Rj, a, b, f, w, gz[i]); M[u, v] = np.minimum((r / (.012 + .13 / np.maximum(L, 2.))) ** 2, 9.).mean()
        E.append((i, j, M * min(N[k], 60) / 60 * .9))
    ms = {}; nb = {}
    for k, (i, j, M) in enumerate(E): ms[k, 0] = np.zeros(M.shape[0]); ms[k, 1] = np.zeros(M.shape[1]); nb.setdefault(i, []).append((k, 0)); nb.setdefault(j, []).append((k, 1))      # ms[k, 0]: 組 k から i への知らせ
    for it in range(40):
        ch = 0.
        bel = {i: U[i] + sum(ms[q] for q in nb.get(i, [])) for i in U}
        for k, (i, j, M) in enumerate(E):
            a = (M + (bel[j] - ms[k, 1])[None]).min(1); a = np.minimum(a - a.min(), 12.); b = (M + (bel[i] - ms[k, 0])[:, None]).min(0); b = np.minimum(b - b.min(), 12.); ch = max(ch, np.abs(a - ms[k, 0]).max(), np.abs(b - ms[k, 1]).max()); ms[k, 0] = .5 * ms[k, 0] + .5 * a; ms[k, 1] = .5 * ms[k, 1] + .5 * b
        if ch < .02: break
    bel = {i: U[i] + sum(ms[q] for q in nb.get(i, [])) for i in U}; pick = {i: int(b.argmin()) for i, b in bel.items()}
    for i, L in O.items():
        if i not in pick and L: pick[i] = int(rank(L).argmin())
    if say: c0 = [M[int(U[i].argmin()), int(U[j].argmin())] for i, j, M in E]; c1 = [M[pick[i], pick[j]] for i, j, M in E]; print('候補えらび', it, '回 組', len(E), 'くいちがい 50/75/90 %: 前', np.percentile(c0, [50, 75, 90]).round(2), '後', np.percentile(c1, [50, 75, 90]).round(2), '選び直した写真', sum(pick[i] != int(U[i].argmin()) for i in U), '/', len(U), flush=True)
    return pick, E

def run_pairs(n, T, C, d):
    """組 T を、升ごと・60 組ずつの仕事に分けて見くらべる"""
    from multiprocessing import Pool
    PK.LD = f'{OUT}/pose/{d}'; G = {}
    for i, j in T: G.setdefault((int((C[i, 0] + E0) // 250 * 250), int((C[i, 1] + N0) // 250 * 250)), []).append((i, j))
    for v in G.values(): v.sort(key=lambda p: (round((C[p[0], 0] + C[p[0], 1]) / 30), p))
    L = [((X, Y) if k == 0 else (f'{X}p{k // 60}', Y), v[k:k + 60]) for (X, Y), v in G.items() for k in range(0, len(v), 60)]; L.sort(key=lambda t: -len(t[1])); t0 = time.time()
    with Pool(n) as p:
        for k, q in enumerate(p.imap_unordered(PK.cell, L)):
            if k % 10 == 0: print(k + 1, len(L), *q, round(time.time() - t0), 's', flush=True)
    print('MATCH DONE', flush=True)

def again(n, d='link5', move=.5, rmax=2700.):
    """2 回目の見くらべ: いちど解いた位置（net.json）で、前の見くらべの時から動いた写真と、まだあいまいな写真を、もっと多くの写真と比べる"""
    P = F.poses(); C0 = P['C'].copy(); O, _ = load_sky(); Cb, _ = best_poses(O); V = json.load(open(OUT + '/pose/net.json')); C, R = P['C'].copy(), P['R'].copy(); u = P['use'] & (P['kind'] == 'X'); amb = []; ix = {str(q): k for k, q in enumerate(P['ids'])}
    for k, v in V.items():
        i = ix[k]; C[i] = np.array(v['C']) - [E0, N0, H0]; R[i] = np.array(v['R']).reshape(3, 3); u[i] = v['good']
        if not v['good'] and v['s'] < 4 and (v['fm'] > .5 or P['use'][i]): amb.append(i)
    mv = np.hypot(*(C - Cb)[:, :2].T); P = override(C, R); P['use'] = u; r = np.hypot(C[:, 0] + E0 - PONT_NEUF[0], C[:, 1] + N0 - PONT_NEUF[1]); f = lambda q: [int(i) for i in q if r[i] < rmax and str(P['kind'][i]) in PK.KIND]; _, S = load(('link4', 'link3', 'link2', 'link')); far = f(np.flatnonzero(u & (mv > move) & (P['kind'] != 'X')))
    T = sorted({p for p in PK.pairs(far, 4, 1) + PK.pairs(f(amb), 7, 1) if p not in S or mv[p[0]] > move or mv[p[1]] > move}); print('動いた写真', len(far), 'あいまいな写真', len(amb), '組', len(T), flush=True); run_pairs(n, T, C, d)

SW_, SB = float(os.environ.get('SKW', 1)), float(os.environ.get('SKB', 10))                        # 空の線の重みと、はなれた時にゆるめる度合い
def solve(O, pick, D, C0, R0, sd, it=18, say=True, cov=None):
    """全部の写真を同時に解く: 空の線（候補ごとの 2 次式。近い候補に乗りかえてよい）+ となりの写真と同じ点。sd = 候補のない写真（撮影車など）の誤差の見こみ (m ×3, rad ×3)"""
    I, J, N, A, B, FL, SW = D; no = np.unique(np.r_[I, J, [i for i in O if O[i]]]).astype(int); mp = np.full(len(C0), -1); mp[no] = np.arange(len(no)); n = len(no); Cs, Rs = C0[no].copy(), R0[no].copy(); C, R = Cs.copy(), Rs.copy(); cand = [O.get(int(i)) or None for i in no]; rk = [rank(L) if L else None for L in cand]
    for k, i in enumerate(no):
        if cand[k]: x = cand[k][pick[int(i)]][0]; C[k] = C[k] + x[:3]; R[k] = turn(x[3:], R[k])
    I, J = mp[I], mp[J]; pi, pj = np.repeat(I, N), np.repeat(J, N); o = np.r_[0, np.cumsum(N)]; sd = sd[no]; t = SW[:, 2:] - SW[:, :2]; l = np.maximum(np.hypot(*t.T), 1e-6); nr = np.c_[t[:, 1] / l, -t[:, 0] / l, np.zeros(len(t))]; g = FL == 1; p0 = np.c_[SW[:, :2], np.zeros(len(SW))]
    q = np.array([[0, 0], [5, 0], [-5, 0], [0, 5], [0, -5]]); z = np.array([ground_at(C[:, 0] + E0 + a, C[:, 1] + N0 + b) for a, b in q]).T - H0; z0 = np.where(np.isfinite(z[:, 0]), z[:, 0], C[:, 2] - 1.95); gx = np.clip(np.nan_to_num(z[:, 1] - z[:, 2]) / 10, -.12, .12); gy = np.clip(np.nan_to_num(z[:, 3] - z[:, 4]) / 10, -.12, .12); k = pi[g]; nr[g] = np.c_[-gx[k], -gy[k], np.ones(g.sum())] / np.sqrt(1 + gx[k] ** 2 + gy[k] ** 2)[:, None]; p0[g] = np.c_[C[k, :2], z0[k]]
    sa, spl = .0030, np.where(g, .06, .20); eff = np.minimum(1, 6 / N)[np.repeat(np.arange(len(N)), N)]; r6 = np.arange(6); used = np.zeros(n, int); dist2 = np.zeros(n); t0 = time.time()
    for step in range(it):
        c = 12 * (2.2 / 12) ** min(1, step / (it * .6)); ga, gb_ = np.einsum('nij,nj->ni', R[pi], A), np.einsum('nij,nj->ni', R[pj], B); ca, cb = (ga * nr).sum(1), (gb_ * nr).sum(1); sw = np.abs(cb) > np.abs(ca); s, o_ = np.where(sw, pj, pi), np.where(sw, pi, pj); gs, go = np.where(sw[:, None], gb_, ga), np.where(sw[:, None], ga, gb_); cs = np.where(sw, cb, ca); cs = np.where(np.abs(cs) < .05, np.where(cs < 0, -.05, .05), cs); lm = ((p0 - C[s]) * nr).sum(1) / cs; ok = (lm > .8) & (lm < 60); lm = np.clip(lm, .8, 60)
        e = C[s] + lm[:, None] * gs - C[o_]; L = np.maximum(np.linalg.norm(e, axis=1), .5); eh = e / L[:, None]; u = np.cross(go, np.where((np.abs(go[:, 2]) < .8)[:, None], [0, 0, 1.], [1., 0, 0])); u /= np.linalg.norm(u, axis=1)[:, None]; v = np.cross(go, u); ok &= (eh * go).sum(1) > .5; JJ, rr = [], []
        for w in (u, v):
            r = (w * eh).sum(1); a = (w - r[:, None] * eh) / L[:, None]; m = a - nr * ((a * gs).sum(1) / cs)[:, None]; js = np.c_[m, np.cross(gs, m) * lm[:, None]]; jo = np.c_[-a, np.cross(w, eh)]; sg = np.sqrt(sa ** 2 + (spl * (a * gs).sum(1) / cs) ** 2); JJ.append((np.where(sw[:, None], np.c_[jo, js], np.c_[js, jo]) / sg[:, None]).astype(np.float32)); rr.append(r / sg)
        res = np.sqrt(rr[0] ** 2 + rr[1] ** 2); w = ok * eff / (1 + (res / c) ** 2) ** 2; ang = np.degrees(np.arccos(np.clip((eh * go).sum(1), -1, 1))); H = np.zeros((len(N), 12, 12)); f = np.zeros((len(N), 12))
        for q0 in range(0, len(N), 3000):
            q1 = min(q0 + 3000, len(N)); s_ = slice(o[q0], o[q1]); rd = o[q0:q1] - o[q0]
            for d in (0, 1): a = JJ[d][s_].astype(float); wa = a * w[s_][:, None]; H[q0:q1] += np.add.reduceat(a[:, :, None] * wa[:, None, :], rd, 0); f[q0:q1] += np.add.reduceat(wa * rr[d][s_][:, None], rd, 0)
        Hd = np.zeros((n, 6, 6)); b = np.zeros((n, 6)); np.add.at(Hd, I, H[:, :6, :6]); np.add.at(Hd, J, H[:, 6:, 6:]); np.add.at(b, I, f[:, :6]); np.add.at(b, J, f[:, 6:]); x0 = np.c_[C - Cs, np.array([PK._log(R[k] @ Rs[k].T) for k in range(n)])]
        for k in range(n):
            if cand[k] is None: Hp, c0 = np.diag(1 / sd[k] ** 2), np.zeros(6)
            else:
                dv = [x0[k] - q[0] for q in cand[k]]; d2 = np.array([v @ q[1] @ v for v, q in zip(dv, cand[k])]); m = int((rk[k] + SB / 2 * np.log1p(SW_ * d2 / SB)).argmin()); used[k] = m; dist2[k] = d2[m]; Hp = SW_ * cand[k][m][1] / (1 + SW_ * d2[m] / SB) + np.diag(1 / np.array([1.5, 1.5, .10, .02, .02, .08]) ** 2); c0 = cand[k][m][0]
            Hd[k] += Hp; b[k] += Hp @ (x0[k] - c0)
        Ho = H[:, :6, 6:].copy(); Hd[:, r6, r6] *= 1.001; Pi = np.linalg.inv(Hd); mul = lambda v: np.einsum('nij,nj->ni', Hd, v) + add(np.einsum('nij,nj->ni', Ho, v[J]), np.einsum('nji,nj->ni', Ho, v[I])); prec = lambda v: np.einsum('nij,nj->ni', Pi, v)
        def add(p, q): o_ = np.zeros((n, 6)); np.add.at(o_, I, p); np.add.at(o_, J, q); return o_
        x = np.zeros((n, 6)); r_ = -b.copy(); zz = prec(r_); pp = zz.copy(); rz = (r_ * zz).sum(); r0 = rz                     # 前処理つきの共役勾配法
        for _ in range(400):
            q_ = mul(pp); al = rz / (pp * q_).sum(); x += al * pp; r_ -= al * q_; zz = prec(r_); rn = (r_ * zz).sum()
            if rn < 1e-9 * r0: break
            pp = zz + rn / rz * pp; rz = rn
        x[:, :3] = np.clip(x[:, :3], -1., 1.); x[:, 3:] = np.clip(x[:, 3:], -.1, .1); C += x[:, :3]
        for k in np.nonzero(np.abs(x[:, 3:]).max(1) > 1e-9)[0]: R[k] = turn(x[k, 3:], R[k])
        if say: print(step, '組', len(N), '写真', n, '動き 50 %% %.4f 最大 %.2f' % (np.median(np.hypot(*x[:, :2].T)), np.abs(x[:, :2]).max()), '合う点 %.3f' % ((res < 3) & ok).mean(), '角度 %.3f°' % np.median(ang[ok & (res < 3)]), round(time.time() - t0), 's', flush=True)
    good = ok & (res < 2.6); cnt = np.add.reduceat(good.astype(int), o[:-1]) if len(N) else np.zeros(0, int); Sc = Hd.copy(); Pi = np.linalg.inv(Hd); np.subtract.at(Sc, I, Ho @ Pi[J] @ Ho.transpose(0, 2, 1)); np.subtract.at(Sc, J, Ho.transpose(0, 2, 1) @ Pi[I] @ Ho); w_, v_ = np.linalg.eigh((Sc + Sc.transpose(0, 2, 1)) / 2); w_ = np.maximum(w_, 1e-2); S = np.sqrt(np.einsum('nij,nj,nij->ni', v_, 1 / w_, v_))      # 誤差の見こみ: となりの写真の誤差までを入れた、近い値
    return dict(no=no, C=C, R=R, sd=S, I=I, J=J, N=N, cnt=cnt, used=used, d2=dist2, cand=cand)

DIRS = ('link5', 'link4', 'link3', 'link2', 'link')
def load(dirs=DIRS, nmin=12):
    """見くらべた組の点を全部読む（同じ組は、新しいほうを使う）→ (I, J, N, A, B, FL, SW)"""
    P = F.poses(); ix = {str(q): k for k, q in enumerate(P['ids'])}; bad = PK.again(); S = {}; O = [[] for _ in range(7)]
    for d in dirs:
        for f in sorted(glob.glob(f'{OUT}/pose/{d}/*_*.npz')):
            if f.endswith('.tmp.npz'): continue
            z = np.load(f); o = np.r_[0, np.cumsum(z['n'])].astype(int); a, b, ni = z['a'], z['b'], z['ni']; da, db, fl, sw = z['da'], z['db'], z['fl'], z['sw']
            for k in range(len(a)):
                if d == 'link' and (str(a[k]) in bad or str(b[k]) in bad): continue
                i, j = ix.get(str(a[k])), ix.get(str(b[k]))
                if i is None or j is None or (min(i, j), max(i, j)) in S: continue
                S[min(i, j), max(i, j)] = d
                if ni[k] < nmin or o[k + 1] - o[k] < nmin: continue
                s = slice(o[k], o[k + 1]); [O[q].append(v) for q, v in enumerate((i, j, o[k + 1] - o[k], da[s], db[s], fl[s], sw[s]))]
    return (np.array(O[0]), np.array(O[1]), np.array(O[2]), np.vstack(O[3]).astype(float), np.vstack(O[4]).astype(float), np.concatenate(O[5]), np.vstack(O[6]).astype(float)), S

def override(C, R):
    """これから使う位置を、直したものにする（このプログラムの中だけ）"""
    P = dict(F.poses()); P['C'], P['R'] = C, R; F._POSE = P; return P

def rematch(n, d='link4', move=.6, rmax=2700.):
    """直した位置で、となりの写真との見くらべをやり直す（あまり動かなかった写真どうしの組は、前の結果を使う）"""
    from multiprocessing import Pool
    P = F.poses(); C0 = P['C'].copy(); O, _ = load_sky(); C, R = best_poses(O); mv = np.hypot(*(C - C0)[:, :2].T); P = override(C, R); u = P['use'] & (P['kind'] == 'X'); u[[i for i in O if O[i] and max(q[2] for q in O[i]) > (.55 if P['use'][i] else .68)]] = True; u0, P['use'] = P['use'], u; r = np.hypot(C[:, 0] + E0 - PONT_NEUF[0], C[:, 1] + N0 - PONT_NEUF[1]); ids = [int(i) for i in O if O[i] and r[i] < rmax and str(P['kind'][i]) in PK.KIND and max(q[2] for q in O[i]) > (.50 if u0[i] else .64)]; _, S = load(('link3', 'link2', 'link')); T = [p for p in PK.pairs(ids, 4, 1) if p not in S or mv[p[0]] > move or mv[p[1]] > move]; PK.LD = f'{OUT}/pose/{d}'; G = {}
    for i, j in T: G.setdefault((int((C[i, 0] + E0) // 250 * 250), int((C[i, 1] + N0) // 250 * 250)), []).append((i, j))
    for v in G.values(): v.sort(key=lambda p: (round((C[p[0], 0] + C[p[0], 1]) / 30), p))
    L = []                                                                                      # 大きな升は分けて、同時に進める
    for (X, Y), v in G.items():
        for k in range(0, len(v), 60): L.append(((X, Y) if k == 0 else (f'{X}p{k // 60}', Y), v[k:k + 60]))
    L.sort(key=lambda t: -len(t[1])); print('動いた写真 0.6 m 以上', int((mv > move).sum()), '組', len(T), '仕事', len(L), flush=True); t0 = time.time()
    with Pool(n) as p:
        for k, q in enumerate(p.imap_unordered(PK.cell, L)):
            if k % 10 == 0: print(k + 1, len(L), *q, round(time.time() - t0), 's', flush=True)
    print('MATCH DONE', flush=True)

def judge(Z, O, P, D):
    """解いた写真ごとに、使えるか（good）と、誤差の見こみ us を決める → {写真: dict}"""
    I, J, N = D[0], D[1], D[2]; out = {}; cnt = np.bincount(np.r_[Z['I'], Z['J']], np.r_[Z['cnt'], Z['cnt']], minlength=len(Z['no'])); npair = np.bincount(np.r_[Z['I'], Z['J']], np.r_[Z['cnt'] >= 10, Z['cnt'] >= 10].astype(float), minlength=len(Z['no'])); tot = np.bincount(np.r_[Z['I'], Z['J']], np.r_[Z['N'], Z['N']], minlength=len(Z['no']))
    gz = ground_at(Z['C'][:, 0] + E0, Z['C'][:, 1] + N0) - H0
    for n, i in enumerate(Z['no']):
        i = int(i)
        if P['kind'][i] == 'X': continue
        if not O.get(i):                                                                        # 空の線がない写真（並木の下など）: となりの写真とのつながりだけで決まったものだけを直す
            sd = Z['sd'][n]; s = math.hypot(sd[0], sd[1])
            if cnt[n] >= 40 and npair[n] >= 2 and cnt[n] > .4 * tot[n] and s < .4 and sd[5] < .02: out[i] = dict(C=[round(float(a), 4) for a in Z['C'][n] + [E0, N0, H0]], R=[round(float(a), 7) for a in Z['R'][n].ravel()], us=[round(float(a), 3) for a in (sd[0], sd[1], sd[2], math.degrees(sd[5]), math.degrees(sd[3]), math.degrees(sd[4]))], good=True, fm=0., net=int(cnt[n]), s=round(s, 3), d2=0.)
            continue
        L = Z['cand'][n]; q = L[Z['used'][n]]; sd = Z['sd'][n].copy(); link = cnt[n] >= 30 and npair[n] >= 2; x = np.r_[Z['C'][n] - P['C'][i], PK._log(Z['R'][n] @ P['R'][i].T)]; e = rank(L) + 5 * np.log1p(np.array([(x - c[0]) @ c[1] @ (x - c[0]) for c in L]) / 10); far = [math.hypot(*(c[0][:2] - x[:2])) for c in L]; amb = 0.
        for v, d in zip(e, far):                                                                # ほかの候補も同じくらいよい時は、その分の誤差を足す
            if d > .4: amb = max(amb, d * math.exp(-(v - e.min()) / (1. if not link else .35)) * .5)
        fm = q[2]; near = Z['d2'][n] < 25; ok = fm > .60 and near or link and cnt[n] > .35 * tot[n]; dz = Z['C'][n, 2] - gz[n]; ok = ok and (not np.isfinite(dz) or 1.0 < dz < 3.2); s = math.hypot(sd[0], sd[1]) * (1 + max(0, .75 - fm) * 2) + amb; good = bool(ok and s < .45 and sd[5] < .02)
        out[i] = dict(C=[round(float(a), 4) for a in Z['C'][n] + [E0, N0, H0]], R=[round(float(a), 7) for a in Z['R'][n].ravel()], us=[round(float(a), 3) for a in (max(sd[0], amb * .7), max(sd[1], amb * .7), sd[2], math.degrees(sd[5]), math.degrees(sd[3]), math.degrees(sd[4]))], good=good, fm=round(float(fm), 3), net=int(cnt[n]), s=round(s, 3), d2=round(float(Z['d2'][n]), 1))
    return out

def net(dry=True):
    """選ぶ → 解く → $OUT/pose/net.json（dry でなければ final.json にも入れる。もとは final_prenet.json）"""
    P = F.poses(); C0, R0 = P['C'].copy(), P['R'].copy(); O, now = load_sky(); D, _ = load(); t = time.time(); print('写真', len(O), '組', len(D[2]), '点', len(D[3]), flush=True); pick, E = choose(O, D, C0, R0); print(round(time.time() - t), 's', flush=True); sd = PK.prior(); nx = P['kind'] != 'X'; sd[nx & P['use']] = np.array([1.2, 1.2, .10, 1.5 * D2, 1.5 * D2, 5 * D2]); sd[nx & ~P['use']] = np.array([3., 3., .12, 2 * D2, 2 * D2, 8 * D2]); ST = OUT + '/pose/' + os.environ.get('NETOUT', 'net') + '_state.pkl'
    if not (os.environ.get('KEPT') and os.path.exists(ST)): Z = solve(O, pick, D, C0, R0, sd); pickle.dump(Z, open(ST, 'wb'))      # KEPT=1: 解いた結果を使い回す（判定だけをやり直す）
    Z = pickle.load(open(ST, 'rb')); print(round(time.time() - t), 's', flush=True); V = judge(Z, O, P, D); json.dump({str(P['ids'][i]): v for i, v in V.items()}, open(OUT + '/pose/' + os.environ.get('NETOUT', 'net') + '.json', 'w'))
    mv = np.array([math.hypot(v['C'][0] - E0 - C0[i, 0], v['C'][1] - N0 - C0[i, 1]) for i, v in V.items()]); g = np.array([v['good'] for v in V.values()]); u = np.array([bool(P['use'][i]) for i in V])
    for nm, m in (('使えていて、いまも使える', u & g), ('使えていたが、外す', u & ~g), ('新しく使える', ~u & g), ('使えないまま', ~u & ~g)): print(nm, int(m.sum()), '動いた 50/75/90', np.percentile(mv[m], [50, 75, 90]).round(2) if m.any() else '', '誤差', np.round(np.percentile([v['s'] for v, q in zip(V.values(), m) if q], [50, 90]), 2) if m.any() else '')
    if dry: return V
    import shutil
    f0, f1 = OUT + '/pose/final_prenet.json', OUT + '/pose/final.json'
    if not os.path.exists(f0): shutil.copy(f1, f0)
    J = json.load(open(f1))
    for i, v in V.items():
        w = J.setdefault(str(P['ids'][i]), dict(kind=str(P['kind'][i]), med=9., fr=0., e=[0] * 6, dif=[0] * 6)); w.update({k: v[k] for k in ('C', 'R', 'us', 'good', 'fm', 'net', 's', 'd2')})
    json.dump(J, open(f1 + '~', 'w')); os.replace(f1 + '~', f1); print('final.json に入れました')

if __name__ == '__main__':
    if sys.argv[1] == 'match': match(int(sys.argv[2]))
    if sys.argv[1] == 'sky': skyrun(int(sys.argv[2]), every=len(sys.argv) > 3)
    if sys.argv[1] == 'rematch': rematch(int(sys.argv[2]), *sys.argv[3:4])
    if sys.argv[1] in ('dry', 'apply'): net(sys.argv[1] == 'dry')
    if sys.argv[1] == 'again': again(int(sys.argv[2]), *sys.argv[3:4])
    if sys.argv[1] == 'skymore': skymore(int(sys.argv[2]))
