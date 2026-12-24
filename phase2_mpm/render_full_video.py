"""Render the full 12-second 1280x720 30 FPS H.264 MP4 video of Oslo Freeport Hangar Crash
with Phase 2 Taichi CD-MPM + Voronoi glass fracture integrated into the Three.js WebGL2 scene.
"""

from __future__ import annotations

import os
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

from playwright.sync_api import sync_playwright

CHROME_EXE = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
FFMPEG_EXE = "/opt/homebrew/bin/ffmpeg"
NODE22_BIN = "/opt/homebrew/opt/node@22/bin"


def _wait_for_server(url: str, timeout_sec: float = 30.0) -> None:
    deadline = time.time() + timeout_sec
    while time.time() < deadline:
        try:
            with urllib.request.urlopen(url, timeout=1.5) as resp:
                if resp.status == 200:
                    return
        except Exception:
            time.sleep(0.35)
    raise RuntimeError(f"Vite server did not respond at {url} within {timeout_sec}s")


def render_videos(fps: int = 30, duration_sec: float = 12.0, width: int = 1280, height: int = 720) -> None:
    repo_root = Path(__file__).resolve().parents[1]
    renders_dir = repo_root / "renders"
    renders_dir.mkdir(parents=True, exist_ok=True)
    main_mp4 = renders_dir / "oslo_freeport_phase2_collapse_12s.mp4"
    standalone_mp4 = renders_dir / "phase2_cdmpm_glass_standalone.mp4"
    gif_src = repo_root / "phase2_mpm" / "outputs" / "glass_fracture" / "glass_shatter_preview.gif"

    total_frames = int(round(duration_sec * fps))
    env = os.environ.copy()
    if Path(NODE22_BIN).exists():
        env["PATH"] = f"{NODE22_BIN}:{env.get('PATH', '')}"

    vite_proc = subprocess.Popen(
        ["npm", "run", "dev", "--", "--port", "5173", "--host", "127.0.0.1", "--strictPort"],
        cwd=str(repo_root),
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
    )

    ffmpeg_proc: subprocess.Popen[bytes] | None = None
    try:
        _wait_for_server("http://127.0.0.1:5173/")
        print("[Render] Vite dev server ready at http://127.0.0.1:5173/")

        ffmpeg_cmd = [
            FFMPEG_EXE,
            "-y",
            "-f",
            "image2pipe",
            "-vcodec",
            "png",
            "-framerate",
            str(fps),
            "-i",
            "-",
            "-c:v",
            "libx264",
            "-pix_fmt",
            "yuv420p",
            "-crf",
            "17",
            "-preset",
            "medium",
            "-movflags",
            "+faststart",
            str(main_mp4),
        ]
        ffmpeg_proc = subprocess.Popen(
            ffmpeg_cmd,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )
        assert ffmpeg_proc.stdin is not None

        with sync_playwright() as p:
            browser = p.chromium.launch(
                executable_path=CHROME_EXE,
                headless=True,
                args=[
                    "--use-gl=angle",
                    "--use-angle=metal",
                    "--enable-webgl",
                    "--ignore-gpu-blocklist",
                ],
            )
            page = browser.new_page(viewport={"width": width, "height": height})
            page.on("pageerror", lambda err: print(f"[Browser PageError] {err}", file=sys.stderr))
            page.goto("http://127.0.0.1:5173/", wait_until="networkidle")

            ready = page.evaluate("() => window.__DEMO__.waitReady()")
            print(f"[Render] Phase 2 replays loaded in scene: {ready}")
            if not (isinstance(ready, dict) and ready.get("glass") and ready.get("collapse")):
                raise RuntimeError(f"Phase 2 replays failed to load in WebGL scene: {ready}")

            page.evaluate(f"() => window.__DEMO__.prepareOfflineRender({width}, {height})")
            canvas = page.locator("#canvas-container canvas")

            t0 = time.perf_counter()
            for frame_idx in range(total_frames):
                sim_t = page.evaluate(f"() => window.__DEMO__.renderOfflineFrame({frame_idx}, {fps})")
                png_bytes = canvas.screenshot(type="png")
                ffmpeg_proc.stdin.write(png_bytes)
                if frame_idx % 30 == 0 or frame_idx == total_frames - 1:
                    print(f"  rendered frame {frame_idx:03d}/{total_frames - 1} (t={sim_t:.2f}s)")

            browser.close()

        ffmpeg_proc.stdin.close()
        ffmpeg_proc.wait(timeout=60)
        err_bytes = ffmpeg_proc.stderr.read() if ffmpeg_proc.stderr else b""
        if ffmpeg_proc.returncode != 0:
            raise RuntimeError(f"ffmpeg failed ({ffmpeg_proc.returncode}): {err_bytes.decode(errors='ignore')}")
        elapsed = time.perf_counter() - t0
        print(f"[Render] Encoded {main_mp4} ({main_mp4.stat().st_size / 1048576:.2f} MB) in {elapsed:.1f}s")

        if gif_src.exists():
            subprocess.run(
                [
                    FFMPEG_EXE,
                    "-y",
                    "-i",
                    str(gif_src),
                    "-c:v",
                    "libx264",
                    "-pix_fmt",
                    "yuv420p",
                    "-crf",
                    "16",
                    "-movflags",
                    "+faststart",
                    "-vf",
                    "scale=trunc(iw/2)*2:trunc(ih/2)*2",
                    str(standalone_mp4),
                ],
                check=True,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
            )
            print(f"[Render] Converted standalone preview -> {standalone_mp4}")

    finally:
        if ffmpeg_proc is not None and ffmpeg_proc.poll() is None:
            ffmpeg_proc.terminate()
        if vite_proc.poll() is None:
            vite_proc.terminate()
            try:
                vite_proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                vite_proc.kill()


if __name__ == "__main__":
    render_videos()
