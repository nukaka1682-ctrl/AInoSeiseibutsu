# Panoramax（IGN）の写真の一覧（位置・向き・カメラ・標識の検出）を格子ごとに取る
import json,subprocess,sys,math,concurrent.futures as cf,os,time
S='/tmp/claude-0/s/116566822573/scratchpad/raw/pano/'
lat0,lon0,R=43.5993,1.4385,5100
dlat=R/111132; dlon=R/(111320*math.cos(math.radians(lat0)))
def fetch(b):
    u=f"https://panoramax.openstreetmap.fr/api/search?bbox={b[0]:.6f},{b[1]:.6f},{b[2]:.6f},{b[3]:.6f}&limit=1000"
    for i in range(6):
        r=subprocess.run(['curl','-sS','-m','90',u],capture_output=True)
        try:
            d=json.loads(r.stdout); return d['features']
        except Exception: time.sleep(1+2*i)
    print('NG',b,r.stderr[:100],file=sys.stderr); return None
def slim(f):
    p=f['properties']; e=p.get('exif',{}); io=p.get('pers:interior_orientation',{}) or {}
    fl=lambda k:(float(e[k]) if k in e else None)
    c=f['geometry']['coordinates']
    sig=[]
    for a in p.get('annotations') or []:
        ks={s['key']:s['value'] for s in a.get('semantics',[])}
        t=ks.get('osm|traffic_sign')
        if t:
            xs=[q[0] for q in a['shape']['coordinates'][0]]; ys=[q[1] for q in a['shape']['coordinates'][0]]
            sig.append([t,min(xs),min(ys),max(xs),max(ys)])
    return dict(id=f['id'],lon=c[0],lat=c[1],t=p.get('datetime'),h=fl('Xmp.GPano.PoseHeadingDegrees'),p=fl('Xmp.GPano.PosePitchDegrees'),r=fl('Xmp.GPano.PoseRollDegrees'),az=p.get('view:azimuth'),yaw=p.get('pers:yaw'),pi=p.get('pers:pitch'),ro=p.get('pers:roll'),
        cam=io.get('camera_model'),fov=io.get('field_of_view'),wh=io.get('sensor_array_dimensions'),who=p.get('geovisio:producer'),alt=e.get('Exif.GPSInfo.GPSAltitude'),acc=p.get('quality:horizontal_accuracy'),col=f.get('collection'),rk=p.get('geovisio:rank_in_collection'),lic=p.get('license'),fn=p.get('original_file:name'),sig=sig)
def cell(b,depth=0):
    fs=fetch(b)
    if fs is None: return []
    if len(fs)>=1000 and depth<5:
        mx,my=(b[0]+b[2])/2,(b[1]+b[3])/2; o=[]
        for q in ((b[0],b[1],mx,my),(mx,b[1],b[2],my),(b[0],my,mx,b[3]),(mx,my,b[2],b[3])): o+=cell(q,depth+1)
        return o
    return [slim(f) for f in fs]
N=14
cells=[]
for i in range(N):
    for j in range(N):
        a=lon0-dlon+2*dlon*i/N; b=lat0-dlat+2*dlat*j/N
        cells.append((a,b,a+2*dlon/N,b+2*dlat/N))
out={}
with cf.ThreadPoolExecutor(10) as ex:
    for k,r in enumerate(ex.map(cell,cells)):
        for f in r: out[f['id']]=f
json.dump(list(out.values()),open(S+'meta_osm.json','w'))
print(len(out),'pictures')
