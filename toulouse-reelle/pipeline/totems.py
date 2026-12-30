"""貸し自転車（VélÔToulouse）の案内柱: 濃い灰色の太い柱（幅 50 cm、奥行き 30 cm、高さ 2.2 m）に、だいだい色の帽子。360° 写真の中の「だいだい色で、すぐ下が濃い灰色」の所を、何枚もの写真の向きの交わりで見つける。
使い方: python3 totems.py build <半径 m> → totem.json : [[x, y（原点から m）, 正面の向き（度・方位）, 写真の数, 駅の番号], …]。見つからない駅は、点の数 0 で公開データの位置"""
import sys, os, json, math, numpy as np, cv2
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import *
import busstops as BS
RAW = globals().get("RAW") or os.path.join(WORK, "raw")
HERE = os.path.dirname(os.path.abspath(__file__)); HC, ZC, WB = .30, 2.05, .50                       # 帽子の高さ、まん中の高さ、柱の幅

def stations():
    J = json.load(open(f'{RAW}/vec/city_velotoulouse-localisation-et-caracteristique-des-stations.json')); O = []
    for q in J['features'] if isinstance(J, dict) else J: x, y = to_l93(*q['geometry']['coordinates']); O.append((float(x) - E0, float(y) - N0, int(q['properties']['station_id'])))
    return O

def caps(i, z):
    """写真 i の中の、だいだい色の帽子 → [(x, y, 向き, 距離, 帽子の高さ px, 点, 横 / たて)]。大きさ（帽子の高さ 30 cm）から距離を出す。まわり 360° を 4 枚に分けて見る"""
    return [q for k in range(4) for q in _caps(i, z, k * math.pi / 2 + .3)]

def _caps(i, z, th, half=8.6, D=8., n=900):
    import lanterns as LA
    P = BS._photos()[0]; xk = str(P['kind'][i]) == 'X'; ka, kb = .62, 92                                   # xk: 市の測量車の写真は、色が淡く、影も明るい
    I = BS._img(i); C = P['C'][i]
    if I is None: return []
    f = np.array([math.cos(th), math.sin(th), -.06]); f *= D / np.linalg.norm(f); im = LA.view(I, C, P['R'][i], C + f, half, n)[0]; B = im.astype(np.float32); v = cv2.cvtColor(im, cv2.COLOR_BGR2HSV).astype(np.int16); h, u, w = v[..., 0], v[..., 1], v[..., 2]; f = f / D; r = np.array([f[1], -f[0], 0.]); r /= np.linalg.norm(r); up = np.cross(r, f); fp = n / 2 / (half / D); o = []; G = B.mean(-1)
    for tv in (42, 60, 85, 120):
        for tu in ((80, 105, 140) if xk else (125, 170)):
            Y = (((h <= (16 if xk else 13)) | (h >= 177)) & (u > tu) & (w > tv)).astype(np.uint8); Y = cv2.morphologyEx(Y, cv2.MORPH_CLOSE, np.ones((3, 3), np.uint8)); k, lab, st, _ = cv2.connectedComponentsWithStats(Y, connectivity=4)
            for c in range(1, k):
                a, b, ww, hh, ar = st[c]
                if hh < 8 or ww < 8 or not .42 < hh / ww < 1.35 or ar < (.54 if xk else .62) * ww * hh or a < 4 or a + ww > n - 4 or b < 6: continue
                m = hh / HC; y0 = int(b + hh + .05 * m); y1 = int(min(n, y0 + 1.35 * m))
                if y1 - y0 < .9 * m: continue
                e = max(2, int(round(.15 * ww))); g = max(1, int(.04 * ww)); cap = B[b:b + hh, a:a + ww][Y[b:b + hh, a:a + ww] > 0].mean(0); L, R = B[y0:y1, a + g:a + g + e].mean(1), B[y0:y1, a + ww - g - e:a + ww - g].mean(1); ok = (lambda q: (q[:, 2] < .82 * cap[2]) & (np.abs(q[:, 2] - q[:, 0]) < .14 * q.max(1) + 5) & (q.max(1) < 142)) if xk else lambda q: (q.mean(1) < ka * cap.mean() + 14) & (q.max(1) < min(ka * cap[2] + 10, kb)) & (q[:, 2] < q[:, 0] * 1.35 + 9); el, er = ok(L), ok(R); share = float((el | er).mean()); bt = float((el & er).mean())
                nk = B[y0:int(y0 + .14 * m) + 1, a + g:a + ww - g].reshape(-1, 3).mean(0)              # 帽子のすぐ下は、横いっぱい濃い灰色
                if share < .55 or (not xk and nk.mean() > .70 * cap.mean() + 10) or nk[2] > (.86 if xk else .62) * cap[2] + 8 or nk[2] > nk[0] * (1.16 if xk else 1.4) + 9: continue
                lf, rt = B[b:b + hh, max(0, a - 2 - ww // 4):a - 2].reshape(-1, 3), B[b:b + hh, a + ww + 2:a + ww + 3 + ww // 4].reshape(-1, 3); org = lambda q: float((((q[:, 2] - q[:, 0]) > .72 * (cap[2] - cap[0])) & (q[:, 2] > .7 * cap[2])).mean()) if len(q) else 0.
                if org(lf) > .3 or org(rt) > .3: continue                                          # 横にも同じ色が続くなら、看板や壁
                q = G[y0:y1]; sd = [abs(np.log(q[:, max(0, a - ww // 3):a - 2] + 8) - np.log(np.minimum(L, R).mean(1)[:, None] + 8)).mean() if a > ww // 3 else 0, abs(np.log(q[:, a + ww + 2:a + ww + ww // 3] + 8) - np.log(np.minimum(L, R).mean(1)[:, None] + 8)).mean()]
                zc = fp * HC / hh; px, py = a + ww / 2 - n / 2, n / 2 - (b + hh / 2); g_ = C + f * zc + r * (px / fp * zc) + up * (py / fp * zc); d = float(np.hypot(*(g_ - C)[:2]))
                if not 1.4 < d < 27 or abs(g_[2] - z - ZC) > .45 + .07 * d: continue
                o.append((share + .5 * bt + .3 * min(max(sd), 1.) + ar / ww / hh * .4, (a, b, ww, hh), (float(g_[0]), float(g_[1]), math.atan2(g_[1] - C[1], g_[0] - C[0]), d, int(hh), round(share + .5 * bt, 2), round(ww / hh, 2), round(float(np.log(B[y0 + int(.25 * m):y0 + int(.95 * m), a + int(.3 * ww):a + int(.7 * ww) + 1].mean() + 8) - np.log(np.minimum(L, R)[int(.2 * m):int(.95 * m)].mean() + 8)), 2))))
    o.sort(key=lambda q: -q[0]); K = []
    for q in o:
        if all(min(q[1][0] + q[1][2], e[1][0] + e[1][2]) < max(q[1][0], e[1][0]) or min(q[1][1] + q[1][3], e[1][1] + e[1][3]) < max(q[1][1], e[1][1]) for e in K): K.append(q)
    return [q[2] for q in K]

def _poles(x, y, r):
    """poles.py が見つけた、高さ 1.9〜2.8 m の柱（弱いものも）"""
    X, Y = int((x + E0) // 250) * 250, int((y + N0) // 250) * 250; O = []
    for i in (-250, 0, 250):
        for j in (-250, 0, 250):
            f = f'{OUT}/pole/{X + i}_{Y + j}.json'
            if os.path.exists(f): O += [(q['x'], q['y']) for q in json.load(open(f)) if 1.9 <= q['H'] <= 2.8 and math.hypot(q['x'] - x, q['y'] - y) < r]
    return O

def facing(p, U, C):
    """正面（明るい地図の面）の向き: 幅とたての比（正面 1.67、横 1.0）と、まん中の明るさが合う向き → 度（方位）"""
    best = (-1e9, 0.)
    for a in range(0, 180, 5):                                                                   # 裏にも同じだ円の板があるので、180° の区別はしない
        s = 0.; f = np.array([math.sin(math.radians(a)), math.cos(math.radians(a))])
        for e in U: v = np.array([-math.cos(e[2]), -math.sin(e[2])]); c = float(f @ v); q = (.5 * abs(c) + .3 * math.sqrt(max(0, 1 - c * c))) / .3; s -= ((min(e[6], 1.8) - q) / .25) ** 2 * .5; s += (min(max(e[7], -.5), 1.) - .35) * 2.2 * (abs(c) - .45)
        if s > best[0]: best = (s, a)
    return best[1]

def find(x, y, R=26., nmax=14, dbg=False):
    P, D, _ = BS._photos(); C = P['C']; d = np.hypot(C[:, 0] - x, C[:, 1] - y); q = np.nonzero(P['use'] & (d < R))[0]; S = []; O = []; z = float(ground_at(x + E0, y + N0)[0]) - H0
    if not np.isfinite(z): z = float(np.median(C[q, 2])) - 2. if len(q) else 0.
    for i in q[np.argsort(abs(d[q] - 9.))]:
        dy = str(D['M'][D['idx'][P['ids'][i]]]['t'])[:10]
        if any(math.hypot(*(C[i, :2] - C[k, :2])) < 2.2 and dy == t for k, t in S): continue
        S.append((i, dy)); O += [(len(S), *g) for g in caps(i, z) if math.hypot(g[0] - x, g[1] - y) < 36]
        if len(S) >= nmax: break
    best = None
    for g in O:
        p = np.array(g[1:3]); use = {}
        for _ in range(3):
            A = np.zeros((2, 2)); v = np.zeros(2); use = {}
            for e in O:
                t = np.array([math.cos(e[3]), math.sin(e[3])]); m = np.array([-t[1], t[0]]); W = np.outer(t, t) / (.14 * e[4] + .6) ** 2 + np.outer(m, m) / (.8 + .014 * e[4]) ** 2; r = p - e[1:3]; ch = float(r @ W @ r)
                if ch < 7 and (e[0] not in use or ch < use[e[0]][0]): use[e[0]] = (ch, W, e)
            for ch, W, e in use.values(): A += W; v += W @ np.array(e[1:3])
            if not use: break
            p = np.linalg.solve(A, v)
        if use and math.hypot(p[0] - x, p[1] - y) < 34:
            k = (len(use) + .8 * float(np.mean([u[2][6] for u in use.values()])), p, use)
            if best is None or k[0] > best[0]: best = k
    if dbg: print('photos', len(S), 'caps', [(e[0], round(e[1], 1), round(e[2], 1), round(e[4], 1), e[5], e[6]) for e in O])
    if best is None: return None, len(S)
    U = [e[1:] for _, _, e in best[2].values()]; p = best[1]; q = _poles(p[0], p[1], 3.6); sn = None
    for w in q:                                                                                # 柱の記録が、見た向きの線の上にあれば、そこに合わせる
        v = [(np.array(w) - (g[0], g[1])) @ np.array([-math.sin(g[2]), math.cos(g[2])]) for g in U]; t = [abs(math.hypot(w[0] - C[i, 0], w[1] - C[i, 1]) - g[3]) / g[3] for i, g in zip([S[k - 1][0] for k in best[2]], U)]; m = max(map(abs, v)) + math.hypot(*(np.array(w) - p)) * .15
        if m < .8 + .25 * (len(U) > 2) and max(t) < .45 and (sn is None or m < sn[0]): sn = (m, w)
    if len(U) < 2 and (U[0][5] < .8 or U[0][3] > 15 or sn is None and (U[0][3] > 8.5 or U[0][5] < 1.05)): return None, len(S)
    if sn: p = np.array(sn[1])
    return [round(float(p[0]), 2), round(float(p[1]), 2), facing(p, U, C), len(U), int(sn is not None)], len(S)

_T = None
def table():
    global _T
    if _T is None: f = f'{HERE}/totem.json'; _T = json.load(open(f)) if os.path.exists(f) else []
    return _T

def place(X, Y, out, gz, free, TW):
    """案内柱を小物に加える。写真で見つからない駅は、貸し自転車の柱の列の、駅の位置に近い方のはしから 1.3 m 先に置く"""
    D = np.array([(q[1] - E0, q[2] - N0, math.radians(90 - q[3])) for q in TW if q[0] == 'dock']).reshape(-1, 3); n = 0; T = {q[5]: q for q in table()}
    for sx, sy, k in stations():
        t = T.get(k)
        if t and t[3]: x, y, a = t[0], t[1], t[2]
        else:
            q = D[np.hypot(D[:, 0] - sx, D[:, 1] - sy) < 26] if len(D) else D
            if len(q) < 4: continue
            m = np.median(np.c_[np.cos(q[:, 2]), np.sin(q[:, 2])], 0); u = np.array([-m[1], m[0]]); s_ = q[:, :2] @ u; i, j = int(s_.argmin()), int(s_.argmax()); E = [q[i, :2] - u * 1.35 - m * .25, q[j, :2] + u * 1.35 - m * .25]; E = [e for e in sorted(E, key=lambda e: math.hypot(e[0] - sx, e[1] - sy)) if free(e[0] + E0, e[1] + N0) > .7]
            if not E: continue
            x, y = float(E[0][0]), float(E[0][1]); a = math.degrees(math.atan2(u[0], u[1])) % 180
        if not (X <= x + E0 < X + 250 and Y <= y + N0 < Y + 250): continue
        for c, r in (('lamp', .8), ('mast', .8), ('post', .6)): out[c] = [q for q in out[c] if math.hypot(q[0] - E0 - x, q[1] - N0 - y) > r or c == 'lamp' and len(q) > 6 and q[6] == 1]
        out['item'] = [q for q in out['item'] if q[0] not in ('vending_machine', 'horo', 'horon', 'waste_basket', 'poster_box', 'street_cabinet') or math.hypot(q[1] - E0 - x, q[2] - N0 - y) > .9]
        out['item'].append(['vtot', round(x + E0, 2), round(y + N0, 2), round(float(gz(x + E0, y + N0)), 2), round(a, 1), 1., 1., 1.]); n += 1
    return n

def build(R):
    O = []; o_ = [q for q in stations() if math.hypot(q[0] + 114, q[1] - 52) < R]
    for n, (x, y, k) in enumerate(sorted(o_, key=lambda q: math.hypot(q[0] + 114, q[1] - 52))):
        r, m = find(x, y); O.append([*(r or [round(x, 2), round(y, 2), 0, 0, 0]), k]); print(n, len(o_), k, r, m, flush=True)
    f = f'{HERE}/totem.json'; json.dump(O, open(f + '.tmp', 'w'), separators=(',', ':')); os.replace(f + '.tmp', f); print(len(O), 'stations', sum(q[3] > 0 for q in O), 'found')

if __name__ == '__main__':
    if sys.argv[1] == 'test':
        for a in sys.argv[2:]: print(a, find(*map(float, a.split(',')), dbg=True))
    else: build(float(sys.argv[2]))
