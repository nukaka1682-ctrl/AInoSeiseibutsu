"""電柱と空中の電線を、升の小物に足す（pack.py が呼ぶ）。もとは fils.py の $OUT/net/wire/X_Y.json。
足す物: np = 電柱 [x, y, z, 高さ, 形 0 コンクリート 1 木 2 金属, 線の向き（度、東から左回り）, 太さ, r, g, b]、iso = がいし [x, y, z]（どちらも L93 と標高）、wire = 電線と腕木（太さ mm。100 を足した物は黒い太い線）
ひとつの柱を 2 度立てないため、電柱のすぐそばの細い柱（mast）は消し、電柱に付いた街灯は、柱なしの腕だけ（形 17）にする
升のさかいをまたぐ線は両方の升の結果にあるので、たしかな方の 1 組だけを使う"""
import os, sys, json, math, numpy as np
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import *
_C = {}
unit = lambda v: v / max(float(np.hypot(*v)), 1e-9)

def read(X, Y):
    k = (X, Y)
    if k not in _C:
        f = f'{OUT}/net/wire/{X}_{Y}.json'; _C[k] = json.load(open(f)) if os.path.exists(f) else dict(n=[], w=[])
        if len(_C) > 60: _C.pop(next(iter(_C)))
    return _C[k]

def kind(n):
    """柱の材料: コンクリート / 木 / 金属。木か金属かは、幹の色（赤み）でも決める"""
    b, w, m = n['p'][:3]
    if b >= max(w, m): return 0
    c = n.get('col'); red = c[0] / max(c[2], 1e-3) if c else 1.; return 1 if w * (1.8 if red > 1.55 else .7 if red < 1.25 else 1.) > m else 2

BASE = (np.array([.165, .150, .124]), np.array([.120, .092, .068]), np.array([.225, .235, .240]))   # 街の写真で、となりの壁の明るさとくらべて決めた反射の強さ
def colour(n, k):
    """柱の色（sRGB）: 材料のふつうの色に、写真で見た色みを半分まぜる"""
    b = BASE[k]; c = n.get('col'); h = math.sin(n['x'] * 12.9898 + n['y'] * 78.233) * 43758.5453; h -= math.floor(h)
    if c and min(c) > .004: c = np.array(c); t = np.clip(c / c.mean() / (b / b.mean()), .8, 1.25); b = b * t ** .5
    b = b * (.86 + .28 * h); return [int(round(255 * float(v) ** (1 / 2.2))) for v in np.clip(b, 0, 1)]

def scene(X, Y, m=1):
    """升のまわりの柱と線を 1 つにまとめる → (柱, 柱と柱の間の組 [(a, b, [[直径, A, B, たるみ], …])], 引きこみ [(a, [直径, A, B, たるみ])])"""
    P, at, S, D = [], {}, {}, []; Q = [(X + 250 * i, Y + 250 * j) for i in range(-m, m + 1) for j in range(-m, m + 1)]
    def find(n):
        for q, p in enumerate(P):
            if abs(p['x'] - n['x']) < .5 and abs(p['y'] - n['y']) < .5: return q
    for c in Q:
        for i, n in enumerate(read(*c)['n']):
            if n['in']: at[(*c, i)] = len(P); P.append(dict(n))
    for c in Q:
        J = read(*c)
        for i, n in enumerate(J['n']):
            if (*c, i) not in at:
                q = find(n)
                if q is None: q = len(P); P.append(dict(n))
                at[(*c, i)] = q
        G = {}
        for k, a, b, d, q, A, B, s in J['w']:
            a = at[(*c, a)]
            if k == 'd': D.append((a, [d, np.float64(A), np.float64(B), s])); continue
            b = at[(*c, b)]; w = [d, np.float64(A), np.float64(B), s] if a < b else [d, np.float64(B), np.float64(A), s]; G.setdefault((min(a, b), max(a, b)), []).append((q, w))
        for k, W in G.items():
            v = sum(q for q, w in W)
            if k not in S or v > S[k][0]: S[k] = (v, [w for q, w in W])
    return P, [(a, b, W) for (a, b), (v, W) in S.items()], D

def build(X, Y):
    """→ (電柱の一覧, がいし, 線) を、升の中と近くの物だけ"""
    P, S, D = scene(X, Y); near = lambda p: X - 70 < p['x'] + E0 < X + 320 and Y - 70 < p['y'] + N0 < Y + 320; np_, iso, W = [], [], []; E = {}
    for g, (a, b, L) in enumerate(S):
        for w in L: E.setdefault(a, {}).setdefault(g, []).append((w, 1)); E.setdefault(b, {}).setdefault(g, []).append((w, 2))
    way = lambda g, a: unit(np.array([P[S[g][1] if S[g][0] == a else S[g][0]][k] - P[a][k] for k in 'xy']))
    for a, G in E.items():                                                                     # 柱を通りぬける線は、両がわの端を同じ点にそろえる
        K = sorted(G); done = set()
        for i, g in enumerate(K):
            for h in K[i + 1:]:
                if g in done or h in done or float(way(g, a) @ way(h, a)) > -.72: continue
                done |= {g, h}; free = list(G[h])
                for w, e in sorted(G[g], key=lambda v: -v[0][v[1]][2]):
                    q = [(abs(v[f][2] - w[e][2]) + .4 * math.hypot(*(v[f] - w[e])[:2]), i_) for i_, (v, f) in enumerate(free)]
                    if q and min(q)[0] < .45: v, f = free.pop(min(q)[1]); c = (v[f] + w[e]) / 2; v[f] = c.copy(); w[e] = c.copy()
    rad = lambda d, few: (lambda r: 100 + round(r, 1) if r > 7 else round(r, 1))(min(22., max(3.4, .5 * d)) if d else (4.5 if few else 9.))
    def cable(w, many):
        d, A, B, s = w; n = max(6, min(13, int(np.linalg.norm(B - A) / 3.2) + 3)); u = np.linspace(0, 1, n)[:, None]; Q = A + (B - A) * u; Q[:, 2] -= 4 * s * (u * (1 - u))[:, 0]; W.append([rad(d, many), *[[round(float(v), 3) for v in q] for q in Q]])
    rod = lambda a, b, r: W.append([r, [round(float(v), 3) for v in a], [round(float(v), 3) for v in b]])
    for i, p in enumerate(P):
        if not near(p): continue
        G = E.get(i, {}); k = kind(p); xy = np.array([p['x'], p['y']]); top = p['z'] + p['h']; dr = [math.atan2(*way(g, i)[::-1]) for g in G] or [math.radians(90 - d) for d in p.get('dir', [])] or [math.atan2(*(w[2] - w[1])[1::-1]) + math.pi / 2 for a, w in D if a == i][:1]
        th = .5 * math.atan2(sum(math.sin(2 * v) for v in dr), sum(math.cos(2 * v) for v in dr)) if dr else 0.; hw = lambda z: (.075 + .008 * max(0, top - z)) if k == 0 else .06; ends = []
        if X <= p['x'] + E0 < X + 250 and Y <= p['y'] + N0 < Y + 250: np_.append([p['x'] + E0, p['y'] + N0, p['z'] + H0, p['h'], k, round(math.degrees(th)) % 180, p['w'], *colour(p, k)])
        for g, L in G.items():
            Z = [w[e] for w, e in L]; bare = len(L) >= 2 and np.median([w[0] or 9 for w, e in L]) < 15
            for (w, e), z in zip(L, Z):
                if not any(np.linalg.norm(z - q) < .06 for q, *_ in ends): ends.append((z, bare and k < 2, g))
        bars = []                                                                              # 柱からはなれて縦に並ぶ線: 腕金（縦の棒と、柱へ渡す 2 本と、ななめの支え）
        for z, b, g in ends:
            o = z[:2] - xy
            if np.hypot(*o) > .34 and np.hypot(*o) < 1.9:
                q = next((v for v in bars if np.hypot(*(v[0] - z[:2])) < .30), None)
                if q is None: bars.append([z[:2].copy(), [z[2]]])
                else: q[1].append(z[2])
        for c, z in bars:
            lo, hi = min(z) - .14, max(z) + .16; o = unit(c - xy); s = lambda h: np.r_[xy + o * hw(h), h]; hi_, lo_ = min(hi, top - .06), min(lo, top - .30)
            if len(z) > 1: rod([*c, lo], [*c, hi], 26.); rod(s(hi_), [*c, hi], 26.); rod(s(lo_), [*c, lo], 26.); rod(s(lo_ - .95), [*c, lo], 20.)
            else: rod(s(min(z[0], top - .05)), [*c, z[0]], 24.); rod(s(min(z[0], top - .05) - .55), [*(xy + (c - xy) * .8), z[0]], 14.)
        for z, b, g in ends:
            o = z[:2] - xy; r = float(np.hypot(*o)); q = next((v for v in bars if np.hypot(*(v[0] - z[:2])) < .30), None); h = min(z[2], top - .04)
            if q is not None:
                if np.hypot(*(z[:2] - q[0])) > .05: rod([*q[0], z[2]], z, 13.)
            elif hw(h) < r <= .34: rod([*(xy + o / r * hw(h)), h], z, 13.)
            if b and X <= z[0] + E0 < X + 250 and Y <= z[1] + N0 < Y + 250: iso.append([z[0] + E0, z[1] + N0, z[2] + H0])
    for a, b, L in S:
        if near(P[a]) or near(P[b]): [cable(w, len(L) > 2) for w in L]
    for a, w in D:
        if near(P[a]): cable(w, False)
    return np_, iso, W

def apply(X, Y, J):
    """升の小物 J（props.py の出力）に電柱と電線を足す"""
    if not os.path.exists(f'{OUT}/net/wire/{X}_{Y}.json'): return J
    if ('b', X, Y) not in _C: _C[('b', X, Y)] = build(X, Y)
    N, I, W = _C[('b', X, Y)]; J = dict(J); J['np'], J['iso'], J['wire'] = N, I, list(J.get('wire', [])) + W; A = np.array([n[:2] for n in N]).reshape(-1, 2); h = [n[3] for n in N]
    def by(x, y, r):
        if not len(A): return None
        d = np.hypot(*(A - (x, y)).T); i = int(d.argmin()); return i if d[i] < r else None
    J['mast'] = [m for m in J.get('mast', []) if m[3] < 3.4 or by(m[0], m[1], 1.0) is None]; J['post'] = [m for m in J['post'] if by(m[0], m[1], .42) is None]; L = []
    for l in J['lamp']:
        i = by(l[0], l[1], 1.05); l = list(l)
        if i is not None and l[6] not in (1, 5): l[0], l[1] = N[i][:2]; l[3] = min(l[3], h[i] - .15); l[6] = 17
        L.append(l)
    J['lamp'] = L; return J
