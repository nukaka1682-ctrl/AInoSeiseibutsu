"""写真の姿勢補正の 2 回目: 撮影の列ごとに補正量を滑らかにつなぎ、外れたものは前後から直して、もう一度合わせる。
使い方: python3 poses_smooth.py <並列数>      入力 $OUT/pose/raw.jsonl → 出力 $OUT/pose/final.json {id: [Cx,Cy,Cz, heading,pitch,roll の回転行列 9, 質, 種類]}"""
import sys, os, json, time, numpy as np
from multiprocessing import Pool
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import *
import panolib as PL, pose as PO, poses_run as PR

# 1 m 進むごとの補正量の変わりやすさ（dx, dy, dz, yaw, pitch, roll）と全体の事前の幅
RW = dict(X=(.035, .035, .006, .03, .02, .02)); PRI = dict(X=(1.5, 1.5, .08, 1.0, .5, .5))
RWG = (.30, .30, .05, 1.2, .8, .8); PRG = (4, 4, .22, 8, 6, 6)

def smooth(s, q, sd, ok, rw, pri, it=6):
    """1 成分: s = 距離, q = 測定, sd = 誤差。外れ値に強い重みで、三重対角の方程式を解く"""
    from scipy.linalg import solveh_banded
    n = len(s)
    if n == 1: w = np.where(ok, 1 / sd ** 2, 0.0) + 1 / pri ** 2; return np.where(ok, q / sd ** 2, 0) / w, np.sqrt(1 / w), np.ones(1)       # 1 枚だけの列
    w = np.where(ok, 1 / sd ** 2, 0.0); ds = np.maximum(np.diff(s), .3); k = 1 / (rw ** 2 * ds); u = np.zeros(n); r = np.ones(n); mu = 0.0
    for _ in range(it):
        A = np.zeros((2, n)); A[1] = w * r + 1e-6 / pri ** 2; A[1, :-1] += k; A[1, 1:] += k; A[0, 1:] = -k
        A[1] += 1 / pri ** 2 / n
        u = solveh_banded(A, w * r * q); e = (q - u) / np.maximum(sd * 2.0, 1e-3); r = 1 / (1 + e ** 2) ** 2
    # 事後の幅（対角のおおよそ: 自分の重み + 両隣からの伝播）
    inv = np.zeros(n)
    D = A[1].copy(); f = np.zeros(n); b = np.zeros(n)
    L = np.zeros(n); L[0] = D[0]
    for i in range(1, n): L[i] = D[i] - k[i - 1] ** 2 / L[i - 1]
    U = np.zeros(n); U[-1] = D[-1]
    for i in range(n - 2, -1, -1): U[i] = D[i] - k[i] ** 2 / U[i + 1]
    inv = 1 / np.maximum(L + U - D, 1e-9)
    return u, np.sqrt(inv), r

def quality(r):
    """角度のずれが小さいか、m で測ったずれが小さい（せまい通り）。探し直した写真（rt）は、2 番目の候補とはっきり差があること"""
    i = r['inf']
    if i['cov'] is None or (i.get('nv') or 0) <= 150: return False
    if r.get('rt') and r['al'] - r['sc'] < .1: return False
    return i['med'] < .75 and i['fr'] > .5 or i.get('fm', 0) > .55 and i['mm'] < .22

def load_raw():
    """1 回目の結果に、探し直した結果（poses_retry.py）を重ねる"""
    R = {}; f2 = PR.PD + '/retry.jsonl'
    for l in open(PR.F1):
        if l.endswith('}\n'):
            r = json.loads(l)
            if 'err' not in r: R[r['id']] = r
    if os.path.exists(f2):
        for l in open(f2):
            if l.endswith('}\n'):
                r = json.loads(l)
                if 'q' in r and r['id'] in R and (quality(r) or not quality(R[r['id']])): R[r['id']] = r
    return list(R.values())

def smooth_all(R, key):
    P = PL.panos(); M = P['M']; seq = {}
    for r in R: seq.setdefault(M[P['idx'][r['id']]]['col'], []).append(r)
    for c, v in seq.items():
        v.sort(key=lambda r: M[P['idx'][r['id']]]['rk'] or 0); xy = np.array([r['C0'][:2] for r in v]); s = np.r_[0, np.cumsum(np.hypot(*np.diff(xy, axis=0).T))] if len(v) > 1 else np.zeros(1)
        kd = v[0]['kind']; rw = RW.get(kd, RWG); pri = PRI.get(kd, PRG); q = np.array([r[key] for r in v]); ok = np.array([quality(r) for r in v])
        sd = np.array([np.maximum(r['inf']['cov'], (.08, .08, .03, .15, .12, .12)) if r['inf']['cov'] else np.ones(6) * 9 for r in v]) * np.array([1 + 2 * r['inf']['med'] for r in v])[:, None]
        sd = np.minimum(sd, 50)
        for j in range(6):
            if ok.any(): u, p, w = smooth(s, q[:, j], sd[:, j], ok, rw[j], pri[j])
            else: u, p, w = np.zeros(len(v)), np.ones(len(v)) * pri[j], np.zeros(len(v))
            for i, r in enumerate(v): r.setdefault('u', [0] * 6)[j] = float(u[i]); r.setdefault('us', [0] * 6)[j] = float(min(p[i], pri[j]))
    return R

def two(r):
    try:
        P = PL.panos(); m = P['M'][P['idx'][r['id']]]; sg = PR.prep(P['idx'][r['id']]); C0 = np.array(r['C0']); dsm = PR.dsm_for(C0[0], C0[1]); R0 = rot_pano(*r['hpr'])
        S, W, _ = PO.sky_sdf(PO.level_labels(sg, R0)); fl = (.05, .05, .02, .1, .08, .08) if r['kind'] == 'X' else (.4, .4, .06, 1.2, .8, .8)
        sig = np.minimum(np.maximum(np.array(r['us']) * 1.5, fl), PRG); u = np.array(r['u'])
        q, inf = PO.refine(dsm, S, W, C0, sig, scales=(1.2, .8, .5, .4, .4), p0=u)
        return dict(id=r['id'], q2=np.round(q, 5).tolist(), inf=inf, u=np.round(u, 4).tolist(), us=np.round(r['us'], 4).tolist())
    except Exception as e: return dict(id=r['id'], err=repr(e)[:200])

if __name__ == '__main__':
    # 引数: 並列数 [中心 E, N, 半径]。範囲を付けると、その中だけを計算して final.json に足す
    P = PL.panos(); R = load_raw(); F = {}; fo = PR.PD + '/final.json'
    if len(sys.argv) > 4:
        cx, cy, rr = map(float, sys.argv[2:5]); R = [r for r in R if np.hypot(P['x'][P['idx'][r['id']]] - cx, P['y'][P['idx'][r['id']]] - cy) < rr]
        if os.path.exists(fo): F = json.load(open(fo))
    print('n', len(R), 'good', sum(map(quality, R)), flush=True); smooth_all(R, 'q'); D = {r['id']: r for r in R}
    # 自分の値と列の滑らかな値がよく合っている写真は、2 回目を省く
    fl = np.array((.10, .10, .04, .15, .10, .10)); todo = [r for r in R if not (quality(r) and (np.abs(np.array(r['q']) - np.array(r['u'])) < (fl if r['kind'] == 'X' else fl * 2.5)).all())]; print('2nd', len(todo), flush=True)
    for r in R: r['q1'] = r['q']; r['inf1'] = r['inf']
    # 2 回目の結果は 1 枚ごとに書きためる（止まっても続きから。出発の値がほぼ同じなら、前の結果を使う）
    f2 = PR.PD + '/second.jsonl'; S2 = {}; t0 = time.time()
    if os.path.exists(f2):
        for l in open(f2):
            if l.endswith('}\n'): z = json.loads(l); S2[z['id']] = z
    same = lambda r: r['id'] in S2 and (np.abs(np.array(S2[r['id']]['u']) - r['u']) < (.03, .03, .01, .08, .05, .05)).all() and (np.abs(np.log((np.array(S2[r['id']]['us']) + .02) / (np.array(r['us']) + .02))) < .3).all()
    def put(z):
        r = D[z['id']]; r['q'] = z['q2']; r['inf'] = z['inf']
        if r.pop('rt', 0): r['rt2'] = 1
    old = [r for r in todo if same(r)]; todo = [r for r in todo if not same(r)]; print('kept', len(old), 'to do', len(todo), flush=True)
    for r in old: put(S2[r['id']])
    with Pool(int(sys.argv[1])) as pool, open(f2, 'a') as fw:
        for k, z in enumerate(pool.imap_unordered(two, todo, chunksize=8)):
            if 'err' in z: print(z); continue
            put(z); fw.write(json.dumps(z) + '\n')
            if k % 200 == 0: fw.flush(); print(k, len(todo), round(time.time() - t0), 's', flush=True)
    print('good after 2nd', sum(map(quality, R)), flush=True); smooth_all(R, 'q')
    for r in R:
        g = quality(r); u = np.array(r['u']); q = np.array(r['q'])
        if (r.get('rt') or r.get('rt2')) and not (max(r['us'][:2]) < .8 and np.hypot(*(q - u)[:2]) < 1.2): g = False              # 探し直した写真は、前後の写真とも合うこと
        # 列の滑らかな値と自分の値の間（X は滑らかな値を主に、ほかは自分の値を主に）
        e = (u if r['kind'] == 'X' else q) if g else u
        C = np.array(r['C0']) + e[:3]; Rm = PO.small_rot(*e[3:]) @ rot_pano(*r['hpr']); i = r['inf']
        F[r['id']] = dict(C=C.round(4).tolist(), R=Rm.round(7).ravel().tolist(), good=bool(g), med=round(i['med'], 3), fr=round(i['fr'], 3), us=np.round(r['us'], 3).tolist(), e=np.round(e, 3).tolist(), dif=np.round(q - u, 3).tolist(), kind=r['kind'])
    json.dump(F, open(fo + '.tmp', 'w')); os.replace(fo + '.tmp', fo); print('saved', len(F))
    if len(sys.argv) > 4: open(PR.PD + '/radius.txt', 'w').write(sys.argv[4])                      # ここまでの姿勢が決まった、という印（run_cells.py が見る）
