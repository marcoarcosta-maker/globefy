# S4 — the radio layer on the globe

The contract for E8: stations become geography. Three parts, in this order of
implementation — density, individual stations, then the detail card and search.

## What the layer is

- **Density at world zoom**: one texel per 1° cell, painted as a signal over the
  map. It answers "where are the stations", not "how many exactly".
- **Individual stations at region zoom**: one mark per station, placed by its
  own coordinates, only for those inside the visible cap.
- **A card with the play button** on a chosen station: the only place where
  pressing something starts audio, and it goes through `player/globefy-player`.

## Data it reads

| File | Where | Encoding |
|------|-------|----------|
| `radio-density.png` | `$XDG_RUNTIME_DIR/globefy/` | 360 × 180 RGB; value `min(255, 20·log2(1+count))/255` in all three channels, one texel per 1° cell, row 0 = 90°N, column 0 = 180°W |
| `radio-density.ppm` | same | the same texels in P6 — for tests and the CLI, **not** for the GPU |
| `radio.ppm` | same | 256 × 200; station *k* at `(x = k & 255, y = 5·(k >> 8) + row)`, rows 0..4 = latitude, longitude, bitrate+flags, rank, reserved, each a 24-bit big-endian value |
| `meta.json` | same | per-station strings and numbers, index-aligned |

**Why the PNG exists.** Qt's image loader does not decode PPM: `Image { source:
"file:///…/radio-density.ppm" }` sits at `Loading` for ever and never becomes
`Ready`. The feeder therefore writes both files from the same buffer, and a test
asserts the PNG and the PPM carry identical pixels — the globe must not draw a
different map from the one the tests describe. `zlib` and `struct` are standard
library, so this costs the standard-library rule nothing.

## The density layer (corte 1, done)

- Sampler at `binding = 3`, name `radioDensity`; `uv` is the same equirectangular
  coordinate as the base map, so the two are aligned by construction.
- Uniforms appended after the relief block: `vec4 radio` (`x` = showRadio,
  `y` = fade) and `vec4 radioTint` (the layer's own colour).
- **Colour**: violet `#8a4fd8`, mixed additively. The hypsometric palette has no
  violet, so the layer can never be mistaken for terrain — a gold tint was tried
  and read as desert, a pale blue read as haze.
- **Strength**: `smoothstep(0.01, 0.22, d) · 0.38 · fade`. Calibrated on the
  shipped texture: only 3.3 % of cells hold a station, the median non-empty cell
  reads 0.125 and the densest 0.58, so a ramp to full white made the layer
  invisible and a gain of 0.60 blew it out to white.
- **Order**: applied **after** the night mix. A cluster is worth seeing when the
  terminator has moved over it, and the audit above was read on the night side.
- **Fade**: `radioFade` in QML retires the layer when one 1° cell covers more than
  ~24 screen pixels (24..48 px ramp), which is where individual stations take over.

## What comes next (cortes 2 and 3, not yet built)

- **Stations at region zoom.** Read `radio.ppm` in the helper, filter to the
  visible cap, and return at most ~300 stations with their screen positions; the
  panel draws them with a `Repeater` of small marks sized in device pixels. The
  budget is the first hover: it must stay in the milliseconds, so the filtering
  happens in `bin/globefy-serve`, never in QML per frame.
- **The card.** Tap a station: name, country, bitrate, codec, "played" state, and
  a play button that calls `globefy play <index>`; pause/stop from the same card;
  the audio never starts without the press.
- **Transport.** previous, play/pause, next, stop, mute — the Radio Atlas row.
  Previous and next walk the list on screen; mute is the player's own volume.
- **Keyboard.** Down/up move through the results, Enter takes one, Esc clears.
- **Search.** A text field over the panel, matching every word of the query. It matches station names and country
  codes in `meta.json`, and — because a person types a city — it also resolves
  the word as a **place** through `assets/gazetteer.bin` and answers with the
  stations nearest that place, with their distance. Picking a result opens its
  card; the marks stay where they are (flying the camera on every pick was tried
  and felt like losing one's place).

  The gazetteer is GeoNames `cities15000`, folded to ASCII and sorted, rebuilt by
  `tools/build-gazetteer.py` at build time (CC BY 4.0, attributed in `NOTICE.md`).
  Only the canonical name is indexed: "Lisboa" does not find "Lisbon".

## Acceptance for the whole layer

- Density never implies a number: the card and the list are where counts and
  names come from.
- A station without published coordinates is marked as an estimate (bit 0 of the
  flags), never silently placed as if it were surveyed.
- The GUI thread never parses a large file per frame; new filters live in the
  helper, which is the only thing that reads the runtime files.
- Audio through `player/globefy-player` only, and only after a press.

## Verification commands

```sh
./feeds/globefy-feed-radio --in=$HOME/.cache/globefy/radio/catalog.json \
    --out-dir=$XDG_RUNTIME_DIR/globefy --rev=99 --source=radio-browser --keep-input
sh scripts/check.sh
sh tests/offscreen/render.sh          # with a density path as the last argument
omarchy-shell shell toggle io.github.marcoarcosta-maker.globefy
```
