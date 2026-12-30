"""升目を中心から順に、最後まで自動で作る（途中で止めても、続きから再開できる）。
使い方: python3 run_cells.py pre  <並列> <E> <N> <半径>      航空写真・太陽・護岸・木・生け垣（360° 写真を使わない段）
        python3 run_cells.py main <並列> <E> <N> <半径> [出力]  地面 → 小物 → 壁の写真 → 書き出し
記録は $OUT/log/<段>_X_Y.log、済んだ印は出力ファイルそのもの。"""
import sys, os, time, math, json, subprocess, threading, glob, signal, shutil
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import *
import fetch_ortho as FO
HERE = os.path.dirname(os.path.abspath(__file__)); LG = OUT + '/log'; PY = sys.executable

def sh(tag, X, Y, *a, limit=None, begun=None, gb=None):
    """段を別のプログラムとして動かす。limit 秒たっても終わらなければ（中の働き手だけがメモリ不足で止められると、親は待ち続ける）、まとめて止めて -9 を返す"""
    os.makedirs(LG, exist_ok=True); f = f'{LG}/{tag}_{X}_{Y}.log'; t = time.time()
    with open(f, 'w') as o:
        p = subprocess.Popen([PY, f'{HERE}/{a[0]}', *map(str, a[1:])], stdout=o, stderr=subprocess.STDOUT, start_new_session=True, env=dict(os.environ, MALLOC_ARENA_MAX='2', MALLOC_MMAP_THRESHOLD_='4000000', MALLOC_TRIM_THRESHOLD_='4000000'))
        if begun: RUN[p.pid] = (gb or tag, p.pid); begun()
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

NEED = lambda: (lambda k: False)                                                               # いま作っている所に要る写真か（Flow が入れかえる）
_tl = threading.Lock()
def tidy(room=2.2e9):
    """空き容量が少なくなったら、大きい写真を消す（要るときは取り直す）。いま作っている所に要らない物から、長く使っていない順"""
    free = lambda: shutil.disk_usage(RAW).free
    if free() > room: return
    with _tl:
        need = room + 7e8 - free(); L = []; live = NEED(); t = time.time()
        if need < 7e8: return
        for f in glob.glob(RAW + '/pano/hd/*/*.jpg'):
            try: q = os.stat(f); L.append((live(os.path.basename(f)[:-4]), q.st_mtime, q.st_size, f))
            except OSError: pass
        for k, m, n, f in sorted(L):
            if need < 0 or k and free() > 9e8: break                                           # 要る写真まで消すのは、本当に一杯のときだけ
            if t - m < (300 if not k else 900): continue
            try: os.remove(f); need -= n
            except OSError: pass

def watch():
    """空き容量を、1 分ごとに見張る（写真を取り寄せるのは、下ごしらえの段も同じ）"""
    while True: tidy(); time.sleep(30)

STAGE = tuple(os.environ.get('STAGES', 'ground,props,fac,pack').split(','))                 # STAGES=ground,fac で、時間のかかる 2 段だけを先に進められる
def goal(tag, X, Y, out):
    return {'ground': f'{OUT}/gnd/{X}_{Y}.webp', 'props': f'{OUT}/prop/{X}_{Y}.json', 'fac': f'{OUT}/fac/{X}_{Y}.done', 'pack': f'{out}/c{int((X - E0) // 125) >> 1}_{int((Y - N0) // 125) >> 1}.json'}[tag]

GB = dict(ground=4.2, fac=2.9, props=2.2, pack=2.4, F1=2.6, F2=4.9, F3=7.2, F4=9.4)                                           # 段ごとに要るメモリ（いちばん多いとき）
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
        for q in (f'{OUT}/fac/{X}_{Y}.done', f'{OUT}/charts/{X}_{Y}.pkl'):                       # 形の変わっていない壁の記録は、番号を移して使う（facades_run.realign）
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

FIRST = (('fences', 'fen', 'pkl', 4), ('fenveto', 'fveto', 'json', 3), ('rails', 'rail', 'pkl', 3), ('fengone', 'fgone', 'json', 3), ('poles', 'pole', 'json', 2), ('signals', 'signal', 'json', 2), ('lanterns', 'lant', 'json', 2), ('signdet', 'sdet', 'json', 2), ('signs', 'sign', 'pkl', 1), ('kerbs', 'kerb', 'json', 1), ('posts', 'post', 'json', 1), ('bornes', 'borne', 'json', 1), ('things sweep', 'thing/raw', 'json', 1), ('things zoom', 'thing/raw2', 'json', 1), ('beds', 'bed', 'json', 1))   # 段, 置き場所, 種類, となり何升ぶんまで先に要るか
if os.environ.get('NOPOSE'): FIRST = (('fences', 'fen', 'pkl', 2), ('poles', 'pole', 'json', 1), ('kerbs', 'kerb', 'json', 1))                    # 360° 写真のない外がわ: 点群と台帳だけの段
def first(n, L, r=9999, steps=FIRST, seat=None, give=None):
    """となりの升目からも読まれるので、先に作っておく段: 塀と柵（と、まちがいの塀を外す段、透ける柵を見分ける段、もう無い塀を外す段）、写真で見つける柱、信号機、壁の街灯、標識、縁石、車止め、街の小物、新しい花壇と若い木。
    L = 升目の一覧か、「となり k 升ぶんまで」の一覧を返す関数。seat / give = 働き手の席を取る・返す（ほかの組と 4 人の席を分けあうとき）"""
    for tag, d, ext, k in steps:
        q = [f'{x},{y}' for x, y in (L(k) if callable(L) else L) if not os.path.exists(f'{OUT}/{d}/{x}_{y}.{ext}')]; m, *op = tag.split()
        for a in ('', '_again', '_again2'):                                                    # 1 つの升目の失敗や、メモリ不足で止まった時は、残りをもう一度
            q = [c for c in q if not os.path.exists(f'{OUT}/{d}/{c.replace(",", "_")}.{ext}')][::-1 if a else 1]
            if not q: break
            w = seat() if seat else n; w = min(w, len(q)) if not give else w; w_ = {'': w, '_again': max(1, w // 2), '_again2': 1}[a]; os.environ['DETM'] = 's' if op or r > 1180 else 'm'
            try:
                _ml.acquire(); roomy(f'F{w_}'); c, u = sh(tag.replace(' ', '_') + a, 0, 0, m + '.py', *op, w_, *q, limit=600 + 260 * len(q) / w_, begun=_ml.release, gb=f'F{w_}')
            finally:
                if give: give(w)
            print(tag, a[1:], len(q), 'cells', f'x{w_}', c, round(u), 's', flush=True)

def posed(need, t0):
    """写真の向きが、この半径まで決まるのを待つ（poses_smooth.py が radius.txt に書く）"""
    f = OUT + '/pose/radius.txt'; said = False
    if os.environ.get('NOPOSE'): return                                                        # 外がわ（写真を使わない段）
    while os.path.exists(f) and float(open(f).read() or 0) < need:
        if not said: print('wait poses', need, round(time.time() - t0), 's', flush=True); said = True
        time.sleep(20)

def main(n, cx, cy, R, out, rings=(700, 1180)):
    """中心に近い輪から、十数升ずつの「まとまり」に分けて作る"""
    os.makedirs(out, exist_ok=True); t0 = time.time(); posed(R, t0); first(n, FO.cells(cx, cy, R + 200), R, (('civrail', 'crail', 'json', 0),))      # 胸壁か柵かは建物の並び順にかかわるので、全部の升目で先に決める
    B = []; have = set()
    for r in [q for q in rings if q < R - 200] + [R]:
        L = [c for c in FO.cells(cx, cy, r) if c not in have]; have |= set(L); L = [c for c in L if not os.path.exists(goal(STAGE[-1], *c, out))]
        B += [(r, b) for b in blocks(L, cx, cy)]
    if B: Flow(n, cx, cy, R, out, t0, B).run()
    print('MAIN DONE', round(time.time() - t0), 's', flush=True)

def blocks(L, cx, cy, k=14):
    """升目を、中心から見た向きの順に、k 個ほどずつに切る"""
    L = sorted(L, key=lambda c: math.atan2(c[1] + 125 - cy, c[0] + 125 - cx)); return [[L[i] for i in q] for q in np.array_split(np.arange(len(L)), max(1, round(len(L) / k)))] if L else []

class Flow:
    """流れ作業。先の組（ahead）が、次のまとまりの写真を取り寄せて下ごしらえをし、あとの組（loop）が、下ごしらえの済んだまとまりの 地面 → 小物・壁の写真 → 書き出し をする。働き手の席は、合わせて n"""
    def __init__(s, n, cx, cy, R, out, t0, B):
        s.n0, s.out, s.t0, s.B = n, out, t0, B; s.all = set(FO.cells(cx, cy, R)); s.cv = threading.Condition(); s.used = s.urgent = s.open = s.fin = 0; s.S = {}; s.T = {}; s.O = []; s.tot = sum(len(b) for _, b in B); s.cnt = 0
        import facades as F, panolib as PL
        P = F.poses(); M = PL.panos(); u = np.flatnonzero(P['use']); s.PL = PL; s.ph = {}; s.by = {}
        for i, (x, y) in zip(u, P['C'][u, :2] + (E0, N0)):
            m = M['M'][M['idx'][P['ids'][i]]]; c = {(int((x + a) // 250) * 250, int((y + b) // 250) * 250) for a in (-25, 0, 25) for b in (-25, 0, 25)}; s.ph[m['id']] = (m, c); s.by.setdefault((int(x // 250) * 250, int(y // 250) * 250), []).append(m['id'])
        global NEED; NEED = s.need
    @property
    def n(s):
        """席の数。動いている間も、$RAW/seats に数を書けば変えられる"""
        try: return max(1, min(6, int(open(RAW + '/seats').read())))
        except (OSError, ValueError): return s.n0
    def near(s, L, k): return [c for c in sorted({(x + a * 250, y + b * 250) for x, y in L for a in range(-k, k + 1) for b in range(-k, k + 1)}, key=lambda c: min(abs(c[0] - x) + abs(c[1] - y) for x, y in L)) if c in s.all]
    def live(s):
        """まだ写真が要る升目: 作りかけのまとまりの、書き出しが済んでいない升と、地面がまだの、となりの升"""
        r = set()
        for _, L in s.B[s.fin:s.fin + 2]: r |= {c for c in L if s.S.get((c, STAGE[-1])) not in (True, None) or (c, STAGE[-1]) not in s.S}; r |= {c for c in s.near(L, 1) if 'ground' in STAGE and not os.path.exists(goal('ground', *c, s.out))}
        return r
    def need(s): r = s.live(); return lambda k: k in s.ph and bool(s.ph[k][1] & r)
    def fetch(s, i):
        """まとまり i の 360° 写真（大きい版）を、6 本同時に取り寄せる"""
        from concurrent.futures import ThreadPoolExecutor
        L = s.B[i][1]; r = s.live(); q = [k for c in s.near(L, 1) if c in r for k in s.by.get(c, [])]; t = time.time(); free = lambda: shutil.disk_usage(RAW).free; g = [0, 0]
        def one(k):
            m = s.ph[k][0]; p = s.PL.ppath(m, 'hd')
            if os.path.exists(p): return
            while free() < 2.5e9:
                tidy(3e9)
                if free() < 2.5e9:
                    if s.fin >= i: g[1] += 1; return                                           # いちばん先のまとまりなのに空かない: 残りは、要るときに取る
                    time.sleep(15)
            if s.PL.get_pano(m, 'hd'): g[0] += 1
        with ThreadPoolExecutor(6) as ex: list(ex.map(one, q))
        print('photos of block', i, len(q), 'new', g[0], 'left', g[1], round(time.time() - t), 's', flush=True)
    def seat(s):
        """先の組の席: あとの組に仕事が残っていれば 2 つ、なければ全部"""
        with s.cv:
            s.urgent += 1
            while True:
                k = max(1, s.n // 2) if any(v == 0 and v is not None for v in s.S.values()) else s.n       # False（まだ）と 0（作業中）
                if s.used + k <= s.n: break
                s.cv.wait(3)
            s.used += k; s.urgent -= 1; return k
    def give(s, k):
        with s.cv: s.used -= k; s.cv.notify_all()
    def ahead(s):
        for i, (r, L) in enumerate(s.B):
            with s.cv:
                while i - s.fin > 1: s.cv.wait(5)                                              # 2 つ以上は先に行かない（写真の置き場所のため）
            print('BLOCK', i, 'of', len(s.B), 'ring', r, len(L), 'cells', L[0], '…', L[-1], round(time.time() - s.t0), 's', flush=True); th = threading.Thread(target=s.fetch, args=(i,), daemon=True); th.start(); W = s.near(L, 1); first(s.n, lambda k: s.near(L, k if r > 1180 else min(k, 1)), r, seat=s.seat, give=s.give)      # 半径 1180 m までのとなりは、もう済んでいる
            with s.cv:
                for c in W if 'ground' in STAGE else (): s.S.setdefault((c, 'ground'), os.path.exists(goal('ground', *c, s.out)))
                for c in L:
                    for g in STAGE: s.S.setdefault((c, g), os.path.exists(goal(g, *c, s.out)))
                s.O += [c for c in L + W if c not in s.O]; s.open = i + 1; s.cv.notify_all()
    def ready(s, c, g):
        if g in ('ground', 'fac'): return True
        nb = all(s.S.get((q, 'ground')) in (True, None) and (q, 'ground') in s.S for q in s.near([c], 1))
        return nb and (g == 'props' or all(s.S.get((c, k), True) in (True, None) and s.S.get((c, k), True) is not None for k in ('props', 'fac')))
    def pick(s):
        for c in s.O:
            for g in STAGE:
                if s.S.get((c, g)) is False and s.ready(c, g): return c, g                       # False: まだ, 0: 作業中, True: 済み, None: 失敗
        return None
    def loop(s):
        while True:
            with s.cv:
                while True:
                    if s.fin == len(s.B): return
                    q = s.pick() if s.used < s.n and not s.urgent else None
                    if q: break
                    s.cv.wait(5); s.close()
                c, g = q; s.S[c, g] = 0; s.used += 1
            ok, t = False, 0
            try: ok, t = step(g, *c, s.out)
            finally:
                with s.cv:
                    s.used -= 1; s.S[c, g] = True if ok else None; s.T.setdefault(c, {})[g] = t if ok else f'FAIL {t}'
                    if g == STAGE[-1] or not ok: s.cnt += ok and g == STAGE[-1]; print(s.cnt, s.tot, c, s.T[c], round(time.time() - s.t0), 's', flush=True)
                    s.close(); s.cv.notify_all()
            tidy()
    def close(s):
        """できあがったまとまりを数える（失敗した升は、とばす）"""
        while s.fin < s.open:
            bad = {c for (c, g), v in s.S.items() if v is None}
            if any(s.S[c, STAGE[-1]] not in (True, None) and c not in bad for c in s.B[s.fin][1]): return
            s.fin += 1; print('BLOCK', s.fin - 1, 'done', round(time.time() - s.t0), 's', flush=True); s.cv.notify_all()
    def run(s):
        def safe(f):
            try: f()
            except BaseException: import traceback; traceback.print_exc(); print('FLOW ERROR', flush=True); os._exit(3)
        threading.Thread(target=watch, daemon=True).start(); th = [threading.Thread(target=safe, args=(f,)) for f in [s.ahead] + [s.loop] * 6]
        for t in th: t.start(); time.sleep(1)
        for t in th: t.join()

if __name__ == '__main__':
    n, cx, cy, R = int(sys.argv[2]), *map(float, sys.argv[3:6])
    if sys.argv[1] == 'pre': pre(n, cx, cy, R)
    else: main(n, cx, cy, R, sys.argv[6] if len(sys.argv) > 6 else OUT + '/game/t')
