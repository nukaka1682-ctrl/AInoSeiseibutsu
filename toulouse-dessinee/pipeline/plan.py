"""目次 index.json: タイルの一覧・道（地図と「道に戻る」用）・名所・出発地点・川の形。
使い方: SORTIE=<タイルのフォルダ> python3 plan.py"""
import os, sys, json, math, glob, pickle
W = os.environ['WORK']; OD = os.environ.get('SORTIE', W + '/d3/web'); E0, N0, TS = 574000, 6279000, 125
import numpy as np, shapely, shapely.geometry as sg
def main():
    L = sorted(f[1:-4] for f in os.listdir(OD) if f.startswith('t') and f.endswith('.bin')); S = {tuple(map(int, k.split('_'))) for k in L}; J = json.load(open(W + '/out/game/v2/city.json')); n = J['n']; E = []; Q = []
    for a in J['e']:                                                            # [種類, 名前, 幅 dm, x0, y0, dx, dy, …]（0.5 m 単位）
        x, y = n[a[0] * 2] / 10, n[a[0] * 2 + 1] / 10; d = a[8:]; P = [(x, y)]
        for i in range(0, len(d) - 1, 2): x += d[i] / 10; y += d[i + 1] / 10; P.append((x, y))
        P.append((n[a[1] * 2] / 10, n[a[1] * 2 + 1] / 10)); l = sg.LineString(P).simplify(.4) if len(P) > 1 else None
        if l is None or l.length < .5: continue
        c = np.round(np.array(l.coords) * 2).astype(int); k = np.diff(c, axis=0)
        if not any((int(p[0] // TS), int(p[1] // TS)) in S for p in P): continue
        E.append([a[3], a[2], a[4], *c[0].tolist(), *k.ravel().tolist()]); Q += [(p, q, a[3], a[2], a[7]) for p, q in zip(P[:-1], P[1:])]
    def pres(x, y, h):                                                          # いちばん近い道の上で、行きたい向きに合わせる
        b = None
        for p, q, k, nm, lv in Q:
            dx, dy = q[0] - p[0], q[1] - p[1]; l = math.hypot(dx, dy)
            if l < 4 or k > 3: continue
            t = min(.9, max(.1, ((x - p[0]) * dx + (y - p[1]) * dy) / l / l)); X, Y = p[0] + dx * t, p[1] + dy * t; g = math.atan2(dx, dy); c = math.cos(g - h)
            if (int(X // TS), int(Y // TS)) not in S: continue
            d = math.hypot(X - x, Y - y) + 25 * (1 - abs(c))
            if b is None or d < b[0]: b = (d, [round(X, 1), round(Y, 1), round(g if c > 0 else g + math.pi, 3)])
        return b[1]
    R = math.radians; dep = [dict(n=a, p=p) for a, p, x, y in (('ポン・ヌフ', [-164.5, 32.9, 1.344], 0, 0), ('キャピトル広場', None, (282, 560, R(0)), 0), ('サン・セルナン大聖堂', None, (190, 960, R(-30)), 0), ('メス通り', None, (150, 116, 1.36), 0), ('大聖堂サン・テティエンヌ', None, (700, 110, R(95)), 0), ('ドラード河岸', None, (14, 150, -.7), 0), ('ミディ運河', None, (1080, 700, R(200)), 0), ('サン・シプリアン', None, (-420, -60, R(250)), 0)) for p in [p or pres(*x)] if (int(p[0] // TS), int(p[1] // TS)) in S]
    U = [];
    for f in glob.glob(W + '/d3/fond/*.pkl'):
        for t in pickle.load(open(f, 'rb'))['wa']: U += [sg.Polygon(q[:, :2]).buffer(.3) for q in t]
    u = shapely.unary_union(U).simplify(3) if U else sg.Polygon(); eau = [np.round(np.array(r.coords)).astype(int).ravel().tolist() for p in getattr(u, 'geoms', [u]) if p.geom_type == 'Polygon' and p.area > 400 for r in [p.exterior]]
    used = sorted({e[1] for e in E}); nm = {k: i for i, k in enumerate(used)}
    for e in E: e[1] = nm[e[1]]
    poi = [[p['j'], p['n'], round(p['x']), round(p['y']), p['t'], p['k']] for p in J['poi'] if (int(p['x'] // TS), int(p['y'] // TS)) in S]
    json.dump(dict(t=L, dep=dep, e=E, nom=[J['names'][k] for k in used], poi=poi, eau=eau), open(OD + '/index.json', 'w'), ensure_ascii=False, separators=(',', ':')); print(len(L), 'tuiles', len(E), 'routes', len(poi), 'lieux', len(eau), 'eaux', os.path.getsize(OD + '/index.json') // 1024, 'Ko')
main()
