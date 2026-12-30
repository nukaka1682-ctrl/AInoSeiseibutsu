"""横断歩道のしま模様を見つけて、本物の位置・向き・間かくのまま、くっきり描き直す。

地面の絵（out/gnd）の白いしまは、日かげや車の消しあとのせいで、明るさがまだらになり、ふちもゆがむ。
しまは「幅 50 cm・間 50〜80 cm・長さ 2.5 m 以上」の決まった形なので、
1) 向きと間かくを変えながら「しまらしさ」を全体で計算して候補を選び（OpenStreetMap の横断歩道の近くは、弱くても候補にする）、
2) 1 本ごとの位置・幅・両はしを測って形を決め、
3) 梱包（pack.py）の時に、間の路面の色と、少しすりへった白で塗り直す。
使い方: python3 zebra.py <並列> <X,Y> …   出力 $OUT/zebra/X_Y.json : [{c 中心, a しまの長い向き（ラジアン、東から）, s [[u, 幅, v0, v1, 濃さ]…], k 白さ}]（原点からの m）"""
import sys, os
for k in ('OMP_NUM_THREADS', 'OPENBLAS_NUM_THREADS'): os.environ.setdefault(k, '1')
import json, time, math, numpy as np, cv2
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import *
from scipy.spatial import cKDTree
cv2.setNumThreads(1); R0 = .125; MG = 12.; WID = .50
E_, N_ = int(E0), int(N0); _C = {}

def nodes():
    """OpenStreetMap の横断歩道の位置（L93）"""
    if 'n' in _C: return _C['n']
    P = []
    for f in ('osm_poi', 'osm_ways'):
        p = f'{RAW}/vec/{f}.json'
        if not os.path.exists(p): continue
        for e in json.load(open(p))['elements']:
            t = e.get('tags', {})
            if t.get('crossing') == 'unmarked' or t.get('crossing:markings') == 'no': continue
            if e['type'] == 'node' and t.get('highway') == 'crossing': P.append(to_l93(e['lon'], e['lat']))
            elif e['type'] == 'way' and 'crossing' in (t.get('footway'), t.get('path'), t.get('cycleway')) and e.get('geometry'): g = np.float64([[q['lon'], q['lat']] for q in e['geometry']]); x, y = to_l93(g[:, 0], g[:, 1]); P.append(((x[0] + x[-1]) / 2, (y[0] + y[-1]) / 2))
    _C['n'] = np.float64(P).reshape(-1, 2); return _C['n']

def picture(X, Y, m=MG):
    """まわり m メートルをふくむ地面の絵と、舗装のしるし（車道・歩道）。4096/250 の細かさ、行 0 = 北"""
    n = 4096; k = int(round(m * n / 250)); G = np.zeros((n + 2 * k, n + 2 * k, 3), np.uint8); H = np.zeros((1000 + 2 * int(m * 4),) * 2, np.uint8); a = int(m * 4)
    for i in (-1, 0, 1):
        for j in (-1, 0, 1):
            f = f'{OUT}/gnd/{X + 250 * j}_{Y + 250 * i}'
            if not os.path.exists(f + '.webp'): continue
            I = cv2.imread(f + '.webp'); I = I if I is None or I.shape[0] == n else cv2.resize(I, (n, n), interpolation=cv2.INTER_LINEAR); c = cv2.imread(f + '_k.png', 0); c = cv2.imread(f + '_c.png', 0) if c is None else c
            for D, S, q in ((G, I, k), (H, c, a)):
                if S is None: continue
                N = S.shape[0]; r0, c0 = q - i * N, q + j * N; y0, y1, x0, x1 = max(0, r0), min(D.shape[0], r0 + N), max(0, c0), min(D.shape[1], c0 + N)
                if y1 > y0 and x1 > x0: D[y0:y1, x0:x1] = S[y0 - r0:y1 - r0, x0 - c0:x1 - c0]
    return G, H

def white(G, H, r):
    """白い塗料らしさ: まわりの路面（明るさの下 4 割の平均）より、対数でどれだけ明るいか。色のついた物はへらす。r: 1 画素の m"""
    g = G.astype(np.float32) + 6; L = np.log(g); Y = L.mean(-1); on = (G.max(-1) > 0) & (H > 0); s = max(1, int(round(.5 / r))); lo = cv2.resize(np.where(on, Y, 9).astype(np.float32), None, fx=1 / s, fy=1 / s, interpolation=cv2.INTER_AREA); k = 7
    A = np.stack([np.roll(lo, (i, j), (0, 1)) for i in range(-2, 3) for j in range(-2, 3)]); b = np.partition(A, 8, 0)[:9].mean(0); b = cv2.GaussianBlur(np.minimum(b, 6).astype(np.float32), (0, 0), 1.); B = cv2.resize(b, (Y.shape[1], Y.shape[0]), interpolation=cv2.INTER_LINEAR)
    lab = np.abs(L[..., 2] - L[..., 0] - cv2.resize(cv2.GaussianBlur(cv2.resize(L[..., 2] - L[..., 0], (b.shape[1], b.shape[0]), interpolation=cv2.INTER_AREA), (0, 0), 3.), (Y.shape[1], Y.shape[0])))
    return np.where(on, np.clip((Y - B) / .42, -.4, 1.15) - .8 * np.clip(lab - .16, 0, .5), 0).astype(np.float32)

def line(L, th, r):
    """向き th（東から反時計）に長さ L の線の平均をとる核"""
    n = int(L / r / 2) + 1; k = np.zeros((2 * n + 1,) * 2, np.float32); d = np.array([math.cos(th), -math.sin(th)]) * L / 2 / r; cv2.line(k, tuple(int(v * 256) for v in (n - d)), tuple(int(v * 256) for v in (n + d)), 1., 1, cv2.LINE_AA, 8); return k / k.sum()

def shift(a, dx, dy):
    """dx, dy 画素ずらす（1/2 画素まで）"""
    i, j = int(round(dx)), int(round(dy)); o = np.zeros_like(a); H, W = a.shape; o[max(0, j):H + min(0, j), max(0, i):W + min(0, i)] = a[max(0, -j):H + min(0, -j), max(0, -i):W + min(0, -i)]; return o

KERN = {}
def seeds(W, H, X, Y, r, T, m=MG):
    """OpenStreetMap の横断歩道の近く（7 m まで）で、しまらしさの山をさがす。W: 白さ（r m の格子）"""
    TH, PP = np.arange(0, math.pi, math.radians(7.5)), (.95, 1.05, 1.16, 1.28, 1.42)
    if not KERN:
        for k, th in enumerate(TH): KERN[k] = (line(2.2, th, r), line(.34, th + math.pi / 2, r))
    out = []; q_ = int(round(11.5 / r)); pad = q_ + 2; Wp = cv2.copyMakeBorder(W, pad, pad, pad, pad, cv2.BORDER_CONSTANT); road = cv2.copyMakeBorder((H == 1).astype(np.float32), pad, pad, pad, pad, cv2.BORDER_CONSTANT); last = []
    for x0, y0 in T:
        if any(math.hypot(x0 - a, y0 - b) < 2.5 for a, b in last): continue
        last.append((x0, y0)); ci, cj = int(round((250 + m - (y0 + N_ - Y)) / r - .5)) + pad, int(round((x0 + E_ - X + m) / r - .5)) + pad; sl = np.s_[ci - q_:ci + q_ + 1, cj - q_:cj + q_ + 1]; w = Wp[sl]
        if w.shape != (2 * q_ + 1,) * 2 or road[sl].mean() < .02: continue
        best = np.zeros(w.shape, np.float32); ia = np.zeros(w.shape, np.int16)
        for kth, th in enumerate(TH):
            A = cv2.filter2D(cv2.filter2D(w, -1, KERN[kth][0]), -1, KERN[kth][1]); n = np.array([-math.sin(th), math.cos(th)])
            for kp, p in enumerate(PP):
                q = lambda e: shift(A, -n[0] * e * p / r, n[1] * e * p / r); h0, h2 = q(-1), q(1); l0, l1, l2, l3 = (q(e) for e in (-1.5, -.5, .5, 1.5)); m1 = (l1 + l2) * .5
                s = cv2.min((h0 + A + h2) / 3, cv2.min(cv2.min(h0, h2), A) + .22) - cv2.max(m1, (m1 + (l0 + l3) * .5) * .5) - .3 * cv2.absdiff(h0, h2); b = s > best; best = np.where(b, s, best); ia = np.where(b, np.int16(kth * 8 + kp), ia)
        best *= np.clip(road[sl] * 1.5, 0, 1); k = int(1.6 / r) | 1; pk = (best >= cv2.dilate(best, np.ones((k, k), np.uint8))) & (best > .17); i, j = np.nonzero(pk); dx, dy = (j - q_) * r, (q_ - i) * r; d = np.hypot(dx, dy); out += [(float(x0 + a), float(y0 + b), float(TH[ia[u, v] // 8]), float(PP[ia[u, v] % 8]), float(best[u, v]), float(e)) for a, b, u, v, e in zip(dx, dy, i, j, d) if e < 7]
    return out

def cut(W, x, y, th, U, V, X, Y, r, m=MG):
    """中心 (x, y)、しまの長い向き th の、まっすぐに直した絵。列 u = しまに直角、行 v = しまの向き"""
    t, n = np.array([math.cos(th), math.sin(th)]), np.array([-math.sin(th), math.cos(th)]); px = x + n[0] * U[None] + t[0] * V[:, None]; py = y + n[1] * U[None] + t[1] * V[:, None]; return cv2.remap(W, ((px + E_ - X + m) / r - .5).astype(np.float32), ((250 + m - (py + N_ - Y)) / r - .5).astype(np.float32), cv2.INTER_LINEAR)

def comb(p, U, P, w=WID):
    """列ごとの白さ p（U の刻み）に、間かく P のくしを当てる → (点, 位相)"""
    du = U[1] - U[0]; c = np.exp(2j * np.pi * U / P); z = (p * c.conj()).sum(); return abs(z) * du, float(np.angle(z) / (2 * np.pi) * P)

def rob(x, y):
    """外れた値に強い直線（ななめに切れた横断歩道、三角の横断歩道もある）"""
    x, y = np.float64(x), np.float64(y); n = len(x); L = [(0., float(np.median(y)))] + [((y[b] - y[a]) / (x[b] - x[a]), y[a] - x[a] * (y[b] - y[a]) / (x[b] - x[a])) for a in range(n) for b in range(a + 1, n) if abs(x[b] - x[a]) > .5]; c = [np.minimum(np.abs(y - k * x - m), .4).sum() + (.10 * abs(k) + (.15 if n > 3 else .30) * (abs(k) > .1)) + 9 * (abs(k) > 1.6) for k, m in L]; k, m = L[int(np.argmin(c))]; o = np.abs(y - k * x - m) < .25
    if o.sum() > 1: m += float(np.mean((y - k * x - m)[o]))
    return (lambda z: k * z + m), float(np.median(np.abs(y - k * x - m)))

def fit(W, s, X, Y, r):
    x, y, th, P, sc, near = s; U = np.arange(-11, 11.01, .05); V = np.arange(-4.5, 4.51, .10); best = None
    for d in np.radians(np.arange(-6, 6.1, 1.5)):                                              # 向き: 近くの 3 本がいちばんはっきり分かれるもの
        a = cut(W, x, y, th + d, U, V, X, Y, r); c = a[np.abs(V) < 1.2].mean(0); k = np.abs(U) < 3.2; g = np.gradient(cv2.GaussianBlur(c[None], (0, 0), 1.5)[0])[k]; q = float((g ** 2).sum())
        if best is None or q > best[0]: best = (q, th + d)
    th = best[1]; a = cut(W, x, y, th, U, V, X, Y, r)
    # 長さの向きの広がり: まん中の 3 本と間の差が続く所
    ker = int(round(WID / .05)); box = lambda q: cv2.blur(q, (ker, 1), borderType=cv2.BORDER_REPLICATE)
    def extent(a, cs):
        q = box(a); d = np.zeros(len(V)); n = 0
        for c, P_ in cs:
            i, l, h = (int(round((e - U[0]) / .05)) for e in (c, c - P_ / 2, c + P_ / 2))
            if l < 5 or h >= len(U) - 5: continue
            d += np.clip(q[:, i] - np.maximum(q[:, l], q[:, h]), -.5, 1.); n += 1
        return cv2.GaussianBlur((d / max(n, 1)).astype(np.float32)[:, None], (0, 0), 2.5)[:, 0]
    def run(d, t):
        i = int(np.argmin(np.abs(V))); i = max(range(max(0, i - 8), min(len(V), i + 9)), key=lambda k: d[k]); lo = hi = i
        while lo > 0 and d[max(0, lo - 5):lo].max() > t: lo -= 1                                # 50 cm までの切れ目はつなぐ
        while hi < len(V) - 1 and d[hi + 1:hi + 6].max() > t: hi += 1
        return lo, hi
    c0 = 0.; q = box(a[np.abs(V) < 1.2].mean(0)[None])[0]; k = np.abs(U) < P * .5; c0 = float(U[k][q[k].argmax()]); e = extent(a, [(c0 + j * P, P) for j in (-1, 0, 1)]); top = np.sort(e[np.abs(V) < 1.5])[-12:].mean()
    if top < .16: return None
    lo, hi = run(e, .5 * top)
    if hi - lo < 11: return None
    pr = a[lo + 2:hi - 1]; p = box(pr.mean(0)[None])[0]; p2 = np.sort(pr, 0)[len(pr) // 4:].mean(0); p = .5 * p + .5 * box(p2[None])[0]
    # 1 本ずつ外へたどる
    def step(c, P, side):
        out = []; miss = 0
        while abs(c) < 10.4:
            g = c + side * P; k = np.abs(U - g) < .16 * P + .04
            if not k.any(): break
            j = np.flatnonzero(k)[p[k].argmax()]; l, h = (int(np.clip(round((U[j] + e * P / 2 - U[0]) / .05), 0, len(U) - 1)) for e in (-1, 1)); v = p[j] - max(p[l], p[h]); v2 = p[j] - .5 * (p[l] + p[h])
            if v > .32 * T_ or v2 > .5 * T_: out += [(g_, 0.) for g_ in pend] if (pend := [c + side * P * (e + 1) for e in range(0)]) else []; out.append((float(U[j]), float(v2))); P = .8 * P + .2 * abs(U[j] - c) if miss == 0 else P; c = float(U[j]); miss = 0
            else:
                miss += 1; out.append((float(g), None)); c = float(g)
                if miss > 2: break
        while out and out[-1][1] is None: out.pop()
        return out, P
    i0 = int(round((c0 - U[0]) / .05)); hl = int(round(P / 2 / .05)); T_ = float(p[i0] - .5 * (p[max(0, i0 - hl)] + p[min(len(U) - 1, i0 + hl)]))
    if T_ < .16: return None
    r1, P1 = step(c0, P, 1); r2, P2 = step(c0, P, -1); S = [(c0, T_)] + r1 + r2; S.sort(); real = [q for q in S if q[1] is not None]
    if len(real) < 3 or len(real) < .6 * len(S): return None
    # 間かくを、全体でひとつの式（少しの伸び縮みだけ許す）に合わせる
    I = np.arange(len(S)); u = np.array([q[0] for q in S]); w = np.array([q[1] or 0. for q in S]); o = w > 0; co = np.polyfit(I[o], u[o], 1, w=np.minimum(w[o], .6)); e_ = u - np.polyval(co, I)
    if co[0] < .8 or co[0] > 1.62 or np.abs(e_[o]).mean() > .13: return None
    u = np.polyval(co, I) + np.where(o, np.clip(e_, -.10, .10), 0)
    # 幅（しまの山の、半分の高さの幅）
    raw = cv2.GaussianBlur(pr.mean(0)[None], (0, 0), 1.)[0]; ws = []
    for c, q in zip(u, w):
        if q < .5 * np.median(w[o]): continue
        i = int(round((c - U[0]) / .05)); h_ = int(round(co[0] / 2 / .05)); s_ = raw[max(0, i - h_):i + h_ + 1]
        if len(s_) > 8: t = .5 * (np.percentile(s_, 85) + np.percentile(s_, 12)); ws.append((s_ > t).sum() * .05)
    wd = float(np.clip(np.median(ws) if ws else WID, .42, min(.62, co[0] - .3)))
    # 両はし: 1 本ごとに測って、直線（ななめの横断歩道）に合わせる
    q = box(a); lo_, hi_, ii = [], [], []
    for c, v in zip(u, w):
        if v < .45 * T_: continue
        i, l, h = (int(np.clip(round((e - U[0]) / .05), 0, len(U) - 1)) for e in (c, c - co[0] / 2, c + co[0] / 2)); d = cv2.GaussianBlur((q[:, i] - np.maximum(q[:, l], q[:, h])).astype(np.float32)[:, None], (0, 0), 1.5)[:, 0]; t = .5 * np.median(d[lo + 3:hi - 2]) if hi - lo > 8 else .5 * T_; m_ = (lo + hi) // 2; a_, b_ = m_, m_
        while a_ > 0 and d[max(0, a_ - 5):a_].max() > t: a_ -= 1
        while b_ < len(V) - 1 and d[b_ + 1:b_ + 6].max() > t: b_ += 1
        if b_ - a_ > 12: lo_.append(V[a_] - .05); hi_.append(V[b_] + .05); ii.append(c)
    if len(ii) < 3: return None
    fa, ea = rob(ii, lo_); fb, eb = rob(ii, hi_); v0, v1 = fa(u), fb(u); L = float(np.median(v1 - v0))
    if not 1.7 < L < 9.2: return None
    z = dict(x=x, y=y, th=float(th), P=float(co[0]), w=wd, u=u, v0=v0, v1=v1, q=w, near=near, n=len(u)); z.update(judge(W, z, X, Y, r)); return z

def judge(W, z, X, Y, r):
    """決めた形を、絵 W で確かめる: しまの中 A と間 B の白さ、点 sc"""
    u, v0, v1, w = z['u'], z['v0'], z['v1'], z['w']; U = np.arange(u.min() - .5, u.max() + .51, .05); V = np.arange(v0.min() - .1, v1.max() + .11, .10); a = cut(W, z['x'], z['y'], z['th'], U, V, X, Y, r); on = np.zeros(a.shape, bool); gp = np.zeros(a.shape, bool); g = max(.04, (z['P'] - w) / 2 - .07)
    for c, l, h in zip(u, v0, v1): on[np.ix_((V > l + .15) & (V < h - .15), np.abs(U - c) < w / 2 - .07)] = True
    for c, l, h in zip((u[1:] + u[:-1]) / 2, (v0[1:] + v0[:-1]) / 2, (v1[1:] + v1[:-1]) / 2): gp[np.ix_((V > l + .15) & (V < h - .15), np.abs(U - c) < g)] = True
    if on.sum() < 9 or gp.sum() < 9: return dict(A=0., B=0., hit=0., gd=0., sc=0.)
    A, B = float(a[on].mean()), float(a[gp].mean()); hit = float((a[on] > .5 * (A + B)).mean()); gd = float((a[gp] < .5 * (A + B)).mean()); return dict(A=A, B=B, hit=hit, gd=gd, sc=(A - B) * (hit + gd - 1))

def bars(W, z, V, X, Y, r):
    """しま 1 本ごとの、長さの向きの白さ（まん中 - 両わきの間） → (本数, len(V))"""
    d = np.arange(-.15, .151, .05); f = lambda c: cut(W, z['x'], z['y'], z['th'], (c[:, None] + d).ravel(), V, X, Y, r).reshape(len(V), len(c), len(d)).mean(-1).T
    u = z['u']; return f(u) - np.maximum(f(u - z['P'] / 2), f(u + z['P'] / 2))

def finish(z, W2, W5, X, Y, r):
    """両はしの弱いしまを落とし、今の絵ではっきり見える所まで長さをのばして、はしの線を引き直す"""
    V = np.arange(-7., 7.01, .10); A = [bars(W, z, V, X, Y, r) for W in (W2, W5) if W is not None]; In = (V[None] > z['v0'][:, None] + .1) & (V[None] < z['v1'][:, None] - .1); T_ = [max(.08, float(np.median(a[In]))) for a in A]; sh = np.array([[(a[k][In[k]] > .45 * q).mean() if In[k].any() else 0 for k in range(z['n'])] for a, q in zip(A, T_)]); good = (sh.max(0) >= .5) & (sh[0] >= np.where(sh.max(0) > .7, .4, .5))
    if (sh[0] >= .5).mean() < .58: z['n'] = 0; return z                                        # 矢印や車線の線が、たまたま並んでいるだけの所
    f, l = 0, z['n'] - 1
    while l - f >= 3 and not good[f]: f += 1
    while l - f >= 3 and not good[l]: l -= 1
    for e in ('u', 'v0', 'v1', 'q'): z[e] = z[e][f:l + 1]
    z['n'] = l + 1 - f
    if z['n'] < 3: return z
    a = A[0][f:l + 1] / T_[0]; g = np.arange(.05, 2.6, .10)
    for key, sg in (('v0', -1), ('v1', 1)):
        m = np.median(np.clip([np.interp(z[key][k] + sg * g, V, a[k]) for k in range(z['n'])], -1, 1.2), 0); ok = m > .5; e = 0; best = 0.       # 半分以上のしまが続いている
        while e < len(g):
            if ok[e]: best = float(g[e]) + .05; e += 1; continue
            n = np.flatnonzero(ok[e:e + 10])
            if len(n) and ok[e + n[0]:e + n[0] + 4].mean() > .7: e += int(n[0])                  # 影などによる 1 m までの切れ目は、こえる
            else: break
        if best > .15: z[key] = z[key] + sg * best
    new = {}
    for key, sg in (('v0', -1), ('v1', 1)):                                                     # はし: 1 本ごとに、線のまわり ±90 cm で白さが変わる所。うすく続いている時は、長いほうをとる
        h = np.arange(-.9, 1.21, .10); F = []
        for t in (.5, .3):
            x, y = [], []
            for k in range(z['n']):
                q = np.convolve(np.interp(z[key][k] + sg * h, V, a[k]), [.25, .5, .25], 'same') > t; c = [abs((~q[:i]).sum() + q[i:].sum()) for i in range(len(h) + 1)]; i = int(np.argmin(c))
                if 0 < i < len(h) and c[i] < 6: x.append(z['u'][k]); y.append(z[key][k] + sg * (h[i] - .05))
            F.append(rob(x, y) if len(x) >= 3 else None)
        if F[0] and F[0][1] < .2: new[key] = F[0][0](z['u'])
        if F[1] and F[1][1] < .2:
            b = F[1][0](z['u']); c = new.get(key, z[key]); d = sg * (b - c)
            if .25 < d.mean() < 1.6 and np.mean([np.interp(np.linspace(c[k], b[k], 7)[1:-1], V, a[k]).mean() for k in range(z['n']) if d[k] > .2]) > .30: new[key] = np.where(d > 0, b, c)
    z.update(new); return z

def poly(z, g=0.):
    t, n = np.array([math.cos(z['th']), math.sin(z['th'])]), np.array([-math.sin(z['th']), math.cos(z['th'])]); c = np.array([z['x'], z['y']]); w = z['w'] / 2 + g; return [np.array([c + n * (u - w) + t * (a - g), c + n * (u + w) + t * (a - g), c + n * (u + w) + t * (b + g), c + n * (u - w) + t * (b + g)]) for u, a, b in zip(z['u'], z['v0'], z['v1'])]

def cell(X, Y, dbg=None, box=None):
    """box: (x0, y0, x1, y1)（L93）の中の横断歩道だけを調べる"""
    from shapely.geometry import Polygon, Point; from shapely.ops import unary_union; import trees as TR
    T = nodes(); b = box or (X - 6, Y - 6, X + 256, Y + 256); T = T[(T[:, 0] > b[0]) & (T[:, 0] < b[2]) & (T[:, 1] > b[1]) & (T[:, 1] < b[3])] - (E_, N_)
    if not len(T): return []
    G, H = picture(X, Y); r = 250 / 4096; small = lambda I, n, f: cv2.resize(I, (n, n), interpolation=f); n = int(round(G.shape[1] * r / R0)); r1 = G.shape[1] * r / n; h = small(H, n, cv2.INTER_NEAREST); S = seeds(white(small(G, n, cv2.INTER_AREA), h, r1), h, X, Y, r1, T)
    n2 = int(round(G.shape[1] * .8)); r2 = G.shape[1] * r / n2; H2 = small(H, n2, cv2.INTER_NEAREST); W2 = white(small(G, n2, cv2.INTER_AREA), H2, r2); A = TR.ortho('pcrs', X, Y, 12, .05)          # 今の地面の絵と、5 cm の航空写真（少し古いが、しまがはっきり写っている）
    W5 = white(small(A, n2, cv2.INTER_AREA), H2, r2) if A.any() else None
    if W5 is not None: S += [q for q in seeds(white(small(A, n, cv2.INTER_AREA), h, r1), h, X, Y, r1, T)]
    C = []; done = []
    for q in sorted(S, key=lambda q: -q[4]):
        if any(math.hypot(q[0] - e[0], q[1] - e[1]) < .8 and abs((q[2] - e[2] + math.pi / 2) % math.pi - math.pi / 2) < .3 for e in done): continue
        done.append(q)
        for k, W in enumerate((W2, W5)):
            z = fit(W, q, X, Y, r2) if W is not None else None
            if z is None: continue
            a = judge(W2, z, X, Y, r2); b = judge(W5, z, X, Y, r2) if W5 is not None else dict(sc=0.); z.update(a, s5=b['sc'], src=k); u, m = z['u'], (z['v0'] + z['v1']) / 2; t, nn = np.array([math.cos(z['th']), math.sin(z['th'])]), np.array([-math.sin(z['th']), math.cos(z['th'])]); p = np.array([z['x'], z['y']]) + u[:, None] * nn + m[:, None] * t; i, j = ((262 - (p[:, 1] + N_ - Y)) * 4).astype(int), ((p[:, 0] + E_ - X + 12) * 4).astype(int); ok = np.array([(H[max(0, a_ - 2):a_ + 3, max(0, b_ - 2):b_ + 3] == 1).mean() > .5 for a_, b_ in zip(i, j)])      # 車道の上のしまだけを残す
            if ok.sum() < 3: continue
            f, l = np.flatnonzero(ok)[[0, -1]]
            for e in ('u', 'v0', 'v1', 'q'): z[e] = z[e][f:l + 1]
            z['n'] = l + 1 - f; z.update({e: v for e, v in judge(W2, z, X, Y, r2).items()}); L = float(np.median(z['v1'] - z['v0'])); z['tot'] = (z['sc'] + .5 * max(0., z['s5'])) * math.sqrt(z['n'] * L)
            if dbg is not None: dbg.append((q, z))
            if (z['sc'] > (.20 if z['n'] > 3 else .30) or z['near'] < 7 and z['sc'] > .10 and z['s5'] > .34 and z['A'] - z['B'] > .11) and (z['near'] < 7 or z['n'] > 3 and L > 2.2 and z['sc'] > .34): C.append(z)
    Z = []; used = None
    for z in sorted(C, key=lambda z: -z['tot']):
        z = finish(z, W2, W5, X, Y, r2)
        if z['n'] < 3: continue
        o = unary_union([Polygon(p) for p in poly(z)]).convex_hull
        if used is not None and used.intersection(o).area > .15 * o.area: continue
        used = o.buffer(.3) if used is None else used.union(o.buffer(.3)); Z.append(z)
    out = []
    for z in Z:
        c = np.concatenate(poly(z)).mean(0)
        if not (X <= c[0] + E_ < X + 250 and Y <= c[1] + N_ < Y + 250): continue
        out.append(dict(c=[round(z['x'], 3), round(z['y'], 3)], a=round(z['th'], 5), w=round(z['w'], 3), s=[[round(float(u), 3), round(float(a), 3), round(float(b), 3), round(float(q), 2)] for u, a, b, q in zip(z['u'], z['v0'], z['v1'], z['q'])], k=[round(z['A'], 3), round(z['B'], 3), round(z['sc'], 3), round(z['s5'], 3), z['src']]))
    return out

def file(X, Y): return f'{OUT}/zebra/{X}_{Y}.json'
def fresh(X, Y): f, g = file(X, Y), f'{OUT}/gnd/{X}_{Y}.webp'; return os.path.exists(f) and (not os.path.exists(g) or os.path.getmtime(f) > os.path.getmtime(g))

def load(X, Y, by=None):
    """横断歩道の一覧。まだ調べていない升は、by の升（250 m）に近い所だけをその場で調べる"""
    k = (X, Y)
    if k not in _C:
        if fresh(X, Y): _C[k] = json.load(open(file(X, Y)))
        elif by is None: job(k); _C[k] = json.load(open(file(X, Y)))
        else: return cell(X, Y, box=(max(X - 1, by[0] - 9), max(Y - 1, by[1] - 9), min(X + 251, by[0] + 259), min(Y + 251, by[1] + 259))) if os.path.exists(f'{OUT}/gnd/{X}_{Y}.webp') else []
    return _C[k]

def _noise(n, m, c, g):
    """まだら模様（c 画素の大きさ、-1〜1 くらい）"""
    a = g.standard_normal((n // c + 3, m // c + 3)).astype(np.float32); return cv2.resize(a, (m, n), interpolation=cv2.INTER_CUBIC)

def paint(g, x0, y1):
    """仕上げの調子を付けた地面の絵 g（BGR 0〜255 の float、左上が (x0, y1)、1 辺 125 m）に、しまを描く"""
    N = g.shape[0]; r = 125 / N; X, Y = int((x0 + E_) // 250) * 250, int((y1 - 125 + N_) // 250) * 250; g = g.astype(np.float32); K = 4
    if ('p', X, Y) not in _C: _C['p', X, Y] = [z for a in (-250, 0, 250) for b in (-250, 0, 250) for z in (load(X, Y) if a == b == 0 else load(X + a, Y + b, (X, Y)))]
    for z in _C['p', X, Y]:
        q = dict(x=z['c'][0], y=z['c'][1], th=z['a'], w=z['w'], u=np.float64([e[0] for e in z['s']]), v0=np.float64([e[1] for e in z['s']]), v1=np.float64([e[2] for e in z['s']])); P = poly(q); A = np.concatenate(P); f = lambda p: np.c_[(p[:, 0] - x0) / r, (y1 - p[:, 1]) / r]; B = f(A); pad = 14; c0, r0 = np.floor(B.min(0)).astype(int) - pad; c1, r1 = np.ceil(B.max(0)).astype(int) + pad
        if c1 <= 0 or r1 <= 0 or c0 >= N or r0 >= N: continue
        h, w = r1 - r0, c1 - c0; M = np.zeros((h * K, w * K), np.uint8); D = np.zeros((h, w), np.uint8)
        for p in P: cv2.fillPoly(M, [np.round((f(p) - (c0, r0)) * K * 16).astype(np.int32)], 255, cv2.LINE_8, 4)
        cov = cv2.resize(M, (w, h), interpolation=cv2.INTER_AREA).astype(np.float32) / 255; U = cv2.convexHull(np.float32(f(A) - (c0, r0))); cv2.fillConvexPoly(D, np.round(U * 16).astype(np.int32), 255, cv2.LINE_8, 4); R = np.clip(1.25 - cv2.distanceTransform(255 - D, cv2.DIST_L2, 5) * r / .16, 0, 1)
        i0, i1, j0, j1 = max(0, r0), min(N, r1), max(0, c0), min(N, c1); sl = np.s_[i0 - r0:i1 - r0, j0 - c0:j1 - c0]; rng = np.random.default_rng(int(abs(q['x'] * 100)) * 7919 + int(abs(q['y'] * 100))); n1, n2, n3 = _noise(h, w, 2, rng), _noise(h, w, 5, rng), _noise(h, w, 16, rng); cov, R, n1, n2, n3 = (e[sl] for e in (cov, R, n1, n2, n3)); L = np.log(g[i0:i1, j0:j1] + 6)
        if L.shape[0] < 3 or L.shape[1] < 3: continue
        away = (cv2.dilate((cov > .02).astype(np.uint8), np.ones((5, 5), np.uint8)) == 0) & (R > .2)
        if away.sum() < 30: continue
        md = np.median(L[away], 0); wt = (away * np.exp(-(np.clip(L.mean(-1) - md.mean() - .03, 0, None) / .10) ** 2)).astype(np.float32); gb = lambda e: cv2.GaussianBlur(e, (0, 0), .45 / r); k = gb(wt); base = (gb(L * wt[..., None]) + md * .02) / (k + .02)[..., None]; rest = L - base; dd = rest.mean(-1, keepdims=True); rest = rest + np.clip(dd, -.14, .05) - dd; rest *= (1 - cv2.GaussianBlur((~away & (R > .2)).astype(np.float32), (0, 0), 1.)[..., None]); road = base + rest + (.022 * n1 * (1 - away))[..., None]
        ct = np.clip(z['k'][0] - z['k'][1], .25, .62); amp = .58 + .16 * (ct - .25) / .37; wear = amp - .035 * np.abs(n1) - .05 * np.clip(n2 - .5, 0, 2) - .05 * np.clip(n3 - .2, 0, 2); wear -= .16 * np.clip(n2 * .6 + n1 * .5 - 1.25, 0, 1); lum = md.mean() + .5 * (base.mean(-1) - md.mean()); wh = np.stack([lum + wear - .030, lum + wear, lum + wear + .026], -1); wh = .82 * wh + .18 * (base + wear[..., None]); new = np.log((np.exp(road) * (1 - cov[..., None]) + np.exp(wh) * cov[..., None])); g[i0:i1, j0:j1] = np.exp(L + (new - L) * R[..., None]) - 6
    return np.clip(g, 0, 255)

def job(a):
    X, Y = a; f = file(X, Y)
    if fresh(X, Y): return
    os.makedirs(f'{OUT}/zebra', exist_ok=True); t = time.time(); z = cell(X, Y); w = f'{f}.{os.getpid()}'; json.dump(z, open(w, 'w')); os.replace(w, f); print(X, Y, len(z), 'zebras', round(time.time() - t, 1), 's', flush=True)

if __name__ == '__main__':
    from multiprocessing import Pool
    A = [tuple(map(int, a.split(','))) for a in sys.argv[2:]]
    if int(sys.argv[1]) < 2: [job(a) for a in A]
    else:
        with Pool(int(sys.argv[1])) as p: p.map(job, A, chunksize=1)
