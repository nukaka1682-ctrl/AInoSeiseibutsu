"""ポン・ヌフの側面の絵。川岸から撮った 360°写真（IGN Panoramax, 2026-05-07）31 枚を、点群で位置を合わせた姿勢（pontneuf_side.json）で
側面に投影し、何枚も重ねて 1 枚の細かい絵にする。  使い方: pontneuf_side.py make N S | shape | poses <N の姿勢> <S の姿勢>"""
import sys, os, json, time, numpy as np, cv2
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import *
import pontneuf as P, panolib as PL
JS = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'pontneuf_side.json'); TD, TA, TZ = P.TD, P.TA, P.TZ
w, h = int((TA[1] - TA[0]) * TD), int((TZ[1] - TZ[0]) * TD); Aw = TA[0] + (np.arange(w) + .5) / TD; Zh = TZ[1] - (np.arange(h) + .5) / TD; sgn = dict(N=1, S=-1)

def grid(side):
    """絵の画素 → 世界の点（軒・胸壁の出っ張り、東の端の広がりも入れる）"""
    A, Z = np.meshgrid(Aw, Zh); n = P.depth(side, A, Z); return np.concatenate([P.xy(A, sgn[side] * n), Z[..., None]], -1)

def frames(side, X):
    """[(写真の番号, 側面に投影した絵, 細かさ px/m (A ごと))]"""
    G = json.load(open(JS))['poses'][side]; M = {m['id']: m for m in PL.panos()['M']}; L = []
    for k, (C, R) in G.items():
        C, R = np.array(C), np.array(R).reshape(3, 3); im = cv2.imread(PL.get_pano(M[k], 'hd')); H, W = im.shape[:2]; u, v, _ = project_equirect(X.reshape(-1, 3), C, R, W, H); E = cv2.remap(im, (u - .5).reshape(h, w).astype(np.float32), (v - .5).reshape(h, w).astype(np.float32), cv2.INTER_LINEAR, borderMode=cv2.BORDER_WRAP)
        a = (C[:2] - P.C0) @ P.D; n = abs((C[:2] - P.C0) @ P.N) - P.HW; r = np.hypot(Aw - a, n); L.append((k, E, W / (2 * np.pi * r) * np.sqrt(n / r)))
    return sorted(L, key=lambda q: -q[2].max())

def flow(ref, im):
    """im → ref の小さなずれ（なめらか）。im を読む位置のずれ (px)"""
    g0, g1 = [cv2.createCLAHE(3., (24, 4)).apply(cv2.cvtColor(q, cv2.COLOR_BGR2GRAY)) for q in (ref, im)]; d = cv2.DISOpticalFlow_create(cv2.DISOPTICAL_FLOW_PRESET_MEDIUM); d.setFinestScale(1); f = np.clip(d.calc(g0, g1, None), -10, 10)
    return cv2.GaussianBlur(np.stack([cv2.blur(cv2.medianBlur(f[..., i].astype(np.float32), 5), (81, 61)) for i in (0, 1)], -1), (0, 0), 24)

def composite(side):
    """重ね合わせ: いちばん細かい写真を並べた絵を手本に、ほかの写真を少しずつずらして合わせ、細かさの重みで平均する（人・車など多数と違う所は弱く）"""
    L = frames(side, grid(side)); below = Zh[:, None] < P.deck(Aw)[None] + P.PH + .25; K = np.stack([q[2] for q in L]); best = K.argmax(0); m = below.astype(np.float32)
    def tone(im, ref, sg):                                                                                  # 明るさ・色を手本にそろえる
        im, ref = np.maximum(im, 0), np.maximum(ref, 0); r = np.clip(np.log((ref + 8) / (im + 8)), -1.5, 1.5); d = np.maximum(cv2.GaussianBlur(m, (0, 0), sg), 1e-3); return (im + 8) * np.exp(np.stack([cv2.GaussianBlur(r[..., c] * m, (0, 0), sg) / d for c in range(3)], -1)) - 8
    base = L[len(L) // 2][1].astype(np.float32); T = [np.clip(tone(E.astype(np.float32), base, TD * 10), 0, 255) for _, E, _ in L]; B = [cv2.GaussianBlur((best == i).astype(np.float32)[None].repeat(h, 0), (0, 0), TD * .7) for i in range(len(L))]; s = sum(B); out = sum(t * (b / s)[..., None] for t, b in zip(T, B))
    for it in range(2):
        S = []; acc = np.zeros((h, w, 3), np.float32); W_ = np.zeros((h, w), np.float32); u8 = lambda q: np.clip(q, 0, 255).astype(np.uint8); yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
        for (k, E, rho), t in zip(L, T):
            wt = (rho / K.max(0)) ** 5
            if wt.max() < .02: continue
            f = flow(u8(out), u8(t)); u = tone(cv2.remap(t, xx + f[..., 0], yy + f[..., 1], cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE), out, TD * 3); S.append((u, wt)); acc += u * wt[None, :, None]; W_ += wt[None]
        mu = acc / W_[..., None]; acc[:] = 0; W_[:] = 0
        for u, wt in S: q = wt[None] / (1 + (cv2.GaussianBlur(np.abs(u - mu).max(-1), (0, 0), 2.) / 22) ** 4); acc += u * q[..., None]; W_ += q
        out = acc / np.maximum(W_, 1e-4)[..., None]
    return np.clip(out, 0, 255).astype(np.uint8)

STONE = dict(N=np.array([146., 163., 174.]), S=np.array([148., 166., 178.]))                            # くもりの日の石の色 (BGR)。れんがは「石との比」が写真と同じになるので決めなくてよい
def wallmask(side):
    m = np.zeros((h, w), np.uint8); f = lambda r: np.round(np.array([[(a - TA[0]) * TD, (TZ[1] - z) * TD] for a, z in np.array(r)])).astype(np.int32)
    for _, _, ps in P.face(side):
        for p in ps:
            q = np.zeros((h, w), np.uint8); cv2.fillPoly(q, [f(p.exterior.coords)], 1); [cv2.fillPoly(q, [f(i.coords)], 0) for i in p.interiors]; m |= q
    return m

def recolor(im, side):
    """日かげの青みを取る: 石が決まった色になるように、色ごとの倍率を A に沿ってなめらかに掛ける。れんがは少しだけ鮮やかにする（カメラが暗い所の色を弱めるため）"""
    f = im.astype(np.float32); m = cv2.erode(wallmask(side), np.ones((7, 7), np.uint8)) * (Zh[:, None] > 136.5); Lb = cv2.cvtColor(cv2.GaussianBlur(f, (0, 0), 1.5) / 255., cv2.COLOR_BGR2Lab); xs = np.arange(-112, 112, 4.); T = []
    for x in xs:
        c0, c1 = max(0, int((x - 11 - TA[0]) * TD)), min(w, int((x + 11 - TA[0]) * TD)); k = m[:, c0:c1] > 0; a = Lb[:, c0:c1, 1][k]; v = f[:, c0:c1][k]; t = v[(a < np.percentile(a, 45))]; T.append(np.median(t, 0))
    T = cv2.GaussianBlur(np.array(T, np.float32), (1, 0), 1.) if False else np.stack([cv2.GaussianBlur(np.array(T, np.float32)[:, i:i + 1], (0, 0), 1.6)[:, 0] for i in range(3)], 1); g = np.stack([np.interp(Aw, xs, STONE[side][i] / T[:, i]) for i in range(3)], 1)[None]
    o = f * g; L = cv2.cvtColor(np.clip(o, 0, 330).astype(np.float32) / 255., cv2.COLOR_BGR2Lab); sm = cv2.GaussianBlur(L[..., 1], (0, 0), 2.); r = np.clip((sm - 6) / 8, 0, 1); L[..., 1] += r * (4 + .35 * (L[..., 1] - 8)); L[..., 2] += r * (3 + .25 * (L[..., 2] - 12)); L[..., 0] -= r * 3.
    L[..., 0] = np.where(L[..., 0] > 82, 82 + (L[..., 0] - 82) * .5, L[..., 0]); return np.clip(cv2.cvtColor(L.astype(np.float32), cv2.COLOR_Lab2BGR) * 255, 0, 255), T

def make(side):
    raw = f'{OUT}/pontneuf_raw_{side}.png'
    if not os.path.exists(raw): cv2.imwrite(raw, composite(side))
    o, T = recolor(cv2.imread(raw), side); top = ((TZ[1] - P.deck(Aw) - P.PH + .06) * TD).astype(int); yy = np.maximum(np.arange(h)[:, None], top[None]); o = o[yy, np.arange(w)[None]].astype(np.uint8)       # 胸壁の上は、いちばん上の列をのばす（空の色が入らないように）
    cv2.imwrite(f'{OUT}/pontneuf_{side}.png', o); return o

def shape(side):
    """アーチと抜き穴の輪かくを、絵の色の変わり目に合わせて測る"""
    from scipy.optimize import minimize
    im = cv2.imread(f'{OUT}/pontneuf_raw_{side}.png'); L = cv2.GaussianBlur(cv2.cvtColor((im / 255.).astype(np.float32), cv2.COLOR_BGR2Lab), (0, 0), 2.2); L[..., 0] *= .8; R = dict(arch=[], hole=[])
    smp = lambda q: cv2.remap(L, ((q[:, 0] - TA[0]) * TD - .5).astype(np.float32)[None], ((TZ[1] - q[:, 1]) * TD - .5).astype(np.float32)[None], cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)[0]
    def score(l, close):
        l = np.r_[l, l[:1]] if close else l; s = np.r_[0, np.cumsum(np.hypot(*np.diff(l, axis=0).T))]; u = np.arange(0, s[-1], .12); q = np.c_[np.interp(u, s, l[:, 0]), np.interp(u, s, l[:, 1])]; t = np.gradient(q, axis=0); t /= np.linalg.norm(t, axis=1)[:, None] + 1e-9; n = np.c_[-t[:, 1], t[:, 0]]; k = (q[:, 1] > 134.6) & (q[:, 0] > TA[0] + .5) & (q[:, 0] < TA[1] - .5); q, n = q[k], n[k]
        return float(np.mean(sum(np.minimum(np.linalg.norm(smp(q + n * d) - smp(q - n * d), axis=1), 26) for d in (.08, .16, .3)))) / 3
    for j, q in enumerate(P.arch(side)):
        best = (-1e9,)
        for da in (-.3, 0, .3):
            x0 = np.r_[q[0] + da, q[1] + da, q[2], q[4]]; f = lambda x: -score(P.arch_line((x[0], x[1], x[2], q[3], x[3])), False) + 6 * max(0, abs(x[3] - 2.05) - .15) + .3 * (abs(x[0] - q[0]) + abs(x[1] - q[1]) + abs(x[2] - q[2])); o = minimize(f, x0, method='Nelder-Mead', options=dict(initial_simplex=np.r_[[x0], x0 + np.diag([.3, .3, .2, .08])], maxiter=400, xatol=.01, fatol=.01)); best = max(best, (-o.fun, *o.x))
        R['arch'].append([round(best[1], 2), round(best[2], 2), round(best[3], 2), q[3], round(best[4], 2)]); print(side, 'arch', R['arch'][-1], round(best[0], 1), 'was', q)
    for q in P.hole(side):
        best = (-1e9,)
        for da in (-.2, 0, .2):
            x0 = np.array(q) + [da, 0, 0, 0]; f = lambda x: -score(P.hole_line(x), True) + .3 * abs(x[0] - q[0]) + .5 * abs(x[1] - q[1]); o = minimize(f, x0, method='Nelder-Mead', options=dict(initial_simplex=np.r_[[x0], x0 + np.diag([.2, .15, .2, .2])], maxiter=400, xatol=.01, fatol=.01)); best = max(best, (-o.fun, *o.x))
        R['hole'].append([round(float(v), 2) for v in best[1:]]); print(side, 'hole', R['hole'][-1], round(best[0], 1), 'was', q)
    return R

def overlay(side, im):
    O = im.copy()
    for l in [P.arch_line(q) for q in P.arch(side)] + [np.r_[k, k[:1]] for k in map(P.hole_line, P.hole(side))] + [np.c_[Aw[::48], P.deck(Aw[::48]) + d] for d in (P.ZP, P.ZL1, P.ZL2, P.ZW)]: cv2.polylines(O, [np.round(np.c_[(l[:, 0] - TA[0]) * TD, (TZ[1] - l[:, 1]) * TD]).astype(np.int32)], False, (0, 255, 255), 1, cv2.LINE_AA)
    return O

if __name__ == '__main__':
    if sys.argv[1] == 'make':
        for s in sys.argv[2:] or 'NS': t = time.time(); make(s); print(s, round(time.time() - t), 's')
    elif sys.argv[1] == 'shape':
        j = json.load(open(JS)); j['shape'] = {s: shape(s) for s in 'NS'}; json.dump(j, open(JS, 'w'))
    elif sys.argv[1] == 'poses':                                                                            # 仮の番号の姿勢を、写真の正式な番号で保存する
        I = [m['id'] for m in PL.panos()['M']]; j = json.load(open(JS)); j['poses'] = {s: {next(i for i in I if i.startswith(k)): [np.round(v[0], 3).tolist(), np.round(v[1], 6).tolist()] for k, v in json.load(open(f)).items()} for s, f in zip('NS', sys.argv[2:4])}; json.dump(j, open(JS, 'w'))
