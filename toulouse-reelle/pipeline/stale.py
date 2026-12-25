"""古い写真を見つける: 道が造り直された所では、撮った日の古い写真（5 cm 航空写真、20 cm 航空写真、古い 360° 写真）を使わない。

路面の標示（白線・自転車の印・バス停のぎざぎざ線など、細くて明るい模様）を手がかりにする。古い写真にある標示の模様を、
あとの日に撮った写真の同じ所と重ねて、同じ模様がどれだけ残っているか（回帰の傾き）を測る。残っていなければ、その一帯は
造り直されている。
"""
import numpy as np, cv2

DAY = {'pcrs': '2019-06-01', 'hr': '2022-07-01'}                                             # 航空写真の日付（だいたい）
el = lambda k: cv2.getStructuringElement(2, (k, k))
gb = lambda a, s: cv2.GaussianBlur(a.astype(np.float32), (0, 0), s)

def burnt(a):
    """日なたが真っ白にとんだ所（白線のような細い物は除く）。模様も色も分からない"""
    k = cv2.morphologyEx((a.min(-1) > 236).astype(np.uint8), cv2.MORPH_OPEN, np.ones((5, 5), np.uint8)); return cv2.dilate(k, np.ones((5, 5), np.uint8)) > 0

def band(L): a = gb(L.mean(-1) if L.ndim == 3 else L, .6); return a - gb(a, 4.)
def thin(L): a = gb(L.mean(-1), .6); return a - gb(cv2.morphologyEx(a, cv2.MORPH_OPEN, el(7)), 1.)

def match(a, m, f, w, R):
    """模様 a（印の重み m）が、写真 f（重み w）にどれだけ残っているか。戻り値: 傾き、相関、手がかりの量"""
    q = w * m; W = gb(q, R) + 1e-5; a_ = a - gb(q * a, R) / W; f_ = f - gb(q * f, R) / W; E = gb(q * a_ * a_, R); Vf = gb(q * f_ * f_, R); b = np.full(a.shape, -9, np.float32)
    for dx in (-1, 0, 1):
        for dy in (-1, 0, 1): b = np.maximum(b, gb(q * a_ * np.roll(f_, (dy, dx), (0, 1)), R) - (3e-7 if dx or dy else 0))
    return b / (E + 2e-6), b / (np.sqrt(E * Vf) + 2e-6), E

def steps(v, L):
    """日なたと日かげのさかい目（1.2 m より広い明るさの段差）のそば。影を直した残りが、白線とまぎれる"""
    a = cv2.medianBlur((L.mean(-1) - (v['m'].astype(np.float32) * float(np.mean(v['rho'])) if 'm' in v else 0)).astype(np.float32), 5); g = np.hypot(cv2.Sobel(a, cv2.CV_32F, 1, 0) / 8, cv2.Sobel(a, cv2.CV_32F, 0, 1) / 8); return cv2.dilate((g > .10).astype(np.uint8), el(7)) > 0

def streets(A, B, x0, y1, RL, S=20.):
    """手がかりを、通りに沿って前後 40 m くらいまとめる（通りはひと続きで造り直される）。戻り値: 消えた分、残っている分、車道のふちからの遠さ"""
    import props as PR; N = A.shape[0]; R = PR.roads(); w = N * RL; k = (R[:, 0] > x0 - 2) & (R[:, 0] < x0 + w + 2) & (R[:, 1] < y1 + 2) & (R[:, 1] > y1 - w - 2); R = R[k]
    if not len(R): return None
    s = lambda a: cv2.remap(gb(a, 4. / RL), np.float32((R[:, 0] - x0) / RL - .5).reshape(-1, 1), np.float32((y1 - R[:, 1]) / RL - .5).reshape(-1, 1), cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE).ravel(); a, b = s(A), s(B); d = R[None, :, :2] - R[:, None, :2]; c, q = np.cos(R[:, 2])[:, None], np.sin(R[:, 2])[:, None]; u = d[..., 0] * c + d[..., 1] * q; t = -d[..., 0] * q + d[..., 1] * c; e = np.abs(np.sin(R[:, 2][None] - R[:, 2][:, None])); W = np.exp(-(u / S) ** 2 / 2) * (np.abs(t) < 5) * (e < .35); W /= W.sum(1, keepdims=True); a, b = W @ a, W @ b
    m = np.full((N, N), 1, np.uint8); ix = np.clip(((R[:, 0] - x0) / RL).astype(int), 0, N - 1); iy = np.clip(((y1 - R[:, 1]) / RL).astype(int), 0, N - 1); m[iy, ix] = 0; D, lb = cv2.distanceTransformWithLabels(m, cv2.DIST_L2, 5, labelType=cv2.DIST_LABEL_PIXEL); Ta = np.zeros(lb.max() + 1, np.float32); Tb = Ta.copy(); Tw = Ta.copy(); Tw[lb[iy, ix]] = np.where(R[:, 3] > 2, R[:, 3], 5.) / 2; Ta[lb[iy, ix]] = a; Tb[lb[iy, ix]] = b; return Ta[lb], Tb[lb], D * RL - Tw[lb]

def find(p, h, mp, mh, V, ft, RL, x0, y1, dbg=None):
    """戻り値: {'pcrs': 0〜1, 'hr': 0〜1, 日付: 0〜1}（25 cm の格子。1 = その写真は、ここでは古い）"""
    N = ft.shape[0]; R = 2.5 / RL; er = lambda a: cv2.erode(a.astype(np.uint8), np.ones((3, 3), np.uint8)) > 0; Q = []; full = (slice(0, N), slice(0, N)); all_ = (slice(None), slice(None))
    for v in V:
        ok = (v['ok'].astype(np.float32) > .6) & (v['r'] < 8.5) & (v['bw'] < .3) & (v['r'] > (0 if v['X'] else 2.6)); ok &= ~v['burn'] if 'burn' in v else True
        L = v['L'].astype(np.float32); ok &= ~steps(v, L)
        Q.append((str(v['t'])[:10], band(L), er(ok) / (1 + (v['r'].astype(np.float32) / 6) ** 2), v['sg'], v['sl'], thin(L), 1.))
    vp = (p['base'] > 0) & (mp < .35) & ~ft & (p['u'] * (p['m'] > .05) < .5); vh = (h['base'] > 0) & (mh < .35) & ~ft & (h['near'] < .5) & (h['u'] * (h['m'] > .05) < .5); bh = band(h['Lc'])
    H = [(DAY['hr'], bh, er(vh) * .8, full, all_, None, .5)]; S = [('pcrs', DAY['pcrs'], band(p['Lc']), thin(p['Lc']), er(vp)), ('hr', DAY['hr'], bh, thin(h['Lc']) * .8, er(vh))]
    for d in sorted({q[0] for q in Q if q[0] < '2024'}):                                     # 2024 年からの写真は新しいので、調べずに使う
        a = np.zeros((N, N), np.float32); s = np.zeros((N, N), np.float32); w = np.zeros((N, N), np.float32); c = np.zeros((N, N), np.uint8)
        for t, f, ok, sg, sl, th, _ in Q:
            if t == d: c[sg] += (cv2.dilate(th, el(3))[sl] > .06) & (ok[sl] > .3); k = ok[sl] > w[sg]; a[sg] = np.where(k, f[sl], a[sg]); s[sg] = np.where(k, th[sl], s[sg]); w[sg] = np.where(k, ok[sl], w[sg])
        S.append((d, d, a, s * (c > 1), (w > .3) & ~ft))                                    # 2 枚以上に写っている標示だけ（カメラの真下のまるい跡や、木もれ日とまぎれないように）
    O = {}
    for nm, day, a, s, vq in S:
        L = [q for q in Q + H if q[0] > day]; m = cv2.dilate(((s > .07) & vq).astype(np.uint8), el(7)) * vq.astype(np.float32); A = np.zeros((N, N), np.float32); B = A.copy()
        if not L or m.max() == 0: continue
        for t, f, w, sg, sl, _, g in L:
            q = m[sg]
            if q.max() == 0: continue
            b, c, E = match(a[sg], q, f[sl], w[sl], R); b = b / g; E = np.where(E > 2e-5, E, 0); A[sg] += E * np.clip((.30 - b) / .12, 0, 1); B[sg] += E * np.clip((b - .25) / .15, 0, 1) * np.clip((c - .25) / .15, 0, 1)
        r = 3. / RL; A, B = gb(A, r), gb(B, r); hr = nm != 'pcrs'; e = int(16 / RL); k = (A > 1.5 * B) & (A > 6e-5) & (not hr); c, lb, st, _ = cv2.connectedComponentsWithStats(k.astype(np.uint8), connectivity=8); t = st[:, 4] * RL * RL > 40; t[0] = False; k = cv2.copyMakeBorder(t[lb].astype(np.uint8), e, e, e, e, cv2.BORDER_REPLICATE); k = cv2.morphologyEx(k, cv2.MORPH_CLOSE, el(2 * int(8 / RL) + 1))[e:-e, e:-e] > 0; z = streets(A, B, x0, y1, RL)
        if z is not None: k |= (z[0] > dict(pcrs=1.4, hr=2.5).get(nm, 4.) * z[1]) & (z[0] > dict(pcrs=2e-5, hr=6e-5).get(nm, 1.2e-4)) & (z[2] < 2.5)
        if dbg is not None: dbg[nm] = (A, B, m) + (z or (A * 0, B * 0, A * 0))
        k &= ~((gb(B, 1.5 / RL) > 2.5 * gb(A, 1.5 / RL)) & (B > 1e-4))                          # はっきり残っている所は、残す
        if k.any(): O[nm] = np.clip(gb(cv2.dilate(k.astype(np.uint8), el(2 * int(2 / RL) + 1)), 1. / RL) * 1.15, 0, 1)
    return O
