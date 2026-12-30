"""壁から張り出す日よけ（オーニング）を LiDAR から見つける。
建物の外周の辺ごとに、辺に沿った長さ s と壁からの出 o の表を作り、壁ぎわに高さ 2〜3.6 m の面が続く所を日よけとする。
find(P, h, polys) → ([x, y（壁側の辺の中心, L93）, 外向きの角（ラジアン）, 幅 l, 出 w, 壁側の高さ, 前の端の下がり] …, 使った点の印)"""
import numpy as np, shapely
from scipy.spatial import cKDTree

def find(P, h, polys, E0, N0, box, hi=4.3):
    use = np.zeros(len(P), bool); k = np.nonzero((h > 1.85) & (h < hi))[0]
    if len(k) < 30: return [], use
    Q, hq = P[k, :2] - (E0, N0), h[k]; T = cKDTree(Q); LT = cKDTree(P[(h > .5) & (h < 1.5), :2] - (E0, N0)) if ((h > .5) & (h < 1.5)).any() else None; U = shapely.STRtree(polys); out = []; st = .25
    for g in polys:
        if not g.intersects(box): continue
        for R in [q.exterior for q in ([g] if g.geom_type == 'Polygon' else g.geoms)]:
            c = np.asarray(R.simplify(.25).coords)[:, :2]
            if not R.is_ccw: c = c[::-1]
            for a, b in zip(c[:-1], c[1:]):
                L = np.hypot(*(b - a))
                if L < 1.6: continue
                e = (b - a) / L; n = np.array([e[1], -e[0]]); i = np.array(T.query_ball_point((a + b) / 2 + n * 2.2, L / 2 + 3.), int)
                if len(i) < 20: continue
                d = Q[i] - a; s, o = d @ e, d @ n; w = (s > -.1) & (s < L + .1) & (o > -.15) & (o < 5); i, s, o, z = i[w], s[w], o[w], hq[i[w]]
                if len(i) < 20: continue
                ns = max(1, int(round(L / st))); A = np.zeros((ns, 20)); H = np.zeros((ns, 20)); u, v = np.clip((s / L * ns).astype(int), 0, ns - 1), np.clip((o / st).astype(int), 0, 19); np.add.at(A, (u, v), 1); np.add.at(H, (u, v), z); H = H / np.maximum(A, 1); A = A > 0
                A[1:-1] |= A[:-2] & A[2:]; A[:, 1:-1] |= A[:, :-2] & A[:, 2:]; f = A[:, 2:9].mean(1) >= .5; f[1:-1] |= f[:-2] & f[2:]; j = 0
                while j < ns:
                    if not f[j]: j += 1; continue
                    q = j
                    while q < ns and f[q]: q += 1
                    r = slice(j, q); l = (q - j) * L / ns; s0 = j * L / ns; j = q
                    if l < 1.5: continue
                    oc = A[r].mean(0); hm = np.array([np.median(H[r, x][A[r, x]]) if A[r, x].any() else np.nan for x in range(20)]); d0 = next((x for x in range(7) if oc[x] >= .45), 9); dp = d0 + 1      # d0: 軒の陰で点のない所（1.5 m まで）
                    if d0 > 6: continue
                    while dp < 17 and oc[dp] >= .5 and not (dp > d0 + 2 and hm[dp] - np.nanmin(hm[max(d0, dp - 3):dp]) > .13): dp += 1      # 前の端の先で高さが上がったら、そこからは別のパラソル
                    w = dp * st
                    if w < 1. or dp - d0 < 3: continue
                    x = np.arange(d0, dp); ok = ~np.isnan(hm[x]); x = x[ok]
                    if len(x) < 3: continue
                    t = np.polyfit((x + .5) * st, hm[x], 1); hw, hf = np.polyval(t, 0.), np.polyval(t, w); res = np.abs(H[r][:, x] - np.polyval(t, (x + .5) * st))[A[r][:, x]]
                    if -t[0] < .09 or -t[0] > .85 or np.median(res) > .20 or hw < 2.1 or hf < 1.7: continue                          # 前へ下がる斜面だけ（平らな面・山形はパラソル、ほかはでこぼこの物）
                    m = a + e * (s0 + l / 2)
                    if any(polys[v_].contains(shapely.Point(*(m + n * w * .6))) for v_ in U.query(shapely.Point(*(m + n * w * .6)))): continue
                    if LT is not None and len(LT.query_ball_point(m + n * w * .55, min(l, w) * .4)) > .5 * len(T.query_ball_point(m + n * w * .55, min(l, w) * .4)): continue      # 下まで詰まっている物（小屋・売店・車）
                    y = i[(s > s0 - .1) & (s < s0 + l + .1) & (o < w + .15)]; use[k[y]] = True; p = max(1, int(np.ceil(l / 6.4)))
                    for v_ in range(p): c0 = a + e * (s0 + (v_ + .5) * l / p); out.append([c0[0] + E0, c0[1] + N0, float(np.arctan2(n[1], n[0])), l / p - .06, w, float(np.clip(hw, 2.2, 4.4)), float(np.clip(hw - hf, .1, 1.7))])
    # 同じ所に二重に取れた物（となり合う建物の共有の壁）は 1 つに
    K = []
    for q in sorted(out, key=lambda q: -q[3] * q[4]):
        if not any(np.hypot(q[0] - r[0], q[1] - r[1]) < min(q[3], r[3]) * .5 and np.cos(q[2] - r[2]) > .5 for r in K): K.append(q)
    return K, use

def parasols(P, h, free, X, Y, m):
    """パラソル・屋台の屋根を 1 つずつ切り分ける: 高さ 1.9〜3.6 m の面の山（真ん中が高い）ごとに分水嶺で分ける → [点の番号の並び] …"""
    from scipy.ndimage import gaussian_filter, maximum_filter, minimum_filter, watershed_ift, binary_closing, label
    k = np.nonzero(free & (h > 1.9) & (h < 3.6))[0]; st = .2; n = int((250 + 2 * m) / st)
    if len(k) < 25: return []
    u, v = np.clip(((P[k, 0] - X + m) / st).astype(int), 0, n - 1), np.clip(((P[k, 1] - Y + m) / st).astype(int), 0, n - 1); H = np.zeros((n, n), np.float32); np.maximum.at(H, (v, u), h[k].astype(np.float32)); W = (H > 0).astype(np.float32); D = gaussian_filter(W, 1.2); S = gaussian_filter(H, 1.2) / np.maximum(D, 1e-4); on = binary_closing(W > 0, np.ones((4, 4))) | (D > .30)
    S = np.where(on, S, 0); S2 = gaussian_filter(np.where(on, S, 0), 2.2) / np.maximum(gaussian_filter(on.astype(np.float32), 2.2), 1e-3) * on; pk = on & (S2 >= maximum_filter(S2, 9) - 1e-6); mk, nm = label(pk, np.ones((3, 3)))
    if not nm: return []
    L = watershed_ift(np.uint16(np.where(on, 60000 - np.clip(S2, 0, 5) * 10000, 65000)), np.where(on, mk, 0).astype(np.int32) + 0, np.ones((3, 3))); L = np.where(on, L, 0); lab, cc = label(on, np.ones((3, 3))); l = L[v, u]; o = np.argsort(l, kind='stable'); G = np.split(k[o], np.nonzero(np.diff(l[o]))[0] + 1)
    return [g for g in G if len(g) >= 20]
