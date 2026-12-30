"""写真から細い柱（街灯・標識・信号）を見つける。写真ごとの「柱・信号・標識」の領域を地図に重ね、いくつもの向きから見て重なる所を柱とする。
使い方: python3 poles.py <並列> <X,Y> …   出力 $OUT/pole/X_Y.json : [{x, y, z, s 点数, n 写真の数, h 高さ, lim 高さが見切れたか, lid 点群での高さ, sign, light 標識・信号の写る割合, rgb 柱の色}]（x, y, z は原点から）"""
import sys, os
for k in ('OMP_NUM_THREADS', 'OPENBLAS_NUM_THREADS'): os.environ.setdefault(k, '1')
import json, time, numpy as np, cv2, shapely
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import *
import facades as F, panolib as PL, trees as TR, votes
from scipy.spatial import cKDTree
cv2.setNumThreads(1)
ST, MG, RM = .15, 3., 13.; HH = np.arange(.9, 3.4, .3); PC = np.zeros(256, bool); PC[[5, 6, 7]] = True

def look(V, j, P):
    """原点からの点 P (…, 3) が写真 j のどの領域に写るか"""
    u = (P - V.C[j]) @ V.R[j]; l = np.linalg.norm(u, axis=-1); a = V.seg(j)
    return a[np.clip(((.5 - np.arcsin(np.clip(u[..., 2] / l, -1, 1)) / np.pi) * PL.SEG_W / 2).astype(int), 0, PL.SEG_W // 2 - 1), ((np.arctan2(u[..., 0], u[..., 1]) / (2 * np.pi) + .5) * PL.SEG_W).astype(int) % PL.SEG_W]

def find(X, Y, B, V, g):
    n = int((250 + 2 * MG) / ST) + 1; x0, y0 = X - E0 - MG, Y - N0 - MG; gx, gy = x0 + ST * np.arange(n), y0 + ST * np.arange(n); A = np.zeros((4, n, n), np.float32); s = np.zeros((g.shape[0], g.shape[1]), np.float32) + g
    Z = cv2.remap(s, np.broadcast_to(((gx - x0) / .5 - .5).astype(np.float32), (n, n)).copy(), np.broadcast_to(((y0 + 256 - gy) / .5 - .5).astype(np.float32)[:, None], (n, n)).copy(), cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE) - H0
    for j in range(len(V.C)):
        c = V.C[j]; a, b = np.searchsorted(gx, (c[0] - RM, c[0] + RM)); e, d = np.searchsorted(gy, (c[1] - RM, c[1] + RM))
        if b - a < 4 or d - e < 4: continue
        dx, dy = np.meshgrid(gx[a:b], gy[e:d]); D = np.hypot(dx - c[0], dy - c[1]); k = (D > 1.5) & (D < RM); P = np.stack([np.repeat(dx[k][:, None], len(HH), 1), np.repeat(dy[k][:, None], len(HH), 1), Z[e:d, a:b][k][:, None] + HH], -1); L = look(V, j, P); w = (L < 11).sum(1); f = PC[L].sum(1) / np.maximum(w, 1); q = (w >= 5) * np.clip(1.7 - D[k] / 8.5, .06, 1); t = 2 * np.arctan2(dx[k] - c[0], dy[k] - c[1])
        for i, v in enumerate((q * f, q, q * f * np.cos(t), q * f * np.sin(t))): A[i, e:d, a:b][k] += v.astype(np.float32)
    f, w, ca, sa = [cv2.GaussianBlur(a, (0, 0), .9) for a in A]; S = f / (w + .3); S[(f < .45) | (np.hypot(ca, sa) > .985 * f)] = 0
    r = np.zeros((n, n), np.uint8)                                                             # 建物の中と、壁ぎわ（雨どい）は除く
    for i in B['tree'].query(shapely.box(X - 4, Y - 4, X + 254, Y + 254)) if isinstance(B, dict) and 'tree' in B else []: pass
    M = cv2.dilate(S, np.ones((9, 9), np.uint8)); yy, xx = np.nonzero((S >= M) & (S > .2)); return [(float(S[y, x]), float(gx[x]), float(gy[y]), float(Z[y, x])) for y, x in zip(yy, xx)]

def attr(V, x, y, z, kmax=8):
    i = np.array(V.t.query_ball_point((x, y), 21.), int); d = np.hypot(*(V.C[i, :2] - (x, y)).T); o = np.argsort(d); i, d = i[o], d[o]; q = d > 2.; i, d = i[q][:24], d[q][:24]
    if not len(i): return None
    v = ~V.scene.blocked(V.C[i], np.repeat(np.float64([[x, y, z + 2.8]]), len(i), 0), eps=.8); i, d = i[v][:kmax], d[v][:kmax]; hh = np.arange(0, 12.6, .1); top, lim, sg, tl, vw = [], [], [], [], []
    for j, e in zip(i, d):
        t = np.array([x, y]) - V.C[j, :2]; t /= max(np.hypot(*t), 1e-6); n = np.array([t[1], -t[0]]); w = np.arange(-.4, .41, .1); P = np.stack([x + n[0] * w[:, None] + 0 * hh, y + n[1] * w[:, None] + 0 * hh, z + hh + 0 * w[:, None]], -1); L = look(V, j, P); c = PC[L[2:7]].any(0); un = (L[4] > 18) | (L[4] == 255)
        if c[8:34].mean() < .3: continue
        k = 8; last = 8
        while k < len(hh) and not un[k] and k - last < 7: last = k if c[k] else last; k += 1
        top.append(hh[last] if k < len(hh) else -hh[last]); lim.append(bool(k >= len(hh) or un[k])); b = (hh > 1.5) & (hh < 5); sg.append(float((L[:, b] == 7).any(0).sum() * .1)); tl.append(float((L[:, b] == 6).any(0).sum() * .1)); vw.append((float(c[8:34].mean()) / max(e, 3.) if e > 2.6 else 0, int(j)))
    if not top: return None
    top, lim = np.array(top), np.array(lim); T, Q = top[~lim], np.sort(top[lim & (top > 0)])[::-1]     # T: 上の端まで見えた写真 / Q: 途中で切れた写真（柱は、少なくともその高さまである）。測れる上限まで続いた物（負の数）は、うしろの木や柱とつながった読み違いが多い
    if len(T): V_ = T[T > 1.5]; h = float(np.percentile(V_ if len(V_) else T, 70)); n_ = int((V_ > h - .8).sum()); h = max(h, float(Q[0 if n_ < 2 else 1]) - .3) if len(Q) > (0 if n_ < 2 else 1) else h      # 端まで見えた写真が 2 枚以上そろう時は、切れた写真も 2 枚そろわないと高くしない
    else: h = float(Q[0]) if len(Q) else float(np.abs(top).min()) if (np.abs(top) < 12.4).any() else 9.
    return dict(h=round(h, 2), lim=int(not len(T)), n=len(top), sign=round(float(np.median(sg)), 2), light=round(float(np.median(tl)), 2), vw=sorted(vw)[::-1][:6])

def samp(I, V, j, P):
    u = (P - V.C[j]) @ V.R[j]; l = np.linalg.norm(u, axis=-1); H, W = I.shape[:2]
    return cv2.remap(I, ((np.arctan2(u[..., 0], u[..., 1]) / (2 * np.pi) + .5) * W - .5).astype(np.float32), ((.5 - np.arcsin(np.clip(u[..., 2] / l, -1, 1)) / np.pi) * H - .5).astype(np.float32), cv2.INTER_LINEAR, borderMode=cv2.BORDER_WRAP)

def strip(V, j, x, y, z, w, h):
    t = np.array([x, y]) - V.C[j, :2]; t /= max(np.hypot(*t), 1e-6); return np.stack([x + t[1] * w[None] + 0 * h[:, None], y - t[0] * w[None] + 0 * h[:, None], z + h[:, None] + 0 * w[None]], -1)

RH = np.arange(1.0, 13.6, .06)
def ridge(I, V, j, x, y, z):
    """足元から上へのびる、まわりより暗い（明るい）まっすぐな細い縦すじの強さ（高さごと）。いちばん長く続く直線を選ぶ"""
    h, w = RH, np.arange(-.75, .751, .025); L = np.log(samp(I, V, j, strip(V, j, x, y, z, w, h)).astype(np.float32).mean(-1) + 12); e = np.hypot(*(V.C[j, :2] - (x, y))); L = cv2.blur(L, (3, 5)); k = max(5, int(round((.11 + .014 * e) / .025))); P = np.pad(L, ((0, 0), (k, k)), mode='edge'); a, b = P[:, :-2 * k], P[:, 2 * k:]
    best = None; m = len(w); c0 = m // 2
    for sg in (1, -1):                                                                         # 暗い柱、明るい柱
        r = np.clip((np.minimum(a, b) - L if sg > 0 else L - np.maximum(a, b)) / .16, -.5, 1.2) - .32
        for sl in np.arange(-.036, .037, .012):
            idx = np.round((sl * (h - 2)) / .025).astype(int)[:, None] + np.arange(c0 - 13, c0 + 14)[None]; q = np.where((idx >= 0) & (idx < m), np.take_along_axis(r, np.clip(idx, 0, m - 1), 1), -.8); S = np.cumsum(q, 0); i, c = np.unravel_index(S.argmax(), S.shape)
            if best is None or S[i, c] > best[0]: best = (float(S[i, c]), q[:, c])
    return best[1]

def top_of(Q):
    """写真ごとの縦すじの上の端のうち、2 番目に高いもの（1 枚だけの見まちがいを避け、葉に隠れた写真にも引きずられない）"""
    T = []
    for q in Q: S = np.cumsum(q); i = int(S.argmax()); T.append(float(RH[i]) if S[i] > 4 else 0.)
    return sorted(T)[-2] if len(T) > 1 else 0.

def cell(X, Y):
    import facades_run as FR
    B = FR.charts_of(X, Y)[0]; V = votes.Votes(X, Y, B, n=400)
    if not V.on: return []
    w = (X - 3, Y - 3, X + 253, Y + 253); g = F.fill_nan(ras_window('top', *w)); C = find(X, Y, B, V, g); out = []; U = shapely.union_all([shapely.make_valid(shapely.Polygon(p)) for p in foot(X, Y)]) if C else None
    if C: xy = np.float64([c[1:3] for c in C]) + (E0, N0); shapely.prepare(U); d = shapely.distance(U, shapely.points(xy))
    for i, (s, x, y, z) in enumerate(C):
        if d[i] < .28: continue
        r = V.poles(x, y, z, r=.7, step=.05, rmax=16.)
        if not r or r[0][0] < .34: continue
        out.append([r[0][0], r[0][1], r[0][2], z])
    out.sort(reverse=True); K = []
    for q in out:
        if all(np.hypot(q[1] - k[1], q[2] - k[2]) > .5 for k in K): K.append(q)
    T = TR.points(X, Y, 3); h = T[:, 2] - g[np.clip(((Y + 253 - T[:, 1]) / .5).astype(int), 0, g.shape[0] - 1), np.clip(((T[:, 0] - X + 3) / .5).astype(int), 0, g.shape[1] - 1)]; k = (T[:, 3] == 1) & (h > 1.) & (h < 14); T, h = T[k], h[k]; t = cKDTree(T[:, :2]) if len(T) else None; R = []; by = {}
    for s, x, y, z in K:
        if not (X <= x + E0 < X + 250 and Y <= y + N0 < Y + 250): continue
        a = attr(V, x, y, z)
        if a is None or a['n'] < 2 or a['h'] < 1.7: continue
        j = t.query_ball_point((x + E0, y + N0), .5) if t else []; lh = np.sort(h[j]) if len(j) else np.zeros(0); a.update(x=round(x, 2), y=round(y, 2), z=round(z, 2), s=round(s, 2), lid=round(float(lh[-2]), 2) if len(lh) > 2 else 0); R.append(a)
        for w_, j in a.pop('vw'): by.setdefault(j, []).append((w_, a))
    ghosts(V, R, [[j for j, L in by.items() if any(a is q for _, q in L)] for a in R])
    hh = np.arange(.9, 2.6, .1); th = []                                                        # 柱の色、高さ、頭の形
    for j, L in by.items():
        I = cv2.imread(PL.get_pano(V.M['M'][V.M['idx'][V.id[j]]], 'sd'))
        if I is None: continue
        for w_, a in L:
            t_ = np.array([a['x'], a['y']]) - V.C[j, :2]; e = np.hypot(*t_); t_ /= e; n = np.array([t_[1], -t_[0]]); wd = np.arange(-.12, .13, .02); P = np.stack([a['x'] + n[0] * wd[:, None] + 0 * hh, a['y'] + n[1] * wd[:, None] + 0 * hh, a['z'] + hh + 0 * wd[:, None]], -1); L_ = look(V, j, P) == 5; u = (P - V.C[j]) @ V.R[j]; l = np.linalg.norm(u, axis=-1); H_, W_ = I.shape[:2]; c = I[np.clip(((.5 - np.arcsin(u[..., 2] / l) / np.pi) * H_).astype(int), 0, H_ - 1), ((np.arctan2(u[..., 0], u[..., 1]) / (2 * np.pi) + .5) * W_).astype(int) % W_]
            if 3. < e < 17: a.setdefault('rh', []).append((ridge(I, V, j, a['x'], a['y'], a['z']), e, j))
            if L_[5:8].sum() > 8: a.setdefault('c', []).append((w_, *[round(float(v)) for v in np.median(c[4:9][L_[4:9]], 0)[::-1]]))
    import props as PR
    top = {}; K_ = cKDTree(PR.lamps())
    for a in R:
        c = a.pop('c', []); a['rgb'] = [list(q[1:]) for q in c]; r = a.pop('rh', []); a['rh'] = round(top_of([q[0] for q in r]), 2); a['rn'] = len(r)
        H = a['H'] = round(max(a['h'], a['rh'], a['lid'] if a['h'] - 1 < a['lid'] < 11 else 0), 2)
        q = [q for q in r if (a['z'] + H - V.C[q[2], 2]) / q[1] < 2.2]
        if q and a['light'] < .3 and min(K_.query((a['x'] + E0, a['y'] + N0))[0], 9) < 4.6: b = min(q, key=lambda q: abs(q[1] - 7.5) + (3 if str(V.kind[q[2]]) != 'X' else 0)); top.setdefault(b[2], []).append((a, b))
    o = []
    for j, L in top.items():                                                                 # 街灯の上の部分（高さ 2.4〜11 m、幅 ±2 m）の絵
        I = cv2.imread(PL.get_pano(V.M['M'][V.M['idx'][V.id[j]]], 'sd')); w = np.linspace(-2, 2, 104); hv = np.linspace(11, 2.4, 224)
        for a, b in L: a['pic'] = len(o); o.append(np.clip(samp(I, V, j, strip(V, j, a['x'], a['y'], a['z'], w, hv)).astype(np.float32) * 1.25 + 6, 0, 255).astype(np.uint8))
    if o: o += [np.zeros_like(o[0])] * ((-len(o)) % 10); cv2.imwrite(f'{OUT}/pole/{X}_{Y}.jpg', np.vstack([np.hstack(o[i:i + 10]) for i in range(0, len(o), 10)]), [1, 90])
    return R

def ghosts(V, R, vw=None):
    """2〜3 枚の写真の「別々の柱を見る線」がたまたま交わっただけの所に印 gh をつける: 写っている写真のすべてで、同じ向きにもっと確かな柱があるもの。vw: 柱ごとの写真の番号（なければ調べ直す）"""
    if vw is None: vw = [[j for _, j in (attr(V, a['x'], a['y'], a['z']) or dict(vw=[]))['vw']] for a in R]
    P = np.float64([(a['x'], a['y']) for a in R]).reshape(-1, 2); o = sorted(range(len(R)), key=lambda i: (-min(R[i]['n'], 6), -R[i]['s'])); ok = np.zeros(len(R), bool)
    for i in o:
        a = R[i]; a.pop('gh', None); ex = []
        for j in vw[i] if a['n'] <= 3 else []:
            c = V.C[j, :2]; t = P[i] - c; e = max(float(np.hypot(*t)), 1e-6); t /= e; q = P - c; l = np.hypot(*q.T); u, v = q @ t, q @ np.array([-t[1], t[0]]); w = np.where(ok & (u > .8) & (np.hypot(*(P - P[i]).T) > .45), np.abs(v) * e / np.maximum(u, 1e-6), 9.); ex.append(bool((w < .17 + .012 * e).any()))
        if ex and all(ex): a['gh'] = 1
        else: ok[i] = True
    return R

def foot(X, Y):
    import buildings as BL
    f = BL._fp(); return [np.asarray(f['p'][i].exterior.coords) for i in f['tree'].query(shapely.box(X - 6, Y - 6, X + 256, Y + 256)) if f['p'][i].geom_type == 'Polygon']

# ---------------------------------------------------------------- 小物（props.py）で使う
def load(X, Y):
    """確かな柱だけ: 多くの写真で重なるものを残し、そのすぐ横にできた弱い影は捨てる"""
    f = f'{OUT}/pole/{X}_{Y}.json'; K = []
    for q in sorted(json.load(open(f)) if os.path.exists(f) else [], key=lambda q: -q['s'] - .04 * min(q['n'], 5)):
        if q.get('gh'): continue
        if q['s'] < (.46 if q['sign'] >= .4 or q['light'] >= .5 or q['n'] >= 4 else .52): continue
        if any(np.hypot(q['x'] - k['x'], q['y'] - k['y']) < (2.2 if q['s'] < .6 else 1.1) for k in K): continue
        K.append(q)
    return K

def role(q): return 'light' if q['light'] >= .35 else 'sign' if q['sign'] >= .3 and q['H'] < 4.8 else 'pole'

def tone(q):
    """柱の色: 0 黒・濃い灰 1 灰 2 明るい灰 3 白 4 茶 5 緑"""
    if not q['rgb']: return 1
    c = np.float64(q['rgb']); l = c.mean(1); c = c[np.argsort(l)[(len(l) - 1) // 2]]; m = c.mean()
    if m > 40 and c[0] - c[2] > .34 * m and c[0] > c[1] * 1.12: return 4
    if m > 30 and c[1] > c[0] * 1.10 and c[1] > c[2] * 1.02: return 5
    return 0 if m < 74 else 1 if m < 118 else 2 if m < 196 else 3

def match(K, Q):
    """街灯データの点 K (n, 2) と、写真で見つけた柱 Q（原点から）の対応 → 点ごとの柱の番号（なければ -1）"""
    r = np.full(len(K), -1)
    for i, (x, y) in enumerate(K):
        b = None
        for k, q in enumerate(Q):
            d = np.hypot(q['x'] - x, q['y'] - y)
            if d > 4.8 or q['H'] < 3.3 or role(q) != 'pole' and q['H'] < 5.6: continue
            v = d - .45 * min(q['H'] - 3.3, 4) - (1. if role(q) == 'pole' else 0)
            if b is None or v < b[0]: b = (v, k)
        if b: r[i] = b[1]
    return r

STY = None
def style(x, y, H, tn, w):
    """街灯の形: 近くの、写真を見て決めた手本（lampstyle.json: [x, y, 種類, 届く距離]）にならう。なければ高さと色から"""
    global STY
    if STY is None: f = os.path.dirname(os.path.abspath(__file__)) + '/lampstyle.json'; STY = json.load(open(f)) if os.path.exists(f) else []
    b = None
    for a in STY:
        d = np.hypot(a[0] - x, a[1] - y)
        if d < a[3] and (len(a) < 6 or a[4] <= H <= a[5]) and (b is None or d < b[0]): b = (d, a[2])
    if b: return b[1]
    return 0 if H >= 5.7 else 4 if w > .10 else 10                                    # 低い灯: 太い柱（votes.girth）は上が光るガラスの筒、細い柱はさかさの円すいの灯

WST = None
def wallstyle(x, y, k):
    """壁付けの街灯: 1 ランタン / 5 今の板の灯。通りごとに写真を見て決めた手本（lampwall.json: [x, y, 種類, 届く距離]）、なければ k"""
    global WST
    if WST is None: f = os.path.dirname(os.path.abspath(__file__)) + '/lampwall.json'; WST = np.float64(json.load(open(f))) if os.path.exists(f) else np.zeros((0, 4))
    d = np.hypot(WST[:, 0] - x, WST[:, 1] - y); d[d > WST[:, 3]] = 1e9
    return int(WST[d.argmin(), 2]) if len(d) and d.min() < 1e8 else k

def vote(L):
    """低い灯（4 光る筒 / 10 さかさの円すい）: 同じ通りには同じ形が並ぶので、近くの灯と多数決で決め、高さも合わせる"""
    if len(L) < 3: return
    P = np.float64([q[:2] for q in L]); W = np.exp(-np.hypot(*(P[:, None] - P[None]).transpose(2, 0, 1)) / 30.); np.fill_diagonal(W, .8)
    for _ in range(4):
        t = np.array([1. if q[6] == 10 else -1. for q in L]); v = W @ t
        for q, a in zip(L, v): q[6] = 10 if a > 0 else 4
    H = np.array([q[3] for q in L]); t = np.array([q[6] for q in L])
    for i, q in enumerate(L):
        k = np.flatnonzero((t == t[i]) & (W[i] > .13))
        if len(k) >= 3: q[3] = round(float(np.clip(np.percentile(H[k], 65), 3.8, 5.0)), 2)      # 葉にかくれると低く測られる

def run(a):
    X, Y = a; p = f'{OUT}/pole/{X}_{Y}.json'; t = time.time()
    if os.path.exists(p): return a, 0
    r = cell(X, Y); json.dump(r, open(p + '.tmp', 'w'), separators=(',', ':')); os.replace(p + '.tmp', p); return a, len(r), round(time.time() - t, 1)

def again(a):
    """できている結果に、見まちがいの印だけを付け直す"""
    import facades_run as FR
    X, Y = a; f = f'{OUT}/pole/{X}_{Y}.json'; R = json.load(open(f)) if os.path.exists(f) else []
    if not R: return a, 0, 0
    V = votes.Votes(X, Y, FR.charts_of(X, Y)[0], n=200)
    if V.on: ghosts(V, R); json.dump(R, open(f + '.tmp', 'w'), separators=(',', ':')); os.replace(f + '.tmp', f)
    return a, len(R), sum('gh' in q for q in R)

if __name__ == '__main__':
    from multiprocessing import Pool
    if sys.argv[1] == 'ghosts':                                                                  # python3 poles.py ghosts <並列> <X,Y> …
        with Pool(int(sys.argv[2])) as p:
            for r in p.imap_unordered(again, [tuple(map(int, a.split(','))) for a in sys.argv[3:]]): print(*r, flush=True)
        sys.exit(0)
    os.makedirs(OUT + '/pole', exist_ok=True); L = [tuple(map(int, a.split(','))) for a in sys.argv[2:]]
    with Pool(int(sys.argv[1])) as p:
        for r in p.imap_unordered(run, L): print(*r, flush=True)
