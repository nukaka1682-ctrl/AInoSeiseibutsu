"""信号機: 交差点（OSM の信号・信号つき横断歩道、市の音の出る信号）のまわりの柱を 1 本ずつ、近くの写真で大きく切り出し、学習済みモデル（yoloe_model.py）で信号機が付いているかを確かめる。
点いている灯（赤・黄・緑）が見えた写真の側を正面とする。
使い方: python3 signals.py <並列> X,Y …   出力 $OUT/signal/X_Y.json: [dict(x, y（原点からの m）, z 地面, H 柱の高さ, az 車の信号の正面（方位の度、なければ null）, ped 歩行者の信号の正面, hit 写った写真の数, n 見た写真の数, s 点数, veh, pie 車用・歩行者用の箱の [点数, 数, 真ん中の高さ])]"""
import sys, os, json, math
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
for k in ('OMP_NUM_THREADS', 'OPENBLAS_NUM_THREADS'): os.environ.setdefault(k, '1')
import numpy as np, cv2
from common import *
import panolib as PL, facades as F, lanterns as LA, poles as PO
SD = OUT + '/signal'; WORDS = ('traffic light', 'street sign', 'traffic sign', 'sign', 'street light', 'lamp post', 'lantern', 'billboard', 'parking sign', 'light fixture')

def _nodes():
    J = json.load(open(RAW + '/vec/osm_poi.json'))['elements']; L = []
    for e in J:
        t = e.get('tags') or {}
        if 'lon' in e and (t.get('highway') == 'traffic_signals' or t.get('crossing') == 'traffic_signals' or t.get('crossing:signals') == 'yes'): L.append((e['lon'], e['lat']))
    for f in json.load(open(RAW + '/vec/city_carrefours-feux-sonores.json'))['features']:
        if f['geometry'] and f['geometry']['type'] == 'Point': L.append(tuple(f['geometry']['coordinates'][:2]))
    a = np.float64(L); x, y = to_l93(a[:, 0], a[:, 1]); return np.c_[x - E0, y - N0]
def nodes(): return kept('signodes.npy', _nodes)

def lit(im, b):
    """箱の中の、点いている灯の色 0/1/2/3 = なし/赤/黄/緑"""
    x0, y0, x1, y1 = [int(round(v)) for v in b]; c = im[max(0, y0):y1, max(0, x0):x1].astype(np.float32)
    if c.size < 60: return 0
    B, G, R = c[..., 0], c[..., 1], c[..., 2]; mx, mn = c.max(2), c.min(2); md = np.median(mx); k = (mx > max(125, md * 1.35)) & ((mx - mn) / np.maximum(mx, 1) > .36); t = [(k & (R > 1.5 * G) & (R > 1.3 * B)).sum(), (k & (R > 1.1 * G) & (R <= 1.5 * G) & (G > 1.5 * B)).sum(), (k & (G > 1.18 * R) & (G > .92 * B)).sum()]; n = c.shape[0] * c.shape[1]
    return 1 + int(np.argmax(t)) if .006 * n < max(t) < .3 * n and max(t) > 5 else 0

def propose(V, N, img, dbg=None):
    """地図にある信号の点のまわりを近くの写真で広く見わたし、信号機の箱の視線が 2 枚以上で交わる所 = 点群で見つからなかった柱の候補 → [(x, y, 灯の真ん中の高さ z, 写真の数, 点数)]"""
    left = [tuple(p) for p in N]; S = []
    while left:                                                                            # 点のかたまりごとに、散らばった写真を 9 枚まで
        c = np.array(left[0]); near = [p for p in left if math.hypot(p[0] - c[0], p[1] - c[1]) < 17]; left = [p for p in left if p not in near]; c = np.mean(near, 0); i = np.array(V.t.query_ball_point(c, 24.), int); n = 0
        for j in i[np.argsort(np.abs(np.hypot(*(V.C[i, :2] - c).T) - 8) + 2. * (V.kind[i] == 'Max'))] if len(i) else []:
            if n >= 9: break
            if j in S: n += 1
            elif all(np.hypot(*(V.C[j, :2] - V.C[k, :2])) > 2.8 for k in S): S.append(j); n += 1
    B = []; N = np.asarray(N)
    for j in S:
        I = img(j)
        if I is None: continue
        d = N - V.C[j, :2]; r = np.hypot(*d.T); d, r = d[r < 26], r[r < 26]; mine = []; a0 = math.atan2(*d[np.argmin(r)][::-1])
        for k in range(5):
            a = a0 + k * 2 * math.pi / 5; u = np.array([math.cos(a), math.sin(a)])
            if not ((r < 9) | (d @ u > .5 * r)).any(): continue
            p, ray, fl = LA.view(I, V.C[j], V.R[j], V.C[j] + 10 * np.array([*u, .16]), 9., 640)
            for u0, v0, u1, v1, s, w, ot in LA.detect(p, WORDS, .16, 'm'):
                if w != 'traffic light' or u0 < 2 or u1 > 638 or v1 - v0 < 9: continue
                q = ray((u0 + u1) / 2, (v0 + v1) / 2); ah = math.acos(np.clip(ray((u0 + u1) / 2, v0) @ ray((u0 + u1) / 2, v1), -1, 1))
                if not any(q @ m[2] > math.cos(.02) for m in mine): mine.append((j, V.C[j].astype(float), q, ah, s))
        B += mine
    if len(B) < 2: return []
    CC = np.array([b[1] for b in B]); RR = np.array([b[2] for b in B]); AH = np.array([b[3] for b in B]); SS = np.array([b[4] for b in B]); JJ = np.array([b[0] for b in B]); C = []; O = []; used = np.zeros(len(B), bool); T_ = None
    def supp(p, free=None):
        w = p - CC; t = (w * RR).sum(1); e = np.linalg.norm(w - t[:, None] * RR, axis=1); h = AH * t; k = np.nonzero((t > 1.5) & (t < 27) & (e < .22 + .012 * t) & (h > .28) & (h < 1.5) & (True if free is None else free))[0]; q = {}
        if len(k): m = np.median(h[k]); k = k[(h[k] / m > .6) & (h[k] / m < 1.65)]
        for i in k[np.argsort(-SS[k])]: q.setdefault(int(JJ[i]), int(i))
        return list(q.values())
    for a in range(len(B)):
        for b in range(a + 1, len(B)):
            if JJ[a] == JJ[b] or np.hypot(*(CC[a, :2] - CC[b, :2])) > 45: continue
            x = LA.cross(CC[a], RR[a], CC[b], RR[b])
            if x is None or x[1] > .45: continue
            g = min((np.hypot(*(CC[k, :2] - x[0][:2])), CC[k, 2]) for k in (a, b))[1] - 2.2
            if not 1.4 < x[0][2] - g < 5.6 or np.hypot(*(N - x[0][:2]).T).min() > 30: continue
            q = supp(x[0])
            if len(q) > 1: C.append((float(SS[q].sum()), x[0]))
    for _, p in sorted(C, key=lambda t: -t[0]):
        q = supp(p, ~used)
        if len(q) < 2: continue
        for _ in range(3):
            A = np.zeros((3, 3)); y = np.zeros(3)
            for k in q: E = (np.eye(3) - np.outer(RR[k], RR[k])) / np.linalg.norm(p - CC[k]) ** 2; A += E; y += E @ CC[k]
            p = np.linalg.solve(A, y)
        used[q] = True; O.append((*p, len(q), float(SS[q].mean())))
    if dbg is not None: dbg.append(('group', 'photos', len(S), 'boxes', len(B), 'found', [np.round(o, 2).tolist() for o in O]))
    return O

def cell(a, dbg=None):
    import votes, facades_run as FR
    X, Y = a; f = f'{SD}/{X}_{Y}.json'
    if os.path.exists(f) and dbg is None: return a, 'cached'
    os.makedirs(SD, exist_ok=True); N = nodes(); x0, y0 = X - E0, Y - N0; N = N[(N[:, 0] > x0 - 32) & (N[:, 0] < x0 + 282) & (N[:, 1] > y0 - 32) & (N[:, 1] < y0 + 282)]; O = []
    if len(N):
        Q = [q for q in PO.load(X, Y) if np.hypot(N[:, 0] - q['x'], N[:, 1] - q['y']).min() < 32 and max(q.get('H') or 0, q['h']) > 2.1 and max(q.get('H') or 0, q['h']) < 7.5]; P = F.poses(); M = PL.panos(); V = votes.Votes(X, Y, FR.charts_of(X, Y)[0]); im_ = {}
        if V is not None and V.on:                                                          # 点群で見つからなかった柱・信号の付いた高い街灯の柱
            def img(j):
                if j not in im_:
                    m = V.M['M'][V.M['idx'][V.id[j]]]; p = PL.ppath(m, 'hd'); p = p if os.path.exists(p) else PL.get_pano(m, 'sd'); im_[j] = cv2.imread(p) if p else None
                    while len(im_) > 1 and sum(q_.nbytes for q_ in im_.values() if q_ is not None) > 1.5e9: im_.pop(next(iter(im_)))      # 大きい写真は 1 枚 270 MB。古いものから手ばなす
                else: im_[j] = im_.pop(j)
                return im_[j]
            T_ = [q for q in PO.load(X, Y) if max(q.get('H') or 0, q['h']) >= 7.5]; E_ = []; NC = N[(N[:, 0] > x0 - 14) & (N[:, 0] < x0 + 264) & (N[:, 1] > y0 - 14) & (N[:, 1] < y0 + 264)]; G_ = lambda x, y: float(ground_at(np.array([x + E0]), np.array([y + N0]))[0] - H0)
            for x, y, z, k, s in propose(V, NC, img, dbg):
                if any(math.hypot(q['x'] - x, q['y'] - y) < 1. for q in Q) or not (x0 <= x < x0 + 250 and y0 <= y < y0 + 250): continue
                t = [q for q in T_ if math.hypot(q['x'] - x, q['y'] - y) < .7]
                if t: E_.append(dict(t[0], new=1)); continue
                g = G_(x, y)
                if 1.6 < z - g < 5.2: E_.append(dict(x=x, y=y, z=g, H=z - g + .5, h=z - g + .5, new=1))
            Q = Q + [q for k, q in enumerate(E_) if all(math.hypot(q['x'] - r['x'], q['y'] - r['y']) > 1.8 for r in E_[:k])]
        for q in Q if V is not None and V.on else []:
            x, y, z = q['x'], q['y'], q['z']; i = np.array(V.t.query_ball_point((x, y), 17.), int)
            if not len(i): continue
            d = np.hypot(*(V.C[i, :2] - (x, y)).T); i, d = i[d > 2.2], d[d > 2.2]
            if not len(i): continue
            v = ~V.scene.blocked(V.C[i], np.repeat(np.float64([[x, y, z + 3.]]), len(i), 0), eps=.8); i, d = i[v], d[v]; o = np.argsort(np.abs(d - 5.5) + 1.2 * (V.kind[i] == 'Max')); S = []; n = hit = 0; lt = 0.; mv, pv = np.zeros(2), np.zeros(2); sc, zc, vh, pd = [], [], [], []
            for j, e in zip(i[o], d[o]):
                b = math.atan2(V.C[j, 1] - y, V.C[j, 0] - x)
                if any(abs((b - q_ + math.pi) % (2 * math.pi) - math.pi) < .35 and abs(e - r_) < 5 for q_, r_ in S): continue
                S.append((b, e))
                if len(S) > 6: break
                I_ = img(j)
                if I_ is None: continue
                im, ray, fl = LA.view(I_, V.C[j], V.R[j], np.array([x, y, z + 2.75]), 1.45, 320); L = math.hypot(e, z + 2.75 - V.C[j, 2]); n += 1; got = 0
                for u0, v0, u1, v1, s, w, ot in LA.detect(im, WORDS, .10, 'm'):
                    if w != 'traffic light': continue
                    off, zz, hh, ww = ((u0 + u1) / 2 - 160) / fl * L, z + 2.75 - ((v0 + v1) / 2 - 160) / fl * L - z, (v1 - v0) / fl * L, (u1 - u0) / fl * L
                    if abs(off) > .62 or hh < .22 or hh > 1.7 or not 1.4 < zz < 5.: continue
                    ry = ray((u0 + u1) / 2, (v0 + v1) / 2); al = [(abs(ry[0] * (p_['y'] - V.C[j, 1]) - ry[1] * (p_['x'] - V.C[j, 0])) / math.hypot(ry[0], ry[1]) + .035 * r_ + (0 if r_ > 1 else 9), k_) for k_, p_ in enumerate(Q) for r_ in (math.hypot(p_['x'] - V.C[j, 0], p_['y'] - V.C[j, 1]),) if r_ < 19 and (p_['x'] - V.C[j, 0]) * ry[0] + (p_['y'] - V.C[j, 1]) * ry[1] > 0]
                    if al and Q[min(al)[1]] is not q: continue                                        # となりの柱に付いている信号
                    c = lit(im, (u0, v0, u1, v1)); got = max(got, s); sc.append(s); (vh if hh > .60 and zz > 2.5 else pd if .24 < hh < .60 and 1.7 < zz < 3.1 else []).append((s, zz)); t = np.array([math.cos(b), math.sin(b)]) * s
                    if c: lt = max(lt, s)
                    if c: (mv if hh > .55 or c == 2 else pv).__iadd__(t)
                    if dbg is not None: dbg.append((round(x, 1), round(y, 1), str(V.kind[j]), round(e, 1), 's %.2f' % s, 'off %.2f' % off, 'z %.2f' % zz, 'h %.2f' % hh, 'w %.2f' % ww, 'col', c))
                hit += got > .22
            az = lambda t: round(math.degrees(math.atan2(t[0], t[1])) % 360) if np.hypot(*t) > .2 else None
            if hit >= 3 or hit == 2 and (max(sc) > .45 or n <= 3) or hit == 1 and (n <= 2 and max(sc) > .3 or n <= 4 and max(sc) > .55 or lt > .5): O.append(dict(**(dict(new=1) if q.get('new') else {}), x=round(x, 2), y=round(y, 2), z=round(z, 2), H=round(max(q.get('H') or 0, q['h']), 2), az=az(mv), ped=az(pv), hit=hit, n=n, s=round(max(sc), 2), veh=[round(max(v[0] for v in vh), 2), len(vh), round(float(np.median([v[1] for v in vh])), 2)] if vh else None, pie=[round(max(v[0] for v in pd), 2), len(pd), round(float(np.median([v[1] for v in pd])), 2)] if pd else None))
    json.dump(O, open(f + '~', 'w')); os.replace(f + '~', f); return a, len(O)

# 写真で確かめて足す信号（local）: 2 本の柱が近くに並び、片方だけに信号が付いていた所
MORE = [dict(new=1, x=109.95, y=99.7, z=14.35, H=3.95, az=185, ped=None, hit=4, n=6, s=.7, veh=[.7, 5, 3.34], pie=None)]
def load(X, Y):
    f = f'{SD}/{X}_{Y}.json'
    if not os.path.exists(f): return None
    J = json.load(open(f)); return J + [dict(q) for q in MORE if X <= q['x'] + E0 < X + 250 and Y <= q['y'] + N0 < Y + 250 and all(math.hypot(q['x'] - a['x'], q['y'] - a['y']) > .5 for a in J)]

def heads(s, x, y, z, az, across):
    """信号 1 本分の灯 → 小物の一覧。az = 来る車の方、across = 道の向こうの方（どちらも、点いている灯が写っていない時に使う）"""
    o = []; v, p = s['veh'], s['pie']; car = v and v[0] > .22 or not p or s['az'] is not None and not (p and p[1] > 2 * (v[1] if v else 0))
    if car: o.append(['feu', round(x, 2), round(y, 2), round(z + (np.clip(v[2], 2.85, 3.7) - 3.1 if v else 0.), 2), round(s['az'] if s['az'] is not None else az)])
    if p and p[0] > .28 and (not car or p[1] >= 2 or s['ped'] is not None):
        d = s['ped'] if s['ped'] is not None else across
        if not car or abs((d - o[0][4] + 180) % 360 - 180) > 40: o.append(['feup', round(x, 2), round(y, 2), round(z + float(np.clip(p[2], 2.1, 2.9)) - 2.48, 2), round(d)])
    return o

def top(s, H):
    c = float(np.clip(s['veh'][2], 2.85, 3.7)) + .5 if s['veh'] else float(np.clip(s['pie'][2], 2.1, 2.9)) + .36 if s['pie'] else 3.6
    return round(float(H) if c - .1 < H < c + .9 else c, 2)

def safe(a):
    try: return cell(a)
    except Exception: import traceback; traceback.print_exc(); return a, None

if __name__ == '__main__':
    from multiprocessing import Pool
    L = [tuple(map(int, s.split(','))) for s in sys.argv[2:]]; F.poses(); nodes()
    with Pool(int(sys.argv[1]), maxtasksperchild=8) as p:
        for r in p.imap_unordered(safe, L): print(*r, flush=True)
