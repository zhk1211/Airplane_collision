#!/bin/sh
set -eu

cd "$(dirname "$0")/.."
if [ -n "${BLENDER_BIN:-}" ]; then
    blender=$BLENDER_BIN
elif command -v blender >/dev/null 2>&1; then
    blender=blender
elif [ -x "/Applications/Blender.app/Contents/MacOS/Blender" ]; then
    blender=/Applications/Blender.app/Contents/MacOS/Blender
elif [ -x "cache/tools/Blender.app/Contents/MacOS/Blender" ]; then
    blender="$PWD/cache/tools/Blender.app/Contents/MacOS/Blender"
else
    printf '%s\n' 'Blender 4.5 is required. Set BLENDER_BIN to the Blender executable.' >&2
    exit 1
fi

export PYTHONDONTWRITEBYTECODE=1
python3 -m sim.run scenes/hangar_rigid_shot.json --output cache/hangar_rigid_shot.json
if [ "${1:-}" = "--fracture" ]; then
    shift
    python3 -m sim.fracture scenes/hangar_rigid_shot.json cache/hangar_rigid_shot.json
    "$blender" --background blender/graybox.blend --python-exit-code 1 \
        --python blender/build_hangar_rigid_shot.py -- cache/hangar_rigid_shot.json \
        --fracture cache/hangar_fracture.json --output cache/hangar_fracture.blend \
        --preview docs/preview/hangar_fracture.mp4 "$@"
    exit
fi
"$blender" --background blender/graybox.blend --python-exit-code 1 \
    --python blender/build_hangar_rigid_shot.py -- cache/hangar_rigid_shot.json \
    --output cache/hangar_rigid_shot.blend --preview docs/preview/hangar_rigid_shot.mp4
