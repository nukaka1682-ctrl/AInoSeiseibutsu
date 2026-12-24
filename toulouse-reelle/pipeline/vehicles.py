"""5 cm 航空写真から、車・バス・トラックを向きつきの四角で見つける（影の中や、木のすき間の車も。20 cm の写真では、ほとんど見つからない）。
  python3 vehicles.py run <並べる数> X,Y … / near <数> E N 半径 / show X,Y x,y 半径 out.jpg
出力 out/veh/X_Y.npy: (n, 7) [E, N, 向き(度、東から左回り), 長さ, 幅, 確からしさ, 種類(0 車 1 大型)]
"""
import os, sys, time, numpy as np, cv2
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import *
MD = WORK + '/models/obb/yolov8m-obb.onnx'; VD = OUT + '/veh'; NC = 15; _S = None

def net():
    global _S
    if _S is None: import onnxruntime as ort; o = ort.SessionOptions(); o.intra_op_num_threads = int(os.environ.get('VT', 2)); o.enable_cpu_mem_arena = o.enable_mem_pattern = False; _S = ort.InferenceSession(MD, o, providers=['CPUExecutionProvider'])
    return _S

def raw(im, th=.18):
    """BGR の絵 (h, w は 32 の倍数) → [x, y, 長さ, 幅, 角度, 確からしさ, 種類]（画素）"""
    x = im[None, :, :, ::-1].transpose(0, 3, 1, 2).astype(np.float32) / 255; o = []
    for y, s in zip(net().run(None, {'x': np.ascontiguousarray(x)}), (8, 16, 32)):
        y = y[0]; c = y[5 + np.array([10, 9])]; k = c.argmax(0); p = c.max(0); j, i = np.nonzero(p > th)
        if not len(j): continue
        l, t, r, b, a = y[:5, j, i]; ca, sa = np.cos(a), np.sin(a); fx, fy = (r - l) / 2, (b - t) / 2; w, h = (l + r) * s, (t + b) * s; cx, cy = (i + .5 + fx * ca - fy * sa) * s, (j + .5 + fx * sa + fy * ca) * s; q = w < h; o.append(np.stack([cx, cy, np.where(q, h, w), np.where(q, w, h), a + q * np.pi / 2, p[j, i], k[j, i].astype(np.float32)], 1))
    return np.concatenate(o) if o else np.zeros((0, 7), np.float32)

def nms(D, th=.30):
    o = np.argsort(-D[:, 5]); K = []
    for i in o:
        d = D[i]; a = ((d[0], d[1]), (d[2], d[3]), float(np.degrees(d[4]))); ok = True
        for j in K:
            e = D[j]
            if np.hypot(e[0] - d[0], e[1] - d[1]) > (e[2] + d[2]) / 2: continue
            t, p = cv2.rotatedRectangleIntersection(a, ((float(e[0]), float(e[1])), (float(e[2]), float(e[3])), float(np.degrees(e[4]))))
            if t and p is not None and cv2.contourArea(cv2.convexHull(p)) > th * min(d[2] * d[3], e[2] * e[3]): ok = False; break
        if ok: K.append(i)
    return D[K]

def light(im):
    """影の中の車も見つけやすいように、暗い所を持ち上げた絵"""
    L = cv2.GaussianBlur(im.max(-1).astype(np.float32), (0, 0), 40); g = np.clip(105 / np.maximum(L, 12), .9, 3.2); return np.clip(im.astype(np.float32) * g[..., None], 0, 255).astype(np.uint8)

def find(X, Y, r=.125, m=9., T=1152):
    import trees as TR
    n = int(round((250 + 2 * m) / r)); A = light(TR.ortho('pcrs', X, Y, m, r)); R = []
    for y0 in (0, n - T):
        for x0 in (0, n - T):
            b = A[y0:y0 + T, x0:x0 + T]
            if b.max() == 0: continue
            q = raw(b); e = 6; k = ((q[:, 0] > e) | (x0 == 0)) & ((q[:, 0] < T - e) | (x0 > 0)) & ((q[:, 1] > e) | (y0 == 0)) & ((q[:, 1] < T - e) | (y0 > 0)); q = q[k]; q[:, 0] += x0; q[:, 1] += y0; R.append(q)
    D = nms(np.concatenate(R)) if R else np.zeros((0, 7), np.float32); x, y = X - m + D[:, 0] * r, Y + 250 + m - D[:, 1] * r
    return np.stack([x, y, np.degrees(-D[:, 4]) % 180, D[:, 2] * r, D[:, 3] * r, D[:, 5], D[:, 6]], 1).astype(np.float64), A

def one(a):
    X, Y = a; p = f'{VD}/{X}_{Y}.npy'
    if os.path.exists(p): return a, 0
    t = time.time(); D = find(X, Y)[0]; k = (D[:, 0] >= X) & (D[:, 0] < X + 250) & (D[:, 1] >= Y) & (D[:, 1] < Y + 250); np.save(p[:-4] + '.tmp.npy', D[k]); os.replace(p[:-4] + '.tmp.npy', p); return a, (int(k.sum()), int((D[k, 5] > .4).sum()), round(time.time() - t))

def get(X, Y, m=0.):
    """升目とまわり m の車。まだ数えていない升目は数える"""
    o = []
    for i in range(-1 if m else 0, 2 if m else 1):
        for j in range(-1 if m else 0, 2 if m else 1):
            a = (X + 250 * i, Y + 250 * j); p = f'{VD}/{a[0]}_{a[1]}.npy'
            if not os.path.exists(p) and i == j == 0: os.makedirs(VD, exist_ok=True); one(a)
            if os.path.exists(p): o.append(np.load(p))
    D = np.concatenate(o); return D[(D[:, 0] > X - m) & (D[:, 0] < X + 250 + m) & (D[:, 1] > Y - m) & (D[:, 1] < Y + 250 + m)]

def draw(im, D, X, Y, r, m, c):
    for x, y, a, l, w, s, k in D:
        e = -np.radians(a); u = np.float64([[-1, -1], [1, -1], [1, 1], [-1, 1]]) * (l / 2, w / 2); q = np.c_[(x - X + m) / r + (u[:, 0] * np.cos(e) - u[:, 1] * np.sin(e)) / r, (Y + 250 + m - y) / r + (u[:, 0] * np.sin(e) + u[:, 1] * np.cos(e)) / r]; cv2.polylines(im, [np.int32(q * 8)], True, c if k == 0 else (255, 80, 255), 1 if s < .4 else 2, cv2.LINE_AA, 3)

if __name__ == '__main__':
    os.makedirs(VD, exist_ok=True); m_ = sys.argv[1]
    if m_ == 'show':
        X, Y = map(int, sys.argv[2].split(',')); cx, cy = map(float, sys.argv[3].split(',')); R = float(sys.argv[4]); D, A = find(X, Y); A = cv2.resize(A, None, fx=2, fy=2, interpolation=cv2.INTER_CUBIC); draw(A, D, X, Y, .0625, 9., (0, 255, 255)); x, y, w = int((cx + E0 - X + 9) / .0625), int((Y + 259 - cy - N0) / .0625), int(R / .0625); cv2.imwrite(sys.argv[5], A[max(0, y - w):y + w, max(0, x - w):x + w], [1, 88]); print(len(D), (D[:, 5] > .4).sum())
    else:
        from multiprocessing import Pool
        if m_ == 'near': E, Nn, R = map(float, sys.argv[3:6]); C = sorted([(X, Y) for X in range(570000, 579000, 250) for Y in range(6274500, 6285000, 250) if np.hypot(X + 125 - E, Y + 125 - Nn) < R and os.path.exists(f'{OUT}/bld/{X}_{Y}.pkl')], key=lambda c: np.hypot(c[0] + 125 - E, c[1] + 125 - Nn))
        else: C = [tuple(map(int, a.split(','))) for a in sys.argv[3:]]
        with Pool(int(sys.argv[2]), maxtasksperchild=12) as p:
            for i, (a, r) in enumerate(p.imap_unordered(one, C)):
                if r: print(i, len(C), a, r, flush=True)
