"""写真（360°）を使わない「軽い作り方」: 点群・航空写真・台帳だけで、木 → 縁石 → 地面 → 小物 → 書き出し を 1 つのプログラムで続けて行う（外がわ 2.5〜5 km 用。1 升 1〜2 分）。
壁は、写真集（faclib.py）から高さ・用途・時代の近い本物の壁を借りる。使い方: python3 leger.py <並列> <出力> X,Y …   （書き出しずみの升は飛ばす）"""
import sys, os
os.environ.setdefault('NOPOSE', '1')
for k in ('OMP_NUM_THREADS', 'OPENBLAS_NUM_THREADS'): os.environ.setdefault(k, '1')
sys.path.insert(0, os.environ.get('PIPE') or os.path.dirname(os.path.abspath(__file__)))
import time, json, traceback, numpy as np, cv2
cv2.setNumThreads(1)
from common import *

def step(X, Y, out):
    import trees as TR, kerbs as KB, ground as GN, props as PR, pack as PK, pavecol as PVC
    T = []; t = time.time()
    def tic(n): nonlocal t; T.append((n, round(time.time() - t, 1))); t = time.time()
    f = f'{X}_{Y}'; os.makedirs(OUT + '/tree', exist_ok=True)
    if not os.path.exists(f'{OUT}/tree/{f}.json'): TR.run((X, Y)); tic('tree')
    if not os.path.exists(f'{OUT}/kerb/{f}.json'): KB.run((X, Y)) if hasattr(KB, 'run') else None; tic('kerb')
    if not os.path.exists(f'{OUT}/gnd/{f}.webp'): GN.cell(X, Y, 1); tic('gnd')
    if not os.path.exists(f'{OUT}/prop/{f}.json'): PR.run((X, Y)); tic('prop')
    PVC.ensure = lambda X, Y: None
    PK.write_cell((X, Y, out, 60)); tic('pack'); return T

def job(a):
    X, Y, out = a; n = f'{out}/c{(X - 574000) // 250}_{(Y - 6279000) // 250}.json'
    if os.path.exists(n): return a, 'deja'
    try: return a, step(X, Y, out)
    except Exception: return a, 'ERREUR ' + traceback.format_exc()[-600:]

def seat(q, r):
    """1 つの席: 升を 1 つずつ受け取って作る（中で子のプロセスを使う段があるので、Pool ではなく、ふつうのプロセスにする）"""
    for _ in range(int(os.environ.get('SEAT', 10))):
        try: a = q.get(timeout=1)
        except Exception: break
        r.put(job(a))
    r.put(None)

def main():
    L = [(*map(int, a.split(',')), sys.argv[2]) for a in sys.argv[3:] if ',' in a]
    if sys.argv[3].startswith('@'): L = [(*map(int, l.split()[:2]), sys.argv[2]) for l in open(sys.argv[3][1:]) if l.strip()]
    if os.environ.get('PROF'):
        import cProfile, pstats; p = cProfile.Profile(); p.enable(); print(job(L[0])); p.disable(); s = pstats.Stats(p); s.sort_stats('tottime').print_stats(32); s.sort_stats('cumtime').print_stats(70); sys.exit()
    import multiprocessing as mp
    q, r = mp.Queue(), mp.Queue(); [q.put(a) for a in L]; n = int(sys.argv[1]); live = 0; left = len(L); t0 = time.time()
    for _ in range(min(n, len(L))): mp.Process(target=seat, args=(q, r)).start(); live += 1
    while live:
        a = r.get()
        if a is None:                                                                      # 席は 10 升ごとに新しくする（メモリを返す）
            live -= 1
            if left > live: mp.Process(target=seat, args=(q, r)).start(); live += 1
            continue
        left -= 1; print(*a[0][:2], a[1], 'left', left, round(time.time() - t0), 's', flush=True)
        if left <= 0: break
    print('LEGER DONE', round(time.time() - t0), flush=True); os._exit(0)

if __name__ == '__main__': main()
