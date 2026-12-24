"""撮影の時刻と GPS の時刻のずれを直して、位置が決まらなかった写真を解き直す（撮影車 X 以外）。
写真は 2 秒おきで、位置の記録は日や列によって −1〜+3 秒ずれている（進む向きに最大 14 m）。向きも「次の写真の方向」だったりして、曲がり角では 30° も違う。
そこで、位置が決まっている写真から列ごとのずれ λ（写真の間隔を 1 とする）と、進む向きに対するカメラの向きを測り、残りの写真の出発点を作り直す。
使い方: python3 poses_lag.py stat               ずれの大きさと、直したあとに残る差
        python3 poses_lag.py test <並列> <枚数>  位置の決まっている写真を新しい出発点から解いて、答えと比べる
        python3 poses_lag.py solve <並列>        → $OUT/pose/lag.jsonl
        python3 poses_lag.py apply <並列>        列にそって滑らかにつなぎ、もう一度合わせて final.json・final_nolink.json に入れる（lag=1）"""
import sys, os, json, time, math
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
for k in ('OMP_NUM_THREADS', 'OPENBLAS_NUM_THREADS'): os.environ.setdefault(k, '1')
import numpy as np
from common import *
import panolib as PL, pose as PO, poses_run as PR
FL = OUT + '/pose/lag.jsonl'; wrap = lambda a: (np.asarray(a) + 180) % 360 - 180

def unrot(M):
    """PO.small_rot の逆: 回転行列 → (yaw, pitch, roll) 度"""
    return np.degrees([math.atan2(M[0, 1], M[1, 1]), math.asin(max(-1, min(1, M[2, 1]))), math.atan2(-M[2, 0], M[2, 2])])

def at(T, s):
    """列の道すじの上の、番号 s（小数）の位置"""
    k, xy = T[:2]; s = np.atleast_1d(np.asarray(s, float)); o = np.c_[np.interp(s, k, xy[:, 0]), np.interp(s, k, xy[:, 1])]
    if len(k) > 1:
        a, b = s < k[0], s > k[-1]; o[a] += (xy[1] - xy[0]) / (k[1] - k[0]) * np.maximum(s[a] - k[0], -3)[:, None]; o[b] += (xy[-1] - xy[-2]) / (k[-1] - k[-2]) * np.minimum(s[b] - k[-1], 3)[:, None]
    return o

def wmed(v, w): o = np.argsort(v); c = np.cumsum(w[o]); return float(v[o][min(np.searchsorted(c, c[-1] / 2), len(v) - 1)])
def cmed(d, w): m = math.degrees(math.atan2((w * np.sin(np.radians(d))).sum(), (w * np.cos(np.radians(d))).sum())); return float(wrap(m + wmed(wrap(d - m), w)))

def priors(final=None):
    """{id: dict(i, C0, hpr, lam（分からなければ None）, sl（遅い）, known（決まっている位置と向き）)}"""
    P = PL.panos(); M = P['M']; J = final or json.load(open(OUT + '/pose/final.json')); import poses_smooth as PS, poses_flip as FP; RW = {r['id']: r for r in PS.load_raw()}; S = {}
    for l in open(FP.F1):
        if l.endswith('}\n'):
            r = json.loads(l)
            if 'hpr' in r and r['id'] in P['idx'] and FP.day(M[P['idx'][r['id']]]) in FP.TURN: RW[r['id']] = r                       # 逆向きの日は、向きを直した記録
    for i, m in enumerate(M):
        if m['cam'] != 'X': S.setdefault(m['col'], []).append((float(m['rk'] or 0), i))
    O = {}; day = {}; hold = []
    for c, v in S.items():
        if not any(M[i]['id'] in J for _, i in v): continue
        v.sort(); k = np.array([a for a, _ in v]); q = np.r_[True, np.diff(k) > 0]; ii = np.array([b for _, b in v])[q]; k = k[q]; T = (k, np.c_[P['x'][ii], P['y'][ii]]); G = []; ids = [(a, i, M[i]['id']) for a, i in zip(k, ii) if M[i]['id'] in J and M[i]['id'] in RW]; L = np.arange(-4, 4.01, .05)
        for a, i, d in ids:
            f = J[d]
            if not f.get('good') or f.get('bad'): continue
            C = np.array(f['C'][:2]); R = np.array(f['R']).reshape(3, 3); sp = float(np.hypot(*(at(T, a + .5) - at(T, a - .5))[0])); yt = math.degrees(math.atan2(R[0, 1], R[1, 1])); e = np.hypot(*(at(T, a + L) - C).T) + .15 * np.abs(L); j = int(e.argmin()); G.append((a, L[j] if sp > 3 and e[j] < 3 else np.nan, e[j], sp, yt, wrap(yt - RW[d]['hpr'][0])))
        G = np.array(G).reshape(-1, 6); mv = G[~np.isnan(G[:, 1])]
        def lam(a):
            for w in (18, 60, 1e9):
                m = mv[np.abs(mv[:, 0] - a) <= w]
                if len(m) >= 4: return wmed(m[:, 1], np.exp(-np.abs(m[:, 0] - a) / w) * np.minimum(m[:, 3], 12))
            return None
        dl = []
        for g in G:                                                                              # 進む向きに対するカメラの向き
            l = lam(g[0]); t = (at(T, g[0] + (l or 0) + .6) - at(T, g[0] + (l or 0) - .6))[0]; dl.append(wrap(g[4] - math.degrees(math.atan2(*t))) if np.hypot(*t) > 4 else np.nan)
        dl = np.array(dl); hold.append((c, k, T, ids, G, mv, dl, lam))
    dy = {}
    for c, k, T, ids, G, mv, dl, lam in hold: dy.setdefault(FP.day(M[ids[0][1]]) if ids else '', []).extend(mv[:, 1].tolist())
    for c, k, T, ids, G, mv, dl, lam in hold:
        for a, i, d in ids:
            l = lam(a); s = a + (l or 0.); p = at(T, s)[0]; t = (at(T, s + .6) - at(T, s - .6))[0]; r = RW[d]; h = None
            if np.hypot(*t) > 4:
                m = ~np.isnan(dl) & (np.abs(G[:, 0] - a) <= 60) if len(G) else np.zeros(0, bool); m = m if m.sum() >= 3 else ~np.isnan(dl) if len(G) else m
                if m.sum() >= 3: h = math.degrees(math.atan2(*t)) + cmed(dl[m], np.exp(-np.abs(G[m, 0] - a) / 20) + 1e-3)
            if h is None:
                h = r['hpr'][0]; m = np.abs(G[:, 0] - a) <= 8 if len(G) else np.zeros(0, bool)
                if m.sum() >= 2: h += cmed(G[m, 5], np.exp(-np.abs(G[m, 0] - a) / 4))
            f = J[d]; O[d] = dict(i=int(i), id=d, kind=str(P['kind'][i]), xy=p, hpr=[h % 360, *r['hpr'][1:]], lam=l, day=float(np.median(dy[FP.day(M[i])])) if len(dy.get(FP.day(M[i]), [])) > 5 else 0., known=f if f.get('good') and not f.get('bad') else None, C0=r['C0'], h0=r['hpr'][0])
    return O

def one(a):
    d, i, kind, C0, hpr, rad = a
    try:
        sg = PR.prep(i)
        if sg is None: return dict(id=d, err='no image')
        dsm = PR.dsm_for(C0[0], C0[1]); zg = dsm.ground(C0[0], C0[1])
        if np.isnan(zg): return dict(id=d, err='no ground')
        C0 = np.array([C0[0], C0[1], zg + PR.HCAM[kind]]); S, W, _ = PO.sky_sdf(PO.level_labels(sg, rot_pano(*hpr))); p0, c, alt = PO.coarse(dsm, S, W, C0, rad=rad, step=1.25, yaws=np.arange(-20, 21, 4.), sigxy=3., sigyaw=12.); v, inf = PO.refine(dsm, S, W, C0, (2.5, 2.5, .25, 8., 1.5, 1.5), p0=p0)
        return dict(id=d, kind=kind, C0=C0.round(3).tolist(), hpr=[round(float(h), 4) for h in hpr], q=np.round(v, 4).tolist(), inf=inf, c=float(c), alt=float(alt))
    except Exception as e: return dict(id=d, err=repr(e)[:150])

def task(o): return (o['id'], o['i'], o['kind'], (float(o['xy'][0]), float(o['xy'][1])), o['hpr'], 5. if o['lam'] is not None else 8.)
def fits(r):
    i = r.get('inf')
    if not i or i.get('cov') is None or (i.get('nv') or 0) < 250: return False
    return i['med'] < .7 and i['fr'] > .54 and i.get('fm', 0) > .5 and i['mm'] < .3 and (r['alt'] - r['c'] > .08 or i['fr'] > .68) or i['med'] < .75 and i['fr'] > .5 and i.get('fm', 0) > .55 and i['mm'] < .22 and r['alt'] - r['c'] > .15

def off(o):
    """決まっている位置と、新しい出発点の差: 水平 m, 方位 °"""
    f = o['known']; R = np.array(f['R']).reshape(3, 3); return float(np.hypot(*(np.array(f['C'][:2]) - o['xy']))), float(abs(wrap(math.degrees(math.atan2(R[0, 1], R[1, 1])) - o['hpr'][0])))

if __name__ == '__main__':
    from multiprocessing import Pool
    O = priors(); K = [o for o in O.values() if o['known']]; U = [o for o in O.values() if not o['known']]; t0 = time.time()
    if sys.argv[1] == 'stat':
        a = np.array([off(o) for o in K]); b = np.array([(np.hypot(*(np.array(o['known']['C'][:2]) - o['C0'][:2])), abs(wrap(math.degrees(math.atan2(o['known']['R'][1], o['known']['R'][4])) - o['h0']))) for o in K]); print('決まっている', len(K), 'まだ', len(U), 'λ が分かる', sum(o['lam'] is not None for o in U)); pc = [50, 75, 90, 95]
        print('位置の差 前', np.percentile(b[:, 0], pc).round(2), '→ 後', np.percentile(a[:, 0], pc).round(2)); print('方位の差 前', np.percentile(b[:, 1], pc).round(1), '→ 後', np.percentile(a[:, 1], pc).round(1)); print('後で 4 m 以上', (a[:, 0] > 4).sum(), '20° 以上', (a[:, 1] > 20).sum())
    if sys.argv[1] == 'test':
        rng = np.random.default_rng(1); q = [o for o in K if o['kind'] == 'Max' and (o['known'].get('link') or o['known'].get('fr', 0) > .62)]; q = [q[k] for k in rng.permutation(len(q))[:int(sys.argv[3])]]; T = []
        with Pool(int(sys.argv[2])) as p:
            for r in p.imap_unordered(one, [task(o) for o in q], chunksize=2):
                if 'q' in r: C = np.array(r['C0']) + r['q'][:3]; T.append((fits(r), np.hypot(*(C - O[r['id']]['known']['C'])[:2]), bool(O[r['id']]['known'].get('link'))))
        T = np.array(T, float)
        for l in (0, 1): m = T[:, 2] == l; g = m & (T[:, 0] > 0); print('空の線で決めた写真' if not l else 'つなぎ合わせで決めた写真', int(m.sum()), '合った', int(g.sum()), '誤差 50/75/90/95%', np.percentile(T[g, 1], [50, 75, 90, 95]).round(2), '2 m 以上', int((T[g, 1] > 2).sum())); 
        print(round(time.time() - t0), 's')
    if sys.argv[1] == 'solve':
        dn = {json.loads(l)['id'] for l in open(FL) if l.endswith('}\n')} if os.path.exists(FL) else set(); L = U + [o for o in K if (lambda e: e[0] > 4 or e[1] > 20)(off(o)) and not o['known'].get('link')]; L = [o for o in L if o['id'] not in dn]; ce = PONT_NEUF; L.sort(key=lambda o: (int(math.hypot(o['xy'][0] - ce[0], o['xy'][1] - ce[1]) // 300), int(o['xy'][0] // 250), int(o['xy'][1] // 250))); print('todo', len(L), flush=True); g = 0
        with Pool(int(sys.argv[2])) as p, open(FL, 'a') as f:
            for k, r in enumerate(p.imap_unordered(one, [task(o) for o in L], chunksize=4)):
                f.write(json.dumps(r) + '\n'); g += fits(r)
                if k % 200 == 0: f.flush(); print(k, len(L), 'fit', g, round(time.time() - t0), 's', r.get('err', ''), flush=True)
        print('LAG DONE', len(L), 'fit', g, round(time.time() - t0), 's', flush=True)
    if sys.argv[1] == 'apply':
        import poses_smooth as PS
        Z = {}; P = PL.panos()
        for l in open(FL):
            if l.endswith('}\n'): r = json.loads(l); Z[r['id']] = r
        R = []; nk = nz = nb = 0; Q0 = PS.quality; oo = sorted(O.values(), key=lambda o: (int(o['xy'][0] // 250), int(o['xy'][1] // 250))); GZ = dict(zip((o['id'] for o in oo), np.asarray(ground_at(np.array([o['xy'][0] for o in oo]), np.array([o['xy'][1] for o in oo])), float)))
        for d, o in O.items():
            z = Z.get(d); f = o['known']; e = off(o) if f else None
            if z is None or 'q' not in z:                                                        # 解いていない写真は、決まっている位置を新しい出発点からの差に書きかえる
                zg = GZ[d]; C0 = np.array([*o['xy'], (float(zg) if not np.isnan(zg) else o['C0'][2] - PR.HCAM[o['kind']]) + PR.HCAM[o['kind']]]); r = dict(id=d, kind=o['kind'], C0=C0.tolist(), hpr=o['hpr'], q=[0.] * 6, inf=dict(med=9., fr=0., cov=None), ok=0)
            else: r = dict(z, ok=int(fits(z)))
            if f and (not r['ok'] or f.get('link') or f.get('fr', 0) >= r['inf']['fr'] - .03 and e[0] < 4 and e[1] < 20):
                if e[0] > 4 and not f.get('link') and f.get('fr', 0) < .56 or e[1] > 30: nb += 1; r['ok'] = 0      # 道すじと合わず、空の線もあまり合っていない
                else: C0 = np.array(r['C0']); M_ = np.array(f['R']).reshape(3, 3) @ rot_pano(*r['hpr']).T; r.update(q=[*(np.array(f['C']) - C0), *unrot(M_)], inf=dict(med=f.get('med', .4), fr=f.get('fr', .6), cov=[float(max(a, b)) for a, b in zip(f['us'], (.1, .1, .04, .3, .2, .2))], nv=999, fm=1, mm=.1), ok=2); nk += 1
            nz += r['ok'] == 1; R.append(r)
        print('もとのまま', nk, '新しく合った', nz, '取り消し', nb, 'まだ', sum(r['ok'] == 0 for r in R), flush=True); PS.quality = lambda r: r['ok'] > 0; PS.PRG = PS.PRI = None; PS.PRI = {}; PS.PRG = (2.5, 2.5, .22, 6, 4, 4); PS.smooth_all(R, 'q'); D = {r['id']: r for r in R}; todo = [r for r in R if not r['ok']]; f2 = OUT + '/pose/lag2.jsonl'; n = 0; S2 = {}
        if os.path.exists(f2):                                                                   # 前に解いた結果（出発の値がほぼ同じもの）は使い回す
            for l in open(f2):
                if l.endswith('}\n'):
                    z = json.loads(l)
                    if 'u' in z: S2[z['id']] = z
        same = lambda r: r['id'] in S2 and (np.abs(np.array(S2[r['id']]['u']) - r['u']) < (.06, .06, .02, .2, .1, .1)).all()
        print('列でつないだ', round(time.time() - t0), 's 使い回す', sum(map(same, todo)), flush=True)
        def gen(p):
            for r in todo:
                if same(r): yield S2[r['id']]
            yield from p.imap_unordered(PS.two, [r for r in todo if not same(r)], chunksize=4)
        with Pool(int(sys.argv[2])) as p, open(f2, 'a') as fw:                                   # 残りは、前後の写真から決めた位置を出発点に、もう一度
            for k, z in enumerate(gen(p)):
                if S2.get(z['id']) is not z: fw.write(json.dumps(z) + '\n')
                if 'err' in z: continue
                r = D[z['id']]; t = dict(r, q=z['q2'], inf=z['inf']); e = np.hypot(*(np.array(z['q2']) - r['u'])[:2])
                if Q0(t) and e < min(2.4, .5 + 2 * max(r['us'][:2])) and (max(r['us'][:2]) < 1. or z['inf']['fr'] > .62): r.update(q=z['q2'], inf=z['inf'], ok=1); n += 1
                if k % 400 == 0: print(k, len(todo), 'fit', n, round(time.time() - t0), 's', flush=True)
        PS.smooth_all(R, 'q'); E = {}
        for r in R:
            if r['ok'] == 2: continue
            q, u = np.array(r['q'], float), np.array(r['u']); g = r['ok'] == 1; e = q if g else u; i = r['inf']
            E[r['id']] = dict(kind=r['kind'], C=(np.array(r['C0']) + e[:3]).round(4).tolist(), R=(PO.small_rot(*e[3:]) @ rot_pano(*r['hpr'])).round(7).ravel().tolist(), good=bool(g), med=round(i['med'], 3), fr=round(i['fr'], 3), us=np.round(r['us'], 3).tolist(), e=np.round(e, 3).tolist(), dif=np.round(q - u, 3).tolist(), lag=1)
        again = set(json.load(open(OUT + '/pose/again.json'))) if os.path.exists(OUT + '/pose/again.json') else set()
        for f in (OUT + '/pose/final.json', OUT + '/pose/final_nolink.json'):
            K = json.load(open(f)); again |= {i for i, v in E.items() if i in K and np.hypot(*(np.array(K[i]['C'][:2]) - v['C'][:2])) > 1.5}; K.update(E); json.dump(K, open(f + '~', 'w')); os.replace(f + '~', f)
        json.dump(sorted(again), open(OUT + '/pose/again.json', 'w')); us = np.array([max(v['us'][:2]) for v in E.values() if not v['good']]); print('新しく決まった', sum(v['good'] for v in E.values()), 'まだ', len(us), 'その誤差の見こみ 25/50/75%', np.percentile(us, [25, 50, 75]).round(2), '見くらべをやり直す', len(again), round(time.time() - t0), 's')
