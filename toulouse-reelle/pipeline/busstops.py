"""バス停に屋根（abri）があるかどうか。点群に平らな屋根が見えればその位置と向きを使い、見えない所は 360° 写真の切り抜きを学習済みの特徴で見分ける
（点群で確かな停留所を手本にする）。どちらも分からなければ OSM の shelter の記録に従う。
使い方: python3 busstops.py build <半径 m>   → pipeline/busstop.json: [[x, y（原点から m）, 屋根 0/1, [cx, cy, 向き°, 長さ] か null, 黄色い頭の柱 [x, y, 写真の数, 点] か null, 見た写真の数], …]"""
import sys, os, json, math, base64, numpy as np, cv2
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import *
HERE = os.path.dirname(os.path.abspath(__file__)); _C = {}

HAND = [(452., -75., 1, [450.3, -80.7, 87.6, 4.2], None, 5, -1)]                                  # 写真で確かめた所: 木の下で点群に見えない屋根（カルム広場）。最後の数 = 広告板の端
NOPOLE = [(-618.5, -363.9)]                                                                     # 黄色い頭とまちがえたもの

def load():
    """[[x, y, 屋根, 屋根の形, 黄色い頭の柱, 見た写真の数, 広告板の端（+1、-1、None）], …]"""
    if 'b' not in _C:
        f = HERE + '/busstop.json'; L = [[*q, None] for q in (json.load(open(f)) if os.path.exists(f) else [])]
        for q in L:
            if q[4] and any(math.hypot(q[4][0] - a, q[4][1] - b) < 1.5 for a, b in NOPOLE): q[4] = None; q[5] = max(q[5], 2)
        for h in HAND:
            m = [q for q in L if math.hypot(q[0] - h[0], q[1] - h[1]) < 4]
            if m: q = min(m, key=lambda q: math.hypot(q[0] - h[0], q[1] - h[1])); q[2:] = list(h[2:])
            else: L.append(list(h))
        _C['b'] = L
    return _C['b']

def near(x, y):
    """L93 の点 → その停留所の [x, y, 屋根, 形] か None"""
    q = [b for b in load() if abs(b[0] + E0 - x) < 1 and abs(b[1] + N0 - y) < 1]; return q[0] if q else None

def roof(x, y, r=5.5):
    """点群の屋根: (面積 m2, まわりの木の高さ, 中心 x, y, 長い辺の向き（数学の角度°）, 長さ)"""
    from civil import nn_fill
    x0, y0 = int(x) - 9, int(y) - 9; g = nn_fill(ras_window('gnd', x0, y0, x0 + 18, y0 + 18)); o = ras_window('oth', x0, y0, x0 + 18, y0 + 18); v = ras_window('veg', x0, y0, x0 + 18, y0 + 18); n = o.shape[0]
    v = v if v.shape[0] == n else np.repeat(np.repeat(v, n // v.shape[0], 0), n // v.shape[0], 1) if v.shape[0] < n else np.fmax(np.fmax(v[::2, ::2], v[1::2, ::2]), np.fmax(v[::2, 1::2], v[1::2, 1::2])); G = np.repeat(np.repeat(g, n // g.shape[0], 0), n // g.shape[0], 1); h, c = o - G, 18 / n; yy, xx = np.mgrid[0:n, 0:n]; X, Y = (xx + .5) * c + x0, y0 + 18 - (yy + .5) * c; d = np.hypot(X - x, Y - y); m = (h > 2.05) & (h < 3.2) & (d < r); t = np.where(d < 3, v - G, np.nan); tr = float(np.nanmax(t)) if np.isfinite(t).any() else 0.
    k, lab, st, _ = cv2.connectedComponentsWithStats(cv2.dilate(m.astype(np.uint8), np.ones((3, 3), np.uint8)))
    if k < 2: return 0., tr, x, y, 0., 0.
    b = 1 + int(np.argmax([(m & (lab == i)).sum() for i in range(1, k)])); m &= lab == b; P = np.c_[X[m], Y[m]]
    if len(P) < 12: return len(P) * c * c, tr, x, y, 0., 0.
    q, w = P.mean(0), None; w, U = np.linalg.eigh(np.cov((P - q).T)); e = U[:, 1]; u = (P - q) @ e; lo, hi = np.percentile(u, [2, 98]); f = (P - q) @ U[:, 0]; a, b_ = np.percentile(f, [2, 98]); q = q + e * (lo + hi) / 2 + U[:, 0] * (a + b_) / 2
    return len(P) * c * c, tr, float(q[0]), float(q[1]), float(np.degrees(np.arctan2(e[1], e[0]))), float(hi - lo + c)

def crops(x, y, P, D, n=4):
    """停留所の切り抜き（向きか日がちがう写真を n 枚まで、base64 の JPEG）"""
    import panolib as PL, lanterns as LA
    C = P['C']; M = D['M']; lx, ly = x - E0, y - N0; z = float(ground_at(x, y)[0]) - H0 + 1.5; d = np.hypot(C[:, 0] - lx, C[:, 1] - ly); q = np.nonzero(P['use'] & (d > 3.5) & (d < 17))[0]; s, o = [], []
    for i in q[np.argsort(abs(d[q] - 7))]:
        m = M[D['idx'][P['ids'][i]]]; b = math.atan2(C[i, 1] - ly, C[i, 0] - lx); dy = str(m['t'])[:7]
        if any(abs((b - e + math.pi) % (2 * math.pi) - math.pi) <= .35 and dy == t for e, t in s): continue
        I = cv2.imread(PL.get_pano(m, 'sd'))
        if I is None: continue
        s.append((b, dy)); o.append(base64.b64encode(cv2.imencode('.jpg', LA.view(I, C[i], P['R'][i], np.array([lx, ly, z]), 2.9, 224)[0], [1, 92])[1].tobytes()).decode())
        if len(o) >= n: break
    return o

def build(R):
    import facades as F, panolib as PL, thingnet as TN
    J = json.load(open(RAW + '/vec/osm_poi.json'))['elements']; J = [e for e in J if 'lon' in e and (e.get('tags') or {}).get('highway') == 'bus_stop']; x, y = to_l93(np.array([e['lon'] for e in J]), np.array([e['lat'] for e in J])); S = []; P = F.poses(); D = PL.panos()
    for e, a, b in zip(J, x, y):
        if math.hypot(a - PONT_NEUF[0], b - PONT_NEUF[1]) < R: S.append(dict(x=float(a), y=float(b), tag=e['tags'].get('shelter', '?'), r=roof(a, b)))
    for s in S: s['im'] = crops(s['r'][2], s['r'][3], P, D)
    T = [(k, j) for k, s in enumerate(S) for j in s['im']]; I = np.array([k for k, _ in T]); V = np.concatenate([np.asarray(TN.deep([j for _, j in T[i:i + 64]])) for i in range(0, len(T), 64)]).astype(np.float64); V = (V - V.mean(0)) / (V.std(0) + 1e-6) / math.sqrt(V.shape[1])
    lab = np.array([1 if s['r'][0] >= 4.5 and s['tag'] != 'no' else -1 if s['tag'] in ('no', '?') and s['r'][0] < .6 and s['r'][1] < 3 else 0 for s in S]); L = np.flatnonzero(lab)
    def fit(k): A = V[k]; t = lab[I[k]].astype(float); w = np.where(t > 0, 1 / max((t > 0).sum(), 1), 1 / max((t < 0).sum(), 1)) * len(t) / 2; a = np.linalg.solve(A @ A.T + np.diag(.05 / w), t); return lambda B: (B @ A.T) @ a
    sc = np.full(len(S), np.nan); al = fit(np.flatnonzero(lab[I] != 0))(V)
    for k in range(len(S)):
        if (I == k).any(): sc[k] = al[I == k].mean()
    for k in L:                                                                                # 手本そのものは、自分をぬいた学習で確かめる
        if (I == k).any(): sc[k] = fit(np.flatnonzero((lab[I] != 0) & (I != k)))(V[I == k]).mean()
    O = []; n = {}; nh = 0
    for s, c, l in zip(S, sc, lab):
        a, tr, cx, cy, an, ln = s['r']; big = a >= 3 and 2.2 < ln < 11.5
        if np.isfinite(c): on, why = (True, 'lid') if big and c > -.7 else (True, 'photo') if c > .1 else (False, 'photo') if c < -.3 or a < 1.5 and tr < 3 else (s['tag'] == 'yes', 'tag')
        else: on, why = (True, 'lid') if big else (False, 'lid') if a < 1.5 and tr < 3 else (s['tag'] == 'yes', 'tag')
        n[(s['tag'], on, why)] = n.get((s['tag'], on, why), 0) + 1; hd, nl = head(s['x'] - E0, s['y'] - N0, (cx - E0, cy - N0)); nh += hd is not None; O.append([round(s['x'] - E0, 2), round(s['y'] - N0, 2), int(on), [round(cx - E0, 2), round(cy - N0, 2), round(an, 1), round(ln, 1)] if on and big else None, hd, nl])
    k = L[np.isfinite(sc[L])]; print('手本', len(k), '見分けの正しさ', round(float(((sc[k] > 0) == (lab[k] > 0)).mean()), 3)); print(n); json.dump(O, open(HERE + '/busstop.json', 'w'), separators=(',', ':')); print('停留所', len(O), '屋根あり', sum(q[2] for q in O), '柱の位置', nh)

_P = {}
def _photos():
    import facades as F, panolib as PL
    if 'p' not in _P: P = F.poses(); D = PL.panos(); _P['p'] = (P, D, {})
    return _P['p']
def _img(i):
    import panolib as PL
    P, D, IM = _photos(); k = P['ids'][i]
    if k not in IM: IM[k] = cv2.imread(PL.get_pano(D['M'][D['idx'][k]], 'sd')); [IM.pop(next(iter(IM))) for _ in range(max(0, len(IM) - 24))]
    return IM[k]

HY, HZ = .415, 2.73                                                                             # 黄色い頭: 黄色の部分の高さ、まん中の高さ（m）
def stem(im, cx, y0, hh):
    """頭の下に、細い縦の棒（柱）が見えているか: まわりとちがう明るさが続く行の割合"""
    n = im.shape[0]; w = max(1, int(round(.055 / HY * hh))); y1 = min(n, int(y0 + 1.25 / HY * hh)); g = im[int(y0):y1].astype(np.float32).mean(2); best = 0.
    if len(g) < 12: return 0.
    for dx in range(-max(2, hh // 4), max(2, hh // 4) + 1):
        c = int(round(cx)) + dx; l, r = c - 3 * w - 1, c + 3 * w + 2
        if l < 0 or r > n: continue
        m = g[:, c - w // 2:c + w // 2 + 1].mean(1); a, b = m - g[:, l:l + w + 1].mean(1), m - g[:, r - w - 1:r].mean(1)
        for q in (1, -1): best = max(best, float(((q * a > 7) & (q * b > 7)).mean()))
    return best

def blobs(i, x, y, z, half=5.5, n=640):
    """写真 i の中の、停留所のまわりの黄色い頭 → [(x, y（原点から m）, 奥行きの向き, 距離, 点)]。大きさ（高さ 41 cm）から距離を出す"""
    import lanterns as LA
    P = _photos()[0]; I = _img(i); C = P['C'][i]; T = np.array([x, y, z + 2.6])
    if I is None: return []
    im = LA.view(I, C, P['R'][i], T, half, n)[0]; v = cv2.cvtColor(im, cv2.COLOR_BGR2HSV).astype(np.int16); h, u, w = v[..., 0], v[..., 1], v[..., 2]; f = T - C; D = float(np.linalg.norm(f)); f = f / D; r = np.array([f[1], -f[0], 0.]); r /= np.linalg.norm(r); up = np.cross(r, f); fp = n / 2 / (half / D); o = []; B = im.astype(np.int16)
    for tv in (58, 78, 100, 125, 155):                                                         # 明るさのしきい値を変えて、まわりの葉や壁とつながらない所をさがす
        for tu in (118, 150):
            Y = ((h >= 15) & (h <= 31) & (u > tu) & (w > tv)).astype(np.uint8); Y = cv2.morphologyEx(Y, cv2.MORPH_CLOSE, np.ones((3, 3), np.uint8)); k, lab, st, _ = cv2.connectedComponentsWithStats(Y, connectivity=4)
            for c in range(1, k):
                a, b, ww, hh, ar = st[c]
                if hh < 6 or not .8 < hh / max(ww, 1) < 6 or ar < .62 * ww * hh or a < 2 or a + ww > n - 2 or b < 2: continue
                q = B[min(n - 1, b + hh + 1):min(n, b + hh + 2 + max(2, hh // 5)), a:a + ww].reshape(-1, 3); yl = B[b:b + hh, a:a + ww].reshape(-1, 3)[Y[b:b + hh, a:a + ww].ravel() > 0]; bm, ym = q.mean(0) if len(q) else (0, 0, 0), yl.mean(0)
                if not len(q) or bm[0] / (bm[2] + 4) < max(.36, 1.35 * ym[0] / (ym[2] + 4)) or np.mean(bm) > .80 * ym.mean(): continue            # 下の帯は青か黒
                sd = np.r_[B[b:b + hh, max(0, a - 2 - ww // 2):max(1, a - 2)].reshape(-1, 3), B[b:b + hh, a + ww + 2:a + ww + 3 + ww // 2].reshape(-1, 3)].mean(0); ct = float(abs(np.log(sd + 6) - np.log(ym + 6)).max())
                if ct < .22: continue                                                              # 横の色とはっきりちがう
                px, py = a + ww / 2 - n / 2, n / 2 - (b + hh / 2); zc = fp * HY / (hh + .3); g = C + f * zc + r * (px / fp * zc) + up * (py / fp * zc); d = float(np.hypot(*(g - C)[:2]))
                if not 1.8 < d < 22 or abs(g[2] - z - HZ) > .16 + .09 * d: continue
                o.append((ar / ww / hh + min(ct, .8) * .3, (a, b, ww, hh), (g[0], g[1], math.atan2(g[1] - C[1], g[0] - C[0]), d, hh if bm[0] > bm[2] + 4 else min(hh, 12), float(ww / hh), stem(im, a + ww / 2, b + hh * 1.3, hh))))
    o.sort(key=lambda q: -q[0]); K = []
    for q in o:
        if all(min(q[1][0] + q[1][2], e[1][0] + e[1][2]) < max(q[1][0], e[1][0]) or min(q[1][1] + q[1][3], e[1][1] + e[1][3]) < max(q[1][1], e[1][1]) for e in K): K.append(q)
    return [q[2] for q in K]

def head(x, y, ctr=None, R=17., nmax=9):
    """停留所の黄色い頭の位置（何枚もの写真の向きの交わり）→ ([x, y, 写真の数, ずれ] か None, 見た枚数)。x, y は原点から m"""
    P, D, _ = _photos(); C = P['C']; c = np.array(ctr or (x, y)); d = np.hypot(C[:, 0] - c[0], C[:, 1] - c[1]); q = np.nonzero(P['use'] & (d > 2.) & (d < R))[0]; S = []; O = []; z = float(ground_at(c[0] + E0, c[1] + N0)[0]) - H0
    for i in q[np.argsort(abs(d[q] - 6.5))]:
        b = math.atan2(C[i, 1] - c[1], C[i, 0] - c[0]); dy = str(D['M'][D['idx'][P['ids'][i]]]['t'])[:10]
        if any(abs((b - e + math.pi) % (2 * math.pi) - math.pi) < .22 and dy == t for e, t in S): continue
        S.append((b, dy)); O += [(len(S), *g) for g in blobs(i, c[0], c[1], z)]
        if len(S) >= nmax: break
    best = None
    for g in O:                                                                                # 1 つの見え方から始めて、合う見え方を集める
        A = np.zeros((2, 2)); v = np.zeros(2); use = {}; p = np.array(g[1:3])
        for _ in range(3):
            A[:] = 0; v[:] = 0; use = {}
            for e in O:
                t = np.array([math.cos(e[3]), math.sin(e[3])]); m = np.array([-t[1], t[0]]); W = np.outer(t, t) / (.13 * e[4] + .1) ** 2 + np.outer(m, m) / (.20 + .012 * e[4]) ** 2; r = p - e[1:3]; ch = float(r @ W @ r)
                if ch < 7 and (e[0] not in use or ch < use[e[0]][0]): use[e[0]] = (ch, W, e)
            for ch, W, e in use.values(): A += W; v += W @ np.array(e[1:3])
            if not use: break
            p = np.linalg.solve(A, v)
        if use and math.hypot(p[0] - c[0], p[1] - c[1]) < 7.2:
            k = (len(use), -float(np.mean([u[0] for u in use.values()])), p, use)
            if best is None or k[:2] > best[:2]: best = k
    st = [e[2][7] for e in best[3].values()] if best else []; e0 = next(iter(best[3].values()))[2] if best else None
    if best is None or max(st) < .55 or best[0] < 2 and not (st[0] > .7 and e0[5] >= 13 and e0[4] < 11): return None, len(S)
    hx, hy = float(best[2][0]), float(best[2][1]); d = np.hypot(C[:, 0] - hx, C[:, 1] - hy); q = np.nonzero(P['use'] & (d > 2.6) & (d < 12.5))[0]; T = [str(D['M'][D['idx'][P['ids'][i]]]['t'])[:10] for i in q]; new = max((t for t in T), default=''); see = no = 0
    if new > max(S[k - 1][1] for k in best[3]):                                                 # もっと新しい日の写真に写っていなければ、もうない
        for i in [i for _, i in sorted((d[i], i) for i, t in zip(q, T) if t[:7] == new[:7])][:5]:
            g = blobs(i, hx, hy, z, 1.6, 200); see += any(math.hypot(e[0] - hx, e[1] - hy) < 1.6 for e in g); no += 1
        if no >= 2 and not see: return None, len(S)
    return [round(hx, 2), round(hy, 2), best[0], round(max(st), 2)], len(S)

def advert(X, Y, x, y, e):
    """屋根の端に、広告板が写真で見つかっているか（things.py の見分けの記録）→ +1 = 向き e の側、-1 = 反対側、0 = なし、None = 記録なし"""
    import things as T
    gi = T.NAMES.index('ad'); n = 0; c = [0, 0]
    for u in (-250, 0, 250):
        for v in (-250, 0, 250):
            f = f'{OUT}/thing/raw/{X + u}_{Y + v}.json'
            if not os.path.exists(f): continue
            for p in json.load(open(f)):
                C = p['C']; d = math.hypot(C[0] - x, C[1] - y)
                if d > 16 or d < 3: continue
                n += 1; hc = 2.2 if p['kd'] == 'X' else 1.95
                for q in p['d']:
                    if int(q[1]) != gi or q[0] < .2 or q[7] > -.05: continue
                    r = (hc - .15) / -q[7]; a, b = C[0] + q[5] * r - x, C[1] + q[6] * r - y; s = a * e[0] + b * e[1]; w = -a * e[1] + b * e[0]
                    if 1.2 < abs(s) < 3.4 and abs(w) < 1.3: c[s > 0] += 1
    return None if not n else 0 if max(c) < 2 else 1 if c[1] >= c[0] else -1

def place(X, Y, V, out, gz, road, wall):
    """停留所を out['item'] に置く: 屋根（bus_stop = 広告つき、abri = なし。長さが 6.6 m をこえれば 2 つ）と、黄色い頭の柱（arret。写真で見つけた柱が近くにあれば、その位置に置きかえる）"""
    def put(k, x, y, a, *s):
        if X <= x < X + 250 and Y <= y < Y + 250: out['item'].append([k, round(float(x), 2), round(float(y), 2), round(gz(x, y), 2), round(a) % 360, *s])
    for x, y, on, s, h, nl, hs in load():
        x, y = x + E0, y + N0; ex = None
        if not (X - 14 <= x < X + 264 and Y - 14 <= y < Y + 264): continue
        rx, ry, rt = road(x, y, True)
        if on:
            if s: cx, cy, ln, siz = s[0] + E0, s[1] + N0, s[3], [1., 1., 1.]; t = road(cx, cy); an = math.radians(s[2]) + math.pi / 2; an = an if math.cos(an - math.atan2(t[1] - cy, t[0] - cx)) > 0 else an + math.pi
            else: cx, cy, ln, an, siz = x, y, 4.1, rt + (math.pi / 2 if math.sin(math.atan2(ry - y, rx - x) - rt) > 0 else -math.pi / 2), []
            u = (-math.sin(an), math.cos(an)); ad = hs or advert(X, Y, cx - E0, cy - N0, u); ex = (cx, cy, ln); two = ln > 6.6      # an = 道の方、u = 模型の +x（bus_stop の広告板のある端。bus_stm は反対の端）
            pb = [(q, (q[1] - cx) * u[0] + (q[2] - cy) * u[1]) for q in out['item'] if q[0] in ('poster_box', 'morris') and abs((q[1] - cx) * u[0] + (q[2] - cy) * u[1]) < ln / 2 + 1.4 and abs((q[1] - cx) * u[1] - (q[2] - cy) * u[0]) < 1.9]
            if pb: ad = ad or (1 if sum(v for _, v in pb) > 0 else -1); out['item'] = [q for q in out['item'] if all(q is not v for v, _ in pb)]      # 屋根の横の広告板は、屋根の一部
            for t in (-ln / 4, ln / 4) if two else (0.,): put('bus_stop' if ad == 1 and (t > 0 or not two) else 'bus_stm' if ad == -1 and (t < 0 or not two) else 'abri', cx + u[0] * t, cy + u[1] * t, 90 - math.degrees(an), *siz)
        a = 90 - math.degrees(rt)
        if h:
            hx, hy = h[0] + E0, h[1] + N0; m = [q for q in out['mast'] if 2.2 < q[3] < 3.9 and math.hypot(q[0] - hx, q[1] - hy) < .95]
            for q in m: out['mast'].remove(q)
            if m: q = min(m, key=lambda q: math.hypot(q[0] - hx, q[1] - hy)); hx, hy = q[:2]
            put('arret', hx, hy, a, 1., 1., 1.)
        elif nl < 2 and not (ex and math.hypot(ex[0] - x, ex[1] - y) < ex[2] / 2 + .3) and wall(x, y) > .4: put('arret', x, y, a)      # 写真で確かめられない所は、地図の位置に置く

if __name__ == '__main__': build(float(sys.argv[2]))
