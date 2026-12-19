"""Plan sampled shots or full infill films. No network, no Cycles.
Examples: python3 pane_shots.py panes01 --proof
          python3 pane_shots.py optics01 --track c05 --proof
          python3 pane_shots.py master01 --angles 'WA90 PE112 PG146 PI189 PM225 PN283'
"""
from pathlib import Path
import argparse,re
from configure import configure,sequence
from kit import sha,load
from dispatch import build
from macro import OPTICS
from angles import find_camera

PROOF=(
    ("PA PB PC WA WB VA",(90,98,102,109,117)),
    ("PD PE WC TB",(112,125,133,141,150)),
    ("PF PG PH WF",(150,165,177,190,202)),
    ("PI PJ PK WD",(182,196,215,228,237)),
    ("PL PM WE",(228,243,250,265,280)),
    ("PN PO PP WG",(275,293,312,322,329)),
    ("PX WH FA",(94,116,139,174,197,225,249,277,309,329)),
)
OPTICAL=("MA MB ME MF MG MH MJ MK",(90,117,119,124,138,148,174,215,225,237,265,315))
# Full-resolution scouts: 51 exposures instead of re-rendering every cut.
SHORT=(
    ("WA PC VA",(90,102,112)),
    ("PD PE WC",(125,137,148)),
    ("PH PG",(160,180,199)),
    ("PI WD",(196,219,235)),
    ("PL WE",(243,252,268)),
    ("PN WG",(278,305,329)),
    ("PX FA WH",(108,175,288)),
)
CLOSE=(("MB ME MG MH MJ",(90,119,132,148,212,225,249,317)),)
INTERVALS=dict(pulse=[90,96,98,100,103,109,115,124,133,141,152,163,185,203,220,232,242,246,251,264,277,297,315,329],
              detail=[90,116,117,119,121,125,132,146,153,167,197,220,225,231,247,299,329])


def options(p):
    p.add_argument('tag')
    p.add_argument('--target',choices=['gpu5080','linux5090'],default='gpu5080',
                   help='Seal the take for one platform only. This does not submit it.')
    p.add_argument('--track',choices=['precision','hero','c05'],default='precision')
    p.add_argument('--proof',action='store_true',help='Use all lens tests (no sound)')
    p.add_argument('--short',action='store_true',help='Use only editorially relevant exposures on a proof')
    p.add_argument('--spot',help='Individual camera/exposure pairs, e.g. "WA90 PD134 PI219"; silent test')
    p.add_argument('--angles',help='Shot order for a complete film, or lens names for --proof')
    p.add_argument('--sample',action='store_true',help='Use sparse stills at the specified final edit')
    p.add_argument('--width',type=int)
    p.add_argument('--samples',type=int)
    p.add_argument('--iris',type=float,default=3.2)
    p.add_argument('--exposure',type=float)
    p.add_argument('--shutter',type=float,default=.335)
    p.add_argument('--dust',type=float)
    p.add_argument('--lock',action='store_true',help='Disable inertial camera response')
    p.add_argument('--color',type=float,default=1.)
    p.add_argument('--edge',type=float,default=1.)
    p.add_argument('--strip',type=float,default=0.,help='Directional broken-glass highlights')
    p.add_argument('--abrasion',type=float,default=0.,help='Add contact-driven metal lights and floor grit')
    p.add_argument('--cache',help='Explicit glazing descriptor without .json')
    p.add_argument('--size',type=float,default=1.,help='Effective dice optical diameter multiplier')
    p.add_argument('--bloom',type=float,default=1.,help='Scattering on still-interlocked packets')
    p.add_argument('--volume',choices=('block','split'),help='Closed 9 mm prisms: aggregate or progressive subcells')
    p.add_argument('--packing',action='store_true',help='Use the verified per-chip resting bed from landing.py')
    p.add_argument('--original-rings',action='store_true',help='Reproduce the 7.6 packed export instead of the corrected 7.6b')
    p.add_argument('--facets',action='store_true',help='Carry optical microfacets with the 7.6b prisms')
    p.add_argument('--interface',choices=('triplet','prism'),
                   help='With --facets on precision: three optical controls on RA, or refractive inserts')
    return p.parse_args()


def plan(a):
    key=a.track
    insert=key=='c05'
    group=a.cache or 'glass_'+('hero' if insert else key)
    file=Path('evidence',group+'.json')
    doc=load(file)
    if doc['files'][key]['sha']!=sha('out/glazing/'+group+'/'+key+'.glass'):
        raise ValueError('Mismatched infill input')
    if a.proof and a.sample:raise ValueError('Use --sample OR --proof')
    if a.packing and a.volume!='split':raise ValueError('Packing needs --volume split')
    if a.original_rings and not a.packing:raise ValueError('Only for historic packed exports')
    if a.facets and (not a.packing or a.original_rings):raise ValueError('Facets need the paired bed')
    if a.interface and (not a.facets or key!='precision' or group!='dice_precision'):
        raise ValueError('Optical comparisons require the precision faceted stream')
    if a.interface=='triplet' and not (a.spot and a.lock):
        raise ValueError('The comparison needs RA spot frames with --lock')
    if a.spot:
        if a.proof or a.sample or a.angles or a.short:raise ValueError('Specify only the spot list')
        shots=[]
        seen=set()
        for item in a.spot.split():
            pair=re.fullmatch(r'([A-Z]{1,3})([0-9]{2,3})',item)
            if not pair or not 90<=int(pair[2])<=329:raise ValueError('Bad spot '+item)
            unit=(pair[1],int(pair[2]))
            if unit in seen:raise ValueError('Repeated camera and exposure')
            if a.interface=='triplet' and unit[0]!='RA':raise ValueError('The test window is framed by RA')
            seen.add(unit)
            shots.append([key,pair[1],[int(pair[2])]*(3 if a.interface=='triplet' else 1)])
        if not shots:raise ValueError('Empty spot list')
    elif a.proof:
        shots=[]
        tests=(CLOSE if insert else SHORT) if a.short else ([OPTICAL] if insert else PROOF)
        for names,seq in tests:
            for name in names.split():
                if a.angles and name not in a.angles.split():continue
                shots.append([key,name,list(seq)])
        if not shots or a.angles and set(a.angles.split())!={v for _,v,_ in shots}:
            raise ValueError("No matching test optics")
    else:
        if not a.angles:raise ValueError("Supply the confirmed cameras")
        shots=sequence(a.angles,1,key)
        if a.sample:
            picks=INTERVALS['detail' if insert else 'pulse']
            shots=[[k,v,[j for j in range(*span['range']) if j in picks]] for k,v,span in shots]
            if any(not pick for k,v,pick in shots):raise ValueError('Edit misses one or more beats')
    for k,v,p in shots:
        if insert and v not in OPTICS:raise ValueError("Unknown insert lens")
        if not insert:find_camera(v,90,-2.2)
    if not (a.iris>=0 and 0<=a.shutter<=.65 and 0<=a.color<=3. and 0<=a.edge<=5.):
        raise ValueError('Invalid optical control')
    test=a.proof or a.sample or bool(a.spot)
    w=a.width or 1920
    spp=a.samples or 24
    shake=not (insert or a.lock)
    exposure=a.exposure if a.exposure is not None else (-1.55 if insert else -1.49)
    extra=dict(iris=a.iris,skin=True,shutter=a.shutter,glass=group,
               glass_style=dict(color=a.color,edge=a.edge))
    if not 0<=a.abrasion<=3:raise ValueError('Abrasion strength outside calibration')
    if not 0<=a.strip<=20:raise ValueError("Strip-light calibration")
    if a.strip:extra['glass_style'].update(strip=a.strip)
    if doc.get('format')=='interlock1':
        if not (.5<=a.size<=1.33 and .1<=a.bloom<=4):raise ValueError('Uncalibrated granules')
        extra['glass_style'].update(interlock=True,size=a.size,bloom=a.bloom)
        extra['reserve_mib']=9728
        if a.volume:
            if a.size!=1:raise ValueError('Never scale a mass-conserving chip')
            extra['glass_style'].update(crest=True,deposit=True,volume=a.volume)
            if a.packing:
                extra['glass_style'].update(packing=True)
                if not a.original_rings:extra['glass_style'].update(rings=2)
            extra['reserve_mib']=10240 if a.volume=='block' else 12288
            if a.facets:
                extra['glass_style'].update(facets=True)
                extra['reserve_mib']=12800
                if a.interface:extra['glass_style'].update(interface=a.interface)
    elif a.size!=1 or a.bloom!=1 or a.volume:
        raise ValueError('Only dicing caches can be graded with --size or --bloom')
    if a.target!='gpu5080':extra.update(target=a.target)
    if a.abrasion:extra.update(abrasion=a.abrasion)
    if insert:
        if a.dust:raise ValueError('Dust is not sampled at 300 Hz')
        extra.update(chronograph=True)
    else:
        if key=='precision':extra.update(fine_shutter=True)
        extra.update(dust=.18 if a.dust is None else a.dust)
    configure(a.tag,shots,w,spp,30,not test,True,shake,exposure,**extra)
    build(a.tag)


if __name__=='__main__':
    plan(options(argparse.ArgumentParser(description=__doc__)))
