"""Small common routines shared by the submission, render and verification processes."""

import hashlib
import json
import os
from pathlib import Path
import struct
import time
import zlib


def sha(path):
    d = hashlib.sha256()
    with Path(path).open("rb") as f:
        for chunk in iter(lambda: f.read(1048576), b""):
            d.update(chunk)
    return d.hexdigest()


def atomic(path, info):
    path = Path(path)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(info, ensure_ascii=True, indent=2), encoding="utf8")
    for j in range(10):
        try:
            os.replace(tmp, path)
            return
        except PermissionError:
            if j == 9:
                raise
            time.sleep(0.15)


def load(path):
    return json.loads(Path(path).read_text(encoding="utf8"))


def valid(path, w, h, strict=False):
    """Check size, container and end marker. On restart also verify every PNG chunk CRC."""
    try:
        with Path(path).open("rb") as f:
            head = f.read(24)
            if head[:8] != b"\x89PNG\r\n\x1a\n" or head[16:24] != struct.pack(
                ">II", w, h
            ):
                return False
            f.seek(-12, 2)
            if f.read() != b"\x00\x00\x00\x00IEND\xaeB\x60\x82":
                return False
            if strict:
                f.seek(8)
                while True:
                    n = struct.unpack(">I", f.read(4))[0]
                    if n > 2**27:
                        return False
                    chunk = f.read(n + 4)
                    crc = struct.unpack(">I", f.read(4))[0]
                    if zlib.crc32(chunk) != crc:
                        return False
                    if chunk[:4] == b"IEND":
                        return True
            return True
    except (OSError, struct.error):
        return False


def verify_payload():
    plan = load("manifest.json")
    for name, val in plan["files"].items():
        if sha(name) != val:
            raise ValueError("Mismatched job payload: " + name)
    return plan
