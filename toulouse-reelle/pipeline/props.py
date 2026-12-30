"""街の小物を本当の位置に置く: 駐車中の車・街灯・車止め・日よけ・ベンチなど。
LiDAR の「未分類」の点（車、柱、屋台など）を塊に分けて形を測り、市と OSM のデータで種類を決める。
使い方: python3 props.py <並列> <X,Y> [X,Y ...]   出力 $OUT/prop/X_Y.json
  car   [x, y, z, 向き(度、東から反時計), 長さ, 幅, 高さ, [r,g,b], 走行中らしい 0/1]
  lamp  [x, y, z, 高さ, 腕の先 dx, dy, 種類 0 今の柱 1 壁のランタン（dx = 腕の長さ） 2 多灯 3 古い曲がり柱 4 細い光の柱 5 今の壁付け, 向き（3 では旗の有無）]
  post  [x, y, z, 高さ, 明るさ]   車止め
  para  [x, y, z, 向き, 長さ, 幅, 高さ, [r,g,b]]   日よけ（テラスのパラソル）
  item  [種類名, x, y, z, 向き]   ベンチなど"""
import sys, os
for k in ('OMP_NUM_THREADS', 'OPENBLAS_NUM_THREADS'): os.environ.setdefault(k, '1')
import json, time, numpy as np, cv2, pickle
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import *
import facades as F, trees as TR, pack as PK, charts as CH, shapely, shapely.affinity, shapely.prepared, shapely.ops
from scipy.spatial import cKDTree
from scipy.ndimage import map_coordinates, distance_transform_edt
cv2.setNumThreads(1)
_C = {}; COV = .47
def pts(name, fn):
    if name not in _C:
        p = f'{OUT}/pt_{name}.npy'
        if not os.path.exists(p): A = np.float64(fn()); A[:, 0], A[:, 1] = to_l93(A[:, 0], A[:, 1]); np.save(p + '.tmp.npy', A); os.replace(p + '.tmp.npy', p)
        _C[name] = np.load(p)
    return _C[name]
def feats(f): J = json.load(open(f'{RAW}/vec/{f}.json')); return J['features'] if isinstance(J, dict) else J
TWIN = None
CROS = lambda x, y: math.hypot(x - E0 + 190, y - N0 - 15) < 175 or math.hypot(x - PONT_NEUF[0], y - PONT_NEUF[1]) < 190      # 上が曲がった古い街灯（クロス）が並ぶ所: ポン・ヌフ、クール・ディヨン、レピュブリック通りの入口
def lamps(): return pts('lamp', lambda: [c[:2] for f in feats('city_points-lumineux') if f['geometry'] for c in (f['geometry']['coordinates'] if f['geometry']['type'] == 'MultiPoint' else [f['geometry']['coordinates']])])
KIND = ['bench', 'waste_basket', 'bus_stop', 'bicycle_parking', 'bicycle_rental', 'post_box', 'fire_hydrant', 'recycling', 'traffic_signals', 'subway_entrance', 'poster_box', 'fountain', 'drinking_water', 'vending_machine', 'telephone', 'picnic_table', 'street_cabinet', 'cafe', 'crossing', 'toilets']
def osm():
    def rd():
        J = json.load(open(RAW + '/vec/osm_poi.json')); J = J['elements'] if 'elements' in J else J['features']; R = []
        for e in J:
            t = e.get('tags') or e.get('properties') or {}; v = [t.get(k) for k in ('amenity', 'highway', 'emergency', 'railway', 'advertising', 'man_made', 'leisure')]; k = next((q for q in v if q in KIND), 'cafe' if t.get('amenity') in ('restaurant', 'bar', 'pub', 'fast_food', 'ice_cream') else None)
            if k is None or not ('lon' in e or e.get('geometry')): continue
            lon, lat = (e['lon'], e['lat']) if 'lon' in e else e['geometry']['coordinates'][:2]; d = t.get('direction', ''); R.append((lon, lat, KIND.index(k), float(d) if str(d).replace('.', '').isdigit() else -1))
        return R
    return pts('osm', rd)
def kiosks():
    """市の公衆トイレ（x, y, 種類 0 = だ円の箱、1 = 広告柱と一体、2 = 古い小便所）と、OSM の広告柱（3）"""
    def rd():
        R = []
        for f in feats('city_sanisettes'):
            t = f['properties'].get('type') or ''; k = 1 if 'colonne' in t else 2 if 'espasienne' in t else 0
            for c in f['geometry']['coordinates']: R.append((c[0], c[1], k))
        J = json.load(open(RAW + '/vec/osm_poi.json')); J = J['elements'] if 'elements' in J else J['features']
        for e in J:
            t = e.get('tags') or e.get('properties') or {}; k = 3 if t.get('advertising') == 'column' else 0 if t.get('amenity') == 'toilets' else None
            if k is not None and ('lon' in e or e.get('geometry')): c = (e['lon'], e['lat']) if 'lon' in e else e['geometry']['coordinates'][:2]; R.append((c[0], c[1], k))
        return R
    return pts('kiosk', rd)
# 歴史地区（大通りの環の内側とポン・ヌフ）。ここの街灯は、つり下げの古い形・壁のランタン・細い柱が多い
OLD = shapely.union_all([shapely.Polygon([to_l93(b, a) for a, b in ((43.6092, 1.4405), (43.6087, 1.4461), (43.6058, 1.4492), (43.6004, 1.4528), (43.5947, 1.4527), (43.5922, 1.4440), (43.5985, 1.4395), (43.6043, 1.4350), (43.6077, 1.4338))]), shapely.Point(*PONT_NEUF).buffer(230)])
# 壁のランタンだけは、サン・シプリアンの古い通り（川とシャルル・ド・フィット大通りの間）にもある
OLDW = shapely.union_all([OLD, shapely.Polygon([to_l93(b, a) for a, b in ((43.6045, 1.4305), (43.6045, 1.4350), (43.6000, 1.4395), (43.5945, 1.4385), (43.5945, 1.4312))])])
def roads():
    """道の中心線を 2 m おきの点に: x, y, 向き, 車道の幅"""
    def rd():
        R = []
        for f in feats('BDTOPO_V3_troncon_de_route'):
            q = f['properties']; w = q.get('largeur_de_chaussee') or 0; g = f['geometry']
            if q.get('fictif') or 'Sentier' in (q.get('nature') or '') or 'Escalier' in (q.get('nature') or ''): continue
            for c in ([g['coordinates']] if g['type'] == 'LineString' else g['coordinates']):
                a = np.float64(c)[:, :2]; xy = np.c_[to_l93(a[:, 0], a[:, 1])] if abs(a[0, 0]) < 90 else a; d = np.r_[0, np.cumsum(np.hypot(*np.diff(xy, axis=0).T))]
                if d[-1] < 1: continue
                s = np.arange(0, d[-1], 2.0); x, y = np.interp(s, d, xy[:, 0]), np.interp(s, d, xy[:, 1]); i = np.clip(np.searchsorted(d, s, 'right') - 1, 0, len(xy) - 2); t = np.arctan2(xy[i + 1, 1] - xy[i, 1], xy[i + 1, 0] - xy[i, 0]); ac = q.get('acces_vehicule_leger') or 'Libre'; R += list(zip(x, y, t, np.full(len(s), float(w)), np.full(len(s), 0. if 'mpossible' in ac else 1.)))
        return R
    if 'road' not in _C:
        p = f'{OUT}/pt_road.npy'
        if not os.path.exists(p): np.save(p + '.tmp.npy', np.float64(rd())); os.replace(p + '.tmp.npy', p)
        _C['road'] = np.load(p)
    return _C['road']

def lots():
    """駐車場の面"""
    if 'lots' not in _C: _C['lots'] = [shapely.geometry.shape(f['geometry']) for f in feats('BDTOPO_V3_equipement_de_transport') if 'arking' in (f['properties'].get('nature') or '') and 'olygon' in f['geometry']['type']]
    return _C['lots']

tile = lambda r_, g_, b_: 1.10 * g_ < r_ < 1.75 * g_ and g_ > 1.05 * b_ and r_ > 1.30 * b_ and r_ > 70      # 通りの上へ傾いて写った、かわら屋根のはし

def zebras():
    """横断歩道の線（OSM の footway=crossing）を 1.3 m 太らせた面の索引"""
    if 'zeb' not in _C:
        L = [e for e in json.load(open(RAW + '/vec/osm_ways.json'))['elements'] if 'crossing' in (e.get('tags', {}).get('footway'), e.get('tags', {}).get('highway'), e.get('tags', {}).get('cycleway')) and len(e.get('geometry') or []) > 1]; Z = []
        for e in L: g = e['geometry']; x, y = to_l93(np.float64([q['lon'] for q in g]), np.float64([q['lat'] for q in g])); Z.append(shapely.geometry.LineString(np.c_[x, y]).buffer(1.3, cap_style=2))
        _C['zeb'] = shapely.STRtree(Z)
    return _C['zeb']

def rect(q):
    (cx, cy), (w, h), a = cv2.minAreaRect(np.float32(q)); a = np.radians(a)
    if w < h: w, h, a = h, w, a + np.pi / 2
    return cx, cy, w, h, a % np.pi

def cell(X, Y, V=None):
    import ghosts as GH; m = 8; TE = GH.terraces(X, Y, m); P = TR.points(X, Y, m, TE); w_ = (X - m - 2, Y - m - 2, X + 252 + m, Y + 252 + m); g = F.fill_nan(ras_window('gnd', *w_)).astype(np.float32); bg = np.nan_to_num(ras_window('brg', *w_), nan=0.).astype(np.float32)
    if bg.max() > 0:                                                                         # 橋の上では、床の高さを地面とする（欄干に惑わされないように、まわりの低い所を取る）
        q = np.where(bg > 0, bg, 1e4); q = np.minimum(np.minimum(q[::2, ::2], q[1::2, ::2]), np.minimum(q[::2, 1::2], q[1::2, 1::2])); q = cv2.erode(q.astype(np.float32), np.ones((5, 5), np.uint8)); on = (bg > 0).reshape(g.shape[0], 2, g.shape[1], 2).any((1, 3)); g = np.where(on & (q < 1e3) & (q > g + 1.2), q, g)
    gz = lambda x, y: map_coordinates(g, [np.atleast_1d((Y + 252 + m - np.asarray(y, float)) / .5 - .5), np.atleast_1d((np.asarray(x, float) - X + m + 2) / .5 - .5)], order=1, mode='nearest'); gz1 = lambda x, y: float(gz(x, y)[0])
    P0 = P[(P[:, 3] == 1) | (P[:, 3] > 2)]; P = P[P[:, 3] == 1]; h = P[:, 2] - gz(P[:, 0], P[:, 1]); r = .125; n = int((250 + 2 * m) / r); O = np.array([X - m, Y - m], float); B = [dict(poly=shapely.affinity.translate(shapely.from_wkb(q['poly']), -E0, -N0), civ=q['key'][2] in ('c', 'f'), fen=q['key'][2] == 'f', h=q['h'] or 0, top=H0 + float(q['zg']) + q['h'] if q['zg'] is not None and q['h'] else -1e9) for q in CH.load_cells(X, Y)]
    for b in B:
        if b['fen']: b['poly'] = b['poly'].buffer(.3, join_style=2)                              # 塀の点が小物にならないように、少し太らせる
    fm = PK.foot_mask(X - m, Y - m, X + 250 + m, Y + 250 + m, .25, B) > 0; ins = fm[np.clip(((Y + 250 + m - P[:, 1]) / .25).astype(int), 0, fm.shape[0] - 1), np.clip(((P[:, 0] - X + m) / .25).astype(int), 0, fm.shape[1] - 1)]; dw = distance_transform_edt(~fm) * .25; wall = lambda x, y: float(dw[int(np.clip((Y + 250 + m - y) / .25, 0, fm.shape[0] - 1)), int(np.clip((x - X + m) / .25, 0, fm.shape[1] - 1))])
    # 街灯の壁: 本物の建物か、足元より 4 m 以上高い護岸だけ（低い胸壁には付けない）
    fr = PK.foot_mask(X - m, Y - m, X + 250 + m, Y + 250 + m, .25, [b for b in B if not b['civ']]) > 0; dr = distance_transform_edt(~fr) * .25; tall = [b for b in B if b['civ'] and b['h'] > 4.5]; TC = shapely.STRtree([b['poly'] for b in tall]) if tall else None
    def lwall(x, y, z):
        d = float(dr[int(np.clip((Y + 250 + m - y) / .25, 0, fm.shape[0] - 1)), int(np.clip((x - X + m) / .25, 0, fm.shape[1] - 1))])
        if TC is not None:
            q = shapely.Point(x - E0, y - N0)
            for i in TC.query(q.buffer(4.6)):
                if tall[i]['top'] > z + 4: d = min(d, float(tall[i]['poly'].distance(q)))
        return d
    s = ~ins & (h > .22) & (h < 16); P, h = P[s, :3], h[s]; hr = TR.ortho('hr', X, Y, m, .2); inn = lambda x, y: X <= x < X + 250 and Y <= y < Y + 250; out = dict(car=[], lamp=[], post=[], para=[], item=[]); used = np.zeros(len(P), bool)
    col = lambda x, y, a, l, w: hr[tuple(np.clip(q, 0, hr.shape[0] - 1) for q in (lambda u, v: (((Y + 250 + m - (y + u * np.sin(a) + v * np.cos(a))) / .2).astype(int), ((x + u * np.cos(a) - v * np.sin(a) - X + m) / .2).astype(int)))(*[q.ravel() for q in np.meshgrid(np.linspace(-l / 2, l / 2, 24), np.linspace(-w / 2, w / 2, 10))]))].astype(np.float32)[:, ::-1]
    def label(sel, close=0):
        A = np.zeros((n, n), np.uint8); i = np.nonzero(sel)[0]; x, y = ((P[i, 0] - O[0]) / r).astype(int).clip(0, n - 1), ((P[i, 1] - O[1]) / r).astype(int).clip(0, n - 1); A[y, x] = 1; A = cv2.dilate(A, np.ones((3, 3), np.uint8)); 
        if close: A = cv2.morphologyEx(A, cv2.MORPH_CLOSE, np.ones((close, close), np.uint8))
        _, L = cv2.connectedComponents(A, connectivity=8); l = L[y, x]; o = np.argsort(l, kind='stable'); return np.split(i[o], np.nonzero(np.diff(l[o]))[0] + 1) if len(i) else []
    T = cKDTree(P[:, :2]) if len(P) else None; RD = roads(); RD = RD[(abs(RD[:, 0] - X - 125) < 180) & (abs(RD[:, 1] - Y - 125) < 180)]; RT = cKDTree(RD[:, :2]) if len(RD) else None
    # ---- 日よけ・屋台: 高さ 2〜3.4 m に面があって、下があまりない
    CF = osm(); CF = CF[(CF[:, 2] == KIND.index('cafe')) & (abs(CF[:, 0] - X - 125) < 160) & (abs(CF[:, 1] - Y - 125) < 160)]; CF = cKDTree(CF[:, :2]) if len(CF) else None
    import awnings as AN; AW, ua = AN.find(P, h, [b['poly'] for b in B if not b['civ']], E0, N0, shapely.box(X - E0 - 4, Y - N0 - 4, X - E0 + 254, Y - N0 + 254))
    AW = [q for q in AW if any(shapely.contains_xy(g_, q[0] + np.cos(q[2]) * q[4] * .6, q[1] + np.sin(q[2]) * q[4] * .6) for g_ in TE) or CF is not None and CF.query(q[:2])[0] < 16]
    if AW: used |= ua
    for c in AN.parasols(P, h, ~used, X, Y, m):
        x, y, l, w, a = rect(P[c, :2]); hm = np.percentile(h[c], 80)
        if w < 1.5 or l < 1.6: continue
        d = P[c, :2] - (x, y); u, v = d @ (np.cos(a), np.sin(a)), d @ (-np.sin(a), np.cos(a))
        nu, nv = max(1, round(l / 4.3)), max(1, round(w / 4.3)); su, sv = l / nu, w / nv
        for i in range(nu):
            for k in range(nv):
                q = (np.floor((u + l / 2) / su).clip(0, nu - 1) == i) & (np.floor((v + w / 2) / sv).clip(0, nv - 1) == k); A = len(np.unique(np.floor(np.c_[u[q], v[q]] / .25), axis=0)) * .0625 / (su * sv)
                if A < .34: continue
                uu, vv = -l / 2 + (i + .5) * su, -w / 2 + (k + .5) * sv; px, py = x + uu * np.cos(a) - vv * np.sin(a), y + uu * np.sin(a) + vv * np.cos(a); used[c[q]] = True
                if not any(shapely.contains_xy(g, px, py) for g in TE):
                    if CF is None or CF.query((px, py))[0] > 16: continue
                    if RT is not None: d_, j_ = RT.query((px, py)); d_ = d_ if RD[j_, 3] > 0 else 9.
                    if RT is not None and d_ < RD[j_, 3] / 2 - .4: continue                      # 車道の真ん中にある物は、車か列車
                j = np.array(T.query_ball_point((px, py), min(su, sv) / 2)); low = (h[j] < 1.6).mean() if len(j) else 0
                if low < .6: out['para'].append([px, py, su, sv, a, np.median(h[c[q]]), col(px, py, a, su * .7, sv * .7), low])
    LOT = [q for q in lots() if q.distance(shapely.geometry.Point(X + 125, Y + 125)) < 180]
    # ---- 車: 屋根の高さの塊 → 向き → 車体の長さ
    for c in label((h > 1.12) & (h < 2.9) & ~used, 0):
        if len(c) < 12: continue
        x, y, l, w, a = rect(P[c, :2]); hm = np.percentile(h[c], 92)
        if not (.9 < w < 2.5 and 1.0 < l < 6.6): continue
        j = np.array(T.query_ball_point((x, y), 3.4)); j = j[(h[j] > .3) & (h[j] < max(2.0, hm + .2))]; best = None
        for e in ([a] if l > 1.55 * w else [a, a + np.pi / 2]):
            d = P[j, :2] - (x, y); u, v = d @ (np.cos(e), np.sin(e)), d @ (-np.sin(e), np.cos(e)); k = abs(v) < 1.0; H = np.bincount(((u[k] + 3.4) / .2).astype(int).clip(0, 33), minlength=34) > 0; o = 17; lo = hi = o
            while lo > 0 and H[max(0, lo - 2):lo].any(): lo -= 1
            while hi < 33 and H[hi + 1:hi + 3].any(): hi += 1
            z = np.abs(u) < 1.2; W = np.ptp(np.percentile(v[z & (abs(v) < 1.35)], [2, 98])) if (z & (abs(v) < 1.35)).sum() > 6 else 9; L_ = (hi - lo) * .2; sc = -abs(L_ - 4.3) - 1.5 * abs(W - 1.8)
            if best is None or sc > best[0]: best = (sc, e, L_, W, x + np.cos(e) * ((lo + hi) / 2 - 17 + .5) * .2, y + np.sin(e) * ((lo + hi) / 2 - 17 + .5) * .2)
        _, a, L_, W, cx, cy = best
        if not (3.0 < L_ < 6.8 and 1.35 < W < 2.65) or hm < 1.2 or not inn(cx, cy): continue
        if any(np.hypot(q[0] - cx, q[1] - cy) < 1.7 for q in out['car']): continue
        a %= np.pi; mv = 0
        if wall(cx, cy) < W / 2 + .1: continue
        d = P[j, :2] - (cx, cy); u, v = d @ (np.cos(a), np.sin(a)), d @ (-np.sin(a), np.cos(a)); k = (abs(u) < L_ / 2) & (abs(v) < W / 2) & (h[j] > .45); cov = len(np.unique(np.floor(np.c_[u[k], v[k]] / .25), axis=0)) * .0625 / (L_ * W)      # 上から見て、すき間なく埋まっているか
        if cov < COV: continue
        rd = RT.query((cx, cy)) if RT is not None else (99, 0); ok = rd[0] < (RD[rd[1], 3] or 4) / 2 + 3.3 and RD[rd[1], 4] > 0 if RT is not None else False
        if not ok and not any(q.contains(shapely.geometry.Point(cx, cy)) for q in LOT): continue
        if RT is not None:
            d, i = RT.query((cx, cy)); da = abs((RD[i, 2] - a + np.pi / 2) % np.pi - np.pi / 2); rw = RD[i, 3] or 5; mv = int(d < min(.30 * rw, 2.6) and da < .3 and rw > 3.4)
        q = col(cx, cy, a, L_ * .8, 1.3); br = q.sum(1); q = np.median(q[br >= np.percentile(br, 45)], 0); out['car'].append([round(cx, 2), round(cy, 2), round(gz1(cx, cy), 2), round(float(np.degrees(a)), 1), round(min(L_, 5.9), 2), round(float(np.clip(W, 1.55, 2.15)), 2), round(float(hm), 2), [int(v) for v in q], mv])
    # 2 つの日の車を合わせる: 5cm 写真（vehicles.py が見つけた車）と LiDAR（木の下の車も見える）。印 1 = 写真（弱い） 4 = 写真（確か） 2 = LiDAR 3 = 両方。撮影車が通った所は走る車線なので、置かない
    import tracks as TK; LC = [(*c, 2) for c in out['car']]; PC = []; out['car'] = []; CX = osm(); CX = CX[CX[:, 2] == KIND.index('crossing')]; CX = cKDTree(CX[:, :2]) if len(CX) else None; ZB = zebras()
    import vehicles as VH; pc = TR.ortho('pcrs', X, Y, m, .125); colp = lambda x, y, a, l, w: pc[tuple(np.clip(q, 0, pc.shape[0] - 1) for q in (lambda u, v: (((Y + 250 + m - (y + u * np.sin(a) + v * np.cos(a))) / .125).astype(int), ((x + u * np.cos(a) - v * np.sin(a) - X + m) / .125).astype(int)))(*[q.ravel() for q in np.meshgrid(np.linspace(-l / 2, l / 2, 34), np.linspace(-w / 2, w / 2, 10))]))].astype(np.float32)[:, ::-1]
    for cx, cy, a, l, w, sc, big in VH.get(X, Y):
        if sc < .25 or not 2.3 < l < 8.6 or not 1.2 < w < 3.2 or not inn(cx, cy) or wall(cx, cy) < .35: continue        # 屋根の上・バスなどは置かない
        a = np.radians(a); l, w = max(l, 3.9) if l < 5.2 else l, float(np.clip(w, 1.65, 2.2)); d, i = RT.query((cx, cy)) if RT is not None else (99, 0); da = abs((RD[i, 2] - a + np.pi / 2) % np.pi - np.pi / 2) if RT is not None else 9; rw = RD[i, 3] or 5 if RT is not None else 5; k = np.array(T.query_ball_point((cx, cy), 1.4), int); t = h[k][(h[k] > .9) & (h[k] < 2.6)]; hm = float(np.percentile(t, 92)) if len(t) > 25 else 0; q = colp(cx, cy, a, min(l, 5.) * .8, 1.2); br = q.sum(1); q = np.median(q[br >= np.percentile(br, 40)], 0)
        PC.append((round(cx, 2), round(cy, 2), round(gz1(cx, cy), 2), round(float(np.degrees(a)), 1), round(float(l), 2), round(w, 2), round(hm, 2), [int(v) for v in q], int(d < min(.30 * rw, 2.6) and da < .3 and rw > 3.4), 4 if sc > .42 else 1))
    def paint(c):
        """車の色: 写真の色を、まわりの路面の明るさと色みで割って、日なたの色に直す。写っていない・木の下なら、フランスの街でふつうの割合で選ぶ"""
        f = col if c[9] == 2 else colp; x, y, a, w = c[0], c[1], np.radians(c[3]), c[5]; g_ = [f(x - k * np.sin(a), y + k * np.cos(a), a, c[4] * .7, .5) for k in (-w / 2 - .9, w / 2 + .9)]; r_ = np.maximum(np.median(np.concatenate(g_), 0), 4); g_ = [np.median(v, 0) for v in g_]; m_ = max(8., float(max(v.mean() for v in g_)))
        e = float(np.clip(112 / m_, .85, 4.)) * (np.clip(r_.mean() / r_, .7, 1.45) if r_[2] > r_[0] else 1); P_ = f(x, y, a, min(c[4], 5.) * .84, 1.3) * e; mx = P_.max(1); sa = (mx - P_.min(1)) / np.maximum(mx, 1); hot = (sa > .36) & (mx > 48); br = P_.sum(1); q = np.median(P_[br >= np.percentile(br, 42)], 0); b = min((v * e for v in g_), key=lambda v: abs(v - q).mean())      # e: 影の中は、青い空の光の色みも除く
        if c[9] != 2 or abs(q - b).mean() > 17 and q[1] < 1.05 * max(q[0], q[2]) and not tile(*q):
            if hot.mean() > .28 and (P_[hot].argmax(1) == np.bincount(P_[hot].argmax(1), minlength=3).argmax()).mean() > .8: return [int(z) for z in np.clip(np.median(P_[hot], 0) * .92, 0, 250)]       # 赤・青などの車
            q = q.mean() + (q - q.mean()) * .4; v = max(1., float(q.mean())); return [int(z) for z in np.clip(q * ((v / 108) ** .55 if v < 108 else (min(240., v + (v - 150) * .55) if v > 150 else v) / v), 0, 250)]      # 黒い車は、屋根に空が映って灰色に写る
        k = (int(round(x * 7)) * 73856093 ^ int(round(y * 7)) * 19349663) % 1000 / 1000; t = (k * 997) % 1 * 14 - 7
        for f, v in ((.24, (222, 223, 225)), (.40, (166, 169, 173)), (.62, (104, 107, 111)), (.84, (42, 43, 46)), (.92, (44, 60, 92)), (.97, (138, 38, 34)), (1.01, (141, 127, 108))):
            if k < f: return [int(np.clip(z + t, 0, 255)) for z in v]
    rc = lambda c: shapely.affinity.translate(shapely.affinity.rotate(shapely.geometry.box(-c[4] / 2, -c[5] / 2, c[4] / 2, c[5] / 2), c[3], origin=(0, 0)), c[0], c[1]); GO = []
    for c in PC + LC:
        q = rc(c); hit = [g for g in GO if abs(g[1][0] - c[0]) < 7 and abs(g[1][1] - c[1]) < 7 and g[0].intersection(q).area > .06 * min(g[0].area, q.area)]
        if hit:
            for u_ in hit:
                if c[9] == 2 and u_[1][9] != 2 and min(abs(u_[1][3] - c[3]) % 180, 180 - abs(u_[1][3] - c[3]) % 180) < 16: u_[1][9] = 3       # 別の日にも同じ所に車
            continue
        if TK.hits(*c[:2], *c[3:6]) or CX is not None and CX.query(c[:2])[0] < 2.6 or len(ZB.query(q, predicate='intersects')): continue
        c = list(c); c[7] = paint(c); c[8] = 0 if TK.beside(*c[:2], c[3]) is not None else c[8]; GO.append((q, c))
    for _, c in GO:                                                                           # 前の向き。前後の車輪の下の高さ → 車の高さと傾き
        t_ = TK.front(*c[:2], c[3]); v_ = np.random.default_rng(int(c[0] * 10) * 7919 + int(c[1] * 10)).random(); c[3] = round((c[3] + (180 if t_ < 0 and v_ < .9 or t_ > 0 and v_ > .9 or t_ == 0 and v_ < .5 else 0)) % 360, 1); a_ = np.radians(c[3]); ux, uy = np.cos(a_), np.sin(a_); hl, hw = c[4] * .30, c[5] * .38
        W4 = [float(np.mean(gz(np.r_[c[0] + s_ * hl * ux - hw * uy, c[0] + s_ * hl * ux + hw * uy], np.r_[c[1] + s_ * hl * uy + hw * ux, c[1] + s_ * hl * uy - hw * ux]))) for s_ in (1, -1)]; c[2] = round(sum(W4) / 2, 2); c.append(round(float(np.clip((W4[0] - W4[1]) / (2 * hl), -.16, .16)), 3))
    out['car'] = [c for _, c in GO]
    cars = np.float64([[c[0], c[1]] for c in out['car']] or [[-1e9, -1e9]]); CT = cKDTree(cars)
    old, oldw = shapely.prepared.prep(OLD), shapely.prepared.prep(OLDW); onb = lambda x, y: bg.max() > 0 and bool((bg[max(0, int((Y + 252 + m - y) / .25) - 6):int((Y + 252 + m - y) / .25) + 7, max(0, int((x - X + m + 2) / .25) - 6):int((x - X + m + 2) / .25) + 7] > 0).mean() > .3)
    # ---- 布の色: 2 つの航空写真のうち、布が写っている方（まわりの地面と色のちがう方）から。どちらにも写っていなければ、よくある色
    pc_ = TR.ortho('pcrs', X, Y, m, .2)
    def cloth(x, y, a, l, w, out_=None):
        B_ = []
        for im in (pc_, hr):
            pk = lambda cx, cy, L_, W_: im[tuple(np.clip(q, 0, im.shape[0] - 1) for q in (lambda u, v: (((Y + 250 + m - (cy + u * np.sin(a) + v * np.cos(a))) / .2).astype(int), ((cx + u * np.cos(a) - v * np.sin(a) - X + m) / .2).astype(int)))(*[q.ravel() for q in np.meshgrid(np.linspace(-L_ / 2, L_ / 2, 16), np.linspace(-W_ / 2, W_ / 2, 10))]))].astype(np.float32)[:, ::-1]
            q = pk(x, y, l * .8, w * .75); br = q.sum(1); c_ = np.median(q[br >= np.percentile(br, 40)], 0); D_ = []
            for r_ in ((out_,) if out_ is not None else np.arange(0, 6.2, np.pi / 2) + a): R_ = pk(x + np.cos(r_) * (max(l, w) / 2 + .9), y + np.sin(r_) * (max(l, w) / 2 + .9), 1., 1.); D_.append(np.median(R_, 0))
            t_ = lambda v: np.r_[v.mean() * .55, (v - v.mean()) * 1.6]; B_.append((float(np.median([np.linalg.norm(t_(c_) - t_(d_)) for d_ in D_])), c_))
        dd, c_ = max(B_, key=lambda b: b[0])
        if dd < 13: c_ = np.array([(203, 188, 160), (216, 212, 204), (196, 180, 150), (208, 200, 186), (122, 34, 36), (40, 50, 82), (98, 98, 101), (44, 44, 46)][int(abs(np.sin(x * 12.9898 + y * 78.233)) * 43758.5453 % 1 * 8)], float)
        return [int(v) for v in np.clip(c_, 0, 255)]
    # ---- 日よけのうち、車（バンやバス）でないもの
    PA, out['para'] = out['para'], []
    for x, y, l, w, a, hm, q, low in PA:
        if not inn(x, y) or CT.query((x, y))[0] < 1.5: continue
        t_ = np.arange(0, 2 * np.pi, .4); zc_ = gz(x + np.r_[0, np.cos(t_)] * .8, y + np.r_[0, np.sin(t_)] * .8); zr_ = np.stack([gz(x + r_ * np.cos(t_), y + r_ * np.sin(t_)) for r_ in (3.5, 5.)])
        if np.percentile(zr_, 75) - np.median(zc_) > .7 or np.ptp(zc_) > .55: continue            # 地下駐車場へ下りる坂の中や、段の上には日よけを置かない
        c = cloth(x, y, a, l, w); out['para'].append([round(x, 2), round(y, 2), round(gz1(x, y), 2), round(float(np.degrees(a)), 1), round(l, 2), round(w, 2), round(float(hm), 2), [int(v) for v in c]])
    for x, y, a, l, w, hw, dr_ in AW:                                                         # 壁の日よけ: a = 壁から外へ向かう向き、9 番目 = 前の端が下がる高さ
        mx_, my_ = x + np.cos(a) * w * .5, y + np.sin(a) * w * .5
        if not inn(x, y) or CT.query((mx_, my_))[0] < 1.3: continue
        out['para'].append([round(x, 2), round(y, 2), round(gz1(mx_, my_), 2), round(float(np.degrees(a)), 1), round(l, 2), round(w, 2), round(hw, 2), cloth(mx_, my_, a + np.pi / 2, l, w, a), round(dr_, 2)])
    # ---- 街灯: 市の位置 + LiDAR の柱と先端
    # まず 360° 写真で見つけた柱（poles.py）と対応づける。写真に写るはずの所に柱がなければ、置かない（地面の灯・壁の灯・古いデータ）
    import poles as PO
    K = lamps(); K = K[(abs(K[:, 0] - X - 125) < 131) & (abs(K[:, 1] - Y - 125) < 131)]; Q_ = PO.load(X, Y); MT = PO.match(K - [E0, N0], Q_); done = []; KT = cKDTree(K) if len(K) else None; PM = {}
    for (x, y), k in zip(K, MT):
        if k >= 0: PM.setdefault(int(k), []).append((x, y))
    import lanterns as LA; LN = LA.load(X, Y) or []; LNT = cKDTree(np.float64([o_['k'] for o_ in LN])) if LN else None; LU = shapely.STRtree([shapely.make_valid(shapely.Polygon(p)) for p in PO.foot(X, Y)])
    for (x, y), k in zip(K, MT):
        if k >= 0 or not inn(x, y): continue
        o_ = LN[LNT.query((x, y))[1]] if LNT is not None and LNT.query((x, y))[0] < .06 else None
        if o_ and o_['p']:                                                                  # 写真で見つけた壁の灯（lanterns.py）: いちばん近い壁から腕をのばす
            q_ = shapely.Point(o_['p'][0] + E0, o_['p'][1] + N0); f_ = LU.geometries[LU.nearest(q_)]; b_ = shapely.ops.nearest_points(f_.boundary, q_)[0]; e_ = np.float64([q_.x - b_.x, q_.y - b_.y]); r_ = np.hypot(*e_); r_, e_ = (r_, e_ / r_) if r_ > .12 and not f_.contains(q_) else (.6, -e_ / max(r_, .01)); z_ = gz1(b_.x + e_[0] * .8, b_.y + e_[1] * .8)
            if r_ < 2.8 and 2.2 < o_['p'][2] + H0 - z_ < 11 and not any(q[6] == 1 and np.hypot(q[0] + q[4] * np.cos(np.radians(q[7])) - q_.x, q[1] + q[4] * np.sin(np.radians(q[7])) - q_.y) < 1.2 for q in out['lamp']): out['lamp'].append([round(b_.x, 2), round(b_.y, 2), round(z_, 2), round(o_['p'][2] + H0 - z_ + .13, 2), round(float(np.clip(r_, .4, 1.6)), 2), 0, 1, round(float(np.degrees(np.arctan2(e_[1], e_[0]))), 1)]); done.append((x, y))
            continue
        if o_ and o_['v'] >= 2: continue                                                     # 2 枚以上の写真に写るはずなのに、灯がない（建物を照らす灯・地面の灯・古いデータ）
        nv = V.nview(x - E0, y - N0, gz1(x, y) - H0) if V is not None else 0; spot = len(KT.query_ball_point((x, y), 7.)) >= 3
        if done and min(np.hypot(q[0] - x, q[1] - y) for q in done) < .8: continue
        done.append((x, y)); z = gz1(x, y); w = 50. if onb(x, y) else lwall(x, y, z); j = np.array(T.query_ball_point((x, y), 2.6), int) if T else np.array([], int); j = j[(h[j] > 2.6) & (h[j] < 14)]
        # 柱があるか: 足元から 4 m までの細い点の列。なければ壁付け（腕の長さ = 壁からの距離）
        f = np.array(T.query_ball_point((x, y), 2.2), int) if T else np.array([], int); f = f[(h[f] > .5) & (h[f] < 4.2)]; pole = None
        if len(f):
            for k in range(len(f)):
                q = f[np.hypot(P[f, 0] - P[f[k], 0], P[f, 1] - P[f[k], 1]) < .3]; nz = len(np.unique((h[q] / .45).astype(int))); wd = np.hypot(P[f, 0] - P[f[k], 0], P[f, 1] - P[f[k], 1]); ring = ((wd > .45) & (wd < .9)).sum(); sc = nz - .35 * ring / max(len(q), 1) * nz - .5 * np.hypot(P[f[k], 0] - x, P[f[k], 1] - y)
                if nz >= 3 and (pole is None or sc > pole[0]): pole = (sc, *np.median(P[q, :2], 0))
            if pole and pole[0] < .8: pole = None
        if len(j) >= 3 and (pole or w > 4.5):
            if nv >= 2 or old.contains(shapely.Point(x, y)) and not CROS(x, y) and not (pole and w > 2.): continue      # 教会や建物を照らす灯を、柱にしない
            top = np.percentile(h[j], 96); hd = j[h[j] > top - .7]; c = np.median(P[hd, :2], 0); b = np.float64(pole[1:]) if pole else np.float64((x, y)); d = c - b; d = d if .35 < np.hypot(*d) < 3.2 else d * 0; out['lamp'].append([round(float(b[0]), 2), round(float(b[1]), 2), round(gz1(*b), 2), round(float(top), 2), round(float(d[0]), 2), round(float(d[1]), 2), 0, 0])
        elif w < 4.5:
            if not len(LU.geometries) or LU.query_nearest(shapely.Point(x, y), return_distance=True)[1][0] > 5.2 or any(q[6] == 1 and np.hypot(q[0] - x, q[1] - y) < 8.5 for q in out['lamp']): continue      # 建物の壁だけ（岸の石垣を照らす灯は除く）。写真で確かめられない灯は、つめて並べない
            r0, c0 = int((Y + 250 + m - y) / .25), int((x - X + m) / .25); iy, ix = np.gradient(cv2.GaussianBlur((dr if dr[int(np.clip(r0, 0, dr.shape[0] - 1)), int(np.clip(c0, 0, dr.shape[1] - 1))] < 4.6 else dw).astype(np.float32), (0, 0), 1.5)[max(0, r0 - 3):r0 + 4, max(0, c0 - 3):c0 + 4]); a = np.arctan2(-iy.mean(), ix.mean()); hh = float(np.clip(np.median(h[j]), 3.6, 8.)) if len(j) >= 3 else 5.2; ar = float(np.clip(w, .5, 2.2)); bx, by = x - np.cos(a) * w, y - np.sin(a) * w; out['lamp'].append([round(float(bx), 2), round(float(by), 2), round(z, 2), round(hh, 2), round(ar, 2), 0, 1, round(float(np.degrees(a)), 1)])
        elif nv < 2 and not spot: out['lamp'].append([round(x, 2), round(y, 2), round(z, 2), 5.0 if min(w, wall(x, y)) < 6 else 7.0, 0, 0, 0, 0])
    L0 = [q for q in out['lamp'] if q[6] == 0]; L1 = [q for q in out['lamp'] if q[6] == 1]; seen = set(); G = []
    for i, q in enumerate(L0):                                                               # 1 本の柱に灯がいくつも付いた物は、1 本にまとめる
        if i in seen: continue
        gr = [k for k, p in enumerate(L0) if k not in seen and np.hypot(p[0] - q[0], p[1] - q[1]) < 5.4]; e = np.float64([[L0[k][0] + L0[k][4], L0[k][1] + L0[k][5]] for k in gr]); c = np.median(e, 0); rr = np.hypot(*(e - c).T); gr = [k for k, v in zip(gr, rr) if v < 3.2]; rr = rr[rr < 3.2]
        if len(gr) >= 3 and i in gr: seen |= set(gr); f = np.mean([L0[k][:3] for k in gr], 0); G.append([round(f[0], 2), round(f[1], 2), round(f[2], 2), round(float(np.median([L0[k][3] for k in gr])), 2), 0, 0, 2 if len(gr) >= 4 and rr.min() > .4 and rr.std() < .35 * rr.mean() else 0, 0])
        else: seen.add(i); G.append(q)
    for q in G + L1:
        o_ = old.contains(shapely.Point(q[0], q[1]))
        if q[6] == 0:
            if np.hypot(q[4], q[5]) < .3 and RT is not None and q[3] > 5.6: d, i = RT.query(q[:2]); v = RD[i, :2] - q[:2]; v = v / max(d, .1) * .9 if d > .5 else v * 0; q[4], q[5] = round(float(v[0]), 2), round(float(v[1]), 2)      # 腕は車道の側へ
            q[6] = 3 if o_ and q[3] > 6.4 and CROS(*q[:2]) else PO.style(q[0] - E0, q[1] - N0, q[3], 1, 0) if q[3] >= 5.7 or not o_ else 4
            if q[6] == 3 and onb(*q[:2]) and np.hypot(q[0] - PONT_NEUF[0], q[1] - PONT_NEUF[1]) < 190: q[7] = 1; q[3] = max(q[3], 8.6) if q[3] < 11 else 9.
        elif q[6] == 1: q[6] = PO.wallstyle(q[0] - E0, q[1] - N0, 1 if oldw.contains(shapely.Point(q[0], q[1])) else 5)
    import signs as SI; MV = SI.moved(X, Y)
    out['lamp'] = G + L1; out['mast'] = []; out['item2'] = []; GW = {}
    import signals as SG; SI_ = SG.load(X, Y)
    for k, q in enumerate(Q_):                                                               # 写真で見つけた柱: 街灯・信号・標識
        p = MV.get((q['x'], q['y'])) or (q['x'], q['y']); x, y = p[0] + E0, p[1] + N0; z = gz1(x, y); H = q['H']; tn = PO.tone(q); ro = PO.role(q); nl = len(PM.get(k, []))
        if RT is not None: d, i = RT.query((x, y)); v = RD[i, :2] - (x, y); v = v / max(d, .1); t = RD[i, 2]; f = 1 if (v[0] * np.sin(t) - v[1] * np.cos(t)) < 0 else -1; az = (90 - np.degrees(t if f < 0 else t + np.pi)) % 360      # 右側通行: 道の右に立つ物は、来る車の方を向く
        else: v = np.array([1., 0]); az = 0
        sg = next((s for s in SI_ if np.hypot(s['x'] - q['x'], s['y'] - q['y']) < .15), None) if SI_ is not None else None
        if sg:                                                                               # 信号機（signals.py）: 柱と、車用・歩行者用の灯
            out['item2'] += SG.heads(sg, x, y, z, az, float(np.degrees(np.arctan2(-v[0], -v[1])) % 360))
            if not (nl and H >= 5.6): out['mast'].append([round(x, 2), round(y, 2), round(z, 2), SG.top(sg, H), tn]); continue
        if nl and (ro == 'pole' or H >= 5.6):
            gw = (0., 0., 0)
            if H < 5.7 and V is not None and V.on: gw = V.girth(q['x'], q['y'], z - H0)
            if H < 5.7 and (nl >= 2 or H >= 5.) and (gw[2] == 0 or gw[1] >= .2): H = 8.          # 腕に灯が 2 つ、または 5 m より上まで続く柱（葉にかくれて低く測られた高い柱）
            if H >= 5.7: H = max(H, 8.) if H < 7.2 else min(H, 11.)
            ty = PO.style(q['x'], q['y'], H, tn, gw[0]); H = min(H, 5.) if ty == 4 else H; out['lamp'].append([round(x, 2), round(y, 2), round(z, 2), round(H, 2), round(float(v[0]), 2), round(float(v[1]), 2), ty, nl, tn])
            if ty in (4, 10) and gw[2]: GW[(round(x, 2), round(y, 2))] = float(np.clip((gw[0] - .1) / .025, -2, 2))
        elif ro == 'light' and SI_ is None: out['item2'].append(['traffic_signals', round(x, 2), round(y, 2), round(z, 2), round(float(az))])
        else: out['mast'].append([round(x, 2), round(y, 2), round(z, 2), round(min(H, 9.), 2), tn])
    for sg in SI_ or []:                                                                     # 柱としては見つからず、灯そのものから見つけた信号機
        if not sg.get('new') or not (X <= sg['x'] + E0 < X + 250 and Y <= sg['y'] + N0 < Y + 250): continue
        x, y = sg['x'] + E0, sg['y'] + N0; z = gz1(x, y); az = 0; v = np.array([1., 0])
        if RT is not None: d, i = RT.query((x, y)); v = (RD[i, :2] - (x, y)) / max(d, .1); t = RD[i, 2]; f = 1 if (v[0] * np.sin(t) - v[1] * np.cos(t)) < 0 else -1; az = (90 - np.degrees(t if f < 0 else t + np.pi)) % 360
        nr = [m for m in out['mast'] + [q for q in out['lamp'] if q[6] != 1] if np.hypot(m[0] - x, m[1] - y) < .9]
        if nr: x, y, z = nr[0][:3]                                                           # すぐそばに柱があれば、その柱に付ける
        else: out['mast'].append([round(x, 2), round(y, 2), round(z, 2), SG.top(sg, sg['H']), 0])
        out['item2'] += SG.heads(sg, x, y, z, az, float(np.degrees(np.arctan2(-v[0], -v[1])) % 360))
    for q in SI.load(X, Y):                                                                  # 物体検出で見つけた標識（signdet.py）の柱
        if not q.get('new') or not q.get('mast') or q.get('at'): continue
        x, y = q['mast'][0] + E0, q['mast'][1] + N0
        if inn(x, y) and not any(np.hypot(m[0] - x, m[1] - y) < .6 for m in out['mast'] + [l for l in out['lamp'] if l[6] not in (1, 5)]): out['mast'].append([round(x, 2), round(y, 2), round(gz1(x, y), 2), round(min(q['mast'][2], 5.2), 2), 1])
    LW = [q for q in out['lamp'] if (q[0], q[1]) in GW and q[6] in (4, 10)]; ls = np.array([GW[(q[0], q[1])] for q in LW])      # 低い灯は、通りごとに同じ形: まわりの測った太さと合わせて決める
    for i_, q in enumerate(LW): dl = np.array([np.hypot(p[0] - q[0], p[1] - q[1]) + 99 * (abs(p[3] - q[3]) > .9) for p in LW]); wl = np.where(dl < 25, 1., np.where(dl < 50, .5, 0.)); wl[i_] = 0; q[6] = 4 if ls[i_] + (np.clip(ls, -1, 1) * wl).sum() > 0 else 10
    if V is not None: out['lamp'] = [q for q in out['lamp'] if len(q) > 8 or not any(np.hypot(q[0] - p[0], q[1] - p[1]) < 3. for p in out['lamp'] if len(p) > 8) or q[6] in (1, 5)]
    out['lamp'] = [q for q in out['lamp'] if q[6] >= 0]                                      # -1: 地面にうめこまれた灯の広場（アルフォンス・ジュルダン広場）
    PO.vote([q for q in out['lamp'] if len(q) > 8 and q[6] in (4, 10)])
    # ---- 車止め: 写真で見つけた杭（posts.py）。写真が使えない所は、LiDAR のごく小さく低い塊が列になっているもの
    C = []; import posts as PS; PH = os.path.exists(f'{OUT}/post/{X}_{Y}.json') and V is not None
    for c in label((h > .22) & (h < 1.6) & ~used, 0):
        q = P[c]; e = np.ptp(q[:, :2], axis=0).max(); hm = h[c].max(); x, y = np.median(q[:, :2], 0)
        if e > .42 or not .35 < hm < 1.35 or CT.query((x, y))[0] < 2.4 or wall(x, y) < .4: continue
        if (h[np.array(T.query_ball_point((x, y), .4))] > 1.45).any(): continue
        C.append((x, y, hm))
    # ---- 歩道の端の柵（barriers.py）。となりの升の分も、足を車止めと数えないために見る
    out['barr'] = []; BR = []; import barriers as BA
    for q in BA.load_all(X, Y):
        a, b = np.array(q[:2]) + (E0, N0), np.array(q[2:4]) + (E0, N0); m_ = (a + b) / 2; BR += [(*(a + (b - a) * v), .30) for v in (0, .33, .67, 1)]
        if inn(*m_): out['barr'].append([round(float(m_[0]), 2), round(float(m_[1]), 2), round(gz1(*m_), 2), round(float(np.degrees(np.arctan2(*(b - a)[::-1]))), 1), round(float(np.hypot(*(b - a))), 2), q[6]])
    if PH:
        import kerbs as KB; near = [(q['x'] + E0, q['y'] + N0, .55) for q in Q_] + [(q[0], q[1], .6) for q in out['lamp']] + BR
        for x, y, hh, tn in PS.pick(X, Y, KB.classes(X, Y), near, [(c[0], c[1], c[3], c[4], c[5]) for c in out['car']], C): out['post'].append([round(x, 2), round(y, 2), round(gz1(x, y), 2), hh, tn])
        fq = f'{OUT}/post/{X}_{Y}.json'; QL = PS.quilles(V, json.load(open(fq))) if V.on and os.path.exists(fq) else []      # 自転車道を仕切る、太くて白い杭
        if QL:
            tq = cKDTree(np.float64([q[:2] for q in QL]) + (E0, N0)); out['post'] = [q for q in out['post'] if tq.query(q[:2])[0] > .7]
            for q in QL:
                if inn(q[0] + E0, q[1] + N0): out['post'].append([round(q[0] + E0, 2), round(q[1] + N0, 2), round(gz1(q[0] + E0, q[1] + N0), 2), .75, 3.])
    if len(C) > 4:
        A = np.float64(C); t = cKDTree(A[:, :2]); good = {}
        for i in range(len(A)):
            for j in t.query_ball_point(A[i, :2], 2.9):
                v = A[j, :2] - A[i, :2]; d = np.hypot(*v)
                if d < 1.0: continue
                ch = [i, j]; miss = 0; p, q = A[j, :2], v
                while len(ch) < 40 and miss < 2:
                    e, k = t.query(p + q)
                    if e < .16 + .10 * miss and k not in ch: q = .7 * q + .3 * (A[k, :2] - p) / (miss + 1) if miss == 0 else q; p = A[k, :2]; ch.append(k); miss = 0
                    else: p = p + q; miss += 1; ch.append(-1)
                while ch[-1] == -1: ch.pop()
                n_ = sum(k >= 0 for k in ch)
                if n_ >= 5 and n_ / len(ch) > .74:
                    for q_, k in enumerate(ch):
                        if k >= 0: good[k] = max(good.get(k, 0), n_)
        for k in good:
            x, y, hm = A[k]
            if inn(x, y) and not PH: out['post'].append([round(x, 2), round(y, 2), round(gz1(x, y), 2), round(float(np.clip(max(hm, np.median(A[list(good), 2])), .7, 1.15)), 2)])
    # ---- ベンチなど
    K = osm(); K = K[(K[:, 0] >= X) & (K[:, 0] < X + 250) & (K[:, 1] >= Y) & (K[:, 1] < Y + 250)]
    for x, y, k, d in K:
        k = KIND[int(k)]
        if k in ('cafe', 'crossing', 'toilets', 'bus_stop'): continue                       # バス停は busstops.py で置く
        if k == 'traffic_signals' and (any(q[0] in ('feu', 'feup', 'traffic_signals') and np.hypot(q[1] - x, q[2] - y) < 14 for q in out['item2']) or V is not None and V.nview(x - E0, y - N0, gz1(x, y) - H0) >= 2): continue      # 写真で見つけた信号を使う
        w = wall(x, y); a = d
        if a < 0 and RT is not None: q, i = RT.query((x, y)); t = np.arctan2(RD[i, 1] - y, RD[i, 0] - x); a = (90 - np.degrees(RD[i, 2] + (np.pi / 2 if np.sin(t - RD[i, 2]) > 0 else -np.pi / 2))) % 360
        if k == 'traffic_signals': a = (a + 90) % 360
        out['item'].append([k, round(x, 2), round(y, 2), round(gz1(x, y), 2), round(float(a))])
    out['item'] += out.pop('item2')
    # ---- 公衆トイレと広告柱: 市の位置のまわりの LiDAR に、平らな屋根のかたまりがある時だけ置く
    K = kiosks(); K = K[(abs(K[:, 0] - X - 125) < 132) & (abs(K[:, 1] - Y - 125) < 132)]; kd = []
    for x, y, k in K:
        k = int(k); Pk = P0[(abs(P0[:, 0] - x) < 6) & (abs(P0[:, 1] - y) < 6)]; got = None
        if len(Pk) < 10: continue
        hk = Pk[:, 2] - np.median(gz(Pk[:, 0], Pk[:, 1])); fp_ = fm[np.clip(((Y + 250 + m - Pk[:, 1]) / .25).astype(int), 0, fm.shape[0] - 1), np.clip(((Pk[:, 0] - X + m) / .25).astype(int), 0, fm.shape[1] - 1)]; j = np.flatnonzero(~fp_)
        for kk, a, b, l0, l1, w0, w1 in ((1, 3.7, 5.1, 2.9, 4.9, 2.7, 4.7), (0, 2.2, 3.0, 1.9, 4.6, 1.3, 3.1)):
            if k in (1, 3) and kk == 0 or k == 2 and kk == 1: continue
            q = j[(hk[j] > a) & (hk[j] < b)]
            if len(q) < 10: continue
            n_, lb = cv2.connectedComponents(cv2.dilate(np.uint8(np.histogram2d(Pk[q, 1] - y, Pk[q, 0] - x, bins=np.linspace(-6, 6, 49))[0] > 0), np.ones((3, 3), np.uint8))); li = lb[np.clip(((Pk[q, 1] - y + 6) * 4).astype(int), 0, 47), np.clip(((Pk[q, 0] - x + 6) * 4).astype(int), 0, 47)]
            for c in range(1, n_):
                e = q[li == c]
                if len(e) < 10: continue
                zt = np.median(hk[e]); e = e[abs(hk[e] - zt) < .22]; cx, cy, l, w, an = rect(Pk[e, :2]); up = (np.hypot(Pk[j, 0] - cx, Pk[j, 1] - cy) < .8) & (hk[j] > zt + .3) & (hk[j] < zt + 1.6); d = np.hypot(cx - x, cy - y)
                if l0 < l < l1 and w0 < w < w1 and (kk == 0 or up.sum() < .5 * len(e)) and (got is None or d < got[0]): got = (d, kk, cx, cy, an, zt)
            if got: break
        if got is None or not inn(got[2], got[3]) or any(np.hypot(got[2] - a, got[3] - b) < 4 for a, b in kd): continue
        d, kk, cx, cy, an, zt = got; kd.append((cx, cy)); a = np.degrees(an)
        if RT is not None: d_, i = RT.query((cx, cy)); a = a + (90 if np.sin(np.arctan2(RD[i, 1] - cy, RD[i, 0] - cx) - an) > 0 else -90)      # 入り口の面は、近い道の側
        out['item'].append([('toilets', 'morris', 'vespa')[2 if k == 2 else kk], round(float(cx), 2), round(float(cy), 2), round(gz1(cx, cy), 2), round(float(90 - a) % 360)])
    # ---- アルザス・ロレーヌ通りの 2 本組の街灯（twinmast.json: 点群で測った足元と、灯の向き）
    global TWIN
    if TWIN is None: TWIN = np.float64(json.load(open(os.path.dirname(os.path.abspath(__file__)) + '/twinmast.json')))
    for x, y, a in TWIN + [E0, N0, 0]:
        d2 = lambda q, i=0: np.hypot(q[i] - x, q[i + 1] - y)
        if not (X - 4 < x < X + 254 and Y - 4 < y < Y + 254): continue
        out['lamp'] = [q for q in out['lamp'] if d2(q) > (3.6 if q[6] in (1, 5) else 2.4)]; out['mast'] = [q for q in out['mast'] if d2(q) > 1.8]; out['post'] = [q for q in out['post'] if d2(q) > 1.5]; out['item'] = [q for q in out['item'] if q[0] != 'waste_basket' or d2(q, 1) > 1.6]
        if inn(x, y): out['lamp'].append([round(x, 2), round(y, 2), round(gz1(x, y), 2), 9.03, round(math.cos(math.radians(a)), 3), round(math.sin(math.radians(a)), 3), 11, 2, 1])
    # ---- 止めてある二輪（bikes.py: 写真で見つけた列 + 市の公式の位置と台数）
    import bikes as BK
    def rdp(x, y, full=False):
        if RT is None: return (x, y - 9, 0.) if full else (x, y - 9)
        i = RT.query((x, y))[1]; return (RD[i, 0], RD[i, 1], RD[i, 2]) if full else (RD[i, 0], RD[i, 1])
    TW = BK.place(X, Y, V, P0, P0[:, 2] - gz(P0[:, 0], P0[:, 1]), lambda x, y: wall(x, y) > .12, rdp); tw = [q for q in TW if q[0] != 'arceau']
    for c in list(out['car']):                                                                   # 車と重なる所: 二輪が 2 台以上あれば車のほうがまちがい（写真 2 種で確かな車は残す）
        e = math.radians(c[3]); k = [q for q in tw if abs((q[1] - c[0]) * math.cos(e) + (q[2] - c[1]) * math.sin(e)) < c[4] / 2 + .3 and abs(-(q[1] - c[0]) * math.sin(e) + (q[2] - c[1]) * math.cos(e)) < c[5] / 2 + .3]
        if len(k) > 1 and c[9] != 3: out['car'].remove(c)
        elif k: TW = [q for q in TW if q not in k]
    if TW:
        TT = cKDTree(np.float64([q[1:3] for q in TW])); out['post'] = [q for q in out['post'] if TT.query(q[:2])[0] > .75]; near_ = lambda q, r: TT.query(q[1:3])[0] < r
    else: near_ = lambda q, r: False
    ph = lambda q: V is not None and np.hypot(V.C[:, 0] + E0 - q[1], V.C[:, 1] + N0 - q[2]).min() < 12; I_ = []
    for q in out['item']:
        if q[0] == 'bicycle_rental' or q[0] == 'bicycle_parking' and near_(q, 9): continue
        if q[0] == 'bicycle_parking' and ph(q):                                                  # 写真に自転車がない: 空いた柵だけ
            a = math.radians(q[4]); I_ += [['arceau', round(q[1] + math.cos(a) * t, 2), round(q[2] - math.sin(a) * t, 2), q[3], q[4]] for t in (-1.35, -.45, .45, 1.35) if wall(q[1] + math.cos(a) * t, q[2] - math.sin(a) * t) > .3]; continue
        I_.append(q)
    out['item'] = I_ + [[k, round(x, 2), round(y, 2), round(gz1(x, y), 2), round(d)] for k, x, y, d in TW if inn(x, y)]
    import busstops as BS; BS.place(X, Y, V, out, gz1, rdp, wall)
    import totems as TOT; TOT.place(X, Y, out, gz1, wall, TW)                                    # 貸し自転車の案内柱
    if X + 250 > 452 + E0 and X < 498 + E0:                                                     # 同じ通りの、丸いベンチと、植え込みの輪
        import alsace as AL
        J = json.load(open(f'{OUT}/tree/{X}_{Y}.json')) if os.path.exists(f'{OUT}/tree/{X}_{Y}.json') else []; ev = TR.evergreen([q[1] for q in J], [q[2] for q in J]) if J else []; L = [('seat', x, y) for x, y in AL.SEATS] + [('ring', x, y) for x, y in AL.rings([(q[1] - E0, q[2] - N0) for q, e in zip(J, ev) if e and q[0] != 7])]
        for k, x, y in L:
            if inn(x + E0, y + N0): a = np.arange(0, 6.28, .4); z = np.median([gz1(x + E0 + 2.1 * math.cos(v), y + N0 + 2.1 * math.sin(v)) for v in a]); out['item'].append([k, round(x + E0, 2), round(y + N0, 2), round(float(z), 2), 0]); out['post'] = [q for q in out['post'] if np.hypot(q[0] - x - E0, q[1] - y - N0) > 1.7]; out['item'] = [q for q in out['item'] if q[0] in ('seat', 'ring') or np.hypot(q[1] - x - E0, q[2] - y - N0) > 1.3]
    return out

def ground(X, Y, m=12):
    """道の面の標高、橋の上は床（L93 の位置から）"""
    g = F.fill_nan(ras_window('top', X - m, Y - m, X + 250 + m, Y + 250 + m)).astype(np.float32); return lambda x, y: float(map_coordinates(g, [[(Y + 250 + m - y) / .5 - .5], [(x - X + m) / .5 - .5]], order=1, mode='nearest')[0])

def run(a):
    X, Y = a; p = f'{OUT}/prop/{X}_{Y}.json'
    if os.path.exists(p): return a, 0
    import votes, facades_run as FR, kerbs as KB, barriers as BA, capitole as CAP, zebra as ZB; t = time.time(); ZB.job((X, Y)); BA.safe((X, Y)); V = votes.Votes(X, Y, FR.charts_of(X, Y)[0]); V = V if V.on else None; o = cell(X, Y, V); o = votes.check(X, Y, o, KB.classes(X, Y)); o['bole'] = votes.boles(X, Y, V); import parked as PK; tf = f'{OUT}/tree/{X}_{Y}.json'; PK.add(X, Y, o, ground(X, Y), json.load(open(tf)) if os.path.exists(tf) else (), True); import things as TG; o = CAP.props(TG.apply(X, Y, o, V, ground(X, Y)), X, Y); import rivers as RV; o = RV.props(X, Y, o); import tramway as TW; o = TW.apply(X, Y, o); json.dump(o, open(p + '.tmp', 'w'), separators=(',', ':')); os.replace(p + '.tmp', p); return a, {k: len(v) for k, v in o.items()}, round(time.time() - t, 1)

if __name__ == '__main__':
    from multiprocessing import Pool
    os.makedirs(OUT + '/prop', exist_ok=True); lamps(); osm(); roads(); L = [tuple(map(int, a.split(','))) for a in sys.argv[2:]]
    with Pool(int(sys.argv[1])) as p:
        for r in p.imap_unordered(run, L): print(*r, flush=True)
