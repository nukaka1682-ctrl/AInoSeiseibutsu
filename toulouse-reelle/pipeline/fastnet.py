"""学習済みモデル（onnx）を動かす。$WORK/models/ovlib に OpenVINO があり、CPU に AMX があれば、そちらを使う（onnxruntime の 2〜4 倍速い。点数の差は 0.03 以内）。
使い方は onnxruntime と同じ: net(道).run(None, {'x': 配列}) → [結果]"""
import os, sys
from common import WORK

class _OV:
    def __init__(s, f, n):
        sys.path.append(WORK + '/models/ovlib'); import openvino as ov
        s.m = ov.Core().compile_model(f, 'CPU', {'INFERENCE_NUM_THREADS': n, 'NUM_STREAMS': 1, 'PERFORMANCE_HINT': 'LATENCY', 'INFERENCE_PRECISION_HINT': 'bf16', 'ENABLE_CPU_PINNING': False}); s.r = s.m.create_infer_request(); s.k = s.m.outputs
    def run(s, _, x): a = s.r.infer({k: v for k, v in x.items()}); return [a[k].astype('float32') for k in s.k]

def net(f, n=1):
    if not os.environ.get('NOOV') and os.path.isdir(WORK + '/models/ovlib/openvino'):
        try:
            if 'amx_bf16' in open('/proc/cpuinfo').read(): return _OV(f, n)
        except Exception as e: print('fastnet', type(e).__name__, str(e)[:120], file=sys.stderr, flush=True)
    import onnxruntime as ort; o = ort.SessionOptions(); o.intra_op_num_threads = n; o.log_severity_level = 3; return ort.InferenceSession(f, o, providers=['CPUExecutionProvider'])
