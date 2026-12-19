"""Read-only verification of the extracted Rivet 7 source archive.
Usage: python3 -B offline.py [--movies PATH]. No network or Blender.
"""
from pathlib import Path
import argparse,hashlib,json,re,os,csv,zlib,math

ROOT=Path(__file__).resolve().parent
os.chdir(ROOT)
TRACKS=('hero','intact','splice','precision','c05')
INFILLS=('glass_hero','glass_precision','aft_precision','dice_hero','dice_precision')
LAUNCH={'policy.py','job.py','register.ps1','linux_job.py'}


def sha(path):
    v=hashlib.sha256()
    with Path(path).open('rb') as f:
        for block in iter(lambda:f.read(1024*1024),b''):v.update(block)
    return v.hexdigest()


def load(path):
    return json.loads(Path(path).read_text(encoding='utf8'))


def safe(name):
    p=Path(name)
    if p.is_absolute() or '..' in p.parts or '\\' in str(p) or not p.is_file() or p.is_symlink() or ROOT not in p.resolve().parents:
        raise ValueError('Unexpected path: '+str(p))
    return p


def aperture():
    """Verify the two camera-gate integrals and both independent volume integrals."""
    meta=load('evidence/coverage.json')
    trace=load('evidence/trace_RA.json')
    if (meta['trace']!=sha('evidence/trace_RA.json') or meta['geometry_only'] is not True or
        meta['view']!=trace['camera'] or meta['view']!='RA' or meta['panel']!=26 or
        meta['frames']!=240 or meta['grid_shape']!=[240,2,216,384] or
        meta['measurements_sha']!=sha('evidence/coverage.csv') or
        trace['measurements_sha']!=sha('evidence/trace_RA.csv') or
        meta['grid_sha']!=sha('evidence/coverage.grid') or
        meta['vertical_intervals']!=4320 or any(sha(safe(k))!=v for k,v in meta['sources'].items())):
        raise ValueError('Different aperture measurement')
    with open('evidence/coverage.csv',newline='') as h:area=list(csv.DictReader(h))
    with open('evidence/trace_RA.csv',newline='') as h:states=list(csv.DictReader(h))
    buffer=Path('evidence/coverage.grid').read_bytes()
    decoder=zlib.decompressobj()
    n=216*384
    data=decoder.decompress(buffer,n*480+1)
    if len(area)!=240 or len(states)!=240 or len(data)!=n*480 or not decoder.eof or decoder.unused_data:
        raise ValueError('Short or invalid aperture grid')
    delta=peak=0.
    for i,(r,s) in enumerate(zip(area,states)):
        if (int(r['frame'])!=i+90 or r['frame']!=s['frame'] or int(r['packed_n'])!=int(s['prisms']) or
            not all(math.isfinite(float(x)) for x in (*r.values(),*s.values())) or
            abs(float(r['packed_l'])-float(s['total_l']))>=.001 or
            abs(float(s['total_l'])-trace['nominal_l'])>=.001 or
            abs(sum(float(s[k+'_l']) for k in ('unbroken','interlocked','free','resting'))-float(s['total_l']))>.00001):
            raise ValueError('Unmatched window state at exposure '+str(i))
        for j,key in enumerate(('prior','packed')):
            a,b=float(r[key+'_fraction']),float(r[key+'_summed'])
            if not (0<=a<=1 and a<=b+1.e-6 and 0<float(r[key+'_l'])<84):
                raise ValueError('Invalid projection or volume')
            start=(2*i+j)*n
            delta=max(delta,abs(sum(data[start:start+n])/(n*255)-a))
            peak=max(peak,float(r[key+'_step_delta']))
        if i+90<trace['first_crack'] and (abs(float(r['prior_fraction'])-float(r['packed_fraction']))>1e-6
                or abs(float(r['prior_l'])-float(r['packed_l']))>.001):
            raise ValueError('Inconsistent unbroken state')
    if (delta>.00025 or peak>.001 or abs(delta-meta['max_bin_rounding_delta'])>1e-10
        or abs(peak-meta['max_gate_fraction_change_on_refinement'])>1e-10):
        raise ValueError('Window quadrature mismatch')
    return meta,area,states,buffer


def optical():
    """Probe transitively bound to the physical geometry and camera data."""
    md=load('evidence/interface.json')
    source=load('evidence/geometry_paneprobe.json')
    frames=[112,124,130,140,167,190,213,227]
    methods=['clear','facets','dielectric']
    if (md['geometry']!=sha('evidence/geometry_paneprobe.json') or
            md['signature']!=source['signature'] or md['coverage']!=sha('evidence/coverage.json')
            or md['frames']!=frames or md['subjects']!=methods or md['threshold']!=12
            or md['atlas_size']!=[2560,2880] or md['atlas']!=sha('evidence/interface_atlas.jpg')
            or md['jpg']!=sha('evidence/interface.jpg') or md['csv']!=sha('evidence/interface.csv')
            or any(sha(safe(k))!=v for k,v in md['sources'].items())
            or source['trace']!=sha('evidence/trace_RA.json')
            or source['frames']!=24 or len(source['interface'])!=24):
        raise ValueError('Unbound optics calibration')
    with open('evidence/interface.csv',newline='') as h:rows=list(csv.DictReader(h))
    with open('evidence/coverage.csv',newline='') as h:area=list(csv.DictReader(h))
    if len(rows)!=len(frames):raise ValueError('Partial experiment')
    for i,(f,r) in enumerate(zip(frames,rows)):
        if (not all(math.isfinite(float(x)) for x in r.values()) or int(r['frame'])!=f or
                int(r['exposure'])!=3*i or not 0<=int(r['detail_x'])<=1280 or
                not 0<=int(r['detail_y'])<=720 or
                float(r['area'])!=float(area[f-90]['packed_fraction'])):
            raise ValueError('Different location or camera gate')
        for j,method in enumerate(methods):
            num,name,n,changed=source['interface'][3*i+j]
            if (num!=str(f) or name!=method or n!=area[f-90]['packed_n'] or
                (name=='facets' and int(changed)) or
                (name=='dielectric' and (bool(int(changed))!=(f>112)))):
                raise ValueError('Incorrect optical assignment')
        for name in ('facets','dielectric','paired'):
            get=lambda k:float(r[name+'_'+k])
            if (abs(get('light12')+get('dark12')-get('over12'))>1.e-8 or
                    not 0<=get('over12')<=1 or not 0<=get('bg_over12')<=1 or
                    not 0<=get('bg_mae')<=255 or not 0<=get('mae')<=255):
                raise ValueError('Corrupt image statistics')
    if float(rows[0]['paired_mae'])!=md['baseline_mae'] or md['baseline_mae']>.2:
        raise ValueError('Negative control rendered differently')
    for suffix in ('mae','over12'):
        if md['increased_'+suffix+'_after_crack']!=sum(
                float(r['dielectric_'+suffix])>float(r['facets_'+suffix]) for r in rows[1:]):
            raise ValueError('Wrong comparison summary')
    return md,rows


def inputs():
    paths=[]
    def require(name,value):
        p=safe(name)
        if sha(p)!=value:raise ValueError('Changed simulation data: '+str(name))
        paths.append(p)
    for k in TRACKS:
        base='out/trials/'+k
        doc=load(base+'.complete')
        paths.append(Path(base+'.complete'))
        for ext,digest in doc['sha'].items():
            require(base+ext,digest)
        for name,digest in doc.get('code',{}).items():require(name,digest)
        if k!='c05':paths.append(safe(base+'.surface.json'))
    require('out/trials/hero.loads',load('evidence/pressure.json')['sha256'])
    for name,digest in load('out/trials/environment.json')['files'].items():require(name,digest)
    for key in INFILLS:
        doc=load('evidence/'+key+'.json')
        for name,digest in doc['inputs'].items():require(name,digest)
        for name,digest in doc['logs'].items():require(Path('evidence',name),digest)
        for name,item in doc['files'].items():
            require(Path('out/glazing',key,name+'.glass'),item['sha'])
    for family in ('hero','precision'):
        doc=load('evidence/landing_'+family+'.json')
        if not doc['support_checks'] or not doc['collision_checks']:raise ValueError('Incomplete bed audit')
        for name,digest in doc['sources'].items():require(name,digest)
        for key,digest in doc['files'].items():
            require(Path('out/glazing','dice_'+family,key+'.bed'),digest)
            audit=load('evidence/solid_'+key+'.json')
            if (audit['bed_sha']!=digest or audit['frames']!=240 or
                audit['peak_abs_delta_m3']>=.000004 or
                audit['cache']!=sha(Path('out/glazing','dice_'+family,key+'.glass'))):
                raise ValueError('Inconsistent geometry audit')
            for name,value in audit['sources'].items():require(name,value)
            require('evidence/solid_'+key+'.csv',audit['measurements_sha'])
        floor=load('evidence/floor_'+family+'.json')
        if (floor['bed']!=doc['files'][family] or floor['geometry']!=sha('solid.py')
            or floor['slab']!=sha('slab.py') or floor['cpp']!=sha('footprints.cpp')
            or any(r['pair_overlaps'] for r in floor['packed'].values())):
            raise ValueError('Unverified resting comparison')
    proof='evidence/slab_precision.json'
    slab=load(proof)
    if (slab['frames']!=240 or slab['pair_overlaps'] or slab['peak_abs_delta_m3']>.000004 or
        slab['peak_rest_error_m']>2e-6 or slab['support_fraction']<.99 or
        slab['cache']!=sha('out/glazing/dice_precision/precision.glass') or
        slab['bed_sha']!=sha('out/glazing/dice_precision/precision.bed')):
        raise ValueError('Invalid packed bed or volume')
    for name,value in slab['sources'].items():require(name,value)
    require('evidence/slab_precision.csv',slab['measurements_sha'])
    trace=load('evidence/trace_RA.json')
    if (trace['panel']!=26 or trace['frames']!=240 or trace['glass']!=slab['cache'] or
       trace['peak_abs_error_l']>=.001 or trace['bed']!=slab['bed_sha']):
        raise ValueError('Wrong window or measurement history')
    require(proof,trace['geometry'])
    for name,value in trace['sources'].items():require(name,value)
    require('evidence/trace_RA.csv',trace['measurements_sha'])
    gate=aperture()[0]
    for name,value in gate['sources'].items():require(name,value)
    require('evidence/coverage.grid',gate['grid_sha'])
    require('evidence/coverage.csv',gate['measurements_sha'])
    require('evidence/trace_RA.json',gate['trace'])
    light=load('evidence/subfacet.json')
    if (light['frames']!=240 or not light['identical_mesh_and_velocity'] or
        light['matched_vertices']!=slab['vertices']):raise ValueError('Unexpected shading change')
    require(proof,light['geometry_sha'])
    for name,value in light['sources'].items():require(name,value)
    bonds=load('evidence/bonds.json')
    for name,value in {**bonds['inputs'],**bonds['comparison_sources']}.items():require(name,value)
    if not bonds['matched_publication'] or bonds['cache']!=slab['cache']:raise ValueError('Unpaired run')
    optical()
    paths.extend(safe('evidence/'+f) for f in ('interface.json','interface.csv','interface.jpg',
                       'interface_atlas.jpg','geometry_paneprobe.json'))
    return set(paths)


def conform_receipt(meta,manifest,entries,kind):
    """Rebuild the frame mapping, without Blender, NumPy or FFmpeg."""
    if (kind not in ('impact76','follow76') or not meta['shots']
        or meta['script']!=sha('conform.py') or meta['clock']!='precision F090..F329'
        or (meta['n'],meta['fps'],meta['width'],meta['height'])!=(240,30,1920,1080)
        or meta['silent_chunks'] or meta['peak']>0 or not 0< meta['min_interframe_luma']
        or not 0<=meta['peak_5px_luma_residual']<=.9 or not re.fullmatch('[a-f0-9]{64}',meta['aac'])
        or meta['inputs']!=[entries[t]['mp4'] for t in meta['tags']]
        or meta['signatures']!={t:entries[t]['signature'] for t in meta['tags']}
        or not manifest[meta['audio_tag']]['audio']):
        raise ValueError('Unverified master '+kind)
    rows=meta['shots']
    if [f for r in rows for f in range(r['first'],r['end_exclusive'])]!=list(range(90,330)):
        raise ValueError('Non-consecutive cut')
    if kind=='follow76':
        overlay=meta['overlay']
        if (len(rows)!=1 or rows[0]['tag']!='rain76' or rows[0]['angle']!='RA'
                or overlay['tag']!='spill76' or overlay['angle']!='RA'
                or overlay['smoothstep']!=sorted(set(overlay['smoothstep']))
                or overlay['smoothstep'][0]!=overlay['first'] or
                overlay['smoothstep'][-1]!=overlay['end_exclusive']-1):
            raise ValueError('Mismatched tracking insert')
        a,b=[manifest[r['tag']] for r in (rows[0],overlay)]
        if any(a[k]!=b[k] for k in ('vibration','iris','shutter','exposure','dust','abrasion','tracks')):
            raise ValueError('Different lighting in optical transition')
        rows=rows+[overlay]
    elif 'overlay' in meta:
        raise ValueError('Mixed cut and follow')
    if set(r['tag'] for r in rows)!=set(meta['tags']):raise ValueError('Unknown edit source')
    for r in rows:
        q=manifest[r['tag']]
        start,end,offset=r['first'],r['end_exclusive'],r['source_index']
        expected=[['precision',r['angle'],f] for f in range(start,end)]
        if (not expected or q['timeline'][offset:offset+end-start]!=expected or
            (q['fps'],q['samples'],q['width'])!=(30,24,1920) or
            not q['glass_style']['packing'] or q['glass_style']['volume']!='split' or
            q['glass']!='dice_precision' or
            any(q['files'][f]!=v for f,v in meta['shared_files'].items())):
            raise ValueError('Unpaired edit at '+str(start))


def check(movies=None):
    hashes={}
    for line in Path('SHA256SUMS.txt').read_text(encoding='utf8').splitlines():
        h,name=line.split('  ',1)
        if not re.fullmatch('[a-f0-9]{64}',h) or name in hashes or sha(safe(name))!=h:
            raise ValueError('Changed or duplicate file '+name)
        hashes[name]=h
    if not all(str(path) in hashes for path in inputs()):raise ValueError('Unindexed solver data')
    index=load('archive/takes.json')
    films=0;plans={}
    for t,entry in index['takes'].items():
        path='archive/'+t+'/manifest.json'
        manifest=load(path)
        plans[t]=manifest
        for name,digest in manifest['files'].items():
            if name in LAUNCH:continue # Old guards are intentionally not retained.
            location=entry['inputs'][name]
            if hashes.get(location)!=digest:raise ValueError('Missing dependency '+name)
        if hashes[path]!=entry['signature'] or manifest['tag']!=t:
            raise ValueError('Unverified manifest')
        if len(manifest['timeline'])!=entry['frames']:raise ValueError('Wrong frame count')
        if movies and sha(Path(movies,'Rivet7-'+t+'.mp4'))!=entry['mp4']:raise ValueError(t)
        if not manifest.get('audio'):continue
        quality=load('archive/'+t+'/quality.json')
        if quality['sha256']!=entry['mp4'] or quality['render_signature']!=entry['signature']:
            raise ValueError('Wrong quality receipt for '+t)
        if [r[2] for r in manifest['timeline']]!=list(range(90,330)):raise ValueError('Unmatched sequence')
        films+=1
    md,_=optical()
    trial=index['takes'][md['tag']]
    if (trial['signature']!=md['signature'] or trial['mp4']!=md['mp4'] or trial['frames']!=24):
        raise ValueError('Wrong optical film')
    for movie,stamp in index['edits'].items():
        if movies and sha(Path(movies,movie))!=stamp:raise ValueError(movie)
    for tag in ('impact76','follow76'):
        movie='Rivet7-'+tag+'.mp4'
        if movie in index['edits']:
            edit=load('archive/'+tag+'.json')
            if edit['sha256']!=index['edits'][movie]:raise ValueError('Wrong film fingerprint')
            conform_receipt(edit,plans,index['takes'],tag)
    if 'spill76' in plans:
        p=plans['spill76'];g=load('evidence/geometry_spill76.json')
        if (p['glass_style']['interface']!='prism' or g['signature']!=index['takes']['spill76']['signature']
           or g['frames']!=len(g['interface']) or g['frames']!=len(p['timeline'])
           or any(a[1]!='all' or int(a[0])!=b[2] for a,b in zip(g['interface'],p['timeline']))):
            raise ValueError('Invalid insert geometry proof')
    if 'Rivet7-pane26.mp4' in index['edits']:
        pane=load('archive/pane26.json')
        if (pane['trace']!=sha('evidence/trace_RA.json') or pane['source']!=index['takes']['rain76']['mp4']
            or pane['script']!=sha('where.py') or pane['sha256']!=index['edits']['Rivet7-pane26.mp4']):
            raise ValueError('Unverified pane edit')
        card=load('evidence/window26.json')
        if (card['coverage']!=sha('evidence/coverage.json') or card['film']!=pane['source'] or
            card['script']!=sha('window_card.py') or card['jpg']!=sha('evidence/window26.jpg') or
            card['frames']!=[112,140,190,227]):raise ValueError('Unverified aperture still')
    if 'Rivet7-glass-final.mp4' in index['edits']:
        film=load('archive/glass-final.json')
        if (film['volume_source']!=sha('evidence/solid_precision.csv')
           or film['inputs']!=[index['takes'][tag]['mp4'] for tag in ('rime75','cascade76')]
           or film['sha256']!=index['edits']['Rivet7-glass-final.mp4']):
            raise ValueError('Invalid volume comparison')
    count=sum(len(load('evidence/'+key+'.json')['files']) for key in INFILLS)
    print(f'OK: {len(hashes)} SHA256, {len(TRACKS)} motion caches, {count} glazing tracks, 3 beds, '
          f'{films} rendered films, {len(index["edits"])} edits; movies checked: {bool(movies)}')


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--movies',type=Path,help='Also check the associated final MP4 files on disk')
    check(parser.parse_args().movies)
