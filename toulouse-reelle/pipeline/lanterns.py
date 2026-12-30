"""壁に付いた街灯（ランタンなど）の本当の位置を、360° 写真から見つける。
市の街灯の点は 1〜3 m ずれているうえ高さがないので、その点のまわりを何枚もの写真で見て、学習済みモデル（yoloe_model.py）が見つけた灯を、視線の交わりで 3D の位置に直す。
出力 out/lant/X_Y.json: [{k: 市の点 [x, y]（L93）, p: 灯の位置 [x, y, z]（原点 E0, N0, H0）か null, s: 点数, n: 見つけた写真の数, v: 見えるはずの写真の数, h: 灯の高さ m, w: 幅 m, c: 言葉ごとの点数}]
  python3 lanterns.py <n> X,Y …
"""
import sys, os, json, math, numpy as np, cv2
import panolib as PL, facades as F, facades_run as FR, votes, shapely, shapely.wkb
from common import *
LAMP = ('lamp', 'lantern', 'street light', 'wall lamp', 'lamp post', 'light fixture', 'light'); SZ = 384; _S = {}

def net(k='m', n=1):
    """学習済みモデルと、言葉の一覧"""
    if k not in _S:
        import fastnet; f = WORK + f'/models/yoloe/yoloe-{k}'; _S[k] = (fastnet.net(f + '.onnx', n), json.load(open(f + '.json')))
    return _S[k]

def detect(im, words, conf=.08, k=os.environ.get('DETM', 'm'), iou=.5):
    """im（BGR、32 の倍数の大きさ）から words のどれかを見つける → [(x0, y0, x1, y1, 点数, 言葉, ほかの言葉の最大)]"""
    s, W = net(k); y = s.run(None, {'x': (im[..., ::-1].astype(np.float32) / 255).transpose(2, 0, 1)[None]})[0]; I = [W.index(w) for w in words if w in W]; o = [i for i in range(len(W)) if i not in I]; p = y[:, 4:]; a = p[:, I]; v = a.max(1); g = v > conf
    if not g.any(): return []
    q = np.c_[y[g, :4], v[g], a[g].argmax(1), p[g][:, o].max(1)]; q = q[np.argsort(-q[:, 4])]; R = []
    for r in q:
        if all((lambda ix: ix / ((r[2] - r[0]) * (r[3] - r[1]) + (t[2] - t[0]) * (t[3] - t[1]) - ix) < iou)(max(0, min(r[2], t[2]) - max(r[0], t[0])) * max(0, min(r[3], t[3]) - max(r[1], t[1]))) for t in R): R.append(r)
    return [(*map(float, r[:5]), W[I[int(r[5])]], float(r[6])) for r in R]

def view(I, C, R, tgt, half, n=SZ):
    """パノラマ I（姿勢 C, R）から、点 tgt を中心に ±half m が入る絵を切り出す → (絵, 画素 → 向き の関数)"""
    d = tgt - C; L = np.linalg.norm(d); d /= L; r = np.cross(d, [0, 0, 1.]); r /= np.linalg.norm(r); u = np.cross(r, d); f = n / 2 / (half / max(L, half * .9)); g = (np.arange(n) + .5 - n / 2) / f; D = d[None, None] + g[None, :, None] * r - g[:, None, None] * u; q = D @ R; H, W = I.shape[:2]; lon = np.arctan2(q[..., 0], q[..., 1]) / (2 * np.pi) + .5; lat = .5 - np.arcsin(q[..., 2] / np.linalg.norm(q, axis=-1)) / np.pi
    im = cv2.remap(I, (lon * W - .5).astype(np.float32), (lat * H - .5).astype(np.float32), cv2.INTER_LINEAR, borderMode=cv2.BORDER_WRAP)
    def ray(x, y): v = d + (x - n / 2) / f * r - (y - n / 2) / f * u; return v / np.linalg.norm(v)
    return im, ray, f

def cross(A, a, B, b):
    """2 本の視線がいちばん近づく点と、その間の距離、交わる角"""
    n = np.cross(a, b); s = np.linalg.norm(n)
    if s < .10: return None
    w = B - A; ta = np.dot(np.cross(w, b), n) / s ** 2; tb = np.dot(np.cross(w, a), n) / s ** 2
    if ta < 1.5 or tb < 1.5: return None
    p, q = A + a * ta, B + b * tb; return (p + q) / 2, float(np.linalg.norm(p - q)), s

def cell(X, Y, dbg=None):
    import props as PP, poles as PO
    B = FR.charts_of(X, Y)[0]; V = votes.Votes(X, Y, B); K = PP.lamps(); K = K[(abs(K[:, 0] - X - 125) < 129) & (abs(K[:, 1] - Y - 125) < 129)]
    if not V.on or not len(K): return []
    mt = PO.match(K - [E0, N0], PO.load(X, Y)); T = K[mt < 0] - [E0, N0]; mg = 12; GR = F.fill_nan(ras_window('top', X - mg, Y - mg, X + 250 + mg, Y + 250 + mg)); U = shapely.STRtree([shapely.transform(shapely.make_valid(shapely.Polygon(p)), lambda q: q - [E0, N0]) for p in PO.foot(X, Y)])
    G = lambda x, y: float(GR[int(np.clip((Y + 250 + mg - y - N0) / .5, 0, GR.shape[0] - 1)), int(np.clip((x + E0 - X + mg) / .5, 0, GR.shape[1] - 1))]) - H0; RY = []; seen = []; im_ = {}
    for t, (x, y) in enumerate(T):
        w = U.query_nearest(shapely.Point(x, y), return_distance=True)[1]; w = float(w[0]) if len(w) else 99.
        if w > 5.: seen.append((0, w)); continue
        z = G(x, y); i = np.array(V.t.query_ball_point((x, y), 17.), int); d = np.hypot(*(V.C[i, :2] - (x, y)).T) if len(i) else np.zeros(0); i, d = i[d > 2.6], d[d > 2.6]
        if not len(i): seen.append((0, w)); continue
        P = np.repeat(np.float64([[x, y, z + 5.4]]), len(i), 0); v = ~V.scene.blocked(V.C[i], P, eps=2.6); i, d = i[v], d[v]; o = np.argsort(abs(d - 7.) + 2.5 * (V.kind[i] == 'Max')); i, d = i[o], d[o]; S = []
        for j, e in zip(i, d):                                                                  # 向きのちがう写真を 6 枚まで
            a = math.atan2(V.C[j, 1] - y, V.C[j, 0] - x)
            if all(abs((a - b + math.pi) % (2 * math.pi) - math.pi) > .16 or abs(e - q) > 4 for _, b, q in S): S.append((j, a, e))
            if len(S) >= 6: break
        seen.append((len(S), w))
        for j, a, e in S:
            if j not in im_:
                m = V.M['M'][V.M['idx'][V.id[j]]]; f = PL.ppath(m, 'hd'); f = f if os.path.exists(f) else PL.get_pano(m, 'sd'); I = cv2.imread(f) if f else None
                im_[j] = I
                while len(im_) > 1 and sum(q_.nbytes for q_ in im_.values() if q_ is not None) > 1.2e9: im_.pop(next(iter(im_)))      # 大きい写真は 1 枚 270 MB。古いものから手ばなす
            else: im_[j] = im_.pop(j)
            if im_[j] is None: continue
            im, ray, f = view(im_[j], V.C[j], V.R[j], np.array([x, y, z + 5.4]), 4.4); D = detect(im, LAMP, .06)
            for x0, y0, x1, y1, s, c, ot in D:
                if s < .5 * ot: continue
                RY.append((j, V.C[j].copy(), ray((x0 + x1) / 2, (y0 + y1) / 2), s, (y1 - y0) / f, (x1 - x0) / f, c, t))
            if dbg is not None: dbg.append((t, j, im, D, f, V.C[j], V.R[j]))
    # 同じ写真の同じ灯（となりの点の絵にも写る）を 1 つにする
    Q = []
    for r in sorted(RY, key=lambda r: -r[3]):
        if not any(q[0] == r[0] and np.dot(q[2], r[2]) > .9994 for q in Q): Q.append(r)
    A = np.array([q[1] for q in Q]).reshape(-1, 3); D = np.array([q[2] for q in Q]).reshape(-1, 3); s = np.array([q[3] for q in Q]); J = np.array([q[0] for q in Q]); C = []
    ok = lambda p: (lambda h, w: 2.3 < h < 10.5 and w < 2.9)(p[2] - G(p[0], p[1]), float(U.query_nearest(shapely.Point(p[0], p[1]), return_distance=True)[1][0]))
    def score(p):
        v = p - A; t = (v * D).sum(1); e = np.linalg.norm(v - t[:, None] * D, axis=1); w = s * np.exp(-(e / np.maximum(.22, .025 * t)) ** 2) * (t > 1.5) * (t < 20); return w, e, t
    for a in range(len(Q)):
        for b in range(a + 1, len(Q)):
            if J[a] == J[b] or np.hypot(*(A[a, :2] - A[b, :2])) < .8 or np.hypot(*(A[a, :2] - A[b, :2])) > 34: continue
            r = cross(A[a], D[a], A[b], D[b])
            if r is None or r[1] > .55 or not ok(r[0]): continue
            t = [np.linalg.norm(r[0] - A[k]) for k in (a, b)]; hh = [Q[k][4] * e for k, e in zip((a, b), t)]
            if max(t) > 19 or min(hh) < .22 or max(hh) > 2.1 or max(hh) > 2.6 * min(hh): continue
            C.append(r[0])
    F_ = []; used = np.zeros(len(Q), bool)
    while C:
        P = np.array(C); W = np.array([(score(p)[0] * ~used).reshape(-1) for p in P]); best = []
        for w in W: best.append(sum(w[J == j].max() for j in np.unique(J[w > .02])) if (w > .02).any() else 0)
        i = int(np.argmax(best))
        if best[i] < .16: break
        p = P[i]; w, e, t = score(p); w = w * ~used
        for _ in range(3):                                                                      # 重みつきで視線の交わりを求め直す
            g = w > .02; M = sum(ww * (np.eye(3) - np.outer(dd, dd)) for ww, dd in zip(w[g], D[g])); q = np.linalg.solve(M + 1e-4 * np.eye(3), sum(ww * (np.eye(3) - np.outer(dd, dd)) @ aa for ww, dd, aa in zip(w[g], D[g], A[g])) + 1e-4 * p); p = q; w, e, t = score(p); w = w * ~used
        g = w > .02; n = len(np.unique(J[g]))
        if n >= 2 and ok(p): F_.append(dict(p=[round(float(v), 2) for v in p], s=round(float(best[i]), 2), n=n, h=round(float(np.average([Q[k][4] * t[k] for k in np.nonzero(g)[0]], weights=w[g])), 2), w=round(float(np.average([Q[k][5] * t[k] for k in np.nonzero(g)[0]], weights=w[g])), 2), c={c: round(float(sum(w[k] for k in np.nonzero(g)[0] if Q[k][6] == c)), 2) for c in {Q[k][6] for k in np.nonzero(g)[0]}}))
        used |= (e < np.maximum(.35, .03 * t)) & (t > 0); C = [c for c in C if np.linalg.norm(c - p) > .7 and np.linalg.norm(c - P[i]) > .3]
    # 1 枚だけに写った灯: 壁から 0.75 m の所にあるとみなす
    for k in np.nonzero(~used & (s > .28))[0]:
        ts = np.arange(2.5, 17, .1); P = A[k] + ts[:, None] * D[k]; dw = np.array([float(U.query_nearest(shapely.Point(p[0], p[1]), return_distance=True)[1][0]) for p in P]); c = [i for i in range(len(P)) if .3 < dw[i] < 1.3 and np.hypot(*(P[i, :2] - T[Q[k][7]])) < 3.2 and ok(P[i])]
        if not c: continue
        i = min(c, key=lambda i: abs(dw[i] - .75)); hh = Q[k][4] * ts[i]
        if .3 < hh < 1.7 and all(np.linalg.norm(np.array(f['p']) - P[i]) > 1.2 for f in F_): F_.append(dict(p=[round(float(v), 2) for v in P[i]], s=round(float(s[k]), 2), n=1, h=round(float(hh), 2), w=round(float(Q[k][5] * ts[i]), 2), c={Q[k][6]: round(float(s[k]), 2)}))
    # 市の点との対応（近い順、1 対 1）
    from scipy.optimize import linear_sum_assignment as lsa
    O = [dict(k=[round(float(x + E0), 2), round(float(y + N0), 2)], p=None, v=n, d=round(w, 2)) for (x, y), (n, w) in zip(T, seen)]
    if F_ and len(T):
        M = np.array([[np.hypot(f['p'][0] - x, f['p'][1] - y) for f in F_] for x, y in T]); W_ = np.where(M < 5., 10 - M + np.minimum([[f['s'] for f in F_]], 1.5), 0); a, b = lsa(-W_)
        for i, j in zip(a, b):
            if W_[i, j] > 0: O[i].update({**F_[j]}); F_[j]['o'] = 1
    if dbg is not None: dbg.append(('F', F_, T))
    return O

def path(X, Y): return f'{OUT}/lant/{X}_{Y}.json'
def load(X, Y): return json.load(open(path(X, Y))) if os.path.exists(path(X, Y)) else None
def run(a):
    X, Y = a; f = path(X, Y); os.makedirs(os.path.dirname(f), exist_ok=True)
    if not os.path.exists(f): O = cell(X, Y); json.dump(O, open(f + '~', 'w')); os.replace(f + '~', f); print(X, Y, len(O), 'found', sum(o['p'] is not None for o in O), 'seen', sum(o['v'] >= 2 for o in O), flush=True)
if __name__ == '__main__':
    A = [tuple(map(int, a.split(','))) for a in sys.argv[2:]]; n = int(sys.argv[1])
    if n < 2: [run(a) for a in A]
    else:
        from multiprocessing import Pool
        with Pool(n, maxtasksperchild=2) as p: list(p.imap_unordered(run, A))
