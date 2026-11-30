# S5 — Place names on the globe

Status: implemented (contract written after the prototype; see §5).

## 1. What it answers

The globe drew terrain, a graticule, radio density and station marks, but named
nothing. A person turning it had to recognise continents by their coastlines. This
layer puts the names of countries, first-level divisions and cities on the sphere,
and shows each rank only at the scale where it is useful — an overview that names
every province of Europe is not an overview.

## 2. The rule of scale

| Visible width | Countries | States | Cities |
|---|---|---|---|
| ≥ 5 943 km | yes, at most 42, the weightiest | no | no |
| 2 564 – 5 943 km | yes | yes, at most 48 | no |
| 956 – 2 564 km | yes | yes | above 2 000 000 |
| 446 – 956 km | yes | yes | above 300 000 |
| < 446 km | yes (if it still reaches) | yes | above 20 000 |

The order is the point: a country, then its states, then its cities. The first
version let cities in at 9 000 km while states waited for 3 000, so a map at
5 000 km named capitals where it should have named states.

The four edges were tuned on screen as 9 000 / 4 000 / 1 500 / 700; when the
camera's scale was corrected on 2026-11-30 each was mapped through the same law
(`km' = 2R·asin(km/20015)`), which leaves the card showing the ground it showed
then. `docs/PLACAR.md` records the mapping and the arithmetic.

Three ranks, three voices: the country in upper case with wide spacing and bold,
the state in upper case a step smaller, and the city in its **own spelling** —
"São Caetano do Sul", not "são caetano do sul". The panel used to force the city
to lower case; the owner asked for the capitals back on 2026-11-30 and the
gazetteer's display name was already cased, so the panel simply stopped undoing
it.

"Weight" is the summed population of that region's own cities in the gazetteer.
Area is not in the data; counting cities would let thirty villages outweigh one
megacity, and population does not.

## 3. Where a name sits

At the **population-weighted centroid** of the region's own cities, longitudes
averaged as vectors so Russia and Fiji stay on one side of the antimeridian. A
plain geometric centroid would put "Brazil" in the Amazon and "Canada" in the
tundra — technically inside the country, useless as a label.

Cities sit at their own coordinates, without displacement — as a **white disc** on
the coordinate with the name beside it, never over it. The disc's radius grows with
the logarithm of the population (20 000 → 1.9 px, 10 000 000 → 4.5 px, in screen
units) and carries a dark rim so it survives over sand or ice. Being screen-sized,
it stays comparable between cities and does not swell when the globe is zoomed, like
the names around it.

## 4. How a name gets on screen

The helper chooses **candidates** by scale and reach (`labels lat lon km limit`),
ordered by rank then weight. The panel **places** them: project each, measure an
approximate text box (width includes the letter spacing), and keep a name only if
it does not overlap one already placed. Greedy and in priority order, so the
important name takes the space and the rest yield.

A name that would overlap is **dropped, not moved**: a label pointing at the wrong
town is worse than no label.

Placement runs once per gesture (on the settle timer), never per frame; the layer
is hidden while the globe is being dragged, like the station marks.

## 5. Honesty

The contract above was written **after** the first working version, against the
project's own rule that specs come first. It records what the code does and why,
not what it was hoped to do; the rule is worth more than a retroactive claim of
having followed it.

## 6. Data

`assets/gazetteer.bin` (`GFZ3`: folded name, display name, lat, lon, population,
country, admin1) and `assets/regions.json` (210 countries, 2 737 first-level
divisions, with anchors), both built by `tools/build-gazetteer.py` from GeoNames
`cities15000`, `admin1CodesASCII` and `countryInfo` — CC BY 4.0, attributed in
`NOTICE.md`.

Only canonical GeoNames names are present: "Lisboa" is "Lisbon" here, and no
alternate spelling is indexed.
