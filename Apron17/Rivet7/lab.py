"""Pack a self-contained offline teaching page; no video or scene renderer."""

from pathlib import Path
import zlib, base64, json, csv, os, math
from inspect_track import read
from kit import sha, load
from evidence import NAMES,table,rows
from crystal import Granules
import numpy as np

os.chdir(Path(__file__).resolve().parent)


def lz(x):
    return base64.b64encode(zlib.compress(x, 9)).decode("ascii")


def pack(k, m):
    prefix = "out/trials/" + k
    assert sha(prefix + ".bin") == m["sha256"]
    raw, _ = read(prefix)
    a = raw["a"]
    nc = 540
    assert a.shape == (240, 1125, 13)
    # Geometric inspection only. Millimetre quantization plus a shared offset
    # fits this trajectory in int16. No mass points are removed at breaks.
    center = np.array([0, 5, 8, 0, 5, 8])
    pts = np.rint((a[:, :, :6] - center) * 800.0)
    assert np.abs(pts).max() <= 32766
    xyz = np.ascontiguousarray(pts, dtype="<i2").view("u1").reshape(240, -1)
    # Modular bytewise prediction first, so local millimetre changes compress well.
    delta = np.concatenate([xyz[:1], np.diff(xyz, axis=0)])
    aux = np.rint(a[:, :nc, 9] * 254).astype(np.uint8)
    aux[a[:, :nc, 10] > 0.5] = 255
    axis = np.rint(a[:, :940, 6:9] * 127).astype(np.int8)
    return dict(
        pos=lz(delta.tobytes()),
        axis=lz(axis.tobytes()),
        damage=lz(aux.tobytes()),
        joints=lz(raw["joins"].copy().tobytes()),
        y=raw["y"].round(4).tolist(),
        v=raw["v"].round(4).tolist(),
        # Mark the exact lower and upper material sections of C05. These
        # readings are not derived from the display-quantized centrelines.
        probe={j:np.column_stack([a[:,j,9],np.degrees(a[:,j,12]),a[:,j,10],
                np.linalg.norm(a[:,j,:3]-a[:,j-1,3:6],axis=1)*1000]
               ).astype(float).round(5).tolist() for j in (259,264)},
    )


def contacts(k):
    """Reduce substeps to one impulse-weighted station per ~20 cm cell and frame."""
    meta=load("evidence/pressure.json") if k=="hero" else load("evidence/precision.json")["ledger"]
    file="out/trials/"+k+".loads"
    if sha(file)!=meta["sha256"] or sha("out/trials/"+k+".bin")!=meta["track_hash"]:
        raise ValueError("Wrong contact data")
    q=np.fromfile(file,dtype="<f8").reshape(-1,14)
    buckets=[{} for _ in range(240)]
    for row in q:
        edge=int(row[3])
        zone=0 if 0<=edge<540 else 1 if 540<=edge<940 else 2 if edge>=940 else 3
        x,y,z=row[4:7]
        normal=row[10]
        f=int(row[0])-90
        key=(zone,*np.rint(row[4:7]*5).astype(int))
        value=buckets[f].setdefault(key,np.zeros(5))
        value[:3]+=row[4:7]*normal
        value[3]+=normal
        value[4]+=row[8]*normal+row[12]
    return [[[int(key[0]),*[round(float(x),4) for x in d[:3]/d[3]],
              round(float(d[3]),5),round(float(d[4]),6)] for key,d in frame.items()]
            for frame in buckets]


def glass(k):
    version='dice_'+k
    path=Path('out/glazing',version,k+'.glass')
    record=load('evidence/'+version+'.json')
    audit=load('evidence/grain_'+k+'.json')
    assert record['files'][k]['sha']==sha(path)==audit['sha'] and audit['full']
    f=Granules(path)
    with open('evidence/grain_'+k+'.csv') as h:stats=list(csv.DictReader(h))
    with open('evidence/'+version+'_full.csv') as h:hits=list(csv.DictReader(h))
    # Stable IDs: no new randomness with time, no rectangular sampling strips.
    chosen=np.random.default_rng(3014).permutation(len(f.info))%64==13
    heads=[0];positions=[];panes=[];held=[];percent=[];series=[];sleep=[];volume=[];mean_z=[]
    audit=load('evidence/solid_'+k+'.json')
    stem=Path('evidence/solid_'+k+'.csv')
    if (audit['cache']!=sha(path) or audit['sources']['solid.py']!=sha('solid.py') or
            sha(stem)!=audit['measurements_sha'] or audit['bed_sha']!=sha(path.with_suffix('.bed'))):
        raise ValueError('Not the audited glass record')
    with stem.open() as fp:measures=list(csv.DictReader(fp))
    weights=f.info[:,2].astype('d')
    full=4*1.376*1.686
    for j,t in enumerate(f.clock):
        state=f.flag[j];s=stats[j]
        free=(state>=3)
        g=np.flatnonzero(chosen&(state==1))
        h=np.flatnonzero(chosen&free)
        held.append(len(g))
        batch=np.rint(f.positions[j,np.r_[g,h]]*.025)
        assert np.max(np.abs(batch),initial=0)<32767
        heads.append(heads[-1]+len(batch))
        positions.append(batch.astype('<i2'))
        p,u,v=f.panes[j,f.birth>t].transpose(1,0,2).astype(float)
        panel=p[:,None,:]+np.array([-1,1,1,-1])[:,None]*1.376*u[:,None,:]+np.array([-1,-1,1,1])[:,None]*1.686*v[:,None,:]
        panes.append(panel.round(3).tolist())
        assert len(panel)==int(s['intact']) and int(s['flying'])==(state==3).sum()
        assert int(s['sleeping'])==(state==4).sum() and int(s['interlocked'])==(state==1).sum()
        # Integrate the *actual* Voronoi area, not equal packet counts.
        lost=np.bincount(f.panel,f.info[:,2]*free,minlength=40)
        assert abs(lost.sum()-float(s['released_m2']))<.0001
        percent.append(np.rint(lost*(100/(4*1.376*1.686))).astype(int).tolist())
        rows=measures[j]
        if int(rows['tick'])!=t or int(rows['frame'])!=90+j:raise ValueError('Out of sync')
        a=np.array([float(rows[field+'_m3']) for field in
                    ('unbroken','engaged','free','asleep','total','previous')])
        if max(abs(a[:4]-np.bincount(state,weights*.009,minlength=5)[[0,1,3,4]]))>4.e-6:
            raise ValueError('Wrong mesh integral')
        volume.append(np.round(a,8).tolist())
        sleep.append(np.rint(np.bincount(f.panel,weights*(state==4))*100/full).astype(int).tolist())
        z=np.bincount(f.panel,weights*f.positions[j,:,2]*.00025)/full
        z=np.where(t>=f.birth,z,f.panes[j,:,0,2])
        mean_z.append(np.round(z,3).tolist())
        series.append([int(s['intact']),int(s['flying']),int(s['sleeping']),float(s['released_m2']),int(s['interlocked'])])
    strikes=sorted([[int(r[j]) for j in ('pane','frame','cause','tick','packets','first_free_tick')]+
                    [float(r['median_free_tick']),int(r['last_free_tick'])] for r in hits])
    assert len(strikes)==40
    return dict(pos=lz(np.concatenate(positions).tobytes()),heads=heads,panes=panes,
                held=held,strikes=strikes,series=series,percent=percent,sha=sha(path),
                sleeping=sleep,z=mean_z,volume=volume,reference=audit['reference_m3'])


def gate():
    from offline import aperture
    meta,area,states,buffer=aperture()
    series=[]
    for r,s in zip(area,states):
        one=[float(r[k]) for k in ('prior_fraction','packed_fraction','prior_l','packed_l')]
        one.extend(float(s[k]) for k in ('unbroken_l','interlocked_l','free_l','resting_l','centroid_z_m','center_in_frame_l'))
        one.extend(int(r[k]) for k in ('prior_n','packed_n'))
        series.append([round(x,8) for x in one])
    return dict(shape=meta['grid_shape'],rows=series,grid=base64.b64encode(buffer).decode('ascii'),
                sha=meta['grid_sha'])


def loupe():
    from offline import optical
    info,rows=optical()
    fields=['frame','facets_mae','dielectric_mae','facets_over12','dielectric_over12',
            'facets_dark12','dielectric_dark12','facets_light12','dielectric_light12']
    return dict(atlas=base64.b64encode(Path('evidence/interface_atlas.jpg').read_bytes()).decode('ascii'),
                sha=info['atlas'],fields=fields,samples=[[round(float(r[k]),7) for k in fields] for r in rows])


def main():
    a=load('evidence/cases.json')
    a["splice"]=load("evidence/splice.json")
    a["precision"]=load("out/trials/precision.complete")
    keys=("nose_m","speed_ms","impulse_Ns","failed_clips","hanging","free_beams",
          "cuts","roof_front_m","max_column_displacement_m")
    ts={k:[] for k in a}
    with open("evidence/timeseries.csv") as f:
        for x in csv.DictReader(f):
            ts[x["case"]].append([float(x[key]) for key in keys])
    for name in ('splice','precision'):
        ts[name]=[[float(r[k]) for k in keys] for r in table(name)[1]]
    tracks=['hero','precision','intact','splice']
    induced=set()
    with open('out/trials/splice.induced') as fp:
        for r in csv.DictReader(fp):induced.add((int(r['frame']),int(r['segment'])))
    events={}
    for k in tracks:
        assert sha('out/trials/'+k+'.csv')==load('out/trials/'+k+'.complete')['sha']['.csv']
        events[k]=[[int(x['frame']),x['kind'],int(x['index']),
                    *[round(float(x[c]),3) for c in 'xyz'],
                    k=='splice' and x['kind']=='section' and (int(x['frame']),int(x['index'])) in induced]
                    for x in rows(k)]
    data=dict(cases={**NAMES,"hero":"基准 · 独立失效","splice":"反例：梁端牵连柱身",
                     "precision":"改进 · 断面接触"},
              ts=ts,meta={k:r["metrics"] for k,r in a.items()},
              events=events,contacts={k:contacts(k) for k in ('hero','precision')},
              glass={k:glass(k) for k in ('hero','precision')},gate=gate(),optics=loupe(),
              tracks={k:pack(k,a[k]["metrics"]) for k in tracks})
    src=Path("lab.template.html").read_text(encoding="utf8")
    fn=Path("Rivet7-Lab.html")
    tmp=Path("out/lab-trial.html")
    tmp.parent.mkdir(exist_ok=True)
    tmp.write_text(src.replace("%%DATA%%",json.dumps(data,ensure_ascii=False,separators=(",",":"))),encoding="utf8")
    # Keep the last working page if the decoded coordinates or controls fail.
    import subprocess as sp
    sp.run(["node","check_lab.cjs",str(tmp)],check=True)
    tmp.replace(fn)
    print(fn,fn.stat().st_size,sha(fn))


if __name__=="__main__":main()
