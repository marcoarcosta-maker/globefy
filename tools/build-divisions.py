#!/usr/bin/env python3
"""build-divisions: state and city boundaries as signed distance fields.

    tools/build-divisions.py [--size 8192x4096] [--out-dir assets]

Why a distance field and not a line drawing: the owner asked for lines that stay
thin and proportional to the zoom. A rasterised line cannot do that — zoom in and
it becomes a band, because a texel covers more and more screen. A distance field
can: the shader knows how many degrees one screen pixel spans, so it draws the line
exactly that wide, at any scale, with a clean edge.

Sources (Natural Earth, public domain — no attribution required, but named in
NOTICE.md all the same):
  ne_10m_admin_1_states_provinces_lines   first-level boundaries (states, provinces)

The built-up footprint of cities (`ne_10m_urban_areas`) was drawn here until
2026-11-30: at 4.9 km per texel it was a grey smear at close range, covering the
sea as readily as the town. It was removed, and nothing below the state boundary
is drawn any more — a municipal layer existed for a few hours and the owner took
it out (docs/specs/S7, §4).

For each source, in equirectangular projection at W x H:
  1. rasterise every polyline / polygon ring at one texel wide
  2. turn that mask into a distance-to-the-nearest-line, in texels, capped at
     MAXD (an exact transform is unnecessary: beyond a dozen texels the line is
     invisible anyway)
  3. store it as 8 bits, v = dist / MAXD * 255, in a greyscale PNG

Output: assets/divisions-states.png, assets/divisions-urban.png and
assets/divisions.meta.json with the geometry the shader needs to decode them.
"""

import argparse
import hashlib
import json
import os
import struct
import sys
import urllib.request
import zipfile

import numpy as np
from PIL import Image, ImageDraw

Image.MAX_IMAGE_PIXELS = None

W, H = 8192, 4096
MAXD = 16.0                      # texels of useful distance
URL = "https://naciscdn.org/naturalearth/10m/cultural/%s.zip"
SOURCES = {
    "states": "ne_10m_admin_1_states_provinces_lines",
}


def cache_dir():
    base = os.environ.get("XDG_CACHE_HOME") or os.path.expanduser("~/.cache")
    return os.path.join(base, "globefy", "naturalearth")


def fetch(name):
    d = cache_dir()
    os.makedirs(d, exist_ok=True)
    shp = os.path.join(d, name + ".shp")
    if os.path.isfile(shp):
        return shp
    zpath = os.path.join(d, name + ".zip")
    if not os.path.isfile(zpath):
        url = URL % name
        print("  baixando", name, flush=True)
        req = urllib.request.Request(url, headers={"User-Agent": "Globefy/0.1"})
        with urllib.request.urlopen(req, timeout=120) as r, open(zpath, "wb") as fh:
            fh.write(r.read())
    with zipfile.ZipFile(zpath) as z:
        for member in z.namelist():
            if member.endswith(".shp"):
                with z.open(member) as src, open(shp, "wb") as dst:
                    dst.write(src.read())
    return shp


def read_rings(path):
    """Every part of every polyline or polygon record, as (lon, lat) lists."""
    with open(path, "rb") as fh:
        fh.seek(100)
        while True:
            head = fh.read(8)
            if len(head) < 8:
                return
            _, words = struct.unpack(">ii", head)
            body = fh.read(words * 2)
            if len(body) < 44:
                return
            kind = struct.unpack("<i", body[:4])[0]
            if kind not in (3, 5):
                continue
            num_parts, num_points = struct.unpack("<ii", body[36:44])
            if num_parts <= 0 or num_points <= 0:
                continue
            parts = list(struct.unpack("<%di" % num_parts, body[44:44 + 4 * num_parts]))
            base = 44 + 4 * num_parts
            coords = struct.unpack("<%dd" % (2 * num_points), body[base:base + 16 * num_points])
            for i, start in enumerate(parts):
                end = parts[i + 1] if i + 1 < len(parts) else num_points
                pts = [(coords[2 * j], coords[2 * j + 1]) for j in range(start, end)]
                if len(pts) >= 2:
                    yield pts


def project(pts):
    # Split at the antimeridian: a segment from 179 to -179 is a two-degree step
    # across the whole map, and would draw a line through every meridian.
    out, run = [], []
    prev = None
    for lon, lat in pts:
        if prev is not None and abs(lon - prev) > 180.0:
            if len(run) >= 2:
                out.append(run)
            run = []
        run.append(((lon + 180.0) / 360.0 * W, (90.0 - lat) / 180.0 * H))
        prev = lon
    if len(run) >= 2:
        out.append(run)
    return out


def distance_field(mask):
    """Texel distance to the nearest set pixel, capped at MAXD, as uint8."""
    big = float(MAXD + 1)
    d = np.where(mask, 0.0, big).astype(np.float32)
    h, w = d.shape

    def shifted(dy, dx, cost):
        """Roll without wrapping: a pole must not touch the other pole."""
        out = np.roll(np.roll(d, dy, axis=0), dx, axis=1)
        if dy > 0:
            out[:dy, :] = big
        elif dy < 0:
            out[dy:, :] = big
        if dx > 0:
            out[:, :dx] = big
        elif dx < 0:
            out[:, dx:] = big
        return out + cost

    # Eight-neighbour relaxation with honest costs: 1 for a side, ~1.414 for a
    # diagonal. (The first version added no cost to the horizontal neighbours, so
    # distance propagated for free and the field came out flat — 46 texels of
    # "on the line" where a one-texel line was drawn.)
    side, diag = 1.0, 1.4142
    neighbours = ((-1, 0, side), (1, 0, side), (0, -1, side), (0, 1, side),
                  (-1, -1, diag), (-1, 1, diag), (1, -1, diag), (1, 1, diag))
    for _ in range(int(MAXD) + 1):
        prev = d
        stack = [d] + [shifted(dy, dx, cost) for dy, dx, cost in neighbours]
        d = np.minimum.reduce(stack)
        if np.array_equal(d, prev):
            break
    d = np.clip(d, 0.0, MAXD)
    return (d / MAXD * 255.0).round().astype(np.uint8)


def build(kind, shp, out_dir):
    canvas = Image.new("L", (W, H), 0)
    draw = ImageDraw.Draw(canvas)
    pieces = 0
    # A line thinner than one texel cannot exist: at deep zoom the distance field
    # would answer 0 across a whole texel and the "line" would read as a band. So
    # The field is what the shader needs: thin lines whose width it chooses. (The
    # urban layer used a filled mask; it is gone — see the header.)
    # footprint is a filled area instead, which is also what a map does at that
    # scale. Its edge is softened by the texture filter.
    filled = kind == "urban"
    for ring in read_rings(shp):
        for part in project(ring):
            if filled and len(part) >= 3:
                draw.polygon(part, fill=255)
            else:
                draw.line(part, fill=255, width=1, joint=None)
            pieces += 1
    mask = np.asarray(canvas) > 0
    covered = mask.mean() * 100
    field = mask.astype(np.uint8) * 255 if filled else distance_field(mask)

    path = os.path.join(out_dir, "divisions-%s.png" % kind)
    Image.fromarray(field, mode="L").save(path, optimize=True)
    meta = {
        "file": os.path.basename(path),
        "width": W,
        "height": H,
        "maxDistanceDeg": MAXD * 360.0 / W,
        "bytes": os.path.getsize(path),
        "sha256": hashlib.sha256(open(path, "rb").read()).hexdigest(),
        "kind": "mask" if filled else "sdf",
        "source": SOURCES[kind],
        "license": "Natural Earth, public domain",
    }
    print("  %s: %d partes, %.3f%% dos texels na linha, %s (%.2f MB)"
          % (kind, pieces, covered, meta["file"], meta["bytes"] / 1e6))
    return meta


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--size", default="8192x4096")
    ap.add_argument("--out-dir", default=None)
    ap.add_argument("--only", default=None, help="states or urban")
    args = ap.parse_args()

    global W, H
    W, H = (int(v) for v in args.size.lower().split("x"))

    here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    out_dir = args.out_dir or os.path.join(here, "assets")
    os.makedirs(out_dir, exist_ok=True)

    metas = {}
    for kind, name in SOURCES.items():
        if args.only and args.only != kind:
            continue
        metas[kind] = build(kind, fetch(name), out_dir)

    meta_path = os.path.join(out_dir, "divisions.meta.json")
    with open(meta_path, "w", encoding="utf-8") as fh:
        json.dump({"size": [W, H], "maxDistance": MAXD, "layers": metas}, fh, indent=1)
        fh.write("\n")
    total = sum(m["bytes"] for m in metas.values())
    print("total %.2f MB" % (total / 1e6))


if __name__ == "__main__":
    sys.exit(main())
