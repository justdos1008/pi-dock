#!/usr/bin/env python3
"""Serves the dock page on this Pi only, and tells the browser never to cache it,
so updates show up as soon as the page reloads.

Also lets the dock page switch the Pi's screen on and off (POST /screen?on=1 or 0).
It only listens on 127.0.0.1, so nothing else on the network can reach it."""
import functools
import http.server
import shutil
import subprocess
import sys
from urllib.parse import parse_qs, urlparse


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

    def do_POST(self):
        url = urlparse(self.path)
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
