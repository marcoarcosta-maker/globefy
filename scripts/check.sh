#!/bin/sh
# The checks CI runs, runnable here: manifest sanity, feeder tests, JS tests.
# `omarchy plugin validate .` remains the authoritative gate and is run by
# scripts/deploy.sh and by hand; it is not available on GitHub runners.
set -eu
here=$(cd "$(dirname "$0")/.." && pwd)
cd "$here"
fail=0

echo "== manifest.json"
python3 - "$here/manifest.json" <<'PY' || fail=1
import json, sys
d = json.load(open(sys.argv[1]))
assert d.get("schemaVersion") == 1, "schemaVersion must be the number 1"
for f in ("id", "name", "version", "kinds", "entryPoints"):
    assert d.get(f), f"missing {f}"
assert isinstance(d["kinds"], list) and d["kinds"], "kinds must be a non-empty array"
for ep in d["entryPoints"].values():
    assert not ep.startswith("/") and ".." not in ep, f"unsafe entry point {ep}"
print("ok")
PY

echo "== qml lint (when the tool is here)"
if [ -x /usr/lib/qt6/bin/qmllint ]; then
  /usr/lib/qt6/bin/qmllint -I /usr/share/omarchy/shell \
    BarWidget.qml Service.qml Panel.qml 2>&1 | grep -v 'Unqualified access\|block-scope-var-declaration\|^ \|^\^' || true
else
  echo "skip (qmllint not installed)"
fi

echo "== assets (elevation artefacts)"
python3 -m unittest discover -s tests -t . -p 'test_assets.py' || fail=1

echo "== feeders (python)"
if [ -d tests/feeds ]; then
  python3 -m unittest discover -s tests/feeds -t . || fail=1
else
  echo "skip (no tests/feeds yet)"
fi

echo "== model (node)"
if [ -d tests ] && ls tests/*.test.mjs >/dev/null 2>&1; then
  node --test tests/*.test.mjs || fail=1
else
  echo "skip (no *.test.mjs yet)"
fi

exit $fail
