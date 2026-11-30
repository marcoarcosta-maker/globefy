# Roadmap — one series, ten steps

This is the only numbering Globefy uses. Older letters (S0…S6, F1…) are gone;
where a document still mentions them, this file wins.

Rule: **no new steps.** If a step turns out too large, its scope is cut inside
the step — it is never split into "E7a", "E7b" or a "lite" variant. One step
remains, and that number may only go down.

## Done

| Step | What | Where it lives |
|------|------|----------------|
| E1 | Foundation: manifest, licence, NOTICE, deploy loop, checks, architecture, placar | `0bb2bd4` |
| E2 | Radio catalogue: Radio Browser → data texture, density texture, metadata, summary, cache rules | `feeds/globefy-feed-radio`, `2aa9c60` |
| E3 | Elevation and bathymetry data: ETOPO1 → `terrain.png` + `dem025.bin`, with measured grid error | `tools/build-terrain.*`, `assets/` |
| E4 | Geodesy and the terminal query: WGS84 positions, pointer ray, grid and tile samples, `globefy query` | `Geo.js`, `bin/globefy`, `dfab6d8` |
| E5 | Engine and bar pill: `Service.qml` chain (probe → curl → helper → summary), layer engine, pill with a real count, settings, backoff | `Service.qml`, `BarWidget.qml` |
| E9 | Audio engine: `player/globefy-player` (mpv + MPRIS + `org.globefy.Player1`), CLI `play/pause/stop/volume/sink/status`, dead-stream reporting, no recording, no audio without an explicit order (choosing a station plays it) | `player/`, `bin/globefy`, `scripts/smoke-audio.sh` |
| E8 | Radio on the globe: density at world zoom, individual stations at region zoom, a card with the play button, search by name and country | `shaders/globe.frag`, `Panel.qml`, `bin/globefy-serve`, `feeds/globefy-feed-radio` (PNG), `docs/specs/S4` |
| E7 | Elevation and bathymetry on the globe, and the pointer readout: hypsometric bands, isobaths, a HUD that names resolution and datum, 1′ tiles on demand with a bounded cache | `Globe.qml`, `shaders/globe.*`, `Panel.qml`, `Geo.js`, `bin/globefy-serve`, `docs/specs/S2`, `S3` |
| E6 | The globe surface: `ShaderEffect` sphere with the map texture, graticule, borders, terminator, atmosphere, camera (drag, wheel, inertia), palette from the theme, frame pacing, its own bench, and the popout that opens from the pill | `Globe.qml`, `GlobeView.qml`, `Panel.qml`, `shaders/globe.*`, `assets/basemap.png`, `tests/offscreen/`, `scripts/bench-globe.sh` |

E9 was done before E6/E7/E8 on purpose: audio does not depend on graphics, and a
broken stream is the most common failure in a radio app — cheaper to find now.

E6 closed in three cuts, all measured: corte 1 (surface, camera, graticule,
bench), corte 2 (Natural Earth borders, the sun's terminator, the atmosphere,
4096 base map) and corte 3 (the popout opens from the pill). Two defects in
corte 3 were found by measurement, not by reading code, and both are recorded in
`docs/PLACAR.md`: the globe read `gl_FragCoord`, which inside a `ShaderEffect` is
relative to the render surface rather than to the item — so a card away from the
window's origin drew the sphere shifted by its own position — and the graticule's
polar fan came from fading the whole grid instead of the meridians alone.

E7 closed in three cuts, all measured: corte 1 painted the relief, corte 2 built
the reading (`Geo.pointerRay()` and `bin/globefy-serve`), corte 3 made the tiles
arrive on demand with a bounded cache. What it deliberately does not do is written
down in `docs/PLACAR.md`: relief stops at about 4 000 km across the card, because
ETOPO1's 5′ texture cannot say more, and feeding tiles back into the shader would
be a new layer with its own budget.

E8 closed in three cuts: the density layer (with the PNG the feeder now writes,
because Qt cannot read PPM), the individual stations placed by `Geo.project()`,
and the card with search and the play button. Contract and the open questions in
`docs/specs/S4-radio-layer.md`; the measurements in `docs/PLACAR.md`.

## Remaining

Nothing. E10 closed the series on 2026-11-29: the shortcuts and the help overlay,
the pt/en catalogue (`i18n.js`), the README with a real capture, version 1.0.0, the
`v1.0.0` tag and the `git bundle` written to `~/Projects/globefy-v1.0.0.bundle`.

## After v1 — not steps yet

Each new layer family (air traffic, maritime, weather and radar, geopolitics)
is the same shape as E2/E3: one feeder, one data texture, one contract. They
are named here and nowhere else — `docs/ARCHITECTURE.md` describes that shape,
not a list — and they are **not** part of the ten steps above.

Publishing to GitHub and listing on plugins.omarchy.org are decisions, not
steps: they need a public repository.

The **fine geography tile** (`docs/specs/S7-fine-geography.md`) went in on
2026-11-30, before any new layer family: it is not a layer but the base map
telling the truth at close range, and it came from the owner's report that
coastal towns were being drawn at sea. The municipal field it briefly carried
was removed the same evening, at his request: the tile now holds the coastline
and nothing else.

## Standing verifications

`sh scripts/check.sh` before every commit (96 tests: 43 feeder, 12 assets and
tiles, 41 node — geodesy, the camera's scale, the pointer ray, the name
placement, the fine geography tile, the helper, the city search and the CLI),
`omarchy plugin validate .`, and a measured entry in `docs/PLACAR.md`
for anything that claims a budget.

Two operational notes that cost time in corte 3, so they are written down here:
the shell's QML output goes to the user journal under the **tag** `omarchy-shell`
(`journalctl --user -t omarchy-shell`), not to a systemd unit of that name; and a
plugin's hot reload re-runs the changed entry points but can keep serving the
previously compiled component for an unchanged URL, so `console.log` added to a
nested file only appears after `omarchy restart shell`.
