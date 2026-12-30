"""塔・円屋根・とがり屋根（tours = 塔）。点群から測った形を、建物の立体に組みこむ（toits.py から使う）。
形は「同じ中心の正多角形」を重ねた物。長さは m、高さは H0 からの m:
  c 中心、k 角の数、f 面の向き（度、東から反時計回り）、st = 段 [(中心から辺までの長さ, 上の高さ)]（下・外から順に）、
  roof = 屋根の断面 [(長さ, 高さ)]（外から中心へ）、corn = 張り出し [(長さ, 下, 上)]、cap = 軒の出た屋根 [(長さ, 高さ), …]、
  pin = 角の小さい塔 (中心からの距離, 幅, 下, 上)、sq = 下の四角い台 (辺までの長さ, 上の高さ)、
  dep = 5 cm の航空写真の、高さ 1 m あたりのずれ（東, 北）と地面の高さ（屋根を、ずれを戻して貼る）、col = 絵にかく屋根の色（BGR。とがり屋根のように、上からの写真で見えない物）、im = 段の絵 {段の長さ: 絵の名前 | (絵の名前, 絵の下の高さ, 絵の上の高さ) | {面の番号 % per: 名前}}（tours/*.webp、作り方は tourfaces.py）。"brique" と "pierre" はしきつめる絵"""
import os, math, numpy as np, cv2, shapely, shapely.geometry as sg
E0, N0 = 574000., 6279000.
T_ = [
    dict(n='sernin', im={6.1: 'sernin1', 5.75: 'sernin1', 5.4: 'sernin1', 5.0: 'sernin2', 4.7: 'sernin3', 4.35: 'sernin4', 4.0: 'brique', 0: 'brique'}, c=(200.95, 1066.55), k=8, f=30., aka=((5.75, 5.4), (6.1, 5.4)), st=[(6.1, 37.5), (5.75, 41.45), (5.4, 46.3), (5.0, 51.1), (4.7, 56.2), (4.35, 62.3), (4.0, 61.5)], roof=[(3.1, 61.7), (0, 80.4)], corn=[(6.5, 36.9, 37.5), (6.3, 40.9, 41.45), (6.0, 45.75, 46.3), (5.75, 50.55, 51.1), (5.35, 55.65, 56.2), (5.05, 60.9, 61.5)], pin=(4.65, .75, 61.5, 64.4), mat=[(.22, 80., 81.6), (.05, 81.6, 84.2)], col=(124, 146, 156)),
    dict(n='jacobins', dep=(-0.0207, -0.1203, 12.6), im={4.4: 'brique', 3.95: 'brique', 3.7: 'brique', 3.5: 'jacobins', 3.35: 'jacobins', 3.15: 'jacobins', 2.95: 'jacobins', 2.88: 'pierre', 0: 'brique'}, c=(49.06, 530.06), k=8, f=8., st=[(4.4, 26.8), (3.95, 33.4), (3.7, 41.6), (3.5, 46.1), (3.35, 50.4), (3.15, 54.6), (2.95, 58.6), (2.88, 60.75), (2.6, 58.7)], corn=[(4.6, 26.4, 26.8), (4.35, 33.0, 33.4), (4.15, 41.2, 41.6), (4.15, 45.7, 46.1), (3.98, 50.0, 50.4), (3.85, 54.2, 54.6), (3.95, 58.05, 58.55)], pin=(2.95, .62, 58.6, 62.9), col=None),
    dict(n='augustins', dep=(0.1018, 0.1337, 15.1), im={3.7: ('augustins', 39.5, 46.6), 0: 'brique'}, c=(556.16, 253.05), k=8, f=5.7, sq=(3.9, 39.5), st=[(3.7, 46.6)], cap=[(4.6, 46.6), (0, 48.05)], corn=[(4.0, 43.9, 44.35)], col=None),
    dict(n='chateau', dep=(-0.0756, -0.0369, 7.1), im={4.05: {10: 'chat10', 11: 'chat11', 7: 'chat7', 2: 'chat10', 3: 'chat11', 15: 'chat7', -1: 'chat12'}, 3.55: 'brique', 2.0: 'pierre', 0: 'brique'}, c=(-242.54, -12.31), k=16, f=0., per=16, st=[(6.3, 13.3), (4.05, 28.7), (3.55, 27.9), (2.0, 32.2)], roof=[(1.98, 32.25), (1.9, 32.8), (1.65, 33.4), (1.2, 33.85), (.6, 34.12), (0, 34.2)], corn=[(4.25, 28.0, 28.75), (2.42, 31.85, 32.25)], col=None),
    dict(n='nicolas', dep=(0.0516, 0.0915, 6.6), im={3.95: ('nicolas', 36.35 - 6.1, 36.35), 3.62: 'nicolas', 3.3: 'brique', 0: 'brique'}, c=(-478.54, 41.96), k=8, f=23.7, st=[(3.95, 36.35), (3.62, 42.45), (3.3, 41.55)], roof=[(2.45, 41.7), (0, 49.2)], corn=[(4.4, 35.8, 36.35), (3.95, 41.8, 42.45)], mat=[(.05, 49.1, 50.6)], col=None),
    dict(n='dalbade', dep=(0.1071, 0.1756, 14.4), im={0: 'brique'}, c=(232.76, -128.75), k=12, f=0., st=[(1.4, 46.2)], roof=[(1.05, 46.3), (1.0, 47.2), (.65, 47.75), (0, 48.0)], corn=[(1.62, 45.8, 46.2)], col=None),
    dict(n='immac', im={1.5: ('immac', 38.5, 45.6), 2.02: ('immacg', 44.15, 45.7), 0: 'brique'}, c=(594.75, -934.21), k=8, f=15.7, st=[(2.6, 29.8), (1.5, 45.6)], skirt=[(2.6, 29.8), (1.5, 32.7)], roof=[(1.05, 45.75), (0, 53.4)], corn=[(1.72, 38.5, 38.85), (1.78, 43.75, 44.15), (2.02, 44.15, 45.7)], mat=[(.04, 53.3, 55.0)], col=(96, 126, 176)),
    dict(n='aubin', dep=(-0.0569, 0.0667, 17.5), im={0: 'pierre'}, c=(1213.59, 501.89), k=20, f=0., st=[(5.9, 38.6)], roof=[(4.42, 38.65), (4.2, 39.05), (4.0, 39.4), (3.5, 40.05), (3.0, 40.5), (2.5, 40.85), (2.0, 41.12), (1.55, 41.35)], st2=[(1.1, 42.5)], roof2=[(1.1, 42.6), (0, 42.95)], mat=[(.12, 42.9, 45.6), (.35, 45.6, 46.1)], col=None),
    dict(n='aubin2', dep=(0.0000, 0.0700, 18.5), im={0: 'pierre'}, c=(1296.6, 505.44), k=8, f=3.4, st=[(6.35, 38.1)], roof=[(4.75, 38.2), (4.5, 39.2), (4.2, 40.1), (3.7, 40.95), (3.0, 41.65), (2.2, 42.2), (1.2, 42.62), (0, 42.8)], col=None),
    dict(n='aubin3', dep=(0.0192, 0.0500, 18.4), im={0: 'pierre'}, c=(1290.05, 509.55), k=8, f=7.4, st=[(1.9, 42.65)], roof=[(1.05, 42.8), (1.0, 43.4), (.8, 43.95), (.45, 44.3), (0, 44.4)], corn=[(2.12, 42.2, 42.7)], col=None),
    dict(n='aubin4', dep=(0.0173, 0.0462, 18.4), im={0: 'pierre'}, c=(1290.49, 500.85), k=8, f=36.3, st=[(1.9, 42.65)], roof=[(1.05, 42.8), (1.0, 43.4), (.8, 43.95), (.45, 44.3), (0, 44.4)], corn=[(2.12, 42.2, 42.7)], col=None),
    dict(n='jerome', dep=(-0.0865, -0.0294, 14.2), im={0: 'brique'}, c=(524.6, 490.44), k=8, f=13.7, st=[(1.5, 36.0)], cap=[(2.05, 36.0), (1.35, 36.95), (0, 38.7)], mat=[(.04, 38.6, 41.9)], col=None),
    dict(n='grave', dep=(0.0703, 0.0575, 5.6), im={12.35: 'brique', 11.65: {0: ('grave0', 25., 40.2), 1: ('grave1', 25., 40.2)}, 3.9: 'sombre', 2.25: {0: ('lant0', 53.3, 59.4), 1: ('lant1', 53.3, 59.4)}, 0: 'sombre'}, c=(-556.93, 229.81), k=16, f=19.3, per=2, st=[(12.35, 25.0), (11.65, 38.6)], roof=[(11.62, 38.75), (11.5, 40.2), (11.35, 41.2), (11.15, 42.2), (10.85, 43.2), (10.5, 44.2), (10.05, 45.2), (9.55, 46.2), (8.9, 47.2), (8.15, 48.2), (7.25, 49.2), (6.15, 50.2), (4.9, 51.2), (3.95, 51.8)], st2=[(3.9, 53.3), (3.6, 52.6), (2.25, 58.5)], roof2=[(2.3, 59.15), (2.05, 60.2), (1.45, 61.2), (.6, 61.9), (0, 62.1)], corn=[(12.75, 24.3, 25.0), (12.5, 37.3, 38.7), (2.75, 58.4, 59.15)], mat=[(.12, 62.0, 62.6), (.33, 62.6, 63.3), (.09, 63.3, 66.0), (.20, 64.55, 64.85)], col=None, peint='cuivre'),
    dict(n='taur', c=(240.8, 743.18), wall=((241.45, 737.16), (240.15, 749.2)), col=None),
]

def ngon(c, r, k, f):
    """辺までの長さ r の正 k 角形。f = 1 つの辺の外向きの向き（度）"""
    R = r / math.cos(math.pi / k); a = math.radians(f) + (np.arange(k) + .5) * 2 * math.pi / k; return np.c_[c[0] + R * np.cos(a), c[1] + R * np.sin(a)]

def prism(p, z0, z1):
    """柱（底なし）: 上の面と横の面"""
    p = np.asarray(p, float); q = np.roll(p, -1, 0); return [[np.c_[p, np.full(len(p), z1)]]] + [[np.array([[*a, z0], [*b, z0], [*b, z1], [*a, z1]])] for a, b in zip(p, q)]

def _cone(t, R):
    """断面 [(r, z)…] → 屋根の面 [(平面図, (a, b, c))]"""
    o = []; k, f, c = t['k'], t['f'], np.array(t['c'])
    for (r0, z0), (r1, z1) in zip(R[:-1], R[1:]):
        A = ngon(c, r0, k, f); B = ngon(c, r1, k, f) if r1 > 0 else np.repeat(c[None], k, 0)
        for i in range(k):
            a = math.radians(f) + i * 2 * math.pi / k; n = np.array([math.cos(a), math.sin(a)]); s = (z1 - z0) / (r0 - r1); q = [A[i - 1], A[i], B[i], B[i - 1]] if r1 > 0 else [A[i - 1], A[i], c]; o.append((sg.Polygon(q), (float(-s * n[0]), float(-s * n[1]), float(z0 + s * (r0 + n @ c)))))
    return o

def shape(t):
    """屋根の面の一覧（重ならない）と、別に足す立体"""
    F, X = [], []; c = t.get('c'); k, f = t.get('k'), t.get('f')
    if 'wall' in t: return _wall(t)
    S = [(ngon(c, r, k, f), (0., 0., z), r) for r, z in t['st']]
    if t.get('sq'): F.append((sg.Polygon(ngon(c, t['sq'][0], 4, f)).difference(sg.Polygon(S[0][0])), (0., 0., t['sq'][1])))
    def rings(S, R, inner):                                                  # 段（輪）と、その内がわの屋根
        L = [r for _, _, r in S] + ([R[0][0]] if R else []) + ([inner] if inner else [])
        for i, (p, z, r) in enumerate(S):
            nx = L[i + 1] if i + 1 < len(L) else None; g = sg.Polygon(p); F.append((g.difference(sg.Polygon(ngon(c, nx, k, f))) if nx else g, z))
        if R: F.extend(_cone(t, R))
    if t.get('skirt'):                                                       # すその広がった屋根
        F.extend(_cone(t, t['skirt'])); S = S[1:]
    rings(S, t.get('roof'), None)
    if t.get('st2'): rings([(ngon(c, r, k, f), (0., 0., z), r) for r, z in t['st2']], t.get('roof2'), None)
    for r, z0, z1 in t.get('corn', []): X.append(prism(ngon(c, r, k, f), z0, z1 + .02))
    if t.get('cap'):
        G = _cone(t, t['cap']); z = lambda p, q: [[*v, q[0] * v[0] + q[1] * v[1] + q[2]] for v in p]; X.append([[np.array(z(np.asarray(g.exterior.coords)[:-1], p))] for g, p in G] + prism(ngon(c, t['cap'][0][0], k, f), t['cap'][0][1] - .25, t['cap'][0][1])[1:])
    if t.get('pin'):
        d, w, z0, z1 = t['pin']
        for a in math.radians(f) + (np.arange(k) + .5) * 2 * math.pi / k: q = np.array(c) + d * np.array([math.cos(a), math.sin(a)]); X.append(prism(ngon(q, w / 2, 4, math.degrees(a)), z0, z1 - w)); X.append([[np.array([[*u, z1 - w], [*v, z1 - w], [*q, z1 + .3]])] for p in [ngon(q, w / 2 + .06, 4, math.degrees(a))] for u, v in zip(p, np.roll(p, -1, 0))])
    for r, z0, z1 in t.get('mat', []): X.append(prism(ngon(c, r, 6, f), z0, z1))
    return F, X

def _wall(t):
    """壁の形の鐘楼（ノートルダム・デュ・トール）: 両はしに円い小塔、まん中は三角の切妻"""
    a, b = map(np.array, t['wall']); L = float(np.hypot(*(b - a))); d = (b - a) / L; n = np.array([-d[1], d[0]]); P = lambda s, u: a + d * s + n * u; box = lambda s0, s1, u0, u1: sg.Polygon([P(s0, u0), P(s0, u1), P(s1, u1), P(s1, u0)]); F = []; X = []
    F.append((box(0, L, .9, 1.45), (0., 0., 35.4))); F.append((box(0, L, .1, .9), (0., 0., 40.3)))
    F.append((box(0, 2.4, -1.2, .1), (0., 0., 45.1))); F.append((box(L - 2.4, L, -1.2, .1), (0., 0., 45.1)))
    for s0, s1, z0, z1 in ((2.4, L / 2, 45.1, 47.9), (L / 2, L - 2.4, 47.9, 45.1)): k = (z1 - z0) / (s1 - s0); F.append((box(s0, s1, -1.2, .1), (float(k * d[0]), float(k * d[1]), float(z0 - k * (s0 + a @ d)))))
    for s in np.r_[np.arange(1.75, 2.6, 1.2), np.arange(L - 1.75, L - 2.6, -1.2)]: X.append(prism([P(s - .3, -1.2), P(s + .3, -1.2), P(s + .3, .1), P(s - .3, .1)], 45.1, 45.75))
    for s in np.arange(1.75, L - 1.6, 1.22): X.append(prism([P(s - .3, .55), P(s + .3, .55), P(s + .3, .9), P(s - .3, .9)], 40.3, 40.85))
    for s in (0., L): q = dict(c=tuple(P(s, .1)), k=10, f=0.); X.append(prism(ngon(q['c'], 1.45, 10, 0.), 20., 43.1)); X.append(prism(ngon(q['c'], 1.68, 10, 0.), 42.6, 43.12)); G = _cone(q, [(1.05, 43.1), (0, 46.0)]); X.append([[np.array([[*v, p[0] * v[0] + p[1] * v[1] + p[2]] for v in np.asarray(g.exterior.coords)[:-1]])] for g, p in G])
    X.append(prism([P(L / 2 - .06, -.6), P(L / 2 + .06, -.6), P(L / 2 + .06, -.48), P(L / 2 - .06, -.48)], 47.8, 48.8)); return F, X

def inside(V):
    """点（n×3）が塔・円屋根の中か（far.py: 遠景でも塔の形だけは間引かない）"""
    m = np.zeros(len(V), bool)
    for t in T_:
        r = max(q for q, _ in t['st']) * 1.1 + .4 if 'st' in t else 8.; z = t['st'][0][1] - 1. if 'st' in t else 33.; m |= (np.hypot(V[:, 0] - t['c'][0], V[:, 1] - t['c'][1]) < r) & (V[:, 2] > z)
    return m

def near(x0, y0, x1, y1): return [t for t in T_ if x0 - 1 < t['c'][0] < x1 + 1 and y0 - 1 < t['c'][1] < y1 + 1]

def insert(P, t, zf):
    """屋根の面のうち塔の場所をくりぬいて、塔の面を入れる → (新しい P, 足す立体, 1 | 0)"""
    c = sg.Point(t['c'])
    if not any(g.buffer(.02).contains(c) for g, _ in P): return P, [], 0
    F, X = shape(t); U = shapely.unary_union([g for g, _ in P]).buffer(.001); F = [(shapely.set_precision(g.buffer(0).intersection(U), .001), p) for g, p in F]; A = shapely.set_precision(shapely.unary_union([g for g, _ in F]), .001); Q = []; z0 = t['sq'][1] if t.get('sq') else t['st'][0][1] if 'st' in t else 1e9; near = A.buffer(.9)
    for g, p in P:
        if g.intersects(A):
            h = shapely.set_precision(g.difference(A), .001)
            for k in getattr(h, 'geoms', [h]):
                if k.geom_type != 'Polygon' or k.area <= 1e-3: continue
                m = np.array(k.centroid.coords[0]); Q.append((k, (0., 0., float(z0)) if p[0] * m[0] + p[1] * m[1] + p[2] > z0 + .8 and k.difference(near).area < .05 * k.area else p))      # 塔のまわりに細く残る、もとの高い屋根は、いちばん下の段の高さにする
        else: Q.append((g, p))
    return Q + [(k, p) for g, p in F for k in getattr(g, 'geoms', [g]) if k.geom_type == 'Polygon' and k.area > 1e-3], X, 1

def face(c):
    """塔の壁か → (塔の名前, 段の高さ, 面の番号, 中心からの距離) | None"""
    g = c['seg'][0]; m = np.asarray(g[2], float)[:2] + np.asarray(g[3], float)[:2] * c['len'] / 2; n = np.asarray(g[4], float).ravel()[:2]
    for t in T_:
        d = m - np.array(t['c']); r = float(np.hypot(*d))
        if 'wall' in t:
            a, b = map(np.array, t['wall']); u = (b - a) / np.hypot(*(b - a))
            if c['z0'] > 29. and c['z1'] > 34.5 and r < 8.5 and abs((d @ np.array([-u[1], u[0]]))) < 1.8: return t['n'], round(c['z1'], 1), int(round(math.degrees(math.atan2(n[1], n[0])) / 30)) % 12, round(r, 2)
            continue
        z = [q for _, q in t['st'] + t.get('st2', [])]; R = [q for q, _ in t['st'] + t.get('st2', [])] + [q for q, _, _ in t.get('corn', [])] + ([t['sq'][0]] if t.get('sq') else [])
        if r > max(R) + .3 or r > 1.5 and d @ n < .9 * r or c['z1'] > max(z) + 1: continue
        k = min(R, key=lambda q: abs(q - r))
        if abs(k - r) < .12: return t['n'], round(k, 2), int(round((math.degrees(math.atan2(n[1], n[0])) - t['f']) / (360 / t['k']))) % t['k'], round(r, 2)
    return None

PD, _P = 40., {}
def pic(n):
    if n not in _P: _P[n] = cv2.imread(f'{os.path.dirname(os.path.abspath(__file__))}/tours/{n}.webp')
    return _P[n]

def rec(c):
    """塔の壁の、仕上げずみの絵（棚から） → facades_run の記録と同じ形 | None"""
    f = face(c)
    if f is None: return None
    t = next(q for q in T_ if q['n'] == f[0]); M = t.get('im')
    if not M: return None
    S = t['st'] + t.get('st2', []) + [(q, z) for q, _, z in t.get('corn', []) if q in M]; a = min((q for q, _ in S), key=lambda q: abs(q - f[3])); a = a if abs(a - f[3]) < .12 and f[1] == round(a, 2) else 0; m = M.get(a, M.get(0))
    if isinstance(m, dict): m = m.get(f[2] % t.get('per', 1), m.get(-1))
    if m is None: return None
    n, zb, zt = m if isinstance(m, tuple) else (m, None, None); z0, z1, L = c['z0'], c['z1'], c['len']; w, h = max(4, int(round(L * PD))), max(4, int(round((z1 - z0) * PD))); im = pic(n)
    if n in ('brique', 'pierre') or a == 0:                                         # しきつめる
        g = c['seg'][0]; x = (np.arange(w) + int(PD * 3.1 * (f[2] % 7))) % im.shape[1]; y = (np.arange(h) + int(-z1 * PD)) % im.shape[0]; o = im[y][:, x]
    else:
        if zb is None: i = [q for q, _ in S].index(a); zt = S[i][1]; zb = S[i - 1][1] if i else zt - im.shape[0] / PD
        W = 2 * a * math.tan(math.pi / t['k']); g = c['seg'][0]; d = np.asarray(g[3], float)[:2]; u = float((np.asarray(g[2], float)[:2] - np.array(t['c'])) @ d) + W / 2
        X = ((u + (np.arange(w) + .5) / PD) / W * im.shape[1] - .5).astype(np.float32); Y = ((zt - z1 + (np.arange(h) + .5) / PD) / (zt - zb) * im.shape[0] - .5).astype(np.float32); o = cv2.remap(im, *np.meshgrid(X, Y), cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
    return dict(zg=np.full(4, z0, np.float32), len=L, ids=[], n=1, nm=[], q=1., hz=0., lum=120., miss=0., fin=True, tour=t['n'], b=[dict(zt=z1, zb=z0, D=PD, sh=(h, w), im=cv2.imencode('.webp', o, [cv2.IMWRITE_WEBP_QUALITY, 92])[1].tobytes(), cov=cv2.imencode('.png', np.full((4, 4), 255, np.uint8))[1].tobytes())])

def profile(t):
    """屋根の断面 [(中心からの長さ, 高さ)]（外から中心へ）"""
    if t.get('cap'): return list(t['cap'])
    def one(S, R):
        o = []
        for i, (r, z) in enumerate(S): o += [(r, z), (S[i + 1][0] if i + 1 < len(S) else R[0][0] if R else 0., z)]
        return o + list(R)
    return one(t['st'], t.get('roof', [])) + (one(t['st2'], t.get('roof2', [])) if t.get('st2') else [])

def _grid(t, x0, y1, n, m, res, R):
    """塔のまわりの画素の窓と、中心からの位置・多角形での長さ"""
    c = t['c']; i0, i1 = int(max(0, (c[0] - R - x0) / res)), int(min(m, (c[0] + R - x0) / res + 2)); j0, j1 = int(max(0, (y1 - c[1] - R) / res)), int(min(n, (y1 - c[1] + R) / res + 2))
    if i1 - i0 < 2 or j1 - j0 < 2: return None
    X, Y = np.meshgrid(x0 + (np.arange(i0, i1) + .5) * res - c[0], y1 - (np.arange(j0, j1) + .5) * res - c[1]); a = math.radians(t['f']) + np.arange(t['k']) * 2 * math.pi / t['k']; q = np.stack([X * math.cos(v) + Y * math.sin(v) for v in a], -1); return (slice(j0, j1), slice(i0, i1)), X, Y, q.max(-1), q.argmax(-1)

def warp(a, x0, y1, res, tile):
    """航空写真の絵 a（左上 x0, y1）の、塔の屋根の所を、高さによるずれを戻した絵に入れかえる。tile = pack.ortho_tile"""
    for t in T_:
        if not t.get('dep') or t.get('peint'): continue
        P = profile(t); R = P[0][0]; g = _grid(t, x0, y1, *a.shape[:2], res, R * 1.1)
        if g is None: continue
        w, X, Y, d, _ = g; kx, ky, zg = t['dep']; r = np.array([q for q, _ in P])[::-1] + np.arange(len(P)) * 1e-6; z = np.interp(d, r, np.array([q for _, q in P])[::-1]) - zg; H = R * 1.1 + 2 + max(q for _, q in P) * max(abs(kx), abs(ky)); n = int(2 * H / .05); c = t['c']
        s = tile(c[0] - H + E0, c[1] - H + N0, c[0] + H + E0, c[1] + H + N0, n, 'pcrs')
        if s.max() == 0: continue
        U = ((X + kx * z + H) / (2 * H) * n - .5).astype(np.float32); V = ((H - Y - ky * z) / (2 * H) * n - .5).astype(np.float32); o = cv2.remap(cv2.GaussianBlur(s, (0, 0), .5), U, V, cv2.INTER_LINEAR); m = d <= R; a[w][m] = o[..., :a.shape[2]][m]
    return a

def cuivre(t, g, x0, y1, res, n=48):
    """ラ・グラーヴの丸屋根: 緑青の銅板（たての合わせ目 n 本、下のふちは黒ずみ）と、暗い色の小塔"""
    R = profile(t)[0][0]; q = _grid(t, x0, y1, *g.shape[:2], res, R * 1.05)
    if q is None: return
    w, X, Y, d, k = q; r = np.hypot(X, Y); a = np.arctan2(Y, X) / (2 * math.pi) * n; f = np.floor(a); h = lambda i, s: np.modf(np.abs(np.sin(i * 12.9898 + s) * 43758.5453))[0]; m = r <= R
    c = np.float32((116, 129, 105)) * (1 + .13 * (h(f, 1.) - .5) + .05 * np.sin(a * .7 + r))[..., None]; bas = np.clip((r - 10.95 - .35 * (h(f, 7.) - .5)) / .12, 0, 1)[..., None]; c = c * (1 - bas) + np.float32((62, 67, 65)) * bas
    c *= (1 - .42 * np.clip(1.25 - np.abs(a - np.round(a)) / n * 2 * math.pi * r / res, 0, 1))[..., None]; rang = np.abs((r * 1.3 + .5 * (f % 2)) % 1 - .5) < .05; c *= np.where(rang, .92, 1.)[..., None]
    e = np.clip((4.0 - r) / .08, 0, 1)[..., None]; c = c * (1 - e) + np.float32((54, 60, 68)) * e; g[w][m] = np.clip(c, 0, 255).astype(g.dtype)[m]

def paint(g, x0, y1, res):
    """上から見た絵 g に、とがり屋根の色をかく（面ごとに少し明るさを変え、角の線を明るく）"""
    for t in T_:
        if t.get('peint') == 'cuivre': cuivre(t, g, x0, y1, res); continue
        if not t.get('col'): continue
        R = t['roof'][0][0]; q = _grid(t, x0, y1, *g.shape[:2], res, R * 1.1)
        if q is None: continue
        w, X, Y, d, k = q; m = d <= R; a = np.arctan2(Y, X) - math.radians(t['f']); u = np.abs((a / (2 * math.pi / t['k']) + .5) % 1 - .5) * 2; rib = np.clip((u - 1) * math.pi / t['k'] * np.maximum(d, .05) / .10 + 1, 0, 1); o = np.float32(t['col']) * (1 + .035 * np.sin(k * 2.4))[..., None] * (1 + .16 * rib)[..., None]; g[w][m] = np.clip(o, 0, 255).astype(g.dtype)[m]
    return g
