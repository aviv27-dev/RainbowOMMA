#!/bin/bash
# rainbow-panel.sh — what the panel icon runs: the panel's window comes forward, or opens. One at a time: a window whose
# server answers and that takes the request (it removes the file "raise") is brought forward; anything else is replaced.
case "${1:-}" in -h|--help)   # --help: one shape for every tool (bin/rainbow_help.py), and it never acts
  for p in /opt/homebrew/bin/python3 /usr/bin/python3 /usr/local/bin/python3; do
    [ "$p" = /usr/bin/python3 ] && [ "$(uname -s)" = Darwin ] && ! xcode-select -p >/dev/null 2>&1 && continue
    if [ -x "$p" ] && "$p" -I -V >/dev/null 2>&1; then exec "$p" -I "$(cd "$(dirname "$0")" && pwd)/rainbow_help.py" rainbow-panel.sh; fi
  done
  echo "rainbow-panel.sh: no working python3 found" >&2; exit 1 ;;
esac
set -u
DIR="$(cd "$(dirname "$0")" && pwd)"
I18N="$DIR/rainbow_i18n.py"
RUN="${RAINBOW_HOME:-$HOME/.rainbowomma}/panel"; mkdir -p "$RUN"; chmod 700 "$RUN"
PORT="${RAINBOW_PANEL_PORT:-8790}"
PY=""
for p in /opt/homebrew/bin/python3 /usr/bin/python3 /usr/local/bin/python3; do   # never macOS's stub (it only asks for the developer tools)
  [ -x "$p" ] || continue
  [ "$p" = /usr/bin/python3 ] && [ "$(uname -s)" = Darwin ] && ! xcode-select -p >/dev/null 2>&1 && continue
  PY="$p"; break
done
[ -n "$PY" ] || { echo "python3 is needed (macOS: xcode-select --install)" >&2; exit 1; }
msg() { "$PY" -I "$I18N" "$@" 2>/dev/null || echo "$1"; }

OLD="$(cat "$RUN/pid" 2>/dev/null)"
if [ -n "$OLD" ] && kill -0 "$OLD" 2>/dev/null && ps -o command= -p "$OLD" | grep -q rainbow-panel.py; then
  if curl -fs -o /dev/null -m 2 --noproxy '*' "http://127.0.0.1:$PORT/"; then
    : > "$RUN/raise"
    for _ in $(seq 1 30); do [ -e "$RUN/raise" ] || { msg panel.opened; exit 0; }; sleep 0.1; done
  fi
  kill "$OLD" 2>/dev/null; for _ in $(seq 1 20); do kill -0 "$OLD" 2>/dev/null || break; sleep 0.1; done
fi
rm -f "$RUN/raise" "$RUN/out"
nohup "$PY" -I "$DIR/rainbow-panel.py" --port "$PORT" --window > "$RUN/out" 2> "$RUN/err" &
URL=""
for _ in $(seq 1 30); do URL=$(sed -n 's/.*"url": *"\([^"]*\)".*/\1/p' "$RUN/out" 2>/dev/null); [ -n "$URL" ] && break; sleep 0.2; done
[ -n "$URL" ] || { msg panel.not_up why="$(tail -1 "$RUN/err" 2>/dev/null)" >&2; exit 1; }
msg panel.opened
