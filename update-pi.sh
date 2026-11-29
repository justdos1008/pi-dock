#!/bin/bash
# Sends the latest dock files to the Pi and restarts the dock there.
# Run on the Mac:  bash update-pi.sh            (uses the Pi you chose in install.sh)
#              or:  bash update-pi.sh user@address
set -e
cd "$(dirname "$0")"
PI="${1:-$(cat .pi-target 2>/dev/null || true)}"
if [ -z "$PI" ]; then
  echo "Which Pi? Run install.sh first, or pass it: bash update-pi.sh user@address"
  exit 1
fi
echo "Updating the dock on $PI (enter your Pi password if asked)..."
# config.js stays as it is on the Pi: it lists every Mac the dock controls
COPYFILE_DISABLE=1 tar -C pi --exclude 'www/config.js' -cf - . | ssh "$PI" '
  set -e
  mkdir -p ~/pi-dock && tar -C ~/pi-dock -xf -
  find ~/pi-dock -name "._*" -delete
  chmod +x ~/pi-dock/kiosk.sh
  echo "Page version on the Pi: $(grep -o ">v[0-9.]*<" ~/pi-dock/www/index.html | tr -d "<>")"
  if command -v wlopm >/dev/null; then echo "Screen power control: ready"; else echo "Screen power control: wlopm missing (see README)"; fi
  # [m] / [.] / [e] keep pkill from matching this command itself
  pkill -f "pi-dock-chromiu[m]" || true
  pkill -f "http[.]server 8080" || true
  # Stop the old kiosk script by its saved process ID. (Matching it by name would also
  # match this very command, which mentions kiosk.sh, and stop the update half way.)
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
'
