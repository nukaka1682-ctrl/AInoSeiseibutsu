"""窓の桟: 同じ壁の窓の絵を重ねて、横の桟の段数と、上の小窓（らんま）の横木を数える。carte(im, zt, 窓) → [段, 強さ, 枚数, らんまの強さ] か None"""
import numpy as np, cv2
NX, NZ, P = 48, 120, 48

def une(g, f, zt):
    """窓 1 枚 → 高さごとの「横の線らしさ」。まん中の縦の枠が見えない窓は使わない（明るい枠か暗い枠かも、それで決める）"""
    s0, z0, s1, z1 = f[:4]; x0, x1, y0, y1 = round(s0 * P), round(s1 * P), round((zt - z1) * P), round((zt - z0) * P)
    if x0 < 0 or y0 < 0 or x1 > g.shape[1] or y1 > g.shape[0] or x1 - x0 < 22 or y1 - y0 < 50: return None
    p = cv2.resize(g[y0:y1, x0:x1], (NX, NZ), interpolation=cv2.INTER_AREA); sd = max(float(p.std()), 5.); c = p[18:-18].mean(0); cote = lambda x: (c[x - 7:x - 4].mean() + c[x + 5:x + 8].mean()) / 2
    b = max(range(19, 29), key=lambda x: abs(c[x - 1:x + 2].mean() - cote(x))); m = (c[b - 1:b + 2].mean() - cote(b)) / sd
    if abs(m) < .28: return None
    xs = np.r_[6:max(8, b - 5), min(b + 6, NX - 9):NX - 6]; r = p[:, xs]; d = 6; q = np.pad(r, ((d, d), (0, 0)), 'edge'); e = np.clip((r - (q[:-2 * d] + q[2 * d:]) / 2) / sd * np.sign(m), -1.2, 1.2); u, v = np.median(e[:, :len(xs) // 2], 1), np.median(e[:, len(xs) // 2:], 1)
    return np.minimum(u, v) * .5 + (u + v) * .25

def carte(im, zt, fe):
    g = cv2.cvtColor(im, cv2.COLOR_BGR2GRAY).astype(np.float32); S = [une(g, f, zt) for f in fe if f[5] <= .3 and .6 < f[2] - f[0] < 1.9 and f[3] - f[1] >= 1.1]; S = [s for s in S if s is not None]
    if len(S) < 2: return None
    S = cv2.GaussianBlur(np.array(S, np.float32), (5, 1), 1.); m = S.mean(0)
    for _ in range(3): m = np.mean([np.roll(s, max(range(-7, 8), key=lambda k: float((np.roll(s, k)[12:-12] * np.clip(m[12:-12], -.2, 1)).sum()))) for s in S], 0)        # 枠のずれを合わせる
    at = lambda z: float(m[max(0, int((1 - z) * NZ) - 1):int((1 - z) * NZ) + 2].max()); best = (-9, 1)
    for n in (2, 3, 4, 5):
        for lo in np.arange(.02, .30, .03):
            for hi in np.arange(.74, 1., .03):
                h = (hi - lo) / n; v = [at(lo + h * k) for k in range(1, n)]; w = [at(lo + h * (k + .5)) for k in range(1, n)]; best = max(best, (np.mean(v) * .5 + np.min(v) * .5 - .5 * max(np.mean(w), 0) + .012 * n, n))
    return [best[1] if best[0] > .16 else 1, round(float(best[0]), 2), len(S), round(max(at(z) for z in np.arange(.66, .86, .02)), 2)]
