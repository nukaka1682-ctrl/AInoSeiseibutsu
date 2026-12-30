"""低い胸壁・塀（bas = 低い）の写真の仕上げ。pack.py から使う。
写真の中で、壁の上の端と足もとの線を見つけてまっすぐな帯に直し、写っていない所・人や柱や影の所だけを、同じ壁のきれいな所の折り返しで埋める（同じ高さの段どうし、明るさをそろえて）。
写真のない低い壁には、近くの同じ高さの壁の、いちばん長くきれいな所を敷く（lend）。"""
import math, numpy as np, cv2, shapely.affinity
from common import *
import facades as F
PD = 48.                                                                       # 絵の細かさ（px/m）
DBG = None
NB = 9                                                                         # 高さの段の数

def front_z(c, n=None):
    """壁の 0.6〜1.45 m 前の地面の高さを、壁にそって並べた物。測れない所は両どなりから。→ (横, 高さ) か None"""
    import pack as PK
    n = n or max(3, int(c['len'] / 1.5)); s = np.linspace(.03, .97, n) * c['len']; Q, M = F.chart_points(c, s, np.zeros(n)); Z = []
    for d in (.6, 1.45):
        e, m = E0 + Q[:, 0] + M[:, 0] * d, N0 + Q[:, 1] + M[:, 1] * d; z = ground_at(e, m); t = PK.deck_at(e, m); Z.append(np.fmax(z, np.where(t < c['z1'] + H0 - .35, t, np.nan)))
    z = np.where(np.isfinite(Z[0]) & (Z[0] < c['z1'] + H0 - .3), Z[0], Z[1]); ok = np.isfinite(z)
    return None if not ok.any() else (s, np.interp(s, s[ok], z[ok]) - H0)

def frame(c, W):
    """絵の枠: (上の高さ, 下の高さ, 行, 列, 列ごとの上の端の行, 足もとの行) か None"""
    import pack as PK
    zt = c['z1'] + .05; g = front_z(c); V = [np.asarray(p.exterior.coords) for k in c['walls'] for p in PK.polys(shapely.affinity.translate(W[k]['vis'], PK.to_local(W[k]), 0))]
    if not V: return None
    zb = max((float(g[1].min()) if g else min(float(v[:, 1].min()) for v in V)) - .25, zt - 4.2); h, w = int(round((zt - zb) * PD)), max(8, int(round(c['len'] * PD)))
    if h < 14: return None
    m = np.zeros((h, w), np.uint8)
    for v in V: cv2.fillPoly(m, [np.round(np.c_[v[:, 0] * PD, (zt - v[:, 1]) * PD]).astype(np.int32)], 1)
    on = m.any(0); x = np.arange(w)
    if not on.any(): return None
    a, b = np.interp(x, x[on], m.argmax(0)[on].astype(float)), np.interp(x, x[on], (h - m[::-1].argmax(0))[on].astype(float)); b = np.minimum(b, (zt - np.interp(x / PD, *g)) * PD) if g else b
    return zt, zb, h, w, a, np.clip(np.maximum(b, a + 6), 0, h)

def band(A, a, f, N, m0=0, m1=0):
    """上の端 a から足もと f までを N 行にのばした帯（外側へ m0・m1 行）"""
    j = np.arange(-m0, N + m1, dtype=np.float32)[:, None]; a, f = np.float32(a)[None], np.float32(f)[None]; y = np.where(j < 0, a + j, np.where(j > N, f + j - N, a + (f - a) * j / N)); return cv2.remap(A, np.broadcast_to(np.arange(A.shape[1], dtype=np.float32), y.shape).copy(), y.astype(np.float32), cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)

def align(A, K, a, f):
    """写真の中の本当の上の端・足もとと、模型の線とのずれ（列ごと、行の数）"""
    w = A.shape[1]; N = max(12, int(np.median(f - a))); m = int(.5 * PD); lab = cv2.cvtColor(cv2.blur(band(A, a, f, N, m, m), (5, 3)), cv2.COLOR_BGR2LAB).astype(np.float32) * np.float32([.7, 1.3, 1.3]); k = band(K, a, f, N, m, m) > .5; lab[~k] = np.nan; cx = np.arange(0, w + 1, .6 * PD); hw = int(1.3 * PD); o = np.full((len(cx), 2), np.nan)
    import warnings; warnings.simplefilter('ignore', RuntimeWarning)
    for i, x in enumerate(cx):
        x0, x1 = max(0, int(x) - hw), min(w, int(x) + hw); q = lab[:, x0:x1]; ok = k[:, x0:x1].mean(1) > .35; P = np.nanmedian(q, 1); P[~ok] = np.nan; d = np.full(len(P), 0.)
        for j in range(5, len(P) - 5): u, v = P[j - 5:j], P[j:j + 5]; d[j] = np.linalg.norm(np.nanmean(u, 0) - np.nanmean(v, 0)) if np.isfinite(u[:, 0]).sum() > 2 and np.isfinite(v[:, 0]).sum() > 2 else 0.
        r = np.arange(len(P)) - m
        for n, (z, s, lim) in enumerate(((0, .09, .22), (N, .15, .36))): g = np.where(np.abs(r - z) < lim * PD, d * np.exp(-.5 * ((r - z) / (s * PD)) ** 2), 0); j = int(g.argmax()); o[i, n] = r[j] - z if g[j] > 5.5 else np.nan
    out = []
    for n in (0, 1):
        v = o[:, n]; ok = np.isfinite(v)
        if ok.sum() < 1: out.append(np.zeros(w)); continue
        v = np.interp(cx, cx[ok], v[ok]); p = np.pad(v, 3, mode='edge'); v = np.median(np.lib.stride_tricks.sliding_window_view(p, 7), 1); v = np.convolve(np.pad(v, 1, mode='edge'), [.25, .5, .25], 'valid'); out.append(np.interp(np.arange(w), cx, v))
    return out

def _cells(R, k, bx, by):
    """区切りごとの平均（写っている画素だけ）と、写っている割合"""
    h, w = k.shape; ny, nx = NB, max(1, w // bx); f = lambda q: cv2.resize(q, (nx, ny), interpolation=cv2.INTER_AREA); s = f(k.astype(np.float32)); m = f(R * k[..., None].astype(np.float32)) / np.maximum(s, 1e-3)[..., None]; m[s < .4] = np.nan; return m, s

def _med(m, r):
    """となりどうし ±r 区切りの中央の値。何もない所は、いちばん近い所から"""
    import warnings; warnings.simplefilter('ignore', RuntimeWarning); p = np.pad(m, ((0, 0), (r, r), (0, 0)), constant_values=np.nan); v = np.nanmedian(np.lib.stride_tricks.sliding_window_view(p, 2 * r + 1, axis=1), -1); x = np.arange(m.shape[1])
    for i in range(len(v)):
        ok = np.isfinite(v[i, :, 0])
        if ok.any(): v[i] = np.stack([np.interp(x, x[ok], v[i, ok, j]) for j in range(v.shape[2])], 1)
    for j in range(v.shape[2]):                                                                 # 段ごと何もない時は、となりの段
        q = np.isfinite(v[:, 0, j])
        if q.any(): v[~q, :, j] = v[np.array([np.flatnonzero(q)[np.argmin(np.abs(np.flatnonzero(q) - i))] for i in np.flatnonzero(~q)], int), :, j] if (~q).any() else v[~q, :, j]
    return v

def finish(c, W, r):
    """胸壁の写真の仕上げ → r（fin=True、run = きれいな区間、cl = いちばん長いきれいな区間 m、strip = まっすぐにした帯）か None"""
    import pack as PK
    if not r or 'b' not in r or r['q'] is None or r['q'] < .43 or r.get('fin') or c['len'] < .8: return None
    E = frame(c, W)
    if E is None: return None
    zt, zb, h, w, a, f = E; covs = [cv2.imdecode(np.frombuffer(b['cov'], np.uint8), 0) for b in r['b']]; ims = PK.toned(dict(r, b=[dict(b) for b in r['b']])); A = np.zeros((h, w, 3), np.uint8); K = np.zeros((h, w), np.float32); z = zt - (np.arange(h) + .5) / PD
    for b, im, cv in zip(r['b'], ims, covs):
        y = np.flatnonzero((z <= b['zt']) & (z > b['zb']))
        if not len(y): continue
        for q, o in ((im, A), (cv, K)): sx, sy = np.meshgrid(((np.arange(w) + .5) / w * q.shape[1] - .5).astype(np.float32), ((b['zt'] - z[y]) / (b['zt'] - b['zb']) * q.shape[0] - .5).astype(np.float32)); v = cv2.remap(cv2.GaussianBlur(q, (0, 0), .42 * q.shape[1] / w) if q.shape[1] > 1.3 * w else q, sx, sy, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE); o[y] = v if q is im else v / 255.
    up, dn = align(A, K, a, f); a2, f2 = a + up + 1.5, f + dn - 3.; f2 = np.maximum(f2, a2 + 6); N = max(8, int(round(np.median(f - a)))); R = band(A, a2, f2, N); k = band(K, a2, f2, N) > .55
    if k.mean() < .12 or k.sum() < .5 * PD * PD * .4: return None
    # 写っていても、壁ではない所: まわり ±2.6 m の同じ高さの段の色と大きくちがう区切り。影・柱・人・草
    lab = cv2.cvtColor(cv2.blur(R, (3, 3)), cv2.COLOR_BGR2LAB).astype(np.float32) * np.float32([.8, 1.5, 1.5]); bx = max(3, int(.13 * PD)); m, s = _cells(lab, k, bx, 0); r_ = max(3, int(2.6 * PD / bx)); md = _med(m, r_); gm = np.nanmedian(m.reshape(NB, -1, 3), 1)[:, None]; dv = np.linalg.norm(m - md, axis=-1); dg = np.linalg.norm(m - gm, axis=-1); bad = np.nan_to_num((dv > 25) | (dg > 42), nan=0).astype(np.uint8); n_ = cv2.connectedComponentsWithStats(bad, connectivity=4); keep = np.zeros(n_[0], np.uint8)
    for i in range(1, n_[0]): keep[i] = n_[2][i, 4] > 2 or np.nanmax(np.where(n_[1] == i, dv, 0)) > 34
    bad = cv2.dilate(keep[n_[1]], np.ones((3, 3), np.uint8)); B = cv2.resize(bad, (w, N), interpolation=cv2.INTER_NEAREST) > 0; G = cv2.erode((k & ~B).astype(np.uint8), np.ones((3, 5), np.uint8), borderValue=1) > 0; G[:, _bars(lab)] = False
    if DBG is not None: DBG.append((R, k, B, G, dv, dg))
    def runs(t):
        ok = cv2.morphologyEx((G.mean(0) > t).astype(np.uint8)[None], cv2.MORPH_CLOSE, np.ones((1, 5), np.uint8))[0]; e = np.flatnonzero(np.diff(np.r_[0, ok, 0])); return [(int(p), int(q)) for p, q in zip(e[::2], e[1::2]) if q - p >= min(1.1 * PD, .4 * w)]
    run = runs(.93); lg = np.log(R.astype(np.float32) + 6); q, _ = _cells(lg, G, bx, 0); q = cv2.resize(_med(q, r_).astype(np.float32), (w, N), interpolation=cv2.INTER_LINEAR); M = cv2.GaussianBlur(G.astype(np.float32), (0, 0), 2.5); M = np.clip(M * 2 - 1, 0, 1)[..., None]; S = R; few = not run or sum(q_ - p for p, q_ in run) < max(min(1.3 * PD, .4 * w), .05 * w)
    if few:                                                                                     # 上から下まで写っている列がない: 高さの段ごとに、写っている所から埋める
        if G.mean() < .45: return None
        S = R.copy()
        for b0, b1 in zip(np.linspace(0, N, NB + 1).astype(int)[:-1], np.linspace(0, N, NB + 1).astype(int)[1:]):
            if b1 <= b0: continue
            v = (G[b0:b1].mean(0) > .97).astype(np.uint8); e = np.flatnonzero(np.diff(np.r_[0, v, 0])); g = [(int(p), int(u)) for p, u in zip(e[::2], e[1::2]) if u - p >= min(.4 * PD, .3 * w)]
            if not g: return None
            src, _ = tiles_(g, w); fill = np.exp(lg[b0:b1][:, src] + q[b0:b1] - q[b0:b1][:, src]) - 6; S[b0:b1] = np.clip(R[b0:b1] * M[b0:b1] + fill * (1 - M[b0:b1]), 0, 255).astype(np.uint8)
        run = runs(.62)
        if not run: return None
    for t in (.93, .62)[few:]:                                                                  # 1 回目: 全部写っている列から埋める。2 回目: 埋めた列も写し元にして、くり返しを長くする
        run = runs(t) or run; src, _ = tiles_(run, w); u = src != np.arange(w); g = np.log(S.astype(np.float32) + 6); fill = np.exp(g[:, src] + q - q[:, src]) - 6; o = np.clip(R * M + fill * (1 - M), 0, 255).astype(np.uint8); S = np.where(u[None, :, None] | (t > .9), o, S)
    return dict(place(S, E, r), q0=r['q'], run=run, cl=max(q - p for p, q in run) / PD, strip=S)

def tiles_(run, w):
    """きれいな区間でない列に、どの列を写すか（近い区間の折り返し。短い区間はさける）"""
    x = np.arange(w)[:, None]; r = np.array(run); m = (r[:, 1] - r[:, 0])[None]; d = np.maximum(np.maximum(r[None, :, 0] - x, x - r[None, :, 1] + 1), 0); own = np.where(d == 0, -1e9, d + 4. * PD * PD / m).argmin(1); x = x[:, 0]; p, q = r[own, 0], r[own, 1]; m = q - p; left = x < p; d = np.where(left, p - x, x - q + 1); k = np.mod(d - 1, 2 * m); k = np.where(k < m, k, 2 * m - 1 - k); return np.where((x >= p) & (x < q), x, np.where(left, p + k, q - 1 - k)), own

def _bars(lab):
    """壁の前の細い縦の棒（杭・標識の柱）の列: 高さの 3 つの段のうち 2 つ以上で、両どなりと同じ向きに色がちがう"""
    N, w = lab.shape[:2]; k = int(.45 * PD) | 1; O = []
    if w < 3 * k: return np.zeros(w, bool)
    for u, v in ((.08, .38), (.38, .66), (.66, .94)): m = lab[int(u * N):max(int(u * N) + 1, int(v * N))].mean(0); p = np.pad(m, ((k, k), (0, 0)), mode='reflect'); md = np.median(np.lib.stride_tricks.sliding_window_view(p, 2 * k + 1, axis=0), -1); O.append(m - md)
    O = np.array(O); f = np.linalg.norm(O, axis=-1) > 10; z = np.zeros(w, bool)
    for i, j in ((0, 1), (1, 2), (0, 2)): z |= f[i] & f[j] & ((O[i] * O[j]).sum(-1) > 0)
    return cv2.dilate(z.astype(np.uint8)[None], np.ones((1, 5), np.uint8))[0] > 0

def place(S, E, r, D=PD):
    """帯 S を、絵の枠 E の上の端と足もとの間にはる → r"""
    zt, zb, h, w, a, f = E; N = len(S); y = np.arange(h, dtype=np.float32)[:, None]; t = (y - np.float32(a)) / np.float32(np.maximum(f - a, 4)) * N; t = np.where(t > N - 1, np.maximum(2 * (N - 1) - t, .55 * N), t); t = np.clip(t, 0, N - 1).astype(np.float32); o = cv2.remap(S, np.broadcast_to(np.arange(w, dtype=np.float32), t.shape).copy(), t, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
    if D < PD: o = cv2.resize(o, (max(8, int(round(w * D / PD))), max(8, int(round(h * D / PD)))), interpolation=cv2.INTER_AREA)
    return dict(r, b=[dict(im=cv2.imencode('.png', o)[1].tobytes(), cov=cv2.imencode('.png', np.full((4, 4), 255, np.uint8))[1].tobytes(), zt=zt, zb=zb, D=D)], fin=True, miss=0., q=1., half=None)

def lend(c, W, d):
    """写真のない低い胸壁に、近くの同じ種類の胸壁 d の、いちばん長くきれいな区間を折り返して敷く"""
    E = frame(c, W)
    if E is None: return None
    zt, zb, h, w, a, f = E; S = d['strip']; x0, x1 = max(d['run'], key=lambda q: q[1] - q[0]); m = x1 - x0; k = np.mod(np.arange(w) + int(c['z0'] * 97) % m, 2 * m); s = x0 + np.where(k < m, k, 2 * m - 1 - k); N, M = len(S), max(8, int(round(np.median(f - a)))); y = np.arange(M)
    if not .8 < M / N < 1.25: lo, hi = int(.38 * N), max(int(.93 * N), int(.38 * N) + 2); q = hi - lo; v = np.mod(y - lo, 2 * q); y = np.where(y < hi, y, lo + np.where(v < q, v, 2 * q - 1 - v))          # 高さがちがう時は、上から同じ大きさで敷き、足りない分は下の方をくり返す
    else: y = np.clip((y * N / M).astype(int), 0, N - 1)
    return place(S[np.clip(y, 0, N - 1)][:, s], E, d, 32.)

def donor(q):
    """よその壁に貸してよいか: 草や水の緑・青い板などでなく、長さにそって色がそろっている物だけ"""
    if q['cl'] < 2.2 or len(q['strip']) < 20 or q.get('q0', 1.) < .55: return False
    x0, x1 = max(q['run'], key=lambda v: v[1] - v[0]); S = cv2.cvtColor(q['strip'][:, x0:x1], cv2.COLOR_BGR2LAB).astype(np.float32); lo = S[int(.3 * len(S)):]; L, a, b = lo.reshape(-1, 3).mean(0); m = cv2.resize(S, (max(2, (x1 - x0) // 14), 6), interpolation=cv2.INTER_AREA); v = np.linalg.norm((m - np.median(m, 1, keepdims=True)) * [.8, 1.5, 1.5], axis=-1); return a > 127.5 and b > 126 and L > 45 and float(np.percentile(v, 90)) < 16

def pick(m, u, D):
    """場所 m・高さ u の壁に貸す物。D: [(場所, 高さ, 仕上げ)] → 番号か None"""
    v = [(math.dist(m, d[0]) + 25 * abs(d[1] - u) - 2 * min(d[2]['cl'], 6), j) for j, d in enumerate(D) if math.dist(m, d[0]) < 70]; return min(v)[1] if v else None
