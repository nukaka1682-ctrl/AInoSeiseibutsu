"""街のデータの書式。
升目（250 m）ごと:  c{I}_{J}.json  4 タイル分の形   {"v":2,"t":{"i_j":{…, "A": まわりの表（PNG を base64）, "l":[大きさ,[x,y]…], "f":[[ファイル,[[番号,大きさ,x,y]…]]…]}}}
                    c{I}_{J}.webp  4 タイル分の小さい絵
タイル（125 m）ごと: t{i}_{j}.webp  細かい絵（壁の紙を縦に並べ、最後が地面と屋根）
整数の列は、差分にしたうえで 5 bit ずつの文字（VLQ）にして短くする。
使い方: python3 fmt.py index <フォルダ> <半径>      目次 index.json を作る"""
import sys, os, re, json, glob, math, functools, numpy as np, cv2
AL = np.frombuffer(b'ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_', np.uint8); IV = np.zeros(128, np.int64); IV[AL] = np.arange(64)

def enc(a):
    x = np.asarray(a, np.int64).ravel()
    if not len(x): return ''
    if np.abs(x).max() >> 40 or x.min() < -1 << 40: raise ValueError('大きすぎる数（nan?）')      # 終わらなくなるのを防ぐ
    z = np.where(x < 0, (-x << 1) | 1, x << 1); n = np.ones(len(z), np.int64); t = z >> 5
    while t.any(): n += t > 0; t >>= 5
    p = np.r_[0, np.cumsum(n)]; o = np.empty(p[-1], np.uint8)
    for d in range(int(n.max())): m = n > d; o[p[:-1][m] + d] = AL[((z[m] >> 5 * d) & 31) | np.where(n[m] - 1 > d, 32, 0)]
    return o.tobytes().decode()

def dec(s):
    if not isinstance(s, str): return np.asarray(s, np.int64)
    if not s: return np.zeros(0, np.int64)
    v = IV[np.frombuffer(s.encode(), np.uint8)]; e = np.nonzero(v < 32)[0]; st = np.r_[0, e[:-1] + 1]; k = np.arange(len(v)) - np.repeat(st, e - st + 1); z = np.add.reduceat((v & 31) << 5 * k, st); return np.where(z & 1, -(z >> 1), z >> 1)

def undelta(a, k): return np.cumsum(dec(a).reshape(-1, k), 0)

def unhwm(a):
    a = dec(a); h = 0; o = np.empty(len(a), np.int64)
    for i, v in enumerate(a.tolist()):
        o[i] = h - v
        if v <= 0: h = o[i] + 1
    return o.reshape(-1, 3)

def walk(I):
    """三角形を、となりへとなりへと進む順に並べかえ、前と共有する辺から書き始める（地面の番号の列が半分より小さくなる。形は変わらない）"""
    I = np.asarray(I).tolist(); E = {}; done = bytearray(len(I)); o = []
    for t, (a, b, c) in enumerate(I): E[(a, b)] = E[(b, c)] = E[(c, a)] = t
    for s, (a, b, c) in enumerate(I):
        if done[s]: continue
        done[s] = 1; o.append((a, b, c)); st = [(a, b), (c, a), (b, c)]
        while st:
            u, w = st.pop(); t = E.get((w, u))
            if t is None or done[t]: continue
            q = I[t]; x = next(q[(i + 2) % 3] for i in range(3) if q[i] == w and q[(i + 1) % 3] == u); done[t] = 1; o.append((w, u, x)); st += [(x, w), (u, x)]
    return np.array(o).reshape(-1, 3)

GEO = {'p', 'u', 'k', 'i', 'd'}
def shorten(o):
    """形の辞書の中の整数の列を文字列にする"""
    if isinstance(o, dict): return {k: enc(v) if k in GEO and isinstance(v, list) and (not v or isinstance(v[0], int)) else shorten(v) for k, v in o.items()}
    if isinstance(o, list): return [shorten(v) if isinstance(v, (dict, list)) else v for v in o]
    return o

cid = lambda i, j: f'c{i >> 1}_{j >> 1}'
@functools.lru_cache(6)
def _cell(p, mt): return json.load(open(p))['t']
def tile(d, i, j):
    p = f'{d}/{cid(i, j)}.json'; return _cell(p, os.path.getmtime(p)).get(f'{i}_{j}') if os.path.exists(p) else None
def sheet(d, T, k):
    """k 番目の紙（T['sh'] = 地面と屋根）"""
    for f, L in T['f']:
        for n, s, x, y in L:
            if n == k: return cv2.imread(f'{d}/{f}.webp')[y:y + s, x:x + s]

def index(d, R):
    from common import PONT_NEUF, E0, N0; T = {}; F = {}; px, py = PONT_NEUF[0] - E0, PONT_NEUF[1] - N0
    L = lambda c: [p for p in glob.glob(f'{d}/{c}*.json') if re.fullmatch(c + r'-?\d+_-?\d+\.json', os.path.basename(p))]
    for p in L('c'):
        for k, t in json.load(open(p))['t'].items():
            i, j = map(int, k.split('_'))
            if math.hypot(max(i * 125 - px, 0, px - i * 125 - 125), max(j * 125 - py, 0, py - j * 125 - 125)) < R: T[k] = t['sh']
    for p in L('f'): F[os.path.basename(p)[1:-5]] = 1
    o = dict(tiles=T, far=F); o.update(hz=dict(f='hz', r=R)) if os.path.exists(d + '/hz.json') else None; json.dump(o, open(d + '/index.json', 'w'), separators=(',', ':')); print('tiles', len(T), 'far', len(F))

if __name__ == '__main__':
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    if sys.argv[1] == 'index': index(sys.argv[2], float(sys.argv[3]))
