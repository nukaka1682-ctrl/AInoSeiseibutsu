"""250 m の升目ごとに、壁の写真をまとめて作る。
使い方: python3 facades_run.py <並列> <X,Y> [X,Y ...]      → $OUT/fac/X_Y.pkl"""
import sys, os
for k in ('OMP_NUM_THREADS', 'OPENBLAS_NUM_THREADS'): os.environ.setdefault(k, '1')
import json, pickle, time, glob, numpy as np, cv2, threading
from concurrent.futures import ThreadPoolExecutor
from multiprocessing import Pool
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import zlib
from common import *
import panolib as PL, charts as CH, facades as F
FD = OUT + '/fac'; LOW, UP, HL = 64., 32., 4.6                                              # 足元の帯と上の帯の細かさ（px/m）、足元の帯の高さ
G = {}

def charts_of(X, Y):
    p = f'{OUT}/charts/{X}_{Y}.pkl'; os.makedirs(OUT + '/charts', exist_ok=True)
    if not os.path.exists(p): r = CH.build(X, Y); t = f'{p}.{os.getpid()}'; open(t, 'wb').write(zlib.compress(pickle.dumps(r, 4), 1)); os.replace(t, p)
    b = open(p, 'rb').read(); return pickle.loads(zlib.decompress(b) if b[:1] == b'x' else b)

def bands_of(c, zg):
    if c.get('opt'): return [(c['z1'], c['z0'], c['opt']['D'])]
    lo, hi = float(np.min(zg)), float(np.max(zg)); zb = max(c['z0'], lo - .3); z1 = c['z1']
    if zb > hi + 3.5: return [(z1, zb, UP)]                                                # 地面に接していない壁
    zm = hi + HL
    if z1 - zm < 1.6: return [(z1, zb, LOW)]
    return [(z1, zm, UP), (zm, zb, LOW)]

def init(X, Y):
    G['C'] = charts_of(X, Y); G['sc'] = F.Scene(G['C'][0], X, Y); G['img'] = F.Images(nsd=60, nhd=7); G['ex'] = ThreadPoolExecutor(5); slim()

def work(ch):
    C = G['C'][2]; img = G['img']; P = []; out = []; F.poses()
    for i in ch:
        i, av = i if isinstance(i, tuple) else (i, None)
        try:
            t = time.time(); c = dict(C[i], avoid=av) if av else C[i]; op = c.get('opt') or {}
            if 'pn' in op:                                                                  # ポン・ヌフの側面は専用の絵から
                import pontneuf as PN
                im = PN.chart_image(c, op['pn'], c['z0'], c['z1'], op['D']); out.append((i, dict(zg=np.full(4, c['z0'], np.float32), len=c['len'], ids=[], n=1, nm=[], q=1., hz=0., lum=120., miss=0., fin=True, b=[dict(zt=c['z1'], zb=c['z0'], D=op['D'], sh=im.shape[:2], im=cv2.imencode('.webp', im, [cv2.IMWRITE_WEBP_QUALITY, 92])[1].tobytes(), cov=cv2.imencode('.png', np.full((4, 4), 255, np.uint8))[1].tobytes())], dt=0.))); continue
            p = F.plan(c, G['sc'], img, (c.get('opt') or {}).get('D', 48))
            if p is None: out.append((i, None)); continue
            fu = {v['id']: G['ex'].submit(PL.get_pano, img.meta(v['id']), 'hd') for v in p['V'] if v['hd']}; P.append((i, c, p, fu, time.time() - t))
        except Exception as e: out.append((i, dict(err=repr(e)[:300])))
    use = lambda q: [v for v in q[2]['V'] if v['hd']]
    while P:                                                                                    # もう読みこんである写真で描ける壁から先に描く（大きい写真の読み直しを減らす）
        i, c, p, fu, dt = P.pop(min(range(len(P)), key=lambda k: (sum(not img.has(v['id'], 'full' if v['far'] else 'hd') for v in use(P[k])), k)))
        try:
            for f in fu.values(): f.result()
            t = time.time(); bs = bands_of(c, p['zg']) if p['far'] < .6 else [(c['z1'], max(c['z0'], float(np.min(p['zg'])) - .3), 20.)]; R = F.render(c, p, img, bs); r = dict(far=round(p['far'], 2), zg=p['zg'][::6], len=c['len'], ids=[v['id'] for v in p['V']], n=p['n'], nm=p['nm'], q=round(p['q'], 3), hz=round(p['hz'], 3), lum=round(p['lum'], 1), miss=round(p['miss'], 3), b=[], **(dict(av=c['avoid']) if c.get('avoid') else {}))
            for (zt, zb, D), (im, cov) in zip(bs, R): r['b'].append(dict(zt=zt, zb=zb, D=D, sh=im.shape[:2], im=cv2.imencode('.webp', im, [cv2.IMWRITE_WEBP_QUALITY, 92])[1].tobytes(), cov=cv2.imencode('.png', cv2.resize(cov, (max(1, cov.shape[1] // 8), max(1, cov.shape[0] // 8)), interpolation=cv2.INTER_AREA))[1].tobytes()))
            r['dt'] = round(dt + time.time() - t, 2); out.append((i, r))
        except Exception as e: out.append((i, dict(err=repr(e)[:300])))
    return out

def morton(x, y):
    r = 0
    for b in range(10): r |= ((int(x) >> b) & 1) << (2 * b) | ((int(y) >> b) & 1) << (2 * b + 1)
    return r

def cell(X, Y, n):
    p = f'{FD}/{X}_{Y}.pkl'; os.makedirs(FD, exist_ok=True)
    t0 = time.time(); B, W, C = charts_of(X, Y); k = []; res = pickle.load(open(p, 'rb')) if os.path.exists(p) else {}
    for i, c in enumerate(C):
        if c['area'] < 1.5 or c['len'] < .5 or i in res or CH.rail(B[c['b']]) or (c['ring'] == -2 and (c['area'] < 5 or c['z1'] - c['z0'] < 1.8)): continue
        m, _ = F.chart_points(c, np.array([c['len'] / 2]), np.array([0.])); k.append((morton((m[0, 0] + E0 - X) / 8, (m[0, 1] + N0 - Y) / 8), i))
    k = [i for _, i in sorted(k)]; m = 40 if n == 1 else 12; ch = [k[j:j + m] for j in range(0, len(k), m)]
    if not k: print('skip', X, Y, flush=True); return
    print(X, Y, 'charts', len(k), 'prep', round(time.time() - t0), 's', flush=True)
    slim()
    with Pool(n, init, (X, Y)) as pool:
        for j, o in enumerate(pool.imap_unordered(work, ch)):
            res.update(o)
            if j % 5 == 4: print(X, Y, j + 1, len(ch), round(time.time() - t0), 's', flush=True)
        import people as PE
        AV = {}; ks = None; nb = 0
        for _ in range(3):                                                                       # 人や車が描かれてしまった所を、別の写真に差し替える
            try: new = PE.find(C, res, ks)
            except Exception as e: print('people', repr(e)[:200], flush=True); break
            if not new: break
            for i, v in new.items(): AV.setdefault(i, []).extend(v); nb += len(v)
            k2 = sorted(new); ks = set(k2)
            for o in pool.imap_unordered(work, [[(i, AV[i]) for i in k2[j:j + 6]] for j in range(0, len(k2), 6)]): res.update({i: r for i, r in o if r and 'b' in r})
        print(X, Y, 'people', len(AV), 'walls', nb, 'boxes', round(time.time() - t0), 's', flush=True)
    er = [r['err'] for r in res.values() if r and 'err' in r]; ok = [r for r in res.values() if r and 'b' in r]; pickle.dump(res, open(p + '.tmp', 'wb')); os.replace(p + '.tmp', p)
    print(X, Y, 'DONE', round(time.time() - t0), 's ok', len(ok), 'none', sum(r is None for r in res.values()), 'err', len(er), er[:2], 'MB', round(sum(len(b['im']) for r in ok for b in r['b']) / 1e6, 1), 'Mpx', round(sum(b['sh'][0] * b['sh'][1] for r in ok for b in r['b']) / 1e6, 1), flush=True)

if __name__ == '__main__':
    for a in sys.argv[2:]: cell(*map(int, a.split(',')), int(sys.argv[1]))
    print('ALLDONE', flush=True)
