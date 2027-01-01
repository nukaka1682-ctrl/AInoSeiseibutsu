"""2 回目の読み取り: 1 回目（ouvertures.py）で窓の数が足りない壁だけを 1.5 倍に拡大して、窓・扉・バルコニーをもう一度さがし、結果を合わせる。
使い方: python3 ouvertures2.py <並列> X,Y …   → d3/ouv2/X_Y.json（書き方は ouvertures.py と同じ）"""
import sys, os, json, pickle, math, numpy as np, cv2
import ouvertures as O
W = os.environ['WORK']; OUT = W + '/d3/ouv2'; P = O.P; Z = 1.5
cv2.setNumThreads(1)

def fusion(A, B):
    """同じ物は、確かなほうを残す"""
    R = []
    for d in sorted(A + B, key=lambda d: -d[5]):
        a = (d[3] - d[1]) * (d[4] - d[2])
        for e in R:
            if e[0] != d[0]: continue
            i = max(0, min(d[3], e[3]) - max(d[1], e[1])) * max(0, min(d[4], e[4]) - max(d[2], e[2])); b = (e[3] - e[1]) * (e[4] - e[2])
            if i / max(a + b - i, 1e-6) > .5 or i > .8 * min(a, b): break
        else: R.append(d)
    return R

def sur(o):
    """1 回目の枠のうち、モデルが本当に見つけた物だけ（並びから足した窓は、あとで releve.py が確かめながら足し直す）"""
    D = o['o']; n = next((i for i, d in enumerate(D) if d[0] != 'w'), None)
    if n is not None: return [d[:6] for i, d in enumerate(D) if i < n or d[0] != 'w']
    R = []
    for d in D:
        if R and d[5] > R[-1][5] + 1e-6: break
        R.append(d[:6])
    return R

def assez(D, h, L, q, m, d):
    """もう一度さがさなくてよいか: 階の数と幅から考えた窓の数の半分が見つかっている / 写りが悪い / 中心から遠い"""
    n = sum(d[5] > .09 and (d[0] == 'w' or d[0] in 'da' and d[2] > 1.6) for d in D); e = max(1, int((h - .6) / 3.2)) * max(1, round(L / 3.3)) * (1 - .8 * m)
    return n >= (.55 if d < 900 else .4) * e or q < (.33 if d < 1500 else .42) or h * L < 22 or d > 2300

def run(cel):
    q = f'{OUT}/{cel[0]}_{cel[1]}.json'; p = f'{W}/d3/ouv/{cel[0]}_{cel[1]}.json'
    if os.path.exists(q): return cel, 'deja'
    if not os.path.exists(p): return cel, 'sans'
    S = O.moteur(); J = json.load(open(p)); F = pickle.load(open(f'{W}/out/fac/{cel[0]}_{cel[1]}.pkl', 'rb')); n = g = 0
    for k, o in J.items():
        v = F.get(int(k))
        if not v or v['len'] < 2.6 or o['q'] < .28 or o['m'] > .75: continue
        zt = max(b['zt'] for b in v['b']); zg = float(np.median(v['zg'])); h = zt - zg
        if h < 2.6 or h * v['len'] < 9: continue
        D1 = sur(o); o['o'] = D1
        if assez([[d[0], d[1], d[2] - zg, d[3], d[4] - zg, d[5]] for d in D1], h, v['len'], o['q'], o['m'], math.hypot(cel[0] + 125 - 574285, cel[1] + 125 - 6279420)): continue
        im, zt = O.image(v); im = im[:int((h + .35) * P)]; g = float(np.median(im[im.max(2) > 8])) if (im.max(2) > 8).any() else 90.
        if g < 62: im = np.clip(im.astype(np.float32) * (88 / max(g, 14)), 0, 255).astype(np.uint8)                 # 暗い写真は明るくしてから
        D = O.detect(S, cv2.resize(im, None, fx=Z, fy=Z, interpolation=cv2.INTER_CUBIC)); L = []
        for d in D:
            x0, y0, x1, y1 = (float(a) / Z for a in d[1:5]); L.append([d[0], round(x0 / P, 2), round(zt - y1 / P, 2), round(x1 / P, 2), round(zt - y0 / P, 2), round(float(d[5]), 2)])
        a = len(o['o']); o['o'] = fusion(D1, L); n += 1; g += len(o['o']) - a
    os.makedirs(OUT, exist_ok=True); json.dump(J, open(q + '.tmp', 'w')); os.replace(q + '.tmp', q); return cel, n, g

if __name__ == '__main__':
    from multiprocessing import Pool
    with Pool(int(sys.argv[1]), maxtasksperchild=12) as p:
        for r in p.imap_unordered(run, [tuple(map(int, a.split(','))) for a in sys.argv[2:]]): print(r, flush=True)
