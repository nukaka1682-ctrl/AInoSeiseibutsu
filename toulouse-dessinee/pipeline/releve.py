"""壁 1 枚ごとの「測定票」を作る。
正面から見た壁の図と、見分けた枠（ouvertures.py）から、壁の色と材料・窓の形と戸・扉・店の看板の文字・日よけ・バルコニーの種類・横の帯を、数字と文字だけにして残す。
図（写真）そのものは保存しない。ゲームはこの票を見て、部品と計算の模様だけで描く。
使い方: python3 releve.py <並列> X,Y …   → d3/rel/X_Y.json {前の番号: 票}

票: L 幅, zg 地面, zt 上, q 質, m 欠け, ns 壁の向きと太陽（日なた > 0）, el 太陽の高さ, k 写真の種類
  z: 壁の色の段（下から） [z0, z1, [[L, a, b, 割合], …明るい順], れんがの目の強さ]
  f: 窓 [s0, z0, s1, z1, 上の丸み（幅との比）, 閉まりぐあい 0〜1, 閉じた戸の色, 左右の戸 0/1, 確かさ, 手すり 0/1]
  p: 扉 [s0, z0, s1, z1, アーチ, 色, 確かさ]   アーチ = [中心 s, 中心 z, 半径, 確かさ %]、ゆるい弓形なら .16、四角なら null
  b: 店 [s0, z0, s1, z1, ガラスの上, わくの色, 看板の色, アーチ, 確かさ, 中の色, とじている 0/1]
  n: 日よけ [s0, z0, s1, z1, 色]   e: 看板の文字 [文字, s0, z0, s1, z1, 地の色, 文字の色, 確かさ]
  g: バルコニー [s0, z0, s1, z1, 種類 fer/pierre/plein, 色, 床の有無]
  r: 横の帯 [z0, z1, Lab, s0, s1, 影 0/1]（影 = 上にある出っぱりの下の暗い所）
  gz: 壁に沿った地面の高さ（坂の時だけ）, so: 腰の石 [上の高さ, Lab], vu: 写真で見えている 1 m 四方 [横の数, 縦の数, '0/1…']（上から。全部見えていれば null）
  v: 左右の戸の色, c: 窓のわくの色, t: 窓のふちの色と幅 [Lab, 幅, 壁との差], vt: 窓の桟 [段, 強さ, 枚数, 上の小窓の横木の強さ], no: いちばん暗い所の明るさ（写真のかぶり）"""
import math, sys, os, json, pickle, numpy as np, cv2
W = os.environ['WORK']; OUT = W + '/d3/rel'; P = 48.; K = 24.                     # P = 図の画素/m、K = 色を見る時の画素/m
import ouvertures as OV, ouvertures2 as O2, teintes as TE, textes as TX, trame as TM, vitres as VT
cv2.setNumThreads(1)
WL = np.float32([.8, 1.2, 1.2])
de = lambda a, b: float(np.linalg.norm((np.asarray(a, float) - np.asarray(b, float)) * WL))
r1 = lambda q: [round(float(v), 1) for v in q]
r2 = lambda *q: [round(float(v), 2) for v in q]

def couvre(v, h, w, zt):
    """写真で本当に見えている所（0〜1、K px/m）"""
    o = np.zeros((h, w), np.float32)
    for b in sorted(v['b'], key=lambda b: b['D']):
        c = cv2.imdecode(np.frombuffer(b['cov'], np.uint8), 0); y0, y1 = int((zt - b['zt']) * K), int((zt - b['zb']) * K); y0 = max(y0, 0)
        if y1 > y0 and c is not None: c = cv2.resize(c, (w, y1 - y0), interpolation=cv2.INTER_LINEAR); n = min(y1, h) - y0; o[y0:y0 + n] = c[:n] / 255.
    return o

def brique(v, zg, M, zt):
    """れんがの横の目地（5〜9 cm ごとのしま）の強さ: 横の線 / 縦の線。細かく写っている所だけ"""
    R = []
    for b in v['b']:
        D = b['D']
        if D < 47: continue
        g = cv2.cvtColor(cv2.imdecode(np.frombuffer(b['im'], np.uint8), 1), cv2.COLOR_BGR2GRAY).astype(np.float32); n = int(D * .8); h, w = g.shape; f = np.fft.rfftfreq(n, 1 / D); u = (f > 10.5) & (f < 21.5); hn = np.hanning(n)
        for y in range(0, h - n, n):
            for x in range(0, w - n, n):
                z = b['zt'] - (y + n / 2) / D; r, c = int((zt - z) * K), int((x + n / 2) / D * K); k = int(.42 * K)
                if r - k < 0 or c - k < 0 or M[r - k:r + k, c - k:c + k].size < k * k or M[r - k:r + k, c - k:c + k].mean() < .93: continue
                t = g[y:y + n, x:x + n]; t = t - cv2.GaussianBlur(t, (0, 0), D * .05); s = t.std()
                if s < .8: continue
                a, e = (float((np.abs(np.fft.rfft(t.mean(q) * hn)) ** 2)[u].sum()) for q in (1, 0)); R.append((z, a / (e + 1e-3), a / (s * s * n)))
    return R

def toit(G, b, T=(0., .14, .3, .5)):
    """窓の上の形: 平ら・ゆるい弓形・半円 のどれに、はっきりした境目が合うか → それぞれの強さ"""
    x0, y0, x1, y1 = b; w = x1 - x0; xc = (x0 + x1) / 2; h, W_ = G.shape; t = np.linspace(.07, .93, 23); x = x0 + t * w; R = []
    for q in T:
        r = q * w
        if r > (y1 - y0) * (1.04 if w > 1.15 * (y1 - y0) else .6): R.append(0.); continue
        if r < .5: yy = np.full_like(x, y0); nx, ny = np.zeros_like(x), -np.ones_like(x)
        else: Rr = (w * w / 4 + r * r) / (2 * r); yy = y0 + Rr - np.sqrt(np.maximum(Rr * Rr - (x - xc) ** 2, 0)); nx, ny = (x - xc) / Rr, (yy - y0 - Rr) / Rr
        m = 0.
        for d in range(-7, 9, 2):
            a = [G[np.clip((yy + d + s * 3.5 * ny).astype(int), 0, h - 1), np.clip((x + s * 3.5 * nx).astype(int), 0, W_ - 1)] for s in (1, -1)]; m = max(m, float(np.abs((a[0] - a[1]).mean()) * .5 + np.median(np.abs(a[0] - a[1])) * .5))
        R.append(m)
    return R

TH = np.radians(np.linspace(12, 168, 40)); CT, ST = np.cos(TH), np.sin(TH); DG = np.degrees(TH)
SEC = np.array([(DG > a) & (DG < b) for a, b in ((12, 38), (38, 66), (66, 114), (114, 142), (142, 168))], float); SEC /= SEC.sum(1, keepdims=True)
def arche(A, xc, w, z0, z1, zt):
    """幅 w の入口の上に半円のアーチがあるか: 円の内と外で、どの向きでも同じように色が変わる所をさがす → (中心 s, 中心 z, 半径, 強さ, そろい方)
    四角い入口では斜めの向き（すみ）で色が変わらないので、落ちる"""
    h, W_ = A.shape[:2]; I = A * np.float32([1, 1.6, 1.3]); best = (0, 0, 0, 0., 0.); zc = np.arange(z0, z1, .075)
    if not len(zc): return best
    for r in np.arange(max(.6, .42 * w), min(2.7, (.64 if w > 2.3 else .8) * w), .06):
        for x in np.arange(xc - .42, xc + .43, .084):
            if x - .85 * r < 0 or x + .85 * r > W_ / K: continue
            u = lambda q: I[np.clip(np.round((zt - (zc[:, None] + q * ST[None])) * K).astype(int), 0, h - 1), np.clip(np.round((x + q * CT) * K), 0, W_ - 1).astype(int)[None]]
            d = u(r + .11) - u(r - .11); m = d.mean(1); n = np.linalg.norm(m, axis=1) + 1e-3; c = np.einsum('ztk,zk->zt', d, m / n[:, None]) @ SEC.T     # 向きごとの、そろった変わり方
            g = np.minimum(np.minimum(c[:, 1], c[:, 3]) * 1.15, c[:, 2]) * .7 + c.mean(1) * .3; g[zc + r > zt - .1] = 0; j = int(g.argmax())
            if g[j] > best[3]: best = (float(x), float(zc[j]), float(r), float(g[j]), float(min(c[j, 1], c[j, 3]) / (c[j].mean() + 1e-3)))
    return best

def coins(A, x, zc, r, zt):
    """円の外がわの「すみ」の色: 本当のアーチなら壁と同じ、四角い入口なら中と同じ → −1（四角）〜 1（アーチ）"""
    h, w = A.shape[:2]; f = lambda a0, a1, b0, b1: A[max(0, int((zt - zc - b1 * r) * K)):max(0, int((zt - zc - b0 * r) * K) + 1), max(0, int((x + a0 * r) * K)):max(0, int((x + a1 * r) * K) + 1)].reshape(-1, 3); R = []
    t = np.radians(np.linspace(33, 57, 7)); q = np.linspace(.70, .91, 5); m = lambda c: np.median(c, 0) if len(c) > 2 else None
    for e in (-1, 1):
        b = lambda a0, a1, z0, z1: m(f(*(sorted((e * a0, e * a1))), z0, z1)); ou = b(.76, .98, .74, .98); px = np.round((x + e * np.outer(q, np.cos(t)) * r) * K).astype(int).ravel(); py = np.round((zt - zc - np.outer(q, np.sin(t)) * r) * K).astype(int).ravel(); g = (px >= 0) & (px < w) & (py >= 0) & (py < h); de_ = m(A[py[g], px[g]]); co = b(1.10, 1.32, .05, .75); ha = b(.35, .98, 1.12, 1.35)
        if ou is None or de_ is None or co is None and ha is None: continue
        d1 = de(ou, de_); d2 = min(de(ou, c) for c in (co, ha) if c is not None) * .5 + np.mean([de(ou, c) for c in (co, ha) if c is not None]) * .5; R.append((d1 - d2) / (d1 + d2 + 4))
    return round(float(min(R) * .6 + np.mean(R) * .4), 2) if R else -1.

NOMS_ARC = ('coins', 'g', 'demi', 'demi_min', 'plat', 'plat_min', 'mont', 'mont_min', 'bas', 'bas_min', 'demi-plat', 'demi-mont', 'demi-bas', 'remp', 'r')
def bord(I, xs, zs, nx, nz, zt, d=.10):
    """線（xs, zs、外向き nx, nz）に沿った、そろった色の変わり方の強さ"""
    h, w = I.shape[:2]; f = lambda e: I[np.clip(np.round((zt - zs - e * nz) * K).astype(int), 0, h - 1), np.clip(np.round((xs + e * nx) * K).astype(int), 0, w - 1)]; q = f(d) - f(-d); m = q.mean(0); n = np.linalg.norm(m) + 1e-3; c = q @ (m / n); return float(np.clip(c, -4, 30).mean() * .5 + np.percentile(c, 30) * .5)
def traits_arc(A, x, zc, r, g, zt, b):
    """アーチか四角かを見分ける特徴。半円のわき・上のすみの横線と縦線・浅い弓形 の、どれに境目があるか"""
    I = A * np.float32([1, 1.6, 1.3]); S = []; t = np.radians(np.linspace(16, 58, 13))
    for e in (-1, 1):
        demi = max(bord(I, x + e * np.cos(t) * q, zc + dz + np.sin(t) * q, e * np.cos(t), np.sin(t), zt) for q in (r - .12, r - .04, r + .04, r + .12) for dz in (-.1, 0., .1)); u = np.linspace(.62, .97, 9) * r
        plat = max(bord(I, x + e * u, np.full_like(u, z), np.zeros_like(u), np.ones_like(u), zt) for z in zc + r * np.arange(.55, 1.45, .07)); v = np.linspace(.42, .92, 9) * r
        mont = max(bord(I, np.full_like(v, x + e * q), zc + v, np.full_like(v, e), np.zeros_like(v), zt) for q in r * np.arange(.82, 1.2, .05)); R_ = 1.3 * r; a = np.radians(np.linspace(40, 62, 9))
        bas = max(bord(I, x + e * np.cos(a) * R_ * k, z + (np.sin(a) - 1) * R_ * k, e * np.cos(a), np.sin(a), zt) for k in (1., 1.25) for z in zc + r * np.arange(.6, 1.25, .08)); S.append((demi, plat, mont, bas))
    S = np.array(S); m, n = S.mean(0), S.min(0); return [coins(A, x, zc, r, zt), g, m[0], n[0], m[1], n[1], m[2], n[2], m[3], n[3], (m[0] - m[1]) / (m[0] + m[1] + 3), (m[0] - m[2]) / (m[0] + m[2] + 3), (m[0] - m[3]) / (m[0] + m[3] + 3), 2 * r / max(b[2] - b[0], .5), r]

ARC_M, ARC_S = np.array([0.266, 24.321, 15.877, 12.376, 26.828, 23.595, 13.623, 8.690, 16.948, 13.971, -0.244, 0.072, -0.063, 0.983, 1.298]), np.array([0.329, 10.910, 9.746, 9.683, 10.576, 11.432, 8.708, 8.233, 7.919, 7.570, 0.339, 0.321, 0.180, 0.162, 0.428])      # 目で確かめた 241 か所から決めた重み
ARC_2, ARC_1 = np.array([0.209, -0.109, 0.442, 0.437, -0.541, 0.112, -0.468, 0.103, 0.352, 0.316, 0.951, 0.807, 0.504, -0.193, 0.492, -1.450]), np.array([0.581, -0.225, 0.239, 0.495, -0.622, 0.293, -0.672, 0.352, 0.492, 0.457, 0.634, 0.512, -0.258, 0.334, 0.525, -0.431])
def forme(A, a, zt, b):
    """見つけた円 → 本当の半円なら [中心 s, 中心 z, 半径, 強さ]、ゆるい弓形なら .16（幅との比）、四角なら None"""
    z = np.r_[(np.array(traits_arc(A, *a[:4], zt, b)) - ARC_M) / ARC_S, 1.]; p2, p1 = 1 / (1 + math.exp(-float(z @ ARC_2))), 1 / (1 + math.exp(-float(z @ ARC_1))); return [*r2(*a[:3]), round(p2 * 100)] if p2 > .62 else .16 if p1 > .62 else None

def arc_ok(a, s0, s1, z1, zg):
    """見つけた円が、入口（s0〜s1、上 z1）のアーチとして筋が通っているか"""
    x, zc, r, g, q = a; w = s1 - s0
    if g < 5.5 or q < .5 or zc < zg + 1.1 or abs(x - (s0 + s1) / 2) > max(.3, .22 * w) or 2 * r < .84 * w or zc + r < z1 - .15: return False
    d = z1 - zc; m = math.sqrt(max(r * r - d * d, 0)) if d > 0 else r                # 入口の上の高さでの、円の半分の幅
    return True if m > .40 * w else g > 9.5 and zc + r - z1 < .25                    # 入口の枠がアーチ全体を囲んでいる時は、はっきりした円だけ

def chevauche(a, b): return max(0., min(a[2], b[2]) - max(a[0], b[0])) * max(0., min(a[3], b[3]) - max(a[1], b[1]))
aire = lambda a: max(0., a[2] - a[0]) * max(0., a[3] - a[1])

def releve(v, o, n, txt=None):
    im, zt = OV.image(v); H, W_ = im.shape[:2]; h, w = int(H * K / P), int(W_ * K / P)
    if h < 30 or w < 24: return None
    sm = cv2.resize(im, (w, h), interpolation=cv2.INTER_AREA); L = v['len']; zg = float(np.median(v['zg'])); cov = couvre(v, h, w, zt); A = TE.lab(sm).reshape(h, w, 3); Y = lambda z: int(np.clip(round((zt - z) * K), 0, h)); X = lambda s: int(np.clip(round(s * K), 0, w)); D = [d for d in (o or {}).get('o', [])]; zb = zt - h / K
    bx = lambda d: (d[1], d[2], d[3], d[4]); Ht = zt - zg
    # ---- 枠を種類ごとにより分ける（s, z は m）
    S, Q, F_, N, G, C, Bb = [], [], [], [], [], [], []
    for d in sorted(D, key=lambda d: -d[5]):
        k, s0, z0, s1, z1, cf = d[:6]; ww, hh = s1 - s0, z1 - z0
        if k == 's':
            if z0 < zg + 1.8 and z1 < zg + 6.3 and ww > 1. and hh > 1.5 and cf > .12 and not (ww > .9 * L and hh > .75 * Ht and L > 6): S.append(d)
        elif k in 'da':
            if z0 < zg + 1.3 and hh > 1.55 and .6 < ww < 5. and z1 < zg + 6.3 and cf > .12: Q.append(d)
            elif z0 > zg + 1.6 and .45 < ww < 4.2 and .5 < hh < 4.4 and cf > .10 and not any(chevauche(bx(d), bx(f)) > .45 * min(aire(bx(d)), aire(bx(f))) for f in F_): F_.append(d)
        elif k == 'w' and .35 < ww < 4.6 and .4 < hh < 4.4 and cf > .09: F_.append(d)
        elif k == 'n' and cf > .12 and ww > .8 and z0 > zg + 1.7: N.append(d)
        elif k == 'g' and cf > .14: G.append(d)
        elif k == 'c' and cf > .08: C.append(d)
        elif k == 'b' and cf > .08 and z0 > zg + 1.6: Bb.append(d)
    # ---- 壁だけの所
    M = cov > .5
    for d in S + Q + F_ + N + G + Bb: e = .07 if d[0] in 'wd' else .03; M[Y(d[4] + e):Y(d[2] - e), X(d[1] - e):X(d[3] + e)] = 0
    M[Y(zg + .25):] = 0; M[:Y(zt - .25)] = 0
    lum = A[..., 0]
    # 段ごとの色: 25 cm ごとの色 → 1 階と上で色が変わる高さをさがす
    st = int(K * .25); nr = h // st; rw = np.full((nr, 3), np.nan)
    for r in range(nr):
        m = M[r * st:(r + 1) * st]
        if m.sum() > .10 * m.size: rw[r] = np.median(A[r * st:(r + 1) * st][m], 0)
    zr = zt - (np.arange(nr) + .5) * st / K; ok = ~np.isnan(rw[:, 0]); cut = None
    if ok.sum() > 12:
        best = 0
        for zc in np.arange(zg + 2.25, min(zg + 6.6, zt - 1.5), .25):
            a, b = rw[ok & (zr < zc) & (zr > zc - 3.2)], rw[ok & (zr > zc) & (zr < zc + 4.5)]
            if len(a) < 4 or len(b) < 4: continue
            ma, mb = np.median(a, 0), np.median(b, 0); dd = de(ma, mb); sp = np.median([de(q, ma) for q in a]) + np.median([de(q, mb) for q in b]); g = dd - .8 * sp
            if g > best and dd > 10: best, cut = g, zc
        if best < 5: cut = None
    Z = [(zb, cut), (cut, zt)] if cut else [(zb, zt)]; zones = []; Mw = np.zeros((h, w), bool); BQ = brique(v, zg, M, zt)
    for a, b in Z:
        y0, y1 = Y(b), Y(a); q = A[y0:y1][M[y0:y1]]; T = TE.deux(q) if len(q) > 150 else []
        for c, _ in T: Mw[y0:y1] |= np.linalg.norm((A[y0:y1] - c) * WL, axis=2) < 12.
        bq = [x for x in BQ if a <= x[0] <= b]; zones.append([round(a, 2), round(b, 2), [[*r1(c), round(s, 2)] for c, s in T], [round(float(np.median([x[1] for x in bq])), 1), round(float(np.median([x[2] for x in bq])), 3), len(bq)] if bq else None])
    if not any(z[2] for z in zones): return None
    base = lambda z: next((q[2][0][:3] for q in zones if q[2] and q[0] <= z <= q[1]), next(q[2][0][:3] for q in zones if q[2])); murs = lambda z: next((q[2] for q in zones if q[2] and q[0] <= z <= q[1]), next(q[2] for q in zones if q[2]))
    dm = lambda c, z: min(de(c, q[:3]) for q in murs(z))                          # 壁の色との差（日なた・日かげの近いほう）
    reg = lambda I, s0, z0, s1, z1: I[Y(z1):max(Y(z0), Y(z1) + 1), X(s0):max(X(s1), X(s0) + 1)]
    vu = lambda *q: float(reg(cov, *q).mean()) if reg(cov, *q).size else 0.
    def med(s0, z0, s1, z1, p=None):
        q = reg(A, s0, z0, s1, z1).reshape(-1, 3)
        return None if len(q) < 4 else np.median(q, 0) if p is None else q[np.argsort(q[:, 0])[int(p * (len(q) - 1))]]
    # ---- 店と扉・窓（trame.py: 階と列の並びとして読む）
    T_ = TM.Mur(A, cov, L, zg, zt, murs); zf = TM.bas_etage(D, T_); sh, pt = TM.rez(D, T_, zf); PB = sh + pt; fe = TM.fenetres(D, T_, PB, [[*bx(d), d[5]] for d in Bb]); Bb += [['b', *b] for b in T_.bal]
    def rangs(fe):
        R = []
        for e in sorted(fe, key=lambda e: e[1] + e[3]):
            zc, hh = (e[1] + e[3]) / 2, e[3] - e[1]; q = next((q for q in R if abs(np.median([(g[1] + g[3]) / 2 for g in q]) - zc) < .42 and abs(np.median([g[3] - g[1] for g in q]) - hh) < .55), None); (q.append(e) if q else R.append([e]))
        return R
    GR = cv2.GaussianBlur(cv2.cvtColor(im, cv2.COLOR_BGR2GRAY), (0, 0), 1.3).astype(np.float32); fen = []
    for q in rangs(fe):                                                          # 同じ階の窓は高さと幅をそろえる
        a, b = (float(np.median([g[j] for g in q])) for j in (1, 3)); wm = float(np.median([g[2] - g[0] for g in q]))
        for g in q:
            g[1], g[3] = a, b; m = (g[0] + g[2]) / 2
            if abs(g[2] - g[0] - wm) < .35: g[0], g[2] = m - wm / 2, m + wm / 2
        R = np.array([toit(GR, (g[0] * P, (zt - g[3]) * P, g[2] * P, (zt - g[1]) * P)) for g in q]); R = np.median(R, 0); k = int(R.argmax()); arc = [0., .14, .3, .5][k] if k and R[k] > 1.3 * R[0] + 1 else 0.
        for g in q: fen.append((g, arc))
    # 窓の中: 閉まりぐあい・わくの色・左右の戸・ふち
    FE, cadre, VO, FT = [], [], [], []
    for g, arc in fen:
        s0, z0, s1, z1, cf, _ = g; ww, hh = s1 - s0, z1 - z0; zc = (z0 + z1) / 2; wl = base(zc)[0]; I = reg(A, s0 + .14 * ww, z0 + .08 * hh, s1 - .14 * ww, z1 - .08 * hh)
        if I.size < 60: continue
        Lr, sd = np.median(I[..., 0], 1), I[..., 0].std(1); cl = (Lr > max(46, .74 * wl)) & (sd < 9.5); nf = int(np.argmin(cl)) if not cl.all() else len(cl); fm = nf / len(cl); fc = None
        if fm > .12:
            pc = np.median(I[:nf, :, 0], 0); k3 = len(pc) // 3; creux = abs(float(np.median(pc[k3:-k3] if k3 else pc)) - (float(np.median(pc[:k3])) + float(np.median(pc[-k3:]))) / 2) if k3 else 0.
            if creux > 5.5 or pc.max() - pc.min() > 16: fm = 0.                  # ガラスに空が映っているだけ
        if fm > .12: fc = np.median(I[:nf].reshape(-1, 3), 0)
        elif de(np.median(I.reshape(-1, 3), 0), base(zc)) > 9 and I[..., 0].std() < 7.5 and np.median(I[..., 0]) > 30: fm, fc = 1., np.median(I.reshape(-1, 3), 0)           # 色のついた板戸が閉まっている
        else: fm = 0.
        if fc is not None and dm(fc, zc) < 8: fm, fc = 0., None
        p = I.reshape(-1, 3); p = p[np.argsort(p[:, 0])]
        if fm < .5 and p[len(p) // 3, 0] < 48: cadre.append(np.median(p[int(len(p) * .84):int(len(p) * .96)], 0))
        sd_ = []
        for sg in (-1, 1):                                                       # 左右: ふち（近く）・戸（少しはなれた所）・その外
            x = lambda a, b: sorted(((s0 if sg < 0 else s1) + sg * a, (s0 if sg < 0 else s1) + sg * b)); nr_, fr_, ou_ = (None if a < .02 or b > L - .02 else med(a, z0 + .15 * hh, b, z1 - .15 * hh) for a, b in (x(.03, .13), x(.2 * ww, .44 * ww), x(.56 * ww, .7 * ww)))
            a, b = x(.2 * ww, .46 * ww)
            if fr_ is not None and any(chevauche((a, z0, b, z1), e[:4]) > .3 * (b - a) * hh for e in [u[0] for u in fen if u[0] is not g] + PB): fr_ = None
            if fr_ is not None:
                bw = base(zc); d = dm(fr_, zc); ab = float(np.hypot(*(np.asarray(fr_[1:]) - bw[1:])))
                if d < 11 or (fr_[0] < bw[0] and ab < 6 and bw[0] - fr_[0] < 24) or (nr_ is not None and de(nr_, fr_) > 16) or (ou_ is not None and dm(ou_, zc) > .75 * d): fr_ = None
            sd_.append((nr_, fr_))
        ft = [q for q, _ in sd_ if q is not None]; fr_ = [(q, dm(q, zc)) for _, q in sd_ if q is not None]; vo = 0
        if len(fr_) == 2 and de(fr_[0][0], fr_[1][0]) < 13: vo = 2; VO.append((fr_[0][0] + fr_[1][0]) / 2)
        elif len(fr_): vo = 1
        t = [q[2] for q in T_.vol if abs(q[0] - (s0 + s1) / 2) < .3 and z0 < q[1] < z1]                                         # 枠として見つかった板戸
        if t: vo = 2; VO.append(t[0])
        up = med(s0 + .1 * ww, z1 + .03, s1 - .1 * ww, z1 + .15) if arc < .2 else None
        if not vo and len(ft) == 2: FT.append(((ft[0] + ft[1]) / 2, dm((ft[0] + ft[1]) / 2, zc), up))
        FE.append([*r2(s0, z0, s1, z1), arc, round(fm, 2), r1(fc) if fc is not None else None, vo, round(cf, 2)])
    vc = None; nv = sum(f[7] == 2 for f in FE)
    if nv >= 2 or nv == 1 and len(FE) <= 2:
        V_ = np.array(VO); m = np.median(V_, 0); k = np.array([de(q, m) < 16 for q in V_])
        if k.mean() > .5 and nv >= .2 * len(FE): vc = np.median(V_[k], 0)
    for f in FE: f[7] = int(vc is not None and f[7] == 2) if f[7] != 1 else int(vc is not None and nv > .35 * len(FE))
    tr = None
    if len(FT) >= 2 or len(FT) == 1 and len(FE) == 1:
        d = np.median([q[1] for q in FT]); c = np.median([q[0] for q in FT], 0)
        if d > 7.5 and np.median([de(q[0], c) for q in FT]) < 12: tr = [r1(c), .16, round(float(d), 1)]
    # ---- 看板の文字
    T = []
    for t, c, s0, z0, s1, z1, bg, fg in (TX.lis(v) if txt is None and TX.utile(o, zg) else txt or []):
        lt = sum(c_.isalpha() for c_ in t)
        if c < .72 or lt < 2 or lt < .5 * len(t) or z1 - z0 < .07 or z0 < zg + .9: continue
        T.append([t, s0, z0, s1, z1, bg, fg, c])
    for t in T:
        m, zc = (t[1] + t[3]) / 2, (t[2] + t[4]) / 2
        if not (zg + 2.1 < zc < zg + 4.9 and t[4] - t[2] > .11 and t[3] - t[1] > .5) or any(e[0] - .4 < m < e[2] + .4 for e in sh) or any(e[0] - .3 < m < e[2] + .3 and e[3] > t[2] - .3 for e in pt): continue
        x0, x1 = t[1] - .35, t[3] + .35
        for f in FE:                                                             # 上のアーチ窓の幅に合わせる
            if f[2] - f[0] > 1.5 and f[1] > t[2] - .3 and f[1] < t[4] + 1.2 and f[0] < m < f[2]: x0, x1 = min(x0, f[0]), max(x1, f[2])
        b = [max(x0, .05), zg + .1, min(x1, L - .05), t[2] - .05, .15]; u = reg(A, b[0] + .1, zg + .6, b[2] - .1, b[3] - .1)
        if b[2] - b[0] > 1.1 and vu(*b[:4]) > .5 and u.size and u[..., 0].std() > 8 and not any(chevauche(b, e[:4]) > .25 * aire(b) for e in sh + pt): sh.append(b); FE = [f for f in FE if chevauche(f, b) < .4 * aire(f)]
    for t in T:
        u = [e for e in sh if min(e[2], t[3]) - max(e[0], t[1]) > .3]
        if len(u) > 1 and t[2] > zg + 1.9 and max(e[0] for e in u) - min(e[2] for e in u) < .5: e = [min(q[0] for q in u), min(q[1] for q in u), max(q[2] for q in u), max(q[3] for q in u), max(q[4] for q in u)]; sh = [q for q in sh if q not in u] + [e]
    for e in list(sh):                                                           # 1 つの枠に、看板の色が違う店が並んでいる → 色の変わり目で分ける
        u = sorted([t for t in T if e[0] - .2 < (t[1] + t[3]) / 2 < e[2] + .2 and max(zg + 2.05, e[3] - 1.2) < (t[2] + t[4]) / 2 < e[3] + 1.3 and t[4] - t[2] > .12], key=lambda t: t[1]); cp = []
        for p_, q_ in zip(u[:-1], u[1:]):
            c0, c1 = (TE.lab(np.uint8([t[5][::-1]]))[0] for t in (p_, q_)); a_, b_ = (p_[1] + p_[3]) / 2, (q_[1] + q_[3]) / 2
            if p_[3] > q_[1] + .2 or de(c0, c1) < 16: continue
            z_ = (min(p_[2], q_[2]) - .1, max(p_[4], q_[4]) + .1); c = np.median(reg(A, a_, z_[0], b_, z_[1]), 0); n_ = len(c)
            if n_ < 12: continue
            J_ = [np.linalg.norm((c[:i] - np.median(c[:i], 0)) * WL, axis=1).clip(0, 25).sum() + np.linalg.norm((c[i:] - np.median(c[i:], 0)) * WL, axis=1).clip(0, 25).sum() for i in range(3, n_ - 3)]; cp.append(a_ + (3 + int(np.argmin(J_))) / K)
        cp = [x for x in cp if e[0] + 1.3 < x < e[2] - 1.3]
        if cp: sh.remove(e); v_ = [e[0], *cp, e[2]]; sh += [[a_, e[1], b_, e[3], e[4]] for a_, b_ in zip(v_[:-1], v_[1:])]
    # 店: ガラスの上のふち・わくの色・看板の色
    BO, PO_ = [], []
    for s0, z0, s1, z1, cf in sh:
        ww = s1 - s0; tx = [t for t in T if s0 - .5 < (t[1] + t[3]) / 2 < s1 + .5 and z1 - 1.3 < (t[2] + t[4]) / 2 < z1 + 1.5 and t[4] - t[2] > .1]; zv, zs = z1 - .02, z1
        hi = [t for t in tx if (t[2] + t[4]) / 2 > max(zg + 2.05, z1 - 1.)]
        if hi:
            lo = min(t[2] for t in hi); tp = max(t[4] for t in hi); zs = max(z1, tp + .1); zv = min(z1, lo - .07) if lo > zg + 2. else z1 - .02
        else:
            g = [d for d in G if s0 - .3 < (d[1] + d[3]) / 2 < s1 + .3 and d[2] > zg + 2. and z1 - 1. < (d[2] + d[4]) / 2 < z1 + 1.3 and d[3] - d[1] > .35 * ww]
            if g: zv, zs = min(z1, g[0][2] - .04), max(z1, g[0][4] + .04)
            else:                                                                # 枠の上に、まだ壁と違う色が続いていれば、そこまでが店（上の 1 色の帯は看板の板）
                q = reg(A, s0 + .1 * ww, z1 - .1, s1 - .1 * ww, min(z1 + 1.6, zf - .25, zt - .1)) if z1 + .3 < min(zf - .25, zt - .1) else A[:0]
                if q.shape[0] > 6 and q.shape[1] > 6:
                    k_ = np.min([np.linalg.norm((q - np.array(u_[:3], np.float32)) * WL, axis=2) for u_ in murs(z1 + .3)], 0) > 11; k_ = k_.mean(1)[::-1]; n_ = int(np.argmax(k_ < .72)) if (k_ < .72).any() else len(k_)
                    if n_ / K > .32:
                        z9 = z1 - .1 + n_ / K; u_ = reg(A, s0 + .1 * ww, z1 + .02, s1 - .1 * ww, z9 - .04); gl = reg(A, s0 + .1 * ww, max(zg + .6, z1 - 1.), s1 - .1 * ww, z1 - .05); zs = z9
                        if not (u_.size and u_[..., 0].std() < 9 and de(np.median(u_.reshape(-1, 3), 0), np.median(gl.reshape(-1, 3), 0)) > 9): zv = z9 - .02
        zs = min(zs, zg + 6.4); zv = float(np.clip(zv, zg + 1.9, zs)); e = min(.16, .08 * ww); wb = [q for q in (med(s0 + .02, zg + .5, s0 + e, zv - .2), med(s1 - e, zg + .5, s1 - .02, zv - .2), med(s0 + .2, zg + .12, s1 - .2, zg + .32)) if q is not None]
        wc = np.median(wb, 0) if wb else None; en = (np.median([TE.lab(np.uint8([t[5][::-1]])) [0] for t in hi], 0) if hi else med(s0 + .05 * ww, zv + .06, s1 - .05 * ww, zs - .05) if zs - zv > .25 else None)
        ar = None
        if 1.3 < ww < 5.6:
            x, zc, r, g, q = arche(A, (s0 + s1) / 2, max(ww, 1.7), max(zg + 1.3, z1 - 1.9), min(zg + 5., z1 + 1.1), zt)
            if arc_ok((x, zc, r, g, q), s0, s1, z1, zg): ar = forme(A, (x, zc, r, g), zt, (s0, z0, s1, z1))
        if en is not None and zs - zv > .15:
            u_ = reg(A, s0 + .04 * ww, zv + .05, s1 - .04 * ww, zs - .04)
            if u_.shape[0] > 2 and u_.shape[1] > 8:
                c_ = np.median(u_, 0); k_ = np.array([de(q, en) < 15 or dm(q, zg + 3.2) > 10 and de(q, en) < 24 for q in c_]).mean(); en0 = en; w_ = dm(en, zg + 3.2)
                if k_ < .5 and w_ > 8: en = None
        I = reg(A, s0 + .15 * ww, zg + .4, s1 - .15 * ww, zv - .25).reshape(-1, 3); ci = np.median(I, 0) if len(I) > 30 else None; wl = base(zg + 1.5)[0]; fe_ = int(len(I) > 30 and I[:, 0].std() < 7.5 * max(wl, 40) / 62 and (ci[0] > .74 * wl or ci[0] > 24 and np.hypot(ci[1], ci[2]) > 13))
        if not hi and ci is not None and wc is not None and (ww < 1.75 and de(ci, wc) < 13 or ww < 3.6 and de(ci, wc) < 7 and type(ar) is not list and I[:, 0].std() < 9) and not any(t[2] > zg + 2. for t in tx): PO_.append([*r2(s0, max(z0, zg), s1, z1), ar, r1(ci), round(cf, 2)]); continue
        BO.append([*r2(s0, max(z0, zg), s1, zs, zv), r1(wc) if wc is not None else None, r1(en) if en is not None else None, ar, round(cf, 2), r1(ci) if ci is not None else None, fe_])
    for b in BO:                                                                 # アーチの中の半円の窓は、店の一部
        if type(b[7]) is list: x, zc, r, _ = b[7]; FE = [f for f in FE if not (abs((f[0] + f[2]) / 2 - x) < r + .3 and f[3] < zc + r + .6 and f[1] > zg + 1.6 and chevauche(f, (x - r, zg, x + r, zc + r)) > .12 * aire(f))]
        FE = [f for f in FE if chevauche(f, b) < .3 * aire(f)]
    PO = PO_
    for s0, z0, s1, z1, cf in pt:
        ww, hh = s1 - s0, z1 - z0; c = med(s0 + .16 * ww, zg + .25, s1 - .16 * ww, min(z1, zg + 2.1) - .1); f = reg(Mw, s0 + .12 * ww, z0 + .2, s1 - .12 * ww, z1 - .3)
        if c is None or (f.size and f.mean() > .8 and cf < .18) or vu(s0, z0, s1, z1) < .3: continue
        ar = None
        if 1.5 < ww < 5.2:
            x, zc, r, g, q = arche(A, (s0 + s1) / 2, ww, max(zg + 1.3, z1 - 1.9), min(zg + 4.6, z1 + .8), zt)
            if arc_ok((x, zc, r, g, q), s0, s1, z1, zg): ar = forme(A, (x, zc, r, g), zt, (s0, z0, s1, z1))
            if type(ar) is list: FE = [f for f in FE if not (abs((f[0] + f[2]) / 2 - x) < .75 * r and f[3] < zc + r + .35 and f[1] > zg + 1.6)]
        PO.append([*r2(s0, max(z0, zg), s1, z1), ar, r1(c), round(cf, 2)])
    # ---- 日よけ
    NO = []
    for d in N:
        b = bx(d)
        if any(chevauche(b, e[:4]) > .4 * min(aire(b), aire(e[:4])) for e in NO): continue
        c = TE.mode(reg(A, *b).reshape(-1, 3))
        if c is None or dm(c[0], (b[1] + b[3]) / 2) < 9: continue
        NO.append([*r2(*b), r1(c[0])])
    # ---- 横の帯: 窓のない列の 62 % 以上で、壁と違う同じ色の段
    RG = []; f_ = np.zeros((h, w), bool)
    for e in [f[:4] for f in FE] + PB + [bx(d) for d in N + G]: f_[Y(e[3] + .05):Y(e[1] - .05), X(e[0] - .05):X(e[2] + .05)] = 1
    lib = (cov > .5) & ~f_; dif = lib & ~Mw; nl = lib.sum(1); fr = np.where(nl > .25 * w, dif.sum(1) / np.maximum(nl, 1), 0); y = 0
    while y < h:
        if fr[y] < .62: y += 1; continue
        a = y
        while y < h and fr[y] >= .5: y += 1
        t = (y - a) / K; z1, z0 = zt - a / K, zt - y / K
        if .06 < t < 1.9 and z0 > zg + 1.8:
            c = np.median(A[a:y][dif[a:y]], 0); k = dif[a:y].mean(0) + f_[a:y].mean(0) > .5; i = np.flatnonzero(k)
            if dm(c, (z0 + z1) / 2) > 8: RG.append([z0, z1, c, i[0] / K if len(i) else 0., (i[-1] + 1) / K if len(i) else L])
    # ---- バルコニー: 窓の下のほう（または、すぐ下）にある横長の枠や帯。手すりの所の色とむらで種類を決める
    def grille(b):
        """鉄や石の手すりは縦の線が多い。影や蛇腹は横の線だけ"""
        u = reg(A, b[0] + .05, b[1] + .05, b[2] - .05, b[3] - .05)[..., 0]
        if min(u.shape[:2], default=0) < 8: return False
        ve, ho = float(np.abs(np.diff(u, axis=1)).mean()), float(np.abs(np.diff(u, axis=0)).mean()); return ve > 1.6 and ve > .63 * ho
    BA = []; cand = [(bx(d), d[5], d[0]) for d in Bb] + [(bx(d), d[5] * .8, 'c') for d in C] + [((r[3], r[0], r[4], r[1]), .3, 'r') for r in RG if r[1] - r[0] > .5]
    for b, cf, k in sorted(cand, key=lambda q: -(q[1] + .02 * min(q[0][2] - q[0][0], 12))):
        b = (max(b[0], 0.), b[1], min(b[2], L), b[3]); ww, hh = b[2] - b[0], b[3] - b[1]
        dv = [f for f in FE if min(f[2], b[2]) - max(f[0], b[0]) > .55 * (f[2] - f[0]) and b[1] - (.12 if k == 'r' else .35) < f[1] < b[3] + .3 and b[3] < f[3] - .35 and f[3] - b[1] < 4.3]
        if ww < .8 or b[1] < zg + 2. or hh < .45: continue
        if k != 'b' and (any(chevauche(b, (q[0], zg, q[2], max(q[3], q[7][1] + q[7][2] if type(q[7]) is list else 0))) > .12 * ww * hh for q in BO) or any(min(b[2], e[2]) - max(b[0], e[0]) > .3 * ww and -2.1 < b[1] - e[1] < 2.1 for e in BA)): continue
        if not dv:                                                               # 窓が見つからない: 長くて、暗くて細かい模様（鉄の手すり）の時だけ
            if not (ww > 1.6 and .5 < hh < 1.9 and b[3] < zt - 1.5 and b[1] > zg + 2.9 and (k == 'b' and cf > .2 or ww > 2.6 and grille(b))): continue
        elif k != 'b' and not grille(b): continue
        z1 = min(b[3], min(f[1] for f in dv) + 1.2) if dv else b[3]; z0 = max(b[1], z1 - 1.1)
        if dv: z0 = min(z0, max(b[1], float(np.median([f[1] for f in dv])) - .02)) if z1 - float(np.median([f[1] for f in dv])) > .6 else z0
        if any(chevauche((b[0], z0, b[2], z1), e[:4]) > .3 * min(ww * (z1 - z0), aire(e)) for e in BA): continue
        u = reg(A, b[0] + .04, z0 + .1, b[2] - .04, z1 - .06); m = np.ones(u.shape[:2], bool)
        for f in FE:
            if f[1] < z1 and f[3] > z0 - 1: m[:, max(0, X(f[0]) - X(b[0] + .04)):max(0, X(f[2]) - X(b[0] + .04))] = 0
        q = u[m] if m.sum() > 40 else u.reshape(-1, 3)
        if len(q) < 20: continue
        wl = base(z0 + .5); lm = np.median(q, 0); sd = float(q[:, 0].std()); dk = q[np.argsort(q[:, 0])][:max(8, len(q) // 4)]; dq = de(lm, wl)
        if sd < 5.5 and dq > 8: t, c = 'plein', lm
        elif lm[0] > wl[0] + 3 and sd < 16: t, c = 'pierre', lm
        else: t, c = 'fer', np.median(dk, 0)
        un = len(dv) <= 1 and ww < (1.7 * (dv[0][2] - dv[0][0]) if dv else 1.6); dl = med(b[0] + .05, z0 - .22, b[2] - .05, z0 - .04); dal = not un or (dl is not None and dm(dl, z0) > 10 and hh > 1.15)
        for f in dv: f[1] = round(min(f[1], max(z0, f[1] - 1.1)), 2) if f[1] - z0 > .18 else f[1]                     # 手すりの後ろにかくれた窓の下のほう
        BA.append([*r2(b[0], z0, b[2], z1), t, r1(c), int(dal)])
    for f in FE:                                                                 # 窓の手すり: 下のほうだけに縦の線が多い
        s0, z0, s1, z1 = f[:4]; ga = 0
        if z0 > zg + 2.3 and z1 - z0 > 1.45:
            lo, hi = reg(A, s0 + .05, z0 + .05, s1 - .05, z0 + .92)[..., 0], reg(A, s0 + .05, z0 + 1.1, s1 - .05, min(z1 - .1, z0 + 2.))[..., 0]
            if min(lo.shape) > 7 and min(hi.shape) > 5: vl, hl, vu_ = (float(np.abs(np.diff(u_, axis=a_)).mean()) for u_, a_ in ((lo, 1), (lo, 0), (hi, 1))); ga = int(vl > 1.7 and vl > 1.25 * vu_ + .15 and vl > .6 * hl)
        f.append(ga)
    RG = [[*r2(r[0], r[1]), r1(r[2]), *r2(r[3], r[4]), int(r[2][0] < base(r[0])[0] - 9)] for r in RG if not any(min(r[1], e[3]) - max(r[0], e[1] - 1.3) > .4 * (r[1] - r[0]) and min(r[4], e[2]) - max(r[3], e[0]) > .3 * (e[2] - e[0]) for e in BA)]
    gz = [round(float(q), 2) for q in np.interp(np.linspace(0, 1, 7), np.linspace(0, 1, len(v['zg'])), v['zg'])] if np.ndim(v['zg']) and len(v['zg']) > 1 and np.ptp(v['zg']) > .12 else None
    so = None; b0 = np.array(base(zg + 1.6)); i = [r for r in range(nr) if zg + .2 < zr[r] < zg + 1.9][::-1]                   # 下から、壁と違う色が続く所（腰の石・塗り分け）
    if len(i) > 3 and ok[i[0]] and de(rw[i[0]], b0) > 9:
        j = 1
        while j < len(i) and ok[i[j]] and de(rw[i[j]], b0) > 8 and de(rw[i[j]], rw[i[0]]) < 12: j += 1
        if j < len(i): so = [round(float(zr[i[j - 1]] + .125), 2), r1(np.median(rw[i[:j]], 0))]
    cv = cov[Y(zt - .02):Y(zg + .3)]; vz = None
    if cv.size and cv.mean() < .94: nx, ny = max(1, round(L)), max(1, round(Ht)); q = cv2.resize(cv, (nx, ny), interpolation=cv2.INTER_AREA); vz = [nx, ny, ''.join('1' if a > .5 else '0' for a in q.ravel())]
    s = TE.sol(v['ids'][0]) if v.get('ids') else None; kd = str(TE.H_['k'][TE.H_['i'][v['ids'][0]]]) if s is not None else ''
    return dict(L=round(L, 2), zg=round(zg, 2), zt=round(zt, 2), q=round(float(v['q']), 2), m=round(float(v['miss']), 2), ns=round(float(s[:2] @ n), 2) if s is not None else None, el=round(float(s[2]), 2) if s is not None else None, k=kd, lu=round(float(v['lum'])), z=zones, f=FE, p=PO, b=BO, n=NO, e=T, g=BA, r=RG, v=r1(vc) if vc is not None else None, c=r1(np.median(cadre, 0)) if len(cadre) else None, t=tr, gz=gz, so=so, vu=vz, vt=VT.carte(im, zt, FE), no=round(float(np.percentile(A[..., 0][cov > .5], 1)), 1) if (cov > .5).sum() > 99 else None)

def run(a):
    X, Y = a[:2]; only = a[2] if len(a) > 2 else None; q = f'{OUT}/{X}_{Y}.json'; p = f'{W}/out/fac/{X}_{Y}'
    if only is None and os.path.exists(q): return a, 'deja'
    if not os.path.exists(p + '.pkl') or not os.path.exists(f'{W}/d3/ouv/{X}_{Y}.json'): return a, 'sans'
    F = pickle.load(open(p + '.pkl', 'rb')); A = np.load(p + '.sig.npy'); q2 = f'{W}/d3/ouv2/{X}_{Y}.json'; J = json.load(open(q2 if os.path.exists(q2) else f'{W}/d3/ouv/{X}_{Y}.json')); R = {}; er = 0
    q3 = f'{W}/d3/ocr/{X}_{Y}.json'; TT = json.load(open(q3)) if os.path.exists(q3) else {}
    J1 = json.load(open(f'{W}/d3/ouv/{X}_{Y}.json'))
    for k, o in J.items(): o['o'] = TM.unis(O2.sur(J1[k]) if k in J1 else [], o['o'] if os.path.exists(q2) else [])
    for i, v in F.items():
        if only is not None and i not in only: continue
        if not v or v['len'] < 1.5 or not v.get('ids') or i >= len(A) or str(i) not in J: continue
        try: r = releve(v, J[str(i)], A[i, 2:4].astype(float), TT.get(str(i), [] if only is None else None))
        except Exception as e:
            if only is not None: raise
            er += 1; r = None; print(a, i, repr(e)[:160], flush=True)
        if r: R[i] = r
    if only is not None: return R
    os.makedirs(OUT, exist_ok=True); json.dump(R, open(q + '.tmp', 'w'), separators=(',', ':')); os.replace(q + '.tmp', q); return a, len(R), er

if __name__ == '__main__':
    from multiprocessing import Pool
    with Pool(int(sys.argv[1]), maxtasksperchild=6) as p:
        for r in p.imap_unordered(run, [tuple(map(int, a.split(','))) for a in sys.argv[2:]]): print(r, flush=True)
