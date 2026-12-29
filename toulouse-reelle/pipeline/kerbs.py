"""LiDAR の地面の点から、縁石（5〜30 cm の段差）の線を取り出す。
向きつきの「段差」のフィルター（坂の分は引く）→ 山の線を細くつなぐ → なめらかにする。
使い方: python3 kerbs.py <並列> <X,Y> …   出力 $OUT/kerb/X_Y.json : [[[x, y, 低い側の高さ, 高い側の高さ], …], …]
（x, y は原点から、高さは H0 から。線の進む向きの左側が高い）"""
import sys, os
for k in ('OMP_NUM_THREADS', 'OPENBLAS_NUM_THREADS'): os.environ.setdefault(k, '1')
import json, time, math, numpy as np, cv2, shapely
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import *
import trees as TR
from scipy.ndimage import gaussian_filter1d
from scipy.spatial import cKDTree
cv2.setNumThreads(1)
S, MG = .2, 6; ND = 16

def ground_points(x0, y0, x1, y1):
    from laspy import CopcReader, Bounds
    P = []
    for kx in range(int(x0 // 1000), int(x1 // 1000) + 1):
        for ky in range(int(y0 // 1000), int(y1 // 1000) + 1):
            f = TR.lidar_path(kx * 1000 + 1, ky * 1000 + 1)
            if not os.path.exists(f): continue
            a, b = np.maximum([x0, y0], [kx * 1000, ky * 1000]), np.minimum([x1, y1], [kx * 1000 + 1000, ky * 1000 + 1000]); q = CopcReader.open(f).query(Bounds(mins=a.astype(float), maxs=b.astype(float))); s = np.asarray(q.classification) == 2; P.append(np.c_[np.asarray(q.x)[s], np.asarray(q.y)[s], np.asarray(q.z)[s]])
    return np.concatenate(P) if P else np.zeros((0, 3))

def kern(th, a, b, l=.55, r=6):
    """向き th（東から反時計）へ a〜b m、横に ±l m の箱"""
    j, i = np.meshgrid(np.arange(-r, r + 1) * S, -np.arange(-r, r + 1) * S); u, v = j * math.cos(th) + i * math.sin(th), -j * math.sin(th) + i * math.cos(th); e = lambda d: np.clip(d / S + .5, 0, 1); k = e(u - a) * e(b - u) * np.exp(-(v / l) ** 2); return k.astype(np.float32)

def steps(P, x0, y1, n):
    j, i = ((P[:, 0] - x0) / S).astype(int), ((y1 - P[:, 1]) / S).astype(int); k = (i >= 0) & (j >= 0) & (i < n) & (j < n); i, j, z = i[k], j[k], P[k, 2]; W = np.zeros((n, n), np.float32); Z = np.zeros((n, n)); np.add.at(W, (i, j), 1); np.add.at(Z, (i, j), z); b = lambda a, s: cv2.GaussianBlur(a, (0, 0), s / S); lo = b(Z.astype(np.float64), 2.) / np.maximum(b(W.astype(np.float64), 2.), 1e-6); D = (Z - lo * W).astype(np.float32)
    best = np.zeros((n, n), np.float32); arg = np.zeros((n, n), np.int8); zl, zh = np.zeros((n, n), np.float32), np.zeros((n, n), np.float32)
    for q in range(ND // 2):
        th = 2 * math.pi * q / ND; m, w = [], []
        for a, c in ((-1.0, -.52), (-.52, -.06), (.06, .52), (.52, 1.0)): k = kern(th, a, c); w.append(cv2.filter2D(W, -1, k, borderType=cv2.BORDER_CONSTANT)); m.append(cv2.filter2D(D, -1, k, borderType=cv2.BORDER_CONSTANT) / np.maximum(w[-1], 1e-3))
        ok = (w[1] > .9) & (w[2] > .9); s1 = np.where(w[0] > .9, m[1] - m[0], 0); s2 = np.where(w[3] > .9, m[3] - m[2], 0); s1, s2 = np.clip(s1, -.12, .12), np.clip(s2, -.12, .12); d = m[2] - m[1]; r = np.where(ok, np.sign(d) * np.maximum(np.abs(d) - .60 * np.maximum(np.sign(d) * (s1 + s2), 0), 0), 0);      # 坂の分は引く。逆向きの傾きで強くはしない
        g = np.abs(r) > np.abs(best); best[g] = r[g]; arg[g] = q; e = r > 0; l = m[1] + .5 * s1, m[2] - .5 * s2; zl[g] = np.where(e, l[0], l[1])[g]; zh[g] = np.where(e, l[1], l[0])[g]
    th = 2 * np.pi * arg / ND + np.where(best < 0, np.pi, 0); return np.abs(best), th.astype(np.float32), zl + lo.astype(np.float32), zh + lo.astype(np.float32), W

def kernr(th, a, b, r, l=.5):
    m = int(math.ceil(.62 / r)); j, i = np.meshgrid(np.arange(-m, m + 1) * r, -np.arange(-m, m + 1) * r); u, v = j * math.cos(th) + i * math.sin(th), -j * math.sin(th) + i * math.cos(th); e = lambda d: np.clip(d / r + .5, 0, 1); return (e(u - a) * e(b - u) * np.exp(-(v / l) ** 2)).astype(np.float32)

def trace(R, TH, zl, zh, bad, x0, y1, S=S):
    zf = .2 / S; n = R.shape[0]; jj, ii = np.meshgrid(np.arange(n, dtype=np.float32), np.arange(n, dtype=np.float32)); dx, dy = np.cos(TH), -np.sin(TH); sm = lambda s: cv2.remap(R, jj + s * dx, ii + s * dy, cv2.INTER_LINEAR); a, b = sm(1.), sm(-1.); pk = (R > a) & (R >= b) & (R > .032) & (R < .42) & ~bad; off = np.clip(.5 * (a - b) / np.maximum(2 * R - a - b, 1e-4), -.7, .7); I, J = np.nonzero(pk)
    if not len(I): return []
    off = off[I, J]; X = J + off * dx[I, J]; Y = I + off * dy[I, J]; r = R[I, J]; t = TH[I, J]; T = cKDTree(np.c_[X, Y]); used = np.zeros(len(I), bool); L = []
    def walk(k, sg):
        o = []; d = t[k]
        while True:
            # 進む向き: 高い側を左に見て進む（向き d の右 90 度）。sg = -1 なら逆
            a = d - math.pi / 2 * sg; ex, ey = math.cos(a), -math.sin(a); c = [q for q in T.query_ball_point((X[k], Y[k]), 3.4 * zf) if q != k and not used[q]]; best = None
            for q in c:
                vx, vy = X[q] - X[k], Y[q] - Y[k]; l = math.hypot(vx, vy)
                if l < .55 * zf: continue
                f = (vx * ex + vy * ey) / l; e = math.cos(t[q] - d)
                if f < .80 or e < .60: continue
                s = l / zf * (1 + 3 * (1 - f)) + 2 * (1 - e) - 6 * min(r[q], .12)
                if best is None or s < best[0]: best = (s, q)
            if best is None: return o
            k = best[1]; d = d + math.atan2(math.sin(t[k] - d), math.cos(t[k] - d)) * .7; o.append(k); used[k] = True
            shade(k)
    def shade(k):
        """フィルターの裾でできる、平行な弱い線を消す"""
        for q in T.query_ball_point((X[k], Y[k]), 5.5 * zf):
            if math.hypot(X[q] - X[k], Y[q] - Y[k]) < 1.3 * zf or abs(math.cos(t[q] - t[k])) > .6 and r[q] < (.8 if math.cos(t[q] - t[k]) < 0 else 1.05) * r[k] and abs((X[q] - X[k]) * math.cos(t[k]) - (Y[q] - Y[k]) * math.sin(t[k])) > 1.3 * zf: used[q] = True
    for k in np.argsort(-r):
        if used[k] or r[k] < .055: continue
        used[k] = True; shade(k); c = walk(k, -1)[::-1] + [k] + walk(k, 1)
        if len(c) * S >= 1.2: L.append(np.array(c))
    L = join(L, X, Y, t, S); out = []
    for c in L:
        p = np.c_[x0 + (X[c] + .5) * S, y1 - (Y[c] + .5) * S, zl[I[c], J[c]], zh[I[c], J[c]]]; d = np.r_[0, np.cumsum(np.hypot(*np.diff(p[:, :2], axis=0).T))]
        if d[-1] < 1.6 or np.median(r[c]) < .05: continue
        u = np.arange(0, d[-1] + .1, .2); q = np.stack([np.interp(u, d, p[:, k]) for k in range(4)], 1); q[:, :2] = fair(gaussian_filter1d(q[:, :2], 1.2, axis=0, mode='nearest'), 2.6, .16); q[:, 2:] = gaussian_filter1d(q[:, 2:], 5., axis=0, mode='nearest'); out.append(q)
    return out

def fair(p, L=3., tol=.22, h=.2):
    """等間隔（h m）の点の列を、直線と円弧のつながりに近い、波打ちのない線にする: 曲がり具合の変わり方（3 階の差）をおさえる。波長 L m より細かい揺れが消える。
    もとの線から tol m より離れる所（ほんとうの角）では、おさえ方をゆるめる"""
    from scipy.linalg import solveh_banded
    n = len(p)
    if n < 6: return p
    lam = (L / (2 * math.pi * h)) ** 6; v = np.ones(n - 3); d = np.array([-1., 3., -3., 1.]); x = p
    for _ in range(4):
        A = np.zeros((4, n)); A[0] = 1.
        for i in range(4):
            for j in range(i, 4): A[j - i, i:i + n - 3] += lam * v * d[i] * d[j]
        x = solveh_banded(A, p, lower=True); r = np.hypot(*(x - p)[:, :2].T); m = np.array([r[max(0, i - 3):i + 7].max() for i in range(n - 3)]); w = 1 / (1 + (m / tol) ** 6)
        if np.abs(w - v).max() < .05: break
        v = np.minimum(v, np.maximum(w, 1e-4))
    return x

def join(L, X, Y, t, S=S):
    """車などで切れた線を、向きがそろっている時だけつなぐ（すき間 3 m まで）"""
    L = [list(c) for c in L]; go = True
    while go:
        go = False; A = np.array([(X[c[0]], Y[c[0]]) for c in L]).reshape(-1, 2); T = cKDTree(A) if len(L) else None
        for i, c in enumerate(L):
            e = c[-1]; p = np.array((X[e], Y[e])); b = None
            for j in T.query_ball_point(p, 3. / S):
                if j == i or not L[j]: continue
                g = A[j] - p; l = np.hypot(*g); a = t[e] - math.pi / 2; d = L[j][0]
                if l < .5 or (g[0] * math.cos(a) - g[1] * math.sin(a)) / l < .94 or math.cos(t[e] - t[d]) < .85: continue
                if b is None or l < b[0]: b = (l, j)
            if b: L[i] = c + L[b[1]]; L[b[1]] = []; go = True; break
        L = [c for c in L if c]
    return [np.array(c) for c in L]

def cell(X, Y, dbg=None):
    import pack as PK, facades_run as FR
    x0, y0 = X - MG, Y - MG; n = int((250 + 2 * MG) / S); P = ground_points(x0, y0, x0 + 250 + 2 * MG, y0 + 250 + 2 * MG)
    if len(P) < 500: return []
    R, TH, zl, zh, W = steps(P, x0, y0 + 250 + 2 * MG, n); B = FR.charts_of(X, Y)[0]; fm = PK.foot_mask(x0, y0, x0 + 250 + 2 * MG, y0 + 250 + 2 * MG, S, B); dw = cv2.distanceTransform((fm == 0).astype(np.uint8), cv2.DIST_L2, 5) * S; jj, ii = np.meshgrid(np.arange(n, dtype=np.float32), np.arange(n, dtype=np.float32)); up = cv2.remap(dw, jj + np.cos(TH) * .45 / S, ii - np.sin(TH) * .45 / S, cv2.INTER_LINEAR); bad = (dw < .35) | (up < .25)      # 壁ぎわの盛り上がりは縁石ではない
    if dbg is not None: dbg.update(R=R, TH=TH, W=W, dw=dw)
    import props as PRP
    RD = PRP.roads(); RT = cKDTree(RD[:, :2]) if RD is not None and len(RD) else None
    L = trace(R, TH, zl, zh, bad, x0, y0 + 250 + 2 * MG); o = []
    for q in L:
        h = q[:, 3] - q[:, 2]; k = shapely.LineString(q[:, :2]).simplify(.035); c = np.array(k.coords); t = cKDTree(q[:, :2]); i = np.unique(t.query(c)[1]); g = []                                            # 曲がりの少ない点を省く。直線でも 3 m ごとに残す
        for a, b in zip(i[:-1], i[1:]): m = max(1, int(math.ceil((b - a) * .2 / 3.))); g += [int(a + (b - a) * v / m) for v in range(m)]
        g.append(int(i[-1])); p = q[g]
        if np.median(h) < .045 or len(q) * .2 < 2.4 and np.median(h) < .08: continue
        m = np.array([q[len(q) // 4, :2], q[len(q) // 2, :2], q[3 * len(q) // 4, :2]])                                                    # 道の近くだけ。両側が土や草なら縁石ではない
        if RT is not None and np.median(RT.query(m)[0]) > 14: continue
        o.append([[round(float(v[0] - E0), 3), round(float(v[1] - N0), 3), round(float(v[2] - H0), 3), round(float(max(v[3], v[2] + .02) - H0), 3)] for v in p])
    return [q for q in o if any(X <= v[0] + E0 < X + 250 and Y <= v[1] + N0 < Y + 250 for v in q)]

class Pic:
    """地面の絵（写真から作った、いまの姿）: 明るさと色みを、線にそった断面で調べる"""
    def __init__(s, X, Y):
        s.X, s.Y = X, Y; a = cv2.imread(f'{OUT}/gnd/{X}_{Y}.webp'); s.on = a is not None
        if not s.on: return
        s.n = 2500; s.r = 250 / s.n; x = np.log(cv2.resize(a, (s.n, s.n), interpolation=cv2.INTER_AREA).astype(np.float32) + 8); m = x.mean(-1); s.L = m; s.F = np.dstack([m, (x[..., 2] - m) * 1.6, (x[..., 0] - m) * 1.6])
    def at(s, p, F=None):
        return cv2.remap(s.F if F is None else F, ((p[..., 0] + E0 - s.X) / s.r - .5).astype(np.float32), ((s.Y + 250 - N0 - p[..., 1]) / s.r - .5).astype(np.float32), cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
    def sect(s, q, lo=-1.2, hi=1.2, st=.08, ln=3.):
        """線を約 3 m ずつに分け、それぞれの断面（線と直角、左が正）の中央値を返す: 位置 u, [(始まり, 終わり, 断面 (k, 3))]"""
        d = np.r_[0, np.cumsum(np.hypot(*np.diff(q[:, :2], axis=0).T))]; v = np.arange(0, d[-1], .12); f = lambda a, w=v: np.interp(w, d, a); P = np.c_[f(q[:, 0]), f(q[:, 1])]; T_ = np.c_[f(q[:, 0], v + .3) - f(q[:, 0], v - .3), f(q[:, 1], v + .3) - f(q[:, 1], v - .3)]; T_ /= np.maximum(np.hypot(T_[:, 0], T_[:, 1]), 1e-6)[:, None]; N = np.c_[-T_[:, 1], T_[:, 0]]; u = np.arange(lo, hi + 1e-6, st); A = s.at(P[:, None] + N[:, None] * u[None, :, None]); m = max(1, int(round(d[-1] / ln))); e = np.linspace(0, len(v), m + 1).astype(int); return u, [(d[-1] * i / m, d[-1] * (i + 1) / m, np.median(A[e[i]:e[i + 1]], 0)) for i in range(m) if e[i + 1] > e[i]]

def evid(u, P):
    """断面に、線の近く（±0.3 m）のはっきりした境目があるか。戻り値: 近くの境目の強さ, 離れた所の境目の強さ, 両側の色の差"""
    k = 2; E = np.abs(P[k:] - P[:-k]).max(-1); c = (u[k:] + u[:-k]) / 2; a, b = P[(u > .3) & (u < 1.1)].mean(0), P[(u < -.3) & (u > -1.1)].mean(0); return float(E[abs(c) <= .32].max()), float(E[abs(c) > .45].max()), float(np.abs(a - b).max())

def photo_lines(X, Y, G, L):
    """いまの写真から縁石を見つける: 車道と歩道の境目（写真からの判定）をたどり、±0.9 m の中で、明るい細い帯やはっきりした境目に吸いつける。L: 生きている LiDAR の線"""
    C = cv2.imread(f'{OUT}/gnd/{X}_{Y}_c.png', -1); r = .1; n = 2500; one = lambda k: cv2.resize((C == k).astype(np.float32), (n, n), interpolation=cv2.INTER_LINEAR); p = cv2.GaussianBlur(one(1) - one(2) - one(3), (0, 0), .35 / r); ho = cv2.resize(((C == 0) | foot(X, Y, C.shape[0])).astype(np.float32), (n, n), interpolation=cv2.INTER_LINEAR) > .5; no = cv2.dilate(ho.astype(np.uint8), np.ones((9, 9), np.uint8)); dw = np.minimum(cv2.distanceTransform((~ho).astype(np.uint8), cv2.DIST_L2, 5) * r, 2.).astype(np.float32); px = lambda q: np.round(np.c_[(q[:, 0] + E0 - X) / r - .5, (Y + 250 - q[:, 1] - N0) / r - .5] * 16).astype(np.int32)
    for q in L: cv2.polylines(no, [px(q)], False, 1, 24, cv2.LINE_8, 4)
    import props as PRP
    RD = PRP.roads(); RD = RD[(abs(RD[:, 0] - X - 125) < 145) & (abs(RD[:, 1] - Y - 125) < 145)] - [E0, N0, 0, 0, 0] if RD is not None else None; RT = cKDTree(RD[:, :2]) if RD is not None and len(RD) else None
    no[:3] = no[-3:] = 1; no[:, :3] = no[:, -3:] = 1; o = []; st = .06; U = np.arange(-1.5, 1.5 + 1e-6, st); K = np.flatnonzero(abs(U) < .91); Cu = lambda A, a, b: (lambda c, i, j: (c[:, np.clip(j, 0, len(U))] - c[:, np.clip(i, 0, len(U))]) / np.maximum(np.clip(j, 0, len(U)) - np.clip(i, 0, len(U)), 1)[None, :, None])(np.concatenate([np.zeros_like(A[:, :1]), np.cumsum(A, 1)], 1), np.arange(len(U)) + int(round(a / st)), np.arange(len(U)) + int(round(b / st)) + 1)
    for c in cv2.findContours((p > 0).astype(np.uint8), cv2.RETR_LIST, cv2.CHAIN_APPROX_NONE)[0]:
        c = c[:, 0]; ok = no[c[:, 1], c[:, 0]] == 0
        if ok.sum() < 25 or len(c) < 70 and ok.all(): continue
        if not ok.all(): k = int(np.argmin(ok)); c, ok = np.roll(c, -k, 0), np.roll(ok, -k)
        else: c, ok = np.r_[c, c[:12]], np.r_[ok, ok[:12]]
        e = np.flatnonzero(np.diff(np.r_[0, ok.astype(np.int8), 0]))
        for a, b in zip(e[::2], e[1::2]):
            q = c[a:b].astype(np.float64); d = np.r_[0, np.cumsum(np.hypot(*np.diff(q, axis=0).T))]
            if d[-1] * r < 2.5 or np.hypot(*np.ptp(q, axis=0)) * r < 2.: continue
            w = np.arange(0, d[-1], .2 / r); q = np.c_[np.interp(w, d, q[:, 0]), np.interp(w, d, q[:, 1])]; q = gaussian_filter1d(q, 3.5, axis=0, mode='nearest'); q = np.c_[X - E0 + (q[:, 0] + .5) * r, Y + 250 - N0 - (q[:, 1] + .5) * r]
            t = np.gradient(q, axis=0); t /= np.maximum(np.hypot(t[:, 0], t[:, 1]), 1e-6)[:, None]; N = np.c_[-t[:, 1], t[:, 0]]; f = lambda e: cv2.remap(p, ((q[:, 0] + e * N[:, 0] + E0 - X) / r - .5).astype(np.float32), ((Y + 250 - N0 - q[:, 1] - e * N[:, 1]) / r - .5).astype(np.float32), cv2.INTER_LINEAR).mean()
            if f(.5) > f(-.5): q = q[::-1]; t = -t[::-1]; N = np.c_[-t[:, 1], t[:, 0]]                # 歩道の側（高い側）を左に
            A = gaussian_filter1d(G.at(q[:, None] + N[:, None] * U[None, :, None]), 2., axis=0, mode='nearest'); m, l, h, l2, h2 = Cu(A, -.10, .10), Cu(A, -.46, -.20), Cu(A, .20, .46), Cu(A, -.22, -.04), Cu(A, .04, .22); sp = m[..., 0] - np.maximum(l[..., 0], h[..., 0]); gr = np.abs(h2 - l2).max(-1); sc = (np.clip(sp, -.1, .13) + .5 * np.clip(gr, 0, .2) - .05 * (U / .9) ** 2)[:, K]; P_ = q[:, None] + N[:, None] * U[K][None, :, None]; sc = sc - 1. * (cv2.remap(dw, ((P_[..., 0] + E0 - X) / r - .5).astype(np.float32), ((Y + 250 - N0 - P_[..., 1]) / r - .5).astype(np.float32), cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE) < .62); M = len(q); B = np.zeros((M, len(K)), np.int8); v = sc[0].copy()
            for i in range(1, M):
                z = np.stack([np.r_[-1e9, v[:-1]] - .012, v, np.r_[v[1:], -1e9] - .012]); b_ = z.argmax(0); B[i] = b_ - 1; v = z.max(0) + sc[i]
            k = int(v.argmax()); path = np.zeros(M, int)
            for i in range(M - 1, -1, -1): path[i] = k; k = k + B[i][k] if i else k
            g = K[path]; I = np.arange(M); u = gaussian_filter1d(U[g], 2., mode='nearest'); q = q + N * u[:, None]; far = np.abs(h[I, g] - l[I, g]).max(-1); wt = uniform(sp[I, g], 11), uniform(gr[I, g], 11), uniform(far, 11); good = ((wt[0] > .045) | (wt[1] > .075) & (wt[2] > .06)) & (sc[I, path] > -.5); dr = np.gradient(gaussian_filter1d(q, 3., axis=0, mode='nearest'), axis=0); dr /= np.maximum(np.hypot(dr[:, 0], dr[:, 1]), 1e-6)[:, None]
            if RT is not None:                                                                 # 道を横切る向きの所（曲がり角・島の先）は、はっきり見える時だけ
                rd, ri = RT.query(q); cr = np.abs(dr[:, 0] * np.sin(RD[ri, 2]) - dr[:, 1] * np.cos(RD[ri, 2])); good &= (cr < .62) | (rd > 16) | (wt[0] > .085) | (wt[1] > .12) & (wt[2] > .10)
            an = np.unwrap(np.arctan2(dr[:, 1], dr[:, 0])); tn = np.abs(an[np.minimum(I + 4, M - 1)] - an[np.maximum(I - 4, 0)]); good &= tn < 1.95                 # 半径 80 cm より急な曲がりは、縁石ではない
            good = uniform(good.astype(float), 9) > .5; e2 = np.flatnonzero(np.diff(np.r_[0, good.astype(np.int8), 0])); gp = [(b_, a_) for b_, a_ in zip(e2[1:-1:2], e2[2::2])]
            for (b_, a_), l0, l1 in zip(gp, e2[1::2] - e2[::2], (e2[1::2] - e2[::2])[1:]):       # 同じ境目の上の切れ目: 5 m まで、まっすぐ続くなら 15 m までつなぐ
                if b_ >= a_ or min(l0, l1) < 7: continue
                c0, c1 = q[b_ - 1], q[a_]; ch = c1 - c0; ln = max(np.hypot(*ch), 1e-6); dev = np.abs((q[b_:a_, 0] - c0[0]) * ch[1] - (q[b_:a_, 1] - c0[1]) * ch[0]) / ln; st_ = min(dr[max(b_ - 4, 0)] @ ch, dr[min(a_ + 3, M - 1)] @ ch) / ln
                if ln < 15 and st_ > .97 and dev.max() < .9: q[b_:a_] = c0 + ch * np.linspace(0, 1, a_ - b_ + 2)[1:-1, None]; good[b_:a_] = True
                elif (a_ - b_) * .2 < 5. and (sc[I, path][b_:a_] > -.5).all() and st_ > .8: good[b_:a_] = True
            e2 = np.flatnonzero(np.diff(np.r_[0, good.astype(np.int8), 0]))
            for a_, b_ in zip(e2[::2], e2[1::2]):
                if (b_ - a_) * .2 >= 2.4: o.append(fair(q[a_:b_], 4.6, .26))
    return o

def snap(G, q, lim=.7, dbg=None, rest=-.10):
    """点群の縁石の線を、地面の絵に写っている縁石の車道側のふち（暗い路面から、明るい石・歩道へ変わる所）に合わせて、横へ動かす（±0.7 m まで、ゆっくり変わる）。見えない所は rest（点群の線の、ふだんのずれ）だけ動かす"""
    d = np.r_[0, np.cumsum(np.hypot(*np.diff(q[:, :2], axis=0).T))]
    if d[-1] < 2.4: return q
    w = np.linspace(0, d[-1], int(round(d[-1] / .2)) + 1); P = np.c_[np.interp(w, d, q[:, 0]), np.interp(w, d, q[:, 1])]; s_ = gaussian_filter1d(P, 2.5, axis=0, mode='nearest'); t = np.gradient(s_, axis=0); t /= np.maximum(np.hypot(t[:, 0], t[:, 1]), 1e-6)[:, None]; N = np.c_[-t[:, 1], t[:, 0]]; st = .05; U = np.arange(-1.2, 1.2 + 1e-6, st); K = np.flatnonzero(abs(U) < lim + .01); A = gaussian_filter1d(G.at(P[:, None] + N[:, None] * U[None, :, None]), 3.5, axis=0, mode='nearest')
    C = np.concatenate([np.zeros_like(A[:, :1]), np.cumsum(A, 1)], 1); n = len(U)
    def mean(a, b): i, j = np.clip(np.arange(n) + int(round(a / st)), 0, n), np.clip(np.arange(n) + int(round(b / st)) + 1, 0, n); return (C[:, j] - C[:, i]) / np.maximum(j - i, 1)[None, :, None]
    m, l, h, h2 = mean(.05, .15), mean(-.25, -.05), mean(.05, .30), mean(.25, .45); e1 = (m - l)[..., 0]; gr = np.abs(h - l).max(-1); yl = np.minimum(l[..., 2], h2[..., 2]) - m[..., 2]      # 黄色い線は、青みが両側より低い
    sc = (np.clip(e1, -.05, .16) + .3 * np.clip(gr, 0, .2) - .03 * (U / lim) ** 2 - 1. * np.clip(yl - .10, 0, .3) - .5 * np.clip(e1 - .45, 0, .4))[:, K]; M = len(P); B = np.zeros((M, len(K)), np.int8); v = sc[0].copy()
    for i in range(1, M): z = np.stack([np.r_[-1e9, v[:-1]] - .02, v, np.r_[v[1:], -1e9] - .02]); b = z.argmax(0); B[i] = b - 1; v = z.max(0) + sc[i]
    k = int(v.argmax()); path = np.zeros(M, int)
    for i in range(M - 1, -1, -1): path[i] = k; k = k + B[i][k] if i else k
    g = K[path]; I = np.arange(M); u = U[g]; a, b, c = uniform(e1[I, g], 15), uniform(gr[I, g], 15), uniform(yl[I, g], 15); ok = (a > .035) | (a > .015) & (b > .08); ok &= c < .12
    if ok.sum() < 8: return np.c_[np.interp(d, w, P[:, 0] + rest * N[:, 0]), np.interp(d, w, P[:, 1] + rest * N[:, 1]), q[:, 2:4]] if rest else q
    e = np.interp(w, w[ok], u[ok]); dn = np.abs(w[:, None] - w[ok][None]).min(1) if M * ok.sum() < 4e6 else np.where(ok, 0, 9.); e = gaussian_filter1d(rest + (e - rest) * np.clip(1.5 - dn / 4., 0, 1), 5., mode='nearest'); x = np.unique(np.r_[d, w[::4], w[-1]]); f = lambda a: np.interp(x, w, a); o = np.c_[np.interp(x, d, q[:, 0]) + f(e) * f(N[:, 0]), np.interp(x, d, q[:, 1]) + f(e) * f(N[:, 1]), np.interp(x, d, q[:, 2]), np.interp(x, d, q[:, 3])]
    if dbg is not None: dbg.append((float(d[-1]), float(ok.mean()), float(np.abs(e).mean()), float(e.mean())))
    i = shapely.LineString(o[:, :2]).simplify(.02); c = np.array(i.coords); k = cKDTree(o[:, :2]).query(c)[1]; k = np.unique(np.r_[0, k, len(o) - 1]); return o[k]

def foot(X, Y, n):
    """建物の中（True）。行 0 = 北"""
    import pack as PK, facades_run as FR
    B = FR.charts_of(X, Y)[0]; return PK.foot_mask(X, Y, X + 250, Y + 250, 250 / n, B)[:n, :n] != 0

def uniform(a, k): return cv2.blur(np.float32(a)[None], (k, 1), borderType=cv2.BORDER_REPLICATE)[0]

def current(X, Y):
    """LiDAR の縁石のうち、いまの写真でも残っているもの（1）と、写真で見つけた新しい縁石（2）。$OUT/kerb/X_Y_v.json : [[種類, 線], …]"""
    p, f, g = f'{OUT}/kerb/{X}_{Y}_v.json', f'{OUT}/kerb/{X}_{Y}.json', f'{OUT}/gnd/{X}_{Y}.webp'; dep = [q for q in (f, g, os.path.abspath(__file__)) if os.path.exists(q)]
    if os.path.exists(p) and all(os.path.getmtime(p) >= os.path.getmtime(q) for q in dep[:2]): return [(k, np.float64(q)) for k, q in json.load(open(p))]
    R = [np.float64(q) for q in json.load(open(f))] if os.path.exists(f) else []; G = Pic(X, Y)
    if not G.on or not os.path.exists(f'{OUT}/gnd/{X}_{Y}_c.png'): return [(1, q) for q in R]
    o = []; bad = []
    EN = np.array([q[i, :2] for q in R for i in (0, -1)]).reshape(-1, 2)
    for n_, q in enumerate(R):
        d = np.r_[0, np.cumsum(np.hypot(*np.diff(q[:, :2], axis=0).T))]; u, S_ = G.sect(q); ok = []; alone = d[-1] < 4.6 and all(np.sort(np.hypot(*(EN - q[i, :2]).T))[1] > 1. for i in (0, -1))      # ほかの線につながらない短い線は、写真にはっきり見える時だけ残す
        for a, b, P in S_: e, x, s = evid(u, P); ok.append(e > .085 and s > .06 and e > 1.15 * x if alone else e > .055 or s > .07 or x < .035)
        ok = np.array(ok); k = ok.copy()
        for i in range(len(ok)): w = ok[max(0, i - 1):i + 2]; k[i] = w.mean() >= .5
        i = 0
        while i < len(k):
            j = i
            while j + 1 < len(k) and k[j + 1] == k[i]: j += 1
            a, b = S_[i][0], S_[j][1]; w = np.r_[a, d[(d > a + .05) & (d < b - .05)], b]; z = np.stack([np.interp(w, d, q[:, c]) for c in range(4)], 1); (o if k[i] else bad).append(z); i = j + 1
    N = photo_lines(X, Y, G, o); C = cv2.imread(f'{OUT}/gnd/{X}_{Y}_c.png', -1); rc = 250 / C.shape[0]; NT = cKDTree(np.concatenate(N)) if N else None; k_ = []                    # 両側とも歩道で、低い側のすぐ先に新しい縁石があれば、作り直される前の縁石
    for q in o:
        d = np.r_[0, np.cumsum(np.hypot(*np.diff(q[:, :2], axis=0).T))]; w = np.arange(0, d[-1] + .01, .5); m = np.c_[np.interp(w, d, q[:, 0]), np.interp(w, d, q[:, 1])]
        v = np.gradient(m, axis=0); v /= np.maximum(np.hypot(v[:, 0], v[:, 1]), 1e-6)[:, None]; n = np.c_[-v[:, 1], v[:, 0]]
        if len(m) < 4: continue
        g = lambda e: (C[np.clip(((Y + 250 - N0 - m[:, 1] - e * n[:, 1]) / rc).astype(int), 0, C.shape[0] - 1), np.clip(((m[:, 0] + e * n[:, 0] + E0 - X) / rc).astype(int), 0, C.shape[0] - 1)] != 1).astype(np.float32); ins = uniform((g(-.4) + g(-.7) + g(-1.) + g(.5)) / 4, 9) > .75; nr = np.zeros(len(m), bool)
        if d[-1] < 6 and (g(-.4) + g(-.8) + g(-1.3)).mean() / 3 > .8: continue                          # 車道から離れた、短い段差（木の根もと・花だんなど）
        if NT is not None: dd = np.stack([NT.query(m - e * n)[0] for e in (1., 2., 3., 4.)]); nr = dd.min(0) < .8
        k = uniform((~(ins & nr)).astype(np.float32), 9) > .5; e = np.flatnonzero(np.diff(np.r_[0, k.astype(np.int8), 0]))
        for a, b in zip(e[::2], e[1::2]):
            a, b = w[a], (d[-1] if b >= len(w) else w[b - 1])
            if b - a > 1.5: z = np.r_[a, d[(d > a + .05) & (d < b - .05)], b]; k_.append(np.stack([np.interp(z, d, q[:, c]) for c in range(4)], 1))
    o = [snap(G, q) for q in k_]; J = [(1, q) for q in o if np.hypot(*np.diff(q[:, :2], axis=0).T).sum() > 1.5]
    if N:
        import facades as F, pack as PK
        g_ = F.fill_nan(ras_window('gnd', X - 8, Y - 8, X + 258, Y + 258)).astype(np.float32); g_ = PK.smooth_ground(g_, np.zeros(g_.shape, bool)); A = np.concatenate([q[:, :2] for q in bad]) if bad else np.full((1, 2), 1e9); BT = cKDTree(A)
        EL = np.array([np.r_[v[i, :2], (v[i, :2] - v[k, :2]) / max(np.hypot(*(v[i, :2] - v[k, :2])), 1e-6)] for v in o for i, k in ((0, min(3, len(v) - 1)), (-1, max(-4, -len(v))))]).reshape(-1, 4)
        for n_, q in enumerate(N):                                                              # 点群の縁石の端が 2.6 m 以内の、同じ向きの所にあれば、そこまでのばす
            for i, k in ((0, min(4, len(q) - 1)), (-1, max(-5, -len(q)))):
                if not len(EL): break
                v = q[i, :2] - q[k, :2]; v = v / max(np.hypot(*v), 1e-6); d_ = EL[:, :2] - q[i, :2]; l_ = np.hypot(d_[:, 0], d_[:, 1]); ok = (l_ > .05) & (l_ < 2.6) & (d_ @ v > .82 * l_) & (EL[:, 2:4] @ v < -.7)
                if ok.any(): z_ = EL[np.where(ok, l_, 9e9).argmin(), :2][None]; q = np.r_[z_, q[:, :2]] if i == 0 else np.r_[q[:, :2], z_]
            N[n_] = q
        for q in N:
            q = snap(G, np.c_[q[:, :2], np.zeros((len(q), 2))], .3, None, -.10); k = shapely.LineString(q[:, :2]).simplify(.05); c = np.array(k.coords); d = np.r_[0, np.cumsum(np.hypot(*np.diff(c, axis=0).T))]; w = np.unique(np.r_[d, np.arange(0, d[-1], 3.)]); c = np.c_[np.interp(w, d, c[:, 0]), np.interp(w, d, c[:, 1])]; z = cv2.remap(g_, ((c[:, 0] + E0 - X + 8) / .5 - .5).astype(np.float32), ((Y + 258 - N0 - c[:, 1]) / .5 - .5).astype(np.float32), cv2.INTER_LINEAR).ravel() - H0; J.append((2, np.c_[c, z - .035, z + .055]))
    json.dump([[k, np.round(q, 3).tolist()] for k, q in J], open(p + f'.{os.getpid()}', 'w'), separators=(',', ':')); os.replace(p + f'.{os.getpid()}', p); return J

def ends(q, w=4.):
    """線の始まりと終わり: 長さ, (点, 外向きの向き) × 2"""
    d = np.r_[0, np.cumsum(np.hypot(*np.diff(q[:, :2], axis=0).T))]; L = d[-1]; f = lambda s: np.array([np.interp(s, d, q[:, k]) for k in range(4)]); w = min(w, L); a, b, c, e = f(0), f(w), f(L), f(L - w); u = lambda v: v / max(np.hypot(*v), 1e-6); return L, a, u((a - b)[:2]), c, u((c - e)[:2])

# 手で読みとった縁石（写真でも点群でも見つからなかった所）: [(x, y, 高さ cm), …] 進む向きの左が高い
HAND = [[(394.45, 172.2, 13), (403, 172.85, 13), (411, 173.45, 13), (412.6, 173.6, 2), (420.2, 174.3, 2), (421.65, 174.55, 9)]]                      # エスキロル駐車場の坂の前
def hand(X, Y):
    R = []
    for q in HAND:
        q = np.float64(q); m = q[len(q) // 2, :2] + (E0, N0)
        if not (X <= m[0] < X + 250 and Y <= m[1] < Y + 250): continue
        d = np.r_[0, np.cumsum(np.hypot(*np.diff(q[:, :2], axis=0).T))]; u = np.unique(np.r_[np.arange(0, d[-1], 1.), d]); f = lambda k: np.interp(u, d, q[:, k]); x, y = f(0), f(1); t = np.gradient(np.c_[x, y], axis=0); t /= np.hypot(*t.T)[:, None]; z = ground_at(x + t[:, 1] * .5 + E0, y - t[:, 0] * .5 + N0) - H0; z = np.interp(u, u[np.isfinite(z)], z[np.isfinite(z)]); R.append(np.c_[x, y, uniform(z, 5), uniform(z, 5) + f(2) / 100])
    return R

def bridge(X, Y, dbg=None):
    """とぎれた縁石をつなぐ: 車・木・人にかくれて見えなかった所は、同じ向きに続く 2 本の線の間（40 m まで）を結ぶ。わき道の口（道の中心線が横切る・高い側も車道）はつながない。
    すき間のまん中がこの升にある物だけ。高さは点群の段差から（横断歩道や車の出入口で低くなっている所は 2 cm）。$OUT/kerb/X_Y_b.json : [線, …]"""
    p = f'{OUT}/kerb/{X}_{Y}_b.json'; f = f'{OUT}/gnd/{X}_{Y}_c.png'
    if not os.path.exists(f): return hand(X, Y)
    W = [(X + i, Y + j) for i in (-250, 0, 250) for j in (-250, 0, 250)]; Q = [q for c in W for _, q in current(*c) if len(q) > 1]; dep = [g for g in [f'{OUT}/kerb/{a}_{b}_v.json' for a, b in W] + [os.path.abspath(__file__)] if os.path.exists(g)]
    if dbg is None and os.path.exists(p) and all(os.path.getmtime(p) >= os.path.getmtime(g) for g in dep): return [np.float64(q) for q in json.load(open(p))]
    A, B = [], []                                                                              # A = 線の終わり、B = 線の始まり（進む向きの左が高い）
    for k, q in enumerate(Q):
        L, a, ua, c, uc = ends(q)
        if L > 2.: B.append((k, a, -ua)); A.append((k, c, uc))
    O = []; T = cKDTree(np.array([b[1][:2] for b in B])) if B else None
    for k, c, u in A:
        for j in T.query_ball_point(c[:2], 40.):
            k2, b, v = B[j]; d = b[:2] - c[:2]; g = float(np.hypot(*d)); m = (b[:2] + c[:2]) / 2 + (E0, N0)
            if k2 == k or g < .4 or not (X <= m[0] < X + 250 and Y <= m[1] < Y + 250): continue
            c1, c2 = u @ d / g, v @ d / g; lim = math.cos(math.radians(min(24, 9 + 20 / g)))
            if c1 >= lim and c2 >= lim and u @ v >= math.cos(math.radians(16)): O.append((g * (1 + 6 * (2 - c1 - c2)), g, c, b, k, k2, u, v))
    O.sort(key=lambda o: o[0]); ua, ub, R = set(), set(), []
    if O:
        import facades as F, props as PRP
        C = cv2.imread(f, -1); n = C.shape[0]; r = 250 / n; g_ = F.fill_nan(ras_window('gnd', X - 20, Y - 20, X + 270, Y + 270)).astype(np.float32); RD = PRP.roads(); RD = RD[(abs(RD[:, 0] - X - 125) < 165) & (abs(RD[:, 1] - Y - 125) < 165)]; RT = cKDTree(RD[:, :2]) if len(RD) else None; G = Pic(X, Y)
        gz = lambda p: cv2.remap(g_, ((p[:, 0] + E0 - X + 20) / .5 - .5).astype(np.float32), ((Y + 270 - N0 - p[:, 1]) / .5 - .5).astype(np.float32), cv2.INTER_LINEAR).ravel() - H0
    if O: D_ = [np.c_[(lambda d, q: (lambda w: (np.interp(w, d, q[:, 0]), np.interp(w, d, q[:, 1])))(np.arange(0, d[-1] + .1, .2)))(np.r_[0, np.cumsum(np.hypot(*np.diff(q[:, :2], axis=0).T))], q)] for q in Q]; DT = cKDTree(np.concatenate(D_)); DI = np.concatenate([np.full(len(a), i) for i, a in enumerate(D_)]); NEW = []
    for _, g, c, b, k, k2, u, v in O:
        if k in ua or k2 in ub: continue
        t = np.linspace(0, 1, max(3, int(g / .5) + 1)); ch = (b[:2] - c[:2]) / g; w = min(.75, g / 10); u, v = (a * (1 - w) + ch * w for a in (u, v)); h00, h10, h01, h11 = 2 * t ** 3 - 3 * t ** 2 + 1, t ** 3 - 2 * t ** 2 + t, -2 * t ** 3 + 3 * t ** 2, t ** 3 - t ** 2; q = h00[:, None] * c[:2] + h10[:, None] * u * g + h01[:, None] * b[:2] + h11[:, None] * v * g; e = np.gradient(q, axis=0); e /= np.maximum(np.hypot(*e.T), 1e-6)[:, None]; nn = np.c_[-e[:, 1], e[:, 0]]
        cl = lambda w: C[np.clip(((Y + 250 - N0 - q[:, 1] - w * nn[:, 1]) / r).astype(int), 0, n - 1), np.clip(((q[:, 0] + w * nn[:, 0] + E0 - X) / r).astype(int), 0, n - 1)]; hi, lo = np.stack([cl(w) for w in (.6, 1., 1.4)]), np.stack([cl(-w) for w in (.6, 1., 1.4)]); st = uniform(gz(q + .8 * nn) - gz(q - .8 * nn), 5); ms = float(np.median(st)); mouth = 0.; side = 0.
        if RT is not None:
            dd, ii = RT.query(q + (E0, N0), k=min(8, len(RD))); a = RD[ii, 2]; cr = np.abs(e[:, :1] * np.sin(a) - e[:, 1:] * np.cos(a)); mid = (t * g > .8) & (t * g < g - .8); mouth = float(((dd < 1.9) & (cr > .6))[mid].any()) if mid.any() else 0.
            w = (RD[ii, 0] - E0 - q[:, :1]) * nn[:, :1] + (RD[ii, 1] - N0 - q[:, 1:]) * nn[:, 1:]; side = float(((w < 0) & (w > -RD[ii, 3] / 2 - 3.6) & (cr < .35)).any(1).mean())      # 低い側のすぐ横に、同じ向きの車道がある
        why = 'mouth' if mouth and g > 2.5 else 'hi' if (hi == 1).mean() > .45 else 'step' if ms < -.04 or ms > .35 else '' if (lo == 1).mean() > .45 or side > .6 and ms > .045 or g < 3 and (lo == 1).mean() > .2 else 'lo'
        if why in ('hi', 'step') and (hi == 1).mean() < .9 and (lo == 1).mean() >= .5 and ms > -.4 and G.on:                        # 種類の判定では車道でも、地面の絵に縁石の線がはっきり見える所
            S_ = G.sect(q)[1]; u_ = np.arange(-1.2, 1.2 + 1e-6, .08); u_ = (u_[2:] + u_[:-2]) / 2; ev = np.mean([[(lambda a: a[0] > .055 and a[0] > 1.15 * a[1])(evid(np.arange(-1.2, 1.2 + 1e-6, .08), P)), np.abs(P[2:] - P[:-2]).max(-1)[abs(u_) <= .4].max()] for _, _, P in S_], 0); why = '' if ev[0] >= .5 and ev[1] >= .12 else why
        if not why:                                                                          # ほかの縁石と重なる・交わる線は引かない
            i = (t * g > .7) & (t * g < g - .7); m = q[i]
            if len(m): dd, ii = DT.query(m, k=6); why = 'over' if ((dd < .45) & (DI[ii] != k) & (DI[ii] != k2)).any() or NEW and min(np.hypot(*(np.concatenate(NEW)[:, None] - m[None]).transpose(2, 0, 1)).min(), 9) < .45 else ''
        if dbg is not None: dbg.append(dict(g=round(g, 2), c=c.tolist(), b=b.tolist(), why=why, hi1=round(float((hi == 1).mean()), 2), hi2=round(float((hi == 2).mean()), 2), lo1=round(float((lo == 1).mean()), 2), side=round(side, 2), step=round(ms, 3), cross=mouth, X=X, Y=Y))
        if why: continue
        ua.add(k); ub.add(k2); NEW.append(q); ha, hb = c[3] - c[2], b[3] - b[2]; h = np.clip(ha + (hb - ha) * t, .04, .20); lw = np.clip((.62 * h - st) / np.maximum(.3 * h, .01), 0, 1) * np.clip(np.minimum(t, 1 - t) * g / .7, 0, 1); h = h * (1 - lw) + .02 * lw; z = gz(q - .5 * nn); z = z + (c[2] - z[0]) * (1 - t) + (b[2] - z[-1]) * t; Z = np.c_[q, z, z + h]
        if g > 2.4: s_ = snap(G, Z, .35, None, 0.); w = np.clip(np.minimum(np.interp(np.hypot(*(s_[:, :2] - c[:2]).T), [0, 1.2], [0, 1]), np.interp(np.hypot(*(s_[:, :2] - b[:2]).T), [0, 1.2], [0, 1])), 0, 1)[:, None]; i = cKDTree(q).query(s_[:, :2])[1]; s_[:, :2] = q[i] * (1 - w) + s_[:, :2] * w; Z = np.r_[Z[:1], s_[1:-1], Z[-1:]] if len(s_) > 2 else Z
        if dbg is not None: dbg[-1]['z'] = Z.round(3).tolist()
        R.append(Z)
    R += hand(X, Y); json.dump([np.round(q, 3).tolist() for q in R], open(p + f'.{os.getpid()}', 'w'), separators=(',', ':')); os.replace(p + f'.{os.getpid()}', p); return R

def chain(R):
    """端どうしがつながる線（縁石と、つないだ所）を 1 本にする"""
    if len(R) < 2: return R
    S = cKDTree(np.array([q[0, :2] for q in R])); nx, pv = {}, {}
    for i, q in enumerate(R):
        d, j = S.query(q[-1, :2])
        if d < .03 and j != i and j not in pv: nx[i] = int(j); pv[int(j)] = i
    O, done = [], set()
    for i in [i for i in range(len(R)) if i not in pv] + list(range(len(R))):
        if i in done: continue
        q = [R[i]]; done.add(i)
        while i in nx and nx[i] not in done: i = nx[i]; done.add(i); q.append(R[i][1:])
        O.append(np.concatenate(q))
    return O

_K = {}
def lines(X, Y):
    """升とまわりの縁石の線（同じ線は 1 度だけ）。両側が土や草の線は除く"""
    if (X, Y) in _K: return _K[(X, Y)]
    R, seen = [], set()
    for i in (-250, 0, 250):
        for j in (-250, 0, 250):
            p = f'{OUT}/kerb/{X + i}_{Y + j}.json'; f = f'{OUT}/gnd/{X + i}_{Y + j}_c.png'
            if not os.path.exists(p) and not os.path.exists(f): continue
            C = cv2.imread(f, -1) if os.path.exists(f) else None
            for q in [q for _, q in current(X + i, Y + j)] + bridge(X + i, Y + j):
                if len(q) < 2: continue
                c = q[len(q) // 2, :2] + (E0, N0)
                if not (X + i <= c[0] < X + i + 250 and Y + j <= c[1] < Y + j + 250) or q[:, 0].max() + E0 < X - 12 or q[:, 0].min() + E0 > X + 262 or q[:, 1].max() + N0 < Y - 12 or q[:, 1].min() + N0 > Y + 262: continue
                if C is not None:
                    d = np.r_[0, np.cumsum(np.hypot(*np.diff(q[:, :2], axis=0).T))]; u = np.linspace(0, d[-1], 12); m = np.c_[np.interp(u, d, q[:, 0]), np.interp(u, d, q[:, 1])]; v = np.gradient(m, axis=0); v /= np.maximum(np.hypot(v[:, 0], v[:, 1]), 1e-6)[:, None]; n = np.c_[-v[:, 1], v[:, 0]]; r = 250 / C.shape[0]; g = lambda e: C[np.clip(((Y + j + 250 - N0 - m[:, 1] - e * n[:, 1]) / r).astype(int), 0, C.shape[0] - 1), np.clip(((m[:, 0] + e * n[:, 0] + E0 - X - i) / r).astype(int), 0, C.shape[1] - 1)]
                    if (g(.7) == 3).mean() > .5 and (g(-.7) == 3).mean() > .5: continue
                R.append(q)
    R = chain(R); _K.clear(); _K[(X, Y)] = R; return R

def classes(X, Y):
    """0.25 m の地面の種類（1 車道 2 歩道・広場 3 土・草、行 0 = 北）。写真からの判定を、縁石を境にしてととのえる"""
    p, f = f'{OUT}/gnd/{X}_{Y}_k.png', f'{OUT}/gnd/{X}_{Y}_c.png'; bridge(X, Y); dep = [q for q in (f, f'{OUT}/kerb/{X}_{Y}.json', f'{OUT}/kerb/{X}_{Y}_b.json') if os.path.exists(q)]
    if os.path.exists(p) and all(os.path.getmtime(p) >= os.path.getmtime(q) for q in dep): return cv2.imread(p, -1)
    if not os.path.exists(f): return None
    C = cv2.imread(f, -1); n = C.shape[0]; r = 250 / n; L = lines(X, Y); px = lambda q: np.round(np.c_[(q[:, 0] + E0 - X) / r - .5, (Y + 250 - q[:, 1] - N0) / r - .5] * 16).astype(np.int32); wall = np.zeros((n, n), np.uint8); hi, lo = np.zeros((n, n), np.uint8), np.zeros((n, n), np.uint8); U = np.zeros((n, n, 3), np.float32)
    for k in (1, 2, 3): U[..., k - 1] = cv2.blur((C == k).astype(np.float32), (3, 3))
    import props as PRP
    RD = PRP.roads(); q = RD[(abs(RD[:, 0] - X - 125) < 135) & (abs(RD[:, 1] - Y - 125) < 135) & (RD[:, 3] > 2.4)]; ax = np.zeros((n, n), np.uint8)                              # 車道のまん中は、まず車道
    for a in q: cv2.circle(ax, (int((a[0] - X) / r * 16), int((Y + 250 - a[1]) / r * 16)), int(max(.8, min(a[3], 9.) / 2 - .9) / r * 16), 1, -1, cv2.LINE_8, 4)
    kr = len(L) > 0; near = np.zeros((n, n), np.uint8)
    for q in L:
        v = np.gradient(q[:, :2], axis=0); v /= np.maximum(np.hypot(v[:, 0], v[:, 1]), 1e-6)[:, None]; m = np.c_[-v[:, 1], v[:, 0]]; cv2.polylines(wall, [px(q)], False, 1, 1, cv2.LINE_8, 4); cv2.polylines(near, [px(q)], False, 1, int(9 / r), cv2.LINE_8, 4)
        for a, e in ((hi, .55), (lo, -.55)): z = q.copy(); z[:, :2] += e * m; cv2.polylines(a, [px(z)], False, 1, 2, cv2.LINE_8, 4)
    U[..., 0] += 1.0 * (ax & near) + 5. * lo; U[..., 1] += 5. * hi * (C != 3); U[..., 2] += 3. * hi * (C == 3); w = (1 - wall).astype(np.float32); W = 1. + .5 * (ax & near) + 5. * (lo | hi); U *= w[..., None]; W = W * w
    for s in (3, 3, 3, 3, 3, 5, 5, 5, 5, 5, 3, 3, 3, 3):                                        # 縁石の線をまたがずに、まわりとならす
        for _ in range(4): b = np.maximum(cv2.blur(w, (3, 3)), 1e-3); U = cv2.blur(U, (3, 3)) / b[..., None] * w[..., None]
    for q in hand(X, Y):                                                                       # 手で読みとった縁石の高い側 1 m は歩道
        v = np.gradient(q[:, :2], axis=0); v /= np.hypot(*v.T)[:, None]; z = np.r_[q[:, :2], (q[:, :2] + np.c_[-v[:, 1], v[:, 0]])[::-1]]; m = np.zeros((n, n), np.uint8); cv2.fillPoly(m, [px(z)], 1, cv2.LINE_8, 4); U[m > 0] = (0, 1, 0)
    o = (U.argmax(-1) + 1).astype(np.uint8); o[C == 0] = np.where(near[C == 0] > 0, o[C == 0], 0); z = cv2.dilate(o, np.ones((3, 3), np.uint8)); o = np.where(wall > 0, z, o); cv2.imwrite(p + f'.{os.getpid()}.png', o); os.replace(p + f'.{os.getpid()}.png', p); return o

def run(a):
    X, Y = a; p = f'{OUT}/kerb/{X}_{Y}.json'
    if os.path.exists(p): return a, 0
    t = time.time()
    try: o = cell(X, Y)
    except Exception as e: import traceback; traceback.print_exc(); return a, repr(e)
    os.makedirs(OUT + '/kerb', exist_ok=True); json.dump(o, open(p + '.tmp', 'w'), separators=(',', ':')); os.replace(p + '.tmp', p); l = sum(np.hypot(*np.diff(np.float64(q)[:, :2], axis=0).T).sum() for q in o); return a, len(o), 'm', round(l), 'pts', sum(map(len, o)), round(time.time() - t, 1)

if __name__ == '__main__':
    from multiprocessing import Pool
    J = [tuple(map(int, a.split(','))) for a in sys.argv[2:]]
    with Pool(int(sys.argv[1])) as p:
        for r in p.imap_unordered(run, J): print(*r, flush=True)
