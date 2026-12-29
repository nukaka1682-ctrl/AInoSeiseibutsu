"""LiDAR HD のタイル（1 km 角）のうち、まだ無い物を取り寄せる。一覧（URL）は fetch_lidar_list.py が作る raw/lidar/list.json。
使い方: python3 fetch_lidar.py <中心からの半径 m> [並列]
置き場所が足りないので、2.5 km 版を作る間は、外がわのタイルを消してある（5 km 版の外がわを作る前に、これで取り直す。17 GB で 6 分ほど）"""
import sys, os, json, math
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import *
from concurrent.futures import ThreadPoolExecutor

def todo(R):
    o = []
    for rc, nw, url, *_ in json.load(open(RAW + '/lidar/list.json')):
        X, Y = [int(v) * 1000 for v in nw.split('-')]; cx, cy = 573886, 6279052
        if math.hypot(max(X - cx, 0, cx - X - 1000), max(Y - 1000 - cy, 0, cy - Y)) < R: o.append((url, f'{RAW}/lidar/{os.path.basename(url)}'))
    return o

if __name__ == '__main__':
    L = [q for q in todo(float(sys.argv[1])) if not os.path.exists(q[1])]
    with ThreadPoolExecutor(int(sys.argv[2]) if len(sys.argv) > 2 else 4) as ex: r = list(ex.map(lambda q: fetch(*q, timeout=900), L))
    print('lidar', len(L), 'ok', sum(r))
