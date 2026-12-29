"""市の回収箱（びん・包装・生ごみ・ふつうごみ・衣類）。場所は市の表「Points d'Apport Volontaire」にあるが、1〜6 m ずれている。
写真で見つけた箱（things.spots）と点群で見つけた箱へ合わせ、無ければ、歩道の縁ぞいの空いた所に置く。書き出しの時に pack.py が小物へ足す。
使い方: python3 apports.py <X,Y> …（調べる）   結果のとりおき $OUT/apport/X_Y.json : [[種類, x, y（L93）, 向き, 色, 決め方], …]"""
import sys, os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import json, math, numpy as np, cv2
from common import *
AD = OUT + '/apport'; GEN = ('poub', 'cont', 'benne', 'dome1', 'colo', 'recycling', 'textile')
# 種類: 幅（縁石ぞい）, 奥行き, 高さ, 写真で見える幅, 写真で見える高さの範囲
SIZE = dict(pavc=(1.65, 1.25, 1.88, 1.55, 1.55, 2.25), pavm=(1.55, 1.30, 1.75, 1.6, 1.45, 2.2), pavd=(.76, .80, 1.42, .90, 1.27, 1.72), pavx=(1.95, 1.95, 1.12, .87, .92, 1.38), pav7=(1.8, 1.75, 1.30, .86, 1.12, 1.52), pavt=(1.22, 1.15, 2.05, 1.5, 1.75, 2.5)); SIZE['pavg'] = SIZE['pavm']
_P = []
def points():
    """市の表 → [(x, y（L93）, 種類, 色 (r, g, b), 2022 年 5 月の点群に写っているか)]"""
    if not _P:
        o = []
        for f in json.load(open(RAW + '/vec/city_points-dapport-volontaire-dechets-et-moyens-techniques.json'))['features']:
            q = f['properties']; m = q['modele'] or ''; t = q['type_flux'] or ''
            if not f.get('geometry') or q['etat_fonctionnement'] != 'Mis en service' or q['date_suppression_terrain']: continue
            k = 'pavd' if 'alimentaires' in t else 'pavt' if t == 'textile' else ('pav7' if m.startswith('M73') else 'pavx') if q['a_e'] == 'E' else ('pavg' if t == 'verre' else 'pavm') if m in ('MARTI', 'LEGONE', 'MULTIPACK', 'COROLLE', 'GRUTABLE') else 'pavc'
            c = {'pavd': (128, 84, 58), 'pavt': (128, 137, 142), 'pav7': (146, 82, 56)}.get(k) or ((112, 172, 62) if k == 'pavg' else (40, 150, 76) if t == 'verre' else (236, 190, 20) if t.startswith('collecte') else (120, 124, 124)); o.append((*f['geometry']['coordinates'][:2], k, c, (q['date_pose'] or '2000') < '2022-05', q['date_pose'] or '2000'))
        x, y = to_l93(np.float64([a[0] for a in o]), np.float64([a[1] for a in o])); _P.extend((float(a), float(b), *q[2:]) for a, b, q in zip(x, y, o))
    return _P

def seen(X, Y):
    """写真で見つけた、箱らしい物のまとまり → [[x, y（ローカル）, 高さ, 幅, 点, 枚数, 緑, 黄, 茶], …]"""
    import things as TH
    R, ids, D = TH.spots(X, Y); q = seen_(R); th = list(TH.TH); o = []; day = []; PLQ.clear()
    for a in q:
        t = [frac(th[int(r[22])]) for r in a[6] if th[int(r[22])]] if a[2] > 1.2 else []; o.append((*a[:6], *(np.max(t, 0) if t else (0, 0, 0)))); day.append(max(str(D[int(r[10])])[:10] for r in a[6])); PLQ.append([(float(r[12]), *frac(th[int(r[22])])[:2]) for r in a[6] if th[int(r[22])]] if a[2] > 1.4 else [])
    return np.float64(o).reshape(-1, 9), np.array(day)
PLQ = []                                                                       # まとまりごとの、見た方位（カメラ → 箱、数学の角）と緑・黄の札の割合
def face(k, t, f):
    """札のある面の向きを、札が見えた写真と見えなかった写真から決める（道にそった向き t か、道の方 f）"""
    s = {0: 0., 1: 0.}
    for b, g, y in PLQ[k]:
        d = np.array([math.cos(b), math.sin(b)]); w = 1. if max(g, y) > .012 else -.7
        for i, n in enumerate((f, t)): s[i] += w * abs(float(d @ n)) ** 2
    return t if s[1] > s[0] + .35 else f
def frac(s):
    """小さな絵の中の、上の方の緑の札・黄色の札・茶色の割合"""
    import base64
    t = cv2.imdecode(np.frombuffer(base64.b64decode(s), np.uint8), 1); q = cv2.cvtColor(t, cv2.COLOR_BGR2HSV).astype(float); h, s, v = q[..., 0] * 2, q[..., 1] / 255, q[..., 2] / 255; up = np.arange(t.shape[0])[:, None] < t.shape[0] * .62
    return ((h > 85) & (h < 170) & (s > .33) & (v > .18) & up).mean(), ((h > 38) & (h < 62) & (s > .5) & (v > .35) & up).mean(), ((h > 8) & (h < 32) & (s > .30) & (s < .8) & (v > .12) & (v < .75)).mean()
def seen_(R):
    import things as TH
    if not len(R): return []
    R = R[np.isin(R[:, 0], [TH.NAMES.index('bin'), TH.NAMES.index('box')]) & (R[:, 4] > .8) & (R[:, 4] < 2.6) & (R[:, 5] > .4) & (R[:, 5] < 2.6) & (R[:, 6] > .08)]; wt = R[:, 6] / np.maximum(R[:, 8] / 5, .7); o = np.argsort(-wt); q, wt = R[o], wt[o]; free = np.ones(len(q), bool); O = []
    for i in range(len(q)):
        if not free[i]: continue
        c = q[i, 1:3]
        for _ in range(3):
            d = np.hypot(*(q[:, 1:3] - c).T); best = {}
            for j in np.nonzero(free & (d < .8 + .05 * q[:, 8]))[0]:
                if q[j, 9] not in best or d[j] < d[best[q[j, 9]]]: best[q[j, 9]] = j
            b = np.array(sorted(best.values()), int); c = (q[b, 1:3] * wt[b, None]).sum(0) / wt[b].sum()
        free[b] = False; free[i] = False; av = lambda v: float(np.average(v, weights=wt[b])); s = float(q[b, 6].sum())
        if len(b) >= 2 or s > .2: O.append((*c, av(q[b, 4]), av(q[b, 5]), s, len(b), q[b]))
    return O

_L = []
def look():
    """使える写真: (場所と向き, 番号, 撮った日)"""
    import facades as F, panolib as PL
    if not _L: P = F.poses(); M = PL.panos(); u = np.flatnonzero(P['use'] | P['near']); _L.append((P, u, np.array([M['M'][M['idx'][P['ids'][i]]]['t'][:10] for i in u])))
    return _L[0]
def views(p, since, r=12.):
    """点 p の近くで、since より後に撮った写真の数"""
    P, u, T = look(); return int(((np.hypot(*(P['C'][u, :2] - p).T) < r) & (T >= since)).sum())
def empty(p, since, r=6.5, st=.5):
    """点 p（ローカル）のまわりの格子で、写真に「地面」が見えている所（＝何も立っていない）と「物」が見えている所。
    高さ 0.4 m の点を写真に当てて、種類の地図（車道・歩道・土 か）を読む。since: 箱が置かれた日より後の写真だけ使う → 格子 g (n,2), 地面の割合, 使えた枚数"""
    import panolib as PL
    P, u, T = look(); a = np.arange(-r, r + .01, st); x, y = np.meshgrid(a, a); m = np.hypot(x, y) <= r; g = np.c_[x[m], y[m]] + p; d = np.hypot(*(P['C'][u, :2] - p).T); k = np.flatnonzero((d < 16) & (T >= since)); k = u[k[np.argsort(d[k])]][:12]; ok, n = np.zeros(len(g)), np.zeros(len(g))
    if not len(k): return g, ok, n
    z = ground_at(g[:, 0] + E0, g[:, 1] + N0) - H0 + .4; q = np.c_[g, np.nan_to_num(z, nan=float(np.nanmedian(z)) if np.isfinite(z).any() else 0)]
    for i in k:
        f = f"{PL.SEG}/{P['ids'][i][:2]}/{P['ids'][i]}.png"; sg = cv2.imread(f, cv2.IMREAD_UNCHANGED)
        if sg is None: continue
        v = q - P['C'][i]; e = np.linalg.norm(v, axis=1); c = v @ P['R'][i]; U = (np.arctan2(c[:, 0], c[:, 1]) / (2 * np.pi) + .5) % 1; V = .5 - np.arcsin(c[:, 2] / e) / np.pi; a = (U * PL.SEG_W).astype(int) % PL.SEG_W; b = (V * PL.SEG_W / 2).astype(int) - PL.SEG_Y0; w = (b >= 0) & (b < PL.SEG_H) & (e > 2.2) & (e < 14); L = np.full(len(g), 255); L[w] = sg[b[w], a[w]]; w &= ~np.isin(L, (255, 10, 11, 12, 8)); ok += w & np.isin(L, (0, 1, 9)); n += w
    return g, ok / np.maximum(n, 1), n

class Site:
    """升とまわり 12 m の、置ける所の地図"""
    M, R = 12, .25
    def __init__(s, X, Y, J):
        import charts as CH, pack as PK, shapely, kerbs as KB
        from scipy.spatial import cKDTree
        from scipy.ndimage import distance_transform_edt as edt
        s.X, s.Y = X, Y; M, R = s.M, s.R; n = int((250 + 2 * M) / R); s.n = n; C = np.zeros((n, n), np.uint8)
        for i in (-250, 0, 250):
            for j in (-250, 0, 250):
                if not os.path.exists(f'{OUT}/gnd/{X + i}_{Y + j}_c.png') and (i or j): continue
                k = KB.classes(X + i, Y + j); q = int(250 / R); r0 = int((250 + M - 250 - j) / R); c0 = int((M + i) / R); a, b = max(r0, 0), min(r0 + q, n); c, d = max(c0, 0), min(c0 + q, n)
                if a < b and c < d: C[a:b, c:d] = k[a - r0:b - r0, c - c0:d - c0]
        B = [dict(poly=shapely.affinity.translate(shapely.from_wkb(q['poly']), -E0, -N0)) for q in CH.load_cells(X, Y, 1) if q.get('poly') is not None]; s.fm = PK.foot_mask(X - M, Y - M, X + 250 + M, Y + 250 + M, R, B) > 0; ob = s.fm.copy().astype(np.uint8); s.wall = edt(~s.fm) * R
        def dot(x, y, r): cv2.circle(ob, (int(round((x - X + M) / R - .5)), int(round((Y + 250 + M - y) / R - .5))), max(0, int(round(r / R))), 1, -1)
        for k, r in (('post', 0), ('lamp', .1), ('mast', .1), ('bole', .3), ('barr', .3)):
            for q in J.get(k, []): dot(q[0], q[1], r)
        for q in J.get('item', []):
            if q[0] not in GEN and q[0] not in ('dome', 'grille'): dot(q[1], q[2], .3)
        s.car = np.zeros((n, n), np.uint8)
        for q in J.get('car', []): a = math.radians(q[3]); u = np.array([math.cos(a), math.sin(a)]) * q[4] / 2; v = np.array([-math.sin(a), math.cos(a)]) * q[5] / 2; p = np.array([q[0], q[1]]) + np.array([u + v, u - v, -u - v, -u + v]); cv2.fillPoly(s.car, [np.round(np.c_[(p[:, 0] - X + M) / R - .5, (Y + 250 + M - p[:, 1]) / R - .5]).astype(np.int32)], 1)
        s.C = C; s.ob = edt(ob == 0) * R; s.free = edt((ob | s.car) == 0) * R; s.off = edt(C == 1) * R; s.on = edt(C != 1) * R; K = []
        for q in KB.lines(X, Y):
            q = np.asarray(q, float)[:, :2]; l = np.r_[0, np.cumsum(np.hypot(*np.diff(q, axis=0).T))]
            if l[-1] < .5: continue
            t = np.arange(.1, l[-1], .4); p = np.c_[np.interp(t, l, q[:, 0]), np.interp(t, l, q[:, 1])]; e = np.c_[np.interp(np.minimum(t + .6, l[-1]), l, q[:, 0]), np.interp(np.minimum(t + .6, l[-1]), l, q[:, 1])] - np.c_[np.interp(np.maximum(t - .6, 0), l, q[:, 0]), np.interp(np.maximum(t - .6, 0), l, q[:, 1])]; e /= np.maximum(np.hypot(*e.T), 1e-6)[:, None]; K.append(np.c_[p, e])
        s.K = np.concatenate(K) if K else np.zeros((0, 4)); s.T = cKDTree(s.K[:, :2]) if len(s.K) else None
    def ix(s, p): return np.clip(((s.Y + 250 + s.M - N0 - p[:, 1]) / s.R).astype(int), 0, s.n - 1), np.clip(((p[:, 0] + E0 - s.X + s.M) / s.R).astype(int), 0, s.n - 1)
    def tang(s, p):
        """近くの縁石の向きと、車道の方（ローカル座標の点 (n,2) → t (n,2), f (n,2), 縁石までの距離）"""
        p = np.atleast_2d(p)
        if s.T is None: return np.tile([1., 0], (len(p), 1)), np.tile([0, -1.], (len(p), 1)), np.full(len(p), 99.)
        d, i = s.T.query(p); t = s.K[i, 2:]; return t, np.c_[t[:, 1], -t[:, 0]], d
    def row(s, c, W, D, r=6.5, since='2000'):
        """幅 W（並び）・奥行き D の箱を、点 c の近くの空いた所へ（写真で地面が見えている所には置かない）→ 中心の列, t, f"""
        from scipy.spatial import cKDTree
        E, fr, nn = empty(c, since, r + 1.5); TE = cKDTree(E); g = np.arange(-r, r + .01, .25); a, b = np.meshgrid(g, g); m = np.hypot(a, b) < r; p = np.c_[a[m], b[m]] + c; t, f, dk = s.tang(p); L = sum(W); o = np.cumsum(np.r_[0, W[:-1]]) + np.array(W) / 2 - L / 2; cost = np.hypot(*(p - c).T) * .8; bad = np.zeros(len(p), bool)
        for u in o:
            q = p + t * u; i, j = s.ix(q); cl = s.C[i, j]; road = cl == 1; h = D / 2; bad |= s.ob[i, j] < h * .72; cost = cost + np.where(road, 1.2 + 2.5 * np.maximum(s.off[i, j] - 2.4, 0), 0) / len(o) + np.where(~road & (s.on[i, j] < h + .1), 2.5 * (h + .1 - s.on[i, j]), 0) / len(o) + np.where(~road & (s.on[i, j] > h + 1.), .25 * (s.on[i, j] - h - 1.), 0) / len(o) + np.where(s.free[i, j] < h * .72, 1.5, 0) / len(o)
            for e in (-W[0] * .42, W[0] * .42): i, j = s.ix(q + t * e); bad |= s.ob[i, j] < .22
            k = TE.query(q, k=5)[1]; w = nn[k].sum(1); a_ = (fr[k] * nn[k]).sum(1) / np.maximum(w, 1); bad |= (w >= 3) & (a_ > .55); cost = cost + np.where(w >= 6, -2.2 * np.clip(1 - 2.2 * a_, 0, 1), 0) / len(o)
        cost[bad] = 1e9; k = int(np.argmin(cost)); return (None, None, None) if cost[k] > 1e8 else (p[k] + t[k] * o[:, None], t[k], f[k])

def _cell(X, Y):
    from scipy.optimize import linear_sum_assignment
    P = [p for p in points() if X <= p[0] < X + 250 and Y <= p[1] < Y + 250]; f = f'{OUT}/prop/{X}_{Y}.json'
    if not P or not os.path.exists(f) or not os.path.exists(f'{OUT}/gnd/{X}_{Y}_c.png'): return []
    J = json.load(open(f)); S = Site(X, Y, J); A = np.float64([(p[0] - E0, p[1] - N0) for p in P]); V, Vd = seen(X, Y); G = np.float64([(q[1] - E0, q[2] - N0) for q in J['item'] if q[0] in GEN and q[0] != 'poub']).reshape(-1, 2); n = len(P); L = json.load(open(f'{OUT}/thing/{X}_{Y}.json')) if os.path.exists(f'{OUT}/thing/{X}_{Y}.json') else []; lx = np.float64([(q[3] - E0, q[4] - N0) for q in L]).reshape(-1, 2); let = np.array([L[k][0] if len(L) and np.hypot(*(lx[k] - v[:2])) < .9 else '-' for v in V for k in [int(np.argmin(np.hypot(*(lx - v[:2]).T))) if len(L) else 0]])      # 学習した見分けの答え
    two = np.flatnonzero((V[:, 3] > 1.25) & (V[:, 8] > .04) & (V[:, 6] < .015) & (V[:, 2] > 1.25) & (V[:, 2] < 1.7)); V = np.r_[V, V[two]]; Vd = np.r_[Vd, Vd[two]]; let = np.r_[let, let[two]]; c = np.full((n, len(V) + len(G) + n), 2.0); at = [None] * n; how = [''] * n; src = [10 ** 6] * n
    for i, p in enumerate(P):
        W, D, H, w, h0, h1 = SIZE[p[2]]
        if len(V): d = np.hypot(*(V[:, :2] - A[i]).T); gr, ye, br = V[:, 6] > .02, V[:, 7] > .008, V[:, 8] > .30; weak = (V[:, 5] < 2) & (V[:, 4] < .5); ww = np.where((V[:, 3] > 1.25) & (p[2] == 'pavd'), V[:, 3] / 2, V[:, 3]); big = p[2] in ('pavc', 'pavm', 'pavg'); ok = (d < 10.5) & (V[:, 2] > h0) & (V[:, 2] < h1) & (np.abs(np.log(ww / w)) < .55) & ((V[:, 8] > .04) & ~gr if p[2] == 'pavd' else ~gr if p[2] == 'pav7' else ~br & ~gr if p[2] == 'pavt' else ~br); c[i, :len(V)] = np.where(ok, .15 * d + .4 * (Vd < p[5]) + .75 * weak + 2.5 * np.abs(np.log(V[:, 2] / H)) + 1.1 * np.abs(np.log(ww / w)) - .12 * np.minimum(V[:, 5], 4) - (.5 * (gr if p[3][1] > p[3][0] else ye) if big else 0) + (.9 * (gr | ye) if p[2] == 'pavt' else 0) + (np.where(let == 'u', -.5, np.where(np.isin(let, list('cwpshtnyeb')), 1.1, np.where(V[:, 5] < 2, .7, 0))) if p[2] in ('pavx', 'pav7') else np.where(let == 'g', -.4, np.where(np.isin(let, list('wpshtnye')), .9, 0)) if big else np.where(np.isin(let, list('peks')), .6, 0)), 9)
        if len(G): d = np.hypot(*(G - A[i]).T); c[i, len(V):len(V) + len(G)] = np.where((d < 6) & p[4], .22 * d + .7, 9)
    for i, j in zip(*linear_sum_assignment(c)):
        if j < len(V) and c[i, j] < 2: at[i] = V[j, :2]; how[i] = 'p%d' % V[j, 5]; src[i] = j if j < len(PLQ) else 10 ** 6
        elif len(V) <= j < len(V) + len(G) and c[i, j] < 2: at[i] = G[j - len(V)]; how[i] = 'l'
    # 近い点どうしの組ごとに、見つからなかった箱を並べる
    grp = np.arange(n)
    for i in range(n):
        for j in range(i):
            if np.hypot(*(A[i] - A[j])) < 4.5: grp[grp == grp[i]] = grp[j]
    O = [None] * n; done = []                                                                    # done: 置いた箱（中心, 半径）
    def clear(q, r): return all(np.hypot(*(q - a)) > r + b for a, b in done)
    I = [i for i in range(n) if at[i] is not None]
    for i in I:                                                                                 # 2 つ並んだ茶色の箱が、1 つに見えている所
        k = [j for j in I if np.array_equal(at[i], at[j])]
        if len(k) == 2: t = S.tang(at[i])[0][0]; q = at[i]; at[k[0]], at[k[1]] = q - t * .40, q + t * .40
    for i in I:
        t, f_, d = S.tang(at[i]); t, f_ = t[0], f_[0]; a, b = S.ix(at[i][None]); w = SIZE[P[i][2]]
        if d[0] > 6: f_ = np.array([0, -1.]); t = np.array([1., 0])
        if how[i][:1] == 'p' and P[i][2] in ('pavc', 'pavm', 'pavg') and src[i] < len(PLQ): f_ = face(src[i], t, f_)
        if not clear(at[i], w[0] * .42): continue
        O[i] = (at[i], f_ if S.C[a[0], b[0]] != 1 else -f_, how[i]); done.append((at[i], w[0] * .42))
    for g in np.unique(grp):
        I = [i for i in np.flatnonzero(grp == g) if O[i] is None]
        if not I: continue
        K = [i for i in np.flatnonzero(grp == g) if O[i] is not None]; I = [i for i in I if P[i][2] == 'pavd' and views(A[i], P[i][5]) < (4 if K else 2)]              # 見つからない箱は、もう無いか、離れた所にある。写真より後に置かれた生ごみの箱だけ推定で置く
        if not I: continue
        K = [i for i in np.flatnonzero(grp == g) if O[i] is not None]
        for i in list(I):                                                                       # 見つかった箱のとなり
            w = SIZE[P[i][2]]; ok = False
            for k in K:
                q, f_, _ = O[k]; t = np.array([-f_[1], f_[0]]); s0 = (w[0] + SIZE[P[k][2]][0]) / 2 + .06
                for u in sorted((s0, -s0), key=lambda u: np.hypot(*(q + t * u - A[i]))):
                    p = q + t * u; a, b = S.ix(p[None])
                    if S.ob[a[0], b[0]] > w[1] * .36 and clear(p, w[0] * .42) and np.hypot(*(p - A[i])) < 9 and not (lambda g, r, n: n[np.hypot(*(g - p).T) < .6].sum() >= 3 and np.average(r[np.hypot(*(g - p).T) < .6], weights=n[np.hypot(*(g - p).T) < .6]) > .55)(*empty(p, P[i][5], 1.)): O[i] = (p, f_, 'n'); done.append((p, w[0] * .42)); ok = True; break
                if ok: break
            if ok: I.remove(i); K.append(i)
        while I:
            W = [SIZE[P[i][2]][0] + .06 for i in I]; D = max(SIZE[P[i][2]][1] for i in I); q, t, f_ = S.row(A[I].mean(0), W, D, since=max(P[i][5] for i in I))
            if q is None or not all(clear(p, w * .42) for p, w in zip(q, W)):
                if len(I) == 1: break
                I = I[:-1]; continue                                                            # 全部は入らない
            a, b = S.ix(q); f_ = -f_ if (S.C[a, b] == 1).mean() > .5 else f_
            for i, p in zip(I, q): O[i] = (p, f_, 'f'); done.append((p, SIZE[P[i][2]][0] * .42))
            break
    return [[p[2], round(float(o[0][0] + E0), 2), round(float(o[0][1] + N0), 2), round(math.degrees(math.atan2(o[1][0], o[1][1])) % 360), list(p[3]), o[2]] for p, o in zip(P, O) if o]

_C = {}
def place(X, Y):
    if (X, Y) in _C: return _C[(X, Y)]
    p = f'{AD}/{X}_{Y}.json'; dep = [q for q in [f'{OUT}/thing/raw/{X + i}_{Y + j}.json' for i in (-250, 0, 250) for j in (-250, 0, 250)] + [f'{OUT}/prop/{X}_{Y}.json', f'{OUT}/gnd/{X}_{Y}_c.png', os.path.abspath(__file__)] if os.path.exists(q)]
    if os.path.exists(p) and all(os.path.getmtime(p) >= os.path.getmtime(q) for q in dep): r = json.load(open(p))
    else: r = _cell(X, Y); os.makedirs(AD, exist_ok=True); json.dump(r, open(p + f'.{os.getpid()}', 'w')); os.replace(p + f'.{os.getpid()}', p)
    _C[(X, Y)] = r; return r

def apply(X, Y, J):
    """升 (X, Y) の小物 J に回収箱を足し、同じ物を見まちがえて置いた箱・杭・車を除く"""
    L = [q for i in (0, -250, 250) for j in (0, -250, 250) for q in place(X + i, Y + j) if X <= q[1] < X + 250 and Y <= q[2] < Y + 250]
    if not L: return J
    z = ground_at([q[1] for q in L], [q[2] for q in L]); J = dict(J); A = np.float64([(q[1], q[2]) for q in L]); F = np.float64([(math.sin(math.radians(q[3])), math.cos(math.radians(q[3]))) for q in L]); W = np.float64([SIZE[q[0]][:2] for q in L]) / 2; W = np.where(np.array([q[0] in ('pavx', 'pav7') for q in L])[:, None], .55, W)
    def hit(x, y, m):
        d = np.array([x, y]) - A; return bool(((np.abs((d * F).sum(1)) < W[:, 1] + m) & (np.abs(d @ np.array([[0, 1.], [-1, 0]]) @ np.zeros(2) + d[:, 0] * -F[:, 1] + d[:, 1] * F[:, 0]) < W[:, 0] + m)).any())
    J['item'] = [q for q in J.get('item', []) if not (hit(q[1], q[2], .55) if q[0] in GEN else hit(q[1], q[2], .0) and q[0] not in ('dome', 'grille'))] + [[q[0], q[1], q[2], round(float(h), 2), q[3], 1., 1., 1., *[v / 100 for v in q[4]]] for q, h in zip(L, z) if h == h]
    J['post'] = [q for q in J.get('post', []) if not hit(q[0], q[1], .05)]; cars = []
    for q in J.get('car', []):
        a = math.radians(q[3]); u, v = np.array([math.cos(a), math.sin(a)]), np.array([-math.sin(a), math.cos(a)])
        if not any(hit(*(np.array(q[:2]) + u * s * q[4] / 2 + v * t * q[5] / 2), -.25) for s in (-.9, -.45, 0, .45, .9) for t in (-.8, 0, .8)): cars.append(q)
    J['car'] = cars; return J

if __name__ == '__main__':
    import collections, time
    for a in sys.argv[1:]:
        X, Y = map(int, a.split(',')); t = time.time(); r = _cell(X, Y); J = json.load(open(f'{OUT}/prop/{X}_{Y}.json')); K = apply(X, Y, J); print(X, Y, len(r), collections.Counter(q[5][:1] for q in r), 'items', len(J['item']), '->', len(K['item']), 'cars', len(J['car']), '->', len(K['car']), 'posts', len(J['post']), '->', len(K['post']), round(time.time() - t, 1), 's'); print('  ', [(q[0], round(q[1] - E0), round(q[2] - N0), q[3], q[5]) for q in r])
