"""写真 1 枚ごとの位置と向きの補正。
写真の「空と建物の境目」と、点群の屋根から計算した空の輪郭（スカイライン）が重なるように 6 自由度を合わせる。"""
import sys, os, numpy as np, cv2, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import *
import panolib as PL
from numba import njit
from scipy.ndimage import distance_transform_edt

NAZ = 1440; DEG = 0.25                       # 方位の刻み
PH0, PH1 = -20.0, 80.0; NPH = int((PH1 - PH0) / DEG)

@njit(cache=True, fastmath=True)
def skyline(B, V, x0, y1, cx, cy, cz, naz, rmax):
    """B, V: 建物・木の高さの格子（0.25 m、データなし = -1e9、行 0 = 北端）。方位ごとの最大仰角とその点"""
    H, W = B.shape
    out = np.full((naz, 6), -1e9)            # tan_b, r_b, z_b, tan_v, r_v, 0
    for i in range(naz):
        a = 2 * np.pi * i / naz; s = np.sin(a); c = np.cos(a)
        r = 0.8; tb = -1e9; rb = 0.; zb = 0.; tv = -1e9; rv = 0.
        while r < rmax:
            ix = int((cx + s * r - x0) * 4); iy = int((y1 - (cy + c * r)) * 4)
            if 0 <= ix < W and 0 <= iy < H:
                z = B[iy, ix]
                if z > -1e8:
                    t = (z - cz) / r
                    if t > tb: tb = t; rb = r; zb = z
                z = V[iy, ix]
                if z > -1e8:
                    t = (z - cz) / r
                    if t > tv: tv = t; rv = r
            r += 0.2 if r < 25 else 0.3 if r < 80 else 0.6
        out[i, 0] = tb; out[i, 1] = rb; out[i, 2] = zb; out[i, 3] = tv; out[i, 4] = rv
    return out

class Dsm:
    """窓ごとに建物・木・地面の格子を持つ"""
    def __init__(s, x0, y0, x1, y1, margin=220):
        s.x0 = np.floor(x0) - margin; s.y0 = np.floor(y0) - margin; s.x1 = np.ceil(x1) + margin; s.y1 = np.ceil(y1) + margin
        b = ras_window('bld', s.x0, s.y0, s.x1, s.y1); br = ras_window('brg', s.x0, s.y0, s.x1, s.y1)
        s.B = np.where(np.isnan(b), -1e9, b).astype(np.float32); s.Br = np.where(np.isnan(br), -1e9, br).astype(np.float32)
        v = ras_window('veg', s.x0, s.y0, s.x1, s.y1); s.V = np.where(np.isnan(v), -1e9, v).astype(np.float32)
        s.G = ras_window('gnd', s.x0, s.y0, s.x1, s.y1)
    def ground(s, x, y, r=1.5):
        i0 = int((x - r - s.x0) * 2); i1 = int((x + r - s.x0) * 2) + 1; j0 = int((s.y1 - y - r) * 2); j1 = int((s.y1 - y + r) * 2) + 1
        g = s.G[max(j0, 0):j1, max(i0, 0):i1]
        i0 = int((x - r - s.x0) * 4); i1 = int((x + r - s.x0) * 4) + 1; j0 = int((s.y1 - y - r) * 4); j1 = int((s.y1 - y + r) * 4) + 1
        b = s.Br[max(j0, 0):j1, max(i0, 0):i1]; b = b[b > -1e8]
        if len(b) > 30: return float(np.median(b))               # 橋の上
        g = g[~np.isnan(g)]
        if len(g) >= 4: return float(np.median(g))
        return s.ground(x, y, r * 2) if r < 12 else np.nan

def level_labels(seg, R):
    """領域分けの画像 → 格子の方位 × 仰角 の図（0.25°）"""
    th = np.radians(np.arange(NAZ) * DEG); ph = np.radians(PH1 - (np.arange(NPH) + .5) * DEG)
    T, F = np.meshgrid(th, ph)
    D = np.stack([np.sin(T) * np.cos(F), np.cos(T) * np.cos(F), np.sin(F)], -1).reshape(-1, 3).astype(np.float32)
    d = D @ R.astype(np.float32)
    lon = np.arctan2(d[:, 0], d[:, 1]); lat = np.arcsin(np.clip(d[:, 2], -1, 1))
    W = PL.SEG_W; u = ((lon / (2 * np.pi) + .5) * W).astype(int) % W; v = ((.5 - lat / np.pi) * W / 2).astype(int) - PL.SEG_Y0
    L = np.full(len(u), 10, np.uint8); ok = v >= PL.SEG_H; L[ok] = 0
    k = (v >= 0) & (v < PL.SEG_H); L[k] = seg[v[k], u[k]]
    return L.reshape(NPH, NAZ)

def sky_sdf(L):
    """空との境目までの符号つき距離（度。空でない側が +）と、境目の信頼度"""
    sky = (L == 10)
    # 上の端につながる空だけを空とする
    n, lab = cv2.connectedComponents(sky.astype(np.uint8), connectivity=4)
    top = np.unique(lab[:40][sky[:40]]); keep = np.isin(lab, top[top > 0]); big = keep
    # 電線・細い棒などを無視（小さい非空の島を空に）
    n2, lab2, st, _ = cv2.connectedComponentsWithStats((~big).astype(np.uint8), connectivity=8)
    for i in range(1, n2):
        if st[i, 4] < 60: big = big | (lab2 == i)
    # 方位は回り込むので左右に足して計算
    P = 200; b2 = np.concatenate([big[:, -P:], big, big[:, :P]], 1); l2 = np.concatenate([L[:, -P:], L, L[:, :P]], 1)
    din, ii = distance_transform_edt(~b2, return_indices=True); dout, jj = distance_transform_edt(b2, return_indices=True)
    S = np.where(b2, -dout + .5, din - .5) * DEG
    # 境目の下側（空でない側）のクラス
    bi = np.where(b2, jj[0], ii[0]); bj = np.where(b2, jj[1], ii[1])
    # 空でない側の画素: b2 の画素なら最も近い非空、そうでなければ最も近い空の 1〜3 px 先
    cls = np.where(b2, l2[bi, bj], 255)
    y, x = np.nonzero(~b2)
    vy = y - bi[y, x]; vx = x - bj[y, x]; n_ = np.maximum(np.hypot(vy, vx), 1)
    yy = np.clip(np.round(bi[y, x] + vy / n_ * 2), 0, NPH - 1).astype(int); xx = np.clip(np.round(bj[y, x] + vx / n_ * 2), 0, b2.shape[1] - 1).astype(int)
    cls[y, x] = l2[yy, xx]
    W = np.isin(cls, (2, 3)).astype(np.float32)
    s = slice(P, P + NAZ)
    return S[:, s].astype(np.float32), W[:, s], big

def sample(S, th, ph):
    """双一次補間（th, ph は度）"""
    u = (th / DEG) % NAZ; v = np.clip((PH1 - ph) / DEG - .5, 0, NPH - 1.001)
    i0 = np.floor(u).astype(int); fu = u - i0; i0 %= NAZ; i1 = (i0 + 1) % NAZ; j0 = np.floor(v).astype(int); fv = v - j0
    a = S[j0, i0]; b = S[j0, i1]; c = S[j0 + 1, i0]; d = S[j0 + 1, i1]
    val = (a * (1 - fu) + b * fu) * (1 - fv) + (c * (1 - fu) + d * fu) * fv
    gu = ((b - a) * (1 - fv) + (d - c) * fv) / DEG; gv = -((c - a) * (1 - fu) + (d - b) * fu) / DEG
    return val, gu, gv

def model_points(sk, C):
    """スカイラインの 3D の点（段差の縦の線も足す）"""
    az = np.radians(np.arange(NAZ) * 360 / NAZ); tb, rb, zb, tv = sk[:, 0], sk[:, 1], sk[:, 2], sk[:, 3]
    ok = (tb > np.tan(np.radians(2))) & (tv < tb - 0.01)
    x = C[0] + np.sin(az) * rb; y = C[1] + np.cos(az) * rb
    P = [np.c_[x, y, zb][ok]]
    ph = np.degrees(np.arctan(np.maximum(tb, -5)))
    j = (np.arange(NAZ) + 1) % NAZ; dph = ph[j] - ph
    for i in np.nonzero(np.abs(dph) > 1.0)[0]:
        a, b = (i, j[i]) if dph[i] < 0 else (j[i], i)            # a = 高い方
        if not ok[a] or tv[b] > tb[b] - .01 or tb[a] < 0: continue
        if rb[b] < rb[a] and rb[b] > 0 and tb[b] > 0: continue      # 低い方が手前のときは縦線は見えない場合がある
        lo = max(ph[b], 3.0); hi = ph[a]; n = int((hi - lo) / .5)
        if n < 1: continue
        e = np.radians(lo + (np.arange(n) + .5) * (hi - lo) / n); P.append(np.c_[np.full(n, x[a]), np.full(n, y[a]), C[2] + np.tan(e) * rb[a]])
    return np.concatenate(P)

def small_rot(yaw, pit, rol):
    """世界の軸での小さな回転（度）: yaw = 上の軸（時計回り）, pit = 東の軸, rol = 北の軸"""
    a, b, c = np.radians([yaw, pit, rol])
    Rz = np.array([[np.cos(a), np.sin(a), 0], [-np.sin(a), np.cos(a), 0], [0, 0, 1]])
    Rx = np.array([[1, 0, 0], [0, np.cos(b), -np.sin(b)], [0, np.sin(b), np.cos(b)]])
    Ry = np.array([[np.cos(c), 0, np.sin(c)], [0, 1, 0], [-np.sin(c), 0, np.cos(c)]])
    return Rz @ Rx @ Ry

def angles(P, C, Rd):
    q = (P - C) @ Rd                       # 補正の回転の逆を掛ける
    D = np.hypot(q[:, 0], q[:, 1]); return np.degrees(np.arctan2(q[:, 0], q[:, 1])) % 360, np.degrees(np.arctan2(q[:, 2], D)), q, D

def refine(dsm, S, W, C0, sig, scales=(2.0, 1.2, .8, .5, .4, .4), p0=None, rmax=180, fixed=None):
    """p = (dx, dy, dz, yaw, pitch, roll)。sig = 事前の幅。戻り値 p, 質の指標"""
    p = np.zeros(6) if p0 is None else np.array(p0, float); pr = np.zeros(6) if p0 is None else np.array(p0, float)
    sig = np.array(sig, float); info = None
    for it, sc in enumerate(scales):
        C = C0 + p[:3]
        sk = skyline(dsm.B, dsm.V, dsm.x0, dsm.y1, C[0], C[1], C[2], NAZ, rmax)
        P = model_points(sk, C)
        if len(P) < 60: return p, dict(n=len(P), med=9.9, fr=0.0, cov=None)
        for inner in range(3):
            Rd = small_rot(*p[3:]); C = C0 + p[:3]
            th, ph, q, D = angles(P, C, Rd)
            r, gu, gv = sample(S, th, ph); w0 = W[np.clip(((PH1 - ph) / DEG).astype(int), 0, NPH - 1), (th / DEG).astype(int) % NAZ]
            w = w0 / (1 + (r / sc) ** 2) ** 2
            # 数値微分
            J = np.zeros((len(P), 6)); eps = np.array([.05, .05, .05, .05, .05, .05])
            for k in range(6):
                p2 = p.copy(); p2[k] += eps[k]
                t2, f2, _, _ = angles(P, C0 + p2[:3], small_rot(*p2[3:])) if k >= 3 else angles(P, C0 + p2[:3], Rd)
                J[:, k] = (gu * ((t2 - th + 180) % 360 - 180) + gv * (f2 - ph)) / eps[k]
            s2 = .35 ** 2; m = max(len(P) / 40., 1.0)                # 近い点どうしは独立でないので重みを下げる
            A = (J * w[:, None]).T @ J / s2 / m; g = (J * w[:, None]).T @ r / s2 / m
            A += np.diag(1 / sig ** 2); g += (p - pr) / sig ** 2
            dp = -np.linalg.solve(A, g); dp = np.clip(dp, -1.5, 1.5); p = p + dp
            if np.abs(dp).max() < .004: break
    good = w0 > 0; ar = np.abs(r[good]); am = np.radians(ar) * np.hypot(D[good], q[good, 2]) if good.any() else np.ones(1) * 9                      # am: ずれを m で
    info = dict(n=int(len(P)), nv=int(good.sum()), med=float(np.median(ar)) if good.any() else 9.9, fr=float((ar < .7).mean()) if good.any() else 0.0, mm=round(float(np.median(am)), 3), fm=round(float(((am < .25) | (ar < .6)).mean()), 3) if good.any() else 0., cov=np.sqrt(np.diag(np.linalg.inv(A))).round(3).tolist())
    return p, info

def coarse(dsm, S, W, C0, rad=6.0, step=1.0, yaws=np.arange(-12, 12.1, 1.0), p0=None, sigxy=3.0, sigyaw=6.0):
    """位置と方位のおおまかな探索（GoPro 用）"""
    best = (1e9, None); p0 = np.zeros(6) if p0 is None else np.array(p0, float)
    n = int(rad / step); res = []
    for i in range(-n, n + 1):
        for j in range(-n, n + 1):
            if i * i + j * j > n * n + 1: continue
            p = p0.copy(); p[0] += i * step; p[1] += j * step; C = C0 + p[:3]
            sk = skyline(dsm.B, dsm.V, dsm.x0, dsm.y1, C[0], C[1], C[2], 360, 120)
            tb, tv = sk[:, 0], sk[:, 3]; ok = (tb > .05) & (tv < tb - .01)
            if ok.sum() < 40: continue
            th = np.nonzero(ok)[0].astype(float); ph = np.degrees(np.arctan(tb[ok])); Rp = small_rot(0, p[4], p[5])
            jv = np.clip(((PH1 - ph) / DEG).astype(int), 0, NPH - 1)
            for y in yaws:
                u = (((th - (p[3] + y)) % 360) / DEG).astype(int) % NAZ
                r = np.minimum(np.abs(S[jv, u]), 4.0); w = W[jv, u]
                c = (r * w).sum() / max(w.sum(), 40) + .15 * ((i * i + j * j) * step * step / sigxy ** 2 + (y / sigyaw) ** 2) ** .5
                res.append((c, p[0], p[1], p[3] + y))
    if not res: return p0, 9.9, 9.9
    res.sort(); p = p0.copy(); p[0], p[1], p[3] = res[0][1:]
    # 2 番目の谷との差（あいまいさ）
    alt = [r for r in res if np.hypot(r[1] - p[0], r[2] - p[1]) > 2.5 or abs(r[3] - p[3]) > 4]
    return p, res[0][0], (alt[0][0] if alt else 9.9)
