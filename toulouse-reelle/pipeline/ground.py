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
import panolib as PL, facades as F, facades_run as FR, sun, tone as T, fetch_ortho as FO
import pack as PK
cv2.setNumThreads(1)
GD = OUT + '/gnd'; RL = .25; NH = 4096; RH = 250 / NH; MG = 16; N = int((250 + 2 * MG) / RL); GH = int(round(MG / RH)); NF = NH + 2 * GH
BG = np.ones(20, np.float32); BG[[0, 1]] = 0; BG[9] = .1; BG[3] = .7                        # 地面でない度合い
SL = .6 / RL                                                                               # 大きな濃淡と細かい模様の境（画素）
CAL = dict(a=[1., 1., 1.], b=[0., 0., 0.])                                                  # 20 cm 写真の色 → 5 cm 写真の色
G = {}; PW = 2.5e-4                                                                         # PW: 街全体の平均の色の重み

def gb(a, s):
    """ぼかし。大きいものは縮めて計算する"""
    if s <= 6: return cv2.GaussianBlur(a, (0, 0), s)
    k = 2
    while s / k > 6: k *= 2
    h, w = a.shape[:2]; H, W = -(-h // k) * k, -(-w // k) * k; b = cv2.copyMakeBorder(a, 0, H - h, 0, W - w, cv2.BORDER_REPLICATE); b = cv2.GaussianBlur(cv2.resize(b, (W // k, H // k), interpolation=cv2.INTER_AREA), (0, 0), s / k); return cv2.resize(b, (W, H), interpolation=cv2.INTER_LINEAR)[:h, :w]

if os.path.exists(sun.SD + '/calib.json'): CAL = json.load(open(sun.SD + '/calib.json'))

soft = lambda a, k: k * np.tanh(a / k)
def nblur(I, m, s):
    """無効な所を除いたぼかし"""
    a = gb(I * (m[..., None] if I.ndim == 3 else m), s); w = gb(m, s); return a / np.maximum(w, 1e-4)[..., None] if I.ndim == 3 else a / np.maximum(w, 1e-4), w

# ---------------------------------------------------------------- 360° 写真
def proj(C, R, X, Y, Z, W0):
    d = np.stack([X - C[0], Y - C[1], Z - C[2]], -1) @ R; r = np.linalg.norm(d, axis=-1); return np.arctan2(d[..., 0], d[..., 1]), (.5 - np.arcsin(np.clip(d[..., 2] / np.maximum(r, 1e-6), -1, 1)) / np.pi) * W0 / 2

def ipm(C, R, img, x0, y1, n, m, res, z, st=8, inter=cv2.INTER_LINEAR):
    """写真を地形に投影する。左上 (x0, y1)、m 行 n 列、res m/px"""
    gx = x0 + (np.arange(0, n + st, st) + .5) * res; gy = y1 - (np.arange(0, m + st, st) + .5) * res; X, Y = np.meshgrid(gx, gy); W = img.shape[1]; lon, v = proj(C, R, X, Y, z(X, Y), W)
    M = np.float32([[1 / st, 0, 0], [0, 1 / st, 0]]); up = lambda a: cv2.warpAffine(a.astype(np.float32), M, (n, m), flags=17, borderMode=cv2.BORDER_REPLICATE)
    lo = np.arctan2(up(np.sin(lon)), up(np.cos(lon))); return cv2.remap(img, (lo / (2 * np.pi) + .5) * W - .5, up(v) - .5, inter, borderMode=cv2.BORDER_WRAP)

def dtm(X, Y, m=MG + 4):
    g = F.fill_nan(ras_window('gnd', X - m, Y - m, X + 250 + m, Y + 250 + m)).astype(np.float32) - H0; g = gb(cv2.medianBlur(g, 5), 1.0); x0, y1 = X - m - E0, Y + 250 + m - N0
    return lambda x, y: cv2.remap(g, ((x - x0) / .5 - .5).astype(np.float32), ((y1 - y) / .5 - .5).astype(np.float32), cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)

def one_low(i):
    """1 枚の写真 → 25 cm の地面の絵と有効範囲"""
    P, z, sc, img = G['P'], G['z'], G['sc'], G['img']; C = P['C'][i].copy(); R = P['R'][i]; X = P['kind'][i] == 'X'; rad = 13.0 if X else 9.5; h = 2.80 if X else G['h'].get(i, 2.2); C[2] = float(z(np.array([[C[0]]]), np.array([[C[1]]]))[0, 0]) + h; pid = P['ids'][i]; sd = img.get(pid, 'sd'); sg = cv2.imread(f"{PL.SEG}/{pid[:2]}/{pid}.png", cv2.IMREAD_UNCHANGED)
    if sd is None or sg is None: return None
    n = int(2 * rad / RL); x0 = round((C[0] - rad) / RL) * RL; y1 = round((C[1] + rad) / RL) * RL; k = 3; a = cv2.resize(ipm(C, R, sd[0], x0, y1, n * k, n * k, RL / k, z, 6), (n, n), interpolation=cv2.INTER_AREA)
    full = np.full((PL.SEG_W // 2, PL.SEG_W), 13, np.uint8); full[PL.SEG_Y0:PL.SEG_Y0 + PL.SEG_H] = sg; b = np.maximum(BG[full], cv2.dilate(PL.self_mask(P['kind'][i]), np.ones((9, 9), np.uint8))); b = cv2.dilate((b * 255).astype(np.uint8), np.ones((5, 5), np.uint8)); lb = ipm(C, R, full, x0, y1, n, n, RL, z, 6, cv2.INTER_NEAREST); bad = ipm(C, R, b, x0, y1, n, n, RL, z, 6).astype(np.float32) / 255
    gx = x0 + (np.arange(n) + .5) * RL; gy = y1 - (np.arange(n) + .5) * RL; XX, YY = np.meshgrid(gx, gy); r = np.hypot(XX - C[0], YY - C[1]); s = 2; Q = np.stack([XX[::s, ::s], YY[::s, ::s], z(XX[::s, ::s], YY[::s, ::s]) + .1], -1).reshape(-1, 3); vis = ~sc.blocked(Q, np.broadcast_to(C, Q.shape), eps=.05); vis = cv2.resize(vis.reshape(XX[::s, ::s].shape).astype(np.float32), (n, n), interpolation=cv2.INTER_LINEAR)
    ok = (r < rad) * vis * np.clip(1.25 - bad * 1.6, 0, 1); ok[ok < .4] = 0
    return dict(i=i, x0=x0, y1=y1, n=n, a=a, ok=ok.astype(np.float16), r=r.astype(np.float16), C=C, lb=lb, rad=rad, X=X)

def init(X, Y):
    B, W, C = FR.charts_of(X, Y); G.update(P=F.poses(), z=dtm(X, Y), sc=F.Scene(B, X, Y, m=30), img=F.Images(nsd=6, nhd=2), X=X, Y=Y); P = G['P']; M = PL.panos(); c = P['C']; k = np.nonzero((np.abs(c[:, 0] + E0 - X - 125) < 185) & (np.abs(c[:, 1] + N0 - Y - 125) < 185) & (P['kind'] != 'X') & P['use'])[0]; h = c[k, 2] - G['z'](c[k, 0][None], c[k, 1][None])[0] if len(k) else np.zeros(0); col = np.array([str(M['M'][M['idx'][P['ids'][i]]]['col']) for i in k]); G['h'] = {i: float(np.clip(np.median(h[col == col[j]]), 1.4, 3.0)) for j, i in enumerate(k)}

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
    i, C, x0, y1, m, n, gain = a; P, z, img = G['P'], G['z'], G['img']; L = ground_img(P['ids'][i]); R = P['R'][i]
    gx = x0 + (np.arange(n) + .5) * RH; gy = y1 - (np.arange(m) + .5) * RH; r = np.hypot(gx[None] - C[0], gy[:, None] - C[1]); W0 = L[0].shape[1]; dens = W0 / (2 * np.pi) * (C[2] - float(z(np.array([[C[0]]]), np.array([[C[1]]]))[0, 0])) / np.maximum(r * r + 6, 1) * RH; lev = np.clip(np.log2(np.maximum(dens, 1e-3)) + .2, 0, len(L) - 1); l0, l1 = int(lev.min()), int(math.ceil(lev.max())); acc = np.zeros((m, n, 3), np.float32); wa = np.zeros((m, n), np.float32)
    for l in range(l0, l1 + 1):
        w = np.clip(1 - np.abs(lev - l), 0, 1).astype(np.float32)
        if w.max() > 0: acc += ipm(C, R, L[l], x0, y1, n, m, RH, z, 16).astype(np.float32) * w[..., None]; wa += w
    return np.clip((acc / np.maximum(wa, 1e-3)[..., None] + 6) * np.exp(gain) - 6, 0, 255).astype(np.uint8)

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

PRIOR = sun.SD + '/ground_prior.json'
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
    ft = PK.foot_mask(X - MG, Y - MG, X + 250 + MG, Y + 250 + MG, RL, B); return dict(g=g, b=b, v=v, top=top, tb=ob(b), crop=cr, hb=cr(hb), hv=cr(np.where(hv > 60, 0, hv)), ft=ft)

def aerial(kind, X, Y, S):
    """航空写真 1 種類。L: 対数の絵、Lc: 影を直した絵、m: 影の濃さ、can: 木、near: 建物のそば、細かい計算用の A, S, rho, d"""
    a = PK.ortho_tile(X - MG, Y - MG, X + 250 + MG, Y + 250 + MG, N, kind); have = (a.max(-1) > 0).astype(np.float32); L = np.log(a.astype(np.float32) + 6)
    if kind == 'hr': L = L * np.float32(CAL['a']) + np.float32(CAL['b'])
    az, el, D = sun.best(kind, X, Y); dt = S['crop'](sun.shadow(S['top'], S['g'], az, el, .5)); db = S['crop'](sun.shadow(S['tb'], S['g'], az, el, .5)); dt, db = np.maximum(dt, -9), np.maximum(db, -9)
    cv = S['hv']; ex = (2 * a[..., 1].astype(np.float32) - a[..., 0] - a[..., 2]); gr = gb((ex > 14).astype(np.float32), 1.5) > .5; can = cv2.dilate((cv > 1.8).astype(np.uint8), np.ones((5, 5), np.uint8)) > 0; can |= gr & (cv2.dilate((cv > 1.5).astype(np.uint8), cv2.getStructuringElement(2, (17, 17))) > 0)
    ft = S['ft'] > 0; fe = cv2.dilate(S['ft'], cv2.getStructuringElement(2, (9, 9))) > 0; rb = 3.0 if kind == 'hr' else .5; hn = cv2.dilate(S['hb'], cv2.getStructuringElement(2, (int(2 * rb / RL) | 1,) * 2)); near = np.clip((hn - 2.5) / 3, 0, 1) if kind == 'hr' else fe.astype(np.float32)
    base = have * ~can * ~fe; Y_ = L.mean(-1); lit = base * (dt < -.8); shd = base * (dt > .8); A, wA = nblur(L, lit, 3 / RL); Sh, wS = nblur(L, shd, 3 / RL); w = np.minimum(wA, wS); w = np.where(w > .04, w, 0); r0 = np.float32(D['ratio'] if D.get('ratio') else [.5, .62, .62]); r0 = r0 * (np.float32(CAL['a']) if kind == 'hr' else 1)
    rho = (gb((A - Sh) * w[..., None], 12 / RL) + r0 * .004) / (gb(w, 12 / RL) + .004)[..., None]; rho = np.clip(rho, .1, 1.4); sup = np.clip((w - .04) / .08, 0, 1)
    # 影のふち: 絵の明るさから、影の濃さを読む
    AY, SY = A.mean(-1), Sh.mean(-1); SY = np.where(wS > .03, SY, AY - rho.mean(-1)); AY = np.where(wA > .03, AY, SY + rho.mean(-1)); gap = np.maximum(AY - SY, .2); al = np.clip((AY - Y_) / gap, 0, 1); hard = np.clip(dt / .7 + .5, 0, 1); band = np.clip(1.6 - np.abs(dt), 0, 1); veg = np.clip((dt - np.maximum(db, 0)) / .5, 0, 1) * (dt > -.3); u = np.maximum(band, veg); m = hard * (1 - u) + al * u; m = np.where(dt < -1.8, 0, m) * have
    Lc = L + m[..., None] * rho; return dict(a=a, L=L, Lc=Lc, m=m, can=can, near=near, fe=fe, have=have, AY=AY, gap=gap, rho=rho, dt=dt, u=u, hard=hard, base=base, grn=gr, vs=gb((veg * (dt > db)).astype(np.float32), 2.))

def calib(cells):
    """2 種類の航空写真の色の対応を、両方で日なたの地面から求める（街全体で 1 組）"""
    CAL.update(a=[1., 1., 1.], b=[0., 0., 0.]); U = []; V = []
    for X, Y in cells:
        B, _, _ = FR.charts_of(X, Y); S = geometry(X, Y, B); p, h = aerial('pcrs', X, Y, S), aerial('hr', X, Y, S); k = (p['base'] * h['base'] * (p['dt'] < -1) * (h['dt'] < -1) * (h['near'] < .1)) > 0; f = lambda q: gb(q['L'], 3)[k][::29]; U.append(f(h)); V.append(f(p))
    U, V = np.concatenate(U), np.concatenate(V); a, b = [], []
    for j in range(3):
        k = np.ones(len(U), bool)
        for _ in range(6): s = V[k, j].std() / U[k, j].std() * .5 + .5 * np.polyfit(U[k, j], V[k, j], 1)[0]; o = np.median(V[k, j] - s * U[k, j]); e = np.abs(V[:, j] - s * U[:, j] - o); k = e < .18
        a.append(float(s)); b.append(float(o))
    json.dump(dict(a=a, b=b), open(sun.SD + '/calib.json', 'w')); print('calib', np.round(a, 3), np.round(b, 3), 'n', len(U), 'resid', round(float(np.median(e)), 3))

def reference(p, h, mp=None, mh=None):
    """影のない、車のない「大きな濃淡」の見本。戻り値: 見本、確かさ、それぞれの写真の一時的な物の度合い"""
    cp = p['base'] * (1 - .8 * p['m']); ch = h['base'] * (1 - .8 * h['m']) * (1 - .9 * h['near']) * .7; s = .5 / RL; lp, wp = nblur(p['Lc'], p['base'] + 1e-3, s); lh, wh = nblur(h['Lc'], h['base'] + 1e-3, s); w = cp + ch; mix = (lp * cp[..., None] + lh * ch[..., None]) / np.maximum(w, 1e-3)[..., None]
    from scipy.ndimage import distance_transform_edt
    q = mix[tuple(distance_transform_edt(w < .05, return_distances=False, return_indices=True))]; bgm = np.stack([T.big_median(q[..., j], int(6 / RL)) for j in range(3)], -1); bgm = gb(bgm, 2)
    fp, _ = nblur(p['Lc'], p['base'] + 1e-3, 1.1); fh, _ = nblur(h['Lc'], h['base'] + 1e-3, 1.1); K = np.ones((3, 3), np.uint8); lo, hi = cv2.erode(fh, K), cv2.dilate(fh, K); d = np.maximum(np.maximum(lo - fp, fp - hi), 0).max(-1); both = (p['base'] > 0) & (h['base'] > 0) & (h['near'] < .5); D = np.clip((d - .10) / .16, 0, 1) * both; ep, eh = np.abs(fp - bgm).max(-1), np.abs(fh - bgm).max(-1)
    tp = D * np.clip((ep - eh) / .12 + .5, 0, 1); th = D * np.clip((eh - ep) / .12 + .5, 0, 1); f = lambda t: np.clip(cv2.dilate(gb(t.astype(np.float32), 1.2), np.ones((3, 3), np.uint8)) * 1.6, 0, 1); tp, th = f(tp), f(th); tp[p['base'] == 0] = 0; th[h['base'] == 0] = 0
    if mp is not None: tp, th = np.maximum(tp, mp), np.maximum(th, mh)
    cp, ch = cp * (1 - .97 * tp), ch * (1 - .97 * th); bt = np.minimum(cp, ch); dl = (gb((lp - lh) * bt[..., None], 8 / RL) / (gb(bt, 8 / RL) + .02)[..., None]).astype(np.float32); h['Lc'] = h['Lc'] + dl; w = cp + ch; mix = (p['Lc'] * cp[..., None] + h['Lc'] * ch[..., None]); R = gb(mix, SL) / np.maximum(gb(w, SL), 1e-4)[..., None]; return R, np.clip(gb(w, SL) * 2, 0, 1), tp, th, bgm

_so = None
def fill_holes(img, guide, hole, src, gw=2., levels=5, iters=4, seed=7):
    """img (float32 h,w,3)。戻り値: 各画素の写し元 (h,w) と絵"""
    global _so
    if _so is None: _so = ctypes.CDLL(os.path.dirname(os.path.abspath(__file__)) + '/native/fill.so'); _so.fill.argtypes = [ctypes.c_int, ctypes.c_int, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_float, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_int, ctypes.c_int, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_uint32]; _so.fill.restype = None
    h, w = hole.shape; I = np.ascontiguousarray(img, np.float32); Q = np.ascontiguousarray(guide, np.float32); H, S = np.ascontiguousarray(hole, np.uint8), np.ascontiguousarray(src, np.uint8); nn = np.full((h, w), -1, np.int32); o = np.empty_like(I); _so.fill(w, h, I.ctypes.data, Q.ctypes.data, gw, H.ctypes.data, S.ctypes.data, levels, iters, nn.ctypes.data, o.ctypes.data, seed); return nn, o

def cell(X, Y, n, dbg=None):
    p_ = f'{GD}/{X}_{Y}'; os.makedirs(GD, exist_ok=True)
    if os.path.exists(p_ + '.webp') and dbg is None: print('skip', X, Y, flush=True); return
    t0 = time.time(); B, _, _ = FR.charts_of(X, Y); P = F.poses(); c = P['C']; M = PL.panos(); k = np.nonzero((np.abs(c[:, 0] + E0 - X - 125) < 138) & (np.abs(c[:, 1] + N0 - Y - 125) < 138) & P['use'])[0]
    x0, y1 = X - MG - E0, Y + 250 + MG - N0; S = geometry(X, Y, B); ft = S['ft'] > 0
    with ThreadPoolExecutor(8) as ex, Pool(n, init, (X, Y)) as pool:
        fu = [ex.submit(PL.get_pano, M['M'][M['idx'][P['ids'][i]]], 'sd') for i in k]; fv = pool.map_async(one_low, k.tolist(), chunksize=4); p = aerial('pcrs', X, Y, S); h = aerial('hr', X, Y, S); import cars as CS; mk_ = lambda q, k: cv2.dilate(np.clip((CS.mask(k, X, Y, q, S) - .5) / .25, 0, 1).astype(np.float32), np.ones((3, 3), np.uint8)); mp, mh = mk_(p, 'pcrs'), mk_(h, 'hr'); R, wr, tp, th, bgm = reference(p, h, mp, mh); V = [v for v in fv.get() if v is not None]; t1 = time.time()
        for v in V: v['L'] = np.log(v['a'].astype(np.float32) + 6); v['c'] = int(round((v['x0'] - x0) / RL)); v['r0'] = int(round((y1 - v['y1']) / RL)); c0, r0, nn = v['c'], v['r0'], v['n']; a0, a1, e0, e1 = max(0, c0), min(N, c0 + nn), max(0, r0), min(N, r0 + nn); v['sg'] = np.s_[e0:e1, a0:a1]; v['sl'] = np.s_[e0 - r0:e1 - r0, a0 - c0:a1 - c0]
        V = [v for v in V if (v['ok'] > .5).sum() > 40 and v['sg'][0].stop > v['sg'][0].start and v['sg'][1].stop > v['sg'][1].start]; nv = len(V)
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
            for v, gi in zip(V, g): v['g'] = gi.astype(np.float32); v['L'] = v['L'] + v['g']
        # 多数決（車・人のない路面）
        cp = p['base'] * (1 - .9 * tp) * (1 - .5 * p['m']); mu = None
        for it in range(4):
            q = cp * .8; q = q / (1 + (np.abs(p['Lc'] - mu).max(-1) / .16) ** 2) ** 2 if mu is not None else q; s = p['Lc'] * q[..., None]; ws = q.copy()
            for v in V:
                sg, sl = v['sg'], v['sl']; q = v['ok'][sl].astype(np.float32) / (1 + (v['r'][sl].astype(np.float32) / 7) ** 2)
                if mu is not None: q = q / (1 + (np.abs(v['L'][sl] - mu[sg]).max(-1) / .16) ** 2) ** 2
                s[sg] += v['L'][sl] * q[..., None]; ws[sg] += q
            mu = s / np.maximum(ws, 1e-4)[..., None]
        wm = np.clip(ws * 4, 0, 1); lm, _ = nblur(mu, wm + 1e-4, SL); wi = (wr ** 2).astype(np.float32); In, _ = intensity(X, Y)
        if In is not None: lt = np.clip(gb(((p['base'] * (p['m'] < .15) * (1 - tp) + h['base'] * (h['m'] < .15) * (1 - h['near']) * (1 - th)) > .3).astype(np.float32), 1.5) * 1.5, 0, 1); ts = np.clip(1.3 * np.where(p['base'] > 0, p['vs'], h['vs']), 0, 1); RI = spread(R, wi * (lt + (1 - lt) * (.02 * (1 - ts) + .0003 * ts)) * ~cv2.dilate(S['ft'], np.ones((5, 5), np.uint8)).astype(bool), In)
        else:
            RI = R * wi[..., None]; wj = wi.copy(); lt = wr
            for sg_ in (3, 8, 24, 80): q = .02 ** (sg_ ** .5 / 3); RI = RI + gb(R * wi[..., None], sg_ / RL) * q; wj = wj + gb(wi, sg_ / RL) * q
            RI /= np.maximum(wj, 1e-9)[..., None]
        dm = lm - RI; dl = dm.mean(-1, keepdims=True); dm = np.clip(dl, -.12, .12) + np.clip(dm - dl, -.025, .025); dR = R - RI; lR = dR.mean(-1, keepdims=True); free = lt[..., None]; R = RI + (soft(lR, .22) + soft(dR - lR, .045)) * (1 - free) + dR * free; ex = np.maximum(R[..., 0] - R[..., 1] + .06, 0) * (1 - lt) * .85; de = np.maximum(R[..., 1] - R[..., 2] - .0, 0) * (1 - lt) * .6; R = R - np.stack([ex, de * .5, -de * .5], -1); RF = R * wr[..., None] + (RI + dm * np.clip(gb(wm, SL) * 1.5, 0, 1)[..., None]) * (1 - wr[..., None]); have = np.maximum(wr, gb(wm, SL)); hp = lambda L, m: nblur(L, m, .7)[0] - nblur(L, m, 3.)[0]; hm = hp(mu, wm + 1e-3); dif = lambda L, m, r: cv2.blur(np.abs(hp(L, m + 1e-3) - r).max(-1), (5, 5))
        # それぞれの写真の「悪さ」
        lp, _ = nblur(p['Lc'], p['base'] * (1 - .9 * tp) + 1e-3, SL); gp = RF - lp; gp[wr < .02] = 0; lh, _ = nblur(h['Lc'], h['base'] * (1 - .9 * th) + 1e-3, SL); gh = RF - lh; gh[wr < .02] = 0; HOLE = 2.7
        up = np.where(p['have'] > 0, .35 + 4 * p['can'] + 2.4 * (p['fe'] & ~ft) + 2.6 * tp + .15 * p['m'], 9.); uh = np.where(h['have'] > 0, 1.15 + 4 * h['can'] + 1.8 * h['near'] + 2.6 * th, 9.); lab = np.full((N, N), -1, np.int32); cu = np.full((N, N), HOLE, np.float32); cf = RF.copy(); l0 = .30
        cand = [(-2, up.astype(np.float32), p['Lc'] + gp, None), (-3, uh.astype(np.float32), h['Lc'] + gh, None)]
        for j, v in enumerate(V):
            m = v['ok'].astype(np.float32); d0, _ = nblur(lerp_win(RF, v) - v['L'], m + 1e-3, SL); d0 = np.clip(d0, -1.6, 1.6); v['f'] = d0; v['L'] = v['L'] + d0; v['U'] = np.where(m > .4, .72 + (v['r'].astype(np.float32) / v['rad']) ** 1.6 * (.8 if v['X'] else 1.2) + 2.4 * np.clip(dif(v['L'], m, lerp_win(hm, v)) - .04, 0, .6) + 1.2 * (1 - m) + (0 if v['X'] else .1), 9.).astype(np.float32); cand.append((j, v['U'], v['L'], v))
        for sw in range(2):
            for j, U, L_, v in cand:
                sg, sl = (v['sg'], v['sl']) if v else (np.s_[:, :], np.s_[:, :]); U = U[sl]; cu_ = cu[sg]
                if np.maximum(cu_ - U, 0).sum() < 8: continue
                if not v and sw == 0 and j == -2: t = U < cu_ - .5
                else: t = cut(U, cu_, np.where(lab[sg] == -1, .15, np.minimum(np.abs(cf[sg] - L_[sl]).max(-1) * 3, 1.5)).astype(np.float32), l0, bool(v)) & (U < 8)
                if t.any(): lab[sg] = np.where(t, j, lab[sg]); cu[sg] = np.where(t, U, cu_); cf[sg] = np.where(t[..., None], L_[sl], cf[sg])
        for j in np.unique(lab[lab >= 0]):
            if (lab == j).sum() < 24: cu[lab == j] = HOLE; lab[lab == j] = -1
        t2 = time.time()
        # 本番の細かさ: 選んだ写真を貼る
        out = np.zeros((NF, NF, 3), np.float32); wo = np.zeros((NF, NF), np.float32); lw = lambda a, a0=0, a1=NF, e0=0, e1=NF, ox=0, oy=0: cv2.warpAffine(a, np.float32([[RH / RL, 0, (a0 + .5) * RH / RL - .5 - ox], [0, RH / RL, (e0 + .5) * RH / RL - .5 - oy]]), (a1 - a0, e1 - e0), flags=17, borderMode=cv2.BORDER_REPLICATE); mkw = lambda a: np.clip((a - .5) * 2.6 + .5, 0, 1) + 1e-4 * (a > .05)
        BD = [(e, min(NF, e + 420)) for e in range(0, NF, 420)]                               # 大きい絵は、帯に分けて計算する（メモリの節約）
        for j, q, gq in ((-2, p, gp), (-3, h, gh)):
            if not (lab == j).any(): continue
            wl = gb((lab == j).astype(np.float32), .55); A = PK.ortho_tile(X - GH * RH, Y - GH * RH, X + 250 + GH * RH, Y + 250 + GH * RH, NF, 'pcrs' if j == -2 else 'hr')
            for e0, e1 in BD:
                lb_ = lambda a: lw(a.astype(np.float32), 0, NF, e0, e1); w = mkw(lb_(wl))
                if w.max() <= 0: continue
                f0, f1 = max(0, e0 - 6), min(NF, e1 + 6); im = np.log(A[f0:f1].astype(np.float32) + 6)
                if j == -3: im = im * np.float32(CAL['a']) + np.float32(CAL['b'])
                yb = gb(im.mean(-1), .8)[e0 - f0:e1 - f0]; im = im[e0 - f0:e1 - f0]; u = lb_(q['u']); m = lb_(q['hard']) * (1 - u) + np.clip((lb_(q['AY']) - yb) / lb_(q['gap']), 0, 1) * u; m *= lb_(q['dt'] > -1.8); im = im + m[..., None] * lb_(q['rho']) + lb_(gq); out[e0:e1] += im * w[..., None]; wo[e0:e1] += w
            del A
        jobs = []; wins = []
        for j in np.unique(lab[lab >= 0]):
            ys, xs = np.nonzero(lab == j); f = RL / RH; a0, a1, e0, e1 = max(0, int((xs.min() - 2) * f)), min(NF, int((xs.max() + 3) * f)), max(0, int((ys.min() - 2) * f)), min(NF, int((ys.max() + 3) * f))
            if a1 - a0 < 4 or e1 - e0 < 4: continue
            jobs.append((V[j]['i'], V[j]['C'], X - E0 + (a0 - GH) * RH, Y + 250 - N0 - (e0 - GH) * RH, e1 - e0, a1 - a0, V[j]['g'])); wins.append((j, a0, a1, e0, e1))
        for (j, a0, a1, e0, e1), im in zip(wins, pool.imap(hd_piece, jobs, chunksize=2)):
            v = V[j]; w = mkw(lw(gb((lab == j).astype(np.float32), .55), a0, a1, e0, e1)); im = np.log(im.astype(np.float32) + 6) + lw(v['f'].astype(np.float32), a0, a1, e0, e1, v['c'], v['r0']); out[e0:e1, a0:a1] += im * w[..., None]; wo[e0:e1, a0:a1] += w
    t3 = time.time(); ok = wo > .02
    for e0, e1 in BD: out[e0:e1] /= np.maximum(wo[e0:e1], 1e-5)[..., None]
    del wo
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
    im = im[GH:GH + NH, GH:GH + NH]; cv2.imwrite(p_ + '.tmp.webp', im, [cv2.IMWRITE_WEBP_QUALITY, 92]); os.replace(p_ + '.tmp.webp', p_ + '.webp')
    # 路面の種類（車道・歩道・土）の多数決と、どの写真を使ったか
    vt = np.zeros((3, N, N), np.float32)
    for v in V:
        for q, l in enumerate((0, 1, 9)): vt[q][v['sg']] += (v['lb'][v['sl']] == l) * v['ok'][v['sl']]
    cl = np.where(vt.sum(0) > .3, vt.argmax(0) + 1, 0).astype(np.uint8)
    if In is not None: cl = classes(X, Y, cl, In, p, h)
    q = int(MG / RL); cv2.imwrite(p_ + '_c.png', cl[q:-q, q:-q]); cv2.imwrite(p_ + '_s.png', np.where(lab >= 0, 4, lab + 4).astype(np.uint8)[q:-q, q:-q]); fr = ~ft; st = [round(float((lab[fr] == j).mean()), 2) for j in (-2, -3, -1)]
    # 5 cm 写真にあって、仕上げた路面にない物（車・人・日よけ）の図。B = 差、G = 木や影で分からない所
    lo = np.log(cv2.resize(im, (N - 2 * q, N - 2 * q), interpolation=cv2.INTER_AREA).astype(np.float32) + 6); df = np.abs((p['Lc'] + gp)[q:-q, q:-q] - lo).max(-1); un = (p['can'] | (p['have'] <= 0) | ft)[q:-q, q:-q]; cv2.imwrite(p_ + '_f.png', np.dstack([np.where(un, 0, np.clip(df * 200, 0, 255)), un * 255., (p['m'] * 255)[q:-q, q:-q]]).astype(np.uint8))
    print(X, Y, 'n', nv, 'pcrs/hr/hole', st, 'pano', round(float((lab[fr] >= 0).mean()), 2), 't', round(t1 - t0, 1), round(t2 - t1, 1), round(t3 - t2, 1), round(time.time() - t3, 1), 's MB', round(os.path.getsize(p_ + '.webp') / 1e6, 1), flush=True)
    if dbg is not None: dbg.update(In=In, RI=RI, lt=lt, p=p, h=h, R=R, RF=RF, wr=wr, tp=tp, th=th, bgm=bgm, lab=lab, cu=cu, mu=mu, S=S, V=V)

def classes(X, Y, cl, In, p, h):
    """360° 写真から種類の分からない路面を、車道の幅・反射の強さ・植物の写り方（赤外線）で決める"""
    import props as PR
    R = PR.roads(); R = R[(np.abs(R[:, 0] - X - 125) < 160) & (np.abs(R[:, 1] - Y - 125) < 160) & (R[:, 3] > 0)]; rd = np.zeros((N, N), np.uint8)
    for x, y, a, w, _ in R: cv2.circle(rd, (int((x - X + MG) / RL), int((Y + 250 + MG - y) / RL)), max(2, int((w / 2 - .2) / RL)), 1, -1)
    ir = PK.ortho_tile(X - MG, Y - MG, X + 250 + MG, Y + 250 + MG, N, 'irc').astype(np.float32); nd = gb((ir[..., 2] - ir[..., 1]) / (ir[..., 2] + ir[..., 1] + 8), 1.); seen = (h['base'] > 0) & (h['near'] < .5); k = cl > 0; lo = {c: np.median(In[cl == c]) if (cl == c).sum() > 400 else v for c, v in ((1, 95.), (2, 135.), (3, 195.))}
    g = np.where(seen, nd > .10, False) | (In > max(172., .5 * (lo[2] + lo[3]))); road = (rd > 0) & ~g | (~g & (In < .5 * (lo[1] + lo[2]) - 4) & (cv2.dilate(rd, np.ones((25, 25), np.uint8)) > 0)); o = np.where(g, 3, np.where(road, 1, 2)).astype(np.uint8); o = cv2.medianBlur(o, 5); return np.where(k, cl, o).astype(np.uint8)

def cut(U, cu, d, l0, border):
    h, w = U.shape; g = maxflow.GraphFloat(); nd = g.add_grid_nodes((h, w)); wx = np.zeros((h, w)); wy = np.zeros((h, w)); wx[:, :-1] = l0 + .5 * (d[:, :-1] + d[:, 1:]); wy[:-1] = l0 + .5 * (d[:-1] + d[1:]); g.add_grid_edges(nd, wx, np.array([[0, 0, 0], [0, 0, 1], [0, 0, 0]]), symmetric=True); g.add_grid_edges(nd, wy, np.array([[0, 0, 0], [0, 0, 0], [0, 1, 0]]), symmetric=True)
    if border: b = np.zeros((h, w), bool); b[[0, -1]] = 1; b[:, [0, -1]] = 1; U = np.where(b, 1e3, U)
    g.add_grid_tedges(nd, U, cu); g.maxflow(); return g.get_grid_segments(nd)

def lerp_win(a, v): o = np.zeros((v['n'], v['n']) + a.shape[2:], np.float32) + (v['L'] if a.ndim == 3 and a.shape[2] == 3 else 0); o[v['sl']] = a[v['sg']]; return o

if __name__ == '__main__':
    if sys.argv[1] == 'table': table([tuple(map(int, a.split(','))) for a in sys.argv[2:]]); sys.exit()
    if sys.argv[1] == 'calib': calib([tuple(map(int, a.split(','))) for a in sys.argv[2:]]); sys.exit()
    for a in sys.argv[2:]:
        try: cell(*map(int, a.split(',')), int(sys.argv[1]))
        except Exception as e: import traceback; traceback.print_exc(); print('ERR', a, repr(e)[:200], flush=True)
    print('ALLDONE', flush=True)
