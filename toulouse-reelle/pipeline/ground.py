"""地面の絵。5 cm の航空写真を主役に、影を消し、車・人・木・ひさしで隠れた所を、別の日の航空写真と 360° 写真で埋める。
どれにも写っていない所は、まわりの舗装から写し取る。
使い方: python3 ground.py <並列> <X,Y> [X,Y ...]     → $OUT/gnd/X_Y.webp（250 m 四方、4096 px）、X_Y_s.png（どの写真を使ったか）"""
import sys, os
for k in ('OMP_NUM_THREADS', 'OPENBLAS_NUM_THREADS'): os.environ.setdefault(k, '1')
import json, time, math, ctypes, numpy as np, cv2, maxflow
from concurrent.futures import ThreadPoolExecutor
from multiprocessing import Pool
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import *
import panolib as PL, facades as F, facades_run as FR, sun, tone as T, fetch_ortho as FO, festival as FS
import pack as PK, quiet as QT, lanes as LN, stale as ST, mend as MD, even as EVN, near as NRR
cv2.setNumThreads(1)
GD = os.environ.get('GOUT') or OUT + '/gnd'; NEAR = bool(int(os.environ.get('GNEAR', '1'))); RL = .25; NH = int(os.environ.get('GNH', 4096)); RH = 250 / NH; MG = 16; N = int((250 + 2 * MG) / RL); GH = int(round(MG / RH)); NF = NH + 2 * GH
BG = np.ones(20, np.float32); BG[[0, 1]] = 0; BG[9] = .1; BG[3] = .7                        # 地面でない度合い
SL = .6 / RL                                                                               # 大きな濃淡と細かい模様の境（画素）
CAL = dict(a=[1., 1., 1.], b=[0., 0., 0.])                                                  # 20 cm 写真の色 → 5 cm 写真の色
G = {}; HX = 2.29; PW = 2.5e-4                                                                         # PW: 街全体の平均の色の重み

def gb(a, s):
    """ぼかし。大きいものは縮めて計算する"""
    if s <= 6: return cv2.GaussianBlur(a, (0, 0), s)
    k = 2
    while s / k > 6: k *= 2
    h, w = a.shape[:2]; H, W = -(-h // k) * k, -(-w // k) * k; b = cv2.copyMakeBorder(a, 0, H - h, 0, W - w, cv2.BORDER_REPLICATE); b = cv2.GaussianBlur(cv2.resize(b, (W // k, H // k), interpolation=cv2.INTER_AREA), (0, 0), s / k); return cv2.resize(b, (W, H), interpolation=cv2.INTER_LINEAR)[:h, :w]

if os.path.exists(sun.SD + '/calib.json'): CAL = json.load(open(sun.SD + '/calib.json'))

def h2p(L):
    """20 cm 写真の色（対数）→ 5 cm 写真の色"""
    if 'Q' not in CAL: return L * np.float32(CAL['a']) + np.float32(CAL['b'])
    Q = np.float32(CAL['Q']); m = L.mean(-1, keepdims=True); d = np.clip(m, 3.4, 5.6) - 4.8; return Q[0] + L @ Q[1:4] + d * d * Q[4] + ((L - m) * d) @ Q[5:8]

soft = lambda a, k: k * np.tanh(a / k)
def nblur(I, m, s):
    """無効な所を除いたぼかし"""
    a = gb(I * (m[..., None] if I.ndim == 3 else m), s); w = gb(m, s); return a / np.maximum(w, 1e-4)[..., None] if I.ndim == 3 else a / np.maximum(w, 1e-4), w

# ---------------------------------------------------------------- 360° 写真
def proj(C, R, X, Y, Z, W0):
    d = np.stack([X - C[0], Y - C[1], Z - C[2]], -1) @ R; r = np.linalg.norm(d, axis=-1); return np.arctan2(d[..., 0], d[..., 1]), (.5 - np.arcsin(np.clip(d[..., 2] / np.maximum(r, 1e-6), -1, 1)) / np.pi) * W0 / 2

def basis(u, v, h=HX):
    """カメラの位置・向き・高さの小さな直し（東, 北, 回転, 高さ, 傾き 2 つ）が、地面の上の点 (u, v) をどれだけ動かすか"""
    o, i = np.zeros_like(u), np.ones_like(u); return np.stack([np.stack([i, o, -v, u / h, u * v / h, -h - u * u / h], -1), np.stack([o, i, u, v / h, h + v * v / h, -u * v / h], -1)], -2).astype(np.float32)

def ipm(C, R, img, x0, y1, n, m, res, z, st=8, inter=cv2.INTER_LINEAR, p=None):
    """写真を地形に投影する。左上 (x0, y1)、m 行 n 列、res m/px。p: 向きの直し"""
    gx = x0 + (np.arange(0, n + st, st) + .5) * res; gy = y1 - (np.arange(0, m + st, st) + .5) * res; X, Y = np.meshgrid(gx, gy); W = img.shape[1]; Z = z(X, Y)
    if p is not None: d = basis(X - C[0], Y - C[1]) @ p; X, Y = X + d[..., 0], Y + d[..., 1]
    lon, v = proj(C, R, X, Y, Z, W)
    M = np.float32([[1 / st, 0, 0], [0, 1 / st, 0]]); up = lambda a: cv2.warpAffine(a.astype(np.float32), M, (n, m), flags=17, borderMode=cv2.BORDER_REPLICATE)
    lo = np.arctan2(up(np.sin(lon)), up(np.cos(lon))); return cv2.remap(img, (lo / (2 * np.pi) + .5) * W - .5, up(v) - .5, inter, borderMode=cv2.BORDER_WRAP)

def dtm(X, Y, m=MG + 4, top=True):
    """道の面の高さ（原点からの m）。top: 橋の床もふくむ"""
    w = (X - m, Y - m, X + 250 + m, Y + 250 + m); g0 = F.fill_nan(ras_window('gnd', *w)).astype(np.float32) - H0; g = gb(cv2.medianBlur(g0, 5), 1.0)
    if top:
        t = ras_window('top', *w).astype(np.float32) - H0; d = t - g0 > .03
        if d.any():                                                                            # 床とそのたもとは、川底の高さが混ざらないようにしてならす
            r, lb = cv2.distanceTransformWithLabels((~d).astype(np.uint8), cv2.DIST_L2, 5, labelType=cv2.DIST_LABEL_PIXEL); lut = np.zeros(lb.max() + 1, np.float32); lut[lb[d]] = t[d]; f = lut[lb]; nr = r < 6; u = np.where(d, t, np.where(nr & (f - g0 > 1.2), f, g0)).astype(np.float32); g = np.where(d | nr & (np.abs(f - g0) <= 1.2), gb(cv2.medianBlur(u, 5), 1.0), g).astype(np.float32)
    x0, y1 = X - m - E0, Y + 250 + m - N0
    return lambda x, y: cv2.remap(g, ((x - x0) / .5 - .5).astype(np.float32), ((y1 - y) / .5 - .5).astype(np.float32), cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)

RX = np.float32([.45, .55, .64])                                                            # 撮影車の写真の、日なたと日かげの差（対数、青緑赤）
def zf(i):
    """写真 i に写っている面の高さ: ふつうは道の面（橋の床をふくむ）。橋の下を通る写真は、下の地面"""
    c = G.setdefault('zf', {})
    if i not in c: C = G['P']['C'][i]; t, l = (float(f(np.array([[C[0]]]), np.array([[C[1]]]))[0, 0]) for f in (G['z'], G['zl'])); c[i] = G['zl'] if t - l > 1.2 and C[2] < (t + l) / 2 + HX else G['z']
    return c[i]

def ondeck(i):
    """写真 i が橋の上から写した物か"""
    q = [float(f(np.array([[G['P']['C'][i][0]]]), np.array([[G['P']['C'][i][1]]]))[0, 0]) for f in (G['z'], G['zl'])]; return q[0] - q[1] > 1.2 and zf(i) is G['z']

def shade_at(t):
    """その時刻の、地面の影の深さ（RL の格子）。太陽が低いときは None"""
    az, el = sun.at(t); k = (round(az), round(el)); c = G.setdefault('sh', {})
    if el < 6: return None
    if k not in c:
        S = G['S']; a = S['crop'](sun.shadow(S['top'], S['g'], az, el, .5)); b = S['crop'](sun.shadow(S['tb'], S['g'], az, el, .5))
        if len(c) > 5: c.clear()
        c[k] = (np.maximum(a, -9), np.maximum(b, -9), az, el)
    return c[k]

def utc(t, kind):
    """撮った時刻（UTC）。OSM の人の写真だけは、現地の時刻（夏は 2 時間進んでいる）で書かれている"""
    if kind != 'osm': return t
    import datetime as D; return (D.datetime.fromisoformat(t[:19]) - D.timedelta(hours=2)).isoformat()

def own_shadow(C, R, XX, YY, az, el):
    """撮影車そのものの影の範囲"""
    f = R[:2, 1] / max(np.linalg.norm(R[:2, 1]), 1e-6); q = np.array([f[1], -f[0]]); d = -np.array([math.sin(math.radians(az)), math.cos(math.radians(az))]); te = math.tan(math.radians(el)); c = np.array([f * a + q * b for a, b in ((2.5, 1.05), (2.5, -1.05), (-1.6, -1.05), (-1.6, 1.05))]); P_ = np.vstack([c, c + d * 1.6 / te]).astype(np.float32); x0, y1 = XX[0, 0], YY[0, 0]; px = lambda p: np.round(np.stack([(C[0] + p[:, 0] - x0) / RL, (y1 - C[1] - p[:, 1]) / RL], 1) * 16).astype(np.int32); m = np.zeros(XX.shape, np.uint8)
    cv2.fillPoly(m, [px(cv2.convexHull(P_)[:, 0])], 1, shift=4); L = px(np.array([[0, 0], d * 2.5 / te])); cv2.line(m, tuple(int(v) for v in L[0]), tuple(int(v) for v in L[1]), 1, 3, shift=4); return m > 0

def one_low(i):
    """1 枚の写真 → 25 cm の地面の絵と有効範囲"""
    P, z, sc, img = G['P'], zf(i), G['sc'], G['img']; C = P['C'][i].copy(); R = P['R'][i]; X = P['kind'][i] == 'X'; s_ = float(P['s'][i]); rad = (17.0 if ondeck(i) else 13.0) if X else 12.0 if s_ < .17 else 9.5; h = HX if X else G['h'].get(i, 1.88); C[2] = float(z(np.array([[C[0]]]), np.array([[C[1]]]))[0, 0]) + h; pid = P['ids'][i]; sd = img.get(pid, 'sd'); sg = cv2.imread(f"{PL.SEG}/{pid[:2]}/{pid}.png", cv2.IMREAD_UNCHANGED)
    if sd is None or sg is None: return None
    n = int(2 * rad / RL); x0 = round((C[0] - rad) / RL) * RL; y1 = round((C[1] + rad) / RL) * RL; k = 3; a = cv2.resize(ipm(C, R, sd[0], x0, y1, n * k, n * k, RL / k, z, 6), (n, n), interpolation=cv2.INTER_AREA)
    full = np.full((PL.SEG_W // 2, PL.SEG_W), 13, np.uint8); full[PL.SEG_Y0:PL.SEG_Y0 + PL.SEG_H] = sg; bg = BG.copy(); bg[[2, 3]] = .50 if X else .32; b = np.maximum(bg[full],        # 赤い歩道は、写真の見分けで「壁」とまちがわれやすい。建物の形からは地面と分かるので、弱めて使う
        cv2.dilate(PL.self_mask(P['kind'][i], m=img.meta(pid)), np.ones((9, 9), np.uint8))); b = cv2.dilate((b * 255).astype(np.uint8), np.ones((5, 5), np.uint8)); lb = ipm(C, R, full, x0, y1, n, n, RL, z, 6, cv2.INTER_NEAREST); bad = ipm(C, R, b, x0, y1, n, n, RL, z, 6).astype(np.float32) / 255
    gx = x0 + (np.arange(n) + .5) * RL; gy = y1 - (np.arange(n) + .5) * RL; XX, YY = np.meshgrid(gx, gy); r = np.hypot(XX - C[0], YY - C[1]); s = 2; Q = np.stack([XX[::s, ::s], YY[::s, ::s], z(XX[::s, ::s], YY[::s, ::s]) + .1], -1).reshape(-1, 3); vis = ~sc.blocked(Q, np.broadcast_to(C, Q.shape), eps=.05); vis = cv2.resize(vis.reshape(XX[::s, ::s].shape).astype(np.float32), (n, n), interpolation=cv2.INTER_LINEAR)
    ZZ = z(XX, YY); ok = (r < rad) * vis * np.clip(1.25 - bad * 1.6, 0, 1); ok[ok < .4] = 0; ok[(np.abs(ZZ - C[2] + h) > .9 + .14 * r) | (G['z'](XX, YY) - ZZ > 1.)] = 0; ok[NRR.streaks(C, G['TH'], x0, y1, n, RL, rad, h) > 0] = 0; bn = ST.burnt(a); ok[bn] *= .6; bw = ((lb == 2) | (lb == 3)) & (vis > .5); lb = np.where(bw, 1, lb).astype(lb.dtype); sh = None; t = G['img'].meta(pid)['t']; q = shade_at(utc(t, P['kind'][i])) if (X or NEAR) and 'S' in G else None; own = None
    if q is not None:
        cr = lambda a: cv2.warpAffine(a, np.float32([[1, 0, -round((x0 - (G['X'] - MG - E0)) / RL)], [0, 1, -round(((G['Y'] + 250 + MG - N0) - y1) / RL)]]), (n, n), flags=0, borderValue=0).astype(np.float16); sh = (cr(q[0]), cr(q[1])); own = own_shadow(C, R, XX, YY, q[2], q[3]); ok[own] = 0 if X else ok[own]
    return dict(i=i, k=str(P['kind'][i]), x0=x0, y1=y1, n=n, a=a, bw=bw.astype(np.float16), ok=ok.astype(np.float16), r=r.astype(np.float16), C=C, lb=lb, rad=rad, X=X, sh=sh, t=t[:13], own=own, burn=bn, s=s_, sp=pose_prior(pid, X, s_))

SP0 = np.float32([.12, .12, .007, .07, .010, .010])                                        # 直しの大きさの目安（m, m, rad, m, rad, rad）。ふつうは pose_prior() で、写真ごとの確かさから決める
def pose_prior(pid, X, s):
    """写真の位置・向きの確かさ（final.json の us: m, m, m, 度, 度, 度）から、路面の模様に合わせて動かしてよい大きさを決める。位置を直した写真は、航空写真（古い標示）よりずっと正しいので、少ししか動かさない"""
    if 'us' not in G: G['us'] = {k: v['us'] for k, v in json.load(open(OUT + '/pose/final.json')).items() if 'us' in v}
    u = G['us'].get(pid)
    if u is None: return SP0
    r = math.pi / 180 * 1.5; a = float(np.clip(max(u[0], u[1]), .04, .20)); a = min(a, .09) if X else max(a, min(s, .3) * .8); t = float(np.clip(max(u[4], u[5]) * r, .003, .010)); return np.float32([a, a, np.clip(u[3] * r, .0015, .010), .05, t, t])
hpass = lambda L, w, s: nblur(L.mean(-1), w + 1e-4, s)[0] - nblur(L.mean(-1), w + 1e-4, max(8., s * 5))[0]
def register(v, refs, sch=(3., 1.6, .8)):
    """地面の模様が見本（航空写真やほかの写真）と合うように、1 枚の写真の位置・向き・高さを少しだけ直す。refs: [(絵, 重み)]（この写真の範囲に切ったもの）"""
    SP = v.get('sp', SP0); n = v['n']; u = v['x0'] + (np.arange(n) + .5) * RL - v['C'][0]; w = v['y1'] - (np.arange(n) + .5) * RL - v['C'][1]; B = basis(*np.meshgrid(u, w)); ix, iy = np.meshgrid(np.arange(n, dtype=np.float32), np.arange(n, dtype=np.float32)); p = v.get('p', np.zeros(6, np.float32)).copy(); L0, o0 = v['L0'], v['ok0'].astype(np.float32); near = np.clip(1.35 - (v['r'].astype(np.float32) / 9) ** 2 * .5, 0, 1)
    for s in sch:
        I = hpass(L0, o0, s); T = [(hpass(t, q, s), q) for t, q in refs]; sg = .06 + .03 * (s < 1)
        for _ in range(4):
            d = B @ p; mx, my = ix + d[..., 0] / RL, iy - d[..., 1] / RL; W_ = lambda a: cv2.remap(a, mx, my, cv2.INTER_LINEAR, borderValue=0); Iw, ow = W_(I), W_(o0) * near; gI = np.gradient(Iw); A = np.diag(1 / SP ** 2).astype(np.float64); b = -p / SP ** 2 + 0.
            for t, q in T:
                e = t - Iw; g = np.gradient(t); gy, gx = (g[0] + gI[0]) * -.5 / RL, (g[1] + gI[1]) * .5 / RL; k = q * ow / (1 + (e / (2.5 * sg)) ** 2) ** 2 * .10 / s ** 2 / sg ** 2; m = k > 1e-3; J = B[..., 0, :][m] * gx[m][:, None] + B[..., 1, :][m] * gy[m][:, None]; A += J.T @ (J * k[m][:, None]); b += J.T @ (e[m] * k[m])
            dp = np.linalg.solve(A, b); p = np.clip(p + dp, -3 * SP, 3 * SP).astype(np.float32)
            if np.abs(dp / SP).max() < .02: break
    v['p'] = p; d = B @ p; mx, my = ix + d[..., 0] / RL, iy - d[..., 1] / RL; v['L'] = cv2.remap(L0, mx, my, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE); v['ok'] = cv2.remap(o0, mx, my, cv2.INTER_LINEAR, borderValue=0).astype(np.float16); v['bw'] = cv2.remap(v['bw0'].astype(np.float32), mx, my, cv2.INTER_LINEAR, borderValue=0).astype(np.float16); return p

def unshade(v, rho):
    """360° 写真 1 枚の影を消す。影の濃さは、計算した影と絵の明るさから"""
    dt, db = v['sh'][0].astype(np.float32), v['sh'][1].astype(np.float32); ok = v['ok'].astype(np.float32); L = v['L']; Y_ = L.mean(-1); lit = ok * (dt < -.8); shd = ok * (dt > .8); A, wA = nblur(L, lit, 2 / RL); Sh, wS = nblur(L, shd, 2 / RL); rm = float(rho.mean()); AY, SY = A.mean(-1), Sh.mean(-1); my = float(np.median(Y_[lit > .5])) if (lit > .5).sum() > 60 else float(np.median(Y_[shd > .5])) + rm if (shd > .5).sum() > 60 else float(np.median(Y_)); SY = np.where(wS > .03, SY, AY - rm); AY = np.where(wA > .03, AY, np.where(wS > .03, SY + rm, my)); gap = np.maximum(AY - SY, .25); al = np.clip((AY - Y_) / gap, 0, 1); hard = np.clip(dt / .7 + .5, 0, 1); band = np.clip(1.8 - np.abs(dt), 0, 1); veg = np.clip((dt - np.maximum(db, 0)) / .5, 0, 1) * (dt > -.3); u = np.maximum(band, veg); m = hard * (1 - u) + al * u; m = np.where(dt < -2., 0, m); v.update(m=m, u=u, hard=hard, AY=AY, gap=gap, rho=rho, dt=dt); v['L'] = L + m[..., None] * rho; v['ok'] = (ok * (1 - .25 * band)).astype(np.float16)

def init(X, Y):
    B, W, C = FR.charts_of(X, Y); G.update(P=F.poses(), z=dtm(X, Y), zl=dtm(X, Y, top=False), zf={}, TH=NRR.things(X, Y), sc=F.Scene(B, X, Y, m=30), img=F.Images(nsd=6, nhd=2), X=X, Y=Y); P = G['P']; M = PL.panos(); c = P['C']; k = np.nonzero((np.abs(c[:, 0] + E0 - X - 125) < 185) & (np.abs(c[:, 1] + N0 - Y - 125) < 185) & (P['kind'] != 'X') & P['use'])[0]; h = c[k, 2] - G['z'](c[k, 0][None], c[k, 1][None])[0] if len(k) else np.zeros(0); col = np.array([str(M['M'][M['idx'][P['ids'][i]]]['col']) for i in k]); G['h'] = {i: float(np.clip(np.median(h[col == col[j]]), 1.4, 2.6)) for j, i in enumerate(k)}; slim()

def ground_img(pid):
    """地面用の写真: 手元に大きい写真があれば縮めて読む。なければ小さい写真"""
    c = G.setdefault('gi', {})
    if pid not in c:
        m = G['img'].meta(pid); f = PL.ppath(m, 'hd'); f = f if os.path.exists(f) and os.path.getsize(f) > 0 else PL.ppath(m, 'sd'); im = cv2.imread(f, (cv2.IMREAD_REDUCED_COLOR_4 if m['cam'] == 'X' else cv2.IMREAD_REDUCED_COLOR_2) if '/hd/' in f else cv2.IMREAD_COLOR); L = [im]
        while L[-1].shape[1] > 900: L.append(cv2.pyrDown(L[-1]))
        c.clear(); c[pid] = L
    return c[pid]

def hd_piece(a):
    """選ばれた範囲だけを、大きい写真から本番の細かさで作る"""
    i, C, x0, y1, m, n, gain, pv = a; P, z, img = G['P'], zf(i), G['img']; L = ground_img(P['ids'][i]); R = P['R'][i]
    gx = x0 + (np.arange(n) + .5) * RH; gy = y1 - (np.arange(m) + .5) * RH; r = np.hypot(gx[None] - C[0], gy[:, None] - C[1]); W0 = L[0].shape[1]; dens = W0 / (2 * np.pi) * (C[2] - float(z(np.array([[C[0]]]), np.array([[C[1]]]))[0, 0])) / np.maximum(r * r + 6, 1) * RH; lev = np.clip(np.log2(np.maximum(dens, 1e-3)) + .2, 0, len(L) - 1); l0, l1 = int(lev.min()), int(math.ceil(lev.max())); acc = np.zeros((m, n, 3), np.float32); wa = np.zeros((m, n), np.float32)
    for l in range(l0, l1 + 1):
        w = np.clip(1 - np.abs(lev - l), 0, 1).astype(np.float32)
        if w.max() > 0: acc += ipm(C, R, L[l], x0, y1, n, m, RH, z, 16, p=pv).astype(np.float32) * w[..., None]; wa += w
    x = np.log(acc / np.maximum(wa, 1e-3)[..., None] + 6).astype(np.float32); t = img.meta(P['ids'][i])['t']; x, _ = MD.mend(x, sun.at(utc(t, P['kind'][i]))[0], (C[0] - x0) / RH - .5, (y1 - C[1]) / RH - .5, RH)
    return np.clip(np.exp(x + gain) - 6, 0, 255).astype(np.uint8)

# ---------------------------------------------------------------- 航空写真
def intensity(X, Y):
    """レーザーの反射の強さ（RL の格子、0〜255）。点のない所はまわりから埋める。戻り値: 強さ、点の多さ"""
    x0, y1 = X - MG, Y + 250 + MG; I = np.zeros((N, N), np.float32); W = np.zeros((N, N), np.float32)
    for kx in range(int(x0 // 1000), int((x0 + N * RL - .01) // 1000) + 1):
        for ky in range(int((y1 - N * RL) // 1000), int((y1 - .01) // 1000) + 1):
            f = f'{RAS}/{kx}_{ky + 1}_int.png'
            if not os.path.exists(f): continue
            t = _int_tile(f); c0, r0 = int(round((x0 - kx * 1000) / RL)), int(round(((ky + 1) * 1000 - y1) / RL)); a0, a1, b0, b1 = max(0, -c0), min(N, 4000 - c0), max(0, -r0), min(N, 4000 - r0); I[b0:b1, a0:a1] = t[r0 + b0:r0 + b1, c0 + a0:c0 + a1, 0]; W[b0:b1, a0:a1] = t[r0 + b0:r0 + b1, c0 + a0:c0 + a1, 1] / 40.
    if W.max() <= 0: return None, None
    # 点が十分にある所は細かく、少ない所（木の下）は広くならす。飛び抜けた値は先に抑える
    a, wa = nblur(I, W + 1e-6, 5.); I = np.clip(I, a - 60, a + 60); f, wf = nblur(I, W + 1e-6, 1.1); m, wm = nblur(I, W + 1e-6, 2.6); g, wg = nblur(I, W + 1e-6, 6.); u = np.clip(wf / .5, 0, 1); v = np.clip(wm / .12, 0, 1); o = f * u + (m * v + g * (1 - v)) * (1 - u); o = np.where(wg > .003, o, 0).astype(np.float32)
    if (o == 0).any(): o = F.pushpull(o[..., None].repeat(3, 2), (o > 0).astype(np.float32))[..., 0]
    q = cv2.bilateralFilter(o, 0, 22, 1.6); return o * u + q * (1 - u), wg
_it = {}
def _int_tile(f):
    if f not in _it:
        if len(_it) > 3: _it.clear()
        _it[f] = cv2.imread(f, cv2.IMREAD_UNCHANGED)
    return _it[f]

PRIOR = sun.SD + '/ground_prior.json'; XRHO = sun.SD + '/xrho.json'
def prior(I):
    """レーザーの反射の強さ → 街全体で平均した地面の色（対数）。まわりに見本のない所で使う"""
    if 'pr' not in G: G['pr'] = json.load(open(PRIOR)) if os.path.exists(PRIOR) else dict(I=[0, 255], L=[[4.74, 4.8, 4.82]] * 2)
    q = G['pr']; return np.stack([np.interp(I, q['I'], np.float64(q['L'])[:, j]) for j in range(3)], -1).astype(np.float32)

def table(cells):
    import civil as CV, shapely, shapely.geometry as sg
    I, L = [], []
    for X, Y in cells:
        In, _ = intensity(X, Y); B, _, _ = FR.charts_of(X, Y); S = geometry(X, Y, B); p, h = aerial('pcrs', X, Y, S), aerial('hr', X, Y, S); bx = sg.box(X - MG, Y - MG, X + 250 + MG, Y + 250 + MG); wat = CV.fill_poly(shapely.union_all([q.intersection(bx) for q in CV.waters() if q.intersects(bx)]).buffer(3), X - MG, Y + 250 + MG, RL, N, N) > 0
        k = np.nonzero(((p['base'] > 0) & (h['base'] > 0) & (h['near'] < .3) & (p['m'] < .1) & (h['m'] < .2) & (S['hv'] < .5) & ~wat).ravel())[0][::13]; I.append(In.ravel()[k]); L.append(gb(p['Lc'], 2).reshape(-1, 3)[k]); print(X, Y, len(k), flush=True)
    I, L = np.concatenate(I), np.concatenate(L); ks = np.arange(45, 246, 20); out = []; kk = []
    for c in ks:
        q = np.abs(I - c) < 12
        if q.sum() > 150: kk.append(int(c)); out.append(np.median(L[q], 0).round(3).tolist()); print(c, q.sum(), (np.exp(out[-1]) - 6).round())
    json.dump(dict(I=kk, L=out), open(PRIOR, 'w'))

CK = {'X': 1.0, 'Max': .62}                                                                  # カメラごとの、色の濃さの出方の直し
def pave_chroma(V, cl, ft):
    """舗装の色み: 同じ写真の中で、車道とくらべた色の差（赤い歩道、色つきの車線など）を集める。
    戻り値: 差 (N, N, 3)、確かさ 0〜1。写っていない歩道は、同じ種類のまわりから広げる"""
    U = []
    for v in V:
        L = v['L']; c = L - L.mean(-1, keepdims=True); ok = v['ok'].astype(np.float32); r = v['r'].astype(np.float32); m = (ok > .6) & (v['lb'] == 0) & (r < 7.5)
        if m.sum() < 50: continue
        q = ok * np.isin(v['lb'], (0, 1, 9)) / (1 + (r / 6) ** 2) ** 2 * (1.3 if v['X'] else .8); q = q * (.35 if v['t'][:4] < '2022' else 1.) * (1 - .6 * v['m'].astype(np.float32) if 'm' in v else 1.); ref = np.median(c[m], 0)
        if 'm' in v:                                                                         # 日なたと日かげは、それぞれの車道の色とくらべる（影を直した残りの青み・黄みを、舗装の色と取りちがえない）
            z = v['m'].astype(np.float32); a, b = m & (z < .3), m & (z > .7); na, nb = a.sum() > 40, b.sum() > 40; ra = np.median(c[a], 0) if na else ref; rb = np.median(c[b], 0) if nb else ref; ref = ra * (1 - z[..., None]) + rb * z[..., None]; q = q * ((1. if na else .2) * (1 - z) + (1. if nb else .2) * z)
        U.append((v, (c - ref) * CK.get(v['k'], .8), q))
    mu = None
    for it in range(3):
        s = np.zeros((N, N, 3), np.float32); w = np.zeros((N, N), np.float32)
        for v, c, q in U:
            q = q[v['sl']]; a = c[v['sl']]
            if mu is not None: q = q / (1 + (np.abs(a - mu[v['sg']]).max(-1) / .10) ** 2) ** 2
            s[v['sg']] += a * q[..., None]; w[v['sg']] += q
        mu = s / np.maximum(w, 1e-4)[..., None]
    k = np.clip(w * 1.4, 0, 1); mu = nblur(mu, k + 1e-5, 1.5)[0]; k = gb(k, 1.); o = np.zeros_like(mu); f = np.zeros_like(k)
    for t in (1, 2, 3):
        m = ((cl == t) & ~ft).astype(np.float32); a = mu * (k * m)[..., None]; b = k * m; g = .02 * b; e = .02 * a; h = 0.
        for sg_, u, c_ in ((3, 1., 1.), (12, .15, 1.), (32, .04, .9), (70, .01, .7)): A_, B_ = gb(a, sg_), gb(b, sg_); e = e + A_ * u; g = g + B_ * u; h = np.maximum(h, c_ * np.clip(B_ / np.maximum(gb(m, sg_), .02) * 4., 0, 1))            # 近いほど強く、遠くまで
        z = e / np.maximum(g, 1e-6)[..., None]; p_ = k[..., None]; m_ = m > 0; o[m_] = (mu * p_ + z * (1 - p_))[m_]; f[m_] = np.maximum(k, h)[m_]
    return o, f

def recolor(im, cl, f, T_, k):
    """最後の色合わせ: 路面の種類ごとに、0.5 m より大きな色みを目標 T_ に寄せる（明るさと細かい模様は変えない）。k: 確かさ"""
    n = cl.shape[0]; sm = cv2.resize(im, (n, n), interpolation=cv2.INTER_AREA).astype(np.float32); lo = np.log(sm + 6); c = lo - lo.mean(-1, keepdims=True); d = np.zeros_like(c); ok = ~f & (sm.max(-1) > 3)
    for t in (1, 2):
        m = (cl == t) & ok
        if m.sum() < 20: continue
        a = nblur(c, m.astype(np.float32) + 1e-6, 2.)[0]; d[m] = (T_ - a)[m]
    d = np.sign(d) * np.maximum(np.abs(d) - .015, 0); d = np.clip(d, -.35, .35) * k[..., None]; w = ((cl == 1) | (cl == 2)) & ok; d = np.where(w[..., None], d, nblur(d, w.astype(np.float32) + 1e-6, 1.5)[0]); H = im.shape[0]; s = n / H; o = im.copy()
    for e0 in range(0, H, 512):
        e1 = min(H, e0 + 512); u = cv2.warpAffine(d, np.float32([[s, 0, .5 * s - .5], [0, s, (e0 + .5) * s - .5]]), (H, e1 - e0), flags=17, borderMode=cv2.BORDER_REPLICATE); z = im[e0:e1].astype(np.float32); o[e0:e1] = np.where(z.max(-1, keepdims=True) > 0, np.clip((z + 6) * np.exp(u) - 6, 0, 255), 0).astype(np.uint8)
    return o

def tuck(im, f):
    """壁の足もと: 外形の画素のぎざぎざや黒いふちが見えないよう、外の地面を建物の内側へ 1.5 m のばす"""
    hf = NH // 2; h = cv2.resize(im, (hf, hf), interpolation=cv2.INTER_AREA); F_ = cv2.dilate(cv2.resize(f.astype(np.uint8), (hf, hf), interpolation=cv2.INTER_NEAREST), np.ones((3, 3), np.uint8)); F_ |= (h.max(-1) < 4).astype(np.uint8); w = (F_ == 0).astype(np.float32)
    if w.sum() < 100: return im
    d, lb = cv2.distanceTransformWithLabels(F_, cv2.DIST_L2, 5, labelType=cv2.DIST_LABEL_PIXEL); s = nblur(h.astype(np.float32), w + 1e-6, 2.)[0]; T_ = np.zeros((lb.max() + 1, 3), np.float32); k = w > 0; T_[lb[k]] = s[k]; g = T_[lb]; g = cv2.GaussianBlur(np.where(k[..., None], h.astype(np.float32), g), (0, 0), 1.); a = np.where(k, 0., np.clip((d * 250 / hf - .9) / .6, 0, 1)).astype(np.float32); g = g * (1 - a[..., None]) + h * a[..., None]; o = im.copy(); e_ = cv2.GaussianBlur(F_.astype(np.float32), (0, 0), .6)
    for e0 in range(0, NH, 512):
        e1 = min(NH, e0 + 512); up = lambda q: cv2.warpAffine(q.astype(np.float32), np.float32([[.5, 0, -.25], [0, .5, (e0 + .5) * .5 - .5]]), (NH, e1 - e0), flags=17, borderMode=cv2.BORDER_REPLICATE); m = np.clip(up(e_) * 2., 0, 1)[..., None]; o[e0:e1] = np.clip(im[e0:e1] * (1 - m) + up(g) * m, 0, 255)
    return o

def spread(R, w, I):
    """見えている所の大きな濃淡 R（確かさ w）を、見えない所へ広げる。反射の強さ I が近い所どうしの色を使う（車道は車道の色、芝は芝の色になる）"""
    K = np.linspace(I.min() * .5 + np.percentile(I, 1) * .5, np.percentile(I, 99), 11, dtype=np.float32); st = float(K[1] - K[0]); sg = max(st * .75, 6.); acc = np.zeros(R.shape, np.float32); nrm = np.zeros(I.shape, np.float32); S = 2; dn = lambda a: cv2.resize(a, (N // S, N // S), interpolation=cv2.INTER_AREA); R2, I2 = dn(R), dn(I); w2 = dn(w)
    x = np.clip((I - K[0]) / st, 0, len(K) - 1.001); pr = prior(I2); ww = gb(w2, 60 / RL / S) + 1e-6; pr = pr + (gb((R2 - pr) * w2[..., None], 60 / RL / S).mean(-1) / ww * np.clip(ww * 8, 0, 1))[..., None]
    for k, c in enumerate(K):
        t = np.clip(1 - np.abs(x - k), 0, 1)
        if t.max() <= 0: continue
        wk = (w2 * np.exp(-.5 * ((I2 - c) / sg) ** 2)).astype(np.float32); m = R2 * wk[..., None]; a = pr * PW; b = np.full(I2.shape, PW, np.float32)
        for s, q in ((1.5, 1.), (5, .12), (15, .02), (45, .003), (110, .0004)): a += gb(m, s / RL / S) * q; b += gb(wk, s / RL / S) * q
        v = cv2.resize(a / b[..., None], (N, N), interpolation=cv2.INTER_LINEAR); acc += v * t[..., None]; nrm += t
    return acc / np.maximum(nrm, 1e-6)[..., None]

def geometry(X, Y, B):
    """RL の格子での建物・木・影の計算の材料"""
    m = 60; g, b, v, br = sun.surfaces(X, Y, m); ob = lambda a: np.where(a - g > 1.2, a, -99.).astype(np.float32); top = np.maximum(ob(b), ob(v)); c = int((m - MG) / .5); cr = lambda a: cv2.resize(a[c:-c, c:-c], (N, N), interpolation=cv2.INTER_LINEAR); hb = np.maximum(b - g, 0); hv = np.maximum(v - g, 0)
    gx, gy = np.meshgrid(X - MG - E0 + (np.arange(N) + .5) * RL, Y + 250 + MG - N0 - (np.arange(N) + .5) * RL); dk = dtm(X, Y)(gx, gy) - dtm(X, Y, top=False)(gx, gy) > 1.2; dc = None      # 橋の床。20 cm の航空写真は、高い橋の床が数 m ずれて写るので、床には使わない
    if dk.any(): import civil as CV; dc = CV.deck_class(gx + E0, gy + N0); dk |= dc > 0
    ft = PK.foot_mask(X - MG, Y - MG, X + 250 + MG, Y + 250 + MG, RL, B); return dict(deck=dk if dk.any() else None, dc=dc, g=g, b=b, v=v, top=top, tb=ob(b), crop=cr, hb=cr(hb), hv=cr(np.where(hv > 60, 0, hv)), ft=ft, gone=gone_(X, Y), wet=wet_(X, Y, cr(np.where(br - g > 1.2, 1., 0.).astype(np.float32)) if br is not None else None))

def wet_(X, Y, br=None):
    """川・運河・池の水面（岸から 2 m までもふくむ。橋の上はのぞく）。水の緑色が、岸の木の下の道の色ににじみ込まないように、地面の色の見本から外す"""
    import civil as CV, shapely, shapely.geometry as sg
    bx = sg.box(X - MG - 3, Y - MG - 3, X + 253 + MG, Y + 253 + MG); q = [w.intersection(bx) for w in CV.waters() if w.intersects(bx)]
    if not q: return None
    m = CV.fill_poly(shapely.union_all(q).buffer(2.), X - MG, Y + 250 + MG, RL, N, N) > 0; return m if br is None else m & (cv2.dilate(br, np.ones((9, 9), np.uint8)) < .5)

def gone_(X, Y):
    """取りこわされた建物の番号の図（なければ None）"""
    import newer as NW, civil as CV; P_ = NW.gone(X, Y, MG)
    if not P_: return None
    M = np.zeros((N, N), np.uint8)
    for k, q in enumerate(P_[:250]): CV.fill_poly(q.buffer(.6), X - MG, Y + 250 + MG, RL, N, N, k + 1, M)
    return M

def aerial(kind, X, Y, S, ref=None):
    """航空写真 1 種類。L: 対数の絵、Lc: 影を直した絵、m: 影の濃さ、can: 木、near: 建物のそば、細かい計算用の A, S, rho, d。ref: 新しい航空写真（影の見分けの助け）"""
    a = PK.ortho_tile(X - MG, Y - MG, X + 250 + MG, Y + 250 + MG, N, kind); have = (a.max(-1) > 0).astype(np.float32); L = np.log(a.astype(np.float32) + 6)
    if kind == 'hr': L = h2p(L)
    if kind == 'hr' and FS.near(X, Y): have[FS.mask(X, Y, MG, RL, N)] = 0                        # 音楽祭のテントが写っている所は、ふだんの公園が写った古い写真だけを使う
    if S.get('gone') is not None:                                                          # 取りこわされた建物の屋根（赤いかわら）は、地面の色に使わない
        for k in range(1, int(S['gone'].max()) + 1):
            q = (S['gone'] == k) & (have > 0)
            if q.sum() > 12 and np.median(np.log((a[..., 2][q] + 6.) / (a[..., 0][q] + 6.))) > .30: have[q] = 0
    az, el, D = sun.best(kind, X, Y); dt = S['crop'](sun.shadow(S['top'], S['g'], az, el, .5)); db = S['crop'](sun.shadow(S['tb'], S['g'], az, el, .5)); dt, db = np.maximum(dt, -9), np.maximum(db, -9)
    cv = S['hv']; ex = (2 * a[..., 1].astype(np.float32) - a[..., 0] - a[..., 2]); gr = gb((ex > 14).astype(np.float32), 1.5) > .5; can = cv2.dilate((cv > 1.8).astype(np.uint8), np.ones((5, 5), np.uint8)) > 0; can |= gr & (cv2.dilate((cv > 1.5).astype(np.uint8), cv2.getStructuringElement(2, (17, 17))) > 0)
    ft = S['ft'] > 0; fe = cv2.dilate(S['ft'], cv2.getStructuringElement(2, (9, 9))) > 0; rb = 3.0 if kind == 'hr' else .5; hn = cv2.dilate(S['hb'], cv2.getStructuringElement(2, (int(2 * rb / RL) | 1,) * 2)); near = np.clip((hn - 2.5) / 3, 0, 1) if kind == 'hr' else fe.astype(np.float32)
    if kind == 'hr':                                                                       # 高い建物ほど、かたむいて写る幅が広い（高さの 1/3 くらい）
        for H_ in (10.5, 14, 18, 24):
            if (S['hb'] > H_).any(): near = np.maximum(near, cv2.dilate((S['hb'] > H_).astype(np.float32), cv2.getStructuringElement(2, (int(2 * H_ * .33 / RL) | 1,) * 2)) * .95)
    base = have * ~can * ~fe; Y_ = L.mean(-1); base = base if S.get('wet') is None else base * ~S['wet']
    hy = None
    if ref is not None:                                                                    # いまはもう無い木や建物の影: 新しい写真で日なたなのに、古い写真だけがずっと暗い所
        rb_ = ref['base'] * (ref['m'] < .1) * (ref['near'] < .5); e = nblur(Y_, base + 1e-4, .5 / RL)[0] - nblur(ref['L'].mean(-1), rb_ + 1e-4, .5 / RL)[0]; ok = (base > 0) & (rb_ > 0) & (dt < .3); vf = cv2.dilate((cv > 1.8).astype(np.uint8), cv2.getStructuringElement(2, (int(16 / RL) | 1,) * 2)) == 0; q = e[ok & vf & (dt < -1.8)]; q = q if len(q) > 3000 else e[ok & (dt < -1.8)]
        if len(q) > 1500:
            e0 = np.median(q); e0 = np.median(q[np.abs(q - e0) < .25]); dk = (ok & (e < e0 - .27)).astype(np.uint8); dk = cv2.morphologyEx(dk, cv2.MORPH_OPEN, cv2.getStructuringElement(2, (5, 5))); n_, lb_, s_, _ = cv2.connectedComponentsWithStats(dk, connectivity=8); g_ = s_[:, 4] * RL * RL > 3; g_[0] = False; dk = g_[lb_]; S['dark'] = dk; dt = np.where(cv2.dilate(dk.astype(np.uint8), np.ones((3, 3), np.uint8)) > 0, np.maximum(dt, 1.5), dt); hy = nblur(ref['L'].mean(-1), rb_, 2 / RL); hy = (hy[0] + e0, hy[1])
    lit = base * (dt < -.8); shd = base * (dt > .8); A, wA = nblur(L, lit, 3 / RL); Sh, wS = nblur(L, shd, 3 / RL); w = np.minimum(wA, wS); w = np.where(w > .04, w, 0); r0 = np.float32(D['ratio'] if D.get('ratio') else [.5, .62, .62]); r0 = h2p(np.full((1, 1, 3), 4.8, np.float32))[0, 0] - h2p(np.full((1, 1, 3), 4.8, np.float32) - r0)[0, 0] if kind == 'hr' else r0
    rho = (gb((A - Sh) * w[..., None], 12 / RL) + r0 * .004) / (gb(w, 12 / RL) + .004)[..., None]; rho = np.clip(rho, .1, 1.4); sup = np.clip((w - .04) / .08, 0, 1)
    # 影のふち: 絵の明るさから、影の濃さを読む
    AY, SY = A.mean(-1), Sh.mean(-1); SY = np.where(wS > .03, SY, AY - rho.mean(-1)); AY = np.where(wA > .03, AY, SY + rho.mean(-1)); AY = AY if hy is None else np.where(hy[1] > .10, np.maximum(AY, np.minimum(hy[0] - .10, SY + 1.1)), AY); gap = np.maximum(AY - SY, .2); al = np.clip((AY - Y_) / gap, 0, 1); hard = np.clip(dt / .7 + .5, 0, 1); band = np.clip(1.6 - np.abs(dt), 0, 1); veg = np.clip((dt - np.maximum(db, 0)) / .5, 0, 1) * (dt > -.3); u = np.maximum(band, veg); m = hard * (1 - u) + al * u; m = np.where(dt < -1.8, 0, m) * have
    # 日かげの中で、まわりの日かげの地面と同じ明るさ・同じ色で、ざらつきもない所 = まちがいなく地面が写っている
    Ls = cv2.blur(L, (3, 3)); tx = cv2.blur(np.abs(L - Ls).max(-1), (5, 5)); calm = (shd > 0) & (dt > .5) & (np.abs(Ls - Sh).max(-1) < .17) & (tx < .07) & (wS > .04)
    Lc = L + m[..., None] * rho; return dict(a=a, L=L, Lc=Lc, m=m, calm=calm, can=can, near=near, fe=fe, have=have, AY=AY, gap=gap, rho=rho, dt=dt, u=u, hard=hard, base=base, grn=gr, vs=gb((veg * (dt > db)).astype(np.float32), 2.))

def calib(cells):
    """2 種類の航空写真の色の対応を、両方で日なたの地面から求める（街全体で 1 組）。a, b は物の見分けの網を習わせたときの式なので変えない"""
    import cars as CS
    q0 = CAL.pop('Q', None); ab = CAL['a'], CAL['b']; U = []; V = []; rng = np.random.default_rng(0)
    for X, Y in cells:
        CAL.update(a=[1., 1., 1.], b=[0., 0., 0.]); B, _, _ = FR.charts_of(X, Y); S = geometry(X, Y, B); p, h = aerial('pcrs', X, Y, S), aerial('hr', X, Y, S); CAL.update(a=ab[0], b=ab[1]); k = ((p['base'] * h['base'] * (p['dt'] < -1) * (h['dt'] < -1) * (h['near'] < .1)) > 0) & (CS.mask('pcrs', X, Y, p, S) < .2) & (CS.mask('hr', X, Y, h, S) < .2); f = lambda q: nblur(q['L'], k.astype(np.float32) + 1e-4, 2.)[0][k]; u, v = f(h), f(p); i = rng.choice(len(u), min(len(u), 2500), replace=False); U.append(u[i]); V.append(v[i])
    U, V = np.concatenate(U), np.concatenate(V); m = U.mean(1, keepdims=True); A = np.hstack([np.ones((len(U), 1)), U, (m - 4.8) ** 2, (U - m) * (m - 4.8)]); w = np.ones(len(U))
    for _ in range(12): b = np.linalg.lstsq(np.vstack([A * w[:, None], np.eye(8) * .3]), np.vstack([V * w[:, None], np.zeros((8, 3))]), rcond=None)[0]; e = np.abs(V - A @ b).max(1); w = 1 / (1 + (e / .12) ** 2)
    CAL['Q'] = b.round(5).tolist(); json.dump(CAL, open(sun.SD + '/calib.json', 'w')); print('calib', np.round(b, 3), 'n', len(U), 'resid', round(float(np.median(e)), 3))

def reference(p, h, mp, mh, mu=None, cm=None, bgm=None):
    """影のない、車のない「大きな濃淡」の見本。mp, mh: 見分けた一時的な物の確からしさ。mu, cm: 360° 写真も入れた多数決と、その確かさ。
    戻り値: 見本、確かさ、それぞれの写真の「使えない」度合い、背景"""
    qp, qh = np.clip((mp - .45) / .25, 0, 1), np.clip((mh - .45) / .25, 0, 1); cp = p['base'] * (1 - .8 * p['m']) * (1 - .97 * qp); ch = h['base'] * (1 - .8 * h['m']) * (1 - .9 * h['near']) * .7 * (1 - .97 * qh); s = .5 / RL; lp, wp = nblur(p['Lc'], p['base'] + 1e-3, s); lh, wh = nblur(h['Lc'], h['base'] + 1e-3, s); bt = np.minimum(cp * (p['m'] < .12), ch * (h['m'] < .12)); e = lp - lh; g_ = bt > .2; d0 = np.clip(np.median(e[g_], 0), -.03, .07).astype(np.float32) if g_.sum() > 500 else np.full(3, .02, np.float32); dl = d0; sm = .05
    b0 = e - d0; y0_ = b0.mean(-1); bt = bt / (1 + (np.abs(y0_) / .16) ** 4 + (np.abs(b0 - y0_[..., None]).max(-1) / .045) ** 4)      # 工事などで地面そのものが変わった所（なくなった赤い屋根など）は、色合わせに使わない
    for k in (.25, .15): q = (bt / (1 + (np.abs(e - dl).max(-1) / k) ** 4)).astype(np.float32); u_ = v_ = 0.; eq = (e * q[..., None]).astype(np.float32); u_, v_ = sum(gb(eq, a_ / RL) * c_ for a_, c_ in ((8, 1.), (25, .04), (70, .002))), sum(gb(q, a_ / RL) * c_ for a_, c_ in ((8, 1.), (25, .04), (70, .002))); dl = ((u_ + sm * d0) / (v_ + sm)[..., None]).astype(np.float32)      # 20 cm 写真の色を、どちらの写真でも日なたの所だけで合わせる
    # 日かげを直した色には青みなどが残る。もう一方の写真で日なたに写っている所があれば、その色に合わせる（rho に足すので、仕上げの細かい絵にも効く）
    for a_, la, qa, b_, lb_, qb in ((p, lp, qp, h, lh + dl, qh), (h, lh + dl, qh, p, lp, qp)):
        q0 = (a_['base'] * np.clip((a_['m'] - .5) / .3, 0, 1) * (1 - qa) * b_['base'] * (b_['m'] < .12) * (1 - qb) * ((1 - h['near']) > .5)).astype(np.float32)
        if q0.sum() < 200: continue
        e = lb_ - la; d_ = np.zeros(3, np.float32)
        for k in (9., .25, .15): q = (q0 / (1 + (np.abs(e - d_).max(-1) / k) ** 4)).astype(np.float32); eq = (e * q[..., None]).astype(np.float32); d_ = ((gb(eq, 5 / RL) + .04 * gb(eq, 16 / RL)) / (gb(q, 5 / RL) + .04 * gb(q, 16 / RL) + .012)[..., None]).astype(np.float32)
        d_ = np.clip(d_, -.45, .45); a_['rho'] = a_['rho'] + d_; a_['Lc'] = a_['Lc'] + a_['m'][..., None] * d_
    lp = nblur(p['Lc'], p['base'] + 1e-3, s)[0]; lh = nblur(h['Lc'], h['base'] + 1e-3, s)[0]; h['dl'] = h.get('dl', 0.) + dl
    h['Lc'] = h['Lc'] + dl; lh = lh + dl; w = cp + ch; mix = (lp * cp[..., None] + lh * ch[..., None]) / np.maximum(w, 1e-3)[..., None]
    if bgm is None:
        from scipy.ndimage import distance_transform_edt
        q = mix[tuple(distance_transform_edt(w < .05, return_distances=False, return_indices=True))]; bgm = np.stack([T.big_median(q[..., j], int(6 / RL)) for j in range(3)], -1); bgm = gb(bgm, 2)
    fp, _ = nblur(p['Lc'], p['base'] + 1e-3, 1.1); fh, _ = nblur(h['Lc'], h['base'] + 1e-3, 1.1); K = np.ones((3, 3), np.uint8); lo, hi = cv2.erode(fh, K), cv2.dilate(fh, K); d = np.maximum(np.maximum(lo - fp, fp - hi), 0).max(-1); both = (p['base'] > 0) & (h['base'] > 0) & (h['near'] < .5); ue = np.maximum(p['u'] * (p['m'] > .05), h['u'] * (h['m'] > .05)); D = np.clip((d - .10) / .16, 0, 1) * both * (1 - .7 * ue); ep, eh = np.abs(fp - bgm).max(-1), np.abs(fh - bgm).max(-1); s0 = np.clip((ep - eh) / .12, -1, 1)
    # 広い食い違いで、車らしくないもの = 工事などで変わった所。新しい 20 cm 写真のほうを信じる
    old_ = None; big = cv2.morphologyEx((D > .5).astype(np.uint8), cv2.MORPH_OPEN, cv2.getStructuringElement(2, (5, 5))); n, lb, st, _ = cv2.connectedComponentsWithStats(big, connectivity=4)
    if n > 1: a = st[:, 4].astype(np.float32); f = lb.ravel(); car = lambda m: np.bincount(f, (m.ravel() > .3).astype(np.float32), n) / a; cs = car(mh); k = (a * RL * RL > 4) & (cs < .12) | (a * RL * RL > 60) & (cs < .40); k[0] = False; chg = cv2.dilate(k[lb].astype(np.uint8), np.ones((5, 5), np.uint8)) > 0; s0 = np.where(chg, 1, s0); old_ = cv2.morphologyEx((k & (a * RL * RL > 60))[lb].astype(np.uint8), cv2.MORPH_CLOSE, cv2.getStructuringElement(2, (17, 17))) * both      # 広く変わった所は、たまたま色の近い所も古い写真を使わない
    xp = xh = 0
    if mu is not None:
        m_, _ = nblur(mu, cm + 1e-3, 1.1); q = cm * np.clip(w * 2, 0, 1) + 1e-5; a = mix - m_
        for k in (9., .2): b = nblur(a, q if k > 1 else q / (1 + (np.abs(a - b).max(-1) / k) ** 4), 4 / RL)[0]
        m_ = m_ + b; e1, e2 = np.abs(fp - m_).max(-1), np.abs(fh - m_).max(-1); s0 = cm * np.clip((e1 - e2) / .10, -1, 1) + (1 - cm) * s0; xp, xh = cm * np.clip((e1 - .15 - .25 * p['m']) / .14, 0, 1), cm * np.clip((e2 - .18 - .25 * h['m']) / .14, 0, 1)     # 日かげの色は直しきれないので、ゆるく比べる
    f = lambda t: np.clip(cv2.dilate(gb(t.astype(np.float32), 1.2), np.ones((3, 3), np.uint8)) * 1.6, 0, 1); tp, th = f(D * np.clip(s0 + .5, 0, 1)), f(D * np.clip(.5 - s0, 0, 1)); tp[p['base'] == 0] = 0; th[h['base'] == 0] = 0; tp, th = np.maximum(np.maximum(tp, qp), xp), np.maximum(np.maximum(th, qh), xh); tp = tp if old_ is None else np.maximum(tp, old_)
    cp, ch = p['base'] * (1 - .8 * p['m']) * (1 - .97 * tp), h['base'] * (1 - .8 * h['m']) * (1 - .9 * h['near']) * .7 * (1 - .97 * th); w = cp + ch; mix = p['Lc'] * cp[..., None] + h['Lc'] * ch[..., None]; R = gb(mix, SL) / np.maximum(gb(w, SL), 1e-4)[..., None]; return R, np.clip(gb(w, SL) * 2, 0, 1), tp, th, bgm

def change(p, h, mp, mh, mx, cx):
    """道の作りが変わった所の度合い。古い 5 cm 写真が、新しい 20 cm 写真や撮影車の写真と、模様で食い違う所"""
    W = 1.25 / RL; g_ = lambda q, m, t: ((q['base'] > 0) * (1 - np.clip((m - .3) / .2, 0, 1)) * (1 - .8 * np.clip(q['u'] * (q['m'] > .05), 0, 1)) * (1 if t else q['near'] < .5)).astype(np.float32); vp, vh, vx = g_(p, mp, 1), g_(h, mh, 0), np.where(cx > .3, cx, 0).astype(np.float32)
    def band(q, v, s): a = nblur(q, v + 1e-4, s)[0] - nblur(q, v + 1e-4, 8)[0]; c = nblur(np.stack([q[..., 0] - q[..., 1], q[..., 2] - q[..., 1]], -1), v + 1e-4, 1.6)[0]; c = c - nblur(c, v + 1e-4, 16)[0]; return np.dstack([a.mean(-1), c * 1.3]).astype(np.float32)
    def resid(a, va, b, vb, sa, sb):
        v = np.minimum(va, vb); a, b = band(a, v, sa), band(b, v, sb); wv = gb(v, W) + 1e-3; m = lambda t: (gb(t * v[..., None], W) / wv[..., None]).sum(-1); aa = m(a * a); best = np.full((N, N), 9., np.float32)
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1): t = np.roll(b, (dy, dx), (0, 1)); ab, bb = m(a * t), m(t * t); q = np.clip(ab / np.maximum(bb, 1e-5), .7, 1.4); best = np.minimum(best, np.sqrt(np.maximum(aa - 2 * q * ab + q * q * bb, 0)))
        return best, np.clip(wv * 1.5, 0, 1)
    r1, c1 = resid(p['Lc'], vp, h['Lc'], vh, 1.2, .6); r2, c2 = resid(mx, vx, p['Lc'], vp, 1., 1.); r3, c3 = resid(mx, vx, h['Lc'], vh, 1., .4); k = np.minimum(c2, c3); a = np.clip((r1 - .055) / .03, 0, 1) * np.clip(c1 * 2, 0, 1); b = np.clip((r2 - r3 - .004) / .02, 0, 1) * np.clip((r2 - .05) / .02, 0, 1); q = (a * (1 - k) + b * k).astype(np.float32); p['cq'] = (q, np.maximum(np.clip(c1 * 2, 0, 1), k).astype(np.float32)); return np.clip(gb(q, .75 / RL) * 1.3, 0, 1)

def marks(p, h, mp, mh, ft, R=5.):
    """古い 5 cm 写真の白線のうち、新しい 20 cm 写真に見えない分と見える分の濃さ（半径 5 m の平均）、比べられる路面の割合"""
    el = lambda k: cv2.getStructuringElement(2, (k, k)); f = lambda a, k: a - cv2.GaussianBlur(cv2.morphologyEx(a, cv2.MORPH_OPEN, el(k)), (0, 0), 1.); a, b = [f(cv2.GaussianBlur(q['Lc'].mean(-1).astype(np.float32), (0, 0), .6), 7) for q in (p, h)]; v = (p['base'] > 0) & (h['base'] > 0) & (h['near'] < .5) & (mp < .35) & (mh < .35) & ~ft & (p['m'] < .3) & (h['m'] < .3); v = cv2.erode(v.astype(np.uint8), np.ones((3, 3), np.uint8)) > 0
    e = np.where((a > .07) & v, a, 0); r = np.clip(1 - cv2.dilate(b, np.ones((3, 3), np.uint8)) / np.maximum(.45 * a, 1e-3), 0, 1); n = gb(v.astype(np.float32), R / RL); g = lambda t: gb(t.astype(np.float32), R / RL) / np.maximum(n, .05); return g(e * r), g(e * (1 - r)), n

def rebuilt(p, h, mp, mh, ft, R=5.):
    """通りごと作り直された所 0〜1: 模様の食い違いが、半径 5 m くらいの見える路面の半分近くに広がっている所と、白線がほとんど入れかわった所。ここでは古い 5 cm 写真をいっさい使わない"""
    q, c = p['cq']; c = c * ~ft; a, b = gb(q * c, R / RL), gb(c, R / RL); A, B, n = marks(p, h, mp, mh, ft); k = ((a / np.maximum(b, 1e-3) > .42) & (b > .06)) | ((A > .60 * (A + B)) & (A > .0035) & (n > .30)); el = lambda r: cv2.getStructuringElement(2, (2 * int(r / RL) + 1,) * 2)
    n, lb, st, _ = cv2.connectedComponentsWithStats(k.astype(np.uint8), connectivity=8); g = st[:, 4] * RL * RL > 60; g[0] = False
    if not g.any(): return np.zeros(ft.shape, np.float32)
    k = cv2.copyMakeBorder(g[lb].astype(np.uint8), 60, 60, 60, 60, cv2.BORDER_REPLICATE); k = cv2.morphologyEx(k, cv2.MORPH_CLOSE, el(7))[60:-60, 60:-60]; return np.clip(gb(cv2.dilate(k, el(2)).astype(np.float32), 1. / RL) * 1.15, 0, 1)

def shades(X, Y, mp=None, mh=None, ft=None):
    """カフェのテラスで隠れた地面 0〜1: 点群の日よけ（ghosts.py）と、別の日の航空写真 2 枚のどちらでも物が見える所（カフェのそばの、車道の外）"""
    import ghosts as GH, props as PR; o = np.zeros((N, N), np.float32); px = lambda x, y: (int((x - X + MG) / RL), int((Y + 250 + MG - y) / RL))
    for g in GH.terraces(X, Y, MG):
        for q in getattr(g.buffer(.9), 'geoms', [g.buffer(.9)]): c = np.asarray(q.exterior.coords); cv2.fillPoly(o, [np.round(np.c_[(c[:, 0] - X + MG) / RL, (Y + 250 + MG - c[:, 1]) / RL]).astype(np.int32)], 1.)
    if mp is not None:
        C = PR.osm(); C = C[(C[:, 2] == PR.KIND.index('cafe')) & (np.abs(C[:, 0] - X - 125) < 160) & (np.abs(C[:, 1] - Y - 125) < 160)]; z = np.zeros((N, N), np.uint8); R = PR.roads(); R = R[(np.abs(R[:, 0] - X - 125) < 160) & (np.abs(R[:, 1] - Y - 125) < 160) & (R[:, 3] > 0)]
        for x, y in C[:, :2]: cv2.circle(z, px(x, y), int(14 / RL), 1, -1)
        for x, y, a, w, _ in R: cv2.circle(z, px(x, y), max(2, int((w / 2 + .3) / RL)), 0, -1)
        k = (np.minimum(mp, mh) > .5) & (z > 0) & (cv2.dilate(ft.astype(np.uint8), np.ones((3, 3), np.uint8)) == 0); k = cv2.morphologyEx(k.astype(np.uint8), cv2.MORPH_OPEN, cv2.getStructuringElement(2, (5, 5))); n, lb, st, _ = cv2.connectedComponentsWithStats(k, connectivity=8); g = st[:, 4] * RL * RL > 3; g[0] = False; o = np.maximum(o, cv2.dilate(g[lb].astype(np.uint8), cv2.getStructuringElement(2, (5, 5))).astype(np.float32))
    return o

_so = None
def fill_holes(img, guide, hole, src, gw=2., levels=5, iters=4, seed=7):
    """img (float32 h,w,3)。戻り値: 各画素の写し元 (h,w) と絵"""
    global _so
    if _so is None: _so = ctypes.CDLL(os.path.dirname(os.path.abspath(__file__)) + '/native/fill.so'); _so.fill.argtypes = [ctypes.c_int, ctypes.c_int, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_float, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_int, ctypes.c_int, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_uint32]; _so.fill.restype = None
    h, w = hole.shape; I = np.ascontiguousarray(img, np.float32); Q = np.ascontiguousarray(guide, np.float32); H, S = np.ascontiguousarray(hole, np.uint8), np.ascontiguousarray(src, np.uint8); nn = np.full((h, w), -1, np.int32); o = np.empty_like(I); _so.fill(w, h, I.ctypes.data, Q.ctypes.data, gw, H.ctypes.data, S.ctypes.data, levels, iters, nn.ctypes.data, o.ctypes.data, seed); return nn, o

def clean(im, ft, cl, ap=None, dbg=None, hr=None):
    """仕上げの直し: 舗装にはありえない色むら（青緑）を周りの色に、壁ぎわの白飛び・車や日がさの残りを周りの舗装で埋める。
    im: 4096² の絵、ft: 建物（どの大きさでもよい）、cl: 種類 1 車道 2 歩道 3 土、ap: 影を直した度合い (2048²)"""
    hf = NH // 2; r = 250 / hf; lg = lambda a: np.log(a.astype(np.float32) + 6); half = lg(cv2.resize(im, (hf, hf), interpolation=cv2.INTER_AREA)); nn_ = lambda a: cv2.resize(a.astype(np.uint8), (hf, hf), interpolation=cv2.INTER_NEAREST); f = nn_(ft) > 0; c = nn_(cl); v = ~f & (half.mean(-1) > 2.2); el = lambda k: cv2.getStructuringElement(2, (k, k)); op = lambda m, k: cv2.morphologyEx(m.astype(np.uint8), cv2.MORPH_OPEN, el(k)) > 0
    # 周りの舗装の色（種類ごとに、外れた所を弱めながら平均）
    q = 4; h4 = cv2.resize(half, (hf // q, hf // q), interpolation=cv2.INTER_AREA); bg = np.zeros_like(h4); bw = np.zeros(h4.shape[:2], np.float32); c4 = cv2.resize(c, (hf // q, hf // q), interpolation=cv2.INTER_NEAREST); v4 = cv2.resize(v.astype(np.float32), (hf // q, hf // q), interpolation=cv2.INTER_AREA)
    for k in (1, 2, 3):
        w = v4 * (c4 == k); m = None
        if w.sum() < 30: continue
        for s in (24., 12., 12.): u = w / (1 + (np.abs(h4 - m).max(-1) / .16) ** 2) ** 2 if m is not None else w; m, e = nblur(h4, u + 1e-6 * w + 1e-9, s / (r * q) / 2)
        t = (c4 == k); bg[t] = m[t]
    n = ~np.isin(c4, (1, 2, 3)); bg[n] = nblur(h4, v4 + 1e-6, 10.)[0][n]; bg = cv2.resize(cv2.GaussianBlur(bg, (0, 0), 1.), (hf, hf), interpolation=cv2.INTER_LINEAR); d = half - bg; dl = d.mean(-1); pv = v & (c < 3)
    # 青緑・紫の色むら: 模様は残して、色だけ周りに合わせる（青い標示・緑の自転車道は残す）
    sm = nblur(half, v.astype(np.float32) + 1e-4, 2.5)[0]; g = lambda a: (a[..., 2] - a[..., 1], a[..., 0] - a[..., 1]); (r1, b1), (r0, b0) = g(sm), g(bg); st = lambda x, a, b: np.clip((x - a) / (b - a), 0, 1); teal = st(np.minimum(r0, .02) - r1, .05, .12) * st(b1 - np.maximum(b0, -.10), .0, .06) * (1 - st(b1, .22, .34)); pur = st(b1 - b0, .10, .18) * st(r1 - r0, -.04, .02) * st(.42 - b1, 0, .1); t = np.maximum(teal, pur) * pv; t = np.clip(gb(cv2.dilate(t.astype(np.float32), el(5)), 3.) * 1.4, 0, 1)
    lo = nblur(d, v.astype(np.float32) + 1e-4, 5.)[0]; ll = lo.mean(-1, keepdims=True); s1 = cv2.GaussianBlur(dl, (0, 0), 1.2); wm = cv2.GaussianBlur(d[..., 2] - d[..., 0], (0, 0), 1.2); ov = np.zeros((hf, hf), np.float32)
    if ap is not None:                                                                     # 計算した影と本当の影のずれ: 日なたなのに明るくした所（白く黄色い）、日かげなのに直していない所（暗く青い）
        a_ = cv2.GaussianBlur(ap, (0, 0), 1.); grow = lambda a, b: (lambda n, l: np.isin(l, np.unique(l[a & (l > 0)])))(*cv2.connectedComponents((a | b).astype(np.uint8), connectivity=4)) & (cv2.dilate(a.astype(np.uint8), el(25)) > 0); up_ = grow(op(pv & (a_ > .35) & (s1 > .16) & (wm > .05), 3), pv & (a_ > .3) & (s1 > .09) & (wm > .025)); dn = grow(op(pv & (a_ < .5) & (s1 < -.20) & (wm < -.05), 5), pv & (a_ < .55) & (s1 < -.12) & (wm < -.02)); ov = cv2.dilate((up_ | dn).astype(np.float32), el(5)) * pv; ov = ov * ((up_ | dn) | (np.abs(s1) > .08))
    fo = -nblur(d, ov + 1e-6, 2.2)[0] * np.clip(cv2.GaussianBlur(ov, (0, 0), .7) * 1.3, 0, 1)[..., None]; fix = -((lo - ll) + (ll - np.clip(ll, -.10, .10))) * t[..., None] * (1 - ov[..., None]) + fo
    if ap is not None:                                                                     # 木かげを直した所に残る青緑: 舗装の赤みを、日なたの舗装の下限まで戻す
        rl = nblur(sm[..., 2] - sm[..., 1], pv.astype(np.float32) + 1e-5, 6.)[0]; bl = nblur(sm[..., 0] - sm[..., 1], pv.astype(np.float32) + 1e-5, 6.)[0]; nd = np.clip(.022 - rl, 0, .14) * np.clip(cv2.GaussianBlur(ap, (0, 0), 3.) * 1.5 - .2, 0, 1) * np.clip((bl + .19) / .06, 0, 1) * cv2.GaussianBlur(pv.astype(np.float32), (0, 0), 1.); fix = fix + np.stack([-.15 * nd, -.4 * nd, .6 * nd], -1).astype(np.float32)
    d = d + fo; dl = d.mean(-1)
    # 埋める所: 壁ぎわの白飛び、黒いかたまり、白いかたまり、色のついたかたまり
    dt = cv2.distanceTransform((~f).astype(np.uint8), cv2.DIST_L2, 5) * r; ww = (np.clip((1.35 - dt) / .6, 0, 1) * pv).astype(np.float32); e = -.85 * cv2.GaussianBlur(ww, (0, 0), 1.)[..., None] * nblur(d, v.astype(np.float32) + 1e-4, 1.2)[0]; fix = fix + e; d = d + e; dl = d.mean(-1); wm = d[..., 2] - d[..., 0];           # 壁ぎわ: 鉢植え・いす・ひさしの写りこみをならす
    s1 = cv2.GaussianBlur(dl, (0, 0), 1.2); ch = np.abs(d - dl[..., None]).max(-1); sc = cv2.GaussianBlur(ch, (0, 0), 1.5)
    fr = pv & (dt < 2.0) & (s1 > .26) & ((wm > .02) | (s1 > .5)); fr = cv2.dilate((op(fr, 3) & pv).astype(np.uint8), el(7)) > 0
    def blobs(m, k, a1, a0=.25):
        m = op(m & pv, k); nl, lb, S, _ = cv2.connectedComponentsWithStats(m.astype(np.uint8), connectivity=8); a = S[:, 4] * r * r; ok = (a > a0) & (a < a1); ok[0] = False; return ok[lb]
    hr = 0. if hr is None else cv2.GaussianBlur(cv2.resize(hr.astype(np.float32), (hf, hf), interpolation=cv2.INTER_LINEAR), (0, 0), 2.); dark = blobs(s1 < -.42 + .20 * hr, 5, 18.); bright = blobs(s1 > .55 - .20 * hr, 9, 16.) & ~(cv2.blur((s1 > .3).astype(np.float32), (41, 41)) > .5); col = blobs((sc > .17 - .04 * hr) & ~(cv2.dilate((b1 - r1 > .34).astype(np.uint8), el(9)) > 0) & ~((r1 < r0 - .02) & (b1 < b0)), 7, 16., .5)
    if np.ndim(hr):                                                                        # 20 cm 写真から取った所: 暗い所と明るい所が混ざったかたまり = ぼけた車。白い標示（暗い所がない）は残す
        mh = pv & (hr > .4); a1 = op(mh & ((np.abs(s1) > .19) | (sc > .13)), 3); b_ = mh & ((np.abs(s1) > .08) | (sc > .07)); a1 = cv2.morphologyEx(a1.astype(np.uint8), cv2.MORPH_CLOSE, el(9)) & cv2.dilate(b_.astype(np.uint8), el(5)); nl, lb_, S_, _ = cv2.connectedComponentsWithStats(a1, connectivity=8); ar = S_[:, 4].astype(float); dk_ = np.bincount(lb_.ravel(), ((s1 < -.13) | (sc > .13)).ravel().astype(float), nl); g_ = (ar * r * r > .6) & (ar * r * r < 40) & (dk_ > .22 * ar); g_[0] = False; col = col | (cv2.dilate(g_[lb_].astype(np.uint8), el(5)) > 0) & mh
    hole = (cv2.dilate((dark | bright | col).astype(np.uint8), el(7)) > 0) | fr; hole &= v & ~(cv2.GaussianBlur(((r1 < r0 - .05) & (b1 < b0 - .03)).astype(np.float32), (0, 0), 12.) > .45); src = pv & ~(cv2.dilate(hole.astype(np.uint8), el(5)) > 0) & (t < .1) & (np.abs(s1) < .3); I = half + fix
    if dbg is not None: dbg.update(hole=hole, t=t, dark=dark, bright=bright, col=col, fr=fr, bg=bg, half=half, ov=ov)
    nn = fill_holes(I, bg, hole, src)[0] if hole.any() and src.sum() > 2000 else np.full((hf, hf), -1); o = im.copy(); mk = cv2.GaussianBlur((nn >= 0).astype(np.float32), (0, 0), 1.); up = lambda a, e0, e1: cv2.warpAffine(a.astype(np.float32), np.float32([[.5, 0, -.25], [0, .5, (e0 + .5) * .5 - .5]]), (NH, e1 - e0), flags=17, borderMode=cv2.BORDER_REPLICATE)
    for e0 in range(0, NH, 512):
        e1 = min(NH, e0 + 512); L = lg(im[e0:e1]) + up(fix, e0, e1); ys, xs = np.mgrid[e0:e1, 0:NH]; q_ = nn[ys // 2, xs // 2]; k = q_ >= 0
        if k.any(): sy, sx = (q_ // hf * 2 + ys % 2)[k], (q_ % hf * 2 + xs % 2)[k]; b_ = up(bg, e0, e1); u = L.copy(); u[k] = lg(im[sy, sx]) + fix[sy // 2, sx // 2] - bg[sy // 2, sx // 2] + b_[k]; w = up(mk, e0, e1)[..., None]; w = np.where(k[..., None], np.maximum(w, .85), 0); L = L * (1 - w) + u * w
        o[e0:e1] = np.clip(np.exp(L) - 6, 0, 255)
    return o

def alone(p, h, tp, th, ft, In):
    """5 cm 写真が使えず 20 cm 写真だけに写っている所のうち、LiDAR の反射が同じ舗装（5 cm 写真の日なた）と明るさが合わない所 = 黒い日よけ・その影など"""
    sf = (p['base'] * (tp < .2) * (p['m'] < .15)).astype(np.float32); cv_ = gb(sf, 4 / RL)
    if In is None or sf.sum() < 4000: return 0.
    R2 = spread(p['Lc'], sf, In); L, _ = nblur(h['Lc'], (h['base'] * (th < .5) + 1e-4).astype(np.float32), 1.); k = (np.abs((L - R2).mean(-1)) > .16) & (cv_ > .22) & (sf < .5) & (h['base'] > 0) & ~ft
    return cv2.dilate(cv2.morphologyEx(k.astype(np.uint8), cv2.MORPH_OPEN, np.ones((3, 3), np.uint8)), np.ones((5, 5), np.uint8)).astype(np.float32)

def odd(V, p, h, tp, th, X, Y, ft):
    """通りがかりの車・人・花の鉢など、その日の写真にしか写っていない物の点を捨てる。
    1 点ごとに、証人（5 cm 写真・20 cm 写真・別の日の 360° 写真）のどれかと色が合えば残す。証人がいるのに 1 つも合わなければ捨てる。
    証人のいない所（木の下など）は残すが、LiDAR に低い物が写っている所（売店・植木鉢・車）は捨てる。広い範囲（幅 5 m 以上）がまとめて違う時は、舗装のやり直しなので残す"""
    k5 = np.ones((5, 5), np.uint8); g = lambda a: cv2.blur(a, (3, 3))
    def rng(L, w): m = (w > 0)[..., None]; return cv2.dilate(np.where(m, L, -9.).astype(np.float32), k5), cv2.erode(np.where(m, L, 9.).astype(np.float32), k5), cv2.erode((w > 0).astype(np.uint8), np.ones((3, 3), np.uint8)) > 0
    A = [(*rng(g(p['Lc']), p['base'] * (tp < .3)), .24 + .20 * np.clip(p['m'], 0, 1)), (*rng(g(h['Lc']), h['base'] * (h['near'] < .3) * (th < .3)), .28 + .20 * np.clip(h['m'], 0, 1))]; D = {}
    for v in V: D.setdefault(v['t'][:10], []).append(v)
    E = {}
    if len(D) > 1:
        for d, L in D.items():
            s = np.zeros((N, N, 3), np.float32); w = np.zeros((N, N), np.float32)
            for v in L: sg, sl = v['sg'], v['sl']; q = v['ok'][sl].astype(np.float32) / (1 + (v['r'][sl].astype(np.float32) / 5) ** 2) ** 2; s[sg] += v['L'][sl] * q[..., None]; w[sg] += q
            w[w < .12] = 0; E[d] = rng(s / np.maximum(w, 1e-4)[..., None], w); del s
    gz = F.fill_nan(ras_window('gnd', X - MG, Y - MG, X + 250 + MG, Y + 250 + MG)); up = lambda k: cv2.resize(np.nan_to_num(ras_window(k, X - MG, Y - MG, X + 250 + MG, Y + 250 + MG), nan=-99.).astype(np.float32), (N, N), interpolation=cv2.INTER_NEAREST) - cv2.resize(gz.astype(np.float32), (N, N)); ob = np.zeros((N, N), bool)
    for k in ('oth', 'vlo'): z = up(k); ob |= (z > .35) & (z < 3.4)
    ob = cv2.dilate(cv2.morphologyEx(ob.astype(np.uint8), cv2.MORPH_OPEN, np.ones((2, 2), np.uint8)), np.ones((3, 3), np.uint8)) > 0; J = []; W1, W2 = np.zeros((N, N), np.float32), np.zeros((N, N), np.float32)
    for v in V:
        sg, sl = v['sg'], v['sl']; L = g(v['L'])[sl]; o = v['ok'][sl] > .4; has = np.zeros(o.shape, bool); yes = has.copy(); other = has.copy()
        for hi, lo, m, t in A: m = m[sg]; e = np.maximum(L - hi[sg], lo[sg] - L).max(-1); has |= m; yes |= m & (e < t[sg])
        for d, (hi, lo, m) in E.items():
            if d != v['t'][:10]: m = m[sg]; e = np.maximum(L - hi[sg], lo[sg] - L).max(-1); has |= m; other |= m & (e < .22)
        r = o & (has & ~yes & ~other | ob[sg] & ~other); J.append(r); W1[sg] += r; W2[sg] += o
    bad = (W1 > .5 * W2) & (W1 > 0); wide = cv2.distanceTransform(cv2.morphologyEx(bad.astype(np.uint8), cv2.MORPH_CLOSE, k5), cv2.DIST_L2, 5) * RL > 2.5; wide = cv2.dilate(wide.astype(np.uint8), cv2.getStructuringElement(2, (int(6.5 / RL) | 1,) * 2)) > 0; n = 0
    for v, r in zip(V, J):
        r = cv2.morphologyEx((r & ~(wide[v['sg']] & ~ob[v['sg']])).astype(np.uint8), cv2.MORPH_OPEN, np.ones((2, 2), np.uint8)); r = cv2.dilate(r, k5) > 0; n += int(r.sum()); v['ok'][v['sl']] = np.where(r, 0, v['ok'][v['sl']])
    return bad

def cell(X, Y, n, dbg=None):
    p_ = f'{GD}/{X}_{Y}'; os.makedirs(GD, exist_ok=True)
    if os.path.exists(p_ + '.webp') and dbg is None: print('skip', X, Y, flush=True); return
    t0 = time.time(); B, _, _ = FR.charts_of(X, Y); P = F.poses(); c = P['C']; M = PL.panos(); k = np.nonzero((np.abs(c[:, 0] + E0 - X - 125) < 138) & (np.abs(c[:, 1] + N0 - Y - 125) < 138) & P['use'])[0]
    x0, y1 = X - MG - E0, Y + 250 + MG - N0; S = geometry(X, Y, B); ft = S['ft'] > 0; G['S'] = S; pose_prior('', False, 0.)
    with ThreadPoolExecutor(8) as ex, Pool(n, init, (X, Y)) as pool:
        fu = [ex.submit(PL.get_pano, M['M'][M['idx'][P['ids'][i]]], 'sd') for i in k]; fv = pool.map_async(one_low, k.tolist(), chunksize=4); h = aerial('hr', X, Y, S); p = aerial('pcrs', X, Y, S, h); dk_ = S['deck']; h.update({} if dk_ is None else dict(base=(h['base'] * ~dk_).astype(np.float32), have=np.where(dk_, 0, h['have']))); import cars as CS; mk_ = lambda q, k, d: cv2.dilate(CS.mask(k, X, Y, q, S).astype(np.float32), np.ones((d, d), np.uint8)); mp, mh = mk_(p, 'pcrs', 3), mk_(h, 'hr', 5); CS._se = None; slim(); el_ = cv2.getStructuringElement(2, (5, 5)); mh = np.maximum(mh, cv2.dilate(cv2.morphologyEx((h['a'].min(-1) > 226).astype(np.uint8), cv2.MORPH_OPEN, el_), el_)); te = shades(X, Y, mp, mh, ft); mp, mh = np.maximum(mp, te), np.maximum(mh, te); R, wr, tp, th, bgm = reference(p, h, mp, mh); In, _ = intensity(X, Y); mh = np.maximum(mh, alone(p, h, tp, th, ft, In)); R, wr, tp, th, bgm = reference(p, h, mp, mh, bgm=bgm); V = [v for v in fv.get() if v is not None]; slim(); t1 = time.time()
        for v in V: v['L'] = np.log(v['a'].astype(np.float32) + 6); v['c'] = int(round((v['x0'] - x0) / RL)); v['r0'] = int(round((y1 - v['y1']) / RL)); c0, r0, nn = v['c'], v['r0'], v['n']; a0, a1, e0, e1 = max(0, c0), min(N, c0 + nn), max(0, r0), min(N, r0 + nn); v['sg'] = np.s_[e0:e1, a0:a1]; v['sl'] = np.s_[e0 - r0:e1 - r0, a0 - c0:a1 - c0]; v['ok'][v['sl']][te[v['sg']] > .3] = 0
        V = [v for v in V if (v['ok'] > .5).sum() > 40 and v['sg'][0].stop > v['sg'][0].start and v['sg'][1].stop > v['sg'][1].start]; nv = len(V)
        # 撮影車の写真の影: 日なたと日かげの差を、撮った日時ごとに求めて消す（くもりの日は何もしない）
        gr = {}
        for v in V:
            if v['sh'] is None: continue
            d = R[v['sg']] - v['L'][v['sl']]; o = (v['ok'][v['sl']] > .6) & (wr[v['sg']] > .5); t = v['sh'][0][v['sl']]; a, e = o & (t > .7), o & (t < -.7)
            if a.sum() > 120 and e.sum() > 120: gr.setdefault(v['t'], []).append(np.median(d[a], 0) - np.median(d[e], 0))
        xr = json.load(open(XRHO)) if os.path.exists(XRHO) else {}
        for v in V:
            if v['sh'] is None: continue
            q = gr.get(v['t'], []); n_ = len(q); q0 = np.float32(xr.get(v['t'], RX if v['X'] else 0 * RX)); rho = ((np.median(q, 0) * n_ if n_ else 0) + q0 * 2) / (n_ + 2)
            if rho.mean() > .15:
                if not v['X'] and v.get('own') is not None: v['ok'][v['own']] = 0
                unshade(v, np.clip(rho, .05, 1.2).astype(np.float32))
        # 360° 写真の明るさ: 航空写真の見本と、写真どうしの重なりから
        A = []; b = []; w = []; an = np.zeros((nv, 3)); aw = np.zeros(nv); ov = lambda u, v: (max(u['c'], v['c']), min(u['c'] + u['n'], v['c'] + v['n']), max(u['r0'], v['r0']), min(u['r0'] + u['n'], v['r0'] + v['n']))
        for a, v in enumerate(V):
            m = (v['ok'][v['sl']] > .5) & (wr[v['sg']] > .6)
            if m.sum() > 60: an[a] = np.median((R[v['sg']] - v['L'][v['sl']])[m], 0); aw[a] = min(m.sum(), 1500) / 1500
            for e in range(a + 1, nv):
                q = V[e]; c0, c1, r0, r1 = ov(v, q)
                if c1 - c0 < 6 or r1 - r0 < 6: continue
                su = np.s_[r0 - v['r0']:r1 - v['r0'], c0 - v['c']:c1 - v['c']]; sv = np.s_[r0 - q['r0']:r1 - q['r0'], c0 - q['c']:c1 - q['c']]; m = (v['ok'][su] > .5) & (q['ok'][sv] > .5); s = m.sum()
                if s > 60: A.append((a, e)); b.append(np.median((q['L'][sv] - v['L'][su])[m], 0)); w.append(min(s, 1500) / 1500)
        if nv:
            Q = np.zeros((nv, nv)); bb = np.zeros((nv, 3)); med = np.array([np.median(v['L'][v['ok'] > .5], 0) for v in V])
            for (a, e), d, ww in zip(A, b, w): Q[a, a] += ww; Q[e, e] += ww; Q[a, e] -= ww; Q[e, a] -= ww; bb[a] += ww * d; bb[e] -= ww * d
            Q[np.diag_indices(nv)] += aw * .7 + .01; bb += (aw * .7)[:, None] * an + .01 * (np.median(R[(wr > .6) & ~ft], 0) - med); g = np.clip(np.linalg.solve(Q, bb), -1.6, 2.)
            for v, gi in zip(V, g):
                v['g'] = gi.astype(np.float32); v['L'] = v['L'] + v['g']
                if 'm' in v: v['AY'] = v['AY'] + v['g'].mean()
        # 多数決（車・人のない路面）
        def vote(use, base, hw, it=4):
            """何枚もの写真の多数決（車・人のない路面）。戻り値: 絵、360° 写真の重み、全体の重み"""
            mu = None
            for _ in range(it):
                s = np.zeros((N, N, 3), np.float32); wv = np.zeros((N, N), np.float32); ws = np.zeros((N, N), np.float32)
                for q, L_ in base: q = q / (1 + (np.abs(L_ - mu).max(-1) / .16) ** 2) ** 2 if mu is not None else q; s += L_ * q[..., None]; wv += q
                for v in V:
                    if not use(v): continue
                    sg, sl = v['sg'], v['sl']; q = v['ok'][sl].astype(np.float32) / (1 + (v['r'][sl].astype(np.float32) / hw) ** 2) ** 2 * (1.3 if v['X'] else .7) * (1 - .5 * v['bw'][sl].astype(np.float32))
                    if mu is not None: q = q / (1 + (np.abs(v['L'][sl] - mu[sg]).max(-1) / .16) ** 2) ** 2
                    s[sg] += v['L'][sl] * q[..., None]; ws[sg] += q
                mu = s / np.maximum(ws + wv, 1e-4)[..., None]
            return mu, ws, ws + wv
        # 写真どうしのずれを直す: まず航空写真に、次に多数決に合わせる
        for v in V: v['L0'], v['ok0'], v['bw0'] = v['L'], v['ok'], v['bw']
        wp_ = p['base'] * (1 - .9 * tp) * (1 - .7 * p['u'] * (p['m'] > .05)); wh_ = h['base'] * (1 - .9 * th) * (1 - h['near']) * (1 - .7 * h['u'] * (h['m'] > .05)); wn = lambda a, v: lerp_win(a, v, 0); chg = np.zeros((N, N), np.float32); mx = None
        def edge():
            """撮影車の写真が、影のふち・木もれ日にかかっている割合（同じ時刻の写真どうしは同じ影を写すので、多数決では消えない）"""
            a = np.zeros((N, N), np.float32); b = np.full((N, N), 1e-3, np.float32)
            for v in V:
                if v['X']: q = v['ok'][v['sl']].astype(np.float32); b[v['sg']] += q; a[v['sg']] += q * (v['u'][v['sl']] if 'u' in v else 0)
            return a / b
        cn = None
        for it in range(3):
            for v in V: register(v, [(lerp_win(h['Lc'], v), wn(wh_, v) * .7), (lerp_win(p['Lc'], v), wn(wp_ * (1 - .9 * chg), v) * .5)] + ([(lerp_win(mx, v), wn(cx, v) * 1.5)] if it else []) + ([(lerp_win(mn, v), wn(cn * (1 - .6 * cx), v) * 1.5)] if it and cn.any() else []), (3., 1.6) if it == 0 else (1.2, .8))
            mx, wx, _ = vote(lambda v: v['X'], (), 5); cx = np.clip(wx * 5, 0, 1); chg = change(p, h, mp, mh, mx, cx * (1 - .85 * edge())); mn, wn_, _ = vote(lambda v: not v['X'] and v['s'] < .2, (), 4); cn = np.clip(wn_ * 4, 0, 1)      # ほかの 360° 写真どうしも、おたがいに合わせる
        if os.environ.get('STDUMP'): import pickle; pickle.dump(dict(p={k: p[k] for k in ('Lc', 'base', 'u', 'm')}, h={k: h[k] for k in ('Lc', 'base', 'u', 'm', 'near')}, mp=mp, mh=mh, ft=ft, V=[{k: v[k] for k in v if k not in ('L0', 'ok0', 'bw0')} for v in V]), open(os.environ['STDUMP'], 'wb'), 4)
        old = ST.find(p, h, mp, mh, V, ft, RL, X - MG, Y + 250 + MG) if NEAR else {}; ho = old.get('hr', np.zeros((N, N), np.float32)); h['base'] = (h['base'] * (1 - ho)).astype(np.float32)      # 造り直された通りでは、その前の写真を使わない
        for v in V:
            o = old.get(str(v['t'])[:10])
            if o is not None: v['ok'][v['sl']] *= (1 - o[v['sg']]).astype(np.float16)
        if old: print('old', X, Y, {k: round(float(((o > .5) & ~ft).sum() * RL * RL)) for k, o in old.items()}, 'm2', flush=True)
        reb = np.maximum(rebuilt(p, h, mp, mh, ft), old.get('pcrs', 0.)); p['base'] = (p['base'] * (1 - reb)).astype(np.float32); chg = np.maximum(chg, reb)
        if NEAR or dbg is not None:
            for v in V: v['okr'] = v['ok'].copy()
        odd_ = odd(V, p, h, tp, th, X, Y, ft); mx, wx, _ = vote(lambda v: v['X'], (), 5); cx = np.clip(wx * 5, 0, 1)
        o = 1 - .85 * cx
        mu, ws, wt = vote(lambda v: True, ((p['base'] * (1 - .9 * tp) * (1 - .5 * p['m']) * .6 * o * (1 - .9 * chg), p['Lc']), (h['base'] * (1 - .9 * th) * (1 - .5 * h['m']) * (1 - h['near']) * .3 * o, h['Lc'])), 6); cm = np.clip(ws * 1.6, 0, 1); ws = wt
        R, wr, tp, th, bgm = reference(p, h, mp, mh, mu, cm, bgm)
        wm = np.clip(ws * 4, 0, 1); lm, _ = nblur(mu, wm + 1e-4, SL); wi = (wr ** 2).astype(np.float32)
        if In is not None: lt = np.clip(gb(((p['base'] * (p['m'] < .15) * (1 - tp) + h['base'] * (h['m'] < .15) * (1 - h['near']) * (1 - th)) > .3).astype(np.float32), 1.5) * 1.5, 0, 1); ts = np.clip(1.3 * np.where(p['base'] > 0, p['vs'], h['vs']), 0, 1); RI = spread(R, wi * (lt + (1 - lt) * (.02 * (1 - ts) + .0003 * ts)) * ~cv2.dilate(S['ft'], np.ones((5, 5), np.uint8)).astype(bool), In)
        else:
            RI = R * wi[..., None]; wj = wi.copy(); lt = wr
            for sg_ in (3, 8, 24, 80): q = .02 ** (sg_ ** .5 / 3); RI = RI + gb(R * wi[..., None], sg_ / RL) * q; wj = wj + gb(wi, sg_ / RL) * q
            RI /= np.maximum(wj, 1e-9)[..., None]
        dm = lm - RI; dl = dm.mean(-1, keepdims=True); dc = dm - dl; kc = np.clip(gb(cm, SL) * 1.3 - .2, 0, 1)[..., None] * (1 - lt[..., None]); lc = nblur(dc, wm + 1e-4, 8 / RL)[0]; dc = np.clip(dc, -.025, .025) * (1 - kc) + (np.clip(dc - lc, -.2, .2) + np.clip(lc, -.025, .025)) * kc; dm = np.clip(dl, -.12, .12) + dc; wq = np.clip(gb(p['base'] * (1 - .97 * np.clip(tp, 0, 1)), SL) * 2.2 - .1, 0, 1)      # 5 cm 写真に写っている所（日かげでもよい）。360° 写真は、見る角度で路面の明るさが変わるので、大きな濃淡には使わない
        dR = R - RI; lR = dR.mean(-1, keepdims=True); cR = dR - lR; cL = nblur(cR, wr + 1e-4, 8 / RL)[0]; free = lt[..., None]; R = RI + (soft(lR, .22) + soft(cL, .045) + soft(cR - cL, .045 + .15 * wq[..., None])) * (1 - free) + dR * free; kc = kc * (1 - .85 * wq[..., None]); wz = np.maximum(wr, .95 * wq); ex = np.maximum(R[..., 0] - R[..., 1] + .06, 0) * (1 - lt) * .85; de = np.maximum(R[..., 1] - R[..., 2] - .0, 0) * (1 - lt) * .6; R = R - np.stack([ex, de * .5, -de * .5], -1); P = RI + dm * np.clip(gb(wm, SL) * 1.5, 0, 1)[..., None]; RF = R * wz[..., None] + P * (1 - wz[..., None]) + kc * wz[..., None] * ((P - P.mean(-1, keepdims=True)) - (R - R.mean(-1, keepdims=True)));                                              # 日かげの色み（赤い歩道など）は、360° 写真の「まわりとの差」を信じる
        vt = np.zeros((3, N, N), np.float32)                                                    # 路面の種類（車道・歩道・土）の多数決
        for v in V:
            for q, l in enumerate((0, 1, 9)): vt[q][v['sg']] += (v['lb'][v['sl']] == l) * v['ok'][v['sl']]
        kd = np.where(vt.sum(0) > .3, vt.argmax(0) + 1, 0).astype(np.uint8); del vt
        if In is not None: kd = classes(X, Y, kd, In, p, h)
        if S['dc'] is not None: kd = np.where(S['dc'] > 0, S['dc'], kd).astype(np.uint8)
        pc, pk_ = pave_chroma(V, kd, ft); ch = lambda a: a - a.mean(-1, keepdims=True); rw = ((kd == 1) * wr).astype(np.float32) + 1e-5; cr = nblur(ch(R), rw, 10 / RL)[0]; q_ = (kd == 1) & (lt > .8) & ~ft
        if q_.sum() > 400: tc_ = np.median(ch(R)[q_], 0); cr = cr + (tc_ - cr) * (.5 * (1 - lt))[..., None]             # 日かげの車道の色みは、この升の日なたの車道に半分よせる（まわりの赤い中庭の色が移るのを防ぐ）
        d = cr + pc - ch(RF); d = np.sign(d) * np.maximum(np.abs(d) - .02, 0); lm_ = (.07 + .13 * (1 - wq) + .5 * lt)[..., None]; d = soft(d, lm_); d = d * (1 - .35 * free * (np.abs(d).max(-1, keepdims=True) < .10)); ds_ = gb(d.astype(np.float32), 2.); dn_ = np.abs(ds_ @ np.float32([-1, 2, -1])) / 6 ** .5 / (np.linalg.norm(ds_, axis=-1) + 1e-4); d = d * (1 - free * (1 - np.clip((dn_ - .15) / .2, 0, 1))[..., None]); RF = RF + d * gb(np.where((kd == 3) | ft, 0, pk_).astype(np.float32), 1.)[..., None]
        have = np.maximum(wr, gb(wm, SL)); hp = lambda L, m: nblur(L, m, .7)[0] - nblur(L, m, 3.)[0]; hm = hp(mu, wm + 1e-3); dif = lambda L, m, r: cv2.blur(np.abs(hp(L, m + 1e-3) - r).max(-1), (5, 5))
        # それぞれの写真の「悪さ」
        def field(q, t):
            """大きな濃淡を見本に合わせる差。影だった所は細かく、日なたはゆるやかに"""
            w_ = q['base'] * (1 - .9 * t) + 1e-3; e = RF - nblur(q['Lc'], w_, SL)[0]; o = w_ * wr + 1e-4; b = nblur(e, o, 3 / RL)[0]; b = nblur(e, o / (1 + (np.abs(e - b).max(-1) / .15) ** 4), 3 / RL)[0]; k = np.clip(gb((q['m'] > .05).astype(np.float32), 2.5) * 1.6, 0, 1)[..., None]; e = e * k + b * (1 - k); e[wr < .02] = 0; return e
        gp, gh = field(p, tp), field(h, th); HOLE = 2.7
        up = np.where(p['have'] > 0, np.where(p['m'] > .05, .60, .12) + .3 * p['u'] * (p['m'] > .05) + 4 * p['can'] + 2.4 * (p['fe'] & ~ft) + 3.4 * tp + 1.5 * chg + 7 * reb + (0 if dk_ is None else .9 * (dk_ & (cx > .1))), 9.); uh = np.where(h['have'] > 0, 1.1 + 4 * h['can'] + 1.8 * h['near'] + 4 * th + 7 * ho, 9.); lab = np.full((N, N), -1, np.int32); cu = np.full((N, N), HOLE, np.float32); cf = RF.copy(); l0 = .30
        cand = [(-2, up.astype(np.float32), p['Lc'] + gp, None), (-3, uh.astype(np.float32), h['Lc'] + gh, None)]
        for j, v in enumerate(V):
            m = v['ok'].astype(np.float32); e = lerp_win(RF, v) - v['L']; q = m * (.1 + .9 * lerp_win(have, v)) + 1e-4; sv = (1.8 if v['X'] else .9) / RL; d0 = nblur(e, q, sv)[0]; d0 = nblur(e, q / (1 + (np.abs(e - d0).max(-1) / .2) ** 4), sv)[0]; d0 = d0 if v['X'] else d0 + .7 * nblur(e - d0, q / (1 + (np.abs(e - d0).max(-1) / .5) ** 4), .5 / RL)[0]; d0 = np.clip(d0, -1.6, 1.6); v['f'] = d0; v['Lg'] = v['L']; v['L'] = v['L'] + d0; v['U'] = np.where(m > .4, (.10 if v['X'] else .80) + (v['r'].astype(np.float32) / v['rad']) ** 1.5 * (.9 if v['X'] else 1.2) + 2.4 * np.clip(dif(v['L'], m, lerp_win(hm, v)) - .04, 0, .6) + 1.2 * (1 - m) + (0 if v['X'] else .1) + (.55 * v['u'] if 'u' in v else 0), 9.).astype(np.float32); v['U'] = v['U'] if dk_ is None else np.where((lerp_win(dk_.astype(np.float32), v) > .5) & (m > .5), np.minimum(v['U'], 2.2), v['U']); cand.append((j, v['U'], v['L'], v))
        nw_ = 1.2 * (cv2.distanceTransform((~ft).astype(np.uint8), cv2.DIST_L2, 5) * RL < .4).astype(np.float32)
        for v in V: v['U'][:] = np.where(v['bw'] > .3, 9., np.minimum(v['U'] + lerp_win(nw_, v), 9.))              # 壁のすぐ下は、壁の写真が混ざりやすい
        for sw in range(2):
            for j, U, L_, v in cand:
                sg, sl = (v['sg'], v['sl']) if v else (np.s_[:, :], np.s_[:, :]); U = U[sl]; cu_ = cu[sg]
                if np.maximum(cu_ - U, 0).sum() < 8: continue
                if not v and sw == 0 and j == -2: t = U < cu_ - .5
                else: t = cut(U, cu_, np.where(lab[sg] == -1, .15, np.minimum(np.abs(cf[sg] - L_[sl]).max(-1) * 3, 1.5)).astype(np.float32), l0, bool(v)) & (U < 8)
                if t.any(): lab[sg] = np.where(t, j, lab[sg]); cu[sg] = np.where(t, U, cu_); cf[sg] = np.where(t[..., None], L_[sl], cf[sg])
        for j in np.unique(lab[lab >= 0]):
            if (lab == j).sum() < 24: cu[lab == j] = HOLE; lab[lab == j] = -1
        # 写真の境目: 大きな濃淡（1 m より粗い成分）だけは、広い幅でなめらかにつなぐ
        s_ = 1. / RL; lpw = np.zeros((N, N, 3), np.float32); wpw = np.zeros((N, N), np.float32); lo_ = {}
        for j, U, L_, v in cand:
            sg, sl = (v['sg'], v['sl']) if v else (np.s_[:, :], np.s_[:, :])
            if not (lab[sg] == j).any(): continue
            o = (U < 8).astype(np.float32) * np.clip(2.4 - U * .8, .02, 1); a = nblur(L_, o + 1e-4, s_)[0]; lo_[j] = a; k = np.zeros(o.shape, np.float32); k[sl] = lab[sg] == j; k = gb(k, s_) * np.clip(gb(o, s_) * 3, 0, 1); lpw[sg] += (a * k[..., None])[sl]; wpw[sg] += k[sl]
        lpw /= np.maximum(wpw, 1e-4)[..., None]
        for j, U, L_, v in cand:
            if j not in lo_: continue
            if v: e = np.zeros(v['f'].shape, np.float32); e[v['sl']] = lpw[v['sg']] - lo_[j][v['sl']]; o = np.zeros(e.shape[:2], np.float32); o[v['sl']] = wpw[v['sg']] > .02; e = nblur(e, o + 1e-4, 1.)[0]; v['f'] = v['f'] + np.clip(e, -.6, .6)
            else: e = np.clip(np.where(wpw[..., None] > .02, lpw - lo_[j], 0), -.6, .6); (gp if j == -2 else gh).__iadd__(e.astype(np.float32))
        cert = lambda q, t: (q['base'] * (1 - t) * (1 - .9 * np.clip(q['u'] * (q['m'] > .05), 0, 1)) * (1 - .25 * np.clip(q['m'], 0, 1))).astype(np.float32)      # 確かさ: 影のふち・木もれ日・車を除く
        mo, wo_, _ = vote(lambda v: not v['X'], (), 4); ed_ = edge(); EV = QT.evidence([(p['Lc'] + gp, cert(p, tp) * (1 - .6 * chg)), (h['Lc'] + gh, .8 * cert(h, th) * (1 - h['near'])), (mx, cx * (1 - .85 * ed_)), (mo, np.clip(wo_ * 4, 0, 1))], np.where(ft, 9, kd).astype(np.uint8)); SU = [(p['base'] * (p['m'] < .05) * (1 - tp) * (1 - chg)).astype(np.float32), (h['base'] * (h['m'] < .05) * (1 - th) * (1 - h['near'])).astype(np.float32)]; del mo, wo_
        REF = RI.astype(np.float16); XV = np.array([v['X'] for v in V] + [False]); SRC = np.where(lab == -2, 0, np.where(lab == -3, 1, np.where(lab == -1, 4, np.where(XV[np.maximum(lab, -1)], 2, 3)))).astype(np.uint8); EU = np.where(SRC == 0, p['u'] * (p['m'] > .05), np.where(SRC == 1, h['u'] * (h['m'] > .05), np.where(SRC == 2, ed_, 0))).astype(np.float32)
        t2 = time.time()
        # 本番の細かさ: 選んだ写真を貼る
        out = np.zeros((NF, NF, 3), np.float32); wo = np.zeros((NF, NF), np.float32); oa = np.zeros((NF, NF), np.float32); lw = lambda a, a0=0, a1=NF, e0=0, e1=NF, ox=0, oy=0: cv2.warpAffine(a, np.float32([[RH / RL, 0, (a0 + .5) * RH / RL - .5 - ox], [0, RH / RL, (e0 + .5) * RH / RL - .5 - oy]]), (a1 - a0, e1 - e0), flags=17, borderMode=cv2.BORDER_REPLICATE); mkw = lambda a: np.clip((a - .5) * 2.6 + .5, 0, 1) + 1e-4 * (a > .05)
        BD = [(e, min(NF, e + 420)) for e in range(0, NF, 420)]                               # 大きい絵は、帯に分けて計算する（メモリの節約）
        for j, q, gq in ((-2, p, gp), (-3, h, gh)):
            if not (lab == j).any(): continue
            wl = gb((lab == j).astype(np.float32), .55); A = PK.ortho_tile(X - GH * RH, Y - GH * RH, X + 250 + GH * RH, Y + 250 + GH * RH, NF, 'pcrs' if j == -2 else 'hr')
            for e0, e1 in BD:
                lb_ = lambda a: lw(a.astype(np.float32), 0, NF, e0, e1); w = mkw(lb_(wl))
                if w.max() <= 0: continue
                f0, f1 = max(0, e0 - 6), min(NF, e1 + 6); im = np.log(A[f0:f1].astype(np.float32) + 6)
                if j == -3: im = h2p(im)
                yb = gb(im.mean(-1), .8)[e0 - f0:e1 - f0]; im = im[e0 - f0:e1 - f0]; u = lb_(q['u']); m = lb_(q['hard']) * (1 - u) + np.clip((lb_(q['AY']) - yb) / lb_(q['gap']), 0, 1) * u; m *= lb_(q['dt'] > -1.8); im = im + m[..., None] * lb_(q['rho']) + lb_(gq) + (lb_(q['dl']) if 'dl' in q else 0.); out[e0:e1] += im * w[..., None]; wo[e0:e1] += w; oa[e0:e1] += m * w
            del A
        jobs = []; wins = []
        for j in np.unique(lab[lab >= 0]):
            ys, xs = np.nonzero(lab == j); f = RL / RH; a0, a1, e0, e1 = max(0, int((xs.min() - 2) * f)), min(NF, int((xs.max() + 3) * f)), max(0, int((ys.min() - 2) * f)), min(NF, int((ys.max() + 3) * f))
            if a1 - a0 < 4 or e1 - e0 < 4: continue
            jobs.append((V[j]['i'], V[j]['C'], X - E0 + (a0 - GH) * RH, Y + 250 - N0 - (e0 - GH) * RH, e1 - e0, a1 - a0, V[j]['g'], V[j].get('p'))); wins.append((j, a0, a1, e0, e1))
        for (j, a0, a1, e0, e1), im in zip(wins, pool.imap(hd_piece, jobs, chunksize=2)):
            v = V[j]; w = mkw(lw(gb((lab == j).astype(np.float32), .55), a0, a1, e0, e1)); im = np.log(im.astype(np.float32) + 6); vl = lambda a: lw(a.astype(np.float32), a0, a1, e0, e1, v['c'], v['r0'])
            if 'm' in v: yb = gb(im.mean(-1), 1.2); u = vl(v['u']); m = vl(v['hard']) * (1 - u) + np.clip((vl(v['AY']) - yb) / vl(v['gap']), 0, 1) * u; m *= vl(v['dt']) > -2.; im = im + m[..., None] * v['rho']; oa[e0:e1, a0:a1] += m * w
            im = im + vl(v['f']); out[e0:e1, a0:a1] += im * w[..., None]; wo[e0:e1, a0:a1] += w
    t3 = time.time(); ok = wo > .02
    if dbg is None:                                                                         # もう使わないものを返す（1 升で 4 GB を超えていた）
        im = cand = lo_ = lpw = wpw = v = q = A = B = L_ = U = R_ = None; (V.clear() if not NEAR else None); h = {}; gh = mu = ws = wt = cf = R = RI = P = dR = lR = dm = lm = None; G.pop('img', None); G.pop('gi', None); G.pop('sh', None); slim()
    for e0, e1 in BD: out[e0:e1] /= np.maximum(wo[e0:e1], 1e-5)[..., None]; oa[e0:e1] /= np.maximum(wo[e0:e1], 1e-5)
    ap = cv2.resize(oa[GH:GH + NH, GH:GH + NH], (NH // 2, NH // 2), interpolation=cv2.INTER_AREA); del wo, oa
    # どれにも写っていない所: まわりの舗装から写し取る（12 cm で探し、6 cm の絵を写す）
    hf = NF // 2; half = cv2.resize(out, (hf, hf), interpolation=cv2.INTER_AREA); lb = cv2.resize(lab.astype(np.float32), (hf, hf), interpolation=cv2.INTER_NEAREST).astype(int); f2 = cv2.resize(ft.astype(np.uint8), (hf, hf), interpolation=cv2.INTER_NEAREST) > 0; ok2 = cv2.resize(ok.astype(np.uint8), (hf, hf), interpolation=cv2.INTER_AREA) > 0; good = ok2 & (lb != -1) & ~f2; lf2 = cv2.resize(lw(RF.astype(np.float32)), (hf, hf), interpolation=cv2.INTER_AREA); rs = (half - lf2).mean(-1); kk = cv2.getStructuringElement(2, (9, 9)); rm = np.where(good, rs, 0).astype(np.float32); dk = cv2.morphologyEx(rm, cv2.MORPH_CLOSE, kk) - rm; pt = cv2.dilate(((rm > .30) & good).astype(np.uint8), cv2.getStructuringElement(2, (11, 11))) > 0; ds = (dk > .30) & (rm < -.27) & good & ~pt; ds = cv2.dilate(ds.astype(np.uint8), np.ones((5, 5), np.uint8)) > 0; good &= ~ds; flat = cv2.blur((np.abs(rm) > .33).astype(np.float32), (9, 9)) < .04; cl = cv2.resize(np.minimum(cu, 9.), (hf, hf), interpolation=cv2.INTER_LINEAR) < 1.7; hole = ~good & ~(cv2.erode(f2.astype(np.uint8), np.ones((9, 9), np.uint8)) > 0); src = good & cl & flat & (cv2.erode((~f2).astype(np.uint8), np.ones((7, 7), np.uint8)) > 0); lf = lw(RF.astype(np.float32))
    if hole.any() and src.sum() > 2000:
        nn, _ = fill_holes(half, lf2, hole, src); hh = np.zeros((NF, NF), bool)
        for e0, e1 in BD:                                                                  # 写し元は穴ではない所だけなので、その場で書きかえてよい
            ys, xs = np.mgrid[e0:e1, 0:NF]; q = nn[np.minimum(ys // 2, hf - 1), np.minimum(xs // 2, hf - 1)]; k_ = q >= 0; hh[e0:e1] = k_
            if k_.any(): sy, sx = np.minimum(q // hf * 2 + ys % 2, NF - 1)[k_], np.minimum(q % hf * 2 + xs % 2, NF - 1)[k_]; out[e0:e1][k_] = out[sy, sx] - lf[sy, sx] + lf[e0:e1][k_]
        ok |= hh; keep = []
        for e0, e1 in BD:                                                                  # 写した所のふちをなじませる
            f0, f1 = max(0, e0 - 8), min(NF, e1 + 8); s = gb(hh[f0:f1].astype(np.float32), 1.2); e = ((s > .1) & (s < .9))[..., None]; r_ = np.where(e, gb(out[f0:f1], 1.2) * .6 + out[f0:f1] * .4, out[f0:f1])[e0 - f0:e1 - f0]; keep.append((e0, e1, r_)); (out.__setitem__(slice(keep[0][0], keep[0][1]), keep[0][2]), keep.pop(0)) if len(keep) > 1 else None
        for e0, e1, r_ in keep: out[e0:e1] = r_
    del lf; im = np.empty((NF, NF, 3), np.uint8)
    for e0, e1 in BD: im[e0:e1] = np.clip(np.exp(out[e0:e1]) - 6, 0, 255).astype(np.uint8)
    del out; im[~ok] = 0
    if not ok.all():                                                                       # まだ空いている所（建物の下など）は、周りの色からなだらかに
        q_ = NF // 4; w_ = cv2.resize(ok.astype(np.float32), (q_, q_), interpolation=cv2.INTER_AREA); l_ = cv2.resize(im, (q_, q_), interpolation=cv2.INTER_AREA).astype(np.float32) / np.maximum(w_, 1e-3)[..., None]; l_ = np.clip(F.pushpull(np.where(w_[..., None] > .05, l_, 0), (w_ > .05).astype(np.float32) * w_), 0, 255).astype(np.uint8)
        for e0, e1 in BD: u_ = cv2.warpAffine(l_, np.float32([[.25, 0, -.375], [0, .25, (e0 + .5) * .25 - .5]]), (NF, e1 - e0), flags=17, borderMode=cv2.BORDER_REPLICATE); k_ = ~ok[e0:e1]; im[e0:e1][k_] = u_[k_]
    im = im[GH:GH + NH, GH:GH + NH]
    q = int(MG / RL); cl = kd[q:-q, q:-q]
    if os.environ.get('GRAW'): cv2.imwrite(p_ + '_r.webp', im, [cv2.IMWRITE_WEBP_QUALITY, 95]); np.savez_compressed(p_ + '_r.npz', ap=(np.clip(ap, 0, 1) * 255).astype(np.uint8), ft=ft[q:-q, q:-q])
    im = clean(im, ft[q:-q, q:-q], cl, ap, None, (lab == -3)[q:-q, q:-q]); im = recolor(im, cl, (S['ft'] > 0)[q:-q, q:-q], ch(RF)[q:-q, q:-q], gb(pk_, 1.)[q:-q, q:-q]); ec = lambda a: a[q:-q, q:-q]; EV = [tuple(ec(a) for a in e) for e in EV]; SU = [ec(a) for a in SU]; fq = (S['ft'] > 0)[q:-q, q:-q]
    if dbg is not None or os.environ.get('GRAW'): np.savez(OUT + f'/log/quiet_{X}_{Y}.npz', im=im, cl=cl, ft=fq, sun=np.stack(SU), src=ec(SRC), eu=ec(EU), ref=ec(REF), shade=cv2.resize(ap, (N - 2 * q, N - 2 * q), interpolation=cv2.INTER_AREA), n=len(EV), **{'dwb'[j] + str(i): a for i, e in enumerate(EV) for j, a in enumerate(e)})
    im = QT.quiet(im, cl, fq, EV, SU, ec(SRC), ec(EU), ec(REF), shade=cv2.resize(ap, (N - 2 * q, N - 2 * q), interpolation=cv2.INTER_AREA)); im, LA = LN.apply(im, X, Y, cl, fq, EV, SU); im = QT.repaint(im, PK.ortho_tile(X, Y, X + 250, Y + 250, 0, 'hr'), EV, SU, cl, lane=LA)
    if NEAR and V: import near as NR; im, ns = NR.paint(im, cl, X, Y, V, kd, ft, lab, tp, RF, pm=p['m']); cv2.imwrite(p_ + '_n.png', ns.astype(np.uint8) * 255); qm = int(MG / RL); im = EVN.apply(im, kd[qm:-qm, qm:-qm], ft[qm:-qm, qm:-qm] > 0)
    im = tuck(im, fq); cv2.imwrite(p_ + '.tmp.webp', im, [cv2.IMWRITE_WEBP_QUALITY, 92]); os.replace(p_ + '.tmp.webp', p_ + '.webp'); cv2.imwrite(p_ + '_c.png', cl); cv2.imwrite(p_ + '_s.png', np.where(lab >= 0, 4, lab + 4).astype(np.uint8)[q:-q, q:-q]); fr = ~ft; st = [round(float((lab[fr] == j).mean()), 2) for j in (-2, -3, -1)]
    # 5 cm 写真にあって、仕上げた路面にない物（車・人・日よけ）の図。B = 差、G = 木や影で分からない所
    lo = np.log(cv2.resize(im, (N - 2 * q, N - 2 * q), interpolation=cv2.INTER_AREA).astype(np.float32) + 6); df = np.abs((p['Lc'] + gp)[q:-q, q:-q] - lo).max(-1); un = (p['can'] | (p['have'] <= 0) | ft)[q:-q, q:-q]; cv2.imwrite(p_ + '_f.png', np.dstack([np.where(un, 0, np.clip(df * 200, 0, 255)), un * 255., (p['m'] * 255)[q:-q, q:-q]]).astype(np.uint8))
    print(X, Y, 'n', nv, 'pcrs/hr/hole', st, 'pano', round(float((lab[fr] >= 0).mean()), 2), 't', round(t1 - t0, 1), round(t2 - t1, 1), round(t3 - t2, 1), round(time.time() - t3, 1), 's MB', round(os.path.getsize(p_ + '.webp') / 1e6, 1), flush=True)
    if dbg is not None: dbg.update(reb=reb, cq=p['cq'][0], cc=p['cq'][1], cm=cm, wm=wm, kc=kc, P=P, pc=pc, pk=pk_, cl=kd, mp=mp, mh=mh, chg=chg, mx=mx, cx=cx, In=In, RI=RI, lt=lt, p=p, h=h, R=R, RF=RF, wr=wr, tp=tp, th=th, bgm=bgm, lab=lab, cu=cu, mu=mu, S=S, V=V)

def classes(X, Y, cl, In, p, h):
    """360° 写真から種類の分からない路面を、車道の幅・反射の強さ・植物の写り方（赤外線）で決める"""
    import props as PR
    R = PR.roads(); R = R[(np.abs(R[:, 0] - X - 125) < 160) & (np.abs(R[:, 1] - Y - 125) < 160) & (R[:, 3] > 0)]; rd = np.zeros((N, N), np.uint8)
    for x, y, a, w, _ in R: cv2.circle(rd, (int((x - X + MG) / RL), int((Y + 250 + MG - y) / RL)), max(2, int((w / 2 - .2) / RL)), 1, -1)
    ir = PK.ortho_tile(X - MG, Y - MG, X + 250 + MG, Y + 250 + MG, N, 'irc').astype(np.float32); nd = gb((ir[..., 2] - ir[..., 1]) / (ir[..., 2] + ir[..., 1] + 8), 1.); seen = (h['base'] > 0) & (h['near'] < .5); gr = lambda a: (a['base'] > .2) & (a['Lc'][..., 1] - a['Lc'][..., 2] > .06) & (a['Lc'][..., 1] - a['Lc'][..., 0] > .03); gp = (cl == 3) & seen & (nd < .07) & (gr(p) | gr(h)) & (cv2.dilate(rd, np.ones((17, 17), np.uint8)) > 0); gp = cv2.morphologyEx(gp.astype(np.uint8), cv2.MORPH_CLOSE, np.ones((5, 5), np.uint8)) > 0; cl = np.where(gp & (cl == 3), 1, cl)      # 緑にぬった自転車レーンは、草に見えても、赤外線では暗い
    k = cl > 0; lo = {c: np.median(In[cl == c]) if (cl == c).sum() > 400 else v for c, v in ((1, 95.), (2, 135.), (3, 195.))}
    g = np.where(seen, nd > .10, False) | (In > max(172., .5 * (lo[2] + lo[3]))); road = (rd > 0) & ~g | (~g & (In < .5 * (lo[1] + lo[2]) - 4) & (cv2.dilate(rd, np.ones((25, 25), np.uint8)) > 0)); o = np.where(g, 3, np.where(road, 1, 2)).astype(np.uint8); o = cv2.medianBlur(o, 5); return np.where(k, cl, o).astype(np.uint8)

def cut(U, cu, d, l0, border):
    h, w = U.shape; g = maxflow.GraphFloat(); nd = g.add_grid_nodes((h, w)); wx = np.zeros((h, w)); wy = np.zeros((h, w)); wx[:, :-1] = l0 + .5 * (d[:, :-1] + d[:, 1:]); wy[:-1] = l0 + .5 * (d[:-1] + d[1:]); g.add_grid_edges(nd, wx, np.array([[0, 0, 0], [0, 0, 1], [0, 0, 0]]), symmetric=True); g.add_grid_edges(nd, wy, np.array([[0, 0, 0], [0, 0, 0], [0, 1, 0]]), symmetric=True)
    if border: b = np.zeros((h, w), bool); b[[0, -1]] = 1; b[:, [0, -1]] = 1; U = np.where(b, 1e3, U)
    g.add_grid_tedges(nd, U, cu); g.maxflow(); return g.get_grid_segments(nd)

def lerp_win(a, v, z=0): o = np.zeros((v['n'], v['n']) + a.shape[2:], np.float32) + (v['L'] if a.ndim == 3 and a.shape[2] == 3 else z); o[v['sl']] = a[v['sg']]; return o

if __name__ == '__main__':
    if sys.argv[1] == 'table': table([tuple(map(int, a.split(','))) for a in sys.argv[2:]]); sys.exit()
    if sys.argv[1] == 'calib': calib([tuple(map(int, a.split(','))) for a in sys.argv[2:]]); sys.exit()
    for a in sys.argv[2:]:
        try: cell(*map(int, a.split(',')), int(sys.argv[1]))
        except Exception as e: import traceback; traceback.print_exc(); print('ERR', a, repr(e)[:200], flush=True)
    print('ALLDONE', flush=True)
