#!/bin/sh
# Smoke test for the audio engine, without a network and without making noise.
#
#   scripts/smoke-audio.sh
#
# Starts player/globefy-player on a private runtime directory with mpv's null
# audio output, plays a locally generated tone through D-Bus, and checks the
# states MPRIS reports: Playing → Paused → Playing → volume → Stopped, plus the
# refusal of a non-http scheme. Skips (exit 0) when the pieces are not here.
set -eu

here=$(cd "$(dirname "$0")/.." && pwd)
runtime=$(mktemp -d "${TMPDIR:-/tmp}/globefy-audio.XXXXXX")
tone="$runtime/tone.wav"
player_pid=""
cleanup() {
  [ -n "$player_pid" ] && kill "$player_pid" 2>/dev/null || true
  rm -rf "$runtime"
}
trap cleanup EXIT INT TERM

for need in mpv gdbus; do
  command -v "$need" >/dev/null 2>&1 || { echo "skip: $need not found"; exit 0; }
done
/usr/bin/python3 -c "import dbus, gi" 2>/dev/null || { echo "skip: system python lacks python-dbus/python-gobject"; exit 0; }

python3 - "$tone" <<'PY'
import math, struct, sys, wave
w = wave.open(sys.argv[1], "wb")
w.setnchannels(1); w.setsampwidth(2); w.setframerate(22050)
w.writeframes(b"".join(struct.pack("<h", int(4000 * math.sin(2 * math.pi * 440 * i / 22050)))
                       for i in range(22050 * 30)))
w.close()
PY

/usr/bin/python3 "$here/player/globefy-player" --runtime-dir "$runtime" --mpv-args=--ao=null &
player_pid=$!
i=0
while [ $i -lt 40 ]; do
  gdbus call --session --dest org.mpris.MediaPlayer2.globefy --object-path /org/mpris/MediaPlayer2 \
    --method org.freedesktop.DBus.Properties.Get org.mpris.MediaPlayer2.Player PlaybackStatus >/dev/null 2>&1 && break
  i=$((i + 1)); sleep 0.1
done

call() {
  gdbus call --session --dest org.mpris.MediaPlayer2.globefy --object-path /org/mpris/MediaPlayer2 "$@" 2>&1
}
status() { call --method org.freedesktop.DBus.Properties.Get org.mpris.MediaPlayer2.Player PlaybackStatus; }
check() {  # check <what> <expected substring> <actual>
  case "$3" in
    *"$2"*) echo "ok   $1" ;;
    *) echo "FAIL $1: want '$2', got '$3'"; exit 1 ;;
  esac
}

check "player answers on MPRIS" "Stopped" "$(status)"
check "plays a local stream" "true" "$(call --method org.globefy.Player1.PlayUrl "file://$tone" "Tom" "Globefy")"
sleep 1
check "reports Playing" "Playing" "$(status)"
call --method org.mpris.MediaPlayer2.Player.Pause >/dev/null; sleep 0.8
check "reports Paused" "Paused" "$(status)"
call --method org.mpris.MediaPlayer2.Player.Play >/dev/null; sleep 0.8
check "resumes" "Playing" "$(status)"
call --method org.globefy.Player1.SetVolume 35 >/dev/null; sleep 0.6
volume=$(call --method org.freedesktop.DBus.Properties.Get org.mpris.MediaPlayer2.Player Volume)
if python3 - "$volume" <<'PY'
import re, sys
m = re.search(r"([0-9]*\.?[0-9]+)", sys.argv[1])
sys.exit(0 if m and abs(float(m.group(1)) - 0.35) < 0.01 else 1)
PY
then echo "ok   sets volume (0.35 within 1 %)"; else echo "FAIL sets volume: $volume"; exit 1; fi
call --method org.mpris.MediaPlayer2.Player.Stop >/dev/null; sleep 0.8
check "stops" "Stopped" "$(status)"
check "refuses a non-http scheme" "false" "$(call --method org.globefy.Player1.PlayUrl "ftp://x/y" "x" "y")"

echo "audio smoke test: all good"
