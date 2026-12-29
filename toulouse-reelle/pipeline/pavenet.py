"""舗装の種類を 360° 写真から見分ける。道の向きにそろえて真上から見た 2.4 m 四方の絵を切り出し、画像の特徴 + 目地のくり返しの強さから決める。
使い方: python3 pavenet.py cell <並列> <X,Y> …  → $OUT/pave/X_Y.json [[x, y (原点から m), 地面の区分 1 車道 2 歩道, [種類ごとの確からしさ ×100], 写真の数]]。mater.py が使う
種類: 0 アスファルト 1 でこぼこの敷石 2 大きな板石 3 平らな長方形の敷石 4 コンクリート 5 砂・砂利 6 草 7 丸石"""
import sys, os, json, math, time
for k in ('OMP_NUM_THREADS', 'OPENBLAS_NUM_THREADS'): os.environ.setdefault(k, '1')
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import numpy as np, cv2
from common import *
import panolib as PL, facades as F
cv2.setNumThreads(1); S = 240; RES = .01; PD = OUT + '/pave'; NET = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'pavenet.npz'); _I = {}

def pano(pid, m):
    if pid not in _I:
        if len(_I) > 40: _I.pop(next(iter(_I)))
        f = PL.ppath(m, 'hd'); f = f if os.path.exists(f) else PL.get_pano(m, 'sd'); a = cv2.imread(f) if f else None; sg = cv2.imread(f'{PL.SEG}/{pid[:2]}/{pid}.png', cv2.IMREAD_UNCHANGED)
        if a is None or sg is None: _I[pid] = None
        else: full = np.full((PL.SEG_W // 2, PL.SEG_W), 13, np.uint8); full[PL.SEG_Y0:PL.SEG_Y0 + PL.SEG_H] = sg; _I[pid] = (cv2.resize(a, (4096, 2048), interpolation=cv2.INTER_AREA) if a.shape[1] > 4096 else a, full, PL.self_mask(None, m=m) if False else None)
    return _I[pid]

def patch(P, M, i, x, y, zf, ang):
    """写真 i から、(x, y) を中心に向き ang にそろえた真上からの絵。車体や人・車が写り込むなら None"""
    pid = P['ids'][i]; m = M['M'][M['idx'][pid]]; q = pano(pid, m)
    if q is None: return None
    img, seg, _ = q; C = P['C'][i].copy(); X_ = P['kind'][i] == 'X'; C[2] = zf(C[:1], C[1:2])[0] + (2.285 if X_ else 1.9); g = (np.arange(S) + .5 - S / 2) * RES; u, v = np.meshgrid(g, -g); c, s = math.cos(ang), math.sin(ang); px, py = x + u * c - v * s, y + u * s + v * c; k = 24; gx, gy = px[k // 2::k, k // 2::k], py[k // 2::k, k // 2::k]; z = cv2.resize(zf(gx.ravel(), gy.ravel()).reshape(gx.shape).astype(np.float32), (S, S), interpolation=cv2.INTER_LINEAR)
    d = np.stack([px - C[0], py - C[1], z - C[2]], -1) @ P['R'][i]; l = np.linalg.norm(d, axis=-1); a = (np.arctan2(d[..., 0], d[..., 1]) / (2 * math.pi) + .5).astype(np.float32); b = (.5 - np.arcsin(d[..., 2] / l) / math.pi).astype(np.float32); f = lambda I, n: cv2.remap(I, a * I.shape[1] - .5, b * I.shape[0] - .5, n, borderMode=cv2.BORDER_WRAP); lb = f(seg, cv2.INTER_NEAREST); sm = PL.self_mask(P['kind'][i], m=m); own = f(sm.astype(np.uint8) if sm.dtype != np.uint8 else sm, cv2.INTER_NEAREST); ok = (own == 0) & np.isin(lb, (0, 1, 2, 3, 9, 4))
    return None if ok.mean() < .86 else (f(img, cv2.INTER_LINEAR), float(ok.mean()))

def near(P, x, y, kmax=4, lo=3.6, hi=7.2):
    """使える写真: 近い順。同じ所から撮った物ばかりにならないように、間をあける"""
    d = np.hypot(P['C'][:, 0] - x, P['C'][:, 1] - y); q = np.flatnonzero(P['use'] & (d > lo) & (d < hi)); r = []
    for i in q[np.argsort(np.abs(d[q] - 4.4))]:
        if all(np.hypot(*(P['C'][i, :2] - P['C'][j, :2])) > .8 for j in r): r.append(int(i))
        if len(r) >= kmax * 2: break
    return r, d

def geo(a):
    """目地のくり返し・粗さ・色の手がかり"""
    L = cv2.cvtColor(a, cv2.COLOR_BGR2LAB).astype(np.float32); l = L[..., 0]; h = l - cv2.GaussianBlur(l, (0, 0), 12); o = [float(np.std(cv2.GaussianBlur(l, (0, 0), s1) - cv2.GaussianBlur(l, (0, 0), s2))) for s1, s2 in ((.7, 2), (2, 5), (5, 12), (12, 30))]; n = max(h.std(), 1.); h = np.clip(h / n, -3, 3); F_ = np.abs(np.fft.rfft2(h * np.outer(np.hanning(S), np.hanning(S)))) ** 2; ac = np.fft.irfft2(F_, (S, S)); ac /= ac[0, 0]
    for q in (ac[0, :], ac[:, 0]):                                                               # 道と直角・平行のくり返し（8〜70 cm）
        for lo, hi in ((7, 13), (13, 21), (21, 34), (34, 70)): b = q[lo:hi]; o.append(float(b.max() - min(q[3:lo].min() if lo > 3 else 0, b[:1].min())))
    w = np.minimum(np.fft.fftfreq(S) * S, 1e9); r = np.hypot(np.abs(w)[:, None], np.arange(S // 2 + 1)[None]); T = F_[r > 2].sum(); o += [float(F_[(r >= a_) & (r < b_)].sum() / T) for a_, b_ in ((3, 7), (7, 13), (13, 22), (22, 45), (45, 110))]; m = L.reshape(-1, 3).mean(0); return np.float32([*o, m[0] / 50, m[1] - 128, m[2] - 128, float(L[..., 1].std()), float(L[..., 2].std())])

def ground_z(X, Y, m=20):
    g = F.fill_nan(ras_window('gnd', X - m, Y - m, X + 250 + m, Y + 250 + m)).astype(np.float32) - H0; from_ = (X - m - E0, Y + 250 + m - N0)
    return lambda x, y: cv2.remap(g, ((np.asarray(x) - from_[0]) / .5 - .5).astype(np.float32).reshape(-1, 1), ((from_[1] - np.asarray(y)) / .5 - .5).astype(np.float32).reshape(-1, 1), cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE).ravel()

# ---------------------------------------------------------------- 見分け
LET = 'aspdgx'; KIND = (0, 1, 3, 2, 5, -1); _S = {}                                          # a アスファルト s でこぼこの敷石 p 平らな長方形 d 大きな板石 g 砂・草・土 x 使えない絵
def even(a):
    """明るさをそろえる（日なた・日かげの違いを消す）"""
    f = a.astype(np.float32) + 4; m = np.exp(np.log(f).reshape(-1, 3).mean(0)); return np.clip(f * (112 / m.mean()) - 4, 0, 255).astype(np.uint8)

def deep(A):
    """240 px の絵 → 画像の特徴（1.28 m の切り抜き 4 枚の平均 + 全体）"""
    import thingnet as TN
    if 'b' not in _S:
        import fastnet; _S['b'] = fastnet.net(TN.BACK)
    n = 128; R = []
    for a in A:
        a = even(a); T = [a[i:i + n, j:j + n] for i in (0, S - n) for j in (0, S - n)] + [cv2.resize(a, (n, n), interpolation=cv2.INTER_AREA)]; x = np.stack(T)[..., ::-1].astype(np.float32).transpose(0, 3, 1, 2) / 255; f = _S['b'].run(None, {'x': np.ascontiguousarray(x)})[0]; u, v = f[:4].mean(0), f[4]; R.append(np.r_[u / max(np.linalg.norm(u), 1e-6), v / max(np.linalg.norm(v), 1e-6)])
    return np.float32(R)

def probs(f, g):
    if 'w' not in _S: _S['w'] = dict(np.load(NET))
    q = _S['w']; z = np.concatenate([(f - q['m']) * q['s'], (g - q['gm']) / q['gs'] * q['gk']], 1) @ q['W'] + q['b']; z -= z.max(1, keepdims=True); p = np.exp(z); return p / p.sum(1, keepdims=True)

def train(sets):
    """sets: [(絵の一覧の pickle, 札の並び)]"""
    import pickle
    from scipy.optimize import minimize
    A, Y, O = [], [], []; no = 0
    for f, l in sets:
        for o, c in zip(pickle.load(open(f, 'rb')), l):
            if c not in LET: continue
            a = cv2.imdecode(np.frombuffer(o[5], np.uint8), 1); no += 1
            for q in (a, a[:, ::-1], a[::-1]): A.append(np.ascontiguousarray(q)); Y.append(LET.index(c)); O.append(no)
    Y, O = np.array(Y), np.array(O); D = deep(A); G = np.stack([geo(a) for a in A]); K = len(LET); print(no, 'pictures', {c: int((Y[::3] == i).sum()) for i, c in enumerate(LET)})
    def fit(tr, lam, gk):
        m = D[tr].mean(0); s = 1 / (D[tr].std(0) + .3 * D[tr].std()) / math.sqrt(D.shape[1]) * 3; gm, gs = G[tr].mean(0), G[tr].std(0) + 1e-3; F_ = lambda i: np.concatenate([(D[i] - m) * s, (G[i] - gm) / gs * gk], 1); X = F_(tr); y = Y[tr]; n = np.bincount(y, minlength=K); w = (len(tr) / np.maximum(n, 6))[y] ** .5; w /= w.sum(); T = np.eye(K)[y] * .94 + .06 / K
        def loss(v):
            W = v[:-K].reshape(-1, K); z = X @ W + v[-K:]; z -= z.max(1, keepdims=True); p = np.exp(z); p /= p.sum(1, keepdims=True); d = (p - T) * w[:, None]; return -(w[:, None] * T * np.log(p + 1e-9)).sum() + lam * (W ** 2).sum(), np.r_[(X.T @ d + 2 * lam * W).ravel(), d.sum(0)]
        r = minimize(loss, np.zeros((X.shape[1] + 1) * K), jac=True, method='L-BFGS-B', options=dict(maxiter=250)); W = r.x[:-K].reshape(-1, K); b = r.x[-K:]; return dict(m=m, s=s, gm=gm, gs=gs, gk=gk, W=W, b=b), lambda i: F_(i) @ W + b
    ob = np.unique(O); np.random.default_rng(1).shuffle(ob); best = None; bad = []
    for lam in (3e-4, 1e-3, 3e-3):
        for gk in (.1, .3):
            M = np.zeros((K, K), int); B = []
            for k in range(5):
                te = np.isin(O, ob[k::5]); f = fit(np.nonzero(~te)[0], lam, gk)[1]
                for o in ob[k::5]:
                    i = np.nonzero(O == o)[0]; p = int(f(i).sum(0).argmax()); M[Y[i[0]], p] += 1
                    if p != Y[i[0]]: B.append((int(o), LET[Y[i[0]]], LET[p]))
            a = np.trace(M) / M.sum(); print('lam', lam, 'gk', gk, 'accuracy', round(a, 3), flush=True)
            if best is None or a > best[0]: best = (a, lam, gk, M.tolist()); bad = B
    print('    ' + '  '.join(f'{c:>3}' for c in LET)); [print(c, ' ', '  '.join(f'{v:3d}' if v else '  .' for v in r)) for c, r in zip(LET, best[3])]; q = fit(np.arange(len(D)), best[1], best[2])[0]; np.savez_compressed(NET, **{k: np.float16(v) if k in ('W', 'm', 's') else np.float32(v) for k, v in q.items()}); print(os.path.getsize(NET) // 1024, 'KB'); return bad

# ---------------------------------------------------------------- 升目
def cell(X, Y, fetch=0):
    """手元にある大きい写真のまわり（3.6〜7 m）の車道・歩道を見分ける。fetch: 足りなければ取り寄せる枚数"""
    import kerbs as K, mater as MT, buildings as BL, shapely
    P = F.poses(); M = PL.panos(); C = P['C']; q = np.flatnonzero(P['use'] & (C[:, 0] > X - E0 - 6) & (C[:, 0] < X - E0 + 256) & (C[:, 1] > Y - N0 - 6) & (C[:, 1] < Y - N0 + 256)); f = lambda i: PL.ppath(M['M'][M['idx'][P['ids'][i]]], 'hd'); I = [int(i) for i in q if os.path.exists(f(i))]; cl = K.classes(X, Y)
    if fetch:
        for i in q:
            if fetch and int(i) not in I and all(np.hypot(*(C[i, :2] - C[j, :2])) > 24 for j in I): PL.get_pano(M['M'][M['idx'][P['ids'][i]]], 'hd'); fetch -= 1; I.append(int(i))
    if cl is None or not I: return []
    k = []
    for i in sorted(I, key=lambda i: (P['kind'][i] != 'X', i)):                                  # 近い写真は 1 枚にする
        if all(np.hypot(*(C[i, :2] - C[j, :2])) > 6.5 for j in k): k.append(i)
    I = k
    W, T, _, _ = MT.ways(); zf = ground_z(X, Y); bm = np.zeros((1000, 1000), np.uint8); FP = BL._fp()
    for k in FP['tree'].query(shapely.box(X, Y, X + 250, Y + 250)):
        for g in getattr(FP['p'][k], 'geoms', [FP['p'][k]]):
            if g.geom_type == 'Polygon': cv2.fillPoly(bm, [np.round(np.c_[(np.array(g.exterior.coords)[:, 0] - X) / .25, (Y + 250 - np.array(g.exterior.coords)[:, 1]) / .25]).astype(np.int32)], 1)
    bm = cv2.dilate(bm, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (7, 7))); er = {c: cv2.erode((cl == c).astype(np.uint8), np.ones((5, 5), np.uint8)) for c in (1, 2)}; cnt = {}; J = []; A = []; rng = np.random.default_rng(X + Y); rng.shuffle(I)
    def angle(x, y): p = shapely.Point(x + E0, y + N0); l = shapely.LineString(W[T.nearest(p)][0]); s = l.project(p); a, b = [np.array(l.interpolate(min(max(s + d, 0), l.length)).coords[0]) for d in (-1.5, 1.5)]; return math.atan2(*(b - a)[::-1])
    for i in I:
        n = 0
        for a in rng.permutation(16):
            r = 4.2 + 1.7 * rng.random(); x, y = C[i, 0] + r * math.cos(a * math.pi / 8), C[i, 1] + r * math.sin(a * math.pi / 8); u, v = int((x + E0 - X) / .25), int((Y + 250 - y - N0) / .25)
            if not (0 <= u < 1000 and 0 <= v < 1000) or bm[v, u]: continue
            c = int(cl[v, u]); k = (int(x // 3), int(y // 3), c)
            if c not in (1, 2) or not er[c][v, u] or cnt.get(k, 0) >= 2: continue
            p = patch(P, M, i, x, y, zf, angle(x, y))
            if p is None: continue
            cnt[k] = cnt.get(k, 0) + 1; J.append((x, y, c)); A.append(p[0]); n += 1
            if n >= 9: break
    if not A: return []
    p = probs(deep(A), np.stack([geo(a) for a in A])); return [[round(float(x), 1), round(float(y), 1), c, [int(round(v * 100)) for v in q]] for (x, y, c), q in zip(J, p)]

def points(X, Y, m=40):
    """見分けた結果そのまま: {区分: [(x, y (L93), 重み, (アスファルト, 石畳, 板石, 平石, 砂) の確からしさ)]}。使えない絵（x）が多い物は除く"""
    G = {1: [], 2: []}; k0 = False
    for i in (-250, 0, 250):
        for j in (-250, 0, 250):
            f = f'{PD}/{X + i}_{Y + j}.json'
            if not os.path.exists(f): continue
            for x, y, c, q in json.load(open(f)):
                e, n = x + E0, y + N0
                if not (X - m <= e < X + 250 + m and Y - m <= n < Y + 250 + m) or q[5] > 50: continue
                t = max(sum(q[:5]), 1); G[int(c)].append((e, n, 1 - q[5] / 100, (q[0] / t, q[1] / t, q[3] / t, q[2] / t, q[4] / t))); k0 = True
    return G if k0 else None

def votes(X, Y, m=20):
    """見分けた結果 → 車道・歩道ごとの、種類の票の地図（1 m、升目 + 両わき m）。{区分: (8, n, n)}"""
    n = 250 + 2 * m; V = {c: np.zeros((8, n, n), np.float32) for c in (1, 2)}; k0 = False
    for i in (-250, 0, 250):
        for j in (-250, 0, 250):
            f = f'{PD}/{X + i}_{Y + j}.json'
            if not os.path.exists(f): continue
            for x, y, c, q in json.load(open(f)):
                u, v = int(x + E0 - X + m), int(Y + 250 + m - y - N0)
                if not (0 <= u < n and 0 <= v < n) or q[LET.index('x')] > 50: continue
                k0 = True; w = 1 - q[LET.index('x')] / 100
                for a, k in enumerate(KIND):
                    if k >= 0: V[c][k, v, u] += w * (q[a] / 100) ** 1.5
    return {c: np.stack([cv2.GaussianBlur(a, (0, 0), 6., borderType=cv2.BORDER_CONSTANT) * (2 * math.pi * 36) for a in v]) for c, v in V.items()} if k0 else None

def run(a):
    X, Y = a; f = f'{PD}/{X}_{Y}.json'
    if os.path.exists(f): return a, 'skip'
    t = time.time(); r = cell(X, Y, int(os.environ.get('PVFETCH', 0))); os.makedirs(PD, exist_ok=True); json.dump(r, open(f + '~', 'w')); os.replace(f + '~', f); _I.clear(); n = np.bincount([int(np.argmax(v[3])) for v in r], minlength=len(LET)) if r else []; return a, len(r), {c: int(v) for c, v in zip(LET, n) if v}, round(time.time() - t, 1), 's'

if __name__ == '__main__':
    from multiprocessing import Pool
    L = [tuple(map(int, a.split(','))) for a in sys.argv[3:]]
    with Pool(int(sys.argv[2])) as p:
        for r in p.imap_unordered(run, L): print(*r, flush=True)
