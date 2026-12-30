"""LiDAR HD の 1 km タイルを格子にする。
使い方: python3 lidar_raster.py [並列数] [半径m]
出力（$OUT/ras/<Xkm>_<Ykm>_<層>.png、16 bit、値 = (標高 - 90 m) を cm で。0 = データなし。行 0 = 北端）
  bld  0.25 m  建物・橋・その他の構造物の最高点（クラス 6, 67）
  brg  0.25 m  橋の床版の最高点（クラス 17）
  veg  0.25 m  木の最高点（クラス 4, 5）
  vlo  0.5 m   木の最低点（クラス 4, 5。樹冠の下の高さ）
  oth  0.25 m  未分類の最高点（クラス 1, 64。車・街灯・人など）
  gnd  0.5 m   地面の平均（クラス 2。穴は埋めない）
  wat  1.0 m   水面の平均（クラス 9）
"""
import sys, os, numpy as np, laspy, cv2, time
from multiprocessing import Pool
from numba import njit
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import *

RAS = OUT + '/ras'; ZB = 90.0

@njit(cache=True)
def bin_minmax(ix, iy, z, sel, A, mode):
    for i in range(len(z)):
        if not sel[i]: continue
        a = ix[i]; b = iy[i]; v = z[i]
        if a < 0 or b < 0 or a >= A.shape[1] or b >= A.shape[0]: continue
        c = A[b, a]
        if c == 0 or (mode > 0 and v > c) or (mode < 0 and v < c): A[b, a] = v

@njit(cache=True)
def bin_sum(ix, iy, z, sel, S, N):
    for i in range(len(z)):
        if not sel[i]: continue
        a = ix[i]; b = iy[i]
        if a < 0 or b < 0 or a >= S.shape[1] or b >= S.shape[0]: continue
        S[b, a] += z[i]; N[b, a] += 1

def one(f):
    n = os.path.basename(f); X = int(n[8:12]); Y = int(n[13:17])      # 北西の角
    key = f'{RAS}/{X}_{Y}_'
    if os.path.exists(key + 'wat.png'): return n, 0
    t = time.time()
    B = {k: np.zeros((4000, 4000), np.uint16) for k in ('bld', 'brg', 'veg', 'oth')}
    vlo = np.zeros((2000, 2000), np.uint16)
    gs = np.zeros((2000, 2000)); gn = np.zeros((2000, 2000), np.int32)
    ws = np.zeros((1000, 1000)); wn = np.zeros((1000, 1000), np.int32)
    np_ = 0
    with laspy.open(f, laz_backend=laspy.LazBackend.Lazrs) as r:
        sx, sy, sz = r.header.scales; ox, oy, oz = r.header.offsets
        for c in r.chunk_iterator(8_000_000):
            np_ += len(c)
            x = np.asarray(c.X) * sx + ox - X * 1000; y = Y * 1000 - (np.asarray(c.Y) * sy + oy)
            z = np.clip(np.round((np.asarray(c.Z) * sz + oz - ZB) * 100), 1, 65535).astype(np.uint16)
            k = np.asarray(c.classification)
            ix = np.floor(x * 4).astype(np.int32); iy = np.floor(y * 4).astype(np.int32)
            bin_minmax(ix, iy, z, (k == 6) | (k == 67), B['bld'], 1)
            bin_minmax(ix, iy, z, k == 17, B['brg'], 1)
            v = (k == 4) | (k == 5)
            bin_minmax(ix, iy, z, v, B['veg'], 1)
            bin_minmax(ix, iy, z, (k == 1) | (k == 64), B['oth'], 1)
            jx = ix >> 1; jy = iy >> 1
            bin_minmax(jx, jy, z, v, vlo, -1)
            bin_sum(jx, jy, z, k == 2, gs, gn)
            bin_sum(jx >> 1, jy >> 1, z, k == 9, ws, wn)
    B['vlo'] = vlo
    B['gnd'] = np.where(gn > 0, np.round(gs / np.maximum(gn, 1)), 0).astype(np.uint16)
    B['wat'] = np.where(wn > 0, np.round(ws / np.maximum(wn, 1)), 0).astype(np.uint16)
    for k in ('bld', 'brg', 'veg', 'oth', 'vlo', 'gnd', 'wat'):
        cv2.imwrite(key + k + '.png', B[k], [cv2.IMWRITE_PNG_COMPRESSION, 1])
    return n, np_, round(time.time() - t, 1)

if __name__ == '__main__':
    os.makedirs(RAS, exist_ok=True)
    import glob
    fs = glob.glob(RAW + '/lidar/*.laz')
    cx, cy = PONT_NEUF
    def d(f):
        n = os.path.basename(f); X = int(n[8:12]) * 1000 + 500; Y = int(n[13:17]) * 1000 - 500
        return np.hypot(X - cx, Y - cy)
    fs.sort(key=d)
    R = float(sys.argv[2]) if len(sys.argv) > 2 else 1e9
    fs = [f for f in fs if d(f) < R]
    with Pool(int(sys.argv[1]) if len(sys.argv) > 1 else 3) as p:
        for r in p.imap(one, fs): print(*r, flush=True)
