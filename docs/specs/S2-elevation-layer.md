# S2 — the elevation layer on the globe

The contract for E7's visual half: relief and bathymetry painted on the sphere.
Written before the code, so the shader has a checklist and a delegated slice has a
brief. The number the user reads is **not** this layer's business — that is S3 and
`Geo.js`.

## What this layer is, and is not

- It **paints**: hypsometric bands, a cartographic hillshade and isobaths.
- It **does not measure**. The elevation channel is 8 bits; the only measurement
  in the plugin is the int16 grid (`dem025.bin`) and the 1′ tile (S3). A band
  boundary is indicative, and the HUD never quotes it as a number.
- It **does not interpolate**. There is no smoothing, no invented summit, no
  contour drawn where the data cannot resolve it.

## Inputs, as they exist today

| File | Size | Encoding | Role here |
|------|------|----------|-----------|
| `assets/terrain.png` | 3072 × 1536, RGB, no alpha | R = hillshade (128 = flat, sea = 128), G = `depth_m = 8000·t²`, B = `elev_m = 6000·t²`, `t = channel/255` | the only source of relief |
| `assets/basemap.png` | 4096 × 2048, RGB | R = land mask, G = ice, B = political borders | unchanged; supplies the mask |

Both are non-power-of-two and premultiplied-risk-free only because they carry no
alpha (Qt premultiplies on upload). `u` is wrapped by hand with `fract()`; no
mipmaps.

Decoding, for the record, because the square root is easy to get wrong:

```
t_elev  = texture(terrain, uv).b;   elev_m  = 6000.0 * t_elev  * t_elev;
t_depth = texture(terrain, uv).g;   depth_m = 8000.0 * t_depth * t_depth;
```

The quantisation is the reason this layer cannot measure: one step of `t` is
0.09 m near sea level and 47 m near 6 000 m, so the same 1/255 is a different
error depending on altitude. Say so in the placar; do not "fix" it with a second
8-bit channel.

## The palette — a declared exception to the theme rule

Every other colour in the plugin comes from the five theme colours. This one does
not, and must not: a hypsometric scale is a **legend**, and a legend tinted by the
theme would make two different altitudes look alike on two themes. The exception
is recorded here on purpose. Chrome (HUD, footer, card background) stays themed.

Bands are a closed list of half-open intervals in metres, low to high. Land and
sea share the zero line and form one ramp.

| From (m) | To (m, exclusive) | Colour | Reads as |
|----------|-------------------|--------|----------|
| −11 000 | −6 000 | `#0a2b4a` | abyssal plain |
| −6 000 | −3 000 | `#14456b` | deep ocean |
| −3 000 | −1 000 | `#1d6591` | ocean basin |
| −1 000 | −200 | `#2b86b3` | ocean |
| −200 | 0 | `#56a7c9` | continental shelf |
| 0 | 200 | `#4f8f45` | lowland |
| 200 | 500 | `#7fae5a` | low hills |
| 500 | 1 000 | `#c3c86a` | upland |
| 1 000 | 2 000 | `#d8b46a` | plateau |
| 2 000 | 3 000 | `#b98a5a` | high plateau |
| 3 000 | 4 500 | `#96634a` | mountain |
| 4 500 | 6 000 | `#8a7f7d` | high mountain |
| 6 000 | 8 271 | `#f2f4f7` | snow and ice-capped |

The colours ship as a `const` array in `shaders/globe.frag` **and** as the same
numbers in `docs/PLACAR.md`'s legend, so a reviewer can check one against the
other without reading GLSL.

Band edges are antialiased with `fwidth()` of the elevation in metres — never a
hard `step()`, which shimmers the moment the globe moves.

## Hillshade

`shade = mix(0.62, 1.28, t_shade)` applied to the band colour, where `t_shade` is
R/255. Sea is flat by construction (R = 128 → 1.0 in the middle of the ramp, i.e.
no darkening), so the ocean keeps its band colour.

The shading direction is baked into `terrain.png` at the source resolution — do
not recompute a light vector in the shader. That keeps the render thread cheap and
keeps the shading honest about the data's own resolution.

## Isobaths

Off by default (`showIsobaths: false`). When on, a one-pixel line at
−200, −2 000, −4 000 and −6 000 m, drawn from the depth channel with the same
`fwidth()` antialiasing and the same "too small on screen, drop it" fade the
graticule uses. No land contours: an 8-bit elevation cannot resolve them, and a
contour drawn from quantisation is a lie with the look of data.

## Resolution honesty

Two fades, both mandatory, both measured on this machine:

1. **The shading.** When one terrain texel covers more than ~1.5 px the baked
   hillshade starts to invent slopes that are not there, and past ~3 px it reads
   as squares: `reliefShade` goes from 1 to 0 over that interval, in QML, from
   `degPerTexel / degPerPixel`. A terrain texel is 360/3072 = 0.117° (~13 km).
   A wider fade (tested to 6 px) was rejected: at 3 000 km it produced a
   half-faded mush that is neither relief nor clean surface — measured, by
   rendering both.

   **The colour does not fade with it.** `reliefPalette` (the band a place is in)
   stays near 1 until one texel covers 20–60 px, with a floor of 0.5: a coarse
   texel still says "highland" or "abyssal plain", and only the shading was ever
   a lie. One number for both turned the land near-black at 1 800 km — measured
   on screen, luminance 26 to 57 after the split.
2. **The isobaths.** They vanish when 200 m of depth no longer spans a few
   pixels (`smoothstep(50, 150, metres-per-pixel)`), so a world view shows none
   instead of a wash.

The band fade is computed in QML; the isobath fade inside the shader from
`fwidth()` of the decoded elevation, the same quantity the graticule uses.

## Uniforms — appended, never inserted

The block is positional; inserting anywhere but the end silently shifts every
later uniform. One member goes **after** `float nightStrength;`:

```
vec4 relief;           // x = showRelief, y = showIsobaths, z = palette, w = shading
```

A `vec4` and not three floats, and this is the lesson of this corte: three
floats after the block's `vec3 sunVector` made Qt's runtime packing and qsb's
std140 disagree, and the symptom was not an obvious one — the sun vector stopped
arriving and every view rendered as night. One 16-byte-aligned member removes the
ambiguity. Verified by rendering the same scene with the sun at 0° and at 180°:
the two images must differ (they did not, before).

Plus a second sampler, `layout(binding = 2) uniform sampler2D terrain;`.

Rules that must not regress: `.vert` and `.frag` declare the identical block;
`tools/build-shaders.sh` refuses a mismatched pair and bakes all targets
(`100es,120,150,300es`, HLSL 50, MSL 12); verify with
`qsb --dump shaders/globe.frag.qsb` that both stages list the same members.

## QML surface

`Globe.qml` gains, in the wrapper `Item` (never inside the `ShaderEffect`):

- `property bool showRelief: true`
- `property bool showIsobaths: false`
- `property real reliefPalette` and `reliefShade` — both computed from
  `degPerTexel / degPerPixel`: the colour falls slowly (floor 0.5), the shading
  falls fast (0 past ~3 px per texel).

The `ShaderEffect` gets only `showRelief: root.showRelief ? 1 : 0`,
`showIsobaths: root.showIsobaths ? 1 : 0`, `palette: root.reliefPalette`,
`shading: root.reliefShade` and the
`terrain` image property, in the order above.

## Acceptance

- Three offscreen renders (`tests/offscreen/render.sh`) — world, Atlantic,
  Brazil — read by eye: bands land in the right places (Andes brown, Amazon
  green, Atlantic deep blue), no band boundary shimmering, coastline intact.
- A render with `showRelief: false` is pixel-identical to the E6 output — the
  layer must be additive, not a rewrite of the surface.
- `scripts/bench-globe.sh 3440 1440 6`: GUI thread ≤ 0.15 ms per frame. If the
  shading pushes past it, the fix is a cheaper fade, not a bigger budget.
- Two renders at different zooms must differ in the *fade*, not only in size —
  a layer that ignores `reliefShade` looks fine in a still and wrong while
  dragging.

## Verification commands

```sh
sh tools/build-shaders.sh
sh scripts/deploy.sh && omarchy plugin validate .
sh tests/offscreen/render.sh            # writes the three PNGs
sh scripts/bench-globe.sh 3440 1440 6
omarchy-shell shell toggle io.github.marcoarcosta-maker.globefy
```
