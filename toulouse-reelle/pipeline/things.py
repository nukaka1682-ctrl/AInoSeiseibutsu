"""街の小物（ごみ箱・ベンチ・いす・テーブル・パラソル・植木鉢・自転車…）を、360° 写真から見つけて、地面の上の位置に直す。
1. sweep: 通りにそって 6 m おきに写真を選び、6 方向に切り出して、学習済みモデル（yoloe_model.py）にかける → out/thing/raw/X_Y.json
2. merge: 足元の向きと標高から位置を出し、何枚もの写真で同じ所に見えたものだけを残す → out/thing/X_Y.json: [[組, x, y（L93）, z, 高さ, 幅, 点数, 写真の数, 言葉], …]
3. zoom: テラスのありそうな所を大きく切り出して、細かいモデルでもう一度 → out/thing/raw2/X_Y.json。apply: 種類を見分けて props.py の一覧に入れる
  python3 things.py sweep|zoom|merge <n> X,Y …
"""
import sys, os, json, math, base64, numpy as np, cv2
import panolib as PL, facades as F, lanterns as LA
from common import *
GRP = dict(bin=['waste container', 'bin', 'recycling bin', 'garbage'], bench=['bench', 'park bench'], umbrella=['umbrella', 'canopy', 'tent'], chair=['chair', 'folding chair', 'stool'], table=['table', 'picnic table', 'barrel'], planter=['flower box', 'pot', 'vase', 'plant', 'planting', 'flower', 'shrub', 'bush', 'flower bed'], cone=['traffic cone', 'cone', 'barrier'], box=['mailbox', 'box', 'cabinet', 'phone box'], meter=['parking meter', 'meter', 'ticket booth'], bike=['bicycle'], moto=['motorbike', 'motorcycle', 'moped', 'scooter'], ad=['billboard', 'advertisement', 'poster', 'bulletin board', 'screen', 'monitor'], bus=['bus stop', 'shelter'], art=['statue', 'sculpture', 'fountain'], hydrant=['hydrant'], person=['person'], car=['car', 'van', 'truck', 'bus'], signal=['traffic light'])
RAWD = os.environ.get('THRAW', 'raw'); NAMES = list(GRP); DEEP = [NAMES.index(k) for k in ('bin', 'bench', 'planter', 'box', 'meter', 'table', 'chair')]; ZOOMX = {NAMES.index(k) for k in ('person', 'car', 'bike', 'moto', 'bus', 'ad')}; THUMB = {NAMES.index(k) for k in ('bin', 'bench', 'planter', 'box', 'meter', 'table', 'chair', 'hydrant', 'signal')}; W0, H0_, FOV, PITCH = 576, 448, 74, -8

def small(im, x0, y0, x1, y1, n=32):
    """見分け用の小さな絵（まわりを 15 % ふくむ正方形、JPEG を文字にしたもの）"""
    h = max(x1 - x0, y1 - y0) * .575; c = np.float32([[(x0 + x1) / 2 - h, (y0 + y1) / 2 - h], [(x0 + x1) / 2 + h, (y0 + y1) / 2 - h], [(x0 + x1) / 2 - h, (y0 + y1) / 2 + h]]); k = max(1, int(round(2 * h / n))); q = cv2.warpAffine(im, cv2.getAffineTransform(c, np.float32([[0, 0], [n * k, 0], [0, n * k]])), (n * k, n * k), borderMode=cv2.BORDER_REPLICATE); q = cv2.resize(q, (n, n), interpolation=cv2.INTER_AREA) if k > 1 else q; return base64.b64encode(cv2.imencode('.jpg', q, [1, 88])[1]).decode()

def pick(X, Y, d0=7.):
    """この升目の写真を、同じ種類どうし d0 m 以上はなして選ぶ"""
    P = F.poses(); c = P['C']; k = np.nonzero((c[:, 0] + E0 >= X) & (c[:, 0] + E0 < X + 250) & (c[:, 1] + N0 >= Y) & (c[:, 1] + N0 < Y + 250) & P['use'])[0]; o = sorted(k, key=lambda i: (str(P['kind'][i]) != 'X', str(P['kind'][i]) == 'Max', P['ids'][i])); S = []
    for i in o:
        r = d0 if str(P['kind'][i]) == 'X' else d0 * 1.15
        if all((c[i, 0] - c[j, 0]) ** 2 + (c[i, 1] - c[j, 1]) ** 2 > r * r or str(P['kind'][i]) != str(P['kind'][j]) for j in S): S.append(i)
    return P, S

def sweep(a):
    X, Y = a; f = f'{OUT}/thing/{RAWD}/{X}_{Y}.json'; os.makedirs(os.path.dirname(f), exist_ok=True)
    if os.path.exists(f): return
    P, S = pick(X, Y, 7. if math.hypot(X + 125 - PONT_NEUF[0], Y + 125 - PONT_NEUF[1]) < 1350 else 9.5); M = PL.panos(); O = []; words = [w for g in GRP.values() for w in g]; gi = {w: NAMES.index(g) for g, v in GRP.items() for w in v}; fl = W0 / 2 / math.tan(math.radians(FOV / 2)); cx, cy = np.meshgrid(np.arange(W0) + .5 - W0 / 2, H0_ / 2 - np.arange(H0_) - .5); D0 = np.stack([cx, np.full_like(cx, fl), cy], -1); b = math.radians(PITCH); Rp = np.array([[1, 0, 0], [0, math.cos(b), -math.sin(b)], [0, math.sin(b), math.cos(b)]])
    for i in S:
        m = M['M'][M['idx'][P['ids'][i]]]; q = PL.ppath(m, 'hd'); q = q if os.path.exists(q) else PL.get_pano(m, 'sd'); I = cv2.imread(q) if q else None
        if I is None: continue
        if I.shape[1] > 4096: I = cv2.resize(I, (4096, 2048), interpolation=cv2.INTER_AREA)
        sm = PL.self_mask(P['kind'][i], m=m); R = P['R'][i]; h0 = math.atan2(R[1, 0], R[0, 0]); r = []                # sm: 撮影車・撮影者の写りこみ
        for k in range(6):
            a_ = math.radians(k * 60); Rh = np.array([[math.cos(a_), math.sin(a_), 0], [-math.sin(a_), math.cos(a_), 0], [0, 0, 1]]); Q = (Rh @ Rp); D = (D0 @ Q.T) @ R; u = np.arctan2(D[..., 0], D[..., 1]) / (2 * np.pi) + .5; v = .5 - np.arcsin(D[..., 2] / np.linalg.norm(D, axis=-1)) / np.pi
            im = cv2.remap(I, (u * I.shape[1] - .5).astype(np.float32), (v * I.shape[0] - .5).astype(np.float32), cv2.INTER_LINEAR, borderMode=cv2.BORDER_WRAP)
            for x0, y0, x1, y1, s, w, ot in LA.detect(im, words, .10, iou=.55):
                ray = lambda x, y: (lambda d: d / np.linalg.norm(d))(Q @ np.array([x - W0 / 2, fl, H0_ / 2 - y])); cut = int(x0 < 3) + 2 * int(x1 > W0 - 3) + 4 * int(y1 > H0_ - 3) + 8 * int(y0 < 3); xm, ym = (x0 + x1) / 2, (y0 + y1) / 2; dm = ray(xm, ym) @ R; um, vm = (math.atan2(dm[0], dm[1]) / (2 * math.pi) + .5) % 1, .5 - math.asin(max(-1, min(1, dm[2]))) / math.pi
                if sm[min(int(vm * sm.shape[0]), sm.shape[0] - 1), min(int(um * sm.shape[1]), sm.shape[1] - 1)] > .5: continue
                md = lambda a0, a1, b0, b1: (lambda q: np.median(q.reshape(-1, 3), 0) if q.size else np.zeros(3))(im[max(0, int(y0 + (y1 - y0) * b0)):min(H0_, int(math.ceil(y0 + (y1 - y0) * b1))), max(0, int(x0 + (x1 - x0) * a0)):min(W0, int(math.ceil(x0 + (x1 - x0) * a1)))])
                r.append((s, gi[w], words.index(w), ot, cut, *ray(xm, y1), *ray(xm, y0), *ray(x0, y1), *ray(x1, y1), *md(.3, .7, .06, .24), *md(.3, .7, .62, .90), *md(0, 1, 1.02, 1.16), small(im, x0, y0, x1, y1) if gi[w] in THUMB else ''))              # 上・下・足元の地面の色と、小さな絵も残す
        O.append(dict(id=str(P['ids'][i]), kd=str(P['kind'][i]), t=str(m['t'])[:10], C=[round(float(v), 3) for v in P['C'][i]], d=nms_(r)))
    json.dump(O, open(f + '~', 'w')); os.replace(f + '~', f); print(X, Y, len(S), 'photos', sum(len(o['d']) for o in O), 'boxes', flush=True)

# 組ごとの決まり: 高さの範囲、幅の範囲、まとめる半径、残す点数の下限
RULE = dict(bin=((.5, 2.1), (.22, 2.2), .8, .5), bench=((.3, 1.3), (.35, 3.6), 1.1, .5), chair=((.5, 1.35), (.25, 1.1), .5, .45), table=((.4, 1.4), (.35, 2.4), .8, .4), planter=((.25, 3.2), (.2, 3.), .8, .5), cone=((.3, 1.4), (.15, 3.), .7, .5), box=((.5, 2.2), (.25, 2.2), .8, .45), meter=((.9, 2.2), (.2, 1.1), .7, .4), bike=((.7, 1.5), (.35, 2.2), .8, .5), moto=((.7, 1.7), (.4, 2.4), .9, .5), ad=((.8, 3.4), (.4, 2.6), 1., .5), bus=((1.8, 3.6), (1., 6.), 2.2, .5), art=((.8, 9.), (.3, 5.), 1.4, .5), hydrant=((.5, 1.3), (.15, .7), .6, .4), person=((1.2, 2.1), (.25, 1.1), .6, .4), car=((1., 3.), (.8, 6.), 1.6, .5))

def rawf(X, Y): return [o for d in (RAWD, 'raw2') for f in (f'{OUT}/thing/{d}/{X}_{Y}.json',) if os.path.exists(f) for o in json.load(open(f))]

def _cafes():
    q = [f['geometry']['coordinates'] for f in json.load(open(RAW + '/vec/city_terrasses-autorisees-ville-de-toulouse.json'))['features'] if f['geometry']]; J = json.load(open(RAW + '/vec/osm_poi.json')); J = J.get('elements') or J.get('features'); r = []
    for e in J:
        t = e.get('tags') or e.get('properties') or {}
        if t.get('amenity') in ('restaurant', 'bar', 'pub', 'cafe', 'fast_food', 'ice_cream') and ('lon' in e or e.get('geometry')): r.append((e['lon'], e['lat']) if 'lon' in e else e['geometry']['coordinates'][:2])
    a = np.float64(q + r); x, y = to_l93(a[:, 0], a[:, 1]); return np.c_[x, y, np.arange(len(a)) < len(q)]
def cafes(X, Y, m=6):
    """テラスがありそうな所: 市の許可のあるテラス、OSM の飲食店 → L93 の点"""
    if 'c' not in _C: _C['c'] = kept('cafes.npy', _cafes)
    c = _C['c']; return c[(c[:, 0] > X - m) & (c[:, 0] < X + 250 + m) & (c[:, 1] > Y - m) & (c[:, 1] < Y + 250 + m)]
_C = {}

def zoom(a):
    """テラスを大きく切り出して、細かいモデルでもう一度さがす（いす・テーブル・パラソル・植木箱は、ふつうの切り出しでは小さすぎる）→ out/thing/raw2/X_Y.json"""
    import thingnet as TN, votes, facades_run as FR
    X, Y = a; f = f'{OUT}/thing/raw2/{X}_{Y}.json'; os.makedirs(os.path.dirname(f), exist_ok=True)
    if os.path.exists(f) or not os.path.exists(f'{OUT}/thing/{RAWD}/{X}_{Y}.json'): return
    R, ids, D = spots(X, Y); th = list(TH); P = F.poses(); M = PL.panos(); C = P['C']; q = R[np.isin(R[:, 0], [NAMES.index(k) for k in ('chair', 'table')]) & (R[:, 8] < 12) & (R[:, 6] > .12)]; q = q[[bool(th[int(v)]) for v in q[:, 22]]] if len(q) else q; pt = []
    if len(q): p = TN.probs(TN.deep([th[int(v)] for v in q[:, 22]]), np.stack([TN.feat(NAMES[int(v[0])], v[4], v[5]) for v in q])); pt += [(v[1], v[2], 0) for v, k in zip(q, p[:, TN.LET.index('h')] + p[:, TN.LET.index('t')]) if k > .5]
    q = R[(R[:, 0] == NAMES.index('umbrella')) & (R[:, 6] > .3)]; pt += [(x - E0, y - N0, 1) for x, y, _ in cafes(X, Y, 0)]; S = []
    for x, y, k in pt:                                                                       # 6 m ごとにまとめる
        if X <= x + E0 < X + 250 and Y <= y + N0 < Y + 250 and all(math.hypot(x - u, y - v) > 5. for u, v, _ in S): S.append((x, y, k))
    O = {}; words = [w for g in GRP.values() for w in g]; gi = {w: NAMES.index(g) for g, v in GRP.items() for w in v}; V = votes.Votes(X, Y, FR.charts_of(X, Y)[0]) if S else None; gz = ground_(X, Y) if S else None; jobs = {}
    for x, y, k in S:
        d = np.hypot(C[:, 0] - x, C[:, 1] - y); r = (2.8, 11. if k else 9.); i = np.nonzero(P['use'] & (d > r[0]) & (d < r[1]))[0]
        if not len(i): continue
        if V is not None and V.scene is not None: z = gz(x, y); i = i[~V.scene.blocked(C[i], np.repeat([[x, y, z + 1.2]], len(i), 0), eps=3. if k else 1.2)]
        o = sorted(i, key=lambda j: (str(P['kind'][j]) == 'Max', abs(d[j] - 5.)))[:12]; T = []
        for j in o:
            w = math.atan2(C[j, 1] - y, C[j, 0] - x)
            if all(abs((w - b + math.pi) % (2 * math.pi) - math.pi) > .5 for b in T): T.append(w); jobs.setdefault(int(j), []).append((x, y, float(d[j])))
            if len(T) >= 3: break
    for j, L in jobs.items():
        m = M['M'][M['idx'][P['ids'][j]]]; q = PL.ppath(m, 'hd'); q = q if os.path.exists(q) else PL.get_pano(m, 'sd'); I = cv2.imread(q) if q else None
        if I is None: continue
        sm = PL.self_mask(P['kind'][j], m=m); r = []
        for x, y, d in L:
            z = float(C[j, 2]) - (2.29 if str(P['kind'][j]) == 'X' else 1.95); im, ray, _ = LA.view(I, C[j], P['R'][j], np.array([x, y, z + .9]), 3.6, 512); n = 512
            for x0, y0, x1, y1, s, w, ot in LA.detect(im, words, .06, k='m', iou=.55):
                if gi[w] in ZOOMX: continue
                cut = int(x0 < 3) + 2 * int(x1 > n - 3) + 4 * int(y1 > n - 3) + 8 * int(y0 < 3); xm, ym = (x0 + x1) / 2, (y0 + y1) / 2; dm = ray(xm, ym) @ P['R'][j]; um, vm = (math.atan2(dm[0], dm[1]) / (2 * math.pi) + .5) % 1, .5 - math.asin(max(-1, min(1, dm[2]))) / math.pi
                if sm[min(int(vm * sm.shape[0]), sm.shape[0] - 1), min(int(um * sm.shape[1]), sm.shape[1] - 1)] > .5: continue
                md = lambda a0, a1, b0, b1: (lambda q: np.median(q.reshape(-1, 3), 0) if q.size else np.zeros(3))(im[max(0, int(y0 + (y1 - y0) * b0)):min(n, int(math.ceil(y0 + (y1 - y0) * b1))), max(0, int(x0 + (x1 - x0) * a0)):min(n, int(math.ceil(x0 + (x1 - x0) * a1)))]); r.append((s, gi[w], words.index(w), ot, cut, *ray(xm, y1), *ray(xm, y0), *ray(x0, y1), *ray(x1, y1), *md(.3, .7, .06, .24), *md(.3, .7, .62, .90), *md(0, 1, 1.02, 1.16), small(im, x0, y0, x1, y1) if gi[w] in THUMB else ''))
        K = nms_(r); O[j] = dict(id=str(P['ids'][j]), kd=str(P['kind'][j]), t=str(m['t'])[:10], C=[round(float(v), 3) for v in C[j]], d=K)
    json.dump(list(O.values()), open(f + '~', 'w')); os.replace(f + '~', f); print(X, Y, len(S), 'places', len(O), 'photos', sum(len(o['d']) for o in O.values()), 'boxes', flush=True)

def ground_(X, Y): import props; g = props.ground(X, Y); return lambda x, y: g(x + E0, y + N0) - H0
def nms_(r):
    r.sort(key=lambda t: (-(t[4] & 3 == 0), -t[0])); K = []                                          # となりの向きの絵に写った同じ物を 1 つにする
    for t in r:
        c = np.array(t[5:8]) + t[8:11]; c /= np.linalg.norm(c); w = float(np.linalg.norm(np.array(t[11:14]) - t[14:17]))
        if not any(q[1] == t[1] and np.linalg.norm(q[-1] - c) < .4 * max(w, q[-2]) for q in K): K.append((*t, w, c))
    return [[round(float(v), 4) for v in t[:17]] + [int(v) for v in t[17:26]] + ([t[26]] if t[26] else []) for t in K]

TH = []                                                                                      # spots の行ごとの小さな絵
def spots(X, Y, m=14):
    """この升目とまわり m m の検出を、地面の上の位置に直す → 配列 [組, x, y, z, 高さ, 幅, 点数, 言葉, 距離, 写真の番号, 日付の番号, ほかの言葉の点数]"""
    g = F.fill_nan(ras_window('top', X - 40, Y - 40, X + 290, Y + 290)); G = lambda x, y: g[np.clip(((Y + 290 - y - N0) / .5).astype(int), 0, g.shape[0] - 1), np.clip(((x + E0 - X + 40) / .5).astype(int), 0, g.shape[1] - 1)] - H0; R = []; ids = []; days = []; TH.clear()
    for a in (-250, 0, 250):
        for b in (-250, 0, 250):
            for o in rawf(X + a, Y + b):
                C = np.float64(o['C'])
                if not (X - m - 14 < C[0] + E0 < X + 250 + m + 14 and Y - m - 14 < C[1] + N0 < Y + 250 + m + 14) or not o['d']: continue
                no = ids.index(o['id']) if o['id'] in ids else len(ids)
                if no == len(ids): ids.append(o['id']); days.append(o['t'] + o['kd'])
                d = np.float64([t[:26] for t in o['d']]); rb, rt, rl, rr = d[:, 5:8], d[:, 8:11], d[:, 11:14], d[:, 14:17]; hz = np.hypot(rb[:, 0], rb[:, 1]); z = np.full(len(d), float(G(C[:1], C[1:2])[0])); ok = (rb[:, 2] < -.05) & (d[:, 4].astype(int) & 4 == 0)
                for _ in range(4): t = (C[2] - z) / np.maximum(-rb[:, 2], .02); x, y = C[0] + rb[:, 0] * t, C[1] + rb[:, 1] * t; z = G(x, y)
                e = t * hz; ht = C[2] + e * rt[:, 2] / np.hypot(rt[:, 0], rt[:, 1]) - z; w = np.linalg.norm(rl - rr, axis=1) * t; q = ok & (e > 1.6) & (e < 14)
                k = .2 * np.isin(d[:, 1].astype(int), DEEP) / hz; x, y = x + rb[:, 0] * k, y + rb[:, 1] * k                   # 見えているのは手前の面。奥行きの半分だけ奥へ
                for i in np.nonzero(q)[0]: R.append([d[i, 1], x[i], y[i], z[i], ht[i], w[i], d[i, 0], d[i, 2], e[i], no, 0, d[i, 3], math.atan2(rb[i, 1], rb[i, 0]), *(d[i, 17:26] if d.shape[1] > 25 else [0] * 9), len(TH) - 1 if TH.append(o['d'][i][26] if len(o['d'][i]) > 26 else '') is None else 0])
    D = sorted(set(days)); R = np.float64(R).reshape(-1, 23)
    if len(R): R[:, 10] = [D.index(days[int(i)]) for i in R[:, 9]]
    return R, ids, D

def even_(q, w):
    """足元の地面の明るさをものさしにして、物の上と下の色をそろえる → [上 R G B, 下 R G B]"""
    g = np.maximum(q[:, 19:22].mean(1), 12.); k = np.clip(138. / g, .55, 2.6)[:, None] ** .85; c = q[:, 13:19] * k; i = np.argsort(-w)[:5]; c = np.median(c[i], 0) if len(i) else np.zeros(6); return np.clip(np.r_[c[2::-1], c[5:2:-1]], 0, 255)

def merge(X, Y, m=0):
    """何枚もの写真で同じ所に見えた物をまとめる"""
    R, ids, D = spots(X, Y); O = []; words = [w for g in GRP.values() for w in g]
    for gi, g in enumerate(NAMES):
        if g not in RULE: continue
        (h0, h1), (w0, w1), r0, s0 = RULE[g]; q = R[(R[:, 0] == gi) & (R[:, 4] > h0) & (R[:, 4] < h1) & (R[:, 5] > w0) & (R[:, 5] < w1) & (R[:, 6] > .7 * R[:, 11])]; wt = q[:, 6] / np.maximum(q[:, 8] / 5, .7); o = np.argsort(-wt); q, wt = q[o], wt[o]; free = np.ones(len(q), bool)
        for i in range(len(q)):
            if not free[i]: continue
            c = q[i, 1:3]
            for _ in range(3):
                d = np.hypot(*(q[:, 1:3] - c).T); k = free & (d < r0 + .035 * q[:, 8]); best = {}
                for j in np.nonzero(k)[0]:
                    if q[j, 9] not in best or d[j] < d[best[q[j, 9]]]: best[q[j, 9]] = j
                b = np.array(sorted(best.values()), int); c = (q[b, 1:3] * wt[b, None]).sum(0) / wt[b].sum()
            free[b] = False; n = len(b); s = float(q[b, 6].sum()); av = lambda v: float(np.average(v, weights=wt[b])); free[i] = False
            if s < s0 or n < 2 and not (q[b, 6].max() > .55 and q[b, 8].min() < 7): continue
            x, y = c + (E0, N0)
            if X - m <= x < X + 250 + m and Y - m <= y < Y + 250 + m: O.append([g, round(float(x), 2), round(float(y), 2), round(av(q[b, 3]), 2), round(av(q[b, 4]), 2), round(av(q[b, 5]), 2), round(s, 2), n, words[int(q[b[np.argmax(q[b, 6])], 7])], sorted({D[int(v)] for v in q[b, 10]}), [round(v) for v in even_(q[b], wt[b])], [[round(float(q[j, 12]), 3), round(float(q[j, 5]), 2), round(float(q[j, 8]), 1), round(float(wt[j]), 2), int(q[j, 22]), round(float(q[j, 4]), 2)] for j in b]])
    return O

def parasols(X, Y, gz1, s0=.55):
    """パラソル: 足元が見えないので、いくつもの写真の視線の交わりから位置と大きさを出す → [[x, y（L93）, 上の高さ, 幅, 点数, 写真の数, [R, G, B]], …]"""
    gi = NAMES.index('umbrella'); Q = []
    for a in (-250, 0, 250):
        for b in (-250, 0, 250):
            for o in rawf(X + a, Y + b):
                C = np.float64(o['C'])
                if not (X - 16 < C[0] + E0 < X + 266 and Y - 16 < C[1] + N0 < Y + 266): continue
                for t in o['d']:
                    if int(t[1]) != gi or int(t[4]) & 3 or t[0] < .14: continue
                    rb, rt, rl, rr = (np.float64(t[k:k + 3]) for k in (5, 8, 11, 14)); az = math.atan2(rb[1], rb[0]); hz = lambda r: r[2] / np.hypot(r[0], r[1]); w = 2 * math.tan(.5 * math.acos(max(-1, min(1, (rl[:2] @ rr[:2]) / (np.hypot(*rl[:2]) * np.hypot(*rr[:2])))))); Q.append((o['id'], C, az, hz(rb), hz(rt), w, t[0], t[17:20], t[23:26]))
    if len(Q) < 2: return []
    A = np.float64([q[1][:2] for q in Q]); D = np.float64([[math.cos(q[2]), math.sin(q[2])] for q in Q]); J = np.array([q[0] for q in Q]); S = np.float64([q[6] for q in Q]); H = np.float64([[q[3], q[4], q[5], q[1][2]] for q in Q]); P = []
    for i in range(len(Q)):
        for j in range(i + 1, len(Q)):
            if J[i] == J[j] or np.hypot(*(A[i] - A[j])) > 34: continue
            c = D[i, 0] * D[j, 1] - D[i, 1] * D[j, 0]
            if abs(c) < .17: continue
            e = A[j] - A[i]; ti, tj = (e[0] * D[j, 1] - e[1] * D[j, 0]) / c, (e[0] * D[i, 1] - e[1] * D[i, 0]) / c
            if not (2 < ti < 18 and 2 < tj < 18): continue
            wi, wj, zi, zj = H[i, 2] * ti, H[j, 2] * tj, H[i, 3] + H[i, 1] * ti, H[j, 3] + H[j, 1] * tj
            if not (.3 < min(wi, wj) and max(wi, wj) < 6.5 and max(wi, wj) < 1.7 * min(wi, wj) + .15 and abs(zi - zj) < .55): continue
            p = A[i] + D[i] * ti; g = gz1(p[0] + E0, p[1] + N0) - H0
            if 1.9 < (zi + zj) / 2 - g < 4.2: P.append((*p, (zi + zj) / 2 - g))
    P = np.float64(P).reshape(-1, 3); O = []; used = np.zeros(len(Q), bool)
    def sup(p):                                                                              # p を通る視線（写真ごとに 1 本）
        v = p[:2] - A; t = (v * D).sum(1); e = np.abs(v[:, 0] * D[:, 1] - v[:, 1] * D[:, 0]); g = gz1(p[0] + E0, p[1] + N0) - H0; z = H[:, 3] + H[:, 1] * t - g; ok = (t > 2) & (t < 18) & (e < .45 + .02 * t) & (np.abs(z - p[2]) < .5) & ~used; b = {}
        for k in np.nonzero(ok)[0]:
            if J[k] not in b or S[k] > S[b[J[k]]]: b[J[k]] = k
        return np.array(sorted(b.values()), int), t
    while len(P):
        L = [sup(p) for p in P]; sc = np.array([S[k].sum() if len(k) > 1 else 0 for k, _ in L]); i = int(sc.argmax()); k, t = L[i]
        if sc[i] < s0 or len(k) < 2: break
        w = S[k]; M = sum(ww * (np.eye(2) - np.outer(D[q], D[q])) for ww, q in zip(w, k)); c = np.linalg.solve(M, sum(ww * (np.eye(2) - np.outer(D[q], D[q])) @ A[q] for ww, q in zip(w, k))); tt = ((c - A[k]) * D[k]).sum(1); gr = np.maximum(np.float64([np.mean(Q[q][8]) for q in k]), 12); col = np.median(np.float64([Q[q][7] for q in k]) * (np.clip(138 / gr, .55, 2.2) ** .8)[:, None], 0)[::-1]; O.append([round(float(c[0] + E0), 2), round(float(c[1] + N0), 2), round(float(np.average(H[k, 3] + H[k, 1] * tt - (gz1(c[0] + E0, c[1] + N0) - H0), weights=w)), 2), round(float(np.average(H[k, 2] * tt, weights=w)), 2), round(float(sc[i]), 2), len(k), [int(v) for v in np.clip(col, 20, 250)]]); used[k] = True; P = P[np.hypot(P[:, 0] - c[0], P[:, 1] - c[1]) > 1.6]
    return O

# ---------------------------------------------------------------- 小物の一覧（props）に組みこむ
def axis(V, D=.55, prior=None):
    """いくつもの向きから見た幅 [[見た向き rad, 幅, 距離, 重み], …] から、細長い物の軸の向き（rad）と長さ。prior: 近くの壁や道の向き（平行を好む）"""
    V = np.float64(V); best = None
    for t in np.arange(0, np.pi, np.pi / 36):
        s, c = np.abs(np.sin(V[:, 0] - t)), np.abs(np.cos(V[:, 0] - t)); w = V[:, 3]; L = float(np.clip((w * s * (V[:, 1] - D * c)).sum() / max((w * s * s).sum(), 1e-3), .4, 2.6)); e = float((w * (L * s + D * c - V[:, 1]) ** 2).sum() / w.sum())
        if prior is not None: d = abs((t - prior + np.pi / 2) % np.pi - np.pi / 2); e += .035 * min(d, np.pi / 2 - d) / (np.pi / 4) + .02 * (d > np.pi / 4)
        if best is None or e < best[0]: best = (e, float(t), L)
    return best[1], best[2]

def terrace(X, Y, R, th, seats, t0=.36):
    """テラスのテーブル: 弱い検出（いす・テーブル）も、写真ごとに重ねて密度の地図にし、山になった所へ置く → [(x, y), …]"""
    import thingnet as TN
    g = np.isin(R[:, 0], [NAMES.index('chair'), NAMES.index('table')]) & (R[:, 4] > .45) & (R[:, 4] < 1.4) & (R[:, 5] > .22) & (R[:, 5] < 2.4) & (R[:, 8] < 12.5) & (R[:, 1] + E0 > X - 2) & (R[:, 1] + E0 < X + 252) & (R[:, 2] + N0 > Y - 2) & (R[:, 2] + N0 < Y + 252); q = R[g]; q = q[[bool(th[int(v)]) for v in q[:, 22]]] if len(q) else q
    if len(q) < 2: return []
    f = TN.deep([th[int(v)] for v in q[:, 22]]); geo = np.stack([TN.feat(NAMES[int(v[0])], v[4], v[5]) for v in q]); P = TN.probs(f, geo); w = np.minimum(1, 1.5 * (P[:, TN.LET.index('h')] + P[:, TN.LET.index('t')])) * np.minimum(1, q[:, 6] / .2) ** .7 * np.exp(-np.maximum(q[:, 8] - 5, 0) / 9)
    if seats: w *= np.array([min(math.hypot(v[1] + E0 - a, v[2] + N0 - b) for a, b in seats) > 1. for v in q])
    n = 1016; D = np.zeros((n, n), np.float32); k = 9; yy, xx = np.mgrid[-k:k + 1, -k:k + 1] / 4.
    for i in np.unique(q[:, 9]):
        M = np.zeros((n, n), np.float32)
        for v, a in zip(q[q[:, 9] == i], w[q[:, 9] == i]):
            if a < .08: continue
            s = .42 + .035 * v[8]; r, c = (Y + 252 - v[2] - N0) * 4, (v[1] + E0 - X + 2) * 4; r0, c0 = int(r), int(c)
            if k <= r0 < n - k - 1 and k <= c0 < n - k - 1: z = M[r0 - k:r0 + k + 1, c0 - k:c0 + k + 1]; np.maximum(z, a * np.exp(-((xx - (c - c0 - .5) / 4) ** 2 + (yy - (r - r0 - .5) / 4) ** 2) / 2 / s ** 2), out=z)
        D += M
    O = []
    while len(O) < 400:
        r, c = np.unravel_index(int(D.argmax()), D.shape)
        if D[r, c] < t0: break
        x, y = X - 2 + (c + .5) / 4, Y + 252 - (r + .5) / 4; i = np.nonzero((np.hypot(q[:, 1] + E0 - x, q[:, 2] + N0 - y) < 1.5) & (w > .12) & (q[:, 0] == NAMES.index('chair')))[0]; O.append((x, y, seatcol(q[i], w[i]) if len(i) else None)); D[max(0, r - 5):r + 6, max(0, c - 5):c + 6] = 0
    # 同じ店のいすは同じ色: 5 m 以内の多数決
    for k, (x, y, c) in enumerate(O): v = [e for a, b, e in O if e is not None and math.hypot(a - x, b - y) < 5]; O[k] = (x, y, max(set(v), key=v.count) if v else SEAT[3])
    return O

SEAT = [(226, 224, 218), (38, 38, 40), (168, 40, 34), (176, 128, 80), (58, 104, 82), (128, 130, 132), (196, 166, 122), (52, 74, 108)]      # 白・黒・赤・木・緑・灰・籐・青
def seatcol(q, w):
    """いすの色を、足元の地面の明るさでそろえて、よくある色のどれかに"""
    c = np.float64(even_(np.c_[q[:, :22], q[:, 22:]], w)[:3]); L = lambda v: (lambda v: np.array([v.mean(), 1.5 * (v[0] - v[1]), 1.5 * (v[1] - v[2])]))(np.float64(v)); return min(SEAT, key=lambda s: ((L(s) - L(c)) * (.55, 1., 1.)) @ ((L(s) - L(c)) * (.55, 1., 1.)))

_O = []
def osmx():
    """OSM の小物のうち、形を決める印つき: [x, y（L93）, 種類, 大きさか色]"""
    if not _O:
        J = json.load(open(RAW + '/vec/osm_poi.json')); J = J.get('elements') or J.get('features'); R = []
        for e in J:
            t = e.get('tags') or e.get('properties') or {}; a = t.get('amenity'); y = lambda k: t.get(k) == 'yes'
            if not ('lon' in e or e.get('geometry')): continue
            lon, lat = (e['lon'], e['lat']) if 'lon' in e else e['geometry']['coordinates'][:2]
            if a == 'bench': n = t.get('seats', ''); R.append((lon, lat, 'banc0' if t.get('backrest') == 'no' else 'bench', {1: 36, 2: 72, 3: 100, 4: 132}.get(int(n) if n.isdigit() else 3, 100)))
            elif a == 'recycling': R.append((lon, lat, 'recycling' if t.get('location') == 'underground' else 'textile' if y('recycling:clothes') and not y('recycling:glass_bottles') and not y('recycling:paper') else 'benne', (40, 88, 170) if y('recycling:paper') and not y('recycling:glass_bottles') else (58, 130, 70)))
            elif a == 'vending_machine': R.append((lon, lat, {'excrement_bags': 'canisac', 'public_transport_tickets': 'vending_machine'}.get(t.get('vending'), ''), 0))
            elif t.get('emergency') == 'fire_hydrant': R.append((lon, lat, '' if t.get('fire_hydrant:type') == 'underground' else 'fire_hydrant', 0))
        q = to_l93(np.float64([r[0] for r in R]), np.float64([r[1] for r in R])); _O.append((np.c_[q[0], q[1]], [r[2:] for r in R]))
        J = json.load(open(RAW + '/vec/city_horodateurs.json'))['features']; q = np.float64([[*c[:2], f['properties'].get('numero_horo') or 0] for f in J if f['geometry'] for c in (f['geometry']['coordinates'] if f['geometry']['type'] == 'MultiPoint' else [f['geometry']['coordinates']])]); e, n = to_l93(q[:, 0], q[:, 1]); _O.append(np.c_[e, n, q[:, 2]])
    return _O

def apply(X, Y, out, V, gz1):
    """props.py の一覧に、写真で見つけた物（ごみ箱・ベンチ・植木箱・車止め・テーブル…）を、種類を見分けて入れる。地図にあっても、写真に写らない物は外す"""
    import shapely, poles as PO, thingnet as TN, kerbs as KB
    from scipy.spatial import cKDTree
    T = merge(X, Y); th = list(TH); R, ids, D = spots(X, Y); C = np.float64([o['C'][:2] for a in (-250, 0, 250) for b in (-250, 0, 250) for o in rawf(X + a, Y + b)]).reshape(-1, 2) + (E0, N0); (OP, OT), HO = osmx(); OK = cKDTree(OP)
    FT = [shapely.make_valid(shapely.Polygon(p)) for p in PO.foot(X, Y)]; U = shapely.STRtree(FT); I = out['item']; new = []; P2 = lambda q: (float(q[1]), float(q[2])); far = lambda x, y, L, r: all((x - a) ** 2 + (y - b) ** 2 > r * r for a, b in L); inn = lambda x, y: X <= x < X + 250 and Y <= y < Y + 250
    def wall(x, y):                                                                          # いちばん近い壁: 距離、外向き、壁にそった向き
        q = shapely.Point(x, y)
        if not FT: return 99., None, None
        f = FT[int(U.nearest(q))]; b = f.boundary; l = b.project(q) if b.geom_type == 'LineString' else None
        if l is None: b = min(getattr(b, 'geoms', [b]), key=lambda e: e.distance(q)); l = b.project(q)
        p, a, c = b.interpolate(l), b.interpolate(max(0, l - .4)), b.interpolate(min(b.length, l + .4)); d = float(f.distance(q)); n = np.float64([x - p.x, y - p.y]); n = n / max(np.hypot(*n), 1e-6); return (d if d > 0 else -float(b.distance(q))), (n if d > 0 else -n), math.atan2(c.y - a.y, c.x - a.x)
    def seen(x, y, r=8.): d = np.hypot(C[:, 0] - x, C[:, 1] - y); i = np.nonzero((d > 2.4) & (d < r))[0]; return 0 if V is None or not len(i) else int((~V.scene.blocked(np.c_[C[i] - (E0, N0), np.full(len(i), gz1(x, y) - H0 + 2.1)], np.repeat([[x - E0, y - N0, gz1(x, y) - H0 + .9]], len(i), 0), eps=.5)).sum())
    def raw(g, x, y, r, s=.16): return bool(((R[:, 0] == NAMES.index(g)) & (np.hypot(R[:, 1] + E0 - x, R[:, 2] + N0 - y) < r) & (R[:, 6] > s)).any())
    cl = KB.classes(X, Y); at = lambda x, y: (min(999, max(0, int((Y + 250 - y) * 4))), min(999, max(0, int((x - X) * 4)))); cls = lambda x, y: 0 if cl is None else int(cl[at(x, y)]); dk = None if cl is None else cv2.distanceTransform((cl != 1).astype(np.uint8), cv2.DIST_L2, 5) / 4
    def road(x, y):                                                                          # 車道から離れる向き
        if dk is None: return None
        i, j = at(x, y); i, j = min(997, max(2, i)), min(997, max(2, j)); g = np.float64([dk[i, j + 2] - dk[i, j - 2], dk[i - 2, j] - dk[i + 2, j]]); return g / np.hypot(*g) if np.hypot(*g) > .1 and dk[i, j] < 12 else None
    def side(x, y, m):                                                                       # 車道の上や端にある地図の点を、歩道へ m m 入った所へ
        if dk is None or not inn(x, y): return x, y
        i, j = at(x, y)
        if dk[i, j] >= m: return x, y
        y0, x0 = max(0, i - 26), max(0, j - 26); q = np.argwhere(dk[y0:i + 27, x0:j + 27] >= m)
        if not len(q): return x, y
        e = q[np.argmin(((q + (y0, x0) - (i, j)) ** 2).sum(1))] + (y0, x0); return X + (e[1] + .5) / 4, Y + 250 - (e[0] + .5) / 4
    put = lambda k, x, y, d, s=(100, 100, 100), c=(): new.append([k, round(x, 2), round(y, 2), round(gz1(x, y), 2), round(float(d)) % 360, *[round(float(v) / 100, 2) for v in s], *[round(float(v) / 100, 2) for v in c]]); deg = lambda n: 90 - math.degrees(math.atan2(n[1], n[0])); shr = []; got = {}; Q = []
    # ---- 種類を見分ける
    for o in T:
        if o[0] not in TN.GN or not inn(o[1], o[2]): continue
        v = [q for q in o[11] if q[4] < len(th) and th[q[4]]]
        if not v: continue
        p = TN.predict([th[q[4]] for q in v], np.stack([TN.feat(o[0], q[5], q[1]) for q in v]), [q[3] for q in v]); k = int(p.argmax()); c = TN.LET[k]; ev = o[6] * (1. if o[7] > 1 else .8)
        if c != 'x' and p[k] > (.42 if o[7] > 1 else .55) and (ev > .5 or p[k] > .8): Q.append((float(p[k] * min(ev, 2.5)), c, o))
    keep = []
    for sc, c, o in sorted(Q, key=lambda q: -q[0]):                                          # 同じ所に重なった物は、確かな方だけ
        r = lambda a, b: .45 if {a, b} <= set('ht') else .42 if a == b == 's' else .75 if a in 'gc' or b in 'gc' else .55
        if all(math.hypot(o[1] - q[1], o[2] - q[2]) > r(c, e) for _, e, q in keep): keep.append((sc, c, o))
    json.dump([[c, round(sc, 2), *o[:11]] for sc, c, o in keep], open(f'{OUT}/thing/{X}_{Y}.json', 'w'))
    for sc, c, (g, x, y, z, h, w, s, n, wd, dd, col, vs) in keep:
        d, nv, al = wall(x, y)
        if d < -.7: continue
        m = .25 if c in 'bshyk' else .33
        if d < m and nv is not None: x, y = x + nv[0] * (m - d), y + nv[1] * (m - d); d = m
        u, b = np.float64(col[:3]), np.float64(col[3:]); f = nv if nv is not None and d < 3 else None; rd = road(x, y); L = got.setdefault(c, []); fr = f if f is not None else -rd if rd is not None else np.float64((0, -1)); gr = u[1] > 1.12 * u[0] and u[1] > 1.05 * u[2]; ye = u[0] > 1.25 * u[2] and u[1] > 1.15 * u[2]; bl = u[2] > 1.25 * u[0]; lid = (52, 112, 66) if gr or not (ye or bl) else (196, 168, 40) if ye else (44, 78, 140); L.append((x, y))
        if c == 'b': put('waste_basket', x, y, 0)
        elif c == 'w': put('poub', x, y, deg(fr), (100, 100 * np.clip(h / 1.12, .85, 1.12), 100), lid)
        elif c == 'c': put('cont', x, y, deg(fr), (100, 100 * np.clip(h / 1.2, .82, 1.15), 100 * np.clip(w / 1.3, .75, 1.12)), lid)
        elif c == 'u': put('dome1' if w > .72 else 'colo', x, y, deg(fr))
        elif c == 'g': put('benne', x, y, deg(fr), (100, 100, 100), (40, 88, 170) if bl else (58, 130, 70))
        elif c == 'y': put('fire_hydrant', x, y, 0)
        elif c == 'm': put('post_box', x, y, deg(fr))
        elif c == 'e': put('street_cabinet', x, y, deg(fr), (100 * np.clip(w / 1.15, .4, 1.6), 100 * np.clip(h / 1.27, .5, 1.5), 100), np.clip(b, 30, 215))
        elif c == 'n':
            t, l = axis(vs, prior=al if d < 6 else None); f = np.float64([-math.sin(t), math.cos(t)]); r = nv if nv is not None and d < 3.2 else rd; f = -f if r is not None and f @ r < 0 else f; l = l if len(vs) > 1 else w; put('bench', x, y, deg(f), (100 * np.clip(l / 1.8, .36, 1.35), 100, 100))
        elif c == 'q' and far(x, y, [P2(q) for q in I if q[0] == 'cube'], 1.): t = al if al is not None and d < 6 else 0.; put('cube', x, y, 90 - math.degrees(t), (100 * np.clip(w / 1.2 / .56, .8, 1.6),) * 3)
        elif c == 'p' and h < 2.6 and w < 2.8 and cls(x, y) != 3 and far(x, y, [P2(q) for q in I if q[0] in ('ring', 'bac', 'bac2', 'seat', 'cand5')], 1.6):
            b = np.clip(b, 30, 225); b = np.float64((104, 98, 88)) if b[1] > 1.03 * b[0] and b[1] > 1.15 * b[2] else b; ro = w < .62 or wd in ('pot', 'vase'); hb = float(np.clip(.5 * h, .3, .8)); t = math.atan2(rd[1], rd[0]) + math.pi / 2 if rd is not None and (d > 2.5 or al is None) else al if al is not None and d < 5 else 0.; dp = float(np.clip(w * .45, .38, .7)); wb = float(np.clip(w * .92, .4, 2.4))
            if ro: q = float(np.clip(w * .8, .32, .9)); put('potr', x, y, 0, (100 * q, 100 * hb, 100 * q), b); shr.append([round(x, 2), round(y, 2), round(gz1(x, y) + hb - .04, 2), round(q * 1.25, 2), round(q * 1.25, 2), round(max(.2, h - hb), 2), 0])
            else: put('jard', x, y, 90 - math.degrees(t), (100 * wb, 100 * hb, 100 * dp), b); shr.append([round(x, 2), round(y, 2), round(gz1(x, y) + hb - .06, 2), round(wb * .96, 2), round(dp * 1.05, 2), round(max(.16, h - hb), 2), round(math.degrees(t))])
        elif c == 's': got.setdefault('sh', {})[(x, y)] = (h, w, (u + b) / 2)
    # ---- 短い石・金属の車止め: 同じ列の、低くて明るい色の車止めも同じ形にする
    B = got.get('s', [])
    if B:
        sh = got['sh']; me = [np.median([v[0] for v in sh.values()]), np.median([v[1] for v in sh.values()]), np.median([v[2] for v in sh.values()], 0)]; on = list(B); rest = list(out['post']); more = True
        while more:
            more = False
            for q in list(rest):
                if len(q) > 4 and q[4] > .55 and q[3] < .95 and any(math.hypot(q[0] - a, q[1] - b) < 3.6 for a, b in on): on.append((q[0], q[1])); rest.remove(q); more = True
        out['post'] = [q for q in rest if far(q[0], q[1], B, .75)]; S = []
        for x, y in B + on[len(B):]:
            if not (far(x, y, S, .8) and inn(x, y)): continue
            near = [v for k, v in sh.items() if math.hypot(k[0] - x, k[1] - y) < 14] or [me]; h = float(np.median([v[0] for v in near])); w = float(np.median([v[1] for v in near])); c = np.median([v[2] for v in near], 0); S.append((x, y)); put('borne2', x, y, 0, (100 * np.clip(w / .33, .75, 1.35), 100 * np.clip(h / .67, .75, 1.25), 100 * np.clip(w / .33, .75, 1.35)), np.clip(c, 60, 200))
    # ---- 券売機: 市の公式の位置を、写真で見えた所へ寄せる
    for x, y, hn in HO[(abs(HO[:, 0] - X - 125) < 130) & (abs(HO[:, 1] - Y - 125) < 130)]:        # hn: 機械の番号（1000 番からが黒い新型）
        k = [(q[1], q[2]) for _, c, q in keep if c == 'k'] or []; e = [q for q in k if math.hypot(q[0] - x, q[1] - y) < 5.5]; m = (R[:, 0] == NAMES.index('meter')) & (R[:, 4] > 1.4) & (R[:, 4] < 2.4) & (R[:, 5] < 1.05) & (R[:, 6] > .18) & (np.hypot(R[:, 1] + E0 - x, R[:, 2] + N0 - y) < 4.5)
        if e: x, y = min(e, key=lambda q: math.hypot(q[0] - x, q[1] - y))
        elif not m.any(): dh = np.hypot(R[:, 1] + E0 - x, R[:, 2] + N0 - y); m = (R[:, 0] == NAMES.index('meter')) & (R[:, 4] > 1.55) & (R[:, 4] < 2.3) & (R[:, 5] < .72) & (R[:, 6] > .34 + .012 * dh) & (dh < 13); m[m] = [all(math.hypot(R[i, 1] + E0 - q[0], R[i, 2] + N0 - q[1]) > 3 for q in got.get('horo', [])) for i in np.nonzero(m)[0]]      # 市の位置が 10 m ほどずれている物もある
        if e: pass
        elif m.any(): i = np.nonzero(m)[0]; i = i[np.argmax(R[i, 6])]; x, y = R[i, 1] + E0, R[i, 2] + N0
        else: x, y = side(x, y, .55)
        d, nv, al = wall(x, y)
        if d < .3 and nv is not None: x, y = x + nv[0] * (.3 - d), y + nv[1] * (.3 - d)
        rd = road(x, y); f = rd if rd is not None else nv if nv is not None else np.float64((0, -1))
        if inn(x, y) and far(x, y, got.setdefault('horo', []), 2.): got['horo'].append((x, y)); put('horo' if hn < 1000 else 'horon', x, y, deg(f if d < 1.1 or rd is None else -rd), (100, 100, 100), (132, 134, 144) if hn < 1000 else (40, 40, 43))      # 画面は、壁ぎわなら道のほう、縁石ぎわなら歩道のほうを向く
    # ---- テラス: 見つけたテーブルと、テーブルのそばにないいすの集まり
    S = terrace(X, Y, R, th, [(q[1], q[2]) for q in new if q[0] == 'bench'])
    if S:                                                                                      # 店（カフェ・レストランなど）から 22 m より離れた、3 つまでの小さな集まりは、柵や自転車などの見まちがい
        C = cafes(X, Y, 160)[:, :2]; C = C if len(C) else np.full((1, 2), 9e9); Z = np.array([q[:2] for q in S]); dc = np.array([np.hypot(*(C - z).T).min() for z in Z]); S = [q for q, z, e in zip(S, Z, dc) if e < 22 or (np.hypot(*(Z - z).T) < 12).sum() >= 4]
    for x, y, cs in S:
        d = wall(x, y)[0]
        if inn(x, y) and d > .35 and cls(x, y) != 1 and far(x, y, [P2(q) for q in new if q[0] in ('jard', 'potr', 'bench')], .8): put('table', x, y, (int(x * 10) * 7 + int(y * 10) * 13) % 360, (100, 100, 100), cs)
    # 市の許可があるのに、写真がなくて（歩行者の道など）確かめられないテラスは、店の前の壁にそって小さく並べる
    ob = [P2(q) for q in out['item'] + new] + [(q[0], q[1]) for q in out['para'] + out['lamp'] + out['post']]; tb = [P2(q) for q in new if q[0] == 'table']
    for x, y, ok in cafes(X, Y, 0):
        if not ok or not far(x, y, tb + [(q[0], q[1]) for q in out['para']], 8.) or seen(x, y, 11.) >= 2: continue
        d, nv, al = wall(x, y)
        if nv is None or abs(d) > 12: continue
        bx, by = x - nv[0] * d, y - nv[1] * d; t = np.float64((math.cos(al), math.sin(al))); c = SEAT[int(abs(x * 3 + y * 7)) % 7]; k = 0
        for v in (0, -1.75, 1.75, -3.5, 3.5):
            for u in (1.05, 2.5):
                px, py = bx + nv[0] * u + t[0] * v, by + nv[1] * u + t[1] * v
                if k < 6 and inn(px, py) and cls(px, py) == 2 and .85 < wall(px, py)[0] < 3 and far(px, py, ob, 1.25) and (dk is None or dk[at(px, py)] > .9): put('table', px, py, (k * 77 + int(x)) % 360, (100, 100, 100), c); ob.append((px, py)); tb.append((px, py)); k += 1
    for x, y, h, w, s, n, c in parasols(X, Y, gz1):                                         # 新しいパラソル（点群の 2022 年にはなかった物）
        d, nv, al = wall(x, y)
        if inn(x, y) and w < 1.25:                                                               # たたんだパラソル
            if d > .3 and all(math.hypot(q[0] - x, q[1] - y) > q[4] * .5 + .3 for q in out['para']) and cls(x, y) != 1: put('paraf', x, y, 0, (100 * np.clip(w / .55, .7, 1.5), 100 * np.clip(h / 2.55, .75, 1.25), 100 * np.clip(w / .55, .7, 1.5)), c)
        elif inn(x, y) and d > .9 and w < 5.2 and all(math.hypot(q[0] - x, q[1] - y) > max(1.9, (q[4] + w) * .42) for q in out['para']) and cls(x, y) != 1: out['para'].append([x, y, round(gz1(x, y), 2), round(math.degrees(al)) % 180 if al is not None else 0, round(min(w, d * 2.1, 4.2), 2), round(min(w, d * 2.1, 4.2), 2), round(float(np.clip(h - .1, 2.1, 3.2)), 2), c])
    # ---- 地図の物: 写真で見つけた物があれば置きかえ、写るはずなのに見つからなければ外す。形は地図の印で決める
    rep = dict(waste_basket=('bin', 4., 'bwu', .4), bench=('bench', 3., 'n', .5), fire_hydrant=('hydrant', 3.5, 'y', .3), recycling=('bin', 6., 'gu', 1.), vending_machine=('meter', 3., '', .5), post_box=('box', 3., 'm', .35)); J = []
    for q in I:
        if q[0] not in rep: J.append(q); continue
        g, r, cs, m = rep[q[0]]; x, y = P2(q); k, v = q[0], 100; e, i = OK.query((x, y))
        if e < .1 and q[0] not in ('waste_basket', 'post_box'): k, v = OT[i]
        if not k or not far(x, y, [p for c in cs for p in got.get(c, [])], r): continue
        if q[0] not in ('post_box', 'fire_hydrant') and k != 'canisac' and seen(x, y) >= 4 and not raw(g, x, y, 3.5): continue
        x, y = side(x, y, m); a = q[4]; z = round(gz1(x, y), 2) if inn(x, y) else q[3]; J.append([k, round(x, 2), round(y, 2), z, a, *([round(v / 100, 2), 1., 1.] if k in ('bench', 'banc0') else [1., 1., 1., *[round(c / 100, 2) for c in v]] if k == 'benne' else [])])
    out['item'] = J + new; out['shrub'] = shr; return out

if __name__ == '__main__':
    op, n = sys.argv[1], int(sys.argv[2]); A = [tuple(map(int, a.split(','))) for a in sys.argv[3:]]; f = dict(sweep=sweep, zoom=zoom, merge=lambda a: json.dump(merge(*a), open(f'{OUT}/thing/{a[0]}_{a[1]}.json', 'w')))[op]
    if n < 2: [f(a) for a in A]
    else:
        from multiprocessing import Pool
        with Pool(n, maxtasksperchild=2) as p: list(p.imap_unordered(f, A))
