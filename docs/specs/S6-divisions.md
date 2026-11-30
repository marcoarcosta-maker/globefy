# S6 — State and urban boundaries

Status: implemented.

## 1. The problem with drawing lines

A rasterised line cannot stay thin under zoom: a texel covers more and more screen
as one approaches, so a one-pixel line drawn at 8192 becomes a band at 700 km. The
owner asked for lines "mais finas e proporcionais ao zoom", which is a request for
a **distance field**, not a drawing:

- the field stores, per texel, the distance to the nearest boundary, in texels;
- the shader turns it into degrees (`value/255 × 0.703125`) and compares it with a
  half width it was given **in degrees**;
- the panel computes that half width as `degPerPixel × 0.5`, so the line is
  always one screen pixel wide, at any scale, with one pixel of antialiasing.
  `degPerPixel` is derived from the sphere's own radius (`57.2958/radiusPx`, the
  local scale at the centre of the card), not from a linear km-per-width rule:
  before that correction the half width came out at 0.74 px and every division
  line was painted 1.5 px wide while this document claimed 1.

## 2. What is drawn, and when

| Layer | Appears from | Reads as |
|---|---|---|
| first-level divisions (states, provinces) | fades in between 5 943 and 2 564 km | a thin light line, `rgba(207,216,221)`, strength 0.42 |
| urban footprint | fades in between 1 660 and 764 km | a soft grey area, strength 0.18 |

Above 5 943 km neither appears: at the whole-Earth view the lines are noise, the
same rule the place names follow (S5). The two numbers are the old 9 000/4 000
and 2 600/1 200 mapped through the camera's law, so the ground each layer covers
is the one it was tuned against.

## 3. Why the cities are an area and not an outline

A one-pixel outline is 0.008° at 700 km, and one texel of the field is 0.044° —
five times coarser. The shader would answer "on the line" across a whole texel and
the outline came out as a chain of grey blocks, which is what the first version
looked like on screen. An urban **footprint** has no such limit: its edge is a
texel wide and the texture filter softens it. This is also what a map does at that
scale.

## 4. Files

- `assets/divisions-states.png` — 8192 × 4096, `uint8`, distance in texels scaled
  to the 16-texel cap (1.11 MB).
- `assets/divisions-urban.png` — 8192 × 4096, `uint8` coverage (0.13 MB).
- `assets/divisions.meta.json` — size, cap, per-layer kind, bytes and sha256.
- `tools/build-divisions.py` — reads the Natural Earth shapefiles directly (no
  GDAL on this machine), rasterises, and computes the field by eight-neighbour
  relaxation with side cost 1 and diagonal cost √2.

## 5. Two faults of the first version, kept because they teach

**The field was flat.** The relaxation added no cost to the horizontal neighbours,
so distance propagated for free: a one-texel line came out 46 texels wide. Visible
on screen as grey bands where lines were expected. `tests/test_assets.py`
(`DistanceFieldTest`) now pins the cone.

**The grid wrapped.** `np.roll` treats the array as a torus, so a line at the top
row leaked into the bottom one — the north pole touching the south. The shift now
zeroes the rolled-in edge.

## 6. Honesty

Below roughly 700 km the field's texel — 0.022° of ground — is wider than one
screen pixel, so state lines there are two or three pixels rather than one. A
finer field (16384 wide, 134 MB in memory) would push that limit down; it was not
built, and this note exists so the limit is known rather than discovered later.
