"""空中の電線を起こす。電柱（reseau.py）のてっぺんから、360° 写真の「空を背景にした細い暗い線」をたどる。
1. 電柱と電柱の間: 2 本をつなぐ縦の面に写真を写し、面の中のたるんだ線を 1 本ずつ拾う。いちばんよく写った写真を手本にし、ほかの写真でも合う横のずれ（腕木の出）を選ぶ
2. 家への引きこみ線: てっぺんから出る残りの線を空の中でたどり、建物に当たる所を端とする。ほかの写真で確かめる
使い方: python3 fils.py <並列> X,Y …   出力 $OUT/net/wire/X_Y.json : [{k, a, b, r（半径 mm）, p: [[x, y, z], …], q}, …]（原点からの座標、z は標高 − H0）"""
import os, sys
for k in ('OMP_NUM_THREADS', 'OPENBLAS_NUM_THREADS', 'NUMBA_NUM_THREADS'): os.environ.setdefault(k, '1')
import json, math, time, numpy as np, cv2
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import *
import facades as F, panolib as PL, reseau as RS
from collections import OrderedDict
from numba import njit
from scipy.spatial import cKDTree
cv2.setNumThreads(1)
KS, HN = 520., 590; _G = {}

def grid():
    if 'g' not in _G:
        v = np.arange(2 * HN) - HN + .5; x, y = np.meshgrid(v, -v); r = np.hypot(x, y); th = 2 * np.arctan(r / KS); s = np.sin(th) / np.maximum(r, 1e-6); _G['g'] = np.stack([x * s, y * s, np.cos(th)], -1).astype(np.float32)
    return _G['g']

def px(d):
    """向き（…, 3）→ 天頂を中心にした等角の絵の画素 (x, y)"""
    l = np.linalg.norm(d, axis=-1); h = np.hypot(d[..., 0], d[..., 1]); r = KS * h / np.maximum(l + d[..., 2], 1e-6); return HN - .5 + r * d[..., 0] / np.maximum(h, 1e-9), HN - .5 - r * d[..., 1] / np.maximum(h, 1e-9)

EL = lambda n: cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (n, n))
class Sky:
    """写真ごとの、空の絵: B 細い暗い線の深さ（明るさの対数）、E その確かさ 0..1（1 画素太らせた物）、K 空の所"""
    def __init__(s, V, n=70): s.V = V; s.c = OrderedDict(); s.n = n
    def get(s, j):
        if j in s.c: s.c.move_to_end(j); return s.c[j]
        V = s.V; I = RS.IMG.get(V.id[j], 'sd'); r = None
        if I is not None:
            I = I[0]; q = grid() @ V.R[j].astype(np.float32); u = (np.arctan2(q[..., 0], q[..., 1]) / (2 * np.pi) + .5) * I.shape[1] - .5; v = (.5 - np.arcsin(np.clip(q[..., 2], -1, 1)) / np.pi) * I.shape[0] - .5; m = cv2.remap(I, u.astype(np.float32), v.astype(np.float32), cv2.INTER_LINEAR, borderMode=cv2.BORDER_WRAP).astype(np.float32).mean(-1)
            L = np.log(m + 10); B = cv2.morphologyEx(L, cv2.MORPH_CLOSE, EL(11)) - L; sg = V.seg(j); k = (sg == 10).astype(np.uint8); k = cv2.morphologyEx(k, cv2.MORPH_CLOSE, EL(13)); k = cv2.erode(k, EL(7)); K = cv2.remap(k, u.astype(np.float32), v.astype(np.float32), cv2.INTER_NEAREST, borderMode=cv2.BORDER_WRAP) > 0
            g = cv2.GaussianBlur(L, (0, 0), 1.3); a, b, c = cv2.Sobel(g, cv2.CV_32F, 2, 0, ksize=3) / 4, cv2.Sobel(g, cv2.CV_32F, 0, 2, ksize=3) / 4, cv2.Sobel(g, cv2.CV_32F, 1, 1, ksize=3) / 4; h = (a + b) / 2 + np.sqrt(((a - b) / 2) ** 2 + c * c)       # 横切る向きの曲がり（谷の強さ）: 束の中でも 1 本ずつに分かれる
            ns = float(np.median(np.abs(h[K]))) if K.sum() > 500 else .002; e = np.clip((h - max(.003, 3. * ns)) / .0045, 0, 1) ** .7; r = (B.astype(np.float16), (cv2.dilate(e, np.ones((3, 3), np.uint8)) * 255).astype(np.uint8), (cv2.dilate(e, EL(5)) * 255).astype(np.uint8), K, np.clip(h - 1.5 * ns, 0, .06).astype(np.float32))
        s.c[j] = r
        while len(s.c) > s.n: s.c.popitem(last=False)
        return r
    def ridge(s, j, P):
        """点 P での、谷の強さ（なめらかに読む）"""
        r = s.get(j)
        if r is None: return np.zeros(P.shape[:-1], np.float32)
        x, y = px(P - s.V.C[j]); return cv2.remap(r[4], x.astype(np.float32), y.astype(np.float32), cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT)
    def look(s, j, P, wide=False):
        """点 P（…, 3）が、線の上か（0..1）と、空の中か"""
        r = s.get(j)
        if r is None: return np.zeros(P.shape[:-1], np.float32), np.zeros(P.shape[:-1], bool)
        d = P - s.V.C[j]; x, y = px(d); xi, yi = np.round(x).astype(int), np.round(y).astype(int); ok = (xi >= 0) & (yi >= 0) & (xi < 2 * HN) & (yi < 2 * HN) & (np.linalg.norm(d, axis=-1) > 1.2); xi, yi = np.where(ok, xi, 0), np.where(ok, yi, 0); return np.where(ok, r[2 if wide else 1][yi, xi], 0).astype(np.float32) / 255, ok & r[3][yi, xi]

DV = .04; RW = np.arange(-2.4, 2.2, DV)
@njit(cache=True)
def _shear(H, K, D, S, nmin):
    """傾き D・たるみ S ごとに、列をずらして横にそろえた時の、行ごとの平均。いちばん「すじ」がくっきりする組を選ぶ"""
    R, M = H.shape; best = -1.; bi = (0, 0); P = np.empty(R); 
    for i in range(len(D)):
        for q in range(len(S)):
            sh = np.empty(M)
            for m in range(M): u = (m + .5) / M; sh[m] = (D[i] * u - 4 * S[q] * u * (1 - u)) / .04
            for a in range(R):
                t = 0.; n = 0
                for m in range(M):
                    r = int(math.floor(a + sh[m] + .5))
                    if r >= 0 and r < R and K[r, m]: t += H[r, m]; n += 1
                P[a] = t / n if n >= nmin else 0.
            v = 0.
            for a in range(3, R - 3): w = P[a] - .5 * (P[a - 3] + P[a + 3]); v += max(w, 0.) ** 2
            v *= 1 - .12 * abs(D[i]) - .08 * S[q]
            if v > best: best = v; bi = (i, q)
    return best, bi

def bundle(H, E, K, L, nmax=3):
    """縦の面の絵（H 谷の強さ、E 確かさ、K 空）から、平行な線の束を拾う → [(a, b, たるみ, 確かさの平均, 見えた割合, 束の番号)]"""
    H = np.minimum(H, .03).copy(); E = E.copy(); M = H.shape[1]; D = np.arange(-2., 2.01, .08); S = np.arange(0, .055 * L + .3, .1); u = (np.arange(M) + .5) / M; out = []; nmin = max(10, int(.3 * M))
    for g in range(nmax):
        v, (i, q) = _shear(H, K, D, S, nmin); d, s = float(D[i]), float(S[q]); r = np.round(np.arange(len(RW))[:, None] + (d * u - 4 * s * u * (1 - u))[None] / DV).astype(int); ok = (r >= 0) & (r < len(RW)); r = np.where(ok, r, 0); m = np.arange(M)[None]; k = ok & K[r, m]; n = k.sum(1); h = np.where(k, H[r, m], 0).sum(1) / np.maximum(n, 1); e = np.where(k, E[r, m], 0).sum(1) / np.maximum(n, 1); h[n < nmin] = 0; hs = cv2.GaussianBlur(h[:, None].astype(np.float32), (1, 5), .8)[:, 0]; pk = [a for a in range(2, len(RW) - 2) if hs[a] >= hs[a - 1] and hs[a] > hs[a + 1] and hs[a] > .3 * hs.max() and e[max(0, a - 1):a + 2].max() > .62 and hs[a] > 1.08 * min(hs[max(0, a - 4):a].min(), hs[a + 1:a + 5].min())]
        if not pk: break
        for a in pk: out.append((float(RW[a]), float(RW[a]) + d, s, round(float(e[max(0, a - 1):a + 2].max()), 3), round(float(n[a]) / M, 2), g))
        for a in pk:
            for t in range(-3, 4): b = a + t; o = ok[b % len(RW)] if 0 <= b < len(RW) else None; (o is not None) and H.__setitem__((r[b][o], np.arange(M)[o]), 0)
        E = E * (H > 0)
    return out

def catena(A, B, s, n=9):
    u = np.linspace(0, 1, n)[:, None]; P = A + (B - A) * u; P[:, 2] -= 4 * s * (u * (1 - u))[:, 0]; return P

def nodes(X, Y, m=60, pmin=.5):
    """升のまわりの電柱（reseau.py mats の結果）"""
    N = []; Q = []
    for a in (-250, 0, 250):
        for b in (-250, 0, 250):
            f = f'{OUT}/net/mat/{X + a}_{Y + b}.json'
            if os.path.exists(f): Q += [dict(r, key=(X + a, Y + b, i), h=r['top'], top=r['z'] + r['top'], dir=[], way=[]) for i, r in enumerate(json.load(open(f))) if sum(r['p'][:3]) > pmin and X - m < r['x'] + E0 < X + 250 + m and Y - m < r['y'] + N0 < Y + 250 + m]
    for r in sorted(Q, key=lambda r: -(sum(r['p'][:3]) + .3 * min(1, r['las'] / 6) + .1 * r['q'])):                       # すぐそばの、同じくらいの高さの物は同じ 1 本
        if all(math.hypot(r['x'] - n['x'], r['y'] - n['y']) > (1.4 if abs(r['top'] - n['top']) < 1. else .45) for n in N): N.append(r)
    return N

def fixed(V, X, Y):
    """reseau.py mats で決めた、写真ごとの小さなずれの直しをかける"""
    K = {}
    for a in (-250, 0, 250):
        for b in (-250, 0, 250):
            f = f'{OUT}/net/cor/{X + a}_{Y + b}.json'
            if os.path.exists(f):
                for k, v in json.load(open(f)).items(): K.setdefault(k, []).append(v)
    for j, k in enumerate(V.id):
        if k in K: sx, sy, dz, ps = np.mean(K[k], 0); c, s = math.cos(ps), math.sin(ps); V.C[j] = V.C[j] + [sx, sy, dz]; V.R[j] = np.array([[c, s, 0], [-s, c, 0], [0, 0, 1.]]) @ V.R[j]
    V.t = cKDTree(V.C[:, :2]); return V

def span(sky, V, A, B, tA, tB, nph=7):
    """電柱 A・B の間の電線 → [(端 A の点, 端 B の点, たるみ, 点数, 合った写真の数)]"""
    a, b = np.array([A['x'], A['y'], tA]), np.array([B['x'], B['y'], tB]); L = float(np.hypot(*(b - a)[:2])); t = (b - a)[:2] / L; n = np.array([-t[1], t[0]]); c = V.C[:, :2] - a[:2]; al, D = c @ t, c @ n; ds = np.hypot(np.maximum(np.maximum(-al, al - L), 0), D); j = np.flatnonzero((ds < 24) & (np.abs(D) > .5)); M = 64; u = (np.arange(M) + .5) / M; base = a + (b - a) * u[:, None]; P = np.repeat(base[None], len(RW), 0); P[..., 2] += RW[:, None]; C = []
    for i in j[np.argsort(ds[j] + 6 / np.maximum(np.abs(D[j]), .5))][:14]:
        T, K = sky.look(i, P); vis = K[len(RW) // 2 - 20:len(RW) // 2 + 10].mean()
        if vis > .25: C.append((vis, int(i), sky.ridge(i, P), T, K))
        if len(C) >= nph: break
    if not C: return [], []
    H = []
    for vis, i, h, T, K in C:
        r = bundle(h, T, K, L); H.append((sum((v - .45) * min(1, w * 1.4) for *_, v, w, _ in r) / (1 + (float(ds[i]) / 16) ** 2), i, r))
    H.sort(key=lambda h: -h[0]); return H, C

def lift(C, A, B, n, w, eA, eB):
    """写真の位置 C から見て、縦の面 A–B の線 w = (a, b, たるみ) と重なる、横に eA, eB ずらした線 → (端 A, 端 B, たるみ)"""
    a, b = A + [0, 0, w[0]] - C, B + [0, 0, w[1]] - C; N = np.cross(a, b); D = float((C - A)[:2] @ n); o = []
    for P, e in ((A, eA), (B, eB)): p = P[:2] + n * e; o.append(np.array([*p, C[2] - (N[0] * (p[0] - C[0]) + N[1] * (p[1] - C[1])) / N[2]]))
    return o[0], o[1], w[2] * abs((eA + eB) / 2 - D) / max(abs(D), 1e-6)

def cover(sky, j, W, m=40):
    """線 W = [(端, 端, たるみ), …] が、写真 j の空の中で線の上に乗っている割合 → (n, 2): (確かさの平均, 空に見える割合)"""
    u = ((np.arange(m) + .5) / m)[:, None]; P = np.stack([a + (b - a) * u - np.c_[0 * u, 0 * u, 4 * s * u * (1 - u)] for a, b, s in W]); T, K = sky.look(j, P); k = K.sum(1); return np.c_[np.where(K, T, 0).sum(1) / np.maximum(k, 1), k / m]

ES = np.arange(-1.5, 1.51, .1)
def solve(sky, V, A, B, H, C, top, low):
    """束ごとに、横のずれ eA, eB を、ほかの写真と合うように選ぶ。A, B は面の下じきの点、top・low = 端の高さの上限と下限（A, B）"""
    L = float(np.hypot(*(B - A)[:2])); t = (B - A)[:2] / L; n = np.array([-t[1], t[0]]); out = []; J = [i for _, i, *_ in C]; used = []
    for q, i, r in H[:3]:
        for g in sorted({w[5] for w in r}):
            W = [w for w in r if w[5] == g]; c = V.C[i]; best = None; oth = [j for j in J if j != i]; m = 24; u = ((np.arange(m) + .5) / m)[:, None]; I_, G_ = np.meshgrid(ES, ES, indexing='ij'); Z = []
            for eA, eB in zip(I_.ravel(), G_.ravel()): Z.append([lift(c, A, B, n, w, eA, eB) for w in W])
            pt = np.float64([[a + (b - a) * u - np.c_[0 * u, 0 * u, 4 * s * u * (1 - u)] for a, b, s in z] for z in Z]); S = np.zeros((len(Z), len(W))); cnt = np.zeros((len(Z), len(W))); sup = np.zeros((len(Z), len(W)))
            for j in oth:
                T, K = sky.look(j, pt); k = K.sum(2); v = np.where(K, T, 0).sum(2) / np.maximum(k, 1); f = k / m; w_ = np.clip(f * 1.6 - .2, 0, 1) / (1 + (np.hypot(*((A + B)[:2] / 2 - V.C[j, :2])) / 18) ** 2); S += w_ * v; cnt += w_; sup += (v > .6) & (f > .3)
            za = np.float64([[z[0][2] for z in r_] for r_ in Z]); zb = np.float64([[z[1][2] for z in r_] for r_ in Z]); hi = np.maximum(za.max(1) - top[0], 0) + np.maximum(zb.max(1) - top[1], 0) + np.maximum(low[0] - za.max(1), 0) + np.maximum(low[1] - zb.max(1), 0); M = S.mean(1) / np.maximum(cnt.mean(1), .25) - .45 * hi - .03 * (np.abs(I_.ravel()) + np.abs(G_.ravel())); k = int(M.argmax()); out.append(dict(i=i, g=g, e=(float(I_.ravel()[k]), float(G_.ravel()[k])), m=float(M[k]), S=S[k] / np.maximum(cnt[k], 1e-6), sup=sup[k], W=[(a, b, s, w[3], w[4]) for (a, b, s), w in zip(Z[k], W)], n=len(oth), M=M.reshape(len(ES), -1)))
    return out

def pick(R):
    """手本の写真ごとの答えのうち、いちばん確かな物。線ごとに、ほかの写真でも見えた物か、手本ではっきり見えた物だけを残す"""
    best = None
    for r in R:
        W = [(w, float(v), int(c)) for w, v, c in zip(r['W'], r['S'], r['sup']) if (c >= 1 and w[3] > .62) or (w[3] > .9 and w[4] > .6 and (r['n'] == 0 or v > .45))]
        if not W: continue
        q = sum(min(w[3], 1) * min(1, w[4] * 1.3) * (.4 + .6 * min(1, max(v, 0) / .7)) for w, v, c in W) / len(W); t = q * min(len(W), 4) ** .5 * (1 if r['g'] == 0 else .8)
        if q > .5 and (best is None or t > best[0]): best = (t, q, r, W)
    return best

def erase(sky, js, W, m=160, w=3):
    """見つけた線を、写真の絵から消す（つぎの線を探すため）"""
    u = np.linspace(0, 1, m)[:, None]
    for j in js:
        r = sky.get(j)
        if r is None: continue
        for a, b, s in W:
            P = a + (b - a) * u - np.c_[0 * u, 0 * u, 4 * s * u * (1 - u)]; d = P - sky.V.C[j]; x, y = px(d); ok = (d[:, 2] > -.2) & (np.linalg.norm(d, axis=1) > .8)
            for i in range(m - 1):
                if ok[i] and ok[i + 1]:
                    for t in (1, 2): cv2.line(r[t], (int(x[i] + .5), int(y[i] + .5)), (int(x[i + 1] + .5), int(y[i + 1] + .5)), 0, w)
                    cv2.line(r[4], (int(x[i] + .5), int(y[i] + .5)), (int(x[i + 1] + .5), int(y[i + 1] + .5)), 0, w)

AZ, EV = np.radians(np.arange(0, 360, 1.)), np.radians(np.arange(-50, 12.1, 1.2))
def test(sky, js, P):
    """線 P（本数, 点, 3）が、写真 js の空の中で線に乗っているか → (点数, 合う写真の数, 合わない写真の数, いちばんよく見えた値)"""
    m = P.shape[1]; S = np.zeros(len(P)); W = np.zeros(len(P)); sup = np.zeros(len(P)); con = np.zeros(len(P)); big = np.zeros(len(P))
    for j in js:
        T, K = sky.look(j, P); n = K.sum(1); v = np.where(K, T, 0).sum(1) / np.maximum(n, 1); f = n / m; w = np.clip(f * 2 - .25, 0, 1); S += w * v; W += w; sup += (v > .66) & (f > .3); con += np.where(f > .22, np.clip((.55 - v) / .3, 0, 1) * np.minimum(1, f * 2.2), 0); big = np.maximum(big, np.where(f > .3, v * np.minimum(1, f * 1.6), 0))
    return S / np.maximum(W, .5) * (W > .25), sup, con, big

def drops(sky, V, N, starts, gz, nmax=9):
    """柱 N のてっぺん（starts = 線の出る点の候補）から、家の壁へ下りる線（引きこみ線）→ [(端, 端, たるみ, 確かさ, 写真の数)]"""
    x, y = N['x'], N['y']; js = np.array(V.t.query_ball_point((x, y), 26.), int)
    if not len(js): return []
    d = np.hypot(*(V.C[js, :2] - (x, y)).T); js = js[d > 1.5]; js = js[np.argsort(np.abs(np.hypot(*(V.C[js, :2] - (x, y)).T) - 8))][:9]
    if not len(js): return []
    ng = 2 * (V.scene.g.shape[0] - 1) * (V.scene.g.shape[1] - 1); nb = len(V.scene.tri) - ng; A, E = np.meshgrid(AZ, EV, indexing='ij'); D = np.stack([np.sin(A) * np.cos(E), np.cos(A) * np.cos(E), np.sin(E)], -1).reshape(-1, 3); C = []
    def hit(o, D):
        h = V.scene.sc.run((o + D * .4).astype(np.float32), D.astype(np.float32), output=1); t = h['tfar']; k = (h['primID'] >= 0) & (h['primID'] < nb) & (t > 2.) & (t < 30.); q = o + D * (np.where(k, t, 1.) + .4)[:, None]; hg = q[:, 2] - gz(q[:, 0], q[:, 1]); wall = np.abs(h['Ng'][:, 2]) / np.maximum(np.linalg.norm(h['Ng'], axis=1), 1e-9) < .3; return k & (hg > 2.6) & (hg < 13.), q, wall
    for o in starts: o = np.repeat(np.float64(o)[None], len(D), 0); k, q, wall = hit(o, D); C.append(np.c_[o[k], q[k], wall[k]])
    C = np.concatenate(C)
    if not len(C): return []
    m = 26; u = ((np.arange(m) + .5) / m)[None, :, None]; U = np.concatenate([0 * u, 0 * u, 4 * u * (1 - u)], -1); out = []
    def line(C, sg): return C[:, None, :3] + (C[:, None, 3:6] - C[:, None, :3]) * u - U * sg[:, None, None]
    L = np.linalg.norm(C[:, 3:6] - C[:, :3], axis=1); own = np.repeat(np.arange(len(C)), 3); sg = np.stack([.0 * L, .012 * L + .03, .03 * L + .05], 1).ravel(); P = line(C[own], sg)
    def value(P, wall, L): v, sup, con, big = test(sky, js, P); q = v + .08 * np.minimum(sup, 3) - .30 * con + .04 * wall - .004 * L; q[(big < .75) | (sup < 1) | ((sup < 2) & (big < .88))] = 0; return q, sup
    for _ in range(nmax):
        q, sup = value(P, C[own, 6], L[own]); k = int(q.argmax())
        if q[k] < .74: break
        c = C[own[k]]; d = c[3:6] - c[:3]; az, ev = math.atan2(d[0], d[1]), math.atan2(d[2], math.hypot(d[0], d[1])); best = (float(q[k]), c, float(sg[k]), int(sup[k]))
        for st in (.35, .15):                                                                  # 細かく合わせ直す: 向き・出る高さ・たるみ
            g = np.stack(np.meshgrid(np.arange(-3, 4) * st, np.arange(-3, 4) * st, (-.3, 0, .3), (-.12, 0, .12), indexing='ij'), -1).reshape(-1, 4); a, e = az + np.radians(g[:, 0]), ev + np.radians(g[:, 1]); o = np.repeat(best[1][None, :3], len(g), 0); o[:, 2] += g[:, 2]; D_ = np.stack([np.sin(a) * np.cos(e), np.cos(a) * np.cos(e), np.sin(e)], -1); ok, p, wall = hit(o, D_)
            if not ok.any(): break
            c_ = np.c_[o, p, wall][ok]; s_ = np.maximum(0, best[2] + g[ok, 3]); l_ = np.linalg.norm(c_[:, 3:6] - c_[:, :3], axis=1); q_, su = value(line(c_, s_), c_[:, 6], l_); i = int(q_.argmax())
            if q_[i] > best[0]: best = (float(q_[i]), c_[i], float(s_[i]), int(su[i])); d = c_[i, 3:6] - c_[i, :3]; az, ev = math.atan2(d[0], d[1]), math.atan2(d[2], math.hypot(d[0], d[1]))
        r = (best[1][:3].copy(), best[1][3:6].copy(), best[2]); out.append((*r, round(best[0], 3), best[3])); erase(sky, js, [r], w=5)
    return out

SO = np.arange(-.48, .481, .012)
def thick(sky, V, w, m=48):
    """線の太さ（直径 m）: 線を横切る向きに読んだ「空より暗いぶん」の合計は、ぼけても変わらない。線にそって平均した断面の、まん中の山 1 つの広さを測り、近い写真に重みをつけてまとめる"""
    a, b, s = w; u = ((np.arange(m) + .5) / m)[:, None]; P = a + (b - a) * u - np.c_[0 * u, 0 * u, 4 * s * u * (1 - u)]; t = np.gradient(P, axis=0); t /= np.linalg.norm(t, axis=1, keepdims=True); c = P[m // 2]; js = np.array(V.t.query_ball_point(c[:2], np.hypot(*(b - a)[:2]) / 2 + 14), int); O = []
    if not len(js): return None
    e = np.array([np.linalg.norm(P - V.C[j], axis=1).min() for j in js]); h = SO[1] - SO[0]
    for j in js[np.argsort(e)][:8]:
        I = RS.IMG.get(V.id[j], 'sd')
        if I is None: continue
        I = I[0]; d = P - V.C[j]; D = np.linalg.norm(d, axis=1); q = d / D[:, None]; n = np.cross(q, t); sn = np.linalg.norm(n, axis=1); n /= np.maximum(sn, 1e-6)[:, None]; T, K = sky.look(j, P); k = K & (D < 24) & (sn > .3) & (d[:, 2] > 0)
        if k.sum() < 8: continue
        G = (d[k][:, None] + n[k][:, None] * SO[None, :, None]) @ V.R[j]; G /= np.linalg.norm(G, axis=-1, keepdims=True); x, y = ((np.arctan2(G[..., 0], G[..., 1]) / (2 * np.pi) + .5) * I.shape[1] - .5).astype(np.float32), ((.5 - np.arcsin(np.clip(G[..., 2], -1, 1)) / np.pi) * I.shape[0] - .5).astype(np.float32); g = cv2.remap(I, x, y, cv2.INTER_LINEAR, borderMode=cv2.BORDER_WRAP).astype(np.float32).mean(-1); bg = np.percentile(g, 80, axis=1, keepdims=True); p = np.clip((bg - g) / np.maximum(bg - 28, 20), -.3, 1.2).mean(0); p = p - np.percentile(p, 20); z = len(SO) // 2; r = int(round(.13 / h)); i = z - r + int(np.argmax((p - .15 * np.abs(SO) / .13 * p.max())[z - r:z + r + 1]))
        if p[i] < .02: continue
        l = R_ = i
        while l > 0 and p[l - 1] <= p[l] + .002 and p[l - 1] > .06 * p[i] and (i - l) * h < .13: l -= 1
        while R_ < len(p) - 1 and p[R_ + 1] <= p[R_] + .002 and p[R_ + 1] > .06 * p[i] and (R_ - i) * h < .13: R_ += 1
        O.append((float(p[l:R_ + 1].sum() * h), float(k.sum() / (1 + (np.median(D[k]) / 9) ** 2))))
    if not O: return None
    v, g = np.array(O).T; i = np.argsort(v); c = np.cumsum(g[i]); return float(v[i][np.searchsorted(c, c[-1] / 2)])

def tint(V, n):
    """柱の幹の色（線形の RGB。写真の中の空の明るさで割る）→ [r, g, b] か None"""
    js = np.array(V.t.query_ball_point((n['x'], n['y']), 13.), int); O = []
    if not len(js): return None
    for j in js[np.argsort(np.abs(np.hypot(*(V.C[js, :2] - (n['x'], n['y'])).T) - 6))][:5]:
        a = RS.crop(V, j, n['x'], n['y'], n['z'], (-.6, .6), (n['h'] - .4, 1.6), (48, 120))
        if a is None: continue
        L = (a[..., ::-1].astype(np.float32) / 255) ** 2.2; q = max(1, int(n['w'] * .30 / 1.2 * 48)); c = np.median(L[:, 24 - q:24 + q], 1); O.append(np.median(c, 0))
    return [round(float(v), 3) for v in np.median(O, 0)] if O else None

def wires(X, Y, dbg=None):
    """升の電線ぜんぶ → [{k: 種類（s 柱から柱, d 引きこみ）, a, b, s, q, …}]"""
    import votes, charts as CH, ghosts as GH
    N = nodes(X, Y); box = lambda n: X <= n['x'] + E0 < X + 250 and Y <= n['y'] + N0 < Y + 250
    if not N: return [], []
    V = votes.Votes(X, Y, GH._tab(CH.load_cells(X, Y, fen=False), set()), m=60, n=60)
    if not V.on: return N, []
    fixed(V, X, Y); sky = Sky(V); gz = RS.ground(X, Y, 80)
    Q = []; O = []; xy = np.array([[n['x'], n['y']] for n in N])
    for i in range(len(N)):
        for j in range(i + 1, len(N)):
            L = float(np.hypot(*(xy[i] - xy[j])))
            if 6 < L < 58 and (box(N[i]) or box(N[j])): Q.append((L, i, j))
    pr = [n['p'][0] + n['p'][1] + n['p'][2] for n in N]; near = [np.argsort(np.hypot(*(xy - p).T))[1:13] for p in xy]; tp = np.array([n['top'] for n in N]); G = []
    for L, i, j in sorted(Q):
        A, B = N[i], N[j]; t = (xy[j] - xy[i]) / L; az = math.atan2(*t); n = np.array([-t[1], t[0]]); s = (xy - xy[i]) @ t; w = np.abs((xy - xy[i]) @ n)
        if j not in near[i] and i not in near[j] or ((w < .9) & (s > 2) & (s < L - 2) & (np.array(pr) > .75) & (np.abs(tp - (A['top'] + (B['top'] - A['top']) * s / L)) < 1.6)).any(): continue
        g = [(ea, eb, dz) for ea in (-1.3, -.65, 0, .65, 1.3) for eb in (-1.3, -.65, 0, .65, 1.3) for dz in (-.2, -.9)]; pa = np.array([[*(xy[i] + n * ea), A['top'] + dz] for ea, eb, dz in g]); pb = np.array([[*(xy[j] + n * eb), B['top'] + dz] for ea, eb, dz in g]); pm = (pa + pb) / 2 - [0, 0, .02 * L]
        if (V.scene.blocked(pa, pm, eps=.5) | V.scene.blocked(pb, pm, eps=.5)).all(): continue        # 建物を突きぬける
        tall = lambda n: n['h'] > 7.6; lv = []                                                 # 段: 高い柱どうしは、てっぺん（電気）と 6 m あたり（電話）の 2 段。高い柱と低い柱は、低い柱のてっぺんの高さ
        if tall(A) and tall(B): lv = [(A['top'], B['top'], 2.1, .15, 0), (A['z'] + 6.2, B['z'] + 6.2, 1.3, 1.2, 1)]
        elif tall(A) or tall(B): q = min(A['h'], B['h']) - .1; lv = [(A['top'] if not tall(A) else min(A['top'], A['z'] + q), B['top'] if not tall(B) else min(B['top'], B['z'] + q), 1.1, .9, 1)]
        else: lv = [(A['top'], B['top'], 1.0, .15, 1)]
        for za, zb, dn, up, sort in lv:
            H, C = span(sky, V, A, B, za, zb)
            if not H: continue
            r = pick(solve(sky, V, np.array([*xy[i], za]), np.array([*xy[j], zb]), H, C, (min(za + up, A['top'] + .15), min(zb + up, B['top'] + .15)), (za - dn, zb - dn)))
            if r is not None and (max(w[0][2] for w, v, c in r[3]) < za - dn - .3 or max(w[1][2] for w, v, c in r[3]) < zb - dn - .3 or max(w[0][2] for w, v, c in r[3]) > A['top'] + .5 or max(w[1][2] for w, v, c in r[3]) > B['top'] + .5): r = None
            if dbg: print('%4.1f m %s-%s 段 %d' % (L, i, j, sort), None if r is None else ('%.2f' % r[1], len(r[3]), [(w[3], w[4], round(v, 2), c) for w, v, c in r[3]], 'e', np.round(r[2]['e'], 1), 'dz', [(round(float(w[0][2]) - A['top'], 1), round(float(w[1][2]) - B['top'], 1)) for w, v, c in r[3]]))
            if r is not None: G.append((r[0] * (pr[i] * pr[j]) ** .5 - .004 * L, i, j, az, r, [c[1] for c in C], sort))
    for _, i, j, az, r, js, sort in sorted(G, key=lambda g: -g[0]):
        A, B = N[i], N[j]
        if any(abs(RS.wrap(az - d)) < .14 for d, q in A['way'] if q == sort) or any(abs(RS.wrap(az + math.pi - d)) < .14 for d, q in B['way'] if q == sort): continue
        A['way'].append((az, sort)); B['way'].append((float(RS.wrap(az + math.pi)), sort)); A['dir'].append(az); B['dir'].append(float(RS.wrap(az + math.pi))); W = [(w[0], w[1], w[2]) for w, v, c in r[3]]; O += [dict(k='s', a=i, b=j, p=w, q=round(r[1], 2), lv=sort) for w in W]; erase(sky, js, W)
    for i, n in enumerate(N):
        if not box(n): continue
        S = [np.array([n['x'], n['y'], n['top'] + d]) for d in (0, -.45, -.9, -1.5)]
        for o in O:
            if o['k'] == 's' and i in (o['a'], o['b']):
                e = o['p'][0 if o['a'] == i else 1]
                if min(np.linalg.norm(e - v) for v in S) > .3 and len(S) < 8: S.append(e)
        for a, b, s, q, c in drops(sky, V, n, S, gz): O.append(dict(k='d', a=i, b=-1, p=(a, b, s), q=q, c=c))
    for o in O: o['d'] = thick(sky, V, o['p'])
    for i, n in enumerate(N): n['col'] = tint(V, n) if box(n) else None
    return N, O

def run(a):
    """升の柱と電線を $OUT/net/wire/X_Y.json に書く: {n: [柱: x, y, z, h, k（b コンクリート w 木 m 金属）, w, 色, 線の向き（度）], w: [[種類, 柱の番号 a, b, 直径 mm, たしかさ, 端 A, 端 B, たるみ], …]}（柱の番号は n の順。升の外の柱も n に入れ、in = 0 とする）"""
    X, Y = a; f = f'{OUT}/net/wire/{X}_{Y}.json'; os.makedirs(os.path.dirname(f), exist_ok=True)
    if os.path.exists(f) or not os.path.exists(f'{OUT}/net/mat/{X}_{Y}.json'): return
    t = time.time(); N, O = wires(X, Y); use = sorted({i for i, n in enumerate(N) if X <= n['x'] + E0 < X + 250 and Y <= n['y'] + N0 < Y + 250} | {i for o in O for i in (o['a'], o['b']) if i >= 0}); at = {i: q for q, i in enumerate(use)}; J = dict(n=[], w=[])
    for i in use: n = N[i]; J['n'].append(dict(x=n['x'], y=n['y'], z=n['z'], h=round(n['h'], 2), p=n['p'], w=n['w'], q=n['q'], las=n['las'], col=n.get('col'), dir=[round(math.degrees(d)) % 360 for d in n['dir']], **{'in': int(X <= n['x'] + E0 < X + 250 and Y <= n['y'] + N0 < Y + 250)}))
    for o in O:
        A, B, s = o['p']; J['w'].append([o['k'], at[o['a']], at.get(o['b'], -1), None if o['d'] is None else round(o['d'] * 1000, 1), o['q'], [round(float(v), 3) for v in A], [round(float(v), 3) for v in B], round(float(s), 3)])
    json.dump(J, open(f + '~', 'w')); os.replace(f + '~', f); print(X, Y, '柱', sum(n['in'] for n in J['n']), '線', sum(w[0] == 's' for w in J['w']), '引きこみ', sum(w[0] == 'd' for w in J['w']), round(time.time() - t), 's', flush=True)

if __name__ == '__main__':
    from multiprocessing import Pool
    n = int(sys.argv[1]); L = [tuple(map(int, a.split(','))) for a in sys.argv[2:]]
    if n == 1: [run(a) for a in L]
    else:
        with Pool(n, maxtasksperchild=6) as p:
            for _ in p.imap_unordered(run, L): pass
    print('ALLDONE')
