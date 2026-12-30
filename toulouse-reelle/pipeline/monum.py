"""街の泉・像・記念碑。大きさと場所は LiDAR の層ごとの平面と、軸を通る面に写した 360° 写真から読んだ値（1 つずつ手で組み立てる）。
使い方: python3 monum.py build         → $OUT/game/t/mons.json（ゲームが読むファイル）
        python3 monum.py show 名前 …   → $WORK/shots/mon_<名前>.jpg（向きを変えて見た図）"""
import sys, os, math, json, base64, numpy as np, cv2
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import *
from monkit import *
import fontaines as FT

def cloud(E, N, R):
    """半径 R の LiDAR の点（全部の分類）。原点からの m"""
    from laspy import CopcReader, Bounds
    x, y = E + E0, N + N0; P = []
    for f in {lidar_path(a, b) for a in (x - R, x + R) for b in (y - R, y + R)}:
        if not os.path.exists(f): continue
        q = CopcReader.open(f).query(Bounds(mins=np.array([x - R, y - R]), maxs=np.array([x + R, y + R]))); P.append(np.c_[np.asarray(q.x) - E0, np.asarray(q.y) - N0, np.asarray(q.z) - H0, np.asarray(q.classification)])
    P = np.concatenate(P); return P[(np.hypot(P[:, 0] - E, P[:, 1] - N) < R) & ~np.isin(P[:, 3], (7, 18))]

def base(E, N, R):
    """足もとの平らな面 z = a·x + b·y + c（まわりの地面から）"""
    m = R + 3; x0, y1 = math.floor(E - m) + E0, math.ceil(N + m) + N0; w = math.ceil(2 * m) + 1; g = ras_window('gnd', x0, y1 - w, x0 + w, y1) - H0; j, i = np.meshgrid(np.arange(g.shape[1]), np.arange(g.shape[0])); X = x0 - E0 + (j + .5) * .5 - E; Y = y1 - N0 - (i + .5) * .5 - N; d = np.hypot(X, Y); s = np.isfinite(g) & (d > R - .3) & (d < R + 2.5)
    A = np.c_[X[s], Y[s], np.ones(s.sum())]; z = g[s]; w_ = np.ones(len(z))
    for _ in range(12): c = np.linalg.lstsq(A * w_[:, None], z * w_, rcond=None)[0]; e = z - A @ c; w_ = 1 / (1 + (np.maximum(e, 0) / .05) ** 2 + (np.minimum(e, 0) / .10) ** 2)
    return c

def views(E, N, R, H, c, kmax=22, far=42.):
    """まわりの写真（建物の陰でないもの）。方位が重ならないように選ぶ"""
    import panolib as PL, facades as F
    P = F.poses(); D = PL.panos(); d = np.hypot(P['C'][:, 0] - E, P['C'][:, 1] - N); I = np.nonzero(P['use'] & (d > R + .8) & (d < far))[0]; I = I[np.argsort(d[I] / P['w'][I] * np.where(P['kind'][I] == 'X', .8, 1))]; w = 2 * (math.ceil(far) + 2); x0, y0 = math.floor(E) - w // 2 + E0, math.floor(N) - w // 2 + N0; b = ras_window('bld', x0, y0, x0 + w, y0 + w) - H0; n = b.shape[0]; V = []; got = []
    for i in I:
        C = P['C'][i]; az = math.degrees(math.atan2(E - C[0], N - C[1])); near = [g for g in got if abs((g - az + 180) % 360 - 180) < 9]
        if len(near) >= 2 or len(got) >= kmax: continue
        t = np.linspace(0, 1, 60)[:, None]; bad = 0
        for hh in (.3, .6, .9): L = C + (np.array([E, N, c[2] + H * hh]) - C) * t * (1 - R / d[i]); u = ((L[:, 0] + E0 - x0) / .25).astype(int).clip(0, n - 1); v = ((y0 + w - N0 - L[:, 1]) / .25).astype(int).clip(0, n - 1); bad += bool((b[v, u] > L[:, 2]).any())
        if bad >= 2: continue
        m = D['M'][D['idx'][P['ids'][i]]]; got.append(az); V.append(dict(i=int(i), m=m, C=C, R=P['R'][i], d=float(d[i]), az=az, kind=P['kind'][i], day=str(m['t'])[:10]))
    return V

# ---------------------------------------------------------------- 共通の形
def ribbon(k, path, w, z0, z1, kind, water=None, lip=0.):
    """平面の線にそった、幅 w の低い壁（泉のふち）。water = 水面の高さ（線の内側 = 進む向きの右を水で満たす）"""
    p = np.array(path, float); q = [p[0]]
    for i in range(len(p) - 1):                                                             # なめらかに（Catmull-Rom）
        a, b, c, d = p[max(0, i - 1)], p[i], p[i + 1], p[min(len(p) - 1, i + 2)]
        for t in (.25, .5, .75, 1.): q.append(.5 * (2 * b + (c - a) * t + (2 * a - 5 * b + 4 * c - d) * t * t + (3 * b - a - 3 * c + d) * t ** 3))
    q = np.array(q); d = np.gradient(q, axis=0); d /= np.linalg.norm(d, axis=1, keepdims=True); n = np.c_[d[:, 1], -d[:, 0]]; m = len(q); S = [(0, z0), (0, z1 - .10), (-lip, z1 - .08), (-lip, z1), (w + lip, z1), (w + lip, z1 - .08), (w, z1 - .10), (w, z0)]; V = np.concatenate([np.c_[q + n * a, np.full(m, z)] for a, z in S]); I = []
    for j in range(len(S) - 1):
        for i in range(m - 1): a, b, c, e = j * m + i, j * m + i + 1, (j + 1) * m + i + 1, (j + 1) * m + i; I += [(a, c, b), (a, e, c)]
    I = np.array(I); T = V[I[0]]; k.add(V, I[:, ::-1] if np.cross(T[1] - T[0], T[2] - T[0])[:2] @ n[0] > 0 else I, kind)       # 外の面は、線の左を向く
    if water is not None:
        r = q + n * w; c = r.mean(0) * .5 + (r[0] + r[-1]) / 2 * .5; k.add(np.c_[np.r_[r, c[None]], np.full(m + 1, water)], [(i, i + 1, m) for i in range(m - 1)] + [(m - 1, 0, m)], 'water')

def bowl(k, r, z, kind, h=.45, foot=.25, n=36, at=(0, 0, 0)):
    """水盤: ふちの半径 r、ふちの高さ z、深さ h"""
    k.lathe([(foot, z - h), (r * .55, z - h * .86), (r * .86, z - h * .48), (r * .97, z - h * .15), (r, z - .05), (r, z), (r * .93, z), (r * .86, z - .07), (0, z - .10)], kind, n, at)

def wallace(k):
    k.lathe([(.40, -.15), (.40, .08), (.35, .13), (.33, .22), (.295, .55), (.285, .84), (.33, .90), (.36, .96), (.36, 1.02), (.27, 1.05), (0, 1.03)], 'green', 8, flat=True, rot=22.5)
    f = figure(robe=.085, legs=0, el=(-.13, .03, .66), er=(.13, .03, .66), al=(-.05, .09, .60), ar=(.05, .09, .60))
    for a in range(4): k.put(f, 'green', .022, 420, (.205 * math.sin(a * math.pi / 2), .205 * math.cos(a * math.pi / 2), 1.03), -90 * a, .96)
    k.lathe([(.0, 1.97), (.27, 1.98), (.36, 2.02), (.38, 2.09), (.35, 2.13), (.335, 2.2), (.31, 2.31), (.24, 2.42), (.13, 2.50), (.07, 2.54), (.055, 2.60), (.02, 2.66), (0, 2.72)], 'green', 24)
    for a in range(4): t = a * math.pi / 2 + .785; c, s = math.cos(t), math.sin(t); k.beam((.33 * c, .33 * s, 2.14), (.13 * c, .13 * s, 2.52), .035, 'green', 6, .02)

# ---------------------------------------------------------------- 1 つずつ
def trinite(k):
    k.steps([(5.55, .18), (4.5, .45), (4.0, .72)], 'grey', 56)
    k.lathe([(2.42, .70), (2.42, .84), (2.30, .90), (2.28, 1.36), (2.46, 1.42), (2.56, 1.50), (2.53, 1.60), (2.14, 1.60), (2.08, 1.52), (2.08, 1.0)], 'grey', 8, flat=True, rot=22.5); k.disc(2.09, 1.30, 'water', 8, rot=22.5, flat=True)
    k.lathe([(.86, 1.1), (.86, 1.74), (.76, 1.80), (.74, 2.10), (0, 2.12)], 'ochre', 6, flat=True, rot=20)
    f = figure(legs=1, el=(-.19, .0, .90), er=(.19, .0, .90), al=(-.17, .02, 1.04), ar=(.17, .02, 1.04), kl=(-.05, .07, .28), kr=(.05, .07, .28), fl=(-.02, -.02, .03), fr=(.02, -.02, .03), fat=1.15)
    w = Sculpt(.05)
    for a in range(3):                                                                       # 3 人の翼のある像が水盤を支える
        r = 120 * a + 20; w.merge(f, rotz(r) @ [0, .55, 0], r, 1.36); M = rotz(r)
        for s in (-1, 1): w.cone(M @ [s * .10, .45, .92], M @ [s * .42, .62, 1.52], .09, .19); w.cone(M @ [s * .14, .42, .60], M @ [s * .40, .50, 1.15], .05, .13); w.cone(M @ [s * .10, .55, .10], M @ [s * .42, .40, .32], .07, .05)
        w.ell(M @ [0, .62, .16], (.17, .12, .15)); w.ell(M @ [0, -.60, .18], (.15, .10, .13))
    k.put(w, 'bronze', .045, 5200, (0, 0, 2.10)); k.lathe([(.35, 3.56), (.70, 3.62), (.96, 3.76), (1.08, 3.93), (1.14, 4.0), (1.14, 4.09), (1.04, 4.09), (.92, 3.97), (0, 3.9)], 'patina', 40)

def olivier(k):
    k.steps([(4.05, .12), (3.35, .24)], 'lime', 56); k.lathe([(3.06, .2), (3.06, .34), (2.95, .40), (2.90, .62), (3.02, .72), (3.02, .86), (2.74, .86), (2.70, .78), (2.70, .4)], 'lime', 56); k.disc(2.71, .66, 'water', 48)
    k.lathe([(4.52, -.3), (4.52, .70), (4.56, .72), (4.56, .80), (4.12, .80), (4.12, .72), (4.16, .70), (4.16, -.3)], 'lime', 40, a0=-147, a1=28)
    k.steps([(.72, .9), (.62, 1.0), (.50, 2.2), (.60, 2.3), (.60, 2.42)], 'lime', 4, rot=-15)
    c = figure(fat=1.5, head=1.5, kl=(-.09, .16, .44), kr=(.09, .18, .46), fl=(-.08, .20, .20), fr=(.08, .22, .22), el=(-.19, .06, .66), al=(-.12, .20, .70), ar=(.20, .16, .92), er=(.22, .04, .80)).ell((0, .02, .22), (.24, .22, .22))
    for a in range(4):
        t = math.radians(30 + 90 * a); x, y = 1.42 * math.cos(t), 1.42 * math.sin(t); k.steps([(.38, .85), (.32, .95), (.28, 1.55), (.34, 1.62), (.34, 1.72)], 'lime', 4, (x, y, 0), 30 + 90 * a - 45 + 45); k.put(c, 'bronze', .035, 700, (x, y, 1.62), 30 + 90 * a - 90, 1.0)
    s = Sculpt(.05).cone((0, 0, 2.35), (0, 0, 3.65), .34, .20)
    for a in range(3): t = 2.1 * a; s.cone((.42 * math.cos(t), .42 * math.sin(t), 2.45), (.16 * math.cos(t), .16 * math.sin(t), 3.2), .15, .10); s.ell((.30 * math.cos(t), .30 * math.sin(t), 3.3), (.12, .12, .16))
    k.put(s, 'bronze', .05, 900); bowl(k, 1.28, 3.92, 'bronze', .36, .2); k.lathe([(.14, 3.8), (.10, 4.2), (.17, 4.45), (.10, 4.7), (.14, 4.78)], 'bronze', 16); bowl(k, .56, 5.06, 'bronze', .26, .12, 24); k.put(figure(robe=.12, el=(-.20, .03, .70), al=(-.13, .07, .62), er=(.17, .05, .88), ar=(.10, .05, 1.0)), 'bronze', .02, 1100, (0, 0, 5.0), -330, 1.36)

def rouaix(k):
    k.lathe([(1.40, -.3), (1.40, .22), (1.46, .36), (1.56, .48), (1.56, .57), (1.50, .61), (1.22, .61), (1.18, .55), (1.18, .2)], 'grey', 48); k.disc(1.19, .47, 'water', 36)
    for w, a, b in ((1.02, .1, 1.42), (1.10, 1.42, 1.50), (.86, 1.50, 2.84), (.96, 2.84, 2.90), (1.10, 2.90, 3.05), (1.26, 3.05, 3.13)): k.box(w, w, a, b, 'lime', rot=-6)
    k.box(1.24, 1.24, 3.13, 3.50, 'grey', rot=-6, top=.30)
    for a in range(4): k.put(Sculpt(.01).ell((0, 0, 0), (.11, .05, .13)).cone((0, .03, -.04), (0, .12, -.05), .03), 'bronze', .015, 200, rotz(90 * a - 6) @ [0, .52, 1.08], 90 * a - 6)

def scarbes(k):
    k.lathe([(1.50, -.3), (1.50, .20), (1.60, .26), (1.63, .35), (1.57, .43), (1.42, .43), (1.35, .36), (1.33, .05)], 'grey', 48); k.disc(1.34, .22, 'water', 40); k.lathe([(.50, .1), (.50, .28), (.44, .33)], 'ochre', 8, flat=True)
    k.lathe([(.44, .32), (.36, .40), (.31, .52), (.30, .76), (.35, .88), (.46, .97), (.63, 1.04), (.86, 1.16), (.97, 1.29), (.99, 1.37), (1.05, 1.41), (1.04, 1.46), (.94, 1.46), (.88, 1.41), (0, 1.39)], 'ochre', 40); k.disc(.93, 1.43, 'water', 36); k.lathe([(.25, 1.38), (.25, 1.80), (.29, 1.83), (.29, 1.88), (0, 1.89)], 'lime', 20)
    k.put(figure(robe=0, kl=(-.05, .03, .28), kr=(.075, .06, .28), al=(-.15, .02, .48), er=(.15, -.03, .64), ar=(.13, .03, .50)).cone((0, 0, .56), (0, 0, .36), .085, .10, (.006, 8)), 'marble', .018, 1500, (0, 0, 1.87), 17, 1.37)

def griffoul(k):
    k.lathe([(1.86, -.4), (1.86, .06), (1.79, .10), (1.79, .48), (1.90, .53), (1.90, .60), (1.66, .60), (1.66, .1)], 'lime', 8, flat=True, rot=-5); k.disc(1.67, .36, 'water', 8, rot=-5, flat=True)
    k.lathe([(.36, .1), (.36, .3), (.24, .4), (.24, 1.05), (.36, 1.15)], 'lime', 8, flat=True, rot=-5)
    for a in range(8): t = math.radians(45 * a + 17); k.lathe([(.075, .2), (.05, .3), (.045, 1.05), (.08, 1.15), (.08, 1.3)], 'grey', 8, (.86 * math.cos(t), .86 * math.sin(t), 0))
    k.lathe([(.30, 1.12), (.78, 1.18), (1.05, 1.28), (1.12, 1.38), (1.18, 1.42), (1.18, 1.53), (1.06, 1.53), (.98, 1.42), (0, 1.38)], 'lime', 36); k.disc(1.02, 1.48, 'water', 36)
    k.steps([(.30, 1.62), (.24, 1.66), (.22, 2.28), (.31, 2.32), (.31, 2.42)], 'lime', 4, rot=-5, z0=1.38); f = figure(fat=1.3, head=1.3)
    for a in range(4): k.put(f, 'bronze', .03, 260, rotz(90 * a - 5) @ [0, .28, 1.64], 90 * a - 5, .56)
    k.box(.38, .38, 2.42, 2.78, 'black', rot=-5); k.box(.31, .31, 2.78, 5.35, 'black', rot=-5, top=.36); k.lathe([(0, 5.33), (.055, 5.38), (0, 5.45)], 'black', 10); k.beam((0, 0, 5.4), (0, 0, 5.98), .014, 'black', 6); k.box(.22, .012, 5.70, 5.86, 'black', (.12, 0), 30)

def dupuy(k):
    k.steps([(5.65, .14)], 'grey', 64); k.lathe([(4.72, 0), (4.72, .20), (4.66, .28), (4.66, .48), (4.84, .58), (4.92, .68), (4.88, .79), (4.42, .79), (4.36, .72), (4.36, .2)], 'grey', 64); k.disc(4.37, .60, 'water', 64); R = -13
    k.box(4.0, 4.0, .2, .72, 'lime', rot=R); k.steps([(1.50, .95), (1.34, 1.10), (1.30, 1.95), (1.22, 2.05), (1.16, 2.10), (1.12, 3.15), (1.05, 3.25), (1.00, 4.85), (1.10, 4.92), (1.20, 5.10), (1.20, 5.26), (.94, 5.30), (.90, 5.70)], 'lime', 4, rot=R)
    g = Sculpt(.05).ell((0, -.30, .42), (.26, .36, .36)).cone((0, .10, .55), (0, .28, 1.05), .24, .17).cone((0, .28, 1.05), (0, .38, 1.38), .15, .11).ell((0, .44, 1.46), (.10, .16, .12)).cone((0, .55, 1.45), (0, .64, 1.36), .05, .025).cone((0, -.62, .15), (0, -.95, .50), .06, .04)
    for s in (-1, 1): g.path([(s * .15, .30, .72), (s * .16, .40, .38), (s * .16, .48, .05)], [.10, .07, .07]).path([(s * .22, -.25, .35), (s * .24, .12, .25), (s * .24, .02, .06)], [.17, .10, .07]).cone((s * .20, .05, .85), (s * .30, -.55, 1.45), .13, .05).cone((s * .22, -.05, .80), (s * .32, -.70, 1.05), .11, .05).cone((s * .05, .40, 1.55), (s * .07, .36, 1.68), .03, .01)
    for a in range(4): t = 45 + 90 * a + R; x, y = math.cos(math.radians(t)), math.sin(math.radians(t)); k.box(1.0, 1.5, .2, .94, 'lime', (x * 2.75, y * 2.75), t - 90); k.put(g, 'patina', .055, 1500, (x * 2.55, y * 2.55, .93), t - 90, 1.02)
    k.lathe([(.86, 5.7), (.88, 5.78), (.80, 5.86), (.76, 5.92), (.68, 6.0)], 'sand', 40); n = 96; t = np.arange(n) * 2 * math.pi / n; r = 1 - .045 * (np.arange(n) % 4 < 2); c = np.c_[np.cos(t) * r, np.sin(t) * r]; Z = [(.67, 6.0), (.64, 10.), (.56, 15.05)]; V = np.concatenate([np.c_[c * a, np.full(n, z)] for a, z in Z]); k.add(V, [q for j in range(2) for i in range(n) for q in ((j * n + i, j * n + (i + 1) % n, (j + 1) * n + (i + 1) % n), (j * n + i, (j + 1) * n + (i + 1) % n, (j + 1) * n + i))], 'sand')
    k.lathe([(.56, 15.03), (.63, 15.10), (.60, 15.18), (.66, 15.35), (.90, 15.52)], 'sand', 32); k.steps([(.98, 15.70), (1.08, 15.76), (1.08, 15.88)], 'lime', 4, rot=R, z0=15.5); k.lathe([(.62, 15.85), (.62, 16.55), (.68, 16.62), (.66, 16.70), (.52, 16.84), (.30, 16.95), (.18, 17.10), (0, 17.12)], 'lime', 28)
    f = figure(robe=.13, el=(-.17, .08, .74), al=(-.20, .16, .74), er=(.15, .03, .96), ar=(.10, .06, 1.13)); [f.cone((s * .05, -.06, .78), (s * .17, -.16, 1.10), .035, .045).cone((s * .08, -.09, .72), (s * .20, -.18, .80), .045, .04) for s in (-1, 1)]; k.put(f, 'gold', .02, 1500, (0, 0, 17.08), -35, 1.95)

def horse():
    s = Sculpt(.05).ell((0, -.10, 1.40), (.33, .80, .38)).ell((0, .52, 1.42), (.29, .36, .40)).ell((0, -.72, 1.46), (.34, .40, .40)).cone((0, .72, 1.58), (0, 1.10, 2.16), .27, .17).cone((0, 1.12, 2.22), (0, 1.48, 1.84), .15, .085).cone((0, .55, 1.78), (0, .98, 2.36), .06, .05).path([(0, -1.08, 1.58), (0, -1.28, 1.30), (0, -1.32, .66)], [.08, .11, .05])
    for a in (-1, 1): s.cone((a * .06, 1.08, 2.32), (a * .075, 1.09, 2.48), .035, .012)
    s.path([(-.17, .62, 1.22), (-.18, 1.00, .98), (-.18, .84, .52), (-.18, .90, .42)], [.14, .085, .055, .07]).path([(.17, .60, 1.2), (.18, .62, .66), (.18, .58, .14), (.18, .64, .05)], [.14, .08, .05, .08]); return s.path([(-.19, -.78, 1.25), (-.20, -.96, .68), (-.20, -.82, .14), (-.20, -.76, .05)], [.20, .09, .055, .08]).path([(.19, -.72, 1.25), (.20, -.70, .66), (.20, -.52, .14), (.20, -.46, .05)], [.20, .09, .055, .08])

def jeanne(k):
    r = 120
    for w, d, a, b in ((2.75, 3.75, -.3, .14), (2.3, 3.3, .14, .42), (2.05, 3.05, .42, 1.0), (1.85, 2.85, 1.0, 1.12), (1.6, 2.6, 1.12, 3.42), (1.75, 2.75, 3.42, 3.55), (2.0, 3.0, 3.55, 3.78), (1.75, 2.75, 3.78, 3.88)): k.box(w, d, a, b, 'grey', rot=r)
    s = horse(); s.merge(figure(fat=1.25, kl=(-.21, .22, .37), kr=(.21, .22, .37), hl=(-.10, .02, .50), hr=(.10, .02, .50), fl=(-.23, .16, .10), fr=(.23, .16, .10), er=(.19, .08, .68), ar=(.17, .20, .62), el=(-.19, .02, .66), al=(-.13, .16, .58)), (0, -.05, .98), 0, 1.92).box((0, -.08, 1.80), (.30, .34, .05), None, .05)
    s.cone((.33, .32, 1.55), (.40, -.02, 4.25), .032, .025).cone((.40, -.02, 4.15), (.38, -.62, 3.55), .07, .03).cone((.39, .02, 3.9), (.37, -.50, 3.2), .07, .03); k.put(s, 'bronze', .05, 6500, (0, 0, 3.86), r)

def seated(**J): return figure(**{**dict(kl=(-.085, .20, .50), kr=(.085, .22, .48), fl=(-.08, .20, .20), fr=(.10, .25, .20), el=(-.17, .04, .64), al=(-.09, .19, .56), er=(.17, .04, .64), ar=(.11, .20, .58)), **J})

def goudouli(k):
    k.lathe([(5.42, -.3), (5.42, .16), (5.46, .20), (5.42, .27), (5.05, .27), (5.02, .20), (5.02, -.2)], 'lime', 72); k.disc(5.03, .10, 'water', 72)
    s = Sculpt(.10)
    for x, y, z, a, b, c in ((0, 0, .2, 1.45, 1.55, .45), (-.4, .5, .5, 1.0, .9, .6), (.5, -.5, .6, .95, 1.0, .7), (.2, -.35, 1.05, .75, .8, .65), (-.8, .9, .45, .55, .5, .5), (.9, .4, .35, .5, .6, .45), (-.7, -.9, .3, .6, .5, .4)): s.ell((x, y, z), (a, b, c), (12 * x, 15 * y, 30 * z))
    s.k = .05; g = np.random.default_rng(3)
    for _ in range(46): t = g.uniform(0, 6.28); r = g.uniform(.55, 1.5); s.ell((r * math.cos(t), r * math.sin(t), max(.1, 1.25 - .62 * r + g.normal() * .16)), g.uniform(.16, .36, 3), g.uniform(-40, 40, 3))
    k.put(s, 'marble', .06, 3200); k.put(seated(robe=.18), 'marble', .025, 1700, (.15, -.45, .95), 25, 2.05); k.put(seated(fat=1.1, el=(-.16, .02, .85), al=(-.05, .02, .99)), 'marble', .03, 900, (-.75, .95, .15), 20, 1.35)

def boulbonne(k):
    P = [(-4.1, -2.4), (-3.5, -2.6), (-2.6, -1.95), (-1.7, -1.45), (-.95, -1.95), (0, -2.15), (1.0, -1.95), (1.75, -1.15), (2.05, 0), (2.05, .95), (3.0, 1.55), (3.75, 2.15), (3.95, 3.3)]
    ribbon(k, [(x * 1.13 + .1, y * 1.13 - .15) if abs(x) < 4 else (x, y - .35) for x, y in P], .55, -.3, .16, 'lime'); ribbon(k, P, .28, -.1, 1.0, 'marble', .78, .03)
    k.lathe([(1.18, .4), (1.18, 2.28), (1.24, 2.34), (1.24, 2.46), (0, 2.50)], 'brick', 28, (-.42, .12, 0))
    s = Sculpt(.06).ell((0, 0, .20), (1.10, .74, .36)).cone((-.95, .10, .25), (-.55, .16, .95), .30, .20, (.03, 7)).cone((-.55, .16, .95), (-.1, .05, .85), .20, .26).cone((.75, .05, .25), (.25, -.05, 1.0), .34, .30, (.03, 7)).merge(seated(robe=.20, el=(-.21, .02, .68), al=(-.30, .06, .56), er=(.19, -.02, .70), ar=(.27, -.04, .84), hd=(-.03, .03, .925), fat=1.15), (-.12, .0, .42), 18, 1.75).merge(figure(fat=1.4, head=1.45, er=(.17, .03, .90), ar=(.10, .06, 1.06), kl=(-.08, .06, .28)), (.46, -.12, 1.35), 40, 1.22).cone((.5, -.1, .6), (.48, -.12, 1.45), .34, .20)
    k.put(s, 'bronze', .05, 5200, (-.35, .02, 2.45), 38)

def garonne(k): ribbon(k, [(-4.62, -3.0), (-4.78, -1.4), (-4.72, -.1), (-4.15, 1.0), (-3.2, 1.9), (-1.8, 2.62), (0, 2.95), (1.5, 2.75), (2.8, 2.0), (3.7, 1.05), (4.3, .15)], .34, -.3, .86, 'lime', .66, .05)

def croix(k):
    r = 27; k.box(1.55, 1.05, -.3, .42, 'grey', rot=r); k.box(1.30, .85, .42, 2.34, 'brick', rot=r)
    for w, d, a, b in ((1.42, .95, 2.34, 2.42), (1.62, 1.12, 2.42, 2.56), (1.50, 1.0, 2.56, 2.72)): k.box(w, d, a, b, 'grey', rot=r)
    k.box(.34, .34, 2.72, 3.42, 'black', rot=r); k.box(.13, .12, 3.42, 7.05, 'black', rot=r); k.box(1.45, .12, 6.28, 6.42, 'black', rot=r); f = figure(el=(-.24, .03, .86), al=(-.42, .02, .955), er=(.24, .03, .86), ar=(.42, .02, .955), kl=(-.03, .05, .28), kr=(.03, .05, .28), fl=(-.01, .03, .04), fr=(.01, .04, .04), hd=(.02, .05, .92)).cone((0, 0, .55), (0, 0, .42), .09, .085); k.put(f, 'bronze', .02, 900, rotz(r) @ [0, -.12, 4.92], r + 180, 1.5)

def groupe(k):
    r = 4; k.steps([(1.68, .30), (1.55, .55), (1.42, 1.0)], 'lime', 4, rot=r); k.lathe([(.66, .9), (.62, 1.2), (.60, 3.02)], 'lime', 20); k.steps([(.62, 3.12), (.56, 3.16), (.52, 3.62), (.62, 3.68), (.62, 3.80)], 'lime', 4, rot=r, z0=3.0); s = Sculpt(.05).cone((0, 0, 0), (0, 0, 1.1), .80, .50); f = seated(robe=.12, head=1.1)
    for a in range(4): s.merge(f, rotz(90 * a + 45) @ [0, .60, -.50 + .30 * (a % 2)], 90 * a + 45, 1.95); s.cone(rotz(90 * a) @ [0, .85, .05], rotz(90 * a) @ [0, .55, 1.0], .22, .12, (.03, 6))
    k.put(s, 'bronze', .06, 6000, (0, 0, .98)); k.put(figure(robe=.10, legs=1, fat=1.2, el=(-.19, .06, .66), al=(-.06, .14, .64), er=(.18, .05, .64), ar=(.10, .15, .56)).cone((0, -.05, .80), (0, -.10, .10), .10, .16, (.012, 7)), 'bronze', .02, 2200, (0, 0, 3.78), 187, 2.62)

def pomme(k):
    k.box(.78, .5, -.3, 2.78, 'concrete', rot=-22); f = figure(head=.2, el=(-.15, -.01, .62), al=(-.15, .02, .47), er=(.15, -.01, .62), ar=(.15, .02, .47)).cone((0, 0, .70), (0, 0, .47), .11, .125).ell((0, .01, 1.0), (.155, .155, .155)); k.put(f, 'red', .022, 1600, (0, 0, 2.78), 112, 1.78)

def bassin(k): k.lathe([(2.96, -.3), (2.96, .47), (2.60, .47), (2.60, .2)], 'lime', 64); k.disc(2.61, .41, 'water', 64)
def stele(k): k.box(.95, .42, -.3, 2.72, 'pink', rot=18, top=.48)
def buste(k): k.steps([(.36, .18), (.27, .24), (.24, 1.42), (.30, 1.48), (.30, 1.56)], 'lime', 4); k.put(Sculpt(.03).ell((0, 0, .12), (.25, .16, .20)).cone((0, 0, .25), (0, .02, .40), .08, .07).ell((0, .03, .50), (.10, .12, .145)).cone((0, 0, 0), (0, 0, -.06), .13, .10), 'marble', .02, 700, (0, 0, 1.60))

# ---- カピトール広場の地下駐車場: 坂を囲む角の丸い石の台と、階段の柵（capitole.py の RAMPS / STAIRS と同じ座標）
def murfont(k):
    """サンテティエンヌ広場の石垣のすみの泉: れんがの壁のくぼみ、多角形の水盤、石の吐水口、南へ続く石のベンチ。x = 壁の線（北東）、y = 広場の側"""
    C, th = np.array(MURF[:2]), math.radians(59.6); loc = lambda E, N: (np.array([E, N]) - C) @ np.array([[math.cos(th), -math.sin(th)], [math.sin(th), math.cos(th)]])
    q = dict(at=(0, .57, 0), a0=203.6, a1=336.4); k.lathe([(1.97, .9), (1.97, 2.10), (1.42, 2.10), (1.42, -.3)], 'brick', 18, **q); k.lathe([(2.0, 2.08), (2.0, 2.45), (1.39, 2.45), (1.39, 2.08)], 'grey', 18, **q)
    p = [(-1.62, -.05), (-1.34, .46), (-.62, .80), (.46, .74), (1.04, .50), (1.42, -.05)]; ribbon(k, p, .36, -.3, .52, 'brick'); ribbon(k, p, .42, .50, .65, 'grey', .47, .03)
    t = np.radians(np.linspace(203.6, 336.4, 15)); V = np.r_[np.c_[1.44 * np.cos(t), .57 + 1.44 * np.sin(t)], [[0, .05]]]; k.add(np.c_[V, np.full(len(V), .465)], [(i, i + 1, len(V) - 1) for i in range(14)] + [(14, 0, 15)], 'water')
    k.box(.70, .20, 1.44, 1.62, 'grey', at=(0, -.76)); k.box(.15, .26, .96, 1.36, 'grey', at=(-.19, -.74)); k.box(.15, .26, .96, 1.36, 'grey', at=(.19, -.74)); k.box(.24, .06, .98, 1.30, 'trou', at=(0, -.82)); k.box(.46, .24, 1.28, 1.40, 'grey', at=(0, -.74))
    a, b = np.array([785.05, 118.9]), np.array([783.0, 124.05]); w = np.array([-.929, -.370]) * .50; g = [tuple(loc(*(a + (b - a) * f + w))) for f in np.linspace(0, 1, 5)]; ribbon(k, g, .5, -.3, .40, 'brick'); ribbon(k, g, .52, .39, .53, 'grey', None, .03)
    M = rotz(59.6); k.V = [v @ M.T for v in k.V]
MURF = (783.70, 125.22, 14.16)
def outw(V, I, m):
    """三角形を外向きにそろえる（m 個ずつの頂点が 1 つの断面。となり合う 2 断面の中心から見て外へ）"""
    V = np.asarray(V, float); I = np.asarray(I, int); j = I.min(1) // m; j = np.minimum(j, len(V) // m - 2); c = V.reshape(-1, m, 3).mean(1); c = (c[j] + c[j + 1]) / 2; T = V[I]; n = np.cross(T[:, 1] - T[:, 0], T[:, 2] - T[:, 0]); f = (n * (T.mean(1) - c)).sum(1) < 0; I[f] = I[f][:, ::-1]; return I
def sweep(k, P, S, kind, caps=True):
    """断面 S = [(横, 高さ) …]（進む向きの右が +、反時計まわり）を、折れ線 P = [(x, y, z) …] にそって動かした形"""
    P, S = np.array(P, float), np.array(S, float); d = np.diff(P[:, :2], axis=0); d /= np.hypot(*d.T)[:, None]; n = np.c_[d[:, 1], -d[:, 0]]; N = np.r_[n[:1], [(a + b) / max((a + b) @ (a + b) / 2, .3) for a, b in zip(n[:-1], n[1:])], n[-1:]] if len(P) > 2 else np.r_[n[:1], n[-1:]]; m = len(S)
    V = np.concatenate([np.c_[p[0] + S[:, 0] * q[0], p[1] + S[:, 0] * q[1], p[2] + S[:, 1]] for p, q in zip(P, N)]); I = [(j * m + i, j * m + (i + 1) % m, (j + 1) * m + (i + 1) % m) for j in range(len(P) - 1) for i in range(m)] + [(j * m + i, (j + 1) * m + (i + 1) % m, (j + 1) * m + i) for j in range(len(P) - 1) for i in range(m)]
    if caps: I += [(0, i, i + 1) for i in range(1, m - 1)] + [(len(V) - m, len(V) - m + i, len(V) - m + i + 1) for i in range(1, m - 1)]
    k.add(V, outw(V, I, m), kind)
def cope(w, h=.24, r=.10, r2=.03): a = w / 2; return [(-a + r2, -h), (a - r2, -h), (a, -h + r2), (a, -r), (a - r * .3, -r * .3), (a - r, 0), (-a + r, 0), (-a + r * .3, -r * .3), (-a, -r), (-a, -h + r2)]
def rampe(k):
    import capitole as CP
    O = (4.2, -48.); inn, out = [lambda u, q=q: float(CP.slope(q, u)) for q in CP.RAMPS]; q = lambda L: [(a - O[0], b - O[1], z) for a, b, z in L]; mid = lambda u: float(np.interp(u, [-8.2, -3.4, -2.6, -1.5, 0, 1.4, 6, 7.5, 9.2], [14.08, 14.08, 13.93, 13.72, 13.5, 13.42, 13.42, 13.57, 13.74])); nor = lambda u: float(np.interp(u, [-8.2, 16.6], [13.955, 13.72]))
    ux = lambda a, b, s=1.: np.linspace(a, b, max(2, int(abs(b - a) / s) + 1))
    def wall(a, b, v0, v1, bot, top, kind='beige', s=2.):                                      # u にそう壁: 下の端と上の端が u で変わる
        U = ux(a, b, s); V = np.array([(u - O[0], v - O[1], z) for u in U for v, z in ((v0, bot(u)), (v1, bot(u)), (v1, top(u)), (v0, top(u)))]); n = len(U); I = []
        for j in range(n - 1):
            for i in range(4): p, r, t, w = j * 4 + i, j * 4 + (i + 1) % 4, j * 4 + 4 + (i + 1) % 4, j * 4 + 4 + i; I += [(p, r, t), (p, t, w)]
        k.add(V, outw(V, I + [(0, 1, 2), (0, 2, 3), (n * 4 - 4, n * 4 - 2, n * 4 - 3), (n * 4 - 4, n * 4 - 1, n * 4 - 2)], 4), kind)
    lo = lambda f: (lambda u: f(u) - .35)
    # 北: 外がわは足のついた長い台（下に物が入る）、内がわは坂へ落ちる壁
    sweep(k, q([(u, -41.68, nor(u)) for u in ux(-8.22, 16.62, 2.)]), cope(1.12, .23, .15), 'beige'); wall(-8.2, 15.9, -42.22, -41.72, lo(inn), lambda u: nor(u) - .22)
    for u in list(np.arange(-8.03, 16., 2.95)) + [16.42]: wall(u - .17, u + .17, -41.75, -41.17, lambda _: 12.7, lambda u: nor(u) - .22, s=9)
    # まんなか・南・西・東
    sweep(k, q([(u, -48.06, mid(u)) for u in list(ux(-7.5, -3.4, 2)) + [-2.6, -1.5, 0, 1.4] + list(ux(2.9, 6, 1.5)) + [7.5, 9.2] + list(ux(11, 15.9, 2))]), cope(.88), 'beige'); wall(-7.45, 15.85, -48.44, -47.68, lambda u: min(inn(u), out(u)) - .35, lambda u: mid(u) - .22, s=.8)
    sweep(k, q([(u, -54.38, 14.08) for u in ux(-7.5, 16.42, 3)]), cope(.84), 'beige'); sweep(k, q([(-7.82, v, 14.085) for v in (-54.80, -51.2, -47.62)]), cope(.80), 'beige'); sweep(k, q([(16.21, v, 13.735) for v in (-41.15, -45, -48.50)]), cope(.82), 'beige')
    wall(-7.45, 16.4, -54.74, -54.02, lo(out), lambda u: 13.50, s=1.5); wall(15.87, 16.55, -48.44, -41.2, lambda u: 9.7, lambda u: 13.52); wall(-8.16, -7.48, -54.74, -47.68, lambda u: 9.7, lambda u: 13.50)
    for u in np.arange(-7.2, 16.5, 2.93): wall(u - .22, u + .22, -54.70, -54.06, lambda _: 13.4, lambda _: 13.86, s=9)
    for v in np.linspace(-54.5, -47.95, 4): wall(-8.12, -7.52, v - .2, v + .2, lambda _: 13.4, lambda _: 13.86, s=9)
    for z in (13.60, 13.72): k.beam((-7.3 - O[0], -54.62 - O[1], z), (16.3 - O[0], -54.62 - O[1], z), .017, 'beige', 5); k.beam((-8.06 - O[0], -54.5 - O[1], z), (-8.06 - O[0], -47.9 - O[1], z), .017, 'beige', 5)
    for V in ([(15.86, -47.62, 10.0), (15.86, -42.26, 10.0), (15.86, -42.26, 12.36), (15.86, -47.62, 12.36)], [(-7.47, -48.48, 10.0), (-7.47, -53.98, 10.0), (-7.47, -53.98, 12.36), (-7.47, -48.48, 12.36)]): k.add(q(V), [(0, 2, 1), (0, 3, 2)], 'trou')      # 地下へ入る口
    for u0, u1, v0, v1 in ((2.95, 5.1, -56.0, -54.85),):                                        # 荷物用の昇降口
        for u in (u0, u1): k.box(.07, v1 - v0, 13.1, 14.05, 'green', (u - O[0], (v0 + v1) / 2 - O[1]))
        for v in (v0, v1): k.box(u1 - u0, .07, 13.1, 14.05, 'green', ((u0 + u1) / 2 - O[0], v - O[1]))
        k.box(u1 - u0, v1 - v0, 13.8, 13.84, 'black', ((u0 + u1) / 2 - O[0], (v0 + v1) / 2 - O[1]))
    k.V = [V @ rotz(7.75).T for V in k.V]
def escalier(k, i):
    import capitole as CP
    a, b, c, d, h0, h1, hg = CP.STAIRS[i]; s = np.sign(d - c); u0, v0 = (a + b) / 2, (c + d) / 2; L = abs(d - c); f = lambda u, t, z: (u - u0, c + s * t - v0, z); hb = hg + .06; A_, B_ = a - .42, b + .34
    def bx(ua, ub, ta, tb, za, zb, kind): y = sorted((c + s * ta - v0, c + s * tb - v0)); k.box(ub - ua, y[1] - y[0], za, zb, kind, ((ua + ub) / 2 - u0, (y[0] + y[1]) / 2))
    bx(A_, a, -.1, L + .42, hg - .5, hb, 'beige'); bx(b, B_, -.1, L + .42, hg - .5, hb, 'beige'); bx(a, b, L, L + .42, hg - .5, hb, 'beige')
    n = 16; q = L / n; dz = (h0 - h1) / n
    for j in range(n): bx(a, b, j * q, (j + 1) * q + .02, h0 - (j + 1) * dz - .5, h0 - j * dz - (0 if j == 0 else dz * .02), 'grey')
    for u, e in ((a, 1), (b, -1)): V = [f(u + e * .012, 0, hb), f(u + e * .012, L, hb), f(u + e * .012, L, h1 - .3), f(u + e * .012, 0, h0 - .5)]; k.add(V, [(0, 1, 2), (0, 2, 3), (0, 2, 1), (0, 3, 2)], 'concrete')
    V = [f(a, L - .012, h1 - .3), f(b, L - .012, h1 - .3), f(b, L - .012, h1 + 1.95), f(a, L - .012, h1 + 1.95)]; k.add(V, [(0, 1, 2), (0, 2, 3), (0, 2, 1), (0, 3, 2)], 'trou'); V = [f(a, L - .010, h1 + 1.95), f(b, L - .010, h1 + 1.95), f(b, L - .010, hb), f(a, L - .010, hb)]; k.add(V, [(0, 1, 2), (0, 2, 3), (0, 2, 1), (0, 3, 2)], 'concrete')
    ra, rb, rl = a - .24, b + .17, L + .24; R = [(ra, -.02), (ra, rl), (rb, rl), (rb, -.02)]; H = .93                                    # 柵: 緑がかった鉄。上に 2 本の手すり、細いたて棒
    for (p, t), (p2, t2) in zip(R[:-1], R[1:]):
        for h, r in ((H, .024), (H - .13, .013), (.09, .013)): k.beam(f(p, t, hb + h), f(p2, t2, hb + h), r, 'fonte', 6)
        l = math.hypot(p2 - p, t2 - t); m = int(l / .118)
        for j in range(1, m): e = j / m; big = j % 10 == 0; k.beam(f(p + (p2 - p) * e, t + (t2 - t) * e, hb), f(p + (p2 - p) * e, t + (t2 - t) * e, hb + (H if big else H - .13)), .02 if big else .0075, 'fonte', 5 if big else 4)
    for p, t in R: k.box(.075, .075, hb, hb + H + .02, 'fonte', f(p, t, 0)[:2]); k.lathe([(.05, 0), (.055, .03), (.0, .10)], 'fonte', 8, f(p, t, hb + H + .02))
    for u in (a + .10, b - .10): k.beam(f(u, -.05, h0 + .92), f(u, L - .1, h1 + .95), .02, 'fonte', 6)
    x, y, z = f(ra - .035, 2.15, hb + .42); w = .29
    k.box(.02, 2 * w, z - w, z + w, 'bleu', (x, y))
    for y0, y1, z0, z1 in ((-.28, .28, .235, .28), (-.13, -.07, -.17, .17), (-.07, .06, .12, .17), (-.07, .06, -.02, .03), (.05, .10, .0, .15)): y0, y1 = -y1, -y0; k.box(.026, y1 - y0, z + z0, z + z1, 'blanc', (x, y + (y0 + y1) / 2))
    k.V = [V @ rotz(7.75).T for V in k.V]
def escalier0(k): escalier(k, 0)
def escalier1(k): escalier(k, 1)
def cap_places():
    import capitole as CP; o = [('rampe', *CP.xy(4.2, -48.), 0., 0)]
    for i, q in enumerate(CP.STAIRS): o.append((f'escalier{i}', *CP.xy((q[0] + q[1]) / 2, (q[2] + q[3]) / 2), 0., 0))
    o.append(('murfont', *MURF, 1.0)); return o

# 名前: 形, 東, 北, 足もとを測る半径, 当たりの半径（0 = なし）, 向き
M = [('trinite', 337.3, 90.55, 5.6, 5.0), ('olivier', -432.72, -57.68, 4.8, 4.4), ('rouaix', 452.25, 48.18, 2.0, 1.55), ('scarbes', 720.8, -75.45, 2.0, 1.63), ('griffoul', 745.8, 92.3, 2.4, 1.95), ('dupuy', 1117.3, 108.8, 6.2, 5.0), ('jeanne', 504.3, 1073.95, 4.0, 1.9), ('goudouli', 614.7, 654.9, 6.2, 5.4),
     ('boulbonne', 628.4, 280.4, 4.6, 2.1), ('garonne', 383.5, -777.3, 5.2, 0), ('croix', -469.93, 32.5, 1.8, .9), ('groupe', 1006.43, -239.62, 3.2, 1.7), ('pomme', 771.5, 784.2, 1.2, .5), ('bassin', 104.34, 1033.39, 3.6, 2.95), ('stele', 464.4, 597.0, 1.5, .5), ('buste', 609.4, 633.9, 1.2, .35)] + [('wallace', *p, 1.0, .42) for p in ((-264.2, -68.1), (-427.5, 94.7), (649., 349.2), (961.4, -291.5), (-915.7, 37.1), (874.2, -728.4), (1061.7, -1574.4))]

M += FT.F_; globals().update({q[0]: getattr(FT, q[0]) for q in FT.F_})
def made(name):
    k = Kit()
    if name.startswith(('metro_', 'totem_')):                                                  # 地下鉄の入口（metro.py）。穴が 0 より下にあるので、持ち上げて明るさを計算する
        import metro as MT
        if name[0] == 'm': MT.forme(k, name[6:])
        else: MT.totem(k, name[6:9].rstrip('c') if name[6:8] == 'jj' else name[6:9], int(name[8 if name[6:8] == 'jj' else 9:] == 'c'))
        V, I, K = k.out(); V = V + [0, 0, 30.]; P, N, a, kk, I2 = shade(V, I, K); return P - [0, 0, 30.], N, a, kk, I2
    globals()[name](k); return shade(*k.out())
def pack(name):
    P, N, a, k, I = made(name); w = np.isin(k[I[:, 0]], (20, 21)); I = np.r_[I[~w], I[w]]; b = lambda x: base64.b64encode(x.tobytes()).decode(); u = 500
    return dict(u=u, n=len(P), j=int((~w).sum()) * 3, p=b(np.round(P * u).astype(np.int16)), a=b(np.c_[np.round(N * 127).astype(np.int8).view(np.uint8), np.clip(np.round(a * 255), 0, 255).astype(np.uint8)]), k=b(k.astype(np.uint8)), i=b(I.astype(np.uint16)), h=round(float(P[:, 2].max()), 2), r=round(float(np.hypot(P[:, 0], P[:, 1]).max()), 2)), len(I)

def show(name, out, S=420):
    """できた形を、4 つの向きから見た図"""
    from embreex import rtcore_scene as rtcs; from embreex.mesh_construction import TriangleMesh
    P, N, a, k, I = made(name); C = np.array([(.74, .70, .62), (.60, .58, .53), (.66, .50, .30), (.60, .34, .25), (.86, .85, .82), (.17, .15, .13), (.07, .19, .16), (.08, .08, .09), (.80, .58, .20), (.25, .34, .33), (.62, .13, .11), (.66, .65, .62), (.80, .66, .42), (.80, .62, .52), (.36, .33, .24), (.70, .61, .51), (.02, .02, .02), (.05, .22, .60), (.92, .92, .92), (.17, .22, .21), (.95, .97, 1.), (.75, .85, .95), (.45, .72, .70)]); sc = rtcs.EmbreeScene(); TriangleMesh(sc, P[I].astype(np.float32)); lo, hi = P.min(0), P.max(0); W = max(np.hypot(*(np.abs(np.r_[lo[:2], hi[:2]]).reshape(2, 2).max(0))) * 2, hi[2] - max(lo[2], 0)) * 1.04; W = min(W, (hi[2] + .4) * 1.5); R = []; sun = np.array([-.5, -.55, .67])
    for az in (0, 60, 150, 250):
        f = np.array([math.sin(math.radians(az)), math.cos(math.radians(az)), -.12]); f /= np.linalg.norm(f); r = np.cross(f, [0, 0, 1]); r /= np.linalg.norm(r); u = np.cross(r, f); t = (np.arange(S) + .5) / S - .5; X, Y = np.meshgrid(t * W, -t * W); c = np.array([0, 0, W / 2 - .3 if W > hi[2] else hi[2] / 2]); O = (c - f * 40 + r * X[..., None] + u * Y[..., None]).reshape(-1, 3); D = np.broadcast_to(f, O.shape); q = sc.run(O.astype(np.float32), D.astype(np.float32), output=1); h = q['primID']; m = h >= 0; T = I[h[m]]; w1, w2 = q['u'][m], q['v'][m]; w = np.c_[1 - w1 - w2, w1, w2]; n = (N[T] * w[..., None]).sum(1); n *= np.where((n @ f) > 0, -1, 1)[:, None]; ao = (a[T] * w).sum(1); H = O[m] + f * q['tfar'][m][:, None] - f * .02; s2 = rtcs_hit(sc, H, sun / np.linalg.norm(sun)); d = np.maximum(n @ (sun / np.linalg.norm(sun)), 0) * ~s2; im = np.full((S * S, 3), .80); im[m] = C[k[T[:, 0]]] * ((.30 + .25 * n[:, 2:]) * ao[:, None] + .95 * d[:, None]); R.append(im.reshape(S, S, 3))
    o = np.clip(np.hstack(R), 0, 1) ** (1 / 1.4); o = (o[..., ::-1] * 255).astype(np.uint8); cv2.putText(o, f'{name} {len(I)} tris {len(P)} v  h {hi[2]:.2f} W {W:.1f}', (6, 16), 0, .5, (0, 0, 0), 1); cv2.imwrite(out, o, [1, 90]); return o
def rtcs_hit(sc, H, s): return sc.run(H.astype(np.float32), np.broadcast_to(s, H.shape).astype(np.float32)) >= 0

if __name__ == '__main__':
    if sys.argv[1] == 'show':
        W = os.environ.get('WORK', OUT + '/..') + '/shots'
        for n in sys.argv[2:]: show(n, f'{W}/mon_{n}.jpg'); print(n, flush=True)
    else:
        G = {}; L = []; tot = 0
        for n, E, N, R, c in M:
            if n not in G: G[n], t = pack(n); tot += t; print(n, t, 'tris', G[n]['n'], 'v', flush=True)
            z = base(E, N, R)[2]; L.append([n, round(E, 2), round(N, 2), round(float(z), 2), c])
        for n, x, y, z, c in cap_places(): G[n], t = pack(n); tot += t; print(n, t, 'tris', G[n]['n'], 'v', flush=True); L.append([n, round(x, 2), round(y, 2), z, c])
        import metro as MT
        for n, x, y, z, c, r in MT.places():
            if n not in G: G[n], t = pack(n); tot += t; print(n, t, 'tris', G[n]['n'], 'v', flush=True)
            L.append([n, round(x, 2), round(y, 2), round(z, 3), c, round(r, 2)])
        o = json.dumps(dict(v=1, g=G, m=L), separators=(',', ':')); p = f'{OUT}/game/t/mons.json'; open(p, 'w').write(o); print(p, len(o) // 1000, 'KB', tot, 'tris', len(L))
