"""写真の位置と向きの、独立した確かめ。位置合わせは空と建物の境（スカイライン）で行ったので、ここでは下の境 = 建物の足元の線で確かめる:
地図では建物の中のはずの所に「地面」が写っている、道のはずの所に「建物」が写っている、という食いちがいの割合を写真ごとに出す。
使い方: python3 posecheck.py <並列> <半径> [again]  → $OUT/pose/check/X_Y.json {写真: [食いちがい, 建物の中に地面, 道に建物, 数, 数, いちばん合うずれ dx, dy, 向き°, その時の食いちがい]}"""
import sys, os, json
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
for k in ('OMP_NUM_THREADS', 'OPENBLAS_NUM_THREADS'): os.environ.setdefault(k, '1')
import numpy as np, cv2, shapely, shapely.affinity
from common import *
AZ = np.radians(np.arange(0, 360, 2.)); RS = np.array([2.4, 3, 3.6, 4.3, 5, 5.8, 6.7, 7.7, 8.8, 10, 11.4, 13, 15, 17.5, 20.5]); ST = np.arange(.4, 27, .2)

class Map:
    def __init__(s, X, Y, B, m=60):
        import pack as PK
        s.x0, s.y1, s.r = X - m - E0, Y + 250 + m - N0, .2; L = [dict(b, poly=shapely.affinity.translate(shapely.from_wkb(b['poly']), -E0, -N0)) for b in B if len(b['key']) == 3 and isinstance(b['key'][2], (int, np.integer)) and (b.get('h') or 0) > 2.6]; s.F = (PK.foot_mask(X - m, Y - m, X + 250 + m, Y + 250 + m, s.r, L) != 0); s.n = s.F.shape[0]
    def at(s, x, y): return s.F[np.clip(((s.y1 - y) / s.r).astype(int), 0, s.n - 1), np.clip(((x - s.x0) / s.r).astype(int), 0, s.n - 1)]

def score(V, M, j, C, R, S=None):
    """(食いちがい, 建物の中の地面, 道の建物, 数, 数)"""
    import panolib as PL
    if S is None: S = V.seg(j)
    ca, sa = np.sin(AZ), np.cos(AZ); fx, fy = C[0] + ca[:, None] * ST, C[1] + sa[:, None] * ST; f = M.at(fx, fy)
    if f[:, :3].any(1).mean() > .5: return 1., 1., 1., 0, 0
    e = np.where(f.any(1), ST[f.argmax(1)], 99.); x, y = C[0] + ca[:, None] * RS, C[1] + sa[:, None] * RS; z = V.scene.ground(x.ravel(), y.ravel()).reshape(x.shape) + .03; P = np.stack([x, y, z], -1); dp = RS[None] - e[:, None]; mg = np.maximum(.9, .075 * RS)[None]
    inb = (dp > mg) & (dp < 8) & M.at(x, y); fr = -dp > mg; q = np.nonzero(fr); bl = V.scene.blocked(P[q], np.repeat(C[None], len(q[0]), 0), eps=.15); fr[q] = ~bl; w = np.nonzero(e < 25)[0]; ok = np.zeros(len(AZ), bool)
    if len(w): t = np.maximum(e[w] - .5, .6); Q = np.c_[C[0] + ca[w] * t, C[1] + sa[w] * t]; Q = np.c_[Q, V.scene.ground(Q[:, 0], Q[:, 1]) + .15]; ok[w] = ~V.scene.blocked(Q, np.repeat(C[None], len(Q), 0), eps=.05)
    inb &= ok[:, None]; u = (P - C) @ R; l = np.linalg.norm(u, axis=-1); lon = np.arctan2(u[..., 0], u[..., 1]); lat = np.arcsin(np.clip(u[..., 2] / l, -1, 1)); h = S[np.clip(((.5 - lat / np.pi) * PL.SEG_W / 2).astype(int), 0, PL.SEG_W // 2 - 1), ((lon / (2 * np.pi) + .5) * PL.SEG_W).astype(int) % PL.SEG_W]
    g, b = np.isin(h, (0, 1, 9)), h == 2; ni, no = int((inb & (g | b | np.isin(h, (3, 4, 5, 8)))).sum()), int((fr & (g | b)).sum()); a, c = int((inb & g).sum()), int((fr & b).sum()); return (a + c) / max(ni + no, 1), a / max(ni, 1), c / max(no, 1), ni, no

def rotz(R, a): c, s = np.cos(a), np.sin(a); return np.array([[c, s, 0], [-s, c, 0], [0, 0, 1]]) @ R

def search(V, M, j, C, R, S, s):
    """どれだけずらすと合うか → (食いちがい, dx, dy, 向き°)"""
    b = (s[0], 0., 0., 0.); g0 = float(V.scene.ground(C[:1], C[1:2])[0])
    for st, n, da, na in ((2.5, 5, 3., 1), (1., 2, 1., 1), (.4, 2, .5, 1)):
        c0 = b
        for i in range(-n, n + 1):
            for k in range(-n, n + 1):
                for t in range(-na, na + 1):
                    d = (c0[1] + i * st, c0[2] + k * st, c0[3] + t * da)
                    if np.hypot(d[0], d[1]) > 14: continue
                    C2 = C + [d[0], d[1], 0.]; C2[2] += float(V.scene.ground(C2[:1], C2[1:2])[0]) - g0; v = score(V, M, j, C2, rotz(R, np.radians(d[2])), S); e = v[0] + .003 * np.hypot(d[0], d[1])
                    if v[3] + v[4] > .6 * (s[3] + s[4]) and e < b[0] - 1e-6: b = (e, *d)
    return b

def cell(a):
    import votes, charts as CH, ghosts as GH
    X, Y = a; f = f'{OUT}/pose/{DIR}/{X}_{Y}.json'; os.makedirs(os.path.dirname(f), exist_ok=True)
    if os.path.exists(f): return a, json.load(open(f))
    if ONLY is not None and not any(X <= c[0] < X + 250 and Y <= c[1] < Y + 250 for c in ONLY.values()): return a, {}
    B = CH.load_cells(X, Y, fen=False); V = votes.Votes(X, Y, GH._tab(B, set()), m=0, n=60); o = {}
    if V.on:
        M = Map(X, Y, B)
        for j in range(len(V.id)):
            if ONLY is not None and V.id[j] not in ONLY: continue
            C, R = V.C[j], V.R[j]; S = V.seg(j); s = score(V, M, j, C, R, S); b = search(V, M, j, C, R, S, s) if s[0] > .10 and s[3] + s[4] > 60 and str(V.kind[j]) != 'X' else (s[0], 0., 0., 0.)      # 合っていないものは、どれだけずらすと合うか
            o[V.id[j]] = [round(s[0], 3), round(s[1], 3), round(s[2], 3), s[3], s[4], round(b[1], 1), round(b[2], 1), round(b[3], 1), round(b[0], 3), str(V.kind[j]), V.day[j], round(float(C[0]), 1), round(float(C[1]), 1)]
    json.dump(o, open(f + '~', 'w')); os.replace(f + '~', f); return a, o

DIR, ONLY = 'check', None
def again():
    """位置を直した写真だけ（写真どうしの見くらべで決まったもの、IGN の車のものは除く）→ 結果は pose/check2"""
    global DIR, ONLY
    J = json.load(open(OUT + '/pose/final.json')); DIR = 'check2'; ONLY = {i: J[i]['C'] for i in json.load(open(OUT + '/pose/again.json')) if i in J and J[i].get('good') and not J[i].get('link') and J[i]['kind'] != 'X'}; print('確かめる写真', len(ONLY), flush=True)

def safe(a):
    try: return cell(a)
    except Exception: import traceback; traceback.print_exc(); return a, {}

if __name__ == '__main__':
    import fetch_ortho as FO, time; from multiprocessing import Pool
    n = int(sys.argv[1]); t0 = time.time(); L = [tuple(map(int, s.split(','))) for s in sys.argv[2:] if ',' in s] if ',' in sys.argv[2] else FO.cells(*PONT_NEUF, float(sys.argv[2])); import facades; facades.poses(); again() if 'again' in sys.argv else 0
    with Pool(n) as p:
        for i, (a, o) in enumerate(p.imap_unordered(safe, L)): s = np.array([v[0] for v in o.values() if v[3] + v[4] > 60]); print(i + 1, len(L), a, len(o), 'photos; mismatch p50/p90', *(np.percentile(s, (50, 90)).round(3) if len(s) else ('-',)), '>.2:', int((s > .2).sum()), round(time.time() - t0), 's', flush=True)
