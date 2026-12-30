"""遠くの丘（hz.json。125 m 間隔の粗い地形）を、街の地面より必ず下にする。急な坂では、粗い地形が本当の地面の上に出てしまうため。
どの頂点も、まわり 4 つの升にある街の地面・水面のいちばん低い所まで下げる（ゲームの中では、さらに 6 m 下げて描く）
使い方: python3 horizon_fit.py <街のフォルダ> [もとの hz.json]   → <街のフォルダ>/hz.json"""
import sys, os, re, json, numpy as np
from multiprocessing import Pool
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from far import undelta

def low(a):
    d, f, x0, y0, s, n = a; J = json.load(open(f'{d}/{f}')); o = np.full((n - 1, n - 1), 1e9)
    for t in J['t'].values():
        for k in ('g', 'wa'):
            if not t.get(k): continue
            V = undelta(t[k]['p'], 3) / 100.; V[:, :2] += t['o']; i, j = ((V[:, c] - q) / s for c, q in ((0, x0), (1, y0)))
            for e in (-.02, .02): np.minimum.at(o, (np.clip(np.floor(j + e).astype(int), 0, n - 2), np.clip(np.floor(i + e).astype(int), 0, n - 2)), V[:, 2])
    q = np.argwhere(o < 1e8); return q, o[q[:, 0], q[:, 1]]

if __name__ == '__main__':
    d = sys.argv[1].rstrip('/'); src = sys.argv[2] if len(sys.argv) > 2 else d + '/hz.json'; h = json.load(open(src)); n = h['n']; Z = np.float64(h['z']).reshape(n, n); C = np.full((n - 1, n - 1), 1e9)
    with Pool(4) as p:
        for q, v in p.imap_unordered(low, [(d, f, h['x0'], h['y0'], h['s'], n) for f in os.listdir(d) if re.fullmatch(r'c-?\d+_-?\d+\.json', f)], 8): np.minimum.at(C, (q[:, 0], q[:, 1]), v)
    P = np.pad(C, 1, constant_values=1e9); M = np.min([P[a:n + a, b:n + b] for a in (0, 1) for b in (0, 1)], 0); N = np.minimum(Z, M); h['z'] = [round(float(v), 1) for v in N.ravel()]
    if os.path.lexists(d + '/hz.json'): os.remove(d + '/hz.json')
    json.dump(h, open(d + '/hz.json', 'w'), separators=(',', ':')); print('下げた頂点', int((N < Z - .05).sum()), '最大', round(float((Z - N).max()), 1), 'm')
