"""写真に焼き付いた光（日なた・日かげ・夕日の色・露出の違い）をならして、「均一な光で見た壁」に近づける。
日なたと日かげはゲームの中の太陽で付け直す。"""
import numpy as np, cv2, math
DT = 8.                                       # 計算に使う細かさ（px/m）

def big_median(x, k):
    """大きな中央値フィルタ（窓や戸口を無視して、壁そのものの明るさを読む）。x は float（0..1 に収まる）"""
    k = max(3, int(k) | 1); a, b = float(x.min()), float(x.max())
    if b - a < 1e-3: return x.copy()
    return cv2.medianBlur(np.round((x - a) / (b - a) * 255).astype(np.uint8), k).astype(np.float32) / 255 * (b - a) + a

def guided(I, p, r, eps):
    f = lambda x: cv2.blur(x, (2 * r + 1, 2 * r + 1)); mI, mp = f(I), f(p); a = (f(I * p) - mI * mp) / (f(I * I) - mI * mI + eps); b = mp - a * mI; return f(a) * I + f(b)

def wall_gain(low, ok, hlow, target=None, c=.38, cc=.45, keep=.5):
    """low: 8 px/m の絵（BGR, 0..255）, ok: 有効（0..1）, hlow: 足元の帯の行数（下から）。戻り値: 対数の補正量 (h,w,3)、壁の明るさ"""
    h, w = low.shape[:2]; L = np.log(low.astype(np.float32) + 6); Y = L.mean(-1); k = min(int(2.9 * DT), max(3, min(h, w) - 1)); pad = k
    P = lambda x: cv2.copyMakeBorder(x, pad, pad, pad, pad, cv2.BORDER_REFLECT); U = lambda x: x[pad:-pad, pad:-pad]
    M = np.stack([U(big_median(P(L[..., j]), k)) for j in range(3)], -1); M = np.stack([guided(Y, M[..., j], int(.5 * DT) + 1, .01) * .6 + M[..., j] * .4 for j in range(3)], -1)
    # 足元（店）の帯は、すぐ上の壁の明るさを基準にする（黒い店構えを灰色にしない）
    if hlow > 2 and h - hlow > 6: y = h - hlow - int(.4 * DT); ref = cv2.GaussianBlur(M[max(0, y - int(1.2 * DT)):y + 1].mean(0, keepdims=True), (0, 0), 1.0 * DT, borderType=cv2.BORDER_REPLICATE); t = np.clip((np.arange(h) - y) / (.8 * DT), 0, 1)[:, None, None] * .8; M = M * (1 - t) + ref * t
    MY = M.mean(-1); W = ok * (np.arange(h) < h - hlow)[:, None] if h - hlow > 6 else ok; v = MY[W > .5] if (W > .5).sum() > 20 else MY.ravel(); mr = float(np.median(v)); ch = np.array([np.median((M[..., j] - MY)[W > .5]) if (W > .5).sum() > 20 else np.median(M[..., j] - MY) for j in range(3)])
    # 明るさ: 局所の差を c 倍に縮める。色み: 平均へ cc だけ寄せる
    g = -(1 - c) * (MY - mr); G = g[..., None] - (1 - cc) * ((M - MY[..., None]) - ch)
    if target is not None: G = G + (1 - keep) * (target - mr)
    return np.clip(G, -1.3, 1.3), mr, ch

def soft_clip(x):
    """明るい所を 255 で切らず、なだらかに抑える"""
    k = 215.; return np.where(x > k, k + (255 - k) * (1 - np.exp(-(x - k) / (255 - k))), x)
