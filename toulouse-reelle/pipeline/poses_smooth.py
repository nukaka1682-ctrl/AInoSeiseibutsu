"""写真の姿勢補正の 2 回目: 撮影の列ごとに補正量を滑らかにつなぎ、外れたものは前後から直して、もう一度合わせる。
使い方: python3 poses_smooth.py <並列数>      入力 $OUT/pose/raw.jsonl → 出力 $OUT/pose/final.json {id: [Cx,Cy,Cz, heading,pitch,roll の回転行列 9, 質, 種類]}"""
import sys, os, json, numpy as np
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
    i = r['inf']; return i['med'] < .75 and i['fr'] > .5 and (i.get('nv') or 0) > 150 and i['cov'] is not None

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
        return dict(id=r['id'], q2=q.tolist(), inf=inf)
    except Exception as e: return dict(id=r['id'], err=repr(e)[:200])

if __name__ == '__main__':
    # 引数: 並列数 [中心 E, N, 半径]。範囲を付けると、その中だけを計算して final.json に足す
    P = PL.panos(); R = [json.loads(l) for l in open(PR.F1) if l.endswith('}\n')]; R = list({r['id']: r for r in R if 'err' not in r}.values()); F = {}; fo = PR.PD + '/final.json'
    if len(sys.argv) > 4:
        cx, cy, rr = map(float, sys.argv[2:5]); R = [r for r in R if np.hypot(P['x'][P['idx'][r['id']]] - cx, P['y'][P['idx'][r['id']]] - cy) < rr]
        if os.path.exists(fo): F = json.load(open(fo))
    print('n', len(R), 'good', sum(map(quality, R)), flush=True); smooth_all(R, 'q'); D = {r['id']: r for r in R}
    # 自分の値と列の滑らかな値がよく合っている写真は、2 回目を省く
    fl = np.array((.10, .10, .04, .15, .10, .10)); todo = [r for r in R if not (quality(r) and (np.abs(np.array(r['q']) - np.array(r['u'])) < (fl if r['kind'] == 'X' else fl * 2.5)).all())]; print('2nd', len(todo), flush=True)
    for r in R: r['q1'] = r['q']; r['inf1'] = r['inf']
    with Pool(int(sys.argv[1])) as pool:
        for z in pool.imap_unordered(two, todo, chunksize=8):
            r = D[z['id']]
            if 'err' in z: print(z); continue
            r['q'] = z['q2']; r['inf'] = z['inf']
    print('good after 2nd', sum(map(quality, R)), flush=True); smooth_all(R, 'q')
    for r in R:
        g = quality(r); u = np.array(r['u']); q = np.array(r['q'])
        # 列の滑らかな値と自分の値の間（X は滑らかな値を主に、ほかは自分の値を主に）
        e = (u if r['kind'] == 'X' else q) if g else u
        C = np.array(r['C0']) + e[:3]; Rm = PO.small_rot(*e[3:]) @ rot_pano(*r['hpr']); i = r['inf']
        F[r['id']] = dict(C=C.round(4).tolist(), R=Rm.round(7).ravel().tolist(), good=bool(g), med=round(i['med'], 3), fr=round(i['fr'], 3), us=np.round(r['us'], 3).tolist(), e=np.round(e, 3).tolist(), dif=np.round(q - u, 3).tolist(), kind=r['kind'])
    json.dump(F, open(OUT + '/pose/final.json', 'w')); print('saved', len(F))
