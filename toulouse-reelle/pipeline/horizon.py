"""地平線: 街の外の丘（20 km 四方）の粗い地形と、低い解像度の航空写真（IGN）。
使い方: python3 horizon.py <出力フォルダ> [街の半径 m]   → hz.json, hz.webp"""
import sys, os, json, numpy as np, cv2
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import *
W = 'https://data.geopf.fr/wms-r/wms?SERVICE=WMS&VERSION=1.3.0&REQUEST=GetMap&CRS=EPSG:2154&STYLES='
def get(q, p): return fetch(W + q, p, timeout=180)
def main(out, R=2500., half=10000., n=161, px=2048):
    cx, cy = 573886., 6279052.; os.makedirs(RAW + '/hz', exist_ok=True); s = 2 * half / (n - 1); x0, y0 = cx - half, cy - half
    bb = f'{x0 - s / 2},{y0 - s / 2},{x0 + 2 * half + s / 2},{y0 + 2 * half + s / 2}'; f = RAW + '/hz/z.bil'; get(f'&LAYERS=ELEVATION.ELEVATIONGRIDCOVERAGE.HIGHRES&FORMAT=image/x-bil;bits=32&BBOX={bb}&WIDTH={n}&HEIGHT={n}', f); z = np.fromfile(f, np.float32); print(z.size, n * n, z.min(), z.max()); z = z.reshape(n, n)[::-1]; z = np.where((z < 50) | (z > 600), np.median(z), z) - H0
    im = np.zeros((px, px, 3), np.uint8); k = 2; w = px // k
    for a in range(k):
        for b in range(k): g = f'{RAW}/hz/o_{a}_{b}.jpg'; t = 2 * half / k; get(f'&LAYERS=HR.ORTHOIMAGERY.ORTHOPHOTOS&FORMAT=image/jpeg&BBOX={x0 + a * t},{y0 + b * t},{x0 + (a + 1) * t},{y0 + (b + 1) * t}&WIDTH={w}&HEIGHT={w}', g); im[(k - 1 - b) * w:(k - b) * w, a * w:(a + 1) * w] = cv2.imread(g)
    os.makedirs(out, exist_ok=True); im = teinte(im); cv2.imwrite(out + '/hz.webp', im, [cv2.IMWRITE_WEBP_QUALITY, 70]); json.dump(dict(n=n, s=s, x0=round(x0 - E0, 1), y0=round(y0 - N0, 1), z=[round(float(v), 1) for v in z.ravel()]), open(out + '/hz.json', 'w'), separators=(',', ':')); print('ok', os.path.getsize(out + '/hz.webp') // 1000, os.path.getsize(out + '/hz.json') // 1000)
def teinte(im):                                                                             # 遠くの航空写真は青く暗い。森は緑、畑は土の色に見えるように、明るくして青みを引く
    v = (im.astype(np.float32) / 255) ** .72 * np.float32([.76, 1., 1.05]); return np.clip(v * 255 + .5, 0, 255).astype(np.uint8)

if __name__ == '__main__': main(sys.argv[1], *map(float, sys.argv[2:3]))
