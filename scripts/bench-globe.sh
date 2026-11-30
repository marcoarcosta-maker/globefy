#!/bin/sh
# Bench the globe: frames and CPU time per frame while it turns every frame.
#
#   scripts/bench-globe.sh [width] [height] [seconds]
#
# Runs headless on the real GPU (eglfs + surfaceless EGL — the only headless GL
# path on this machine, see docs/PLACAR.md). CPU time comes from the process's
# own schedstat, so it is the sum of every thread, and the GUI thread is
# reported apart because that is the one the bar shares.
set -eu
here=$(cd "$(dirname "$0")/.." && pwd)
w=${1:-1440}; h=${2:-1440}; secs=${3:-6}
log=$(mktemp "${TMPDIR:-/tmp}/globefy-bench.XXXXXX")

QT_QUICK_BACKEND=rhi QSG_RHI_BACKEND=opengl QT_QPA_PLATFORM=eglfs \
  EGL_PLATFORM=surfaceless QT_FORCE_STDERR_LOGGING=1 \
  timeout $((secs + 30)) /usr/lib/qt6/bin/qml "$here/tests/offscreen/bench.qml" -- "$w" "$h" "$secs" >"$log" 2>&1 &
pid=$!

# wait for the first frame line, then sample the threads
i=0
while ! grep -q 'bench-globe: start' "$log" 2>/dev/null && [ $i -lt 100 ]; do i=$((i + 1)); sleep 0.1; done
qml=$(pgrep -P "$pid" | head -1)
threads() { for t in /proc/"$qml"/task/*; do echo "$(cut -d' ' -f1 "$t/schedstat") $(cat "$t/comm" 2>/dev/null)"; done 2>/dev/null; }
a=$(threads); t1=$(date +%s.%N)
sleep $((secs - 1))
b=$(threads); t2=$(date +%s.%N)
wait "$pid" || true

grep 'bench-globe: frames=' "$log" | tail -1
A="$a" B="$b" T1="$t1" T2="$t2" python3 - <<'PY'
import os
def parse(s):
    out = {}
    for line in s.strip().splitlines():
        parts = line.split(None, 1)
        if len(parts) != 2:
            continue
        cpu, name = int(parts[0]), parts[1].strip()
        out[name] = out.get(name, 0) + cpu
    return out
a, b = parse(os.environ["A"]), parse(os.environ["B"])
dt = float(os.environ["T2"]) - float(os.environ["T1"])
total = sum(b.values()) - sum(a.values())
print("janela %.1f s" % dt)
for name in sorted(b, key=lambda n: -(b[n] - a.get(n, 0)))[:4]:
    d = b[name] - a.get(name, 0)
    if d > 0:
        print("  %-18s %8.1f ms de CPU (%.1f s de relógio)" % (name, d / 1e9 * 1000, d / 1e9))
PY
rm -f "$log"
