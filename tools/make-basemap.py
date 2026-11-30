#!/usr/bin/env python3
"""make-basemap: the flat base map the globe shader samples.

    tools/make-basemap.py --out assets/basemap.png

Corte 1 does not need Natural Earth yet: the ETOPO1 relief texture Globefy
already ships carries the land/sea boundary in its blue channel, so the first
base map is derived from our own asset — no download, no new licence.

Output: 2048 x 1024, RGB, no alpha (Qt premultiplies alpha on upload and would
corrupt a data channel). Equirectangular, u = (lon + 180)/360, v = (90 - lat)/180.

  R = land mask (255 land, 0 sea); the shader turns the edge into an antialiased
      coastline with fwidth()
  G = ice sheets and permanent snow (high latitude or very high ground), so the
      first render is not uniformly green
  B = reserved (0)

The real Natural Earth coast and the political borders arrive in corte 2, from
tools/build-basemap.py, which needs the shapefiles.
"""

import argparse
import os

import numpy as np
from PIL import Image
from PIL.Image import Resampling

W, H = 2048, 1024
Image.MAX_IMAGE_PIXELS = None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--terrain", default="assets/terrain.png")
    ap.add_argument("--out", default="assets/basemap.png")
    args = ap.parse_args()

    tex = Image.open(args.terrain).convert("RGB")
    elev = np.asarray(tex, dtype=np.float32)[..., 2] / 255.0     # 6000*t^2
    height_m = 6000.0 * elev * elev

    small = np.asarray(tex.resize((W, H), Resampling.BOX), dtype=np.float32)
    h = 6000.0 * (small[..., 2] / 255.0) ** 2

    land = (h > 0).astype(np.uint8) * 255

    lats = 90.0 - (np.arange(H) + 0.5) * (180.0 / H)
    ice = ((np.abs(lats)[:, None] > 60.0) & (h > 0)) | (h > 4500.0) | ((np.abs(lats)[:, None] > 45.0) & (h > 2500.0))
    ice = ice.astype(np.uint8) * 255

    out = np.empty((H, W, 3), dtype=np.uint8)
    out[..., 0] = land
    out[..., 1] = ice
    out[..., 2] = 0

    Image.fromarray(out, mode="RGB").save(args.out, optimize=True)
    print("%s: %dx%d, %.2f MB, terra em %.1f%% dos texels"
          % (args.out, W, H, os.path.getsize(args.out) / 1e6, (land > 0).mean() * 100))
    del height_m


if __name__ == "__main__":
    main()
