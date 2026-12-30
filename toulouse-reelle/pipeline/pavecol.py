"""舗装の色: 歩道や広場の色と明るさを、360° 写真の中の「車道とくらべた差」に合わせる（書き出しのときに使う）。

地面の絵（ground.py）は、航空写真のかすみや、日かげの直しの残りを取るために色みを強くおさえているので、トゥールーズの
赤い歩道が灰色に寄ってしまう（写真とくらべて、色の差が 3 割ほど）。光や写真の色のくせは、同じ写真の中の車道とくらべれば
消えるので、写真ごとに「歩道 − 車道」の差を測り、たくさんの写真で平均して、仕上げた地面の大きな色みと明るさをそれに合わせる。
写真に写っていない所（木の下・建物のそばなど）は、同じ種類・同じ舗装のまわりの値を広げて使う。

  python3 pavecol.py run <並列> X,Y …   → $OUT/pcol/X_Y.npz（0.5 m。差の和（青緑赤の色み・明るさ）と重み）
  target(X, Y)                          → 目標の色 (500, 500, 3)（仕上げた後の対数）と確かさ。行 0 = 北
"""
import sys, os, time, json
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import numpy as np, cv2
from common import *
PC = OUT + '/pcol'; R_ = .5; n_ = 500; CK = {'X': 1.0, 'Max': .62}                             # カメラごとの、色の濃さの出方の直し（X を正とする）
YK = {'X': 1.0, 'Max': .8}                                                                   # 明るさの差の出方

def measure(X, Y):
    """この升のまわりの写真ぜんぶで、車道との差を測る → (4, 500, 500) の和と重み"""
    import ground as G, facades as F, facades_run as FR
    B, _, _ = FR.charts_of(X, Y); G.G.clear(); G.init(X, Y); G.G['S'] = G.geometry(X, Y, B); G.pose_prior('', False, 0.); P = F.poses(); C = P['C']; I = np.flatnonzero((np.abs(C[:, 0] + E0 - X - 125) < 133) & (np.abs(C[:, 1] + N0 - Y - 125) < 133) & P['use']); f = f'{OUT}/gnd/{X}_{Y}_c.png'; cl = cv2.imread(f, -1); U = []; x0, y1 = X - E0, Y + 250 - N0; cf = lambda a: cv2.resize(a, (1000, 1000), interpolation=cv2.INTER_NEAREST) if a.shape[0] != 1000 else a; cl = cf(cl) if cl is not None else np.zeros((1000, 1000), np.uint8)
    for i in I:
        v = G.one_low(int(i))
        if v is None: continue
        n = v['n']; L = np.log(v['a'].astype(np.float32) + 6); r = v['r'].astype(np.float32); ok = v['ok'].astype(np.float32) * (r < 8.4) * (r > (1.9 if v['X'] else 2.2)); c0, r0 = int(round((v['x0'] - x0) / G.RL)), int(round((y1 - v['y1']) / G.RL)); kd = cv2.warpAffine(cl, np.float32([[1, 0, -c0], [0, 1, -r0]]), (n, n), flags=0, borderValue=0)
        lb = v['lb']; road = (ok > .6) & (lb == 0) & (kd <= 1); hot = L.max(-1) > 5.51; ok[hot & ~road] *= .3; z = []
        if v['sh'] is not None: dt = v['sh'][0].astype(np.float32); z = [(dt < -.8) & (dt > -90), dt > .8]
        got = []
        for q in z:
            m = road & q & ~hot
            if m.sum() > 60: got.append((q, np.median(L[m], 0), 1.))
        if not z:
            m = road & ~hot
            if m.sum() > 90: got.append((np.ones((n, n), bool), np.median(L[m], 0), .30))          # 影の分からない写真（くもり・夕方など）
        if not got: continue
        D = np.zeros((n, n, 4), np.float32); w = np.zeros((n, n), np.float32); q0 = ok * np.isin(lb, (0, 1, 9)) / (1 + (r / 6) ** 2) ** 2 * (1.3 if v['X'] else .8) * (.35 if v['t'][:4] < '2022' else .8 if v['t'][:4] < '2024' else 1.)
        for q, ref, k in got: d = L - ref; y = d.mean(-1, keepdims=True); d = np.concatenate([(d - y) * CK.get(v['k'], .8), y * YK.get(v['k'], .9)], -1); D[q] = d[q]; w[q] = (q0 * k)[q]
        y = D[..., 3]; w = w / (1 + (np.maximum(np.maximum(y - .12, -y - .18), 0) / .16) ** 4)                                         # 日なたと日かげの取りちがえ（明るさの差が大きすぎる所。色みも大きくちがって見える）を外す
        if (w > 0).any(): U.append((c0, r0, n, D, w))
    N = 1000; mu = None; S = np.zeros((N, N, 4), np.float32); W = np.zeros((N, N), np.float32)
    for it in range(4):                                                                       # 外れた写真（車の影・ぬれた路面など）を弱めながら平均する
        S[:] = 0; W[:] = 0
        for c0, r0, n, D, w in U:
            a0, a1, b0, b1 = max(0, c0), min(N, c0 + n), max(0, r0), min(N, r0 + n)
            if a1 <= a0 or b1 <= b0: continue
            sl = np.s_[b0 - r0:b1 - r0, a0 - c0:a1 - c0]; sg = np.s_[b0:b1, a0:a1]; d, q = D[sl], w[sl]
            if mu is not None: e = np.abs(d - mu[sg]); q = q / (1 + (e[..., :3].max(-1) / .06) ** 2 + (e[..., 3] / .16) ** 2) ** 2
            S[sg] += d * q[..., None]; W[sg] += q
        mu = cv2.GaussianBlur(S, (0, 0), 1.2) / np.maximum(cv2.GaussianBlur(W, (0, 0), 1.2), 1e-4)[..., None]
    k = lambda a: cv2.resize(a, (n_, n_), interpolation=cv2.INTER_AREA); return k(S), k(W), len(U)

def fresh(X, Y): f = f'{PC}/{X}_{Y}.npz'; return os.path.exists(f) and os.path.getmtime(f) >= os.path.getmtime(f'{OUT}/gnd/{X}_{Y}_c.png')

def cell(X, Y):
    f = f'{PC}/{X}_{Y}.npz'
    if fresh(X, Y): return np.load(f)
    S, W, n = measure(X, Y); m = S / np.maximum(W, 1e-4)[..., None]; os.makedirs(PC, exist_ok=True); p = f + f'.{os.getpid()}.npz'
    np.savez_compressed(p, m=np.clip(np.round(m * 250), -127, 127).astype(np.int8), w=np.clip(np.round(np.sqrt(np.clip(W, 0, 4)) * 127), 0, 255).astype(np.uint8), n=n); os.replace(p, f); return np.load(f)

def mosaic(X, Y, f, h, d, v0=0):
    """まわりの升もつないだ (500 + 2h)² の地図。f(X, Y) → (500, 500, …) か None"""
    O = None; n = n_ + 2 * h
    for i in (-1, 0, 1):
        for j in (-1, 0, 1):
            a = f(X + 250 * i, Y + 250 * j)
            if a is None: continue
            if O is None: O = np.full((n, n) + a.shape[2:], v0, a.dtype)
            c, r = h + n_ * i, h - n_ * j; a0, a1, b0, b1 = max(0, c), min(n, c + n_), max(0, r), min(n, r + n_); O[b0:b1, a0:a1] = a[b0 - r:b1 - r, a0 - c:a1 - c]
    return O

CH, BR = 1.4, 1.25                                                                           # 仕上げ（pack.grade）が色みと明るさの差を広げる倍率
# 写真のない所の歩道の、車道との差（種類ごと）。航空写真から来た色みの差 x と明るさの差 y から当てる: 色み = A + B·x、明るさ = P + Q·y（224 升で測った関係）
PR = {0: (-.013, 0., .013), 1: (-.024, -.003, .027), 2: (-.002, 0., .002), 3: (-.021, -.001, .022), 4: (-.034, -.003, .037)}
PX = {0: 1.25, 1: .3, 2: .1, 3: .3, 4: .3}
PB = {0: (-.045, .55), 1: (-.03, .5), 2: (-.06, .8), 3: (-.04, .3), 4: (-.03, .5)}
G0 = np.float32([-.086, .019, .065])                                                         # 仕上げた地面のアスファルトの色み（まわりにアスファルトがない所で使う）
PV = {1: (-.031, -.002, .035), 2: (-.015, 0., .015), 3: (-.011, 0., .013)}                     # 車道が石だたみの所: 日なたのアスファルトとの差（撮影車の写真の中央値）
SC = (70, 24, 8, 2.4, .8)                                                                    # ひろげる幅（0.5 m のます）

def low(X, Y):
    """仕上げた後の地面（影のしみ取りの前）を 0.5 m に縮めた物（対数）、路面の種類、舗装の種類、建物の外か"""
    import pack as PK, kerbs as KB, mater
    f = f'{OUT}/gnd/{X}_{Y}.webp'; c = KB.classes(X, Y)
    if c is None or not os.path.exists(f): return None
    g = cv2.resize(cv2.imread(f), (1000, 1000), interpolation=cv2.INTER_AREA); m = mater.get(X, Y); m = np.zeros((1000, 1000), np.uint8) if m is None else (m if m.ndim == 2 else m[..., 0]) >> 5; k = np.dstack([c == 1, c == 2]) * (m == 0)[..., None]
    g = np.log(PK.grade(g, cv2.GaussianBlur((c == 1).astype(np.float32), (0, 0), 1.), cv2.resize(k.astype(np.float32), (256, 256), interpolation=cv2.INTER_AREA)) + 6); b = cv2.morphologyEx(np.isfinite(ras_window("bld", X, Y, X + 250, Y + 250)).astype(np.uint8), cv2.MORPH_CLOSE, np.ones((5, 5), np.uint8)) == 0; r = np.zeros((500, 500, 6), np.float32); r[..., :3] = cv2.resize(g.astype(np.float32), (500, 500), interpolation=cv2.INTER_AREA); r[..., 3] = c[::2, ::2]; r[..., 4] = m[::2, ::2]; r[..., 5] = b[::2, ::2]; return r

def seen(X, Y):
    """測った差（cell）。まだ無ければ None"""
    f = f'{PC}/{X}_{Y}.npz'
    if not os.path.exists(f): return None
    z = np.load(f); return np.dstack([z['m'].astype(np.float32) / 250, (z['w'].astype(np.float32) / 127) ** 2])

def spread(v, w, scales, est, l0):
    """重みつきの値を、大きいぼかしから小さいぼかしへ順に重ねて、証拠の多い所ほど細かく合わせる"""
    for s in scales:
        q = max(1, int(s // 4)); n = (est.shape[1] // q, est.shape[0] // q); f = (lambda a: cv2.resize(cv2.GaussianBlur(cv2.resize(a, n, interpolation=cv2.INTER_AREA), (0, 0), s / q), est.shape[1::-1], interpolation=cv2.INTER_LINEAR)) if q > 1 else (lambda a: cv2.GaussianBlur(a, (0, 0), s))
        d = f(w); l = l0 / s ** 2; est = (f(v * w[..., None]).reshape(est.shape) + l * est) / (d + l)[..., None]
    return est

def street(out, cl, W):
    """写真に写った道とつながっている、建物の外の舗装（中庭などは入れない）と、証拠までの近さ（1 → .6）"""
    a = (out & ((cl == 1) | (cl == 2))).astype(np.uint8); k = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (5, 5)); e = cv2.erode(a, k); n, lb, st, _ = cv2.connectedComponentsWithStats(e, connectivity=8); m = np.bincount(lb.ravel(), (cv2.dilate(W, k)).ravel(), n); ok = m > 25; ok[0] = False
    g = cv2.dilate(ok[lb].astype(np.uint8), cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (9, 9))) * a; d = cv2.distanceTransform((W < .03).astype(np.uint8), cv2.DIST_L2, 5) * R_; return g > 0, .6 + .4 * np.exp(-(d / 22) ** 2)

def shift(X, Y, h=80, dbg=None, drop=None):
    """仕上げた後の地面に足す量（対数、500 × 500 × 3。行 0 = 北）。写真で見える道の歩道（種類 2）だけ。
    写真の差 − ゲームの差、を写っている所で測り、同じ種類の舗装の中で広げる（写っていない所でも、地面の絵にある小さなちがいは残る）"""
    L = mosaic(X, Y, low, h, 0, 0.); M = mosaic(X, Y, seen, h, 0, 0.)
    if L is None or M is None: return None
    g, cl, kd, out = L[..., :3], L[..., 3], L[..., 4], L[..., 5] > 0; y = g.mean(-1); C = g - y[..., None]; D = np.zeros_like(g); bl = lambda a, s: cv2.GaussianBlur(a.astype(np.float32), (0, 0), s); W = M[..., 4] * out
    if drop is not None: W = W * ~drop
    # 車道の明るさ（ゲームの地面）と色み（舗装の種類ごと）
    r = (cl == 1) & out; r_ = r.astype(np.float32); b = float(np.median(y[r])) if r.sum() > 400 else float(np.median(y[(cl == 2) & out]) - .1 if ((cl == 2) & out).any() else 4.6); base = np.full(y.shape, b, np.float32); q = np.clip(y, b - .5, b + .5)
    for s, l in ((60, .004), (16, .02)): d = bl(r_, s); base = (bl(q * r_, s) + l * base) / (d + l)
    r0 = r & (kd == 0); d = bl(r0, 30) + .01; G = np.dstack([bl(C[..., j] * r0, 30) + .01 * G0[j] for j in range(3)]) / d[..., None]      # まわりのアスファルトの色み（ゲームの地面）
    tr = np.zeros_like(g); d = bl(r_, 16) + 1e-4
    for k, p in PV.items(): tr += (bl(r & (kd == k), 16) / d)[..., None] * np.float32(p)
    tr *= np.clip(d / .03, 0, 1)[..., None]; st, near = street(out, cl, W)
    for k in range(5):
        a = (cl == 2) & (kd == k) & st
        if a[h:-h, h:-h].sum() < 4: continue
        w = a.astype(np.float32); n1 = bl(w, 1.2) + 1e-3; n4 = bl(w, 8) + 1e-3; c0 = bl(C * w[..., None], 1.2) / n1[..., None]; y0 = bl(np.clip(y, base - .6, base + .6) * w, 8) / n4; n3 = bl(w, 4) + 1e-3; c1 = bl(C * w[..., None], 4) / n3[..., None]; dy = y0 - base
        e = np.float32(PR[k]) + PX[k] * np.clip(c1 - G, -.12, .12); v = G + CH * (tr + M[..., :3]) - c0; u = base + BR * M[..., 3] - y0; v = spread(v, W * a, SC, (G + CH * (tr + e) - c1).astype(np.float32), .6); u = spread(u[..., None], W * a, SC[:3], (BR * (PB[k][0] + PB[k][1] * dy) - dy)[..., None].astype(np.float32), .25)
        m = np.sqrt((v ** 2).sum(-1, keepdims=True)) + 1e-4; v = v * np.minimum(1, .27 / m); D[a] = ((v + np.clip(u, -.30, .25)) * near[..., None])[a]
    if dbg is not None: dbg.update(L=L, M=M, base=base, D=D, st=st, near=near)
    return D[h:-h, h:-h]

def ensure(X, Y):
    """まわり 9 升の測定がまだなら、別のプログラムで測る（1 升 10 秒ほど。終わると使ったメモリを返す）"""
    import subprocess
    q = [f'{X + 250 * i},{Y + 250 * j}' for i in (-1, 0, 1) for j in (-1, 0, 1) if os.path.exists(f'{OUT}/gnd/{X + 250 * i}_{Y + 250 * j}_c.png') and not fresh(X + 250 * i, Y + 250 * j)]
    if q: subprocess.run([sys.executable, '-W', 'ignore', os.path.abspath(__file__), 'run', '1', *sorted(q, key=lambda c: hash((c, os.getpid())))], stdout=subprocess.DEVNULL)

LAST = {}
def paint(g, t):
    """仕上げた地面のタイル（pack.top_tex）の歩道に、色みと明るさのずれを足す"""
    import pack as PK, kerbs as KB
    X, Y = int((t[0] * PK.TS + E0) // 250) * 250, int((t[1] * PK.TS + N0) // 250) * 250
    if (X, Y) not in LAST:
        LAST.clear(); D = shift(X, Y); c = KB.classes(X, Y)
        if D is not None: a = (D != 0).any(-1).astype(np.float32); w = cv2.GaussianBlur(a, (0, 0), 1.5) + 1e-3; e = cv2.GaussianBlur(D, (0, 0), 1.5) / w[..., None]; D = np.where(a[..., None] > 0, D, e * np.clip(w * 20, 0, 1)[..., None]); c = cv2.GaussianBlur((c == 2).astype(np.float32), (0, 0), .8)
        LAST[X, Y] = None if D is None else (D.astype(np.float32), c)
    q = LAST[X, Y]
    if q is None: return g
    n = g.shape[0]; j = int(round((t[0] * PK.TS + E0 - X) / PK.TS)); i = 1 - int(round((t[1] * PK.TS + N0 - Y) / PK.TS)); up = lambda a: cv2.warpAffine(a, np.float32([[a.shape[0] / 2 / n, 0, j * a.shape[0] / 2 + a.shape[0] / 4 / n - .5], [0, a.shape[0] / 2 / n, i * a.shape[0] / 2 + a.shape[0] / 4 / n - .5]]), (n, n), flags=cv2.INTER_LINEAR | cv2.WARP_INVERSE_MAP, borderMode=cv2.BORDER_REPLICATE)
    return np.clip(np.exp(np.log(g.astype(np.float32) + 6) + up(q[0]) * np.clip((up(q[1]) - .5) * 1.8 + .5, 0, 1)[..., None]) - 6, 0, 255)

if __name__ == '__main__' and sys.argv[1] == 'run':
    from multiprocessing import Pool
    def one(c): t = time.time(); z = cell(*c); w = z['w']; return c, 'photos', int(z['n']), 'seen %.2f' % (w > 25).mean(), round(time.time() - t, 1), 's'
    with Pool(int(sys.argv[2])) as p:
        for r in p.imap_unordered(one, [tuple(map(int, a.split(','))) for a in sys.argv[3:]]): print(*r, flush=True)
