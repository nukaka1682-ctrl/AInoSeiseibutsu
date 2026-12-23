# 点群を全方位写真に重ねて、位置合わせの精度を見る
import sys,json,numpy as np,laspy
sys.path.insert(0,'/home/user/AInoSeiseibutsu/toulouse-reelle/pipeline')
from common import *
from PIL import Image
pid=sys.argv[1]; hcam=float(sys.argv[2]) if len(sys.argv)>2 else 2.8; out=sys.argv[3] if len(sys.argv)>3 else 'ov.jpg'
m=pano_meta()[pid]
p=f'{RAW}/pano/{pid}.jpg'; assert fetch(pano_url(m),p)
x,y=to_l93(m['lon'],m['lat'])
R=60
import itertools
pts=[];cls=[]
for f in {lidar_path(a,b) for a in (x-R,x+R) for b in (y-R,y+R)}:
    with laspy.open(f) as r:
        from laspy import CopcReader
    c=CopcReader.open(f)
    q=c.query(laspy.copc.Bounds(mins=np.array([x-R,y-R]),maxs=np.array([x+R,y+R])))
    pts.append(np.c_[q.x,q.y,q.z]); cls.append(np.asarray(q.classification))
P=np.concatenate(pts);C=np.concatenate(cls)
g=(C==2)&(np.hypot(P[:,0]-x,P[:,1]-y)<3); zg=np.median(P[g,2]) if g.any() else np.nan
print('pts',len(P),'ground',zg,'alt',m['alt'],'h/p/r',m['h'],m['p'],m['r'],'az',m['az'])
gn=grid_north_offset(m['lon'],m['lat']); print('grid north offset',gn)
h=(m['h'] if m['h'] is not None else m['az'])+gn
Cc=np.array([x,y,zg+hcam]); Rm=rot_pano(h,m['p'] or 0,m['r'] or 0)
im=Image.open(p).convert('RGB').resize((4096,2048),Image.LANCZOS); A=np.array(im)
sel=np.isin(C,[6,17,67]); u,v,d=project_equirect(P[sel],Cc,Rm,4096,2048)
# 近い点を優先（粗い深さのバッファ）
gx=(u/8).astype(int)%512; gy=np.clip((v/8).astype(int),0,255); Z=np.full((256,512),1e9); np.minimum.at(Z,(gy,gx),d)
vis=d<Z[gy,gx]*1.03+0.3
u,v,d,z=u[vis],v[vis],d[vis],P[sel][vis][:,2]
col=np.zeros((len(u),3),np.uint8); t=np.clip((z-zg)/20,0,1); col[:,0]=255*t; col[:,1]=255*(1-abs(2*t-1)); col[:,2]=255*(1-t)
ui=u.astype(int)%4096; vi=np.clip(v.astype(int),0,2047)
A[vi,ui]=col
Image.fromarray(A[500:1500]).save(f'{WORK}/shots/{out}',quality=88)
