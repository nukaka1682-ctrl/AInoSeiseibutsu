"""航空写真に写り込んだ車・人・日よけなど（一時的な物）を見分ける、小さな学習器。

手本は人手で作らず、(1) 撮影日のちがう 2 種類の航空写真（5 cm と 20 cm）の食い違い、(2) vehicles.py が 5 cm 写真で見つけた車の四角、から自動で作る:
片方だけが周りの舗装とちがう色なら、そこには一時的な物がある。両方に同じ形で写る物（横断歩道など）は路面の模様。
20 cm 写真の車も見分けられるように、5 cm 写真を 20 cm なみにぼかした絵も教材にする。こうして覚えた見分け方を、2 枚を比べられない細い路地にも使う。
  cars.py data procs n [半径] / cars.py roof procs / cars.py train steps / cars.py show X,Y out.jpg
"""
import os, sys, json, time, glob, numpy as np, cv2
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
cv2.setNumThreads(1)
import ground as GR
from ground import gb, nblur, RL, N, MG
from common import *
CD = OUT + '/car'; NCH = 14; KEEP = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'carnet.npz')      # 覚えた結果（リポジトリに置く。消えたら困るもの）

def feats(kind, X, Y, q, S, blur=False):
    """学習器への入力 (14, N, N) uint8: 12.5 cm の対数の絵を 2×2 ずつ束ね、周り 10 m の平均を引いた物 + 影 + 明るさ"""
    a = GR.PK.ortho_tile(X - MG, Y - MG, X + 250 + MG, Y + 250 + MG, 2 * N, kind)
    if blur: k = int(round((250 + 2 * MG) / .2)); a = cv2.resize(cv2.GaussianBlur(cv2.resize(a, (k, k), interpolation=cv2.INTER_AREA), (0, 0), .55), (2 * N, 2 * N), interpolation=cv2.INTER_LINEAR)
    L = np.log(a.astype(np.float32) + 6)
    if kind == 'hr': L = L * np.float32(GR.CAL['a']) + np.float32(GR.CAL['b'])
    m = (q['have'] > 0) & ~q['fe']; c, w = nblur(q['L'], m.astype(np.float32) + 1e-3, 10 / RL); o = np.empty((NCH, N, N), np.uint8); Q = lambda v, k, b: np.clip(v * k + b, 0, 255).astype(np.uint8)
    for i in range(4): o[i * 3:i * 3 + 3] = Q(L[i // 2::2, i % 2::2] - c, 70, 128).transpose(2, 0, 1)
    o[12] = Q(q['m'], 200, 20); o[13] = Q(c.mean(-1) - 4.4, 60, 128); return o

def labels(p, h):
    """手本: 1 = 一時的な物、0 = 路面、255 = 分からない"""
    f = lambda q: nblur(q['Lc'], q['base'] + 1e-3, 1.1)[0]; fp, fh = f(p), f(h); both = (p['base'] > 0) & (h['base'] > 0) & (h['near'] < .5) & (p['near'] < .5) & (np.abs(p['dt']) > 1.0) & (np.abs(h['dt']) > 1.0); both &= ~(cv2.dilate((p['grn'] | h['grn']).astype(np.uint8), np.ones((5, 5), np.uint8)) > 0); bgm = GR.reference(p, h, np.zeros((N, N), np.float32), np.zeros((N, N), np.float32))[4]; K = np.ones((5, 5), np.uint8); r = []; rng = lambda a: (cv2.erode(a, K), cv2.dilate(a, K)); E = [np.abs(a - bgm).max(-1) for a in (fp, fh)]
    for a, b, e, g in ((fp, fh, E[0], E[1]), (fh, fp, E[1], E[0])):
        lo, hi = rng(b); d = np.maximum(np.maximum(lo - a, a - hi), 0).max(-1); pos = (both & (d > .22) & (e > g + .10) & (e > .24)).astype(np.uint8); pos = cv2.morphologyEx(cv2.morphologyEx(pos, cv2.MORPH_CLOSE, np.ones((3, 3), np.uint8)), cv2.MORPH_OPEN, np.ones((2, 2), np.uint8)); n, lb, st, _ = cv2.connectedComponentsWithStats(pos); keep = np.zeros(n, bool); keep[1:] = (st[1:, 4] * RL * RL > .5) & (st[1:, 4] * RL * RL < 90); big = cv2.morphologyEx((e > .35).astype(np.uint8), cv2.MORPH_OPEN, np.ones((5, 5), np.uint8)) > 0; neg = both & (d < .07) & ~big; o = np.full((N, N), 255, np.uint8); o[neg] = 0; o[keep[lb]] = 1; r.append(o)
    return r

def boxes(X, Y, th, g):
    """5 cm 写真で見つけた車の四角（g m 太らせる）を塗った絵 (N, N)"""
    import vehicles as VH; o = np.zeros((N, N), np.uint8)
    for x, y, a, l, w, s, k in VH.get(X, Y, MG):
        if s < th or l > 14: continue
        e = np.radians(a); u = np.float64([[-1, -1], [1, -1], [1, 1], [-1, 1]]) * (l / 2 + g, w / 2 + g); q = np.c_[(x - X + MG + u[:, 0] * np.cos(e) - u[:, 1] * np.sin(e)) / RL, (Y + 250 + MG - y - u[:, 0] * np.sin(e) - u[:, 1] * np.cos(e)) / RL]; cv2.fillPoly(o, [np.int32(q * 8)], 1, cv2.LINE_8, 3)
    return o > 0

def one(t):
    X, Y = t; f = f'{CD}/{X}_{Y}'
    if os.path.exists(f + '.npy'): return
    try:
        B, _, _ = GR.FR.charts_of(X, Y); S = GR.geometry(X, Y, B); p = GR.aerial('pcrs', X, Y, S); h = GR.aerial('hr', X, Y, S); l = labels(p, h); a, b = boxes(X, Y, .45, -.05), boxes(X, Y, .2, .45); l[1][b & (l[1] == 1)] = 255; l[0][b & (l[0] == 0)] = 255; l[0][a] = 1; l.append(l[0]); np.save(f + '_l.npy', np.stack(l)); np.save(f + '.npy', np.stack([feats('pcrs', X, Y, p, S), feats('hr', X, Y, h, S), feats('pcrs', X, Y, p, S, True)])); print(X, Y, [round(float((a == v).mean()), 4) for a in l for v in (1, 0)], flush=True)
    except Exception as e: print('FAIL', X, Y, repr(e)[:200], flush=True)

def roof(t):
    """かわら屋根の手本（値 2）: 建物の輪郭の内側で、赤みのある所。軒が道にかぶって写り込んだ所を見分けるため"""
    X, Y = t; f = f'{CD}/{X}_{Y}_l.npy'; l = np.load(f); l[l == 2] = 255; B, _, _ = GR.FR.charts_of(X, Y); S = GR.geometry(X, Y, B)
    for k, (kind, e) in enumerate((('pcrs', 2.), ('hr', 4.), ('pcrs', 2.))):
        a = GR.PK.ortho_tile(X - MG, Y - MG, X + 250 + MG, Y + 250 + MG, N, kind); L = gb(np.log(a.astype(np.float32) + 6), 1.5); q = cv2.erode((S['ft'] > 0).astype(np.uint8), cv2.getStructuringElement(2, (2 * int(e / RL) + 1,) * 2)) > 0; q &= (S['hb'] > 3) & (S['hv'] < 1.5) & (L[..., 2] - L[..., 0] > .22) & (a.max(-1) > 0); l[k][q & (l[k] == 255)] = 2
    np.save(f, l); print('roof', X, Y, round(float((l == 2).mean()), 3), flush=True)

# ---------------------------------------------------------------- 学習器（小さな U 字の網）
WD = [16, 40, 56, 72]
def spec():
    """(名前, 入力の数, 出力の数)"""
    o = [('a0', NCH, WD[0])]
    for i in range(1, 4): o += [(f'a{i}', WD[i - 1], WD[i]), (f'b{i}', WD[i], WD[i])]
    return o + [(f'u{i}', WD[i + 1] + WD[i], WD[i]) for i in (2, 1, 0)] + [('o', WD[0], 1)]

def train(steps, bs=8, cs=128, seed=1):
    import jax, jax.numpy as jnp
    fs = sorted(glob.glob(CD + '/*_l.npy')); X_ = [np.load(f[:-6] + '.npy', mmap_mode='r') for f in fs]; L = [np.load(f) for f in fs]; rng = np.random.default_rng(seed); P = {}
    for n, i, o in spec(): P[n] = (rng.normal(0, np.sqrt(2 / (9 * i)), (3, 3, i, o)).astype(np.float32) * (.1 if n == 'o' else 1), np.zeros(o, np.float32) - (2 if n == 'o' else 0))
    if os.path.exists(CD + '/net.npz') and '--more' in sys.argv: Z = np.load(CD + '/net.npz'); P = {n: (Z[n + '_w'], Z[n + '_b']) for n, _, _ in spec()}
    cv = lambda p, x: jax.lax.conv_general_dilated(x, p[0], (1, 1), 'SAME', dimension_numbers=('NHWC', 'HWIO', 'NHWC')) + p[1]; R = jax.nn.relu; pool = lambda x: jax.lax.reduce_window(x, -jnp.inf, jax.lax.max, (1, 2, 2, 1), (1, 2, 2, 1), 'VALID'); up = lambda x: jnp.repeat(jnp.repeat(x, 2, 1), 2, 2)
    def net(P, x):
        s = []
        for i in range(4):
            x = R(cv(P[f'a{i}'], x if i == 0 else pool(x))); x = R(cv(P[f'b{i}'], x)) if i else x; s.append(x)
        for i in (2, 1, 0): x = R(cv(P[f'u{i}'], jnp.concatenate([up(x), s[i]], -1)))
        return cv(P['o'], x)[..., 0]
    def loss(P, x, y): z = net(P, x); k = y != 255; t = ((y == 1) | (y == 2)).astype(jnp.float32); l = jnp.maximum(z, 0) - z * t + jnp.log1p(jnp.exp(-jnp.abs(z))); w = k * (1 + 1.5 * (y == 1) - .6 * (y == 2)); return (l * w).sum() / (w.sum() + 1)
    @jax.jit
    def step(P, m, v, x, y, lr, t):
        l, g = jax.value_and_grad(loss)(P, x, y); gn = jnp.sqrt(sum((a ** 2).sum() for a in jax.tree.leaves(g))); g = jax.tree.map(lambda a: a * jnp.minimum(1, 1 / (gn + 1e-6)), g); m = jax.tree.map(lambda a, b: .9 * a + .1 * b, m, g); v = jax.tree.map(lambda a, b: .999 * a + .001 * b * b, v, g); P = jax.tree.map(lambda p, a, b: p - lr * (a / (1 - .9 ** t)) / (jnp.sqrt(b / (1 - .999 ** t)) + 1e-8) - lr * 1e-4 * p, P, m, v); return P, m, v, l
    PT = [[np.argwhere(l == 1) for l in q] for q in L]; NG = [[np.argwhere(l[::4, ::4] == 0) * 4 for l in q] for q in L]; RF = [[np.argwhere(l[::6, ::6] == 2) * 6 for l in q] for q in L]; val = list(range(0, len(fs), 9)); tr = [i for i in range(len(fs)) if i not in val]; w = np.array([sum(map(len, PT[i])) for i in tr], float) ** .5 + 1; w /= w.sum()
    def crop(i, k, c, aug=True):
        y0, x0 = np.clip(c - cs // 2 + (rng.integers(-40, 41, 2) if aug else 0), 0, N - cs); a = np.asarray(X_[i][k][:, y0:y0 + cs, x0:x0 + cs]); l = L[i][k][y0:y0 + cs, x0:x0 + cs]; b = a.astype(np.float32)
        if aug:
            q = b[:12].reshape(2, 2, 3, cs, cs); f = rng.integers(8)                                    # 裏返し・回転は、束ねた 2×2 の並びも一緒に
            if f & 1: q = q[:, ::-1, :, :, ::-1]; b = b[:, :, ::-1]; l = l[:, ::-1]
            if f & 2: q = q[::-1, :, :, ::-1]; b = b[:, ::-1]; l = l[::-1]
            if f & 4: q = q.transpose(1, 0, 2, 4, 3); b = b.transpose(0, 2, 1); l = l.T
            b = np.concatenate([q.reshape(12, cs, cs) * rng.uniform(.9, 1.1) + rng.normal(0, 4, (12, 1, 1)).reshape(4, 3, 1, 1).mean(0, keepdims=True).repeat(4, 0).reshape(12, 1, 1), b[12:]]); b[13] += rng.normal(0, 8)
        return ((b - 128) / 64).transpose(1, 2, 0), l
    def batch(ix, aug=True):
        A = []; B = []
        for j in range(bs):
            i = int(rng.choice(tr, p=w)) if aug else int(rng.choice(val)); k = int(rng.integers(3)); u = rng.random(); q = PT[i][k] if u < .5 and len(PT[i][k]) else RF[i][k] if u < .68 and len(RF[i][k]) else NG[i][k]; a, l = crop(i, k, q[rng.integers(len(q))] if len(q) else np.array([N // 2, N // 2]), aug); A.append(a); B.append(l)
        return np.stack(A), np.stack(B)
    m = jax.tree.map(jnp.zeros_like, P); v = jax.tree.map(jnp.zeros_like, P); VB = [batch(val, False) for _ in range(8)]; f = jax.jit(net); t0 = time.time(); r = []
    for t in range(1, steps + 1):
        x, y = batch(tr); lr = 1.5e-3 * min(1, t / 60) * (.5 + .5 * np.cos(np.pi * t / steps)) + 2e-5; P, m, v, l = step(P, m, v, x, y, lr, t); r.append(float(l))
        if t % 50 == 0 or t == steps:
            z = np.concatenate([np.asarray(f(P, a))[b != 255] for a, b in VB]); y = np.concatenate([b[b != 255] for _, b in VB]); h = z > 0; q = [round(float(h[y == v].mean()), 3) for v in (1, 2, 0)]; print(t, 'loss', round(np.mean(r), 4), 'hit obj/roof/ground', q, round(time.time() - t0), 's', flush=True); r = []
            np.savez(CD + '/net.npz', **{n + '_w': np.asarray(P[n][0]) for n in P}, **{n + '_b': np.asarray(P[n][1]) for n in P})
    np.savez_compressed(KEEP, **{n + k: np.asarray(P[n][i]).astype(np.float16) for n in P for i, k in enumerate(('_w', '_b'))}); export()

def export():
    """onnx にする（学習器の部品がなくても、onnxruntime だけで使える）"""
    import onnx; from onnx import helper as H, numpy_helper as NH_, TensorProto as TP
    os.makedirs(CD, exist_ok=True); Z = {k: v.astype(np.float32) for k, v in np.load(KEEP).items()}; nd = []; ini = [NH_.from_array(np.float32([1, 1, 2, 2]), 'sc')]; k = [0]
    def cv(n, x, act=True):
        ini.extend([NH_.from_array(Z[n + '_w'].transpose(3, 2, 0, 1), n + 'w'), NH_.from_array(Z[n + '_b'], n + 'b')]); nd.append(H.make_node('Conv', [x, n + 'w', n + 'b'], [n], kernel_shape=[3, 3], pads=[1, 1, 1, 1]))
        if act: nd.append(H.make_node('Relu', [n], [n + 'r'])); return n + 'r'
        return n
    x = 'x'; s = []
    for i in range(4):
        if i: nd.append(H.make_node('MaxPool', [x], [f'p{i}'], kernel_shape=[2, 2], strides=[2, 2])); x = f'p{i}'
        x = cv(f'a{i}', x); x = cv(f'b{i}', x) if i else x; s.append(x)
    for i in (2, 1, 0): nd.append(H.make_node('Resize', [x, '', 'sc'], [f'q{i}'], mode='nearest', coordinate_transformation_mode='asymmetric', nearest_mode='floor')); nd.append(H.make_node('Concat', [f'q{i}', s[i]], [f'c{i}'], axis=1)); x = cv(f'u{i}', f'c{i}')
    x = cv('o', x, False); nd.append(H.make_node('Sigmoid', [x], ['y'])); g = H.make_graph(nd, 'cars', [H.make_tensor_value_info('x', TP.FLOAT, [1, NCH, None, None])], [H.make_tensor_value_info('y', TP.FLOAT, [1, 1, None, None])], ini); md = H.make_model(g, opset_imports=[H.make_opsetid('', 17)], ir_version=9); onnx.checker.check_model(md); t = f'{CD}/net.{os.getpid()}.tmp'; onnx.save(md, t); os.replace(t, CD + '/net.onnx')

_se = None
def mask(kind, X, Y, q, S):
    """一時的な物の確からしさ (N, N) 0..1"""
    global _se
    if _se is None:
        import onnxruntime as ort
        if not os.path.exists(CD + '/net.onnx'): export()                                       # 学習の結果がなければ、ここで止まる（黙って素通りさせない）
        o = ort.SessionOptions(); o.intra_op_num_threads = 2; o.enable_cpu_mem_arena = o.enable_mem_pattern = False; _se = ort.InferenceSession(CD + '/net.onnx', o, providers=['CPUExecutionProvider'])
    x = (feats(kind, X, Y, q, S).astype(np.float32) - 128) / 64; z = _se.run(None, {'x': x[None]})[0][0, 0]
    if 'calm' in q: z = np.where(cv2.morphologyEx(q['calm'].astype(np.uint8), cv2.MORPH_OPEN, np.ones((3, 3), np.uint8)) > 0, np.minimum(z, .15), z)      # せまい通りの日かげは、両がわの屋根とまちがわれやすい
    return np.maximum(z, boxes(X, Y, .3, .25).astype(np.float32)) if kind == 'pcrs' else z      # 5 cm 写真では、向きつきの検出器が見つけた車も必ず除く

if __name__ == '__main__':
    os.makedirs(CD, exist_ok=True); m = sys.argv[1]
    if m == 'data':
        from multiprocessing import Pool
        n, k = int(sys.argv[2]), int(sys.argv[3]); fs = [tuple(map(int, os.path.basename(f)[:-4].split('_'))) for f in glob.glob(OUT + '/bld/*_*.pkl')]; R_ = float(sys.argv[4]) if len(sys.argv) > 4 else 2500; fs = sorted(c for c in fs if np.hypot(c[0] + 125 - 573886, c[1] + 125 - 6279052) < R_); np.random.default_rng(3).shuffle(fs)
        with Pool(n, maxtasksperchild=4) as p: list(p.imap_unordered(one, fs[:k]))
    elif m == 'roof':
        from multiprocessing import Pool
        with Pool(int(sys.argv[2]), maxtasksperchild=6) as p: list(p.imap_unordered(roof, [tuple(map(int, os.path.basename(f)[:-6].split('_'))) for f in glob.glob(CD + '/*_l.npy')]))
    elif m == 'train': train(int(sys.argv[2]))
    elif m == 'export': export()
    else:
        X, Y = map(int, sys.argv[2].split(',')); B, _, _ = GR.FR.charts_of(X, Y); S = GR.geometry(X, Y, B); o = []
        for k in ('pcrs', 'hr'): q = GR.aerial(k, X, Y, S); z = mask(k, X, Y, q, S); a = q['a'].copy(); b = a.copy(); b[z > .5] = b[z > .5] // 2 + np.uint8([0, 0, 127]); o.append(np.hstack([a, b]))
        cv2.imwrite(sys.argv[3], np.vstack(o), [1, 88])
