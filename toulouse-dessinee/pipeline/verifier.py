"""新しい書式の検算: 列ごとに、書いて読み直した値が元と同じか（読む側 web/js/code.js を node で動かして比べる）
使い方: python3 verifier.py <タイルのフォルダ> <組み立てたページのフォルダ> <i_j> …"""
import sys, os, json, subprocess, zlib, tempfile, numpy as np
import emballer as E
JS = "import fs from 'fs';const m=await import(process.argv[1]);for(const a of process.argv.slice(2)){const [f,k]=a.split('|'),b=fs.readFileSync(f),B=m.boite(b.buffer.slice(b.byteOffset,b.byteOffset+b.length));const O={};for(const q of [k,k+'+']){const r=await m.ouvre(B,q);for(const n in r.A){const v=r.A[n];let h=0;for(let i=0;i<v.length;i++)h=(h*31+(v[i]&65535))%1000000007;O[n]=[v.length,h];}}console.log(JSON.stringify([k,O]));}"
def h(v):
    r = 0
    for a in (v.astype(np.int64) & 65535).tolist(): r = (r * 31 + a) % 1000000007
    return [len(v), r]
if __name__ == '__main__':
    src, out, *K = sys.argv[1:]; js = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'web', 'js', 'code.js'); A = [f"{out}/ville/b{int(k.split('_')[0]) // 4}_{int(k.split('_')[1]) // 4}.webp|{k}" for k in K]
    R = subprocess.run(['node', '--input-type=module', '-e', JS, 'file://' + os.path.abspath(js), *A], capture_output=True, text=True); print(R.stderr[:400]); mal = 0
    for l in R.stdout.splitlines():
        k, O = json.loads(l); _, B = E.lire(f'{src}/t{k}.bin')
        for n, v in B.items():
            if n in O and n not in ('sol.p', 'sol.i', 'N.pa', 'L.pa') and O[n] != h(v): mal += 1; print('ちがう', k, n, O[n], h(v)[:1])
        print(k, len(O), '列を確認')
    sys.exit(mal > 0)
