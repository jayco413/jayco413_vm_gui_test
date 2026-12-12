#!/bin/bash
# Runs in the Ubuntu test VM as the signed-in desktop user: unlocks the desktop session and stops GNOME from
# blanking or locking it, so GUI tests can drive real input (a locked screen swallows all input). No sudo: a user may
# unlock their own session (logind/polkit).
. "$(dirname "$0")/desktop-env.sh"
gsettings set org.gnome.desktop.screensaver lock-enabled false 2>/dev/null
gsettings set org.gnome.desktop.screensaver ubuntu-lock-on-suspend false 2>/dev/null
gsettings set org.gnome.desktop.session idle-delay 0 2>/dev/null
gsettings set org.gnome.settings-daemon.plugins.power idle-dim false 2>/dev/null
for s in $(loginctl list-sessions --no-legend | awk -v u="$(id -un)" '$3==u{print $1}'); do
    loginctl unlock-session "$s" 2>/dev/null || echo "could not unlock session $s"
done
xset s off -dpms 2>/dev/null
xset s reset 2>/dev/null
echo "desktop: display=${DISPLAY:-none} lock-enabled=$(gsettings get org.gnome.desktop.screensaver lock-enabled 2>/dev/null)"
