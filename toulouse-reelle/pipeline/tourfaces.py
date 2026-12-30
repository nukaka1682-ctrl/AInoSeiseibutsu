"""塔・丸屋根の面の絵の棚（tours/*.webp、40 px/m）を作る道具。ゲームの部品は tours.py。
使い方: python3 tourfaces.py coupe   … 360° 写真から塔の面を切り出す（$OUT/twr/塔_番号.npz）
        python3 tourfaces.py         … 切り出しと、測った窓の寸法から描いた絵で棚を作る（写真のうつりが悪い塔は、窓や飾りを寸法どおりに描き、れんがは本物の写真をしきつめる）"""
import sys, os, math, cv2, numpy as np
from common import *
O = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'tours'); CUT = OUT + '/twr'; D = 40; S = []
TOURS = {(574000, 6280000): 'sernin:1178,1180,1206,1201,1190,1209', (573500, 6279000): 'nicolas:1654,1652', (574500, 6279250): 'augustins:1960,1958,1961', (574500, 6278000): 'immac:1351', (573750, 6278750): 'chateau:147,141,138,143', (573250, 6279000): 'grave:1628,1629,1624,1656,1653'}
def coupe():
    """塔の面（壁の表の番号）を写真から切り出す"""
    import charts as CH, facades as F, tours as TO
    os.makedirs(CUT, exist_ok=True)
    for (X, Y), a in TOURS.items():
        B, W, C = CH.build(X, Y); sc = F.Scene(B, X, Y); img = F.Images(nsd=60, nhd=7); F.poses(); n, ks = a.split(':')
        for i in map(int, ks.split(',')):
            c = C[i]; f = TO.face(c); assert f and f[0] == n, (i, f); p = F.plan(c, sc, img, 40.); im, cov = F.render(c, p, img, [(c['z1'], c['z0'], 40.)])[0]; np.savez(f'{CUT}/{n}_{i}.npz', im=im, cov=cov, z0=c['z0'], z1=c['z1'], len=c['len'], f=f[1:3])
def src(n):
    z=np.load(f'{CUT}/{n}.npz'); im,cov=z['im'].copy(),z['cov']; cov=cv2.resize(cov,(im.shape[1],im.shape[0])); return im,cov>100
def mirror(im,ok,ax,side):
    """左右対称にする: ax = 軸の位置（0..1）、side = 使う半分"""
    h,w=im.shape[:2]; x=int(round(ax*w)); a=im[:,:x] if side=='L' else im[:,x:][:,::-1]; m=ok[:,:x] if side=='L' else ok[:,x:][:,::-1]; k=w//2; a,m=a[:,-k:],m[:,-k:]
    if a.shape[1]<k: a=cv2.resize(a,(k,h),interpolation=cv2.INTER_CUBIC); m=cv2.resize(m.astype(np.uint8),(k,h))>0
    return np.hstack([a,a[:,::-1]]),np.hstack([m,m[:,::-1]])
def fill(im,ok): return im if ok.all() else cv2.inpaint(im,(~ok).astype(np.uint8),5,cv2.INPAINT_TELEA)
def flat(im,p=.6,s=1.2):
    """大きな明暗のむらを弱める"""
    a=im.astype(np.float32)+4; b=cv2.GaussianBlur(a,(0,0),s*D,borderType=cv2.BORDER_REFLECT); return np.clip(a*(b.mean((0,1))/b)**p-4,0,255).astype(np.uint8)
def grade(im,col,sat=1.6,con=1.,m=None):
    """平均の色を col（BGR）に、色の差を sat 倍、明暗の差を con 倍に"""
    a=cv2.cvtColor(im.astype(np.float32)/255,cv2.COLOR_BGR2LAB); t=cv2.cvtColor(np.float32([[col]])/255,cv2.COLOR_BGR2LAB)[0,0]; u=a.reshape(-1,3) if m is None else a[m]; u=u.mean(0); a=(a-u)*np.float32([con,sat,sat])+t; a[...,0]=np.clip(a[...,0],3,97); a[...,1:]=np.clip(a[...,1:],-20,60); return (np.clip(cv2.cvtColor(a.astype(np.float32),cv2.COLOR_LAB2BGR),0,1)*255).astype(np.uint8)
def sharp(im,k=.5): a=im.astype(np.float32); return np.clip(a+k*(a-cv2.GaussianBlur(a,(0,0),2.2)),0,255).astype(np.uint8)
def put(n,im): cv2.imwrite(f'{O}/{n}.webp',im,[cv2.IMWRITE_WEBP_QUALITY,88]); S.append((n,im))
Q=4; rng=np.random.default_rng(5); _B0=[]
def briques():
    if not _B0: b0,_=src('chateau_138'); b0=flat(b0,.9,.5)[120:520,4:60]; _B0.append(cv2.GaussianBlur(b0,(0,0),.5))
    return _B0[0]
def brick(W,H,col,v=1.):
    """本物のれんがの写真（給水塔）をしきつめて、色を col に"""
    b0=briques()
    w,h=int(round(W*D)),int(round(H*D)); t=np.hstack([b0,b0[:,::-1]]); t=np.vstack([t,t[::-1]]); ny,nx=h//t.shape[0]+2,w//t.shape[1]+2; a=np.tile(t,(ny,nx,1))[37:37+h,11:11+w]; n=cv2.resize(rng.normal(0,1,(max(2,h//24+2),max(2,w//24+2))).astype(np.float32),(w,h),interpolation=cv2.INTER_CUBIC); a=grade(a,col,1.,1.3*v).astype(np.float32)*(1+.05*n)[...,None]; return np.clip(a,0,255)
class Pic:
    """m の座標（x: まん中が 0、z: 下が 0）で描く。4 倍の細かさで形の濃さを作ってから重ねる"""
    def __init__(s,W,H,col): s.W,s.H=W,H; s.a=brick(W,H,col); s.h,s.w=s.a.shape[:2]
    def pt(s,P): return np.round(np.c_[(np.asarray(P,float)[:,0]+s.W/2)*s.w/s.W*Q,(s.H-np.asarray(P,float)[:,1])*s.h/s.H*Q]*16).astype(np.int32)
    def mask(s,P,blur=0.):
        m=np.zeros((s.h*Q,s.w*Q),np.uint8)
        for p in P: cv2.fillPoly(m,[s.pt(p)],255,cv2.LINE_AA,4)
        m=cv2.resize(m,(s.w,s.h),interpolation=cv2.INTER_AREA).astype(np.float32)/255; return m if not blur else cv2.GaussianBlur(m,(0,0),blur*D)
    def fill(s,P,col,o=1.,tex=.5):
        m=s.mask(P)[...,None]*o; g=s.a.mean(-1,keepdims=True); g=1+tex*(g/cv2.GaussianBlur(g[...,0],(0,0),6)[...,None]-1); s.a=s.a*(1-m)+np.float32(col)*g*m
    def dark(s,P,k,blur=.06): s.a=s.a*(1-(1-k)*s.mask(P,blur)[...,None])
    def light(s,P,k,blur=.02): s.a=np.clip(s.a*(1+k*s.mask(P,blur)[...,None]),0,250)
    def out(s): return np.clip(cv2.GaussianBlur(s.a,(0,0),.55),0,255).astype(np.uint8)
box=lambda x0,x1,z0,z1:[(x0,z0),(x1,z0),(x1,z1),(x0,z1)]
arc=lambda x,z,r,z0,n=20:[(x-r,z0)]+[(x+r*math.cos(t),z+r*math.sin(t)) for t in np.linspace(math.pi,0,n)]+[(x+r,z0)]
mit=lambda x,z,r,e,z0:[(x-r,z0),(x-r,z),(x,z+e),(x+r,z),(x+r,z0)]                       # 山形の頭の窓
dia=lambda x,z,r,k=1.:[(x-r,z),(x,z+k*r),(x+r,z),(x,z-k*r)]
def line(a,b,w): a,b=np.array(a,float),np.array(b,float); d=(b-a)/np.hypot(*(b-a)); n=np.array([-d[1],d[0]])*w/2; return [a+n,b+n,b-n,a-n]
def ledge(p,z,h,col,o=.03):
    """水切り: 上が明るく、下に影"""
    p.dark([box(-9,9,z-.16,z)],.62,.05); p.fill([box(-9,9,z,z+h)],col,.8); p.light([box(-9,9,z+h*.6,z+h)],.12)
def dents(p,z,h,st,k=.45):
    n=int(p.W/st); s=p.W/n; p.dark([box(-p.W/2+(i+.28)*s,-p.W/2+(i+.78)*s,z,z+h) for i in range(n)],k,.012)
def cols(p,X,z0,z1,w,col):
    for x in X:
        p.fill([box(x-w/2,x+w/2,z0,z1)],col); p.dark([box(x+w*.18,x+w/2+.02,z0,z1)],.72,.02); p.light([box(x-w*.32,x-w*.02,z0,z1)],.1,.015); p.fill([[(x-w*.62,z1),(x-w*.95,z1+.2),(x+w*.95,z1+.2),(x+w*.62,z1)]],np.float32(col)*1.03); p.dark([box(x-w*.9,x+w*.9,z1-.035,z1)],.7,.012); p.fill([box(x-w*.85,x+w*.85,z0-.12,z0)],np.float32(col)*.97)
def hole(p,P): p.fill([P],(34,33,42),1.,.0); p.dark([P],.75,.1)
def roman(W,H,col,st,top=.0):
    """円いアーチの 2 連窓（サン・セルナンの下の 3 段）"""
    p=Pic(W,H,col); x=.185*W; r=.088*W; zs=.60*H; z0=.10*H; b=np.float32(col)
    for s in(-1,1):
        p.fill([arc(s*x,zs,r+.40,zs)],np.float32(st)*.96,.75); p.dark([arc(s*x,zs,r+.31,zs)],.80,.02); p.fill([arc(s*x,zs,r+.28,zs)],b*.98,.9); p.dark([arc(s*x,zs,r+.19,z0)],.60,.03); p.fill([arc(s*x,zs,r+.13,z0)],b*.62,.9); hole(p,arc(s*x,zs,r,z0))
    w=.15; cols(p,[-x-r-.15,-x+r+.15,x-r-.15,x+r+.15],z0+.12,zs-.2,w,st); cols(p,[-x-r-.42,x+r+.42],z0+.12,zs-.2,w*.85,np.float32(st)*.96)
    ledge(p,z0-.10,.13,np.float32(st)*.9); ledge(p,.93*H,.11,np.float32(st)*.92); dents(p,.905*H,.10,.17); p.light([box(-9,9,.96*H,H)],.05); return p.out()
def mitre(W,H,col,st,k=1.,frise=False,three=False):
    """山形アーチの 2 連窓と、上のひし形（サン・セルナンの上の 2 段・ジャコバン・オーギュスタン）"""
    p=Pic(W,H,col); b=np.float32(col); T=H*k; x=.19*W; r=.086*W; z0=.09*T; zs=.50*T; e=r*1.25; za=zs+e
    for s in(-1,1): p.fill([mit(s*x,zs,r+.27,(r+.27)*1.25,zs-.05)],np.float32(st)*.95,.7); p.dark([mit(s*x,zs,r+.19,(r+.19)*1.25,zs-.05)],.74,.02); p.fill([mit(s*x,zs,r+.16,(r+.16)*1.25,z0)],b*.93,.9); p.dark([mit(s*x,zs,r+.10,(r+.10)*1.25,z0)],.58,.03); hole(p,mit(s*x,zs,r,e,z0))
    cols(p,[-x-r-.13,-x+r+.13,x-r-.13,x+r+.13],z0+.12,zs-.2,.14,st)
    zc=zs+(r+.27)*1.25+.30*T/4.5; d=min(.36,.12*W); p.fill([dia(0,zc,d+.09,1.15)],np.float32(st)*.95,.7); p.dark([dia(0,zc,d+.01,1.15)],.72,.02); p.fill([dia(0,zc,d-.03,1.15)],b*.96); hole(p,dia(0,zc,d*.42,1.15))
    q=[]                                                                                       # 大きな山形のふち
    for s in(-1,1): q+= [line((s*.485*W,zs+.12),(0,zc+(d+.09)*1.15+.16),.10)]
    p.dark([[(a,b_-.06) for a,b_ in l] for l in q],.72,.02); p.fill(q,np.float32(st)*.92,.75)
    if three:
        for s in(-1,1): p.fill([dia(s*.36*W,zc+.12,d*.62,1.15)],np.float32(st)*.92,.6); hole(p,dia(s*.36*W,zc+.12,d*.36,1.15))
    ledge(p,z0-.12,.13,np.float32(st)*.9)
    if frise: ledge(p,.745*H,.09,np.float32(st)*.9); dents(p,.715*H,.12,.2); ledge(p,.90*H,.12,np.float32(st)*.92); dents(p,.865*H,.13,.17)
    else: ledge(p,.935*T,.11,np.float32(st)*.92); dents(p,.905*T,.10,.17)
    return p
def colonnes(p,X,z0,z1,w,col):
    """太い白い石の細柱（まるい陰、柱頭と台）"""
    for x in X:
        c=np.float32(col); p.dark([box(x-w/2-.05,x+w/2+.07,z0-.1,z1+.2)],.72,.03); p.fill([box(x-w/2,x+w/2,z0,z1)],c,1.,.25); p.dark([box(x+w*.20,x+w/2+.01,z0,z1)],.74,.03); p.light([box(x-w*.34,x+w*.02,z0,z1)],.09,.03)
        p.fill([[(x-w*.55,z1-.02),(x-w*.85,z1+.20),(x+w*.85,z1+.20),(x+w*.55,z1-.02)]],c*1.02,1.,.25); p.dark([box(x-w*.6,x+w*.6,z1-.05,z1-.01)],.62,.012); p.fill([box(x-w*.8,x+w*.8,z0-.15,z0)],c*.97,1.,.25)
def cadre(p,st,H):
    """面の両はしの石の柱と、上下の水切り（サン・セルナン）"""
    W=p.W; c=np.float32(st)
    for s in(-1,1): a=s*(W/2-.11); p.dark([box(a-.17,a+.17,0,H)],.74,.03); p.fill([box(a-.11,a+.12,-.1,H+.1)],c*.98,1.,.3); p.dark([box(a+.05,a+.12,0,H)],.82,.03)
def roman2(W,H,col,st):
    """サン・セルナンの下の 3 段: 白い石の太いアーチと柱、奥に赤いれんが"""
    p=Pic(W,H,col); k=W/4.47; x=.735*k; r=.29*k; zs=.60*H; z0=.115*H; b=np.float32(col); c=np.float32(st); cadre(p,st,H)
    for s in(-1,1):
        p.dark([arc(s*x,zs,r+.52,zs)],.70,.03); p.fill([arc(s*x,zs,r+.47,zs)],c*.98,1.,.3); p.dark([arc(s*x,zs,r+.30,zs)],.66,.02); p.fill([arc(s*x,zs,r+.27,zs-.05)],b*np.float32((.82,.86,.98)),1.); p.dark([arc(s*x,zs,r+.17,zs-.05)],.70,.015); p.fill([arc(s*x,zs,r+.15,z0)],c*.80,1.,.4); p.dark([arc(s*x,zs,r+.07,z0)],.55,.03); hole(p,arc(s*x,zs,r,z0))
    colonnes(p,[-.135*k,.135*k],z0+.16,zs-.2,.235*k,st); colonnes(p,[-x-r-.17,x+r+.17],z0+.16,zs-.2,.24*k,st); colonnes(p,[-x-r-.44,x+r+.44],z0+.16,zs-.2,.18*k,c*.96)
    ledge(p,z0-.16,.17,c*.92); ledge(p,.905*H,.19,c*.97); dents(p,.87*H,.13,.19,.5); p.fill([box(-9,9,.965*H,H+.1)],c*.93,.8); return p.out()
def mitre2(W,H,col,st,k=1.,frise=False):
    """サン・セルナンの上の 2 段: 山形アーチとひし形、白い石の太いふち"""
    p=Pic(W,H,col); b=np.float32(col); c=np.float32(st); T=H*k; m=W/3.89; x=.70*m; r=.265*m; z0=.095*T; zs=.50*T; e=r*1.3; cadre(p,st,H)
    zc=zs+(r+.42)*1.3+.20*T/4.5; d=.34*m; q=[]
    for s in(-1,1): q+=[line((s*.47*W,zs-.02),(0,zc+d*1.2+.42),.24)]
    p.dark([[(a,b_-.09) for a,b_ in l] for l in q],.66,.03); p.fill(q,c*.97,1.,.3)
    for s in(-1,1): p.dark([mit(s*x,zs,r+.44,(r+.44)*1.3,zs-.05)],.70,.03); p.fill([mit(s*x,zs,r+.40,(r+.40)*1.3,zs-.05)],c*.98,1.,.3); p.dark([mit(s*x,zs,r+.24,(r+.24)*1.3,zs-.05)],.66,.02); p.fill([mit(s*x,zs,r+.21,(r+.21)*1.3,zs-.05)],b*np.float32((.82,.86,.98)),1.); p.fill([mit(s*x,zs,r+.12,(r+.12)*1.3,z0)],c*.80,1.,.4); p.dark([mit(s*x,zs,r+.06,(r+.06)*1.3,z0)],.55,.03); hole(p,mit(s*x,zs,r,e,z0))
    p.dark([dia(0,zc,d+.21,1.2)],.72,.03); p.fill([dia(0,zc,d+.17,1.2)],c*.98,1.,.3); p.dark([dia(0,zc,d+.03,1.2)],.68,.02); p.fill([dia(0,zc,d,1.2)],b*.92,1.); hole(p,dia(0,zc,d*.45,1.2))
    colonnes(p,[-.125*m,.125*m],z0+.15,zs-.2,.215*m,st); colonnes(p,[-x-r-.15,x+r+.15],z0+.15,zs-.2,.21*m,st); colonnes(p,[-x-r-.39,x+r+.39],z0+.15,zs-.2,.16*m,c*.96)
    ledge(p,z0-.15,.16,c*.92)
    if frise: ledge(p,.755*H,.13,c*.95); dents(p,.72*H,.13,.2,.5); ledge(p,.885*H,.14,c*.96); dents(p,.85*H,.14,.18,.5)
    else: ledge(p,.915*T,.18,c*.97); dents(p,.88*T,.13,.19,.5)
    return p
def library():
    BR=(84,114,166); ST=(168,192,208); S.clear()
    put('sernin1',roman2(4.47,4.85,BR,ST)); put('sernin2',roman2(4.14,4.8,BR,ST)); put('sernin3',mitre2(3.89,5.1,BR,ST).out()); p=mitre2(3.60,6.1,BR,ST,.74,True); p.fill([box(-1.8+.36+i*.62,-1.8+.36+.40+i*.62,5.47,5.93) for i in range(5)],(176,168,160),1.,0.); p.dark([box(-1.8+.36+i*.62,-1.8+.36+.40+i*.62,5.86,5.93) for i in range(5)],.6,.02); put('sernin4',p.out())
    put('jacobins',mitre(2.86,4.4,(84,112,158),(150,170,188),1.,False,True).out())
    p=mitre(3.06,7.1,(104,126,160),(150,170,190),.62,False,True); H=7.1
    for s in(-1,1): P=box(s*.2*3.06-.21,s*.2*3.06+.21,.70*H,H+.1); p.dark([box(s*.2*3.06-.27,s*.2*3.06+.27,.70*H,H+.1)],.7,.03); hole(p,P)
    ledge(p,.625*H,.36,np.float32((150,168,186))); dents(p,.60*H,.14,.2); p.dark([box(-9,9,H-.45,H+.1)],.62,.16); put('augustins',p.out())
    im,ok=src('nicolas_1654'); put('nicolas',sharp(grade(flat(im,.4),(98,120,158),1.15,1.05),.3)); im,ok=src('immac_1351'); im=im[:int(7.1*D)]; put('immac',grade(im,(104,136,182),.9,1.)); im=grade(im,(104,136,182),.9,1.)[int(.10*D):int(1.62*D)]; put('immacg',cv2.resize(im,None,fx=1.34,fy=1.,interpolation=cv2.INTER_CUBIC))
    cg=[]
    for n,k in (('chat10',147),('chat11',141),('chat12',138)): im,ok=src(f'chateau_{k}'); cg.append(grade(flat(fill(im,ok),.5,2.),(84,108,156),1.,1.))
    r=np.log((cg[0][:,-4:].astype(np.float32).mean(1)+12)/(cg[1][:,:4].astype(np.float32).mean(1)+12)); r=cv2.GaussianBlur(r[:,None],(1,0),1e-3,sigmaY=14); u=np.linspace(0,1,64,dtype=np.float32)[None,:,None]; cg[0]=np.clip((cg[0]+12)*np.exp(-.5*r*u**.7)-12,0,255).astype(np.uint8); cg[1]=np.clip((cg[1]+12)*np.exp(.5*r*(1-u)**.7)-12,0,255).astype(np.uint8)      # 合わせ目の明るさをそろえる
    q=cg[2]; q[:,-11:]=q[:,-12:-23:-1]
    for n,im in zip(('chat10','chat11','chat12'),cg): put(n,im)
    a=np.hstack([S[-3][1],S[-2][1]]); c=a[:,32:96]; im=c.copy(); put('chat7',im)                      # 窓がまん中の面 = 10 と 11 の合わせ目をまん中に
    g,ok=src('grave_1628'); g=grade(g,(76,103,150),1.,1.,ok); h,w=g.shape[:2]; f=lambda z:int(round((40.2-z)*D))          # 窓のある面。上 1.5 m は丸屋根のふち（銅板）
    cu=lambda n,m:np.clip(np.float32((64,69,67))*(1+.10*cv2.resize(rng.normal(0,1,(n//10+2,m//10+2)).astype(np.float32),(m,n),interpolation=cv2.INTER_CUBIC))[...,None],0,255).astype(np.uint8)
    gy=cv2.cvtColor(g,cv2.COLOR_BGR2GRAY).astype(np.float32); gy=gy-cv2.GaussianBlur(gy,(0,0),9); y0,y1=f(38.3),f(34.9); x0=int(.42*w); ref=gy[y0:y1,x0-3:x0+4].mean(1); sh=np.zeros(w)
    for x in range(w):                                                                     # 円い胴を平らな面に写したための、軒の線の曲がりをなおす
        c_=gy[y0-26:y1+26,max(0,x-3):x+4].mean(1); k_=ok[y0-26:y1+26,max(0,x-3):x+4].mean(1)>.5; v=[(np.corrcoef(ref,c_[26+d_:26+d_+len(ref)])[0,1] if k_[26+d_:26+d_+len(ref)].mean()>.7 else -1,d_) for d_ in range(-20,27)]; sh[x]=max(v)[1] if max(v)[0]>.45 else np.nan
    q=np.arange(w); k_=np.isfinite(sh); c2=np.polyfit(q[k_],sh[k_],2); r_=np.abs(np.polyval(c2,q)-sh); k_&=r_<5; c2=np.polyfit(q[k_],sh[k_],2); sh=np.polyval(c2,q)-np.polyval(c2,x0); print('bend px',sh[[0,w//4,w//2,3*w//4,w-1]].round(1),k_.mean())
    yy,xx=np.mgrid[0:h,0:w].astype(np.float32); wt=np.clip((40.2-yy/D-33.7)/1.1,0,1); mv=(yy+sh[None].astype(np.float32)*wt).astype(np.float32); g=cv2.remap(g,xx,mv,cv2.INTER_LINEAR,borderMode=cv2.BORDER_REPLICATE); ok=cv2.remap(ok.astype(np.uint8),xx,mv,cv2.INTER_NEAREST)>0
    r0=int(np.argmax(ok[:,:int(.6*w)].all(1)))+1; ed=np.median(g[:,int(.68*w):int(.80*w)],1,keepdims=True).astype(np.uint8); im_=f(33.65),f(30.9); ed[im_[0]:im_[1]]=np.linspace(ed[im_[0]-3,0],ed[im_[1]+3,0],im_[1]-im_[0])[:,None]; n=cv2.GaussianBlur(rng.normal(0,1,(h,w)).astype(np.float32),(0,0),.8)*6; row=lambda W_:np.clip(np.repeat(ed,W_,1).astype(np.float32)+n[:,:W_,None],0,255).astype(np.uint8)
    sx=30; g=np.hstack([g[:,w-1-sx:w-1-2*sx:-1],g[:,:w-sx]]); g[:r0]=row(w)[:r0]
    e=g.copy(); t=f(38.75); e[:t]=cu(t,w); e[t-4:t+3]=(60,70,66); put('grave0',e)
    print('grave top row',r0,'t',t,[tuple(int(v) for v in ed[f(z),0]) for z in (39.5,38.4,37.5,36.5,35,33,31,29,27,26,25.4)])
    o=row(w).astype(np.uint8); zc0,zc1=33.75,34.45; p=Pic(w/D,h/D,(76,103,150)); p.a=o.astype(np.float32); zz=lambda z:z-(40.2-h/D)
    for s in(-1,1):
        x=s*.86; p.light([box(x-.52,x+.52,zz(26.1),zz(zc1))],.05,.01); p.dark([box(x+.50,x+.60,zz(26.1),zz(zc1))],.70,.02); p.light([box(x-.55,x-.49,zz(26.1),zz(zc1))],.16,.012); p.dark([box(x-.62,x+.62,zz(zc0)-.1,zz(zc0))],.75,.03)
        p.fill([[(x-.48,zz(zc0)),(x-.62,zz(zc1)),(x+.62,zz(zc1)),(x+.48,zz(zc0))]],(118,134,146)); p.dark([box(x-.40+i*.27,x-.28+i*.27,zz(zc0)+.08,zz(zc0)+.42) for i in range(4)],.6,.03); p.fill([box(x-.6,x+.6,zz(25.75),zz(26.1))],(112,126,138)); p.dark([box(x-.62,x+.62,zz(25.66),zz(25.75))],.7,.03)
    o=p.out(); o[:t]=cu(t,w); o[t-4:t+3]=(60,70,66); put('grave1',o)
    c=(66,74,78); p=Pic(.90,6.1,c); p.a=np.full_like(p.a,c)*(1+.05*rng.normal(0,1,p.a.shape[:2]))[...,None]; p.a=p.a.astype(np.float32); P=arc(0,4.35,.36,.95); p.dark([arc(0,4.35,.43,.9)],.6,.03); p.fill([P],(150,146,138),1.,0.); p.light([box(-.3,.3,1.2,3.0)],.18,.2); p.fill([box(-.02,.02,.95,4.7),box(-.36,.36,2.6,2.64),box(-.36,.36,3.6,3.64)],(60,64,66),1.,0.)
    for z in (.55,5.0,5.45): ledge(p,z,.12,np.float32(c)*1.12)
    p.dark([box(-9,9,5.55,6.2)],.62,.05); put('lant0',p.out())
    p=Pic(.90,6.1,c); p.a=(np.full_like(p.a,c)*(1+.05*rng.normal(0,1,p.a.shape[:2]))[...,None]).astype(np.float32); p.light([box(-.26,.05,.7,4.9)],.14,.05); p.dark([box(.2,.34,.7,4.9),box(-.42,-.32,.7,4.9)],.62,.03)
    for z in (.55,5.0,5.45): ledge(p,z,.12,np.float32(c)*1.12)
    p.dark([box(-9,9,5.55,6.2)],.62,.05); put('lant1',p.out())
    put('sombre',np.clip(np.float32((58,64,69))*(1+.05*rng.normal(0,1,(96,96)))[...,None],0,255).astype(np.uint8)); put('brique',np.clip(brick(3.2,3.2,(98,122,164)),0,255).astype(np.uint8)); p=Pic(3.2,3.2,(140,158,172)); n=cv2.resize(rng.normal(0,1,(16,16)).astype(np.float32),(p.w,p.h),interpolation=cv2.INTER_CUBIC); p.a=np.clip(np.float32((142,160,174))*(1+.04*n+.03*rng.normal(0,1,n.shape))[...,None],0,255).astype(np.float32); p.dark([box(-9,9,z-.008,z+.008) for z in np.arange(0,3.3,.4)]+[box(x+(i%2)*.4-.008,x+(i%2)*.4+.008,i*.4,i*.4+.4) for i in range(8) for x in np.arange(-2,2,.8)],.72,.004); put('pierre',p.out())
    h=max(i.shape[0] for _,i in S); g=[]
    for n,i in S: q=np.pad(i,((18,h-i.shape[0]),(0,max(8,70-i.shape[1])),(0,0)),constant_values=255); cv2.putText(q,n,(1,12),0,.4,(0,0,200),1,16); g.append(q)
    k=len(g)//2; A=[np.hstack(g[:k]),np.hstack(g[k:])]; w=max(a.shape[1] for a in A); o=np.vstack([np.pad(a,((0,0),(0,w-a.shape[1]),(0,0)),constant_values=255) for a in A]); cv2.imwrite(f'{CUT}/library.jpg',cv2.resize(o,None,fx=1.5,fy=1.5,interpolation=cv2.INTER_CUBIC),[1,90]); print(o.shape,sum(os.path.getsize(f'{O}/{n}.webp') for n,_ in S)//1024,'KB')

if __name__ == '__main__': coupe() if sys.argv[1:] == ['coupe'] else library()
