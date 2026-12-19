"""Identically framed tests for selecting the final pixel/sample budget.
Only builds immutable *local* manifests here. No connection, render, or start.
"""
from configure import configure
from dispatch import build,stage,load
from kit import sha
import argparse

CUES={"VA":[98],"TB":[122,130],"BA":[191],"UC":[246,271],"RD":[312]}
PROFILES={"q1080a":(1920,24),"q1080b":(1920,56),"q1440":(2560,56)}
def make(tag):
    w,s=PROFILES[tag]
    shots=[["hero",v,frames] for v,frames in CUES.items()]
    configure(tag,shots,w,s,30,False,True,True,-1.49,shutter=.345,dust=.2,skin=True,iris=2.8)
    build(tag)
if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("tag",choices=tuple(PROFILES))
    make(parser.parse_args().tag)
