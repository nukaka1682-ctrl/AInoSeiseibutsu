"""5 cm の航空写真（PCRS）と 20 cm の航空写真を 250 m の升目で取る。
使い方: python3 fetch_ortho.py <pcrs|hr|irc> <中心x> <中心y> <半径> [並列]"""
import sys, os, math, cv2
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import *
from concurrent.futures import ThreadPoolExecutor
OD = RAW + '/ortho'
LAY = dict(pcrs=('PCRS.LAMB93', .05, 1), hr=('HR.ORTHOIMAGERY.ORTHOPHOTOS', .20, 1), irc=('ORTHOIMAGERY.ORTHOPHOTOS.IRC', .20, 1))

def path(kind, X, Y): return f'{OD}/{kind}/{X}_{Y}.jpg'
def get(kind, X, Y, T=250):
    """[X, X+250) × [Y, Y+250)。pcrs は 5000×5000 px"""
    lay, res, _ = LAY[kind]; p = path(kind, X, Y); os.makedirs(os.path.dirname(p), exist_ok=True); n = int(T / res)
    if os.path.exists(p) and os.path.getsize(p) > 2000: return p
    u = f"https://data.geopf.fr/wms-r/wms?SERVICE=WMS&VERSION=1.3.0&REQUEST=GetMap&LAYERS={lay}&STYLES=&CRS=EPSG:2154&BBOX={X},{Y},{X + T},{Y + T}&WIDTH={n}&HEIGHT={n}&FORMAT=image/jpeg"
    ok = fetch(u, p, timeout=180, tries=6); return p if ok and os.path.getsize(p) > 2000 else None

def cells(cx, cy, R, T=250):
    L = [(X, Y) for X in range(int((cx - R) // T) * T, int(cx + R) + 1, T) for Y in range(int((cy - R) // T) * T, int(cy + R) + 1, T) if math.hypot(max(X - cx, 0, cx - X - T), max(Y - cy, 0, cy - Y - T)) < R]
    return sorted(L, key=lambda c: math.hypot(c[0] + T / 2 - cx, c[1] + T / 2 - cy))

if __name__ == '__main__':
    k, cx, cy, R = sys.argv[1], *[float(v) for v in sys.argv[2:5]]; L = cells(cx, cy, R)
    with ThreadPoolExecutor(int(sys.argv[5]) if len(sys.argv) > 5 else 3) as ex: r = list(ex.map(lambda c: get(k, *c), L))
    print(k, len(L), 'ok', sum(x is not None for x in r), 'MB', round(sum(os.path.getsize(x) for x in r if x) / 1e6))
