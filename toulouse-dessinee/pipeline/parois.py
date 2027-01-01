"""測定票（releve.py）のとおりに、壁 1 枚を部品で描く。窓・扉・店・日よけ・バルコニー・帯は、写真で見えた所に見えた色と形で置く。でたらめな飾りは足さない。
写真に写っていない所だけ、同じ壁の窓の並びを続けて補う。"""
import math, json, os, zlib, difflib, unicodedata, numpy as np, shapely, shapely.geometry as sg
import teintes as TE
from monuments import porte, polys, tri
W = os.environ['WORK']; E0, N0 = 574000, 6279000
rnd = lambda *k: zlib.crc32(repr(k).encode()) / 2 ** 32
WL_ = np.array([.8, 1.2, 1.2]); de = lambda a, b: float(np.linalg.norm((np.asarray(a, float) - np.asarray(b, float)) * WL_))
rgb = lambda q: np.array(TE.rgb(np.clip(q, [2, -60, -60], [96, 70, 80])))

# ---------------------------------------------------------------- 色: 写真の色 → 日なたで見た時の色
import cv2
def lin(q): return np.maximum(cv2.cvtColor(np.float32([[q[:3]]]), cv2.COLOR_LAB2LRGB)[0, 0].astype(float), 1e-4)
def lab(v): return cv2.cvtColor(np.float32([[np.clip(v, 0, 1)]]), cv2.COLOR_LRGB2LAB)[0, 0].astype(float)
def juste(q):
    """明るさと色みの幅を、本物の壁らしい所へ: 写真どうしの明るさの誤差で広がった分を縮める。赤れんがは、しっくいより暗い"""
    L, a, b = q; return np.array([69 + (min(L, 97.) - 74) * .62 - np.clip((a - 6) * .6, 0, 7), a, b])
class Jour:
    """同じ写真の中の色を、そろえて直す係数（直線の RGB で色ごと）。壁の本当の色 K（couleurs.py がたくさんの写真から解いた物）が分かれば、写真の壁がその色になるように決める。
    なければ、壁の色 T（明るい順の 1〜2 色と割合）・写真の種類・壁と太陽の向きから見当をつける"""
    def __init__(s, T, k, ns, el=None, K=None, no=None):
        X = k == 'X'; V = [t for t in T if 7 < t[0] < 95.5] or [T[-1]]; m = max(V, key=lambda t: (t[3] if len(t) > 3 else 1.) * (1. if t[0] > 27 else .35)); c = np.array(m[:3], float); L = c[0]; deux = len(T) > 1 and T[0][0] - T[1][0] > 15; haut = (el or 0) > .05
        soleil = haut and (L > (60 if X else 54) and (ns or 0) > .03 or deux and m is T[0]); db = 0.
        if soleil: l = 75 + (L - 75) * .6 if X else 73 + (L - 64) * .65; s.q = max(.2, 1 - max(0, L - 84) * .06)
        else: l = 72 + (L - 50) * .85 if X else 70.5 + (L - 46) * .62; s.q = .85 if L > 24 else .45; db = 2.5 if X else .5; l = min(l, 84.) if haut or L < 70 else 74 + (L - 75) * .5
        l = float(np.clip(l, 44, 88)); f = min((l + 16) / (L + 16), 2.2); e = np.array([l, c[1] * f, (c[2] + db) * f]); n = 0.
        if K and K[3] >= 1: n = K[3] * min(1., 1.6 / max(K[4], .8)) ** 2; q = np.array(K[:3], float); q[0] = min(q[0], 97); p = np.array([66. if q[1] > 10 else 75., q[1], q[2]]); q = p + (q - p) * np.array([n / (n + 1.6), 1, 1]); w = n / (n + 1.); e = e * (1 - w) + q * w; s.q = max(s.q * (1 - w), .55 + .45 * w)
        e = juste(e); s.c, s.L, s.n, s.m = e, float(e[0]), n, m; s.b = min(.85 * float(lin([no, 0, 0])[0]), .35 * float(lin(c).min())) if no else 0.; s.k = np.clip(lin(e) / (lin(c) - s.b), .25, 9.)                        # b = 写真の黒のうき（暗い看板や鉄が、明るくなりすぎないように引く）
    def __call__(s, q):
        v = np.maximum(lin(q) - s.b, 2e-4) * s.k; m = v.max(); v = v if m < .6 else v * ((.6 + .28 * (1 - math.exp(-(m - .6) / .28))) / m); return lab(v)                              # 明るすぎる色は、なめらかに頭打ち

def matiere(c, bq):
    """直した色と、れんがの目の強さ → 模様"""
    C, h = math.hypot(c[1], c[2]), math.degrees(math.atan2(c[2], c[1])); net = bool(bq) and bq[2] >= 6 and bq[0] > 25 and bq[1] > .6; tex = net or bool(bq) and bq[2] >= 4 and bq[0] > 8 and bq[1] > .35
    if c[1] > 8.2 and h < 65 or c[1] > 6.5 and h < 66 and tex or c[1] > 4. and net: return 'brique' if c[1] > 10 or c[0] < 66 else 'brique2'
    if C < 7 and c[0] < 74: return 'beton'
    return 'enduit'

class Pan:
    """いまの壁の s0〜s1 に当たる測定票（ずれ f）"""
    def __init__(p, s0, s1, r, f, K=None):
        p.s0, p.s1, p.r, p.f = s0, s1, r, f; Z = [q for q in r['z'] if q[2]]; p.J, p.Z, p.w = None, [], 0.
        if not Z: return
        K = K or {}; nk = lambda k: k[3] * min(1., 1.6 / max(k[4], .8)) ** 2 if k else 0.; hb = (K.get('h'), K.get('b')); g, k = max([(Z[-1], hb[0]), (Z[0], hb[1] if len(Z) > 1 else hb[0] or hb[1])], key=lambda q: (q[0][1] - q[0][0]) * (1.5 if q[0] is Z[-1] else 1) * (.25 + min(nk(q[1]), 4.))); J = p.J = Jour(g[2], r['k'], r['ns'], r.get('el'), k, r.get('no')); R = []                      # 壁 1 枚は 1 つの明るさ直し
        for a, b, T, bq in Z:
            if T is g[2]: c = J.c
            else:
                m = max([t for t in T if t[0] < 95.5] or T, key=lambda t: t[3] if len(t) > 3 else 1.); m = min(T, key=lambda t: de(J(t), J.c)) if min(de(J(t), J.c) for t in T) < 9 and len(T) > 1 else m; c = J(m)
                if g is Z[-1]: c = lab(lin(c) * 1.10)                            # 通りの下のほうは、空が見えない分だけ暗く写っている
                kb = hb[1] if T is Z[0][2] else hb[0]; n = nk(kb)
                if n > .6: q = np.array(kb[:3], float); q = juste([min(q[0], 97), q[1], q[2]]); w = 1. if c[0] < q[0] - 17 else n / (n + .8); c = c * (1 - w) + q * w
                elif c[0] < J.c[0] - 21 and math.hypot(c[1], c[2]) < 11: c = J.c               # 店の中の暗がりを壁とまちがえた色は使わない
            R.append([a, b, c, matiere(c, bq), J.q])
        if len(R) == 2 and abs(R[0][2][1] - R[1][2][1]) < 6 and abs(R[0][2][2] - R[1][2][2]) < 7 and -16 < R[0][2][0] - R[1][2][0] < 5: R = [[R[0][0], R[1][1], *R[1][2:]]]                 # 下の階が通りの影で暗いだけ
        if r['zt'] - r['zg'] < 3.2 and r['e']: t = max(r['e'], key=lambda e: (e[3] - e[1]) * e[7]); q = TE.lab(np.uint8([t[5][::-1]]))[0]; R = [[R[0][0], R[-1][1], np.array([min(float(q[0]) * 1.25, 92.), q[1], q[2]]), 'lisse', J.q]] if t[3] - t[1] > .1 * r['L'] else R
        p.Z = [[a if i else -99., b if i < len(R) - 1 else 999., *q] for i, (a, b, *q) in enumerate(R)]; p.w = (s1 - s0) * (r['zt'] - r['zg']) * max(r['q'], .05) * (1 - .8 * r['m']) * J.q
    def vu(p, s, z):
        """写真で見えていた所か"""
        v = p.r.get('vu'); r = p.r
        if not p.s0 <= s <= p.s1: return False
        if not v: return True
        i, j = int((s - p.f) / max(r['L'], .1) * v[0]), int((r['zt'] - z) / max(r['zt'] - r['zg'], .1) * v[1]); return 0 <= i < v[0] and 0 <= j < v[1] and v[2][j * v[0] + i] == '1'
    def sol(p, s):
        g = p.r.get('gz'); return float(np.interp((s - p.f) / max(p.r['L'], .1), np.linspace(0, 1, len(g)), g)) if g else p.r['zg']

def pans(rl, REL, L, COUL=None):
    R = []
    for k, f in rl or []:
        r = REL.get(str(k))
        if not r or r['q'] < .12: continue
        a, b = max(0., f), min(L, f + r['L'])
        for q in R: a, b = (max(a, q.s1), b) if q.s0 <= a < q.s1 else (a, min(b, q.s0)) if q.s0 < b <= q.s1 else (a, b)
        if b - a < min(.9, .6 * L): continue
        p = Pan(a, b, r, f, (COUL or {}).get(str(k)))
        if p.J: R.append(p)
    return sorted(R, key=lambda p: p.s0)

# ---------------------------------------------------------------- 建物ごとの見た目
def ancien(at, H):
    """1948 年より前の建物か（BD TOPO の建築年。なければ壁の材料と高さ）"""
    d = str(at.get('date') or '')[:4]
    return int(d) < 1948 if d.isdigit() else not (str(at.get('mur') or '')[:1] in ('3', '5') or H > 25)

class Batiments:
    """建物ごとの色と材料: 広くてよく写った面の多数決。写真のない建物は、近所の建物の色を借りる"""
    def __init__(s, B, C, PN):
        Q = {}; s.R = {}; s.B = B
        for i, c in enumerate(C):
            for p in PN.get(i, []): Q.setdefault(c['b'], []).append((p, c))
        for b, L in Q.items():
            H = [(p.w, p.Z[-1][2], p.Z[-1][3], p) for p, c in L if p.Z]
            if not H: continue
            r = max(H, key=lambda q: q[0]); V = [q for q in H if de(q[1], r[1]) < 15]; w = np.array([q[0] for q in V]) + 1e-6; c_ = (np.array([q[1] for q in V]) * w[:, None]).sum(0) / w.sum(); mw = {}
            for q in V: mw[q[2]] = mw.get(q[2], 0) + q[0]
            g = lambda k: next((p.r[k] for _, _, _, p in sorted(H, key=lambda q: -q[0]) if p.r[k]), None); J = r[3].J; z2 = next((p for _, _, _, p in sorted(H, key=lambda q: -q[0]) if len(p.Z) > 1), None); t, cad = g('t'), g('c')
            s.R[b] = dict(c=c_, mat=max(mw, key=mw.get), w=float(w.sum()), tr=(rgb(J(t[0])), t[1]) if t else None, cad=rgb(J(cad)) if cad else None, rez=(z2.Z[0][1] - z2.r['zg'], z2.Z[0][2], z2.Z[0][3]) if z2 else None)
        s.pal = [v for v in s.R.values() if v['w'] > 15] or [dict(c=np.array(c, float), mat=m, w=1., tr=None, cad=None, rez=None) for c, m in (((70, 9, 18), 'enduit'), ((76, 6, 15), 'enduit'), ((60, 19, 24), 'brique'), ((80, 4, 11), 'enduit'), ((64, 17, 22), 'brique'))]
    def de(s, b):
        if b in s.R: return s.R[b]
        rec = s.B[b]['rec']; mu = str(rec.get('attr', {}).get('mur') or '')[:1]; L = [v for v in s.pal if v['mat'] == 'brique'] if mu == '4' and rnd(rec['id'], 'mu') < .55 else [v for v in s.pal if v['mat'] != 'brique'] if mu in ('3', '5') else s.pal; L = L or s.pal
        s.R[b] = dict(L[int(rnd(rec['id'], 'pal') * len(L))], w=0., rez=None); return s.R[b]

def couleurs(c, P, ba, vieux, mur=''):
    """壁 1 枚の色の区切り [(s0, s1, z0, z1, 模様, 色 RGB)…]。同じ建物の中で近い色はそろえる"""
    L = c['len']; R = []; fin = lambda q, m: (('enduit' if m == 'beton' and vieux else m), np.clip(rgb(q) * .97, 12, 246))
    def une(q, m, w, J=None): return (ba['c'], ba['mat']) if de(q, ba['c']) < 13 or w < 6 or (J is not None and J < .5 and w < .5 * ba['w']) else (q, m)
    if not P:
        z = ba['rez']; h = fin(ba['c'], ba['mat']); return [(0., L, -99., c['zg'] + z[0], *fin(z[1], z[2])), (0., L, c['zg'] + z[0], 999., *h)] if z and c['base'] and c.get('street') and c['H'] > z[0] + 2 else [(0., L, -99., 999., *h)]
    X = [0.] + [(a.s1 + b.s0) / 2 for a, b in zip(P[:-1], P[1:])] + [L]
    for p, x0, x1 in zip(P, X[:-1], X[1:]): R += [(x0, x1, z0, z1, *fin(*une(q, m, p.w, J))) for z0, z1, q, m, J in p.Z]
    if all(q[2] == -99. and q[3] == 999. and q[4] == R[0][4] and np.abs(q[5] - R[0][5]).max() < 1 for q in R): R = [(0., L, -99., 999., *R[0][4:])]
    return R

def socle(c, P, vieux):
    """腰の石（壁の下の、色の違う所）"""
    P = [p for p in P if p.r.get('so')]
    if not P or not c['base']: return None
    p = max(P, key=lambda p: p.w); z, q = p.r['so']; q = p.J(q); return (z, 'pierre' if vieux and math.hypot(q[1], q[2]) < 22 and q[0] > 45 else 'enduit', np.clip(rgb(q) * .97, 20, 240)) if .25 < z - c['zg'] < 2. else None

# ---------------------------------------------------------------- 店の名前
plat = lambda t: ''.join(c for c in unicodedata.normalize('NFD', t.upper()) if c.isalnum())
MOTS = 'BOULANGERIE PÂTISSERIE COIFFEUR COIFFURE PHARMACIE TABAC PRESSE RESTAURANT BRASSERIE IMMOBILIER ASSURANCES OPTICIEN OPTIQUE FLEURISTE FLEURS INSTITUT BEAUTÉ SUSHI KEBAB PIZZERIA PIZZA BANQUE LAVERIE PRESSING ÉPICERIE CAVISTE LIBRAIRIE CRÊPERIE TRAITEUR BOUCHERIE CHARCUTERIE FROMAGERIE BIJOUTERIE HORLOGERIE CHAUSSURES VÊTEMENTS SALON BARBIER CAFÉ HÔTEL GARAGE CHOCOLATIER GLACIER TATOUAGE GALERIE AGENCE CUISINES CLINIQUE DENTAIRE LABORATOIRE MÉDICAL ANALYSES POISSONNERIE PRIMEUR ALIMENTATION GÉNÉRALE ANTIQUITÉS ENCADREMENT INFORMATIQUE TÉLÉPHONE MOBILIER LITERIE PARFUMERIE COUTURE RETOUCHES CORDONNERIE SERRURERIE DÉCORATION'.split(); MP = [(plat(m), m) for m in MOTS]
class Noms:
    """OpenStreetMap にある店や施設の名前。読み取った文字のつづりを直し、読めなかった看板に本当の名前を入れる"""
    def __init__(s):
        import pyproj; T = pyproj.Transformer.from_crs(4326, 2154, always_xy=True); R = []
        for f in ('osm_poi', 'osm_areas'):
            for e in json.load(open(f'{W}/raw/vec/{f}.json'))['elements']:
                t = e.get('tags', {}); n = t.get('name')
                if not n or not any(k in t for k in ('shop', 'amenity', 'office', 'craft', 'tourism', 'healthcare', 'leisure')) or t.get('amenity') in ('bicycle_rental', 'parking', 'post_box', 'bench', 'charging_station', 'car_sharing', 'parking_entrance', 'vending_machine', 'recycling', 'fountain', 'atm', 'place_of_worship') or t.get('tourism') in ('artwork', 'information', 'viewpoint'): continue
                if 'lon' in e: lo, la = e['lon'], e['lat']
                elif 'center' in e: lo, la = e['center']['lon'], e['center']['lat']
                elif 'bounds' in e: lo, la = (e['bounds']['minlon'] + e['bounds']['maxlon']) / 2, (e['bounds']['minlat'] + e['bounds']['maxlat']) / 2
                else: continue
                R.append((lo, la, n))
        x, y = T.transform([r[0] for r in R], [r[1] for r in R]); s.P = np.c_[x, y] - [E0, N0]; s.N = [r[2] for r in R]; s.T = [[(plat(w), w) for w in [n, *n.replace("'", "' ").split()] if len(plat(w)) > 2] for n in s.N]; s.pris = set()
    def corrige(s, t, p, conf):
        """読み取った文字 → 直した文字（直せず、あやしい時は None）"""
        a = plat(t)
        if len(a) < 2: return None
        best = (0, None)
        for i in np.flatnonzero(np.hypot(*(s.P - p).T) < 45):
            for w, o in s.T[i]:
                r = difflib.SequenceMatcher(None, a, w).ratio() if abs(len(a) - len(w)) < .5 * max(len(a), len(w)) else 0
                if r > best[0]: best = (r, o, i)
        if best[0] > (.74 if len(a) > 4 else .85): s.pris.add(int(best[2])); return best[1].upper() if t.upper() == t else best[1]
        r, m = max((difflib.SequenceMatcher(None, a, w).ratio(), m) for w, m in MP)
        if r > .8: return m if t.upper() == t else m.capitalize()
        return t if conf > .86 and len(a) > 2 else None
    def pres(s, p, d, n, w):
        """幅 w の店先（中心 p、向き n）のすぐ後ろにある、まだ使っていない名前"""
        q = s.P - p; u, v = q @ d, q @ n; k = [i for i in np.flatnonzero((np.abs(u) < w / 2 + 1.2) & (v < 2.5) & (v > -14)) if i not in s.pris]
        if not k: return None
        i = min(k, key=lambda i: abs(u[i]) + .3 * abs(v[i])); s.pris.add(int(i)); return s.N[i]

# ---------------------------------------------------------------- 並び
def fer(c, mur):
    """手すりの鉄の色: ほとんどは黒・こい灰色・こい緑。壁よりずっと明るく写っている時だけ白"""
    l = float(c @ [.3, .59, .11]); return np.clip(c, 120, 226) if l > float(mur @ [.3, .59, .11]) + 34 and l > 165 else np.clip(c * min(1., 50. / max(l, 1.)), 22, 72)
def neutre(q):
    """窓わくの色: 青空に照らされて青く写った白いわくは、白にもどす"""
    L, a, b = q; k = .35 if b < 0 and math.hypot(a, b) < 16 and L > 55 else 1.; return rgb([L, a * k, b * k])
def carreau(v):
    """測った桟 [段, 強さ, 枚数, らんま] → (段, らんまがあるか)。はっきりしない時は桟なし"""
    if not v: return None
    n, sc, N, im = v; n = n if n > 2 and sc > .27 or n == 2 and sc > .42 else 1; return min(n, 4), im > .42 and n != 2
def boite(a, b): return max(0., min(a[3], b[3]) - max(a[1], b[1])) * max(0., min(a[4], b[4]) - max(a[2], b[2]))
def plan(c, P, key, vieux=False):
    """測定票 → 置く物 {w 窓, d 扉, s 店, n 日よけ, g バルコニー, r 帯, e 文字}（座標は、いまの壁）"""
    L, zt, zg = c['len'], c['z1'], c['zg']; O = {k: [] for k in 'wdsngre'}
    for p in P:
        r, f, J = p.r, p.f, p.J; dans = lambda a, b: p.s0 - .05 <= (a + b) / 2 + f <= p.s1 + .05; co = lambda q: rgb(J(q)) if q else None; cad = neutre(J(r['c'])) if r['c'] else None; vt = carreau(r.get('vt')); L0 = len(O['w']); vol = co(r['v']); tr = (co(r['t'][0]), r['t'][1]) if r['t'] else None
        clos = [J(q[6]) for q in r['f'] if q[6] and q[5] > .9]; store = not vieux and len(clos) >= .3 * len(r['f'])
        for s0, z0, s1, z1, arc, fm, fc, vo, cf, *ga in r['f']:
            q = J(fc) if fc else None
            if q is not None and q[0] > 46 and q[2] < 7 and math.hypot(q[1], q[2]) < 15 and not store: fm, q = 0., None
            if dans(s0, s1): O['w'].append(['w', s0 + f, z0, s1 + f, z1, dict(arc=arc, fm=fm, fc=neutre(q) if q is not None else None, vo=vol if vo else None, cad=cad, tr=tr, vt=vt, ga=bool(ga and ga[0]))])
        for q in rangs(O['w'][L0:]): k_ = np.mean([e[5]['ga'] for e in q]); [e[5].update(ga=bool(k_ > .45 if len(q) > 2 else e[5]['ga'])) for e in q]        # 手すりは、同じ階でそろえる
        for s0, z0, s1, z1, ar, col, cf in r['p']:
            if dans(s0, s1): g = p.sol((s0 + s1) / 2 + f); O['d'].append(['d', s0 + f, g + .02, s1 + f, max(z1, g + 1.9), dict(ar=[ar[0] + f, *ar[1:3]] if type(ar) is list else None, arc=ar if type(ar) is float else 0., col=co(col), tr=tr)])
        for s0, z0, s1, z1, zv, wc, en, ar, cf, ci, fe in r['b']:
            if dans(s0, s1): g = p.sol((s0 + s1) / 2 + f); O['s'].append(['s', s0 + f, g + .02, s1 + f, max(z1, g + 2.2), dict(zv=max(zv, g + 1.9), wc=co(wc), en=co(en), ar=[ar[0] + f, *ar[1:3]] if type(ar) is list else None, arc=ar if type(ar) is float else 0., ci=co(ci) if fe else None, in_=co(ci) if ci and not fe else None)]) if en or z1 - zv < .15 else O['s'].append(['s', s0 + f, g + .02, s1 + f, max(zv, g + 2.2), dict(zv=max(zv, g + 2.2), wc=co(wc), en=None, ar=[ar[0] + f, *ar[1:3]] if type(ar) is list else None, arc=ar if type(ar) is float else 0., ci=co(ci) if fe else None, in_=co(ci) if ci and not fe else None)])
        for s0, z0, s1, z1, col in r['n']:
            if dans(s0, s1): O['n'].append(['n', s0 + f, z0, s1 + f, z1, dict(col=co(col))])
        for s0, z0, s1, z1, t, col, dal in r['g']: O['g'] += [['g', max(s0 + f, p.s0), z0, min(s1 + f, p.s1), z1, dict(t='fer' if t == 'plein' and col[0] < 37 else t, col=co(col), dal=dal)]] if dans(s0, s1) else []
        for z0, z1, col, s0, s1, om in r['r']: O['r'].append(['r', max(s0 + f, p.s0), z0, min(s1 + f, p.s1), z1, dict(col=co(col), om=om)])
        for t, s0, z0, s1, z1, bg, fg, cf in r['e']:
            if dans(s0, s1): O['e'].append(['e', s0 + f, z0, s1 + f, z1, dict(t=t, bg=rgb(J(TE.lab(np.uint8([bg[::-1]]))[0])), fg=rgb(J(TE.lab(np.uint8([fg[::-1]]))[0])), cf=cf)])
    T_, O['e'] = sorted(O['e'], key=lambda e: -e[5]['cf'] * min(len(e[5]['t']), 12)), []                          # 同じ看板を 2 度読んだ文字は 1 つに
    for e in T_:
        if not any(boite(e, q) > .2 * min((e[3] - e[1]) * (e[4] - e[2]), (q[3] - q[1]) * (q[4] - q[2])) or plat(q[5]['t']) == plat(e[5]['t']) and abs(q[1] + q[3] - e[1] - e[3]) < 6 and abs(q[2] - e[2]) < 1.2 for q in O['e']): O['e'].append(e)
    S_ = sorted(O['s'], key=lambda e: e[1]); O['s'] = []                          # 店どうしの重なりは、まん中で切り分ける
    for e in S_:
        q = O['s'][-1] if O['s'] else None
        if q and e[1] < q[3] - .02:
            u = q[3] - e[1]
            if u > .6 * min(q[3] - q[1], e[3] - e[1]):
                if e[3] - e[1] > q[3] - q[1]: O['s'][-1] = e
                continue
            m = (q[3] + e[1]) / 2; q[3], e[1] = m - .04, m + .04
        O['s'].append(e)
    for e in O['s']:                                                             # 看板の文字の高さから上は、ガラスではなく看板の板
        z = [t[2] for t in O['e'] if e[1] < (t[1] + t[3]) / 2 < e[3] and t[2] > e[2] + 2. and t[4] < e[4] + .1]
        if z and min(z) - .1 < e[5]['zv']: e[5]['zv'] = max(min(z) - .1, e[2] + 1.9)
    for d in list(O['d']):                                                       # 店の窓のすぐ横の、同じ高さのガラス戸は、店先の一部
        if d[5]['ar'] or d[3] - d[1] > 1.9: continue
        for e in O['s']:
            if not e[5]['ar'] and abs(d[4] - e[4]) < .5 and -.3 < max(d[1], e[1]) - min(d[3], e[3]) < .45: e[1], e[3] = min(d[1], e[1]), max(d[3], e[3]); O['d'].remove(d); break
    return O

def rangs(Wi):
    R = []
    for e in sorted(Wi, key=lambda e: e[2] + e[4]):
        q = next((q for q in R if abs(np.median([(g[2] + g[4]) / 2 for g in q]) - (e[2] + e[4]) / 2) < .6), None); (q.append(e) if q else R.append([e]))
    return R

def complete(c, P, O, key):
    """写真に写っていない所（木や車のかげ・写真の外）に、見えている窓の並びを続ける"""
    L, zt, zg = c['len'], c['z1'], c['zg']
    if not c['own'] or c['blind'] or zt - zg < 2.8: return
    vu = lambda s, z: any(p.vu(s, z) for p in P); occ = lambda e: any(boite(e, q) > .02 for k in 'wds' for q in O[k]); WI = O['w']; R = rangs([e for e in WI if e[3] - e[1] < 2.6]); part = [1 - float(np.mean([vu(s, z) for s in np.linspace(.4, L - .4, 9) for z in np.linspace(zg + 1, zt - .8, 7)]))][0]
    if part < .1: return
    cs = []
    for e in sorted((e for q in R for e in q), key=lambda e: e[1] + e[3]):
        m = (e[1] + e[3]) / 2
        if cs and m - cs[-1][-1] < .7: cs[-1].append(m)
        else: cs.append([m])
    cx = [float(np.median(q)) for q in cs]; dd = [b - a for a, b in zip(cx[:-1], cx[1:]) if 1.6 < b - a < 5.5]; pas = float(np.median(dd)) if dd else 2.9 + .5 * rnd(key, 'pas'); seen = len(WI) + len(O['d']) + len(O['s'])
    if not cx: n = max(1, int((L - .8) / pas)); cx = [(i + .5) * L / n for i in range(n)]
    else:
        x = cx[0] - pas
        while x > .75: cx.insert(0, x); x -= pas
        x = cx[-1] + pas
        while x < L - .75: cx.append(x); x += pas
        for a, b in list(zip(cx[:-1], cx[1:])):
            k = round((b - a) / pas); cx += [a + (b - a) * j / k for j in range(1, k)] if k > 1 else []
    rz = [(float(np.median([e[2] for e in q])), float(np.median([e[4] for e in q])), q) for q in R]; up = [r for r in rz if r[0] > zg + 2.4]; df = [b[0] - a[0] for a, b in zip(up[:-1], up[1:]) if 2.5 < b[0] - a[0] < 4.8]; fh = float(np.median(df)) if df else 3.1; gf = 3.5 if zt - zg < 8 else 4.; ref = max((e for q in R for e in q), key=lambda e: e[4] - e[2], default=None); opt = dict(ref[5], fm=0., fc=None) if ref else dict(arc=0., fm=0., fc=None, vo=None, cad=None, tr=None); ww = float(np.median([e[3] - e[1] for q in R for e in q])) if R else 1.05
    if not up: z = zg + gf + .9; up = []; base = []
    else: z = up[-1][0] + fh; base = [(a, b) for a, b, _ in up]; zz = up[0][0] - fh; base = [(zz, zz + min(1.7, up[0][1] - up[0][0]))] + base if zz > zg + 2.9 else base
    for (a, _), (b, _) in list(zip(base[:-1], base[1:])):
        k = round((b - a) / fh); base += [(a + (b - a) * j / k, a + (b - a) * j / k + 1.7) for j in range(1, k)] if k > 1 else []
    h = (up[-1][1] - up[-1][0]) if up else 1.7
    while z + min(h, 1.5) < zt - .55: base.append((z, z + min(h, 1.8))); z += fh
    if zt - zg > 2.9: base.append((zg + 1., zg + 2.45)) if not any(a < zg + 2.3 for a, b in base) else None
    for a, b in base:
        for x in cx:
            e = ['w', x - ww / 2, a, x + ww / 2, min(b, zt - .3), opt]
            if e[1] > .2 and e[3] < L - .2 and e[4] - e[2] > .7 and not vu(x, (a + b) / 2) and not occ([0, e[1] - .12, e[2] - .1, e[3] + .12, e[4] + .1]): WI.append(e)

def seul(c, key, cad=None, tr=None, porte_=False):
    """写真のない壁: 階の数と間かくだけの、ひかえめな窓"""
    L, zt, zg = c['len'], c['z1'], c['zg']; O = {k: [] for k in 'wdsngre'}; H = zt - zg
    if not c['own'] or c['blind'] or not c['base'] or L < 2.4 or H < 2.8: return O
    gf = 3.3 if H < 7.5 else 3.9; nf = max(1, round((H - gf) / 3.2) + 1) if H > 5 else 1; n = max(1, int((L - .8) / (2.8 + .8 * rnd(key, 'n')))); w = 1. + .2 * rnd(key, 'w')
    for f in range(nf):
        z0 = zg + 1.05 if f == 0 else zg + gf + (f - 1) * (H - gf) / max(nf - 1, 1) + .85; z1 = min(z0 + 1.55, zt - .45)
        k = int(rnd(key, 'po') * n) if f == 0 and porte_ and H > 3 else -1
        if k >= 0: m = (k + .5) * L / n; O['d'].append(['d', m - .55, zg + .02, m + .55, zg + min(2.5, H - .5), dict(ar=None, col=None, tr=tr)])
        if z1 - z0 > .7: O['w'] += [['w', (i + .5) * L / n - w / 2, z0, (i + .5) * L / n + w / 2, z1, dict(arc=0., fm=0., fc=None, vo=None, cad=cad, tr=tr)] for i in range(n) if i != k]
    return O

# ---------------------------------------------------------------- 描く
def vitrage(vt, W_, H_, key):
    """窓の模様。桟が数えられなかった壁は、街の割合（桟なし 6 割）で決める"""
    if vt is None: r = rnd(key, 'vt'); vt = (1 if r < .6 else 3 if r < .85 else 4, r * 7 % 1 < .3)
    n, im = vt; im = im and H_ > 1.7 and H_ > 1.5 * W_; return ('fen1i' if im else 'fen1') if n == 1 else 'fen22' if n == 2 else 'fen2' if im else 'fen' if n == 3 else 'fen4'
FER = np.array([38, 42, 46.]); BLANC = np.array([222, 220, 212.])
def murs(c, WL, Z, O, key, G, sky, Face, M, NO=None, moderne=False, saute=lambda w: False):
    """Z = [(s0, s1, z0, z1, 模様, 色 RGB)] 壁の色の区切り、O = 置く物"""
    zg = c['zg']; civ = c['src'] == 'civ'; col = Z[0][5]; L = c['len']; haut = c['H']; U = lambda nx=1, nz=1: [[0, 0], [nx, 0], [nx, nz], [0, nz]]; pierre = np.clip(col * .35 + np.array([206, 194, 172]) * .62, 0, 236)
    ar_ = lambda e: e[5].get('ar') if e[0] in 'sd' else None
    for i in c['walls']:
        w = WL[i]; v = w['vis']
        if v.is_empty or saute(w): continue
        v = v.simplify(.015); off = float(w['a'] @ w['d']) - w['so']; b = v.bounds; f = Face(w['d'], w['n'], w['c'], (b[0] + b[2]) / 2); mid = f.p([(b[0] + b[2]) / 2], b[1], 0)[0]; gn, gf, gl = G(mid); sk = lambda P: sky(P, w['n']); ops = []
        # この面に入る入口・窓
        for e in O['s'] + O['d'] + O['w']:
            k, a = e[0], ar_(e); t0, t1, z0, z1 = e[1] + off, e[3] + off, e[2], e[4]
            if a: t0, t1, z1 = min(t0, a[0] - a[2] + off), max(t1, a[0] + a[2] + off), a[1] + a[2]
            m = (t0 + t1) / 2
            if not b[0] <= m < b[2] or z0 > b[3] or z1 < b[1]: continue
            t0, t1, z0, z1 = max(t0, b[0] + .08), min(t1, b[2] - .08), max(z0, b[1] + (.02 if k in 'sd' else .1)), min(z1, b[3] - .12)
            if t1 - t0 < .3 or z1 - z0 < .35: continue
            if a: r = a[2]; h = porte(t0, t1, z0, max(z0 + .5, min(a[1], z1 - .3)), z1)
            elif e[5].get('arc', 0) > 0: h = porte(t0, t1, z0, z1 - min(e[5]['arc'] * (t1 - t0), .6 * (z1 - z0) if (z1 - z0) > .9 * (t1 - t0) else .97 * (z1 - z0)), z1)
            else: h = sg.box(t0, z0, t1, z1)
            if h.difference(v.buffer(-.03)).area > .05 * h.area + (.08 if k in 'sd' else 0) or any(h.intersection(q[6]).area > .06 * h.area for q in ops): continue
            ops.append((k, t0, z0, t1, z1, e, h))
        hv = v.difference(shapely.unary_union([o[6] for o in ops])) if ops else v
        # 壁: 色の区切りごと
        so = c.get('so')
        for s0, s1, za, zb, mat, cc in Z:
            q = sg.box(s0 + off if s0 > .02 else b[0] - 1, za, s1 + off if s1 < L - .02 else b[2] + 1, zb); seul_ = len(Z) == 1
            for g, poly in ((gn, hv), (gl, v)):
                R = poly if seul_ else poly.intersection(q); D = [(R, mat, cc)]
                if so and g is gn and za < so[0] - .2: cut = sg.box(b[0] - 2, -99, b[2] + 2, so[0]); D = [(R.intersection(cut), so[1], so[2]), (R.difference(cut), mat, cc)]
                for R, m_, c_ in D:
                    for p in polys(R): V, I = tri(p); g.mur(f, V, I, M[m_], c_, sk(f.p(V[:, 0], V[:, 1], 0)))
        a0 = float(np.mean(sk(f.p([(b[0] + b[2]) / 2], (b[1] + b[3]) / 2, 0)))); cm = lambda s, z: next((q[5] for q in Z if q[0] - .01 <= s - off <= q[1] + .01 and q[2] <= z <= q[3]), col)
        for k, t0, z0, t1, z1, e, h in ops:
            W_, H_ = t1 - t0, z1 - z0; o = e[5]; a_ = float(np.mean(sk(f.p([(t0 + t1) / 2], (z0 + z1) / 2, 0)))); cw = cm((t0 + t1) / 2, (z0 + z1) / 2); tr = o.get('tr'); rond = h.geom_type == 'Polygon' and len(h.exterior.coords) > 6
            dp = (.14 if moderne else .22) if k == 'w' else .32 if k == 's' else .3; gn.cmd(f, 2 | (k != 'd' and k != 's') * 4, t0, z0, t1, z1, -dp, 0, M['lisse'], tr[0] if tr else cw, a_)
            if tr and k != 's':                                                  # 窓のふち取り
                tw = tr[1]; q = (h.buffer(tw, join_style='mitre') if not rond else h.buffer(tw)).intersection(sg.box(t0 - 1, z0 - (.02 if k == 'w' else 0), t1 + 1, z1 + 1)).difference(h)
                if rond:
                    f.c += .03
                    for p in polys(q.intersection(v)): V, I = tri(p); gn.mur(f, V, I, M['lisse'], tr[0], np.full(len(V), a_))
                    f.c -= .03
                else:
                    for x0, x1 in ((t0 - tw, t0), (t1, t1 + tw)): f.box(gn, x0, z0 - .02, x1, z1, 0, .04, M['lisse'], tr[0], top=False, bot=False, a=a_)
                    f.box(gn, t0 - tw, z1, t1 + tw, z1 + tw * 1.25, 0, .05, M['lisse'], tr[0], a=a_)
            if k == 'w' and o.get('egl'):                                     # 教会: 暗い色ガラスと鉄の桟、れんがの輪
                f.quad(gn, t0, z0, t1, z1, -dp, M['lisse'], [52, 56, 66], U(), a_); f.quad(gl, t0, z0, t1, z1, .03, M['lisse'], [52, 56, 66], U(), a_ * .9); q = h.buffer(.16).intersection(sg.box(t0 - 1, z1 - W_ * .62, t1 + 1, z1 + 1)).difference(h).intersection(v); f.c += .03
                for p in polys(q): V, I = tri(p); gn.mur(f, V, I, M['brique'], np.clip(cw * .55 + np.array([168, 104, 80]) * .45, 0, 235), np.full(len(V), a_))
                f.c -= .03
                for q in np.arange(z0 + .6, z1 - .2, .62): f.box(gn, t0, q, t1, q + .04, -dp, -dp + .03, M['metal'], [70, 72, 76], a=a_ * .8)
                f.box(gn, (t0 + t1) / 2 - .03, z0, (t0 + t1) / 2 + .03, z1, -dp, -dp + .04, M['metal'], [70, 72, 76], top=False, bot=False, a=a_ * .8)
            elif k == 'w':
                cad = o['cad'] if o['cad'] is not None else BLANC; fen = M['fenmod'] if moderne or W_ > 1.8 or W_ > 1.02 * H_ else M[vitrage(o.get('vt'), W_, H_, key)]; n = max(1, round(W_ / 1.45)) if W_ > 1.8 else 1
                if o['fm'] < .93:
                    for q in range(n): x0, x1 = t0 + W_ * q / n, t0 + W_ * (q + 1) / n; f.quad(gn, x0, z0, x1, z1, -dp, fen, cad, U(), a_); f.quad(gl, x0, z0, x1, z1, .03, fen, cad, U(), a_ * .9)
                if o['fm'] > .1 and o['fc'] is not None: zf = z0 if o['fm'] > .93 else z1 - o['fm'] * H_; f.quad(gn, t0, zf, t1, z1, -dp + .07, M['rideau'], o['fc'], [[0, 0], [1, 0], [1, (z1 - zf) / 1.3], [0, (z1 - zf) / 1.3]], a_); f.quad(gl, t0, zf, t1, z1, .035, M['rideau'], o['fc'], U(), a_)
                if not tr or z0 > zg + .5: f.box(gn, t0 - (.06 if not tr else .14), z0 - .09, t1 + (.06 if not tr else .14), z0, 0, .05 if moderne else .08, M['lisse'], tr[0] if tr else pierre, a=a_)
                if o['vo'] is not None and W_ < 2.4:
                    vw = W_ / 2
                    for x0, x1 in ((t0 - vw, t0 - .02), (t1 + .02, t1 + vw)):
                        if x0 > b[0] and x1 < b[2] and not any(q[6].intersects(sg.box(x0, z0, x1, z1)) for q in ops if q[5] is not e): f.box(gn, x0, z0, x1, z1 - .02, .03, .075, M['volet'], o['vo'], bot=False, a=a_, uvf=U()); f.quad(gl, x0, z0, x1, z1, .03, M['volet'], o['vo'], U(), a_)
                near_b = any(min(q[3] + off, t1) - max(q[1] + off, t0) > .3 * W_ and q[2] - .9 < z0 < q[4] + .2 for q in O['g'])
                if not near_b and o.get('ga') and W_ < 3.2: f.quad(gf, t0 - .02, z0 + .05, t1 + .02, z0 + .98, .03, M['fer'], FER, [[0, 0], [W_, 0], [W_, 1], [0, 1]], a_); f.box(gn, t0 - .03, z0 + .96, t1 + .03, z0 + 1., .0, .05, M['metal'], FER, a=a_)
            elif k == 'd':
                dc = o['col'] if o['col'] is not None else np.array([96, 82, 70.]); gr = W_ > 1.75; cl = float(dc @ [.3, .59, .11]); m = M['rideau'] if gr and not o['ar'] and cl > 105 else M['porte2'] if gr else M['porte']; za = min(o['ar'][1], z1 - .3) if o['ar'] else z1
                f.quad(gn, t0, z0, t1, z1, -dp, m, dc, U() if m != M['rideau'] else U(1, H_ / 1.3), a_); f.quad(gl, t0, z0, t1, z1, .03, m, dc, U() if m != M['rideau'] else U(1, H_ / 1.3), a_)
                if gr and m != M['rideau'] and False: pass
            else:
                sc = o['wc'] if o['wc'] is not None else np.array([70, 68, 64.]); en = o['en'] if o['en'] is not None else sc; zs = min(e[4], z1) if o['ar'] else z1; dz = float(np.clip(o['zv'], z0 + 1.4, zs)); vi = o['in_'] if o.get('in_') is not None else np.array([104, 98, 90.]); n = max(1, round(W_ / 1.5)); r = rnd(key, round(t0, 1)); fm = o['ci'] is not None
                if fm: f.quad(gn, t0, z0, t1, dz, -dp + .06, M['rideau'], o['ci'], U(1, (dz - z0) / 1.3), a_); f.quad(gl, t0, z0, t1, dz, .03, M['rideau'], o['ci'], U(1, 2), a_)
                else:
                    for q in range(n):
                        x0, x1 = t0 + W_ * q / n, t0 + W_ * (q + 1) / n; f.quad(gn, x0, z0, x1, dz, -dp, M['vitrine'], vi, [[q * .5 + r, 0], [q * .5 + r + .5, 0], [q * .5 + r + .5, 1], [q * .5 + r, 1]], a_)
                        if q: f.box(gn, x0 - .03, z0, x0 + .03, dz, -dp, -dp + .07, M['metal'], sc, top=False, bot=False, a=a_)
                    f.box(gn, t0, z0, t1, z0 + .3, -dp, -dp + .09, M['bois'], sc, bot=False, a=a_); f.quad(gl, t0, z0, t1, dz, .03, M['vitrine'], vi, [[r, 0], [r + n * .5, 0], [r + n * .5, 1], [r, 1]], a_)
                dehors = not o['ar']; ob = (-.02, .1) if dehors else (-dp + .02, -.04)
                if zs - dz > .12: f.box(gn, t0 - .05 * dehors, dz, t1 + .05 * dehors, zs + .03, *ob, M['lisse'], en, a=a_); f.quad(gl, t0, dz, t1, zs, .04, M['lisse'], en, None, a_)
                for x in (t0 + .05, t1 - .05): f.box(gn, x - .06, z0, x + .06, dz, -dp, .03 if dehors else -.06, M['lisse'], sc, top=False, bot=False, a=a_)
                if o['ar'] and z1 - zs > .3:                                     # アーチの中の半円の窓
                    f.quad(gn, t0, zs, t1, z1, -dp, M['lisse'], [52, 56, 60], None, a_); f.quad(gl, t0 + .2 * W_, zs, t1 - .2 * W_, z1 - .1 * (z1 - zs), .03, M['lisse'], [52, 56, 60], None, a_); m_ = (t0 + t1) / 2
                    for q in np.linspace(t0, t1, 5)[1:-1]: f.box(gn, q - .03, zs, q + .03, z1, -dp, -dp + .05, M['metal'], sc, top=False, bot=False, a=a_)
                    f.box(gn, t0, zs + .45 * (z1 - zs), t1, zs + .45 * (z1 - zs) + .05, -dp, -dp + .05, M['metal'], sc, a=a_)
                c.setdefault('bd', []).append((i, t0, dz, t1, zs, ob[1], en, e))
        # 日よけ
        for e in O['n']:
            t0, t1 = max(e[1] + off, b[0]), min(e[3] + off, b[2])
            if t1 - t0 < .7 or not b[0] <= (e[1] + e[3]) / 2 + off < b[2]: continue
            e_ = 1.15; zt = e[4]; zb = max(min(e[2] + .22, zt - .35), zg + 2.05); ac = e[5]['col']; N = (f.n * .5 + np.array([0, 0, 1])) / 1.118; Wd = t1 - t0; al = float(np.mean(sk(f.p([(t0 + t1) / 2], zt, 0)))); P = f.p([t0, t1, t1, t0], [zb, zb, zt, zt], [e_, e_, .06, .06]); QI = np.array([[0, 1, 2], [0, 2, 3]]); u_ = [[0, 0], [Wd, 0], [Wd, 1], [0, 1]]
            gn.add(P, N, u_, M['lisse'], ac, QI, al); gn.add(P - [0, 0, .02], -N, u_, M['lisse'], ac * .6, QI[:, ::-1], al); f.quad(gn, t0, zb - .22, t1, zb, e_, M['lisse'], ac * .92, None, al); f.quad(gl, t0, zb - .2, t1, zt, .5, M['lisse'], ac, None, al); c.setdefault('st', []).append((i, t0, zb - .22, t1, zb, e_ + .01, e))
        # バルコニー
        for d in O['g']:
            t0, t1, z0, z1, o = max(d[1] + off, b[0] + .04), min(d[3] + off, b[2] - .04), d[2], d[4], d[5]
            if t1 - t0 < .6 or z0 < zg + 2. or not v.contains(sg.Point((t0 + t1) / 2, z0 + .3)): continue
            u = t1 - t0; zt = min(max(z1, z0 + .9), z0 + 1.15); o_ = (.72 if u > 2.2 else .45) if o['dal'] else .05; cc = o['col']; t = o['t']; dc = pierre if t != 'plein' else cc
            if o['dal']: f.box(gn, t0, z0 - .15, t1, z0, 0, o_, M['lisse'], dc, a=a0); f.box(gl, t0, z0 - .15, t1, z0, 0, o_, M['lisse'], dc, a=a0)
            if t == 'fer':
                fc = fer(cc, col); mo = M['fer2'] if u > 2.5 and rnd(c['b'], 'fer') < .5 else M['fer']; f.quad(gf, t0, z0, t1, zt, o_ - .03, mo, fc, [[0, 0], [u, 0], [u, 1], [0, 1]], a0); f.box(gn, t0, zt - .02, t1, zt + .03, max(o_ - .06, 0), o_, M['metal'], fc, a=a0); f.quad(gl, t0, z0, t1, zt, o_, M['metal'], fc * .6 + col * .4, None, a0)
                if o['dal']:
                    for x, s_ in ((t0, -1), (t1, 1)): gf.cmd(f, 3 | (s_ > 0) * 4, x, z0, x, zt, 0, o_, mo, fc, a0, [[0, 0], [o_, 0], [o_, 1], [0, 1]])
            elif t == 'pierre':                                                  # 石の手すり: 小さな柱の列
                f.box(gn, t0, zt - .14, t1, zt, o_ - .2, o_, M['lisse'], cc, a=a0); f.box(gn, t0, z0, t1, z0 + .1, o_ - .2, o_, M['lisse'], cc, a=a0); n = max(2, round(u / .24)); f.quad(gl, t0, z0, t1, zt, o_, M['lisse'], cc * .85, None, a0)
                for q in range(n): x = t0 + .07 + (u - .14) * q / (n - 1); e_ = .09 if 0 < q < n - 1 else .14; f.box(gn, x - e_ / 2, z0 + .1, x + e_ / 2, zt - .14, o_ - .16, o_ - .04, M['lisse'], cc, top=False, bot=False, a=a0)
            else: f.box(gn, t0, z0, t1, zt, max(o_ - .12, 0), o_, M['lisse'], cc, a=a0); f.box(gl, t0, z0, t1, zt, 0, o_, M['lisse'], cc, a=a0)
            if o['dal'] and not moderne and t != 'plein':
                n = max(2, round(u / 1.5) + 1)
                for q in range(n): x = t0 + .12 + (u - .24) * q / (n - 1); f.box(gn, x - .07, z0 - .38, x + .07, z0 - .15, 0, o_ * .55, M['lisse'], dc, top=False, a=a0 * .9)
        if civ: continue
        # 横の帯
        for d in O['r']:
            t0, t1, z0, z1, o = max(d[1] + off, b[0]), min(d[3] + off, b[2]), d[2], d[4], d[5]
            if t1 - t0 < 1. or not b[1] + .8 < z0 < b[3] - .25: continue
            if o['om']: z0, z1 = z1 - .02, min(z1 + .16, b[3]); cc, e_ = cm((t0 + t1) / 2, z1 + .3), .13
            else: cc, e_ = o['col'], .05
            z1 = min(z1, b[3] - .02); X = sorted((q[1] - .02, q[3] + .02) for q in ops if q[2] < z1 - .01 and q[4] > z0 + .01); x = t0; z1 = min(z1, z0 + .9)
            for p0, p1 in X + [(t1, t1)]:
                if p0 - x > .25: f.box(gn, x, z0, min(p0, t1), z1, 0, e_, M['lisse'], cc, a=a0)
                x = max(x, p1)
            if z1 - z0 > .18: f.box(gl, t0, z0, t1, z1, 0, .05, M['lisse'], cc, a=a0)
        # 軒の蛇腹（壁の上のふちが水平な所だけ）
        if haut > 4.5 and c['street'] or haut > 9:
            tops = [(min(p[0], q[0]), max(p[0], q[0]), p[1]) for pl in polys(v) for p, q in zip(pl.exterior.coords[:-1], pl.exterior.coords[1:]) if abs(p[1] - q[1]) < .05 and abs(p[0] - q[0]) > .8 and p[1] > b[3] - .3 and p[0] > q[0]]
            for x0, x1, z in tops:
                if z < zg + 3.5: continue
                ct = cm((x0 + x1) / 2, z - .5)
                for dz, o_ in ([(.14, .05)] if moderne else [(.34, .06), (.2, .12), (.06, .2)]): f.box(gn, x0, z - dz, x1, z - dz + .16, 0, o_, M['lisse'], ct * .5 + pierre * .5 if not moderne else ct, top=dz < .1, a=a0)
                f.box(gl, x0, z - .3, x1, z, 0, .12, M['lisse'], ct * .5 + pierre * .5, a=a0)
    textes(c, WL, O, NO, G, sky, Face)

def textes(c, WL, O, NO, G, sky, Face):
    """看板の文字: 読み取った文字（つづりは OSM で直す）、読めなかった看板には OSM の名前"""
    if NO is None: return
    BD, ST = c.pop('bd', []), c.pop('st', []); fait = []
    def pose(i, t0, z0, t1, z1, o, t, fg):
        w = WL[i]; f = Face(w['d'], w['n'], w['c'], (t0 + t1) / 2); m = f.p([(t0 + t1) / 2], (z0 + z1) / 2, o + .012)[0]; g = G(m)[0]; al = float(np.mean(sky(f.p([(t0 + t1) / 2], z0, 0), w['n'])))
        if not hasattr(g, 'txt'): g.txt = []
        g.txt.append([float(m[0]), float(m[1]), float(m[2]), math.atan2(w['d'][1], w['d'][0]), t1 - t0, z1 - z0, [int(v) for v in np.clip(fg, 0, 255)], round(al, 2), t])
    for e in O['e']:
        m, zc, h = (e[1] + e[3]) / 2, (e[2] + e[4]) / 2, e[4] - e[2]
        for i in c['walls']:
            w = WL[i]
            if w['vis'].is_empty: continue
            off = float(w['a'] @ w['d']) - w['so']; b = w['vis'].bounds
            if not b[0] <= m + off < b[2] or not b[1] < zc < b[3]: continue
            p = w['d'] * (m + off) + w['n'] * w['c']; t = NO.corrige(e[5]['t'], p, e[5]['cf'])
            if not t: break
            u = next((q for q in ST if q[0] == i and q[1] < m + off < q[3] and q[6][2] - .3 < zc < q[6][4] + .2), None); s = next((q for q in BD if q[0] == i and q[1] - .2 < m + off < q[3] + .2 and q[2] - .25 < zc < q[4] + .25), None); fg = e[5]['fg']; x0, x1 = e[1] + off, e[3] + off
            if u: pose(i, max(x0, u[1]), u[2] + .02, min(x1, u[3]), u[4] - .02, u[5], t, fg); fait.append(('st', id(u[6])))
            elif s: z0, z1 = max(e[2], s[2] + .02), min(e[4], s[4] - .01); pose(i, max(x0, s[1]), z0, min(x1, s[3]), z1, s[5], t, fg) if z1 - z0 > .06 else None; fait.append(('bd', id(s[7])))
            elif not any(q[1] < m < q[3] and q[2] < zc < q[4] for k in 'wd' for q in O[k]) or any(q[1] < m < q[3] and q[2] < zc for q in O['s']): dedans = any(q[1] < m < q[3] and zc < q[5]['zv'] for q in O['s']); pose(i, x0, e[2], x1, e[4], -.3 if dedans else .02, t, fg)
            break
    for i, t0, z0, t1, z1, o, en, e in BD:
        if ('bd', id(e)) in fait or z1 - z0 < .24: continue
        w = WL[i]; p = w['d'] * (t0 + t1) / 2 + w['n'] * w['c']; n = NO.pres(p, w['d'], w['n'], t1 - t0)
        if not n or len(n) > 34: continue
        h = min(.36, .6 * (z1 - z0)); lw = min(.9 * (t1 - t0), .56 * h * len(n)); m, zc = (t0 + t1) / 2, (z0 + z1) / 2; cl = float(en @ [.3, .59, .11]); pose(i, m - lw / 2, zc - h / 2, m + lw / 2, zc + h / 2, o, n, (236, 232, 222) if cl < 135 else (44, 42, 42))
