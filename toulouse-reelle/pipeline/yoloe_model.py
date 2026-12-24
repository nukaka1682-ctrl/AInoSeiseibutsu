"""写真の中の物（街灯・ごみ箱・パラソル・いす…）を見つける学習済みモデル YOLOE-11 prompt-free（Ultralytics、AGPL-3.0）を、必要な言葉だけに絞って onnx に直す。
学習済みの重みは配らず、街のデータを作るときだけに使う。
元: https://github.com/ultralytics/assets/releases/download/v8.3.0/yoloe-11m-seg-pf.pt（11s も同じ） → WORK/models/yoloe/
.pt は「プログラムが入っていることもある形」なので、使われている部品の名前を先に調べて、その部品だけを許して読み込む（weights_only）。
  <torch の入った python> yoloe_model.py yoloe-11m-seg-pf.pt yoloe-m.onnx
出力 1 つめ: [候補, 4 + 言葉の数]（x0 y0 x1 y1 と、言葉ごとの 0..1）。言葉の並びは WORDS（names.json にも書く）
"""
import os, sys, json
os.environ.setdefault('YOLO_CONFIG_DIR', os.path.join(os.path.dirname(os.path.abspath(sys.argv[1] if len(sys.argv) > 1 else '.')), 'cfg')); os.environ['YOLO_OFFLINE'] = 'true'
WORDS = ['lamp', 'lantern', 'street light', 'wall lamp', 'lamp post', 'light fixture', 'light', 'traffic light', 'pole', 'post', 'traffic sign', 'street sign', 'sign', 'signage', 'parking sign', 'warning sign', 'stop sign', 'parking meter', 'meter', 'ticket booth', 'waste container', 'bin', 'recycling bin', 'garbage', 'mailbox', 'hydrant', 'bench', 'park bench', 'umbrella', 'chair', 'folding chair', 'stool', 'table', 'picnic table', 'flower box', 'flower bed', 'pot', 'flower', 'plant', 'planting', 'shrub', 'bush', 'tree', 'bicycle', 'motorbike', 'motorcycle', 'moped', 'scooter', 'car', 'van', 'truck', 'bus', 'person', 'billboard', 'advertisement', 'poster', 'bulletin board', 'screen', 'monitor', 'statue', 'sculpture', 'fountain', 'barrier', 'fence', 'traffic cone', 'cone', 'chain', 'manhole', 'manhole cover', 'canopy', 'tent', 'flag', 'banner', 'clock', 'camera', 'airconditioning', 'air conditioner', 'window', 'balcony', 'door', 'phone box', 'phone booth', 'bus stop', 'shelter', 'box', 'cabinet', 'barrel', 'vase', 'stairs', 'storefront']

def load(f):
    import torch, torch.nn as nn, ultralytics.nn.modules.block as B, ultralytics.nn.modules.conv as C, ultralytics.nn.modules.head as H, ultralytics.nn.tasks as K
    q = lambda M, n, ks: [(getattr(M, k), f'ultralytics.nn.{n}.{k}') for k in ks]
    safe = [getattr, set, nn.SiLU, nn.BatchNorm2d, nn.ModuleList, nn.Sequential, nn.Conv2d, nn.ConvTranspose2d, nn.Identity, nn.Linear, nn.MaxPool2d, nn.Upsample, *q(B, 'modules.block', ('Attention', 'BNContrastiveHead', 'Bottleneck', 'C2PSA', 'C3k', 'C3k2', 'DFL', 'PSABlock', 'Proto', 'SPPF')), *q(C, 'modules.conv', ('Concat', 'Conv', 'DWConv')), *q(H, 'modules.head', ('LRPCHead', 'SAVPE', 'YOLOESegment')), (K.YOLOESegModel, 'ultralytics.nn.tasks.YOLOESegModel')]
    with torch.serialization.safe_globals(safe): return torch.load(f, map_location='cpu', weights_only=True)['model'].float().eval()

def main(src, dst):
    import torch, torch.nn as nn
    m = load(src); m.fuse(verbose=False); N = {v: k for k, v in m.names.items()}; W = [w for w in WORDS if w in N]; print('missing', [w for w in WORDS if w not in N]); I = torch.tensor([N[w] for w in W]); h = m.model[-1]
    class Net(nn.Module):
        def __init__(s):
            super().__init__(); s.m = nn.ModuleList(m.model[:-1]); s.c2, s.c3 = h.cv2[:h.nl], h.cv3[:h.nl]; s.lo = nn.ModuleList([q.loc for q in h.lrpc]); s.vo = nn.ModuleList()
            for q in h.lrpc: v = nn.Conv2d(q.vocab.weight.shape[1], len(W), 1); v.weight.data = q.vocab.weight.data.reshape(len(q.vocab.weight), -1, 1, 1)[I].clone(); v.bias.data = q.vocab.bias.data[I].clone(); s.vo.append(v)
            s.register_buffer('r', torch.arange(16).float()[None, None, :, None])
        def forward(s, x):
            y = []; O = []
            for l in s.m:
                if l.f != -1: x = y[l.f] if isinstance(l.f, int) else [x if j == -1 else y[j] for j in l.f]
                x = l(x); y.append(x if l.i in m.save else None)
            for i, j in enumerate(h.f):
                f = y[j]; c, l = s.vo[i](s.c3[i](f)).sigmoid(), s.lo[i](s.c2[i](f)); gh, gw = f.shape[2], f.shape[3]; st = float(h.stride[i]); d = (l.reshape(1, 4, 16, -1).softmax(2) * s.r).sum(2)
                cy, cx = torch.meshgrid(torch.arange(gh).float() + .5, torch.arange(gw).float() + .5, indexing='ij'); cx, cy = cx.reshape(1, -1), cy.reshape(1, -1); O.append(torch.cat([torch.stack([cx - d[:, 0], cy - d[:, 1], cx + d[:, 2], cy + d[:, 3]], 1) * st, c.flatten(2)], 1))
            return torch.cat(O, 2)[0].T
    net = Net().eval(); x = torch.rand(1, 3, 384, 512)
    torch.onnx.export(net, (x,), dst, input_names=['x'], output_names=['y'], dynamic_axes={'x': {2: 'h', 3: 'w'}, 'y': {0: 'n'}}, opset_version=17, dynamo=False)
    json.dump(W, open(os.path.splitext(dst)[0] + '.json', 'w')); print(len(W), 'words', os.path.getsize(dst) // 1000, 'KB')

if __name__ == '__main__': main(*sys.argv[1:3])
