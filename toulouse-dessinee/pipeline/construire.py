"""写真を使わない街: 壁に本物の位置の窓・扉・店を切り抜き、枠・よろい戸・まぐさ・バルコニーなどを立体の部品で付けて、125 m のタイルごとに書き出す。
形（建物の外周・高さ・屋根・軒・地面・縁石）は前の版の測量データ、窓の位置と壁の色は ouvertures.py の測定値を使う。
使い方: python3 construire.py <並列> X,Y …   → d3/web/t{i}_{j}.bin（gzip。JSON の見出し + 配列）"""
import sys, os, json, math, pickle, gzip, hashlib, zlib
for k in ('OMP_NUM_THREADS', 'OPENBLAS_NUM_THREADS'): os.environ.setdefault(k, '1')
W = os.environ['WORK']; sys.path.insert(0, W + '/dev/pipeline')
import numba, numpy as np, cv2, shapely, shapely.geometry as sg, shapely.affinity, mapbox_earcut as ec
from common import *
import fmt
from code_ import Cmd
import monuments as MO, ponts as PO, oeuvres as OE, sols as SO, metro as MTO
OD = os.environ.get('SORTIE', W + '/d3/web'); TS = 125
# ---- 模様の番号（web/js/motifs.js と同じ）
M = dict(enduit=0, brique=1, pierre=2, lisse=3, tuile=4, ardoise=5, zinc=6, plat=7, beton=8, route=9, trottoir=10, pave=11, dalle=12, pavage=13, sable=14, herbe=15, galet=16, bois=17, volet=18, fen=19, fen2=20, fenmod=21, vitrine=22, porte=23, porte2=24, rideau=25, fer=26, fer2=27, metal=28, feuille=29, ecorce=30, enseigne=31, eau=32, granit=33, galets=34, sol=63)
TR = lambda *c: np.array(c, float)
STONE, CREAM, IRON = TR(206, 194, 172), TR(222, 212, 192), TR(38, 42, 46)

class Geo:
    """三角形の入れ物。p (x, y, z) m・n 法線・uv m・m 模様・c 色・a 明るさ（くぼみは暗い）"""
    def __init__(s): s.P, s.N, s.U, s.M, s.C, s.I, s.n = [], [], [], [], [], [], 0
    def add(s, P, N, U, m, c, I, a=1.):
        k = len(P); P = np.asarray(P, float); N = np.broadcast_to(np.asarray(N, float), (k, 3)); s.P.append(P); s.N.append(N); s.U.append(np.asarray(U, float)); s.M.append(np.full(k, m)); s.C.append(np.c_[np.broadcast_to(np.asarray(c, float), (k, 3)), np.broadcast_to(np.asarray(a, float) * 255, (k,))]); s.I.append(np.asarray(I).reshape(-1, 3) + s.n); s.n += k
    def out(s):
        if not s.n: return None
        return [np.concatenate(x) for x in (s.P, s.N, s.U, s.M, s.C, s.I)]

QI = np.array([[0, 1, 2], [0, 2, 3]])
class Face:
    """壁の 1 面の上の座標（s = 外から見て右、z = 高さ、o = 外へ出る量）"""
    def __init__(s, d, n, c, t0): s.d, s.n, s.c, s.t0 = np.r_[d, 0], np.r_[n, 0], c, t0
    def p(s, t, z, o): t, z, o = np.broadcast_arrays(np.asarray(t, float), z, o); return np.outer(t, s.d) + np.outer(s.c + o, s.n) + np.outer(z, [0, 0, 1])
    def quad(s, g, t0, z0, t1, z1, o, m, c, uv=None, a=1.):
        if isinstance(g, Cmd): g.cmd(s, 0, t0, z0, t1, z1, o, o, m, c, a, uv); return
        g.add(s.p([t0, t1, t1, t0], [z0, z0, z1, z1], o), s.n, [[t0, z0], [t1, z0], [t1, z1], [t0, z1]] if uv is None else uv, m, c, QI, a)
    def box(s, g, t0, z0, t1, z1, o0, o1, m, c, bot=True, top=True, a=1., uvf=None):
        """壁から出っぱる箱（裏の面はなし）"""
        if isinstance(g, Cmd): g.cmd(s, 1 | bot * 4 | top * 8, t0, z0, t1, z1, o0, o1, m, c, a, uvf); return
        s.quad(g, t0, z0, t1, z1, o1, m, c, uvf, a); dd = o1 - o0
        for t, sg_ in ((t0, -1), (t1, 1)):
            P = s.p([t, t, t, t], [z0, z0, z1, z1], [o0, o1, o1, o0] if sg_ < 0 else [o1, o0, o0, o1]); g.add(P, s.d * sg_, [[0, z0], [dd, z0], [dd, z1], [0, z1]], m, c, QI, a * .92)
        if top: g.add(s.p([t0, t1, t1, t0], z1, [o1, o1, o0, o0]), [0, 0, 1], [[t0, 0], [t1, 0], [t1, dd], [t0, dd]], m, c, QI, a)
        if bot: g.add(s.p([t0, t1, t1, t0], z0, [o0, o0, o1, o1]), [0, 0, -1], [[t0, 0], [t1, 0], [t1, dd], [t0, dd]], m, c, QI, a * .7)

def polys(g): return [p for p in getattr(g, 'geoms', [g]) if p.geom_type == 'Polygon' and p.area > .01]
def earcut(p):
    R = [np.array(r.coords)[:-1] for r in [p.exterior, *p.interiors]]; V = np.concatenate(R); I = ec.triangulate_float64(V, np.cumsum([len(r) for r in R]).astype(np.uint32)).reshape(-1, 3); e = V[I]; f = (e[:, 1, 0] - e[:, 0, 0]) * (e[:, 2, 1] - e[:, 0, 1]) - (e[:, 2, 0] - e[:, 0, 0]) * (e[:, 1, 1] - e[:, 0, 1]); I[f < 0] = I[f < 0][:, ::-1]; return V, I
def rnd(*k): return zlib.crc32(repr(k).encode()) / 2 ** 32
def hsv(c): return cv2.cvtColor(np.uint8([[c]]), cv2.COLOR_RGB2HSV)[0, 0].astype(float)

# ---------------------------------------------------------------- 壁の見た目を決める
def style(c, key, use):
    """測った壁の色 → 模様と、日の当たり方をならした色"""
    r = rnd(key); c = np.maximum(np.nan_to_num(np.array(c, float)), 8); y = c @ [.299, .587, .114]; q = c / max(y, 20); q[2] = np.clip(q[2], q[1] * .76, q[1] * .90); q[0] = np.clip(q[0], q[1] * (1.07 + .065 * np.clip((.88 - q[2] / q[1]) / .08, 0, 1)), 1.36); red = q[0] - q[2] if q[0] > q[1] * 1.13 else min(q[0] - q[2], .2); W3 = np.array([.299, .587, .114])
    L = np.clip(y, 95, 195) * .6 + 150 * .4
    if red > .40 and y < 168: m = 'brique'; q = q * .5 + np.array([1.30, .91, .75]) * .5; L = L * .5 + 130 * .5 + 16 * (r - .5)
    elif red > .24: m = 'brique' if y < 128 or r < .3 else 'enduit'; k = .62 if m == 'brique' else .35; q = q * (1 - k) + np.array([1.24, .93, .78]) * k; L = L * .5 + 132 * .5 + 14 * (r - .5) if m == 'brique' else L + 12
    elif red > .07: m = 'enduit'; q = q * .8 + np.array([1.12, .97, .83]) * .2; L += 18
    else: m = 'beton' if r < .3 else 'enduit'; q = q * .5 + np.array([1.06, .99, .9]) * .5; L += 14
    if m == 'enduit': L = L * .3 + .7 * float(np.interp(y, [40, 80, 107, 144, 224], [150, 168, 181, 194, 210]))    # 日かげで撮れた壁を、ほかと同じ明るさにもどす
    q = q / (q @ W3)
    return m, np.clip(q * L, 20, 245)

def plan(c, v, o, key, src):
    """チャート 1 枚の開口の並び: [種類, s0, z0, s1, z1, よろい戸の色 or None]"""
    if c.get('nu') or c['src'] == 'civ': return [], [], [], None                   # 塔・岸の石垣など
    zg, L, z1 = c['zg'], c['len'], c['z1']; out = []; r = rnd(key, 'p'); D = [d for d in (o or {}).get('o', [])]; H = c['hz']
    g = lambda k, t: [d for d in D if d[0] == k and d[5] > t]
    shop, door, win, bal = g('s', .16), g('d', .16), g('w', .09), g('b', .12); hit = lambda a, L_, f=.15: any(min(a[3], b[3]) - max(a[1], b[1]) > f * min(a[3] - a[1], b[3] - b[1]) and min(a[4], b[4]) - max(a[2], b[2]) > f * min(a[4] - a[2], b[4] - b[2]) for b in L_)
    for d in sorted(shop, key=lambda d: -d[5]):
        if d[2] < zg + 1.6 and d[4] < zg + 6.2 and d[3] - d[1] > 1.1 and d[4] - d[2] > 1.6 and not hit(d, out): out.append(['s', max(d[1], .25), zg + .02, min(d[3], L - .25), max(d[4], zg + 2.5)])
    for d in sorted(door, key=lambda d: -d[5]):
        if d[2] < zg + 1. and d[4] - d[2] > 1.7 and d[4] < zg + 5 and .65 < d[3] - d[1] < 4.2 and not hit(d, out): out.append(['d', d[1], zg + .02, d[3], max(d[4], zg + 2.05)])
    W_ = []
    for d in sorted(win, key=lambda d: -d[5]):
        w, h = d[3] - d[1], d[4] - d[2]
        if .4 < w < 3.4 and .45 < h < 4. and d[2] > zg + .25 and not hit(d, out) and not hit(d, W_): W_.append(['w', *d[1:5], d])
    rows = []                                                                    # 同じ階の窓は高さをそろえる
    for d in sorted(W_, key=lambda d: d[2] + d[4]):
        zc, h = (d[2] + d[4]) / 2, d[4] - d[2]; q = next((q for q in rows if abs(np.median([(e[2] + e[4]) / 2 for e in q]) - zc) < .5 and abs(np.median([e[4] - e[2] for e in q]) - h) < .6), None); (q.append(d) if q else rows.append([d]))
    for q in rows:
        a, b = np.median([e[2] for e in q]), np.median([e[4] for e in q]); w = np.median([e[3] - e[1] for e in q])
        for e in q:
            e[2], e[4] = a, b; m = (e[1] + e[3]) / 2
            if abs(e[3] - e[1] - w) < .45: e[1], e[3] = m - w / 2, m + w / 2
    if c['own']:
        zt = {id(q): (q[0][2], q[0][4]) for q in rows}
        for q in rows:
            if len(q) < 2 or q[0][2] < zg + 2.3: continue
            xs = sorted((e[1] + e[3]) / 2 for e in q); dd = np.diff(xs); sp = float(np.median(dd[dd > 1.2])) if (dd > 1.2).any() else 0
            if not 1.7 < sp < 5.5: continue
            w = float(np.median([e[3] - e[1] for e in q])); a, b = zt[id(q)]; cand = []
            for x0, x1 in zip(xs[:-1], xs[1:]):
                n = round((x1 - x0) / sp)
                cand += [x0 + (x1 - x0) * k / n for k in range(1, n)] if 1 < n < 9 else []
            k = xs[0] - sp
            while k - w / 2 > .5: cand.append(k); k -= sp
            k = xs[-1] + sp
            while k + w / 2 < L - .5: cand.append(k); k += sp
            for x in cand:
                e = ['w', x - w / 2, a, x + w / 2, b, None]
                if not hit(e, out, .02) and not hit(e, W_, .02): W_.append(e)
        if c['street'] and c['base'] and H > 5 and L > 2.5 and not c['blind'] and c['src'] != 'civ':
            oc = sorted([(e[1], e[3]) for e in out + W_ if e[2] < zg + 2.6]); edge = [.3] + [v for a, b in oc for v in (a, b)] + [L - .3]; lowest = min([e[2] for e in W_ if e[2] > zg + 2.6] + [zg + 4.6]); top = min(lowest - .55, zg + 3.9)
            if top > zg + 2.3:
                for a, b in zip(edge[::2], edge[1::2]):
                    g_ = b - a
                    if g_ < 1.7: continue
                    n = max(1, round(g_ / 3.1)); st = g_ / n
                    for i in range(n):
                        m, k = a + (i + .5) * st, rnd(key, round(a), i, 'rdc'); hw = min(st * .5 - .2, 1.6)
                        if c['shop'] and k < .78 and hw > .8: out.append(['s', m - hw, zg + .02, m + hw, top])
                        elif k > .55 and g_ > 1.9: out.append(['d', m - .58, zg + .02, m + .58, min(top, zg + 2.75)])
                        else: out.append(['w', m - .55, zg + 1.1, m + .55, min(top, zg + 2.6), None])
    gd = []                                                                      # 扉は 1 つの建物に何枚も並ばない: 9 m より近い 2 枚目からは窓にする（車庫の幅の物は残す）
    for e in [e for e in out if e[0] == 'd']:
        m, w = (e[1] + e[3]) / 2, e[3] - e[1]
        if w > 2. or all(abs(m - q) > 9. for q in gd): gd.append(m)
        else: out.remove(e); W_.append(['w', m - min(w, 1.2) / 2, zg + 1.05, m + min(w, 1.2) / 2, min(e[4], zg + 2.65), None])
    for e in [e for e in out if e[0] == 'w']: out.remove(e); W_.append(e)
    S = []                                                                       # よろい戸: 窓の左右の色が壁と違って、左右でそろっている
    wc = np.array((o or {}).get('c', [150, 130, 110]), float)
    for e in W_:
        a, b = (e[5][7], e[5][8]) if e[5] and len(e[5]) > 8 else (None, None)
        if a and b:
            a, b = np.array(a, float), np.array(b, float); ab = np.abs(a / a.mean().clip(8) - b / b.mean().clip(8)).sum(); dw = np.abs(a / a.mean().clip(8) - wc / wc.mean().clip(8)).sum() + abs(np.log((a.mean() + 9) / (wc.mean() + 9))) * .6
            if ab < .22 and dw > .30: S.append((a + b) / 2)
    vol = np.median(S, 0) if len(S) >= max(2, .4 * len(W_)) else None
    if vol is not None and (vol[0] - vol[2]) / max(vol.max(), 1) > .30: vol = None                 # 壁のれんがを戸と見まちがえた物
    if vol is not None: y = vol.mean(); vol = vol / max(y, 10) * np.clip(y * 1.05, 60, 190)
    n_exp = max(1, L / 3.) * max(1, (H - 1.2) / 3.3); seen = len(W_) + len(out) * 1.5
    if c['street'] and c['own'] and not c['blind'] and H > 6 and (seen < .52 * n_exp or sum(e[2] > zg + 2.6 for e in W_) < .5 * L / 3 * (H - 4.5) / 3.3): W_ = []; seen = 0                     # まばらにしか読めない壁は、規則の並びに置きかえる
    auto = seen < .34 * n_exp and c['own'] and (c['street'] or not D)            # 写真から読めない壁は、階数と間隔の規則で並べる
    if auto and L > 1.9 and H > 2.6 and c['base'] and not c['blind']:
        gf = 3.3 if H < 7.5 else 3.9; nf = max(1, round((H - gf) / 3.25) + 1) if H > 5 else 1; fh = (H - gf) / max(nf - 1, 1); n = max(1, int((L - .7) / (2.55 + .7 * r))); sp = L / n; w = .98 + .25 * rnd(key, 'w'); tall = H > 9
        if L > 2.2:
            for f in range(nf):
                zb = zg + (0 if f == 0 else gf + (f - 1) * fh); fh_ = gf if f == 0 else fh
                if f and zb + 1.9 > zg + H + .2: break
                for i in range(n):
                    s = (i + .5) * sp
                    if f == 0 and c['street']:
                        k = rnd(key, i, 'g'); e = ['s', s - min(sp * .4, 1.5), zg + .02, s + min(sp * .4, 1.5), zg + gf - .7] if c['shop'] and k < .72 and sp > 2.2 else ['d', s - .6, zg + .02, s + .6, zg + 2.7] if k > .8 or (n < 3 and i == 0) else ['w', s - w / 2, zb + 1.05, s + w / 2, zb + min(2.75, fh_ - .5), None]
                    else: h = min(2.15 if f == 1 and tall else 1.75, fh_ - 1.05) * (.8 if f == nf - 1 and nf > 3 else 1); z0 = zb + (.45 if f == 1 and tall else .8); e = ['w', s - w / 2, z0, s + w / 2, min(z0 + h, zg + H - .45), None]
                    if e[4] - e[2] > .5 and not hit(e, out, .02) and not hit(e, W_, .02): (out if e[0] != 'w' else W_).append(e)
        if vol is None and rnd(key, 'v') < .55 and H < 17: vol = np.array([(196, 200, 196), (126, 142, 150), (128, 112, 96), (110, 130, 118), (168, 178, 180), (150, 170, 186)][int(rnd(key, 'vc') * 6)], float)
    return out, W_, bal, vol

def openings_in(w, L_, off):
    """壁の面 w に入る開口だけ（はみ出す物は捨てる）。戻り値は壁の座標"""
    R = []; v = w['vis']; b = v.bounds
    for e in L_:
        t0, t1 = e[1] + off, e[3] + off
        if t1 < b[0] or t0 > b[2] or e[4] < b[1] or e[2] > b[3]: continue
        m = (t0 + t1) / 2
        if not b[0] <= m < b[2]: continue
        t0, t1, z0, z1 = max(t0, b[0] + .12), min(t1, b[2] - .12), max(e[2], b[1] + (.02 if e[0] in 'sd' else .12)), min(e[4], b[3] - .15); q = sg.box(t0, z0, t1, z1)
        if t1 - t0 < .35 or z1 - z0 < .4 or q.difference(v.buffer(-.04)).area > .03 * q.area + (.06 if e[0] in 'sd' else 0): continue
        R.append((e[0], t0, z0, t1, z1, e))
    return R

def grand(c, out, win, bal, key):
    """19 世紀の大通りの建物: 2 階と最上階の下に、端から端までの長いバルコニー"""
    zg = c['zg']; R = []
    for e in sorted(win, key=lambda e: e[2]):
        if e[2] < zg + 2.8: continue
        if R and abs(R[-1][0][2] - e[2]) < .6: R[-1].append(e)
        else: R.append([e])
    R = [q for q in R if len(q) >= 2 and max(e[3] for e in q) - min(e[1] for e in q) > .45 * c['len']]
    for n, q in enumerate(R):
        if not (n == 0 or n == len(R) - 1 and len(R) >= 4 and rnd(key, 'gb') < .7): continue
        z = min(e[2] for e in q); a, b = max(.25, min(e[1] for e in q) - .45), min(c['len'] - .25, max(e[3] for e in q) + .45)
        if any(o[4] > z - .35 for o in out): continue
        for e in q: e[2] = z
        bal[:] = [d for d in bal if not z - 1.2 < d[2] < z + 1.]; bal.append(['b', a, z - .04, b, z + 1.05, 1.])
    return bal

def walls(c, WL, tiles, mat, col, key, G, sky):
    """チャート 1 枚を描く。G(t) → (近く, 鉄, 遠く) の入れ物"""
    zg = c['zg']; out, win, bal, vol = MO.eglise(c, WL, c['o'], 0) if c.get('egl') else plan(c, None, c['o'], key, c['src']); big_ = not c.get('egl') and c['street'] and c['H'] > 12.5 and c['len'] > 6 and mat != 'beton' and c['src'] != 'civ' and rnd(c['b'], 'grand') < .8; bal = grand(c, out, win, bal, key) if big_ else bal; brick = mat == 'brique'; r = rnd(key, 'x'); civ = c['src'] == 'civ'
    trim = (STONE if r < .6 else CREAM) * (1 if brick or r < .5 else 1.05) if c['H'] > 5 else col * .96; trim = np.clip(trim, 0, 240)
    wood = np.array([(232, 230, 222), (214, 208, 196), (118, 96, 78), (196, 204, 204)][int(rnd(key, 'f') * 4)], float); dcol = np.array([(62, 74, 66), (88, 60, 44), (46, 62, 84), (116, 34, 32), (92, 92, 88), (128, 104, 78)][int(rnd(key, 'd') * 6)], float)
    lin = int(rnd(key, 'l') * 4); iron = M['fer2'] if rnd(key, 'i') < .4 else M['fer']; fen = M['fen'] if rnd(key, 'fe') < .6 else M['fen2']; old = c['H'] < 24 and mat != 'beton'; cin = 3 if c.get('egl') else int(old and lin == 3 and c['street'] and r < .6)          # cin: 上が弓形の窓
    if c.get('egl'): lin, fen, wood, old = 3, M['lisse'], np.array([52, 56, 66.]), True
    elif not old: fen = M['fenmod']
    for i in c['walls']:
        w = WL[i]; v = w['vis']
        if v.is_empty or (c['capi'] == 1 and MO.devant(w)) or (c['capi'] == 2 and MO.arcade(w)): continue
        v = v.simplify(.015); off = float(w['a'] @ w['d']) - w['so']; b = v.bounds; f = Face(w['d'], w['n'], w['c'], (b[0] + b[2]) / 2); mid = f.p([(b[0] + b[2]) / 2], b[1], 0)[0]; gn, gf, gl = G(mid)
        ops = openings_in(w, out, off) + openings_in(w, win, off); holes = [MO.porte(o[1], o[3], o[2], o[4] - MO.fleche(o, cin), o[4]) if MO.fleche(o, cin) else sg.box(*o[1:5]) for o in ops]
        sk = lambda P: sky(P, w['n'])
        def face(g, poly, a_=1.):
            for p in polys(poly): V, I = earcut(p); P = f.p(V[:, 0], V[:, 1], 0); g.mur(f, V, I, M[mat], col, a_ * sk(P))
        # 基礎（腰）: 下 0.7 m は石やモルタル
        soc = zg + (.55 + .5 * r) if c['base'] and b[1] < zg + .3 and c['H'] > 4 and not civ else -99
        hv = v.difference(shapely.unary_union(holes)) if holes else v
        if soc > -99:
            stone = big_ and rnd(c['b'], 'rez') < .7; cs = np.clip(col * .62 + np.array([150, 142, 130]) * .3, 0, 230)
            if stone: soc = min([e[2] - .2 for e in win if e[2] > zg + 2.8] + [zg + 4.2]); cs = np.clip(col * .3 + np.array([196, 182, 158]) * .68, 0, 230)
            lo = hv.intersection(sg.box(b[0] - 1, b[1] - 1, b[2] + 1, soc))
            for p in polys(lo): V, I = earcut(p); P = f.p(V[:, 0], V[:, 1], 0); gn.mur(f, V, I, M['pierre'] if stone or r > .6 else M['enduit'], cs, sk(P))
            face(gn, hv.intersection(sg.box(b[0] - 1, soc, b[2] + 1, 999)))
        else: face(gn, hv)
        face(gl, v)
        a0 = float(np.mean(sk(f.p([(b[0] + b[2]) / 2], (b[1] + b[3]) / 2, 0))))
        for k, t0, z0, t1, z1, e in ops:
            W_, H_ = t1 - t0, z1 - z0; dp = .3 if k == 'd' else .22 if k == 's' else .2; dark = a0 * .72; U = lambda nx=1, nz=1: [[0, 0], [nx, 0], [nx, nz], [0, nz]]; rc = trim if (old and lin < 3) else col
            a_ = float(np.mean(sk(f.p([(t0 + t1) / 2], (z0 + z1) / 2, 0))))
            # くぼみの 4 面
            gn.cmd(f, 2 | (k != 'd') * 4, t0, z0, t1, z1, -dp, 0, M['lisse'], rc, a_)
            if MO.fleche((k, t0, z0, t1, z1), cin):                           # 弓形のふち
                fl = MO.fleche((k, t0, z0, t1, z1), cin); tw = .22 if k == 's' else .16; q = MO.porte(t0 - tw, t1 + tw, z0 if k == 's' else z1 - fl, z1 - fl, z1 + tw).difference(MO.porte(t0, t1, z0 - 1, z1 - fl, z1)); f.c += .03
                for p in polys(q.intersection(v)): V, I = earcut(p); gn.mur(f, V, I, M['brique'], np.clip(col * .55 + np.array([168, 104, 80]) * .45, 0, 235), np.full(len(V), a_))
                f.c -= .03
            if k == 'w':
                two = W_ > 1.75 and old; pt = [(t0, t1)] if not two else [(t0, (t0 + t1) / 2), ((t0 + t1) / 2, t1)]
                for x0, x1 in pt: f.quad(gn, x0, z0, x1, z1, -dp, fen, wood, U(), a_); f.quad(gl, x0, z0, x1, z1, .03, fen, wood, U(), a_ * .9)
                if old:
                    tw = .15 if lin else .12; po = .05
                    if lin == 0: f.box(gn, t0 - .02, z1, t1 + .02, z1 + .24, 0, po, M['lisse'], trim, a=a_)
                    elif lin == 1:                                               # 石のふち取り
                        for x0, x1 in ((t0 - tw, t0), (t1, t1 + tw)): f.box(gn, x0, z0 - .02, x1, z1, 0, po, M['lisse'], trim, top=False, bot=False, a=a_)
                        f.box(gn, t0 - tw, z1, t1 + tw, z1 + .2, 0, po + .01, M['lisse'], trim, a=a_)
                    elif lin == 2: f.box(gn, t0 - .14, z1 + .02, t1 + .14, z1 + .26, 0, po, M['lisse'], trim, a=a_); f.box(gn, t0 - .2, z1 + .26, t1 + .2, z1 + .34, 0, .16, M['lisse'], trim, a=a_)
                    f.box(gn, t0 - .1, z0 - .12, t1 + .1, z0, 0, .09, M['lisse'], trim, a=a_)
                    if cin == 3:
                        for q in np.arange(z0 + .6, z1 - .2, .62): f.box(gn, t0, q, t1, q + .04, -dp, -dp + .03, M['metal'], [70, 72, 76], a=a_ * .8)
                        f.box(gn, (t0 + t1) / 2 - .03, z0, (t0 + t1) / 2 + .03, z1, -dp, -dp + .04, M['metal'], [70, 72, 76], top=False, bot=False, a=a_ * .8); continue
                    if vol is not None and W_ < 1.9 and z0 > zg + .5:
                        vw = W_ / 2; cl = rnd(key, round(t0, 1), round(z0, 1)); cv = vol * (.94 + .1 * cl)
                        if cl < .14:                                            # 閉じた戸
                            f.quad(gn, t0, z0, t1, z1, -.05, M['volet'], cv, U(2), a_); f.quad(gl, t0, z0, t1, z1, .035, M['volet'], cv, U(2), a_)
                        else:
                            for x0, x1 in ((t0 - vw, t0 - .02), (t1 + .02, t1 + vw)):
                                if x0 > b[0] and x1 < b[2]: f.box(gn, x0, z0, x1, z1 - .02, .03, .075, M['volet'], cv, bot=False, a=a_, uvf=U()); f.quad(gl, x0, z0, x1, z1, .03, M['volet'], cv, U(), a_)
                    # 手すり
                    near_b = any(min(q[3], e[3]) - max(q[1], e[1]) > .3 * W_ and q[2] - .9 < z0 < q[4] + .2 for q in bal)
                    if not near_b and z0 - zg > 2.4 and H_ > 1.7 and rnd(key, 'gc') < .8: f.quad(gf, t0 - .02, z0 + .05, t1 + .02, z0 + 1., .03, iron, IRON, [[0, 0], [W_, 0], [W_, 1], [0, 1]], a_); f.box(gn, t0 - .03, z0 + .98, t1 + .03, z0 + 1.02, .0, .05, M['metal'], IRON, a=a_)
                else: f.box(gn, t0 - .05, z0 - .06, t1 + .05, z0, 0, .05, M['metal'], [150, 150, 150], a=a_)
            elif k == 'd':
                big = W_ > 1.75; m = M['porte2'] if big else M['porte']; f.quad(gn, t0, z0, t1, z1, -dp, m, dcol, U(), a_); f.quad(gl, t0, z0, t1, z1, .03, m, dcol, U(), a_)
                if old:
                    for x0, x1 in ((t0 - .2, t0), (t1, t1 + .2)): f.box(gn, x0, z0, x1, z1, 0, .06, M['lisse'], trim, top=False, bot=False, a=a_)
                    f.box(gn, t0 - .2, z1, t1 + .2, z1 + .28, 0, .08, M['lisse'], trim, a=a_)
            else:
                sc = np.array([(40, 44, 48), (34, 52, 72), (70, 34, 32), (38, 62, 52), (92, 84, 74), (190, 186, 176), (24, 24, 26), (128, 46, 38)][int(rnd(key, round(t0)) * 8)], float); fz = .55 if z1 - zg > 2.9 else .35; n = max(1, round(W_ / 1.5)); dz = z1 - fz
                for q in range(n):
                    x0, x1 = t0 + W_ * q / n, t0 + W_ * (q + 1) / n; f.quad(gn, x0, z0, x1, dz, -dp, M['vitrine'], sc, [[q * .5 + r, 0], [q * .5 + r + .5, 0], [q * .5 + r + .5, 1], [q * .5 + r, 1]], a_)
                    if q: f.box(gn, x0 - .035, z0, x0 + .035, dz, -dp, -dp + .07, M['metal'], sc, top=False, bot=False, a=a_)
                f.box(gn, t0, z0, t1, z0 + .28, -dp, -dp + .09, M['bois'], sc, bot=False, a=a_)
                li = int(rnd(key, round(t0), 'mot') * 8) / 8; eu = [[.5 - W_ / 8, li], [.5 + W_ / 8, li], [.5 + W_ / 8, li + .125], [.5 - W_ / 8, li + .125]]; f.box(gn, t0 - .06, dz, t1 + .06, z1 + .04, -.02, .11, M['enseigne'], sc, a=a_, uvf=eu)
                for x in (t0, t1): f.box(gn, x - .07, z0, x + .07, dz, -dp, .05, M['bois'], sc, top=False, bot=False, a=a_)
                f.quad(gl, t0, z0, t1, dz, .03, M['vitrine'], sc, [[r, 0], [r + n * .5, 0], [r + n * .5, 1], [r, 1]], a_); f.quad(gl, t0, dz, t1, z1, .04, M['enseigne'], sc, eu, a_)
                if rnd(key, round(t0), 'st') < .3:                                # 日よけ
                    x0, x1, e_ = t0 - .1, t1 + .1, 1.15; zt = dz + .1; N = (f.n * .5 + np.array([0, 0, 1])) / 1.118; P = f.p([x0, x1, x1, x0], [zt - .5, zt - .5, zt, zt], [e_, e_, .1, .1]); ac = sc * .5 + np.array([120, 90, 80]) * .5; gn.add(P, N, [[0, 0], [W_, 0], [W_, 1], [0, 1]], M['lisse'], ac, QI, a_); gn.add(P - [0, 0, .02], -N, [[0, 0], [W_, 0], [W_, 1], [0, 1]], M['lisse'], ac * .7, QI[:, ::-1], a_); f.quad(gn, x0, zt - .68, x1, zt - .5, e_, M['lisse'], ac, None, a_)
        # バルコニー: 床・鉄の手すり・持ち送り
        for d in bal:
            t0, t1, z0, z1 = max(d[1] + off, b[0] + .05), min(d[3] + off, b[2] - .05), d[2], d[4]
            if t1 - t0 < .7 or z0 < zg + 2.2 or not v.contains(sg.Point((t0 + t1) / 2, z0 + .4)): continue
            z0 = z0 if z1 - z0 < 1.7 else z1 - 1.15; o_ = .75 if t1 - t0 > 2 else .45; zt = z0 + 1.02; u = t1 - t0
            f.box(gn, t0, z0 - .16, t1, z0, 0, o_, M['lisse'], trim, a=a0); f.quad(gf, t0, z0, t1, zt, o_ - .04, iron, IRON, [[0, 0], [u, 0], [u, 1], [0, 1]], a0)
            for t, s_ in ((t0, -1), (t1, 1)): gf.cmd(f, 3 | (s_ > 0) * 4, t, z0, t, zt, 0, o_, iron, IRON, a0, [[0, 0], [o_, 0], [o_, 1], [0, 1]])
            f.box(gn, t0, zt - .02, t1, zt + .03, o_ - .07, o_ - .01, M['metal'], IRON, a=a0); f.box(gl, t0, z0 - .16, t1, z0, 0, o_, M['lisse'], trim, a=a0); f.quad(gl, t0, z0, t1, zt, o_, M['metal'], IRON * .6 + col * .4, None, a0)
            for q in range(max(2, round(u / 1.4) + 1)):
                x = t0 + .12 + (u - .24) * q / max(1, max(2, round(u / 1.4) + 1) - 1); f.box(gn, x - .07, z0 - .42, x + .07, z0 - .16, 0, o_ * .55, M['lisse'], trim, top=False, a=a0 * .9)
        if civ: continue
        # 階の境の帯・軒の蛇腹（壁の上のふちが水平な所だけ）
        tops = [(min(p[0], q[0]), max(p[0], q[0]), p[1]) for pl in polys(v) for p, q in zip(pl.exterior.coords[:-1], pl.exterior.coords[1:]) if abs(p[1] - q[1]) < .05 and abs(p[0] - q[0]) > .8 and p[1] > b[3] - .3 and p[0] > q[0]]
        if c['H'] > 4.5 and c['street'] or c['H'] > 9:
            for x0, x1, z in tops:
                if z < zg + 3.5: continue
                steps = [(.62, .05), (.34, .10), (.2, .24), (.06, .36)] if big_ else [(.34, .06), (.2, .12), (.06, .2)] if old else [(.14, .05)]
                for dz, o_ in steps: f.box(gn, x0, z - dz, x1, z - dz + .16, 0, o_, M['lisse'], trim if r < .7 or not brick else col, top=dz < .1, a=a0)
                f.box(gl, x0, z - .3, x1, z, 0, .16, M['lisse'], trim, a=a0)
            if old and c['street'] and r < .75:
                for z in c['bands']:
                    if not b[1] + 1 < z < b[3] - 1 or any(o[2] - .15 < z < o[4] + .36 for o in ops) or not v.contains(sg.box(b[0] + .06, z, b[2] - .06, z + .14)): continue
                    f.box(gn, b[0], z, b[2], z + .15, 0, .06, M['lisse'], trim, a=a0)

# ---------------------------------------------------------------- 空の見え方（通りの暗さ）
@numba.njit(cache=True)
def ciel(h, R, x, y, z, D, x0, y0):
    n = h.shape[0]; o = np.zeros(len(x))
    for k in range(len(x)):
        for d in range(len(D)):
            m = 0.
            for r in R: i = min(max(int(x[k] + D[d, 0] * r - x0), 0), n - 1); j = min(max(int(y[k] + D[d, 1] * r - y0), 0), n - 1); m = max(m, (h[j, i] - z[k]) / r)
            o[k] += 1 - m / math.sqrt(1 + m * m)
        o[k] /= max(len(D), 1)
    return o

class Sky:
    """建物の高さの図（1 m）から、点ごとに空の見える割合を出す"""
    def __init__(s, B, X, Y, m=60):
        s.x0, s.y0, n = X - E0 - m, Y - N0 - m, 250 + 2 * m; s.n = n; s.h = np.full((n, n), -99, np.float32)
        for b in B:
            for t in b['T']:
                if abs((t[1, 0] - t[0, 0]) * (t[2, 1] - t[0, 1]) - (t[1, 1] - t[0, 1]) * (t[2, 0] - t[0, 0])) < .3: continue
                q = ((t[:, :2] - [s.x0, s.y0]) * 16).astype(np.int32)
                if q.max() < 0 or q.min() > n * 16: continue
                tmp = np.zeros((1, 1)); x0, y0 = np.maximum(t[:, :2].min(0) - [s.x0, s.y0], 0).astype(int); x1, y1 = np.minimum(t[:, :2].max(0) - [s.x0, s.y0] + 2, n).astype(int)
                if x1 <= x0 or y1 <= y0: continue
                mk = np.zeros((y1 - y0, x1 - x0), np.uint8); cv2.fillConvexPoly(mk, q - np.array([x0, y0]) * 16 - 8, 1, shift=4); r = s.h[y0:y1, x0:x1]; r[mk > 0] = np.maximum(r[mk > 0], t[:, 2].mean())
        s.D = [(math.cos(a), math.sin(a)) for a in np.arange(16) * math.pi / 8]; s.R = np.array([2, 4, 6.5, 10, 15, 22, 32, 46.])
    def at(s, x, y, z, D):
        x = np.ascontiguousarray(x, np.float64).ravel(); k = len(x); return ciel(s.h, s.R, x, np.ascontiguousarray(y, np.float64).ravel(), np.ascontiguousarray(np.broadcast_to(np.asarray(z, np.float64), (k,))), np.array(D, np.float64).reshape(-1, 2), float(s.x0), float(s.y0))
    def wall(s, P, n):
        D = [d for d in s.D if d[0] * n[0] + d[1] * n[1] > .3]; return .5 + .5 * np.clip(s.at(P[:, 0], P[:, 1], P[:, 2], D), 0, 1)

# ---------------------------------------------------------------- 地面の種類の図
def bande(g, e, X, Y, t):
    """縁石の線にそって、車道側は路面、歩道側は歩道の模様にそろえる（ふちのぎざぎざを消す）"""
    px = lambda p: (np.array([(p[0] + E0 - X) * 4, 1000 - (p[1] + N0 - Y) * 4]) * 16).astype(np.int32); rt = M['route']
    L = [v for v in np.unique(g) if v in (M['trottoir'], M['pave'], M['dalle'], M['pavage'], M['beton'])]
    for route in (False, True):
        mk = np.zeros((1000, 1000), np.uint8)
        for p, q, n in e: k = n * (-1.1 if route else 1.1); cv2.fillConvexPoly(mk, np.array([px(p), px(q), px(q + k), px(p + k)]), 1, shift=4)
        if route: g[(mk > 0)] = rt
        else:
            w = (mk > 0) & (g == rt)
            if w.any() and L: S_ = np.stack([cv2.blur((g == v).astype(np.float32), (41, 41)) for v in L]); g[w] = np.array(L)[S_.argmax(0)][w]
    return g

RT = []
def chaussee(X, Y):
    """道の線と幅から作った車道の図（0.25 m）"""
    if not RT:
        J = json.load(open(W + '/out/game/v2/city.json')); n = J['n']; G = []
        for a in J['e']:
            p = [[n[a[0] * 2], n[a[0] * 2 + 1]]]
            for i in range(8, len(a) - 1, 2): p.append([p[-1][0] + a[i], p[-1][1] + a[i + 1]])
            p.append([n[a[1] * 2], n[a[1] * 2 + 1]])
            if a[3] in (1, 2, 3): G.append(shapely.LineString(np.array(p) / 10.).buffer(max(a[4], 30) / 20., cap_style='flat'))
        RT.extend([G, shapely.STRtree(G)])
    x, y = X - E0, Y - N0; c = np.zeros((1000, 1000), np.uint8)
    for i in RT[1].query(sg.box(x, y, x + 250, y + 250)):
        for p in polys(RT[0][i]): cv2.fillPoly(c, [np.int32(((np.array(r.coords) - [x, y]) * [4, -4] + [0, 1000]) * 16) for r in [p.exterior, *p.interiors]], 1, shift=4)
    return c

def sol_simple(X, Y):
    """地面の種類の図がない升: 道の線と幅から車道を、点群の反射の強さから芝を決める"""
    c = chaussee(X, Y); m = np.zeros((1000, 1000), np.uint8); q = f'{W}/out/ras/{X // 1000}_{Y // 1000}_int.png'
    if os.path.exists(q):
        a = cv2.imread(q); s = a.shape[0] // 1000; u, v = (X % 1000) * s, (Y % 1000) * s; a = a[a.shape[0] - v - 250 * s:a.shape[0] - v, u:u + 250 * s]; w = (a[..., 1] > 20).astype(np.float32); f = cv2.GaussianBlur((a[..., 0] > 118).astype(np.float32) * w, (0, 0), 4) / np.maximum(cv2.GaussianBlur(w, (0, 0), 4), .05); m[(cv2.resize(f, (1000, 1000)) > .55) & (c == 0)] = 6 << 5
    return m, c

def ground_map(t, sk, foot, e=()):
    """0.25 m の升目ごとの 模様の番号・向き・空の見え方"""
    X, Y = (t[0] * TS + E0) // 250 * 250, (t[1] * TS + N0) // 250 * 250; p = f'{W}/out/gnd/{int(X)}_{int(Y)}'; n = TS * 4
    m, c = (cv2.imread(p + '_m.png', 0), cv2.imread(p + '_c.png', 0)) if os.path.exists(p + '_m.png') else sol_simple(int(X), int(Y)); k = m >> 5; d = m & 31
    rd = (c == 1).astype(np.uint8); rd = cv2.morphologyEx(cv2.medianBlur(rd, 7), cv2.MORPH_CLOSE, np.ones((9, 9), np.uint8)); N, L, S, _ = cv2.connectedComponentsWithStats(rd); rd = (S[L, 4] > 160) & (rd > 0); N, L, S, _ = cv2.connectedComponentsWithStats((~rd).astype(np.uint8)); rd |= S[L, 4] < 100
    T = np.array([M['trottoir'], M['pave'], M['dalle'], M['pavage'], M['beton'], M['sable'], M['herbe'], M['galet']]); T[6] = M['herbe']; g = T[k]; g[(k == 0) & rd] = M['route']; g[rd & (k == 5)] = M['route']
    u = np.unique(g); S_ = np.stack([cv2.GaussianBlur((g == q).astype(np.float32), (0, 0), 3.2) for q in u]); g = u[S_.argmax(0)]
    for _ in range(5): S_ = np.stack([cv2.GaussianBlur((g == q).astype(np.float32), (0, 0), 3.) for q in u]); g = u[S_.argmax(0)]                      # 境目のぎざぎざをならす（細い歩道は残る）
    g = g.astype(np.uint8); ch = chaussee(int(X), int(Y)) > 0                     # 車道の中にまだらに残った歩道・土の模様は、まわりが路面なら路面にそろえる
    if ch.any(): w = ch.astype(np.float32); f = cv2.blur((ch & (g == M['route'])).astype(np.float32), (61, 61)) / np.maximum(cv2.blur(w, (61, 61)), .02); g[ch & (f > .4) & np.isin(g, [M['trottoir'], M['beton'], M['sable']])] = M['route']
    g = bande(g, e, X, Y, t)
    i0, j0 = int(t[0] * TS + E0 - X) * 4, int(t[1] * TS + N0 - Y) * 4; cut = lambda a: a[1000 - j0 - n:1000 - j0, i0:i0 + n]
    x, y = np.meshgrid(np.arange(TS) + .5 + t[0] * TS, np.arange(TS)[::-1] + .5 + t[1] * TS); z = foot['z'](x.ravel(), y.ravel()); a = sk.at(x.ravel(), y.ravel(), z + .2, sk.D).reshape(TS, TS); a = cv2.resize(cv2.GaussianBlur(np.float32(a), (0, 0), 1.), (n, n))
    f = cut(foot['m']); near = cv2.GaussianBlur(f.astype(np.float32), (0, 0), 2.6); a = np.clip(a, 0, 1) * (1 - .55 * np.clip(near * 1.6, 0, 1))
    g = cut(g); g = SO.carte(t, MO.place(t, g, M) if 1 <= t[0] <= 3 and 3 <= t[1] <= 6 else g, M)
    return np.dstack([(np.clip(a, 0, 1) * 255).astype(np.uint8), cut(d).astype(np.uint8), g.astype(np.uint8)])        # B G R

ROOF = dict(tuile=(150, 108, 90), ardoise=(88, 88, 92), zinc=(146, 152, 156), plat=(150, 146, 138))
def roofs(T, t, B, tree, G, Gn, sk):
    """屋根・軒（前の版で点群から作った形）に、模様と色を付ける"""
    O = np.array([t[0] * TS, t[1] * TS, 0.])
    for k in ('r', 'e'):
        g = T.get(k)
        if not g: continue
        P = fmt.undelta(g['p'], 3) / 100. + O; I = fmt.unhwm(g['i']); Q = P[I]; n = np.cross(Q[:, 1] - Q[:, 0], Q[:, 2] - Q[:, 0]); a = np.linalg.norm(n, axis=1); ok = (a > 1e-3) & ~(OE.efface_toit(Q.mean(1)) | SO.efface(Q.mean(1))); Q, n = Q[ok], n[ok] / a[ok, None]; c = Q.mean(1); ix = tree.query(shapely.points(c[:, :2]), predicate='within'); bi = np.full(len(Q), -1); bi[ix[0]] = ix[1]
        kk = fmt.undelta(g['k'], 1)[I][ok, 0, 0] if 'k' in g else np.zeros(len(Q), int)
        if k == 'e':
            near = tree.query_nearest(shapely.points(c[:, :2]), max_distance=2.); bi[near[0]] = near[1]
        for q, nn, b, kc in zip(Q, n, bi, kk):
            at = B[b]['rec']['attr'] if b >= 0 else {}; code = str(at.get('toit') or '')[:1]; s = nn[2]; r = rnd(B[b]['rec']['id'], 'r') if b >= 0 else .5
            m = 'plat' if s > .992 and k != 'e' else 'ardoise' if code == '2' or (0 <= s < .55 and k == 'r') else 'zinc' if code == '3' else 'tuile' if code in ('1', '', '0') or k == 'e' else 'plat'
            if k == 'd': m = 'beton'
            col = np.array(ROOF.get(m, (150, 146, 138)), float) * (.88 + .24 * r) * np.array([1, .97 + .08 * rnd(b, 2), .94 + .14 * rnd(b, 3)]); mm = M[m]; al = .55 + .45 * np.clip(sk.at(q[:, 0], q[:, 1], q[:, 2] + .1, sk.D), 0, 1)
            if k == 'e' and s < .25: mm = M['lisse']; col = np.array([196, 176, 150.]) if s > -.5 else np.array([170, 128, 100.]); al = al * (.8 if s < -.5 else 1)
            h = np.array([-nn[1], nn[0], 0]); l = np.linalg.norm(h); h = h / l if l > .05 else np.array([1., 0, 0]); u = np.cross(nn, h); (Gn if k == 'e' and s < .25 else G).add(q, nn, np.c_[q @ h, q @ u], mm, col, [[0, 1, 2]], al)

def sol_h(T, h):
    """高さの格子を、見えている地面の三角形に合わせる（河岸などで、格子だけが下の段を指している所がある）"""
    P = fmt.undelta(T['t']['p'], 3) / 100.; Q = P[fmt.unhwm(T['t']['i']).reshape(-1, 3)]; n = h.shape[0]; m = np.full_like(h, -999.)
    D = (Q[:, 1, 0] - Q[:, 0, 0]) * (Q[:, 2, 1] - Q[:, 0, 1]) - (Q[:, 2, 0] - Q[:, 0, 0]) * (Q[:, 1, 1] - Q[:, 0, 1]); k = (np.abs(D) > .02) & (Q[:, :, 2].max(1) - Q[:, :, 2].min(1) < 1.5) & (Q[:, :, 2].min(1) > -20)
    for q, d in zip(Q[k], D[k]):
        x = np.arange(max(0, math.ceil(q[:, 0].min() - .01)), min(n - 1, math.floor(q[:, 0].max() + .01)) + 1); y = np.arange(max(0, math.ceil(q[:, 1].min() - .01)), min(n - 1, math.floor(q[:, 1].max() + .01)) + 1)
        if not len(x) or not len(y): continue
        X, Y = np.meshgrid(x, y); b = ((X - q[0, 0]) * (q[2, 1] - q[0, 1]) - (q[2, 0] - q[0, 0]) * (Y - q[0, 1])) / d; c = ((q[1, 0] - q[0, 0]) * (Y - q[0, 1]) - (X - q[0, 0]) * (q[1, 1] - q[0, 1])) / d; ok = (b > -.01) & (c > -.01) & (b + c < 1.01)
        if ok.any(): z = q[0, 2] + b * (q[1, 2] - q[0, 2]) + c * (q[2, 2] - q[0, 2]); m[Y[ok], X[ok]] = np.maximum(m[Y[ok], X[ok]], z[ok])
    bad = (m > -900) & (m > h + .6); h = np.where(bad, m, h); vide = h < -1.5                # 高さのない所（建物の中など）は、いちばん近い高さでうめる
    if vide.any() and not vide.all():
        grow = cv2.dilate(vide.astype(np.uint8), np.ones((3, 3), np.uint8)) > 0; grow = grow if not grow.all() else vide; _, lb = cv2.distanceTransformWithLabels(grow.astype(np.uint8), cv2.DIST_L2, 5, labelType=cv2.DIST_LABEL_PIXEL); v = np.zeros(lb.max() + 1); v[lb[~grow]] = h[~grow]; h = np.where(grow, v[lb], h)
    return h, int(bad.sum())

def boucher(P, I, eau, h, foot, O):
    """建物の下で地面がぬけている所（柱廊・通りぬけの下など）を、4 m の面でふさぐ"""
    c = np.zeros((500, 500), np.uint8); n = h.shape[0]; V, J = [], []
    for p, i in [(P, I)] + eau:
        for q in p[i.reshape(-1, 3)][:, :, :2]: cv2.fillConvexPoly(c, np.round(q / 25. * 16).astype(np.int32), 1, shift=4)
    K, L, S, _ = cv2.connectedComponentsWithStats((c == 0).astype(np.uint8)); petit = (c == 0) & (S[L, 4] < 120 * 16) & (L > 0)                       # 道のまん中の小さな穴もふさぐ。ただし地下鉄の階段は残す
    for q in MTO.near(O[0], O[1], O[0] + TS, O[1] + TS): cv2.fillPoly(c, [np.int32((np.array(MTO.rect(q).exterior.coords) - O) * 4)], 1); petit &= c == 0
    vide = petit | (c == 0) & (cv2.dilate(foot[::-1], np.ones((9, 9), np.uint8)) > 0); vide = cv2.morphologyEx(vide.astype(np.uint8), cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))
    def carre(x0, y0, s_):
        if not vide[y0 * 4:(y0 + s_) * 4, x0 * 4:(x0 + s_) * 4].any(): return
        x1, y1 = min(x0 + s_, n - 1), min(y0 + s_, n - 1); H = h[y0:y1 + 1, x0:x1 + 1]
        if s_ > 1 and np.ptp(H) > .5: [carre(x, y, 1) for x in range(x0, x1) for y in range(y0, y1)]; return
        if np.ptp(H) > 1.2 or H.min() < -15: return
        k = len(P) + len(V); V.extend([x * 100, y * 100, round(h[y, x] * 100) - 8] for x, y in ((x0, y0), (x1, y0), (x1, y1), (x0, y1))); J.extend([k, k + 1, k + 2, k, k + 2, k + 3])
    [carre(x, y, 4) for x in range(0, n - 1, 4) for y in range(0, n - 1, 4)]
    return (np.r_[P, np.array(V, P.dtype)], np.r_[I.reshape(-1, 3), np.array(J, I.dtype).reshape(-1, 3)]) if V else (P, I)

def dkz(dk, z, t):
    """高さ: 橋の床があればその上、なければ地面"""
    if dk is None: return z
    P = dk['p'].astype(float) / 100; x, y, h = P[:, 0] + t[0] * TS, -P[:, 2] + t[1] * TS, P[:, 1]; I = dk['i'].reshape(-1, 3); A, B, C = (np.c_[x, y, h][I[:, k]] for k in range(3)); D = (B[:, 0] - A[:, 0]) * (C[:, 1] - A[:, 1]) - (C[:, 0] - A[:, 0]) * (B[:, 1] - A[:, 1]); D[np.abs(D) < 1e-9] = 1e9
    def f(X, Y):
        o = z(X, Y).astype(float)
        for i, (u, v) in enumerate(zip(X, Y)):
            b = ((u - A[:, 0]) * (C[:, 1] - A[:, 1]) - (C[:, 0] - A[:, 0]) * (v - A[:, 1])) / D; c = ((B[:, 0] - A[:, 0]) * (v - A[:, 1]) - (u - A[:, 0]) * (B[:, 1] - A[:, 1])) / D; k = np.nonzero((b > -1e-3) & (c > -1e-3) & (b + c < 1.001))[0]
            if len(k): h_ = (A[k, 2] + b[k] * (B[k, 2] - A[k, 2]) + c[k] * (C[k, 2] - A[k, 2])).max(); o[i] = h_ if h_ > o[i] - .5 else o[i]
        return o
    return f

def bords(T, t, G):
    """橋の床のふち: 車道と歩道の段のすき間を、縁石でうめる"""
    if not T.get('d'): return []
    P = fmt.undelta(T['d']['p'], 3) / 100. + [t[0] * TS, t[1] * TS, 0]; I = fmt.unhwm(T['d']['i']).reshape(-1, 3); K = np.round(P * 50).astype(int); _, ix = np.unique(K, axis=0, return_inverse=True); J = ix.ravel()[I]; cnt = {}
    for t_, j in zip(I, J):
        for a, b in ((0, 1), (1, 2), (2, 0)): k = (min(j[a], j[b]), max(j[a], j[b])); cnt.setdefault(k, []).append((t_[a], t_[b], t_[3 - a - b]))
    R = []; mids = {}
    E = [v[0] for v in cnt.values() if len(v) == 1]; LS = [shapely.LineString([P[a], P[b]]) for a, b, _ in E]; TR = shapely.STRtree(LS); col = np.array([176, 170, 160.])
    for a, b, c in E:
        p, q, r_ = P[a], P[b], P[c]; d = (q - p)[:2]; l = np.linalg.norm(d)
        if l < .02: continue
        d = d / l; n = np.array([d[1], -d[0]])
        if (r_[:2] - p[:2]) @ n > 0: n = -n                                     # 外向き
        m_ = (p + q) / 2; near = []
        for k_ in TR.query(sg.Point(m_[:2]).buffer(.7)):
            u_ = LS[k_]; c_ = np.array(u_.interpolate(u_.project(sg.Point(m_[:2]))).coords[0]); near += [c_[2]] if .05 < abs(c_[2] - m_[2]) < .4 and (c_[:2] - m_[:2]) @ n > -.02 and np.linalg.norm(c_[:2] - m_[:2]) < .7 else []
        if len(near): R.append((p[:2], q[:2], (-n if near[0] < m_[2] else n) * 4.))                     # 向き n = 歩道の側
        o = np.r_[n * .02, 0]; w = np.r_[n * .17, 0]; G.add([p + o * 0, q, q + w - [0, 0, .004], p + w - [0, 0, .004]], [0, 0, 1], [[0, 0], [l, 0], [l, .17], [0, .17]], M['granit'], col, QI if np.cross(np.r_[q - p], np.r_[w])[2] > 0 else QI[:, ::-1], .9)
        V = np.array([p + w, q + w, q + w - [0, 0, .5], p + w - [0, 0, .5]]); G.add(V, np.r_[n, 0], [[0, 0], [l, 0], [l, .5], [0, .5]], M['granit'], col, QI if np.cross(V[1] - V[0], V[2] - V[0]) @ np.r_[n, 0] > 0 else QI[:, ::-1], .75)
    return R

def traits(X, Y, t, z, kb):
    """横断歩道のしま（測った位置・向き）を、四角い塗りにする"""
    P, C, I = [], [], []; x0, y0 = t[0] * TS, t[1] * TS; p = f'{W}/out/zebra/{X}_{Y}.json'
    def rect(cx, cy, a, l, w, col):
        d, n = np.array([math.cos(a), math.sin(a)]), np.array([-math.sin(a), math.cos(a)]); k = max(1, int(l / 1.6)); b = len(P)
        for q in range(k + 1):
            for e in (-1, 1): v = np.array([cx, cy]) + d * (q / k - .5) * l + n * e * w / 2; P.append([v[0], v[1], float(z(np.array([np.clip(v[0], x0, x0 + TS)]), np.array([np.clip(v[1], y0, y0 + TS)]))[0]) + .025]); C.append(col)
        for q in range(k): j = b + q * 2; I.extend([[j, j + 2, j + 1], [j + 1, j + 2, j + 3]])
    q_ = f'{W}/d3/mar/{X}_{Y}.json'; kt = shapely.STRtree(kb) if kb else None
    for m in json.load(open(q_))['b'] if os.path.exists(q_) else []:          # 測った白線（縁石の光った角は除く）
        Q = np.array(m[1:]).reshape(-1, 2); ls = shapely.LineString(Q)
        if kt is not None and np.median([min([kb[k].distance(sg.Point(u)) for k in kt.query(sg.Point(u).buffer(.6))] + [9]) for u in Q]) < .45: continue
        for u, v in zip(Q[:-1], Q[1:]):
            c_ = (u + v) / 2
            if x0 <= c_[0] < x0 + TS and y0 <= c_[1] < y0 + TS and not SO.dalles(c_): e = v - u; rect(*c_, math.atan2(e[1], e[0]), np.linalg.norm(e) + .01, m[0], [222, 220, 212])
    for c in json.load(open(p)) if os.path.exists(p) else []:
        if not (x0 <= c['c'][0] < x0 + TS and y0 <= c['c'][1] < y0 + TS): continue
        d, n = np.array([math.cos(c['a']), math.sin(c['a'])]), np.array([-math.sin(c['a']), math.cos(c['a'])])
        for u, v0, v1, k in c['s']: q = np.array(c['c']) + n * u + d * (v0 + v1) / 2; rect(*q, c['a'], v1 - v0, c['w'], [226, 224, 216])
    if not P: return None
    P = np.array(P) - [x0, y0, 0]; return dict(p=np.round(P[:, [0, 2, 1]] * [100, 100, -100]).astype(np.int16), c=np.array(C, np.uint8), i=np.array(I, np.uint16))

# ---------------------------------------------------------------- 書き出し
def packgeo(g, O, H):
    """頂点をまとめ、整数にする"""
    q = g.out()
    if q is None: return None
    P, N, U, mm, C, I = q; U = np.stack([U[:, 0], U[:, 1]], 1)
    for ax in (0, 1):                                                          # 模様のくり返し（24 m）の中に収める
        T = U[I][:, :, ax]; sh = np.floor(T.min(1) / 24) * 24; lo = np.full(len(U), np.inf); np.minimum.at(lo, I.ravel(), np.repeat(sh, 3)); U[:, ax] -= lo
    a = np.c_[np.round((P - O) * 100), np.round(N * 127), np.clip(np.round(U * 256), -32768, 32767), mm, np.clip(np.round(C), 0, 255)].astype(np.int32); u, ix = np.unique(a, axis=0, return_inverse=True); I = ix.ravel()[I]; I = I[(I[:, 0] != I[:, 1]) & (I[:, 1] != I[:, 2]) & (I[:, 0] != I[:, 2])]
    od = np.full(len(u), -1); fl = I.ravel(); _, fi = np.unique(fl, return_index=True); se = fl[np.sort(fi)]; od[se] = np.arange(len(se)); u = u[se]; I = od[I]                       # 使う順に並べる
    return dict(p=u[:, [0, 2, 1]].astype(np.int16) * np.array([1, 1, -1], np.int16), m=u[:, 8].astype(np.uint8), n=(u[:, [3, 5, 4]] * [1, 1, -1]).astype(np.int8), u=u[:, 6:8].astype(np.int16), c=u[:, 9:13].astype(np.uint8), i=I.astype(np.uint32 if len(u) > 65535 else np.uint16))

def write(path, head, arr):
    off = 0; bufs = []; head['a'] = {}
    for k, g in arr.items():
        if g is None: continue
        for q, a in g.items():
            d = a
            if q == 'i': d = a.ravel()
            b = np.ascontiguousarray(d); head['a'][f'{k}.{q}'] = [off, int(b.size), b.dtype.str[1:]]; by = (b.T if b.ndim == 2 else b).tobytes(); bufs.append(by + b'\0' * (-len(by) % 4)); off += len(bufs[-1])
    j = json.dumps(head, separators=(',', ':')).encode(); j += b' ' * (-len(j) % 4)
    with open(path, 'wb') as f: f.write(gzip.compress(len(j).to_bytes(4, 'little') + j + b''.join(bufs), 7, mtime=0))

def cell(X, Y):
    import charts as CH, tours as TO
    cp = f'{W}/d3/ch/{X}_{Y}.pkl'
    if os.path.exists(cp): B, WL, C = pickle.load(open(cp, 'rb'))
    else:
        B, WL, C = CH.build(X, Y)
        if os.environ.get('GARDE'): os.makedirs(W + '/d3/ch', exist_ok=True); pickle.dump((B, WL, C), open(cp, 'wb'), 4)       # 直しの時だけ（1 升 45 MB）
    q = f'{W}/d3/ouv/{X}_{Y}.json'; OU = json.load(open(q)) if os.path.exists(q) else {}; sk = Sky(B, X, Y); tree = shapely.STRtree([b['poly'] for b in B])
    x0, y0 = (X - E0) // TS, (Y - N0) // TS; TL = {(int(x0) + i, int(y0) + j): (Cmd(Geo()), Cmd(Geo()), Cmd(Geo()), Geo()) for i in (0, 1) for j in (0, 1)}
    G = lambda p: (lambda k: TL.get(k) or TL[min(TL, key=lambda a: abs(a[0] - k[0]) + abs(a[1] - k[1]))])((int(p[0] // TS), int(p[1] // TS)))[:3]
    n_ = [sum(any(d[0] == 's' and d[5] > .16 for d in o['o']) for o in OU.values()), sum(any(d[0] in 'sd' and d[5] > .16 for d in o['o']) for o in OU.values())]; PS = min(.8, 1.1 * (n_[0] + 1) / (n_[1] + 8)); PAL = [o['c'] for o in OU.values() if o['q'] > .4 and 125 < np.dot(o['c'], [.3, .59, .11]) < 235] or [(214, 178, 148), (204, 186, 162), (222, 200, 172), (206, 196, 182), (190, 130, 100)]; CO = {}     # この升で測った店の割合と壁の色
    BO = {}                                                                     # 建物ごとの色: 広い面の多数決
    LU = {c['b'] for i, c in enumerate(C) if (o := OU.get(str(i))) and o['q'] >= .38 and o['m'] < .4 and c['base'] and c['len'] > 4}; VU = {c['b'] for i, c in enumerate(C) if (o := OU.get(str(i))) and any(d[0] == 's' and d[5] > .22 and d[3] - d[1] > 1.3 for d in o['o'])}      # よく写っている建物 / お店が写っている建物
    for i, c in enumerate(C):
        o = OU.get(str(i))
        if o: BO.setdefault(c['b'], []).append((c['area'] * o['q'], o['c']))
    MC = {}
    for i, c in enumerate(C):
        b = B[c['b']]; rec = b['rec']; w0 = max((WL[k] for k in c['walls']), key=lambda w: w['vis'].area, default=None)
        if w0 is not None: m_ = w0['d'] * ((w0['vis'].bounds[0] + w0['vis'].bounds[2]) / 2 if not w0['vis'].is_empty else 0) + w0['n'] * w0['c']
        ouvert = w0 is not None and not w0['vis'].is_empty and c['len'] > 3 and all(len(tree.query(sg.Point(*(m_ + w0['n'] * q)), predicate='within')) == 0 for q in (2.5, 5., 8.))
        at = rec.get('attr', {}); src = at.get('src'); o = OU.get(str(i)); c['o'] = o; c['zg'] = float(rec['zg']); c['src'] = src; c['own'] = b['own']; c['capi'] = {(574250, 6279500): 1, (574000, 6279500): 2}.get((X, Y))
        if src in ('fen',) or CH.rail(b) or not b['own']: continue
        c['hz'] = c['H'] = c['z1'] - c['zg']; c['street'] = (bool(o) or ouvert) and c['base']; c['blind'] = not c['base'] or (not o and not ouvert and rnd(X, Y, i) < .35); c['shop'] = (c['b'] in VU) if c['b'] in LU else at.get('use') == 'Commercial et services' or (at.get('use') != 'Religieux' and rnd(rec['id'], 's') < PS * .45)
        gf = 3.9 if c['H'] > 7.5 else 3.2; c['bands'] = [c['zg'] + gf + .05] + [c['zg'] + gf + 3.25 * k for k in range(1, 6)]
        if src == 'civ': mat, col = ('pierre', np.array([182, 166, 146.])) if c['H'] < 3.2 or c['zg'] > 12 else ('brique', np.array([172, 122, 98.]))
        else:
            L = BO.get(c['b']); base = o['c'] if o and c['area'] * o['q'] > 25 else max(L, key=lambda a: a[0])[1] if L else None
            if base is None: base = PAL[int(rnd(rec['id'], 'c') * len(PAL))]
            mat, col = style(base, rec['id'] if not o else (rec['id'], tuple(int(a) // 24 for a in base)), at.get('use')); k = str(rec['id']); CO[k] = max(CO.get(k, (0,)), (float(c['area']), *(int(v) for v in col)))
        if at.get('use') == 'Religieux' and src != 'civ':
            c['egl'] = True; mat, col = 'brique', np.array([178, 116, 90.]) + 8 * (rnd(rec['id'], 'eg') - .5)
        if src != 'civ' and w0 is not None and (X, Y) in ((574250, 6279500), (574000, 6279500), (574000, 6279250), (574250, 6279250)) and MO.bord(m_, w0['n']): mat, col = 'brique', np.array([170, 116, 94.]) + 8 * (rnd(rec['id'], 'pl') - .5)
        q = MO.FRONTS.get((X, Y))
        if c.get('egl') and q and np.hypot(*(m_ - q['q'])) < q['r'] and w0['n'] @ q['n'] > .8: c['egl'] = False; c['nu'] = True             # 正面は monuments.fronton
        if src != 'civ' and w0 is not None and (q_ := OE.mur(c, m_, [WL[k] for k in c['walls']], w0, rec['id'])): mat, col = q_
        if w0 is not None and not OE.boutique(m_): c['shop'] = False; c['o'] = dict(o, o=[e for e in o['o'] if e[0] != 's']) if o else o
        if mat is None: continue                                                # oeuvres.py が描く壁
        if TO.face(C[i]): mat, col, c['nu'] = 'brique', np.array([176, 112, 86.]), True          # 塔の壁: 窓や飾りは monuments.clochers
        MC.setdefault(c['b'], (mat, col)); walls(c, WL, TL, mat, col, (rec['id'], i), G, sk.wall)
    pris = {k for c in C for k in c['walls']}                                  # どのチャートにも入らない細い壁（幅 0.6 m 以下の出っぱりなど）は、同じ色でうめる
    for k, w in enumerate(WL):
        v = w['vis']
        if k in pris or v.is_empty or w['b'] not in MC or v.area < .12 or OE.petit(w, B[w['b']]['rec']['id']) or ((X, Y) == (574250, 6279500) and MO.devant(w)) or ((X, Y) == (574000, 6279500) and MO.arcade(w)): continue
        mat, col = MC[w['b']]; q = v.bounds; f = Face(w['d'], w['n'], w['c'], (q[0] + q[2]) / 2); gn, gf, gl = G(f.p([(q[0] + q[2]) / 2], q[1], 0)[0])
        for p in polys(v.simplify(.02)): V, I = earcut(p); a = sk.wall(f.p(V[:, 0], V[:, 1], 0), w['n']); [g.mur(f, V, I, M[mat], col, a) for g in ((gn, gl) if v.area > 2 else (gn,))]
    os.makedirs(W + '/d3/col', exist_ok=True); json.dump({k: v[1:] for k, v in CO.items()}, open(f'{W}/d3/col/{X}_{Y}.json', 'w'))     # 遠くの街（fond.py）用
    if (X, Y) == (574250, 6279500): MO.capitole(G, sk.wall, Face, M)               # 市庁舎の正面
    if (X, Y) == (574000, 6279500): MO.ouest(G, sk.wall, Face, M)                  # 広場の西側のアーケード
    MO.clochers(G, sk.wall, Face, M, X, Y); OE.dessine(G, sk.wall, Face, M, X, Y); SO.dessine(G, sk.wall, Face, M, X, Y)
    if (X, Y) in ((573750, 6279000), (574000, 6279000), (573750, 6278750), (574000, 6278750)): MO.pontneuf(G, sk.wall, M, X, Y)
    if (X, Y) in MO.FRONTS: MO.fronton(G, sk.wall, Face, M, X, Y)
    foot = np.zeros((1000, 1000), np.uint8)
    for b in B:
        if b['rec'].get('attr', {}).get('src') in ('civ', 'fen'): continue
        for p in polys(b['poly']): cv2.fillPoly(foot, [np.int32(((np.array(r.coords)[:, :2] - [X - E0, Y - N0]) * [4, -4] + [0, 1000]) * 16) for r in [p.exterior, *p.interiors]], 1, shift=4)
    os.makedirs(OD, exist_ok=True); rep = []
    for t, (gn, gf, gl, gr) in TL.items():
        T = fmt.tile(W + '/out/game/v2', *t) or fmt.tile(W + '/out/game/v5', *t)
        if T is None: continue
        MO.comble(T, t)
        hz = T['h']; n = hz['n']; h = fmt.undelta(hz['d'], 1).reshape(n, n) / 100.; h, nb = sol_h(T, h); foot_ = dict(m=foot, z=lambda x, y, h=h, t=t: cv2.remap(h.astype(np.float32), np.float32(x - t[0] * TS)[None], np.float32(y - t[1] * TS)[None], cv2.INTER_LINEAR)[0])
        PO.dessine(t, TS, gf, gn, gl, M)
        roofs(T, t, B, tree, gr, gn, sk); bd = bords(T, t, gn) + [(p, q, n_) for k in (fmt.undelta(k, 4) for k in T.get('kb') or []) for p, q in zip(k[:-1, :2] / 100. + [t[0] * TS, t[1] * TS], k[1:, :2] / 100. + [t[0] * TS, t[1] * TS]) if np.linalg.norm(q - p) > .01 for n_ in [np.array([-(q - p)[1], (q - p)[0]]) / np.linalg.norm(q - p)]]; O = np.array([t[0] * TS, t[1] * TS, 0.]); gm = ground_map(t, sk, foot_, bd)
        arr = dict(near=packgeo(gn.raw, O, 0), fer=packgeo(gf.raw, O, 0), far=packgeo(gl.raw, O, 0), N=gn.out(O), R=gf.out(O), L=gl.out(O), toit=packgeo(gr, O, 0), h=dict(h=(h * 100).round().astype(np.int16).ravel()))
        P = fmt.undelta(T['t']['p'], 3); lo = P[:, 2] < -150; P[lo, 2] = np.round(h[np.clip(np.round(P[lo, 1] / 100).astype(int), 0, n - 1), np.clip(np.round(P[lo, 0] / 100).astype(int), 0, n - 1)] * 100); i0, j0 = int(t[0] * TS + E0 - X) * 4, int(t[1] * TS + N0 - Y) * 4; P, I = boucher(P, fmt.unhwm(T['t']['i']), [(fmt.undelta(T['wa']['p'], 3), fmt.unhwm(T['wa']['i']))] if T.get('wa') else [], h, foot[1000 - j0 - 500:1000 - j0, i0:i0 + 500], np.array([t[0] * TS, t[1] * TS]))
        arr['sol'] = dict(p=(P[:, [0, 2, 1]] * [1, 1, -1]).astype(np.int16), i=I.astype(np.uint16))
        if T.get('wa'): P = fmt.undelta(T['wa']['p'], 3); arr['eau'] = dict(p=(P[:, [0, 2, 1]] * [1, 1, -1]).astype(np.int16), i=fmt.unhwm(T['wa']['i']).astype(np.uint16))
        P, I = SO.tabliers(t, *((PO.sol_pont(fmt.undelta(T['d']['p'], 3), t, TS), fmt.unhwm(T['d']['i'])) if T.get('d') else (None, None)))
        if P is not None: arr['dk'] = dict(p=(P[:, [0, 2, 1]] * [1, 1, -1]).astype(np.int16), i=np.reshape(I, -1).astype(np.uint16))
        kerb = [k for k in (fmt.undelta(k, 4) for k in T.get('kb') or []) if len(k) > 1]
        tr = traits(X, Y, t, dkz(arr.get('dk'), foot_['z'], t), [shapely.LineString(np.array(k).reshape(-1, 4)[:, :2] / 100 + np.array([t[0] * TS, t[1] * TS])) for k in kerb])
        if tr: arr['trait'] = tr
        if gm is not None: arr['png'] = dict(d=np.frombuffer(cv2.imencode('.png', gm, [cv2.IMWRITE_PNG_COMPRESSION, 9])[1].tobytes(), np.uint8))
        head = dict(o=[t[0] * TS, t[1] * TS], n=n, kb=SO.contours([fmt.undelta(k, 4) for k in T.get('kb') or []], t), tr=T.get('tr') or [], pr=T.get('pr') or {}, c=SO.contours([fmt.undelta(k, 2) for k in T.get('c') or []], t) + SO.barres(t), gd=[q for q in T.get('gd') or [] if not SO.libre(np.array(q[:2]) / 100 + np.array(t) * TS, np.array(q[2:4]) / 100 + np.array(t) * TS)])
        write(f'{OD}/t{t[0]}_{t[1]}.bin', head, arr); rep.append((t, nb, *(0 if arr[k] is None else len(arr[k]['i']) for k in ('near', 'toit', 'sol')), len(gn.K), len(gf.K), len(gl.K), os.path.getsize(f'{OD}/t{t[0]}_{t[1]}.bin') // 1024))
    return (X, Y), rep

def job(a):
    try: return cell(*a)
    except Exception: import traceback; return 'ERREUR', a, traceback.format_exc()[-600:]
if __name__ == '__main__':
    from multiprocessing import Pool
    with Pool(int(sys.argv[1])) as p:
        for r in p.imap_unordered(job, [tuple(map(int, a.split(','))) for a in sys.argv[2:]]): print(r, flush=True)
