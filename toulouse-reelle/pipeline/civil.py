"""土木の構造物: 護岸・擁壁（高い段差の壁）、水面、橋。
使い方: python3 civil.py <並列> <X,Y> [X,Y ...]     → $OUT/civ/X_Y.pkl"""
import sys, os
for k in ('OMP_NUM_THREADS', 'OPENBLAS_NUM_THREADS'): os.environ.setdefault(k, '1')
import json, pickle, math, time, numpy as np, cv2
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import *
import shapely, shapely.geometry as sg, shapely.affinity
from shapely.strtree import STRtree
from scipy.ndimage import distance_transform_edt, uniform_filter1d, binary_opening
CD = OUT + '/' + os.environ.get('CIV', 'civ'); O = np.array([E0, N0])

def vec(name):
    d = json.load(open(f'{RAW}/vec/{name}.json')); return d if isinstance(d, list) else d['features']

_W = None
def waters():
    """水面の多角形（BD TOPO）。川どうしは 1 つにつなぐ"""
    global _W
    if _W is None:
        p = f'{OUT}/water.pkl'
        if os.path.exists(p): _W = pickle.load(open(p, 'rb'))
        else:
            G = []
            for n in ('BDTOPO_V3_surface_hydrographique', 'BDTOPO_V3_plan_d_eau'):
                for f in vec(n):
                    q = f['properties']
                    if n.endswith('hydrographique') and (q.get('position_par_rapport_au_sol') or '0').startswith('-'): continue
                    g = shapely.force_2d(sg.shape(f['geometry'])).buffer(0)
                    if g.area > 30: G.append(g)
            U = shapely.union_all(G).buffer(.05).buffer(-.05); _W = [p for p in (U.geoms if hasattr(U, 'geoms') else [U]) if p.area > 60]; pickle.dump(_W, open(p, 'wb'))
    return _W

def fill_poly(P, x0, y1, r, H, W, v=1, M=None):
    M = np.zeros((H, W), np.uint8) if M is None else M
    for p in (P.geoms if hasattr(P, 'geoms') else [P]):
        if p.is_empty or p.geom_type != 'Polygon': continue
        f = lambda c: np.round(np.c_[(np.array(c.coords)[:, 0] - x0) / r - .5, (y1 - np.array(c.coords)[:, 1]) / r - .5] * 16).astype(np.int32)
        cv2.fillPoly(M, [f(p.exterior)] + [f(q) for q in p.interiors], v, cv2.LINE_8, 4)
    return M

def nn_fill(a):
    m = np.isnan(a)
    if not m.any(): return a
    if m.all(): return a
    i = distance_transform_edt(m, return_distances=False, return_indices=True); return a[tuple(i)]

def water_level(x0, y0, x1, y1, m=60):
    """0.5 m の格子の水面の高さ（水面の多角形の中だけ。外は nan）と、多角形の中 = 1 の絵"""
    a = (x0 - m, y0 - m, x1 + m, y1 + m); r = .5; H, W = int(round((a[3] - a[1]) / r)), int(round((a[2] - a[0]) / r)); bx = sg.box(*a); Q = [p.intersection(bx) for p in waters() if p.intersects(bx)]
    if not Q: return None, None
    M = np.zeros((H, W), np.uint8); Z = np.full((H, W), np.nan, np.float32); w = ras_window('wat', *a); g = ras_window('gnd', *a)
    for q in Q:
        k = fill_poly(q, a[0], a[3], r, H, W); kk = cv2.resize(k, (W // 2, H // 2), interpolation=cv2.INTER_AREA) > 0
        v = np.where(kk, w, np.nan)
        if np.isfinite(v).sum() > 30:                                       # 5 m の升目の中央値 → 補間
            s = 6; hh, ww = v.shape[0] // s, v.shape[1] // s; b = v[:hh * s, :ww * s].reshape(hh, s, ww, s).transpose(0, 2, 1, 3).reshape(hh, ww, -1); import warnings
            with warnings.catch_warnings(): warnings.simplefilter('ignore'); c = np.nanmedian(b, -1)
            c = nn_fill(c.astype(np.float32)); c = cv2.medianBlur(c, 3); c = cv2.GaussianBlur(c, (0, 0), .7); z = cv2.resize(c, (ww * s * 2, hh * s * 2), interpolation=cv2.INTER_LINEAR); z = cv2.copyMakeBorder(z, 0, H - z.shape[0], 0, W - z.shape[1], cv2.BORDER_REPLICATE)
        else:                                                               # 点のない小さな水面: まわりの地面の低い方
            e = cv2.dilate(k, np.ones((7, 7), np.uint8)) & ~k & 1; t = g[(e > 0) & np.isfinite(g)]; z = np.full((H, W), (np.percentile(t, 12) if len(t) else np.nanmedian(g)) - .15, np.float32)
        Z = np.where(k > 0, z, Z); M |= k
    import ruin as RU; g_ = shapely.affinity.translate(RU.GAP, E0, N0)
    if g_.intersects(bx): k = fill_poly(g_, a[0], a[3], r, H, W); Z = np.where((k > 0) & (M == 0), RU.WL + H0, Z).astype(np.float32); M |= k     # 昔の橋のアーチの下も水面
    c = int(m / r); return Z[c:-c, c:-c], M[c:-c, c:-c]

# ---------------------------------------------------------------- 高い段差をたどって壁にする
def chains(U, D, L):
    """上の段（U）と下の段の境目を、画素の縁に沿ってたどる。上の段が左。戻り値: 画素の角の座標の列"""
    H, W = U.shape; E = {}
    def put(a, b): E.setdefault(a, []).append(b)
    ok = lambda i, j, k, l: U[i, j] and not U[k, l] and min(D[i, j], D[k, l]) > 1.0 and L[i, j] - L[k, l] > .30 * max(D[i, j], D[k, l])
    ys, xs = np.nonzero(D > 1.0)
    for i, j in zip(ys, xs):
        if not (0 < i < H - 1 and 0 < j < W - 1) or not U[i, j]: continue
        if ok(i, j, i + 1, j): put((j, i + 1), (j + 1, i + 1))                # 南が低い → 東へ進む（左 = 北 = 上の段）
        if ok(i, j, i - 1, j): put((j + 1, i), (j, i))
        if ok(i, j, i, j + 1): put((j + 1, i + 1), (j + 1, i))
        if ok(i, j, i, j - 1): put((j, i), (j, i + 1))
    st = {}
    for a, bs in E.items():
        for b in bs: st[b] = st.get(b, 0) + 1
    out = []; starts = [a for a in E if st.get(a, 0) < len(E[a])] + list(E)
    for s in starts:
        while E.get(s):
            c = [s]; p = s
            while E.get(p): q = E[p].pop(); c.append(q); p = q
            if len(c) > 4: out.append(np.array(c, float))
    return out

def rdp(P, tol): return np.array(sg.LineString(P).simplify(tol).coords)

def fit_line(P, w, tol):
    """階段状の列 → 折れ線。区間ごとに直線を当て直し（w = 点の確かさ）、交点を角にする"""
    V = rdp(P, tol)
    if len(V) < 2: return V
    k = [int(np.argmin(np.hypot(*(P - v).T))) for v in V]; k[0] = 0; k[-1] = len(P) - 1; S = []
    for a, b in zip(k[:-1], k[1:]):
        a, b = min(a, b), max(a, b); q = P[a:b + 1]; e = P[b] - P[a]; e = e / max(np.hypot(*e), 1e-9)
        if len(q) < 4: S.append((q.mean(0), e)); continue
        ww = (w[a:b] + w[a + 1:b + 1]) / 2; q = (q[1:] + q[:-1]) / 2; ww = ww if ww.sum() > max(4, .12 * len(q)) and (ww > .3).any() and np.ptp(q[ww > .3] @ e) > .35 * np.ptp(q @ e) else np.ones(len(q)); r = np.ones(len(q))
        for _ in range(5):
            u_ = ww * r; c = (q * u_[:, None]).sum(0) / u_.sum(); u = np.linalg.svd((q - c) * np.sqrt(u_)[:, None], full_matrices=False)[2][0]; u = u if u @ e > 0 else -u; d = np.abs((q - c) @ np.array([-u[1], u[0]])); r = 1 / (1 + (d / .35) ** 2)
        S.append((c, u if u @ e > .9 else e))
    R = [S[0][0] + S[0][1] * ((P[0] - S[0][0]) @ S[0][1])]
    for (c0, u0), (c1, u1), v in zip(S[:-1], S[1:], V[1:-1]):
        x = u0[0] * u1[1] - u0[1] * u1[0]
        if abs(x) > .12: t = ((c1 - c0)[0] * u1[1] - (c1 - c0)[1] * u1[0]) / x; p = c0 + u0 * t; p = p if np.hypot(*(p - v)) < 2.5 * tol + 1 else v
        else: p = (c0 + u0 * ((v - c0) @ u0) + c1 + u1 * ((v - c1) @ u1)) / 2
        R.append(p)
    R.append(S[-1][0] + S[-1][1] * ((P[-1] - S[-1][0]) @ S[-1][1])); return np.array(R)

def join(C, gap=14.):
    """同じ向きに続く折れ線どうしをつなぐ"""
    C = [c for c in C]; ch = True
    while ch:
        ch = False
        for i in range(len(C)):
            for j in range(len(C)):
                if i == j or C[i] is None or C[j] is None: continue
                a, b = C[i], C[j]; d = b[0] - a[-1]; g = np.hypot(*d); ea = a[-1] - a[-2]; eb = b[1] - b[0]; la, lb = np.hypot(*ea), np.hypot(*eb); ea, eb = ea / max(la, 1e-9), eb / max(lb, 1e-9)
                if g < .8: C[i] = np.r_[a, b[1:]]; C[j] = None; ch = True; continue
                if g < min(gap, 3 + la + lb) and ea @ eb > .94 and d @ ea / g > .93 and abs(d @ np.array([-ea[1], ea[0]])) < 1.4: C[i] = np.r_[a, b]; C[j] = None; ch = True
        C = [c for c in C if c is not None]
    return C

_Q = None
def quays():
    """BD TOPO の護岸・擁壁の線"""
    global _Q
    if _Q is None:
        L = [np.array(l.coords)[:, :2] for f in vec('BDTOPO_V3_construction_lineaire') if f['properties']['nature'] in ('Quai', 'Mur de soutènement') for g in [shapely.force_2d(sg.shape(f['geometry']))] for l in (g.geoms if hasattr(g, 'geoms') else [g])]; L = [sg.LineString(l) for l in L if len(l) > 1]; _Q = (L, STRtree(L))
    return _Q

def snap(V, w):
    """すぐ横に BD TOPO の線があれば、その形（まっすぐで正確）を、測った位置にずらして使う"""
    from shapely.ops import substring
    s = sg.LineString(V); L, tr = quays(); n = max(3, int(s.length)); Q = np.array([s.interpolate((i + .5) / n * s.length).coords[0] for i in range(n)]); best = None
    for j in tr.query(s.buffer(4)):
        b = L[j]; t = np.array([b.project(sg.Point(q)) for q in Q]); inn = (t > .01) & (t < b.length - .01); c = np.array([b.interpolate(v).coords[0] for v in t]); d = Q - c; ds = np.hypot(*d.T); ok = inn & (ds < 3.2)
        if ok.mean() < .55: continue
        t0, t1 = t[ok].min(), t[ok].max(); sg_ = 1 if np.median(np.diff(t[ok])) > 0 else -1
        if best is None or ok.mean() > best[0]: best = (ok.mean(), b, t, ok, sg_, d)
    if best is None: return V
    _, b, t, ok, sg_, d = best; e = np.array([b.interpolate(min(v + .3, b.length)).coords[0] for v in t]) - np.array([b.interpolate(max(v - .3, 0)).coords[0] for v in t]); e = e / np.maximum(np.hypot(*e.T), 1e-9)[:, None]; off = float(np.median((d[:, 0] * -e[:, 1] + d[:, 1] * e[:, 0])[ok])); m = substring(b, t[ok].min(), t[ok].max()); m = m.offset_curve(off, join_style='mitre') if abs(off) > .02 else m
    if m.is_empty or m.geom_type != 'LineString': return V
    M = np.array(m.coords); M = M if sg_ > 0 else M[::-1]; i0, i1 = np.argmax(ok), len(ok) - 1 - np.argmax(ok[::-1]); h = [v for v in V if s.project(sg.Point(v)) < (i0 / n) * s.length - 1.5]; k = [v for v in V if s.project(sg.Point(v)) > ((i1 + 1) / n) * s.length + 1.5]; return np.array(h + list(M) + k)

def denotch(V, D=4.5, off=2.3):
    """まっすぐな壁の途中の小さな出入り（木で隠れた所の乱れ）を取る"""
    V = [np.array(v) for v in V]; ch = True
    while ch and len(V) > 3:
        ch = False
        for i in range(1, len(V) - 2):
            e = [V[i] - V[i - 1], V[i + 1] - V[i], V[i + 2] - V[i + 1]]; l = [np.hypot(*q) for q in e]
            if l[1] < D and l[0] > l[1] and l[2] > l[1] and (e[0] @ e[2]) / (l[0] * l[2]) > .955:
                n0 = np.array([-e[0][1], e[0][0]]) / l[0]
                if abs(e[1] @ n0) < off:
                    if i == 1 and l[0] < l[2]: V[0] = V[0] + n0 * (e[1] @ n0)
                    del V[i:i + 2]; ch = True; break
    return np.array(V)

def samp(A, x, y, a, r):
    """格子 A（範囲 a、細かさ r）を点で読む（最近傍）"""
    j = np.clip(((np.asarray(x) - a[0]) / r).astype(int), 0, A.shape[1] - 1); i = np.clip(((a[3] - np.asarray(y)) / r).astype(int), 0, A.shape[0] - 1); return A[i, j]

def level(x0, y0, x1, y1, m, foot):
    """段差を見るための面: 地面 + 水面 - 1.2 m。建物の中・橋の下は nan のまま"""
    import facades as F
    a = (x0 - m, y0 - m, x1 + m, y1 + m); g0 = ras_window('gnd', *a); H, W = g0.shape; wz, wm = water_level(*a); g = g0.copy(); art = np.zeros((H, W), bool)
    b = fill_poly(shapely.union_all([p for p in foot]) if foot else sg.Polygon(), a[0], a[3], .5, H, W) > 0; br = np.isfinite(ras_window('brg', *a)); br = cv2.resize(br.astype(np.uint8), (W, H), interpolation=cv2.INTER_AREA) > 0; br = cv2.morphologyEx(br.astype(np.uint8), cv2.MORPH_CLOSE, np.ones((5, 5), np.uint8)) > 0
    if wm is not None: g = np.where((wm > 0) & ~br, wz - 1.2, g)
    L = nn_fill(g).astype(np.float32); dn = distance_transform_edt(np.isnan(g)) * .5; art = (np.isnan(g) & (b | br)) | (dn > 6.); return L, art, a, wm, wz, g0, br, dn

def walls(X, Y, foot, T0=250):
    """戻り値: [dict(P (n,2), zu, zl, ph)]。P は L93 - 原点、左が上の段"""
    m = 40; L, art, a, wm, wz, g0, br, dn = level(X, Y, X + T0, Y + T0, m, foot); k3, k5 = np.ones((3, 3), np.uint8), np.ones((5, 5), np.uint8); st = cv2.dilate(L, k3) - cv2.erode(L, k3); hi, lo = cv2.dilate(L, k5), cv2.erode(L, k5); D = np.where((cv2.dilate((st > 1.0).astype(np.uint8), k3) > 0) & ~(cv2.dilate(art.astype(np.uint8), k3) > 0), hi - lo, 0); U = L > (hi + lo) / 2
    oth = np.nanmax(np.stack([np.nan_to_num(ras_window(k, *a), nan=-1e3) for k in ('oth', 'bld')]), 0); R = []; r = .5
    cf = np.clip(1.6 - cv2.dilate(dn.astype(np.float32), k3) / .7, 0, 1); C = []
    for c in chains(U, D, L):
        P = np.c_[a[0] + c[:, 0] * r, a[3] - c[:, 1] * r]; ln = np.hypot(*np.diff(P, axis=0).T).sum()
        if ln > 4.5: C.append(fit_line(P, samp(cf, P[:, 0], P[:, 1], a, .5), 1.7))
    for V in join(C):
        V = denotch(snap(V, None)); s = sg.LineString(V); q = np.array([s.interpolate(v).coords[0] for v in np.arange(0, s.length, 1.)]); s = s.simplify(.3 if samp(cf, q[:, 0], q[:, 1], a, .5).mean() > .6 else 1.2); V = np.array(s.coords)
        if s.length < 4: continue
        # 1 m ごとに上と下の高さ（壁から 1.3〜2 m 離れた所）
        n = max(2, int(math.ceil(s.length))); t = (np.arange(n) + .5) / n * s.length; Q = np.array([s.interpolate(v).coords[0] for v in t]); e = np.array([s.interpolate(min(v + .1, s.length)).coords[0] for v in t]) - np.array([s.interpolate(max(v - .1, 0)).coords[0] for v in t]); e /= np.maximum(np.hypot(*e.T), 1e-9)[:, None]; nl = np.c_[-e[:, 1], e[:, 0]]      # 左 = 上の段
        f = lambda A, d, rr=.5: samp(A, *(Q + nl * d).T, a, rr)
        zu = np.median([f(L, 1.1), f(L, 1.5), f(L, 1.9)], 0); zl = np.median([f(L, -1.1), f(L, -1.5), f(L, -1.9)], 0); med = lambda v, w=5: np.array([np.median(v[max(0, i - w):i + w + 1]) for i in range(n)]); zu, zl = med(zu), med(zl)
        if np.median(zu - zl) < 1.1: continue
        # 胸壁（パラペット）: 壁の上に、地面より 0.5〜1.4 m 高い点が続いているか
        o = np.max([f(oth, d, .25) for d in (-.35, -.1, .15, .4, .65)], 0) - zu; h = o[(o > .45) & (o < 1.6)]; wt = bool(wm is not None and np.mean(samp(wm, *(Q - nl * 1.3).T, a, .5)) > .5); ph = float(np.median(h)) if len(h) > .25 * n else (.92 if np.median(zu - zl) > 3.4 and not wt else 0.)
        R.append(dict(P=V - O, s=s.length, t=t, zu=zu - H0, zl=zl - H0, ph=round(ph, 2), water=wt))
    return R

def refine(w):
    """壁の線を、点群に写った段のふち（低い側から見て、はじめて高くなる所）に合わせる。まっすぐな区間ごとに、両端のずれを測る"""
    P = w['P']; n = len(P) - 1; d = np.diff(P, axis=0); l = np.hypot(*d.T); L = np.r_[0, np.cumsum(l)]; lo, hi = np.floor(P.min(0) - 4) + O, np.ceil(P.max(0) + 4) + O; a = (int(lo[0]), int(lo[1]), int(hi[0]), int(hi[1]))
    f = lambda k: np.nan_to_num(ras_window(k, *a) - H0, nan=-1e3); g = f('gnd').repeat(2, 0).repeat(2, 1); T = np.maximum(np.maximum(f('oth'), f('bld'))[:g.shape[0], :g.shape[1]], g); D = np.arange(-2.2, 2.3, .125); of = np.full((n, 2), np.nan); e = d / np.maximum(l, 1e-9)[:, None]; nn = np.c_[-e[:, 1], e[:, 0]]
    for i in range(n):
        if l[i] < 1.5: continue
        s = np.arange(.3, l[i] - .2, .25); q = P[i] + s[:, None] * e[i]; zu, zl = prof(w, L[i] + s); H = samp(T, *(np.moveaxis(q[:, None] + nn[i] * D[None, :, None], -1, 0) + O[:, None, None]), a, .25); up = H > (zl + (zu - zl) * .6)[:, None]; r = np.full(len(s), np.nan)
        for j in range(len(s)):
            c = [b for b in range(1, len(D) - 3) if up[j, b] and up[j, b:b + 3].sum() > 1 and not up[j, max(0, b - 4):b].any()]
            if c: r[j] = D[min(c, key=lambda b: abs(D[b]))] + .06                                       # 0.25 m の升目のいちばん高い点を見ているので、ふちは少し外に出る
        v = np.isfinite(r)
        if v.mean() < .5 or np.median(np.abs(r[v] - np.median(r[v]))) > .3 or abs(np.median(r[v])) > 1.7: continue
        m = np.median(r[v]); of[i] = m
        if l[i] > 5:                                                         # 長い壁は、少し斜めのこともある
            h = s < l[i] / 2; h1, h2 = r[v & h], r[v & ~h]
            if min(len(h1) / max(h.sum(), 1), len(h2) / max((~h).sum(), 1)) > .5:
                a1, a2 = np.median(h1), np.median(h2)
                if abs(a2 - a1) < .8: of[i] = a1 - (a2 - a1) / 2, a2 + (a2 - a1) / 2
    for i in range(n):                                                       # 測れない区間は、ほぼまっすぐ続く隣のずれを使う
        if np.isnan(of[i, 0]): k = [j for j in (i - 1, i + 1) if 0 <= j < n and np.isfinite(of[j, 0]) and e[i] @ e[j] > .9 and l[j] >= 1.5]; w_ = [of[j, 1 if j < i else 0] for j in k]; of[i] = (np.nan, np.nan) if not k else (np.mean(w_),) * 2
    of = np.nan_to_num(of); A, B = P[:-1] + nn * of[:, :1], P[1:] + nn * of[:, 1:]; Q = [A[0]]
    for i in range(n - 1):                                                   # 角 = 隣りあう線の交点
        u, v = B[i] - A[i], B[i + 1] - A[i + 1]; t = u[0] * v[1] - u[1] * v[0]; m = (B[i] + A[i + 1]) / 2
        if abs(t) > .15 * max(np.hypot(*u) * np.hypot(*v), 1e-9): k = A[i + 1] - A[i]; x = A[i] + u * (k[0] * v[1] - k[1] * v[0]) / t; m = x if np.hypot(*(x - P[i + 1])) < 2.6 else m
        Q.append(m)
    Q = np.array(Q + [B[-1]]); L2 = np.hypot(*np.diff(Q, axis=0).T).sum(); return dict(w, P=Q, s=float(L2), t=w['t'] * L2 / max(L[-1], 1e-6)) if sg.LineString(Q).is_simple else w

def corners(P, A, B):
    """区間ごとにずらした線（始点 A、終点 B）→ 角 = 隣りあう線の交点"""
    Q = [A[0]]
    for i in range(len(A) - 1):
        u, v = B[i] - A[i], B[i + 1] - A[i + 1]; t = u[0] * v[1] - u[1] * v[0]; m = (B[i] + A[i + 1]) / 2
        if abs(t) > .15 * max(np.hypot(*u) * np.hypot(*v), 1e-9): k = A[i + 1] - A[i]; x = A[i] + u * (k[0] * v[1] - k[1] * v[0]) / t; m = x if np.hypot(*(x - P[i + 1])) < 2.6 else m
        Q.append(m)
    return np.array(Q + [B[-1]])

def parapets(w, A, others=(), spurs=None):
    """胸壁・手すりの点（上の段の地面より 0.3〜1.4 m 高い、細い帯）に壁の線を合わせ、帯が線の先まで続いていれば、そこまで延ばす。A: 点群 (n, 4)（原点からの x, y, z と種類）。spurs に、角の先へまっすぐ続く胸壁も足す"""
    P = np.asarray(w['P'], float); n = len(P) - 1; d = np.diff(P, axis=0); l = np.hypot(*d.T); L = np.r_[0, np.cumsum(l)]; e = d / np.maximum(l, 1e-9)[:, None]; nn = np.c_[-e[:, 1], e[:, 0]]; of = np.full(n, np.nan); near = lambda p, q, m: A[(A[:, 0] > min(p[0], q[0]) - m) & (A[:, 0] < max(p[0], q[0]) + m) & (A[:, 1] > min(p[1], q[1]) - m) & (A[:, 1] < max(p[1], q[1]) + m)]
    for i in range(n):
        if l[i] < 1.5: continue
        r = near(P[i], P[i + 1], 2.); u, v = (r[:, :2] - P[i]) @ e[i], (r[:, :2] - P[i]) @ nn[i]; a, b = prof(w, L[i] + np.clip(u, 0, l[i])); h = r[:, 2] - a; m0 = (u > .15) & (u < l[i] - .15) & (np.abs(v) < 1.9)
        for face in (0, 1):                                                  # 1: 手すりの点が足りない時は、下の段から見えている壁の面の点も使う
            m = m0 & (h < 1.4) & ((h > .3) if not face else (r[:, 3] != 2) & (r[:, 2] > b + .35) & (a - b > .6)); U, V = u[m], v[m]; gr = np.isin(r[m, 3], (3, 4, 5))
            if len(V) < 6: continue
            t = np.arange(-1.9, 1.91, .05); c = np.convolve([(np.abs(V - x) < .2).sum() for x in t], np.ones(3) / 3, 'same'); k = [j for j in range(1, len(t) - 1) if c[j] >= c[j - 1] and c[j] >= c[j + 1] and c[j] >= .5 * c.max()]; x = t[min(k, key=lambda j: abs(t[j] - TH / 2))] if k else t[int(c.argmax())]; g = np.abs(V - x) < .25
            if g.sum() >= (1.6 if face else 2.2) * l[i] and g.mean() > .35 and len(np.unique((U[g] * 2).astype(int))) > .5 * math.ceil(l[i] * 2) and gr[g].mean() < .6: of[i] = float(np.median(V[g])) - (.05 if face else TH / 2); break
        if abs(np.nan_to_num(of[i])) > .3:                                   # 動かした後も、上の段の地面は左に、下の段の地面は右にあること
            q = r[r[:, 3] == 2]; u, v = (q[:, :2] - P[i]) @ e[i], (q[:, :2] - P[i]) @ nn[i]; m = (u > .15) & (u < l[i] - .15) & (np.abs(v) < 2.); u, v, z = u[m], v[m], q[m, 2]; a, b = prof(w, L[i] + u); st = a - b; k = st > .35; hi = z - b > .5 * st; bad = lambda o: int((k & (v > o + TH + .05) & ~hi).sum() + (k & (v < o - .05) & hi).sum())
            if bad(of[i]) > bad(0.) + max(3, .04 * k.sum()): of[i] = np.nan
    ok = np.isfinite(of); mv = np.where(np.abs(np.nan_to_num(of)) > .3, np.nan_to_num(of), 0.)
    for i in range(n):                                                       # 測れない短い区間は、ほぼまっすぐ続く隣と同じだけ動かす
        if not ok[i]: k = [mv[j] for j in (i - 1, i + 1) if 0 <= j < n and ok[j] and e[i] @ e[j] > .9]; mv[i] = np.mean(k) if k else 0.
    if np.any(mv): Q = corners(P, P[:-1] + nn * mv[:, None], P[1:] + nn * mv[:, None]); w = dict(w, P=Q, s=float(np.hypot(*np.diff(Q, axis=0).T).sum())) if sg.LineString(Q).is_simple else w; w['t'] = w['t'] * w['s'] / max(L[-1], 1e-6)
    def go(p, u, nl, turn=0):
        """端 p から向き u へ、帯をたどる: [(先への長さ, 横ずれ, 上の段, 下の段)]"""
        r = near(p, p + u * 26, 2.2); a, v, z, c = (r[:, :2] - p) @ u, (r[:, :2] - p) @ nl, r[:, 2], r[:, 3]; vt, R, miss, zz = TH / 2, [], 0, (np.nan, np.nan)
        for s in np.arange(0, 25, .5):
            if others and any(o.distance(sg.Point(p + u * (s + .25))) < .7 for o in others): break
            m = (a >= s - .25) & (a < s + .75) & (c == 2); q = [z[m & (v > vt + .35) & (v < vt + 1.7)], z[m & (v < vt - .35) & (v > vt - 1.7)]]; zz = tuple(float(np.median(b)) if len(b) > 2 else y for b, y in zip(q, zz)); b = np.nanmax(zz) if np.isfinite(zz).any() else np.nan
            if turn == 0 and np.isfinite(zz).all() and zz[0] < zz[1] - .12 or turn and len(R) > 3 and np.isfinite(zz).all() and (zz[0] - zz[1]) * np.median([q[2] - q[3] for q in R]) < 0 and abs(zz[0] - zz[1]) > .12: break      # 上と下が入れかわる所で終わる
            m = (a >= s) & (a < s + .5); h = z - b; k = m & (h > .25) & (h < 1.5) & (np.abs(v - vt) < .3); o = m & (h > .25) & (h < 1.5) & (np.abs(v - vt) >= .3) & (np.abs(v - vt) < 1.2); up = m & (h > 1.6) & (h < 4.5) & (np.abs(v - vt) < .4)
            if np.isfinite(zz).all() and k.sum() >= 4 and o.sum() <= .8 * k.sum() and up.sum() <= .4 * k.sum(): vt = .7 * vt + .3 * float(np.median(v[k])); R.append((s + .25, vt, *zz)); miss = 0
            else:
                miss += 1
                if miss > 2 or not R and s > .9: break
        return R if len(R) > 2 else []
    P = w['P'].copy(); t, zu, zl = map(np.asarray, (w['t'], w['zu'], w['zl'])); e = np.diff(P, axis=0); l = np.hypot(*e.T); e /= np.maximum(l, 1e-9)[:, None]; P0 = P.copy(); e0 = e.copy()
    for i in range(len(e0) - 1) if spurs is not None else ():                                  # 角の先
        if e0[i] @ e0[i + 1] > .8: continue
        for u, g in ((e0[i], ok[i]), (-e0[i + 1], ok[i + 1])):
            R = go(P0[i + 1] + u * .3, u, np.array([-u[1], u[0]]) * (1 if u is e0[i] or np.allclose(u, e0[i]) else -1), 1) if g else []
            if not R: continue
            a = np.array(R); f = 1 if np.allclose(u, e0[i]) else -1; nl = np.array([-u[1], u[0]]) * f; up = np.median(a[:, 2] - a[:, 3]) > -.02; c = P0[i + 1] + nl * (a[0, 1] - TH / 2); end = P0[i + 1] + u * (a[-1, 0] + .55) + nl * (a[-1, 1] - TH / 2); S = float(np.hypot(*(end - c))); tt = a[:, 0] + .3
            if not up: c, end = c + nl * TH, end + nl * TH                                     # 上の段が反対がわ
            rev = (f < 0) == up; Z = np.c_[np.maximum(a[:, 2], a[:, 3]), np.minimum(a[:, 2], a[:, 3])]; spurs.append(dict(w, P=np.array([end, c] if rev else [c, end]), s=S, t=(S - tt)[::-1] if rev else tt, zu=Z[::-1, 0] if rev else Z[:, 0], zl=Z[::-1, 1] if rev else Z[:, 1]))
    if ok[-1] or w['ph']:
        nl = np.array([-e[-1][1], e[-1][0]]); R = go(P[-1], e[-1], nl)
        if R: a = np.array(R); S = w['s']; end = P[-1] + e[-1] * (a[-1, 0] + .25) + nl * (a[-1, 1] - TH / 2); P = np.r_[P, end[None]]; t = np.r_[t, S + a[:, 0]]; zu = np.r_[zu, np.maximum(a[:, 2], a[:, 3])]; zl = np.r_[zl, np.minimum(a[:, 2], a[:, 3])]
    if ok[0] or w['ph']:
        nl = np.array([-e[0][1], e[0][0]]); R = go(P[0], -e[0], nl)
        if R: a = np.array(R)[::-1]; S = a[0, 0] + .25; end = P[0] - e[0] * S + nl * (a[0, 1] - TH / 2); P = np.r_[end[None], P]; t = np.r_[S - a[:, 0], t + S]; zu = np.r_[np.maximum(a[:, 2], a[:, 3]), zu]; zl = np.r_[np.minimum(a[:, 2], a[:, 3]), zl]
    return dict(w, P=P, s=float(np.hypot(*np.diff(P, axis=0).T).sum()), t=t, zu=zu, zl=zl) if sg.LineString(P).is_simple else w

def split(w, A):
    """胸壁があるはずなのに、点群では何も立っていない所（車の坂の口など）を切る。段差が 0.6 m 以上あれば、胸壁のない壁として残す → [壁, …]"""
    if w['ph'] < .25 or w['s'] < 3: return [w]
    P = np.asarray(w['P'], float); L = np.r_[0, np.cumsum(np.hypot(*np.diff(P, axis=0).T))]; n = max(3, int(round(L[-1] / .5))); s = (np.arange(n) + .5) / n * L[-1]; at = lambda v: np.c_[np.interp(v, L, P[:, 0]), np.interp(v, L, P[:, 1])]; Q = at(s); e = at(np.minimum(s + .1, L[-1])) - at(np.maximum(s - .1, 0)); e /= np.maximum(np.hypot(*e.T), 1e-9)[:, None]; zu, zl = prof(w, s); st = np.zeros((n, 5))
    from scipy.spatial import cKDTree
    lo, hi = P.min(0) - 2.5, P.max(0) + 2.5; r = A[(A[:, 0] > lo[0]) & (A[:, 0] < hi[0]) & (A[:, 1] > lo[1]) & (A[:, 1] < hi[1])]
    if len(r) < 20: return [w]
    T = cKDTree(r[:, :2])
    for k, J in enumerate(T.query_ball_point(Q, 1.75)):
        if not J: continue
        q = r[J]; d = q[:, :2] - Q[k]; u = d @ e[k]; v = d @ np.array([-e[k][1], e[k][0]]); a = np.abs(u) < .3; h = q[:, 2] - zu[k]; g1, g2 = a & (q[:, 3] == 2) & (v > .6) & (v < 1.6), a & (q[:, 3] == 2) & (v < -.3) & (v > -1.3)
        st[k] = (a & (h > .25) & (h < 1.6) & (np.abs(v - TH / 2) < .55)).sum(), g1.sum(), g2.sum(), np.median(q[g1, 2]) if g1.any() else np.nan, np.median(q[g2, 2]) if g2.any() else np.nan
    f = lambda a: uniform_filter1d(a, 7, mode='nearest'); none = (f(st[:, 0]) < .45) & (f(st[:, 1]) > 3.) & (f(st[:, 2]) > 3.); step = np.nan_to_num(st[:, 3] - st[:, 4], nan=9.); none = binary_opening(none, np.ones(5)) if none.sum() < n else none; lo_ = uniform_filter1d(st[:, 0], 3, mode='nearest') < 1.4
    for _ in range(12): g = none.copy(); g[1:] |= none[:-1]; g[:-1] |= none[1:]; none = none | g & lo_ & (st[:, 1] > 1) & (st[:, 2] > 1)      # 立っている物のない所まで広げる
    if not none.any(): return [w]
    O, k = [], 0
    while k < n:
        j = k
        while j + 1 < n and none[j + 1] == none[k]: j += 1
        a, b = s[k] - L[-1] / n / 2, s[j] + L[-1] / n / 2; bad = none[k] and np.nanmedian(step[k:j + 1]) < .6
        if b - a > .8 and not bad: m = (L > a + .05) & (L < b - .05); t = (np.arange(max(2, int(math.ceil(b - a)))) + .5) / max(2, int(math.ceil(b - a))) * (b - a); O.append(dict(w, P=np.r_[at(np.array([a])), P[m], at(np.array([b]))], s=float(b - a), t=t, zu=np.interp(a + t, w['t'], w['zu']), zl=np.interp(a + t, w['t'], w['zl']), ph=0. if none[k] else w['ph']))
        k = j + 1
    return O

# 段差が低くて（または途中に階段があって）見つからない壁を、航空写真と点群を見て手で足す: 線（左が上の段）, 上の高さ, 下の高さ, 胸壁の高さ
HAND = [([(795.75, 134.95), (784.55, 126.75)], 15.65, 14.12, .92), ([(783.0, 124.05), (785.15, 118.65)], 15.65, 14.42, .92)]                          # サンテティエンヌ広場の石垣（すみの泉の両わき）
OUTW = [(784.6, 125.8, 791.5, 130.7)]                                          # 手で直したので使わない壁（両はしの点）
def hand(X, Y):
    o = []
    for P, zu, zl, ph in HAND:
        P = np.array(P); m = P.mean(0) + O
        if X <= m[0] < X + 250 and Y <= m[1] < Y + 250: s = float(np.hypot(*np.diff(P, axis=0).T).sum()); n = max(2, int(math.ceil(s))); o.append(refine(dict(P=P, s=s, t=(np.arange(n) + .5) / n * s, zu=np.full(n, zu), zl=np.full(n, zl), ph=ph, water=False)))
    return o
def handed(w): a, b = w['P'][0], w['P'][-1]; return any(np.hypot(*(p - q[:2])) < 1.5 and np.hypot(*(r - q[2:])) < 1.5 for q in OUTW for p, r in ((a, b), (b, a)))

def dedupe(R):
    """重なってたどられた壁は、高い方だけ残す"""
    R = sorted(R, key=lambda w: -float(np.median(w['zu'] - w['zl'])) * w['s']); K = []
    for w in R:
        s = sg.LineString(w['P'])
        for k in K:
            if s.length < .5: break
            q = k['_b']
            if s.intersects(q): s = s.difference(q); s = max(s.geoms, key=lambda g: g.length) if hasattr(s, 'geoms') and len(s.geoms) else s
        if s.is_empty or s.geom_type != 'LineString' or s.length < 3.5: continue
        if s.length < w['s'] - .3:                                         # 残った所だけにする
            o = sg.LineString(w['P']); t = (np.arange(max(2, int(math.ceil(s.length)))) + .5) / max(2, int(math.ceil(s.length))) * s.length; q = [o.project(s.interpolate(v)) for v in t]; w = dict(w, P=np.array(s.coords), s=s.length, zu=np.interp(q, w['t'], w['zu']), zl=np.interp(q, w['t'], w['zl']), t=t)
        w['_b'] = sg.LineString(w['P']).buffer(.9, cap_style='flat'); K.append(w)
    for w in K: w.pop('_b')
    return K

TH = .42
def prof(w, t): return np.interp(t, w['t'], w['zu']), np.interp(t, w['t'], w['zl'])

def record(w):
    """壁 1 本 → 建物と同じ形の記録（外の面・内の面・天端）。60 m ごとに切る"""
    P = w['P']; L = np.r_[0, np.cumsum(np.hypot(*np.diff(P, axis=0).T))]; N = []; T = []
    for i in range(len(P) - 1):
        k = max(1, int(math.ceil((L[i + 1] - L[i]) / 7.)))
        for j in range(k): N.append(P[i] + (P[i + 1] - P[i]) * j / k); T.append(L[i] + (L[i + 1] - L[i]) * j / k)
    N.append(P[-1]); T.append(L[-1]); N = np.array(N); T = np.array(T); e = np.diff(N, axis=0); e /= np.maximum(np.hypot(*e.T), 1e-9)[:, None]; nn = np.c_[-e[:, 1], e[:, 0]]; M = np.zeros_like(N)
    for i in range(len(N)):                                                 # 内側の線（留め継ぎ）
        a = nn[max(i - 1, 0)]; b = nn[min(i, len(nn) - 1)]; c = a + b; c = c / max(np.hypot(*c), 1e-6); M[i] = N[i] + c * min(TH / max(c @ a, .35), 1.1)
    zu, zl = prof(w, T); top = zu + (np.interp(T, w['t'], w['pt']) if 'pt' in w else w['ph'] if w['ph'] else .03); bot = zl - .9; out = []; k0 = 0
    while k0 < len(N) - 1:
        k1 = k0 + 1
        while k1 < len(N) - 1 and T[k1 + 1] - T[k0] <= 62: k1 += 1
        F = []; v = lambda p, z: [p[0], p[1], z]; pg = sg.Polygon(np.r_[N[k0:k1 + 1], M[k0:k1 + 1][::-1]])
        if pg.is_valid and pg.area > .3:
            for i in range(k0, k1):
                j = i + 1; F.append([np.array([v(N[i], bot[i]), v(N[j], bot[j]), v(N[j], top[j]), v(N[i], top[i])])]); F.append([np.array([v(M[j], bot[j]), v(M[i], bot[i]), v(M[i], top[i]), v(M[j], top[j])])]); F.append([np.array([v(N[i], top[i]), v(N[j], top[j]), v(M[j], top[j]), v(M[i], top[i])])])
            F.append([np.array([v(M[k0], bot[k0]), v(N[k0], bot[k0]), v(N[k0], top[k0]), v(M[k0], top[k0])])]); F.append([np.array([v(N[k1], bot[k1]), v(M[k1], bot[k1]), v(M[k1], top[k1]), v(N[k1], top[k1])])])
            out.append(dict(id=-3, attr=dict(src='civ', quay=True, water=w['water'], ph=w['ph']), poly=shapely.wkb.dumps(shapely.affinity.translate(pg, E0, N0)), zg=float(np.median(zl[k0:k1 + 1])), zmin=float(zl[k0:k1 + 1].min()), cov=1., meshes=[F], h=float((top - zl)[k0:k1 + 1].max())))
        k0 = k1
    return out

# ---------------------------------------------------------------- 橋
def outline(m, a, r):
    """床版の画素 → 多角形"""
    ct, hi = cv2.findContours(cv2.resize(m, None, fx=2, fy=2, interpolation=cv2.INTER_NEAREST), cv2.RETR_CCOMP, cv2.CHAIN_APPROX_NONE); f = lambda q: np.c_[a[0] + (q[:, 0, 0] + .5) * r / 2, a[3] - (q[:, 0, 1] + .5) * r / 2]; e = max((q for q, z in zip(ct, hi[0]) if z[3] < 0), key=cv2.contourArea)
    pg = sg.Polygon(f(e), [f(q) for q, z in zip(ct, hi[0]) if z[3] >= 0 and cv2.contourArea(q) > 24 / (r * r / 4)]).buffer(.12).simplify(.45); pg = pg if pg.is_valid else pg.buffer(0); return max(pg.geoms, key=lambda q: q.area) if hasattr(pg, 'geoms') else pg

def bar(u, L):
    """向き u、長さ L 画素の線（閉じる処理の型）"""
    k = int(L) | 1; q = np.zeros((k, k), np.uint8); c = (k - 1) / 2; d = np.array([u[0], -u[1]]) * c; cv2.line(q, tuple(np.round(c - d).astype(int).tolist()), tuple(np.round(c + d).astype(int).tolist()), 1, 1); return q

def heal(m, u, g, r):
    """木の枝の下で点が欠けた所を、橋の向きに閉じる（下に地面の点が見えている所は、本当のすき間なので閉じない）"""
    p = 70; M = cv2.copyMakeBorder(m, p, p, p, p, cv2.BORDER_CONSTANT); c = cv2.morphologyEx(M, cv2.MORPH_CLOSE, bar(u, 30 / r))[p:-p, p:-p]; ad = (c > 0) & (m == 0) & np.isnan(g); k, lab, st, _ = cv2.connectedComponentsWithStats(ad.astype(np.uint8), connectivity=4); o = m.copy()
    for i in range(1, k):
        if st[i, 4] * r * r > 1.5: o[lab == i] = 1
    o = cv2.morphologyEx(cv2.copyMakeBorder(o, 9, 9, 9, 9, cv2.BORDER_CONSTANT), cv2.MORPH_CLOSE, np.ones((3, 3), np.uint8))[9:-9, 9:-9]; o = cv2.morphologyEx(o, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8)); k, lab, st, _ = cv2.connectedComponentsWithStats(o, connectivity=4); return (lab == 1 + int(st[1:, 4].argmax())).astype(np.uint8)

def outer(R0=2900., R1=5300., S=2500, m=500):
    """外がわ（R0〜R1）の橋を、2.5 km 四方ずつ作って bridges.pkl に足す"""
    cx, cy = PONT_NEUF; f = f'{OUT}/bridges.pkl'; O = [b for b in pickle.load(open(f, 'rb')) if b['dist'] <= R0]; k = int(R1 // S) + 1
    for i in range(-k, k):
        for j in range(-k, k):
            a = [math.floor(v / 250) * 250 for v in (cx + i * S, cy + j * S)]; d = math.hypot(max(a[0] - cx, 0, cx - a[0] - S), max(a[1] - cy, 0, cy - a[1] - S))
            if d > R1: continue
            B = bridges(R1, (a[0] - m, a[1] - m, a[0] + S + m, a[1] + S + m)); B = [b for b in B if a[0] <= b['c'][0] < a[0] + S and a[1] <= b['c'][1] < a[1] + S and R0 < b['dist'] <= R1]; O += B; print(i, j, len(B), len(O), flush=True)
    pickle.dump(O, open(f + '~', 'wb')); os.replace(f + '~', f)

_TOPB = {}
def on_top(b):
    """この橋では、上の面（床）の写真を地面の絵に使うか。線路だけの橋は、下の道の方を使う（名前のある橋は、トラムと道がいっしょに通る）。歩道橋は、下がおもに水の時だけ床を使う"""
    k = tuple(b['c'])
    if k not in _TOPB: p = shapely.make_valid(b['poly']); _TOPB[k] = b['clear'] >= .8 and (b['type'] == 'road' or b['type'] == 'rail' and (b['name'] or '').startswith('PONT') or b['type'] == 'foot' and sum(p.intersection(w).area for w in waters() if w.intersects(p)) > .4 * p.area)
    return _TOPB[k]

def top(x0, y0, x1, y1):
    """道の面の高さ（標高、.5 m の格子、行 0 = 北）: 橋の床がある所は床、ほかは地面。路面の写真を投影する時や、橋の上の物の足もとに使う"""
    g = ras_window('gnd', x0, y0, x1, y1); H, W = g.shape
    for b in all_bridges():
        a = b['a']
        if a[0] >= x1 or a[2] <= x0 or a[1] >= y1 or a[3] <= y0 or not on_top(b): continue
        m = fill_poly(b['poly'].buffer(.25, join_style='mitre'), x0, y1, .5, H, W) > 0
        if not m.any(): continue
        i, j = np.nonzero(m); z = b['z'] + H0; q = z[np.clip(i + int(round((a[3] - y1) / .5)), 0, z.shape[0] - 1), np.clip(j + int(round((x0 - a[0]) / .5)), 0, z.shape[1] - 1)]; o = g[i, j]; ex, ny = x0 + (j + .5) * .5, y1 - (i + .5) * .5; import rivers as RV; rv = RV.of(b)
        if rv is not None: t = np.stack([ex - E0, ny - N0], -1) @ rv['d'] - rv['o'] @ rv['d']; q = np.where((t > rv['t0']) & (t < rv['t1']), RV.zt(rv, b, ex, ny, .3) + H0, q)                  # 歩道が大きく高くなっている橋（サン＝ピエール橋）。12 cm ほどの縁石は、写真を投影する時は無い物とする方が、線が波うたない
        g[i, j] = np.where(np.isfinite(o), np.fmax(o, q), q)
    return g

def rim(x, y, r=.8):
    """点（L93）が、橋の床の長い方のふち（手すりの線）から r m 以内か。手すりの子柱を、車止めと見まちがえないため"""
    x, y = np.atleast_1d(np.asarray(x, float)), np.atleast_1d(np.asarray(y, float)); o = np.zeros(len(x), bool)
    if not len(x): return o
    P = shapely.points(x, y)
    for b in all_bridges():
        a = b['a']
        if a[0] - 3 > x.max() or a[2] + 3 < x.min() or a[1] - 3 > y.max() or a[3] + 3 < y.min() or not on_top(b): continue
        u = np.asarray(b['u'], float)[:2]; u = u / max(np.hypot(*u), 1e-9); L = []
        for g in getattr(b['poly'], 'geoms', [b['poly']]):
            q = np.array(g.exterior.coords)[:, :2]; e = np.diff(q, axis=0); k = np.abs(e @ u) > .8 * np.maximum(np.hypot(e[:, 0], e[:, 1]), 1e-9); L += [shapely.LineString(q[i:i + 2]) for i in np.flatnonzero(k)]
        if L: o |= shapely.distance(shapely.MultiLineString(L), P) < r
    return o

def deck_class(x, y):
    """橋の床の種類の図: 0 分からない・橋ではない 1 車道 2 歩道（横の断面を測った、川の 4 本の橋だけ）。x, y は L93 の格子"""
    import rivers as RV, pontneuf as PN; c = np.zeros(np.shape(x), np.uint8)
    for b in all_bridges():
        a, rv = b['a'], RV.of(b)
        if not (b.get('special') or rv is not None) or a[0] >= np.max(x) or a[2] <= np.min(x) or a[1] >= np.max(y) or a[3] <= np.min(y): continue
        if b.get('special'): d = np.stack([x - PN.C0[0], y - PN.C0[1]], -1); t, w = d @ PN.D, d @ PN.N; m = shapely.contains_xy(PN.floor().buffer(.6), x, y); w0, w1 = PN.mid(t) - 4.965, PN.mid(t) + 4.965
        else: d = np.stack([x - E0, y - N0], -1) - rv['o']; t, w = d @ rv['d'], d @ rv['n']; m = (t > rv['t0']) & (t < rv['t1']) & (np.abs(w) < rv['W'] + .6); w0, w1 = rv['road']
        c[m] = np.where((w > w0) & (w < w1), 1, 2)[m]
    return c

def bridges(R=2900., win=None):
    """点群の「橋」の点のかたまり → 床版の形・高さ・下の地面。全体を 1 度に作って $OUT/bridges.pkl に置く"""
    r = .5; cx, cy = PONT_NEUF; x0, y0, x1, y1 = win or [math.floor((v) / 250) * 250 for v in (cx - R, cy - R, cx + R + 250, cy + R + 250)]; n = int(round((y1 - y0) / r)), int(round((x1 - x0) / r)); b = np.full(n, np.nan, np.float32)
    for X in range(x0, x1, 250):
        for Y in range(y0, y1, 250):
            q = ras_window('brg', X, Y, X + 250, Y + 250); q = np.fmax(np.fmax(q[::2, ::2], q[1::2, ::2]), np.fmax(q[::2, 1::2], q[1::2, 1::2])); i, j = int((y1 - Y - 250) / r), int((X - x0) / r); b[i:i + 500, j:j + 500] = q
    import decks as DK; DK.fill(b, x0, y1, r, ras_window)
    M = cv2.morphologyEx(np.isfinite(b).astype(np.uint8), cv2.MORPH_CLOSE, np.ones((5, 5), np.uint8)); M = cv2.morphologyEx(M, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8)); k, lab, st, cen = cv2.connectedComponentsWithStats(M, connectivity=4); out = []
    rd = [(sg.shape(f['geometry']), f['properties']) for f in vec('BDTOPO_V3_troncon_de_route')]; rl = [(sg.shape(f['geometry']), dict(rail=True, **f['properties'])) for f in vec('BDTOPO_V3_troncon_de_voie_ferree')]; ln = [(shapely.force_2d(g), p) for g, p in rd + rl]; tr = STRtree([g for g, _ in ln])
    for c in range(1, k):
        if st[c, 4] * r * r < 24: continue
        j0, i0, w, h = st[c, :4]; p = 60; i1, j1 = min(n[0], i0 + h + p), min(n[1], j0 + w + p); i0, j0 = max(0, i0 - p) // 2 * 2, max(0, j0 - p) // 2 * 2; i1, j1 = i1 // 2 * 2, j1 // 2 * 2; m = (lab[i0:i1, j0:j1] == c).astype(np.uint8); a = (x0 + j0 * r, y1 - i1 * r, x0 + j1 * r, y1 - i0 * r)
        if math.hypot((a[0] + a[2]) / 2 - cx, (a[1] + a[3]) / 2 - cy) > R + 200: continue
        pg = outline(m, a, r)
        # 向き: 上を通る道・線路。なければ細長い向き
        L = [(ln[i][0].intersection(pg), ln[i][1]) for i in tr.query(pg) if ln[i][0].intersects(pg) and not str(ln[i][1].get('position_par_rapport_au_sol') or '0').startswith('-')]; L = [q for q in L if q[0].length > 3]; up = [q for q in L if str(q[1].get('position_par_rapport_au_sol') or '0') not in ('0', 'None')]; L = up or L; rc = np.array(pg.minimum_rotated_rectangle.exterior.coords); e0, e1 = rc[1] - rc[0], rc[2] - rc[1]; u = e0 if np.hypot(*e0) > np.hypot(*e1) else e1; ty = 'road'
        if L:
            g, q = max(L, key=lambda q: q[0].length); g = max(g.geoms, key=lambda x: x.length) if hasattr(g, 'geoms') else g; z = np.array(g.coords); v = z[-1] - z[0]; ty = 'rail' if any(q.get('rail') for _, q in L) else ('foot' if all((q.get('nature') or '') in ('Sentier', 'Chemin', 'Escalier', 'Piste cyclable', 'Voie verte') for _, q in L) else 'road')
            if np.hypot(*v) > 4: u = v
        u = u / np.hypot(*u); g0 = ras_window('gnd', *a); m1 = heal(m, u, g0, r); bb = b[i0:i1, j0:j1].copy()
        if (m1 != m).any(): m = m1; pg = outline(m, a, r)
        z0 = nn_fill(np.where(m > 0, bb, np.nan)); z = np.where(m > 0, bb, np.nan); nb = np.isnan(z) & np.isfinite(g0) & (np.abs(g0 - z0) < .5); z = np.where(nb, g0, z); z = nn_fill(z);        # たもとでは、まわりの地面の高さにつなぐ
        z = cv2.medianBlur(z.astype(np.float32), 5); z = cv2.GaussianBlur(cv2.medianBlur(z, 5), (0, 0), 1.2)
        # 下の地面: 橋と直角の向きに、両側の地面（水面）をつなぐ
        g = ras_window('gnd', *a); wz, wm = water_level(*a); g = np.where((wm > 0), wz - 1.2, g) if wm is not None else g; m2 = cv2.dilate(m, np.ones((3, 3), np.uint8)); g[m2 > 0] = np.nan; g = np.where((np.isnan(g)) & (m2 == 0) & (distance_transform_edt(np.isnan(g)) < 5), nn_fill(g), g); H, W = m.shape; ii, jj = np.nonzero(m2); v = np.array([-u[1], u[0]]); S = []
        for sgn in (1, -1):
            zz = np.full(len(ii), np.nan); dd = np.full(len(ii), 1e3); act = np.ones(len(ii), bool)
            for q in np.arange(1, 90, 1.):
                y = np.round(ii[act] - v[1] * sgn * q).astype(int); x = np.round(jj[act] + v[0] * sgn * q).astype(int); ok = (y >= 0) & (y < H) & (x >= 0) & (x < W); val = np.full(len(y), np.nan); val[ok] = g[y[ok], x[ok]]; t = np.nonzero(act)[0]; hit = np.isfinite(val); low = hit & (val < z[ii[t], jj[t]] - 1.2); zz[t[low]] = val[low]; dd[t[low]] = q; act[t[hit]] = False                  # 床と同じ高さの地面 = 橋のたもと。下の地面ではない
                if not act.any(): break
            # 橋の向きに 9 m の幅で見て、低い方の値にそろえる（のり面や植え込みの高い点に引っぱられない）
            s_ = jj * u[0] - ii * u[1]; b_ = np.round((s_ - s_.min()) / 2).astype(int); k_ = np.isfinite(zz)
            if k_.any():
                nb_ = b_.max() + 1; lo = np.full(nb_, np.nan)
                for t in range(nb_):
                    q_ = k_ & (np.abs(b_ - t) <= 5)
                    if q_.any(): lo[t] = np.percentile(zz[q_], 30)
                t = np.nonzero(np.isfinite(lo))[0]; lo = np.interp(np.arange(nb_), t, lo[t]); zz = np.where(k_ & (np.abs(zz - lo[b_]) > .45), lo[b_], zz)
            S.append((zz, dd))
        (za, da), (zb, db) = S; w_ = np.where(np.isnan(za), 0, np.where(np.isnan(zb), 1, db / (da + db))); un = np.nan_to_num(za) * w_ + np.nan_to_num(zb) * (1 - w_); un[np.isnan(za) & np.isnan(zb)] = np.nan; G = np.full((H, W), np.nan, np.float32); G[ii, jj] = un; G = np.where(m2 > 0, nn_fill(G), np.nan) if np.isfinite(un).any() else G; un = np.fmin(G[ii, jj], z[ii, jj] - .45); G[ii, jj] = un; w_ = np.isfinite(G).astype(np.float32); G = np.where(w_ > 0, cv2.GaussianBlur(np.nan_to_num(G), (0, 0), 2.5) / np.maximum(cv2.GaussianBlur(w_, (0, 0), 2.5), 1e-3), np.nan).astype(np.float32); un = np.minimum(G[ii, jj], z[ii, jj] - .45); G[ii, jj] = un; cl = z[ii, jj] - un; pt = pg.representative_point()
        out.append(dict(a=a, poly=pg, u=u, type=ty, z=(z - H0).astype(np.float32), under=G - H0, m=m, clear=float(np.nanpercentile(cl, 90)) if np.isfinite(cl).any() else 0., name=next((q.get('nom_collaboratif_gauche') or q.get('nom_voie_ban_gauche') for _, q in L if q.get('nom_collaboratif_gauche') or q.get('nom_voie_ban_gauche')), None), c=(pt.x, pt.y), dist=math.hypot(pt.x - cx, pt.y - cy)))
    if win is None: pickle.dump(out, open(f'{OUT}/bridges.pkl', 'wb'))
    return out

if __name__ == '__main__' and sys.argv[1] == 'outer': outer()
elif __name__ == '__main__' and sys.argv[1] == 'bridges':
    t = time.time(); B = bridges(float(sys.argv[2]) if len(sys.argv) > 2 else 2900.); print(len(B), round(time.time() - t), 's')
    for b in sorted(B, key=lambda b: b['dist'])[:int(sys.argv[3]) if len(sys.argv) > 3 else 70]: print(round(b['dist']), b['type'], round(b['poly'].area), 'clear', round(b['clear'], 1), b['name'], [round(v) for v in b['c']])

_BR = None
def all_bridges():
    global _BR
    if _BR is None:
        _BR = pickle.load(open(f'{OUT}/bridges.pkl', 'rb')) if os.path.exists(f'{OUT}/bridges.pkl') else []
        import pontneuf as PN                                                 # ポン・ヌフは専用の形（まっすぐな床、写真から測ったアーチ）
        for b in _BR:
            if (b['name'] or '').upper().startswith('PONT NEUF') and math.hypot(b['c'][0] - PONT_NEUF[0], b['c'][1] - PONT_NEUF[1]) < 200:
                a = b['a']; n, m = b['z'].shape; x = a[0] + (np.arange(m) + .5) * .5; y = a[3] - (np.arange(n) + .5) * .5; xx, yy = np.meshgrid(x, y); A = (xx - PN.C0[0]) * PN.D[0] + (yy - PN.C0[1]) * PN.D[1]; V = (xx - PN.C0[0]) * PN.N[0] + (yy - PN.C0[1]) * PN.N[1]
                b['special'] = True; b['z'] = (PN.deck(A) - H0).astype(np.float32); b['poly'] = PN.floor(); b['m'] = ((A > PN.CUT[0]) & (A < PN.CUT[-1]) & (V < PN.sec('N', 1, A)) & (-V < PN.sec('S', 1, A))).astype(np.uint8)
        import arches as AR; AR.fit(_BR)
    return _BR

def clip(w, bx):
    """壁を升目の四角で切る"""
    o = sg.LineString(w['P']); g = o.intersection(bx); R = []
    for l in (g.geoms if hasattr(g, 'geoms') else [g]):
        if l.is_empty or l.geom_type != 'LineString' or l.length < 1.: continue
        n = max(2, int(math.ceil(l.length))); t = (np.arange(n) + .5) / n * l.length; q = [o.project(l.interpolate(v)) for v in t]; P = np.array(l.coords); P = P if o.project(sg.Point(P[-1])) > o.project(sg.Point(P[0])) else P[::-1]; q = np.sort(q); R.append(dict(w, P=P, s=l.length, t=t, zu=np.interp(q, w['t'], w['zu']), zl=np.interp(q, w['t'], w['zl']), **({'pt': np.interp(q, w['t'], w['pt'])} if 'pt' in w else {})))
    return R

def meet(W, bs):
    """橋のたもとで終わる壁: 端の小さな折れを取り、まっすぐのばして橋の縁につなぐ"""
    if not bs: return W
    U = shapely.union_all([shapely.affinity.translate(b, -E0, -N0) for b in bs]); R = []
    for w in W:
        P = [np.array(p, float) for p in w['P']]; ch = False
        for end in (0, 1):
            Q = P if end else P[::-1]; e = Q[-1]
            if sg.Point(e).distance(U) > 9 or len(Q) < 2: continue
            k = len(Q) - 1; c = [(k, 0.)]
            if len(Q) > 2:
                l1 = np.hypot(*(Q[-1] - Q[-2])); l0 = np.hypot(*(Q[-2] - Q[-3])); d1, d0 = (Q[-1] - Q[-2]) / max(l1, 1e-6), (Q[-2] - Q[-3]) / max(l0, 1e-6)
                if l1 < 12 and l0 > 6 and .2 < d1 @ d0 < .985: c.append((k - 1, l1))
            for i, more in c[::-1]:
                d = Q[i] - Q[i - 1]; n = np.hypot(*d)
                if n < 2.5: continue
                ray = sg.LineString([Q[i] - d / n * min(1.5, n / 2), Q[i] + d / n * (more + 9)]); h = ray.intersection(U.boundary)
                if h.is_empty: continue
                q = min(((g.x, g.y) for g in (h.geoms if hasattr(h, 'geoms') else [h]) if g.geom_type == 'Point'), key=lambda g: math.hypot(g[0] - ray.coords[0][0], g[1] - ray.coords[0][1]), default=None)
                if q is None: continue
                Q = Q[:i] + [np.array(q) + d / n * .1]; ch = True; break
            P = Q if end else Q[::-1]
        if not ch: R.append(w); continue
        s = sg.LineString(P); o = sg.LineString(w['P'])
        if s.length < 1: continue
        n = max(2, int(math.ceil(s.length))); t = (np.arange(n) + .5) / n * s.length; q = np.sort([o.project(s.interpolate(v)) for v in t]); R.append(dict(w, P=np.array(P), s=s.length, t=t, zu=np.interp(q, w['t'], w['zu']), zl=np.interp(q, w['t'], w['zl'])))
    return R

def open_up(W, C):
    """通り抜けの口 C にかかる壁を切り取る"""
    R = []
    for w in W:
        s = sg.LineString(w['P']); h = [c for c in C if s.intersects(c)]
        if not h: R.append(w); continue
        g = s.difference(shapely.union_all(h))
        for p in (g.geoms if hasattr(g, 'geoms') else [g]):
            if p.length < 1.: continue
            n = max(2, int(math.ceil(p.length))); t = (np.arange(n) + .5) / n * p.length; q = np.array([s.project(p.interpolate(v)) for v in t]); R.append(dict(w, P=np.array(p.coords), s=p.length, t=t, zu=np.interp(q, w['t'], w['zu']), zl=np.interp(q, w['t'], w['zl']), **({'pt': np.interp(q, w['t'], w['pt'])} if 'pt' in w else {})))
    return R

def fit(W, X, Y, m=45):
    """壁の線を、点群の胸壁に合わせる（ずれ・先の続き・切れ目）"""
    import murets as MU
    if not W: return W
    A = MU.cloud(X, Y, m) - np.array([E0, N0, H0, 0]); S = [sg.LineString(w['P']) for w in W]; sp = []; R = [parapets(w, A, [q for j, q in enumerate(S) if j != k], sp) for k, w in enumerate(W)]
    for z in sp:                                                                               # 足した壁どうし・ほかの壁との重なりを省く
        g = sg.LineString(z['P'])
        if all(g.intersection(sg.LineString(w['P']).buffer(.8)).length < .5 * g.length for w in R): R.append(z)
    return [q for w in R for q in split(w, A)]

def cell(a):
    """升目 1 つ分の壁を作って保存"""
    import buildings as BL
    X, Y = a; f = f'{CD}/{X}_{Y}.pkl'; t0 = time.time(); os.makedirs(CD, exist_ok=True); FP = BL._fp(); ft = [FP['p'][k].buffer(.4) for k in FP['tree'].query(sg.box(X - 40, Y - 40, X + 290, Y + 290))]; W = meet(fit([refine(w) for w in dedupe(walls(X, Y, ft)) if not handed(w)], X, Y), [b['poly'] for b in all_bridges() if b['clear'] >= .8 and b['poly'].intersects(sg.box(X - 40, Y - 40, X + 290, Y + 290))]); bx = sg.box(X - E0, Y - N0, X - E0 + 250, Y - N0 + 250); W = [q for w in W for q in clip(w, bx)]; bs = [b['poly'] for b in all_bridges() if b['poly'].intersects(sg.box(X, Y, X + 250, Y + 250))]
    W = [w for w in W if not any(sg.LineString(w['P'] + O).within(b.buffer(-.8)) for b in bs)]; W += hand(X, Y); import saintpierre as SP; W = [w for w in W if not SP.dropped(w['P'])] + [q for w in SP.walls() for q in clip(w, bx)]; import pontneuf as PN, arches as AR; W = open_up(W, AR.cuts()); pickle.dump(dict(walls=W, rec=[r for w in W for r in record(w)] + PN.records().get((X, Y), []) + AR.records().get((X, Y), [])), open(f, 'wb')); return X, Y, len(W), round(sum(w['s'] for w in W)), 'm', round(time.time() - t0, 1), 's'

_CC = {}
def load(X, Y):
    k = (X, Y)
    if k not in _CC: f = f'{CD}/{X}_{Y}.pkl'; _CC[k] = pickle.load(open(f, 'rb')) if os.path.exists(f) else dict(walls=[], rec=[])
    return _CC[k]

def near_walls(x0, y0, x1, y1, m=3.):
    """範囲（原点からの m）にかかる壁"""
    import capitole as CAP, metro as MTO; R = []
    for X in range(int((x0 - m + E0) // 250) * 250, int(x1 + m + E0) + 1, 250):
        for Y in range(int((y0 - m + N0) // 250) * 250, int(y1 + m + N0) + 1, 250):
            for w in load(X, Y)['walls']:
                a, b = w['P'].min(0), w['P'].max(0)
                if a[0] < x1 + m and b[0] > x0 - m and a[1] < y1 + m and b[1] > y0 - m and not CAP.wall(w['P']) and not MTO.wall(w['P']): R.append(w)
    return R

def wall_field(XX, YY, W, reach=2.2):
    """点の並び（XX, YY）から、いちばん近い壁までの符号つきの距離（上の段が +）と、その場所の上・下の高さ"""
    D = np.full(XX.shape, 9e3); U = np.zeros(XX.shape); L = np.zeros(XX.shape)
    for w in W:
        P = w['P']; l = np.r_[0, np.cumsum(np.hypot(*np.diff(P, axis=0).T))]
        for i in range(len(P) - 1):
            a, b = P[i], P[i + 1]; e = b - a; n = np.hypot(*e)
            if n < 1e-3: continue
            e = e / n; c = (XX > min(a[0], b[0]) - reach) & (XX < max(a[0], b[0]) + reach) & (YY > min(a[1], b[1]) - reach) & (YY < max(a[1], b[1]) + reach)
            if not c.any(): continue
            x, y = XX[c] - a[0], YY[c] - a[1]; t = x * e[0] + y * e[1]; d = -x * e[1] + y * e[0]; tc = np.clip(t, 0, n); h = np.hypot(t - tc, d); end = (t < -.35) & (i == 0) | (t > n + .35) & (i == len(P) - 2); sd = np.where(d >= 0, h, -h); D0 = D[c]; k = (np.abs(sd) < np.abs(D0) - 1e-6) & (h < reach) & ~end; zu, zl = prof(w, l[i] + tc); D0[k] = sd[k]; D[c] = D0; q = U[c]; q[k] = zu[k]; U[c] = q; q = L[c]; q[k] = zl[k]; L[c] = q
    return D, U, L

def shape_ground(XX, YY, z, cut=.5, phys=False):
    """地面の高さを直す: 橋の下、水の中、壁ぎわ。XX, YY, z は同じ形（原点からの m、H0 からの高さ）"""
    x0, y0, x1, y1 = XX.min(), YY.min(), XX.max(), YY.max(); z = z.copy(); under = np.zeros(z.shape, bool); wet = np.zeros(z.shape, bool)
    for b in all_bridges():
        a = b['a']
        if a[0] - E0 > x1 or a[2] - E0 < x0 or a[1] - N0 > y1 or a[3] - N0 < y0: continue
        u = (XX + E0 - a[0]) / .5 - .5; v = (a[3] - YY - N0) / .5 - .5; g = b['under']; m = cv2.dilate(b['m'], np.ones((3, 3), np.uint8)); q = cv2.remap(np.nan_to_num(nn_fill(g)), u.astype(np.float32), v.astype(np.float32), cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE); k = cv2.remap(m.astype(np.float32), u.astype(np.float32), v.astype(np.float32), cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT) > .5; i_ = cv2.remap(b['m'].astype(np.float32), u.astype(np.float32), v.astype(np.float32), cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT) > .5; dz = cv2.remap(np.nan_to_num(nn_fill(b['z'])).astype(np.float32), u.astype(np.float32), v.astype(np.float32), cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
        k &= i_ | (np.abs(dz - z) > .8)                                                   # 橋のたもと（地面と床が同じ高さ）には、すき間を作らない
        z = np.where(k, q, z); under |= k
    c = (math.floor(x0 + E0) - 1, math.floor(y0 + N0) - 1, math.ceil(x1 + E0) + 1, math.ceil(y1 + N0) + 1); wz, wm = water_level(*c)
    if wm is not None and wm.any():
        ds = distance_transform_edt(wm > 0).astype(np.float32) * .5; u = ((XX + E0 - c[0]) / .5 - .5).astype(np.float32); v = ((c[3] - YY - N0) / .5 - .5).astype(np.float32); f = lambda A: cv2.remap(A.astype(np.float32), u, v, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE); k = f(wm) > .5; w = f(nn_fill(wz)) - H0; z = np.where(k, np.minimum(z, w - np.minimum(.25 + f(ds) * .45, 1.3)), z); wet = k
    W = near_walls(x0, y0, x1, y1)
    if W:                                                                                     # 壁ぎわの点は上と下がまじるので、壁の記録の高さにする。0.6〜1.3 m はなれると、本当の地面（縁石などの小さな段差）へもどす
        D, U, L = wall_field(XX, YY, W); n = np.abs(D) < 1.95; q = np.where(D >= cut, U, np.minimum(L, np.where(D < 0, z + .4, 1e3))); k = np.where(np.abs(z - q) < .3, np.clip((np.abs(D) - .6) / .7, 0, 1), 0.); z = np.where(n, q * (1 - k) + z * k, z)
    import arches as AR
    for g, c, h in AR.floors():                                                               # 橋の下の通り抜け
        a = g.bounds
        if a[0] > x1 or a[2] < x0 or a[1] > y1 or a[3] < y0: continue
        k = shapely.contains_xy(g, XX, YY); d = c[1] - c[0]; t = np.clip(((XX - c[0][0]) * d[0] + (YY - c[0][1]) * d[1]) / (d @ d), 0, 1); z = np.where(k, h[0] + (h[1] - h[0]) * t, z)
    import capitole as CAP, metro as MTO; z = CAP.sink(XX, YY, z); return (MTO.sink(XX, YY, z) if cut < 1 else z), under, wet                    # 地下鉄の入口の穴は、見える地面だけ（走る計算では、ふさがった平らな面）

def shelves(x0, y0, x1, y1, wd=2.0):
    """壁の上の縁の床（地形の段差のすき間をふさぐ）: [(4 隅 (4,3))]"""
    R = []
    for w in near_walls(x0, y0, x1, y1, 0.):
        if w.get('nog'): continue
        P = w['P']; l = np.r_[0, np.cumsum(np.hypot(*np.diff(P, axis=0).T))]; e = np.diff(P, axis=0); e /= np.maximum(np.hypot(*e.T), 1e-9)[:, None]; n = np.c_[-e[:, 1], e[:, 0]]
        for i in range(len(P) - 1):
            ln = l[i + 1] - l[i]; k = max(1, int(math.ceil(ln / 3.)))
            f = lambda j: (lambda a, b: (a + b) / max(np.hypot(*(a + b)), 1e-6) / max(((a + b) / max(np.hypot(*(a + b)), 1e-6)) @ b, .5))(n[max(j - 1, 0)], n[min(j, len(n) - 1)]); m0, m1 = f(i), f(i + 1)
            for j in range(k):
                a, b = j / k, (j + 1) / k; p, q = P[i] + (P[i + 1] - P[i]) * a, P[i] + (P[i + 1] - P[i]) * b; c = (p + q) / 2
                if not (x0 <= c[0] < x1 and y0 <= c[1] < y1): continue
                z0, z1 = prof(w, l[i] + ln * a)[0], prof(w, l[i] + ln * b)[0]; na = m0 if j == 0 else n[i]; nb = m1 if j == k - 1 else n[i]; R.append(np.array([[*p, z0 + .012], [*q, z1 + .012], [*(q + nb * wd), z1 + .012], [*(p + na * wd), z0 + .012]]))
    return R

def _bil(b, x, y, k='z'):
    """橋の格子を点（原点からの m）で読む"""
    a = b['a']; u = ((np.asarray(x) + E0 - a[0]) / .5 - .5).astype(np.float32).reshape(1, -1); v = ((a[3] - np.asarray(y) - N0) / .5 - .5).astype(np.float32).reshape(1, -1); return cv2.remap(b[k], u, v, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)[0]

def tris(p):
    import mapbox_earcut as ec
    p = sg.polygon.orient(p); R = [np.array(r.coords)[:-1, :2] for r in [p.exterior] + list(p.interiors)]; V = np.concatenate(R); t = ec.triangulate_float64(V.copy(), np.cumsum([len(r) for r in R]).astype(np.uint32)).reshape(-1, 3).astype(int)
    if len(t): a, b, c = V[t[:, 0]], V[t[:, 1]], V[t[:, 2]]; k = (b[:, 0] - a[:, 0]) * (c[:, 1] - a[:, 1]) - (b[:, 1] - a[:, 1]) * (c[:, 0] - a[:, 0]) < 0; t[k] = t[k][:, ::-1]
    return V, t

def grid_cut(g, bx, s):
    """多角形を s m の升目に切って三角形にする → [(V, I)]"""
    R = []; g = g.intersection(sg.box(*bx))
    if g.is_empty: return R
    x0, y0, x1, y1 = g.bounds
    for i in range(int((x0 - bx[0]) // s), int((x1 - bx[0]) // s) + 1):
        for j in range(int((y0 - bx[1]) // s), int((y1 - bx[1]) // s) + 1):
            q = g.intersection(sg.box(bx[0] + i * s, bx[1] + j * s, bx[0] + i * s + s, bx[1] + j * s + s))
            for p in (q.geoms if hasattr(q, 'geoms') else [q]):
                if p.geom_type == 'Polygon' and p.area > .02:
                    V, I = tris(p)
                    if len(I): R.append((V, I))
    return R

STONE = ('PONT NEUF', 'PONT DES CATALANS', 'QU ', 'PONT DU HALAGE', 'R DU PONT DE TOUNIS', 'LES PONTS JUMEAUX')            # 石・れんがの胸壁
def local(b): return shapely.affinity.translate(b['poly'], -E0, -N0)

def decks(bx):
    """橋の床版と、壁の上の縁の床。[(V (n,3), I)]"""
    R = [(q, np.array([[0, 1, 2], [0, 2, 3]])) for q in shelves(*bx)]
    for b in all_bridges():
        if b['clear'] < .8: continue
        g = local(b)
        if not g.intersects(sg.box(*bx)): continue
        if b.get('special'): import pontneuf as PN; R += PN.strips(bx); continue
        import rivers as RV; dk, g = RV.deck(b, g.buffer(.25, join_style='mitre'), bx) if RV.of(b) else ([], g.buffer(.25, join_style='mitre')); R += dk                # 川の 3 本の橋は、測った断面で
        for V, I in grid_cut(g, bx, 6.25): R.append((np.c_[V, _bil(b, V[:, 0], V[:, 1]) + .015], I))
    return R

def water(bx):
    """水面の三角形 [(V (n,3), I)]。岸の下へ 0.5 m のばす"""
    g = shapely.affinity.translate(sg.MultiPolygon([p for p in waters() if p.intersects(sg.box(bx[0] + E0 - 2, bx[1] + N0 - 2, bx[2] + E0 + 2, bx[3] + N0 + 2))]).buffer(.5), -E0, -N0)
    if g.is_empty or not g.intersects(sg.box(*bx)): return []
    a = tuple(int(round(v)) for v in (bx[0] + E0, bx[1] + N0, bx[2] + E0, bx[3] + N0)); wz, wm = water_level(a[0] - 4, a[1] - 4, a[2] + 4, a[3] + 4)
    if wm is None or not np.isfinite(wz).any(): return []
    z = nn_fill(wz) - H0; R = []
    for V, I in grid_cut(g, bx, 12.5): u = ((V[:, 0] + E0 - a[0] + 4) / .5 - .5).astype(np.float32).reshape(1, -1); v = ((a[3] + 4 - V[:, 1] - N0) / .5 - .5).astype(np.float32).reshape(1, -1); R.append((np.c_[V, cv2.remap(z, u, v, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)[0]], I))
    return R

_BS = None
def style(b):
    """橋ごとの、本物の欄干とふちの色（bridgestyle.json。写真を見て決めた）。kind: bar たての棒 tube 横の管 iron 鋳鉄の飾り wall れんがや石の胸壁 panel 高い板。
    戻り値: dict(rail 欄干の種類番号, h 高さ, edge ふちの種類番号, base 欄干の下の低い壁の高さ, wall 胸壁か) / なければ None"""
    global _BS
    if _BS is None: _BS = json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'bridgestyle.json')))
    c = np.array(b['c']) - O; q = min(_BS, key=lambda q: math.hypot(q['at'][0] - c[0], q['at'][1] - c[1]))
    if math.hypot(q['at'][0] - c[0], q['at'][1] - c[1]) > 3.: return None
    import rivers as RV; k = q['kind']; r = q['rail']; ed = RV.code(*q['edge']) if q.get('edge') else 100
    if k == 'wall': f = lambda v, m: int(np.clip(round(v / 255 * m), 0, m)); return dict(rail=2000 + (min(f(r[0], 31), 31) << 9 | f(r[1], 31) << 4 | f(r[2], 15)), h=1., edge=ed, base=0., wall=True)
    if k == 'panel': return dict(rail=RV.code(*r), h=2.6, edge=ed, base=0., wall=False)
    return dict(rail=RV.bars(*r, dict(bar=1, tube=2, iron=3)[k]), h=1.05, edge=ed, base=float(q.get('base', 0.)), wall=False)

def sides(bx):
    """橋の側面・欄干・底 → [(V (4,3), 横 m, 高さ m, 種類)], 落ちないための線 [(x0, y0, x1, y1, z)]。
    種類 100 コンクリート 101 石の胸壁 102 柵 103 鉄の桁 105 切り石 106 れんがの天井 107 抜き穴の中（奥ほど暗い）"""
    import pontneuf as PN; import ruin as RU; import arches as AR; R = PN.solid(bx) + RU.faces(bx); GD = PN.guards(bx); X0 = sg.box(*bx); a_, g_ = AR.solid(bx); R += a_; GD += g_; import porches as PO; a_, g_ = PO.solid(bx); R += a_; GD += g_; import canopy as CN; a_, g_ = CN.solid(bx); R += a_; GD += g_; import rivers as RV; a_, g_ = RV.solid(bx); R += a_; GD += g_; import capitole as CAP, metro as MTO; GD += CAP.guards(bx) + MTO.guards(bx); import saintpierre as SP; a_, g_ = SP.solid(bx); R += a_; GD += g_
    for b in all_bridges():
        if b['clear'] < 1.2 or b.get('special'): continue
        g = local(b); ar = AR.table(b); rv = RV.of(b)
        if not g.intersects(X0.buffer(5)): continue
        th = dict(road=.95, rail=1.05, foot=.45)[b['type']]; bs = style(b); st = bs['wall'] if bs else any((b['name'] or '').startswith(q) for q in STONE); ek = bs['edge'] if bs else 100; a = b['a']; G = nn_fill(ras_window('gnd', *a)); wz, wm = water_level(*a); G = np.where(wm > 0, wz, G) if wm is not None else G; G = G - H0
        for r in [g.exterior] + list(g.interiors):
            c = np.array(r.coords); s = 0.; ccw = sg.LinearRing(c).is_ccw
            for p, q in zip(c[:-1], c[1:]):
                l = np.hypot(*(q - p)); k = max(1, int(math.ceil(l / 4.))); e = (q - p) / max(l, 1e-9); n = np.array([e[1], -e[0]]) * (1 if ccw else -1) * (1 if r is g.exterior else -1)
                for j in range(k):
                    u, v = p + (q - p) * j / k, p + (q - p) * (j + 1) / k; m = (u + v) / 2; s0 = s + l * j / k; s1 = s + l * (j + 1) / k
                    if not (bx[0] <= m[0] < bx[2] and bx[1] <= m[1] < bx[3]) or rv is not None and RV.mine(rv, m): continue
                    zu, zv, zm = _bil(b, [u[0], v[0], m[0]], [u[1], v[1], m[1]]); h = min(zm - samp(G, *(m + n * d + O), a, .5) for d in (.9, 1.5))
                    if h < .75:                                                    # 橋のたもと: 床の下の土どめの壁（内側の面）
                        lo, lv = _bil(b, [u[0] - n[0] * .7, v[0] - n[0] * .7], [u[1] - n[1] * .7, v[1] - n[1] * .7], 'under')
                        if not np.isfinite([lo, lv]).any(): continue
                        lo, lv = (lo if np.isfinite(lo) else lv), (lv if np.isfinite(lv) else lo)
                        if ar is None and min(zu - lo, zv - lv) > 1.2: i = n * -.12; R.append((np.array([[*(v + i), lv - .4], [*(u + i), lo - .4], [*(u + i), zu - .02], [*(v + i), zv - .02]]), [s0, s1], [0, zm - lo], 100))
                        continue
                    if ar is not None and AR.covered(ar, m):                       # 穴のある壁（arches.py）が、床のふちも胸壁も受け持つ
                        if h > .9: GD.append((*u, *v, float(zm)))
                        f_ = min(ar['face'], key=lambda f: abs((m - f['a']) @ f['n']))
                        if f_.get('rail'): R.append((np.array([[*u, zu + .1], [*v, zv + .1], [*v, zv + 1.12], [*u, zu + 1.12]]), [s0, s1], [0, 1.02], 102))
                        continue
                    t = min(th, h); R.append((np.array([[*u, zu - t], [*v, zv - t], [*v, zv + .16], [*u, zu + .16]]), [s0, s1], [0, t + .16], ek))
                    if h > .9: GD.append((*u, *v, float(zm)))
                    if h > 1.0 and bs and not st:                                  # 本物の色と形の欄干
                        o = bs['base']; i = n * -.16; q0, q1 = u + i, v + i
                        if o: R.append((np.array([[*u, zu + .1], [*v, zv + .1], [*v, zv + .1 + o], [*u, zu + .1 + o]]), [s0, s1], [0, o], ek)); i = n * -.34; R.append((np.array([[*(v + i), zv], [*(u + i), zu], [*(u + i), zu + .1 + o], [*(v + i), zv + .1 + o]]), [s0, s1], [0, o], ek)); R.append((np.array([[*u, zu + .1 + o], [*v, zv + .1 + o], [*(v + i), zv + .1 + o], [*(u + i), zu + .1 + o]]), [s0, s1], [0, .34], ek))
                        t0 = .1 + o; t1 = max(t0 + .55, .1 + bs['h']); R.append((np.array([[*q0, zu + t0], [*q1, zv + t0], [*q1, zv + t1], [*q0, zu + t1]]), [s0, s1], [t1 - t0, 0], bs['rail']))
                    elif h > 1.0:
                        w1 = bs['rail'] if bs else 101
                        R.append((np.array([[*u, zu + .1], [*v, zv + .1], [*v, zv + (1. if st else 1.12)], [*u, zu + (1. if st else 1.12)]]), [s0, s1], [0, .9 if st else 1.02], w1 if st else 102))
                        if st: i = n * -.32; R.append((np.array([[*(u + i), zu], [*(v + i), zv], [*(v + i), zv + 1.], [*(u + i), zu + 1.]]), [s0, s1], [0, .9], w1)); R.append((np.array([[*u, zu + 1.], [*v, zv + 1.], [*(v + i), zv + 1.], [*(u + i), zu + 1.]]), [s0, s1], [.66, .98], w1))
                s += l
        for V, I in grid_cut(g, bx, 12.5):
            z = _bil(b, V[:, 0], V[:, 1]) - th
            for t in I:
                q = V[t]
                if rv is None or not RV.mine(rv, q.mean(0)): R.append((np.c_[q, z[t]], None, None, ek))
    return R, GD

def safe(a):
    try: return cell(a)
    except Exception as e: import traceback; traceback.print_exc(); return 'ERR', a, repr(e)[:200]

if __name__ == '__main__' and len(sys.argv) > 2 and ',' in sys.argv[2] and sys.argv[1].isdigit():
    from multiprocessing import Pool
    with Pool(int(sys.argv[1])) as p:
        for r in p.imap_unordered(safe, [tuple(map(int, q.split(','))) for q in sys.argv[2:]]): print(*r, flush=True)

if __name__ == '__main__' and sys.argv[1] == 'test':
    import buildings as BL
    X0, Y0, nx, ny = map(int, sys.argv[2].split(',')); r = .25; im = np.zeros((ny * 1000, nx * 1000, 3), np.uint8); t0 = time.time(); FP = BL._fp()
    for i in range(nx):
        for j in range(ny):
            X, Y = X0 + 250 * i, Y0 + 250 * j; ft = [FP['p'][k].buffer(.4) for k in FP['tree'].query(sg.box(X - 40, Y - 40, X + 290, Y + 290))]; W = dedupe(walls(X, Y, ft))
            for w in W:
                P = w['P'] + O; q = np.round(np.c_[(P[:, 0] - X0) / r, (Y0 + 250 * ny - P[:, 1]) / r]).astype(np.int32); cv2.polylines(im, [q], False, (0, 255, 255) if w['ph'] else ((255, 160, 0) if w['water'] else (0, 0, 255)), 2); c = q[len(q) // 2]; cv2.putText(im, f"{np.median(w['zu'] - w['zl']):.1f}/{w['ph']}", tuple(int(v) for v in c), 0, .6, (255, 255, 255), 1)
            print(X, Y, len(W), round(time.time() - t0, 1), flush=True)
    cv2.imwrite(WORK + '/shots/civ.png', im)
