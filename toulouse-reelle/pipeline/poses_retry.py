"""うまく合わなかった写真（GoPro など）を、広い範囲で探し直す。
せまい通りでは屋根の端が近いので、わずかな形の違いでも角度のずれは大きくなる。そこで、ずれを m で測って良し悪しを決める。
使い方: python3 poses_retry.py <並列> [中心E 中心N 半径]      → retry.jsonl に書く（poses_smooth.py が raw.jsonl のあとに読む）
        python3 poses_retry.py test <並列> <枚数>             → 正しく合っている写真で試し、誤差を表示する"""
import sys, os, json, time, numpy as np
from multiprocessing import Pool
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import *
import panolib as PL, pose as PO, poses_run as PR
F2 = PR.PD + '/retry.jsonl'; SIG = np.array([5, 5, .3, 6, 3., 3.]); YAW = np.arange(-15, 15.1, 1.5)

def search(dsm, S, W, C0, rad=12, dz=0.):
    """位置（1 m おき）と方位（1.5 度おき）の総当たり。良い谷を 5 つまで返す"""
    B = []; n = int(rad)
    for a in range(-n, n + 1):
        for b in range(-n, n + 1):
            if a * a + b * b > n * n + 1: continue
            C = C0 + (a, b, dz); ix, iy = int((C[0] - dsm.x0) * 4), int((dsm.y1 - C[1]) * 4)
            if dsm.B[iy, ix] > -1e8: continue                                                 # 建物の中
            sk = PO.skyline(dsm.B, dsm.V, dsm.x0, dsm.y1, C[0], C[1], C[2], 360, 120); tb, tv = sk[:, 0], sk[:, 3]; ok = (tb > .05) & (tv < tb - .01)
            if ok.sum() < 40: continue
            th = np.nonzero(ok)[0].astype(float); ph = np.degrees(np.arctan(tb[ok])); jv = np.clip(((PO.PH1 - ph) / PO.DEG).astype(int), 0, PO.NPH - 1); u = (((th[None] - YAW[:, None]) % 360) / PO.DEG).astype(int) % PO.NAZ; tol = np.clip(np.degrees(.3 / np.maximum(sk[ok, 1] * np.hypot(1, tb[ok]), 1.)), .5, 4)
            e = np.minimum(np.abs(S[jv[None], u]) / tol, 4.); w = W[jv[None], u]; c = (e * w).sum(1) / np.maximum(w.sum(1), 40) + .25 * np.hypot(a, b) / 6 + .1 * np.abs(YAW) / 8
            B += [(float(c[k]), a, b, float(YAW[k])) for k in np.argsort(c)[:3]]
    B.sort(); K = []
    for q in B:
        if all(math.hypot(q[1] - k[1], q[2] - k[2]) > 2.2 or abs(q[3] - k[3]) > 5 for k in K): K.append(q)
        if len(K) >= 5: break
    return K

def solve(i, C0=None, hpr=None):
    P = PL.panos(); m = P['M'][i]; sg = PR.prep(i); dsm = PR.dsm_for(C0[0], C0[1]); S, W, _ = PO.sky_sdf(PO.level_labels(sg, rot_pano(*hpr))); R = []
    for q in search(dsm, S, W, C0):
        p, inf = PO.refine(dsm, S, W, C0, SIG, p0=np.array([q[1], q[2], 0, q[3], 0, 0.])); ix, iy = int((C0[0] + p[0] - dsm.x0) * 4), int((dsm.y1 - C0[1] - p[1]) * 4)
        if inf['cov'] is not None and dsm.B[iy, ix] < -1e8: R.append((inf['mm'] * 2 - inf['fm'] + .04 * math.hypot(p[0], p[1]) / 6, p, inf))
    if not R: return None
    R.sort(key=lambda r: r[0]); s, p, inf = R[0]; alt = [r[0] for r in R[1:] if math.hypot(r[1][0] - p[0], r[1][1] - p[1]) > 1.5 or abs(r[1][3] - p[3]) > 4]; return p, inf, s, (alt[0] if alt else 9.)

def one(r):
    try:
        t = time.time(); o = solve(PL.panos()['idx'][r['id']], np.array(r['C0']), r['hpr'])
        if o is None: return dict(id=r['id'], none=1)
        p, inf, s, alt = o; return dict(r, q=np.round(p, 4).tolist(), inf=inf, sc=round(float(s), 3), al=round(float(alt), 3), rt=1, dt=round(time.time() - t, 1))
    except Exception as e: return dict(id=r['id'], err=repr(e)[:200])

if __name__ == '__main__':
    import poses_smooth as PS
    P = PL.panos(); Q = {}
    for l in open(PR.F1):
        if l.endswith('}\n'):
            r = json.loads(l)
            if 'err' not in r: Q[r['id']] = r
    if sys.argv[1] == 'test':
        F = json.load(open(PR.PD + '/final.json')); rng = np.random.default_rng(0); L = [i for i, v in F.items() if v['good'] and v['kind'] in ('Max', 'osm') and i in Q and max(v['us'][:2]) < .25]; L = [L[k] for k in rng.permutation(len(L))[:int(sys.argv[3])]]; T = []
        with Pool(int(sys.argv[2])) as pool:
            for r in pool.imap_unordered(one, [Q[i] for i in L]):
                if 'q' not in r: continue
                a = np.array(r['C0']) + r['q'][:3]; b = np.array(F[r['id']]['C']); T.append((float(np.hypot(*(a - b)[:2])), r['inf']['mm'], r['inf']['fm'], r['inf']['med'], r['inf']['fr'], r['al'] - r['sc'], r['dt']))
        T = np.array(T); np.save(OUT + '/log/retry_test.npy', T); e = T[:, 0]; print('n', len(T), 'err pct', np.percentile(e, [25, 50, 75, 90, 95]).round(2), 's', T[:, 6].mean().round(1))
        for fm in (.4, .5, .6, .7):
            for al in (0, .1, .2, .3): k = (T[:, 2] > fm) & (T[:, 5] > al); print('fm>', fm, 'alt>', al, 'n', k.sum(), 'bad(>1m)', (e[k] > 1).sum(), 'med err', np.median(e[k]).round(2) if k.any() else '')
        sys.exit()
    dn = {json.loads(l)['id'] for l in open(F2) if l.endswith('}\n')} if os.path.exists(F2) else set(); T = [r for r in Q.values() if r['kind'] != 'X' and not PS.quality(r) and r['id'] not in dn]
    if len(sys.argv) > 4: cx, cy, rr = map(float, sys.argv[2:5]); T = [r for r in T if math.hypot(r['C0'][0] - cx, r['C0'][1] - cy) < rr]
    if len(sys.argv) > 5:                                                                # 9 m 以内に良い写真がない所だけ
        from scipy.spatial import cKDTree
        g = np.array([r['C0'][:2] for r in Q.values() if r['kind'] == 'X' or PS.quality(r)]); T = [r for r in T if cKDTree(g).query(r['C0'][:2])[0] > float(sys.argv[5])] if len(T) < 50 else [r for r, d in zip(T, cKDTree(g).query(np.array([r['C0'][:2] for r in T]))[0]) if d > float(sys.argv[5])]
    c0 = tuple(map(float, sys.argv[2:4])) if len(sys.argv) > 4 else PONT_NEUF; T.sort(key=lambda r: (int(math.hypot(r['C0'][0] - c0[0], r['C0'][1] - c0[1]) // 400), int(r['C0'][0] // 250), int(r['C0'][1] // 250))); print('todo', len(T), flush=True); t0 = time.time(); g = 0
    with Pool(int(sys.argv[1])) as pool, open(F2, 'a') as f:
        for j, r in enumerate(pool.imap(one, T, chunksize=4)):
            f.write(json.dumps(r) + '\n'); g += 'q' in r and PS.quality(r)
            if j % 100 == 0: f.flush(); print(j, len(T), 'good', g, round(time.time() - t0), 's', r.get('err', ''), flush=True)
    print('RETRY DONE good', g, 'of', len(T), flush=True)
