#!/usr/bin/env python3
"""build-terrain: ETOPO1 (1 arc-minute) -> the two elevation artefacts Globefy ships.

    tools/build-terrain.py --source ETOPO1_Ice_g_geotiff.tif --out assets/

Writes, reproducibly:

    assets/terrain.png     3072 x 1536 RGB, 8 bit, no alpha: the texture the globe
                           shader reads. R = hillshade (128 = flat, land only),
                           G = sea depth (depth_m = 8000*t^2), B = land elevation
                           (elev_m = 6000*t^2). This draws; it does not measure.
    assets/dem025.bin      1440 x 720 int16 little-endian, 0.25 degrees: the query
                           grid the pointer reads. Each cell holds the 1' value at
                           its centre — a sample, never a mean over the cell, which
                           would report -123 m for the Dead Sea instead of -415 m.
                           This measures, within its resolution.
    assets/terrain.build.json  source, sizes, hashes, and the values sampled at
                           known control points, so the build can be checked.

Build-time dependencies only (never loaded by the plugin): numpy and Pillow.
Vertical reference: ETOPO1 is referenced to mean sea level (~geoid), not to the
WGS84 ellipsoid. Heights are metres; negative is below sea level.

Why the two artefacts differ: an 8-bit channel squared into a range shades
beautifully and quantises to tens of metres, and a 0.25 degree cell averages
summits away. Neither is allowed to answer "what is the elevation here?" on its
own; docs/PLACAR.md and docs/ARCHITECTURE.md say which number comes from where.
"""

import argparse
import hashlib
import json
import math
import os
import sys
import time

import numpy as np
from PIL import Image
from PIL.Image import Resampling

Image.MAX_IMAGE_PIXELS = None           # a 21600 x 10800 relief grid is not a bomb

TEX_W, TEX_H = 3072, 1536               # globe texture
GRID_W, GRID_H = 1440, 720              # 0.25 degree query grid
ELEV_SCALE = 6000.0                     # metres encoded in the blue channel
DEPTH_SCALE = 8000.0                    # metres encoded in the green channel
LIGHT_AZIMUTH = 315.0                   # north-west, cartographic convention
LIGHT_ALTITUDE = 45.0
EARTH_R = 6371000.0

CONTROL_POINTS = [                      # (name, lat, lon, what to expect)
    ("Everest", 27.9881, 86.9250, "~8500 m at 1 arc-minute"),
    ("Dead Sea", 31.5000, 35.4700, "~-430 m"),
    ("Challenger Deep", 11.3733, 142.5917, "~-10900 m"),
    ("Lake Titicaca", -15.8000, -69.4000, "~3810 m"),
    ("Atlantic abyssal", -30.0000, -20.0000, "~-5000 m"),
    ("Amazon mouth", -0.5000, -50.0000, "0 to -100 m"),
]


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def load_grid(path):
    """Read the ETOPO1 GeoTIFF as an int16 array, north row first."""
    im = Image.open(path)
    if im.mode not in ("I;16", "I;16B", "I;16L", "I", "I;16S"):
        raise SystemExit(f"build-terrain: unexpected TIFF mode {im.mode!r}")
    arr = np.asarray(im, dtype=np.int32)
    if arr.shape not in ((10801, 21601), (10800, 21600)):
        raise SystemExit(f"build-terrain: unexpected grid {arr.shape}, want a global 1' grid")
    return arr.astype(np.int16, copy=False)


def sample(arr, lat, lon):
    """Bilinear sample at a geographic point (deg).

    ETOPO1's GeoTIFF is grid-line registered: 21601 x 10801 points, one per
    arc-minute, the first and last on the -180/180 and -90/90 lines. So the
    index is `(lon + 180) / cell` directly, with no half-cell offset.
    """
    h, w = arr.shape
    cell = 1.0 / 60.0
    x = (lon + 180.0) / cell
    y = (90.0 - lat) / cell
    x = min(max(x, 0.0), w - 1.0)
    y = min(max(y, 0.0), h - 1.0)
    x0, y0 = int(math.floor(x)), int(math.floor(y))
    fx, fy = x - x0, y - y0
    x1, y1 = min(x0 + 1, w - 1), min(y0 + 1, h - 1)
    a = arr[y0, x0] * (1 - fx) + arr[y0, x1] * fx
    b = arr[y1, x0] * (1 - fx) + arr[y1, x1] * fx
    return float(a * (1 - fy) + b * fy)


def hillshade(arr, band=256):
    """Cartographic hillshade at the source resolution, in float32 [0, 1]."""
    h, w = arr.shape
    out = np.zeros((h, w), dtype=np.float32)
    cell_m = 2 * math.pi * EARTH_R / (360 * 60)          # 1 arc-minute at the equator
    az = math.radians(LIGHT_AZIMUTH)
    alt = math.radians(LIGHT_ALTITUDE)
    lx, ly, lz = math.cos(alt) * math.sin(az), math.cos(alt) * math.cos(az), math.sin(alt)
    lx, ly, lz = -lx, ly, lz                             # azimuth 315 = light from NW
    norm = math.sqrt(lx * lx + ly * ly + lz * lz)
    lx, ly, lz = lx / norm, ly / norm, lz / norm

    lat0 = 90.0
    for top in range(0, h, band):
        bot = min(top + band, h)
        y0 = max(top - 1, 0)
        y1 = min(bot + 1, h)
        z = arr[y0:y1].astype(np.float32)
        dzdx = np.gradient(z, axis=1)                    # north-west-up convention below
        dzdy = np.gradient(z, axis=0)
        del z
        lat = lat0 - (np.arange(y0, y1) + 0.5) * (180.0 / h)
        dx = cell_m * np.maximum(np.cos(np.radians(lat)), 1e-4)[:, None]
        slope_x = -dzdx / dx
        slope_y = dzdy / cell_m
        del dzdx, dzdy
        n = np.sqrt(slope_x * slope_x + slope_y * slope_y + 1.0)
        shade = (slope_x * lx + slope_y * ly + lz) / n
        del slope_x, slope_y, n
        shade = np.clip(shade, 0.0, 1.0)
        # sea is flat: the shader draws depth, never relief, over water
        sea = arr[y0:y1] <= 0
        shade[sea] = 0.5
        keep = slice(top - y0, top - y0 + (bot - top))
        out[top:bot] = shade[keep]
        if top % 2048 == 0:
            print(f"  hillshade rows {top}/{h}", flush=True)
    return out


def box_down(a, w, h):
    """Area-average a 2-D array down to (h, w) with PIL's BOX filter."""
    im = Image.fromarray(a.astype(np.float32), mode="F")
    return np.asarray(im.resize((w, h), Resampling.BOX), dtype=np.float32)


def centre_sample(z, w, h):
    """Take the 1' value at each (w x h) cell centre — a sample, not an average.

    A mean over 0.25 degrees is not a point elevation: around the Dead Sea it
    turns -415 m into -123 m, because the cell also contains the Judean hills.
    The pointer reads a sample of the 1' grid at the cell centre and is told the
    resolution; S3 refines it with a 1' tile when the user zooms in.
    """
    lats = 90.0 - (np.arange(h) + 0.5) * (180.0 / h)
    lons = -180.0 + (np.arange(w) + 0.5) * (360.0 / w)
    rows = np.clip(np.rint((90.0 - lats) * 60.0).astype(np.int64), 0, z.shape[0] - 1)
    cols = np.clip(np.rint((lons + 180.0) * 60.0).astype(np.int64), 0, z.shape[1] - 1)
    return z[np.ix_(rows, cols)]


def sample_many(arr, lats, lons, cell_deg, centre_offset=0.0):
    """Bilinear samples at arrays of points (deg).

    `cell_deg` and `centre_offset` say how the array is registered: 1/60 with 0
    for ETOPO1's grid-line GeoTIFF (indices sit on the minute lines), 0.25 with
    0.5 for the query grid (indices sit at the centres of 0.25 degree cells).
    Getting this wrong produced a 4,328 m "median error" the first time.
    """
    h, w = arr.shape
    x = np.clip((np.asarray(lons) + 180.0) / cell_deg - centre_offset, 0, w - 1.0)
    y = np.clip((90.0 - np.asarray(lats)) / cell_deg - centre_offset, 0, h - 1.0)
    x0 = np.floor(x).astype(np.int64)
    y0 = np.floor(y).astype(np.int64)
    fx, fy = x - x0, y - y0
    x1 = np.minimum(x0 + 1, w - 1)
    y1 = np.minimum(y0 + 1, h - 1)
    a = arr[y0, x0] * (1 - fx) + arr[y0, x1] * fx
    b = arr[y1, x0] * (1 - fx) + arr[y1, x1] * fx
    return a * (1 - fy) + b * fy


def grid_error(z, grid):
    """How far the 0.25 deg grid falls from the 1' source, measured, not assumed.

    This is the number that goes beside every reading the pointer shows: the
    median and the 95th percentile of |grid − source| over 20,000 random points,
    land and sea separately, because a coarse grid errs very differently in the
    Himalaya and in the abyssal plain.
    """
    rng = np.random.default_rng(0)
    lats = rng.uniform(-89.9, 89.9, 20000)
    lons = rng.uniform(-179.9, 179.9, 20000)
    truth = sample_many(z, lats, lons, 1.0 / 60.0, 0.0)
    guess = sample_many(grid.astype(np.float32), lats, lons, 180.0 / grid.shape[0], 0.5)
    err = np.abs(guess - truth)
    land = truth > 0
    out = {}
    for name, mask in (("all", np.ones_like(land)), ("land", land), ("sea", ~land)):
        e = err[mask]
        out[name] = {"median_abs_m": round(float(np.median(e)), 1),
                     "p95_abs_m": round(float(np.percentile(e, 95)), 1),
                     "max_abs_m": round(float(e.max()), 1),
                     "points": int(mask.sum())}
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--source", required=True, help="ETOPO1 GeoTIFF, 21600x10800")
    ap.add_argument("--out", default="assets")
    args = ap.parse_args()
    if not os.path.isfile(args.source):
        sys.exit(f"build-terrain: no such source: {args.source}")
    os.makedirs(args.out, exist_ok=True)
    t0 = time.time()

    print("reading", args.source, flush=True)
    z = load_grid(args.source)
    print(f"  grid {z.shape[::-1]} cells, {z.min()} .. {z.max()} m, {time.time()-t0:.1f}s", flush=True)

    print("hillshade at 1 arc-minute", flush=True)
    shade = hillshade(z)
    print(f"  done in {time.time()-t0:.1f}s", flush=True)

    print(f"downsampling to {TEX_W}x{TEX_H}", flush=True)
    shade_tex = box_down(shade, TEX_W, TEX_H)
    del shade
    z_tex = box_down(z, TEX_W, TEX_H)
    tex = np.empty((TEX_H, TEX_W, 3), dtype=np.uint8)
    tex[..., 0] = np.clip(shade_tex * 127.0 + 128.0, 0, 255).round().astype(np.uint8)
    tex[..., 1] = np.clip(np.sqrt(np.clip(-z_tex, 0, DEPTH_SCALE) / DEPTH_SCALE) * 255.0,
                          0, 255).round().astype(np.uint8)
    tex[..., 2] = np.clip(np.sqrt(np.clip(z_tex, 0, ELEV_SCALE) / ELEV_SCALE) * 255.0,
                          0, 255).round().astype(np.uint8)
    del shade_tex, z_tex
    terrain = os.path.join(args.out, "terrain.png")
    Image.fromarray(tex, mode="RGB").save(terrain, optimize=True)
    print(f"  {terrain}: {os.path.getsize(terrain)/1e6:.2f} MB", flush=True)

    print(f"query grid {GRID_W}x{GRID_H} (0.25 deg, 1' sample at each cell centre)", flush=True)
    grid = centre_sample(z, GRID_W, GRID_H).astype(np.int16)
    dem = os.path.join(args.out, "dem025.bin")
    with open(dem + ".tmp", "wb") as fh:
        fh.write(grid.astype("<i2").tobytes())
    os.replace(dem + ".tmp", dem)

    controls = []
    for name, lat, lon, expected in CONTROL_POINTS:
        controls.append({"name": name, "lat": lat, "lon": lon,
                         "source_1min_m": round(sample(z, lat, lon), 1),
                         "expected": expected,
                         "grid_025deg_m": int(grid[int((90 - lat) / 180 * GRID_H) % GRID_H,
                                                   int((lon + 180) / 360 * GRID_W) % GRID_W])})

    report = {
        "source": os.path.basename(args.source),
        "cells": list(z.shape[::-1]),
        "range_m": [int(z.min()), int(z.max())],
        "texture": {"file": os.path.basename(terrain), "size": [TEX_W, TEX_H],
                    "bytes": os.path.getsize(terrain), "sha256": sha256(terrain),
                    "channels": {"R": "hillshade, 128 = flat, sea = 128",
                                 "G": f"depth_m = {DEPTH_SCALE:.0f}*t^2",
                                 "B": f"elev_m = {ELEV_SCALE:.0f}*t^2"}},
        "grid": {"file": os.path.basename(dem), "size": [GRID_W, GRID_H], "dtype": "int16 LE",
                 "bytes": os.path.getsize(dem), "sha256": sha256(dem),
                 "cell": "1 arc-minute sample at the cell centre (not an average: "
                         "a 0.25 deg mean is not a point elevation)"},
        "vertical_reference": "mean sea level (~geoid), not the WGS84 ellipsoid",
        "grid_error_vs_source": grid_error(z, grid),
        "control_points": controls,
        "built_at_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "build_seconds": round(time.time() - t0, 1),
    }
    with open(os.path.join(args.out, "terrain.build.json"), "w") as fh:
        json.dump(report, fh, indent=2)
        fh.write("\n")

    print(json.dumps({"terrain_mb": round(report["texture"]["bytes"]/1e6, 2),
                      "grid_mb": round(report["grid"]["bytes"]/1e6, 2),
                      "seconds": report["build_seconds"],
                      "control_points": controls}, indent=1))


if __name__ == "__main__":
    main()
