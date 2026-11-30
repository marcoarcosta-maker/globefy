# Data sources, licences and attribution

Globefy shows public, georeferenced data. Nothing here is scraped from a
service that forbids it, and no share-alike feed is ever stored in this
repository: dynamic data lives only in `$XDG_RUNTIME_DIR/globefy/` while the
session lasts.

## Radio layer (S1)

- **Radio Browser** — <https://www.radio-browser.info/> — community station
  directory. The API is free to use; the catalogue is contributed by its users.
  Only metadata is cached (name, country, coordinates, codec, bitrate). Audio
  streams belong to the broadcasters: Globefy plays them, records nothing and
  redistributes nothing.
- **mpv** — GPLv2+ — the player process. Not linked, only executed.

## Elevation and bathymetry layer (S2)

- **ETOPO1** (Ice Surface, grid registered) — NOAA National Centers for
  Environmental Information — public domain. 1 arc-minute global relief, land
  and sea floor in one grid. Build-time source for `assets/terrain.png` and
  `assets/dem025.bin`.
- **GEBCO 2024** (planned, for cross-checking the sea floor) — GEBCO Compilation
  Group — free to use with attribution.

Vertical reference: ETOPO1 heights are referenced to mean sea level (~the
geoid), not to the WGS84 ellipsoid. Every number Globefy shows states which
reference it came from and at what resolution.

## Map textures

- **Natural Earth** — <https://www.naturalearthdata.com/> — public domain —
  coastlines and country borders (`ne_110m_admin_0_boundary_lines_land`) baked into
  `assets/basemap.png`; first-level boundaries
  (`ne_10m_admin_1_states_provinces_lines`) turned into the distance field of
  `assets/divisions-states.png` by `tools/build-divisions.py`; and the 10m land
  polygons (`ne_10m_land`), from which the fine geography tiles cut the shoreline
  at close zoom (`tools/build-geo-tile.py`, S7).
- **IBGE — malhas territoriais** — <https://www.ibge.gov.br/geociencias/organizacao-do-territorio/malhas-territoriais.html>
  — free, official Brazilian data — the municipal mesh
  (`*_Municipios_*.zip`) that gives the fine geography tiles their municipal
  boundaries. The mesh is **not** redistributed here: the owner places it in
  `~/.cache/globefy/ibge/` and the tiles are cut locally.
- **NASA Black Marble** (night lights, planned) — NASA Earth Observatory —
  public domain.

## Borrowed code

None yet. If the globe shader core is derived from a published MIT plugin, the
file will say so here, with its author and repository, as the MIT licence
requires.

## Place names (E8)

- **GeoNames** — <https://www.geonames.org/> — `assets/gazetteer.bin` and
  `assets/regions.json` are built from the `cities15000`, `admin1CodesASCII` and
  `countryInfo` exports (<https://download.geonames.org/export/dump/>), which
  GeoNames publishes under **CC BY 4.0**: attribution required, no share-alike, so
  it may ship inside this repository with this notice. The download happens at
  build time (`tools/build-gazetteer.py`), never in the plugin; only the folded
  name, the display name, the coordinates, the population and the country code of
  places above 15 000 inhabitants are kept.
