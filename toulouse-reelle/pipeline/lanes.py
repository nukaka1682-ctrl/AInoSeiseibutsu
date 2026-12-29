"""道路の色の塗装（自転車の帯の緑・水色）と、消えた白線。
細かい 5 cm 航空写真は古く、そのあと引かれた自転車の帯が写っていない。新しい 20 cm 航空写真と、同じ日の近赤外写真から塗装を見つけ、
はっきりしたふちで路面に描く。反対に、新しい写真に無い古い白線・矢印は消す。
使い方: python3 lanes.py <並列> X,Y …   （ground.py が残した絵で試す）"""
import sys, os, math
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import numpy as np, cv2
from common import *
import trees as T
MG, R_ = 12, .2                                                                               # 升目のまわりの余白 [m]、20 cm 写真の 1 画素
def gb(a, s):
    if s <= 8: return cv2.GaussianBlur(a, (0, 0), s, borderType=cv2.BORDER_REFLECT)
    h, w = a.shape[:2]; H, W = -(-h // 4) * 4, -(-w // 4) * 4; b = cv2.copyMakeBorder(a, 0, H - h, 0, W - w, cv2.BORDER_REPLICATE); b = cv2.GaussianBlur(cv2.resize(b, (W // 4, H // 4), interpolation=cv2.INTER_AREA), (0, 0), s / 4, borderType=cv2.BORDER_REFLECT); return cv2.resize(b, (W, H), interpolation=cv2.INTER_LINEAR)[:h, :w]      # 大きいぼかしは縮めて計算する
def nb(a, w, s): k = gb(w, s) + 1e-5; return gb(a * (w[..., None] if a.ndim == 3 else w), s) / (k[..., None] if a.ndim == 3 else k), k
el = lambda k: cv2.getStructuringElement(2, (k, k))

def find(X, Y, cl, ft, can=None):
    """塗装の面。cl, ft: 升目ちょうどの種類と建物（どの細かさでもよい）。戻り値: dict(a 塗装らしさ 0〜1, d まわりの舗装との差（対数 BGR）, lit) — 20 cm、余白つき"""
    h = T.ortho('hr', X, Y, MG, R_); ir = T.ortho('irc', X, Y, MG, R_); n = h.shape[0]; m = int(MG / R_); L = np.log(h.astype(np.float32) + 6); f = lambda a: cv2.copyMakeBorder(cv2.resize(a.astype(np.uint8), (n - 2 * m,) * 2, interpolation=cv2.INTER_NEAREST), m, m, m, m, cv2.BORDER_REPLICATE)
    c = f(cl); b = f(ft) > 0; nir, red = ir[..., 2].astype(np.float32), ir[..., 1].astype(np.float32); nd = gb((nir - red) / (nir + red + 8), .8); y = L.mean(-1); g = L[..., 1] - (L[..., 0] + L[..., 2]) / 2; bl = L[..., 0] - L[..., 2]
    road = cv2.dilate((c == 1).astype(np.uint8), el(11)) > 0; ok = road & ~b & (nd < .06) & (y > 3.1); gray = ok & (np.abs(g) < .10) & (g < .058) & ((L[..., 1] + L[..., 0]) / 2 - L[..., 2] < .085) & (np.abs(bl) < .28) & (y > 3.6)                       # まわりの舗装の色: 灰色の画素だけの、外れに強い平均
    w = gray.astype(np.float32); B, k = nb(L, w, 4 / R_)
    for t in (.35, .22): B, k = nb(L, w / (1 + (np.abs(L - B).max(-1) / t) ** 4), 4 / R_)
    D = L - B; dg = D[..., 1] - (D[..., 0] + D[..., 2]) / 2; co = (D[..., 1] + D[..., 0]) / 2 - D[..., 2]; s = gb(np.maximum(dg / .10, np.minimum(co / .17, np.maximum(dg, 0) / .03 + .4)).astype(np.float32), .7); q = ok & (nd < -.03) & (k > .02)
    return dict(L=L, B=B, D=D, s=np.where(q, s, 0).astype(np.float32), q=q, nd=nd, m=m, y=y, c=c, b=b, k=k)

def areas(Z, amin=4.):
    """塗装の面を、かたまりごとに調べて選ぶ → (番号の絵, 使う番号の一覧)"""
    s = Z['s']; t = (s > .75).astype(np.uint8); t = cv2.morphologyEx(cv2.morphologyEx(t, cv2.MORPH_CLOSE, el(5)), cv2.MORPH_OPEN, el(4)); n, lb, st, _ = cv2.connectedComponentsWithStats(t, connectivity=8); O = []
    for i in range(1, n):
        x, y, w, h, a = st[i]; a *= R_ * R_
        if a < amin: continue
        k = lb[y:y + h, x:x + w] == i; D = Z['D'][y:y + h, x:x + w][k]; d = np.median(D, 0); p = cv2.distanceTransform(np.pad(k, 1).astype(np.uint8), cv2.DIST_L2, 5).max() * R_ * 2; lw = cv2.minAreaRect(np.argwhere(k)[:, ::-1].astype(np.float32))[1]; ln = (max(lw) + 1) * R_
        if p > 9 or ln < 2.5: continue                                                            # 広すぎる面（運動場など）、短すぎる物（車・ごみ箱）は塗装でない
        if a < 14 and (min(lw) + 1) * R_ > 1.4 and ln < 5.6 and d.mean() > .25 and D.std(0).mean() > .22: continue       # 緑の車
        O.append(dict(i=i, a=a, w=p, l=ln, d=d, nd=float(np.median(Z['nd'][y:y + h, x:x + w][k])), box=(x, y, w, h)))
    return lb, O

def real(o, vh, v, lb):
    """本物の塗装か。うすい緑は、金属の屋根のふち・白い日よけ・木かげ・黄色い斜線にもある。路面がちゃんと見えている所の緑か、とても濃い緑だけを使う（試し: 6 升 43 か所、tools/lanetest.py）"""
    x, y, w, h = o['box']; sl = np.s_[y:y + h, x:x + w]; k = lb[sl] == o['i']; d = o['d']; dg, dy = float(d[1] - (d[0] + d[2]) / 2), float(d.mean()); vis = float((vh[sl][k] > .15).mean()); e = max([float(np.median(s[sl][k & (c[sl] > .6)])) for s, c in v if (k & (c[sl] > .6)).sum() > .3 * k.sum()] or [0.])
    return (vis > .4 and (dg > .085 or e > .4) and not (dy > .30 and dg < .12)) or (dg > .135 and -.25 < dy < .42)

def seen(ev, sun, n):
    """360° 写真（撮影車、ほか）に写っている塗装らしさ（25 cm の格子、升目ちょうど）→ [(塗装らしさ, 見えている確かさ)…]"""
    R = []
    for d, w, b in ev[2:]:
        Q = d.astype(np.float32) + b.astype(np.float32); w = w.astype(np.float32); dg = -(Q[..., 1] + Q[..., 2]) / 2; k = (w * (np.abs(dg - np.median(dg[w > .2]) if (w > .2).any() else dg) < .05)).astype(np.float32); f, kk = nb(dg, k + 1e-4 * w, 5 / .25)
        R.append((np.where(kk > 1e-4, (dg - f) / .10, 0), np.clip(w * 2.2, 0, 1)))
    return R

def robust(u, v, w, deg, it=8):
    """外れに強い多項式の当てはめ"""
    m, s = u.mean(), max(np.ptp(u) / 2, 1.); A = np.stack([((u - m) / s) ** i for i in range(deg + 1)], 1); q = w.copy()
    for _ in range(it): W = q[:, None] * A; p = np.linalg.solve(A.T @ W + 1e-6 * np.eye(deg + 1), W.T @ v); r = v - A @ p; q = w / (1 + (r / .12) ** 2) ** 1.5
    return (lambda t: np.stack([((t - m) / s) ** i for i in range(deg + 1)], -1) @ p), r

def strip(a, k):
    """細長い塗装を、なめらかな 2 本のふちと、ななめでもよい両はしを持つ帯にする。a: 塗装らしさ（20 cm の画素）、k: その面。戻り値: 多角形（画素）と、中心の線・幅、または None"""
    P = np.argwhere(k)[:, ::-1].astype(np.float32); c = P.mean(0); e = np.linalg.svd(P - c, full_matrices=False)[2][0]; n = np.array([-e[1], e[0]]); u = (P - c) @ e; u0, u1 = np.percentile(u, [.5, 99.5]); ln = (u1 - u0) * R_; w_ = k.sum() * R_ * R_ / max(ln, .1)
    if ln < 4 or ln < 2.2 * w_: return None
    U = np.arange(u0 - 5, u1 + 5.01, 2.); V = np.arange(-(w_ / R_ + 6), w_ / R_ + 6.01, .25); uu, vv = np.meshgrid(U, V, indexing='ij'); cu = np.polyval(np.polyfit(u, (P - c) @ n, 2 if ln > 14 else 1), uu); vv = vv + cu; xy = c + uu[..., None] * e + vv[..., None] * n; S = cv2.remap(a.astype(np.float32), xy[..., 0].astype(np.float32), xy[..., 1].astype(np.float32), cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT); S = cv2.GaussianBlur(S, (0, 0), sigmaX=1.2, sigmaY=.8)
    E = []; j0 = len(V) // 2
    for i in range(len(U)):
        h = S[i] > .5
        if h.sum() * .25 * R_ < .5: E.append((0, 0, 0)); continue
        n_, lb, st, ce = cv2.connectedComponentsWithStats(h[None].astype(np.uint8)); j = max(range(1, n_), key=lambda j: st[j, 2] - .3 * abs(ce[j][0] - j0)); l, r = st[j, 0], st[j, 0] + st[j, 2] - 1; f = lambda p, q: p + (S[i, p] - .5) / max(S[i, p] - S[i, q], 1e-3) * (q - p); l = f(l, l - 1) if l > 0 else l; r = f(r, r + 1) if r < len(V) - 1 else r; E.append((1, np.interp(l, range(len(V)), vv[i]), np.interp(r, range(len(V)), vv[i])))
    E = np.array(E, float); g = E[:, 0] > 0
    if g.mean() < .6: return None
    d = 1 if ln < 10 else 2 if ln < 32 else 3; fl, rl = robust(U[g], E[g, 1], np.ones(g.sum()), d); fr, rr = robust(U[g], E[g, 2], np.ones(g.sum()), d); bad = max(np.median(np.abs(rl)), np.median(np.abs(rr))) * R_; w0, w1 = (fr(U) - fl(U))[[0, -1]] * R_
    if bad > .20 or min(w0, w1) < .3 or np.percentile(np.abs(np.r_[rl, rr]), 80) * R_ > .60: return None
    # 両はし: 帯のふちに平行な 7 本の線ごとに、塗装の始まりと終わりを測って直線を当てはめる
    t = np.linspace(.12, .88, 7); uf = np.arange(u0 - 8, u1 + 8, .5); lv = fl(uf)[:, None] * (1 - t) + fr(uf)[:, None] * t; xy = c + uf[:, None, None] * e + lv[..., None] * n; Q = cv2.GaussianBlur(cv2.remap(a.astype(np.float32), xy[..., 0].astype(np.float32), xy[..., 1].astype(np.float32), cv2.INTER_LINEAR), (0, 0), sigmaX=.6, sigmaY=1.5) > .5; e0 = np.array([uf[q.argmax()] if q.any() else u0 for q in Q.T]); e1 = np.array([uf[len(uf) - 1 - q[::-1].argmax()] if q.any() else u1 for q in Q.T])
    en = []
    for z in (e0, e1): p, r = robust(t, z * 1., np.ones(7), 1); sl = float(np.clip(p(np.array([1.]))[0] - p(np.array([0.]))[0], -1.6 * w_ / R_, 1.6 * w_ / R_)); md = float(np.median(z - (t - .5) * sl)); en.append((md - sl / 2, md + sl / 2))
    (a0, b0), (a1, b1) = en; tl, tr = np.linspace(a0, a1, max(2, int(ln / 1.5))), np.linspace(b0, b1, max(2, int(ln / 1.5))); L_, R2 = c + tl[:, None] * e + fl(tl)[:, None] * n, c + tr[:, None] * e + fr(tr)[:, None] * n
    return dict(poly=np.r_[L_, R2[::-1]], L=L_, R=R2, w=float(np.median(fr(U) - fl(U)) * R_), ln=ln)

def bridge(S, Z):
    """車や木にかくれて切れた帯どうしをつなぐ: 向き・幅・位置がそろい、間が 20 cm 写真で灰色の路面として見えていないもの"""
    O = []; g = Z['q'] & (np.abs(Z['s']) < .35) & (np.abs(Z['D'].mean(-1)) < .22); used = set()
    ends = [(i, s, p, d) for i, q in enumerate(S) for s, p, d in ((0, (q['L'][0], q['R'][0]), None), (1, (q['L'][-1], q['R'][-1]), None))]
    def dirn(q, s): m = (q['L'] + q['R']) / 2; k = min(4, len(m) - 1); d = m[0] - m[k] if s == 0 else m[-1] - m[-1 - k]; return d / max(np.linalg.norm(d), 1e-6)
    for a in range(len(ends)):
        for b in range(a + 1, len(ends)):
            (i, s, p, _), (j, r, q, _) = ends[a], ends[b]
            if i == j or (i, s) in used or (j, r) in used: continue
            pa, pb = (p[0] + p[1]) / 2, (q[0] + q[1]) / 2; v = pb - pa; l = np.linalg.norm(v) * R_; da, db = dirn(S[i], s), dirn(S[j], r)
            if not .2 < l < 16 or abs(S[i]['w'] - S[j]['w']) > .8 or da @ v * R_ < .93 * l or -db @ v * R_ < .93 * l: continue
            w = min(S[i]['w'], S[j]['w']) / R_ * .8; m = np.zeros(g.shape, np.uint8); cv2.line(m, tuple(int(t) for t in pa), tuple(int(t) for t in pb), 1, max(1, int(w))); m = m > 0
            if l > 1.2 and g[m].mean() > .38: continue                                       # 路面がちゃんと見えている = 本当に切れている
            f = lambda q, s: (q['L'][0], q['R'][0]) if s == 0 else (q['R'][-1], q['L'][-1]); (a0, a1), (b0, b1) = f(S[i], s), f(S[j], r); O.append(np.array([a0, a1, b0, b1])); used |= {(i, s), (j, r)}
    return O

def geometry(X, Y, cl, ft, ev, sun, NH=4096):
    """塗装の面の形。戻り値: dict(Z, PL 多角形の一覧, A4 塗る濃さ (NH², 0〜255), A 同じもの（20 cm、余白つき）, W 白い絵文字, C 塗装の色の差, Y 20 cm 写真での塗装の明るさ)、塗装が無ければ None"""
    Z = find(X, Y, cl, ft); lb, O = areas(Z)
    if not O: return None
    m = Z['m']; n = Z['s'].shape[0]; k = NH / (n - 2 * m); ex_ = lambda a: cv2.copyMakeBorder(cv2.resize(a.astype(np.float32), (n - 2 * m,) * 2, interpolation=cv2.INTER_LINEAR), m, m, m, m, cv2.BORDER_CONSTANT); v = [(ex_(s), ex_(w)) for s, w in seen(ev, sun, cl.shape[0])]
    C = np.zeros((n, n, 3), np.float32); W = np.zeros((n, n), np.float32); YL = np.zeros((n, n), np.float32); PL_, S = [], []; to = lambda p: (np.asarray(p, float) - m + .5) * k - .5
    vh = ex_(ev[1][1])                                                                          # 20 cm 写真に、建物のかたむきや木にかくれずに路面が写っている確かさ
    for o in O:
        if not real(o, vh, v, lb): o['no'] = 2; continue
        x, y, w, h = o['box']; p = 12; y0, x0 = max(0, y - p), max(0, x - p); sl = np.s_[y0:y + h + p, x0:x + w + p]; k_ = lb[sl] == o['i']; near = cv2.dilate(k_.astype(np.uint8), el(9)) > 0; no = False
        for s, c in v[:1]:                                                                     # もっと新しい撮影車の写真で、塗装が無いとはっきり分かる所は描かない
            e = k_ & (c[sl] > .6); no |= e.sum() > .4 * k_.sum() and np.median(s[sl][e]) < .22
        if no: o['no'] = 1; continue
        D = Z['D'][sl]; d = o['d']; ch = d - d.mean(); u = ch / max((ch * ch).sum(), 1e-4); a = ((D - D.mean(-1, keepdims=True)) @ u).astype(np.float32); a = np.where((Z['q'][sl] | k_) & near, np.clip(a, -.2, 1.3), 0); f = cv2.morphologyEx((cv2.GaussianBlur(a, (0, 0), .6) > .5).astype(np.uint8), cv2.MORPH_CLOSE, el(7)); f = cv2.connectedComponents(f)[1]; i_ = np.bincount(f[k_]); i_[0] = 0; f = (f == i_.argmax()).astype(np.uint8); a = np.maximum(a, .62 * f)         # f: 白い絵文字の穴をふさいだ形
        r = strip(a, f > 0)
        if r: r['poly'] = r['poly'] + (x0, y0); r['L'] = r['L'] + (x0, y0); r['R'] = r['R'] + (x0, y0); S.append(r); o['strip'] = 1; PL_.append(r['poly'])
        else:
            b = cv2.GaussianBlur(cv2.resize(np.clip(a, 0, 1), None, fx=4, fy=4, interpolation=cv2.INTER_CUBIC), (0, 0), 5.) > .5
            for c_ in cv2.findContours(b.astype(np.uint8), cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)[0]:
                g_ = cv2.contourArea(c_)
                if g_ * (R_ / 4) ** 2 < 2: continue
                q4 = cv2.minAreaRect(c_); r4 = g_ / max(q4[1][0] * q4[1][1], 1); p4 = cv2.boxPoints((q4[0], tuple(t * r4 ** .5 for t in q4[1]), q4[2])) if r4 > .74 else cv2.approxPolyDP(c_, 5., True)[:, 0]; PL_.append((p4 + .5) / 4 - .5 + (x0, y0))          # ほぼ四角なら四角に
        ly = float(np.median(Z['y'][sl][k_])); g_ = np.zeros(k_.shape, np.uint8); cv2.fillPoly(g_, [np.round(PL_[-1] - (x0, y0)).astype(np.int32)], 1) if PL_ else None; wh = np.clip((Z['y'][sl] - ly - .07) / .16, 0, 1) * np.clip(1.6 - np.clip((D - D.mean(-1, keepdims=True)) @ u, 0, 1.5) * 1.1, 0, 1) * (cv2.dilate(g_, el(3)) > 0)
        n_, l2, s2, _ = cv2.connectedComponentsWithStats((wh > .4).astype(np.uint8), connectivity=8)
        for i in range(1, n_): r2 = sorted(cv2.minAreaRect(np.argwhere(l2 == i)[:, ::-1].astype(np.float32))[1]); r2 = [(t + 1) * R_ for t in r2]; wh = np.where(l2 == i, 0, wh) if r2[0] < .5 or r2[1] > 3.2 or s2[i, 4] * R_ * R_ < .35 or r2[1] > 3.4 * r2[0] else wh
        W[sl] = np.maximum(W[sl], np.where(wh > .02, wh, 0)); t_ = near & (k_ | (YL[sl] == 0)); C[sl] = np.where(t_[..., None], .34 * np.clip(d.mean(), -.1, .5) + 1.02 * ch, C[sl]); YL[sl] = np.where(t_, d.mean() or 1e-3, YL[sl])
    if not PL_: return None
    PL_ += bridge(S, Z); A4 = np.zeros((NH, NH), np.uint8)
    for p in PL_: cv2.fillPoly(A4, [np.round(to(p) * 16).astype(np.int32)], 255, cv2.LINE_AA, 4)
    A = np.zeros((n, n), np.uint8)
    for p in PL_: cv2.fillPoly(A, [np.round(np.asarray(p) * 16).astype(np.int32)], 255, cv2.LINE_AA, 4)
    return dict(Z=Z, O=O, S=S, PL=PL_, A4=A4, A=A.astype(np.float32) / 255, W=W, C=C, Y=nb(YL, (YL != 0).astype(np.float32) + 1e-5, 1.5)[0])

def bike(r=.02):
    """路面の自転車の絵文字と、進む向きの山形 2 つ（白、上が進む向き）。1 画素 r m → (絵 0〜1, 幅, 長さ)"""
    w, h = .86, 3.0; k = 4; q = r / k; M = np.zeros((int(h / q), int(w / q)), np.uint8); P = lambda x, y: (int(x / q * 16), int((h - y) / q * 16)); ln = lambda a, b, t=.055: cv2.line(M, P(*a), P(*b), 255, max(1, int(t / q)), cv2.LINE_AA, 4); el_ = lambda c, a, b, t=.055: cv2.ellipse(M, P(*c), (int(a / q * 16), int(b / q * 16)), 0, 0, 360, 255, max(1, int(t / q)), cv2.LINE_AA, 4)
    y0 = .34; s = 1.75; a, b, c, d, e = (.20, y0), (.66, y0), (.40, y0 + .01), (.33, y0 + .20 * s), (.60, y0 + .22 * s)          # 後輪, 前輪, ペダル, サドルの下, ハンドルの下（縦に 1.75 倍のばす）
    el_(a, .155, .155 * s); el_(b, .155, .155 * s); [ln(*v) for v in ((a, d), (a, c), (c, d), (c, e), (d, e), (e, b))]; ln((.33, y0 + .20 * s), (.31, y0 + .27 * s)); ln((.25, y0 + .275 * s), (.38, y0 + .275 * s), .07); ln(e, (.585, y0 + .31 * s)); ln((.585, y0 + .31 * s), (.70, y0 + .33 * s), .06)
    for y in (1.72, 2.22): t = .17; cv2.fillPoly(M, [np.int32([P(.08, y), P(.43, y + .42), P(.78, y), P(.78, y + t), P(.43, y + .42 + t), P(.08, y + t)])], 255, cv2.LINE_AA, 4)
    return cv2.resize(M, (int(w / r), int(h / r)), interpolation=cv2.INTER_AREA).astype(np.float32) / 255, w, h

def stamps(G, X, Y):
    """白い絵文字の場所と向き: 帯の中の白いかたまりごとに 1 つ。向きは、広い帯（両方向）なら右がわ通行、せまい帯なら車道の中心が左に来る向き → [(x, y 画素, 向き (dx, dy))…]"""
    import props as PR
    Z = G['Z']; m = Z['m']; W = G['W'] * (G['A'] > .5); n, lb, st, ce = cv2.connectedComponentsWithStats((W > .4).astype(np.uint8), connectivity=8); O = []; R = PR.roads(); R = R[(np.abs(R[:, 0] - X - 125) < 160) & (np.abs(R[:, 1] - Y - 125) < 160) & (R[:, 3] > 3.5)]
    for i in range(1, n):
        if st[i, 4] * R_ * R_ < .35: continue
        c = ce[i]; best = None
        for q in G['S']:
            md = (q['L'] + q['R']) / 2; j = int(np.argmin(np.hypot(*(md - c).T))); d = float(np.hypot(*(md[j] - c))) * R_
            if d < q['w'] / 2 + .4 and (best is None or d < best[0]): t = md[min(j + 1, len(md) - 1)] - md[max(j - 1, 0)]; best = (d, t / max(np.linalg.norm(t), 1e-6), md[j], q['w'])
        if best is None: continue
        _, t, md, w = best; rt = np.array([-t[1], t[0]])                                       # 画素の座標（y は下向き）で、t の右手
        if w > 2.5 and abs((c - md) @ rt) * R_ > .25: s = np.sign((c - md) @ rt)
        elif len(R): x, y = X - MG + (c[0] + .5) * R_, Y + 250 + MG - (c[1] + .5) * R_; j = int(np.argmin(np.hypot(R[:, 0] - x, R[:, 1] - y))); v = np.array([R[j, 0] - x, -(R[j, 1] - y)]); s = -np.sign(v @ rt) or 1.
        else: s = 1.
        t = t * s; rt = rt * s
        if w > 2.5: c = md + rt * w / 4 / R_
        elif w < 2.5: c = md
        if all(np.hypot(*(np.array(o[:2]) - c)) * R_ > 3.4 for o in O): O.append((c[0], c[1], t))
    return O

def paint(im, G, cl):
    """geometry の面を、はっきりしたふちで描く"""
    NH = im.shape[0]; Z, A4, A, W, C = G['Z'], G['A4'], G['A'], G['W'], G['C']; m = Z['m']; n = A.shape[0]; k = NH / (n - 2 * m); T_ = np.float32([[1 / k, 0, .5 / k - .5 + m], [0, 1 / k, .5 / k - .5 + m]]); q = cv2.resize(np.log(cv2.resize(im, (NH // 4,) * 2, interpolation=cv2.INTER_AREA).astype(np.float32) + 6), (n - 2 * m,) * 2, interpolation=cv2.INTER_AREA); q = cv2.copyMakeBorder(q, m, m, m, m, cv2.BORDER_REPLICATE)
    # 塗装の外へにじんだ緑を、まわりの舗装の色にもどす範囲
    halo = cv2.dilate((A > .5).astype(np.uint8), el(15)).astype(np.float32); g = gb(halo, 1.5); up = lambda a, i=cv2.INTER_CUBIC: cv2.warpAffine(a, T_, (NH, NH), flags=i | cv2.WARP_INVERSE_MAP, borderMode=cv2.BORDER_REPLICATE)
    big = np.nonzero(up(g, cv2.INTER_LINEAR) > .02)
    if not len(big[0]): return im
    r0, r1, c0, c1 = big[0].min(), big[0].max() + 1, big[1].min(), big[1].max() + 1; s_ = np.s_[r0:r1, c0:c1]; L = np.log(im[s_].astype(np.float32) + 6); y = L.mean(-1)
    # いまの絵の、塗装を除いた舗装の色（灰色の画素だけの、広い平均）
    c = cv2.resize(cl, (n - 2 * m,) * 2, interpolation=cv2.INTER_NEAREST); r_ = cv2.copyMakeBorder((c == 1).astype(np.uint8), m, m, m, m, cv2.BORDER_REPLICATE); dg = q[..., 1] - (q[..., 0] + q[..., 2]) / 2; z_ = (r_ > 0) & (A < .05); md = np.median(dg[z_]) if z_.sum() > 50 else 0; w = ((r_ > 0) * (gb((A > .3).astype(np.float32), 1.) < .1) * (np.abs(dg - md) < .035)).astype(np.float32); f, kk = nb(q, w, 3 / R_); F2, _ = nb(q, w, 10 / R_); f = np.where((kk > .02)[..., None], f, F2)
    for t in (.12, .08): f, kk = nb(q, w / (1 + (np.abs(q - f).max(-1) / t) ** 4), 3 / R_); F2, _ = nb(q, w / (1 + (np.abs(q - F2).max(-1) / t) ** 4), 10 / R_); f = np.where((kk > .02)[..., None], f, F2)
    a = A4[s_].astype(np.float32) / 255; hl = up(g, cv2.INTER_LINEAR)[s_]; bs = up(f, cv2.INTER_LINEAR)[s_]; cc = up(nb(C, (np.abs(C).max(-1) > 0).astype(np.float32) + 1e-5, 1.5)[0], cv2.INTER_LINEAR)[s_]; ww = np.zeros((r1 - r0, c1 - c0), np.float32); bk, bw_, bh = bike()
    for x, y_, t in G.get('st', []):                                                            # 自転車の絵文字
        x, y_ = (x - m + .5) * k - .5 - c0, (y_ - m + .5) * k - .5 - r0; f_ = .02 / R_ * k; rt = np.array([-t[1], t[0]]); M = np.float32([[rt[0] * f_, -t[0] * f_, x - rt[0] * f_ * bk.shape[1] / 2 + t[0] * f_ * bk.shape[0] / 2], [rt[1] * f_, -t[1] * f_, y_ - rt[1] * f_ * bk.shape[1] / 2 + t[1] * f_ * bk.shape[0] / 2]]); e_ = int(2.2 / R_ * k); x0, y0 = max(0, int(x) - e_), max(0, int(y_) - e_); x1, y1 = min(ww.shape[1], int(x) + e_), min(ww.shape[0], int(y_) + e_)
        if x1 <= x0 or y1 <= y0: continue
        M[0, 2] -= x0; M[1, 2] -= y0; ww[y0:y1, x0:x1] = np.maximum(ww[y0:y1, x0:x1], cv2.warpAffine(cv2.GaussianBlur(bk, (0, 0), 1.2), M, (x1 - x0, y1 - y0), flags=cv2.INTER_LINEAR))
    wear = up(gb(np.where(A > .5, Z['y'] - gb(Z['y'], 6.), 0).astype(np.float32), 1.5), cv2.INTER_LINEAR)[s_]
    tx = np.clip(y - cv2.GaussianBlur(y, (0, 0), 3.), -.07, .05); ex = L - bs; exg = np.maximum(ex[..., 1] - (ex[..., 0] + ex[..., 2]) / 2 - .015, 0); L1 = L - (hl * exg)[..., None] * np.float32([-.4, .8, -.4])                          # にじんだ緑を消す
    P = bs + cc + (tx * .8 + np.clip(wear * .6, -.10, .08))[..., None]; w3 = bs + np.float32([.44, .45, .45]) + (tx * .5)[..., None]; ww = ww * a; P = P * (1 - ww[..., None]) + np.maximum(w3, P) * ww[..., None]
    wn = up(gb(cv2.dilate(W, el(3)), .8), cv2.INTER_LINEAR)[s_]; whit = np.clip((y - bs.mean(-1) - .16) / .12, 0, 1) * (np.abs(ex - ex.mean(-1, keepdims=True)).max(-1) < .09); ed = 1 - np.clip(cv2.GaussianBlur(cv2.erode((a > .5).astype(np.uint8), e_px(.25, k)).astype(np.float32), (0, 0), 2.), 0, 1); keep = whit * np.maximum(np.clip(wn * 1.6, 0, 1), ed)       # いま見えている白線は、新しい写真にもある所と、帯のふちだけ残す
    cg = cc[..., 1] - (cc[..., 0] + cc[..., 2]) / 2; b_ = lambda t: cv2.resize(gb(cv2.resize(t.astype(np.float32), None, fx=.25, fy=.25, interpolation=cv2.INTER_AREA), .5 / R_ * k / 4), (t.shape[1], t.shape[0]), interpolation=cv2.INTER_LINEAR); ha = np.clip(b_(exg * a) / np.maximum(b_(np.maximum(cg, .02) * a), 1e-3) * 2.2 - .55, 0, 1); keep = np.maximum(keep, whit * ha); L1 = L1 + (ha * (1 - whit) * hl * exg)[..., None] * np.float32([-.4, .8, -.4]) * (a > .5)[..., None]; a = a * (1 - .55 * ha)      # すでに新しい写真の塗装が写っている所は、その絵を生かす
    a = a * (1 - keep); L1 = L1 * (1 - a[..., None]) + P * a[..., None]; o = im.copy(); o[s_] = np.clip(np.exp(L1) - 6, 0, 255).astype(np.uint8)
    return o

def e_px(r, k): return cv2.getStructuringElement(2, (2 * int(round(r / R_ * k)) + 1,) * 2)

def stale(im, X, Y, cl, ev, sun, G=None, dbg=None):
    """古い 5 cm 写真にだけある白線・矢印を消す: 新しい 20 cm 写真の、日なたで何もかぶっていない路面に、同じ明るい模様が見えないもの。
    車などで見えない所の標示は、まわりの標示が消えている（か、新しい塗装がある）ときだけ消す"""
    NH = im.shape[0]; m = NH // 2; px = 250. / m; e_ = lambda r: cv2.getStructuringElement(2, (2 * int(round(r / px)) + 1,) * 2); up = lambda a, i=cv2.INTER_LINEAR: cv2.resize(np.asarray(a, np.float32), (m, m), interpolation=i); a = np.log(cv2.resize(im, (m, m), interpolation=cv2.INTER_AREA).astype(np.float32) + 6); y = a.mean(-1); op = cv2.GaussianBlur(cv2.morphologyEx(cv2.GaussianBlur(y, (0, 0), .7), cv2.MORPH_OPEN, e_(.6)), (0, 0), .4 / px); t = y - op; road = cv2.resize(cv2.erode((cl == 1).astype(np.uint8), np.ones((3, 3), np.uint8)), (m, m), interpolation=cv2.INTER_NEAREST) > 0
    h = np.log(T.ortho('hr', X, Y, 0, R_).astype(np.float32) + 6).mean(-1); lane = np.zeros((m, m), np.float32)
    Z = G['Z'] if G is not None else find(X, Y, cl, np.zeros((10, 10))); c__ = lambda a: a[Z['m']:-Z['m'], Z['m']:-Z['m']]
    if G is not None: c_ = c__; h = h - gb(c_(G['A']), .8) * c_(G['Y']); lane = up(c_(G['A']))                          # 塗装そのものの明るさは引いておく
    ho = cv2.GaussianBlur(cv2.morphologyEx(h, cv2.MORPH_OPEN, el(7)), (0, 0), 2.); th = up(cv2.dilate(h - ho, el(3))); by = c__(Z['B'].mean(-1)); dy = h - by; ob = cv2.dilate(cv2.morphologyEx((np.abs(dy) > .26).astype(np.uint8), cv2.MORPH_OPEN, el(6)), el(7)); lit = up(cv2.erode(((dy > -.24) & (ob == 0) & (c__(Z['nd']) < .02) & (c__(Z['k']) > .02) & ~c__(Z['b'])).astype(np.uint8), el(3)))      # かげ・車・木・建物のかぶらない路面
    q = ((t > .075) & road).astype(np.uint8); n, lb, st, _ = cv2.connectedComponentsWithStats(q, connectivity=8)
    if n < 2: return im
    f = lb.ravel(); ar = np.maximum(st[:, 4].astype(np.float32), 1); mean = lambda v: np.bincount(f, v.ravel().astype(np.float64), n) / ar; tb = cv2.GaussianBlur(np.where(q > 0, t, 0).astype(np.float32), (0, 0), .17 / px); ex, got, vis = mean(tb), mean(th), mean(lit); A = ar * px * px; ln = np.maximum(st[:, 2], st[:, 3]) * px; g = (A > .05) & (ex > .03) & (vis > .7) & (ln > .45); g[0] = False; r = np.median((got / np.maximum(ex, 1e-3))[g & (got > .5 * ex)]) if (g & (got > .5 * ex)).sum() > 20 else 1.6; r = float(np.clip(r, 1., 2.6)); old = g & (got < .33 * r * ex) & (got < .07); same = g & (got > .55 * r * ex)
    seen_ = np.zeros(n, bool)
    for d, w, _ in ev[2:3]: d_, w_ = cv2.dilate(d[..., 0].astype(np.float32), np.ones((3, 3), np.uint8)), w.astype(np.float32); seen_ = (mean(up(w_)) > .3) & (mean(up(d_)) > .35 * mean(t * q))      # 撮影車の写真にも見えているものは残す
    old &= ~seen_; same |= seen_ & (A > .05); same[0] = False; F = lambda v: cv2.resize(gb(cv2.resize(v.astype(np.float32), (m // 4, m // 4), interpolation=cv2.INTER_AREA), 2.6 / px / 4), (m, m), interpolation=cv2.INTER_LINEAR); so, sn = mean(F(old[lb] * t) + .03 * F(lane)), mean(F(same[lb] * t)); un = (A > .05) & ~old & ~same & ~g & (so > 1.3 * sn) & (so > 2e-4); un[0] = False; old |= un
    if G is not None: old |= (A > .05) & (mean(lane) > .6) & (mean(up(c_(cv2.dilate(G['W'], el(3))))) < .25) & ~same                    # 塗装の中の、新しい写真に無い白線
    if dbg is not None: dbg.update(old=old, un=un, lb=lb, ex=ex, got=got, vis=vis, r=r, n=n, A=A, same=same)
    if not old.any(): return im
    M = cv2.dilate(old[lb].astype(np.uint8), e_(.13)); M = cv2.GaussianBlur(M.astype(np.float32), (0, 0), 1.); K = cv2.resize(M, (NH, NH), interpolation=cv2.INTER_LINEAR); o = im.copy(); p = K > .01; B = cv2.resize(nb(a, (q == 0).astype(np.float32) * (M < .01) + 1e-4, .45 / px)[0], (NH, NH), interpolation=cv2.INTER_LINEAR)[p]; l = np.log(im[p].astype(np.float32) + 6); rg = cv2.resize(np.random.default_rng(2).normal(0, .03, (NH // 2, NH // 2)).astype(np.float32), (NH, NH), interpolation=cv2.INTER_LINEAR)[p]; v = l + (np.minimum(B + rg[:, None], l + .02) - l) * K[p][:, None]; o[p] = np.clip(np.exp(v) - 6, 0, 255).astype(np.uint8); return o

def apply(im, X, Y, cl, ft, ev, sun, dbg=None):
    """古い白線を消し、塗装を描く → (絵, 塗装の濃さ 2048² か None)"""
    G = geometry(X, Y, cl, ft, ev, sun, im.shape[0]); im = stale(im, X, Y, cl, ev, sun, G, dbg)
    if G is None: return im, None
    G['st'] = stamps(G, X, Y)
    if dbg is not None: dbg['G'] = G
    return paint(im, G, cl), cv2.resize(G['A4'], (im.shape[0] // 2,) * 2, interpolation=cv2.INTER_AREA).astype(np.float32) / 255

if __name__ == '__main__':
    for a in sys.argv[2:]:
        X, Y = map(int, a.split(',')); Z = find(X, Y, cv2.imread(f'{OUT}/gnd/{X}_{Y}_c.png', 0), np.zeros((10, 10))); lb, O = areas(Z); print(a, len(O), round(sum(o['a'] for o in O)), 'm2')
        for o in sorted(O, key=lambda o: -o['a'])[:12]: x, y, w, h = o['box']; print('  ', round(X - E0 - MG + (x + w / 2) * R_, 1), round(Y - N0 + 250 + MG - (y + h / 2) * R_, 1), 'area', round(o['a'], 1), 'w', round(o['w'], 1), 'l', round(o['l'], 1), 'd', np.round(o['d'][::-1], 2), 'nd', round(o['nd'], 2))
        v = T.ortho('hr', X, Y, MG, R_); e = np.isin(lb, [o['i'] for o in O]).astype(np.uint8); cs, _ = cv2.findContours(e, cv2.RETR_LIST, cv2.CHAIN_APPROX_NONE); u = cv2.resize(v, None, fx=2, fy=2, interpolation=cv2.INTER_CUBIC); cv2.drawContours(u, [c * 2 + 1 for c in cs], -1, (0, 0, 255), 1); cv2.imwrite(f"{os.environ['WORK']}/shots/lane_{X}_{Y}.jpg", u, [1, 88])
