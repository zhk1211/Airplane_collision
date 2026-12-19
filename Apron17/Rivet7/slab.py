"""R7.6b | one-pass export for progressively split glass.
The signed 7.6 source and all incoming trajectories remain read-only. Reuse
the exact carrier, child and contact laws. Reserve one set of final Blender
buffers and isolate both vertex rings before any longitudinal reduction.
"""
from functools import lru_cache
import numpy as np
from solid import Solid, BASE, DEPTH, topology, separate, unit


def lower(points,counts):
    """Lowest z per die, even for the final die in a mixed-height batch."""
    half=len(points)//2
    off=np.cumsum(counts,dtype='i')-counts
    if len(points)!=2*half or off[-1]+counts[-1]!=half or (counts<3).any():
        raise ValueError('Unpaired prism rings')
    return np.minimum.reduceat(np.minimum(points[:half,2],points[half:,2]),off)


@lru_cache(1)
def full_chunk():
    return topology(np.full(60000,4,dtype='i'))


class Packed(Solid):
    def mesh(self,i,shutter=True):
        if self.mode!='split' or self.nose is None:raise ValueError('Expected a matched split take')
        t=self.clock[i]
        state=self.flag[i]
        split=((state>=3)&(self.breaks<=t))|(state==4)
        intact=np.flatnonzero(self.birth>t)
        held=np.flatnonzero((state>0)&~split)
        children=int(self.num[split].sum())
        nc=len(intact)+len(held)+children
        half=4*(len(intact)+children)+int(self.num[held].sum())
        points=np.empty((half*2,3),'f')
        indices=np.empty(half*6,'i')
        starts=np.empty(2*nc+half,'i')
        material=np.empty_like(starts)
        speeds=np.empty_like(points) if shutter else None
        self.uv=np.zeros_like(points)
        self.stats=dict(intact=len(intact),attached=int((state==1).sum()),air=int((state==3).sum()),
            parked=int((state==4).sum()),split=int(split.sum()),children=0,corrected=0,max_correction_m=0.,
            max_layer_m=self.layers[i][0],area_error_m2=self.layers[i][1])
        nv=nl=nf=0
        def append(pos,u,v,omega,vel,cnt,xy,style,rim,tex,settled,burial):
            nonlocal nv,nl,nf
            if not len(pos):return
            b,idx,st=full_chunk() if len(cnt)==60000 and (cnt==4).all() else topology(cnt)
            h=len(b); rows=slice(nv,nv+2*h); faces=slice(nf,nf+len(st))
            d=unit(np.cross(v,u))[b]*np.float32(.5*DEPTH)
            c=u[b]*xy[:,0,None]+v[b]*xy[:,1,None]
            owner=np.tile(b,2)
            loc=np.concatenate([c-d,c+d])
            p=pos[owner]+loc
            z=lower(p,cnt)
            p[:,2]+=np.where(settled,BASE+burial-z,np.maximum(0.,BASE-z))[owner]
            if not settled.all():
                n,corr=separate(p,owner,self.nose)
                self.stats['corrected']+=n
                self.stats['max_correction_m']=max(self.stats['max_correction_m'],corr)
            if shutter:speeds[rows]=vel[owner]+np.cross(omega[owner],loc)
            if tex is not None:
                self.uv[nv:nv+h]=tex; self.uv[nv+h:nv+2*h]=tex
            points[rows]=p
            indices[nl:nl+len(idx)]=idx+nv
            starts[faces]=st+nl
            n=len(style)
            material[nf:nf+n]=style;material[nf+n:nf+2*n]=style
            material[nf+2*n:nf+len(st)]=rim[b]
            nv+=2*h; nl+=len(idx); nf+=len(st)

        if len(intact):
            p,u,v=self.panes[i,intact].transpose(1,0,2)
            j,k=max(0,i-1),min(239,i+1)
            vel=(self.panes[k,intact,0]-self.panes[j,intact,0])*(30./(k-j))
            z=np.zeros(len(p),dtype='i')
            base=np.array([[-1.376,-1.686],[1.376,-1.686],[1.376,1.686],[-1.376,1.686]],dtype='f')
            append(p,u,v,np.zeros_like(u),vel,z+4,np.tile(base,(len(p),1)),z,z+1,None,z>0,z*0.)
        if len(held):
            p,u,v,w,spd=self.carrier(i,held)
            stay=state[held]==1
            cnt=self.num[held]
            at=np.cumsum(cnt,dtype='i')-cnt
            b=np.repeat(np.arange(len(held),dtype='i'),cnt)
            xy=self.rim[self.offset[held][b]+np.arange(len(b))-at[b]]
            left=np.maximum(0.,self.release[held].astype('f')-t)
            age=t-self.birth[self.panel[held]]
            ridge=.021+.89*np.exp(-left/6.7)+.095*np.exp(-age/2.5)
            coord=np.column_stack([self.film[held[b]]+xy,ridge[b]]).astype('f')
            style=np.where(stay,2,4).astype('i')
            append(p,u,v,w,spd,cnt,xy,style,style+1,coord,np.zeros(len(held),bool),0.)
        if split.any():
            self.children(i,split,self.level[i].astype('f')*DEPTH,append)
        if (nv,nl,nf)!=(len(points),len(indices),len(starts)) or not np.isfinite(points).all():
            raise ValueError('Incomplete slab buffers')
        return points,indices,starts,material,speeds
