"""360° 写真での確かめ: 点の集まり（車・低い木・塀など）が、近くの写真のどの領域に写っているかを数える。
領域は Cityscapes の 19 種（0 車道 1 歩道 2 建物 3 塀 4 柵 5 柱 6 信号 7 標識 8 木 9 土・草 10 空 11 人 12 乗り手 13 車 14 トラック 15 バス 16 電車 17 バイク 18 自転車）"""
import os, warnings, cv2, shapely, shapely.geometry, numpy as np; warnings.filterwarnings("ignore", "Mean of empty")
from common import *
import facades as F, panolib as PL
from scipy.spatial import cKDTree

class Votes:
    def __init__(s, X, Y, B, m=45, n=80):
        s.on = os.path.exists(OUT + '/pose/final.json')
        if not s.on: return
        P = F.poses(); c = P['C']; k = np.nonzero((np.abs(c[:, 0] + E0 - X - 125) < 125 + m) & (np.abs(c[:, 1] + N0 - Y - 125) < 125 + m) & P['use'])[0]; s.M = PL.panos(); s.k = k; s.C = c[k]; s.R = P['R'][k]; s.kind = P['kind'][k]; s.id = [P['ids'][i] for i in k]
        s.day = np.array([str(s.M['M'][s.M['idx'][i]]['t'])[:10] for i in s.id]); s.t = cKDTree(s.C[:, :2]) if len(k) else None; s.on = len(k) > 0; s.sg = {}; s.n = n; s.scene = F.Scene(B, X, Y, m=m) if s.on else None
    def seg(s, i):
        if i not in s.sg:
            a = PL.seg(s.M['M'][s.M['idx'][s.id[i]]]); full = np.full((PL.SEG_W // 2, PL.SEG_W), 255, np.uint8)
            if a is not None: full[PL.SEG_Y0:PL.SEG_Y0 + PL.SEG_H] = a; full[PL.self_mask(s.kind[i], m=s.M['M'][s.M['idx'][s.id[i]]]) > .5] = 255
            if len(s.sg) >= s.n: s.sg.pop(next(iter(s.sg)))
            s.sg[i] = full
        return s.sg[i]
    def ask(s, pts, rmax=26., rmin=2.5, kmax=8):
        """pts: 点 (n, 3)（原点 E0, N0, H0）。[(日付, 距離, 領域ごとの割合 (19,)), …]。建物に隠れる写真は使わない"""
        if not s.on: return []
        c = pts.mean(0); i = np.array(s.t.query_ball_point(c[:2], rmax), int)
        if not len(i): return []
        d = np.hypot(*(s.C[i, :2] - c[:2]).T); q = d > rmin; i, d = i[q], d[q]; o = np.argsort(d)[:kmax * 3]; i, d = i[o], d[o]
        if not len(i): return []
        top = np.r_[c[:2], pts[:, 2].max() + .1]; v = ~s.scene.blocked(s.C[i], np.repeat(top[None], len(i), 0) * 1.0, eps=.5); i, d = i[v][:kmax], d[v][:kmax]; r = []
        for j, e in zip(i, d):
            u = (pts - s.C[j]) @ s.R[j]; l = np.linalg.norm(u, axis=1); lon = np.arctan2(u[:, 0], u[:, 1]); lat = np.arcsin(np.clip(u[:, 2] / l, -1, 1)); a = s.seg(j); h = a[np.clip(((.5 - lat / np.pi) * PL.SEG_W / 2).astype(int), 0, PL.SEG_W // 2 - 1), ((lon / (2 * np.pi) + .5) * PL.SEG_W).astype(int) % PL.SEG_W]; h = h[h < 19]
            if len(h) > .4 * len(pts): r.append((s.day[j], float(e), np.bincount(h, minlength=19) / len(h)))
        return r

    def labels(s, pts, rmax=20., rmin=2., kmax=8, side=None):
        """pts の領域をそのまま返す [(日付, 距離, (n,))]。side = (A, B): 線の右側（道の側）の写真だけ"""
        if not s.on: return []
        c = pts.mean(0); i = np.array(s.t.query_ball_point(c[:2], rmax), int)
        if not len(i): return []
        d = np.hypot(*(s.C[i, :2] - c[:2]).T); q = d > rmin
        if side is not None: A, B = side; e = (B - A) / max(np.hypot(*(B - A)), 1e-6); w = (s.C[i, :2] - c[:2]) @ np.array([e[1], -e[0]]); q &= (w > 1.2) & (w > .28 * d)
        i, d = i[q], d[q]; o = np.argsort(d)[:kmax * 3]; i, d = i[o], d[o]
        if not len(i): return []
        top = np.r_[c[:2], c[2] + .3]; v = ~s.scene.blocked(s.C[i], np.repeat(top[None], len(i), 0) * 1.0, eps=.6); i, d = i[v][:kmax], d[v][:kmax]; r = []
        for j, e in zip(i, d):
            u = (pts - s.C[j]) @ s.R[j]; l = np.linalg.norm(u, axis=1); lon = np.arctan2(u[:, 0], u[:, 1]); lat = np.arcsin(np.clip(u[:, 2] / l, -1, 1)); a = s.seg(j); r.append((s.day[j], float(e), a[np.clip(((.5 - lat / np.pi) * PL.SEG_W / 2).astype(int), 0, PL.SEG_W // 2 - 1), ((lon / (2 * np.pi) + .5) * PL.SEG_W).astype(int) % PL.SEG_W]))
        return r

    def bole(s, x, y, z, top, kmax=7):
        """街路樹の幹: 写真の領域分け（緑 = 幹もふくむ）を高さ .7〜2.1 m で切り、幹の太さと、点群の位置からのずれを測る → (dx, dy, 太さ m, 写真の数, ずれのそろい m) か None"""
        i = np.array(s.t.query_ball_point((x, y), 13.), int)
        if not len(i): return None
        d = np.hypot(*(s.C[i, :2] - (x, y)).T); o = np.argsort(np.abs(d - 5.)); i, d = i[o], d[o]; k = d > 2.2; i, d = i[k][:kmax * 3], d[k][:kmax * 3]
        if not len(i): return None
        v = ~s.scene.blocked(s.C[i], np.repeat(np.float64([[x, y, z + 1.5]]), len(i), 0), eps=.8); i, d = i[v][:kmax], d[v][:kmax]; w = np.arange(-1.9, 1.901, .02); hs = np.arange(.7, 2.11, .1); L = []
        for j, e in zip(i, d):
            t = np.array([x, y]) - s.C[j, :2]; t /= max(np.hypot(*t), 1e-6); P = np.stack(np.broadcast_arrays(x + t[1] * w[None], y - t[0] * w[None], z + hs[:, None]), -1); u = (P - s.C[j]) @ s.R[j]; l = np.linalg.norm(u, axis=-1); U = np.arctan2(u[..., 0], u[..., 1]) / (2 * np.pi) + .5; V_ = .5 - np.arcsin(u[..., 2] / l) / np.pi
            sg = s.seg(j)[np.clip((V_ * PL.SEG_W / 2).astype(int), 0, PL.SEG_W // 2 - 1), (U * PL.SEG_W).astype(int) % PL.SEG_W]; g = np.isin(sg, (5, 8)); g8 = sg == 8; A = []
            for r, r8, h in zip(g, g8, hs):
                q = np.flatnonzero(np.diff(np.r_[0, r.astype(np.int8), 0])); a, b = q[::2], q[1::2]; k = (b - a >= 4) & (b - a <= 75) & (a > 0) & (b < len(w)); a, b = a[k], b[k]      # 8 cm〜1.5 m の、両側が切れた緑
                if top > 5.5 and len(a): k = np.array([r8[u:v_].mean() > .5 for u, v_ in zip(a, b)]); a, b = a[k], b[k]      # 標識や信号の柱ではない
                if len(a): c = np.abs((a + b) / 2 - len(w) / 2) - .3 * (b - a); m = c.argmin(); A.append((h, w[a[m]] - .01, w[b[m] - 1] + .01))
            if len(A) < 8: continue
            A = np.array(A); c = (A[:, 1] + A[:, 2]) / 2; m = np.median(c); ok = np.abs(c - m) < .16
            if ok.sum() < 8: continue
            dw = 2 * np.pi * e / PL.SEG_W; L.append((float(m), max(.06, float(np.median((A[:, 2] - A[:, 1])[ok])) - 1.2 * dw), t[1], -t[0], e))
        if not L: return None
        L = np.array(L); best = None
        for q in L:                                                                            # いちばん多くの写真と合うずれ（幹は 1 本だけ）
            M = np.eye(2) / .7 ** 2; b = np.zeros(2); use = np.abs(L[:, 0] - q[0]) < 9
            for _ in range(3):
                n = L[use, 2:4]; W = 1 / (.10 + .012 * L[use, 4]) ** 2; p = np.linalg.solve(M + (n * W[:, None]).T @ n, (n * W[:, None]).T @ L[use, 0]); r = np.abs(L[:, 2:4] @ p - L[:, 0]); use = r < .22
                if not use.any(): break
            if use.any() and (best is None or use.sum() > best[0]): best = (int(use.sum()), p, use, float(np.median(r[use])))
        if best is None: return None
        n, p, use, r = best; return float(p[0]), float(p[1]), float(np.median(L[use, 1])), n, r

    def girth(s, x, y, z, kmax=5):
        """柱の本当の太さ (m) と、5.3 m より上まで柱が続いているか（0..1）、使えた写真の数。写真を柱に沿って切り出し、左右のふち（明るさの段差が縦にそろう所）を測る"""
        i = np.array(s.t.query_ball_point((x, y), 12.), int)
        if not len(i): return 0., 0., 0
        d = np.hypot(*(s.C[i, :2] - (x, y)).T); o = np.argsort(np.abs(d - 5.5)); i, d = i[o], d[o]; k = d > 2.4; i, d = i[k][:kmax * 2], d[k][:kmax * 2]
        if not len(i): return 0., 0., 0
        v = ~s.scene.blocked(s.C[i], np.repeat(np.float64([[x, y, z + 2.4]]), len(i), 0), eps=.6); i, d = i[v][:kmax], d[v][:kmax]; w = np.arange(-1.4, 1.401, .0125); hs = np.arange(1.0, 7.8, .04); nl = int((hs < 3.).sum()); R = []; UP = []; n = 40
        for j, e in zip(i, d):
            t = np.array([x, y]) - s.C[j, :2]; t /= max(np.hypot(*t), 1e-6); P = np.stack(np.broadcast_arrays(x + t[1] * w[None], y - t[0] * w[None], z + hs[:, None]), -1); u = (P - s.C[j]) @ s.R[j]; l = np.linalg.norm(u, axis=-1); U = np.arctan2(u[..., 0], u[..., 1]) / (2 * np.pi) + .5; V_ = .5 - np.arcsin(u[..., 2] / l) / np.pi; m = s.M['M'][s.M['idx'][s.id[j]]]; f = PL.ppath(m, 'hd'); f = f if os.path.exists(f) else PL.ppath(m, 'sd'); I = cv2.imread(f) if os.path.exists(f) else None
            if I is None: continue
            a = cv2.remap(I, (U * I.shape[1] - .5).astype(np.float32), (V_ * I.shape[0] - .5).astype(np.float32), cv2.INTER_LINEAR, borderMode=cv2.BORDER_WRAP); sg = s.seg(j)[np.clip((V_[:nl] * PL.SEG_W / 2).astype(int), 0, PL.SEG_W // 2 - 1), (U[:nl] * PL.SEG_W).astype(int) % PL.SEG_W]; po = np.isin(sg, (5, 6, 7)); po[:, np.abs(w) > .7] = False; c = [np.nonzero(r)[0].mean() if r.any() else np.nan for r in po]; ok = np.isfinite(c)
            if ok.mean() < .5: continue
            q = np.polyfit(hs[:nl][ok], np.array(c)[ok], 1)
            if abs(q[0]) > 22: continue
            cc = np.polyval(q, hs); g = np.stack([a[r, np.clip(np.round(cc[r] + np.arange(-n, n + 1)).astype(int), 0, a.shape[1] - 1)] for r in range(len(hs))]).astype(np.float32); g = np.log(cv2.GaussianBlur(g, (0, 0), 1.2) + 8); dg = np.diff(g, axis=1); D = np.median(dg[:nl], 0); e_ = np.abs(D).max(-1) + .5 * np.median(np.abs(dg[:nl]).max(-1), 0); best = None
            for A in range(4, n + 6):                                                          # 左のふち A、右のふち B: 段差がいちばん大きい組（中心は印から .16 m 以内、太さ .05〜.55 m）
                for B in range(A + 4, min(A + 45, 2 * n - 3)):
                    if abs((A + B) / 2 - n + .5) > 13: continue
                    q_ = min(e_[A], e_[B]) + .35 * max(e_[A], e_[B]) - .0009 * abs((A + B) / 2 - n + .5)
                    if best is None or q_ > best[0]: best = (q_, A, B)
            if not best or best[0] < .045: continue
            _, A, B = best; R.append((B - A) * .0125); hit = []; sh = 0                         # 上へ .5 m ずつ、同じ太さの柱が続いているか
            for h0 in np.arange(3., 7.6, .5):
                r = (hs >= h0) & (hs < h0 + .5); M_ = np.abs(np.median(dg[r], 0)).max(-1); b_ = max(((min(M_[A + k], M_[B + k + dw]) - .002 * abs(k - sh), k) for k in range(max(-A, sh - 7), min(2 * n - 1 - B - 2, sh + 8)) for dw in (-2, 0, 2)), default=(0, sh)); bg = np.percentile(M_, 70); on = b_[0] > max(.022, 1.5 * bg); sh = b_[1] if on else sh
                if h0 >= 5.3: hit.append(on)
            UP.append(np.mean(hit))
        return (float(np.median(R)), float(np.max(UP)), len(R)) if R else (0., 0., 0)

    def width(s, x, y, z, kmax=5):
        """柱の太さ (m): 近くの写真で「柱」の領域がどれだけ横に続くか（にじみ込み。細い柱 .15〜.35、木の幹 .45 以上）"""
        i = np.array(s.t.query_ball_point((x, y), 13.), int)
        if not len(i): return 0.
        d = np.hypot(*(s.C[i, :2] - (x, y)).T); o = np.argsort(d); i, d = i[o], d[o]; k = d > 2.4; i, d = i[k][:kmax * 2], d[k][:kmax * 2]
        if not len(i): return 0.
        i = i[~s.scene.blocked(s.C[i], np.repeat(np.float64([[x, y, z + 2.4]]), len(i), 0), eps=.6)][:kmax]; w, hh = np.arange(-.8, .81, .05), np.arange(1.0, 2.7, .15); R = []
        for j in i:
            t = np.array([x, y]) - s.C[j, :2]; t /= max(np.hypot(*t), 1e-6); P = np.stack([x + t[1] * w[None] + 0 * hh[:, None], y - t[0] * w[None] + 0 * hh[:, None], z + hh[:, None] + 0 * w[None]], -1); u = (P - s.C[j]) @ s.R[j]; l = np.linalg.norm(u, axis=-1); a = s.seg(j); m = np.isin(a[np.clip(((.5 - np.arcsin(u[..., 2] / l) / np.pi) * PL.SEG_W / 2).astype(int), 0, PL.SEG_W // 2 - 1), ((np.arctan2(u[..., 0], u[..., 1]) / (2 * np.pi) + .5) * PL.SEG_W).astype(int) % PL.SEG_W], (5, 6, 7)); q = []
            for r in m:
                c = np.nonzero(r[11:22])[0]
                if not len(c): continue
                a_ = b_ = 11 + c[np.abs(c - 5).argmin()]
                while a_ > 0 and r[a_ - 1]: a_ -= 1
                while b_ < len(r) - 1 and r[b_ + 1]: b_ += 1
                q.append((b_ - a_ + 1) * .05)
            if len(q) > 4: R.append(np.median(q))
        return float(np.median(R)) if R else 0.

    def nview(s, x, y, z, rmax=13.):
        """(x, y) の柱が見えるはずの写真の数（15° 以上はなれた向きがなければ 0）"""
        if not s.on: return 0
        i = np.array(s.t.query_ball_point((x, y), rmax), int)
        if not len(i): return 0
        d = np.hypot(*(s.C[i, :2] - (x, y)).T); i = i[(d > 1.8)]
        if not len(i): return 0
        i = i[~s.scene.blocked(s.C[i], np.repeat(np.float64([[x, y, z + 2.4]]), len(i), 0), eps=.6)]; a = np.arctan2(s.C[i, 0] - x, s.C[i, 1] - y)
        return len(i) if len(i) > 1 and np.abs((a - a[0] + np.pi) % (2 * np.pi) - np.pi).max() > .26 else 0

    def poles(s, x, y, z, r=3., rmax=22., kmax=10, h0=.9, h1=3.5, step=.1):
        """(x, y) のまわり ±r m で、細い柱（街灯・標識・信号）の立つ所を、いくつもの写真の「柱」の領域の交わりから探す → [(点数, x, y, 写真の数)]"""
        if not s.on: return None
        i = np.array(s.t.query_ball_point((x, y), rmax), int)
        if not len(i): return None
        d = np.hypot(*(s.C[i, :2] - (x, y)).T); q = d > 1.5; i, d = i[q], d[q]; o = np.argsort(d)[:kmax * 4]; i, d = i[o], d[o]
        if not len(i): return None
        i = i[~s.scene.blocked(s.C[i], np.repeat(np.float64([[x, y, z + 2.8]]), len(i), 0), eps=.8)]; n = int(round(2 * r / step)) + 1; g = np.linspace(-r, r, n); gx, gy = [a.ravel() for a in np.meshgrid(x + g, y + g)]; hh = np.linspace(h0, h1, 13); F_ = np.zeros(n * n); W_ = np.zeros(n * n); az = []; used = 0
        for j in i:                                                                            # 向きのちがう写真を選ぶ
            c = s.C[j]; a = np.degrees(np.arctan2(x - c[0], y - c[1]))
            if sum(abs((a - b + 180) % 360 - 180) < 9 for b in az) >= 2: continue
            dx, dy = gx - c[0], gy - c[1]; D = np.hypot(dx, dy); P = np.stack([np.repeat(dx[:, None], 13, 1), np.repeat(dy[:, None], 13, 1), np.broadcast_to(z + hh - c[2], (n * n, 13))], -1) @ s.R[j]; l = np.linalg.norm(P, axis=-1); m = s.seg(j); u = ((np.arctan2(P[..., 0], P[..., 1]) / (2 * np.pi) + .5) * PL.SEG_W).astype(int) % PL.SEG_W; v = np.clip(((.5 - np.arcsin(P[..., 2] / l) / np.pi) * PL.SEG_W / 2).astype(int), 0, PL.SEG_W // 2 - 1); k = m[v, u]; ok = k < 11; w = ok.sum(1); f = np.isin(k, (5, 6, 7)).sum(1) / np.maximum(w, 1); g_ = w >= 6
            if g_.mean() < .3: continue
            az.append(a); q = g_ * np.clip(1.7 - D / 8.5, .06, 1); F_ += f * q; W_ += q; used += 1
            if used >= kmax: break
        if used < 2 or max(az, default=0) == min(az, default=0): return None
        S = np.where(W_ > .7, F_ / np.maximum(W_, 1e-6), 0).reshape(n, n); S = cv2.GaussianBlur(S, (0, 0), .8); o = []; T_ = S.copy()
        for _ in range(4):
            b = int(T_.argmax()); yy, xx = divmod(b, n)
            if T_[yy, xx] < .3: break
            o.append((round(float(T_[yy, xx]), 2), round(float(x + g[xx]), 2), round(float(y + g[yy]), 2), used)); T_[max(0, yy - 7):yy + 8, max(0, xx - 7):xx + 8] = 0
        return o

VEG, CAR = [8], [13, 14, 15]
def boles(X, Y, V):
    """街路樹の幹の、写真で測った位置と太さ: [[木の番号, dx, dy（m）, 太さ cm], …]"""
    p = f'{OUT}/tree/{X}_{Y}.json'; o = []
    if V is None or not V.on or not os.path.exists(p): return o
    import json
    for i, q in enumerate(json.load(open(p))):
        if q[0] == 7 or q[4] < 3.5 or not (X <= q[1] < X + 250 and Y <= q[2] < Y + 250): continue
        r = V.bole(q[1] - E0, q[2] - N0, q[3] - H0, q[4])
        if r and (r[3] >= 2 and r[4] < .15 and np.hypot(*r[:2]) < 1.7 or r[3] == 1 and np.hypot(*r[:2]) < .9): o.append([i, round(r[0], 2), round(r[1], 2), round(r[2] * 100)])
    return o

def unvox(q, n=1 << 30):
    """trees.py の升目 → 点 (n, 3)（L93 と標高）"""
    import base64
    b = base64.b64decode(q[9]); o = []; v = k = a = 0
    for c in b:
        v |= (c & 127) << k
        if c & 128: k += 7
        else: a += v; o.append(a); v = k = 0
    i = np.array(o, np.int64); D = q[8]; vs = q[6] / 100; p = np.stack([i % (D[0] * D[1]) % D[0], i % (D[0] * D[1]) // D[0], i // (D[0] * D[1])], -1); return i, (p + np.array(q[7]) + .5) * vs

def check(X, Y, out, cl, dbg=None):
    """小物と木を写真で確かめる。out['car'] から、いまは車のない所を除き、out['tree'] に木ごとの判定（0 = 消す、1 = そのまま、z = その高さ(m)より下の葉を消す）を入れる"""
    import facades_run as FR
    B = FR.charts_of(X, Y)[0]; V = Votes(X, Y, B); O = np.array([E0, N0, H0]); p = f'{OUT}/tree/{X}_{Y}.json'; J = json.load(open(p)) if os.path.exists(p) else []; T = []; rng = np.random.default_rng(1); can = []
    for q in J:
        if q[0] != 7 and q[4] > 4: can.append(q)
    CT = cKDTree(np.float64([q[1:3] for q in can])) if can else None; r = 250 / cl.shape[0] if cl is not None else 1; at = lambda x, y: int(cl[min(cl.shape[0] - 1, max(0, int((Y + 250 - y) / r))), min(cl.shape[1] - 1, max(0, int((x - X) / r)))]) if cl is not None else 0
    for q in J:
        i, P = unvox(q); h = P[:, 2] - q[3]; keep = 1
        if q[0] == 7:                                                                         # 生け垣・低木: 木の下や舗装の上の物は、写真に緑が写っていなければ消す
            a = V.ask((P if len(P) < 90 else P[rng.choice(len(P), 90, False)]) - O); s = [v[2][VEG].sum() / max(1e-3, 1 - v[2][11:19].sum()) for v in a if v[2][11:19].sum() < .6]; s = float(np.median(s)) if s else -1
            und = CT is not None and any(np.abs(np.array(can[k][1:3]) - q[1:3]).max() < 1.2 + .28 * can[k][4] for k in CT.query_ball_point(q[1:3], 9)); pav = at(q[1], q[2]) in (1, 2)
            if s >= 0: keep = 0 if s < (.42 if und else .22) else 1
            elif und and pav or h.max() < 1.0 and pav: keep = 0
            if dbg is not None: dbg.append(('low', q[1], q[2], round(h.max(), 1), len(P), 'und' if und else '', at(q[1], q[2]), round(s, 2), len(a), keep))
        else:
            top = q[4]
            a = V.ask((P if len(P) < 90 else P[rng.choice(len(P), 90, False)]) - O, rmax=34., rmin=3.5) if top > 2.5 else []; s = [v[2][VEG].sum() for v in a]; m = float(np.median(s)) if s else -1; days = len({v[0] for v in a})
            if days >= 2 and max(s) < .12 or len(a) >= 3 and max(s) < .06: keep = 0            # 切られた木
            elif top > 5 and q[0] != 5:                                                        # 街路樹の下枝: 樹冠からはなれた低い点（人・車・日よけ）を除く
                lo = h < 2.6; f = lo.mean(); hb = float(np.percentile(h, 4)); keep = round(max(2.3, min(hb - .9, 3.2)), 2) if f < .10 else 1
            if dbg is not None: dbg.append(('tree', q[1], q[2], top, len(P), q[0], at(q[1], q[2]), round(m, 2), len(a), keep))
        T.append(keep)
    import festival as FS
    for i in FS.tree(X, Y, J): T[i] = 0
    out['tree'] = T; K = []; Q = []; from scipy.ndimage import distance_transform_edt; import kerbs as KB, props as PRP, parked as PK, exist as EX; m_ = 24; M_ = np.zeros((cl.shape[0] + 2 * m_,) * 2, np.uint8) if cl is not None else None
    if cl is not None:                                                                       # 車道のふち（縁石・島・壁）までの距離。となりの升の分も少し見る
        n_ = cl.shape[0]
        for a_ in (-1, 0, 1):
            for b_ in (-1, 0, 1):
                q_ = cl if a_ == b_ == 0 else KB.classes(X + 250 * a_, Y + 250 * b_)
                if q_ is None: continue
                y0, x0 = m_ - b_ * n_, m_ + a_ * n_; u0, u1, v0, v1 = max(0, y0), min(n_ + 2 * m_, y0 + n_), max(0, x0), min(n_ + 2 * m_, x0 + n_); M_[u0:u1, v0:v1] = q_[u0 - y0:u1 - y0, v0 - x0:v1 - x0]
        ED = distance_transform_edt(M_ == 1) * r; LT = PRP.lots(); RD_ = PRP.roads(); RD_ = RD_[(abs(RD_[:, 0] - X - 125) < 170) & (abs(RD_[:, 1] - Y - 125) < 170) & (RD_[:, 4] > 0)]; RT_ = cKDTree(RD_[:, :2]) if len(RD_) else None
    else: RT_ = None
    edge = lambda x, y: float(ED[min(ED.shape[0] - 1, max(0, int((Y + 250 - y) / r) + m_)), min(ED.shape[1] - 1, max(0, int((x - X) / r) + m_))]) if cl is not None else 0.
    for c in out['car']:
        x, y, z, a, l, w, hm = c[:7]; e = np.radians(a); u, v, k = [g.ravel() for g in np.meshgrid(np.linspace(-.42, .42, 7) * l, np.linspace(-.42, .42, 4) * w, [.35, .75, 1.15])]; P = np.stack([x + u * np.cos(e) - v * np.sin(e), y + u * np.sin(e) + v * np.cos(e), z + k], -1); r_ = V.ask(P - O, rmax=22., rmin=2.); s = [t[2][CAR].sum() for t in r_ if t[2][11:13].sum() < .4]; dy = {}
        for t in r_:                                                                           # 日ごとに、近い写真を重く見て平均する（遠い写真では、うしろの車が重なって見える）
            oc = float(t[2][11:13].sum() + t[2][5:8].sum() + t[2][VEG].sum()); g_ = float(np.exp(-(np.mean(t[1]) if np.ndim(t[1]) else t[1]) / 5.5)) * max(0., 1 - oc)
            if oc < .6: e_ = dy.setdefault(t[0], [0., 0.]); e_[0] += g_ * float(t[2][CAR].sum()) / max(.25, 1 - oc); e_[1] += g_
        off_ = False; stay = 1; sure = sum(v_[1] > .22 and v_[0] < .15 * v_[1] for v_ in dy.values()); dy = {k_: v_[0] / max(v_[1], 1e-9) for k_, v_ in dy.items()}; seen, has = len(dy), sum(t > .40 for t in dy.values()); pv = np.mean([at(x + f * l * np.cos(e) - g * w * np.sin(e), y + f * l * np.sin(e) + g * w * np.cos(e)) == 2 for f in (-.4, 0, .4) for g in (-.4, 0, .4)]); src = c[9] if len(c) > 9 else 1
        # 駐車の列は、写真の日にたまたま空いていることがある。車道の上なら、2 日とも空いていた時だけ消す。歩道の上は、写真に写っているか、2 つの日に車があった時だけ残す
        if src == 1: ok = (2 if pv < .5 or has * 2 > seen else 0) if has > 0 else 1 if seen == 0 and pv < .3 else 0      # 写真でぼんやり見えただけの車
        elif src == 2: ok = 2 if has > 0 and (pv < .5 or has * 2 > seen) else 0 if sure >= 2 or pv >= .5 and sure else 1 if pv < .35 or seen == 0 and pv < .6 else 0
        else: ok = 2 if has > 0 else 0 if sure >= 3 or pv >= .5 and sure else 1
        if ok and RT_ is not None:                                                          # 縁石から離れて、道と同じ向き: 信号を待つ車か、走っている車
            d_, i_ = RT_.query((x, y)); pa = abs((RD_[i_, 2] - e + np.pi / 2) % np.pi - np.pi / 2) < .35
            off_ = off_ or bool(PK.near(x, y)); lt_ = any(g.contains(shapely.geometry.Point(x, y)) for g in LT)
            if not off_ and d_ < max(2.2, (RD_[i_, 3] or 5) / 2 + .3) and edge(x, y) > (2.1 if pa else 3.4) and not lt_: ok = -1
            if ok >= 0 and not off_ and not lt_:                                               # 公式の駐車場所でない所: 車の下の地面が写真に見えていて、車が写った日がなければ、いまは無い車
                q_ = np.array([[x + u_ * np.cos(e) - v_ * np.sin(e), y + u_ * np.sin(e) + v_ * np.cos(e)] for u_, v_ in ((-l / 2, -w / 2), (l / 2, -w / 2), (l / 2, w / 2), (-l / 2, w / 2))]) - O[:2]; dd = {}
                for t in EX.test(V, shapely.Polygon(q_).buffer(.12), lambda a_, b_: np.full(len(a_), z - H0), rmax=18., kmax=12): m_e = dd.setdefault(t[0], [0., 0., 0., 0.]); w_e = 1 / (3 + t[2]); m_e[0] += w_e * t[3]; m_e[1] += w_e * t[7]; m_e[2] += w_e; m_e[3] += (t[7] < .1) * (2 if t[2] < 5 else t[2] < 10)
                gd = sum(v_[0] > .55 * v_[2] and v_[1] < .2 * v_[2] for v_ in dd.values()); cd = sum(v_[1] > .4 * v_[2] for v_ in dd.values())
                if pv >= .35: ok = ok if cd > gd or cd and cd == gd and src >= 3 or not dd and src >= 3 else 0; stay = 0
                elif cd == 0 and (gd >= (2 if src == 3 else 1) or sum(v_[3] >= 2 and v_[1] < .15 * v_[2] for v_ in dd.values()) >= (1 if src < 3 else 2)): ok = 0; stay = 0
        Q.append((c, ok, pv, stay))
        if dbg is not None: dbg.append(('car', x, y, round(l, 1), round(pv, 2), seen, has, [round(t, 2) for t in s], ok))
    G = [q[0] for q in Q if q[1] == 2]                                                       # 写真の日にたまたま空いていた駐車の列: すぐ近くに確かな車があれば残す
    for c, ok, pv, stay in Q:
        if ok > 0 or ok == 0 and stay and pv < .3 and not (len(c) > 9 and c[9] == 1) and any(np.hypot(c[0] - g[0], c[1] - g[1]) < 7.5 and min(abs(c[3] - g[3]) % 90, 90 - abs(c[3] - g[3]) % 90) < 12 for g in G): K.append(c)
    out['car'] = K; return out
