"""Checks on the shipped elevation artefacts.

These are physical assertions, not a snapshot of one build: they hold for any
ETOPO1 rebuild, and they are what stops a corrupted texture from shipping
quietly. Run with `python3 -m unittest discover -s tests -t .`.
"""

import json
import os
import struct
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ASSETS = os.path.join(ROOT, "assets")
GRID_W, GRID_H = 1440, 720

try:
    import PIL  # noqa: F401
    HAVE_PIL = True
except Exception:
    HAVE_PIL = False


class TerrainAssets(unittest.TestCase):
    def setUp(self):
        self.png = os.path.join(ASSETS, "terrain.png")
        self.dem = os.path.join(ASSETS, "dem025.bin")
        self.report = os.path.join(ASSETS, "terrain.build.json")

    def test_files_exist(self):
        for p in (self.png, self.dem, self.report):
            self.assertTrue(os.path.isfile(p), p)

    @unittest.skipUnless(HAVE_PIL, "Pillow is a build-time dependency, not a CI one")
    def test_texture_is_rgb_without_alpha(self):
        from PIL import Image
        im = Image.open(self.png)
        self.assertEqual(im.size, (3072, 1536))
        self.assertEqual(im.mode, "RGB", "data textures must have no alpha channel")
        self.assertLess(os.path.getsize(self.png), 5_000_000, "texture grew past the 5 MB budget")

    def test_grid_is_int16_and_the_right_size(self):
        size = os.path.getsize(self.dem)
        self.assertEqual(size, GRID_W * GRID_H * 2, "dem025.bin must be 1440x720 int16")

    def _grid(self):
        with open(self.dem, "rb") as fh:
            raw = fh.read()
        return struct.unpack("<%dh" % (GRID_W * GRID_H), raw)

    def test_grid_extremes_look_like_the_earth(self):
        v = self._grid()
        # A 0.25 deg centre sample never lands on a summit: the highest cell
        # centre is ~6,800 m even though the source grid reaches 8,271 m. That
        # understatement is why S3 fetches a 1' tile when the user zooms in.
        self.assertGreaterEqual(max(v), 6000, "no high ground: source or encoding is wrong")
        self.assertLessEqual(max(v), 7500, "a centre sample cannot hold the true summit")
        self.assertLessEqual(min(v), -10000, "no trench: source or encoding is wrong")

    def _at(self, lat, lon):
        row = int((90.0 - lat) / 180.0 * GRID_H)
        col = int((lon + 180.0) / 360.0 * GRID_W)
        return self._grid()[row * GRID_W + col]

    def test_control_points_within_physical_tolerance(self):
        # 0.25 deg samples, so the tolerance is physical, not exact.
        cases = [
            ("Lake Titicaca", -15.8, -69.4, 3700, 3900),
            ("Dead Sea", 31.5, 35.47, -450, -280),
            ("Challenger Deep", 11.3733, 142.5917, -11000, -9500),
            ("Atlantic abyssal", -30.0, -20.0, -5500, -4000),
        ]
        for name, lat, lon, lo, hi in cases:
            value = self._at(lat, lon)
            self.assertTrue(lo <= value <= hi, f"{name}: {value} m outside [{lo}, {hi}]")

    def test_hashes_in_the_report_match_the_files(self):
        import hashlib
        with open(self.report) as fh:
            rep = json.load(fh)
        self.assertEqual(rep["texture"]["size"], [3072, 1536])
        self.assertEqual(rep["grid"]["size"], [GRID_W, GRID_H])
        for key, path in (("texture", self.png), ("grid", self.dem)):
            with open(path, "rb") as fh:
                h = hashlib.sha256(fh.read()).hexdigest()
            self.assertEqual(h, rep[key]["sha256"], f"{path} does not match its recorded hash")

    def test_control_points_are_inside_their_cells(self):
        # The 1' samples recorded by the build must agree with the grid within
        # one cell of relief; a mismatch means the grid is not the same source.
        with open(self.report) as fh:
            rep = json.load(fh)
        for point in rep["control_points"]:
            grid = self._at(point["lat"], point["lon"])
            self.assertLess(abs(grid - point["grid_025deg_m"]), 400,
                            f"{point['name']}: report says {point['grid_025deg_m']}, grid says {grid}")


class DistanceFieldTest(unittest.TestCase):
    """The divisions layer is a distance field; if the field lies, the map lies.

    The first version added no cost to horizontal neighbours, so distance spread
    for free and a one-texel line came out 46 texels wide — a band, not a line.
    """

    def _build(self, size=64):
        import importlib.util
        path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                            "tools", "build-divisions.py")
        spec = importlib.util.spec_from_file_location("build_divisions", path)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        return mod

    def test_a_single_line_is_a_cone_not_a_plateau(self):
        import numpy as np
        mod = self._build()
        mask = np.zeros((64, 64), dtype=bool)
        mask[32, :] = True                      # one horizontal line across
        field = mod.distance_field(mask)
        self.assertEqual(field.shape, (64, 64))
        # On the line: zero. One texel away: one step, not zero.
        self.assertEqual(int(field[32, 10]), 0)
        step = 255.0 / mod.MAXD
        for d in (1, 2, 4):
            got = int(field[32 - d, 10])
            self.assertAlmostEqual(got, d * step, delta=step * 0.6,
                                   msg=f"at {d} texels the field reads {got}, expected ~{d * step:.0f}")


    def test_the_shipped_field_is_a_cone_and_not_a_plateau(self):
        """The file, not just the function: a stale or clobbered build must fail here.

        A proper field has many levels and few zeros; the broken version had a
        46-texel flat zero band, and a late-running old build could overwrite a
        good file without anyone noticing.
        """
        import numpy as np
        from PIL import Image
        here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        img = Image.open(os.path.join(here, "assets", "divisions-states.png"))
        self.assertEqual(img.size, (8192, 4096))
        a = np.asarray(img)
        levels = len(np.unique(a))
        self.assertGreater(levels, 100, f"only {levels} distinct values: this is not a distance field")
        window = a[2300:2500, 2900:3100]
        self.assertLess((window == 0).mean(), 0.35,
                        "zero covers too much of the sample: the field is flat, not a cone")
        self.assertGreater((window > 200).mean(), 0.10,
                           "far from any line the field should saturate")

    def test_distance_stops_at_the_cap(self):
        import numpy as np
        mod = self._build()
        mask = np.zeros((64, 64), dtype=bool)
        mask[32, :] = True
        field = mod.distance_field(mask)
        # 32 texels away, past the 16-texel cap: saturated, and it must not have
        # wrapped round to the other side of the array.
        self.assertEqual(int(field[0, 5]), 255, "beyond the cap the field is saturated")
        self.assertEqual(int(field[32, 5]), 0, "on the line the distance is zero")


if __name__ == "__main__":
    unittest.main()
