#!/bin/bash
# Restarts the dock on the Pi. Used by update-pi.sh (Mac) and windows/install.ps1 (PC).
find ~/pi-dock -name "._*" -delete 2>/dev/null
chmod +x ~/pi-dock/kiosk.sh
echo "Page version on the Pi: $(grep -o ">v[0-9.]*<" ~/pi-dock/www/index.html | tr -d "<>")"
if command -v wlopm >/dev/null; then echo "Screen power control: ready"; else echo "Screen power control: wlopm missing (see README)"; fi
# [m] / [.] / [e] keep pkill from matching the ssh command that started this script
pkill -f "pi-dock-chromiu[m]" || true
pkill -f "http[.]server 8080" || true
# Stop the old kiosk script by its saved process ID
[ -f /tmp/pi-dock-kiosk.pid ] && kill "$(cat /tmp/pi-dock-kiosk.pid)" 2>/dev/null || true
pkill -f "pi-dock/serv[e].py" || true
# Wait for the old dock to close completely, then force it if needed
for i in $(seq 1 10); do pgrep -f "pi-dock-chromiu[m]" >/dev/null || break; sleep 1; done
pkill -9 -f "pi-dock-chromiu[m]" || true
sleep 1
rm -f ~/pi-dock/kiosk.log
(XDG_RUNTIME_DIR=/run/user/$(id -u) WAYLAND_DISPLAY=wayland-0 nohup ~/pi-dock/kiosk.sh >/dev/null 2>&1 &)
sleep 10
if pgrep -f "pi-dock-chromiu[m]" >/dev/null; then echo "Dock restarted."; else echo "Dock did not start."; tail -n 15 ~/pi-dock/kiosk.log 2>/dev/null || echo "(no log)"; fi
