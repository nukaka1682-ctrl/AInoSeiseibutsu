"""升目を中心から順に、最後まで自動で作る（途中で止めても、続きから再開できる）。
使い方: python3 run_cells.py pre  <並列> <E> <N> <半径>      航空写真・太陽・護岸・木・生け垣（360° 写真を使わない段）
        python3 run_cells.py main <並列> <E> <N> <半径> [出力]  地面 → 小物 → 壁の写真 → 書き出し
記録は $OUT/log/<段>_X_Y.log、済んだ印は出力ファイルそのもの。"""
import sys, os, time, math, json, subprocess, threading, glob, signal, shutil
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import *
import fetch_ortho as FO
HERE = os.path.dirname(os.path.abspath(__file__)); LG = OUT + '/log'; PY = sys.executable

def sh(tag, X, Y, *a, limit=None, begun=None):
    """段を別のプログラムとして動かす。limit 秒たっても終わらなければ（中の働き手だけがメモリ不足で止められると、親は待ち続ける）、まとめて止めて -9 を返す"""
    os.makedirs(LG, exist_ok=True); f = f'{LG}/{tag}_{X}_{Y}.log'; t = time.time()
    with open(f, 'w') as o:
        p = subprocess.Popen([PY, f'{HERE}/{a[0]}', *map(str, a[1:])], stdout=o, stderr=subprocess.STDOUT, start_new_session=True, env=dict(os.environ, MALLOC_ARENA_MAX='2', MALLOC_MMAP_THRESHOLD_='4000000', MALLOC_TRIM_THRESHOLD_='4000000'))
        if begun: RUN[p.pid] = (tag, p.pid); begun()
        try: c = p.wait(limit)
        except subprocess.TimeoutExpired: os.killpg(p.pid, signal.SIGKILL); p.wait(); c = -9
        RUN.pop(p.pid, None)
    return c, time.time() - t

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
    q = [f'{x},{y}' for x, y in L if not os.path.exists(f'{OUT}/leaf/{x}_{y}.json')]
    if q: print('leafbox', len(q), sh('leafbox', 0, 0, 'leafbox.py', n, *q), flush=True)            # 建物に分類された生け垣や木
    print('PRE DONE', round(time.time() - t), 's', flush=True)

def tidy(room=2.2e9):
    """空き容量が少なくなったら、大きい写真を、長く使っていないものから消す（要るときは取り直す）"""
    L = []; free = lambda: shutil.disk_usage(RAW).free
    if free() > room: return
    for f in glob.glob(RAW + '/pano/hd/*/*.jpg'):
        try: s = os.stat(f); L.append((s.st_mtime, s.st_size, f))
        except OSError: pass
    t = time.time(); need = room + 7e8 - free()
    for m, s, f in sorted(L):
        if need < 0 or t - m < 900: break
        try: os.remove(f); need -= s
        except OSError: pass

def watch():
    """空き容量を、1 分ごとに見張る（写真を取り寄せるのは、下ごしらえの段も同じ）"""
    while True: tidy(); time.sleep(60)

STAGE = tuple(os.environ.get('STAGES', 'ground,props,fac,pack').split(','))                 # STAGES=ground,fac で、時間のかかる 2 段だけを先に進められる
def goal(tag, X, Y, out):
    return {'ground': f'{OUT}/gnd/{X}_{Y}.webp', 'props': f'{OUT}/prop/{X}_{Y}.json', 'fac': f'{OUT}/fac/{X}_{Y}.done', 'pack': f'{out}/c{int((X - E0) // 125) >> 1}_{int((Y - N0) // 125) >> 1}.json'}[tag]

GB = dict(ground=3.0, fac=2.9, props=2.2, pack=2.4)                                           # 段ごとに要るメモリ（いちばん多いとき）
_ml = threading.Lock(); RUN = {}                                                              # 動いている段: 番号 → (段, セッション)
def memory():
    """使えるメモリの残り [GB]。このセッションだけの上限（cgroup）があれば、それで数える"""
    free = next(int(l.split()[1]) for l in open('/proc/meminfo') if l.startswith('MemAvailable')) / 1e6
    try:
        c = '/sys/fs/cgroup/memory' + next(l for l in open('/proc/self/cgroup') if ':memory:' in l).strip().split(':')[2]; st = dict(l.split() for l in open(c + '/memory.stat')); free = min(free, (int(open(c + '/memory.limit_in_bytes').read()) - int(st['total_rss']) - int(st.get('total_shmem', 0))) / 1e9)
    except (OSError, StopIteration, KeyError, ValueError): pass
    return free
def owed():
    """動いている段が、これから使う分"""
    t = 0
    for tag, sid in list(RUN.values()):
        r = subprocess.run(['ps', '-o', 'rss=', '-s', str(sid)], capture_output=True, text=True).stdout.split(); t += max(0, GB[tag] - sum(map(int, r)) / 1e6)
    return t
def roomy(tag):
    """メモリが空くのを待つ（足りないまま始めると、途中で止められてしまう）"""
    for _ in range(400):
        if memory() - owed() > GB[tag] + float(os.environ.get('KEEP', 1.1)): break    # 撮り比べの道具のぶんを残す
        time.sleep(4)

def step(tag, X, Y, out):
    """1 升の 1 段。戻り値: うまくいったか, 秒"""
    f = goal(tag, X, Y, out); a = {'ground': ('ground.py', 1), 'props': ('props.py', 1), 'fac': ('facades_run.py', 1), 'pack': ('pack.py', 1, out)}[tag]; t = 0
    for _ in range(4):
        _ml.acquire(); roomy(tag); c, u = sh(tag, X, Y, *a, f'{X},{Y}', limit=2400, begun=_ml.release); t += u
        if c != -9: break                                                                     # -9 = メモリ不足で止められた。空いてからやり直す
    if tag == 'pack' and c == 7:                                                              # 建物の一覧が変わっていた: 壁の写真を作り直してから、もう一度
        for q in (f'{OUT}/fac/{X}_{Y}.pkl', f'{OUT}/fac/{X}_{Y}.done', f'{OUT}/charts/{X}_{Y}.pkl'):
            if os.path.exists(q): os.remove(q)
        k, u = step('fac', X, Y, out); t += u
        if k: _ml.acquire(); roomy(tag); c, u = sh(tag, X, Y, *a, f'{X},{Y}', limit=2400, begun=_ml.release); t += u
    if tag == 'fac' and c == 0:
        if not os.environ.get('NOPOSE') and not os.path.exists(f'{OUT}/pave/{X}_{Y}.json'): t += sh('pave', X, Y, 'pavenet.py', 'cell', 1, f'{X},{Y}', limit=900)[1]   # いま取り寄せた大きい写真で、舗装の種類も見分けておく
        open(f, 'w').write('ok')
    if (tag == 'pack' or tag == 'fac' and 'pack' not in STAGE) and c == 0:                                                              # 壁の表は 1 升 10 MB 前後。書き出しが済んだら消す（要るときは作り直す）
        try: os.remove(f'{OUT}/charts/{X}_{Y}.pkl')
        except OSError: pass
    ok = c == 0 and os.path.exists(f)
    if not ok: open(f'{LG}/fail.txt', 'a').write(f'{tag} {X} {Y} {c}\n')
    return ok, round(t)

FIRST = (('fences', 'fen', 'pkl'), ('fenveto', 'fveto', 'json'), ('rails', 'rail', 'pkl'), ('fengone', 'fgone', 'json'), ('poles', 'pole', 'json'), ('signals', 'signal', 'json'), ('lanterns', 'lant', 'json'), ('signdet', 'sdet', 'json'), ('signs', 'sign', 'pkl'), ('kerbs', 'kerb', 'json'), ('posts', 'post', 'json'), ('things sweep', 'thing/raw', 'json'), ('things zoom', 'thing/raw2', 'json'), ('beds', 'bed', 'json'))
def first(n, L, r=9999, steps=FIRST):
    """となりの升目からも読まれるので、先に全部作っておく段: 塀と柵（と、まちがいの塀を外す段、透ける柵を見分ける段、もう無い塀を外す段）、写真で見つける柱、信号機、壁の街灯、標識、縁石、車止め、街の小物、新しい花壇と若い木"""
    for tag, d, ext in steps:
        q = [f'{x},{y}' for x, y in L if not os.path.exists(f'{OUT}/{d}/{x}_{y}.{ext}')]; k, *op = tag.split(); os.environ['DETM'] = 's' if op or r > 1180 else 'm'
        if not q: continue
        print(tag, len(q), sh(tag.replace(' ', '_'), 0, 0, k + '.py', *op, n, *q), flush=True)
        for _ in range(2):                                                                     # 1 つの升目の失敗で止まった時は、残りをもう一度
            m = [c for c in q if not os.path.exists(f'{OUT}/{d}/{c.replace(",", "_")}.{ext}')]
            if m: print(tag, 'again', len(m), sh(tag.replace(' ', '_') + '_again', 0, 0, k + '.py', *op, n, *m[::-1]), flush=True)

def posed(need, t0):
    """写真の向きが、この半径まで決まるのを待つ（poses_smooth.py が radius.txt に書く）"""
    f = OUT + '/pose/radius.txt'; said = False
    if os.environ.get('NOPOSE'): return                                                        # 外がわ（写真を使わない段）
    while os.path.exists(f) and float(open(f).read() or 0) < need:
        if not said: print('wait poses', need, round(time.time() - t0), 's', flush=True); said = True
        time.sleep(20)

def main(n, cx, cy, R, out, rings=(700, 1180, 1640)):
    """中心から輪を広げながら作る。小物と書き出しは、となりの升の下ごしらえと地面（縁石の続き）ができてから"""
    os.makedirs(out, exist_ok=True); t0 = time.time(); threading.Thread(target=watch, daemon=True).start(); posed(R, t0); first(n, FO.cells(cx, cy, R + 200), R, (('civrail', 'crail', 'json'),))      # 胸壁か柵かは建物の並び順にかかわるので、全部の升目で先に決める
    for r in [q for q in rings if q < R - 200] + [R]:
        L = FO.cells(cx, cy, r); A = set(L); W = [c for c in FO.cells(cx, cy, min(r + 380, R)) if any((c[0] + a, c[1] + b) in A for a in (-250, 0, 250) for b in (-250, 0, 250))]
        if all(os.path.exists(goal(STAGE[-1], *c, out)) for c in L): continue
        posed(min(r + 420, R), t0); print('RING', r, len(L), 'cells, with border', len(W), round(time.time() - t0), 's', flush=True); first(n, W, r); ring(n, cx, cy, L, W, out, t0)
    print('MAIN DONE', round(time.time() - t0), 's', flush=True)

def ring(n, cx, cy, L, W, out, t0):
    order = lambda c: (int(math.hypot(c[0] + 125 - cx, c[1] + 125 - cy) // 500), math.atan2(c[1] + 125 - cy, c[0] + 125 - cx)); W = sorted(W, key=order); A = set(L); W_ = set(W); lk = threading.Lock(); S = {(c, g): os.path.exists(goal(g, *c, out)) for c in W for g in STAGE if g == 'ground' or c in A}; T = {}; end = sum(S[c, STAGE[-1]] for c in L)
    def ready(c, g):
        if g in ('ground', 'fac'): return True
        nb = all(S[(c[0] + a, c[1] + b), 'ground'] in (True, None) for a in (-250, 0, 250) for b in (-250, 0, 250) if (c[0] + a, c[1] + b) in W_)
        return nb and (g == 'props' or S.get((c, 'props'), True) is True and S.get((c, 'fac'), True) is True)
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
                if g == STAGE[-1] or not ok: end += ok; print(end, len(L), c, T[c], round(time.time() - t0), 's', flush=True)
    th = [threading.Thread(target=loop) for _ in range(n)]
    for t in th: t.start(); time.sleep(3)
    for t in th: t.join()

if __name__ == '__main__':
    n, cx, cy, R = int(sys.argv[2]), *map(float, sys.argv[3:6])
    if sys.argv[1] == 'pre': pre(n, cx, cy, R)
    else: main(n, cx, cy, R, sys.argv[6] if len(sys.argv) > 6 else OUT + '/game/t')
