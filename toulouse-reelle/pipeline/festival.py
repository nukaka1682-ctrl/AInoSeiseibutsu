"""点群と新しい航空写真（2022 年 6 月）に写っている、川べりの公園（プレリー・デ・フィルトル）の音楽祭のテント・屋台・照明塔を外す。
ふだんの公園が写っている古い 5 cm 写真と見くらべる。建物: hit()（charts.load_cells）、木とまちがえた物: tree()（props.py）、地面の写真: mask()（ground.aerial）"""
import numpy as np, shapely, shapely.geometry as sg
from common import *
Z = sg.Polygon([(-195, -45), (-195, -50), (-250, -215), (-261, -250), (-275, -294), (-283, -317), (-303, -378), (-322, -440), (-228, -440), (-206, -380), (-198, -340), (-192, -300), (-185, -250), (-180, -200), (-174, -165), (-172, -120), (-175, -80), (-180, -50)])
IDS = set(range(157499, 157505))                                               # 地図（BD TOPO）にも書かれてしまったテント
_p = None

def hit(r):
    """音楽祭のテントか（住所の台帳にない箱と、上の番号だけ）"""
    if r.get('id') != -1 and r.get('id') not in IDS: return False
    c = shapely.from_wkb(r['poly']).centroid; return Z.contains(sg.Point(c.x - E0, c.y - N0))

def near(X, Y): return Z.intersects(sg.box(X - E0 - 16, Y - N0 - 16, X - E0 + 266, Y - N0 + 266))

def mask(X, Y, m, res, n):
    """区域の内側（北が上、左上のすみ X − m, Y + 250 + m）"""
    import cv2
    o = np.zeros((n, n), np.uint8); c = np.asarray(Z.exterior.coords); cv2.fillPoly(o, [np.round(np.c_[(c[:, 0] + E0 - X + m) / res, (Y + 250 + m - c[:, 1] - N0) / res]).astype(np.int32)], 1); return o > 0

def tree(X, Y, J):
    """木の一覧 → 外す番号（区域の中で、古い写真に木が写っていない物と、並木の下の低い物）"""
    global _p
    if not near(X, Y): return set()
    import trees as T, cv2
    I = T.ortho('pcrs', X, Y, 12, .1).astype(np.float32); n = len(I); g = I[..., 1] - np.maximum(I[..., 0], I[..., 2]); o = set(); yy, xx = np.mgrid[:n, :n]
    for i, t in enumerate(J):
        if not Z.contains(sg.Point(t[1] - E0, t[2] - N0)): continue
        r = max(3., t[6] / 100 * max(t[8][0], t[8][1]) * .35 / .1); u, v = (t[1] - X + 12) / .1, (Y + 262 - t[2]) / .1; a, b, c, d = [int(np.clip(q, 0, n)) for q in (v - r, v + r + 1, u - r, u + r + 1)]; m = (yy[a:b, c:d] - v) ** 2 + (xx[a:b, c:d] - u) ** 2 < r * r
        if not m.any(): continue
        dead = (g[a:b, c:d][m] > 2).mean() < .35 and (I[a:b, c:d, 1][m] < 95).mean() < .5; low = t[4] < 5 and t[2] - N0 > -260 and any(q[4] > 8 and np.hypot(q[1] - t[1], q[2] - t[2]) < q[6] / 100 * max(q[8][0], q[8][1]) * .45 for q in J)
        if dead or low: o.add(i)                                             # low: 並木の下に並んでいた屋台
    return o
