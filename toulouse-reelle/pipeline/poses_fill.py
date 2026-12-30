"""並木の下などで空の線に合わせられなかった撮影車（Mosaic X）の写真を、同じ日の近い時刻の写真のずれで直して使えるようにする。
撮影車のもとの位置と向きは正確で、残るずれは日と時間帯でほぼ同じ（ほかの列の写真の中央値を足すと、誤差の中央値は 10 cm・0.12°）。
使い方: python3 poses_fill.py   （poses_smooth.py のあと。final.json を書きかえる。もとは final_nofill.json）"""
import sys, os, json, shutil, numpy as np
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import *
import panolib as PL, pose as PO, poses_smooth as PS

def main(lim=.32):
    P = PL.panos(); M = P['M']; R = [r for r in PS.load_raw() if r['kind'] == 'X']; f = OUT + '/pose/final.json'; F = json.load(open(f)); T = np.array([np.datetime64(str(M[P['idx'][r['id']]]['t'])[:19]).astype('datetime64[s]').astype(np.int64) for r in R])
    e = np.array([F[r['id']]['e'] if r['id'] in F else [0] * 6 for r in R]); us = np.array([max(F[r['id']]['us'][:2]) if r['id'] in F else 9. for r in R]); ok = np.array([r['id'] in F and F[r['id']]['good'] and PS.quality(r) for r in R]) & (us < .3); n = k_ = 0; O = []
    for i, r in enumerate(R):
        if us[i] < lim: continue
        for w in (600, 1800, 43200):
            k = ok & (np.abs(T - T[i]) < w)
            if k.sum() >= 5: break
        if k.sum() < 5: k_ += 1; continue
        m = np.median(e[k], 0); m[5] = m[5]; C = np.array(r['C0']) + m[:3]; Rm = PO.small_rot(*m[3:]) @ rot_pano(*r['hpr']); F[r['id']] = dict(C=C.round(4).tolist(), R=Rm.round(7).ravel().tolist(), good=False, med=9.9, fr=0., us=[.2, .2, .04, .3, .12, .12], e=m.round(3).tolist(), dif=[0] * 6, kind='X', fill=1); n += 1; O.append((r['C0'][0] - E0, r['C0'][1] - N0))
    if not os.path.exists(OUT + '/pose/final_nofill.json'): shutil.copy(f, OUT + '/pose/final_nofill.json')
    json.dump(F, open(f + '.tmp', 'w')); os.replace(f + '.tmp', f); json.dump(O, open(OUT + '/pose/filled.json', 'w')); print('filled', n, 'no neighbour', k_, 'of', len(R)); return O

if __name__ == '__main__': main()
