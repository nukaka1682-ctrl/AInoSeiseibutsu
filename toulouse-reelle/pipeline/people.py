"""できた壁の写真に、人や車の一部が描かれてしまっていないかを調べる（領域分けがもらした頭・腕・ガラスに映った人など）。
壁の足元（地面から 2.9 m まで）の絵を並べて学習済みモデル（yoloe_model.py）で見て、見つけた所を返す。facades_run.py が、その部分だけ別の写真に差し替える。
石像・ポスターは、そのほうが点数が高いので残る。"""
import cv2, numpy as np
from common import *
import facades as F
WORDS = ('person', 'car', 'van', 'truck', 'bus', 'motorcycle', 'motorbike', 'scooter', 'moped', 'bicycle'); D0, ROW, SEG = 64, 213, 10.

def find(C, res, keys=None, conf=.2):
    """{壁の番号: [(s0, s1, z0, z1, 点数, 種類 0 人 1 車 2 二輪)]}"""
    import lanterns as LA
    Q = []; O = {}; CV = {}
    for i, r in res.items():
        if not r or 'b' not in r or r.get('fin') or r.get('far', 0) > .5 or keys is not None and i not in keys or C[i].get('opt'): continue
        b = r['b'][-1]; zg = np.asarray(r['zg'], float); sg = (np.arange(len(zg)) * 6 + .5) / F.DL
        if b['zb'] > zg.max() + 1.6 or b['zt'] < zg.min() + .5: continue
        im = cv2.imdecode(np.frombuffer(b['im'], np.uint8), 1); L = r['len']; k = D0 / b['D']
        if im is None: continue
        if abs(k - 1) > .02: im = cv2.resize(im, (max(8, round(L * D0)), max(8, round((b['zt'] - b['zb']) * D0))), interpolation=cv2.INTER_AREA if k < 1 else cv2.INTER_LINEAR)
        cv = cv2.imdecode(np.frombuffer(b['cov'], np.uint8), 0); CV[i] = (cv, b['zt'], cv.shape[1] / L, cv.shape[0] / (b['zt'] - b['zb']))      # 見えている所（写真が本当にこの壁を写している所）だけを調べる
        n = max(1, int(np.ceil((L - 1.2) / (SEG - 1.2))))
        for j in range(n):
            s0 = min(j * (SEG - 1.2), max(0., L - SEG)); g = float(np.median(np.interp(np.linspace(s0, min(L, s0 + SEG), 9), sg, zg))); y0 = int((b['zt'] - g - 2.9) * D0); x0 = int(s0 * D0); a = im[max(0, y0):max(0, y0 + 200), x0:x0 + 640]
            if a.shape[0] > 24 and a.shape[1] > 24 and a.std() > 4: Q.append((i, x0 / D0, b['zt'] - max(0, y0) / D0, a))
    Q.sort(key=lambda q: -q[3].shape[1]); V = []; cur = []                                       # 横に詰めて 3 段に並べる
    for q in Q:
        w = q[3].shape[1]; e = next((e for e in cur if e[1] + w <= 640), None)
        if e is None:
            if len(cur) % 3 == 0: V.append([])
            e = [len(V) - 1, 0, len(cur) % 3]; cur.append(e)
        V[e[0]].append((q, e[1], e[2] * ROW)); e[1] += w + 24
        if len(cur) > 60: cur = cur[-60:] if len(cur) % 3 == 0 else cur
    for v in V:
        c = np.full((640, 640, 3), 90, np.uint8)
        for (i, s, z, a), x, y in v: c[y:y + a.shape[0], x:x + a.shape[1]] = a
        for x0, y0, x1, y1, sc, w, ot in LA.detect(c, WORDS, conf, 's'):
            for (i, s, z, a), x, y in v:
                h_, w_ = a.shape[:2]; u0, u1, v0, v1 = max(x0, x), min(x1, x + w_), max(y0, y), min(y1, y + h_)
                if u1 - u0 < .5 * (x1 - x0) or v1 - v0 < .5 * (y1 - y0): continue
                bw, bh = (u1 - u0) / D0, (v1 - v0) / D0
                zb = 2.9 - (v1 - y) / D0                                                   # 箱の下端の、地面からの高さ
                if w == 'person' and not (ot < sc and bh > .16 and bw < 2.6) or w != 'person' and not (sc > .3 and ot < sc and bw > .45 and zb < .5): continue      # 高い所の車は、窓に映ったもの
                S0, S1, Z0, Z1 = s + (u0 - x) / D0, s + (u1 - x) / D0, z - (v1 - y) / D0, z - (v0 - y) / D0; cv, zt, kx, ky = CV[i]; q = cv[max(0, int((zt - Z1) * ky)):int((zt - Z0) * ky) + 1, int(S0 * kx):int(S1 * kx) + 1]
                if q.size and q.mean() > 80: O.setdefault(i, []).append((S0 - .1, S1 + .1, Z0 - .12, Z1 + .14, round(float(sc), 2), 0 if w == 'person' else 1 if w in WORDS[1:5] else 2))
    return O
