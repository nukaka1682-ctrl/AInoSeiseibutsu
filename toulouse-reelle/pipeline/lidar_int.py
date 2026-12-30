"""LiDAR の反射の強さ（近赤外のレーザー）を、地面の点だけで格子にする。木の下でも届くので、
航空写真に写らない並木道・公園の、車道・歩道・芝・土の形がそのまま分かる。
使い方: python3 lidar_int.py [並列数] [半径m]    → $OUT/ras/<Xkm>_<Ykm>_int.png（0.25 m。青 = 強さ/6、緑 = 点の重み×40）"""
import sys, os, glob, time, numpy as np, laspy, cv2
from multiprocessing import Pool
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import *
from lidar_raster import RAS
from numba import njit
# 1 本の光が何回も反射した時は弱くなるので、回数ごとに戻す
GAIN = np.float32([1, 1, 1.42, 1.9, 2.2, 2.4, 2.5, 2.5, 2.5, 2.5, 2.5, 2.5, 2.5, 2.5, 2.5, 2.5]); WT = np.float32([1, 1, .5, .3, .15, .1, .05, .05, .05, .05, .05, .05, .05, .05, .05, .05])

@njit(cache=True)
def add(ix, iy, v, w, S, N):
    for i in range(len(v)):
        a = ix[i]; b = iy[i]
        if a < 0 or b < 0 or a >= S.shape[1] or b >= S.shape[0]: continue
        S[b, a] += v[i] * w[i]; N[b, a] += w[i]

def one(f):
    n = os.path.basename(f); X, Y = int(n[8:12]), int(n[13:17]); o = f'{RAS}/{X}_{Y}_int.png'
    if os.path.exists(o): return n, 0
    t = time.time(); S = np.zeros((4000, 4000), np.float32); W = np.zeros((4000, 4000), np.float32)
    with laspy.open(f, laz_backend=laspy.LazBackend.Lazrs) as r:
        sx, sy, sz = r.header.scales; ox, oy, oz = r.header.offsets
        for c in r.chunk_iterator(6_000_000):
            k = np.asarray(c.classification); k = np.nonzero((k == 2) | (k == 17))[0]
            if not len(k): continue
            x = (np.asarray(c.X)[k] * sx + ox - X * 1000) * 4; y = (Y * 1000 - (np.asarray(c.Y)[k] * sy + oy)) * 4; q = np.minimum(np.asarray(c.number_of_returns)[k], 15)
            add(np.floor(x).astype(np.int32), np.floor(y).astype(np.int32), np.minimum(np.asarray(c.intensity)[k].astype(np.float32) * GAIN[q], 2500), WT[q], S, W)
    I = np.where(W > 0, np.clip(S / np.maximum(W, 1e-6) / 6, 1, 255), 0).astype(np.uint8); cv2.imwrite(o + '.tmp.png', np.dstack([I, np.clip(W * 40, 0, 255).astype(np.uint8), np.zeros_like(I)]), [cv2.IMWRITE_PNG_COMPRESSION, 3]); os.replace(o + '.tmp.png', o)
    return n, round(time.time() - t, 1)

if __name__ == '__main__':
    fs = glob.glob(RAW + '/lidar/*.laz'); cx, cy = PONT_NEUF; d = lambda f: np.hypot(int(os.path.basename(f)[8:12]) * 1000 + 500 - cx, int(os.path.basename(f)[13:17]) * 1000 - 500 - cy); fs.sort(key=d); R = float(sys.argv[2]) if len(sys.argv) > 2 else 1e9; fs = [f for f in fs if d(f) < R]
    with Pool(int(sys.argv[1]) if len(sys.argv) > 1 else 2) as p:
        for r in p.imap(one, fs): print(*r, flush=True)
    print('ALLDONE')
