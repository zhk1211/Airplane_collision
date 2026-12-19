"""Seal the final alternative mechanics readback, separate from the hero.

Requires seatstudy first. On an unpacked handoff the sealed exports alone are
sufficient to audit, shade and redisplay the work; no new numerics needed.
"""
from pathlib import Path
import csv
import json
import os
import shutil
import subprocess as sp
import tempfile

import numpy as np

from kit import sha, load, atomic
from inspect_track import read
from pressure import validate as check_ledger
from experiments import params, validate

os.chdir(Path(__file__).resolve().parent)
PARENT = Path("out/endcaps/seatonce")
OUT = Path("out/trials/precision")
SEAL = OUT.with_suffix(".complete")
EXT = (".csv", ".json", ".bin", ".loads", ".detail")


def extract(tmp, known):
    app = tmp/"export"
    sp.run(["clang++","-O3","-std=c++17","precision.cpp","-o",str(app)],check=True)
    sp.run([str(app),str(app)],check=True,timeout=90)
    parent=load(PARENT.with_suffix(".complete"))
    for e in (".bin",".csv",".gaps"):
        if sha(app.with_suffix(e)) != parent["sha"][e]:
            raise ValueError("Readback diverged from the study: "+e)
    if sha(app.with_suffix(".bin"))!=known:
        raise ValueError("Incorrect readback")
    data=load(PARENT.with_suffix(".json"))
    q=np.fromfile(app.with_suffix(".loads"),dtype="<f8").reshape(-1,14)
    data["contacts"]=len(q)
    atomic(app.with_suffix(".json"), data)
    central,_=read(str(app))
    # 239 time intervals, each sampled at 1/4 and 3/4 physical time.
    parts=np.fromfile(app.with_suffix(".slices"),dtype=central.dtype)
    assert len(parts)==2*239
    a=parts["a"][:,:,:11].copy()
    assert a.shape==(478,1125,11)
    y=parts["y"].copy()
    ends=np.fromfile(app.with_suffix(".ends"),dtype="<f8").reshape(-1,21)
    with app.with_suffix(".detail").open("wb") as fp:
        np.savez_compressed(fp, stations=a, y=y, faces=ends)
    assert len(ends)==data["cuts"]
    return app


def check(app):
    raw,meta=read(str(app))
    with np.load(app.with_suffix(".detail"),allow_pickle=False) as db:
        a, y, ends = db['stations'],db['y'],db['faces']
    if not (np.isfinite(a).all() and np.isfinite(ends).all() and np.isfinite(y).all()):
        raise ValueError("Nonfinite readback")
    mm=raw["a"]
    assert y.shape==(478,) and a.shape==(478,1125,11)
    assert (y[::2]>raw["y"][:-1]).all() and (y[1::2]<raw["y"][1:]).all()
    assert (np.diff(y)>0).all()
    assert (a[::2,:,10]>=mm[:-1,:,10]).all()
    assert (a[1::2,:,10]<=mm[1:,:,10]).all()
    assert (a[::2,:,10]<=a[1::2,:,10]).all()
    assert ends.shape==(meta["cuts"],21)
    basis=ends[:,3:].reshape(-1,2,3,3)
    assert np.max(abs(basis@np.swapaxes(basis,-1,-2)-np.eye(3)))<1e-9
    assert np.min(np.linalg.det(basis))>.99999
    with app.with_suffix(".csv").open() as fp:
        sections=[r for r in csv.DictReader(fp) if r["kind"]=="section"]
    for d,row in zip(ends,sections):
        assert np.array_equal(d[:3],[int(row[k]) for k in ("index","frame","substep")])
    fallback=0
    for index,center in enumerate(mm):
        if 0<index<239:
            l,r=a[2*index-1:2*index+1,:,10]
            if not np.array_equal(l,r):fallback+=1
    contact=check_ledger(app.with_suffix(".loads"),str(app))
    metrics=validate(str(app),params("hero"))
    return dict(kinematics=metrics,ledger=contact,subframe_samples=len(a),
                one_sided_at_rupture=fallback,
                trim_m=.211,face_stiffness_Nm=1.2e8,tip_window_s=.060)


def main():
    source=load("evidence/seats.json")
    known=source["results"]["seatonce"]["sha256"]
    code=dict(source["code"],**{"precision.cpp":sha("precision.cpp")})
    if not all(sha(k)==h for k,h in code.items()):
        raise ValueError("Research source changed")
    if not SEAL.exists():
        if any(OUT.with_suffix(e).exists() for e in EXT):
            raise FileExistsError("Partial precision cache")
        with tempfile.TemporaryDirectory(dir=OUT.parent) as scratch:
            stage=extract(Path(scratch),known)
            result=check(stage)
            for e in EXT:
                stage.with_suffix(e).rename(OUT.with_suffix(e))
            info=dict(code=code,settings=dict(params("hero"),contacts="seatonce"),
                      sha={e:sha(OUT.with_suffix(e)) for e in EXT},metrics=result["kinematics"])
            atomic(SEAL,info)
    stamp=load(SEAL)
    if (stamp["code"]!=code or stamp["sha"][".bin"]!=known or
            any(sha(OUT.with_suffix(e))!=v for e,v in stamp["sha"].items())):
        raise ValueError("Readback checksum changed")
    result=check(OUT)
    atomic("evidence/precision.json", dict(result,sha=stamp["sha"]))
    print(result["ledger"])
    print("Export verified:",stamp["sha"][".bin"],"one-sided frames:",result["one_sided_at_rupture"])


if __name__=="__main__":
    main()
