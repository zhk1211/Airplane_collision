"""Camera composition analytics only: angular framing and sightlines to logged events."""

from pathlib import Path
import numpy as np
from inspect_track import read
from measure import loft
import csv, math
from angles import find_camera


def project(v, X, f, y):
    p, t, l = find_camera(v, f, y)
    z = np.array(t) - p
    z = z / np.linalg.norm(z)
    r = np.cross(z, [0.0, 0.0, 1.0])
    r = r / np.linalg.norm(r)
    u = np.cross(r, z)
    q = X - p
    # Keep this short dot product independent of a particular BLAS backend.
    d = np.sum(q*z,axis=-1)
    if not np.isfinite(q).all() or np.any(abs(d)<1.e-10):
        raise ValueError('Undefined camera-plane projection')
    return np.stack(
        (0.5 + np.sum(q*r,axis=-1) / d * (l / 36), 0.5 - np.sum(q*u,axis=-1) / d * (l / 20.25), d), -1
    )


def line_of_sight(v, X, f, y, offset):
    eye = np.array(find_camera(v, f, y)[0])
    pts = eye + (X[..., None, :] - eye) * np.linspace(0.025, 0.983, 56)[:, None]
    return np.max(loft(pts, y, offset), axis=-1) < 0.01


def field(U):
    return (
        (U[..., 0] > 0.05)
        & (U[..., 0] < 0.95)
        & (U[..., 1] > 0.075)
        & (U[..., 1] < 0.925)
        & (U[..., 2] > 1.0)
    )


def assess(track="out/trials/hero", offset=0.44):
    data, _ = read(track)
    rows = list(csv.DictReader(open(track + ".csv")))
    cols = {}
    for e in rows:
        f = int(e["frame"])
        xyz = np.array([float(e[c]) for c in "xyz"])
        kind = e["kind"]
        if kind in ("clip", "section", "eave", "rear", "foot"):
            cols.setdefault((kind, f), []).append(xyz)
    print(
        "Camera ranks from blocking and projection facts. Does not test other steel occlusion."
    )
    print("Rank / hit groups visible / percent structure / normalized apparent size")
    for start, end in [
        (90, 125),
        (119, 151),
        (152, 232),
        (230, 269),
        (267, 329),
        (90, 329),
    ]:
        results = []
        for v in "ABCDEFGIJKLMNPQRSTUWXH":
            count = total = 0
            points = []
            sizes = []
            for (kind, f), XYZ in cols.items():
                if f < start or f > end:
                    continue
                xyz = np.array(XYZ)
                y = data["y"][f - 90]
                w = {"section": 5, "rear": 3.0, "foot": 1, "eave": 1, "clip": 0.36}[
                    kind
                ]
                U = project(v, xyz, f, y)
                visible = field(U) & line_of_sight(v, xyz, f, y, offset)
                count += visible.sum() * w
                total += len(xyz) * w
                if visible.any():
                    sizes.append(
                        find_camera(v, f, y)[2]
                        * 0.266
                        / (36 * U[visible, 2]).mean()
                        * 1920
                    )
            for f in range(start, end + 1, 12):
                xyz = data["a"][f - 90, :540:3, :3]
                y = data["y"][f - 90]
                points.append(
                    np.mean(
                        field(project(v, xyz, f, y))
                        & line_of_sight(v, xyz, f, y, offset)
                    )
                )
            size = sum(sizes) / max(1, len(sizes))
            score = (0.74 * count / total + 0.26 * np.mean(points)) * min(
                1.0, (size / 18) ** 0.72
            )
            results.append(
                (
                    round(score, 3),
                    v,
                    round(count / total, 3),
                    round(np.mean(points), 3),
                    round(size, 1),
                )
            )
        print((start, end), sorted(results, reverse=True)[:5])
    for (kind, f), XYZ in cols.items():
        if kind != "section":
            continue
        X = np.array(XYZ)
        y = data["y"][f - 90]
        score = []
        for v in "ABCDEFGIJKLMNPQRSTUWXH":
            U = project(v, X, f, y)
            if (field(U) & line_of_sight(v, X, f, y, offset)).any():
                x, z, d = U[0]
                score.append(
                    (
                        round(
                            (find_camera(v, f, y)[2] / d)
                            * (1.0 - 1.1 * (abs(x - 0.5) + abs(z - 0.5))),
                            3,
                        ),
                        v,
                        round(float(x), 2),
                        round(float(z), 2),
                    )
                )
        print(f, [(b, c, d) for _, b, c, d in sorted(score, reverse=True)[:4]])


if __name__ == "__main__":
    assess()
