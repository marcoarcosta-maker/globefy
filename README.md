# Globefy

> **In development.** This is a working plugin, not a finished product: the
> interface, the data formats and the behaviour may change between releases
> without notice. The version number marks a checkpoint, not a promise of
> stability: 1.0 closed the ten steps of the roadmap, and 1.1 carries what came
> out of using it — one scale for the camera, a coastline cut on demand at close
> zoom, the city names with their capitals. Bug reports and patches are welcome;
> expect to update.

A globe for the Omarchy desktop: the terrain of the world, the cities and states
that name it, and the radio stations that broadcast from it — each layer loaded
only while it is shown.

![Globefy at 3 000 km across central Brazil](docs/screenshot.png)

## What it does

- **Elevation and bathymetry.** A 0.25° grid over the whole Earth, painted in the
  hypsometric convention. The reading under the pointer names the coordinate, the
  elevation or depth, the source, the resolution and the vertical reference — never
  one without the others.
- **Radio.** Live stations from the Radio Browser directory, placed at their
  published coordinates. Pick one and it plays through `mpv`; Omarchy's media
  widget drives the same player over MPRIS.
- **Place names.** Countries, first-level divisions and cities, each appearing at
  the scale where it is useful: the country from the whole-Earth view in, the state
  once a region fills the card, the city after that — in that order.
- **Boundaries.** State lines, drawn from a distance field so the stroke stays one
  screen pixel at any zoom. Below 600 km the map takes its coastline from Natural
  Earth's 10 m land instead of the base map — the fine geography tile of
  `docs/specs/S7-fine-geography.md`, cut on demand so a town on the beach stays
  on land (`macaé` was the case that asked for it).
- **Search.** Type a station, a country or a city: "curitiba" answers with the
  stations nearest Curitiba, with their distance.
- **Click the globe.** Anywhere on the sphere becomes the nearest station, which
  opens its card and starts playing.

## Keys

| Key | What it does |
|-----|--------------|
| type | search a station, a country or a place |
| up / down | walk through the results |
| enter | open the chosen station and play it |
| click | a station mark, or anywhere on the globe |
| drag | turn the globe |
| wheel | zoom |
| ? | the key list, from anywhere |
| esc | close the help, then the panel |

## Install

```bash
omarchy plugin add https://github.com/marcoarcosta-maker/globefy.git --enable
```

Or from a clone, which is how this machine runs it — the validator refuses
symlinks, so the plugin folder holds a copy:

```bash
git clone https://github.com/marcoarcosta-maker/globefy.git ~/Projects/globefy
cd ~/Projects/globefy
scripts/deploy.sh            # rsync the tree into the plugin folder
omarchy plugin enable io.github.marcoarcosta-maker.globefy
omarchy bar set io.github.marcoarcosta-maker.globefy home -22.37,-41.78   # optional
omarchy bar set io.github.marcoarcosta-maker.globefy radiusKm 100        # optional
```

The shell loads a **copy** from
`~/.config/omarchy/plugins/io.github.marcoarcosta-maker.globefy`, because the
plugin validator refuses symlinks; `scripts/deploy.sh` is that copy, by `rsync`.

Without `home` the pill counts the whole catalogue; with it, the stations inside
`radiusKm` of that point.

## Command line

The same `Geo.js` the panel uses answers in the terminal, so a reading here and a
reading under the pointer can never disagree.

```bash
bin/globefy query -23.55 -46.63        # point, elevation, resolution, error, datum
bin/globefy query 27.99 86.93 --json
bin/globefy tile 27.99 86.93           # cut the 1' tile from the ETOPO1 source
bin/globefy info                       # what the shipped datasets are

bin/globefy stations conselheiro       # search the catalogue
bin/globefy play '#988'                # play by index (# is the index, a bare word is a search)
bin/globefy play antena juiz de fora   # …or by name
bin/globefy pause | resume | stop | status
bin/globefy volume 35 | sinks | sink <name>
```

Audio runs in its own daemon (`player/globefy-player`) that publishes MPRIS.
Nothing is recorded and nothing plays without an order. To check the plumbing
without making a sound:

```bash
scripts/smoke-audio.sh
```

A reading names its resolution and its vertical reference, every time: the 0.25°
grid covers 27.8 km with a median error of 29.8 m; the 1′ tile covers 1.9 km.
Neither is ellipsoidal height — ETOPO1 is referenced to mean sea level.

## What it does not do yet

Stated here so the limits are known rather than discovered:

- **The 1′ tile path has never run against real data.** The ETOPO1 source
  (~400 MB) is not on this machine, so the build path is proved with synthetic
  data and by its refusal message, not by a real tile.
- **Only canonical place names are indexed.** "Lisboa" does not find "Lisbon";
  alternate spellings would multiply the index several times over.
- **Boundaries below ~700 km.** One texel of the state field is 0.022°, wider
  than one screen pixel at that scale, so a state line there is two or three
  pixels and shows the texture's steps. A 16384-wide field would push the limit
  down at the cost of 134 MB of memory; it was not built. Municipal lines do not
  come from that field: they come from the fine tile (S7), which is cut per
  region at 0.435 km per texel.
- **No municipal boundaries.** The map draws states and nothing below them:
  municipalities are named through their cities and their discs, not through
  their borders. A municipal layer was built and removed on 2026-11-30 — it
  wanted 208 MB of IBGE data and drew a busy mesh for a limit the cities already
  imply (`docs/specs/S7-fine-geography.md`, §4).
- **Memory.** The helper holds the station catalogue, the place index and the
  regions: measured 96 MB resident, above the 40 MiB per-layer figure the project
  set itself. Declared, not hidden.

## Develop

```bash
scripts/deploy.sh                  # copy the tree into the plugin folder
omarchy plugin validate .          # the authoritative manifest check
scripts/check.sh                   # every test: 42 feeder, 10 assets, 34 node
scripts/bench-globe.sh             # frames and GUI-thread cost while dragging
```

`docs/` holds the contracts (`specs/`), the architecture, the roadmap of ten steps
and `PLACAR.md` — the measured record of what was proved, how, and what was not.
If a number is not in `PLACAR.md`, it was not measured.

## Data, licences and privacy

See `NOTICE.md`. The terrain is ETOPO1 (NOAA/NCEI, public domain), the place names
are GeoNames (CC BY 4.0, attributed), the boundaries and coastlines are Natural
Earth (public domain). Dynamic feed data is never stored in this repository: it
lives in `$XDG_RUNTIME_DIR/globefy/` for as long as the session lasts.

## Language

The interface is English or Brazilian Portuguese, chosen by the `language` setting
(`auto`, `en`, `pt`; `auto` follows the session locale). Place names on the globe
are not translated — they come from GeoNames' canonical name, so Germany is
"Germany" in either language.

```bash
omarchy bar set io.github.marcoarcosta-maker.globefy language pt
```

## Status

Version 1.1. The ten steps of `docs/ROADMAP.md` are delivered — the globe, the
elevation layer, the radio layer with its player, the place names, the boundaries
and the finish — and 1.1 is the first release made of what using it taught:

- **one scale** for the sphere and for every layer that measures degrees, so the
  kilometres the footer says are the kilometres the card shows;
- **a coastline cut on demand** below 600 km (Natural Earth's 10 m land): the
  base map's 9.8 km texel covered 53 screen pixels at the closest zoom, and a
  town on the beach stood inside the gradient;
- **no municipal layer** — it was built from the IBGE mesh, seen on screen and
  removed by the owner: a large data dependency for a limit the cities imply;
- **city names with their capitals**, and a quieter atmosphere.

97 tests; `docs/PLACAR.md` holds the measurements behind each of those claims.

## License

MIT.
