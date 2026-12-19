"""Blender 5.3 VSE, no separate encoder executable on the remote PC."""

import bpy as b, sys, os
from pathlib import Path

os.chdir(Path(__file__).resolve().parent)
sys.path.insert(0, str(Path.cwd()))
from kit import load, valid

conf = load("manifest.json")
W = conf["width"]
H = W * 9 // 16
frames = [
    Path("frames", f"frame_{j:04d}.png").resolve() for j in range(len(conf["timeline"]))
]
for path in frames:
    if not valid(path, W, H, strict=True):
        raise ValueError("Bad frame: " + str(path))
b.ops.wm.read_factory_settings(use_empty=True)
s = b.context.scene
s.frame_start, s.frame_end = 1, len(frames)
r = s.render
r.fps, r.fps_base = conf["fps"], 1.0
r.resolution_x, r.resolution_y, r.resolution_percentage = W, H, 100
r.use_sequencer = True
s.view_settings.view_transform = "Standard"
strips = s.sequence_editor_create().strips
strip = strips.new_image("Conformed master", str(frames[0]), 1, 1)
for p in frames[1:]:
    strip.elements.append(p.name)
strip.frame_final_duration = len(frames)
if conf["audio"]:
    strips.new_sound("Crash mix", str(Path("impact.wav").resolve()), 2, 1)
r.image_settings.media_type = "VIDEO"
r.image_settings.file_format = "FFMPEG"
ff = r.ffmpeg
ff.format, ff.codec = "MPEG4", "H264"
ff.audio_codec = "AAC" if conf["audio"] else "NONE"
ff.audio_bitrate = 256
ff.constant_rate_factor = "PERC_LOSSLESS"
r.filepath = str(Path("pending.mp4").resolve())
if "FINISHED" not in b.ops.render.render(animation=True):
    raise RuntimeError("Encoder aborted")
