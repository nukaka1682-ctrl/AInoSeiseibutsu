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

def tidy(limit=6e9):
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

STAGE = ('ground', 'props', 'fac', 'pack')
def goal(tag, X, Y, out):
    return {'ground': f'{OUT}/gnd/{X}_{Y}.webp', 'props': f'{OUT}/prop/{X}_{Y}.json', 'fac': f'{OUT}/fac/{X}_{Y}.done', 'pack': f'{out}/c{int((X - E0) // 125) >> 1}_{int((Y - N0) // 125) >> 1}.json'}[tag]

def step(tag, X, Y, out):
    """1 升の 1 段。戻り値: うまくいったか, 秒"""
    f = goal(tag, X, Y, out); a = {'ground': ('ground.py', 1), 'props': ('props.py', 1), 'fac': ('facades_run.py', 1), 'pack': ('pack.py', 1, out)}[tag]; c, t = sh(tag, X, Y, *a, f'{X},{Y}')
    if tag == 'fac' and c == 0: open(f, 'w').write('ok')
    if tag == 'pack' and c == 0:                                                              # 壁の表は 1 升 10 MB 前後。書き出しが済んだら消す（要るときは作り直す）
        try: os.remove(f'{OUT}/charts/{X}_{Y}.pkl')
        except OSError: pass
    ok = c == 0 and os.path.exists(f)
    if not ok: open(f'{LG}/fail.txt', 'a').write(f'{tag} {X} {Y} {c}\n')
    return ok, round(t)

def first(n, L):
    """となりの升目からも読まれるので、先に全部作っておく段: 塀と柵、写真で見つける柱、標識、縁石、車止め"""
    for tag, d, ext in (('fences', 'fen', 'pkl'), ('poles', 'pole', 'json'), ('signs', 'sign', 'pkl'), ('kerbs', 'kerb', 'json'), ('posts', 'post', 'json')):
        q = [f'{x},{y}' for x, y in L if not os.path.exists(f'{OUT}/{d}/{x}_{y}.{ext}')]
        if q: print(tag, len(q), sh(tag, 0, 0, tag + '.py', n, *q), flush=True)

def posed(need, t0):
    """写真の向きが、この半径まで決まるのを待つ（poses_smooth.py が radius.txt に書く）"""
    f = OUT + '/pose/radius.txt'; said = False
    while os.path.exists(f) and float(open(f).read() or 0) < need:
        if not said: print('wait poses', need, round(time.time() - t0), 's', flush=True); said = True
        time.sleep(20)

def main(n, cx, cy, R, out, rings=(700, 1180, 1640)):
    """中心から輪を広げながら作る。小物と書き出しは、となりの升の下ごしらえと地面（縁石の続き）ができてから"""
    os.makedirs(out, exist_ok=True); t0 = time.time()
    for r in [q for q in rings if q < R - 200] + [R]:
        L = FO.cells(cx, cy, r); A = set(L); W = [c for c in FO.cells(cx, cy, min(r + 380, R)) if any((c[0] + a, c[1] + b) in A for a in (-250, 0, 250) for b in (-250, 0, 250))]
        if all(os.path.exists(goal('pack', *c, out)) for c in L): continue
        posed(min(r + 420, R), t0); print('RING', r, len(L), 'cells, with border', len(W), round(time.time() - t0), 's', flush=True); first(n, W); ring(n, cx, cy, L, W, out, t0)
    print('MAIN DONE', round(time.time() - t0), 's', flush=True)

def ring(n, cx, cy, L, W, out, t0):
    order = lambda c: (int(math.hypot(c[0] + 125 - cx, c[1] + 125 - cy) // 500), math.atan2(c[1] + 125 - cy, c[0] + 125 - cx)); W = sorted(W, key=order); A = set(L); W_ = set(W); lk = threading.Lock(); S = {(c, g): os.path.exists(goal(g, *c, out)) for c in W for g in STAGE if g == 'ground' or c in A}; T = {}; end = sum(S[c, 'pack'] for c in L)
    def ready(c, g):
        if g in ('ground', 'fac'): return True
        nb = all(S[(c[0] + a, c[1] + b), 'ground'] in (True, None) for a in (-250, 0, 250) for b in (-250, 0, 250) if (c[0] + a, c[1] + b) in W_)
        return nb and (g == 'props' or S[c, 'props'] is True and S[c, 'fac'] is True)
    def pick():
        for c in W:
            for g in STAGE:
                if S.get((c, g)) is False and ready(c, g): S[c, g] = 0; return c, g                  # False: まだ, 0: 作業中, True: 済み, None: 失敗
        return None
    def loop():
        nonlocal end
        while True:
            with lk: q = pick(); busy = any(v == 0 and v is not False for v in S.values())
            if q is None:
                if not busy: return
                time.sleep(2); continue
            c, g = q; ok, t = step(g, *c, out)
            with lk:
                S[c, g] = True if ok else None; T.setdefault(c, {})[g] = t if ok else f'FAIL {t}'; tidy()
                if g == 'pack' or not ok: end += ok; print(end, len(L), c, T[c], round(time.time() - t0), 's', flush=True)
    th = [threading.Thread(target=loop) for _ in range(n)]
    for t in th: t.start(); time.sleep(3)
    for t in th: t.join()

if __name__ == '__main__':
    n, cx, cy, R = int(sys.argv[2]), *map(float, sys.argv[3:6])
    if sys.argv[1] == 'pre': pre(n, cx, cy, R)
    else: main(n, cx, cy, R, sys.argv[6] if len(sys.argv) > 6 else OUT + '/game/t')
