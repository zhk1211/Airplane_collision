"""Recover the first fracture with 300 actual states per physical second.

No renderer. This exact short replay is accepted only if F090–151 reproduce
the sealed parent byte for byte. The exported ledger and events use a new
clock (image C090 starts at parent F094). Never relabel them as parent frames.
"""
from pathlib import Path
import csv
import os
import subprocess as sp
import tempfile

import numpy as np

from kit import atomic, load, sha
from inspect_track import read

os.chdir(Path(__file__).resolve().parent)
ROOT = Path("out/trials")
STEM = ROOT / "c05"
CLOCK = dict(first_tick=320, steps=8, hz=2400, frames=240)
START = CLOCK["first_tick"]
LAST = START + CLOCK["steps"] * (CLOCK["frames"] - 1)
EXTENSIONS = (".bin", ".csv", ".json", ".loads", ".probe")
SEAL = STEM.with_suffix(".complete")


def verify_parent():
    stamp = load(ROOT / "hero.complete")
    for ext, value in stamp["sha"].items():
        if sha(ROOT / ("hero" + ext)) != value:
            raise ValueError("Parent motion changed")
    code = load(ROOT / "environment.json")["files"]
    code["chronograph.cpp"] = sha("chronograph.cpp")
    if any(sha(n) != d for n, d in code.items()):
        raise ValueError("Wrong solver source")
    loads = load("evidence/pressure.json")
    if (loads["track_hash"] != stamp["sha"][".bin"]
            or loads["sha256"] != sha(ROOT / "hero.loads")):
        raise ValueError("Wrong contact ledger")
    return dict(code=code, parent=stamp["sha"], settings=stamp["settings"],
                parent_loads=loads["sha256"], clock=CLOCK)


def remap(tmp):
    # Tick t records the state *after* the t-th substep. Events in the
    # parent CSV are stamped at the beginning of their triggering substep.
    with (ROOT / "hero.csv").open() as src:
        events = list(csv.DictReader(src))
    header = list(events[0])
    with tmp.with_suffix(".csv").open("w", newline="") as fp:
        out = csv.DictWriter(fp, fieldnames=header + ["parent_frame", "tick"])
        out.writeheader()
        for row in events:
            t = round(float(row["time"]) * CLOCK["hz"]) + 1
            if START < t <= LAST:
                out.writerow(dict(row, frame=91 + (t - START - 1) // 8,
                                  substep=(t - START - 1) % 8,
                                  parent_frame=row["frame"], tick=t))
    q = np.fromfile(ROOT / "hero.loads", dtype="<f8").reshape(-1, 14)
    tick = np.rint(q[:, 2] * CLOCK["hz"]).astype(int)
    keep = (tick > START) & (tick <= LAST)
    q = q[keep].copy()
    t = tick[keep] - START - 1
    q[:, 0] = 91 + t // 8
    q[:, 1] = t % 8
    q.tofile(tmp.with_suffix(".loads"))


def validate(stem):
    hero, _ = read("out/trials/hero")
    data, meta = read(str(stem))
    h = np.genfromtxt(stem.with_suffix(".probe"), delimiter=",", names=True)
    hits = np.fromfile(stem.with_suffix(".loads"), dtype="<f8").reshape(-1, 14)
    if (meta["chronograph"] != CLOCK or len(data) != CLOCK["frames"]
            or not np.all(np.isfinite(data["a"]))):
        raise ValueError("Malformed motion")
    assert np.array_equal(h["tick"], np.arange(START, LAST + 1))
    assert np.max(abs(h["time_s"] - h["tick"] / CLOCK["hz"])) < 1e-10
    # Shared samples have different impulse buckets, but the positions,
    # directors, velocities, damage, twist and all joint flags must match.
    shared = np.r_[4, 5, np.arange(6, 61)]
    ids = np.r_[0, 10, 20 + 4 * np.arange(55)]
    for name in ("y", "v", "a", "joins"):
        assert np.array_equal(hero[name][shared], data[name][ids]), name
    assert max(abs(np.cumsum(data["J"]) - 320000 * (data["v"][0] - data["v"]))) < 1e-5
    assert np.all(np.diff(data["joins"].astype(int), axis=0) >= 0)
    J = np.bincount(hits[:, 0].astype(int) - 90, hits[:, 8]*hits[:, 10]+hits[:, 12],
                    minlength=240)
    ledger_err = float(np.max(abs(J - data["J"])))
    assert ledger_err < 1e-6
    s = h[::8]
    assert np.allclose(s["D"], data["a"][:, 259, 9], atol=5e-8, rtol=0)
    assert np.array_equal(s["cut"], data["a"][:, 259, 10])
    assert np.array_equal(s["clip42_detached"], data["joins"][:, 42])
    delta = data["a"][:, 259, :3] - data["a"][:, 258, 3:6]
    assert np.max(abs(s["gap_m"] - np.linalg.norm(delta, axis=1))) < 1e-6
    assert np.all(np.diff(h["D"]) >= 0)
    assert np.max(abs(h["D"] - np.minimum(1., h["plastic_opening_m"] / .085))) < 1e-8
    release = int(np.flatnonzero(h["clip42_detached"])[0])
    fracture = int(np.flatnonzero(h["cut"])[0])
    onset = int(np.flatnonzero(h["D"] > 0)[0])
    assert release < fracture
    assert h["clip42_host_damage"][release] == 0
    assert h["gap_m"][:fracture+1].max() == 0
    assert np.max(abs(h["clip42_force_N"][release+1:])) == 0.
    for field in ("moment_x_Nm", "moment_y_Nm", "twist_rad"):
        assert np.max(abs(h[field][fracture+1:])) == 0.
    assert h["clip42_gap_m"][release] > .009 + 96500 * 6e-8
    assert np.max(h["clip42_force_N"]) < 96500.001
    assert np.max(h["plastic_opening_m"][:fracture]) < .085
    assert h["plastic_opening_m"][fracture] >= .085
    assert np.min(np.diff(h["plastic_opening_m"])) >= 0.
    with stem.with_suffix(".csv").open() as fp:
        events = list(csv.DictReader(fp))
    def event(kind, index, n):
        row, = [r for r in events if r["kind"] == kind and int(r["index"]) == index]
        assert int(row["tick"]) == START + n
        assert int(row["frame"]) == 90 + (n+7)//8
        return dict(tick=START+n, time_s=float(h["time_s"][n]),
                    slot=(n+7)//8, screen_s=(n+7)//8/30,
                    parent_frame=int(row["parent_frame"]))
    return dict(shared_frames=len(shared), events=len(events), impulse_error_Ns=ledger_err,
                contact_samples=len(hits), load_onset_tick=round(hits[0, 2]*CLOCK["hz"]),
                damage_onset_tick=START+onset, clip42=event("clip",42,release),
                fracture=event("section",259,fracture),
                interval_ms=1000*(fracture-release)/2400,
                clip42_peak_kN=h["clip42_force_N"][release] / 1000,
                clip42_gap_at_release_mm=1000*h["clip42_gap_m"][release],
                clip42_host_damage=h["clip42_host_damage"][release],
                D_at_release=h["D"][release],
                opening_at_break_mm=1000*h["plastic_opening_m"][fracture],
                gap_20ms_m=h["gap_m"][fracture+48],
                initial_height_m=float(hero["a"][0,259,2]),
                mount_height_m=float(hero["a"][0,264,2]))


def run():
    expected = verify_parent()
    if not SEAL.is_file():
        if any(STEM.with_suffix(e).exists() for e in EXTENSIONS):
            raise FileExistsError("Partial chronograph; inspect manually")
        with tempfile.TemporaryDirectory(dir=ROOT) as scratch:
            tmp = Path(scratch) / "chrono"
            sp.run(["clang++", "-O3", "-std=c++17", "chronograph.cpp",
                    "-o", str(tmp)], check=True)
            sp.run([str(tmp), str(tmp)], check=True, timeout=60)
            base = (ROOT / "hero.bin").read_bytes()
            if base[:len(base)//240*62] != tmp.with_suffix(".parent").read_bytes():
                raise ValueError("Parent replay diverged")
            rows = (ROOT / "hero.csv").read_bytes().splitlines(keepends=True)
            prefix = rows[0] + b"".join(r for r in rows[1:] if int(r.split(b",")[0]) <= 151)
            if prefix != tmp.with_suffix(".events").read_bytes():
                raise ValueError("Parent event history diverged")
            atomic(tmp.with_suffix(".json"), dict(segments=1125, chronograph=CLOCK))
            remap(tmp)
            validate(tmp)
            for e in EXTENSIONS:
                tmp.with_suffix(e).rename(STEM.with_suffix(e))
            atomic(SEAL, dict(expected, checked_parent_frames=62,
                              sha={e:sha(STEM.with_suffix(e)) for e in EXTENSIONS}))
    stamp = load(SEAL)
    if (any(stamp[key] != value for key, value in expected.items())
            or set(stamp["sha"]) != set(EXTENSIONS)
            or any(sha(STEM.with_suffix(e)) != stamp["sha"][e] for e in EXTENSIONS)):
        raise ValueError("Invalid high-speed cache")
    metrics = validate(STEM)
    atomic("evidence/chrono.json", dict(stamp, metrics=metrics))
    Path("evidence/chrono.csv").write_bytes(STEM.with_suffix(".probe").read_bytes())
    print(metrics)


if __name__ == "__main__":
    run()
