# 写真を地面に投影した図（真上から）と 5 cm 航空写真を並べる
import sys,numpy as np,cv2,subprocess
sys.path.insert(0,'/home/user/AInoSeiseibutsu/toulouse-reelle/pipeline')
from common import *
import laspy
pid=sys.argv[1]; hcam=float(sys.argv[2]); out=sys.argv[3]; H=float(sys.argv[4]) if len(sys.argv)>4 else 15
m=pano_meta()[pid]; p=f'{RAW}/pano/{pid}.jpg'; assert fetch(pano_url(m),p)
im=cv2.imread(p,cv2.IMREAD_REDUCED_COLOR_2); hh,ww=im.shape[:2]
x,y=to_l93(m['lon'],m['lat'])
c=laspy.CopcReader.open(lidar_path(x,y)); q=c.query(laspy.copc.Bounds(mins=np.array([x-4,y-4]),maxs=np.array([x+4,y+4])))
z=np.asarray(q.z)[np.asarray(q.classification)==2]; zg=np.median(z)
res=0.05; n=int(2*H/res)
gx,gy=np.meshgrid(x-H+(np.arange(n)+.5)*res, y+H-(np.arange(n)+.5)*res)
P=np.stack([gx.ravel(),gy.ravel(),np.full(n*n,zg)],1)
h=(m['h'] if m['h'] else m['az'])+grid_north_offset(m['lon'],m['lat'])
R=rot_pano(h,m['p'] or 0,m['r'] or 0)
u,v,d=project_equirect(P,np.array([x,y,zg+hcam]),R,ww,hh)
I=cv2.remap(im,(u-.5).reshape(n,n).astype(np.float32),(v-.5).reshape(n,n).astype(np.float32),cv2.INTER_AREA if False else cv2.INTER_LINEAR,borderMode=cv2.BORDER_WRAP)
u_=f"https://data.geopf.fr/wms-r/wms?SERVICE=WMS&VERSION=1.3.0&REQUEST=GetMap&LAYERS=PCRS.LAMB93&STYLES=&CRS=EPSG:2154&BBOX={x-H},{y-H},{x+H},{y+H}&WIDTH={n}&HEIGHT={n}&FORMAT=image/jpeg"
subprocess.run(['curl','-sS','-m','60','-o',f'{RAW}/ortho/_a.jpg',u_]); A=cv2.imread(f'{RAW}/ortho/_a.jpg')
A2=np.clip(A.astype(float)*1.5,0,255).astype(np.uint8)
cv2.putText(I,'pano',(5,20),0,.6,(0,0,255),2); cv2.putText(A2,'ortho',(5,20),0,.6,(0,0,255),2)
O=np.hstack([I,A2]); cv2.imwrite(f'{WORK}/shots/{out}',O,[1,90]); print(O.shape,zg)
