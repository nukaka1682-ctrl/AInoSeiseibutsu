"""360° 写真での確かめ: 点の集まり（車・低い木・塀など）が、近くの写真のどの領域に写っているかを数える。
領域は Cityscapes の 19 種（0 車道 1 歩道 2 建物 3 塀 4 柵 5 柱 6 信号 7 標識 8 木 9 土・草 10 空 11 人 12 乗り手 13 車 14 トラック 15 バス 16 電車 17 バイク 18 自転車）"""
import os, numpy as np
from common import *
import facades as F, panolib as PL
from scipy.spatial import cKDTree

class Votes:
    def __init__(s, X, Y, B, m=45, n=80):
        s.on = os.path.exists(OUT + '/pose/final.json')
        if not s.on: return
        P = F.poses(); c = P['C']; k = np.nonzero((np.abs(c[:, 0] + E0 - X - 125) < 125 + m) & (np.abs(c[:, 1] + N0 - Y - 125) < 125 + m) & P['use'])[0]; s.M = PL.panos(); s.k = k; s.C = c[k]; s.R = P['R'][k]; s.kind = P['kind'][k]; s.id = [P['ids'][i] for i in k]
        s.day = np.array([str(s.M['M'][s.M['idx'][i]]['t'])[:10] for i in s.id]); s.t = cKDTree(s.C[:, :2]) if len(k) else None; s.on = len(k) > 0; s.sg = {}; s.n = n; s.scene = F.Scene(B, X, Y, m=m) if s.on else None
    def seg(s, i):
        if i not in s.sg:
            a = PL.seg(s.M['M'][s.M['idx'][s.id[i]]]); full = np.full((PL.SEG_W // 2, PL.SEG_W), 255, np.uint8)
            if a is not None: full[PL.SEG_Y0:PL.SEG_Y0 + PL.SEG_H] = a; full[PL.self_mask(s.kind[i]) > .5] = 255
            if len(s.sg) >= s.n: s.sg.pop(next(iter(s.sg)))
            s.sg[i] = full
        return s.sg[i]
    def ask(s, pts, rmax=26., rmin=2.5, kmax=8):
        """pts: 点 (n, 3)（原点 E0, N0, H0）。[(日付, 距離, 領域ごとの割合 (19,)), …]。建物に隠れる写真は使わない"""
        if not s.on: return []
        c = pts.mean(0); i = np.array(s.t.query_ball_point(c[:2], rmax), int)
        if not len(i): return []
        d = np.hypot(*(s.C[i, :2] - c[:2]).T); q = d > rmin; i, d = i[q], d[q]; o = np.argsort(d)[:kmax * 3]; i, d = i[o], d[o]
        if not len(i): return []
        top = np.r_[c[:2], pts[:, 2].max() + .1]; v = ~s.scene.blocked(s.C[i], np.repeat(top[None], len(i), 0) * 1.0, eps=.5); i, d = i[v][:kmax], d[v][:kmax]; r = []
        for j, e in zip(i, d):
            u = (pts - s.C[j]) @ s.R[j]; l = np.linalg.norm(u, axis=1); lon = np.arctan2(u[:, 0], u[:, 1]); lat = np.arcsin(np.clip(u[:, 2] / l, -1, 1)); a = s.seg(j); h = a[np.clip(((.5 - lat / np.pi) * PL.SEG_W / 2).astype(int), 0, PL.SEG_W // 2 - 1), ((lon / (2 * np.pi) + .5) * PL.SEG_W).astype(int) % PL.SEG_W]; h = h[h < 19]
            if len(h) > .4 * len(pts): r.append((s.day[j], float(e), np.bincount(h, minlength=19) / len(h)))
        return r

VEG, CAR = [8], [13, 14, 15]
def unvox(q, n=1 << 30):
    """trees.py の升目 → 点 (n, 3)（L93 と標高）"""
    import base64
    b = base64.b64decode(q[9]); o = []; v = k = a = 0
    for c in b:
        v |= (c & 127) << k
        if c & 128: k += 7
        else: a += v; o.append(a); v = k = 0
    i = np.array(o, np.int64); D = q[8]; vs = q[6] / 100; p = np.stack([i % (D[0] * D[1]) % D[0], i % (D[0] * D[1]) // D[0], i // (D[0] * D[1])], -1); return i, (p + np.array(q[7]) + .5) * vs

def check(X, Y, out, cl, dbg=None):
    """小物と木を写真で確かめる。out['car'] から、いまは車のない所を除き、out['tree'] に木ごとの判定（0 = 消す、1 = そのまま、z = その高さ(m)より下の葉を消す）を入れる"""
    import facades_run as FR
    B = FR.charts_of(X, Y)[0]; V = Votes(X, Y, B); O = np.array([E0, N0, H0]); p = f'{OUT}/tree/{X}_{Y}.json'; J = json.load(open(p)) if os.path.exists(p) else []; T = []; rng = np.random.default_rng(1); can = []
    for q in J:
        if q[0] != 7 and q[4] > 4: can.append(q)
    CT = cKDTree(np.float64([q[1:3] for q in can])) if can else None; r = 250 / cl.shape[0] if cl is not None else 1; at = lambda x, y: int(cl[min(cl.shape[0] - 1, max(0, int((Y + 250 - y) / r))), min(cl.shape[1] - 1, max(0, int((x - X) / r)))]) if cl is not None else 0
    for q in J:
        i, P = unvox(q); h = P[:, 2] - q[3]; keep = 1
        if q[0] == 7:                                                                         # 生け垣・低木: 木の下や舗装の上の物は、写真に緑が写っていなければ消す
            a = V.ask((P if len(P) < 90 else P[rng.choice(len(P), 90, False)]) - O); s = [v[2][VEG].sum() / max(1e-3, 1 - v[2][11:19].sum()) for v in a if v[2][11:19].sum() < .6]; s = float(np.median(s)) if s else -1
            und = CT is not None and any(np.abs(np.array(can[k][1:3]) - q[1:3]).max() < 1.2 + .28 * can[k][4] for k in CT.query_ball_point(q[1:3], 9)); pav = at(q[1], q[2]) in (1, 2)
            if s >= 0: keep = 0 if s < (.42 if und else .22) else 1
            elif und and pav or h.max() < 1.0 and pav: keep = 0
            if dbg is not None: dbg.append(('low', q[1], q[2], round(h.max(), 1), len(P), 'und' if und else '', at(q[1], q[2]), round(s, 2), len(a), keep))
        else:
            top = q[4]
            a = V.ask((P if len(P) < 90 else P[rng.choice(len(P), 90, False)]) - O, rmax=34., rmin=3.5) if top > 2.5 else []; s = [v[2][VEG].sum() for v in a]; m = float(np.median(s)) if s else -1; days = len({v[0] for v in a})
            if days >= 2 and max(s) < .12 or len(a) >= 3 and max(s) < .06: keep = 0            # 切られた木
            elif top > 5 and q[0] != 5:                                                        # 街路樹の下枝: 樹冠からはなれた低い点（人・車・日よけ）を除く
                lo = h < 2.6; f = lo.mean(); hb = float(np.percentile(h, 4)); keep = round(max(2.3, min(hb - .9, 3.2)), 2) if f < .10 else 1
            if dbg is not None: dbg.append(('tree', q[1], q[2], top, len(P), q[0], at(q[1], q[2]), round(m, 2), len(a), keep))
        T.append(keep)
    out['tree'] = T; K = []; Q = []
    for c in out['car']:
        x, y, z, a, l, w, hm = c[:7]; e = np.radians(a); u, v, k = [g.ravel() for g in np.meshgrid(np.linspace(-.42, .42, 7) * l, np.linspace(-.42, .42, 4) * w, [.35, .75, 1.15])]; P = np.stack([x + u * np.cos(e) - v * np.sin(e), y + u * np.sin(e) + v * np.cos(e), z + k], -1); r_ = V.ask(P - O, rmax=22., rmin=2.); s = [t[2][CAR].sum() for t in r_ if t[2][11:13].sum() < .4]; dy = {}
        for t in r_:
            if t[2][11:13].sum() < .4: dy[t[0]] = max(dy.get(t[0], 0), t[2][CAR].sum())
        seen, has = len(dy), sum(t > .45 for t in dy.values()); pv = np.mean([at(x + f * l * np.cos(e) - g * w * np.sin(e), y + f * l * np.sin(e) + g * w * np.cos(e)) == 2 for f in (-.4, 0, .4) for g in (-.4, 0, .4)]); ok = 2 if has > 0 else 1 if seen == 0 and pv < .6 or seen == 1 and pv < .3 and (len(s) < 3 or max(s) > .2) else 0; Q.append((c, ok, pv))
        if dbg is not None: dbg.append(('car', x, y, round(l, 1), round(pv, 2), seen, has, [round(t, 2) for t in s], ok))
    G = [q[0] for q in Q if q[1] == 2]                                                       # 写真の日にたまたま空いていた駐車の列: すぐ近くに確かな車があれば残す
    for c, ok, pv in Q:
        if ok or pv < .3 and any(np.hypot(c[0] - g[0], c[1] - g[1]) < 7.5 and min(abs(c[3] - g[3]) % 90, 90 - abs(c[3] - g[3]) % 90) < 12 for g in G): K.append(c)
    out['car'] = K; return out
