"""点群だけから作った箱（台帳にない「建物」）のうち、いまは無い物・動く物を見つけて外す（止まっていたトラック、工事の車、市の屋台、木の固まり）。
360° 写真に、その箱の所が建物・塀として写っているかで決める。使い方: python3 ghosts.py <並列> <半径>  → $OUT/ghosts.json {"X_Y": {番号: [判定, 建物の割合, 写真の数]}}
判定: keep 残す / drop 外す / para カフェのテラスの日よけ（箱は外し、props.py がパラソルにする） / ? 写真がない"""
import sys, os, json, pickle
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import numpy as np, shapely, shapely.affinity
from common import *
GJ = OUT + '/ghosts.json'; _D = None; _E = {}
# 航空写真を見て、いまは無いと分かった物（道の上のトラック・工事の機械・木の固まり・標識の門）: 箱の真ん中（原点からの m）
AWN = [(-41.8, 334.9), (351.6, -244.5), (834.1, 619.8)]                                         # GONE のうち店の日よけ: 箱はやめて、点群から布の日よけを作る（awnings.py）
GONE = AWN + [(1247.8, 1287.9), (-360.6, 567.3), (1945.4, 110.1), (-729.1, 1187.8), (644.2, 882.2), (-196.4, -2255), (-1412, 89.2), (956.6, 2341.8), (-831.7, 109.7), (1218.7, 949.8), (-330, 77), (665, 325), (-898, -1543), (351, -260), (735, 620), (471, 1117), (-2514, -270), (-2560, -248), (-2570, -285), (-2582, -288), (-2571, -244), (-2533, -258), (-2547, -253), (-575, 651), (-1888, -727), (-1885, -732), (-1936, 1857), (-1177, 1888), (-664, 109), (-279, 1023), (-279, 1033), (-281, 1015), (-1055, 1050), (-1970, 57),
        (-201, -74.5), (470, -131), (350, -140), (433, 161),
        (962.3, 1754.4), (-1973.3, -413.6)]                                      # 催しのテント、薬局の日よけ、測量の日のトラック、日傘、取り壊された建物、工事の小屋
# 下が通れる屋根（柱だけの日よけ）: 足元の地面が見えていても残す
CANOPY = []                                                                                     # ほかに canopy.json の屋根（開いた形にして残す）

def soft(e):
    """低い箱のうち、足元の地面が 3 割以上見えていて壁は見えない物 = 店の日よけ（exist.py の結果から）。箱はやめて、布の日よけにする"""
    return .3 <= e[0] < .5 and e[1] < .3 and e[3] >= 3 and 2. <= (e[6] or 0) <= 4.3 and e[7] < 160

def seen(k):
    if k[:2] not in _E: f = f'{OUT}/exist/{k[0]}_{k[1]}.json'; _E[k[:2]] = json.load(open(f)) if os.path.exists(f) else {}        # 箱の中の地面が写真に見えている（exist.py）
    return _E[k[:2]].get(str(k[2]))

def hit(r):
    """この箱を外すか（charts.load_cells から）"""
    global _D
    if r['id'] != -1: return False
    b = shapely.from_wkb(r['poly']).centroid; x, y = b.x - E0, b.y - N0
    if any(abs(x - u) < 2.6 and abs(y - v) < 2.6 for u, v in GONE): return True
    if _D is None: _D = json.load(open(GJ)) if os.path.exists(GJ) else {}
    k = r['key']; q = _D.get(f'{k[0]}_{k[1]}', {}).get(str(k[2])); import leafbox as LB
    if LB.hit(k): return True                                                                 # じつは生け垣や木（葉の固まりとして置く）
    if q and q[0] in ('drop', 'para'): return True
    import canopy as CN
    e = seen(k); return bool(e and (e[0] >= .5 and (e[3] >= 2 or e[0] >= .8) or soft(e)) and not any(abs(x - u) < 3 and abs(y - v) < 3 for u, v in CANOPY) and CN.which(r) is None)

def near(p, L): return any(abs(p.x - u) < 2.6 and abs(p.y - v) < 2.6 for u, v in L)

def terraces(X, Y, m=8):
    """日よけに直す箱の外形（L93 の m）"""
    import canopy as CN
    global _D
    if _D is None: _D = json.load(open(GJ)) if os.path.exists(GJ) else {}
    o = []; bx = shapely.box(X - m, Y - m, X + 250 + m, Y + 250 + m)
    for i in (-250, 0, 250):
        for j in (-250, 0, 250):
            k = [int(n) for n, q in _D.get(f'{X + i}_{Y + j}', {}).items() if q[0] == 'para']; f = f'{OUT}/bld/{X + i}_{Y + j}.pkl'; seen((X + i, Y + j, 0)); k += [int(n) for n, e in _E[X + i, Y + j].items() if e[5] == 'lid' and soft(e) and int(n) not in k]
            w = [(u + E0, v + N0) for u, v in AWN if X + i <= u + E0 < X + i + 250 and Y + j <= v + N0 < Y + j + 250]
            if (k or w) and os.path.exists(f): R = pickle.load(open(f, 'rb')); k += [n for n, r in enumerate(R) if w and r['id'] == -1 and near(shapely.from_wkb(r['poly']).centroid, w)]; o += [g for g in (shapely.from_wkb(R[n]['poly']) for n in k if CN.which(R[n]) is None) if g.intersects(bx)]
    return o

def cell(a):
    import votes, decks as DK, charts as CH
    X, Y = a; p = f'{OUT}/bld/{X}_{Y}.pkl'
    if not os.path.exists(p): return a, {}
    global _D; _D = {}                                                                       # 判定の前なので、何も外さない
    R = pickle.load(open(p, 'rb')); T = []; near = []
    for i in (-250, 0, 250):
        for j in (-250, 0, 250):
            f = f'{OUT}/bld/{X + i}_{Y + j}.pkl'
            if os.path.exists(f): near += [shapely.from_wkb(r['poly']) for r in pickle.load(open(f, 'rb')) if r['id'] != -1]
    import props as PR
    tr = shapely.STRtree(near); o = {}; CF = PR.osm(); CF = CF[(CF[:, 2] == PR.KIND.index('cafe')) & (abs(CF[:, 0] - X - 125) < 170) & (abs(CF[:, 1] - Y - 125) < 170)][:, :2]; cafe = lambda g: len(CF) and float(shapely.distance(g, shapely.points(CF)).min()) < (32 if g.area > 40 else 16)
    for k, r in enumerate(R):
        if r['id'] != -1 or r.get('attr', {}).get('src') != 'lid' or DK.hit(r): continue
        g = shapely.from_wkb(r['poly']); h = r['h'] or 0; low = 1.9 < h <= 3.7; att = len(tr.query(g, predicate='dwithin', distance=.6)) > 0; cf = low and bool(cafe(g))
        if h > 9 or not cf and (g.area > 260 or att): continue
        T.append((k, g, h, r['zg'], cf, att))
    if not T: return a, {}
    B = [b for b in CH.load_cells(X, Y, fen=False)]; V = votes.Votes(X, Y, _tab(B, {(X, Y, k) for k, *_ in T}), m=30, n=60)
    if not V.on: return a, {}
    for k, g, h, zg, cf, att in T:
        c = shapely.affinity.translate(g, -E0, -N0); e = c.exterior if c.geom_type == 'Polygon' else max(c.geoms, key=lambda q: q.area).exterior; n = max(12, min(60, int(e.length / .5))); P = np.array([e.interpolate(t, normalized=True).coords[0] for t in np.arange(n) / n]); Z = zg + h * np.linspace(.35, .92, 6); pts = np.concatenate([np.c_[P, np.full(n, z)] for z in Z]); r = V.ask(pts, rmax=30., rmin=2.5, kmax=8)
        if not r: o[k] = ['?', 0, 0, round(h, 1), round(g.area), int(cf), int(att)]; continue
        F_ = np.array([q[2] for q in r]); w = np.array([1 / (3 + q[1]) for q in r]); m = lambda v: float((v * w).sum() / w.sum()); y, v_, n_ = m(F_[:, [2, 3, 4]].sum(1)), m(F_[:, 8]), m(F_[:, [0, 1, 9, 10, 13, 14, 15, 17]].sum(1)); nv = len(r)
        o[k] = ['para' if cf and y < .5 else 'drop' if not att and g.area < 260 and ((y < .18 and nv >= 2) or (y < .08 and r[0][1] < 14)) else 'keep', round(y, 2), nv, round(h, 1), round(g.area), round(v_, 2), round(n_, 2), int(cf), int(att)]
    return a, o

def _tab(R, skip):
    """遮る物の表（charts.build より軽い: 壁と屋根の三角形だけ）"""
    import charts as CH; B = []
    for r in R:
        if r['key'] in skip: continue
        ms = r['meshes'] if r['meshes'] else (CH.new_box(r) if r.get('new') else None)
        if not ms: continue
        T = [CH.tri([np.asarray(k, float) for k in q]) for m in ms for q in m if CH.normal(np.asarray(q[0], float))[1] > 1e-4 and CH.normal(np.asarray(q[0], float))[0][2] > -.1]
        B.append(dict(rec=r, poly=shapely.affinity.translate(shapely.from_wkb(r['poly']), -E0, -N0), roofs=[], own=r['own'], T=np.concatenate(T) if T else np.zeros((0, 3, 3))))
    return B

def safe(a):
    try: return cell(a)
    except Exception as e: import traceback; traceback.print_exc(); return a, None

if __name__ == '__main__':
    import fetch_ortho as FO, time; from multiprocessing import Pool
    n, R = int(sys.argv[1]), float(sys.argv[2]); t0 = time.time(); D = json.load(open(GJ)) if os.path.exists(GJ) else {}; L = [c for c in FO.cells(*PONT_NEUF, R) if f'{c[0]}_{c[1]}' not in D or len(sys.argv) > 3]
    with Pool(n) as p:
        for i, (a, o) in enumerate(p.imap_unordered(safe, L)):
            if o is None: continue
            D[f'{a[0]}_{a[1]}'] = o
            if i % 10 == 9 or i == len(L) - 1: json.dump(D, open(GJ + '.tmp', 'w')); os.replace(GJ + '.tmp', GJ); v = [q for d in D.values() for q in d.values()]; print(i + 1, len(L), 'boxes', len(v), 'para', sum(q[0] == 'para' for q in v), 'drop', sum(q[0] == 'drop' for q in v), '?', sum(q[0] == '?' for q in v), round(time.time() - t0), 's', flush=True)
