"""屋根の形の直し（toits = 屋根）。buildings.py の立体のうち、点群と合わない屋根の面だけを直す。
- 細い切れはしの面が、となりの塔などの高さになって、板のように立っている所 → 合うとなりの面とそろえる
- 点群より 1.5 m 以上高い面 → 点群の高さへ
- 塔・円屋根・とがり屋根（tours.py の表）→ 点群から測った形に入れかえる
- 点群だけから作った増築・ひさし → となりの建物につなぐ。下に地面が見える物は、下を通れる板にする（strips）
立体は「屋根の面が、平面図をすき間なく分けている」形なので、面の高さだけを変えて、壁を作り直す。
使い方: python3 toits.py <並列> X,Y …   → $OUT/toit/X_Y.pkl = {建物の番号: 新しい立体}（charts.py が読む）"""
import sys, os
for k in ('OMP_NUM_THREADS', 'OPENBLAS_NUM_THREADS'): os.environ.setdefault(k, '1')
import math, pickle, time, numpy as np, cv2
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import *
import shapely, shapely.geometry as sg
from shapely.strtree import STRtree
TD = OUT + '/' + os.environ.get('TOIT', 'toit'); BD = OUT + '/bld'; G_ = .001                                # 出力、もとの立体、平面図の細かさ（m）

def _normal(r): q = np.roll(r, -1, 0); c = np.cross(r - r[0], q - r[0]).sum(0); a = np.linalg.norm(c); return c / max(a, 1e-12), a / 2

def split(m):
    """立体 → 屋根の面 [(平面図, (a, b, c))]（高さ = a x + b y + c）、床の面、床の高さ"""
    P, F = [], []; zf = min(float(np.asarray(q[0])[:, 2].min()) for q in m)
    for q in m:
        r = [np.asarray(k, float) for k in q]; n, a = _normal(r[0])
        if a < 1e-5: continue
        if n[2] < -.05: F.append(q); continue
        if n[2] < .02: continue
        g = shapely.set_precision(sg.Polygon(r[0][:, :2], [h[:, :2] for h in r[1:]]), G_); g = g if g.is_valid else shapely.set_precision(g.buffer(0), G_)
        if g.is_empty: continue
        o = r[0].mean(0); pl = (-n[0] / n[2], -n[1] / n[2], float(o @ n) / n[2]); P += [(k, pl) for k in getattr(g, 'geoms', [g]) if k.geom_type == 'Polygon' and k.area > 1e-4]
    return P, F, zf

def _sides(P):
    """平面図の線を細かく分け、左右の面の番号を付ける → 線の両端 (n, 2, 2)、左、右（外 = −1）"""
    g = [p for p, _ in P]; L = shapely.unary_union([p.boundary for p in g]); S = [np.asarray(l.coords) for l in getattr(L, 'geoms', [L]) if l.geom_type == 'LineString']; S = np.concatenate([np.stack([c[:-1], c[1:]], 1) for c in S]); l = np.hypot(*(S[:, 1] - S[:, 0]).T); S = S[l > 2e-3]; l = l[l > 2e-3]; d = (S[:, 1] - S[:, 0]) / l[:, None]; n = np.c_[-d[:, 1], d[:, 0]]; m = S.mean(1); T = STRtree(g); o = []
    for e in (.012, -.012): q = T.query(shapely.points(m + n * e), predicate='intersects'); v = np.full(len(S), -1); v[q[0]] = q[1]; o.append(v)
    return S, o[0], o[1], l

def rebuild(P, F, zf):
    """屋根の面と床から、壁を作り直して立体（面のリスト）にする"""
    by = {}
    for g, p in P: by.setdefault(tuple(np.round(p, 9)), []).append(g)                       # 同じ平面の、となり合う面はつなぐ
    Q = []
    for p, gs in by.items(): u = shapely.set_precision(shapely.unary_union(gs), G_) if len(gs) > 1 else gs[0]; Q += [(k, p) for k in getattr(u, 'geoms', [u]) if k.geom_type == 'Polygon' and k.area > 1e-4]
    S, l, r, _ = _sides(Q); pl = np.array([p for _, p in Q] + [(0., 0., zf)]); z = lambda i, q: (pl[i, :2] * q).sum(1) + pl[i, 2]; M = []
    a, b = S[:, 0], S[:, 1]; za, zb, wa, wb = z(l, a), z(l, b), z(r, a), z(r, b)
    for i in range(len(S)):
        if l[i] == r[i]: continue
        J = [(a[i], b[i], za[i], zb[i], wa[i], wb[i])]; u, v = za[i] - wa[i], zb[i] - wb[i]
        if u * v < 0 and min(abs(u), abs(v)) > .02: t = u / (u - v); c = a[i] + (b[i] - a[i]) * t; h = za[i] + (zb[i] - za[i]) * t; J = [(a[i], c, za[i], h, wa[i], h), (c, b[i], h, zb[i], h, wb[i])]
        for p, q, h0, h1, k0, k1 in J:
            if h0 - k0 + h1 - k1 < 0: p, q, h0, h1, k0, k1 = q, p, k1, k0, h1, h0             # 高い方が左にくるように
            if max(h0 - k0, h1 - k1) < .02: continue
            w = [[*p, k0], [*q, k1]]; w += [[*q, h1]] if h1 - k1 > .003 else []; w += [[*p, h0]] if h0 - k0 > .003 else []
            if len(w) > 2: M.append([np.array(w)])
    for g, p in Q: g = sg.polygon.orient(g, 1); M.append([np.c_[c, c @ np.array(p[:2]) + p[2]] for c in [np.asarray(k.coords)[:-1] for k in [g.exterior] + list(g.interiors)]])
    return M + list(F)

def _samples(g):
    """面の中の点（細い面でも取れるように、小さい面は細かく）"""
    x0, y0, x1, y1 = g.bounds; s = .25 if g.area > 6 else .125 if g.area > .5 else .06; X, Y = np.meshgrid(np.arange(x0 + s / 2, x1, s), np.arange(y0 + s / 2, y1, s)); m = shapely.contains_xy(g, X, Y); q = np.c_[X[m], Y[m]]; return q if len(q) else np.array([g.representative_point().coords[0]])

class Ras:
    """点群の建物の高さ（0.25 m）と、まわり 1 マスの上下の幅。建物の点がなく地面の点がある所は中庭（yard）として地面の高さ、近く（1 m）だけに点がある所はその高さにする"""
    def __init__(s, x0, y0, x1, y1):
        s.x0, s.y1 = math.floor((x0 + E0) / 2) * 2, math.ceil((y1 + N0) / 2) * 2; w = (s.x0, math.floor((y0 + N0) / 2) * 2, math.ceil((x1 + E0) / 2) * 2, s.y1); r = (ras_window('bld', *w) - H0).astype(np.float32); g = (ras_window('gnd', *w) - H0).astype(np.float32); g = cv2.resize(g, (r.shape[1], r.shape[0]), interpolation=cv2.INTER_NEAREST); k = np.ones((3, 3), np.uint8)
        o = (ras_window('oth', *w) - H0).astype(np.float32); gz = np.nanmedian(g) if np.isfinite(g).any() else 0.; b = np.isfinite(r); m = np.isfinite(o) & (o > gz + 2.8) & ~(cv2.dilate(b.astype(np.uint8), k) > 0)      # 「未分類」の点だけがある低い屋根（礼拝堂の張り出しなど）: 1.5 m² より広く、まとまっている所
        t = np.nan_to_num(r, nan=-999) > gz + 12
        if t.any():                                                          # 工事のクレーンなど: 高い所に浮いた小さな固まりで、まわりに同じ高さの屋根がなく、すぐ下に地面が見えている物は、建物の点に数えない
            n_, L, S, _ = cv2.connectedComponentsWithStats(cv2.morphologyEx(t.astype(np.uint8), cv2.MORPH_CLOSE, k), connectivity=8)
            for i in np.flatnonzero(S[1:, 4] < 400) + 1:
                x, y, u, v = S[i, :4]; c = np.s_[max(y - 5, 0):y + v + 5, max(x - 5, 0):x + u + 5]; q = L[c] == i; e = (cv2.dilate(q.astype(np.uint8), np.ones((9, 9), np.uint8)) > 0) & ~q; z = np.median(r[c][q & t[c]]); near = np.nan_to_num(r[c], nan=-999) > z - 6
                if np.isfinite(g[c][q]).mean() >= .25 and near[e].mean() < .04: r[c][q] = np.nan; b[c][q] = False
        if m.any():
            c = cv2.morphologyEx(m.astype(np.uint8), cv2.MORPH_CLOSE, k); c = cv2.morphologyEx(c, cv2.MORPH_OPEN, k); n_, L, S, _ = cv2.connectedComponentsWithStats(c, connectivity=4); big = np.zeros(n_, bool); big[1:] = S[1:, 4] >= 24
            for i in np.flatnonzero(big): big[i] = (lambda v: len(v) > .3 * S[i, 4] and np.percentile(v, 90) - np.percentile(v, 10) < 2.6)(o[(L == i) & m])
            m &= big[L]; r = np.where(m, o, r); b |= m
        s.oth = cv2.dilate((m & ~np.isfinite((ras_window('bld', *w) - H0))).astype(np.uint8), k) > 0                              # ここは下げるためだけに使う（クレーンの腕などを屋根にしない）
        s.raw = r; near = cv2.dilate(b.astype(np.uint8), np.ones((5, 5), np.uint8)) > 0; s.yard = np.isfinite(g) & ~near; q = np.where(b, r, np.where(s.yard, g, np.nan)); ok = np.isfinite(q)
        if ok.any(): d, lab = cv2.distanceTransformWithLabels((~ok).astype(np.uint8), cv2.DIST_L2, 5, labelType=cv2.DIST_LABEL_PIXEL); v = np.zeros(lab.max() + 1, np.float32); v[lab[ok]] = q[ok]; q = np.where(ok, q, np.where(d <= 4.5, v[lab], np.nan))
        s.r = q.astype(np.float32); f = np.isfinite(q); s.hi = cv2.dilate(np.where(f, q, -1e3).astype(np.float32), k); s.lo = cv2.erode(np.where(f, q, 1e3).astype(np.float32), k); s.x0 -= E0; s.y1 -= N0
    def at(s, q):
        i, j = ((s.y1 - q[:, 1]) * 4).astype(int).clip(0, s.r.shape[0] - 1), ((q[:, 0] - s.x0) * 4).astype(int).clip(0, s.r.shape[1] - 1); return s.r[i, j], s.lo[i, j], s.hi[i, j]

def judge(P, R):
    """面ごと: 点群のある割合、点群より高い割合、その高さの差、細さ（m）"""
    o = []
    for g, p in P:
        q = _samples(g); z = q @ np.array(p[:2]) + p[2]; r, lo, hi = R.at(q); v = np.isfinite(r); e = z - hi; o.append((float(v.mean()), float((e[v] > 1.2).mean()) if v.any() else 0., float(np.median(e[v])) if v.any() else 0., 2 * g.area / max(g.length, 1e-6), q, z, r))
    return o

def chop(g, l=1.3):
    """細長い切れはしを、長さ l ごとに切る"""
    r = np.asarray(shapely.minimum_rotated_rectangle(g).exterior.coords)[:4]; e = [r[1] - r[0], r[2] - r[1]]; k = [float(np.hypot(*v)) for v in e]; i = int(k[1] > k[0]); L = k[i]; n = int(math.ceil(L / l))
    if n < 2: return [g]
    o, d, q = r[0] if i == 0 else r[1], e[i] / L, e[1 - i]; c = o + (q / 2 if i == 0 else -(r[1] - r[0]) / 2); m = np.array([-d[1], d[0]]) * (k[1 - i] + 1); out = []
    for t in range(n): a, b = c + d * L * t / n, c + d * L * (t + 1) / n; a = a - d if t == 0 else a; b = b + d if t == n - 1 else b; u = shapely.set_precision(g.intersection(sg.Polygon([a - m, b - m, b + m, a + m])), G_); out += [v for v in getattr(u, 'geoms', [u]) if v.geom_type == 'Polygon' and v.area > 1e-4]
    return out

def slim(P, w=.45):
    """面を、本体と、細くのびた切れはし（幅 2w より細い所）に分ける"""
    o = []
    for g, p in P:
        c = g.buffer(-w, join_style='mitre').buffer(w + .01, join_style='mitre').intersection(g); c = shapely.set_precision(c, G_); r = shapely.set_precision(g.difference(c), G_) if not c.is_empty else g; k = [q for q in getattr(r, 'geoms', [r]) if q.geom_type == 'Polygon' and q.area > .04]
        if c.is_empty: o += [(v, p) for v in chop(g)]; continue
        if not k: o.append((g, p)); continue
        c = shapely.set_precision(g.difference(shapely.unary_union(k)), G_); o += [(q, p) for q in list(getattr(c, 'geoms', [c])) + [v for q in k for v in chop(q)] if q.geom_type == 'Polygon' and q.area > 1e-4]
    return o

def fix(P, R):
    """点群と合わない面の高さを直す → (新しい P, 直した面の数)"""
    P = slim(P); n = 0; done = set()
    for _ in range(3):
        J = judge(P, R); S, l, r, w = _sides(P); B = {}
        for a, b, c in zip(l, r, w):
            if a >= 0 and b >= 0 and a != b: B.setdefault(int(a), {}); B.setdefault(int(b), {}); B[int(a)][int(b)] = B[int(a)].get(int(b), 0) + c; B[int(b)][int(a)] = B[int(b)].get(int(a), 0) + c
        zat = lambda j, q: q @ np.array(P[j][1][:2]) + P[j][1][2]; bad = []
        for i, (v, ex, d, t, q, z, _) in enumerate(J):
            if i in done: continue
            if v >= .25 and ex > .6 and d > 1.5: bad.append(i)
            elif v < .25 and t < 1. and B.get(i):                                              # 点群のない細い面: まわりの面の多くが 2 m 以上低い
                low = sum(c for j, c in B[i].items() if np.median(z - zat(j, q)) > 2.); bad.append(i) if low > .5 * sum(B[i].values()) else None
        if not bad: break
        ch = 0
        for i in bad:
            v, ex, d, t, q, z, r_ = J[i]; ok = np.isfinite(r_); C = []
            for j, c in B.get(i, {}).items():
                if j in bad or c < min(.8, .12 * P[i][0].length): continue
                zj = zat(j, q); dv = float(np.median(np.abs(zj[ok] - r_[ok]))) if v >= .25 else max(0., float(np.median(zj - z))) + 0.; C.append((dv - .15 * min(c / P[i][0].length, .5) * 4 if v >= .25 else -c + 9 * (np.median(z - zj) < 1.), dv, P[j][1]))
            C.sort(key=lambda k: k[0]); new = C[0][2] if C and (v < .25 or C[0][1] < 1.) else None
            if new is None and v >= .4 and t > .4: new = (0., 0., float(np.median(r_[ok])))
            if new is None and C: new = C[0][2]
            if new is None: done.add(i); continue
            if np.median(q @ np.array(new[:2]) + new[2] - z) > -.8: done.add(i); continue        # 低くならないなら、さわらない
            P[i] = (P[i][0], new); n += 1; ch += 1
        if not ch: break
    return P, n

def _raster(P, R):
    """面の番号と高さを、点群と同じ 0.25 m のマスに描く（重なりは高い方）"""
    h, w = R.r.shape; Z = np.full((h, w), -99, np.float32); I = np.full((h, w), -1, np.int32)
    for i, (g, p) in enumerate(P):
        b = g.bounds; u0, v0, u1, v1 = max(int((b[0] - R.x0) * 4) - 1, 0), max(int((R.y1 - b[3]) * 4) - 1, 0), min(int((b[2] - R.x0) * 4) + 2, w), min(int((R.y1 - b[1]) * 4) + 2, h)
        if u1 <= u0 or v1 <= v0: continue
        m = np.zeros((v1 - v0, u1 - u0), np.uint8); cv2.fillPoly(m, [np.round((np.asarray(k.coords) * [4, -4] + [-R.x0 * 4 - u0, R.y1 * 4 - v0]) * 16).astype(np.int32) - 8 for k in [g.exterior] + list(g.interiors)], 1, shift=4)
        yy, xx = np.mgrid[v0:v1, u0:u1]; z = p[0] * ((xx + .5) / 4 + R.x0) + p[1] * (R.y1 - (yy + .5) / 4) + p[2]; q = Z[v0:v1, u0:u1]; k = (m > 0) & (z > q); q[k] = z[k]; I[v0:v1, u0:u1][k] = i
    return Z, I

def plane(q, z, tol=.12):
    """点 q (x, y)・高さ z に合う平面（外れた点は捨てる） → (a, b, c), 合う点の割合"""
    c = q.mean(0); A = np.c_[q - c, np.ones(len(q))]; w = np.ones(len(q)); t = np.array([0, 0, np.median(z)])
    for _ in range(12):
        if len(q) > 11: W = w[:, None]; t = np.linalg.lstsq(np.vstack([A * W, np.diag([.6, .6, 0.])]), np.r_[z * w, 0, 0, 0], rcond=None)[0]
        e = np.abs(A @ t - z); w = 1 / np.sqrt(1 + (e / tol) ** 2)
    return (float(t[0]), float(t[1]), float(t[2] - t[:2] @ c)), float((e < .3).mean())

def poly_of(m, R, tol=.22):
    """マスの集まり → 平面図の多角形（角ばった形へ）"""
    c, h = cv2.findContours(cv2.resize(m.astype(np.uint8), None, fx=4, fy=4, interpolation=cv2.INTER_NEAREST), cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE); o = []
    for k in c:
        k = cv2.approxPolyDP(k, tol * 16, True)[:, 0]
        if len(k) > 2: g = sg.Polygon(np.c_[R.x0 + (k[:, 0] + .5) / 16, R.y1 - (k[:, 1] + .5) / 16]).buffer(0); o += [q for q in getattr(g, 'geoms', [g]) if q.geom_type == 'Polygon']
    return o

def carve(P, R, amin=1.2, dz=1.3, dbg=None):
    """面の一部だけが点群と合わない所を切り出し、点群に合う平面か、となりの面の高さにする → (新しい P, 直した所の数)"""
    P = list(P); n = 0
    for sign in (1, -1):
        Z, I = _raster(P, R); ref = R.hi if sign > 0 else R.lo; v = np.isfinite(R.r) & (I >= 0) & (np.abs(ref) < 900); M = v & (True if sign > 0 else ~R.oth) & ((Z - ref) * sign > dz)
        M = cv2.morphologyEx(M.astype(np.uint8), cv2.MORPH_CLOSE, np.ones((3, 3), np.uint8)) & (I >= 0); M = cv2.morphologyEx(M, cv2.MORPH_OPEN, np.ones((3, 3) if sign > 0 else (4, 4), np.uint8)); c, lab, st, _ = cv2.connectedComponentsWithStats(M, connectivity=4); G = []
        for i in range(1, c):
            if st[i, 4] / 16 < (amin if sign > 0 else 2.2): continue
            x, y, w, h = st[i, :4]; m = lab[y:y + h, x:x + w] == i; j = np.argwhere(m) + (y, x); r = R.r[j[:, 0], j[:, 1]]; ok = np.isfinite(r); q = np.c_[R.x0 + (j[:, 1] + .5) / 4, R.y1 - (j[:, 0] + .5) / 4]
            if ok.sum() < 8: continue
            q, r = q[ok], r[ok]; p, fit = plane(q, r)
            if sign < 0:                                                      # 上に足す物: 高さがそろわない物（木・アンテナ・クレーン）は足さない
                if fit < .55 or np.hypot(p[0], p[1]) > 2.5: continue
            else:                                                             # 下げる所: となりの面のどれかが合うなら、その面をのばす
                ids = np.unique(I[max(y - 2, 0):y + h + 2, max(x - 2, 0):x + w + 2]); best = min(((float(np.median(np.abs(q @ np.array(P[k][1][:2]) + P[k][1][2] - r))), k) for k in ids if k >= 0), default=(9, -1))
                if best[0] < .35: p = P[best[1]][1]
                elif fit < .4: p = (0., 0., float(np.median(r)))
            mm = np.zeros((R.r.shape), np.uint8); mm[y:y + h, x:x + w] = m; yd = R.yard[j[:, 0], j[:, 1]].mean() > .5; mm = cv2.dilate(mm, np.ones((3, 3), np.uint8)) if sign > 0 and not yd else mm; sub = mm[max(y - 2, 0):y + h + 2, max(x - 2, 0):x + w + 2]; R2 = type('q', (), dict(x0=R.x0 + max(x - 2, 0) / 4, y1=R.y1 - max(y - 2, 0) / 4)); G += [(g, p) for g in poly_of(sub, R2) if g.area > .8 * amin]
        for g, p in G:
            g = shapely.set_precision(g.buffer(0), G_); Q = []; hit = 0; got = []
            for f, pf in P:
                if not f.intersects(g): Q.append((f, pf)); continue
                a = shapely.set_precision(f.intersection(g), G_)
                if a.area < .02: Q.append((f, pf)); continue
                b = shapely.set_precision(f.difference(a), G_); Q += [(k, pf) for k in getattr(b, 'geoms', [b]) if k.geom_type == 'Polygon' and k.area > 1e-4]; got += [k for k in getattr(a, 'geoms', [a]) if k.geom_type == 'Polygon' and k.area > 1e-4]; hit = 1
            if hit: P = Q + [(k, p) for k in got]; n += 1; dbg is not None and dbg.append((sign, g.area, g.centroid.x, g.centroid.y, p))
    return P, n

def one(rec, TO, dbg=None):
    """1 つの建物 → (新しい立体の一覧, 直した所の数)"""
    ms = []; ch = 0; XT = []; b = shapely.from_wkb(rec['poly']).bounds; b = (b[0] - E0, b[1] - N0, b[2] - E0, b[3] - N0); R = Ras(b[0] - 2, b[1] - 2, b[2] + 2, b[3] + 2); tw = TO.near(*b)
    for m in rec['meshes']:
        P, F, zf = split(m)
        if not P: ms.append(m); continue
        Q, n = fix(P, R); Q, c = carve(Q, R, dbg=dbg); n += c; X = []
        for T in tw: Q, x, c = TO.insert(Q, T, zf); X += x; n += c
        ms.append(rebuild(Q, F, zf) if n else m); XT += X; ch += n
    return (ms + XT, len(ms)), ch                                             # 塔の張り出しなどは後ろに置く

def _poly(r): g = shapely.from_wkb(r['poly']); return shapely.transform(g, lambda q: q - np.array([E0, N0])).buffer(0)

_N = {}
def strips(X, Y, L, out, dbg=None):
    """点群だけから作った箱（台帳にない増築・ひさし・屋根の張り出し）を、となりの建物につなぐ。作る時に外形から 1 m はなしてあるので、そのままだと細いすき間があく。
    下に地面の点が見えている細い物は、地面までの箱ではなく、下を通れる板（canopy.py の「張り出し」）にする → 直した数"""
    I = [k for k, r in enumerate(L) if (r.get('attr') or {}).get('src') == 'lid' and r.get('meshes')]
    if not I: return 0
    import ghosts as GH, canopy as CN; G = []; n = 0
    for i in (-250, 0, 250):
        for j in (-250, 0, 250):
            f = f'{BD}/{X + i}_{Y + j}.pkl'; k = (X + i, Y + j)
            if k not in _N: _N[k] = [_poly(r) for r in (L if i == j == 0 else pickle.load(open(f, 'rb'))) if r.get('meshes') and (r.get('attr') or {}).get('src') != 'lid'] if os.path.exists(f) else []
            G += _N[k]
    for k in list(_N)[:-60]: _N.pop(k)
    if not G: return 0
    T = STRtree(G); J = dict(join_style='mitre', mitre_limit=2.)
    for k in I:
        rec = L[k]; p = _poly(rec); q = [G[i] for i in T.query(p.buffer(1.5), predicate='intersects')]
        if not q or GH.hit(dict(rec, key=(X, Y, k))) or CN.which(dict(rec, key=(X, Y, k))) is not None: continue
        ms, nm = out[k][:2] if k in out else (rec['meshes'], len(rec['meshes'])); N = shapely.unary_union(q).buffer(.02, **J).buffer(-.02, **J); b = p.bounds; R = Ras(b[0] - 3, b[1] - 3, b[2] + 3, b[3] + 3)
        A = p.buffer(1.45, **J).intersection(N.buffer(1.45, **J)).difference(shapely.union_all([N, p])).buffer(-.06, **J).buffer(.06, **J); P, F, zf = split(ms[0]); fill = []
        if not P: continue
        for g in getattr(A, 'geoms', [A]):
            if g.geom_type != 'Polygon' or g.area < .2 or g.distance(p) > .1 or g.distance(N) > .1: continue
            s = _samples(g); i = STRtree([f for f, _ in P]).nearest(shapely.points(s)); pl = np.array([P[a][1] for a in i]); z = (pl[:, :2] * s).sum(1) + pl[:, 2]; r = R.at(s)[0]
            if np.mean(np.nan_to_num(r, nan=-999) > z - .9) > .5: fill.append(g)                 # すき間の所も屋根が続いている（または、となりの軒の下）
        q = []; rest = shapely.unary_union(fill).buffer(.02, **J) if fill else None
        for f, pl in sorted(P, key=lambda v: -v[0].area):
            if rest is not None and not rest.is_empty: t = f.buffer(1.7, **J).intersection(rest).difference(shapely.unary_union([g for g, _ in P if g is not f])); f = shapely.set_precision(shapely.unary_union([f, t.buffer(.01)]).difference(N).buffer(0), G_); rest = rest.difference(t.buffer(.03))
            q += [(g, pl) for g in getattr(f, 'geoms', [f]) if g.geom_type == 'Polygon' and g.area > .02]
        for a in range(len(q)):                                                                # 面どうしの重なりをなくす
            f = shapely.set_precision(q[a][0].difference(shapely.unary_union([g for g, _ in q[:a]])), G_) if a else q[a][0]; f = max((g for g in getattr(f, 'geoms', [f]) if g.geom_type == 'Polygon'), key=lambda g: g.area, default=None); q[a] = (f if f is not None else sg.Polygon(), q[a][1])
        q = [v for v in q if not v[0].is_empty and v[0].area > .02]; U = shapely.unary_union([f.buffer(.004, **J) for f, _ in q]).buffer(-.004, **J); w = 2 * p.area / p.length; e = p.buffer(-.25); s = _samples(e if not e.is_empty else p)
        g = ras_window('gnd', int(b[0] + E0) // 2 * 2 - 4, int(b[1] + N0) // 2 * 2 - 4, int(b[2] + E0) // 2 * 2 + 6, int(b[3] + N0) // 2 * 2 + 6) - H0; v = g[(((int(b[3] + N0) // 2 * 2 + 6 - N0) - s[:, 1]) * 2).astype(int).clip(0, g.shape[0] - 1), ((s[:, 0] - (int(b[0] + E0) // 2 * 2 - 4 - E0)) * 2).astype(int).clip(0, g.shape[1] - 1)]; fr = float(np.isfinite(v).mean())
        zt = sum((pl[0] * f.centroid.x + pl[1] * f.centroid.y + pl[2]) * f.area for f, pl in q) / sum(f.area for f, _ in q); zg = float(np.nanmedian(v)) if fr > 0 else zt; over = (fr >= .4 or fr >= .25 and w < 2.2 and zt - zg > 5) and zt - zg >= 2.6 and w < 4.6 and p.boundary.intersection(N.buffer(1.5)).length > .25 * p.length
        if dbg is not None: dbg.append((k, round(p.centroid.x, 1), round(p.centroid.y, 1), 'fill', round(sum(f.area for f in fill), 1), 'over' if over else '-', round(fr, 2), round(zt - zg, 1), round(w, 2)))
        if not fill and not over: continue
        x = dict(poly=shapely.to_wkb(shapely.transform(U, lambda v: v + np.array([E0, N0]))), strip=1); c = p.centroid
        if over: x['cano'] = dict(at=[round(c.x, 1), round(c.y, 1)], t=.4 if zt - zg > 4.5 else .25, w=.1, posts=[], under=[128, 122, 112], auto=1, F=[(shapely.to_wkb(f), pl) for f, pl in q], zg=zg)
        out[k] = ([rebuild(q, [], zf)] + list(ms[1:]), nm, x); n += 1
    return n

def cell(a, dbg=None):
    X, Y = a; t0 = time.time(); f = f'{BD}/{X}_{Y}.pkl'; os.makedirs(TD, exist_ok=True)
    if not os.path.exists(f): return X, Y, 'no file'
    import tours as TO; L = pickle.load(open(f, 'rb')); out = {}; nf = 0
    for k, rec in enumerate(L):
        if not rec.get('meshes'): continue
        try: ms, ch = one(rec, TO, dbg)
        except Exception as e: print('NG', X, Y, k, type(e).__name__, str(e)[:90], flush=True); continue
        if ch: out[k] = ms; nf += ch
    try: ns = strips(X, Y, L, out)
    except Exception as e: ns = 'NG ' + type(e).__name__ + ' ' + str(e)[:90]
    p = f'{TD}/{X}_{Y}.pkl'; t = f'{p}.{os.getpid()}'; pickle.dump(out, open(t, 'wb'), protocol=4); os.replace(t, p); return X, Y, 'buildings', len(L), 'fixed', len(out), 'faces', nf, 'strips', ns, round(time.time() - t0, 1), 's'

_C = {}
def load(X, Y):
    if (X, Y) not in _C: p = f'{TD}/{X}_{Y}.pkl'; _C[(X, Y)] = pickle.load(open(p, 'rb')) if os.path.exists(p) else {}
    return _C[(X, Y)]

def swap(r):
    """charts.py から: 直した立体があれば入れかえる"""
    X, Y, k = r['key'][:3]
    if not isinstance(k, int): return r
    m = load(X, Y).get(k)
    if m is not None: r = dict(r, meshes=m[0], xm=m[1], **(m[2] if len(m) > 2 else {}))
    return r

if __name__ == '__main__':
    from multiprocessing import Pool
    J = [tuple(map(int, a.split(','))) for a in sys.argv[2:]]
    with Pool(int(sys.argv[1])) as p:
        for r in p.imap_unordered(cell, J): print(*r, flush=True)
