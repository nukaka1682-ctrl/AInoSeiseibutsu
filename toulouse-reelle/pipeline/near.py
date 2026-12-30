"""近くで撮った 360° 写真で、路面を描き直す（地面づくりの最後の段）。

航空写真（5 cm の古いもの、20 cm の新しいもの）と多数決だけで作った路面は、石だたみ・敷石の帯・横断歩道・自転車の印が
ぼやけてしまう。カメラから 6〜7 m までの路面は、360° 写真のほうがずっと細かく写っているので、
くもり・夕方など影のない写真を主役にして、場所ごとに 1 枚ずつ選んで貼る。大きな濃淡と色は、もとの絵（全体でそろえてある）に合わせる。

  1. それぞれの写真について、使える所を決める（車・人・撮影車の体・柱や車止めの後ろ・建物のかげ・日なたと日かげの境を除く）
  2. 色のずれを、もとの絵と、写真どうしの重なりから直す
  3. 「どの写真を使うか」を、近さ・新しさ・ほかの写真との一致から決める（グラフカット。境目は色の合う所を通る）
  4. 本番の細かさ（6 cm）で貼り、境目の大きな濃淡をなめらかにする
"""
import sys, os, json, math, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import numpy as np, cv2
from common import *
import panolib as PL, facades as F, sun
st = lambda x, a, b: (lambda t: t * t * (3 - 2 * t))(np.clip((x - a) / (b - a), 0, 1))

AX = np.float32([-.713, .022, .701])                                                         # 日なた ↔ 日かげの色みの向き（青 ↔ 黄）
def tint(c, m=.014, a=.10):
    """色みの直し c を小さく抑える。日かげの青みの向きだけは、大きめに直してよい（赤い舗装や緑の車線の色は変えない）"""
    k = (c * AX).sum(-1, keepdims=True); r = c - k * AX; return a * np.tanh(k / a) * AX + m * np.tanh(r / m)

def things(X, Y, m=24, only=None):
    """道に立っている細い物（車止め・柱・木の幹）: [(x, y, 高さ, 太さの半分)…]（local）"""
    import signals as SG; O = []; b = (X - E0 - m, Y - N0 - m, X - E0 + 250 + m, Y - N0 + 250 + m)
    for a in (-250, 0, 250):
        for c in (-250, 0, 250):
            k = f'{X + a}_{Y + c}.json'
            for d, f in (('post', lambda q: (q['x'], q['y'], max(q.get('h') or .9, .5), .06)), ('pole', lambda q: (q['x'], q['y'], q.get('H') or q.get('h') or 4., .08)), ('signal', lambda q: (q['x'], q['y'], q.get('H') or 3.6, .09)), ('tree', lambda q: (q[1] - E0, q[2] - N0, 6., q[5] / 200) if q[0] < 7 else None)):
                p = f'{OUT}/{d}/{k}'
                if only and d not in only or not os.path.exists(p): continue
                for q in (SG.load(X + a, Y + c) if d == 'signal' else json.load(open(p))):
                    v = f(q)
                    if v and b[0] < v[0] < b[2] and b[1] < v[1] < b[3]: O.append(v)
            p = f'{OUT}/sign/{X + a}_{Y + c}.pkl'                                             # 標識の柱
            if os.path.exists(p) and (not only or 'sign' in only):
                import pickle
                for q in pickle.load(open(p, 'rb')):
                    x, y = float(q.get('px', q['x'])), float(q.get('py', q['y']))
                    if b[0] < x < b[2] and b[1] < y < b[3]: O.append((x, y, float(q.get('z1') or 2.6), .06))
            p = f'{OUT}/thing/{k}'                                                            # ごみ箱・石の車止め・配電箱・植木鉢など（写真で見つけた物）
            if os.path.exists(p) and not only:
                for q in json.load(open(p)):
                    x, y, h_, w_ = q[3] - E0, q[4] - N0, float(q[6]), float(q[7])
                    if q[0] in 'swbceqymkpug' and q[1] > .3 and b[0] < x < b[2] and b[1] < y < b[3]: O.append((x, y, min(max(h_, .5), 2.6), min(max(.42 * w_, .15), .8)))
            p = f'{OUT}/borne/{k}'                                                            # 太い車止め（bornes.py）
            if os.path.exists(p) and not only:
                for q in json.load(open(p)):
                    if q[7] >= .45 and b[0] < q[0] < b[2] and b[1] < q[1] < b[3]: O.append((q[0], q[1], .7 if q[6] == 'c' else .95, .16 if q[6] == 'c' else .07))
    return np.float32(O).reshape(-1, 4)

def streaks(C, T, x0, y1, n, res, rad, h):
    """カメラから見て、細い物の後ろにかくれる路面（物の根もとから、カメラと反対の向きにのびる帯）"""
    m = np.zeros((n, n), np.uint8)
    if not len(T): return m
    d = np.hypot(T[:, 0] - C[0], T[:, 1] - C[1])
    for (x, y, H, r), q in zip(T[(d < rad) & (d > .3)], d[(d < rad) & (d > .3)]):
        u = np.array([x - C[0], y - C[1]]) / q; e = min(q * h / (h - H), rad + 1) if H < h - .05 else rad + 1; w = r + .07; k = np.array([-u[1], u[0]]); a, b = max(q - r - .12, .05), e + .15; f = b / q
        P = np.array([C[:2] + u * a + k * w, C[:2] + u * b + k * w * f, C[:2] + u * b - k * w * f, C[:2] + u * a - k * w]); cv2.fillPoly(m, [np.round(np.c_[(P[:, 0] - x0) / res - .5, (y1 - P[:, 1]) / res - .5] * 16).astype(np.int32)], 1, shift=4)
    return m

def pole_shadows(T, az, el, x0, y1, n, res):
    """日なたの写真に写った、柱や車止めの細い影（LiDAR の影の計算には出てこない）。1 = 細い線（mend.py がなじませるので、少しさけるだけ）、2 = 幅のある所（使わない）"""
    m = np.zeros((n, n), np.uint8); d = -np.array([math.sin(math.radians(az)), math.cos(math.radians(az))]); k = np.array([-d[1], d[0]]); t = 1 / math.tan(math.radians(max(el, 5)))
    for x, y, H, r in T:
        if not (x0 - 14 < x < x0 + n * res + 14 and y1 - n * res - 14 < y < y1 + 14): continue
        a = np.array([x, y]) - d * .1; b = a + d * (min(H, 9.) * t + .5); w = r + .16; P = np.array([a + k * w, b + k * w * 1.6, b - k * w * 1.6, a - k * w]); cv2.fillPoly(m, [np.round(np.c_[(P[:, 0] - x0) / res - .5, (y1 - P[:, 1]) / res - .5] * 16).astype(np.int32)], 2 if r > .14 else 1, shift=4)
        if H > 3.4: c = a + d * H * t; cv2.circle(m, (int(((c[0] - x0) / res - .5) * 16), int(((y1 - c[1]) / res - .5) * 16)), int(.9 / res * 16), 2, -1, shift=4)
    return m

RX = np.float32([.45, .55, .64])                                                             # 日なたと日かげの差（B, G, R の対数）の目安
def relight(v, ref, w, el):
    """日なた・日かげの見分けを、影のないもとの絵 ref と比べてやり直す。計算した影は、木の枝ぶりや雲で本当の影とずれるため、
    写真そのものの明るさと青みから、1 画素ずつ（まわりとなめらかにつながるように）決める。w: 比べられる所の重み"""
    import maxflow
    RL = v['RL']; sunny = 'm' in v
    if sunny: v['ok'] = np.clip(v['ok'].astype(np.float32) / (1 - .25 * np.clip(1.8 - np.abs(v['dt'].astype(np.float32)), 0, 1)), 0, 1)
    L0 = v['L'] - v['m'].astype(np.float32)[..., None] * v['rho'] if sunny else v['L']; n = v['n']; w = w * v['ok'].astype(np.float32)
    if el < 8 or (w > .3).sum() < 120: return
    rho = np.float32(v['rho']) if sunny else RX * .8; k = (v['m'].astype(np.float32) > .5).astype(np.float32) if sunny else np.zeros((n, n), np.float32); q = ref - L0; Y = L0.mean(-1); o = w > .3; nb = v['nb']; Ys = cv2.GaussianBlur(Y, (0, 0), 1.); gx = np.abs(np.diff(Ys, axis=1, append=Ys[:, -1:])); gy = np.abs(np.diff(Ys, axis=0, append=Ys[-1:])); wx, wy = .05 + .30 * np.exp(-(gx / .045) ** 2), .05 + .30 * np.exp(-(gy / .045) ** 2); rb = lambda z: z[..., 2] - z[..., 0]
    cost_ = lambda z: np.minimum(np.abs(z.mean(-1)), .8) + 1.6 * np.minimum(np.abs(rb(z)), .3)
    pr = .10 * (1 - v['u'].astype(np.float32)) * (2 * v['hard'].astype(np.float32) - 1) if sunny else np.full((n, n), -.10, np.float32)
    for it in range(4):
        md = np.median((q - k[..., None] * rho)[o], 0); a = nb(q - md, w + 1e-4, .40 / RL)[0]; D0, D1 = cost_(a), cost_(a - rho); g = maxflow.GraphFloat(); nd = g.add_grid_nodes((n, n)); g.add_grid_edges(nd, wx, np.array([[0, 0, 0], [0, 0, 1], [0, 0, 0]]), symmetric=True); g.add_grid_edges(nd, wy, np.array([[0, 0, 0], [0, 0, 0], [0, 1, 0]]), symmetric=True); ww = np.clip(w * 1.5, 0, 1); g.add_grid_tedges(nd, ww * D1 + np.maximum(-pr, 0), ww * D0 + np.maximum(pr, 0)); g.maxflow(); k_ = g.get_grid_segments(nd).astype(np.float32); ch = np.abs(k_ - k)[o].mean(); k = k_; a1, a0 = o & (k > .5), o & (k < .5)
        if a1.sum() > 60 and a0.sum() > 60: d = np.median(q[a1], 0) - np.median(q[a0], 0); rho = np.clip(.5 * rho + .5 * d, .10, 1.1).astype(np.float32)
        if ch < .003 and it: break
    f = k[o].mean(); v['shr'] = float(f)
    if f < .02 or f > .98 or rho.mean() < .14:                                                 # 全部が日なた、または全部が日かげ（くもり）: 直す物はない
        for z in ('m', 'u', 'hard', 'AY', 'gap', 'rho', 'dt'): v.pop(z, None)
        v['L'] = L0; return
    d = np.where(k > .5, cv2.distanceTransform((k > .5).astype(np.uint8), cv2.DIST_L2, 5), -cv2.distanceTransform((k < .5).astype(np.uint8), cv2.DIST_L2, 5)) * RL; u = np.clip((.62 - np.abs(d)) / .2, 0, 1).astype(np.float32); A, wA = nb(L0, v['ok'].astype(np.float32) * (d < -.3), 1.5 / RL); S, wS = nb(L0, v['ok'].astype(np.float32) * (d > .3), 1.5 / RL); rm = float(rho.mean()); AY, SY = A.mean(-1), S.mean(-1); my = float(np.median(Y[o & (k < .5)])); AY = np.where(wA > .03, AY, np.where(wS > .03, SY + rm, my)); SY = np.where(wS > .03, SY, AY - rm); gap = np.maximum(AY - SY, .22); al = np.clip((AY - Y) / gap, 0, 1); m = k * (1 - u) + al * u
    v.update(m=m, u=u, hard=k, AY=AY.astype(np.float32), gap=gap.astype(np.float32), rho=rho, dt=np.full((n, n), 9., np.float32)); v['L'] = L0 + m[..., None] * rho

DATE = {'2026': 0., '2025': .03, '2024': .06, '2023': .15, '2022': .25}                         # 古い写真ほど、選びにくくする
def cost(v, T, thin, dev, dl, dk, sm, nw, kind):
    """1 枚の写真の「悪さ」（25 cm の格子、写真の範囲）。小さいほどよい。dev: 多数決とのちがい、dl: 1 m くらいの広さでならした明るさのちがい、dk: もとの絵より暗い度合い（影の残り）"""
    r = v['r'].astype(np.float32); ok = v['ok'].astype(np.float32); sunny = 'm' in v; low = v['X']
    u = (.20 if low and sunny else .14 if low else .30 if sunny else .20 if kind == 'osm' else .14) + DATE.get(str(v['t'])[:4], .3) + .85 * (r / (8.4 if low else 8.2 if v.get('s', .2) < .17 else 6.6)) ** 1.6 + 1.6 * (1 - ok) + (v['od'] * (.18 + 1.3 * np.clip(dk - .05, 0, .5) / .3) if 'od' in v else 0) + 2.6 * np.clip(dev - .10, 0, .7) + (5. if sunny else 1.5) * np.clip(np.abs(dl) - (.05 if sunny else .10), 0, .4) + 4. * np.clip(dl - .10, 0, .4)
    if sunny: u += .8 * v['u'].astype(np.float32) + .08 * v['m'].astype(np.float32) + 1.2 * np.clip(dk - .12, 0, .6)      # 影のふち・木もれ日
    if sunny: h = (v['hard'].astype(np.float32) > .5).astype(np.uint8); k = np.ones((9, 9), np.uint8); u += 3. * np.clip(dk - .10, 0, .5) * (cv2.dilate(h, k) - cv2.erode(h, k))                                   # 日なたと日かげのさかい目に残った黒い線
    u += 1.7 * (thin > 0) + .55 * (v['bw'].astype(np.float32) > .3) + .5 * nw + .8 * np.clip(1 - sm / .55, 0, 1)        # 壁の写真が混ざりやすい所、撮影車のすぐわき（車の下の暗がり）
    return np.where((ok < .4) | (T > 0) | ((r < 2.1) if kind == 'osm' else False), 9., u).astype(np.float32)

def bright(l, w):
    """まわり（1.75 m）より明るい度合い。w: 使える所の重み"""
    y = l.astype(np.float32).mean(-1); q = cv2.medianBlur(np.clip((y - 2) * 80, 0, 255).astype(np.uint8), 7).astype(np.float32) / 80 + 2; return np.where(w > .3, cv2.GaussianBlur(y, (0, 0), .7) - q, 0).astype(np.float16)

def flecks(p, raw, v, a, B, vl):
    """木もれ日の明るい点を、まわりの路面の色まで下げる。日なたの点は、白くとんでいるか、日かげの路面より黄みがある。日かげの白い標示は、まわりと同じ色みで、とんでいない。p: 本番の細かさの絵（対数）、raw: 影を直す前の写真のままの値、a: 25 cm の絵、B: もとの絵と、ほかの日の写真の、まわりより明るい度合い（そこでも明るければ、本当の白い標示なので残す）"""
    q = lambda z: cv2.medianBlur(np.clip((z - 2) * 80, 0, 255).astype(np.uint8), 7).astype(np.float32) / 80 + 2; sg, sl = v['sg'], v['sl']; med = q(a); ev = np.zeros((v['n'],) * 2, np.float32)
    for z in B: ev[sl] = np.maximum(ev[sl], z[sg])
    zone = np.clip((cv2.GaussianBlur(v['veg'], (0, 0), 2.5) - .12) / .2, 0, 1) * (1 - np.clip((cv2.dilate(ev, np.ones((3, 3), np.uint8)) - .05) / .06, 0, 1)); s = cv2.GaussianBlur(p, (0, 0), 1.3); M = vl(med); w = np.clip((s.mean(-1) - M.mean(-1) - .09) / .08, 0, 1); r_ = cv2.GaussianBlur(raw, (0, 0), 1.3); wm = (r_[..., 2] - r_[..., 0]) - vl(cv2.medianBlur(np.clip((lambda z: z[..., 2] - z[..., 0])(v['L0r']) * 100 + 128, 0, 255).astype(np.uint8), 7).astype(np.float32) / 100 - 1.28); w = w * np.clip(np.maximum((cv2.dilate(r_[..., 1], np.ones((5, 5), np.uint8)) - (5.03 if v['X'] else 5.22)) / .06, (cv2.dilate(wm, np.ones((3, 3), np.uint8)) - .04) / .05), 0, 1); w = (cv2.GaussianBlur(cv2.dilate(w, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (7, 7))), (0, 0), 1.) * vl(zone))[..., None]; return p * (1 - w) + w * (M + np.clip(p - s, -.08, .04))

def agree(J, V, U, Lb, nb, N):
    """地面の上の物（柱・看板・車・人）は、別の場所から撮った写真では別の所に写る。写真 j の各画素について、ほかの写真かもとの絵の
    どれか 1 つとでも合うかを見る。戻り値: {j: いちばん合う相手とのちがい（相手がいない所は 0）}"""
    B = {}; O = {}; lb = cv2.GaussianBlur(Lb, (0, 0), .8)
    for j in J:
        v, u = V[j], U[j]; o = (v['ok'].astype(np.float32) > .4) & (u['T'] == 0) & (u['thin'] == 0) & (v['r'] < 9.5); B[j] = nb(v['L'] + u['f'], o.astype(np.float32) + 1e-3, .8)[0].astype(np.float32); z = np.zeros(o.shape, bool); z[v['sl']] = o[v['sl']]; O[j] = z
    D = {}
    for j in J:
        v = V[j]; sg, sl = v['sg'], v['sl']; e = np.full(O[j].shape, 9., np.float32); hit = np.zeros(O[j].shape, bool)
        for i in J:
            if i == j: continue
            q = V[i]; c0, c1, r0, r1 = max(v['c'], q['c'], 0), min(v['c'] + v['n'], q['c'] + q['n'], N), max(v['r0'], q['r0'], 0), min(v['r0'] + v['n'], q['r0'] + q['n'], N)
            if c1 - c0 < 3 or r1 - r0 < 3 or np.hypot(*(v['C'] - q['C'])[:2]) < 1.2: continue        # ほとんど同じ場所から撮った写真は、確かめにならない
            a = np.s_[r0 - v['r0']:r1 - v['r0'], c0 - v['c']:c1 - v['c']]; b = np.s_[r0 - q['r0']:r1 - q['r0'], c0 - q['c']:c1 - q['c']]; k = O[j][a] & O[i][b]
            if not k.any(): continue
            d = np.abs(B[j][a] - B[i][b]).max(-1); hit[a] |= k; e[a] = np.where(k & (d < e[a]), d, e[a])
        d = np.full(e.shape, 9., np.float32); d[sl] = np.abs(B[j][sl] - lb[sg]).max(-1); e = np.minimum(e, d); g = np.zeros(e.shape + (3,), np.float32); g[sl] = B[j][sl] - lb[sg]; m = g.mean(-1); c = np.abs(g - m[..., None]).max(-1); cl_ = lambda t, a, b: np.clip((t - a) / b, 0, 1)
        one = .11 + .16 * np.clip(cl_(c, .10, .10) + cl_(-m, .28, .2) + cl_(np.abs(m), .25, .2) * (v['r'].astype(np.float32) > 5.5), 0, 1)                    # 1 枚にしか写っていない所: 白い標示らしくない物（濃い色・黒い物・遠くの物）は、もとの絵とのちがいで見る
        D[j] = np.where(hit, cv2.blur(np.minimum(e, 1.), (3, 3)), np.where(O[j], cv2.blur(one, (3, 3)), 0)).astype(np.float32)
    return D

UB = [float(os.environ.get(f'UB{k}', d)) for k, d in enumerate((.4, 5., .7, 1.2))]                         # もとの絵の悪さの足し分: 5 cm 写真（2019 年）は古いので、路面では 360° 写真をまず使う。標示のちがい 1 につき。日かげの 5 cm 写真（ざらざらでぼやけている）。もとの絵に無い白い標示
def differ(Lb, LY, pave, nb, RL=.25):
    """もとの絵（航空写真と多数決）と、360° 写真だけの多数決とで、標示や塗り（まわり 2 m との差）がちがう度合い。航空写真のあとで引き直された線・塗り直された駐車ますなどが分かる"""
    w = sum(k for _, k in LY) if LY else np.zeros(pave.shape, np.float32)
    if not LY or (w > .3).sum() < 50: return np.zeros(pave.shape, np.float32)
    m = sum(l.astype(np.float32) * k[..., None] for l, k in LY) / np.maximum(w, 1e-4)[..., None]; q = np.where(pave, np.clip(w * 1.5, 0, 1), 0).astype(np.float32) + 1e-4; a, b = nb(m, q, .6)[0], nb(Lb, q, .6)[0]; d = a - b; f = nb(d, q, 2.4 / RL)[0]
    for _ in range(2): f = nb(d, q / (1 + (np.abs(d - f).max(-1) / .08) ** 4), 2.4 / RL)[0]
    e = np.abs(d - f).max(-1) * np.clip(w * 2, 0, 1) * pave; return cv2.GaussianBlur(cv2.dilate(cv2.morphologyEx(e.astype(np.float32), cv2.MORPH_OPEN, np.ones((2, 2), np.uint8)), cv2.getStructuringElement(2, (5, 5))), (0, 0), 1.5)

def fresh(J, V, U, B0, pave):
    """もとの絵には無いのに、近い 360° 写真のどれにも写っている白い標示（引き直された線、「20」の丸、自転車の印）の度合い 0..1。木もれ日の点は数えない。B0: もとの絵の、まわりより明るい度合い"""
    n = np.zeros(pave.shape, np.float32); k = n.copy(); s = n.copy(); c = n.copy()
    for j in J:
        v, u = V[j], U[j]; r = v['r'].astype(np.float32); o = (v['ok'].astype(np.float32) > .5) & (u['T'] == 0) & (u['thin'] == 0) & (r < 8.5)
        if 'm' in v: o &= v['u'].astype(np.float32) < .3
        if v.get('veg') is not None: o &= v['veg'] < .25
        b = bright(v['L'] + u['f'], o.astype(np.float32)).astype(np.float32); sg, sl = v['sg'], v['sl']; o_ = o[sl]; b = b[sl]; k[sg] += o_; n[sg] += o_ & (b > .10); s[sg] += np.where(o_, b, 0); c[sg] = np.maximum(c[sg], o_ * np.clip((6.2 - r[sl]) / .5, 0, 1))
    m = ((s / np.maximum(k, 1) - np.maximum(B0, 0)) > .07) & pave & ((n >= 2) & (n > .55 * k) | (k == 1) & (n == 1) & (c > .1)); m = cv2.morphologyEx(m.astype(np.uint8), cv2.MORPH_CLOSE, np.ones((3, 3), np.uint8)); q, lb, st_, _ = cv2.connectedComponentsWithStats(m, connectivity=8); g = st_[:, 4] >= 5; g[0] = False
    return np.minimum(cv2.GaussianBlur(cv2.dilate(g[lb].astype(np.float32), cv2.getStructuringElement(2, (5, 5))), (0, 0), .8) * 1.2, 1)

def unmark(im, M, w, pave, res, RL=.25):
    """もとの絵に残った古い標示（航空写真のあとで消された・引き直された線）を消す。M: 360° 写真だけの多数決（対数、25 cm）、w: その確かさ。M に写っていない明るい細い模様だけを、まわりの路面の明るさまで下げる"""
    H = im.shape[0]; m = H // 2; px = 2 * res; k = cv2.getStructuringElement(2, (2 * int(round(.45 / px)) + 1,) * 2); y = np.log(cv2.resize(im, (m, m), interpolation=cv2.INTER_AREA).astype(np.float32) + 6).mean(-1); t = y - cv2.GaussianBlur(cv2.morphologyEx(cv2.GaussianBlur(y, (0, 0), .8), cv2.MORPH_OPEN, k), (0, 0), .4 / px)
    q = cv2.GaussianBlur(M.mean(-1), (0, 0), .5); h = q - cv2.GaussianBlur(cv2.morphologyEx(q, cv2.MORPH_OPEN, cv2.getStructuringElement(2, (5, 5))), (0, 0), 1.6); h = cv2.dilate(h.astype(np.float32), np.ones((3, 3), np.uint8)); g = st(w, .25, .6) * pave; g = cv2.erode(g.astype(np.float32), np.ones((3, 3), np.uint8)); up = lambda a: cv2.resize(a.astype(np.float32), (m, m), interpolation=cv2.INTER_LINEAR)
    e = np.clip(t - 1.8 * np.maximum(up(h), 0) - .05, 0, None) * up(g) * st(t, .06, .12); e = cv2.resize(cv2.GaussianBlur(e, (0, 0), .7), (H, H), interpolation=cv2.INTER_LINEAR); p = e > .02; o = im.copy()
    if p.any(): o[p] = np.clip(np.exp(np.log(im[p].astype(np.float32) + 6) - e[p][:, None]) - 6, 0, 255).astype(np.uint8)
    return o

def vivid(im, Lb, M, w, pave, res, nb, RL=.25, top=3.5):
    """航空写真の塗り（緑の自転車レーン・青い駐車ます・駐車禁止マーク）は、かすんで色が薄い。M: 360° 写真だけの多数決（対数、25 cm）で見えた濃さまで、まわりの舗装からの色のずれを大きくする（形は、もとの絵のこまかさのまま）"""
    if (w > .3).sum() < 50: return im
    ch = lambda a: a - a.mean(-1, keepdims=True); cM, cB = ch(M), ch(Lb); o = (pave & (w > .3)).astype(np.float32) + 1e-4; f = nb(cM, o, 3. / RL)[0]
    for _ in range(3): q = o / (1 + (np.abs(cM - f).max(-1) / .045) ** 4); f = nb(cM, q, 4. / RL)[0]
    fB = nb(cB, q, 4. / RL)[0]; dM = nb(cM - f, o, .6)[0]; dB = nb(cB - fB, o, .6)[0]; nM, nB = np.linalg.norm(dM, axis=-1), np.linalg.norm(dB, axis=-1); co = (dM * dB).sum(-1) / np.maximum(nM * nB, 1e-4)
    k = st(nM, .07, .15) * st(co, .55, .85) * st(nB, .010, .030) * np.clip((w - .10) / .22, 0, 1) * pave; g = np.clip(nM * co / np.maximum(nB, .02), 1, top)
    if k.max() < .1: return im
    k = cv2.GaussianBlur(cv2.morphologyEx(k.astype(np.float32), cv2.MORPH_CLOSE, np.ones((3, 3), np.uint8)), (0, 0), .7); g = nb((g - 1).astype(np.float32), k + 1e-4, 1.)[0] * k; yM, yB = M.mean(-1), Lb.mean(-1); dl = np.clip((yM - nb(yM, q, 4. / RL)[0]) - (yB - nb(yB, q, 4. / RL)[0]), -.45, .3) * k * .8; dl = cv2.GaussianBlur(dl.astype(np.float32), (0, 0), .8)
    H = im.shape[0]; up = lambda a: cv2.resize(a.astype(np.float32), (H, H), interpolation=cv2.INTER_LINEAR); G_ = up(g); p = G_ > .03
    if not p.any(): return im
    L = np.log(im.astype(np.float32) + 6); c = cv2.GaussianBlur(ch(L), (0, 0), .9) - np.stack([up(fB[..., j]) for j in range(3)], -1); L = L + G_[..., None] * c + up(dl)[..., None]; out = im.copy(); out[p] = np.clip(np.exp(L[p]) - 6, 0, 255).astype(np.uint8); return out

def paint_outliers(p, v, mu, nv, kd, vl, st_=(.07, .15)):
    """手すり・色つきの柱など、地面の上の物が細く写りこんだ所をならす。本番の細かさの絵 p（対数）の色みが、ほかの写真との多数決 mu（25 cm）の色みと大きくちがう所（歩道では、多数決よりずっと暗い所 = 柱やその影も）だけ、多数決の色にする。ほかの写真が 1 枚もない所はそのまま"""
    sg, sl = v['sg'], v['sl']; q = np.zeros((v['n'], v['n'], 3), np.float32); k = np.zeros((v['n'],) * 2, np.float32); q[sl] = mu[sg]; k[sl] = nv[sg] > 1; hi, lo = (lambda c: (cv2.dilate(c, np.ones((3, 3), np.uint8)), cv2.erode(c, np.ones((3, 3), np.uint8))))(q - q.mean(-1, keepdims=True)); s = cv2.GaussianBlur(p, (0, 0), .8); c = s - s.mean(-1, keepdims=True); d = np.maximum(np.maximum(c - vl3(hi, vl), vl3(lo, vl) - c), 0).max(-1); w = np.clip((d - st_[0]) / (st_[1] - st_[0]), 0, 1) * vl(k); ql = q.mean(-1); f = np.zeros_like(k); f[sl] = kd[sg] == 2; w = np.maximum(w, np.clip((vl(cv2.erode(ql, np.ones((3, 3), np.uint8))) - s.mean(-1) - .22) / .16, 0, 1) * vl(f * k))
    if w.max() < .05: return p
    w = cv2.GaussianBlur(cv2.dilate(w, cv2.getStructuringElement(2, (5, 5))), (0, 0), .9)[..., None]; m = vl3(q, vl); return p * (1 - w) + w * (m + np.clip((p - s).mean(-1, keepdims=True), -.08, .08))
vl3 = lambda a, vl: np.stack([vl(a[..., j]) for j in range(3)], -1)

def calm(im, w, res):
    """航空写真のうち、日かげを明るくした所や 20 cm 写真の所に出る、緑や桃色のちらつき（圧縮のむらを強めたもの）をならす。w: 強さ（25 cm の格子）"""
    H = im.shape[0]; o = im.copy(); n = w.shape[0]; s = n / H; pad = int(2.4 / res)
    for e0 in range(0, H, 512):
        e1 = min(H, e0 + 512); f0, f1 = max(0, e0 - pad), min(H, e1 + pad); k = cv2.warpAffine(w, np.float32([[s, 0, .5 * s - .5], [0, s, (f0 + .5) * s - .5]]), (H, f1 - f0), flags=17, borderMode=cv2.BORDER_REPLICATE)
        if k.max() < .05: continue
        x = np.log(im[f0:f1].astype(np.float32) + 6); v = (im[f0:f1].max(-1) > 0).astype(np.float32); m = x.mean(-1, keepdims=True); c = x - m; g = lambda a, s_: cv2.GaussianBlur(a * v[..., None], (0, 0), s_) / np.maximum(cv2.GaussianBlur(v, (0, 0), s_), 1e-3)[..., None]; q = cv2.resize(np.dstack([c, m]) * v[..., None], None, fx=.25, fy=.25, interpolation=cv2.INTER_AREA); qv = cv2.resize(v, None, fx=.25, fy=.25, interpolation=cv2.INTER_AREA); s_ = .55 / res / 4; q = cv2.GaussianBlur(q, (0, 0), s_) / np.maximum(cv2.GaussianBlur(qv, (0, 0), s_), 1e-3)[..., None]; q = cv2.resize(q, (H, f1 - f0), interpolation=cv2.INTER_LINEAR); cl, ml = q[..., :3], q[..., 3:]
        d = c - cl; a = np.abs(d).max(-1, keepdims=True); d = d * (.15 + .85 * st(a, .16, .30)); e = m - ml; e = e * (.45 + .55 * st(np.abs(e), .14, .32)); y = cl + d + ml + e; k = k[..., None] * v[..., None]; y = x * (1 - k) + y * k; o[e0:e1] = np.clip(np.exp(y) - 6, 0, 255)[e0 - f0:e1 - f0]
    return o

def paint(im, cl, X, Y, V, kd, ft, src, tp, RF, dbg=None, pm=None):
    """im: 仕上げた地面の絵（4096²）、V: ground.py が位置と色を合わせた写真、src: もとの絵の出どころ（-2 5 cm, -3 20 cm, 0〜 360°, -1 写し取り）、tp: 5 cm 写真が当てにならない度合い、pm: 5 cm 写真の日かげの度合い"""
    import ground as G
    if os.environ.get('NRDUMP'):                                                               # 試し用: この段の材料だけを残す
        import pickle; pickle.dump(dict(im=im, cl=cl, lab=src, kd=kd, ft=ft, RF=RF.astype(np.float16), tp=tp, pm=None if pm is None else np.float16(pm), V=[{k: v[k] for k in v if k not in ('a', 'L0', 'ok0', 'bw0', 'L')} for v in V]), open(os.environ['NRDUMP'], 'wb'), 4); return im, np.zeros((4, 4), bool)
    RL, MG, N, RH, NH = G.RL, G.MG, G.N, G.RH, G.NH; q = int(MG / RL); nb = G.nblur; gb = G.gb; x0, y1 = X - MG - E0, Y + 250 + MG - N0; t0 = time.time()
    wn = np.where(src == -3, .9, np.where(src == -2, .9 * np.clip(tp * 1.5, 0, 1), 0.)) * ((kd == 1) | (kd == 2)); im = calm(im, gb(wn.astype(np.float32), .3)[q:-q, q:-q], RH)
    Lb = RF.astype(np.float32).copy(); Lb[q:-q, q:-q] = np.log(cv2.resize(im, (N - 2 * q, N - 2 * q), interpolation=cv2.INTER_AREA).astype(np.float32) + 6); inn = np.zeros((N, N), bool); inn[q:-q, q:-q] = 1
    TH = things(X, Y); G.G.update(P=F.poses(), z=G.dtm(X, Y), zl=G.dtm(X, Y, top=False), zf={}, img=G.G.get('img') or F.Images(nsd=6, nhd=2)); P = G.G['P']; M = PL.panos(); hc = {}
    for v in V: v['L'] = v['Lg']; hc.setdefault(str(M['M'][M['idx'][P['ids'][v['i']]]]['col']), []).append(float(P['C'][v['i']][2]) - float(G.zf(v['i'])(np.array([[v['C'][0]]]), np.array([[v['C'][1]]]))[0, 0]))
    pave = ((kd == 1) | (kd == 2)) & ~ft; dw = cv2.distanceTransform((~ft).astype(np.uint8), cv2.DIST_L2, 5) * RL; nw = np.clip(1 - (dw - .1) / .35, 0, 1).astype(np.float32); U = []
    for v in V:
        if 'okr' in v: v['od'] = np.clip(v['okr'].astype(np.float32) - v['ok'].astype(np.float32), 0, 1); v['ok'] = v['okr']      # od: ほかの写真と合わないとして捨てられた所（車・人・鉢植え、または新しい標示）
        m = M['M'][M['idx'][P['ids'][v['i']]]]; el = sun.at(G.utc(m['t'], P['kind'][v['i']]))[1]; rf = G.lerp_win(Lb, v); wr = np.zeros((v['n'],) * 2, np.float32); wr[v['sl']] = inn[v['sg']] & pave[v['sg']]; v['RL'] = RL; v['nb'] = nb; su0 = 'm' in v; v['L0r'] = (v['L'] - v['m'].astype(np.float32)[..., None] * v['rho'] if su0 else v['L']).astype(np.float32); relight(v, rf, wr, el); v['veg'] = np.clip((v['sh'][0].astype(np.float32) - np.maximum(v['sh'][1].astype(np.float32), 0)) / .5, 0, 1) * (v['sh'][0] > -.3) if (su0 or 'm' in v) and v.get('sh') is not None else None; h = G.HX if v['X'] else float(np.clip(np.median(hc[str(m['col'])]), 1.4, 2.6)); n = v['n']; sg, sl = v['sg'], v['sl']; r = v['r'].astype(np.float32); ok = v['ok'].astype(np.float32); w = lambda a, z=0.: G.lerp_win(a, dict(n=n, sl=sl, sg=sg, L=v['L']), z)
        T = streaks(v['C'], TH[TH[:, 3] > .14], v['x0'], v['y1'], n, RL, v['rad'], h); thin = streaks(v['C'], TH[TH[:, 3] <= .14], v['x0'], v['y1'], n, RL, v['rad'], h)
        if su0 or 'm' in v: ps = pole_shadows(TH, *sun.at(G.utc(m['t'], P['kind'][v['i']])), v['x0'], v['y1'], n, RL); T |= ps == 2; thin |= ps == 1
        b = PL.self_mask(P['kind'][v['i']], m=m); b = G.ipm(v['C'], P['R'][v['i']], (b > 0).astype(np.uint8) * 255, v['x0'], v['y1'], n, n, RL, G.zf(v['i']), 6) > 90; b = cv2.morphologyEx(b.astype(np.uint8), cv2.MORPH_CLOSE, np.ones((5, 5), np.uint8)); sm = cv2.distanceTransform(1 - b, cv2.DIST_L2, 5) * RL
        # 色と大きな濃淡: もとの絵に合わせる。ただし敷石の色のちがい（帯・歩道・車道）は写真のまま残す
        e = np.zeros((n, n, 3), np.float32); e[sl] = Lb[sg] - v['L'][sl]; k = np.zeros((n, n), np.float32); k[sl] = inn[sg] & pave[sg]; k *= (ok > .5) * ((T == 0) & (thin == 0)) / (1 + (r / 5) ** 2)
        if k.sum() < 15: U.append(None); continue
        o = k > .08; md = np.median(e[o], 0)
        for _ in range(2): z = k / (1 + (np.abs(e - md).max(-1) / .15) ** 4); md = (e * z[..., None]).sum((0, 1)) / max(z.sum(), 1e-3)
        su = 'm' in v; rb, sf, lf = (.45, 1.3, .55) if su else (.32, 1.6, .45); z = k / (1 + (np.abs(e - md).max(-1) / rb) ** 4) + 1e-5; f, zw = nb(e - md, z, sf / RL); f = f * np.clip(zw * 30, 0, 1)[..., None]; fl = f.mean(-1, keepdims=True); f = lf * np.tanh(fl / lf) + tint(f - fl); U.append(dict(f=md + f, T=T, thin=thin, sm=sm, h=h))
    J = [j for j, u in enumerate(U) if u]
    # ほかの日の写真・もとの絵との多数決（同じ日の写真は同じ影や水たまりを写すので、日ごとに 1 票）
    D = {}
    for j in J: D.setdefault(str(V[j]['t'])[:10], []).append(j)
    LY = [(Lb, np.where(inn, .55, 0.).astype(np.float32))]
    for d, js in D.items():
        a_ = np.zeros((N, N, 3), np.float32); w_ = np.full((N, N), 1e-4, np.float32); mu = None
        for it in range(3):
            a_[:] = 0; w_[:] = 1e-4
            for j in js:
                v, u = V[j], U[j]; sg, sl = v['sg'], v['sl']; a = (v['L'] + u['f'])[sl]; k = v['ok'][sl].astype(np.float32) * ((u['T'][sl] == 0) & (u['thin'][sl] == 0)) / (1 + (v['r'][sl].astype(np.float32) / 5.5) ** 2) ** 2 * (1 - .8 * (v['u'][sl].astype(np.float32) if 'm' in v else 0))
                if mu is not None: k = k / (1 + (np.abs(a - mu[sg]).max(-1) / .15) ** 2) ** 2
                a_[sg] += a * k[..., None]; w_[sg] += k
            mu = a_ / w_[..., None]
        LY.append((mu.astype(np.float16), np.clip(w_ * 4, 0, 1) * (.6 if d < '2023' else 1.) * (.45 if any('m' in V[j] for j in js) else 1.)))
    BR = [(d, bright(l, w)) for d, (l, w) in zip([''] + list(D), LY)]; W_ = sum(w for _, w in LY) + 1e-4; mu = sum(l.astype(np.float32) * w[..., None] for l, w in LY) / W_[..., None]
    for it in range(8):
        s = np.zeros((N, N, 3), np.float32); w = np.full((N, N), 1e-4, np.float32)
        for l, k in LY: l = l.astype(np.float32); k = k / (.03 + np.abs(l - mu).max(-1)); s += l * k[..., None]; w += k
        mu = s / w[..., None]
    nv_ = sum((w > .35).astype(np.uint8) for _, w in LY)                                          # 票の数
    # もとの絵の悪さ: 日なたの 5 cm 写真はそのままでもよく写っている。20 cm 写真・写し取った所はぼやけている
    ub = np.select([src == -2, src == -3, src >= 0], [.95 + .45 * tp, 1.9, 1.5], 2.5).astype(np.float32); az, el, _ = sun.best('pcrs', X, Y); ps = pole_shadows(TH, az, el, x0, y1, N, RL)
    for x, y, H, r in TH: cv2.circle(ps, (int((x - x0) / RL), int((y1 - y) / RL)), max(1, int((r + .3) / RL)), 1, -1)
    if UB[2] and pm is not None: ub = ub + UB[2] * np.clip(pm.astype(np.float32) * 1.4 - .2, 0, 1) * (src == -2)
    fr = fresh(J, V, U, BR[0][1].astype(np.float32), pave & inn) if UB[3] else 0.; ub = ub + UB[3] * fr
    ub = ub + .9 * ((ps > 0) & (src == -2)); df = differ(Lb, LY[1:], pave, nb); ub = ub + UB[0] * np.where(kd == 1, 1., .4) * (src == -2) + UB[1] * np.clip(df - .035, 0, .45); ub = np.where(kd == 3, .35, ub); ub = np.where(ft | ~inn, 0., ub); lab = np.full((N, N), -1, np.int32); cu = ub.copy(); cf = Lb.copy(); C_ = {}; AG = agree(J, V, U, Lb, nb, N)
    for j in J:
        v, u = V[j], U[j]; sg, sl = v['sg'], v['sl']; a = v['L'] + u['f']; dv = np.zeros((v['n'],) * 2, np.float32); dv[sl] = cv2.blur(np.abs(a[sl] - mu[sg]).max(-1), (3, 3)) * (nv_[sg] > 1); dk = np.zeros_like(dv); dk[sl] = cv2.blur((Lb[sg] - a[sl]).mean(-1), (3, 3)); dl = np.zeros_like(dv); dl[sl] = (mu[sg] - a[sl]).mean(-1); o = np.zeros_like(dv); o[sl] = pave[sg] * v['ok'][sl]; dl = nb(dl, o + 1e-4, .6 / RL)[0] * np.clip(gb(o, .6 / RL) * 3, 0, 1); w = lambda a_, z=0.: G.lerp_win(a_, v, z); c = cost(v, u['T'], u['thin'], dv, dl, dk, u['sm'], w(nw), P['kind'][v['i']]); c = np.where(c < 8, np.minimum(c + 2. * np.clip((AG[j] - .11) / .16, 0, 1), 7.9), c); c[sl] = np.where(pave[sg] | (kd[sg] == 0), c[sl], np.minimum(c[sl] + .6, 9.)); C_[j] = (c, a)
    for sw in range(3):
        if sw:                                                                                     # もとの絵にもどす方がよい所
            t = G.cut(ub, cu, np.minimum(np.abs(cf - Lb).max(-1) * 3, 1.5).astype(np.float32), .30, False) & (lab >= 0); lab[t] = -1; cu[t] = ub[t]; cf[t] = Lb[t]
        for j in sorted(J, key=lambda j: C_[j][0].min()):
            v = V[j]; sg, sl = v['sg'], v['sl']; c, a = C_[j][0][sl], C_[j][1][sl]; cu_ = cu[sg]
            if np.maximum(cu_ - c, 0).sum() < 6: continue
            t = G.cut(c, cu_, np.minimum(np.abs(cf[sg] - a).max(-1) * 3, 1.5).astype(np.float32), .30, True) & (c < 8) & (cu_ > 0)
            if t.any(): lab[sg] = np.where(t, j, lab[sg]); cu[sg] = np.where(t, c, cu_); cf[sg] = np.where(t[..., None], a, cf[sg])
    for j in np.unique(lab[lab >= 0]):                                                          # 小さすぎる切れはしは、もとの絵にもどす
        k, lb, s, _ = cv2.connectedComponentsWithStats((lab == j).astype(np.uint8), connectivity=4); sml = s[:, 4] < 20; sml[0] = False; lab[sml[lb]] = -1
    t1 = time.time()
    # 境目の大きな濃淡をなめらかに
    use = np.unique(lab[lab >= 0]); s_ = 1. / RL; lp = np.zeros((N, N, 3), np.float32); wp = np.zeros((N, N), np.float32); lo = {}
    k = gb((lab == -1).astype(np.float32), s_); lob = nb(Lb, (~ft).astype(np.float32) + 1e-3, s_)[0]; lp += lob * k[..., None]; wp += k
    for j in use:
        v = V[j]; sg, sl = v['sg'], v['sl']; c, a = C_[j]; o = (c < 8).astype(np.float32) * np.clip(2.4 - c * .8, .02, 1); lo[j] = nb(a, o + 1e-4, s_)[0]; k = np.zeros(o.shape, np.float32); k[sl] = lab[sg] == j; k = gb(k, s_) * np.clip(gb(o, s_) * 3, 0, 1); lp[sg] += (lo[j] * k[..., None])[sl]; wp[sg] += k[sl]
    lp /= np.maximum(wp, 1e-4)[..., None]
    # 本番の細かさで貼る
    out = np.zeros((NH, NH, 3), np.float32); wo = np.zeros((NH, NH), np.float32); o = im.copy(); fk = RL / RH
    lw = lambda a, a0, a1, e0, e1, ox=0, oy=0: cv2.warpAffine(a.astype(np.float32), np.float32([[RH / RL, 0, (a0 + .5) * RH / RL - .5 + q - ox], [0, RH / RL, (e0 + .5) * RH / RL - .5 + q - oy]]), (a1 - a0, e1 - e0), flags=17, borderMode=cv2.BORDER_REPLICATE); mk = lambda a: np.clip((a - .5) * 2.6 + .5, 0, 1)
    for j in use:
        v, u = V[j], U[j]; ys, xs = np.nonzero(lab == j); a0, a1, e0, e1 = (int(np.clip(z, 0, NH)) for z in ((xs.min() - 2 - q) * fk, (xs.max() + 3 - q) * fk, (ys.min() - 2 - q) * fk, (ys.max() + 3 - q) * fk))
        if a1 - a0 < 4 or e1 - e0 < 4: continue
        p = G.hd_piece((v['i'], v['C'], X - E0 + a0 * RH, Y + 250 - N0 - e0 * RH, e1 - e0, a1 - a0, v['g'], v.get('p'))); p = np.log(p.astype(np.float32) + 6); raw = p - v['g']; vl = lambda a: lw(a, a0, a1, e0, e1, v['c'], v['r0'])
        if 'm' in v: yb = cv2.GaussianBlur(p.mean(-1), (0, 0), 1.2); uu = vl(v['u']); m = vl(v['hard']) * (1 - uu) + np.clip((vl(v['AY']) - yb) / vl(v['gap']), 0, 1) * uu; m *= vl(v['dt']) > -2.; p = p + m[..., None] * v['rho']
        # 25 cm の絵（色合わせずみ）と同じ大きな濃淡になるように
        c, a = C_[j]; e = np.zeros(a.shape, np.float32); e[v['sl']] = lp[v['sg']] - lo[j][v['sl']]; el = e.mean(-1, keepdims=True); tg = a + np.clip(el, -.5, .5) + tint(e - el); pl = np.zeros((v['n'], v['n'], 3), np.float32); pw = np.zeros((v['n'],) * 2, np.float32); b0, b1, c0, c1 = xs.min() - 1 - v['c'], xs.max() + 2 - v['c'], ys.min() - 1 - v['r0'], ys.max() + 2 - v['r0']
        ss = cv2.warpAffine(cv2.blur(p, (4, 4)), np.float32([[fk, 0, (v['c'] - q + .5) * fk - .5 - a0], [0, fk, (v['r0'] - q + .5) * fk - .5 - e0]]), (v['n'], v['n']), flags=17, borderMode=cv2.BORDER_CONSTANT, borderValue=(-9, -9, -9)); gd = (ss.min(-1) > 1.2).astype(np.float32); d = nb(tg - ss, gd + 1e-5, .8 / RL)[0]; p = p + vl(d)
        if v['X'] or 'm' in v:                                                                   # 日かげを明るくした所: 圧縮による色のちらつきをならす（はっきりした色のちがいは残す）
            c_ = p.mean(-1, keepdims=True); c_, k_ = p - c_, c_; bl = lambda z, s__: cv2.resize(cv2.GaussianBlur(cv2.resize(z, None, fx=.25, fy=.25, interpolation=cv2.INTER_AREA), (0, 0), s__ / RH / 4), (z.shape[1], z.shape[0]), interpolation=cv2.INTER_LINEAR)
            if min(p.shape[:2]) > 12: wk = (.6 + .4 * m)[..., None] if 'm' in v else .6; q_ = bl(c_, .45); d_ = c_ - q_; e_ = d_ * (.15 + .85 * st(np.abs(d_).max(-1, keepdims=True), .14, .28)); p = k_ + q_ + d_ * (1 - wk) + e_ * wk; k2 = bl(k_, .45)[..., None]; d_ = k_ - k2; p = p - d_ * (.45 * (1 - st(np.abs(d_), .12, .30))) * (m[..., None] if 'm' in v else 0.)
        if not v['X']: lo_ = cv2.GaussianBlur(p, (0, 0), .8 / RH); e_ = p - lo_; p = lo_ + e_ * (.62 + .38 * st(np.abs(e_.mean(-1, keepdims=True)), .16, .40))
        if v.get('veg') is not None and float(v['veg'][v['sl']].max()) > .25: p = flecks(p, raw, v, a, [z for d, z in BR if d != str(v['t'])[:10]], vl)
        p = paint_outliers(p, v, mu, nv_, kd, vl); w = mk(lw(gb((lab == j).astype(np.float32), .6), a0, a1, e0, e1)); out[e0:e1, a0:a1] += p * w[..., None]; wo[e0:e1, a0:a1] += w
    wp_ = sum(k for _, k in LY[1:]) if len(LY) > 1 else None
    if wp_ is not None and (wp_ > .3).any(): M_ = (sum(l.astype(np.float32) * k[..., None] for l, k in LY[1:]) / np.maximum(wp_, 1e-4)[..., None])[q:-q, q:-q]; im = unmark(im, M_, wp_[q:-q, q:-q], pave[q:-q, q:-q], RH); im = vivid(im, Lb[q:-q, q:-q], M_, wp_[q:-q, q:-q], pave[q:-q, q:-q], RH, nb)
    wl = mk(lw(gb((lab == -1).astype(np.float32), .6), 0, NH, 0, NH))
    for e0 in range(0, NH, 512):
        e1 = min(NH, e0 + 512); k = wo[e0:e1] > 1e-3
        if not k.any(): continue
        b = np.log(im[e0:e1].astype(np.float32) + 6); vb = im[e0:e1].max(-1) > 0; w = np.where(vb, wl[e0:e1], 0); L = (out[e0:e1] + b * w[..., None]) / np.maximum(wo[e0:e1] + w, 1e-4)[..., None]; o[e0:e1] = np.where(k[..., None], np.clip(np.exp(L) - 6, 0, 255), im[e0:e1]).astype(np.uint8)
    print('relit', sum('m' in v for v in V), 'of', len(V), end=' '); print('near', X, Y, 'photos', len(V), len(J), 'used', len(use), 'share', round(float((lab >= 0)[pave & inn].mean()), 2), 't', round(t1 - t0, 1), round(time.time() - t1, 1), flush=True)
    if dbg is not None: dbg.update(lab=lab, cu=cu, mu=mu, C=C_, U=U, ub=ub, J=J, df=df, fr=fr)
    return o, (lab >= 0)[q:-q, q:-q]
