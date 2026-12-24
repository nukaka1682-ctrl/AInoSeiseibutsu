"""360° 写真の撮影車が走ったあと: 続けて撮られた写真を線でつなぐ。撮影車が通った所は「走る車線」なので、そこに止まった車は置かない"""
import os, sys, json, numpy as np
from scipy.spatial import cKDTree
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

def _ways():
    """車の通れる道の中心線を 2 m おきの点に: x, y [L93], 進む向き, 一方通行なら 1"""
    if True:
        R = []
        for f in json.load(open(RAW + '/vec/BDTOPO_V3_troncon_de_route.json')):
            q = f['properties']; g = f['geometry']; v = {'Sens direct': 0., 'Sens inverse': np.pi}.get(q.get('sens_de_circulation'))
            if q.get('fictif') or 'mpossible' in (q.get('acces_vehicule_leger') or '') or any(k in (q.get('nature') or '') for k in ('Sentier', 'Escalier')) or str(q.get('position_par_rapport_au_sol')) in ('-1', '-2'): continue
            for c in ([g['coordinates']] if g['type'] == 'LineString' else g['coordinates']):
                a = np.float64(c)[:, :2]; a = np.c_[to_l93(a[:, 0], a[:, 1])] if abs(a[0, 0]) < 90 else a; d = np.r_[0, np.cumsum(np.hypot(*np.diff(a, axis=0).T))]
                if d[-1] < 1: continue
                s = np.arange(0, d[-1], 2.); i = np.clip(np.searchsorted(d, s, 'right') - 1, 0, len(a) - 2); t = np.arctan2(a[i + 1, 1] - a[i, 1], a[i + 1, 0] - a[i, 0]); R.append(np.c_[np.interp(s, d, a[:, 0]), np.interp(s, d, a[:, 1]), t + (v or 0), np.full(len(s), v is not None)])
    return np.concatenate(R)

def ways():
    if 'w' not in _C: _C['w'] = kept('ways.npy', _ways); _C['wt'] = cKDTree(_C['w'][:, :2])
    return _C['w'], _C['wt']

def front(x, y, a, R=13.):
    """止まった車（軸の向き a [度]）の前がどちらか: 1 = a の向き、-1 = 逆、0 = わからない。道と平行な車は、一方通行なら進む向き、両側通行なら道の中心が左に来る向き（右側通行）。斜めや直角の車は、頭から入れたものとして、道から遠い側"""
    W, T = ways(); d, i = T.query((x, y), 6, distance_upper_bound=R); i = i[np.isfinite(d)]
    if not len(i): return 0
    e = np.radians(a); c, n = np.cos(e), np.sin(e); w = W[i]; q = np.cos(w[:, 2] - e); k = int(np.argmax(np.abs(q) > .88)) if (np.abs(q) > .88).any() else 0; rx, ry = w[k, 0] - x, w[k, 1] - y
    if abs(q[k]) > .88: v = q[k] if w[k, 3] else -n * rx + c * ry
    else: v = -(rx * c + ry * n)
    return 1 if v > 0 else -1

if __name__ == '__main__': s = segs(); print(len(s), 'segments', round(float(np.hypot(s[:, 2] - s[:, 0], s[:, 3] - s[:, 1]).sum() / 1000), 1), 'km')
