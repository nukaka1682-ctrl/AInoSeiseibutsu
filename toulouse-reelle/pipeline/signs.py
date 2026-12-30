"""本物の標識・案内板を写真から切り出す。poles.py が見つけた柱のうち「標識」の領域が付いているものについて、板の向きを多数決で決め、いちばん良い写真から板を正面向きに写し取る。
使い方: python3 signs.py <並列> <X,Y> …   出力 $OUT/sign/X_Y.pkl : [dict(x, y, z 板の列の中心の足元, az 表の向き（北から時計まわりの度）, ppm, z1 絵の上の端の高さ, s0 絵の左の端, im 絵(PNG), poly [[(s, h), …], …])]"""
import sys, os
for k in ('OMP_NUM_THREADS', 'OPENBLAS_NUM_THREADS', 'NUMBA_NUM_THREADS'): os.environ.setdefault(k, '1')
import json, time, math, pickle, numpy as np, cv2, shapely
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import *
import facades as F, panolib as PL, votes, props as PR
from poles import look
from numba import njit
from scipy.spatial import cKDTree
cv2.setNumThreads(1); DR = np.pi / 180; OFF = .05
H_ = np.arange(1.3, 5.3, .04)

def plane(q, az, s, h):
    n = np.array([np.sin(az), np.cos(az)]); r = np.array([-n[1], n[0]]); s, h = np.meshgrid(s, h); return np.stack([q['x'] + n[0] * OFF + r[0] * s, q['y'] + n[1] * OFF + r[1] * s, q['z'] + h], -1)

def grab(I, W, C, R, P):
    u = (P - C) @ R; l = np.linalg.norm(u, axis=-1); H, Wd = I.shape[:2]; return cv2.remap(I, ((np.arctan2(u[..., 0], u[..., 1]) / (2 * np.pi) + .5) * Wd - .5).astype(np.float32), ((.5 - np.arcsin(np.clip(u[..., 2] / l, -1, 1)) / np.pi) * H - .5).astype(np.float32), cv2.INTER_LINEAR, borderMode=cv2.BORDER_WRAP)

_SH = {}
def shapes(W2):
    """丸・三角・ひし形の見本（大きさごと）: 種類、点数の足し分、辺の数、中の点・外の点・ふちの点の番地、ふちの向き、輪かく"""
    if W2 not in _SH:
        off = lambda q: (np.round(q[:, 1]).astype(np.int64) * W2 + np.round(q[:, 0]).astype(np.int64)); t = (np.arange(48) + .5) / 48 * 2 * np.pi; U = np.c_[np.cos(t), np.sin(t)]; s = np.linspace(.06, .94, 9); R = []
        for nm, V in (('o', None), ('u', [(0, -1), (.866, .5), (-.866, .5)]), ('d', [(0, 1), (-.866, -.5), (.866, -.5)]), ('q', [(0, -1), (1, 0), (0, 1), (-1, 0)])):
            V = None if V is None else np.float64(V)
            for r in np.arange(11, 28, 1.) if nm == 'o' else np.arange(15, 39, 1.5):
                if nm == 'o': ns, e, n = 8, U * r, U; area = np.pi * r * r; ip = np.array([(a * math.cos(b), a * math.sin(b)) for a in (.3, .6, .88) for b in t[::6]]) * r; op = U[::3] * (r + 6)
                else: A, B = V * r, np.roll(V, -1, 0) * r; N = np.c_[(B - A)[:, 1], -(B - A)[:, 0]]; N /= np.hypot(*N.T)[:, None]; ns = len(V); e = (A[:, None] + (B - A)[:, None] * s[None, :, None]).reshape(-1, 2); n = np.repeat(N, 9, 0); area = (1.299 if len(V) == 3 else 2) * r * r; ip = np.concatenate([A * k + (B - A) * k * f for k in (.35, .7, .88) for f in (0, .5)]); op = np.concatenate([A + (B - A) * f for f in (0, .25, .5, .75)]); op = op + op / np.hypot(*op.T)[:, None] * 6
                R.append((nm, .05 * math.log(area / 900) + (.05 if nm == 'o' else .02 if nm != 'q' else -.02), ns, off(ip), off(op), off(e), n[:, 0].astype(np.float32), n[:, 1].astype(np.float32), U[::2] * r if nm == 'o' else V * r))
        _SH[W2] = R
    return _SH[W2]

@njit(cache=True, fastmath=True)
def _scan(Mf, Ff, has, GX, GY, base, oi, oo, oe, nx, ny, ns, add, gb):
    """1 つの見本を、すべての中心 base に当てる。点数 = ふちの段差 + 中が「標識」で外がそうでない割合。gb をこえた、いちばん良い中心の番号（なければ −1）と、その点数"""
    n = len(base); m = len(oe) // ns; fi = np.empty(n); fm = 0.; bi = -1
    for a in range(n):
        t = 0.
        for o in oi: t += Mf[base[a] + o]
        fi[a] = t / len(oi); fm = max(fm, fi[a])
    if fm < .3: return -1, gb
    lim = max(.3, fm - .5)
    for a in range(n):
        u = .45 * fi[a] + add
        if fi[a] <= lim or u + .55 <= gb: continue
        t = 0.
        for o in oo: t += Mf[base[a] + o]
        u -= .45 * .62 * t / len(oo)
        if has:
            t = 0.
            for o in oi: t += Ff[base[a] + o]
            u -= 1.5 * t / len(oi)
        if u + .55 <= gb: continue
        e = 0.
        for g in range(ns):
            c0 = c1 = c2 = 0.
            for q in range(g * m, g * m + m): i = base[a] + oe[q]; c0 += GX[i, 0] * nx[q] + GY[i, 0] * ny[q]; c1 += GX[i, 1] * nx[q] + GY[i, 1] * ny[q]; c2 += GX[i, 2] * nx[q] + GY[i, 2] * ny[q]
            e += min(max(abs(c0), abs(c1), abs(c2)) / m, 1.)
            if u + .55 * (e + ns - 1 - g) / ns <= gb: break
        else:
            gb = u + .55 * e / ns; bi = a
    return bi, gb

def fit(im, L, ppm=60):
    """正面向きの絵 im と「標識」の領域 L（どちらも 60 px/m）→ 板の形の並び [(点数, 種類, 輪かく(px))]。
    丸・三角・ひし形・四角を総当たりし、ふちに沿ってそろった段差があり、領域をちょうど覆う形を、良い順に取る"""
    H, W = L.shape; g = cv2.GaussianBlur(im, (0, 0), .8).astype(np.float32); gx, gy = cv2.Sobel(g, cv2.CV_32F, 1, 0, ksize=3) / 8, cv2.Sobel(g, cv2.CV_32F, 0, 1, ksize=3) / 8; M = cv2.GaussianBlur(L.astype(np.float32), (0, 0), 1.2); roi = cv2.dilate(L, np.ones((9, 9), np.uint8)) > 0; tau = max(4., float(np.percentile(np.sqrt((gx ** 2 + gy ** 2).max(-1))[roi], 88))); out = []; take = np.zeros((H, W), np.uint8)
    pd = 50; W2 = W + 2 * pd; flat = lambda A: np.pad(A, ((pd, pd), (pd, pd)) + ((0, 0),) * (A.ndim - 2), mode='edge').reshape(-1, *A.shape[2:]); GX, GY = flat(gx / tau), flat(gy / tau); cx, cy = np.cumsum(gx / tau, 0), np.cumsum(gy / tau, 1)
    def rects(X, Y, I, F_):
        """横の辺の候補 X と縦の辺の候補 Y の組のうち、いちばん良い四角"""
        a, b = np.triu_indices(len(X)); k = (X[b] - X[a] >= 14) & (X[b] - X[a] <= 162); a, b = a[k], b[k]; c, d = np.triu_indices(len(Y)); k = (Y[d] - Y[c] >= 8) & (Y[d] - Y[c] <= 110); c, d = c[k], d[k]
        if not len(a) or not len(c): return None
        v = np.minimum(np.abs(cx[Y[d]][:, X] - cx[Y[c]][:, X]).max(-1) / (Y[d] - Y[c]).clip(1)[:, None], 1).astype(np.float32); h = np.minimum(np.abs(cy[Y][:, X[b]] - cy[Y][:, X[a]]).max(-1) / (X[b] - X[a]).clip(1)[None], 1).astype(np.float32)      # v: (縦の組, x)、h: (y, 横の組)
        e = v[:, a]; e += v[:, b]; e += h[c]; e += h[d]
        def box(J, k=0): u, w = J[np.clip(Y[d] + 1 + k, 0, H)] - J[np.clip(Y[c] - k, 0, H)], None; return u[:, np.clip(X[b] + 1 + k, 0, W)] - u[:, np.clip(X[a] - k, 0, W)]
        ar = np.outer(Y[d] - Y[c] + 1, X[b] - X[a] + 1).astype(np.float32); rg = np.outer(Y[d] - Y[c] + 13, X[b] - X[a] + 13).astype(np.float32) - ar; i0 = box(I); sc = .1375 * e + .45 * (i0 / ar - .62 * (box(I, 6) - i0) / rg) + .05 * np.log(ar / 900)
        if F_ is not None: sc -= 1.5 * box(F_) / ar
        k = np.unravel_index(sc.argmax(), sc.shape); return float(sc[k]), X[a[k[1]]], X[b[k[1]]], Y[c[k[0]]], Y[d[k[0]]]
    for _ in range(4):
        m = np.where(take > 0, 0, M); y, x = np.nonzero(m > .5)
        if len(y) < .03 * ppm * ppm: break
        x0, x1, y0, y1 = x.min(), x.max(), y.min(), y.max(); C = []; free = np.where(take > 0, 1., 0.).astype(np.float32); I = np.pad(m, ((1, 0), (1, 0))).cumsum(0).cumsum(1); F_ = np.pad(free, ((1, 0), (1, 0))).cumsum(0).cumsum(1) if take.any() else None
        # 四角: あらく総当たりしてから、1 画素ずつ合わせる
        sx, sy = (3 if x1 - x0 > 44 else 2), (3 if y1 - y0 > 44 else 2); r = rects(np.arange(max(1, x0 - 9), min(W - 2, x1 + 10), sx), np.arange(max(1, y0 - 9), min(H - 2, y1 + 10), sy), I, F_)
        if r:
            n = lambda a, b, N, z: np.unique(np.clip(np.r_[np.arange(a - z + 1, a + z), np.arange(b - z + 1, b + z)], 1, N - 2)); r = max(r, rects(n(r[1], r[2], W, sx), n(r[3], r[4], H, sy), I, F_) or r, key=lambda e: e[0]); C.append((r[0] - .012, 'r', np.float64([[r[1], r[3]], [r[2], r[3]], [r[2], r[4]], [r[1], r[4]]])))
        # 丸・三角・ひし形: 中心と大きさの総当たり（いまいちばん良い形をこえられない中心は、途中でやめる）
        qx, qy = np.meshgrid(np.arange(x0 + 4, x1 - 3, 2), np.arange(y0 + 4, y1 - 3, 2)); qx, qy = qx.ravel(), qy.ravel()
        if len(qx):
            base = (qy + pd) * W2 + qx + pd; Mf = flat(m); Ff = flat(free) if take.any() else Mf[:1]; gb = max([c[0] for c in C] or [-9.])
            for nm, add, ns, oi, oo, oe, nx, ny, pt in shapes(W2):
                k, gb = _scan(Mf, Ff, len(Ff) > 1, GX, GY, base, oi, oo, oe, nx, ny, ns, add, gb)
                if k >= 0: C.append((gb, nm, pt + [qx[k], qy[k]]))
        if not C: break
        sc, nm, p = max(C, key=lambda c: c[0])
        if sc < .50: break
        out.append((sc, nm, p)); z = np.zeros((H, W), np.uint8); cv2.fillPoly(z, [np.round(p * 8).astype(np.int32)], 1, shift=3); take |= cv2.dilate(z, np.ones((3, 3), np.uint8))
    return out

def one(V, img, q, RT, RD):
    i = np.array(V.t.query_ball_point((q['x'], q['y']), 15.), int); d = np.hypot(*(V.C[i, :2] - (q['x'], q['y'])).T); o = np.argsort(d); i, d = i[o], d[o]; k = d > 2.4; i, d = i[k][:26], d[k][:26]
    if not len(i): return []
    v = ~V.scene.blocked(V.C[i], np.repeat(np.float64([[q['x'], q['y'], q['z'] + 2.8]]), len(i), 0), eps=.8); i, d = i[v][:14], d[v][:14]
    if not len(i): return []
    S0 = np.arange(-q.get('hw', .96), q.get('hw', .96) + .01, .04); ph = np.arctan2(V.C[i, 0] - q['x'], V.C[i, 1] - q['y']); X = np.abs((V.kind[i] == 'X') * 1); col = []
    for j, a in zip(i, ph):                                                                    # それぞれの写真から見た、色のあざやかさ（表か裏か）
        P = plane(q, a, S0, H_); L = look(V, j, P) == 7; I = img.get(V.id[j], 'sd')
        if L.sum() < 25 or I is None: col.append((0, 0)); continue
        c = grab(I[0], 0, V.C[j], V.R[j], P).astype(np.float32)[L]; mx, mn = c.max(1), c.min(1); col.append((float(np.percentile(mx - mn, 75) / (np.percentile(mx, 75) + 20)), float(L.sum() * .0016)))
    col = np.float64(col); ok = col[:, 1] > .05
    if not ok.any(): return []
    rd = RT.query((q['x'] + E0, q['y'] + N0)) if RT is not None else (99, 0); st = np.pi / 2 - RD[rd[1], 2] if rd[0] < 14 else None; out = []; T = np.arange(0, 360, 10) * DR; dang = lambda a, b: np.abs((a - b + np.pi) % (2 * np.pi) - np.pi)
    M = {}
    for side in (0, 1):
        best = None
        for az in T:
            c = np.cos(ph - az); f = ok & (c > .42)
            if not f.any(): continue
            P = plane(q, az, S0, H_); A = []; w = []
            for n in np.nonzero(f)[0][:7]:
                L = look(V, i[n], P); A.append(L == 7); w.append(c[n] * min(1, 7 / d[n]) * (1 if V.kind[i[n]] == 'X' else .7))
            A, w = np.stack(A).astype(np.float32), np.array(w); m = (A * w[:, None, None]).sum(0) / w.sum(); ar = (m > .5).sum() * .0016
            if ar < .04: continue
            ag = float((np.maximum(m, 1 - m)[(A.max(0) > 0)]).mean()) if len(A) > 1 else .72; cl = float((col[np.nonzero(f)[0][:7], 0] * w).sum() / w.sum()); pr = 0. if st is None else .20 * max(np.exp(-(min(dang(az, st), dang(az, st + np.pi)) / .25) ** 2), .7 * np.exp(-(min(dang(az, st + np.pi / 2), dang(az, st - np.pi / 2)) / .20) ** 2)); sc = ag + pr + .5 * min(cl, .5) + .03 * min(len(A), 4)
            if side and dang(az, out_az) < 2.3: continue
            if best is None or sc > best[0]: best = (sc, az, m, cl, f)
        if best is None: break
        sc, az, m, cl, f = best; out_az = az
        if cl < .16 and not side and (col[ok, 0] < .16).all() and q['sign'] < .5: break         # どこから見ても灰色 = 裏だけ
        if side and cl < .30: break
        r = cut(V, img, q, az, m, i, d, ph, f)
        if r and r['nc'] < .5 and r['nv']:                                                     # ほかの写真と合わない時は、向きを少しずつ変えてみる
            for da in (-20, 20, -40, 40):
                r2 = cut(V, img, q, az + da * DR, m, i, d, ph, f & (np.cos(ph - az - da * DR) > .3))
                if r2 and r2['nc'] >= .5 and r2['nc'] > r['nc']: r = r2
        if r and 'bx' in q:                                                                    # 丸や三角がゆがまず、四角のふちがまっすぐになる向きに合わせる
            r0 = r; rd_ = any(k in r['kd'] for k in 'oudq')
            for da in (-30, -15, 15, 30):
                r2 = cut(V, img, q, r0['az'] * DR + da * DR, m, i, d, ph, f & (np.cos(ph - r0['az'] * DR - da * DR) > .3))
                if r2 and .65 < r2['ar'] / r0['ar'] < 1.5 and (not rd_ or any(k in r2['kd'] for k in 'oudq')) and r2['sm'] + .3 * r2['nc'] > r['sm'] + .3 * r['nc'] + (.03 if rd_ else .05): r = r2
        if r: out.append(r)
    return out

def cut(V, img, q, az, m, i, d, ph, f):
    """向き az の面に、いちばん良い写真を写して、板の形に切る"""
    c = np.cos(ph - az); w = np.where(f, c ** 1.5 * np.minimum(1, 6.5 / np.maximum(d, 4)) * np.where(V.kind[i] == 'X', 1, .62), 0); ppm = 120; ns = 2 * int(round(q.get('hw', 230 / 240) * ppm)); s = (np.arange(ns) + .5) / ppm - ns / 240; h = 5.26 - np.arange(474) / ppm; best = None
    for n in np.argsort(-w)[:2]:
        if w[n] <= .1: break
        j = i[n]; I = img.get(V.id[j], 'hd') or img.get(V.id[j], 'sd')
        if I is None: continue
        z = az
        for it in range(3):
            P = plane(q, z, s, h); im = grab(I[0], 0, V.C[j], V.R[j], P); L = (look(V, j, P[::2, ::2]) == 7).astype(np.uint8); L = cv2.morphologyEx(L, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))
            if L.sum() < .03 * 3600: S = []; break
            S = fit(cv2.resize(im, (im.shape[1] // 2, im.shape[0] // 2), interpolation=cv2.INTER_AREA), L); break
        S = [(a, k, p * 2 + .5) for a, k, p in S if abs(p[:, 0].mean() / 60 - ns / 240) < (.34 if k != 'r' else .40 + .3 * (np.ptp(p[:, 0]) / 60 > .8)) + max(0, ns / 240 - .96)]
        if not S: continue
        v = sum(a * np.ptp(p[:, 0]) * np.ptp(p[:, 1]) for a, k, p in S) * w[n]
        if best is None or v > best[0]: best = (v, S, im, j, n, z)
    if best is None: return None
    _, S, im, j, n, z = best; A = np.concatenate([p for *_, p in S]); x0, y0 = np.floor(A.min(0) - 2).astype(int).clip(0); x1, y1 = np.ceil(A.max(0) + 3).astype(int); x1, y1 = min(x1, im.shape[1]), min(y1, im.shape[0]); t, C = im[y0:y1, x0:x1], V.C[j]
    # 奥行きの確かめ: 元の写真の視線に沿って板を前後に動かし、ほかの写真といちばんよく合う所に置く（背景の看板や、隣の柱の板を取りちがえない）
    s_, h_ = float(s[0]) + x0 / ppm, float(h[0]) - y0 / ppm; a, b = max(8, int(round((x1 - x0) / 3))), max(8, int(round((y1 - y0) / 3))); T = cv2.resize(t, (a, b), interpolation=cv2.INTER_AREA); m2 = 4; g = 3 / ppm; P = plane(q, z, s_ + (np.arange(-m2, a + m2) + .5) * g, h_ - (np.arange(-m2, b + m2) + .5) * g) - C; K = np.arange(.68, 1.46, .03); R = []
    for k in np.argsort(-w):
        if len(R) > 6: break
        o = V.C[i[k]]; Dk = np.hypot(*(o[:2] - C[:2]))
        if k == n or Dk < 1.2 or c[k] < .25: continue
        I = img.get(V.id[i[k]], 'sd')
        if I is None: continue
        v = np.zeros(len(K))
        for e, f_ in enumerate(K):
            G = P * f_ + C; u = G[b // 2 + m2, a // 2 + m2] - o; l = np.hypot(*u[:2])
            if l < 2 or l > 17 or -(u[0] * np.sin(z) + u[1] * np.cos(z)) < .2 * l: continue
            v[e] = cv2.matchTemplate(cv2.GaussianBlur(grab(I[0], 0, o, V.R[i[k]], G), (0, 0), .6), T, cv2.TM_CCOEFF_NORMED).max()
        R.append(v)
    fz, nc = 1., 0.
    if R:
        R = np.sort(np.stack(R), 0)[::-1]; v = R[0] * .7 + (R[1] if len(R) > 1 else R[0]) * .3; e = int(np.argmax(v - .04 * np.abs(K - 1))); nc = float(R[0][e])
        if nc >= .5: fz = float(K[e])
    up = lambda e: (C[2] + (q['z'] + e - C[2]) * fz) - q['z']; xy = C[:2] + (np.array([q['x'], q['y']]) - C[:2]) * fz
    return dict(x=round(float(xy[0]), 2), y=round(float(xy[1]), 2), px=q['x'], py=q['y'], z=q['z'], az=round(float(z / DR), 1), ppm=ppm / fz, s0=float(s_ * fz), z1=float(up(h_)), im=cv2.imencode('.png', t)[1].tobytes(), poly=[[(float((s[0] + a / ppm) * fz), float(up(h[0] - b / ppm))) for a, b in p] for *_, p in S], kd=''.join(k for _, k, _ in S), nc=round(nc, 3), nv=len(R), fz=round(fz, 2), src=V.id[j], sc=round(float(np.mean([a for a, *_ in S])), 2), sm=round(float(max([a for a, k, _ in S if k != 'r'] or [a for a, *_ in S])), 3), ar=float(sum(np.ptp(p[:, 0]) * np.ptp(p[:, 1]) for *_, p in S)), dv=round(float(np.hypot(*(np.array([q['x'], q['y']]) - V.C[j][:2]))), 1), wv=int(img.get(V.id[j], 'hd') is not None))

def boards(X, Y, vmin=.88):
    """signdet.py の箱（となりの升の分も）を、2 枚以上の写真の視線で交わらせる → [dict(c 板の中心, w, h, n, v 確かさ, box [(写真の番号, 向き, 横, 縦)])]（この升目の中の物だけ）"""
    P = F.poses(); IX = {k: i for i, k in enumerate(P['ids'])}; O = []
    for a in (-250, 0, 250):
        for b in (-250, 0, 250):
            f = f'{OUT}/sdet/{X + a}_{Y + b}.json'
            if os.path.exists(f): O += [o for o in json.load(open(f)) if o[0] in IX]
    if len(O) < 2: return []
    C = np.float64([P['C'][IX[o[0]]] for o in O]); x0, y0 = X - E0, Y - N0; k = (C[:, 0] > x0 - 22) & (C[:, 0] < x0 + 272) & (C[:, 1] > y0 - 22) & (C[:, 1] < y0 + 272); O = [o for o, e in zip(O, k) if e]; C = C[k]
    if len(O) < 2: return []
    D = np.float64([o[4:7] for o in O]); s = np.float64([o[2] for o in O]); aw, ah = np.float64([o[7] for o in O]), np.float64([o[8] for o in O]); H = np.hypot(D[:, 0], D[:, 1]); U = D[:, :2] / H[:, None]; tn = D[:, 2] / H; Q = []
    for i in range(len(O) - 1):
        e = C[i + 1:, :2] - C[i, :2]; L = np.hypot(*e.T); de = U[i, 0] * U[i + 1:, 1] - U[i, 1] * U[i + 1:, 0]
        with np.errstate(all='ignore'): ra = (e[:, 0] * U[i + 1:, 1] - e[:, 1] * U[i + 1:, 0]) / de; rb = (e[:, 0] * U[i, 1] - e[:, 1] * U[i, 0]) / de
        za = C[i, 2] + ra * tn[i]; zb = C[i + 1:, 2] + rb * tn[i + 1:]; ha, hb = ra * ah[i], rb * ah[i + 1:]
        with np.errstate(all='ignore'): k = (L > 1.2) & (L < 28) & (abs(de) > .12) & (ra > 1.5) & (rb > 1.5) & (ra < 20) & (rb < 20) & (abs(za - zb) < .3) & (ha < 1.6 * hb) & (hb < 1.6 * ha)
        for j in np.flatnonzero(k): p = C[i, :2] + U[i] * ra[j]; Q.append((p[0], p[1], (za[j] + zb[j]) / 2, i, i + 1 + j, (ha[j] + hb[j]) / 2, max(ra[j] * aw[i], rb[j] * aw[i + 1 + j]), s[i] * s[i + 1 + j]))
    Q = np.array(Q).reshape(-1, 8); left = np.ones(len(Q), bool); R = []
    while left.any():
        I = np.flatnonzero(left); best = None
        for k in I:
            g = I[(np.hypot(Q[I, 0] - Q[k, 0], Q[I, 1] - Q[k, 1]) < .6) & (abs(Q[I, 2] - Q[k, 2]) < .3)]; ids = {}
            for n in np.unique(Q[g, 3:5].astype(int)): ids[O[n][0]] = max(ids.get(O[n][0], 0), s[n])
            v = sum(min(x, .5) + .2 for x in ids.values())
            if best is None or v > best[0]: best = (v, g, ids)
        v, g, ids = best
        if len(ids) < 2 or v < vmin: break
        c = np.average(Q[g][:, :7], axis=0, weights=Q[g, 7]); us = np.unique(Q[g, 3:5].astype(int)); left &= ~(np.isin(Q[:, 3], us) | np.isin(Q[:, 4], us))
        if x0 <= c[0] < x0 + 250 and y0 <= c[1] < y0 + 250: R.append(dict(c=[float(e) for e in c[:3]], w=float(c[6]), h=float(c[5]), n=len(ids), v=round(float(v), 2), box=[(O[n][0], D[n], aw[n], ah[n]) for n in us]))
    return R

def extra(X, Y, V, J):
    """poles.py の柱では説明できない板 → one() にわたす形。壁の看板・街区の名札（壁の写真に写っている）と、低すぎる・高すぎる物は除く"""
    import poles as PO
    R = boards(X, Y); o = []
    if not R: return o
    xy = np.float64([r['c'][:2] for r in R]) + (E0, N0); z = ground_at(xy[:, 0], xy[:, 1]) - H0; U = shapely.union_all([shapely.make_valid(shapely.Polygon(p)) for p in PO.foot(X, Y)]); wd = shapely.distance(U, shapely.points(xy)); IX = {k: j for j, k in enumerate(V.id)}
    for r, z_, d in sorted(zip(R, z, wd), key=lambda e: -e[0]['v']):
        h = r['c'][2] - z_
        if not np.isfinite(z_) or d < .5 or not 1.5 < h < 5.4 or not .16 < r['w'] < 2.7 or not .12 < r['h'] < 1.9: continue
        near = [q for q in J if np.hypot(q['x'] - r['c'][0], q['y'] - r['c'][1]) < (.35 + r['w'] * .55)]
        if any(q['sign'] >= .25 for q in near): continue
        bx = {}
        for i, D, aw, ah in r['box']:
            if i in IX: bx.setdefault(IX[i], []).append((D, aw, ah))
        if len(bx) < 2: continue
        k = next((q for q in o if np.hypot(q['x'] - r['c'][0], q['y'] - r['c'][1]) < .55), None)
        if k is not None:                                                                      # 同じ柱に上下に並ぶ板
            for a, b in bx.items(): k['bx'].setdefault(a, []).extend(b)
            k['H'] = max(k['H'], round(float(h + r['h'] / 2), 2)); k['w'] = max(k['w'], r['w']); k['hw'] = max(.96, min(1.7, k['w'] * .62 + .3)); continue
        o.append(dict(x=round(r['c'][0], 3), y=round(r['c'][1], 3), z=round(float(z_), 2), H=round(float(h + r['h'] / 2), 2), sign=1., light=0., bx=bx, w=r['w'], h=r['h'], hw=max(.96, min(1.7, r['w'] * .62 + .3)), v=r['v'], n=r['n'], wd=round(float(d), 2), at=[(q['x'], q['y'], q['H']) for q in near][:1]))
    return o

def painted(V, bx):
    """箱の中を「標識」とみなした領域の絵に、さしかえる（空と、もう標識になっている所はそのまま）"""
    W = PL.SEG_W
    for j, L in bx.items():
        V.sg.pop(j, None); a = V.seg(j).copy()
        for D, aw, ah in L:
            u = D @ V.R[j]; cx, cy = (math.atan2(u[0], u[1]) / (2 * np.pi) + .5) * W, (.5 - math.asin(max(-1, min(1, u[2]))) / np.pi) * W / 2; hw, hh = aw / (4 * np.pi) * W, ah / (4 * np.pi) * W; ys = np.clip(np.arange(int(round(cy - hh)), max(int(round(cy - hh)) + 1, int(round(cy + hh)))), 0, W // 2 - 1); xs = np.arange(int(round(cx - hw)), max(int(round(cx - hw)) + 1, int(round(cx + hw)))) % W; b = a[np.ix_(ys, xs)]
            if (b == 7).mean() < .35: b[(b != 10) & (b != 255)] = 7; a[np.ix_(ys, xs)] = b
        V.sg[j] = a

def stand(V, img, q, r):
    """板を支える柱の位置: 板の面にそって、下の細い縦すじが、どの写真でも同じ所に立って見える所 → (x, y), 確かさ"""
    c = np.array([r['x'], r['y']]); n = np.array([np.sin(r['az'] * DR), np.cos(r['az'] * DR)]); e = np.array([-n[1], n[0]]); A = np.float64([p for q_ in r['poly'] for p in q_]); s0, s1, zb = A[:, 0].min(), A[:, 0].max(), A[:, 1].min(); s = np.arange(s0 - .30, s1 + .31, .02); h = np.arange(.45, zb - .06, .05); mid = (s0 + s1) / 2
    if len(h) < 8: return c + e * mid, 0.
    i = np.array(V.t.query_ball_point(c, 12.), int); d = np.hypot(*(V.C[i, :2] - c).T); o = np.argsort(d); i = i[o][d[o] > 2.2]; T = np.zeros(len(s)); k = 0; m = 5
    if len(i): i = i[~V.scene.blocked(V.C[i], np.repeat(np.float64([[*(c + n * .1), r['z'] + 2.]]), len(i), 0), eps=.8)]
    for j in i[:9]:
        v = c - V.C[j, :2]; co = abs(v @ n) / np.hypot(*v); I = img.get(V.id[j], 'sd')
        if co < .35 or I is None: continue
        P = np.stack([c[0] + e[0] * s[None] + 0 * h[:, None], c[1] + e[1] * s[None] + 0 * h[:, None], r['z'] + h[:, None] + 0 * s[None]], -1); g = cv2.GaussianBlur(grab(I[0], 0, V.C[j], V.R[j], P).astype(np.float32).mean(-1), (0, 0), 1.); a, b = g[:, m:-m] - g[:, :-2 * m], g[:, m:-m] - g[:, 2 * m:]; w = np.where(a * b > 0, np.sign(a) * np.minimum(abs(a), abs(b)), 0); f = np.abs(w.mean(0)) / (w.std(0) + 7); T[m:-m] += np.minimum(f, 1.2); k += 1
    if k < 2: return c + e * mid, 0.
    T = cv2.GaussianBlur(T[None], (0, 0), 1.)[0] / k; T[(s < s0 - .12) | (s > s1 + .12)] = 0; T -= .10 * np.minimum(abs(s - mid), np.minimum(abs(s - s0 - .06), abs(s - s1 + .06))) / max(s1 - s0, .3); b = int(T.argmax()); return c + e * (s[b] if T[b] > .30 else mid), float(T[b])

def cell(X, Y):
    import facades_run as FR
    import poles as PO
    J = [q for q in PO.load(X, Y) if q['sign'] >= .25]
    if not J and not os.path.exists(f'{OUT}/sdet/{X}_{Y}.json'): return []
    V = votes.Votes(X, Y, FR.charts_of(X, Y)[0], n=300); img = F.Images(nsd=120, nhd=6); RD = PR.roads(); RD = RD[(abs(RD[:, 0] - X - 125) < 160) & (abs(RD[:, 1] - Y - 125) < 160)]; RT = cKDTree(RD[:, :2]) if len(RD) else None; o = []
    if not V.on: return []
    for q in sorted(J, key=lambda q: (int(q['x'] // 25), q['y'])): o += one(V, img, q, RT, RD)
    for q in sorted(extra(X, Y, V, PO.load(X, Y)), key=lambda q: (int(q['x'] // 25), q['y'])):      # 物体検出で見つけた板
        painted(V, q['bx'])
        for r in one(V, img, q, RT, RD): xy, e = stand(V, img, q, r); top = max(p[1] for p_ in r['poly'] for p in p_); o.append(dict(r, new=1, v0=q['v'], mast=[round(float(xy[0]), 2), round(float(xy[1]), 2), round(float(top + .06), 2)] if e > .30 or q['wd'] > 1.6 else None, at=q['at'], me=round(e, 2)))      # 柱が見えず壁に近い板は、壁の腕につく物
        for j in q['bx']: V.sg.pop(j, None)
    return o

def moved(X, Y):
    """標識の奥行きを直した時の、柱の新しい位置 {(元の x, y): (x, y)}"""
    f = f'{OUT}/sign/{X}_{Y}.pkl'; return {(q['px'], q['py']): (q['x'], q['y']) for q in sorted(pickle.load(open(f, 'rb')), key=lambda q: q['nc']) if q['nc'] >= .5 and q['fz'] != 1} if os.path.exists(f) else {}

_PO = None
def outline(q, im):
    """矢じり形の案内板や、何枚か重なった板: 四角の中に空や木が入っていたら、板だけの輪かくに切り直す（元の写真の領域 + 色の切り分け）。→ 輪かくの並び [[(s, h)…]…]"""
    global _PO
    if _PO is None: P = F.poses(); _PO = (P, {k: i for i, k in enumerate(P['ids'])})
    P, IX = _PO; i = IX.get(q['src']); M = PL.panos()
    if i is None: return q['poly']
    m = M['M'][M['idx'][q['src']]]; a = PL.seg(m)
    if a is None: return q['poly']
    full = np.full((PL.SEG_W // 2, PL.SEG_W), 255, np.uint8); full[PL.SEG_Y0:PL.SEG_Y0 + PL.SEG_H] = a; H, W = im.shape[:2]; C = P['C'][i]; fz = q['fz']; s, h = q['s0'] + (np.arange(W) + .5) / q['ppm'], q['z1'] - (np.arange(H) + .5) / q['ppm']; u = (plane(q, q['az'] * DR, s, h) - C) @ P['R'][i]; l = np.linalg.norm(u, axis=-1); k = full[np.clip(((.5 - np.arcsin(np.clip(u[..., 2] / l, -1, 1)) / np.pi) * PL.SEG_W / 2).astype(int), 0, PL.SEG_W // 2 - 1), ((np.arctan2(u[..., 0], u[..., 1]) / (2 * np.pi) + .5) * PL.SEG_W).astype(int) % PL.SEG_W]
    sg, bk = (k == 7).astype(np.uint8), np.isin(k, (2, 8, 10)).astype(np.uint8); O = []; lab = cv2.cvtColor(im, cv2.COLOR_BGR2LAB).astype(np.float32); sk = cv2.erode((k == 10).astype(np.uint8), np.ones((7, 7), np.uint8)) > 0; b_ = im.astype(np.float32); no = (2 * b_[..., 1] - b_[..., 0] - b_[..., 2] > 24)
    if sk.sum() > 60: d_ = np.abs(lab - np.median(lab[sk], 0)) * (.5, 1, 1); no |= d_.sum(-1) < 13                       # 空の色・葉の色
    kd = q['kd'] if len(q['kd']) == len(q['poly']) else 'r' * len(q['poly'])
    for p, kk in zip(q['poly'], kd):
        z = np.zeros((H, W), np.uint8); cv2.fillPoly(z, [np.round(np.float64([[(a_ - q['s0']) * q['ppm'], (q['z1'] - b_) * q['ppm']] for a_, b_ in p]) * 8).astype(np.int32)], 1, shift=3); n = z.sum()
        w_, h_ = np.ptp([e[0] for e in p]), np.ptp([e[1] for e in p]); lim = .05
        if kk == 'o':                                                                         # 四角い板を丸と取りちがえていないか: 丸の外の四すみも板なら、四角に直す
            c_ = np.float64([[(a_ - q['s0']) * q['ppm'], (q['z1'] - b_) * q['ppm']] for a_, b_ in p]); m0, r_ = c_.mean(0), np.ptp(c_[:, 0]) / 2; yy, xx = np.mgrid[:H, :W]; sq = np.maximum(abs(xx + .5 - m0[0]), abs(yy + .5 - m0[1])) < r_ * .9; b_im = im.astype(np.float32); rr_ = np.hypot(xx + .5 - m0[0], yy + .5 - m0[1]); th = np.degrees(np.arctan2(yy + .5 - m0[1], xx + .5 - m0[0])) % 360; St = []
            for a_ in (45, 135, 225, 315):                                                    # ななめの 4 方向で、丸のふちの内と外の色の差
                v_ = abs((th - a_ + 180) % 360 - 180) < 20; i_, o_ = v_ & (rr_ > r_ * .80) & (rr_ < r_ * .93), v_ & (rr_ > r_ * 1.07) & (rr_ < r_ * 1.24); St.append(float(np.linalg.norm(np.median(lab[i_], 0) - np.median(lab[o_], 0))) if i_.sum() > 5 and o_.sum() > .6 * i_.sum() else 99.)
            if sum(e < 22 for e in St) >= 2:
                c0_ = b_im[sq]; mx_, mn_ = c0_.max(1), c0_.min(1)
                if np.percentile((mx_ - mn_) / (mx_ + 20), 75) < .25 and c0_.mean() < 150: continue      # 灰色の灯具などは標識ではない
                x0, y0, x1, y1 = max(0, m0[0] - r_ * 1.05), max(0, m0[1] - r_ * 1.05), min(W, m0[0] + r_ * 1.05), min(H, m0[1] + r_ * 1.05); O.append([(float(q['s0'] + x / q['ppm']), float(q['z1'] - y / q['ppm'])) for x, y in ((x0, y0), (x1, y0), (x1, y1), (x0, y1))]); continue
        if kk != 'r' or max(w_, h_) < .86 or n < 900 or min(w_, h_) < .3 or (z & (bk | no)).sum() < lim * n or (z & sg).sum() < .25 * n: O.append(p); continue
        g = np.full((H, W), cv2.GC_PR_BGD, np.uint8); g[sg > 0] = cv2.GC_PR_FGD; g[cv2.erode(sg, np.ones((9, 9), np.uint8)) > 0] = cv2.GC_FGD; g[no & (g == cv2.GC_FGD)] = cv2.GC_PR_BGD; g[no & (g == cv2.GC_PR_FGD)] = cv2.GC_PR_BGD; g[cv2.erode(bk, np.ones((9, 9), np.uint8)) > 0] = cv2.GC_BGD
        if not (g == 1).any() or not (g == 0).any(): O.append(p); continue
        try: cv2.setRNGSeed(1); cv2.grabCut(im, g, None, np.zeros((1, 65)), np.zeros((1, 65)), 4, cv2.GC_INIT_WITH_MASK)
        except cv2.error: O.append(p); continue
        f = (np.isin(g, (1, 3)) & (z > 0)).astype(np.uint8); f = cv2.morphologyEx(cv2.morphologyEx(f, cv2.MORPH_OPEN, np.ones((5, 5), np.uint8)), cv2.MORPH_CLOSE, np.ones((5, 5), np.uint8)); T = []
        for c in cv2.findContours(f, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)[0]:
            if cv2.contourArea(c) < .025 * q['ppm'] ** 2: continue
            c = cv2.approxPolyDP(c, 2.2, True)[:, 0].astype(float) + .5
            if len(c) > 2: T.append([(float(q['s0'] + x / q['ppm']), float(q['z1'] - y / q['ppm'])) for x, y in c])
        if sum(cv2.contourArea(np.float32([[a_ * q['ppm'], b_ * q['ppm']] for a_, b_ in t])) for t in T) < .45 * (z & sg & ~no).sum(): O.append(p)
        else: O += T
    return O

def load(X, Y):
    """pack.py で使う: 暗い・灰色だけの板と、隣の柱から二重に取れた板を除き、明るさをそろえる"""
    f = f'{OUT}/sign/{X}_{Y}.pkl'; R = []
    if not os.path.exists(f): return R
    for q in pickle.load(open(f, 'rb')):
        im = cv2.imdecode(np.frombuffer(q['im'], np.uint8), 1); keep = []; S = 0.
        for p, kk in zip(q['poly'], q['kd']):
            a = np.float64([[(s - q['s0']) * q['ppm'], (q['z1'] - h) * q['ppm']] for s, h in p]); z = np.zeros(im.shape[:2], np.uint8); cv2.fillPoly(z, [np.round(a * 8).astype(np.int32)], 1, shift=3); c = im[z > 0].astype(np.float32)
            if len(c) < 60: continue
            mx, mn = c.max(1), c.min(1); sat = float(np.percentile((mx - mn) / (mx + 20), 75)); l = c.mean(1); hi = float(np.percentile(l, 95))
            wd, hg = np.ptp([e[0] for e in p]), np.ptp([e[1] for e in p])
            if hi < 62 or l.mean() < 75 and sat < .42 or hg > 1.55 * wd and l.mean() < 100 or sat < .13 and l.std() < 26 or q['nc'] < .5 and (q['sc'] < .6 or sat < .32 and l.std() < 40): continue
            keep.append((p, hi, sat, kk)); S += float(z.sum()) / q['ppm'] ** 2 * (.4 + min(sat, .6))
        if not keep: continue
        q['poly'] = [k[0] for k in keep]; q['kd'] = ''.join(k[3] for k in keep); hi_ = max(k[1] for k in keep); keep = [(p, hi_, 1.) for p in outline(q, im)]
        if not keep: continue
        g = float(np.clip(212 / max(k[1] for k in keep), .72, 1.9)); im = np.clip(im.astype(np.float32) * g, 0, 255).astype(np.uint8); n = np.array([np.sin(q['az'] * DR), np.cos(q['az'] * DR)]); r = np.array([-n[1], n[0]]); C = [np.r_[np.array([q['x'], q['y']]) + r * np.mean([a for a, _ in p]), q['z'] + np.mean([b for _, b in p])] for p, *_ in keep]
        R.append(dict(q, im=im, poly=[k[0] for k in keep], C=C, v=q['sc'] * S * (1 if q['nc'] >= .5 else .4)))
    R.sort(key=lambda q: -q['v']); K = []
    for q in R:                                                                                # 同じ板（近い位置・同じ向き）は、良い方だけ
        dup = lambda c: any(abs((q['az'] - k['az'] + 180) % 360 - 180) < 75 and np.hypot(*(c - e)[:2]) < 1.5 and abs(c[2] - e[2]) < .45 for k in K for e in k['C'])
        if q['nc'] < .5:                                                                       # 位置の確かめられない板が、近くの板と同じ絵なら捨てる
            t = lambda e: cv2.resize(e['im'], (36, 36), interpolation=cv2.INTER_AREA)
            if any(np.hypot(q['x'] - k['x'], q['y'] - k['y']) < 14 and cv2.matchTemplate(t(q), t(k)[4:32, 4:32], cv2.TM_CCOEFF_NORMED).max() > .5 for k in K): continue
        i = [n for n, c in enumerate(q['C']) if not dup(c)]
        if i: q['poly'] = [q['poly'][n] for n in i]; q['C'] = [q['C'][n] for n in i]; K.append(q)
    return K

NEAR = dict(poster_box=1.1, morris=1.6, bus_stop=2.4, bus_stm=2.4, abri=2.4, arret=.9, vtot=.9, horo=.7, horon=.7, vending_machine=.8, toilets=2., table=.0)
def free(X, Y):
    """load() から、広告板・バス停・貸し自転車の案内柱など、置いた物そのものの板を見つけただけの物を除く"""
    f = f'{OUT}/prop/{X}_{Y}.json'; I = [(q[1] - E0, q[2] - N0, NEAR[q[0]]) for q in json.load(open(f))['item'] if q[0] in NEAR] if os.path.exists(f) else []
    return [q for q in load(X, Y) if not q.get('new') or not any(np.hypot(q['px'] - x, q['py'] - y) < r for x, y, r in I)]

def run(a):
    X, Y = a; p = f'{OUT}/sign/{X}_{Y}.pkl'; t = time.time()
    if os.path.exists(p): return a, 0
    r = cell(X, Y); pickle.dump(r, open(p + '.tmp', 'wb')); os.replace(p + '.tmp', p); return a, len(r), round(time.time() - t, 1)

if __name__ == '__main__':
    from multiprocessing import Pool
    os.makedirs(OUT + '/sign', exist_ok=True); L = [tuple(map(int, a.split(','))) for a in sys.argv[2:]]
    with Pool(int(sys.argv[1])) as p:
        for r in p.imap_unordered(run, L): print(*r, flush=True)
