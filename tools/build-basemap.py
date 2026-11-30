#!/usr/bin/env python3
"""build-basemap: the base map the globe samples, with Natural Earth borders.

    tools/build-basemap.py [--out assets/basemap.png] [--ne-dir DIR]

Channels (2048 x 1024, RGB, no alpha — Qt premultiplies alpha and would corrupt
a data channel; equirectangular, u = (lon+180)/360, v = (90-lat)/180):

  R = land mask (255 land, 0 sea), taken from the ETOPO1 relief we already ship
  G = ice sheets and permanent snow, same source
  B = political borders, rasterised from Natural Earth's
      ne_110m_admin_0_boundary_lines_land (public domain)

Natural Earth ships shapefiles and there is no GDAL on this machine, so this
reads the .shp directly: the format is a simple record stream, and only
polyline geometry (type 3) is needed here. Downloaded once into
${XDG_CACHE_HOME:-~/.cache}/globefy/naturalearth/.
"""

import argparse
import os
import struct
import sys
import urllib.request
import zipfile

import numpy as np
from PIL import Image, ImageDraw
from PIL.Image import Resampling

W, H = 2048, 1024          # overridden by --size
BORDER_URL = "https://naciscdn.org/naturalearth/110m/cultural/ne_110m_admin_0_boundary_lines_land.zip"
Image.MAX_IMAGE_PIXELS = None


def cache_dir():
    base = os.environ.get("XDG_CACHE_HOME") or os.path.expanduser("~/.cache")
    return os.path.join(base, "globefy", "naturalearth")


def fetch(url, name):
    d = cache_dir()
    os.makedirs(d, exist_ok=True)
    zip_path = os.path.join(d, name + ".zip")
    shp_path = os.path.join(d, name + ".shp")
    if not os.path.isfile(shp_path):
        if not os.path.isfile(zip_path):
            print("  baixando", name, flush=True)
            req = urllib.request.Request(url, headers={"User-Agent": "Globefy/0.1"})
            with urllib.request.urlopen(req, timeout=60) as r, open(zip_path, "wb") as fh:
                fh.write(r.read())
        with zipfile.ZipFile(zip_path) as z:
            for member in z.namelist():
                if member.endswith(".shp"):
                    with z.open(member) as src, open(shp_path, "wb") as dst:
                        dst.write(src.read())
    return shp_path


def read_polylines(path):
    """Yield lists of (lon, lat) for every part of every polyline record."""
    with open(path, "rb") as fh:
        fh.seek(100)                       # file header
        while True:
            head = fh.read(8)
            if len(head) < 8:
                return
            _, length_words = struct.unpack(">ii", head)
            body = fh.read(length_words * 2)
            if len(body) < 4:
                return
            shape_type = struct.unpack("<i", body[:4])[0]
            if shape_type == 0:
                continue
            if shape_type not in (3, 5):   # polyline / polygon: same layout
                continue
            num_parts, num_points = struct.unpack("<ii", body[36:44])
            parts = list(struct.unpack("<%di" % num_parts, body[44:44 + 4 * num_parts]))
            base = 44 + 4 * num_parts
            coords = struct.unpack("<%dd" % (2 * num_points), body[base:base + 16 * num_points])
            for i, start in enumerate(parts):
                end = parts[i + 1] if i + 1 < len(parts) else num_points
                pts = [(coords[2 * j], coords[2 * j + 1]) for j in range(start, end)]
                if len(pts) >= 2:
                    yield pts


def project(pts):
    out = []
    for lon, lat in pts:
        x = (lon + 180.0) / 360.0 * W
        y = (90.0 - lat) / 180.0 * H
        out.append((x, y))
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--terrain", default="assets/terrain.png")
    ap.add_argument("--out", default="assets/basemap.png")
    ap.add_argument("--ne-dir", default=None,
                    help="directory with the Natural Earth files (default: the cache)")
    ap.add_argument("--no-borders", action="store_true")
    ap.add_argument("--size", default=None, help="WIDTHxHEIGHT, e.g. 4096x2048")
    args = ap.parse_args()

    global W, H
    if args.size:
        W, H = (int(v) for v in args.size.lower().split("x"))
        H = H or W // 2

    tex = Image.open(args.terrain).convert("RGB")
    small = np.asarray(tex.resize((W, H), Resampling.BOX), dtype=np.float32)
    h = 6000.0 * (small[..., 2] / 255.0) ** 2

    land = (h > 0).astype(np.uint8) * 255
    lats = 90.0 - (np.arange(H) + 0.5) * (180.0 / H)
    ice = (((np.abs(lats)[:, None] > 60.0) & (h > 0))
           | (h > 4500.0)
           | ((np.abs(lats)[:, None] > 45.0) & (h > 2500.0))).astype(np.uint8) * 255

    borders = Image.new("L", (W, H), 0)

    # Natural Earth, if it can be fetched; a missing network must not break the build
    if not args.no_borders:
        try:
            if args.ne_dir:
                shp = os.path.join(args.ne_dir, "ne_110m_admin_0_boundary_lines_land.shp")
            else:
                shp = fetch(BORDER_URL, "ne_110m_admin_0_boundary_lines_land")
            draw = ImageDraw.Draw(borders)
            lines = 0
            for part in read_polylines(shp):
                draw.line(project(part), fill=255, width=max(1, W // 2048), joint="curve")
                lines += 1
            print("  fronteiras: %d segmentos" % lines)
        except Exception as exc:                       # noqa: BLE001 — reported, not hidden
            print("  fronteiras: nao foi possivel (%s); seguindo sem elas" % exc, file=sys.stderr)

    out = np.empty((H, W, 3), dtype=np.uint8)
    out[..., 0] = land
    out[..., 1] = ice
    out[..., 2] = np.asarray(borders, dtype=np.uint8)

    Image.fromarray(out, mode="RGB").save(args.out, optimize=True)
    on = (np.asarray(borders) > 0).mean() * 100
    print("%s: %dx%d, %.2f MB | terra %.1f%% | fronteiras %.2f%% dos texels"
          % (args.out, W, H, os.path.getsize(args.out) / 1e6, (land > 0).mean() * 100, on))


if __name__ == "__main__":
    main()
