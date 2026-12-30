"""航空写真の影から、撮影したときの太陽の向きを逆算し、影の範囲を求める。
使い方: python3 sun.py <pcrs|hr> <並列> <X,Y> [X,Y ...]   → $OUT/sun/<kind>.json"""
import sys, os
for k in ('OMP_NUM_THREADS', 'OPENBLAS_NUM_THREADS', 'NUMBA_NUM_THREADS'): os.environ.setdefault(k, '1')
import json, math, numpy as np, cv2
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import *
import facades as F, fetch_ortho as FO
from numba import njit
cv2.setNumThreads(1)
SD = OUT + '/sun'

def surfaces(X, Y, m, T=250):
    """0.5 m の格子: 地面、屋根、木（どれも標高。行 0 = 北）。範囲は升目 + まわり m"""
    a = (X - m, Y - m, X + T + m, Y + T + m); g = F.fill_nan(ras_window('gnd', *a)).astype(np.float32); f = lambda k: np.nan_to_num(cv2.resize(ras_window(k, *a), (g.shape[1], g.shape[0]), interpolation=cv2.INTER_NEAREST).astype(np.float32), nan=-1e3); return g, f('bld'), f('veg'), f('brg')

def shadow(top, z, az, el, res, hmax=45.):
    """太陽 (az, el 度) のとき、面 z が top に隠されて影になる深さ（m、正なら影）"""
    dx, dy = math.sin(math.radians(az)), -math.cos(math.radians(az)); te = math.tan(math.radians(el)); n = int(min(hmax / te, 140) / res); o = np.full(z.shape, -99., np.float32); _shadow(np.ascontiguousarray(top, np.float32), o, np.int64([round(dy * k) for k in range(1, n + 1)]), np.int64([round(dx * k) for k in range(1, n + 1)]), res * te); return o - z

@njit(cache=True)
def _shadow(top, o, I, J, dz):
    H, W = o.shape
    for k in range(len(I)):
        i, j = I[k], J[k]; q = np.float32((k + 1) * dz)
        for y in range(max(0, -i), min(H, H - i)):
            a = o[y]; b = top[y + i]
            for x in range(max(0, -j), min(W, W - j)): a[x] = max(a[x], b[x + j] - q)

def at(t, lat=43.6, lon=1.44):
    """時刻（UTC の文字列）→ 太陽の方位（地図の北から時計回り、度）と高さ（度）"""
    import datetime as D
    d = D.datetime.fromisoformat(str(t).replace('Z', '+00:00')); d = d if d.tzinfo else d.replace(tzinfo=D.timezone.utc); n = (d - D.datetime(2000, 1, 1, 12, tzinfo=D.timezone.utc)).total_seconds() / 86400; r = math.radians
    g = r(357.528 + .9856003 * n); lam = r(280.460 + .9856474 * n + 1.915 * math.sin(g) + .020 * math.sin(2 * g)); e = r(23.439 - 4e-7 * n); ra = math.atan2(math.cos(e) * math.sin(lam), math.cos(lam)); de = math.asin(math.sin(e) * math.sin(lam)); ha = r((18.697374558 + 24.06570982441908 * n) % 24 * 15 + lon) - ra; la = r(lat)
    el = math.asin(math.sin(la) * math.sin(de) + math.cos(la) * math.cos(de) * math.cos(ha)); az = math.atan2(-math.sin(ha), math.tan(de) * math.cos(la) - math.sin(la) * math.cos(ha)); return (math.degrees(az) + 1.13) % 360, math.degrees(el)

def ortho_lum(kind, X, Y, res):
    f = FO.path(kind, X, Y); a = cv2.imread(f); n = int(250 / res); a = cv2.resize(a, (n, n), interpolation=cv2.INTER_AREA); return np.log(a.astype(np.float32) + 6)

def fit(a):
    kind, X, Y = a
    if not os.path.exists(FO.path(kind, X, Y)): return None
    m = 60; g, b, v, br = surfaces(X, Y, m); r = 1.0; hf = lambda x, f=np.maximum: f(f(x[::2, ::2], x[1::2, ::2]), f(x[::2, 1::2], x[1::2, 1::2])); g1 = g[::2, ::2]; bv = np.maximum(b, v); t1 = np.maximum(hf(bv), g1); L = ortho_lum(kind, X, Y, r); Y1 = L.mean(-1); mm = int(m / r); c = np.s_[mm:-mm, mm:-mm]
    fr = (cv2.dilate(((hf(b) - g1 > 1.) | (hf(v) - g1 > 1.)).astype(np.uint8), np.ones((3, 3), np.uint8)) == 0)[c]
    if fr.sum() < 1500: return dict(kind=kind, X=X, Y=Y, s=0, n=int(fr.sum()))
    q = Y1 - cv2.GaussianBlur(np.where(fr, Y1, Y1[fr].mean()), (0, 0), 40); q = np.clip(q, *np.percentile(q[fr], [2, 98]))
    def sc(az, el):
        if not 12 <= el <= 71: return -1.
        s = (shadow(t1, g1, az, el, r)[c] > .5)[fr]; p = s.mean()
        if p < .04 or p > .96: return -1.
        x = q[fr]; return float((x[~s].mean() - x[s].mean()) * math.sqrt(p * (1 - p)) / x.std())
    B = max((sc(a, e), a, e) for a in range(70, 300, 12) for e in range(20, 71, 7)); st = (6, 4)
    for st in ((6, 4), (3, 2), (1.5, 1)):
        for _ in range(3):
            N = max((sc(B[1] + i * st[0], B[2] + j * st[1]), B[1] + i * st[0], B[2] + j * st[1]) for i in (-1, 0, 1) for j in (-1, 0, 1))
            if N[0] <= B[0]: break
            B = N
    s = shadow(t1, g1, B[1], B[2], r)[c]; s1, s0 = (s > 1) & fr, (s < -1) & fr; rt = [float(np.median(L[..., j][s0]) - np.median(L[..., j][s1])) for j in range(3)] if s1.sum() > 50 and s0.sum() > 50 else None
    return dict(kind=kind, X=X, Y=Y, s=round(B[0], 3), az=B[1], el=B[2], n=int(fr.sum()), ratio=rt)

def load(kind):
    p = f'{SD}/{kind}.json'; return {(d['X'], d['Y']): d for d in json.load(open(p))} if os.path.exists(p) else {}

def best(kind, X, Y):
    """まわりの升目も含めた、信頼できる太陽の向き"""
    D = load(kind); c = sorted((math.hypot(k[0] - X, k[1] - Y) + (0 if d['s'] > .45 else 4000 * (.5 - d['s'])), k) for k, d in D.items() if d.get('az')); d = D[c[0][1]]; return d['az'], d['el'], d

if __name__ == '__main__':
    from multiprocessing import Pool
    kind = sys.argv[1]; L = [(kind, *map(int, a.split(','))) for a in sys.argv[3:]]; os.makedirs(SD, exist_ok=True); D = load(kind)
    with Pool(int(sys.argv[2])) as p:
        for d in p.imap_unordered(fit, L):
            if d: D[(d['X'], d['Y'])] = d; print(d['X'], d['Y'], d['s'], d.get('az'), d.get('el'), d['n'], [round(math.exp(v), 2) for v in d['ratio']] if d.get('ratio') else '', flush=True)
    json.dump(list(D.values()), open(f'{SD}/{kind}.json', 'w'))
