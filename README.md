# Pi Dock

A Raspberry Pi touchscreen that works as a second dock for your Mac. Tap any open app or browser tab on the Pi and it jumps to the front on your Mac, without hunting for it with the mouse.

![The dock on a Pi touchscreen](docs/screenshot.png)

## What it does

- **Tap** an open app or browser tab to bring it to the front on the Mac.
- **Hold** an app to open, hide or quit it.
- **Hold** a tab to reload, duplicate, copy its address, open a new tab, or close it, other tabs, or tabs to the right. Closing several tabs or quitting an app asks for a second tap.
- **Drag** to scroll through apps and tabs.
- Shows tabs from **Opera** and **Google Chrome** (including Beta, Dev and Canary), grouped by browser and window.
- **Screen power:** the Pi's screen switches off about 20 seconds after the Mac sleeps, closes or shuts down, and comes back on when the Mac wakes. Touching the dark screen wakes it for 30 seconds.
- **More than one Mac:** install on each Mac and switch between them from the top of the dock.
- **Pi options:** tap the power button to shut down or restart the Pi safely, without a keyboard.

## Two modes

`install.sh` asks which mode each Mac should use:

| | Full | Work-safe |
| --- | --- | --- |
| Shows | Apps and browser tabs | Apps only |
| Connection | The Pi connects to the Mac (port 8765) | The Mac connects out to the Pi, only on your home network. Nothing listens on the Mac. |
| macOS permissions | Automation for Opera/Chrome | Local Network only |
| Good for | Personal Macs | Work or managed Macs |

Both modes can share one Pi. See [SECURITY.md](SECURITY.md) for exactly what each one does.

## How it works

```
 Raspberry Pi (touchscreen)                         Mac
 ┌─────────────────────────────┐   your network   ┌──────────────────────────────┐
 │ Chromium, full screen       │ ───────────────▶ │ dock_helper.py (port 8765)   │
 │   shows pi/www/index.html   │  HTTP + token    │   reads apps and tabs        │
 │ serve.py (127.0.0.1 only)   │ ◀─────────────── │   switches when you tap      │
 └─────────────────────────────┘                  └──────────────────────────────┘
```

- **On the Mac,** a small Python helper (standard library only) runs at login. It uses macOS's built-in `osascript` to list open apps and browser tabs and to switch between them, and `open -b` to bring apps forward.
- **On the Pi,** Chromium runs in kiosk mode and shows the dock page. It asks the Mac for the current apps and tabs every second.
- Every request carries a secret token that `install.sh` creates on each Mac.

Security details for IT reviewers are in [SECURITY.md](SECURITY.md).

## Requirements

**Mac**
- macOS with Python 3.7 or newer (`xcode-select --install`, or the python.org installer)
- Opera and/or Google Chrome (Beta, Dev and Canary also work) for tabs
- On the same network as the Pi

**Raspberry Pi**
- Tested on a Raspberry Pi 4 with Raspberry Pi OS (64-bit, desktop), Debian 13 "trixie", labwc desktop
- A touchscreen (HDMI touchscreens that report touches as a mouse work too)
- A proper 5V 3A USB-C power supply. A Pi 4 plus a screen on a weak supply causes low-voltage warnings and freezes.
- Booting from a USB 3 drive or a good A1/A2 microSD card

## Setup

### 1. Prepare the Pi

Flash **Raspberry Pi OS (64-bit)** with Raspberry Pi Imager. In the customisation step:

- Set a hostname (for example `dockpi`), a username and a password
- Enter your Wi-Fi, the **same network your Mac uses**
- Turn on **SSH** with password login

Boot the Pi and wait for the desktop.

### 2. Install on the Mac

```bash
git clone https://github.com/justdos1008/pi-dock.git ~/Projects/pi-dock
cd ~/Projects/pi-dock
bash install.sh
```

The installer:
1. Starts the Mac helper and sets it to start at every login
2. Asks for the Pi's login as `user@address` (for example `pi@dockpi.local` or `pi@192.168.1.50`)
3. Copies the dock to the Pi, adds this Mac to it, and runs the one-time Pi setup

Then restart the Pi:

```bash
ssh -t user@address 'sudo reboot'
```

The dock opens full screen after boot. The first time it reads your tabs, macOS asks to let **python3 control** your browser. Click **OK**.

### 3. Optional: stop typing the Pi password

```bash
bash setup-ssh-key.sh
```

This creates a login key for your Mac (if it doesn't have one), sends it to the Pi, and adds `ssh dockpi` as a shortcut.

### Adding a Windows PC

Works the same as a full-mode Mac: apps and Opera/Chrome tabs, with every tap and hold action. Apps come from Windows itself, and tabs come from a small Pi Dock browser extension that only talks to the helper on the same PC.

1. Install Python 3 from python.org if you don't have it (tick "Add python.exe to PATH").
2. Get the repo: `git clone https://github.com/justdos1008/pi-dock.git`, or on GitHub click **Code > Download ZIP** and unzip it.
3. In PowerShell, from the repo folder:
   ```powershell
   powershell -ExecutionPolicy Bypass -File windows\install.ps1
   ```
   It asks for a name for the PC on the dock and the Pi's login (`user@address`), then sets up the helper and the Pi. If Windows asks whether Python may use the network, allow it on **Private networks**.
4. Add the extension to each browser, once: open `opera://extensions` or `chrome://extensions`, turn on **Developer mode**, click **Load unpacked**, and choose the repo's `windows\extension` folder.

On Windows, **Hide** is called **Minimize**. The PC's network must be set to **Private** in Windows settings, or Windows blocks the Pi from reaching it.

To update the PC later, run this from the pi-dock folder. It downloads the latest version from GitHub, keeps your settings, and restarts the helper:

```
powershell -ExecutionPolicy Bypass -File windows\update.ps1
```

PC logs: `%APPDATA%\pi-dock\pi-dock.log`. To stop the helper starting at sign-in, delete the "Pi Dock" shortcut from `shell:startup`.

### Adding another Mac

Clone the repo and run `bash install.sh` on the other Mac, pointing it at the same Pi. For a work-safe Mac, run it while that Mac is on your home network, with any VPN off. It adds itself to the dock without removing the first Mac, and a switcher appears at the top of the dock.

## Pi options

Tap the **power button** (⏻) in the top-right corner, or hold the clock:

- **Shut down Pi:** do this before unplugging. Pulling the power while the Pi is running can damage its drive. Unplug once the screen goes dark and the green light on the board stops blinking.
- **Restart Pi**
- **Reload dock**

Shut down and restart ask for a second tap. They normally work without a password. If the dock says it couldn't shut down, run the Pi setup again to add the permission it needs: `ssh -t user@address 'bash ~/pi-dock/setup-pi.sh'`

From the Mac, `ssh -t user@address 'sudo shutdown now'` does the same thing.

## Updating

```bash
cd ~/Projects/pi-dock
git pull
launchctl kickstart -k gui/$(id -u)/com.pidock.helper   # restart the Mac helper
bash update-pi.sh                                       # send the new dock page to the Pi
```

## Settings

The Mac helper's settings live in `~/Library/Application Support/pi-dock/config.json`:

| Setting | What it does |
| --- | --- |
| `hidden_apps` | App names to leave off the dock, for example `["Finder"]` |
| `allowed_clients` | Optional list of IP addresses allowed to use the helper, for example `["192.168.1.50"]` for just the Pi. Empty means any device with the token. |
| `port` | Port the helper listens on (default 8765) |
| `token` | The shared secret. Delete this line and re-run `install.sh` to make a new one. |

Restart the helper after changing them: `launchctl kickstart -k gui/$(id -u)/com.pidock.helper`

## Troubleshooting

**The dock says it can't reach the Mac**
- Check that the Mac and the Pi are on the **same network**. Some homes have two routers or a mesh/extender that hands out the same kind of addresses (for example `192.168.0.x`) on two separate networks, and devices on one can't see the other.
- Guest Wi-Fi networks usually block devices from talking to each other.
- On the Mac, check the helper is running: `curl -s "http://127.0.0.1:8765/api/ping?t=$(python3 -c 'import json,os;print(json.load(open(os.path.expanduser("~/Library/Application Support/pi-dock/config.json")))["token"])')"`

**No tabs show up**
- Allow python3 to control your browser: **System Settings > Privacy & Security > Automation**.

**The dock doesn't appear on the Pi**
- Run `bash update-pi.sh`. It restarts the dock and prints the error log if it fails to start.
- The Pi's log is at `~/pi-dock/kiosk.log`.

**The screen never switches off**
- `update-pi.sh` reports `Screen power control: wlopm missing`. Install it: `ssh -t user@address 'sudo apt-get install -y wlopm'`

**Logs**
- Mac: `~/Library/Logs/pi-dock.log`
- Pi: `~/pi-dock/kiosk.log`

## Uninstall

**Mac**
```bash
launchctl bootout gui/$(id -u)/com.pidock.helper
rm ~/Library/LaunchAgents/com.pidock.helper.plist
rm -r ~/Library/Application\ Support/pi-dock ~/Library/Caches/pi-dock ~/Library/Logs/pi-dock.log
```
Then remove python3 from **System Settings > Privacy & Security > Automation** if you like.

**Pi**
```bash
pkill -f pi-dock-chromium
rm -r ~/pi-dock ~/.config/pi-dock-chromium ~/.config/autostart/pi-dock.desktop
# and delete the pi-dock line from ~/.config/labwc/autostart
```

## Project layout

```
install.sh          Mac: asks for a mode, installs the helper, sets up the Pi, adds this Mac
install-work-safe.sh  Mac: the work-safe part of the installer
windows/
  install.ps1       PC: installs the helper, prepares the extension, adds the PC to the dock
  update.ps1        PC: updates the helper from GitHub and restarts it
  dock_helper_win.py  PC: apps via the Win32 API, tabs via the extension (Python standard library only)
  extension/        Opera/Chrome extension that shares tabs with the helper on 127.0.0.1
update-pi.sh        Mac: sends dock updates to the Pi and restarts the dock
setup-ssh-key.sh    Mac: optional password-free login to the Pi
mac/
  dock_helper.py    Full mode: the helper's web API (Python standard library only)
  dock_outbound.py  Work-safe mode: the whole Mac side, apps only, outbound only
  state.js          Lists open apps and browser tabs (JavaScript for Automation)
  activate_tab.js   Brings a tab to the front
  tab_action.js     Reload, duplicate, close and other tab actions
  app_action.js     Hide or quit an app
  icon.js           Saves app icons as PNGs for the dock
pi/
  kiosk.sh          Starts the page server and Chromium in kiosk mode
  serve.py          Serves the dock page on 127.0.0.1 and switches the screen on/off
  setup-pi.sh       One-time Pi setup (autostart, screen tool)
  restart-dock.sh   Restarts the dock (used by the update scripts)
  merge-config.py   Adds a Mac to the dock's list
  www/index.html    The dock itself
```

## License

[MIT](LICENSE)
