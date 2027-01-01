"""ページ用のフォルダを組み立てる: web/ の中身 + 街のデータ。
500 m 四方（タイル 16 枚）ごとに 1 つのファイル b{I}_{J}.webp（小さな絵 + 追加のかたまり TLSE）にする。中身はタイルごとに 2 つ: 「k」= 遠くから見る分、「k+」= 近くへ来た時だけ開く分。
TLSE = 一覧 JSON の長さ(u32) + 一覧 {名前: [始まり, 長さ]} + 中身の並び。1 つの中身は gzip（見出し JSON の長さ u32 + 見出し + 列の並び）。
列は、いちばん小さくなる並べ方を選ぶ（印: d = となりとの差、z = 差の符号を下の bit へ、p = 上下のバイトを分けるだけ、r = そのまま、h = 三角形の番号を「いちばん大きい番号からの差」で、g = 高さの格子からの差）。
使い方: python3 emballer.py <タイルのフォルダ> <出力（新しいフォルダ）>"""
import sys, os, json, gzip, zlib, struct, shutil, numpy as np, cv2
import base64
from concurrent.futures import ProcessPoolExecutor
import alleger as AL
TY = dict(i1='<i1', u1='<u1', i2='<i2', u2='<u2', i4='<i4', u4='<u4', f4='<f4')
LOIN = ('L.', 'toit.', 'eau.', 'dk.', 'h.', 'far.', 'sky.', 'g.', 'arb.')
def split(y): return y.astype('<u2').view(np.uint8).reshape(-1, 2).T.tobytes()
def hwm(x):
    h = 0; o = np.empty(len(x), np.int64)
    for i, v in enumerate(x.tolist()):
        o[i] = h - v
        if v >= h: h = v + 1
    return o
def col(x, k):
    """(印, 中身)"""
    if k.endswith('.i') or k.endswith('.px'):
        if x.dtype.itemsize == 4 or k.endswith('.px'): pass
        else: o = ((hwm(x) + 32768) & 65535) - 32768; return 'h', split(((o << 1) ^ (o >> 63)) & 65535)
    if x.dtype.itemsize == 1: return min((('r', x.tobytes()), ('d', np.diff(x.view(np.uint8), prepend=np.uint8(0)).tobytes())), key=lambda q: len(zlib.compress(q[1], 6)))
    if x.dtype.itemsize == 4: return 'r', x.tobytes()
    y = np.diff(x.astype(np.int64), prepend=0); y = ((y + 32768) & 65535) - 32768; return min((('d', split(y & 65535)), ('z', split(((y << 1) ^ (y >> 63)) & 65535)), ('p', split(x.astype(np.int64) & 65535))), key=lambda q: len(zlib.compress(q[1], 6)))
def lire(p):
    b = gzip.decompress(open(p, 'rb').read()); n = struct.unpack('<I', b[:4])[0]; J = json.loads(b[4:4 + n]); return J, {k: np.frombuffer(b, TY[t], c, 4 + n + o) for k, (o, c, t) in J.pop('a').items()}
def paquet(head, A):
    ix = {}; D = []; o = 0
    for k, x in A.items():
        m, q = col(x, k) if not isinstance(x, tuple) else x[:2]; ix[k] = [o, int(x.size) if not isinstance(x, tuple) else x[2], (x.dtype.str[1:] if not isinstance(x, tuple) else x[3]) + m]; D.append(q); o += len(q)
    h = json.dumps({**head, 'a': ix}, separators=(',', ':')).encode(); return gzip.compress(struct.pack('<I', len(h)) + h + b''.join(D), 9, mtime=0)
def png(a): return ('r', (q := cv2.imencode('.png', a, [cv2.IMWRITE_PNG_COMPRESSION, 9])[1].tobytes()), len(q), 'u1')
def tuile(p):
    J, A = lire(p); n = J['n']; h = A['h.h'].reshape(n, n).astype(np.int64)
    if 'png.d' in A:                                                           # 地面の図: 空の見え方は 0.5 m・64 段、種類と向きは 0.25 m
        im = cv2.imdecode(A.pop('png.d'), 1); g, d = im[..., 2], im[..., 1]; A['sky.d'] = png(cv2.resize(im[..., 0], (250, 250), interpolation=cv2.INTER_AREA) >> 2); A['g.d'] = png(g); d = np.where((g >= 11) & (g <= 13), d, 0)
        if d.any(): A['dir.d'] = png(d)
    for k in ('toit', 'near'): A.pop(k + '.u', None)                            # 屋根の模様の座標は、向きから計算できる
    for k in ('N.pa', 'L.pa', 'toit.c', 'near.c'):
        if k in A: x = A[k]; A[k] = (np.minimum(255, (x.astype(int) + 2) // 4 * 4)).astype(np.uint8) if k[1:] == '.pa' else x
    q = np.diff(h, axis=0, prepend=0); q = np.diff(q, axis=1, prepend=0).ravel(); A['h.h'] = ('q', split(((q << 1) ^ (q >> 63)) & 65535), n * n, 'i2')
    P, I = AL.simplifie(A['sol.p'].reshape(3, -1).T, A['sol.i'], .02); P = P.T.astype(np.int64); A['sol.i'] = I.astype(np.uint16); z = P[1] - h[np.clip(-P[2] // 100, 0, n - 1), np.clip(P[0] // 100, 0, n - 1)]; A['sol.p'] = np.concatenate([P[0], P[2]]).astype(np.int16); A['sol.z'] = (((z << 1) ^ (z >> 63)) & 65535).astype(np.uint16)
    R = [base64.b64decode(q[9] + '=' * (-len(q[9]) % 4)) for q in J['tr']]; kb = [np.array(k).reshape(-1, 4) for k in J.pop('kb')]                # 木の升目・縁石の線は、文字でなく数の列にする
    if R: A['arb.d'] = np.frombuffer(b''.join(R), np.uint8); J['tr'] = [[*q[:9], len(r), *q[10:]] for q, r in zip(J['tr'], R)]
    if kb: A['kb.d'] = np.concatenate(kb).T.ravel().astype(np.int16)
    loin = {k: v for k, v in A.items() if k.startswith(LOIN)}; pres = {k: v for k, v in A.items() if k not in loin}; return paquet(J, loin), paquet(dict(n=n, kb=[len(k) for k in kb]), pres)
MINI = cv2.imencode('.webp', np.full((2, 2, 3), 128, np.uint8), [cv2.IMWRITE_WEBP_QUALITY, 50])[1].tobytes()
def boite(f, R):
    ix = {}; o = 0
    for k, b in R: ix[k] = [o, len(b)]; o += len(b)
    j = json.dumps(ix, separators=(',', ':')).encode(); j += b' ' * (-len(j) % 4); q = struct.pack('<I', len(j)) + j + b''.join(b for _, b in R); a = MINI + b'\0' * (len(MINI) & 1); c = b'TLSE' + struct.pack('<I', len(q)) + q + b'\0' * (len(q) & 1)
    open(f, 'wb').write(b'RIFF' + struct.pack('<I', len(a) - 8 + len(c)) + a[8:] + c)
def bloc(a):
    src, f, L = a; R = []
    for k in L: x, y = tuile(f'{src}/t{k}.bin'); R += [(k, x), (k + '+', y)]
    boite(f, R); return os.path.getsize(f), sum(len(b) for k, b in R if k[-1] == '+')
if __name__ == '__main__':
    src, out = sys.argv[1:3]; web = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'web')
    if os.path.exists(out): sys.exit('出力のフォルダがもうあります: ' + out)
    shutil.copytree(web, out); os.makedirs(out + '/ville'); ix = json.load(open(src + '/index.json')); json.dump(ix, open(out + '/ville/index.json', 'w'), ensure_ascii=False, separators=(',', ':')); G = {}
    for k in ix['t']: i, j = map(int, k.split('_')); G.setdefault((i // 4, j // 4), []).append(k)
    for e in ('fond.webp',):
        if os.path.exists(f'{src}/{e}'): shutil.copyfile(f'{src}/{e}', f'{out}/ville/{e}')
    with ProcessPoolExecutor(int(os.environ.get('NP', 4))) as P: S = list(P.map(bloc, [(src, f'{out}/ville/b{I}_{J}.webp', L) for (I, J), L in G.items()]))
    print(len(ix['t']), 'tuiles', len(S), 'fichiers', round(sum(a for a, _ in S) / 1e6, 2), 'MB（近くの分', round(sum(b for _, b in S) / 1e6, 2), 'MB）, いちばん大きい', round(max(a for a, _ in S) / 1e6, 2), 'MB')
