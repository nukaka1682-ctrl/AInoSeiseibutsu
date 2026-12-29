"""市の公式の「バイク置き場」（128 か所）に、写真から 1 台も置けなかった時、縁石ぞいに並べて置く。pack.py が小物を書き出す時に呼ぶ。
使い方: motos.py X,Y …   升ごとに、公式の置き場と、置いた数を表示する"""
import sys, os, json, math, numpy as np
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import *
KD = ('scoot0', 'scoot1', 'moto0')

def apply(X, Y, J, say=None):
    import bikes as BK
    O = BK.official(); S = O[(O[:, 3] == 2) & (O[:, 0] >= X) & (O[:, 0] < X + 250) & (O[:, 1] >= Y) & (O[:, 1] < Y + 250)]
    if not len(S): return J
    I = J.get('item', []); M = np.float64([q[1:3] for q in I if q[0] in KD]).reshape(-1, 2); add = []
    from scipy.spatial import cKDTree
    from scipy.ndimage import map_coordinates
    import kerbs as KB, facades as F
    g = None; kt = None; hs = lambda *a: abs(math.sin(a[0] * 12.9898 + a[1] * 78.233 + a[2] * 37.719) * 43758.5453) % 1
    B = [(q[1], q[2], .75) for q in I if q[0] not in ('dome', 'dome1')] + [(q[0], q[1], .30) for q in J.get('post', [])] + [(q[0], q[1], .55) for q in J.get('lamp', []) + J.get('mast', [])] + [(q[0], q[1], .7) for q in J.get('barr', [])]; B = np.float64(B).reshape(-1, 3)
    def car(p):
        for q in J.get('car', []):
            a = math.radians(q[3]); d = p - np.float64(q[:2]); u, v = d @ (math.cos(a), math.sin(a)), d @ (-math.sin(a), math.cos(a))
            if abs(u) < q[4] / 2 + .9 and abs(v) < 1.75: return True
        return False
    for x, y, n, _ in S:
        if len(M) and (np.hypot(*(M - (x, y)).T) < 9).sum() >= 2: say and say((x, y, n, 'もうある')); continue
        if kt is None:
            kp, kd = [], []
            for q in KB.lines(X, Y):
                d = np.r_[0, np.cumsum(np.hypot(*np.diff(q[:, :2], axis=0).T))]; s = np.arange(0, d[-1], .25)
                if len(s) > 4: p = np.c_[np.interp(s, d, q[:, 0]), np.interp(s, d, q[:, 1])] + (E0, N0); e = np.gradient(p, axis=0); kp.append(p); kd.append(e / np.maximum(np.hypot(*e.T), 1e-9)[:, None])
            if not kp: break
            kp, kd = np.concatenate(kp), np.concatenate(kd); kt = cKDTree(kp); C = KB.classes(X, Y); r_ = 250 / C.shape[0]; g = F.fill_nan(ras_window('gnd', X - 10, Y - 10, X + 260, Y + 260)).astype(np.float32); road = lambda p: C[int(np.clip((Y + 250 - p[1]) / r_, 0, C.shape[0] - 1)), int(np.clip((p[0] - X) / r_, 0, C.shape[1] - 1))] == 1; gz = lambda p: float(map_coordinates(g, [[(Y + 260 - p[1]) / .5 - .5], [(p[0] - X + 10) / .5 - .5]], order=1, mode='nearest')[0])
        d, i = kt.query((x, y))
        if d > 7: say and say((x, y, n, '縁石が遠い', round(d, 1))); continue
        K0, e = kp[i], kd[i]; v = np.array([-e[1], e[0]]); f = [np.mean([road(K0 + s * v * w) for w in (.8, 1.3, 1.8)]) for s in (1, -1)]; v = v if f[0] >= f[1] else -v; L = max(2, min(int(n * .75 + .5), 9)); c = 0
        for k in sorted(range(-L, L + 1), key=abs):                                             # 縁石にそって、公式の点から両がわへ、L 台まで
            if c >= L: break
            s = k * .98; j = kt.query(K0 + e * s)[1]; p, t = kp[j], kd[j]; t = t if t @ e > 0 else -t; w = np.array([-t[1], t[0]]); w = w if w @ v > 0 else -w; m = p + w * 1.02
            if not (X <= m[0] < X + 250 and Y <= m[1] < Y + 250) or hs(m[0], m[1], 1) < .12: continue
            if len(B) and any((np.hypot(*(B[:, :2] - m - w * o).T) < B[:, 2] + .25).any() for o in (-.7, 0, .7)) or car(m) or any(math.hypot(m[0] - a[1], m[1] - a[2]) < .80 for a in add): continue
            a = w if hs(m[0], m[1], 2) < .4 else -w; a = a + t * (hs(m[0], m[1], 3) - .5) * .3; k_ = 'moto0' if hs(m[0], m[1], 4) < .42 else 'scoot%d' % (hs(m[0], m[1], 5) < .6); add.append([k_, round(float(m[0]), 2), round(float(m[1]), 2), round(gz(m), 2), round(math.degrees(math.atan2(a[0], a[1])) % 360)]); c += 1
        say and say((round(x - E0), round(y - N0), n, '置いた', c, 'road', f))
    return {**J, 'item': I + add} if add else J

if __name__ == '__main__':
    for c in sys.argv[1:]:
        X, Y = map(int, c.split(',')); p = f'{OUT}/prop/{X}_{Y}.json'
        if os.path.exists(p): J = json.load(open(p)); a = len(J['item']); q = apply(X, Y, J, lambda r: print(c, *r)); [print('  ', r[0], round(r[1] - E0, 1), round(r[2] - N0, 1), r[4]) for r in q['item'][a:a + 3]]
