"""電柱（コンクリート・木）と、空中の電線（低圧の配電線、電話線、家への引きこみ線）を、360° 写真から起こす。
1. sweep: 通りにそって 9 m おきに写真を選び、5 方向に切り出して、物を見つけるモデルで「柱」を拾う → $OUT/net/raw/X_Y.json : [{id, C, d: [[方位, 左の端, 右の端, 上の端, 下の端（rad）, 点数, 言葉の番号, 切れ方, ほかの言葉の点数], …]}, …]
2. poles: 何枚もの写真の「柱」の向きが交わり、上の端の高さもそろう所を柱とし、写真の縦のふちで位置と太さを合わせる → $OUT/net/pole/X_Y.json と、見分けるための小さな絵 X_Y.jpg
使い方: python3 reseau.py sweep|poles <並列> X,Y … """
import os, sys
for k in ('OMP_NUM_THREADS', 'OPENBLAS_NUM_THREADS', 'NUMBA_NUM_THREADS'): os.environ.setdefault(k, '1')
import json, math, time, numpy as np, cv2
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import *
import facades as F, panolib as PL
from scipy.spatial import cKDTree
DBG = os.environ.get('NETDBG'); cv2.setNumThreads(1); IMG = F.Images(nsd=80, nhd=1)
WORDS = ['pole', 'post', 'lamp post', 'street light', 'traffic light']; W0, H0_, FOV, PITCH, NV = 640, 512, 84, 14, 5

def pick(X, Y, d0=9.):
    """この升の写真を、種類によらず d0 m 以上はなして選ぶ（新しくて細かい X を先に）"""
    P = F.poses(); c = P['C']; k = np.nonzero((c[:, 0] + E0 >= X) & (c[:, 0] + E0 < X + 250) & (c[:, 1] + N0 >= Y) & (c[:, 1] + N0 < Y + 250) & P['use'])[0]; S = []
    for i in sorted(k, key=lambda i: (str(P['kind'][i]) != 'X', str(P['kind'][i]) != 'Max', P['ids'][i])):
        if all((c[i, 0] - c[j, 0]) ** 2 + (c[i, 1] - c[j, 1]) ** 2 > d0 * d0 for j in S): S.append(i)
    return P, S

def views():
    """5 方向の絵の、画素ごとの向き（写真の車体の向きを 0 とした、水平な座標）"""
    f = W0 / 2 / math.tan(math.radians(FOV / 2)); b = math.radians(PITCH); Rp = np.array([[1, 0, 0], [0, math.cos(b), -math.sin(b)], [0, math.sin(b), math.cos(b)]]); cx, cy = np.meshgrid(np.arange(W0) + .5 - W0 / 2, H0_ / 2 - np.arange(H0_) - .5); D = np.stack([cx, np.full_like(cx, f), cy], -1) @ Rp.T; Q = []
    for k in range(NV): a = 2 * math.pi * k / NV; Q.append(np.array([[math.cos(a), math.sin(a), 0], [-math.sin(a), math.cos(a), 0], [0, 0, 1]]))
    return f, Rp, D, Q

def sweep(a):
    import lanterns as LA
    X, Y = a; f = f'{OUT}/net/raw/{X}_{Y}.json'; os.makedirs(os.path.dirname(f), exist_ok=True)
    if os.path.exists(f): return
    t = time.time(); P, S = pick(X, Y); M = PL.panos(); O = []; fl, Rp, D0, Q = views()
    for i in S:
        m = M['M'][M['idx'][P['ids'][i]]]; q = PL.get_pano(m, 'sd'); I = cv2.imread(q) if q else None
        if I is None: continue
        R = P['R'][i]; h0 = math.atan2(R[1, 0], R[0, 0]) + .3; c, s = math.cos(h0), math.sin(h0); Rh = np.array([[c, -s, 0], [s, c, 0], [0, 0, 1]]); sm = PL.self_mask(P['kind'][i], m=m); r = []
        for A in Q:
            G = Rh @ A; D = (D0 @ G.T) @ R; u = np.arctan2(D[..., 0], D[..., 1]) / (2 * np.pi) + .5; v = .5 - np.arcsin(D[..., 2] / np.linalg.norm(D, axis=-1)) / np.pi; im = cv2.remap(I, (u * I.shape[1] - .5).astype(np.float32), (v * I.shape[0] - .5).astype(np.float32), cv2.INTER_LINEAR, borderMode=cv2.BORDER_WRAP); B = G @ Rp
            def ray(x, y): d = B @ np.array([x - W0 / 2, fl, H0_ / 2 - y]); return math.atan2(d[0], d[1]), math.atan2(d[2], math.hypot(d[0], d[1]))
            for x0, y0, x1, y1, sc, w, ot in LA.detect(im, WORDS, .05, iou=.6):
                if y1 - y0 < 1.3 * (x1 - x0) or y1 - y0 < 40: continue
                xm, ym = (x0 + x1) / 2, (y0 + y1) / 2; um, vm = int(u[min(int(ym), H0_ - 1), min(int(xm), W0 - 1)] * sm.shape[1]) % sm.shape[1], int(v[min(int(ym), H0_ - 1), min(int(xm), W0 - 1)] * sm.shape[0])
                if sm[min(vm, sm.shape[0] - 1), um] > .5: continue
                cut = int(x0 < 3) + 2 * int(x1 > W0 - 3) + 4 * int(y1 > H0_ - 3) + 8 * int(y0 < 3); r.append([round(ray(xm, ym)[0], 5), round(ray(x0, ym)[0], 5), round(ray(x1, ym)[0], 5), round(ray(xm, y0)[1], 5), round(ray(xm, y1)[1], 5), round(sc, 3), WORDS.index(w), cut, round(ot, 3)])
        O.append(dict(id=str(P['ids'][i]), k=str(P['kind'][i]), C=[round(float(v), 3) for v in P['C'][i]], R=[round(float(v), 7) for v in P['R'][i].ravel()], d=r))
    json.dump(O, open(f + '~', 'w')); os.replace(f + '~', f); print(X, Y, len(S), 'photos', sum(len(o['d']) for o in O), 'boxes', round(time.time() - t), 's', flush=True)

def turned(o, R0, R1):
    """探した時の写真の向き R0 で書いた方位と高さの角を、いまの向き R1 に直す"""
    if R0 is None or not len(o): return o
    A = np.float64(o); Q = R1 @ R0.T; out = A.copy()
    def go(az, el): d = np.c_[np.sin(az) * np.cos(el), np.cos(az) * np.cos(el), np.sin(el)] @ Q.T; return np.arctan2(d[:, 0], d[:, 1]), np.arctan2(d[:, 2], np.hypot(d[:, 0], d[:, 1]))
    em = (A[:, 3] + A[:, 4]) / 2; a, _ = go(A[:, 0], em); l, _ = go(A[:, 1], em); r, _ = go(A[:, 2], em); _, t = go(A[:, 0], A[:, 3]); _, b = go(A[:, 0], A[:, 4]); out[:, :5] = np.c_[a, l, r, t, b]; return out.tolist()

_OLD = None
def old_R(i):
    """位置を全部合わせ直す前の写真の向き（R を書いていない古い結果のため）"""
    global _OLD
    if _OLD is None: f = f'{OUT}/pose/final_prenet.json'; _OLD = json.load(open(f)) if os.path.exists(f) else {}
    return np.array(_OLD[i]['R']).reshape(3, 3) if i in _OLD else None

def sdev(i):
    """写真の位置の確かさ（m）"""
    P = F.poses(); global _IX
    if '_IX' not in globals(): _IX = {str(q): k for k, q in enumerate(P['ids'])}
    return float(P['s'][_IX[str(i)]]) if str(i) in _IX else .3

def dets(X, Y, m=30):
    """まわりの升もふくめた「柱」の一覧 → 写真ごとの位置 C と、(写真, 方位, 左, 右, 上, 下, 点数, 言葉, 切れ方)"""
    C, D, I = [], [], []; P = F.poses(); global _IX
    if '_IX' not in globals(): _IX = {str(q): k for k, q in enumerate(P['ids'])}
    for a in (-250, 0, 250):
        for b in (-250, 0, 250):
            f = f'{OUT}/net/raw/{X + a}_{Y + b}.json'
            for o in json.load(open(f)) if os.path.exists(f) else []:
                i = _IX.get(o['id'])
                if i is None or not P['use'][i]: continue
                c = P['C'][i]; x, y = c[0] + E0, c[1] + N0
                if X - m < x < X + 250 + m and Y - m < y < Y + 250 + m: D += [(len(C), *q[:8]) for q in turned(o['d'], np.array(o['R']).reshape(3, 3) if 'R' in o else old_R(o['id']), P['R'][i])]; C.append([float(v) for v in c]); I.append(o['id'])
    return np.float64(C).reshape(-1, 3), np.float64(D).reshape(-1, 9), I

wrap = lambda a: (a + math.pi) % (2 * math.pi) - math.pi
RMAX = 26.
def meet(C, D, gz, box):
    """向きの交わりから柱を探す: 上の端の高さがそろい、足元が地面と合うもの。1 つの検出は 1 本の柱だけに使う"""
    if len(D) < 2: return []
    j = D[:, 0].astype(int); c = C[j]; u = np.stack([np.sin(D[:, 1]), np.cos(D[:, 1])], 1); T = cKDTree(C[:, :2]); by = [np.flatnonzero(j == k) for k in range(len(C))]; tt, tb = np.tan(D[:, 4]), np.tan(D[:, 5]); cut = D[:, 8].astype(int); P = []
    for a, b in T.query_pairs(42.):
        if np.hypot(*(C[a, :2] - C[b, :2])) < 2.5 or not len(by[a]) or not len(by[b]): continue
        A, B = np.meshgrid(by[a], by[b], indexing='ij'); A, B = A.ravel(), B.ravel(); w = C[b, :2] - C[a, :2]; x = u[A, 0] * u[B, 1] - u[A, 1] * u[B, 0]; k = np.abs(x) > .12; A, B, x = A[k], B[k], x[k]
        da = (w[0] * u[B, 1] - w[1] * u[B, 0]) / x; db = (w[0] * u[A, 1] - w[1] * u[A, 0]) / x; k = (da > 2.) & (db > 2.) & (da < RMAX) & (db < RMAX); A, B, da, db = A[k], B[k], da[k], db[k]
        if len(A): P.append(np.c_[C[a, :2] + u[A] * da[:, None], C[a, 2] + da * tt[A], np.where(cut[A] & 8, 1, 0), C[b, 2] + db * tt[B], np.where(cut[B] & 8, 1, 0), C[a, 2] + da * tb[A], C[b, 2] + db * tb[B]])
    if not P: return []
    P = np.concatenate(P); g = gz(P[:, 0], P[:, 1]); hc = (P[:, 3] + P[:, 5]) > 0; ha, hb = P[:, 2] - g, P[:, 4] - g; k = (hc | (np.abs(ha - hb) < .9 + .05 * np.maximum(ha, hb))) & (np.minimum(ha, hb) > 3.2) & (np.minimum(ha, hb) < 14) & (P[:, 6] - g > -1.) & (P[:, 7] - g > -1.) & (P[:, 6] - g < 4.) & (P[:, 7] - g < 4.)
    k &= (P[:, 0] > box[0] - 1) & (P[:, 0] < box[2] + 1) & (P[:, 1] > box[1] - 1) & (P[:, 1] < box[3] + 1); P = P[k, :2]
    if not len(P): return []
    q = np.unique(np.round(P / .25).astype(int), axis=0) * .25; free = np.ones(len(D), bool); R = []; gq = gz(q[:, 0], q[:, 1]); nb = T.query_ball_point(q, RMAX)
    def ask(i, x=None):
        x = q[i] if x is None else x; e = np.concatenate([by[a] for a in nb[i]]) if len(nb[i]) else np.zeros(0, int); e = e[free[e]]
        if not len(e): return 0, e, None
        d = c[e, :2] - x; r = np.hypot(*d.T); az = np.arctan2(-d[:, 0], -d[:, 1]); off = np.abs(wrap(D[e, 1] - az)) * r; h = c[e, 2] + r * tt[e] - gq[i]; lo = c[e, 2] + r * tb[e] - gq[i]; k = (off < .26 + .007 * r) & (r > 2) & (lo > -1.) & (lo < 4.2); e, h, r, off = e[k], h[k], r[k], off[k]
        if not len(e): return 0, e, None
        nc = (cut[e] & 8) == 0; best = (0, e[:0], None)
        for H in np.unique(np.round(h[nc] * 2) / 2) if nc.any() else [0]:                      # 上の端の高さがそろう組
            k = np.where(nc, np.abs(h - H) < .55 + .035 * r, h < H + 1.) if H else np.ones(len(e), bool); s = 0; o = np.argsort(-(D[e, 6] * k)); seen = set(); use = []
            for t in o:
                if k[t] and j[e[t]] not in seen: seen.add(j[e[t]]); use.append(t); s += (.25 + min(D[e[t], 6], .5)) * (1 - .5 * off[t] / (.26 + .007 * r[t])) * (1.15 if D[e[t], 7] == 0 else 1.)
            if s > best[0]: best = (s, e[use], H)
        return best
    S = np.array([ask(i)[0] for i in range(len(q))]); 
    while True:
        i = int(S.argmax())
        if S[i] < .62: break
        s, e, H = ask(i)
        if len(e) < 2 or s < .62: S[i] = 0; continue
        if s < S[i] - 1e-6: S[i] = s; continue
        x = q[i].copy(); n = np.stack([u[e, 1], -u[e, 0]], 1); r = np.hypot(*(c[e, :2] - x).T); w = 1 / (.05 + .006 * r) ** 2; M = (n * w[:, None]).T @ n + np.eye(2) * 20; x = x + np.clip(np.linalg.solve(M, (n * w[:, None]).T @ ((c[e, :2] - x) * n).sum(1)), -.4, .4)
        a = np.arctan2(c[e, 0] - x[0], c[e, 1] - x[1]); sp = float(np.abs(wrap(a[:, None] - a[None])).max())
        if min(sp, math.pi - sp if sp > math.pi / 2 else sp) < .10 and len(e) < 3: S[i] = 0; continue
        h = c[e, 2] + r * tt[e] - gq[i]; nc = (cut[e] & 8) == 0; free[e] = False; S[np.hypot(*(q - x).T) < .8] = 0
        R.append(dict(x=float(x[0]), y=float(x[1]), z=float(gz(*x[:, None])[0]), s=round(float(s), 2), n=len(e), h=round(float(np.median(h[nc]) if nc.any() else h.max()), 2), w=[int((D[e, 7] == k).sum()) for k in range(5)], e=e))
    return R

def high(X, Y, g, m=2):
    """測量の点のうち、道の上の高い所（5.2〜13 m）にある「分類なし」の点の固まり（柱のてっぺん・腕・街灯の頭・電線）→ [(x, y, 高さ, 点の数)]"""
    import trees as TR, buildings as BL, shapely
    T = TR.points(X, Y, m); h = T[:, 2] - H0 - g(T[:, 0] - E0, T[:, 1] - N0); c = T[:, 3].astype(int); k = (c == 1) & (h > 5.2) & (h < 13); v = T[(c >= 4) & (h > 3)]; P, h = T[k], h[k]
    if not len(P): return []
    if len(v): k = cKDTree(v[:, :2]).query(P[:, :2])[0] > .7; P, h = P[k], h[k]
    f = BL._fp(); U = shapely.union_all([shapely.make_valid(f['p'][i]) for i in f['tree'].query(shapely.box(X - 6, Y - 6, X + 256, Y + 256)) if f['p'][i].geom_type in ('Polygon', 'MultiPolygon')]); shapely.prepare(U); k = shapely.distance(U, shapely.points(P[:, :2])) > .04; P, h = P[k], h[k]
    if not len(P): return []
    t = cKDTree(P[:, :2]); done = np.zeros(len(P), bool); R = []
    for i in np.argsort(-h):
        if done[i]: continue
        j = [q for q in t.query_ball_point(P[i, :2], .75) if not done[q]]; done[j] = True; w = h[j] > h[i] - 1.2; x, y = P[j][w][:, :2].mean(0) - (E0, N0); R.append((float(x), float(y), float(h[i]), len(j)))
    return R

def lidar(X, Y, g, m=3):
    """測量の点（地面・建物・緑のほか = 「分類なし」）のうち、地面から 1.3〜14 m の物: (x, y, 高さ) と、近くを引くための木"""
    import trees as TR
    T = TR.points(X, Y, m); x, y = T[:, 0] - E0, T[:, 1] - N0; h = T[:, 2] - H0 - g(x, y); k = (T[:, 3] == 1) & (h > 1.3) & (h < 14); P = np.c_[x, y, h][k]; return P, cKDTree(P[:, :2]) if len(P) else None

def column(L, x, y, r=.95):
    """(x, y) のまわりで、測量の点がいちばんたくさん縦に並ぶ所 → (x, y, てっぺんの高さ, 点の数, 高さの帯の数) か None"""
    P, t = L
    if t is None: return None
    q = np.array(t.query_ball_point((x, y), r), int)
    if len(q) < 2: return None
    b = (P[q, 2] / .4).astype(int); D = np.hypot(P[q, 0][:, None] - P[q, 0][None], P[q, 1][:, None] - P[q, 1][None]) < .22; n = np.array([len(np.unique(b[d])) for d in D]); s = n - 1.2 * np.hypot(*(P[q, :2] - (x, y)).T); a = int(s.argmax()); u = q[D[a]]; o = np.median(P[u, :2], 0); u = q[np.hypot(*(P[q, :2] - o).T) < .24]
    return float(o[0]), float(o[1]), float(P[u, 2].max()), len(u), len(np.unique((P[u, 2] / .4).astype(int)))

HS, WS = np.arange(1.3, 12.4, .06), np.arange(-1.1, 1.101, .02)
def strips(V, x, y, z, n=6, rmax=17.):
    """(x, y) に立つ柱を、まわりの写真から、柱に沿ったまっすぐな絵（行 = 高さ HS、列 = 横のずれ WS）に切り出す"""
    import poles as PO
    i = np.array(V.t.query_ball_point((x, y), rmax), int)
    if not len(i): return []
    d = np.hypot(*(V.C[i, :2] - (x, y)).T); k = d > 2.6; i, d = i[k], d[k]
    if not len(i): return []
    k = ~V.scene.blocked(V.C[i], np.repeat(np.float64([[x, y, z + 5.]]), len(i), 0), eps=.5); i, d = i[k], d[k]; o = np.argsort(np.abs(d - 6.5)); i, d = i[o], d[o]; R = []; az = []
    for j, e in zip(i, d):
        a = math.atan2(x - V.C[j, 0], y - V.C[j, 1])
        if sum(abs(wrap(a - b)) < .12 for b in az) >= 2: continue                                # 同じ向きからの写真は 2 枚まで
        I = IMG.get(V.id[j], 'sd')
        if I is None: continue
        a_ = PO.samp(I[0], V, j, PO.strip(V, j, x, y, z, WS, HS)); az.append(a); R.append((j, float(e), a, a_))
        if len(R) >= n: break
    return R

def edges_of(a, e):
    """切り出した絵の、縦のふちの強さ（高さの帯ごと、列ごと）。明るさの対数の横の差"""
    L = np.log(cv2.GaussianBlur(a.astype(np.float32), (0, 0), max(.8, .0031 * e / .02 * .5), sigmaY=1.5) + 10); return L

def fit(V, x, y, z, H, st=None):
    """何枚もの写真で同時に合う、柱の位置と太さを探す → dict(x, y, w, q 強さ, st 切り出した絵)"""
    S = st or strips(V, x, y, z)
    if len(S) < 2: return None
    nw = len(WS); hm = min(H - .3, 9.); row = (HS > 1.6) & (HS < hm); G = []
    for j, e, a, im in S:
        L = edges_of(im, e); k = max(1, int(round(.0031 * e / .02))); d = np.zeros((len(HS), nw), np.float32); q = L[:, 2 * k:] - L[:, :-2 * k]; d[:, k:nw - k] = np.abs(q).max(-1); d = np.clip(d, 0, .5); best = None
        for sl in np.arange(-.03, .031, .01):                                                  # 傾き（写真の向きの誤差と、柱の傾き）
            sh = np.round(sl * (HS - 4.) / .02).astype(int); D = np.stack([np.roll(d[r], -sh[r]) for r in np.flatnonzero(row)]); m = len(D) // 4; E = np.mean([np.median(D[t * m:(t + 1) * m], 0) for t in range(4)], 0); v = np.sort(E)[-6:].mean()
            if best is None or v > best[0]: best = (v, E, sl)
        G.append((best[1], a, e, best[2]))
    r = np.arange(-.6, .61, .03); X_, Y_ = np.meshgrid(r, r, indexing='ij'); W = np.arange(.10, .50, .03); best = None
    for w in W:
        T = np.zeros(X_.shape); wt = 0
        for E, a, e, _ in G:
            o = X_ * math.cos(a) - Y_ * math.sin(a); f = lambda c: np.interp(c, WS, E); A, B = f(o - w / 2), f(o + w / 2); g_ = 1 / (1 + (e / 11) ** 2); mid = f(o); T += g_ * np.clip(np.minimum(A, B) + .3 * np.maximum(A, B) - .35 * mid, 0, .3); wt += g_
        T = T / wt - .02 * (X_ ** 2 + Y_ ** 2); i = np.unravel_index(T.argmax(), T.shape)
        if best is None or T[i] > best[0]: best = (float(T[i]), float(X_[i]), float(Y_[i]), float(w))
    q, dx, dy, w = best; return dict(x=x + dx, y=y + dy, w=round(w, 2), q=round(q, 3), n=len(G), sl=[round(float(g_[3]), 2) for g_ in G], st=S)

def shaft(f, H):
    """柱の上の端の高さ: 合わせた太さの両わきのふちが、下からどこまで続くか"""
    T = np.zeros(len(HS)); wt = 0
    for (j, e, a, im), sl in zip(f['st'], f['sl']):
        L = edges_of(im, e); k = max(1, int(round(.0031 * e / .02))); d = np.zeros((len(HS), len(WS)), np.float32); d[:, k:len(WS) - k] = np.abs(L[:, 2 * k:] - L[:, :-2 * k]).max(-1); o = f['off'][0] * math.cos(a) - f['off'][1] * math.sin(a); c = o + sl * (HS - 4.); q = []
        for s_ in (-.5, .5): x = np.clip(np.round((c + s_ * f['w'] * np.clip(1.15 - .035 * HS, .7, 1.1) - WS[0]) / .02).astype(int), 2, len(WS) - 3); q.append(np.max([d[np.arange(len(HS)), x + t] for t in (-2, -1, 0, 1, 2)], 0))
        g = 1 / (1 + (e / 11) ** 2); T += g * np.clip(np.minimum(*q) + .25 * np.maximum(*q), 0, .4); wt += g
    T = cv2.blur(T[None].astype(np.float32), (7, 1))[0] / max(wt, 1e-6); b = (HS > 1.6) & (HS < 5.); t = max(.045, .55 * float(np.median(T[b]))); S = np.cumsum(T - t); k = HS > 3.4; i = np.flatnonzero(k)[S[k].argmax()]; return float(HS[i]), float(np.median(T[b]))

def tall(f, hs):
    """柱の本当のてっぺん: 柱の真ん中の色が、両わき（空や壁）とちがう所が、下からどこまで続くか → (高さ, 帯ごとのちがい)"""
    T = np.zeros(len(HS)); wt = 0; R = np.arange(len(HS))
    for (j, e, a, im), sl in zip(f['st'], f['sl']):
        L = np.log(cv2.GaussianBlur(im.astype(np.float32), (0, 0), 1.2) + 10); c = f['off'][0] * math.cos(a) - f['off'][1] * math.sin(a) + sl * (HS - 4.); at = lambda d: L[R, np.clip(np.round((c + d - WS[0]) / .02).astype(int), 0, len(WS) - 1)]
        b = np.mean([at(d) for d in (-.04, 0, .04)], 0); l = np.mean([at(d) for d in (-.42, -.36, -.30)], 0); r = np.mean([at(d) for d in (.30, .36, .42)], 0); m = np.minimum(np.abs(b - l).max(-1), np.abs(b - r).max(-1)); g = 1 / (1 + (e / 11) ** 2); T += g * np.clip(m, 0, .6); wt += g
    T = cv2.blur(T[None].astype(np.float32), (5, 1))[0] / max(wt, 1e-6); k = (HS > max(2., hs - 2.6)) & (HS < hs - .3); t = max(.05, .42 * float(np.median(T[k])) if k.any() else .08); i = int(np.searchsorted(HS, hs - .3)); top = i; gap = 0
    while i < len(HS) and gap < 6: top, gap = (i, 0) if T[i] > t else (top, gap + 1); i += 1
    return float(HS[min(top, len(HS) - 1)]), T

def crop(V, j, x, y, z, w, h, n):
    import poles as PO
    I = IMG.get(V.id[j], 'sd'); return None if I is None else PO.samp(I[0], V, j, PO.strip(V, j, x, y, z, np.linspace(*w, n[0]), np.linspace(*h, n[1])))

def ground(X, Y, m=40):
    g = F.fill_nan(ras_window('gnd', X - m, Y - m, X + 250 + m, Y + 250 + m)) - H0
    return lambda x, y: g[np.clip(((Y + 250 + m - N0 - np.asarray(y)) / .5).astype(int), 0, g.shape[0] - 1), np.clip(((np.asarray(x) + E0 - X + m) / .5).astype(int), 0, g.shape[1] - 1)]

def poles(a):
    """柱の候補をまとめて、写真に合わせる"""
    import votes, charts as CH, ghosts as GH
    X, Y = a; o = f'{OUT}/net/pole/{X}_{Y}'; os.makedirs(os.path.dirname(o), exist_ok=True)
    if os.path.exists(o + '.json'): return
    t = time.time(); C, D, _ = dets(X, Y); gz = ground(X, Y); R = meet(C, D, gz, (X - E0, Y - N0, X + 250 - E0, Y + 250 - N0)) if len(D) else []; H = high(X, Y, gz); K = [(r['x'], r['y'], r['h'], r['s'], r['n'], r['w'], 0) for r in R]
    for x, y, h, n in H:
        q = [k for k in K if math.hypot(x - k[0], y - k[1]) < .8]
        if not q: K.append((x, y, h, 0, 0, [0] * 5, n))
    V = votes.Votes(X, Y, GH._tab(CH.load_cells(X, Y, fen=False), set()), m=30, n=60); L = []; pic = []
    if V.on:
        for x, y, h, s, n, w, nl in K:
            z = float(gz(np.array([x]), np.array([y]))[0]); f = fit(V, x, y, z, h)
            if f is None or f['q'] < .07: continue
            f['off'] = (f['x'] - x, f['y'] - y); hs, eb = shaft(f, h); L.append(dict(x=round(f['x'], 3), y=round(f['y'], 3), z=round(z, 2), w=f['w'], q=f['q'], np=f['n'], hb=round(h, 2), hs=round(hs, 2), eb=round(eb, 3), s=s, n=n, wd=w, nl=nl, v=[(int(q[0]), round(q[1], 1)) for q in f['st']]))
    L.sort(key=lambda r: -(r['q'] + .15 * (r['n'] > 0))); K = []
    for r in L:                                                                              # 同じ柱に寄った候補は 1 つに
        if all(math.hypot(r['x'] - k['x'], r['y'] - k['y']) > .45 for k in K): K.append(r)
    K = [r for r in K if X <= r['x'] + E0 < X + 250 and Y <= r['y'] + N0 < Y + 250]
    for r in K:
        hh = max(r['hs'], min(r['hb'], r['hs'] + 1.5)); vs = sorted(r['v'], key=lambda v: abs(v[1] - 6.5) + (4 if (r['z'] + hh - V.C[v[0], 2]) / v[1] > 1.5 else 0))[:2]; r['h'] = round(hh, 2); r['id'] = [V.id[v[0]] for v in vs]; q = []
        for v in (vs + vs)[:2]: q += [crop(V, v[0], r['x'], r['y'], r['z'], (-1.8, 1.8), (hh + 1.5, hh - 2.1), (128, 128)), cv2.resize(crop(V, v[0], r['x'], r['y'], r['z'], (-.7, .7), (hh - 2.1, max(hh - 5.6, .6)), (64, 160)), (128, 128), interpolation=cv2.INTER_AREA), crop(V, v[0], r['x'], r['y'], r['z'], (-1.8, 1.8), (hh + 1.5, 0), (64, 128))]
        pic.append(np.hstack(q)); r.pop('v')
    for i in range(0, len(pic), 64): cv2.imwrite(f'{o}_{i // 64}.png', np.vstack(pic[i:i + 64]))   # 1 行 = 1 本: (上, 幹, 全体) × 2 枚の写真
    json.dump(K, open(o + '~', 'w')); os.replace(o + '~', o + '.json'); print(X, Y, len(R), '+', len(H), '→', len(K), '本', round(time.time() - t, 1), 's', flush=True)

# ---------------------------------------------------------------- 見分け: b コンクリートの電柱 / w 木の柱 / m 金属の電話柱 / l 街灯・信号・標識 / x ちがう物
LET = 'bwmlx'; CNET, CNET2 = [os.path.join(os.path.dirname(os.path.abspath(__file__)), f) for f in ('reseau.npz', 'reseau2.npz')]
def feats(X, Y):
    """候補ごとの、小さな絵の特徴（てっぺんと幹、2 枚の写真の平均）と形の数字"""
    f = f'{OUT}/net/pole/{X}_{Y}.json'; c = f'{OUT}/net/feat/{X}_{Y}.npy'; R = json.load(open(f))
    if os.path.exists(c) and os.path.getmtime(c) > os.path.getmtime(f): return R, np.load(c)
    if not R: return R, np.zeros((0, 2 * 1280 + 12), np.float32)
    import fastnet, thingnet as TN
    if 'net' not in _C: _C['net'] = fastnet.net(TN.BACK)
    T = np.concatenate([cv2.imread(f'{OUT}/net/pole/{X}_{Y}_{i}.png') for i in range((len(R) + 63) // 64)]).reshape(len(R), 128, -1, 3); I = np.concatenate([T[:, :, a:a + 128] for a in (0, 128, 320, 448)]); x = I[..., ::-1].astype(np.float32).transpose(0, 3, 1, 2) / 255; x = np.concatenate([x, x[..., ::-1]]); y = np.concatenate([_C['net'].run(None, {'x': np.ascontiguousarray(x[i:i + 16])})[0] for i in range(0, len(x), 16)]); y = y.reshape(2, 4, len(R), -1).mean(0); y = np.concatenate([(y[0] + y[2]) / 2, (y[1] + y[3]) / 2], 1); y /= np.maximum(np.linalg.norm(y, axis=1, keepdims=True), 1e-6)
    g = np.float32([[r['w'], r['hs'] / 8, r['hb'] / 8, r['q'] * 4, r['eb'] * 5, min(r['n'], 4) / 2, min(r['s'], 3), min(r['nl'], 12) / 6, *[min(v, 3) / 2 for v in r['wd'][:2]], (r['wd'][2] + r['wd'][3]) / 2, r['wd'][4] / 2] for r in R]); y = np.concatenate([y, g], 1).astype(np.float32); os.makedirs(os.path.dirname(c), exist_ok=True); np.save(c, y); return R, y
_C = {}

HT, WT = np.arange(1.2, 13.2, .08), np.arange(-2.6, 2.601, .03)
def ridges(V, x, y, z, n=8, rmax=19.):
    """(x, y) のまわりの写真ごとに、細長い縦の物（柱）を拾う → [(写真, 方位, 距離, [(横のずれ, てっぺんの高さ, 太さ, 点数), …])]"""
    import poles as PO
    i = np.array(V.t.query_ball_point((x, y), rmax), int)
    if not len(i): return []
    d = np.hypot(*(V.C[i, :2] - (x, y)).T); k = d > 2.8; i, d = i[k], d[k]
    if not len(i): return []
    k = ~V.scene.blocked(V.C[i], np.repeat(np.float64([[x, y, z + 5.5]]), len(i), 0), eps=.5); i, d = i[k], d[k]; R = []; az = []
    for j, e in sorted(zip(i, d), key=lambda q: abs(q[1] - 8)):
        a = math.atan2(x - V.C[j, 0], y - V.C[j, 1])
        if sum(abs(wrap(a - b)) < .15 for b in az) >= 2: continue
        I = IMG.get(V.id[j], 'sd')
        if I is None: continue
        im = PO.samp(I[0], V, j, PO.strip(V, j, x, y, z, WT, HT)); L = np.log(cv2.GaussianBlur(im.astype(np.float32), (0, 0), max(.6, .0031 * e / .03 * .45)) + 10); az.append(a); best = []; nw = len(WT)
        for w in (.12, .18, .26, .36):                                                         # 太さの候補: 真ん中と、両わきの色のちがい
            hw = max(1, int(round(w * .3 / .03))); sd = max(int(round((w * .5 + .0031 * e + .03) / .03)), hw + 2); b = cv2.blur(L, (2 * hw + 1, 1)); l, r = np.roll(b, sd, 1), np.roll(b, -sd, 1); M = np.minimum(np.abs(b - l).max(-1), np.abs(b - r).max(-1)); M[:, :sd + hw] = 0; M[:, nw - sd - hw:] = 0; M = np.clip(M, 0, .5)
            for sl in (-.025, -.012, 0, .012, .025):
                sh = np.round(sl * (HT - 5.) / .03).astype(int); D = np.stack([np.roll(M[q], -sh[q]) for q in range(len(HT))]); D = cv2.blur(D, (1, 5)); on = D > .07; lo = on[(HT > 2.4) & (HT < 5.)].mean(0); ok = np.flatnonzero(lo > .55)
                for c in ok:
                    v = on[:, c]; q = int(np.searchsorted(HT, 4.)); top = q; g = 0
                    while q < len(HT) and g < 5: top, g = (q, 0) if v[q] else (top, g + 1); q += 1
                    if HT[top] < 4.2: continue
                    k = (HT > 2.4) & (HT <= HT[top]); s = float(D[k, c].mean() * v[k].mean()) * (1 - 4 * abs(sl)); best.append((s, float(WT[c] - sl * 0), float(HT[top]), w))
        best.sort(reverse=True); K = []
        for s, o, t, w in best:                                                                # 太い柱の一部（ふち）は、別の柱と数えない
            if all(abs(o - q[0]) > max(.16, q[2] * .5 + .14 + .0031 * e) and (abs(o - q[0]) > .3 or t > q[1] + .7) for q in K): K.append((o, t, w, s))
            if len(K) >= 7: break
        if K: R.append((j, a, e, K))
        if len(R) >= n: break
    return R

def settle(V, x, y, z, hint=None, nmax=3, near=2.3):
    """何枚もの写真で、柱の向きと、てっぺんの高さがそろう点を探す → [dict(x, y, top, w, n, s, d もとの候補からの距離), …]（近くの別の柱も、分けて返す）"""
    R = ridges(V, x, y, z); Q = []
    for q, (j, a, e, K) in enumerate(R):
        for o, t, w, s in K: th = a + math.atan2(o, e); Q.append((q, V.C[j, 0], V.C[j, 1], th, math.hypot(o, e), V.C[j, 2] - z, t, w, min(s / .3, 1.) / (1 + (e / 14) ** 2), e))
    if len(R) < 2 or len(Q) < 2: return []
    Q = np.array(Q); U = np.stack([np.sin(Q[:, 3]), np.cos(Q[:, 3])], 1); tn = (Q[:, 6] - Q[:, 5]) / Q[:, 4]; free = np.ones(len(Q), bool); out = []; W = np.array([1 / (1 + (r[2] / 14) ** 2) for r in R]).sum()
    def rate(P):
        d = P - Q[:, 1:3]; al = (d * U).sum(1); la = np.abs(d[:, 0] * U[:, 1] - d[:, 1] * U[:, 0]); h = Q[:, 5] + al * tn; return al, la, h
    while len(out) < nmax:
        best = None; F_ = np.flatnonzero(free)
        for a in F_:
            for b in F_:
                if Q[b, 0] <= Q[a, 0]: continue
                x_ = U[a, 0] * U[b, 1] - U[a, 1] * U[b, 0]
                if abs(x_) < .17: continue
                w = Q[b, 1:3] - Q[a, 1:3]; da = (w[0] * U[b, 1] - w[1] * U[b, 0]) / x_; P = Q[a, 1:3] + U[a] * da; r = math.hypot(P[0] - x, P[1] - y)
                if da < 2 or r > near: continue
                al, la, h = rate(P)
                if al[b] < 2 or abs(h[a] - h[b]) > .35 + .02 * (al[a] + al[b]): continue
                t = (h[a] + h[b]) / 2; m = free * (al > 1.5) * Q[:, 8] * np.exp(-(la / (.07 + .006 * al)) ** 2 / 2) * np.exp(-((h - t) / (.25 + .012 * al)) ** 2 / 2); sc = 0; n = 0; use = []
                for q in range(len(R)):
                    k = np.flatnonzero(Q[:, 0] == q); v = k[m[k].argmax()]
                    if m[v] > .06: sc += m[v]; n += 1; use.append(int(v))
                sc = sc / max(W, 1.) ** .5 + .15 * min(n, 4) - .04 * r * r + (.15 if hint and abs(t - hint) < .5 else 0) + .02 * min(t, 9)
                if best is None or sc > best[0]: best = (sc, P, t, n, use)
        if best is None or best[3] < 2: break
        s, P, t, n, use = best; use = np.array(use); N_ = np.stack([U[use, 1], -U[use, 0]], 1); g = Q[use, 8] / (.05 + .005 * Q[use, 4]) ** 2; A = (N_ * g[:, None]).T @ N_ + np.eye(2) * 1.; P = P + np.linalg.solve(A, (N_ * g[:, None]).T @ ((Q[use, 1:3] - P) * N_).sum(1)); al, la, h = rate(P); free[use] = False; out.append(dict(x=float(P[0]), y=float(P[1]), top=float(np.average(h[use], weights=Q[use, 8])), w=float(np.median(Q[use, 7] * al[use] / Q[use, 9])), n=n, of=len(R), s=round(float(s), 3), sd=round(float(np.std(h[use])), 2), d=round(math.hypot(P[0] - x, P[1] - y), 2)))
    return out

def summit(X, Y, g, m=3):
    """測量の点のうち、地面から 4 m より高い「分類なし」と「建物」の点（柱のてっぺんは、近くに家があると「建物」に入っている）→ (点 x, y, 高さ, 木)"""
    import laspy; from laspy.copc import Bounds; P = []
    for x0 in {int((X - m) // 1000), int((X + 250 + m) // 1000)}:
        for y0 in {int((Y - m) // 1000), int((Y + 250 + m) // 1000)}:
            b = (max(X - m, x0 * 1000), max(Y - m, y0 * 1000), min(X + 250 + m, x0 * 1000 + 1000), min(Y + 250 + m, y0 * 1000 + 1000)); f = lidar_path(x0 * 1000 + 500, y0 * 1000 + 500)
            if b[2] <= b[0] or b[3] <= b[1] or not os.path.exists(f): continue
            q = laspy.copc.CopcReader.open(f).query(Bounds(np.array(b[:2], float), np.array(b[2:], float))); c = np.asarray(q.classification); k = (c == 1) | (c == 6); x, y, z = np.asarray(q.x)[k] - E0, np.asarray(q.y)[k] - N0, np.asarray(q.z)[k] - H0; h = z - g(x, y); k = (h > 4) & (h < 14); P.append(np.c_[x, y, h][k])
    P = np.concatenate(P) if P else np.zeros((0, 3)); return P, cKDTree(P[:, :2]) if len(P) else None

def apex(S, x, y, top, r=1.5):
    """写真で見つけた柱のてっぺんのそばの、測量の点の小さな固まり（屋根のように広がっていない物）→ (x, y, てっぺん, 点の数) か None"""
    P, t = S
    if t is None: return None
    q = np.array(t.query_ball_point((x, y), r), int)
    if not len(q): return None
    q = q[(P[q, 2] > top - 1.15) & (P[q, 2] < top + .6)]; best = None
    for i in q:
        u = np.array(t.query_ball_point(P[i, :2], .9), int); d = np.hypot(*(P[u, :2] - P[i, :2]).T); dh = P[u, 2] - P[i, 2]; n = (d < .27) & (dh > -1.6) & (dh < .05); ring = (d > .33) & (np.abs(dh) < .45)
        if ring.sum() > 6: continue
        c = P[u[n], :2].mean(0); e = float(np.hypot(*(c - (x, y)))); k = int(n.sum())
        if k < 2 and e > .55: continue
        v = .25 * min(k, 4) - .30 * e * e - .5 * abs(P[i, 2] + .15 - top) + .1 * P[i, 2] / 10
        if best is None or v > best[0]: best = (v, float(c[0]), float(c[1]), float(P[i, 2]) + .12, k)
    return best[1:] if best and best[0] > -.35 else None

def correct(V, N, tol=1.5):
    """決まった柱 N を目印に、写真ごとの小さなずれ（横 2 方向・高さ・向き）を直す。柱の方位だけでなく、てっぺんの仰角も使う（通りにそった前後のずれが分かる）。V.C と V.R を書きかえ、{写真: [sx, sy, dz, 向き]} を返す"""
    O = {}
    for q, k in enumerate(N):
        for j, a, e, K in k['rid']:
            v = [(r[0], r[1] - k['top']) for r in K if abs(r[1] - k['top']) < 1.7 and abs(r[0]) < tol]
            if v: O.setdefault(j, []).append((a, e, k['z'] + k['top'] - V.C[j, 2], 1. if k.get('las') else .4, np.array(v), (round(k['x'], 1), round(k['y'], 1), round(k['top'], 1), k.get('las', 0))))
    out = {}; G0 = [(0., 0.)] + [(r * math.sin(t), r * math.cos(t)) for r in (.35, .8) for t in np.arange(8) * math.pi / 4]
    for j, L in O.items():
        ss = float(np.clip(1.6 * sdev(V.id[j]), .13, .55)); pr = np.diag([1 / ss ** 2, 1 / ss ** 2, 1 / .10 ** 2, 1 / .007 ** 2]); best = None
        for g in G0:
            if math.hypot(*g) > 2.2 * ss: continue
            x = np.array([g[0], g[1], 0., 0.])
            for it, soft in enumerate((2.5, 1.6, 1., 1., 1.)):
                A, b, sc = [], [], 0.; hit = 0; lw = 0
                for a, e, h, w, v, _ in L:
                    al, at = np.array([math.cos(a), -math.sin(a), 0, e]), np.array([h / e * math.sin(a), h / e * math.cos(a), -1, 0]); sl, st = .05 + .009 * e, .14 + .010 * e * (1 + (h / e) ** 2); rl, rt = v[:, 0] + al @ x, v[:, 1] - at @ x; c = (rl / sl) ** 2 + (rt / st) ** 2; i = int(c.argmin()); m = math.exp(-c[i] / 2 / soft ** 2) * w; sc += math.exp(-c[i] / 2) * w; hit += c[i] < 6; lw += w * (c[i] < 6)
                    if m > .02: A += [al * math.sqrt(m) / sl, at * math.sqrt(m) / st]; b += [-v[i, 0] * math.sqrt(m) / sl, v[i, 1] * math.sqrt(m) / st]
                if it == 4 or not A: break
                A, b = np.array(A), np.array(b); x = np.linalg.solve(A.T @ A + pr, A.T @ b)
            sc -= .12 * (math.hypot(x[0], x[1]) / ss) ** 2
            if best is None or sc > best[0]: best = (sc, x, hit, lw)
        sc, x, hit, lw = best; r = math.hypot(x[0], x[1])
        if DBG:
            print(V.id[j][:6], V.kind[j], 'ずれ', np.round(x, 3), '点 %.2f 合う %d' % (sc, hit))
            for a, e, h, w, v, u in L: rl, rt = v[:, 0] + math.cos(a) * x[0] - math.sin(a) * x[1] + e * x[3], v[:, 1] - h / e * (math.sin(a) * x[0] + math.cos(a) * x[1]) + x[2]; i = int(((rl / (.05 + .009 * e)) ** 2 + (rt / (.14 + .010 * e * (1 + (h / e) ** 2))) ** 2).argmin()); print('    ', u, '距離 %.1f' % e, '前', np.round(v[i], 2), '後', round(float(rl[i]), 2), round(float(rt[i]), 2))
        if hit == 0 or lw < .7 or (r > .6 and hit < 2): continue
        out[j] = [float(x[0]), float(x[1]), float(np.clip(x[2], -.3, .3)), float(x[3])]
    for j, (sx, sy, dz, ps) in out.items(): c, s = math.cos(ps), math.sin(ps); V.C[j] = V.C[j] + [sx, sy, dz]; V.R[j] = np.array([[c, s, 0], [-s, c, 0], [0, 0, 1.]]) @ V.R[j]      # 方位は北から時計回り: 向き + ps
    return out

def views2(V, k, rid):
    """見分けのための小さな絵（てっぺん・幹・全体 × 2 枚の写真）を、写真に写った柱の真ん中で切り出す"""
    c = []
    for j, a, e, K in rid:
        v = [r for r in K if abs(r[1] - k['top']) < 1.4 and abs(r[0]) < .8]; o = min(v, key=lambda r: abs(r[0]))[0] if v else 0.; up = (k['z'] + k['top'] - V.C[j, 2]) / e; c.append((abs(e - 7) + (4 if up > 1.5 else 0) + (0 if v else 5), j, k['x'] + math.cos(a) * o, k['y'] - math.sin(a) * o))
    if not c: return None
    c.sort(); hh = k['top']; q = []
    for _, j, x, y in (c + c)[:2] if len(c) < 2 else c[:2]:
        a = [crop(V, j, x, y, k['z'], (-1.8, 1.8), (hh + 1.5, hh - 2.1), (128, 128)), crop(V, j, x, y, k['z'], (-.7, .7), (hh - 2.1, max(hh - 5.6, .6)), (64, 160)), crop(V, j, x, y, k['z'], (-1.8, 1.8), (hh + 1.5, 0), (64, 128))]
        if a[0] is None: return None
        q += [a[0], cv2.resize(a[1], (128, 128), interpolation=cv2.INTER_AREA), a[2]]
    return np.hstack(q)

def deep(T):
    """絵の列（n, 128, 640, 3）→ 特徴"""
    import fastnet, thingnet as TN
    if 'net' not in _C: _C['net'] = fastnet.net(TN.BACK)
    I = np.concatenate([T[:, :, a:a + 128] for a in (0, 128, 320, 448)]); x = I[..., ::-1].astype(np.float32).transpose(0, 3, 1, 2) / 255; x = np.concatenate([x, x[..., ::-1]]); y = np.concatenate([_C['net'].run(None, {'x': np.ascontiguousarray(x[i:i + 16])})[0] for i in range(0, len(x), 16)]); y = y.reshape(2, 4, len(T), -1).mean(0); y = np.concatenate([(y[0] + y[2]) / 2, (y[1] + y[3]) / 2], 1); return y / np.maximum(np.linalg.norm(y, axis=1, keepdims=True), 1e-6)

def geo(T):
    """仕上げの絵（n, 128, 640, 3）で、柱が真ん中にあり、てっぺんより上には続いていないことを数にする"""
    O = []
    for t in T:
        r = []
        for a in (0, 320):
            L = np.log(cv2.GaussianBlur(t[:, a:a + 128].astype(np.float32), (0, 0), 1.) + 10); best = None; y = int(1.5 / 3.6 * 128)
            for d in range(-9, 10):
                c = 64 + d; b = L[:, c - 2:c + 3].mean(1); m = np.minimum(np.abs(b - L[:, c - 15:c - 10].mean(1)).max(-1), np.abs(b - L[:, c + 11:c + 16].mean(1)).max(-1)); lo, up = float(np.clip(m[y + 7:y + 40], 0, .5).mean()), float(np.clip(m[y - 36:y - 9], 0, .5).mean()); v = lo - .6 * up - .004 * abs(d)
                if best is None or v > best[0]: best = (v, lo, up, abs(d) / 9)
            r.append(best)
        r = np.array(r); O.append([r[:, 0].min(), r[:, 0].max(), r[:, 1].min(), r[:, 2].max(), r[:, 2].min(), r[:, 3].max()])
    return np.float32(O).reshape(-1, 6)

def mats(a, pmin=.35):
    """電柱らしい候補（poles の結果 + 見分け）を、1 本ずつ、測量の点か、写真どうしの交わりで 1 点に決める → $OUT/net/mat/X_Y.json（柱）と X_Y.jpg、$OUT/net/cor/X_Y.json（写真の直し）"""
    import votes, charts as CH, ghosts as GH
    X, Y = a; o = f'{OUT}/net/mat/{X}_{Y}'; os.makedirs(os.path.dirname(o), exist_ok=True); os.makedirs(OUT + '/net/cor', exist_ok=True)
    if os.path.exists(o + '.json') or not os.path.exists(f'{OUT}/net/pole/{X}_{Y}.json'): return
    t0 = time.time(); R, y = feats(X, Y); p = prob(y)[:, :3].sum(1) if len(R) else np.zeros(0); I = [i for i in np.argsort(-p) if p[i] > pmin]; N = []; cor = {}; pic = []
    if I:
        V = votes.Votes(X, Y, GH._tab(CH.load_cells(X, Y, fen=False), set()), m=30, n=60); gz = ground(X, Y); L = lidar(X, Y, gz); S = summit(X, Y, gz); at = lambda x, y: float(gz(np.array([x]), np.array([y]))[0])
        for i in I:                                                                            # 1 回め: 測量の点が縦に並ぶ物
            r = R[i]; q = column(L, r['x'], r['y'])
            if q and q[4] >= 4 and q[2] > 4.4 and all(math.hypot(q[0] - k['x'], q[1] - k['y']) > .4 for k in N): N.append(dict(x=q[0], y=q[1], z=at(q[0], q[1]), top=q[2], las=q[3], w=r['w']))
        for k in N: k['rid'] = ridges(V, k['x'], k['y'], k['z'])
        cor = correct(V, N) if N else {}; M = list(N)
        for turn in range(2):                                                                  # 写真の交わり（直した写真で、もう 1 回）
            N = list(M)
            for i in I:
                r = R[i]
                if any(math.hypot(r['x'] - k['x'], r['y'] - k['y']) < .8 and k.get('las', 0) > 3 for k in N): continue
                for h in settle(V, r['x'], r['y'], r['z'], r['hb'] if r['nl'] else None):
                    if h['n'] < 2 or h['sd'] > .5 or h['top'] < 4.3: continue
                    q = apex(S, h['x'], h['y'], h['top'], 1.5 if turn == 0 else .8)              # 測量の点に、てっぺんがあれば、その位置にする
                    if q: h.update(x=q[0], y=q[1], top=q[2], las=q[3], s=h['s'] + .3)
                    d = [k for k in N if math.hypot(h['x'] - k['x'], h['y'] - k['y']) < (.75 if abs(h['top'] - k['top']) < 2.5 else .4)]
                    if not d: N.append(dict(x=h['x'], y=h['y'], z=at(h['x'], h['y']), top=h['top'], w=h['w'], s=h['s'], n=h['n'], las=h.get('las', 0)))
                    elif not any(d[0] is q_ for q_ in M) and (h.get('las', 0) > 0) >= (d[0].get('las', 0) > 0) and h['s'] > d[0]['s']: d[0].update(x=h['x'], y=h['y'], z=at(h['x'], h['y']), top=h['top'], w=h['w'], s=h['s'], n=h['n'], las=h.get('las', 0))
            if turn == 0 and len(N) > len(M):
                for k in N[len(M):]: k['rid'] = ridges(V, k['x'], k['y'], k['z'])
                for j, c in correct(V, [k for k in N if k.get('las') or k['n'] > 2]).items(): b = cor.get(j, [0, 0, 0, 0]); cor[j] = [u + v for u, v in zip(b, c)]
        A = []; K = []; C_ = []
        for k in N:                                                                            # 写真の中で合う筋と、見分け
            k['rid'] = ridges(V, k['x'], k['y'], k['z']); m = []; W = 0
            for j, a_, e, Q in k['rid']:
                g = 1 / (1 + (e / 14) ** 2); W += g; v = [r for r in Q if abs(r[0]) < .34 and abs(r[1] - k['top']) < .95]
                if v: r = min(v, key=lambda r: abs(r[0]) + .3 * abs(r[1] - k['top'])); m.append((j, a_ + math.atan2(r[0], e), math.atan2(r[1] - (V.C[j, 2] - k['z']), e), g * math.exp(-(r[0] / .15) ** 2 / 2 - ((r[1] - k['top']) / .45) ** 2 / 2), r[2]))
            k['q'] = sum(v[3] for v in m) / max(W, .8); k['hit'] = m; k['np'] = len(m); k['of'] = len(k['rid']); k['w'] = float(np.median([v[4] for v in m])) if m else k['w']
            if m or k.get('las', 0) > 5:
                im = views2(V, k, k['rid'])
                if im is not None: A.append(k); pic.append(im)
        pic = np.array(pic) if pic else np.zeros((0, 128, 640, 3), np.uint8); keep = []
        if A:
            f = deep(pic); g = np.float32([[k['w'], k['top'] / 8, k['q'], min(k.get('las', 0), 12) / 6, min(k['np'], 4) / 2, k['np'] / max(k['of'], 1)] for k in A]); f = np.concatenate([f, g, geo(pic) * 4], 1); p2 = prob2(f) if os.path.exists(CNET2) else np.full((len(A), len(LET)), .3)
        for i in sorted(range(len(A)), key=lambda i: -(p2[i, :3].sum() + .5 * p2[i, 3] + .3 * A[i]['q'] + (.2 if A[i].get('las', 0) > 4 else 0))):      # 写真の中の同じ 1 本を、2 本の柱に使わない（電柱らしい物を先に）
            k = A[i]; new = [v for v in k['hit'] if not any(v[0] == u[0] and abs(wrap(v[1] - u[1])) < .02 and abs(v[2] - u[2]) < .05 for u in C_)]
            if len(new) < (1 if k.get('las', 0) > 5 else max(2, len(k['hit']) / 2)): continue
            C_ += k['hit']; keep.append(i)
        rank = lambda i: .5 * p2[i, :3].sum() + .3 * A[i]['q'] + (.6 if A[i].get('las', 0) > 3 else 0) + .25 * min(A[i]['top'], 12.) + 1e-6 * i
        near_ = lambda i, j: i != j and math.hypot(A[i]['x'] - A[j]['x'], A[i]['y'] - A[j]['y']) < 1.7 and not (A[i].get('las', 0) > 4 and A[j].get('las', 0) > 4)
        keep = [i for i in keep if not any(near_(i, j) and rank(j) > rank(i) and p2[j, :3].sum() > .3 for j in keep)]      # 柱のそばの、腕木に付いた縦の棒（がいしの金具）を、もう 1 本の柱と数えない
        keep = [i for i in keep if X <= A[i]['x'] + E0 < X + 250 and Y <= A[i]['y'] + N0 < Y + 250]
        N = []; pic = pic[keep]
        if keep:
            np.save(o + '.npy', f[keep].astype(np.float32))
            for i in keep: k = A[i]; N.append(dict(x=round(k['x'], 3), y=round(k['y'], 3), z=round(k['z'], 2), top=round(k['top'], 2), w=round(k['w'], 2), las=int(k.get('las', 0)), np=k['np'], of=k['of'], q=round(k['q'], 2), p=[round(float(v), 2) for v in p2[i]]))
        cor = {V.id[j]: [round(v, 4) for v in c] for j, c in cor.items()}
    if len(pic): cv2.imwrite(o + '.jpg', np.vstack(list(pic[:200])), [1, 88])
    json.dump(cor, open(f'{OUT}/net/cor/{X}_{Y}.json', 'w')); json.dump(N, open(o + '~', 'w')); os.replace(o + '~', o + '.json'); print(X, Y, len(I), '→', len(N), '本（測量の点', sum(k['las'] > 0 for k in N), '）写真の直し', len(cor), round(time.time() - t0, 1), 's', flush=True)

def fitlr(A, L, F_, nx, out, l2=2.):
    """特徴 A と名札 L から、見分けの重みを決める。5 つの場所の組に分けて当たり方を見る"""
    A, L = np.array(A), np.array(L); C = len(LET); m, s = A.mean(0), A.std(0) + 1e-3; s[:-nx] = np.maximum(s[:-nx], np.median(s[:-nx])); Z = (A - m) / s; Z[:, :-nx] /= 36; Z[:, -nx:] /= 5; G = np.array([(q[0] * 7 + q[1] * 13) % 5 for q in F_])
    def solve(k):
        W = np.zeros((Z.shape[1] + 1, C)); x = np.c_[Z[k], np.ones(k.sum())]; T = np.eye(C)[L[k]]; v = np.zeros_like(W); cw = (1 / np.maximum(T.sum(0), 4) ** .5)[L[k]]; cw = cw / cw.mean()
        for t in range(700): p = x @ W; p = np.exp(p - p.max(1, keepdims=True)); p /= p.sum(1, keepdims=True); g = x.T @ ((p - T) * cw[:, None]) / len(x); g[:-1] += l2 * 1e-3 * W[:-1]; v = .9 * v - 1.2 * g; W += v
        return W
    P = np.zeros((len(L), C))
    for q in range(5):
        k = G != q
        if (~k).any(): p = np.c_[Z[~k], np.ones((~k).sum())] @ solve(k); p = np.exp(p - p.max(1, keepdims=True)); P[~k] = p / p.sum(1, keepdims=True)
    y = P.argmax(1); print('名札', dict(zip(LET, np.bincount(L, minlength=C).tolist())), '当たり %.3f' % (y == L).mean(), '電柱か %.3f' % ((P[:, :3].sum(1) > .5) == (L < 3)).mean()); M = np.zeros((C, C), int); np.add.at(M, (L, y), 1); print(M); np.savez_compressed(out, W=solve(np.ones(len(L), bool)).astype(np.float32), m=m.astype(np.float32), s=s.astype(np.float32))

def train():
    import glob
    A, L, F_ = [], [], []
    for f in sorted(glob.glob(f'{OUT}/net/lab/*.json')):
        J = json.load(open(f))
        for o, c in zip(J['o'], J['l']):
            if c not in LET: continue
            R, y = feats(*map(int, o['f'].split('_'))); k = [i for i, r in enumerate(R) if abs(r['x'] - o['x']) < .06 and abs(r['y'] - o['y']) < .06]
            if k: A.append(y[k[0]]); L.append(LET.index(c)); F_.append((int(o['x'] // 60), int(o['y'] // 60)))
    fitlr(A, L, F_, 12, CNET); A, L, F_ = [], [], []
    for f in sorted(glob.glob(f'{OUT}/net/lab2/*.npz')):                                       # 仕上げの絵の名札（特徴ごと保存してある）
        J = np.load(f)
        for y, c, (x_, y_) in zip(J['f'], str(J['l']), J['xy']):
            if c in LET: A.append(y); L.append(LET.index(c)); F_.append((int(x_ // 60), int(y_ // 60)))
    if A: fitlr(A, L, F_, 12, CNET2)

def prob(y, f=None, nx=12):
    f = f or CNET
    if f not in _C: _C[f] = dict(np.load(f))
    q = _C[f]; Z = (y - q['m']) / q['s']; Z[:, :-nx] /= 36; Z[:, -nx:] /= 5; p = np.c_[Z, np.ones(len(Z))] @ q['W']; p = np.exp(p - p.max(1, keepdims=True)); return p / p.sum(1, keepdims=True)

def prob2(y): return prob(y, CNET2, 12)

if __name__ == '__main__':
    from multiprocessing import Pool
    mode, n = sys.argv[1], int(sys.argv[2])
    if mode == 'train': train(); sys.exit()
    L = [tuple(map(int, a.split(','))) for a in sys.argv[3:]]
    with Pool(n) as p: list(p.imap_unordered({'sweep': sweep, 'poles': poles, 'mats': mats}[mode], L, chunksize=1))
    print('ALLDONE')
