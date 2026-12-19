"""One joined I-section sweep per material piece, not boxes per segment.
Coordinates are (world x,y,z); local (r,s,t) is right handed, with t the tangent.
No Blender API, so director continuity and cut topology can be regression tested.
"""

import numpy as np
from functools import lru_cache


def unit(a):
    x = np.linalg.norm(a, axis=-1, keepdims=True)
    if np.min(x) < 1.0e-7:
        raise ValueError("Ill-conditioned rod: director or tangent has vanished")
    return a / x


def dot(a, b):
    return np.sum(a * b, axis=-1, keepdims=True)


def transport(r, t, d):
    k = np.cross(t, d)
    return r + np.cross(k, r) + np.cross(k, np.cross(k, r)) / (1.0 + dot(t, d))


def section_data(samples, n):
    m = 94 * n
    a = samples[:m].astype(np.float64)

    def start(index):
        return np.where(index < 54 * n, index % (6 * n) == 0, (index - 54 * n) % n == 0)

    first = start(np.arange(m)) | (a[:, 10] > 0)
    last = np.r_[first[1:], True]
    lo = a[:, :3].copy()
    hi = a[:, 3:6].copy()
    center = (lo + hi) * 0.5
    t = unit(hi - lo)
    r = unit(a[:, 6:9] - t * dot(t, a[:, 6:9]))
    lt = t.copy()
    ht = t.copy()
    lr = r.copy()
    hr = r.copy()
    # Angular midpoint in a common, transported frame. No interpolation
    # across a severed cross section or between different members.
    L = t[~last]
    R = t[~first]
    T = unit(L + R)
    bisector = unit(transport(r[~last], L, T) + transport(r[~first], R, T))
    lt[~first] = ht[~last] = T
    lr[~first] = hr[~last] = bisector
    if np.max(abs(lo[~first] - hi[~last])) > 2.0e-5:
        raise ValueError("Missing cut flags")
    axis = np.stack([lt, t, ht], axis=1)
    u = np.stack([lr, r, hr], axis=1)
    v = np.cross(axis, u)
    xyz = np.stack([lo, center, hi], axis=1)
    return xyz, u, v, axis, first, last


@lru_cache(None)
def outline(rx, ry, tf, tw):
    # 2.8 mm dressed outer arrises, thicker return at the root of the web.
    c = 0.0028
    w = tw * 0.5
    half = [
        (-rx + c, -ry),
        (rx - c, -ry),
        (rx, -ry + c),
        (rx, -ry + tf - c),
        (rx - c, -ry + tf),
        (w + 0.005, -ry + tf),
        (w, -ry + tf + 0.005),
        (w, ry - tf - 0.005),
        (w + 0.005, ry - tf),
        (rx - c, ry - tf),
    ]
    return np.array(half + [(-x, -y) for x, y in half])


@lru_cache(None)
def profiles(n):
    columns = outline(0.115, 0.1585, 0.016, 0.009)
    girders = outline(0.0685, 0.085, 0.0096, 0.0074)
    profile = np.repeat([columns, girders], [54 * n, 40 * n], axis=0)
    return profile[:, None, :, 0, None], profile[:, None, :, 1, None]


@lru_cache(None)
def topo(n):
    L = 94 * n
    k = 20
    i = np.arange(L * 3 * k, dtype=np.int32).reshape(L, 3, k)
    face = np.stack(
        [
            i[:, :2],
            np.roll(i[:, :2], -1, axis=2),
            np.roll(i[:, 1:], -1, axis=2),
            i[:, 1:],
        ],
        axis=-1,
    )
    mat = np.zeros((L, 2, k), dtype=np.int32)
    mat[:, :, 5:8] = 1
    mat[:, :, 15:18] = 1
    mat[:, :, [1, 3, 11, 13]] = 2
    mat[54 * n :, :, 0] = 4
    mat[54 * n :, :, 10] = 4
    return i, face, mat


def sweep(a, n=10):
    pos, r, s, t, first, last = section_data(a, n)
    x, y = profiles(n)
    v = pos[:, :, None, :] + x * r[:, :, None, :] + y * s[:, :, None, :]
    I, F, M = topo(n)
    # Share ring *indices* too: the surface stays sealed even at grazing angles.
    idx = I.copy()
    idx[~first, 0] = idx[~last, 2]
    faces = idx.reshape(-1)[F].reshape(-1, 4)
    # Only the exposed torn lips are irregular. No decorative joint at every node.
    base = a[: len(pos), 10] > 0.5
    top = np.r_[base[1:], False]
    for mask, ring, sign in [(base, 0, 1), (top, 2, -1)]:
        k = np.where(mask)[0][:, None]
        j = np.arange(v.shape[2])[None, :]
        jag = (
            0.012
            + 0.009 * np.sin(0.39 * k + 3.1 * j)
            + 0.006 * np.cos(1.3 * k + 0.7 * j)
        )
        v[mask, ring] += sign * t[mask, ring, None, :] * jag[:, :, None]
    caps = np.concatenate([idx[first, 0, ::-1], idx[last, 2, :]])
    material = M.copy()
    material[a[: len(pos), 9] > 0.53, :, 5:8] = 5
    assigned = np.r_[
        material.ravel(), np.where(np.r_[base[first], top[last]], 3, 1)
    ].astype(np.int32)
    return v.reshape(-1, 3), faces, caps, assigned, (pos, r, s, t, first, last)


def smooth_sample(a, b, weight, n=10):
    # For subframe motion samples, keep the correct topology before each cut.
    if weight <= 0:
        return a
    if weight >= 1:
        return b
    c = a * (1.0 - weight) + b * weight
    c[:, 10] = a[:, 10]
    # Keep whole pre-event segments in the final fraction before a rupture.
    affected = np.flatnonzero(b[:, 10] != a[:, 10])
    for i in affected:
        c[i - 1, 3:6] = c[i, :3] = (c[i - 1, 3:6] + c[i, :3]) * 0.5
    axis = unit(c[:, 3:6] - c[:, :3])
    c[:, 6:9] = unit(c[:, 6:9] - axis * dot(axis, c[:, 6:9]))
    return c
