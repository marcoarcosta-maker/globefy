"""The fine geography tile: the land mask.

The tile is what puts Macaé back on land at the closest zoom, so its single
channel is checked here against a hand-written source: a polygon covering half
the tile. Nothing synthetic passes for real data — the fixture is one degree
wide, and the same code that reads Natural Earth reads it.

The municipal distance field that lived in the G channel was removed by the
owner on 2026-11-30; the three tests that pinned it went with it.
"""

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

import numpy as np
from PIL import Image

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BUILDER = os.path.join(ROOT, "tools", "build-geo-tile.py")


def write_geojson(path, kind, coords):
    doc = {"type": "FeatureCollection",
           "features": [{"type": "Feature", "properties": {},
                         "geometry": {"type": kind, "coordinates": coords}}]}
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(doc, fh)


class GeoTileTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="globefy-geotile-")
        self.out = os.path.join(self.tmp, "tiles")
        # The tile under test: lat0 = -23, lon0 = -48, one degree square.
        self.land = os.path.join(self.tmp, "land.geojson")

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def build(self, *extra):
        proc = subprocess.run(
            [sys.executable, BUILDER, "-22.5", "-47.5", "--span", "1",
             "--size", "128", "--out", self.out, *extra],
            capture_output=True, text=True, timeout=120,
        )
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        return json.loads(proc.stdout.strip().splitlines()[-1])

    def tile(self, reply):
        img = Image.open(reply["path"]).convert("RGB")
        return np.asarray(img).astype(np.uint8)

    def test_land_is_land_and_sea_is_sea(self):
        # Land in the west, water in the east, with an edge that slants: a
        # vertical edge landing exactly on a texel boundary would give 0 or 255
        # and nothing between, which is correct and proves nothing about the
        # antialiasing. The slant covers texels partially, as every real coast
        # does.
        write_geojson(self.land, "Polygon",
                      [[[-48.0, -23.0], [-47.5, -23.0], [-47.3, -22.0], [-48.0, -22.0], [-48.0, -23.0]]])
        reply = self.build("--land", self.land)
        self.assertTrue(reply["ok"], reply)
        self.assertEqual((reply["lat0"], reply["lon0"], reply["span"]), (-23, -48, 1))

        rgb = self.tile(reply)
        self.assertEqual(rgb.shape, (128, 128, 3))
        self.assertEqual(int(rgb[64, 20, 0]), 255, "the polygon's side must read as land")
        self.assertEqual(int(rgb[64, 118, 0]), 0, "the other side must read as sea")
        partial = ((rgb[:, :, 0] > 0) & (rgb[:, :, 0] < 255))
        self.assertGreater(int(partial.sum()), 40,
                           "the slanted edge must carry sub-texel coverage, or the "
                           "coast steps in texel-sized stairs at the closest zoom")
        # The file is 8-bit grayscale: the three channels mirror the mask. The
        # shader reads R, and the equality is what a grayscale decode gives.
        self.assertTrue((rgb[:, :, 1] == rgb[:, :, 0]).all())
        self.assertTrue((rgb[:, :, 2] == rgb[:, :, 0]).all())

    def test_an_edge_starts_on_its_own_row_and_not_before(self):
        """The scanline counts an edge on the rows where ymin <= y+0.5 < ymax.

        Counting it one row early gives that row an extra crossing at a wrong x,
        the pairing inverts and the row reads inside-out — the map came out
        striped at zoom, the owner's "arranhões", while every point check passed.
        Here the polygon's top edge falls at row 12.8: row 10 must be sea.
        """
        # The tile is one degree from -23 to -22; this rectangle covers
        # -22.9..-22.1, i.e. rows 12.8 to 115.2 of 128.
        write_geojson(self.land, "Polygon",
                      [[[-48.0, -22.9], [-47.0, -22.9], [-47.0, -22.1], [-48.0, -22.1], [-48.0, -22.9]]])
        reply = self.build("--land", self.land)
        self.assertTrue(reply["ok"], reply)
        mask = self.tile(reply)[:, :, 0]
        self.assertEqual(int(mask[10, :].max()), 0, "above the polygon: sea, all of it")
        # Row 12 is the one that catches it: the edge has not started (12.5 < 12.8),
        # so the row is sea. Counting it early gives 127 here — half the tile — and
        # that, repeated at every vertex of a coastline, is the striping.
        self.assertEqual(int(mask[12, :].max()), 0, "the row the edge has not reached yet")
        self.assertEqual(int(mask[14, :].min()), 255, "inside it: land across the tile")
        self.assertEqual(int(mask[120, :].max()), 0, "below it: sea again")

    def test_a_tile_of_open_sea_is_built_and_says_sea(self):
        # Land somewhere else entirely: this tile is water.
        write_geojson(self.land, "Polygon",
                      [[[10.0, 10.0], [11.0, 10.0], [11.0, 11.0], [10.0, 11.0], [10.0, 10.0]]])
        reply = self.build("--land", self.land)
        self.assertTrue(reply["ok"], reply)
        rgb = self.tile(reply)
        self.assertEqual(int(rgb[:, :, 0].max()), 0, "not one texel of land")


if __name__ == "__main__":
    unittest.main()
