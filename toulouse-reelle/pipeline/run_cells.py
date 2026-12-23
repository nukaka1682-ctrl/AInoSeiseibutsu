"""升目を中心から順に、最後まで自動で作る（途中で止めても、続きから再開できる）。
使い方: python3 run_cells.py pre  <並列> <E> <N> <半径>      航空写真・太陽・護岸・木（360° 写真を使わない段）
        python3 run_cells.py main <並列> <E> <N> <半径> [出力]  地面 → 小物 → 壁の写真 → 書き出し
記録は $OUT/log/<段>_X_Y.log、済んだ印は出力ファイルそのもの。"""
import sys, os, time, math, json, subprocess, threading, glob
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import *
import fetch_ortho as FO
HERE = os.path.dirname(os.path.abspath(__file__)); LG = OUT + '/log'; PY = sys.executable

def sh(tag, X, Y, *a):
    os.makedirs(LG, exist_ok=True); f = f'{LG}/{tag}_{X}_{Y}.log'; t = time.time()
    with open(f, 'w') as o: r = subprocess.run([PY, f'{HERE}/{a[0]}', *map(str, a[1:])], stdout=o, stderr=subprocess.STDOUT)
    return r.returncode, time.time() - t

def pre(n, cx, cy, R):
    L = FO.cells(cx, cy, R + 60); t = time.time(); from concurrent.futures import ThreadPoolExecutor
    with ThreadPoolExecutor(4) as ex: r = list(ex.map(lambda a: FO.get(*a), [(k, *c) for c in L for k in ('pcrs', 'hr', 'irc')]))
    print('ortho', len(L), 'missing', sum(x is None for x in r), round(time.time() - t), 's', flush=True); import sun
    for k in ('pcrs', 'hr'):
        D = sun.load(k); q = [f'{x},{y}' for x, y in L if (x, y) not in D]
        if q: print('sun', k, len(q), sh('sun_' + k, 0, 0, 'sun.py', k, n, *q), flush=True)
    q = [f'{x},{y}' for x, y in L if not os.path.exists(f'{OUT}/civ/{x}_{y}.pkl')]
    if q: print('civil', len(q), sh('civil', 0, 0, 'civil.py', n, *q), flush=True)
    q = [f'{x},{y}' for x, y in L if not os.path.exists(f'{OUT}/tree/{x}_{y}.json')]
    if q: print('trees', len(q), sh('trees', 0, 0, 'trees.py', n, *q), flush=True)
    print('PRE DONE', round(time.time() - t), 's', flush=True)

def tidy(limit=9e9):
    """大きい写真の置き場がいっぱいになったら、長く使っていないものから消す（要るときは取り直す）"""
    L = []
    for f in glob.glob(RAW + '/pano/hd/*/*.jpg'):
        try: s = os.stat(f); L.append((s.st_mtime, s.st_size, f))
        except OSError: pass
    n = sum(s for _, s, _ in L); t = time.time()
    if n < limit: return
    for m, s, f in sorted(L):
        if n < limit * .8 or t - m < 900: break
        try: os.remove(f); n -= s
        except OSError: pass

def one(X, Y, out):
    """1 升: 足りない段だけを順に"""
    T = {}; i, j = int((X - E0) // 125), int((Y - N0) // 125)
    for tag, f, a in (('ground', f'{OUT}/gnd/{X}_{Y}.webp', ('ground.py', 1)), ('props', f'{OUT}/prop/{X}_{Y}.json', ('props.py', 1)), ('fac', f'{OUT}/fac/{X}_{Y}.done', ('facades_run.py', 1)), ('pack', f'{out}/c{i >> 1}_{j >> 1}.json', ('pack.py', 1, out))):
        if os.path.exists(f): continue
        c, t = sh(tag, X, Y, *a, f'{X},{Y}'); T[tag] = round(t); ok = c == 0
        if tag == 'fac' and ok: open(f, 'w').write('ok')
        if not ok or not os.path.exists(f): T[tag] = f'FAIL({c}) {round(t)}'; open(f'{LG}/fail.txt', 'a').write(f'{tag} {X} {Y} {c}\n')
        if tag == 'ground' and not os.path.exists(f): break
    return T

def first(n, L):
    """となりの升目からも読まれるので、先に全部作っておく段: 塀と柵、写真で見つける柱、標識"""
    for tag, d, ext in (('fences', 'fen', 'pkl'), ('poles', 'pole', 'json'), ('signs', 'sign', 'pkl')):
        q = [f'{x},{y}' for x, y in L if not os.path.exists(f'{OUT}/{d}/{x}_{y}.{ext}')]
        if q: print(tag, len(q), sh(tag, 0, 0, tag + '.py', n, *q), flush=True)

def main(n, cx, cy, R, out):
    os.makedirs(out, exist_ok=True); L = FO.cells(cx, cy, R); L.sort(key=lambda c: (int(math.hypot(c[0] + 125 - cx, c[1] + 125 - cy) // 500), math.atan2(c[1] + 125 - cy, c[0] + 125 - cx))); lk = threading.Lock(); t0 = time.time(); k = [0, 0]; first(n, L)
    def loop():
        while True:
            with lock_():
                if k[0] >= len(L): return
                c = L[k[0]]; k[0] += 1
            T = one(*c, out)
            with lk: tidy(); k[1] += 1; print(k[1], len(L), c, T, round(time.time() - t0), 's', flush=True)
    lock_ = lambda _l=threading.Lock(): _l
    th = [threading.Thread(target=loop) for _ in range(n)]
    for t in th: t.start(); time.sleep(3)
    for t in th: t.join()
    print('MAIN DONE', round(time.time() - t0), 's', flush=True)

if __name__ == '__main__':
    n, cx, cy, R = int(sys.argv[2]), *map(float, sys.argv[3:6])
    if sys.argv[1] == 'pre': pre(n, cx, cy, R)
    else: main(n, cx, cy, R, sys.argv[6] if len(sys.argv) > 6 else OUT + '/game/t')
