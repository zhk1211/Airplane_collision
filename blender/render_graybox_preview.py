"""Render the loaded graybox as the checked-in MP4 preview."""

from pathlib import Path
from tempfile import TemporaryDirectory

import bpy


def main():
    scene = bpy.context.scene
    if bpy.data.filepath == '' or scene.camera is None:
        raise RuntimeError('Open blender/graybox.blend before rendering the preview.')

    output = Path(__file__).resolve().parents[1] / 'docs' / 'preview' / 'graybox.mp4'
    output.parent.mkdir(parents=True, exist_ok=True)
    scene.render.resolution_percentage = 60
    scene.cycles.samples = 4
    scene.cycles.use_denoising = True
    scene.render.image_settings.file_format = 'FFMPEG'
    scene.render.ffmpeg.format = 'MPEG4'
    scene.render.ffmpeg.codec = 'H264'

    with TemporaryDirectory(dir=output.parent) as directory:
        temporary = Path(directory)
        scene.render.filepath = str(temporary / 'graybox')
        bpy.ops.render.render(animation=True)
        rendered, = temporary.glob('*.mp4')
        rendered.replace(output)
    print(f'Saved {output}')


if __name__ == '__main__':
    main()
