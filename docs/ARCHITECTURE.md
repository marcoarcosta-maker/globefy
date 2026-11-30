# Globefy — architecture and contracts

This file is the contract between Globefy's parts. Change a contract only by
editing this document first.

## Shape

A plugin, not an app: QML that runs inside the long-lived `omarchy-shell`
(Quickshell) process, described by `manifest.json`, loaded from
`~/.config/omarchy/plugins/<id>/`. Kinds: `service` (the one data engine, mounted
once at startup instead of per monitor) and `bar-widget` (the pill; its popout is
a `KeyboardPanel`, the same layer-shell card the clock uses).

```
manifest.json          kinds: service + bar-widget
BarWidget.qml          the bar pill            (E5)
Panel.qml              the popout: KeyboardPanel with the globe inside (E6)
Service.qml            data engine, scheduling, location, cache (E5)
GlobeView.qml          camera, drag, wheel, inertia              (E6)
Globe.qml              GPU globe ShaderEffect                    (E6)
Geo.js                 pure JS: WGS84, ray, grid/tile samples    (E4)
bin/globefy            the CLI: query|tile|info|play|pause|stop|volume|sink|status (E4, E9)
bin/globefy-serve      the pointer reading for the panel: one JSON line per request,
                       owns the grid, both tile caches and their on-demand builds (E7, S7)
feeds/globefy-feed-radio   Radio Browser → data texture + density + meta + summary (E2)
tools/build-terrain.*      ETOPO1 → terrain.png + dem025.bin     (E3)
tools/build-basemap.py     Natural Earth → basemap.png (land, ice, borders) (E6)
tools/dem-tile.py          1' tiles cut from the local ETOPO1 source (E4)
tools/build-gazetteer.py   GeoNames cities15000 -> assets/gazetteer.bin (E8)
tools/build-divisions.py   Natural Earth -> the boundary distance fields (S6)
tools/build-geo-tile.py    one degree block of fine geography: coast + municipal
                           lines, cut from vectors on demand (S7)
player/globefy-player  mpv + MPRIS daemon                        (E9)
assets/                basemap.png, terrain.png, dem025.bin, gazetteer.bin,
                       regions.json, divisions-states.png
                       (tiles and the municipal mesh live in ~/.cache/globefy)
shaders/               globe.vert|frag and the .qsb packs
tests/                 geo (node), feeds and assets (python), offscreen + bench (qml)
docs/                  this file, ROADMAP.md, PLACAR.md, specs/
```

Rendering components import only `QtQuick`, `QtQuick.Shapes` and
`Quickshell.Io` — never `qs.*` — so they render in an offscreen harness with
colours passed in as properties.

**Shader coordinates are item-local, never surface-local.** Inside a
`ShaderEffect`, `gl_FragCoord` is relative to the render surface — the whole
window — so a component that draws its own geometry must derive the fragment
position from `qt_TexCoord0 · itemSize` (flipping y, since the texture
coordinate starts at the top-left). Doing otherwise makes the same shader look
correct in the harness, where the item sits at the window origin, and wrong in
the shell, where the card is 598 px to the right. `qt_TexCoord0` also carries the
device pixel ratio, so uniforms stay in QML units.

## Data plane

One Python 3 standard-library helper per data family, same CLI for all:

```
globefy-feed-<layer> --in RAW.json --out-dir DIR --rev N --source NAME \
                     [--capacity 10240] [--keep-input]
```

Writes, atomically (temp file + rename):

- `<layer>.ppm` — binary PPM `P6`, the data texture the shader reads;
- `meta.json` — per-object strings and numbers, index-aligned with the PPM.

Prints ONE line of JSON (the summary, < 8 KB) on stdout and exits 0; on bad
input 2 with `{"ok": false, "error": "..."}`; on unwritable output 3.

Rules, non-negotiable:

- the GUI thread never parses a large JSON and never runs per-object JavaScript
  per frame;
- every string that came off the wire is regex-sanitised and displayed with
  `textFormat: Text.PlainText`;
- inputs are size-capped and record-capped before parsing;
- volatile files only in `$XDG_RUNTIME_DIR/globefy/` (tmpfs), never `/tmp`;
- share-alike feed data (ODbL and friends) is never written into the repository.

## Radio data texture (S1)

`radio.ppm`, 256 × 200, maxval 255, capacity 10,240 stations: station `k` sits
in block `b = k >> 8`, column `c = k & 255`, one 24-bit big-endian value per RGB
texel at `(x = c, y = 5·b + row)`.

| row | field | encoding |
|-----|-------|----------|
| 0 | latitude | `round((lat + 90) / 180 · 16777215)` |
| 1 | longitude | `round(((lon + 180) mod 360) / 360 · 16777215)` |
| 2 | bitrate + flags | `(min(65535, round(kbps)) << 8) \| flags` |
| 3 | rank | `round(rank / 65535 · 16777215)` (0 = most popular) |
| 4 | reserved | 0 |

`flags` (8 bits): bit0 has published coordinates (0 = country centroid
estimate) · bit1 HTTPS stream · bit2 HLS stream · bit3 station last check
failed · bits4–7 reserved.

`radio-density.ppm` — 360 × 180 greyscale-ish RGB, one texel per 1° cell, value
`min(255, round(20·log2(1 + count)))`, so the world view can be drawn from one
small texture instead of 10,240 sprites.

Summary line:

```json
{"ok": true, "rev": 1, "source": "radio-browser", "n": 1042, "withGeo": 980,
 "estimated": 62, "dropped": 12, "countries": 143, "maxRank": 1042}
```

## Elevation data (S2, S3)

Built by `tools/build-terrain.sh`, reproducible from one command, from ETOPO1
(public domain, 1 arc-minute):

- `assets/terrain.png` — 3072 × 1536 RGB, 8 bit, no alpha (Qt premultiplies
  alpha on upload and would corrupt data channels). Equirectangular,
  `u = (lon + 180)/360`, `v = (90 − lat)/180`. R = hillshade (128 = flat, land
  only), G = sea depth (`depth_m = 8000·t²`), B = land elevation
  (`elev_m = 6000·t²`). This draws; it does not measure.
- `assets/dem025.bin` — 1440 × 720 int16 little-endian, 0,25°, the query grid
  the pointer reads. This measures: `elev_m = value` (negative = below sea
  level), resolution declared beside every number.

**A data texture is not a measurement.** The 8-bit channels quantise to tens of
metres; anything the user reads as a number comes from the int16 grid, with its
resolution and its vertical reference stated.

Vertical reference: ETOPO1 is referenced to mean sea level (~geoid), not to the
WGS84 ellipsoid. The HUD must name the reference; ellipsoidal height would
require the EGM2008 geoid grid and is out of scope for v1.

## Layers and memory

A layer is a module: `Loader { active: false }` with its `sourceComponent`
dropped, so textures, JS models, caches and timers go at once. Hiding is not
unloading. Measured on Mesa elsewhere: releasing a texture on close and
reloading later can hold *more* video memory than keeping one set, so the
saving of unloading a layer must be proven with the bench, not assumed.

Budget: base globe ≤ 80 MiB, each extra layer ≤ 40 MiB, declared in
`docs/PLACAR.md`; a layer that would exceed it refuses to load and says so in
the window.

## S3 — geodesy and the pointer query

`Geo.js` (`.pragma library`) is the single implementation of positions,
distances, the pointer ray and the elevation readout; `bin/globefy` loads it the
same way the tests do, so a reading in the terminal and a reading under the
pointer cannot disagree.

- `latLonToEcef` / `ecefToLatLon` — WGS84, five fixed-point passes, round trip
  good to 1e-7°.
- `rayEllipsoid(origin, dir)` — the pixel-to-planet step: nearest positive
  intersection with the ellipsoid, or `null` when the ray misses. Tested against
  a ray fired from 20 % above a known point.
- `greatCircleKm` — spherical, 6371.0088 km, for distances only, never heights.
- `demSample` — bilinear over the 0.25° query grid (cell centres).
- `tileSample` — bilinear over a 1° tile of 1' values, refused outside its degree.
- `describe` — one object with the point, the elevation, whether it is sea, the
  resolution in degrees and kilometres, the **measured** median and p95 error,
  the vertical reference and the source.

`bin/globefy query <lat> <lon> [--json]`, `bin/globefy tile <lat> <lon>`,
`bin/globefy info`.

Tiles: `tools/dem-tile.py` cuts one degree at 1' out of the ETOPO1 source into
`~/.cache/globefy/dem/t_<lat>_<lon>.bin` (7,200 bytes). If the tile is there,
the reading is 1' (1.9 km); if not, the 0.25° grid answers and says so. A
published plugin still lacks a public tile source — that is an open decision,
not an oversight.

## E5 — the engine and the bar pill

`Service.qml` (kind `service`) is the single background instance. The shell
mounts it at startup; every monitor's `BarWidget.qml` finds it with
`bar.shell.serviceFor(moduleName)` and pushes its `shell.json` settings into it.

The chain is one request wide and strictly linear:

```
find (cache younger than 6 h?) → curl → mv → globefy-feed-radio --near → summary
```

- The catalogue (Radio Browser, ~13.9 MB, 20,000 rows) goes to
  `~/.cache/globefy/radio/catalog.json`; only the helper's summary line (612
  bytes) is parsed in QML.
- Textures and metadata go to `$XDG_RUNTIME_DIR/globefy/` (tmpfs): `radio.ppm`,
  `radio-density.ppm`, `meta.json` — 1.9 MB in total, gone at logout.
- The pill's count is `--near LAT,LON,KM`, computed by the helper. QML never
  walks the catalogue.
- Refresh every 6 h ± 10 % jitter; failure backs off 15 min, doubling to 2 h.
  A change of `home` or `radiusKm` refreshes after a 1.5 s debounce.
- Settings: `home` (`"lat,lon"`, empty means "count the whole catalogue") and
  `radiusKm` (5…2000). Set with
  `omarchy bar set io.github.marcoarcosta-maker.globefy home "-22.37,-41.78"`.
- The pill has no timer of its own beyond the 400 ms lookup that stops as soon
  as the service is found; its text changes only when an answer arrives.

Measured on this machine: fetch 13.9 MB in ~4 s, helper 0.20 s for 11,242
records → 10,240 kept, 182 countries, and, with `home` set and a 100 km
radius, **7 stations** — the same 7 an independent run of the helper returns.

## E9 — audio, without a UI

`player/globefy-player` is a long-lived daemon: it runs mpv with a JSON IPC
socket, watches its state twice a second, and publishes
`org.mpris.MediaPlayer2.globefy` so Omarchy's own media widget (when enabled)
drives it. It needs the system python (`/usr/bin/python3`) for `python-dbus`
and `python-gobject`, and mpv.

MPRIS carries the standard surface: `PlaybackStatus`, `Metadata`, `Volume`,
`Play`, `Pause`, `PlayPause`, `Stop`, `Seek`, `CanControl`. Three things MPRIS
has no word for live on `org.globefy.Player1`: `PlayUrl(url, title, artist)`,
`SetSink(device)` (mpv's `audio-device`) and `GetStatus`.

Rules, enforced in code rather than promised:

- **no recording** — there is no capture path at all, and `PlayUrl` refuses any
  scheme other than `http(s)`/`file`;
- **no autoplay** — a stream starts only on an explicit `PlayUrl`;
- **a dead stream is reported** — the status carries the failure and the CLI
  prints three alternatives, never silence;
- **no stray process** — the daemon exits five minutes after the player stops.

mpv's IPC answers need care: it interleaves asynchronous events with replies, so
every command carries a `request_id` and the reader skips anything else; and
flag properties take `"yes"`/`"no"`, not JSON booleans (`set pause true` is
refused as an invalid parameter — measured, not guessed).

CLI: `globefy stations <texto>`, `globefy play <texto|#n>`, `pause`, `resume`,
`stop`, `volume <0..100>`, `sinks`, `sink <nome>`, `status`.

Verified by `scripts/smoke-audio.sh`, which plays a generated tone through mpv's
null output on a private runtime directory and checks eight states over D-Bus —
no network, no sound, no dependency on the session's player.

The play button in the station card belongs to E8, when the card exists; E9 is
the engine, and it is done.

## Slices

The single, canonical list of steps is `docs/ROADMAP.md` (E1…E10). The older
letters used while designing (S0–S6, F1–F6) are withdrawn: they split the same
work more finely and caused confusion about what was next.
