"""地下鉄の入口: 花こう岩の低い壁に囲まれた階段・エスカレーターの穴と、「M」の標柱。
点群・5 cm 航空写真・360° 写真から、1 か所ずつ測った（半径 2.5 km）。

座標: 点 = c + s·e + w·n。e = 下りる向き（東から左まわりに a 度）、n = 下りる人から見て左。高さは、まわりの道の面から。
w = 壁の内がわの面（右 … 左）、s0 = 壁の始まり（左, 右）、end = 奥の壁の内・外の面、
v = 通り道 [(種類 m 階段 / e エスカレーター, w0, w1, 下り始め, (踊り場))]、tot = 標柱の中心、h = 壁の高さ、
st = 作り: A ベージュの花こう岩 + 鋼の手すり / K 外がわが灰色の小さい石 / V 低い石 + ガラスの手すり"""
import math, os, json, numpy as np, shapely, shapely.geometry as sg
from common import *
HERE = os.path.dirname(os.path.abspath(__file__)); TH, FOND = .36, -6.8                                                                          # 壁の厚さ、穴の底
def _q(c, a, w, s0, end, v, tot=None, h=.88, st='A', ic='', carte=0, bloc=()): return dict(c=np.float64(c), a=math.radians(a), w=w, s0=s0 if isinstance(s0, tuple) else (s0, s0), end=end, v=[(q + (None,))[:5] if len(q) < 5 else q for q in v], tot=tot, h=h, st=st, ic=ic, carte=carte, bloc=bloc)
T = dict(
    cyp1=_q((-661.85, -99.70), -167.5, (-1.10, 1.14), -5.6, (.83, 1.28), [('m', -1.10, 1.14, -4.8, (-.8, .1))], (1.0, .09), .87, ic='cyp'),
    cyp2=_q((-669.40, -65.25), -167.7, (-1.62, .69), -5.3, (1.20, 1.69), [('m', -1.62, .69, -4.3, (-.5, .4))], (1.38, -.46), .92, ic='cyp'),
    cyp3=_q((-724.50, -72.60), -12.3, (-1.15, 1.70), -6.2, (-.76, -.20), [('m', -1.15, 1.70, -5.2)], (-.42, .17), .87, ic='cyp'),
    com1=_q((-319.95, 1329.35), 24, (-1.17, 1.20), -4.1, (2.35, 2.75), [('m', -1.17, 1.20, -3.2)], (2.52, 0.), .82, ic='com'),
    com2=_q((-284.40, 1344.05), -160, (-.66, .86), -3.7, (3.86, 4.28), [('m', -.66, .86, -2.8)], (4.10, .17), .84, ic='com'),
    esq1=_q((341.40, 153.55), -176.4, (-2.28, 2.10), -4.83, (3.90, 4.28), [('e', -2.0, -.6, -3.0), ('m', -.30, 2.10, -2.6)], (4.12, -.22), .82, ic='esq'),
    esq2=_q((339.90, 173.60), -175.3, (-2.24, 2.14), -4.95, (3.88, 4.24), [('e', .50, 1.95, -3.05), ('m', -2.24, .10, -2.6)], (4.08, .35), .82, ic='esq'),
    pal1=_q((377.85, -755.85), 105.4, (-3.14, 2.90), (-6.86, -5.53), (2.94, 3.31), [('e', 1.40, 2.60, -5.1), ('e', -.25, .75, -5.1), ('m', -3.10, -.73, -4.9)], (3.13, .03), .92, ic='pal'),
    pal2=_q((348.75, -735.90), -83.9, (-1.83, 1.88), (-5.5, -6.6), (2.55, 2.90), [('m', .24, 1.88, -5.5), ('e', -1.74, -.19, -5.55)], (2.76, .02), 1.0, ic='pal'),
    car1=_q((442.95, -151.10), 93.6, (-1.24, 1.09), -3.6, (3.24, 3.62), [('m', -1.24, 1.09, -2.6)], (3.45, .23), .82, ic='car'),
    car2=_q((441.80, -116.20), -86.1, (-1.82, 1.61), -6.14, (4.61, 5.02), [('e', .15, 1.50, -3.7), ('e', -1.60, -.15, -3.7)], (4.86, -.19), .90, ic='car'),
    jda1=_q((467.75, 1080.40), 127, (-1.22, 1.00), -4.5, (2.12, 2.55), [('m', -1.22, 1.00, -3.7)], (2.33, -.08), .82, ic='jda'),
    jda2=_q((458.00, 1094.10), -54, (-1.43, 1.00), -6.0, (.90, 1.30), [('m', -1.43, 1.00, -5.1)], (1.10, -.2), .84, ic='jda'),
    mic1=_q((557.10, -1438.00), 104.7, (-.87, 1.06), -5.0, (1.55, 2.00), [('m', -.87, 1.06, -4.2)], (1.74, .10), .90, ic='mic'),
    mic2=_q((562.90, -1406.90), -74.7, (-2.07, 1.90), (-3.78, -5.76), (4.25, 4.70), [('m', -.12, 1.90, -3.4), ('e', -2.05, -.84, -4.0)], (4.52, -.20), .88, ic='mic', bloc=((-3.6, -.9, -.84, -.16, .82),)),
    jja1=_q((704.20, 740.90), 42.7, (-3.62, .52), (-7.2, -5.9), (4.14, 4.45), [('e', -1.0, .50, -6.2), ('m', -3.62, -1.1, -5.9, (-.8, -.35))], None, .61, 'V', ic='jj'),
    jja2=_q((709.70, 733.60), 42.1, (-2.00, 2.36), (-5.25, -6.45), (4.88, 5.22), [('m', .24, 2.36, -5.2, (.1, .4)), ('e', -1.95, -.28, -5.5)], None, .61, 'V', ic='jj'),
    jjb1=_q((740.05, 795.20), 41.5, (-2.12, 2.28), (-7.4, -6.4), (5.00, 5.31), [('e', .72, 2.20, -6.5), ('m', -2.12, .17, -6.0, (-1.6, -1.15))], (5.12, .03), .84, 'K', ic='jj'),
    jjc1=_q((765.75, 759.75), 41.1, (.07, 2.21), -4.8, (4.80, 5.17), [('m', .07, 2.21, -3.6, (1.5, 1.95))], (4.98, 1.10), 1.11, 'K', ic='jj'),
    ver1=_q((997.55, 176.10), -86.6, (-3.24, 2.71), (-4.5, -6.76), (3.10, 3.45), [('m', .69, 2.71, -4.0), ('e', -1.07, 0., -4.2), ('e', -3.0, -1.76, -4.2)], (3.30, -.30), .87, ic='ver', bloc=((-4.55, -2.6, -.02, .69, .82), (-4.55, -2.6, -1.78, -1.05, .82))),
    can1=_q((-459.00, 1846.10), 34.3, (-2.00, 3.52), -7.4, (2.55, 3.07), [('e', 2.05, 3.30, -6.15), ('m', .07, 1.80, -6.0), ('e', -1.83, -.45, -6.15)], (2.74, .70), .91, ic='can', carte=1),
    can2=_q((-383.60, 1814.35), -153.1, (-1.48, 1.55), -3.74, (2.90, 3.38), [('m', -1.48, 1.55, -2.55)], (3.16, .03), .82, ic='can', carte=1),
    min1=_q((-270.30, 2390.70), 101.8, (-.72, 1.05), -4.0, (2.64, 3.07), [('m', -.72, 1.05, -3.2)], (2.82, .12), .93, ic='min', carte=1),
    min2=_q((-276.60, 2417.20), -77.2, (-.69, .98), -6.24, (3.24, 3.59), [('e', -.60, .90, -4.1)], (3.43, .15), .87, ic='min', carte=1),
    min3=_q((-302.80, 2408.05), 16.6, (-.88, .72), -4.2, (2.47, 2.83), [('m', -.88, .72, -3.3)], (2.65, -.08), .83, ic='min', carte=1),
    pat1=_q((-1363.00, -219.20), -88.3, (-2.20, 1.90), -7.0, (2.10, 2.47), [('m', -.05, 1.90, -4.6), ('e', -2.10, -.30, -5.0)], (2.28, -.1), .88, ic='pat', carte=1),
    pat2=_q((-1352.30, -263.40), 112.7, (-2.45, 3.14), -8.6, (.73, 1.14), [('e', 1.80, 3.10, -6.2), ('e', .14, 1.37, -6.2), ('m', -2.45, -.50, -7.8)], (.92, .60), .91, ic='pat', carte=1))
NOM = dict(esq=(('ESQUIROL',), 'A'), cyp=(('SAINT CYPRIEN', 'RÉPUBLIQUE'), 'A'), com=(('COMPANS', 'CAFFARELLI'), 'B'), pal=(('PALAIS', 'DE JUSTICE'), 'B'), car=(('CARMES',), 'B'), mic=(('SAINT MICHEL', 'MARCEL LANGER'), 'B'), jj=(('JEAN JAURÈS',), 'A-B'), ver=(('FRANÇOIS', 'VERDIER'), 'B'),
           can=(('CANAL DU MIDI',), 'B'), min=(('MINIMES', 'CLAUDE NOUGARO'), 'B'), jda=(("JEANNE D'ARC",), 'B'), pat=(("PATTE D'OIE",), 'A'), cap=(('CAPITOLE',), 'A'))

# ---- 座標
def xy(q, s, w): c, d = math.cos(q['a']), math.sin(q['a']); return q['c'][0] + s * c - w * d, q['c'][1] + s * d + w * c
def sw(q, x, y): c, d = math.cos(q['a']), math.sin(q['a']); x, y = x - q['c'][0], y - q['c'][1]; return x * c + y * d, -x * d + y * c
def debut(q): return min(l[3] + (.55 if l[0] == 'e' else 0) for l in q['v'])                                                # 穴の始まり
def rect(q, m=0., s0=None): a, b = (min(q['s0']) if s0 is None else s0) - m, q['end'][1] + m; r, l = q['w'][0] - TH - m, q['w'][1] + TH + m; return sg.Polygon([xy(q, a, r), xy(q, b, r), xy(q, b, l), xy(q, a, l)])
_R = {}
def near(x0, y0, x1, y1, m=2.):
    """範囲（原点からの m）にかかる入口"""
    if not _R: _R.update({k: rect(q).bounds for k, q in T.items()})
    return [T[k] for k, b in _R.items() if b[0] < x1 + m and b[2] > x0 - m and b[1] < y1 + m and b[3] > y0 - m]
def plan(q):
    """まわりの道の面（z = p0 + p1 s + p2 w、原点からの高さ）。点群の地面から、穴のまわり 1〜3.6 m の輪で"""
    if 'p' in q: return q['p']
    X, Y = q['c'][0] + E0, q['c'][1] + N0; m = 14; x0, y0 = math.floor(X - m), math.floor(Y - m); g = ras_window('gnd', x0, y0, x0 + 2 * m, y0 + 2 * m); H, W = g.shape; x, y = np.meshgrid(x0 - E0 + (np.arange(W) + .5) * .5, y0 + 2 * m - N0 - (np.arange(H) + .5) * .5); s, w = sw(q, x, y); a, b = min(q['s0']), q['end'][1]; r, l = q['w'][0] - TH, q['w'][1] + TH
    d = np.maximum(np.maximum(a - s, s - b), np.maximum(r - w, w - l)); k = np.isfinite(g) & (d > .9) & (d < 3.6); s, w, z = s[k], w[k], g[k] - H0; ok = np.abs(z - np.median(z)) < .45
    for _ in range(6): A = np.c_[np.ones(ok.sum()), s[ok], w[ok]]; p = np.linalg.lstsq(A, z[ok], rcond=None)[0]; e = z - (p[0] + p[1] * s + p[2] * w); ok = np.abs(e) < max(.05, 1.6 * np.median(np.abs(e[ok])))
    q['p'] = p; q['rms'] = float(np.std(e[ok])); q['n'] = int(ok.sum()); return p
def sol(q, s, w): p = plan(q); return p[0] + p[1] * s + p[2] * w

# ---- 地面
def level(g, x0, y1, res=.5):
    """点群の地面 g（標高、行 0 = 北）から、階段が作ったくぼみを消して、まわりの道の面にする"""
    H, W = g.shape; Q = near(x0, y1 - H * res, x0 + W * res, y1)
    if not Q: return g
    X, Y = np.meshgrid(x0 + (np.arange(W) + .5) * res, y1 - (np.arange(H) + .5) * res); g = g.copy()
    for q in Q:
        s, w = sw(q, X, Y); d = np.maximum(np.maximum(min(q['s0']) - s, s - q['end'][1]), np.maximum(q['w'][0] - TH - w, w - q['w'][1] - TH)); k = np.clip((1.9 - d) / 1.1, 0, 1); g = (g * (1 - k) + (sol(q, s, w) + H0) * k).astype(np.float32) if (k > 0).any() else g
    return g
def sink(x, y, z):
    """穴の中の地面を、底まで下げる"""
    for q in near(np.min(x), np.min(y), np.max(x), np.max(y)): s, w = sw(q, x, y); a = debut(q); z = np.where((s > a) & (s < q['end'][0] + .1) & (w > q['w'][0] - .1) & (w < q['w'][1] + .1), sol(q, s, w) + FOND, z)
    return z
def breaks(O, TS):
    """穴のふち（縁石と同じ書式の段差の線。[点, 外向き, 下の高さ, 上の高さ]、タイルの中の座標）"""
    R = []
    for q in near(O[0], O[1], O[0] + TS, O[1] + TS):
        a, b, r, l = debut(q), q['end'][0] + .12, q['w'][0] - .11, q['w'][1] + .11; m = (r + l) / 2; C = [(a, m), (a, r), (b, r), (b, l), (a, l), (a, m)]; M_ = [(-1, 0), (0, -1), (1, 0), (0, 1), (-1, 0)]; P, N = [], []
        for i in range(5):
            n = max(2, int(math.hypot(C[i + 1][0] - C[i][0], C[i + 1][1] - C[i][1]) / .5)); t = np.linspace(0, 1, n + 1)[(0 if i == 0 else 1):]; P += [(C[i][0] + (C[i + 1][0] - C[i][0]) * u, C[i][1] + (C[i + 1][1] - C[i][1]) * u) for u in t]; N += [M_[i]] * len(t)
            if i < 4: N[-1] = (M_[i][0] + M_[i + 1][0], M_[i][1] + M_[i + 1][1])
        P, N = np.float64(P), np.float64(N); x, y = xy(q, P[:, 0], P[:, 1]); c, d = math.cos(q['a']), math.sin(q['a']); L = np.c_[x - O[0], y - O[1]]; V = np.c_[N[:, 0] * c - N[:, 1] * d, N[:, 0] * d + N[:, 1] * c]; zh = sol(q, P[:, 0], P[:, 1])
        i = 0; inn = (L >= 0).all(1) & (L <= TS).all(1)
        while i < len(L):                                                                      # タイルの縁を横切る所で切る
            if not inn[i]: i += 1; continue
            j = i
            while j + 1 < len(L) and inn[j + 1]: j += 1
            Q_, V_, Z_ = L[i:j + 1], V[i:j + 1], zh[i:j + 1]
            for e, o in ((0, i - 1), (1, j + 1)):
                if 0 <= o < len(L):
                    p, u = (L[i], L[o]) if e == 0 else (L[j], L[o]); t = min(((0. if u[k] < 0 else TS) - p[k]) / (u[k] - p[k]) for k in (0, 1) if u[k] < 0 or u[k] > TS); c_ = np.clip(p + (u - p) * t, 0, TS)[None]; h = np.array([Z_[0 if e == 0 else -1]]); v = V[i if e == 0 else j][None]
                    if np.hypot(*(c_[0] - p)) > .03: Q_, V_, Z_ = [np.concatenate(z if e == 0 else z[::-1]) for z in ((c_, Q_), (v, V_), (h, Z_))]
                    else: Q_ = Q_.copy(); Q_[0 if e == 0 else -1] = c_[0]
            if len(Q_) > 1: R.append((Q_, V_, Z_ + FOND, Z_))
            i = j + 1
    return R
def kerb(R, O, TS):
    """入口の壁を縁石と読んだ線を外す"""
    Q = near(O[0], O[1], O[0] + TS, O[1] + TS)
    if not Q: return R
    o = []
    for P, N, zl, zh in R:
        k = np.zeros(len(P), bool)
        for q in Q: k |= dedans(q, P[:, 0] + O[0], P[:, 1] + O[1], .35)
        i = 0
        while i < len(P):
            j = i
            while j + 1 < len(P) and k[j + 1] == k[i]: j += 1
            if not k[i] and j > i: o.append((P[i:j + 1], N[i:j + 1], zl[i:j + 1], zh[i:j + 1]))
            i = j + 1
    return o
def guards(bx):
    """落ちないための線 [(x0, y0, x1, y1, 床の高さ)]: 壁の外がわと、下り口"""
    o = []
    for q in near(*bx):
        a, b, r, l = min(q['s0']), q['end'][1], q['w'][0] - TH, q['w'][1] + TH; d = debut(q) - .15; C = [(q['s0'][1], r), (b, r), (b, l), (q['s0'][0], l), (q['s0'][0], l - TH), (d, l - TH), (d, r + TH), (q['s0'][1], r + TH), (q['s0'][1], r)]
        for (s0, w0), (s1, w1) in zip(C[:-1], C[1:]):
            n = max(1, int(math.hypot(s1 - s0, w1 - w0) / 4))
            for i in range(n):
                p, u = xy(q, s0 + (s1 - s0) * i / n, w0 + (w1 - w0) * i / n), xy(q, s0 + (s1 - s0) * (i + 1) / n, w0 + (w1 - w0) * (i + 1) / n); m = (p[0] + u[0]) / 2, (p[1] + u[1]) / 2
                if bx[0] <= m[0] < bx[2] and bx[1] <= m[1] < bx[3] and p != u: o.append((*p, *u, float(sol(q, (s0 + s1) / 2, (w0 + w1) / 2))))
    return o

# ---- まちがって読んだ物を外す
def hit(r):
    """入口の壁を、点群から塀・擁壁・小さな建物と読んだ記録か"""
    if (r.get('attr') or {}).get('src') not in ('civ', 'fen', 'lid'): return False
    k = r.get('key', (E0, N0, 0)); X, Y = k[0] - E0, k[1] - N0; Q = near(X - 60, Y - 60, X + 310, Y + 310)
    if not Q: return False
    p = shapely.transform(shapely.make_valid(shapely.from_wkb(r['poly'])), lambda a: a - [E0, N0]); return any(p.intersects(z) and p.intersection(z).area > .55 * p.area for z in (rect(q, .7) for q in Q))
def wall(P):
    P = np.asarray(P, float)[:, :2]; Q = near(*P.min(0), *P.max(0))
    if not Q: return False
    l = sg.LineString(P); return any(l.intersection(rect(q, .8)).length > .55 * l.length for q in Q)
def dedans(q, x, y, m=.25): s, w = sw(q, x, y); return (s > min(q['s0']) - m) & (s < q['end'][1] + m) & (w > q['w'][0] - TH - m) & (w < q['w'][1] + TH + m)
def apply(X, Y, J):
    """穴と壁の上に置かれた小物（標柱を柱・箱と読んだ物など）を消す"""
    Q = near(X - E0, Y - N0, X + 250 - E0, Y + 250 - N0)
    if not Q: return J
    J = dict(J)
    for k, i in (('item', 1), ('post', 0), ('mast', 0), ('lamp', 0), ('para', 0), ('barr', 0), ('car', 0), ('shrub', 0)):
        if J.get(k): J[k] = [p for p in J[k] if not (isinstance(p, list) and any(dedans(q, p[i] - E0, p[i + 1] - N0) for q in Q))]
    return J

# ---- 形（monkit の Kit に足す。x = s、y = w、z = 道の面からの高さ。さいごに向きを回す）
PENTE = .577
def marches(k, q, w0, w1, a, pal, zf, kind='grey', t=.29, h=.165):
    """階段: 下り始め a から奥まで。pal = 踊り場 (始まり, 終わり)。戻り値: 奥での高さ"""
    s, z = a, 0.; V, I = [], []; e = q['end'][0] + .02
    def face(p): n = len(V); V.extend(p); I.extend([(n, n + 1, n + 2), (n, n + 2, n + 3)])
    while s < e - .01:
        z -= h; face([(s, w0, z + h), (s, w0, z), (s, w1, z), (s, w1, z + h)]); d = t
        if pal and pal[0] - .15 < s <= pal[1]: d = max(pal[1] - s, t)
        u = min(s + d, e); face([(s, w0, z), (u, w0, z), (u, w1, z), (s, w1, z)]); s = u
    k.add(np.float64(V) + [0, 0, zf], np.array(I)[:, ::1], kind); return z
def bande(k, P, w0, w1, ep, kind, zf):
    """側面から見た線 P [(s, z) …] にそう、幅 w0–w1・厚さ ep の帯（手すりのゴムなど）"""
    P = np.float64(P); d = np.gradient(P, axis=0); d /= np.hypot(*d.T)[:, None]; n = np.c_[-d[:, 1], d[:, 0]]; A, B = P + n * ep, P; m = len(P); V = np.array([(p[0], w, p[1] + zf) for p, w in [(x, w) for i in range(m) for x, w in ((A[i], w0), (A[i], w1), (B[i], w1), (B[i], w0))]]); I = []
    for i in range(m - 1):
        for j in range(4): a, b, c, e = i * 4 + j, i * 4 + (j + 1) % 4, i * 4 + 4 + (j + 1) % 4, i * 4 + 4 + j; I += [(a, b, c), (a, c, e)]
    I += [(0, 2, 1), (0, 3, 2), (m * 4 - 4, m * 4 - 3, m * 4 - 2), (m * 4 - 4, m * 4 - 2, m * 4 - 1)]; k.add(V, _sens(V, I, 4, m), kind)
def _sens(V, I, n, m):
    """断面を並べた筒の、面の向きを外へそろえる"""
    I = np.array(I); C = V.reshape(m, n, 3).mean(1); o = []
    for a, b, c in I: g = np.cross(V[b] - V[a], V[c] - V[a]); e = V[[a, b, c]].mean(0) - C[[a // n, b // n, c // n]].mean(0); o.append((a, b, c) if g @ e >= 0 or (a // n == b // n == c // n) else (a, c, b))
    return o
def escalator(k, q, w0, w1, a, zf):
    """エスカレーター: 乗り口の板、段、両がわの手すり"""
    e = q['end'][0] + .02; f = a + 1.55; b_ = .17; plaque(k, a - 1.6, a + .55, w0, w1, .008, 'acier', zf)
    V, I = [], []; s, z = a + .55, 0.
    def face(p): n = len(V); V.extend(p); I.extend([(n, n + 1, n + 2), (n, n + 2, n + 3)])
    i, o = w0 + b_, w1 - b_
    while s < e - .01:
        u = min(s + .40, e); face([(s, i, z), (u, i, z), (u, o, z), (s, o, z)]); s = u; d = .0 if s < f - .3 else .10 if s < f + .1 else .231
        if d and s < e - .01: face([(s, i, z), (s, i, z - d), (s, o, z - d), (s, o, z)]); z -= d
    k.add(np.float64(V) + [0, 0, zf], np.array(I), 'metal')
    r = .41; c = np.radians(np.linspace(262, 90, 9)); top = lambda s: .95 - PENTE * max(s - f, 0); base = lambda s: .10 - PENTE * max(s - f + .2, 0); H = [(a + .45 + r * math.cos(t), .54 + r * math.sin(t)) for t in c] + [(f - .25, .95), (f + .15, .95 - PENTE * .22), (e, top(e) - PENTE * .07)]
    B = [(e, base(e) - .25), (f - .2, .0), (a + .40, .0)]; p = sg.Polygon(H + B); p = p if p.is_valid else p.buffer(0); tr = _ear(p)
    for lo, hi, si in ((w0 + .02, w0 + b_ - .02, 0), (w1 - b_ + .02, w1 - .02, 1)):
        for w, sg_ in ((lo, 1), (hi, -1)): V = np.array([(x, w, z + zf) for t in tr for x, z in t]); I = np.arange(len(V)).reshape(-1, 3); I = I[:, ::-1] if sg_ < 0 else I; k.add(V, _vers(V, I, (0, -sg_, 0)), 'acier')
        bande(k, H, (lo + hi) / 2 - .045, (lo + hi) / 2 + .045, .035, 'black', zf); bande(k, [(x, z - .035) for x, z in H[8:]], lo - .012, hi + .012, .02, 'acier', zf)
def _ear(p):
    """多角形 → 三角形の並び [((x, y) ×3) …]"""
    import civil as CV
    V, t = CV.tris(p); return [[tuple(V[j]) for j in q] for q in t]
def _vers(V, I, d):
    """三角形の向きを d にそろえる"""
    I = np.array(I); g = np.cross(V[I[:, 1]] - V[I[:, 0]], V[I[:, 2]] - V[I[:, 0]]) @ np.float64(d); I[g < 0] = I[g < 0][:, ::-1]; return I
def plaque(k, s0, s1, w0, w1, z, kind, zf, ep=.5): V = np.array([(a, b, c + zf) for c in (z - ep, z) for a, b in ((s0, w0), (s1, w0), (s1, w1), (s0, w1))]); I = [(4, 5, 6), (4, 6, 7)] + [t for i in range(4) for t in ((i, (i + 1) % 4, (i + 1) % 4 + 4), (i, (i + 1) % 4 + 4, i + 4))]; k.add(V, I, kind)
def tube(k, P, r, kind, zf, n=6):
    P = [np.float64(p) + [0, 0, zf] for p in P]
    for a, b in zip(P[:-1], P[1:]): k.beam(a, b, r, kind, n)
def rond(P, r=.16, n=3):
    """折れ線の角を丸める"""
    P = [np.float64(p) for p in P]; o = [P[0]]
    for a, b, c in zip(P[:-2], P[1:-1], P[2:]):
        u, v = (a - b) / np.linalg.norm(a - b), (c - b) / np.linalg.norm(c - b); d = min(r, np.linalg.norm(a - b) / 2.1, np.linalg.norm(c - b) / 2.1); p, q = b + u * d, b + v * d; o += [(1 - t) ** 2 * p + 2 * t * (1 - t) * b + t * t * q for t in np.linspace(0, 1, n + 1)]
    return o + [P[-1]]
def forme(k, nom):
    q = T[nom]; p = plan(q); f = lambda s, w=0.: p[1] * s + p[2] * w; (r, l), (e, eo), h = q['w'], q['end'], q['h']; a = debut(q); sL, sR = q['s0']; st = q['st']; K = st == 'K'; zm = f((min(sL, sR) + eo) / 2, (r + l) / 2)
    out = 'gris' if K else 'granit'
    def mur(s0, s1, w0, w1, side):
        """壁 1 枚（s か w にそう箱）。上に 13 cm の笠石"""
        z0, z1 = f(s0, (w0 + w1) / 2), f(s1, (w0 + w1) / 2); long_s = s1 - s0 > w1 - w0; g = .006
        def bx(a0, a1, b0, b1, lo, hi, kind):
            V = np.array([(x, y, (z0 + (z1 - z0) * ((x - s0) / (s1 - s0) if long_s else .5)) + z) for z in (lo, hi) for x, y in ((a0, b0), (a1, b0), (a1, b1), (a0, b1))]); I = [(4, 5, 6), (4, 6, 7)] + [t for i in range(4) for t in ((i, (i + 1) % 4, (i + 1) % 4 + 4), (i, (i + 1) % 4 + 4, i + 4))]; k.add(V, I, kind)
        if K:                                                                                 # 外がわ半分は灰色の石、内がわはベージュ
            m = .5 * ((w0 + w1) if long_s else (s0 + s1))
            if long_s: (oa, ob), (ia, ib) = ((w0, m), (m, w1)) if side < 0 else ((m, w1), (w0, m)); bx(s0, s1, oa, ob, -.5, h, 'gris'); bx(s0, s1, ia, ib, -.5, h, 'granit')
            else: bx(m, s1, w0, w1, -.5, h, 'gris'); bx(s0, m, w0, w1, -.5, h, 'granit')
        else: bx(s0 + (0 if long_s else g), s1 - (0 if long_s else g), w0 + (g if long_s else 0), w1 - (g if long_s else 0), -.5, h - .13, out); bx(s0, s1, w0, w1, h - .125, h, out)
    mur(sR, eo, r - TH, r, -1); mur(sL, eo, l, l + TH, 1); mur(e, eo, r, l, 0)
    # 穴の中の壁: 下ほど暗い
    zl = max(-1.0, -PENTE * (e - a) + 2.25); L_ = [(0., 0), (-1.6, 0), (-3.4, 0), (FOND, 0)]
    for w, d in ((r + .002, 1), (l - .002, -1)):
        S = np.linspace(a - .02, e, 4); V = np.array([(s, w, f(s, w) + z) for z, _ in L_ for s in S]); I = [t for i in range(3) for j in range(3) for t in ((i * 4 + j, i * 4 + j + 1, i * 4 + j + 5), (i * 4 + j, i * 4 + j + 5, i * 4 + j + 4))]; k.add(V, _vers(V, I, (0, d, 0)), 'granit')
    for z0, z1, kind in ((0., zl, 'granit'), (zl, FOND, 'trou')): V = np.array([(e - .002, w, f(e, w) + z) for z in (z0, z1) for w in (r, l)]); k.add(V, _vers(V, [(0, 1, 3), (0, 3, 2)], (-1, 0, 0)), kind)
    # 通り道
    for t, w0, w1, s, pal in q['v']:
        zf = f(s, (w0 + w1) / 2)
        if t == 'm':
            marches(k, q, w0, w1, s, pal, zf); plaque(k, s - .62, s, w0, w1, .006, 'grey', zf); plaque(k, s - .50, s - .10, w0 + .02, w1 - .02, .011, 'metal', zf, .02)
            for w in (w0, w1):
                if min(abs(w - r), abs(w - l)) < .12: u = .07 if w == w0 else -.07; tube(k, [(s - .25, w + u, .94), (s + .1, w + u, .94), (e, w + u, .94 - PENTE * (e - s - .1) + (PENTE * (pal[1] - pal[0]) if pal else 0))], .024, 'acier', zf, 6)
        else: escalator(k, q, w0, w1, s, zf)
    # 通り道のあいだの石
    W_ = sorted((min(v[1], v[2]), max(v[1], v[2]), v[3]) for v in q['v']); G = [(r, W_[0][0], W_[0][2])] + [(x[1], y[0], min(x[2], y[2])) for x, y in zip(W_[:-1], W_[1:])] + [(W_[-1][1], l, W_[-1][2])]
    for w0, w1, s in G:
        if w1 - w0 < .04: continue
        zf = f(s, (w0 + w1) / 2); b = PENTE; V = np.array([(x, w, z + zf) for w in (w0, w1) for x, z in ((s - .1, -.6), (s - .1, .06), (s + .9, .06), (e, .06 - b * (e - s - .9)), (e, FOND))]); I = [(0, 1, 2), (0, 2, 4), (2, 3, 4)]; J = [(1, 6, 7), (1, 7, 2), (2, 7, 8), (2, 8, 3), (0, 5, 6), (0, 6, 1)]; k.add(V, np.r_[_vers(V, I, (0, -1, 0)), _vers(V, [tuple(x + 5 for x in t) for t in I], (0, 1, 0)), _vers(V, J, (-.3, 0, 1))], 'granit')
    for s0, s1, w0, w1, hb in q['bloc']: plaque(k, s0, s1, w0, w1, hb, 'granit', f(s0, w0), hb + 1.2)
    # 上の丸い手すり
    c = TH / 2
    if st == 'V':
        for A in ([(sR + .05, r - c), (e + c, r - c)], [(sL + .05, l + c), (e + c, l + c)], [(e + c, r - c), (e + c, l + c)]): tube(k, [(s, w, 1.16 + f(s, w)) for s, w in A], .028, 'acier', 0.)
        for s, w in [(sR + .05, r - c), (sL + .05, l + c), (e + c, r - c), (e + c, l + c)]: k.beam((s, w, h + f(s, w)), (s, w, 1.16 + f(s, w)), .02, 'acier', 6)
    else:
        z = h + .15; P = rond([(sR + .10, r - c, z), (e + (eo - e) / 2, r - c, z), (e + (eo - e) / 2, l + c, z), (sL + .10, l + c, z)]); P = [(sR + .10, r - c, h + .02)] + P + [(sL + .10, l + c, h + .02)]; tube(k, [(s, w, z_ + f(s, w)) for s, w, z_ in P], .027, 'acier', 0.)
        for (s0, w0), (s1, w1) in (((sR, r - c), (eo - .2, r - c)), ((sL, l + c), (eo - .2, l + c)), ((e + c, r), (e + c, l))):
            n = max(1, round(math.hypot(s1 - s0, w1 - w0) / 1.5))
            for i in range(n): t = (i + .5) / n; s, w = s0 + (s1 - s0) * t, w0 + (w1 - w0) * t; k.box(.07 if w0 == w1 else .012, .012 if w0 == w1 else .07, h + f(s, w) - .01, z + f(s, w), 'acier', (s, w))
def _rz(a): return np.array([[math.cos(a), -math.sin(a), 0], [math.sin(a), math.cos(a), 0], [0, 0, 1.]])

# ---- 標柱（模様の面が -x = 下り口のほうを向く）
_IC = None
def _tris(ext, holes=()):
    p = sg.Polygon(ext, holes); p = p if p.is_valid else p.buffer(0); return [t for g in (p.geoms if hasattr(p, 'geoms') else [p]) if g.area > 1e-6 for t in _ear(g)]
def _plat(k, tr, x, kind, c=(0, 0), s=1., face=-1):
    """正面の図（横 u = 見る人の右、高さ v）の三角形を、面 x に置く"""
    if not len(tr): return
    V = np.array([(x, -face * -1 * (c[0] + u * s) if face < 0 else (c[0] + u * s), c[1] + v * s) for t in tr for u, v in t]); I = np.arange(len(V)).reshape(-1, 3); k.add(V, _vers(V, I, (face, 0, 0)), kind)
def lettres(txt, h, gras='/usr/share/fonts/opentype/inter/Inter-SemiBold.otf'):
    """文字の形（三角形、高さ h、まん中ぞろえ）"""
    from PIL import Image, ImageDraw, ImageFont
    import cv2
    S = 160; F_ = ImageFont.truetype(gras, S); w = int(F_.getlength(txt)) + 40; im = Image.new('L', (w, S * 2), 0); ImageDraw.Draw(im).text((20, S * 1.5), txt, 255, F_, anchor='ls'); a = (np.array(im) > 127).astype(np.uint8); cs, hi = cv2.findContours(a, cv2.RETR_CCOMP, cv2.CHAIN_APPROX_NONE); cap = S * .727; o = []
    g = lambda c: [((x - w / 2) / cap * h, (S * 1.5 - y) / cap * h) for x, y in cv2.approxPolyDP(c, 3.2, True)[:, 0]]
    for i, c in enumerate(cs):
        if hi[0][i][3] < 0 and len(g(c)) > 2: j = hi[0][i][2]; H = []; 
        else: continue
        while j >= 0: H += [g(cs[j])] if len(g(cs[j])) > 2 else []; j = hi[0][j][0]
        o += _tris(g(c), H)
    return o
def totem(k, ic, carte=0):
    global _IC
    if _IC is None: _IC = json.load(open(os.path.join(HERE, 'metro_icons.json')))
    W, D, H = .79, .45, 3.04; X = -D / 2; k.box(D, W, -.95, H, 'acier'); k.box(.26, .42, H, H + .12, 'acier', (.02, .05), top=.86); k.lathe([(.075, H + .03), (.075, H + .07), (.05, H + .12), (0, H + .14)], 'blanc', 10, (-.16, .05, 0))
    R_ = lambda u0, u1, v0, v1: [[(u0, v0), (u1, v0), (u1, v1)], [(u0, v0), (u1, v1), (u0, v1)]]; ring = [t for i in range(28) for a, b in ((2 * math.pi * i / 28, 2 * math.pi * (i + 1) / 28),) for t in ([(.27 * math.cos(a), .27 * math.sin(a)), (.27 * math.cos(b), .27 * math.sin(b)), (.241 * math.cos(b), .241 * math.sin(b))], [(.27 * math.cos(a), .27 * math.sin(a)), (.241 * math.cos(b), .241 * math.sin(b)), (.241 * math.cos(a), .241 * math.sin(a))])]
    M_ = _tris([(-.16, -.14), (-.088, -.14), (-.088, .035), (-.02, -.055), (.02, -.055), (.088, .035), (.088, -.14), (.16, -.14), (.16, .14), (.09, .14), (0, .02), (-.09, .14), (-.16, .14)])
    for face in ((-1, 1) if carte else (-1,)):
        x = lambda e: face * (D / 2 + e); pl = lambda tr, e, kind, c=(0, 0), s=1.: _plat(k, tr, x(e), kind, c, s, face); pl(R_(-.363, .363, 2.375, 2.985), .003, 'orange'); pl(R_(-.363, .363, 2.045, 2.365), .003, 'nuit'); pl(ring, .006, 'nuit', (0, 2.68)); pl(M_, .006, 'nuit', (0, 2.68))
        L, li = NOM[ic]; n = len(L)
        for i, t in enumerate(L): q = lettres(t, .050); m = max(abs(u) for t_ in q for u, _ in t_); pl(q, .006, 'blanc', (0, 2.268 - i * .075 - (0 if n > 1 else .03)), min(1., .335 / m))
        pl(lettres(li, .055), .006, 'blanc', (0, 2.085)); pl([t for u in (-.335, .06 + .03 * (len(li) > 1)) for t in R_(u, u + .275 - .03 * (len(li) > 1), 2.093, 2.099)], .006, 'orange')
        if face < 0: 
            pl(R_(-.363, .363, 1.075, 2.012), .003, 'jaune'); G = _IC.get(ic, dict(p=[]))['p']; E_ = [sg.Polygon(p) for h_, p in G if not h_]; Hh = [sg.Polygon(p) for h_, p in G if h_]
            for p in E_:
                g = p.buffer(0)
                for z in Hh: g = g.difference(z.buffer(0)) if g.intersects(z) else g
                for y in (g.geoms if hasattr(g, 'geoms') else [g]): pl(_tris(y.exterior.coords[:-1], [r.coords[:-1] for r in y.interiors]), .006, 'nuit', (0, 1.075), .726)
        else: pl(R_(-.33, .33, 1.10, 1.99), .003, 'blanc'); pl([t for a, b, c, d in ((-.30, .30, 1.90, 1.955), (-.30, .30, 1.13, 1.15), (-.05, -.035, 1.2, 1.86), (.10, .112, 1.25, 1.8), (-.27, .27, 1.55, 1.562), (-.2, .24, 1.36, 1.37), (-.26, .1, 1.72, 1.73)) for t in R_(a, b, c, d)], .005, 'nuit')
def places():
    """mons.json に置く物: [(形の名前, 東, 北, 高さ, 当たりの半径, 向き（度）)]"""
    o = []
    for n, q in T.items():
        z = float(sol(q, 0, 0)); o.append((f'metro_{n}', *q['c'], z, 0, math.degrees(q['a'])))
        if q['tot']: s, w = q['tot']; o.append((f"totem_{q['ic']}{'c' if q['carte'] else ''}", *xy(q, s, w), float(sol(q, s, w)), 0, math.degrees(q['a'])))
    return o

if __name__ == '__main__':
    for n, q in T.items(): p = plan(q); b = rect(q).bounds; tx = [int(b[i] // 125) for i in (0, 2)]; ty = [int(b[i] // 125) for i in (1, 3)]; print(f"{n:5s} z {p[0]:.2f} slope {p[1]*100:.1f}% {p[2]*100:.1f}% rms {q['rms']*100:.1f} cm n {q['n']}  tiles {sorted({(i, j) for i in tx for j in ty})}")
