"""壁の色を測る。正面の図から、窓や店を除いた「壁だけの色」をとり、撮った時刻の太陽の向きで日なた・日かげを見分ける。"""
import os, sys, math, datetime, numpy as np, cv2
W = os.environ['WORK']; LAT, LON = math.radians(43.604), math.radians(1.444)

def soleil(t):
    """時刻（UTC の文字列）→ 太陽の向き（東, 北, 上）"""
    d = datetime.datetime.fromisoformat(t.replace('Z', '+00:00')); n = (d - datetime.datetime(2000, 1, 1, 12, tzinfo=datetime.timezone.utc)).total_seconds() / 86400; L = math.radians((280.460 + .9856474 * n) % 360); g = math.radians((357.528 + .9856003 * n) % 360); la = L + math.radians(1.915) * math.sin(g) + math.radians(.020) * math.sin(2 * g); e = math.radians(23.439 - 4e-7 * n); ra = math.atan2(math.cos(e) * math.sin(la), math.cos(la)); de = math.asin(math.sin(e) * math.sin(la)); th = math.radians((280.46062 + 360.98564737 * n) % 360) + LON - ra
    return np.array([-math.cos(de) * math.sin(th), math.sin(de) * math.cos(LAT) - math.cos(de) * math.sin(LAT) * math.cos(th), math.sin(de) * math.sin(LAT) + math.cos(de) * math.cos(LAT) * math.cos(th)])

H_ = {}
def heures():
    """写真の番号 → 撮った時刻の太陽"""
    if not H_:
        sys.path[:0] = [] if W + '/dev/pipeline' in sys.path else [W + '/dev/pipeline']
        import panolib as PL; K = PL.panos(); H_['M'], H_['i'], H_['k'], H_['s'] = K['M'], K['idx'], K['kind'], {}
    return H_
def sol(i):
    h = heures(); j = h['i'].get(i)
    if j is None: return None
    if i not in h['s']:
        t = h['M'][j]['t']
        if str(h['k'][j]) == 'osm' and t[:4] == '2024':                                              # 一般の人の写真は、現地の時刻が UTC として入っている（写真に写った太陽の位置で確かめた）
            from zoneinfo import ZoneInfo
            t = datetime.datetime.fromisoformat(t.replace('Z', '+00:00')).replace(tzinfo=ZoneInfo('Europe/Paris')).astimezone(datetime.timezone.utc).isoformat()
        h['s'][i] = soleil(t)
    return h['s'][i]

lab = lambda p: cv2.cvtColor(np.float32(p).reshape(-1, 1, 3) / 255, cv2.COLOR_BGR2LAB).reshape(-1, 3)
rgb = lambda q: [float(v) for v in (cv2.cvtColor(np.float32(q).reshape(1, 1, 3), cv2.COLOR_LAB2BGR).ravel()[::-1] * 255).clip(0, 255)]

def mode(q, r=13.):
    """いちばん多い色（Lab）と、その色の割合"""
    if len(q) < 60: return None
    b = np.stack([q[:, 0] / 5, (q[:, 1] + 64) / 4, (q[:, 2] + 64) / 4], 1).astype(int).clip(0, 31); h = np.bincount(b[:, 0] * 1024 + b[:, 1] * 32 + b[:, 2], minlength=32768).reshape(32, 32, 32).astype(np.float32)
    for a in range(3): h = .25 * np.roll(h, 1, a) + .5 * h + .25 * np.roll(h, -1, a)
    k = np.unravel_index(h.argmax(), h.shape); m = np.array([k[0] * 5 + 2.5, k[1] * 4 - 62., k[2] * 4 - 62.]); w = np.array([.8, 1.2, 1.2])
    for _ in range(4):
        d = np.linalg.norm((q - m) * w, axis=1); s = d < r
        if s.sum() < 30: break
        m = q[s].mean(0)
    return m, float(s.mean())

def deux(q):
    """日なたと日かげに分かれている壁: 明るいほうの色も返す。戻り値 [(Lab, 割合), …] 明るい順"""
    a = mode(q)
    if a is None: return []
    d = np.linalg.norm((q - a[0]) * [.8, 1.2, 1.2], axis=1); r = q[d > 20]; R = [a]
    if len(r) > .12 * len(q):
        b = mode(r)
        if b is not None and abs(b[0][0] - a[0][0]) > 16 and np.linalg.norm(b[0][1:] - a[0][1:]) < 22 and b[1] * len(r) / len(q) > .10: R.append((b[0], b[1] * len(r) / len(q)))
    return sorted(R, key=lambda x: -x[0][0])
