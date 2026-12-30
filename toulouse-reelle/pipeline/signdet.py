"""領域の色分けが見のがした標識（建物を背にした案内板など）を、物体検出のモデル（yoloe_model.py）で見つける。
写真ごとに 8 方向を大きく切り出して「標識」の箱を集め、2 枚以上の写真の視線が高さまであう所を、板の位置とする。
  python3 signdet.py <並列> <X,Y> …   出力 $OUT/sdet/X_Y.json : [[写真の番号, 種類, 点数, 言葉, 中心の向き(3), 横の角度, 縦の角度], …]"""
import sys, os
for k in ('OMP_NUM_THREADS', 'OPENBLAS_NUM_THREADS'): os.environ.setdefault(k, '1')
os.environ['DETM'] = os.environ.get('SDETM', 's')
import json, math, time, numpy as np, cv2
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import *
import panolib as PL, facades as F, lanterns as LA, things as TH
cv2.setNumThreads(1); WORDS = ['traffic sign', 'street sign', 'sign', 'signage', 'parking sign', 'warning sign', 'stop sign']; W0, H0_, FOV, PITCH = 640, 384, 52, 5

def cell(X, Y, d0=7.):
    P, S = TH.pick(X, Y, d0); M = PL.panos(); O = []; fl = W0 / 2 / math.tan(math.radians(FOV / 2)); cx, cy = np.meshgrid(np.arange(W0) + .5 - W0 / 2, H0_ / 2 - np.arange(H0_) - .5); D0 = np.stack([cx, np.full_like(cx, fl), cy], -1); b = math.radians(PITCH); Rp = np.array([[1, 0, 0], [0, math.cos(b), -math.sin(b)], [0, math.sin(b), math.cos(b)]])
    for i in S:
        m = M['M'][M['idx'][P['ids'][i]]]; q = PL.ppath(m, 'hd'); q = q if os.path.exists(q) else PL.get_pano(m, 'sd'); I = cv2.imread(q, cv2.IMREAD_REDUCED_COLOR_2 if q and 'hd' in os.path.basename(os.path.dirname(q)) + os.path.basename(q) else 1) if q else None
        if I is None: continue
        R = P['R'][i]; h0 = math.atan2(R[1, 0], R[0, 0])
        for k in range(8):
            a = math.radians(k * 45 + 22.5); Q = np.array([[math.cos(a), math.sin(a), 0], [-math.sin(a), math.cos(a), 0], [0, 0, 1]]) @ Rp; D = (D0 @ Q.T) @ R; u = np.arctan2(D[..., 0], D[..., 1]) / (2 * np.pi) + .5; v = .5 - np.arcsin(D[..., 2] / np.linalg.norm(D, axis=-1)) / np.pi
            im = cv2.remap(I, (u * I.shape[1] - .5).astype(np.float32), (v * I.shape[0] - .5).astype(np.float32), cv2.INTER_LINEAR, borderMode=cv2.BORDER_WRAP)
            for x0, y0, x1, y1, s, w, ot in LA.detect(im, WORDS, .12, iou=.5):
                if x0 < 2 or x1 > W0 - 2 or y0 < 2: continue
                r = Q @ np.array([(x0 + x1) / 2 - W0 / 2, fl, H0_ / 2 - (y0 + y1) / 2]); l = np.linalg.norm(r); r /= l
                O.append([str(P['ids'][i]), str(P['kind'][i]), round(s, 3), WORDS.index(w), *[round(float(e), 5) for e in r], round((x1 - x0) / l, 5), round((y1 - y0) / l, 5), round(ot, 3)])
    return O, len(S)

def run(a):
    X, Y = a; f = f'{OUT}/sdet/{X}_{Y}.json'; t = time.time()
    if os.path.exists(f): return a, 0
    O, n = cell(X, Y); json.dump(O, open(f + '~', 'w')); os.replace(f + '~', f); return a, n, 'photos', len(O), 'boxes', round(time.time() - t, 1)

if __name__ == '__main__':
    from multiprocessing import Pool
    os.makedirs(OUT + '/sdet', exist_ok=True); L = [tuple(map(int, a.split(','))) for a in sys.argv[2:]]
    with Pool(int(sys.argv[1])) as p:
        for r in p.imap_unordered(run, L): print(*r, flush=True)
