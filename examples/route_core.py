"""Conservative 2D terrain registration for archived AoW4 strategic screens.

All input is visible RGB. The map can change height, zoom or lighting between
screens; the returned coordinates are hover hypotheses, never move orders.
"""
import math
from collections import defaultdict
import numpy as np
from PIL import Image

class Refuse(ValueError):
    pass

def require(ok,message):
    if not ok:
        raise Refuse(message)

def field(x,y):
    return 105<=x<=1595 and 132<=y<=948 and not (x>1440 and y>784) and not (x<322 and y>808)

def avg(a,r):
    w=2*r+1
    v=np.pad(a,((r+1,r),(r+1,r)),mode="edge").astype(np.float64).cumsum(0).cumsum(1)
    return ((v[w:,w:]-v[:-w,w:]-v[w:,:-w]+v[:-w,:-w])/(w*w)).astype(np.float32)

def keypoints(im,low):
    # Reject the fixed top resource bar, leader column, minimap and army tray.
    y,x=np.indices(im.shape)
    mask=((x>70)&(x<780)&(y>76)&(y<462)&((x<761)|(y<398))&
          ((x>182)|(y<421))&(low<.74))
    g,h=np.gradient(im)
    gg,hh,gh=avg(g*g,3),avg(h*h,3),avg(g*h,3)
    corner=np.maximum(0,gg*hh-gh*gh)/(gg+hh+1)
    select=mask&(corner>12)
    for k in (1,2,3,4):
        for axis in (0,1):
            select &= (corner>np.roll(corner,k,axis))&(corner>=np.roll(corner,-k,axis))
    y,x=np.nonzero(select)
    rank=defaultdict(int)
    keep=[]
    for k in np.argsort(-corner[y,x]):
        key=x[k]//25,y[k]//22
        if rank[key]<3:
            keep.append(k);rank[key]+=1
    return np.column_stack((x[keep]*2+1,y[keep]*2+1))

class Terrain:
    def __init__(self,image):
        require(image.size==(1902,1233),"非标准分辨率")
        a=np.asarray(image.convert("RGB").resize((951,616),Image.Resampling.BILINEAR).convert("L"),dtype=np.float32)
        self.low=avg((a<47).astype(np.float32),17)
        self.xy=keypoints(a,self.low)
        require(len(self.xy)>=100,"可用地图纹理太少")
        self.band=avg(a,5)-avg(a,26)
        self.gray=avg(a,1)
    def desc(self,factor):
        dx=np.rint(np.arange(-15,16,3)*factor).astype(int)
        y=(self.xy[:,1]//2)[:,None,None]+dx[None,:,None]
        x=(self.xy[:,0]//2)[:,None,None]+dx[None,None,:]
        d=self.gray[y,x].reshape(len(y),-1)
        d-=d.mean(axis=1,keepdims=True)
        d/=np.sqrt((d*d).sum(axis=1,keepdims=True)+1)
        return d
    def clear(self,p):
        x,y=map(round,p)
        return field(x,y) and self.low[y//2,x//2]<.78

def pairs(a,b,scale):
    if scale==1:
        q=1.
    else:
        q=math.sqrt(scale)
    sim=np.einsum("id,jd->ij",a.desc(1/q),b.desc(q),optimize=False)
    i=np.arange(len(a.xy));j=sim.argmax(1)
    main=sim[i,j]
    mutual=sim.argmax(0)[j]==i
    sim[i,j]=-1
    other=sim.max(1)
    good=mutual&(main>.60)&(main-other>.018)
    return np.column_stack((a.xy[good],b.xy[j[good]],main[good]))

def combine(all_pairs):
    # Bound workspace on nearly identical pairs with thousands of matches.
    c=np.vstack(all_pairs)
    require(len(c)>=8,"没有足够的重叠地标")
    c=c[np.argsort(-c[:,4])]
    _,ix=np.unique(c[:,:4],axis=0,return_index=True)
    c=c[np.sort(ix)]
    if len(c)>500:
        cell=defaultdict(int);keep=[]
        for i,row in enumerate(c):
            key=int(row[0]//104),int(row[1]//95)
            if cell[key]<7:
                keep.append(i);cell[key]+=1
            if len(keep)>=500:
                break
        c=c[keep]
    return c

def proposals(c,guard):
    # Pitch gives a changing horizontal parallax as a function of screen y.
    # Test two-match seeds, then fit the full local affine map only to inliers.
    x,y,u,v,p=c.T
    i,j=np.triu_indices(len(c),1)
    ok=(abs(x[i]-x[j])>200)&(abs(y[i]-y[j])>50)
    i,j=i[ok],j[ok]
    sy=(v[i]-v[j])/(y[i]-y[j])
    dy=v[i]-sy*y[i]
    xx=x-951;yy=y+1110
    det=xx[i]*yy[j]-xx[j]*yy[i]
    norm=u-951
    sx=(norm[i]*yy[j]-norm[j]*yy[i])/(det+1e-6)
    sh=(norm[j]*xx[i]-norm[i]*xx[j])/(det+1e-6)
    dx=951-951*sx+1110*sh
    ok=(sy>.42)&(sy<2.48)&(sx>.55)&(sx<1.82)&(sy>.53*sx)&(sy<1.69*sx)&(abs(sh)<.95)
    sx,sy,sh,dx,dy=[z[ok]for z in(sx,sy,sh,dx,dy)]
    if not len(sx):
        return
    if len(sx)>13500:
        ix=np.random.default_rng(441).choice(len(sx),13500,replace=False)
        sx,sy,sh,dx,dy=[z[ix]for z in(sx,sy,sh,dx,dy)]
    scores=[]
    for start in range(0,len(sx),512):
        guard()
        r=slice(start,start+512)
        a=sx[r,None]*x+sh[r,None]*y+dx[r,None]-u
        b=sy[r,None]*y+dy[r,None]-v
        d=np.square(a/32)+np.square(b/25)
        scores.extend((np.maximum(0,1-d/3)*(p**2)).sum(1))
    seen=set()
    for k in np.argsort(-np.asarray(scores))[:1500]:
        key=(round((sx[k]*700+sh[k]*400+dx[k])/70),round((sy[k]*400+dy[k])/45),round(5*sx[k]),round(4*sy[k]))
        if key in seen:
            continue
        seen.add(key)
        yield np.array([[sx[k],0],[sh[k],sy[k]],[dx[k],dy[k]]])
        if len(seen)>=75:
            return

def fit(c,H):
    x=np.column_stack((c[:,:2],np.ones(len(c))))
    dest=c[:,2:4]
    for tol in (60,42,28,23,19):
        d=np.linalg.norm(x@H-dest,axis=1)
        g=d<tol
        if g.sum()<6 or min(np.ptp(x[g,:2],axis=0))<70:
            break
        weights=(c[g,4]**2/(1+np.square(d[g]/(tol*.7))))[:,None]
        h=np.linalg.lstsq(x[g]*weights,dest[g]*weights,rcond=None)[0]
        if abs(h[0,1])>.16 or abs(h[1,0])>1 or np.linalg.det(h[:2])<.22:
            break
        H=h
    d=np.linalg.norm(x@H-dest,axis=1)
    ok=d<25
    return H,c[ok],d[ok]

def spread(c):
    if not len(c):
        return 0
    return min(len(np.unique(np.floor(c[:,k:k+2]/80),axis=0)) for k in (0,2))

def agreement(a,b,H):
    # Independent check on a regular field grid. A single city label, a fixed
    # HUD element or one repeating army icon cannot establish scene agreement.
    yy,xx=np.mgrid[83:455:9,85:770:9]
    y=yy.ravel();x=xx.ravel()
    u,v=np.rint((np.column_stack((x*2.,y*2.,np.ones(len(x))))@H)/2).astype(int).T
    ok=(u>85)&(u<770)&(v>83)&(v<455)&((v<393)|(u<719))&((y<393)|(x<719))
    x,y,u,v=[z[ok] for z in (x,y,u,v)]
    good=(a.low[y,x]<.79)&(b.low[v,u]<.79)
    if good.sum()<270:
        return 0.,0
    src=a.band[y,x][good];dst=b.band[v,u][good]
    if min(src.std(),dst.std())<3:
        return 0.,0
    return float(np.corrcoef(src,dst)[0,1]),len(src)

def suitable(c):
    if len(c)<7 or spread(c)<6:
        return False
    for i in (0,2):
        pts=c[:,i:i+2]
        span=np.ptp(pts,axis=0)
        if span[0]<285 or span[1]<125 or np.linalg.svd(pts-pts.mean(axis=0),compute_uv=False)[-1]/np.sqrt(len(pts))<35:
            return False
    return True

class Registration:
    def __init__(self,a,b,guard=lambda:None):
        self.a,self.b=a,b
        guard()
        unit=pairs(a,b,1)
        fixed=unit[np.linalg.norm(unit[:,:2]-unit[:,2:4],axis=1)<=2.2]
        eye=np.eye(3,2)
        if spread(fixed)>=24 and len(fixed)>=36 and suitable(fixed):
            score,area=agreement(a,b,eye)
            if score>.68:
                self.best=(score,eye,fixed,np.zeros(len(fixed)),area)
                self.rivals=[]
                return
        pool=[unit]
        for factor in (.72,.84,.94,1.1,1.2,1.36,1.52,1.72):
            guard();pool.append(pairs(a,b,factor))
        c=combine(pool)
        candidates=[];seen=set()
        for model in proposals(c,guard):
            H,inliers,res=fit(c,model)
            key=tuple(np.rint(H[:2].ravel()*20))+tuple(np.rint(H[2]/75))
            if key in seen or not suitable(inliers):
                continue
            seen.add(key)
            r,area=agreement(a,b,H)
            if r<.18:
                continue
            candidates.append((r,H,inliers,res,area))
        require(candidates,"地图重叠不足、缩放不兼容或地标分布过窄")
        candidates.sort(key=lambda t:t[0]*min(1.,spread(t[2])/9),reverse=True)
        self.best=candidates[0]
        self.rivals=candidates[1:]
        corr,_,c,_,_=self.best
        require(corr>=.20 or (corr>=.18 and spread(c)>=13),"场景纹理复核不足")
    def summary(self):
        corr,h,c,d,area=self.best
        return dict(pairs=len(c),regions=spread(c),terrain=round(corr,3),
                    scale=[round(float(h[0,0]),3),round(float(h[1,1]),3)],
                    residual_p90=round(float(np.percentile(d,90)),1),grid=area)
    def point(self,p):
        require(self.a.clear(p),"旧点位于界面、弹窗或视野边缘")
        corr,H,c,d,area=self.best
        f=np.array([*p,1.])
        predicted=f@H
        require(self.b.clear(predicted),"目标已在视野外或被界面遮挡")
        dist=np.linalg.norm(c[:,:2]-p,axis=1)
        target_dist=np.linalg.norm(c[:,2:4]-predicted,axis=1)
        # Log-midpoint distances are symmetric under swapping views with zoom.
        near=np.sort(np.sqrt(dist*target_dist))
        require(near[0]<295 and near[3]<410,"目标附近缺少支持地标")
        for r,h,c2,_,_ in self.rivals:
            if r>=corr-.05 and spread(c2)>=spread(c)*.68 and np.linalg.norm(f@h-predicted)>65:
                raise Refuse("多个位置相似，停止推算")
        why=[]
        sx,sy=H[0,0],H[1,1]
        if not (.81<=sx<=1.23 and .69<=sy<=1.43 and .88<=sx/np.sqrt(sy)<=1.14):
            why.append("明显变焦或透视变化")
        if corr<.35 or area<650:
            why.append("纹理或重叠有限")
        if spread(c)<15 or near[3]>235 or max(dist.min(),target_dist.min())>250:
            why.append("局部地标稀疏")
        if np.any(np.asarray(p)<c[:,:2].min(0)-24) or np.any(np.asarray(p)>c[:,:2].max(0)+24):
            why.append("局部外推")
        if np.median(d)>14:
            why.append("残差较大")
        confidence="低" if why else "中" if corr<.64 or near[3]>135 or np.percentile(d,90)>16 else "高"
        search=max(12,int(np.ceil(np.percentile(d,90)+8+near[0]*.095)))
        if why:search=max(search,55)
        if spread(c)<10 or near[0]>215:search=max(search,90)
        return dict(hover=np.rint(predicted).astype(int).tolist(),confidence=confidence,
                    search_px=search,why=why)
