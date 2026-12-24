"""公開用のフォルダを組み立てる（ゲーム本体 + 街のデータ）。
使い方: python3 site.py build <街のデータ> <出力> <半径 m>       半径の外のタイルは入れない
        python3 site.py plan  <出力> [前に送った一覧.json]       1 回の送信（256 個・64 MB まで）ごとに分けて表示"""
import sys, os, re, json, glob, math, shutil, hashlib, struct
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import fmt as FM
HERE = os.path.dirname(os.path.abspath(__file__)); WEB = os.path.join(HERE, '..', 'web')

def put(a, b):
    os.makedirs(os.path.dirname(b), exist_ok=True)
    if os.path.exists(b): os.remove(b)
    shutil.copyfile(a, b)                                                                  # 公開の道具は、ハードリンクのファイルを受けつけない

def bundle(L):
    """1 升ぶんの細かい絵を 1 個のファイルに: 1 枚目をふつうの WebP として先頭に置き、残りは RIFF の追加のかたまり「TLSE」に入れる（ふつうの WebP としても開ける）。
    TLSE = 一覧 JSON の長さ(u32) + 一覧 {名前: [始まり, 長さ]} + 絵の並び。1 枚目の始まりは -1（ファイルの先頭から）"""
    B = [open(f, 'rb').read() for f in L]; a = B[0]; n8 = 8 + struct.unpack('<I', a[4:8])[0]; a = a[:n8]; ix = {os.path.basename(L[0])[:-5]: [-1, len(a)]}; o = 0
    for f, b in zip(L[1:], B[1:]): ix[os.path.basename(f)[:-5]] = [o, len(b)]; o += len(b)
    j = json.dumps(ix, separators=(',', ':')).encode(); j += b' ' * (-len(j) % 4); q = struct.pack('<I', len(j)) + j + b''.join(B[1:]); c = b'TLSE' + struct.pack('<I', len(q)) + q + b'\0' * (len(q) & 1); a += b'\0' * (len(a) & 1)
    return b'RIFF' + struct.pack('<I', len(a) - 8 + len(c)) + a[8:] + c

def build(src, out, R):
    if os.path.exists(out): shutil.rmtree(out)
    for r, _, F in os.walk(WEB):
        for f in F:
            if f.endswith('.txt'): continue
            p = os.path.join(r, f); q = os.path.join(out, os.path.relpath(p, WEB)); os.makedirs(os.path.dirname(q), exist_ok=True); shutil.copyfile(p, q)
    FM.index(src, R); ix = json.load(open(src + '/index.json')); T = ix['tiles']; d = out + '/city'; cells = {FM.cid(*map(int, k.split('_'))) for k in T}
    for c in cells:                                                                        # 小さい絵は形の JSON に入れて、ファイルの数をへらす（index.json の one）
        import base64; os.makedirs(d, exist_ok=True); t = open(f'{src}/{c}.json').read(); w = base64.b64encode(open(f'{src}/{c}.webp', 'rb').read()).decode(); open(f'{d}/{c}.json', 'w').write(t[:-1] + ',"w":"' + w + '"}')
    G = {}
    for k in T: G.setdefault(FM.cid(*map(int, k.split('_'))), []).extend(sorted(glob.glob(f'{src}/t{k}.webp') + glob.glob(f'{src}/t{k}[a-z].webp')))
    for c, L in G.items():
        if L: open(f'{d}/w{c[1:]}.webp', 'wb').write(bundle(L))
    for k in ix['far']: put(f'{src}/f{k}.json', f'{d}/f{k}.json')
    for f in ['index.json', 'city.json', 'hz.json', 'hz.webp', 'cmp.json', 'mons.json', 'capi.json', 'capi.webp'] + [os.path.relpath(p, src) for p in glob.glob(src + '/map/*.webp') + glob.glob(src + '/lib_*.webp') + glob.glob(src + '/cmp/*.webp')]:
        if os.path.exists(f'{src}/{f}'): put(f'{src}/{f}', f'{d}/{f}')
    q = f'{d}/index.json'; ix['one'] = ix['box'] = 1; os.remove(q); json.dump(ix, open(q, 'w'), separators=(',', ':'))
    n = [(os.path.getsize(os.path.join(r, f))) for r, _, F in os.walk(out) for f in F]; print('files', len(n), 'MB', round(sum(n) / 1e6, 1))

def plan(out, sent=None, NF=256, NB=60 << 20):
    """送る順: 小さい共通のもの → 街のデータ（中心から）。中身が前と同じものは省く"""
    old = json.load(open(sent)) if sent and os.path.exists(sent) else {}; L = []; H = {}
    for r, _, F in os.walk(out):
        for f in F:
            p = os.path.join(r, f); a = os.path.relpath(p, out); m = re.fullmatch(r'city/([cwf])(-?\d+)_(-?\d+)[a-z]?\.\w+', a); s = os.path.getsize(p); h = hashlib.sha1(open(p, 'rb').read()).hexdigest()[:16]; H[a] = h
            if old.get(a) == h: continue
            u = {'c': 250, 'w': 250, 'f': 500}[m[1]] if m else 0; k = (1, math.hypot((int(m[2]) + .5) * u, (int(m[3]) + .5) * u)) if m else (0, 0); L.append((k, a, p, s))
    L.sort(); B = [[]]; n = 0
    for k, a, p, s in L:
        if len(B[-1]) >= NF or n + s > NB: B.append([]); n = 0
        B[-1].append((a, p, s)); n += s
    json.dump(H, open(out.rstrip('/') + '.sent.json', 'w')); return B

if __name__ == '__main__':
    if sys.argv[1] == 'build': build(sys.argv[2], sys.argv[3], float(sys.argv[4]))
    else:
        B = plan(sys.argv[2], sys.argv[3] if len(sys.argv) > 3 else None)
        for i, b in enumerate(B): print(i, len(b), round(sum(s for *_, s in b) / 1e6, 1), 'MB'); json.dump([dict(**{'as': a}, path=os.path.abspath(p)) for a, p, _ in b], open(f'{sys.argv[2].rstrip("/")}.{i}.json', 'w'), separators=(',', ':'))
