"""写真の姿勢補正をまとめて行う（1 回目: 1 枚ずつ）。
使い方: python3 poses_run.py <中心x> <中心y> <半径> <並列数> [X の間隔] [ほかの間隔] [X のそばの省く距離] [別の列との重なりを省く距離]
結果: $OUT/pose/raw.jsonl に 1 行ずつ追記（途中で止めても続きから）。領域分けは $OUT/seg に残る（SD の写真は消す）"""
import sys, os, json, numpy as np, cv2, time
from multiprocessing import Pool
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import *
import panolib as PL, pose as PO, tilt as TL

PD = OUT + '/pose'; F1 = PD + '/raw.jsonl'
HCAM = dict(X=2.29, Max=1.88, osm=1.88, imaj=2.3, oth=1.9)                                   # カメラの高さ。屋根の輪郭だけから求めた値と、路面の模様が航空写真と合う高さが一致（X は 2.8 と思いこんでいて 0.5 m 違っていた）
SIG = dict(X=(1.0, 1.0, .08, 1.0), Max=(1.5, 1.5, .22, 3), osm=(1.5, 1.5, .22, 3), imaj=(1, 1, .3, 1), oth=(2, 2, .4, 4))
TILT = dict(X=(.7, .35), Max=(2.5, 2.5), osm=(1.8, 1.8), imaj=(3, 1.5), oth=(1., 1.))          # 記録された傾き（縦, 横）の誤差の幅（度）。写真の中の縦の線で測り直す

def thin(r):
    """中心から離れるほど、写真の間隔を広げる（900 m まで 1 倍、1900 m から先は 1.6 倍）"""
    return 1 + .6 * float(np.clip((r - 900) / 1000, 0, 1))

def select(cx, cy, R, dx=8.0, do=6.0, kinds=('X', 'Max', 'osm', 'imaj', 'oth'), near_x=0.0):
    """撮影の列ごとに、間隔をあけて選ぶ。near_x > 0 なら、X の写真から near_x 以内の X 以外は省く"""
    P = PL.panos(); M = P['M']; x, y, kd = P['x'], P['y'], P['kind']
    k = np.where(np.hypot(x - cx, y - cy) < R)[0]
    seq = {}
    for i in k:
        if kd[i] in kinds: seq.setdefault(M[i]['col'], []).append(i)
    sel = []
    for c, ii in seq.items():
        ii.sort(key=lambda i: (M[i]['rk'] or 0)); last = None
        d = dx if kd[ii[0]] == 'X' else do
        for i in ii:
            if last is None or np.hypot(x[i] - x[last], y[i] - y[last]) >= d * thin(math.hypot(x[i] - PONT_NEUF[0], y[i] - PONT_NEUF[1])): sel.append(i); last = i
    if near_x > 0:
        from scipy.spatial import cKDTree
        X = [i for i in sel if kd[i] == 'X']; t = cKDTree(np.c_[x[X], y[X]]) if X else None
        sel = [i for i in sel if kd[i] == 'X' or t is None or t.query([x[i], y[i]])[0] > near_x * thin(math.hypot(x[i] - PONT_NEUF[0], y[i] - PONT_NEUF[1]))]
    return sel

def dedup(sel, done, rad):
    """別の列（同じ通りの往復など）の写真がすぐ近くにもう選ばれていれば省く。車の写真を先に残す。done = 計算ずみの id"""
    P = PL.panos(); M = P['M']; sel = np.array(sel); r = np.hypot(P['x'][sel] - PONT_NEUF[0], P['y'][sel] - PONT_NEUF[1]); ok = [P['idx'][i] for i in done if i in P['idx']]; cell = {}; out = []; c = lambda i: (int(P['x'][i] // rad), int(P['y'][i] // rad)); fin = set(ok)
    for i in ok: cell.setdefault(c(i), []).append(i)
    for i in sel[np.lexsort((np.arange(len(sel)), P['kind'][sel] != 'X'))]:
        if i in fin: continue
        a, b = c(i)
        if any(math.hypot(P['x'][t] - P['x'][i], P['y'][t] - P['y'][i]) < (rad if M[t]['col'] != M[i]['col'] else rad * .7) for p in (-1, 0, 1) for q in (-1, 0, 1) for t in cell.get((a + p, b + q), ())): continue
        cell.setdefault((a, b), []).append(i); out.append(int(i))
    return out

_D = {}
def dsm_for(x, y):
    """250 m ごとの窓を使い回す"""
    k = (int(x // 250), int(y // 250))
    if k not in _D:
        if len(_D) >= 2: _D.pop(next(iter(_D)))
        _D[k] = PO.Dsm(k[0] * 250, k[1] * 250, k[0] * 250 + 250, k[1] * 250 + 250)
    return _D[k]

def tilt_of(i, img=None):
    """傾き: 記録 + 縦の線の測定 → (h, pitch, roll, 誤差 2 つ, 線の数)。$OUT/tilt/xx/id.json に残す"""
    P = PL.panos(); m = P['M'][i]; f = f"{OUT}/tilt/{m['id'][:2]}/{m['id']}.json"
    if os.path.exists(f): return json.load(open(f))
    if img is None: q = PL.get_pano(m, 'sd'); img = cv2.imread(q) if q else None
    h, p, r = PL.nominal(m)
    if img is None: return [h, p, r, *TILT[P['kind'][i]], 0]
    if img.shape[1] != PL.SEG_W: img = cv2.resize(img, (PL.SEG_W, PL.SEG_W // 2), interpolation=cv2.INTER_AREA)
    z = [float(v) for v in (h, *TL.solve(cv2.cvtColor(img, cv2.COLOR_BGR2GRAY), h, p, r, *TILT[P['kind'][i]]))]; os.makedirs(os.path.dirname(f), exist_ok=True); json.dump(z, open(f, 'w')); return z

def prep(i, keep_sd=False):
    P = PL.panos(); m = P['M'][i]
    d = f"{PL.SEG}/{m['id'][:2]}"; lp = f"{d}/{m['id']}.png"; sg = cv2.imread(lp, cv2.IMREAD_UNCHANGED) if os.path.exists(lp) else None
    if sg is None:
        q = PL.get_pano(m, 'sd')
        if not q: return None
        img = cv2.imread(q)
        if img is None: os.remove(q); return None
        if img.shape[1] != PL.SEG_W: img = cv2.resize(img, (PL.SEG_W, PL.SEG_W // 2), interpolation=cv2.INTER_AREA)
        raw = PL.seg_run(img[PL.SEG_Y0:PL.SEG_Y0 + PL.SEG_H, :, ::-1].copy()); a = PL.refine_sky(img, raw) > .5
        sg = raw.copy(); sg[a] = 10; sg[(raw == 10) & ~a] = 2
        os.makedirs(d, exist_ok=True); cv2.imwrite(lp, sg, [cv2.IMWRITE_PNG_COMPRESSION, 6])
        tilt_of(i, img)
        if not keep_sd: os.remove(q)
    return sg

def one(i):
    try:
        P = PL.panos(); m = P['M'][i]; kind = P['kind'][i]; t = time.time()
        sg = prep(i)
        if sg is None: return dict(id=m['id'], err='no image')
        x, y = P['x'][i], P['y'][i]; dsm = dsm_for(x, y); zg = dsm.ground(x, y)
        if np.isnan(zg): return dict(id=m['id'], err='no ground')
        h, p, r, sp, sr, nl = tilt_of(i); C0 = np.array([x, y, zg + HCAM[kind]]); R0 = rot_pano(h, p, r); sd = PL.ppath(m, 'sd')
        if os.path.exists(sd): os.remove(sd)
        S, W, _ = PO.sky_sdf(PO.level_labels(sg, R0)); c = alt = None; p0 = None
        if kind != 'X': p0, c, alt = PO.coarse(dsm, S, W, C0, p0=None)
        # 縦・横の傾きの幅を、世界の軸（東西・南北まわり）にならす
        q, inf = PO.refine(dsm, S, W, C0, (*SIG[kind], max(sp, sr), max(sp, sr)), p0=p0)
        return dict(id=m['id'], kind=kind, C0=C0.round(3).tolist(), hpr=[round(v, 4) for v in (h, p, r)], q=np.round(q, 4).tolist(), inf=inf, st=[round(sp, 3), round(sr, 3), int(nl)], c=c, alt=alt, dt=round(time.time() - t, 1))
    except Exception as e:
        return dict(id=PL.panos()['M'][i]['id'], err=repr(e)[:200])

if __name__ == '__main__':
    os.makedirs(PD, exist_ok=True)
    if sys.argv[1] == 'redo':                                                              # python3 poses_run.py redo <並列> <前の raw.jsonl>: 前に計算した写真を、いまの設定で計算し直す（領域分けは使い回す）
        P = PL.panos(); ids = list(dict.fromkeys(json.loads(l)['id'] for l in open(sys.argv[3]) if l.endswith('}\n'))); done = {json.loads(l)['id'] for l in open(F1) if l.endswith('}\n')} if os.path.exists(F1) else set(); sel = [P['idx'][i] for i in ids if i not in done and i in P['idx']]; sel.sort(key=lambda i: (int(math.hypot(P['x'][i] // 250 * 250 + 125 - PONT_NEUF[0], P['y'][i] // 250 * 250 + 125 - PONT_NEUF[1]) // 250), int(P['x'][i] // 250), int(P['y'][i] // 250))); t0 = time.time(); print('redo', len(sel), flush=True)
        with Pool(int(sys.argv[2])) as pool, open(F1, 'a') as f:
            for j, r in enumerate(pool.imap_unordered(one, sel, chunksize=4)):
                f.write(json.dumps(r) + '\n')
                if j % 200 == 0: f.flush(); print(j, len(sel), round(time.time() - t0), 's', r.get('err', ''), flush=True)
        print('REDO DONE', flush=True); sys.exit()
    cx, cy, R, n = float(sys.argv[1]), float(sys.argv[2]), float(sys.argv[3]), int(sys.argv[4])
    dx = float(sys.argv[5]) if len(sys.argv) > 5 else 8; do = float(sys.argv[6]) if len(sys.argv) > 6 else 6
    nearx = float(sys.argv[7]) if len(sys.argv) > 7 else 0
    P = PL.panos(); done = set()
    if os.path.exists(F1): done = {json.loads(l)['id'] for l in open(F1) if l.endswith('}\n')}
    sel = select(cx, cy, R, dx, do, near_x=nearx); sel = dedup(sel, done, float(sys.argv[8])) if len(sys.argv) > 8 else [i for i in sel if P['M'][i]['id'] not in done]
    # 中心に近い升目から順に
    sel.sort(key=lambda i: (int(math.hypot(P['x'][i] // 250 * 250 + 125 - PONT_NEUF[0], P['y'][i] // 250 * 250 + 125 - PONT_NEUF[1]) // 250), int(P['x'][i] // 250), int(P['y'][i] // 250)))
    print('todo', len(sel), 'done', len(done), flush=True)
    t0 = time.time()
    # SD の写真は別のスレッドで先読みし、計算の並列は待たせない
    from concurrent.futures import ThreadPoolExecutor
    import threading
    gate = threading.Semaphore(64)
    def dl(i):
        gate.acquire(); m = P['M'][i]
        if not (os.path.exists(f"{PL.SEG}/{m['id'][:2]}/{m['id']}.png") and os.path.exists(f"{OUT}/tilt/{m['id'][:2]}/{m['id']}.json")): PL.get_pano(m, 'sd')
        return i
    with Pool(n) as pool, open(F1, 'a') as f, ThreadPoolExecutor(10) as ex:
        for j, r in enumerate(pool.imap_unordered(one, ex.map(dl, sel), chunksize=1)):
            gate.release(); f.write(json.dumps(r) + '\n')
            if j % 50 == 0: f.flush(); print(j, len(sel), round(time.time() - t0), 's', r.get('err', ''), flush=True)
    print('ALLDONE', flush=True)
