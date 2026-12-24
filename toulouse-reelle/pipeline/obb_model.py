"""向きつきで車を見つける学習済みモデル（Ultralytics YOLOv8m-obb、DOTA の航空写真で学習、AGPL-3.0）を、onnx に直す。
学習済みの重みは配らず、街のデータを作るときだけに使う。
元: https://github.com/ultralytics/assets/releases/download/v8.3.0/yolov8m-obb.pt → WORK/models/obb/
.pt は「プログラムが入っていることもある形」なので、そのまま読み込まずに、数の表と層の名前だけを取り出して、網を自分で組み立てる。
  python3 -I obb_model.py yolov8m-obb.pt yolov8m-obb.onnx
"""
import sys, pickle, zipfile, collections, numpy as np

class Box:
    """中身を動かさずに、名前と値だけを持つ入れ物"""
    def __init__(s, *a, **k): s.args = a
    def __setstate__(s, d): s.__dict__.update(d if isinstance(d, dict) else {'state': d})

def read(p):
    z = zipfile.ZipFile(p); root = [n for n in z.namelist() if n.endswith('data.pkl')][0][:-8]; T = {'HalfStorage': np.float16, 'FloatStorage': np.float32, 'LongStorage': np.int64, 'DoubleStorage': np.float64, 'IntStorage': np.int32, 'BoolStorage': np.bool_, 'ByteStorage': np.uint8}; made = {}
    def tensor(st, off, size, stride, *a):
        n = int(np.prod(size)) if len(size) else 1
        return np.lib.stride_tricks.as_strided(st[off:], size, [q * st.itemsize for q in stride]).copy() if n else np.zeros(size, st.dtype)
    class U(pickle.Unpickler):
        def find_class(s, m, n):
            if m == 'collections' and n == 'OrderedDict': return collections.OrderedDict
            if n in T: return T[n]
            if n == '_rebuild_tensor_v2': return tensor
            if n == '_rebuild_parameter': return lambda d, *a: d
            if n in ('dict', 'set', 'list', 'tuple', 'slice', 'int', 'float', 'bool') and m in ('builtins', '__builtin__'): return {'dict': dict, 'set': set, 'list': list, 'tuple': tuple, 'slice': slice, 'int': int, 'float': float, 'bool': bool}[n]
            return made.setdefault((m, n), type(n, (Box,), {'mod': m}))
        def persistent_load(s, q): return np.frombuffer(z.read(root + 'data/' + q[2]), q[1])
    return U(z.open(root + 'data.pkl')).load()

def build(ck, out):
    import onnx; from onnx import helper as H, numpy_helper as NH, TensorProto as TP
    m = ck.get('ema') or ck['model']; kid = lambda q, n=None: q._modules if n is None else q._modules[n]; seq = lambda q: list(q._modules.values()); nd, ini, k = [], [], [0]
    def new(p='t'): k[0] += 1; return f'{p}{k[0]}'
    def const(v, ty=np.float32): n = new('c'); ini.append(NH.from_array(np.asarray(v, ty), n)); return n
    def op(ty, xs, n=1, **kw): o = [new() for _ in range(n)]; nd.append(H.make_node(ty, xs, o, **kw)); return o[0] if n == 1 else o
    def conv2d(q, x, W=None, b=None):
        W = q._parameters['weight'].astype(np.float32) if W is None else W; b = q._parameters.get('bias') if b is None else b; ks, st, pd = list(q.kernel_size), list(q.stride), list(q.padding); return op('Conv', [x, const(W)] + ([const(b)] if b is not None else []), kernel_shape=ks, strides=st, pads=pd + pd, group=int(q.groups), dilations=list(q.dilation))
    def conv(q, x):                                                                          # Conv + BatchNorm（1 つにまとめる）+ SiLU
        c, b = kid(q, 'conv'), kid(q)['bn'] if 'bn' in kid(q) else None; W = c._parameters['weight'].astype(np.float64); B = np.zeros(len(W)) if c._parameters.get('bias') is None else c._parameters['bias'].astype(np.float64)
        if b is not None: g, h, u, v = [t.astype(np.float64) for t in (b._parameters['weight'], b._parameters['bias'], b._buffers['running_mean'], b._buffers['running_var'])]; s = g / np.sqrt(v + b.eps); W = W * s[:, None, None, None]; B = (B - u) * s + h
        x = conv2d(c, x, W.astype(np.float32), B.astype(np.float32)); a = kid(q).get('act'); a = type(a).__name__ if a is not None else 'SiLU'
        return x if a == 'Identity' else op('Mul', [x, op('Sigmoid', [x])])
    def bottle(q, x): y = conv(kid(q, 'cv2'), conv(kid(q, 'cv1'), x)); return op('Add', [x, y]) if q.add else y
    def layer(q, x):
        t = type(q).__name__
        if t == 'Conv': return conv(q, x)
        if t == 'C2f':
            y = conv(kid(q, 'cv1'), x); a = [*op('Split', [y], 2, axis=1, num_outputs=2)]
            for b in seq(kid(q, 'm')): a.append(bottle(b, a[-1]))
            return conv(kid(q, 'cv2'), op('Concat', a, axis=1))
        if t == 'SPPF':
            k_ = kid(q, 'm').kernel_size; k_ = k_ if isinstance(k_, int) else k_[0]; a = [conv(kid(q, 'cv1'), x)]
            for _ in range(3): a.append(op('MaxPool', [a[-1]], kernel_shape=[k_, k_], strides=[1, 1], pads=[k_ // 2] * 4))
            return conv(kid(q, 'cv2'), op('Concat', a, axis=1))
        if t == 'Upsample': return op('Resize', [x, '', const([1, 1, 2, 2])], mode='nearest', coordinate_transformation_mode='asymmetric', nearest_mode='floor')
        if t == 'Concat': return op('Concat', x, axis=1)
        if t == 'Sequential':
            for b in seq(q): x = layer(b, x)
            return x
        if t == 'Conv2d': return conv2d(q, x)
        raise SystemExit('知らない層: ' + t)
    y = []; x = 'x'; L = seq(kid(m, 'model')); O = []
    for i, q in enumerate(L):
        f = q.f; f = [f] if isinstance(f, int) else list(f); a = [x if j == -1 else y[j] for j in f]
        if type(q).__name__ == 'OBB':
            nc, rm = int(q.nc), int(q.reg_max)
            for j, z in enumerate(a):                                                        # 出力: (左上右下までの距離 4, 角度 1, 種類 nc)。段ごとに別々に出す
                b = layer(seq(kid(q, 'cv2'))[j], z); c = op('Sigmoid', [layer(seq(kid(q, 'cv3'))[j], z)]); t = op('Mul', [op('Sub', [op('Sigmoid', [layer(seq(kid(q, 'cv4'))[j], z)]), const(.25)]), const(np.pi)])
                sh = op('Shape', [b]); hw = op('Slice', [sh, const([2], np.int64), const([4], np.int64), const([0], np.int64)]); b = op('Reshape', [b, op('Concat', [const([1, 4, rm], np.int64), hw], axis=0)]); b = op('ReduceSum', [op('Mul', [op('Softmax', [b], axis=2), const(np.arange(rm).reshape(1, 1, rm, 1, 1))]), const([2], np.int64)], keepdims=0)
                nd.append(H.make_node('Concat', [b, t, c], [f'y{j}'], axis=1)); O.append(H.make_tensor_value_info(f'y{j}', TP.FLOAT, [1, 5 + nc, None, None]))
        else: x = layer(q, a if type(q).__name__ == 'Concat' else a[0]); y.append(x)
    g = H.make_graph(nd, 'obb', [H.make_tensor_value_info('x', TP.FLOAT, [1, 3, None, None])], O, ini); M = H.make_model(g, opset_imports=[H.make_opsetid('', 18)], ir_version=9); onnx.checker.check_model(M); onnx.save(M, out); print('層', len(L), '種類', nc, getattr(m, 'names', None), 'stride', getattr(m, 'stride', None))

if __name__ == '__main__': build(read(sys.argv[1]), sys.argv[2])
