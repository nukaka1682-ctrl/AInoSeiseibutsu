"""向きが 180° 逆に記録されている日の写真を、向きを直して位置と向きを決める。
どの日が逆かは、位置が決まらなかった写真を逆向きから空の線に合わせてみて分かった（TURN の 3 日だけ、決まった写真が 2% しかなく、逆にすると 3 割がすぐ合う。ほかの日は 0）。
使い方: python3 poses_flip.py <並列>      逆向きで空の線に合わせる → $OUT/pose/flip.jsonl
        python3 poses_flip.py apply <並列>  撮影の列にそって滑らかにつなぎ、もう一度合わせて final.json・final_nolink.json に入れる（flip=1）。
                                            このあと poses_link.py match2 と apply で、となりの写真との見くらべをやり直す"""
import sys, os, json, time, math
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
for k in ('OMP_NUM_THREADS', 'OPENBLAS_NUM_THREADS'): os.environ.setdefault(k, '1')
import numpy as np
from common import *
import panolib as PL, pose as PO, poses_run as PR
F1 = OUT + '/pose/flip.jsonl'; TURN = ('toulouse_met|2024-09-10', 'toulouse_met|2024-09-11', 'toulouse_met|2025-06-26')

def day(m): return m.get('who', '')[:12].replace(' ', '') + '|' + str(m['t'])[:10]

def one(r):
    try:
        P = PL.panos(); i = P['idx'][r['id']]; sg = PR.prep(i)
        if sg is None: return dict(id=r['id'], err='no image')
        C0 = np.array(r['C0']); dsm = PR.dsm_for(C0[0], C0[1]); h, p, q = r['hpr']; hpr = ((h + 180) % 360, p, q); S, W, _ = PO.sky_sdf(PO.level_labels(sg, rot_pano(*hpr)))
        p0, c, alt = PO.coarse(dsm, S, W, C0, rad=9., step=1.5, yaws=np.arange(-28, 29, 4.), sigxy=6., sigyaw=30.); v, inf = PO.refine(dsm, S, W, C0, (4, 4, .3, 12., 1.5, 1.5), p0=p0)
        return dict(id=r['id'], kind=r['kind'], C0=r['C0'], hpr=list(hpr), q=np.round(v, 4).tolist(), inf=inf, c=float(c), alt=float(alt))
    except Exception as e: return dict(id=r['id'], err=repr(e)[:150])

def good(r):
    """はっきり合っている"""
    i = r.get('inf')
    return bool(i) and i.get('cov') is not None and (i.get('nv') or 0) > 300 and i['med'] < .6 and i['fr'] > .56 and i.get('fm', 0) > .55 and i['mm'] < .25 and math.hypot(*r['q'][:2]) < 9 and abs(r['q'][3]) < 32

if __name__ == '__main__':
    from multiprocessing import Pool
    import poses_smooth as PS
    J = json.load(open(OUT + '/pose/final.json')); P = PL.panos(); M = P['M']; t0 = time.time(); Z = {}
    if os.path.exists(F1):
        for l in open(F1):
            if l.endswith('}\n'):
                r = json.loads(l)
                if r['id'] in P['idx'] and day(M[P['idx'][r['id']]]) in TURN: Z[r['id']] = r
    if sys.argv[1] == 'apply':
        R = [r for r in Z.values() if 'q' in r]; Q0 = PS.quality; ok = lambda r: good(r) or Q0(r) and (r['inf'].get('nv') or 0) > 300 and r['alt'] - r['c'] > .15; PS.quality = lambda r: ok(r) if 'c' in r else Q0(r); print('photos', len(R), 'fit', sum(map(PS.quality, R)), flush=True)
        PS.smooth_all(R, 'q'); D = {r['id']: r for r in R}; todo = [r for r in R if not (PS.quality(r) and (np.abs(np.array(r['q']) - np.array(r['u'])) < np.array((.10, .10, .04, .15, .10, .10)) * 2.5).all())]
        with Pool(int(sys.argv[2])) as p:                                                        # 前後の写真から決めた位置を出発点に、もう一度
            for z in p.imap_unordered(PS.two, todo, chunksize=4):
                if 'err' in z: print(z); continue
                r = D[z['id']]; r.update(q=z['q2'], inf=z['inf']); r.pop('c', None)
        PS.smooth_all(R, 'q'); E = {}
        for r in R:
            q, u = np.array(r['q']), np.array(r['u']); g = PS.quality(r) and (max(r['us'][:2]) < 1.2 and np.hypot(*(q - u)[:2]) < 2.2 or r['inf']['fr'] > .7); e = q if g else u; i = r['inf']
            E[r['id']] = dict(kind=r['kind'], C=(np.array(r['C0']) + e[:3]).round(4).tolist(), R=(PO.small_rot(*e[3:]) @ rot_pano(*r['hpr'])).round(7).ravel().tolist(), good=bool(g), med=round(i['med'], 3), fr=round(i['fr'], 3), us=np.round(r['us'], 3).tolist(), e=np.round(e, 3).tolist(), dif=np.round(q - u, 3).tolist(), flip=1)
        for f in (OUT + '/pose/final.json', OUT + '/pose/final_nolink.json'): K = json.load(open(f)); K.update(E); json.dump(K, open(f + '~', 'w')); os.replace(f + '~', f)
        json.dump(sorted(E), open(OUT + '/pose/again.json', 'w')); print('good', sum(v['good'] for v in E.values()), 'of', len(E), round(time.time() - t0), 's'); sys.exit()      # もとの位置が変わったので、見くらべをやり直す写真
    R = {r['id']: r for r in PS.load_raw()}; L = [i for i in J if i in P['idx'] and i in R and i not in Z and day(M[P['idx'][i]]) in TURN]; print('todo', len(L), 'done', len(Z), flush=True); g = 0
    with Pool(int(sys.argv[1])) as p, open(F1, 'a') as f:
        for k, r in enumerate(p.imap_unordered(one, [R[i] for i in L], chunksize=4)):
            f.write(json.dumps(r) + '\n'); g += good(r)
            if k % 200 == 0: f.flush(); print(k, len(L), 'fit', g, round(time.time() - t0), 's', r.get('err', ''), flush=True)
    print('FLIP DONE', len(L), 'fit', g, round(time.time() - t0), 's', flush=True)
