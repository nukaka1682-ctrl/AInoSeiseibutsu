"""本物との見比べ: 姿勢の分かっている 360° 写真から、ふつうのカメラで撮ったような絵を切り出す。
使い方: compare.py qa <何枚> <種> <出力> <X,Y の升目>...    点検用。切り出した絵と、同じ場所のカメラ（cam.js に渡す値）を書く
       compare.py set <半径> <ゲームのフォルダ> [間隔 m]        ゲームの「本物と見比べる」用に、街じゅうから場所を選ぶ"""
import sys, os, json, math, numpy as np, cv2
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import *
import panolib as PL, facades as F

HF, AR = 90., 16 / 9                                          # 横の画角（度）、横 ÷ 縦

def crop(path, C, R, yaw, pit, w, hf=HF, ar=AR):
    """方位 yaw・仰角 pit（度）を向いた、横の画角 hf の絵"""
    im = cv2.imread(path) if isinstance(path, str) else path; H, W = im.shape[:2]; h = int(round(w / ar)); f = w / 2 / math.tan(math.radians(hf / 2)); a, p = math.radians(yaw), math.radians(pit)
    fw = np.array([math.sin(a) * math.cos(p), math.cos(a) * math.cos(p), math.sin(p)]); rt = np.array([math.cos(a), -math.sin(a), 0]); up = np.cross(rt, fw); s = max(1, int(round(W / 360 * hf / w / 1.6))); w2, h2 = w * s, h * s
    x, y = np.meshgrid((np.arange(w2) + .5) / s - w / 2, h / 2 - (np.arange(h2) + .5) / s); d = fw * f + x[..., None] * rt + y[..., None] * up; u, v, _ = project_equirect(d.reshape(-1, 3) + C, C, R, W, H); u = u.reshape(h2, w2).astype(np.float32) - .5; v = v.reshape(h2, w2).astype(np.float32) - .5
    x0, x1 = 0, W
    if u.max() - u.min() > W * .6: u = np.where(u < W / 2, u + W, u); im = np.hstack([im, im[:, :W // 2]])
    a0, a1, b0, b1 = max(0, int(u.min()) - 2), int(u.max()) + 3, max(0, int(v.min()) - 2), int(v.max()) + 3; o = cv2.remap(im[b0:b1, a0:a1], u - a0, v - b0, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE); return cv2.resize(o, (w, h), interpolation=cv2.INTER_AREA) if s > 1 else o

def forward(R): v = R[:, 1]; return math.degrees(math.atan2(v[0], v[1])) % 360       # 車の進む向き

def when(m, kind=''):
    """撮った時刻（太陽の位置で数える 0〜24 時、日本でいう夏時間のない現地時刻に近い値）と通し日"""
    import datetime as D; t = m.get('t') or m.get('datetime') or m.get('date'); 
    try: d = D.datetime.fromisoformat(str(t).replace('Z', '+00:00'))
    except Exception: return 15., 150
    if d.tzinfo: d = d.astimezone(D.timezone.utc)
    return d.hour + d.minute / 60 + (0. if kind == 'osm' else 2.), d.timetuple().tm_yday      # sunAt は夏時間（UTC+2）で数える。OSM フランスの写真の時刻は、もともと現地の時刻

def lab(pid, C, R, yaw, pit, n=160):
    """切り出す範囲に写っている物の割合（街なみの写真の種類分け 0〜18）と、空の青さ"""
    f_ = f"{PL.SEG}/{pid[:2]}/{pid}.png"; sg = cv2.imread(f_, cv2.IMREAD_UNCHANGED)
    if sg is None: return None
    W = PL.SEG_W; H = W // 2; full = np.full((H, W), 255, np.uint8); full[PL.SEG_Y0:PL.SEG_Y0 + PL.SEG_H] = sg; h = int(n / AR); f = n / 2 / math.tan(math.radians(HF / 2)); a, p = math.radians(yaw), math.radians(pit); fw = np.array([math.sin(a) * math.cos(p), math.cos(a) * math.cos(p), math.sin(p)]); rt = np.array([math.cos(a), -math.sin(a), 0]); up = np.cross(rt, fw)
    x, y = np.meshgrid(np.arange(n) + .5 - n / 2, h / 2 - np.arange(h) - .5); d = fw * f + x[..., None] * rt + y[..., None] * up; u, v, _ = project_equirect(d.reshape(-1, 3) + C, C, R, W, H); l = full[np.clip(v.astype(int), 0, H - 1), u.astype(int) % W]; b = np.bincount(l, minlength=256)[:19] / len(l); return b

def tone_ok(m, C, R, yaw, pit):
    """白とび・黒つぶれ・逆光がなく、のっぺりしていない絵か → 0（だめ）〜1"""
    p = PL.get_pano(m, 'sd'); im = crop(p, C, R, yaw, pit, 320) if p else None
    if im is None: return 0.
    g = im.astype(np.float32); y = g @ np.float32([.114, .587, .299]); lo = y[60:]; e = cv2.Laplacian(cv2.GaussianBlur(y, (0, 0), 1.), cv2.CV_32F); d = float((np.abs(e[60:]) > 3).mean())
    return max(0., 1 - 5 * max(0, float((y > 251).mean()) - .10) - 4 * max(0, float((lo < 16).mean()) - .04) - 2.5 * max(0, float((lo > 246).mean()) - .02) - .012 * max(0, 78 - float(np.median(lo))) - 3 * max(0, .22 - d))

def choose(R_, gap, cap):
    """見比べる場所を選ぶ。名所のそばを先に、残りは街じゅうに散らす → [(写真の番号, 方位, 仰角, 題)]"""
    import landmarks as LM; P = F.poses(); D = PL.panos(); M = lambda i: D['M'][D['idx'][P['ids'][i]]]; C = P['C']; ok = P['use'] & (P['w'] >= .7) & (np.hypot(C[:, 0] + E0 - PONT_NEUF[0], C[:, 1] + N0 - PONT_NEUF[1]) < R_ - 15); K = np.nonzero(ok)[0]; xy = C[K, :2]; rng = np.random.default_rng(5); got = []; out = []
    def val(b):
        """写っている物の割合から: 建物・空・地面がほどよく入り、車や人が少ないほどよい"""
        if b is None or b[[13, 14, 15, 16]].sum() > .07 or b[[11, 12, 17, 18]].sum() > .05 or b[8] > .45 or not .16 < b[2] + b[3] < .70 or not .08 < b[10] < .58 or b[[0, 1, 9]].sum() < .07: return None
        return .9 - 1.2 * abs(b[2] - .42) - .5 * abs(b[10] - .28) - b[[13, 14, 15]].sum() * 5 - b[[11, 12, 17, 18]].sum() * 4 - max(0, b[8] - .2) + .1 * min(1, b[1] * 5)
    for q in LM.L:
        x, y = q[3] - E0, q[4] - N0; d = np.hypot(xy[:, 0] - x, xy[:, 1] - y); r = min(q[5], 70); c = K[(d > max(14, r * .35)) & (d < r + 85)]; best = []
        for i in rng.permutation(c)[:140]:
            y0 = math.degrees(math.atan2(x - C[i, 0], y - C[i, 1])) % 360
            for a in (0, -22, 22):
                v = val(lab(P['ids'][i], C[i], P['R'][i], y0 + a, 8))
                if v is not None: best.append((v + (.12 if P['kind'][i] == 'X' else 0) - .004 * abs(a) - abs(math.hypot(x - C[i, 0], y - C[i, 1]) - r - 18) / 250, int(i), (y0 + a) % 360))
        best.sort(reverse=True); t = [(v + .9 * tone_ok(M(i), C[i], P['R'][i], a, 8), i, a) for v, i, a in best[:14]]
        if t:
            v = max(t)
            if v[0] > .9: out.append((v[1], v[2], 8., q[2])); got.append(C[v[1], :2])
    n0 = len(out)
    for i in rng.permutation(K):
        if len(out) >= cap: break
        if any(np.hypot(*(C[i, :2] - g)) < gap for g in got): continue
        t = []
        for a in (0, 180, 40, -40): yaw = (forward(P['R'][i]) + a) % 360; v = val(lab(P['ids'][i], C[i], P['R'][i], yaw, 6)); t.append((v - (.06 if abs(a) == 40 else 0), yaw)) if v is not None else None
        if not t: continue
        v = max(t)
        if v[0] > .45 and tone_ok(M(i), C[i], P['R'][i], v[1], 6) > .72: out.append((int(i), v[1], 6., '')); got.append(C[i, :2])
    print('compare', len(out), 'landmark', n0); return out

WHO = dict(toulouse_metropole_topo='Toulouse Métropole', topologie11='Topologie', imasup='IMAJNET', sc_vigicrues='SCHAPI Vigicrues'); WHO['sogefi sig'] = 'SOGEFI'
def credit(m):
    """写真の撮影者と使用条件（Panoramax の記録のまま）"""
    w = str(m.get('who') or '?'); c = str(m.get('lic') or ''); return f"© {WHO.get(w, w)} (Panoramax, {'CC BY-SA 4.0' if 'BY-SA' in c.upper() else 'Licence Ouverte 2.0'})"

def make_set(R_, dst, gap=170, cap=110, w=1280):
    """cmp.json と cmp/<番号>.webp"""
    P = F.poses(); M = PL.panos(); os.makedirs(dst + '/cmp', exist_ok=True); L = []; S = []; k = 0
    for i, yaw, pit, cap_ in choose(R_, gap, cap):
        m = M['M'][M['idx'][P['ids'][i]]]; pth = PL.get_pano(m, 'hd')
        if not pth: continue
        im = crop(pth, P['C'][i], P['R'][i], yaw, pit, w); h, day = when(m, P['kind'][i]); top = im[:im.shape[0] // 3].reshape(-1, 3).astype(float); sk = top[top.mean(1) > 90]; br = float(np.median(sk[:, 0] / np.maximum(sk[:, 2], 1))) if len(sk) > 500 else 1.3; cl = .2 if br > 1.35 else .55 if br > 1.12 else .95
        cr = f"{credit(m)} {str(m.get('t') or m.get('datetime') or m.get('date') or '')[:7]}"; S.append(cr) if cr not in S else None
        cv2.imwrite(f'{dst}/cmp/{k}.webp', im, [cv2.IMWRITE_WEBP_QUALITY, 80]); c = P['C'][i]; L.append([int(round(c[0] * 100)), int(round(c[1] * 100)), int(round(c[2] * 100)), int(round(yaw * 100)), int(pit * 100), cap_, S.index(cr), int(round(min(20.3, max(7.5, h)) * 100)), day, int(cl * 100)]); k += 1
    json.dump(dict(p=L, f=[HF, AR], s=S), open(dst + '/cmp.json', 'w'), ensure_ascii=False, separators=(',', ':')); print('cmp', len(L), sum(os.path.getsize(f'{dst}/cmp/{j}.webp') for j in range(k)) // 1024, 'KB')

if __name__ == '__main__':
    P = F.poses(); K = PL.panos(); M = K['M']; ix = K['idx']; H = lambda i: PL.get_pano(M[ix[P['ids'][i]]], 'hd')
    if sys.argv[1] == 'qa':
        n, seed, out = int(sys.argv[2]), int(sys.argv[3]), sys.argv[4]; cells = [tuple(map(int, a.split(','))) for a in sys.argv[5:]]; inc = np.zeros(len(P['ids']), bool)
        for X, Y in cells: inc |= (P['C'][:, 0] > X - E0 + 10) & (P['C'][:, 0] < X - E0 + 240) & (P['C'][:, 1] > Y - N0 + 10) & (P['C'][:, 1] < Y - N0 + 240)
        if os.environ.get('QK'): inc &= np.array([k == os.environ['QK'] for k in P['kind']])                                                                  # 写真の種類をしぼる（X・Max・osm）
        c = np.nonzero(inc & P['use'] & (P['w'] >= .7))[0]; rng = np.random.default_rng(seed); rng.shuffle(c); L = []; got = []
        for i in c:
            q = P['C'][i]
            if any(np.hypot(*(q[:2] - g)) < 28 for g in got): continue
            pth = H(i)
            if not pth: continue
            got.append(q[:2]); yaw = (forward(P['R'][i]) + rng.choice([0, 0, 180, 60, -60, 120])) % 360; h, day = when(M[ix[P['ids'][i]]], P['kind'][i]); cv2.imwrite(f'{out}_{len(L)}.jpg', crop(pth, P['C'][i], P['R'][i], yaw, 6, 960), [1, 90]); L.append([*np.round(q, 2).tolist(), round(yaw, 1), 6, round(min(20.5, max(7.5, h)), 2), day, P['ids'][i], P['kind'][i]])
            if len(L) == n: break
        json.dump(L, open(out + '.json', 'w')); print(json.dumps(L))
    elif sys.argv[1] == 'set': make_set(float(sys.argv[2]), sys.argv[3], *map(float, sys.argv[4:5]))
