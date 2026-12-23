"""360° 写真の取得・領域分け（Cityscapes の 19 クラス）・一覧"""
import os, sys, json, numpy as np, cv2
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import *

PDIR = RAW + '/pano'; SEG = OUT + '/seg'
MODEL = WORK + '/models/mnv2_768.onnx'      # DeepLabv3 MobileNetV2 Cityscapes（Google、tf2onnx で変換）
# 0 road 1 sidewalk 2 building 3 wall 4 fence 5 pole 6 light 7 sign 8 vegetation 9 terrain 10 sky 11 person 12 rider 13 car 14 truck 15 bus 16 train 17 moto 18 bicycle
SEG_W, SEG_Y0, SEG_H = 2048, 80, 768        # 2048×1024 の全方位写真の 80〜848 行だけ

_P = None
def panos():
    """全写真の表: ids, x, y, kind（X / Max / osm / 他）と meta の辞書"""
    global _P
    if _P is None:
        M = [m for m in pano_meta().values() if (m['src'] == 'ign' or m.get('fov') == 360) and m['lon'] is not None]
        x, y = to_l93(np.array([m['lon'] for m in M]), np.array([m['lat'] for m in M]))
        kind = np.array(['X' if m['cam'] == 'X' else 'osm' if m['src'] == 'osm' else 'Max' if m['cam'] == 'Max' else 'imaj' if 'imajbox' in (m['cam'] or '') else 'oth' for m in M])
        _P = dict(M=M, x=x, y=y, kind=kind, idx={m['id']: i for i, m in enumerate(M)})
    return _P

def ppath(m, kind='hd'):
    d = f"{PDIR}/{kind}/{m['id'][:2]}"; os.makedirs(d, exist_ok=True)
    return f"{d}/{m['id']}.jpg"

def get_pano(m, kind='hd'):
    p = ppath(m, kind)
    return p if fetch(pano_url(m, kind), p) else None

_S = None
def seg_run(rgb):
    global _S
    if _S is None:
        import onnxruntime as ort
        o = ort.SessionOptions(); o.intra_op_num_threads = int(os.environ.get('SEG_THREADS', '1')); o.inter_op_num_threads = 1
        _S = ort.InferenceSession(MODEL, o, providers=['CPUExecutionProvider'])
    return _S.run(None, {'ImageTensor:0': rgb[None]})[0][0].astype(np.uint8)

def seg(m, img=None):
    """領域分け（768×2048、uint8）。結果は $OUT/seg に保存"""
    d = f"{SEG}/{m['id'][:2]}"; p = f"{d}/{m['id']}.png"
    if os.path.exists(p):
        a = cv2.imread(p, cv2.IMREAD_UNCHANGED)
        if a is not None: return a
    if img is None:
        q = get_pano(m, 'sd')
        if not q: return None
        img = cv2.imread(q)
        if img is None: return None
    if img.shape[1] != SEG_W: img = cv2.resize(img, (SEG_W, SEG_W // 2), interpolation=cv2.INTER_AREA)
    a = seg_run(img[SEG_Y0:SEG_Y0 + SEG_H, :, ::-1].copy())
    os.makedirs(d, exist_ok=True); cv2.imwrite(p, a, [cv2.IMWRITE_PNG_COMPRESSION, 6])
    return a

def nominal(m):
    """記録された姿勢 → (方位[格子], pitch, roll)。GoPro 系は pers:* / view:azimuth を使う"""
    gn = grid_north_offset(m['lon'], m['lat'])
    if m['src'] == 'ign' and m['cam'] == 'X' and m['h'] is not None:
        return m['h'] + gn, m['p'] or 0.0, m['r'] or 0.0
    h = m['az'] if m['az'] is not None else (m['h'] or 0.0)
    p = m.get('pi') if m.get('pi') is not None else (m['p'] or 0.0)
    r = m.get('ro') if m.get('ro') is not None else (m['r'] or 0.0)
    return h + gn, p, r

def _box(a, r): return cv2.blur(a, (2 * r + 1, 2 * r + 1), borderType=cv2.BORDER_REFLECT)

def refine_sky(img, sg, r=9, eps=4e-4):
    """空の境目を写真の濃淡に沿わせる（ガイド付きフィルタ）。img: 2048 幅の BGR, sg: seg()。戻り値: 空の割合 0..1（SEG の範囲）"""
    I = img[SEG_Y0:SEG_Y0 + SEG_H].astype(np.float32) / 255
    p = (sg == 10).astype(np.float32); out = np.zeros_like(p); wsum = 0
    # 空の色: 青と明るさの 2 つの量で別々に求めて平均する
    for g in (I[:, :, 0], I.mean(2), I[:, :, 0] - I[:, :, 2]):
        mI, mp = _box(g, r), _box(p, r); cov = _box(g * p, r) - mI * mp; var = _box(g * g, r) - mI * mI
        a = cov / (var + eps); b = mp - a * mI; q = _box(a, r) * g + _box(b, r)
        out += np.clip(q, 0, 1)
    return out / 3

def seg_fine(m, img=None):
    """空の境目を細かく直した領域分け（768×2048）"""
    if img is None: img = cv2.imread(get_pano(m, 'sd'))
    if img.shape[1] != SEG_W: img = cv2.resize(img, (SEG_W, SEG_W // 2), interpolation=cv2.INTER_AREA)
    sg = seg(m, img); a = refine_sky(img, sg) > .5
    out = sg.copy(); out[a] = 10; out[(sg == 10) & ~a] = 2
    return out
