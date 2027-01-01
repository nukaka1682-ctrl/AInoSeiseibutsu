"""地面の区画と色を測る: 航空写真（影と車を消した物）と 360° 写真の色から、0.25 m の図の上に「同じ材料・同じ色の区画」を作る。写真そのものは残さない。
使い方: python3 terre.py <並列> couleur X,Y …   → d3/sol/c_X_Y.png（色の図。白線や影を取る前、1 画素 0.25 m）
types(タイル, …) → 材料の図 / zones(…) → 区画の番号の図と一覧。組み立ては construire.ground_map"""
import sys, os, math
for k in ('OMP_NUM_THREADS', 'OPENBLAS_NUM_THREADS'): os.environ.setdefault(k, '1')
W = os.environ['WORK']; sys.path.insert(0, W + '/dev/pipeline')
import numpy as np, cv2
OUT = W + '/d3/sol'; cv2.setNumThreads(1); H = 48
PAS = np.float32([3., 2.5, 3.])                                                 # 色の段（Lab）
def couleur(a):
    X, Y = a; f = f'{OUT}/c_{X}_{Y}.png'
    if os.path.exists(f): return a, 'deja'
    p = f'{W}/out/gnd/{X}_{Y}.webp'
    if not os.path.exists(p): return a, 'sans'
    import pack as PK, pavecol as PV, kerbs as KB, mater
    g = cv2.resize(cv2.imread(p), (1000, 1000), interpolation=cv2.INTER_AREA); c = KB.classes(X, Y); m = mater.get(X, Y); m = np.zeros((1000, 1000), np.uint8) if m is None else (m if m.ndim == 2 else m[..., 0]) >> 5; k = np.dstack([c == 1, c == 2]) * (m == 0)[..., None]
    g = PK.grade(g, cv2.GaussianBlur((c == 1).astype(np.float32), (0, 0), 1.), cv2.resize(k.astype(np.float32), (256, 256), interpolation=cv2.INTER_AREA))
    try: D = PV.shift(X, Y)
    except Exception as e: print(a, 'shift', repr(e)[:120], flush=True); D = None
    if D is not None: g = np.exp(np.log(g + 6) + cv2.resize(D, (1000, 1000), interpolation=cv2.INTER_LINEAR)) - 6
    os.makedirs(OUT, exist_ok=True); cv2.imwrite(f + '.tmp.png', np.clip(g, 0, 255).astype(np.uint8)); os.replace(f + '.tmp.png', f); return a, 1

def guide(I, p, r, e):
    b = lambda a: cv2.boxFilter(a, -1, (2 * r + 1, 2 * r + 1)); mi, mp = b(I), b(p); a = (b(I * p) - mi * mp) / (b(I * I) - mi * mi + e); return b(a) * I + b(mp - a * mi)
def vote(g, u, s):
    return u[np.argmax(np.stack([cv2.GaussianBlur((g == q).astype(np.float32), (0, 0), s) for q in u]), 0)]
def sans_miettes(g, n):
    """小さなかけら（n 画素より小さい）を、まわりの区画に入れる"""
    for _ in range(3):
        bad = np.zeros(g.shape, bool)
        for q in np.unique(g):
            k, L, S, _c = cv2.connectedComponentsWithStats((g == q).astype(np.uint8), connectivity=4); m = S[:, 4] < n; m[0] = False
            if m.any(): bad |= m[L]
        if not bad.any(): break
        from scipy.ndimage import distance_transform_edt
        i = distance_transform_edt(bad, return_distances=False, return_indices=True); g = g[tuple(i)]
    return g

MEM = {}
def _lit(f, *a):
    if (f.__name__, *a) not in MEM:
        if len(MEM) > 24: MEM.pop(next(iter(MEM)))
        MEM[(f.__name__, *a)] = f(*a)
    return MEM[(f.__name__, *a)]
def _coul(X, Y):
    f = f'{OUT}/c_{X}_{Y}.png'; return cv2.imread(f) if os.path.exists(f) else None
def _clas(X, Y):
    p = f'{W}/out/gnd/{X}_{Y}'; m = cv2.imread(p + '_m.png', 0) if os.path.exists(p + '_m.png') else None; q = p + ('_k.png' if os.path.exists(p + '_k.png') else '_c.png'); c = cv2.imread(q, 0) if os.path.exists(q) else None      # _k = 縁石の線で整えた車道と歩道
    return None if m is None or c is None else np.dstack([c, m >> 5, m & 31])
def _bati(X, Y):
    """建物の下（1）か外（0）か"""
    from common import ras_window
    a = np.isfinite(ras_window('bld', X, Y, X + 250, Y + 250)).astype(np.uint8); return cv2.resize(a, (1000, 1000), interpolation=cv2.INTER_NEAREST)[..., None]
def fenetre(t, lit, d, v0=0):
    """タイル t のまわり H 画素までの図"""
    n = 500 + 2 * H; x0, y1 = t[0] * 500 - H, t[1] * 500 + 500 + H; o = np.full((n, n, d), v0, np.uint8); ok = False     # 0.25 m の番号（原点 E0, N0）
    for a in range((x0) // 1000, (x0 + n - 1) // 1000 + 1):
        for b in range((y1 - n) // 1000, (y1 - 1) // 1000 + 1):
            q = _lit(lit, 574000 + a * 250, 6279000 + b * 250)
            if q is None: continue
            c, r = a * 1000 - x0, y1 - (b + 1) * 1000; a0, a1, b0, b1 = max(0, c), min(n, c + 1000), max(0, r), min(n, r + 1000); o[b0:b1, a0:a1] = q[b0 - r:b1 - r, a0 - c:a1 - c]; ok = True
    return o if ok else None
gb = lambda a, s: cv2.GaussianBlur(a, (0, 0), s)
def flou(C, m, s):
    """m の中だけで平均した色"""
    w = m.astype(np.float32); return gb(C * w[..., None], s) / (gb(w, s)[..., None] + 1e-4), gb(w, s)
def types(t, M, ch):
    """材料の図（まわりつき）: 360° 写真と航空写真で見分けた種類を、地面の絵の色の境目に合わせて整える。ch = 道の線と幅から作った車道（同じ大きさ、0/1）"""
    K, C = fenetre(t, _clas, 3), fenetre(t, _coul, 3)
    if K is None or C is None: return None
    B = cv2.morphologyEx((fenetre(t, _bati, 1)[..., 0] > 0).astype(np.uint8), cv2.MORPH_CLOSE, np.ones((5, 5), np.uint8)) > 0; out = ~B; io = cv2.erode(out.astype(np.uint8), np.ones((3, 3), np.uint8)) > 0
    from scipy.ndimage import distance_transform_edt
    if out.any() and not io.all(): i = distance_transform_edt(~io if io.any() else B, return_distances=False, return_indices=True); K, C = K[tuple(i)], C[tuple(i)]                # 建物の下は、いちばん近い外の地面と同じとみなす
    c, k = K[..., 0], K[..., 1]; T = np.array([M['trottoir'], M['pave'], M['dalle'], M['pavage'], M['beton'], M['sable'], M['herbe'], M['galet']])
    rd = cv2.morphologyEx(cv2.medianBlur((c == 1).astype(np.uint8), 7), cv2.MORPH_CLOSE, np.ones((9, 9), np.uint8)); n, L, S, _ = cv2.connectedComponentsWithStats(rd); rd = (S[L, 4] > 160) & (rd > 0); n, L, S, _ = cv2.connectedComponentsWithStats((~rd).astype(np.uint8)); rd |= S[L, 4] < 100
    g = T[k]; g[(k == 0) & rd] = M['route']; g[rd & (k == 5)] = M['route']; LAB = cv2.cvtColor(C.astype(np.float32) / 255, cv2.COLOR_BGR2LAB); S_ = gb(LAB, 4.)
    h = g == M['herbe']; sec = h & (S_[..., 1] > -2.6); g[sec & (S_[..., 2] > 9.5)] = M['sable']; g[sec & (S_[..., 2] <= 9.5)] = M['trottoir']; g[np.isin(g, [M['sable'], M['trottoir']]) & ~rd & (S_[..., 1] < -6.5) & (S_[..., 2] > 11)] = M['herbe']; u = np.unique(g)                  # 草かどうかは、色でも確かめる
    if len(u) > 1:
        I = [LAB[..., 0] / 100, LAB[..., 1] / 50, LAB[..., 2] / 50]; S_ = np.stack([sum(w * guide(i, gb((g == q).astype(np.float32), 1.5), 7, 2e-4) for i, w in zip(I, (.5, .25, .25))) for q in u]); S_ = np.stack([gb(a, 2.) for a in S_]); g = u[S_.argmax(0)]
        for _ in range(3): g = vote(g, u, 2.6)
    if ch is not None and ch.any(): w = ch.astype(np.float32); f = cv2.blur((ch & (g == M['route'])).astype(np.float32), (61, 61)) / np.maximum(cv2.blur(w, (61, 61)), .02); g[ch & (f > .4) & np.isin(g, [M['trottoir'], M['beton'], M['sable']])] = M['route']
    return g.astype(np.uint8), K[..., 2], LAB, out

GAIN = np.float32([.955, 1.05, 1.33]); NZ = 60                                # 街じゅうの車道の中央値が、ふつうのアスファルトの色（.150, .143, .134）になる倍率
VERT = np.float32([.80, 1.06, .62])                                             # 芝は、木の下の写りの悪い所が多いので、日なたの芝の色みへ
def lin(lab): return np.clip(cv2.cvtColor(np.float32([[lab]]), cv2.COLOR_LAB2RGB)[0, 0], 0, 1) ** 2.2 * GAIN
def vers_lab(v): return cv2.cvtColor(np.float32([[np.clip(np.float32(v) / GAIN, 0, 1) ** (1 / 2.2)]]), cv2.COLOR_RGB2LAB)[0, 0]
def zones(g, d, LAB, M, out, fixe=None):
    """材料の図と色から、区画（材料・向き・色が同じ所）の番号の図と一覧 [[模様, 向き 0〜31, r, g, b（直線）]…] を作る。fixe = 色を測らずに決めた所"""
    u = np.unique(g); F = np.zeros_like(LAB); w_ = np.where(out, 1., .02).astype(np.float32)
    if fixe is not None: w_[fixe] = 1.
    for q in u:
        m = g == q; a, _ = flou(LAB, m * w_, 7.); e = LAB - a; bon = m & (e[..., 0] < 6.5) & (e[..., 0] > -8) if q != M['herbe'] else m; b, w = flou(LAB, bon * w_, 1.3); b2, _ = flou(LAB, bon * w_, 6.); k = np.clip(w * 4, 0, 1)[..., None]; F[m] = (b * k + b2 * (1 - k))[m]             # 白線・消し残りの影は、まわりの色で埋める
    I = np.clip(np.dstack([F[..., 0] * 2., (F[..., 1] + 40) * 3., (F[..., 2] + 40) * 3.]), 0, 255).astype(np.uint8); I = cv2.pyrMeanShiftFiltering(I, 12, 12, maxLevel=1).astype(np.float32); F = np.dstack([I[..., 0] / 2., I[..., 1] / 3. - 40, I[..., 2] / 3. - 40])                          # 色の近い所をまとめ、境目はくっきり残す
    for q in u:
        if q in (M['route'], M['trottoir'], M['beton']): m = g == q; a, _ = flou(F, m * w_, 9.); v = np.abs(F - a) @ np.float32([.7, 1.3, 1.3]) < 5; F[m & v] = a[m & v]                     # なめらかな舗装は広くならす（本当に色の違う帯は残る）
    q = np.round(F / PAS).astype(np.int32); th = np.zeros_like(g); pv = np.isin(g, [M['pave'], M['dalle'], M['pavage']])
    if pv.any(): an = d.astype(np.float32) * np.pi / 16; w = pv.astype(np.float32); s = np.arctan2(gb(np.sin(an) * w, 10.), gb(np.cos(an) * w, 10.)); th = np.where(pv, np.round(s / np.pi * 16).astype(int) % 32, 0)
    z = g.astype(np.int64) << 32 | th.astype(np.int64) << 24 | (q[..., 0] + 8).astype(np.int64) << 16 | (q[..., 1] + 40).astype(np.int64) << 8 | (q[..., 2] + 40); v, z = np.unique(z, return_inverse=True); z = z.reshape(g.shape); nb = np.bincount(z.ravel(), w_.ravel(), len(v))
    o = np.argsort(-nb)[:NZ]; loin = np.stack([v >> 32 == (v[j] >> 32) for j in o])                                             # 多い順に NZ まで。残りは、同じ材料でいちばん近い色へ
    P = np.stack([v >> 24 & 255, (v >> 16 & 255) - 8., (v >> 8 & 255) - 40., (v & 255) - 40.], 1).astype(float); D = np.stack([np.abs((P[:, 0] - P[j, 0] + 16) % 32 - 16) * .5 + np.abs(P[:, 1:] - P[j, 1:]) @ [1, 1.5, 1.5] for j in o]); z = np.where(loin, D, 99 + D).argmin(0)[z]; z = vote(z, np.unique(z), 1.9); z = vote(z, np.unique(z), 1.3); z = sans_miettes(z, 26)
    R = []; u = np.unique(z); t_ = np.zeros(int(u.max()) + 1, np.uint8)
    for i, j in enumerate(u): w = o[j]; c = lin(P[w, 1:] * PAS); R.append([int(v[w] >> 32), int(P[w, 0]), *(float(x) for x in (c * VERT if v[w] >> 32 == M['herbe'] else c))]); t_[j] = i
    return t_[z], R

if __name__ == '__main__':
    from multiprocessing import Pool
    N, cmd = int(sys.argv[1]), sys.argv[2]; L = [tuple(map(int, a.split(','))) for a in sys.argv[3:]]
    with Pool(N, maxtasksperchild=6) as p:
        for r in p.imap_unordered(couleur, L): print(r, flush=True)
