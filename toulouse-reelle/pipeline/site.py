"""公開用のフォルダを組み立てる（ゲーム本体 + 街のデータ）。
公開ページの置き場は 2 つ: 版のファイル（合計 256 MiB まで）と、アップロード領域（1 GiB・5000 個まで。ページからは /_blob/<番号> で読む）。
使い方: python3 site.py build <街のデータ> <出力> <半径 m> [up]     半径の外のタイルは入れない。up を付けると、大きい絵をアップロード用の <出力>.up へ分ける
        python3 site.py plan  <出力> [前に送った一覧.json]          1 回の送信ごとに分けて一覧を書く（版: 256 個・60 MB <出力>.<n>.json、アップロード: 25 個・60 MB <出力>.up.<n>.json）
        python3 site.py ids   <出力> <会話の記録.jsonl>…            アップロードの返事から番号を拾い、目次（city/index.json の id）に書く"""
import sys, os, re, json, glob, math, shutil, hashlib, struct, zlib, base64
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import fmt as FM
HERE = os.path.dirname(os.path.abspath(__file__)); WEB = os.path.join(HERE, '..', 'web'); VER, UPL = int(os.environ.get('VERMB', 250)) << 20, 1020 << 20
rd = lambda p: open(p, 'rb').read(); jd = lambda o: json.dumps(o, separators=(',', ':'))

def put(a, b):
    os.makedirs(os.path.dirname(b), exist_ok=True)
    if os.path.exists(b): os.remove(b)
    shutil.copyfile(a, b)                                                                  # 公開の道具は、ハードリンクのファイルを受けつけない

def box(n0, a, R):
    """1 つのファイルにまとめる: 1 枚目 a（ふつうの WebP）を先頭に置き、残り R = [(名前, 中身)] は RIFF の追加のかたまり「TLSE」に入れる（ふつうの WebP としても開ける）。
    TLSE = 一覧 JSON の長さ(u32) + 一覧 {名前: [始まり, 長さ]} + 中身の並び。1 枚目の始まりは -1（ファイルの先頭から）。読む側は web/js/box.js"""
    a = a[:8 + struct.unpack('<I', a[4:8])[0]]; ix = {n0: [-1, len(a)]}; o = 0
    for f, b in R: ix[f] = [o, len(b)]; o += len(b)
    j = jd(ix).encode(); j += b' ' * (-len(j) % 4); q = struct.pack('<I', len(j)) + j + b''.join(b for _, b in R); c = b'TLSE' + struct.pack('<I', len(q)) + q + b'\0' * (len(q) & 1); a += b'\0' * (len(a) & 1)
    return b'RIFF' + struct.pack('<I', len(a) - 8 + len(c)) + a[8:] + c

def unbox(b):
    """box の逆（確かめ用）"""
    o = 12; end = 8 + struct.unpack('<I', b[4:8])[0]
    while b[o:o + 4] != b'TLSE': n = struct.unpack('<I', b[o + 4:o + 8])[0]; o += 8 + n + (n & 1)
    n = struct.unpack('<I', b[o + 8:o + 12])[0]; ix = json.loads(b[o + 12:o + 12 + n]); at = o + 12 + n
    return {k: b[at + s:at + s + m] if s >= 0 else b'RIFF' + struct.pack('<I', m - 8) + b[8:m] for k, (s, m) in ix.items()}

def flat(o): z = zlib.compressobj(9, zlib.DEFLATED, -15, 9); return z.compress(jd(o).encode()) + z.flush()

def far(k):
    m = re.fullmatch(r'([cwfpqr])(-?\d+)_(-?\d+)(?:_\d+)?', k); u = dict(f=500, p=500, q=500, r=1000).get(m[1], 250); return math.hypot((int(m[2]) + .5) * u + 114, (int(m[3]) + .5) * u - 52)

def build(src, out, R, up=False):
    U = out.rstrip('/') + '.up'
    for q in (out, U):
        if os.path.exists(q): shutil.rmtree(q)
    for r, _, F in os.walk(WEB):
        for f in F:
            if f.endswith('.txt'): continue
            p = os.path.join(r, f); q = os.path.join(out, os.path.relpath(p, WEB)); os.makedirs(os.path.dirname(q), exist_ok=True); shutil.copyfile(p, q)
    FM.index(src, R); ix = json.load(open(src + '/index.json')); T = ix['tiles']; d = out + '/city'; os.makedirs(d, exist_ok=True); G = {}
    for k in sorted(T): G.setdefault(FM.cid(*map(int, k.split('_'))), []).append(k)
    for c, K in G.items():                                                                 # c = 形と小さい絵、w = 細かい絵
        J = json.load(open(f'{src}/{c}.json')); J['t'] = {k: J['t'][k] for k in K}; open(f'{d}/{c}.webp', 'wb').write(box('c', rd(f'{src}/{c}.webp'), [('j', flat(J))]))
        L = [p for k in K for p in sorted(glob.glob(f'{src}/t{k}.webp') + glob.glob(f'{src}/t{k}[a-z].webp'))]; N = [os.path.basename(p)[:-5] for p in L]
        if L: open(f'{d}/w{c[1:]}.webp', 'wb').write(box(N[0], rd(L[0]), [(n, rd(p)) for n, p in zip(N[1:], L[1:])]))
    for k in ix['far']: J = json.load(open(f'{src}/f{k}.json')); w = base64.b64decode(J.pop('im')); open(f'{d}/f{k}.webp', 'wb').write(box('c', w, [('j', flat(J))]))
    for f in ['city.json', 'hz.json', 'hz.webp', 'cmp.json', 'mons.json', 'capi.json', 'capi.webp'] + [os.path.relpath(p, src) for p in glob.glob(src + '/map/*.webp') + glob.glob(src + '/lib_*.webp') + glob.glob(src + '/cmp/*.webp')]:
        if os.path.exists(f'{src}/{f}'): put(f'{src}/{f}', f'{d}/{f}')
    ix['one'] = ix['box'] = 1; open(f'{d}/index.json', 'w').write(jd(ix)); size = lambda q: sum(os.path.getsize(os.path.join(r, f)) for r, _, F in os.walk(q) for f in F)
    if up:                                                                                 # 細かい絵 → 遠景 → 形（外から）の順に、アップロード領域へ移す
        os.makedirs(U); n = [size(out), 0]; L = {t: sorted((f[:-5] for f in os.listdir(d) if re.fullmatch(t + r'-?\d+_-?\d+\.webp', f)), key=far) for t in 'wfc'}
        for k in L['w'] + L['f'] + L['c'][::-1]:
            if k[0] == 'c' and n[0] <= VER: break
            s = os.path.getsize(f'{d}/{k}.webp'); os.rename(f'{d}/{k}.webp', f'{U}/{k}.webp'); n[0] -= s; n[1] += s
        print('版 %.0f MiB / 256   アップロード %.0f MiB / 1024  %d 個' % (n[0] / 2 ** 20, n[1] / 2 ** 20, len(os.listdir(U)))); assert n[0] <= VER and n[1] <= UPL, '入りきらない'
    n = [(os.path.getsize(os.path.join(r, f))) for r, _, F in os.walk(out) for f in F]; print('files', len(n), 'MB', round(sum(n) / 1e6, 1))

# ---------------------------------------------------------------- 半径 5 km 版（自分用）: 置き場 1 つ（256 MiB + 1 GiB）に入るように、細かい絵を AVIF にし、500 m ごとに 1 つのファイルへまとめる
ZMB = float(os.environ.get('ZMB', 31.2)); QC = int(os.environ.get('AVC', 0)); QI, QO, QF, QS = map(int, os.environ.get('AVQ', '46,46,40,9').split(','))                  # AVIF の質（内がわの細かい絵・外がわ・遠景）と、速さ
def ids(b):                                                                                # 木の升の番号（差）
    o = []; v = k = 0
    for c in base64.b64decode(b):
        v += (c & 127) << k
        if c & 128: k += 7
        else: o.append(v); v = k = 0
    return o

def slim(J):                                                                               # 木の升の番号を、1 文字 1 個の書き方にする（縮めたとき 15 % 小さい）。読む側は trees.js の ids
    for t in J['t'].values():
        for q in t.get('tr') or []:
            if len(q) > 9 and isinstance(q[9], str) and q[9][:1] != '~':
                s = ['~']
                for v in ids(q[9]):
                    while v > 45: s.append(chr(81 + v % 46)); v //= 46
                    s.append(chr(35 + v))
                q[9] = ''.join(s)
    return J

LZ = int(os.environ.get('LZ', 0))                                                          # 1: 形のデータを LZMA で縮め、小さい表の絵（PNG）も無劣化の WebP にする（5 km 版。読むのに少し手間がかかる）
def pack_json(J):
    if not LZ: return ('j', flat(J))
    import io, lzma, numpy as np; from PIL import Image
    for t in J.get('t', {}).values() if isinstance(J.get('t'), dict) else []:
        for k in ('A', 'M'):
            if isinstance(t, dict) and isinstance(t.get(k), str) and t[k]:
                im = Image.open(io.BytesIO(base64.b64decode(t[k]))); o = io.BytesIO(); im.save(o, 'WEBP', lossless=True, exact=True, method=4, quality=90); r = base64.b64encode(o.getvalue()).decode(); A = np.asarray(im); B = np.asarray(Image.open(io.BytesIO(o.getvalue())).convert(im.mode))
                if len(r) < len(t[k]) and A.shape == B.shape and (A == B).all(): t[k] = r
    b = jd(J).encode(); c = lzma.compress(b, format=lzma.FORMAT_ALONE, preset=9 | lzma.PRESET_EXTREME); return ('l', c[:5] + struct.pack('<Q', len(b)) + c[13:])

def avif(b, q):
    import cv2, numpy as np
    return cv2.imencode('.avif', cv2.imdecode(np.frombuffer(b, np.uint8), 1), [cv2.IMWRITE_AVIF_QUALITY, q, cv2.IMWRITE_AVIF_SPEED, QS])[1].tobytes()

def tiny():
    import cv2, numpy as np
    return cv2.imencode('.webp', np.full((8, 8, 3), 128, np.uint8), [1, 50])[1].tobytes()

def cell5(a):
    src, c, K, tmp = a; J = json.load(open(f'{src}/{c}.json')); J['t'] = {k: J['t'][k] for k in K}; s = rd(f'{src}/{c}.webp'); open(f'{tmp}/{c}', 'wb').write(box('x', tiny(), [('c', avif(s, QC)), pack_json(slim(J))]) if QC else box('c', s, [pack_json(slim(J))])); L = [p for k in K for p in sorted(glob.glob(f'{src}/t{k}.webp') + glob.glob(f'{src}/t{k}[a-z].webp'))]
    open(f'{tmp}/w{c[1:]}', 'wb').write(box('x', tiny(), [(os.path.basename(p)[:-5], avif(rd(p), QO if os.path.getsize(p) < 160000 else QI)) for p in L])); return c

def far5(a):
    src, k, tmp = a; J = json.load(open(f'{src}/f{k}.json')); w = base64.b64decode(J.pop('im')); open(f'{tmp}/f{k}', 'wb').write(box('x', tiny(), [('c', avif(w, QF)), pack_json(J)])); return k

def build5(src, out, R, n=4):
    from multiprocessing import Pool
    U, tmp = out.rstrip('/') + '.up', out.rstrip('/') + '.tmp'; [shutil.rmtree(q) for q in (out, U) if os.path.exists(q)]; os.makedirs(tmp, exist_ok=True); os.makedirs(U)
    for r, _, F in os.walk(WEB):
        for f in F:
            if not f.endswith('.txt'): put(os.path.join(r, f), os.path.join(out, os.path.relpath(os.path.join(r, f), WEB)))
    FM.index(src, R); ix = json.load(open(src + '/index.json')); d = out + '/city'; os.makedirs(d); G = {}
    for k in sorted(ix['tiles']): G.setdefault(FM.cid(*map(int, k.split('_'))), []).append(k)
    new = lambda f, *S: not os.path.exists(f'{tmp}/{f}') or any(os.path.getmtime(os.path.realpath(s)) > os.path.getmtime(f'{tmp}/{f}') for s in S)      # 前に作った分は使い回す
    with Pool(n) as p:
        for _ in p.imap_unordered(cell5, [(src, c, K, tmp) for c, K in G.items() if new('w' + c[1:], f'{src}/{c}.json')], chunksize=2): pass
        for _ in p.imap_unordered(far5, [(src, k, tmp) for k in ix['far'] if new('f' + k, f'{src}/f{k}.json')], chunksize=2): pass
    B = {}; sz = lambda n: os.path.getsize(f'{tmp}/{n}'); pk = {}
    for c in G: i, j = map(int, c[1:].split('_')); B.setdefault((i // 2, j // 2), []).append(c)
    P = []                                                                                 # (名前, 中身の名前)
    for (i, j), C in B.items():
        W = ['w' + c[1:] for c in C]; s = sum(map(sz, C)); w = sum(map(sz, W))
        if s + w < 4.5e6: P.append((f'p{i}_{j}', C + W)); continue
        P.append((f'p{i}_{j}', C)); g = [[]]
        for q in W:
            if g[-1] and sum(map(sz, g[-1])) + sz(q) > 3.6e6: g.append([])
            g[-1].append(q)
        P += [(f'q{i}_{j}_{n_}', q) for n_, q in enumerate(g)]
    F = {}
    for k in ix['far']: i, j = map(int, k.split('_')); F.setdefault((i // 2, j // 2), []).append('f' + k)
    P += [(f'r{i}_{j}', C) for (i, j), C in F.items()]
    for n_, C in P: open(f'{d}/{n_}.webp', 'wb').write(box('x', tiny(), [(q, rd(f'{tmp}/{q}')) for q in C])); pk.update({q: n_ for q in C})
    pics = [os.path.relpath(p, src)[:-5] for p in sorted(glob.glob(src + '/map/*.webp') + glob.glob(src + '/cmp/*.webp'))]                                # 地図と見比べの写真も、まとめへ
    for f in ['city.json', 'hz.json', 'hz.webp', 'cmp.json', 'mons.json', 'capi.json', 'capi.webp'] + [os.path.relpath(p, src) for p in glob.glob(src + '/lib_*.webp')]:
        if os.path.exists(f'{src}/{f}'): put(f'{src}/{f}', f'{d}/{f}')
    ix['one'] = ix['box'] = 1; ix['pk'] = pk; open(f'{d}/index.json', 'w').write(jd(ix)); size = lambda q: sum(os.path.getsize(os.path.join(r, f)) for r, _, F in os.walk(q) for f in F); a = [size(out), 0]
    keep = set(open(out.rstrip('/') + '.keep').read().split()) if os.path.exists(out.rstrip('/') + '.keep') else set(); Z = pics[:]; D = dict(P); path = lambda q: f'{src}/{q}.webp' if '/' in q else f'{tmp}/{q}'; psz = lambda q: os.path.getsize(path(q))
    for k in sorted(D, key=lambda k: ('qrp'.index(k[0]), -far(k))):                          # 細かい絵 → 遠景 → 形（外から）の順に、アップロード領域へ移す
        if a[0] <= VER: break
        s = os.path.getsize(f'{d}/{k}.webp'); a[0] -= s
        if k in keep: os.rename(f'{d}/{k}.webp', f'{U}/{k}.webp'); a[1] += s                 # 1 つのファイルのまま、もう送った物
        else: os.remove(f'{d}/{k}.webp'); Z += D[k]; [pk.pop(q) for q in D[k]]
    mo = lambda q: (lambda i, j: sum((i >> b & 1) << 2 * b | (j >> b & 1) << 2 * b + 1 for b in range(8)))(*(int(v) + 64 for v in q[1:].split('_'))); t = tiny(); at = {}; g = []
    def flush():                                                                           # 約 30 MB の大きなまとめ。読む側は Range で一部分だけ取りよせる
        if not g: return
        n_ = len({v[0] for v in at.values()}); o = len(t) + 8; L = []
        for q in g: b = rd(path(q)); at[q] = [n_, o, len(b)]; o += len(b); L.append(b)
        b = b''.join(L); b += b'\0' * (len(b) & 1); f = f'{U}/z{n_}.webp'; open(f, 'wb').write(b'RIFF' + struct.pack('<I', len(t) + len(b)) + t[8:] + b'TLSE' + struct.pack('<I', len(b)) + b); g.clear()
    for q in sorted(Z, key=lambda q: (-1, 0) if '/' in q else ('wfc'.index(q[0]), mo(q))):
        if g and sum(map(psz, g)) + psz(q) > ZMB * 1e6: flush()
        g.append(q)
    flush(); ix['at'] = at; a[1] += sum(os.path.getsize(f'{U}/{f}') for f in os.listdir(U) if f[0] == 'z'); open(f'{d}/index.json', 'w').write(jd(ix))
    print('版 %.0f MiB / 256   アップロード %.0f MiB / 1024  %d 個   升 %d 遠景 %d' % (a[0] / 2 ** 20, a[1] / 2 ** 20, len(os.listdir(U)), len(G), len(ix['far']))); S = {t: sum(sz(q) for q in os.listdir(tmp) if q[0] == t) // 10 ** 6 for t in 'cwf'}; print('MB', S); assert a[0] <= VER and a[1] <= UPL, '入りきらない'

def cut(L, NF, NB=60 << 20):
    B = [[]]; n = 0
    for a, p, s in L:
        if len(B[-1]) >= NF or n + s > NB: B.append([]); n = 0
        B[-1].append((a, p, s)); n += s
    return B if B[0] else []

def plan(out, sent=None):
    """送る順: 街のデータ（中心から）→ 小さい共通のもの・ページ（最後に入れかわる）。中身が前と同じものは省く"""
    old = json.load(open(sent)) if sent and os.path.exists(sent) else {}; L = []; H = {}
    for r, _, F in os.walk(out):
        for f in F:
            p = os.path.join(r, f); a = os.path.relpath(p, out); m = re.fullmatch(r'city/([cwfpqr]-?\d+_-?\d+(?:_\d+)?)\.\w+', a); h = hashlib.sha1(rd(p)).hexdigest()[:16]; H[a] = h
            if old.get(a) != h: L.append(((0, far(m[1])) if m else (1, 0), a, p, os.path.getsize(p)))
    json.dump(H, open(out.rstrip('/') + '.sent.json', 'w')); L.sort(); return cut([q[1:] for q in L], 256)

def known(logs):
    """会話の記録から、アップロードの返事（中身の sha256 → 番号）を拾う"""
    K = {}
    for l in logs:
        for s in open(l, errors='replace'):
            if 'opaque_id' not in s: continue
            for m in re.finditer(r'"opaque_id":"([0-9a-f]{32})"(?:(?!opaque_id).)*?"sha256":"([0-9a-f]{64})"', s.replace('\\"', '"')): K[m[2]] = m[1]
    return K

if __name__ == '__main__':
    a, out = sys.argv[1], sys.argv[3 if sys.argv[1] in ('build', 'build5') else 2].rstrip('/')
    for q in glob.glob(out + '.*.json') if a in ('build', 'build5', 'plan') else []:
        if re.fullmatch(re.escape(out) + r'(\.up)?\.\d+\.json', q): os.remove(q)
    if a == 'build5': build5(sys.argv[2], out, float(sys.argv[4]))
    elif a == 'build': build(sys.argv[2], out, float(sys.argv[4]), 'up' in sys.argv[5:])
    elif a == 'plan':
        for i, b in enumerate(plan(out, sys.argv[3] if len(sys.argv) > 3 else None)): print('版', i, len(b), round(sum(s for *_, s in b) / 1e6, 1), 'MB'); open(f'{out}.{i}.json', 'w').write(jd([dict(**{'as': a}, path=os.path.abspath(p)) for a, p, _ in b]))
        U = out + '.up'; K = known(glob.glob(os.environ['TLOG'])) if 'TLOG' in os.environ else {}; L = [(f, f'{U}/{f}', os.path.getsize(f'{U}/{f}')) for f in sorted(os.listdir(U), key=lambda f: ('wfcqrpz'.index(f[0]), int(f[1:-5]) if f[0] == 'z' else far(f[:-5])))] if os.path.isdir(U) else []
        for i, b in enumerate(cut([q for q in L if hashlib.sha256(rd(q[1])).hexdigest() not in K], 25)): print('アップロード', i, len(b), round(sum(s for *_, s in b) / 1e6, 1), 'MB'); open(f'{out}.up.{i}.json', 'w').write(jd([dict(name=a, path=os.path.abspath(p)) for a, p, _ in b]))
    elif a == 'ids':
        K = known(sys.argv[3:]); U = out + '.up'; I = {f[:-5]: K.get(hashlib.sha256(rd(f'{U}/{f}')).hexdigest()) for f in sorted(os.listdir(U))}; no = [k for k, v in I.items() if not v]; q = out + '/city/index.json'; ix = json.load(open(q)); ix['id'] = {k: v for k, v in I.items() if v}; open(q, 'w').write(jd(ix)); print('番号', len(ix['id']), 'まだ', len(no), no[:5])
