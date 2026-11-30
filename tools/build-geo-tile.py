#!/usr/bin/env python3
"""build-geo-tile: one degree-block of fine geography, cut on demand.

    tools/build-geo-tile.py <lat> <lon> [--out DIR] [--size 2048] [--span 8]

Why a tile and not one big raster: the base map is 4096 x 2048, so a texel is
0.088 deg = 9.8 km. At the closest zoom the card spans 160 km, which puts one
base-map texel over 53 screen pixels — the shoreline stops being a line and
becomes a 53-pixel gradient, and a town 1.5 km from the beach (Macae) lands
inside it. The truth at that scale has to come from the source vectors, cut for
the ground being looked at: that is what this builds.

Channels of the PNG (RGB, no alpha):
  R  land mask, 0 sea / 255 land, drawn at 2x and downsampled so the shader can
     threshold it into a sub-texel edge
  G  distance to the nearest municipal boundary, in texels, capped at MAXD,
     v = d / MAXD * 255 — the same field S6 uses for states, so the line is one
     screen pixel at every zoom
  B  reserved (0)

Sources, both read as polygons and never distributed with the project:
  ~/.cache/globefy/naturalearth/ne_10m_land.*         Natural Earth 10m land
  ~/.cache/globefy/ibge/*_Municipios_*.zip|.shp|.json IBGE municipal mesh
The municipal source is optional: without it the tile carries only the coast,
and says so in its reply.

Prints ONE line of JSON on stdout and exits 0, like the feeders:
  {"ok": true, "path": "...", "lat0": -24, "lon0": -48, "span": 8,
   "size": 2048, "coastal": true, "municipal": false, "ms": 412}
"""

import argparse
import glob
import json
import math
import os
import struct
import sys
import time
import urllib.request
import zipfile

import numpy as np
from PIL import Image, ImageDraw

Image.MAX_IMAGE_PIXELS = None

MAXD = 16.0                      # texels of useful distance for the municipal field
NE_URL = "https://naciscdn.org/naturalearth/10m/physical/ne_10m_land.zip"
NE_NAME = "ne_10m_land"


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
        elif kind == "LineString":
            yield coords
        elif kind == "MultiLineString":
            for line in coords:
                yield line

    for f in feats:
        for ring in rings(f.get("geometry") if "geometry" in f else f):
            if len(ring) >= 3:
                yield [(float(p[0]), float(p[1])) for p in ring]


def read_source(path):
    """Rings from a .shp or a .geojson, whichever the path is."""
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


def municipal_sources():
    """Every IBGE mesh in the cache, full country first. Missing is not an error."""
    d = os.path.join(cache_dir(), "ibge")
    found = []
    for pattern in ("*_Municipios_*.shp", "*_Municipios_*.json", "*Municipios*.geojson"):
        found.extend(glob.glob(os.path.join(d, pattern)))
    for zpath in sorted(glob.glob(os.path.join(d, "*.zip"))):
        unpacked = os.path.join(d, os.path.basename(zpath)[:-4] + ".shp")
        if not os.path.isfile(unpacked):
            try:
                with zipfile.ZipFile(zpath) as z:
                    for member in z.namelist():
                        if member.endswith(".shp"):
                            with z.open(member) as src, open(unpacked, "wb") as dst:
                                dst.write(src.read())
            except zipfile.BadZipFile:
                continue
        if os.path.isfile(unpacked):
            found.append(unpacked)
    # the national mesh is the largest file; it wins when both are present
    return sorted(set(found), key=lambda p: -os.path.getsize(p))


# ---- geometry -------------------------------------------------------------

def tile_frame(lat0, lon0, span):
    """The tile's box, and a shift that puts every ring into it.

    A tile that crosses the antimeridian has polygons on both sides of it, and a
    ring whose longitude runs 179..-179 is a two-degree step; both are handled by
    moving the ring by multiples of 360 until its bbox meets the tile.
    """
    # lat0/lon0 is the tile's SOUTH-WEST corner, the one in the file name.
    return {"lat0": lat0, "lon0": lon0, "span": span,
            "lat1": lat0 + span, "lon1": lon0 + span}


def ring_in_tile(ring, frame):
    lons = [p[0] for p in ring]
    lats = [p[1] for p in ring]
    lo0, lo1 = frame["lon0"], frame["lon1"]
    la0, la1 = frame["lat0"], frame["lat1"]
    for shift in (0.0, 360.0, -360.0, 720.0, -720.0):
        if max(lons) + shift < lo0 or min(lons) + shift > lo1:
            continue
        if max(lats) < la0 or min(lats) > la1:
            continue
        return [(lon + shift, lat) for lon, lat in ring]
    return None


def to_pixels(ring, frame, size, pad):
    """(lon, lat) -> (x, y) in the padded raster."""
    span = frame["span"]
    out = []
    for lon, lat in ring:
        x = (lon - frame["lon0"]) / span * size + pad
        y = (frame["lat1"] - lat) / span * size + pad
        out.append((x, y))
    return out


def distance_field(mask, maxd=MAXD):
    """Texel distance to the nearest set pixel, capped, as uint8.

    Eight-neighbour relaxation with honest costs (1 for a side, sqrt(2) for a
    diagonal) — the same method, and the same reason, as build-divisions.py.
    """
    big = float(maxd + 1)
    d = np.where(mask, 0.0, big).astype(np.float32)
    h, w = d.shape
    root2 = math.sqrt(2.0)

    def shifted(dy, dx, cost):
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

    neighbours = [(-1, 0, 1.0), (1, 0, 1.0), (0, -1, 1.0), (0, 1, 1.0),
                  (-1, -1, root2), (-1, 1, root2), (1, -1, root2), (1, 1, root2)]
    for _ in range(int(maxd) + 1):
        best = d
        for dy, dx, cost in neighbours:
            best = np.minimum(best, shifted(dy, dx, cost))
        d = best
    d = np.clip(d, 0.0, maxd)
    return (d / maxd * 255.0).round().astype(np.uint8)


def build(frame, size, out_dir, land_path, muni_paths):
    started = time.time()
    pad = int(MAXD) + 2
    full = size + 2 * pad

    # --- land: drawn at 2x and downsampled, so the mask carries sub-texel edges
    supersample = 2
    big = full * supersample
    canvas = Image.new("L", (big, big), 0)
    draw = ImageDraw.Draw(canvas)
    used_land = False
    for ring in read_source(land_path):
        clipped = ring_in_tile(ring, frame)
        if clipped is None:
            continue
        pts = [(x * supersample, y * supersample)
               for x, y in to_pixels(clipped, frame, size, pad)]
        if len(pts) >= 3:
            draw.polygon(pts, fill=255)
            used_land = True
    # A tile wholly at sea is not an error: no polygon was drawn, so the mask
    # comes out all sea — which is true — and the shader paints the same water
    # the base map does. A missing source has already failed above.
    land = np.asarray(canvas.resize((full, full), Image.Resampling.LANCZOS)).astype(np.uint8)

    # --- municipalities: one-texel outline, then the distance to it
    municipal = False
    muni_field = np.zeros((full, full), dtype=np.uint8)
    if muni_paths:
        outlines = Image.new("L", (full, full), 0)
        pen = ImageDraw.Draw(outlines)
        for path in muni_paths:
            for ring in read_source(path):
                clipped = ring_in_tile(ring, frame)
                if clipped is None:
                    continue
                pts = to_pixels(clipped, frame, size, pad)
                if len(pts) >= 3:
                    pen.line(pts + [pts[0]], fill=255, width=1)
                    municipal = True
            if municipal:
                break      # the first source that covers this tile is enough
        if municipal:
            outline = np.asarray(outlines).astype(bool)
            # A municipal ring runs along the coast as well as along its
            # neighbours, so the field would draw the shoreline in the boundary
            # ink. The shore is drawn by the land mask; the municipal line is
            # for what separates one municipality from another.
            shore = (land > 30) & (land < 225)
            for _ in range(2):
                shore = (shore | np.roll(shore, 1, 0) | np.roll(shore, -1, 0)
                         | np.roll(shore, 1, 1) | np.roll(shore, -1, 1))
            outline &= ~shore
            muni_field = distance_field(outline)

    # --- crop the padding away and write
    land_c = land[pad:pad + size, pad:pad + size]
    muni_c = muni_field[pad:pad + size, pad:pad + size]
    rgb = np.dstack([land_c, muni_c, np.zeros_like(land_c)])
    os.makedirs(out_dir, exist_ok=True)
    name = "g_%d_%d_s%d.png" % (int(frame["lat0"]), int(frame["lon0"]), int(frame["span"]))
    path = os.path.join(out_dir, name)
    tmp = path + ".tmp"
    Image.fromarray(rgb, "RGB").save(tmp, format="PNG", optimize=True)
    os.replace(tmp, path)
    # A sidecar, because the caller meets the file again in a later session and
    # must still know whether this tile carries municipal lines.
    side = path[:-4] + ".json"
    with open(side, "w", encoding="utf-8") as fh:
        json.dump({"lat0": int(frame["lat0"]), "lon0": int(frame["lon0"]),
                   "span": int(frame["span"]), "size": int(size),
                   "municipal": bool(municipal)}, fh)
    return {"path": path, "coastal": True, "municipal": municipal,
            "ms": int((time.time() - started) * 1000)}


def main(argv=None):
    ap = argparse.ArgumentParser(description="Cut one fine-geography tile")
    ap.add_argument("lat", type=float)
    ap.add_argument("lon", type=float)
    ap.add_argument("--out", default=None)
    ap.add_argument("--size", type=int, default=2048)
    ap.add_argument("--span", type=int, default=8)
    ap.add_argument("--land", default=None, help="override the land source (shp/geojson)")
    ap.add_argument("--muni", default=None, help="override the municipal source")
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
        if args.muni:
            muni_paths = [args.muni]
        else:
            muni_paths = municipal_sources()
        result = build(frame, args.size, out_dir, land_path, muni_paths)
        emit(True, lat0=lat0, lon0=lon0, span=span, size=args.size, **result)
        return 0
    except BadInput as exc:
        emit(False, error=str(exc))
        return 2
    except Exception as exc:
        emit(False, error="internal error: %s" % str(exc)[:160])
        return 2


if __name__ == "__main__":
    sys.exit(main())
