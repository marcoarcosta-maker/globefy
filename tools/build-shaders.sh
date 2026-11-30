#!/bin/sh
# Bake Globefy's shaders into the .qsb packs Qt Quick loads.
#
#   tools/build-shaders.sh                 all shaders/*.vert|.frag
#   tools/build-shaders.sh shaders/globe.frag
#
# A ShaderEffect fills ONE uniform buffer for both stages, so each .vert/.frag
# pair must declare an identical block; this script refuses to bake otherwise.
# Targets: SPIR-V (Vulkan), GLSL 100es/120/150 and 300es (the 300es entry is
# what lets this machine's headless OpenGL ES 3.2 context render for tests),
# HLSL 50, MSL 12. The .qsb files are committed.
set -eu
cd "$(dirname "$0")/.."
QSB=${QSB:-/usr/lib/qt6/bin/qsb}

block() { sed -n '/uniform buf {/,/} ubuf;/p' "$1"; }

if [ "$#" -eq 0 ]; then set -- shaders/*.vert shaders/*.frag; fi

for src in "$@"; do
  case $src in
    *.vert) vert=$src; frag=${src%.vert}.frag ;;
    *.frag) frag=$src; vert=${src%.frag}.vert ;;
    *) echo "build-shaders: not a .vert/.frag: $src" >&2; exit 1 ;;
  esac
  if [ -f "$vert" ] && [ -f "$frag" ] && [ "$(block "$vert")" != "$(block "$frag")" ]; then
    echo "build-shaders: uniform blocks of $vert and $frag differ" >&2
    exit 1
  fi
done

stamp=shaders/sources.sha256
touch "$stamp"
for src in "$@"; do
  "$QSB" --glsl "100es,120,150,300es" --hlsl 50 --msl 12 -o "$src.qsb" "$src"
  { grep -v "  $src\$" "$stamp" || true; sha256sum "$src"; } | sort -k 2 > "$stamp.tmp"
  mv "$stamp.tmp" "$stamp"
  echo "baked $src.qsb"
done
