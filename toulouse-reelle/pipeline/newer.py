"""点群（2022 年）に「建物」として写っていない建物を、1 棟ずつ決める。
  いまもある新しい建物 → 台帳の高さで箱にする / 木の下に隠れた低い建物 → 点群に写った少しの屋根の点から高さを取る / 台帳の古い間違い（庭や駐車場。点群は地面を見ている）→ 作らない
使い方: python3 newer.py [表示する半径]  → $OUT/newer.json {番号: 高さ m（0 = 作らない）}。charts.load_cells が読む"""
import sys, os, json, pickle, glob, warnings
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import numpy as np, shapely, shapely.geometry as sg
from common import *
NJ = OUT + '/newer.json'; _D = None
LOST = [(-1882.3, 1119.9), (774.1, 104.4), (753.8, 90.8), (-1458.6, 471.7), (1606.0, -1491.0), (-634.7, -1606.0), (-1623.7, -649.4)]                                                                   # 測量の後に取り壊された建物（写真で確かめた物。真ん中の位置）

TALL = {(-367.2, 1094.): 4.15}                                                                 # 点群では「草木」に分類されている壁など、高さを手で決めた物（城壁の残り）

def lost(r):
    b = shapely.from_wkb(r['poly']).centroid; return any(abs(b.x - E0 - x) < 2 and abs(b.y - N0 - y) < 2 for x, y in LOST)

def fix(r):
    """r の高さを直す（charts.load_cells から）。作らない建物なら True"""
    global _D
    if lost(r): return True
    if not r.get('new'): return False
    b = shapely.from_wkb(r['poly']).centroid; t = [h for (x, y), h in TALL.items() if abs(b.x - E0 - x) < 2 and abs(b.y - N0 - y) < 2]
    if t: r['h'] = t[0]; return False
    if _D is None: _D = json.load(open(NJ)) if os.path.exists(NJ) else {}
    h = _D.get(str(r['id']))
    if h is None: return False
    r['h'] = h; return h == 0

def gone(X, Y, m):
    """地図の建物のうち、測量の日にも今の写真にもない（取りこわされた）ものの形。古い航空写真では屋根が写っているので、地面の色に使わない"""
    global _D
    if _D is None: _D = json.load(open(NJ)) if os.path.exists(NJ) else {}
    o = []
    for i in (-1, 0, 1):
        for j in (-1, 0, 1):
            p = f'{OUT}/bld/{X + 250 * i}_{Y + 250 * j}.pkl'
            if os.path.exists(p): o += [shapely.from_wkb(r['poly']) for r in pickle.load(open(p, 'rb')) if lost(r) or r.get('new') and _D.get(str(r['id'])) == 0]
    bx = shapely.box(X - m, Y - m, X + 250 + m, Y + 250 + m); return [q for q in o if q.intersects(bx)]

def judge(q, F, T):
    p = shapely.from_wkb(q['poly']); e = p.buffer(-.35); x0, y0, x1, y1 = p.bounds; a = (int(x0) - 1, int(y0) - 1, int(x1) + 2, int(y1) + 2)
    w = ras_window('bld', *a); H, W = w.shape; XX, YY = np.meshgrid(a[0] + (np.arange(W) + .5) * .25, a[3] - (np.arange(H) + .5) * .25)
    m = shapely.contains_xy(e if e.area > 2 else p, XX, YY); n = int(m.sum())
    if n < 4: return None
    b0 = H0 + q['zg']; v = w[m]; v = v[np.isfinite(v)] - b0; o = ras_window('oth', *a)[m]; o = o[np.isfinite(o)] - b0; o = o[o > 1.6]
    g = float(np.isfinite(np.kron(ras_window('gnd', *a), np.ones((2, 2)))[m]).mean()); fv, fo = len(v) / n, len(o) / n; h = q.get('h')
    new = False
    for i in T.query(p, predicate='intersects'):
        if F[i][0].intersection(p).area > .3 * p.area:
            t = F[i][1]; new |= (t['date_creation'] or '') >= '2022' and (t['date_d_apparition'] or '2022') >= '2021'
    if fv > .06 and fv * n / 16 > 2 and g < .6 and fv > fo:
        c = np.percentile(v, [10, 50, 90])
        if c[2] - c[0] < 3. and c[1] > 1.8: return round(float(c[1]), 2), 'lidar'
    if g >= .5: return (None, 'recent') if new else (0, 'none')
    return None, 'hidden' if not new else 'recent'

if __name__ == '__main__':
    warnings.simplefilter('ignore'); L = json.load(open(RAW + '/vec/BDTOPO_V3_batiment.json')); L = L['features'] if isinstance(L, dict) else L
    F = [(shapely.force_2d(sg.shape(f['geometry'])), f['properties']) for f in L]; T = shapely.STRtree([f[0] for f in F]); D, S = {}, []
    for f in sorted(glob.glob(OUT + '/bld/*_*.pkl')):
        for q in pickle.load(open(f, 'rb')):
            if not q.get('new'): continue
            r = judge(q, F, T)
            if r is None: continue
            c = shapely.from_wkb(q['poly']); S.append((q['id'], round(c.centroid.x - E0), round(c.centroid.y - N0), round(c.area), q.get('h'), r))
            if r[0] is not None: D[str(q['id'])] = r[0]
    json.dump(D, open(NJ, 'w')); R = float(sys.argv[1]) if len(sys.argv) > 1 else 2500; S = [s for s in S if np.hypot(s[1] + 114, s[2] - 52) < R]
    import collections; print(len(D), collections.Counter((s[5][1], (s[4] or 0) >= 2) for s in S))
    for s in sorted(S, key=lambda s: -s[3] * ((s[4] or 0) >= 2 or (s[5][0] or 0) > 0))[:80]: print(*s)
