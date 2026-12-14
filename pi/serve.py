#!/usr/bin/env python3
"""Serves the dock page on this Pi only, and tells the browser never to cache it,
so updates show up as soon as the page reloads.

Also lets the dock page switch the Pi's screen on and off (POST /screen?on=1 or 0),
and shut down or restart the Pi (POST /power?action=shutdown or reboot).
The page server only listens on 127.0.0.1, so nothing else on the network can reach it.

Work-safe Macs (see mac/dock_outbound.py) never listen on a port. Instead they connect
out to this Pi's hub on port 8766, push their app list, and wait for taps. The dock page
reads that through /mac/<id>/api/..., which mirrors the API a full-mode Mac serves."""
import functools
import hmac
import http.server
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
from urllib.parse import parse_qs, urlparse

HUB_PORT = 8766
ALIVE_FILE = "/tmp/pi-dock-alive"   # touched by the dock page every 10s (see kiosk.sh)
HUB_FILE = os.path.expanduser("~/pi-dock/hub.json")   # {id: {"name", "token"}}, written by merge-config.py
ICON_DIR = os.path.expanduser("~/pi-dock/hub-icons")  # app icons from work-safe Macs, kept across restarts
BUNDLE_RE = re.compile(r"^[A-Za-z0-9.\-_]+$")
ONLINE_FOR = 8         # seconds a work-safe Mac counts as online after it last checked in
hub = {}               # id -> {"state", "seen", "icons", "queue", "cond"}
hub_lock = threading.Lock()


def hub_macs():
    try:
        with open(HUB_FILE) as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def hub_entry(mac_id):
    with hub_lock:
        if mac_id not in hub:
            icons = {}
            folder = os.path.join(ICON_DIR, mac_id)
            if os.path.isdir(folder):
                for name in os.listdir(folder):
                    if name.endswith(".png") and BUNDLE_RE.match(name[:-4]):
                        with open(os.path.join(folder, name), "rb") as f:
                            icons[name[:-4]] = f.read()
            hub[mac_id] = {"id": mac_id, "state": None, "seen": 0.0, "icons": icons, "queue": [],
                           "cond": threading.Condition()}
        return hub[mac_id]


class HubHandler(http.server.BaseHTTPRequestHandler):
    """Port 8766, reachable on the home network. Only work-safe Macs with a valid
    id + token can use it, and all they can do is report apps and pick up taps."""

    def log_message(self, *args):
        pass

    def reply(self, code, data=None):
        body = json.dumps(data or {}).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        try:
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError):
            pass  # the page stopped waiting for this answer; nothing to do

    def auth(self):
        mac_id = self.headers.get("X-Dock-Id", "")
        token = self.headers.get("X-Dock-Token", "")
        known = hub_macs().get(mac_id)
        if not known or not hmac.compare_digest(token, known.get("token", "")):
            self.reply(401, {"error": "unknown Mac"})
            return None
        entry = hub_entry(mac_id)
        entry["seen"] = time.time()
        return entry

    def body(self, limit):
        length = int(self.headers.get("Content-Length") or 0)
        if length > limit:
            raise ValueError("too large")
        return self.rfile.read(length)

    def do_GET(self):
        url = urlparse(self.path)
        if url.path != "/hub/wait":
            return self.reply(404)
        entry = self.auth()
        if not entry:
            return
        with entry["cond"]:
            entry["cond"].wait_for(lambda: entry["queue"], timeout=25)
            commands, entry["queue"] = entry["queue"], []
        entry["seen"] = time.time()
        self.reply(200, {"commands": commands})

    def do_POST(self):
        url = urlparse(self.path)
        entry = self.auth()
        if not entry:
            return
        try:
            if url.path == "/hub/push":
                state = json.loads(self.body(200_000))
                apps = [a for a in state.get("apps", []) if BUNDLE_RE.match(str(a.get("bundleId", "")))]
                state = {"apps": apps, "tabs": [], "tabsEnabled": False,
                         "chromeRunning": False, "chromeError": None}
                entry["state"] = state
                need = [a["bundleId"] for a in apps if a["bundleId"] not in entry["icons"]]
                return self.reply(200, {"needIcons": need[:5]})
            if url.path == "/hub/icon":
                bid = (parse_qs(url.query).get("id") or [""])[0]
                if not BUNDLE_RE.match(bid):
                    return self.reply(400)
                png = self.body(512_000)
                entry["icons"][bid] = png
                folder = os.path.join(ICON_DIR, entry["id"])
                os.makedirs(folder, exist_ok=True)
                with open(os.path.join(folder, bid + ".png"), "wb") as f:
                    f.write(png)
                return self.reply(200)
        except ValueError:
            return self.reply(400)
        self.reply(404)


POWER = {"shutdown": ["systemctl", "poweroff"], "reboot": ["systemctl", "reboot"]}
power_state = {"failed": False}


def run_power(action):
    """Shut down or restart. The desktop user can usually do this without a password;
    if not, fall back to sudo, which works once setup-pi.sh's sudoers rule is in place."""
    time.sleep(1)  # let the page show its message first
    cmd = POWER[action]
    for attempt in (cmd, ["sudo", "-n"] + cmd):
        try:
            if subprocess.run(attempt, timeout=15, capture_output=True).returncode == 0:
                return
        except Exception:
            pass
    power_state["failed"] = True


screen = {"want_on": True, "is_on": True, "wake_until": 0.0}
TOUCH_WAKE_FOR = 30  # seconds a touch keeps the screen on while the Mac is away


def power_screen(on):
    # wlopm turns the display's power off/on without removing it, so the dock
    # comes back exactly as it was
    if not shutil.which("wlopm"):
        return False
    subprocess.run(["wlopm", "--on" if on else "--off", "*"], timeout=5,
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    screen["is_on"] = on
    return True


def set_screen(on):
    """What the dock page asks for (off when the Mac is away, on when it's back)."""
    screen["want_on"] = on
    if on or time.time() > screen["wake_until"]:
        return power_screen(on)
    return True


def touch_wake():
    """Wake the screen on any touch, keyboard or mouse input, even if the dock page is
    paused. Reads the Pi's input devices directly (the desktop user is in the 'input'
    group on Raspberry Pi OS); if it can't, the dock page's own touch handling remains."""
    import glob
    import select
    devices = []
    for path in glob.glob("/dev/input/event*"):
        try:
            devices.append(os.open(path, os.O_RDONLY | os.O_NONBLOCK))
        except OSError:
            pass
    while True:
        if devices:
            ready, _, _ = select.select(devices, [], [], 2)
            for fd in ready:
                try:
                    while os.read(fd, 4096):
                        pass
                except (BlockingIOError, OSError):
                    pass
            if ready and not screen["want_on"]:
                screen["wake_until"] = time.time() + TOUCH_WAKE_FOR
                if not screen["is_on"]:
                    power_screen(True)
        else:
            time.sleep(2)
        # Back off again once the wake time is up, if the Mac still isn't there
        if not screen["want_on"] and screen["is_on"] and time.time() > screen["wake_until"]:
            power_screen(False)


class Handler(http.server.SimpleHTTPRequestHandler):
    def end_headers(self):
        self.send_header("Cache-Control", "no-store")
        super().end_headers()

    def log_message(self, *args):
        pass

    def send_json(self, data):
        body = json.dumps(data).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        try:
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError):
            pass  # the page stopped waiting for this answer; nothing to do

    def send_status(self, code, data=None):
        body = json.dumps(data or {}).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        try:
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError):
            pass  # the page stopped waiting for this answer; nothing to do

    def work_mac(self, url):
        """/mac/<id>/api/<name> -> (entry, name), for work-safe Macs."""
        m = re.match(r"^/mac/([A-Za-z0-9_-]+)/api/([a-z-]+)$", url.path)
        if not m or m.group(1) not in hub_macs():
            return None, None
        return hub_entry(m.group(1)), m.group(2)

    def do_GET(self):
        url = urlparse(self.path)
        if url.path == "/power-status":
            return self.send_json(power_state)
        if url.path.startswith("/mac/"):
            entry, name = self.work_mac(url)
            if not entry:
                return self.send_status(404)
            online = entry["state"] is not None and time.time() - entry["seen"] < ONLINE_FOR
            if name == "ping":
                return self.send_status(200 if online else 503, {"ok": online})
            if name == "state":
                return self.send_status(200, entry["state"]) if online else self.send_status(503)
            if name == "icon":
                png = entry["icons"].get((parse_qs(url.query).get("id") or [""])[0])
                if not png:
                    return self.send_status(404)
                self.send_response(200)
                self.send_header("Content-Type", "image/png")
                self.send_header("Content-Length", str(len(png)))
                self.end_headers()
                return self.wfile.write(png)
            return self.send_status(404)
        return super().do_GET()

    def do_POST(self):
        url = urlparse(self.path)
        if url.path.startswith("/mac/"):
            entry, name = self.work_mac(url)
            if not entry or name not in ("activate", "app-action"):
                return self.send_status(400, {"error": "Only app switching is available on this Mac"})
            length = min(int(self.headers.get("Content-Length") or 0), 10000)
            try:
                body = json.loads(self.rfile.read(length) or b"{}")
            except ValueError:
                return self.send_status(400)
            if body.get("type") == "tab":
                return self.send_status(400, {"error": "Only app switching is available on this Mac"})
            cmd = {"action": body.get("action", "open"), "bundleId": str(body.get("bundleId") or "")}
            with entry["cond"]:
                entry["queue"] = (entry["queue"] + [cmd])[-10:]
                entry["cond"].notify_all()
            return self.send_status(200, {"ok": True})
        if url.path == "/power":
            action = (parse_qs(url.query).get("action") or [""])[0]
            if action not in POWER:
                self.send_response(400)
                self.end_headers()
                return
            power_state["failed"] = False
            threading.Thread(target=run_power, args=(action,), daemon=True).start()
            self.send_response(202)
            self.end_headers()
            return
        if url.path == "/alive":
            # The dock page checks in every 10s; kiosk.sh restarts the dock if it goes quiet
            try:
                with open(ALIVE_FILE, "w") as f:
                    f.write(str(time.time()))
            except OSError:
                pass
            self.send_response(204)
            self.end_headers()
            return
        if url.path != "/screen":
            self.send_response(404)
            self.end_headers()
            return
        on = (parse_qs(url.query).get("on") or ["1"])[0] != "0"
        ok = set_screen(on)
        self.send_response(204 if ok else 501)
        self.end_headers()


directory = sys.argv[1]
hub_server = http.server.ThreadingHTTPServer(("0.0.0.0", HUB_PORT), HubHandler)
hub_server.daemon_threads = True
threading.Thread(target=hub_server.serve_forever, daemon=True).start()
threading.Thread(target=touch_wake, daemon=True).start()
server = http.server.ThreadingHTTPServer(("127.0.0.1", 8080), functools.partial(Handler, directory=directory))
server.daemon_threads = True
server.serve_forever()
