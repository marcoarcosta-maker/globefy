# S3 — the pointer reading and the 1′ tiles

The contract for E7's measurable half: what the HUD says under the pointer, where
the number comes from, and when a 1-arc-minute tile is fetched instead of the
0.25° grid.

One rule governs the whole document: **every number shown names its resolution
and its vertical reference.** The CLI already does it (`bin/globefy query`); the
HUD is not allowed to say less.

## The reading — one implementation, three callers

`Geo.js` is the single implementation of the geodesy. The CLI, the node tests and
the panel all call the same functions:

| Step | Function (today) | Status |
|------|------------------|--------|
| pointer pixel → camera ray | new `pointerRay(itemW, itemH, x, y)` | **to add** |
| ray → point on the ellipsoid | `rayEllipsoid(origin, dir)` | exists (E4) |
| ellipsoid point → lat/lon | `ecefToLatLon(x, y, z)` | exists (E4) |
| grid sample at 0.25° | `demSample(grid, lat, lon)` | exists (E4) |
| tile sample at 1′ | `tileSample(data, lat0, lon0, lat, lon)` | exists (E4) |
| the words and the numbers | `describe(grid, lat, lon, meta)` | exists (E4) |

`pointerRay` is the only new mathematics, and it is the inverse of what the
fragment shader does: with `r = min(w, h) · 0.47`, `radiusPx` as the camera
computes it, the pixel maps to the camera-frame vector

```
p = ((x - w/2) , (h/2 - y)) / radiusPx        // y flipped: screen down is sphere down
p.z = sqrt(max(0, 1 - dot(p, p)))             // 0 outside the disc
```

then that vector is rotated by the camera's centre latitude/longitude exactly as
`globe.frag` rotates it. It lives in `Geo.js`, is loaded by `bin/globefy` the same
way the tests load it, and gains a node test against three known screen points
(disc centre, a point on the equator at 90° east of centre, the limb) so the click
maths is proven in the terminal before any pixel is drawn.

## The HUD — fixed in the corner of the card

Chosen by the owner: **fixed**, not following the pointer. Position: bottom-left
of the card, inset `Style.space(12)`, width capped at `Style.space(380)` so a long
source string cannot run under the footer.

Six lines, always in this order, always these words (they mirror
`describe()` and the CLI):

```
Point      22°22'12.0"S  041°46'48.0"W
Elevation  37 m  (land)
Source     ETOPO1 (NOAA/NCEI), 0.25° grid
Resolution 27.8 km — median error 29.8 m, p95 361.7 m
Datum      Mean sea level (geoid), not the WGS84 ellipsoid
Tile       building tile                       ← only when there is something to say
```

The interface is in American English throughout (the owner asked for it before
E8); E10's i18n will add Portuguese back as a translation rather than a second
hand-written set of strings.

Rules:

- `textFormat: Text.PlainText` on every line; the strings are local, but the rule
  is unconditional.
- While the tile is in flight the altitude line says the grid value and appends
  `(tile carregando)`. Never a blank, never a guessed number.
- When the tile is refused or absent: `(somente grade)` and the reason in the
  `Tile` line — source missing, offline, out of range. Loud, not silent.
- Colours from the theme (`foreground`, `muted`); monospace from `bar.fontFamily`;
  no per-frame JavaScript: the handler computes the reading, compares with the
  previous one, and writes only on change.
- Esc closes the panel and never mid-read: the HUD is a read-out, not a mode.

## Tiles: identity, size, cache

A tile is one whole degree, cut at build time by `tools/dem-tile.py` from the
local ETOPO1 GeoTIFF:

```
lat0 = floor(lat), lon0 = floor(lon)
path = ~/.cache/globefy/dem/t_<lat0>_<lon0>.bin
60 × 60 int16 little-endian = 7 200 B
value [i][j] = 1′ cell centre at lat0 + (i + 0.5)/60, lon0 + (j + 0.5)/60, north row first
vertical reference: mean sea level (~geoid), same as every other sample in the plugin
```

The plugin never runs numpy and never reads the GeoTIFF: it reads the 7 200-byte
file with plain file access.

Cache policy:

- Directory `~/.cache/globefy/dem/`, created on demand, mode 0700.
- Cap **400 tiles** (2.8 MB). Overflow evicts the least recently used by `mtime`,
  after touching the tile on use.
- A tile is immutable: no refresh, no TTL. Regenerating one is `globefy tile`.

## When a tile is asked for

Three conditions, all required:

1. The pointer is inside the disc (`dot(p,p) ≤ 1`).
2. The point's degree (`lat0`, `lon0`) differs from the last requested one — a
   mouse moving inside the same degree asks for nothing.
3. The grid is too coarse to answer: `visibleKm ≤ 1500`, i.e. the card shows less
   than ~1.5° across and a 0.25° cell spans more than a couple of hundred pixels.

Budget, enforced in the panel: **one request in flight**, at least **400 ms**
between requests, at most **30 per minute**. A refusal (missing source, unreadable
file) is remembered for the session so it is not retried per mouse move.

Why not fetch the tile on every hover: the cap is correctness, but the reason is
politeness to the disk and predictability of the first-hover budget. The tile is
built from a local file, yet a 30-requests-per-minute ceiling is what keeps a
twitchy pointer from turning a mouse into a filesystem benchmark.

## The defect this contract was written around: the grid interpolated (fixed)

Measured while writing this contract, and it changes what the HUD may say.
`demSample()` in `Geo.js` does **bilinear interpolation** between the four cell
centres, so the CLI (and any HUD built on it) reports a value no cell contains:

| Point | Containing cell (centre sample) | What the CLI says today (bilinear) |
|-------|--------------------------------|-------------------------------------|
| Dead Sea `31.5 35.47` | **−322 m** (`terrain.build.json` records this) | **+173 m, "terra"** |
| Everest `27.9881 86.925` | 5 355 m | 5 428 m |
| Challenger Deep `11.3733 142.5917` | −10 047 m | −10 107 m |
| a low coastal point¹ | 37 m | 20 m |

The Dead Sea line is the disqualifying one: a lake bottom reported as dry land
173 m above the sea. It also contradicts the rule this project already wrote down
in `docs/PLACAR.md` — *the coarse grid is a centre sample, never a block mean* —
and it invalidates the measured error (median 29.8 m, p95 361.7 m), because that
error was computed against centre samples. Interpolation across a shoreline
invents terrain; a coarser but honest number does not.

¹ The control point used during development is the owner's own locality; its
coordinates are withheld from this repository. The values in the row were
measured there, not at another place.

**The contract therefore requires the containing cell's centre sample, with no
interpolation, for every number the user reads.** Smooth interpolation may live
on in whatever draws colour, but never in a reading. Consequences to carry
through when this is fixed:

- `Geo.js` gains `demCell(grid, lat, lon)` returning the containing cell's value;
  `describe()` and `bin/globefy query` use it; `demSample()` either goes or is
  renamed so no reading path can reach it by accident.
- `tests/geo.test.mjs` gains the Dead Sea assertion (−322 m, not 173) and keeps
  the summit case, which is about the 1′ tile beating the grid, not about
  interpolating it.
- `docs/PLACAR.md` corrects the figures it quoted from the interpolated path
  (Everest "5 426 m from the grid" is really 5 355 m from the cell centre).
- The E5 pill's `near` count is unaffected: it uses distances, not elevations.

Until this is fixed, the HUD's equality test against the CLI proves only that the
two share a bug. The order is: fix the sampler, then build the HUD on it.

## Acceptance

- **Equality with the CLI** at four control points, on the corrected sampler:
  a low coastal point¹ (37 m), Everest `27.99 86.93` (5 355 m grid / 7 837 m
  tile), Dead Sea `31.5 35.47` (−322 m grid; the 1′ tile for 31/35 is not built on
  this machine, so the tile figure stays the source's own 1′ sample, −415 m in
  `terrain.build.json`), Lake Titicaca `-15.8 -69.4` (3 815 m). For each,
  `./bin/globefy query <lat> <lon>` and the HUD must agree on every field,
  including the resolution and the datum sentence.
- **First-hover budget.** Measured, not asserted: `pointerRay` costs 0.5 µs per
  call in the shell, and a reading appears 1–3 ms after the pointer settles,
  through `bin/globefy-serve`. The GUI thread never reads the grid: QML cannot
  read a binary off `file://`, which is why the reading comes from that helper.
- **No work while idle**: with the pointer still, zero file opens and zero frames.
- **A screenshot** of the panel with the HUD reading the tile on Everest, cropped
  and read, is part of closing E7 — a log line is not evidence that text appeared.
- **Offline honesty**: with `~/.cache/globefy/etopo` moved away, the HUD must say
  `somente grade` with the reason, and nothing may crash.

## Verification commands

```sh
./bin/globefy query -22.37 -41.78
./bin/globefy query 27.99 86.93
./bin/globefy tile 27.99 86.93          # builds the 1' tile from the local source
ls ~/.cache/globefy/dem/
sh scripts/check.sh                     # node tests, including pointerRay
omarchy-shell shell toggle io.github.marcoarcosta-maker.globefy
```
