"""舗装の、ふちのぼやけた濃淡と色むらを平らにする。

影の消し残り・木の下の暗がり・写真のつなぎ目は、地面の絵に「ふちのぼやけたしみ」を作る。本物の舗装の色のちがい
（アスファルトの継ぎはぎ、敷石の帯、標示、マンホール）は、かならずふちがはっきりしている。そこで、大きなつくりの絵
（細かい目地やざらつきは先に分けておく）から、ぼやけた変わり目の傾きだけを 0 にして、つなぎ直す（ポアソン方程式）。
はっきりしたふちの段差・細かい模様・10 m より大きな場所ごとの色のちがいは、そのまま残る。"""
import cv2, numpy as np

def _smooth(u, f, a, lam, n):
    """(-Δ + lam) u = f を、ならしながら解く（重みつきヤコビ）。a: 対角"""
    for _ in range(n):
        p = np.pad(u, 1, mode='edge'); u = u + .8 * (f - (a * u - (p[1:-1, :-2] + p[1:-1, 2:] + p[:-2, 1:-1] + p[2:, 1:-1]))) / a
    return u

def _solve(f, lam, cyc=7):
    """多重格子。f, lam: 同じ大きさ（2 のべきでなくてよい）"""
    def v(f, lam):
        h, w = f.shape; a = 4 + lam; u = np.zeros_like(f)
        if min(h, w) < 12: return _smooth(u, f, a, lam, 40)
        u = _smooth(u, f, a, lam, 2); p = np.pad(u, 1, mode='edge'); r = f - (a * u - (p[1:-1, :-2] + p[1:-1, 2:] + p[:-2, 1:-1] + p[2:, 1:-1])); s = ((w + 1) // 2, (h + 1) // 2)
        e = v(cv2.resize(r, s, interpolation=cv2.INTER_AREA) * 4, cv2.resize(lam, s, interpolation=cv2.INTER_AREA) * 4); u = u + cv2.resize(e, (w, h), interpolation=cv2.INTER_LINEAR); return _smooth(u, f, a, lam, 2)
    u = np.zeros_like(f); a = 4 + lam
    for _ in range(cyc): p = np.pad(u, 1, mode='edge'); u = u + v(f - (a * u - (p[1:-1, :-2] + p[1:-1, 2:] + p[:-2, 1:-1] + p[2:, 1:-1])), lam)
    return u

def gain(im, kd, ft, res=.25, amt=.85, far=9.):
    """im: 地面の絵（BGR、正方形）、kd: 地面の種類（1 車道 2 歩道 3 土草、res の細かさ）、ft: 建物。戻り値: 対数の足し算（kd と同じ大きさ、3 色）"""
    n = kd.shape[0]; L2 = np.log(cv2.resize(im, (2 * n, 2 * n), interpolation=cv2.INTER_AREA).astype(np.float32) + 6); L = cv2.resize(L2, (n, n), interpolation=cv2.INTER_AREA); pv = ((kd == 1) | (kd == 2)) & ~ft
    q = np.clip((L - 2.) * 80, 0, 255).astype(np.uint8); S = cv2.medianBlur(q, 5).astype(np.float32); S = cv2.GaussianBlur(S, (0, 0), .6) / 80 + 2.                          # 大きなつくり（目地・細い線・ざらつきを除いた絵）
    Y = cv2.GaussianBlur(L2.mean(-1), (0, 0), .7); g = np.hypot(cv2.Sobel(Y, cv2.CV_32F, 1, 0), cv2.Sobel(Y, cv2.CV_32F, 0, 1)) / 8; g = cv2.resize(cv2.dilate(g, np.ones((3, 3), np.uint8)), (n, n), interpolation=cv2.INTER_AREA)
    Sy = S.mean(-1); K = np.ones((5, 5), np.uint8); C = cv2.dilate(Sy, K) - cv2.erode(Sy, K); w = np.clip((g / np.maximum(C, .02) - .20) / .16, 0, 1) * np.clip((C - .05) / .05, 0, 1)      # ふちのはっきりした段差（1）か、ぼやけた変わり目（0）か
    m = cv2.GaussianBlur(np.where(pv, cv2.medianBlur(q, 5).mean(-1) / 80 + 2., 0).astype(np.float32), (0, 0), 5.) / np.maximum(cv2.GaussianBlur(pv.astype(np.float32), (0, 0), 5.), .02); mark = cv2.dilate(((L.mean(-1) - m > .20) & pv).astype(np.uint8), np.ones((5, 5), np.uint8)) > 0; ch = np.abs((L - L.mean(-1, keepdims=True)) - 0).max(-1); mark |= cv2.dilate(((ch > .17) & pv).astype(np.uint8), np.ones((3, 3), np.uint8)) > 0
    w = np.where(mark, 1., w).astype(np.float32); e = np.zeros((n, n), np.float32); k = np.where(ft, 0, kd); kx = np.ones((n, n - 1), np.float32); ky = np.ones((n - 1, n), np.float32)
    wx = np.maximum(w[:, 1:], w[:, :-1]); wy = np.maximum(w[1:], w[:-1]); wx = np.where(k[:, 1:] != k[:, :-1], 1, wx); wy = np.where(k[1:] != k[:-1], 1, wy); fx = np.where(pv[:, 1:] & pv[:, :-1], 1 - wx, 0).astype(np.float32); fy = np.where(pv[1:] & pv[:-1], 1 - wy, 0).astype(np.float32)
    lam = np.where(pv, (res / far) ** 2, 4.).astype(np.float32); out = np.zeros((n, n, 3), np.float32)
    # D = 新しい絵 - もとの絵。ぼやけた傾きの分だけ、逆の傾きを持つ
    for c in range(3):
        a = S[..., c]; gx = -(a[:, 1:] - a[:, :-1]) * fx; gy = -(a[1:] - a[:-1]) * fy; f = np.zeros((n, n), np.float32); f[:, :-1] -= gx; f[:, 1:] += gx; f[:-1] -= gy; f[1:] += gy; out[..., c] = _solve(f, lam)
    return out * amt * cv2.GaussianBlur(pv.astype(np.float32), (0, 0), .8)[..., None] * np.where(pv, 1, 0)[..., None]

def spots(im, kd, ft):
    """舗装の上の、色のついた小さなかたまり（赤い看板の足・黄色い箱・ごみ袋など、立っていた物の写りこみ）を、まわりの路面でうめる。
    線（標示）と、大きな色つきの面（自転車道・障害者用の青い枠）は残す"""
    n = kd.shape[0]; s = 2; a = cv2.resize(im, (n * s, n * s), interpolation=cv2.INTER_AREA); L = np.log(a.astype(np.float32) + 6); c = L - L.mean(-1, keepdims=True); q = np.clip(c * 100 + 128, 0, 255).astype(np.uint8); m = cv2.medianBlur(q, 17).astype(np.float32) / 100 - 1.28; pv = cv2.resize((((kd == 1) | (kd == 2)) & ~ft).astype(np.uint8), (n * s, n * s), interpolation=cv2.INTER_NEAREST); d = np.abs(c - m).max(-1); o = ((d > .13) & (pv > 0)).astype(np.uint8)
    k, lb, t, _ = cv2.connectedComponentsWithStats(o, connectivity=8); pk = np.zeros(k, np.float32); np.maximum.at(pk, lb.ravel(), d.ravel()); r = .25 / s; w, h, A = t[:, 2] * r, t[:, 3] * r, t[:, 4] * r * r; g = np.maximum(w, h); good = (pk > .24) & (A > .015) & (A < .7) & (g < 1.4) & (A > .28 * w * h); good[0] = False
    if not good.any(): return im, 0
    M = cv2.dilate(good[lb].astype(np.uint8), np.ones((5, 5), np.uint8)); f = cv2.inpaint(a, M, 4, cv2.INPAINT_TELEA); N = im.shape[0]; w_ = cv2.GaussianBlur(cv2.resize(M.astype(np.float32), (N, N), interpolation=cv2.INTER_LINEAR), (0, 0), 1.); y, x = np.nonzero(w_ > .01); o = im.copy(); F = cv2.resize(f, (N, N), interpolation=cv2.INTER_CUBIC); o[y, x] = np.clip(im[y, x] * (1 - w_[y, x][:, None]) + F[y, x] * w_[y, x][:, None], 0, 255).astype(np.uint8); return o, int(good.sum())

def apply(im, kd, ft, **kw):
    im, ns = spots(im, kd, ft); G = gain(im, kd, ft, **kw); N = im.shape[0]; o = im.copy(); h = 512
    for y in range(0, N, h):                                                                    # 少しずつ（メモリの節約）
        k = kd.shape[0] / N; b = min(N, y + h); M = np.float32([[k, 0, .5 * k - .5], [0, k, (y + .5) * k - .5]]); d = cv2.warpAffine(G, M, (N, b - y), flags=cv2.INTER_LINEAR | cv2.WARP_INVERSE_MAP, borderMode=cv2.BORDER_REPLICATE); o[y:b] = np.clip((im[y:b].astype(np.float32) + 6) * np.exp(d) - 6, 0, 255)
    print('even: spots', ns, 'gain p95', round(float(np.percentile(np.abs(G).max(-1)[((kd == 1) | (kd == 2)) & ~ft], 95)), 3) if (((kd == 1) | (kd == 2)) & ~ft).any() else 0, flush=True); return o
