"""Read the sealed simulation. Reconstruct and integrate the actual meshes.
python3 check_solid.py precision --full   # all 240 frames incl. old prism error
python3 check_solid.py c05               # quick inspection, no evidence writes
python3 check_solid.py --common           # repeated physical instants, no rendering
"""
from pathlib import Path
import argparse,csv,ctypes,subprocess as sp,tempfile,contextlib,time
import numpy as np
from solid import Solid,skin_contacts,DEPTH,BASE
from crystal import Granules
from kit import load,atomic,sha
from inspect_track import read
from dice import ledger
from brush import footprint,grit
from glazing import W,H

PANES=40
VOL=4*W*H*PANES*DEPTH
NAMES=['unbroken','engaged','free','asleep']
KEYS=['prisms','volume','surface','frontal','low','smallest','largest']


@contextlib.contextmanager
def evaluator():
    with tempfile.TemporaryDirectory(dir='out') as tmp:
        obj=Path(tmp).resolve()/'prisms.so'
        sp.run(['clang++','-std=c++17','-O3','-Wall','-Wextra','-fPIC','-shared',
                'prisms.cpp','-o',str(obj)],check=True)
        audit=ctypes.CDLL(str(obj)).audit
        p=ctypes.c_void_p
        audit.argtypes=[p,p,p,p,ctypes.c_int,ctypes.c_int,ctypes.c_int,p]
        audit.restype=ctypes.c_int
        def measure(data):
            v,idx,st,mat,vel=data
            if (len(st)!=len(mat) or v.shape!=(len(v),3) or
                    not (np.isfinite(v).all() and (vel is None or
                         (vel.shape==v.shape and np.isfinite(vel).all())))):
                raise ValueError('Mesh or shutter mismatch')
            for a,kind in zip((v,idx,st,mat),('f','i','i','i')):
                if a.dtype!=np.dtype(kind) or not a.flags.c_contiguous:
                    raise ValueError('Unexpected mesh representation')
            table=np.zeros((len(NAMES),len(KEYS)),dtype='d')
            err=audit(v.ctypes.data,idx.ctypes.data,st.ctypes.data,mat.ctypes.data,
                      len(v),len(idx),len(st),table.ctypes.data)
            if err:raise ValueError('Prism audit failed at check '+str(err))
            return table
        yield measure


def fetch(track):
    k='hero' if track=='c05' else track
    src=Path('out/glazing/dice_'+k,track+'.glass')
    doc=load('evidence/dice_'+k+'.json')
    if sha(src)!=doc['files'][track]['sha'] or ledger(k)[1]!=doc['inputs']:
        raise ValueError('Not the published weighted cache')
    if load('out/trials/'+track+'.complete')['sha']['.bin']!=sha('out/trials/'+track+'.bin'):
        raise ValueError('Wrong steel reference')
    return src,read('out/trials/'+track)[0]['y']


def common():
    def load_track(track):
        src,nose=fetch(track)
        return Solid(src,track=='c05',{'volume':'split','packing':True}),nose
    a,y=load_track('hero');b,z=load_track('c05')
    clocks,i,j=np.intersect1d(a.clock,b.clock,return_indices=True)
    assert len(i)==57 and np.array_equal(y[i],z[j])
    seen=0
    for l,r in zip(i,j):
        ids=a.flag[l]>0
        for key in ('positions','flag','spin','panes','level','age'):
            if not np.array_equal(getattr(a,key)[l],getattr(b,key)[r]):
                raise ValueError(key+' mismatch at '+str(a.clock[l]))
        if not np.array_equal(a.base[ids&(a.release<=a.clock[l])],b.base[ids&(b.release<=b.clock[r])]):
            raise ValueError('Release basis differs')
        a.nose=y[l];b.nose=z[r]
        first=a.mesh(l,False)[0]
        second=b.mesh(r,False)[0]
        if not np.array_equal(first,second):
            raise ValueError('Glass vertex mismatch '+str(a.clock[l]))
        seen+=len(first)
    result=dict(identical_positions=True,vertices=seen,common_ticks=clocks.tolist(),
                input_sha=[sha(fetch(k)[0]) for k in ('hero','c05')],solid=sha('solid.py'))
    print('Matching spatial geometry',seen,'vertices across',len(clocks),'samples')
    atomic('evidence/solid_common.json',result)


def run(track,full,measure,block=False):
    tic=time.monotonic()
    src,nose=fetch(track)
    legacy=Granules(src,track=='c05')
    mode='block' if block else 'split'
    f=Solid(src,track=='c05',{'volume':mode,'packing':not block})
    frames=list(range(240)) if full else [0,8,13,18,21,25,35,44,60,101,140,173,193,223,239]
    out=[]
    count=nv=0;penetration=0.
    rad=legacy.rad.astype('d')*legacy.width[:,None]
    theta=legacy.angle.astype('d')
    area=.5*np.sum(rad*np.roll(rad,-1,axis=1)*np.sin(np.roll(theta,-1,axis=1)-theta),axis=1)
    k=legacy.taper[:,0].astype('d')
    old=area*(2.*legacy.half)*(1.+k+k*k)/3.
    print(track,mode,'R7.5 if all loose',old.sum(),'m3 /',VOL,'=',old.sum()/VOL,flush=True)
    for i in frames:
        now=f.clock[i]
        f.nose=nose[i]
        state=f.flag[i]
        if (not np.array_equal(state>0,now>=f.birth[f.panel]) or
            not np.array_equal(state>=3,now>=f.release) or not np.isin(state,[0,1,3,4]).all()):
            raise ValueError('Incorrect release')
        v,idx,st,m,w=f.mesh(i)
        measured=measure((v,idx,st,m,w))
        vol=measured[:,1]
        target=np.bincount(state,weights=f.area*DEPTH,minlength=5)[[0,1,3,4]]
        count+=len(st)
        nv+=len(v)
        error=float(abs(vol-target).max())
        inside,_,depth=skin_contacts(v,nose[i])
        if len(inside):penetration=max(penetration,float(depth.max()))
        if (penetration>.0001 or v[:,2].min()<BASE-.000005 or
              abs(vol.sum()-VOL)>.00004 or error>.00004):
            raise ValueError((i,vol,target,penetration,v[:,2].min()))
        num=int(measured[:,0].sum())
        d=f.stats
        if num!=d['intact']+d['attached']+d['air']+d['parked']-d['split']+d['children']:
            raise ValueError('Invalid prism population')
        row=dict(frame=i+90,tick=int(now),prisms=num,vertices=len(v),faces=len(st),
                 intact=d['intact'],subcells=d['children'],min_height_m=float(v[:,2].min()),
                 max_lift_m=d['max_layer_m'],loft_corrections=d['corrected'],
                 correction_m=d['max_correction_m'],loft_residual_vertices=len(inside),
                 state_err_m3=error,deposition_err_m2=d['area_error_m2'],
                 area_m2=measured[:,2].sum(),loose_frontal_m2=measured[2:,3].sum(),
                 total_m3=vol.sum(),loose_m3=vol[2:].sum())
        for name,a in zip(NAMES,vol):row[name+'_m3']=a
        del v,idx,st,m,w
        prior=measure(legacy.mesh(i,False))
        if abs(prior[2:,1].sum()-old[state>=3].sum())>4.e-6:
            raise ValueError('Legacy tapered prism cross-check')
        row.update(previous_m3=prior[:,1].sum(),previous_loose_m3=prior[2:,1].sum(),
                   previous_loose_frontal_m2=prior[2:,3].sum())
        out.append(row)
        if i%50==0 or i==239:
            print(i+90,'prisms',num,'old',round(row['previous_m3'],6),
                  'new',round(vol.sum(),7),'s',round(time.monotonic()-tic,2),flush=True)
    last=out[-1]
    report=dict(track=track,mode=mode,frames=len(out),cache=sha(src),
                sources={k:sha(k) for k in ('solid.py','crystal.py','fallout.py','brush.py','check_solid.py','prisms.cpp')},
                pane_area_m2=4*W*H,thickness_m=DEPTH,reference_m3=VOL,
                weighted_packets=len(f.info),merged_short_edges=f.cleaned,
                previous_all_loose_nominal_m3=float(old.sum()),previous_fraction=float(old.sum()/VOL),
                vertices_visited=nv,faces_visited=count,peak_prisms=max(r['prisms'] for r in out),
                volume_min_m3=min(r['total_m3'] for r in out),volume_max_m3=max(r['total_m3'] for r in out),
                peak_abs_delta_m3=max(abs(r['total_m3']-VOL) for r in out),
                peak_state_delta_m3=max(r['state_err_m3'] for r in out),max_loft_incursion_m=penetration,
                peak_floor_assignment_error_m2=max(r['deposition_err_m2'] for r in out),
                peak_loft_correction_m=max(r['correction_m'] for r in out),
                peak_estimated_bed_m=max(r['max_lift_m'] for r in out),
                min_z_m=min(r['min_height_m'] for r in out),last=last)
    if not block:
        report.update(bed_sha=sha(src.with_suffix('.bed')),median_edge_equivalent_mm=float(np.sqrt(np.median(f.sub))*1000.),
              max_child_offset_m=float(np.linalg.norm(f.scatter,axis=1).max()/f.drag),
              peak_moment=float(abs(np.add.reduceat(f.scatter*f.sub[:,None],f.offset,axis=0)).max()))
    if track!='c05':
        with np.load(src) as pack:taps=pack['audio'].astype('d')
        hits=taps[taps[:,1]==3]
        pooled=footprint(taps)
        assert abs(hits[:,6].sum()-pooled[:,6].sum())<1.e-7
        report.update(ground=dict(individual=len(hits),grouped=len(pooled),
            ungrouped_triggers=int((hits[:,6]>3.5).sum()),**grit(src,True)[1]))
    if full:
        root=Path('evidence',('block_' if block else 'solid_')+track)
        with root.with_suffix('.csv').open('w') as h:
            writer=csv.DictWriter(h,fieldnames=list(out[0]))
            writer.writeheader();writer.writerows(out)
        report['measurements_sha']=sha(root.with_suffix('.csv'))
        atomic(root.with_suffix('.json'),report)
    print('Closed mesh audit:',report,flush=True)

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('track',choices=['precision','hero','c05'],nargs='?',default='precision')
    p.add_argument('--full',action='store_true')
    p.add_argument('--block',action='store_true')
    p.add_argument('--common',action='store_true')
    opt=p.parse_args()
    if opt.common:common()
    else:
        with evaluator() as measure:run(opt.track,opt.full,measure,opt.block)
