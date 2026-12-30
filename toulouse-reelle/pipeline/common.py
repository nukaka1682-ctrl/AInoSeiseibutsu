"""共通の定数と道具。
座標: Lambert-93 (EPSG:2154) を使い、ゲームの原点は E0, N0（ポン・ヌフの近く）。
x = 東 (E - E0), z = 南 (N0 - N), y = 標高 (IGN69) - H0
"""
import os, json, math, subprocess
import numpy as np
from pyproj import Transformer
try:                                                          # 大きな JSON を速く読む（あれば）
    import orjson
    _jl = json.load
    def _fast(f, **k):
        s = f.read()
        try: return orjson.loads(s) if not k else json.loads(s, **k)
        except orjson.JSONDecodeError: return json.loads(s, **k)
    json.load = _fast
except ImportError: pass

def _pool_guard():
    """並列処理の働き手が、メモリ不足で外から止められたとき、残りも親もすぐ止める（ふつうの Pool は、消えた仕事を待ち続ける）。
    親が -9 で終わるので、run_cells.py が、メモリが空いてからやり直す"""
    import multiprocessing.pool as MP, signal, sys
    old = MP.Pool._join_exited_workers
    def join(pool):
        dead = [w for w in pool if w.exitcode is not None and w.exitcode < 0]
        if dead:
            print('働き手が止められた', [w.exitcode for w in dead], flush=True); sys.stdout.flush()
            for w in pool:
                if w.exitcode is None: w.kill()
            os.kill(os.getpid(), signal.SIGKILL)
        return old(pool)
    MP.Pool._join_exited_workers = staticmethod(join)
_pool_guard()

def kept(name, fn):
    """作るのに時間のかかる表を $OUT/<name> に取っておく（.npy か .pkl）"""
    import pickle; f = f'{OUT}/{name}'; np_ = f.endswith('.npy')
    if os.path.exists(f): return np.load(f) if np_ else pickle.load(open(f, 'rb'))
    v = fn(); t = f'{f}.{os.getpid()}~'
    with open(t, 'wb') as o: np.save(o, v) if np_ else pickle.dump(v, o)
    os.replace(t, f); return v

WORK = os.environ.get('TLS_WORK', '/tmp/claude-0/s/116566822573/scratchpad')
RAW = WORK + '/raw'
OUT = WORK + '/out'
os.makedirs(OUT, exist_ok=True)

E0, N0, H0 = 574000.0, 6279000.0, 130.0        # 原点
PONT_NEUF = (573886.0, 6279052.0)              # 2 つの版の中心
CAPITOLE = (574338.7, 6279613.3)               # リポジトリに入れる写真の範囲（半径 3 km）の中心

_t = Transformer.from_crs(4326, 2154, always_xy=True)
_ti = Transformer.from_crs(2154, 4326, always_xy=True)

def to_l93(lon, lat):
    return _t.transform(lon, lat)

def to_lonlat(x, y):
    return _ti.transform(x, y)

def grid_north_offset(lon, lat):
    """真北が Lambert-93 の格子でどちらを向くか（度、時計回り）。真方位 + これ = 格子の方位"""
    x, y = _t.transform(lon, lat); x2, y2 = _t.transform(lon, lat + 1e-3)
    return math.degrees(math.atan2(x2 - x, y2 - y))

def rot_pano(heading, pitch, roll):
    """全方位写真のカメラ座標（右, 前, 上）→ 世界（東, 北, 上）の回転行列。
    heading: 画像の中心の方位（格子、度、時計回り）, pitch: 前が上がると +, roll: 右が下がると +"""
    h, p, r = [math.radians(a) for a in (heading, pitch, roll)]
    ch, sh, cp, sp, cr, sr = math.cos(h), math.sin(h), math.cos(p), math.sin(p), math.cos(r), math.sin(r)
    # roll: 前の軸まわり（右が下がる）
    Rr = np.array([[cr, 0, sr], [0, 1, 0], [-sr, 0, cr]])
    # pitch: 右の軸まわり（前が上がる）
    Rp = np.array([[1, 0, 0], [0, cp, -sp], [0, sp, cp]])
    # heading: 上の軸まわり（時計回り）
    Rh = np.array([[ch, sh, 0], [-sh, ch, 0], [0, 0, 1]])
    return Rh @ Rp @ Rr

def project_equirect(P, C, R, W, H):
    """世界の点 P (n,3) を全方位写真の画素へ。戻り値 u, v, 距離"""
    d = (P - C) @ R            # 世界 → カメラ（R の転置を掛けるのと同じ）
    dist = np.linalg.norm(d, axis=1)
    lon = np.arctan2(d[:, 0], d[:, 1]); lat = np.arcsin(np.clip(d[:, 2] / np.maximum(dist, 1e-6), -1, 1))
    return (lon / (2 * np.pi) + 0.5) * W, (0.5 - lat / np.pi) * H, dist

_meta = None
def pano_meta():
    global _meta
    if _meta is None:
        _meta = {}
        for f, src in (('meta.json', 'ign'), ('meta_osm.json', 'osm')):
            p = f'{RAW}/pano/{f}'
            if os.path.exists(p):
                for m in json.load(open(p)):
                    m['src'] = src; _meta[m['id']] = m
    return _meta

def pano_url(m, kind='hd'):
    """写真の実体の URL（転送を 1 回省くため、保存場所の規則から直接作る）"""
    i = m['id']; d = f'{i[0:2]}/{i[2:4]}/{i[4:6]}/{i[6:8]}/{i[9:]}'
    if m.get('src', 'ign') == 'ign':
        b = 'https://panoramax-storage-public-fast.s3.gra.perf.cloud.ovh.net'
        return f'{b}/main-pictures/{d}.jpg' if kind == 'hd' else f'{b}/derivates/{d}/{kind}.jpg'
    b = 'https://panoramax.openstreetmap.fr'
    return f'{b}/images/{d}.jpg' if kind == 'hd' else f'{b}/api/pictures/{i}/{kind}.jpg'

def fetch(url, path, timeout=120, tries=5):
    import time, threading
    if os.path.exists(path) and os.path.getsize(path) > 0: return True
    pt = f'{path}.{os.getpid()}_{threading.get_ident()}.part'                # 同じファイルを同時に取りに行っても壊れないように
    for i in range(tries):
        r = subprocess.run(['curl', '-sS', '-f', '-L', '-m', str(timeout), '-o', pt, url], capture_output=True, text=True)
        if r.returncode == 0 and os.path.exists(pt) and os.path.getsize(pt) > 0:
            os.replace(pt, path); return True
        if os.path.exists(pt): os.remove(pt)
        time.sleep(1 + 2 * i)
    return False

def lidar_path(x, y):
    """点 (x, y) を含む 1 km の LiDAR HD のタイル（名前は北西の角の km）"""
    return f"{RAW}/lidar/LHD_FXX_{int(x // 1000):04d}_{int(y // 1000) + 1:04d}_PTS_LAMB93_IGN69.copc.laz"

# ---- LiDAR から作った格子（lidar_raster.py の出力）を窓で読む ----
RAS = OUT + '/ras'; ZB = 90.0
_RES = dict(bld=.25, brg=.25, veg=.25, oth=.25, vlo=.5, gnd=.5, wat=1.0)
from functools import lru_cache
@lru_cache(maxsize=24)
def _ras_tile(X, Y, k):
    import cv2
    p = f'{RAS}/{X}_{Y}_{k}.png'
    return cv2.imread(p, cv2.IMREAD_UNCHANGED) if os.path.exists(p) else None

def slim():
    """使い終わったメモリを返す（LiDAR の格子の控えも捨てる。また要る時は読み直す）"""
    import gc, ctypes
    _ras_tile.cache_clear(); gc.collect()
    try: ctypes.CDLL('libc.so.6').malloc_trim(0)
    except OSError: pass

def ras_window(k, x0, y0, x1, y1):
    """格子の層 k の窓 [x0,x1)×[y0,y1) を標高 (m, float32, データなし = nan) で返す。行 0 = 北端。端は格子に揃っていること"""
    if k == 'top': import civil; return civil.top(x0, y0, x1, y1)                             # 道の面（橋の床をふくむ地面）
    r = _RES[k]; n = int(round(1000 / r))
    W = int(round((x1 - x0) / r)); H = int(round((y1 - y0) / r))
    A = np.zeros((H, W), np.uint16)
    for X in range(int(x0 // 1000), int((x1 - 1e-6) // 1000) + 1):
        for Y in range(int(y0 // 1000), int((y1 - 1e-6) // 1000) + 1):
            T = _ras_tile(X, Y + 1, k)
            if T is None: continue
            # タイルの中の画素 → 窓の画素
            ax = int(round((X * 1000 - x0) / r)); ay = int(round((y1 - (Y + 1) * 1000) / r))
            sx0, sx1 = max(0, -ax), min(n, W - ax); sy0, sy1 = max(0, -ay), min(n, H - ay)
            if sx0 < sx1 and sy0 < sy1: A[sy0 + ay:sy1 + ay, sx0 + ax:sx1 + ax] = T[sy0:sy1, sx0:sx1]
    F = A.astype(np.float32) / 100 + ZB; F[A == 0] = np.nan
    return F

def ground_at(E, N, r=1.5):
    """点ごとの地面の高さ (m, NGF)。まわり r m の中央の値。測れていない所は NaN"""
    E, N = np.atleast_1d(np.asarray(E, float)), np.atleast_1d(np.asarray(N, float)); q = np.floor(E / 1000) * 1e5 + np.floor(N / 1000); u = np.unique(q)
    if len(u) > 9:                                                                             # 広い範囲の点は、1 km の升ごとに分ける（格子を何度も読み直さないため）
        R = np.empty(len(E))
        for c in u: m = q == c; R[m] = ground_at(E[m], N[m], r)
        return R
    o = np.arange(-r, r + .01, .5); V = np.full((len(E), len(o) ** 2), np.nan); k = 0
    for dx in o:
        for dy in o:
            x, y = E + dx, N + dy; X, Y = (x // 1000).astype(int), (y // 1000).astype(int)
            for c in set(zip(X.tolist(), Y.tolist())):
                m = (X == c[0]) & (Y == c[1]); a = _ras_tile(c[0], c[1] + 1, 'gnd')
                if a is not None: s = a.shape[0] / 1000; v = a[np.clip((((c[1] + 1) * 1000 - y[m]) * s).astype(int), 0, a.shape[0] - 1), np.clip(((x[m] - c[0] * 1000) * s).astype(int), 0, a.shape[1] - 1)].astype(float); V[m, k] = np.where(v > 0, v / 100 + ZB, np.nan)
            k += 1
    import warnings
    with warnings.catch_warnings(): warnings.simplefilter('ignore'); return np.nanmedian(V, 1)
