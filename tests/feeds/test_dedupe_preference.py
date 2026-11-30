"""De-duplication must keep the record that can actually be shown.

A stream URL appears once in the catalogue. When two records share it, the
popularity rule alone can discard the one with coordinates in favour of a more
clicked one that has none — and since the latter is then dropped for lacking
geo, the stream vanishes from the map. These tests pin the rule: placeable
first, popularity second.
"""

import json
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
FEED = ROOT / "feeds" / "globefy-feed-radio"
URL = "https://example.org/same-stream.mp3"


def record(name, lat, lon, clicks, votes=1):
    return {
        "name": name, "country": "Brazil", "countrycode": "BR",
        "geo_lat": lat, "geo_long": lon, "codec": "MP3", "bitrate": 128,
        "url_resolved": URL, "votes": votes, "clickcount": clicks, "lastcheckok": 1,
    }


class DedupePreference(unittest.TestCase):
    def run_feed(self, records):
        tmp = Path(tempfile.mkdtemp(prefix="globefy-dedupe-"))
        src = tmp / "raw.json"
        src.write_text(json.dumps(records))
        out = tmp / "out"
        out.mkdir()
        proc = subprocess.run(
            [str(FEED), "--in", str(src), "--out-dir", str(out), "--rev", "1",
             "--source", "radio-browser", "--keep-input"],
            capture_output=True, text=True, cwd=ROOT, timeout=120,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        summary = json.loads(proc.stdout)
        meta = json.loads((out / "meta.json").read_text())
        return summary, meta

    def test_placeable_duplicate_beats_a_more_popular_unplaceable_one(self):
        summary, meta = self.run_feed([
            record("Sem coordenadas", None, None, clicks=999),
            record("Com coordenadas", -23.55, -46.63, clicks=1),
        ])
        self.assertEqual(summary["n"], 1, "the stream must survive once")
        self.assertEqual(meta["name"][0], "Com coordenadas")
        self.assertAlmostEqual(meta["lat"][0], -23.55, places=3)

    def test_popularity_still_decides_between_two_placeable_records(self):
        summary, meta = self.run_feed([
            record("Menos popular", -23.55, -46.63, clicks=1),
            record("Mais popular", -22.90, -43.20, clicks=50),
        ])
        self.assertEqual(summary["n"], 1)
        self.assertEqual(meta["name"][0], "Mais popular")

    def test_the_refused_duplicate_is_counted_as_dropped(self):
        summary, _ = self.run_feed([
            record("Com coordenadas", -23.55, -46.63, clicks=1),
            record("Duplicada", -22.90, -43.20, clicks=5),
        ])
        self.assertEqual(summary["dropped"], 1, "one record of the pair is refused")
        self.assertEqual(summary["n"] + summary["dropped"], 2)


if __name__ == "__main__":
    unittest.main()
