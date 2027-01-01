"""橋の側面・桁・橋脚・欄干、建物の通りぬけ、駅の屋根など。形は測った物（civil.sides）を使い、色と材料だけをここで決める。写真は貼らない"""
import numpy as np, collections
import civil as CV, pontneuf as PN
PN.solid = lambda bx: []                                                              # ポン・ヌフは monuments.pontneuf が描く

def matiere(k, M):
    """種類の番号 → (材料, 色, 柵か)"""
    if k < 0:
        v = -1 - k; c = np.array([v >> 10 & 31, v >> 5 & 31, v & 31]) / 31 * 255; return ('brique' if c[0] > 1.62 * c[2] else 'lisse'), c, 0
    if k >= 18400:
        v = k - 18400; t = v // 4096; v %= 4096; return 'fer', np.array([v >> 8, v >> 4 & 15, v & 15]) / 15 * 255, 2 if t == 2 else 1
    if 1000 <= k < 1512: v = k - 1000; return 'fer2', np.array([v >> 6, v >> 3 & 7, v & 7]) / 7.1 * 255, 1
    if k >= 2000: v = k - 2000; c = np.array([(v >> 9) / 31, (v >> 4 & 31) / 31, ((v & 15) + .5) / 16]) * 255; return ('brique' if c[0] > 1.45 * c[2] else 'pierre'), c, 0
    return {100: ('beton', (172, 166, 156), 0), 101: ('pierre', (186, 174, 152), 0), 102: ('fer', (52, 60, 60), 1), 103: ('metal', (64, 82, 84), 0), 105: ('pierre', (196, 186, 166), 0), 106: ('brique', (150, 104, 84), 0), 107: ('brique', (112, 78, 64), 0),
            110: ('fer', (52, 60, 58), 1), 111: ('metal', (108, 110, 112), 0), 112: ('fer', (52, 60, 58), 1), 113: ('fer', (60, 64, 66), 2), 114: ('fer2', (40, 42, 44), 1), 115: ('lisse', (176, 168, 150), 0), 116: ('fer', (86, 160, 158), 1), 117: ('fer', (200, 60, 56), 1), 118: ('fer', (84, 160, 158), 1), 119: ('vitrine', (110, 130, 132), 0)}.get(k, ('beton', (160, 152, 140), 0) if k >= 120 else ('beton', (172, 166, 156), 0))

def dessine(t, TS, gf, gn, gl, M):
    """タイル t の橋などを、近く用（両面の網）と遠く用に入れる → 枚数"""
    bx = (t[0] * TS, t[1] * TS, (t[0] + 1) * TS, (t[1] + 1) * TS); R, _ = CV.sides(bx); P = collections.defaultdict(list)
    for V, s, h, k in R:
        V = np.asarray(V, float); nn = np.cross(V[1] - V[0], V[2] - V[0]); a = np.linalg.norm(nn)
        if s: a = max(a, np.linalg.norm(np.cross(V[2] - V[0], V[3] - V[0])))
        if a < 4e-4: continue
        k = int(np.ravel(k)[0]); m, c, g = matiere(k, M); nn = nn / max(np.linalg.norm(nn), 1e-9); e = V[1] - V[0]; L = float(np.linalg.norm(e)); up = abs(nn[2]) > .7; n_ = len(V)
        if g:                                                                          # 柵: 下から上へ 0〜1
            o = np.argsort(V[:, 2])[2:]; U = np.zeros((n_, 2)); U[:, 0] = (V - V[0]) @ (e / max(L, 1e-9)) + (s[0] if s else 0); U[o, 1] = 1.
        elif up: U = V[:, :2].copy()
        else: d = np.array([-nn[1], nn[0], 0.]); d /= max(np.linalg.norm(d), 1e-9); U = np.c_[V @ d, V[:, 2]]
        P[m, tuple(np.round(c).astype(int)), g].append((V, nn, U, a))
    for (m, c, g), L in P.items():
        for V, nn, U, a in L:
            I = [[0, 1, 2], [0, 2, 3]] if len(V) == 4 else [[0, 1, 2]]; ao = .62 if nn[2] * nn[2] > .5 and V[:, 2].mean() > 0 and m in ('beton', 'brique', 'metal') else .9
            gf.add(V, nn, U, M[m], c, I, ao)
            if g and a > .8 and len(V) == 4:                                            # 遠くの柵は、上の手すりだけ
                o = np.argsort(V[:, 2]); hi = o[2:]; lo = [min(o[:2], key=lambda i: np.hypot(*(V[i, :2] - V[j, :2]))) for j in hi]; W = np.array([V[hi[0]] * .88 + V[lo[0]] * .12, V[hi[1]] * .88 + V[lo[1]] * .12, V[hi[1]], V[hi[0]]]); [gl.add(W, q * nn, W[:, :2], M['metal'], c, np.array([[0, 1, 2], [0, 2, 3]])[:, ::q], .9) for q in (1, -1)]
            if a > .8 and g == 0: gl.add(V, nn, U, M[m], c, I, ao); gl.add(V, -nn, U, M[m], c, np.array(I)[:, ::-1], ao)
    return len(R)

_D = {}
def _dk(i, j, TS):
    """前の版のタイルの橋の床の点（全体の座標, m）"""
    import fmt, os
    if (i, j) not in _D:
        if len(_D) > 200: _D.clear()
        W = os.environ['WORK'] + '/out/game/'; T = fmt.tile(W + 'v2', i, j) or fmt.tile(W + 'v5', i, j)
        _D[i, j] = (fmt.undelta(T['d']['p'], 3) / 100. + [i * TS, j * TS, 0], fmt.unhwm(T['d']['i']).reshape(-1, 3)) if T and T.get('d') else None
    return _D[i, j]
def sol_pont(P, t, TS):
    """橋の床から飛び出した点（点群が手すりや車を拾った所）を、まわりの面にもどす。となりのタイルの点も見るので、境目はずれない"""
    from scipy.spatial import cKDTree
    from scipy.sparse import coo_matrix
    from scipy.sparse.csgraph import connected_components
    Q, E, k = [], [], 0
    for i in (-1, 0, 1):
        for j in (-1, 0, 1):
            d = _dk(t[0] + i, t[1] + j, TS)
            if d is not None: Q.append(d[0]); E.append(d[1] + k); k += len(d[0])
    if not Q or t in ((-5, 2), (-4, 2), (-4, 3), (-3, 3), (-3, 4)): return P                            # サン・ピエール橋は歩道が本当に高い
    Q, E = np.vstack(Q), np.vstack(E); u, ix = np.unique(np.round(Q * [20, 20, 5]).astype(np.int64), axis=0, return_inverse=True); ix = ix.ravel(); E = ix[E]; n = len(u); lab = connected_components(coo_matrix((np.ones(len(E) * 2), (np.r_[E[:, 0], E[:, 1]], np.r_[E[:, 1], E[:, 2]])), (n, n)), False)[1][ix]
    K = cKDTree(Q[:, :2]); R = P / 100. + [t[0] * TS, t[1] * TS, 0]; d, me = cKDTree(Q).query(R); O = P.copy()
    for a, (r, m) in enumerate(zip(R, me)):
        b = np.array(K.query_ball_point(r[:2], 17.)); b = b[(lab[b] == lab[m])]
        if len(b) < 9: continue
        q = Q[b] - [r[0], r[1], 0]; w = np.ones(len(b))
        if np.linalg.svd(q[:, :2] - q[:, :2].mean(0), compute_uv=False)[1] / len(b) ** .5 < 2.5: continue        # 細い帯（擁壁の上など）はそのまま
        z = np.full(len(b), np.percentile(q[:, 2], 35.))
        for _ in range(12):
            e = q[:, 2] - z; w = np.where(e > 0, 1 / (1 + (e / .10) ** 2), 1 / (1 + (e / .35) ** 2)) * np.exp(-(q[:, 0] ** 2 + q[:, 1] ** 2) / 200); A = np.c_[q[:, :2], np.ones(len(q))] * w[:, None] ** .5; c = np.linalg.lstsq(A, q[:, 2] * w ** .5, rcond=1e-6)[0]; z = q[:, :2] @ c[:2] + c[2]
        if abs(c[0]) + abs(c[1]) < .2 and .25 < r[2] - c[2] < 4.5 and (q[:, 2] - q[:, :2] @ c[:2] - c[2] > .3).mean() < .7: O[a, 2] = round(c[2] * 100)
    return O
