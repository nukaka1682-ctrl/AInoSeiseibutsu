"""建物の形を直した（toits.py, tours.py）あとで、前に作った壁の写真を、新しい壁の表（charts.py）へ移す。
同じ平面にある壁どうしで、前の絵が新しい壁の見える所をほとんど覆っていれば、切り出して使う。覆っていない壁だけを、facades_run.py が作り直す。
使い方: python3 reprise.py charts2,fac2 X,Y …      新しい表と、移した記録を out/charts2, out/fac2 に書く（このあと FAC=fac2 CHARTS=charts2 facades_run.py で、足りない壁だけを作る）
        python3 reprise.py 数える X,Y …            書かずに、作り直しの要る壁を数える"""
import os, sys, pickle, zlib, math, time, numpy as np, cv2, shapely, shapely.geometry as sg, shapely.affinity as sa
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import *
import charts as CH, facades as F, facades_run as FR, tours as TO, toits as TT

def offset(c, o):
    """新しい壁の表 c の s → 前の壁の表 o の s へのずれと、同じ平面にある長さの割合 | None"""
    v = []; L = 0.
    for g in c['seg']:
        m = np.asarray(g[2], float)[:2] + np.asarray(g[3], float)[:2] * (g[1] - g[0]) / 2; n = np.asarray(g[4], float).ravel()[:2]
        for q in o['seg']:
            p, d, k = np.asarray(q[2], float)[:2], np.asarray(q[3], float)[:2], np.asarray(q[4], float).ravel()[:2]
            if k @ n < .9985 or abs((m - p) @ n) > .10: continue
            s = q[0] + (m - p) @ d
            if q[0] - (g[1] - g[0]) / 2 - .1 <= s <= q[1] + (g[1] - g[0]) / 2 + .1: v.append((s - (g[0] + g[1]) / 2, g[1] - g[0])); break
        L += g[1] - g[0]
    if not v: return None
    a = np.array(v); o_ = float(a[np.argsort(a[:, 0])[len(a) // 2], 0]); k = np.abs(a[:, 0] - o_) < .12; return o_, float(a[k, 1].sum() / max(L, 1e-6))

def shape(c, W):
    """壁の見える所（表の s, z）"""
    P = [sa.translate(W[k]['vis'], W[k]['so'] - float(W[k]['a'] @ W[k]['d'])) for k in c['walls'] if not W[k]['vis'].is_empty]
    return shapely.unary_union(P) if P else sg.Polygon()

def crop(r, L, off):
    """前の記録を、新しい壁の長さに切り出す（足りない所は、写っていない印にする）"""
    if abs(off) < .03 and abs(L - r['len']) < .03: return dict(r)
    o = dict(r, len=L, b=[]); zg = np.atleast_1d(r['zg']); n = len(zg); x = (np.arange(max(2, int(round(L * n / max(r['len'], .1))))) + .5) / max(2, int(round(L * n / max(r['len'], .1)))) * L + off; o['zg'] = np.interp(x / r['len'] * n - .5, np.arange(n), zg).astype(np.float32)
    for b in r['b']:
        im, cv = cv2.imdecode(np.frombuffer(b['im'], np.uint8), 1), cv2.imdecode(np.frombuffer(b['cov'], np.uint8), 0); h, w = im.shape[:2]; D = w / r['len']; w2 = max(1, int(round(L * D))); M = np.float32([[1, 0, -off * D], [0, 1, 0]])
        i2 = cv2.warpAffine(im, M, (w2, h), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE); hc, wc = cv.shape; Dc = wc / r['len']; wc2 = max(1, int(round(L * Dc))); c2 = cv2.warpAffine(cv, np.float32([[1, 0, -off * Dc], [0, 1, 0]]), (wc2, hc), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT, borderValue=0)
        o['b'].append(dict(b, sh=(h, w2), im=cv2.imencode('.webp', i2, [cv2.IMWRITE_WEBP_QUALITY, 93])[1].tobytes(), cov=cv2.imencode('.png', c2)[1].tobytes()))
    return o

def lack(r, P):
    """見える所 P のうち、記録の絵が写していない割合"""
    a, b = 0., P.area
    if b < 1e-3: return 0.
    for q in r['b']:
        cv = cv2.imdecode(np.frombuffer(q['cov'], np.uint8), 0); h, w = cv.shape; Dx, Dy = w / r['len'], h / (q['zt'] - q['zb']); m = np.zeros((h, w), np.uint8)
        for g in getattr(P.intersection(sg.box(0, q['zb'], r['len'], q['zt'])), 'geoms', [P.intersection(sg.box(0, q['zb'], r['len'], q['zt']))]):
            if g.geom_type != 'Polygon' or g.is_empty: continue
            cv2.fillPoly(m, [np.round(np.c_[np.array(g.exterior.coords)[:, 0] * Dx - .5, (q['zt'] - np.array(g.exterior.coords)[:, 1]) * Dy - .5] * 16).astype(np.int32)], 1, cv2.LINE_8, 4)
            for k in g.interiors: cv2.fillPoly(m, [np.round(np.c_[np.array(k.coords)[:, 0] * Dx - .5, (q['zt'] - np.array(k.coords)[:, 1]) * Dy - .5] * 16).astype(np.int32)], 0, cv2.LINE_8, 4)
        a += float((m * (cv / 255.)).sum() / (Dx * Dy))
    return float(np.clip(1 - a / b, 0, 1))

want = lambda B, c: not (c['area'] < 1.5 or c['len'] < .5 or CH.rail(B[c['b']]) or (c['ring'] == -2 and (c['area'] < 5 or c['z1'] - c['z0'] < 1.8)))

def encore(b, c, r):
    """写真の足りない壁に、「もう一度えらんでみる」印をつける（facades_run.py が、前よりよく写る時だけ作り直す）"""
    if not r or 'b' not in r or r.get('fin') or r['miss'] is None or r['miss'] < .25 or c['z1'] - c['z0'] < 2.5 or c['area'] * r['miss'] < 4 or (b['rec'].get('attr') or {}).get('src') in ('fen', 'civ') or c.get('opt'): return r
    return dict(r, again=1)

def move(O, R0, N, log=None):
    """前の表 O と記録 R0 → 新しい表 N の番号の記録、作り直す壁の番号"""
    (B0, W0, C0), (B, W, C) = O, N; old = {}; R = {}; redo = []; T = dict(same=0, crop=0, none=0, tour=0, redo=0, small=0, again=0)
    for j, c in enumerate(C0): old.setdefault(B0[c['b']]['rec']['key'], []).append(j)
    S0, S = FR.sig(C0), FR.sig(C)
    V = [b['poly'].buffer(.7) for b in B if b['rec'].get('cano')]; V = shapely.unary_union(V) if V else sg.Polygon(); beh = lambda c: not V.is_empty and not B[c['b']]['rec'].get('cano') and any(V.contains(sg.Point(np.asarray(g[2], float)[:2] + np.asarray(g[3], float)[:2] * (g[1] - g[0]) * f + np.asarray(g[4], float).ravel()[:2] * .1)) for g in c['seg'] for f in (.2, .5, .8))      # 張り出しのうしろの壁
    for i, c in enumerate(C):
        if TO.rec(c): T['tour'] += 1; continue
        J = old.get(B[c['b']]['rec']['key'], []); hit = False
        if J:
            d = np.linalg.norm(S0[J] - S[i], axis=1); j = J[int(d.argmin())]
            if d.min() < .03:
                T['same'] += 1
                r = R0.get(j)
                if CH.holy(B[c['b']]) and c['area'] >= 12 and c['z1'] - c['z0'] >= 3.5 and (not r or 'b' not in r or r['miss'] > .3) and want(B, c): redo.append(i); T['redo'] += 1; continue      # 教会の、写真の足りない壁は、遠くの写真も使って作り直す
                if (not r or 'b' not in r or r['miss'] > .25) and want(B, c) and beh(c): redo.append(i); T['redo'] += 1; continue      # 箱にかくれていた壁
                if j in R0: R[i] = encore(B[c['b']], c, r); T['again'] += bool(R[i] and R[i].get('again'))
                continue
        P = None; best = None
        for j in J:
            if j not in R0 or min(C0[j]['z1'], c['z1']) - max(C0[j]['z0'], c['z0']) < .3: continue
            q = offset(c, C0[j])
            if q is None or q[1] < .8: continue
            r = R0[j]; P = shape(c, W) if P is None else P; box = sg.box(-q[0], C0[j]['z0'] - .4, C0[j]['len'] - q[0], C0[j]['z1'] + .4); k = P.intersection(box).area / max(P.area, 1e-6)
            if best is None or k > best[0]: best = (k, j, q[0], r)
        if best and best[0] > .95:
            k, j, off, r = best
            if r is None or 'b' not in r: hit = True; R[i] = r; T['none'] += 1
            else:
                o = crop(r, c['len'], off); l0 = r['miss'] if r['miss'] is not None else 1.; l1 = lack(o, P)
                if l1 < max(.12, l0 + .08) or (P.area - (1 - l1) * P.area) < .8: o['miss'] = round(min(l1, 1.), 3) if abs(l1 - l0) > .05 else r['miss']; R[i] = encore(B[c['b']], c, o); T['again'] += bool(R[i].get('again')); T['crop'] += 1; hit = True
        if not hit:
            if want(B, c): redo.append(i); T['redo'] += 1
            else: T['small'] += 1
    return R, redo, T

def table(X, Y, toit):
    """屋根の直しのフォルダー（'' = 直す前）を指定して、壁の表を作る"""
    a = TT.TD; TT.TD = f'{OUT}/{toit}' if toit else '/nulle'; TT._C.clear()
    try: return CH.build(X, Y)
    finally: TT.TD = a; TT._C.clear()

def cell(X, Y, to=None, before='', src=OUT + '/fac'):
    """to = (表のフォルダー, 記録のフォルダー): 新しい表と、移した記録を書く。before = 前の記録を作ったときの、屋根の直しのフォルダー"""
    t0 = time.time(); p = f'{src}/{X}_{Y}'; N = CH.build(X, Y); S = FR.sig(N[2])
    if not os.path.exists(p + '.pkl'): print(X, Y, 'no record', flush=True); return None
    A = np.load(p + '.sig.npy') if os.path.exists(p + '.sig.npy') else None; R0 = pickle.load(open(p + '.pkl', 'rb'))
    if A is not None and A.shape == S.shape and np.abs(A - S).max() < .01: R, redo, T = R0, [i for i, c in enumerate(N[2]) if i not in R0 and want(N[0], c) and not TO.rec(c)], 'already new'; nO = len(S)
    else:
        O = table(X, Y, before); q = FR.sig(O[2]); nO = len(O[2])
        if A is not None and not (A.shape == q.shape and np.abs(A - q).max() < .01):                # 記録を作ったあとに、擁壁や塀を直した升: 同じ形の壁どうしを合わせ、変わった壁は作り直す
            from scipy.spatial import cKDTree
            d, j = cKDTree(A).query(q); m = {}
            for i in np.argsort(d):
                if d[i] < .03 and int(j[i]) not in m: m[int(j[i])] = int(i)
            R0 = {m[k]: r for k, r in R0.items() if k in m}; print(X, Y, 'old table', len(A), len(q), 'matched', len(m), flush=True)
        if any(k >= nO or r and 'len' in r and abs(O[2][k]['len'] - r['len']) > .02 for k, r in R0.items()): print(X, Y, 'WARNING: lengths differ', flush=True); return None
        R, redo, T = move(O, R0, N)
    a = sum(N[2][i]['area'] for i in redo); print(X, Y, 'charts', nO, '->', len(N[2]), T, 'redo area', round(a), 'of', round(sum(c['area'] for c in N[2])), f'{time.time()-t0:.0f} s', flush=True)
    if to:
        for d in to: os.makedirs(d, exist_ok=True)
        t = f'{to[0]}/{X}_{Y}.pkl'; open(t + '.tmp', 'wb').write(zlib.compress(pickle.dumps(N, 4), 1)); u = f'{to[1]}/{X}_{Y}'; pickle.dump(R, open(u + '.pkl.tmp', 'wb')); np.save(u + '.sig.npy', S); os.replace(u + '.pkl.tmp', u + '.pkl'); os.replace(t + '.tmp', t)
    return redo

if __name__ == '__main__':
    A = [tuple(map(int, a.split(','))) for a in sys.argv[2:]]; to = None if sys.argv[1] == '数える' else [f'{OUT}/{q}' for q in sys.argv[1].split(',')]
    for a in A: cell(*a, to)
