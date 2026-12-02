#!/bin/bash
# Sends the latest dock files to the Pi and restarts the dock there.
# Run on a Mac:  bash update-pi.sh            (uses the Pi you chose in install.sh)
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
COPYFILE_DISABLE=1 tar -C pi --exclude 'www/config.js' -cf - . | ssh "$PI" 'mkdir -p ~/pi-dock && tar -C ~/pi-dock -xf - && bash ~/pi-dock/restart-dock.sh'
