# Source this in the Ubuntu test VM (over SSH): exports the signed-in desktop session's DISPLAY, XAUTHORITY,
# WAYLAND_DISPLAY and DBUS_SESSION_BUS_ADDRESS, so xdotool, import and gsettings reach the real desktop.
eval "$(systemctl --user show-environment 2>/dev/null | grep -E '^(DISPLAY|XAUTHORITY|WAYLAND_DISPLAY|DBUS_SESSION_BUS_ADDRESS)=' | sed 's/^/export /')"
if [ -z "${DISPLAY:-}" ]; then
    export DISPLAY=:0
    for f in "/run/user/$(id -u)/gdm/Xauthority" "$HOME/.Xauthority"; do [ -f "$f" ] && export XAUTHORITY="$f" && break; done
fi
