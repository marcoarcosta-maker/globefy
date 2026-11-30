#!/bin/sh
# Copy this repository into the plugin folder the shell loads, then hot-reload
# happens on its own (the shell watches ~/.config/omarchy/plugins/).
#
# The copy is not a symlink on purpose: `omarchy plugin validate` refuses
# symlinks anywhere inside a plugin folder.
#
#   scripts/deploy.sh            copy and validate
#   scripts/deploy.sh --dry-run  show what would be copied
set -eu

here=$(cd "$(dirname "$0")/.." && pwd)
id=$(sed -n 's/.*"id": "\([^"]*\)".*/\1/p' "$here/manifest.json" | head -1)
[ -n "$id" ] || { echo "deploy: cannot read the id from manifest.json" >&2; exit 2; }
target="$HOME/.config/omarchy/plugins/$id"

rsync_flags="-a --delete --exclude .git/ --exclude out/ --exclude __pycache__/"
[ "${1:-}" = "--dry-run" ] && rsync_flags="$rsync_flags --dry-run --itemize-changes"

mkdir -p "$target"
# shellcheck disable=SC2086
rsync $rsync_flags "$here/" "$target/"

echo "deployed to $target"
command -v omarchy >/dev/null && omarchy plugin validate "$target"
