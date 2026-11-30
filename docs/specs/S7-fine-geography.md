# S7 — Fine geography: the coastline

Status: implemented (2026-11-30). One tile, one channel: the land mask.

## 1. Why the base map stops being enough

`assets/basemap.png` is 4096 × 2048, so one texel is 0.088° — 9.8 km at the
equator. The closest zoom the camera allows is 150 km across the disc, and the
card then spans about 160 km: **one base-map texel covers 53 screen pixels**.
The shoreline stops being a line and becomes a 53-pixel gradient, and a town
that stands 1.5 km from the beach sits inside it. That is what the owner
reported, with Macaé as the example — and the coordinates were never the
problem: the base map's mask says land there, and the source says the sea is
0.9 km east of the town's centre. The map was too coarse to say so.

## 2. The tile

One tile per degree block, cut on demand:

| Property | Value | Why |
|---|---|---|
| box | 8° × 8°, or 16° × 16° above 50° latitude | a degree of longitude is shorter up there, and the card must stay inside one tile |
| raster | 2048 × 2048 | 0.435 km per texel at 8° — about 2 px at the closest zoom |
| format | 8-bit grayscale PNG (R = G = B = the mask) | one byte per texel, 17 KB a tile; the shader reads R |
| mask | 255 land, 0 sea, drawn at 2× and averaged down | the shader thresholds it, so the coast keeps sub-texel precision and one-pixel width |

The tile is sampled in the fragment's own **latitude and longitude**, not in
screen space: `u = (lon − lon0)/span`, `v = (lat0 + span − lat)/span`. No
projection, no seam on the sphere, and the same tile serves every camera angle.
Outside its box the base map answers — the tile is a lens on a region, not a
replacement for the world.

## 3. Source, where it lives, and why the builder has no dependencies

| Part | Source | Licence | Where it lives |
|---|---|---|---|
| coast | Natural Earth `ne_10m_land` | public domain | fetched by the builder into `~/.cache/globefy/naturalearth/` on first use (3.3 MB) |

Nothing is redistributed with the project: the tile is cut from a source the
builder fetches, and the tiles themselves live in
`~/.cache/globefy/geotiles/`.

**Standard library only, and this is not a preference.** The first builder used
numpy and Pillow — like `build-divisions.py` and `build-gazetteer.py`, which are
run by hand. This one is not run by hand: the panel's helper spawns it at
request time, and the shell's `PATH` finds `/usr/bin/python3`, which here has
neither. Every test passed, because the tests ran it with an interpreter that
had both, and the running app answered
`failed: ModuleNotFoundError: No module named 'numpy'` — found only by reading
the journal while zoomed in. The builder now fills rows with an active-edge
scanline into a `bytearray` (C-speed), averages 2×2 blocks, and writes the PNG
with `zlib` in thirty lines. It runs under a bare `python3`.

## 4. The municipal line that was tried and removed

For part of 2026-11-30 the G channel carried the distance to the nearest
municipal boundary, from the IBGE mesh, drawn as a line by the same method S6
uses for states. It worked and it was measured — at the price of 208 MB of
national data (5 MB per state) for a mesh that is dense at every scale where it
appears.

The owner looked at it and asked for it to be removed: *"não gostei do aspecto
das divisas municipais… isso vai desonerar o projeto"*. It cost a large data
dependency, a licence to attribute and a busy drawing; it bought a line the map
already implies through the state boundaries, the city names and their discs.
The builder, the helper's sidecar, the shader's branch, the uniform slot, three
tests and the IBGE reference in `NOTICE.md` went with it. **The place names and
the discs stayed** — they are what the owner asked to keep.

With the field gone the tile lost most of its size (189 KB → 17 KB) and its
build time fell to 0.46 s — in pure Python, which is what §3 is about.

## 5. When the tile is asked for, and what it costs

- The panel asks below `visibleKm ≤ 600`: the card then spans ≤ 640 km, well
  inside an 8° tile at Brazilian latitudes. Above that the base map still tells
  the truth well enough, and the tile is dropped (the coast visibly softens,
  and nothing else changes).
- A build runs **outside** the request path, exactly as the elevation tiles do:
  the request that meets a hole answers `building`, the panel asks again in
  1.5 s, the next answer carries the path. Guard rails: one build per cell, at
  most 20 a minute, 60 s timeout, the reason for a failure remembered per cell.
- The cache keeps 120 tiles, evicted by age. A tile is ~17 KB; the shipped
  package grows by nothing.
- Measured: a tile of 8° at 2048 costs **0.46 s** on one core, with no library
  beyond the standard one.

## 6. What this deliberately does not do

- **One box per view.** Above 8° (16° near the poles) the view leaves the tile;
  the panel keeps the camera inside the box by asking only below 600 km, and the
  shader falls back to the base map outside it.
- **No vector rendering.** The tile is a raster of the source at 0.435 km per
  texel — twenty times finer than the base map at that scale, and still a
  raster. Roads, buildings and administrative detail are another project.
