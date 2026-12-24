"""写真のない壁に貸す「本物の壁の写真集」。pack.py が書き出した候補（$OUT/lib/X_Y.pkl、写真がきれいに撮れている壁）から、
高さ・用途・時代の割合が外がわの街（2.5〜5 km）と合うように選び、2048 px の紙に並べる。
使い方: python3 faclib.py build [枚数=7]   → $OUT/lib.pkl（pack.py 用の表）と $OUT/game/t/lib_0.webp …（ゲーム用。全部のタイルで共通に使う）
        python3 faclib.py show out.jpg     → 選んだ壁の一覧"""
import sys, os
for k in ('OMP_NUM_THREADS', 'OPENBLAS_NUM_THREADS'): os.environ.setdefault(k, '1')
import json, pickle, glob, math, numpy as np, cv2
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import *
import mesh as M
F_, SH, PAD, D = OUT + '/lib.pkl', 2048, 6, 32.
_L = None
def use(a):
    """用途: h 住まい / s 店・事務所 / i 工場・倉庫・農 / x そのほか"""
    u = a.get('use') or ''; return 'h' if u.startswith('Rési') else 's' if u.startswith('Comm') else 'i' if u.startswith(('Indu', 'Agri')) else 'x'
def era(a): d = str(a.get('date') or '')[:4]; return 0 if not d.isdigit() else 1 if int(d) < 1948 else 2 if int(d) < 1982 else 3
def lev(ht): return 1 if ht < 4.3 else 2 if ht < 7.2 else 3 if ht < 10 else 4 if ht < 13 else 5 if ht < 16.5 else 6 if ht < 21 else 7

def demand():
    """外がわの建物の、壁の面積の内わけ {(階, 用途, 時代): m²}"""
    import shapely.wkb; N_ = {}
    for f in glob.glob(OUT + '/bld/*.pkl'):
        X, Y = map(int, os.path.basename(f)[:-4].split('_')); d = math.hypot(X + 125 - PONT_NEUF[0], Y + 125 - PONT_NEUF[1])
        if d < 1500: continue
        for r in pickle.load(open(f, 'rb')):
            a = r.get('attr') or {}; h = r.get('h') or 0
            if a.get('light') or h < 2.4 or a.get('src') == 'civ': continue
            k = (lev(h), use(a), era(a)); N_[k] = N_.get(k, 0) + shapely.wkb.loads(r['poly']).length * h * (1. if d > 2500 else .4)
    return N_

def look(im):
    """絵の良し悪し: (窓らしさ, 空や植え込みの割合, ぼけ)"""
    a = im.astype(np.float32); y = a.mean(-1); h = y.shape[0]; top = a[:max(2, int(.05 * h))]; sky = float(((top[..., 0] > top[..., 2] * 1.06) & (top.mean(-1) > 120) | (top.min(-1) > 225)).mean()); gr = float(((a[..., 1] > 1.03 * a[..., 2] + 2) & (a[..., 1] > 1.12 * a[..., 0] + 4)).mean()); s = cv2.resize(y, None, fx=.25, fy=.25, interpolation=cv2.INTER_AREA); win = float(np.abs(s - cv2.GaussianBlur(s, (0, 0), 6)).mean()); g = cv2.Laplacian(y, cv2.CV_32F); return win, sky + gr, float(np.abs(g).mean())

def build(ns=7):
    L = []
    for f in sorted(glob.glob(OUT + '/lib/*.pkl')): L += pickle.load(open(f, 'rb'))
    C = []
    for d in L:
        im = cv2.imdecode(np.frombuffer(d['im'], np.uint8), 1); win, dirt, sharp = look(im); y = im.astype(np.float32).mean(); sat = np.percentile(im.max(-1).astype(np.float32) - im.min(-1), 98)
        if dirt > .06 or not 70 < y < 205 or sharp < 3.0: continue
        C.append(dict(d, win=win, s=d['q'] - d['miss'] - 2 * d['fr'] - d['bad'] - 3 * dirt + min(sharp, 14) / 28 - max(0, sat - 120) / 200 - (.5 if win < 5 else 0) - (.6 if math.hypot(d['at'][0] + 125 - 574339, d['at'][1] + 125 - 6279613) < 1300 else 0), k=(lev(d['ht']), use(d), era(d)), ar=min(d['len'], 22) * d['ht']))
    Q = demand(); T = sum(Q.values()); rm = ns * SH * SH * .84 / D ** 2; g = np.random.default_rng(5); O = []; S = {}
    for k, v in sorted(Q.items(), key=lambda t: -t[1]): S[k] = max(35. * k[0], rm * (v / T) ** .72)                 # 種類ごとの広さ（多いものほど、少しひかえめに）
    z = rm / sum(S.values()); S = {k: v * z for k, v in S.items()}
    for want in (lambda k, c: c == k, lambda k, c: c[:2] == k[:2], lambda k, c: c[0] == k[0] and c[1] in 'hsx' and k[1] in 'hsx'):       # 同じ時代 → 同じ用途 → 同じ階
        for k in S:
            q = sorted([d for d in C if want(k, d['k']) and not d.get('in')], key=lambda d: -d['s'])
            for d in q:
                if S[k] < .5 * d['ar']: continue
                if sum(e['at'][:2] == d['at'][:2] for e in O) >= max(6, len(O) // 14): continue
                d['in'] = True; S[k] -= d['ar']; O.append(d)
    O.sort(key=lambda d: -d['ht']); I = []; T_ = []
    for d in O:
        im = cv2.imdecode(np.frombuffer(d['im'], np.uint8), 1); L_ = min(d['len'], 22.)
        if L_ < d['len']: x0 = int(g.uniform(0, d['len'] - L_) * 34.); im = im[:, x0:x0 + int(L_ * 34.)]
        I.append(cv2.resize(im, (int(round(L_ * D)), int(round(d['ht'] * D))), interpolation=cv2.INTER_AREA))
    pos, n = M.pack_rects([(i.shape[1], i.shape[0]) for i in I], SH, PAD); sh = [np.full((SH, SH, 3), 128, np.uint8) for _ in range(n)]
    for d, im, (s, px, py) in zip(O, I, pos):
        h, w = im.shape[:2]; sh[s][py - PAD:py + h + PAD, px - PAD:px + w + PAD] = cv2.copyMakeBorder(im, PAD, PAD, PAD, PAD, cv2.BORDER_REPLICATE)
        if s < ns: T_.append(dict(s=s, x=px, y=py, w=w, h=h, len=w / D, ht=h / D, k=d['k'], use=d['use'], date=d['date'], mur=d['mur'], foot=d['foot'], win=d['win'], fim=cv2.resize(im, (max(2, round(w / D * 4)), max(2, round(h / D * 4))), interpolation=cv2.INTER_AREA)))
    os.makedirs(OUT + '/game/t', exist_ok=True)
    for i in range(min(n, ns)): cv2.imwrite(f'{OUT}/game/t/lib_{i}.webp', sh[i], [cv2.IMWRITE_WEBP_QUALITY, 72])
    pickle.dump(T_, open(F_, 'wb')); print(len(L), 'candidates', len(C), 'good', len(T_), 'taken', n, 'sheets', [os.path.getsize(f'{OUT}/game/t/lib_{i}.webp') // 1000 for i in range(min(n, ns))], 'KB')

def load():
    global _L
    if _L is None: _L = pickle.load(open(F_, 'rb')) if os.path.exists(F_) else []
    return _L

def choose(b, ht, key):
    """建物 b（記録）の高さ ht の壁に合う写真。同じ建物の同じ高さの壁は、同じ写真"""
    L = load(); a = b['rec'].get('attr') or {}
    if not L or a.get('src') == 'civ' or a.get('light') and ht < 3.6 or a.get('nat') in ('Eglise', 'Chapelle', 'Château', 'Tour, donjon', 'Monument', 'Silo', 'Serre'): return None
    u, e, ar = use(a), era(a), b['poly'].area; h = max(ht, (b['rec'].get('h') or ht) * .8); s = []
    for j, d in enumerate(L):
        r = abs(math.log(d['ht'] / ht))
        if r > .42: continue
        s.append((r * 3.2 + (0 if d['k'][1] == u else .25 if {d['k'][1], u} <= set('hx') else .8) + (0 if not e or d['k'][2] == e else .35 if d['k'][2] and abs(d['k'][2] - e) == 1 else .7 if d['k'][2] else .3) + .22 * abs(math.log(max(ar, 20) / max(d['foot'], 20))) + ((j * 7919 + key * 104729) % 1000) / 1000 * .8, j))
    return L[min(s)[1]] if s else None

if __name__ == '__main__':
    if sys.argv[1] == 'build': build(int(sys.argv[2]) if len(sys.argv) > 2 else 7)
    else:
        import collections; print(collections.Counter(d['k'] for d in load()).most_common(40)); I = [cv2.imread(f'{OUT}/game/t/lib_{i}.webp') for i in range(max(d['s'] for d in load()) + 1)]; cv2.imwrite(sys.argv[2], cv2.resize(np.hstack(I), None, fx=.33, fy=.33, interpolation=cv2.INTER_AREA), [1, 86])
