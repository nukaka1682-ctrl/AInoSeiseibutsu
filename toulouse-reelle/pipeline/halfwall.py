"""写真が一部しかない壁（木・塀・車・手前の家にかくれて、半分より多くが写っていない壁）を、写っている本物の部分と、同じ壁の色の無地とで仕上げる。
よその家の壁を借りるより、色も窓の位置も本物に近い。
  trim(r, ln, z1) -> 使える所だけを残した r（half=True、base=壁の色）、使えなければ None
  fill(ims, covs, bands, zg, base) -> 欠けた所を埋めた絵のリスト, 埋めた割合"""
import math, numpy as np, cv2, numba
d = 12.                                                                                        # 計算の細かさ（px/m）
st = lambda x, a, b: np.clip((x - a) / (b - a), 0, 1) ** 2 * (3 - 2 * np.clip((x - a) / (b - a), 0, 1))

def _grid(ims, covs, bands, zg):
    H = [max(4, int(round((b['zt'] - b['zb']) * d))) for b in bands]; w = max(8, int(round(ims[0].shape[1] / bands[0]['D'] * d)))
    lo = np.vstack([cv2.resize(i, (w, h), interpolation=cv2.INTER_AREA) for i, h in zip(ims, H)]); cv_ = np.vstack([cv2.resize(c, (w, h), interpolation=cv2.INTER_LINEAR) for c, h in zip(covs, H)]).astype(np.float32) / 255
    z = np.concatenate([b['zt'] - (np.arange(h) + .5) / h * (b['zt'] - b['zb']) for b, h in zip(bands, H)]); gl = np.interp(np.arange(w), np.linspace(0, w, len(zg)), zg); return lo, cv_, z, gl, H

def _base(L, m):
    """壁の地の色（対数）: いちばん多い明るさの所から始めて、近い色だけで平均し直す"""
    P = L[m]; y = P.mean(1); h, e = np.histogram(y, 40, (1.8, 5.6)); h = np.convolve(h * np.linspace(.8, 1.25, 40), [1, 2, 3, 2, 1], 'same'); y0 = e[int(h.argmax())] + .0475; b = np.median(P[np.abs(y - y0) < .14], 0)
    for _ in range(6): w = np.abs(P - b).max(1) < .20; b = P[w].mean(0) if w.sum() > 20 else b
    return b, float((np.abs(P - b).max(1) < .22).mean())

@numba.njit(cache=True)
def _rect(m):
    """m（真偽の格子）の中の、いちばん広い長方形 (y0, y1, x0, x1)"""
    n, w = m.shape; h = np.zeros(w + 1, np.int64); best = (0, 0, 0, 0, 0); st_ = np.zeros(w + 2, np.int64)
    for y in range(n):
        for x in range(w): h[x] = h[x] + 1 if m[y, x] else 0
        k = 0
        for x in range(w + 1):
            while k and h[st_[k - 1]] >= h[x]:
                k -= 1; hh = h[st_[k]]; x0 = st_[k - 1] + 1 if k else 0; a = hh * (x - x0)
                if a > best[0] and hh < 5 * (x - x0) and (x - x0) < 12 * hh: best = (a, y - hh + 1, y + 1, x0, x)
            st_[k] = x; k += 1
    return best[1:]

def trim(r, ln, z1, ref=None):
    """ref: 同じ建物のほかの壁の色（pack.shade の形）。大きくちがう時は、手前の別の物が写っていると見て使わない"""
    if not r or 'b' not in r or r['q'] is None or r['q'] < .15 or r.get('fin') or r['miss'] > .93: return None
    ims = [cv2.imdecode(np.frombuffer(b['im'], np.uint8), 1) for b in r['b']]; covs = [cv2.imdecode(np.frombuffer(b['cov'], np.uint8), 0) for b in r['b']]; lo, cv_, z, gl, H = _grid(ims, covs, r['b'], r['zg']); n, w = cv_.shape
    ab = z[:, None] - gl[None]; ht = z1 - float(np.median(gl)); lim = min(2.3, .5 * ht); wall = (ab > -.05) & (z[:, None] < z1 + .05); up = wall & (ab > lim); a = lo.astype(np.float32); L = np.log(a + 6)
    green = (a[..., 1] > 1.03 * a[..., 2] + 2) & (a[..., 1] > 1.12 * a[..., 0] + 4); g = (cv_ > .6) & wall; g &= ~(cv2.dilate(cv2.morphologyEx(green.astype(np.uint8), cv2.MORPH_OPEN, np.ones((3, 3), np.uint8)), np.ones((3, 3), np.uint8)) > 0)
    k = g & up; need = max(3.5, .16 * up.sum() / d / d)
    if k.sum() < need * d * d or np.median(a[k].mean(1)) < 40: return None
    base, fr = _base(L, k)
    if fr < .22 or np.exp(base).mean() < 50: return None
    if ref is not None:
        m = np.exp(base); q = math.hypot(math.log(m[2] / m[1]) - ref[0], math.log(m[0] / m[1]) - ref[1])
        if q > (.16 if fr < .45 else .30) or fr < .45 and math.log(m.mean()) < ref[2] - .55: return None
    D = L - base; Y = L.mean(-1); sd = np.sqrt(np.maximum(cv2.blur(Y * Y, (3, 3)) - cv2.blur(Y, (3, 3)) ** 2, 0)); sky = g & (D.mean(-1) > .22) & (L[..., 0] > L[..., 2] - .035) & (sd < .10); nc, lb, s, _ = cv2.connectedComponentsWithStats(sky.astype(np.uint8), connectivity=4); top_ = int(np.nonzero(wall.any(1))[0][0])
    for i in range(1, nc):
        if s[i][1] <= top_ + 2 and s[i][4] > 6: g[cv2.dilate((lb == i).astype(np.uint8), np.ones((5, 5), np.uint8)) > 0] = False
    e = np.maximum(np.abs(D.mean(-1)) / .30, np.abs(D - D.mean(-1, keepdims=True)).max(-1) / .10); odd = cv2.morphologyEx(((e > 1) & g).astype(np.uint8), cv2.MORPH_CLOSE, np.ones((3, 3), np.uint8)) > 0
    # 欠けた所のふちで切れている窓・ほかの物は、中途半端に残さない
    lost = wall & ~g; rim = cv2.dilate(lost.astype(np.uint8), np.ones((5, 5), np.uint8)) > 0; nc, lb, s, _ = cv2.connectedComponentsWithStats(odd.astype(np.uint8), connectivity=4); tot = g.sum()
    for i in range(1, nc):
        q = lb == i; t = (q & rim).sum()
        if t > max(3, .22 * 4 * math.sqrt(s[i][4])) and (s[i][4] < .4 * tot) or s[i][1] <= 2 and s[i][4] > 9 and D[q].mean() > .16: g[cv2.dilate(q.astype(np.uint8), np.ones((3, 3), np.uint8)) > 0] = False
    g = cv2.morphologyEx(g.astype(np.uint8), cv2.MORPH_OPEN, np.ones((7, 7), np.uint8)); nc, lb, s, _ = cv2.connectedComponentsWithStats(g, connectivity=4); keep = np.zeros((n, w), bool)
    for i in range(1, nc):                                                                     # 上のほう（塀より上）につながっている、広い所だけを使う
        q = lb == i; u = q & up
        if u.sum() > 1.6 * d * d and (np.abs(D[u]).max(1) < .28).mean() > .25: keep |= q
    if (keep & up).sum() < need * d * d * .8: return None
    if cv2.morphologyEx(keep.astype(np.uint8), cv2.MORPH_OPEN, np.ones((13, 13), np.uint8)).sum() < .55 * keep.sum(): return None      # ばらばらの切れはし
    hi, lw = wall & (ab > .60 * ht), up & (ab < .45 * ht)                                       # 上が写らず、下だけが写っている高い壁: 手前の低い建物が写っている
    if ht > 5.5 and keep[hi].mean() < .06 and lw.sum() > 0 and keep[lw].mean() > 1.5 * keep[hi].mean() + .05: return None
    o = dict(r); o['b'] = []; o['half'] = True; o['base'] = base; y = 0; bc = np.clip(np.exp(base) - 6, 0, 255)
    for b, c, h, im in zip(r['b'], covs, H, ims):                                              # 写っていない所は壁の地の色にしておく（あとの光ならしが、黒い所に引きずられないように）
        q = cv2.GaussianBlur(cv2.resize(keep[y:y + h].astype(np.float32), (im.shape[1], im.shape[0]), interpolation=cv2.INTER_LINEAR), (0, 0), .06 * b['D'])[..., None]; q = np.clip(q * 2, 0, 1); b = dict(b, im=cv2.imencode('.jpg', np.clip(im * q + bc * (1 - q), 0, 255).astype(np.uint8), [1, 95])[1].tobytes())
        m = cv2.resize(keep[y:y + h].astype(np.float32), (c.shape[1], c.shape[0]), interpolation=cv2.INTER_AREA); y += h; o['b'].append(dict(b, cov=cv2.imencode('.png', (c * (m > .5)).astype(np.uint8))[1].tobytes()))
    o['miss2'] = 1 - float((keep & wall).sum()) / max(1, wall.sum()); return o

def fill(ims, covs, bands, zg, seed=0):
    import regular as RG
    lo, cv_, z, gl, H = _grid(ims, covs, bands, zg); n, w = cv_.shape; above = z[:, None] > gl[None] - .05; src = (cv_ > .6) & above; L = np.log(lo.astype(np.float32) + 6); hole = ~src
    if src.sum() < 200: return ims, 1.
    base, _ = _base(L, src); D = L - base; sg = 1.48 * float(np.median(np.abs(D[src]).max(-1))); tol = float(np.clip(1.7 * sg, .25, .50)); ok = src & (np.abs(D).max(-1) < tol); s_ = 1.3 * d; bl = lambda q: cv2.GaussianBlur(q.astype(np.float32), (0, 0), s_, borderType=cv2.BORDER_REFLECT); wt = bl(ok); f = np.stack([bl(np.where(ok, D[..., j], 0)) for j in range(3)], -1) / (wt[..., None] + .04)
    rng = np.random.default_rng(seed); ns = lambda s, a: a * (lambda q: q / max(q.std(), 1e-6))(cv2.GaussianBlur(rng.normal(size=(n, w)).astype(np.float32), (0, 0), s)); F = base + f + (ns(1.2, .012) + ns(9, .018))[..., None]
    foot = st((.55 - (z[:, None] - gl[None])) / 1., 0, .5) * .10; F = F - foot[..., None]; P = np.where(src[..., None], L, F)
    plain = hole.copy(); tex = _texture(ims, bands, L - base - f, ok, z, tol); big = cv2.morphologyEx((hole & above & (z[:, None] - gl[None] > 2.6)).astype(np.uint8), cv2.MORPH_OPEN, np.ones((9, 9), np.uint8)) > 0
    sx = src.any(0).sum() / d; odd = (np.abs(D).max(-1) > tol) & src; al_ = _aligned(L, src); globals()['AL'] = al_; er = cv2.erode(src.astype(np.uint8), np.ones((3, 3), np.uint8)) > 0; of = RG.offsets(L, er.astype(np.float32), d) if src.sum() > 45 * d * d else []; globals()['OF'] = of[:6]
    if src.sum() > 45 * d * d and big.sum() > 6 * d * d and sx > 6 and al_ > .58 and any(v < .6 and (2.5 < abs(a) / d < 4.2 and abs(b) < 2 or 1. < abs(b) / d < 7 and abs(a) < 2) for a, b, v in of[:6]):                                          # 大きな建物: 写っている窓の並びを、欠けた所へ写す
        lo_ = lo.copy()
        for _ in range(3):                                                                     # 端まで届くように、写した所からも、もう一度写す
            q = big & ~er
            if q.sum() < 3 * d * d: break
            sm = RG.fill(lo_, q, er, z, gl, d); q = sm >= 0
            if q.sum() < 2 * d * d: break
            P[q] = L.reshape(-1, 3)[sm[q]] if _ == 0 else np.log(lo_.reshape(-1, 3)[sm[q]].astype(np.float32) + 6); lo_[q] = np.clip(np.exp(P[q]) - 6, 0, 255).astype(np.uint8); er |= q; plain &= ~q
    o = []; y = 0
    for im, c, b, h in zip(ims, covs, bands, H):
        hh, ww = im.shape[:2]; p = cv2.resize(P[y:y + h], (ww, hh), interpolation=cv2.INTER_CUBIC if hh > h else cv2.INTER_AREA); m = cv2.resize(src[y:y + h].astype(np.float32), (ww, hh), interpolation=cv2.INTER_LINEAR); y += h; k = max(1., .10 * b['D']); al = np.clip(cv2.GaussianBlur(m, (0, 0), k, borderType=cv2.BORDER_REFLECT) * 2 - 1, 0, 1)[..., None]
        fine = np.log(im.astype(np.float32) + 6); g = rng.normal(size=(hh, ww, 1)).astype(np.float32) * .014
        if tex is not None: g = _tile(tex, hh, ww, b, rng) * cv2.resize(plain[y - h:y].astype(np.float32), (ww, hh), interpolation=cv2.INTER_LINEAR)[..., None]
        o.append(np.clip(np.exp(fine * al + (p + g) * (1 - al)) - 6, 0, 255).astype(np.uint8))
    return o, float((hole & above).sum() / max(1, above.sum()))

def _aligned(L, src):
    """縦横にそろった模様（窓や床の線）の割合。ななめの線が多い絵は、この壁ではなく、奥や手前の建物"""
    y = cv2.GaussianBlur(L.mean(-1), (0, 0), .8); gx, gy = cv2.Sobel(y, cv2.CV_32F, 1, 0), cv2.Sobel(y, cv2.CV_32F, 0, 1); m = np.hypot(gx, gy); k = (cv2.erode(src.astype(np.uint8), np.ones((5, 5), np.uint8)) > 0) & (m > .35)
    if k.sum() < 60: return 0.
    a = np.degrees(np.arctan2(np.abs(gy[k]), np.abs(gx[k]))); e = np.minimum(m[k], 2.) ; return float(e[np.minimum(a, 90 - a) < 11].sum() / e.sum())

def _texture(ims, bands, R, ok, z, tol):
    """無地の所に敷く、壁の手ざわり（れんがの目地・しっくいのむら）: 写っている壁の、いちばん広い「窓のない」長方形から → (対数の細かい濃淡, px/m)"""
    m = cv2.erode((ok & (np.abs(R).max(-1) < .9 * tol)).astype(np.uint8), np.ones((5, 5), np.uint8)); y0, y1, x0, x1 = _rect(cv2.morphologyEx(m, cv2.MORPH_CLOSE, np.ones((3, 3), np.uint8)) > 0)
    if y1 - y0 < .6 * d or x1 - x0 < .6 * d: return None
    zt, zb = z[y0] + .5 / d, z[y1 - 1] - .5 / d; j = int(np.argmax([min(b['zt'], zt) - max(b['zb'], zb) for b in bands])); b, im = bands[j], ims[j]; f = im.shape[0] / (b['zt'] - b['zb']); a0, a1 = max(0, int((b['zt'] - min(zt, b['zt'])) * f)), min(im.shape[0], int((b['zt'] - max(zb, b['zb'])) * f)); fx = im.shape[1] / m.shape[1]
    t = np.log(im[a0:a1, int(x0 * fx):int(x1 * fx)].astype(np.float32) + 6)
    if min(t.shape[:2]) < 12: return None
    t = t - cv2.GaussianBlur(t, (0, 0), .16 * f, borderType=cv2.BORDER_REFLECT); k = min(.15, 1.4 * 1.48 * float(np.median(np.abs(t)))); return np.clip(t, -k, k), f            # ひび・しみなど、目立つ物はくり返さない

def _tile(tex, hh, ww, b, rng):
    """手ざわりの切れはしを、でたらめな所から切り出して、重ねながら敷く（同じ模様のくり返しに見えないように）"""
    t, f = tex; g = hh / (b['zt'] - b['zb']); H, W = max(8, int(round(hh / g * f))), max(8, int(round(ww / g * f))); s = int(min(t.shape[0], t.shape[1], 1.2 * f)) // 2 * 2; w = np.hanning(s + 2)[1:-1].astype(np.float32); w = np.outer(w, w); o = np.zeros((H + 2 * s, W + 2 * s, 3), np.float32); n = np.zeros((H + 2 * s, W + 2 * s), np.float32)
    for y in range(0, H + s, s // 2):
        for x in range(0, W + s, s // 2): a, c = rng.integers(0, t.shape[0] - s + 1), rng.integers(0, t.shape[1] - s + 1); q = t[a:a + s, c:c + s]; q = q[:, ::-1] if rng.random() < .5 else q; o[y:y + s, x:x + s] += q * w[..., None]; n[y:y + s, x:x + s] += w * w
    o = (o / np.sqrt(np.maximum(n, 1e-4))[..., None])[s // 2:s // 2 + H, s // 2:s // 2 + W]; return cv2.resize(o, (ww, hh), interpolation=cv2.INTER_LINEAR) if (hh, ww) != (H, W) else o
