"""Wrapper delegating to the coupled Stage A + Stage B replay exporter."""

from __future__ import annotations

import sys
from pathlib import Path

if __package__ is None or __package__ == "":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from phase2_mpm.export_coupled_crash_replay import export_coupled_replays


def export_replay(arch: str = "auto") -> Path:
    _, glass_path = export_coupled_replays(arch=arch)
    return glass_path


if __name__ == "__main__":
    export_replay()
