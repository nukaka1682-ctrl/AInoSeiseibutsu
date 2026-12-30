"""地面に写した 360° 写真の、細くて暗い線をまわりになじませる。

街灯・標識・車止め・枝の影（太陽と反対の向きにのびる）と、立っている細い物そのもの（地面の絵では、カメラから
まっすぐ遠ざかる向きに寝て写る）は、路面の本当の模様ではない。使わないことにすると、そこだけぼやけた航空写真に
なってしまうので、写真はそのまま使い、線の所だけを両わきの明るさまで持ち上げる。路面のざらつきや標示は残る。

対象は、幅 35 cm まで・長さ 0.8〜9 m・両わきが同じ明るさの線で、向きが影かカメラの放射方向に合う物だけ
（横断歩道のすき間は幅が広いので外れ、縁石ぎわの溝は両わきの明るさがちがうので外れる）。"""
import cv2, math, numpy as np

_K = {}
def _ker(a, off, s1, s2, H, res):
    """向き a（度、北から時計回り）にそって細長い重み。off: 線からのずれ（m）"""
    k = (a, off, s1, s2, H, res)
    if k not in _K:
        r = int(H / res); g = np.arange(-r, r + 1) * res; gx, gy = np.meshgrid(g, -g); d = (math.sin(math.radians(a)), math.cos(math.radians(a))); u = gx * d[0] + gy * d[1]; t = -gx * d[1] + gy * d[0] - off
        w = np.exp(-(u / s1) ** 2 / 2 - (t / s2) ** 2 / 2).astype(np.float32); _K[k] = w / w.sum()
    return _K[k]

def find(x, az, cx, cy, res, ok=None):
    """x: 対数の絵、az: 太陽の方位（度）、(cx, cy): カメラの真下の画素。戻り値: 線の両はし（画素）の一覧"""
    m, n = x.shape[0] // 2, x.shape[1] // 2; r2 = res * 2; Y = cv2.resize(x.mean(-1), (n, m), interpolation=cv2.INTER_AREA); f = lambda k: cv2.filter2D(Y, cv2.CV_32F, k, borderType=cv2.BORDER_REPLICATE); best = np.zeros((m, n), np.float32); way = np.zeros((m, n), np.float32)
    t_ = cv2.GaussianBlur(cv2.medianBlur(Y, 5), (0, 0), 1. / r2) + .16                         # これより明るい両わきは、横断歩道の白い帯
    for a in range(0, 180, 12):
        C, A, B, A2, B2 = f(_ker(a, 0., .45, .07, 1.2, r2)), f(_ker(a, .47, .45, .10, 1.2, r2)), f(_ker(a, -.47, .45, .10, 1.2, r2)), f(_ker(a, .29, .45, .06, 1.2, r2)), f(_ker(a, -.29, .45, .06, 1.2, r2))
        s = np.minimum(A, B) - C; s = np.where((np.minimum(A2, B2) - C > .6 * s) & (np.abs(A - B) < np.maximum(.08, .5 * s)) & (np.maximum(A, B) < t_), s, 0); k = s > best; best = np.where(k, s, best); way[k] = a
    yy, xx = np.mgrid[:m, :n].astype(np.float32); rx, ry = xx - (cx + .5) / 2 + .5, (cy + .5) / 2 - .5 - yy; rd = np.degrees(np.arctan2(rx, ry)); da = lambda a, b: np.abs((a - b + 90) % 180 - 90); o = (best > .08) & ((da(way, az) < 13) | (da(way, rd) < 13) & (np.hypot(rx, ry) * r2 > 1.2))
    if ok is not None: o &= ok
    c, lb, q, _ = cv2.connectedComponentsWithStats(o.astype(np.uint8), connectivity=8); out = []
    for i in range(1, c):
        a, b, w, h = q[i, :4]; L = math.hypot(w, h) * r2
        if not .6 < L < 9.: continue
        ys, xs = np.nonzero(lb[b:b + h, a:a + w] == i); g = best[b:b + h, a:a + w][ys, xs]; ys, xs = ys + b, xs + a; mx, my = np.average(xs, weights=g), np.average(ys, weights=g); D = []
        if abs((float(np.median(way[ys, xs])) - az + 90) % 180 - 90) < 20: D.append(math.radians(az))
        if math.hypot(mx - (cx + .5) / 2 + .5, my - (cy + .5) / 2 + .5) * r2 > 1.: D.append(math.atan2(mx - (cx + .5) / 2 + .5, (cy + .5) / 2 - .5 - my))
        best_ = None
        for t in D:                                                                             # 本当の影の向き・放射の向きに、まっすぐのっているか
            u = np.array([math.sin(t), -math.cos(t)]); e = (xs - mx) * u[1] - (ys - my) * u[0]; l = (xs - mx) * u[0] + (ys - my) * u[1]; m0 = float(np.average(e, weights=g)); sd = math.sqrt(float(np.average((e - m0) ** 2, weights=g))) * r2; k = np.polyfit(l, e, 1)[0] if len(l) > 5 and np.ptp(l) > 3 else 0.
            if best_ is None or sd < best_[0]: best_ = (sd, abs(math.degrees(math.atan(k))), u, l.min(), l.max(), m0)
        if best_ is None or best_[0] > .16 or best_[1] > (7. if L > 1.5 else 14.) or np.percentile(g, 70) < (.16 if L < 1.2 else .11): continue
        _, _, u, l0, l1, m0 = best_; f = lambda l, e: (np.array([mx, my]) + u * l + np.array([u[1], -u[0]]) * e + .5) * 2 - .5; out.append((f(l0 - .4 / r2, m0), f(l1 + .4 / r2, m0)))
    return out

def mend(x, az, cx, cy, res):
    """線を消した絵（対数のまま）と、直した線の数"""
    if min(x.shape[:2]) < 24: return x, 0
    G = find(x, az, cx, cy, res)
    if not G: return x, 0
    x = _pass(x, G, res); G2 = find(x, az, cx, cy, res); return (_pass(x, G2, res) if G2 else x), len(G) + len(G2)

def _pass(x, G, res):
    out = x.copy(); H, W = x.shape[:2]; s = res / 2; hw = .56; k = int(round(2 * hw / s)) | 1; t = (np.arange(k) - k // 2) * s
    for a, b in G:
        L = float(np.hypot(*(b - a))); u = (b - a) / L; v = np.array([-u[1], u[0]]); n = max(8, int(L)); o = a - v * (k // 2) * .5; M = np.float32([[u[0], v[0] * .5, o[0]], [u[1], v[1] * .5, o[1]]])      # 線にそって切り出した細長い絵（行 = 線からのずれ）
        p = cv2.warpAffine(x, M, (n, k), flags=cv2.INTER_LINEAR | cv2.WARP_INVERSE_MAP, borderMode=cv2.BORDER_REPLICATE); q = cv2.GaussianBlur(p, (0, 0), sigmaX=.45 / res, sigmaY=.01, borderType=cv2.BORDER_REPLICATE)
        Y = q.mean(-1); S = []
        for z in ((t > -.52) & (t < -.21), (t < .52) & (t > .21)): r = q[z]; w = np.exp(8. * (Y[z] - Y[z].max(0))); S.append((r * w[..., None]).sum(0) / w.sum(0)[:, None])   # 両わきの明るさ（となりの線が入っていても、明るい方に寄せる）
        f = np.clip(t / .8 + .5, 0, 1)[:, None, None]; e = S[0][None] * (1 - f) + S[1][None] * f - q; g = e.mean(-1); wd = np.clip((.27 - np.abs(t)) / .06, 0, 1)[:, None] * np.clip(g / .05, 0, 1); en = np.clip(np.minimum(np.arange(n), np.arange(n)[::-1]) * res / .25, 0, 1)[None]; e = np.clip(e, -.2, 1.6) * (wd * en)[..., None]
        x0, y0 = np.floor(np.minimum(a, b) - .6 / res).astype(int); x1, y1 = np.ceil(np.maximum(a, b) + .6 / res).astype(int) + 1; x0, y0, x1, y1 = max(0, x0), max(0, y0), min(W, x1), min(H, y1)
        if x1 - x0 < 2 or y1 - y0 < 2: continue
        M2 = M.copy(); M2[:, 2] -= (x0, y0); d = cv2.warpAffine(e, M2, (x1 - x0, y1 - y0), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT); out[y0:y1, x0:x1] = np.where(np.abs(d) > np.abs(out[y0:y1, x0:x1] - x[y0:y1, x0:x1]), x[y0:y1, x0:x1] + d, out[y0:y1, x0:x1])
    return out
