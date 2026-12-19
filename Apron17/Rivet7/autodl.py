#!/usr/bin/env python3
"""Linux RTX 5090 only. Noninteractive SSH via an existing verified connection.
Use R7_REMOTE, R7_PORT, R7_DIR, R7_SOCKET and R7_HOSTS from a private shell.
No passwords, keys or connection details in the source tree or flight data.
"""
import argparse, json, os, re, shlex, tarfile, tempfile, subprocess as sp
from pathlib import Path
from dispatch import require, stage, ident, approved, scripts, verify_download
from kit import sha,load
from policy import FIELDS,admit

PY='../../app/5.3/python/bin/python3.13 -B'
COOL=Path('out/.r7_linux_cool')


def local(tag,writing):
    place=stage(tag)
    plan=load(place/'manifest.json')
    require(plan['tag']==tag and plan.get('target')=='linux5090','Refuse cross-host take')
    approved(plan)
    expected=set(scripts(plan))
    for k in plan['tracks']:
        expected.update(ident(k)+x for x in ('.csv','.bin','.json'))
        if plan.get('glass'):expected.add(k+'.glass')
        if plan.get('glass_style',{}).get('packing'):expected.add(k+'.bed')
        if plan.get('skin'):expected.add(k+'.loads')
    if plan.get('fine_shutter'):expected.add('precision.detail')
    require(set(plan['files'])==expected,'Unexpected payload')
    if writing:
        require(not (place/'receipt.json').exists(),'Verified take: no new submission')
        require(all(sha(place/k)==d and not (place/k).is_symlink() for k,d in plan['files'].items()),
                'Tampered sealed payload')
        require(all(plan['files'][k]==sha(k) for k in ('linux_job.py','policy.py','kit.py')),
                'Retired guard, use a new label')
    return plan,sha(place/'manifest.json')


class Link:
    def __init__(self):
        names=['R7_REMOTE','R7_PORT','R7_DIR','R7_SOCKET','R7_HOSTS']
        require(all(os.getenv(k) for k in names),'Set '+', '.join(names)+' in the private shell first')
        host,port,root,sock,hosts=map(os.getenv,names)
        require(re.fullmatch(r'[A-Za-z0-9_]+@[A-Za-z0-9.-]+',host)
            and port.isdigit() and 0<int(port)<=65535,'Bad endpoint')
        require(re.fullmatch(r'/root/autodl-tmp/rivet7-5090[.][a-zA-Z0-9]+',root),
                'Not an isolated 5090 project root')
        require(Path(sock).is_socket() and Path(hosts).is_file(),'Missing SSH control socket or host verification')
        self.base=root
        self.host=host
        self.ssh=['ssh','-p',port,'-S',sock,'-o','BatchMode=yes','-o','ConnectTimeout=10',
                  '-o','StrictHostKeyChecking=yes','-o','UserKnownHostsFile='+hosts]
        sp.run(self.ssh+['-O','check',host],check=True,stdout=sp.DEVNULL,stderr=sp.DEVNULL)
        self.prefix='set -e; umask 077; cd '+root+'; test "$(pwd -P)" = "'+root+'"; source ./env.sh; '
    def cmd(self,s,reader=None,writer=None):
        proc=sp.run(self.ssh+[self.host,self.prefix+s],
            stdin=reader if reader else sp.DEVNULL,stdout=writer if writer else sp.PIPE,check=True)
        return None if writer else proc.stdout.decode('utf8').strip()

    def take(self,tag):
        folder='shots/'+ident(tag)
        return 'cd '+folder+'; test "$(pwd -P)" = "'+self.base+'/'+folder+'"; '

    def probe(self,reserve):
        s=self.cmd('nvidia-smi --query-gpu=name,'+FIELDS+' --format=csv,noheader,nounits')
        name,raw=s.split(',',1)
        require(name.strip()=='NVIDIA GeForce RTX 5090' and len(raw.split(','))==5,'Wrong GPU')
        ok,why=admit(raw,reserve,COOL)
        print(s,why,flush=True)
        require(ok,'GPU hold')

    def inspect(self,tag,action='check'):
        plan,sig=local(tag,action in ('start','resume'))
        # Verify worker, imports and manifest *before* invoking the interpreter.
        sums={k:plan['files'][k] for k in ('linux_job.py','kit.py','policy.py')}
        sums['manifest.json']=sig
        check=''.join('test "$(sha256sum '+k+' | cut -d\' \' -f1)" = "'+v+'"; ' for k,v in sums.items())
        result=self.cmd(self.take(tag)+check+PY+' linux_job.py '+action+' '+sig)
        if action=='check':
            obj=json.loads(result)
            require(obj['signature']==sig,'Mismatched status')
            return obj
        return result

    def push(self,tag,reuse=None):
        plan,sig=local(tag,True)
        self.probe(approved(plan))
        keep=[]
        if reuse:
            old,base=local(reuse,False)
            require(reuse!=tag and self.inspect(reuse,'verify')==base,'Unverified reuse source')
            keep=[k for k,v in plan['files'].items() if old['files'].get(k)==v and k.endswith(('.bin','.loads','.detail','.glass','.bed'))]
        send=sorted(set(plan['files'])-set(keep))+['manifest.json']
        # Archive from an explicit allowlist. Do not transfer local reports,
        # render state, host configuration, credentials or third-party code.
        with tempfile.TemporaryFile(dir='out') as tmp:
            with tarfile.open(fileobj=tmp,mode='w:gz',compresslevel=2,format=tarfile.USTAR_FORMAT) as tar:
                for k in send:
                    with (stage(tag)/k).open('rb') as f:
                        item=tarfile.TarInfo(k);item.size=os.fstat(f.fileno()).st_size
                        item.mode=0o600
                        tar.addfile(item,f)
            print(tag,'upload',tmp.tell(),'bytes; reuse:',keep,flush=True)
            tmp.seek(0)
            create=('test ! -L shots; mkdir -p shots; mkdir shots/'+tag+'; '+self.take(tag)
                    +'tar --no-same-owner --no-same-permissions -xzf -; ')
            for k in keep:
                create+='cp --reflink=auto ../'+reuse+'/'+k+' ./'+k+'; '
            self.cmd(create,reader=tmp)
        require(self.inspect(tag,'verify')==sig,'Incomplete or unverified upload')
        print('Verified',tag,sig)

    def run(self,tag,action):
        doc,_=local(tag,True)
        state=self.inspect(tag)
        require(not state['project_busy'] and not state['active'],'Project busy')
        if action=='start':require(not state['status'],'Not a new take')
        else:require(state['status'].get('stage') in ('starting','failed','held','rendering','foley','encoding'),
                     'Not resumable')
        self.probe(approved(doc))
        print(self.inspect(tag,action))

    def pull(self,tag):
        state=self.inspect(tag)
        require(not state['active'],'Wait for flush')
        def receive(tmp):
            with tmp.open('wb') as file:
                self.cmd(self.take(tag)+'cat movie.mp4',writer=file)
        verify_download(tag,state['status'],receive)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action',choices=['probe','push','start','resume','check','fetch'])
    parser.add_argument('tag',nargs='?')
    parser.add_argument('--reuse',help='Only push: copy identical verified caches within this project')
    a=parser.parse_args()
    if a.action!='probe':require(a.tag,'Missing take');ident(a.tag)
    if a.action!='push':require(not a.reuse,'--reuse belongs to push')
    client=Link()
    if a.action=='probe':client.probe(0)
    elif a.action=='push':client.push(a.tag,a.reuse)
    elif a.action=='fetch':client.pull(a.tag)
    elif a.action=='check':print(json.dumps(client.inspect(a.tag),ensure_ascii=False,indent=2))
    else:client.run(a.tag,a.action)


if __name__=='__main__':main()
