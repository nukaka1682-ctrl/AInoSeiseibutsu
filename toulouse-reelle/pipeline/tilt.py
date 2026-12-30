"""写真の中の縦の線（建物の角・窓枠・柱）から、カメラの本当の傾きを測る。
IGN の写真に記録された pitch / roll は、カメラの前後・左右ではなく、東西・南北の軸で書かれている（縦の線と比べて確認。直すと誤差 0.1°）。"""
import os, sys, numpy as np, cv2
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
_ls = None; _V = {}

def views(S, n=8, fov=62., pit=12.):
    """水平に 8 方向の、まっすぐな絵の画素の向き"""
    k = (S, n)
    if k not in _V:
        o = []; f = S / 2 / np.tan(np.radians(fov / 2)); u, v = np.meshgrid(np.arange(S) + .5 - S / 2, S / 2 - np.arange(S) - .5); p = np.radians(pit)
        d0 = np.stack([u, f * np.cos(p) - v * np.sin(p), f * np.sin(p) + v * np.cos(p)], -1); d0 /= np.linalg.norm(d0, axis=-1, keepdims=True)
        for i in range(n): c, s = np.cos(2 * np.pi * i / n), np.sin(2 * np.pi * i / n); o.append(np.stack([d0[..., 0] * c + d0[..., 1] * s, -d0[..., 0] * s + d0[..., 1] * c, d0[..., 2]], -1))
        _V[k] = o
    return _V[k]

def measure(g, R, S=400, span=8.0):
    """g: 全方位写真（白黒）, R: 仮の姿勢（世界←カメラ）。戻り値: 本当の上向きの (東, 北) への傾き（度。仮の姿勢の世界で）, 線の数, 合う割合"""
    global _ls
    if _ls is None: _ls = cv2.createLineSegmentDetector(cv2.LSD_REFINE_STD)
    H, W = g.shape[:2]; N = []; L = []; ml = S * .06
    for d in views(S):
        c = d.reshape(-1, 3).astype(np.float32) @ R.astype(np.float32); u = (np.arctan2(c[:, 0], c[:, 1]) / (2 * np.pi) + .5) * W - .5; v = (.5 - np.arcsin(np.clip(c[:, 2], -1, 1)) / np.pi) * H - .5
        q = cv2.remap(g, u.reshape(S, S).astype(np.float32), v.reshape(S, S).astype(np.float32), cv2.INTER_LINEAR, borderMode=cv2.BORDER_WRAP)
        try: l = _ls.detect(q)[0]
        except cv2.error: _ls = cv2.createLineSegmentDetector(cv2.LSD_REFINE_NONE); l = _ls.detect(q)[0]; _ls = cv2.createLineSegmentDetector(cv2.LSD_REFINE_STD)       # まれに中で失敗する絵がある
        if l is None: continue
        l = l.reshape(-1, 4); n = np.hypot(l[:, 2] - l[:, 0], l[:, 3] - l[:, 1]); k = n > ml; l = l[k]; n = n[k]
        def ray(x, y):
            i = np.clip(x, 0, S - 1.001); j = np.clip(y, 0, S - 1.001); a = i.astype(int); b = j.astype(int); fx = (i - a)[:, None]; fy = (j - b)[:, None]
            return (d[b, a] * (1 - fx) + d[b, a + 1] * fx) * (1 - fy) + (d[b + 1, a] * (1 - fx) + d[b + 1, a + 1] * fx) * fy
        m = np.cross(ray(l[:, 0], l[:, 1]), ray(l[:, 2], l[:, 3])); m /= np.maximum(np.linalg.norm(m, axis=1, keepdims=True), 1e-9); N.append(m); L.append(n)
    if not N: return None
    N = np.concatenate(N); L = np.concatenate(L); k = np.abs(N[:, 2]) < np.sin(np.radians(span + 1)); N, L = N[k], L[k]
    if len(N) < 12: return None
    a, b = np.meshgrid(*[np.radians(np.arange(-span, span + .01, .5))] * 2); r = np.abs(N[:, :1] * a.ravel() + N[:, 1:2] * b.ravel() + N[:, 2:3]); s = (L[:, None] * np.exp(-(r / np.radians(.5)) ** 2)).sum(0); i = s.argmax(); t = np.array([a.ravel()[i], b.ravel()[i]])
    for sc in (.5, .3, .2, .2, .2): r = N[:, :2] @ t + N[:, 2]; w = L / (1 + (r / np.radians(sc)) ** 2) ** 2; A = (N[:, :2] * w[:, None]).T @ N[:, :2]; t = -np.linalg.solve(A + np.eye(2) * 1e-6, (N[:, :2] * w[:, None]).T @ N[:, 2])
    r = N[:, :2] @ t + N[:, 2]; ok = np.abs(r) < np.radians(.4); m = N[ok, :2]
    e = np.linalg.eigvalsh(m.T @ m)[0] if ok.sum() > 3 else 0.      # 線の向きが一方向だけだと、もう一方の傾きは決まらない
    return np.degrees(t), int(ok.sum()), float(ok.mean()), float(e)

def solve(g, h, p, r, sp, sr):
    """記録の傾き (p, r ± sp, sr) と、線から測った傾きを合わせる → p, r, その誤差の幅, 線の数"""
    from common import rot_pano
    z = measure(g, rot_pano(h, p, r))
    if z is None or z[1] < 15 or z[2] < .2 or z[3] < 4: return p, r, sp, sr, 0
    a = np.radians(h); e = z[0]; dp = e[0] * np.sin(a) + e[1] * np.cos(a); dr = -(e[0] * np.cos(a) - e[1] * np.sin(a)); sm = .16 + .5 / np.sqrt(z[3])
    if abs(dp) > 4 * sp + .5 or abs(dr) > 4 * sr + .5: sm *= 3       # 記録とかけ離れた値は信用を下げる
    f = lambda d, s: (d * s * s / (s * s + sm * sm), s * sm / np.sqrt(s * s + sm * sm)); (dp, up), (dr, ur) = f(dp, sp), f(dr, sr)
    return p + dp, r + dr, up, ur, z[1]
