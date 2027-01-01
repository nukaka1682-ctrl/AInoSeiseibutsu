"""壁の本当の色を、たくさんの写真から決める。
1 枚の写真だけでは、夕方・日かげ・白とび・色かぶりで色が狂う。同じ壁はたいてい何枚もの写真に写っているので、
  写った色 = 壁の色 × その写真の明るさ・色かぶり（日なた・日かげは別）
として、壁の色と写真ごとの係数を、すべての写真と壁でいっしょに解く。写真そのものは残さない。
使い方: python3 couleurs.py <並列> points | mesure | resous   → d3/coul/X_Y.json {前の壁の番号: {h: [L, a, b, 枚数, ばらつき], b: 1 階の同じ物 か null}}"""
import sys, os, json, math, pickle
for k in ('OMP_NUM_THREADS', 'OPENBLAS_NUM_THREADS'): os.environ.setdefault(k, '1')
W = os.environ['WORK']; sys.path.insert(0, W + '/dev/pipeline')
import numpy as np, cv2, numba
from common import *
OUT = W + '/d3/coul'; cv2.setNumThreads(1); CX, CY, RA = 300., 600., 2900.
def cells(): return [tuple(map(int, f[:-8].split('_'))) for f in sorted(os.listdir(W + '/out/fac')) if f.endswith('.sig.npy') and math.hypot(int(f[:-8].split('_')[0]) + 125 - E0 - CX, int(f[:-8].split('_')[1]) + 125 - N0 - CY) < RA]

def points(a):
    """壁の上の、窓や店ではない点（1 段あたり 56 個まで）"""
    import ouvertures2 as O2
    X, Y = a; A = np.load(f'{W}/out/fac/{X}_{Y}.sig.npy'); F = pickle.load(open(f'{W}/out/fac/{X}_{Y}.pkl', 'rb')); q = f'{W}/d3/ouv/{X}_{Y}.json'; J = json.load(open(q)) if os.path.exists(q) else {}; P, ID, ZO, NN, ME = [], [], [], [], []; rg = np.random.default_rng(X * 7 + Y)
    for k, v in F.items():
        if not v or k >= len(A) or A[k][4] < 1.2: continue
        x, y, nx, ny, L, z0, z1 = map(float, A[k]); d = np.array([-ny, nx]); zg = np.asarray(v['zg'], float); g = lambda s: np.interp(s / L, np.linspace(0, 1, len(zg)), zg) if zg.ndim and len(zg) > 1 else np.full_like(s, float(zg.ravel()[0]) if zg.ndim else float(zg)); o = J.get(str(k)); h = z1 - float(np.mean(g(np.array([L / 2])))); B = [(e[1] - .18, e[2] - .18, e[3] + .18, e[4] + .22) for e in O2.sur(o) if not ((e[4] - e[2] > 5.4 or e[3] - e[1] > .8 * L and e[4] - e[2] > 4.6) and (e[3] - e[1]) * (e[4] - e[2]) > .22 * L * h)] if o else []            # 壁全体をおおう大きすぎる枠は、読みちがい
        for zo, (a0, a1) in enumerate((((4.3 if h > 6.3 else .4), min(h - .7, 22.)), (.35, 3.5))):
            if zo and h <= 6.3 or a1 - a0 < .6: continue
            n = 260; s = rg.uniform(.15, L - .15, n); z = rg.uniform(a0, a1, n) + g(s); ok = np.ones(n, bool)
            for b in B: ok &= ~((s > b[0]) & (s < b[2]) & (z > b[1]) & (z < b[3]))
            s, z = s[ok][:56], z[ok][:56]
            if len(s) < 14: continue
            p = np.array([x, y]) + np.outer(s - L / 2, d) + np.array([nx, ny]) * .02; P.append(np.c_[p, z]); ID.append(np.full(len(s), len(ME))); ME.append((k, zo, x, y, nx, ny, L))
    if not ME: return a, 0
    os.makedirs(OUT, exist_ok=True); np.savez(f'{OUT}/p_{X}_{Y}.npz', P=np.concatenate(P).astype(np.float32), I=np.concatenate(ID).astype(np.int32), M=np.array(ME, np.float64)); return a, len(ME)

@numba.njit(cache=True)
def voit(P, co, Cx, Cy, Cz, H, x0, y0):
    """壁の点からカメラまで、建物にさえぎられないか"""
    n = len(P); o = np.zeros(n, np.bool_); h, w = H.shape
    for i in range(n):
        dx, dy, dz = Cx - P[i, 0], Cy - P[i, 1], Cz - P[i, 2]; L = math.sqrt(dx * dx + dy * dy); ok = True; t = 1.7 / max(co[i], .15)          # 自分の建物の升目に引っかからない所から
        while t < L - .6:
            a = int(P[i, 0] + dx * t / L - x0); b = int(P[i, 1] + dy * t / L - y0)
            if 0 <= a < w and 0 <= b < h and H[b, a] > P[i, 2] + dz * t / L + .4: ok = False; break
            t += .8
        o[i] = ok
    return o

@numba.njit(cache=True)
def soleil_(P, sx, sy, sz, H, V, x0, y0):
    """0 = 日かげ、1 = 日なた、2 = 木のかげかもしれない"""
    n = len(P); o = np.zeros(n, np.int8); h, w = H.shape; l = math.sqrt(sx * sx + sy * sy)
    for i in range(n):
        t = 1.8; r = 1
        while t < 140:
            z = P[i, 2] + sz / l * t
            if z > 75: break
            a = int(P[i, 0] + sx / l * t - x0); b = int(P[i, 1] + sy / l * t - y0)
            if 0 <= a < w and 0 <= b < h:
                if H[b, a] > z: r = 0; break
                if V[b, a] > z: r = 2
            t += .9
        o[i] = r
    return o

@numba.njit(cache=True)
def nette(Q, r2):
    """いちばん多い色: まわりに仲間がいちばん多い点の、仲間の平均"""
    n = len(Q); b = -1; bi = 0
    for i in range(n):
        c = 0
        for j in range(n):
            d = (Q[i, 0] - Q[j, 0]) ** 2 * .6 + (Q[i, 1] - Q[j, 1]) ** 2 * 1.4 + (Q[i, 2] - Q[j, 2]) ** 2 * 1.4
            c += d < r2
        if c > b: b = c; bi = i
    k = np.zeros(n, np.bool_)
    for j in range(n): k[j] = (Q[bi, 0] - Q[j, 0]) ** 2 * .6 + (Q[bi, 1] - Q[j, 1]) ** 2 * 1.4 + (Q[bi, 2] - Q[j, 2]) ** 2 * 1.4 < r2
    return k

G_ = {}
def raster(k):
    x0, y0, x1, y1 = CX - 3000, CY - 3000, CX + 3000, CY + 3000; f = f'{OUT}/r_{k}.npy'
    if not os.path.exists(f):
        a = np.nan_to_num(ras_window(k, x0 + E0, y0 + N0, x1 + E0, y1 + N0) - H0, nan=-99.); s = a.shape[0] // 6000; a = a[::-1]; a = a.reshape(6000, s, 6000, s).max((1, 3)) if s > 1 else a; np.save(f, a.astype(np.float32))
    return np.load(f, mmap_mode='r'), x0, y0

def init():
    import facades as F, panolib as PL
    G_['P'] = F.poses(); G_['im'] = F.Images(nsd=2); G_['PL'] = PL; G_['H'], G_['x0'], G_['y0'] = raster('bld'); G_['V'] = raster('veg')[0]; M, P, I, CE = [], [], [], []; n = 0
    for c in cells():
        f = f'{OUT}/p_{c[0]}_{c[1]}.npz'
        if not os.path.exists(f): continue
        z = np.load(f); M.append(np.c_[z['M'], np.full(len(z['M']), len(CE))]); P.append(z['P']); I.append(z['I'] + n); n += len(z['M']); CE.append(c)
    G_['M'] = np.concatenate(M); G_['Q'] = np.concatenate(P).astype(np.float64); I = np.concatenate(I); G_['a'] = np.searchsorted(I, np.arange(n)); G_['b'] = np.searchsorted(I, np.arange(n), side='right'); G_['C'] = CE; from scipy.spatial import cKDTree; G_['T'] = cKDTree(G_['M'][:, 2:4])

LIN = ((np.arange(256) / 255.) ** 2.2).astype(np.float32)
def photo(i):
    """写真 1 枚 → [(壁の段, 日なたか, log 色 3 つ, 点の数, 割合, 重さ)…]"""
    import teintes as TE
    P, M = G_['P'], G_['M']; C = P['C'][i]; pid = P['ids'][i]; R = P['R'][i]; W_ = G_['T'].query_ball_point(C[:2], 42.); S = TE.sol(pid); o = []; L = []
    for w in W_:
        m = M[w]; v = C[:2] - m[2:4]; d = float(v @ m[4:6])
        if d < 1.6: continue
        if d / max(np.hypot(*v) - m[6] / 2, 1.) < .22 and d / np.hypot(*v) < .22: continue
        L.append(w)
    if not L: return o
    im = cv2.imread(G_['PL'].ppath(G_['im'].meta(pid), 'sd'), cv2.IMREAD_REDUCED_COLOR_2)
    if im is None: return o
    PL = G_['PL']; m_ = G_['im'].meta(pid); sg = cv2.imread(f'{PL.SEG}/{pid[:2]}/{pid}.png', cv2.IMREAD_UNCHANGED); h, wd = im.shape[:2]; im = cv2.blur(im, (3, 3))
    if sg is None: return o
    sm = PL.self_mask(P['kind'][i], m=m_)
    idx = np.concatenate([np.arange(G_['a'][w], G_['b'][w]) for w in L]); wi = np.repeat(L, [G_['b'][w] - G_['a'][w] for w in L]); Q = G_['Q'][idx]; d = (Q - C) @ R; r = np.linalg.norm(d, axis=1); lo = np.arctan2(d[:, 0], d[:, 1]) / (2 * np.pi) + .5; la = .5 - np.arcsin(np.clip(d[:, 2] / r, -1, 1)) / np.pi; u, v = np.minimum((lo * wd).astype(int), wd - 1), np.minimum((la * h).astype(int), h - 1)
    c = im[v, u]; N = M[wi, 4:6]; co = ((C[:2] - Q[:, :2]) * N).sum(1) / r; a_, b_ = (la * PL.SEG_W / 2).astype(int), (lo * PL.SEG_W).astype(int); bon = sm[np.minimum(a_, sm.shape[0] - 1), np.minimum(b_, sm.shape[1] - 1)] < .3
    for e, f in ((0, 0), (-4, 0), (4, 0), (0, -4), (0, 4)): y_ = a_ + e - PL.SEG_Y0; g = (y_ >= 0) & (y_ < PL.SEG_H); z_ = sg[np.clip(y_, 0, PL.SEG_H - 1), (b_ + f) % PL.SEG_W]; bon &= g & (z_ >= 2) & (z_ <= 4)
    ok = bon & (r < 45) & (co > .2) & (c.max(1) < 249) & (c.max(1) > 7); ks = np.flatnonzero(ok)
    if not len(ks): return o
    ks = ks[voit(Q[ks], co[ks], C[0], C[1], C[2], G_['H'], G_['x0'], G_['y0'])]
    if not len(ks): return o
    st = np.zeros(len(ks), np.int8)
    if S is not None and S[2] > .05:
        f = (N[ks] @ S[:2]) > .06
        if f.any(): st[f] = soleil_(Q[ks][f], S[0], S[1], S[2], G_['H'], G_['V'], G_['x0'], G_['y0'])
    c = c[ks]; lab = cv2.cvtColor(np.float32(c)[None] / 255, cv2.COLOR_BGR2LAB)[0].astype(np.float64); W2 = wi[ks]; a = np.flatnonzero(np.r_[True, W2[1:] != W2[:-1]]); b = np.r_[a[1:], len(W2)]
    for p, q in zip(a, b):
        w = W2[p]; nt = G_['b'][w] - G_['a'][w]
        for s in (0, 1):
            k = np.flatnonzero(st[p:q] == s) + p
            if len(k) < max(8, .16 * nt): continue
            m = nette(lab[k], 100.)
            if m.sum() < 7: continue
            l = np.log(np.maximum(LIN[c[k][m]], 1e-4)).mean(0)[::-1]; o.append((w, s, *l, len(k), m.mean(), float(co[ks[k]].mean()) * min(1., 12. / float(r[ks[k]].mean()))))
    return o

def sol(i):
    """写真に写った地面の色 ÷ 航空写真の地面の色（対数）= その写真の明るさと色かぶり。日かげ・日なた別 → [写真, (r, g, b の中央値, 点の数) × 2]"""
    import teintes as TE, terre as TR
    P = G_['P']; C = P['C'][i]; pid = P['ids'][i]; R = P['R'][i]; PL = G_['PL']; m_ = G_['im'].meta(pid); o = np.full(8, np.nan); o[3] = o[7] = 0; S = TE.sol(pid); f = f'{PL.SEG}/{pid[:2]}/{pid}.png'
    if not os.path.exists(f): return o
    r, t = np.meshgrid([2.4, 3.1, 4., 5., 6.2, 7.6, 9.4, 11.6], np.arange(44) * 2 * np.pi / 44); Q = np.stack([C[0] + (r * np.cos(t)).ravel(), C[1] + (r * np.sin(t)).ravel(), np.full(r.size, C[2] - (2.285 if P['kind'][i] == 'X' else 1.95))], 1); d = (Q - C) @ R; l = np.linalg.norm(d, axis=1); lo = np.arctan2(d[:, 0], d[:, 1]) / (2 * np.pi) + .5; la = .5 - np.arcsin(np.clip(d[:, 2] / l, -1, 1)) / np.pi
    sg = cv2.imread(f, cv2.IMREAD_UNCHANGED); sm = PL.self_mask(P['kind'][i], m=m_); a_, b_ = (la * PL.SEG_W / 2).astype(int), (lo * PL.SEG_W).astype(int) % PL.SEG_W; ok = sm[np.minimum(a_, sm.shape[0] - 1), np.minimum(b_, sm.shape[1] - 1)] < .3
    for e, g in ((0, 0), (-9, 0), (9, 0), (0, -9), (0, 9)): y_ = a_ + e - PL.SEG_Y0; ok &= (y_ >= 0) & (y_ < PL.SEG_H) & (sg[np.clip(y_, 0, PL.SEG_H - 1), (b_ + g) % PL.SEG_W] <= 1)
    if ok.sum() < 12: return o
    Q = Q[ok]; la, lo = la[ok], lo[ok]; K = np.zeros((len(Q), 3)); E, N = Q[:, 0] + E0, Q[:, 1] + N0; c = np.stack([E // 250, N // 250], 1).astype(int)
    for X, Y in np.unique(c, axis=0):
        g = TR._lit(TR._coul, int(X) * 250, int(Y) * 250)
        if g is not None: k = (c[:, 0] == X) & (c[:, 1] == Y); K[k] = g[np.minimum(((Y * 250 + 250 - N[k]) * 4).astype(int), 999), np.minimum(((E[k] - X * 250) * 4).astype(int), 999)]
    im = cv2.imread(PL.ppath(m_, 'sd'), cv2.IMREAD_REDUCED_COLOR_4)
    if im is None: return o
    h, w = im.shape[:2]; im = cv2.blur(im, (3, 3)); q = im[np.minimum((la * h).astype(int), h - 1), np.minimum((lo * w).astype(int), w - 1)]; ok = (K.max(1) > 20) & (K.max(1) < 225) & (q.max(1) < 249) & (q.max(1) > 7); st = np.zeros(len(Q), np.int8)
    if S is not None and S[2] > .05: st = soleil_(Q, S[0], S[1], S[2], G_['H'], G_['V'], G_['x0'], G_['y0'])
    v = (np.log(np.maximum(LIN[q], 1e-4)) - 2.2 * np.log(np.maximum(K, 1) / 255))[:, ::-1] - np.log(TR.GAIN)
    for k in (0, 1):
        m = ok & (st == k)
        if m.sum() >= 10: o[k * 4:k * 4 + 3] = np.median(v[m], 0); o[k * 4 + 3] = m.sum()
    return o
def lot_sol(ks):
    R = []
    for i in ks:
        try: R.append(np.r_[i, sol(i)])
        except Exception as e: print('erreur', i, repr(e)[:200], flush=True)
    return np.array(R).reshape(-1, 9)

def lot(ks):
    R = []
    for i in ks:
        try: R += [(i, *q) for q in photo(i)]
        except Exception as e: print('erreur', i, repr(e)[:200], flush=True)
    return np.array(R, np.float64).reshape(-1, 9)

@numba.njit(cache=True)
def vue_ciel(P, N, H, x0, y0):
    """壁の点から見える空の割合（0〜1、壁の向きの半球の中）"""
    n = len(P); o = np.zeros(n); h, w = H.shape; R = np.array([2.2, 4., 6.5, 10., 15., 22., 32., 46., 64.])
    for i in range(n):
        t = 0.; k = 0.
        for a in (-1.15, -.6, 0., .6, 1.15):
            c, s = math.cos(a), math.sin(a); dx, dy = N[i, 0] * c - N[i, 1] * s, N[i, 0] * s + N[i, 1] * c; m = 0.
            for r in R:
                u, v = int(P[i, 0] + dx * r - x0), int(P[i, 1] + dy * r - y0)
                if 0 <= u < w and 0 <= v < h: m = max(m, (H[v, u] - P[i, 2]) / r)
            t += c * (1 - m / math.sqrt(1 + m * m)); k += c
        o[i] = t / k
    return o

def repere_sol(ph):
    """写真ごとの明るさと色かぶり（地面から）: [明るさ, r−g, b−g]。同じ人が続けて撮った前後 40 秒の写真で平均する"""
    q = {int(r[0]): r for r in np.load(OUT + '/sol.npy')}; P = G_['P']; PL = G_['PL']; D = PL.panos(); n = len(ph); g = np.full((n, 2, 3), np.nan); w = np.zeros((n, 2)); import datetime
    for a, i in enumerate(ph):
        r = q.get(int(i))
        for k in (0, 1):
            if r is not None and r[4 + 4 * k] >= 10: v = r[1 + 4 * k:4 + 4 * k]; g[a, k] = v.mean(), v[0] - v[1], v[2] - v[1]; w[a, k] = min(r[4 + 4 * k], 120)
    M = [D['M'][D['idx'][P['ids'][i]]] for i in ph]; t = np.array([datetime.datetime.fromisoformat(m['t'].replace('Z', '+00:00')).timestamp() for m in M]); z = np.array([str(m.get('who')) + str(m.get('cam')) for m in M]); o = g.copy()
    for u in np.unique(z):
        k = np.flatnonzero(z == u); k = k[np.argsort(t[k])]; a = np.searchsorted(t[k], t[k] - 40); b = np.searchsorted(t[k], t[k] + 40, side='right')
        for j, x, y in zip(k, a, b):
            v = k[x:y]; v = v if len(v) < 60 else v[np.argsort(np.abs(t[v] - t[j]))[:60]]
            for s in (0, 1):
                m = v[w[v, s] > 0]
                if len(m): o[j, s, 1:] = np.median(g[m, s, 1:], 0) if len(m) < 4 or not w[j, s] else .7 * np.median(g[m, s, 1:], 0) + .3 * np.clip(g[j, s, 1:], *np.percentile(g[m, s, 1:], [10, 90], axis=0))
    return o

def resous():
    """写った色 = 壁の色 A + 写真の係数 G（対数。明るさ 1 つと色み 2 つに分けて解く）。写真ごとに日なた・日かげの 2 つの係数を持ち、計算した日なた/日かげの見分けが色に合わない時は、もう一方に入れ直す。
    日なたは太陽の当たる角度、日かげは見える空の広さの分を、先に引いておく"""
    import scipy.sparse as sp_, scipy.sparse.linalg as sl, teintes as TE
    init(); O = np.load(OUT + '/obs.npy'); M = G_['M']; P = G_['P']; K = P['kind']; i, w, s = O[:, 0].astype(int), O[:, 1].astype(int), O[:, 2].astype(int); l = O[:, 3:6]; Y = np.c_[l.mean(1), l[:, 0] - l[:, 1], l[:, 2] - l[:, 1]]; w0 = np.sqrt(np.minimum(O[:, 6], 40) / 20) * (.3 + O[:, 7]) * (.25 + O[:, 8]); ty = np.select([K == 'X', K == 'Max'], [0, 1], 2); ph, pi = np.unique(i, return_inverse=True); n, nw = len(ph), len(M); N = len(Y)
    S = np.array([(lambda a: (0, 0, -1.) if a is None else tuple(a))(TE.sol(P['ids'][k])) for k in ph]); cs = (S[pi, :2] * M[w, 4:6]).sum(1); us = np.unique(w); q_ = np.zeros(nw); pt = np.concatenate([np.linspace(G_['a'][k], G_['b'][k] - 1, 4).astype(int) for k in us]); q_[us] = vue_ciel(G_['Q'][pt], np.repeat(M[us, 4:6], 4, 0), G_['H'], G_['x0'], G_['y0']).reshape(-1, 4).mean(1); ci = q_[w]
    F = np.stack([np.log(.22 + .78 * ci), np.log(.16 * (.3 + .7 * ci) + .84 * np.clip(cs, .06, 1))], 1); print('空の割合', np.percentile(ci, [5, 50, 95]).round(2), '入れ直し前の日なた', s.mean().round(2))
    # 色かぶりの見当: 同じ写真に写った地面 ÷ 航空写真の地面。日なたの壁は、日なたの地面より少しだけ空の青が少ない（CS）。日かげの壁と地面の差は、写真の種類ごとに解きながら決める
    k0 = ty[ph][:, None] * 2 + np.arange(2); st = s.copy(); A = np.zeros((nw, 3)); G = np.zeros((n, 2, 3)); e = np.zeros(N); q = w0.copy(); SG = (.13, .05, .05); SA = (.36, .17, .18); DS = (.35, .06, .06); CS = np.array([.025, -.035]); x = [None] * 3; GS = repere_sol(ph); a_ = np.isfinite(GS[..., 1]); mu = np.zeros(3); SP = np.array([[.35, .07, .065], [.55, .10, .10], [.50, .09, .09]])[ty[ph]][:, None].repeat(2, 1); SP[a_, 1:] = np.minimum(SP[a_, 1:], .055); print('地面で色かぶりの分かる写真', a_.any(1).mean().round(2), '日かげ', np.nanmedian(GS[:, 0], 0).round(3), '日なた', np.nanmedian(GS[:, 1], 0).round(3)); cst = np.zeros((6, 2)); cst[[1, 3, 5]] = CS; SP = SP.reshape(-1, 3); GS = GS.reshape(-1, 3); a_ = a_.ravel(); k0 = k0.ravel()
    gi = pi * 2 + s; v = Y - GS[gi]; ok = a_[gi]; z = []                          # 日なたと日かげの両方で見えた壁で、日かげの壁と地面の色みの差をじかに量る
    for t_ in range(3):
        m0, m1 = ok & (s == 0) & (ty[i] == t_), ok & (s == 1) & (ty[i] < 2); mo = lambda m: np.stack([np.bincount(w[m], w0[m] * v[m, c], nw) for c in range(3)], 1) / np.maximum(np.bincount(w[m], w0[m], nw), 1e-9)[:, None]; k = (np.bincount(w[m0], w0[m0], nw) > .5) & (np.bincount(w[m1], w0[m1], nw) > .5); d = (mo(m0) - mo(m1))[k]; d = d[np.abs(d[:, 1:]).max(1) < .6]; cst[t_ * 2] = np.median(d[:, 1:], 0) + CS if len(d) > 60 else np.nan; z.append(len(d))
    cst[np.isnan(cst[:, 0])] = np.nanmean(cst[[0, 2, 4]], 0); print('日かげの壁と地面の差', cst[[0, 2, 4]].round(3).tolist(), '壁', z)
    for it in range(10):
        r = Y.copy(); r[:, 0] -= F[np.arange(N), st]; gi = pi * 2 + st; tk = k0[gi]; d = r - (A[w] if it else 0); g0 = np.array([np.median(d[tk == k], 0) if (tk == k).sum() > 50 else np.median(d, 0) for k in range(6)]); pr = g0[k0]
        pr[a_, 1:] = GS[a_, 1:] + cst[k0[a_]]
        if it == 0: pr[~a_, 1:] = np.nanmedian(pr[a_, 1:], 0)
        for c in range(3):
            la, lg, ld = (SG[c] / SA[c]) ** 2, (SG[c] / SP[:, c]) ** 2, (SG[c] / DS[c]) ** 2; W_ = q; dA = np.bincount(w, W_, nw) + la; dG = np.bincount(gi, W_, 2 * n) + lg + ld; B = sp_.csr_matrix((W_, (w, gi)), (nw, 2 * n)); o = np.arange(2 * n) ^ 1; z = r[:, c] - pr[gi, c] - mu[c]; bA = np.bincount(w, W_ * z, nw); bG = np.bincount(gi, W_ * z, 2 * n); D = sp_.csr_matrix((np.full(2 * n, ld), (np.arange(2 * n), o)), (2 * n, 2 * n))
            T = sp_.diags(dG) - D - B.T @ sp_.diags(1 / dA) @ B; h = bG - B.T @ (bA / dA); g, _ = sl.cg(T, h, x0=x[c], rtol=1e-5, maxiter=400, M=sp_.diags(1 / dG)); x[c] = g; G[..., c] = (g + pr[:, c]).reshape(n, 2); A[:, c] = (bA - B @ g) / dA + mu[c]              # 壁の色を消去して、写真の係数だけの式を解く
        mu[1:] = np.median(A[us, 1:], 0)
        E = np.stack([np.abs(Y[:, 0] - F[:, k] - A[w, 0] - G[pi, k, 0]) for k in (0, 1)], 1); C_ = np.stack([np.hypot(*(Y[:, 1:] - A[w, 1:] - G[pi, k, 1:]).T) for k in (0, 1)], 1); E = np.hypot(E / SG[0], C_ / SG[1]); E[cs < .03, 1] = 99
        if it > 1: st = (E + np.where(np.arange(2)[None] == s[:, None], 0, 1.3)).argmin(1)                                            # 計算と違うほうにするには、はっきりした差が要る
        e = E[np.arange(N), st]; q = w0 / (1 + (e / 2.2) ** 2)
        print(it, 'ずれの中央値 %.2f（σ の何倍か）' % np.median(e), '入れ直し %.3f' % (st != s).mean(), '壁の明るさの幅', np.percentile(A[us, 0], [10, 90]).round(2), '色み', mu[1:].round(3), flush=True)
    V = G.reshape(-1, 3) - GS
    for k in range(6): m = a_ & (k0 == k); print('種類', k // 2, '日なた' if k % 2 else '日かげ', m.sum(), '解と地面の差', 'ばらつき', [round(float(1.48 * np.nanmedian(np.abs(V[m, c] - np.nanmedian(V[m, c])))), 3) for c in range(3)], '中央', np.nanmedian(V[m], 0).round(3))
    den = np.bincount(w, q, nw); nb = np.bincount(w, e < 3, nw); sp = np.bincount(w, q * e, nw) / np.maximum(den, 1e-9); so = G[ty[ph] == 0, 1]; gl = np.median(so, 0); print('日なたの色かぶり', gl.round(3), '日かげ', np.median(G[:, 0], 0).round(3), '写真', n, '壁', int((den > 0).sum()), '/', nw); R = np.c_[A[:, 0] - (A[:, 1] + A[:, 2]) / 3 + A[:, 1], A[:, 0] - (A[:, 1] + A[:, 2]) / 3, A[:, 0] - (A[:, 1] + A[:, 2]) / 3 + A[:, 2]]
    wb = np.array([gl[1], 0, gl[2]]); wb -= wb.mean(); np.savez(OUT + '/sol.npz', A=R, den=den, n=nb, sp=sp, wb=wb, M=M, ciel=q_); np.savez(OUT + '/gains.npz', ph=ph, G=G); ecrire(R, den, nb, sp, wb)

def ecrire(A, den, n, sp, wb, L=73.5):
    """壁の色 → sRGB の見た目（明るさの中央値が Lab の L になるように）"""
    M = G_['M']; a = A + wb; ok = den > .35
    # 写真から写真へ伝わって積もった、場所ごとの明るさのずれを取る: まわり 90 の壁の中央値を、街全体の中央値に近づける（色みは、地区ごとに本当に違うのでそのまま）
    from scipy.spatial import cKDTree
    for zo in (0, 1):
        k = np.flatnonzero(ok & (M[:, 1] == zo)); T = cKDTree(M[k, 2:4]); d, v = T.query(M[k, 2:4], k=min(90, len(k)), distance_upper_bound=260., workers=-1); q = np.concatenate([a[k], np.full((1, 3), np.nan)])[v]; m = np.nanmedian(q, 1); g = np.median(a[k], 0); dy = (m - g).mean(1, keepdims=True); a[k] -= .6 * dy; print('場所のずれ', zo, np.percentile(dy, [5, 50, 95]).round(2))
    lin = np.exp(a); Y = lin @ [.2126, .7152, .0722]; t = ((L + 16) / 116) ** 3; lin = lin * (t / np.median(Y[ok])); rgb = np.clip(lin, 0, 1.2) ** (1 / 2.2); lab = cv2.cvtColor(np.float32(np.minimum(rgb, 1))[None], cv2.COLOR_RGB2LAB)[0]; print('色の中央値', np.median(lab[ok], axis=0).round(1), '10%', np.percentile(lab[ok], 10, axis=0).round(1), '90%', np.percentile(lab[ok], 90, axis=0).round(1)); R = [{} for _ in G_['C']]
    for j in np.flatnonzero(ok): R[int(M[j, 7])].setdefault(str(int(M[j, 0])), {})['hb'[int(M[j, 1])]] = [round(float(v), 1) for v in lab[j]] + [int(n[j]), round(float(sp[j]), 2)]
    for c, r in zip(G_['C'], R): json.dump(r, open(f'{OUT}/{c[0]}_{c[1]}.json', 'w'))

if __name__ == '__main__':
    from multiprocessing import Pool
    N, cmd = int(sys.argv[1]), sys.argv[2]
    if cmd == 'points':
        with Pool(N) as p: R = [r for r in p.imap_unordered(points, [c for c in cells() if not os.path.exists(f'{OUT}/p_{c[0]}_{c[1]}.npz')])]; print(len(R), sum(r[1] for r in R))
    elif cmd in ('mesure', 'sol'):
        os.makedirs(OUT, exist_ok=True); raster('bld'); raster('veg'); init(); P = G_['P']; k = np.flatnonzero(P['use'] & (np.hypot(P['C'][:, 0] - CX, P['C'][:, 1] - CY) < 2850)); k = k[np.lexsort((P['C'][k, 1] // 60, P['C'][k, 0] // 60))]
        if len(sys.argv) > 3: a = [float(v) for v in sys.argv[3].split(',')]; k = k[np.hypot(P['C'][k, 0] - a[0], P['C'][k, 1] - a[1]) < a[2]]
        L = [k[q:q + 100] for q in range(0, len(k), 100)]; R = []; print(len(k), '枚', len(G_['M']), '段', flush=True)
        with Pool(N) as p:
            for j, r in enumerate(p.imap_unordered(lot if cmd == 'mesure' else lot_sol, L)):
                R.append(r)
                if j % 10 == 0: print(j, '/', len(L), sum(map(len, R)), flush=True)
        np.save(OUT + ('/obs.npy' if cmd == 'mesure' else '/sol_essai.npy' if len(sys.argv) > 3 else '/sol.npy'), np.concatenate(R))
    else: resous()
