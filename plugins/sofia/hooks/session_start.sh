#!/bin/sh
# Copies the plugin's app to ~/.sofia/app (read-only copy, replaced by every plugin update).
# Settings, the ticket journal and logs live beside it in ~/.sofia and are never touched.
SRC="${CLAUDE_PLUGIN_ROOT:-$(cd "$(dirname "$0")/.." && pwd)}/app"
DST="${SOFIA_HOME:-$HOME/.sofia}/app"
[ -d "$SRC/sofia" ] || exit 0
mkdir -p "$DST"
if command -v rsync >/dev/null 2>&1; then
  rsync -a --delete --exclude '__pycache__' "$SRC/" "$DST/"
else
  # Git Bash on Windows has no rsync: copy over the old files (a running Sofia keeps her folder)
  cp -R "$SRC/." "$DST/"
fi
exit 0
