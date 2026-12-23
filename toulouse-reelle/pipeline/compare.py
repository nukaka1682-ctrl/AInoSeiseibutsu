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

def when(m):
    """撮った時刻（太陽の位置で数える 0〜24 時、日本でいう夏時間のない現地時刻に近い値）と通し日"""
    import datetime as D; t = m.get('t') or m.get('datetime') or m.get('date'); 
    try: d = D.datetime.fromisoformat(str(t).replace('Z', '+00:00'))
    except Exception: return 15., 150
    if d.tzinfo: d = d.astimezone(D.timezone.utc)
    return d.hour + d.minute / 60 + 2., d.timetuple().tm_yday      # sunAt は夏時間（UTC+2）で数える

if __name__ == '__main__':
    P = F.poses(); K = PL.panos(); M = K['M']; ix = K['idx']; H = lambda i: PL.get_pano(M[ix[P['ids'][i]]], 'hd')
    if sys.argv[1] == 'qa':
        n, seed, out = int(sys.argv[2]), int(sys.argv[3]), sys.argv[4]; cells = [tuple(map(int, a.split(','))) for a in sys.argv[5:]]; inc = np.zeros(len(P['ids']), bool)
        for X, Y in cells: inc |= (P['C'][:, 0] > X - E0 + 10) & (P['C'][:, 0] < X - E0 + 240) & (P['C'][:, 1] > Y - N0 + 10) & (P['C'][:, 1] < Y - N0 + 240)
        c = np.nonzero(inc & P['use'] & (P['w'] >= .7))[0]; rng = np.random.default_rng(seed); rng.shuffle(c); L = []; got = []
        for i in c:
            q = P['C'][i]
            if any(np.hypot(*(q[:2] - g)) < 28 for g in got): continue
            pth = H(i)
            if not pth: continue
            got.append(q[:2]); yaw = (forward(P['R'][i]) + rng.choice([0, 0, 180, 60, -60, 120])) % 360; h, day = when(M[ix[P['ids'][i]]]); cv2.imwrite(f'{out}_{len(L)}.jpg', crop(pth, P['C'][i], P['R'][i], yaw, 6, 960), [1, 90]); L.append([*np.round(q, 2).tolist(), round(yaw, 1), 6, round(min(20.5, max(7.5, h)), 2), day, P['ids'][i], P['kind'][i]])
            if len(L) == n: break
        json.dump(L, open(out + '.json', 'w')); print(json.dumps(L))
