"""地面の絵の、ぼやけた標示・縁石・色つきの道のふちを、くっきりさせる。

20cm の航空写真や遠くの写真から取った所は、白い線のふちが 20〜40 cm の幅でにじむ。にじみの中の色は
「線の色」と「地の色」の 2 色のまざりなので、まわり（半径 r 画素）の 2 色を求めて、まざり具合が半分の所で切る。
もともとくっきりしている所では何も変わらない。小さなざらつきには手をつけない（差の小さい所は対象外）。"""
import cv2, numpy as np

def _box(a, r): return cv2.blur(a, (2 * r + 1, 2 * r + 1), borderType=cv2.BORDER_REPLICATE)

def _axis(g, v, m, r, c0, c1, w, out):
    """v: 2 色を分ける物差し（明るさ、または色み）。g の各色を、v との傾きで動かす"""
    s = cv2.GaussianBlur(v, (0, 0), .8); K = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * r + 1, 2 * r + 1)); lo, hi = cv2.erode(s, K), cv2.dilate(s, K); C = hi - lo
    k = np.clip((v - lo) / np.maximum(C, 1), 0, 1); q = np.clip((k - .5 + w) / (2 * w), 0, 1); q = q * q * (3 - 2 * q); d = (q - k) * C
    mv = _box(v, r); var = _box(v * v, r) - mv * mv + 4.; a = np.clip((C - c0) / (c1 - c0), 0, 1) * m
    gr = cv2.dilate(np.hypot(cv2.Sobel(v, cv2.CV_32F, 1, 0), cv2.Sobel(v, cv2.CV_32F, 0, 1)) / 8, np.ones((5, 5), np.uint8)); a = a * np.clip((.46 - gr / np.maximum(C, 1)) / .16, 0, 1)      # もともと 2 画素以内で変わるふちは、なめらかなまま残す（ゲームの描き方がふちを読み取れるように）
    for c in range(3): x = g[..., c]; sl = (_box(x * v, r) - _box(x, r) * mv) / var; out[..., c] += a * np.clip(sl, -2.5, 2.5) * d

def sharpen(g, m, r=4):
    """g: BGR float（0〜255）、m: かける強さ 0〜1（舗装の所だけ）。戻り値は同じ形"""
    g = g.astype(np.float32); m = m.astype(np.float32); o = g.copy(); L = g @ np.float32([.2, .45, .35]); _axis(g, L, m, r, 26, 52, .16, o)
    h = o.copy(); q = o[..., 2] - o[..., 1]; _axis(o, q, m, r, 13, 26, .2, h); return np.clip(h, 0, 255)
