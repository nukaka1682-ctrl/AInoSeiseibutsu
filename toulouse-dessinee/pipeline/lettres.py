"""看板の文字を読む（PP-OCRv6 small、Apache 2.0。PyPI の rapidocr に入っている ONNX を手元で動かす）。
lis(im) → [(文字, 確かさ, x0, y0, x1, y1, 地の色 RGB, 文字の色 RGB), …]"""
import os, numpy as np, cv2
D = os.environ.get('WORK', '.') + '/ocr/m/'; S = {}

def moteur(n):
    if n not in S:
        import onnxruntime as ort; o = ort.SessionOptions(); o.intra_op_num_threads = 1; o.inter_op_num_threads = 1; s = ort.InferenceSession(D + n + '.onnx', o); S[n] = s
        if 'rec' in n: S['abc'] = [''] + s.get_modelmeta().custom_metadata_map['character'].split('\n') + [' ']
    return S[n]

def cherche(im, seuil=.3, lmin=640):
    """文字のある所 → 傾きつきの四角（中心, 大きさ, 角度）と確かさ"""
    h, w = im.shape[:2]; k = max(1., lmin / max(min(h, w), 1)); k = min(k, 2200 / max(h, w)); H, W_ = (max(32, int(round(n * k / 32)) * 32) for n in (h, w)); a = cv2.resize(im, (W_, H)).astype(np.float32) / 127.5 - 1; p = moteur('PP-OCRv6_det_small').run(None, {'x': a.transpose(2, 0, 1)[None]})[0][0, 0]; m = cv2.dilate((p > seuil).astype(np.uint8), np.ones((2, 2), np.uint8)); R = []
    for c in cv2.findContours(m, cv2.RETR_LIST, cv2.CHAIN_APPROX_SIMPLE)[0]:
        (x, y), (a_, b_), t = cv2.minAreaRect(c)
        if min(a_, b_) < 3: continue
        q = np.zeros_like(m); x0, y0, ww, hh = cv2.boundingRect(c); cv2.drawContours(q, [c], -1, 1, -1); s = float(p[y0:y0 + hh, x0:x0 + ww][q[y0:y0 + hh, x0:x0 + ww] > 0].mean())
        if s < .5: continue
        if a_ < b_: a_, b_, t = b_, a_, t - 90
        t = (t + 90) % 180 - 90; d = a_ * b_ * 1.6 / (2 * (a_ + b_)); R.append(((x * w / W_, y * h / H), ((a_ + 2 * d) * w / W_, (b_ + 2 * d) * h / H), t, s))
    return R

def coupe(im, r):
    """傾いた四角 → まっすぐな 48 px 高さの図"""
    (x, y), (a, b), t, _ = r; k = 48 / b; w = int(np.clip(a * k, 16, 1600)); c, s = np.cos(np.radians(t)), np.sin(np.radians(t)); A = np.float32([[x + (-a * c + b * s) / 2, y + (-a * s - b * c) / 2], [x + (a * c + b * s) / 2, y + (a * s - b * c) / 2], [x + (-a * c - b * s) / 2, y + (-a * s + b * c) / 2]])
    return cv2.warpAffine(im, cv2.getAffineTransform(A, np.float32([[0, 0], [w, 0], [0, 48]])), (w, 48), flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE)

def lit(c):
    """48 px 高さの図 → 文字と確かさ"""
    n = max(320, (c.shape[1] + 31) // 32 * 32); a = np.zeros((1, 3, 48, n), np.float32); a[0, :, :, :c.shape[1]] = c.astype(np.float32).transpose(2, 0, 1) / 127.5 - 1; p = moteur('PP-OCRv6_rec_small').run(None, {'x': a})[0][0]; i = p.argmax(1); v = p.max(1); k = (i > 0) & np.r_[True, i[1:] != i[:-1]]; abc = S['abc']
    return ''.join(abc[j] if j < len(abc) else '' for j in i[k]), float(v[k].mean()) if k.any() else 0.

def couleurs(c):
    """地の色と文字の色"""
    a = c[8:40].reshape(-1, 3).astype(np.float32); _, l, m = cv2.kmeans(a, 2, None, (3, 12, 1.), 1, cv2.KMEANS_PP_CENTERS); n = np.bincount(l.ravel(), minlength=2); f = int(n.argmax()); return [int(v) for v in m[f][::-1]], [int(v) for v in m[1 - f][::-1]]

def lis(im, **k):
    R = []
    for r in cherche(im, **k):
        if r[1][1] < 5: continue
        c = coupe(im, r); t, s = lit(c)
        if not t.strip() or s < .5: continue
        q = cv2.boxPoints(r[:3]); R.append((t.strip(), round(s, 2), *(float(v) for v in (*q.min(0), *q.max(0))), *couleurs(c)))
    return R
