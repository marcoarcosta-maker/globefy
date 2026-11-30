# S7 — Fine geography: the coast and municipal lines

Status: implemented (2026-11-30). Covers Brazil for the municipal part; the
coast is global.

## 1. Why the base map stops being enough

`assets/basemap.png` is 4096 × 2048, so one texel is 0.088° — 9.8 km at the
equator. The closest zoom the camera allows is 150 km across the disc, and the
card then spans about 160 km: **one base-map texel covers 53 screen pixels**.
The shoreline stops being a line and becomes a 53-pixel gradient, and a town
that stands 1.5 km from the beach sits inside it. That is what the owner
reported, with Macaé as the example — and the coordinates were never the
problem: the base map's mask says land there, and the source says the sea is
0.9 km east of the town's centre. The map was too coarse to say so.

The same coarse raster carried the old "urban footprint": a built-up area at
4.9 km per texel, which at close range was a grey smear that covered the water
as readily as the town. The owner asked for the **municipal** outline instead of
that footprint, and it is the same tile that can carry it.

## 2. The tile

One tile per degree block, cut on demand:

| Property | Value | Why |
|---|---|---|
| box | 8° × 8°, or 16° × 16° above 50° latitude | a degree of longitude is shorter up there, and the card must stay inside one tile |
| raster | 2048 × 2048 | 0.435 km per texel at 8° — about 2 px at the closest zoom |
| R | land mask, 0 sea / 255 land, drawn at 2× and downsampled | the shader thresholds it, so the coast keeps sub-texel precision and one-pixel width |
| G | distance to the nearest municipal boundary, in texels, 8 bits over 16 texels | the S6 method: the line is a width in degrees, chosen per frame |
| B | reserved | |

The tile is sampled in the fragment's own **latitude and longitude**, not in
screen space: `u = (lon − lon0)/span`, `v = (lat0 + span − lat)/span`. No
projection, no seam on the sphere, and the same tile serves every camera angle.
Outside its box the base map answers — the tile is a lens on a region, not a
replacement for the world.

## 3. What comes out of the municipal ring, and what does not

An IBGE municipal polygon's ring runs along its neighbours **and along the
coast**. Drawn as a boundary, that put a line over the water that belongs to the
coastline. The builder removes the shore from the field before measuring it: the
land mask's own edge is dilated by two texels and subtracted from the outline.
The coast is drawn once, by the land mask; the boundary ink is for what
separates one municipality from another.

## 4. Sources, and who installs them

| Part | Source | Licence | Where it lives |
|---|---|---|---|
| coast | Natural Earth `ne_10m_land` | public domain | fetched by the builder into `~/.cache/globefy/naturalearth/` |
| municipal | IBGE municipal mesh (`*_Municipios_*.zip`), national or per state | free, official | `~/.cache/globefy/ibge/` — the owner places it |

Without a municipal source the tile carries only the coast and says
`"municipal": false`; the shader then draws no municipal line. Nothing is
invented to fill the gap, and no Brazilian mesh is redistributed with the
project.

```bash
# the whole country (208 MB), one command, run by the owner:
curl -o ~/.cache/globefy/ibge/BR_Municipios_2024.zip \
  https://geoftp.ibge.gov.br/organizacao_do_territorio/malhas_territoriais/malhas_municipais/municipio_2024/Brasil/BR_Municipios_2024.zip

# or one state, which is enough to see it work (5 MB):
curl -o ~/.cache/globefy/ibge/RJ_Municipios_2024.zip \
  https://geoftp.ibge.gov.br/organizacao_do_territorio/malhas_territoriais/malhas_municipais/municipio_2024/UFs/RJ/RJ_Municipios_2024.zip
```

## 5. When the tile is asked for, and what it costs

- The panel asks below `visibleKm ≤ 600`: the card then spans ≤ 640 km, well
  inside an 8° tile at Brazilian latitudes. Above that the base map still tells
  the truth well enough, and the tile is dropped (the coast visibly softens,
  and nothing else changes).
- A build runs **outside** the request path, exactly as the elevation tiles do:
  the request that meets a hole answers `building`, the panel asks again in
  1.5 s, the next answer carries the path. Guard rails: one build per cell, at
  most 20 a minute, 60 s timeout, the reason for a failure remembered per cell.
- The cache keeps 120 tiles, evicted by age. A tile is ~190 KB; the shipped
  package grows by nothing.
- Measured: a tile of 8° at 2048 costs **1.3 s** on one core (numpy + Pillow).

## 6. What this deliberately does not do

- **Municipal lines are Brazil-only**, because that is the mesh the owner chose
  to install. Elsewhere the tile still fixes the coast.
- **One box per view.** Above 8° (16° near the poles) the view leaves the tile;
  the panel keeps the camera inside the box by asking only below 600 km, and the
  shader falls back to the base map outside it.
- **No vector rendering.** The tile is a raster of the source at 0.435 km per
  texel — four hundred times finer than the base map at that scale, and still a
  raster. Roads, buildings and cadastral detail are another project.
