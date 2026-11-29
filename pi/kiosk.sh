#!/bin/bash
# Starts the dock on the Pi: a tiny local web server for the page, plus Chromium in full-screen kiosk mode.
DIR="$(cd "$(dirname "$0")" && pwd)"
PROFILE="$HOME/.config/pi-dock-chromium"

# Only one copy at a time (waits up to 15s in case an old copy is still closing)
exec 9>/tmp/pi-dock.lock
flock -w 15 9 || exit 0

# Serve the dock page on this Pi only (not reachable from the network).
# Stop any older copy first. The [.] / [e] stop pkill from matching this script itself.
pkill -f "http[.]server 8080" 2>/dev/null
pkill -f "pi-dock/serv[e].py" 2>/dev/null
# (9>&- so the server doesn't hold the lock after Chromium closes)
python3 "$DIR/serve.py" "$DIR/www" >/dev/null 2>&1 9>&- &
sleep 2

# Stop Chromium from showing a "restore pages?" bubble after a power cut
PREF="$PROFILE/Default/Preferences"
if [ -f "$PREF" ]; then
  sed -i 's/"exited_cleanly":false/"exited_cleanly":true/; s/"exit_type":"[^"]*"/"exit_type":"Normal"/' "$PREF"
fi

BROWSER="$(command -v chromium || command -v chromium-browser)"
# --disable-gpu: Chromium's GPU process crashes on some Pi 4 setups and the window never shows
exec "$BROWSER" \
  --user-data-dir="$PROFILE" \
  --kiosk \
  --ozone-platform=wayland \
  --disable-gpu \
  --noerrdialogs \
  --disable-infobars \
  --disable-session-crashed-bubble \
  --password-store=basic \
  --overscroll-history-navigation=0 \
  --disable-pinch \
  --check-for-update-interval=31536000 \
  --disable-features=Translate \
  "http://localhost:8080/" >"$DIR/kiosk.log" 2>&1
