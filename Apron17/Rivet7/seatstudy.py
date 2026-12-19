"""Test removing the overlapping capsule tails at shared end plates.

A separate, two-case local CPU experiment. Never changes the selected film.
Writes to out/endcaps/seat* and evidence/seats.json. No rendering or network.
"""
from pathlib import Path
import json
import subprocess as sp
import tempfile

from kit import sha, load, atomic
from tipstudy import unchanged, summarize, DST, EXT


def run():
    template = Path("tipstudy.cpp").read_text()
    step = template[template.index("  void execute() {"):template.index("\n};\n\nint specimen()")]
    modified=Path("seatstudy.cpp").read_text()
    if step.replace("execute()", "stepWithSeats()").replace("    nearby();","    broadAndTrim();") not in modified:
        raise ValueError("Unexpected solver modification")
    seal=unchanged()
    seal["code"]["seatstudy.cpp"]=sha("seatstudy.cpp")
    DST.mkdir(exist_ok=True, parents=True)
    runs={}
    with tempfile.TemporaryDirectory(dir=DST) as tmp:
        app=Path(tmp)/"seats"
        for key, mode in {"seat":0,"seatonce":1}.items():
            base=DST/key
            stamp=base.with_suffix(".complete")
            if not stamp.is_file():
                if any(base.with_suffix(e).exists() for e in EXT):
                    raise ValueError("Inspect old output: "+key)
                if not app.exists():
                    sp.run(["clang++","-O3","-std=c++17","seatstudy.cpp","-o",str(app)], check=True)
                stem=Path(tmp)/key
                d=json.loads(sp.check_output([str(app),str(stem),str(mode)], text=True, timeout=80))
                atomic(stem.with_suffix(".json"),d)
                summarize(stem,mode,new_seats=True)
                for e in EXT:
                    stem.with_suffix(e).rename(base.with_suffix(e))
                atomic(stamp,dict(source=seal,mode=mode,sha={e:sha(base.with_suffix(e)) for e in EXT}))
            s=load(stamp)
            if (s["mode"]!=mode or s["source"]!=seal or
                    any(sha(base.with_suffix(e))!=v for e,v in s["sha"].items())):
                raise ValueError("Cached trial is not this experiment")
            runs[key]=m=summarize(base,mode,new_seats=True)
            print(key,{k:v for k,v in m.items() if k not in ("sha256","details")},flush=True)
    atomic("evidence/seats.json",dict(seal,results=runs))


if __name__=="__main__":
    run()
