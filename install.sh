#!/bin/bash
# Pi Dock installer. Run on each Mac you want the dock to control:  bash install.sh
#   1. Asks which mode this Mac should use:
#        full       apps + browser tabs; the Pi connects to the Mac (port 8765)
#        work-safe  apps only; the Mac connects out to the Pi, only on your home network,
#                   and never listens on a port or controls a browser
#   2. Copies the dock to the Pi and adds this Mac to it
#   3. Starts the Mac helper now and at every login
set -e
cd "$(dirname "$0")"
ROOT="$(pwd)"
LABEL="com.pidock.helper"
PLIST="$HOME/Library/LaunchAgents/$LABEL.plist"
LOG="$HOME/Library/Logs/pi-dock.log"

say() { printf "\n\033[1m%s\033[0m\n" "$1"; }

say "1/3  Checking Python"
if ! python3 -c 'import sys; assert sys.version_info >= (3, 7)' 2>/dev/null; then
  echo "Python 3.7 or newer isn't ready on this Mac."
  echo "Run:  xcode-select --install   (or install Python from python.org), then run this again."
  exit 1
fi
PY="$(python3 -c 'import sys; print(sys.executable)')"
echo "Using $PY"

say "Mode"
echo "  1) Full       apps + browser tabs. The Pi connects to this Mac. For personal Macs."
echo "  2) Work-safe  apps only. This Mac connects out to the Pi, only on your home network."
echo "                No open port, no browser access. For work or managed Macs."
MODE_DEFAULT="$(python3 -c 'import json,os
try: print("2" if json.load(open(os.path.expanduser("~/Library/Application Support/pi-dock/config.json"))).get("mode")=="work-safe" else "1")
except Exception: print("1")')"
read -r -p "Choose 1 or 2 [$MODE_DEFAULT]: " MODE
MODE="${MODE:-$MODE_DEFAULT}"

PI_DEFAULT="$(cat .pi-target 2>/dev/null || echo "pi@raspberrypi.local")"
read -r -p "Pi login, as user@address [$PI_DEFAULT]: " PI
PI="${PI:-$PI_DEFAULT}"
echo "$PI" > .pi-target

if [ "$MODE" = "2" ]; then
  exec bash "$ROOT/install-work-safe.sh" "$PI" "$PY"
fi

say "2/3  Starting the Mac helper"
CFG="$(python3 mac/dock_helper.py --print-config)"
python3 - <<'PYEOF'
import json, os
p = os.path.expanduser("~/Library/Application Support/pi-dock/config.json")
c = json.load(open(p)); c["mode"] = "full"; json.dump(c, open(p, "w"), indent=2)
PYEOF
field() { printf '%s' "$CFG" | python3 -c "import json,sys; v=json.load(sys.stdin)[\"$1\"]; print(v if v is not None else '')"; }
TOKEN="$(field token)"; PORT="$(field port)"; NAME="$(field name)"; LHN="$(field localHostName)"
IP="$(ipconfig getifaddr en0 2>/dev/null || ipconfig getifaddr en1 2>/dev/null || true)"

mkdir -p "$HOME/Library/LaunchAgents" "$(dirname "$LOG")"
cat > "$PLIST" <<EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>Label</key><string>$LABEL</string>
  <key>ProgramArguments</key>
  <array>
    <string>$PY</string>
    <string>$ROOT/mac/dock_helper.py</string>
  </array>
  <key>RunAtLoad</key><true/>
  <key>KeepAlive</key><true/>
  <key>StandardOutPath</key><string>$LOG</string>
  <key>StandardErrorPath</key><string>$LOG</string>
</dict>
</plist>
EOF
launchctl bootout "gui/$(id -u)/$LABEL" 2>/dev/null || true
launchctl bootstrap "gui/$(id -u)" "$PLIST"

for i in $(seq 1 10); do
  curl -fs "http://127.0.0.1:$PORT/api/ping?t=$TOKEN" >/dev/null && break
  sleep 1
done
if ! curl -fs "http://127.0.0.1:$PORT/api/ping?t=$TOKEN" >/dev/null; then
  echo "The helper didn't start. Last lines of $LOG:"
  tail -n 20 "$LOG" || true
  exit 1
fi
echo "Helper is running on port $PORT."
echo "If macOS asks whether python3 may accept incoming connections, click Allow."

say "3/3  Setting up the Pi"

echo "Copying the dock to the Pi (enter your Pi password if asked)..."
COPYFILE_DISABLE=1 tar -C pi --exclude 'www/config.js' -cf - . | ssh "$PI" 'mkdir -p ~/pi-dock && tar -C ~/pi-dock -xf - && find ~/pi-dock -name "._*" -delete'

echo "Adding $NAME to the dock..."
NAME="$NAME" TOKEN="$TOKEN" PORT="$PORT" LHN="$LHN" IP="$IP" python3 - <<'PYEOF' | ssh "$PI" 'python3 ~/pi-dock/merge-config.py'
import json, os
# Addresses the Pi tries, in order: the Mac's Bonjour name first, then its current IP
urls = [f"http://{h}:{os.environ['PORT']}" for h in (os.environ["LHN"], os.environ["IP"]) if h]
print(json.dumps({"name": os.environ["NAME"], "token": os.environ["TOKEN"], "urls": urls}))
PYEOF

if ssh "$PI" 'test -f ~/.config/autostart/pi-dock.desktop'; then
  echo "The Pi is already set up. Restarting the dock..."
  bash "$ROOT/update-pi.sh" "$PI"
else
  echo "Running first-time Pi setup (enter your Pi password again if asked)..."
  ssh -t "$PI" 'bash ~/pi-dock/setup-pi.sh'
  say "Done"
  echo "Restart the Pi to start the dock:   ssh -t $PI 'sudo reboot'"
fi
echo "The first time the dock reads your browser tabs, the Mac asks to let python3 control the browser. Click OK."
