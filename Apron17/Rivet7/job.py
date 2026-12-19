"""Run once, non-interactive, from an isolated Windows scheduled task."""

from pathlib import Path
import os, subprocess as sp, sys, time, traceback

os.chdir(Path(__file__).resolve().parent)
from kit import sha, load, atomic, verify_payload
from policy import approved, admit, FIELDS

start = time.monotonic()
sig = sha("manifest.json")


def status(stage, **extra):
    atomic(
        "status.json",
        dict(
            stage=stage,
            signature=sig,
            elapsed=round(time.monotonic() - start, 3),
            **extra
        ),
    )


def run(*args):
    with open("job.log", "ab") as log:
        sp.run(
            args,
            stdout=log,
            stderr=sp.STDOUT,
            check=True,
            stdin=sp.DEVNULL,
            creationflags=sp.CREATE_NO_WINDOW | sp.BELOW_NORMAL_PRIORITY_CLASS,
        )


def idle(reserve):
    vals = sp.check_output(
        [
            "nvidia-smi",
            "--query-gpu=" + FIELDS,
            "--format=csv,noheader,nounits",
        ],
        text=True,
        creationflags=sp.CREATE_NO_WINDOW,
    )
    ok, reason = admit(vals, reserve, ".cool")
    if not ok:
        status("held", gpu=vals, reason=reason)
        raise SystemExit(4)


def main():
    import ctypes

    # Process-local error mode, inherited by children. Never show an interactive
    # system-error prompt or try to attach to the owner's terminal.
    ctypes.windll.kernel32.SetErrorMode(0x0001 | 0x0002 | 0x8000)
    conf = verify_payload()
    reserve = approved(conf)
    if Path.cwd().name != conf["tag"]:
        raise ValueError("Wrong deployment folder")
    key = Path("version.txt")
    if key.exists() and key.read_text() != sig:
        raise ValueError("Incompatible cache")
    if not key.exists():
        key.write_text(sig)
    if Path("status.json").exists() and load("status.json")["stage"] == "complete":
        if load("status.json")["mp4"] == sha("movie.mp4"):
            return
        raise RuntimeError("Damaged finished movie: inspect before retry")
    if Path("movie.mp4").exists():
        raise RuntimeError("Check uncommitted movie before resubmitting")
    idle(reserve)
    # Make the task use the console python with redirected handles and no window.
    py = str(Path(sys.executable).with_name("python.exe"))
    if conf["audio"]:
        status("foley")
        run(py, "sound.py")
    if conf["audio"]:
        idle(reserve)
    status("rendering")
    blender = [
        "blender",
        "-b",
        "--factory-startup",
        "-t",
        "6",
        "--python-exit-code",
        "1",
        "-P",
    ]
    mark = time.monotonic()
    run(*blender, "render.py")
    duration = round(time.monotonic() - mark, 3)
    status("encoding", render_s=duration)
    run(*blender, "pack.py")
    path = Path("pending.mp4")
    if not path.exists() or path.stat().st_size < 2500:
        raise ValueError("Encoding produced no usable movie")
    path.replace("movie.mp4")
    status(
        "complete",
        render_s=duration,
        size=Path("movie.mp4").stat().st_size,
        mp4=sha("movie.mp4"),
        frames=len(conf["timeline"]),
    )


if __name__ == "__main__":
    try:
        main()
    except Exception:
        status("failed", error=traceback.format_exc())
        raise
