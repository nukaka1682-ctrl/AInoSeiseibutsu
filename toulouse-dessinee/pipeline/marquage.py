"""道の白い線を測って、くっきりした帯にする。写真は測るためだけに使い、貼らない。

細長い物だけを「まん中の線＋幅」の帯にする（文字や矢印は、くずれた形になるので入れない）。
使い方: python3 marquage.py <並列> <X,Y> …   出力 $WORK/d3/mar/X_Y.json : {b: [[幅, x, y, x, y …] …]}（原点からの m）"""
import sys, os, json, math, numpy as np, cv2
W = os.environ['WORK']; E0, N0 = 574000, 6279000; OD = W + '/d3/mar'
def cell(a):
    X, Y = a; p = f'{W}/out/gnd/{X}_{Y}'
    if not os.path.exists(p + '.webp'): return a, 0
    cv2.setNumThreads(1); im = cv2.imread(p + '.webp'); n = im.shape[0]; s = n / 250; L = cv2.cvtColor(im, cv2.COLOR_BGR2LAB).astype(np.float32); l = L[..., 0]
    c = cv2.imread(p + '_c.png', 0); rd = cv2.erode(cv2.resize((c == 1).astype(np.uint8), (n, n), interpolation=cv2.INTER_NEAREST), np.ones((7, 7), np.uint8))
    bg = cv2.resize(cv2.medianBlur(cv2.resize(l, None, fx=.25, fy=.25, interpolation=cv2.INTER_AREA).astype(np.uint8), 25), (n, n)).astype(np.float32)      # 近くの路面の明るさ
    d = cv2.GaussianBlur(l - bg, (0, 0), .8); sat = np.abs(L[..., 1] - 128) + np.abs(L[..., 2] - 128); hi = ((d > 30) & (sat < 26) & (rd > 0)).astype(np.uint8); lo = ((d > 17) & (sat < 30) & (rd > 0)).astype(np.uint8)
    z = f'{W}/out/zebra/{X}_{Y}.json'                                                   # 横断歩道は別に描く
    for q in json.load(open(z)) if os.path.exists(z) else []:
        e, m = np.array([math.cos(q['a']), math.sin(q['a'])]), np.array([-math.sin(q['a']), math.cos(q['a'])])
        for u, v0, v1, k in q['s']: P = [np.array(q['c']) + m * (u + i * (q['w'] / 2 + .25)) + e * v for i, v in ((-1, v0 - .3), (1, v0 - .3), (1, v1 + .3), (-1, v1 + .3))]; P = [[(a_[0] + E0 - X) * s, n - (a_[1] + N0 - Y) * s] for a_ in P]; cv2.fillConvexPoly(lo, np.int32(P), 0)
    N, K, S, _ = cv2.connectedComponentsWithStats(lo, connectivity=8); ok = np.unique(K[(hi > 0) & (lo > 0)]); B = []; T = lambda x, y: (x / s + X - E0, (n - y) / s + Y - N0)
    for i in ok:
        if not i or S[i, 4] < .10 * s * s: continue
        x0, y0, w, h = S[i, :4]; m = (K[y0:y0 + h, x0:x0 + w] == i); yy, xx = np.nonzero(m); P = np.c_[xx, yy] / s; o = P.mean(0); ev, V = np.linalg.eigh(np.cov((P - o).T) + np.eye(2) * 1e-6); t, v = (P - o) @ V[:, 1], (P - o) @ V[:, 0]; ln = t.max() - t.min()
        if ln < 1.1: continue
        bins = np.round((t - t.min()) / .25).astype(int); k = bins.max() + 1; ct = np.bincount(bins, minlength=k); mv = np.bincount(bins, v, k) / np.maximum(ct, 1); wd = ct / s / s / .25; full = ct > 0; mw = float(np.median(wd[full])); spread = float(np.sqrt(np.bincount(bins, (v - mv[bins]) ** 2, k).sum() / len(v)))
        if mw < .42 and spread < .13 and ln > 5 * mw and full.mean() > .8:            # 線
            idx = np.nonzero(full)[0]; f = np.polyfit(idx * .25, mv[idx], min(3, 1 + int(ln > 6) + int(ln > 15))); res = np.abs(np.polyval(f, idx * .25) - mv[idx]).mean()
            if res > .10: continue
            u = np.linspace(0, ln, max(2, int(ln / 2) + 1)); Q = o + np.outer(t.min() + u, V[:, 1]) + np.outer(np.polyval(f, u), V[:, 0]); r = [round(float(np.clip(mw * .72, .10, .20)), 2)]
            for q in Q: r += [round(c_, 2) for c_ in T((q[0] * s + x0), (q[1] * s + y0))]
            B.append(r)
    os.makedirs(OD, exist_ok=True); json.dump(dict(b=B), open(f'{OD}/{X}_{Y}.json', 'w')); return a, len(B)
if __name__ == '__main__':
    from multiprocessing import Pool
    with Pool(int(sys.argv[1])) as P:
        for r in P.imap_unordered(cell, [tuple(map(int, q.split(','))) for q in sys.argv[2:]]): print(r, flush=True)
