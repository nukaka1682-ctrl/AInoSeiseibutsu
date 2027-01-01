"""店や看板のある壁の、下の階の文字を読む（lettres.py）。時間がかかるので、測定票（releve.py）とは別に 1 度だけ行い、文字と位置だけを残す。
使い方: python3 textes.py <並列> X,Y …   → d3/ocr/X_Y.json {前の番号: [[文字, 確かさ, s0, z0, s1, z1, 地の色 RGB, 文字の色 RGB], …]}"""
import sys, os, json, pickle, numpy as np, cv2
import lettres as LE
W = os.environ['WORK']; OUT = W + '/d3/ocr'
cv2.setNumThreads(1)

def bas(v, zg, hh=6.6, D=64.):
    """下の階の図を 1 枚に（看板が帯の境で切れないように）"""
    w = int(v['len'] * D); z1 = min(zg + hh, max(b['zt'] for b in v['b'])); z0 = max(zg - .2, min(b['zb'] for b in v['b'])); o = np.zeros((max(8, int((z1 - z0) * D)), w, 3), np.uint8)
    for b in sorted(v['b'], key=lambda b: b['D']):
        y0, y1 = int(round((z1 - b['zt']) * D)), int(round((z1 - b['zb']) * D))
        if y1 <= 0 or y0 >= len(o) or y1 - y0 < 2: continue
        a = cv2.resize(cv2.imdecode(np.frombuffer(b['im'], np.uint8), 1), (w, y1 - y0), interpolation=cv2.INTER_AREA if b['D'] > D else cv2.INTER_CUBIC); q0, q1 = max(y0, 0), min(y1, len(o)); o[q0:q1] = a[q0 - y0:q1 - y0]
    return o, z1, D

def utile(o, zg):
    """文字を読む必要のある壁か"""
    return any(d[5] > .16 and d[0] in 'sng' and d[2] < zg + 6.5 or d[5] > .3 and d[0] in 'da' and d[2] < zg + 1.3 for d in o['o'])

def lis(v):
    zg = float(np.median(v['zg'])); g, z_, sc = bas(v, zg); m = g.max(2) > 8; gm = float(np.median(g[m])) if m.any() else 90.
    if gm < 55: g = np.clip(g.astype(np.float32) * (85 / max(gm, 14)), 0, 255).astype(np.uint8)                       # 暗い写真は明るくしてから読む
    return [[t, round(float(s), 2), round(x0 / sc, 2), round(z_ - y1 / sc, 2), round(x1 / sc, 2), round(z_ - y0 / sc, 2), [int(a) for a in bg], [int(a) for a in fg]] for t, s, x0, y0, x1, y1, bg, fg in LE.lis(g)]

def run(c):
    q = f'{OUT}/{c[0]}_{c[1]}.json'; p = f'{W}/d3/ouv/{c[0]}_{c[1]}.json'; p2 = p.replace('/ouv/', '/ouv2/')
    if not os.path.exists(p): return c, 'sans'
    R = json.load(open(q)) if os.path.exists(q) else {}; J = json.load(open(p2 if os.path.exists(p2) else p)); F = pickle.load(open(f'{W}/out/fac/{c[0]}_{c[1]}.pkl', 'rb')); n = 0
    for k, o in J.items():
        v = F.get(int(k))
        if k in R or not v or o['q'] < .25 or not utile(o, float(np.median(v['zg']))): continue
        R[k] = lis(v); n += 1
    os.makedirs(OUT, exist_ok=True); json.dump(R, open(q + '.tmp', 'w'), ensure_ascii=False); os.replace(q + '.tmp', q); return c, n, sum(len(a) for a in R.values())

if __name__ == '__main__':
    from multiprocessing import Pool
    with Pool(int(sys.argv[1]), maxtasksperchild=12) as p:
        for r in p.imap_unordered(run, [tuple(map(int, a.split(','))) for a in sys.argv[2:]]): print(r, flush=True)
