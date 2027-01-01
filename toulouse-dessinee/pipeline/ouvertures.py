"""壁ごとの窓・扉・店・バルコニーの位置と、壁の色を測る。
前の版で作った「正面から見た壁の図」を、見分けるモデル（YOLOE）に見せて、枠だけを取り出す。図（写真）そのものは保存しない。
使い方: python3 ouvertures.py <並列> X,Y …   → d3/ouv/X_Y.json {チャート番号: {o: [[種類, s0, z0, s1, z1, 確かさ], …], c: [明るい壁の色 RGB], q: 質}}"""
import math, sys, os, json, pickle, numpy as np, cv2
W = os.environ['WORK']; OUT = W + '/d3/ouv'; P = 48.                      # 1 m あたりの画素
WORDS = json.load(open(W + '/models/yoloe/fac.json')); K = {}
for k, q in dict(w=['window', 'glass window', 'window frame', 'shutter', 'window screen', 'blind', 'floor window', 'bay window'], d=['door', 'doorway', 'barn door', 'garage door', 'archway', 'glass door'], a=['arch'], b=['balcony', 'grille'], s=['storefront', 'shopfront', 'shop window', 'display window'], n=['awning'], g=['signage', 'sign'], x=['box', 'tree', 'car'], c=['cornice']).items():
    for w in q: K[w] = k
KI = [K.get(w, 'x') for w in WORDS]

def image(v):
    """帯ごとの図を 1 枚にする。戻り値: 図, 上の高さ"""
    zt = max(b['zt'] for b in v['b']); zb = min(b['zb'] for b in v['b']); w = max(8, int(v['len'] * P)); im = np.zeros((max(8, int((zt - zb) * P)), w, 3), np.uint8)
    for b in sorted(v['b'], key=lambda b: b['D']):
        a = cv2.imdecode(np.frombuffer(b['im'], np.uint8), 1); y0, y1 = int((zt - b['zt']) * P), int((zt - b['zb']) * P)
        if y1 > y0: a = cv2.resize(a, (w, y1 - y0), interpolation=cv2.INTER_AREA); h = min(y1, len(im)) - y0; im[y0:y0 + h] = a[:h]
    return im, zt

def nms(B, S, t=.5):
    o = []; I = list(np.argsort(-S))
    while I:
        i = I.pop(0); o.append(i); k = []
        for j in I:
            x0, y0 = np.maximum(B[i][:2], B[j][:2]); x1, y1 = np.minimum(B[i][2:], B[j][2:]); q = max(0, x1 - x0) * max(0, y1 - y0); a, b = ((z[2] - z[0]) * (z[3] - z[1]) for z in (B[i], B[j]))
            if q / max(a + b - q, 1e-6) < t and q / max(min(a, b), 1e-6) < .8: k.append(j)
        I = k
    return o

def detect(S, im):
    h, w = im.shape[:2]; out = []; T = 1280; st = 960
    for x in range(0, max(1, w - 320), st):
        for y in range(0, max(1, h - 320), st):
            t = im[y:y + T, x:x + T]; hh, ww = [(n + 159) // 160 * 160 for n in t.shape[:2]]; p = np.full((hh, ww, 3), 114, np.uint8); p[:t.shape[0], :t.shape[1]] = t
            r = S.run(None, {'x': (p[:, :, ::-1].transpose(2, 0, 1)[None] / 255.).astype(np.float32)})[0]; c = r[:, 4:]; k = c.argmax(1); s = c.max(1); m = s > .05
            for b, kk, ss in zip(r[m][:, :4], k[m], s[m]): out.append((KI[kk], *(b + [x, y, x, y]), float(ss)))
    R = []
    for g in 'wdabsngc':
        L = [o for o in out if (o[0] == g or (g == 'd' and False))]
        if L: B = np.array([o[1:5] for o in L]); R += [L[i] for i in nms(B, np.array([o[5] for o in L]))]
    return R

def voir(S, im, k):
    """k < 1: 小さくしてから探す（1.6 km より外側。1.8 倍速い）"""
    if k == 1.: return detect(S, im)
    return [(d[0], *(float(x) / k for x in d[1:5]), *d[5:]) for d in detect(S, cv2.resize(im, None, fx=k, fy=k, interpolation=cv2.INTER_AREA))]

MOT = []
def moteur():
    """計算エンジン。OpenVINO があれば使う（AMX のある CPU で約 3 倍速い）。なければ ONNX Runtime"""
    if MOT: return MOT[0]
    f = W + '/models/yoloe/fac.onnx'
    try:
        import openvino as ov; c = ov.Core(); m = c.compile_model(c.read_model(f), 'CPU', {'INFERENCE_NUM_THREADS': 1, 'PERFORMANCE_HINT': 'LATENCY'})
        class M: run = staticmethod(lambda _, d: [m(d)[0]])
        MOT.append(M)
    except ImportError:
        import onnxruntime as ort; o = ort.SessionOptions(); o.intra_op_num_threads = 1; MOT.append(ort.InferenceSession(f, o))
    return MOT[0]

def run(cel):
    if os.path.exists(f'{OUT}/{cel[0]}_{cel[1]}.json'): return cel, 'deja'
    S = moteur(); F = pickle.load(open(f'{W}/out/fac/{cel[0]}_{cel[1]}.pkl', 'rb')); R = {}
    for i, v in F.items():
        if not v or v['len'] < 1.5 or not v.get('ids') or (v['q'] < .2 and not (v['miss'] < .05 and v['q'] > .1 and v['len'] > 5)): continue
        im, zt = image(v)
        if min(im.shape[:2]) < 40: continue
        D = voir(S, im, 1. if math.hypot(cel[0] + 125 - 574285, cel[1] + 125 - 6279620) < 1600 else .75) if (v['q'] >= .3 and v['miss'] < .6 or v['miss'] < .05) and v['len'] > 2.2 else []                 # 写りの悪い壁は色だけ（窓は規則で並べる）
        g = im.reshape(-1, 3).astype(float); y = g @ [.114, .587, .299]; ok = (y > 25); m = np.zeros(im.shape[:2], bool)
        for d in D:
            if d[0] in 'wdsnbg': x0, y0, x1, y1 = np.maximum(0, np.array(d[1:5])).astype(int); m[y0:y1, x0:x1] = 1
        m[int(len(m) * .9):] = 1; ok &= ~m.ravel(); q = g[ok] if ok.sum() > 400 else g; yy = q @ [.114, .587, .299]; c_ = np.median(q[yy >= np.percentile(yy, 45)], 0)[::-1]
        H, Wd = im.shape[:2]; me = lambda x0, y0, x1, y1: [int(a) for a in np.median(im[int(max(y0, 0)):int(max(y1, 1)), int(max(x0, 0)):int(max(x1, 1))].reshape(-1, 3), 0)[::-1]] if x1 - x0 > 1 and y1 - y0 > 1 and x1 > 1 and x0 < Wd - 1 and y1 > 1 and y0 < H - 1 else None
        for d in D:                                                                                   # 中の色・左右の色（よろい戸）・上の色（まぐさ）
            x0, y0, x1, y1 = d[1:5]; w, h = x1 - x0, y1 - y0; d_ = ([me(x0 + w * .2, y0 + h * .2, x1 - w * .2, y1 - h * .2), me(x0 - w * .42, y0 + h * .2, x0 - w * .08, y1 - h * .2), me(x1 + w * .08, y0 + h * .2, x1 + w * .42, y1 - h * .2), me(x0, y0 - 16, x1, y0 - 4)],); D[D.index(d)] = (*d, *d_)
        # 並び（行と列）から、見落とした窓を足す。行 = 上下がそろう窓、列 = 中心がそろう窓。列に合う所だけに置く
        Q = [d for d in D if d[0] == 'w' and d[5] > .09 and .45 * P < d[3] - d[1] < 3.2 * P and .5 * P < d[4] - d[2] < 4.2 * P]; rows = []; cols = []
        for a in sorted(Q, key=lambda d: -d[5]):
            zc, h_, xc, w_ = (a[2] + a[4]) / 2, a[4] - a[2], (a[1] + a[3]) / 2, a[3] - a[1]
            r = next((r for r in rows if abs(r[0][0] - zc) < .35 * r[0][1]), None); (r.append((zc, h_, xc, w_, a)) if r else rows.append([(zc, h_, xc, w_, a)]))
            c = next((c for c in cols if abs(c[0][0] - xc) < .45 * c[0][1]), None); (c.append((xc, w_, a[5])) if c else cols.append([(xc, w_, a[5])]))
        G = cv2.GaussianBlur(cv2.cvtColor(im, cv2.COLOR_BGR2GRAY), (0, 0), 2)
        for r in rows:
            zc, h_ = (float(np.median([q[j] for q in r])) for j in (0, 1)); w_ = float(np.median([q[3] for q in r])); t0 = r[0][4]; x0, y0, x1, y1 = [int(max(a, 0)) for a in t0[1:5]]; t = G[y0:y1, x0:x1]
            for c in cols:
                if len(c) < 2 and len(r) < 3: continue
                xc = float(np.median([q[0] for q in c])); b = [xc - w_ / 2, zc - h_ / 2, xc + w_ / 2, zc + h_ / 2]
                if b[0] < 0 or b[2] > Wd or any(min(b[2], d[3]) - max(b[0], d[1]) > .2 * w_ and min(b[3], d[4]) - max(b[1], d[2]) > .25 * h_ for d in D if d[0] in 'wd' and d[5] > .09): continue
                z = G[max(0, int(b[1]) - 20):int(b[3]) + 20, max(0, int(b[0]) - 20):int(b[2]) + 20]
                if t.size < 400 or z.shape[0] < t.shape[0] or z.shape[1] < t.shape[1]: continue
                v_ = float(cv2.matchTemplate(z, t, cv2.TM_CCOEFF_NORMED).max())
                if v_ < .33: continue
                x0_, y0_, x1_, y1_ = b; D.append(('w', *b, .1 + round(v_ * .3, 2), (me(x0_ + w_ * .2, y0_ + h_ * .2, x1_ - w_ * .2, y1_ - h_ * .2), me(x0_ - w_ * .42, y0_ + h_ * .2, x0_ - w_ * .08, y1_ - h_ * .2), me(x1_ + w_ * .08, y0_ + h_ * .2, x1_ + w_ * .42, y1_ - h_ * .2), me(x0_, y0_ - 16, x1_, y0_ - 4))))
        R[i] = dict(s=[int(Wd), int(H)], o=[[d[0], *(round(float(a), 2) for a in (d[1] / P, zt - d[4] / P, d[3] / P, zt - d[2] / P)), round(d[5], 2), d[6][0] if d[6] else None, d[6][1] if d[6] else None, d[6][2] if d[6] else None] for d in D], c=[int(a) for a in c_], q=round(float(v['q']), 2), m=round(float(v['miss']), 2))
    os.makedirs(OUT, exist_ok=True); json.dump(R, open(f'{OUT}/{cel[0]}_{cel[1]}.json', 'w')); return cel, len(R), sum(len(r['o']) for r in R.values())

if __name__ == '__main__':
    from multiprocessing import Pool
    with Pool(int(sys.argv[1]), maxtasksperchild=12) as p:
        for r in p.imap_unordered(run, [tuple(map(int, a.split(','))) for a in sys.argv[2:]]): print(r, flush=True)
