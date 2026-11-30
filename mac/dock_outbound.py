#!/usr/bin/env python3
"""Pi Dock helper, work-safe mode (apps only, outbound only).

This is the whole Mac side of work-safe mode, in one file:

  * It never listens on a network port. It only makes outgoing HTTP requests
    to the Pi, and only while the Mac is on the home network chosen at install
    (recognised by the hardware address of that network's router).
  * It only knows about apps: their names, bundle IDs, which one is in front,
    and their icons. It never reads or controls any browser, so it needs no
    macOS Automation permission.
  * It lists apps with Apple's `lsappinfo` tool once a second. No osascript
    polling. osascript is used only when you tap Hide or Quit.
  * The only things the Pi can ask it to do are open (bring to front), hide or
    quit an app that is already running. Anything else is ignored.

Python standard library only.
"""
import json
import os
import plistlib
import re
import secrets
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
CONFIG_PATH = os.path.expanduser("~/Library/Application Support/pi-dock/config.json")
ICON_DIR = os.path.expanduser("~/Library/Caches/pi-dock/icons")
BUNDLE_RE = re.compile(r"^[A-Za-z0-9.\-_]+$")
ASN_RE = re.compile(r"ASN:0x[0-9a-fA-F]+-0x[0-9a-fA-F]+")
ACTIONS = {"open", "hide", "quit"}
HOME_CHECK_EVERY = 10    # seconds between home-network checks
HEARTBEAT_EVERY = 5      # push the app list at least this often, even if unchanged


def log(*args):
    print(time.strftime("%H:%M:%S"), *args, flush=True)


def run(cmd, timeout=5):
    p = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    return p.stdout if p.returncode == 0 else ""


# ---------------------------------------------------------------- settings

def load_config():
    with open(CONFIG_PATH) as f:
        cfg = json.load(f)
    for key in ("hub_id", "hub_token", "pi_url", "home_gateway"):
        if not cfg.get(key):
            raise SystemExit(f"config.json is missing {key}. Run install.sh again.")
    return cfg


# ---------------------------------------------------------------- home network check

def normalise_mac(text):
    """macOS prints router addresses without leading zeros (48:d6:82:f0:2e:6)."""
    parts = text.strip().lower().split(":")
    if len(parts) != 6:
        return None
    try:
        return ":".join(f"{int(p, 16):02x}" for p in parts)
    except ValueError:
        return None


def current_gateway():
    """The hardware address of the router this Mac is using right now, or None
    (for example on a VPN, where the default route is a tunnel)."""
    route = run(["route", "-n", "get", "default"])
    gw = re.search(r"gateway:\s*(\S+)", route)
    iface = re.search(r"interface:\s*(\S+)", route)
    if not gw or (iface and iface.group(1).startswith("utun")):
        return None
    arp = run(["arp", "-n", gw.group(1)])
    m = re.search(r" at ([0-9a-fA-F:]+) ", arp)
    return normalise_mac(m.group(1)) if m else None


class HomeCheck:
    def __init__(self, expected):
        self.expected = normalise_mac(expected)
        self.ok = False
        self.checked = 0.0
        self.lock = threading.Lock()

    def __call__(self):
        with self.lock:
            return self._check()

    def _check(self):
        if time.time() - self.checked > HOME_CHECK_EVERY:
            was = self.ok
            self.ok = current_gateway() == self.expected
            self.checked = time.time()
            if self.ok != was:
                log("On the home network: connecting to the Pi" if self.ok
                    else "Not on the home network: staying disconnected")
        return self.ok


# ---------------------------------------------------------------- apps

def list_apps(hidden_names):
    """Regular apps (the ones with a Dock icon), from `lsappinfo list`."""
    text = run(["lsappinfo", "list"])
    front = ASN_RE.search(run(["lsappinfo", "front"]) or "")
    front = front.group(0) if front else None

    apps, cur = [], None
    for line in text.splitlines():
        head = re.match(r'\s*\d+\)\s+"(.*)"\s+(ASN:0x[0-9a-fA-F]+-0x[0-9a-fA-F]+)', line)
        if head:
            cur = {"name": head.group(1), "asn": head.group(2), "bundleId": None, "path": None, "type": None}
            apps.append(cur)
            continue
        if cur is None:
            continue
        for key, pat in (("bundleId", r'bundleID="([^"]*)"'), ("path", r'bundle path="([^"]*)"'),
                         ("type", r'type="([^"]*)"')):
            m = re.search(pat, line)
            if m and cur[key] is None:
                cur[key] = m.group(1)

    hidden = {h.lower() for h in hidden_names}
    result = []
    for a in apps:
        if a["type"] != "Foreground" or not a["bundleId"] or not BUNDLE_RE.match(a["bundleId"]):
            continue
        if a["name"].lower() in hidden:
            continue
        result.append({"name": a["name"], "bundleId": a["bundleId"],
                       "active": a["asn"] == front, "hidden": False, "_path": a["path"]})
    result.sort(key=lambda a: a["name"].lower())
    return result


def icon_png(bundle_id, app_path):
    """The app's icon as a 128 px PNG, made once with Apple's `sips` and cached."""
    os.makedirs(ICON_DIR, exist_ok=True)
    out = os.path.join(ICON_DIR, bundle_id + ".png")
    if not os.path.exists(out):
        with open(os.path.join(app_path, "Contents", "Info.plist"), "rb") as f:
            info = plistlib.load(f)
        name = info.get("CFBundleIconFile")
        if not name:
            return None
        if not name.endswith(".icns"):
            name += ".icns"
        icns = os.path.join(app_path, "Contents", "Resources", name)
        if not os.path.exists(icns):
            return None
        subprocess.run(["sips", "-s", "format", "png", "-Z", "128", icns, "--out", out],
                       capture_output=True, timeout=15)
        if not os.path.exists(out):
            return None
    with open(out, "rb") as f:
        return f.read()


def perform(cmd, apps):
    """Do one thing the Pi asked for, but only to an app that's already running."""
    action, bid = cmd.get("action"), str(cmd.get("bundleId") or "")
    if action not in ACTIONS or not any(a["bundleId"] == bid for a in apps):
        log("Ignored request:", action, bid)
        return
    if action == "open":
        subprocess.run(["open", "-b", bid], timeout=5)
    else:
        subprocess.run(["osascript", "-l", "JavaScript", os.path.join(HERE, "app_action.js"), bid, action],
                       capture_output=True, timeout=10)


# ---------------------------------------------------------------- talking to the Pi

class Pi:
    def __init__(self, cfg):
        self.base = cfg["pi_url"].rstrip("/") + "/hub"
        self.headers = {"X-Dock-Id": cfg["hub_id"], "X-Dock-Token": cfg["hub_token"]}

    def request(self, path, body=None, ctype="application/json", timeout=5):
        data = body if isinstance(body, (bytes, type(None))) else json.dumps(body).encode()
        req = urllib.request.Request(self.base + path, data=data, method="POST" if data is not None else "GET",
                                     headers={**self.headers, "Content-Type": ctype})
        with urllib.request.urlopen(req, timeout=timeout) as r:
            raw = r.read()
            return json.loads(raw) if raw else {}


def main():
    if "--check" in sys.argv:
        apps = list_apps([])
        print(json.dumps({"gateway": current_gateway(),
                          "apps": [{k: v for k, v in a.items() if k != "_path"} for a in apps]}, indent=2))
        return

    cfg = load_config()
    pi, at_home = Pi(cfg), HomeCheck(cfg["home_gateway"])
    hidden_names = cfg.get("hidden_apps", [])
    shared = {"apps": []}
    wake = threading.Event()
    log(f"Pi Dock work-safe helper started (Pi: {cfg['pi_url']}). No listening port.")

    def pusher():
        # bundle id -> when we last tried to send its icon. The Pi asks again for any it's
        # missing (for example after it restarts), so retry, but no more than once a minute.
        last_sent, last_time, icon_tries, last_err = None, 0.0, {}, None
        while True:
            try:
                if at_home():
                    apps = list_apps(hidden_names)
                    shared["apps"] = apps
                    state = {"apps": [{k: v for k, v in a.items() if k != "_path"} for a in apps],
                             "tabs": [], "tabsEnabled": False, "chromeRunning": False, "chromeError": None}
                    if state != last_sent or time.time() - last_time > HEARTBEAT_EVERY:
                        reply = pi.request("/push", state)
                        last_sent, last_time = state, time.time()
                        for bid in reply.get("needIcons", []):
                            app = next((a for a in apps if a["bundleId"] == bid), None)
                            if app and app["_path"] and time.time() - icon_tries.get(bid, 0) > 60:
                                icon_tries[bid] = time.time()
                                try:
                                    png = icon_png(bid, app["_path"])
                                except Exception:
                                    png = None  # the dock shows a letter instead
                                if png:
                                    pi.request("/icon?id=" + bid, png, "image/png", timeout=10)
                    last_err = None
                else:
                    last_sent = None
            except Exception as e:
                if str(e) != last_err:
                    log("Push failed:", e)
                    last_err = str(e)
            wake.wait(1.0)
            wake.clear()

    def listener():
        """Long-poll: the Pi answers when you tap something, or after ~25 s."""
        while True:
            if not at_home():
                time.sleep(HOME_CHECK_EVERY)
                continue
            try:
                for cmd in pi.request("/wait", timeout=35).get("commands", []):
                    perform(cmd, shared["apps"])
                    wake.set()  # send the new state straight away
            except Exception:
                time.sleep(3)

    threading.Thread(target=pusher, daemon=True).start()
    listener()


if __name__ == "__main__":
    main()
