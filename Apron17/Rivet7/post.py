"""Decode verified movies for review, compare existing takes, measure sound.
This only edits/composes completed MP4 files; never produces scene renders.
"""

from pathlib import Path
import os, sys, subprocess as sp, argparse, re
from kit import sha, load, atomic
from dispatch import stage, ident
from PIL import Image, ImageFont, ImageDraw, ImageOps, ImageStat
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / ".deps"))
import imageio_ffmpeg as ff

os.chdir(Path(__file__).resolve().parent)


def font(size):
    for p in [
        "/System/Library/Fonts/Supplemental/Arial Bold.ttf",
        "/System/Library/Fonts/Helvetica.ttc",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    ]:
        if Path(p).exists():
            return ImageFont.truetype(p, size)
    return ImageFont.load_default()


def source(tag):
    return Path("movies", "Rivet7-" + ident(tag) + ".mp4")


def frames(path):
    reader = ff.read_frames(str(path))
    meta = next(reader)
    for data in reader:
        yield Image.frombytes("RGB", meta["size"], data)
    reader.close()


def loud(path):
    out = sp.run(
        [
            ff.get_ffmpeg_exe(),
            "-hide_banner",
            "-i",
            str(path),
            "-filter:a",
            "ebur128=peak=true",
            "-f",
            "null",
            "-",
        ],
        capture_output=True,
        check=True,
        text=True,
    )
    s = out.stderr.split("Summary:")[-1]
    return dict(
        lufs=float(re.search(r"I:\s+(-?[0-9.]+) LUFS", s)[1]),
        peak=float(re.search(r"Peak:\s+(-?[0-9.]+) dBFS", s)[1]),
    )


def label(img, text, scale=1, accent=(249, 195, 104)):
    d = ImageDraw.Draw(img, "RGBA")
    f = font(round(scale * 15))
    box = d.textbbox((0, 0), text, font=f)
    d.rectangle((6, 6, box[2] + 20, box[3] + 16), fill=(6, 12, 17, 210))
    d.text((13, 9), text, font=f, fill=accent)


def review(tag, indices=None, w=448, cols=3, rows=4):
    cfg = load(stage(tag) / "manifest.json")
    src = source(tag)
    dest = Path("out/review", tag)
    dest.mkdir(exist_ok=True, parents=True)
    n = len(cfg["timeline"])
    if indices is None:
        indices = (
            list(range(n))
            if not cfg["audio"]
            else np.linspace(0, n - 1, cols * rows).round().astype(int).tolist()
        )
    h = round(w * 9 / 16)
    report = []
    count = 0
    prev = None
    for i, img in enumerate(frames(src)):
        k, view, f = cfg["timeline"][i]
        small = img.resize((192, 108), Image.Resampling.BOX)
        arr = np.array(small.convert("L")).astype("f")
        jump = 0 if prev is None else float(abs(arr - prev).mean())
        prev = arr
        report.append(
            dict(
                index=i,
                view=view,
                frame=f,
                luma=round(float(arr.mean()), 2),
                mid=round(float(np.median(arr)), 2),
                white=float((arr >= 249).mean()),
                black=float((arr <= 5).mean()),
                change=jump,
            )
        )
        if i not in indices:
            continue
        pos = count % (cols * rows)
        if pos == 0:
            sheet = Image.new(
                "RGB",
                (cols * w, min(rows, (len(indices) - count + cols - 1) // cols) * h),
                (13, 19, 23),
            )
        thumb = img.resize((w, h), Image.Resampling.LANCZOS)
        stamp = ("C" if cfg.get("chronograph") else "F") + f"{f:03d}"
        label(thumb, f"{view}   /   {stamp}    {k}", 0.89)
        sheet.paste(thumb, (pos % cols * w, pos // cols * h))
        count += 1
        if pos + 1 == cols * rows or count == len(indices):
            sheet.save(dest / f"sheet{(count-1)//(cols*rows)+1:02}.jpg", quality=94)
        if len(indices) <= 5:
            img.save(dest / f"still{i:03}.png")
    assert len(report) == n
    result = dict(
        n=n,
        sha256=sha(src),
        min_luma=min(r["luma"] for r in report),
        max_luma=max(r["luma"] for r in report),
        max_change=max(r["change"] for r in report),
        stalls=[r["frame"] for r in report[1:] if r["change"] < 0.01],
    )
    if cfg["audio"]:
        result.update(loud(src))
    atomic(dest / "check.json", dict(result=result, frames=report))
    print(tag, dest, result)


def compare(left, right, path, lname, rname, w=960, caption="", audio=True):
    path = Path(path)
    left = Path(left)
    right = Path(right)
    if path.exists():
        raise FileExistsError(path)
    tmp = path.with_suffix(".partial.mp4")
    h = 9 * w // 16

    def input_info(src):
        r = ff.read_frames(str(src))
        data = next(r)
        r.close()
        if abs(data["duration"] - 8) > 0.08:
            raise ValueError(src)
        return int(data["fps"])

    f1, f2 = input_info(left), input_info(right)
    fps = min(f1, f2)
    if max(f1, f2) % fps:
        raise ValueError("Different output grids")
    writer = ff.write_frames(
        str(tmp),
        (w * 2, h + 100),
        fps=fps,
        codec="libx264",
        pix_fmt_out="yuv420p",
        quality=8,
        macro_block_size=1,
        output_params=["-preset", "veryfast", "-movflags", "+faststart"],
        audio_path=str(right) if audio else None,
        audio_codec="copy" if audio else None,
    )
    writer.send(None)
    a = frames(left)
    b = frames(right)
    fg = (222, 232, 239)
    blue = (97, 220, 224)
    ochre = (246, 178, 82)
    title = font(24)
    counter = font(18)
    for i in range(fps * 8):
        ai = next(a)
        bi = next(b)
        for _ in range(f1 // fps - 1):
            next(a)
        for _ in range(f2 // fps - 1):
            next(b)
        sheet = Image.new("RGB", (w * 2, h + 100), (12, 20, 27))
        d = ImageDraw.Draw(sheet)
        for u, (text, picture, tint) in enumerate(
            [(lname, ai, ochre), (rname, bi, blue)]
        ):
            sheet.paste(picture.resize((w, h), Image.Resampling.LANCZOS), (u * w, 50))
            d.rectangle((u * w, 0, u * w + 9, 48), fill=tint)
            d.text((u * w + 25, 10), text, font=title, fill=fg)
        d.text((20, h + 64), caption, font=counter, fill=(147, 173, 187))
        d.text(
            (2 * w - 248, h + 64),
            f"F {90+i*30//fps:03d}     /    {i/fps:.2f} s",
            font=counter,
            fill=fg,
        )
        d.rectangle((0, h + 50, 2 * w * (i + 1) / (fps * 8), h + 53), fill=blue)
        writer.send(sheet.tobytes())
    writer.close()
    if sum(1 for _ in frames(tmp)) != fps * 8:
        raise ValueError("Short A/B")
    tmp.rename(path)
    print(path, sha(path))


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("tag")
    p.add_argument("indices", nargs="*", type=int)
    p.add_argument("--width", type=int, default=448)
    p.add_argument("--cols", type=int, default=3)
    p.add_argument("--rows", type=int, default=4)
    a = p.parse_args()
    review(a.tag, a.indices or None, a.width, a.cols, a.rows)
