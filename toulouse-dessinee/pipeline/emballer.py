"""ページ用のフォルダを組み立てる: web/ の中身 + 街のデータ。
タイル（.bin）は、ページの置き場が配れる JSON に入れ直す: {"z": gzip を base64 にした文字}。
中の整数の列は、となりとの差にして、下位バイトと上位バイトを分けてから縮める（3〜4 割小さくなる）。読む側は web/js/atelier.js の lire()。
使い方: python3 emballer.py <タイルのフォルダ> <出力（新しいフォルダ）>"""
import sys, os, json, gzip, zlib, base64, struct, shutil, numpy as np
from concurrent.futures import ProcessPoolExecutor
TY = dict(i1=np.int8, u1=np.uint8, i2='<i2', u2='<u2', i4='<i4', u4='<u4', f4='<f4')
def tuile(a):
    s, d = a; b = open(s, 'rb').read(); b = gzip.decompress(b) if b[:2] == b'\x1f\x8b' else b; n = struct.unpack('<I', b[:4])[0]; J = json.loads(b[4:4 + n]); D = []; o = 0; A = {}
    for k, (at, c, t) in J['a'].items():
        x = np.frombuffer(b, TY[t], c, 4 + n + at); w = x.itemsize
        if t in ('i2', 'u2', 'i4', 'u4'): y = np.diff(x.astype(np.int64), prepend=0); y = (y << 1) ^ (y >> 63) if t[1] == '4' else y; z = (y & (2 ** (8 * w) - 1)).astype(f'<u{w}'); q = z.view(np.uint8).reshape(-1, w).T.tobytes(); t = t + 'd'
        else: q = x.tobytes()
        A[k] = [o, c, t]; D.append(q); o += len(q)
    J['a'] = A; h = json.dumps(J, separators=(',', ':')).encode(); z = gzip.compress(struct.pack('<I', len(h)) + h + b''.join(D), 9, mtime=0); open(d, 'w').write(json.dumps(dict(z=base64.b64encode(z).decode()))); return len(z)
if __name__ == '__main__':
    src, out = sys.argv[1:3]; web = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'web')
    if os.path.exists(out): sys.exit('出力のフォルダがもうあります: ' + out)
    shutil.copytree(web, out); os.makedirs(out + '/ville'); shutil.copyfile(src + '/index.json', out + '/ville/index.json'); L = [(f'{src}/{f}', f'{out}/ville/{f[:-4]}.json') for f in sorted(os.listdir(src)) if f.endswith('.bin')]
    with ProcessPoolExecutor(4) as P: S = list(P.map(tuile, L))
    print(len(L), 'tuiles', round(sum(os.path.getsize(a) for a, _ in L) / 1e6, 1), 'MB ->', round(sum(S) / 1e6, 1), 'MB（文字にすると', round(sum(os.path.getsize(d) for _, d in L) / 1e6, 1), 'MB）')
