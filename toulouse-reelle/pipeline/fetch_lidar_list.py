import json,urllib.request,math
cx,cy=573886,6279052
u="https://data.geopf.fr/wfs/ows?SERVICE=WFS&VERSION=2.0.0&REQUEST=GetFeature&TYPENAMES=IGNF_LIDAR-HD_METADONNEE:metadata&OUTPUTFORMAT=application/json&SRSNAME=EPSG:2154&BBOX=568000,6273000,580000,6285000,EPSG:2154&COUNT=1000"
d=json.load(urllib.request.urlopen(u,timeout=120))
out=[]
for f in d['features']:
    p=f['properties']; X,Y=[int(v)*1000 for v in p['coordonnees_nw'].split('-')]
    # 最も近い点までの距離
    dx=max(X-cx,0,cx-(X+1000)); dy=max((Y-1000)-cy,0,cy-Y)
    r=math.hypot(dx,dy); rc=math.hypot(X+500-cx,Y-500-cy)
    if r<5150: out.append((rc,p['coordonnees_nw'],p['url_npl'],p['nombre_points'],p['date_debut_acquisition'],p['date_fin_acquisition']))
out.sort()
json.dump(out,open('raw/lidar/list.json','w'),indent=0)
print(len(d['features']),len(out),sum(o[3] for o in out)/1e6,'Mpts')
print(set((o[4],o[5]) for o in out))
