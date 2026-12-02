# Security overview

This page is for anyone reviewing Pi Dock before it runs on a managed Mac. It covers exactly what runs, what it can access, what goes over the network, and the limits of its protection.

Pi Dock has two modes, chosen per Mac when you run `install.sh`:

- **Work-safe** (recommended for managed Macs): apps only, outbound only. Covered in the next section. The Mac side is one file, [`mac/dock_outbound.py`](mac/dock_outbound.py), plus [`mac/app_action.js`](mac/app_action.js) for Hide and Quit.
- **Full**: apps and browser tabs, with the Pi connecting to the Mac. Covered under "Full mode" further down.

## Work-safe mode

| | |
| --- | --- |
| Runs as | The logged-in user, as a LaunchAgent (no root, no sudo) |
| Listens on | **Nothing.** It opens no ports. It only makes outgoing HTTP requests to the Pi. |
| When it connects | Only while the Mac's router is the home router recorded at install (matched by its hardware address). On any other network, or on a VPN, it connects to nothing. |
| What the Pi receives | App names, bundle IDs, which app is in front, and app icons. **No browser tabs, URLs, window titles or file names.** |
| macOS permissions | **Local Network** only, so it can reach the Pi (macOS asks to let Python "find devices on local networks"). No Automation, Accessibility, Screen Recording or Full Disk Access. |
| How it reads apps | Apple's `lsappinfo` command, once a second. No osascript polling. |
| What the Pi can make it do | Bring to front, hide, or quit an app that's already running. Nothing else is accepted. |
| Dependencies | Python 3 standard library, plus built-in macOS tools (`lsappinfo`, `open`, `route`, `arp`, `sips`, `osascript` for Hide/Quit only) |

How this addresses the concerns raised about full mode:

- **Open port on untrusted networks:** there is no listening port. Away from the home network the helper sends nothing and accepts nothing.
- **Browser control through `python3`:** work-safe mode never touches a browser, so the Automation permission isn't needed and shouldn't be granted. The only permission macOS asks for is Local Network access, which lets Python make the outgoing connection to the Pi. It doesn't open a port. If it was granted earlier, remove it in System Settings > Privacy & Security > Automation.
- **Company URLs on a personal device:** the Pi only ever receives app names and icons.

Details:

- **Home network check.** At install, the helper records the hardware (MAC) address of the router the Mac is using. Every 10 seconds it compares the current router's address with that one, using `route -n get default` and `arp`. If they differ, or the default route is a VPN tunnel (`utun`), it stops talking to the Pi.
- **Authentication.** Each request to the Pi carries a random id and token in HTTP headers (not in the URL). The Pi rejects anything else with `401`.
- **Requests from the Pi.** The helper long-polls the Pi for taps. Each one must be `open`, `hide` or `quit`, with the bundle ID of an app that's currently running. Anything else is logged and ignored.
- **Hide and Quit** use `osascript` to run `app_action.js`, which calls `NSRunningApplication.hide`/`terminate`. This only happens when you tap one of them. Quit is the normal macOS quit, so apps still ask to save unsaved work.
- **Icons** are converted from each app's `.icns` file with `sips` and cached in `~/Library/Caches/pi-dock/icons`.
- **On the Pi**, work-safe Macs connect to a small hub on port 8766, which only accepts known ids and tokens (stored in `~/pi-dock/hub.json`, mode 600). The Pi keeps the latest app list and icons in memory only.
- **Stored on the Mac:** `~/Library/Application Support/pi-dock/config.json` (mode 600) holds the Pi's address, the home router address, and the id and token. The log at `~/Library/Logs/pi-dock.log` holds errors and connection changes only.
- **Limits.** Traffic to the Pi is plain HTTP on the home network, so someone on that network could see app names and the token, and could use the token to make the Pi report false app lists. They couldn't make the Mac do anything beyond switching, hiding or quitting its running apps, and only while the Mac is at home.

## Full mode

### Summary

| | |
| --- | --- |
| Runs as | The logged-in user, as a LaunchAgent (no root, no sudo, no kernel or system extensions) |
| Dependencies | Python 3 standard library and built-in macOS tools (`osascript`, `open`, `pbcopy`, `scutil`). No third-party packages. |
| Listens on | TCP port 8765 on all network interfaces (configurable) |
| Talks to | Only the Pi on the local network. No internet, telemetry, analytics or update checks. |
| macOS permissions | **Automation** (Apple Events) for Opera and Chrome only. No Accessibility, Screen Recording, Full Disk Access, camera, microphone or location. |
| Authentication | Shared secret token, plus an optional IP allowlist |
| Encryption | **None.** Plain HTTP on the local network (see "Limits") |

### What it reads

- **Open apps:** the name, bundle ID, process ID and app path of apps that have a Dock icon, plus which one is in front and whether it's hidden. This comes from `NSWorkspace`, which needs no permission.
- **Browser tabs:** the title and URL of each open tab, and each window's active tab, in Opera and Google Chrome (all editions). This uses each browser's own scripting interface and needs the macOS **Automation** permission, which the user approves per browser.
- **App icons:** saved as PNGs in `~/Library/Caches/pi-dock/icons`.

It does **not** read page contents, cookies, passwords, history, form data, files, the clipboard, keystrokes or the screen.

### What it can do

Only these actions, each triggered by a tap on the Pi:

- Bring a **running** app to the front, hide it, or ask it to quit. Quitting uses the normal macOS quit request, so the app still asks to save unsaved work. The helper checks the app is already running, and it can't launch other apps.
- In Opera or Chrome: switch to a tab, reload, duplicate, open a new tab, close a tab, close other tabs, close tabs to the right, or copy a tab's address to the Mac's clipboard.

It can't run arbitrary commands, open arbitrary URLs, type text, or control any other app. The scripts it runs are the fixed files in `mac/`, and inputs are validated (bundle IDs match `^[A-Za-z0-9.\-_]+$`, window and tab IDs must be integers, and the browser must be Opera's or a Google Chrome bundle ID).

### Network

- The helper serves an HTTP API on port 8765: `/api/ping`, `/api/state`, `/api/icon`, `/api/activate`, `/api/app-action`, `/api/tab-action`.
- Every request must include the token. Requests without it get `401`.
- If `allowed_clients` is set in the config, requests from any other IP address get `401` as well. Setting it to the Pi's address is recommended.
- CORS is open (`*`) so the Pi's page can call the API. The token is still required.
- On the Pi, the dock page is served only on `127.0.0.1:8080`, which isn't reachable from the network. That local server can also switch the Pi's screen on and off and shut down or restart the Pi, for the dock's "Pi options" menu.

### Stored data

**Mac**
- `~/Library/Application Support/pi-dock/config.json`: token and settings, file mode 600
- `~/Library/Caches/pi-dock/icons/`: app icons
- `~/Library/Logs/pi-dock.log`: errors only (no tab titles or URLs are logged)
- `~/Library/LaunchAgents/com.pidock.helper.plist`: starts the helper at login

**Pi**
- `~/pi-dock/www/config.js`: each Mac's name, addresses and token, file mode 600
- `/etc/sudoers.d/pi-dock`: lets the Pi's user run exactly `systemctl poweroff` and `systemctl reboot` without a password, for the dock's shut down and restart options. It's checked with `visudo` before being installed. Nothing on the Mac side can trigger it.
- Tab titles and URLs are only held in the browser's memory to draw the screen. The page and the API responses are sent with `Cache-Control: no-store`.

### Limits

These are worth knowing:

- **Traffic isn't encrypted.** Tab titles, tab URLs, app names and the token travel over the local network as plain HTTP. Anyone who can capture traffic on that network could read them and reuse the token. Use it on a trusted network (not public or shared Wi-Fi), and set `allowed_clients` to the Pi's IP.
- **The token is in the request URL** (the `t=` query parameter). It isn't written to the helper's log, but it could appear in network logs.
- **Anyone with physical access to the Pi** can switch, hide or quit apps on the Mac and close browser tabs, the same as anyone sitting at the Mac.
- **Keep the token secret.** It lives in `config.json` on the Mac and `config.js` on the Pi. `config.js` is excluded from git by `.gitignore`.

## Windows PC (full mode)

The PC helper (`windows/dock_helper_win.py`) works like full mode on a Mac: it listens on port 8765, requires the same token in each request, and supports the same optional `allowed_clients` list. The differences:

- **Apps** come from the Win32 API (visible top-level windows, grouped by program). Open brings a window to the front, Minimize minimizes, and Quit sends the normal window-close message, so apps still ask to save work. It acts only on programs with a window open.
- **Tabs** come from the Pi Dock browser extension (`windows/extension`), which uses the browser's own `tabs` API. The extension only talks to the helper at `http://127.0.0.1`, using a second token, and the helper only accepts extension requests from 127.0.0.1. The browser shows the extension's permission as reading your tabs and browsing history.
- **Stored on the PC:** `%APPDATA%\pi-dock\config.json` (tokens and settings), `windows\extension\config.js` (the extension's token, not committed to git), icons in `%LOCALAPPDATA%\pi-dock\icons`, and a Startup-folder shortcut that runs the helper with `pythonw`.
- **Limits:** the same as full mode on a Mac. Traffic to the Pi is plain HTTP on the local network, so use it on a trusted network, set to Private in Windows.

## Turning it off

```bash
launchctl bootout gui/$(id -u)/com.pidock.helper
```

Full removal steps are in the README under "Uninstall".

## Reporting a problem

Open an issue on the repository, or contact the maintainer directly for anything sensitive.
