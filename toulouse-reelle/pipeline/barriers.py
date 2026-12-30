"""歩道の端の柵（× の筋かいの入った、高さ 1 m の歩行者用の柵。barrière croix de Saint-André）を写真から見つける。
縁石に沿った鉛直な面を写真から切り出し、「上の横棒・× の 2 本の筋かい・両端の足」が同時に見える所を、何枚もの写真で確かめる。
使い方: python3 barriers.py <並列> <X,Y> …   出力 $OUT/barr/X_Y.json : [[x0, y0, x1, y1, z0, z1, 高さ, 点数, いちばん良い写真の点数, 明暗, 写真の数]]（原点からの m）"""
import sys, os
for k in ('OMP_NUM_THREADS', 'OPENBLAS_NUM_THREADS', 'NUMBA_NUM_THREADS'): os.environ.setdefault(k, '1')
import json, time, math, numpy as np, cv2
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import *
import panolib as PL, posts as PT, votes
from numba import njit
cv2.setNumThreads(1); S = .02; ZT, ZB = 1.26, -.10; NH = int(round((ZT - ZB) / S)); BD = OUT + '/barr'; OF = (.22, .36, .50, .68); LS = (.95, 1.2, 1.45, 1.7, 1.95); HS = (.82, .90, .98, 1.06); TH = 1.38

def parts(L, h):
    """型の点 (s, z): 横棒 12、筋かい 13 + 13、足 6 + 6、線のない所 20"""
    t = lambda n: (np.arange(n) + .5) / n; zb, zt = .14, h - .05; top = [(L * v, h) for v in .06 + .88 * t(12)]; d1 = [(L * v, zb + (zt - zb) * v) for v in .08 + .84 * t(13)]; d2 = [(L * v, zt - (zt - zb) * v) for v in .08 + .84 * t(13)]; p1 = [(0., h * v) for v in .1 + .8 * t(6)]; p2 = [(L, h * v) for v in .1 + .8 * t(6)]; m = (zb + zt) / 2; q = zt - zb; off = []
    for a in (-.30, -.22, .22, .30): off += [(L * (.5 + a), m), (L * (.5 + a), m + q * .06), (L * (.5 + a), m - q * .06)]                                  # 左右の三角
    for a in (-.11, .11): off += [(L * (.5 + a), zt - q * .12), (L * (.5 + a), zt - q * .20), (L * (.5 + a), zb + q * .12), (L * (.5 + a), zb + q * .20)]                  # 上下の三角
    return np.array(top + d1 + d2 + p1 + p2 + off)
PTS = np.array([[parts(L, h) for h in HS] for L in LS]); PC = np.round(PTS[..., 0] / S).astype(np.int32); PR = np.round((ZT - PTS[..., 1]) / S - .5).astype(np.int32); NP = (0, 12, 25, 38, 44, 50, 70)

@njit(cache=True, fastmath=True)
def scan(m, md, PC, PR):
    """帯の上を滑らせて、型との一致を測る。戻り値 [長さの種類, 列]"""
    H, W = m.shape; nL, nh, nq = PC.shape; o = np.zeros((nL, W, 2), np.float32)
    for l in range(nL):
        w = PC[l, 0].max()
        for c in range(1, W - w - 1):
            b = 0.; bh = 0
            for h in range(nh):
                for dr in (-2, 0, 2):
                    a = np.zeros(6)
                    k = 0
                    for (i0, i1) in ((0, 12), (12, 25), (25, 38), (38, 44), (44, 50), (50, 70)):
                        s = 0.
                        for i in range(i0, i1): s += (md if k < 5 else m)[min(max(PR[l, h, i] + dr, 0), H - 1), c + PC[l, h, i]]
                        a[k] = s / (i1 - i0); k += 1
                        if k == 3 and min(a[0], a[1], a[2]) < .8: break
                    if k < 6: continue
                    v = min(a[0], a[1], a[2]) * .75 + (a[0] + a[1] + a[2]) / 12 + min(.25 * (a[3] + a[4]) / 2, .4) - 1.1 * a[5] - .55
                    if v > b: b = v; bh = h
            o[l, c, 0] = b; o[l, c, 1] = bh
    return o

def strip(img, C, R, P, Z):
    """線 P (n,2)（S ごと）と足元の高さ Z に立てた帯を写真から切り出す"""
    H, W = img.shape[:2]; h = ZT - (np.arange(NH) + .5) * S; X = np.stack([np.broadcast_to(P[:, 0], (NH, len(P))), np.broadcast_to(P[:, 1], (NH, len(P))), Z[None] + h[:, None]], -1) - C; D = X @ R; r = np.linalg.norm(D, axis=-1); u = np.arctan2(D[..., 0], D[..., 1]) / (2 * np.pi) + .5; v = .5 - np.arcsin(np.clip(D[..., 2] / r, -1, 1)) / np.pi
    return cv2.remap(img, (u * W - .5).astype(np.float32), (v * H - .5).astype(np.float32), cv2.INTER_LINEAR, borderMode=cv2.BORDER_WRAP)

def lines(p):
    """細い線の強さ（暗い線・明るい線）。まわりの荒さで割る"""
    g = PT.LG[p]; g = cv2.GaussianBlur(g, (0, 0), .7); k = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (7, 7)); R = []
    for m in (cv2.morphologyEx(g, cv2.MORPH_CLOSE, k) - g, g - cv2.morphologyEx(g, cv2.MORPH_OPEN, k)): n = cv2.blur(m, (81, 41), borderType=cv2.BORDER_REFLECT) * 1.2 + .035; m = np.minimum(m / n, 2.6).astype(np.float32); R.append((m, cv2.dilate(m, np.ones((3, 3), np.uint8))))
    return R

STD = (LS, PC, PR, OF, TH)
def cell(X, Y, dbg=None, tp=None, seeds=None):
    """tp: 型を変える時の (長さの種類, 列, 行, 縁石からの距離, はっきり合うとみなす点数)。seeds: この点の 40 m 以内の縁石だけを調べる"""
    LS, PC, PR, OF, TH = tp or STD
    import facades_run as FR, kerbs as KB
    B = FR.charts_of(X, Y)[0]; V = votes.Votes(X, Y, B, m=12, n=4)
    if not V.on: return []
    C = np.array(V.C); T = []; J = {}
    for q in KB.lines(X, Y):
        d = np.r_[0, np.cumsum(np.hypot(*np.diff(q[:, :2], axis=0).T))]
        if d[-1] < 1.6 or seeds is not None and min(math.hypot(*(a - b)) for a in q[::max(1, len(q) // 40), :2] for b in seeds) > 40: continue
        s = np.arange(0, d[-1], S); f = lambda a: np.interp(s, d, a); p = np.c_[f(q[:, 0]), f(q[:, 1])]; z = f(q[:, 3]); e = np.gradient(cv2.blur(p, (1, 25), borderType=cv2.BORDER_REPLICATE), axis=0); e /= np.maximum(np.hypot(*e.T), 1e-9)[:, None]; n = np.c_[-e[:, 1], e[:, 0]]; k = len(T); T.append(dict(p=p, z=z, n=n, A=np.zeros((len(OF), len(LS), len(s)), np.float32), W=np.zeros(len(s), np.float32), N=np.zeros((len(OF), len(LS), len(s)), np.uint8), H=np.zeros((len(OF), len(LS), len(s)), np.float32), D=np.zeros((len(OF), len(LS), len(s)), np.float32), M=np.zeros((len(OF), len(LS), len(s)), np.float32)))
        g = np.arange(0, len(s), 10); v = C[:, None, :2] - p[None, g]; r = np.hypot(v[..., 0], v[..., 1]); ok = (r > 1.7) & (r < 9.) & (np.abs((v * n[None, g]).sum(-1)) / np.maximum(r, .1) > .30) & (np.abs(p[None, g, 0] + E0 - X - 125) < 137) & (np.abs(p[None, g, 1] + N0 - Y - 125) < 137)
        for j in np.flatnonzero(ok.sum(1) > 7): J.setdefault(int(j), []).append((k, ok[j]))
    for j, K in J.items():
        I = PT.load(V, j)
        if I is None: continue
        for k, ok in K:
            t = T[k]; r = np.flatnonzero(ok); cut = np.split(r, np.flatnonzero(np.diff(r) > 1) + 1)
            for q in cut:
                a, b = max(0, q[0] * 10 - 10), min(len(t['p']), q[-1] * 10 + 10)
                if b - a < 60: continue
                w = np.clip(1.3 - np.hypot(*(t['p'][a:b] - C[j, :2]).T) / 11, .3, 1).astype(np.float32); t['W'][a:b] += w
                for i, o in enumerate(OF):
                    im = strip(I, C[j], V.R[j], t['p'][a:b] + t['n'][a:b] * o, t['z'][a:b]); best = None
                    for pol, (m, md) in zip((1, -1), lines(im)): e = scan(m, md, PC, PR); best = (e, np.full(e.shape[:2], pol, np.float32)) if best is None else (np.where((e[..., :1] > best[0][..., :1]), e, best[0]), np.where(e[..., 0] > best[0][..., 0], pol, best[1]))
                    e = cv2.dilate(best[0][..., 0], np.ones((1, 7), np.uint8)); t['A'][i, :, a:b] += e * w; t['M'][i, :, a:b] = np.maximum(t['M'][i, :, a:b], e); t['N'][i, :, a:b] += (e > .35).astype(np.uint8); t['H'][i, :, a:b] = np.maximum(t['H'][i, :, a:b], (best[0][..., 0] > .35) * np.float32(HS)[best[0][..., 1].astype(int)]); t['D'][i, :, a:b] += best[1] * e
                    if dbg is not None and e.max() > .5: l, c = np.unravel_index(e.argmax(), e.shape); dbg.setdefault('P', []).append((float(e[l, c]), k, i, l, a + c, j, im[:, max(0, c - 15):c + int(LS[l] / S) + 15]))
    out = []; R = []
    for k, t in enumerate(T):
        G = t['A'] / (t['W'] + .55); G = np.where(t['N'] >= 2, G, G * .62); G = cv2.GaussianBlur(G.reshape(-1, G.shape[-1]), (5, 1), 1).reshape(G.shape)
        while True:
            i, l, c = np.unravel_index(G.argmax(), G.shape); s = float(G[i, l, c])
            if s < .30: break
            w = int(LS[l] / S); c1 = min(c + w, len(t['p']) - 1); a, b = t['p'][c] + t['n'][c] * OF[i], t['p'][c1] + t['n'][c1] * OF[i]; out.append(dict(s=s, k=k, i=int(i), l=int(l), c=int(c), a=a, b=b, z0=float(t['z'][c]), z1=float(t['z'][c1]), n=int(t['N'][i, l, c]), m=float(t['M'][i, l, max(0, c - 4):c + 5].max()), h=float(t['H'][i, l, c]) or .95, pol=float(np.sign(t['D'][i, l, c]))))
            for q in range(len(LS)): u = int(LS[q] / S); G[:, q, max(0, c - u + 6):c + w - 6] = 0
    if dbg is not None: dbg.update(E=out, T=T)
    # はっきり写った物（1 枚でも型とよく合う）をまず採り、その続き（柵は並んで立つ）はゆるめに採る
    out.sort(key=lambda e: -(e['m'] + e['s'])); used = []; far = lambda e: not any(math.hypot(*((e['a'] + e['b']) / 2 - u)) < v for u, v, _ in used); inn = lambda e: X <= (e['a'][0] + e['b'][0]) / 2 + E0 < X + 250 and Y <= (e['a'][1] + e['b'][1]) / 2 + N0 < Y + 250
    for ps in range(4):
        for e in out:
            if e.get('ok') or not far(e): continue
            if tp: g = ps == 0 and e['m'] >= TH and e['s'] >= .55
            elif ps == 0: g = e['m'] >= TH and e['l'] < 3 or e['s'] >= .9
            else: g = (e['m'] > .85 or e['s'] > .5) and any(min(math.hypot(*(p - q)) for p in (e['a'], e['b']) for q in (u['a'], u['b'])) < .45 and u['k'] == e['k'] for _, _, u in used)
            if g: e['ok'] = 1; used.append(((e['a'] + e['b']) / 2, LS[e['l']] * (1.3 if tp else .75), e))
    return [[round(float(v), 2) for v in (*e['a'], *e['b'], e['z0'], e['z1'], e['h'], e['s'], e['m'], e['pol'], e['n'])] for _, _, e in used if inn(e)]

def load_all(X, Y):
    R = []
    for i in (-250, 0, 250):
        for k in (-250, 0, 250):
            p = f'{BD}/{X + i}_{Y + k}.json'
            if os.path.exists(p): R += [q for q in json.load(open(p)) if X - 3 < q[0] + E0 < X + 253 and Y - 3 < q[1] + N0 < Y + 253]
    return R

def safe(c):
    t = time.time(); f = f'{BD}/{c[0]}_{c[1]}.json'; os.makedirs(BD, exist_ok=True)
    if os.path.exists(f): return c, 0
    try: r = cell(*c); json.dump(r, open(f + '.tmp', 'w'), separators=(',', ':')); os.replace(f + '.tmp', f); return c, len(r), round(time.time() - t, 1), 's'
    except Exception as e: import traceback; traceback.print_exc(); return 'ERR', c, repr(e)[:200]

if __name__ == '__main__':
    from multiprocessing import Pool
    with Pool(int(sys.argv[1])) as p:
        for r in p.imap_unordered(safe, [tuple(map(int, a.split(','))) for a in sys.argv[2:]]): print(*r, flush=True)
    print('BARR DONE', flush=True)
