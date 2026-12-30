"""街路樹の幹の、本当の位置・太さ・枝分かれの高さを、360° 写真の領域分け（木 = 幹もふくむ）から測る。
市の台帳の位置は 1〜3 m ずれている事がある。まわり ±4.5 m の升目の点ごとに「ここに幹が立っていたら、どの写真でも幹の形に写っているか」を数え、いちばん合う所を幹とする。
使い方: python3 troncs.py n X,Y …   出力 $OUT/tronc/X_Y.json = {木の番号: [x, y（L93）, 太さ cm, 枝分かれの高さ m（0 = 不明）, 写真の数, 点数, 種類（2 = 写真で見つけた、1 = となりのずれに合わせた）]}"""
import os, sys, json, math, cv2, numpy as np
from common import *
import panolib as PL
from scipy.optimize import linear_sum_assignment as LSA
D = OUT + '/tronc'; W, HH = PL.SEG_W, PL.SEG_W // 2
DEG = 360. / W; E0_, E1_ = 24., -52.; NR = int(round((E0_ - E1_) / DEG)); EL = np.radians(E0_ - (np.arange(NR) + .5) * DEG); AZ = np.radians((np.arange(W) + .5) * DEG)          # 水平にそろえた図（横 = 北から時計回りの向き、縦 = 仰角 +24°〜−52°）
_dir = np.stack([np.sin(AZ)[None] * np.cos(EL)[:, None], np.cos(AZ)[None] * np.cos(EL)[:, None], np.repeat(np.sin(EL)[:, None], W, 1)], -1).astype(np.float32)

def look(V, j, P):
    """点 P（…, 3）が写真 j のどの領域に写っているか"""
    u = (P - V.C[j]) @ V.R[j]; l = np.linalg.norm(u, axis=-1); a = V.seg(j); return a[np.clip(((.5 - np.arcsin(np.clip(u[..., 2] / l, -1, 1)) / np.pi) * HH).astype(int), 0, HH - 1), ((np.arctan2(u[..., 0], u[..., 1]) / (2 * np.pi) + .5) * W).astype(int) % W]

def level(V, j):
    """領域分けの図を、水平にそろえる"""
    u = _dir @ V.R[j].astype(np.float32); a = V.seg(j); return a[np.clip(((.5 - np.arcsin(np.clip(u[..., 2], -1, 1)) / np.pi) * HH).astype(int), 0, HH - 1), ((np.arctan2(u[..., 0], u[..., 1]) / (2 * np.pi) + .5) * W).astype(int) % W]

def feet(V, j, zf):
    """1 枚の写真から、地面まで届いた幹を読む → [(x, y, カメラからの距離, 向き rad, 太さ m, 足もとが見えるか, 柱の割合)]"""
    a = level(V, j); C = V.C[j]; g = (a == 8) | (a == 5); r0 = int(E0_ / DEG); zc = C[2]; h0 = float(zc - zf(C[0], C[1])[0]); O = []
    if not .8 < h0 < 4: return O
    rows = np.arange(NR)[:, None]; low = g[r0 - 2:]; first = np.where(low[:int(9 / DEG)].any(0), low[:int(9 / DEG)].argmax(0), -1); n = low.shape[0]; b = np.full(W, -1)          # 地平線（高さ 2.3 m）のあたりから下へ、緑が続く所の下の端
    stop = ~low; stop = np.where(np.arange(n)[:, None] >= np.maximum(first, 0)[None], stop, False); end = np.where(stop.any(0), stop.argmax(0), n); b = np.where(first >= 0, r0 - 2 + end, -1)                     # b: 緑でなくなる最初の行
    el = np.radians(E0_ - b * DEG); d = np.where((b > 0) & (el < -np.radians(3.)), h0 / np.tan(np.maximum(-el, 1e-3)), np.nan)
    for _ in range(2): gx, gy = C[0] + np.sin(AZ) * np.nan_to_num(d, nan=5.).clip(0, 40), C[1] + np.cos(AZ) * np.nan_to_num(d, nan=5.).clip(0, 40); d = np.where(np.isfinite(d), (zc - zf(gx, gy)) / np.tan(np.maximum(-el, 1e-3)), np.nan)
    d = np.where((d > 1.2) & (d < 19), d, np.nan); under = np.array([a[min(b[u] + 2, NR - 1), u] if b[u] > 0 else 255 for u in range(W)]); u0 = 0; used = np.zeros(W, bool)
    for u in np.argsort(np.nan_to_num(d, nan=99.)):                                             # 近い足もとから順に、同じ距離の続きをまとめる
        if used[u] or not np.isfinite(d[u]): continue
        D = d[u]; tol = .10 * D + .12; i = k = u; m = int(math.degrees(1.7 / D) / DEG) + 2
        while u - i < m and np.isfinite(d[(i - 1) % W]) and d[(i - 1) % W] < D + tol: i -= 1
        while k - u < m and np.isfinite(d[(k + 1) % W]) and d[(k + 1) % W] < D + tol: k += 1
        ix = np.arange(i, k + 1) % W; used[ix] = True; w = (k - i + 1) * math.radians(DEG) * D
        if not .07 < w < 1.75: continue
        s = max(2, int(math.degrees(.22 / D) / DEG)); hs = [np.nanmin(np.where(np.isfinite(d[q]), h0 - D * np.tan(np.maximum(-el[q], 0.)), 9.)) for q in (np.arange(i - s - 3, i - s) % W, np.arange(k + s + 1, k + s + 4) % W)]          # 両わきは、その距離で高さ .4 m より上まで緑がない
        if min(hs) < .42: continue
        # 高さ .8〜1.8 m での太さと中心
        L = []
        for h in np.arange(.8, 1.81, .2):
            r = int((E0_ - math.degrees(math.atan2(-(h0 - h), D))) / DEG); r = min(max(r, 0), NR - 1); q = np.arange(i - 14, k + 15) % W; f = g[r, q]; c = 14 + (k - i) // 2
            if not f[max(0, c - 2):c + 3].any(): continue
            c += int(np.array([-2, -1, 0, 1, 2])[f[c - 2:c + 3]][np.abs(np.array([-2, -1, 0, 1, 2])[f[c - 2:c + 3]]).argmin()]); p = c
            while p > 0 and f[p - 1]: p -= 1
            e = c
            while e < len(f) - 1 and f[e + 1]: e += 1
            L.append((e - p + 1, i - 14 + (p + e) / 2))
        if len(L) < 3: continue
        L = np.array(L); wd = float(np.median(L[:, 0])) * math.radians(DEG) * D; cu = float(np.median(L[:, 1])); az = (cu + .5) * math.radians(DEG); un = under[ix]; seen = np.isin(un, (0, 1, 9)).mean() > .5; hid = np.isin(un, (11, 12, 13, 14, 15, 17, 18)).mean() > .4
        if not seen and not hid or wd > 1.7: continue
        hr = slice(int((E0_ - math.degrees(math.atan2(-(h0 - 1.8), D))) / DEG), b[u]); po = float((a[hr][:, ix] == 5).mean()); R = D + min(.6, max(.05, wd / 2 * .9)); O.append((C[0] + math.sin(az) * R, C[1] + math.cos(az) * R, R, az, wd, int(seen), po))
    return O

def solve(P, C, R0=.9):
    """観測（位置・距離・向き）を、同じ幹どうしにまとめる → [[x, y, 点数, 写真の数, 太さ, 柱の割合, ずれ]]"""
    if not len(P): return np.zeros((0, 7))
    P = np.array(P); n = len(P); e = np.stack([np.sin(P[:, 3]), np.cos(P[:, 3])], -1); sa = np.where(P[:, 5] > 0, .22 + .045 * P[:, 2], 2.5); sc = .10 + .012 * P[:, 2]; w0 = np.where(P[:, 5] > 0, 1., .45) / (1 + (P[:, 2] / 11.) ** 2) * (1 - .45 * P[:, 6]); ph = P[:, 7].astype(int)
    def score(q):
        t = q[None] - P[:, None, :2] if q.ndim == 2 else (q - P[:, :2])[:, None]; al = (t * e[:, None]).sum(-1); cr = (t * np.stack([e[:, 1], -e[:, 0]], -1)[:, None]).sum(-1); return np.exp(-.5 * (cr / sc[:, None]) ** 2) * (.72 * np.exp(-.5 * (al / sa[:, None]) ** 2) + .28 * np.exp(-.5 * (al / (2.6 * sa[:, None])) ** 2)) * w0[:, None], al, cr
    left = np.ones(n, bool); O = []
    while left.any():
        S = score(P[:, :2])[0] * left[:, None]; best = np.zeros(n)
        for f in np.unique(ph): best += S[ph == f].max(0)                                      # 1 枚の写真は 1 回だけ数える
        best[~left] = -1; k = int(best.argmax()); q = P[k, :2].copy()
        if best[k] < .12: break
        for _ in range(8):
            s, al, cr = score(q); s = s[:, 0] * left; A = np.zeros((2, 2)); b = np.zeros(2)
            for i in np.nonzero(s > .02 * w0)[0]: M = s[i] * (np.outer(e[i], e[i]) / (sa[i] ** 2 + al[i, 0] ** 2) + np.outer((e[i, 1], -e[i, 0]), (e[i, 1], -e[i, 0])) / sc[i] ** 2); A += M; b += M @ P[i, :2]
            if np.linalg.det(A) < 1e-9: break
            q2 = np.linalg.solve(A, b)
            if np.hypot(*(q2 - q)) < .01: q = q2; break
            q = q2
        s, al, cr = score(q); s = s[:, 0] * left; mem = s > .15 * w0; sc_ = sum(s[ph == f].max() for f in np.unique(ph)); near = left & (np.hypot(*(P[:, :2] - q).T) < R0); left &= ~(mem | near)
        if mem.any(): O.append([q[0], q[1], sc_, len(np.unique(ph[mem])), float(np.average(P[mem, 4], weights=s[mem])), float(np.average(P[mem, 6], weights=s[mem])), float(np.average(np.hypot(al[mem, 0] * .4, cr[mem, 0]), weights=s[mem]))])
    return np.array(O).reshape(-1, 7)

def cams(V, x, y, z, r=17., kmax=9):
    i = np.array(V.t.query_ball_point((x, y), r), int)
    if not len(i): return i
    d = np.hypot(*(V.C[i, :2] - (x, y)).T); o = np.argsort(d)[:kmax * 5]; i = i[o]; i = i[~V.scene.blocked(V.C[i], np.repeat(np.float64([[x, y, z + 2.2]]), len(i), 0), eps=.8)]; az = []; R = []
    for j in i:                                                                                # 向きのちがう写真を選ぶ
        a = math.degrees(math.atan2(x - V.C[j, 0], y - V.C[j, 1]))
        if sum(abs((a - b + 180) % 360 - 180) < 7 for b in az) >= 2: continue
        az.append(a); R.append(j)
        if len(R) >= kmax: break
    return np.array(R, int)

def shape(V, js, x, y, z):
    """幹の太さ（m）と、枝分かれ（木の領域が急に広がる所）の高さ（m）"""
    hs = np.arange(.6, 7.01, .15); w = np.arange(-1.8, 1.801, .05); L, F = [], []; m = len(w) // 2
    for j in js:
        c = V.C[j, :2]; t = np.array([x, y]) - c; d = float(np.hypot(*t)); t /= max(d, 1e-6)
        if not 2.6 < d < 13: continue
        P = np.stack(np.broadcast_arrays(x + t[1] * w[None], y - t[0] * w[None], z + hs[:, None]), -1); a = look(V, j, P); g = (a == 8) | (a == 5); wd = np.full(len(hs), np.nan)
        for i, r in enumerate(g):
            k = np.nonzero(r[m - 6:m + 7])[0]
            if not len(k): continue
            u = v = m - 6 + k[np.abs(k - 6).argmin()]
            while u > 0 and r[u - 1]: u -= 1
            while v < len(r) - 1 and r[v + 1]: v += 1
            wd[i] = (v - u + 1) * .05
        lo = hs < 2.; ok = np.isfinite(wd)
        if (ok & lo).sum() < 5: continue
        b = float(np.nanmedian(wd[lo]))
        if b > 1.9: continue
        L.append((b - .7 * 2 * np.pi * d / W, d)); k = np.nonzero(ok & (wd > max(1.55 * b, b + .35)) & (hs > 1.5))[0]; k = [i for i in k if i + 2 < len(hs) and (ok[i:i + 3] & (wd[i:i + 3] > 1.4 * b)).all()]
        F.append(float(hs[k[0]]) if k else 7.5)
    if not L: return 0., 0.
    L = np.array(L); return float(np.median(L[:, 0])), float(np.median(F))

def poles(f):
    """poles.py が見つけた柱の位置（原点から m）"""
    if not os.path.exists(f): return []
    o = []
    for q in json.load(open(f)):
        a = (q.get('x'), q.get('y')) if isinstance(q, dict) else (q[0], q[1]) if isinstance(q, list) and len(q) > 1 else None
        if a and all(isinstance(v, (int, float)) for v in a): o.append(a)
    return o

def low(V, q, x, y, zg):
    """低い所の葉: 点群は上の葉にさえぎられて少ないので、樹冠の真下の升目のうち、どの写真でも緑に見える所（樹冠のふちに近い所だけ）を足す → 升目の番号 (n, 3)（trees.py の升目の座標）"""
    import votes as VO
    i, L = VO.unvox(q); vs = q[6] / 100; I = np.round(L / vs - .5).astype(int); bx = I[:, :2].min(0) - 2; n = I[:, :2].max(0) - bx + 3; m = np.zeros(n[::-1], np.uint8); m[I[:, 1] - bx[1], I[:, 0] - bx[0]] = 1; m = cv2.morphologyEx(m, cv2.MORPH_CLOSE, np.ones((3, 3), np.uint8)); dt = cv2.distanceTransform(m, cv2.DIST_L2, 5) * vs
    top = min(.5 * q[4], 8.); z0 = int(math.ceil((zg + H0 + 1.7) / vs - .5)); z1 = int((zg + H0 + top) / vs - .5); yy, xx = np.nonzero(m)
    if z1 <= z0 or not len(yy): return np.zeros((0, 3), int)
    K = np.stack([np.repeat(xx + bx[0], z1 - z0 + 1), np.repeat(yy + bx[1], z1 - z0 + 1), np.tile(np.arange(z0, z1 + 1), len(xx))], -1); ed = np.repeat(dt[yy, xx], z1 - z0 + 1); P_ = (K + .5) * vs - (E0, N0, H0); h = P_[:, 2] - zg; r = np.hypot(P_[:, 0] - x, P_[:, 1] - y); k = (ed < max(1.3, 1.25 * vs)) & (r > np.maximum(1.5, 2.6 - .25 * h)); K, P_ = K[k], P_[k]
    if not len(K): return K
    js = cams(V, float(P_[:, 0].mean()), float(P_[:, 1].mean()), zg + 1.5, 24., 10); yes = np.zeros(len(K)); no = np.zeros(len(K)); sd = np.zeros(len(K))
    for j in js:
        e = V.C[j, :2] - (x, y); e /= max(np.hypot(*e), 1e-6); sd = np.maximum(sd, (P_[:, :2] - (x, y)) @ e)            # カメラの側（道の側）へどれだけ出ているか
        d = np.linalg.norm(P_ - V.C[j], axis=1); a = look(V, j, P_); ok = (a < 11) & (d > 2.); yes += ok & (a == 8); no += ok & (a != 8) & (a != 5) & (a != 7)
    g = (yes >= 2) & (no <= .13 * (yes + no)) & (h[k] > np.where(sd > 1.2, 4.6, np.where(sd > .2, 3.2, 1.8))); K = K[g]
    if not len(K): return K
    S = {tuple(c) for c in I.tolist()} | {tuple(c) for c in K.tolist()}; nb = np.array([sum((a + u, b + v, c + w) in S for u in (-1, 0, 1) for v in (-1, 0, 1) for w in (-1, 0, 1)) for a, b, c in K.tolist()]); return K[nb > 5]                                    # ぽつんと離れた升目は使わない

def cell(X, Y, dbg=None):
    import facades_run as FR, votes as VO, ground as GR
    f = f'{OUT}/tree/{X}_{Y}.json'; J = json.load(open(f)) if os.path.exists(f) else []; T = [i for i, q in enumerate(J) if q[0] not in (6, 7) and q[4] >= 3.5 and X - 2 <= q[1] < X + 252 and Y - 2 <= q[2] < Y + 252]; R = {}
    B = FR.charts_of(X, Y)[0]; V = VO.Votes(X, Y, B)
    if not T or not V.on: return {'t': {}, 'low': {}}
    zf0 = GR.dtm(X, Y); zf = lambda a, b: zf0(np.atleast_2d(a), np.atleast_2d(b)).ravel(); xy = np.array([[J[i][1] - E0, J[i][2] - N0] for i in T]); P = []
    from scipy.spatial import cKDTree
    dc = cKDTree(xy).query(V.C[:, :2])[0]
    for j in np.nonzero(dc < 19)[0]: P += [(*o, j) for o in feet(V, j, zf)]
    U0 = solve(P, V.C); f = f'{OUT}/pole/{X}_{Y}.json'; PO = [(q[0], q[1]) for q in poles(f)]
    if len(U0) and PO: U0 = U0[~((cKDTree(np.array(PO)).query(U0[:, :2])[0] < .5) & ((U0[:, 4] < .42) | (U0[:, 5] > .5)))]              # 街灯や標識の柱
    hb = np.array([.35, .6, .85, 1.1, 1.35, 1.6, 1.85]); con = np.zeros(len(U0)); sup = np.zeros(len(U0))
    for a, q in enumerate(U0):                                                                  # ほかの写真でも、そこに幹が立っているか（見えるはずなのに無ければ減点）
        z = float(zf(q[0], q[1])[0])
        for j in cams(V, q[0], q[1], z, 13.):
            e = V.C[j, :2] - q[:2]; dd = float(np.hypot(*e)); e /= max(dd, 1e-6); m = np.array([e[1], -e[0]]); w = min(max(q[4], .16), 1.) * .22
            if dd < 2: continue
            L = look(V, j, np.array([[(q[0] + m[0] * o, q[1] + m[1] * o, z + h) for o in (-w, 0, w)] for h in hb])); v = L < 11
            if v.mean() < .6: continue
            f = (np.isin(L, (5, 8)) & v).sum() / v.sum(); r = 1 / (1 + (dd / 11.) ** 2); con[a] += r * max(0., .55 - f) / .55; sup[a] += r * f
    if dbg is not None: dbg.update(P=P, U=np.c_[U0, con, sup], V=V, zf=zf)
    kd = np.array([J[i][0] for i in T]); near = [(lambda q: q[(np.hypot(*(xy[q] - p).T) < 60)])(np.argsort(np.hypot(*(xy - p).T) + 40. * (kd != kd[a]))[:14]) for a, p in enumerate(xy)]; sh = np.zeros((len(T), 2)); has = np.zeros(len(T), bool)
    for it in range(3):
        # 木と候補の組み合わせ: 点数が高く、（となりの木のずれを足した）台帳の位置に近い物から
        U = [(q[0], q[1], min(q[2], 1.3) * (1 if q[3] > 1 else .55) - .7 * con[a]) for a, q in enumerate(U0)]
        if not U: break
        U = np.array(U); d = np.hypot(xy[:, None, 0] + sh[:, None, 0] - U[None, :, 0], xy[:, None, 1] + sh[:, None, 1] - U[None, :, 1]); lim = 4.4 if it == 0 else 3.0; cost = np.where(d < lim, d * (.09 if it == 0 else .15) - U[None, :, 2], 5.); a, b = LSA(np.c_[cost, np.full((len(T), len(T)), -.12)]); m = {int(i): int(k) for i, k in zip(a, b) if k < len(U) and cost[i, k] < -.12 and (U0[k, 3] > 1 and U[k, 2] > .55 and U0[k, 4] < (1.25 if J[T[i]][4] < 18 else 1.5) or it > 0 and np.hypot(*sh[i]) > .05 and d[i, k] < 1. and U[k, 2] > .2)}; s2 = np.zeros_like(sh); has[:] = False
        for i, k in m.items(): has[i] = True
        off = np.array([U[m[i], :2] - xy[i] if i in m else (np.nan, np.nan) for i in range(len(T))])
        for i in range(len(T)):
            n = [k for k in near[i] if has[k] and k != i][:7]
            if len(n) >= 3: q = off[n]; c = np.median(q, 0); mad = np.median(np.hypot(*(q - c).T)); s2[i] = c * float(np.clip(1.5 - mad, 0, 1))
        sh = s2
    bad = [i for i in m if V.scene.blocked(np.float64([[*xy[i], J[T[i]][3] - H0 + 1.2]]), np.float64([[U[m[i], 0], U[m[i], 1], J[T[i]][3] - H0 + 1.2]]), eps=.05)[0]] if len(U0) else []; has[bad] = False                    # 塀や壁の向こうへは動かさない
    for i in range(len(T)):
        k = T[i]
        if has[i]:
            u, v, s = U[m[i]]; js = cams(V, u, v, J[k][3] - H0, 14.); w, hf = shape(V, js, u, v, float(zf(u, v)[0])); q = U0[m[i]]; R[k] = [round(u + E0, 2), round(v + N0, 2), round(min(w or 9, q[4]) * 100), round(hf, 1), int(q[3]), round(float(s), 2), 2]
        elif np.hypot(*sh[i]) > 1.1 and i not in bad: R[k] = [round(xy[i, 0] + sh[i, 0] + E0, 2), round(xy[i, 1] + sh[i, 1] + N0, 2), 0, 0, 0, 0, 1]
    if dbg is not None: dbg.update(sh=sh, has=has.copy(), bad=bad, m=m, T=T, xy=xy)
    LO = {}
    for i in range(len(T)):
        k = T[i]; q = J[k]; r = R.get(k)
        if q[4] < 7 or q[0] not in (0, 1, 2, 3, 8): continue
        x, y = (r[0] - E0, r[1] - N0) if r else xy[i]; c = low(V, q, x, y, float(zf(x, y)[0]))
        if len(c): LO[k] = c
    if dbg is not None: dbg['low'] = LO
    return {'t': R, 'low': {k: b64(np.asarray(c, np.int32)) for k, c in LO.items()}}

def b64(a): import base64, zlib; return base64.b64encode(zlib.compress((a - a.min(0)).astype(np.uint8).tobytes(), 9)).decode() + '|' + ','.join(map(str, a.min(0)))
def unb64(s): import base64, zlib; a, o = s.split('|'); return np.frombuffer(zlib.decompress(base64.b64decode(a)), np.uint8).reshape(-1, 3).astype(int) + np.array(list(map(int, o.split(','))))

def run(k):
    import time; X, Y = k; t = time.time(); p = f'{D}/{X}_{Y}.json'
    if os.path.exists(p) and not os.environ.get('REDO'): return
    os.makedirs(D, exist_ok=True); R = cell(X, Y); json.dump(R, open(p + '.tmp', 'w'), separators=(',', ':')); os.replace(p + '.tmp', p); R, L = R['t'], R['low']; a = [r for r in R.values() if r[6] == 2]; print(X, Y, 'found', len(a), 'moved with neighbours', len(R) - len(a), 'low', len(L), sum(len(unb64(c)) for c in L.values()), round(time.time() - t, 1), 's', flush=True)
if __name__ == '__main__':
    from multiprocessing import Pool
    L = [tuple(map(int, a.split(','))) for a in sys.argv[2:]]
    if int(sys.argv[1]) < 2: [run(k) for k in L]
    else:
        with Pool(int(sys.argv[1])) as P: list(P.imap_unordered(run, L))
