#!/bin/bash
# One-time Pi setup (run by install.sh): start the dock when the desktop loads,
# install the screen power tool, and keep the screen from blanking on its own.
set -e
DIR="$HOME/pi-dock"
chmod +x "$DIR/kiosk.sh"

# Autostart through the desktop's standard autostart folder
mkdir -p "$HOME/.config/autostart"
cat > "$HOME/.config/autostart/pi-dock.desktop" <<EOF
[Desktop Entry]
Type=Application
Name=Pi Dock
Exec=/bin/bash $DIR/kiosk.sh
X-GNOME-Autostart-enabled=true
EOF

# Some labwc desktops don't run that folder, so add a labwc autostart line too.
# kiosk.sh only allows one copy, so running from both places is harmless.
SYS_AUTOSTART=/etc/xdg/labwc/autostart
USR_AUTOSTART="$HOME/.config/labwc/autostart"
if [ -f "$SYS_AUTOSTART" ] && ! grep -q "pi-dock" "$USR_AUTOSTART" 2>/dev/null; then
  mkdir -p "$(dirname "$USR_AUTOSTART")"
  # A user autostart file replaces the system one, so start from a copy of it
  [ -f "$USR_AUTOSTART" ] || cp "$SYS_AUTOSTART" "$USR_AUTOSTART"
  echo "/bin/bash $DIR/kiosk.sh &" >> "$USR_AUTOSTART"
fi

# Tool the dock uses to switch the screen off while the Mac is asleep
if ! command -v wlopm >/dev/null 2>&1; then
  sudo apt-get install -y wlopm || echo "Could not install wlopm; the screen will just stay on."
fi

# Let the dock's "Shut down Pi" / "Restart Pi" work without a password.
# Limited to exactly these two commands; checked with visudo before it's installed.
RULE=/etc/sudoers.d/pi-dock
if [ ! -f "$RULE" ]; then
  echo "$(whoami) ALL=(root) NOPASSWD: /usr/bin/systemctl poweroff, /usr/bin/systemctl reboot" | sudo tee "$RULE.tmp" >/dev/null
  if sudo visudo -cf "$RULE.tmp" >/dev/null; then
    sudo chmod 440 "$RULE.tmp" && sudo mv "$RULE.tmp" "$RULE"
  else
    sudo rm -f "$RULE.tmp"
  fi
fi

# Keep the screen from going blank (the dock switches it off itself when the Mac sleeps)
if command -v raspi-config >/dev/null 2>&1; then
  sudo raspi-config nonint do_blanking 1 || true
fi

echo
echo "Pi Dock is set up. Restart the Pi to start it:  sudo reboot"
