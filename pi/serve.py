#!/usr/bin/env python3
"""Serves the dock page on this Pi only, and tells the browser never to cache it,
so updates show up as soon as the page reloads.

Also lets the dock page switch the Pi's screen on and off (POST /screen?on=1 or 0),
and shut down or restart the Pi (POST /power?action=shutdown or reboot).
It only listens on 127.0.0.1, so nothing else on the network can reach it."""
import functools
import http.server
import json
import shutil
import subprocess
import sys
import threading
import time
from urllib.parse import parse_qs, urlparse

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


def set_screen(on):
    # wlopm turns the display's power off/on without removing it, so the dock
    # comes back exactly as it was
    if not shutil.which("wlopm"):
        return False
    subprocess.run(["wlopm", "--on" if on else "--off", "*"], timeout=5,
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return True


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
        self.wfile.write(body)

    def do_GET(self):
        if urlparse(self.path).path == "/power-status":
            return self.send_json(power_state)
        return super().do_GET()

    def do_POST(self):
        url = urlparse(self.path)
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
        if url.path != "/screen":
            self.send_response(404)
            self.end_headers()
            return
        on = (parse_qs(url.query).get("on") or ["1"])[0] != "0"
        ok = set_screen(on)
        self.send_response(204 if ok else 501)
        self.end_headers()


directory = sys.argv[1]
server = http.server.ThreadingHTTPServer(("127.0.0.1", 8080), functools.partial(Handler, directory=directory))
server.serve_forever()
