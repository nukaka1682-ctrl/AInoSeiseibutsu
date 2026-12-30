"""太く短い車止め（石や鋳鉄の円柱。太さ 14〜32 cm、高さ 45〜80 cm）を、360° 写真から見つける。
細い杭（posts.py）は「1 本の縦すじ」としてさがせるが、太い物は、日なたと日かげの面があって、まわりより暗いとも明るいともかぎらない。
そこで「決まった幅だけ離れた、左右 2 本の縦のふちが、足元から 45 cm まで続き、その上にはない」所を、たくさんの写真で地面の格子に投票し、
候補を balises.py の見分けにかけて選ぶ。
  python3 bornes.py <並列> X,Y …   → $OUT/borne/X_Y.json = [[x, y, z（原点から）, 点数, 太さ, 写真の数, 種類, 車止めらしさ, 柵の足らしさ, 頭の白さ], …]（どれを置くかは balises.py が決める）"""
import sys, os
for k in ('OMP_NUM_THREADS', 'OPENBLAS_NUM_THREADS', 'NUMBA_NUM_THREADS'): os.environ.setdefault(k, '1')
import json, time, math, numpy as np, cv2
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import *
import facades as F, votes, posts as PT, panolib as PL
from numba import njit
cv2.setNumThreads(1); ST, MG, R1 = .08, 3., 10.5; AZ, NE, EL0, DE = PT.AZ, PT.NE, PT.EL0, PT.DE
LOW = np.arange(.08, .47, .06); UP = np.array([.84, .96, 1.1, 1.25]); WM = np.array([.15, .21, .28]); LG = np.log(np.arange(256, dtype=np.float32) + 12)

@njit(cache=True, fastmath=True)
def _edge(L, P, out):
    H, W = L.shape; n = W - 2 * P; C = np.empty(W + 1)
    for y in range(H):
        C[0] = 0.
        for x in range(W): C[x + 1] = C[x] + L[y, x]
        for k in range(2):
            m = 3 if k == 0 else 7
            for x in range(n): p = x + P; out[k, y, x] = ((C[p + 1 + m] - C[p + 1]) - (C[p] - C[p - m])) / m

def edge(img, lo, la):
    """方位 × 仰角の図にして、横の明るさの差（右 − 左）を 2 つの細かさで"""
    H, W = img.shape[:2]; a = cv2.remap(img, (lo * W - .5).astype(np.float32), (la * H - .5).astype(np.float32), cv2.INTER_LINEAR, borderMode=cv2.BORDER_WRAP); L = cv2.blur(LG[a], (1, 5)); P = 24; out = np.zeros((2, NE, AZ), np.float32); _edge(np.concatenate([L[:, -P:], L, L[:, :P]], 1), P, out); return out

@njit(cache=True, fastmath=True)
def vote(B, Z, ok, x0, y0, cx, cy, cz, E, SG, low, up, wm, i0, j0):
    h_, w_ = B.shape[1], B.shape[2]; NE_, AZ_ = E.shape[1], E.shape[2]; nl, nu = len(low), len(up); vl, vu = np.empty(nl, np.int64), np.empty(nu, np.int64)
    for i in range(i0, i0 + h_):
        for j in range(j0, j0 + w_):
            if ok[i, j] == 0: continue
            dx, dy = x0 + j * .08 - cx, y0 + i * .08 - cy; D = math.sqrt(dx * dx + dy * dy)
            if D < 1.7 or D > 10.5: continue
            t = math.atan2(dx, dy); u = (t / (2 * math.pi) * AZ_ + AZ_) % AZ_; z = Z[i, j]; hid = 0; k = 1 if D < 3.6 else 0; pm = AZ_ / (2 * math.pi) / D
            for h in (.15, .35, .5):
                v = int((14. - math.degrees(math.atan((z + h - cz) / D))) / .125)
                if v < 0 or v >= NE_: hid = 9; break
                s = SG[v, int(u) % AZ_]
                if s >= 11 and s != 255: hid += 1
                if s == 255: hid = 9
            if hid >= 2: continue
            m = 0; mu = 0
            for h in low:
                v = int((14. - math.degrees(math.atan((z + h - cz) / D))) / .125)
                if 0 <= v < NE_: vl[m] = v; m += 1
            for h in up:
                v = int((14. - math.degrees(math.atan((z + h - cz) / D))) / .125)
                if 0 <= v < NE_: vu[mu] = v; mu += 1
            g = 1.25 - D / 12.
            if m >= 5:
                for q in range(len(wm)):
                    a = .5 * wm[q] * pm; best = 0.
                    for o in range(-2, 3):
                        c = u + o * .03 * pm; l, r = int(c - a + AZ_) % AZ_, int(c + a + AZ_) % AZ_; sl = 0.; sr = 0.; al = 0.; ar = 0.
                        for e in range(m): p, w = E[k, vl[e], l], E[k, vl[e], r]; sl += p; sr += w; al += abs(p); ar += abs(w)
                        x = min(abs(sl), abs(sr)) / m; y = max(abs(sl), abs(sr)) / m
                        if x < .035: continue
                        x = (x - .03) / .12 * (.4 + .6 * min(abs(sl) / (al + 1e-6), abs(sr) / (ar + 1e-6))); x = min(x, 1.) + .15 * min(y / .3, 1.); f = 0.
                        for e in range(mu): f += min(1., min(abs(E[k, vu[e], l]), abs(E[k, vu[e], r])) / .10)
                        if mu: x *= max(0., 1. - 1.2 * f / mu)
                        if x > best: best = x
                    B[q, i - i0, j - j0] = min(best, 1.)
            B[3, i - i0, j - j0] = g

def cell(X, Y):
    import facades_run as FR, pack as PK
    B = FR.charts_of(X, Y)[0]; V = votes.Votes(X, Y, B, m=11, n=4)
    if not V.on: return []
    n = int((250 + 2 * MG) / ST) + 1; x0, y0 = X - E0 - MG, Y - N0 - MG; g = F.fill_nan(ras_window('top', X - MG, Y - MG, X + 250 + MG, Y + 250 + MG)).astype(np.float32); gx = ((np.arange(n) * ST) / .5 - .5).astype(np.float32); gy = ((250 + 2 * MG - np.arange(n) * ST) / .5 - .5).astype(np.float32); Z = cv2.remap(g, np.broadcast_to(gx, (n, n)).copy(), np.broadcast_to(gy[:, None], (n, n)).copy(), cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE) - H0
    fm = PK.foot_mask(X - MG, Y - MG, X + 250 + MG, Y + 250 + MG, .25, B)[::-1]; dw = cv2.distanceTransform((fm == 0).astype(np.uint8), cv2.DIST_L2, 5) * .25; ok = (cv2.resize(dw, (n, n), interpolation=cv2.INTER_LINEAR) > .3).astype(np.uint8); A = np.zeros((5, n, n), np.float32); DK = np.ones((3, 3), np.uint8); keep = {}
    for j in range(len(V.C)):
        c = V.C[j]
        if not (x0 - 9 < c[0] < x0 + 265 and y0 - 9 < c[1] < y0 + 265): continue
        I = PT.load(V, j)
        if I is None: continue
        lo, la = PT.rays(V.R[j]); E = edge(I, lo, la); s = V.seg(j); SG = s[np.clip((la * PL.SEG_W / 2).astype(int), 0, PL.SEG_W // 2 - 1), (lo * PL.SEG_W).astype(int) % PL.SEG_W]; r_ = int(R1 / ST) + 1; ic, jc = int((c[1] - y0) / ST), int((c[0] - x0) / ST); i0, i1, j0, j1 = max(0, ic - r_), min(n, ic + r_ + 1), max(0, jc - r_), min(n, jc + r_ + 1)
        if i1 - i0 < 6 or j1 - j0 < 6: continue
        b = np.zeros((4, i1 - i0, j1 - j0), np.float32); vote(b, Z, ok, x0, y0, c[0], c[1], c[2], E, SG, LOW, UP, WM, i0, j0); g_ = b[3]; sl = np.s_[i0:i1, j0:j1]; A[3][sl] += g_
        for q in range(3): A[q][sl] += cv2.dilate(b[q], DK) * g_
        A[4][sl] += (b[:3].max(0) > .3); keep[j] = (i0, j0, np.stack([np.minimum(cv2.dilate(b[q], DK) * 250, 250).astype(np.uint8) for q in range(3)]), g_ > 0)
    W = cv2.GaussianBlur(A[3], (0, 0), 1.2); S = np.stack([cv2.GaussianBlur(A[q], (0, 0), 1.) for q in range(3)]); S = S / (W + .45); q = S.argmax(0); S = S.max(0); M = cv2.dilate(S, np.ones((5, 5), np.uint8)); ys, xs = np.nonzero((S >= M) & (S > .22) & (A[4] >= 1))
    L = [dict(x=float(x0 + x * ST), y=float(y0 + y * ST), z=float(Z[y, x]), s=float(S[y, x]), w=int(q[y, x])) for y, x in zip(ys, xs)]; return [[round(e['x'], 2), round(e['y'], 2), round(e['z'], 2), e['s'], float(WM[e['w']]), e['n']] for e in peel(L, V, keep, x0, y0) if X <= e['x'] + E0 < X + 250 and Y <= e['y'] + N0 < Y + 250]

def peel(L, V, keep, x0, y0, lo=.30):
    """確かな物から順に採り、その物で説明できる「ふち」を、ほかの候補の証拠から除く（同じ物を、少しずれた所にもう 1 つ数えないため）"""
    from scipy.spatial import cKDTree
    if not L: return []
    m = len(L); xy = np.float64([(q['x'], q['y']) for q in L]); wi = np.array([q['w'] for q in L]); js = sorted(keep); O = [[] for _ in L]; T = cKDTree(xy); zc = {j: float(V.C[j][2]) for j in js}
    for j in js:
        i0, j0, b, g = keep[j]; c = V.C[j]; k = np.array(T.query_ball_point(c[:2], 10.4), int)
        if not len(k): continue
        y, x = np.round((xy[k, 1] - y0) / ST).astype(int) - i0, np.round((xy[k, 0] - x0) / ST).astype(int) - j0; o = (y >= 0) & (y < b.shape[1]) & (x >= 0) & (x < b.shape[2]); k, y, x = k[o], y[o], x[o]; o = g[y, x]; k, y, x = k[o], y[o], x[o]; d = np.hypot(*(xy[k] - c[:2]).T); t = np.arctan2(xy[k, 0] - c[0], xy[k, 1] - c[1]); v = b[wi[k], y, x] / 250
        for a, d_, t_, v_ in zip(k.tolist(), d.tolist(), t.tolist(), v.tolist()): O[a].append([j, d_, t_, v_, 1.25 - d_ / 12, 1])
    def sc(k):
        o = [q for q in O[k] if q[5]]; p = [q for q in o if q[3] > .3]
        return (sum(q[3] * q[4] for q in o) / (sum(q[4] for q in o) + .45), len(p)) if p else (0, 0)
    S = np.array([sc(k)[0] for k in range(m)]); alive = np.ones(m, bool); out = []
    while True:
        k = int(np.where(alive, S, -1).argmax())
        if not alive[k] or S[k] < lo: break
        alive[k] = False; q = dict(L[k], s=round(float(S[k]), 3), n=sc(k)[1]); out.append(q); mine = {o[0]: o for o in O[k] if o[5] and o[3] > .25}; hw = WM[wi[k]] / 2
        for e in T.query_ball_point(xy[k], 12.):
            if not alive[e]: continue
            if np.hypot(*(xy[e] - xy[k])) < .55: alive[e] = False; continue
            ch = False
            for o in O[e]:
                p = mine.get(o[0])
                if p is None or not o[5]: continue
                if abs((o[2] - p[2] + math.pi) % (2 * math.pi) - math.pi) < (hw + .05) / p[1] + (WM[wi[e]] / 2) / o[1]:
                    h = zc[o[0]] - q['z']; a = [math.atan((z - h) / o[1]) for z in (.08, .5)]; b = [math.atan((z - h) / p[1]) for z in (0., .85)]
                    if min(a[1], b[1]) - max(a[0], b[0]) > .3 * (a[1] - a[0]): o[5], o[3] = (0, o[3]) if p[1] < o[1] else (1, 0.); ch = True     # 奥の物は「かくれている」、手前の物は「写っていない」
            if ch: S[e] = sc(e)[0]
    return out

def judge(X, Y, Q, th=.12):
    """候補を写真の切りぬきで見分ける: まず 1 枚・まん中だけの窓でざっと落とし、残りを 3 枚・3 つの窓で見る（balises.py の網）"""
    import balises as BL
    N = dict(np.load(BL.NET)); L = [dict(x=q[0], y=q[1], z=q[2], h=.6, t=.4) for q in Q]; ib = [BL.KS.index(k) for k in 'bwtjc']; ix = BL.KS.index('x')
    if not L: return []
    _, K = BL.crops(X, Y, 1, L, win=(BL.WIN[2],))
    if not K: return []
    f = BL.feats([q[2][0] for q in K]); z = (f - N['q_m']) * N['q_s'] @ N['q_W'] + N['q_b']; z = np.exp(z - z.max(1, keepdims=True)); z /= z.sum(1, keepdims=True); I = sorted(K[a][0] for a in np.flatnonzero(z[:, ib + [ix]].sum(1) > th))
    if not I: return []
    _, a, d, f = BL.table(X, Y, 3, [L[i] for i in I]); p, m = BL.pool(N, len(I), a, d, f); hd = BL.head(f, a, d, len(I)); o = []
    for k, i in enumerate(I):
        if not m[k]: continue
        pb, px = float(p[k, ib].sum()), float(p[k, ix]); q = Q[i]
        if pb >= .25 or px >= .4: o.append([*q[:6], BL.KS[ib[int(p[k, ib].argmax())]] if pb >= px else 'x', round(pb, 2), round(px, 2), round(float(hd[k]), 2)])
    return o

def cands(X, Y):
    """太いふちの組（この段）と、細いすじ（posts.py）の候補をまとめる → [x, y, z, 点数, 太さ, 写真の数]"""
    from scipy.spatial import cKDTree
    A = [q for q in cell(X, Y) if q[3] >= .32]; p = f'{OUT}/post/{X}_{Y}.json'; B = [[q['x'], q['y'], q['z'], q['s'], .08, q['n']] for q in (json.load(open(p)) if os.path.exists(p) else []) if q['s'] >= .42 and .5 <= q['h'] <= 1.5]
    if A and B: d, i = cKDTree([b[:2] for b in B]).query([a[:2] for a in A]); A = [a for a, e, k in zip(A, d, i) if e > .22 or a[3] > B[k][3] + .1]; d, _ = cKDTree([a[:2] for a in A] or [(1e9, 1e9)]).query([b[:2] for b in B]); B = [b for b, e in zip(B, d) if e > .22]
    A += B
    if A: import civil; k = civil.rim([q[0] + E0 for q in A], [q[1] + N0 for q in A]); A = [q for q, u in zip(A, k) if not u]                                     # 橋の手すりの子柱
    return A

def run(a):
    X, Y = a; p = f'{OUT}/borne/{X}_{Y}.json'
    if os.path.exists(p): return a, 0
    t = time.time()
    try: Q = cands(X, Y); t1 = time.time(); o = judge(X, Y, Q)
    except Exception as e: import traceback; traceback.print_exc(); return a, repr(e)
    os.makedirs(OUT + '/borne', exist_ok=True); json.dump(o, open(p + '.tmp', 'w'), separators=(',', ':')); os.replace(p + '.tmp', p); return a, len(Q), '->', len(o), 'sure', sum(q[7] > .5 for q in o), round(t1 - t, 1), round(time.time() - t, 1)

if __name__ == '__main__':
    from multiprocessing import Pool
    J = [tuple(map(int, a.split(','))) for a in sys.argv[2:]]
    with Pool(int(sys.argv[1])) as p:
        for r in p.imap_unordered(run, J): print(*r, flush=True)
