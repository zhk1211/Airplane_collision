"""Headless single-project GPU worker. Entry via autodl.py, not a scheduler.
The project and take locks survive worker failure while a Blender child is live.
"""
import fcntl, os, re, shutil, subprocess as sp, sys, time, traceback, json
from pathlib import Path
from kit import sha,load,atomic,verify_payload
from policy import approved,admit,FIELDS,POLICY

ROOT=Path(__file__).resolve().parent
START=time.monotonic()
SIG=None
LOCKS=('worker.lock','../rivet.lock')
RETRY={'held','failed','rendering','encoding','foley','starting'}
PY=sys.executable


def require(ok,why):
    if not ok:raise ValueError(why)


def locate():
    require(sys.platform=='linux' and Path.cwd()==ROOT
            and ROOT.parent.name=='shots'
            and re.fullmatch('/root/autodl-tmp/rivet7-5090[.][A-Za-z0-9]+',str(ROOT.parent.parent))
            and re.fullmatch('[a-z][a-z0-9_]{0,20}',ROOT.name), 'Not an isolated Linux take')
    require(Path(os.environ['HOME']).resolve()==ROOT.parents[1]/'home'
            and Path(shutil.which('blender')).resolve()==ROOT.parents[1]/'app/blender'
            and Path(PY).resolve().is_relative_to(ROOT.parents[1]/'app'),
            'Wrong Blender environment')


def record(stage,**kw):
    atomic('status.json',dict(stage=stage,signature=SIG,elapsed=round(time.monotonic()-START,3),**kw))


def data():
    status=load('status.json') if Path('status.json').is_file() else {}
    require(not status or status.get('signature')==SIG,'Signature mismatch')
    return status


def query():
    line=sp.check_output(['nvidia-smi','--query-gpu=name,'+FIELDS,'--format=csv,noheader,nounits'],
                         text=True,timeout=12,stdin=sp.DEVNULL).strip()
    name,raw=line.split(',',1)
    require(name.strip()=='NVIDIA GeForce RTX 5090' and len(raw.split(','))==5,
            'Need exactly one desktop RTX 5090')
    return raw.strip()


def guard(reserve,count=1):
    for j in range(count):
        raw=query()
        ok,why=admit(raw,reserve,'../.cool')
        print('GPU',raw,why,flush=True)
        if not ok:
            record('held',gpu=raw,reason=why)
            raise SystemExit(4)
        if j+1<count:time.sleep(POLICY['period_s'])


def busy(name):
    if not Path(name).exists():return False
    with open(name,'rb') as f:
        try:fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError:return True
    return False


def eligible(action,stage,cache,movie):
    return (not movie and ((action=='start' and not stage and not cache)
                          or (action=='resume' and stage in RETRY and cache)))


def launch(action,plan,reserve):
    # Never inspect or interfere with a teammate's jobs. The only global lock
    # is relative to this isolated project, not to the host or the GPU.
    locks=[]
    for name in LOCKS:
        h=open(name,'ab')
        fcntl.flock(h,fcntl.LOCK_EX|fcntl.LOCK_NB)
        locks.append(h)
    fds=tuple(h.fileno() for h in locks)
    key=Path('version.txt')
    status=data()
    require(not key.exists() or key.read_text()==SIG,'Mismatched cache')
    require(eligible(action,status.get('stage'),key.exists(),Path('movie.mp4').exists()),
            'Not eligible: check take, lock and result before retry')
    require(not Path('frames').exists() or key.exists(),'Unidentified frame cache')
    require(shutil.disk_usage('.').free>(4<<30)+len(plan['timeline'])*9_000_000,'Disk headroom')
    if not key.exists():
        with key.open('x') as f:f.write(SIG)
    guard(reserve,POLICY['readings'])
    record('starting')
    with open('job.log','ab') as fp:
        # setsid via start_new_session; nohup also ignores SIGHUP. Keep the
        # open file descriptions shared so a network disconnect cannot unlock.
        run=sp.Popen(['nohup',PY,'-B','linux_job.py','worker',SIG,*map(str,fds)],
            stdin=sp.DEVNULL,stdout=fp,stderr=sp.STDOUT,pass_fds=fds,
            start_new_session=True,close_fds=True)
        print('Started detached take',ROOT.name,run.pid,SIG,flush=True)


def run_job(plan,reserve):
    fds=tuple(map(int,sys.argv[3:]))
    require(len(fds)==len(LOCKS) and data().get('stage')=='starting','No pending launch')
    for fd,k in zip(fds,LOCKS):
        require(os.path.samestat(os.fstat(fd),os.stat(k)) and busy(k),'Missing active lock')
        fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
    def run(*command):
        sp.run(command,check=True,stdin=sp.DEVNULL,pass_fds=fds)
    os.nice(6)
    os.environ.update(OPENBLAS_NUM_THREADS='2',OMP_NUM_THREADS='4',MKL_NUM_THREADS='2')
    guard(reserve)
    if plan['audio']:
        record('foley')
        run(PY,'-B','sound.py')
        guard(reserve)
    cmd=['blender','-b','--factory-startup','-t','6','--python-exit-code','1','-P']
    record('rendering')
    then=time.monotonic()
    run(*cmd,'render.py')
    duration=round(time.monotonic()-then,3)
    record('encoding',render_s=duration)
    run(*cmd,'pack.py')
    path=Path('pending.mp4')
    require(path.is_file() and path.stat().st_size>=2500,'No usable encoded output')
    path.rename('movie.mp4')
    record('complete',mp4=sha('movie.mp4'),size=Path('movie.mp4').stat().st_size,
           render_s=duration,frames=len(plan['timeline']),gpu='RTX 5090')


def main():
    global SIG
    locate()
    action=sys.argv[1]
    SIG=sha('manifest.json')
    require(SIG==sys.argv[2],'Incorrect deployment signature')
    plan=load('manifest.json') if action=='check' else verify_payload()
    require(plan.get('target')=='linux5090' and plan['tag']==ROOT.name,'Wrong host or take')
    reserve=approved(plan)
    if action=='check':
        obj=dict(signature=SIG,active=busy('worker.lock'),project_busy=busy('../rivet.lock'),status=data())
        if Path('render_progress.json').exists():obj['progress']=load('render_progress.json')
        if Path('job.log').exists():
            with open('job.log','rb') as f:
                f.seek(max(0,os.fstat(f.fileno()).st_size-2048))
                obj['tail']=f.read().decode('utf8','replace').splitlines()[-4:]
        print(json.dumps(obj))
    elif action=='verify':print(SIG)
    elif action in ('start','resume'):
        launch(action,plan,reserve)
    elif action=='worker':
        try:run_job(plan,reserve)
        except Exception:
            record('failed',error=traceback.format_exc())
            raise
    else:raise ValueError('Unknown worker mode')


if __name__=='__main__':main()
