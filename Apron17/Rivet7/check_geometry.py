"""Non-rendering Blender scene validation for selected output frames only."""

import subprocess as sp
from pathlib import Path
import tempfile, sys, os, shutil
from kit import load, atomic, sha
from policy import approved
from dispatch import scripts,glass_file,needed,stage
from configure import sequence

os.chdir(Path(__file__).resolve().parent)


def audit_sealed(blender,tag):
    """Audit the exact sealed timeline and geometry. No rendering, no live SSH."""
    src=stage(tag)
    stamp=src/'manifest.json'
    plan=load(stamp)
    approved(plan)
    if plan['tag']!=tag or not plan.get('glass') or len(plan["timeline"])>240:
        raise ValueError('Expected a sealed glazing test or one full film')
    expected=set(scripts(plan))
    for k in plan['tracks']:
        expected.update(k+ext for ext in ('.csv','.json','.bin','.glass','.loads'))
        if plan.get('glass_style',{}).get('packing'):expected.add(k+'.bed')
    if plan.get('fine_shutter'):expected.add('precision.detail')
    if set(plan['files'])!=expected or any(sha(src/name)!=digest for name,digest in plan['files'].items()):
        raise ValueError('Unexpected or damaged sealed payload')
    if any(sha(src/name)!=sha(name) for name in scripts(plan)):
        raise ValueError('Do not audit retired scripts against the current tree')
    with tempfile.TemporaryDirectory(dir="out") as scratch:
        root=Path(scratch).resolve()
        for name in expected|{'manifest.json'}:shutil.copyfile(src/name,root/name)
        result=sp.run([blender,'-b','--factory-startup','--python-exit-code','1',
            '-P',str(root/'render.py'),'--','--audit'],capture_output=True,text=True,timeout=600)
        if result.returncode:
            print(result.stdout[-2000:],result.stderr[-2000:])
            result.check_returncode()
        if list(root.glob('*.png')) or (root/'frames').exists():raise ValueError('Unexpected image output')
        entries=[line.split() for line in result.stdout.splitlines() if line.startswith('AUDIT ')]
        if [(e[2],int(e[1])) for e in entries]!=[(c,f) for t,c,f in plan['timeline']]:
            raise ValueError('Short audit, unknown order or repeated trajectory poses')
        report=dict(tag=tag,signature=sha(stamp),frames=len(entries),objects=[min(int(e[4]) for e in entries),
             max(int(e[4]) for e in entries)],polygons=[min(int(e[5]) for e in entries),
             max(int(e[5]) for e in entries)],geometry_only=True)
        if plan.get('glass_style',{}).get('interface'):
            from transmit import treatment
            import csv
            with open('evidence/trace_RA.csv') as t:rows=list(csv.DictReader(t))
            samples=[line.split() for line in result.stdout.splitlines() if line.startswith('INTERFACE ')]
            if len(samples)!=len(entries):raise ValueError('Missing dielectric assignment')
            for j,(_,frame,mode,n,changed) in enumerate(samples):
                row=rows[int(frame)-90]
                if int(frame)!=int(entries[j][1]) or mode!=treatment(plan,j):raise ValueError('Changed exposure')
                if mode!='all' and n!=row['prisms']:raise ValueError('Wrong number of test prisms')
                if mode=='facets' and int(changed):raise ValueError('Unexpected base change')
                if mode=='dielectric' and (bool(int(changed))!=(float(row['free_l'])+float(row['resting_l'])>0)):
                    raise ValueError('Unintended dielectric assignment')
                if mode=='clear' and int(changed)<int(n)*5:raise ValueError('Missed diagnostic side')
            report.update(interface=[r[1:] for r in samples],trace=sha('evidence/trace_RA.json'))
        print(report,'seconds',entries[-1][6])
        atomic('evidence/geometry_'+tag+'.json',report)


def main():
    blender = "/Applications/Blender.app/Contents/MacOS/Blender"
    if not Path(blender).exists():
        raise SystemExit("Local geometry audit is configured for macOS")
    import argparse
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--label",help="Audit the exact sealed glazing shot, all exposures")
    parser.add_argument("frames",nargs="*",type=int)
    parser.add_argument("--full",action="store_true",help="Audit all 240 frames; never start Cycles")
    parser.add_argument("--angles",default="E")
    parser.add_argument("--insert",action="store_true",help="Inspect high-speed C05 without rendering")
    parser.add_argument("--precision",action="store_true",help="Inspect seat and end-face model")
    parser.add_argument("--clean",action="store_true")
    parser.add_argument("--glass",action="store_true",help="Audit the infill shell and shutter attributes")
    args=parser.parse_args()
    if args.label:
        if args.frames or args.clean or args.insert or args.precision or args.full or args.glass or args.angles!='E':
            parser.error('A label already fixes the complete timeline and scene')
        return audit_sealed(blender,args.label)
    if args.glass and args.clean:parser.error('Glazing needs the measured contact ledger')
    frames=list(range(90,330)) if args.full else (args.frames or [90,97,125,179,241,269,310,329])
    timeline={f:angle for k,angle,span in sequence(args.angles) for f in range(*span["range"])}
    if not all(f in timeline for f in frames):parser.error('Outside F90-329')
    if (args.insert and args.precision) or (args.clean and (args.insert or args.precision)):
        parser.error("Use a single track with the matched impact ledger")
    track = 'c05' if args.insert else 'precision' if args.precision else 'hero'
    info = load("out/trials/"+track+".complete")
    with tempfile.TemporaryDirectory(dir="out") as scratch:
        root = Path(scratch).resolve()
        for ext in [".json", ".bin", ".csv"]+([] if args.clean else [".loads"])+([".detail"] if args.precision else []):
            shutil.copyfile("out/trials/" + track + ext, root / (track + ext))
        cfg = dict(
            width=1920,
            tracks={track:dict(offset=info["settings"]["offset"])},
            fps=30,
            samples=24,
            effects=not args.clean,
            dust=0 if args.clean or args.insert else .17,
            skin=not args.clean,
            iris=0 if args.clean else 3.25,
            vibration=not (args.clean or args.insert),
            chronograph=args.insert,
            fine_shutter=args.precision,
            shutter=0.38,
            timeline=[[track, timeline[t], t] for t in frames],
        )
        if args.glass:
            cfg['glass']='glass_'+('hero' if args.insert else track)
            cfg['reserve_mib']=needed(cfg)+1536
            cfg["tracks"][track]['sha256']=info["sha"][".bin"]
            shutil.copyfile(glass_file(cfg,track),root/(track+'.glass'))
        for f in scripts(cfg):
            shutil.copyfile(f, root / f)
        atomic(root / "manifest.json", cfg)
        sp.run(
            [
                blender,
                "-b",
                "--factory-startup",
                "--python-exit-code",
                "1",
                "-P",
                str(root / "render.py"),
                "--",
                "--audit",
            ],
            check=True,
        )


if __name__ == "__main__":
    main()
