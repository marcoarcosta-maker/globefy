#!/usr/bin/env python3
"""dem-tile: cut one 1-degree tile of 1' elevations out of the ETOPO1 source.

    tools/dem-tile.py --lat -23.55 --lon -46.63 [--out ~/.cache/globefy/dem/t_-24_-47.bin]

Writes 60 x 60 int16 little-endian values, cell centres, north row first, the
same vertical reference as assets/dem025.bin. Build-time only: it needs numpy
and Pillow, and the ETOPO1 GeoTIFF (tools/build-terrain.sh downloads it). The
plugin reads the tile with plain file access, no numpy.

Why the tile exists: a 0.25 degree grid cannot answer "how high is this summit"
— its centre sample misses the peak. The tile is the same source at its native
1 arc-minute, which is the best this dataset can say.
"""

import argparse
import os
import sys

import numpy as np
from PIL import Image

Image.MAX_IMAGE_PIXELS = None
SOURCE = os.environ.get("ETOPO1_DIR", os.path.expanduser("~/.cache/globefy/etopo"))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--lat", type=float, required=True)
    ap.add_argument("--lon", type=float, required=True)
    ap.add_argument("--source", default=os.path.join(SOURCE, "ETOPO1_Ice_g_geotiff.tif"))
    ap.add_argument("--out", default=None)
    args = ap.parse_args()

    if not os.path.isfile(args.source):
        sys.exit(f"dem-tile: source not found: {args.source} (run tools/build-terrain.sh once)")

    lat0 = int(np.floor(args.lat))
    lon0 = int(np.floor(args.lon))
    if not (-90 <= lat0 <= 89 and -180 <= lon0 <= 179):
        sys.exit("dem-tile: tile outside the grid")

    # ETOPO1 is grid-line registered at 1': indices sit on the minute lines.
    x0 = int(round((lon0 + 180.0) * 60.0))
    y0 = int(round((90.0 - (lat0 + 1.0)) * 60.0))
    with Image.open(args.source) as im:
        # 61 x 61 points cover exactly one degree of cells at 1'
        crop = im.crop((x0, y0, x0 + 61, y0 + 61))
        arr = np.asarray(crop, dtype=np.int16)

    # 60 x 60 values at the centres of the 1' cells inside the degree
    tile = ((arr[:-1, :-1].astype(np.int32) + arr[:-1, 1:] + arr[1:, :-1] + arr[1:, 1:]) / 4.0)
    tile = np.rint(tile).astype(np.int16)
    if tile.shape != (60, 60):
        sys.exit(f"dem-tile: unexpected crop shape {tile.shape}")

    out = args.out or os.path.join(
        os.environ.get("XDG_CACHE_HOME", os.path.expanduser("~/.cache")),
        "globefy", "dem", f"t_{lat0}_{lon0}.bin")
    os.makedirs(os.path.dirname(out), exist_ok=True)
    with open(out + ".tmp", "wb") as fh:
        fh.write(tile.astype("<i2").tobytes())
    os.replace(out + ".tmp", out)

    print(f"tile {lat0}..{lat0+1}, {lon0}..{lon0+1}: {out} "
          f"({os.path.getsize(out)} bytes, {tile.min()} .. {tile.max()} m)")


if __name__ == "__main__":
    main()
