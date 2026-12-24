"""点群では「建物」に分類されているが、本当は道である所（下に店や水面があって、道の面が屋根のように写っている）。橋の床版として扱う。
tools: 道の中心線が建物の点の上を通り、つながる道と同じ高さになっている所を探して選んだ。"""
import numpy as np, shapely, shapely.geometry as sg
from common import *
# (原点からの m の多角形, 床の高さの範囲)
AREA = [
    ([(-489.5, 241.5), (-476., 238.), (-455.5, 277.5), (-468.8, 282.5)], (9.8, 13.4)),               # サン・ピエール橋の西の坂（下は店の並ぶアーチ）
    ([(109.5, -735.2), (144., -740.4), (126., -765.4), (106.3, -763.4)], (12.4, 14.0)),              # サン・ミシェル橋の東の岸
    (list(sg.LineString([(-1040., 427.5), (-1026., 419.5), (-1015.7, 411.3), (-1004., 401.), (-992., 390.)]).buffer(3.6, cap_style='flat').exterior.coords), (6.2, 8.4)),   # 川ぞいの堤防の上の道（Abattoirs の西）
    ([(1520.9, -511.1), (1521.9, -511.6), (1522.9, -515.2), (1526.1, -516.1), (1541.6, -511.8), (1547.3, -510.4), (1546.1, -506.), (1540.9, -505.6), (1527.6, -509.6)], (28., 29.4)),     # 線路をまたぐ歩道橋（東）
]
P = [sg.Polygon(q).buffer(0) for q, _ in AREA]

def fill(b, x0, y1, r, win):
    """橋の高さの格子 b に、この場所の「建物」の点の高さを足す。win(k, x0, y0, x1, y1) = 格子の窓"""
    for (q, (lo, hi)), p in zip(AREA, P):
        a = np.array(p.bounds) + [E0, N0, E0, N0]; X0, Y0, X1, Y1 = math.floor(a[0] / 2) * 2, math.floor(a[1] / 2) * 2, math.ceil(a[2] / 2) * 2, math.ceil(a[3] / 2) * 2; i, j = int(round((y1 - Y1) / r)), int(round((X0 - x0) / r)); n, m = int((Y1 - Y0) / r), int((X1 - X0) / r)
        if i < 0 or j < 0 or i + n > b.shape[0] or j + m > b.shape[1]: continue
        k = win('bld', X0, Y0, X1, Y1); f = k.shape[0] // n; k = np.where((k - H0 > lo) & (k - H0 < hi), k, np.nan); k = np.stack([k[u::f, v::f] for u in range(f) for v in range(f)]); k = np.nanmedian(np.where(np.isfinite(k).any(0), k, 0), 0) * np.where(np.isfinite(k).any(0), 1, np.nan)
        x = X0 - E0 + (np.arange(m) + .5) * r; y = Y1 - N0 - (np.arange(n) + .5) * r; xx, yy = np.meshgrid(x, y); s = shapely.contains_xy(p, xx, yy); w = b[i:i + n, j:j + m]; w[:] = np.where(s & ~((w - H0 > lo - .6) & (w - H0 < hi + .6)), k, w)
    return b

def hit(r):
    """この場所の、自動で作った箱（建物ではないので使わない）"""
    if (r.get('attr') or {}).get('src') != 'lid': return False
    p = shapely.from_wkb(r['poly']) if isinstance(r['poly'], bytes) else r['poly']; c = p.representative_point(); c = sg.Point(c.x - E0, c.y - N0) if c.x > 1e5 else c
    return any(q.buffer(1.).contains(c) for q in P)
