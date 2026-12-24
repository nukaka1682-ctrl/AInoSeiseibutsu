"""ガロンヌ川の 3 本の大きな橋（サン＝ピエール橋・カタラン橋・サン＝ミシェル橋）の、桁・アーチ・橋脚・欄干。
寸法は、LiDAR の点（床の高さとはば、橋脚の塔、桁の下の弦）と、本物の写真・資料から読み取った。座標は原点からの m、高さは H0 から。
t = 橋の長さ方向（a から）、w = 横（左が +）、z = 高さ。面は civil.sides と同じ形: (V (4,3) 外から見て左まわり, 横, 高さ, 種類)"""
import math, numpy as np, shapely.geometry as sg
from common import *

def code(r, g, b):
    """色つきの壁（pack.code555 と同じ）。r > 1.62 b なら、れんがの目地が付く"""
    q = [int(np.clip(round(v / 255 * 31), 0, 31)) for v in (r, g, b)]; return -1 - (q[0] << 10 | q[1] << 5 | q[2])
def bars(r, g, b, t=1):
    """色つきの柵。t: 1 たての棒 2 横の管 3 鉄の飾り（mats.js の 112・113・114）。高さは上から測る"""
    if t == 3: q = [int(np.clip(round(v / 255 * 7), 0, 7)) for v in (r, g, b)]; return 1000 + (q[0] << 6 | q[1] << 3 | q[2])
    q = [int(np.clip(round(v / 255 * 15), 0, 15)) for v in (r, g, b)]; q[1] = max(q[1], 1); return 18400 + t * 4096 + (q[0] << 8 | q[1] << 4 | q[2])

# 床の断面 [(w, 中心線からの高さ)…]（同じ w が 2 つ続く所は段）、街灯 [t…]（LiDAR と市の街灯データが一致）
T = {
    'PONT SAINT-PIERRE': dict(a=(-486.8, 233.4), b=(-348.2, 485.2), t0=48., t1=286., W=6.55, prof=[(-6.6, .62), (-4.42, .59), (-4.42, -.09), (0, 0), (4.55, .06), (4.55, .77), (6.65, .81)],
                              lamp=[48.0, 64.6, 78.6, 91.4, 105.4, 119.5, 133.5, 146.4, 160.4, 174.4, 188.5, 201.4, 215.3, 229.5, 243.6, 256.3, 270.4, 286.8]),
    'PONT DES CATALANS': dict(a=(-947.8, 622.71), b=(-964.66, 384.07), t0=-30., t1=280., W=11.45, prof=[(-11.5, .17), (-10.9, .17), (-10.9, .02), (-9.62, .01), (-9.62, .13), (-9., .13), (-9., -.03), (-7.5, -.06), (-6.45, 0), (-6.45, -.155), (0, 0), (6.32, -.165), (6.32, -.02), (7., 0), (7.5, -.06), (8.88, -.04), (8.88, .12), (9.6, .12), (9.6, 0), (10.85, 0), (10.85, .18), (11.5, .18)],
                              lamp=[13.6, 33.1, 57.5, 78.8, 105.1, 130.3, 157., 180.7, 203.5, 222.2]),
    'PONT SAINT-MICHEL': dict(a=(-399.88, -679.35), b=(-42.68, -728.75), t0=-30., t1=380., W=13.35, prof=[(-13.5, 0), (-12.5, -.03), (-9.6, -.04), (-9.6, -.21), (-6., -.16), (-6., 0), (2.95, 0), (2.95, -.14), (6.65, -.19), (6.65, -.03), (7.2, -.08), (10, -.07), (13.5, -.02)],
                              lamp=[82.6, 115.2, 147.9, 180.4, 213.1, 245.9, 278.3, 311., 343.6])}
for q in T.values(): a, b = np.array(q['a']), np.array(q['b']); q['L'] = float(np.hypot(*(b - a))); q['o'] = a; q['d'] = (b - a) / q['L']; q['n'] = np.array([-q['d'][1], q['d'][0]]); q['prof'] = np.array(q['prof'], float)

def of(b):
    """この橋（civil.all_bridges の 1 つ）の項目。なければ None"""
    q = T.get(b['name'] or '')
    if q is None: return None
    c = np.array(b['c']) - [E0, N0] - q['o']; t, w = c @ q['d'], c @ q['n']; return q if 0 < t < q['L'] and abs(w) < 8 else None
def mine(q, p):
    """橋のふちの点 p を、ここで描くか"""
    t = (np.asarray(p) - q['o']) @ q['d']; return q['t0'] < t < q['t1']

def line(q, b):
    """中心線の床の高さ → t の列, 高さ（6 m でならす）"""
    if 'z' not in q:
        import civil as CV
        t = np.arange(0, q['L'] + .1, 2.); Z = np.stack([CV._bil(b, *(q['o'] + q['d'] * t[:, None] + q['n'] * w).T) for w in (-.7, 0., .7)]); z = np.nanmedian(Z, 0); ok = np.isfinite(z); z = np.interp(t, t[ok], z[ok]); q['z'] = t, np.convolve(np.pad(z, 3, mode='edge'), np.ones(7) / 7, 'valid')
    return q['z']

def rect(q, t0, t1, w0, w1): return sg.Polygon([q['o'] + q['d'] * t + q['n'] * w for t, w in ((t0, w0), (t1, w0), (t1, w1), (t0, w1))])
def deck(b, g, bx):
    """床の面を、測った断面で描く → ([(V, I)], 残りの床の形)。g = 橋の形（原点から）"""
    import civil as CV
    q = of(b)
    if q is None: return [], g
    c = np.array(g.exterior.coords); t = (c - q['o']) @ q['d']; t0, t1 = max(q['t0'], t.min()), min(q['t1'], t.max()); P = q['prof']; R = []; T_, Z = line(q, b)
    for (w0, z0), (w1, z1) in zip(P[:-1], P[1:]):
        w0, w1 = max(w0, -q['W'] + .03), min(w1, q['W'] - .03)
        if w1 - w0 < .02: continue
        for V, I in CV.grid_cut(rect(q, t0, t1, w0, w1), bx, 6.25): v = (V - q['o']) @ q['d']; w = (V - q['o']) @ q['n']; R.append((np.c_[V, np.interp(v, T_, Z) + z0 + (z1 - z0) * np.clip((w - w0) / (w1 - w0), 0, 1) + .015], I))
    return R, g.difference(rect(q, t0 - .3, t1 + .3, -20, 20))

def kerbs(s, t0, t1, k):
    """床の断面の段（縁石、高い歩道のへり）の、立った面"""
    P = s.q['prof']; t = np.arange(t0, t1 + 5.9, 6.); t = np.clip(t, t0, t1)
    for (w0, z0), (w1, z1) in zip(P[:-1], P[1:]):
        if w1 - w0 > 1e-6: continue
        lo, hi = min(z0, z1), max(z0, z1)
        for a, b in zip(t[:-1], t[1:]):
            if b - a > .01: s.quad((a, w0, s.zd(a) + lo - .02), (b, w0, s.zd(b) + lo - .02), (b, w0, s.zd(b) + hi + .02), (a, w0, s.zd(a) + hi + .02), (0, 1 if z0 > z1 else -1, 0), k, [a, b])

def props(X, Y, o):
    """props.py の結果の、橋の上の街灯を、測った位置と本物の形にする（14 サン＝ピエール橋の 3 灯、15 カタラン橋の 3 灯、13 トラムの柱）"""
    import civil as CV
    global _B
    if _B is None: _B = [(n, q, b) for b in CV.all_bridges() for n, q in T.items() if of(b) is q]
    for n, q, b in _B:
        if not rect(q, -20, q['L'] + 20, -20, 20).intersects(sg.box(X - E0, Y - N0, X - E0 + 250, Y - N0 + 250)): continue
        ty = {'PONT SAINT-PIERRE': 14, 'PONT DES CATALANS': 15, 'PONT SAINT-MICHEL': 13}[n]; T_, Z = line(q, b); L = q['lamp']
        def on(x, y, m=.8): v = np.array([x - E0, y - N0]) - q['o']; return L[0] - 9 < v @ q['d'] < L[-1] + 9 and abs(v @ q['n']) < q['W'] + m
        for k, i in (('lamp', 0), ('mast', 0), ('post', 0)): o[k] = [p for p in o.get(k, []) if not on(p[0], p[1])]
        for t in L:
            for w in {14: (-6.55, 6.72), 15: (-9.32, 9.28), 13: (-1.35,)}[ty]:
                p = q['o'] + q['d'] * t + q['n'] * w
                if not (X - E0 <= p[0] < X - E0 + 250 and Y - N0 <= p[1] < Y - N0 + 250): continue
                z = float(np.interp(t, T_, Z)); z += {14: 1.74 if w < 0 else 1.92, 15: .12, 13: 0.}[ty]; h = {14: 3.85, 15: 6.8, 13: 12.}[ty]; e = q['n'] if ty == 13 else q['d']
                o['lamp'].append([round(float(p[0]) + E0, 2), round(float(p[1]) + N0, 2), round(z + H0, 2), h, round(.3 * float(e[0]), 2), round(.3 * float(e[1]), 2), ty, 0, {14: 6, 15: 1, 13: 7}[ty]])
    return o

class Kit:
    def __init__(s, q, b, bx):
        s.q, s.bx, s.R, s.GD = q, bx, [], []; s.t, s.z = line(q, b)
    def zd(s, t): return np.interp(t, s.t, s.z)
    def zt(s, t, w):
        """床の高さ（歩道などの段も入れる）"""
        p = s.q['prof']; return s.zd(t) + float(np.interp(w, p[:, 0] + np.r_[0, np.diff(p[:, 0]) == 0] * 1e-6, p[:, 1]))
    def P(s, t, w, z): return np.array([*(s.q['o'] + s.q['d'] * t + s.q['n'] * w), z])
    def ins(s, V): m = np.mean(V, 0); return s.bx[0] <= m[0] < s.bx[2] and s.bx[1] <= m[1] < s.bx[3]
    def quad(s, a, b, c, d, N, k, u=None, h=None):
        """四角い面。a→b が横、a→d が上。N = 外の向き（橋の t, w, z で）"""
        a, b, c, d = (s.P(*v) for v in (a, b, c, d)); V = np.array([a, b, c, d])
        if not s.ins(V): return
        u = u or [0., float(np.linalg.norm(b - a))]; h = h or [0., float(np.linalg.norm(d - a))]; q = s.q; M = np.array([*(q['d'] * N[0] + q['n'] * N[1]), N[2]])
        if np.cross(c - a, d - b) @ M < 0: V = V[[1, 0, 3, 2]]; u = u[::-1]
        s.R.append((V, u, h, k))
    def box(s, t0, t1, w0, w1, z0, z1, k, sides='tTwWzZ'):
        """箱。z0・z1 は数か、(t0 での高さ, t1 での高さ)"""
        a0, a1 = np.broadcast_to(z0, 2); b0, b1 = np.broadcast_to(z1, 2)
        if 'w' in sides: s.quad((t0, w0, a0), (t1, w0, a1), (t1, w0, b1), (t0, w0, b0), (0, -1, 0), k, [t0, t1])
        if 'W' in sides: s.quad((t0, w1, a0), (t1, w1, a1), (t1, w1, b1), (t0, w1, b0), (0, 1, 0), k, [t0, t1])
        if 't' in sides: s.quad((t0, w0, a0), (t0, w1, a0), (t0, w1, b0), (t0, w0, b0), (-1, 0, 0), k)
        if 'T' in sides: s.quad((t1, w0, a1), (t1, w1, a1), (t1, w1, b1), (t1, w0, b1), (1, 0, 0), k)
        if 'z' in sides: s.quad((t0, w0, a0), (t1, w0, a1), (t1, w1, a1), (t0, w1, a0), (0, 0, -1), k)
        if 'Z' in sides: s.quad((t0, w0, b0), (t1, w0, b1), (t1, w1, b1), (t0, w1, b0), (0, 0, 1), k)
    def bar(s, t0, z0, t1, z1, w0, w1, h, k):
        """橋に沿う縦の面の中の、ななめの材: (t0,z0)→(t1,z1)、面の外向きのはば w0〜w1、太さ h"""
        e = np.array([t1 - t0, z1 - z0]); l = np.hypot(*e); e = e / l; r = np.array([-e[1], e[0]]) * h / 2; a, b, c, d = (t0 - r[0], z0 - r[1]), (t1 - r[0], z1 - r[1]), (t1 + r[0], z1 + r[1]), (t0 + r[0], z0 + r[1])
        for w, o in ((w0, -1), (w1, 1)): s.quad((a[0], w, a[1]), (b[0], w, b[1]), (c[0], w, c[1]), (d[0], w, d[1]), (0, o, 0), k)
        for p, q, o in ((a, b, -1), (d, c, 1)): s.quad((p[0], w0, p[1]), (q[0], w0, q[1]), (q[0], w1, q[1]), (p[0], w1, p[1]), (r[0] * o, 0, r[1] * o), k)
    def prism(s, f0, z0, f1, z1, k, cap=None):
        """多角形の柱（下 f0・上 f1: [(t, w)…] 左まわり）"""
        f0, f1 = np.asarray(f0, float), np.asarray(f1, float); c = f0.mean(0); n = len(f0); u = 0.
        for i in range(n):
            j = (i + 1) % n; e = f0[j] - f0[i]; l = float(np.hypot(*e)); N = np.array([e[1], -e[0]]) / max(l, 1e-6); N = N if N @ ((f0[i] + f0[j]) / 2 - c) > 0 else -N; s.quad((*f0[i], z0), (*f0[j], z0), (*f1[j], z1), (*f1[i], z1), (*N, .05), k, [u, u + l], [z0, z1]); u += l
        if cap is not None:
            for i in range(0, n - 2, 2): s.quad((*f1[0], z1), (*f1[i + 1], z1), (*f1[i + 2], z1), (*f1[(i + 3) % n], z1), (0, 0, 1), cap)
    def edge(s, t0, t1, w, z0, z1, k, rail, hr=1.05, up=.12, step=4.):
        """床のふちの帯と、その上の欄干・落ちないための線"""
        n = max(1, int(math.ceil((t1 - t0) / step))); t = np.linspace(t0, t1, n + 1); o = np.sign(w)
        for a, b in zip(t[:-1], t[1:]):
            za, zb = s.zt(a, w), s.zt(b, w)
            s.quad((a, w, za + z0), (b, w, zb + z0), (b, w, zb + z1), (a, w, za + z1), (0, o, 0), k, [a, b]); s.quad((a, w, za + z1), (b, w, zb + z1), (b, w - o * .4, zb + z1), (a, w - o * .4, za + z1), (0, 0, 1), k, [a, b]); s.quad((a, w - o * .4, za - .05), (b, w - o * .4, zb - .05), (b, w - o * .4, zb + z1), (a, w - o * .4, za + z1), (0, -o, 0), k, [a, b])
            if rail is not None: v = w - o * .18; s.quad((a, v, za + up), (b, v, zb + up), (b, v, zb + up + hr), (a, v, za + up + hr), (0, o, 0), rail, [a, b], [hr, 0.])
            p, q = s.P(a, w - o * .2, za), s.P(b, w - o * .2, zb); m = (p + q) / 2
            if s.bx[0] <= m[0] < s.bx[2] and s.bx[1] <= m[1] < s.bx[3]: s.GD.append((p[0], p[1], q[0], q[1], float(m[2])))

def pierre(s):
    """サン＝ピエール橋（1987）: 弓形の下弦をもつ、うす青緑の鉄のトラス。れんがの土台に、床より高い塔が 2 本ずつ。歩道は車道より 0.7 m 高く、柵が内と外にある"""
    st, st2, tw, tw2, br, dk = code(150, 176, 174), code(120, 146, 146), code(170, 142, 112), code(150, 126, 100), code(140, 88, 66), code(168, 160, 138); rail = bars(84, 166, 148); PI = [85., 140., 195., 250.]; D = lambda t: np.interp(np.min([np.abs(t - p) for p in PI], axis=0), [0, 1.6, 3, 5, 8, 11, 14, 18, 22, 27.5, 37], [3.4, 3.3, 3.05, 2.65, 2.2, 1.9, 1.62, 1.32, 1.16, 1.08, 1.04]); zl = lambda t: s.zd(t) - D(t) - .16; t0, t1 = 48., 285.6; cc = code(160, 152, 136)
    for w in (-6.55, 6.55): s.edge(t0, t1, w, -.42, .12, code(196, 188, 168), rail, 1., .1)
    kerbs(s, t0, t1, cc); t = np.linspace(t0, t1, 61)
    for a, b in zip(t[:-1], t[1:]):                                                                # 車道と歩道の間の柵
        for w, o in ((-4.52, 1), (4.65, -1)): za, zb = s.zt(a, w), s.zt(b, w); s.quad((a, w, za + .03), (b, w, zb + .03), (b, w, zb + 1.02), (a, w, za + 1.02), (0, o, 0), rail, [a, b], [1., 0.])
        for w in (-4.38, 4.5): p, q = s.P(a, w, s.zd(a)), s.P(b, w, s.zd(b)); m = (p + q) / 2; s.bx[0] <= m[0] < s.bx[2] and s.bx[1] <= m[1] < s.bx[3] and s.GD.append((p[0], p[1], q[0], q[1], float(m[2])))
    n = 70; t = np.linspace(t0 + .3, t1 - .3, n + 1); up = lambda t, w: s.zt(t, 6. * np.sign(w)) - .42
    for a, b in zip(t[:-1], t[1:]):
        m = (a + b) / 2; s.box(a, b, -5.76, 5.76, (s.zd(a) - .42, s.zd(b) - .42), (s.zd(a), s.zd(b)), dk, 'z')
        for w0, w1 in ((-6.2, -5.75), (5.75, 6.2)):
            s.box(a, b, w0, w1, (up(a, w0) - .4, up(b, w0) - .4), (up(a, w0), up(b, w0)), st, 'wWz'); s.box(a, b, w0 - .03, w1 + .03, (zl(a) - .19, zl(b) - .19), (zl(a) + .19, zl(b) + .19), st, 'wWzZ')
            for p, q in ((a, m), (b, m)): s.bar(p, zl(p) + .1, q, up(q, w0) - .3, w0 + .08, w1 - .08, .26, st)
        for o in (-1, 1): v0, v1 = sorted((o * 6.2, o * 6.5)); s.box(a, b, v0, v1, (up(a, o) + .02, up(b, o) + .02), (0, 0), dk, 'z')
    for i in range(0, n, 2): s.box(t[i] - .14, t[i] + .14, -5.8, 5.8, s.zd(t[i]) - 1.05, s.zd(t[i]) - .42, st2, 'tTz')
    for v in s.q['lamp'][:-1]:                                                                     # 街灯の台: らんかんの間の、青緑の箱
        for w in (-6.62, 6.75): z = s.zt(v, w * .98); s.box(v - .46, v + .46, w - .26, w + .26, z - .95, z + 1.02, code(112, 158, 148), 'tTwW'); s.box(v - .52, v + .52, w - .32, w + .32, z + 1.02, z + 1.13, code(140, 180, 170), 'tTwWzZ')
    for p in PI:
        hi = 17.3 if 100 < p < 230 else 16.25; sh = float(s.zd(p)) - 3.4
        f = lambda a, w, tip: [(p - a, -w), (p, -w - tip), (p + a, -w), (p + a, w), (p, w + tip), (p - a, w)]
        s.prism(f(2.05, 9.1, 1.75), -.5, f(1.9, 9., 1.7), 5.55, br); s.prism(f(1.98, 9.05, 1.72), 5.3, f(1.98, 9.05, 1.72), 5.62, 105, 105)
        for o in (-1, 1):                                                                          # 端の切り石と、塔
            for a in (-1, 1): s.quad((p + a * 2.07, o * 8.4, -.5), (p + a * 2.07, o * 9.13, -.5), (p + a * 1.93, o * 9.03, 5.3), (p + a * 1.93, o * 8.3, 5.3), (a, 0, 0), 105); s.quad((p + a * 2.07, o * 9.13, -.5), (p + a * .9, o * 10.17, -.5), (p + a * .85, o * 10.02, 5.3), (p + a * 1.93, o * 9.03, 5.3), (a, o, 0), 105)
            e = [(p - 1.62, o * 6.3), (p + 1.62, o * 6.3), (p + 1.62, o * 9.5), (p - 1.62, o * 9.5)]; g = [(p - 1.55, o * 6.4), (p + 1.55, o * 6.4), (p + 1.55, o * 8.62), (p - 1.55, o * 8.62)]; s.prism(e, 5.6, g, 7.4, tw); s.prism(g, 7.4, g, sh, tw, tw2)
            for v in (-1, 1): s.quad((p + v * .42, o * 8.66, 7.6), (p + v * .30, o * 8.66, 7.6), (p + v * .30, o * 8.66, sh - .3), (p + v * .42, o * 8.66, sh - .3), (0, o, 0), tw2)
            c = [(p - 1.1, o * 6.62), (p + 1.1, o * 6.62), (p + 1.1, o * 8.12), (p - 1.1, o * 8.12)]; s.prism(c, sh, c, hi, tw, tw2)
        for a in (-1, 1): s.quad((p + a * 1.7, -6.3, 5.6), (p + a * 1.7, 6.3, 5.6), (p + a * .2, 6.3, 6.5), (p + a * .2, -6.3, 6.5), (a, 0, .6), tw2)
    for t_, a in ((t0, 1), (t1, -1)): s.quad((t_, -6.5, 1.5), (t_, 6.5, 1.5), (t_, 6.5, s.zd(t_) + .3), (t_, -6.5, s.zd(t_) + .3), (a, 0, 0), code(160, 104, 78))

def catalans(s):
    """カタラン橋（ポール・セジュルネ、1908）: 間をあけて並ぶ 2 列の石のアーチ 5 連。橋脚の上に、貝の形の抜き穴。床は張り出しのうで木で受ける"""
    ST, BR, W0, W1, ZS, HP = 105, code(156, 116, 90), 5., 8.25, 2., 2.95; PI = [43.45, 91.35, 143.25, 191.15]; E_ = [2.0, *PI, 232.6]; A = []; zt = lambda t: s.zd(t) - 1.75; fm = math.asin(.97)
    for i in range(5):
        a = E_[i] + (HP if i else 0); b = E_[i + 1] - (HP if i < 4 else 0); c, h = (a + b) / 2, (b - a) / 2; zc = float(s.zd(c)) - 3.7; q = np.linspace(-fm, fm, 27); ra, rb = h / .97, (zc - ZS) / (1 - math.cos(fm)); x, z = c + ra * np.sin(q), zc - rb * (1 - np.cos(q)); N = np.c_[np.sin(q) / ra, np.cos(q) / rb]; N /= np.hypot(*N.T)[:, None]; th = 1.45 + .85 * (q / fm) ** 2; A.append((x, z, x + N[:, 0] * th, z + N[:, 1] * th, c, zc, np.r_[0, np.cumsum(np.hypot(np.diff(x), np.diff(z)))], th))
    ext = lambda t: next((float(np.interp(t, a[2], a[3])) for a in A if a[2][0] <= t <= a[2][-1]), ZS + .9); eye = lambda t, p: ZS + 5. + 2.75 * math.sqrt(max(0., 1 - ((t - p) / 5.1) ** 2))
    cut = sorted({-9., *np.linspace(-9, 2, 5), *np.linspace(232.6, 246, 5), *[float(v) for a in A for v in a[2][1:-1]], *[p + 5.1 * math.sin(v) for p in PI for v in np.linspace(-math.pi / 2, math.pi / 2, 13)]})
    for o in (-1, 1):
        for w, d in ((o * W1, o), (o * W0, -o)):
            for x, z, X, Z, c, zc, L, th in A:                                                     # アーチの石の輪
                for i in range(len(x) - 1): s.quad((x[i], w, z[i]), (X[i], w, Z[i]), (X[i + 1], w, Z[i + 1]), (x[i + 1], w, z[i + 1]), (0, d, 0), ST, [0., float(th[i])], [float(L[i]), float(L[i + 1])])
            for a, b in zip(cut[:-1], cut[1:]):                                                    # 輪の上のれんがの壁
                if b - a < .01: continue
                m = (a + b) / 2; p = min(PI, key=lambda p: abs(m - p)); en = 2. < m < 232.6; lo = (lambda t: eye(t, p)) if abs(m - p) < 5.1 else ext if en else (lambda t: -4.2); k = BR if en else ST
                if not en: s.quad((a, w, -4.2), (b, w, -4.2), (b, w, zt(b)), (a, w, zt(a)), (0, d, 0), ST, [a, b], [-4.2, float(zt(a))]); continue
                za, zb = lo(a), lo(b); s.quad((a, w, za), (b, w, zb), (b, w, zt(b) - .4), (a, w, zt(a) - .4), (0, d, 0), k, [a, b], [za, float(zt(a)) - .4]); s.quad((a, w + d * .1, zt(a) - .4), (b, w + d * .1, zt(b) - .4), (b, w + d * .1, zt(b)), (a, w + d * .1, zt(a)), (0, d, 0), ST, [a, b], [0., .4])
                if abs(m - p) < 5.1: s.quad((a, w + d * .06, za), (b, w + d * .06, zb), (b, w + d * .06, zb + .75), (a, w + d * .06, za + .75), (0, d, 0), ST, [a, b], [0., .75])
            for p in PI: X0, X1 = max(a[2][-1] for a in A if a[4] < p), min(a[2][0] for a in A if a[4] > p); s.quad((p - HP, w, ZS), (p + HP, w, ZS), (X1, w, ZS + .95), (X0, w, ZS + .95), (0, d, 0), ST)
        w0, w1 = sorted((o * W0, o * W1))
        for x, z, X, Z, c, zc, L, th in A:                                                         # 天井（内がわの石）と、かなめ石
            for i in range(len(x) - 1): s.quad((x[i], w0, z[i]), (x[i], w1, z[i]), (x[i + 1], w1, z[i + 1]), (x[i + 1], w0, z[i + 1]), (c - (x[i] + x[i + 1]) / 2, 0, -12.), ST, [w0, w1], [float(L[i]), float(L[i + 1])])
            s.box(c - .42, c + .42, *sorted((o * (W1 - .05), o * (W1 + .32))), zc - .25, zc + 2.0, ST, 'tTwWz')
        for p in PI:                                                                               # 抜き穴の中: 天井はれんが、下は両がわのアーチの背
            v = p + 5.1 * np.sin(np.linspace(-math.pi / 2, math.pi / 2, 13))
            for a, b in zip(v[:-1], v[1:]): s.quad((a, w0, eye(a, p)), (a, w1, eye(a, p)), (b, w1, eye(b, p)), (b, w0, eye(b, p)), (p - (a + b) / 2, 0, -6.), BR, [w0, w1], [a, b])
            for a in (-1, 1): e = ext(p + a * 5.1); s.quad((p + a * 5.1, w0, e), (p + a * 5.1, w1, e), (p + a * 5.1, w1, ZS + 5.), (p + a * 5.1, w0, ZS + 5.), (-a, 0, 0), ST)
            u = np.linspace(-5.1, 5.1, 13)
            for a, b in zip(u[:-1], u[1:]): s.quad((p + a, w0, ext(p + a)), (p + a, w1, ext(p + a)), (p + b, w1, ext(p + b)), (p + b, w0, ext(p + b)), (-(a + b), 0, 6.), ST, [w0, w1], [a, b])
            c = o * (W0 + W1) / 2; f = lambda ht, hw, q: [(p - ht, c - hw + q), (p - ht + q, c - hw), (p + ht - q, c - hw), (p + ht, c - hw + q), (p + ht, c + hw - q), (p + ht - q, c + hw), (p - ht + q, c + hw), (p - ht, c + hw - q)]
            s.prism(f(4.15, 3.05, 1.2), -4.3, f(3.5, 2.5, 1.), -1.2, ST); s.prism(f(3.5, 2.5, 1.), -1.2, f(3.2, 2.25, .9), 1.55, ST); s.prism(f(3.38, 2.42, .9), 1.55, f(3.3, 2.35, .9), 2.02, ST, ST)
        s.edge(-6., 243., o * 11.45, -.9, .06, code(228, 227, 220), bars(146, 182, 146, 3), .98, .03)
        for i in range(95):                                                                        # うで木
            m = 1.2 + 2.44 * i; z = float(s.zd(m)); v0, v1 = o * W1, o * 11.0
            for a in (-.17, .17): s.quad((m + a, v0, z - 1.75), (m + a, v1, z - .98), (m + a, v1, z - .7), (m + a, v0, z - .7), (a, 0, 0), code(150, 146, 136))
            s.quad((m - .17, v0, z - 1.75), (m + .17, v0, z - 1.75), (m + .17, v1, z - .98), (m - .17, v1, z - .98), (0, o * .3, -1), code(140, 136, 126))
    kerbs(s, 0., 239., code(176, 170, 158))
    for a, b in zip(np.arange(-8, 246, 4.), np.arange(-4, 250, 4.)): s.box(a, b, -11.3, 11.3, (s.zd(a) - .72, s.zd(b) - .72), (0, 0), code(132, 128, 120), 'z')
    for t_, a in ((2., 1), (232.6, -1)): s.quad((t_, -W1, -4.2), (t_, W1, -4.2), (t_, W1, zt(t_)), (t_, -W1, zt(t_)), (a, 0, 0), ST)

def michel(s):
    """サン＝ミシェル橋（ウジェーヌ・フレシネ、1962）: コンクリートの桁 5 本と、V の字に開く足。65.2 m × 5"""
    be, sl, lg = code(166, 158, 140), code(200, 194, 178), code(158, 150, 132); rail = bars(52, 58, 66); PI = [196.8 + 65.2 * k for k in (-1.5, -.5, .5, 1.5)]; W = [-10.4, -5.2, 0., 5.2, 10.4]; t0, t1 = 34.2, 359.4
    for w in (-13.35, 13.35): s.edge(-2., 361., w, -.5, .1, sl, rail, .98, .06)
    kerbs(s, 0., 360., code(196, 190, 176))
    dep = lambda t: 1.75 + .55 * float(np.interp(min(abs(abs(t - p) - 11.) for p in PI), [0, 3, 9], [1, .5, 0]))            # 桁の深さ: 足の付け根で、ななめに深くなる
    t = np.r_[np.arange(t0, t1, 3.25), t1]
    for a, b in zip(t[:-1], t[1:]):
        s.box(a, b, -13.2, 13.35, (s.zd(a) - .5, s.zd(b) - .5), (0, 0), be, 'z')
        for w in W: s.box(a, b, w - .62, w + .62, (s.zd(a) - dep(a), s.zd(b) - dep(b)), (s.zd(a) - .5, s.zd(b) - .5), be, 'wWz')
    for a, b in zip(np.arange(-2, t0, 4.02), np.arange(2.02, t0 + 4, 4.02)): s.box(a, b, -13.2, 13.35, (s.zd(a) - .9, s.zd(b) - .9), (0, 0), be, 'z')
    s.box(33.2, 35., -11.2, 11.2, 1., float(s.zd(34.)) - .5, lg, 'tTwW'); s.quad((t1, -11.2, 1.), (t1, 11.2, 1.), (t1, 11.2, s.zd(t1) - .5), (t1, -11.2, s.zd(t1) - .5), (-1, 0, 0), lg)
    for p in PI:
        z1 = float(s.zd(p)) - 2.05; zb, zi, zm = 1.2, 3.9, 6.9                                       # 足もと、V の谷、ここから上は 5 本に分かれる
        X = lambda z, i: float(np.interp(z, [zb, z1], [3.3, 12.3]) if i else np.interp(z, [zi, z1], [.4, 9.3]))
        for a in (-1, 1):
            for w0, w1, y0, y1 in [(-11.1, 11.1, zb, zm)] + [(w - .62, w + .62, zm, z1) for w in W]:
                i0 = max(y0, zi); s.quad((p + a * X(y0, 1), w0, y0), (p + a * X(y0, 1), w1, y0), (p + a * X(y1, 1), w1, y1), (p + a * X(y1, 1), w0, y1), (a * .75, 0, -.66), lg); s.quad((p + a * X(i0, 0), w0, i0), (p + a * X(i0, 0), w1, i0), (p + a * X(y1, 0), w1, y1), (p + a * X(y1, 0), w0, y1), (-a * .75, 0, .66), lg)
                for w, d in ((w0, -1), (w1, 1)): s.quad((p + a * X(i0, 0), w, i0), (p + a * X(i0, 1), w, i0), (p + a * X(y1, 1), w, y1), (p + a * X(y1, 0), w, y1), (0, d, 0), lg)
                if y0 == zb:
                    for w, d in ((w0, -1), (w1, 1)): s.quad((p, w, zb), (p + a * X(zb, 1), w, zb), (p + a * X(zi, 1), w, zi), (p, w, zi), (0, d, 0), lg)
                    s.quad((p + a * X(y1, 0), w0, y1), (p + a * X(y1, 1), w0, y1), (p + a * X(y1, 1), w1, y1), (p + a * X(y1, 0), w1, y1), (0, 0, 1), lg)

MAKE = {'PONT SAINT-PIERRE': pierre, 'PONT DES CATALANS': catalans, 'PONT SAINT-MICHEL': michel}; _B = None
def solid(bx):
    global _B
    if _B is None: import civil as CV; _B = [(n, q, b) for b in CV.all_bridges() for n, q in T.items() if of(b) is q]
    R, GD = [], []
    for n, q, b in _B:
        if not sg.LineString([q['o'] - q['d'] * 30, q['o'] + q['d'] * (q['L'] + 30)]).buffer(20).intersects(sg.box(*bx)): continue
        s = Kit(q, b, bx); MAKE[n](s); R += s.R; GD += s.GD
    return R, GD
