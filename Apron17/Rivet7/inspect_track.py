from pathlib import Path
import numpy as np, json, sys, csv


def read(name):
    meta = json.loads(Path(name + ".json").read_text())
    dtype = [
        ("y", "<f8"),
        ("v", "<f8"),
        ("J", "<f8"),
        ("a", "<f4", (meta["segments"], 13)),
        ("joins", "u1", (96,)),
    ]
    raw = np.fromfile(name + ".bin", dtype=dtype)
    return raw, meta


def inspect(name):
    raw, meta = read(name)
    n = round((meta["segments"] - 24) / (9 * 6 + 40 + 7 * (6.8 / 3)))
    nc = 6 * n
    ne = 9 * nc
    a = raw["a"]
    x = a[:, :, :3]
    t = a[:, :, 3:6] - x
    t = t / np.linalg.norm(t, axis=2, keepdims=True)
    s = a[:, :, 6:9]
    print(
        "orthogonality",
        abs((s * t).sum(2)).max(),
        "max clip endpoints",
        raw["joins"][-1, :80].sum(),
    )
    for i in [0, 5, 6, 7, 9, 12, 15, 20, 30, 40, 55, 70, 100, 130, 165, 216, 239]:
        c = x[i, :ne].reshape(9, nc, 3)
        print(
            "%3d  %.2f  %.2f" % (90 + i, raw["y"][i], raw["v"][i]),
            "max y",
            c[:, :, 1].max(1).round(2),
            "peak damage %.3f" % a[i, :, 9].max(),
            "roof Z",
            x[i, ne + 40 * n : -24 : round(n * 6.8 / 3), 2].round(1),
        )
    om = np.abs(a[:, :, 11])
    print(
        "peak spin",
        om.max(),
        np.unravel_index(om.argmax(), om.shape),
        " >10:",
        (om > 10).mean(),
    )
    vel = np.linalg.norm(np.diff(x, axis=0), axis=-1) * 75
    print(
        "peak avg vel",
        vel.max(),
        np.unravel_index(vel.argmax(), vel.shape),
        " >15:",
        (vel > 15).mean(),
    )
    print("envelope", x[:, :ne].min((0, 1)), x[:, :ne].max((0, 1)))


if __name__ == "__main__":
    inspect(sys.argv[1])
