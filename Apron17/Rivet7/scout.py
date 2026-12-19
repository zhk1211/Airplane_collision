"""Select a matched set of shutter brackets for the precision optics proof.
Only seals files under jobs/ and out/deploy/. Does not contact the GPU machine.
"""
import argparse

from configure import configure
from dispatch import build
from kit import load, sha

GROUPS=(
    ("PA PB PC",(90,98,108,118)),
    ("PD PE",(113,126,134,142,150,157)),
    ("PF PG PH",(151,163,177,187,198,209)),
    ("PI PJ PK",(184,201,219,233)),
    ("PL PM",(224,242,249,262,275,289)),
    ("PN PO PP",(272,295,314,329)),
    ("PX",(99,135,166,185,222,244,267,293,323)),
)


def plan(tag):
    shots=[["precision",code,list(frames)] for choices,frames in GROUPS for code in choices.split()]
    if sha("out/trials/precision.bin")!=load("evidence/precision_surface.json")["track"]:
        raise ValueError("Recheck the surface")
    configure(tag,shots,1920,24,30,False,True,True,-1.49,
              shutter=.335,dust=.18,skin=True,iris=3.2,fine_shutter=True)
    build(tag)


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("tag")
    plan(p.parse_args().tag)
