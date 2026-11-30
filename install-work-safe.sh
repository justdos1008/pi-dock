#!/bin/bash
# Work-safe install (called by install.sh, or run directly: bash install-work-safe.sh user@pi-address)
#
# Apps only. This Mac connects out to the Pi, and only while it's on the network it's on
# right now (recognised by that network's router). It never listens on a port and never
# reads or controls a browser.
set -e
cd "$(dirname "$0")"
ROOT="$(pwd)"
PI="${1:?Usage: bash install-work-safe.sh user@pi-address}"
PY="${2:-$(python3 -c 'import sys; print(sys.executable)')}"
PI_HOST="${PI#*@}"
LABEL="com.pidock.helper"
PLIST="$HOME/Library/LaunchAgents/$LABEL.plist"
LOG="$HOME/Library/Logs/pi-dock.log"
CONFIG="$HOME/Library/Application Support/pi-dock/config.json"

say() { printf "\n\033[1m%s\033[0m\n" "$1"; }

say "1/4  Checking this Mac"
CHECK="$("$PY" mac/dock_outbound.py --check)"
GATEWAY="$(printf '%s' "$CHECK" | "$PY" -c 'import json,sys; print(json.load(sys.stdin)["gateway"] or "")')"
APPS="$(printf '%s' "$CHECK" | "$PY" -c 'import json,sys; print(len(json.load(sys.stdin)["apps"]))')"
if [ -z "$GATEWAY" ]; then
  echo "Couldn't identify your home network. Turn off any VPN, connect to your home Wi-Fi, and run this again."
  exit 1
fi
if [ "$APPS" = "0" ]; then
  echo "Couldn't list your open apps with lsappinfo. Send this output to whoever set this up:"
  lsappinfo list | head -20
  exit 1
fi
echo "Home network router: $GATEWAY"
echo "Open apps found: $APPS"
read -r -p "Is this Mac on your home network right now? [y/N]: " HOME_OK
case "$HOME_OK" in y|Y|yes|YES) ;; *) echo "Run this again from your home network."; exit 1 ;; esac

say "2/4  Saving settings"
mkdir -p "$(dirname "$CONFIG")"
NAME="$(scutil --get ComputerName 2>/dev/null || hostname)"
GATEWAY="$GATEWAY" PI_HOST="$PI_HOST" NAME="$NAME" "$PY" - <<'PYEOF'
import json, os, secrets
p = os.path.expanduser("~/Library/Application Support/pi-dock/config.json")
try:
    c = json.load(open(p))
except Exception:
    c = {}
c.update({
    "mode": "work-safe",
    "name": os.environ["NAME"],
    "hub_id": c.get("hub_id") or secrets.token_hex(6),
    "hub_token": c.get("hub_token") or secrets.token_urlsafe(24),
    "pi_url": "http://%s:8766" % os.environ["PI_HOST"],
    "home_gateway": os.environ["GATEWAY"],
})
c.setdefault("hidden_apps", [])
json.dump(c, open(p, "w"), indent=2)
os.chmod(p, 0o600)
PYEOF
echo "Saved to $CONFIG"

say "3/4  Setting up the Pi"
echo "Copying the dock to the Pi (enter your Pi password if asked)..."
COPYFILE_DISABLE=1 tar -C pi --exclude 'www/config.js' -cf - . | ssh "$PI" 'mkdir -p ~/pi-dock && tar -C ~/pi-dock -xf - && find ~/pi-dock -name "._*" -delete'
"$PY" - <<'PYEOF' | ssh "$PI" 'python3 ~/pi-dock/merge-config.py'
import json, os
c = json.load(open(os.path.expanduser("~/Library/Application Support/pi-dock/config.json")))
print(json.dumps({"name": c["name"], "token": c["hub_id"], "urls": [],
                  "hub": {"id": c["hub_id"], "token": c["hub_token"]}}))
PYEOF
if ssh "$PI" 'test -f ~/.config/autostart/pi-dock.desktop'; then
  bash "$ROOT/update-pi.sh" "$PI"
else
  echo "Running first-time Pi setup (enter your Pi password again if asked)..."
  ssh -t "$PI" 'bash ~/pi-dock/setup-pi.sh'
  echo "Restart the Pi when this finishes:   ssh -t $PI 'sudo reboot'"
fi

say "4/4  Starting the Mac helper"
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
    <string>$ROOT/mac/dock_outbound.py</string>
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

HUB_ID="$("$PY" -c 'import json,os; print(json.load(open(os.path.expanduser("~/Library/Application Support/pi-dock/config.json")))["hub_id"])')"
for i in $(seq 1 15); do
  if ssh "$PI" "curl -fs http://127.0.0.1:8080/mac/$HUB_ID/api/ping" >/dev/null 2>&1; then
    say "Done"
    echo "$NAME is connected to the dock (apps only). Nothing on this Mac listens on a port."
    exit 0
  fi
  sleep 1
done
echo "The helper started but hasn't reached the Pi yet. Last lines of $LOG:"
tail -n 15 "$LOG" || true
