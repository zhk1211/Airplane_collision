"""Generate an immutable shot manifest from completed numerical trials."""

import argparse, os, re
from pathlib import Path
from kit import load, atomic
from dispatch import ident, needed, check_format


def configure(
    tag, shots, w, samples, fps, audio, effects, shake=False, exposure=-1.32, **extra
):
    caches = {}
    for name, angle, frames in shots:
        d = load(Path("out/trials", ident(name) + ".complete"))
        caches[name] = dict(
            cache=name, offset=d["settings"]["offset"], sha256=d["sha"][".bin"]
        )
    plan = dict(
        tracks=caches,
        width=w,
        samples=samples,
        fps=fps,
        audio=audio,
        effects=effects,
        vibration=shake,
        exposure=exposure,
        shots=shots,
        **extra
    )
    check_format(plan)
    if plan.get("glass"):
        plan["reserve_mib"]=max(needed(dict(plan,reserve_mib=0))+1536,plan.get("reserve_mib",0))
    path = Path("jobs", ident(tag) + ".json")
    if path.exists():
        if load(path) != plan:
            raise ValueError("Job label already used")
    else:
        path.parent.mkdir(exist_ok=True)
        atomic(path, plan)
    return path


def sequence(order="E", step=1, cache="hero"):
    # E90 T110 G180, or a single letter for the full-length shot.
    start = 90
    shots = []
    for part in reversed(order.split()):
        end = shots[-1][2]["range"][0] if shots else 330
        token=re.fullmatch(r"([A-Z]{1,3})([0-9]{2,3})?",part)
        if not token:
            raise ValueError("Expect camera letters then optional start frame")
        start = int(token[2]) if token[2] else 90
        if start >= end or (start - 90) % step:
            raise ValueError("Out of order, or cut between output frames")
        shots.append([cache, token[1], dict(range=[start, end, step])])
    if start != 90:
        raise ValueError("Must start at 90")
    return shots[::-1]


if __name__ == "__main__":
    os.chdir(Path(__file__).resolve().parent)
    args = argparse.ArgumentParser(description=__doc__)
    args.add_argument("tag")
    args.add_argument("--angles", default="E", help='e.g. "T90 E135 G207 U245 R279"')
    args.add_argument("--track", default="hero")
    args.add_argument("--width", type=int, default=1920)
    args.add_argument("--samples", type=int, default=24)
    args.add_argument("--fps", type=int, choices=[30], default=30)
    args.add_argument("--exposure", type=float, default=-1.32)
    args.add_argument("--shutter", type=float, default=0.38)
    args.add_argument(
        "--clean", action="store_true", help="No wear, chips or abrasion glints"
    )
    args.add_argument("--vibration", action="store_true")
    args.add_argument("--dust", type=float, default=0.0, help="Impact dust extinction multiplier (0 disables)")
    args.add_argument("--skin",action="store_true",help="Enable single-pass skin response for the measured hero track")
    args.add_argument("--iris",type=float,default=0.,help="Optical f-number; 0 disables optical blur")
    args.add_argument("--glass",action="store_true",help="Use the matched, frozen infill")
    a = args.parse_args()
    if a.glass and (not a.skin or a.fps!=30):args.error('Use --skin --fps 30 with --glass')
    if a.dust<0 or (a.clean and a.dust):
        args.error("Dust requires --dust >=0 and secondary effects enabled")
    if a.skin and (a.track not in ("hero","precision") or a.clean):
        args.error("Use hero or precision, and remove --clean")
    if a.track=="precision" and a.skin and a.fps!=30:
        args.error("The precision shutter brackets are calculated for 30 fps")
    if a.iris<0:
        args.error("Provide a positive f-number or 0 to disable optical blur")
    print(
        configure(
            a.tag,
            sequence(a.angles, 30 // a.fps, a.track),
            a.width,
            a.samples,
            a.fps,
            True,
            not a.clean,
            a.vibration,
            a.exposure,
            shutter=a.shutter,
            **({"glass":"glass_"+a.track} if a.glass else {}),
            **({"dust": a.dust} if a.dust else {}),
            **({"skin":True} if a.skin else {}),
            **({"fine_shutter":True} if a.skin and a.track=="precision" else {}),
            **({"iris":a.iris} if a.iris else {}),
        )
    )
