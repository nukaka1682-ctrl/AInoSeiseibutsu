"""360° 写真の撮影車が走ったあと: 続けて撮られた写真を線でつなぐ。撮影車が通った所は「走る車線」なので、そこに止まった車は置かない"""
import os, sys, numpy as np
from common import *
import facades as F, panolib as PL

def build():
    P, M = F.poses(), PL.panos(); G = {}
    for i, k in enumerate(P['ids']):
        m = M['M'][M['idx'][k]]; G.setdefault((m['cam'], m.get('who', ''), str(m['t'])[:10]), []).append((np.datetime64(str(m['t'])[:19]).astype('datetime64[ms]').astype(np.int64) / 1000, *P['C'][i][:2]))
    S = []
    for g in G.values():
        a = np.float64(sorted(g)); d = np.hypot(*np.diff(a[:, 1:], axis=0).T); dt = np.diff(a[:, 0]); k = (d > .8) & (d < 24) & (dt < 25); S.append(np.c_[a[:-1, 1:], a[1:, 1:]][k])
    return np.concatenate(S).astype(np.float32)

_C = {}
def segs():
    if 's' not in _C:
        f = OUT + '/tracks.npy'
        if not os.path.exists(f): np.save(f + '.tmp.npy', build()); os.replace(f + '.tmp.npy', f)
        _C['s'] = np.load(f)
    return _C['s']

def hits(x, y, a, l, w):
    """(x, y) [L93]、向き a [度]、長さ l、幅 w の四角の、まん中の帯（幅の半分）を通った撮影車の数。横切っただけのものは、向きで除く"""
    S = segs(); x, y = x - E0, y - N0; k = (np.abs((S[:, 0] + S[:, 2]) / 2 - x) < 16) & (np.abs((S[:, 1] + S[:, 3]) / 2 - y) < 16)
    if not k.any(): return 0
    s = S[k]; e = np.radians(a); c, n = np.cos(e), np.sin(e); u0, v0 = (s[:, 0] - x) * c + (s[:, 1] - y) * n, -(s[:, 0] - x) * n + (s[:, 1] - y) * c; u1, v1 = (s[:, 2] - x) * c + (s[:, 3] - y) * n, -(s[:, 2] - x) * n + (s[:, 3] - y) * c; t = np.linspace(0, 1, 25)[None]; u, v = u0[:, None] * (1 - t) + u1[:, None] * t, v0[:, None] * (1 - t) + v1[:, None] * t
    return int(((np.abs(u) < l * .42) & (np.abs(v) < w * .27)).any(1).sum())

def beside(x, y, a, R=11.):
    """(x, y) [L93] のそばを、向き a [度] と平行に通った撮影車の線までの、いちばん近い横の距離。なければ None"""
    S = segs(); x, y = x - E0, y - N0; k = (np.abs((S[:, 0] + S[:, 2]) / 2 - x) < R + 13) & (np.abs((S[:, 1] + S[:, 3]) / 2 - y) < R + 13)
    if not k.any(): return None
    s = S[k]; d = s[:, 2:] - s[:, :2]; L = np.hypot(*d.T); t = np.degrees(np.arctan2(d[:, 1], d[:, 0])); da = np.abs((t - a + 90) % 180 - 90); u = ((x - s[:, 0]) * d[:, 0] + (y - s[:, 1]) * d[:, 1]) / L; v = np.abs((x - s[:, 0]) * d[:, 1] - (y - s[:, 1]) * d[:, 0]) / L; g = (u > -3) & (u < L + 3) & (v < R) & (da < 28)
    return float(v[g].min()) if g.any() else None

if __name__ == '__main__': s = segs(); print(len(s), 'segments', round(float(np.hypot(s[:, 2] - s[:, 0], s[:, 3] - s[:, 1]).sum() / 1000), 1), 'km')
