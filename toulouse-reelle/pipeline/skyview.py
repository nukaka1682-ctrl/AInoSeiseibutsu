"""地面から見える空の割合（環境光の計算用）。建物は光を通さない。木の樹冠（点群で測った上の面と下の面の間）は、通り抜ける長さに応じて光を弱める。"""
import math, numpy as np, cv2
from common import *

KX = .20                                                                                        # 樹冠 1 m あたりの光の弱まり（葉の量 約 0.5 m²/m³ × 向き 0.5 × むらと葉の透過の分）
def shift(a, i, j):
    """a を (i, j) ずらす: 結果[y, x] = a[y + i, x + j]（外は端の値）"""
    H, W = a.shape; y = np.clip(np.arange(H) + i, 0, H - 1); x = np.clip(np.arange(W) + j, 0, W - 1); return a[y[:, None], x[None]]

def grids(x0, y0, x1, y1, m=60):
    """1 m の格子: 地面、建物、樹冠の上の面・下の面・葉のある割合（行 0 = 北、高さは m）"""
    import facades as F
    a = (x0 - m, y0 - m, x1 + m, y1 + m); g = F.fill_nan(ras_window('gnd', *a)).astype(np.float32); sz = (g.shape[1], g.shape[0]); n = sz[0] // 2
    b = np.maximum(np.nan_to_num(cv2.resize(ras_window('bld', *a), sz, interpolation=cv2.INTER_NEAREST).astype(np.float32), nan=-1e3), g); hf = lambda x: cv2.resize(x, (n, n), interpolation=cv2.INTER_AREA); g1, b1 = hf(g), hf(b)
    v = ras_window('veg', *a).astype(np.float32); w = cv2.resize(ras_window('vlo', *a).astype(np.float32), v.shape[::-1], interpolation=cv2.INTER_NEAREST); q = v.shape[0] // n; B = lambda x: x[:n * q, :n * q].reshape(n, q, n, q).transpose(0, 2, 1, 3).reshape(n, n, q * q); V, L = B(v), B(w); gg = g1[..., None]; ok = np.isfinite(V) & (np.nan_to_num(V, nan=-1e3) > gg + 1.8); c = ok.mean(-1); top = np.where(ok, V, 0).sum(-1) / np.maximum(ok.sum(-1), 1); L = np.where(np.isfinite(L), L, V); lo = np.where(ok, np.maximum(L, gg + 1.5), 0).sum(-1) / np.maximum(ok.sum(-1), 1); return g1, b1, top.astype(np.float32), np.minimum(lo, top - .5).astype(np.float32), c.astype(np.float32)

def view(x0, y0, x1, y1, m=60, k=KX):
    """→ (空の割合, 建物だけの時の割合)。1 m の格子、行 0 = 北"""
    g, b, top, lo, c = grids(x0, y0, x1, y1, m); z = np.where(b - g > 2, g, np.maximum(g, b)) + 1.; H, W = g.shape; n = 16; S = np.zeros_like(g); S0 = np.zeros_like(g); tree = c.max() > 0; hi = float((top - g)[c > 0].max()) if tree else 0.
    for q in range(n):
        az = 2 * math.pi * (q + .5) / n; dx, dy = math.sin(az), -math.cos(az); h = np.zeros_like(g)
        for r in (1, 2, 3, 4, 5, 6, 8, 10, 12, 15, 19, 24, 30, 38, 48, 58): h = np.maximum(h, (shift(b, int(round(dy * r)), int(round(dx * r))) - z) / r)
        s = h * h / (1 + h * h); S0 += 1 - s
        for e in range(4):                                                                      # 仰角の帯（どれも同じ重み）
            f = np.clip((e + 1) - 4 * s, 0, 1); 
            if not tree: S += f / 4; continue
            t = math.sqrt((e + .5) / 4); el = math.asin(t); ce, se = math.cos(el), math.sin(el); L = np.zeros_like(g); ds = 1.6; u = .8
            while u * se < hi and u * ce < 58:
                i, j = int(round(dy * u * ce)), int(round(dx * u * ce)); zr = z + u * se; T_, L_ = shift(top, i, j), shift(lo, i, j); L += ds * shift(c, i, j) * np.clip(np.minimum(T_, zr + ds * se / 2) - np.maximum(L_, zr - ds * se / 2), 0, ds * se) / (ds * se); u += ds; ds = min(ds * 1.12, 3.4)
            S += f / 4 * np.exp(-k * L)
    return S / n, S0 / n, b - g, m
if __name__ == '__main__':
    import sys, time
    x, y = float(sys.argv[1]), float(sys.argv[2]); i, j = math.floor(x / 125), math.floor(y / 125); X, Y = i * 125 + E0, j * 125 + N0; t = time.time(); S, S0, bh, m = view(X, Y, X + 125, Y + 125); print('time', round(time.time() - t, 2), S.shape); c = np.s_[m:-m, m:-m]; S, S0 = S[c], S0[c]; print('mean', S.mean().round(3), S0.mean().round(3), 'percentiles', np.percentile(S, [5, 25, 50, 75, 95]).round(2), np.percentile(S0, [5, 25, 50, 75, 95]).round(2)); r, q = int((j + 1) * 125 - y), int(x - i * 125); print('here', S[r, q].round(3), S0[r, q].round(3)); cv2.imwrite(sys.argv[3], cv2.resize(np.hstack([S0, S]), None, fx=6, fy=6, interpolation=cv2.INTER_LINEAR) * 255)
