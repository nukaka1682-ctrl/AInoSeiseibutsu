"""360° 写真の取得・領域分け（Cityscapes の 19 クラス）・一覧"""
import os, sys, json, math, numpy as np, cv2
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import *

PDIR = RAW + '/pano'; SEG = OUT + '/seg'
MODEL = WORK + '/models/seg_f32.onnx'       # DeepLabv3 MobileNetV2 Cityscapes（Google）。make_seg_model.py で必要な部分だけにしたもの
# 0 road 1 sidewalk 2 building 3 wall 4 fence 5 pole 6 light 7 sign 8 vegetation 9 terrain 10 sky 11 person 12 rider 13 car 14 truck 15 bus 16 train 17 moto 18 bicycle
SEG_W, SEG_Y0, SEG_H = 2048, 80, 768        # 2048×1024 の全方位写真の 80〜848 行だけ

_P = None
KEYS = ('id', 'lon', 'lat', 't', 'h', 'p', 'r', 'az', 'pi', 'ro', 'cam', 'src', 'col', 'rk', 'who', 'lic')
def panos():
    """全写真の表: ids, x, y, kind（X / Max / osm / 他）と meta の辞書"""
    global _P
    if _P is None:
        import pickle
        f = OUT + '/panos.pkl'
        if os.path.exists(f): _P = pickle.load(open(f, 'rb'))
        else:
            M = [{k: m.get(k) for k in KEYS} for m in pano_meta().values() if (m['src'] == 'ign' or m.get('fov') == 360) and m['lon'] is not None]
            x, y = to_l93(np.array([m['lon'] for m in M]), np.array([m['lat'] for m in M]))
            kind = np.array(['X' if m['cam'] == 'X' else 'osm' if m['src'] == 'osm' else 'Max' if m['cam'] == 'Max' else 'imaj' if 'imajbox' in (m['cam'] or '') else 'oth' for m in M])
            _P = dict(M=M, x=x, y=y, kind=kind, idx={m['id']: i for i, m in enumerate(M)})
            pickle.dump(_P, open(f, 'wb'))
    return _P

def ppath(m, kind='hd'):
    d = f"{PDIR}/{kind}/{m['id'][:2]}"; os.makedirs(d, exist_ok=True)
    return f"{d}/{m['id']}.jpg"

def get_pano(m, kind='hd'):
    p = ppath(m, kind)
    if not fetch(pano_url(m, kind), p): return None
    try: os.utime(p)                                                     # 最後に使った時刻（run_cells.py の片づけ用）
    except OSError: pass
    return p

_S = None
def seg_run(rgb):
    global _S
    if _S is None:
        import onnxruntime as ort
        o = ort.SessionOptions(); o.intra_op_num_threads = int(os.environ.get('SEG_THREADS', '1')); o.inter_op_num_threads = 1; o.enable_cpu_mem_arena = False
        _S = ort.InferenceSession(MODEL, o, providers=['CPUExecutionProvider'])
    x = np.empty((1, 3, SEG_H + 1, SEG_W + 1), np.float32); f = rgb.astype(np.float32) / 127.5 - 1
    for c in range(3): x[0, c, :SEG_H, :SEG_W] = f[:, :, c]
    x[0, :, :SEG_H, SEG_W] = x[0, :, :SEG_H, 0]; x[0, :, SEG_H] = x[0, :, SEG_H - 1]
    l = _S.run(None, {'x': x})[0][0]                                    # 19×97×257
    k = np.stack([cv2.resize(l[c], (1028, 388), interpolation=cv2.INTER_LINEAR)[2:386, 2:1026] for c in range(19)])
    return cv2.resize(k.argmax(0).astype(np.uint8), (SEG_W, SEG_H), interpolation=cv2.INTER_NEAREST)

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
    """記録された姿勢 → (方位[格子], pitch, roll)。GoPro 系は pers:* / view:azimuth を使う。
    IGN の pitch / roll は世界の軸（東西・南北）まわりの角度なので、カメラの前後・左右に直す（tilt.py の測定で確認）"""
    gn = grid_north_offset(m['lon'], m['lat'])
    if m['src'] == 'ign' and (m['p'] or m['r']):
        h = m['h'] if m['cam'] == 'X' and m['h'] is not None else (m['h'] or 0.0) + gn       # X の方位は Lambert-93 の格子の北が基準（スカイラインとの比較で確認）
        a = math.radians(h); p, r = m['p'] or 0.0, m['r'] or 0.0
        return h, p * math.sin(a) - r * math.cos(a) + .39, -p * math.cos(a) - r * math.sin(a)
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

# 撮影車・撮影者が写り込む範囲: カメラの方位（前 = 0°）ごとの、使える最も低い仰角（度）。60 枚ずつの時間方向のばらつきから読み取った
_SELF = dict(X=([-180, -152, -145, -138, -112, -108, -48, -40, 40, 48, 108, 112, 138, 145, 152, 180], [-40, -41, -45, -37, -37, -45, -45, -31, -31, -45, -45, -37, -37, -45, -41, -40]),
             Max=([-180, -150, -122, -80, -31, 0, 31, 80, 122, 150, 180], [-21, -25, -30, -38, -27, -23, -27, -38, -30, -25, -21]),
             osm=([-180, 180], [-47, -47]))
def self_floor(kind, az):
    a = _SELF.get(kind, _SELF['osm']); return np.interp(az, a[0], a[1])

_SM, _SD = {}, None
def self_mask(kind, W=SEG_W, m=None):
    """全方位写真（W×W/2）で、撮影車・撮影者が写り込む画素 = 1。m = 写真の情報。IGN の撮影車（X）のほかは、撮影者と日によって車やカメラの位置が違うので、
    日ごとに測った表（selfmask.json: 方位 5° ごとの、使える最も低い仰角。左はし = -180°）を使う"""
    global _SD
    if _SD is None: f = os.path.dirname(os.path.abspath(__file__)) + '/selfmask.json'; _SD = json.load(open(f)) if os.path.exists(f) else {}
    k = (kind, W)
    if m is not None and kind != 'X':
        q = m.get('who', '')[:12].replace(' ', '') + '|' + str(m['t'])[:10]; q = q if q in _SD else '|' if q.startswith('toulouse') and '|' in _SD else None
        if q: k = (q, W)
    if k not in _SM:
        az = (np.arange(W) + .5) / W * 360 - 180; el = 90 - (np.arange(W // 2) + .5) / (W // 2) * 180; f = np.interp(az, np.arange(72) * 5 - 177.5, _SD[k[0]], period=360) if k[0] in _SD else self_floor(kind, az)
        _SM[k] = (el[:, None] < f[None]).astype(np.float32)
    return _SM[k]
