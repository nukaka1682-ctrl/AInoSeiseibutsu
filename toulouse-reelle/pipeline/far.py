"""遠景（近くのタイルの外側に見える街）。500 m 四方のかたまりごとに、少ない三角形と 1 枚の絵にまとめる。
- 壁: 本物の写真の壁を 1 m あたり 4 画素に縮め、小さな出入りをならした板に貼る
- 屋根・地面: 形を間引き、航空写真をそのまま貼る   - 木: 位置・大きさ・色だけ
使い方: python3 far.py <並列> <タイルのフォルダ> [I,J …]    → <フォルダ>/f_I_J.json と f_I_J.webp（番号は 500 m 単位、原点 E0,N0）
材料の壁は pack.py が $OUT/farc/X_Y.pkl に出しておく（collect）。"""
import sys, os
for k in ('OMP_NUM_THREADS', 'OPENBLAS_NUM_THREADS'): os.environ.setdefault(k, '1')
import json, pickle, time, math, numpy as np, cv2
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import *
import shapely, shapely.affinity, shapely.geometry as sg
cv2.setNumThreads(1)
D4 = 4.; FC = OUT + '/farc'; BS = 500.; AW = 1024; U = .02                                # 画素/m、出力、かたまりの大きさ、紙の幅、位置の単位（m）
STYLE = lambda k: [(.69, .43, .32), (.78, .66, .53), (.67, .61, .56)][0 if k % 20 < 9 else 1 if k % 20 < 16 else 2]
CIV = {100: (.60, .58, .54), 101: (.62, .43, .34), 103: (.20, .26, .27), 104: (.52, .36, .28), 105: (.62, .57, .50), 106: (.52, .40, .32), 107: (.44, .38, .32), 108: (.60, .41, .31)}

# ---------------------------------------------------------------- 升目ごとの材料（pack.py から呼ぶ）
def small(ims, bands, L):
    w = max(2, int(round(L * D4))); return np.vstack([cv2.resize(im, (w, max(1, int(round((b['zt'] - b['zb']) * D4)))), interpolation=cv2.INTER_AREA) for b, im in zip(bands, ims)]), bands[0]['zt'], bands[-1]['zb']

def lend(f, Ld, o0, L, zgd, zg, kz):
    """借りた壁: ld ごとに左右を返しながら並べる（pack.py と同じ並べ方）"""
    im, zt, zb = f; w = max(2, int(round(L * D4))); s = (np.arange(w) + .5) * L / w + o0; k = np.floor(s / Ld).astype(int); x = s - k * Ld; x = np.where(k % 2 == 1, Ld - x, x); im = im[:, np.clip((x * D4).astype(int), 0, im.shape[1] - 1)]
    h = max(1, int(round(im.shape[0] / kz))); return cv2.resize(im, (w, h), interpolation=cv2.INTER_AREA), zg + (zt - zgd) / kz, zg + (zb - zgd) / kz

def rdp(P, tol):
    keep = np.zeros(len(P), bool); keep[[0, -1]] = True; st = [(0, len(P) - 1)]
    while st:
        a, b = st.pop()
        if b - a < 2: continue
        d = P[b] - P[a]; l = math.hypot(*d); q = P[a + 1:b] - P[a]; e = np.abs(q[:, 0] * d[1] - q[:, 1] * d[0]) / l if l > 1e-6 else np.hypot(*q.T); i = int(e.argmax())
        if e[i] > tol: i += a + 1; keep[i] = True; st += [(a, i), (i, b)]
    return np.nonzero(keep)[0]

def shape(c, W, tol=.45):
    """チャートの形を間引く。戻り値: [(xyz, (s, z), 三角形)]"""
    import pack as PK, facades as F
    U_ = shapely.union_all([shapely.affinity.translate(W[i]['vis'], PK.to_local(W[i]), 0).buffer(0) for i in c['walls']]).buffer(.25, join_style='mitre').buffer(-.25, join_style='mitre')
    if U_.is_empty or U_.area < 3: return []
    S = []; P = []; N = c['seg'][0][4]
    for k, g in enumerate(c['seg']): e = c['seg'][k + 1][0] if k + 1 < len(c['seg']) else c['len']; S += [g[0], e]; P += [g[2], g[2] + g[3] * (e - g[0])]
    S, P = np.array(S), np.array(P); kp = rdp(P, tol); out = []
    for a, b in zip(kp[:-1], kp[1:]):
        if S[b] - S[a] < .4: continue
        g = U_.intersection(sg.box(S[a] if a else -9, -1e4, S[b] if b < len(S) - 1 else 1e4, 1e4)); d = P[b] - P[a]; n = np.array([d[1], -d[0]]); n = n if n @ N > 0 or len(c['seg']) > 1 and n @ np.mean([q[4] for q in c['seg']], 0) > 0 else -n
        for q in PK.polys(g.simplify(.35)):
            if q.area < 1.5: continue
            q = sg.Polygon(q.exterior, [h for h in q.interiors if sg.Polygon(h).area > 6]); V, I = PK.earcut(q)
            if not len(I): continue
            t = ((V[:, 0] - S[a]) / (S[b] - S[a]))[:, None]; X = np.c_[P[a] + d * t, V[:, 1:]]; m = np.cross(X[I[0, 1]] - X[I[0, 0]], X[I[0, 2]] - X[I[0, 0]]); out.append((X, V, I[:, ::-1] if m[0] * n[0] + m[1] * n[1] < 0 else I))
    return out

def collect(X, Y, L, W, nr):
    """L: [(タイル, チャート, 絵 or 色)]。nr: チャートに入らない壁"""
    os.makedirs(FC, exist_ok=True); o = []
    for t, c, f in L:
        S = shape(c, W)
        if S: o.append((t, c['len'], f if isinstance(f, tuple) and len(f) == 3 and isinstance(f[0], np.ndarray) else tuple(f), S))
    pickle.dump(o, open(f'{FC}/{X}_{Y}.pkl', 'wb'), protocol=4); return len(o), sum(len(s[2]) for q in o for s in q[3])

# ---------------------------------------------------------------- 500 m のかたまり
def undelta(a, k): return np.cumsum(np.asarray(a, np.int64).reshape(-1, k), 0)
def unhwm(a):
    o = np.empty(len(a), np.int64); h = 0
    for i, v in enumerate(a):
        o[i] = v = h - v
        if v >= h: h = v + 1
    return o.reshape(-1, 3)

def thin(V, I, keep, agg=5):
    """形を間引く。V: m"""
    import fast_simplification as fs
    if len(I) < 60: return V, I
    q = np.round(V, 1); u, inv = np.unique(q, axis=0, return_inverse=True); J = inv.reshape(-1)[I]; J = J[(J[:, 0] != J[:, 1]) & (J[:, 1] != J[:, 2]) & (J[:, 0] != J[:, 2])]
    if len(J) < 60: return u, J
    P, T = fs.simplify(u.astype(np.float32), J.astype(np.int32), target_reduction=1 - keep, agg=agg); return np.asarray(P, float), np.asarray(T, np.int64)

def block(a):
    I_, J_, src = a; t0 = time.time(); import pack as PK, mesh as M; TS = 125.; i0, j0 = I_ * 4, J_ * 4; O = np.array([I_ * BS, J_ * BS]); mid = O + BS / 2; geo = PK.Geo(); st = {}; TR = []
    top = np.full((1024, 1024, 3), 118, np.uint8); H = np.full((501, 501), np.nan, np.float32); have = np.zeros((4, 4), bool); atlas = []
    def add(V, uv, I, t, kind): V = np.asarray(V, float); geo.add(np.c_[np.round((V[:, :2] - mid) / U), np.round(V[:, 2:] / U), np.round(uv * 65535 / 1).clip(0, 65535), np.full(len(V), t + 16 * kind)].astype(np.int64), I); st[kind] = st.get(kind, 0) + len(I)
    tu = lambda V: np.c_[(V[:, 0] - O[0]) / BS, 1 - (V[:, 1] - O[1]) / BS]; late = []
    for a_ in range(4):
        for b_ in range(4):
            i, j = i0 + a_, j0 + b_; p = f'{src}/{i}_{j}'; t = b_ * 4 + a_
            if not os.path.exists(p + '.json'): continue
            T = json.load(open(p + '.json')); have[b_, a_] = True; o = np.array(T['o']); im = cv2.imread(p + '_t.webp'); top[(3 - b_) * 256:(4 - b_) * 256, a_ * 256:(a_ + 1) * 256] = cv2.resize(im, (256, 256), interpolation=cv2.INTER_AREA)
            h = undelta(T['h']['d'], 1).reshape(126, 126) / 100.; H[b_ * 125:b_ * 125 + 126, a_ * 125:a_ * 125 + 126] = h
            if T.get('r'): V = undelta(T['r']['p'], 3) / 100.; V[:, :2] += o; V, I = thin(V, unhwm(T['r']['i']), .30); late.append((V, I, t, 1))
            if T.get('d'): V = undelta(T['d']['p'], 3) / 100.; V[:, :2] += o; V, I = thin(V, unhwm(T['d']['i']), .45); late.append((V, I, t, 0))
            if T.get('wa'): V = undelta(T['wa']['p'], 3) / 100.; V[:, :2] += o; late.append((V, unhwm(T['wa']['i']), t, 6))
            if T.get('g'):
                g = T['g']; k = undelta(g['k'], 1)[:, 0]; I = unhwm(g['i']); m = np.isin(k[I[:, 0]], list(CIV))
                if m.any():
                    V = undelta(g['p'], 3) / 100.; V[:, :2] += o; I = I[m]
                    for kk in np.unique(k[I[:, 0]]): J = I[k[I[:, 0]] == kk]; A, B, C = V[J[:, 0]], V[J[:, 1]], V[J[:, 2]]; ar = .5 * np.linalg.norm(np.cross(B - A, C - A), axis=1); J = J[ar > .25]; late.append((V, J, t, ('c', CIV[int(kk)]))) if len(J) else None
            for q in T['tr']:
                k, x, y, z, hh, dia, vs, lo, D, ids, col = q
                if k == 7 and hh < 25: continue
                w = max(D[0], D[1]) * vs / 100.; zt = (lo[2] + D[2] * vs) / 100.; zb = lo[2] / 100.; TR.append([round((lo[0] + D[0] * vs / 2) / 100. + o[0] - mid[0], 1), round((lo[1] + D[1] * vs / 2) / 100. + o[1] - mid[1], 1), round(zb, 1), round(zt, 1), round(w, 1), int(k), t, *col])
    if not have.any(): return I_, J_, 'empty'
    # 壁の絵を 1 枚に詰める
    ch = []; pal = {}
    for cx in (0, 250):
        for cy in (0, 250):
            f = f'{FC}/{int(O[0] + E0 + cx)}_{int(O[1] + N0 + cy)}.pkl'
            if os.path.exists(f): ch += pickle.load(open(f, 'rb'))
    ch = [(q, (q[0][1] - j0) * 4 + q[0][0] - i0) for q in ch]; ar = sum(q[2][0].shape[0] * q[2][0].shape[1] for q, t in ch if isinstance(q[2][0], np.ndarray)); f = 1.
    while True:
        R = []; idx = []
        for n, (q, t) in enumerate(ch):
            if isinstance(q[2][0], np.ndarray):
                im = q[2][0]
                if min(im.shape[:2]) < 6: continue
                h, w = max(3, int(round(im.shape[0] * f))), max(3, int(round(im.shape[1] * f))); w = min(w, AW - 4); h = min(h, 900); R.append(cv2.resize(im, (w, h), interpolation=cv2.INTER_AREA)); idx.append(n)
        cols = sorted({tuple(q[2]) for q, t in ch if not isinstance(q[2][0], np.ndarray)} | {l[3][1] for l in late if isinstance(l[3], tuple)}); R += [np.full((8, 8, 3), np.float32(c)[::-1] * 255, np.uint8) for c in cols]
        pos, n = shelf([(r.shape[1], r.shape[0]) for r in R], AW, 2)
        if n <= 3072: break
        f *= max(.5, math.sqrt(3000 / n) * .985)
    hA = max(4, -(-n // 64) * 64); sheet = np.zeros((1024 + hA, AW, 3), np.uint8); sheet[:1024] = top; Ht = 1024 + hA
    for r, (x, y) in zip(R, pos): b = cv2.copyMakeBorder(r, 2, 2, 2, 2, cv2.BORDER_REPLICATE); sheet[1024 + y - 2:1024 + y + r.shape[0] + 2, x - 2:x + r.shape[1] + 2] = b
    m = sheet[1024:].max(-1) == 0; sheet[1024:][m] = (105, 118, 135); at = {n: (R[k].shape, pos[k]) for k, n in enumerate(idx)}; pc = {c: pos[len(idx) + k] for k, c in enumerate(cols)}; kt = 1024 / Ht
    for n, (q, t) in enumerate(ch):
        if t < 0 or t > 15: continue
        for X, sz, I in q[3]:
            if n in at: (h, w, _), (x, y) = at[n]; zt, zb = q[2][1], q[2][2]; uv = np.c_[(x + np.clip(sz[:, 0] / q[1], 0, 1) * w) / AW, (1024 + y + np.clip((zt - sz[:, 1]) / max(zt - zb, .1), 0, 1) * h) / Ht]
            elif isinstance(q[2][0], np.ndarray): continue
            else: x, y = pc[tuple(q[2])]; uv = np.tile([[(x + 4) / AW, (1024 + y + 4) / Ht]], (len(X), 1))
            add(X, uv, I, t, 2)
    for V, I, t, k in late:
        if isinstance(k, tuple): x, y = pc[k[1]]; add(V, np.tile([[(x + 4) / AW, (1024 + y + 4) / Ht]], (len(V), 1)), I, t, 2)
        else: uv = tu(V); add(V, np.c_[np.clip(uv[:, 0], .001, .999), np.clip(uv[:, 1], .001, .999) * kt], I, t, k)
    # 地面
    m = np.isnan(H); H = cv2.inpaint(np.nan_to_num(H), m.astype(np.uint8), 3, cv2.INPAINT_NS) if m.any() and False else np.where(m, np.nanmedian(H), H); n = 257; g = cv2.remap(H.astype(np.float32), *np.meshgrid(np.linspace(0, 500, n, dtype=np.float32), np.linspace(0, 500, n, dtype=np.float32)), cv2.INTER_LINEAR); need = np.zeros((n, n), np.float32); need[[0, -1], ::16] = 99; need[::16, [0, -1]] = 99; need[::64, ::64] = 99; P, T = M.rtin(g, 1.1, need); V = np.c_[P / (n - 1) * BS + O, g[P[:, 1], P[:, 0]] - .12]; c = V[T].mean(1); ti = np.clip(((c[:, 1] - O[1]) // TS).astype(int), 0, 3) * 4 + np.clip(((c[:, 0] - O[0]) // TS).astype(int), 0, 3)
    for t in np.unique(ti):
        if have[t // 4, t % 4]: uv = tu(V); add(V, np.c_[np.clip(uv[:, 0], .001, .999), np.clip(uv[:, 1], .001, .999) * kt], T[ti == t], int(t), 0)
    J = dict(o=[float(mid[0]), float(mid[1])], h=[1024, Ht], have=''.join('1' if have[t // 4, t % 4] else '0' for t in range(16)), g=geo.out(dict(p=3, u=2, k=1)), tr=TR); p = f'{src}/f_{I_}_{J_}'; cv2.imwrite(p + '.webp', sheet, [cv2.IMWRITE_WEBP_QUALITY, 62]); json.dump(J, open(p + '.json', 'w'), separators=(',', ':')); return I_, J_, 'tris', st, 'verts', len(J['g']['p']) // 3, 'trees', len(TR), 'sheet', Ht, 'scale', round(f, 2), 'KB', os.path.getsize(p + '.webp') // 1000, os.path.getsize(p + '.json') // 1000, round(time.time() - t0, 1), 's'

def shelf(sz, W, pad):
    """長方形を、幅 W・高さ自由の紙に詰める。戻り値: 位置、高さ"""
    from mesh import pack_rects
    o = sorted(range(len(sz)), key=lambda i: (-sz[i][1], -sz[i][0])); sk = [(0, 0, W)]; out = [None] * len(sz); top = 0
    for i in o:
        w, h = sz[i][0] + 2 * pad, sz[i][1] + 2 * pad; best = None
        for a in range(len(sk)):
            x = sk[a][0]
            if x + w > W: break
            y = 0; r = w; b = a
            while r > 0: y = max(y, sk[b][1]); r -= sk[b][2]; b += 1
            if best is None or (y, x) < best: best = (y, x)
        y, x = best; out[i] = (x + pad, y + pad); top = max(top, y + h); N = []
        for a, b, c in sk:
            if a + c <= x or a >= x + w: N.append((a, b, c)); continue
            if a < x: N.append((a, b, x - a))
            if a + c > x + w: N.append((x + w, b, a + c - x - w))
        N.append((x, y + h, w)); N.sort(); sk = [N[0]]
        for q in N[1:]:
            if q[1] == sk[-1][1]: sk[-1] = (sk[-1][0], q[1], sk[-1][2] + q[2])
            else: sk.append(q)
    return out, top

if __name__ == '__main__':
    from multiprocessing import Pool; import glob, re
    src = sys.argv[2]; L = [tuple(map(int, a.split(','))) for a in sys.argv[3:]] or sorted({(int(m[1]) // 4, int(m[2]) // 4) for f in glob.glob(src + '/*.json') if (m := re.match(r'^(-?\d+)_(-?\d+)\.json$', os.path.basename(f)))})
    with Pool(int(sys.argv[1])) as p:
        for r in p.imap_unordered(block, [(*q, src) for q in L]): print(*r, flush=True)
