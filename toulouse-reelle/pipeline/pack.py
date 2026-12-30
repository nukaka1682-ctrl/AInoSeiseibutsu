"""ゲーム用のタイル（125 m 四方）を書き出す。
使い方: python3 pack.py <並列> <出力フォルダ> <X,Y> [X,Y ...]     （X,Y は 250 m の升目の南西の角、L93）"""
import sys, os
for k in ('OMP_NUM_THREADS', 'OPENBLAS_NUM_THREADS'): os.environ.setdefault(k, '1')
import json, pickle, time, math, base64, numpy as np, cv2
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import *
import facades as F, facades_run as FR, charts as CH, tone as T, mesh as M, civil as CV, fmt as FM, alsace as AL, capitole as CAP, metro as MTO, saintpierre as SP, capfront as CF, lit as LT, regular as RG, tramrail as TRL, poteaux as PT, reverberes as RV, bas as BA, tours as TO, objets as OB, balises as BL, docks as DK, motos as MT, apports as AP, garde as GR, pavecol as PVC
import shapely, shapely.wkb, shapely.affinity, shapely.geometry as sg, mapbox_earcut as ec
from scipy.ndimage import distance_transform_edt
cv2.setNumThreads(1)
TS, SH, PAD, UVQ = 125., 2048, 6, 4                                       # タイルの大きさ、紙の大きさ、余白、UV の細かさ（1/4 px）
TOP = int(os.environ.get('GNH', 4096)) // 2                                                               # 地面・屋根の絵の大きさ
C100 = lambda a: np.round(np.asarray(a) * 100).astype(np.int64)

class Stale(Exception): pass                                                                 # 建物の一覧が変わって、壁の写真の番号が合わない（run_cells.py が作り直す）

def polys(g):
    if g.is_empty: return []
    if g.geom_type == 'Polygon': return [g]
    return [p for q in getattr(g, 'geoms', []) for p in polys(q)]

def earcut(p):
    """shapely の多角形 → 頂点 (n,2), 三角形 (m,3)（反時計回り）"""
    p = sg.polygon.orient(p); R = [np.array(r.coords)[:-1] for r in [p.exterior] + list(p.interiors)]; V = np.concatenate(R); e = np.cumsum([len(r) for r in R]).astype(np.uint32); t = ec.triangulate_float64(V.copy(), e).reshape(-1, 3).astype(int)
    if len(t): a, b, c = V[t[:, 0]], V[t[:, 1]], V[t[:, 2]]; k = (b[:, 0] - a[:, 0]) * (c[:, 1] - a[:, 1]) - (b[:, 1] - a[:, 1]) * (c[:, 0] - a[:, 0]) < 0; t[k] = t[k][:, ::-1]
    return V, t

class Geo:
    """頂点（整数の列）と三角形をためる"""
    def __init__(s): s.V = []; s.I = []; s.n = 0
    def add(s, V, I):
        if len(I): s.V.append(np.asarray(V)); s.I.append(np.asarray(I) + s.n); s.n += len(V)
    def out(s, cols, walk=False):
        """cols: 列の区切り {'p': 3, 'u': 2 ...}。差分にした整数の列"""
        if not s.V: return None
        V, inv = M.weld(np.concatenate(s.V)); I = inv[np.concatenate(s.I)]; k = (I[:, 0] != I[:, 1]) & (I[:, 1] != I[:, 2]) & (I[:, 0] != I[:, 2]); I = FM.walk(I[k]) if walk else I[k]; V, inv = weld_order(V, I); r = {}; j = 0
        for c, n in cols.items(): r[c] = M.delta(V[:, j:j + n]); j += n
        r['i'] = hwm(inv.ravel()); return r

def weld_order(V, I):
    u, i = np.unique(I.ravel(), return_index=True); o = u[np.argsort(i)]; m = np.zeros(len(V), int); m[o] = np.arange(len(o)); return V[o], m[I]

def hwm(i):
    """番号を「これまでの最大 + 1 との差」にする（小さい数になる）"""
    i = np.asarray(i); h = np.r_[0, np.maximum.accumulate(i)[:-1] + 1]; return (h - i).tolist()

# ---------------------------------------------------------------- 壁
def master(r, W=None):
    """壁の絵を 8 px/m で 1 枚につなぐ（色の計算用）"""
    w = max(2, int(r['len'] * T.DT)); I = []; K = []
    for b in r['b']:
        h = max(2, int(round((b['zt'] - b['zb']) * T.DT))); b['a'] = cv2.imdecode(np.frombuffer(b['im'], np.uint8), 1); I.append(cv2.resize(b['a'], (w, h), interpolation=cv2.INTER_AREA)); K.append(cv2.resize(cv2.imdecode(np.frombuffer(b['cov'], np.uint8), 0), (w, h), interpolation=cv2.INTER_AREA) / 255.)
    return np.vstack(I), np.vstack(K), (I[-1].shape[0] if len(I) > 1 else 0)

def rows(r):
    """master() の絵の、各行の高さ"""
    return np.concatenate([b['zt'] - (np.arange(h) + .5) / h * (b['zt'] - b['zb']) for b in r['b'] for h in [max(2, int(round((b['zt'] - b['zb']) * T.DT)))]])

def toned(r, target=math.log(138)):
    """光をならした帯の絵のリスト"""
    if r.get('fin'): return [cv2.imdecode(np.frombuffer(b['im'], np.uint8), 1) for b in r['b']]          # 仕上げずみの絵（橋）
    a, ok, hl = master(r); sh = r.get('sh'); a = a if sh is None else np.clip((a.astype(np.float32) + 6) * np.exp(sh) - 6, 0, 400); G, mr, ch = T.wall_gain(a, ok, hl, target=target, keep=.45, cc=.30, lt=r.get('lt')); G = G if sh is None else G + sh; y = 0; o = []
    for b in r['b']:
        im = T.unclip(b.pop('a').astype(np.float32)); h = max(2, int(round((b['zt'] - b['zb']) * T.DT))); g = cv2.resize(G[y:y + h], (im.shape[1], im.shape[0]), interpolation=cv2.INTER_LINEAR); y += h; o.append(np.clip(T.soft_clip((im + 6) * np.exp(g) - 6), 0, 255).astype(np.uint8))
    return o

def eave_width(w, bld, bx, by, res=.25):
    """軒の出: 壁の外側に、屋根と同じ高さの点があるかを点群の格子で測る"""
    return 0.

def complete(ims, covs, bands, zg):
    """写真が欠けた所（車・木・人のうしろ）を埋める。壁の足元は、柱や扉が下まで続くように、すぐ上の模様を下へのばす。それ以外は、同じ壁の同じ高さの別の場所から写す"""
    import ground as GR
    d = 12.; H = [max(4, int(round((b['zt'] - b['zb']) * d))) for b in bands]; w = max(8, int(round(ims[0].shape[1] / bands[0]['D'] * d))); lo = np.vstack([cv2.resize(i, (w, h), interpolation=cv2.INTER_AREA) for i, h in zip(ims, H)]); cv = np.vstack([cv2.resize(c, (w, h), interpolation=cv2.INTER_LINEAR) for c, h in zip(covs, H)]).astype(np.float32) / 255
    z = np.concatenate([b['zt'] - (np.arange(h) + .5) / h * (b['zt'] - b['zb']) for b, h in zip(bands, H)]); gl = np.interp(np.arange(w), np.linspace(0, w, len(zg)), zg); above = z[:, None] > gl[None] - .05; hole = (cv < .5) & above; src = cv2.erode(((cv > .7) & above).astype(np.uint8), np.ones((3, 3), np.uint8)) > 0; fr = hole.sum() / max(above.sum(), 1)
    if fr < .004 or src.sum() < 400: return ims, fr
    n = len(z); hole = cv2.dilate(hole.astype(np.uint8), np.ones((3, 3), np.uint8)) > 0; hole |= ~above; down = np.full((n, w), -1, np.int32); L = np.log(lo.astype(np.float32) + 6).mean(-1); sg_ = np.zeros((n, w), bool)
    # 足元: 幅 1 m ごとに、穴のすぐ上の、縦に変化の少ない帯をくり返す
    low = np.zeros(w, int); bad = hole & above
    for x in range(w):
        ys = np.nonzero(above[:, x])[0]
        if not len(ys): low[x] = n; continue
        y = ys[-1]; g = 0; t = y + 1                                                       # 下から上へ。1 m 続けて写っている所まで
        while y >= 0 and g < 9:
            if bad[y, x]: t = y; g = 0
            else: g += 1
            if z[y] - gl[x] > 3.4: break
            y -= 1
        low[x] = t - (2 if t <= ys[-1] else 0)
    k = max(1, int(round(w / 12.))); e = np.linspace(0, w, k + 1).astype(int); prv = None
    for a, b in zip(e[:-1], e[1:]):
        a_, b_ = max(0, a - 1), min(w, b + 1); t = int(low[a_:b_].min()); ht = z[min(max(t, 0), n - 1)] - gl[a:b].mean()
        if t >= n or not bad[max(t, 0):, a:b].any(): continue
        if ht > 2.7 or t < 6: continue
        best = None; ref = L[max(t - 2, 0):max(t, 1), a:b].mean(0)
        for hs in (2, 3, 4, 6, 8):                                                             # くり返しは折り返し（継ぎ目が出ない）。文字のように横に細かい模様のある帯は避ける
            for y1 in range(t, max(hs, t - 14), -1):
                q = L[y1 - hs:y1, a:b]
                if hole[y1 - hs:y1, a:b].mean() > .12: continue
                v = np.abs(np.diff(q, axis=0)).mean() * 1.6 + np.abs(np.diff(q, axis=1)).mean() * .5 + np.abs(q - ref[None]).mean() * .8 + (t - y1) * .004 - hs * .006 + (.03 if prv and prv != (t - y1, hs) else 0)
                if best is None or v < best[0]: best = (v, y1, hs)
        if best is None: continue
        _, y1, hs = best; prv = (t - y1, hs); r = np.arange(t, n); k_ = (r - t) % (2 * hs); sy = y1 - 1 - np.where(k_ < hs, k_, 2 * hs - 1 - k_); down[t:n, a:b] = sy[:, None] * w + np.arange(a, b)[None]; sg_[t:n, a:b] = True
    hole |= sg_; src &= ~hole; g = np.broadcast_to(z[:, None, None], (n, w, 1)).astype(np.float32); g = np.concatenate([g, g * 0, g * 0], -1); rest = hole & ~sg_ & above; sm = None; hi = rest & (z[:, None] - gl[None] > 2.9)
    nc, lb, st_, _ = cv2.connectedComponentsWithStats(hi.astype(np.uint8)); big = np.isin(lb, [i for i in range(1, nc) if st_[i][4] > 5 * d * d and min(st_[i][2:4]) > 1.3 * d])                     # 大きな欠けは、窓の並びを写す
    if big.any(): sm = RG.fill(lo, big, src, z, gl, d); big &= sm >= 0; rest &= ~big
    if rest.any() and src.sum() > 200: nn, _ = GR.fill_holes(np.log(lo.astype(np.float32) + 6), g, hole, src, gw=.8, levels=min(4, max(2, int(math.log2(max(8, min(lo.shape[:2])) / 12)))), iters=4)
    else: nn = np.full((n, w), -1, np.int32)
    nn = np.where(sg_, down, nn); nn = nn if sm is None else np.where(big, sm, nn); y0 = 0; o = []; st = np.r_[0, np.cumsum(H)]
    for bi, (im, b, h) in enumerate(zip(ims, bands, H)):
        hh, ww = im.shape[:2]; f = hh / h; fx = ww / w; ys, xs = np.mgrid[0:hh, 0:ww]; ly = np.minimum((ys / f).astype(int), h - 1); lx = np.minimum((xs / fx).astype(int), w - 1); q = nn[ly + y0, lx]; m = q >= 0; sy = (q // w - y0) + (ys / f - ly); sx = q % w + (xs / fx - lx); r = im.copy(); inb = m & (sy >= 0) & (sy < h)
        t = cv2.remap(im, (sx * fx).astype(np.float32), (sy * f).astype(np.float32), cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
        if (m & ~inb).any() and bi > 0:                                                    # 写し元が上の帯（細かさのちがう絵）にある時
            p, hp = ims[bi - 1], H[bi - 1]; sy2 = (q // w - st[bi - 1]) + (ys / f - ly); k2 = m & ~inb & (sy2 >= 0) & (sy2 < hp)
            if k2.any(): t2 = cv2.remap(p, (sx * p.shape[1] / w).astype(np.float32), (sy2 * p.shape[0] / hp).astype(np.float32), cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE); t = np.where(k2[..., None], t2, t); inb |= k2
        al = cv2.GaussianBlur(np.where(inb, 1, 0).astype(np.float32), (0, 0), max(1, .06 * b['D'])); al = np.where(inb, np.clip(al * 2 - .6, 0, 1), 0)[..., None]; o.append((im * (1 - al) + t * al).astype(np.uint8)); y0 += h
    return o, fr

def tarp(r):
    """工事の足場にかかった青い覆いを「写っていない所」にする（同じ壁の見えている所や、よその壁から写す）。残りが少なければ None"""
    if not r or 'b' not in r or r.get('fin') or r['q'] is None: return r
    if 0 < r['lum'] < 12: return None                                                              # 真っ暗で使えない写真
    M = []; T_ = U = 0.
    for b in r['b']:
        c = cv2.imdecode(np.frombuffer(b['cov'], np.uint8), 0); a = cv2.resize(T.small(b['im'], 4), (c.shape[1], c.shape[0]), interpolation=cv2.INTER_AREA).astype(np.float32); m = ((a[..., 0] > 1.55 * a[..., 2] + 14) & (a[..., 0] > 1.12 * a[..., 1]) & (a[..., 0] > 46)).astype(np.float32); d = 8 / b['D']; k = cv2.blur(m, (max(3, int(1.1 / d) | 1),) * 2) > .42; s = (b['zt'] - b['zb']) / c.shape[0]; n, lb, st, _ = cv2.connectedComponentsWithStats((k & (c > 127)).astype(np.uint8)); K = np.zeros(c.shape, bool)
        for j in range(1, n):                                                                      # 青い扉や店先は残す。覆いは大きくて明るい
            if st[j][4] * s * s >= 12 and st[j][2] * s >= 3 and st[j][3] * s >= 3 and st[j][4] > .5 * st[j][2] * st[j][3] and a[..., 0][lb == j].mean() > 88: K |= lb == j
        M.append((c, K)); T_ += K.sum() * s; U += (c > 127).sum() * s
    if T_ < .07 * max(U, 1e-6): return r
    if T_ > .72 * U: return None
    r = dict(r); r['b'] = [dict(b, cov=cv2.imencode('.png', np.where(cv2.dilate(k.astype(np.uint8), np.ones((5, 5), np.uint8)) > 0, 0, c).astype(np.uint8))[1].tobytes()) for b, (c, k) in zip(r['b'], M)]; r['miss'] = min(1., r['miss'] + (1 - r['miss']) * T_ / max(U, 1e-6)); r['tarp'] = round(float(T_ / U), 2); return r

def nosky(r):
    """壁の上のふちに残った空（青空・白い空）を「写っていない所」にする。上のふちか、すでに消してある空とつながる、なめらかな所だけ"""
    if not r or 'b' not in r or r['q'] is None: return r
    j = int(np.argmax([b['zt'] for b in r['b']])); b = r['b'][j]; c = cv2.imdecode(np.frombuffer(b['cov'], np.uint8), 0); h, w = c.shape; im = cv2.imdecode(np.frombuffer(b['im'], np.uint8), 1); a = cv2.resize(im, (w, h), interpolation=cv2.INTER_AREA).astype(np.float32); m = (b['zt'] - b['zb']) / h
    if h < 6 or w < 4: return r
    B, G, Rr = a[..., 0], a[..., 1], a[..., 2]; Y = a.mean(-1); sd = np.sqrt(np.maximum(cv2.blur(Y * Y, (3, 3)) - cv2.blur(Y, (3, 3)) ** 2, 0)); cv = c > 127; hole = (~cv).astype(np.uint8); n, lb = cv2.connectedComponents(hole); up = set(np.unique(lb[:max(1, int(.3 / m))])) - {0}; gone = np.isin(lb, list(up)); wall = np.median(Y[cv]) if cv.any() else 0
    blue = (B > Rr * 1.07 + 4) & (B > G * .985) & (Y > 72) & (sd < 13); white = (a.min(-1) > 214) & (a.max(-1) - a.min(-1) < 20) & (sd < 7) & (wall < 196); K = np.zeros((h, w), bool); seed = gone.copy(); seed[:max(1, int(.2 / m))] = True; near = cv2.dilate(seed.astype(np.uint8), np.ones((3, 3), np.uint8)) > 0
    for like, thick in ((blue, 99.), (white, 1.6)):
        n, lb, st, _ = cv2.connectedComponentsWithStats((like & cv).astype(np.uint8), connectivity=4)
        for i in np.unique(lb[near & like & cv]):
            q = lb == i
            if i and st[i][4] >= 2 and st[i][4] * m / max(st[i][2], 1) < thick: K |= q
    if not K.any(): return r
    K = cv2.dilate(K.astype(np.uint8), np.ones((3, 3), np.uint8)) > 0; f = (K & cv).sum() / max(cv.sum(), 1)
    if f > .6: return None if f > .85 else r
    r = dict(r); r['b'] = [dict(q, cov=cv2.imencode('.png', np.where(K, 0, c).astype(np.uint8))[1].tobytes()) if k == j else q for k, q in enumerate(r['b'])]; r['miss'] = min(1., r['miss'] + (1 - r['miss']) * float(f)); r['sky'] = round(float(f), 3); return r

def tint(ims, covs, bands, zg):
    """壁そのものの色（窓・店・影を除いた、いちばん広い明るさの所の中央値）。BGR、写っている所が少なければ None"""
    P = []
    for im, c, b in zip(ims, covs, bands):
        w = max(4, int(im.shape[1] / b['D'] * 5)); h = max(2, int((b['zt'] - b['zb']) * 5)); a = cv2.resize(im, (w, h), interpolation=cv2.INTER_AREA).astype(np.float32); z = b['zt'] - (np.arange(h) + .5) / 5; m = (cv2.resize(c, (w, h), interpolation=cv2.INTER_AREA) > 200) & (z[:, None] > zg + 3.2) & (z[:, None] < bands[0]['zt'] - .8); P.append(a[m])
    P = np.concatenate(P)
    if len(P) < 60: return None
    y = P.mean(1); lo, hi = np.percentile(y, [38, 84]); return np.median(P[(y >= lo) & (y <= hi)], axis=0)

def code555(c):
    """BGR → 壁の種類の番号（負の数 = 色つきの壁）"""
    b, g, r = [int(np.clip(round(float(v) / 255 * 31), 0, 31)) for v in c]; return -1 - (r << 10 | g << 5 | b)

def to_local(wl):
    """壁の (u, z) → チャートの s へのずれ"""
    return wl['so'] - float(wl['a'] @ wl['d'])

holy = CH.holy

def shade(r):
    """壁の写真のおおよその色: 上のほうの、写っている所の (ln R/G, ln B/G, ln 明るさ)"""
    P = []
    for b in r['b'][:1]:
        c = cv2.imdecode(np.frombuffer(b['cov'], np.uint8), 0); a = cv2.resize(T.small(b['im'], 8), (c.shape[1], c.shape[0]), interpolation=cv2.INTER_AREA).astype(np.float32); P.append(a[c > 160])
    P = np.concatenate(P)
    if len(P) < 12: return None
    y = P.mean(1); lo, hi = np.percentile(y, [30, 88]); m = np.median(P[(y >= lo) & (y <= hi)], 0) + 4; return np.array([math.log(m[2] / m[1]), math.log(m[0] / m[1]), math.log(m.mean())])

def lendable(r):
    """この壁の写真は、写真のない壁に貸せるか → 減点（植え込み・つたの緑や、暗すぎる絵ほど大きい）"""
    g = l = n = 0
    for b in r['b']:
        c = cv2.imdecode(np.frombuffer(b['cov'], np.uint8), 0); a = cv2.resize(T.small(b['im'], 8), (c.shape[1], c.shape[0]), interpolation=cv2.INTER_AREA).astype(np.float32); m = c > 127; k = b['zt'] - b['zb']; k *= k / c.shape[0] ** 2
        g += k * (m & (a[..., 1] > 1.03 * a[..., 2] + 2) & (a[..., 1] > 1.12 * a[..., 0] + 4)).sum(); l += k * a[m].mean(1).sum() if m.any() else 0; n += k * m.sum()
    n = max(n, 1e-6); return 3. * max(0., g / n - .03) + 1.6 * max(0., .85 - l / n / 105.)

def murky(r):
    """擁壁の写真の悪さ → (白とび, 青み, ぼけ) の面積の割合。地面より上に見えている部分だけを測る。空・川・舟・向こう岸が写り込んだ絵は、青いか白い"""
    n = 1e-6; w = u = f = 0.; zg = float(np.median(r['zg']))
    for b in r['b']:
        im = cv2.imdecode(np.frombuffer(b['im'], np.uint8), 1); k = int(round((b['zt'] - max(b['zb'], zg + .15)) / (b['zt'] - b['zb']) * im.shape[0]))
        if k < 4: continue
        q = 12. / b['D']; im = cv2.resize(im[:k], (max(8, int(im.shape[1] * q)), max(4, int(k * q))), interpolation=cv2.INTER_AREA).astype(np.float32); g = im.mean(2); m = cv2.blur(g, (9, 9)); sd = np.sqrt(np.maximum(cv2.blur(g * g, (9, 9)) - m * m, 0)); n += g.size; w += (im.min(2) > 178).sum(); u += ((im[..., 0] > im[..., 2] + 6) & (g > 45)).sum(); f += (sd < .035 * m + .6).sum()
    return w / n, u / n, f / n

def lendout(X, Y, L, B, W):
    """写真のない外がわの街（2.5〜5 km）の壁に貸せる、きれいな壁の写真を $OUT/lib/X_Y.pkl に書いておく（faclib.py が選ぶ）"""
    o = []
    for i, q, ims, fr in L:
        c, r = q['c'], q['r']; b = B[c['b']]; ht = c['z1'] - q['zg']; ar = sum(W[k]['vis'].area for k in c['walls'])
        if not c['base'] or 'cut' in b or r['miss'] > .22 or r['q'] < .4 or fr > .16 or not (4.5 < c['len'] < 40 and 2.6 < ht < 28) or ar < .86 * c['len'] * ht or r.get('fin'): continue
        bad = lendable(r)
        if bad > .3: continue
        D = 34.; w = int(round(c['len'] * D)); im = np.vstack([cv2.resize(a, (w, max(2, int(round((e['zt'] - e['zb']) * D)))), interpolation=cv2.INTER_AREA) for a, e in zip(ims, r['b'])]); a = b['rec'].get('attr') or {}; h = int(round(ht * D)); im = im[:h]
        o.append((r['q'] - r['miss'] - 2 * fr - bad + min(ar, 150) / 300, dict(im=cv2.imencode('.jpg', im, [1, 90])[1].tobytes(), len=round(c['len'], 2), ht=round(ht, 2), use=a.get('use'), date=a.get('date'), lv=a.get('lv'), mur=a.get('mur'), nat=a.get('nat'), foot=round(b['poly'].area), q=r['q'], miss=round(r['miss'], 3), fr=round(float(fr), 3), bad=round(float(bad), 3), at=(X, Y, i))))
    o.sort(key=lambda t: -t[0]); os.makedirs(OUT + '/lib', exist_ok=True); pickle.dump([d for _, d in o[:40]], open(f'{OUT}/lib/{X}_{Y}.pkl', 'wb'))

def party(W, C, L):
    """となりの敷地との境に立つ壁（窓のない側壁がほとんど）の番号。L: 調べる壁"""
    import fences as FE
    if not len(L): return set()
    T = FE.parcels()[0]; P = []; n = []
    for i in L: p = np.asarray(F.chart_points(C[i], np.array([.25, .5, .75]) * C[i]['len'], np.zeros(3))[0]).reshape(-1, 3)[:, :2] + [E0, N0]; P.append(p); n.append(np.repeat(np.asarray(W[C[i]['walls'][0]]['n'], float)[None, :2], 3, 0))
    P, n = np.concatenate(P), np.concatenate(n)
    def own(q): o = np.full(len(q), -1); a, b = T.query(shapely.points(q), predicate='within'); o[a] = b; return o
    a, b = own(P + n * .9), own(P - n * .9); k = ((a >= 0) & (b >= 0) & (a != b)).reshape(-1, 3).sum(1) >= 2; return {i for i, q in zip(L, k) if q}

_TOP = {}
def deck_at(E, N):
    """道の面（橋の床をふくむ）の高さ（標高）"""
    z = np.full(len(E), np.nan); q = np.stack([np.floor(E / 250), np.floor(N / 250)], 1).astype(int)
    for c in set(map(tuple, q.tolist())):
        if c not in _TOP:
            if len(_TOP) > 20: _TOP.clear()
            _TOP[c] = ras_window('top', c[0] * 250, c[1] * 250, c[0] * 250 + 250, c[1] * 250 + 250)
        m = (q == c).all(1); g = _TOP[c]; z[m] = g[np.clip(((c[1] * 250 + 250 - N[m]) * 2).astype(int), 0, 499), np.clip(((E[m] - c[0] * 250) * 2).astype(int), 0, 499)]
    return z

def foot_z(c):
    """壁の 1.45 m 前の地面の高さ（岸壁の町がわ・川がわを取りちがえない所で測る）。測れていなければ None。橋の胸壁は、橋の床の高さ"""
    Q, N = F.chart_points(c, np.linspace(.08, .92, 7) * c['len'], np.zeros(7)); e, n = E0 + Q[:, 0] + N[:, 0] * 1.45, N0 + Q[:, 1] + N[:, 1] * 1.45; z = ground_at(e, n); t = deck_at(e, n); z = np.fmax(z, np.where(t < c['z1'] + H0 - .35, t, np.nan)); z = z[np.isfinite(z)]; return float(np.median(z)) - H0 if len(z) else None

def dirt(c, r, zf):
    """低い塀の写真に、柱・人・影などが写り込んでいる割合（20 cm ごとの列の色が、全体の色から外れる割合）"""
    n = max(4, int(c['len'] / .2)); A = []; w = []; zf = float(np.median(r['zg'])) if zf is None else zf
    for b in r['b']:
        im = cv2.imdecode(np.frombuffer(b['im'], np.uint8), 1); h = im.shape[0]; z = b['zt'] - (np.arange(h) + .5) / h * (b['zt'] - b['zb']); s = (z > zf + .15) & (z < c['z1'] - .32)
        if s.sum() > 2: w.append(s.sum() / b['D']); A.append(cv2.cvtColor(cv2.resize(im[s], (n, 4), interpolation=cv2.INTER_AREA), cv2.COLOR_BGR2LAB).astype(float).mean(0))
    if not A: return 1.
    L = np.average(A, 0, w); return float((np.linalg.norm((L - np.median(L, 0)) * [.8, 1.4, 1.4], axis=1) > 13).mean())

SAKA = ((420, 172, 26, (.45, .365, .325)), (339, 173, 7.5, (.62, .53, .45)), (298, 579, 22, (.70, .64, .55)), (740, 106, 16, (.70, .48, .39)))     # 坂の壁の色 (x, y, 半径, 色): エスキロル = 桃色の花崗岩、地下鉄の入口 = うすい桃色のコンクリート、キャピトル = 薄茶の石、サン・テティエンヌ = 桃色のれんが
def ramps(B, C):
    """駐車場などへ下りる坂の壁（9 m 以内で別の擁壁と向かい合う、高さ 1.7 m 以上の擁壁）の番号 → 色（None = コンクリート）"""
    qy = lambda c: (B[c['b']]['rec'].get('attr') or {}); L = [k for k, b in enumerate(B) if (b['rec'].get('attr') or {}).get('quay')]; o = {}
    if not L: return o
    G = [shapely.wkb.loads(B[k]['rec']['poly']) for k in L]; T = shapely.STRtree(G)
    for i, c in enumerate(C):
        a = qy(c)
        if not a.get('quay') or a.get('water'): continue
        z = foot_z(c); P, N = F.chart_points(c, np.array([c['len'] / 2]), np.array([(c['z0'] if z is None else z) + .5])); p = np.asarray(P).ravel()[:2]; k_ = next((k for x, y, r, k in SAKA if math.hypot(p[0] - x, p[1] - y) < r), None)
        if k_ is not None: o[i] = k_; continue                                               # 色を手で決めた入口は、低い所も外がわも
        if z is None or c['z1'] - z < 1.7: continue
        n = np.asarray(N).ravel()[:2]; n = n / (np.hypot(*n) + 1e-9); q = p + [E0, N0]; ray = sg.LineString([q + n * 1.2, q + n * 9])
        if any(G[int(j)].intersects(ray) for j in T.query(ray)): o[i] = None
    return o

def cell_walls(X, Y, dens=(48., 28.)):
    """250 m の升目の壁 → タイルごとの (紙のリスト, 形)"""
    B, W, C = FR.charts_of(X, Y); f = f'{FR.FD}/{X}_{Y}.pkl'; CF.cut(B, W); GR.trim(X, Y, B, W); R = pickle.load(open(f, 'rb')) if os.path.exists(f) else {}; tiles = {}
    q = [(i, r) for i, r in R.items() if r and 'b' in r][::7]; w = [i >= len(C) or abs(cv2.imdecode(np.frombuffer(r['b'][0]['im'], np.uint8), 1).shape[1] / r['b'][0]['D'] - C[i]['len']) > .15 for i, r in q]
    if sum(w) > 2: raise Stale(f'fac/{X}_{Y}.pkl: 壁の番号がずれている ({sum(w)}/{len(w)})。壁の写真を作り直す')          # 建物の一覧を変えた後に起きる
    for i, c in enumerate(C):                                                 # 塔・円屋根の壁は、仕上げずみの絵（tours.py）
        r = TO.rec(c)
        if r: R[i] = r
    sc = None
    LQ_ = LT.of(X, Y, B, C, R); DK_ = LT.dark(B, C, R, LQ_)
    for i, v in LQ_.items():                                                  # 撮影時の日当たり（色をそろえる）と、焼きついた影の境目
        r = R[i]; r['lt'] = v
        if .04 < v[1] < .97 and v[2] > .1 and r['miss'] < .55: sc = sc or F.Scene(B, X, Y); r['sh'] = LT.gain(C[i], r, sc, rows(r)); r['lt'] = [v[0], .19 if r['sh'] is not None else v[1], v[2]]
        if i in DK_: r['lt'] = [*r['lt'], *DK_[i]]
    i0, j0 = int((X - E0) // TS), int((Y - N0) // TS); own_t = lambda q: (min(i0 + 1, max(i0, int(q[0] // TS))), min(j0 + 1, max(j0, int(q[1] // TS))))   # 升目をはみ出す建物の壁も、持ち主の升目のタイルに入れる
    fine = lambda r: bool(r) and 'b' in r and r['miss'] < .25 and r['q'] > .55                       # 写真がはっきり合っている低い壁は、写真のまま使う
    good = lambda i, c: fine(R.get(i)) and R[i]['miss'] < .12 and dirt(c, R[i], foot_z(c)) < .15       # 胸壁の写真は、柱・人・こげた影が写り込んでいない物だけ
    LQ = {i for i, c in enumerate(C) if (lowq(B[c['b']], [W[k] for k in c['walls']]) or (B[c['b']]['rec'].get('attr') or {}).get('quay') and (lambda z: z is not None and c['z1'] - z < 1.7)(foot_z(c))) and not good(i, c)}
    RP = ramps(B, C); LQ -= {i for i, k in RP.items() if k is not None}; RP = {i: k for i, k in RP.items() if k is not None or i not in LQ and not (R.get(i) and 'b' in R[i] and (fine(R[i]) or R[i]['miss'] < .12 and R[i]['q'] > .35))}; qy = lambda i: bool((B[C[i]['b']]['rec'].get('attr') or {}).get('quay'))      # 坂の壁で、よい写真のない物
    PA = {i: q for i in LQ for q in [BA.finish(C[i], W, R.get(i))] if q}; mq = lambda i: F.chart_points(C[i], np.array([C[i]['len'] / 2]), np.array([0.]))[0][0, :2]; up_ = lambda i: C[i]['z1'] - (lambda z: C[i]['z0'] if z is None else z)(foot_z(C[i])); dn = [(mq(i), up_(i), q) for i, q in PA.items() if BA.donor(q)]
    for i in LQ - set(PA):                                                      # 写真のない低い胸壁は、近くの同じ高さの胸壁の、きれいな所を借りる
        if C[i]['z1'] - C[i]['z0'] < .3 or (j := BA.pick(mq(i), up_(i), dn)) is None: continue
        if (q := BA.lend(C[i], W, dn[j][2])): PA[i] = q
    LQ -= set(PA)
    MK = {i: murky(R[i]) for i, c in enumerate(C) if i not in PA and qy(i) and c['base'] and R.get(i) and 'b' in R[i] and not (B[c['b']]['rec'].get('attr') or {}).get('arch') and c['z1'] - float(np.median(R[i]['zg'])) > 2.2}
    for i, m in MK.items():
        if m[1] > .35 or m[0] > .7 or m[0] + m[1] > .8: R[i] = None                             # 空や川が写り込んだ擁壁の絵は使わない
    for i in LQ:
        for k in C[i]['walls']: W[k]['lq'] = True
    for i, v in RP.items():
        for k in C[i]['walls']: W[k]['saka'] = 100 if v is None else code555(np.float64(v[::-1]) * 255)
    LC = [(*F.chart_points(C[i], np.array([C[i]['len'] / 2]), np.array([0.]))[0][0, :2], C[i]['area'], v) for i in LQ for v in [lowtint(R.get(i))] if v is not None]
    for i in LQ:                                                             # 胸壁の色: まわり 45 m の、同じ種類の壁の写真の色（面積で重みづけした中央値）
        m = F.chart_points(C[i], np.array([C[i]['len'] / 2]), np.array([0.]))[0][0, :2]; q = [v for v in LC if math.hypot(v[0] - m[0], v[1] - m[1]) < 45]
        if q:
            w_ = np.array([v[2] / (8 + math.hypot(v[0] - m[0], v[1] - m[1])) for v in q]); K = np.array([v[3] for v in q]); o = np.argsort(K, 0); col = [float(K[o[:, j], j][np.searchsorted(np.cumsum(w_[o[:, j]]), w_.sum() / 2)]) for j in range(3)]
            for k in C[i]['walls']: W[k]['lc'] = col
    HB = {i for i, b in enumerate(B) if CAP.hit(b['rec']) or MTO.hit(b['rec'])}; SH_ = {}; import halfwall as HW
    def half(i, c, r):
        """半分より多くがかくれている壁: 写っている本物の部分だけを使えるか（halfwall.py）"""
        if not r or 'b' not in r or r['q'] is None or r['miss'] < .55 or not c['base'] or c['area'] < 8 or c['z1'] - c['z0'] < 2.3 or (B[c['b']]['rec'].get('attr') or {}).get('src') == 'fen' or 'cut' in B[c['b']] or holy(B[c['b']]): return None
        if c['b'] not in SH_: v = [q for q in (shade(R[k]) for k in bc.get(c['b'], [])[:6]) if q is not None]; SH_[c['b']] = np.median(v, 0) if v else None
        return HW.trim(r, c['len'], c['z1'], SH_[c['b']])
    bc = {}
    for i, c in enumerate(C):
        if fine(R.get(i)) and c['base']: bc.setdefault(c['b'], []).append(i)
    for w in W: w['own'] = w['own'] and w['b'] not in HB
    for i in HB: B[i]['hit'] = True
    for i, c in enumerate(C):
        if c['b'] in HB: continue
        m, _ = F.chart_points(c, np.array([c['len'] / 2]), np.array([0.])); t = own_t(m[0]); r = PA[i] if i in PA else nosky(tarp(R.get(i))) if i not in LQ and i not in RP and not CH.rail(B[c['b']]) else None; r = r if r and 'b' in r and r['miss'] < .55 and r['q'] > .12 else half(i, c, r); tiles.setdefault(t, []).append((i, c, r))
    RL = {i for i, c in enumerate(C) if CH.rail(B[c['b']])} | {i for L in tiles.values() for i, c, r in L if r is None and CH.was(B[c['b']])}; nr = {}      # 透ける柵: 写真を貼らず、棒で描く（透けない柵も、写真がなければ同じ）
    ST = {}                                                                     # 道ぎわの帯だけが写っている壁
    for L in tiles.values():
        for i, c, r in L:
            b_ = B[c['b']]
            if r is None and c['base'] and R.get(i) and i not in LQ and i not in RP and i not in RL and i not in MK and (b_['rec'].get('attr') or {}).get('src') not in ('fen', 'civ') and 'cut' not in b_ and not holy(b_):
                v = strips(c, W, R[i])
                if v: ST[i] = v
    for i, w in enumerate(W):                                               # どのチャートにも入らない小さな壁
        if w['own'] and w['b'] not in HB and not w['vis'].is_empty and w['vis'].area > .02 and w.get('ring', -1) == -1: q = w['q'][0][:, :2].mean(0); nr.setdefault(own_t(q), []).append(w)
    # 写真のない壁に貸す、本物の壁の候補（升目全体）。同じ建物・似た高さ・近い所を優先する
    hgt = lambda c, zg: c['z1'] - zg; mid = {i: F.chart_points(c, np.array([c['len'] / 2]), np.array([0.]))[0][0, :2] for L in tiles.values() for i, c, r in L}
    don = [(t, i, hgt(c, float(np.median(r['zg']))), c, *mid[i]) for t, L in tiles.items() for i, c, r in L if r is not None and c['base'] and not ('cut' in B[c['b']] and all(W[k]['vis'].is_empty for k in c['walls'])) and r['miss'] < .35 and c['len'] > 5 and r['q'] > .2 and not r.get('fin') and not holy(B[c['b']]) and not (i in MK and 1.5 * MK[i][0] + 1.2 * MK[i][1] + .9 * MK[i][2] > .45)]; bor = {}; ext = {}; bad = {d[1]: lendable(tiles_r[d[1]]) for tiles_r in [{i: r for L in tiles.values() for i, c, r in L}] for d in don}
    BW = party(W, C, [i for L in tiles.values() for i, c, r in L if c['base'] and c['len'] > 1.2 and c['z1'] - c['z0'] > 3.2 and i not in RL and i not in LQ and (B[c['b']]['rec'].get('attr') or {}).get('src') != 'fen' and not holy(B[c['b']])])
    nor = lambda i: np.asarray(W[C[i]['walls'][0]]['n'], float)[:2]; ph = {i: r for L in tiles.values() for i, c, r in L if r is not None and c['base']}; phr = set(ph); ph.update({i: v[0][2] for i, v in ST.items()}); hu = {}; byb = {}
    for i in ph: byb.setdefault(C[i]['b'], []).append(i)
    def hue_(i): hu[i] = shade(ph[i]) if i not in hu else hu[i]; return hu[i]
    dob = [(t, i, hgt(c, float(np.median(r['zg']))), c, *mid[i], lendable(r)) for t, L in tiles.items() for i, c, r in L if i in BW and i in phr and c['len'] > 1.8 and c['area'] > 9 and r['miss'] < .45 and r['q'] > .15 and not r.get('fin') and 'cut' not in B[c['b']]]
    def plain(i, c, t, ht):
        """窓のない側壁 i に貸す、本物の側壁。同じ建物の、同じ向きの壁の色に近い物を選ぶ。近い色がなければ None（無地の、その色の壁にする）"""
        own_ = sorted(byb.get(c['b'], []), key=lambda k: (nor(k) @ nor(i) < .9, math.hypot(mid[k][0] - mid[i][0], mid[k][1] - mid[i][1]))); h = next((v for v in map(hue_, own_[:3]) if v is not None), None); best = None
        for d in dob:
            e = abs(math.log(max(d[2], 1) / ht)); m = hue_(d[1]); far = d[0] != t
            if e > .9 or m is None or far and c['area'] < 25: continue
            v = 1.3 * e + (5 * math.hypot(*(m - h)[:2]) + .5 * abs(m[2] - h[2]) if h is not None else .4) + math.hypot(d[4] - mid[i][0], d[5] - mid[i][1]) / 90 + .3 * min(4, max(0, c['len'] / d[3]['len'] - 1)) - (.5 if d[3]['b'] == c['b'] else 0) + d[6]
            if best is None or v < best[0]: best = (v, d)
        return best if best and best[0] < 1.9 else None
    for t, L in tiles.items():
        for i, c, r in L:
            ht = c['z1'] - c['z0']
            if r is not None or not c['base'] or ht <= 3.2 or c['len'] <= 1.2 or i in LQ or i in RP or i in RL or holy(B[c['b']]): continue
            best = plain(i, c, t, ht) if i in BW else None; hs = [v for v in (hue_(k) for k in sorted(byb.get(c['b'], []), key=lambda k: math.hypot(mid[k][0] - mid[i][0], mid[k][1] - mid[i][1]))[:3]) if v is not None]; h0 = np.median(hs, 0) if hs else None
            if i not in BW and h0 is not None and (c['len'] < 3.4 or c['area'] < 15): continue
            for d in don if i not in BW else ():
                if qy(d[1]) != qy(i): continue                                                   # 擁壁に、建物の窓の絵を貸さない（逆も）
                e = abs(math.log(max(d[2], 1) / ht)); same = d[3]['b'] == c['b']; far = d[0] != t; bd = d[1] in BW
                if e > (.62 if same else .5) or far and c['area'] < 25 or not same and 'cut' in B[d[3]['b']]: continue            # 市庁舎のしま模様の壁は、市庁舎の中だけで使い回す
                v = e * 3 + math.hypot(d[4] - mid[i][0], d[5] - mid[i][1]) / (220 if same else 60) + .4 * max(0, c['len'] / d[3]['len'] - 1) - (.6 if same else 0) + (.35 if far and not same else 0) + bad[d[1]] + (.9 if bd else 0) + (min(1.4, 4.5 * math.hypot(*(hue_(d[1]) - h0)[:2]) + .4 * abs(hue_(d[1])[2] - h0[2])) if h0 is not None and not same and hue_(d[1]) is not None else 0)                       # 窓のない側壁は、ふつうの壁には貸さない
                if best is None or v < best[0]: best = (v, d)
            if best: bor[i] = best[1]; (ext.setdefault(t, set()).add(best[1][1]) if best[1][0] != t else None)
    byi = {i: (c, r) for L in tiles.values() for i, c, r in L}
    FO, FN = folds(B, W, C, tiles, nr, lambda i: i in LQ or i in RP or i in RL or i in ST, BW); RS = {}
    import far as FL, signs as SI, faclib as FB; out = {}; fr_ = []; later = []; tn = []; LO = []; SGN = SI.free(X, Y)
    for t in set(tiles) | set(nr) | {own_t((q['x'], q['y'])) for q in SGN}:
        O = np.array([t[0] * TS, t[1] * TS]); P = []; gen = Geo(); own = {}
        for i, c, r, mine in [(*q, True) for q in tiles.get(t, [])] + [(i, *byi[i], False) for i in sorted(ext.get(t, ()))]:
            if r is None: continue
            covs = [cv2.imdecode(np.frombuffer(b['cov'], np.uint8), 0) for b in r['b']]; ims = toned(r); tc = tint(ims, covs, r['b'], float(np.median(r['zg']))) if mine else None; tn.append((c['b'], *mid[i], c['area'], tc)) if tc is not None and 'cut' not in B[c['b']] else None; ims, fr = HW.fill(ims, covs, r['b'], r['zg'], i) if r.get('half') else complete(ims, covs, r['b'], r['zg']); own[i] = q = dict(c=c, r=r, P=[], fr=fr, zg=float(np.median(r['zg'])), mine=mine, fim=FL.small(ims, r['b'], c['len'])); LO.append((i, q, [cv2.resize(a, None, fx=min(1, 34. / b['D']), fy=min(1, 34. / b['D']), interpolation=cv2.INTER_AREA) for a, b in zip(ims, r['b'])], fr)) if mine and i not in PA else None; (fr_.append((t, c, q['fim'])) if mine else None)
            for b, im in zip(r['b'], ims):
                D = min(b['D'], (dens[0] if b['D'] > 40 else dens[1]) if mine else 20., 22. if r.get('half') else 99.); wpx, hpx = int(round(c['len'] * D)), max(4, int(round((b['zt'] - b['zb']) * D))); mx = SH - 2 * PAD; k = max(1, math.ceil(wpx / mx)); e = np.linspace(0, c['len'], k + 1)
                if D < b['D']: im = cv2.resize(im, (max(4, wpx), hpx), interpolation=cv2.INTER_AREA)
                f = im.shape[1] / c['len']; vf = im.shape[0] / (b['zt'] - b['zb'])
                for s0, s1 in zip(e[:-1], e[1:]):
                    x0, x1 = int(round(s0 * f)), int(round(s1 * f)); x1 = max(x1, x0 + 2); p = dict(im=im[:min(im.shape[0], mx), x0:x1], s=(s0 if s0 > 0 else -9, s1 if s1 < c['len'] - 1e-6 else 1e4), z=(b['zb'] if b is not r['b'][-1] else -1e4, b['zt'] if b is not r['b'][0] else 1e4), o=(x0 / f, b['zt']), f=(f, vf)); P.append(p); q['P'].append(p)
        sto = {}
        for i, c, r in tiles.get(t, []):
            for s0, s1, r_ in ST.get(i, ()):
                covs = [cv2.imdecode(np.frombuffer(b['cov'], np.uint8), 0) for b in r_['b']]; ims = toned(r_); tc = tint(ims, covs, r_['b'], float(np.median(r_['zg']))); ims, _ = complete(ims, covs, r_['b'], r_['zg']); q = dict(P=[]); sto.setdefault(i, []).append((-9. if s0 <= 0 else s0, 1e4 if s1 >= c['len'] - 1e-6 else s1, q))
                if tc is not None: tn.append((c['b'], *mid[i], (s1 - s0) * (c['z1'] - c['z0']), tc))
                for b, im in zip(r_['b'], ims):
                    D = min(b['D'], dens[0] if b['D'] > 40 else dens[1]); hpx = max(4, int(round((b['zt'] - b['zb']) * D))); im = cv2.resize(im, (max(4, int(round((s1 - s0) * D))), hpx), interpolation=cv2.INTER_AREA) if D < b['D'] else im; im = im[:SH - 2 * PAD, :SH - 2 * PAD]; p = dict(im=im, s=(-1e4, 1e4), z=(b['zb'] if b is not r_['b'][-1] else -1e4, b['zt'] if b is not r_['b'][0] else 1e4), o=(s0, b['zt']), f=(im.shape[1] / (s1 - s0), hpx / (b['zt'] - b['zb']))); P.append(p); q['P'].append(p)
        sgn = [q for q in SGN if own_t((q['x'], q['y'])) == t]
        for q in sgn: q['P'] = [dict(im=q['im'], s=(-9, 1e4), z=(-1e4, 1e4), o=(q['s0'], q['z'] + q['z1']), f=(q['ppm'], q['ppm']))]; P += q['P']      # 本物の標識の板（signs.py）
        pos, n = M.pack_rects([(p['im'].shape[1], p['im'].shape[0]) for p in P], SH, PAD) if P else ([], 0); sheets = [np.full((SH, SH, 3), 128, np.uint8) for _ in range(n)]; geo = [Geo() for _ in range(n)]
        for p, (sh, px, py) in zip(P, pos): im = p['im']; h, w = im.shape[:2]; p['pos'] = (sh, px, py); sheets[sh][py - PAD:py + h + PAD, px - PAD:px + w + PAD] = cv2.copyMakeBorder(im, PAD, PAD, PAD, PAD, cv2.BORDER_REPLICATE)
        lg = [Geo() for _ in range(max([d['s'] for d in FB.load()], default=-1) + 1)]                # 共通の写真集（faclib.py）の紙ごとの形
        def put(q, g, back, geo=geo):
            """チャート q の絵を、q の座標 (s, z) の多角形 g に貼る。back: (s, z) → 世界"""
            for p in q['P']:
                sh, px, py = p['pos']; h, w = p['im'].shape[:2] if 'im' in p else p['hw']
                zb, zt = p['o'][1] - h / p['f'][1], p['o'][1]; g_ = g.intersection(sg.box(p['s'][0], p['z'][0], p['s'][1], p['z'][1])); L = [(a, 0) for a in polys(g_)]
                if not g_.is_empty and (g_.bounds[1] < zb - .02 or g_.bounds[3] > zt + .02): L = [(a, k) for k, (z0, z1) in enumerate(((zb, zt), (-1e4, zb), (zt, 1e4))) for a in polys(g_.intersection(sg.box(-1e5, z0, 1e5, z1)))]      # 写真の上下の端の外は、端の色をのばす（絵を引きのばさない）
                for a, _ in L:
                    if a.area < .01: continue
                    V, I = earcut(a.simplify(.01)); u = np.clip((V[:, 0] - p['o'][0]) * p['f'][0], 0, w); v = np.clip((p['o'][1] - V[:, 1]) * p['f'][1], 0, h); xyz = back(V); fl = getattr(back, 'flip', False); geo[sh].add(np.c_[C100(xyz[:, :2] - O), C100(xyz[:, 2:]), np.round((px + u) * UVQ).astype(int), np.round((py + v) * UVQ).astype(int)], I[:, ::-1] if fl else I)
        for i, q in own.items():
            if not q['mine']: continue
            for wi in q['c']['walls']: wl = W[wi]; put(q, shapely.affinity.translate(wl['vis'], to_local(wl), 0), lambda V, wl=wl: np.c_[wl['a'] + wl['d'] * (V[:, :1] - wl['so']), V[:, 1:]])
        for q in sgn:
            nn = np.array([math.sin(math.radians(q['az'])), math.cos(math.radians(q['az']))]); rr = np.array([-nn[1], nn[0]]); c0 = np.array([q['x'], q['y']]) + nn * .05
            for p in q['poly']:
                g = sg.Polygon([(a, q['z'] + b) for a, b in p]); g = g if g.is_valid else g.buffer(0); put(q, g, lambda V: np.c_[c0 + V[:, :1] * rr, V[:, 1:]])
                for a in polys(g): V, I = earcut(a); gen.add(np.c_[C100(c0 - nn * .012 + V[:, :1] * rr - O), C100(V[:, 1:]), C100(V[:, :1]), C100(V[:, 1:] - q['z']), np.full(len(V), 111)], I[:, ::-1])
        # 写真のない壁: 高さの似た本物の壁を借りる
        for i, c, r in tiles.get(t, []):
            if r is not None: continue
            if i in sto:
                for wi in c['walls']:
                    wl = W[wi]; g = shapely.affinity.translate(wl['vis'], to_local(wl), 0)
                    for a_, b_, q in sto[i]: k_ = sg.box(a_, -1e4, b_, 1e4); put(q, g.intersection(k_), lambda V, wl=wl: np.c_[wl['a'] + wl['d'] * (V[:, :1] - wl['so']), V[:, 1:]]); g = g.difference(k_)
                    RS[wi] = shapely.affinity.translate(g, -to_local(wl), 0)
                if all(RS[wi].is_empty or RS[wi].area < .05 for wi in c['walls']): fr_.append((t, c, None)); later.append((len(fr_) - 1, c['b'], mid[i])); continue
            if i in FO and FO[i][0] in own and own[FO[i][0]]['mine']:
                j_, _, _, ln_, a_, part = FO[i]
                for wi in c['walls']:
                    wl = W[wi]; g = shapely.affinity.translate(wl['vis'], to_local(wl) - a_, 0); st_ = sg.box(-.05, -1e4, ln_ + .03, 1e4)
                    if part: RS[wi] = shapely.affinity.translate(g.difference(st_), a_ - to_local(wl), 0); g = g.intersection(st_)
                    fold(own[j_], C[j_]['len'], FO[i], g, lambda s, wl=wl: wl['a'] + wl['d'] * (s + a_ - wl['so']), put)
                if not part or all(RS[wi].is_empty for wi in c['walls']): fr_.append((t, c, None)); later.append((len(fr_) - 1, c['b'], mid[i])); continue
            zg = c['z0']; ht = c['z1'] - zg; m = mid[i]; best = bor.get(i)
            lb = FB.choose(B[c['b']], ht, bkey(B, c['b'])) if (best is None or best[1] not in own) and i not in RL and i not in LQ and i not in BW and c['base'] and ht > 2.3 and c['len'] > 1. and not holy(B[c['b']]) else None
            if lb is None and (best is None or best[1] not in own):
                later += [(gen, dict(W[wi], vis=RS[wi]) if wi in RS else W[wi], O, c['base']) for wi in c['walls']]
                if i not in RL: later.append((len(fr_), c['b'], mid[i])); fr_.append((t, c, None))
                continue
            q, hd = (own[best[1]], best[2]) if lb is None else (dict(P=[dict(hw=(lb['h'], lb['w']), s=(-9, 1e4), z=(-1e4, 1e4), o=(0, lb['ht']), f=(FB.D, FB.D), pos=(lb['s'], lb['x'], lb['y']))], zg=0., fim=(lb['fim'], lb['ht'], 0.), c=dict(len=lb['len'])), lb['ht']); Ld = q['c']['len'] - .1; kz = hd / ht; rnd = np.random.default_rng(int(abs(m[0] * 7 + m[1] * 13)) % 9999); o0 = rnd.uniform(0, max(0, Ld - c['len'])) if c['len'] < Ld else 0.; nk = int(math.ceil((c['len'] + o0) / Ld)); fr_.append((t, c, FL.lend(q['fim'], Ld, o0, c['len'], q['zg'], zg, kz)))
            for wi in c['walls']:
                wl = W[wi]; g = shapely.affinity.translate(RS.get(wi, wl['vis']), to_local(wl), 0)
                for k in range(nk):
                    fl = k % 2 == 1; a = g.intersection(sg.box(k * Ld - o0, -1e4, (k + 1) * Ld - o0, 1e4))
                    if a.is_empty: continue
                    f = (lambda s, k=k: (k + 1) * Ld - o0 - s + .05) if fl else (lambda s, k=k: s - k * Ld + o0 + .05); inv = (lambda s, k=k: (k + 1) * Ld - o0 - (s - .05)) if fl else (lambda s, k=k: s - .05 + k * Ld - o0); a = shapely.transform(a, lambda V: np.c_[f(V[:, 0]), q['zg'] + (V[:, 1] - zg) * kz])
                    def back(V, wl=wl, inv=inv): s = inv(V[:, :1]); return np.c_[wl['a'] + wl['d'] * (s - wl['so']), zg + (V[:, 1:] - q['zg']) / kz]
                    back.flip = fl; put(q, a if a.is_valid else a.buffer(0), back, geo if lb is None else lg)
        for w in nr.get(t, []):
            o = FN.get(id(w))
            if o is None or o[0] not in own or not own[o[0]]['mine']: later.append((gen, w, O, False)); continue
            fold(own[o[0]], C[o[0]]['len'], o, shapely.affinity.translate(w['vis'], -o[4], 0), lambda s, w=w, o=o: w['n'] * float(w['q'][0][:, :2].mean(0) @ w['n']) + w['d'] * (s + o[4]), put)
        out[t] = dict(sheets=sheets, w=[g.out(dict(p=3, u=2)) for g in geo], wl=[g.out(dict(p=3, u=2)) for g in lg], g=gen, n=(sum(q['mine'] for q in own.values()), len(tiles.get(t, []))))
    lendout(X, Y, LO, B, W); TN = np.array([[q[1], q[2], q[3], *q[4]] for q in tn]).reshape(-1, 6); tb = np.array([q[0] for q in tn], int)      # 写真のない壁の色: 同じ建物の壁の色 → 30 m 以内の近い壁の色 → 街によくある色
    def hue(b, m):
        k = np.flatnonzero(tb == b)
        if len(k): return (TN[k, 3:] * TN[k, 2:3]).sum(0) / TN[k, 2].sum()
        if not len(tb): return np.float64([92, 118, 168]) if holy(B[b]) else None
        d = np.hypot(TN[:, 0] - m[0], TN[:, 1] - m[1]); j = int(np.argmin(d)); return TN[j, 3:] if d[j] < 30 and not holy(B[b]) else np.float64([92, 118, 168]) if holy(B[b]) else None
    for q in later:
        if isinstance(q[0], int): h = hue(q[1], q[2]); fr_[q[0]] = (*fr_[q[0]][:2], FL.STYLE(bkey(B, q[1])) if h is None else tuple(float(v) / 255 for v in h[::-1]))
        else: generic(q[0], q[1], q[2], B, q[3], hue(q[1]['b'], q[1]['q'][0][:, :2].mean(0)))
    FL.collect(X, Y, fr_, W, nr); return out, B, W, C

def strips(c, W, r):
    """道ぎわの帯だけが写っている壁（残りは、となりの家のかげ）: 上から下まで写っている幅は、本物の写真のまま使う → [(左端, 右端, その幅だけの r), …]"""
    import halfwall as HW
    if not r or 'b' not in r or r['q'] is None or r['q'] < .35 or r.get('fin') or c['z1'] - c['z0'] < 3.2: return []
    covs = [cv2.imdecode(np.frombuffer(b['cov'], np.uint8), 0) for b in r['b']]; w_ = max(8, int(round(c['len'] * HW.d))); _, cv_, z, gl, H = HW._grid([np.zeros((4, max(4, int(round(c['len'] * b['D']))), 3), np.uint8) for b in r['b']], covs, r['b'], r['zg']); n, w = cv_.shape; V = np.zeros((n, w), np.uint8); fx = w / c['len']
    for k in c['walls']:
        for p in polys(shapely.affinity.translate(W[k]['vis'], to_local(W[k]), 0)):
            f = lambda q: np.round(np.c_[np.asarray(q.coords)[:, 0] * fx, np.interp(-np.asarray(q.coords)[:, 1], -z, np.arange(n))]).astype(np.int32); cv2.fillPoly(V, [f(p.exterior)], 1)
            for h in p.interiors: cv2.fillPoly(V, [f(h)], 0)
    V = (V > 0) & (z[:, None] > gl[None] + .1); hv, cc = V.sum(0) / HW.d, (V & (cv_ > .6)).sum(0) / HW.d; ok = cv2.morphologyEx(((hv > 2.6) & (cc > .74 * hv)).astype(np.uint8)[None], cv2.MORPH_CLOSE, np.ones((1, 5), np.uint8))[0] > 0; e = np.flatnonzero(np.diff(np.r_[0, ok.astype(int), 0])); o = []
    for a, b in zip(e[::2], e[1::2]):
        if (b - a) / fx < .9 or hv[a:b].sum() / fx < 4.5 or min(hv[:a].sum(), hv[b:].sum()) / fx > 2.: continue           # 見えている所の、どちらかの端まで続く帯だけ
        a = 0 if a / fx < .35 else a; b = w if (w - b) / fx < .35 else b; s0, s1 = a / fx, b / fx; B_ = []
        for q in r['b']:
            im, cv = cv2.imdecode(np.frombuffer(q['im'], np.uint8), 1), cv2.imdecode(np.frombuffer(q['cov'], np.uint8), 0); f = lambda A: A[:, int(round(s0 / c['len'] * A.shape[1])):max(int(round(s0 / c['len'] * A.shape[1])) + 2, int(round(s1 / c['len'] * A.shape[1])))]; B_.append(dict(q, im=cv2.imencode('.png', f(im))[1].tobytes(), cov=cv2.imencode('.png', f(cv))[1].tobytes()))
        r_ = nosky(tarp(dict(r, b=B_, len=s1 - s0, zg=np.interp(np.linspace(s0, s1, max(2, int(s1 - s0) + 1)), np.linspace(0, c['len'], max(1, np.size(r['zg']))), np.ravel(r['zg'])), miss=1 - float(cc[a:b].sum() / max(hv[a:b].sum(), 1e-6))))); r_ = None if r_ is None or 'b' not in r_ else r_
        if r_ is None or shade(r_) is None: continue
        o.append((s0, s1, r_))
    return o

def folds(B, W, C, tiles, nr, skip, BW, wide=3.4, tol=.15):
    """家と家の段差や柱形などの細い壁で、写真のない物: 角を共有する、写真のある壁（同じタイル）の「端の絵」を、角で折り返して貼る。
    戻り値: チャート番号 → (写真の壁, 'R' その右どなり / 'L' 左どなり, 角からの距離, 幅), id(どのチャートにも入らない壁) → 同じ + 左端の座標"""
    src = lambda b: (B[b]['rec'].get('attr') or {}).get('src'); FO, FN = {}, {}
    for t in set(tiles) | set(nr):
        E = [[], []]; S = []                                                                    # 右端・左端（xy, 建物, 高さの範囲, 写真の壁, 向き, 距離, 欠け）
        for i, c, r in tiles.get(t, []):
            p, _ = F.chart_points(c, np.array([0., c['len']]), np.array([0., 0.]))
            if r is not None and not r.get('fin') and not skip(i) and r['miss'] < .5 and c['len'] > .5: E[0].append((p[1, :2], c['b'], c['z0'], c['z1'], i, 0., r['miss'])); E[1].append((p[0, :2], c['b'], c['z0'], c['z1'], i, 0., r['miss']))
            elif r is None and not skip(i) and src(c['b']) not in ('fen', 'civ'):
                if c['len'] <= (2. if i in BW else wide): S.append((('c', i, 0.), p[0, :2], p[1, :2], c['b'], c['z0'], c['z1'], c['len'])); continue
                h = c['z1'] - c['z0']; g = [shapely.affinity.translate(W[k]['vis'], to_local(W[k]), 0) for k in c['walls']]; lo = [q for q in (v.intersection(sg.box(-9, c['z0'] - 9, 1e4, c['z0'] + .6 * h)) for v in g) if not q.is_empty and q.area > .05]
                if not lo: continue
                a, b = min(q.bounds[0] for q in lo), max(q.bounds[2] for q in lo)                   # となりの家にほとんどかくれて、端の細い帯だけが見えている側壁
                if b - a > 1.6 or min(a, c['len'] - b) > .3: continue
                q, _ = F.chart_points(c, np.array([max(a, 0.), min(b, c['len'])]), np.array([0., 0.])); S.append((('s', i, a), q[0, :2], q[1, :2], c['b'], c['z0'], c['z0'] + .6 * h, b - a))
        for w in nr.get(t, []):
            if w['vis'].is_empty or src(w['b']) in ('fen', 'civ') or w.get('lq') or w.get('saka') is not None: continue
            q = w['q'][0][:, :2]; u = q @ w['d']; a, b, z0, z1 = u.min(), u.max(), w['vis'].bounds[1], w['vis'].bounds[3]
            if b - a <= wide: S.append((('w', id(w), float(a)), q[np.argmin(u)], q[np.argmax(u)], w['b'], z0, z1, float(b - a)))
        for _ in range(3):
            left = []
            for s in S:
                k, p0, p1, b, z0, z1, ln = s; best = None
                for side, p in ((0, p0), (1, p1)):
                    for e in E[side]:
                        if abs(e[0][0] - p[0]) > tol or abs(e[0][1] - p[1]) > tol or e[5] + ln > wide: continue
                        ov = min(z1, e[3]) - max(z0, e[2])
                        if ov < .5 * (z1 - z0): continue
                        v = (e[1] != b) * 1. + e[6] + e[5] * .3 + math.hypot(*(e[0] - p)) * 2 + max(0, 1 - ov / max(z1 - z0, .1))
                        if best is None or v < best[0]: best = (v, e, side)
                if best is None: left.append(s); continue
                e, side = best[1:]; o = (e[4], 'RL'[side], e[5], ln)
                if k[0] in 'cs': FO[k[1]] = (*o, k[2], k[0] == 's')
                else: FN[k[1]] = (*o, k[2])
                E[side].append((p1 if side == 0 else p0, b, z0, z1, e[4], e[5] + ln, e[6]))          # その先の細い壁へ続ける
            if len(left) == len(S): break
            S = left
    return FO, FN

def fold(q, L, o, g, at, put):
    """細い壁の多角形 g（左端 = 0）に、壁 q（幅 L）の端の絵を、.8 m ごとに折り返しながら貼る。at: 左端からの距離 → 世界の xy"""
    _, side, off, ln = o[:4]; pp = min(.8, L * .5); d0, sn = (off, 1) if side == 'R' else (off + ln, -1)
    for k in range(int((off + 1e-6) // pp), int(math.ceil((off + ln) / pp - 1e-6))):
        lo, hi = k * pp - off, (k + 1) * pp - off; lo, hi = (-9. if k * pp <= off else lo), (99. if (k + 1) * pp >= off + ln else hi); a = g.intersection(sg.box(lo, -1e4, hi, 1e4) if side == 'R' else sg.box(ln - hi, -1e4, ln - lo, 1e4))
        if a.is_empty: continue
        e0, e1 = (d0 - k * pp, sn) if k % 2 == 0 else ((k + 1) * pp - d0, -sn); c0, c1 = (L - e0, -e1) if side == 'R' else (e0, e1)      # s' = c0 + c1・s
        def back(V, c0=c0, c1=c1): return np.c_[at((V[:, :1] - c0) * c1), V[:, 1:]]
        back.flip = c1 < 0; a = shapely.transform(a, lambda V: np.c_[c0 + c1 * V[:, 0], V[:, 1]]); put(q, a if a.is_valid else a.buffer(0), back)

def lowtint(r):
    """低い胸壁の写真から、上の笠石を除いた壁の色（B, G, R）。草の緑や暗すぎる絵は使わない"""
    if not r or 'b' not in r or r['miss'] > .75: return None
    P = []
    for b in r['b']:
        c = cv2.imdecode(np.frombuffer(b['cov'], np.uint8), 0); a = cv2.resize(cv2.imdecode(np.frombuffer(b['im'], np.uint8), 1), (c.shape[1], c.shape[0]), interpolation=cv2.INTER_AREA).astype(np.float32); z = b['zt'] - (np.arange(c.shape[0]) + .5) / c.shape[0] * (b['zt'] - b['zb']); m = (c > 127) & (z > r['zg'].min() + .15 if hasattr(r['zg'], 'min') else z > np.min(r['zg']) + .15)[:, None] & (z < r['b'][0]['zt'] - .45)[:, None]; m &= ~((a[..., 1] > 1.03 * a[..., 2] + 2) & (a[..., 1] > 1.12 * a[..., 0] + 4)) & (a.mean(-1) > 32); P.append(a[m])
    P = np.concatenate(P); return np.median(P, 0) if len(P) > 60 else None

def lowq(b, ws):
    """川べりの低い胸壁（歩道側の面も）。手前の人・車・ベンチが写り込みやすいので、写真でなく、れんがと石の模様にする"""
    r = b['rec']; a = r.get('attr') or {}
    if a.get('src') != 'civ' or not a.get('quay') or 'water' not in a: return False
    v = [(w['vis'].area, w['vis'].bounds[2] - w['vis'].bounds[0]) for w in ws if not w['vis'].is_empty]; return (r.get('h') or 9) < 3.6 or bool(v) and sum(a for a, _ in v) < 1.65 * sum(l for _, l in v)          # 坂に沿う壁は、見える高さの平均で決める

BR = sg.LineString([(-272, 10), (60, 87)])                                  # ポン・ヌフの中心の線（両はしの坂まで）
bkey = lambda B, i: int(abs(hash((round(float(B[i]['poly'].centroid.x)), round(float(B[i]['poly'].centroid.y)))))) % 97
def railk(c, zb):
    """柵の種類の番号。c: 棒の色（線形 rgb、rails.py）。なければ、前からの黒か灰"""
    if not c: return 110 if zb is None else 112
    q = [int(np.clip(round((12.92 * v if v <= .0031308 else 1.055 * v ** (1 / 2.4) - .055) * 15), 0, 15)) for v in c]; q[1] = max(q[1], 1); return 18400 + (0 if zb is None else 4096) + (q[0] << 8 | q[1] << 4 | q[2])
def generic(gen, w, O, B, base, col=None):
    """写真のない壁: 位置 + (横 m, 高さ m) + 種類"""
    b = B[w['b']]; zg = b['rec']['zg']; k = bkey(B, w['b']); at = b['rec'].get('attr') or {}; rail = CH.rail(b) or CH.was(b); zb = at.get('zb'); k = k if col is None else code555(col)      # rail: 柵。zb = 足元の高さ（下が壁の時）。None なら低い土台を付ける
    if w.get('saka') is not None: k = w['saka']
    elif w.get('lq') or lowq(b, [w]): k = 105 if BR.distance(sg.Point(w['q'][0][:, :2].mean(0))) < 14 else 101 if w.get('lc') is None else 2000 + (int(w['lc'][2]) >> 3 << 9 | int(w['lc'][1]) >> 3 << 4 | int(w['lc'][0]) >> 4); zg = w['vis'].bounds[3] - .95 if not w['vis'].is_empty else zg        # ポン・ヌフのたもとの胸壁は石
    for q in polys(w['vis']):
        if q.area < .02: continue
        if rail and (w['n'][0] + .001 * w['n'][1] <= 0 or q.bounds[2] - q.bounds[0] < .3): continue      # 柵は薄いので、向かい合う 2 面の片方だけを描く（2 重に見えないように）
        if rail:                                                                               # 上の線からの深さを渡す
            e = np.array(q.exterior.coords); a, c = e[:, 0].min(), e[:, 0].max(); f = lambda s_: e[np.abs(e[:, 0] - s_) < .02 + .02 * (c - a), 1].max(); za, zc = f(a), f(c); V, I = earcut(q.simplify(.01)); xy = np.outer(V[:, 0], w['d']) + w['n'] * float(w['q'][0][:, :2].mean(0) @ w['n']) - O; gen.add(np.c_[C100(xy), C100(V[:, 1:]), C100(V[:, :1] - w['sz'].bounds[0]), C100((za + (zc - za) * (V[:, 0] - a) / max(c - a, .01) - V[:, 1])[:, None]), np.full(len(V), railk(at.get('col'), zb))], I); continue
        V, I = earcut(q.simplify(.01)); xy = np.outer(V[:, 0], w['d']) + w['n'] * float(w['q'][0][:, :2].mean(0) @ w['n']) - O; gen.add(np.c_[C100(xy), C100(V[:, 1:]), C100(V[:, :1] - w['sz'].bounds[0]), C100(V[:, 1:] - zg), np.full(len(V), k)], I)

# ---------------------------------------------------------------- 屋根・軒
def roofs(t, B, W):
    O = np.array([t[0] * TS, t[1] * TS]); bx = sg.box(O[0], O[1], O[0] + TS, O[1] + TS); g = Geo()
    for b in B:
        a = b['poly'].bounds
        if a[0] > O[0] + TS or a[2] < O[0] or a[1] > O[1] + TS or a[3] < O[1]: continue
        for q, n, ar in b['roofs']:
            if n[2] < .06: continue
            p = sg.Polygon(q[0][:, :2], [h[:, :2] for h in q[1:]]); p = p if p.is_valid else p.buffer(0); p = p.intersection(bx); p = p.difference(b['cut']) if 'cut' in b else p; d = float(q[0].mean(0) @ n)
            for r in polys(p):
                if r.area < .01: continue
                V, I = earcut(r); z = (d - V @ n[:2]) / n[2]; g.add(np.c_[C100(V - O), C100(z)], I)
    return g.out(dict(p=3))

# ---------------------------------------------------------------- 地形
def smooth_ground(g, in_b):
    """点群の地面のざらつき（数 cm）を消す。段差（階段・擁壁）は残す"""
    g = cv2.medianBlur(g.astype(np.float32), 5); wt = (~in_b).astype(np.float32); f = g - H0
    for sr in (.35, .10): f = cv2.bilateralFilter(f, 11, sr, 2.2)
    s = cv2.GaussianBlur(f, (0, 0), 1.0); e = np.abs(cv2.GaussianBlur(f, (0, 0), 2.) - f) > .10; return np.where(cv2.dilate(e.astype(np.uint8), np.ones((3, 3), np.uint8)) > 0, f, s) + H0

def kerb_runs(t):
    """タイルの中の縁石 [(点 (n, 2) タイルの左下から m, 高い側への向き (n, 2), 低い側の高さ, 高い側の高さ)]。1.1 m ごとに点を置き、線の両端では段差をなくす"""
    import kerbs as K
    X, Y = int((t[0] * TS + E0) // 250) * 250, int((t[1] * TS + N0) // 250) * 250; O = np.array([t[0] * TS, t[1] * TS]); R = []
    for q in K.lines(X, Y):
        p = q[:, :2] - O
        if p[:, 0].max() < 0 or p[:, 1].max() < 0 or p[:, 0].min() > TS or p[:, 1].min() > TS or len(p) < 2: continue
        d = np.r_[0, np.cumsum(np.hypot(*np.diff(p, axis=0).T))]; L = d[-1]; f = lambda u, a: np.interp(u, d, a); u = set(d.tolist()) | {min(.5, L / 2), max(L - .5, L / 2)}
        for a, b in zip(d[:-1], d[1:]): u |= set(np.linspace(a, b, max(1, int(math.ceil((b - a) / 1.1))) + 1).tolist())
        for a in (0, 1):                                                                       # タイルの縁を横切る所
            for v in (0., TS): i = np.flatnonzero((p[:-1, a] - v) * (p[1:, a] - v) < 0); u |= set((d[i] + (v - p[i, a]) / (p[i + 1, a] - p[i, a]) * (d[i + 1] - d[i])).tolist())
        u = np.array(sorted(u)); u = u[np.r_[True, np.diff(u) > .02]]; P = np.c_[f(u, p[:, 0]), f(u, p[:, 1])]; e = .15; T_ = np.c_[f(u + e, p[:, 0]) - f(u - e, p[:, 0]), f(u + e, p[:, 1]) - f(u - e, p[:, 1])]; T_ /= np.maximum(np.hypot(T_[:, 0], T_[:, 1]), 1e-6)[:, None]; N = np.c_[-T_[:, 1], T_[:, 0]]; zl, zh = f(u, q[:, 2]), f(u, q[:, 3]); k = np.clip(np.minimum(u, L - u) / .5, .06, 1); m = (zl + zh) / 2; zl, zh = m + (zl - m) * k, m + (zh - m) * k
        inn = (P > -1e-6).all(1) & (P < TS + 1e-6).all(1)
        for c in AL.seats(O[0] - 3, O[1] - 3, O[0] + TS + 3, O[1] + TS + 3): inn &= np.hypot(*(P + O - c).T) > 1.9
        i = 0
        while i < len(u):
            if not inn[i]: i += 1; continue
            j = i
            while j + 1 < len(u) and inn[j + 1]: j += 1
            if j > i: R.append((P[i:j + 1], N[i:j + 1], zl[i:j + 1], zh[i:j + 1]))
            i = j + 1
    return MTO.kerb(SP.kerb(CAP.kerb(AL.kerb(R, O, TS), O, TS), O, TS), O, TS)

def near_ground(R, zg, tol=.5):
    """縁石の線のうち、地面からはなれた所（上を渡る橋の縁石など）を外す"""
    O = []
    for P, N, zl, zh in R:
        ok = np.abs((zl + zh) / 2 - zg(P[:, 0], P[:, 1])) < tol; i = 0
        while i < len(P):
            j = i
            while j + 1 < len(P) and ok[i] and ok[j + 1]: j += 1
            if ok[i] and j > i: O.append((P[i:j + 1], N[i:j + 1], zl[i:j + 1], zh[i:j + 1]))
            i = j + 1
    return O

def kerb_mesh(V, R, smp):
    """縁石の線にそって頂点を入れ直す。V: 地面の頂点（m）。戻り値は新しい頂点と三角形"""
    from scipy.spatial import cKDTree, Delaunay
    S = []
    for P, N, zl, zh in R:
        d = np.r_[0, np.cumsum(np.hypot(*np.diff(P, axis=0).T))]; u = np.linspace(0, d[-1], max(2, int(d[-1] / .15))); f = lambda a: np.interp(u, d, a); S.append(np.c_[f(P[:, 0]), f(P[:, 1]), f(N[:, 0]), f(N[:, 1]), f(zl), f(zh)])
    S = np.concatenate(S); T_ = cKDTree(S[:, :2]); d, i = T_.query(V[:, :2]); q = S[i]; bd = lambda a: (a < 1e-6) | (a > TS - 1e-6); corner = bd(V[:, 0]) & bd(V[:, 1]); side = np.where(((V[:, :2] - q[:, :2]) * q[:, 2:4]).sum(1) > 0, 1., -1.); zk = np.where(side > 0, q[:, 5], q[:, 4]); b = q[:, :2] + q[:, 2:4] * side[:, None] * 1.; zt = smp(np.clip(b[:, 0], 0, TS), np.clip(b[:, 1], 0, TS)); w = np.clip(d, 0, 1); V = V.copy(); n = d < 1.; V[n, 2] = (zk + (zt - zk) * w)[n]; V = V[(d > .6) | corner]; A = [V]
    for P, N, zl, zh in R:
        for e, z in ((-.02, zl), (.13, zh - .012)):
            a = P + e * N
            for k in (0, 1): a[:, k] = np.where(P[:, k] < 1e-6, 0, np.where(P[:, k] > TS - 1e-6, TS, a[:, k]))
            A.append(np.c_[a, z])
    A = np.concatenate(A); A[:, :2] = np.clip(np.round(A[:, :2], 2), 0, TS); _, i = np.unique(np.round(A[:, :2] * 100).astype(int), axis=0, return_index=True); A = A[np.sort(i)]; I = Delaunay(A[:, :2], qhull_options='Qbb Qc Qz Q12').simplices; e1, e2 = A[I[:, 1], :2] - A[I[:, 0], :2], A[I[:, 2], :2] - A[I[:, 0], :2]; cr = e1[:, 0] * e2[:, 1] - e1[:, 1] * e2[:, 0]; I = I[np.abs(cr) > 1e-4]; cr = cr[np.abs(cr) > 1e-4]; I[cr < 0] = I[cr < 0][:, ::-1]; return A, I

def mesh_z(V, I, Q):
    """地面の三角形（頂点 V、番号 I）の、点 Q (n, 2) での高さ。外は nan"""
    T = V[I]; lo, hi = T[..., :2].min(1) - 1e-3, T[..., :2].max(1) + 1e-3; o = np.full(len(Q), np.nan); a, b, c = T[:, 0], T[:, 1], T[:, 2]; D = (b[:, 0] - a[:, 0]) * (c[:, 1] - a[:, 1]) - (c[:, 0] - a[:, 0]) * (b[:, 1] - a[:, 1]); D = np.where(np.abs(D) < 1e-9, 1e-9, D)
    for k in range(0, len(Q), 400):
        q = Q[k:k + 400]; i, j = np.nonzero((q[:, None, 0] >= lo[None, :, 0]) & (q[:, None, 0] <= hi[None, :, 0]) & (q[:, None, 1] >= lo[None, :, 1]) & (q[:, None, 1] <= hi[None, :, 1])); p = q[i]; v = ((p[:, 0] - a[j, 0]) * (c[j, 1] - a[j, 1]) - (c[j, 0] - a[j, 0]) * (p[:, 1] - a[j, 1])) / D[j]; w = ((b[j, 0] - a[j, 0]) * (p[:, 1] - a[j, 1]) - (p[:, 0] - a[j, 0]) * (b[j, 1] - a[j, 1])) / D[j]; ok = (v > -1e-3) & (w > -1e-3) & (v + w < 1.002); z = a[j, 2] + v * (b[j, 2] - a[j, 2]) + w * (c[j, 2] - a[j, 2]); r = np.full(len(q), np.nan); r[i[ok]] = z[ok]; o[k:k + 400] = r
    return o

def terrain(t, foot, inside=None):
    x0, y0 = t[0] * TS + E0, t[1] * TS + N0; m = 8; g = MTO.level(SP.level(CAP.level(AL.level(F.fill_nan(ras_window('gnd', x0 - m, y0 - m, x0 + TS + m, y0 + TS + m)).astype(np.float32), x0 - m - E0, y0 + TS + m - N0), x0 - m - E0, y0 + TS + m - N0), x0 - m - E0, y0 + TS + m - N0), x0 - m - E0, y0 + TS + m - N0); fb = cv2.resize(foot.astype(np.float32), (g.shape[1], g.shape[0]), interpolation=cv2.INTER_AREA) if foot is not None else np.zeros_like(g); in_b = fb > .95; s = smooth_ground(g, in_b); wt = (~in_b).astype(np.float32); lo = cv2.GaussianBlur(s * wt, (0, 0), 6) / np.maximum(cv2.GaussianBlur(wt, (0, 0), 6), 1e-3); s = np.where(cv2.erode(in_b.astype(np.uint8), np.ones((5, 5), np.uint8)) > 0, np.where(wt.sum() > 0, lo, s) - .1, s)
    n = 257; k = np.arange(n) / (n - 1) * TS; X, Y = np.meshgrid(k, k); smp = lambda X, Y: cv2.remap(s.astype(np.float32), ((X + m) / .5 - .5).astype(np.float32), ((TS + m - Y) / .5 - .5).astype(np.float32), cv2.INTER_LINEAR) - H0
    z, _, _ = CV.shape_ground(X + t[0] * TS, Y + t[1] * TS, smp(X, Y)); z = z.astype(np.float32); k1 = np.arange(126.) / 125 * TS; X1, Y1 = np.meshgrid(k1, k1); zp, un, we = CV.shape_ground(X1 + t[0] * TS, Y1 + t[1] * TS, smp(X1, Y1), cut=1.6)       # 走る計算用（壁ぎわは下の段の高さ）
    P, I = M.rtin(z, .05); V = np.c_[P * TS / (n - 1), z[P[:, 1], P[:, 0]]]; G = Geo(); KR = near_ground(kerb_runs(t), lambda a, b: CV.shape_ground(a[None] + t[0] * TS, b[None] + t[1] * TS, smp(a[None], b[None]))[0][0])
    BR = CAP.breaks(np.array([t[0] * TS, t[1] * TS]), TS) + MTO.breaks(np.array([t[0] * TS, t[1] * TS]), TS)                                  # 階段の穴のふち
    if KR or BR: V, I = kerb_mesh(V, KR + BR, lambda a, b: CV.shape_ground(a[None] + t[0] * TS, b[None] + t[1] * TS, smp(a[None], b[None]))[0][0])
    dc = AL.decals(np.array([t[0] * TS, t[1] * TS]), TS, lambda p: mesh_z(V, I, p)); mk = Geo(); O_ = np.array([t[0] * TS, t[1] * TS], float); DK = CV.decks((O_[0], O_[1], O_[0] + TS, O_[1] + TS))
    if dc: mk.add(np.c_[C100(dc[0][:, :3]), np.round(dc[0][:, 3:5] * 100).astype(int), dc[0][:, 5]], dc[1])
    def zr(p, b):                                                                                # レールの高さ: 橋の上は橋の床、ほかは地面
        z_ = mesh_z(V, I, p)
        for v_, i_ in (DK if b.any() else []): q_ = mesh_z(np.c_[v_[:, :2] - O_, v_[:, 2]], i_, p); z_ = np.where(b & np.isfinite(q_), np.fmax(z_, q_), z_)
        return z_
    rl = TRL.mesh(O_, TS, zr)
    if rl: mk.add(np.c_[C100(rl[0][:, :3]), np.round(rl[0][:, 3:5] * 100).astype(int), rl[0][:, 5]].astype(int), rl[1])
    # 建物の中にすっぽり入る三角形は見えないので捨てる
    er = cv2.erode(in_b.astype(np.uint8), np.ones((3, 3), np.uint8)); q = lambda p: er[np.clip(((TS + m - p[:, 1]) / .5).astype(int), 0, er.shape[0] - 1), np.clip(((p[:, 0] + m) / .5).astype(int), 0, er.shape[1] - 1)] > 0; T3 = V[I][:, :, :2]; ins = np.ones(len(I), bool)
    for w in ((1, 0, 0), (0, 1, 0), (0, 0, 1), (.5, .5, 0), (0, .5, .5), (.5, 0, .5), (.33, .33, .34), (.6, .2, .2), (.2, .6, .2), (.2, .2, .6)): ins &= q(np.einsum('nij,i->nj', T3, np.float64(w)))
    e1, e2 = T3[:, 1] - T3[:, 0], T3[:, 2] - T3[:, 0]; big = np.abs(e1[:, 0] * e2[:, 1] - e1[:, 1] * e2[:, 0]) / 2 > 300; G.add(C100(V), I[~(ins & ~big)])
    # 縁のスカート（隣とのすき間を隠す）
    for ax, v in ((0, 0), (0, TS), (1, 0), (1, TS)):
        e = np.nonzero(np.abs(V[:, ax] - v) < 1e-6)[0]; e = e[np.argsort(V[e, 1 - ax])]; a = V[e]; lo = a - [0, 0, .5]; k = len(e); I2 = np.array([[j, j + 1, k + j] for j in range(k - 1)] + [[j + 1, k + j + 1, k + j] for j in range(k - 1)]); G.add(C100(np.r_[a, lo]), I2 if (ax == 1) == (v == 0) else I2[:, ::-1])
    kb = [np.round(np.c_[a, zl, zh] * 100).astype(int) for a, _, zl, zh in KR]; return G.out(dict(p=3), True), zp, un, we, kb, mk.out(dict(p=3, u=2, k=1)) if mk.n else None

def eaves(t, B, W):
    """軒: 傾いた屋根が、見えている壁の上で外へ張り出す部分（上面・鼻先・軒裏）"""
    O = np.array([t[0] * TS, t[1] * TS]); g = Geo(); RP = {}
    for w in W:
        if not w['own'] or w['vis'].is_empty or w['vis'].area < .5: continue
        q = w['q'][0]; m = q[:, :2].mean(0)
        if not (O[0] <= m[0] < O[0] + TS and O[1] <= m[1] < O[1] + TS): continue
        b = B[w['b']]; n, d = w['n'], w['d']; u = q[:, :2] @ d; k = len(q); sgn = 1 if (np.roll(u, -1) * q[:, 2] - u * np.roll(q[:, 2], -1)).sum() > 0 else -1; zc = q[:, 2].mean()
        for i in range(k):
            a, c = q[i], q[(i + 1) % k]; du = u[(i + 1) % k] - u[i]
            if abs(du) < .25 or (du > 0) != (sgn > 0): continue                                # 上の辺だけ（反時計回りなら右から左へ進む辺）
            if du < 0: a, c = c, a
            mid = (a + c) / 2; pl = None
            for r in b['roofs']:
                rn = r[1]
                if rn[2] > .985 or rn[2] < .3: continue
                if abs((mid - r[0][0][0]) @ rn) < .06 and abs((a - r[0][0][0]) @ rn) < .08 and abs((c - r[0][0][0]) @ rn) < .08:
                    if w['b'] not in RP: RP[w['b']] = {}
                    key = id(r[0]); pg = RP[w['b']].setdefault(key, sg.Polygon(r[0][0][:, :2]).buffer(.05))
                    if pg.contains(sg.Point(mid[:2] - n * .1)): pl = rn; break
            if pl is None: continue
            # 見えている壁の上の辺だけ
            if not w['vis'].buffer(.08).contains(sg.Point((u[i] + u[(i + 1) % k]) / 2, mid[2] - .1)): continue
            sl = -(pl[0] * n[0] + pl[1] * n[1]) / pl[2]; e = .42 if sl < -.05 else (.30 if abs(sl) <= .05 else 0.)
            if e == 0: continue
            th = .14; o = np.r_[n * e, sl * e]; a = a + [0, 0, .02]; c = c + [0, 0, .02]; dn = np.array([0, 0, -th]); ext = np.r_[d * .0, 0]; A, Cc = a - ext, c + ext; pt = np.array([A, Cc, Cc + o, A + o]); uv = np.array([p[:2] - n * .42 for p in (A, Cc, Cc, A)]); uv[2:] += n * .15
            V = np.r_[pt, pt[2:], pt[2:] + dn, pt[2:] + dn, [A + dn * 1.6, Cc + dn * 1.6]]; UV = np.r_[uv, uv[2:], uv[2:], uv[2:], uv[:2]]; K = np.r_[[0] * 4, [1] * 4, [2] * 4]; I = np.array([[0, 2, 3], [0, 1, 2], [4, 5, 7], [4, 7, 6], [8, 9, 11], [8, 11, 10]])
            g.add(np.c_[C100(V[:, :2] - O), C100(V[:, 2:]), C100(UV - O), K], I)
    return g.out(dict(p=3, u=2, k=1))

def aux_map(x0, y0, x1, y1):
    """1 m の格子: 空の見える割合（地面。建物は光を通さず、樹冠は通り抜ける長さに応じて弱める）、まわりの建物の高さ。環境光の計算用"""
    import skyview as SV
    sv, _, bh, m = SV.view(x0, y0, x1, y1); bh = np.maximum(bh, 0); mk = (bh > 2.5).astype(np.float32); rh = cv2.GaussianBlur(bh * mk, (0, 0), 12) / np.maximum(cv2.GaussianBlur(mk, (0, 0), 12), .02); out = mk > 0
    from scipy.ndimage import distance_transform_edt
    if (~out).any(): sv = sv[tuple(distance_transform_edt(out, return_distances=False, return_indices=True))]
    sv = cv2.GaussianBlur(sv.astype(np.float32), (0, 0), .8); c = np.s_[m:-m, m:-m]; return sv[c], rh[c]

def outlines(t, B):
    """当たり判定用の建物の外形"""
    O = np.array([t[0] * TS, t[1] * TS]); bx = sg.box(O[0] - .5, O[1] - .5, O[0] + TS + .5, O[1] + TS + .5); R = []
    U = shapely.union_all([b['poly'].buffer(.05, join_style='mitre') for b in B if b['poly'].intersects(bx)]) if B else None
    if U is None or U.is_empty: return R
    import porches as PO; Q = PO.near(*bx.bounds)                                                             # 下を通り抜ける道は、当たりからも抜く
    import canopy as CN; Q = [r['q'] for r in Q] + CN.open_(bx.bounds)                                        # 柱だけの大きな屋根の下も通れる
    if Q: U = U.difference(shapely.union_all(Q))
    for p in polys(U.buffer(-.05, join_style='mitre').simplify(.12).buffer(0).intersection(bx)):
        for r in [p.exterior] + list(p.interiors): c = np.array(r.coords)[:-1]; R.append(M.delta(C100(c - O)))
    return R

# ---------------------------------------------------------------- 地面と屋根の絵
def foot_mask(x0, y0, x1, y1, res, B, grow=0.):
    """建物の外形の塗りつぶし（行 0 = 北）"""
    H, Wd = int(round((y1 - y0) / res)), int(round((x1 - x0) / res)); m = np.zeros((H, Wd), np.uint8)
    for b in B:
        if (b.get('rec') or {}).get('cano'): continue                                            # 下を通れる張り出し（toits.py）は、地面のほうを描く
        p = b['poly'] if not grow else b['poly'].buffer(grow)
        for q in polys(p):
            f = lambda r: np.round(np.c_[(np.array(r.coords)[:, 0] + E0 - x0) / res, (y1 - np.array(r.coords)[:, 1] - N0) / res] * 16).astype(np.int32)
            cv2.fillPoly(m, [f(q.exterior)] + [f(r) for r in q.interiors], 1, shift=4)
    return m

_MO = {}
def mosaic(kind, X, Y, m=20):
    """升目とまわり m メートルの航空写真をつないだ絵。同じ升目では使い回す（5 cm の写真は、読むだけで 1 枚 0.25 秒かかる）"""
    import fetch_ortho as FO
    if (kind, X, Y) not in _MO:
        if len(_MO) > 3 or any(k[1:] != (X, Y) for k in _MO): _MO.clear()
        c = int(round(250 / FO.LAY[kind][1])); b = int(round(m / FO.LAY[kind][1])); A = np.zeros((c + 2 * b, c + 2 * b, 3), np.uint8); A.flags.writeable = True
        for i in (-1, 0, 1):
            for j in (-1, 0, 1):
                f = FO.path(kind, X + 250 * i, Y + 250 * j); a = cv2.imread(f) if os.path.exists(f) else None
                if a is None or a.shape[0] != c: continue
                ax, ay = b + i * c, b - j * c; sx0, sx1, sy0, sy1 = max(0, -ax), min(c, c + 2 * b - ax), max(0, -ay), min(c, c + 2 * b - ay); A[sy0 + ay:sy1 + ay, sx0 + ax:sx1 + ax] = a[sy0:sy1, sx0:sx1]
        _MO[kind, X, Y] = A
    return _MO[kind, X, Y], m

def ortho_tile(x0, y0, x1, y1, n, kind='pcrs'):
    """航空写真を任意の範囲で切り出す（250 m の升目から）"""
    import fetch_ortho as FO
    res = FO.LAY[kind][1]; H, Wd = int(round((y1 - y0) / res)), int(round((x1 - x0) / res)); X, Y = int((x0 + x1) / 2 // 250) * 250, int((y0 + y1) / 2 // 250) * 250
    if x0 >= X - 20 and x1 <= X + 270 and y0 >= Y - 20 and y1 <= Y + 270 and Wd * res > 60:
        A, m = mosaic(kind, X, Y); u, v = int(round((x0 - X + m) / res)), int(round((Y + 250 + m - y1) / res)); A = A[v:v + H, u:u + Wd]
        if A.shape[:2] == (H, Wd): return cv2.resize(A, (n, n), interpolation=cv2.INTER_AREA) if n else A.copy()
    A = np.zeros((H, Wd, 3), np.uint8)
    for X in range(int(x0 // 250) * 250, int(math.ceil(x1 / 250)) * 250, 250):
        for Y in range(int(y0 // 250) * 250, int(math.ceil(y1 / 250)) * 250, 250):
            f = FO.path(kind, X, Y)
            if not os.path.exists(f): continue
            a = cv2.imread(f); k = a.shape[0]; ax, ay = int(round((X - x0) / res)), int(round((y1 - Y - 250) / res)); sx0, sx1, sy0, sy1 = max(0, -ax), min(k, Wd - ax), max(0, -ay), min(k, H - ay)
            if sx0 < sx1 and sy0 < sy1: A[sy0 + ay:sy1 + ay, sx0 + ax:sx1 + ax] = a[sy0:sy1, sx0:sx1]
    return cv2.resize(A, (n, n), interpolation=cv2.INTER_AREA) if n else A

def gnd_tile(t):
    """ground.py が作った 250 m の絵から、このタイルの分を切り出す"""
    X, Y = int((t[0] * TS + E0) // 250) * 250, int((t[1] * TS + N0) // 250) * 250; f = f'{OUT}/gnd/{X}_{Y}.webp'
    if not os.path.exists(f): return None
    a = cv2.imread(f); j = int(round((t[0] * TS + E0 - X) / TS)); i = 1 - int(round((t[1] * TS + N0 - Y) / TS)); return a[i * TOP:(i + 1) * TOP, j * TOP:(j + 1) * TOP]

def undark(g, t, pc=None):
    """写真に写りこんだ小さな影のしみを消す（stains.py）"""
    import stains as ST, kerbs as K
    X, Y = int((t[0] * TS + E0) // 250) * 250, int((t[1] * TS + N0) // 250) * 250; a = K.classes(X, Y)
    if a is None: return g
    j = int(round((t[0] * TS + E0 - X) / TS)); i = 1 - int(round((t[1] * TS + N0 - Y) / TS)); a = a[i * 500:(i + 1) * 500, j * 500:(j + 1) * 500]; x, y = t[0] * TS + E0, t[1] * TS + N0
    O = [ortho_tile(x, y, x + TS, y + TS, TOP, 'pcrs') if pc is None else pc, ortho_tile(x, y, x + TS, y + TS, TOP, 'hr')]; g = ST.dim(g, O, a, TS / TOP); return ST.lift(g, O, cv2.resize(((a == 1) | (a == 2)).astype(np.float32), (TOP, TOP), interpolation=cv2.INTER_LINEAR), TS / TOP)

def mat_tile(t):
    """舗装の種類と向き（mater.py、0.25 m）"""
    import mater
    X, Y = int((t[0] * TS + E0) // 250) * 250, int((t[1] * TS + N0) // 250) * 250; a = mater.get(X, Y)
    if a is None: return None
    j = int(round((t[0] * TS + E0 - X) / TS)); i = 1 - int(round((t[1] * TS + N0 - Y) / TS)); return SP.mat(CAP.mat(AL.mat(a[i * 500:(i + 1) * 500, j * 500:(j + 1) * 500], t[0] * TS, (t[1] + 1) * TS), t[0] * TS, (t[1] + 1) * TS), t[0] * TS, (t[1] + 1) * TS)

def surf(t):
    """路面の種類（1 m の格子、行 0 = 北。0 不明 1 車道 2 歩道・広場 3 土・草）"""
    X, Y = int((t[0] * TS + E0) // 250) * 250, int((t[1] * TS + N0) // 250) * 250; import kerbs as K; a = K.classes(X, Y)
    if a is None: return np.zeros((125, 125), np.float32)
    j = int(round((t[0] * TS + E0 - X) / TS)); i = 1 - int(round((t[1] * TS + N0 - Y) / TS)); a = a[i * 500:(i + 1) * 500, j * 500:(j + 1) * 500]; v = np.stack([cv2.resize((a == k).astype(np.float32), (125, 125), interpolation=cv2.INTER_AREA) for k in (1, 2, 3)]); return np.where(v.max(0) > .05, v.argmax(0) + 1, 0).astype(np.float32)

def top_tex(t, B):
    import zebra as ZB
    x0, y0 = t[0] * TS + E0, t[1] * TS + N0; m = 16; k = int(TOP * (TS + 2 * m) / TS); a = ortho_tile(x0 - m, y0 - m, x0 + TS + m, y0 + TS + m, k); f = foot_mask(x0 - m, y0 - m, x0 + TS + m, y0 + TS + m, (TS + 2 * m) / k, B)
    if a.max() == 0: return np.full((TOP, TOP, 3), 120, np.uint8)
    a = TO.warp(a.copy(), x0 - m - E0, y0 + TS + m - N0, (TS + 2 * m) / k, ortho_tile)
    c = int(round(m * TOP / TS)); pc = a[c:c + TOP, c:c + TOP].copy(); a = flat_top(a, f); r = a[c:c + TOP, c:c + TOP]; g = gnd_tile(t)
    if g is None: return r
    g = undark(g, t, pc)
    # 屋根は建物の外形より 18 cm 内がわだけ（外形いっぱいに描くと、壁の足もとの地面に、かわらのしまが白黒の点線になって出る）。岸の壁の上の石は細いので 6 cm だけ。その外は、影と車を消した地面
    bc = [b for b in B if b['rec']['key'][2] == 'c']; k2 = cv2.erode(foot_mask(x0 - m, y0 - m, x0 + TS + m, y0 + TS + m, (TS + 2 * m) / k, [b for b in B if b['rec']['key'][2] != 'c']), np.ones((7, 7), np.uint8))
    if bc: k2 = np.maximum(k2, cv2.erode(foot_mask(x0 - m, y0 - m, x0 + TS + m, y0 + TS + m, (TS + 2 * m) / k, bc), np.ones((3, 3), np.uint8)))
    k2 = k2[c:c + TOP, c:c + TOP].astype(np.float32); k2 = cv2.GaussianBlur(k2, (0, 0), .7)[..., None]; g = PVC.paint(grade(g, road_tile(t), asphalt(t)), t); g = edges(g, t); g = ZB.paint(g, t[0] * TS, (t[1] + 1) * TS); g = kerb_clean(np.clip(g, 0, 255).astype(np.uint8), t); g = TRL.clean(g, np.array([t[0] * TS, t[1] * TS], float), TS); g = CAP.paint(AL.paint(np.clip(g, 0, 255).astype(np.uint8), t[0] * TS, (t[1] + 1) * TS, TS / TOP), t[0] * TS, (t[1] + 1) * TS, TS / TOP); g = SP.paint(g, t[0] * TS, (t[1] + 1) * TS, TS / TOP); return TO.paint((r * k2 + g * (1 - k2)).astype(np.uint8), t[0] * TS, (t[1] + 1) * TS, TS / TOP)

def kerb_clean(g, t):
    """写真の縁石の白い帯が、立体の縁石のわきに二重に見えるのを消す。線にそって 2 m 以上続く明るい帯だけを、すぐ外側の路面で置きかえる（横断歩道のしまと、車道に書いた文字 = 線にそって明暗がくり返す物は残す）"""
    R = kerb_runs(t); n = g.shape[0]; r = TS / n
    if not R: return g
    S = []; W = []; ts = np.arange(-.96, .961, .06); L = np.log(g.astype(np.float32).mean(-1) + 6); sat = (g.max(-1).astype(np.float32) - g.min(-1)) / (g.max(-1).astype(np.float32) + 6); L = np.where(sat < .30, L, L - .5 * (sat - .30))
    from scipy.ndimage import percentile_filter, distance_transform_edt as edt
    for P, N, _, _ in R:
        d = np.r_[0, np.cumsum(np.hypot(*np.diff(P, axis=0).T))]
        if d[-1] < 1.5: continue
        u = np.arange(0, d[-1], .12); f = lambda a: np.interp(u, d, a); p = np.c_[f(P[:, 0]), f(P[:, 1])]; q = np.c_[f(N[:, 0]), f(N[:, 1])]; q /= np.maximum(np.hypot(*q.T), 1e-6)[:, None]; X = p[:, :1] + q[:, :1] * ts; Y = p[:, 1:] + q[:, 1:] * ts; v = cv2.remap(L, (X / r - .5).astype(np.float32), ((TS - Y) / r - .5).astype(np.float32), cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE); lo, hi = v[:, ts < -.50], v[:, ts > .50]; k = lambda a: cv2.blur(np.median(a, 1).astype(np.float32)[:, None], (1, 9)); e = np.where(ts < 0, k(lo), k(hi)); k_ = (min(19, len(u) | 1), 1); m = percentile_filter(v, 30, size=k_); w = np.clip((m - e - .06) / .08, 0, 1) * (np.abs(ts) < .5); k2 = (min(9, len(u) | 1), 1); bl = lambda a: cv2.blur(a.astype(np.float32), (1, 9)); tx = bl(percentile_filter(v, 80, size=k2) - percentile_filter(v, 20, size=k2)) / np.maximum(bl(percentile_filter(v, 50, size=k_) - e), .05); wr = w * (ts < -.1); tx = (tx * wr).sum(1) / np.maximum(wr.sum(1), 1e-3); tx = cv2.dilate(np.clip((tx - .76) / .08, 0, 1).astype(np.float32)[:, None], np.ones((9, 1), np.uint8)); w *= np.where(ts < -.1, 1 - tx, 1); i0 = int(np.searchsorted(ts, .08)); b_ = cv2.morphologyEx((w > .15).astype(np.uint8), cv2.MORPH_CLOSE, np.ones((11, 5), np.uint8), borderType=cv2.BORDER_REPLICATE); w[:, i0:] *= 1 - cv2.blur(np.cumprod(b_[:, i0:], 1).astype(np.float32), (1, 7)); w = np.maximum(w, np.maximum(np.roll(w, 1, 1), np.roll(w, -1, 1)) * .9 * (np.abs(ts) > .02) * (ts < .1)); S.append(np.c_[p, q]); W.append(w)      # 立体の縁石のすぐ内がわに続く明るい帯は、幅の広い縁石なので残す
    if not S: return g
    S = np.concatenate(S); W = np.concatenate(W).astype(np.float32)
    if W.max() < .2: return g
    h = n // 2; I = np.full((h, h), -1, np.int32); j, i = np.clip((S[:, 0] / TS * h).astype(int), 0, h - 1), np.clip(((TS - S[:, 1]) / TS * h).astype(int), 0, h - 1); I[i, j] = np.arange(len(S)); ds, (a, b) = edt(I < 0, return_indices=True); near = cv2.resize((ds * TS / h < .75).astype(np.uint8), (n, n), interpolation=cv2.INTER_NEAREST) > 0; yy, xx = np.nonzero(near); k = I[a, b][yy // 2, xx // 2]; x, y = (xx + .5) * r, TS - (yy + .5) * r; q = S[k]; t_ = (x - q[:, 0]) * q[:, 2] + (y - q[:, 1]) * q[:, 3]; e = np.clip((t_ + .96) / .06, 0, len(ts) - 1.001); m = e.astype(int); e = e - m; w = (W[k, m] * (1 - e) + W[k, m + 1] * e) * (np.abs(t_) < .5); t2 = np.sign(t_) * (.98 - np.minimum(np.abs(t_), .49)); mx, my = np.meshgrid(np.arange(n, dtype=np.float32), np.arange(n, dtype=np.float32)); mx[yy, xx] = (x + q[:, 2] * (t2 - t_)) / r - .5; my[yy, xx] = (TS - y - q[:, 3] * (t2 - t_)) / r - .5; A = np.zeros((n, n, 1), np.float32); A[yy, xx, 0] = w; o = np.clip(g * (1 - A) + cv2.remap(g, mx, my, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE) * A, 0, 255).astype(np.uint8); return o

def edges(g, t):
    """舗装の上の、にじんだ標示・縁石・敷石の帯のふちをくっきりさせる（crisp.py）"""
    import kerbs as K, crisp as CR
    X, Y = int((t[0] * TS + E0) // 250) * 250, int((t[1] * TS + N0) // 250) * 250; a = K.classes(X, Y)
    if a is None: return g
    j = int(round((t[0] * TS + E0 - X) / TS)); i = 1 - int(round((t[1] * TS + N0 - Y) / TS)); a = a[i * 500:(i + 1) * 500, j * 500:(j + 1) * 500]
    return CR.sharpen(g, .85 * cv2.resize(cv2.GaussianBlur(((a == 1) | (a == 2)).astype(np.float32), (0, 0), 1.), (TOP, TOP), interpolation=cv2.INTER_LINEAR))

def road_tile(t):
    """車道の度合い（0..1、TOP の細かさ）"""
    import kerbs as K
    X, Y = int((t[0] * TS + E0) // 250) * 250, int((t[1] * TS + N0) // 250) * 250; a = K.classes(X, Y)
    if a is None: return None
    j = int(round((t[0] * TS + E0 - X) / TS)); i = 1 - int(round((t[1] * TS + N0 - Y) / TS)); return cv2.resize(cv2.GaussianBlur((a[i * 500:(i + 1) * 500, j * 500:(j + 1) * 500] == 1).astype(np.float32), (0, 0), 1.), (TOP, TOP), interpolation=cv2.INTER_LINEAR)

# 航空写真は、街で撮った写真（くもりの日・日なたの両方）とくらべて、灰色の舗装が黄緑によっている。その分を戻す（B, G, R の対数）
WB = np.float32([.018, 0., .012]) - .01
GRAY = np.float32([-.075, .017, .058])                                                         # この街のアスファルトの色み（B, G, R の対数 − 平均。仕上げた地面の中央値）
def asphalt(t):
    """アスファルトの度合い（車道、歩道の 2 枚。16 分の 1 の細かさ）。敷石は 0"""
    import kerbs as K
    m = mat_tile(t); X, Y = int((t[0] * TS + E0) // 250) * 250, int((t[1] * TS + N0) // 250) * 250; a = K.classes(X, Y)
    if a is None or m is None: return None
    j = int(round((t[0] * TS + E0 - X) / TS)); i = 1 - int(round((t[1] * TS + N0 - Y) / TS)); a = a[i * 500:(i + 1) * 500, j * 500:(j + 1) * 500]; k = np.dstack([a == 1, a == 2]) * ((m if m.ndim == 2 else m[..., 0]) == 0)[..., None]; return cv2.resize(k.astype(np.float32), (TOP // 16, TOP // 16), interpolation=cv2.INTER_AREA)

def degray(x, w):
    """日かげを明るく直した所に残る、かべの照り返しのだいだい色などをおさえる。1.5 m くらいのひろがりの色みが、この街のアスファルトから少しずれている分だけ縮める（大きくちがう色は、塗装や色つきの舗装なのでそのまま）。
    車道が赤みにずれているのは、ほとんどがれんがの壁の照り返し（この街に赤い車道はほぼない）なので、大きなずれでも直し、その分を、となりの歩道からも引く"""
    n = w.shape[0]; lo = cv2.resize(x, (n, n), interpolation=cv2.INTER_AREA); c = lo - lo.mean(-1, keepdims=True); bl = lambda a, s: cv2.GaussianBlur(a.astype(np.float32), (0, 0), s); r, q = w[..., 0], w[..., 1]; g = np.zeros_like(c)
    fade = lambda a, lim, wd: 1 - np.clip((a - lim) / wd, 0, 1)
    def off(c, m): b = bl(m, 1.5) + 1e-4; d = bl(c * m[..., None], 1.5) / b[..., None] - GRAY; return d, np.abs(d).max(-1), np.clip(b, 0, 1) * np.clip(m * 1.5, 0, 1)
    d, a, m = off(c, r); red = np.clip((d[..., 2] - .02) / .02, 0, 1) * np.clip((.012 - d[..., 0]) / .02, 0, 1) * np.clip((.012 - d[..., 1]) / .02, 0, 1); k = np.where(a > .015, (.015 + (a - .015) * .25) / np.maximum(a, 1e-4), 1.); f = fade(a, .085, .05); f = f + (fade(a, .17, .06) - f) * red; e = d * ((1 - k) * f)[..., None]; g += e * m[..., None]
    v = r * red * (1 - k) * f; cast = bl(d * v[..., None], 3.5) / (bl(r, 3.5) + .06)[..., None]; g += cast * (np.clip(q * 1.5, 0, 1) * (1 - m))[..., None]                 # 車道と同じ赤みの分
    d, a, m = off(c - cast, q); k = np.where(a > .015, (.015 + (a - .015) * .25) / np.maximum(a, 1e-4), 1.); g += d * (.8 * (1 - k) * fade(a, .085, .05) * m * (1 - np.clip(r * 1.5, 0, 1)))[..., None]
    return x - cv2.resize(cv2.GaussianBlur(g.astype(np.float32), (0, 0), .8), (x.shape[1], x.shape[0]), interpolation=cv2.INTER_LINEAR)

def grade(g, road=None, asph=None):
    """地面の絵の調子を整える（航空写真のうすいもやを取り、日なたの明るさにする）。車道のアスファルトは、撮影車の写真と比べて明るすぎる分（約 1 割）だけ暗くする。白い標示はそのまま"""
    x = np.log(g.astype(np.float32) + 6) + WB; x = x if asph is None else degray(x, asph); m = x.mean(-1, keepdims=True); x = m + (x - m) * 1.12; x = 4.60 + (x - 4.66) * 1.25
    if road is not None:
        y = m[..., 0]; s = 8; lo = cv2.resize(y, None, fx=1 / s, fy=1 / s, interpolation=cv2.INTER_AREA); f = cv2.resize(cv2.GaussianBlur(lo, (0, 0), 2.), (y.shape[1], y.shape[0]), interpolation=cv2.INTER_LINEAR); w = road * (1 - np.clip((y - f - .07) / .12, 0, 1)) * (1 - np.clip((np.abs(x[..., 2] - x[..., 0]) - .14) / .14, 0, 1)); x = x - .12 * w[..., None]
    return np.clip(np.exp(x) - 6, 0, 255)

def flat_top(a, f):
    """航空写真の影と日なたの差を縮める（屋根と地面を別々に）"""
    s = 4; lo = cv2.resize(a, None, fx=1 / s, fy=1 / s, interpolation=cv2.INTER_AREA); fl = cv2.resize(f.astype(np.float32), (lo.shape[1], lo.shape[0]), interpolation=cv2.INTER_AREA) > .5; L = np.log(lo.astype(np.float32) + 6); G = np.zeros_like(L)
    for m, c, k, tg in ((fl, .55, 21, math.log(118)), (~fl, .30, 31, math.log(128))):
        if m.sum() < 50: continue
        i = distance_transform_edt(~m, return_distances=False, return_indices=True); q = L[tuple(i)]; Y = q.mean(-1); MM = np.stack([T.big_median(q[..., j], k) for j in range(3)], -1); MM = np.stack([T.guided(Y, MM[..., j], 3, .01) for j in range(3)], -1); MY = MM.mean(-1); mr = np.median(MY[m]); ch = np.median((MM - MY[..., None])[m], 0); g = (tg - mr) * .8 - (1 - c) * (MY - mr); g = g[..., None] - .5 * ((MM - MY[..., None]) - ch); G[m] = g[m]
    G = cv2.resize(np.clip(G, -1.2, 1.6), (a.shape[1], a.shape[0]), interpolation=cv2.INTER_LINEAR); return np.clip(T.soft_clip((a.astype(np.float32) + 6) * np.exp(G) - 6), 0, 255).astype(np.uint8)

# ---------------------------------------------------------------- 書き出し
LEAF = {0: (68, 84, 73), 1: (68, 78, 74), 2: (59, 70, 69), 3: (56, 68, 68), 4: (60, 70, 69), 5: (66, 77, 75), 6: (62, 75, 71), 8: (66, 76, 73)}      # 種類ごとの、大きい木の葉の色（航空写真の中央値）
def leafy(c, k=1, w=9.):
    """葉の色（k = 種類、w = 樹冠の幅 m）。航空写真で小さい木の色を測るとき、まわりの石畳や砂の明るい色を拾ってしまった物は、ふつうの緑に寄せる"""
    c = np.array(c, float); s = lambda a, b, x: float(np.clip((x - a) / (b - a), 0, 1)); m = c.mean(); q = s(4.6, 2.4, w) * s(72, 90, m); c = c + (np.array(LEAF.get(k, LEAF[1]), float) - c) * q; p = s(94, 124, c.mean()) * (1 - s(12, 32, 2 * c[1] - c[0] - c[2])); return [int(round(v)) for v in c + (np.array([78, 88, 74]) - c) * p]

def trees(t):
    """タイルの木（trees.py の出力）。位置は cm"""
    X = int((t[0] * TS + E0) // 250 * 250); Y = int((t[1] * TS + N0) // 250 * 250); p = f'{OUT}/tree/{X}_{Y}.json'; x0, y0 = t[0] * TS + E0, t[1] * TS + N0
    if not os.path.exists(p): return []
    r = []; J = json.load(open(p)); q = f'{OUT}/prop/{X}_{Y}.json'; PJ = json.load(open(q)) if os.path.exists(q) else {}; V = PJ.get('tree')        # V: 写真での確かめ（votes.py）
    if V is None or len(V) != len(J): V = [1] * len(J)
    import trees as TR; EG = TR.evergreen([q[1] for q in J], [q[2] for q in J]) if J else []
    for q, e in zip(J, EG):
        if e and q[0] in (1, 2): q[0] = 8                                                    # つやのある濃い緑の常緑樹
    BO = {b[0]: b[1:] for b in PJ.get('bole', [])}                                            # 写真で測った幹（なければ、測った木の平均の太さ: 高さからの見積もりの 1.7 倍）
    p = f'{OUT}/tronc/{X}_{Y}.json'; TC = json.load(open(p)) if os.path.exists(p) else {'t': {}, 'low': {}}; at = [(q[1], q[2]) for q in J]                    # 写真で測った幹の本当の位置と、低い所の葉（troncs.py）
    for i, q in enumerate(J):
        if q[0] == 7: continue
        d = q[5] * (1.05 if q[0] == 0 else 1.7 if q[0] in (1, 2, 3, 8) else 1.4); b = BO.get(i); w = TC['t'].get(str(i))
        if w:
            z = float(ground_at(np.array([w[0]]), np.array([w[1]]))[0])
            if abs(z - q[3]) < 1.2: q[1], q[2], q[3] = w[0], w[1], z                            # 地面の高さが分からない所・段のちがう所へは動かさない（nan もここで落ちる）
            b = [0, 0, w[2]] if w[2] else b
        if b: q[1] += b[0]; q[2] += b[1]; d = min(max(.85 * b[2], .5 * d), (1.1 if q[4] < 9 and q[0] else 1.7) * d)      # 写真の幹は、領域分けのにじみで 1〜3 割太く出る。低い木は葉までふくんでしまうので、見積もりより太くしない（大きい写真 36 枚で確かめた）
        q[5] = round(min(d, 150))
    for n, ((k, x, y, z, h, d, vs, lo, D, ids, c), v) in enumerate(zip(J, V)):
        if v == 0 or not (x0 <= at[n][0] < x0 + TS and y0 <= at[n][1] < y0 + TS) or CAP.inside(x - E0, y - N0): continue
        if v != 1:                                                                            # 下の方の葉（実は人や車だった点）を落とす
            import votes, trees as TR; i = votes.unvox([k, x, y, z, h, d, vs, lo, D, ids])[0]; m = max(0, math.ceil((z + v) / (vs / 100) - lo[2] - .5)) * D[0] * D[1]; i = i[i >= m]
            if len(i) < 8: continue
            ids = TR.vint(np.diff(i, prepend=0))
        if str(n) in TC['low']: ids, lo, D = lower(ids, lo, D, TC['low'][str(n)])
        r.append([k, round((x - x0) * 100), round((y - y0) * 100), round((z - H0) * 100), round(h * 10), d, vs, [round(lo[0] * vs - x0 * 100), round(lo[1] * vs - y0 * 100), round(lo[2] * vs - H0 * 100)], D, ids, leafy(c, k, max(D[0], D[1]) * vs / 100)])
    return r + CAP.trees(x0, y0, TS) + [shrub(q, x0, y0) for q in PJ.get('shrub', []) if x0 <= q[0] < x0 + TS and y0 <= q[1] < y0 + TS] + planted(X, Y, x0, y0, PJ.get('shrub', []))

def lower(ids, lo, D, s):
    """葉の升目に、写真で見つけた低い所の葉を足す"""
    import votes, trees as TR, troncs; i = votes.unvox([0, 0, 0, 0, 0, 0, 100, lo, D, ids])[0]; a = np.stack([i % (D[0] * D[1]) % D[0], i % (D[0] * D[1]) // D[0], i // (D[0] * D[1])], -1) + np.array(lo); a = np.unique(np.concatenate([a, troncs.unb64(s)]), axis=0); lo = a.min(0); a = a - lo; D = a.max(0) + 1; i = np.sort((a[:, 2] * D[1] + a[:, 1]) * D[0] + a[:, 0]); return TR.vint(np.diff(i, prepend=0)), [int(v) for v in lo], [int(v) for v in D]

def planted(X, Y, x0, y0, sh):
    """測量のあとに植えられた花壇と若い木（beds.py）。写真で見つけた植木箱と重なる所は抜く"""
    f = f'{OUT}/bed/{X}_{Y}.json'; r = []; import votes, trees as TR
    import leafbox as LB
    for q in (json.load(open(f)) if os.path.exists(f) else []) + LB.load(X, Y)['tr']:                  # 後ろは、点群で建物に分類されていた生け垣や木
        k, x, y, z, h, d, vs, lo, D, ids, c = q
        if not (x0 <= x < x0 + TS and y0 <= y < y0 + TS) or CAP.inside(x - E0, y - N0): continue
        near = [b for b in sh if math.hypot(b[0] - x, b[1] - y) < 14]
        if near and k == 7:
            i, P = votes.unvox(q); i = i[~np.any([np.hypot(P[:, 0] - b[0], P[:, 1] - b[1]) < max(b[3], b[4]) / 2 + .3 for b in near], 0)]
            if len(i) < 4: continue
            ids = TR.vint(np.diff(i, prepend=0))
        r.append([k, round((x - x0) * 100), round((y - y0) * 100), round((z - H0) * 100), round(h * 10), d, vs, [round(lo[0] * vs - x0 * 100), round(lo[1] * vs - y0 * 100), round(lo[2] * vs - H0 * 100)], D, ids, c])
    return r

def shrub(q, x0, y0):
    """植木箱や鉢の植えこみ [x, y, 下の z, 長さ, 幅, 高さ, 向き] → 小さな「木」（種類 7、升目 14〜24 cm）"""
    import trees as TR
    x, y, z, l, w, h, d = q; vs = 14 if max(l, w, h) < .7 else 18 if max(l, w, h) < 1.4 else 24; e = vs / 100; R = math.hypot(l, w) / 2 + e; n = int(math.ceil(2 * R / e)); m = max(1, int(round(h / e))); a = math.radians(d); g = np.random.default_rng(int(x * 7 + y * 13) % 2 ** 31); I = []
    for k in range(m):
        for j in range(n):
            for i in range(n):
                u, v = (i + .5) * e - R, (j + .5) * e - R; s, t = u * math.cos(a) + v * math.sin(a), -u * math.sin(a) + v * math.cos(a); f = (abs(s) / (l / 2)) ** 3 + (abs(t) / (w / 2)) ** 3 + ((k + .5) / m) ** 3 * .8
                if f < 1.15 and g.random() < .93: I.append((k * n + j) * n + i)
    I = I or [(0 * n + n // 2) * n + n // 2]; c = [int(v) for v in np.array([92, 112, 58]) + g.integers(-14, 15, 3)]; return [7, round((x - x0) * 100), round((y - y0) * 100), round((z - H0) * 100), round(h * 10), 2, vs, [round((x - x0 - R) * 100), round((y - y0 - R) * 100), round((z - H0) * 100)], [n, n, m], TR.vint(np.diff(np.array(I), prepend=0)), c]

# 歩道に置く物: 種類 → 車道からの最小の距離（m）。地図の点は車道の上にずれていることがある
CURB = dict(bus_stop=1.25, bus_stm=1.25, abri=1.25, arret=.45, bench=.5, waste_basket=.4, bicycle_parking=.9, bicycle_rental=1.0, poster_box=.4, street_cabinet=.5, recycling=1.0, post_box=.4, drinking_water=.5, telephone=.5, vending_machine=.5)
_curb = {}
def curb(X, Y, L):
    """車道の上にある物を、いちばん近い歩道へ動かす。バス停は車道の方を向ける"""
    if (X, Y) not in _curb:
        import kerbs as K; c = K.classes(X, Y); _curb.clear(); _curb[(X, Y)] = None
        if c is not None: r = 250 / c.shape[0]; d = cv2.distanceTransform((c != 1).astype(np.uint8), cv2.DIST_L2, 5) * r; _curb[(X, Y)] = (c, d, r)
    q = _curb[(X, Y)]
    if q is None: return L
    c, D, r = q; n = c.shape[0]; o = []
    for k, x, y, z, a, *s in L:
        m = CURB.get(k)
        if m and len(s) < 3 and X <= x < X + 250 and Y <= y < Y + 250:                       # 大きさつきの物は、写真で位置を確かめてある
            i, j = min(n - 1, int((Y + 250 - y) / r)), min(n - 1, int((x - X) / r)); w = int(7 / r); y0, x0 = max(0, i - w), max(0, j - w); S = D[y0:i + w + 1, x0:j + w + 1]; K = c[y0:i + w + 1, x0:j + w + 1]
            if D[i, j] < m:
                ok = (S >= m) & (K == 2) if ((S >= m) & (K == 2)).any() else S >= m; v, u = np.nonzero(ok)
                if len(v): e = np.hypot(v + y0 - i, u + x0 - j); b = e.argmin(); i, j = v[b] + y0, u[b] + x0; x, y = X + (j + .5) * r, Y + 250 - (i + .5) * r
            if k in ('bus_stop', 'bus_stm', 'abri', 'poster_box') and D[i, j] < 9:
                v, u = np.nonzero(K == 1)
                if len(v): e = np.hypot(v + y0 - i, u + x0 - j); b = e < e.min() + 1.2 / r; a = round(float(np.degrees(np.arctan2(np.mean(u[b] + x0 - j), np.mean(i - v[b] - y0))))) % 360
        o.append([k, x, y, z, a, *s])
    return o

def lines(W, t):
    """架線: [太さ mm, x, y, z（cm、z は原点から）, …]。まん中がこのタイルにある区間だけ"""
    o = []; x0, y0 = t[0] * TS, t[1] * TS; c = lambda q: [round((q[0] - x0) * 100), round((q[1] - y0) * 100), round(q[2] * 100)]
    for r, *P in W:
        k = [x0 <= (a[0] + b[0]) / 2 < x0 + TS and y0 <= (a[1] + b[1]) / 2 < y0 + TS for a, b in zip(P, P[1:])]; i = 0
        while i < len(k):
            if not k[i]: i += 1; continue
            j = i
            while j < len(k) and k[j]: j += 1
            o.append([r, *(v for q in P[i:j + 1] for v in c(q))]); i = j
    return o

def props(t):
    """タイルの小物（props.py の出力）。位置は cm、角度は度"""
    X = int((t[0] * TS + E0) // 250 * 250); Y = int((t[1] * TS + N0) // 250 * 250); p = f'{OUT}/prop/{X}_{Y}.json'; x0, y0 = t[0] * TS + E0, t[1] * TS + N0
    if not os.path.exists(p): return None
    J = MTO.apply(X, Y, SP.apply(X, Y, AP.apply(X, Y, OB.apply(X, Y, RV.apply(X, Y, PT.apply(X, Y, MT.apply(X, Y, DK.apply(X, Y, BL.apply(X, Y, json.load(open(p))))))))))); sh = [q for q in J['item'] if q[0] in ('abri', 'bus_stop', 'bus_stm')]; J['para'] = [p for p in J.get('para', []) if not isinstance(p, list) or all(math.hypot(p[0] - q[1], p[1] - q[2]) > 1.5 for q in sh)]      # 点群で「日よけ」に見えた物が、バス停の屋根そのもの
    J['item'] = curb(X, Y, J['item']); inn = lambda x, y: x0 <= x < x0 + TS and y0 <= y < y0 + TS; c = lambda x, y, z: [round((x - x0) * 100), round((y - y0) * 100), round((z - H0) * 100)]; r = lambda v, k=100: round(v * k)
    return dict(c=[c(*q[:3]) + [round(q[3]), r(q[4]), r(q[5]), r(q[6]), *q[7]] + ([round(q[10] * 1000)] if len(q) > 10 and q[10] else []) for q in J['car'] if inn(*q[:2]) and not q[8]], l=[c(*q[:3]) + [r(q[3]), r(q[4]), r(q[5]), q[6], round(q[7])] + ([q[8]] if len(q) > 8 else []) for q in J['lamp'] if inn(*q[:2])], m=[c(*q[:3]) + [r(q[3]), q[4]] for q in J.get('mast', []) if inn(*q[:2])], b=[c(*q[:3]) + [r(q[3])] + ([r(q[4]), *q[5:6]] if len(q) > 4 else []) for q in J['post'] if inn(*q[:2])], x=[c(*q[:3]) + [round(q[3]), r(q[4]), r(q[5])] for q in J.get('barr', []) if inn(*q[:2])], p=[c(*q[:3]) + [round(q[3]), r(q[4]), r(q[5]), r(q[6]), *q[7]] + ([r(q[8])] if len(q) > 8 else []) for q in J['para'] if inn(*q[:2])], i=[[q[0]] + c(*q[1:4]) + [q[4]] + [r(v) for v in q[5:]] for q in J['item'] if inn(*q[1:3])], w=lines(J.get('wire', []), t), **(dict(np=[c(*q[:3]) + [r(q[3]), q[4], q[5], r(q[6]), *q[7:]] for q in J['np'] if inn(*q[:2])], io=[c(*q) for q in J['iso'] if inn(*q[:2])]) if 'np' in J else {}))

def civil(t, gen):
    """橋・護岸の床（d）、水面（wa）。橋の側面は写真のない壁（gen）に足す"""
    O = np.array([t[0] * TS, t[1] * TS]); bx = (O[0], O[1], O[0] + TS, O[1] + TS); d = Geo(); w = Geo()
    for V, I in CV.decks(bx): d.add(np.c_[C100(V[:, :2] - O), C100(V[:, 2:])], I)
    for V, I in CV.water(bx): w.add(np.c_[C100(V[:, :2] - O), C100(V[:, 2:])], I)
    sd, gd = CV.sides(bx); gd = [[int(round(v * 100)) for v in (a - O[0], b - O[1], c - O[0], e - O[1], z)] for a, b, c, e, z in gd]
    for V, s, h, k in sd:
        uv = np.array([[s[0], h[0]], [s[1], h[0]], [s[1], h[1]], [s[0], h[1]]]) if s else np.c_[V[:, 0], V[:, 1]] - np.r_[O]; gen.add(np.c_[C100(V[:, :2] - O), C100(V[:, 2:]), C100(uv), np.broadcast_to(k, len(V))], [[0, 1, 2], [0, 2, 3]] if s else [[0, 1, 2]])
    return d.out(dict(p=3)), w.out(dict(p=3)), gd

def stack(S, p=16):
    """絵を縦に積む。WebP は、となり合う絵の色が境目の数画素ににじむので、間に端の行を引きのばした 2p 行をはさむ。戻り値: 絵、それぞれの上はし"""
    L, Y, y = [], [], 0
    for i, s in enumerate(S):
        if i: L += [np.repeat(S[i - 1][-1:], p, 0), np.repeat(s[:1], p, 0)]; y += 2 * p
        Y.append(y); L.append(s); y += s.shape[0]
    return np.vstack(L), Y

def write_cell(a):
    """1 升（250 m）を書き出す。書式は fmt.py"""
    X, Y, out, q = a; t0 = time.time(); os.makedirs(out, exist_ok=True); PVC.ensure(X, Y); GR.ensure(X, Y); tl, B, W, C = cell_walls(X, Y); st = []; I0, J0 = int((X - E0) // TS), int((Y - N0) // TS); TT = {}; low = []; enc = lambda im, ext, *o: cv2.imencode(ext, im, list(o))[1].tobytes()
    for i in (I0, I0 + 1):
        for j in (J0, J0 + 1):
            t = (i, j); d = tl.get(t) or dict(sheets=[], w=[], g=Geo()); x0, y0 = i * TS + E0, j * TS + N0; ft = foot_mask(x0 - 8, y0 - 8, x0 + TS + 8, y0 + TS + 8, .5, [b for b in B if b['rec']['key'][2] != 'f' and not b.get('hit')]); ter, z, un, we, kb, mk = terrain(t, ft); un = cv2.erode(un.astype(np.uint8), np.ones((3, 3), np.uint8)) > 0; dk, wa, gd = civil(t, d['g']); GR.draw(d['g'], t, TS, railk, code555); J = dict(d=dk, wa=wa, gd=gd, v=2, o=[i * TS, j * TS], sh=len(d['sheets']), w=d['w'], g=d['g'].out(dict(p=3, u=2, k=1)), r=roofs(t, [b for b in B if not b.get('hit')], W), e=eaves(t, B, W), t=ter, tr=trees(t), pr=props(t), c=[FM.enc(c) for c in outlines(t, [b for b in B if not b.get('hit')])]); sv, rh = aux_map(x0, y0, x0 + TS, y0 + TS); J['h'] = dict(n=126, d=M.delta(C100(z).reshape(-1, 1)))
            J['kb'] = [FM.enc(M.delta(k)) for k in kb]; J.update(dict(mk=mk) if mk else {}); J.update(dict(L=d['wl']) if any(d.get('wl') or ()) else {}); J = FM.shorten(J); mt = mat_tile(t)
            if mt is not None: J['M'] = base64.b64encode(enc(mt, '.png', cv2.IMWRITE_PNG_COMPRESSION, 9)).decode()
            J['A'] = base64.b64encode(enc(np.dstack([np.clip(rh * 5, 0, 255), ((un * 128 + we * 64)[:125, :125][::-1]).astype(np.float32) + surf(t) * 8., np.clip(sv * 255, 0, 255)]).astype(np.uint8), '.png', cv2.IMWRITE_PNG_COMPRESSION, 9)).decode()
            S = d['sheets'] + [top_tex(t, B)]; J['f'] = []; row = 528 * len(low) + 8; sz = 0; low.append(np.hstack([cv2.copyMakeBorder(cv2.resize(s, (512, 512), interpolation=cv2.INTER_AREA), 8, 8, 8, 8, cv2.BORDER_REPLICATE) for s in S])); J['l'] = [512, *[[528 * k + 8, row] for k in range(len(S))]]
            for b in range(0, len(S), 3): n = f't{i}_{j}' + 'abcdefgh'[b // 3].replace('a', ''); f = f'{out}/{n}.webp'; pic, Y_ = stack(S[b:b + 3]); cv2.imwrite(f, pic, [cv2.IMWRITE_WEBP_QUALITY, q]); sz += os.path.getsize(f); J['f'].append([n, [[b + k, S[b + k].shape[0], 0, y_] for k, y_ in enumerate(Y_)]])
            for k in 'bcdefgh':                                                                 # 前に作った、いまは使わない絵を消す
                f = f'{out}/t{i}_{j}{k}.webp'
                if os.path.exists(f) and f't{i}_{j}{k}' not in [v[0] for v in J['f']]: os.remove(f)
            TT[f'{i}_{j}'] = J; st.append((t, len(S), sz // 1000))
    w = max(l.shape[1] for l in low); n = f'{out}/{FM.cid(I0, J0)}'; cv2.imwrite(n + '.webp', np.vstack([cv2.copyMakeBorder(l, 0, 0, 0, w - l.shape[1], cv2.BORDER_REPLICATE) for l in low]), [cv2.IMWRITE_WEBP_QUALITY, q]); s = json.dumps(dict(v=2, t=TT), separators=(',', ':')); open(n + '.tmp', 'w').write(s); os.replace(n + '.tmp', n + '.json'); import gzip; print(X, Y, round(time.time() - t0, 1), 's', st, 'json', len(s) // 1000, 'gz', len(gzip.compress(s.encode(), 6)) // 1000, 'low', os.path.getsize(n + '.webp') // 1000, flush=True); return st

if __name__ == '__main__':
    from multiprocessing import Pool
    L = [(*map(int, a.split(',')), sys.argv[2], 60) for a in sys.argv[3:]]
    with Pool(min(int(sys.argv[1]), len(L))) as p:
        try: p.map(write_cell, L, chunksize=1)
        except Stale as e: print(e); p.terminate(); os._exit(7)
