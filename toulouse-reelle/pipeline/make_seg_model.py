"""領域分けモデル（DeepLabv3 MobileNetV2 Cityscapes、Google 公開）を、必要な部分だけの軽い int8 の ONNX にする。
元: https://storage.googleapis.com/download.tensorflow.org/models/deeplabv3_mnv2_cityscapes_train_2018_02_05.tar.gz を tf2onnx で mnv2_768.onnx に変換したもの。
入力 x: [1,3,H,W]（-1..1）、出力: 1/8 の大きさの 19 クラスの点数"""
import sys, glob, cv2, numpy as np, onnx, os
from onnx import helper, numpy_helper as nh, TensorProto
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import *
MD = WORK + '/models'

def trim(src, H, W):
    m = onnx.load(src); g = m.graph; N = list(g.node); a = [i for i, n in enumerate(N) if n.name == 'MobilenetV2/Conv/Conv2D'][0]; b = [i for i, n in enumerate(N) if n.name == 'logits/semantic/BiasAdd'][0]
    N = N[a:b + 1]; N[0].input[0] = 'x'; h8, w8 = (H + 7) // 8, (W + 7) // 8; I = {i.name: i for i in g.initializer}; new = []
    for n in N:
        if n.op_type == 'AveragePool': n = helper.make_node('GlobalAveragePool', list(n.input), list(n.output), name=n.name)
        if n.op_type == 'Resize': I['up_scale'] = nh.from_array(np.float32([1, 1, h8, w8]), 'up_scale'); n.input[2] = 'up_scale'
        new.append(n)
    use = {x for n in new for x in n.input}; gg = helper.make_graph(new, 'seg', [helper.make_tensor_value_info('x', TensorProto.FLOAT, [1, 3, H, W])], [helper.make_tensor_value_info(new[-1].output[0], TensorProto.FLOAT, [1, 19, h8, w8])], [v for k, v in I.items() if k in use])
    mm = helper.make_model(gg, opset_imports=[helper.make_opsetid('', 13)]); mm.ir_version = 8; onnx.checker.check_model(mm); return mm

def prep(bgr): return ((bgr[:, :, ::-1].astype(np.float32) / 127.5) - 1).transpose(2, 0, 1)[None].copy()

if __name__ == '__main__':
    from onnxruntime.quantization import quantize_static, CalibrationDataReader, QuantType, QuantFormat
    from onnxruntime.quantization.shape_inference import quant_pre_process
    fs = sorted(glob.glob(RAW + '/calib/*.jpg')); rng = np.random.default_rng(1); fs = list(rng.choice(fs, min(37, len(fs)), replace=False))
    onnx.save(trim(MD + '/mnv2_768.onnx', 769, 2049), MD + '/seg_f32.onnx'); onnx.save(trim(MD + '/mnv2_768.onnx', 385, 513), MD + '/_s.onnx'); quant_pre_process(MD + '/_s.onnx', MD + '/_sp.onnx', skip_symbolic_shape=True)
    class R(CalibrationDataReader):
        def __init__(s): s.i = iter(fs); s.k = 0
        def get_next(s):
            f = next(s.i, None)
            if f is None: return None
            a = cv2.resize(cv2.imread(f), (2048, 1024), interpolation=cv2.INTER_AREA); x = (s.k * 397) % 1500; y = [200, 330, 463][s.k % 3]; s.k += 1; return {'x': prep(a[y:y + 385, x:x + 513])}
    quantize_static(MD + '/_sp.onnx', MD + '/_sq.onnx', R(), quant_format=QuantFormat.QDQ, per_channel=True, activation_type=QuantType.QUInt8, weight_type=QuantType.QInt8, op_types_to_quantize=['Conv'], extra_options={'ActivationSymmetric': False, 'CalibMaxIntermediateOutputs': 4})
    q = onnx.load(MD + '/_sq.onnx'); g = q.graph
    for i, t in enumerate(g.initializer):
        if t.name == 'up_scale': g.initializer[i].CopyFrom(nh.from_array(np.float32([1, 1, 97, 257]), 'up_scale'))
    g.input[0].type.tensor_type.shape.dim[2].dim_value = 769; g.input[0].type.tensor_type.shape.dim[3].dim_value = 2049; o = g.output[0].type.tensor_type.shape; o.dim[2].dim_value = 97; o.dim[3].dim_value = 257; del g.value_info[:]
    onnx.save(q, MD + '/seg_q.onnx'); print('saved')
