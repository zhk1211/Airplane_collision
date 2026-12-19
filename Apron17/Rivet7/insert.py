"""Local planning of either a high-speed lens test or one 8 s take; no render."""
import argparse
from pathlib import Path

from configure import configure, sequence
from dispatch import build
from kit import load, sha
from macro import OPTICS

INDICES = (0, 29, 58, 75, 112, 135, 146, 183, 233)


def prepare(tag, lens, width, spp, iris, exposure):
    stills = lens == "proof"
    if stills:
        shots = [["c05", key, [90+i for i in INDICES]] for key in OPTICS]
    else:
        shots = sequence(lens, 1, "c05")
    meta = load("evidence/chrono_surface.json")
    if meta["sha256"] != sha("out/trials/c05.bin"):
        raise ValueError("Run check_insert.py on this track")
    configure(tag, shots, width, spp, 30, not stills, True, False, exposure,
              shutter=.34, skin=True, iris=iris, chronograph=True)
    print("Local seal only. C090 = physical tick 320; increment = 8 ticks.")
    build(tag)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("tag")
    p.add_argument("lens", choices=["proof",*OPTICS])
    p.add_argument("--iris", type=float, default=3.2)
    p.add_argument("--exposure", type=float, default=-1.55)
    p.add_argument("--width", type=int, default=1920)
    p.add_argument("--samples", type=int, default=24)
    a = p.parse_args()
    if a.iris <= 0:
        p.error("Use a positive aperture")
    prepare(a.tag,a.lens,a.width,a.samples,a.iris,a.exposure)
