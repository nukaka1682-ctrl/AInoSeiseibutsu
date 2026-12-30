"""位置合わせのまちがい（通りの先の、よく似た空の線に合ってしまった写真など）を外す。posecheck.py が出した「建物の足元の線との食いちがい」と、
空の線の合い方（fr = 合っている割合）、GPS の値からのずれ（e）をいっしょに見て、怪しい写真を「位置が決まっていない写真」に戻す（位置と向きは記録された値に戻す）。
そのあと  poses_link.py match2 <並列> → poses_link.py apply  で、となりの写真との見くらべによって決め直す。
使い方: python3 posefix.py [apply] [again]    → $OUT/pose/bad.json [写真の名前…]
見て確かめたこと（写真に足元の線と空の線を重ねて 60 枚）: 足元の線の食いちがいだけでは決められない（塀・門・歩道・バスを「建物」と読むため）。空の線が 65 % 以上合う写真は、食いちがいが大きくても位置は正しい。"""
import sys, os, json, glob, math, shutil
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import numpy as np
from common import *

DIR = 'check2' if 'again' in sys.argv else 'check'                                             # again = 位置を直した写真だけ（前に外した写真はそのまま）

def table():
    D = {}
    for f in glob.glob(f'{OUT}/pose/{DIR}/*_*.json'): D.update(json.load(open(f)))
    return D

def wrong(p, v, high):
    """p = final.json の 1 枚、v = posecheck の 1 行 [食いちがい, 建物の中に地面, 道に建物, 数, 数, …]"""
    if p.get('link') or p.get('fill') or p.get('kind') == 'X' or not p.get('good') or 'e' not in p: return False
    fr, e, yw = p['fr'], math.hypot(*p['e'][:2]), abs(p['e'][3]); s, a, _, ni = v[:4]
    if a > .25 and ni > 25 and fr < .62 and not high: return True
    if a > .6 and ni > 60 and not high: return True
    return fr < .48 and e > 4.5 or fr < .42 and s > .25 or fr < .5 and yw > 17 and s > .2

if __name__ == '__main__':
    fs = [OUT + '/pose/final.json', OUT + '/pose/final_nolink.json']; J = json.load(open(fs[0])); T = table(); L = []
    for i, v in T.items():
        if i not in J: continue
        C = J[i]['C']; g = float(ground_at(np.array([C[0]]), np.array([C[1]]))[0]); high = C[2] - g > 4.5                    # 橋の上: 地面（橋を除いた標高）よりずっと高い
        if wrong(J[i], v, high): L.append(i)
    print('checked', len(T), 'usable', sum(1 for i in T if i in J and J[i].get('good')), 'wrong', len(L), {k: sum(J[i]['kind'] == k for i in L) for k in ('Max', 'osm', 'imaj', 'oth')})
    old = json.load(open(OUT + '/pose/bad.json')) if DIR == 'check2' else []; json.dump(sorted(set(L) | set(old)), open(OUT + '/pose/bad.json', 'w'))
    if 'apply' in sys.argv:
        import poses_smooth as PS
        raw = {r['id']: r for r in PS.load_raw()}
        for f in fs:
            if not os.path.exists(f): continue
            K = json.load(open(f)); n = 0; shutil.copy(f, f[:-5] + ('_nofix2.json' if DIR == 'check2' else '_nofix.json'))
            for i in L:
                if i not in K or i not in raw: continue
                r = raw[i]; K[i].update(C=[float(c) for c in r['C0']], R=[float(c) for c in rot_pano(*r['hpr']).ravel()], us=[3., 3., .3, 8., 2., 2.], good=False, bad=1); n += 1
            json.dump(K, open(f + '~', 'w')); os.replace(f + '~', f); print(os.path.basename(f), n)
