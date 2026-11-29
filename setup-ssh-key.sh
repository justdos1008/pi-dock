#!/bin/bash
# Optional one-time setup: lets this Mac log in to the Pi without typing the Pi password.
# Run on the Mac:  bash setup-ssh-key.sh            (uses the Pi you chose in install.sh)
#              or:  bash setup-ssh-key.sh user@address
set -e
cd "$(dirname "$0")"
PI="${1:-$(cat .pi-target 2>/dev/null || true)}"
if [ -z "$PI" ] || [ "${PI#*@}" = "$PI" ]; then
  echo "Which Pi? Run install.sh first, or pass it: bash setup-ssh-key.sh user@address"
  exit 1
fi
PI_USER="${PI%@*}"
PI_HOST="${PI#*@}"
KEY="$HOME/.ssh/id_ed25519"

mkdir -p "$HOME/.ssh" && chmod 700 "$HOME/.ssh"

if [ ! -f "$KEY" ]; then
  echo "Creating a login key for this Mac."
  echo "When asked for a passphrase, you can press Enter twice to skip it,"
  echo "or set one and macOS will remember it in your Keychain."
  ssh-keygen -t ed25519 -f "$KEY" -C "$(whoami)@$(scutil --get LocalHostName 2>/dev/null || hostname) pi-dock"
else
  echo "Using the login key this Mac already has: $KEY"
fi

# Remember the key (and its passphrase, if any) in the macOS Keychain
ssh-add --apple-use-keychain "$KEY" 2>/dev/null || true

# A short name for the Pi, so "ssh dockpi" also works
CFG="$HOME/.ssh/config"
if ! grep -q "^Host dockpi" "$CFG" 2>/dev/null; then
  cat >> "$CFG" <<CONF

# Raspberry Pi dock
Host dockpi $PI_HOST
  HostName $PI_HOST
  User $PI_USER
  IdentityFile $KEY
  AddKeysToAgent yes
  UseKeychain yes
CONF
  chmod 600 "$CFG"
fi

echo
echo "Sending the key to the Pi. Enter your Pi password one last time:"
ssh-copy-id -i "$KEY.pub" "$PI"

echo
echo "Testing..."
if ssh -o BatchMode=yes "$PI" 'echo "Success: logged in to $(hostname) without a password."'; then
  echo "From now on, update-pi.sh and ssh dockpi won't ask for the Pi password."
else
  echo "The key didn't work yet. Check that the Pi allows SSH key logins."
fi
