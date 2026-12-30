"""アルザス・ロレーヌ通りの路面。市でいちばんにぎやかな通りの、灰色の石だたみに斜めに入る赤みの帯石、車道の小さな敷石、明るい縁の帯、自転車のオレンジの印を、写真を真上から見た形に直して測る。
使い方: python3 alsace.py <並列>   出力 $OUT/alsace.json : {strip: [[x1, y1, x2, y2]…], mark: [[x, y, 向き]…], band: [[y, x]…の区間]}（原点からの m）
paint(絵, x0, y1, 1 画素の m) … 地面の絵に描き込む / mat(…) … 舗装の種類の地図を直す"""
import sys, os
for k in ('OMP_NUM_THREADS', 'OPENBLAS_NUM_THREADS'): os.environ.setdefault(k, '1')
import json, math, numpy as np, cv2, warnings
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import *
cv2.setNumThreads(1); r = .025; n = 480; hw = n * r / 2; Y0, Y1, ANG = 176., 990., 10.
D = np.float64(json.load(open(os.path.dirname(os.path.abspath(__file__)) + '/twinmast.json')))[:, :2]; xm = lambda y: np.interp(y, D[:, 1], D[:, 0]); PATH = OUT + '/alsace.json'

def _ker(t, l, w=.13):
    k = int(l / r) // 2 * 2 + 13; g = (np.arange(k) - k // 2) * r; x, y = np.meshgrid(g, -g); c, s = math.cos(math.radians(t)), math.sin(math.radians(t)); u, v = x * c + y * s, -x * s + y * c; p = (np.abs(u) < l / 2) * (np.abs(v) < w / 2); m = (np.abs(u) < l / 2) * (np.abs(v) > w / 2 + .05) * (np.abs(v) < w / 2 + .22); return (p / p.sum() - m / m.sum()).astype(np.float32)

def _photo(i):
    """1 枚の写真 → 帯石 [x1, y1, x2, y2, 点数]、オレンジの印 [x, y, 面積]、明るい縁の帯 [y, x, 強さ]"""
    import facades as F, panolib as PL
    P = F.poses(); c = P['C'][i]; t = (np.arange(n) + .5) * r - hw; X, Y = np.meshgrid(c[0] + t, c[1] - t); g = cv2.GaussianBlur(F.fill_nan(ras_window('gnd', X.min() + E0 - 1, Y.min() + N0 - 1, X.max() + E0 + 1, Y.max() + N0 + 1)).astype(np.float32), (0, 0), 1.5); x0 = math.floor((X.min() + E0 - 1) / .5) * .5; y1 = math.ceil((Y.max() + N0 + 1) / .5) * .5
    Z = cv2.remap(g, ((X + E0 - x0) / .5 - .5).astype(np.float32), ((y1 - Y - N0) / .5 - .5).astype(np.float32), cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE) - H0; d = np.stack([X - c[0], Y - c[1], Z - c[2]], -1) @ P['R'][i]; l = np.linalg.norm(d, axis=-1); M = PL.panos(); im = cv2.imread(PL.get_pano(M['M'][M['idx'][P['ids'][i]]], 'hd' if P['kind'][i] == 'X' else 'sd'))
    if im is None: return i, [], [], []
    h0, w0 = im.shape[:2]; im = cv2.remap(im, ((np.arctan2(d[..., 0], d[..., 1]) / (2 * np.pi) + .5) % 1 * w0).astype(np.float32), ((.5 - np.arcsin(d[..., 2] / l) / np.pi) * h0).astype(np.float32), cv2.INTER_LINEAR, borderMode=cv2.BORDER_WRAP).astype(np.float32); dist = np.hypot(X - c[0], Y - c[1]); ok = (dist > .9) & (dist < 5.8)
    A = np.log(im[..., 2] + 6) - np.log(im[..., 1] + 6); L = np.log(im.mean(2) + 6); T = cv2.getRotationMatrix2D((n / 2, n / 2), -ANG, 1); Ti = cv2.invertAffineTransform(T); rot = lambda a: cv2.warpAffine(a.astype(np.float32), T, (n, n)); hp = lambda a, q: rot(np.clip(a - cv2.GaussianBlur(a, (0, 0), 12), -q, q)); k = lambda a: cv2.blur(a, (9, 5)) - .5 * (cv2.blur(np.roll(a, -8, 0), (9, 5)) + cv2.blur(np.roll(a, 8, 0), (9, 5)))
    sc = k(hp(A, .25)) / .05 + np.clip(k(hp(L, .5)) / .10, -1, 1.2) * .6; sc = np.where(rot(ok) > .9, sc, -1); pk = (sc >= cv2.dilate(sc, np.ones((7, 1), np.uint8))) & (sc > .75); pk = cv2.morphologyEx(cv2.dilate(pk.astype(np.uint8), np.ones((3, 1), np.uint8)), cv2.MORPH_CLOSE, np.ones((1, 11), np.uint8)); nl, lb, st, ce = cv2.connectedComponentsWithStats(pk); S, K, B = [], [], []
    for j in range(1, nl):
        x, y, w, h, _ = st[j]
        if w * r < .55 or w * r > 3.2 or h > 16: continue
        q = [Ti @ [u, ce[j][1], 1.] for u in (x + 1, x + w - 1)]; S.append([c[0] + (q[0][0] + .5) * r - hw, c[1] - (q[0][1] + .5) * r + hw, c[0] + (q[1][0] + .5) * r - hw, c[1] - (q[1][1] + .5) * r + hw, float(sc[lb == j].mean())])
    og = ((im[..., 2] > 1.55 * im[..., 1]) & (im[..., 2] > 2.1 * im[..., 0]) & (im.max(2) - im.min(2) > 40) & ok).astype(np.uint8); nl, lb, st, ce = cv2.connectedComponentsWithStats(cv2.morphologyEx(og, cv2.MORPH_CLOSE, np.ones((5, 5), np.uint8)))
    for j in range(1, nl):
        a = st[j][4] * r * r
        if .07 < a < .2: K.append([c[0] + (ce[j][0] + .5) * r - hw, c[1] - (ce[j][1] + .5) * r + hw, a])
    # 縁の帯: 幅 .36 m の、左右より明るい縦の帯
    Q = cv2.blur(np.where(ok, L, 0).astype(np.float32), (1, 41)) / np.maximum(cv2.blur(ok.astype(np.float32), (1, 41)), .3); m = cv2.blur(Q, (13, 1)); R = np.minimum(m - cv2.blur(np.roll(Q, 18, 1), (13, 1)), m - cv2.blur(np.roll(Q, -18, 1), (13, 1)))
    for a in range(60, n - 60, 20):
        y = c[1] - (a + .5) * r + hw; j = np.arange(n); xo = c[0] + (j + .5) * r - hw - xm(y); g = (np.abs(xo + 1.62) < .75) & ok[a] & np.roll(ok[a], 24) & np.roll(ok[a], -24)
        if g.any(): q = np.where(g, R[a], -9).argmax(); B.append([y, float(xo[q]), float(R[a, q])])
    return i, S, K, B

def _align(Q, C):
    """写真どうしのずれ（東, 北）。帯石と印の図を重ねて求める"""
    s = 25.; h = 7.; N = int(2 * h * s); m = len(Q); A = []
    for (_, S, K, _b), c in zip(Q, C):
        a, b = np.zeros((N, N), np.uint8), np.zeros((N, N), np.uint8); f = lambda x, y: (int(round((x - c[0] + h) * s * 16)), int(round((h - y + c[1]) * s * 16)))
        for t in S:
            if t[4] > 1: cv2.line(a, f(*t[:2]), f(*t[2:4]), int(min(255, 90 + 60 * t[4])), 3, cv2.LINE_AA, 4)
        for t in K: cv2.circle(b, f(*t[:2]), 64, 255, -1, cv2.LINE_AA, 4)
        A.append((a.astype(np.float32) / 255, b.astype(np.float32) / 255))
    mx, my = int(.45 * s), int(.95 * s); E = []
    for i in range(m):
        for j in range(i + 1, m):
            d = C[j] - C[i]
            if np.hypot(*d) > 7.5: continue
            T = np.float32([[1, 0, -d[0] * s], [0, 1, d[1] * s]]); a, b = [cv2.warpAffine(q, T, (N, N)) for q in A[i]]; u, v = [q[my:-my, mx:-mx] for q in A[j]]
            if a.sum() < 150 or u.sum() < 150: continue
            c = cv2.matchTemplate(a, u, cv2.TM_CCOEFF_NORMED); c = c + (.5 * np.nan_to_num(cv2.matchTemplate(b, v, cv2.TM_CCOEFF_NORMED)) if b.sum() > 60 and v.sum() > 60 else 0); gy, gx = np.mgrid[-my:c.shape[0] - my, -mx:c.shape[1] - mx] / s; w = c - .10 * (gx / .2) ** 2 - .06 * (gy / .35) ** 2; k = np.unravel_index(w.argmax(), w.shape); e = w.copy(); e[max(0, k[0] - 8):k[0] + 9] = -9
            if c[k] > .14: E.append((i, j, gx[k], -gy[k], float(c[k]), float(w[k] - e.max())))
    X = np.zeros((m, 2)); W = np.ones(len(E))
    for _ in range(12):
        for ax in (0, 1):
            H = np.eye(m) * .15 / .35 ** 2; g = np.zeros(m)
            for q, w in zip(E, W): i, j, t = q[0], q[1], q[2 + ax]; k = w * q[4] * min(1, .2 + q[5] * 4) * 60; H[i, i] += k; H[j, j] += k; H[i, j] -= k; H[j, i] -= k; g[j] += k * t; g[i] -= k * t
            X[:, ax] = np.linalg.solve(H, g)
        e = np.array([math.hypot(X[j, 0] - X[i, 0] - dx, X[j, 1] - X[i, 1] - dy) for i, j, dx, dy, *_ in E]); W = 1 / (1 + (e / .10) ** 2)
    print('写真', m, '組', len(E), 'ずれ', X.std(0).round(3), '残り', np.percentile(e, [50, 75]).round(3)); return X

def band(y, q=None):
    """縁の帯の中心の x（なければ nan）。y = 配列。q = 1 区間だけの時"""
    B = _data()['band'] if q is None else [q]; o = np.full(np.shape(y), np.nan)
    for q in B: a = np.float64(q); k = (y >= a[0, 0]) & (y <= a[-1, 0]); o = np.where(k, np.interp(y, a[:, 0], a[:, 1]), o)
    return o

def build(nw):
    import facades as F
    from multiprocessing import Pool
    P = F.poses(); C = P['C']; I = [int(i) for i in np.nonzero(P['use'] & (C[:, 1] > Y0) & (C[:, 1] < Y1 + 6) & (np.abs(C[:, 0] - xm(C[:, 1]) + 6) < 10))[0]]
    with Pool(nw) as p: Q = [q for q in p.imap(_photo, I, 4) if len(q[1]) >= 8]
    c = np.float64([C[q[0], :2] for q in Q]); X = _align(Q, c); c = c + X; rng = np.random.default_rng(5)
    # 縁の帯: 0.5 m ごとに、強い所の中央値。1.5 m より長く続く所だけ
    B = np.float64([(y + d[1], x + d[0], v) for q, d in zip(Q, X) for y, x, v in q[3]]); gy = np.arange(Y0, Y1, .5); bx = np.full(len(gy), np.nan); pv = np.zeros(len(gy))
    for k, y in enumerate(gy):
        a = B[np.abs(B[:, 0] - y) < 3.]; b = B[np.abs(B[:, 0] - y) < 1.]
        if len(b) >= 2: pv[k] = np.median(b[:, 2])
        a = a[a[:, 2] > .15]
        if len(a) >= 4: bx[k] = np.median(a[:, 1])
    on = (pv > .14) & np.isfinite(bx); on = cv2.morphologyEx(on.astype(np.uint8)[None], cv2.MORPH_CLOSE, np.ones((1, 5), np.uint8))[0]; on = cv2.morphologyEx(on[None], cv2.MORPH_OPEN, np.ones((1, 7), np.uint8))[0]; L = []; k = 0
    while k < len(gy):
        if on[k]:
            j = k
            while j + 1 < len(gy) and on[j + 1]: j += 1
            q = bx[k:j + 1]; q = np.where(np.isfinite(q), q, np.nanmedian(q)); q = np.convolve(np.r_[[q[0]] * 6, q, [q[-1]] * 6], np.ones(13) / 13, 'valid'); L.append([[round(float(y), 2), round(float(xm(y) + x), 2)] for y, x in zip(gy[k:j + 1], q)]); k = j
        k += 1
    print('縁の帯', [(q[0][0], q[-1][0]) for q in L])
    lane = lambda x, y: any(q[0][0] - .5 <= y <= q[-1][0] + .5 and -3.62 < x - np.interp(y, *np.float64(q).T) < .22 for q in L)
    # 帯石: 向きにそった座標 (u, v) で、重なる物をまとめる
    a = math.radians(ANG); R = np.float64([[math.cos(a), math.sin(a)], [-math.sin(a), math.cos(a)]]); S = []
    for k, (q, d) in enumerate(zip(Q, X)):
        for t in q[1]:
            if t[4] < .95: continue
            p0, p1 = R @ (np.float64(t[:2]) + d), R @ (np.float64(t[2:4]) + d); S.append([p0[0], p1[0], (p0[1] + p1[1]) / 2, t[4], k])
    S = np.float64(S); S = S[np.argsort(-S[:, 3] * np.sqrt(S[:, 1] - S[:, 0]))]; used = np.zeros(len(S), bool); G = []; mid = lambda q: R.T @ [(q[0] + q[1]) / 2, q[2]]
    for i in range(len(S)):
        if used[i]: continue
        s = S[i]; ov = np.minimum(S[:, 1], s[1]) - np.maximum(S[:, 0], s[0]); g = ~used & (np.abs(S[:, 2] - s[2]) < .2) & (ov > .35 * np.minimum(S[:, 1] - S[:, 0], s[1] - s[0])); used |= g; T = S[g]; w = T[:, 3]; votes = len(np.unique(T[:, 4])); m = mid(s); see = int(((np.hypot(*(c - m).T) < 5.) & (np.hypot(*(c - m).T) > 1.2)).sum()); lo, hi = np.percentile(T[:, 0], 30), np.percentile(T[:, 1], 70)
        if hi - lo > 2.3: hi = lo + 2.0
        if hi - lo < .7 or lane(*m): continue
        G.append([lo, hi, float((T[:, 2] * w).sum() / w.sum()), votes / max(see, 1) + .15 * votes + .12 * s[3], votes, see])
    G.sort(key=lambda q: -q[3]); K = []
    for q in G:
        if (q[4] < 2 and q[5] > 2) or q[3] < .55: continue
        if any(abs(q[2] - k[2]) < .52 and min(q[1], k[1]) - max(q[0], k[0]) > -.12 for k in K): continue
        K.append(q)
    n0 = len(K); fp = _area()
    # 写真で見えなかった所（人・自転車・壁ぎわ）は、同じ間隔で補う
    for y in np.arange(Y0 + 8, Y1 - 14, .21):
        for x in rng.permutation(np.arange(-14., 6., .35)):
            p = np.float64([xm(y) + x, y]); q = R @ p; l = rng.choice([1.55, 1.8, 1.95, 1.95])
            if any(abs(q[1] - k[2]) < .76 and min(q[0] + l, k[1]) - max(q[0], k[0]) > -.45 for k in K[-90:]) or any(abs(q[1] - k[2]) < .76 and min(q[0] + l, k[1]) - max(q[0], k[0]) > -.45 for k in K[:n0] if abs(k[2] - q[1]) < .8): continue
            e = R.T @ [q[0] + l, q[1]]; h = (p + e) / 2
            if lane(*p) or lane(*e) or lane(*h) or not all(fp(*z) for z in (p, e, h)): continue
            K.append([q[0], q[0] + l, q[1], 0, 0, 0])
    st = [[round(float(v), 2) for v in (*(R.T @ [q[0], q[2]]), *(R.T @ [q[1], q[2]]))] for q in K if fp(*(R.T @ [(q[0] + q[1]) / 2, q[2]]))]
    # オレンジの印: 左右 2 列、2 m ごと
    M = np.float64([(m[0] + d[0], m[1] + d[1], k) for k, (q, d) in enumerate(zip(Q, X)) for m in q[2]]); mo = M[:, 0] - xm(M[:, 1]); hs, ed = np.histogram(mo, np.arange(-9, 0, .1)); print('印の列', [(round(float(ed[i]), 1), int(hs[i])) for i in np.argsort(-hs)[:8]]); mk = []
    for lo, hi in ((-6.3, -4.3), (-4.0, -1.9)):
        m = M[(mo > lo) & (mo < hi)]; ys = np.arange(Y0, Y1, .05); dn = np.exp(-(ys[:, None] - m[None, :, 1]) ** 2 / (2 * .14 ** 2)).sum(1); o = []
        while dn.max() > .8: k = int(dn.argmax()); o.append(ys[k]); dn[np.abs(ys - ys[k]) < 1.45] = 0
        o = sorted(o); f = []
        for a_, b_ in zip(o, o[1:]):
            g = b_ - a_; f.append(a_)
            if 3.2 < g < 9: e = int(round(g / 2.03)); f += [a_ + g * j / e for j in range(1, e)]
        f += o[-1:]; x = np.array([np.median(m[np.abs(m[:, 1] - y) < 4, 0] - xm(m[np.abs(m[:, 1] - y) < 4, 1])) if (np.abs(m[:, 1] - y) < 4).any() else (lo + hi) / 2 for y in f]); mk += [[round(float(xm(y) + v), 2), round(float(y), 2)] for y, v in zip(f, x)]
    json.dump(dict(strip=st, mark=mk, band=L), open(PATH + '.tmp', 'w'), separators=(',', ':')); os.replace(PATH + '.tmp', PATH); print('帯石', n0, '→', len(st), '印', len(mk))

_A = _DT = None
def _data():
    global _DT
    if _DT is None: _DT = json.load(open(PATH)) if os.path.exists(PATH) else dict(strip=[], mark=[], band=[])
    return _DT

def _area():
    """通りの石だたみの範囲（建物の外、通りの中心から決まった幅まで）"""
    import buildings as BL, shapely
    f = BL._fp(); x = np.r_[f['cx']] - E0; y = np.r_[f['cy']] - N0; k = np.nonzero((np.abs(y - 580) < 520) & (np.abs(x - xm(y)) < 90))[0]; U = shapely.union_all([shapely.make_valid(f['p'][i]) for i in k]).buffer(.05); shapely.prepare(U)
    return lambda x, y: Y0 + 8 < y < Y1 - 12 and -13.5 < x - xm(y) < 5.4 and not shapely.contains_xy(U, x + E0, y + N0)

# 丸いコンクリートのベンチ（直径 2.2 m、高さ .47 m）の y。点群と写真の平面図で確かめた所。x は通りの線から 8.05 m 西
SEAT = (248.3, 324.8, 360.4, 423.2, 487.4, 552.8, 694.6, 752.9, 821.7, 881.4, 905.9, 960.1); DISC = (206.5, 258.6, 296.6, 371.1, 413.4, 569.1)      # DISC: 地面にはめ込まれた平らな丸い石
SEATS = np.float64([(xm(y) - 8.05, y) for y in SEAT])
def seats(x0, y0, x1, y1): return SEATS[(SEATS[:, 0] > x0) & (SEATS[:, 0] < x1) & (SEATS[:, 1] > y0) & (SEATS[:, 1] < y1)]
DISCS = np.float64([(xm(y) - 8.05, y) for y in DISC])
def rings(T):
    """植え込みを囲む鉄の輪: 通りの西がわの、つやのある常緑樹（タイサンボク）の根元。T = [(x, y)…] 原点からの m"""
    return [(x, y) for x, y in T if Y0 < y < Y1 and -10 < x - xm(y) < -6 and np.hypot(*(SEATS - (x, y)).T).min() > 2.6]
def level(g, x0, y1, res=.5):
    """地面の高さの図から、ベンチの出っぱりを取る（まわりの面でうめる）。(x0, y1) = 図の左上"""
    H, W = g.shape
    for x, y in SEATS:
        j, i = (x - x0) / res - .5, (y1 - y) / res - .5
        if not (-8 < j < W + 8 and -8 < i < H + 8): continue
        a, b, c, d = max(0, int(i) - 7), min(H, int(i) + 9), max(0, int(j) - 7), min(W, int(j) + 9); yy, xx = np.mgrid[a:b, c:d]; r_ = np.hypot(yy - i, xx - j) * res; k = (r_ > 1.75) & (r_ < 3.2)
        if k.sum() < 12: continue
        A = np.c_[xx[k], yy[k], np.ones(k.sum())]; q = g[a:b, c:d]; m = np.abs(q[k] - np.median(q[k])) < .15; f = np.linalg.lstsq(A[m], q[k][m], rcond=None)[0]; g = g.copy(); g[a:b, c:d] = np.where(r_ < 1.75, xx * f[0] + yy * f[1] + f[2], q)
    return g

def kerb(R, O, TS):
    """縁石の線 R（pack.kerb_runs の形）のうち、この通りの縁の帯にそうものを、写真で測ったまっすぐな帯の車道がわの線に置きかえる。高さは元の線から借りる"""
    if not near(O[0], O[1], O[0] + TS, O[1] + TS): return R
    keep, H = [], []
    for P, N, zl, zh in R:
        x, y = P[:, 0] + O[0], P[:, 1] + O[1]; b = band(y); k = (np.abs(x - np.nan_to_num(b, nan=1e9)) < 1.3) & (np.abs(N[:, 0]) > .75); i = 0; H += np.c_[y, zl, zh, np.sign(N[:, 0])][k].tolist()
        while i < len(P):
            j = i
            while j + 1 < len(P) and k[j + 1] == k[i]: j += 1
            if not k[i] and j > i: keep.append((P[i:j + 1], N[i:j + 1], zl[i:j + 1], zh[i:j + 1]))
            i = j + 1
    if len(H) < 6: return R
    H = np.float64(H); sg = 1. if np.median(H[:, 3]) >= 0 else -1.
    for q in _data()['band']:
        q = np.float64(q); q = q[np.argsort(q[:, 0])]; y0, y1 = max(q[0, 0], O[1]), min(q[-1, 0], O[1] + TS)
        if y1 - y0 < 1.5: continue
        y = np.linspace(y0, y1, max(2, int(np.ceil((y1 - y0) / 1.1)) + 1)); x = band(y, q) - .19; zl, zh = np.full(len(y), np.nan), np.full(len(y), np.nan)
        for i, v in enumerate(y):
            m = np.abs(H[:, 0] - v) < 6
            if m.sum() >= 3: zl[i], zh[i] = np.median(H[m, 1] - .0), np.median(H[m, 2])
        ok = np.isfinite(zl)
        if ok.sum() < 3: continue
        zl, zh = np.interp(y, y[ok], zl[ok]), np.interp(y, y[ok], zh[ok]); A = np.polyfit(y - y.mean(), (zl + zh) / 2, 2); m = np.polyval(A, y - y.mean()); d = np.clip(np.median(zh - zl), .03, .08); e = np.clip(np.minimum(y - q[0, 0], q[-1, 0] - y) / .6, .06, 1); P = np.c_[x - O[0], y - O[1]]
        if sg < 0: P, m, e = P, m, e; N = np.tile([-1., 0.], (len(y), 1))
        else: P, m, e = P[::-1], m[::-1], e[::-1]; N = np.tile([1., 0.], (len(y), 1))
        in_ = (P[:, 0] > 0) & (P[:, 0] < TS)
        if in_.all(): keep.append((P, N, m - d / 2 * e, m + d / 2 * e))
    return keep

def decals(O, TS, zg):
    """タイル（左下 O）の地面に置く、くっきりした石と印: 頂点 [x, y, z, たて m, よこ m, 種類]・三角形。種類 0 帯石 / 1 オレンジの印 / 2 丸い石 / 3 縁の帯。zg(点) = 地面の三角形の高さ"""
    if not near(O[0], O[1], O[0] + TS, O[1] + TS): return None
    J = _data(); V, I = [], []; t = math.radians(ANG); d, n = np.float64([math.cos(t), math.sin(t)]), np.float64([-math.sin(t), math.cos(t)]); inn = lambda x, y: O[0] <= x < O[0] + TS and O[1] <= y < O[1] + TS
    def quad(a, b, c, e, L, w, k, u0=0.):
        i = sum(len(q) for q in V); V.append(np.c_[np.float64([a, b, c, e]), [u0, u0 + L, u0 + L, u0], [0, 0, w, w], [k] * 4]); I.append(np.array([[0, 1, 2], [0, 2, 3]]) + i)
    for x1, y1, x2, y2 in J['strip']:
        a, b = np.float64([x1, y1]), np.float64([x2, y2]); m = (a + b) / 2
        if inn(*m) and Y0 + 8 < m[1] < Y1 - 12 and np.hypot(*(SEATS - m).T).min() > 1.5:
            L = np.hypot(*(b - a)) / 2; e = n * .063; quad(a - e, m - e, m + e, a + e, L, .126, 0); quad(m - e, b - e, b + e, m + e, L, .126, 0, L)
    for x, y in J['mark']:
        if inn(x, y): quad((x - .12, y - .25), (x + .12, y - .25), (x + .13, y + .25), (x - .11, y + .25), .24, .5, 1)
    for x, y in DISCS:
        if inn(x, y):
            for r, k in ((1.08, 2),):
                i = sum(len(q) for q in V); a = np.arange(40) * 2 * math.pi / 40; V.append(np.c_[np.r_[x, x + r * np.cos(a)], np.r_[y, y + r * np.sin(a)], np.r_[0, r * np.cos(a)], np.r_[0, r * np.sin(a)], np.full(41, k)]); I.append(np.array([[0, j + 1, (j + 1) % 40 + 1] for j in range(40)]) + i)
    for q in J['band']:
        q = np.float64(q); q = q[np.argsort(q[:, 0])]; y0, y1 = max(q[0, 0], O[1]), min(q[-1, 0], O[1] + TS)
        if y1 - y0 < .5 or not inn(band(np.float64([(y0 + y1) / 2]), q)[0], (y0 + y1) / 2): continue
        y = np.linspace(y0, y1, max(2, int(np.ceil((y1 - y0) / 1.0)) + 1)); x = band(y, q)
        for i in range(len(y) - 1): quad((x[i] - .05, y[i]), (x[i] + .19, y[i]), (x[i + 1] + .19, y[i + 1]), (x[i + 1] - .05, y[i + 1]), .24, y[i + 1] - y[i], 3)
    if not V: return None
    V = np.concatenate(V); I = np.concatenate(I); P = V[:, :2] - O; z = zg(np.clip(P, .01, TS - .01)); ok = np.isfinite(z); z = np.where(ok, z, 0); I = I[ok[I].all(1)]; return np.c_[P, z + np.where(V[:, 4] == 1, .024, .014), V[:, 2:]], I

def _mask(polys, n, res, x0, y1, k=4):
    m = np.zeros((n * k, n * k), np.uint8)
    for q in polys: cv2.fillPoly(m, [np.round(np.c_[(np.float64(q)[:, 0] - x0) / res * k - .5, (y1 - np.float64(q)[:, 1]) / res * k - .5] * 16).astype(np.int32)], 255, cv2.LINE_8, 4)
    return cv2.resize(m, (n, n), interpolation=cv2.INTER_AREA).astype(np.float32)[..., None] / 255

def near(x0, y0, x1, y1): return y1 > Y0 and y0 < Y1 and x1 > 452 and x0 < 498 and bool(_data()['strip'])

def paint(g, x0, y1, res):
    """地面の絵 g（行 0 = 北、左上が (x0, y1)）に描く。まず写真の継ぎ目や白いにじみを均し、その上に帯石・縁の帯・印を置く"""
    n = g.shape[0]; J = _data(); w = n * res
    if not near(x0, y1 - w, x0 + w, y1): return g
    x = x0 + (np.arange(n) + .5) * res; y = y1 - (np.arange(n) + .5) * res; X = x[None] - xm(y)[:, None]; Yc = np.clip(np.minimum(y - Y0 - 6, Y1 - 12 - y), 0, 1)[:, None]; A = (np.clip((X + 13.) / 1.2, 0, 1) * np.clip((5.6 - X) / .5, 0, 1) * Yc).astype(np.float32)[..., None]; j = np.nonzero(A.any((0, 2)))[0]; a, b = j[0], j[-1] + 1; x0 = x0 + a * res; n2 = n; G = g[:, a:b]; A = A[:, a:b]; X = X[:, a:b]
    L = np.log(G.astype(np.float32) + 6); med = np.stack([cv2.medianBlur(cv2.resize(G[..., k], None, fx=.5, fy=.5, interpolation=cv2.INTER_AREA), 9) for k in range(3)], -1); med = cv2.resize(med, (L.shape[1], n), interpolation=cv2.INTER_LINEAR); M = np.log(med.astype(np.float32) + 6); lo = cv2.GaussianBlur(M, (0, 0), .45 / res); vl = cv2.GaussianBlur(M, (0, 0), 4 / res); base = vl + (lo - vl) * .45; c = base.mean(-1, keepdims=True); base = c + (base - c) * .55 + (vl - vl.mean(-1, keepdims=True)) * .15; h = (L - M).mean(-1, keepdims=True); sd = np.full(G.shape[:2] + (1,), 9., np.float32)
    for u, v in np.r_[SEATS, DISCS]: sd[..., 0] = np.minimum(sd[..., 0], np.hypot(x0 + (np.arange(b - a)[None] + .5) * res - u, (y[:, None] - v)))
    sd = np.clip((sd - 2.7) / .7, 0, 1); base = vl + (base - vl) * sd; base = base.mean(-1, keepdims=True) + (base - base.mean(-1, keepdims=True)) * .3 + np.float32([-.010, .0, .010]); base = base + np.clip(h, -.11, .035) * sd
    def poly(P): return _mask([[(u - x0 + 0, v) for u, v in q] for q in P], n, res, 0, y1)[:, :b - a]
    t = math.radians(ANG); d, e = np.float64([math.cos(t), math.sin(t)]), np.float64([-math.sin(t), math.cos(t)]) * .066; yl, yh = y1 - w - 2, y1 + 2; P = []
    for q in J['strip']:
        if yl < q[1] < yh: p0, p1 = np.float64(q[:2]), np.float64(q[2:]); P.append([p0 - e, p1 - e, p1 + e, p0 + e])
    m = poly(P); rng = np.random.default_rng(int(abs(y1)) + 7); out = base + m * np.log(np.float32([1.03, 1.16, 1.42])) * cv2.resize(rng.uniform(.75, 1.2, (n // 16 + 1, (b - a) // 16 + 1)).astype(np.float32), (b - a, n), interpolation=cv2.INTER_LINEAR)[..., None]
    P, Q = [], []
    for q in J['band']:
        q = np.float64(q); k = (q[:, 0] > yl - 1) & (q[:, 0] < yh + 1)
        if k.sum() < 2: continue
        q = q[k]; P.append(np.r_[np.c_[q[:, 1] - .19, q[:, 0]], np.c_[q[:, 1] + .19, q[:, 0]][::-1]]); Q.append(np.r_[np.c_[q[:, 1] - 3.5, q[:, 0]], np.c_[q[:, 1] - .19, q[:, 0]][::-1]])
    ml, mb = poly(Q), poly(P); out = out + ml * .10; out = out * (1 - mb) + mb * (base + np.log(np.float32([1.52, 1.60, 1.63]))); P = []
    for u, v in J['mark']:
        if yl < v < yh: P.append([(u - .12, v - .25), (u + .12, v - .25), (u + .13, v + .25), (u - .11, v + .25)])
    ci = lambda u, v, q: [(u + q * math.cos(k * .13), v + q * math.sin(k * .13)) for k in range(48)]; F_ = [(u, v) for u, v in DISCS if yl < v < yh]
    for q, e_ in ((1.12, (.84, .84, .84)), (1.08, (1.50, 1.56, 1.60)), (.43, (1.36, 1.41, 1.45)), (.41, (1.56, 1.62, 1.66))):                                                              # 平らな丸い石
        if F_: m = poly([ci(u, v, q) for u, v in F_]); out = out * (1 - m) + m * (base + np.log(np.float32(e_)))
    m = poly(P) * .9; out = out * (1 - m) + m * (base.mean(-1, keepdims=True) + np.log(np.float32([.66, 1.10, 2.15]))); o = g.copy(); o[:, a:b] = np.clip(np.exp(L * (1 - A) + out * A) - 6, 0, 255).astype(np.uint8); return o

def mat(a, x0, y1, res=.25):
    """舗装の種類（mater.py）: 車道は小さな敷石、ほかは大きな敷石。目地の向きは帯石にそろえる"""
    n = a.shape[0]; w = n * res
    if not near(x0, y1 - w, x0 + w, y1): return a
    x = x0 + (np.arange(n) + .5) * res; y = y1 - (np.arange(n) + .5) * res; X = x[None] - xm(y)[:, None]; A = (X > -12.6) & (X < 5.5) & ((y > Y0 + 6) & (y < Y1 - 12))[:, None] & ((a >> 5) != 6); k = int(round(ANG / 180 * 32)) % 32; b = band(y)[:, None]; ln = np.nan_to_num((x[None] > b - 3.5) & (x[None] < b), nan=0).astype(bool); return np.where(A, np.where(ln, 1 * 32 + k, 2 * 32 + k), a).astype(np.uint8)

if __name__ == '__main__': build(int(sys.argv[1]) if len(sys.argv) > 1 else 2)
