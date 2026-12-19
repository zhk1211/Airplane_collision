"""Reproducible, bounded CPU check of the mechanics; never calls Blender.
Single-threaded. Reruns only missing caches; refuse stale inputs.
"""

from pathlib import Path
import math, platform, argparse, subprocess as sp, time, sys, os

os.chdir(Path(__file__).resolve().parent)
from kit import atomic, load, sha
from inspect_track import read
from measure import detail
import csv, numpy as np

FILES = ["rods.cpp", "bench.cpp", "math.hpp", "aircraft.hpp", "canopy.hpp"]
BASE = dict(
    div=10,
    hz=2400,
    iterations=28,
    fracture=1,
    twist=1,
    self=1,
    anisotropy=1,
    anchors=1,
    opening=0.085,
    clip=96500,
    shoe=700000,
    elastic=1,
    offset=0.44,
    bearing=2,
    seam=29500,
    steel_mu=0.26,
    reciprocal=1,
)
TEST = {
    "hero": {},
    "intact": dict(fracture=0),
    "notwist": dict(twist=0),
    "isotropic": dict(anisotropy=0),
    "nocontact": dict(self=0),
    "nobearing": dict(bearing=0),
    "noreturn": dict(reciprocal=0),
    "slippery": dict(steel_mu=0),
    "slow": dict(hz=1200),
    "double": dict(iterations=56),
    "coarse": dict(div=5),
}


def params(tag):
    return {**BASE, **TEST[tag]}


def validate(prefix, k):
    d, m = read(prefix)
    a = d["a"]
    u = d["joins"]
    n = k["div"]
    assert len(d) == 240 and np.isfinite(a).all() and np.isfinite(d["v"]).all()
    assert abs(m["mass"] - 23370) < 0.001 and m["Perr"] < 1.0e-6 and m["Merr"] < 1.0e-6
    assert (np.diff(u.astype(int), axis=0) >= 0).all() and (
        np.diff(a[:, :, 10], axis=0) >= 0
    ).all()
    assert not np.any(u[:6]) and not a[:6, :, 9:11].any()
    assert (np.diff(a[:, :, 9], axis=0) >= -1.0e-6).all()
    assert (d["v"] > 0).all() and not np.any(np.abs(d["J"][:6]) > 1.0e-8)
    tangent = a[:, :, 3:6] - a[:, :, :3]
    tangent /= np.linalg.norm(tangent, axis=2, keepdims=True)
    directors = a[:, :, 6:9]
    orth = np.max(abs((directors * tangent).sum(axis=2)))
    assert orth < 5.0e-5 and abs(np.linalg.norm(directors, axis=2) - 1).max() < 2.0e-6
    open_edges = a[:, : 94 * n, 10]
    assert int(open_edges[-1].sum()) == m["cuts"]
    if not k["fracture"]:
        assert not open_edges.any()
    if not k["twist"]:
        assert not a[:, :, 11:].any()
    starts = np.r_[np.arange(0, 54 * n, 6 * n), np.arange(54 * n, 94 * n, n)]
    broken = open_edges > 0
    broken[:, starts] = True
    gaps = np.linalg.norm(a[:, 1 : 94 * n, :3] - a[:, : 94 * n - 1, 3:6], axis=2)
    assert np.max(gaps[~broken[:, 1:]]) == 0.0
    residual = max(abs(np.cumsum(d["J"]) - 320000 * (11 - d["v"])))
    assert residual < 1.0e-5
    with open(prefix + ".csv") as f:
        rows = list(csv.DictReader(f))
    assert len([r for r in rows if r["kind"] == "section"]) == m["cuts"]

    def frames(label):
        return [int(r["frame"]) for r in rows if r["kind"] == label]

    since = frames("section")
    intact = u[:, :80].reshape(-1, 40, 2).sum(axis=2)
    pre = np.where(intact == 1, 1, 0)
    longest = 0
    for v in pre.T:
        runs = np.flatnonzero(np.diff(np.r_[0, v, 0])).reshape(-1, 2)
        if len(runs):
            longest = max(longest, int(np.diff(runs, axis=1).max()))
    steel = a[:, : 94 * n]
    jitter = abs(steel[:, :, 11])
    dt = np.array([30] * 6 + [75] * 233)
    vel = np.linalg.norm(np.diff(steel[:, :, :3], axis=0), axis=-1) * dt[:, None]
    nr = round(n * 6.8 / 3)
    front = a[:, 94 * n + 3 * nr, :3]
    point129 = max(np.linalg.norm(a[39, : 54 * n, :3] - a[0, : 54 * n, :3], axis=-1))
    cuts = [int(r["index"]) for r in rows if r["kind"] == "section"]
    inbetween = sum((i % (6 * n)) % (6 * n // 5) != 0 for i in cuts)
    return dict(
        m,
        contact=int(np.flatnonzero(d["J"] != 0)[0]) + 90,
        clip=len(frames("clip")),
        clip_first=min(frames("clip"), default=None),
        first_cut=min(since, default=None),
        not_joint=inbetween,
        first_foot=min(frames("foot"), default=None),
        feet=len(frames("foot")),
        roof=float(front[-1, 2]),
        min_roof=float(front[:, 2].min()),
        eaves=len(frames("eave")),
        seams=len(frames("seam")),
        one_end=int(pre[-1].sum()),
        free=int((intact[-1] == 2).sum()),
        hinge_frames=longest,
        spin_p99=float(np.quantile(jitter, 0.99)),
        real_speed=float(vel.max()),
        orthogonality=float(orth),
        impulse_error=float(residual),
        midspan=float(point129),
        loft=detail(prefix, k["offset"]),
        sha256=sha(prefix + ".bin"),
    )


def run(dest, selected):
    root = Path("out", dest)
    root.mkdir(exist_ok=True, parents=True)
    env = dict(
        system=platform.platform(),
        compiler=sp.check_output(["clang++", "--version"], text=True).splitlines()[0],
        flags=["-O3", "-std=c++17"],
        files={f: sha(f) for f in FILES},
    )
    manifest = root / "environment.json"
    if manifest.exists() and env != load(manifest):
        sys.exit("Source/compiler changed; choose another --dir.")
    atomic(manifest, env)
    for name in ["rods", "bench"]:
        sp.run(
            ["clang++", *env["flags"], "-o", str(root / name), name + ".cpp"],
            check=True,
        )
    import json

    bench = list(
        map(json.loads, sp.check_output([str(root / "bench")], text=True).splitlines())
    )
    atomic(root / "bench.json", bench)
    start = time.monotonic()
    for tag in selected:
        k = params(tag)
        prefix = str(root / tag)
        ok = root / (tag + ".complete")
        if ok.exists():
            stamp = load(ok)
            if k != stamp["settings"] or any(
                sha(prefix + f) != v for f, v in stamp["sha"].items()
            ):
                raise SystemExit("Cache drift: " + tag)
        else:
            if any(Path(prefix + x).exists() for x in [".bin", ".csv", ".json"]):
                sys.exit("Incomplete existing trial: " + tag)
            cmd = [str(root / "rods"), prefix, *map(str, k.values())]
            result = json.loads(sp.check_output(cmd, text=True, timeout=140))
            atomic(prefix + ".json", result)
        record = validate(prefix, k)
        atomic(
            ok,
            dict(
                settings=k,
                sha={f: sha(prefix + f) for f in [".bin", ".csv", ".json"]},
                metrics=record,
            ),
        )
        print(
            tag,
            {
                key: (
                    round(record[key], 6)
                    if isinstance(record[key], float)
                    else record[key]
                )
                for key in [
                    "cuts",
                    "first_cut",
                    "speed",
                    "maxStretch",
                    "maxPen",
                    "residual",
                    "maxV",
                    "maxW",
                    "seconds",
                ]
            },
            flush=True,
        )
    print("elapsed", time.monotonic() - start)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--dir", default="trials")
    p.add_argument("cases", nargs="*", help=", ".join(TEST))
    a = p.parse_args()
    if not a.dir.isalnum() or any(j not in TEST for j in a.cases):
        p.error("Bad trial names")
    run(a.dir, a.cases or list(TEST))
