"""360° 写真に写っている、駐車場所の車を足す（並木の下の車は、航空写真にも点群の屋根の形にも写らない）。
things.py sweep が残した「車」の枠 → 足元の見下ろし角と左右の幅から、車の大きさの四角を地面に合わせる → 市の公式の駐車場所（1 台以上の線）か駐車場の上にあって、
まだ車のない所だけに置く。公式の台数はこえない。日付ごとにまとめ、新しい日の車から先に置く。
使い方: python3 parked.py X,Y …（見つけた数）、add(X, Y, out, gz1) を props.py から呼ぶ"""
import sys, os, json, math, pickle
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import numpy as np, shapely, shapely.affinity
from common import *
_C = {}

def _lines():
    G, N = [], []
    for f in json.load(open(RAW + '/vec/city_stationnement-sur-voierie.json'))['features']:
        n = f['properties'].get('nb_voitures') or 0
        if not f['geometry'] or n <= 0: continue
        L = []
        for c in f['geometry']['coordinates']:
            a = np.float64(c)[:, :2]
            if len(a) > 1: x, y = to_l93(a[:, 0], a[:, 1]); L.append(np.c_[x, y])
        if L: G.append(L); N.append(int(n))
    return G, N

def lines():
    """公式の駐車の線（L93 の m）と台数"""
    if 'l' not in _C:
        G, N = kept('parklines.pkl', _lines); g = [shapely.MultiLineString(L) for L in G]; _C['l'] = (g, np.array(N), shapely.STRtree(g))
    return _C['l']

def near(x, y, r=4.5):
    """(x, y) から r m 以内の公式の線の番号（近い順）"""
    g, N, T = lines(); p = shapely.Point(x, y); i = T.query(p, predicate='dwithin', distance=r); return sorted(i, key=lambda k: g[k].distance(p))

def tangent(k, x, y):
    """線 k の、(x, y) にいちばん近い所の向き (rad)"""
    g = lines()[0][k]; p = shapely.Point(x, y); q = min(g.geoms, key=lambda s: s.distance(p)); s = q.project(p); a, b = q.interpolate(max(0, s - 1.5)), q.interpolate(min(q.length, s + 1.5)); return math.atan2(b.y - a.y, b.x - a.x)

def roaddir(x, y):
    import props as PRP
    if 'r' not in _C: from scipy.spatial import cKDTree; R = PRP.roads(); _C['r'] = (R, cKDTree(R[:, :2]))
    R, T = _C['r']; return float(R[T.query((x, y))[1], 2])

def rect(x, y, a, l, w):
    c, s = math.cos(a), math.sin(a); return np.array([[x + u * c - v * s, y + u * s + v * c] for u, v in ((-l / 2, -w / 2), (l / 2, -w / 2), (l / 2, w / 2), (-l / 2, w / 2))])

def fit(C, a0, a1, D, th, l, w):
    """写真の位置 C (x, y) から、左右の端の向き a0 < a1（数学の角）、足元までの距離 D に見える車（向き th、長さ l、幅 w）の中心と、左右の幅の食いちがい"""
    m = (a0 + a1) / 2; r = D + (l * abs(math.cos(m - th)) + w * abs(math.sin(m - th))) / 2 * .9; x, y = C[0] + r * math.cos(m), C[1] + r * math.sin(m)
    for _ in range(9):
        P = rect(x, y, th, l, w) - C; t = (np.arctan2(P[:, 1], P[:, 0]) - m + np.pi) % (2 * np.pi) - np.pi; dn = shapely.Polygon(rect(x, y, th, l - 1.1, w)).distance(shapely.Point(C)); da = (t.max() + t.min()) / 2; r = math.hypot(x - C[0], y - C[1]); b = math.atan2(y - C[1], x - C[0]) - da; r = max(1., r + D - dn); x, y = C[0] + r * math.cos(b), C[1] + r * math.sin(b)
    P = rect(x, y, th, l, w) - C; t = (np.arctan2(P[:, 1], P[:, 0]) - m + np.pi) % (2 * np.pi) - np.pi; return x, y, float((t.max() - t.min()) / max(a1 - a0, 1e-3))

def boxes(X, Y, G, m=16):
    """この升とまわり m m の写真の「車」の枠 [日付, 種類, C (3,), 左の向き, 右の向き, 足元までの距離, 足元の点, 上の高さ, 点数, 色, 言葉]"""
    import things as TG; g = TG.NAMES.index('car'); R = []
    for i in (-250, 0, 250):
        for j in (-250, 0, 250):
            f = f'{OUT}/thing/raw/{X + i}_{Y + j}.json'
            if not os.path.exists(f): continue
            for o in json.load(open(f)):
                C = np.array(o['C'])
                if not (X - m < C[0] + E0 < X + 250 + m and Y - m < C[1] + N0 < Y + 250 + m): continue
                for d in o['d']:
                    if d[1] != g or d[0] < .30 or int(d[4]) & 7: continue
                    b = np.array(d[5:8])
                    if b[2] > -.06: continue
                    z = G(C[0] + E0, C[1] + N0) - H0; t = 0.
                    for _ in range(5): t = (z - C[2]) / b[2]; P = C + b * t; z = G(P[0] + E0, P[1] + N0) - H0
                    D = float(np.hypot(*(P[:2] - C[:2])))
                    if not 1.2 < D < 13.5: continue
                    a = [math.atan2(d[k + 1], d[k]) for k in (14, 11)]; m0 = math.atan2(b[1], b[0]); a = [(v - m0 + np.pi) % (2 * np.pi) - np.pi for v in a]; lo, hi = min(a) + m0, max(a) + m0
                    if not .05 < hi - lo < 1.35: continue
                    T_ = np.array(d[8:11]); R.append((o['t'], o['kd'], C, lo, hi, D, P, T_, d[0], [int(v) for v in d[20:23]][::-1], int(d[2])))
    return R

OFF = {0: (0, -7, 7), 90: (90, 82, 98), 50: (50, 40, 60), -50: (-50, -40, -60)}                 # 止め方: 線に沿う・直角・斜め（右と左）
def part(k, x, y):
    g = lines()[0][k].geoms; p = shapely.Point(x, y); return min(range(len(g)), key=lambda i: g[i].distance(p))

def way(k, i, Q, cars, say=False):
    """線 k の i 番目の部分の止め方ごとの減点。もう分かっている車の向き、写真の枠への合い方、1 台あたりの長さを合わせて決める"""
    g, N, _ = lines(); f = lambda d: (d + 90) % 180 - 90; L = g[k].geoms[i]; m = g[k].length / max(N[k], 1); v = {0: 1.2 * (m > 4.4), 90: .9 * (m < 3.), 50: .4 * (2.7 < m < 4.2) - .4, -50: .4 * (2.7 < m < 4.2) - .4}; nc = 0
    for c in cars:
        if c[9] in (3, 4) and L.distance(shapely.Point(c[0], c[1])) < 4.2: d = f(c[3] - math.degrees(tangent(k, c[0], c[1]))); v[min(OFF, key=lambda o: abs(f(d - o)))] += 1.5; nc += 1
    for e, w in Q:
        z = {o: math.exp(-min(q, .5) / .07) + .04 for o, q in e.items()}; t = sum(z.values())
        for o in OFF: v[o] += w * math.log(z[o] / t * 4)
    b = max(v.values()); r = {o: min(.2, .035 * (b - v[o])) for o in OFF}
    if say: print('  線', k, i, 'm/台 %.1f' % m, '車', nc, '枠', len(Q), {o: round(q, 1) for o, q in v.items()})
    return r

def find(X, Y, G, dbg=None, cars=()):
    """車の候補（1 台 = 1 日の 1 か所）: dict(x, y（L93）, a, l, w, h, col, n, s, day, k 公式の線)"""
    import props as PRP; Q = []; LT = [g for g in PRP.lots() if g.distance(shapely.Point(X + 125, Y + 125)) < 200]
    BX = []
    for b in boxes(X, Y, G):
        t, kd, C, lo, hi, D, P, T_, s, col, wd = b; c = C[:2] + [E0, N0]; m = (lo + hi) / 2; q = c + (D + 1.6) * np.array([math.cos(m), math.sin(m)]); k = near(*q, 5.5); lot = next((g for g in LT if g.contains(shapely.Point(*q))), None)
        if not k and lot is None: continue
        th = tangent(k[0], *q) if k else roaddir(*q); F_ = {}
        for off, A_ in OFF.items():
            for da in A_:
                a = th + math.radians(da)
                for l, w, p2 in ((4.25, 1.8, 0), (4.75, 1.9, .03), (3.7, 1.7, .03), (5.4, 2., .06)):
                    x, y, r = fit(c, lo, hi, D, a, l, w); e = abs(math.log(max(r, .05))) + p2 + .015 * (da != off)
                    if off not in F_ or e < F_[off][0]: F_[off] = (e, x, y, a, l, w)
        BX.append((b, c, (k[0], part(k[0], *q)) if k else None, F_))
    by = {}
    for b, c, k, F_ in BX: by.setdefault(k, []).append(({o: v[0] for o, v in F_.items()}, min(1., b[8] * 1.4) / (1 + (b[5] / 6) ** 2)))
    pen = {k: way(*k, v, cars, dbg is not None) if k else {0: 0, 90: .02, 50: .06, -50: .06} for k, v in by.items()}
    for (t, kd, C, lo, hi, D, P, T_, s, col, wd), c, k, F_ in BX:
        off = min(OFF, key=lambda o: F_[o][0] + pen[k][o]); e, x, y, a, l, w = F_[off]; k = [k[0]] if k else []
        if e > .22 or k and lines()[0][k[0]].distance(shapely.Point(x, y)) > 4.: continue
        rr = math.hypot(x - c[0], y - c[1]); h = C[2] + T_[2] / max(np.hypot(*T_[:2]), 1e-6) * (rr - .2) - (G(x, y) - H0)
        if not 1.0 < h < 3.4: continue
        Q.append(dict(x=x, y=y, a=a, l=l, w=w, h=h, col=col, s=s, D=D, day=t, kd=kd, off=off, e=e, k=k[0] if k else -1))
    # 同じ日・同じ所のものをまとめる
    O = []; Q.sort(key=lambda q: q['D'] / max(q['s'], .2))
    for q in Q:
        o = next((o for o in O if o['day'] == q['day'] and math.hypot(o['x'] - q['x'], o['y'] - q['y']) < (1.25 if abs(o['off']) > 30 else 1.7)), None); wt = q['s'] / (1 + (q['D'] / 5) ** 2)
        if o is None: O.append(dict(q, W=wt, n=1, S=q['s'], hs=[q['h']], cs=[(wt, q['col'])])); continue
        W = o['W'] + wt; o['x'] += (q['x'] - o['x']) * wt / W; o['y'] += (q['y'] - o['y']) * wt / W; o['W'] = W; o['n'] += 1; o['S'] += q['s']; o['hs'].append(q['h']); o['cs'].append((wt, q['col']))
    for o in O: o['h'] = float(np.median(o['hs'])); o['col'] = max(o['cs'])[1]
    if dbg is not None: dbg += Q
    return O

def add(X, Y, out, G, trees=(), say=False):
    """out['car'] に足す。印 5"""
    import tracks as TK; g, N, T = lines(); have = [(c[0], c[1], shapely.Polygon(rect(c[0], c[1], math.radians(c[3]), c[4], c[5]).tolist())) for c in out['car']]; cnt = {}
    for x, y, _ in have:
        for k in near(x, y)[:1]: cnt[k] = cnt.get(k, 0) + 1
    TR_ = [shapely.Point(q[1], q[2]).buffer(max(.18, q[5] / 200)) for q in trees if q[0] != 7 and q[4] > 3.5]; PS = [shapely.Point(p[0], p[1]).buffer(.12) for p in out.get('post', [])] + [shapely.Point(p[0], p[1]).buffer(.12) for p in out.get('lamp', []) if p[6] not in (1, 5)]; ob = shapely.STRtree(TR_ + PS); OB = TR_ + PS; bl = shapely.STRtree(foot(X, Y)); n = 0; why = {}
    for o in sorted(find(X, Y, G, None, out['car']), key=lambda o: (o['kd'] != 'X', [-ord(c) for c in o['day']], -o['W'])):
        w_ = lambda s: why.__setitem__(s, why.get(s, 0) + 1)
        if not (X <= o['x'] < X + 250 and Y <= o['y'] < Y + 250): continue
        if o['S'] < .45: w_('弱い'); continue
        if o['k'] >= 0 and cnt.get(o['k'], 0) >= N[o['k']]: w_('満車'); continue
        ok = None
        for sh in (0, .4, -.4, .8, -.8):                                                    # 木や杭に当たるなら、前後に少しずらす
            x, y = o['x'] + sh * math.cos(o['a']), o['y'] + sh * math.sin(o['a']); p = shapely.Polygon(rect(x, y, o['a'], o['l'], o['w'])); q = p.buffer(-.12)
            if any(q.intersects(h) and q.intersection(h).area > .25 for _, _, h in have if abs(_ - y) < 12): ok = '重なる'; continue
            if any(q.intersects(OB[i]) for i in ob.query(q)): ok = '木・杭'; continue
            if len(bl.query(p.buffer(-.3), predicate='intersects')): ok = '建物'; continue
            ok = None; break
        if ok: w_(ok); continue
        if TK.hits(x, y, math.degrees(o['a']), o['l'], o['w']) > 0: w_('撮影車の道'); continue
        z = G(x, y); c, s = math.cos(o['a']), math.sin(o['a']); f = TK.front(x, y, math.degrees(o['a'])); a = o['a'] + (math.pi if f < 0 else 0); c, s = math.cos(a), math.sin(a); sl = (G(x + c * 1.4, y + s * 1.4) - G(x - c * 1.4, y - s * 1.4)) / 2.8
        out['car'].append([round(x, 2), round(y, 2), round(float(z), 2), round(math.degrees(a) % 360, 1), round(o['l'], 2), round(o['w'], 2), round(float(np.clip(o['h'], 1.38, 2.7)), 2), o['col'], 0, 5, round(float(np.clip(sl, -.2, .2)), 3)]); have.append((x, y, p)); n += 1
        if o['k'] >= 0: cnt[o['k']] = cnt.get(o['k'], 0) + 1
    if say: print(X, Y, 'added', n, 'why not', why)
    return n

def foot(X, Y, m=6):
    import props as PRP, pickle; R = []
    for i in (-250, 0, 250):
        for j in (-250, 0, 250):
            f = f'{OUT}/bld/{X + i}_{Y + j}.pkl'
            if os.path.exists(f): R += [g for g in (shapely.from_wkb(r['poly']) for r in pickle.load(open(f, 'rb')) if r['id'] != -1) if g.intersects(shapely.box(X - m, Y - m, X + 250 + m, Y + 250 + m))]
    return R

if __name__ == '__main__':
    import props as PRP
    for a in sys.argv[1:]:
        X, Y = map(int, a.split(',')); P = json.load(open(f'{OUT}/prop/{X}_{Y}.json')); J = json.load(open(f'{OUT}/tree/{X}_{Y}.json')); n0 = len(P['car']); add(X, Y, P, PRP.ground(X, Y), J, True); print(n0, '->', len(P['car'])); json.dump(P['car'], open(f'{OUT}/log/parked_{X}_{Y}.json', 'w'))
