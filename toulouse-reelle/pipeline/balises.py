"""車止めの種類を写真で見分ける。見つけた「杭」の中には、柵の足・自転車をつなぐ輪・ごみ箱・木などが混ざっている。
種類: b ふつうの杭、w 頭の白い杭（横断歩道のわき）、t 細長い杭（飾りの玉つき）、j 白い樹脂の杭、v 貸し自転車の台、c 太く短い石の杭、x 歩道の柵（× の筋かい）の足、r 柵・手すりの柱、h 自転車をつなぐ輪、n そのほか
使い方: balises.py sheet out.jpg X,Y [個数]   見本を並べる（番号つき）
        balises.py feat 手で付けた札.txt out.npz | train out.npz [札]   学習（balnet.npz）
        balises.py run 数 X,Y …               out/bal/X_Y.json = [[x, y（L93）, 種類, 確からしさ, 白さ…], …]（props.py の車止めと同じ順）"""
import sys, os
for k in ('OMP_NUM_THREADS', 'OPENBLAS_NUM_THREADS'): os.environ.setdefault(k, '1')
import json, math, time, numpy as np, cv2
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import *
import facades as F, panolib as PL
cv2.setNumThreads(1)
BD_ = OUT + '/bal'; HERE = os.path.dirname(os.path.abspath(__file__)); NET = HERE + '/balnet.npz'; KS = 'bwtjvcxrhn'; PX = 128; PW_ = 3.
WIN = ((128, 128, 98.5, 98.5, 1.18), (128, 128, 71., 71., 1.42), (128, 128, 190., 112., 1.07)); NF = 1280 * len(WIN)       # 切りぬき 3 種類: 画素の幅・高さ、横と縦の 1 m の画素数、上端の高さ（m）。3 つ目はまん中だけ（幅 0.67 m。となりの杭を数えないため）
def posts(X, Y):
    """ゲームに置く車止め（props.py の結果）"""
    p = f'{OUT}/prop/{X}_{Y}.json'; return [dict(x=q[0] - E0, y=q[1] - N0, z=q[2] - H0, h=q[3], t=q[4]) for q in json.load(open(p))['post']] if os.path.exists(p) else []

def crops(X, Y, k=3, L=None, side=None, win=None):
    """杭ごとに、近い写真から k 枚まで切りぬく → (杭の一覧, [(番号, 距離, [絵, 絵], 種類の写真, 日付)])"""
    L = posts(X, Y) if L is None else L; P = F.poses(); D = PL.panos(); C = P['C']; I = np.flatnonzero(P['use'] & (C[:, 0] > X - E0 - 14) & (C[:, 0] < X - E0 + 264) & (C[:, 1] > Y - N0 - 14) & (C[:, 1] < Y - N0 + 264)); jobs = {}; out = []; n = np.zeros(len(L), int)
    if not len(I) or not L: return L, out
    for a, q in enumerate(L):
        d = np.hypot(C[I, 0] - q['x'], C[I, 1] - q['y'])
        for i in [int(I[j]) for j in np.argsort(d + np.where(P['kind'][I] == 'X', 0, .8)) if 1.9 < d[j] < 11][:k * 2]: jobs.setdefault(i, []).append(a)
    for i, A in sorted(jobs.items(), key=lambda t: -len(t[1])):
        A = [a for a in A if n[a] < k]
        if not A: continue
        m = D['M'][D['idx'][P['ids'][i]]]; f = PL.get_pano(m, 'sd'); im = cv2.imread(f) if f else None
        if im is None: continue
        h, w = im.shape[:2]; c, R = C[i], P['R'][i]
        for a in A:
            q = L[a]; v = np.array([q['x'] - c[0], q['y'] - c[1]]); d = float(np.hypot(*v)); t = np.array([v[1], -v[0]]) / d; T = []; q = q if side is None else dict(q, x=q['x'] + t[0] * side[a], y=q['y'] + t[1] * side[a])
            for pw, ph, ppm, ppv, top in win or WIN:
                s = (np.arange(pw) - pw / 2 + .5) / ppm; z = q['z'] + top - (np.arange(ph) + .5) / ppv; G = np.stack([np.broadcast_to(q['x'] + t[0] * s, (ph, pw)), np.broadcast_to(q['y'] + t[1] * s, (ph, pw)), np.broadcast_to(z[:, None], (ph, pw))], -1) - c; G /= np.linalg.norm(G, axis=-1, keepdims=True); e = G @ R; x = ((np.arctan2(e[..., 0], e[..., 1]) / (2 * np.pi) + .5) % 1) * w - .5; y = (.5 - np.arcsin(np.clip(e[..., 2], -1, 1)) / np.pi) * h - .5; T.append(cv2.remap(im, x.astype(np.float32), y.astype(np.float32), cv2.INTER_LINEAR, borderMode=cv2.BORDER_WRAP))
            
            if not win: T[0][:, :26] = 110; T[0][:, -26:] = 110
            out.append((a, d, T, str(P['kind'][i]), str(m['t'])[:10])); n[a] += 1        # 1 つ目は杭だけ（幅 0.77 m）、2 つ目はまわりもふくめて 1.8 m 四方
    return L, out

def prof(im):
    """杭だけの絵から、まん中の縦の線の明るさ（胴の明るさとの比）・色・まわりとの差を、高さごとに測る（頭の白い帯・細さを見るため）"""
    g = np.log(im.astype(np.float32) + 8); y = g @ np.float32([.11, .59, .30]); r0, r1 = 45, 110; best = None                # 高さ 0.72〜0.06 m
    for c in range(54, 75, 2):
        m = y[r0:r1, c - 2:c + 3].mean(1); q = np.abs(m - .5 * (y[r0:r1, c - 13:c - 8].mean(1) + y[r0:r1, c + 9:c + 14].mean(1))).mean()
        if best is None or q > best[0]: best = (q, c)
    c = best[1]; b = g[:, c - 2:c + 3].mean(1); s = .5 * (g[:, c - 13:c - 8].mean(1) + g[:, c + 9:c + 14].mean(1)); n = .5 * (g[:, c - 6:c - 3].mean(1) + g[:, c + 4:c + 7].mean(1)); k = lambda a: a.reshape(32, 4, -1).mean((1, 2)); b0 = np.median(b[60:105] @ np.float32([.11, .59, .30])); l = np.float32([.11, .59, .30])
    return np.concatenate([k((b @ l - b0)[:, None]), k((b[:, 2] - b[:, 0])[:, None]), k(((b - s) @ l)[:, None]), k(((n - s) @ l)[:, None]), [best[0] * 2, (y[45:110, 34:94].std())]]).clip(-2.5, 2.5)

_N = {}; IB = [KS.index(c) for c in 'bwtjc']
def feats(ims):
    """絵（BGR、128 四方）→ 特徴（長さ 1）"""
    if 'n' not in _N: import fastnet, thingnet; _N['n'] = fastnet.net(thingnet.BACK)
    r = []
    for i in range(0, len(ims), 32): r.append(_N['n'].run(None, {'x': np.ascontiguousarray(np.stack(ims[i:i + 32])[..., ::-1].astype(np.float32).transpose(0, 3, 1, 2) / 255)})[0])
    f = np.concatenate(r); return f / np.maximum(np.linalg.norm(f, axis=1, keepdims=True), 1e-6)

def table(X, Y, k=3, L=None, side=None):
    """→ 杭の一覧、写真ごとの（杭の番号、距離、特徴 2 種）"""
    L, K = crops(X, Y, k, L, side)
    if not K: return L, np.zeros(0, int), np.zeros(0), np.zeros((0, NF + 130), np.float32)
    f = np.hstack([feats([q[2][w] for q in K]) for w in range(len(WIN))] + [np.float32([prof(q[2][0]) for q in K])]); return L, np.array([q[0] for q in K]), np.array([q[1] for q in K]), f

def labels(p):
    c = None; R = {}
    for l in open(p):
        if ',' in l: c = tuple(map(int, l.split(','))); R[c] = {}; continue
        t = l.split(); R[c].update({int(a): b for a, b in zip(t[::2], t[1::2])})
    return R

def reduce(x, rank=600):
    """特徴を、平均 0・ばらつき 1 にそろえてから主成分に回す → (小さくした特徴, 戻し方)"""
    m, s = x.mean(0), 1 / np.maximum(x.std(0), 1e-3); s[NF:] *= PW_; s = (s * 6 / math.sqrt(x.shape[1])).astype(np.float32); X_ = ((x - m) * s).astype(np.float32); e, U = np.linalg.eigh(X_ @ X_.T); k = np.argsort(-e)[:rank]; k = k[e[k] > 1e-5 * e.max()]; q = np.sqrt(e[k]); return U[:, k] * q, dict(m=m.astype(np.float32), s=s, V=(X_.T @ U[:, k]) / q)

def solve(T, y, w, reg=3e-3, n=150):
    """重みつきの多項ロジスティック回帰"""
    from scipy.optimize import minimize
    T = T.astype(np.float32); K = len(KS); D = T.shape[1]; w = (w / w.sum()).astype(np.float32); Y_ = np.eye(K, dtype=np.float32)[y]
    def f(q):
        W, b = q[:D * K].reshape(D, K).astype(np.float32), q[D * K:].astype(np.float32); z = T @ W + b; z -= z.max(1, keepdims=True); p = np.exp(z); S = p.sum(1, keepdims=True); p /= S; l = -float((w * ((z * Y_).sum(1) - np.log(S[:, 0]))).sum()) + reg / 2 * float((W ** 2).sum()); g = (p - Y_) * w[:, None]; return l, np.concatenate([(T.T @ g + reg * W).ravel(), g.sum(0)]).astype(np.float64)
    r = minimize(f, np.zeros((D + 1) * K), jac=True, method='L-BFGS-B', options=dict(maxiter=n)).x; return r[:D * K].reshape(D, K).astype(np.float32), r[D * K:].astype(np.float32)

def fit(x, y, w, reg=3e-3):
    T, B = reduce(x); W, b = solve(T, y, w, reg); return dict(m=B['m'], s=B['s'], W=B['V'] @ W, b=b)

def logit(N, f): return (f - N['m']) * N['s'] @ N['W'] + N['b']
def pool(N, n, a, d, f):
    """写真ごとの点を、杭ごとにまとめる（近い写真ほど重い）→ 確率 [杭, 種類]、写真の数"""
    y = logit(N, f); w = 1 / (1 + (d / 5) ** 2); S = np.zeros((n, len(KS))); s = np.zeros(n); np.add.at(S, a, y * w[:, None]); np.add.at(s, a, w); S /= np.maximum(s, 1e-9)[:, None]; p = np.exp(S - S.max(1, keepdims=True)); return p / p.sum(1, keepdims=True), np.bincount(a, minlength=n)

if __name__ == '__main__' and sys.argv[1] == 'sheet':
    X, Y = map(int, sys.argv[3].split(',')); L, K = crops(X, Y); N = int(sys.argv[4]) if len(sys.argv) > 4 else 160; g = np.random.default_rng(3); by = {}
    for q in K: by.setdefault(q[0], []).append(q)
    S = sorted(by, key=lambda a: (round(L[a]['x'] / 12), L[a]['y'])); S = [S[i] for i in sorted(g.permutation(len(S))[:N])]; T = []
    for a in S: r = [q[2][1] for q in sorted(by[a], key=lambda q: q[1])[:3]]; r += [np.zeros((PX, PX, 3), np.uint8)] * (3 - len(r)); t = np.hstack(r); cv2.putText(t, str(a), (2, 11), 0, .38, (0, 255, 255), 1); T.append(cv2.copyMakeBorder(t, 1, 1, 1, 3, cv2.BORDER_CONSTANT, value=(60, 60, 60)))
    c = 6; T += [np.zeros_like(T[0])] * (-len(T) % c); cv2.imwrite(sys.argv[2], np.vstack([np.hstack(T[i:i + c]) for i in range(0, len(T), c)]), [1, 90]); print(len(L), len(K), len(by))
if __name__ == '__main__' and sys.argv[1] == 'feat':
    R = labels(sys.argv[2]); o = []
    for c, q in R.items(): t = time.time(); L, a, d, f = table(*c); k = np.isin(a, list(q)); o.append((np.repeat([c], k.sum(), 0), a[k], d[k], f[k], np.array([KS.index(q[i]) for i in a[k]]), np.array([[L[i]['h'], L[i]['t']] for i in a[k]]).reshape(-1, 2))); print(c, len(L), len(q), k.sum(), round(time.time() - t, 1), 's', flush=True)
    np.savez(sys.argv[3], **dict(zip(('c', 'a', 'd', 'f', 'y', 'g'), (np.concatenate(v) for v in zip(*o)))))
if __name__ == '__main__' and sys.argv[1] == 'train':
    Z = dict(np.load(sys.argv[2])); c = Z['c']; key = c[:, 0] * 10000019 + c[:, 1]; u = np.unique(key); id_ = np.unique(np.c_[key, Z['a']], axis=0, return_inverse=True)[1].ravel(); n1 = np.bincount(id_); fr = np.bincount(Z['y'][np.unique(id_, return_index=True)[1]], minlength=len(KS)); w = 1 / n1[id_] * np.minimum(1, 60 / np.maximum(fr[Z['y']], 1)) ** .5
    for reg in (3e-3,):
        ok = np.zeros(len(n1), bool); pr = np.zeros((len(n1), len(KS))); yy = Z['y'][np.unique(id_, return_index=True)[1]]
        for v in u: t = key != v; N = fit(Z['f'][t], Z['y'][t], w[t], reg); e = ~t; j = np.unique(id_[e], return_inverse=True); p, _ = pool(N, len(j[0]), j[1].ravel(), Z['d'][e], Z['f'][e]); pr[j[0]] = p
        g = pr.argmax(1); M = np.zeros((len(KS),) * 2, int); np.add.at(M, (yy, g), 1); print('reg', reg, 'cell-wise hold-out accuracy', round(float((g == yy).mean()), 3)); print('    ' + ' '.join(f'{k:>3}' for k in KS)); [print(f'{KS[i]:>3} ' + ' '.join(f'{v:3d}' for v in M[i])) for i in range(len(KS)) if M[i].sum()]
    N = fit(Z['f'], Z['y'], w, 3e-3); np.savez(NET, **N); print('saved', NET)

# ---------------------------------------------------------------- 足だけ見つかっている柵（× の筋かい）を、もう一度さがす
LY = .46                                                                       # 歴史地区の細い道にある、幅のせまい柵（上の横棒・V 字・まん中の 2 本の縦棒）の、足から足まで
def ypts(h, L=LY):
    """せまい柵の型の点（barriers.parts と同じ並び: 横棒 12、V 字 13 + 13、両足 6、まん中の縦棒 6、線のない所 20）"""
    t = lambda n: (np.arange(n) + .5) / n; m = .55 * h; top = [(L * (.04 + .92 * v), h) for v in t(12)]; d1 = [(L * (.05 + .43 * v), h - .06 - (h - .06 - m) * v) for v in t(13)]; d2 = [(L * (.95 - .43 * v), h - .06 - (h - .06 - m) * v) for v in t(13)]; p1 = [(0., h * v) for v in (.2, .45, .7)] + [(L, h * v) for v in (.2, .45, .7)]; p2 = [(L / 2, .16 + (m - .2) * v) for v in t(6)]
    off = [(L * a, .2 + (m - .28) * v) for a in (.24, .76) for v in t(5)] + [(L / 2, m + (h - m) * v) for v in (.45, .58, .70, .82)] + [(a, h * v) for a in (-.11, L + .11) for v in (.35, .6, .85)]; return np.array(top + d1 + d2 + p1 + p2 + off)

def narrow(X, Y, R):
    """せまい柵が 2 つ以上見つかった道では、縁石にそって同じ型をさがし、残りも見つける。R: complete の結果 → 直した一覧"""
    import barriers as BA
    g = [r for r in R if r[-2] == -2]; sd = np.float64([[(r[0] + r[2]) / 2, (r[1] + r[3]) / 2] for r in g]).reshape(-1, 2); near = lambda r, a, d, k: (np.hypot(*(a - [(r[0] + r[2]) / 2, (r[1] + r[3]) / 2]).T) < d).sum() >= k
    if len(g) < 2 or not any(near(r, sd, 40, 2) for r in g): return R
    P_ = np.array([[ypts(h) for h in BA.HS]]); N = BA.cell(X, Y, tp=((LY,), np.round(P_[..., 0] / BA.S).astype(np.int32), np.round((BA.ZT - P_[..., 1]) / BA.S - .5).astype(np.int32), (.14, .26, .38, .50, .64), 1.15), seeds=sd); nm = np.float64([[(r[0] + r[2]) / 2, (r[1] + r[3]) / 2] for r in N]).reshape(-1, 2); al = np.concatenate([sd, nm])
    return [[*r[:7], r[7], r[8], r[9], r[10], -1, -2, 0, 0] for r in N] + [r for r in R if not near(r, nm, .5 if r[-2] == -2 else .9, 1) and (r[-2] == -2 or r[7] > .9 or not near(r, al, 25, 3))]

def complete(X, Y, G, have=(), dbg=None):
    """G: 柵の足らしい杭 [(x, y, z, 確からしさ)]（原点から）。have: もうある柵 [(x0, y0, x1, y1)]。→ barriers.py と同じ形の柵の一覧"""
    import facades_run as FR, kerbs as KB, barriers as BA, posts as PT, votes
    from scipy.spatial import cKDTree
    if not len(G): return []
    A = np.float64([g[:4] for g in G]); V = votes.Votes(X, Y, FR.charts_of(X, Y)[0], m=12, n=4)
    if not V.on: return []
    C = np.array(V.C); K = [q for q in KB.lines(X, Y) if len(q) > 1]; kp, kt = [], []
    for q in K:
        d = np.r_[0, np.cumsum(np.hypot(*np.diff(q[:, :2], axis=0).T))]; s = np.arange(0, d[-1], .25)
        if len(s) < 3: continue
        p = np.c_[np.interp(s, d, q[:, 0]), np.interp(s, d, q[:, 1])]; e = np.gradient(cv2.blur(p, (1, 9), borderType=cv2.BORDER_REPLICATE), axis=0); kp.append(p); kt.append(e / np.maximum(np.hypot(*e.T), 1e-9)[:, None])
    if not kp: return []
    kp, kt = np.concatenate(kp), np.concatenate(kt); dk, ik = cKDTree(kp).query(A[:, :2]); T = cKDTree(A[:, :2]); mid = np.float64([((q[0] + q[2]) / 2, (q[1] + q[3]) / 2, math.hypot(q[2] - q[0], q[3] - q[1])) for q in have]).reshape(-1, 3); H = []
    free = lambda m, l: not len(mid) or (np.hypot(*(mid[:, :2] - m).T) > .36 * (mid[:, 2] + l)).all()
    for i in range(len(A)):
        t = kt[ik[i]] if dk[i] < 18 else None                                                  # 縁石の線が途切れている所は、近くの縁石の向き
        for j in T.query_ball_point(A[i, :2], 2.25):
            v = A[j, :2] - A[i, :2]; l = float(np.hypot(*v))
            if j <= i or l < .85 or (t is not None and abs(v @ t) / l < .85): continue
            if free((A[i, :2] + A[j, :2]) / 2, l): H.append((A[i, :2], A[j, :2], (A[i, 2] + A[j, 2]) / 2, i, j))
        if t is None: continue
        for a in (-.16, 0, .16):                                                              # せまい柵: 見つけた足は、左の足・まん中・右の足のどれか
            e = np.array([t[0] * math.cos(a) - t[1] * math.sin(a), t[0] * math.sin(a) + t[1] * math.cos(a)])
            for o in (-LY, -LY / 2, 0): H.append((A[i, :2] + e * o, A[i, :2] + e * (o + LY), A[i, 2], i, -2))
        for s in (1, -1):
            for a in (-.10, 0, .10):
                c_, s_ = math.cos(a), math.sin(a); e = s * np.array([t[0] * c_ - t[1] * s_, t[0] * s_ + t[1] * c_])
                for l in BA.LS:
                    if free(A[i, :2] + e * l / 2, l): H.append((A[i, :2], A[i, :2] + e * l, A[i, 2], i, -1))
    J = {}
    for k, h in enumerate(H):
        m = (h[0] + h[1]) / 2; v = m - C[:, :2]; r = np.hypot(*v.T); e = (h[1] - h[0]) / np.hypot(*(h[1] - h[0])); ob = np.abs(v @ np.array([-e[1], e[0]])) / np.maximum(r, .1); ok = np.flatnonzero((r > 1.7) & (r < 8.5) & (ob > .30))
        for j in ok[np.argsort(r[ok])][:5]: J.setdefault(int(j), []).append((k, float(r[j])))
    S = [[] for _ in H]; TP = {}
    for j, L in J.items():
        I = PT.load(V, j)
        if I is None: continue
        for k, r in L:
            a, b, z, i, i2 = H[k]; l = float(np.hypot(*(b - a))); e = (b - a) / l; u = np.arange(-.34, l + .34, BA.S); im = BA.strip(I, C[j], V.R[j], a + e * u[:, None], np.full(len(u), z)); q = round(l, 2) if i2 != -2 else 'y'
            if q not in TP: P_ = np.array([[ypts(h) if q == 'y' else BA.parts(q, h) for h in BA.HS]]); TP[q] = (np.round(P_[..., 0] / BA.S).astype(np.int32), np.round((BA.ZT - P_[..., 1]) / BA.S - .5).astype(np.int32))
            best = -9.; bp = 1; bh = .95; c0 = int(round(.34 / BA.S)); w = 9 if i2 < 0 else 6
            for pol, (m, md) in zip((1, -1), BA.lines(im)):
                o = BA.scan(m, md, *TP[q])[0, max(1, c0 - w):c0 + w + 1]; c = int(o[:, 0].argmax())
                if o[c, 0] > best: best, bp, bh = float(o[c, 0]), pol, BA.HS[int(o[c, 1])]
            S[k].append((best, float(np.clip(1.3 - r / 11, .3, 1)), bp, bh)); 
            if dbg is not None: dbg.setdefault(k, []).append((best, r, im))
    R = []
    for k, (a, b, z, i, i2) in enumerate(H):
        if not S[k]: continue
        q = sorted(S[k], reverse=True)[:3]; w = np.array([e[1] for e in q]); v = np.array([e[0] for e in q]); s = float((v * w).sum() / (w.sum() + .35)); n = sum(e[0] > .3 for e in S[k]); p = A[i, 3] * (A[i2, 3] if i2 >= 0 else .5); ok = (s > .16 and v[0] > .30 if i2 >= 0 else s > .42 and v[0] > .62 and n >= 2 or s > .75) + (s > .20 and v[0] > .35) * .5
        if i2 == -2: ok = 1.5 * (s > .95 and v[0] > 1.2)
        R.append((s + (.35 if i2 >= 0 else 0) + .15 * p, ok, k, s, float(v[0]), q[0][2], q[0][3], n))
    if dbg is not None: dbg['R'] = R; dbg['H'] = H
    R.sort(key=lambda r: -r[0]); O = []; use = {}
    def near(p):                                                                                # いちばん近い柵の線までの距離
        d = 99.
        for q in [*have, *O]: a, b = np.array(q[:2]), np.array(q[2:4]); v = b - a; u = min(max(float((p - a) @ v / max(v @ v, 1e-9)), 0), 1); d = min(d, math.hypot(*(p - a - v * u)))
        return d
    for ps in (0, 1):                                                                           # はっきり合う物から。残った足（どの柵のそばでもない）は、いちばん合う向きに 1 つだけ置く
        left = [near(A[i, :2]) > .5 for i in range(len(A))]
        for r in R:
            a, b, z, i, i2 = H[r[2]]
            if ps == 0 and r[1] < 1 or ps == 1 and (r[1] == 0 or not left[i] or A[i, 3] < .5 or i in use): continue
            e = (b - a) / np.hypot(*(b - a)); m = (a + b) / 2; l = float(np.hypot(*(b - a)))
            if any(u @ e > -.3 or r[3] < .55 for u in use.get(i, [])) or (i2 >= 0 and any(u @ -e > -.3 for u in use.get(i2, []))) or not free(m, l): continue
            if any(math.hypot(*(m - (np.array(o[:2]) + o[2:4]) / 2)) < .36 * (l + math.hypot(o[2] - o[0], o[3] - o[1])) for o in O): continue
            use.setdefault(i, []).append(e); (use.setdefault(i2, []).append(-e) if i2 >= 0 else None); O.append([*(round(float(v), 2) for v in (*a, *b, z, z, r[6], r[3], r[4], r[5], r[7])), int(i), r[2], int(i2), ps])
    return O

# ---------------------------------------------------------------- 升ごとの結果と、props への当てはめ（pack.py から呼ぶ）
def head(f, a, d, n):
    """頭の白さ: 杭の頭のあたりが、胴より・まわりより、どれだけ明るいか（写真の重みつき平均）"""
    A, D = f[:, NF:NF + 32], f[:, NF + 64:NF + 96]; z = WIN[0][4] - (np.arange(32) + .5) * 4 / WIN[0][2]; k = (z > .62) & (z < 1.12); s = np.minimum(A, D + .15)[:, k].max(1); w = 1 / (1 + (d / 5) ** 2); S, W = np.zeros(n), np.zeros(n); np.add.at(S, a, s * w); np.add.at(W, a, w); return S / np.maximum(W, 1e-9)

def crossings(X, Y):
    """横断歩道の四角（原点から）"""
    from shapely.geometry import Polygon
    o = []
    for i in (-250, 0, 250):
        for j in (-250, 0, 250):
            p = f'{OUT}/zebra/{X + i}_{Y + j}.json'
            for q in json.load(open(p)) if os.path.exists(p) else []: t = np.array([math.cos(q['a']), math.sin(q['a'])]); n = np.array([-t[1], t[0]]); c = np.array(q['c']); s = np.float64([v[:4] for v in q['s']]); u0, u1, v0, v1 = (s[:, 0] - s[:, 1] / 2).min(), (s[:, 0] + s[:, 1] / 2).max(), s[:, 2].min(), s[:, 3].max(); o.append(Polygon([c + n * u0 + t * v0, c + n * u1 + t * v0, c + n * u1 + t * v1, c + n * u0 + t * v1]).buffer(0))
    return o

BO = ('borne', 'borne2', 'dome1')                                             # 石の車止め
def stones(J): return [i for i, q in enumerate(J.get('item', [])) if q[0] in BO]
def sign(J): n = len(stones(J)); return [len(J['post']), len(J.get('barr', [])), round(sum(q[0] + 1.7 * q[1] for q in J['post']) % 1e5, 1)] + ([n] if n else [])
def metal(X, Y, J):
    """石の車止めとして置いた物のうち、写真では金属の杭の物 → 番号（stones の順）と種類、石ぜんぶの車止めらしさ（写真がなければ -1）"""
    S = stones(J)
    if not S: return [], []
    L = [dict(x=J['item'][i][1] - E0, y=J['item'][i][2] - N0, z=J['item'][i][3] - H0, h=.75, t=.4) for i in S]; _, a, d, f = table(X, Y, 3, L)
    if not len(a): return [], [-1] * len(S)
    p, m = pool(dict(np.load(NET)), len(S), a, d, f); return [[i, KS[k]] for i, k in enumerate(p.argmax(1)) if m[i] and KS[k] in 'bwt' and p[i, k] >= .65], [round(float(p[i, IB].sum()), 2) if m[i] else -1 for i in range(len(S))]

def extra(X, Y, J, A, pa, C, pc):
    """置いてある杭 A・石 C（位置は原点から、pa・pc はその車止めらしさ、-1 は写真なし）と、bornes.py の候補をまとめて、確かな物から順に採る。
    同じ物を 2 つ置かないように、(1) 近すぎる物、(2) どの写真から見ても、もう採った物や柱と同じ向きに重なる物は採らない
    → 新しい物 [[x, y, z, 種類, らしさ, 頭の白さ]…]、消す杭の番号、消す石の番号、柵の足"""
    from scipy.spatial import cKDTree
    import kerbs as KB, near as NR
    p = f'{OUT}/borne/{X}_{Y}.json'; Q = json.load(open(p)) if os.path.exists(p) else []; leg = [[*q[:3], q[8]] for q in Q if q[8] > .5]; Q = [q for q in Q if q[7] >= .38 and q[6] != 'x']
    if not Q: return [], [], [], leg
    E = [(*q, 0, v, .9 if v >= 0 else .3, 1, 0., ('p', i)) for i, (q, v) in enumerate(zip(A, pa)) if v < 0 or v >= .35] + [(*q, 1, v, .15, 1, 0., ('s', i)) for i, (q, v) in enumerate(zip(C, pc))]
    E += [(q[0], q[1], int(q[6] == 'c'), q[7], min(q[3], 1.), 0, (.52 if q[3] >= .5 else .60) + (.12 if q[5] < 2 else 0), ('n', i)) for i, q in enumerate(Q)]; xy = np.float64([e[:2] for e in E]); st = np.array([e[2] for e in E], bool); pb = np.array([e[3] for e in E]); old = np.array([e[5] for e in E], bool); T = np.array([e[6] for e in E]); q = np.where(pb < 0, .5, pb) * (.5 + np.array([e[4] for e in E])); ok = np.ones(len(E), bool)
    O = NR.things(X, Y, only=('pole', 'signal', 'tree', 'sign')); G = KB.classes(X, Y); r = 250 / G.shape[0]; D = cv2.distanceTransform((G == 1).astype(np.uint8), cv2.DIST_L2, 5) * r; i, j = ((Y - N0 + 250 - xy[:, 1]) / r).astype(int).clip(0, G.shape[0] - 1), ((xy[:, 0] - X + E0) / r).astype(int).clip(0, G.shape[1] - 1); T = T + .22 * (D[i, j] > .8) * ~old
    if len(O): d, i = cKDTree(O[:, :2]).query(xy); ok &= (d > np.maximum(O[i, 3], .08) + .22) | old & (pb > .8)                       # 柱・木の根もと
    for c in J.get('car', []):
        try: a = math.radians(float(c[3])); d = xy - (float(c[0]) - E0, float(c[1]) - N0); ok &= old | ~((abs(d @ (math.cos(a), math.sin(a))) < 2.) & (abs(d @ (-math.sin(a), math.cos(a))) < .8))
        except (TypeError, ValueError): break
    VB = np.float64([[c[1] - E0, c[2] - N0] for c in J.get('item', []) if c[0] in ('dock', 'velib')]).reshape(-1, 2)
    if len(VB): ok &= old | (cKDTree(VB).query(xy)[0] > .95)                                    # 貸し自転車の台
    P = F.poses(); I = np.flatnonzero(P['use'] & (abs(P['C'][:, 0] - X + E0 - 125) < 136) & (abs(P['C'][:, 1] - Y + N0 - 125) < 136)); cam = P['C'][I][:, :2]; CT = cKDTree(cam) if len(I) else None; V = []
    for k in range(len(E)):                                                                     # その物が見える、近い写真 6 枚
        n = [c for c in (CT.query_ball_point(xy[k], 9.) if CT else []) if np.hypot(*(cam[c] - xy[k])) > 1.7]; n.sort(key=lambda c: np.hypot(*(cam[c] - xy[k]))); V.append(cam[n[:6]])
    K = []; PO = O[:, :2] if len(O) else np.zeros((0, 2)); PT_ = cKDTree(PO) if len(PO) else None
    def free(k): return all(math.hypot(*(xy[k] - xy[j])) > (.75 if st[k] and st[j] else .6) for j in K)
    def ghost(k):
        c = V[k]
        if not len(c): return False
        o = [xy[j] for j in K if math.hypot(*(xy[k] - xy[j])) < 3.2]; m = len(o); o += [PO[j] for j in (PT_.query_ball_point(xy[k], 2.4) if PT_ else [])]
        if not o: return False
        o = np.float64(o); v = xy[k] - c; d = np.hypot(*v.T); u = v / d[:, None]; w = 1 / (1 + (d / 4) ** 2); t = o[None] - c[:, None]; al = (t * u[:, None]).sum(2); la = abs(t[..., 0] * -u[:, None, 1] + t[..., 1] * u[:, None, 0]); hit = (la < .13 * np.minimum(1, al / d[:, None]) + .05) & (al > .45 * d[:, None]) & (al < 2.2 * d[:, None]); return float((hit.any(1) * w).sum() / w.sum()) > .7
    o = np.argsort(-q)
    for k in o:
        if ok[k] and (old[k] or pb[k] >= T[k]) and free(k) and (old[k] and pb[k] < 0 or not ghost(k)): K.append(int(k))
    for _ in range(2):                                                                          # 同じ間かくで並んでいる所は、少し弱くてもよい
        N_ = xy[K]; t = cKDTree(N_) if len(K) > 1 else None
        for k in o:
            if t is None or not ok[k] or k in K or pb[k] < T[k] - .14 or not free(k): continue
            v = N_[t.query_ball_point(xy[k], 3.4)] - xy[k]
            if (any(math.hypot(*(v[a] + v[b])) < .2 * math.hypot(*v[a]) for a in range(len(v)) for b in range(a)) or any(t.query(xy[k] + 2 * u)[0] < .2 * math.hypot(*u) for u in v)) and not ghost(k): K.append(int(k))
    S = {E[k][7] for k in K}; return [[*Q[e[1]][:3], Q[e[1]][6], Q[e[1]][7], Q[e[1]][9]] for e in sorted(S) if e[0] == 'n'], [i for i in range(len(A)) if ('p', i) not in S], [i for i in range(len(C)) if ('s', i) not in S], leg

def cell(X, Y, J):
    L = [dict(x=q[0] - E0, y=q[1] - N0, z=q[2] - H0, h=q[3], t=q[4] if len(q) > 4 else .4) for q in J['post']]; L, a, d, f = table(X, Y, 3, L); n = len(L)
    bo, pc = metal(X, Y, J); SI = stones(J); C = [(J['item'][i][1] - E0, J['item'][i][2] - N0) for i in SI]; net = dict(np.load(NET)); p, m = pool(net, n, a, d, f) if len(a) else (np.zeros((n, len(KS))), np.zeros(n, int)); new, ga, gc, leg = extra(X, Y, J, [(q['x'], q['y']) for q in L], [float(p[i, IB].sum()) if m[i] else -1 for i in range(n)], C, pc); n0 = n
    if not n + len(new): return dict(k=[], p=[], barr=[], bo=bo, new=[], ga=ga, gc=gc)
    S = np.r_[head(f, a, d, n) if len(a) else np.zeros(n), [q[5] for q in new]]; L = L + [dict(x=q[0], y=q[1], z=q[2]) for q in new]; n = len(L); m = np.r_[m, np.ones(len(new), int)]; q_ = np.zeros((len(new), len(KS)))
    for i, q in enumerate(new): q_[i, KS.index(q[3])] = q[4]
    p = np.concatenate([p, q_]); k = [KS[i] if c else '-' for i, c in zip(p.argmax(1), m)]; from shapely import points, STRtree
    Z = crossings(X, Y); P = np.array([(q['x'], q['y']) for q in L]); near = np.full(n, 99.); g = np.zeros(n)
    if Z: i, r = STRtree(Z).query_nearest(points(P), return_distance=True, all_matches=False); near[i[0]] = r
    for i in range(n): q = np.hypot(*(P - P[i]).T) < 4.5; q &= (near < 4) & (np.array([c in 'bwt' for c in k])); g[i] = (S[q] > .4).mean() if q.any() else 0
    for i in range(n):
        if k[i] == 'c' and p[i, KS.index('c')] > .6: continue
        if k[i] in 'bwtc': k[i] = 'w' if S[i] > .80 or near[i] < 4 and (S[i] > .4 or S[i] > .18 and g[i] >= .5) else 't' if k[i] == 't' else 'b'
    x = KS.index('x'); hv = []; ini = lambda b: X - E0 <= (b[0] + b[2]) / 2 < X - E0 + 250 and Y - N0 <= (b[1] + b[3]) / 2 < Y - N0 + 250
    for b in J.get('barr', []): e = math.radians(b[3]); c, s = math.cos(e) * b[4] / 2, math.sin(e) * b[4] / 2; hv.append((b[0] - E0 - c, b[1] - N0 - s, b[0] - E0 + c, b[1] - N0 + s))
    G = [(q['x'], q['y'], q['z'], float(p[i, x])) for i, q in enumerate(L) if m[i] and p[i, x] > .35]; G += [g for g in leg if all(math.hypot(g[0] - h[0], g[1] - h[1]) > .3 for h in G)]; R = [r for r in narrow(X, Y, complete(X, Y, G, hv)) if ini(r)]; my = np.float64([[(r[0] + r[2]) / 2, (r[1] + r[3]) / 2] for r in R if r[-2] == -2]).reshape(-1, 2); gb = [i for i, b in enumerate(hv) if len(my) and np.hypot(*(my - [(b[0] + b[2]) / 2, (b[1] + b[3]) / 2]).T).min() < .9]; W = [b for i, b in enumerate(hv) if i not in gb] + [r[:4] for r in R]
    for i in range(n):                                                                          # 柵の足を、車止めとしても置かない
        if k[i] in 'bwt' and any(math.hypot(P[i, 0] - b[0] - (u := min(max(((P[i, 0] - b[0]) * (b[2] - b[0]) + (P[i, 1] - b[1]) * (b[3] - b[1])) / max((b[2] - b[0]) ** 2 + (b[3] - b[1]) ** 2, 1e-6), 0), 1)) * (b[2] - b[0]), P[i, 1] - b[1] - u * (b[3] - b[1])) < .24 for b in W): k[i] = 'x'; p[i, x] = 1
    return dict(bo=bo, ga=ga, gc=gc, gb=gb, new=[[round(q['x'] + E0, 2), round(q['y'] + N0, 2), round(q['z'] + H0, 2), c] for q, c in zip(L[n0:], k[n0:]) if c != 'x'], k=k[:n0], p=[round(float(p[i, KS.index(c)] if c in KS else 0), 2) for i, c in enumerate(k[:n0])], h=[round(float(v), 2) for v in S[:n0]], barr=[[round((r[0] + r[2]) / 2 + E0, 2), round((r[1] + r[3]) / 2 + N0, 2), round(r[4] + H0, 2), round(math.degrees(math.atan2(r[3] - r[1], r[2] - r[0])), 1), round(math.hypot(r[2] - r[0], r[3] - r[1]), 2), r[6]] for r in R])

def get(X, Y, J):
    f = f'{BD_}/{X}_{Y}.json'; b = f'{OUT}/borne/{X}_{Y}.json'; s = sign(J) + ([7, os.path.getsize(b)] if os.path.exists(b) else [7])      # 7: この仕組みの版
    if os.path.exists(f):
        R = json.load(open(f))
        if R['s'] == s: return R
    R = {'s': s, **cell(X, Y, J)}; os.makedirs(BD_, exist_ok=True); json.dump(R, open(f + f'.{os.getpid()}', 'w'), separators=(',', ':')); os.replace(f + f'.{os.getpid()}', f); return R

def rock(J):
    """足す石の車止めの大きさと色（1 = 灰色の花崗岩のもとの色）: 40 m 以内にある石の真ん中の値"""
    A = np.float64([[*q[1:3], *q[5:11]] for q in J.get('item', []) if q[0] == 'borne2' and len(q) > 10]).reshape(-1, 8)
    def f(x, y): d = np.hypot(A[:, 0] - x, A[:, 1] - y); k = d < 40; return [round(float(v), 2) for v in np.median(A[k, 2:], 0)] if k.sum() > 1 else [.92, .88, .92, 1.15, 1.17, 1.12]
    return f

CRAYON = [((205, 45, 38), -25, 24, .78), ((238, 184, 26), 34, 78, 1.05), ((22, 138, 108), 135, 189, .60), ((28, 108, 188), 189, 245, .70)]      # 赤・黄・緑・青（色、色相の範囲、地面とくらべた明るさの下限: 暗い緑の杭は、ふつうの杭）
def crayons(X, Y, o):
    """学校の前の、色えんぴつの色の杭: まわり 14 m に、はっきりした色の杭が 3 本・2 色以上あれば、うすくしか写っていない杭も色を決める"""
    import posts as PS, colorsys
    from scipy.spatial import cKDTree
    L = PS.load_all(X, Y)
    if len(L) < 3 or not o: return o
    A = np.float64([(q['x'] + E0, q['y'] + N0) for q in L]); c = np.float64([q['rgb'] for q in L]); mx = c.max(1); sat = (mx - c.min(1)) / np.maximum(mx, 1e-6); hue = np.array([colorsys.rgb_to_hsv(*(v / max(v.max(), 1e-6)))[0] * 360 for v in c]); kind = np.full(len(L), -1)
    for k, (_, a, b, lo) in enumerate(CRAYON): kind[((hue >= a) & (hue < b) | (hue - 360 >= a) & (hue - 360 < b)) & (sat > .24) & (mx > lo) & (mx < 2.3)] = k
    st = np.flatnonzero((kind >= 0) & (sat >= .48)); T = cKDTree(A)
    if len(st) < 3: return o
    S = cKDTree(A[st]); r = []
    for q in o:
        d, i = T.query(q[:2]); n = st[S.query_ball_point(q[:2], 14.)] if d < .5 and kind[i] >= 0 else []
        if len(n) >= 3 and len(set(kind[n])) >= 2 and (kind[n] < 2).any(): v = [int(round(w / 255 * 31)) for w in CRAYON[kind[i]][0]]; q = [*q[:4], 100 + (v[0] << 10 | v[1] << 5 | v[2])]
        r.append(q)
    return r

def apply(X, Y, J):
    """車止めから、車止めでない物をのぞき、種類（1 頭の白い杭、2 細い杭）を付け、足だけ見つかっていた柵を足す"""
    R = get(X, Y, J); o = []; rk = rock(J); I = list(J.get('item', [])); ga = set(R.get('ga', []))
    for i_, (q, k, p) in enumerate(zip(J['post'], R['k'], R['p'])):
        if i_ in ga and not 2 <= q[4] < 100: continue
        q = list(q) + [.4] * (5 - len(q)); own = 2 <= q[4] < 100                                 # own: 白い樹脂の杭（もう確かめてある）
        if not own and (k == 'x' and p > .5 or k == 'n' and p > .6 or k in 'rhv' and p > .5): continue
        if k == 'c' and p > .6 and not own: I.append(['borne2', *q[:3], 0, *rk(*q[:2])]); continue                   # 本当は石
        o.append(q[:5] + ([{'w': 1, 't': 2}[k]] if k in 'wt' and not own and q[4] < 100 else []))
    S = stones(J); gone = {S[i] for i in R.get('gc', [])}; med = lambda x, y: (lambda w: [float(np.median([e[3] for e in w])), float(np.median([e[4] for e in w]))] if w else [.95, .5])([e for e in o if math.hypot(e[0] - x, e[1] - y) < 14 and e[4] < 2])
    for i, k in R.get('bo', []):                                                               # 本当は金属の杭
        q = J['item'][S[i]]
        if S[i] not in gone: gone.add(S[i]); o.append([*q[1:4], *med(*q[1:3])] + ([{'w': 1, 't': 2}[k]] if k in 'wt' else []))
    add = [[*q[:3], *med(*q[:2])] + ([{'w': 1, 't': 2}[q[3]]] if q[3] in 'wt' else []) for q in R.get('new', []) if q[3] in 'bwt'] + [[*q[:3], .85, 5.] for q in R.get('new', []) if q[3] == 'j']; o += add; I += [['borne2', *q[:3], 0, *rk(*q[:2])] for q in R.get('new', []) if q[3] == 'c']
    return {**J, 'item': [q for i, q in enumerate(I) if i not in gone], 'post': crayons(X, Y, o), 'barr': [b for i, b in enumerate(J.get('barr', [])) if i not in R.get('gb', [])] + R['barr']}

if __name__ == '__main__' and sys.argv[1] == 'run':
    from multiprocessing import Pool
    def one(c):
        p = f'{OUT}/prop/{c[0]}_{c[1]}.json'
        if not os.path.exists(p): return c, 'まだ'
        t = time.time(); J = json.load(open(p)); R = get(*c, J); q = apply(*c, J); return c, len(J['post']), '->', len(q['post']), 'white', sum(len(e) > 5 and e[5] == 1 for e in q['post']), 'thin', sum(len(e) > 5 and e[5] == 2 for e in q['post']), 'stones', len(stones(J)), '->', len(stones(q)), 'barriers', len(J.get('barr', [])), '->', len(q['barr']), round(time.time() - t, 1), 's'
    with Pool(int(sys.argv[2])) as P_:
        for r in P_.imap_unordered(one, [tuple(map(int, c.split(','))) for c in sys.argv[3:]]): print(*r, flush=True)
