"""Optional fresh-cut contact experiment. Does not regenerate release caches.

One sequential local CPU study (~65 s on the project Mac). No rendering,
network, or scheduling. Records first-release contact, not later re-impacts.
"""
import os
import csv
import json
import subprocess as sp
import tempfile
from pathlib import Path

import numpy as np

from experiments import params, validate
from kit import load, atomic, sha
from inspect_track import read

os.chdir(Path(__file__).resolve().parent)
BASE = Path("out/trials/hero")
DST = Path("out/endcaps")
CASES = {"passive": 0, "isection": 1, "envelope": 2, "once": 3}
K = 1.2e8
EXT = [".json", ".bin", ".csv", ".gaps"]


def unchanged():
    # Guard against an unnoticed change of sweep order or base physics.
    original = Path("rods.cpp").read_text()
    original = original[original.index("  void step() {"):original.index("  void save(FILE")].strip()
    variant = Path("tipstudy.cpp").read_text()
    variant = variant[variant.index("  void execute() {"):variant.index("\n};\n\nint specimen()")].strip()
    for line in ["    clipContacts();", "      for (auto &c : active) solveTip(c);",
                 "    measureFaces();"]:
        if variant.count(line)!=1:
            raise ValueError("Unexpected hook")
        variant=variant.replace(line+"\n","")
    if variant.replace("void execute() {","void step() {") != original:
        raise ValueError("Different substep routine")
    src = load("out/trials/environment.json")["files"]
    src["tipstudy.cpp"] = sha("tipstudy.cpp")
    if not all(sha(k)==v for k,v in src.items()):
        raise ValueError("Frozen code changed")
    base = load(BASE.with_suffix(".complete"))
    assert params("hero")==base["settings"]
    assert all(sha(BASE.with_suffix(k))==v for k,v in base["sha"].items())
    return dict(code=src, settings=base["settings"], parent=base["sha"], K=K)


def summarize(root, mode, *, new_seats=False):
    r, m = read(str(root))
    times = np.genfromtxt(root.with_suffix(".gaps"), delimiter=",", names=True)
    if mode==0 and not new_seats:
        for ext in (".bin",".csv"):
            if sha(root.with_suffix(ext))!=sha(BASE.with_suffix(ext)):
                raise ValueError("Passive logging changed the reference")
        assert times["impulse_Ns"].max()==0
    elif mode!=0:
        assert np.all(times["impulse_Ns"] >= 0)
        assert times["impulse_Ns"].sum()>0
        assert m["imbalance"] < 1.e-9 and m["torque"] < 1.e-8
    check = validate(str(root),params("hero"))
    assert int((times["age"]==0).sum())==m["cuts"]
    assert times['age'].min()==0 and times["age"].max()<=144
    assert not (times["contacts"]>4).any()
    assert np.isfinite(times.tolist()).all()
    hero,_ = read(str(BASE))
    # Trimming end capsules changes constraints *before* the first split.
    count=6 if new_seats else 35
    assert np.array_equal(hero[:count], r[:count])
    rows = []
    for idx in sorted(set(times["seam"].astype(int))):
        d = times[times["seam"]==idx]
        assert (np.diff(d["age"])==1).all()
        gap = np.maximum(0.,-d["metal_gap_m"])*1000.
        box = np.maximum(0.,-d["box_gap_m"])*1000.
        rows.append(dict(index=int(idx), frame=int(d["frame"][0]), age_steps=int(d["age"][-1]),
                         metal_peak_mm=float(gap.max()), box_peak_mm=float(box.max()),
                         J_Ns=float(d["impulse_Ns"].sum()),
                         contacts=int((d["contacts"]>0).sum()),
                         metal_beyond_1mm=int((gap>1.).sum()),
                         no_metal_overlap=int(((box>.1)&(d["points"]==0)).sum())))
    key = ["cuts","clip","first_cut","one_end","speed","maxStretch","maxV","maxPen",
           "rear","roof","impulse","residual","imbalance","torque","impulse_error","sha256"]
    if mode == 3 or new_seats:
        key.extend(["retired", "peakNode", "peakStep", "peakFrame"])
        for i in np.unique(times["seam"]):
            assert (times[times["seam"]==i]["points"][:-1] > 0).all()
    return dict({k:check[k] for k in key}, details=rows,
                peak_mm=max(row["metal_peak_mm"] for row in rows),
                first_peak_mm=min(rows,key=lambda r:r["frame"])["metal_peak_mm"],
                at_259_peak_mm=next(row["metal_peak_mm"] for row in rows if row["index"]==259),
                p95_mm=float(np.quantile(np.maximum(0.,-times["metal_gap_m"])*1000., .95)),
                active_substeps=int((times["contacts"]>0).sum()),
                excess_1mm=int((times["metal_gap_m"]<-.001).sum()),
                contact_impulse_Ns=float(times["impulse_Ns"].sum()))


def run():
    meta = unchanged()
    DST.mkdir(exist_ok=True, parents=True)
    results = {}
    with tempfile.TemporaryDirectory(dir=DST) as tmp:
        app = Path(tmp)/"test"
        for name,mode in CASES.items():
            root = DST/name
            seal=root.with_suffix(".complete")
            settings=dict(meta, mode=mode)
            if mode==3:
                settings["extra"]=sha("release.cpp")
            if not seal.exists():
                if any(root.with_suffix(e).exists() for e in EXT):
                    raise ValueError("Partial earlier output; inspect first")
                if mode==3:
                    app=Path(tmp)/"onceonly"
                    sp.run(["clang++","-std=c++17","-O3","release.cpp","-o",str(app)],check=True)
                elif not app.exists():
                    sp.run(["clang++","-std=c++17","-O3","tipstudy.cpp","-o",str(app)],check=True)
                    sp.run([str(app),"check"],check=True)
                scratch=Path(tmp)/name
                command=[str(app),str(scratch)]+([] if mode==3 else [str(mode),str(K)])
                values=json.loads(sp.check_output(command,
                                                  text=True,timeout=90))
                atomic(scratch.with_suffix(".json"), values)
                summarize(scratch,mode)
                for e in EXT:
                    scratch.with_suffix(e).rename(root.with_suffix(e))
                atomic(seal,dict(settings=settings,sha={e:sha(root.with_suffix(e)) for e in EXT}))
            record=load(seal)
            if (record["settings"]!=settings or any(sha(root.with_suffix(e))!=v for e,v in record["sha"].items())):
                raise ValueError("Read-only trial fingerprint changed: "+name)
            m=summarize(root,mode)
            results[name]=m
            print(name,{k:v for k,v in m.items() if k not in ("details","sha256")},flush=True)
    atomic("evidence/endcaps.json",dict(meta,extra=sha("release.cpp"),results=results))
    with Path("evidence/endcaps.csv").open("w",newline="") as f:
        fields=["case",*results["passive"]["details"][0].keys()]
        out=csv.DictWriter(f,fieldnames=fields)
        out.writeheader()
        for name,stats in results.items():
            for r in stats["details"]:
                out.writerow(dict(case=name,**r))


if __name__=="__main__":
    run()
