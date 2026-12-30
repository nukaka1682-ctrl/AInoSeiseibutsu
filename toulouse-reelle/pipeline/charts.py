"""建物の壁から「見える壁」だけを取り出し、通りに面した面ごと（チャート）にまとめる。
チャート = 建物の外周（または中庭の輪）の、大きく曲がらない一続きの区間。s = 輪に沿った長さ（外から見て右向き）, z = 高さ。"""
import sys, os, numpy as np, pickle, math
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import *
import shapely, shapely.affinity, shapely.geometry as sg
from shapely.strtree import STRtree
import mapbox_earcut as ec

BD = OUT + '/bld'

def doubled(R, W):
    """岸や坂の胸壁（civil.py）と同じ所に、もう一度立っている塀を外す"""
    W = [w for w in W if w['ph'] is not None and np.nan_to_num(np.asarray(w['ph'], float)).max() > .2]
    if not W: return R
    G = [shapely.LineString(np.asarray(w['P'])[:, :2] + (E0, N0)).buffer(.95) for w in W]; T = shapely.STRtree(G)
    def hit(r):
        if r['key'][2] != 'f': return False
        g = shapely.wkb.loads(r['poly']); return any(g.intersection(G[int(i)]).area > .5 * g.area for i in T.query(g, 'intersects'))
    return [r for r in R if not hit(r)]

def load_cells(X, Y, m=1, fen=True):
    import boites as BO; R = []; W = []
    for i in range(-m, m + 1):
        for j in range(-m, m + 1):
            p = f'{BD}/{X + 250 * i}_{Y + 250 * j}.pkl'
            if os.path.exists(p):
                for k, r in enumerate(pickle.load(open(p, 'rb'))):
                    r['key'] = (X + 250 * i, Y + 250 * j, k); r['own'] = (i == 0 and j == 0); R.append(r)
            p = f"{OUT}/{os.environ.get('CIV', 'civ')}/{X + 250 * i}_{Y + 250 * j}.pkl"                      # 護岸・橋の壁（civil.py）
            if os.path.exists(p):
                J = pickle.load(open(p, 'rb')); W += J['walls']
                for k, r in enumerate(J['rec']): r['key'] = (X + 250 * i, Y + 250 * j, 'c', k); r['own'] = (i == 0 and j == 0); R.append(r)
            for k, r in enumerate(BO.records(X + 250 * i, Y + 250 * j)): r['key'] = (X + 250 * i, Y + 250 * j, 'c', 900 + k); r['own'] = (i == 0 and j == 0); R.append(r)     # 手で組み立てた箱（boites.py）
            p = f'{OUT}/fen/{X + 250 * i}_{Y + 250 * j}.pkl'                      # 敷地の塀・柵（fences.py）
            if fen and os.path.exists(p):
                for k, r in enumerate(pickle.load(open(p, 'rb'))['rec']): r['key'] = (X + 250 * i, Y + 250 * j, 'f', k); r['own'] = (i == 0 and j == 0); R.append(r)
    import toits as TT, ruin as RU, decks as DK, ghosts as GH, newer as NW, scaff as SF, notches as NT, fenveto as FV, festival as FS, civrail as CR, canopy as CN, rails as RL, fengone as FG; import saintpierre as SP; R = [SP.push(r) for r in R if not SP.gone(r)]; R = doubled(R, W) if fen else R; R = [TT.swap(q) for r in R for q in CR.swap(r)]; return [CN.swap(q) for r in R if not FV.hit(r) and not FG.hit(r) and not FS.hit(r) and not RU.hit(r) and not DK.hit(r) and not GH.hit(r) and not SF.hit(r) and not NW.fix(r) for p in NT.swap(r) for q in RL.swap(p)]

HOLY = {'Eglise', 'Chapelle', 'Tour, donjon', 'Château', 'Monument', 'Fort, blockhaus, casemate', 'Arc de triomphe'}
def holy(b):
    """教会・塔など。正面の絵を、ほかの壁や自分の裏の壁に使い回すと変なので、写真のない壁は無地のれんがにする"""
    a = b['rec'].get('attr') or {}; return a.get('nat') in HOLY or a.get('use') == 'Religieux'

def rail(b):
    """向こうが透ける柵か（写真を貼らず、棒で描く）"""
    a = (b.get('rec') or {}).get('attr') or {}; return a.get('src') == 'fen' and a.get('kind') == 2

def was(b):
    """もとは柵だが、向こうが透けないので写真を貼る物（rails.py）"""
    a = (b.get('rec') or {}).get('attr') or {}; return a.get('was') == 2

def normal(r):
    """面の法線と面積（小さい多角形なので、numpy より、ふつうの足し算のほうが 10 倍速い）"""
    l = r.tolist() if hasattr(r, 'tolist') else r; x0, y0, z0 = l[0]; u = v = w = 0.0; ax = ay = az = 0.0
    for x, y, z in l[1:]:
        x -= x0; y -= y0; z -= z0; u += ay * z - az * y; v += az * x - ax * z; w += ax * y - ay * x; ax, ay, az = x, y, z
    a = math.sqrt(u * u + v * v + w * w); k = 1 / max(a, 1e-9); return np.array((u * k, v * k, w * k)), a / 2

def tri(rings):
    P = np.concatenate(rings) if len(rings) > 1 else rings[0]; n, _ = normal(rings[0]); ax = [i for i in range(3) if i != int(np.argmax(np.abs(n)))]
    if len(rings) == 1 and len(P) == 3: T = P[None].copy()
    else: e = np.cumsum([len(r) for r in rings]).astype(np.uint32); t = ec.triangulate_float64(P[:, ax].copy(), e).reshape(-1, 3); T = P[t]
    if len(T):                                   # 向きを面の法線に合わせる
        U, V = T[:, 1] - T[:, 0], T[:, 2] - T[:, 0]; m = (U[:, 1] * V[:, 2] - U[:, 2] * V[:, 1]) * n[0] + (U[:, 2] * V[:, 0] - U[:, 0] * V[:, 2]) * n[1] + (U[:, 0] * V[:, 1] - U[:, 1] * V[:, 0]) * n[2]; T[m < 0] = T[m < 0][:, ::-1]
    return T

def new_box(r):
    """点群にない建物（2022 年より後）: 高さの属性で押し出す"""
    p = shapely.from_wkb(r['poly']); h = r.get('h') or 0
    if h < 2.0 or r['attr'].get('st') == 'En projet': return None
    z0 = r['zmin'] - 1.0; z1 = r['zg'] + h; O = np.array([E0, N0]); M = []
    rg = [np.array(q.coords)[:-1] - O for g in getattr(p, 'geoms', [p]) for q in [g.exterior] + list(g.interiors)]
    M.append([np.c_[q, np.full(len(q), z1)] for q in rg])
    for q in rg:
        for a, b in zip(q, np.roll(q, -1, 0)): M.append([np.array([[*a, z0], [*b, z0], [*b, z1], [*a, z1]])])
    return [M]

def build(X, Y):
    """戻り値: B = 建物の表（面・三角形）, W = 見える壁, C = チャート"""
    R = load_cells(X, Y); B = []; walls = []
    for r in R:
        ms = r['meshes'] if r['meshes'] else (new_box(r) if r.get('new') else None)
        if not ms: continue
        p = shapely.from_wkb(r['poly']); p = shapely.affinity.translate(p, -E0, -N0); bi = len(B)
        roofs = []; T = []
        for mi, m in enumerate(ms):
            x = mi if mi >= r.get('xm', 1 << 30) else 0                      # 塔の張り出しなど、あとから足した立体（toits.py）
            for q in m:
                q = [np.asarray(k, float) for k in q]; n, a = normal(q[0])
                if a < 1e-4 or n[2] < -.1: continue
                if n[2] > .1: roofs.append((q, n, a))
                else: walls.append(dict(b=bi, q=q, n=n[:2] / max(np.hypot(*n[:2]), 1e-9), ar=a, own=r['own'], x=x))
                T.append(tri(q))
        B.append(dict(rec=r, poly=p, roofs=roofs, own=r['own'], T=np.concatenate(T) if T else np.zeros((0, 3, 3))))
    # 壁を (s, z) の多角形にする
    import porches as PO
    for w in walls:
        n = w['n']; d = np.array([-n[1], n[0]]); w['d'] = d; q = w['q'][0]; w['c'] = float(q[:, :2].mean(0) @ n)
        w['sz'] = sg.Polygon(np.c_[q[:, :2] @ d, q[:, 2]], [np.c_[h[:, :2] @ d, h[:, 2]] for h in w['q'][1:]]).buffer(0)
        a = q[:, :2]; w['bb'] = (a[:, 0].min(), a[:, 1].min(), a[:, 0].max(), a[:, 1].max())
        if w['own'] and B[w['b']]['rec'].get('attr', {}).get('src') not in ('civ', 'fen'):                    # 下を通り抜ける道の口
            for h in PO.hole(q, d): w['sz'] = w['sz'].difference(h)
    tr = STRtree([sg.box(*w['bb']).buffer(.45) for w in walls])
    # 隣と接して隠れる部分を引く
    for i, w in enumerate(walls):
        w['vis'] = w['sz']
        if not w['own']: continue
        for j in tr.query(sg.box(*w['bb'])):
            v = walls[j]
            if v['b'] == w['b'] or w['n'] @ v['n'] > -.94: continue
            gap = -v['c'] * (-(w['n'] @ v['n'])) - w['c'] if False else float((v['q'][0][:, :2].mean(0) - w['q'][0][:, :2].mean(0)) @ w['n'])
            if gap < -.30 or gap > .45: continue
            q = v['q'][0]; vs = sg.Polygon(np.c_[q[:, :2] @ w['d'], q[:, 2]]).buffer(0)
            if vs.is_empty: continue
            # 0.03 m 広げて引き、細いすき間を残さない
            w['vis'] = w['vis'].difference(vs.buffer(.04, join_style='mitre'))
            if w['vis'].is_empty: break
        if not w['vis'].is_empty: w['vis'] = w['vis'].buffer(-.03, join_style='mitre').buffer(.03, join_style='mitre')
    # 外周の輪に沿った座標を付け、曲がり角で区切ってチャートにする
    C = []
    byb = {}
    for i, w in enumerate(walls):
        if w['own'] and not w['vis'].is_empty and w['vis'].area > .02: byb.setdefault(w['b'], []).append(i)
    for bi, ii in byb.items():
        p = B[bi]['poly']; zg = B[bi]['rec']['zg']
        rings = [np.array(r.coords)[:-1] for g in getattr(p, 'geoms', [p]) for r in [g.exterior] + list(g.interiors)]
        L = [sg.LinearRing(r) for r in rings]
        for i in ii:
            w = walls[i]; q = w['q'][0][:, :2]; m = q.mean(0); a, b = q[np.argmin(q @ w['d'])], q[np.argmax(q @ w['d'])]; w['ring'] = -1
            for k, l in enumerate(L):
                if l.distance(sg.Point(m)) < .06 and l.distance(sg.Point(a)) < .06 and l.distance(sg.Point(b)) < .06: w['ring'] = k; w['s0'] = l.project(sg.Point(a * .999 + b * .001)); w['a'] = a; w['len'] = float((b - a) @ w['d']); break
        for k, r in enumerate(rings):
            ws = sorted([i for i in ii if walls[i]['ring'] == k], key=lambda i: walls[i]['s0'])
            if not ws: continue
            per = L[k].length; run = []; runs = []
            for i in ws:
                w = walls[i]; base = w['vis'].intersection(sg.box(-1e6, w['q'][0][:, 2].min(), 1e6, zg + 2.5)).area > .4
                w['base'] = base
                if run:
                    v = walls[run[-1]]; turn = abs(math.degrees(math.atan2(v['n'][0] * w['n'][1] - v['n'][1] * w['n'][0], v['n'] @ w['n'])))
                    gap = w['s0'] - (v['s0'] + v['len'])
                    if turn > 28 or gap > .6 or v['base'] != base: runs.append(run); run = []
                run.append(i)
            if run: runs.append(run)
            # 輪の始点をまたぐ場合
            if len(runs) > 1:
                v, w = walls[runs[-1][-1]], walls[runs[0][0]]; turn = abs(math.degrees(math.atan2(v['n'][0] * w['n'][1] - v['n'][1] * w['n'][0], v['n'] @ w['n'])))
                if turn <= 28 and w['s0'] + per - (v['s0'] + v['len']) < .6 and v['base'] == w['base']: runs[0] = runs.pop() + runs[0]
            for run in runs:
                # 区間ごとの折れ線（同じ辺に複数の壁の面があるので s の範囲でまとめる）
                seg = []; s = 0.0; prev = None; ch = []
                def flush():
                    if ch: C.append(dict(b=bi, ring=k, walls=[c for c in ch], seg=[x for x in seg], len=s, base=walls[ch[0]]['base']))
                for i in run:
                    w = walls[i]; s0 = w['s0'] + (per if prev is not None and w['s0'] < prev - 1e-3 - per / 2 else 0)
                    if prev is None: org = s0
                    so = s0 - org
                    if s > 38 and so >= s - .05: flush(); seg = []; ch = []; org = s0; so = 0.0; s = 0.0
                    if so > s - .02 or not seg: seg.append((so, so + w['len'], w['a'], w['d'], w['n']))
                    w['so'] = so; ch.append(i); s = max(s, so + w['len']); prev = s0
                flush()
    # 輪に乗らない壁（1 階だけ前に出た店の上の壁、段差など）も、同じ平面のものをまとめてチャートにする
    for bi, ii in byb.items():
        I = [i for i in ii if walls[i]['ring'] < 0 and walls[i]['vis'].area > .8]; I.sort(key=lambda i: -walls[i]['ar']); used = set(); zg = B[bi]['rec']['zg']
        for i in I:
            if i in used: continue
            w = walls[i]; n, d = w['n'], w['d']; G = [(k, *(lambda s: (s.min(), s.max()))(walls[k]['q'][0][:, :2] @ d)) for k in I if k not in used and walls[k]['x'] == w['x'] and walls[k]['n'] @ n > .985 and abs(walls[k]['c'] * (walls[k]['n'] @ n) - w['c']) < .3 and abs(float((walls[k]['q'][0][:, :2].mean(0) - w['q'][0][:, :2].mean(0)) @ n)) < .2]; s0 = next(g[1:] for g in G if g[0] == i); lo, hi = s0; run = [i]; grow = True
            while grow:
                grow = False
                for k, a, b in G:
                    if k not in run and a < hi + .35 and b > lo - .35 and max(hi, b) - min(lo, a) < 40: run.append(k); lo, hi = min(lo, a), max(hi, b); grow = True
            used |= set(run); run.sort(key=lambda k: (walls[k]['q'][0][:, :2] @ d).min()); a0 = n * w['c'] + d * lo
            if hi - lo < .6: continue
            for k in run: v = walls[k]; q = v['q'][0][:, :2]; v['a'] = q[np.argmin(q @ v['d'])]; v['len'] = float((q @ v['d']).max() - (q @ v['d']).min()); v['so'] = float(v['a'] @ d - lo); v['ring'] = -2; v['base'] = False
            zb = min(walls[k]['vis'].bounds[1] for k in run); C.append(dict(b=bi, ring=-2, walls=run, seg=[(0.0, hi - lo, a0, d, n)], len=hi - lo, base=bool(zb < zg + 2.5)))
    for c in C:
        z = np.concatenate([np.array(walls[i]['vis'].bounds)[[1, 3]] for i in c['walls']]); c['z0'] = float(z.min()); c['z1'] = float(z.max())
        c['area'] = float(sum(walls[i]['vis'].area for i in c['walls'])); c['opt'] = B[c['b']]['rec'].get('opt')         # opt: 橋など、写真の選び方を変える壁
    return B, walls, C

if __name__ == '__main__':
    import time; t = time.time()
    B, W, C = build(int(sys.argv[1]), int(sys.argv[2])); own = [w for w in W if w['own']]
    print('buildings', sum(b['own'] for b in B), 'walls', len(own), 'area', round(sum(w['ar'] for w in own)), 'visible', round(sum(w['vis'].area for w in own)), 'charts', len(C), 'base charts', sum(c['base'] for c in C), 'area', round(sum(c['area'] for c in C if c['base'])), 'len', round(sum(c['len'] for c in C if c['base'])), round(time.time() - t, 1), 's')
    print('non-ring visible', round(sum(w['vis'].area for w in own if w.get('ring', -1) < 0)), 'max seg', max(len(c['seg']) for c in C))
