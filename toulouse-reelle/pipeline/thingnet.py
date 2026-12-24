"""things.py が見つけた物の種類を、小さな絵（32 × 32）で見分ける。絵の特徴は学習済みの小さなモデル（YOLO11s-cls、Ultralytics、AGPL-3.0。街のデータを作るときだけに使い、重みは配らない）で取り、
その上に、手で付けた名札（out/thing/lab）で覚えさせた重み（thingnet.npz）をのせる。
  det 環境の python thingnet.py export yolo11s-cls.pt      特徴を取る部分を onnx に（元: github.com/ultralytics/assets/releases/download/v8.4.0/yolo11s-cls.pt → WORK/models/cls/）
  python3 thingnet.py sheet out.jpg <番号> X,Y …     見分けたい物を 96 個ずつ並べた一覧（名札を付けるため）
  python3 thingnet.py label <番号> <文字列>            一覧の順に 1 文字ずつ
  python3 thingnet.py train                           覚えさせる
文字: b かごのごみ箱 / w 車輪つきごみ箱 / c 四輪の大きなごみ箱 / u 地下ごみの投入口 / g 資源ごみの大箱 / s 短い車止め / e 電気などの箱 / n ベンチ / h いす / t テーブル / p 植木箱・鉢 / k 券売機 / y 消火栓 / m ポスト / q 石の立方体 / x ちがう物
"""
import sys, os, json, math, base64, glob, numpy as np, cv2
HERE = os.path.dirname(os.path.abspath(__file__)); LET = 'bwcugsenhtpkymxq'; NET = os.path.join(HERE, 'thingnet.npz'); WORK = os.environ.get('TLS_WORK', '/tmp'); LAB = WORK + '/out/thing/lab'; BACK = WORK + '/models/cls/feat.onnx'
GN = ('bin', 'bench', 'planter', 'box', 'meter', 'table', 'chair', 'hydrant'); _S = {}; PX = 128

def dec(t): return cv2.imdecode(np.frombuffer(base64.b64decode(t), np.uint8), cv2.IMREAD_COLOR)
def feat(g, h, w): h, w = max(h, .1), max(w, .1); return np.float32([*(g == k for k in GN), *(math.exp(-((h - m) / s) ** 2) for m, s in ((.65, .14), (.95, .14), (1.2, .15), (1.8, .25))), *(math.exp(-((w - m) / s) ** 2) for m, s in ((.3, .1), (.5, .12), (.8, .2), (1.4, .4))), min(h, 3), min(w, 3), math.log(h / w)])

def deep(thumbs):
    """小さな絵 → 1280 個の特徴（左右を返した絵との平均、長さ 1）"""
    if 'b' not in _S:
        import onnxruntime as ort; o = ort.SessionOptions(); o.intra_op_num_threads = 1; o.log_severity_level = 3; _S['b'] = ort.InferenceSession(BACK, o, providers=['CPUExecutionProvider'])
    x = np.stack([cv2.resize(dec(t), (PX, PX), interpolation=cv2.INTER_CUBIC) for t in thumbs])[..., ::-1].astype(np.float32).transpose(0, 3, 1, 2) / 255; r = [_S['b'].run(None, {'x': q})[0] for i in range(0, len(x), 16) for q in (np.ascontiguousarray(np.concatenate([x[i:i + 16], x[i:i + 16][..., ::-1]])),)]; f = np.concatenate([(a[:len(a) // 2] + a[len(a) // 2:]) / 2 for a in r]); return f / np.maximum(np.linalg.norm(f, axis=1, keepdims=True), 1e-6)

def logit(f, geo):
    if 'w' not in _S: _S['w'] = dict(np.load(NET))
    q = _S['w']; return np.concatenate([(f - q['m']) * q['s'], (geo - q['gm']) / q['gs'] * q['gk']], 1) @ q['W'] + q['b']
def probs(f, geo): y = logit(f, geo); y = np.exp(y - y.max(1, keepdims=True)); return y / y.sum(1, keepdims=True)

def predict(thumbs, geo, wt):
    """1 つの物の、何枚もの小さな絵 → 種類ごとの確からしさ（LET の順）"""
    y = logit(deep(thumbs), geo); w = np.float64(wt)[:, None]; y = (y * w).sum(0) / w.sum(); y = np.exp(y - y.max()); return y / y.sum()

def objs(X, Y):
    import things as T
    R = []
    for o in T.merge(X, Y):
        if o[0] not in GN: continue
        q = [v for v in o[11] if v[4] < len(T.TH) and T.TH[v[4]]]
        if q: R.append(dict(c=[X, Y], g=o[0], x=o[1], y=o[2], z=o[3], h=o[4], w=o[5], s=o[6], n=o[7], wd=o[8], v=[[T.TH[v[4]], v[1], v[2], v[3], v[5]] for v in q]))
    return R

def sheet(out, k, cells, per=96, nc=12, px=160):
    import things as T, lanterns as LA, panolib as PL, facades as F
    from common import E0, N0
    os.makedirs(LAB, exist_ok=True); P = F.poses(); M = PL.panos(); C = P['C']; L = []; old = {(round(o['x'], 1), round(o['y'], 1), o['g']) for f in glob.glob(LAB + '/*.json') for o in json.load(open(f))['o']}
    for X, Y in cells: L += [o for o in objs(X, Y) if (round(o['x'], 1), round(o['y'], 1), o['g']) not in old]
    g = np.random.default_rng(k); q = np.array([dict(bin=.5 + 1.5 * (o['w'] > .75 or o['h'] > 1.25), bench=.5, planter=2.2, box=3., meter=1.6, table=2., chair=.6, hydrant=4.)[o['g']] for o in L])
    if os.path.exists(NET):                                                                  # 今の見分けで迷う物を多めに
        for i, o in enumerate(L): p = np.sort(predict([v[0] for v in o['v']], np.stack([feat(o['g'], v[4], v[1]) for v in o['v']]), [v[3] for v in o['v']]))[::-1]; q[i] *= .35 + 2.2 * (1 - p[0] + p[1])
    i = g.choice(len(L), min(per, len(L)), replace=False, p=q / q.sum()); L = [L[j] for j in i]; ca = {}; I = []
    for n, o in enumerate(L):
        d = np.hypot(C[:, 0] + E0 - o['x'], C[:, 1] + N0 - o['y']); d = np.where(P['use'], d, 99); d = np.where(d < 2.2, 50, d); b = None
        for i in np.argsort(d)[:1]:
            m = M['M'][M['idx'][P['ids'][i]]]; f = PL.ppath(m, 'hd'); f = f if os.path.exists(f) else PL.get_pano(m, 'sd'); a = ca[i] if i in ca else cv2.imread(f); ca = {i: a} if len(ca) > 8 else {**ca, i: a}; b = LA.view(a, C[i], P['R'][i], np.array([o['x'] - E0, o['y'] - N0, o['z'] + o['h'] / 2]), 1.35, px)[0]
        t = cv2.resize(dec(max(o['v'], key=lambda v: v[3])[0]), (56, 56), interpolation=cv2.INTER_CUBIC); b[-56:, -56:] = t; cv2.putText(b, f"{n} {o['g'][:3]} {o['h']:.1f}x{o['w']:.1f}", (2, 11), 0, .40, (0, 0, 0), 2); cv2.putText(b, f"{n} {o['g'][:3]} {o['h']:.1f}x{o['w']:.1f}", (2, 11), 0, .40, (0, 255, 255), 1); I.append(b)
    while len(I) % nc: I.append(np.zeros((px, px, 3), np.uint8))
    cv2.imwrite(out, np.vstack([np.hstack(I[i:i + nc]) for i in range(0, len(I), nc)]), [1, 88]); json.dump(dict(o=L, l=''), open(f'{LAB}/{k}.json', 'w')); print(len(L), 'objects')

def sheetraw(out, k, cells, groups=('chair', 'table', 'planter'), per=96, nc=12, px=160):
    """1 枚ごとの検出（まとめる前）を並べた一覧"""
    import things as T, lanterns as LA, panolib as PL, facades as F
    from common import E0, N0
    P = F.poses(); M = PL.panos(); at = {str(v): i for i, v in enumerate(P['ids'])}; L = []; g = np.random.default_rng(k)
    for X, Y in cells:
        R, ids, D = T.spots(X, Y)
        for v in R:
            if T.NAMES[int(v[0])] in groups and v[8] < 11 and T.TH[int(v[22])] and .3 < v[4] < 2.5 and .2 < v[5] < 3 and v[6] > .07 and X <= v[1] + E0 < X + 250 and Y <= v[2] + N0 < Y + 250: L.append((dict(c=[X, Y], g=T.NAMES[int(v[0])], x=v[1] + E0, y=v[2] + N0, z=v[3], h=round(v[4], 2), w=round(v[5], 2), s=v[6], n=1, wd='', v=[[T.TH[int(v[22])], v[5], v[8], v[6], v[4]]]), ids[int(v[9])], v[3]))
    L = [L[i] for i in g.choice(len(L), min(per, len(L)), replace=False)]; I = []; ca = {}
    for n, (o, pid, z) in enumerate(L):
        i = at[pid]; m = M['M'][M['idx'][P['ids'][i]]]; f = PL.ppath(m, 'hd'); f = f if os.path.exists(f) else PL.get_pano(m, 'sd'); a = ca[i] if i in ca else cv2.imread(f); ca = {i: a} if len(ca) > 6 else {**ca, i: a}; b = LA.view(a, P['C'][i], P['R'][i], np.array([o['x'] - E0, o['y'] - N0, z + o['h'] / 2]), max(o['h'], o['w']) * .72, px)[0]; cv2.rectangle(b, (int(px / 2 - px / 2 * o['w'] / 2 / (max(o['h'], o['w']) * .72)), int(px / 2 - px / 2 * o['h'] / 2 / (max(o['h'], o['w']) * .72))), (int(px / 2 + px / 2 * o['w'] / 2 / (max(o['h'], o['w']) * .72)), int(px / 2 + px / 2 * o['h'] / 2 / (max(o['h'], o['w']) * .72))), (0, 255, 0), 1); cv2.putText(b, f"{n} {o['g'][:3]} {o['h']:.1f}x{o['w']:.1f}", (2, 11), 0, .40, (0, 0, 0), 2); cv2.putText(b, f"{n} {o['g'][:3]} {o['h']:.1f}x{o['w']:.1f}", (2, 11), 0, .40, (0, 255, 255), 1); I.append(b)
    while len(I) % nc: I.append(np.zeros((px, px, 3), np.uint8))
    cv2.imwrite(out, np.vstack([np.hstack(I[i:i + nc]) for i in range(0, len(I), nc)]), [1, 88]); json.dump(dict(o=[{q: (float(w) if isinstance(w, np.floating) else w) for q, w in o.items()} for o, _, _ in L], l=''), open(f'{LAB}/{k}.json', 'w'), default=float); print(len(L), 'objects')

def label(k, s):
    f = f'{LAB}/{k}.json'; J = json.load(open(f)); s = ''.join(s.split()); assert len(s) == len(J['o']) and all(c in LET + '?' for c in s), (len(s), len(J['o']), [c for c in s if c not in LET + '?']); J['l'] = s; json.dump(J, open(f, 'w')); print({c: s.count(c) for c in sorted(set(s))})

def train():
    from scipy.optimize import minimize
    D = []; no = 0
    for f in sorted(glob.glob(LAB + '/*.json')):
        J = json.load(open(f))
        for o, c in zip(J['o'], J['l']):
            if c == '?': continue
            no += 1; D += [(v[0], feat(o['g'], v[4], v[1]), LET.index(c), no, v[3]) for v in o['v']]
    A = deep([d[0] for d in D]); G = np.stack([d[1] for d in D]); Y = np.array([d[2] for d in D]); O = np.array([d[3] for d in D]); wv = np.array([d[4] for d in D]); print(len(D), 'pictures of', no, 'objects'); K = len(LET)
    def fit(tr, lam, gk):
        m = A[tr].mean(0); s = 1 / (A[tr].std(0) + .3 * A[tr].std()); s = s / math.sqrt(A.shape[1]) * 3; gm, gs = G[tr].mean(0), G[tr].std(0) + .15; F = lambda i: np.concatenate([(A[i] - m) * s, (G[i] - gm) / gs * gk], 1); X = F(tr); y = Y[tr]; n = np.bincount(y, minlength=K); c = 1 / np.maximum(np.bincount(O[tr]), 1)[O[tr]]; w = c * (len(tr) / np.maximum(n, 6))[y] ** .4; w /= w.sum(); T = np.eye(K)[y] * .94 + .06 / K
        def loss(v):
            W = v[:-K].reshape(-1, K); z = X @ W + v[-K:]; z -= z.max(1, keepdims=True); p = np.exp(z); p /= p.sum(1, keepdims=True); d = (p - T) * w[:, None]; return -(w[:, None] * T * np.log(p + 1e-9)).sum() + lam * (W ** 2).sum(), np.r_[(X.T @ d + 2 * lam * W).ravel(), d.sum(0)]
        r = minimize(loss, np.zeros((X.shape[1] + 1) * K), jac=True, method='L-BFGS-B', options=dict(maxiter=250)); W = r.x[:-K].reshape(-1, K); b = r.x[-K:]; return dict(m=m, s=s, gm=gm, gs=gs, gk=gk, W=W, b=b), lambda i: F(i) @ W + b
    ob = np.unique(O); np.random.default_rng(1).shuffle(ob); best = None
    for lam in (3e-4, 1e-3, 3e-3):
        for gk in (.25, .6):
            M = np.zeros((K, K), int)
            for k in range(5):
                te = np.isin(O, ob[k::5]); f = fit(np.nonzero(~te)[0], lam, gk)[1]
                for o in ob[k::5]: i = np.nonzero(O == o)[0]; M[Y[i[0]], int((f(i) * wv[i, None]).sum(0).argmax())] += 1
            a = np.trace(M) / M.sum(); print('lam', lam, 'gk', gk, 'accuracy', round(a, 3), flush=True); best = max(best or (0,), (a, lam, gk, M.tolist()))
    print('    ' + '  '.join(f'{c:>2}' for c in LET)); [print(c, ' ', '  '.join(f'{v:2d}' if v else ' .' for v in r)) for c, r in zip(LET, best[3])]
    q = fit(np.arange(len(D)), best[1], best[2])[0]; np.savez_compressed(NET, **{k: np.float32(v) for k, v in q.items()}); print(os.path.getsize(NET) // 1024, 'KB')

def export(src):
    os.environ['YOLO_OFFLINE'] = 'true'; os.environ.setdefault('YOLO_CONFIG_DIR', os.path.join(os.path.dirname(os.path.abspath(src)), 'cfg'))
    import torch, torch.nn as nn, ultralytics.nn.modules.block as B, ultralytics.nn.modules.conv as C, ultralytics.nn.modules.head as H, ultralytics.nn.tasks as K
    q = lambda M, n, ks: [(getattr(M, k), f'ultralytics.nn.{n}.{k}') for k in ks]; safe = [getattr, set, nn.SiLU, nn.BatchNorm2d, nn.ModuleList, nn.Sequential, nn.Conv2d, nn.Dropout, nn.Identity, nn.Linear, nn.AdaptiveAvgPool2d, *[(type(k, (), dict(__init__=lambda s, *a: None, BILINEAR='bilinear')), 'torchvision.transforms.' + k) for k in ('functional.InterpolationMode', 'transforms.CenterCrop', 'transforms.Compose', 'transforms.Normalize', 'transforms.Resize', 'transforms.ToTensor')], *q(B, 'modules.block', ('Attention', 'Bottleneck', 'C2PSA', 'C3k', 'C3k2', 'PSABlock')), *q(C, 'modules.conv', ('Conv',)), *q(H, 'modules.head', ('Classify',)), (K.ClassificationModel, 'ultralytics.nn.tasks.ClassificationModel')]
    with torch.serialization.safe_globals(safe): m = torch.load(src, map_location='cpu', weights_only=True)['model'].float().eval()
    m.fuse(verbose=False); L = list(m.model); h = L[-1]; net = nn.Sequential(*L[:-1], h.conv, h.pool, nn.Flatten(1)).eval(); torch.onnx.export(net, (torch.rand(2, 3, PX, PX),), BACK, input_names=['x'], output_names=['f'], dynamic_axes=dict(x={0: 'n'}, f={0: 'n'}), opset_version=17, dynamo=False); print(os.path.getsize(BACK) // 1024, 'KB')

if __name__ == '__main__':
    if sys.argv[1] == 'sheet': sheet(sys.argv[2], int(sys.argv[3]), [tuple(map(int, a.split(','))) for a in sys.argv[4:]])
    elif sys.argv[1] == 'raw': sheetraw(sys.argv[2], int(sys.argv[3]), [tuple(map(int, a.split(','))) for a in sys.argv[4:]])
    elif sys.argv[1] == 'label': label(int(sys.argv[2]), sys.argv[3])
    elif sys.argv[1] == 'export': export(sys.argv[2])
    else: train()
