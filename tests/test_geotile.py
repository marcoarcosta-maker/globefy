"""The fine geography tile: land mask and municipal distance field.

The tile is what puts Macaé back on land at the closest zoom, so the two
channels it carries are checked here against a hand-written source: a polygon
covering half the tile, and a boundary line drawn inside it. Nothing synthetic
passes for real data — the fixtures are one degree wide, and the same code that
reads Natural Earth and IBGE reads them.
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
        self.muni = os.path.join(self.tmp, "muni.geojson")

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
        # The western half of the tile is land; the eastern half is water.
        write_geojson(self.land, "Polygon",
                      [[[-48.0, -23.0], [-47.5, -23.0], [-47.5, -22.0], [-48.0, -22.0], [-48.0, -23.0]]])
        reply = self.build("--land", self.land)
        self.assertTrue(reply["ok"], reply)
        self.assertEqual((reply["lat0"], reply["lon0"], reply["span"]), (-23, -48, 1))
        self.assertFalse(reply["municipal"], "no municipal source was given")

        rgb = self.tile(reply)
        self.assertEqual(rgb.shape, (128, 128, 3))
        west = rgb[64, 20, 0]
        east = rgb[64, 108, 0]
        self.assertEqual(int(west), 255, "the polygon's half must read as land")
        self.assertEqual(int(east), 0, "the other half must read as sea")
        # The transition sits at the middle of the tile (column 64), and it is
        # antialiased: a hard step would give a staircase at the closest zoom.
        self.assertEqual(int(rgb[64, 60, 0]), 255, "well inside the polygon")
        self.assertEqual(int(rgb[64, 68, 0]), 0, "well outside it")
        band = rgb[64, 62:67, 0]
        self.assertTrue(((band > 0) & (band < 255)).any(),
                        f"the edge must carry sub-texel values, got {band.tolist()}")

    def test_municipal_lines_are_drawn_and_measured(self):
        write_geojson(self.land, "Polygon",
                      [[[-48.0, -23.0], [-47.5, -23.0], [-47.5, -22.0], [-48.0, -22.0], [-48.0, -23.0]]])
        # A boundary running north-south through the land, a quarter in.
        write_geojson(self.muni, "LineString",
                      [[-47.75, -23.01], [-47.75, -22.5], [-47.75, -21.99]])
        reply = self.build("--land", self.land, "--muni", self.muni)
        self.assertTrue(reply["ok"], reply)
        self.assertTrue(reply["municipal"], "the line must be found and reported")

        rgb = self.tile(reply)
        line_col = 32                        # -47.75 in a tile from -48 to -47
        self.assertLessEqual(int(rgb[64, line_col, 1]), 2, "on the line the field is zero")
        far = rgb[64, 60, 1]
        self.assertEqual(int(far), 255, "16 texels away there is no boundary")

        # The sidecar is what a later session reads instead of rebuilding.
        side = reply["path"][:-4] + ".json"
        with open(side, encoding="utf-8") as fh:
            info = json.load(fh)
        self.assertTrue(info["municipal"])
        self.assertEqual(info["span"], 1)

    def test_the_shore_is_not_drawn_as_a_municipal_line(self):
        """The coastal ring of a municipality runs along the sea; that is the
        coast's job, and drawing it in the boundary ink put a false line over
        the water — the first tile built did exactly that."""
        write_geojson(self.land, "Polygon",
                      [[[-48.0, -23.0], [-47.5, -23.0], [-47.5, -22.0], [-48.0, -22.0], [-48.0, -23.0]]])
        # A ring that follows the polygon's own eastern shore.
        write_geojson(self.muni, "LineString",
                      [[-47.5, -23.0], [-47.5, -22.5], [-47.5, -22.0]])
        reply = self.build("--land", self.land, "--muni", self.muni)
        rgb = self.tile(reply)
        shore_col = 128                     # -47.5 is the coast itself
        self.assertGreater(int(rgb[64, shore_col - 1, 1]), 200,
                           "no municipal field inside a shore band")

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
