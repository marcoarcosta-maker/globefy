# Placar — what is measured, how, and on what

Budgets are worthless without the machine they were measured on and the method
that produced them. This file records both, and it is updated by measurement,
never by hope.

## Method on this machine (decided 2026-11-29)

The offscreen harness of the reference plugin cannot produce GPU numbers here:

- Qt 6.12's `offscreen` QPA creates neither an OpenGL context nor a Vulkan
  instance; only `eglfs` with `EGL_PLATFORM=surfaceless` renders headless, and
  it yields an **OpenGL ES 3.2** context, in which desktop GLSL 440 shaders fail
  to compile (`GL_EXT_shader_texture_lod unsupported`). Timings from it are
  usable; its visuals are not.
- The Intel driver (i915) exposes no `drm-*` counters in `/proc/<pid>/fdinfo`,
  so GPU milliseconds and texture VRAM read as zero, and an iGPU has no
  dedicated video memory to account for.
- The discrete GPU cannot be driven headless: NVIDIA's EGL refuses without a
  display (`Could not open egl display`).

Therefore Globefy measures, and will always quote, the following:

| Metric | How |
|--------|-----|
| CPU per frame, per thread | `schedstat` before/after a fixed frame count |
| Frames while idle | count of frames in a fixed interval |
| First hover after a new revision | GUI-thread time of the first lookup |
| RSS delta per layer | `VmHWM` before and after loading the layer |
| Shipped and runtime size | `du` of the files the shell actually loads |

GPU milliseconds and VRAM are **out of scope on this machine** and are stated
as such in the README rather than estimated.

## Baseline: the reference plugin (Flightline 2.1.1) here

Measured 2026-11-29 on Intel Core Ultra 9 275HX, Intel Arrow Lake iGPU, Mesa
26.2.5, GLES 3.2, 3440 × 1440, 5,070 aircraft in the fixture.

| Metric | Measured |
|--------|----------|
| GUI-thread CPU per frame while dragging | 0.10 ms |
| First hover after a new revision, 400 NM | 1 ms (mean 0.5 ms over 4) |
| Frames while idle, region, mouse still | 6 in 6 s (1 s clock) |
| Frames while idle, world, mouse still | 0 in 5 s |
| Interaction tests | 5 PASS |
| Terrain texture loaded | 3072 × 1536, relief on |
| Runtime size (no git, tests, docs) | 7.0 MB |
| Process CPU per frame while dragging | 0.89 ms — inflated by the eglfs busy render loop, not transportable |

## S2 build: the elevation artefacts (measured 2026-11-29)

Built from ETOPO1 (NOAA/NCEI, public domain, 1 arc-minute, 21,601 × 10,801
points) by `tools/build-terrain.sh`, on this machine:

| Artefact | Size | Notes |
|----------|------|-------|
| `assets/terrain.png` | 3.30 MB | 3072 × 1536 RGB, no alpha; R hillshade, G depth, B elevation |
| `assets/dem025.bin` | 2.07 MB | 1440 × 720 int16 LE, 0.25°, 1' sample at each cell centre |
| Build time | 11.7 s | one core, numpy + Pillow, no GPU |

Control points against the source grid: Lake Titicaca 3,815 m (published
3,810 m); Dead Sea −415 m; Challenger Deep −10,409 m; Atlantic abyssal
−4,656 m. Source extremes: −10,898 m and 8,271 m, both matching ETOPO1's
published range — the check that the grid is being read the right way up and
in the right units.

The 0.25° grid samples cell centres, so it understates summits: its highest
value is ~6,800 m, not 8,271 m. That is why S3 fetches a 1' tile before
showing a precise number up close.

## S3: how wrong the 0.25° grid is (measured 2026-11-29)

20,000 random points, grid against the 1' source, computed by the build and
stored in `assets/terrain.build.json`:

| Points | Median error | p95 | Max |
|--------|--------------|-----|-----|
| All (20,000) | 29.8 m | 361.7 m | 3,324 m |
| Land (6,812) | 11.0 m | 266.5 m | 1,850 m |
| Sea (13,188) | 46.3 m | 407.5 m | 3,324 m |

That median is the number shown beside every reading. It is small because
elevation is mostly flat and mostly sea; the p95 is what matters in mountains,
and it is why the CLI says "27.8 km" out loud instead of printing a bare metre
figure.

The 1' tile, demonstrated on Everest (27.99 N, 86.93 E): the 0.25° grid reads
5,355 m, the 1′ tile reads 7,837 m, and ETOPO1's own maximum is 8,271 m — the
dataset's limit, not the code's. Both figures were re-measured after the sampler
correction below; while the grid interpolated they read 5,426 m and 7,774 m.

## The reading is a cell, not an interpolation (2026-11-29)

Found while writing E7's contracts, when the control points stopped reproducing.
`demSample()` interpolated bilinearly between the four nearest cell centres, so
every reading was a number the dataset does not contain:

| Point | Cell that exists | What interpolation said |
|-------|------------------|--------------------------|
| Dead Sea (31.5 N, 35.47 E) | −322 m | **+173 m, reported as dry land** |
| Everest (27.9881 N, 86.925 E) | 5,355 m | 5,428 m |
| Everest, 1′ tile | 7,837 m | 7,774 m |
| Challenger Deep | −10,047 m | −10,107 m |
| a low coastal point¹ | 37 m | 20 m |

¹ The control point used during development is the owner's own locality; its
coordinates are withheld from this repository. The values in the row were
measured there, not at another place.

The Dead Sea line settles the argument: a lake bottom shown as land 173 m above
the sea. Interpolation also contradicted the rule already written above — *the
coarse grid is a centre sample, never a block mean* — and invalidated the declared
error (median 29.8 m), which was measured against centre samples.

Correction: `demCell()` and `tileCell()` return the value of the **nearest cell
centre**, in the grid and in the 1′ tile alike; `demSample()` and `tileSample()`
were removed so no reading path can reach an interpolation by accident.
`tests/geo.test.mjs` now asserts the Dead Sea at −322 m. A coarser number that
exists is worth more than a smooth one that does not.

## E5: the engine, measured (2026-11-29)

| Metric | Value |
|--------|-------|
| Catalogue | 13.9 MB, 11,242 records with coordinates, fetched once |
| Helper run | 0.20 s for 20,000 → 10,240 kept, 182 countries |
| Summary parsed by QML | 612 bytes |
| Runtime files (tmpfs) | 1.9 MB total (`radio.ppm` 152 KB, density 192 KB, meta 1.6 MB) |
| Pill, `home` unset | shows the catalogue total (10,240) |
| Pill, `home` set, 100 km | shows 7 — equal to an independent helper run |
| Timers in the pill | one 400 ms lookup that stops once the service exists; none afterwards |

Not measurable headless, still out of the scoreboard: GPU milliseconds and VRAM
(see the method section above).

## E6, corte 1: the globe renders (2026-11-29)

Measured headless on the Intel iGPU with `scripts/bench-globe.sh`, the globe
turning every frame with the base map and the graticule:

| Situation | Frames | CPU per frame, GUI thread | CPU per frame, render thread |
|-----------|--------|---------------------------|------------------------------|
| 1440 × 1440 | 880 in 5 s (176 fps) | 0.055 ms | 0.124 ms |
| 3440 × 1440 | 827 in 5 s (165 fps) | 0.067 ms | 0.122 ms |

Budgets: GUI ≤ 0.15 ms per frame (met, by half); no vsync in this harness, so
the frame count is the ceiling, not a 60 fps cap.

Assets: `basemap.png` 2048 × 1024, 39 KB (land mask + ice), `terrain.png`
3.30 MB, `dem025.bin` 2.07 MB.

Not yet measurable in corte 1: the sun/atmosphere cost (corte 2) and the idle
frame count, which changes to one frame per minute when the terminator arrives.

## E6, corte 2: sun, borders, atmosphere (2026-11-29)

| Situation | Frames | CPU per frame, GUI | CPU per frame, render |
|-----------|--------|--------------------|------------------------|
| 3440 × 1440, turning every frame | 874 in 5 s (175 fps) | 0.076 ms | 0.150 ms |

Corte 1 was 0.067 / 0.122 ms at the same size: the terminator, the borders and
the atmosphere cost about 0.03 ms of render thread and 0.01 ms of GUI thread.
Budget for the GUI thread is 0.15 ms — still met with room.

Assets: `basemap.png` 2048 × 1024, 50 KB, now carrying the land mask (R), the ice
(G) and the political borders from Natural Earth 110m (B, 333 segments, 0.50 %
of the texels).

Checks done by eye on the renders, not asserted: geography not mirrored, no
seam at the antimeridian (rendered centred on 180°), terminator coherent with an
explicit sun position, borders only on land.

The polar fan that corte 2 left open was the meridians alone: fading the whole
grid hid nothing at 22 %, while fading `lineLon` by `cos(lat)` removed it. Proven
by rendering with the grid switched off, and closed in corte 3.

## E6, corte 3: the popout opens (2026-11-29)

The pill now opens the globe, and the globe is drawn where it should be. Both
facts were established on screen, not in the log: `wayland-1 grim` captured the
card, the crop was read, and the whole Earth appears centred with continents,
graticule, terminator and halo.

Two defects, each found by instrumenting instead of guessing:

| Symptom | Cause | Fix |
|---------|-------|-----|
| The surface mapped, the card was there, the globe never drew | the shader positioned the sphere with `gl_FragCoord`, which inside a `ShaderEffect` is relative to the render surface (the window), while the uniforms were item-relative — the disc was drawn 598 px to the left of the card, i.e. outside it | take the fragment position from `qt_TexCoord0 · itemSize`, which is item-normalised and DPR-aware |
| A DPR detour that looked right and was not | `Screen.devicePixelRatio` reports **2** in this shell while Hyprland scales the panel at 1.6 (fractional scaling rounds the buffer up); multiplying the uniforms by it moved the disc instead of fixing it | removed once the shader stopped reading surface coordinates at all |

Parity proof for the fix: the same scene rendered offscreen at `QT_SCALE_FACTOR`
1, 1.6 and 2 gives the same disc, the same centre and the same limb (residual
difference ≤ 87/255 on one channel, from the anisotropically filtered base map).
The three renders are geometry-identical by eye and differ nowhere in position.

How the culprit was isolated, in the order that worked, because the order is the
method: (1) `console.log` in the widget's `toggle()`, the panel's
`open()`/`toggle()`/`Component.onCompleted` and `onOpenedChanged`, plus a
`Qt.callLater` log one event loop later — this proved the call *reaches* the
widget and that the window reports `visible=true`; (2) a screenshot proved the
card was there and the globe was not; (3) a probe fragment shader painting flat
red, swapped in the deployed copy only, proved the `ShaderEffect` draws at all —
so the fault was in the uniforms, not in the composition; (4) the offscreen
harness reproduced the fault only when the item was not at the window origin,
which named `gl_FragCoord`.

Frame cost after the change, Intel iGPU, no vsync, `scripts/bench-globe.sh`,
globe turning every frame at `visibleKm = 20000`:

| Situation | Frames in 5 s | CPU per frame, GUI thread | CPU per frame, render thread |
|-----------|---------------|---------------------------|------------------------------|
| 1440 × 1440 | 864 (173 fps) | 0.078 ms | 0.164 ms |
| 3440 × 1440 | 868 (174 fps) | 0.090 ms | 0.215 ms |

Corte 2 was 0.076 / 0.150 ms at 3440 × 1440, so the switch from surface
coordinates to normalised ones costs about 0.014 ms of GUI thread — the budget is
0.15 ms, still met with room to spare.

Verified on screen: the popout opens from the pill and closes on Esc; the default
view is the whole Earth (`visibleKm = 20015`, previously 10015, which after the
positioning fix opened on a tight close-up); the footer reads the zoom level; the
QML warning at the footer is gone (`Style.font.monospace` does not exist in this
shell — it is `Style.font.family`). Not verified live: dragging and the wheel,
because this session has no pointer injection (`wtype` is keyboard only); the
camera path is covered offscreen at three zoom levels instead, which is what
proves `radiusPx` reaches the shader.

## E7, corte 1: hypsometric relief (2026-11-29)

The globe paints relief and bathymetry from `terrain.png`, with the classic
palette of `docs/specs/S2-elevation-layer.md` (13 bands, −11 000 m to +8 271 m).
Read by eye on the offscreen renders and on the live panel: Andes and Himalaya
brown, Amazon and Congo green, shelves pale blue, abyssal plain near-black blue,
Antarctica and Greenland white, terminator coherent with the hour.

| Situation | Frames in 5 s | CPU per frame, GUI thread | CPU per frame, render thread |
|-----------|---------------|---------------------------|------------------------------|
| 1440 × 1440 | 863 (173 fps) | 0.068 ms | 0.189 ms |
| 3440 × 1440 | 865 (173 fps) | 0.076 ms | 0.209 ms |

Budget is 0.15 ms on the GUI thread: met, at half. Against E6 corte 3
(0.078 / 0.164 at 1440, 0.090 / 0.215 at 3440), the relief costs about 0.02 ms of
render thread at 1440 and nothing measurable at 3440 — inside the run-to-run
spread.

The layer is additive. Rendering the same scene from the E6 commit and from this
one with `norelief`, the same sun and the same size, 783 pixels of 4 100 000
(0.02 %) differ, all within two pixels of the limb (antialiasing), mean channel
difference 0.012. At 4 000 km across the card the two are identical to the pixel.

**Where the relief lives.** One terrain texel is 0.117° ≈ 13 km. From the whole
Earth down to ~4 000 km across the card one texel is under 3 px and the layer is
truthful; below that it fades out (`reliefFade`) and the card is a flat plate
until S3's 1′ tiles can supply detail. A wider fade, tested to 6 px, was
rejected: at 3 000 km it produced a half-faded mush that is neither relief nor a
clean surface. Isobaths are off by default and hide themselves when 200 m of
depth spans fewer than a few pixels.

Two defects found on the way, both recorded because they would have cost a later
session the same hours:

1. **Three floats broke the uniform block.** Adding `showRelief`, `showIsobaths`
   and `reliefFade` as separate floats after the block's `vec3 sunVector` made
   Qt's runtime packing and qsb's std140 disagree: the sun vector stopped
   arriving and every view rendered as night, with no error anywhere. One
   `vec4 relief` fixes it. Test that would have caught it in seconds: render the
   same scene with the sun at 0° and at 180° — the images must differ.
2. **The harness's `--sun` never worked.** `Globe.qml`'s sun clock had
   `running: true`, so its first tick overwrote any sun passed from outside —
   silently, since E6. Hence the placar's earlier "terminator coherent with an
   explicit sun position" was judged on the clock's sun, not on the argument
   given. `sunFromClock` now lets a caller hold the sun still.

## E7, corte 2: the pointer reading (2026-11-29)

Hovering the globe now answers with the same words the CLI uses, fixed in the
card's lower-left corner over a dark wash (text straight on the limb is
unreadable):

```
Ponto      01°01'50.4"S  000°44'10.6"E
Altitude   −4723 m  (mar)
Fonte      ETOPO1 (NOAA/NCEI), grade de 0,25°
Resolução  27.8 km — erro mediano 29.8 m, p95 361.7 m
Referência nível médio do mar (geóide), não elipsóide WGS84
```

Read off the screen, twice, at the world view: `−2785 m (mar)` at 1°19'S 24°E and
`−4723 m (mar)` at 1°01'S 0°44'E, both matching `./bin/globefy query` on the same
cell and both stating resolution and datum.

**Why a helper and not the panel itself.** QML cannot read a 2 MB binary off the
local filesystem — `XMLHttpRequest` on `file://` comes back empty inside the shell
(Elsewhen's Globe.qml says so in a comment of its own) and `FileView` yields text.
The alternatives were megabytes of base64 on the GUI thread or a process per
hover. `bin/globefy-serve` keeps the grid in memory and answers one JSON line per
pointed degree, so `Geo.js` stays the single implementation and the GUI thread
does nothing but parse ~400 bytes.

| Metric | Measured |
|--------|----------|
| `pointerRay` per call | 0.5 µs (2000 calls in 1 ms, in the shell) |
| Request → reading on screen | 1–3 ms round trip through the helper |
| Helper process | only while the card is open; **0** processes with it closed |
| Helper RSS | 48 MB loaded (46 MB of it is node's own runtime, 2 MB the grid) |
| Requests | one per pointed degree and zoom bucket, 120 ms after the pointer settles |

The 46 MB of runtime is the price of reusing the CLI's implementation; nothing is
paid while the panel is closed. If that ever becomes unacceptable, the way out is
a compiled reader, not a second copy of the maths.

Three defects this corte produced, all fixed:

1. **Hovering turned the globe.** `onPositionChanged` ran `turnBy()` without
   checking `mouse.buttons`, so a pointer merely crossing the card dragged the
   camera — and the HUD then showed the reading of its own drift. It now rotates
   only while the button is down, and resets the drag anchor otherwise.
2. **`running: panel.opened` does not exist.** The `KeyboardPanel` exposes
   `open`; `opened` belongs to the `Panel`. The binding was `undefined`, the
   helper never started, and the only symptom was
   `Unable to assign [undefined] to bool` at the Process.
3. **The datum sentence was in English** in the HUD while the CLI printed
   Portuguese. It now comes from `Geo.referenceText()`, one place for both.

Not verified on screen: a tile reading. The tile branch itself is proven through
the pipe (`27.99 86.93 600` → 7 837 m, `tile de 1'`), and the refusal path was
read on screen (`tile não construído (rode: globefy tile 29.82 84.86)`), but the
synthetic pointer used here stopped delivering motion events after a couple of
seconds, so the successful tile reading was not captured. Confirming it takes a
real mouse: open the card, zoom to ~600 km over Everest (27.99 N, 86.93 E) and
hover — the `Tile` line must appear with `Resolução 1.9 km`.

## E7, corte 3: tiles on demand, and E7 closed (2026-11-29)

The helper now builds what it is missing. A request for a degree below the zoom
threshold whose tile does not exist answers from the grid and says
`tile em construção`; `bin/globefy tile` runs outside the request path; the next
request reads the file. The reason for a failure is remembered per degree, so a
pointer crossing a continent never spawns a process per mouse move. Guard rails:
one build per degree, at most 30 per minute, 30 s timeout, `mkdir` on demand.

Measured in `tests/serve.test.mjs` (5 tests, private cache and a stub builder, so
no test can touch the real one):

| Behaviour | Test result |
|-----------|-------------|
| World-zoom reading equals the CLI's cell | 37 m at the control point, 27.83 km resolution |
| Missing tile → built once → next request reads it | stub value 4 321 m, `Resolução 1.853 km`, one spawn |
| Failing build → reported with the reason, never retried | `source not found: … (run tools/build-terrain.sh once)`, one spawn for the degree, grid still answers (−322 m) |
| Cache cap and LRU | 405 files → 400 kept; `t_0`…`t_4` gone, `t_5` and the newest kept |
| Eviction cost | ~30 ms including the process start |

The real build could not be exercised on this machine: the ETOPO1 GeoTIFF
(~400 MB) is not in `~/.cache/globefy/etopo`, and downloading it was not done
here. The drift between the two paths is therefore untested end to end — the
stub proves the orchestration, `tools/dem-tile.py` proves the cut (it produced
the tile already in the cache, 27/86), and the failure path proves the honesty.

### What E7 delivered

- Hypsometric relief and bathymetry on the globe, classic palette, measured cost.
- A pointer reading that names resolution and datum every time, in the CLI's own
  words, from `Geo.pointerRay()` and `bin/globefy-serve`.
- 1′ tiles on demand, with a bounded cache and a remembered failure.

### What E7 does not deliver, and why that is fine

Relief stops at about 4 000 km across the card: ETOPO1's 5′ texture has 13 km
texels and pretending otherwise would draw squares and call them mountains.
Below that the card is a flat plate with a 1′ reading on it. Feeding the tiles
back into the shader as local relief would be a new layer with its own budget —
a post-v1 decision, not a missing piece of E7.

## UI pass before E8 (2026-11-29)

Three changes asked for by the owner, made against measured renders (same scene,
same explicit sun, `0°N 10°E` at 16 000 km, 900 px, so the two images differ only
by the change):

| Change | Before | After |
|--------|--------|-------|
| Graticule width | `smoothstep(0.5, 1.4, ·)`, about 2 px and bright | `smoothstep(0.18, 0.55, ·)`, about 1 px and quiet |
| Outer halo | `halo × 0.55 × alpha` | `halo × 0.22 × alpha` |
| Atmospheric band at the limb | `× 0.22` | `× 0.09` |
| Inner rim glow | `pow(rim, 3) × alpha × 0.60` | `× 0.30` |

Judged by eye on the pair, not by the numbers: the graticule still reads as a
grid, the limb no longer competes with the surface, and nothing else moved —
the relief, borders, terminator and ice are pixel-identical outside the limb band.

**Language.** Every string a user can read is now American English: the HUD
labels (`Point / Elevation / Source / Resolution / Datum`), the card's footer, the
map/sea words, the datum sentence (one place, `Geo.referenceText()`), the tile
notes (`building tile`, `unreadable tile`, the builder's own failure line) and the
CLI's human output. Tests assert the new text; the Portuguese quoted earlier in
this file is history and is left as it was measured. E10's i18n will add
Portuguese as a translation, not as a second hand-written set.

The HUD's dark wash now hugs the text instead of holding a fixed 430 px width.

## E8, corte 1: radio density on the globe (2026-11-29)

Stations are now geography. At world zoom the globe paints one texel per 1° cell,
additively in violet, and the clusters read where they should: Europe, India,
Japan, the Brazilian coast, South Africa — checked in the offscreen harness and
then live, on the night side, which is also the proof that the layer is drawn
after the terminator and survives it.

Two findings shaped the result, both measured:

| Finding | Consequence |
|---------|-------------|
| Qt never decodes PPM (`Image.status` sits at `Loading` for ever) | the feeder now writes `radio-density.png` from the same buffer as the PPM; a test asserts the two carry identical pixels |
| The texture is far darker than it looks: only 3.3 % of cells hold a station, median non-empty 0.125, densest 0.58 | the ramp is 0.01..0.22 with gain 0.38; a ramp to full white left the layer invisible and a gain of 0.60 blew it to white |

The colour went through three trials before it settled: pale blue read as haze,
gold read as desert, and violet — a hue the hypsometric palette does not contain —
reads as signal over any surface.

Contract in `docs/specs/S4-radio-layer.md`, which also fixes what cortes 2 and 3
must do: stations from `radio.ppm` filtered in the helper, a card whose play
button goes through `player/globefy-player`, and search over `meta.json`.

## E8, corte 2: individual stations at region zoom (2026-11-29)

At region zoom the globe now marks the stations themselves. `radio.ppm` — which
has carried station *k*'s latitude, longitude, bitrate+flags and rank since E2 —
is read in the helper, filtered to the visible cap, sorted by rank and returned
as at most 300 marks with an explicit `truncated` flag.

| Behaviour | Measured |
|-----------|----------|
| Warm `stations` request (10 240 slots scanned) | ~9 ms |
| Reading request for comparison | ~1.1 ms |
| São Paulo at 800 km | 182 stations, none truncated |
| São Paulo at 1 500 km | 308 in the cap → 300 returned, `truncated: true` |
| Cold start of the helper | ~43 ms (node), paid once when the card opens |

`Geo.project()` is the new mathematics: the inverse of `pointerRay()`, returning
`visible: false` for anything on the far side of the limb, so a station behind the
sphere is *absent* rather than drawn at the edge. Two node tests pin it — a
projection cast back through `pointerRay()` must land on the same pixel and the
same degrees, and the far side must not produce a mark.

On screen, at 800 km over São Paulo: a tight cluster over the capital, stations
scattered across the interior and the coast, and stations whose coordinates are a
country-centroid estimate (flag bit 0) drawn at 45 % opacity — an estimate must
not look like a survey. At world zoom there are no marks at all: the panel clears
them above 4 000 km, where the density layer has taken over.

The marks are recomputed once per gesture, on a 250 ms settle, and hidden while
the globe is being dragged: 300 JS projections per frame would spend the GUI
budget on something nobody can read while it moves.

## E8, corte 3: the card and the search — E8 closed (2026-11-29)

The last cut of the radio layer, and the first place in the plugin where a click
does something: a search field, a list of matches, a station card, and a Play
button that runs `bin/globefy play <idx>` — never the daemon directly, so the
player stays the single owner of the stream.

| Piece | What it does |
|-------|--------------|
| `search <query> [limit]` in the helper | scans `meta.json` once loaded (1.5 MB, loaded on the first search, not at startup), folds diacritics, matches name, country or country code, returns up to 50 |
| `station <idx>` in the helper | the full record for one station, for the card |
| the field | 220 ms debounce, Enter selects the first match, Esc clears |
| the list | eight rows, name · country · bitrate, hover highlight |
| the card | name, country · cc · bitrate · codec, a warning when the coordinates are a country centroid, Play, Stop and close, plus the player's last word ("playing", "the player refused (exit N)", "stopped") |
| the marks | clickable since this cut: a mark opens its card |

Numbers: a warm `search` costs ~6 ms (1.5 MB `meta.json` parsed once), a
`station` ~1 ms, and the card is drawn from that reply.

What was verified on screen, and what was not:

- **Verified**: the search field and eight real results for "jazz"; the card for
  the first of them (name, country, bitrate, codec, buttons); the status line
  changing to `playing` after the button's Process ran.
- **Not verified, deliberately**: that pressing Play starts audio. The Process
  and its handler were exercised with `globefy status` substituted for `play`,
  which proves the wiring without starting a stream on the owner's speakers
  uninvited. The `play` argv differs from it in one word.

## Two adjustments after living with E8 (2026-11-29)

**The player controls are buttons.** Play, stop and close were rectangles with
words; they are now `qs.Ui` `Button`s carrying Font Awesome glyphs — `\uf04b`,
`\uf04d`, `\uf00d` — at a fixed 36 × 26 so the row never shifts, which is the
style Radio Atlas uses in the same shell.

**A city is a place, not a station name.** Typing "curitiba" used to answer nothing,
because the search only looked at station names and country codes. It now also
resolves the word as a *place* and answers with the stations nearest it:

| Piece | Detail |
|-------|--------|
| `assets/gazetteer.bin` | 32 185 places, 1.1 MB, built by `tools/build-gazetteer.py` from GeoNames `cities15000` (CC BY 4.0, attributed in `NOTICE.md`); packed as `GFZ2`, sorted by folded name |
| the entry | folded name (ASCII, lower case) + display name (UTF-8, so the header reads "São Paulo" and not "Sao Paulo") + lat/lon + population + country |
| lookup | binary search for the prefix, then the most populous match — "springfield" answers with the biggest one, not forty; needles under four characters must match exactly |
| the answer | `place` + `nearby`: the closest stations measured from that place, with `km` each |
| on screen | a header row "Near São Paulo · BR" and rows like "some FM · BR · 78 km" |

Measured warm: a search that lands on a place costs 12–17 ms (10 240 stations
scanned for distance), one that only matches names 0.4 ms.

**The limitation, stated rather than hidden:** only GeoNames' canonical name is
indexed, so "Lisboa" does not find "Lisbon" and "München" does not find "Munich".
Alternate names would multiply the file several times over; if that becomes
annoying, the place to fix it is the builder, not the search.

## Five faults found by using the player (2026-11-29)

Reported by the owner after listening to a station, which is the only test that
finds these.

**1. It played the wrong station.** The panel called `globefy play <idx>` with a
bare number; the CLI reads a bare token as a *text query*, so "57" played
"057 radio" of Ghana instead of the station at index 57. The index is `#57`. Now
proved, not assumed: `play --dry-run` (added for exactly this) prints what would
start.

| Command | Resolves to |
|---------|-------------|
| `play --dry-run '#57'` | index 57 — Sertaneja 106.7 |
| `play --dry-run '57'` | index 1540 — "057 radio", Ghana |
| `play --dry-run '#988'` | index 988 — Antena 1 FM 91.3 / Juiz de Fora − MG |

**2. The audio was quieter than Radio Atlas.** Ours launched mpv with
`--volume=80`; Radio Atlas passes `--volume=100`. Unity now, and the daemon's
default volume with it.

**3. The field said the wrong thing.** "search a station or country" →
"search a station, country or place", which is what it actually does since the
gazetteer went in.

**4. The list could not be used from the keyboard.** Down and up move through the
dropdown (skipping the headers), Enter takes the highlighted row, Esc clears. The
highlighted row is tinted. The movement was checked in the shell log
(`choice=2 row="Rádio Catedral FM 102,3 MHz (Juiz de Fora - MG)" order=14`); the
key bindings themselves are declarative and were not exercised by a real
keystroke.

**5. The transport row is Radio Atlas's.** previous `\uf048`, play/pause
`\uf04b`/`\uf04c`, next `\uf051`, stop `\uf04d`, mute `\uf026`/`\uf028`, then
close. Previous and next walk the list the card is showing — the station's
neighbour on screen, which is what the eye expects from a list of results. Mute
is the player's volume (0 / 100), never the owner's sink, which stays where he
put it.

**Also, unnoticed until then:** a multi-word search answered nothing, because the
needle was matched as one substring. "antena juiz de fora" found no station —
though it is a place plus a name. Every token must now appear; the order does not
matter. `tests/cli.test.mjs` (3 tests) and a token test in `tests/serve.test.mjs`
pin the two behaviours.

## Three more, and the cause of the white list (2026-11-29)

**1. Play did not pause.** `playSelected()` never set `audioPlaying = true`: an
earlier text replacement had missed (a comment had been inserted between the two
lines) and nothing complained. The flag stayed false, so the button always took
the "nothing is playing" branch and restarted the stream. The flag is no longer
guessed: after every action the card reads `globefy status` and takes the state
from MPRIS (`'status': <'Paused'>`, `'volume': <1.0>`), so a stream that ends by
itself also puts the buttons back. Proved in the running shell, without sound:

    togglePause issued "pause"
    status read  {'status': <'Paused'>, 'title': <''>, 'volume': <1.0>}
    after        playing=true paused=true status=paused

**2. The results list was a white slab.** Not a theme colour: with
`pragma ComponentBehavior: Bound` a `Repeater` delegate must declare
`required property int index`. Without it, `index` throws
(`ReferenceError: index is not defined`, once per row), the colour binding dies,
and `Rectangle` falls back to its default — white. My own arrow-key patch
introduced it. The list also now sits on the HUD's veil
(`rgba(0,0,0,0.55)`, border `rgba(1,1,1,0.10)`) instead of a bare stack of
translucent rows.

**3. The field's border was magenta.** Focus used `radioColor` (`#8a4fd8`, the
station violet). It now uses the card's own neutral border, a little brighter
while typing (`0.30` against `0.10`).

**4. Choosing a station plays it.** Picking a row in the search (or pressing
Enter on it) used to open the card and wait for the play button. It now starts at
once. The E9 rule forbids audio nobody asked for — an open panel, a hover, a
restored session — and a chosen station is the ask; the roadmap's wording was
narrowed to say exactly that. Verified in the running shell: selecting the first
row of "juiz de fora" left MPRIS at `Playing`, title
"Antena 1 FM 91.3 MHz / Juiz de Fora - MG", twice in a row.

**5. The marks were violet; a click could not choose a station.** The radio layer
took a hard-coded `#8a4fd8`. It now reads the active theme's `bright_red` from
`~/.local/state/omarchy/current/theme/colors.toml` — for Templair Knight that is
`#de6145` — falling back to the ANSI `red` and then to the shell's `urgent`, so a
theme switch moves the colour without touching the code. `bright_red` first
because several dark themes have a grey for `red`, and grey on a globe is nothing.

Clicking the globe now chooses the station under the pointer. A press and release
within 5 px and 600 ms is a click; anything else is a drag and chooses nothing.
The click becomes a degree (`Geo.pointerRay`), the helper answers with the nearest
station inside a tolerance of ten pixels' worth of ground (`nearest lat lon km`),
and that answer takes the same path as a click on a mark: card open, audio
started. Proved at global zoom with a click computed over Paris: ray
`48.85, 2.35`, tolerance 257 km, reply `idx 569 Rire et Chansons Canulars (FR)`,
MPRIS `Playing`, card on screen reading
"Rire et Chansons Canulars · France · FR · 128 kbps · MP3" with the pause glyph lit.

## The globe learns to say names (2026-11-29)

The sphere named nothing. Countries, first-level divisions and cities now appear at
the scale where each is useful — countries from the overview in, states only when a
region fills the view, cities by rank (contract in `docs/specs/S5-place-labels.md`).

| Piece | Detail |
|---|---|
| data | `assets/gazetteer.bin` rebuilt as `GFZ3` (adds the admin1 code), and `assets/regions.json`: 210 countries and 2 737 first-level divisions |
| anchor | population-weighted centroid of the region's own cities, longitude averaged as a vector — a geometric centroid puts "Brazil" in the Amazon and "Canada" in the tundra |
| scale | ≥ 9 000 km: countries only, at most 42 weighted by summed city population; 3 000–9 000: + cities over 500 000; 900–3 000: + states; < 900: cities over 20 000 |
| placement | the panel projects each candidate and keeps it only if its text box (width includes the letter spacing) does not overlap one already placed — greedy, in priority order, on the settle timer, never per frame; dropped rather than moved |
| look | countries uppercase, letter-spaced, with a dark outline so a name over ice or desert still reads |

Two faults of the first attempt, both seen on screen and fixed: boxes measured
without the letter spacing, so "FRANCE" and "SLOVENIA" printed as one word; and
every small country of Africa at once, which is why the weight ordering and the cap
of 42 exist.

The gazetteer's version bump broke the city search for a few minutes — the reader
still expected `GFZ2` and refused the file silently. Two tests now pin the layer:
countries only at 20 000 km, cities and states at 400 km, and nothing invented in
the empty South Pacific.

## State and urban boundaries, drawn from a distance field (2026-11-29)

The globe had coastlines and country borders baked into the base map at 2048 px;
states and cities had no lines at all. Both now appear, each at its own scale, and
the line width is chosen in the shader so it stays one screen pixel at any zoom
(contract in `docs/specs/S6-divisions.md`).

| Piece | Detail |
|---|---|
| data | Natural Earth `ne_10m_admin_1_states_provinces_lines` (32 557 parts) and `ne_10m_urban_areas` (12 106), rasterised to 8192 × 4096 |
| field | distance in texels, 16-texel cap, encoded as 8 bits: `divisions-states.png` 1.11 MB |
| area | the urban footprint as coverage: `divisions-urban.png` 0.13 MB |
| scale | states fade in 9 000 → 4 000 km; the urban area 2 600 → 1 200 km; nothing at the whole-Earth view |
| width | half width = `degPerPixel × 0.5`, so the line is 1 px + 1 px of antialias at every scale |

Two faults found by looking, both now pinned by tests: the relaxation added no cost
to horizontal neighbours, so distance spread for free and a one-texel line came out
46 texels wide — grey bands instead of lines; and `np.roll` wrapped the grid, so a
line at the north pole leaked into the south.

The cities are an area and not an outline, and that is a limit of the field: at
700 km one screen pixel is 0.008° while one texel is 0.044°, so an outline came out
as a chain of blocks. Stated in the spec rather than hidden.

## A title bar, and a way to ask for the keys (2026-11-29)

The search box floated over the globe with nothing to anchor it. The card now has
a bar across the top: the pill's own glyph (U+F01E7) and the word **Globefy** on
the left; the search field and a `?` button on the right.

The help opens from the button or by typing `?` with the field empty — the field
takes the key only when nothing is being typed, or a question mark could never be
searched. It lists what exists: type to search, up/down through the results, enter
to open and play, click a mark or the globe, drag to turn, wheel to zoom, `?` for
the list, esc to close.

While it is open, a scrim dims the globe and the place names are hidden: they were
bleeding through the veil and competing with the text. Esc closes it and returns
focus to the field. The footer lost its redundant "Globefy ·" — the bar says it
once — and gained "? for keys".

Verified with real keystrokes through `wtype`: `?` opened the panel, Esc closed it
with the field focused again, in the running shell.

## Country, state, city — in that order (2026-11-29)

The owner saw capitals where states belonged. The cause was in the helper: cities
entered at 9 000 km while states waited for 3 000, so the band between them named
São Paulo, Rio and Belo Horizonte with no state names at all.

| Visible width | Countries | States | Cities |
|---|---|---|---|
| ≥ 9 000 km | 42, by weight | — | — |
| 4 000 – 9 000 km | yes | up to 48 | — |
| 1 500 – 4 000 km | yes | yes | over 2 M |
| 700 – 1 500 km | yes | yes | over 300 k |
| < 700 km | yes | yes | over 20 k |

Typography follows rank: country upper case, bold, wide spacing; state upper case a
step smaller (9.5 against 11) with tighter spacing; city in lower case, 8.5. Seen on
screen at 5 000 km (states only: PARÁ, MARANHÃO, MINAS GERAIS, SÃO PAULO…) and at
1 800 km (BRAZIL, MINAS GERAIS, SÃO PAULO, RIO DE JANEIRO with belo horizonte, rio de
janeiro, são paulo below them). A node test pins the order.

## The land went black when zoomed in (2026-11-29)

Reported as an observation after the label work; it was a real fault. At 1 800 km
the continent lost every colour and read as near-black: one number, `reliefFade`,
controlled both the hypsometric palette and the baked hillshade, and it fell to 0
once one terrain texel covered 3 px.

They answer different questions. The **palette** — which band of altitude or depth
a place sits in — stays true at any scale; the **hillshade** does not, since
magnified it invents slopes that were never measured. Split into `reliefPalette`
(slow fade, floor 0.5, packed into the vec4's z) and `reliefShade` (fast fade, w),
without adding a uniform and without moving the block's layout.

Measured on screen, same region, before and after: mean RGB `19,28,31` → `61,64,45`,
luminance 25.8 → 56.8. The land is now green and olive with brown highlands, the
ocean keeps its depth bands.

## A disc for every city (2026-11-29)

City names had nothing marking the place — the text sat over the coordinate and
covered it. Each city now carries a white disc on its coordinate, with the name
starting to its right and vertically centred.

| Population | Radius (screen units) |
|---|---|
| 20 000 | 1.9 px |
| 1 000 000 | 3.3 px |
| 10 000 000 | 4.5 px |

Logarithmic, fixed in screen units, with a dark rim: comparable between cities,
unchanged by zoom, legible over sand and ice. Seen at 1 400 km across Minas
Gerais and São Paulo: *belo horizonte* with a visibly larger disc than *franca*,
*uberaba* or *ribeirão preto*, names no longer covering their marks.

## The README stopped lying (2026-11-29)

It still described the project of three slices ago — "Early. Foundation (S0), radio
catalogue (S1) and the elevation build (S2)… the globe surface comes after them" —
and offered `omarchy plugin add https://github.com/…`, a URL that does not exist
because publishing was deferred. A README is a claim; that one was false in two
places.

Rewritten against what is there, with a real capture (`docs/screenshot.png`, the
globe at 3 000 km across central Brazil). It now says plainly: **not published
yet**, `scripts/deploy.sh` then `omarchy plugin enable <id>`; the keys; the CLI
including `play '#988'` and the bare-word trap; and a "what it does not do yet"
section that names the 1′ tile path never run on real data, the canonical-only
place names, the boundary resolution below 700 km, the city footprint, and the
96 MB the helper actually holds.

The commands were checked before being written: `omarchy plugin enable <id> [placement]`
and `omarchy bar set <id> <key> <value>` are what this Omarchy accepts, and
`omarchy plugin list` reports the id as enabled.

## E10 — the finish (2026-11-29) — the ten steps are closed

**The two languages.** Every sentence the panel says now lives in `i18n.js`, in an
`en` and a `pt` table, with dotted keys (`search.placeholder`, `hud.elevation`,
`btn.prev`…). The language comes from the new `language` setting (`auto`, `en`,
`pt`) or, under `auto`, from the session locale. `tr()` falls back to English for a
key missing in the other table, so a gap shows as a wrong word, never as a blank.

Strings that are the same word in both languages stay as they are — ETOPO1, WGS84,
p95, Datum, Tile. Place names are not translated: they are GeoNames' canonical
name, and "Germany" is "Germany" in Portuguese too. That is the data's limit, not
the interface's.

Verified on screen in both languages, with real input: `language pt` → "buscar
estação, país ou lugar", the footer "arraste para girar · roda para zoom · ? para
atalhos · Esc para fechar", and the help panel headed "Teclado"; `language auto`
with the session locale `en_US.UTF-8` → back to English.

**What else E10 carried.** The shortcuts and help overlay (already delivered), the
README rewritten against the real project with a capture at 3 000 km, the manifest
at **1.0.0**, the `v1.0.0` tag and the `git bundle` at
`~/Projects/globefy-v1.0.0.bundle` — the repository in one file the owner can copy
wherever he keeps backups.

## Published, with the details stripped (2026-11-29)

The repository is public at <https://github.com/marcoarcosta-maker/globefy>, marked
in the README as **in development** — interface, data formats and behaviour may
change between releases.

Before it went up, the working tree was scrubbed of what identifies a person or a
machine:

| Removed | Where it had been |
|---|---|
| the owner's city, 23 times | examples in `README`, `PLACAR`, the S2/S3 contracts, comments in `Panel.qml`, `bin/globefy-serve`, `tools/build-gazetteer.py` and the test fixture, now São Paulo |
| the coordinates used as a control point | the two measurement tables — the values stay, marked "a low coastal point", with the reason in a footnote |
| an absolute home path | a test probe, now portable |
| screen model and GPU memory | two `PLACAR` lines, one about DPR and one about the place index |
| one sentence about what comes after v1 | the roadmap |
| the full name | `LICENSE` and `manifest.json`, now the GitHub handle — weaker for a copyright notice, and the owner's call to revert if he prefers |

**The published history is one commit** (two after this note). The local repository
keeps all 48, and several of them say what was removed and where; pushing that
history would have published the very thing being taken out. The two repositories
are therefore not the same object: the public one has no history before today, the
private one has the whole record. A `v1.0.0` tag exists in both, at different
commits.

Verified on a clone taken **from GitHub**: no match for the city, the home path, the
screen model or the full name; 34 node tests and 52 Python tests pass there.

## CI: the first four runs failed, and why (2026-11-30)

`.github/workflows/ci.yml` ran four times on the first publication — three
pushes and the tag, between 02:31 and 02:32 UTC — and failed all four, in 12 to
23 seconds. Three causes, none of them in the plugin that ships:

| Symptom | Cause | Fix |
|---------|-------|-----|
| `ModuleNotFoundError: No module named 'numpy'`, 3 errors and 1 skip in `tests/test_assets.py` | the runner has neither numpy nor Pillow; the workflow installed Python and Node only | the workflow installs both before `scripts/check.sh` |
| `KeyError: 'near'`, exit 2, empty stderr in `tests/feeds/test_near.py` | Python 3.12's argparse refuses a value that begins with a minus and is not a plain negative number: `--near -23.55,-46.63,120` became "expected one argument". The feeder's `Parser` reports argparse errors as `{"ok": false}` on stdout, so the test saw a missing key instead of an error | `join_split_near()` rewrites the two-token form into `--near=…`; the tests use the single-token form and one test pins the split form |
| `Cannot find module '…/tests'` in the node step | Node 22 does not accept a directory as a `node --test` argument; Node 26 does, which is why it passed here and failed there | `node --test tests/*.test.mjs` |

`Service.qml` has always passed `--near=…`, so no count and no reading was ever
wrong on screen: the defect lived in the test's calling convention. The feeder
toleration was added anyway, because a person typing the CLI at a negative
latitude meets the same argparse refusal.

Re-run under the runner's own Python (3.12.16, numpy and Pillow installed): 10
asset tests, 43 feeder tests and 34 node tests, all passing, none skipped.

## A place name left the card (2026-11-30)

Reported by the owner after zooming in: names appeared outside the panel, over
the desktop. Two facts, both geometric:

- The card is clipped by `KeyboardPanel` only while it morphs
  (`clip: root.morph < 1`); settled, nothing clips, and the layer-shell window
  covers the screen.
- `Geo.project()` calls a point visible for the whole near hemisphere, and
  `radiusPx = 0.47 · min(w,h) · 20015 / visibleKm` grows without limit: at 400 km
  over an 860-px card it is 20,225 px. The helper sends candidates within
  `0.62 × km` — 248 km — which project 787 px from the centre, 357 px beyond the
  card's half-width of 430 px. Only about 135 km of ground fit the half card at
  that zoom, so most candidates must be dropped, not drawn.

Fix, in two layers: the card clips (`clip: true`), and `placeLabels()` keeps a
name only when its box fits whole inside it (`Geo.boxFits`, new) — dropped, not
clipped, the same rule the labels already followed for overlap. Two node tests
pin the predicate and the zoomed case.

Verified on the running shell, 400 km over São Paulo, with the same instrumented
camera for both shots: before, `JAHÚ`, `rio claro`, `batatais` and
`itapetininga` were painted over the terminal beside the card; after, no name
outside the card, and the names inside are the ones whose box fits. The
whole-Earth view was re-checked in the same session: countries named inside the
card as before; a name that no longer fits is dropped rather than cut.

**Found on the way, fixed the same day** — see the next entry. The footer's
kilometres were the camera's nominal scale (`degPerPixel = visibleKm / min(w,h)`,
linear) while the sphere was orthographic (`radiusPx`): at 400 km the linear
reading was 0.465 km/px and the sphere's centre 0.315, a factor of 1.47.

## One scale for the sphere and the layers (2026-11-30)

The divergence recorded in the entry above is fixed. There were two scales: the
sphere was drawn with `radiusPx = 0.47·min(w,h)·20015/visibleKm` — an
orthographic disc, where a point `θ` from the centre lands `r·sinθ` away — while
every layer that measures degrees computed
`degPerPixel = (visibleKm/111.32)/min(w,h)`, a *linear* scale belonging to a
different projection. They agree at the whole-Earth view and part company as the
disc outgrows the card.

One law now, in `Geo.js` and used by everything:

- `visibleKm` is the arc across the cap the disc shows: 20 015 km is the whole
  Earth, because an orthographic disc is one hemisphere;
- `radiusPx = 0.47·min(w,h) / sin(visibleKm / 2R)`, clamped at the whole Earth —
  the margin (`0.47`) is what leaves the atmosphere its room outside the limb;
- `degPerPixel = 57.2958 / radiusPx` and `kmPerPixel = 6371.0088 / radiusPx`,
  the local scale at the centre of the card, where the projection is
  undistorted. The shader's line widths, the relief and radio fades and the
  click tolerance all read that one number now.

| Quantity | Before | After |
|---|---|---|
| `degPerPixel`, whole Earth, 1600-px item | 0.1124 °/px | 0.0762 °/px |
| `degPerPixel`, 400 km, same item | 0.002246 °/px | 0.002391 °/px |
| Division line, half width `degPerPixel·0.5` | 0.74 px — 1.5 px painted, not the 1 px S6 claims | 0.50 px, 1 px + antialias |
| Click tolerance, 10 px of ground at 400 km, 860-px card | 1 km | 4.9 km |
| `radiusPx` at 400 km, 1600-px item | 37 628 px | 23 959 px |
| Zoom-out limit | 40 000 km (an arc no hemisphere has) | 20 015 km |

**Measured, not assumed.** Same scene, same explicit sun, 20 015 km, 2560 × 1600,
`tests/offscreen/render.qml`: the two trees differ in 1.87 % of pixels (76 630),
maximum channel difference 22, against a run-to-run floor of 0.002 %. The cause
was isolated to the single binding by rebuilding with only `degPerPixel` reverted
(0.002 % again). What changed is the hillshade: one terrain texel now covers
1.54 px at the whole Earth instead of 1.04, and `reliefShade`'s fade (1.5 → 3 px
per texel) has just begun — 0.998 instead of 1.000. The disc itself is
pixel-identical, as it must be: at 20 015 km both laws give the same radius.

**Cost unchanged.** `scripts/bench-globe.sh 1440 1440 6`, three runs each:
874/876/874 frames against 875/873/875, GUI thread 0.083 ms per frame in both.
Only uniform values changed; nothing was added per frame.

**The calibrations moved with the scale.** Everything that compared `visibleKm`
to a threshold was tuned on screen against the old linear reading, so each edge
was mapped through the same law, `km' = 2R·asin(km/20015)`, which leaves the
card showing the ground it showed then:

| Where | Old | New |
|---|---|---|
| place names: states from | 9 000 | 5 943 |
| place names: cities from | 4 000 | 2 564 |
| place names: cities ≥ 2 M from | 1 500 | 956 |
| place names: cities ≥ 300 k from | 700 | 446 |
| state boundaries fade in over | 4 000 → 9 000 | 2 564 → 5 943 |
| urban footprint fades in over | 1 200 → 2 600 | 764 → 1 660 |
| station marks give way to the density layer | 4 000 | 2 564 |

The existing tests were not touched and still pass, which is the point: the
screen names the same places at the same zooms.

**Verified on screen** in the running shell, three zooms: the whole Earth at
"20015 km" with the halo intact and every country name inside the card; 400 km
over São Paulo, footer reading 400 km while the card spans about 426 km — the
disc's arc is the number, the card is the 6 % wider margin — and no name outside
it; 1 800 km over Minas Gerais with states in capitals, cities below them and
division lines thin and continuous.

## Coastal towns drawn at sea, and the footprint that was not a boundary (2026-11-30)

Two reports from the owner, one root cause each, and one answer for both.

**1. At 150 km, towns stood in the water** — `macaé` was the example. The
coordinates were right: the base map's own mask says land at that texel, and the
source says the sea is 0.9 km east of the town's centre. What was wrong was the
map's resolution: 4096 × 2048 is 0.088° per texel, and at 150 km the card spans
160 km — **one texel over 53 screen pixels**. The shoreline was not a line but a
53-pixel gradient, and a town 8 px from the water sat inside it.

**2. The city layer was a built-up area, not a municipal limit.** Confirmed in
the builder: `ne_10m_urban_areas`, at 4.9 km per texel. At close range that was
a grey smear which covered the sea as readily as the town — visible in the
before-shot beside `macaé`. The owner asked for the municipal outline.

Both are the same missing thing: geography at the scale being shown. The answer
is `docs/specs/S7-fine-geography.md` — a tile per degree block, cut on demand
from the vectors, sampled in the fragment's own latitude and longitude:

| Piece | Measured |
|---|---|
| tile | 8° × 8° (16° above 50° N/S), 2048², 0.435 km per texel |
| R | land mask drawn at 2× and downsampled; the shader thresholds it, so the coast is one pixel at any magnification |
| G | distance to the nearest municipal boundary, 8 bits over 16 texels — the S6 method, so the line is a width in degrees |
| build | **1.3 s** on one core, 189 KB per tile, outside the request path (the panel is told "building" and asks again in 1.5 s) |
| cache | 120 tiles by age; nothing is added to the shipped package |
| asked for | below 600 km, where the card spans ≤ 640 km — inside one tile |

The municipal ring runs along the coast as well as along its neighbours, so the
first tile drew a boundary line over the sea. The builder now subtracts the
land mask's own edge, dilated by two texels, before measuring the field: the
shore is drawn once, by the mask.

The urban footprint was removed with it: `divisions-urban.png` (0.13 MB), its
image, its sampler and its shader branch are gone, and `division.y` is a retired
slot so the uniform block does not shift. **The municipal line that replaced it
was itself removed a few hours later** — see the next entry, which supersedes
the last sentence of this one.

**Verified on screen**, same camera before and after: 150 km over Macaé — before,
a 53-px gradient and a grey smear over the ocean; after, a thin coast line,
Macaé's disc on land, and the municipal mesh of Rio de Janeiro state (the tile
covers ±4°, so `cabo frio`, `búzios` and `araruama` appear in their own
municipalities). At 500 km the same mesh over Rio and Espírito Santo; at 900 km
the tile is dropped and the base map returns — the coast softens, and nothing
else changes, with no seam at the box edge.

Tests: 99 (43 feeder, 14 assets and tiles, 42 node). The four tile tests build a
one-degree tile from hand-written GeoJSON — a polygon for the land mask, a line
for the municipal field, a ring that follows the shore to prove the shore is
subtracted, and a tile of open sea that must come out all water. The three
helper tests drive the on-demand path with a stub builder: cut once, answered
from the file afterwards, the municipal flag read from the sidecar, and 16° tiles
above 50° latitude where a degree of longitude is shorter.

**Found while measuring, not fixed:** the tile box is one per view, so the panel
must keep the camera inside it — above 600 km it does, by not asking. A view
wider than one tile at close zoom would need four textures and a seam policy;
that is a different piece of work.

## The municipal line, removed the same evening (2026-11-30)

The owner looked at the municipal mesh on screen and asked for it to go: *"não
gostei do aspecto das divisas municipais… isso vai desonerar o projeto e não
trará tanto prejuízo para a experiência final"*. The judgement is his and the
argument holds: the layer cost 208 MB of IBGE data (5 MB per state), a licence
to attribute, and a drawing dense at every scale where it appeared — for a limit
the map already implies through the state boundaries, the city names and their
discs.

What went with it:

| Removed | Where it had been |
|---|---|
| the municipal distance field (G) | `tools/build-geo-tile.py`: `municipal_sources()`, `distance_field()`, the shore subtraction, the sidecar |
| the sidecar and its flag | `bin/globefy-serve`: `geoTileInfo`, `geoSidecar`, `municipal`/`size` in the reply |
| the drawing and its uniforms | `shaders/globe.frag`, `globe.vert`: the block, `geo2`, the ink mix |
| three properties and one vec4 | `Globe.qml`, `Panel.qml`: `geoSize`, `geoMunicipal`, `geoMuniTexels`, `geo2` |
| three tests | two in `tests/test_geotile.py`, one in `tests/serve.test.mjs` |
| the IBGE reference | `NOTICE.md`, and the install command in `README.md` and S7 |

What stayed: **the place names and the discs** — the owner's explicit request —
and the coast, which was the defect the tile exists for. The tile is now a
single channel: 189 KB → **17 KB**, and 0.46 s to cut (see below).

Nothing replaced the municipal line. The base map draws states and nothing below
them, and the README says so rather than leaving the gap to be discovered.

**The removal exposed a worse defect underneath.** Rebuilding a tile from the
running app answered `failed: ModuleNotFoundError: No module named 'numpy'` — in
the journal, not in any test. The builder imported numpy and Pillow, like the
other asset builders, but unlike them it is spawned by the panel's helper at
request time, and the shell's `PATH` finds `/usr/bin/python3`, which here has
neither. Every test passed because the tests ran it with an interpreter that
had both. The lesson is the shape of the bug: a tool that runs inside the app
must run under the interpreter the app will find.

The builder is now standard library only — an active-edge scanline into a
`bytearray`, a 2×2 average for the antialiasing, and a grayscale PNG written
with `zlib` in thirty lines. Measured on the bare system interpreter: **0.46 s**
for an 8° tile, 17 KB. (The tile it produced that evening was striped in rows;
the next entry is that defect and its fix.)

Verified: the cached tiles were wiped and the IBGE files removed from
`~/.cache/globefy/ibge/`; the tile is then cut by the running shell, with
`/usr/bin/python3` (no numpy, no Pillow — checked), and on screen at 150 km over
Macaé the coastline is the same sharp line as before, the municipal mesh is
gone, and every city name and disc is where it was. Tests: 96 (43 feeder, 12
assets and tiles, 41 node), green on Python 3.14 and 3.12.

**A test-harness race, found by CI and not here.** The elevation-tile test waited
for the stub's file to *exist* before asking again; on a slower filesystem the
helper read a file whose bytes were not there yet, answered from the grid and
the assertion failed (-322 instead of the stub's 4321). It had been latent since
E7 and never lost locally. The test now waits for the file's full size.

## The map came out scratched (2026-11-30)

Reported minutes after the municipal line came out: zooming in, thin horizontal
scratches across the whole map. They were neither the data nor the shader — the
tile builder I had rewritten in the standard library that same evening filled
whole rows inside-out.

The cause was a half step in the scanline. An edge counts on the rows where
`ymin ≤ y + 0.5 < ymax`; the code counted it from the row **above** `ymin` and
dropped it a row late, so the row where an edge began received an extra crossing
at a wrong x, the even-odd pairing inverted and that row flipped between land and
sea. A coastline has a vertex every few pixels, so most rows carried such an
edge: the whole tile came out striped.

| Same tile, against a render by PIL | Land | Texels off by > 64 |
|---|---|---|
| before the fix | 76.87 % | 430 708 |
| after the fix | 86.83 % | 1 157 (the coast's own antialiasing) |
| reference | 86.85 % | — |

**Why it got past me.** I checked *points* — Macaé's texel, the sea 0.9 km to the
east — and they were right, because the bug lives in rows, not in places. The
150-km screenshot I looked at that evening was taken **before** the rewrite: the
tile in it was Pillow's. A raster needs a whole-image comparison against an
independent renderer, not a handful of probes.

Pinned now: `tests/test_geotile.py` builds a polygon whose top edge falls at row
12.8 and asserts that row 12 is sea. With the defect put back, it fails on that
exact row (127 ≠ 0); with the fix, it passes.

Verified on screen with tiles cut fresh by the running shell: 150 km over Macaé
and 300 km over Recife — no scratches, the coast continuous, the labels in
place. On clean rows the land-to-sea transition measures **one pixel**.

## City names keep their capitals (2026-11-30)

The owner, zooming: *"os nomes das cidades estão completamente em lowercase…
"são caetano" deve ser "São Caetano""*. Only the panel was at fault — it printed
`modelData.name.toLowerCase()`. The gazetteer's display name has always carried
the right case (San Paulo, São Bernardo do Campo), which is why the search
dropdown, the station card and the CLI were already right, and only the globe
was not.

Sampled before touching anything: 261 city labels over São Paulo, Recife and
Paris, **261** arriving with a capital — the data needs no repair. The line is
now `modelData.name`, and a test asserts that the helper's city labels match
`^\p{Lu}`, so a future change that decases them fails in CI rather than on the
map.

Verified on screen at 400 km over São Paulo: "São Paulo", "São Caetano do Sul",
"Santo André", "São Bernardo do Campo", "Bragança Paulista", with the state still
in CAIXA ALTA ("SÃO PAULO") beside the city — the two voices kept apart.

## The atmosphere, dimmed again (2026-11-30)

The owner: *"reduza mais um pouco, o brilho da atmosfera (halo)"*. The edge is
three additive terms — the outer halo, the band just inside the limb, and the rim
glow — and all three were cut by roughly a third, so the edge keeps its shape and
loses intensity, and nothing else moves:

| Term | Before | After |
|---|---|---|
| outer halo, `smoothstep(1.20, 1.0, r)` | 0.22 | **0.15** |
| band inside the limb | 0.09 | **0.06** |
| inner rim glow, `pow(rim, 3)` | 0.30 | **0.21** |

Measured on the same scene (0°N 10°E at 16 000 km, 900 px, explicit sun), mean
and p95 luminance in 0–255:

| Ring | Before | After |
|---|---|---|
| r 1.02–1.05 R, just outside the limb | 39.8 / 41.3 | 29.4 / 30.5 |
| r 1.05–1.10 R | 31.9 / 36.6 | 24.0 / 27.7 |
| r 0.95–0.99 R, the band inside | 135.1 / 207.6 | 124.6 / 196.0 |
| r < 0.70 R, the disc | 133.1 / 228.8 | 133.1 / 228.8 |

The disc is **pixel-identical** — 0 of 955 909 pixels differ — and so is space
beyond 1.25 R: the change lives on the limb and nowhere else. The dark rim
(`col *= 1 − 0.35·rim`) was left alone, because that is shading, not glow.

Verified on screen at the whole-Earth view: the halo reads as a suggestion rather
than a ring, and the limb is still legible.

## Globefy targets

| Metric | Target |
|--------|--------|
| GUI-thread CPU per frame while dragging | ≤ 0.15 ms |
| First hover after a new revision | ≤ 2 ms |
| Frames with the panel closed | 0 |
| Frames open, mouse still | ≤ 1 per second |
| RSS delta per active layer | **owner's decision, 2026-11-29: leave it.** Measured in parts below and accepted as is; the compact typed-array index (~4 MB instead of 25) was offered and declined, the risk of touching a loader proved by tests being worth more than 20 MB on a machine with memory to spare. Declared, ≤ 40 MiB — **met, measured in parts**: the helper's own node runtime is 56 MB before any data; the station catalogue adds 8, the place index 25, the regions 2. The delta the rule speaks of is 35 MB, inside the 40 MiB. An earlier note in this file called it a breach by comparing totals that included node's runtime, which the rule never counted — corrected here |
| Runtime size with both layers | ≤ 9 MB |
