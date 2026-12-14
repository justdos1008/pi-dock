#!/bin/bash
# Starts the dock on the Pi: a tiny local web server for the page, plus Chromium in full-screen kiosk mode.
DIR="$(cd "$(dirname "$0")" && pwd)"
PROFILE="$HOME/.config/pi-dock-chromium"

# Only one copy at a time (waits up to 15s in case an old copy is still closing)
exec 9>/tmp/pi-dock.lock
flock -w 15 9 || exit 0
echo $$ > /tmp/pi-dock-kiosk.pid

# Serve the dock page on this Pi only (not reachable from the network).
# Stop any older copy first. The [.] / [e] stop pkill from matching this script itself.
pkill -f "http[.]server 8080" 2>/dev/null
pkill -f "pi-dock/serv[e].py" 2>/dev/null
# If the server ever stops, start it again within a couple of seconds.
# (9>&- so the server doesn't hold the lock after Chromium closes)
(
  while true; do
    python3 "$DIR/serve.py" "$DIR/www" >>"$DIR/serve.log" 2>&1
    echo "$(date '+%F %T') page server stopped (exit $?), restarting" >>"$DIR/serve.log"
    sleep 2
  done
) 9>&- &
WATCHDOG=$!
# Stop the watchdog loop too when Chromium exits
trap 'kill $WATCHDOG 2>/dev/null; pkill -f "$DIR/serve.py"' EXIT
sleep 2

# Stop Chromium from showing a "restore pages?" bubble after a power cut
PREF="$PROFILE/Default/Preferences"
if [ -f "$PREF" ]; then
  sed -i 's/"exited_cleanly":false/"exited_cleanly":true/; s/"exit_type":"[^"]*"/"exit_type":"Normal"/' "$PREF"
fi

# Page watchdog: the dock page checks in every 10 seconds. If it goes quiet for 60 seconds
# (a white or frozen page, for example after Chromium's network service crashes), restart the dock.
rm -f /tmp/pi-dock-alive
(
  sleep 90  # give the first start time to load
  while sleep 15; do
    last=$(cat /tmp/pi-dock-alive 2>/dev/null || echo 0)
    # While the screen is off (computer asleep) leave it alone; a restart would switch the screen on
    if command -v wlopm >/dev/null && wlopm 2>/dev/null | grep -q " off"; then continue; fi
    if [ "$(( $(date +%s) - ${last%.*} ))" -gt 60 ]; then
      echo "$(date '+%F %T') dock page stopped responding, restarting the dock" >>"$DIR/serve.log"
      setsid nohup bash "$DIR/restart-dock.sh" >/dev/null 2>&1 &
      exit 0
    fi
  done
) 9>&- &
PAGEDOG=$!
trap 'kill $WATCHDOG $PAGEDOG 2>/dev/null; pkill -f "$DIR/serve.py"' EXIT

BROWSER="$(command -v chromium || command -v chromium-browser)"
# --disable-gpu: Chromium's GPU process crashes on some Pi 4 setups and the window never shows
"$BROWSER" \
  --user-data-dir="$PROFILE" \
  --kiosk \
  --ozone-platform=wayland \
  --disable-gpu \
  --disable-background-timer-throttling \
  --disable-renderer-backgrounding \
  --disable-backgrounding-occluded-windows \
  --noerrdialogs \
  --disable-infobars \
  --disable-session-crashed-bubble \
  --password-store=basic \
  --overscroll-history-navigation=0 \
  --disable-pinch \
  --check-for-update-interval=31536000 \
  --disable-features=Translate,PushMessaging \
  --disable-background-networking \
  "http://localhost:8080/" >"$DIR/kiosk.log" 2>&1
