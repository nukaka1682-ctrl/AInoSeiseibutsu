"""壁の部品を「命令」で記録する。頂点を全部書く代わりに、壁の面 1 つと、その上の 四角・箱・くぼみ 1 個ずつを 1 行にする。
頂点に戻すのは遊ぶ側（web/js/code.js）。長さは cm、明るさは 0〜255。
面:   [向き（1 周 = 65536）, 原点 x, 原点 y（5 mm 単位・タイルの中）, 模様の始まり（m、24 の余り）]
命令: k（下 2 bit = 種類 0 四角 1 箱 2 くぼみ 3 横向きの四角、4 下の面、8 上の面、16 模様の座標つき）, f 面, c 色と模様の番号, a 明るさ, t z 左下, w h 大きさ, o q 壁からの出（奥・手前）
壁:   多角形を三角に分けた物（窓の穴あき）"""
import math, numpy as np

class Cmd:
    def __init__(s, raw): s.raw = raw; s.F, s.fx, s.K, s.UV, s.pal, s.P = [], {}, [], [], {}, []
    def add(s, *a, **k): s.raw.add(*a, **k)
    def face(s, f):
        k = (*f.d[:2], f.c, f.t0)
        if k not in s.fx: s.fx[k] = len(s.F); tb = math.floor(f.t0); s.F.append((math.atan2(f.d[1], f.d[0]), *(f.d[:2] * tb + f.n[:2] * f.c), tb % 24, tb))
        return s.fx[k]
    def col(s, m, c): k = (int(m), *(int(v) for v in np.clip(np.round(np.broadcast_to(np.asarray(c, float), 3)), 0, 255))); return s.pal.setdefault(k, len(s.pal))
    def cmd(s, f, kind, t0, z0, t1, z1, o0, o1, m, c, a, uv=None):
        i = s.face(f); tb = s.F[i][4]; r = lambda v: int(round(float(v) * 100)); x0, x1, y0, y1 = r(t0 - tb), r(t1 - tb), r(z0), r(z1)
        if uv is not None: kind |= 16; s.UV.append([int(round(float(np.clip(v, -127, 127)) * 256)) for v in (uv[0][0], uv[0][1], uv[2][0], uv[2][1])])
        s.K.append((kind, i, s.col(m, c), int(np.clip(round(float(a) * 255), 0, 255)), x0, y0, x1 - x0, y1 - y0, r(o0), r(o1)))
    def mur(s, f, V, I, m, c, a):
        i = s.face(f); tb = s.F[i][4]; s.P.append((i, s.col(m, c), np.round((V - [tb, 0]) * 100).astype(int), np.clip(np.round(np.broadcast_to(a, len(V)) * 255), 0, 255).astype(int), np.asarray(I)))
    def out(s, O):
        """{名前: 配列}。色の表も返す"""
        if not s.K and not s.P: return {}
        e = 1 if max(max(abs(x - O[0]), abs(y - O[1])) for _, x, y, _, _ in s.F) < 163 else 2; F = np.array([(round(a / math.tau * 65536) % 65536, round((x - O[0]) * 200 / e), round((y - O[1]) * 200 / e), p) for a, x, y, p, _ in s.F]); R = dict(F=F[:, 0].astype(np.uint16), X=F[:, 1].astype(np.int16), Y=F[:, 2].astype(np.int16), S=F[:, 3].astype(np.uint8))
        if np.abs(F[:, 1:3]).max() > 32767: raise ValueError('面の基準点がタイルから遠すぎる')
        R['e'] = np.array([e], np.uint8)                                  # 原点の単位（1 = 5 mm、2 = 1 cm。大きい建物がはみ出すタイルだけ 2）
        q = np.array(list(s.pal), np.uint8).reshape(-1, 4); R['pal'] = q
        if s.K: K = np.array(s.K); R.update(k=K[:, 0].astype(np.uint8), f=K[:, 1].astype(np.uint16), c=K[:, 2].astype(np.uint16), a=K[:, 3].astype(np.uint8), **{n: K[:, 4 + i].astype(np.int16) for i, n in enumerate('tzwhoq')})
        if s.UV: R['uv'] = np.array(s.UV, np.int16)                       # 2 次元の列は、縦（u0 だけ、v0 だけ …）に並べて書かれる
        if s.P: R.update(pf=np.array([p[0] for p in s.P], np.uint16), pc=np.array([p[1] for p in s.P], np.uint16), pn=np.array([len(p[2]) for p in s.P], np.uint16), pi=np.array([p[4].size for p in s.P], np.uint16), pt=np.concatenate([p[2][:, 0] for p in s.P]).astype(np.int16), pz=np.concatenate([p[2][:, 1] for p in s.P]).astype(np.int16), pa=np.concatenate([p[3] for p in s.P]).astype(np.uint8), px=np.concatenate([p[4].ravel() for p in s.P]).astype(np.uint16))
        return R
