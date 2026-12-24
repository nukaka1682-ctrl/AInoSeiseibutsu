"""工事の足場（測量の日に建物の前に立っていた、うすくて高い点群の箱）を見つけて外す。
2 枚以上の 360° 写真の視差から、箱の面と奥の壁のどちらに本物の壁があるかを決める。
使い方: python3 scaff.py <並列> <半径>  → $OUT/scaff.json {"X_Y_番号": [判定, 奥行き m, そこでの一致, 箱の面での一致, 写真の組の数, 箱の厚み, 高さ]}
判定: gone（写真では奥に壁がある）/ keep / ?（写真が足りない）。gone はベランダや石の門のこともあるので、写真を見て確かめた物だけを GONE に書き、それを外す"""
import sys, os, json, pickle, glob
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
for k in ('OMP_NUM_THREADS', 'OPENBLAS_NUM_THREADS'): os.environ.setdefault(k, '1')
import numpy as np, shapely, cv2
from common import *
SJ = OUT + '/scaff.json'
# 写真で見て、足場・屋根のひさし・木だと確かめた箱（いまの壁はその奥にある）
GONE = set('573500_6279000_188 573500_6279000_192 573500_6279000_193 573750_6279000_5 574250_6279500_99 574250_6279500_100 575000_6279000_189 574500_6280250_221 573000_6280000_174 574000_6280250_288 575000_6279500_281 572250_6279500_69 573750_6279250_119 573750_6279250_118 573500_6277750_7'.split())

def thin(p, h):
    """うすくて高い箱なら厚み"""
    if not h or h < 5 or p.is_empty or p.area < 6: return None
    w = 2 * p.area / max(p.length, .1); return w if w < 4.2 else None

def hit(r):
    """この箱を外すか（charts.load_cells から）"""
    return r.get('id') == -1 and '_'.join(map(str, r['key'])) in GONE

def depth(c, sc, img, w, F, dbg=None):
    """面を奥へずらしながら、写真どうしの一致を見る。戻り値 (いちばん合う奥行き, 一致, 面での一致, 組の数)"""
    P = F.poses(); near = F.pick(c, sc, 40, kmax=9, rmax=38.); DL = F.DL; W, H = max(6, int(c['len'] * DL)), max(6, int((c['z1'] - c['z0']) * DL)); V = []; mid = F.chart_points(c, np.array([c['len'] / 2]), np.array([(c['z0'] + c['z1']) / 2]))[0][0]
    for i, q, vis in near:
        sd = img.get(P['ids'][i], 'sd')
        if sd is None: continue
        V.append(dict(i=i, C=P['C'][i], R=P['R'][i], sd=sd, bad=img.bad(P['ids'][i])[0], vis=cv2.resize(vis.astype(np.float32)[::-1], (W, H)) > .5))
    if len(V) < 2: return None
    a = lambda v: np.arctan2(v['C'][1] - mid[1], v['C'][0] - mid[0]); J = [(x, y) for x in range(len(V)) for y in range(x) if abs((a(V[x]) - a(V[y]) + np.pi) % (2 * np.pi) - np.pi) > np.radians(14)]
    if not J: return None
    offs = np.arange(.6, -(w + 1.6), -.3); S = np.full((len(J), len(offs)), np.nan); N = np.zeros(len(J)); rx, ry = max(1, int(.4 * DL)), max(1, int(.3 * DL))
    for k, o in enumerate(offs):
        for v in V:
            v['g'] = F.hp(F.rect(c, v['C'], v['R'], v['sd'], DL, W, H, c['z1'], o, step=8)); v['m'] = v['vis'] & (F.rect(c, v['C'], v['R'], [v['bad']], DL, W, H, c['z1'], o, step=8) < 100)
        for j, (x, y) in enumerate(J):
            m = V[x]['m'] & V[y]['m']; n = int(m.sum())
            if n < 220: continue
            S[j, k] = F.corr_shift(V[x]['g'], V[y]['g'], V[x]['m'], V[y]['m'], rx, ry, (.5 * DL, .4 * DL))[2]; N[j] = max(N[j], n)
    g = np.isfinite(S).all(1)
    if not g.any(): return None
    wt = np.sqrt(N[g]) * np.clip(np.nanmax(S[g], 1) - .1, 0, 1); s = (S[g] * wt[:, None]).sum(0) / max(wt.sum(), 1e-6); s = np.convolve(np.r_[s[0], s, s[-1]], [.25, .5, .25], 'valid'); b = int(np.argmax(s)); z = int(np.argmin(np.abs(offs)))
    if dbg is not None: dbg.update(offs=offs, s=s, n=int(g.sum()))
    return -float(offs[b]), float(s[b]), float(s[max(0, z - 1):z + 2].max()), int(g.sum())

def cell(a):
    import facades as F, facades_run as FR
    X, Y = a; B, W, C = FR.charts_of(X, Y); T = {}
    for b, q in enumerate(B):
        r = q['rec']
        if r.get('id') == -1 and r['own'] and 'c' not in r['key'] and 'f' not in r['key']:
            w = thin(shapely.from_wkb(r['poly']), r['h'])
            if w: T[b] = (r['key'], w, r['h'])
    if not T: return a, {}
    sc = F.Scene(B, X, Y); img = F.Images(nsd=60, nhd=1); o = {}
    for b, (k, w, h) in T.items():
        R = []
        for c in C:
            if c['b'] != b or c['len'] < 2.6 or c['z1'] - c['z0'] < 3.5 or c['area'] < 12: continue
            r = depth(c, sc, img, w, F)
            if r: R.append((r, c['area']))
        if not R: o['_'.join(map(str, k))] = ['?', 0, 0, 0, 0, round(w, 1), round(h, 1)]; continue
        (d, s, s0, n), _ = max(R, key=lambda t: t[1] * t[0][1] * min(t[0][3], 4)); o['_'.join(map(str, k))] = ['gone' if d > .5 * w and d > .7 and s > .22 and s - s0 > .05 else 'keep', round(d, 1), round(s, 2), round(s0, 2), n, round(w, 1), round(h, 1)]
    slim(); return a, o

if __name__ == '__main__':
    from multiprocessing import Pool
    n, R = int(sys.argv[1]), sys.argv[2]; D = json.load(open(SJ)) if os.path.exists(SJ) else {}
    if ',' in R: cs = [tuple(map(int, a.split(','))) for a in sys.argv[2:]]
    else:
        cs = [tuple(map(int, os.path.basename(f)[:-4].split('_'))) for f in glob.glob(OUT + '/bld/*.pkl')]; cs = sorted([c for c in cs if np.hypot(c[0] + 125 - 573886, c[1] + 125 - 6279052) < float(R)], key=lambda c: np.hypot(c[0] + 125 - 573886, c[1] + 125 - 6279052)); cs = [c for c in cs if f'done_{c[0]}_{c[1]}' not in D and os.path.exists(f'{OUT}/charts/{c[0]}_{c[1]}.pkl')]      # 塀などがまだの区画は、壁の表を作ってしまわないように後まわし
    with Pool(n, maxtasksperchild=4) as p:
        for a, o in p.imap_unordered(cell, cs): D.update(o); D[f'done_{a[0]}_{a[1]}'] = 1; json.dump(D, open(SJ + '.t', 'w')); os.replace(SJ + '.t', SJ); print(a, o, flush=True)
