"""透ける柵を、写真でもう一度見分ける: 向こうが透けない物（門扉・目かくしの板・すぐ裏が生け垣の柵など）は写真を貼る塀に変え、本当に透ける物は棒の色を決める。
使い方: python3 rails.py <並列> <X,Y> …  → $OUT/rail/X_Y.pkl {fences.py の記録の番号: 置きかえる記録の一覧}。charts.load_cells が swap() で使う
見分け方: 離れた所から撮った 2 枚を柵の面に写すと、面の上の絵は重なるが、向こうの景色はずれる。棒の色は、すき間との差がいちばん大きい画素から取る"""
import sys, os, math, pickle, time
for k in ('OMP_NUM_THREADS', 'OPENBLAS_NUM_THREADS'): os.environ.setdefault(k, '1')
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import numpy as np, cv2
from common import *
RD = OUT + '/rail'; RES = .025; FINE = .0125; WY = np.float32([.114, .587, .299]); _D = {}
_a = np.arange(256) / 255.; LIN = np.where(_a <= .04045, _a / 12.92, ((_a + .055) / 1.055) ** 2.4).astype(np.float32)

class Look:
    """360° 写真を、柵の面に写す"""
    def __init__(s, V): s.V = V; s.C = np.array(V.C) if V.on else np.zeros((0, 3)); s.g = {}
    def load(s, j):
        if j not in s.g:
            import panolib as PL
            if len(s.g) > 30: s.g.pop(next(iter(s.g)))
            p = PL.get_pano(s.V.M['M'][s.V.M['idx'][s.V.id[j]]], 'sd'); s.g[j] = cv2.imread(p) if p else None
        return s.g[j]
    def cut(s, j, P, seg=False):
        I = s.V.seg(j) if seg else s.load(j)
        if I is None: return None
        r = (P - s.C[j]) @ s.V.R[j]; l = np.linalg.norm(r, axis=-1); H, W = I.shape[:2]
        return cv2.remap(I, ((np.arctan2(r[..., 0], r[..., 1]) / (2 * np.pi) + .5) * W - .5).astype(np.float32), ((.5 - np.arcsin(np.clip(r[..., 2] / l, -1, 1)) / np.pi) * H - .5).astype(np.float32), cv2.INTER_NEAREST if seg else cv2.INTER_LINEAR, borderMode=cv2.BORDER_WRAP)
    def near(s, A, B, k=7, rmax=11.):
        """この区間を正面から見る写真: [(番号, 面からの距離, 横のずれ)]。同じ所から撮った物は 1 枚にする"""
        if not len(s.C): return []
        e = (B - A)[:2]; L = np.hypot(*e); e = e / L; n = np.array([e[1], -e[0]]); m = (A + B)[:2] / 2; d = (s.C[:, :2] - m) @ n; t = (s.C[:, :2] - m) @ e; q = np.flatnonzero((np.abs(d) > 1.2) & (np.abs(d) < rmax) & (np.abs(t) < 1.5 * np.abs(d) + .6)); o = []
        for i in q[np.argsort(np.hypot(d[q], t[q]))]:
            if any(np.hypot(d[i] - a, t[i] - b) < .5 for _, a, b in o): continue
            o.append((int(i), float(d[i]), float(t[i])))
            if len(o) == k: break
        return o

def grid(A, B, z, H, res, up=0.):
    """A→B の面の点 (h, w, 3)。z: 両はしの足元、H: 高さ"""
    w = max(8, int(np.hypot(*(B - A)) / res)); h = max(6, int((H + up) / res)); u = (np.arange(w) + .5) / w; v = H + up - (np.arange(h) + .5) * res; X = np.empty((h, w, 3)); X[..., 0] = A[0] + (B[0] - A[0]) * u; X[..., 1] = A[1] + (B[1] - A[1]) * u; X[..., 2] = z[0] + (z[1] - z[0]) * u + v[:, None]; return X

def lum(g): return np.log(LIN[g] @ WY + .006)

def fit(a, b, ka, kb, w=9):
    """面の絵 2 枚（対数の明るさ、棒はぼかして消した物）が、場所ごとに同じか → 重なった割合。±20 cm の位置のずれは許す。ka, kb: 手前に車などがない列"""
    h, W = a.shape; my, mx = min(4, (h - 5) // 2), min(8, (W - 8) // 2)
    if my < 1 or mx < 1: return None
    T = b[my:h - my, mx:W - mx]
    if T.std() > .03: m = cv2.matchTemplate(a, T, cv2.TM_CCOEFF_NORMED); _, _, _, (x, y) = cv2.minMaxLoc(m)
    else: x, y = mx, my
    k = ka[x:x + T.shape[1]] & kb[mx:W - mx]
    if k.mean() < .35: return None
    a = a[y:y + T.shape[0], x:x + T.shape[1]]; f = lambda q: cv2.blur(q, (2 * w + 1, 2 * w + 1), borderType=cv2.BORDER_REFLECT); ma, mb = f(a), f(T); va, vb = np.maximum(f(a * a) - ma * ma, 0), np.maximum(f(T * T) - mb * mb, 0); c = f(a * T) - ma * mb; n = c / np.sqrt(va * vb + 1e-6); fl = (va < .09 ** 2) & (vb < .09 ** 2); o = np.median((ma - mb)[:, k])
    return float((np.where(fl, np.abs(ma - mb - o) < .28, (n > .62) & (np.abs(ma - mb - o) < .7)))[:, k].mean())

THRU = np.isin(np.arange(256), (0, 1, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18)); MOVE = np.isin(np.arange(256), (11, 12, 13, 14, 15, 16, 17, 18))      # 柵の面に見えたら「向こう」の物、動く物
def solid(LK, A, B, z, H):
    """(向こうが透けない割合 0〜1（離れた 2 枚の組がなければ None）, 向こうの道・車・空が見える割合（写真がなければ None）, 写真の数)"""
    X = grid(A, B, z, H, RES); G = []; O = []; E = LK.V.scene; q = np.array([[*(A + (B - A) * t), z[0] + (z[1] - z[0]) * t + H * .6] for t in (.2, .5, .8)]); foot = grid(A, B, (z[0] - .12, z[1] - .12), .2, RES)
    for j, d, t in LK.near(A, B):
        if E.blocked(np.repeat(LK.C[j][None], 3, 0), q, eps=.3).mean() > .4: continue
        g = LK.cut(j, X.astype(np.float32)); sg = LK.cut(j, X[::2, ::2].astype(np.float32), seg=True)
        if g is None or sg is None: continue
        F = LK.cut(j, foot.astype(np.float32), seg=True); k = ~(MOVE[F].mean(0) > .3); k = cv2.erode(k.astype(np.uint8)[None], np.ones((1, 9), np.uint8))[0] > 0; k2 = k[::2][:sg.shape[1]]
        if k2.mean() > .3: r = THRU[sg[1:-1] if len(sg) > 4 else sg][:, k2]; O.append((float(r.mean()), 1 / (1 + (t / d) ** 2)))
        G.append((cv2.GaussianBlur(lum(g), (0, 0), 3.2), d, t, k))
    b = []
    for i in range(len(G)):
        for k in range(i):
            a, c = G[i], G[k]
            if a[1] * c[1] < 0 or abs(a[2] * 1.5 / (abs(a[1]) + 1.5) - c[2] * 1.5 / (abs(c[1]) + 1.5)) < .35: continue         # 向こうの景色が 35 cm 以上ずれて見える組だけ
            v = fit(a[0], c[0], a[3], c[3])
            if v is not None: b.append(v)
    b.sort(reverse=True); return None if not b else float(np.mean(b[:2])) if len(b) > 2 else b[0], float(np.average([a for a, _ in O], weights=[w for _, w in O])) if O else None, len(G)

def bars(LK, A, B, z, H, cnt=None):
    """たての棒の色: [(はっきりさ, 向き(+1 棒が明るい), 棒の色 rgb（線形、地面の明るさ = .22 でそろえた）, すき間の色)]"""
    X = grid(A, B, z, H, FINE); o = []; b = int(.15 / FINE); e = (B - A) / np.hypot(*(B - A)); n = np.array([e[1], -e[0]])
    for j, d, t in LK.near(A, B, 4, 8.):
        if abs(t) > abs(d) + .5: continue
        g = LK.cut(j, X.astype(np.float32))
        if g is None: continue
        s_ = np.sign(d); lo = [grid(A + n * s_ * k, B + n * s_ * k, z, .05, .05) for k in (.5, .8, 1.1)]; fl = np.concatenate([LK.cut(j, q.astype(np.float32)).reshape(-1, 3) for q in lo]); ref = float(np.median(LIN[fl] @ WY)); G = LIN[g]
        if cnt is not None: cnt.append(G.shape[0] // b)
        for k in range(G.shape[0] // b):
            x = G[k * b:(k + 1) * b].mean(0); y = np.log(x @ WY + .004); v = y - cv2.blur(y[None], (17, 1), borderType=cv2.BORDER_REFLECT)[0]; s = float(v.std())
            if s < .04 or len(v) < 40: continue
            c = np.clip(v / s, -3, 3); p = float((c * c).mean()); ac = np.array([(c[i:] * c[:-i]).mean() for i in range(1, 19)]) / p; i = 5 + int(ac[5:17].argmax()); per = float(ac[i] - max(0, ac[(i + 1) // 2 - 1]))
            if per < .25: continue
            sk = float((c ** 3).mean()); od = np.argsort(v); m = max(3, len(v) // 9); D_, L_ = x[od[:m]].mean(0), x[od[-m:]].mean(0); o.append((per, sk, D_[::-1] / max(ref, .01) * .22, L_[::-1] / max(ref, .01) * .22))
    return o

def comb(b, n):
    """たての棒がそろって並ぶ強さ 0〜1（bars の結果 b と、調べた帯の数 n から）。棒とすき間の明るさの差が小さい物（たて溝の板戸など）は数えない"""
    return min(1., len(b) / max(n, 1) / .3) * min(1., float(np.mean([math.log((q[3].mean() + .004) / (q[2].mean() + .004)) for q in b])) / .8) if b else 0.

PAL = {'black': (.018, .019, .021), 'dark': (.045, .047, .05), 'grey': (.14, .145, .15), 'light': (.34, .34, .34), 'white': (.68, .67, .64), 'green': (.022, .060, .036), 'lgreen': (.10, .24, .13), 'vgreen': (.045, .27, .10), 'brown': (.075, .044, .028), 'rust': (.15, .062, .036), 'blue': (.05, .12, .27), 'beige': (.42, .34, .24)}
GROUP = {'light': 'white', 'dark': 'black', 'lgreen': 'vgreen', 'rust': 'brown'}
def tint(q):
    """棒 1 か所の測り → (塗料の色の名前, 確かさ)。細い棒は背景と混ざっているので、すき間との差をのばして戻す"""
    per, sk, D_, L_ = q; up = sk > 0; c, g = (L_, D_) if up else (D_, L_); c = np.maximum(g + (c - g) * (1.5 if up else 1.25), .004); y = float(c @ WY[::-1]); r = c / max(c.mean(), 1e-6); w = per * min(1., abs(sk) / .5); green = r[1] > r[0] * 1.3 and r[1] > r[2] * .85
    if not up and y < .3:                                                                          # 暗い棒に、うしろの明るい壁の色がにじんでいるだけなら、黒い棒
        for t in (.1, .2, .3, .4):
            b = (D_ - t * L_) / (1 - t)
            if b.min() > 0 and b.max() - b.min() < .3 * b.mean() + .008: y = float(b @ WY[::-1]); return ('black' if y < .032 else 'dark' if y < .085 else 'grey'), w
    if y > .22: return ('vgreen' if green else ('white' if y > .42 else 'light') if r.max() - r.min() < .55 else 'blue' if r[2] > r[0] * 1.25 else 'beige' if r[0] > r[2] * 1.3 else 'light'), w
    if green and r[1] > r[2] * 1.05: return ('vgreen' if y > .11 and r[1] > 1.7 * r[0] else 'lgreen' if y > .11 else 'green'), w
    if r[2] > r[0] * 1.45 and r[2] > r[1] * 1.12 and y > .03: return 'blue', w
    if r[0] > r[2] * 2.6 and r[0] > r[1] * 1.6: return ('rust' if y > .055 else 'brown'), w
    return ('black' if y < .032 else 'dark' if y < .085 else 'grey'), w

def paint(o):
    """棒の測りの集まり → 塗料の色の名前（重みつきの多数決）。はっきりしなければ None"""
    v = {}
    for q in o: a, w = tint(q); v[a] = v.get(a, 0.) + w
    if sum(v.values()) < .45: return None
    g = {}
    for a, w in v.items(): g[GROUP.get(a, a)] = g.get(GROUP.get(a, a), 0.) + w
    b = max(g, key=g.get); return max((a for a in v if GROUP.get(a, a) == b), key=v.get)

def hues(PB, pc):
    """区間ごとの棒の色。となりの家との境で色が変わることがあるので、前後の区間と合わせて決め、1 区間だけの切り替わりは、まわりに合わせる"""
    n = len(PB); h = [paint(PB[i] * 2 + (PB[i - 1] if i else []) + (PB[i + 1] if i + 1 < n else [])) for i in range(n)]
    for i in range(n):
        if h[i] is None: j = [k for d in range(1, n) for k in (i - d, i + d) if 0 <= k < n and h[k] is not None and len(PB[k])][:1]; h[i] = h[j[0]] if j else pc
    for i in range(1, n - 1):
        if h[i] != h[i - 1] and h[i] != h[i + 1]: h[i] = h[i - 1]
    if n > 1 and h[0] != h[1] and (n < 3 or h[1] == h[2]): h[0] = h[1]
    if n > 2 and h[-1] != h[-2] and h[-2] == h[-3]: h[-1] = h[-2]
    return h

def walls(X, Y):
    """fences.py の記録の番号 → もとの塀の、その区間だけの辞書"""
    import fences as FE
    D = pickle.load(open(f'{FE.FD}/{X}_{Y}.pkl', 'rb')); k = 0; o = {}
    for w in D['L']:
        P = w['P']; n = len(P) - 1; l = np.hypot(*np.diff(P, axis=0).T); k0 = 0
        while k0 < n:
            k1 = k0 + 1
            while k1 < n and l[k0:k1 + 1].sum() <= 42: k1 += 1
            s = dict(w, P=P[k0:k1 + 1], z=w['z'][k0:k1], H=np.asarray(w['H'])[k0:k1])
            if len(FE.record(s)) == 1 and k < len(D['rec']) and abs(D['rec'][k]['zmin'] - FE.record(s)[0]['zmin']) < .6: o[k] = s; k += 1
            k0 = k1
    return o, len(D['rec']), k

def cell(X, Y, dbg=False):
    import fences as FE, fenveto as FV, votes, charts as CH
    W, n, m = walls(X, Y); T = [k for k, w in W.items() if w['kind'] == 2 and not FV.hit(dict(key=(X, Y, 'f', k), id=-4, attr=dict(src='fen')))]
    if n != m: print('numbering', X, Y, n, m)
    L = CH.load_cells(X, Y, fen=False); Q = [r for r in L if r.get('own') and isinstance(r.get('key'), tuple) and len(r['key']) == 4 and r['key'][2] == 'c' and r['attr'].get('src') == 'fen' and r['attr'].get('kind') == 2]
    if not T and not Q: return {}, {}
    B = [dict(T=np.concatenate([CH.tri([np.asarray(k, float) for k in q]) for g in r['meshes'] for q in g] or [np.zeros((0, 3, 3))])) for r in L if r['meshes']]; V = votes.Votes(X, Y, B); LK = Look(V); R = {}; I = {}
    for k in T:
        w = W[k]; P = w['P']; zb = w.get('zb') or 0.; q = []; col = []; PB = []
        for i in range(len(P) - 1):
            z = [float(w['z'][i][0]) + zb, float(w['z'][i][1]) + zb]; H = float(w['H'][i]); l = np.hypot(*(P[i + 1] - P[i])); s, o, c = solid(LK, P[i], P[i + 1], z, H) if l > .7 and H > .3 else (None, None, 0); cn = []; bb = bars(LK, P[i], P[i + 1], z, H, cn) if l > .7 and H > .3 else []; k_ = comb(bb, sum(cn))
            v = None if o is None and s is None and not k_ else (.75 - .5 * k_ if s is None else .15 + .85 * s - .3 * k_) - 1.7 * max(0, (o or 0) - .04); q.append((v, s, o, c, l)); col += bb; PB.append(bb)      # 見くらべる 2 枚がない所は、棒の並びで決める
        v = np.array([a[0] is not None for a in q]); s = np.array([.5 if a[0] is None else a[0] for a in q]); L = np.array([a[4] for a in q]); e = np.where(v, s, np.nan)
        if v.any() and not v.all(): e = np.interp(np.cumsum(L) - L / 2, (np.cumsum(L) - L / 2)[v], s[v])
        if len(e) > 2: e = np.convolve(np.r_[e[0], e, e[-1]], (.2, .6, .2), 'valid')
        on = np.nan_to_num(e, nan=0.) > .46                                                    # 透けない区間。1 区間だけの切り替わりは、まわりに合わせる
        for i in range(1, len(on) - 1):
            if on[i] != on[i - 1] and on[i - 1] == on[i + 1] and L[i] < 1.4: on[i] = on[i - 1]
        pc = paint(col); ph = hues(PB, pc); I[k] = (np.round(e, 2).tolist(), [(None if a[1] is None else round(a[1], 2), None if a[2] is None else round(a[2], 2), a[3]) for a in q], ph, len(col)); o = []
        for g in np.split(np.arange(len(on)), [i for i in range(1, len(on)) if on[i] != on[i - 1] or ph[i] != ph[i - 1]]):
            d = dict(w, P=P[g[0]:g[-1] + 2], z=w['z'][g], H=w['H'][g], kind=1 if on[g[0]] else 2)
            for r in FE.record(d):
                if ph[g[0]]: r['attr']['col'] = PAL[ph[g[0]]]
                if on[g[0]]: r['attr']['was'] = 2                                               # 写真が貼れなければ、棒で描く
                o.append(r)
        R[k] = o
    for r in Q:                                                                                    # 川べり・地下道の口の、胸壁の代わりの柵（civrail.py）は、色だけ決める
        F = r['meshes'][0]; col = []
        for f in F[:-2:3]:
            a, b, c, d = f[0]; l = math.hypot(b[0] - a[0], b[1] - a[1]); n = max(1, int(round(l / 2.4)))
            for i in range(n if l > .7 else 0): u, v = i / n, (i + 1) / n; col += bars(LK, (a + (b - a) * u)[:2], (a + (b - a) * v)[:2], [float(a[2] + (b[2] - a[2]) * t) for t in (u, v)], float(d[2] - a[2]))
        pc = paint(col); I['c', r['key'][3]] = ([None], [(None, None, 0)], pc, len(col))
        if pc: R['c', r['key'][3]] = PAL[pc]
    return (R, I, LK, W) if dbg else (R, I)

def swap(r):
    """塀の記録 → 見分けた後の記録の一覧"""
    k = r.get('key')
    if not isinstance(k, tuple) or len(k) != 4 or k[2] not in 'fc' or k[2] == 'c' and r.get('attr', {}).get('kind') != 2: return [r]
    if k[:2] not in _D: f = f'{RD}/{k[0]}_{k[1]}.pkl'; _D[k[:2]] = pickle.load(open(f, 'rb')) if os.path.exists(f) else {}
    q = _D[k[:2]].get(k[3] if k[2] == 'f' else ('c', k[3]))
    if k[2] == 'c': return [dict(r, attr=dict(r['attr'], col=q))] if q else [r]
    return [r] if not q else [dict(s, key=(*k[:3], k[3] + 1000 * i), own=r.get('own', True)) for i, s in enumerate(q)]

def run(a):
    X, Y = a; f = f'{RD}/{X}_{Y}.pkl'
    if os.path.exists(f): return a, 'skip'
    t = time.time(); R, I = cell(X, Y); pickle.dump(R, open(f + '.tmp', 'wb')); os.replace(f + '.tmp', f); n = [r['attr']['kind'] for q in R.values() if isinstance(q, list) for r in q]; import collections
    return a, len(I), 'rails ->', n.count(1), 'solid', n.count(2), 'open', dict(collections.Counter(c for i in I.values() for c in (i[2] if isinstance(i[2], list) else [i[2]]))), round(time.time() - t, 1), 's'

if __name__ == '__main__':
    from multiprocessing import Pool
    os.makedirs(RD, exist_ok=True); L = [tuple(map(int, a.split(','))) for a in sys.argv[2:]]
    with Pool(int(sys.argv[1])) as p:
        for r in p.imap_unordered(run, L): print(*r, flush=True)
