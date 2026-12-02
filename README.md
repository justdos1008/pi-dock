# Pi Dock

A Raspberry Pi touchscreen that works as a second dock for your Mac or Windows PC. Tap any open app or browser tab on the Pi and it jumps to the front on your computer, without hunting for it with the mouse.

![The dock on a Pi touchscreen](docs/screenshot.png)

## What it does

- **Tap** an open app or browser tab to bring it to the front on your computer.
- **Hold** an app to open, hide (minimize on Windows) or quit it.
- **Hold** a tab to reload, duplicate, copy its address, open a new tab, or close it, other tabs, or tabs to the right. Closing several tabs or quitting an app asks for a second tap.
- **Drag** to scroll through apps and tabs.
- Shows tabs from **Opera** and **Google Chrome** (including Beta, Dev and Canary), grouped by browser and window.
- **Screen power:** the Pi's screen switches off about 20 seconds after your computer sleeps, closes or shuts down, and comes back on when it wakes. Touching the dark screen wakes it for 30 seconds.
- **More than one computer:** add Macs and PCs to the same Pi and switch between them from the top of the dock.
- **Pi options:** tap the power button to shut down or restart the Pi safely, without a keyboard.

## Three ways to connect

One Pi can serve any mix of these. Pick one per computer:

| | Mac, full | Mac, work-safe | Windows PC |
| --- | --- | --- | --- |
| Shows | Apps and browser tabs | Apps only | Apps and browser tabs |
| Connection | The Pi connects to the Mac (port 8765) | The Mac connects out to the Pi, only on your home network. Nothing listens on the Mac. | The Pi connects to the PC (port 8765) |
| Permissions | macOS Automation for Opera/Chrome | macOS Local Network only | A browser extension for tabs, and Python allowed on Private networks |
| Installer | `bash install.sh`, choose 1 | `bash install.sh`, choose 2 | `windows\install.ps1` |
| Good for | Personal Macs | Work or managed Macs | Personal Windows PCs |

See [SECURITY.md](SECURITY.md) for exactly what each one does.

## How it works

```
 Raspberry Pi (touchscreen)                          Mac or PC
 ┌─────────────────────────────┐   your network   ┌──────────────────────────────┐
 │ Chromium, full screen       │ ───────────────▶ │ helper (port 8765)           │
 │   shows pi/www/index.html   │  HTTP + token    │   reads apps and tabs        │
 │ serve.py (127.0.0.1 only)   │ ◀─────────────── │   switches when you tap      │
 └─────────────────────────────┘                  └──────────────────────────────┘
```

- **On the Pi,** Chromium runs in kiosk mode and shows the dock page, which asks each computer for its apps and tabs every second.
- **Mac, full mode:** a small Python helper (standard library only) runs at login. It uses macOS's built-in `osascript` to list apps and tabs and switch between them.
- **Mac, work-safe mode:** the arrow is reversed. The Mac's helper connects out to a small hub on the Pi (port 8766) and only sends its list of open apps, using macOS's `lsappinfo`. It only connects while the Mac is on your home network, which it recognises by the router.
- **Windows PC:** a Python helper reads open windows through the Windows API. A small Pi Dock extension in Opera and Chrome shares your tabs with the helper on the same PC only.
- Every request carries a secret token that the installer creates on each computer.

Security details for IT reviewers are in [SECURITY.md](SECURITY.md).

## Requirements

**Mac**
- macOS with Python 3.7 or newer (`xcode-select --install`, or the python.org installer)
- For tabs (full mode): Opera and/or Google Chrome (Beta, Dev and Canary also work)
- On the same network as the Pi

**Windows PC**
- Windows 10 or 11 with Python 3.7 or newer from python.org
- For tabs: Opera (including Opera GX) and/or Google Chrome
- On the same network as the Pi, with that network set to **Private** in Windows

**Raspberry Pi**
- Tested on a Raspberry Pi 4 with Raspberry Pi OS (64-bit, desktop), Debian 13 "trixie", labwc desktop
- A touchscreen (HDMI touchscreens that report touches as a mouse work too)
- A proper 5V 3A USB-C power supply. A Pi 4 plus a screen on a weak supply causes low-voltage warnings and freezes.
- Booting from a USB 3 drive or a good A1/A2 microSD card

## Setup

### 1. Prepare the Pi

Flash **Raspberry Pi OS (64-bit)** with Raspberry Pi Imager. In the customisation step:

- Set a hostname (for example `dockpi`), a username and a password
- Enter your Wi-Fi, the **same network your computer uses**
- Turn on **SSH** with password login

Boot the Pi and wait for the desktop. Then install on your first computer with **2A**, **2B** or **2C**. Each installer also sets up the Pi, so you don't need to log in to it.

### 2A. Mac, full mode (apps and tabs)

```bash
git clone https://github.com/justdos1008/pi-dock.git ~/Projects/pi-dock
cd ~/Projects/pi-dock
bash install.sh
```

Choose **1 (Full)**. The installer:
1. Starts the Mac helper and sets it to start at every login
2. Asks for the Pi's login as `user@address` (for example `pi@dockpi.local` or `pi@192.168.1.50`)
3. Copies the dock to the Pi, adds this Mac to it, and runs the one-time Pi setup

The first time the dock reads your tabs, macOS asks to let **python3 control** your browser. Click **OK**.

### 2B. Mac, work-safe mode (apps only, for work Macs)

For a work or managed Mac, check with your IT team first. [SECURITY.md](SECURITY.md) is written for them.

1. Connect the Mac to your **home network** and turn off any **VPN**.
2. Run:
   ```bash
   git clone https://github.com/justdos1008/pi-dock.git ~/Projects/pi-dock
   cd ~/Projects/pi-dock
   bash install.sh
   ```
3. Choose **2 (Work-safe)**, enter the Pi's login, and confirm you're on your home network. The installer remembers this network by its router, so the Mac only ever connects to the Pi from home.
4. When macOS asks to let Python **find devices on local networks**, click **Allow**. This is the only permission work-safe mode needs. It doesn't ask to control any browser.

The Mac shows up on the dock within a few seconds. Away from home, or on the VPN, it simply stays offline.

### 2C. Windows PC (apps and tabs)

1. Install Python 3 from python.org if you don't have it (tick "Add python.exe to PATH").
2. Get the repo: `git clone https://github.com/justdos1008/pi-dock.git`, or on GitHub click **Code > Download ZIP** and unzip it (for example to `C:\Users\<you>\Projects`).
3. In PowerShell, from the repo folder:
   ```powershell
   powershell -ExecutionPolicy Bypass -File windows\install.ps1
   ```
   It asks for a name for the PC on the dock and the Pi's login (`user@address`), then sets up the helper and the Pi. Enter the Pi password when asked (up to three times). If Windows asks whether Python may use the network, allow it on **Private networks** only.
4. If the installer warns that your network is **Public**, open Settings > Network & internet > Wi-Fi (or Ethernet) > your network, and set **Network profile type** to **Private**. Windows sometimes adds a number to the network's name there, for example "MyWiFi 2". It's the same network.
5. Add the extension to each browser, once: open `opera://extensions` or `chrome://extensions`, turn on **Developer mode**, click **Load unpacked**, and choose the repo's `windows\extension` folder. Your tabs appear on the dock within a few seconds.

On Windows, **Hide** is called **Minimize**. The helper starts by itself at every sign-in.

### 3. Restart the Pi (first install only)

```bash
ssh -t user@address 'sudo reboot'
```

The dock opens full screen after boot. If the Pi was already set up, the installer restarts the dock for you and this step isn't needed.

### 4. Optional: stop typing the Pi password (Mac)

```bash
bash setup-ssh-key.sh
```

This creates a login key for your Mac (if it doesn't have one), sends it to the Pi, and adds `ssh dockpi` as a shortcut.

### Adding more computers

Run the installer for each extra Mac (full or work-safe) or PC, pointing it at the same Pi. Each one adds itself without removing the others, and a switcher appears at the top of the dock. Run a work-safe Mac's installer from your home network, with any VPN off.

## Pi options

Tap the **power button** (⏻) in the top-right corner, or hold the clock:

- **Shut down Pi:** do this before unplugging. Pulling the power while the Pi is running can damage its drive. Unplug once the screen goes dark and the green light on the board stops blinking.
- **Restart Pi**
- **Reload dock**

Shut down and restart ask for a second tap. They normally work without a password. If the dock says it couldn't shut down, run the Pi setup again to add the permission it needs: `ssh -t user@address 'bash ~/pi-dock/setup-pi.sh'`

From a computer, `ssh -t user@address 'sudo shutdown now'` does the same thing.

## Updating

**Mac (full or work-safe)**
```bash
cd ~/Projects/pi-dock
git pull
launchctl kickstart -k gui/$(id -u)/com.pidock.helper   # restart the Mac helper
bash update-pi.sh                                       # send the new dock page to the Pi
```

**Windows PC**, from the pi-dock folder in PowerShell. It downloads the latest version from GitHub, keeps your settings, and restarts the helper:
```powershell
powershell -ExecutionPolicy Bypass -File windows\update.ps1
```
If the extension changed, click its reload button in `opera://extensions` and `chrome://extensions`.

## Settings

Settings live in `~/Library/Application Support/pi-dock/config.json` on a Mac and `%APPDATA%\pi-dock\config.json` on a PC:

| Setting | What it does |
| --- | --- |
| `hidden_apps` | App names to leave off the dock, for example `["Finder"]` |
| `allowed_clients` | Full mode and PC: optional list of IP addresses allowed to use the helper, for example `["192.168.1.50"]` for just the Pi. Empty means any device with the token. |
| `port` | Full mode and PC: port the helper listens on (default 8765) |
| `token` | Full mode and PC: the shared secret. Delete this line and run the installer again to make a new one. |
| `home_gateway` | Work-safe: the home router the Mac must see before it connects. Run `install.sh` again at home to change it. |

Restart the helper after changing them. On a Mac: `launchctl kickstart -k gui/$(id -u)/com.pidock.helper`. On a PC: run `windows\update.ps1`, or sign out and back in.

## Troubleshooting

**The dock says it can't reach the computer**
- Check that the computer and the Pi are on the **same network**. Some homes have two routers or a mesh/extender that hands out the same kind of addresses (for example `192.168.0.x`) on two separate networks, and devices on one can't see the other.
- Guest Wi-Fi networks usually block devices from talking to each other.
- On the Mac, check the helper is running: `curl -s "http://127.0.0.1:8765/api/ping?t=$(python3 -c 'import json,os;print(json.load(open(os.path.expanduser("~/Library/Application Support/pi-dock/config.json")))["token"])')"`

**A work-safe Mac stays offline**
- It only connects on the home network it was installed on, with the VPN off. Check the log for "On the home network".
- Allow Python under **System Settings > Privacy & Security > Local Network**.

**A PC stays offline**
- Set the network to **Private** (see step 2C) and check that Python is allowed on Private networks in **Windows Security > Firewall > Allow an app through firewall**.

**No tabs show up**
- Mac: allow python3 to control your browser: **System Settings > Privacy & Security > Automation**.
- PC: the dock shows a banner naming any browser that's missing the extension. Add it as in step 2C.

**The dock doesn't appear on the Pi**
- Run `bash update-pi.sh`. It restarts the dock and prints the error log if it fails to start.
- The Pi's log is at `~/pi-dock/kiosk.log`.

**The screen never switches off**
- `update-pi.sh` reports `Screen power control: wlopm missing`. Install it: `ssh -t user@address 'sudo apt-get install -y wlopm'`

**Logs**
- Mac: `~/Library/Logs/pi-dock.log`
- PC: `%APPDATA%\pi-dock\pi-dock.log`
- Pi: `~/pi-dock/kiosk.log`

## Uninstall

**Mac**
```bash
launchctl bootout gui/$(id -u)/com.pidock.helper
rm ~/Library/LaunchAgents/com.pidock.helper.plist
rm -r ~/Library/Application\ Support/pi-dock ~/Library/Caches/pi-dock ~/Library/Logs/pi-dock.log
```
Then remove python3 from **System Settings > Privacy & Security > Automation** (full mode) or **Local Network** (work-safe) if you like.

**PC**
1. Delete the "Pi Dock" shortcut from `shell:startup` (type that into File Explorer's address bar), then sign out and back in, or end `pythonw.exe` in Task Manager.
2. Remove the Pi Dock extension in `opera://extensions` and `chrome://extensions`.
3. Delete the `pi-dock` folders in `%APPDATA%` and `%LOCALAPPDATA%`, and the repo folder.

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
