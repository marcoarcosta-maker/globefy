// Tests for bin/globefy-serve: the tile branch (build, fail-once, evict).
//
// Run: node --test tests/serve.test.mjs   (scripts/check.sh runs it)
//
// Nothing here touches the real cache or the real ETOPO1 source: every test gets
// its own XDG_CACHE_HOME and, where a build is involved, a stub builder through
// GLOBEFY_TILE_CMD. A stub's tile holds synthetic values — that is a fixture,
// never data the plugin would show for a real place.

import test from "node:test";
import assert from "node:assert/strict";
import { spawn } from "node:child_process";
import { mkdtempSync, mkdirSync, writeFileSync, readdirSync, existsSync, utimesSync, readFileSync, chmodSync } from "node:fs";
import { tmpdir } from "node:os";
import { join, dirname } from "node:path";
import { fileURLToPath } from "node:url";

const here = dirname(fileURLToPath(import.meta.url));
const root = join(here, "..");
const SERVE = join(root, "bin", "globefy-serve");

function cacheDirFor(tmp) { return join(tmp, "globefy", "dem"); }

// A builder that records its calls and either writes a tile or fails.
function stubBuilder(tmp, { fail = false, value = 1234 } = {}) {
  const log = join(tmp, "builds.log");
  const script = join(tmp, "stub-tile.mjs");
  const body = `#!/usr/bin/env node
import { writeFileSync, appendFileSync, mkdirSync } from "node:fs";
import { join } from "node:path";
const [lat, lon] = process.argv.slice(3);
appendFileSync(${JSON.stringify(log)}, lat + " " + lon + "\\n");
if (${fail ? "true" : "false"}) {
  process.stderr.write("globefy: dem-tile: source not found: /nowhere/ETOPO1.tif (run tools/build-terrain.sh once)\\n");
  process.exit(2);
}
const dir = join(process.env.XDG_CACHE_HOME, "globefy", "dem");
mkdirSync(dir, { recursive: true });
const buf = new Int16Array(60 * 60).fill(${value});
writeFileSync(join(dir, "t_" + Math.floor(Number(lat)) + "_" + Math.floor(Number(lon)) + ".bin"), Buffer.from(buf.buffer));
`;
  writeFileSync(script, body);
  chmodSync(script, 0o755);          // the helper spawns it directly, as it does bin/globefy
  return { log, script };
}

// Start the helper on a private cache and ask it questions one at a time.
function startServe(env) {
  const child = spawn(process.execPath, [SERVE], { env: { ...process.env, ...env }, stdio: ["pipe", "pipe", "inherit"] });
  // One JSON line per answer; a data event may carry half a line or two of them.
  let buffered = "";
  const waiting = [];
  child.stdout.on("data", (d) => {
    buffered += String(d);
    let nl;
    while ((nl = buffered.indexOf("\n")) >= 0) {
      const line = buffered.slice(0, nl);
      buffered = buffered.slice(nl + 1);
      const w = waiting.shift();
      if (w) { try { w(JSON.parse(line)); } catch (e) { /* ignore garbage */ } }
    }
  });
  const answer = (line) => new Promise((resolve) => { waiting.push(resolve); child.stdin.write(line + "\n"); });
  return { child, answer, stop: () => new Promise((r) => { child.on("exit", r); child.stdin.end(); }) };
}

const wait = (ms) => new Promise((r) => setTimeout(r, ms));

// Poll rather than sleep a guessed interval: a spawn + node startup is 50-300 ms
// on this machine and a fixed sleep either flakes or wastes a second per test.
async function until(fn, timeoutMs = 5000) {
  const started = Date.now();
  while (Date.now() - started < timeoutMs) {
    if (fn()) return true;
    await wait(25);
  }
  return false;
}

// ---- the grid path, no tiles involved -----------------------------------

test("a world-zoom reading comes from the 0.25 deg grid, as the CLI says", async () => {
  const tmp = mkdtempSync(join(tmpdir(), "globefy-serve-"));
  const s = startServe({ XDG_CACHE_HOME: tmp });
  try {
    const r = await s.answer("-22.37 -41.78 3000");
    assert.equal(r.ok, true);
    assert.equal(r.elevationM, 37);              // the cell, not an interpolation
    assert.equal(Math.round(r.resolutionKm * 100) / 100, 27.83);
    assert.equal(r.sea, false);
    assert.match(r.reference, /mean sea level/);
  } finally { await s.stop(); }
});

test("a reading outside any tile evidence says so instead of guessing", async () => {
  const tmp = mkdtempSync(join(tmpdir(), "globefy-serve-"));
  const s = startServe({ XDG_CACHE_HOME: tmp, GLOBEFY_TILE_CMD: join(tmp, "does-not-exist") });
  try {
    const r = await s.answer("10.5 20.5 3000");   // world zoom: no tile asked for
    assert.equal(r.tile, null);
  } finally { await s.stop(); }
});

// ---- the build branch ----------------------------------------------------

test("a missing tile is built, and a second request answers from the file", async () => {
  const tmp = mkdtempSync(join(tmpdir(), "globefy-serve-"));
  const stub = stubBuilder(tmp, { value: 4321 });
  const s = startServe({ XDG_CACHE_HOME: tmp, GLOBEFY_TILE_CMD: stub.script });
  try {
    const first = await s.answer("31.5 35.47 600");
    assert.match(first.tile, /building tile/);
    assert.equal(first.sea, true, "the grid answer is still there while the build runs");

    const cacheDir = join(tmp, "globefy", "dem", "t_31_35.bin");
    assert.ok(await until(() => existsSync(cacheDir)), "the stub wrote the tile");
    const second = await s.answer("31.5 35.47 600");
    assert.equal(second.elevationM, 4321, "the tile's own shared value");
    assert.equal(Math.round(second.resolutionKm * 1000) / 1000, 1.853);
    assert.match(second.source, /1' tile/);
    assert.equal(readFileSync(stub.log, "utf8").trim().split("\n").length, 1, "built exactly once");
  } finally { await s.stop(); }
});

test("a failing build is reported once and never retried per mouse move", async () => {
  const tmp = mkdtempSync(join(tmpdir(), "globefy-serve-"));
  const stub = stubBuilder(tmp, { fail: true });
  const s = startServe({ XDG_CACHE_HOME: tmp, GLOBEFY_TILE_CMD: stub.script });
  try {
    await s.answer("31.5 35.47 600");
    assert.ok(await until(() => existsSync(stub.log)), "the builder ran");
    await wait(150);                              // let the exit event land
    const after = await s.answer("31.5 35.47 600");
    assert.match(after.tile, /tile unavailable/);
    assert.match(after.tile, /build-terrain/, "the reason says what to run");
    assert.ok(after.tile.length < 80, "short enough for one HUD line");
    assert.equal(after.elevationM, -322, "the grid still answers while the tile fails");

    await s.answer("31.5 35.48 600");             // same degree, different point
    await wait(300);
    assert.equal(readFileSync(stub.log, "utf8").trim().split("\n").length, 1,
      "one spawn for the degree, however many hovers");
  } finally { await s.stop(); }
});

// ---- searching a city (E8) ----------------------------------------------

test("a city name answers with the stations nearest it, accents included", async () => {
  const tmp = mkdtempSync(join(tmpdir(), "globefy-serve-"));
  const rt = join(tmp, "runtime");
  mkdirSync(rt, { recursive: true });

  // One station placed exactly on São Paulo, in radio.ppm's own packing.
  const W = 256, H = 200;
  const ppm = Buffer.alloc(W * H * 3);
  const enc = (v) => Math.round(v * 16777215);
  const put = (x, y, value) => { const i = (y * W + x) * 3; ppm[i] = (value >> 16) & 255; ppm[i + 1] = (value >> 8) & 255; ppm[i + 2] = value & 255; };
  put(0, 0, enc((-23.5505 + 90) / 180));        // latitude of São Paulo
  put(0, 1, enc((-46.6333 + 180) % 360 / 360));  // longitude of São Paulo
  put(0, 2, (128 << 8) | 1);                    // 128 kbps, published coordinates
  put(0, 3, enc(0));                            // rank
  writeFileSync(join(rt, "radio.ppm"), Buffer.concat([Buffer.from(`P6\n${W} ${H}\n255\n`), ppm]));
  writeFileSync(join(rt, "meta.json"), JSON.stringify({
    n: 1, name: ["Rádio Teste FM"], country: ["Brazil"], cc: ["BR"], codec: ["MP3"],
    kbps: [128], url: ["https://x/1"], lat: [-23.5505], lon: [-46.6333], est: [0], rank: [0]
  }));

  const s = startServe({ XDG_CACHE_HOME: tmp, GLOBEFY_RUNTIME_DIR: rt });
  try {
    const r = await s.answer("search sao paulo 5");
    assert.equal(r.ok, true);
    assert.ok(r.place, "the city must be recognised");
    assert.equal(r.place.name, "São Paulo", "the display name keeps its accent");
    assert.equal(r.place.cc, "BR");
    // the station sits on the city: distance must be ~0, not a country centroid
    assert.equal(r.nearby.length, 1);
    assert.ok(r.nearby[0].km <= 1, `expected a station at the city, got ${r.nearby[0].km} km`);
    assert.equal(r.nearby[0].name, "Rádio Teste FM");
  } finally { await s.stop(); }
});

test("every word must match: 'antena juiz de fora' finds the station", async () => {
  const tmp = mkdtempSync(join(tmpdir(), "globefy-serve-"));
  const rt = join(tmp, "runtime");
  mkdirSync(rt, { recursive: true });
  writeFileSync(join(rt, "meta.json"), JSON.stringify({
    n: 2,
    name: ["Antena 1 FM 91.3 MHz / Juiz de Fora - MG", "Rádio Catedral FM 102,3 MHz (Juiz de Fora - MG)"],
    country: ["Brazil", "Brazil"], cc: ["BR", "BR"], codec: ["MP3", "AAC"], kbps: [128, 48],
    url: ["https://x/1", "https://x/2"], lat: [-21.76, -21.76], lon: [-43.35, -43.35],
    est: [0, 0], rank: [10, 5]
  }));
  const s = startServe({ XDG_CACHE_HOME: tmp, GLOBEFY_RUNTIME_DIR: rt });
  try {
    // one substring needle answered nothing for this: the words are not adjacent
    const r = await s.answer("search antena juiz de fora 5");
    assert.equal(r.total, 1);
    assert.equal(r.matches[0].idx, 0);
    // and the order of the words does not matter
    const r2 = await s.answer("search juiz antena 5");
    assert.equal(r2.total, 1);
  } finally { await s.stop(); }
});

test("a query that is nobody's name still finds the city", async () => {
  const tmp = mkdtempSync(join(tmpdir(), "globefy-serve-"));
  const rt = join(tmp, "runtime");
  mkdirSync(rt, { recursive: true });
  writeFileSync(join(rt, "meta.json"), JSON.stringify({ n: 0, name: [], country: [], cc: [], codec: [], kbps: [], url: [], lat: [], lon: [], est: [], rank: [] }));
  const s = startServe({ XDG_CACHE_HOME: tmp, GLOBEFY_RUNTIME_DIR: rt });
  try {
    const r = await s.answer("search curitiba 3");
    assert.equal(r.matches.length, 0, "no station is called Curitiba in this catalogue");
    assert.ok(r.place, "…but the city must still be found");
    assert.match(r.place.name, /Curitiba/);
  } finally { await s.stop(); }
});

// ---- place names on the globe -------------------------------------------

test("labels follow the zoom: countries above, cities below", async () => {
  const tmp = mkdtempSync(join(tmpdir(), "globefy-serve-"));
  const rt = join(tmp, "runtime");
  mkdirSync(rt, { recursive: true });
  writeFileSync(join(rt, "meta.json"), JSON.stringify({ n: 0, name: [], country: [], cc: [], codec: [], kbps: [], url: [], lat: [], lon: [], est: [], rank: [] }));
  const s = startServe({ XDG_CACHE_HOME: tmp, GLOBEFY_RUNTIME_DIR: rt });
  try {
    const wide = await s.answer("labels -22.37 -41.78 20015 90");
    assert.equal(wide.ok, true);
    assert.ok(wide.labels.length > 0, "the globe must name something");
    assert.ok(wide.labels.every((l) => l.kind === "country"),
      "at 20 000 km a state or a city would be noise");

    const close = await s.answer("labels -22.37 -41.78 400 90");
    assert.ok(close.labels.some((l) => l.kind === "city"), "a region shows its cities");
    assert.ok(close.labels.some((l) => l.kind === "state"), "…and its states");
  } finally { await s.stop(); }
});

test("states arrive before cities — country, state, city", async () => {
  const tmp = mkdtempSync(join(tmpdir(), "globefy-serve-"));
  const rt = join(tmp, "runtime");
  mkdirSync(rt, { recursive: true });
  writeFileSync(join(rt, "meta.json"), JSON.stringify({ n: 0, name: [], country: [], cc: [], codec: [], kbps: [], url: [], lat: [], lon: [], est: [], rank: [] }));
  const s = startServe({ XDG_CACHE_HOME: tmp, GLOBEFY_RUNTIME_DIR: rt });
  try {
    // The regression: at 5 000 km the screen named capitals where it should have
    // named states, because states only entered below 3 000 km.
    const mid = await s.answer("labels -18 -46 5000 90");
    assert.ok(mid.labels.some((l) => l.kind === "state"), "states must be there at 5 000 km");
    assert.equal(mid.labels.filter((l) => l.kind === "city").length, 0,
      "no city at 5 000 km: the progression is country, state, city");

    const deep = await s.answer("labels -20 -45.5 1800 90");
    assert.ok(deep.labels.some((l) => l.kind === "state"));
    assert.ok(deep.labels.some((l) => l.kind === "city"), "cities arrive at 1 800 km");
  } finally { await s.stop(); }
});

test("a name the atlas does not have is not invented", async () => {
  const s = startServe({ XDG_CACHE_HOME: mkdtempSync(join(tmpdir(), "globefy-serve-")) });
  try {
    // middle of the South Pacific: no city, no state, and the nearest countries
    // are beyond the reach of a 300 km view
    const r = await s.answer("labels -40 -140 300 90");
    assert.equal(r.ok, true);
    assert.equal(r.labels.length, 0);
  } finally { await s.stop(); }
});

// ---- the cache -----------------------------------------------------------

test("the cache keeps 400 tiles and evicts the least recently used", async () => {
  const tmp = mkdtempSync(join(tmpdir(), "globefy-serve-"));
  const dem = cacheDirFor(tmp);
  mkdirSync(dem, { recursive: true });
  // 405 dummies, oldest first by mtime, none in the degree we are about to ask
  for (let i = 0; i < 405; i++) {
    const p = join(dem, `t_${i}_0.bin`);
    writeFileSync(p, Buffer.alloc(60 * 60 * 2, i % 250));
    const t = new Date(Date.now() - (500 - i) * 60000);
    utimesSync(p, t, t);
  }
  const s = startServe({ XDG_CACHE_HOME: tmp });
  try {
    await s.answer("10.5 20.5 3000");             // grid only: no build, but eviction runs
    const left = readdirSync(dem).filter((f) => f.endsWith(".bin"));
    assert.equal(left.length, 400, "the cap is 400 (2.8 MB)");
    assert.equal(existsSync(join(dem, "t_0_0.bin")), false, "the five oldest went first");
    assert.equal(existsSync(join(dem, "t_4_0.bin")), false);
    assert.equal(existsSync(join(dem, "t_5_0.bin")), true, "the sixth stayed");
    assert.equal(existsSync(join(dem, "t_404_0.bin")), true, "the newest stayed");
  } finally { await s.stop(); }
});
// ---- fine geography tiles (2026-11-30) -----------------------------------

// A builder that writes the two files the helper looks for, and logs its calls.
function geoStub(tmp, { municipal = true } = {}) {
  const log = join(tmp, "geo-builds.log");
  const script = join(tmp, "stub-geo.mjs");
  const body = `#!/usr/bin/env node
import { writeFileSync, appendFileSync, mkdirSync } from "node:fs";
import { join } from "node:path";
const argv = process.argv.slice(2);
const lat = Number(argv[0]), lon = Number(argv[1]);
const span = Number(argv[argv.indexOf("--span") + 1] || 8);
appendFileSync(${JSON.stringify(log)}, lat + " " + lon + " " + span + "\\n");
const lat0 = Math.min(90 - span, Math.floor(lat / span) * span);
const lon0 = Math.floor(lon / span) * span;
const dir = join(process.env.XDG_CACHE_HOME, "globefy", "geotiles");
mkdirSync(dir, { recursive: true });
const base = join(dir, "g_" + lat0 + "_" + lon0 + "_s" + span);
writeFileSync(base + ".png", Buffer.from([0, 0, 0]));
writeFileSync(base + ".json", JSON.stringify({ lat0, lon0, span, size: 2048, municipal: ${municipal} }));
process.stdout.write(JSON.stringify({ ok: true, path: base + ".png", lat0, lon0, span, size: 2048, municipal: ${municipal} }) + "\\n");
`;
  writeFileSync(script, body);
  chmodSync(script, 0o755);
  return { log, script };
}

test("a fine geography tile is cut once, then answered from the file", async () => {
  const tmp = mkdtempSync(join(tmpdir(), "globefy-serve-"));
  const stub = geoStub(tmp, { municipal: true });
  const s = startServe({ XDG_CACHE_HOME: tmp, GLOBEFY_GEOTILE_CMD: stub.script });
  try {
    const first = await s.answer("geotile -22.4 -41.8");
    assert.equal(first.request, "geotile");
    assert.equal(first.building, true, "the first request starts the cut");
    const file = join(tmp, "globefy", "geotiles", "g_-24_-48_s8.png");
    assert.ok(await until(() => existsSync(file)), "the stub wrote the tile");

    const second = await s.answer("geotile -22.4 -41.8");
    assert.equal(second.ok, true);
    assert.equal(second.path, file);
    assert.deepEqual([second.lat0, second.lon0, second.span], [-24, -48, 8]);
    assert.equal(second.municipal, true, "the flag comes from the sidecar, not from the request");
    assert.equal(readFileSync(stub.log, "utf8").trim().split("\n").length, 1, "cut exactly once");
  } finally { await s.stop(); }
});

test("a tile without a municipal source says so instead of inventing lines", async () => {
  const tmp = mkdtempSync(join(tmpdir(), "globefy-serve-"));
  const stub = geoStub(tmp, { municipal: false });
  const s = startServe({ XDG_CACHE_HOME: tmp, GLOBEFY_GEOTILE_CMD: stub.script });
  try {
    await s.answer("geotile -22.4 -41.8");
    assert.ok(await until(() => existsSync(join(tmp, "globefy", "geotiles", "g_-24_-48_s8.png"))));
    const reply = await s.answer("geotile -22.4 -41.8");
    assert.equal(reply.municipal, false);
  } finally { await s.stop(); }
});

test("higher latitudes ask for a wider tile, where a degree is shorter", async () => {
  const tmp = mkdtempSync(join(tmpdir(), "globefy-serve-"));
  const stub = geoStub(tmp);
  const s = startServe({ XDG_CACHE_HOME: tmp, GLOBEFY_GEOTILE_CMD: stub.script });
  try {
    const low = await s.answer("geotile -22.4 -41.8");
    const high = await s.answer("geotile 55.5 37.6");
    assert.equal(low.span, 8);
    assert.equal(high.span, 16, "8 degrees of longitude at 55 N are 7, not 11");
    assert.equal(high.lat0, 48, "tiles stay on multiples of their own span");
  } finally { await s.stop(); }
});
