"""外がわ（2.5〜5 km）用の、いちばん速い作り方。1 升 15〜20 秒。360° 写真も点群の原本も使わず、格子（lidar_raster.py）・航空写真・台帳・OSM だけで作る。
  木: 格子から / 地面: 5 cm 航空写真（12 cm に縮める）の影を直し、木と車の下を、まわりの同じ種類の地面の色で埋める / 車・街灯: 写真で見つけた車と、市の街灯の台帳 / 壁: 写真集（faclib.py）から借りる / 縁石: なし
使い方: python3 vite.py <並列> <出力> X,Y …  または @升のリスト（書き出しずみの升は飛ばす）"""
import sys, os
os.environ.setdefault('NOPOSE', '1'); os.environ.setdefault('RASTREE', '1'); os.environ.setdefault('GNH', '2048'); os.environ.setdefault('VT', '1')
for k in ('OMP_NUM_THREADS', 'OPENBLAS_NUM_THREADS'): os.environ.setdefault(k, '1')
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import time, json, math, traceback, numpy as np, cv2
cv2.setNumThreads(1)
from common import *
import trees as TR, ground as GN, props as PR, pack as PK, kerbs as KB, pavecol as PVC, garde as GR, facades_run as FR, vehicles as VH, mater, zebra
KERB = bool(int(os.environ.get('KERB', '0')))                                               # 1: 点群から縁石も測る（原本のある、内がわの升だけ）
RL, MG, N = GN.RL, GN.MG, GN.N; gb, nblur = GN.gb, GN.nblur; Z = {}
# 5 cm の航空写真は、半分の細かさ（10 cm）で読む（JPEG の縮小読みは 3 倍速い）。1 升につき 1 回だけ読んで、木・車・地面・書き出しで使い回す
import fetch_ortho as FO
HALF = GN.NH < 3000; FO.LAY['pcrs'] = (FO.LAY['pcrs'][0], .1 if HALF else .05, *FO.LAY['pcrs'][2:]); _rd, _ort, _cho = cv2.imread, TR.ortho, FR.charts_of
cv2.imread = lambda p, f=cv2.IMREAD_COLOR: _rd(p, cv2.IMREAD_REDUCED_COLOR_2 if HALF and f == cv2.IMREAD_COLOR and '/ortho/pcrs/' in str(p) else f)

def ortho(kind, X, Y, m, res):
    if m > 20 or X % 250 or Y % 250: return _ort(kind, X, Y, m, res)
    A, b = PK.mosaic(kind, X, Y); q = FO.LAY[kind][1]; k = int(round((b - m) / q)); A = A[k:len(A) - k, k:len(A) - k] if k else A; n = int(round((250 + 2 * m) / res)); return A.copy() if len(A) == n else cv2.resize(A, (n, n), interpolation=cv2.INTER_AREA if res > q else cv2.INTER_LINEAR)
TR.ortho = ortho

def charts_of(X, Y):
    if Z.get('ch', (0,))[0] != (X, Y): p = f'{FR.CD}/{X}_{Y}.pkl'; import charts as CH; Z['ch'] = ((X, Y), _cho(X, Y) if os.path.exists(p) else CH.build(X, Y))
    return Z['ch'][1]
FR.charts_of = charts_of

def cars(X, Y, r=.2, n=1344):
    """車を、1 枚の絵（20 cm）で見つける"""
    m = (n * r - 250) / 2; q = VH.raw(VH.light(ortho('pcrs', X, Y, m, r)), .15); D = VH.nms(q) if len(q) else np.zeros((0, 7), np.float32)
    return np.stack([X - m + D[:, 0] * r, Y + 250 + m - D[:, 1] * r, np.degrees(-D[:, 4]) % 180, D[:, 2] * r, D[:, 3] * r, D[:, 5], D[:, 6]], 1).astype(np.float64)

def kinds(X, Y, S, nd, can):
    """地面の種類（0.25 m、まわり MG）: 1 車道 2 歩道・庭 3 草"""
    R = PR.roads(); k = (abs(R[:, 0] - X - 125) < 150) & (abs(R[:, 1] - Y - 125) < 150) & (R[:, 4] > 0); R = R[k]; o = np.full((N, N), 2, np.uint8); o[(nd > .10) & ~can] = 3; m = np.zeros((N, N), np.uint8)
    for x, y, _, w, _ in R: cv2.circle(m, (int((x - X + MG) / RL * 16), int((Y + 250 + MG - y) / RL * 16)), int((max(w, 3.) / 2 + .3) / RL * 16), 1, -1, cv2.LINE_8, 4)
    o[m > 0] = 1; return o, R

def sol(X, Y, B):
    """地面と屋根の絵（2048 px）、地面の種類、車"""
    S = GN.geometry(X, Y, B); GN.G['S'] = S; h = GN.aerial('hr', X, Y, S); p = GN.aerial('pcrs', X, Y, S, h); ft = S['ft'] > 0; NH = GN.NH; D = cars(X, Y); D = D[D[:, 5] > .20]
    ir = cv2.resize(TR.ortho('irc', X, Y, MG, .5), (N, N), interpolation=cv2.INTER_LINEAR).astype(np.float32); nd = (ir[..., 2] - ir[..., 1]) / (ir[..., 2] + ir[..., 1] + 8); K, R = kinds(X, Y, S, nd, p['can'])
    for q in (p, h):                                                                       # 影を直した所の色みは当てにならない（青・水色が残る）ので、その種類の地面のふつうの色みへ寄せる
        c = q['Lc'] - q['Lc'].mean(-1, keepdims=True); y = q['Lc'].mean(-1, keepdims=True); o = (q['base'] > 0) & (q['m'] < .05) & ~ft; a = np.zeros_like(c); v = np.zeros_like(y)
        for k in (1, 2, 3): u = o & (K == k); a[K == k] = np.median(c[u], 0) if u.sum() > 200 else np.median(c[o], 0) if o.sum() > 200 else 0; v[K == k] = np.median(y[..., 0][u]) if u.sum() > 200 else np.median(y[..., 0][o]) if o.sum() > 200 else 4.6
        t = np.clip(gb(q['m'].astype(np.float32), 1.), 0, 1)[..., None]; c = a + np.clip(c - a, -.15, .15) * (1 - .75 * t); q['Lc'] = (v + np.clip(y - v, -.75 + .3 * t, .8 - .4 * t) + c).astype(np.float32); q['bw'] = (1 - np.clip(1.6 * q['u'] * (q['m'] > .04), 0, 1)).astype(np.float32)
    car = np.zeros((N, N), np.uint8)
    for x, y, a, l, w, s, _ in D: e = -math.radians(a); u = np.float64([[-1, -1], [1, -1], [1, 1], [-1, 1]]) * (l / 2 + .45, w / 2 + .45); q = np.c_[x - X + MG + u[:, 0] * math.cos(e) - u[:, 1] * math.sin(e), Y + 250 + MG - y + u[:, 0] * math.sin(e) + u[:, 1] * math.cos(e)] / RL; cv2.fillPoly(car, [np.int32(q * 16)], 1, cv2.LINE_8, 4)
    wp = p['base'] * (car == 0) * (1 - .6 * p['m']) * p['bw']; wh = h['base'] * (1 - h['near']) * (1 - .6 * h['m']) * .25 * h['bw']; both = (wp > .3) & (wh > .05); d, w = nblur(p['Lc'] - h['Lc'], both.astype(np.float32) + 1e-6, 12 / RL); Lh = h['Lc'] + d
    W = wp + wh * (wp < .05); T = np.where((wp >= .05)[..., None], p['Lc'], Lh); F = np.zeros_like(T); y = T.mean(-1)
    for c in (1, 2, 3):                                                                    # 種類ごとに、まわりの同じ種類の色を遠くから近くへ重ねる（車・木のこずえなど、まわりとちがう点は軽くする）
        m = K == c
        if not m.any(): continue
        w = (W * m * (T[..., 0] - T[..., 2] < .10)).astype(np.float32); f = np.zeros_like(T); v = np.zeros((N, N), np.float32); g0 = nblur(T, w + 1e-6, 5 / RL)[0]; w = w / (1 + (np.abs(T - g0).max(-1) / .25) ** 4)
        for s, q in ((1.2, 1.), (4, .05), (14, .002), (60, 1e-5)): a = gb(T * w[..., None], s / RL); b = gb(w, s / RL); f += a * q; v += b * q
        F[m] = (f / np.maximum(v, 1e-12)[..., None])[m]
    ok = gb(((wp > .05) & ~ft).astype(np.float32), .8); ok = np.clip((ok - .35) / .5, 0, 1); lim = np.clip(np.abs(p['Lc'] - F).max(-1) / .55 - 1, 0, 1) * (K == 1); dk = F.mean(-1) - cv2.min(p['Lc'].mean(-1), cv2.erode(p['Lc'].mean(-1), np.ones((3, 3), np.uint8)) + .10); dk = np.where(K == 1, np.clip((dk - .16) / .14, 0, 1), np.where(K == 2, np.clip((dk - .38) / .2, 0, 1), 0)).astype(np.float32); ok = ok * (1 - lim) * (1 - gb(cv2.dilate(dk, np.ones((3, 3), np.uint8)), .8))      # 柱・電線・枝の細い影（格子にない物の影）は、まわりの路面の色で埋める
    e = int(MG / RL); c = np.s_[e:-e, e:-e]; up = lambda a: cv2.resize(a[c].astype(np.float32), (NH, NH), interpolation=cv2.INTER_LINEAR); I = PK.ortho_tile(X, Y, X + 250, Y + 250, NH, 'pcrs').astype(np.float32); L = np.log(I + 6) + up(p['Lc'] - p['L']); rng = np.random.default_rng(X + Y)
    n = cv2.GaussianBlur(rng.standard_normal((NH, NH)).astype(np.float32), (0, 0), .7) * .07 + cv2.resize(cv2.GaussianBlur(rng.standard_normal((512, 512)).astype(np.float32), (0, 0), 1.2), (NH, NH), interpolation=cv2.INTER_LINEAR) * .12; w = up(ok)[..., None]; L = L * w + (up(F) + n[..., None]) * (1 - w); g = np.clip(np.exp(L) - 6, 0, 255)
    road = cv2.GaussianBlur(cv2.resize((K[c] == 1).astype(np.float32), (NH, NH), interpolation=cv2.INTER_LINEAR), (0, 0), 1.5); g = PK.grade(g, road, None); fm = PK.foot_mask(X, Y, X + 250, Y + 250, 250 / NH, B); r = PK.flat_top(np.clip(I, 0, 255).astype(np.uint8), fm); k = cv2.GaussianBlur(cv2.erode(fm, np.ones((3, 3), np.uint8)).astype(np.float32), (0, 0), .7)[..., None]; k3 = K[c].copy(); k3[ft[c]] = 0
    return np.clip(r * k + g * (1 - k), 0, 255).astype(np.uint8), k3, D, R, S, I

def things(X, Y, D, R, S, I, nt):
    """車と街灯（props.py の書式）"""
    from scipy.spatial import cKDTree
    g = S['g']; m = 60; from scipy.ndimage import map_coordinates; gz = lambda x, y: float(map_coordinates(g, [[(Y + 250 + m - y) / .5 - .5], [(x - X + m) / .5 - .5]], order=1, mode='nearest')[0]); ft = S['ft'] > 0; dw = cv2.distanceTransform((~ft).astype(np.uint8), cv2.DIST_L2, 5) * RL; px = lambda x, y: (int(np.clip((Y + 250 + MG - y) / RL, 0, N - 1)), int(np.clip((x - X + MG) / RL, 0, N - 1))); T = cKDTree(R[:, :2]) if len(R) else None; J = dict(car=[], lamp=[], post=[], para=[], item=[], mast=[], barr=[], tree=[1] * nt, bole=[], shrub=[]); q8 = GN.NH / 250
    for x, y, a, l, w, s, big in D:
        if not (X <= x < X + 250 and Y <= y < Y + 250) or s < .30 or not 3.2 < l < 6.4 or not 1.3 < w < 2.7 or dw[px(x, y)] < 1.0: continue
        if T is not None:
            d, i = T.query((x, y)); rw = R[i, 3] or 5; da = abs((R[i, 2] - math.radians(a) + math.pi / 2) % math.pi - math.pi / 2)
            if d < min(.30 * rw, 2.6) and rw > 3.4: continue                                   # 走っている車は置かない
        u, v = int((x - X) * q8), int((Y + 250 - y) * q8); q = I[max(0, v - 4):v + 5, max(0, u - 4):u + 5].reshape(-1, 3); br = q.sum(1); q = np.median(q[br >= np.percentile(br, 45)], 0); J['car'].append([round(x, 2), round(y, 2), round(gz(x, y), 2), round(float(a), 1), round(float(np.clip(l, 3.9, 5.2)), 2), round(float(np.clip(w, 1.65, 2.05)), 2), 0, [int(np.clip(t * 1.1, 25, 235)) for t in q], 0, 4])
    A = PR.lamps(); A = A[(A[:, 0] >= X) & (A[:, 0] < X + 250) & (A[:, 1] >= Y) & (A[:, 1] < Y + 250)]; o = np.nan_to_num(ras_window('oth', X - 4, Y - 4, X + 254, Y + 254), nan=0.); P = []
    for x, y in A:
        if any(math.hypot(x - a, y - b) < 1.6 for a, b in P): continue
        P.append((x, y)); z = gz(x, y); r, c = int((Y + 254 - y) / .25), int((x - X + 4) / .25); t = float(o[max(0, r - 3):r + 4, max(0, c - 3):c + 4].max()) - z; rw, e = 5., None
        if T is not None: d, i = T.query((x, y)); rw = R[i, 3] or 5; e = (R[i, :2] - (x, y)) / max(d, .1) if .8 < d < 14 else None
        h_ = t if 3.2 < t < 13 else (8. if rw >= 6 else 6.); w = dw[px(x, y)]
        if w < 1.3:                                                                        # 壁の街灯: 壁から、離れる向きに出る腕
            r, c = px(x, y); q = cv2.GaussianBlur(dw[max(0, r - 6):r + 7, max(0, c - 6):c + 7], (0, 0), 1.2); iy, ix = np.gradient(q); a = math.atan2(-iy.mean(), ix.mean()); s = float(np.clip(w, .4, 1.3)); J['lamp'].append([round(x - s * math.cos(a), 2), round(y - s * math.sin(a), 2), round(z, 2), round(min(h_, 7.), 2), round(s, 2), 0, 1, round(math.degrees(a))]); continue
        k = 0. if e is None or h_ < 5 else 1.0 if h_ < 9 else 1.4; e = (0, 0) if e is None else e; b = (x - k * e[0], y - k * e[1])
        if k and dw[px(*b)] < .4: b, k = (x, y), 0.
        J['lamp'].append([round(b[0], 2), round(b[1], 2), round(gz(*b), 2), round(h_, 2), round(k * e[0], 2), round(k * e[1], 2), 0, 0])
    return J

def cell(X, Y, out):
    T = []; t = time.time(); f = f'{X}_{Y}'
    def tic(n): nonlocal t; T.append((n, round(time.time() - t, 1))); t = time.time()
    if KERB and not os.path.exists(f'{OUT}/kerb/{f}.json'): KB.run((X, Y)); tic('kerb')
    for d in ('tree', 'prop'): os.makedirs(f'{OUT}/{d}', exist_ok=True)
    if not os.path.exists(f'{OUT}/tree/{f}.json'): TR.run((X, Y))
    tic('tree'); B = FR.charts_of(X, Y)[0]; tic('charts'); im, K, D, R, S, I = sol(X, Y, B); tic('sol'); p = f'{OUT}/prop/{f}.json'
    if not os.path.exists(p): J = things(X, Y, D, R, S, I, len(json.load(open(f'{OUT}/tree/{f}.json')))); json.dump(J, open(p + '.tmp', 'w'), separators=(',', ':')); os.replace(p + '.tmp', p)
    tic('prop'); PK.TOP = GN.NH // 2; n = PK.TOP; PVC.ensure = GR.ensure = lambda X, Y: None; KERB or setattr(KB, 'lines', lambda X, Y: []); KB.classes = lambda X, Y: K if (X, Y) == Z.get('at') else None; Z['at'] = (X, Y); mater.get = lambda X, Y: None
    PK.top_tex = lambda t, B: im[(1 - (t[1] * 125 + 6279000 - Y) // 125) * n:, ((t[0] * 125 + 574000 - X) // 125) * n:][:n, :n].copy()
    Z.setdefault('rtin', PK.M.rtin); PK.M.rtin = lambda z, e: Z['rtin'](z, .10 if HALF else e); Z.setdefault('aux', PK.aux_map); PK.aux_map = lambda *a: Z['aux'](*a) if not HALF else tuple(f(v) for f, v in zip((lambda v: np.round(v * 24) / 24, lambda v: np.round(v * 1.25) / 1.25), Z['aux'](*a)))      # 外がわは、ファイルを小さくするために、少し粗くする
    PK.AP.apply = lambda X, Y, J, *a, **k: J; PK.write_cell((X, Y, out, 50 if HALF else 60)); tic("pack"); return T

def job(a):
    X, Y, out = a
    if os.path.exists(f'{out}/c{(X - 574000) // 250}_{(Y - 6279000) // 250}.json'): return a, 'deja'
    try: return a, cell(X, Y, out)
    except Exception: return a, 'ERREUR ' + traceback.format_exc()[-600:]

if __name__ == '__main__':
    import leger; leger.job = job; leger.main()
