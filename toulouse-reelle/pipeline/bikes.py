"""止めてある自転車・バイクの列を、360° 写真から見つける。

写真の領域（17 バイク、18 自転車）の下のはし = いちばん手前の車輪が地面に触れる所。これを地面に落とすと、列の道側の線になる。
何枚もの写真で同じ所に出る線だけを残し（走っている自転車は場所が変わるので残らない）、市の公式の位置（貸し自転車の駅・駐輪場・バイク置き場）と合わせる。
  touch(V, 範囲) → 接地点 / rows(...) → 列
"""
import os, sys, json, numpy as np, cv2
from common import *
import facades as F, panolib as PL
from scipy.ndimage import map_coordinates
from scipy.spatial import cKDTree

def touch(V, bx, rmax=13.):
    """写真に写った自転車・バイクの、手前の接地点 (n, 7): x, y（原点 E0, N0）、カメラへの向き x, y、距離、種類 (17/18)、写真の番号"""
    x0, y0, x1, y1 = bx; g = F.fill_nan(ras_window('gnd', x0 - 16, y0 - 16, x1 + 16, y1 + 16)).astype(np.float32); gz = lambda x, y: map_coordinates(g, [(y1 + 16 - N0 - y) / .5 - .5, (x + E0 - x0 + 16) / .5 - .5], order=1, mode='nearest') - H0; W = PL.SEG_W; O = []
    for j in range(len(V.C)):
        c = V.C[j]
        if not (x0 - rmax < c[0] + E0 < x1 + rmax and y0 - rmax < c[1] + N0 < y1 + rmax): continue
        a = V.seg(j); m = (a == 17) | (a == 18)
        if not m.any(): continue
        gr = np.isin(a, (0, 1, 9)); lo = m[:-4] & ~m[1:-3] & (gr[2:-2] | gr[3:-1]) & (gr[3:-1] | gr[4:]); r, q = np.nonzero(lo); k = a[r, q]; run = m[np.maximum(r - 6, 0), q] & m[np.maximum(r - 3, 0), q]; r, q, k = r[run], q[run], k[run]; tp = np.maximum.accumulate(np.where(m, -1, np.arange(m.shape[0])[:, None]), axis=0)[r, q]; run = (tp >= 0) & (a[np.maximum(tp, 0), q] != 12); r, q, k = r[run], q[run], k[run]
        if not len(r): continue
        lon, lat = (q + .5) / W * 2 * np.pi - np.pi, np.pi / 2 - (r + 1.) / (W / 2) * np.pi; d = np.stack([np.sin(lon) * np.cos(lat), np.cos(lon) * np.cos(lat), np.sin(lat)], 1) @ V.R[j].T; s = d[:, 2] < -.12; d, k = d[s], k[s]
        if not len(d): continue
        t = (c[2] - (gz(c[:1], c[1:2])[0])) / -d[:, 2]
        for _ in range(4): t = (c[2] - gz(c[0] + d[:, 0] * t, c[1] + d[:, 1] * t)) / -d[:, 2]
        h = np.hypot(d[:, 0], d[:, 1]) * t; s = (h > 1.2) & (h < rmax); u = d[s, :2] / np.hypot(d[s, 0], d[s, 1])[:, None]; O.append(np.c_[c[0] + d[s, 0] * t[s], c[1] + d[s, 1] * t[s], -u, h[s], k[s], np.full(s.sum(), j)])
    return np.concatenate(O) if O else np.zeros((0, 7))

def rows(P, bw=.4):
    """接地点 → 列 [dict(a, b: 線の両はし（奥が線の左）, n 写真の数, moto バイクの割合, fill 埋まり方)]"""
    if len(P) < 8: return []
    c = np.floor(P[:, :2] / .25).astype(int); key = c[:, 0] * 100003 + c[:, 1]; u, iv = np.unique(key, return_inverse=True); w = 1 / (1 + (P[:, 4] / 5) ** 2); pr = np.unique(np.c_[iv, P[:, 6]], axis=0); npa = np.bincount(pr[:, 0].astype(int), minlength=len(u)); ctr = np.c_[np.bincount(iv, P[:, 0]), np.bincount(iv, P[:, 1])] / np.bincount(iv)[:, None]
    T = cKDTree(ctr); nb = T.query_ball_point(ctr, .45); sup = np.array([len(set(pr[np.isin(pr[:, 0], q), 1])) if len(q) < 30 else 9 for q in nb]); lab = np.full(len(u), -1); n = 0          # 2 枚以上の写真で出た所
    good = sup >= 2
    for i in np.nonzero(good)[0]:
        if lab[i] >= 0: continue
        st = [i]; lab[i] = n
        while st:
            for j in T.query_ball_point(ctr[st.pop()], 1.15):
                if good[j] and lab[j] < 0: lab[j] = n; st.append(j)
        n += 1
    L = lab[iv]; O = []; th = np.radians(np.arange(0, 180, 3.))
    for k in range(n):
        Q = P[L == k]
        for _ in range(4):
            if len(Q) < 8: break
            best = None; m = Q[:, :2].mean(0); cam = Q[:, 2:4].mean(0)
            for t in th:
                e = np.array([np.cos(t), np.sin(t)]); v = np.array([e[1], -e[0]]); v = v if v @ cam > 0 else -v; s = (Q[:, :2] - m) @ e; o = (Q[:, :2] - m) @ v; b = np.floor((s - s.min()) / bw).astype(int); nb_ = b.max() + 1; od = np.lexsort((o, b)); cnt = np.bincount(b, minlength=nb_); end = np.cumsum(cnt); f = np.full(nb_, np.nan)
                h = cnt > 0; idx = np.maximum(end - 1 - np.minimum(cnt // 12, 3), end - cnt); f[h] = o[od][idx[h]]; med = np.nanmedian(f); ok = np.abs(f - med) < .30; ok &= h
                for _r in range(2): med = np.median(f[ok]) if ok.any() else med; ok = h & (np.abs(f - med) < .28)
                # いちばん長く続く所
                i = np.nonzero(ok)[0]
                if not len(i): continue
                br = np.nonzero(np.diff(i) > int(1.5 / bw))[0]; seg = np.split(i, br + 1); g = max(seg, key=len); front = ((o > med + .45) & (b >= g[0]) & (b <= g[-1])).mean(); sc = len(g) - 1.0 * len(g) * front * 3 - .25 * np.abs(f[g] - med).mean() / .1
                if best is None or sc > best[0]: best = (sc, e, v, med, s.min() + g[0] * bw, s.min() + (g[-1] + 1) * bw, len(g) / (g[-1] - g[0] + 1), m)
            if best is None or best[5] - best[4] < .75: break
            sc, e, v, med, s0, s1, fill, m = best; s = (Q[:, :2] - m) @ e; o = (Q[:, :2] - m) @ v; inl = (s > s0 - .2) & (s < s1 + .2) & (o < med + .5) & (o > med - 2.3); q = Q[inl]; near = q[np.abs((q[:, :2] - m) @ v - med) < .4]
            if len(near) >= 6 and len(np.unique(near[:, 6])) >= 2:
                A, B = m + e * s0 + v * med, m + e * s1 + v * med; A, B = (A, B) if e[0] * -v[1] - e[1] * -v[0] > 0 else (B, A); O.append(dict(a=A, b=B, n=len(np.unique(near[:, 6])), moto=float(np.average(q[:, 5] == 17, weights=1 / (1 + (q[:, 4] / 5) ** 2))), fill=fill, q=q[:, [0, 1, 5]]))
            Q = Q[~inl]
    return O

def merge(R):
    """同じ線の上に並ぶ短い列をつなぐ"""
    R = list(R); go = True
    while go:
        go = False
        for i in range(len(R)):
            for j in range(i + 1, len(R)):
                A, B = R[i], R[j]
                if (A['moto'] > .5) != (B['moto'] > .5): continue
                ea, eb = A['b'] - A['a'], B['b'] - B['a']; la, lb = np.hypot(*ea), np.hypot(*eb)
                if lb > la: A, B, ea, eb, la, lb = B, A, eb, ea, lb, la
                ua, ub = ea / la, eb / lb; mb = (B['a'] + B['b']) / 2 - A['a']; off = abs(mb[0] * ua[1] - mb[1] * ua[0]); s = sorted([(B['a'] - A['a']) @ ua, (B['b'] - A['a']) @ ua]); gap = max(s[0] - la, -s[1], 0)
                if off > (.75 if lb > 1.2 else .55) or gap > min(4.5, 1.2 + .6 * (la + lb)) or ua @ ub < np.cos(np.radians(16 if lb > 2.5 else 40)): continue
                q = np.concatenate([A['q'], B['q']]); w = la + lb; f = (A['fill'] * la + B['fill'] * lb) / max(w + gap, 1e-6); a_, b_ = A['a'] + ua * min(0, s[0]), A['a'] + ua * max(la, s[1]); R[i] = dict(a=a_, b=b_, n=max(A['n'], B['n']), moto=(A['moto'] * la + B['moto'] * lb) / w, fill=f, q=q); R.pop(j); go = True; break
            if go: break
    return R

_O = None
def official():
    """市の公式の位置 (n, 4): x, y [L93], 台数, 種類（0 貸し自転車の駅、1 駐輪の柵、2 バイク置き場）"""
    global _O
    if _O is None:
        _O = []
        for k, (n, f) in enumerate((('velotoulouse-localisation-et-caracteristique-des-stations', 'capacity'), ('stationnement-velo', 'nb_places'), ('stationnement-des-deux-roues-motorises', 'nb_places'))):
            J = json.load(open(f'{RAW}/vec/city_{n}.json')); J = J['features'] if 'features' in J else J
            for q in J:
                if q['geometry']: c = np.float64(q['geometry']['coordinates']).reshape(-1)[:2]; e = to_l93(c[0], c[1]); _O.append((e[0], e[1], float(q['properties'].get(f) or 0), k))
        _O = np.float64(_O)
    return _O

def lrow(P, h, x, y, L, R=9., cam=None):
    """写真のない所で、点群から長さ L の列を探す: ハンドルの高さの点が続き、その上に物がない帯。(両はし, 埋まり方) か None。奥は cam（道）と反対の側"""
    k = (np.abs(P[:, 0] - x) < R + L / 2) & (np.abs(P[:, 1] - y) < R + L / 2) & (h > .12); p, z = P[k, :2] - (x, y), h[k]; lo = (z > .3) & (z < 1.3); hi = z > 1.55
    if lo.sum() < 6 * L: return None
    best = None; n = max(2, int(round(L / .5)))
    for t in np.radians(np.arange(0, 180, 4.)):
        e = np.array([np.cos(t), np.sin(t)]); u, v = p @ e, p @ np.array([-e[1], e[0]]); U = np.arange(-(R + L / 2), R + L / 2 + .5, .5); W = np.arange(-R - 1, R + 1.2, .3); A = np.histogram2d(v[lo], u[lo], [W, U])[0]; H = np.histogram2d(v[hi], u[hi], [W, U])[0]; A = A[:-3] + A[1:-2] + A[2:-1] + A[3:]; H = H[:-3] + H[1:-2] + H[2:-1] + H[3:]; ok = (A >= 3) * 1. - 1.6 * (H > 1); c = np.cumsum(np.c_[np.zeros(len(ok)), ok], 1); s = c[:, n:] - c[:, :-n]; q = s / n - .025 * np.hypot((W[:-4] + .6)[:, None], ((U[:-1][:s.shape[1]] if s.shape[1] <= len(U) - 1 else U[:s.shape[1]]) + L / 2)[None]); i, j = np.unravel_index(q.argmax(), q.shape)
        if best is None or q[i, j] > best[0]: best = (q[i, j], e, W[i] + .6, U[j], s[i, j] / n)
    if best is None or best[4] < .62: return None
    _, e, w, u0, f = best; nrm = np.array([-e[1], e[0]]); a, b = e * u0 + nrm * w, e * (u0 + L) + nrm * w
    if cam is not None and nrm @ (np.asarray(cam) - (x, y)) > 0: a, b, nrm = b, a, -nrm
    return a - nrm * .87 + (x - E0, y - N0), b - nrm * .87 + (x - E0, y - N0), f

def place(X, Y, V, P, h, free, road):
    """セルの二輪を並べる → [種類, x, y（L93）, 前の向き（真北から時計まわり）]。free(x, y) = 建物でない所、road(x, y) = いちばん近い道の点"""
    m = 26; bx = (X - m, Y - m, X + 250 + m, Y + 250 + m); T = touch(V, bx) if V is not None else np.zeros((0, 7)); R = merge(rows(T)); O = official(); O = O[(O[:, 0] > bx[0]) & (O[:, 0] < bx[2]) & (O[:, 1] > bx[1]) & (O[:, 1] < bx[3])]; out = []; hsh = lambda x, y, k=0: float(np.random.default_rng([int(abs(x) * 10), int(abs(y) * 10), k]).random()); C = V.C[:, :2] if V is not None else np.zeros((0, 2)); hoops, MO = O[O[:, 3] == 1], O[O[:, 3] == 2]
    put = lambda k, p, d: out.append([k, float(p[0] + E0), float(p[1] + N0), float(np.degrees(np.arctan2(d[0], d[1])) % 360)])
    def geo(r): e = r['b'] - r['a']; l = np.hypot(*e); e = e / l; return r['a'], e, l, np.array([-e[1], e[0]])
    for x, y, n, _ in O[O[:, 3] == 0]:                                                           # 貸し自転車の駅: 台数ぶんの柱を .75 m おきに
        n = int(n) or 18; L = (n - 1) * .75; s0 = np.array([x - E0, y - N0]); best = None
        for i, r in enumerate(R):
            a, e, l, v = geo(r)
            if r['moto'] > .6 or l < 2.2: continue
            t = np.clip((s0 - a) @ e, 0, l); d = np.hypot(*(a + e * t - s0)); q = min(l * r['fill'], L) / L - d / 18
            if d < 24 and (best is None or q > best[0]): best = (q, i)
        if best is not None and best[0] > -.35:
            r = R[best[1]]; a, e, l, v = geo(r); B8 = T[T[:, 5] == 18][:, :2]
            for w_ in (1.0, .7):                                                                  # 1 枚だけの写真の点も使って、線を合わせ直す
                q = B8 - a; u_, o_ = q @ e, q @ v; k = (np.abs(o_) < w_) & (np.abs(u_ - np.clip((s0 - a) @ e, 0, l)) < L + 3)
                if k.sum() > 20 and np.ptp(u_[k]) > 4: g_ = np.polyfit(u_[k], o_[k], 1); a = a + v * np.polyval(g_, 0.); d_ = e + v * g_[0]; e = d_ / np.hypot(*d_); v = np.array([-e[1], e[0]])
            q = B8 - a; u_, o_ = q @ e, q @ v; t = u_[(np.abs(o_) < .9)]; st = float((s0 - a) @ e); lo, hi = max(st - L - 6, t.min() if len(t) else 0), min(st + L + 6, t.max() if len(t) else l); M7 = (T[T[:, 5] == 17][:, :2] - a) @ e if len(T) else np.zeros(0); M7 = M7[np.abs((T[T[:, 5] == 17][:, :2] - a) @ v) < 1.6]
            b = np.arange(lo, hi - L + .01, .25) if hi - lo > L else np.array([(lo + hi - L) / 2]); cnt = lambda z, c: len(np.unique(np.floor(z[(z > c) & (z < c + L)] / .5))); w = [cnt(t, c) - 1.5 * cnt(M7, c) - .10 * abs(st - c - L / 2) for c in b]; c = b[int(np.argmax(w))]; A = a + e * c; ea_, eb_ = (r['a'] - a) @ e, (r['b'] - a) @ e
            rest = [(a + e * ea_, a + e * (c - .4))] if c - ea_ > 1.4 else []; rest += [(a + e * (c + L + .4), a + e * eb_)] if eb_ - c - L > 1.4 else []; R.pop(best[1]); on = lambda z: ((z - A) @ e > -.5) & ((z - A) @ e < L + .5) & (abs((z - A) @ v) < 1.6); R = [z for z in R if z['moto'] > .5 or not on((z['a'] + z['b']) / 2)] + [dict(a=p_, b=q_, n=r['n'], moto=r['moto'], fill=r['fill'], q=np.c_[B8[np.abs(o_) < .9], np.full((np.abs(o_) < .9).sum(), 18)]) for p_, q_ in rest]
        else:
            B8 = T[T[:, 5] == 18][:, :2] if len(T) else np.zeros((0, 2)); B8 = B8[np.hypot(*(B8 - s0).T) < 15] if len(B8) else B8; g = None
            if len(B8) > 24:                                                                      # 写真の自転車が、列とは言えないまでもかたまっている: 道にそって、その線に置く
                rx, ry, ra = road(x, y, True); e = np.array([np.cos(ra), np.sin(ra)]); c0 = np.median(B8, 0); w_, U_ = np.linalg.eigh(np.cov((B8 - c0).T)); e = U_[:, 1] * np.sign(U_[:, 1] @ e or 1.) if w_[1] > 9 * w_[0] and w_[1] > 2.5 and abs(U_[:, 1] @ e) > .9 else e; v = np.array([-e[1], e[0]]); e, v = (e, v) if v @ (c0 - (rx - E0, ry - N0)) > 0 else (-e, -v)
                u_ = (B8 - c0) @ e; o_ = (B8 - c0) @ v; k = np.abs(o_ - np.median(o_)) < 1.6; lo, hi = np.percentile(u_[k], [4, 96]); st = float((s0 - c0) @ e)
                if k.sum() > 20 and hi - lo > 3.: c = float(np.clip(st - L / 2, min(hi - L, lo), max(hi - L, lo))); a = c0 + e * c + v * (float(np.percentile(o_[k], 40))); g = (a, a + e * L, 1.)
            g = g or lrow(P, h, x, y, L, 11., road(x, y))
            if g is None:                                                                         # 何も見えなければ、道にそって置く
                rx, ry, ra = road(x, y, True); e = np.array([np.cos(ra), np.sin(ra)]); v = np.array([-e[1], e[0]]); e, v = (e, v) if v @ (s0 - (rx - E0, ry - N0)) > 0 else (-e, -v); A = s0 - e * L / 2 - v * .5
                if sum(free(*(A + e * k * .75 + v * .6 + (E0, N0))) for k in range(n)) < .8 * n: continue
            else: A, B, _ = g; e = (B - A) / L; v = np.array([-e[1], e[0]])
        for k in range(n):
            p = A + e * k * .75; c = p + v * .53
            if not free(*(c + v * .4 + (E0, N0))): continue
            put('dock', p + v * .80 - e * .22, v)
            if hsh(x, y, k) < .70: put('velib', c, v + e * (hsh(x, y, k + 100) - .5) * .06)
    for r in R:                                                                                  # 自分の自転車・バイク
        a, e, l, v = geo(r); bay = r['moto'] > .3 and len(MO) and np.hypot(*(MO[:, :2] - (a + e * l / 2) - (E0, N0)).T).min() < 8 + l / 2; off = np.hypot(*(hoops[:, :2] - (a + e * l / 2) - (E0, N0)).T).min() if len(hoops) else 99
        if l < 1.0 or r['fill'] < .45: continue
        if l < 1.9 and r['moto'] < .5 and off > 6:                                                # 横向きに 1 台
            if r['n'] > 2: put('velo%d' % (hsh(*a, 1) < .5), a + e * l / 2 + v * .1, e if hsh(*a) < .5 else -e)
            continue
        t = (r['q'][:, :2] - a) @ e; k18 = r['q'][:, 2] == 17; s = .28; i = 0; sl = (hsh(*a, 9) - .5) * .25
        while s < l - .1:
            w = np.abs(t - s) < .55; mo = bay or (k18[w].mean() > .5 if w.any() else r['moto'] > .5); p = a + e * s; f = hsh(*p, 2); c = p + v * (.75 if mo else .55); d = v + e * (sl + (hsh(*p, 3) - .5) * .16); d = -d if hsh(*p, 4) < (.3 if mo else .35) else d
            if w.sum() > 1 and free(*(c + v * .3 + (E0, N0))) and f < .93: put(('scoot%d' % (hsh(*p, 5) < .6) if hsh(*p, 6) < .66 else 'moto0') if mo else 'velo%d' % (hsh(*p, 5) < .5), c, d)
            if not mo and i % 2 == 0 and (off < 14 or l > 3): put('arceau', p + v * .62 + e * .30, v)
            s += (.88 if mo else .62) + .12 * hsh(*p, 7); i += 1
    for x, y, n, k in O[O[:, 3] > 0]:                                                            # 写真のない所（歩行者だけの道や広場）: 点群に列があれば置く
        s0 = np.array([x - E0, y - N0])
        if n < 4 or len(C) and np.hypot(*(C - s0).T).min() < 14 or any(np.hypot(q[1] - x, q[2] - y) < 9 for q in out): continue
        L = min(n * (.5 if k == 1 else .9), 14.); g = lrow(P, h, x, y, L, 7., road(x, y))
        if g is None: continue
        A, B, f = g; e = (B - A) / L; v = np.array([-e[1], e[0]]); j = 0; s = .3
        while s < L:
            p = A + e * s
            if free(*(p + v * .9 + (E0, N0))):
                if k == 2: put('scoot%d' % (hsh(*p, 5) < .6) if hsh(*p, 6) < .66 else 'moto0', p + v * .75, v)
                else:
                    if hsh(*p, 2) < .8: put('velo%d' % (hsh(*p, 5) < .5), p + v * .55, v if hsh(*p, 4) < .65 else -v)
                    if j % 2 == 0: put('arceau', p + v * .62 + e * .30, v)
            s += .92 if k == 2 else .60; j += 1
    return out

if __name__ == '__main__':
    import votes, facades_run as FR, trees as TR, time
    X, Y = map(int, sys.argv[1].split(',')); cx, cy = map(float, sys.argv[2].split(',')); r = float(sys.argv[3]); V = votes.Votes(X, Y, FR.charts_of(X, Y)[0]); t = time.time(); bx = (cx + E0 - r, cy + N0 - r, cx + E0 + r, cy + N0 + r); P = touch(V, bx); t1 = time.time(); R = merge(rows(P)); print(len(P), 'points', round(t1 - t, 1), 's;', len(R), 'rows', round(time.time() - t1, 1), 's')
    a = TR.ortho('pcrs', X, Y, 60, .05); i, j = int((Y + 310 - bx[3]) / .05), int((bx[0] - X + 60) / .05); n = int(2 * r / .05); im = cv2.resize(a[i:i + n, j:j + n], (1300, 1300), interpolation=cv2.INTER_AREA); f = 1300 / (2 * r); px = lambda p: (int((p[0] + E0 - bx[0]) * f), int((bx[3] - p[1] - N0) * f))
    for q in P: cv2.circle(im, px(q), 1, (0, 0, 255) if q[5] == 18 else (255, 140, 0), -1)
    for q in R:
        e = q['b'] - q['a']; l = np.hypot(*e); v = np.array([-e[1], e[0]]) / l; print(np.round(q['a'], 1), np.round(q['b'], 1), 'len', round(l, 1), 'n', q['n'], 'moto', round(q['moto'], 2), 'fill', round(q['fill'], 2)); cv2.polylines(im, [np.int32([px(q['a']), px(q['b']), px(q['b'] + v * 1.75), px(q['a'] + v * 1.75)])], True, (0, 255, 0) if q['moto'] < .5 else (0, 255, 255), 2)
    cv2.imwrite(sys.argv[4], im, [1, 90])
