"""貸し自転車（VélÔToulouse）の柱を、360° 写真から 1 本ずつ見つける。
柱は高さ 75 cm の濃い灰色のだ円柱で、頭がだいだい色。「だいだい色の小さいかたまりで、大きさが 20 cm、すぐ下が濃い灰色」の所を写真ごとにさがし、
頭の高さの平面に落として、何枚もの写真で合う所を柱とする。そのあと、75 cm おきの列にあてはめる。
  python3 docks.py find <駅の番号…> / build <半径 m> → docks.json"""
import sys, os, json, math, time, numpy as np, cv2
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import *
import facades as F, panolib as PL
HERE = os.path.dirname(os.path.abspath(__file__)); ZC, WB, STEP = .72, .19, .75

def img(i):
    """写真 i の、水平より上 4° から下 60° までの帯（幅は半分にして読む）→ (絵, 上のはしの行, 1 画素の角)"""
    P, D = F.poses(), PL.panos(); m = D['M'][D['idx'][P['ids'][i]]]; f = PL.get_pano(m, 'hd'); I = cv2.imread(f, cv2.IMREAD_REDUCED_COLOR_2 if str(P['kind'][i]) == 'X' else cv2.IMREAD_COLOR) if f else None
    if I is None: return None
    H, W = I.shape[:2]; a, b = int(H * (.5 - 4 / 180)), int(H * (.5 + 60 / 180)); return I[a:b], a, math.pi / H

def caps(i, gz, q):
    """写真 i（img の結果 q）の中の柱の頭 → [(x, y, 向き, 水平距離, 点, ふたの色 0 だいだい / 1 赤紫)]"""
    I, a0, px = q; P = F.poses(); C, R = P['C'][i], P['R'][i]; B = I.astype(np.float32); b, g, r = B[..., 0], B[..., 1], B[..., 2]; H, W = I.shape[:2]; o = []; G = B.mean(-1); T = np.linspace(.17, .80, 12)
    def pj(p): d = (p - C) @ R; n = math.sqrt(d @ d); return (math.atan2(d[0], d[1]) / 2 / math.pi + .5) * W, (math.pi / 2 - math.asin(d[2] / n)) / px - a0
    for t in ((1.22, 1.30, 0), (1.38, 1.55, 0), (1.6, 2.0, 0), (1.35, 1.06, 1), (1.65, 1.15, 1)):     # ふたの色: だいだい（0）は 3 段、赤紫（1）は 2 段（くっついたかたまりを分けるため）
        M = (((r > t[0] * g + 4) & (r > t[1] * b + 4) & (r > 46) & (g > .80 * b)) if not t[2] else ((r > t[0] * g + 6) & (b > t[1] * g) & (r > 1.08 * b) & (r > 50))).astype(np.uint8); M = cv2.morphologyEx(M, cv2.MORPH_CLOSE, np.ones((3, 3), np.uint8)); n, lab, st, ce = cv2.connectedComponentsWithStats(M, connectivity=8)
        for k in np.nonzero((st[:, 4] > 14) & (st[:, 2] < 260) & (st[:, 3] < 260))[0]:
            if k == 0: continue
            x, y, w, h, ar = st[k]; u, v = ce[k]; lon = u / W * 2 * math.pi - math.pi; lat = math.pi / 2 - (v + a0) * px
            d = R @ np.array([math.sin(lon) * math.cos(lat), math.cos(lon) * math.cos(lat), math.sin(lat)])
            if d[2] > -.06: continue
            t_ = (C[2] - gz(C[0], C[1]) - ZC) / -d[2]
            for _ in range(3): t_ = (C[2] - gz(C[0] + d[0] * t_, C[1] + d[1] * t_) - ZC) / -d[2]
            hd = math.hypot(d[0], d[1]) * t_
            if not 1.0 < hd < 13.5: continue
            ew = WB / t_ / px                                                                    # 19 cm の幅が何画素になるか
            if not .42 * ew < w < 1.55 * ew or not .22 * ew < h < 1.6 * ew or ar < .40 * w * h: continue
            X_, Y_ = C[0] + d[0] * t_, C[1] + d[1] * t_; zb = gz(X_, Y_); ub, vb = pj(np.array([X_, Y_, zb]))      # 足元までの線（写真の傾きも入る）
            if abs(ub - u) > W / 4 or not 0 < vb < H: continue
            cx_, cy_ = u + (ub - u) * T, v + (vb - v) * T; nx, ny = -(vb - v), ub - u; l = math.hypot(nx, ny); nx, ny = nx / l, ny / l; ww = min(max(w, .75 * ew), 1.1 * ew); of = np.array([-.24, -.12, 0, .12, .24]) * ww
            sx, sy = np.clip(np.rint(cx_[:, None] + of * nx).astype(int), 0, W - 1), np.clip(np.rint(cy_[:, None] + of * ny).astype(int), 0, H - 1); D_ = B[sy, sx]; lum = D_.mean(-1); cap = B[y:y + h, x:x + w][lab[y:y + h, x:x + w] == k].mean(0)
            dk = ((lum < .78 * cap.mean() + 8) & (D_[..., 2] < 1.28 * D_[..., 0] + 10)).mean(1); low = dk[4:].mean()      # 上のほうには銀色の読み取り口があるので、下の 2/3 を重く見る
            if low < .66 or dk.mean() < .5: continue
            sd = []
            for s_ in (-1, 1):
                e = np.array([.85, 1.1]) * ww * s_; qx, qy = np.clip(np.rint(cx_[:, None] + e * nx).astype(int), 0, W - 1), np.clip(np.rint(cy_[:, None] + e * ny).astype(int), 0, H - 1); sd.append(float(np.median(np.log(G[qy, qx].mean(1) + 8) - np.log(lum.mean(1) + 8))))
            s = low + .35 * min(max(max(sd), 0), 1.) + .15 * min(max(min(sd), 0), 1.) + .25 * (1 - abs(math.log(w / ew / .8)) / .7) + .2 * min(float(cap[2] / (cap[0] + 5)) / 3, 1.)
            o.append((X_, Y_, math.atan2(d[1], d[0]), hd, s, t[2], x, y, w, h))
    o.sort(key=lambda q: -q[4]); K = []
    for q in o:
        if all(q[5] != e[5] or abs(q[6] + q[8] / 2 - e[6] - e[8] / 2) > .5 * (q[8] + e[8]) / 2 or abs(q[7] + q[9] / 2 - e[7] - e[9] / 2) > .6 * (q[9] + e[9]) for e in K): K.append(q)
    return [q[:6] for q in K]

def merge(O):
    """写真ごとの候補 [(写真, x, y, 向き, 距離, 点)] → 柱 [(x, y, 写真の数, 点の合計, いちばん近い距離)]"""
    O = list(O); out = []
    def prec(e): t = np.array([math.cos(e[3]), math.sin(e[3])]); m = np.array([-t[1], t[0]]); return np.outer(t, t) / (.06 + .035 * e[4]) ** 2 + np.outer(m, m) / (.05 + .012 * e[4]) ** 2
    W = [prec(e) for e in O]; XY = np.array([e[1:3] for e in O]).reshape(-1, 2); live = np.ones(len(O), bool); order = sorted(range(len(O)), key=lambda i: O[i][4] - 3 * O[i][5])
    for i in order:
        if not live[i]: continue
        p = XY[i]
        for _ in range(4):
            c = [j for j in np.nonzero(live & (np.hypot(*(XY - p).T) < 1.))[0]]; use = {}
            for j in c:
                r = XY[j] - p; ch = float(r @ W[j] @ r)
                if ch < 6 and (O[j][0] not in use or ch < use[O[j][0]][0]): use[O[j][0]] = (ch, j)
            if not use: break
            A = sum(W[j] for _, j in use.values()); p = np.linalg.solve(A, sum(W[j] @ XY[j] for _, j in use.values()))
        if not use: live[i] = False; continue
        js = [j for _, j in use.values()]
        for j in js: live[j] = False
        live[i] = False; out.append((float(p[0]), float(p[1]), len(js), sum(O[j][5] for j in js), min(O[j][4] for j in js)))
    return out

def shots(x, y, R=24., nmax=12):
    """駅のまわりの写真（2024 年 8 月から: 今の柱になってから）を、近い順に、同じ日・同じ所を重ねずに選んで読む → ([(番号, 絵…)], 地面の高さ gz(x, y))"""
    P = F.poses(); D = PL.panos(); d = np.hypot(P['C'][:, 0] - x, P['C'][:, 1] - y); q = [i for i in np.nonzero(P['use'] & (d < R))[0] if str(D['M'][D['idx'][P['ids'][i]]]['t'])[:7] >= '2024-08']; S = []
    x0, x1, y0, y1 = int(x + E0 - R) // 2 * 2 - 20, int(x + E0 + R) // 2 * 2 + 20, int(y + N0 - R) // 2 * 2 - 20, int(y + N0 + R) // 2 * 2 + 20; g_ = cv2.blur(F.fill_nan(ras_window('top', x0, y0, x1, y1)).astype(np.float32), (3, 3)); h, w = g_.shape
    gz = lambda a, b: float(g_[min(max(int((y1 - N0 - b) / .5), 0), h - 1), min(max(int((a + E0 - x0) / .5), 0), w - 1)]) - H0
    for i in sorted(q, key=lambda i: d[i]):
        m = D['M'][D['idx'][P['ids'][i]]]; day = str(m['t'])[:10]
        if any(np.hypot(*(P['C'][i, :2] - P['C'][k, :2])) < 1.8 and t == day for k, t, _ in S): continue
        f = PL.ppath(m, 'hd'); had = os.path.exists(f); I = img(i)
        if not had and os.path.exists(f): os.remove(f)                                           # このために取った大きい写真は、すぐ消す
        if I is None: continue
        S.append((i, day, I))
        if len(S) >= nmax: break
    return [(i, I) for i, _, I in S], gz

def find(x, y, S, gz, c=None): O = [(n, *q) for n, (i, I) in enumerate(S) for q in caps(i, gz, I)]; return (merge(O), O) if c is None else [(merge(Q), Q) for Q in ([q for q in O if q[6] == k] for k in range(c))]

CX, CZ = .27, .17                                                                               # 柱は、自転車の中心から前へ 27 cm、右へ 17 cm
def wheels(x, y, S):
    """写真に写った自転車（18）の、手前の車輪の接地点 (n, 7)（bikes.touch と同じ並び、最後は S の番号）"""
    import bikes as BK, types; P = F.poses(); D = PL.panos(); ids = [i for i, _ in S]; V = types.SimpleNamespace(C=P['C'][ids], R=P['R'][ids], seg=lambda j: np.pad(PL.seg(D['M'][D['idx'][P['ids'][ids[j]]]]), ((PL.SEG_Y0, 0), (0, 0)), constant_values=255))
    T = BK.touch(V, (x + E0 - 24, y + N0 - 24, x + E0 + 24, y + N0 + 24), 11.); return T[T[:, 5] == 18]

def patch(I, a0, px, C, R, x, y, g):
    """柱 1 本を、軸にそって立て直した絵（32×24、高さ .88〜−.06 m、幅 32 cm、左 = 写真の左）"""
    d = C[:2] - (x, y); h = math.hypot(*d); e = np.array([-d[1], d[0]]) / h; H, w = I.shape[:2]; hs = np.linspace(.88, -.06, 32); of = np.linspace(-.16, .16, 24); Q = np.zeros((32, 24, 3)); Q[..., 0] = x + e[0] * of; Q[..., 1] = y + e[1] * of; Q[..., 2] = g + hs[:, None]
    D = (Q - C) @ R; rr = np.linalg.norm(D, axis=-1); a = cv2.remap(I, ((np.arctan2(D[..., 0], D[..., 1]) / 2 / math.pi + .5) * w).astype(np.float32), ((math.pi / 2 - np.arcsin(D[..., 2] / rr)) / px - a0).astype(np.float32), cv2.INTER_LINEAR); u = (np.arctan2(D[0, :, 0], D[0, :, 1])); return a[:, ::-1] if u[-1] < u[0] else a

def feat(a):
    """読み取り口が左右どちらに出ているか（左右を入れかえると符号が変わる特徴、96 個）"""
    g = np.log(a.astype(np.float32).mean(-1) + 10); g = (g - np.median(g)) / (g.std() + .15); hs = np.linspace(.88, -.06, 32); lo = g[(hs > .10) & (hs < .36)].mean(0); F_ = []
    for p, q in ((.60, .70), (.50, .60), (.42, .50)): d = g[(hs >= p) & (hs < q)].mean(0) - lo; F_ += [d - d[::-1], np.abs(d) - np.abs(d)[::-1]]
    s = a.astype(np.float32); c = (s[..., 2] - s[..., 0]) / (s.sum(-1) + 30)
    for p, q in ((.68, .78), (.78, .88)): d = c[(hs >= p) & (hs < q)].mean(0); F_.append((d - d[::-1]) * 4)
    return np.concatenate([f[:12] for f in F_])

def side(r, pts, O, S, gz, T=None):
    """自転車の前の向き: 銀色の読み取り口は、後ろから見て柱の左の面にある（dock_side.json の見分け）。大きいカメラの写真では、手前の車輪までの距離（前輪 34 cm、後輪 80 cm）も見る。→ (線の左が前なら正の点, 票の数)"""
    nv = np.array([-r['e'][1], r['e'][0]]); P = F.poses(); w = np.array(json.load(open(f'{HERE}/dock_side.json'))); s = []; Z = []
    for q in O:
        i = int(np.argmin(np.hypot(*(pts - q[1:3]).T))); p = pts[i]
        if math.hypot(*(p - q[1:3])) > .35: continue
        n, (I, a0, px) = S[q[0]]; d = P['C'][n][:2] - p; c = float(d @ nv) / math.hypot(*d)
        if abs(c) < .2: continue
        s.append(-math.copysign(1, c) * min(1, abs(c) * 1.6) * float(np.clip(feat(patch(I, a0, px, P['C'][n], P['R'][n], q[1], q[2], gz(q[1], q[2]))) @ w, -3, 3)))
    v = sum(s)
    if T is not None and len(T):
        e = r['e']; X = np.array([str(P['kind'][S[int(j)][0]]) == 'X' for j in T[:, 6]]); t = T[:, :2] - r['p0']; tu, to = t @ e, t @ nv - np.polyval(r['c'], t @ e); U = (pts - r['p0']) @ e; cam = np.sign(T[:, 2:4] @ nv); o = to * cam; k = X & (tu > U.min() - .4) & (tu < U.max() + .4) & (o > .2) & (o < 1.15) & (np.abs(T[:, 2:4] @ nv) > .3)
        if k.sum() > 30: f = float((o[k] > .57).mean()); v += float((cam[k] * (o[k] < .57)).mean() - (cam[k] * (o[k] > .57)).mean()) * 25 * min(1, k.sum() / 200)
    return float(v), len(s)

def busy(r, pts, v, T, n, C):
    """柱ごとの、自転車がつながっていた写真の割合（見える写真がなければ nan）"""
    l = np.array([-v[1], v[0]]); O = np.full((n, len(pts)), np.nan)
    for j in range(n):
        d = C[j, :2] - pts; h = np.hypot(*d.T); c = d @ v; vis = (h < 9) & (np.abs(c) / np.maximum(h, .1) > .3); q = T[T[:, 6] == j][:, :2]
        for i in np.nonzero(vis)[0]:
            u = (q - pts[i]) @ l - CZ; o = np.sign(c[i]) * ((q - pts[i]) @ v); lo, hi = (.05, .75) if c[i] > 0 else (.35, 1.2); O[j, i] = float(((np.abs(u) < .32) & (o > lo) & (o < hi)).any())
    return np.nanmean(O, 0) if n else np.full(len(pts), np.nan)

def nms(Q, r=.46):
    """近すぎる柱は、確かな方だけ残す。Q: [u, o, w, x, y]"""
    K = []
    for q in sorted(Q, key=lambda q: -q[2]):
        if all(abs(q[0] - k[0]) > r for k in K): K.append(q)
    return sorted(K, key=lambda q: q[0])

def curve(P, w, ref, near, par=None):
    """柱の点 P から、70 cm おきに並ぶいちばん確かな列 → dict(p0, e, c: ゆるい曲がり, m: 使った点) か None。par = (p, e): その列と平行で 0.9〜2.8 m 離れた物だけ"""
    n = len(P); best = None
    for i in range(n):
        for j in range(i + 1, n):
            d = P[j] - P[i]; l = math.hypot(*d)
            if not 1.2 < l < 13: continue
            one = w[i] < .9 and w[j] < .9                                                        # 1 枚の写真にしか写っていない柱どうし: 4 本以上が、きちんと 70 cm おきのときだけ
            e = d / l; v = np.array([-e[1], e[0]])
            if par is not None:
                if abs(e @ par[1]) < math.cos(math.radians(7)): continue
                if not .9 < abs((P[i] + P[j] - 2 * par[0]) / 2 @ np.array([-par[1][1], par[1][0]])) < 2.8: continue
            q = P - P[i]; u, o = q @ e, q @ v; k = np.nonzero(np.abs(o) < .2)[0]
            if len(k) < 3: continue
            K = nms([(u[a], o[a], w[a], a) for a in k]); us = np.array([a[0] for a in K]); ws = np.array([a[2] for a in K]); cut = np.nonzero(np.diff(us) > 4.3)[0] + 1
            for g in np.split(np.arange(len(K)), cut):
                if len(g) < 3: continue
                D = np.diff(us[g]); f = D[D < 2.95]; coh = float(np.cos(2 * np.pi * f / STEP).mean()) if len(f) else 0.; t = np.clip((ref - P[i]) @ e, us[g[0]], us[g[-1]]); far = math.hypot(*(P[i] + e * t - ref))
                if far > near or one and (len(g) < 4 or coh < .55): continue
                s = ws[g].sum() * (.45 + .55 * max(coh, -.2)) * (1 - .4 * far / near) - .10 * np.abs([K[a][1] for a in g]).sum()
                if best is None or s > best[0]: best = (s, P[i], e, [K[a][3] for a in g])
    if best is None or best[0] < 1.6: return None
    s, p0, e, m = best; c = np.zeros(3)
    for _ in range(4):                                                                           # 曲がりも入れて、はしまでのばす
        v = np.array([-e[1], e[0]]); q = P - p0; u, o = q @ e, q @ v; deg = 2 if len(m) >= 7 and np.ptp(u[m]) > 6 else 1; c = np.r_[np.zeros(2 - deg), np.polyfit(u[m], o[m], deg, w=np.sqrt(w[m]))]
        if abs(c[0]) > .02: c = np.r_[0, np.polyfit(u[m], o[m], 1, w=np.sqrt(w[m]))]
        k = np.nonzero(np.abs(o - np.polyval(c, u)) < .24)[0]; K = nms([(u[a], o[a], w[a], a) for a in k]); us = [a[0] for a in K]; i0 = min(range(len(K)), key=lambda a: abs(us[a] - np.median(u[m]))); lo = hi = i0
        while lo > 0 and us[lo] - us[lo - 1] < 5.2: lo -= 1
        while hi < len(K) - 1 and us[hi + 1] - us[hi] < 5.2: hi += 1
        m = [K[a][3] for a in range(lo, hi + 1)]
        if len(m) < 3: return None
    return dict(p0=p0, e=e, c=c, m=m, s=s)

def fill(U, cap, ext):
    """見つかった柱の位置 U（列にそった長さ）の間を 70 cm おきにうめ、cap 本までにする。ext(u) = はしの先に柱を足してよい点（大きいほど先に足す、None なら足さない）"""
    U = sorted(U); G = []
    for a, b in zip(U[:-1], U[1:]):
        k = int(round((b - a) / STEP)) - 1
        if k > 0: G.append((k, a, b))
    n = len(U)
    for k, a, b in sorted(G):                                                                    # せまい切れ目から先に
        if n + k > cap and k > 1 or k > 7: continue
        U = U + [a + (b - a) * (i + 1) / (k + 1) for i in range(k)]; n += k
    while n < cap:
        lo, hi = min(U), max(U); c = [(ext(lo - STEP), lo - STEP), (ext(hi + STEP), hi + STEP)]; c = [q for q in c if q[0] is not None]
        if not c: break
        U.append(max(c)[1]); n += 1
    return sorted(U)

def layout(L, n, ref, seen, T7=None, bar=None, S=None, O7=(), gz=None, road=None):
    """L: find の柱、n: 台数、ref: 案内柱か公式の点、seen: 案内柱が写真で見つかったか、T: 自転車の接地点 [(x, y, 重み)]、bar(x, y): 柱を置けない所 → [dict(p: 柱の位置, v: 自転車の前の向き, k: 写真で見えた本数)] """
    Q = [(q[0], q[1], min(q[2], 4) * .5 + .15 * min(q[3] / q[2], 2)) for q in L if q[2] > 1 or q[3] > 1.28]
    if len(Q) < 3: return []
    P = np.array([q[:2] for q in Q]); w = np.array([q[2] for q in Q]); ref = np.asarray(ref, float); T = np.zeros((0, 3)) if T7 is None or not len(T7) else np.c_[T7[:, :2], 1 / (1 + (T7[:, 4] / 6) ** 2)]
    A = curve(P, w, ref, 9. if seen else 20.)
    if A is None: return []
    R = [A]; at = lambda r, u: r['p0'] + r['e'] * u + np.array([-r['e'][1], r['e'][0]]) * np.polyval(r['c'], u)
    v = np.array([-A['e'][1], A['e'][0]]); q = P - A['p0']; far = np.abs(q @ v - np.polyval(A['c'], q @ A['e'])) > .5
    if far.sum() >= 3 and n - len(A['m']) >= 3:
        B = curve(P[far], w[far], ref, 12. if seen else 22., (A['p0'], A['e']))
        if B is not None and (len(B['m']) >= 4 or len(B['m']) >= 3 and n > 1.25 * ((P[A['m']] @ A['e']).ptp() if hasattr(np.ndarray, 'ptp') else np.ptp(P[A['m']] @ A['e'])) / STEP):
            B['m'] = [int(np.nonzero(far)[0][i]) for i in B['m']]
            if B['e'] @ A['e'] < 0: B['e'] = -B['e']; B['c'] = np.array([-B['c'][0], B['c'][1], -B['c'][2]]) if False else np.polyfit((P[B['m']] - B['p0']) @ B['e'], (P[B['m']] - B['p0']) @ np.array([-B['e'][1], B['e'][0]]), 1); B['c'] = np.r_[0, B['c']] if len(B['c']) == 2 else B['c']
            R.append(B)
    O = []
    for i, r in enumerate(R):
        e = r['e']; nv = np.array([-e[1], e[0]]); U = [float((P[j] - r['p0']) @ e) for j in r['m']]; U = [q[0] for q in nms([(u, 0, w[j]) for u, j in zip(U, r['m'])])]; tt = (T[:, :2] - r['p0']) if len(T) else np.zeros((0, 2)); tu, to = tt @ e, tt @ nv - np.polyval(r['c'], tt @ e) if len(T) else np.zeros(0); tr = float((ref - r['p0']) @ e); to_ = float((ref - r['p0']) @ nv - np.polyval(r['c'], tr)); mid = np.median(U)
        def ext(u, r=r, tu=tu, to=to, tr=tr, to_=to_, U=U):
            p = at(r, u)
            if bar is not None and bar(*p): return None
            if seen and abs(to_) < 1.0 and (abs(u - tr) < .95 or (u - tr) * (np.median(U) - tr) < 0): return None      # 案内柱の所と、その向こうへは足さない
            b = (np.abs(tu - u) < .45) & (np.abs(to) < 1.3); near = T[b, 2].sum() if len(T) else 0
            return near - .02 * abs(u - np.median(U))
        r['U'], r['ext'] = U, ext
    if len(R) == 2: c = [len(R[0]['U']), len(R[1]['U'])]; h = n / 2; caps = [max(c[0], round(h)), 0]; caps[1] = max(c[1], n - caps[0]); caps[0] = max(c[0], n - caps[1])
    else: caps = [n]
    for i, r in enumerate(R):
        U = fill(r['U'], caps[i], r['ext']); e = r['e']; nv = np.array([-e[1], e[0]]); pts = np.array([at(r, u) for u in U])
        if len(R) == 2: o = R[1 - i]; m = np.mean([at(o, u) for u in o['U']], 0); s = 1. if (m - pts.mean(0)) @ nv > 0 else -1.       # 2 列なら、前輪どうしを向かい合わせに
        else:
            s, _ = side(r, pts, O7, S, gz, T7) if S else (0., 0)
            if road is not None: d = road - pts.mean(0); s -= 5 * float(d @ nv) / max(math.hypot(*d), 1.)      # 手がかりが弱いときは、後輪を道の方へ
        v_ = nv * (1. if s >= 0 else -1.); O.append(dict(p=pts, v=v_, occ=busy(r, pts, v_, T7, len(S), F.poses()['C'][[i for i, _ in S]]) if S and T7 is not None else np.full(len(pts), np.nan), k=len(r['U']), s=round(float(s), 2), m=[i for i, u in enumerate(U) if min(abs(u - q) for q in r['U']) < .05]))
    return O

def bars(x, y, L):
    """はしに柱を足してはいけない所: 車道（見つかった柱が車道にある駅は別）・建物"""
    import kerbs as KB; M = {}
    def k(a, b):
        X, Y = int((a + E0) // 250) * 250, int((b + N0) // 250) * 250
        if (X, Y) not in M:
            try: M[X, Y] = KB.classes(X, Y)
            except Exception: M[X, Y] = None
        m = M[X, Y]; return 2 if m is None else int(m[min(int((Y + 250 - N0 - b) / .25), 999), min(int((a + E0 - X) / .25), 999)])
    q = [k(e[0], e[1]) for e in L if e[2] > 1]; road = len(q) > 3 and np.mean(np.array(q) == 1) > .5; return lambda a, b: not road and k(a, b) == 1

def station(k):
    """駅 k → dict(k, n, d: [[x, y, 前の向き（真北から）, 自転車がいた割合 %（-1 は分からない）]], r: 列ごとの [数, 見えた数, 向きの点], p: 写真の数, c: ふたの色 1 = 赤紫) """
    import totems as TT; T = {q[5]: q for q in TT.table()}; J = json.load(open(f'{RAW}/vec/city_velotoulouse-localisation-et-caracteristique-des-stations.json')); n = {int(q['properties']['station_id']): int(q['properties'].get('capacity') or 0) for q in J['features']}.get(k) or 18
    c = {q[2]: q[:2] for q in TT.stations()}[k]; t = T.get(k); seen = bool(t and t[3]); x, y = (t[0], t[1]) if seen else c; S, gz = shots(x, y); o = dict(k=k, n=n, d=[], r=[], p=len(S))
    if not S: return o
    T7 = wheels(x, y, S); best = (0, [], 0, [])
    import props as PR; Rd = PR.roads(); Rd = Rd[Rd[:, 4] == 1][:, :2] - (E0, N0); road = Rd[int(np.argmin(np.hypot(*(Rd - (x, y)).T)))]
    for c_, (L, O7) in enumerate(find(x, y, S, gz, 2)):                                          # ふたの色は駅ごとに同じ: だいだいと赤紫で別々にさがし、多く見つかった方
        try: b = bars(x, y, L)
        except Exception: b = None
        R = layout(L, n, (x, y), seen, T7, b, S, O7, gz, road); q = sum(r['k'] for r in R)
        if q > best[0]: best = (q, R, c_)
    o['c'] = best[2]
    for r in best[1]:
        a = math.degrees(math.atan2(r['v'][0], r['v'][1])) % 360; o['r'].append([len(r['p']), r['k'], r['s']])
        for p, q in zip(r['p'], r['occ']): o['d'].append([round(float(p[0]), 2), round(float(p[1]), 2), round(a, 1), -1 if q != q else int(round(q * 100))])
    return o

# 柱が自転車で隠れていて、写真から手で読んだ駅: 番号 → [(はしの柱 x, y, 反対のはし x, y, 本数, 自転車の割合 %)]。はし → はしに向かって右が、自転車の前
HAND = {10: [(377.90, 158.65, 392.83, 159.66, 22, 92), (392.95, 158.00, 378.02, 156.99, 22, 88)]}
SKY = {int(k): v for k, v in json.load(open(f'{HERE}/dock_sky.json')).items()} if os.path.exists(f'{HERE}/dock_sky.json') else {}      # 写真のない駅のうち、2019 年の航空写真に古い柱の列がはっきり見える 38 か所（新しい駅も同じ線の上にある）
def hand(k):
    D = []
    for x0, y0, x1, y1, n, o in SKY.get(k) or HAND[k]: h = (math.degrees(math.atan2(x1 - x0, y1 - y0)) + 90) % 360; D += [[x0 + (x1 - x0) * i / (n - 1), y0 + (y1 - y0) * i / (n - 1), round(h, 1), o] for i in range(n)]
    return dict(k=k, n=len(D), d=D, r=[], c=0)

_T = None
def table():
    global _T
    if _T is None: f = f'{HERE}/docks.json'; _T = {int(q['k']): q for q in json.load(open(f))} if os.path.exists(f) else {}; _T.update({k: hand(k) for k in HAND}); _T.update({k: hand(k) for k in SKY if k not in HAND and not (_T.get(k) or {}).get('d')})
    return _T

def apply(X, Y, J):
    """貸し自転車の駅を、写真で見つけた並びに置き直す（pack.py の小物の段で使う）。写真のない駅は、前の並びのまま、柱だけ自転車の右へ直す"""
    import totems as TT, zlib; T = table(); S = [(x, y, k) for x, y, k in TT.stations() if X - 45 < x + E0 < X + 295 and Y - 45 < y + N0 < Y + 295]
    if not S: return J
    from scipy.ndimage import map_coordinates
    g = F.fill_nan(ras_window('top', X - 10, Y - 10, X + 260, Y + 260)).astype(np.float32); gz = lambda x, y: float(map_coordinates(g, [[(Y + 260 - y) / .5 - .5], [(x - X + 10) / .5 - .5]], order=1, mode='nearest')[0]); hs = lambda *a: zlib.crc32(repr(a).encode()) / 2 ** 32
    P = np.array([q[:2] for q in S]) + (E0, N0); I = []; new = []; seen = {q[5]: q for q in TT.table() if q[3]}; tot = {}
    for q in J.get('item', []):
        if q[0] not in ('dock', 'velib', 'vtot'): I.append(q); continue
        d = np.hypot(P[:, 0] - q[1], P[:, 1] - q[2]); i = int(d.argmin()); k = S[i][2]; st = T.get(k)
        if d[i] > 45 or not st or not st['d']:
            if q[0] == 'dock': a = math.radians(q[4]); q = [q[0], round(q[1] + math.cos(a) * .39, 2), round(q[2] - math.sin(a) * .39, 2), *q[3:]]
            I.append(q)
        elif q[0] == 'vtot' and k in seen: I.append(q)
    for x, y, k in S:
        st = T.get(k)
        if not st or not st['d']: continue
        D = st['d']; kn = [q[3] for q in D if q[3] >= 0]; m = sum(kn) / len(kn) if kn else 40; nb = int(round(sum(q[3] if q[3] >= 0 else m for q in D) / 100)); on = set(sorted(range(len(D)), key=lambda i: -(D[i][3] if D[i][3] >= 0 else m) - 25 * hs(k, i))[:nb])
        for i, (a, b, h, _) in enumerate(D):
            t = math.radians(h); v = np.array([math.sin(t), math.cos(t)]); r = np.array([v[1], -v[0]]); c = np.array([a + E0, b + N0]) - v * CX - r * CZ; new.append((a + E0, b + N0, c, v, r))
            if X <= a + E0 < X + 250 and Y <= b + N0 < Y + 250: I.append(['dock', round(a + E0, 2), round(b + N0, 2), round(gz(a + E0, b + N0), 2), round(h, 1)] + ([1., 1., 1., 2.18, .52, 1.15] if st.get('c') else []))
            if i in on and X <= c[0] < X + 250 and Y <= c[1] < Y + 250: I.append(['velib', round(float(c[0]), 2), round(float(c[1]), 2), round(gz(*c), 2), round(h + (hs(k, i, 1) - .5) * 7, 1)])
        if k not in seen:                                                                       # 案内柱が写真にない駅: 公式の点に近い方のはしの先に
            A = np.array([q[:2] for q in D]); h = math.radians(D[0][2]); v = np.array([math.sin(h), math.cos(h)]); u = np.array([v[1], -v[0]]); s_ = A @ u; E = [A[int(s_.argmin())] - u * 1.35, A[int(s_.argmax())] + u * 1.35]; e = min(E, key=lambda e: math.hypot(e[0] - x, e[1] - y))
            if X <= e[0] + E0 < X + 250 and Y <= e[1] + N0 < Y + 250: I.append(['vtot', round(float(e[0]) + E0, 2), round(float(e[1]) + N0, 2), round(gz(e[0] + E0, e[1] + N0), 2), round(math.degrees(math.atan2(u[0], u[1])) % 180, 1), 1., 1., 1.])
    if new:
        N = np.array([(q[0], q[1]) for q in new]); B = np.array([q[2] for q in new]); near = lambda M, x, y, r: np.hypot(M[:, 0] - x, M[:, 1] - y).min() < r
        I = [q for q in I if not (q[0][:4] in ('velo', 'scoo', 'moto') or q[0] == 'arceau') or not near(B, q[1], q[2], .75)]; J['post'] = [q for q in J.get('post', []) if not near(N, q[0], q[1], .42)]; J['lamp'] = [q for q in J.get('lamp', []) if len(q) <= 6 or q[6] != 1 or not near(N, q[0], q[1], .42)]
        def hit(q): a = math.radians(q[3]); d = N - q[:2]; return ((np.abs(d @ (math.cos(a), math.sin(a))) < q[4] / 2 + .1) & (np.abs(d @ (-math.sin(a), math.cos(a))) < q[5] / 2 + .1)).any()
        J['car'] = [q for q in J.get('car', []) if not hit(q)]
    J['item'] = I; return J

def build(R, out=None):
    import totems as TT; f = out or f'{HERE}/docks.json'; O = {int(q['k']): q for q in json.load(open(f))} if os.path.exists(f) else {}; L = sorted((math.hypot(x + 114, y - 52), k) for x, y, k in TT.stations()); L = [k for d, k in L if d < R and not (k in O and O[k]['d'])]; t0 = time.time()
    for i, k in enumerate(L):
        try: O[k] = station(k)
        except Exception as e: print(k, 'ERR', repr(e)[:200], flush=True); continue
        q = O[k]; print(i + 1, len(L), k, 'n', q['n'], 'photos', q['p'], 'rows', q['r'], 'pink' if q.get('c') else '', round(time.time() - t0), 's', flush=True); json.dump(list(O.values()), open(f + '.tmp', 'w'), separators=(',', ':')); os.replace(f + '.tmp', f)
    print('DOCKS DONE', len(O), 'with docks', sum(bool(q['d']) for q in O.values()))

if __name__ == '__main__':
    if sys.argv[1] == 'build': build(float(sys.argv[2]), *sys.argv[3:4])
    else:
        for k in sys.argv[1:]: q = station(int(k)); print({a: b for a, b in q.items() if a != 'd'}, len(q['d']))
