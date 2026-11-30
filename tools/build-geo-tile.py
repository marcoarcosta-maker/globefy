#!/usr/bin/env python3
"""build-geo-tile: one degree-block of the coastline, cut on demand.

    tools/build-geo-tile.py <lat> <lon> [--out DIR] [--size 2048] [--span 8]

Why a tile and not one big raster: the base map is 4096 x 2048, so a texel is
0.088 deg = 9.8 km. At the closest zoom the card spans 160 km, which puts one
base-map texel over 53 screen pixels — the shoreline stops being a line and
becomes a 53-pixel gradient, and a town 1.5 km from the beach (Macae) lands
inside it. The truth at that scale has to come from the source vectors, cut for
the ground being looked at: that is what this builds.

STANDARD LIBRARY ONLY, on purpose: the panel's helper spawns this at request
time, and the shell's PATH finds the system python, which has no numpy and no
Pillow. A first version imported both and failed in the running shell while
passing every test — the tests ran it with an interpreter that had them. Rows
are filled by an active-edge scanline into a bytearray, which is C-speed, and
the PNG is written here in thirty lines.

Output: a grayscale PNG (the shader reads R = the land mask; G and B mirror it,
which costs nothing and keeps the file simple).
  R  255 land, 0 sea, antialiased by drawing at 2x and averaging
     — the shader thresholds it, so the coast keeps sub-texel precision and one
     pixel of width at any magnification

Source, read as polygons and never distributed with the project:
  ~/.cache/globefy/naturalearth/ne_10m_land.*     Natural Earth 10m land
It is fetched once, on first use, into the cache.

Prints ONE line of JSON on stdout and exits 0, like the feeders:
  {"ok": true, "path": "...", "lat0": -24, "lon0": -48, "span": 8,
   "size": 2048, "ms": 412}
"""

import argparse
import json
import math
import os
import struct
import sys
import time
import urllib.request
import zipfile
import zlib

NE_URL = "https://naciscdn.org/naturalearth/10m/physical/ne_10m_land.zip"
NE_NAME = "ne_10m_land"
SUPERSAMPLE = 2


class BadInput(Exception):
    pass


def cache_dir():
    base = os.environ.get("XDG_CACHE_HOME") or os.path.expanduser("~/.cache")
    return os.path.join(base, "globefy")


def emit(ok, **kw):
    payload = {"ok": ok}
    payload.update(kw)
    sys.stdout.write(json.dumps(payload, ensure_ascii=False, separators=(",", ":")) + "\n")


# ---- sources --------------------------------------------------------------

def read_shp_rings(path):
    """Every part of every polygon record, as (lon, lat) lists.

    The same reader build-divisions.py uses: a shapefile is a 100-byte header and
    then length-prefixed records, and only types 3 (polyline) and 5 (polygon)
    matter here.
    """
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
                if len(pts) >= 3:
                    yield pts


def read_geojson_rings(path):
    with open(path, "r", encoding="utf-8") as fh:
        doc = json.load(fh)
    feats = doc.get("features", [doc])

    def rings(geom):
        if not geom:
            return
        kind = geom.get("type")
        coords = geom.get("coordinates")
        if kind == "Polygon":
            for ring in coords:
                yield ring
        elif kind == "MultiPolygon":
            for poly in coords:
                for ring in poly:
                    yield ring

    for f in feats:
        for ring in rings(f.get("geometry") if "geometry" in f else f):
            if len(ring) >= 3:
                yield [(float(p[0]), float(p[1])) for p in ring]


def read_source(path):
    if path.endswith(".shp"):
        return list(read_shp_rings(path))
    if path.endswith(".json") or path.endswith(".geojson"):
        return list(read_geojson_rings(path))
    raise BadInput("unknown source type: %s" % os.path.basename(path))


def land_source():
    d = os.path.join(cache_dir(), "naturalearth")
    shp = os.path.join(d, NE_NAME + ".shp")
    if os.path.isfile(shp):
        return shp
    os.makedirs(d, exist_ok=True)
    zpath = os.path.join(d, NE_NAME + ".zip")
    if not os.path.isfile(zpath):
        req = urllib.request.Request(NE_URL, headers={"User-Agent": "Globefy/1.0"})
        with urllib.request.urlopen(req, timeout=180) as r, open(zpath, "wb") as fh:
            fh.write(r.read())
    with zipfile.ZipFile(zpath) as z:
        for member in z.namelist():
            if member.endswith(".shp"):
                with z.open(member) as src, open(shp, "wb") as dst:
                    dst.write(src.read())
    return shp


# ---- geometry -------------------------------------------------------------

def tile_frame(lat0, lon0, span):
    """The tile's box. lat0/lon0 is its SOUTH-WEST corner, the one in the name."""
    return {"lat0": lat0, "lon0": lon0, "span": span,
            "lat1": lat0 + span, "lon1": lon0 + span}


def ring_in_tile(ring, frame):
    lons = [p[0] for p in ring]
    lats = [p[1] for p in ring]
    lo0, lo1 = frame["lon0"], frame["lon1"]
    la0, la1 = frame["lat0"], frame["lat1"]
    # A tile that crosses the antimeridian has polygons on both sides of it, and
    # a ring whose longitude runs 179..-179 is a two-degree step: move the ring
    # by multiples of 360 until its bbox meets the tile.
    for shift in (0.0, 360.0, -360.0, 720.0, -720.0):
        if max(lons) + shift < lo0 or min(lons) + shift > lo1:
            continue
        if max(lats) < la0 or min(lats) > la1:
            continue
        return [(lon + shift, lat) for lon, lat in ring]
    return None


def to_pixels(ring, frame, size, pad, ss):
    """(lon, lat) -> (x, y) in the supersampled, padded raster."""
    span = frame["span"]
    scale = size * ss
    out = []
    for lon, lat in ring:
        x = (lon - frame["lon0"]) / span * scale + pad * ss
        y = (frame["lat1"] - lat) / span * scale + pad * ss
        out.append((x, y))
    return out


def fill_even_odd(rings, width, height):
    """Scanline fill with an active edge table. Returns rows of 0/255 bytes."""
    rows = [bytearray(width) for _ in range(height)]
    edges = []                     # (ymin, ymax, x_at_ymin, dx/dy)
    for pts in rings:
        n = len(pts)
        for i in range(n):
            x0, y0 = pts[i]
            x1, y1 = pts[(i + 1) % n]
            if y0 == y1:
                continue
            if y0 < y1:
                ymin, ymax, xm, dy = y0, y1, x0, y1 - y0
                dx = (x1 - x0) / dy
            else:
                ymin, ymax, xm, dy = y1, y0, x1, y0 - y1
                dx = (x0 - x1) / dy
            if ymax < 0 or ymin > height:
                continue
            edges.append((ymin, ymax, xm, dx, ymin))
    # bucket the edges by the row they start on, so each row only looks at the
    # edges that can cross it (a full tile against a global edge list is minutes)
    starts = {}
    for e in edges:
        y0 = int(math.floor(e[0]))
        starts.setdefault(max(0, y0), []).append(e)
    active = []
    for y in range(height):
        for e in starts.get(y, ()):
            active.append(e)
        yc = y + 0.5
        xs = []
        keep = []
        for ymin, ymax, xm, dx, _y0 in active:
            # Half-open rule, and it has to be exact: an edge counts on the rows
            # where ymin <= yc < ymax. Counting it one row early or late leaves
            # that row with an odd number of crossings, the pairing goes wrong
            # and the whole row flips between land and sea — which at zoom is a
            # screen full of scratches. (It was exactly that.)
            if yc >= ymax:
                continue                      # finished before this row
            keep.append((ymin, ymax, xm, dx, _y0))
            if yc < ymin:
                continue                      # not started yet
            xs.append(xm + (yc - ymin) * dx)
        active = keep
        if len(xs) < 2:
            continue
        xs.sort()
        row = rows[y]
        for i in range(0, len(xs) - 1, 2):
            a = int(math.floor(xs[i] + 0.5))
            b = int(math.floor(xs[i + 1] + 0.5))
            if b <= 0 or a >= width:
                continue
            a = 0 if a < 0 else a
            b = width if b > width else b
            if b > a:
                row[a:b] = b"\xff" * (b - a)
    return rows


def downsample(rows, width, height, factor):
    """Average factor x factor blocks; rows that are uniform cost nothing.

    Most rows of a land tile are all sea or all land, so the per-pixel work is
    confined to the few hundred rows the coastline crosses.
    """
    out_w = width // factor
    out = []
    full = b"\x00" * out_w
    for y in range(0, height, factor):
        block = [rows[y + k] for k in range(factor)]
        if all(r.count(255) == 0 for r in block):
            out.append(full)
            continue
        if all(r.count(0) == 0 for r in block):
            out.append(b"\xff" * out_w)
            continue
        acc = [0] * out_w
        for r in block:
            for x in range(out_w):
                acc[x] += r[x * factor] + r[x * factor + 1]
        total = factor * factor
        out.append(bytes(v // total for v in acc))
    return out


def write_gray_png(path, width, height, rows):
    """A grayscale 8-bit PNG: one filter byte per row, one zlib stream."""
    raw = bytearray()
    for row in rows:
        raw.append(0)                 # filter: none
        raw.extend(row)

    def chunk(tag, data):
        return (struct.pack(">I", len(data)) + tag + data
                + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF))

    ihdr = struct.pack(">IIBBBBB", width, height, 8, 0, 0, 0, 0)   # 8-bit grey
    with open(path, "wb") as fh:
        fh.write(b"\x89PNG\r\n\x1a\n")
        fh.write(chunk(b"IHDR", ihdr))
        fh.write(chunk(b"IDAT", zlib.compress(bytes(raw), 6)))
        fh.write(chunk(b"IEND", b""))


def build(frame, size, out_dir, land_path):
    started = time.time()
    pad = 2
    ss = SUPERSAMPLE
    width = (size + 2 * pad) * ss

    rings = []
    for ring in read_source(land_path):
        clipped = ring_in_tile(ring, frame)
        if clipped is None:
            continue
        rings.append(to_pixels(clipped, frame, size, pad, ss))

    # A tile wholly at sea is not an error: no ring intersects, the raster comes
    # out empty and the shader paints the same water the base map does.
    raster = fill_even_odd(rings, width, width)
    rows = downsample(raster, width, width, ss)

    # crop the padding away
    keep = rows[pad:pad + size]
    keep = [r[pad:pad + size] for r in keep]

    os.makedirs(out_dir, exist_ok=True)
    name = "g_%d_%d_s%d.png" % (int(frame["lat0"]), int(frame["lon0"]), int(frame["span"]))
    path = os.path.join(out_dir, name)
    tmp = path + ".tmp"
    write_gray_png(tmp, size, size, keep)
    os.replace(tmp, path)
    return {"path": path, "ms": int((time.time() - started) * 1000)}


def main(argv=None):
    ap = argparse.ArgumentParser(description="Cut one fine-geography tile")
    ap.add_argument("lat", type=float)
    ap.add_argument("lon", type=float)
    ap.add_argument("--out", default=None)
    ap.add_argument("--size", type=int, default=2048)
    ap.add_argument("--span", type=int, default=8)
    ap.add_argument("--land", default=None, help="override the land source (shp/geojson)")
    args = ap.parse_args(argv)

    try:
        if not (-90.0 <= args.lat <= 90.0):
            raise BadInput("latitude out of range")
        lon = ((args.lon + 180.0) % 360.0) - 180.0
        span = max(1, min(64, args.span))
        if span & (span - 1):
            raise BadInput("span must be a power of two")
        if args.size < 64 or args.size > 4096:
            raise BadInput("size out of range")
        lat0 = int(math.floor(args.lat / span) * span)
        lat0 = min(lat0, 90 - span)
        lon0 = int(math.floor(lon / span) * span)
        frame = tile_frame(lat0, lon0, span)
        out_dir = args.out or os.path.join(cache_dir(), "geotiles")

        land_path = args.land or land_source()
        result = build(frame, args.size, out_dir, land_path)
        emit(True, lat0=lat0, lon0=lon0, span=span, size=args.size, **result)
        return 0
    except BadInput as exc:
        emit(False, error=str(exc))
        return 2
    except Exception as exc:
        emit(False, error="internal error: %s: %s" % (type(exc).__name__, str(exc)[:120]))
        return 2


if __name__ == "__main__":
    sys.exit(main())
