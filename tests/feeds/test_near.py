"""--near: the circle the bar pill counts.

The count and the nearest list must be computed in the helper, not in QML: the
pill may not parse the catalogue nor walk 10,240 rows on the GUI thread.
"""

import json
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
FEED = ROOT / "feeds" / "globefy-feed-radio"

# São Paulo as the centre; the others sit at known bearings and distances.
CENTRE = (-23.55, -46.63)
STATIONS = [
    ("Norte", -22.65, -46.63, 1),      # ~100 km due north
    ("Leste", -23.55, -45.63, 2),      # ~102 km due east
    ("Longe", -20.00, -46.63, 3),      # ~395 km north
    ("Sul", -24.45, -46.63, 4),        # ~100 km due south
]


def run_feed(radius_km, records=None, split=False):
    tmp = Path(tempfile.mkdtemp(prefix="globefy-near-"))
    src = tmp / "raw.json"
    rows = records if records is not None else [
        {"name": n, "country": "Brazil", "countrycode": "BR", "geo_lat": la,
         "geo_long": lo, "codec": "MP3", "bitrate": 128,
         "url_resolved": f"https://example.org/{n}.mp3", "votes": 1,
         "clickcount": c, "lastcheckok": 1}
        for n, la, lo, c in STATIONS
    ]
    src.write_text(json.dumps(rows))
    out = tmp / "out"
    out.mkdir()
    near = f"{CENTRE[0]},{CENTRE[1]},{radius_km}"
    flag = ["--near", near] if split else [f"--near={near}"]
    proc = subprocess.run(
        [str(FEED), "--in", str(src), "--out-dir", str(out), "--rev", "1",
         "--source", "radio-browser", "--keep-input", *flag],
        capture_output=True, text=True, cwd=ROOT, timeout=120,
    )
    return proc


class NearBlock(unittest.TestCase):
    def test_counts_only_what_is_inside_the_circle(self):
        proc = run_feed(120)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        near = json.loads(proc.stdout)["near"]
        self.assertEqual(near["count"], 3, "three of the four stations are within 120 km")
        self.assertEqual(near["km"], 120.0)
        self.assertAlmostEqual(near["lat"], CENTRE[0], places=4)

    def test_the_nearest_come_first_and_say_how_far(self):
        near = json.loads(run_feed(120).stdout)["near"]
        names = [r["name"] for r in near["nearest"]]
        self.assertEqual(names[0] in ("Norte", "Sul"), True)
        distances = [r["km"] for r in near["nearest"]]
        self.assertEqual(distances, sorted(distances), "nearest list must be ordered")
        self.assertTrue(all(95 <= d <= 105 for d in distances), distances)

    def test_bearings_are_clockwise_from_north(self):
        near = json.loads(run_feed(120).stdout)["near"]
        by_name = {r["name"]: r["brg"] for r in near["nearest"]}
        self.assertLess(min(abs(by_name["Norte"] - 0), abs(by_name["Norte"] - 360)), 1)
        self.assertAlmostEqual(by_name["Leste"], 90, delta=1)
        self.assertAlmostEqual(by_name["Sul"], 180, delta=1)

    def test_the_two_token_form_survives_a_negative_latitude(self):
        """Before 3.13 argparse refuses `--near -23.5,...`; the feeder joins it."""
        proc = run_feed(120, split=True)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(json.loads(proc.stdout)["near"]["count"], 3)

    def test_a_small_radius_finds_nothing_and_says_zero(self):
        near = json.loads(run_feed(5).stdout)["near"]
        self.assertEqual(near["count"], 0)
        self.assertEqual(near["nearest"], [])

    def test_the_summary_stays_small_with_the_near_block(self):
        proc = run_feed(400)
        self.assertLess(len(proc.stdout.encode()), 8192)

    def test_a_malformed_near_is_refused(self):
        tmp = Path(tempfile.mkdtemp(prefix="globefy-near-bad-"))
        src = tmp / "raw.json"
        src.write_text("[]")
        for spec in ("1,2", "a,b,c", "999,0,10", "0,0,0", "0,0,-5"):
            proc = subprocess.run(
                [str(FEED), "--in", str(src), "--out-dir", str(tmp), "--rev", "1",
                 "--source", "x", "--keep-input", "--near", spec],
                capture_output=True, text=True, cwd=ROOT, timeout=120,
            )
            self.assertEqual(proc.returncode, 2, f"{spec} should be refused")
            self.assertFalse(json.loads(proc.stdout)["ok"], spec)


if __name__ == "__main__":
    unittest.main()
