"""Integrity checks for the exact release cache and the moving mesh.
No image/video generation. No server, Blender, or GPU needed.
"""

from pathlib import Path
import math, csv, sys
import numpy as np
from experiments import TEST, params, validate
from kit import sha, load, atomic
from inspect_track import read
from sweep import sweep, section_data, outline, unit, transport, dot
from measure import loft


def rowrange(n):
    k = 0
    for m in [6 * n] * 9 + [n] * 40 + [round(6.8 * n / 3)] * 7 + [1] * 24:
        yield k, k + m
        k += m


def director_singularities(a, n):
    t = unit(a[:, :, 3:6].astype("d") - a[:, :, :3])
    old = unit(a[:-1, :, 6:9].astype("d"))
    new = unit(a[1:, :, 6:9].astype("d"))
    rv = transport(old, t[:-1], t[1:])
    theta = np.arctan2(dot(np.cross(rv, new), t[1:]), dot(rv, new))
    bend = np.arccos(np.clip(dot(t[:-1], t[1:]), -1, 1))
    return dict(
        max_roll_per_output_frame=float(np.max(np.abs(theta))),
        max_roll_column=float(np.max(np.abs(theta[:, : 54 * n]))),
        max_tangent_change=float(bend.max()),
        rolls_over_90=int((abs(theta) > np.pi / 2).sum()),
        roll_p99=float(np.quantile(np.abs(theta), 0.99)),
    )


def audit(name):
    prefix = "out/trials/" + name
    seal = load(prefix + ".complete")
    data, meta = read(prefix)
    for f, hash0 in seal["sha"].items():
        if sha(prefix + f) != hash0:
            raise ValueError("Trial checksum mismatch")
    k = seal["settings"]
    n = k["div"]
    metrics = validate(prefix, k)
    a = data["a"]
    stats = director_singularities(a, n)
    # This additional independent audit evaluates all rendered contour vertices
    # at every end and midpoint, including the damaged sections and ragged lips.
    min_floor = 0
    deepest = 0
    inside = 0
    worst = 0
    verts = 0
    clearance = 999
    near = 0
    manual = []
    for f, frame in enumerate(a):
        v, faces, caps, materials, (pos, r, s, t, first, last) = sweep(frame, n)
        if not np.all(np.isfinite(v)):
            raise ValueError("Non-finite mesh")
        # Some duplicate verts are intentionally unused after ring welding.
        # The connectivity is checked here once for every change in topology.
        if f == 0 or not np.array_equal(a[f, :, 10], a[f - 1, :, 10]):
            assert first.sum() == last.sum() == 49 + frame[:, 10].sum()
            assert np.allclose(pos[~first, 0], pos[~last, 2], atol=1.0e-6)
            assert np.allclose(r[~first, 0], r[~last, 2], atol=1.0e-6)
            assert len(materials) == len(faces) + len(caps)
            gluing = []
            for fs in [faces, caps]:
                gluing.append(
                    np.stack([fs, np.roll(fs, -1, axis=-1)], axis=-1).reshape(-1, 2)
                )
            edges = np.concatenate(gluing)
            base = np.int64(len(v) + 1)
            back = np.sort(edges[:, 0] * base + edges[:, 1])
            fwd = np.sort(edges[:, 1] * base + edges[:, 0])
            assert (back == fwd).all() and (
                np.diff(fwd) > 0
            ).all(), "Open boundary or doubled edge in I sweep"
            manual.append([90 + f, int(len(caps))])
        min_floor = min(min_floor, float(v[:, 2].min()))
        dist = loft(v, data["y"][f], k["offset"])
        valid = data["y"][f] - v[:, 1] >= 0.01
        verts += len(v)
        if (dist > 0).any():
            inside += int((dist > 0).sum())
            if dist.max() > deepest:
                worst = f + 90
                deepest = float(dist.max())
        if valid.any():
            clearance = min(clearance, -float(dist[valid].max()))
        near += int(((dist > -0.02) & valid).sum())
    stats.update(
        worst_frame=worst,
        mesh_intrusion=deepest,
        inside=inside,
        vertex_checks=verts,
        min_floor=min_floor,
        topology=manual,
        clearance=clearance,
        close=near,
    )
    # Equal-distance event times and lack of topology healing are in verify().
    if name == "hero":
        assert (
            stats["mesh_intrusion"] < 0.025
            and -min_floor < 0.025
            and stats["max_roll_per_output_frame"] < 3.0
        )
        assert (
            metrics["cuts"] >= 1
            and metrics["not_joint"] >= 1
            and metrics["one_end"] >= 1
        )
        assert (
            metrics["maxStretch"] < 0.003
            and metrics["maxPen"] < 0.01
            and metrics["residual"] < 0.02
        )
    atomic(prefix + ".surface.json", stats)
    print(name, stats)


if __name__ == "__main__":
    for t in sys.argv[1:] or ["hero", "intact"]:
        audit(t)
