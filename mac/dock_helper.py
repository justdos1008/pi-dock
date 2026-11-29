#!/usr/bin/env python3
"""Pi Dock helper for macOS.

Runs a small web API on your Mac that the Raspberry Pi touchscreen talks to.
It lists open apps and Chrome tabs, and switches to whichever one you tap.

Only the Python standard library is used. macOS tools do the real work:
  - osascript (JavaScript for Automation) reads apps/tabs and switches tabs
  - open -b <bundle id> brings an app to the front
"""
import json
import os
import re
import secrets
import socket
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

HERE = os.path.dirname(os.path.abspath(__file__))
CONFIG_DIR = os.path.expanduser("~/Library/Application Support/pi-dock")
CONFIG_PATH = os.path.join(CONFIG_DIR, "config.json")
ICON_DIR = os.path.expanduser("~/Library/Caches/pi-dock/icons")
BUNDLE_RE = re.compile(r"^[A-Za-z0-9.\-_]+$")
STATE_MAX_AGE = 0.8  # seconds; many dock requests share one lookup
TAB_ACTIONS = {"reload", "close", "close-others", "close-right", "duplicate", "new-tab", "copy-url"}
APP_ACTIONS = {"hide", "quit"}


def browser_ok(bundle_id):
    return bool(BUNDLE_RE.match(bundle_id)) and (
        bundle_id.startswith("com.google.Chrome") or bundle_id == "com.operasoftware.Opera")


def log(*args):
    print(time.strftime("%H:%M:%S"), *args, flush=True)


def load_config():
    os.makedirs(CONFIG_DIR, exist_ok=True)
    cfg = {}
    if os.path.exists(CONFIG_PATH):
        with open(CONFIG_PATH) as f:
            cfg = json.load(f)
    changed = False
    defaults = {
        "token": secrets.token_urlsafe(18),  # shared secret the dock must send
        "port": 8765,
        "hidden_apps": [],                   # app names to leave off the dock
        "allowed_clients": [],               # optional: only accept these IPs (e.g. the Pi's)
    }
    for key, value in defaults.items():
        if key not in cfg:
            cfg[key] = value
            changed = True
    if changed:
        with open(CONFIG_PATH, "w") as f:
            json.dump(cfg, f, indent=2)
        os.chmod(CONFIG_PATH, 0o600)
    return cfg


def run_jxa(script, *args, timeout=6):
    proc = subprocess.run(
        ["osascript", "-l", "JavaScript", os.path.join(HERE, script), *map(str, args)],
        capture_output=True, text=True, timeout=timeout,
    )
    if proc.returncode != 0:
        raise RuntimeError(proc.stderr.strip() or "osascript failed")
    return proc.stdout.strip()


def computer_name():
    try:
        out = subprocess.run(["scutil", "--get", "ComputerName"], capture_output=True, text=True, timeout=3)
        if out.returncode == 0 and out.stdout.strip():
            return out.stdout.strip()
    except Exception:
        pass
    return socket.gethostname()


def local_host_name():
    try:
        out = subprocess.run(["scutil", "--get", "LocalHostName"], capture_output=True, text=True, timeout=3)
        if out.returncode == 0 and out.stdout.strip():
            return out.stdout.strip() + ".local"
    except Exception:
        pass
    return None


class State:
    """Keeps a fresh copy of the apps and tabs, refreshed in the background, so the
    dock never waits on a slow lookup and taps never queue behind one."""

    def __init__(self, cfg):
        self.cfg = cfg
        self.lock = threading.Lock()          # guards data/paths
        self.refresh_lock = threading.Lock()  # one osascript lookup at a time
        self.wake = threading.Event()
        self.data = None
        self.paths = {}  # bundle id -> app path, used for icons

    def refresh(self):
        with self.refresh_lock:
            raw = json.loads(run_jxa("state.js", timeout=10))
        hidden = {h.lower() for h in self.cfg.get("hidden_apps", [])}
        apps = [a for a in raw.get("apps", []) if a.get("name", "").lower() not in hidden]
        apps.sort(key=lambda a: a.get("name", "").lower())
        raw["apps"] = apps
        with self.lock:
            for a in apps:
                if a.get("bundleId") and a.get("path"):
                    self.paths[a["bundleId"]] = a["path"]
            self.data = raw
        return raw

    def loop(self):
        last_error = None
        while True:
            try:
                self.refresh()
                last_error = None
            except Exception as e:
                if str(e) != last_error:
                    log("Refresh failed:", e)
                    last_error = str(e)
            self.wake.wait(1.0)  # refresh every second, or right away after a tap
            self.wake.clear()

    def poke(self):
        """Refresh as soon as possible (used right after a tap changes something)."""
        self.wake.set()

    def get(self, force=False):
        with self.lock:
            data = self.data
        if data is None or force:
            data = self.refresh()
        return data


def make_icon(bundle_id, app_path):
    os.makedirs(ICON_DIR, exist_ok=True)
    out = os.path.join(ICON_DIR, bundle_id + ".png")
    if not os.path.exists(out):
        run_jxa("icon.js", app_path, out, timeout=10)
    with open(out, "rb") as f:
        return f.read()


def make_handler(cfg, state):
    token = cfg["token"]

    class Handler(BaseHTTPRequestHandler):
        server_version = "PiDock/1.0"

        def log_message(self, fmt, *args):  # keep the log quiet
            pass

        def cors(self):
            self.send_header("Access-Control-Allow-Origin", "*")
            self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
            self.send_header("Access-Control-Allow-Headers", "Content-Type")
            self.send_header("Access-Control-Allow-Private-Network", "true")

        def reply(self, code, body, ctype="application/json", cache="no-store"):
            if isinstance(body, (dict, list)):
                body = json.dumps(body)
            if isinstance(body, str):
                body = body.encode()
            self.send_response(code)
            self.cors()
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", cache)
            self.end_headers()
            self.wfile.write(body)

        def authorized(self, query):
            allowed = cfg.get("allowed_clients") or []
            if allowed and self.client_address[0] not in allowed:
                return False
            given = (query.get("t") or [""])[0]
            return secrets.compare_digest(given, token)

        def do_OPTIONS(self):
            self.send_response(204)
            self.cors()
            self.end_headers()

        def do_GET(self):
            url = urlparse(self.path)
            q = parse_qs(url.query)
            if not self.authorized(q):
                return self.reply(401, {"error": "bad token"})
            try:
                if url.path == "/api/ping":
                    return self.reply(200, {"ok": True, "name": computer_name()})
                if url.path == "/api/state":
                    return self.reply(200, state.get())
                if url.path == "/api/icon":
                    bid = (q.get("id") or [""])[0]
                    if not BUNDLE_RE.match(bid):
                        return self.reply(400, {"error": "bad id"})
                    path = state.paths.get(bid)
                    if not path:
                        state.get(force=True)
                        path = state.paths.get(bid)
                    if not path:
                        return self.reply(404, {"error": "unknown app"})
                    return self.reply(200, make_icon(bid, path), "image/png", "max-age=86400")
                return self.reply(404, {"error": "not found"})
            except Exception as e:
                log("GET", url.path, "failed:", e)
                return self.reply(500, {"error": str(e)})

        def do_POST(self):
            url = urlparse(self.path)
            q = parse_qs(url.query)
            if not self.authorized(q):
                return self.reply(401, {"error": "bad token"})
            if url.path not in ("/api/activate", "/api/app-action", "/api/tab-action"):
                return self.reply(404, {"error": "not found"})
            try:
                length = min(int(self.headers.get("Content-Length") or 0), 10000)
                body = json.loads(self.rfile.read(length) or b"{}")

                if url.path == "/api/app-action" or body.get("type") == "app":
                    bid = str(body.get("bundleId") or "")
                    current = state.get()  # cached copy; no waiting
                    match = next((a for a in current["apps"] if a.get("bundleId") == bid), None)
                    if not match or not BUNDLE_RE.match(bid):
                        return self.reply(404, {"error": "app not running"})
                    action = body.get("action", "open") if url.path == "/api/app-action" else "open"
                    if action == "open":
                        subprocess.run(["open", "-b", bid], timeout=5, check=True)
                    elif action in APP_ACTIONS:
                        run_jxa("app_action.js", bid, action)
                    else:
                        return self.reply(400, {"error": "bad action"})
                    state.poke()
                    return self.reply(200, {"ok": True})

                # Tab actions. Use the browser that's actually running if the dock didn't say.
                win_id = int(body.get("windowId"))
                tab_id = int(body.get("tabId"))
                browser = str(body.get("browser") or state.get().get("chromeId") or "com.google.Chrome")
                if not browser_ok(browser):
                    return self.reply(400, {"error": "bad browser"})
                action = body.get("action", "open") if url.path == "/api/tab-action" else "open"
                if action == "open":
                    run_jxa("activate_tab.js", win_id, tab_id, browser)
                elif action == "copy-url":
                    page = run_jxa("tab_action.js", win_id, tab_id, browser, "url")
                    subprocess.run(["pbcopy"], input=page, text=True, timeout=5, check=True)
                elif action in TAB_ACTIONS:
                    run_jxa("tab_action.js", win_id, tab_id, browser, action, timeout=15)
                else:
                    return self.reply(400, {"error": "bad action"})
                state.poke()
                return self.reply(200, {"ok": True})
            except Exception as e:
                log("action failed:", e)
                return self.reply(500, {"error": str(e)})

    return Handler


def main():
    cfg = load_config()
    if "--print-config" in sys.argv:
        print(json.dumps({
            "token": cfg["token"],
            "port": cfg["port"],
            "name": computer_name(),
            "localHostName": local_host_name(),
        }))
        return
    state = State(cfg)
    server = ThreadingHTTPServer(("0.0.0.0", cfg["port"]), make_handler(cfg, state))
    log(f"Pi Dock helper running on port {cfg['port']} ({computer_name()})")
    threading.Thread(target=state.loop, daemon=True).start()
    server.serve_forever()


if __name__ == "__main__":
    main()
