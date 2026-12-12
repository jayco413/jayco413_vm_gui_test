#!/bin/bash
# Runs in the Ubuntu test VM (over SSH): prints the visible top-level windows as JSON lines
# {"title", "pid", "rect": [x, y, w, h], "foreground"}, optionally only those of one process id.
. "$(dirname "$0")/desktop-env.sh"
PID="${1:-}"
active=$(xdotool getactivewindow 2>/dev/null)
for w in $(xdotool search --onlyvisible --name '.' 2>/dev/null); do
    p=$(xdotool getwindowpid "$w" 2>/dev/null)
    [ -n "$PID" ] && [ "$p" != "$PID" ] && continue
    eval "$(xdotool getwindowgeometry --shell "$w" 2>/dev/null)"
    name=$(xdotool getwindowname "$w" 2>/dev/null)
    [ -z "$name" ] && continue
    python3 -c 'import json,sys; print(json.dumps({"title": sys.argv[1], "pid": sys.argv[2], "rect": [int(v) for v in sys.argv[3:7]], "foreground": sys.argv[7] == sys.argv[8]}))' \
        "$name" "${p:-}" "${X:-0}" "${Y:-0}" "${WIDTH:-0}" "${HEIGHT:-0}" "$w" "${active:-}"
done
