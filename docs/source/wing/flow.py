"""Project-local CUDA prepass. Run by job.py inside its existing locks.
NVRTC compiles our own simulation kernels to PTX; no installation on the host.
The VDB transfer contains no cut, camera, lighting, wall reflections or foley.
"""
from pathlib import Path
import ctypes as C,os,sys,json,time,subprocess as sp,hashlib
import numpy as np
from kit import atomic,sha,load
from wing import surface,MAIN,ROOT,RATE,ticks,age
from policy import approved,admit,FIELDS
NX,NY,NZ=320,288,320
N=NX*NY*NZ
DX=.075
O=(-24.5,-17.85,.0375)
SUB=4
STEPS=20
DT=1./(RATE*SUB)
HERE=Path('air')
PTR=C.c_void_p;STR=C.c_char_p;UINT=C.c_uint;INT=C.c_int;SIZE=C.c_size_t
class GPU:
    def __init__(self):
        lib=Path.cwd().parent/'nvrtc'
        require(lib.resolve()==lib,'Wrong DLL location')
        for name,signature in {
            'nvrtc-builtins64_129.dll':'c405226b0b394ed8bdc593bb1419b94a989f93248ed2873e8f2e0e27c1688ca1',
            'nvrtc64_120_0.dll':'0cc63349fedffeec1660b30955e8028b6e4e4c26cf1e41c56dc4569fd5eca82c'
        }.items():
            require((lib/name).resolve()==lib/name and sha(lib/name)==signature,'Wrong NVRTC')
        self.dlls=os.add_dll_directory(str(lib))
        os.environ['PATH']=str(lib)+os.pathsep+os.environ['PATH']
        self.builtins=C.WinDLL(str(lib/'nvrtc-builtins64_129.dll'))
        self.lib=C.WinDLL('nvcuda.dll')
        self.rt=C.WinDLL(str(lib/'nvrtc64_120_0.dll'))
        self.call('cuInit',0)
        self.ctx=PTR()
        self.dev=INT()
        self.call('cuDeviceGet',C.byref(self.dev),0)
        name=C.create_string_buffer(256)
        self.call('cuDeviceGetName',name,256,self.dev)
        if name.value!=b'NVIDIA GeForce RTX 5080 Laptop GPU':raise RuntimeError('Blocked device')
        self.call('cuDevicePrimaryCtxRetain',C.byref(self.ctx),self.dev)
        self.call('cuCtxSetCurrent',self.ctx)
        self.prog=PTR()
        mac=dict(NX=NX,NY=NY,NZ=NZ,DX=DX,OX=O[0],OY=O[1],OZ=O[2],DT=DT,SECOND=(ticks(ROOT)-ticks(MAIN))/300.)
        text=''.join('#define '+k+' ('+str(v)+('f' if type(v)==float else '')+')\n' for k,v in mac.items())
        text+=Path('wing.cu').read_text()
        self.rtc('nvrtcCreateProgram',C.byref(self.prog),STR(text.encode()),STR(b'wing.cu'),0,None,None)
        opts=[b'--gpu-architecture=compute_90',b'--std=c++17',b'--use_fast_math']
        code=self.rt.nvrtcCompileProgram(self.prog,len(opts),(STR*len(opts))(*opts))
        n=SIZE()
        self.rtc('nvrtcGetProgramLogSize',self.prog,C.byref(n))
        log=C.create_string_buffer(n.value)
        self.rtc('nvrtcGetProgramLog',self.prog,log)
        if log.value:print(log.value.decode(),flush=True)
        if code:raise RuntimeError(('NVRTC compile',code))
        self.rtc('nvrtcGetPTXSize',self.prog,C.byref(n))
        ptx=C.create_string_buffer(n.value)
        self.rtc('nvrtcGetPTX',self.prog,ptx)
        self.rtc('nvrtcDestroyProgram',C.byref(self.prog))
        self.mod=PTR()
        self.call('cuModuleLoadData',C.byref(self.mod),ptx)
        self.fn={};self.bufs=[]
        self.sync()
        print('Flow /',name.value,len(ptx),'PTX bytes',N,'cells',SUB,'substeps',STEPS,'pressure iterations',flush=True)

    def rtc(self,name,*args):
        status=getattr(self.rt,name)(*args)
        if status:raise RuntimeError((name,status))
    def call(self,name,*args):
        status=getattr(self.lib,name)(*args)
        if status:
            msg=STR();self.lib.cuGetErrorString(status,C.byref(msg))
            raise RuntimeError((name,status,msg.value))
    def zeros(self,bytes):
        p=PTR()
        self.call('cuMemAlloc_v2',C.byref(p),SIZE(bytes))
        self.bufs.append(p)
        self.reset(p,bytes)
        return p
    def reset(self,p,size):self.call('cuMemsetD8_v2',p,0,SIZE(size))
    def sync(self):self.call('cuCtxSynchronize')
    def run(self,name,*args):
        if name not in self.fn:
            fn=PTR()
            self.call('cuModuleGetFunction',C.byref(fn),self.mod,STR(name.encode()))
            self.fn[name]=fn
        val=[a if isinstance(a,PTR) else INT(a) if type(a)==int else C.c_float(a) for a in args]
        ptr=(PTR*len(val))(*(C.addressof(w) for w in val))
        self.call('cuLaunchKernel',self.fn[name],(N+127)//128,1,1,128,1,1,0,None,ptr,None)
    def read(self,p,n):
        a=np.empty((n,2),dtype='<u4')
        self.call('cuMemcpyDtoH_v2',PTR(a.ctypes.data),p,SIZE(a.nbytes))
        return a
    def close(self):
        self.sync()
        for p in self.bufs:self.call('cuMemFree_v2',p)
        self.call('cuModuleUnload',self.mod)
        self.call('cuDevicePrimaryCtxRelease_v2',self.dev)

def identity(plan):
    parts={k:plan['files'][k] for k in ['wing.cu','flow.py','wing.py','precision.bin','precision.json','inspect_track.py']}
    return hashlib.sha256(json.dumps(parts,sort_keys=True).encode()).hexdigest()

def datafile(f):return HERE/f'gas{f:03d}.bin'
def require(ok,why):
    if not ok:raise ValueError(why)
def imprint(a):
    """Conservative *visual* redistribution on the sparse grid.

    z in [0,1] is the normalised emission or extinction proxy. Let
    m=sum(w*s)/sum(w) in each block, w=z*(1-z), s in [-1,1].
    delta = rate*w*(s-m)/(1+abs(m)) sums to zero within the block,
    and |delta|<=z*(1-z) prevents overshoot or a new nonzero voxel.
    Use two overlapping partitions so no fixed box owns a sharp edge.
    This is not conservation of fuel, heat, mass or physical radiation.
    """
    require(N<1<<25 and a.shape[1]==2 and a.dtype==np.dtype('<u4'),'Sparse layout')
    idx=a[:,0]
    signal=(idx>>25).astype('f')*(1./63.)-1.
    idx&=(1<<25)-1
    require(int(idx.max())<N and max(abs(float(signal.max())),abs(float(signal.min())))<=1.00001,'Bad fine channel')
    # 6 * 0.075 m = 45 cm; half a block shift in each dimension.
    i=idx.astype('i');x=i%NX;y=(i//NX)%NY;z=i//(NX*NY)
    bits=a[:,1].copy()
    den=bits&2047;em=(bits>>11)&2047
    fields=[np.square(u.astype('f')*(1./2047.)) for u in (den,em)]
    initial=[v.sum(dtype='d') for v in fields]
    for off in (0,3):
        key=((((z+off)//6)*((NY+8)//6)+(y+off)//6)*((NX+8)//6)+(x+off)//6)
        for val,amp in zip(fields,(-.462,.821)):
            w=val*(1.-val)
            center=(np.bincount(key,weights=w*signal)/np.maximum(1.e-19,np.bincount(key,weights=w))).astype('f')
            m=center[key]
            val+=amp*w*(signal-m)/(1.+np.abs(m))
    out=bits&np.uint32(0xffc00000)
    checks=[]
    for val,before,shift in zip(fields,initial,(0,11)):
        require(0.<=val.min() and val.max()<=1. and before>0,'Visual fold range')
        drift=abs(val.sum(dtype='d')/before-1.)
        b=np.rint(np.sqrt(val)*2047).astype('<u4')
        quant=abs(float(np.square(b.astype('d')/2047.).sum()/before)-1.)
        require(drift<1.e-5 and quant<.0005,'Redistribution drift')
        checks.extend([float(drift),quant])
        out|=b<<shift
    a[:,1]=out
    return checks
def locks():
    for path in ('worker.lock','../rivet.lock'):
        require(Path(path).read_text()==sha('manifest.json')==os.environ.get('R11_ACTIVE'),
                'Do not run outside the detached project worker')

def check(reserve,frame=None,cutoff=None):
    """A *running* solve can cool in place at a completed CUDA checkpoint.
    Never restart or discard the live velocities because of a warm sample.
    New starts, telemetry errors and inadequate memory still fail closed.
    """
    from policy import POLICY
    reads=0
    while True:
        if cutoff is not None:require(time.time()<cutoff,'User budget exhausted')
        raw=sp.check_output(['nvidia-smi','--query-gpu=name,'+FIELDS,'--format=csv,noheader,nounits'],text=True,timeout=10,creationflags=sp.CREATE_NO_WINDOW,stdin=sp.DEVNULL).strip()
        name,row=raw.split(',',1)
        require(name.strip()=='NVIDIA GeForce RTX 5080 Laptop GPU','Device changed')
        ok,msg=admit(row,reserve,'../.cool')
        values=list(map(float,row.split(',')))
        if ok:return values
        # A thermal wait is not a resubmission. Never wait through an unknown
        # GPU state, low VRAM, loss of a job lock or the user's deadline.
        require(frame is not None and cutoff is not None and
                values[1]>=POLICY['max_temp'] and values[1]<100 and
                values[-1]>=reserve and msg.startswith(('GPU ','Cooling hold:')),msg)
        locks()
        if not reads%5:
            atomic('render_progress.json',dict(phase='gas_cooling',sim_frame=frame,
                    temp=values[1],free_mib=values[-1],polls=reads+1))
            print('REST',frame,values[1],values[-1],reads+1,flush=True)
        reads+=1
        time.sleep(3.)

def input_match(plan):
    return (plan.get('target')=='gpu5080' and plan['wing']['first']==MAIN and
            plan['wing']['second']==ROOT and plan['wing']['burn'] and
            Path('version.txt').read_text()==sha('manifest.json'))

def reuse(plan,old):
    """Only finished, hash-matched caches from our own signed proof."""
    if not old:return False
    import re,shutil
    tag=old['tag']
    require(re.fullmatch('wing11[a-z0-9_]{1,16}',tag) and tag!=plan['tag'],'Bad reference')
    base=Path('..')/tag
    require(base.resolve()==Path.cwd().parent/tag and not (base/'air').is_symlink(),'Bad source')
    require(sha(base/'manifest.json')==old['signature']==(base/'version.txt').read_text(),'Unsigned proof')
    require(load(base/'status.json')['stage']=='complete','Unfinished proof')
    prev=load(base/'manifest.json')
    rec=load(base/'flow.json')
    require(identity(plan)==identity(prev)==rec['identity'] and rec['last']>=plan['timeline'][-1][-1],'Different flow inputs')
    files={}
    for _,_,f in plan['timeline']:
        if f<MAIN:continue
        p=datafile(f)
        q=base/p
        dig=rec['frames'][str(f)]
        require(not q.is_symlink() and sha(q)==dig,'Gas cache changed')
        if not p.exists():shutil.copyfile(q,p)
        require(sha(p)==dig,'Bad gas copy')
        files[str(f)]=dig
    # Reuse only exact signed keyframes, never a frame from another shader.
    if old.get('png'):
        require(plan['files']==prev['files'] and
            all(plan[k]==prev[k] for k in plan if k not in ('tag','shots','timeline','wing'))
            and all(plan['wing'][k]==prev['wing'][k] for k in plan['wing'] if k not in ('mode','cache')),
            'Keyframe reuse requires identical scene and code')
        Path('frames').mkdir(exist_ok=True)
        from kit import valid
        for j,row in enumerate(prev['timeline']):
            if row not in plan['timeline']:continue
            path=base/'frames'/f'frame_{j:04d}.png'
            p=Path('frames')/f'frame_{plan["timeline"].index(row):04d}.png'
            require(not path.is_symlink() and valid(path,1920,1080,True),'Bad PNG source')
            if not p.exists():shutil.copyfile(path,p)
            require(sha(p)==sha(path),'Bad PNG reuse')
            print('EXACT KEY',row[-1],sha(p),flush=True)
    atomic('flow.json',dict(identity=identity(plan),last=plan['timeline'][-1][-1],frames=files,source=old,elapsed=0))
    return True

def main():
    from inspect_track import read
    locks()
    plan=load('manifest.json')
    require(input_match(plan),'Wrong worker context')
    start=time.monotonic()
    HERE.mkdir(exist_ok=True)
    require(HERE.resolve()==Path.cwd()/'air','Unexpected air directory')
    if Path('flow.json').exists():
        done=load('flow.json')
        require(done['identity']==identity(plan) and all(sha(datafile(int(f)))==d for f,d in done['frames'].items()),'Cache mismatch')
        return
    if reuse(plan,plan['wing'].get('cache')):return
    raw=read('precision')[0]
    check(approved(plan),cutoff=plan.get('frame_cutoff_utc'))
    gpu=GPU()
    try:
        vel,q,pv,pq,un,qn=(gpu.zeros(N*16) for k in range(6))
        # Chemistry history: interpolation carries the same mass-weighted
        # tags through the pressure field, not noise sitting in world space.
        dye,pd,dn=(gpu.zeros(N*16) for k in range(3))
        # Two extra history buffers; pq is free after advect and serves
        # as the predictor scratch until the next substep.
        fold,fn=(gpu.zeros(N*16) for k in range(2))
        src,p,r=(gpu.zeros(N*4) for k in range(3))
        cloud=gpu.zeros(N*8);count=gpu.zeros(8)
        files={};last=plan['timeline'][-1][-1]
        for f in range(MAIN,last+1):
            y0,y1=map(float,raw['y'][f-91:f-89])
            span=(ticks(f)-ticks(f-1))/300.
            require(abs(span-SUB*DT)<1e-9,'Gas sample does not match motion tape')
            vy=(y1-y0)/span
            require(abs(vy-float(raw['v'][f-90]))<.12,'Check tape order and units')
            for s in range(SUB):
                t=age(f-1)+(s+1)*DT
                y=y0+(y1-y0)*(s+1)/SUB
                gpu.run('predict',vel,q,pv,pq,dye,pd)
                gpu.run('advect',vel,q,pv,pq,un,qn,src,t,y,vy,*surface(0,y),*surface(1,y),dye,pd,dn)
                tick=(f-MAIN)*SUB+s
                gpu.run('detail_back',vel,fold,pq)
                gpu.run('details',vel,q,qn,fold,pq,fn,tick)
                fold,fn=fn,fold
                gpu.run('curl',un,pv)
                gpu.run('vort',pv,un,qn)
                gpu.run('divergence',un,src)
                for step in range(STEPS):
                    gpu.run('pressure',un,src,p,r,int(step==0))
                    p,r=r,p
                gpu.run('project',un,p,vel)
                q,qn=qn,q
                dye,dn=dn,dye
            gpu.reset(count,8)
            gpu.run('pack',q,cloud,count,t,dye,fold,tick)
            num,errors=map(int,gpu.read(count,1)[0])
            require(0<num<=N and not errors,('Nonfinite field or empty cloud',f,num,errors))
            a=gpu.read(cloud,num)
            audit=imprint(a)
            print('IMPRINT',f,*audit,flush=True)
            # Sorting is unnecessary: the indices are unique by construction.
            path=datafile(f)
            tmp=path.with_suffix('.part')
            a.tofile(tmp);tmp.replace(path)
            files[str(f)]=sha(path)
            if not (f-MAIN)%6 or f==last:
                util,temp,used,total,free=check(6144,frame=f,cutoff=plan.get('frame_cutoff_utc'))
                seconds=round(time.monotonic()-start,3)
                atomic('render_progress.json',dict(phase='gas',sim_frame=f,through=last,gas_cells=num,seconds=seconds,temp=temp,free_mib=free))
                print('GAS',f,num,seconds,temp,free,flush=True)
        atomic('flow.json',dict(identity=identity(plan),last=last,frames=files,elapsed=round(time.monotonic()-start,3)))
    finally:gpu.close()
if __name__=='__main__':main()
