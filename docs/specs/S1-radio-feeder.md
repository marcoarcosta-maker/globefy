# S1 — the radio feeder

Implement two files and nothing else:

- `feeds/globefy-feed-radio` — executable, `#!/usr/bin/env python3`, Python 3
  standard library only (no numpy, no requests, no pip packages).
- `tests/feeds/test_feed_radio.py` — `unittest`, run with
  `python3 -m unittest discover -s tests/feeds -t .`

Do not modify any other file. Do not use the network. The fixture is
`tests/feeds/fixtures/stations-messy.json`, a JSON array shaped like the Radio
Browser API answer.

## CLI

```
globefy-feed-radio --in RAW.json --out-dir DIR --rev N --source NAME
                   [--capacity 10240] [--keep-input]
```

- `--in` is a Radio Browser station array (or `{"stations": [...]}`).
- Everything is written inside `--out-dir` only, atomically: write
  `<name>.tmp` in the same directory, `os.replace()` to the final name.
- The input file is deleted afterwards **only** when it sits directly inside
  `--out-dir` and `--keep-input` was not given.
- Inputs over 16 MiB are refused before parsing; records beyond 50,000 are
  dropped unread.
- Exit 0 on success, 2 on bad input or arguments (stdout carries
  `{"ok": false, "error": "short reason"}`), 3 when the output cannot be
  written. Never print a traceback.

## What it writes

### `radio.ppm`

Binary PPM `P6`, exactly 256 × 200, maxval 255 (header `P6\n256 200\n255\n`).
Capacity 10,240 stations = 40 blocks of 256. Station `k` lives in block
`b = k >> 8`, column `c = k & 255`; each field is one 24-bit big-endian value in
one RGB texel at `(x = c, y = 5·b + row)`:

| row | field | encoding |
|-----|-------|----------|
| 0 | latitude | `round((lat + 90) / 180 · 16777215)` |
| 1 | longitude | `round(((lon + 180) mod 360) / 360 · 16777215)` |
| 2 | bitrate + flags | `(min(65535, round(kbps)) << 8) \| flags` |
| 3 | rank | `round(rank / 65535 · 16777215)`, 0 = most popular |
| 4 | reserved | 0 |

`flags`: bit0 station has published coordinates (0 = the coordinates are a
country-centroid estimate) · bit1 HTTPS stream · bit2 `.m3u8`/HLS · bit3 station
`lastcheckok` is 0 · bits4–7 zero. Unused slots are all zero.

### `radio-density.png`

The same 360 × 180 texels as the PPM below, as an 8-bit RGB PNG (one `IDAT`,
filter type 0 per row, `zlib` deflate). It exists because **Qt does not decode
PPM**: an `Image` pointed at the PPM stays at `Loading` and never becomes `Ready`,
so the shader would have no texture. Both files are written from one buffer, and
`tests/feeds/test_feed_radio.py` asserts their pixels are identical.

### `radio-density.ppm`

`P6`, 360 × 180, one texel per 1° cell (row 0 = 90°N, column 0 = 180°W), value
`min(255, round(20·log2(1 + count)))` in all three channels, where `count` is the
number of stations in that cell. Cells with no station are black.

### `meta.json`

Index-aligned with `radio.ppm` (`k`), read lazily by the UI:

```json
{"rev": 1, "n": 1042, "source": "radio-browser",
 "name": ["..."], "country": ["..."], "cc": ["BR", ...],
 "url": ["https://..."], "codec": ["MP3"], "kbps": [128],
 "lat": [-23.55], "lon": [-46.63], "est": [0], "rank": [0]}
```

`est` is 1 when the coordinates are a country-centroid estimate. `lat`/`lon`
may be `null` only when `est` is 1.

### Summary (stdout, one line, must stay under 8 KB)

```json
{"ok": true, "rev": 1, "source": "radio-browser", "n": 1042, "withGeo": 1042,
 "noGeo": 0, "dropped": 12, "countries": 143, "maxRank": 1041}
```

`dropped` counts records refused (no usable url, malformed or missing
coordinates, duplicates, `lastcheckok` 0). `noGeo` counts records that had a
usable stream but were dropped for lack of coordinates. `maxRank` is `n − 1`.
(`estimated` is reserved for the later centroid slice and is 0 for now.)

## Rules

- **Sanitise every string** before it reaches the file: strip C0 controls, DEL,
  C1, U+061C, U+200B–U+200F, U+2028–U+202E, U+2060–U+206F and U+FEFF; collapse
  runs of whitespace to one space; trim. Cap `name` at 48 characters, `country`
  at 40, `codec` at 8. A name that becomes empty after that is dropped.
- **Dedupe** by `url_resolved` (case-sensitive, exact), keeping the record with
  the higher `clickcount`.
- **Coordinates**: accept only finite `geo_lat` in [−90, 90] and `geo_long` in
  (−180, 180]. A station without valid coordinates is **dropped** and counted in
  `dropped` — do not invent coordinates, and do not build a centroid table: the
  country-centroid estimate arrives in a later slice together with the Natural
  Earth data, and until then `flags` bit0 is always 1 and `est` is always 0.
- **Ordering**: by `clickcount` descending, then by `votes` descending, then by
  name ascending; `rank` is the position in that order, 0-based.
- **Capacity**: keep the first `--capacity` after ordering; the rest count in
  `dropped`.

## Tests (all must pass, no network)

At least: PPM header and exact byte length; a station's latitude decodes back
to within 0.001° of the input; duplicates collapse to one and keep the higher
clickcount; a broken station (`lastcheckok` 0) is dropped; a record without geo
is dropped and counted in `noGeo`; a record with latitude 999 is dropped; `bitrate` as the string `"128 kbps"` becomes 128;
control characters and `<img …>` are gone from `name`; the 400-character name is
capped at 48; the HLS and HTTPS flags are set correctly; the summary line is
valid JSON under 8 KB and its `n` matches `meta.json`; a truncated/garbage input
exits 2 with `ok: false` and no traceback; `--out-dir` unwritable exits 3.

Run `python3 -m unittest discover -s tests/feeds -t .` and report the exact
output. Do not claim success without pasting what the runner printed.
