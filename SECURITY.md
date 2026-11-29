# Security overview

This page is for anyone reviewing Pi Dock before it runs on a managed Mac. It covers exactly what runs, what it can access, what goes over the network, and the limits of its protection.

## Summary

| | |
| --- | --- |
| Runs as | The logged-in user, as a LaunchAgent (no root, no sudo, no kernel or system extensions) |
| Dependencies | Python 3 standard library and built-in macOS tools (`osascript`, `open`, `pbcopy`, `scutil`). No third-party packages. |
| Listens on | TCP port 8765 on all network interfaces (configurable) |
| Talks to | Only the Pi on the local network. No internet, telemetry, analytics or update checks. |
| macOS permissions | **Automation** (Apple Events) for Opera and Chrome only. No Accessibility, Screen Recording, Full Disk Access, camera, microphone or location. |
| Authentication | Shared secret token, plus an optional IP allowlist |
| Encryption | **None.** Plain HTTP on the local network (see "Limits") |

## What it reads

- **Open apps:** the name, bundle ID, process ID and app path of apps that have a Dock icon, plus which one is in front and whether it's hidden. This comes from `NSWorkspace`, which needs no permission.
- **Browser tabs:** the title and URL of each open tab, and each window's active tab, in Opera and Google Chrome (all editions). This uses each browser's own scripting interface and needs the macOS **Automation** permission, which the user approves per browser.
- **App icons:** saved as PNGs in `~/Library/Caches/pi-dock/icons`.

It does **not** read page contents, cookies, passwords, history, form data, files, the clipboard, keystrokes or the screen.

## What it can do

Only these actions, each triggered by a tap on the Pi:

- Bring a **running** app to the front, hide it, or ask it to quit. Quitting uses the normal macOS quit request, so the app still asks to save unsaved work. The helper checks the app is already running, and it can't launch other apps.
- In Opera or Chrome: switch to a tab, reload, duplicate, open a new tab, close a tab, close other tabs, close tabs to the right, or copy a tab's address to the Mac's clipboard.

It can't run arbitrary commands, open arbitrary URLs, type text, or control any other app. The scripts it runs are the fixed files in `mac/`, and inputs are validated (bundle IDs match `^[A-Za-z0-9.\-_]+$`, window and tab IDs must be integers, and the browser must be Opera's or a Google Chrome bundle ID).

## Network

- The helper serves an HTTP API on port 8765: `/api/ping`, `/api/state`, `/api/icon`, `/api/activate`, `/api/app-action`, `/api/tab-action`.
- Every request must include the token. Requests without it get `401`.
- If `allowed_clients` is set in the config, requests from any other IP address get `401` as well. Setting it to the Pi's address is recommended.
- CORS is open (`*`) so the Pi's page can call the API. The token is still required.
- On the Pi, the dock page is served only on `127.0.0.1:8080`, which isn't reachable from the network. That local server can also switch the Pi's screen on and off and shut down or restart the Pi, for the dock's "Pi options" menu.

## Stored data

**Mac**
- `~/Library/Application Support/pi-dock/config.json`: token and settings, file mode 600
- `~/Library/Caches/pi-dock/icons/`: app icons
- `~/Library/Logs/pi-dock.log`: errors only (no tab titles or URLs are logged)
- `~/Library/LaunchAgents/com.pidock.helper.plist`: starts the helper at login

**Pi**
- `~/pi-dock/www/config.js`: each Mac's name, addresses and token, file mode 600
- `/etc/sudoers.d/pi-dock`: lets the Pi's user run exactly `systemctl poweroff` and `systemctl reboot` without a password, for the dock's shut down and restart options. It's checked with `visudo` before being installed. Nothing on the Mac side can trigger it.
- Tab titles and URLs are only held in the browser's memory to draw the screen. The page and the API responses are sent with `Cache-Control: no-store`.

## Limits

These are worth knowing:

- **Traffic isn't encrypted.** Tab titles, tab URLs, app names and the token travel over the local network as plain HTTP. Anyone who can capture traffic on that network could read them and reuse the token. Use it on a trusted network (not public or shared Wi-Fi), and set `allowed_clients` to the Pi's IP.
- **The token is in the request URL** (the `t=` query parameter). It isn't written to the helper's log, but it could appear in network logs.
- **Anyone with physical access to the Pi** can switch, hide or quit apps on the Mac and close browser tabs, the same as anyone sitting at the Mac.
- **Keep the token secret.** It lives in `config.json` on the Mac and `config.js` on the Pi. `config.js` is excluded from git by `.gitignore`.

## Turning it off

```bash
launchctl bootout gui/$(id -u)/com.pidock.helper
```

Full removal steps are in the README under "Uninstall".

## Reporting a problem

Open an issue on the repository, or contact the maintainer directly for anything sensitive.
