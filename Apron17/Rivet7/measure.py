"""Independent checks from the stored segment samples; no solver imports."""

from pathlib import Path
import numpy as np
from inspect_track import read
import sys


def stations():
    return np.array(
        [
            [0, 0.025, 5.84, 5.91],
            [0.18, 0.85, 5.13, 6.54],
            [0.65, 1.54, 4.56, 7.05],
            [1.45, 2.18, 3.99, 7.48],
            [2.6, 2.68, 3.46, 7.92],
            [3.5, 2.95, 3.14, 8.65],
            [4.7, 3.14, 2.9, 9.65],
            [6, 3.23, 2.77, 10.13],
            [7.6, 3.25, 2.75, 10.34],
            [11, 3.25, 2.75, 10.32],
            [13, 3.25, 2.75, 10.17],
            [16, 3.25, 2.75, 9.56],
            [18, 3.25, 2.75, 9.29],
            [21, 3.25, 2.75, 9.25],
            [40, 3.25, 2.75, 9.25],
            [44, 3.18, 2.98, 9.24],
        ]
    )


def loft(pts, y, xoff):
    x = pts[..., 0] - xoff
    u = y - pts[..., 1]
    z = pts[..., 2]
    s = stations()
    w, bot, top = [np.interp(u, s[:, 0], v) for v in s.T[1:]]
    center = np.interp(u, s[:, 0], np.where(s[:, 0] < 2, s[:, 2:4].mean(1), 6.0))
    h = np.where(z > center, top - center, center - bot)
    return np.minimum.reduce(
        [u, 44 - u, (1 - np.hypot(x / w, (z - center) / h)) * np.minimum(h, w)]
    )


def detail(name, off):
    r, m = read(name)
    a = r["a"]
    pts = a[..., :3]
    vec = a[..., 3:6] - pts
    n = round((a.shape[1] - 24) / (9 * 6 + 40 + 7 * (6.8 / 3)))
    nc = 54 * n
    nb = 94 * n
    r0 = a[..., 6:9]
    s = np.cross(vec, r0) / np.linalg.norm(vec, axis=2, keepdims=True)
    b = np.repeat([0.115, 0.0685, 1.49, 0.746], [nc, nb - nc, a.shape[1] - nb - 24, 24])
    h = np.repeat([0.1585, 0.085, 0.18, 0.055], [nc, nb - nc, a.shape[1] - nb - 24, 24])
    dist = 0
    for u, v in [(0, 0), (-1, -1), (-1, 1), (1, -1), (1, 1)]:
        q = pts + b[None, :, None] * r0 * u + h[None, :, None] * s * v
        dist = np.maximum(dist, loft(q, r["y"][:, None], off))
    out = {}
    for name, l, k in [("col", 0, nc), ("bar", nc, nb), ("roof", nb, -24)]:
        c = dist[:, l:k]
        out[name] = (
            round(float(c.max()), 3),
            int((c > 0).sum()),
            int((c > 0.1).sum()),
            int(c.max(1).argmax() + 90),
        )
    return out


if __name__ == "__main__":
    print(detail(sys.argv[1], float(sys.argv[2])))
