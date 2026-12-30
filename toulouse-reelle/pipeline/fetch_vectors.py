"""IGN の BD TOPO・地籍、Toulouse Métropole の公開データ、OpenStreetMap を取る（5 km 圏 + 余白）。
使い方: python3 fetch_vectors.py ign|city|osm [poi ways areas]"""
import sys, json, os, time, subprocess, concurrent.futures as cf
from common import *
V = RAW + '/vec'; os.makedirs(V, exist_ok=True)
M = 5600
BB = (PONT_NEUF[0] - M, PONT_NEUF[1] - M, PONT_NEUF[0] + M, PONT_NEUF[1] + M)

def get(url, tries=6, timeout=180, data=None):
    for i in range(tries):
        c = ['curl', '-sS', '-f', '-L', '-m', str(timeout), url]
        if data is not None: c += ['--data-binary', '@-']
        r = subprocess.run(c, capture_output=True, input=data)
        if r.returncode == 0 and r.stdout: return r.stdout
        time.sleep(2 + 3 * i)
    raise RuntimeError(url[:200] + ' ' + r.stderr.decode()[:200])

def wfs(layer):
    out = f'{V}/{layer.replace(":", "_")}.json'
    if os.path.exists(out): return layer, 'cached'
    feats = []; seen = set()
    n = 12 if layer.endswith(':batiment') or layer.endswith(':parcelle') else 4   # 格子に分けて取る（1 回 5000 件まで）
    st = (BB[2] - BB[0]) / n
    def cell(ij):
        i, j = ij; b = (BB[0] + i * st, BB[1] + j * st, BB[0] + (i + 1) * st, BB[1] + (j + 1) * st); r = []; s = 0
        while True:
            u = f"https://data.geopf.fr/wfs/ows?SERVICE=WFS&VERSION=2.0.0&REQUEST=GetFeature&TYPENAMES={layer}&OUTPUTFORMAT=application/json&SRSNAME=EPSG:2154&BBOX={b[0]},{b[1]},{b[2]},{b[3]},EPSG:2154&COUNT=5000&STARTINDEX={s}"
            d = json.loads(get(u)); r += d['features']; s += 5000
            if len(d['features']) < 5000: return r
    with cf.ThreadPoolExecutor(6) as ex:
        for r in ex.map(cell, [(i, j) for i in range(n) for j in range(n)]):
            for f in r:
                if f['id'] not in seen: seen.add(f['id']); feats.append(f)
    json.dump(feats, open(out, 'w')); return layer, len(feats)

IGN = ['BDTOPO_V3:' + k for k in ('batiment', 'troncon_de_route', 'surface_hydrographique', 'plan_d_eau', 'construction_surfacique', 'construction_lineaire', 'construction_ponctuelle',
    'terrain_de_sport', 'zone_de_vegetation', 'haie', 'cimetiere', 'equipement_de_transport', 'troncon_de_voie_ferree', 'troncon_hydrographique', 'pylone', 'reservoir', 'ligne_orographique',
    'zone_d_activite_ou_d_interet', 'voie_nommee', 'toponymie', 'detail_hydrographique', 'lieu_dit_non_habite')] + ['CADASTRALPARCELS.PARCELLAIRE_EXPRESS:batiment', 'CADASTRALPARCELS.PARCELLAIRE_EXPRESS:parcelle']
CITY = ['arbres-urbains', 'points-lumineux', 'stationnement-sur-voierie', 'aires-pietonnes', 'zones-de-rencontre', 'zones-30', 'controle-dacces', 'fontaines-a-boire', 'sanisettes', 'horodateurs',
    'stationnement-velo', 'stationnement-des-deux-roues-motorises', 'emplacements-trottinettes', 'velotoulouse-localisation-et-caracteristique-des-stations', 'arret_physique', 'amenagements_cyclables',
    'terrasses-autorisees-ville-de-toulouse', 'aires-de-jeux', 'filaire-de-voirie', 'vo_acc_obstacles_lineaires', 'vo_acc_gauche_niveau_accessibilite', 'vo_acc_droite_niveau_accessibilite', 'vo_acc_retrecissement',
    'canopee', 'altimetrie-des-voies', 'carrefours-feux-sonores', 'pmr', 'parcs-de-stationnement', 'aires-et-poches-de-stationnement', 'stations-de-tramway', 'equipements-des-canaux-a-toulouse', 'base-adresse-locale', 'chantiers-en-cours', 'jardins-partages', 'caniparcs',
    'points-dapport-volontaire-dechets-et-moyens-techniques']
def city(ds):
    out = f'{V}/city_{ds}.json'
    if os.path.exists(out): return ds, 'cached'
    b = get(f'https://data.toulouse-metropole.fr/api/explore/v2.1/catalog/datasets/{ds}/exports/geojson', timeout=400)
    open(out, 'wb').write(b); return ds, len(b)

def osm(only=None):
    lon1, lat1 = to_lonlat(BB[0], BB[1]); lon2, lat2 = to_lonlat(BB[2], BB[3])
    b = f'{min(lat1, lat2) - .002:.5f},{lon1 - .002:.5f},{max(lat1, lat2) + .002:.5f},{lon2 + .002:.5f}'
    qs = {
        'poi': f'node[~"^(amenity|shop|tourism|historic|leisure|man_made|barrier|highway|natural|emergency|railway|public_transport|advertising|traffic_sign|traffic_calming|office|craft|entrance|artwork_type|memorial)$"~"."]({b});',
        'ways': f'way[~"^(highway|railway|barrier|waterway|man_made|bridge|cycleway|footway)$"~"."]({b});',
        'areas': f'(way[~"^(landuse|leisure|natural|amenity|area:highway|place|tourism|historic|water|building:part|public_transport|shop)$"~"."]({b});relation[~"^(landuse|leisure|natural|water|amenity|place|building|area:highway)$"~"."]({b}););',
        'bld': f'way[building]({b});'}
    # 範囲が広いと断られるので、4×4 に分けて取り、id で重複を除く
    r = []; N = 4
    la0, lo0, la1, lo1 = [float(v) for v in b.split(',')]
    EP = ('https://maps.mail.ru/osm/tools/overpass/api/interpreter', 'https://overpass-api.de/api/interpreter', 'https://overpass.kumi.systems/api/interpreter')
    for k in (only or qs):
        q = qs[k]
        out = f'{V}/osm_{k}.json'
        if os.path.exists(out): r.append((k, 'cached')); continue
        E = {}; ng = 0; os.makedirs(V + '/part', exist_ok=True)
        for i in range(N):
            for j in range(N):
                pt = f'{V}/part/{k}_{i}_{j}.json'          # 分けて取った分は残しておき、失敗した所だけ取り直す
                if not os.path.exists(pt):
                    bb = f'{la0 + (la1 - la0) * i / N:.5f},{lo0 + (lo1 - lo0) * j / N:.5f},{la0 + (la1 - la0) * (i + 1) / N:.5f},{lo0 + (lo1 - lo0) * (j + 1) / N:.5f}'
                    for t, ep in enumerate(EP * 4):
                        try: d = get(ep, tries=1, timeout=150, data=f'[out:json][timeout:140];{q.replace(b, bb)}out body geom;'.encode()); json.loads(d)['elements']; open(pt, 'wb').write(d); break
                        except Exception as e: print(k, i, j, ep, str(e)[-120:], flush=True); time.sleep(3 + 3 * t)
                    else: ng += 1; continue
                for e in json.load(open(pt))['elements']: E[(e['type'], e['id'])] = e
        if E and ng == 0: json.dump(dict(elements=list(E.values())), open(out, 'w')); r.append((k, len(E)))
        else: r.append((k, 'NG', ng, len(E)))
        print(r[-1], flush=True)
    return r

if __name__ == '__main__':
    w = sys.argv[1]
    if w == 'osm': print(osm(sys.argv[2:])); sys.exit()
    fn, L = (wfs, IGN) if w == 'ign' else (city, CITY)
    with cf.ThreadPoolExecutor(3 if w == 'ign' else 4) as ex:
        fs = {ex.submit(fn, l): l for l in L}
        for f in cf.as_completed(fs):
            try: print(f.result(), flush=True)
            except Exception as e: print('NG', fs[f], str(e)[-200:], flush=True)
    print('DONE', w)
