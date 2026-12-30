"""壁の写真を撮ったとき、その壁に日が当たっていたかを、太陽の位置と街の立体から計算する。
同じ壁でも、日なたの写真は明るく色がうすく、日かげの写真は暗く桃色がかって写る（カメラによっても違う）。
壁どうしの本当の色の差（赤いれんが・白い漆喰）を残したまま、写り方の差だけを消すのに使う（tone.even）。
結果: $OUT/lit/X_Y.json  {壁の番号: [カメラの種類, 日の当たっていた割合, 日の当たる角度の余弦]}"""
import os, json, math, datetime as dt, numpy as np, cv2
from common import *
import sun, facades as F, panolib as PL, tone as T
LD = OUT + '/' + os.environ.get('LIT', 'lit')

def when(m, kind):
    """写真の時刻 → UTC（OSM-France の写真だけは、現地時間が書いてある）"""
    return dt.datetime.fromisoformat(m['t'][:19]) - dt.timedelta(hours=2 if kind == 'osm' else 0)

def of(X, Y, B, C, R):
    f = f'{LD}/{X}_{Y}.json'; g = f'{OUT}/' + os.environ.get('FAC', 'fac') + f'/{X}_{Y}.pkl'
    if os.path.exists(f) and os.path.exists(g) and os.path.getmtime(f) > os.path.getmtime(g): return {int(k): v for k, v in json.load(open(f)).items()}
    P = F.poses(); ix = {p: i for i, p in enumerate(P['ids'])}; M = PL.panos(); sc = None; o = {}
    for k, r in R.items():
        if not r or 'b' not in r or r.get('fin') or r['q'] is None or not r.get('ids') or r['ids'][0] not in ix or not (isinstance(k, int) and k < len(C)): continue
        c = C[k]; i = ix[r['ids'][0]]; kd = str(P['kind'][i]); az, el = sun.at(when(M['M'][M['idx'][r['ids'][0]]], kd).isoformat()); fr = nl = 0.
        if el > 4:
            a, e = math.radians(az), math.radians(el); s = np.array([math.sin(a) * math.cos(e), math.cos(a) * math.cos(e), math.sin(e)]); S = np.arange(.6, c['len'] - .3, max(1.2, c['len'] / 12)); zg = float(np.median(r['zg'])); Z = np.arange(max(zg + 3.4, c['z0'] + .5), c['z1'] - .6, max(1.2, (c['z1'] - c['z0']) / 8))
            if len(S) < 2 or len(Z) < 1: S = np.array([c['len'] * .5]); Z = np.array([.5 * (c['z0'] + c['z1'])])
            u, z = np.meshgrid(S, Z); p, n = F.chart_points(c, u.ravel(), z.ravel(), .12); d = n[:, :2] @ s[:2]; sc = sc or F.Scene(B, X, Y); b = sc.blocked(p, p + s * 220.) | (d < .03); fr = float(1 - b.mean()); nl = float(np.median(d))
        o[k] = [kd, round(fr, 2), round(nl, 2)]
    os.makedirs(LD, exist_ok=True); json.dump(o, open(f, 'w')); return o

def dark(B, C, R, lt):
    """黒い塀・門・シャッターを灰色にしないための値。lt（of の結果）→ {番号: (暗さの下限, まわりの建物の壁の暗さ)}。
    下限: 塀と小さい壁は -1.4 まで黒いままにし、建物の大きな面（30 m² 以上）は、写真が暗いだけのことが多いので -.55 で止める。
    まわり: 同じころ（25 秒・18 m 以内）に同じ種類のカメラで撮った建物の壁の、基準との差の中央値。0 より小さければ、写真全体が暗い"""
    P = F.poses(); ix = {p: i for i, p in enumerate(P['ids'])}; M = PL.panos(); K = []; Q = []
    for i, v in lt.items():
        r = R[i]; L = []
        if r['miss'] > .55 or r['q'] < .12: continue
        for b in r['b']:
            a = T.small(b['im'], 8).astype(np.float32); c = cv2.resize(cv2.imdecode(np.frombuffer(b['cov'], np.uint8), 0), (a.shape[1], a.shape[0]), interpolation=cv2.INTER_AREA) > 128; L.append((np.log(a + 6).mean(-1)[c], b['zb']))
        x = np.concatenate([q for q, z in L if z > r['b'][-1]['zb'] + .1] or [q for q, _ in L])
        if len(x) < 12: continue
        r0, s, _, _ = T.even(v); j = ix[r['ids'][0]]; f = B[C[i]['b']]['rec']['key'][2] in ('f', 'c'); h = sum(b['zt'] - b['zb'] for b in r['b']); K.append((i, v[0])); Q.append((s * (float(np.median(x)) - r0), r['len'] * h, *P['C'][j][:2], when(M['M'][M['idx'][r['ids'][0]]], v[0]).timestamp(), v[1], f, not f and r['len'] > 4 and h > 3.5))
    A = np.array(Q, float).reshape(-1, 8); o = {}
    for a, (i, kd) in enumerate(K):
        if A[a, 0] > -.5: continue
        g = (A[:, 7] > 0) & (np.hypot(A[:, 2] - A[a, 2], A[:, 3] - A[a, 3]) < 18) & (np.abs(A[:, 4] - A[a, 4]) < 25) & (np.abs(A[:, 5] - A[a, 5]) < .5) & np.array([k == kd for _, k in K]); g[a] = False; e = 0.
        if g.any(): w = np.minimum(A[g, 1], 60); q = np.argsort(A[g, 0]); c = np.cumsum(w[q]); e = min(0., A[g, 0][q][np.searchsorted(c, c[-1] / 2)] * w.sum() / (w.sum() + 40))
        o[i] = (-1.4 if A[a, 6] else -1.4 + .85 * float(np.clip((A[a, 1] - 10) / 20, 0, 1)), float(e))
    return o

def gain(c, r, sc, zs):
    """壁の写真に焼きついた、建物の影の境目を消す補正量（対数 BGR、8 px/m、master() と同じ大きさ）。日なたと日かげの中間の明るさにそろえる。境目がはっきりしなければ None。
    c: チャート、r: 写真の記録、sc: Scene、zs: 絵の各行の高さ"""
    import cv2, pack as PK, tone as T
    P = F.poses(); ix = {p: i for i, p in enumerate(P['ids'])}; M = PL.panos(); q = [ix[i] for i in r['ids'][:3] if i in ix]
    if not q: return None
    t = [when(M['M'][M['idx'][P['ids'][i]]], str(P['kind'][i])) for i in q]
    if len({str(P['kind'][i]) for i in q}) > 1 or (max(t) - min(t)).total_seconds() > 900: return None                          # 別の時刻の写真が混ざっている
    az, el = sun.at(t[0].isoformat())
    if el < 5: return None
    a, ok, _ = PK.master({**r, 'b': [dict(b) for b in r['b']]}); h, w = a.shape[:2]; a_, e_ = math.radians(az), math.radians(el); s = np.array([math.sin(a_) * math.cos(e_), math.cos(a_) * math.cos(e_), math.sin(e_)])
    k = 2; S = np.clip((np.arange(0, w, k) + k / 2) / T.DT, .02, c['len'] - .02); Z = zs[::k]; u, z = np.meshgrid(S, Z); p, n = F.chart_points(c, u.ravel(), z.ravel(), .10); l = ~(sc.blocked(p, p + s * 220.) | (n[:, :2] @ s[:2] < .03)); m0 = cv2.resize(l.reshape(u.shape).astype(np.uint8), (w, h), interpolation=cv2.INTER_NEAREST); m0 = cv2.medianBlur(m0, 5) if min(h, w) > 5 else m0
    ds = cv2.distanceTransform(m0, cv2.DIST_L2, 5) - cv2.distanceTransform(1 - m0, cv2.DIST_L2, 5) if 0 < m0.mean() < 1 else None
    if ds is None: return None
    L = np.log(a.astype(np.float32) + 6); Y = L.mean(-1); o = (ok > 127).astype(np.float32) if ok.max() > 1.5 else (ok > .5).astype(np.float32); B = 1.1 * T.DT; md = cv2.GaussianBlur(Y, (0, 0), 1.2 * T.DT); wl = 1 / (1 + (np.maximum(md - Y, 0) / .12) ** 4)      # wl: 窓・戸口（まわりより暗い所）を外す
    A_, S_ = o * wl * (ds > B * .7), o * wl * (ds < -B * .7)
    if A_.sum() < 40 or S_.sum() < 40: return None
    nb = lambda I, W, g: (lambda d: (cv2.GaussianBlur(I * (W[..., None] if I.ndim == 3 else W), (0, 0), g) / (np.maximum(d, 1e-6)[..., None] if I.ndim == 3 else np.maximum(d, 1e-6)), d))(cv2.GaussianBlur(W, (0, 0), g)); g_ = 2.2 * T.DT
    La, wa = nb(L, A_ + 1e-5, g_); Ls, ws = nb(L, S_ + 1e-5, g_); wt = np.minimum(wa, ws); med = np.array([np.median(L[A_ > .5][:, j]) - np.median(L[S_ > .5][:, j]) for j in range(3)]) if (A_ > .5).sum() > 20 and (S_ > .5).sum() > 20 else None
    if med is None: return None
    rho = (La - Ls) * wt[..., None]; f = cv2.GaussianBlur(wt, (0, 0), g_) + .01; rho = (cv2.GaussianBlur(rho, (0, 0), g_) + .01 * np.float32(med)) / f[..., None]; gap = rho.mean(-1)
    if np.median(gap[np.abs(ds) < B * 2]) < .16: return None                                    # 影の境目が見えていない（くもり・計算ちがい）
    Sm = np.where(ws > .02, Ls.mean(-1), La.mean(-1) - gap); x = np.clip((cv2.GaussianBlur(Y, (0, 0), .8) - Sm) / np.maximum(gap, .15), 0, 1); x = np.clip((x - .3) / .4, 0, 1); x = x * x * (3 - 2 * x); b = np.clip(1.5 - np.abs(ds) / B, 0, 1); m = x * b + (ds > 0) * (1 - b); rho = rho * np.minimum(1, .72 / np.maximum(gap, .05))[..., None]; rho = np.clip(rho, .03, 1.1)
    return ((.5 - m)[..., None] * rho).astype(np.float32)
