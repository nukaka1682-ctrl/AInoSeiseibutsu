"""地図（OSM・地籍）に載っていない低い塀・手すり壁・水盤のふち・花壇のふち・柵を、航空レーザーの点だけから線として見つける。
1. 25 cm の升ごとに「まわりの地面からの高さ」を出し、2. 向きごとの細長いふるいで「細く、長く、両わきが低い」所を拾い、3. 点に合わせて線を引き直す。
使い方: python3 murets.py <並列> X,Y …"""
import sys, os
for k in ('OMP_NUM_THREADS', 'OPENBLAS_NUM_THREADS'): os.environ.setdefault(k, '1')
import time, math, pickle, numpy as np, cv2, shapely, shapely.wkb, shapely.geometry as sg, shapely.ops
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import *
cv2.setNumThreads(1); O = np.array([E0, N0], float); RS = .25

def cloud(X, Y, m):
    """升のまわりの点（木を除く）: x, y, z, 種別（L93）"""
    from laspy import CopcReader, Bounds
    P = []; x0, y0, x1, y1 = X - m, Y - m, X + 250 + m, Y + 250 + m
    for kx in range(int(x0 // 1000), int(x1 // 1000) + 1):
        for ky in range(int(y0 // 1000), int(y1 // 1000) + 1):
            f = lidar_path(kx * 1000 + 1, ky * 1000 + 1)
            if not os.path.exists(f): continue
            a, b = np.maximum([x0, y0], [kx * 1000, ky * 1000]), np.minimum([x1, y1], [kx * 1000 + 1000, ky * 1000 + 1000]); q = CopcReader.open(f).query(Bounds(mins=a.astype(float), maxs=b.astype(float))); P.append(np.c_[np.asarray(q.x), np.asarray(q.y), np.asarray(q.z), np.asarray(q.classification)])
    return np.concatenate(P) if P else np.zeros((0, 4))

def find(X, Y, m=8, dbg=None):
    """→ [(P 折れ線 2 点 L93, 高さ（まわりの低い所から）, 幅, 点の埋まりぐあい)]"""
    import fences as FC, buildings as BL
    C = cloud(X, Y, m); x0, y1 = X - m, Y + 250 + m; n = int((250 + 2 * m) / RS); k = (C[:, 3] != 9); C = C[k]
    c = ((C[:, 0] - x0) / RS).astype(int).clip(0, n - 1); r = ((y1 - C[:, 1]) / RS).astype(int).clip(0, n - 1); ky = r * n + c; cl = C[:, 3]
    g = FC.F_fill(X, Y, m, n) if hasattr(FC, 'F_fill') else None
    import facades as F
    w = (X - m, Y - m, X + 250 + m, Y + 250 + m); g = F.fill_nan(ras_window('gnd', *w)).astype(np.float32); g = cv2.resize(g, (n, n), interpolation=cv2.INTER_LINEAR); h = C[:, 2] - g[r, c]
    veg = np.zeros((n, n), np.float32); np.add.at(veg, (r, c), np.isin(cl, (3, 4, 5)) & (h > .3)); veg = cv2.blur(veg, (5, 5)) * 25
    s = np.isin(cl, (1, 2, 64, 67)) & (h > -3) & (h < 2.6); hi = np.full((n, n), -9., np.float32); np.maximum.at(hi, (r[s], c[s]), h[s]); lo = np.full((n, n), 9., np.float32); np.minimum.at(lo, (r[s], c[s]), h[s]); cnt = np.zeros((n, n), np.float32); np.add.at(cnt, (r[s], c[s]), 1)
    # 床: まわり 1.25 m の低い方の高さ（両わきのどちらか低い方ではなく、両わきとも低いことを後で見る）
    lo_ = np.where(lo > 8, 9, lo); fl = cv2.erode(cv2.medianBlur(np.where(lo > 8, 0, lo), 3), np.ones((3, 3), np.uint8)); fl = cv2.erode(lo_, np.ones((9, 9), np.uint8)); fl = np.where(fl > 8, 0, fl)
    ft = np.zeros((n, n), np.uint8); FP = BL._fp()
    for i in FP['tree'].query(sg.box(*w)):
        p = FP['p'][i].buffer(.5)
        for q in (p.geoms if hasattr(p, 'geoms') else [p]):
            if not q.is_empty: cv2.fillPoly(ft, [np.int32(np.round(np.c_[(np.array(q.exterior.coords)[:, 0] - x0) / RS - .5, (y1 - np.array(q.exterior.coords)[:, 1]) / RS - .5]))], 1)
    up = hi - np.maximum(fl, -.6); wall = ((up > .28) & (hi > .22) & (hi < 2.2)).astype(np.float32); seen = (cnt > 0).astype(np.float32); low = ((up < .22) & (cnt > 0)).astype(np.float32); wall[(ft > 0) | (veg > 3)] = 0
    # 向きごとのふるい: 長さ 3 m の線の上に「高い」点が続き、両わき .6〜1.1 m は低い
    best = np.full((n, n), -9., np.float32); bt = np.zeros((n, n), np.int16); L = 13; K = 2 * L + 9
    def ker(t, off, half, wd):
        k = np.zeros((K, K), np.float32); e = np.array([math.cos(t), -math.sin(t)]); nn = np.array([math.sin(t), math.cos(t)]); yy, xx = np.mgrid[-(K // 2):K // 2 + 1, -(K // 2):K // 2 + 1]; a = xx * e[0] + yy * e[1]; b = xx * nn[0] + yy * nn[1] - off; k = (np.abs(a) <= half).astype(np.float32) * np.clip(1 - np.abs(b) / wd, 0, 1); return k / k.sum()
    A = np.arange(0, 180, 6)
    for i, a in enumerate(A):
        t = math.radians(a); k0 = ker(t, 0, L / 2, 1.); hit = cv2.filter2D(wall, -1, k0, borderType=0) / np.maximum(cv2.filter2D(seen, -1, k0, borderType=0), .25); sd = []
        for sgn in (-1, 1): k1 = ker(t, sgn * 3.6, L / 2, 1.6); sd.append(cv2.filter2D(wall, -1, k1, borderType=0) / np.maximum(cv2.filter2D(seen, -1, k1, borderType=0), .25))
        v = hit - .55 * (sd[0] + sd[1]) - .5 * np.maximum(sd[0], sd[1]); u = v > best; best[u] = v[u]; bt[u] = i
    if dbg is not None: dbg.update(hi=hi, up=up, wall=wall, best=best, bt=bt, ft=ft, veg=veg, g=g)
    # 強い所から順に線をのばす
    ys, xs = np.nonzero((best > .46) & (wall > 0)); od = np.argsort(-best[ys, xs]); used = np.zeros((n, n), bool); R = []; W = np.c_[C[s, 0], C[s, 1], h[s]]; fp = np.maximum(fl, -.6); wp = (h[s] - fp[r[s], c[s]]) > .28; wp &= (ft[r[s], c[s]] == 0) & (veg[r[s], c[s]] <= 3); from scipy.spatial import cKDTree; T_ = cKDTree(W[:, :2]); dirs = [np.array([math.cos(math.radians(a)), math.sin(math.radians(a))]) for a in A]
    for q in od:
        r_, c_ = ys[q], xs[q]
        if used[r_, c_]: continue
        p = np.array([x0 + (c_ + .5) * RS, y1 - (r_ + .5) * RS]); e = dirs[bt[r_, c_]]; a, b = -1.6, 1.6; grow = False
        for it in range(10):                                                                   # 点に合わせて向きを直し、両がわへのばす
            nn = np.array([-e[1], e[0]]); i = np.array(T_.query_ball_point(p + e * (a + b) / 2, (b - a) / 2 + 1.2)); d = W[i, :2] - p; u, t = d @ e, d @ nn; o = (u > a - .1) & (u < b + .1) & (np.abs(t) < .30) & wp[i]
            if o.sum() < 6: break
            M = np.c_[u[o], np.ones(o.sum())]; sl, ic = np.linalg.lstsq(M, t[o], rcond=None)[0]; p = p + nn * ic; e = e + nn * np.clip(sl, -.12, .12); e /= np.hypot(*e); nn = np.array([-e[1], e[0]]); d = W[i, :2] - p; u, t = d @ e, d @ nn; ok = (np.abs(t) < .28) & wp[i]; side = (np.abs(t) > .55) & (np.abs(t) < 1.15) & wp[i]; al = (np.abs(t) < .28)
            grow = False
            for sgn in (1, -1):
                end = b if sgn > 0 else -a; q_ = u * sgn; z = lambda lo, hi_: (q_ > lo) & (q_ < hi_); k1 = z(end, end + .8)
                if (ok & k1).sum() >= 2 and (ok & k1).sum() > .34 * (al & k1).sum() and (side & k1).sum() < 1.1 * (ok & k1).sum() + 2:
                    grow = True
                    if sgn > 0: b += .8
                    else: a -= .8
            if not grow and it > 1: break
            if b - a > 60: break
        while grow and b - a < 60:
            i = np.array(T_.query_ball_point(p + e * (a + b) / 2, (b - a) / 2 + 1.2)); d = W[i, :2] - p; u, t = d @ e, d @ nn; ok = (np.abs(t) < .28) & wp[i]; side = (np.abs(t) > .55) & (np.abs(t) < 1.15) & wp[i]; al = np.abs(t) < .28; grow = False
            for sgn in (1, -1):
                end = b if sgn > 0 else -a; q_ = u * sgn; k1 = (q_ > end) & (q_ < end + .8)
                if (ok & k1).sum() >= 2 and (ok & k1).sum() > .34 * (al & k1).sum() and (side & k1).sum() < 1.1 * (ok & k1).sum() + 2:
                    grow = True
                    if sgn > 0: b += .8
                    else: a -= .8
            if grow and b - a > 6:
                o = ok & (u > a) & (u < b); M = np.c_[u[o], np.ones(o.sum())]; sl, ic = np.linalg.lstsq(M, t[o], rcond=None)[0]; p = p + nn * ic; e = e + nn * np.clip(sl, -.05, .05); e /= np.hypot(*e); nn = np.array([-e[1], e[0]])
        i = np.array(T_.query_ball_point(p + e * (a + b) / 2, (b - a) / 2 + 1.2)); d = W[i, :2] - p; u, t = d @ e, d @ nn; o = (np.abs(t) < .28) & wp[i] & (u > a) & (u < b)
        if o.sum() >= 5: a, b = float(u[o].min()), float(u[o].max())
        cv2.line(im_ := used.astype(np.uint8), tuple(int(v) for v in ((p + e * a)[0] - x0, y1 - (p + e * a)[1]) / np.array(RS)), tuple(int(v) for v in ((p + e * b)[0] - x0, y1 - (p + e * b)[1]) / np.array(RS)), 1, 3); used |= im_ > 0; used[max(r_ - 1, 0):r_ + 2, max(c_ - 1, 0):c_ + 2] = 1
        if b - a < 2.6 or o.sum() < 9: continue
        bn = np.zeros(int(math.ceil((b - a) / .5)), bool); bn[((u[o] - a) / .5).astype(int).clip(0, len(bn) - 1)] = 1; fi = float(bn.mean()); sr = ((np.abs(t) > .55) & (np.abs(t) < 1.15) & wp[i] & (u > a) & (u < b)).sum() / o.sum()
        if fi < .62 or sr > (.32 if b - a < 6 else .5 if b - a < 12 else .7): continue
        zt = W[i[o], 2]; f_ = fp[((y1 - W[i[o], 1]) / RS).astype(int).clip(0, n - 1), ((W[i[o], 0] - x0) / RS).astype(int).clip(0, n - 1)]; wd = float(np.percentile(np.abs(t[o]), 85) * 2); R.append(dict(P=np.array([p + e * a, p + e * b]), h=float(np.percentile(zt - f_, 75)), hg=float(np.percentile(zt, 75)), w=wd, fi=fi, sr=float(sr), n=int(o.sum())))
    return R

def merge(R, gap=7.):
    """同じ直線の上にある切れぎれを、1 本につなぐ（柵は点が少なく、とぎれる）。間が本当にあるかは、あとで写真で確かめる"""
    R = sorted(R, key=lambda r: -np.hypot(*(r['P'][1] - r['P'][0]))); done = [False] * len(R); out = []
    for i, r in enumerate(R):
        if done[i]: continue
        done[i] = True; a, b = r['P']; l = np.hypot(*(b - a)); e = (b - a) / l; S = [(0., l, r)]; go = True
        while go:
            go = False; lo, hi = min(q[0] for q in S), max(q[1] for q in S)
            for j, q in enumerate(R):
                if done[j]: continue
                d = q['P'] - a; u = d @ e; t = d @ np.array([-e[1], e[0]]); f = (q['P'][1] - q['P'][0]); f = abs(f @ e) / np.hypot(*f)
                g_ = max(u.min() - hi, lo - u.max()); far = max(0., g_)
                if np.abs(t).max() < .30 + .02 * far and f > .985 and g_ < gap: S.append((float(u.min()), float(u.max()), q)); done[j] = True; go = True; break
        # まとめて引き直す
        Q = np.concatenate([q[2]['P'] for q in S]); w = np.repeat([np.hypot(*(q[2]['P'][1] - q[2]['P'][0])) for q in S], 2); c = (Q * w[:, None]).sum(0) / w.sum(); M = (Q - c) * np.sqrt(w)[:, None]; e2 = np.linalg.svd(M, full_matrices=False)[2][0]; e2 = e2 if e2 @ e > 0 else -e2; u = (Q - c) @ e2; L_ = sum(q[1] - q[0] for q in S); out.append(dict(P=np.array([c + e2 * u.min(), c + e2 * u.max()]), cov=L_ / max(u.max() - u.min(), 1e-6), h=float(np.average([q[2]['h'] for q in S], weights=w[::2])), hg=float(np.average([q[2]['hg'] for q in S], weights=w[::2])), k=len(S), sr=float(np.average([q[2]['sr'] for q in S], weights=w[::2]))))
    return out

def corner(R, d=1.3):
    """端どうしが近い 2 本の線を、交わる点までのばして、かどをつなぐ"""
    for i, r in enumerate(R):
        for ei in (0, 1):
            p = r['P'][ei]; best = None
            for j, q in enumerate(R):
                if j == i: continue
                for ej in (0, 1):
                    g = np.hypot(*(q['P'][ej] - p))
                    if g < d and (best is None or g < best[0]): best = (g, j, ej)
            if best is None: continue
            _, j, ej = best; q = R[j]; a, b = r['P'][1 - ei], p; e1 = (b - a) / max(np.hypot(*(b - a)), 1e-9); c, f = q['P'][1 - ej], q['P'][ej]; e2 = (f - c) / max(np.hypot(*(f - c)), 1e-9); D = e1[0] * e2[1] - e1[1] * e2[0]
            if abs(D) < .25: continue
            t = ((c - a)[0] * e2[1] - (c - a)[1] * e2[0]) / D; x = a + e1 * t
            if np.hypot(*(x - b)) < d and np.hypot(*(x - f)) < d: r['P'][ei] = x; q['P'][ej] = x
    return R

def ban(X, Y):
    """塀を探さない所: キャピトル広場（植木箱の列）、手で組み立てた噴水・像（mons.json）、手で組み立てた箱"""
    import capitole as CP, boites as BO
    A = [BO.area(1.1)]; f = f'{OUT}/game/t/mons.json'; A.append(sg.Polygon([np.array(CP.xy(u, v)) + O for u, v in ((-47, -67), (50, -67), (50, 47), (-47, 47))]))
    if os.path.exists(f): import json; A += [sg.Point(m[1] + E0, m[2] + N0).buffer(max(m[4], .5) + 1.6) for m in json.load(open(f))['m']]
    return shapely.union_all(A).intersection(sg.box(X - 9, Y - 9, X + 259, Y + 259))

def keep(L):
    """写真でも塀・柵だと言える物（.55 以上）と、それにつながる物だけを残す。短くて、ほかの塀とつながらない物（車のふち、いす、看板）は外す"""
    L = [w for w in L if w['seen'] and w['sc'] > .2]; n = len(L); l = np.array([np.hypot(*np.diff(w['P'], axis=0).T).sum() for w in L]); A = np.arange(n); par = list(A)
    def root(i):
        while par[i] != i: i = par[i]
        return i
    for i in range(n):
        for j in range(i):
            if min(np.hypot(*(p - q)) for p in L[i]['P'][[0, -1]] for q in L[j]['P'][[0, -1]]) < 1.3 or sg.LineString(L[i]['P']).distance(sg.LineString(L[j]['P'])) < .5: par[root(i)] = root(j)
    r = np.array([root(i) for i in A]); ok = {k: l[r == k].sum() >= 5. and sum(l[i] for i in A[r == k] if L[i]['sc'] >= .55) > .5 * l[r == k].sum() for k in set(r.tolist())}; return [w for i, w in enumerate(L) if ok[r[i]]]

def clear(L, old, RD, RT, FP, PT, PG):
    """道から見えない物（ほかの塀や建物の向こう）、店先のいす・ごみ箱の列（建物から 3 m 以内の歩道の短い線）、敷地の中の短い柵（門の開いた扉など）を外す"""
    out = []; W = shapely.union_all(old).buffer(-.85) if old else sg.Polygon()                                      # old は 1 m ふくらませてある
    for w in L:
        s = sg.LineString(np.asarray(w['P']) + O); l = s.length; q = [np.array(s.interpolate(t, normalized=True).coords[0]) for t in (.2, .5, .8)]; fr = 0
        for p in q:
            for j in np.atleast_1d(RT.query(p, 3)[1]) if RT is not None else ():
                r = sg.LineString([p + (RD[j, :2] - p) * .06, RD[j, :2]])
                if not r.intersects(W) and not any(FP['p'][i].buffer(-.3).intersects(r) for i in FP['tree'].query(r)): fr += 1; break
        if fr < 2: continue
        k = shapely.union_all([PG[i] for i in PT.query(s.buffer(1))]); inn = s.intersection(k).length / l if not k.is_empty else 0.; b = [FP['p'][i] for i in FP['tree'].query(s.buffer(3.4))]; nb = s.intersection(shapely.union_all([g.buffer(3.2) for g in b])).length / l if b else 0.
        if inn < .3 and nb > .7 and l < 9 or inn > .6 and w['kind'] == 2 and l < 8.5: continue
        out.append(w)
    return out

def run(a, save=True, dbg=None):
    """升の塀の結果 out/fen/X_Y.pkl の後ろに、点から見つけた塀を足す（前の番号は変えない）"""
    import props as PR
    FC = sys.modules['__main__'] if hasattr(sys.modules['__main__'], 'railtop') else __import__('fences')                    # fences.py から呼ばれた時は、その中身を使う（同じ物を 2 度読まない）
    X, Y = a; f = f'{OUT}/fen/{X}_{Y}.pkl'
    if not os.path.exists(f): return a, 'no fences'
    D = pickle.load(open(f, 'rb'))
    if D.get('mur') and save: return a, 'skip'
    t = time.time(); R = corner(merge(find(X, Y))); RD = PR.roads(); RD = RD[(np.abs(RD[:, 0] - X - 125) < 220) & (np.abs(RD[:, 1] - Y - 125) < 220)]; from scipy.spatial import cKDTree; RT = cKDTree(RD[:, :2]) if len(RD) else None
    old = [sg.LineString(np.asarray(w['P']) + O).buffer(1.0) for w in D['L'][:D.get('n0', len(D['L']))]]; bx = sg.box(X, Y, X + 250, Y + 250)
    def C(ft):
        out = []; U = shapely.union_all(old + [ft, ban(X, Y)])
        for r in R:
            l = sg.LineString(r['P']).intersection(bx).difference(U)
            for s in (l.geoms if hasattr(l, 'geoms') else [l]):
                if s.geom_type != 'LineString' or s.length < 2.4: continue
                V = np.array(s.coords)[:, :2]
                if RT is not None:
                    j = V.mean(0); q = RD[RT.query(j)[1], :2]; e = V[-1] - V[0]; d = q - V[0]; V = V[::-1] if e[0] * d[1] - e[1] * d[0] > 0 else V
                out.append(('las', None, V))
        return out
    FC.LOW = True
    try: G = FC.lines(X, Y, C=C); import buildings as BL; PT, PG, _ = FC.parcels(); L = clear(keep(FC.solve(G)), old, RD, RT, BL._fp(), PT, PG)
    finally: FC.LOW = False
    if dbg is not None: dbg.update(R=R, G=G, L=L, D=D)
    if save: D.setdefault('n0', len(D['L'])); D['L'] = D['L'] + L; D['rec'] = D['rec'] + [r for w in L for r in FC.record(w)]; D['mur'] = 1; pickle.dump(D, open(f + '.tmp', 'wb')); os.replace(f + '.tmp', f)
    return a, len(R), 'found', len(L), 'kept', round(sum(w['s'] for w in L)), 'm', round(time.time() - t, 1), 's'

if __name__ == '__main__':
    from multiprocessing import Pool
    import fences as FC, props; FC.parcels(); FC.barriers(); props.roads(); L = [tuple(map(int, a.split(','))) for a in sys.argv[2:]]
    with Pool(int(sys.argv[1])) as p:
        for r in p.imap_unordered(run, L): print(*r, flush=True)
