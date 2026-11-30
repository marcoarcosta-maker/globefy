#!/bin/sh
# Build the two elevation artefacts Globefy ships, from ETOPO1.
#
#   tools/build-terrain.sh [ETOPO1_Ice_g_geotiff.tif]
#
# Without an argument it downloads the source once (322 MB zip, 467 MB grid,
# public domain, NOAA NCEI) into ${ETOPO1_DIR:-$HOME/.cache/globefy/etopo} and
# unpacks it. Build-time dependencies: python3 with numpy and Pillow. Nothing
# here is needed at runtime by the plugin.
set -eu

here=$(cd "$(dirname "$0")/.." && pwd)
dir=${ETOPO1_DIR:-$HOME/.cache/globefy/etopo}
zip_url='https://www.ngdc.noaa.gov/mgg/global/relief/ETOPO1/data/ice_surface/grid_registered/georeferenced_tiff/ETOPO1_Ice_g_geotiff.zip'
tif=${1:-$dir/ETOPO1_Ice_g_geotiff.tif}

if [ ! -f "$tif" ]; then
  echo "build-terrain: source not found, downloading (322 MB) into $dir"
  mkdir -p "$dir"
  curl -sSL -C - -o "$dir"/ETOPO1_Ice_g_geotiff.zip "$zip_url"
  ( cd "$dir" && unzip -o -q ETOPO1_Ice_g_geotiff.zip )
fi

python3 "$here/tools/build-terrain.py" --source "$tif" --out "$here/assets"
echo "build-terrain: done — assets/terrain.png, assets/dem025.bin, assets/terrain.build.json"
