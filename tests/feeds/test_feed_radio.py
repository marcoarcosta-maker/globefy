"""S1 radio feeder contract tests (Python 3 stdlib only, no network)."""

import json
import math
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
FEED = ROOT / "feeds" / "globefy-feed-radio"
FIXTURE = ROOT / "tests" / "feeds" / "fixtures" / "stations-messy.json"

PPM_HEADER = b"P6\n256 200\n255\n"
DENSITY_HEADER = b"P6\n360 180\n255\n"
MAXVAL = 16777215


def run_feed(in_path, out_dir, *, rev=1, source="radio-browser", extra=()):
    """Run the feeder as a process and return the CompletedProcess."""
    cmd = [
        sys.executable, str(FEED),
        "--in", str(in_path),
        "--out-dir", str(out_dir),
        "--rev", str(rev),
        "--source", source,
        *[str(a) for a in extra],
    ]
    return subprocess.run(cmd, capture_output=True, text=True, cwd=ROOT, timeout=120)


def write_records(path, records):
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(records, fh, ensure_ascii=False)


def record(name, url, lat=0.0, lon=0.0, clicks=1, votes=1, **kw):
    data = {
        "name": name, "country": "Brazil", "countrycode": "BR",
        "geo_lat": lat, "geo_long": lon, "codec": "MP3", "bitrate": 128,
        "url_resolved": url, "votes": votes, "clickcount": clicks,
        "lastcheckok": 1,
    }
    data.update(kw)
    return data


def texel(blob, x, y, width=256, header=b"P6\n256 200\n255\n"):
    i = len(header) + (y * width + x) * 3
    return (blob[i] << 16) | (blob[i + 1] << 8) | blob[i + 2]


def density_texel(blob, x, y):
    i = len(DENSITY_HEADER) + (y * 360 + x) * 3
    return blob[i:i + 3]


def field(blob, k, row):
    b, c = divmod(k, 256)
    return texel(blob, c, 5 * b + row)


class FixtureTest(unittest.TestCase):
    """One real run against the deliberately messy 48-record fixture."""

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix="s1-fixture-")
        cls.out = os.path.join(cls.tmp, "out")
        cls.proc = run_feed(FIXTURE, cls.out)
        if cls.proc.returncode != 0:
            raise AssertionError(
                "feeder failed: rc=%s stdout=%r stderr=%r"
                % (cls.proc.returncode, cls.proc.stdout, cls.proc.stderr)
            )
        cls.summary = json.loads(cls.proc.stdout.strip())
        with open(os.path.join(cls.out, "meta.json"), encoding="utf-8") as fh:
            cls.meta = json.load(fh)
        with open(os.path.join(cls.out, "radio.ppm"), "rb") as fh:
            cls.ppm = fh.read()
        with open(os.path.join(cls.out, "radio-density.ppm"), "rb") as fh:
            cls.density = fh.read()

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def index(self, name):
        return self.meta["name"].index(name)

    def test_ppm_header_and_exact_byte_length(self):
        self.assertTrue(self.ppm.startswith(PPM_HEADER))
        self.assertEqual(len(self.ppm), len(PPM_HEADER) + 256 * 200 * 3)
        self.assertTrue(self.density.startswith(DENSITY_HEADER))
        self.assertEqual(len(self.density), len(DENSITY_HEADER) + 360 * 180 * 3)

    def test_latitude_decodes_within_a_thousandth_of_a_degree(self):
        k = 0
        raw = field(self.ppm, k, 0)
        decoded = raw / MAXVAL * 180.0 - 90.0
        self.assertAlmostEqual(decoded, self.meta["lat"][k], delta=0.001)

    def test_longitude_and_rank_decode(self):
        k = 3
        raw_lon = field(self.ppm, k, 1)
        decoded = (raw_lon / MAXVAL * 360.0) - 180.0
        self.assertAlmostEqual(decoded, self.meta["lon"][k], delta=0.001)
        raw_rank = field(self.ppm, k, 3)
        self.assertEqual(raw_rank, round(k / 65535 * MAXVAL))
        self.assertEqual(self.meta["rank"][k], k)

    def test_fixture_duplicate_is_refused_once(self):
        # Two records share this URL: one has no coordinates but more clicks,
        # the other is placeable. De-duplication keeps the placeable one, so the
        # stream stays on the map instead of vanishing when the other is dropped.
        url = "https://example.org/a.mp3"
        self.assertEqual(self.meta["url"].count(url), 1)
        self.assertIn("Duplicada do exemplo", self.meta["name"])
        self.assertNotIn("Sem Geo", self.meta["name"])
        self.assertEqual(self.summary["n"], 44)
        self.assertEqual(self.summary["dropped"], 4)
        self.assertEqual(self.summary["n"] + self.summary["dropped"], 48,
                         "every record of the fixture is either kept or refused")

    def test_broken_station_lastcheckok_zero_is_dropped(self):
        self.assertNotIn("Quebrada", self.meta["name"])
        self.assertNotIn("https://example.org/d.mp3", self.meta["url"])

    def test_missing_geo_is_dropped_and_counted_as_no_geo(self):
        self.assertNotIn("Sem Geo", self.meta["name"])
        self.assertEqual(self.summary["noGeo"], 1)
        self.assertEqual(self.summary["withGeo"], self.summary["n"])

    def test_latitude_999_is_dropped(self):
        self.assertNotIn("Latitude inválida", self.meta["name"])
        self.assertNotIn("https://example.org/b.mp3", self.meta["url"])

    def test_bitrate_string_is_parsed_as_number(self):
        k = self.index("Bitrate texto")
        self.assertEqual(self.meta["kbps"][k], 128)
        self.assertEqual(field(self.ppm, k, 2) >> 8, 128)

    def test_control_characters_and_html_tag_are_removed(self):
        self.assertIn("Controle Ataque", self.meta["name"])
        bad = [n for n in self.meta["name"] if "<img" in n or "\x07" in n or "\u202e" in n]
        self.assertEqual(bad, [])

    def test_long_name_is_capped_at_48_characters(self):
        name = self.meta["name"][self.index("X" * 48)]
        self.assertEqual(len(name), 48)

    def test_hls_and_https_flags_are_set(self):
        k = self.index("Controle Ataque")
        self.assertEqual(field(self.ppm, k, 2) & 0xFF, 0b0101)  # HLS + published, http
        k0 = 0
        self.assertEqual(field(self.ppm, k0, 2) & 0xFF, 0b0011)  # https + published
        for k in range(self.summary["n"]):
            self.assertEqual(field(self.ppm, k, 2) & 0b1000, 0)  # no failed check kept
            self.assertEqual(field(self.ppm, k, 2) & 0xF0, 0)     # reserved flag bits
            self.assertEqual(self.meta["est"][k], 0)
            self.assertEqual(field(self.ppm, k, 2) & 0x01, 1)     # published coordinates

    def test_reserved_row_and_unused_slots_are_zero(self):
        for k in range(self.summary["n"]):
            self.assertEqual(field(self.ppm, k, 4), 0)
        for k in range(self.summary["n"], 64):
            for row in range(5):
                self.assertEqual(field(self.ppm, k, row), 0)

    def test_density_texture_matches_cell_counts(self):
        counts = {}
        for lat, lon in zip(self.meta["lat"], self.meta["lon"]):
            cell = (
                min(359, max(0, int(lon + 180))),
                min(179, max(0, int(90 - lat))),
            )
            counts[cell] = counts.get(cell, 0) + 1
        occupied = next(iter(counts))
        x, y = occupied
        expected = min(255, round(20 * math.log2(1 + counts[occupied])))
        self.assertEqual(density_texel(self.density, x, y), bytes([expected]) * 3)
        empty = next((cx, cy) for cy in range(180) for cx in range(360) if (cx, cy) not in counts)
        self.assertEqual(density_texel(self.density, *empty), b"\x00\x00\x00")

    def test_summary_is_json_under_8k_and_agrees_with_meta(self):
        self.assertLessEqual(len(self.proc.stdout.strip().encode("utf-8")), 8192)
        self.assertEqual(self.proc.stdout.count("\n"), 1)
        self.assertTrue(self.summary["ok"])
        self.assertEqual(self.summary["rev"], 1)
        self.assertEqual(self.summary["source"], "radio-browser")
        self.assertEqual(self.summary["n"], self.meta["n"])
        self.assertEqual(self.summary["maxRank"], self.meta["n"] - 1)
        self.assertEqual(self.summary["countries"], len(set(c for c in self.meta["cc"] if c)))
        self.assertEqual(self.proc.stderr, "")

    def test_meta_arrays_are_index_aligned_and_sanitised(self):
        for key in ("name", "country", "cc", "url", "codec", "kbps", "lat", "lon", "est", "rank"):
            self.assertEqual(len(self.meta[key]), self.meta["n"], key)
        for name in self.meta["name"]:
            self.assertEqual(name, name.strip())
            self.assertNotIn("<", name)
            self.assertTrue(all(ord(ch) >= 32 or ch == " " for ch in name))
        for lat, lon, est in zip(self.meta["lat"], self.meta["lon"], self.meta["est"]):
            self.assertIsNotNone(lat)
            self.assertIsNotNone(lon)
            self.assertEqual(est, 0)


class CliTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="s1-cli-")
        self.out = os.path.join(self.tmp, "out")
        self.raw = os.path.join(self.tmp, "raw.json")

    def tearDown(self):
        for root, dirs, files in os.walk(self.tmp):
            for d in dirs:
                os.chmod(os.path.join(root, d), 0o700)
        shutil.rmtree(self.tmp, ignore_errors=True)

    def run_it(self, records, extra=()):
        write_records(self.raw, records)
        p = run_feed(self.raw, self.out, extra=extra)
        self.assertEqual(p.returncode, 0, (p.stdout, p.stderr))
        summary = json.loads(p.stdout.strip())
        with open(os.path.join(self.out, "meta.json"), encoding="utf-8") as fh:
            meta = json.load(fh)
        return summary, meta

    def test_duplicate_keeps_higher_clickcount(self):
        recs = [
            record("Low clicks", "https://example.org/dup", clicks=1, votes=999),
            record("High clicks", "https://example.org/dup", clicks=99, votes=0),
        ]
        summary, meta = self.run_it(recs)
        self.assertEqual(summary["n"], 1)
        self.assertEqual(summary["dropped"], 1)
        self.assertEqual(meta["name"], ["High clicks"])

    def test_capacity_keeps_top_records_and_counts_the_rest(self):
        recs = [record("s%d" % i, "https://example.org/%d" % i, clicks=i) for i in range(5)]
        summary, meta = self.run_it(recs, extra=("--capacity", "2"))
        self.assertEqual(meta["name"], ["s4", "s3"])
        self.assertEqual(summary["n"], 2)
        self.assertEqual(summary["dropped"], 3)

    def test_ordering_is_clicks_then_votes_then_name(self):
        recs = [
            record("b", "https://x/1", clicks=5, votes=1),
            record("a", "https://x/2", clicks=5, votes=1),
            record("c", "https://x/3", clicks=5, votes=2),
            record("d", "https://x/4", clicks=4, votes=999),
        ]
        _, meta = self.run_it(recs)
        self.assertEqual(meta["name"], ["c", "a", "b", "d"])

    def test_input_in_out_dir_is_deleted_unless_kept(self):
        os.makedirs(self.out)
        inside = os.path.join(self.out, "inside.json")
        shutil.copyfile(FIXTURE, inside)
        p = run_feed(inside, self.out, extra=("--keep-input",))
        self.assertEqual(p.returncode, 0, p.stdout)
        self.assertTrue(os.path.exists(inside))
        p = run_feed(inside, self.out)
        self.assertEqual(p.returncode, 0, p.stdout)
        self.assertFalse(os.path.exists(inside))

    def test_input_outside_out_dir_is_never_deleted(self):
        self.run_it([record("ok", "https://x/1")])
        self.assertTrue(os.path.exists(self.raw))

    def test_garbage_input_exits_2_without_traceback(self):
        with open(self.raw, "w", encoding="utf-8") as fh:
            fh.write('{"stations": [{"name": ')
        p = run_feed(self.raw, self.out)
        self.assertEqual(p.returncode, 2)
        err = json.loads(p.stdout.strip())
        self.assertFalse(err["ok"])
        self.assertIn("error", err)
        self.assertNotIn("Traceback", p.stdout + p.stderr)

    def test_missing_input_exits_2(self):
        p = run_feed(self.raw, self.out)
        self.assertEqual(p.returncode, 2)
        self.assertFalse(json.loads(p.stdout.strip())["ok"])
        self.assertNotIn("Traceback", p.stdout + p.stderr)

    def test_bad_arguments_exit_2_with_json(self):
        p = subprocess.run([sys.executable, str(FEED), "--in", str(FIXTURE)],
                           capture_output=True, text=True, cwd=ROOT)
        self.assertEqual(p.returncode, 2)
        self.assertFalse(json.loads(p.stdout.strip())["ok"])
        self.assertNotIn("Traceback", p.stdout + p.stderr)

    def test_unwritable_out_dir_exits_3(self):
        os.makedirs(self.out)
        os.chmod(self.out, 0o500)
        write_records(self.raw, [record("ok", "https://x/1")])
        p = run_feed(self.raw, self.out)
        self.assertEqual(p.returncode, 3, (p.stdout, p.stderr))
        self.assertFalse(json.loads(p.stdout.strip())["ok"])
        self.assertNotIn("Traceback", p.stdout + p.stderr)

    def test_out_dir_that_is_a_file_exits_3(self):
        with open(self.out, "w", encoding="utf-8") as fh:
            fh.write("not a directory")
        write_records(self.raw, [record("ok", "https://x/1")])
        p = run_feed(self.raw, self.out)
        self.assertEqual(p.returncode, 3)
        self.assertNotIn("Traceback", p.stdout + p.stderr)

    def test_oversized_input_exits_2_before_parsing(self):
        with open(self.raw, "wb") as fh:
            fh.truncate(16 * 1024 * 1024 + 1)  # sparse, still a 16 MiB+ file
        p = run_feed(self.raw, self.out)
        self.assertEqual(p.returncode, 2)
        self.assertFalse(json.loads(p.stdout.strip())["ok"])

    def test_records_beyond_50000_are_dropped(self):
        recs = [record("s%d" % i, "https://x/%d" % i) for i in range(50001)]
        summary, meta = self.run_it(recs)
        # Texture capacity (10,240) binds before the 50,000-record input cap.
        self.assertEqual(summary["n"], 10240)
        self.assertEqual(summary["dropped"], 50001 - 10240)
        self.assertEqual(len(meta["name"]), 10240)

    def test_rev_and_source_are_echoed(self):
        summary, _ = self.run_it([record("ok", "https://x/1")])
        self.assertEqual(summary["rev"], 1)
        self.assertEqual(summary["source"], "radio-browser")

    def test_stations_wrapper_object_is_accepted(self):
        with open(self.raw, "w", encoding="utf-8") as fh:
            json.dump({"stations": [record("wrapped", "https://x/w")]}, fh)
        p = run_feed(self.raw, self.out)
        self.assertEqual(p.returncode, 0, p.stdout)
        self.assertEqual(json.loads(p.stdout)["n"], 1)

    def test_atomic_writes_leave_no_temp_files(self):
        self.run_it([record("ok", "https://x/1")])
        self.assertEqual(sorted(os.listdir(self.out)),
                         ["meta.json", "radio-density.png", "radio-density.ppm", "radio.ppm"])

    def test_the_density_png_holds_the_same_texels_as_the_ppm(self):
        """The shader samples the PNG because Qt cannot decode PPM; the two must
        never diverge, or the globe and the tests would be describing different
        maps."""
        import struct, zlib
        self.run_it([record("ok", "https://x/1")])
        with open(os.path.join(self.out, "radio-density.ppm"), "rb") as fh:
            ppm = fh.read()
        with open(os.path.join(self.out, "radio-density.png"), "rb") as fh:
            png = fh.read()
        self.assertTrue(png.startswith(b"\x89PNG\r\n\x1a\n"))
        width, height, depth, color = struct.unpack(">IIBB", png[16:26])
        self.assertEqual((width, height, depth, color), (360, 180, 8, 2),
                         "8-bit RGB, the density texture's own geometry")
        # collect IDAT and undo the per-row filter byte (the writer uses 0)
        pos, idat = 8, b""
        while pos < len(png):
            length = struct.unpack(">I", png[pos:pos + 4])[0]
            tag = png[pos + 4:pos + 8]
            body = png[pos + 8:pos + 8 + length]
            if tag == b"IDAT":
                idat += body
            pos += 12 + length
        raw = zlib.decompress(idat)
        rows = []
        stride = width * 3
        for y in range(height):
            start = y * (stride + 1)
            self.assertEqual(raw[start], 0, "filter type must be 0 (None)")
            rows.append(raw[start + 1:start + 1 + stride])
        self.assertEqual(b"".join(rows), ppm[len(DENSITY_HEADER):],
                         "PNG and PPM carry the same pixels")

    def test_empty_array_writes_zeroed_textures(self):
        summary, meta = self.run_it([])
        self.assertEqual(summary["n"], 0)
        self.assertEqual(meta["name"], [])
        with open(os.path.join(self.out, "radio.ppm"), "rb") as fh:
            ppm = fh.read()
        self.assertEqual(ppm, PPM_HEADER + bytes(256 * 200 * 3))

    def test_shebang_and_executable_bit(self):
        with open(FEED, "rb") as fh:
            self.assertEqual(fh.readline(), b"#!/usr/bin/env python3\n")
        self.assertTrue(os.access(FEED, os.X_OK))


if __name__ == "__main__":
    unittest.main()
