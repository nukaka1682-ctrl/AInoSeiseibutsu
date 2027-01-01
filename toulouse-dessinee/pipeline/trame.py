"""窓の並びを読む: 見つけた枠（弱い物も全部）を「階 × 列」の升目として見て、本当にある窓だけを残す。
写真のまぶしい所・かくれた所で見落とした窓は、同じ階の窓と「見た目が似ているか」を確かめてから足す。勝手には足さない。
releve.py から使う。寸法は m（s = 壁に沿った横、z = 高さ）、色は Lab、図は K 画素/m"""
import math, numpy as np, cv2
K = 24.; WL = np.float32([.8, 1.2, 1.2])
de = lambda a, b: float(np.linalg.norm((np.asarray(a, float) - np.asarray(b, float)) * WL))
inter = lambda a, b: max(0., min(a[2], b[2]) - max(a[0], b[0])) * max(0., min(a[3], b[3]) - max(a[1], b[1]))
aire = lambda a: max(0., a[2] - a[0]) * max(0., a[3] - a[1])
def wmed(v, w):
    """重みつきの中央値"""
    v, w = np.asarray(v, float), np.asarray(w, float); i = np.argsort(v); c = np.cumsum(w[i]); return float(v[i][np.searchsorted(c, c[-1] / 2)])

def unis(A, B):
    """2 回の読み取りを合わせる: 同じ種類で、ほとんど同じ所の枠だけを 1 つにする（大きい枠は、中の小さい枠を消さない）"""
    R = []
    for d in sorted([list(d[:6]) for d in A + B], key=lambda d: -d[5]):
        b = d[1:5]
        for e in R:
            if e[0] == d[0]:
                i = inter(b, e[1:5])
                if i / max(aire(b) + aire(e[1:5]) - i, 1e-6) > .6: break
        else: R.append(d)
    return R

class Mur:
    def __init__(s, A, cov, L, zg, zt, murs, gris=None):
        """A: Lab の図, cov: 見えている度合い, murs(z): その高さの壁の色（1〜2 色）"""
        f = float(np.clip(48. / max(np.median([u[0] for u in murs((zg + zt) / 2)]), 8.), 1., 2.3)); s.A, s.cov, s.L, s.zg, s.zt, s.murs = A * f, cov, L, zg, zt, lambda z: [[c * f for c in u[:3]] for u in murs(z)]; s.h, s.w = A.shape[:2]; s.vol, s.bal, s.plat, s.f = [], [], [], f;                # 暗い写真は、明るさの差を広げて見る
        g = A[..., 0]; m = cv2.GaussianBlur(g, (0, 0), 14); v = cv2.GaussianBlur((g - m) ** 2, (0, 0), 14); s.G = ((g - m) / (np.sqrt(v) + 4.)).astype(np.float32)      # 明るさの違いをならした図（まぶしい所でも形が比べられる）
    Y = lambda s, z: int(np.clip(round((s.zt - z) * K), 0, s.h)); X = lambda s, x: int(np.clip(round(x * K), 0, s.w))
    def reg(s, I, s0, z0, s1, z1): return I[s.Y(z1):max(s.Y(z0), s.Y(z1) + 1), s.X(s0):max(s.X(s1), s.X(s0) + 1)]
    def vu(s, b): q = s.reg(s.cov, *b); return float(q.mean()) if q.size else 0.
    def nu(s, b):
        """枠の中が、ただの壁（れんがの面・塗りの面）に見えるか"""
        ww, hh = b[2] - b[0], b[3] - b[1]; q = s.reg(s.A, b[0] + .14 * ww, b[1] + .1 * hh, b[2] - .14 * ww, b[3] - .1 * hh).reshape(-1, 3)
        if len(q) < 12: return 1., 0., 0.
        W_ = [np.array(u[:3], np.float32) for u in s.murs((b[1] + b[3]) / 2)]
        for a, c in ((b[0] - .34, b[0] - .08), (b[2] + .08, b[2] + .34)):
            if a > .02 and c < s.L - .02: W_.append(np.median(s.reg(s.A, a, b[1] + .1 * hh, c, b[3] - .1 * hh).reshape(-1, 3), 0))
        m = np.median(q, 0); d = min(de(m, u) for u in W_); return max(float((np.linalg.norm((q - u) * WL, axis=1) < 9.5).mean()) for u in W_), d, float(q[:, 0].std())
    def modele(s, b, e=.2):
        """比べるための見本（窓とそのまわり）"""
        y0, y1, x0, x1 = s.Y(b[3] + e), s.Y(b[1] - e), s.X(b[0] - e), s.X(b[2] + e); t = s.G[y0:y1, x0:x1]; return t if min(t.shape, default=0) > 9 and t.std() > .12 else None
    def pareil(s, t, m, z1, dx=.2, dz=.14):
        """見本 t が、中心 m・上の高さ z1 の所にどれだけ似合うか → (−1〜1, 横のずれ, 縦のずれ)"""
        th, tw = t.shape; x0, y0 = int(round(m * K - tw / 2 - dx * K)), int(round((s.zt - z1 - .2) * K - dz * K)); x1, y1 = x0 + tw + int(2 * dx * K) + 1, y0 + th + int(2 * dz * K) + 1; a, b, c, d = max(0, x0), max(0, y0), min(s.w, x1), min(s.h, y1)
        if c - a < tw or d - b < th: return -1., 0., 0.
        r = cv2.matchTemplate(s.G[b:d, a:c], t, cv2.TM_CCOEFF_NORMED); _, v, _, p = cv2.minMaxLoc(r); return float(v), (a + p[0] + tw / 2) / K - m, (s.zt - (b + p[1]) / K - .2) - z1

def rez(D, M, zf):
    """店と扉の枠。zf = 2 階の窓の下の高さ（店はこれより上にのびない）→ 店 [s0, z0, s1, z1, 確かさ], 扉 [同じ]"""
    zg, L, Ht = M.zg, M.L, M.zt - M.zg; S, Q = [], []
    for d in D:                                                                  # 下に壁がある「扉」は、格子のついた窓
        if d[0] == 'd' and d[2] < zg + 2. and d[3] - d[1] > 1.1:
            i = next((e for e in D if e[0] == 'w' and e[5] > max(.07, .3 * d[5]) and inter(e[1:5], d[1:5]) > .85 * aire(e[1:5]) and aire(e[1:5]) < .62 * aire(d[1:5]) and abs(e[1] + e[3] - d[1] - d[3]) / 2 < .25 * (d[3] - d[1]) and e[2] > max(d[2] + .25, zg + .45) and e[4] - e[2] > .9), None)
            if i:
                u, m = (np.median(M.reg(M.A, i[1] + .1, a, i[3] - .1, b).reshape(-1, 3), 0) for a, b in ((d[2] + .05, i[2] - .06), (i[2] + .1, i[4] - .1)))
                if de(u, m) > 14 or min(de(u, t) for t in M.murs(zg + 1.5)) < .75 * de(u, m) and de(u, m) > 8: d[0] = '-'; continue
        if d[0] == 'd' and zg + .8 < d[2] < zg + 2. and M.vu((d[1] + .1, zg + .25, d[3] - .1, d[2] - .1)) > .75: d[0] = 'w'; continue
        if d[0] == 'd' and zg + .6 < d[2] < zg + 1.9 and d[3] - d[1] > .5:
            a, b = d[1] + .1, d[3] - .1; q = lambda *r: np.median(M.reg(M.A, *r).reshape(-1, 3), 0); u = q(a, max(d[2] - .42, zg + .2), b, d[2] - .1); m = [q(x0, max(d[2] - .42, zg + .2), x1, d[2] - .1) for x0, x1 in ((d[1] - .5, d[1] - .1), (d[3] + .1, d[3] + .5)) if x0 > .02 and x1 < L - .02]
            if m and min(de(u, c) for c in m) < 8 and de(u, q(a, d[2] + .2, b, d[2] + .9)) > 9: d[0] = 'w'
    for k, s0, z0, s1, z1, cf in D:
        ww, hh = s1 - s0, z1 - z0
        if z0 > zg + (1.9 if cf > .2 else 1.5) or M.vu((s0, z0, s1, z1)) < .25: continue
        if z1 > zf + .25:                                                        # 2 階までかかる枠: 1 階の分だけが店らしければ切りつめる
            if k != 's' or cf < .3 or zf - zg < 2.4 or hh > 1.75 * (zf - z0) or ww > 6.5: continue
            z1 = zf - .3; hh = z1 - z0
        if k == 's' and ww > 1. and hh > (.85 if cf > .2 else 1.4) and z1 > zg + 1.7 and cf > .085 and not (ww > .93 * L and hh > .7 * Ht and L > 6): S.append([s0, z0, s1, z1, cf])
        elif k in 'da' and hh > 1.5 and .6 < ww < 5. and z1 > zg + 1.75 and cf > (.085 if k == 'd' else .15): Q.append([s0, z0, s1, z1, cf])
    R = []
    for b in sorted(S, key=lambda b: -b[4] * (1 + .06 * min(b[2] - b[0], 6))):
        fils = [c for c in S + Q if c is not b and aire(c) < .55 * aire(b) and inter(b, c) > .8 * aire(c) and c[4] > .6 * b[4]]; fort = [c for c in fils if c in Q and c[4] > 1.15 * b[4] and c[3] - c[1] > .5 * (b[3] - b[1])]
        if fort and b[2] - b[0] > (1.6 if max(c[4] for c in fort) > 1.9 * b[4] else 2.6) * (fort[0][2] - fort[0][0]) and b[4] < .3: continue       # まん中に、はっきりした扉がある大きすぎる枠
        if b[4] < .25 and M.nu(b)[0] > .6: continue                              # ほとんどが壁の色の、弱い枠
        for e in R:
            i = inter(b, e)
            if i > .35 * min(aire(b), aire(e)):
                h = min(b[3], e[3]) - max(b[1], e[1]); v = max(0., min(b[2], e[2]) - max(b[0], e[0])) / min(b[2] - b[0], e[2] - e[0])
                if b[4] > .45 * e[4] and (aire(b) < 1.5 * aire(e) or b[4] > .8 * e[4]) and (v > .55 or h > 1.2) and max(b[2], e[2]) - min(b[0], e[0]) < 1.35 * max(b[2] - b[0], e[2] - e[0]) + .3: e[0], e[1], e[2], e[3] = min(e[0], b[0]), min(e[1], b[1]), max(e[2], b[2]), max(e[3], b[3])
                break
        else: R.append(list(b))
    P = []
    for b in sorted(Q, key=lambda b: -b[4]):
        ww = b[2] - b[0]; e = next((e for e in R if inter(b, e) > .6 * min(aire(b), aire(e))), None)
        if e:
            if aire(b) > .62 * aire(e) and b[4] > 1.3 * e[4] and ww < 2.3: R.remove(e)            # 店より扉らしい
            else:
                if aire(b) > 1.15 * aire(e) and b[4] > .2 and b[3] < zf: e[0], e[1], e[2], e[3] = min(b[0], e[0]), min(b[1], e[1]), max(b[2], e[2]), max(b[3], e[3])      # 大きなアーチの中の店
                continue
        if any(inter(b, e) > .4 * min(aire(b), aire(e)) for e in P) or b[4] < .12 and any(min(b[2], e[2]) - max(b[0], e[0]) > .1 for e in R): continue
        P.append(list(b))
    for k, s0, z0, s1, z1, cf in sorted(D, key=lambda d: -d[5]):                  # 弱い枠でも、地面に届く扉らしい形で、壁と違う色なら扉
        b = (s0, max(z0, zg), s1, z1); ww, hh = s1 - s0, z1 - z0
        if k != 'd' or not .045 < cf <= .13 or not (.75 < ww < 2. and 1.85 < hh < 3.8 and z0 < zg + .6) or z1 > zf + .1 or M.vu(b) < .5 or any(min(s1, e[2]) - max(s0, e[0]) > .12 for e in R + P): continue
        eg, d, sd = M.nu(b)
        if eg < .42 and d > 9: P.append([*b, cf])
    for e in R:
        if e[1] < zg + 1.9: e[1] = min(e[1], zg + .35)                            # 下のほうが車や人でかくれた店
    return R, P

def etages(C):
    """高さがそろう枠を、階ごとにまとめる"""
    R = []
    for c in sorted(C, key=lambda c: -c[4]):
        b, hb = None, .55
        for r in R:
            z0, z1 = r['z']; i = min(c[3], z1) - max(c[1], z0); q = i / max(min(c[3] - c[1], z1 - z0), .1)
            if q > hb and (abs(c[3] - z1) < .7 or abs(c[1] - z0) < .45): b, hb = r, q
        if b is None: R.append(dict(f=[c], z=(c[1], c[3])))
        else: b['f'].append(c); w = [f[4] for f in b['f']]; b['z'] = (wmed([f[1] for f in b['f']], w), wmed([f[3] for f in b['f']], w))
    return sorted(R, key=lambda r: r['z'][0])

def colonnes(E, B=()):
    """列: 横の中心がそろう所 → [中心, 幅, 重み, 何階分か]"""
    P = sorted([((f[0] + f[2]) / 2, f[2] - f[0], f[4], i) for i, r in enumerate(E) for f in r['f'] if f[2] - f[0] < 2.9] + [((b[0] + b[2]) / 2, 0., b[4] * .5, 90 + int(b[1] / 2)) for b in B]); R = []
    for p in P:
        if R and p[0] - wmed([q[0] for q in R[-1]], [q[2] for q in R[-1]]) < .42: R[-1].append(p)
        else: R.append([p])
    o = []
    for g in R:
        l = [(q[1], q[2]) for q in g if q[1]]; o.append([wmed([q[0] for q in g], [q[2] for q in g]), wmed(*zip(*l)) if l else None, sum(min(q[2], .3) for q in g), len({q[3] for q in g})])
    w = [q[1] for q in o if q[1]]; w = float(np.median(w)) if w else 1.1
    for q in o: q[1] = q[1] or w
    return o

def suite(co, L):
    """間かくがそろっている時だけ、抜けた列と、左右に続くはずの列を足す（本当にあるかは、あとで見た目で確かめる）"""
    c = sorted([q for q in co if q[3] > 1 or q[2] > .16]);
    if len(c) < 3: return []
    x = [q[0] for q in c]; g = np.diff(x); g = g[g > 1.2]
    if not len(g): return []
    p = float(np.median(g[g < 1.45 * g.min()])); w = float(np.median([q[1] for q in c])); o = []
    if not 1.4 < p < 5.6: return []
    libre = lambda m: all(abs(m - q[0]) > .55 * max(w, .9) for q in co)
    for a, b in zip(x[:-1], x[1:]):
        k = round((b - a) / p)
        if 2 <= k <= 6 and abs((b - a) / k - p) < .14 * p: o += [[a + (b - a) * j / k, w, 0., 0] for j in range(1, k) if libre(a + (b - a) * j / k)]
    for a, e in ((x[0], -p), (x[-1], p)):
        m = a + e
        while .2 < m - w / 2 and m + w / 2 < L - .2: (o.append([m, w, 0., 0]) if libre(m) else None); m += e
    return o

def volets(M, r):
    """枠がくっついて並ぶ階: 「窓」と「開いた板戸（1 色で平らな縦長の板）」に見分けて、板戸を外す。板戸と板戸の間に窓が見つかっていなければ足す"""
    F = sorted(r['f']); n = len(F); dr = lambda i, j: F[j][0] - F[i][2]
    if n < 2: return
    def voir(a, b, z0, z1): i = M.reg(M.A, a, z0 + .14 * (z1 - z0), b, z1 - .14 * (z1 - z0)); g = i[..., 0].astype(np.float32); return np.median(i.reshape(-1, 3), 0), (float(np.median(cv2.blur(g, (3, 11)), 0).std()) + .5 * float(np.median(g, 1).std())) / M.f if min(i.shape[:2]) > 2 else 6.5
    I = [voir(f[0] + .12 * (f[2] - f[0]), f[2] - .12 * (f[2] - f[0]), f[1], f[3]) for f in F]; c = [i[0] for i in I]; lv = [float(np.clip(1.6 * math.log(max(i[1], .8) / 6.5), -2.2, 1.6)) for i in I]; lw = [f[2] - f[0] for f in F]
    def trou(i):
        """板戸 i と i + 1 の間に、窓がありそうか"""
        a, b = F[i][2] + .03, F[i + 1][0] - .03; z0, z1 = max(F[i][1], F[i + 1][1]), min(F[i][3], F[i + 1][3])
        if not .42 < b - a < 1.6 or z1 - z0 < .6 or max(lw[i], lw[i + 1]) > 1.9 * (b - a) or de(c[i], c[i + 1]) > 16: return None
        q, w = voir(a, b, z0, z1); hb = [np.median(M.reg(M.A, a + .05, y0, b - .05, y1).reshape(-1, 3), 0) for y0, y1 in ((z1 + .15, z1 + .45), (z0 - .5, z0 - .2))]                  # 窓なら、上下の壁と色が違う
        return [a, z0, b, z1, .14] if min(de(q, c[i]), de(q, c[i + 1])) > 8 and min(de(q, t) for t in hb) > 9 else None
    neuf = []; ote = set(); i = 0
    while i < n:
        j = i
        while j + 1 < n and dr(j, j + 1) < (.55 if max(lw[j], lw[j + 1]) < 1.25 else .2) and j - i < 11: j += 1
        while j + 1 < n and j - i < 11 and trou(j): j += 1
        m = j - i + 1
        if m > 1:
            T = [trou(k) for k in range(i, j)]; g = [dr(k, k + 1) for k in range(i, j)]; D_ = np.array([[de(c[a], c[b]) for b in range(i, j + 1)] for a in range(i, j + 1)]); best = (-1e9, 0)
            for code in range(1 << m):                                           # 1 = 板戸
                v = [code >> k & 1 for k in range(m)]; s_ = 0.; S_ = [k for k in range(m) if v[k]]
                if len(S_) == m and not any(T): continue
                for k in range(m):
                    if v[k]:
                        s_ += -lv[i + k] - .7 - (2. if lw[i + k] > 1.3 else .6 if lw[i + k] > .9 and not (0 < k < m - 1 and not v[k - 1] and not v[k + 1]) else .0) - .09 * max(0., float(np.median([D_[k, q] for q in S_])) - 4)
                        ok = k and (not v[k - 1] and g[k - 1] < .55 or v[k - 1] and T[k - 1]) or k < m - 1 and (not v[k + 1] and g[k] < .55 or v[k + 1] and T[k]); s_ -= 0. if ok else 2.6
                    else:
                        s_ += lv[i + k] - (.8 if lw[i + k] < .5 else 0. if lw[i + k] < .95 else -.3) + (.9 if 0 < k < m - 1 and v[k - 1] and v[k + 1] and g[k - 1] < .55 and g[k] < .55 else 0.)
                        if k and not v[k - 1] and g[k - 1] < .22: s_ -= 1.5
                if s_ > best[0]: best = (s_, code)
            v = [best[1] >> k & 1 for k in range(m)]
            for k in range(m):
                if v[k]: ote.add(i + k)
                if k < m - 1 and v[k] and v[k + 1] and T[k]: neuf.append(T[k]); a = T[k]; M.vol.append(((a[0] + a[2]) / 2, (a[1] + a[3]) / 2, (c[i + k] + c[i + k + 1]) / 2))
                if not v[k] and (k and v[k - 1] and g[k - 1] < .55 or k < m - 1 and v[k + 1] and g[k] < .55):
                    f = F[i + k]; q = []
                    if k and v[k - 1] and g[k - 1] < .55: f[0] = F[i + k - 1][2] + .03 if g[k - 1] < .3 else f[0]; q.append(c[i + k - 1])
                    if k < m - 1 and v[k + 1] and g[k] < .55: f[2] = F[i + k + 1][0] - .03 if g[k] < .3 else f[2]; q.append(c[i + k + 1])
                    M.vol.append(((f[0] + f[2]) / 2, (f[1] + f[3]) / 2, np.mean(q, 0)))
        i = j + 1
    M.plat += [F[k] for k in ote]
    if len(ote) < n or neuf: r['f'] = [f for k, f in enumerate(F) if k not in ote] + neuf

def pese(c, n):
    """枠の確かさと、中が壁に見えるかを合わせた点（-0.45 より小さければ捨てる）"""
    eg, d, sd = n; p = max(0., eg - .45) * (3.2 if sd < 14 else 1.6); return math.log(max(c[4], .01) / .08) - p - (max(0., 5. - sd) * .13 if d < 16 else 0.)

def fenetres(D, M, PB, B, strict=1.):
    """窓の一覧 [s0, z0, s1, z1, 確かさ, 見た目の点]。D = 見つけた枠, PB = 店と扉, B = バルコニーの枠"""
    zg, zt, L = M.zg, M.zt, M.L; C = []; fils = {}
    for k, s0, z0, s1, z1, cf in D:
        ww, hh = s1 - s0, z1 - z0; f = 1. if k == 'w' else .9 if k == 'd' and z0 > zg + 1.6 else .8 if k == 'a' and z0 > zg + 1.6 else .6 if k == 's' and z0 > zg + 2. and ww < 2.6 else 0.
        b = (s0, z0, s1, z1)
        if k != 'w' and hh < 1.4: continue                                       # 扉の枠の小さい物は、窓の上の飾り
        if not f or cf < .05 or not (.35 < ww < 4.6 and .4 < hh < 4.3 or k == 'w' and cf > .08 and ww < 9 and hh < 6.5 and ww * hh > 5) or ww > 2.3 * hh and hh < 1. and z0 > zg + 3.2 and cf < .3 or z1 > zt + .1 or M.vu(b) < .3 or any(inter(b, e) > .5 * aire(b) for e in PB) or z0 < zg + .3 and z1 < zg + 1.: continue
        C.append([*b, cf * f])
    C.sort(key=lambda c: -c[4]); R = []
    for c in C:
        if pese(c, M.nu(c)) < -.45: continue                                      # ただの壁
        for i, e in enumerate(R):
            q = inter(c, e)
            if q > .3 * min(aire(c), aire(e)):
                wc, we = c[2] - c[0], e[2] - e[0]
                if abs(c[0] + c[2] - e[0] - e[2]) / 2 < .32 * max(wc, we) and .6 < wc / we < 1.65:
                    if c[4] > .4 * e[4] and max(c[3], e[3]) - min(c[1], e[1]) < 3.4 and c[3] - e[3] < .5: e[1], e[3] = min(c[1], e[1]), max(c[3], e[3]) if c[4] > .7 * e[4] else e[3]
                elif q > .7 * aire(c) and c[4] > .45 * e[4]: fils.setdefault(i, []).append(c)
                break
        else: R.append(list(c))
    for i, q in fils.items():                                                    # 2 つ以上の窓をまとめて囲んだ枠は、中の窓に分ける
        q = sorted(q); g = []
        for c in q:
            if not g or c[0] > g[-1][2] - .1: g.append(c)
        if len(g) > 1 and sum(c[2] - c[0] for c in g) > .45 * (R[i][2] - R[i][0]): R[i] = None; R += g
    C = [c for c in R if c]
    if not C: return []
    for c in list(C):
        if c[3] - c[1] > 1.4 or c not in C: continue
        for e in C:
            if e is not c and e[3] - e[1] > .8 and abs(c[0] + c[2] - e[0] - e[2]) / 2 < .4 and abs(c[3] - e[1]) < .5 and c[2] - c[0] > .45 * (e[2] - e[0]) and c[1] < e[1] - .4 and e[3] - c[1] < 3.6:
                e[1] = c[1] + .06; C.remove(c)
                if c[2] - c[0] > .85 * (e[2] - e[0]): B.append([*c[:4], c[4]]); M.bal.append([*c[:4], max(c[4], .15)])
                break
    for c in list(C):                                                            # 窓のすぐ上の、低い枠（飾り・日よけ）
        if c[3] - c[1] < 1.15 and any(e is not c and e[3] - e[1] > 1.35 * (c[3] - c[1]) and abs(c[0] + c[2] - e[0] - e[2]) / 2 < .4 and -.3 < c[1] - e[3] < (.62 if c[3] - c[1] < .7 and c[2] - c[0] > 1.1 * (e[2] - e[0]) else .32) for e in C): C.remove(c)
    E = etages(C)
    for r in E: volets(M, r)
    # ---- 列に合う弱い枠だけを残す
    BB = [b for b in B if .7 < b[2] - b[0] < 2.7]
    def garde():
        co = colonnes(E, BB)
        for r in E:
            n = len(r['f'])
            def ok(f):
                m = (f[0] + f[2]) / 2; q = min(co, key=lambda q: abs(q[0] - m)) if co else None; al = q is not None and abs(q[0] - m) < .36 and q[3] > 1; w_ = np.median([g[2] - g[0] for g in r['f']]); return f[4] > .135 or al and f[4] > .045 or n > 1 and f[4] > (.058 if n < 4 or f[2] - f[0] > .68 * w_ else .125) or n == 1 and (f[4] > .1 or f[4] > (.055 if (f[2] - f[0]) * (f[3] - f[1]) > 1.6 else .075) and (lambda q: q[0] < .25 and q[1] > 12)(M.nu(f)))
            r['f'] = [f for f in r['f'] if ok(f)]
        E[:] = [r for r in E if r['f']]; return colonnes(E, BB) if E else []
    co = garde()
    if not E: return []
    wm = wmed([f[2] - f[0] for r in E for f in r['f']], [f[4] for r in E for f in r['f']])
    for r in E:                                                                  # 板戸ごと囲んだ広い枠は、同じ列の窓の幅に直す
        for f in r['f']:
            m, ww = (f[0] + f[2]) / 2, f[2] - f[0]; l = [g[2] - g[0] for q in E for g in q['f'] if g is not f and abs((g[0] + g[2]) / 2 - m) < .35] or ([g[2] - g[0] for g in r['f'] if g is not f] if len(r['f']) > 2 else [])
            if l and ww > 1.45 * np.median(l) and ww < 3.:
                g = [M.reg(M.A, a, f[1] + .15 * (f[3] - f[1]), b, f[3] - .15 * (f[3] - f[1])).reshape(-1, 3) for a, b in ((f[0] + .05 * ww, f[0] + .22 * ww), (f[2] - .22 * ww, f[2] - .05 * ww), (m - .2 * ww, m + .2 * ww))]; c = [np.median(q, 0) for q in g]
                if de(c[0], c[1]) < 13 and min(de(c[0], c[2]), de(c[1], c[2])) > 9 and max(q[:, 0].std() for q in g[:2]) < 9: u = float(np.median(l)) / 2; f[0], f[2] = m - u, m + u; M.vol.append((m, (f[1] + f[3]) / 2, (c[0] + c[1]) / 2))
    # ---- 見た目の基準: 同じ階の窓どうしの似ぐあい（本物）と、窓の間の壁との似ぐあい（にせ）
    def modeles(r, n=5):
        q = [f for f in sorted(r['f'], key=lambda f: -f[4]) if f[2] - f[0] < 2.6][:n]; z0, z1 = r['z']; o = []
        for f in q:
            t = M.modele((f[0], z0, f[2], z1))
            if t is not None: o.append((t, (f[0] + f[2]) / 2))
        return o
    def note(mo, m, z1, dx=.2, dz=.14):
        v = sorted([M.pareil(t, m, z1, dx, dz) for t, x in mo if abs(x - m) > .3], reverse=True)[:3]; return (float(np.mean([q[0] for q in v[:2]])), float(np.median([q[1] for q in v])), float(np.median([q[2] for q in v]))) if v else (-1., 0., 0.)
    def seuil(r, mo, co):
        x = [(f[0] + f[2]) / 2 for f in r['f']]; vr = [note(mo, m, r['z'][1])[0] for m in x]; vr = [v for v in vr if v > -.9]; c = sorted(x); fx = [note(mo, (a + b) / 2, r['z'][1], .12)[0] for a, b in zip(c[:-1], c[1:]) if b - a > 1.9 * wm and not any(abs((a + b) / 2 - q[0]) < .6 for q in co)]
        a = float(np.median(vr)) if len(vr) > 1 else .5; b = max(float(np.median(fx)), .0) if fx else .12; return float(np.clip(b + .5 * (a - b), .24, .55)), a
    for r in E:                                                                  # 弱い枠は、同じ階のはっきりした窓と似ている物だけ
        fo = [f for f in r['f'] if f[4] >= .135]
        if len(r['f']) < 3 or len(fo) < 1 or len(fo) == len(r['f']): continue
        mo = modeles(r); th, _ = seuil(r, mo, colonnes(E, BB)) if mo else (-1., 0.); r['f'] = [f for f in r['f'] if f[4] >= .135 or not mo or note(mo, (f[0] + f[2]) / 2, r['z'][1])[0] > th - .17 or f[2] - f[0] > .6 and (lambda q: q[0] < .22 and q[1] > 14 and q[2] > 7)(M.nu(f))]
    ajout = 0
    for tour in range(2):
        co = colonnes(E, BB); tous = [q for q in co if q[3] > 1 or q[2] > .1] + suite(co, L)
        for r in E:
            if not r['f'] or len(r['f']) < 2 and len(E) < 2: continue
            z0, z1 = r['z']; w_ = [f[2] - f[0] for f in r['f']]; wr = float(np.median(w_))
            if wr > 2.6: continue
            mo = modeles(r); th, _ = seuil(r, mo, co) if mo else (.5, .5); pl = len(r['f']) / max(len([q for q in co if q[3] > 1 or q[2] > .1]), 1)
            for m, _, pw, ne in tous:
                b = (m - wr / 2, z0, m + wr / 2, z1)
                if b[0] < .04 or b[2] > L - .04 or z1 > zt - .02 or any(inter(b, f) > .12 * min(aire(b), aire(f)) for q in E for f in q['f']) or any(inter(b, e) > .2 * aire(b) for e in PB) or any(inter(b, e) > .35 * min(aire(b), aire(e)) for e in M.plat): continue
                if M.vu(b) < .35:
                    if pl > .55 and ne > 1: r['f'].append([*b, .05])             # 写真で見えない所: 列も階もそろっている時だけ
                    continue
                v, dx, dz = note(mo, m, z1) if mo else (-1., 0., 0.); b = (b[0] + dx, b[1], b[2] + dx, b[3]); eg, d, sd = M.nu(b); s_ = v - th + .10 * (pl > .6) + .05 * (ne > 1) - .06 * (ne == 0) + .05 * (d > 14) - .25 * (eg > .5) - .12 * (sd < 6 and d < 12)
                if v > -.9 and s_ > .0 * strict and d > 5: r['f'].append([*b, .07]); ajout += 1
        if tour: break
        # ---- 1 つも見つからなかった階: ほかの階の窓の見本を、列に沿って上下に動かしてさがす
        co = colonnes(E, BB); cs = [q for q in co if q[3] > 1 or q[2] > .12]
        if len(cs) < 2: continue
        zs = sorted(r['z'] for r in E); pas = np.diff([(a + b) / 2 for a, b in zs]); pas = float(np.median(pas)) if len(pas) else 3.3; pas = float(np.clip(pas, 2.6, 4.6)); bords = [zg + 2.6 if zs[0][0] - zg > 5. else None, *[None] * 0]; trous = []
        if zs[0][0] - zg > 5.4: trous.append((zg + 2.5, zs[0][0] - .3))
        for a, b in zip(zs[:-1], zs[1:]):
            if b[0] - a[1] > 2.3 and (b[0] + b[1] - a[0] - a[1]) / 2 > 1.5 * pas: trous.append((a[1] + .3, b[0] - .3))
        if zt - zs[-1][1] > 2.3: trous.append((zs[-1][1] + .4, zt - .1))
        for za, zb in trous:
            best = None
            for r in sorted(E, key=lambda r: abs((r['z'][0] + r['z'][1]) / 2 - (za + zb) / 2))[:2]:
                mo = modeles(r, 4); hr = r['z'][1] - r['z'][0]
                if not mo or hr > zb - za - .11: continue
                th, a_ = seuil(r, mo, co); zz = np.arange(za + hr, zb, .1); T = []
                for m, *_ in cs:
                    l = []
                    for t, x in mo:
                        th_, tw = t.shape; y0, y1 = int((zt - zb - .25) * K), int((zt - za + .25) * K); x0 = int(round(m * K - tw / 2 - .2 * K)); x1 = x0 + tw + int(.4 * K) + 1; a, b, c, d = max(0, x0), max(0, y0), min(M.w, x1), min(M.h, y1)
                        if c - a < tw or d - b < th_ + 1: continue
                        q = cv2.matchTemplate(M.G[b:d, a:c], t, cv2.TM_CCOEFF_NORMED).max(1); l.append(np.interp(zz, (zt - (b + np.arange(len(q))) / K - .2)[::-1], q[::-1]))
                    if l: T.append(np.mean(sorted(l, key=lambda q: -q.max())[:2], 0))
                if len(T) < 2: continue
                T = np.array(T); g = T.mean(0); j = int(g.argmax()); nb = float((T[:, j] > th - .06).mean())
                if g[j] > max(.27, th - .03) and nb > .55 and (best is None or g[j] > best[0]): best = (float(g[j]), float(zz[j]), hr, r)
            if best: _, z1, hr, r = best; E.append(dict(f=[], z=(z1 - hr, z1))); wr = float(np.median([f[2] - f[0] for f in r['f']])); mo = modeles(r, 4); th, _ = seuil(r, mo, co)
            if best:
                for m, *_ in cs:
                    v, dx, dz = note([(t, -9.) for t, _ in mo], m, z1); b = (m + dx - wr / 2, z1 - hr, m + dx + wr / 2, z1); eg, d, sd = M.nu(b)
                    if M.vu(b) > .35 and v > th - .08 and d > 6 and eg < .5 and b[0] > .04 and b[2] < L - .04 and not any(inter(b, e) > .2 * aire(b) for e in PB): E[-1]['f'].append([*b, .07])
                if len(E[-1]['f']) < 2: E.pop()
        E.sort(key=lambda r: r['z'][0])
    # ---- 同じ階の窓は高さと幅をそろえる
    O = []
    for r in E:
        if not r['f']: continue
        w = [f[4] for f in r['f']]; z0, z1 = wmed([f[1] for f in r['f']], w), wmed([f[3] for f in r['f']], w); wr = wmed([f[2] - f[0] for f in r['f']], w)
        bas = [(f[1], f[4]) for f in r['f'] if f[1] < z0 - .5]                    # 手すりで下がかくれた窓が多い階: 下まで見えた窓に合わせる
        if len(bas) > 1 and sum(q[1] for q in bas) > .3 * sum(w): z0 = wmed(*zip(*bas))
        for f in r['f']:
            m, ww = (f[0] + f[2]) / 2, f[2] - f[0]; aj = f[4] in (.05, .07); a = z0 if aj or abs(f[1] - z0) < .55 or len(bas) > 1 and z0 < f[1] < z0 + 1.3 else f[1]; b = z1 if aj or abs(f[3] - z1) < .45 else f[3]
            if abs(ww - wr) < .38: ww = wr
            O.append([m - ww / 2, a, m + ww / 2, b, f[4], M.nu((m - ww / 2, a, m + ww / 2, b))[1]])
    O.sort(key=lambda f: -f[4]); R = []
    for f in O:
        if f[3] - f[1] > .4 and not any(inter(f, e) > .15 * min(aire(f), aire(e)) for e in R): R.append(f)
    return R

def bas_etage(D, M):
    """2 階の窓の下の高さ: 2 つ以上の窓がそろう、いちばん下の階"""
    C = [[s0, z0, s1, z1, cf] for k, s0, z0, s1, z1, cf in D if k in 'wd' and z0 > M.zg + 2.2 and .4 < s1 - s0 < 3. and .7 < z1 - z0 < 3.6 and cf > .055]; z = []
    for r in etages(C):
        x = [(f[0] + f[2]) / 2 for f in r['f'] if f[4] > .07]
        if len(x) > 1 and max(x) - min(x) > .22 * M.L or len(r['f']) and max(f[4] for f in r['f']) > .2 and M.L < 7: z.append(r['z'][0])
    return min(z) if z else M.zg + 6.3
