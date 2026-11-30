// Run: node --test tests/
// Loads Geo.js — a QML ".pragma library" script — into a plain JS context, the
// same way bin/globefy does, so the tests exercise the shipping code and not a
// copy of it.
import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { dirname, join } from "node:path";
import { test } from "node:test";
import assert from "node:assert/strict";
import vm from "node:vm";

const here = dirname(fileURLToPath(import.meta.url));
const root = join(here, "..");
const src = readFileSync(join(root, "Geo.js"), "utf8").replace(/^\.pragma library\s*/, "");
const G = {};
vm.createContext(G);
vm.runInContext(src, G);

function loadGrid() {
  const buf = readFileSync(join(root, "assets", "dem025.bin"));
  return { data: new Int16Array(buf.buffer, buf.byteOffset, buf.length / 2), w: 1440, h: 720 };
}

const near = (a, b, eps) => assert.ok(Math.abs(a - b) <= eps, `${a} !~ ${b} (±${eps})`);

// ---- positions -----------------------------------------------------------

test("ECEF round trip returns the same point", () => {
  for (const [lat, lon, h] of [[0, 0, 0], [-23.55, -46.63, 760], [51.5, -0.12, 11], [78.2, 15.6, 480]]) {
    const p = G.latLonToEcef(lat, lon, h);
    const back = G.ecefToLatLon(p.x, p.y, p.z);
    near(back.lat, lat, 1e-7);
    near(back.lon, lon, 1e-7);
    near(back.heightM, h, 1e-2);
  }
});

test("the equator on the ellipsoid is the semi-major axis from the centre", () => {
  const p = G.latLonToEcef(0, 0, 0);
  near(Math.hypot(p.x, p.y, p.z), 6378137, 1e-3);
});

test("the pole is the semi-minor axis from the centre", () => {
  const p = G.latLonToEcef(90, 0, 0);
  near(Math.hypot(p.x, p.y, p.z), 6356752.314245, 1e-3);
});

// ---- the pointer ray -----------------------------------------------------

test("a ray from space towards the centre hits the point it came from", () => {
  const target = G.latLonToEcef(-23.55, -46.63, 0);
  const origin = { x: target.x * 1.2, y: target.y * 1.2, z: target.z * 1.2 };   // 20 % above
  const dir = { x: -target.x, y: -target.y, z: -target.z };
  const hit = G.rayEllipsoid(origin, dir);
  assert.ok(hit, "the ray must hit the Earth");
  near(hit.lat, -23.55, 1e-6);
  near(hit.lon, -46.63, 1e-6);
});

test("a ray that misses the Earth returns null", () => {
  const origin = { x: 42000000, y: 0, z: 0 };            // far out on the equator
  const dir = { x: 1, y: 0, z: 0 };                       // pointing away
  assert.equal(G.rayEllipsoid(origin, dir), null);
});

test("a ray tangent to the limb reports the horizon, not a false point", () => {
  const origin = G.latLonToEcef(0, 0, 400000);            // 400 km up
  const dir = { x: -1, y: 0, z: 0.05 };                    // steep enough to hit
  const hit = G.rayEllipsoid(origin, dir);
  assert.ok(hit && Math.abs(hit.lat) < 90, "a hit near the limb must still be a surface point");
});

// ---- distances -----------------------------------------------------------

test("great-circle distances match known pairs", () => {
  near(G.greatCircleKm(0, 0, 0, 1), 111.195, 0.01);
  near(G.greatCircleKm(-23.55, -46.63, 51.47, -0.45), 9470, 60);   // São Paulo — London
  near(G.greatCircleKm(0, 0, 0, 180), 20015.1, 0.5);               // antipodes
});

// ---- the pointer ---------------------------------------------------------

test("the pointer ray inverts the shader's camera", () => {
  const R = 300, W = 800, H = 600;
  // the centre of the item is the centre of the view
  const c = G.pointerRay(W, H, W / 2, H / 2, -15, -50, R);
  near(c.lat, -15, 1e-9);
  near(c.lon, -50, 1e-9);
  // half a radius east of centre, at the equator: asin-free, exactly 30 degrees
  const e = G.pointerRay(W, H, W / 2 + R / 2, H / 2, 0, 0, R);
  near(e.lat, 0, 1e-9);
  near(e.lon, 30, 1e-6);
  // half a radius up is 30 degrees of latitude (screen y grows downward)
  const u = G.pointerRay(W, H, W / 2, H / 2 - R / 2, 0, 0, R);
  near(u.lat, 30, 1e-6);
  near(u.lon, 0, 1e-9);
  // outside the disc there is no surface, and the HUD must get null
  assert.equal(G.pointerRay(W, H, W / 2 + R * 1.01, H / 2, 0, 0, R), null);
  assert.equal(G.pointerRay(W, H, 0, 0, 0, 0, R), null);
});

test("the pointer ray marks the limb, where a reading is least trustworthy", () => {
  const R = 300, W = 800, H = 600;
  const nearLimb = G.pointerRay(W, H, W / 2 + R * 0.995, H / 2, 0, 0, R);
  assert.ok(nearLimb && nearLimb.limb === true, "0.995 R must flag as limb");
  const middle = G.pointerRay(W, H, W / 2, H / 2, 0, 0, R);
  assert.equal(middle.limb, false);
});

// ---- a name must fit the card -------------------------------------------

test("a box is kept only when it lies wholly inside the card", () => {
  assert.equal(G.boxFits(860, 860, 10, 10, 100, 16), true);
  assert.equal(G.boxFits(860, 860, -1, 10, 100, 16), false, "past the left edge");
  assert.equal(G.boxFits(860, 860, 800, 10, 100, 16), false, "past the right edge");
  assert.equal(G.boxFits(860, 860, 10, 850, 100, 16), false, "past the bottom");
  assert.equal(G.boxFits(860, 860, 760, 10, 100, 16), true, "flush with the edge");
});

test("the kilometres name the arc across the disc, at every zoom", () => {
  // One law: the disc's rim is the cap the camera names, so a point half that
  // arc from the centre projects exactly on the disc's radius.
  const side = 860, cap = side * 0.47;
  for (const km of [20015, 12000, 6000, 3000, 900, 400, 150]) {
    const r = G.discRadiusPx(km, side);
    const p = G.project(0, (km / 2) / 111.195, side, side, 0, 0, r);
    near(p.x - side / 2, cap, 0.01);
  }
});

test("one degree at the centre is one degPerPixel, from the same radius", () => {
  const side = 860;
  for (const km of [20015, 3000, 400]) {
    const r = G.discRadiusPx(km, side);
    const p = G.project(0, 1, side, side, 0, 0, r);
    near((p.x - side / 2) * G.degPerPixel(r), 1, 0.001);
  }
  // The shader draws a division line as `degPerPixel * 0.5` degrees wide; at the
  // centre that must be half a pixel, which is what "1 px + antialias" claims.
  const r = G.discRadiusPx(400, side);
  near(0.5 * G.degPerPixel(r) * (Math.PI / 180) * r, 0.5, 1e-9);
});

test("the zoom stops at the whole Earth", () => {
  const side = 860, cap = side * 0.47;
  near(G.discRadiusPx(20015, side), cap, 1e-6);
  assert.ok(Math.abs(G.discRadiusPx(40000, side) - cap) < 1e-9, "nothing beyond a hemisphere");
  assert.ok(G.discRadiusPx(4000, side) > G.discRadiusPx(8000, side), "closer is bigger");
});

test("zoomed in, the sphere outgrows the card and a name stops fitting", () => {
  const W = 860, H = 860, half = W / 2;

  // World view: 60 degrees from the centre is comfortably inside the card.
  const wide = G.project(60, 0, W, H, 0, 0, G.discRadiusPx(20015, W));
  assert.equal(wide.visible, true);
  assert.equal(G.boxFits(W, H, wide.x - 50, wide.y - 8, 100, 16), true);

  // 400 km across the disc: 10 degrees of longitude from the centre is still on
  // the near side — project() says visible — but lands thousands of pixels away.
  const tight = G.project(0, 10, W, H, 0, 0, G.discRadiusPx(400, W));
  assert.equal(tight.visible, true, "the near side, not the far one");
  assert.ok(tight.x > W, `x=${tight.x} must be off the card`);
  assert.equal(G.boxFits(W, H, tight.x - 50, tight.y - 8, 100, 16), false);
});

// ---- the elevation grid --------------------------------------------------

test("projecting a point and casting it back lands on the same pixel", () => {
  const R = 389, W = 828, H = 828;
  // all within the visible cap: a point past the limb is meant to be invisible
  for (const [lat, lon] of [[0, 0], [30, 40], [-45, -40], [-10, 20], [45, -30]]) {
    const p = G.project(lat, lon, W, H, 0, 0, R);
    assert.equal(p.visible, true);
    const back = G.pointerRay(W, H, p.x, p.y, 0, 0, R);
    assert.ok(back, `point ${lat},${lon} should cast back onto the disc`);
    near(back.lat, lat, 1e-6);
    near(back.lon, lon, 1e-6);
  }
});

test("a point on the far side produces no mark, one near the limb does", () => {
  const R = 389, W = 828, H = 828;
  assert.equal(G.project(5, 5, W, H, 0, 0, R).visible, true);
  assert.equal(G.project(5, 175, W, H, 0, 0, R).visible, false, "the far side must not draw");
  const rim = G.project(0, 89.5, W, H, 0, 0, R);
  assert.equal(rim.visible, true);
  assert.ok(Math.abs(rim.x - (W / 2 + R * Math.sin(89.5 * Math.PI / 180))) < 1);
});

test("the grid answers with the right sign for land and sea", () => {
  const grid = loadGrid();
  assert.ok(G.demCell(grid, -23.55, -46.63) > 0, "São Paulo is on land");
  assert.ok(G.demCell(grid, -30, -20) < 0, "the South Atlantic is below sea level");
});

test("the reading is a cell that exists, never an interpolation", () => {
  // The Dead Sea cell says -322 m. Bilinear interpolation between centres used
  // to answer +173 m here: a lake bottom reported as dry land 173 m up. Every
  // number the user reads must be a value the dataset actually holds.
  const grid = loadGrid();
  assert.equal(G.demCell(grid, 31.5, 35.47), -322);
  assert.ok(G.demCell(grid, 31.5, 35.47) < 0, "the Dead Sea is below sea level");
});

test("a flat grid answers the same everywhere", () => {
  const flat = { data: new Int16Array(1440 * 720).fill(500), w: 1440, h: 720 };
  assert.equal(G.demCell(flat, -10.123, 20.456), 500);
});

test("the datum sentence is written once, for the CLI and the HUD alike", () => {
  assert.match(G.referenceText("mean sea level (~geoid), not the WGS84 ellipsoid"), /mean sea level \(geoid\)/i);
  assert.match(G.referenceText("mean sea level (~geoid), not the WGS84 ellipsoid"), /WGS84 ellipsoid/);
  // an unknown datum is shown as it came, never translated by guesswork
  assert.equal(G.referenceText("local tide gauge"), "local tide gauge");
  assert.match(G.referenceText(""), /not stated/);
});

test("describe() states the resolution, the reference and the measured error", () => {
  const grid = loadGrid();
  const meta = { grid_error_vs_source: { all: { median_abs_m: 29.8, p95_abs_m: 361.7 } },
                 vertical_reference: "mean sea level (~geoid), not the WGS84 ellipsoid",
                 source: "ETOPO1_Ice_g_geotiff.tif" };
  const d = G.describe(grid, -15.79, -47.88, meta);
  near(d.resolutionDeg, 0.25, 1e-9);
  near(d.resolutionKm, 27.83, 0.01);
  assert.equal(d.medianErrorM, 29.8);
  assert.equal(d.p95ErrorM, 361.7);
  assert.match(d.reference, /sea level/);
  assert.equal(d.sea, false);
  assert.equal(Number.isInteger(d.elevationM), true, "the reading is a whole number of metres");
});

test("a tile sample beats the coarse grid on a summit", () => {
  // The tile covers 27..28 N, 86..87 E, north row first: a point at 27.99 N
  // sits in the first row, not the last.
  const tile = new Int16Array(60 * 60).fill(0);
  tile[0 * 60 + 30] = 7900;
  const v = G.tileCell(tile, 27, 86, 27.99, 86.51);
  assert.ok(v !== null && v > 1000, `tile sample should see the cell, got ${v}`);
});

test("a tile refuses a point outside its degree", () => {
  const tile = new Int16Array(60 * 60).fill(100);
  assert.equal(G.tileCell(tile, 27, 86, 28.5, 86.5), null);
});

// ---- formatting ----------------------------------------------------------

test("coordinates are written with degrees, minutes, seconds and hemisphere", () => {
  assert.equal(G.formatLat(-23.5505), "23°33'01.8\"S");
  assert.equal(G.formatLon(-46.6333), "046°37'59.9\"W");
  assert.equal(G.formatLat(0.5), "00°30'00.0\"N");
  assert.equal(G.formatLon(179.9999), "179°59'59.6\"E");
});

test("elevations use a real minus sign, not a hyphen", () => {
  assert.equal(G.formatElevation(-415), "\u2212415");
  assert.equal(G.formatElevation(3815), "3815");
});
