"""ゲームの地図データ: 道のつながり（名前・幅・種類）、名所、メトロの駅、トラム、地図の絵。写真は使わない。
使い方: python3 gamedata.py <半径> <出力フォルダ>   → city.json, map/i_j.webp（1024 m 四方、1 m/px）, map/o.webp（全体）"""
import sys, os, json, math, re, numpy as np, cv2
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import *
import shapely, shapely.geometry as sg
from shapely.strtree import STRtree
import landmarks as LM

def feats(n, k='BDTOPO_V3_'):
    d = json.load(open(f'{RAW}/vec/{k}{n}.json')); return d if isinstance(d, list) else d['features']
dm = lambda v: int(round(v * 10))

def roads(R):
    """道の網: 節点と辺。種類 0 大通り 1 通り 2 歩行者の通り 3 小道 4 階段 5 自動車専用 6 トンネル"""
    C = sg.Point(PONT_NEUF).buffer(R); ap = [sg.shape(f['geometry']) for f in feats('aires-pietonnes', 'city_')]; ap = [shapely.transform(g, lambda a: np.c_[to_l93(a[:, 0], a[:, 1])]) for g in ap]; ap = [g.buffer(3) for g in ap]; T = STRtree(ap); N = {}; nx = []; names = ['']; nid = {'': 0}; E = []
    def node(p):
        k = (round(p[0] * 2), round(p[1] * 2))
        if k not in N: N[k] = len(nx) // 2; nx.extend((dm(p[0] - E0), dm(p[1] - N0)))
        return N[k]
    for f in feats('troncon_de_route'):
        p = f['properties']; g = sg.LineString([c[:2] for c in f['geometry']['coordinates']])
        if not g.intersects(C) or p.get('etat_de_l_objet') != 'En service' or p.get('fictif'): continue
        nat = p['nature']; acc = p.get('acces_vehicule_leger'); lv = int(p['position_par_rapport_au_sol']) if str(p['position_par_rapport_au_sol']).lstrip('-').isdigit() else 0; mid = g.interpolate(.5, normalized=True); ped = any(ap[i].contains(mid) for i in T.query(mid)); im = str(p.get('importance'))
        k = 4 if nat == 'Escalier' else 3 if nat in ('Sentier', 'Chemin', 'Route empierrée') else 5 if nat in ('Type autoroutier', 'Bretelle') else 2 if ped or acc in ('Physiquement impossible', 'Restreint aux ayants droit') else 0 if im in ('1', '2', '3') else 1
        if lv < 0: k = 6
        w = p.get('largeur_de_chaussee') or (3 if k in (3, 4) else 4.5 if k == 2 else 5); s = g.simplify(.25); q = np.array(s.coords); nm = p.get('nom_voie_ban_gauche') or p.get('nom_voie_ban_droite') or ''; nm = nm[:1].upper() + nm[1:] if nm else ''
        if nm not in nid: nid[nm] = len(names); names.append(nm)
        d = {'Sens direct': 1, 'Sens inverse': 2}.get(p.get('sens_de_circulation'), 0); a, b = node(q[0]), node(q[-1]); o = []; pr = q[0]
        for c in q[1:-1]: o += [dm(c[0] - E0) - dm(pr[0] - E0), dm(c[1] - N0) - dm(pr[1] - N0)]; pr = c
        E.append([a, b, nid[nm], k, dm(w), d, int(p.get('vitesse_moyenne_vl') or 0), max(lv, 0), *o])
    return dict(names=names, n=nx, e=E)

def shapely_coords(g): return [c[:2] for c in g.coords]

def tram_lines(R):
    """電車の線路を、1 本ずつ、走る向き（右がわ通行: となりの線路が左に見える向き）にそろえた長い線にする。レールの本当の位置に合わせてある（ゲームの座標）"""
    import tramway as TW, shapely; c = shapely.Point(PONT_NEUF[0] - E0, PONT_NEUF[1] - N0); U = shapely.line_merge(shapely.union_all([g for g, t in TW.tracks() if t.get('railway') == 'tram' and g.distance(c) < R + 300])); L = [shapely.get_coordinates(g) for g in getattr(U, 'geoms', [U])]; L.sort(key=lambda p: -np.hypot(*np.diff(p, axis=0).T).sum()); out = []
    def end(p, k=6.): d = np.hypot(*(p - p[-1]).T); i = np.flatnonzero(d >= min(k, d.max() * .99))[-1]; v = p[-1] - p[i]; return v / max(np.hypot(*v), 1e-9)
    while L:
        a = L.pop(0)
        for _ in (0, 1):                                                                       # 分かれ目では、まっすぐ続くほうへつなぐ
            while True:
                Q = [(float(end(a) @ -end(q[::-1])), k, q) for k, b in enumerate(L) for q in (b, b[::-1]) if np.hypot(*(q[0] - a[-1])) < .5]; Q = [q for q in Q if q[0] > .9]
                if not Q: break
                _, k, q = max(Q, key=lambda q: q[0]); a = np.r_[a, q[1:]]; L.pop(k)
            a = a[::-1]
        g = shapely.LineString(a).intersection(c.buffer(R + 300)); out += [q for q in getattr(g, 'geoms', [g]) if q.geom_type == 'LineString' and q.length > 300]
    o = []
    for k, g in enumerate(out):
        v = 0; rest = shapely.union_all([q for m, q in enumerate(out) if m != k]) if len(out) > 1 else None
        for s_ in np.arange(10, g.length - 10, 20.):
            p, a, b = g.interpolate(s_), g.interpolate(s_ - 2), g.interpolate(s_ + 2); t = np.array([b.x - a.x, b.y - a.y]); q = shapely.shortest_line(p, rest) if rest is not None else None
            if q is not None and 1.5 < q.length < 12: w = np.diff(shapely.get_coordinates(q), axis=0)[0]; v += np.sign(t[0] * w[1] - t[1] * w[0])
        o.append(TW.snap(g if v >= 0 else g.reverse()))
    return o

def rails(R):
    T_ = tram_lines(R); o = [[v for x, y in shapely_coords(g.simplify(.08)) for v in (dm(x), dm(y))] for g in T_]
    P = [(q['tags'].get('name', ''), *to_l93(q['lon'], q['lat'])) for q in poi() if q['tags'].get('railway') == 'tram_stop']; S = {}
    for n, x, y in P:
        if math.hypot(x - PONT_NEUF[0], y - PONT_NEUF[1]) < R: S.setdefault(n, []).append((x, y))
    return o, [[n, dm(np.mean([v[0] for v in q]) - E0), dm(np.mean([v[1] for v in q]) - N0)] for n, q in S.items()]

_p = None
def poi():
    global _p
    if _p is None: d = json.load(open(RAW + '/vec/osm_poi.json')); _p = d if isinstance(d, list) else d['elements']
    return _p

LINE = dict(A='Basso-Cambo|Bellefontaine|Reynerie|Mirail|Bagatelle|Mermoz|Fontaine|Arènes|Patte|République|Esquirol|Capitole|Jean Jaurès|Marengo|Jolimont|Roseraie|Argoulets|Balma', B="Borderouge|Trois Cocus|La Vache|Barrière|Minimes|Canal du Midi|Compans|Jeanne|Jean Jaurès|Verdier|Carmes|Palais|Marcel Langer|Empalot|Saint-Agne|Saouzelong|Rangueil|Pharmacie|Sabatier|Ramonville")
def metro(R):
    """駅ごとに、地上の出入口のうち、駅の中心にいちばん近いもの"""
    S = {}; I = []
    for q in poi():
        t = q['tags']; x, y = to_l93(q['lon'], q['lat'])
        if t.get('station') == 'subway' and t.get('name'): S.setdefault(re.sub(r'\s+[–-]\s+', ' – ', t['name']), []).append((x, y))
        if t.get('railway') == 'subway_entrance': I.append((x, y, t.get('name', '')))
    o = []
    for n, v in S.items():
        c = np.mean(v, 0)
        if math.hypot(c[0] - PONT_NEUF[0], c[1] - PONT_NEUF[1]) > R - 60: continue
        e = sorted(I, key=lambda i: math.hypot(i[0] - c[0], i[1] - c[1])); e = e[0] if e and math.hypot(e[0][0] - c[0], e[0][1] - c[1]) < 160 else (*c, ''); o.append([n, ''.join(k for k in 'AB' if re.search(LINE[k], n)), dm(e[0] - E0), dm(e[1] - N0)])
    return sorted(o)

# ---------------------------------------------------------------- 地図の絵
def draw(R, out):
    os.makedirs(out + '/map', exist_ok=True); cx, cy = PONT_NEUF[0] - E0, PONT_NEUF[1] - N0; M = 1024; i0, i1, j0, j1 = [math.floor(v / M) for v in (cx - R - 40, cx + R + 40, cy - R - 40, cy + R + 40)]; S = 2; area = sg.box(cx - R - 1100 + E0, cy - R - 1100 + N0, cx + R + 1100 + E0, cy + R + 1100 + N0)
    def load(n, k='BDTOPO_V3_', f=lambda p: True): L = [(shapely.force_2d(sg.shape(q['geometry'])), q['properties']) for q in feats(n, k) if q.get('geometry') and f(q['properties'])]; return [(g, p) for g, p in L if g.intersects(area)]
    hx = lambda s: tuple(int(s[i:i + 2], 16) for i in (5, 3, 1)); col = dict(bg='#f2e9da', veg='#cfdcae', wat='#9cc3d5', bld='#e3b596', bln='#c98d6c', big='#cf8f6c', r0='#ffffff', rc='#d9c3a6', ped='#fbf3dd', path='#c9b48d', rail='#a39a90', tram='#7a5aa0', cem='#d7dcc0', park='#c6dba4'); col = {k: hx(v) for k, v in col.items()}
    veg = load('zone_de_vegetation', f=lambda p: p.get('nature') not in ('Haie',)); wat = load('surface_hydrographique'); pl = load('plan_d_eau') if False else []; cem = load('cimetiere'); zi = load('zone_d_activite_ou_d_interet', f=lambda p: p.get('nature_detaillee') in ('Parc', 'Jardin', 'Square', 'Espace vert') or re.search('jardin|parc |square|prairie', (p.get('toponyme') or '').lower()) is not None and p.get('nature') == 'Espace public')
    bld = load('batiment'); road = load('troncon_de_route', f=lambda p: p.get('etat_de_l_objet') == 'En service' and str(p.get('position_par_rapport_au_sol')) not in ('-1', '-2')); rail = load('troncon_de_voie_ferree', f=lambda p: str(p.get('position_par_rapport_au_sol')) not in ('-1', '-2') and p['nature'] != 'Métro'); ap = [shapely.transform(sg.shape(f['geometry']), lambda a: np.c_[to_l93(a[:, 0], a[:, 1])]).buffer(3) for f in feats('aires-pietonnes', 'city_')]; TA = STRtree(ap); T = {k: STRtree([g for g, _ in v]) for k, v in dict(veg=veg, wat=wat, cem=cem, zi=zi, bld=bld, road=road, rail=rail).items()}; D = dict(veg=veg, wat=wat, cem=cem, zi=zi, bld=bld, road=road, rail=rail); ov = {}
    ch = lambda p: 'Religieux' in (p.get('usage_1') or '') or p.get('nature') in ('Eglise', 'Chapelle', 'Monument', 'Château', 'Tour, donjon', 'Arc de triomphe')
    for i in range(i0, i1 + 1):
        for j in range(j0, j1 + 1):
            x0, y1 = i * M + E0, (j + 1) * M + N0; bx = sg.box(x0 - 20, y1 - M - 20, x0 + M + 20, y1 + 20); im = np.full((M * S, M * S, 3), col['bg'], np.uint8); q = lambda k: [D[k][n] for n in sorted(T[k].query(bx, 'intersects'))]; f = lambda a: np.round((np.array(a)[:, :2] - (x0, y1)) * (S, -S) * 16).astype(np.int32)
            def poly(g, c):
                for p in (g.geoms if hasattr(g, 'geoms') else [g]):
                    if p.geom_type == 'Polygon' and not p.is_empty: cv2.fillPoly(im, [f(p.exterior.coords)] + [f(r.coords) for r in p.interiors], c, cv2.LINE_AA, 4)
            def line(g, c, w):
                for l in (g.geoms if hasattr(g, 'geoms') else [g]):
                    if l.geom_type == 'LineString': cv2.polylines(im, [f(l.coords)], False, c, max(1, int(round(w * S))), cv2.LINE_AA, 4)
            for g, p in q('zi'): poly(g, col['park'])
            for g, p in q('veg'): poly(g, col['veg'])
            for g, p in q('cem'): poly(g, col['cem'])
            for g, p in q('wat'): poly(g, col['wat'])
            K = []
            for g, p in q('road'):
                k = 3 if p['nature'] in ('Sentier', 'Chemin', 'Route empierrée', 'Escalier') else 2 if any(ap[n].contains(g.interpolate(.5, normalized=True)) for n in TA.query(g)) or p.get('acces_vehicule_leger') == 'Physiquement impossible' else 0 if str(p.get('importance')) in '123' else 1; w = (p.get('largeur_de_chaussee') or 4) + (3. if k < 2 else 1.5); lv = int(p['position_par_rapport_au_sol']) if str(p['position_par_rapport_au_sol']).isdigit() else 0; K.append((lv, 0 if k == 3 else 3 - k, k, w, g))
            K.sort(key=lambda a: a[:2])
            for lv in sorted({a[0] for a in K}):
                for l, _, k, w, g in K:
                    if l == lv and k != 3: line(g, col['rc'], w + 1.6)
                for l, _, k, w, g in K:
                    if l == lv: line(g, col['path'] if k == 3 else col['ped'] if k == 2 else col['r0'], 1.2 if k == 3 else w)
            for g, p in q('rail'): line(g, col['tram'] if p['nature'] == 'Tramway' else col['rail'], 1.6)
            for g, p in q('bld'):
                poly(g, col['big'] if ch(p) else col['bld'])
                if M: line(g.boundary, col['bln'], .5)
            im = cv2.resize(im, (M, M), interpolation=cv2.INTER_AREA); cv2.imwrite(f'{out}/map/{i}_{j}.webp', im, [cv2.IMWRITE_WEBP_QUALITY, 82]); ov[(i, j)] = cv2.resize(im, (256, 256), interpolation=cv2.INTER_AREA)
    a = np.vstack([np.hstack([ov[(i, j)] for i in range(i0, i1 + 1)]) for j in range(j1, j0 - 1, -1)]); cv2.imwrite(f'{out}/map/o.webp', a, [cv2.IMWRITE_WEBP_QUALITY, 82]); return [i0, i1, j0, j1]

if __name__ == '__main__':
    R, out = float(sys.argv[1]), sys.argv[2]; os.makedirs(out, exist_ok=True); r = roads(R + 120); tl, ts = rails(R); d = dict(c=[dm(PONT_NEUF[0] - E0), dm(PONT_NEUF[1] - N0)], R=R, **r, tram=tl, tstop=ts, metro=metro(R)); near = lambda e, n: math.hypot(e - PONT_NEUF[0], n - PONT_NEUF[1]) < R - 40
    d['poi'] = [dict(id=i, n=n, j=j, x=round(e - E0, 1), y=round(nn - N0, 1), h=h, k=k, t=t) for i, n, j, e, nn, h, k, t in LM.L if near(e, nn)]; ids = {p['id'] for p in d['poi']}; d['tour'] = [dict(id=i, n=n, j=j, s=s) for i, n, j, s in LM.TOURS if set(s) <= ids]; d['map'] = draw(R, out)
    json.dump(d, open(out + '/city.json', 'w'), ensure_ascii=False, separators=(',', ':')); print('edges', len(d['e']), 'nodes', len(d['n']) // 2, 'names', len(d['names']), 'poi', len(d['poi']), 'metro', len(d['metro']), [m[0] for m in d['metro']], 'tram', len(tl), len(ts), 'map', d['map'], 'KB', os.path.getsize(out + '/city.json') // 1000)
