"""擁壁（岸・駐車場の坂・段差）の上のふちが、かべ（胸壁）か、すける手すりかを、点群の高さの分かれ方で見分ける。
使い方: garde.py <並列> X,Y …  → $OUT/garde/X_Y.json [dict(w 壁の番号, a, b 壁にそった区間 [m], k 1 手すり 2 かべ 0 何もない, lo かべの部分の高さ, hi 手すりの上の高さ, d 上の棒の点の数/m)]（高さは上の段の地面から）
見分け方: かべの天端は幅 20〜40 cm あるので 1 m に 5 点以上返る。手すりの棒は細いので、上の端に 1〜4 点/m しか返らず、すぐ下は点が少ない。
木の下では光線が届きにくいので、すぐ横の地面の点の数で割って、ひらけた所（17 点/m²）での数に直す"""
import sys, os, json, math
for k in ('OMP_NUM_THREADS', 'OPENBLAS_NUM_THREADS'): os.environ.setdefault(k, '1')
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import numpy as np
from common import *
GD = OUT + '/garde' + os.environ.get('CIV', 'civ')[3:]; BZ = np.arange(-.3, 1.71, .05)

def measure(X, Y):
    """升の擁壁ごとの (番号, 壁, 0.5 m ごとの位置, 高さ 5 cm ごとの点の数 (n, 40), 1.55 m より上の点の数)"""
    import civil as CV, murets as MU
    from scipy.spatial import cKDTree
    W = CV.load(X, Y)['walls']
    if not W: return []
    A = MU.cloud(X, Y, 3.); x, y, z = A[:, 0] - E0, A[:, 1] - N0, A[:, 2] - H0; T = cKDTree(np.c_[x, y]) if len(x) else None; R = []
    if T is None: return []
    for i, w in enumerate(W):
        if w.get('nog'): continue
        P = np.asarray(w['P'], float); L = np.r_[0, np.cumsum(np.hypot(*np.diff(P, axis=0).T))]; n = int(L[-1] / .5)
        if n < 4: continue
        s = (np.arange(n) + .5) / n * L[-1]; at = lambda v: np.c_[np.interp(v, L, P[:, 0]), np.interp(v, L, P[:, 1])]; Q = at(s); e = at(np.minimum(s + .1, L[-1])) - at(np.maximum(s - .1, 0)); e /= np.maximum(np.hypot(*e.T), 1e-9)[:, None]; zu, zl = CV.prof(w, s); N = np.zeros((n, len(BZ) - 1)); up = np.zeros(n); gd = np.zeros(n)
        for k, J in enumerate(T.query_ball_point(Q, 1.75)):
            if not J: continue
            J = np.array(J); d = np.c_[x[J], y[J]] - Q[k]; u = d @ e[k]; o = d @ np.array([-e[k][1], e[k][0]]); v = z[J] - zu[k]; a = (abs(u) < .27) & (o > -.40) & (o < .55); N[k] = np.histogram(v[a], BZ)[0]; up[k] = (a & (v > 1.6) & (v < 3.5)).sum(); gd[k] = ((abs(u) < .27) & (o > .65) & (o < 1.65) & (abs(v) < .22)).sum()
        R.append((i, w, s, N, up, zu, zl, gd))
    return R

def judge(N, up, L, gd):
    """区間の合計から (種類, かべの高さ, 上の端の高さ, 上の端の点の数/m)"""
    g = gd.sum() / L
    if g < 3.5: return 3, 0., 0., 0.                                                            # 見えない所
    f = 17 / min(g, 24.); h = N.sum(0) / L * f; up = up * f; c = BZ[:-1] + .025; g2 = np.convolve(h, np.ones(3), 'same')                     # 15 cm の中の点の数
    if up.sum() / L > 3: return 0, 0., 0., 0.                                                    # 木・生け垣・建物
    T = np.nonzero((c > .62) & (c < 1.38) & (g2 > .55))[0]
    if not len(T): return 0, 0., 0., 0.
    t = T[-1]; t = max(range(max(t - 3, 0), t + 1), key=lambda k: g2[k]); d = float(h[(c > c[t] - .13) & (c < c[t] + .13)].sum()); top = float(np.average(c[max(t - 2, 0):t + 3], weights=h[max(t - 2, 0):t + 3] + 1e-6))
    if d > 5.2: return 2, top, top, d
    m = (c > .17) & (c < top - .22); lo = 0.
    if m.any():
        k = np.nonzero(m & (g2 > 4.))[0]
        if len(k): lo = float(c[k[-1]])
        mid = h[m & (c > lo + .10)].sum() / max((top - .22 - max(lo + .10, .17)) / .1, 1)                 # 棒の間の点（10 cm・1 m あたり）
        if mid > 2.6: return 2, top, top, d
    return 1, lo, top, d

def cell(X, Y):
    O = []
    for i, w, s, N, up, zu, zl, gd in measure(X, Y):
        n = len(s); q = np.zeros((n, 4))
        for k in range(n): a, b = max(0, k - 5), min(n, k + 6); q[k] = judge(N[a:b], up[a:b], (b - a) * (s[1] - s[0]), gd[a:b])
        K = q[:, 0].astype(int); K = np.array([np.bincount(K[max(0, k - 3):k + 4], minlength=4).argmax() for k in range(n)]); a = 0; r = (s[1] - s[0]) / 2
        while a < n:
            b = a
            while b + 1 < n and K[b + 1] == K[a]: b += 1
            m = np.arange(a, b + 1)[q[a:b + 1, 0] == K[a]]
            if K[a] in (1, 2) and len(m) >= 4: med = lambda j: round(float(np.median(q[m, j])), 2); O.append(dict(w=i, a=round(float(s[a] - r), 2), b=round(float(s[b] + r), 2), k=int(K[a]), lo=med(1), hi=med(2), d=med(3), ph=round(float(w['ph'] or 0), 2), step=round(float(np.median(zu - zl)), 1), at=[round(float(v), 1) for v in np.r_[np.interp(s[(a + b) // 2], np.r_[0, np.cumsum(np.hypot(*np.diff(w['P'], axis=0).T))], w['P'][:, 0]), np.interp(s[(a + b) // 2], np.r_[0, np.cumsum(np.hypot(*np.diff(w['P'], axis=0).T))], w['P'][:, 1])]]))
            a = b + 1
    if O:                                                                                    # もう塀・柵がある割合
        T, G = fenced(X, Y); from shapely.geometry import Point; import civil as CV; W = CV.load(X, Y)['walls']
        for o in O: q = along(W[o['w']], np.arange(o['a'] + .25, o['b'], .5))[0]; o['fen'] = round(float(np.mean([any(G[j].distance(Point(*p)) < .75 for j in T.query(Point(*p).buffer(.8))) for p in q])), 2)
    return O

def fenced(X, Y):
    """もうある塀・柵（原点 E0, N0）"""
    import charts as CH, shapely, shapely.wkb, shapely.affinity
    G = [shapely.affinity.translate(shapely.wkb.loads(r['poly']), -E0, -N0) for r in CH.load_cells(X, Y, 1, True) if (r.get('attr') or {}).get('src') == 'fen']; return shapely.STRtree(G), G

def along(w, s):
    """壁の線の上の位置（原点からの m）と、上の段の地面の高さ"""
    import civil as CV
    P = np.asarray(w['P'], float); L = np.r_[0, np.cumsum(np.hypot(*np.diff(P, axis=0).T))]; return np.c_[np.interp(s, L, P[:, 0]), np.interp(s, L, P[:, 1])], CV.prof(w, s)[0]

def vote(X, Y, O):
    """写真の領域分けで確かめる: 棒のある高さが「柵」と読まれた割合 fe、「壁・建物」wa、「緑」ve、写真の数 np"""
    import civil as CV, charts as CH, votes as VT
    if not O: return O
    import facades_run as FR; p = f'{OUT}/charts/{X}_{Y}.pkl'; B = (FR.charts_of(X, Y) if os.path.exists(p) else CH.build(X, Y))[0]
    V = VT.Votes(X, Y, B); W = CV.load(X, Y)['walls']
    for o in O:
        n = max(1, int(round((o['b'] - o['a']) / 4))); c = np.zeros(4); m = 0
        for j in range(n):
            s = o['a'] + (o['b'] - o['a']) * (j + np.linspace(.1, .9, 5)) / n; q, zu = along(W[o['w']], s); z = o['lo'] + (o['hi'] - o['lo']) * .55 if o['k'] == 1 else o['hi'] * .7
            for day, d, a in V.labels(np.c_[q, zu + z], 16., 2.2, 6): g = a[a != 255]; m += len(g) > 0; c += [(g == 4).mean(), np.isin(g, (2, 3)).mean(), np.isin(g, (8, 9)).mean(), 1.] if len(g) else 0
        o.update(fe=round(c[0] / max(c[3], 1), 2), wa=round(c[1] / max(c[3], 1), 2), ve=round(c[2] / max(c[3], 1), 2), np=int(m))
    return O

def job(a):
    X, Y = a; f = f'{GD}/{X}_{Y}.json'; os.makedirs(GD, exist_ok=True); O = vote(X, Y, cell(X, Y)); json.dump(O, open(f + '.t', 'w')); os.replace(f + '.t', f); return X, Y, O

# ---------------------------------------------------------------- 書き出しの時に使う部分
INOX, BRONZE, DARK = (.27, .27, .262), (.20, .145, .065), None
# 写真で見た場所: x, y, 半径, かべの高さ, 上の端, 棒の形（2 横の管、1 たての棒）, 棒の色, かべの色（線形 rgb）。この中の擁壁は、はしからはしまで同じ造り
LOOK = ((404, 177, 16, .55, 1.06, 2, INOX, (.60, .50, .46)), (738, 104, 26, .48, 1.24, 1, BRONZE, (.66, .42, .32)), (-754, -66, 16, .80, 1.10, 2, INOX, (.60, .55, .46)), (-816, -87, 12, .80, 1.10, 2, INOX, (.60, .55, .46)), (-837, -130, 14, .62, 1.05, 2, INOX, (.50, .44, .36)), (286, -676, 24, .66, 1.12, 2, INOX, (.58, .56, .52)))

def plan(X, Y):
    """描く物の一覧 [(壁, a, b, かべの高さ, 上の端（なければ None）, 形, 色, かべの色, もとの胸壁の高さ)]"""
    import civil as CV
    W = CV.load(X, Y)['walls']; f = f'{GD}/{X}_{Y}.json'; R = []; done = set()
    for i, w in enumerate(W):
        if w.get('nog'): continue
        P = np.asarray(w['P'], float); L = float(np.hypot(*np.diff(P, axis=0).T).sum()); m = along(w, np.array([L / 2]))[0][0]
        for x, y, r, lo, hi, st, col, wc in LOOK:
            if math.hypot(m[0] - x, m[1] - y) < r: R.append((w, 0., L, lo, hi, st, col, wc, w['ph'] or 0)); done.add(i); break
    for o in json.load(open(f)) if os.path.exists(f) else []:
        w = W[o['w']]
        if o['w'] in done or o['b'] - o['a'] < 4 or w['water'] and o['ph']: continue
        if o['k'] == 1 and o['lo'] >= .4 and o['hi'] - o['lo'] >= .3 and o['d'] <= 4.4: R.append((w, o['a'], o['b'], o['lo'], o['hi'], 2, INOX, None, o['ph']))
        elif o['ph'] or o.get('fen', 0) > .4 or o['ve'] > .35: continue
        elif o['k'] == 1 and .75 <= o['hi'] <= 1.35 and .6 <= o['d'] <= 5 and o['step'] < 12: R.append((w, o['a'], o['b'], o['lo'] if o['lo'] > .16 else 0., o['hi'], 1, DARK, None, 0))
        elif o['k'] == 2 and .4 <= o['hi'] <= 1.35: R.append((w, o['a'], o['b'], o['hi'], None, 0, None, None, 0))
    return R

def ensure(X, Y):
    """まだ測っていなければ、ここで測る（6〜10 秒）"""
    f, c = f'{GD}/{X}_{Y}.json', OUT + '/' + os.environ.get('CIV', 'civ') + f'/{X}_{Y}.pkl'
    if not os.path.exists(f) or os.path.exists(c) and os.path.getmtime(f) < os.path.getmtime(c): job((X, Y))

def trim(X, Y, B, W):
    """胸壁として高く作った所を、本当のかべの高さまで下げる（上は、すける手すりとして別に描く）"""
    from scipy.spatial import cKDTree
    import shapely.geometry as sg
    Q = [np.c_[along(w, np.arange(a, b + .1, .25))[0], along(w, np.arange(a, b + .1, .25))[1] + max(lo, .03)] for w, a, b, lo, hi, st, col, wc, ph in plan(X, Y) if hi and ph > lo + .05]
    if not Q: return
    Q = np.concatenate(Q); T = cKDTree(Q[:, :2]); mine = lambda b: (B[b]['rec'].get('attr') or {}).get('quay') and B[b].get('own')
    for w in W:
        if not mine(w['b']) or w['vis'].is_empty: continue
        a = w['q'][0][:, :2]; c = a.mean(0); J = np.array(T.query_ball_point(c, np.hypot(*(a - c).T).max() + .6), int)
        if not len(J): continue
        q = Q[J]; o = np.abs(q[:, :2] @ w['n'] - w['c']); u = q[:, :2] @ w['d']; s0, s1 = (a @ w['d']).min(), (a @ w['d']).max(); k = (o < .6) & (u > s0 - .3) & (u < s1 + .3)
        if not k.any(): continue
        u, z = u[k], q[k, 2]; i = np.argsort(u); u, z = u[i], z[i]; e = .13 if s1 - s0 > .8 else 1.; w['vis'] = w['vis'].difference(sg.Polygon(np.r_[np.c_[u, z], [[u[-1] + e, z[-1]], [u[-1] + e, z.max() + 5], [u[0] - e, z.max() + 5], [u[0] - e, z[0]]]]).buffer(0))
    for i, b in enumerate(B):
        if not mine(i): continue
        for j, (q, n, a) in enumerate(b['roofs']):
            d, k = T.query(q[0][:, :2])
            if (d < .7).mean() > .5: b['roofs'][j] = ([np.c_[h[:, :2], np.where((D := T.query(h[:, :2]))[0] < .7, np.minimum(h[:, 2], Q[D[1], 2]), h[:, 2])] for h in q], n, a)

def draw(gen, t, TS, railk, code):
    """手すりと、足りなかった胸壁を、タイル t の「写真のない壁」に足す。頂点 = x, y, z, 横, 上からの深さ（かべは地面からの高さ）[cm], 種類"""
    X, Y = int((t[0] * TS + E0) // 250) * 250, int((t[1] * TS + N0) // 250) * 250; O = np.array([t[0] * TS, t[1] * TS]); C = lambda v: np.round(np.asarray(v) * 100).astype(int); n = 0
    import metro as MTO
    for w, a, b, lo, hi, st, col, wc, ph in plan(X, Y):
        if MTO.wall(w['P']): continue                                                          # 地下鉄の入口の壁（metro.py が作る）
        s = np.linspace(a, b, max(2, int((b - a) / 1.2) + 1)); q, zu = along(w, s); e = np.gradient(q, axis=0); e /= np.maximum(np.hypot(*e.T), 1e-9)[:, None]; l = np.c_[-e[:, 1], e[:, 0]]; m = (q[:-1] + q[1:]) / 2 - O; k = ((m >= 0) & (m < TS)).all(1)
        def band(off0, z0, off1, z1, kind, dep):
            nonlocal n
            for i in np.flatnonzero(k):
                P = np.array([[*(q[i + g] + l[i + g] * f - O), zu[i + g] + h] for g, f, h in ((0, off0, z0), (1, off0, z0), (1, off1, z1), (0, off1, z1))]); d = np.array([dep(z0), dep(z0), dep(z1), dep(z1)]); gen.add(np.c_[C(P), C([s[i], s[i + 1], s[i + 1], s[i]]), C(d), np.full(4, kind)], np.array([[0, 1, 2], [0, 2, 3]])); n += 1
        if hi: K = railk(col, .1) + (4096 if st == 2 and col else 0); band(.17, max(lo, 0.) - .02, .17, hi, K, lambda z: hi - z)
        if not ph and lo > .2:
            K = code(np.float64((wc or (.60, .57, .52))[::-1]) * 255); f = lambda z: z; band(0., -.05, 0., lo, K, f); band(.34, lo, .34, -.05, K, f); band(0., lo, .34, lo, K, f)
    return n

if __name__ == '__main__':
    from multiprocessing import Pool
    C = [tuple(map(int, c.split(','))) for c in sys.argv[2:]]
    with Pool(int(sys.argv[1])) as p:
        for X, Y, O in p.imap_unordered(job, C):
            for o in O: print(X, Y, *(f'{k} {v}' for k, v in o.items()), flush=True)
