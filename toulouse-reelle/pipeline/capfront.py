"""市庁舎（キャピトル）の正面。点群で測った奥行きと、正面写真から読んだ縁の位置で立体に組み、同じ写真を貼る。
写真: Diego Delso, delso.photo, "Capitolio, Toulouse, Francia, 2023-01-07, DD 01.jpg", CC BY-SA 4.0（Wikimedia Commons）
座標: 広場の (u, v)（u = 東 = 建物の中へ、v = 北）と、高さ z（海抜 − 130 m）。長さは m。
build() … $OUT/game/t/capi.json（形）と capi.webp（写真から人・車・街灯を消した絵）"""
import sys, os, json, base64, math
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import numpy as np, cv2, shapely, shapely.ops, shapely.geometry as sg
import capitole as C
from common import OUT, WORK
SRC = [f'{WORK}/raw/capi/dd01_full.jpg', f'{WORK}/raw/capi/dd01.jpg']      # 元の大きさがあれば、そちらを使う
# 写真のカメラ: 点群の目印と、石畳の線の重なりで求めた（位置 u v z、焦点 x y、中心 x y、向き。写真の幅を 2400 とした値）
CAM = np.array([-.495166, -13.613552, 14.541177, 1083.0188, 1064.2634, 1204.9769, 662.6843, -.0052573, .0239710, -.0028404])
AX, PN, PS = -12.66, 32.2, -57.52                                          # 左右の対称の軸: 正面全体、北の張り出し、南の張り出し

def proj(P):
    """(…, 3) の (u, v, z) → 写真の上の位置（幅 2400 とした px）"""
    u0, v0, z0, fx, fy, cx, cy, ya, pi, ro = CAM; F, R, U = P[..., 0] - u0, v0 - P[..., 1], P[..., 2] - z0; c, s = math.cos(ya), math.sin(ya); F, R = F * c + R * s, -F * s + R * c; c, s = math.cos(pi), math.sin(pi); F, U = F * c + U * s, -F * s + U * c; c, s = math.cos(ro), math.sin(ro); R, U = R * c + U * s, -R * s + U * c
    return np.stack([cx + fx * R / F, cy - fy * U / F], -1)

# ---------------------------------------------------------------- 平面の線（v, u）。北の張り出しの真ん中から、正面の真ん中まで。残りは折り返し
_GN = [(PN, 47.74), (28.4, 47.74), (28.0, 47.93), (27.5, 48.25), (26.8, 48.62), (26.1, 49.0), (25.5, 49.36), (25.0, 49.72), (24.6, 50.0), (24.4, 50.15), (4.3, 50.15), (3.9, 50.08), (3.5, 49.95), (2.2, 49.92), (1.9, 50.02), (-.35, 50.1), (-.6, 49.7), (-1.0, 49.2), (-1.4, 48.8), (-1.7, 48.65), (-2.38, 48.6), (-2.42, 47.72)]
_WN = [(PN, 48.2), (28.4, 48.2), (28.0, 48.4), (27.4, 48.67), (26.8, 48.98), (26.1, 49.3), (25.5, 49.7), (25.0, 50.13), (24.45, 50.5), (24.2, 50.7), (4.1, 50.7), (3.7, 50.45), (3.4, 50.4), (2.0, 50.4), (-.45, 50.42), (-.8, 50.05), (-1.2, 49.5), (-1.6, 49.15), (-2.0, 49.02)]
END = 41.05                                                                # 北の角（南は折り返し）
def _plan(p): p = [(2 * PN - a, b) for a, b in p[1:] if a > 23] + [(END + .3, p[9][1])] + p; return np.array(sorted(p + [(2 * AX - a, b) for a, b in p]))
G, W = _plan(_GN), _plan(_WN); G[:, 1] += np.interp(G[:, 0], [-30, -20], [-.02, 0])
def at(p, v): return np.interp(v, p[:, 0], p[:, 1])

# ---------------------------------------------------------------- 形の入れ物
KIND = dict(foto=0, glas=1, zinc=2, stone=3, iron=4, gold=5, lamp=6, blue=7, wood=8)
def src(S):
    """絵を取る場所。強く曲がった両端は、張り出しの反対側（同じ造り）を裏返して使う"""
    S = np.array(S, float); v = S[..., 1]; S[..., 1] = np.where(v > 36.95, 2 * PN - v, np.where(v < 2 * AX - 36.95, 2 * PS - v, v)); return S
class Mesh:
    def __init__(s): s.P, s.S, s.K, s.I, s.n, s.win = [], [], [], [], 0, []
    def add(s, P, I, k='foto', S=None):
        """P: 頂点 (u, v, z)、S: 絵を取る場所（省くと P）"""
        P = np.asarray(P, float).reshape(-1, 3); I = np.asarray(I, int).reshape(-1, 3)
        if not len(I): return
        s.P.append(P); s.S.append(src(P if S is None else np.asarray(S, float).reshape(-1, 3))); s.K.append(np.full(len(P), k if isinstance(k, int) else KIND[k])); s.I.append(I + s.n); s.n += len(P)
    def grid(s, P, k='foto', S=None, close=False):
        """(m, n, 3) の格子"""
        m, n = P.shape[:2]; J = np.arange(m * n).reshape(m, n); J = np.c_[J, J[:, :1]] if close else J; a, b, c, d = J[:-1, :-1].ravel(), J[:-1, 1:].ravel(), J[1:, 1:].ravel(), J[1:, :-1].ravel(); s.add(P, np.r_[np.c_[a, b, c], np.c_[a, c, d]], k, S)
    def box(s, u0, u1, v0, v1, z0, z1, k='foto', S=None):
        """前（u0 側）・左右・上・下の面。S = 絵を取る点（前の面の (v, z) → (u, v, z) の関数）"""
        for a, b, c, d in (((u0, v0, z0), (u0, v1, z0), (u0, v1, z1), (u0, v0, z1)), ((u0, v0, z0), (u0, v0, z1), (u1, v0, z1), (u1, v0, z0)), ((u0, v1, z0), (u1, v1, z0), (u1, v1, z1), (u0, v1, z1)), ((u0, v0, z1), (u0, v1, z1), (u1, v1, z1), (u1, v0, z1)), ((u0, v0, z0), (u1, v0, z0), (u1, v1, z0), (u0, v1, z0))):
            Q = np.array([a, b, c, d], float); T = Q if S is None else S(Q); s.add(Q, [(0, 1, 2), (0, 2, 3)], k, T)

def tris(p):
    """多角形（穴つき）→ 頂点と三角形"""
    V, I, n = [], [], 0
    for g in getattr(p, 'geoms', [p]):
        if g.geom_type != 'Polygon' or g.area < 1e-6: continue
        for t in shapely.constrained_delaunay_triangles(g).geoms: V.append(np.array(t.exterior.coords)[:3]); I.append((n, n + 1, n + 2)); n += 3
    if not V: return np.zeros((0, 2)), np.zeros((0, 3), int)
    V = np.concatenate(V); q, i, j = np.unique(np.round(V * 1e4).astype(np.int64), axis=0, return_index=True, return_inverse=True); return V[i], j.ravel()[np.array(I)]
def cuts(p, a, b, step=.45):
    """曲がった所で面を割る v の位置"""
    q = p[:, 0]; k = np.abs(np.diff(np.diff(p[:, 1]) / np.maximum(np.diff(q), 1e-6))) > .02; c = q[1:-1][k]; c = np.unique(np.r_[c, *[np.arange(x, y, step) for x, y in ((24.4, 28.4), (36., 40.), (2 * AX - 28.4, 2 * AX - 24.4), (2 * AX - 40., 2 * AX - 36.), (-1.7, -.4), (2 * AX + .4, 2 * AX + 1.7))]]); return np.sort(c[(c > a + .02) & (c < b - .02)])
def lerp(a, b, t): return a + (b - a) * t
def seen(v, uf, ub):
    """手前の面（uf）の縁 v を通る視線が、奥の面（ub）に当たる所"""
    return CAM[1] + (v - CAM[1]) * (ub - CAM[0]) / (uf - CAM[0])

def sheet(M, poly, p, e, clip=None, fit=None, k='foto', extra=()):
    """面: (v, z) の多角形を、平面の線 p から e だけ前に出した面に置く。
    clip = (v の下限, 上限): 柱のかげで写真に写っていない所は、見えている縁の色をのばす。fit = ((v0, v1), (z0, z1)) → ((v0', v1'), (z0', z1')): 絵を縮めて合わせる"""
    a, _, b, _ = poly.bounds; c = list(cuts(p, a, b)) + [q for q in extra if a + .01 < q < b - .01] + ([q for q in clip if a + .01 < q < b - .01] if clip else []); c = np.unique(np.r_[a - 1, c, b + 1])
    for x, y in zip(c[:-1], c[1:]):
        V, I = tris(poly.intersection(sg.box(x, -9, y, 99)) if len(c) > 2 else poly)
        if not len(I): continue
        P = np.c_[at(p, V[:, 0]) - e, V]; S = P.copy()
        if clip: S[:, 1] = np.clip(S[:, 1], *clip); S[:, 0] = at(p, S[:, 1]) - e
        if fit: (a0, a1), (b0, b1) = fit[0]; (c0, c1), (d0, d1) = fit[1]; S[:, 1] = c0 + (S[:, 1] - a0) / (a1 - a0) * (c1 - c0); S[:, 2] = d0 + (S[:, 2] - b0) / (b1 - b0) * (d1 - d0); S[:, 0] = at(p, S[:, 1]) - e
        M.add(P, I, k, S)

def rim(M, L, p, e0, e1, c=None, inset=.03, k='foto', closed=False, mirror=True):
    """縁の厚み: 線 L（(v, z) の列）を e0（前）から e1（奥）まで。見えない側は、軸 c の反対側の見える面を裏返して使う。c がなければ前の縁の色"""
    L = np.asarray(L, float); L = np.r_[L, L[:1]] if closed else L
    for a, b in zip(L[:-1], L[1:]):
        if np.hypot(*(b - a)) < 1e-4: continue
        Q = np.array([(at(p, a[0]) - e0, *a), (at(p, b[0]) - e0, *b), (at(p, b[0]) - e1, *b), (at(p, a[0]) - e1, *a)]); m = Q.mean(0); d = b - a; n = np.array([0, -d[1], d[0]]); n /= np.linalg.norm(n); mid = L.mean(0) if c is None else np.array([c, L[:, 1].mean()])
        if c is None:                                          # 出っぱりの側面: 前の面の、縁のすぐ内側の色
            q = Q.copy(); g = np.array([mid[0] - m[1], mid[1] - m[2]]); g = g / max(np.hypot(*g), 1e-6) * inset; q[:, 0] = at(p, q[:, 1]) - e0; q[:, 1:] += g; M.add(Q, [(0, 1, 2), (0, 2, 3)], k, q); continue
        if n[1:] @ (mid - m[1:]) < 0: n = -n                   # くぼみ: 内向き
        vis = n @ (CAM[:3] - m) > 0; S = Q.copy()
        if not vis and abs(n[1]) > .5 and mirror: S[:, 1] = 2 * c - S[:, 1]; S[:, 0] = at(p, S[:, 1]) - np.array([e0, e0, e1, e1])
        elif not vis: S[2:, 0] = S[:2, 0][::-1]
        M.add(Q, [(0, 1, 2), (0, 2, 3)], k, S)

def arc(a, b, zs, za, n=10, pw=2.):
    """v が a → b、肩の高さ zs、頂の高さ za の弓形（点の列）"""
    t = np.linspace(-1, 1, n + 1); return np.c_[lerp(a, b, (t + 1) / 2), zs + (za - zs) * np.maximum(1 - np.abs(t) ** pw, 0) ** (1 / pw)]
def door(a, b, z0, zs, za, n=10, pw=2.): return sg.Polygon(np.r_[[(a, z0)], arc(a, b, zs, za, n, pw), [(b, z0)]])
def line(q): return np.array(q.exterior.coords)[:-1]

def sweep(M, L, prof, k='foto', S=None, ends=True, top=None):
    """断面 prof = [(前へ e, 高さ z) …]（下から上へ、上の面は奥へ）を、平面の線 L = [(v, u) …] に沿って通す。top = 上を向いた面（写真に写らない）の種類"""
    L = np.asarray(L, float); d = np.diff(L, axis=0); d /= np.maximum(np.hypot(*d.T), 1e-9)[:, None]; n = np.c_[d[:, 1], -d[:, 0]] * (1 if d[:, 0].sum() > 0 else -1)      # (v, u) の向き。前 = u の小さい方
    a, b = np.r_[n[:1], n], np.r_[n, n[-1:]]; m = a + b; m /= np.maximum((m * m).sum(1, keepdims=True) / 2, .35); E = np.array([q[0] for q in prof]); Z = np.array([q[1] for q in prof])
    P = np.stack([L[:, None, 1] + m[:, None, 1] * E, L[:, None, 0] + m[:, None, 0] * E, np.broadcast_to(Z, (len(L), len(E)))], -1); T = P if S is None else S(P)
    for j in range(len(E) - 1):
        up = Z[j + 1] - Z[j] < (E[j] - E[j + 1]) * 1.2 and E[j + 1] < E[j] - .02
        if up and top: M.grid(P[:, j:j + 2], top)
        elif up: q = T[:, j:j + 2].copy(); q[:, 1] = q[:, 0]; q[..., 2] -= .02; M.grid(P[:, j:j + 2], k, q)
        else: M.grid(P[:, j:j + 2], k, T[:, j:j + 2])
    if ends:
        for i, o in ((0, 1), (-1, -1)):
            q = P[i]; V, I = tris(sg.Polygon(np.c_[E, Z]).buffer(0)); w = np.stack([np.interp(V[:, 0], [0, 1], [L[i, 1], L[i, 1] + m[i, 1]]), np.interp(V[:, 0], [0, 1], [L[i, 0], L[i, 0] + m[i, 0]]), V[:, 1]], -1); w[:, 0] = L[i, 1] + m[i, 1] * V[:, 0]; w[:, 1] = L[i, 0] + m[i, 0] * V[:, 0]; t = w.copy(); t[:, 0] = P[i, :, 0].min(); M.add(w, I, k, t)

def bump(M, c, w, z0, z1, u, e, n=8, flat=0.):
    """丸くふくらんだ飾り（かなめ石の顔・紋章）。u = 付け根の面、e = 高さ"""
    s, t = np.meshgrid(np.linspace(-1, 1, n + 1), np.linspace(-1, 1, n + 1)); r = np.maximum(np.abs(s), np.abs(t)); q = np.hypot(s, t); f = np.where(q > 0, r / np.maximum(q, 1e-9), 1); x, y = s * f, t * f; h = np.sqrt(np.maximum(1 - (x * x + y * y), 0)); P = np.stack([(u(c + x * w / 2) if callable(u) else u) - e * h + .01, c + x * w / 2, (z0 + z1) / 2 + y * (z1 - z0) / 2], -1); M.grid(P)

# ---------------------------------------------------------------- 寸法（写真を、点群で測った奥行きの面に写して読んだもの）
# 1 階の柱の面の縁（v の大きい方, 小さい方）
PIER = [(36.97, 33.31), (31.09, 27.43), (24.93, 23.33), (20.77, 19.15), (16.58, 15.03), (12.41, 10.90), (8.21, 6.72), (4.04, 1.90), (-1.01, -5.32), (-8.07, -10.45), (-14.87, -17.22), (-19.97, -24.31), (-27.24, -29.38), (-32.20, -33.62), (-36.40, -37.87), (-40.60, -42.10), (-44.80, -46.28), (-48.97, -50.30), (-52.83, -56.22), (-58.80, -62.21)]
# 1 階の窓（枠の外の縁）
W1 = [(33.32, 31.12), (27.30, 25.40), (23.23, 21.07), (19.03, 16.87), (14.85, 12.72), (10.67, 8.52), (6.50, 4.36), (1.47, -.73), (-5.63, -7.75), (-17.51, -19.67), (-24.66, -26.78), (-29.78, -31.90), (-42.42, -44.53), (-46.60, -48.72), (-50.80, -52.70)]
D1 = [(-33.62, -36.40), (-37.87, -40.60), (-56.22, -58.80)]                # 茶色の扉（劇場の入口）
W2 = [(33.32, 31.07), (27.25, 25.42), (23.32, 21.10), (19.10, 16.88), (14.90, 12.70), (10.73, 8.53), (6.55, 4.37), (1.45, -.77), (-5.62, -7.78), (-17.55, -19.67), (-24.60, -26.78), (-29.77, -31.93), (-33.98, -36.18), (-38.23, -40.45), (-42.42, -44.62), (-46.62, -48.83), (-50.80, -52.68), (-56.55, -58.75)]
W3 = [(33.30, 31.15), (27.25, 25.45), (23.28, 21.13), (19.07, 16.93), (14.87, 12.75), (10.68, 8.57), (6.52, 4.40), (1.43, -.72), (-5.63, -7.77), (-17.57, -19.68), (-24.63, -26.77), (-29.78, -31.93), (-34.03, -36.17), (-38.27, -40.43), (-42.47, -44.62), (-46.68, -48.85), (-50.80, -52.70), (-56.63, -58.78)]
# 付け柱
PIL = [(36.80, 35.05), (34.77, 33.64), (30.62, 29.57), (29.27, 27.58), (24.93, 23.76), (20.57, 19.54), (16.37, 15.37), (12.19, 11.20), (8.02, 7.03), (3.75, 2.13), (-1.38, -2.72), (-22.60, -23.95), (-27.50, -29.17), (-32.50, -33.45), (-36.70, -37.68), (-40.93, -41.93), (-45.12, -46.13), (-49.30, -50.33), (-53.08, -54.76), (-55.10, -56.11), (-59.15, -60.27), (-60.56, -62.35)]
COL = [-3.22, -4.47, -8.72, -10.12, -15.20, -16.60, -20.85, -22.10]        # 中央の 8 本の丸い柱の軸
MD = (-10.95, -14.36)                                                      # 正面の大扉
for _L, _p in ((W1, 1), (W2, 1), (W3, 1), (PIL, 1)):                       # 両端の、曲がった所の窓と柱（張り出しの反対側と同じ造り）
    n, s = [q for q in _L if 23.5 < q[0] < 28 or 23.5 < q[1] < 27.7], [q for q in _L if -53 < q[1] and q[0] < -48.9 and q[0] > -53.2]
    if _L is PIL: n, s = [(24.93, 23.76)], [(-49.30, -50.33)]
    _L[:0] = [(2 * PN - b, 2 * PN - a) for a, b in n]; _L += [(2 * PS - b, 2 * PS - a) for a, b in s]
PIER = [(END, 39.47)] + PIER + [(-64.74, 2 * AX - END)]

def windows(L): return [(a, b, (a + b) / 2) for a, b in L]
def pane(M, q, p, e0, e1, win=False):
    """ガラスと窓わく。前の縁（e0）にかくれて写っていない分だけ、絵を横と縦に縮めて合わせる"""
    b, z0, a, z1 = q.bounds; m = (a + b) / 2; uf, ub = at(p, m) - e0, at(p, m) - e1; lo, hi = (max(b, seen(b, uf, ub)), a) if m > CAM[1] else (b, min(a, seen(a, uf, ub))); f = (ub - CAM[0]) / (uf - CAM[0]); zl, zh = max(z0, CAM[2] + (z0 - CAM[2]) * f), min(z1, CAM[2] + (z1 - CAM[2]) * f); sheet(M, q, p, e1, fit=(((b, a), (z0, z1)), ((lo + .02, hi - .02), (zl + .02, zh - .01))), k=(M.win.append(1) or 31 + len(M.win)) if win else 'glas')            # 窓には 1 つずつ番号（32〜）をつける（夜の明かり）

def ground(M):
    """1 階: 帯のある柱の面、窓のくぼみ、扉、石の腰掛け"""
    e = 2 * AX - END; body = sg.box(e, 12.0, END, 18.78); H = []; doors = [d for d in D1]; gaps = [(p[1], q[0]) for p, q in zip(PIER[:-1], PIER[1:])]
    for a, b in gaps:
        c = (a + b) / 2; w = next((w for w in W1 if w[1] > b - .4 and w[0] < a + .4), None); d = next((d for d in doors if abs((d[0] + d[1]) / 2 - c) < .4), None)
        if w:
            h = door(a, b, 12.0, 17.15, 18.14, 14); H.append(h); m = (w[0] + w[1]) / 2; o = door(w[0] - .28, w[1] + .28, 14.68, 17.33, 17.83, 12); vis = tuple(sorted((seen(b, at(G, b), at(G, b) + .33), a) if c > CAM[1] else (b, seen(a, at(G, a), at(G, a) + .33))))
            sheet(M, h.difference(o), G, -.33, clip=(vis[0] + .03, vis[1] - .03)); rim(M, line(h)[1:-1] if False else line(h), G, 0, -.33, c); rim(M, line(o), G, -.33, -.68, m); pane(M, o, G, -.33, -.68, True)
            u = at(G, c); s = lambda Q: np.c_[np.minimum(Q[:, 0], u + .02), Q[:, 1:]]                      # 腰掛け: 前に .05 m 出た板と、3 つの足
            for x, y, z0, z1 in [(b + .02, a - .02, 12.86, 13.0)] + [(k - .09, k + .09, 12.2, 12.87) for k in (b + .32, c, a - .32)]: M.box(np.interp((x + y) / 2, G[:, 0], G[:, 1]) - (.06 if z1 > 12.9 else -.05), at(G, (x + y) / 2) + .33, x, y, z0, z1, S=s)
        elif d: h = door(d[0], d[1], 12.0, 16.78, 18.14, 14, 2.); H.append(h); rim(M, line(h), G, 0, -.5, c); pane(M, h, G, 0, -.5)
        else: h = door(MD[0], MD[1], 12.0, 18.22, 18.64, 12); H.append(h); rim(M, line(h), G, 0, -.6, c); pane(M, h, G, 0, -.6)
    sheet(M, body.difference(shapely.union_all(H)), G, 0.)
    for a, b in [((p[1] + q[0]) / 2, 0) for p, q in zip(PIER[:-1], PIER[1:])]:
        if abs(a - AX) > 1: big = abs(a - PN) < 1 or abs(a - PS) < 1; bump(M, a, .95 if big else .66, 18.05, 19.0 if big else 18.74, lambda v: at(G, v), .2)

def upper(M):
    """2・3 階: れんがの面、窓のまわりの石わく、付け柱、丸い柱、柱の台"""
    e = 2 * AX - END; body = sg.box(e, 19.3, END, 28.75); H = []; P = sorted(PIL); wins = [(w, door(w[0], w[1], 19.3, 23.95, 24.42, 12), door(w[0] - .3, w[1] + .3, 19.3, 23.74, 24.05, 12)) for w in W2] + [(w, door(w[0], w[1], 25.36, 28.02, 28.36, 12), door(w[0] - .29, w[1] + .29, 25.62, 27.62, 27.93, 12)) for w in W3]
    m = (AX + 1.55, AX - 1.55); wins.append((m, door(m[0], m[1], 20.0, 23.95, 25.55, 14), door(m[0] - .37, m[1] + .37, 20.0, 23.95, 25.12, 14)))
    for w, o, i in wins:
        H.append(o); c = (w[0] + w[1]) / 2; sheet(M, o.difference(i), W, .09); rim(M, line(o), W, .09, 0); rim(M, line(i), W, .09, -.36, c); pane(M, i, W, .09, -.36, True)
        z = o.bounds[3]
        if z < 25: bump(M, c, 1.05, z - .32, z + .42, lambda v: at(W, v) - .05, .22)
        elif z > 28: bump(M, c, .74, z - .42, z + .22, lambda v: at(W, v) - .05, .24)
        else: bump(M, c, .95, z - .3, z + .34, lambda v: at(W, v) - .05, .25)
    # れんがの面は、付け柱の間ごとに。柱のかげは縁の色をのばす
    wall = body.difference(shapely.union_all(H)); q = [e] + [x for p in P for x in (p[1], p[0])] + [END]
    for lo, hi in zip(q[::2], q[1::2]):
        if hi - lo < .05: continue
        a, b = seen(lo, at(W, lo) - .2, at(W, lo)) if lo > CAM[1] else lo, seen(hi, at(W, hi) - .2, at(W, hi)) if hi < CAM[1] else hi; part = wall.intersection(sg.box(lo - .02, 0, hi + .02, 99))
        if hi - lo < 15: sheet(M, part, W, 0., clip=(a + .03, b - .03)); continue
        # 中央: 丸い柱の後ろは石積み。隣の付け柱の絵を使う
        S = [(min(x, y) - .72, max(x, y) + .72) for x, y in zip(COL[::2], COL[1::2])]; z = shapely.union_all([sg.box(x, 0, y, 99) for x, y in S]); sheet(M, part.difference(z), W, 0., extra=[t for s in S for t in s])
        for x, y in S:
            n = 2; g = np.linspace(x, y, n + 1); r = PIL[[k for k, t in enumerate(PIL) if abs(t[0] + 1.38) < .1][0]] if (x + y) / 2 > AX else [t for t in PIL if abs(t[0] + 22.6) < .1][0]
            for i in range(n): t = part.intersection(sg.box(g[i], 0, g[i + 1], 99)); sheet(M, t, W, 0., fit=(((g[i], g[i + 1]), (0, 1)), ((r[1] + .06, r[0] - .06), (0, 1))))
    for a, b in P: shaft(M, a, b)
    for v in COL: column(M, v)
    plinths(M)

def shaft(M, a, b):
    """付け柱: 台の繰形・柱身・柱頭（渦巻き）"""
    x = sorted({b, *cuts(W, b, a), a}); F = lambda v, e: at(W, v) - e
    for lv, w, e in (((21.0, 27.78), 0, .2),):
        sheet(M, sg.box(b - w, lv[0], a + w, lv[1]), W, e); rim(M, [(a + w, lv[0]), (a + w, lv[1])], W, e, 0, None); rim(M, [(b - w, lv[0]), (b - w, lv[1])], W, e, 0, None)
    for prof, w in (([(.50, 20.66), (.46, 20.72), (.45, 20.80), (.36, 20.86), (.36, 20.93), (.20, 21.01)], (.16, .16, .13, .10, .10, 0.)), ([(.20, 27.70), (.27, 27.85), (.30, 28.05), (.44, 28.22), (.46, 28.42), (.42, 28.52), (.44, 28.56), (.44, 28.70)], (0., .05, .07, .14, .15, .13, .15, .15))):
        rows = []
        for (e, z), g in zip(prof, w):
            v = np.r_[b - g, np.clip(x, b - g, a + g)[1:-1], a + g]; rows.append(np.c_[np.r_[at(W, b) - 0., at(W, v) - e, at(W, a) - 0.], np.r_[b - g, v, a + g], np.full(len(v) + 2, z)])
        P = np.array(rows); S = P.copy(); S[:, 0] = S[:, 1]; S[:, 0, 1] += .02; S[:, -1] = S[:, -2]; S[:, -1, 1] -= .02; M.grid(P, S=S); e = P[-1, 1:-1]; q = e.copy(); q[:, 0] = at(W, e[:, 1]); M.grid(np.stack([e, q]), 'stone')

def column(M, v0):
    """丸い柱: 写真に写っている前の半分を、後ろにも裏返して使う"""
    uc = 48.52; a = np.radians(np.arange(0, 361, 18)); prof = [(.60, 20.66), (.60, 20.76), (.58, 20.84), (.52, 20.88), (.54, 20.95), (.47, 21.02), (.455, 21.1), (.455, 23.2), (.44, 25.4), (.405, 27.3), (.395, 27.7), (.46, 27.76), (.46, 27.98), (.42, 28.02)]
    dv = np.array([uc - CAM[0], v0 - CAM[1]]); dv /= np.hypot(*dv); rows, T = [], []
    for r, z in prof: rows.append(np.c_[uc - r * np.cos(a), v0 + r * np.sin(a), np.full(len(a), z)]); w = np.sin(a) * np.where(np.cos(a) < 0, 1, 1); T.append(np.c_[np.full(len(a), uc - .1), v0 + r * .93 * w, np.full(len(a), z)])
    M.grid(np.array(rows), S=np.array(T))
    # 柱頭: 四角い板と、前後の渦巻き
    P = []
    for e, g, z in ((.40, .42, 27.95), (.48, .50, 28.12), (.60, .62, 28.26), (.60, .64, 28.46), (.55, .57, 28.52), (.60, .62, 28.55), (.60, .62, 28.68)): P.append([(uc - e, v0 - g, z), (uc - e, v0 + g, z), (uc + e, v0 + g, z), (uc + e, v0 - g, z)])
    P = np.array(P); S = P.copy(); S[..., 0] = uc - .5; S[:, 2, 1], S[:, 3, 1] = v0 - .3, v0 + .3; M.grid(P, S=S, close=True); M.add(P[-1], [(0, 1, 2), (0, 2, 3)], 'stone')

def plinths(M):
    """柱の台（2 階の足もとの石）と、間の手すり"""
    P = sorted((b - .12, a + .12) for a, b in PIL); L = []
    for a, b in P:
        if L and a - L[-1][1] < .7: L[-1][1] = b
        else: L.append([a, b])
    for x, y in zip(COL[::2], COL[1::2]): L.append([min(x, y) - .72, max(x, y) + .72])
    L = sorted(L); Q = []
    for a, b in L:
        if Q and a < Q[-1][1] + .35: Q[-1][1] = max(b, Q[-1][1])
        else: Q.append([a, b])
    Q[0][0], Q[-1][1] = 2 * AX - END + .1, END - .1
    for a, b in Q:
        sheet(M, sg.box(a, 19.3, b, 20.67), G, -.02); rim(M, [(a, 19.3), (a, 20.67)], G, -.02, -.62, None); rim(M, [(b, 19.3), (b, 20.67)], G, -.02, -.62, None); x = sorted({a, *cuts(G, a, b), b}); x = [q for q in x]
        g = np.array([[(at(G, v) + .02, v, 20.67) for v in x], [(at(W, v) + .1, v, 20.67) for v in x]]); s = g.copy(); s[1] = s[0]; s[..., 2] -= .04; M.grid(g, S=s)
    for (_, a), (b, _) in zip(Q[:-1], Q[1:]):                  # 手すり: 金の飾りのついた黒い鉄
        if a < AX < b: continue
        sheet(M, sg.box(a + .01, 19.47, b - .01, 20.44), G, -.05); x = np.linspace(a, b, 7)
        for z0, z1, e in ((20.42, 20.47, .0),): g = np.array([[(at(G, v) + .01, v, z0) for v in x], [(at(G, v) + .01, v, z1) for v in x], [(at(G, v) + .07, v, z1) for v in x], [(at(G, v) + .07, v, z0) for v in x]]); M.grid(g, 'iron')

# ---------------------------------------------------------------- 軒・手すり壁・破風
def fline():
    """帯（れんが・大理石）の面の線: 付け柱の面にそろい、中央では丸い柱の上まで前に出る"""
    x = 9.86; o = [(v, u - .2) for v, u in W if abs(v - AX) > x + .01 and v < END + .01 and v > 2 * AX - END - .01]; e = [(END, at(W, END) - .2), (2 * AX - END, at(W, 2 * AX - END) - .2)]; q = [(AX + x, 48.82), (AX + x, 48.1), (AX - x, 48.1), (AX - x, 48.82)]; n = sorted([t for t in o if t[0] > AX] + [e[0]]); s = sorted([t for t in o if t[0] < AX] + [e[1]]); return s + q[::-1] + n
def corner(L, d=1.6):
    """両端で、横の壁の方へ回りこませる"""
    return [(L[0][0], L[0][1] + d)] + L + [(L[-1][0], L[-1][1] + d)]
def moved(L, e):
    """線を前へ e だけ平行にずらす"""
    L = np.asarray(L, float); d = np.diff(L, axis=0); d /= np.hypot(*d.T)[:, None]; n = np.c_[d[:, 1], -d[:, 0]]; m = np.r_[n[:1], n] + np.r_[n, n[-1:]]; m /= np.maximum((m * m).sum(1, keepdims=True) / 2, .35); return L + m * e
def part(L, a, b):
    """線のうち v が a〜b の部分"""
    L = np.asarray(L, float); f = lambda v: (v, float(np.interp(v, L[:, 0], L[:, 1]))); return [f(a)] + [tuple(q) for q in L if a + .02 < q[0] < b - .02] + [f(b)]
PED = [(20.28, 19.48), (16.11, 15.32), (11.98, 11.19), (7.79, 7.02)]       # 手すり壁の小さな柱（北）。南は折り返し
def bands(M):
    """腰の帯（2 階の床の高さ）・柱の上の帯・軒"""
    L = [tuple(q) for q in G if 2 * AX - END <= q[0] <= END]; L = [(2 * AX - END, at(G, 2 * AX - END))] + L + [(END, at(G, END))]; L = [q for i, q in enumerate(L) if not i or q[0] - L[i - 1][0] > 1e-3]
    pr = [(0, 18.74), (.05, 18.77), (.06, 18.86), (.0, 18.88), (.02, 19.03), (.10, 19.07), (.24, 19.15), (.42, 19.19), (.52, 19.23), (.55, 19.28), (.55, 19.40), (.0, 19.49), (-.6, 19.50)]
    sweep(M, corner(L)[:1] + part(L, L[0][0], AX - 2.5), pr, top='stone'); sweep(M, part(L, AX + 2.5, L[-1][0]) + corner(L)[-1:], pr, top='stone')
    F = fline(); FC = corner(F); sweep(M, FC, [(-.24, 28.55), (.0, 28.55), (.0, 28.72), (.03, 28.73), (.03, 28.88), (.06, 28.89), (.07, 28.95), (.17, 29.0), (.2, 29.07), (.2, 29.11), (0, 29.13), (0, 29.76), (.05, 29.80), (.08, 29.87), (.14, 29.88), (.14, 30.07), (.22, 30.10), (.30, 30.12)], top='stone')
    sweep(M, FC, [(.30, 30.12), (.74, 30.06), (.76, 30.28), (.80, 30.33), (.88, 30.45), (.93, 30.50), (.93, 30.54), (.1, 30.84), (-.12, 30.92)], top='zinc'); return F

def parapet(M, F):
    """軒の上の手すり壁。翼の部分には、細長い穴が並ぶ"""
    Q = np.array(moved(F, -.1)); p = Q[np.argsort(Q[:, 0], kind='stable')]; z0, z1 = 30.80, 32.52; th = .34
    N = [(28.25, 25.0), (24.0, 20.28), (2 * PN - 25.0, 2 * PN - 28.25)] + [(a[1], b[0]) for a, b in zip(PED[:-1], PED[1:])] + [(7.02, 3.62), (2.12, -1.55)]; sp = []
    for a, b in N: sp += [(a, b), (2 * AX - b, 2 * AX - a)]
    for a, b in sp:
        holed = 3.0 < (a + b) / 2 < 23.9 or 3.0 < 2 * AX - (a + b) / 2 < 23.9; f = sg.box(b, z0, a, z1); H = []
        if holed:
            n = 7; c = (a + b) / 2; w = (a - b - .30) / n; H = [sg.LineString([(c + (i - 3) * w, 31.62), (c + (i - 3) * w, 32.17)]).buffer(.112, quad_segs=3) for i in range(n)]
        o = f.difference(shapely.union_all(H)) if H else f; sheet(M, o, p, 0.); sheet(M, o, p, -th)
        for h in H: rim(M, line(h), p, 0, -th, h.centroid.x)
        L = part(p, b, a); sweep(M, L, [(0, 32.46), (.05, 32.50), (.08, 32.54), (.08, 32.64), (-th - .06, 32.64), (-th - .06, 32.5)], ends=False, top='stone')
    for a, b in PED + [(24.35, 24.0)] * 0:
        for x, y in ((b, a), (2 * AX - a, 2 * AX - b)): u = at(p, (x + y) / 2); s = lambda T, u=u, x=x, y=y: np.c_[np.minimum(T[:, 0], u - .09), np.clip(T[:, 1], x + .03, y - .03), np.minimum(T[:, 2], 32.66)]; M.box(u - .1, u + .44, x, y, z0, 32.60, S=s); M.box(u - .15, u + .48, x - .05, y + .05, 32.58, 32.70, S=s)
    # 像ののる、大きめの台
    for x, y, zt, d, uu in ((2.12, 3.62, 32.72, .55, 0), (23.9, 25.1, 32.80, .75, 50.2), (2 * PN - 25.1, 2 * PN - 23.9, 32.80, .75, 50.2), (-3.1, -1.5, 32.98, .9, 0)):
        for a, b in ((x, y), (2 * AX - y, 2 * AX - x)): u = uu or min(at(p, a), at(p, b)); s = lambda T, u=u, x=a, y=b: np.c_[np.minimum(T[:, 0], u - .06), np.clip(T[:, 1], x + .04, y - .04), T[:, 2]]; M.box(u - .07, u + d, a, b, z0, zt - .1, S=s); M.box(u - .13, u + d + .05, a - .06, b + .06, zt - .12, zt, S=s)

def attic(M):
    """破風の後ろの低い壁（屋根のふち）"""
    for a, b, u, zt in ((2 * AX + 3.05, -3.05, 49.02, 32.86), (PN - 4.45, PN + 4.45, 48.17, 32.76), (PS - 4.45, PS + 4.45, 48.17, 32.76)):
        f = lambda T, u=u, a=a, b=b: np.c_[np.minimum(T[:, 0], u), np.clip(T[:, 1], a + .05, b - .05), T[:, 2]]; M.box(u, 51.5, a, b, 30.6, zt - .06, S=f); q = np.array([(u - .05, a - .05), (51.5, a - .05), (51.5, b + .05), (u - .05, b + .05)]); M.grid(np.stack([np.c_[q, np.full(4, zt - .08)], np.c_[q, np.full(4, zt)]]), 'stone', close=True); M.add(np.c_[q, np.full(4, zt)], [(0, 1, 2), (0, 2, 3)], 'zinc')
def rake(M, L, uf, prof, n, back):
    """斜めや弓形の軒: 上の縁の線 L（v, z）に、断面 prof = [(前へ e, 縁に直角に測った深さ)]"""
    L = np.asarray(L, float); d = np.gradient(L, axis=0) if len(L) > 3 else np.diff(L, axis=0)[[0, -1][:len(L)]] if len(L) == 2 else None
    if d is None: q = np.diff(L, axis=0); q /= np.hypot(*q.T)[:, None]; m = np.r_[q[:1], q] + np.r_[q, q[-1:]]; m /= np.maximum((m * m).sum(1, keepdims=True) / 2, .3); nn = np.c_[m[:, 1], -m[:, 0]]
    else: q = d / np.hypot(*d.T)[:, None]; nn = np.c_[q[:, 1], -q[:, 0]]
    if nn[:, 1].mean() > 0: nn = -nn
    P = np.stack([np.broadcast_to([uf - e for e, _ in prof], (len(L), len(prof))), L[:, :1] + nn[:, :1] * [h for _, h in prof], L[:, 1:] + nn[:, 1:] * [h for _, h in prof]], -1); M.grid(P); t = np.stack([P[:, -1], P[:, -1] * [0, 1, 1] + [back, 0, .05]], 1); M.grid(t, 'zinc')
RK = [(-.12, 1.0), (.03, .97), (.08, .90), (.13, .89), (.13, .70), (.2, .66), (.28, .63), (.66, .58), (.68, .36), (.74, .28), (.80, .10), (.82, .04), (.82, 0)]
def pediments(M):
    """中央の三角の破風と、左右の弓形の破風"""
    L = [(AX + 10.5, 30.42), (AX, 34.72), (AX - 10.5, 30.42)]; rake(M, L, 48.1, RK, 0, 49.3); s = (34.72 - 30.42) / 10.5; T = sg.Polygon([(AX + 9.6, 30.45), (AX, 30.45 + 9.6 * s - .55), (AX - 9.6, 30.45)]); relief(M, T, 48.22, .16)
    for c in (PN - .15, PS + .02):
        R, h = 5.96, 2.32; zc = 32.74 - R; a = np.linspace(-.915, .915, 25); L = np.c_[c + R * np.sin(a), zc + R * np.cos(a)]; rake(M, L, 48.0, RK, 0, 49.0); r = R - .95; b = np.linspace(-1.1, 1.1, 25); q = np.c_[c + r * np.sin(b), zc + r * np.cos(b)]; q = q[q[:, 1] > 30.4]; relief(M, sg.Polygon(np.r_[q, [(q[-1, 0], 30.4), (q[0, 0], 30.4)]]), 48.1, .14)

# ---------------------------------------------------------------- 写真から立体の像・浮き彫り
_IM = {}
def image():
    if 'a' not in _IM: f = next(q for q in SRC if os.path.exists(q)); a = cv2.imread(f); s = 7680 / a.shape[1]; a = cv2.resize(a, None, fx=s, fy=s, interpolation=cv2.INTER_AREA) if s < 1 else a; _IM['a'], _IM['s'] = a, a.shape[1] / 2400.
    return _IM['a'], _IM['s']
def ortho(u, v0, v1, z0, z1, k, a=None):
    """平面 u（数、または v の関数）に写した絵。行 0 = 上、列 0 = v1（北）"""
    b, s = image(); a = b if a is None else a; V, Z = np.meshgrid(v1 - (np.arange(int(round((v1 - v0) * k))) + .5) / k, z1 - (np.arange(int(round((z1 - z0) * k))) + .5) / k); U = u(V) if callable(u) else np.full(V.shape, float(u)); q = proj(np.stack([U, V, Z], -1)) * s - .5; return cv2.remap(a, q[..., 0].astype(np.float32), q[..., 1].astype(np.float32), cv2.INTER_AREA if k * 1.3 < s * 17 else cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE)
def scatter(p, d):
    """多角形の縁と中に、間隔 d で点を置いて三角形にする"""
    from scipy.spatial import Delaunay
    p = p.simplify(d * .22); R = [np.array(sg.LinearRing(r.coords).segmentize(d * 1.1).coords)[:-1] for g in getattr(p, 'geoms', [p]) for r in [g.exterior, *g.interiors]]; x0, y0, x1, y1 = p.bounds; X, Y = np.meshgrid(np.arange(x0, x1, d), np.arange(y0, y1, d * .87)); X[1::2] += d / 2; I = np.c_[X.ravel(), Y.ravel()]; I = I[shapely.contains_xy(p.buffer(-d * .45), I)]; B = np.concatenate(R); V = np.r_[B, I]; T = Delaunay(V).simplices; return V, T[shapely.contains_xy(p.buffer(1e-4), V[T].mean(1))], len(B)
def relief(M, poly, u, e, d=.16):
    """浮き彫り: 白い石の部分を、れんがの面から e だけ持ち上げる"""
    k = 40; v0, z0, v1, z1 = poly.bounds; a = ortho(u, v0, v1, z0, z1, k).astype(np.float32); m = ((a[..., 2] - a[..., 0] < 46) & (a.mean(-1) > 105)).astype(np.uint8); m = cv2.morphologyEx(cv2.morphologyEx(m, cv2.MORPH_OPEN, np.ones((5, 5))), cv2.MORPH_CLOSE, np.ones((9, 9))); n, l, s, _ = cv2.connectedComponentsWithStats(m); m = np.isin(l, [i for i in range(1, n) if s[i, 4] > k * k * .25]).astype(np.uint8); g = cv2.cvtColor(a, cv2.COLOR_BGR2GRAY); h = np.minimum(cv2.distanceTransform(m, cv2.DIST_L2, 5) / k / .12, 1) * e; h += m * np.clip(cv2.GaussianBlur(g, (0, 0), 1.5) - cv2.GaussianBlur(g, (0, 0), 9), -30, 30) / 30 * .07
    V, I, _ = scatter(poly, d); x, y = (v1 - V[:, 0]) * k - .5, (z1 - V[:, 1]) * k - .5; H = cv2.remap(cv2.GaussianBlur(h, (0, 0), 1.2), x.astype(np.float32)[None], y.astype(np.float32)[None], cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)[0]; M.add(np.c_[u - np.maximum(H, 0), V], I, S=np.c_[np.full(len(V), u), V])
def skymask(a):
    """空でない所"""
    b = a.astype(np.float32); lo = b.min(-1); sky = (lo > 196) & (b[..., 2] - b[..., 0] < 9); g = cv2.cvtColor(a, cv2.COLOR_BGR2GRAY).astype(np.float32); sky &= np.abs(g - cv2.GaussianBlur(g, (0, 0), 3)) < 9; n, l = cv2.connectedComponents(sky.astype(np.uint8), connectivity=4); keep = set(np.unique(l[0])) - {0}; return ~np.isin(l, list(keep))
STAT = [  # 像: v の範囲、下の線の高さ（数 or (v, z) の線）、上の限り、面 u、厚み
    (AX - 4.1, AX + 4.2, [(AX + 4.3, 32.9), (AX, 34.6), (AX - 4.3, 32.9)], 38.2, 48.55, .75), (-5.7, -3.45, [(-5.75, 31.5), (-3.4, 30.8)], 35.6, 48.95, .6), (-22.35, -20.2, [(-22.4, 30.8), (-20.1, 31.5)], 35.6, 48.95, .6),
    (27.6, 35.9, [(35.95, 31.1), (34, 32.2), (PN - .15, 32.6), (30.2, 32.2), (27.55, 31.0)], 35.9, 48.6, .65), (-61.6, -53.2, [(-53.1, 31.0), (-55.6, 32.2), (PS, 32.65), (-59.5, 32.2), (-61.7, 31.1)], 35.9, 48.6, .65),
    (2.05, 3.7, 32.62, 34.7, 50.95, .45), (-29.05, -27.3, 32.62, 34.8, 50.95, .45), (23.7, 25.6, 32.78, 34.8, 50.65, .45), (-50.95, -49.0, 32.78, 34.6, 50.65, .45), (-2.95, -1.5, 32.9, 34.6, 49.85, .45), (-23.9, -22.35, 32.9, 34.6, 49.85, .45)]
def statues(M):
    """屋根の上の石の像: 輪郭は写真から、ふくらみは輪郭からの距離と明暗から"""
    k = 40
    for a, b, base, zt, u, th in STAT:
        zb = base if np.ndim(base) == 0 else min(q[1] for q in base); im = ortho(u, a, b, zb - .1, zt, k); m = skymask(im).astype(np.uint8); V, Z = np.meshgrid(b - (np.arange(im.shape[1]) + .5) / k, zt - (np.arange(im.shape[0]) + .5) / k)
        if np.ndim(base): q = np.array(sorted(base)); m &= Z > np.interp(V, q[:, 0], q[:, 1])
        else: m &= Z > base
        m = cv2.morphologyEx(cv2.morphologyEx(m, cv2.MORPH_CLOSE, np.ones((5, 5))), cv2.MORPH_OPEN, np.ones((3, 3))); n, l, s, _ = cv2.connectedComponentsWithStats(m); m = np.isin(l, [i for i in range(1, n) if s[i, 4] > k * k * .2 and s[i, 1] + s[i, 3] > im.shape[0] * .5]).astype(np.uint8); C_, H_ = cv2.findContours(m, cv2.RETR_CCOMP, cv2.CHAIN_APPROX_NONE); P = []
        for i, c in enumerate(C_):
            if len(c) < 20 or H_[0][i][3] >= 0: continue
            ho = [C_[j][:, 0] for j in range(len(C_)) if H_[0][j][3] == i and len(C_[j]) > 24]; w = lambda c: np.c_[b - (c[:, 0] + .5) / k, zt - (c[:, 1] + .5) / k]; P.append(sg.Polygon(w(c[:, 0]), [w(h) for h in ho]).buffer(.012).buffer(0))
        if not P: print('  像なし', a, b); continue
        p = shapely.union_all(P); g = cv2.cvtColor(im, cv2.COLOR_BGR2GRAY).astype(np.float32); D = cv2.distanceTransform(m, cv2.DIST_L2, 5) / k; t = np.clip(D / th, 0, 1); h = th * np.sqrt(np.maximum(1 - (1 - t) ** 2, 0)) + m * np.clip(cv2.GaussianBlur(g, (0, 0), 1.6) - cv2.GaussianBlur(g, (0, 0), 10), -35, 35) / 35 * .10 * np.minimum(D / .08, 1)
        V, I, nb = scatter(p, .11); x, y = (b - V[:, 0]) * k - .5, (zt - V[:, 1]) * k - .5; f = lambda q: cv2.remap(q.astype(np.float32), x.astype(np.float32)[None], y.astype(np.float32)[None], cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)[0]; H = f(cv2.GaussianBlur(h, (0, 0), 1.)); H[:nb] = 0; S = np.c_[np.full(len(V), u), V]; q = V[:nb] + 0.; c = np.array(shapely.get_coordinates(shapely.line_interpolate_point(sg.LineString(), 0)) if False else [[p.centroid.x, p.centroid.y]])
        inn = p.buffer(-.05); near = np.array([shapely.get_coordinates(shapely.ops.nearest_points(inn, sg.Point(t))[0])[0] for t in q]) if not inn.is_empty else q; S[:nb, 1:] = near; M.add(np.c_[u - H, V], I, S=S); Hb = f(np.minimum(D, th * .8)); Hb[:nb] = 0; M.add(np.c_[u + Hb, V], I[:, ::-1], S=S)
        if a in (23.7, -50.95): c = PN if a > 0 else PS; f = [1, -1, 1] * np.ones(3) ; o = [0, 2 * c, 0]; M.add(np.c_[u - H, V] * f + o, I[:, ::-1], S=S); M.add(np.c_[u + Hb, V] * f + o, I, S=S)

# ---------------------------------------------------------------- 写真から人・車・街灯・旗を消す
_B = lambda a, b, c, d: [(a, c), (b, c), (b, d), (a, d)]
HIDE = [_B(*q) for q in [  # 1 階の柱の面に写した位置: v0, v1, z0, z1
    (27.35, 33.95, 11.5, 14.78), (22.45, 27.6, 11.5, 13.42), (17.25, 19.0, 11.5, 14.08), (16.05, 16.75, 11.5, 13.4), (-1.88, -.76, 11.5, 13.9), (-43.95, -42.12, 11.5, 14.12), (-45.9, -45.1, 11.5, 13.75), (-52.5, -46.2, 11.5, 13.72), (-50.0, -48.6, 13.6, 14.1), (-59.7, -58.05, 11.5, 14.45), (-65.2, -61.0, 11.5, 14.6), (-66.6, -65., 11.5, 14.1),
    (34.95, 36.65, 16.85, 18.86), (29.5, 30.75, 16.85, 18.86), (19.95, 21.05, 16.85, 18.86), (15.8, 16.8, 16.85, 18.86), (11.6, 12.55, 16.85, 18.86), (7.4, 8.3, 16.85, 18.86), (2.9, 3.65, 16.85, 18.86), (-4.0, -3.35, 16.85, 18.86), (-9.65, -8.95, 16.85, 18.86), (-16.15, -15.45, 16.85, 18.86), (-21.9, -21.15, 16.85, 18.86), (-28.9, -28.1, 16.85, 18.86), (-33.72, -32.8, 16.85, 18.86), (-37.95, -36.95, 16.85, 18.86), (-42.25, -41.2, 16.85, 18.86), (-46.5, -45.35, 16.85, 18.86), (-56.05, -54.7, 16.85, 18.86), (-61.75, -60.35, 16.85, 18.86)]]
# 旗と竿（丸い柱の面 u 48.1 に写した位置）
FLAGS = [[(-9.53, 22.3), (-9.6, 22.6), (-10.6, 24.0), (-10.7, 24.15), (-10.82, 24.1), (-10.83, 22.4), (-10.72, 21.7), (-10.6, 21.62), (-9.72, 21.45)], [(-2.84, 20.45), (-3.12, 20.75), (-3.18, 21.52), (-3.38, 21.52), (-3.42, 21.3), (-3.66, 21.97), (-3.8, 21.97), (-3.88, 20.95), (-3.98, 20.55), (-4.1, 20.55), (-4.33, 21.0), (-4.52, 21.55), (-4.7, 21.88), (-4.86, 21.88), (-4.62, 21.25), (-4.32, 20.55), (-4.26, 20.3), (-4.24, 19.75), (-4.0, 19.60), (-2.88, 19.56), (-2.9, 20.1), (-2.84, 20.2)], [(-20.58, 20.55), (-20.72, 21.05), (-20.91, 21.57), (-21.33, 21.98), (-21.52, 22.02), (-21.52, 20.62), (-21.62, 20.52), (-21.86, 21.05), (-22.18, 21.83), (-22.36, 21.83), (-22.38, 20.38), (-21.92, 20.23), (-21.9, 19.7), (-21.6, 19.58), (-21.1, 19.46), (-20.88, 19.58), (-20.82, 20.0), (-20.70, 20.2)]]
MID = [[(-12.3, 24.3), (-11.95, 23.62), (-11.6, 22.97), (-11.24, 22.27), (-11.28, 22.1), (-11.56, 21.9), (-11.6, 21.65), (-11.82, 21.25), (-12.25, 21.28), (-12.58, 21.9)], [(-12.37, 24.55), (-12.6, 24.55), (-12.74, 21.1), (-12.52, 21.1)], [(-10.66, 24.36), (-10.97, 24.36), (-11.16, 23.2), (-11.5, 21.08), (-11.26, 21.08), (-10.9, 23.2), (-10.72, 23.2)], [(-14.52, 24.37), (-14.3, 24.37), (-14.2, 23.9), (-14.08, 23.15), (-13.91, 22.55), (-13.5, 22.15), (-13.73, 21.8), (-13.84, 21.4), (-13.8, 21.08), (-14.0, 21.08), (-14.1, 21.5), (-14.24, 22.0), (-14.32, 22.96), (-14.52, 23.9)]]
def _elems():
    """1 階の部品（柱の面・窓の間・扉）: 種類, v の下, 上"""
    E = []; P = [p for p in PIER if -62.3 < p[1] and p[0] < 37]
    for p, q in zip(P[:-1], P[1:]):
        E.append(('p', p[1], p[0])); c = (p[1] + q[0]) / 2; d = next((d for d in D1 if abs(sum(d) / 2 - c) < .4), None)
        if abs(c - AX) > 1: E.append(('d', d[1], d[0]) if d else ('b', q[0], p[1]))
    E.append(('p', P[-1][1], P[-1][0])); return E
SH = [(-3.72, -2.87), (-5.04, -4.2), (-9.24, -8.36), (-10.7, -9.76), (-15.54, -14.63), (-16.99, -16.08), (-21.11, -20.2), (-22.5, -21.55)]
ECOL = [('s', *q) for q in SH] + [('g', b[1], a[0]) for a, b in zip(SH[::2], SH[1::2])] + [('w', -10.98, -10.7), ('w', -14.63, -14.35)]
def fill(R, L, E, v1, z1, k):
    """平らに直した絵 R の、囲み L を埋める。戻り値: 直した絵, 直した所, 見つからなかった所"""
    h, w = R.shape[:2]; bad = np.zeros((h, w), np.uint8); out = R.copy(); done = np.zeros((h, w), np.float32); X = lambda v: (v1 - v) * k; Y = lambda z: (z1 - z) * k; pts = [np.round(np.c_[X(np.array(p)[:, 0]), Y(np.array(p)[:, 1])]).astype(np.int32) for p in L]; rest = np.zeros((h, w), np.uint8)
    for p in pts: cv2.fillPoly(bad, [p], 1)
    for p in pts:
        one = np.zeros((h, w), np.uint8); cv2.fillPoly(one, [p], 1); (px0, py0), (px1, py1) = np.maximum(p.min(0), 0), np.minimum(p.max(0), [w, h])
        for kd, b, c in E:
            x0, x1, y0, y1 = max(px0, int(X(c))), min(px1, int(np.ceil(X(b)))), py0, py1
            if x1 - x0 < .03 * k: continue
            m = int(.45 * k); X0, X1, Y0, Y1 = max(int(X(c)), x0 - m, 0), min(int(X(b)), x1 + m, w), max(0, y0 - m), min(h, y1 + m); T = R[Y0:Y1, X0:X1]; tb = bad[Y0:Y1, X0:X1] > 0; core = one[Y0:Y1, X0:X1] > 0; best = None; gx, gy = np.meshgrid(np.arange(X0, X1), np.arange(Y0, Y1)); vv = v1 - gx / k; ys = gy.astype(np.float32); cand = []
            if not core.any(): continue
            for kd2, b2, c2 in E:
                if kd2 != kd or not .8 < (c2 - b2) / (c - b) < 1.25: continue
                f = (vv - b) / (c - b); cand += [(b2 + f * (c2 - b2), 1.), (c2 - f * (c2 - b2), 1.)]
            for sh in np.arange(-2.2, 2.21, .1) if kd == 'p' else (): cand.append((np.where((vv + sh > b + .03) & (vv + sh < c - .03), vv + sh, 1e3), 1.25))   # 同じ面の中を横へずらす
            for src_, pen in cand:
                xs = ((v1 - src_) * k).astype(np.float32); S = cv2.remap(R, xs, ys, cv2.INTER_LINEAR); sb = cv2.remap(bad, xs, ys, cv2.INTER_NEAREST, borderValue=1) > 0
                if (sb & core).sum() > .004 * core.sum(): continue
                ring = ~tb & ~sb
                if ring.sum() < 150: continue
                g = np.clip(T[ring].mean(0) / np.maximum(S[ring].mean(0), 1), .7, 1.4); e = np.abs(T[ring] - S[ring] * g).mean() * pen
                if best is None or e < best[0]: best = (e, S * g)
            if best is None: rest[Y0:Y1, X0:X1] |= core; continue
            al = np.maximum(cv2.GaussianBlur(core.astype(np.float32), (0, 0), .025 * k), core)[..., None]; out[Y0:Y1, X0:X1] = out[Y0:Y1, X0:X1] * (1 - al) + best[1] * al; done[Y0:Y1, X0:X1] = np.maximum(done[Y0:Y1, X0:X1], al[..., 0])
    left = (bad > 0) & (done < .5); return out, done, left
def clean():
    """写真 → 人などを消した写真。同じ造りの場所のうち、まわりの模様がいちばん合う所を写して埋める"""
    a, s = image(); a = a.copy(); k = 80; v0, v1, z0, z1 = -66.8, 41.4, 11.5, 19.2; g = lambda v: at(G, v); R = ortho(g, v0, v1, z0, z1, k).astype(np.float32); out, done, left = fill(R, HIDE, _elems(), v1, z1, k); back(a, s, out, done, g, v0, v1, z0, z1, k)
    k = 90; v0, v1, z0, z1 = -23.6, -1.8, 19.0, 25.2; f = lambda v: np.full(np.shape(v), 48.1); R = ortho(f, v0, v1, z0, z1, k, a).astype(np.float32); out, done, left = fill(R, FLAGS, ECOL, v1, z1, k)
    # 中央の窓: 左右の反対側を裏返して埋め、両方ともかくれた細い所は、まわりからにじませる
    h, w = R.shape[:2]; X = lambda v: (v1 - v) * k; Y = lambda z: (z1 - z) * k; M = np.zeros((h, w), np.uint8)
    for p in MID: q = np.array(p); cv2.fillPoly(M, [np.round(np.c_[X(q[:, 0]), Y(q[:, 1])]).astype(np.int32)], 1)
    M = cv2.dilate(M, np.ones((9, 9))); M |= left.astype(np.uint8); ax = X(-12.67); gx, gy = np.meshgrid(np.arange(w, dtype=np.float32), np.arange(h, dtype=np.float32)); xm = (2 * ax - gx).astype(np.float32); S = cv2.remap(out, xm, gy, cv2.INTER_LINEAR); sb = cv2.remap(M, xm, gy, cv2.INTER_NEAREST) > 0; c = np.abs(gx - ax) < 1.72 * k; use = (M > 0) & ~sb & c; ring = (cv2.dilate(M, np.ones((25, 25))) > 0) & (M == 0) & ~sb & c; S *= np.clip(out[ring].mean(0) / S[ring].mean(0), .8, 1.25); out[use] = S[use]; M[use] = 0
    for x in np.nonzero(M.any(0))[0]:                          # たての線（石わく・窓わく）は、上と下のきれいな所からつなぐ
        m = M[:, x] > 0; y = np.arange(h); g = y[~m]; up = np.maximum.accumulate(np.where(m, -1, y)); dn = np.minimum.accumulate(np.where(m, h, y)[::-1])[::-1]; q = y[m]; u_, d_ = np.maximum(up[m], 0), np.minimum(dn[m], h - 1); t = ((q - u_) / np.maximum(d_ - u_, 1))[:, None]; av = lambda i, s_: np.mean([out[np.clip(i + s_ * j, 0, h - 1), x] for j in range(3, 15, 3)], 0); out[q, x] = av(u_, -1) * (1 - t) + av(d_, 1) * t
    al = np.zeros((h, w), np.float32); al[(use) | (M > 0)] = 1; al = np.maximum(al, done); al = np.maximum(al, cv2.GaussianBlur(al, (0, 0), 1.5)); back(a, s, out, al, f, v0, v1, z0, z1, k); return a
def back(a, s, I, al, U, v0, v1, z0, z1, k):
    """平らに直した絵 I を、もとの写真 a へ書き戻す（al = 書き戻す割合）"""
    y, x = np.nonzero(al > .004)
    if not len(x): return
    V, Z = v1 - (np.r_[x.min(), x.max(), x.min(), x.max()] + .5) / k, z1 - (np.r_[y.min(), y.min(), y.max(), y.max()] + .5) / k; q = proj(np.c_[U(V), V, Z]) * s; X0, Y0 = np.maximum(np.floor(q.min(0)).astype(int) - 3, 0); X1, Y1 = np.minimum(np.ceil(q.max(0)).astype(int) + 4, [a.shape[1], a.shape[0]]); gx, gy = np.meshgrid(np.arange(X0, X1), np.arange(Y0, Y1)); d = ray((gx + .5) / s, (gy + .5) / s); u = np.full(gx.shape, float(np.mean(U(V))))
    for _ in range(12): t = (u - CAM[0]) / d[..., 0]; v = CAM[1] + d[..., 1] * t; u = .5 * u + .5 * U(v)
    z = CAM[2] + d[..., 2] * t; xs, ys = ((v1 - v) * k - .5).astype(np.float32), ((z1 - z) * k - .5).astype(np.float32); A = cv2.remap(al, xs, ys, cv2.INTER_LINEAR, borderValue=0)[..., None]; J = cv2.remap(I.astype(np.float32), xs, ys, cv2.INTER_AREA, borderMode=cv2.BORDER_REPLICATE); a[Y0:Y1, X0:X1] = np.clip(a[Y0:Y1, X0:X1] * (1 - A) + J * A + .5, 0, 255).astype(np.uint8)
def ray(x, y):
    """写真の点（幅 2400 とした px）→ 視線の向き（u の成分が正）"""
    u0, v0, z0, fx, fy, cx, cy, ya, pi, ro = CAM; F = np.ones(np.shape(x)); R, U = (x - cx) / fx, (cy - y) / fy; c, s = math.cos(ro), -math.sin(ro); R, U = R * c + U * s, -R * s + U * c; c, s = math.cos(pi), -math.sin(pi); F, U = F * c + U * s, -F * s + U * c; c, s = math.cos(ya), -math.sin(ya); F, R = F * c + R * s, -F * s + R * c; return np.stack([F, -R, U], -1)

# ---------------------------------------------------------------- 中央の張り出し（露台）・時計・壁の街灯・旗
LAMPS = [34.95, 29.43, 19.96, 15.80, 11.65, 7.46, 2.97, -3.98, -9.34]; LAMPS += [2 * AX - v if v < 20 else PS - (v - PN) for v in LAMPS]
def tube(M, P, r, k='iron', n=5):
    """点の列に沿った丸い棒"""
    P = np.asarray(P, float); d = np.gradient(P, axis=0); d /= np.linalg.norm(d, axis=1)[:, None]; up = np.where(np.abs(d[:, 2:]) > .9, np.array([[1., 0, 0]]), np.array([[0, 0, 1.]])); a = np.cross(d, up); a /= np.linalg.norm(a, axis=1)[:, None]; b = np.cross(d, a); t = np.linspace(0, 2 * np.pi, n + 1)[:-1]; r = np.broadcast_to(r, len(P))[:, None, None]; M.grid(P[:, None] + r * (a[:, None] * np.cos(t)[None, :, None] + b[:, None] * np.sin(t)[None, :, None]), k, close=True)
def lathe(M, c, prof, k, n=6, ph=0.):
    """軸のまわりに回した形。prof = [(半径, 高さ)…]"""
    t = np.linspace(0, 2 * np.pi, n + 1)[:-1] + ph; M.grid(np.array([[(c[0] + r * math.cos(q), c[1] + r * math.sin(q), c[2] + z) for q in t] for r, z in prof]), k, close=True)
def lanterns(M):
    """壁から腕でつるした街灯: 渦巻きの腕と、六角のガラスの灯"""
    for v in LAMPS:
        u0 = at(G, v); u = u0 - 1.12; t = np.linspace(0, 1, 9); tube(M, np.c_[u0 - 1.15 * t, np.full(9, v), 18.36 + .28 * np.sin(t * np.pi * .75)], .022); a = np.linspace(0, 1.75 * np.pi, 13); q = .30 * (1 - a / 8.2); tube(M, np.c_[u0 - .40 + q * np.cos(a + 2.6), np.full(13, v), 18.22 + q * np.sin(a + 2.6)], .016); q = .19 * (1 - a / 8.2); tube(M, np.c_[u0 - .86 - q * np.cos(a + 2.6), np.full(13, v), 18.36 - q * np.sin(a + 2.6)], .013)
        tube(M, [(u0 - .03, v, 17.55), (u0 - .03, v, 18.75)], .03); tube(M, [(u0 - .03, v, 17.62), (u0 - .30, v, 17.95), (u0 - .62, v, 18.45)], .018); tube(M, [(u, v, 18.52), (u, v, 18.16)], .014)
        lathe(M, (u, v, 0), [(.0, 18.18), (.05, 18.14), (.07, 18.06), (.12, 18.02), (.14, 17.96), (.27, 17.84), (.27, 17.80), (.245, 17.79)], 'iron'); lathe(M, (u, v, 0), [(.235, 17.79), (.135, 17.27)], 'lamp'); lathe(M, (u, v, 0), [(.145, 17.28), (.14, 17.24), (.06, 17.20), (.05, 17.13), (.0, 17.08)], 'iron')
        for i in range(6): c, s = math.cos(i * math.pi / 3), math.sin(i * math.pi / 3); tube(M, [(u + .242 * c, v + .242 * s, 17.80), (u + .14 * c, v + .14 * s, 17.26)], .011, n=3)
def balcony(M):
    """大扉の上の、弓形に張り出した露台と手すり"""
    h = 1.86; a = np.linspace(-1, 1, 17); u = 47.72 - .62 * np.sqrt(np.maximum(1 - (a * .93) ** 2, 0)); v = AX - .02 + h * a; zt = 20.06 + .0 * a; z0 = 19.28 + .72 * np.sqrt(np.maximum(1 - (a * .985) ** 2, 0)); L = np.c_[u, v]
    P = np.stack([np.c_[u, v, z0], np.c_[u, v, z0 + .17]]); M.grid(P); g = np.stack([np.c_[u, v, z0 + .17], np.c_[np.full(17, 49.2), v, z0 + .19]]); M.grid(g, 'stone'); g = np.stack([np.c_[u, v, z0], np.c_[np.full(17, 47.75), v, z0 - .03]]); M.grid(g, S=np.stack([P[0], P[0] - [0, 0, .06]]))
    P = np.stack([np.c_[u + .04, v, z0 + .17], np.c_[u + .04, v, np.full(17, 21.06)]]); M.grid(P); g = np.array([np.c_[u, v, np.full(17, 21.04)], np.c_[u, v, np.full(17, 21.09)], np.c_[u + .09, v, np.full(17, 21.09)], np.c_[u + .09, v, np.full(17, 21.04)]]); M.grid(g, 'iron')
    # 大扉の上の弓形の軒と紋章、扉の左右の石わく
    b = np.linspace(-1, 1, 21); ze = lambda q: 18.72 + .92 * np.sqrt(np.maximum(1 - (q * .985) ** 2, 0)); vv = AX - .02 + 2.55 * b; rows = [np.c_[at(G, vv) - e, vv, ze(b) + dz] for e, dz in ((0, -.42), (.03, -.38), (.05, -.2), (.16, -.12), (.3, -.05), (.34, .06), (.36, .12))]; M.grid(np.array(rows)); g = np.stack([rows[-1], np.c_[at(G, vv) + .1, vv, ze(b) + .16]]); M.grid(g, 'stone'); bump(M, AX - .02, 1.75, 18.55, 19.95, lambda q: at(G, q) - .1, .34, 10)
    for x, y in ((-10.40, -10.95), (-14.36, -14.90)): sheet(M, sg.box(y, 12.0, x, 18.0), G, .1); rim(M, [(x, 12.0), (x, 18.0)], G, .1, 0); rim(M, [(y, 12.0), (y, 18.0)], G, .1, 0)
CLOTH = {'eu': 10, 'fr': 11, 'oc': 12, 'to': 13, 'sh': 14, 'dial': 15, 'hand': 16}; KIND.update(CLOTH)
class Cloth:
    """旗の布: 頂点ごとに (s 竿からの割合, t 上からの割合)"""
def flag(M, p0, p1, L, H, k, side):
    """竿 p0（根元）→ p1（先）と、先から H の長さにつけた布（長さ L）。風のない日のように、ななめに垂れる"""
    p0, p1 = np.array(p0, float), np.array(p1, float); d = (p1 - p0) / np.linalg.norm(p1 - p0); r = .035 if H > 1.2 else .018; tube(M, [p0, p1], r, 'stone' if H > 1.2 else 'iron', 6); lathe(M, p1, [(0, .10), (.05, .05), (.05, 0), (0, -.03)], 'gold' if H > 1.2 else 'iron', 6); n, m = 9, 7; s, t = np.meshgrid(np.linspace(0, 1, n), np.linspace(0, 1, m)); a = p1 - d * (.12 + t[..., None] * H); out_ = np.array([-.25, side * .55, 0]); X = a + out_ * (s ** .8)[..., None] * L * .62; X[..., 2] -= L * s ** 1.35 * (.95 - .35 * t); X[..., 0] += .10 * L * np.sin(s * 7.5 + t * 1.3) * s ** .6; X[..., 1] += .05 * L * np.sin(s * 6 + 1) * s; M.grid(X, k, S=np.stack([s, t, np.zeros_like(s)], -1) + [1e6, 0, 0])
def flags(M):
    c = AX - .02
    for v0, v1, k, sd in ((c + 1.10, c + 1.80, 'eu', 1), (c + .03, c + .20, 'fr', 1), (c - 1.02, c - 1.72, 'oc', 1)): flag(M, (47.14, v0, 20.2), (46.75, v1, 24.25), 1.9, 1.35, k, sd)
    for v in (-3.85, -21.46):
        for dv, up, k in ((.42, .95, 'to'), (.02, 1.45, 'fr'), (-.62, 1.3, 'eu')): flag(M, (47.5, v + dv * .15, 20.45), (47.0, v + dv, 20.45 + up), 1.0, .72, k, 1)
        s, t = np.meshgrid(np.linspace(-1, 1, 7), np.linspace(-1, 1, 7)); w = .35 * (1 - .10 * t ** 2 * (t > 0)); M.grid(np.stack([47.42 + .05 * s * s, v - s * w * (1 - .12 * np.abs(t) ** 3), 20.08 - t * .37 * (1 - .10 * np.abs(s) ** 3)], -1), 'sh', S=np.stack([s * .5 + .5, t * .5 + .5, np.zeros_like(s)], -1) + [1e6, 0, 0])
def dial(M):
    """時計の文字盤（針はゲームの時刻に合わせて動く）"""
    c, z, u = AX - .01, 27.15, at(W, AX) - .10; a = np.linspace(0, 2 * np.pi, 41)[:-1]; ring = lambda r, e: np.c_[np.full(40, u - e), c + r * np.sin(a), z + r * np.cos(a)]; M.grid(np.array([ring(1.06, -.1), ring(1.06, .04), ring(1.02, .07), ring(.90, .07), ring(.87, .02)]), close=True); P = np.r_[[(u - .02, c, z)], ring(.87, .02)]; S = np.r_[[(.5, .5, 0)], np.c_[.5 - .5 * np.sin(a), .5 - .5 * np.cos(a), a * 0]] + [1e6, 0, 0]; M.add(P, [(0, 1 + i, 1 + (i + 1) % 40) for i in range(40)], 'dial', S)
    for i, (ln, w) in enumerate(((.60, .055), (.80, .038))): e = .05 + .02 * i; Q = [(u - e, c - w, z - .16), (u - e, c + w, z - .16), (u - e, c + w * .5, z + ln), (u - e, c - w * .5, z + ln)]; M.add(Q, [(0, 1, 2), (0, 2, 3)], 'hand', np.array([[i, 0, 0]] * 4) + [1e6, 0, 0])
    return (u, c, z)

# ---------------------------------------------------------------- まとめ
def build(save=True):
    a = clean(); s = image()[1]; _IM['a'] = a; M = Mesh(); ground(M); upper(M); F = bands(M); parapet(M, F); attic(M); pediments(M); statues(M); balcony(M); lanterns(M); flags(M); pivot = dial(M)
    e = 2 * AX - END
    for v, d in ((END, -1), (e, 1)):                                        # 角の折り返し: となりの柱の面を裏返して使う（しま模様の高さがそろう）
        for p, z0, z1, dep, wd in ((G, 12.0, 18.78, 1.9, 1.5), (W, 19.3, 28.75, 1.6, 1.25)):
            t, z = np.meshgrid(np.linspace(0, dep, 7), np.linspace(z0, z1, 14), indexing='ij'); q = v + d * (.04 + t * wd / dep); M.grid(np.stack([at(p, v) + t, np.full_like(t, v), z], -1), S=np.stack([at(p, q), q, z], -1))
    P, S, K, I = np.concatenate(M.P), np.concatenate(M.S), np.concatenate(M.K), np.concatenate(M.I); T = P[I]; g = np.cross(T[:, 1] - T[:, 0], T[:, 2] - T[:, 0]); ar = np.linalg.norm(g, axis=1); ok = ar > 2e-7; I = I[ok]
    cl = S[:, 0] > 5e5; q = proj(np.where(cl[:, None], [50., 0, 20.], S)) * s; pho = (K == KIND['foto']) | (K == KIND['glas']) | (K >= 32); lo, hi = np.floor(q[pho].min(0) - 4).astype(int), np.ceil(q[pho].max(0) + 4).astype(int); lo = np.maximum(lo, 0); hi = np.minimum(hi, [a.shape[1], a.shape[0]]); W_, H_ = (hi - lo); W_, H_ = W_ // 4 * 4, H_ // 4 * 4; im = a[lo[1]:lo[1] + H_, lo[0]:lo[0] + W_]; uv = (q - lo) / [W_, H_]; uv[cl] = S[cl, :2] - [1e6, 0]; uv[~pho & ~cl] = 0
    return P, uv, K, I, im, pivot

def normals(P, I, K, crease=38.):
    """頂点の向き（角はとがったまま、丸い面はなめらか）。向きがちがう頂点は分ける"""
    T = P[I]; g = np.cross(T[:, 1] - T[:, 0], T[:, 2] - T[:, 0]); ar = np.linalg.norm(g, axis=1); u = g / np.maximum(ar, 1e-12)[:, None]; _, w = np.unique(np.round(P[I].reshape(-1, 3) * 1000).astype(np.int64), axis=0, return_inverse=True); w = w.ravel(); f = np.repeat(np.arange(len(I)), 3); o = np.argsort(w, kind='stable'); st = np.r_[0, np.nonzero(np.diff(w[o]))[0] + 1, len(o)]; N = np.zeros((len(w), 3)); cc = math.cos(math.radians(crease))
    for a, b in zip(st[:-1], st[1:]): c = o[a:b]; F = f[c]; d = u[F] @ u[F].T; m = np.where(np.abs(d) > cc, np.sign(d), 0.); N[c] = m @ (u[F] * ar[F][:, None])   # 裏表が逆の三角形も、向きをそろえて足す
    return N / np.maximum(np.linalg.norm(N, axis=1, keepdims=True), 1e-12)
UC = 51.35                                                                 # これより手前の古い壁と屋根は外す
def cut(B, W):
    """市庁舎の、点群と車載写真から作った正面を外す（壁の番号は変えない）。pack.py から呼ぶ"""
    I = [i for i, b in enumerate(B) if tuple(b['rec'].get('key', ())) == (574250, 6279500, 54)]
    if not I: return
    B[I[0]]['cut'] = sg.Polygon([C.xy(u, v) for u, v in ((40, -70), (UC, -70), (UC, 44), (40, 44))]); n = 0
    for w in W:
        if w['b'] != I[0] or w['vis'].is_empty: continue
        o = w['n'] * float(w['q'][0][:, :2].mean(0) @ w['n']); a, _, b, _ = w['vis'].bounds; f = lambda s: C.uv(*(o + s * w['d'])); (u0, v0), (u1, v1) = f(a), f(b)
        if max(u0, u1) < UC + .02: w['vis'] = sg.Polygon(); n += 1
        elif min(u0, u1) < UC: s = a + (UC - u0) / (u1 - u0) * (b - a); w['vis'] = w['vis'].intersection(sg.box(s, -99, 1e6, 999) if u1 > u0 else sg.box(-1e6, -99, s, 999)); n += 1
    print('市庁舎の正面: 外した壁', n)
def save(out=None):
    out = out or f'{OUT}/game/t'; P, uv, K, I, im, pv = build(); N = normals(P, I, K); c = I.ravel(); O = np.array([49., AX, 12.]); q = np.c_[np.round((P[c] - O) * 400), np.round(np.clip(uv[c], 0, 1) * 65535), np.round(N * 60), K[c]].astype(np.int64); u, inv = np.unique(q, axis=0, return_inverse=True); J = inv.reshape(-1, 3); J = J[(J[:, 0] != J[:, 1]) & (J[:, 1] != J[:, 2]) & (J[:, 0] != J[:, 2])]
    od = np.unique(J.ravel(), return_index=True)[1]; od = J.ravel()[np.sort(od)]; nw = np.full(len(u), -1); nw[od] = np.arange(len(od)); u, J = u[od], nw[J]; b = lambda a, t: base64.b64encode(np.ascontiguousarray(a).astype(t).tobytes()).decode(); x, y = C.xy(O[0], O[1]); e = np.array(C.xy(1, 0)) - C.xy(0, 0)
    d = dict(n=len(u), u=400, o=[round(float(x), 3), round(float(y), 3), 12.], r=round(math.atan2(e[1], e[0]), 6), p=b(u[:, :3], '<i2'), t=b(u[:, 3:5], '<u2'), a=b(np.c_[u[:, 5:8], u[:, 8]], np.int8), i=b(J, '<u4' if len(u) > 65535 else '<u2'), c=[round(pv[0] - O[0], 3), round(pv[2] - O[2], 3), round(pv[1] - O[1], 3)], l=[[round(float(at(G, v)) - 1.12 - O[0], 2), round(v - AX, 2)] for v in LAMPS])
    json.dump(d, open(f'{out}/capi.json', 'w'), separators=(',', ':')); cv2.imwrite(f'{out}/capi.webp', cv2.resize(im, (4096, 1024), interpolation=cv2.INTER_CUBIC), [cv2.IMWRITE_WEBP_QUALITY, 88]); print('capi', len(u), '点', len(J), '面', os.path.getsize(f'{out}/capi.json') // 1024, 'KB', os.path.getsize(f'{out}/capi.webp') // 1024, 'KB', im.shape)
if __name__ == '__main__': save(*sys.argv[1:])
