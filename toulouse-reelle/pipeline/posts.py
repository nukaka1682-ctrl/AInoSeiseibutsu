"""写真から車止め（高さ 1 m ほどの細い杭）を見つける。
何枚もの写真で「足元から 0.9 m まで、両わきより暗い（明るい）細い縦すじがあり、その上にはない」所を、地面の 8 cm の格子に投票する。
使い方: python3 posts.py <並列> <X,Y> …   出力 $OUT/post/X_Y.json : [{x, y, z, s 点数, n 写真の数, h 高さ, pol 1 暗い -1 明るい, rgb 色}]（x, y, z は原点から）"""
import sys, os
for k in ('OMP_NUM_THREADS', 'OPENBLAS_NUM_THREADS', 'NUMBA_NUM_THREADS'): os.environ.setdefault(k, '1')
import json, time, math, numpy as np, cv2, shapely
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import *
import facades as F, panolib as PL, votes
from numba import njit
from scipy.spatial import cKDTree
cv2.setNumThreads(1); LG = np.log(np.arange(256, dtype=np.float32) + 10); DK = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (5, 5))
ST, MG, R0, R1 = .08, 3., 1.7, 15.; AZ = 4320; EL0, EL1 = 14., -44.; DE = .125; NE = int((EL0 - EL1) / DE); WD = (4, 6, 9, 13, 20)
LOW = np.arange(.12, .86, .09); UP = np.array([1.32, 1.5, 1.7, 1.95])

def load(V, j, col=False):
    """IGN の写真は、もう取ってある大きい版があればそれを使う（遠くの杭まで見える）"""
    m = V.M['M'][V.M['idx'][V.id[j]]]; p = PL.ppath(m, 'hd'); big = V.kind[j] == 'X' and os.path.exists(p)
    return cv2.imread(p if big else PL.get_pano(m, 'sd') or '', (cv2.IMREAD_REDUCED_COLOR_2 if big else cv2.IMREAD_COLOR) if col else cv2.IMREAD_REDUCED_GRAYSCALE_2 if big else cv2.IMREAD_GRAYSCALE)

_D = None
def rays(R, q=8):
    """水平に直した円筒の図（方位 × 仰角）の、写真の中の向き（経度と緯度）。なめらかなので、q 画素おきに求めて補間する"""
    global _D
    if _D is None: T, E = np.meshgrid(np.radians(((np.arange(-1, AZ // q + 1) + .5) * q) * 360 / AZ), np.radians(EL0 - (np.arange(-1, NE // q + 1) + .5) * q * DE)); _D = np.stack([np.sin(T) * np.cos(E), np.cos(T) * np.cos(E), np.sin(E)], -1), T / (2 * np.pi)
    d = _D[0] @ R; t = np.arctan2(d[..., 0], d[..., 1]) / (2 * np.pi) + .5 - _D[1]; t -= np.round(t - t[t.shape[0] // 2, 0]); la = .5 - np.arcsin(np.clip(d[..., 2], -1, 1)) / np.pi      # 経度は、方位との差にして継ぎ目をなくす
    up = lambda m: cv2.resize(m.astype(np.float32), None, fx=q, fy=q, interpolation=cv2.INTER_LINEAR)[q:-q, q:-q]
    lo = up(t) + ((np.arange(AZ, dtype=np.float32) + .5) / AZ)[None]; return lo - np.floor(lo), up(la)

def ridges(img, lo, la):
    """両わきとの明るさの差を、いくつかの幅で測る（正 = 暗いすじ、負 = 明るいすじ）"""
    H, W = img.shape[:2]; a = cv2.remap(img, (lo * W - .5).astype(np.float32), (la * H - .5).astype(np.float32), cv2.INTER_LINEAR, borderMode=cv2.BORDER_WRAP); g = a if a.ndim == 2 else cv2.cvtColor(a, cv2.COLOR_BGR2GRAY); L = LG[g]; L = cv2.blur(L, (1, 5)); P = 80; L = np.concatenate([L[:, -P:], L, L[:, :P]], 1); out = np.zeros((len(WD), NE, AZ), np.float32)
    for k, w in enumerate(WD):
        c = cv2.blur(L, (max(1, w - 1) | 1, 1)); s = max(3, int(w * 1.1)) | 1; m = cv2.blur(L, (s, 1)); o = int(round(w * .75 + s / 2)); l, r, c = m[:, P - o:-P - o], m[:, P + o:m.shape[1] - P + o], c[:, P:-P]; out[k] = np.maximum(cv2.min(l, r) - c, 0) + np.minimum(cv2.max(l, r) - c, 0)
    return out, a

@njit(cache=True, fastmath=True)
def vote(B, Z, ok, x0, y0, cx, cy, cz, RG, SG, low, up, wd, i0, j0):
    h_, w_ = B.shape[1], B.shape[2]; K = RG.shape[0]; NE_, AZ_ = RG.shape[1], RG.shape[2]; nl, nu = len(low), len(up); vl, vu = np.empty(nl, np.int64), np.empty(nu, np.int64)
    for i in range(i0, i0 + h_):
        for j in range(j0, j0 + w_):
            if ok[i, j] == 0: continue
            dx, dy = x0 + j * .08 - cx, y0 + i * .08 - cy; D = math.sqrt(dx * dx + dy * dy)
            if D < 1.7 or D > 15.: continue
            t = math.atan2(dx, dy); u = int(t / (2 * math.pi) * AZ_ + AZ_) % AZ_; w = .085 / D / (2 * math.pi) * AZ_; k = 0
            while k < K - 1 and wd[k + 1] - w < w - wd[k]: k += 1
            z = Z[i, j]; hid = 0
            for h in (.3, .6, .85):
                v = int((14. - math.degrees(math.atan((z + h - cz) / D))) / .125)
                if v < 0 or v >= NE_: hid = 9; break
                s = SG[v, u]
                if s >= 11 and s != 255: hid += 1
                if s == 255: hid = 9
            if hid >= 2: continue
            m = 0; mu = 0
            for h in low:                                                                     # 高さごとの行は、1 回だけ求める
                v = int((14. - math.degrees(math.atan((z + h - cz) / D))) / .125)
                if 0 <= v < NE_: vl[m] = v; m += 1
            for h in up:
                v = int((14. - math.degrees(math.atan((z + h - cz) / D))) / .125)
                if 0 <= v < NE_: vu[mu] = v; mu += 1
            for pol in (0, 1):
                sg = 1. if pol == 0 else -1.; b = 0.
                if m >= 6:
                    for q in range(-1, 2):                                                    # 向きのわずかなずれを許す
                        uu = (u + q) % AZ_; s = 0.
                        for a in range(m): e = sg * RG[k, vl[a], uu] / .20; s += min(1.2, max(-.4, e))
                        s = (s / m - .30) / .55
                        if s <= 0: continue
                        c = 0.
                        for a in range(mu): e = sg * RG[k, vu[a], uu] / .20; c += min(1., max(0., e))
                        if mu: s *= max(0., 1. - 1.6 * c / mu)
                        if s > b: b = s
                B[pol, i - i0, j - j0] = min(b, 1.)
            B[2, i - i0, j - j0] = 1.25 - D / 16.; B[3, i - i0, j - j0] = math.cos(2 * t); B[4, i - i0, j - j0] = math.sin(2 * t)

def cell(X, Y, dbg=None):
    import facades_run as FR, pack as PK
    B = FR.charts_of(X, Y)[0]; V = votes.Votes(X, Y, B, m=16, n=4)
    if not V.on: return []
    n = int((250 + 2 * MG) / ST) + 1; x0, y0 = X - E0 - MG, Y - N0 - MG; g = F.fill_nan(ras_window('gnd', X - MG, Y - MG, X + 250 + MG, Y + 250 + MG)).astype(np.float32); gx = ((np.arange(n) * ST) / .5 - .5).astype(np.float32); gy = ((250 + 2 * MG - np.arange(n) * ST) / .5 - .5).astype(np.float32); Z = cv2.remap(g, np.broadcast_to(gx, (n, n)).copy(), np.broadcast_to(gy[:, None], (n, n)).copy(), cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE) - H0
    fm = PK.foot_mask(X - MG, Y - MG, X + 250 + MG, Y + 250 + MG, .25, B)[::-1]; dw = cv2.distanceTransform((fm == 0).astype(np.uint8), cv2.DIST_L2, 5) * .25; ok = (cv2.resize(dw, (n, n), interpolation=cv2.INTER_LINEAR) > .45).astype(np.uint8); A = np.zeros((7, n, n), np.float32); keep = {}
    for j in range(len(V.C)):
        c = V.C[j]
        if not (x0 - 13 < c[0] < x0 + 269 and y0 - 13 < c[1] < y0 + 269): continue
        I = load(V, j)
        if I is None: continue
        lo, la = rays(V.R[j]); RG, _ = ridges(I, lo, la); s = V.seg(j); SG = s[np.clip((la * PL.SEG_W / 2).astype(int), 0, PL.SEG_W // 2 - 1), (lo * PL.SEG_W).astype(int) % PL.SEG_W]; r_ = int(R1 / ST) + 1; ic, jc = int((c[1] - y0) / ST), int((c[0] - x0) / ST); i0, i1, j0, j1 = max(0, ic - r_), min(n, ic + r_ + 1), max(0, jc - r_), min(n, jc + r_ + 1)
        if i1 - i0 < 6 or j1 - j0 < 6: continue
        B_ = np.zeros((5, i1 - i0, j1 - j0), np.float32); vote(B_, Z, ok, x0, y0, c[0], c[1], c[2], RG, SG, LOW, UP, np.float64(WD), i0, j0); g_ = B_[2]; sl = np.s_[i0:i1, j0:j1]; A[2][sl] += g_
        keep[j] = (i0, j0, np.uint8(np.clip(np.stack([cv2.dilate(B_[0], DK), cv2.dilate(B_[1], DK)]) * 250, 0, 250)), g_ > 0)
        for pol in (0, 1): b = cv2.dilate(B_[pol], DK) * g_; A[pol][sl] += b; A[3 + pol * 2][sl] += b * B_[3]; A[4 + pol * 2][sl] += b * B_[4]
    out = []; W = cv2.GaussianBlur(A[2], (0, 0), 1.2)
    for pol in (0, 1):
        f, ca, sa = [cv2.GaussianBlur(A[q], (0, 0), 1.2) for q in (pol, 3 + pol * 2, 4 + pol * 2)]; S = f / (W + .55); S[(f < .5) | (np.hypot(ca, sa) > .97 * f)] = 0; M = cv2.dilate(S, np.ones((11, 11), np.uint8)); ys, xs = np.nonzero((S >= M) & (S > .22))
        for y, x in zip(ys, xs): out.append(dict(x=round(float(x0 + x * ST), 2), y=round(float(y0 + y * ST), 2), z=round(float(Z[y, x]), 2), s=round(float(S[y, x]), 3), w=round(float(W[y, x]), 2), pol=1 - 2 * pol))
    K = peel(out, V, keep, x0, y0, dbg); K = [q for q in K if X <= q['x'] + E0 < X + 250 and Y <= q['y'] + N0 < Y + 250]; tops(K, V); return K

def peel(L, V, keep, x0, y0, dbg=None):
    """確かなものから順に採り、その杭で説明できる縦すじを、ほかの候補の証拠から除く（視線の交わりでできる、にせの候補が消える）"""
    if not L: return []
    m = len(L); xy = np.float64([(q['x'], q['y']) for q in L]); js = sorted(keep); O = [[] for _ in L]
    for j in js:
        i0, j0, b, g = keep[j]; c = V.C[j]; d = np.hypot(xy[:, 0] - c[0], xy[:, 1] - c[1])
        for k in np.flatnonzero((d > R0) & (d < R1)):
            y, x = int(round((xy[k, 1] - y0) / ST)) - i0, int(round((xy[k, 0] - x0) / ST)) - j0
            if 0 <= y < b.shape[1] and 0 <= x < b.shape[2] and g[y, x]: O[k].append([j, float(d[k]), math.atan2(xy[k, 0] - c[0], xy[k, 1] - c[1]), b[0 if L[k]['pol'] > 0 else 1, y, x] / 250, 1.25 - float(d[k]) / 16, 1])
    T = cKDTree(xy); alive = np.ones(m, bool); out = []; zc = {j: float(V.C[j][2]) for j in js}
    def sc(k):
        o = [q for q in O[k] if q[5]]; g = sum(q[4] for q in o); p = [q for q in o if q[3] > .25]
        if len(p) < 2: return 0, 0
        t = np.array([q[2] for q in p]); w = np.array([q[3] * q[4] for q in p]); dv = 1 - abs((w * np.exp(2j * t)).sum()) / w.sum()
        return (sum(q[3] * q[4] for q in o) / (g + .35) if dv > .02 or len(p) > 3 else 0), len(p)
    S = np.array([sc(k)[0] for k in range(m)])
    while True:
        k = int(np.where(alive, S, -1).argmax())
        if not alive[k] or S[k] < .30: break
        alive[k] = False; q = dict(L[k], s=round(float(S[k]), 3), n=sc(k)[1]); q['ob'] = [(o[0], o[1], o[3]) for o in O[k] if o[5] and o[3] > .3]; out.append(q); mine = {o[0]: o for o in O[k] if o[3] > .2}
        for e in T.query_ball_point(xy[k], 14.):
            if not alive[e]: continue
            if np.hypot(*(xy[e] - xy[k])) < .5: alive[e] = False; continue
            ch = False
            for o in O[e]:
                p = mine.get(o[0])
                if p is None or not o[5]: continue
                if abs((o[2] - p[2] + math.pi) % (2 * math.pi) - math.pi) < .20 / o[1] + .06 / p[1] + .004:
                    h = zc[o[0]] - q['z']; a = [math.atan((z - h) / o[1]) for z in (.12, .9)]; b = [math.atan((z - h) / p[1]) for z in (0., 1.05)]
                    if min(a[1], b[1]) - max(a[0], b[0]) > .3 * (a[1] - a[0]): o[5] = 0; ch = True
            if ch: S[e] = sc(e)[0]
    return out

def tops(K, V):
    """高さと色: 近い写真 3 枚で、縦すじの続く上の端を測る"""
    by = {}; hh = np.arange(.25, 1.7, .05)
    for q in K:
        if q['s'] < .5: q.pop('ob'); q['T'] = []; q['c'] = []; continue
        for j, d, b in sorted(q['ob'], key=lambda o: o[1] - 3 * o[2])[:4]: by.setdefault(j, []).append((q, d))
        q.pop('ob'); q['T'] = []; q['c'] = []
    for j, L in by.items():
        I = load(V, j, True)
        if I is None: continue
        RG, a = ridges(I, *rays(V.R[j])); c = V.C[j]
        for q, d in L:
            best = None
            for da in np.arange(-.16, .161, .04):
                u0 = int((math.atan2(q['x'] - c[0], q['y'] - c[1]) + da / d) / (2 * np.pi) * AZ + AZ) % AZ; w = .085 / d / (2 * np.pi) * AZ; k = int(np.argmin([abs(w - v) for v in WD])); v = np.clip(((EL0 - np.degrees(np.arctan((q['z'] + hh - c[2]) / d))) / DE).astype(int), 0, NE - 1); r = q['pol'] * RG[k, v, u0] / .2
                if best is None or r[:11].mean() > best[0]: best = (r[:11].mean(), r, v, u0)
            S = np.cumsum(np.clip(best[1], -.5, 1) - .35); q['T'].append(float(hh[S.argmax()])); q['c'].append((np.median(a[best[2][2:10], best[3]].astype(float), 0) + 4) / (np.median(a[np.minimum(best[2][:3] + 4, NE - 1)][:, [(best[3] + e) % AZ for e in (-45, -33, 33, 45)]].reshape(-1, 3).astype(float), 0) + 4))
    for q in K: T, c = q.pop('T'), q.pop('c'); q['h'] = round(float(np.median(T)), 2) if T else .95; q['rgb'] = np.round(np.median(c, 0)[::-1], 2).tolist() if c else [.5, .5, .5]

def load_all(X, Y):
    """まわりの升もふくめた、見つけた杭の一覧"""
    R = []
    for i in (-250, 0, 250):
        for k in (-250, 0, 250):
            p = f'{OUT}/post/{X + i}_{Y + k}.json'
            if os.path.exists(p): R += [q for q in json.load(open(p)) if X - 12 < q['x'] + E0 < X + 262 and Y - 12 < q['y'] + N0 < Y + 262]
    return R

def clear(A, X, Y, r=.45):
    """点 A（L93）が、塀・柵・歩道の端の柵の線から r m より離れているか"""
    import pickle, barriers as BA; from shapely import points, STRtree; from shapely.geometry import LineString; L = []
    for u in (-250, 0, 250):
        for v in (-250, 0, 250):
            f = f'{OUT}/fen/{X + u}_{Y + v}.pkl'
            if os.path.exists(f): L += [LineString(np.float64([q[:2] for q in d['P']])) for d in pickle.load(open(f, 'rb'))['L'] if len(d['P']) > 1]
    L += [LineString(np.float64([q[:2], q[2:4]]) + (E0, N0)) for q in BA.load_all(X, Y)]
    if not L or not len(A): return np.ones(len(A), bool)
    b = [g.bounds for g in L]; L = [g if b_[0] > 1e5 else LineString(np.float64(g.coords) + (E0, N0)) for g, b_ in zip(L, b)]; i, d = STRtree(L).query_nearest(points(A), return_distance=True, all_matches=False); o = np.zeros(len(A)); o[i[0]] = d; return o > r

def pick(X, Y, cls=None, near=(), cars=(), lid=()):
    """候補から車止めを選ぶ。1 本だけの物は証拠が強い時だけ、並んでいる物は弱めでもよい。
    cls: 0.25 m の地面の種類（1 車道）。near: ほかの柱・木など [(x, y, 半径)]。cars: 車 [(x, y, 角度°, 長さ, 幅)]。lid: 点群で見つけた低い杭 [(x, y, 高さ)]（すべて L93）"""
    L = [q for q in load_all(X, Y) if .55 <= q['h'] <= 1.5 or q['s'] < .5]; o = []
    if not L: return []
    A = np.float64([(q['x'] + E0, q['y'] + N0) for q in L]); S = np.array([q['s'] - (.12 if q['pol'] < 0 else 0) for q in L]); H = np.array([q['h'] for q in L]); ok = np.ones(len(L), bool)
    if len(near): N = np.float64([n[:2] for n in near]); d, i = cKDTree(N).query(A); ok &= d > np.float64([n[2] for n in near])[i]
    for x, y, a, l, w in cars: a = math.radians(a); d = A - (x, y); u, v = d @ (math.cos(a), math.sin(a)), d @ (-math.sin(a), math.cos(a)); ok &= ~((abs(u) < l / 2 + .1) & (abs(v) < w / 2 + .1))
    if len(lid):
        t = np.float64(lid); d, i = cKDTree(t[:, :2]).query(A); k = d < .38; S[k] += .22
        for a, b in zip(np.flatnonzero(k), i[k]): A[a] = t[b, :2]
    road = np.zeros(len(L), bool)
    if cls is not None: n = cls.shape[0]; r = 250 / n; i, j = ((Y + 250 - A[:, 1]) / r).astype(int), ((A[:, 0] - X) / r).astype(int); k = (i >= 0) & (j >= 0) & (i < n) & (j < n); D = cv2.distanceTransform((cls == 1).astype(np.uint8), cv2.DIST_L2, 5) * r; road[k] = D[i[k], j[k]] > .6
    S = S - .20 * road; T = cKDTree(A); C = np.zeros(len(L)); g = ok & (S > .5)
    for a in np.flatnonzero(ok):                                                              # 並び: 同じ間かくで向かい側にもあるか
        b = [k for k in T.query_ball_point(A[a], 3.6) if k != a and g[k] and np.hypot(*(A[k] - A[a])) > .75]
        if not b: continue
        C[a] = .10; V = A[b] - A[a]
        for p in range(len(b)):
            for q in range(p + 1, len(b)):
                if np.hypot(*(V[p] + V[q])) < .22 * max(np.hypot(*V[p]), np.hypot(*V[q])): C[a] = .22
        for p, v in zip(b, V):
            e, k = T.query(A[p] + v)
            if g[k] and e < .2 * np.hypot(*v): C[a] = .22
    lo = ok & (S + C > .70) & (S + C <= .78) & (H < 1.12); lo[lo] = clear(A[lo], X, Y)             # 点数がやや低い物は、柵や塀の一部でない時だけ
    F = np.flatnonzero(ok & ((S + C > .78) | lo)); K = []
    for a in F[np.argsort(-(S + C)[F])]:
        if all(np.hypot(*(A[a] - A[b])) > .55 for b in K): K.append(a)
    for a in K:
        if X <= A[a, 0] < X + 250 and Y <= A[a, 1] < Y + 250:
            b = [k for k in T.query_ball_point(A[a], 9.) if k in K]; h = float(np.median([H[k] for k in b])); o.append((float(A[a, 0]), float(A[a, 1]), round(float(np.clip(h, .6, 1.2)), 2), round(float(np.median([np.mean(L[k]['rgb']) for k in b])), 2)))
    return o

def run(a):
    X, Y = a; p = f'{OUT}/post/{X}_{Y}.json'
    if os.path.exists(p): return a, 0
    t = time.time()
    try: o = cell(X, Y)
    except Exception as e: import traceback; traceback.print_exc(); return a, repr(e)
    os.makedirs(OUT + '/post', exist_ok=True); json.dump(o, open(p + '.tmp', 'w'), separators=(',', ':')); os.replace(p + '.tmp', p); return a, len(o), round(time.time() - t, 1)

if __name__ == '__main__':
    from multiprocessing import Pool
    J = [tuple(map(int, a.split(','))) for a in sys.argv[2:]]
    with Pool(int(sys.argv[1])) as p:
        for r in p.imap_unordered(run, J): print(*r, flush=True)
