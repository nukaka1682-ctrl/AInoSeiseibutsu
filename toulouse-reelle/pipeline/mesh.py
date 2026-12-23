"""形の道具: 地形の三角網（RTIN）、長方形の詰め込み、整数への変換"""
import numpy as np, numba as nb, math

@nb.njit(cache=True)
def _rtin_err(z, n):
    e = np.zeros((n, n), np.float32); s = n - 1; nt = s * s * 2 - 2; npar = nt - s * s; co = np.zeros((nt, 4), np.int32)
    for i in range(nt):
        k = i + 2; ax = ay = bx = by = cx = cy = 0
        if k & 1: bx = by = cx = s
        else: ax = ay = cy = s
        k >>= 1
        while k > 1:
            mx = (ax + bx) >> 1; my = (ay + by) >> 1
            if k & 1: bx, by = ax, ay; ax, ay = cx, cy
            else: ax, ay = bx, by; bx, by = cx, cy
            cx, cy = mx, my; k >>= 1
        co[i] = (ax, ay, bx, by)
    for i in range(nt - 1, -1, -1):
        ax, ay, bx, by = co[i]; mx = (ax + bx) >> 1; my = (ay + by) >> 1; cx = mx + my - ay; cy = my + ax - mx
        v = abs((z[ay, ax] + z[by, bx]) / 2 - z[my, mx])
        if v > e[my, mx]: e[my, mx] = v
        if i < npar:
            lx = (ax + cx) >> 1; ly = (ay + cy) >> 1; rx = (bx + cx) >> 1; ry = (by + cy) >> 1; v = max(e[ly, lx], e[ry, rx])
            if v > e[my, mx]: e[my, mx] = v
    return e

def rtin(z, tol, need=None):
    """z: (n,n) の格子（n = 2^k + 1、行 0 = 南）。tol: 許す誤差（m）。need: 細かくしたい所の誤差の倍率。戻り値 頂点 (k,2) の格子座標と三角形"""
    n = z.shape[0]; e = _rtin_err(np.asarray(z, np.float32), n)
    if need is not None: e = np.maximum(e, need)
    V = {}; T = []
    def vid(x, y):
        k = y * n + x
        if k not in V: V[k] = len(V)
        return V[k]
    st = [(0, 0, n - 1, n - 1, n - 1, 0), (n - 1, n - 1, 0, 0, 0, n - 1)]
    while st:
        ax, ay, bx, by, cx, cy = st.pop(); mx = (ax + bx) >> 1; my = (ay + by) >> 1
        if abs(ax - cx) + abs(ay - cy) > 1 and e[my, mx] > tol: st.append((cx, cy, ax, ay, mx, my)); st.append((bx, by, cx, cy, mx, my))
        else: T.append((vid(ax, ay), vid(bx, by), vid(cx, cy)))
    P = np.zeros((len(V), 2), int)
    for k, i in V.items(): P[i] = (k % n, k // n)
    T = np.array(T); a, b, c = P[T[:, 0]], P[T[:, 1]], P[T[:, 2]]; cr = (b[:, 0] - a[:, 0]) * (c[:, 1] - a[:, 1]) - (b[:, 1] - a[:, 1]) * (c[:, 0] - a[:, 0]); T[cr < 0] = T[cr < 0][:, ::-1]
    return P, T

def pack_rects(sz, S, pad=0):
    """長方形 (w,h) のリストを S×S の紙に詰める（スカイライン法）。戻り値 [(紙, x, y)], 紙の数"""
    o = sorted(range(len(sz)), key=lambda i: (-sz[i][1], -sz[i][0])); out = [None] * len(sz); sk = []
    for i in o:
        w, h = sz[i][0] + 2 * pad, sz[i][1] + 2 * pad; assert w <= S and h <= S, (w, h); best = None
        for p, L in enumerate(sk):
            for a in range(len(L)):                                            # L = [(x, y, 幅)]
                x = L[a][0]
                if x + w > S: break
                y = 0; r = w; b = a
                while r > 0: y = max(y, L[b][1]); r -= L[b][2]; b += 1
                if y + h <= S and (best is None or (p, y, x) < best): best = (p, y, x)
            if best is not None and best[0] == p: break
        if best is None: sk.append([(0, 0, S)]); best = (len(sk) - 1, 0, 0)
        p, y, x = best; out[i] = (p, x + pad, y + pad); L = sk[p]; N = []
        for lx, ly, lw in L:
            if lx + lw <= x or lx >= x + w: N.append((lx, ly, lw)); continue
            if lx < x: N.append((lx, ly, x - lx))
            if lx + lw > x + w: N.append((x + w, ly, lx + lw - x - w))
        N.append((x, y + h, w)); N.sort(); M = []
        for s in N:
            if M and M[-1][1] == s[1] and M[-1][0] + M[-1][2] == s[0]: M[-1] = (M[-1][0], s[1], M[-1][2] + s[2])
            else: M.append(s)
        sk[p] = M
    return out, len(sk)

def delta(a):
    """整数の列 (n,k) を差分にして 1 列に並べる（JSON を小さくするため）"""
    a = np.asarray(a, np.int64); return np.diff(a, axis=0, prepend=np.zeros((1, a.shape[1]), np.int64)).ravel().tolist()

def weld(P, Q=None):
    """同じ頂点をまとめる。P (n,k) 整数 → 固有の頂点と番号（出てきた順）"""
    u, i, inv = np.unique(P, axis=0, return_index=True, return_inverse=True); inv = inv.ravel(); o = np.argsort(i); r = np.empty_like(o); r[o] = np.arange(len(o)); return P[np.sort(i)], r[inv]
