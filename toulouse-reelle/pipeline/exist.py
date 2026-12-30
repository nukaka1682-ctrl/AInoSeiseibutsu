"""建物が、いまも本当にそこにあるかの確かめ。建物の外形の「内がわの地面」が写真に見えていたら、その建物は無い（または、柱だけで下が通れる屋根）。
奥の建物が写っているだけの所を「建物がある」とまちがえないので、測量の日の屋台・工事の小屋・もう取りこわされた建物が見つかる。
使い方: python3 exist.py <並列> <半径>  → $OUT/exist/X_Y.json {番号: [地面の割合, 壁の割合, 物・人の割合, 写真の数, いちばん新しい日, 元, 高さ, 面積, x, y]}（地面の割合が .15 以上の建物だけ）"""
import sys, os, json, pickle
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
for k in ('OMP_NUM_THREADS', 'OPENBLAS_NUM_THREADS'): os.environ.setdefault(k, '1')
import numpy as np, shapely, shapely.affinity
from common import *

def entry(ring, c, Q):
    """点 c から Q (n, 2) へ向かう線が、輪 ring に最初に当たる割合 (0..1)"""
    A, B = ring[:-1], ring[1:]; d = Q - c; e = B - A; w = A - c; den = d[:, None, 0] * e[None, :, 1] - d[:, None, 1] * e[None, :, 0]; den = np.where(np.abs(den) < 1e-9, 1e-9, den)
    t = (w[None, :, 0] * e[None, :, 1] - w[None, :, 1] * e[None, :, 0]) / den; u = (w[None, :, 0] * d[:, None, 1] - w[None, :, 1] * d[:, None, 0]) / den; t = np.where((u >= 0) & (u <= 1) & (t > 1e-4), t, 9.); return t.min(1)

def test(V, g, z, rmax=24., kmax=10):
    """g: 外形（原点からの m）、z(x, y): 地面の高さ。[(日付, 種類, 距離, 地面, 壁, 物, 点の数, 車)…]"""
    import panolib as PL
    if getattr(V, 't', None) is None: return []                                                    # まわりに写真がない所
    c = np.array(g.centroid.coords[0]); R = rmax + np.sqrt(g.area) * .7; i = np.array(V.t.query_ball_point(c, R + 12), int)
    if not len(i): return []
    d = shapely.distance(g, shapely.points(V.C[i, :2])); k = (d > 1.) & (d < rmax); i, d = i[k], d[k]; o = np.argsort(d)[:kmax * 3]; i, d = i[o], d[o]
    if not len(i): return []
    x0, y0, x1, y1 = g.bounds; st = max(.4, np.sqrt(g.area) / 26); xx, yy = np.meshgrid(np.arange(x0 + st / 2, x1, st), np.arange(y0 + st / 2, y1, st)); Q = np.c_[xx.ravel(), yy.ravel()]; Q = Q[shapely.contains_xy(g.buffer(-.35), Q[:, 0], Q[:, 1])]
    if len(Q) < 6: return []
    zq = z(Q[:, 0], Q[:, 1]); q = g if g.geom_type == 'Polygon' else max(g.geoms, key=lambda a: a.area); ring = np.array(q.exterior.coords)[:, :2]; out = []
    for j, e in zip(i, d):
        C = V.C[j]; t = entry(ring, C[:2], Q); L = np.hypot(*(Q - C[:2]).T); dp = (1 - t) * L; m = (t < 1) & (dp > np.maximum(.8, .07 * L)) & (dp < 9) & (L < rmax + 4) & (t * L > .8)
        if m.sum() < 10: continue
        P = np.c_[Q[m], zq[m] + .02]; tt = t[m] - .12 / L[m]; E = C + (P - C) * tt[:, None]; bl = V.scene.blocked(np.repeat(C[None], len(E), 0), E, eps=.05); P = P[~bl]
        if len(P) < 10: continue
        u = (P - C) @ V.R[j]; l = np.linalg.norm(u, axis=1); lon = np.arctan2(u[:, 0], u[:, 1]); lat = np.arcsin(np.clip(u[:, 2] / l, -1, 1)); a = V.seg(j); h = a[np.clip(((.5 - lat / np.pi) * PL.SEG_W / 2).astype(int), 0, PL.SEG_W // 2 - 1), ((lon / (2 * np.pi) + .5) * PL.SEG_W).astype(int) % PL.SEG_W]; h = h[h < 19]
        if len(h) < 10: continue
        out.append((V.day[j], str(V.kind[j]), round(float(e), 1), float(np.isin(h, (0, 1, 9)).mean()), float(np.isin(h, (2, 3, 4)).mean()), float((h > 10).mean()), len(h), float(((h > 12) & (h < 16)).mean())))
        if len(out) >= kmax: break
    return out

def cell(a, full=False):
    import votes, charts as CH, ghosts as GH, facades as F, trees as TR
    X, Y = a; f = f'{OUT}/exist/{X}_{Y}.json'
    if os.path.exists(f) and not full: return a, json.load(open(f))
    B = CH.load_cells(X, Y, fen=False); V = votes.Votes(X, Y, GH._tab(B, set()), m=30, n=60); o = {}; m = 30
    if V.on:
        w = (X - m, Y - m, X + 250 + m, Y + 250 + m); G = F.fill_nan(ras_window('gnd', *w)).astype(np.float32) - H0; n = G.shape[0]; r = (w[2] - w[0]) / n
        z = lambda x, y: G[np.clip(((w[3] - N0 - y) / r).astype(int), 0, n - 1), np.clip(((x + E0 - w[0]) / r).astype(int), 0, n - 1)]
        for q in B:
            if not q['own'] or len(q['key']) != 3: continue
            g = shapely.affinity.translate(shapely.from_wkb(q['poly']), -E0, -N0)
            if g.area < 3: continue
            t = test(V, g, z)
            if not t: continue
            s = np.array([v[3:6] for v in t]); wt = np.array([1 / (4 + v[2]) * (1.5 if v[1] == 'X' else 1) for v in t]); s = (s * wt[:, None]).sum(0) / wt.sum(); c = g.centroid
            if s[0] > .15 or full: o[str(q['key'][2])] = [round(float(s[0]), 2), round(float(s[1]), 2), round(float(s[2]), 2), len(t), max(v[0] for v in t), (q.get('attr') or {}).get('src'), round(float(q['h'] or 0), 1), round(g.area), round(c.x, 1), round(c.y, 1)]
            if full == 2: print(q['key'], o[str(q['key'][2])], *t, sep='\n  ')
    os.makedirs(OUT + '/exist', exist_ok=True); json.dump(o, open(f + '~', 'w')); os.replace(f + '~', f); return a, o

def safe(a):
    try: return cell(a)
    except Exception: import traceback; traceback.print_exc(); return a, None

if __name__ == '__main__':
    import fetch_ortho as FO, time; from multiprocessing import Pool
    n = int(sys.argv[1]); t0 = time.time(); L = [tuple(map(int, s.split(','))) for s in sys.argv[2:]] if ',' in sys.argv[2] else FO.cells(*PONT_NEUF, float(sys.argv[2]))
    if ',' in sys.argv[2]:
        for a in L: print(a, json.dumps(cell(a, True)[1]))
        sys.exit()
    with Pool(n, maxtasksperchild=6) as p:
        for i, (a, o) in enumerate(p.imap_unordered(safe, L)): print(i + 1, len(L), a, None if o is None else len(o), round(time.time() - t0), 's', flush=True)
