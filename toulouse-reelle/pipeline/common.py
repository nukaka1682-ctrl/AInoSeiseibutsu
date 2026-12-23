"""共通の定数と道具。
座標: Lambert-93 (EPSG:2154) を使い、ゲームの原点は E0, N0（ポン・ヌフの近く）。
x = 東 (E - E0), z = 南 (N0 - N), y = 標高 (IGN69) - H0
"""
import os, json, math, subprocess
import numpy as np
from pyproj import Transformer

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
    b = 'https://panoramax.ign.fr/api' if m.get('src', 'ign') == 'ign' else 'https://panoramax.openstreetmap.fr/api'
    return f"{b}/pictures/{m['id']}/{kind}.jpg"

def fetch(url, path, timeout=120, tries=5):
    import time
    if os.path.exists(path) and os.path.getsize(path) > 0: return True
    for i in range(tries):
        r = subprocess.run(['curl', '-sS', '-f', '-L', '-m', str(timeout), '-o', path + '.part', url], capture_output=True, text=True)
        if r.returncode == 0 and os.path.getsize(path + '.part') > 0:
            os.replace(path + '.part', path); return True
        time.sleep(1 + 2 * i)
    return False

def lidar_path(x, y):
    """点 (x, y) を含む 1 km の LiDAR HD のタイル（名前は北西の角の km）"""
    return f"{RAW}/lidar/LHD_FXX_{int(x // 1000):04d}_{int(y // 1000) + 1:04d}_PTS_LAMB93_IGN69.copc.laz"
