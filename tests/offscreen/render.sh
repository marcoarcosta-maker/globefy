#!/bin/sh
# Render the globe offscreen on the real GPU, no window on the desktop.
#
#   tests/offscreen/render.sh [outdir]
#
# Writes three PNGs: the whole globe centred on 0,0; the Atlantic centred on
# -30; and Brazil at ~4,000 km across. Uses the eglfs platform with a surfaceless
# EGL display, which is the only headless path this machine offers (the
# `offscreen` platform cannot create a GL context here — see docs/PLACAR.md).
set -eu
here=$(cd "$(dirname "$0")/../.." && pwd)
out=${1:-$here/tests/offscreen/out}
mkdir -p "$out"
qml=/usr/lib/qt6/bin/qml
[ -x "$qml" ] || { echo "render: qml runtime not found"; exit 2; }

run() {  # run <name> <lat> <lon> <km> [size]
  name=$1; lat=$2; lon=$3; km=$4; size=${5:-900}
  rm -f "$out/$name.png"          # so a stale render can never pass for a new one
  QT_QUICK_BACKEND=rhi QSG_RHI_BACKEND=opengl QT_QPA_PLATFORM=eglfs \
    EGL_PLATFORM=surfaceless QT_FORCE_STDERR_LOGGING=1 \
    timeout 40 "$qml" "$here/tests/offscreen/render.qml" -- "$out/$name.png" "$lat" "$lon" "$km" "$size" 2>&1 |
    grep -E "globe-render|Failed|error|Duplicate|unavailable" || true
  if [ ! -s "$out/$name.png" ]; then
    echo "render: FAILED to write $out/$name.png" >&2
    exit 1
  fi
  echo "  $out/$name.png"
}

echo "rendering"
run world     0   0   20000
run atlantic  5  -30  12000
run brazil   -15  -50  4000
