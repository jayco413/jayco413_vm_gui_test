#!/bin/bash
# Runs in the Ubuntu test VM (over SSH): (re)starts an app on the signed-in user's desktop as a transient systemd
# user unit (so its output lands in the journal), waits for its window, places it, activates it, and prints a JSON
# line. The launch description is a JSON file (same fields as the Windows start-app.ps1):
#   { "app": "/path/App", "args": [], "env": {}, "unset_env": [], "cwd": null, "process": "App",
#     "state_file": "/tmp/state.json" | null, "window": {"x":0,"y":0,"width":1000,"height":700} | {"maximize":true},
#     "title": "regex of the window title" | null, "unit": "gui-test-app", "timeout": 60 }
set -u
SPEC="$1"
. "$(dirname "$0")/desktop-env.sh"
eval "$(python3 - "$SPEC" <<'PY'
import json, shlex, sys
s = json.load(open(sys.argv[1]))
q = shlex.quote
print("APP=" + q(s["app"]))
print("ARGS=(" + " ".join(q(a) for a in s.get("args") or []) + ")")
print("ENVS=(" + " ".join(q(f"-E{k}={v}") for k, v in (s.get("env") or {}).items()) + ")")
print("UNSET=(" + " ".join(q(n) for n in s.get("unset_env") or []) + ")")
print("CWD=" + q(s.get("cwd") or ""))
print("STATE=" + q(s.get("state_file") or ""))
print("TITLE=" + q(s.get("title") or ""))
print("UNIT=" + q(s.get("unit") or "gui-test-app"))
print("TIMEOUT=" + str(int(s.get("timeout") or 60)))
w = s.get("window") or {}
print("MAXIMIZE=" + ("1" if w.get("maximize") else ""))
print("GEOMETRY=" + q(" ".join(str(w[k]) for k in ("x", "y", "width", "height")) if "width" in w else ""))
PY
)"
chmod +x "$APP" 2>/dev/null
systemctl --user stop "$UNIT" 2>/dev/null
systemctl --user reset-failed "$UNIT" 2>/dev/null
pkill -f "^$APP" 2>/dev/null
sleep 0.5
[ -n "$STATE" ] && rm -f "$STATE"
for n in "${UNSET[@]}"; do systemctl --user unset-environment "$n" 2>/dev/null; done
extra=()
[ -n "$CWD" ] && extra+=(-p "WorkingDirectory=$CWD")
systemd-run --user --unit="$UNIT" --collect -E DISPLAY="$DISPLAY" -E XAUTHORITY="${XAUTHORITY:-}" "${ENVS[@]}" "${extra[@]}" "$APP" "${ARGS[@]}" >/dev/null 2>&1
pid=""
wid=""
for _ in $(seq $((TIMEOUT * 2))); do
    pid=$(systemctl --user show -p MainPID --value "$UNIT" 2>/dev/null)
    [ "$pid" = "0" ] && pid=""
    if [ -n "$TITLE" ]; then
        wid=$(xdotool search --onlyvisible --name "$TITLE" 2>/dev/null | tail -1)
    elif [ -n "$pid" ]; then
        wid=$(xdotool search --onlyvisible --pid "$pid" 2>/dev/null | tail -1)
    fi
    if [ -n "$wid" ] && { [ -z "$STATE" ] || [ -s "$STATE" ]; }; then break; fi
    if ! systemctl --user is-active -q "$UNIT"; then break; fi
    sleep 0.5
done
if [ -z "$wid" ]; then
    echo "{\"started\": false, \"pid\": \"${pid}\", \"unit\": \"$UNIT\"}"
    exit 0
fi
xdotool windowactivate --sync "$wid" 2>/dev/null
if [ -n "$MAXIMIZE" ]; then
    xdotool windowsize "$wid" 100% 100% 2>/dev/null; xdotool windowmove "$wid" 0 0 2>/dev/null
elif [ -n "$GEOMETRY" ]; then
    set -- $GEOMETRY
    xdotool windowmove "$wid" "$1" "$2" 2>/dev/null; xdotool windowsize "$wid" "$3" "$4" 2>/dev/null
fi
sleep 1.5
title=$(xdotool getwindowname "$wid" 2>/dev/null | python3 -c 'import json,sys; print(json.dumps(sys.stdin.read().strip()))')
echo "{\"started\": true, \"pid\": \"${pid}\", \"window\": \"$wid\", \"title\": $title}"
