"""壁（チャート）に本物の写真を貼る。
1 枚の壁を見ている複数の 360° 写真を正面向きに直し（小さい写真で位置合わせと選別）、
なるべく 1 枚の写真を主役にして、車・人・木・柱で隠れた所だけを別の写真で補い、1 枚の絵にする。"""
import sys, os, json, numpy as np, cv2, time, math, warnings
from collections import OrderedDict
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import *
import panolib as PL, civil, charts as CH
from embreex import rtcore_scene as rtcs
from embreex.mesh_construction import TriangleMesh
import maxflow
from maxflow.fastmin import aexpansion_grid
cv2.setNumThreads(1)
# 壁でない度合い（Cityscapes の 19 クラス）。10 = 空
BAD = np.ones(20, np.float32); BAD[[2, 3, 4]] = 0; BAD[3] = .15; BAD[4] = .3; BAD[1] = .8; BAD[0] = .9; BAD[8] = .9
DL = 12.                                                        # 位置合わせと選別に使う細かさ（px/m）

_POSE = None
def level(ids, C, kind):
    """橋の下（上）を通る写真は、高さの地図では橋の上（下の道）の高さになってしまう。続けて撮った写真の中で急に 3〜10 m とぶ所をさがし、前後の高さをつないで直す → 直した高さ, 直した印"""
    import datetime
    K = PL.panos(); t = np.array([datetime.datetime.fromisoformat(K['M'][K['idx'][i]]['t'].replace('Z', '+00:00')).timestamp() for i in ids]); z = C[:, 2].copy(); fix = np.zeros(len(z), bool); o = np.lexsort((t, kind)); a = 0
    while a < len(o):
        b = a
        while b + 1 < len(o) and kind[o[b + 1]] == kind[o[a]] and t[o[b + 1]] - t[o[b]] <= 6 and np.hypot(*(C[o[b + 1], :2] - C[o[b], :2])) < 45: b += 1
        q = o[a:b + 1]; a = b + 1
        if len(q) < 3: continue
        d = np.hypot(*np.diff(C[q, :2], axis=0).T); h = C[q, 2]; s = np.r_[0, np.cumsum(d)]; cut = np.flatnonzero(np.abs(np.diff(h)) > np.maximum(1.2, .16 * d + .8))
        if not len(cut): continue
        G = [(i, j) for i, j in zip(np.r_[0, cut + 1], np.r_[cut, len(q) - 1])]; W = [j - i + 1 for i, j in G]; best, back = list(W), [-1] * len(G)      # 高さが続く組をつなぎ、いちばん多くの写真が入る道をえらぶ
        for n, (i, j) in enumerate(G):
            for m in range(n):
                g = s[i] - s[G[m][1]]
                if g < 160 and abs(h[i] - h[G[m][1]]) < .07 * g + .9 and best[m] + W[n] > best[n]: best[n], back[n] = best[m] + W[n], m
        n = int(np.argmax(best)); ok = np.zeros(len(q), bool)
        while n >= 0: ok[G[n][0]:G[n][1] + 1] = True; n = back[n]
        i0, i1 = np.flatnonzero(ok)[[0, -1]]; bad = np.flatnonzero(~ok); bad = bad[(bad > i0) & (bad < i1)]
        z[q[bad]] = np.interp(s[bad], s[ok], h[ok]); fix[q[bad]] = True
    return z, fix

def poses():
    """補正済みの姿勢: ids, C (n,3), R (n,3,3), use（使えるか）, w（信頼度）, kind"""
    global _POSE
    if _POSE is None:
        import pickle
        cf, key = OUT + '/pose/cache6.pkl', [6] + [(f, os.path.getmtime(f)) for f in (OUT + '/pose/final.json', OUT + '/pose/pontneuf.json', OUT + '/panos.pkl') if os.path.exists(f)]      # 地面の高さとの照らし合わせに1分以上かかるので、結果をとっておく
        if os.path.exists(cf):
            q = pickle.load(open(cf, 'rb'))
            if q['key'] == key: _POSE = q['p']; return _POSE
        F = json.load(open(OUT + '/pose/final.json')); ids = list(F); kind = np.array([F[i]['kind'] for i in ids]); good = np.array([F[i]['good'] for i in ids]); us = np.array([F[i]['us'] for i in ids])
        X = kind == 'X'; use = np.where(X, us[:, :2].max(1) < .7, good); w = np.where(X, np.where(good, 1., .85), .70); s_, d2 = np.array([F[i].get('s', .15) for i in ids]), np.array([F[i].get('d2', 0.) for i in ids]); w = np.where(X, w, np.where((s_ > .25) | (d2 > 9), .58, np.where((s_ < .12) & (d2 < 3), .74, .68))); near = ~X & ~use & (us[:, :2].max(1) < 1.4) & (us[:, 3] < 5)      # near: 位置が 1 m ほどずれているかもしれない写真（ほかに写真のない壁にだけ使う）
        ex = OUT + '/pose/pontneuf.json'                                      # 目印に合わせて直した写真（ポン・ヌフ）
        if os.path.exists(ex):
            K = PL.panos()
            J = json.load(open(ex)); gz = dict(zip(J, ground_at([v[0][0] for v in J.values()], [v[0][1] for v in J.values()])))
            for i, (C, R, _) in J.items():
                if K['kind'][K['idx'][i]] == 'X' and abs(C[2] - gz[i] - 2.285) > .2: continue        # 撮影車の高さは決まっている。合わないものは元の姿勢のまま
                if i in F: F[i].update(C=C, R=R); j = ids.index(i); use[j] = True; w[j] = 1.
                else: F[i] = dict(C=C, R=R); ids.append(i); kd = K['kind'][K['idx'][i]]; kind = np.append(kind, kd); use = np.append(use, True); w = np.append(w, 1.); near = np.append(near, False)
            X = kind == 'X'
        C = np.array([F[i]['C'] for i in ids]); dz = C[:, 2] - ground_at(C[:, 0], C[:, 1]) - np.where(X, 2.285, 1.9); C[:, 2], fx = level(ids, C, kind); hz = (np.abs(np.nan_to_num(dz)) > np.where(X, .3, .55)) & ~fx; near = near & ~hz & ~use; use = use & ~hz      # 地面からの高さがおかしい写真は使わない
        im = kind == 'imaj'; near = near | im & use; use = use & ~im                           # imaj（42 枚）は色が強すぎて（水色・桃色にかぶる）白く飛ぶので、ほかに写真のない壁にだけ使う
        _POSE = dict(ids=ids, C=C - np.array([E0, N0, H0]), R=np.array([F[i]['R'] for i in ids]).reshape(-1, 3, 3), use=use, near=near, w=w, kind=kind, s=np.array([F[i].get('s', .15) for i in ids]) * np.where(X, 0, 1) + np.where(X, .08, 0), f=np.where(X, 1074., np.where(kind == 'imaj', 900., 700.)))
        t = cf + '.%d' % os.getpid(); pickle.dump(dict(key=key, p=_POSE), open(t, 'wb')); os.replace(t, cf)
    return _POSE

def fill_nan(g):
    m = np.isnan(g)
    if not m.any(): return g
    if m.all(): return np.zeros_like(g) + H0 + 15
    from scipy.ndimage import distance_transform_edt
    i = distance_transform_edt(m, return_distances=False, return_indices=True); return g[tuple(i)]

class Scene:
    """見通しの判定用: 建物 + 地面"""
    def __init__(s, B, X, Y, m=80, T0=250, st=2):
        s.a = (B, X, Y); s._far = None; T = [b['T'] for b in B if len(b['T']) and not CH.rail(b)]; x0, y0, x1, y1 = X - m, Y - m, X + T0 + m, Y + T0 + m
        g = fill_nan(ras_window('gnd', x0, y0, x1, y1)[::st, ::st]); n, k = g.shape; s.g = g - H0; s.x0, s.y1, s.k = x0 - E0, y1 - N0, st * .5
        xs = s.x0 + .25 + np.arange(k) * s.k; ys = s.y1 - .25 - np.arange(n) * s.k; XX, YY = np.meshgrid(xs, ys); s.g = civil.shape_ground(XX, YY, s.g.astype(np.float32), cut=1.2)[0]; V = np.stack([XX, YY, s.g], -1).astype(np.float32)
        a, b, c, d = V[:-1, :-1], V[:-1, 1:], V[1:, :-1], V[1:, 1:]; T += [np.stack([a, c, b], -2).reshape(-1, 3, 3), np.stack([b, c, d], -2).reshape(-1, 3, 3)]
        import saintpierre as SP; T += SP.screen(x0 - E0, y0 - N0, x1 - E0, y1 - N0)
        s.tri = np.concatenate(T).astype(np.float32); s.sc = rtcs.EmbreeScene(); s.mesh = TriangleMesh(s.sc, s.tri)
    def ground(s, x, y):
        u = np.clip((x - s.x0 - .25) / s.k, 0, s.g.shape[1] - 1.01); v = np.clip((s.y1 - .25 - y) / s.k, 0, s.g.shape[0] - 1.01); i, j = v.astype(int), u.astype(int); a, b = v - i, u - j; g = s.g
        return (g[i, j] * (1 - a) + g[i + 1, j] * a) * (1 - b) + (g[i, j + 1] * (1 - a) + g[i + 1, j + 1] * a) * b
    def front(s, c, Q, N, d=.4):
        """壁 c のすぐ前の地面の高さ。岸壁・擁壁は、1 m の格子が壁の向こうの低い（高い）地面と混ざらない所（1.45 m 前）で測る"""
        k = 1.45 if (s.a[0][c['b']]['rec'].get('attr') or {}).get('src') == 'civ' else d; return s.ground(Q[:, 0] + N[:, 0] * k, Q[:, 1] + N[:, 1] * k)
    def far(s):
        """対岸など遠くの写真のための、広い範囲"""
        if s._far is None: s._far = Scene(*s.a, m=250, st=4); slim()
        return s._far
    def blocked(s, P, C, eps=.35):
        d = C - P; L = np.linalg.norm(d, axis=1); d = d / L[:, None]; o = P + d * eps
        r = s.sc.run(o.astype(np.float32), d.astype(np.float32), query='OCCLUDED', dists=(L - eps).astype(np.float32)); return r == 0

class Pyr(list):
    """写真と、その半分・4 分の 1 …の絵。小さい絵は、使うときに初めて作る"""
    def __init__(s, im):
        n = 1; w = im.shape[1]
        while w > 1300: w = (w + 1) // 2; n += 1
        super().__init__([im] + [None] * (n - 1))
    def __getitem__(s, l):
        if list.__getitem__(s, l) is None: s[l] = cv2.pyrDown(s[l - 1])
        return list.__getitem__(s, l)
    def size(s): return sum(a.nbytes for a in list.__iter__(s) if a is not None)

class Images:
    """写真の使い回し。sd = 2048 px、hd = X は半分（6752 px）、ほかはそのまま。hd と full は、合わせて nhd × 91 MB まで置いておく"""
    def __init__(s, nsd=160, nhd=10): s.P = PL.panos(); s.c = dict(sd=OrderedDict(), hd=OrderedDict()); s.c['full'] = s.c['hd']; s.n = dict(sd=nsd, hd=nhd); s.b = OrderedDict()
    def meta(s, pid): return s.P['M'][s.P['idx'][pid]]
    def bad(s, pid):
        if pid in s.b: return s.b[pid]
        q = f"{PL.SEG}/{pid[:2]}/{pid}.png"; sg = cv2.imread(q, cv2.IMREAD_UNCHANGED); full = np.full((PL.SEG_W // 2, PL.SEG_W), 10, np.uint8); full[PL.SEG_Y0 + PL.SEG_H:] = 13
        if sg is not None: full[PL.SEG_Y0:PL.SEG_Y0 + PL.SEG_H] = sg
        sm = PL.self_mask(s.P['kind'][s.P['idx'][pid]], m=s.meta(pid)); b = np.maximum(BAD[full], sm); k3 = np.ones((3, 3), np.uint8); b = cv2.dilate(b, k3); sky = cv2.dilate((full == 10).astype(np.uint8), k3); mov = cv2.dilate(((full >= 11) | (sm > .5)).astype(np.uint8), np.ones((5, 5), np.uint8)); r = (np.round(b * 255).astype(np.uint8), sky * 255, mov * 255)
        s.b[pid] = r
        while len(s.b) > s.n['sd']: s.b.popitem(last=False)
        return r
    def get(s, pid, kind):
        D = s.c[kind]; key = pid if kind == 'sd' else (pid, kind)
        if key in D: D.move_to_end(key); return D[key]
        m = s.meta(pid); f = PL.get_pano(m, 'hd' if kind == 'full' else kind); im = cv2.imread(f, cv2.IMREAD_REDUCED_COLOR_2 if m['cam'] == 'X' and kind == 'hd' else cv2.IMREAD_COLOR) if f else None
        D[key] = im = None if im is None else Pyr(im)
        while len(D) > 1 and (len(D) > s.n['sd'] if kind == 'sd' else len(D) > 2 and sum(q.size() for q in D.values() if q) > s.n['hd'] * 91e6): D.popitem(last=False)
        return im
    def has(s, pid, kind): return (pid if kind == 'sd' else (pid, kind)) in s.c[kind]

def chart_points(c, S, Z, off=0.0):
    """チャートの座標 (S, Z) → 世界の点（原点 E0,N0,H0）と外向きの法線。off = 外向きに動かす量"""
    seg = c['seg']; e = np.array([g[1] for g in seg[:-1]]) if len(seg) > 1 else np.zeros(0); k = np.searchsorted(e, S, side='right')
    A = np.array([g[2] for g in seg]); D = np.array([g[3] for g in seg]); N = np.array([g[4] for g in seg]); s0 = np.array([g[0] for g in seg])
    P = A[k] + D[k] * (S - s0[k])[..., None] + N[k] * off
    return np.concatenate([P, Z[..., None]], -1), N[k]

def rect(c, C, R, pyr, D, w, h, z1, off, shift=(0., 0.), step=16, H=None):
    """チャートを D px/m の正面の絵にする。投影は粗い格子で計算して補間する。H = 絵の中の追加の射影変換（出力 → 補正前）"""
    gx = np.arange(0, w + step, step, dtype=np.float64); gy = np.arange(0, h + step, step, dtype=np.float64); gx, gy = np.meshgrid(gx, gy); px, py = gx + shift[0], gy + shift[1]
    if H is not None: q = H[2, 0] * px + H[2, 1] * py + H[2, 2]; px, py = (H[0, 0] * px + H[0, 1] * py + H[0, 2]) / q, (H[1, 0] * px + H[1, 1] * py + H[1, 2]) / q
    P, _ = chart_points(c, px / D, z1 - py / D, off); d = (P - C) @ R; r = np.linalg.norm(d, axis=-1); lon = np.arctan2(d[..., 0], d[..., 1]); lat = np.arcsin(np.clip(d[..., 2] / np.maximum(r, 1e-6), -1, 1))
    m = lon[lon.shape[0] // 2, lon.shape[1] // 2]; lon = m + (lon - m + np.pi) % (2 * np.pi) - np.pi; W0 = pyr[0].shape[1]; u = (lon / (2 * np.pi) + .5) * W0; v = (.5 - lat / np.pi) * W0 / 2
    sc = np.median(np.hypot(np.diff(u, axis=1), np.diff(v, axis=1))) / step; l = int(np.clip(np.floor(math.log2(max(sc, 1e-3)) + .4), 0, len(pyr) - 1)); im = pyr[l]; k = im.shape[1] / W0
    M = np.float32([[1 / step, 0, 0], [0, 1 / step, 0]]); fl = cv2.INTER_LINEAR | cv2.WARP_INVERSE_MAP
    mu = cv2.warpAffine((u * k - .5).astype(np.float32), M, (w, h), flags=fl, borderMode=cv2.BORDER_REPLICATE); mv = cv2.warpAffine((v * k - .5).astype(np.float32), M, (w, h), flags=fl, borderMode=cv2.BORDER_REPLICATE)
    return cv2.remap(im, mu, mv, cv2.INTER_LINEAR, borderMode=cv2.BORDER_WRAP)

def hp(g, s=5):
    g = g.astype(np.float32); g = cv2.cvtColor(g, cv2.COLOR_BGR2GRAY) if g.ndim == 3 else g; d = g - cv2.GaussianBlur(g, (0, 0), s); return d / np.sqrt(cv2.GaussianBlur(d * d, (0, 0), s * 2) + 6)

def ncc(a, b, m):
    x, y = a[m], b[m]; x = x - x.mean(); y = y - y.mean(); return float((x * y).sum() / math.sqrt((x * x).sum() * (y * y).sum() + 1e-9))

def grid_pts(c, scene):
    """見通しを調べる格子点。z は地面の線から上端まで"""
    L = c['len']; zb, zt = c['z0'], c['z1']; ns = max(3, int(L / 1.6)); nz = max(3, int((zt - zb) / 2.0)); s = (np.arange(ns) + .5) / ns * L; z = zb + (np.arange(nz) + .5) / nz * (zt - zb); S, Z = np.meshgrid(s, z)
    Q, N = chart_points(c, S.ravel(), Z.ravel(), 0.); return Q, np.c_[N, np.zeros(len(N))], (nz, ns)

def lowest(vis, up, shp):
    """地面より下の点の見通しを、すぐ上の段から写す"""
    v, u = vis.reshape(shp), up.reshape(shp)
    for k in range(shp[0] - 2, -1, -1): v[k] |= ~u[k] & v[k + 1]

def libre(c, i, shp, img):
    """写真 i で、壁の升目 shp のうち、木・車・人に隠れていない割合（0〜1、下から上の順）"""
    P = poses(); w, h = max(4, int(c['len'] * 2)), max(4, int((c['z1'] - c['z0']) * 2)); return cv2.resize((rect(c, P['C'][i], P['R'][i], [img.bad(P['ids'][i])[0]], 2., w, h, c['z1'], 0, step=8) < 100).astype(np.float32), (shp[1], shp[0]), interpolation=cv2.INTER_AREA)[::-1].ravel()

def pick_far(c, scene, D, near, img, rmax=260.):
    """近くの写真で足りない壁を、遠く（川の対岸など）の写真で補う。白とびした写真は使わない"""
    hb = CH.holy(scene.a[0][c['b']])                                          # 教会は、写真のない壁が目立つ（無地になる）ので、一部しか見えない写真も使う
    if c['area'] < (12 if hb else 25) or c['z1'] - c['z0'] < 3.5 or 'only' in (c.get('opt') or {}): return []
    Q, N, shp = grid_pts(c, scene); up = Q[:, 2] > scene.front(c, Q, N, .5) + .1; seen = np.zeros(len(Q), bool); P = poses(); C = P['C']; w, h = max(4, int(c['len'] * 2)), max(4, int((c['z1'] - c['z0']) * 2))
    for i, _, v in near:
        seen |= v.ravel() & (libre(c, i, shp, img) > .5)
    if not up.any() or seen[up].mean() > (.8 if hb else .5): return []
    mid = Q.mean(0); d = C - mid; r = np.hypot(d[:, 0], d[:, 1]); cs = (d[:, :2] @ N[len(N) // 2][:2]) / np.maximum(r, 1); ff = np.where(P['kind'] == 'X', 2149., P['f']); dn = np.where((r > 25) & (r < rmax) & (cs > .3) & P['use'], ff / np.maximum(r, 1) * cs, 0); k = np.argsort(-dn)[:90]; k = k[dn[k] > 4.]
    if not len(k): return []
    fs = scene.far(); out = []
    for i in k:
        d = C[i] - Q; r = np.linalg.norm(d, axis=1); dh = np.hypot(d[:, 0], d[:, 1]); cs = (d * N).sum(1) / np.maximum(dh, .1); j = np.nonzero(up & (cs > .2))[0]
        if len(j) < 2: continue
        vis = np.zeros(len(Q), bool); vis[j] = ~fs.blocked(Q[j] + N[j] * .3, np.broadcast_to(C[i], (len(j), 3))); lowest(vis, up, shp)
        if vis[up].mean() < (.15 if hb else .4): continue
        out.append((i, np.where(vis, np.clip(ff[i] / r * cs / D, 0, 1) ** .7 * np.clip(cs, 0, 1) ** .5 * P['w'][i], 0), vis))
    sel = []; have = np.zeros(len(Q)); n = 0; vu = set()
    while out and len(sel) < 5 and n < 16:
        g = [np.maximum(o[1] - have, 0)[up].sum() for o in out]; b = int(np.argmax(g))
        if sel and g[b] < .02 * up.sum(): break
        o = out.pop(b); pid = P['ids'][o[0]]; sd = img.get(pid, 'sd')
        if sd is None: continue
        if o[0] not in vu:                                                                    # 木に隠れた分を引いて、選び直す
            n += 1; vu.add(o[0]); f = libre(c, o[0], shp, img); o = (o[0], np.where(f > .5, o[1], 0), o[2]); out.append(o); continue
        a = rect(c, C[o[0]], P['R'][o[0]], sd, 2., w, h, c['z1'], 0, step=8); m = (rect(c, C[o[0]], P['R'][o[0]], [img.bad(pid)[0]], 2., w, h, c['z1'], 0, step=8) < 100) & (cv2.resize(o[2].reshape(shp).astype(np.float32)[::-1], (w, h)) > .5)
        if m.sum() < 12 or np.median(a.min(-1)[m]) > 205 or (a.min(-1)[m] > 238).mean() > .25: continue            # 隠れている・白とび
        sel.append(o); have = np.maximum(have, o[1] * 1.15)
    return [(o[0], o[1].reshape(shp), o[2].reshape(shp)) for o in sel]

def pick_tour(c, scene, D, img, rmax=420., kmax=6):
    """塔の高い壁: 真下の写真はひどくつぶれて写るので、少し離れた所の写真を、見上げる角度もふくめた細かさで選ぶ"""
    if c['area'] < 3 or c['z1'] - c['z0'] < 1.2: return []
    Q, N, shp = grid_pts(c, scene); up = Q[:, 2] > scene.front(c, Q, N, .5) + .1
    if not up.any(): return []
    P = poses(); C = P['C']; mid = Q[up].mean(0); d = C - mid; r = np.linalg.norm(d, axis=1); h = np.hypot(d[:, 0], d[:, 1]); cs = (d[:, :2] @ N[len(N) // 2][:2]) / np.maximum(r, 1); ff = np.where(P['kind'] == 'X', 2149., P['f']); dn = np.where((h > 8) & (r < rmax) & (cs > .25) & P['use'], ff / np.maximum(r, 1) * np.minimum(cs, h / np.maximum(r, 1)), 0); k = np.argsort(-dn)[:140]; k = k[dn[k] > 3.]
    if not len(k): return []
    fs = scene.far(); out = []; j = np.nonzero(up)[0]
    for i in k:
        vis = np.zeros(len(Q), bool); vis[j] = ~fs.blocked(Q[j] + N[j] * .3, np.broadcast_to(C[i], (len(j), 3))); lowest(vis, up, shp)
        if vis[up].mean() < .3: continue
        d = C[i] - Q; r = np.linalg.norm(d, axis=1); cs = (d * N).sum(1) / r; out.append((i, np.where(vis, np.clip(ff[i] / r * np.minimum(cs, np.hypot(d[:, 0], d[:, 1]) / r) / 24, 0, 1) ** .8 * P['w'][i], 0), vis))
    sel = []; have = np.zeros(len(Q)); w, h = max(4, int(c['len'] * 3)), max(4, int((c['z1'] - c['z0']) * 3)); n = 0
    while out and len(sel) < kmax and n < 14:
        g = [np.maximum(o[1] - have, 0)[up].sum() for o in out]; b = int(np.argmax(g))
        if len(sel) > 2 and g[b] < .02 * up.sum(): break
        o = out.pop(b); n += 1; pid = P['ids'][o[0]]; sd = img.get(pid, 'sd')
        if sd is None: continue
        a = rect(c, C[o[0]], P['R'][o[0]], sd, 3., w, h, c['z1'], 0, step=8); m = (rect(c, C[o[0]], P['R'][o[0]], [img.bad(pid)[0]], 3., w, h, c['z1'], 0, step=8) < 100) & (cv2.resize(o[2].reshape(shp).astype(np.float32)[::-1], (w, h)) > .5)
        if m.mean() < .15 or np.median(a.min(-1)[m]) > 205 or (a.min(-1)[m] > 238).mean() > .25: continue
        sel.append(o); have = np.maximum(have, o[1] * 1.1)
    return [(o[0], o[1].reshape(shp), o[2].reshape(shp)) for o in sel]

def pick(c, scene, D, kmax=8, rmax=45., img=None):
    """この壁をよく見ている写真を選ぶ。戻り値: (番号, 質 (nz,ns), 見通し (nz,ns)) のリスト"""
    P = poses(); op = c.get('opt') or {}; rmax = op.get('rmax', rmax); Q, N, shp = grid_pts(c, scene); zf = scene.front(c, Q, N, .5); up = Q[:, 2] > zf + .1; QV = np.c_[Q[:, :2], np.maximum(Q[:, 2], zf + .22)]      # 地面より下の点は、足元が見えるかどうかで決める（見えない扱いにすると、補間のせいで足元 0.7 m の写真が捨てられる）
    mid = Q.mean(0); C = P['C']
    here = np.hypot(C[:, 0] - mid[0], C[:, 1] - mid[1]) < rmax + c['len'] / 2; k = np.nonzero(here & P['use'])[0] if 'only' not in op else [P['ids'].index(i) for i in op['only'] if i in P['ids']]; out = []; rough = 0
    for i in (*k, -1, *(np.nonzero(here & P['near'])[0] if 'only' not in op else [])):
        if i < 0:                                                                                # ここから先は、位置が 1 m ほどずれているかもしれない写真: 決まった写真で壁の 3 分の 1 も見えない時だけ
            if up.any() and out and np.any([o[2] for o in out], 0)[up].mean() > .34: break
            rough = 1; continue
        d = C[i] - Q; r = np.linalg.norm(d, axis=1); dh = np.hypot(d[:, 0], d[:, 1]); cs = (d * N).sum(1) / np.maximum(dh, .1); f = P['f'][i]; ok = (cs > .20) & (r < rmax) & (r > 1.2)
        if (ok & up).sum() < 2: continue
        dens = np.minimum(f / r * cs, f / r * dh / r)
        if (dens[ok & up] > .2 * D).sum() < 2: continue
        j = np.nonzero(ok)[0]; vis = np.zeros(len(Q), bool); vis[j] = ~scene.blocked(QV[j] + N[j] * .25, np.broadcast_to(C[i], (len(j), 3)))
        if vis.sum() < 2: continue
        q = np.where(vis, np.clip(dens / D, 0, 1) ** .7 * np.clip(cs, 0, 1) ** .5 * (.4 if rough else P['w'][i]), 0); out.append((i, q, vis))
    if not out: return []
    A = np.array([o[1] for o in out]); have = np.zeros((3, A.shape[1])); sel = []; left = list(range(len(out))); vu = set()
    while left and len(sel) < kmax:
        g = [np.maximum(A[j] - have.min(0), 0).sum() for j in left]; b = int(np.argmax(g))
        if g[b] <= 0 or (g[b] < .03 * A.shape[1] and len(sel) >= 3): break
        j = left[b]
        if img is not None and j not in vu and len(vu) < 40:                                    # 木・車・人に隠れた所は、その写真では見えない → 引いて選び直す（足元は、車がどいた写真もあるので少し残す）
            vu.add(j); A[j] = A[j] * (.06 + .94 * libre(c, out[j][0], shp, img)); continue
        left.pop(b); sel.append(j); i0 = have.argmin(0); m = A[j] > have.min(0); have[i0[m], np.nonzero(m)[0]] = A[j][m]
    return [(out[j][0], out[j][1].reshape(shp), out[j][2].reshape(shp)) for j in sel]

def fit_shift(ref, im, mr, mi, D, rng=.7, patch=2.6, minc=.34):
    """基準の絵に対する細かなずれ: 升目ごとの一致探索 → 射影変換（出力 → 補正前）"""
    h, w = ref.shape; p = int(patch * D / 2) * 2; r = max(3, int(round(rng * D))); p = min(p, min(h, w) // 2 * 2)
    if p < 12: return None, 0, 0
    A = []; Bp = []; ys = np.unique(np.linspace(0, h - p, max(2, int(h / p * 1.5))).astype(int)); xs = np.unique(np.linspace(0, w - p, max(2, int(w / p * 1.5))).astype(int))
    I = cv2.copyMakeBorder(im, r, r, r, r, cv2.BORDER_CONSTANT, value=0); ir = cv2.integral(mr.astype(np.uint8)); ii = cv2.integral(mi.astype(np.uint8)); box = lambda q, y, x: (q[y + p, x + p] - q[y, x + p] - q[y + p, x] + q[y, x]) / (p * p)
    for y in ys:
        for x in xs:
            if box(ir, y, x) < .6 or box(ii, y, x) < .5: continue
            q = cv2.matchTemplate(I[y:y + p + 2 * r, x:x + p + 2 * r], ref[y:y + p, x:x + p], cv2.TM_CCOEFF_NORMED); _, mx, _, lo = cv2.minMaxLoc(q)
            if mx < minc or not (0 < lo[0] < 2 * r and 0 < lo[1] < 2 * r): continue
            a, e = q[lo[1], lo[0] - 1], q[lo[1], lo[0] + 1]; dx = lo[0] - r + .5 * (a - e) / (a - 2 * mx + e - 1e-9); a, e = q[lo[1] - 1, lo[0]], q[lo[1] + 1, lo[0]]; dy = lo[1] - r + .5 * (a - e) / (a - 2 * mx + e - 1e-9)
            A.append((x + p / 2, y + p / 2)); Bp.append((x + p / 2 + dx, y + p / 2 + dy))
    if len(A) < 3: return None, len(A), 0
    A = np.float32(A); Bp = np.float32(Bp); d = Bp - A; md = np.median(d, 0); k = np.hypot(*(d - md).T) < .4 * D
    if k.sum() < 3: return None, int(k.sum()), 0
    H = cv2.findHomography(A[k], Bp[k], cv2.RANSAC, max(.05 * D, 1.0))[0] if k.sum() >= 10 else None
    if H is None or not (.85 < H[0, 0] < 1.18 and .85 < H[1, 1] < 1.18 and abs(H[2, 0]) * w < .2 and abs(H[2, 1]) * h < .2):
        M = cv2.estimateAffine2D(A[k], Bp[k], method=cv2.RANSAC, ransacReprojThreshold=max(.06 * D, 1.0))[0] if k.sum() >= 6 else None
        if M is None or not (.9 < M[0, 0] < 1.12 and .9 < M[1, 1] < 1.12 and abs(M[0, 1]) < .12 and abs(M[1, 0]) < .12): m = np.median(d[k], 0); M = np.float64([[1, 0, m[0]], [0, 1, m[1]]])
        H = np.vstack([M, [0, 0, 1]])
    c1 = np.c_[A[k], np.ones(k.sum())] @ H.T; e = np.hypot(*(c1[:, :2] / c1[:, 2:] - Bp[k]).T) / D
    return H, int(k.sum()), float(np.median(e))

def scale_h(H, D0, D1): S = np.diag([D1 / D0, D1 / D0, 1.]); return S @ H @ np.linalg.inv(S)

def blur_m(I, m, s):
    """無効な所を除いたぼかし"""
    a = cv2.GaussianBlur(I * m[..., None] if I.ndim == 3 else I * m, (0, 0), s); b = cv2.GaussianBlur(m, (0, 0), s); return a / np.maximum(b, 1e-3)[..., None] if I.ndim == 3 else a / np.maximum(b, 1e-3), b

def pushpull(I, m):
    """無効な所を、周りの色から滑らかに埋める"""
    L = [(I * m[..., None], m)]
    while min(L[-1][1].shape) > 2: a, b = L[-1]; L.append((cv2.pyrDown(a), cv2.pyrDown(b)))
    a, b = L[-1]; o = a / np.maximum(b, 1e-4)[..., None]
    if (b < 1e-4).all(): return I
    for a, b in L[-2::-1]: o = cv2.pyrUp(o, dstsize=(a.shape[1], a.shape[0])); t = np.clip(b * 4, 0, 1)[..., None]; o = a / np.maximum(b, 1e-4)[..., None] * t + o * (1 - t)
    return I * m[..., None] + o * (1 - m[..., None])

def sky_top(sky, vis):
    """上端とつながった空だけを残す（窓に映った空は壁とみなす）"""
    s = (sky > .5).astype(np.uint8); n, l = cv2.connectedComponents(np.vstack([np.ones((1, s.shape[1]), np.uint8), s])); return ((l == l[0, 0])[1:] & (s > 0)).astype(np.float32)

def low_views(c, V, off, w, h, z1, img, step=8):
    for v in V: v['lo'] = rect(c, v['C'], v['R'], v['sd'], DL, w, h, z1, off, (0, 0), step, v.get('T'))

def corr_shift(a, b, ma, mb, rx, ry, sg):
    """絵全体での照合: b(x + s) が a(x) と最もよく合うずれ s。隠れた所は除く。戻り値 (sx, sy, 一致度, 2 番目の山との差)"""
    A = (a * ma).astype(np.float32); pad = lambda x: cv2.copyMakeBorder(x.astype(np.float32), ry, ry, rx, rx, cv2.BORDER_CONSTANT, value=0); Bm = pad(mb); B = pad(b * mb); M = ma.astype(np.float32); t = cv2.TM_CCORR
    n = cv2.matchTemplate(B, A, t); e1 = cv2.matchTemplate(Bm, A * A, t); e2 = cv2.matchTemplate(B * B, M, t); ov = cv2.matchTemplate(Bm, M, t); q = n / np.sqrt(np.maximum(e1 * e2, 1e-3)); q = np.where(ov > max(200, .12 * ma.sum()), q, -1)
    yy, xx = np.mgrid[-ry:ry + 1, -rx:rx + 1]; p = q - .05 * ((xx / sg[0]) ** 2 + (yy / sg[1]) ** 2); j = np.unravel_index(np.argmax(p), p.shape); far = np.hypot(xx - xx[j], yy - yy[j]) > .5 * DL; se = p[far].max() if far.any() else -1
    return float(xx[j]), float(yy[j]), float(q[j]), float(p[j] - se)

def seam_cut(U, F, need, lam0=.45, lam1=1.0):
    """写真の選別。U (n,h,w) = 写真ごとの悪さ、F (n,h,w,3) = 色を合わせた対数の絵。1 枚ずつ「今の合成 / この写真」の最小カットで置き換える"""
    n, h, w = U.shape; tot = (U * need).reshape(n, -1).sum(1); k0 = int(np.argmin(tot)); lab = np.full((h, w), k0); cu = U[k0].copy(); cf = F[k0].copy(); order = list(np.argsort(tot))
    for sweep in range(2):
        ch = False
        for k in order:
            gain = np.maximum(cu - U[k], 0) * need
            if gain.sum() < 6: continue
            g = maxflow.GraphFloat(); nd = g.add_grid_nodes((h, w)); d = np.minimum(np.abs(cf - F[k]).max(-1) * lam1 * 2.2, 1.6); same = lab == k; d[same] = 0
            wx = np.zeros((h, w)); wy = np.zeros((h, w)); wx[:, :-1] = lam0 + .5 * (d[:, :-1] + d[:, 1:]); wy[:-1] = lam0 + .5 * (d[:-1] + d[1:])
            g.add_grid_edges(nd, wx, np.array([[0, 0, 0], [0, 0, 1], [0, 0, 0]]), symmetric=True); g.add_grid_edges(nd, wy, np.array([[0, 0, 0], [0, 0, 0], [0, 1, 0]]), symmetric=True)
            # source 側 = 今の合成を残す
            g.add_grid_tedges(nd, U[k] * need + 1e-4 + same * 0., cu * need); g.maxflow(); t = g.get_grid_segments(nd) & ~same          # True = sink 側 = 写真 k
            if t.any(): lab[t] = k; cu[t] = U[k][t]; cf[t] = F[k][t]; ch = True
        if not ch: break
    return lab, k0

def same(c, V, k, b, z1, img, D=36.):
    """箱 b = (s0, s1, 下端, 上端) に写った物が、ほかの写真でも壁の同じ場所にあるか（一致度, 比べた枚数）。人は壁より手前にいるか、動くので合わない。同じ日の写真とは、見る向きが十分ちがう時だけ比べる"""
    mg = .16; s0, s1, a0, a1 = b; w, h = int((s1 - s0 + 2 * mg) * D), int((a1 - a0 + 2 * mg) * D); f = lambda v: rect(c, v['C'], v['R'], v['sd'], D, w, h, z1, v.get('off', 0.), ((s0 - mg) * D, (z1 - a1 - mg) * D), 8, scale_h(v['T'], DL, D)); g = hp(f(V[k]), 7); m = int(mg * D); t = g[m:h - m, m + int((s1 - s0) * D * .16):w - m - int((s1 - s0) * D * .16)]; o = []
    u0, u1, v0, v1 = int(s0 * DL), int(np.ceil(s1 * DL)), int((z1 - a1) * DL), int(np.ceil((z1 - a0) * DL)); v0, u0 = max(v0, 0), max(u0, 0)
    if min(t.shape) < 6 or t.std() < 1e-3: return 0., 0
    Q, N = chart_points(c, np.array([(s0 + s1) / 2]), np.array([(a0 + a1) / 2])); tn = lambda v: float((lambda d: (d[0] * N[0, 1] - d[1] * N[0, 0]) / max(d[0] * N[0, 0] + d[1] * N[0, 1], .3))((v['C'] - Q[0])[:2])); day = lambda v: str(img.meta(v['id'])['t'])[:10]; tk, dk = tn(V[k]), day(V[k])
    for j, v in enumerate(V):
        if j == k or v['nm'] < 3 or day(v) == dk and abs(tn(v) - tk) < .6 or not v['vis'][v0:v1, u0:u1].size or v['vis'][v0:v1, u0:u1].mean() < .6 or v['q'][v0:v1, u0:u1].mean() < .12: continue
        o.append(float(cv2.matchTemplate(hp(f(v), 7).astype(np.float32), t.astype(np.float32), cv2.TM_CCOEFF_NORMED).max()))
        if len(o) > 5: break
    return (sorted(o)[::-1][(len(o) + 1) // 2 - 1], len(o)) if o else (0., 0)                    # 比べた写真の半分以上で合うこと

OFFS = np.arange(-.6, .61, .2)
def depth(c, V, w, h, z1, near=5):
    """壁の面の、本当の奥行き（外向きが +、m）。地図の線と本当の壁の面は 0.1〜0.5 m ずれていて、斜めから見た写真ほど横へずれて見える。面を前後に動かして、写真どうしがいちばんよく合う所を探す"""
    U = [v for v in V if not v['far']][:near]
    if len(U) < 2 or w < 14 or h < 14: return 0.
    st = 2 if w * h > 60000 else 1; a = V[0]; sm = lambda x: cv2.resize(x.astype(np.float32), (w // st, h // st), interpolation=cv2.INTER_AREA); M = [sm(v['m']) > .5 for v in U]; ov = [float((M[0] & m).sum()) for m in M]; S = np.zeros(len(OFFS)); W = 0.
    for k, o in enumerate(OFFS):
        g = [hp(rect(c, v['C'], v['R'], v['sd'], DL / st, w // st, h // st, z1, o, (0, 0), 16), 5 / st) if j == 0 or ov[j] > 60 else None for j, v in enumerate(U)]
        for j in range(1, len(U)):
            if g[j] is not None: S[k] += math.sqrt(ov[j]) * corr_shift(g[0], g[j], M[0], M[j], max(2, 3 // st), max(1, 2 // st), (9., 9.))[2]
    W = sum(math.sqrt(o) for o in ov[1:] if o > 60)
    if W <= 0: return 0.
    S = S / W - .035 * ((OFFS - .05) / .3) ** 2; k = int(np.argmax(S)); d = OFFS[k]
    if 0 < k < len(OFFS) - 1: e = S[k - 1] - 2 * S[k] + S[k + 1]; d += .2 * float(np.clip(.5 * (S[k - 1] - S[k + 1]) / min(e, -1e-6), -.5, .5))
    return float(d)

HOOK = None                                                                                 # 調べもの用: 位置合わせの結果を受け取る関数（tools/shiftstat.py）
CLP = float(os.environ.get('CLP', 1.6))
def burnt(lo):
    """白とび（明るすぎて色が消えた所）の度合い 0..1。赤だけが振り切れても色みが変わるので、弱く数える"""
    a = np.sort(lo, -1); return cv2.GaussianBlur(.35 * (a[..., 2] >= 252).astype(np.float32) + .65 * (a[..., 1] >= 247).astype(np.float32), (0, 0), .45 * DL)

def plan(c, scene, img, D=48, dbg=None, gain=None):
    """小さい写真だけで、どの写真のどこを使うかを決める。戻り値は render に渡す dict（使える写真がなければ None）"""
    P = poses(); L, z0, z1 = c['len'], c['z0'], c['z1']; w, h = max(6, int(round(L * DL))), max(6, int(round((z1 - z0) * DL))); V = []; rz = lambda a: cv2.resize(a.astype(np.float32)[::-1], (w, h), interpolation=cv2.INTER_LINEAR)
    import tours as TO; tw = TO.face(c); near = [] if tw else pick(c, scene, D, img=img); far = pick_tour(c, scene, D, img) if tw else pick_far(c, scene, D, near, img)
    if gain is not None:                                                                        # 作り直して、壁の gain 以上が写りそうな時だけ先へ進む
        if not near and not far: return 'non'
        Q, N, shp = grid_pts(c, scene); up = Q[:, 2] > scene.front(c, Q, N, .5) + .1; seen = np.zeros(len(Q), bool)
        for i, _, vis in near + far: seen |= vis.ravel() & (libre(c, i, shp, img) > .5)
        if not up.any() or seen[up].mean() < gain: return 'non'
    for l, (i, q, vis) in [(0, a) for a in near] + [(1, a) for a in far]:
        pid = P['ids'][i]; sd = img.get(pid, 'hd' if l else 'sd')
        if sd is not None: V.append(dict(i=i, s=float(P['s'][i]), id=pid, C=P['C'][i], R=P['R'][i], sd=sd, q=rz(q), vis=rz(vis), X=P['kind'][i] == 'X', far=bool(l)))
    if not V: return None
    # 地面より上だけが必要
    xs = (np.arange(w) + .5) / DL; Q, N = chart_points(c, xs, np.zeros(w)); zg = scene.front(c, Q, N); need = ((z1 - (np.arange(h)[:, None] + .5) / DL) > zg[None] - .1)
    mk = lambda v, j, T: rect(c, v['C'], v['R'], [img.bad(v['id'])[j]], DL, w, h, z1, v.get('off', 0.), (0, 0), 8, T).astype(np.float32) / 255
    for v in V: v['b'] = mk(v, 0, None); v['m0'] = (v['vis'] > .5) & need; v['m'] = v['m0'] & (v['b'] < .4)
    V.sort(key=lambda v: -float((v['q'] * v['m']).sum())); off = depth(c, V, w, h, z1)
    for v in V: v['off'] = off
    if abs(off) > .05:
        for v in V: v['b'] = mk(v, 0, None); v['m'] = v['m0'] & (v['b'] < .4)
    low_views(c, V, off, w, h, z1, img)
    for v in V: v['g'] = hp(v['lo'])
    # 位置合わせ: 壁全体での照合（写真の位置は 0.1〜0.25 m まで合っているので、±0.7 m だけ）→ 升目ごとの照合で射影変換。基準 = いちばん良い写真
    V[0].update(H=np.eye(3), nm=99, cc=1., err=0.); rx, ry = int(.7 * DL), int(.45 * DL); I3 = lambda sx, sy: np.array([[1, 0, sx], [0, 1, sy], [0, 0, 1.]]); done = [V[0]]; todo = V[1:]
    for rnd in range(2):
        rest = []
        for v in todo:
            best = None
            for u in done[:3 if rnd else 1]:
                gu, mu = u['g'], u['m']
                if u is not V[0]: gu = cv2.warpPerspective(gu, u['H'], (w, h), flags=17); mu = cv2.warpPerspective(mu.astype(np.float32), u['H'], (w, h), flags=17) > .5
                if (mu & v['m']).sum() < 150: continue
                sg = (.28 * DL, .24 * DL) if v['s'] < .16 else (.45 * DL, .3 * DL); sx, sy, cc, mar = corr_shift(gu, v['g'], mu, v['m'], rx, ry, sg)
                if cc > .16 and (best is None or cc > best[2]): best = (sx, sy, cc, mar, gu, mu)
            if best is None: rest.append(v); continue
            sx, sy, cc, mar, gu, mu = best; S = I3(sx, sy); g1 = cv2.warpAffine(v['g'], S[:2], (w, h), flags=17); m1 = cv2.warpAffine(v['m'].astype(np.float32), S[:2], (w, h), flags=17) > .5; H, n, e = fit_shift(gu, g1, mu, m1, DL, rng=.35, patch=2.4)
            v.update(H=S @ H if H is not None else S, nm=n if H is not None else 0, cc=cc, err=e, sh=(sx, sy)); done.append(v)
        todo = rest
        if not todo: break
    for v in todo: v.update(H=np.eye(3) if v['s'] < .16 and not v['far'] else None, nm=0, cc=0., err=0.)
    ok = [v for v in V if v['H'] is not None]
    if HOOK is not None: HOOK(c, V, w, h)
    # 本当の位置 = それぞれの写真が示す位置の中央値（1 枚の位置の誤差に引きずられない）
    cr = np.array([[0, 0, 1], [w, 0, 1], [w, h, 1], [0, h, 1.]]); pts = np.array([(lambda p: p[:, :2] / p[:, 2:])(cr @ v['H'].T) for v in ok]); wt = np.array([(1. if v['X'] else .5) * (1. if v is V[0] else min(1, .2 + v['nm'] / 20)) for v in ok]); tr = pts.mean(1) - cr[:, :2].mean(0); med = np.array([wmed(tr[:, j], wt) for j in range(2)])
    near = np.hypot(*(tr - med).T) < .5 * DL; near = near if near.any() else np.ones(len(ok), bool); wt = wt * near; M = (pts * wt[:, None, None]).sum(0) / wt.sum(); Mi = np.linalg.inv(cv2.getPerspectiveTransform(np.float32(cr[:, :2]), np.float32(M)))
    for v in V: v['T'] = (v['H'] if v['H'] is not None else np.eye(3)) @ Mi
    low_views(c, V, off, w, h, z1, img); n = len(V)
    for v in V:
        T = v['T']; v['b'], v['sky'], v['mv'] = mk(v, 0, T), mk(v, 1, T), mk(v, 2, T); v['g'] = hp(v['lo']); v['y'] = cv2.cvtColor(v['lo'], cv2.COLOR_BGR2GRAY).astype(np.float32); v['m0'] = (v['vis'] > .5) & need & (v['H'] is not None or len(ok) < 2)
    # ほかの写真との構造の一致（隠す物があると下がる。明るさの違いには鈍い）→ 領域分けの誤りを直す
    bf = lambda x: cv2.GaussianBlur(x, (0, 0), 4.5); sq = [bf(v['g'] ** 2) for v in V]; N2 = np.full((n, max(n, 2), h, w), -9, np.float32)
    for a in range(n):
        for b in range(a + 1, n):
            m = V[a]['m0'] & V[b]['m0']
            if m.any(): t = np.where(m, bf(V[a]['g'] * V[b]['g']) / np.sqrt(sq[a] * sq[b] + 1e-3), -9); N2[a, b] = t; N2[b, a] = t
    srt = -np.sort(-N2, axis=1); t1, t2 = srt[:, 0], srt[:, 1]; sup = np.where(t2 > -5, .5 * (t1 + t2), np.where(t1 > -5, t1 - .05, .35))
    for k, v in enumerate(V): v['b1'] = np.maximum(v['b'] * np.clip(1 - (sup[k] - .42) / .22, 0, 1), v['mv'] * np.clip(1 - (sup[k] - .62) / .2, 0, 1)); v['st'] = sky_top(v['sky'], v['vis'] > .5); v['b1'] = np.maximum(v['b1'], v['st']); v['m'] = v['m0'] & (v['b1'] < .4)
    # もや・逆光の度合い（局所の暗部の明るさ）
    for v in V:
        lp = cv2.GaussianBlur(cv2.erode(cv2.GaussianBlur(v['lo'].min(-1).astype(np.float32), (0, 0), 1.0), np.ones((37, 37), np.uint8)), (0, 0), 18); md = blur_m(v['y'], v['m'].astype(np.float32), 18)[0]; v['lp'], v['md'] = lp, md; v['hz'] = np.clip(lp / np.maximum(md, 12) - .25, 0, 1)
    # 悪さ → 色合わせ（低い周波数だけ）→ 選別
    lum = [float(np.median(v['y'][v['m']])) if v['m'].any() else 0 for v in V]; U = np.zeros((n, h, w), np.float32)
    for k, v in enumerate(V):
        al = 0. if k == 0 or v['nm'] >= 6 else (.25 if v['nm'] >= 3 else (.45 if v['H'] is not None else .9)); U[k] = 1.3 * (1 - v['q']) + .9 * np.clip(.7 - sup[k], 0, 1) + 2.4 * np.clip(v['b1'], 0, 1) + 5. * (1 - v['m0']) + .9 * v['hz'] + al + .5 * max(0., 60 - lum[k]) / 60 + .3 * max(0., lum[k] - 190) / 60
        v['cl'] = burnt(v['lo']); U[k] += CLP * v['cl']
    kr = int(np.argmin((U * need).reshape(n, -1).sum(1))); acc = V[kr]['lo'].astype(np.float32); accm = V[kr]['m'].astype(np.float32); Gf = {kr: np.zeros((h, w, 3), np.float32)}; F = [None] * n; F[kr] = np.log(acc + 8); s1 = 2.0 * DL
    for k in sorted(range(n), key=lambda k: float((U[k] * need).sum())):
        if k == kr: continue
        lo = V[k]['lo'].astype(np.float32); m = V[k]['m'].astype(np.float32) * accm; r = np.log((acc + 8) / (lo + 8)); f = np.zeros_like(lo)
        if m.sum() > 80: g = np.array([np.median(r[..., j][m > .5]) for j in range(3)]); f, ww = blur_m(np.clip(r - g, -.8, .8), m, s1); f = cv2.GaussianBlur(g + f * np.clip(ww * 4, 0, 1)[..., None], (0, 0), s1 * .4)
        f = np.clip(f, -1.3, 1.3); Gf[k] = f; F[k] = np.log(lo + 8) + f; t = (accm < .5) & V[k]['m']; acc[t] = (np.exp(F[k]) - 8)[t]; accm = np.maximum(accm, V[k]['m'].astype(np.float32))
    w6, h6 = max(3, w // 2), max(3, h // 2); ar = lambda x: cv2.resize(x.astype(np.float32), (w6, h6), interpolation=cv2.INTER_AREA); nd6 = ar(need) > .3
    cut = lambda: seam_cut(np.stack([ar(u) for u in U]), np.stack([ar(cv2.GaussianBlur(f, (0, 0), 1.)) for f in F]), nd6) if n > 1 else (np.zeros((h6, w6), int), 0)
    lab, k0 = cut()
    for s0_, s1_, a0, a1, sc, veh in c.get('avoid') or []:                                            # 人や車が描かれてしまった所（people.py）: そこだけ、使った写真を外して選び直す
        u0, u1 = (int(np.clip(round(v * DL), 0, w)) for v in (s0_, s1_)); v0, v1 = (int(np.clip(round((z1 - v) * DL), 0, h)) for v in (a1, a0)); fx, fy = w6 / w, h6 / h; q = lab[int(v0 * fy):int(np.ceil(v1 * fy)), int(u0 * fx):int(np.ceil(u1 * fx))]
        if not q.size or u1 <= u0 or v1 <= v0: continue
        for k in np.unique(q):
            if (q == k).mean() < .04: continue
            oth = any(V[j]['m'][v0:v1, u0:u1].mean() > .5 for j in range(n) if j != k); st = same(c, V, int(k), (s0_ + .1, s1_ - .1, a0 + .12, a1 - .14), z1, img) if veh != 1 else (0., 0)
            if dbg is not None: dbg.setdefault('same', []).append((round(s0_, 2), sc, veh, int(k), round(st[0], 2), st[1], oth))
            if st[0] > .57 or not oth and (sc < .45 or veh == 2): continue      # どの写真にも同じ物が写っていれば、壁に本当にある物（ポスター、像、いつもある自転車）。ほかに写真がなければ、はっきりした時だけ消す
            V[k]['b1'][v0:v1, u0:u1] = 1; V[k]['m'][v0:v1, u0:u1] = False; U[k][v0:v1, u0:u1] += 3.
        lab, k0 = cut()
    cnt = np.bincount(lab[nd6].ravel() if nd6.any() else lab.ravel(), minlength=n); used = [int(k) for k in np.argsort(-cnt) if cnt[k] > 0]; k0 = used[0]; lab[~np.isin(lab, used)] = k0; UV = []
    for k in used:
        v = V[k]; ve = np.clip(v['lp'] - 38, 0, 90) * np.clip((v['lp'] / np.maximum(v['md'], 12) - .28) / .25, 0, 1) * .75; k1 = np.clip(v['md'] / np.maximum(v['md'] - ve, 8), 1, 1.6) if ve.max() > 3 else None
        UV.append(dict(id=v['id'], off=off, C=v['C'], R=v['R'], T=v['T'], far=v['far'], hd=v['far'] or bool(k == k0 or cnt[k] > .03 * cnt.sum() or cnt[k] > 36 * 8 or c.get('avoid') and cnt[k] > 9), lab=(lab == k), m=v['m'], va=(np.clip(1.3 - v['b1'] * 1.7, 0, 1) * np.clip(v['vis'] * 2.5 - .6, 0, 1)).astype(np.float16), sky=v['st'].astype(np.float16), gf=cv2.resize(Gf[k], (max(2, w // 4), max(2, h // 4)), interpolation=cv2.INTER_AREA).astype(np.float16),
                       k1=None if k1 is None else cv2.resize(k1, (max(2, w // 4), max(2, h // 4)), interpolation=cv2.INTER_AREA).astype(np.float16), ve=None if k1 is None else cv2.resize(v['md'] * (1 - 1 / k1), (max(2, w // 4), max(2, h // 4)), interpolation=cv2.INTER_AREA).astype(np.float16)))
    va = np.zeros((h, w), np.float32)
    for v in UV: t = cv2.resize(v['lab'].astype(np.uint8), (w, h), interpolation=cv2.INTER_NEAREST) > 0; va[t] = v['va'][t]
    r = dict(off=round(off, 2), far=float(sum(cnt[k] for k in used if V[k]['far']) / max(cnt.sum(), 1)), w=w, h=h, zg=zg.astype(np.float32), need=need, V=UV, n=n, nm=[v['nm'] for v in V], cc=[round(v['cc'], 2) for v in V], q=float(V[k0]['q'][V[k0]['m']].mean()) if V[k0]['m'].any() else 0., hz=float(np.median(V[k0]['hz'])), lum=lum[k0], miss=float(((va < .4) & need).sum() / max(need.sum(), 1)))
    if dbg is not None: r['views'] = [v['lo'] for v in V]; r['ms'] = [v['m'] for v in V]; r['labs'] = lab
    return r

def render(c, p, img, bands, pad=0.):
    """本番の細かさの絵を作る。bands = [(上端 z, 下端 z, px/m)]。戻り値 [(img (h,w,3) uint8, cov (h,w) uint8)]"""
    L, z0, z1 = c['len'], c['z0'], c['z1']; w, h = p['w'], p['h']; V = p['V']; g0 = None
    # 細かい絵でもう一度、主役の写真に合わせる（24 px/m）
    d2 = 24.; w2, h2 = max(8, int(L * d2)), max(8, int((z1 - z0) * d2)); rs = lambda x, W, H: cv2.resize(x.astype(np.float32), (W, H), interpolation=cv2.INTER_LINEAR)
    for j, v in enumerate(V):
        v['pyr'] = (img.get(v['id'], 'full' if v['far'] else 'hd') if v['hd'] else None) or img.get(v['id'], 'sd')
        if len(V) > 1 and w2 > 30 and h2 > 30:
            g = hp(rect(c, v['C'], v['R'], v['pyr'], d2, w2, h2, z1, v.get('off', 0.), (0, 0), 12, scale_h(v['T'], DL, d2)), 7)
            if j == 0: g0 = g; m0 = rs(v['m'], w2, h2) > .5
            else:
                H2, n2, _ = fit_shift(g0, g, m0, rs(v['m'], w2, h2) > .5, d2, rng=.2, patch=2.0)
                if H2 is not None and n2 >= 6: v['T'] = v['T'] @ scale_h(H2, d2, DL)
    out = []
    for zt, zb, D in bands:
        W, H = max(4, int(round(L * D))), max(4, int(round((zt - zb) * D))); y0 = (z1 - zt) * D; I = []; A = []; S = []; K = []; M = np.float32([[DL / D, 0, 0], [0, DL / D, y0 * DL / D]])
        def up(x, k=1.):                                                                   # 小さい絵 (h/k, w/k) → この帯
            sx = x.shape[1] / w; sy = x.shape[0] / h; m = np.float32([[DL / D * sx, 0, .5 * DL / D * sx - .5], [0, DL / D * sy, (y0 + .5) * DL / D * sy - .5]]); return cv2.warpAffine(x.astype(np.float32), m, (W, H), flags=cv2.INTER_LINEAR | cv2.WARP_INVERSE_MAP, borderMode=cv2.BORDER_REPLICATE)
        for v in V:
            lb = up(cv2.GaussianBlur(v['lab'].astype(np.float32), (0, 0), .6))
            if len(V) > 1 and lb.max() < .02: continue
            a = rect(c, v['C'], v['R'], v['pyr'], D, W, H, zt, v.get('off', 0.), (0, 0), 16, band_h(scale_h(v['T'], DL, D), y0)).astype(np.float32)
            if v['k1'] is not None: a = np.maximum(a - up(v['ve'])[..., None], 0) * up(v['k1'])[..., None]
            I.append(a * np.exp(up(v['gf']))); A.append(up(v['va'])); S.append(up(v['sky'])); K.append(lb)
        if len(I) > 1:
            lb = np.stack(K).argmax(0); val = np.zeros((H, W), np.float32); sk = np.zeros((H, W), np.float32)
            for j in range(len(I)): m = lb == j; val[m] = A[j][m]; sk[m] = S[j][m]
            o = multiband(I, [(lb == j).astype(np.float32) for j in range(len(I))], 4)
        else: o, val, sk = I[0], A[0], S[0]
        nd = up(p['need']) > .5; o = finish(np.clip(o, 0, 255), val, sk, nd, D, zt >= z1 - .01); out.append((o.astype(np.uint8), np.round(np.where(nd, val, 1) * 255).astype(np.uint8)))
    for v in V: v.pop('pyr', None)
    return out

def band_h(H, y0): return np.array([[1, 0, 0], [0, 1, -y0], [0, 0, 1.]]) @ H @ np.array([[1, 0, 0], [0, 1, y0], [0, 0, 1.]])

def fuse(c, scene, img, D=40, dbg=None):
    p = plan(c, scene, img, D, dbg)
    if p is None: return None
    im, cov = render(c, p, img, [(c['z1'], c['z0'], D)])[0]; p['img'] = im.astype(np.float32); p['cov'] = cov / 255.; return p

def wmed(x, w): i = np.argsort(x); c = np.cumsum(w[i]); return float(x[i][np.searchsorted(c, c[-1] / 2)])

def eave(top, D):
    """空の下はし (W,) から、軒の線をさがす。半分より多くの列で空が見えていて、下はしがほぼ 1 本の線なら、空と見分けられなかった列（うすい雲・奥の煙突・となりの木）も、その線まで空とみなす"""
    x = np.nonzero(top > 0)[0]; W = len(top)
    if len(x) < .45 * W or W < 12: return top
    y = top[x].astype(np.float64); w = np.ones(len(x))
    for _ in range(12): A = np.stack([x, np.ones(len(x))], 1) * w[:, None]; k = np.linalg.lstsq(A, y * w, rcond=None)[0]; r = y - k[0] * x - k[1]; w = 1 / np.sqrt(np.maximum(np.abs(r), .05 * D))
    if (np.abs(r) < .3 * D).mean() < .6 or abs(k[0]) > .12: return top
    l = k[0] * np.arange(W) + k[1]; return np.where(top < l - .3 * D, np.maximum(np.round(l), 0), top).astype(top.dtype)

def under(im, val, s, t, D):
    """空の代わりに塗る色 (W,3): 軒の下 0.6〜9.6 m の壁の地の色を、横になめらかに変えた物（縦じまを出さない）。空の残り・木・奥の屋根・軒の影のような、地の色から遠い所は数えない"""
    import halfwall as HW
    H, W = val.shape; n = max(4, int(9 * D)); Y = t[None] + int(.6 * D) + np.arange(0, n, max(1, n // 60))[:, None]; inn = Y < H - 1; Y = np.minimum(Y, H - 1); c = np.arange(W)[None]; q = np.log(np.clip(im[Y, c], 0, 255) + 6).astype(np.float32); ok = (val[Y, c] > .5) & ~s[Y, c] & inn
    if ok.sum() < 40: return np.exp(np.broadcast_to(np.median(q.reshape(-1, 3), 0), (W, 3))) - 6
    base = HW._base(q, ok)[0]; m = max(1, int(inn[:, 0].sum())); w = np.exp(-(np.abs(q - base).max(-1) / .25) ** 2) * ok + 1e-4; med = (q * w[..., None]).sum(0) / w.sum(0)[:, None]; w = w.sum(0); k = max(1., 1.3 * D); b = lambda a: cv2.GaussianBlur(a.astype(np.float32)[None], (0, 0), k, borderType=cv2.BORDER_REFLECT)[0]
    g = b(w); o = np.stack([b(med[:, j] * w) for j in range(3)], -1) / g[:, None]; f = np.clip(g / (.15 * m), 0, 1)[:, None]; return np.exp(o * f + base * (1 - f)) - 6

def finish(im, val, sky, need, D, top_band=True):
    """空・隠れた所・地面より下を、自然な色で埋める"""
    H, W = val.shape; s = (sky > .5) & (val < .6); r = np.arange(H)[:, None]
    # 上端とつながった空: 軒のすぐ下の色を上へのばす
    ns = ~s; top = np.where(ns.any(0), ns.argmax(0), 0); top = np.where(ns.any(0), top, 0); top = eave(top, D) if top_band else top
    if top_band and (top > 0).any():
        t = cv2.dilate(top.astype(np.float32)[None], np.ones((1, max(3, int(.12 * D))), np.uint8))[0]; t = np.minimum(t + max(2, int(.05 * D)), H - 1).astype(int); m = (r < t[None]) & (top > 0)[None]; row = under(im, val, s, t, D); im = np.where(m[..., None], (row * .95)[None], im); val = np.where(m, 1, val)
    # 地面より下: 足元の色をのばす
    bt = np.where(need.any(0), H - 1 - need[::-1].argmax(0), H - 1); m = r > bt[None]
    ok = np.clip(val * 1.6 - .3, 0, 1) * (~m)
    if (ok < .95).any(): im = pushpull(im.astype(np.float32), ok.astype(np.float32))
    return np.clip(im, 0, 255)

def multiband(I, W, lv):
    h, w = W[0].shape; lv = max(1, min(lv, int(math.log2(max(min(h, w), 8))) - 2)); acc = [0] * (lv + 1); wa = [1e-5] * (lv + 1)
    for g, m in zip(I, W):
        for l in range(lv + 1):
            if l < lv: d = cv2.pyrDown(g); t = g - cv2.pyrUp(d, dstsize=(g.shape[1], g.shape[0]))
            else: t = g
            acc[l] = acc[l] + t * m[..., None]; wa[l] = wa[l] + m
            if l < lv: g = d; m = cv2.pyrDown(m)
    out = acc[lv] / wa[lv][..., None]
    for l in range(lv - 1, -1, -1): a = acc[l] / wa[l][..., None]; out = cv2.pyrUp(out, dstsize=(a.shape[1], a.shape[0])) + a
    return out
