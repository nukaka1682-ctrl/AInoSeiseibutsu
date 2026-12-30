"""壁の大きな欠けを、同じ壁の窓の並びを写して埋める。
同じ模様がくり返す「ずれ」（窓の間隔・階の高さ）を自己相関でさがし、欠けた所の画素ごとにどのずれで写すかをグラフカットで決める（継ぎ目がいちばん目立たない組み合わせ）。
  fill(lo, hole, src, z, gl, d) -> 写し元の番号の絵 (n, w)（埋められない所は -1）
"""
import math, numpy as np, cv2, maxflow

def offsets(L, V, d, K=60):
    """ずれの候補 [(dy, dx, 悪さ 0–2)]。悪さ = 重なる所の差の 2 乗 / (両方のばらつきの和)"""
    n, w = V.shape; P, Q = cv2.getOptimalDFTSize(2 * n), cv2.getOptimalDFTSize(2 * w); b = cv2.GaussianBlur(L * V[..., None], (0, 0), 1.6 * d) / np.maximum(cv2.GaussianBlur(V, (0, 0), 1.6 * d), 1e-3)[..., None]; H = ((L - b) * V[..., None]).astype(np.float32)
    f = lambda a: np.fft.rfft2(a, (P, Q)); g = lambda A, B: np.fft.irfft2(np.conj(A) * B, (P, Q)); FV = f(V); FE = f((H ** 2).sum(-1)); N = g(FV, FV); a = g(FE, FV); c = g(FV, FE); x = sum(g(q, q) for q in (f(H[..., i]) for i in range(H.shape[2])))
    ok = N > max(.06 * V.sum(), 60); s = np.where(ok, (a + c - 2 * x) / np.maximum(a + c, 1e-6), 9.); s = np.roll(s, (P // 2, Q // 2), (0, 1)); cy, cx = P // 2, Q // 2; s = s[cy - n + 1:cy + n, cx - w + 1:cx + w].astype(np.float32); yy, xx = np.mgrid[-n + 1:n, -w + 1:w]
    s[(np.abs(yy) < 2.2 * d) & (np.abs(xx) < 1.1 * d)] = 9.; m = (s <= cv2.erode(s, np.ones((max(3, int(.5 * d) | 1),) * 2)) + 1e-9) & (s < 1.15); y, x_ = np.nonzero(m); o = np.argsort(s[y, x_])[:K]; return [(int(yy[y[i], x_[i]]), int(xx[y[i], x_[i]]), float(s[y[i], x_[i]])) for i in o]

def fill(lo, hole, src, z, gl, d, K=22, rounds=2):
    n, w = hole.shape; L = np.log(lo.astype(np.float32) + 6); V = src.astype(np.float32); out = np.full((n, w), -1, np.int32)
    if V.sum() < 25 * d * d or hole.sum() < 2 * d * d: return out
    C = offsets(L, V, d)
    if not C: return out
    ab = z[:, None] - gl[None]; top = z[0]; ys, xs = np.mgrid[0:n, 0:w]; kl = np.where(ab < 3.5, 0, np.where(z[:, None] > top - .8, 2, 1)); PEN = np.float32([[0, .9, 1.3], [.8, 0, .5], [1.0, .35, 0]])      # [行き先の段][写し元の段]
    cost = []
    for dy, dx, s in C:
        sy, sx = ys + dy, xs + dx; i = (sy >= 0) & (sy < n) & (sx >= 0) & (sx < w); v = np.zeros((n, w), bool); v[i] = src[sy[i], sx[i]]; u = np.full((n, w), 6., np.float32); q = i & v; u[q] = .55 * s + PEN[kl[q], kl[sy[q], sx[q]]]; cost.append(u)
    cost = np.stack(cost); best = np.full((n, w), 6., np.float32); pick = []; h = hole
    for _ in range(min(K, len(C))):                                                            # 欠けた所をいちばんよく埋めるずれから順に選ぶ
        g = np.maximum(best[None] - cost, 0)[:, h].sum(1); g[pick] = -1; k = int(g.argmax())
        if g[k] < .4 * d * d and len(pick) > 5: break
        pick.append(k); best = np.minimum(best, cost[k])
    U = cost[pick]; O = [C[k][:2] for k in pick]; m = h & (U.min(0) < 5)
    if m.sum() < d * d: return out
    y0, y1 = np.nonzero(m.any(1))[0][[0, -1]]; x0, x1 = np.nonzero(m.any(0))[0][[0, -1]]; y0, x0, y1, x1 = max(0, y0 - 2), max(0, x0 - 2), min(n, y1 + 3), min(w, x1 + 3); I = np.zeros((len(O) + 1, y1 - y0, x1 - x0, 3), np.float32); G = np.zeros(I.shape[:3], bool); I[0] = L[y0:y1, x0:x1]; G[0] = src[y0:y1, x0:x1]; M = m[y0:y1, x0:x1]
    for k, (dy, dx) in enumerate(O): a, b = ys[y0:y1, x0:x1] + dy, xs[y0:y1, x0:x1] + dx; i = (a >= 0) & (a < n) & (b >= 0) & (b < w); a, b = a.clip(0, n - 1), b.clip(0, w - 1); G[k + 1] = i & src[a, b]; I[k + 1] = L[a, b]
    U = np.concatenate([np.full((1, *M.shape), 50., np.float32), U[:, y0:y1, x0:x1]]); lab = np.where(M, U.argmin(0), 0); h_, w_ = M.shape; yy, xx = np.mgrid[0:h_, 0:w_]; idx = maxflow.GraphFloat
    def V2(a, b, sl_p, sl_q):
        """隣り合う 2 画素が a と b を選んだ時の継ぎ目の目立ち"""
        t = 0.; c = 0.
        for sl in (sl_p, sl_q):
            y, x = yy[sl], xx[sl]; o = G[a, y, x] & G[b, y, x]; e = np.abs(I[a, y, x] - I[b, y, x]).sum(-1); t = t + np.where(o, np.minimum(e, 1.6), 0); c = c + o
        return np.where(a == b, 0., np.where(c > 0, t * 2 / np.maximum(c, 1), .5) + .05)
    HP = ((slice(None), slice(0, -1)), (slice(None), slice(1, None))); VP = ((slice(0, -1), slice(None)), (slice(1, None), slice(None))); free = M
    for r in range(rounds):
        ch = 0
        for k in range(1, len(O) + 1):
            if not (free & (lab != k) & (U[k] < 5)).any(): continue
            g = maxflow.GraphFloat(); nd = g.add_grid_nodes((h_, w_)); s1 = np.where(free, U[k], 1e4) .astype(np.float64); s0 = np.take_along_axis(U, lab[None], 0)[0].astype(np.float64); s0[~free] = 0.
            for (p, q), st in ((HP, np.array([[0, 0, 0], [0, 0, 1], [0, 0, 0]])), (VP, np.array([[0, 0, 0], [0, 0, 0], [0, 1, 0]]))):
                a, b = lab[p], lab[q]; act = free[p] | free[q]; kk = np.full(a.shape, k); A = np.where(act, V2(a, b, p, q), 0); B = np.where(act, V2(a, kk, p, q), 0); D = np.where(act, V2(kk, b, p, q), 0); s1[p] += D - A; s1[q] += -D; e = np.maximum(B + D - A, 0); W = np.zeros((h_, w_)); W[p] = e; g.add_grid_edges(nd, W, structure=st, symmetric=False)
            sh = np.minimum(s1, s0); g.add_grid_tedges(nd, s1 - sh, s0 - sh); g.maxflow(); t = g.get_grid_segments(nd) & free & (lab != k)
            if t.any(): lab[t] = k; ch += int(t.sum())
        if ch < .01 * free.sum(): break
    for k, (dy, dx) in enumerate(O): t = (lab == k + 1) & M & G[k + 1]; a, b = np.nonzero(t); out[a + y0, b + x0] = (a + y0 + dy) * w + b + x0 + dx
    return out
