#!/usr/bin/env python3
"""build-gazetteer: GeoNames -> assets/gazetteer.bin + assets/regions.json

    tools/build-gazetteer.py [--source DIR] [--min-population 15000]

Why this exists: a person searches for a city, not for a station's name. Typing
"Curitiba" must answer with the stations near Curitiba, and the globe must name the
places it shows. Neither is possible without a place index, and there is none on
the machine; asking a geocoder over the network on every keystroke is both slow
and a look at what the owner types.

Sources, all from GeoNames (https://download.geonames.org/export/dump/), CC BY 4.0
— attribution required, no share-alike, so they may ship in this repository with
NOTICE.md saying where they came from. The download happens here, at build time,
never in the plugin:

  cities15000.txt       populated places above 15 000, with coordinates and population
  admin1CodesASCII.txt  "BR.27" -> "Sao Paulo": the first-level division's name
  countryInfo.txt       "BR" -> "Brazil"

Writes
------
assets/gazetteer.bin, version GFZ3, little-endian:
    "GFZ3" | uint32 count
    per entry: uint8 foldLen | folded name (ASCII, lower case) |
               uint8 nameLen | display name (UTF-8) |
               int32 latE6 | int32 lonE6 | uint32 population |
               char cc[2] | uint8 a1Len | admin1 code (ASCII)
Sorted by folded name, so a prefix is a binary search. The display name is kept
because a header reading "Sao Paulo" is a misspelling of São Paulo.

assets/regions.json: country and first-level names with a label anchor — the
population-weighted centroid of that region's own cities, so the label lands where
people live and not in the middle of an ocean. Longitudes are averaged as vectors,
which is what keeps Russia and Fiji on one side of the antimeridian.
"""

import argparse
import hashlib
import json
import math
import os
import struct
import sys
import urllib.request
import zipfile

BASE = "https://download.geonames.org/export/dump/"
CACHE = os.path.expanduser("~/.cache/globefy/geonames")


def fetch(source_dir, name):
    """The .txt files come zipped in the dump; return the extracted path."""
    os.makedirs(source_dir, exist_ok=True)
    path = os.path.join(source_dir, name)
    if os.path.isfile(path):
        return path
    zpath = os.path.join(source_dir, name + ".zip")
    if not os.path.isfile(zpath):
        print("downloading %s" % (BASE + name + ".zip"), flush=True)
        urllib.request.urlretrieve(BASE + name + ".zip", zpath)
    with zipfile.ZipFile(zpath) as zf:
        zf.extract(name, source_dir)
    return path


def fetch_plain(source_dir, name):
    os.makedirs(source_dir, exist_ok=True)
    path = os.path.join(source_dir, name)
    if not os.path.isfile(path):
        print("downloading %s" % (BASE + name), flush=True)
        urllib.request.urlretrieve(BASE + name, path)
    return path


def fold(name: str) -> str:
    """Lower case, ASCII, no diacritics: 'São Paulo' -> 'sao paulo'."""
    import unicodedata
    out = []
    for ch in name:
        low = ch.lower()
        if ord(low) < 128:
            out.append(low)
            continue
        stripped = "".join(c for c in unicodedata.normalize("NFD", low) if not unicodedata.combining(c))
        out.append(stripped if stripped and ord(stripped[0]) < 128 else "?")
    return "".join(out)


class Acc:
    """Population-weighted centroid, longitude averaged as a vector."""

    __slots__ = ("w", "lat", "sx", "sy")

    def __init__(self):
        self.w = 0.0
        self.lat = 0.0
        self.sx = 0.0
        self.sy = 0.0

    def add(self, lat, lon, pop):
        w = max(1.0, float(pop))
        self.w += w
        self.lat += lat * w
        self.sx += math.cos(math.radians(lon)) * w
        self.sy += math.sin(math.radians(lon)) * w

    def point(self):
        if self.w <= 0:
            return None
        return (round(self.lat / self.w, 4), round(math.degrees(math.atan2(self.sy, self.sx)), 4))


def read_regions(admin1_path, country_path):
    admin1, countries = {}, {}
    with open(country_path, encoding="utf-8") as fh:
        for line in fh:
            if line.startswith("#"):
                continue
            f = line.rstrip("\n").split("\t")
            if len(f) >= 5:
                countries[f[0]] = f[4]
    with open(admin1_path, encoding="utf-8") as fh:
        for line in fh:
            f = line.rstrip("\n").split("\t")
            if len(f) >= 2:
                admin1[f[0]] = f[1]
    return admin1, countries


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--source", default=CACHE)
    ap.add_argument("--min-population", type=int, default=15000)
    ap.add_argument("--out", default=None)
    args = ap.parse_args(argv)

    here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    out = args.out or os.path.join(here, "assets", "gazetteer.bin")
    cities = fetch(args.source, "cities15000.txt")
    admin1_names, country_names = read_regions(
        fetch_plain(args.source, "admin1CodesASCII.txt"),
        fetch_plain(args.source, "countryInfo.txt"))

    acc_country, acc_admin1 = {}, {}
    rows = []
    with open(cities, encoding="utf-8") as fh:
        for line in fh:
            f = line.rstrip("\n").split("\t")
            if len(f) < 15:
                continue
            try:
                pop = int(f[14] or 0)
                lat = float(f[4])
                lon = float(f[5])
            except ValueError:
                continue
            if f[6] != "P" or pop < args.min_population:
                continue
            folded = fold(f[2] or f[1])
            if not folded:
                continue
            cc = (f[8] if len(f) > 8 else "")[:2]
            a1 = f[10] if len(f) > 10 else ""
            rows.append((folded, f[1], lat, lon, pop, cc, a1))
            if cc:
                acc_country.setdefault(cc, Acc()).add(lat, lon, pop)
            if cc and a1:
                acc_admin1.setdefault(cc + "." + a1, Acc()).add(lat, lon, pop)

    # One entry per folded name: the most populous. A search for "springfield"
    # cannot answer with 40 cities, and the biggest one is the honest guess.
    best = {}
    for folded, display, lat, lon, pop, cc, a1 in rows:
        seen = best.get(folded)
        if seen is None or pop > seen[4]:
            best[folded] = (folded, display, lat, lon, pop, cc, a1)
    entries = sorted(best.values(), key=lambda e: e[0])

    blob = bytearray(b"GFZ3")
    blob += struct.pack("<I", len(entries))
    for folded, display, lat, lon, pop, cc, a1 in entries:
        f_raw = folded.encode("ascii", "replace")[:255]
        d_raw = display.encode("utf-8")[:255]
        a_raw = a1.encode("ascii", "replace")[:255]
        blob += struct.pack("<B", len(f_raw)) + f_raw
        blob += struct.pack("<B", len(d_raw)) + d_raw
        blob += struct.pack("<ii", int(round(lat * 1e6)), int(round(lon * 1e6)))
        blob += struct.pack("<I", pop)
        blob += cc.ljust(2).encode("ascii", "replace")[:2]
        blob += struct.pack("<B", len(a_raw)) + a_raw

    tmp = out + ".tmp"
    with open(tmp, "wb") as fh:
        fh.write(blob)
        fh.flush()
        os.fsync(fh.fileno())
    os.replace(tmp, out)

    regions = {"countries": {}, "admin1": {}}
    for cc, acc in acc_country.items():
        p, name = acc.point(), country_names.get(cc, "")
        if p and name:
            regions["countries"][cc] = {"name": name, "lat": p[0], "lon": p[1]}
    for key, acc in acc_admin1.items():
        p, name = acc.point(), admin1_names.get(key, "")
        # "BR.27" -> name plus the country, so a state label is never ambiguous
        if p and name:
            regions["admin1"][key] = {"name": name, "lat": p[0], "lon": p[1], "cc": key.split(".")[0]}
    rpath = os.path.join(here, "assets", "regions.json")
    with open(rpath, "w", encoding="utf-8") as fh:
        json.dump(regions, fh, ensure_ascii=False, separators=(",", ":"), sort_keys=True)
        fh.write("\n")

    meta = {
        "file": os.path.basename(out),
        "entries": len(entries),
        "bytes": len(blob),
        "sha256": hashlib.sha256(blob).hexdigest(),
        "countries": len(regions["countries"]),
        "admin1": len(regions["admin1"]),
        "regionsBytes": os.path.getsize(rpath),
        "source": "GeoNames cities15000 + admin1CodesASCII + countryInfo",
        "url": BASE,
        "license": "CC BY 4.0 (attribution required, no share-alike)",
        "min_population": args.min_population,
    }
    with open(os.path.join(here, "assets", "gazetteer.meta.json"), "w", encoding="utf-8") as fh:
        json.dump(meta, fh, indent=1)
        fh.write("\n")
    print(json.dumps({"ok": True, **meta}, separators=(",", ":")))


if __name__ == "__main__":
    sys.exit(main())
