.pragma library

// Pure geodesy and elevation queries, shared by the CLI (bin/globefy) and,
// later, by the globe panel. Nothing here touches QML objects, the network or
// the filesystem: every input arrives as an argument, so the whole file runs
// under plain Node in tests/geo.test.mjs and under QML unchanged.
//
// Two coordinate ideas live here and must not be confused:
//   - the ellipsoid (WGS84) is the shape used for positions and for the ray the
//     pointer casts;
//   - heights are orthometric-ish, referenced to mean sea level, as ETOPO1 is.
//     Converting to ellipsoidal height needs the geoid (EGM2008) and is not done.

var WGS84_A = 6378137.0;                  // semi-major axis, metres
var WGS84_F = 1.0 / 298.257223563;        // flattening
var WGS84_B = WGS84_A * (1.0 - WGS84_F);  // semi-minor axis
var WGS84_E2 = WGS84_F * (2.0 - WGS84_F); // first eccentricity squared
var DEG = Math.PI / 180.0;
var SPHERE_R_KM = 6371.0088;              // for distances only, never for heights

// ---- positions -----------------------------------------------------------

function latLonToEcef(lat, lon, heightM) {
  var h = heightM || 0;
  var phi = lat * DEG, lam = lon * DEG;
  var sinPhi = Math.sin(phi), cosPhi = Math.cos(phi);
  var n = WGS84_A / Math.sqrt(1.0 - WGS84_E2 * sinPhi * sinPhi);
  return {
    x: (n + h) * cosPhi * Math.cos(lam),
    y: (n + h) * cosPhi * Math.sin(lam),
    z: (n * (1.0 - WGS84_E2) + h) * sinPhi
  };
}

function ecefToLatLon(x, y, z) {
  var lon = Math.atan2(y, x);
  var p = Math.sqrt(x * x + y * y);
  var lat = Math.atan2(z, p * (1.0 - WGS84_E2));
  var h = 0;
  for (var i = 0; i < 5; i++) {          // fixed point, converges in 3 passes
    var sinPhi = Math.sin(lat);
    var n = WGS84_A / Math.sqrt(1.0 - WGS84_E2 * sinPhi * sinPhi);
    h = p / Math.cos(lat) - n;
    lat = Math.atan2(z, p * (1.0 - WGS84_E2 * n / (n + h)));
  }
  return { lat: lat / DEG, lon: lon / DEG, heightM: h };
}

function sub(a, b) { return { x: a.x - b.x, y: a.y - b.y, z: a.z - b.z }; }
function dot(a, b) { return a.x * b.x + a.y * b.y + a.z * b.z; }

// Intersection of a ray with the WGS84 ellipsoid, in ECEF.
// Returns the nearest point in front of the origin, or null when it misses.
// This is what turns a pointer on the screen into lat/lon: the camera is the
// origin, the pixel is the direction, the Earth is the answer.
function rayEllipsoid(origin, dir) {
  var a2 = WGS84_A * WGS84_A;
  var b2 = WGS84_B * WGS84_B;
  var o = origin, d = dir;
  var A = (d.x * d.x + d.y * d.y) / a2 + (d.z * d.z) / b2;
  var B = 2.0 * ((o.x * d.x + o.y * d.y) / a2 + (o.z * d.z) / b2);
  var C = (o.x * o.x + o.y * o.y) / a2 + (o.z * o.z) / b2 - 1.0;
  var disc = B * B - 4.0 * A * C;
  if (disc < 0.0) return null;
  var sq = Math.sqrt(disc);
  var t1 = (-B - sq) / (2.0 * A);
  var t2 = (-B + sq) / (2.0 * A);
  var t = t1 > 0 ? t1 : (t2 > 0 ? t2 : null);
  if (t === null) return null;
  var hit = { x: o.x + d.x * t, y: o.y + d.y * t, z: o.z + d.z * t };
  var p = ecefToLatLon(hit.x, hit.y, hit.z);
  return { lat: p.lat, lon: p.lon, t: t, point: hit };
}

function greatCircleKm(lat1, lon1, lat2, lon2) {
  var p1 = lat1 * DEG, p2 = lat2 * DEG;
  var dp = (lat2 - lat1) * DEG, dl = (lon2 - lon1) * DEG;
  var h = Math.sin(dp / 2) * Math.sin(dp / 2) +
          Math.cos(p1) * Math.cos(p2) * Math.sin(dl / 2) * Math.sin(dl / 2);
  return 2.0 * SPHERE_R_KM * Math.asin(Math.min(1.0, Math.sqrt(h)));
}

// ---- the pointer ---------------------------------------------------------

// Pixel -> point on the visible sphere. The exact inverse of the fragment
// shader's maths (shaders/globe.frag): an orthographic camera whose disc has
// radiusPx on the item, turned to centerLat/centerLon. Screen y grows downwards
// and the globe's "up" grows upwards, hence the flip.
//
// Returns null outside the disc: there is no surface there, and the HUD must say
// nothing rather than invent a point. The caller passes the camera's radiusPx so
// the two cannot drift apart.
function pointerRay(itemW, itemH, x, y, centerLat, centerLon, radiusPx) {
  var r = radiusPx > 0 ? radiusPx : 1;
  var px = (x - itemW / 2) / r;
  var py = (itemH / 2 - y) / r;
  var r2 = px * px + py * py;
  if (r2 > 1.0) return null;
  var pz = Math.sqrt(Math.max(0.0, 1.0 - r2));

  var lat0 = centerLat * DEG, lon0 = centerLon * DEG;
  var upX = -Math.sin(lat0) * Math.cos(lon0);
  var upY = -Math.sin(lat0) * Math.sin(lon0);
  var upZ = Math.cos(lat0);
  var eastX = -Math.sin(lon0), eastY = Math.cos(lon0), eastZ = 0.0;
  var fX = Math.cos(lat0) * Math.cos(lon0);
  var fY = Math.cos(lat0) * Math.sin(lon0);
  var fZ = Math.sin(lat0);

  var nx = px * eastX + py * upX + pz * fX;
  var ny = px * eastY + py * upY + pz * fY;
  var nz = px * eastZ + py * upZ + pz * fZ;
  var n = Math.sqrt(nx * nx + ny * ny + nz * nz) || 1;
  var lat = Math.asin(Math.max(-1.0, Math.min(1.0, nz / n))) / DEG;
  var lon = Math.atan2(ny / n, nx / n) / DEG;
  return { lat: lat, lon: lon, limb: r2 > 0.98 };
}

// ---- elevation query grid ------------------------------------------------

// The inverse of pointerRay: a geographic point -> pixel on the item. Returns
// visible:false when the point is on the far side of the limb, where no mark may
// be drawn (a station behind the sphere is not "near the edge", it is absent).
function project(lat, lon, itemW, itemH, centerLat, centerLon, radiusPx) {
  var r = radiusPx > 0 ? radiusPx : 1;
  var la = lat * DEG, lo = lon * DEG;
  var nx = Math.cos(la) * Math.cos(lo);
  var ny = Math.cos(la) * Math.sin(lo);
  var nz = Math.sin(la);

  var lat0 = centerLat * DEG, lon0 = centerLon * DEG;
  var upX = -Math.sin(lat0) * Math.cos(lon0), upY = -Math.sin(lat0) * Math.sin(lon0), upZ = Math.cos(lat0);
  var eastX = -Math.sin(lon0), eastY = Math.cos(lon0), eastZ = 0.0;
  var fX = Math.cos(lat0) * Math.cos(lon0), fY = Math.cos(lat0) * Math.sin(lon0), fZ = Math.sin(lat0);

  var px = nx * eastX + ny * eastY + nz * eastZ;
  var py = nx * upX + ny * upY + nz * upZ;
  var pz = nx * fX + ny * fY + nz * fZ;
  if (pz <= 0.0) return { x: 0, y: 0, visible: false, px: 0, py: 0 };
  return { x: itemW / 2 + px * r, y: itemH / 2 - py * r, visible: true, px: px, py: py };
}

// ---- the camera's one scale ----------------------------------------------
//
// An orthographic projection shows exactly one hemisphere: the disc's radius is
// the image of 90 degrees of surface, and a point `theta` from the centre lands
// `radiusPx * sin(theta)` away from it (the same law `project()` and
// `pointerRay()` already use). The kilometres the camera names are therefore
// the arc from limb to limb of the cap the disc represents — 20 015 km for the
// whole Earth — and the radius follows from it through the sine, not through a
// proportion. Treating the kilometres as a linear scale of km per item width is
// a different projection, and the two part company as the disc outgrows the
// card: at 400 km over an 860-px card the linear reading put a degree at
// 0.00418 deg/px while the sphere's own centre was at 0.00284, a factor of 1.47.
// Everything that fades or measures by degrees per pixel, and the click
// tolerance with it, inherited that error.
var DISC_MARGIN = 0.47;   // the disc fills this much of the item's short side at the whole Earth

// Radius in QML units for a camera that names `km` across the disc.
function discRadiusPx(km, shortSide) {
  var half = Math.max(1, shortSide) * DISC_MARGIN;
  // Beyond the whole Earth there is nothing to zoom out to: the limb stops here.
  var theta = Math.min(Math.PI / 2, Math.max(0, (km / 2) / SPHERE_R_KM));
  var s = Math.sin(theta);
  return s > 1e-9 ? half / s : half;
}

// The scale at the centre of the card, where the projection is locally
// undistorted. This is the one the shader's line widths are written in (a half
// width of 0.5 deg/px is exactly half a pixel there) and the one the layer
// fades are judged by; near the limb the projection compresses and no single
// number can be true.
function degPerPixel(radiusPx) { return (180 / Math.PI) / Math.max(1, radiusPx); }
function kmPerPixel(radiusPx) { return SPHERE_R_KM / Math.max(1, radiusPx); }

// Screen-space predicate: does the whole box sit inside the item? A label that
// would be cut by the card's edge is dropped rather than clipped — half a name
// at the border reads as a defect, and an item painted outside the card lands on
// the desktop, because the panel's window is the screen and only the card is
// visible.
function boxFits(itemW, itemH, x, y, w, h) {
  return x >= 0 && y >= 0 && x + w <= itemW && y + h <= itemH;
}

// The grid object is { data: Int16Array, w: 1440, h: 720 } — cell-centred
// samples of 0.25 degrees, north row first, negative below sea level.
function gridCell(grid, lat, lon) {
  var w = grid.w, h = grid.h;
  var x = Math.round((lon + 180.0) / (360.0 / w) - 0.5);
  var y = Math.round((90.0 - lat) / (180.0 / h) - 0.5);
  x = Math.min(Math.max(x, 0), w - 1);
  y = Math.min(Math.max(y, 0), h - 1);
  return { x: x, y: y };
}

// The reading is the value of the NEAREST CELL CENTRE. Never an interpolation.
//
// Bilinear interpolation between centres was tried and removed: it reports a
// number that no cell contains, and across a shoreline that number is a
// fabrication. At the Dead Sea (31.5 N, 35.47 E) the containing cell says
// -322 m and interpolation said +173 m — a lake bottom shown as dry land. It
// also invalidates the declared error (median 29.8 m), which was measured
// against centre samples. A coarser number that exists is worth more than a
// smooth one that does not.
function demCell(grid, lat, lon) {
  var c = gridCell(grid, lat, lon);
  return grid.data[c.y * grid.w + c.x];
}

// ---- 1 arc-minute tiles -------------------------------------------------

// A tile is 60 x 60 int16 values covering one whole degree, cell centres, so
// lat0/lon0 are the south-west corner. Same vertical reference as the grid, and
// the same rule as the grid: the value of the nearest 1' cell centre, no
// interpolation. At Everest the nearest cell says 7 837 m where interpolation
// said 7 774 m; 7 837 exists in the file, 7 774 exists nowhere.
function tileCell(data, lat0, lon0, lat, lon) {
  if (lat < lat0 || lat >= lat0 + 1 || lon < lon0 || lon >= lon0 + 1) return null;
  var x = Math.round((lon - lon0) * 60.0 - 0.5);
  var y = Math.round((lat0 + 1 - lat) * 60.0 - 0.5);   // north row first
  x = Math.min(Math.max(x, 0), 59);
  y = Math.min(Math.max(y, 0), 59);
  return data[y * 60 + x];
}

// Everything the pointer readout needs, in one object: where, how high, on
// what resolution, and how wrong it may be.
function describe(grid, lat, lon, meta) {
  var elevation = demCell(grid, lat, lon);
  var m = meta || {};
  var resDeg = 180.0 / grid.h;
  var err = (m.grid_error_vs_source || {}).all || {};
  return {
    lat: lat,
    lon: lon,
    elevationM: Math.round(elevation),
    sea: elevation <= 0,
    resolutionDeg: resDeg,
    resolutionKm: resDeg * 111.32,
    medianErrorM: err.median_abs_m === undefined ? null : err.median_abs_m,
    p95ErrorM: err.p95_abs_m === undefined ? null : err.p95_abs_m,
    reference: m.vertical_reference || "mean sea level",
    source: (m.source || "ETOPO1")
  };
}

// ---- formatting ----------------------------------------------------------

// The datum sentence in the plugin's language, in ONE place so the CLI and the
// HUD cannot drift apart. An unknown string is shown as it arrived: a datum is
// never guessed into a nicer phrase.
function referenceText(reference) {
  var r = String(reference || "");
  if (/mean sea level/i.test(r)) return "Mean sea level (geoid), not the WGS84 ellipsoid";
  return r || "reference not stated";
}

function pad(n, width) {
  var s = String(Math.abs(n));
  while (s.length < width) s = "0" + s;
  return s;
}

function secStr(sec) {
  var s = sec.toFixed(1);
  return sec < 10 ? "0" + s : s;      // 1.8 -> 01.8, so degrees/minutes/seconds align
}

// 23.5505 S / 46.6333 W, the way a Brazilian coordinate is written.
function formatLat(lat) {
  var hemi = lat >= 0 ? "N" : "S";
  var v = Math.abs(lat);
  var d = Math.floor(v);
  var min = Math.floor((v - d) * 60);
  var sec = ((v - d) * 60 - min) * 60;
  return pad(d, 2) + "\u00b0" + pad(min, 2) + "'" + secStr(sec) + '"' + hemi;
}

function formatLon(lon) {
  var hemi = lon >= 0 ? "E" : "W";
  var v = Math.abs(lon);
  var d = Math.floor(v);
  var min = Math.floor((v - d) * 60);
  var sec = ((v - d) * 60 - min) * 60;
  return pad(d, 3) + "\u00b0" + pad(min, 2) + "'" + secStr(sec) + '"' + hemi;
}

function formatElevation(metres) {
  var v = Math.round(metres);
  var sign = v < 0 ? "\u2212" : "";
  return sign + Math.abs(v);
}
