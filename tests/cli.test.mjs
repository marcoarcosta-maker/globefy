// The command line's own contract. It exists because of a real failure: the
// panel asked for station 57 and the player started one in Ghana, since a bare
// number is a text query and "#57" is the index. run `--dry-run` plays nothing.

import { test } from "node:test";
import assert from "node:assert/strict";
import { mkdtempSync, mkdirSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join, dirname } from "node:path";
import { fileURLToPath } from "node:url";
import { execFileSync } from "node:child_process";

const here = dirname(fileURLToPath(import.meta.url));
const cli = join(here, "..", "bin", "globefy");

function runtimeWith(meta) {
  const tmp = mkdtempSync(join(tmpdir(), "globefy-cli-"));
  const dir = join(tmp, "globefy");
  mkdirSync(dir, { recursive: true });
  writeFileSync(join(dir, "meta.json"), JSON.stringify(meta));
  return tmp;
}

const META = {
  n: 2,
  name: ["Alpha Jazz", "057 radio"],
  country: ["Brazil", "Ghana"],
  cc: ["BR", "GH"],
  codec: ["MP3", "MP3"],
  kbps: [128, 320],
  url: ["https://x/alpha", "https://x/057"],
  lat: [-22.9, 5.6],
  lon: [-43.2, -0.2],
  est: [0, 0],
  rank: [10, 0]
};

function dryRun(runtime, arg) {
  const out = execFileSync(process.execPath, [cli, "play", "--dry-run", arg], {
    env: { ...process.env, XDG_RUNTIME_DIR: runtime },
    encoding: "utf8"
  });
  return JSON.parse(out);
}

test("#1 is the station at index 1", () => {
  const rt = runtimeWith(META);
  const r = dryRun(rt, "#1");
  assert.equal(r.index, 1);
  assert.equal(r.name, "057 radio");
});

test("a bare number is a text query, not an index — the bug that played Ghana", () => {
  const rt = runtimeWith(META);
  const r = dryRun(rt, "0");
  // "0" matches the NAME "057 radio"; it must not silently mean index 0.
  assert.notEqual(r.index, 0, "a bare number must not be read as an index");
  assert.equal(r.name, "057 radio");
});

test("a word still searches by name", () => {
  const rt = runtimeWith(META);
  assert.equal(dryRun(rt, "jazz").index, 0);
});
