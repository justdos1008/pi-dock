#!/usr/bin/env python3
"""Adds or updates one Mac in the dock's settings file (~/pi-dock/www/config.js).

install.sh pipes the Mac's entry in as JSON on stdin. Macs already listed are kept,
so installing on a second Mac adds it to the dock instead of replacing the first."""
import json
import os
import re
import shutil
import sys

path = os.path.expanduser("~/pi-dock/www/config.js")
macs = []
if os.path.exists(path):
    text = open(path).read()
    match = re.search(r"window\.DOCK_MACS\s*=\s*(\[.*\])\s*;?", text, re.S)
    if match:
        try:
            macs = json.loads(match.group(1))
        except ValueError:
            shutil.copy(path, path + ".bak")
            print("Existing config.js wasn't in the expected format; saved a copy as config.js.bak")
            macs = []

entry = json.load(sys.stdin)

# Work-safe Macs connect out to this Pi's hub, so the dock reaches them through the
# Pi's own page server (/mac/<id>), and the hub needs their id and token.
hub = entry.pop("hub", None)
if hub:
    hub_path = os.path.expanduser("~/pi-dock/hub.json")
    try:
        with open(hub_path) as f:
            hub_macs = json.load(f)
    except (OSError, ValueError):
        hub_macs = {}
    hub_macs[hub["id"]] = {"name": entry["name"], "token": hub["token"]}
    with open(hub_path, "w") as f:
        json.dump(hub_macs, f, indent=2)
    os.chmod(hub_path, 0o600)
    entry["urls"] = ["/mac/" + hub["id"]]
    entry["token"] = hub["id"]  # identifies the entry; the real secret stays in hub.json
# The token identifies a Mac (it stays the same if you reinstall on that Mac).
# Update it in place so it keeps its spot in the dock's switcher, or add it at the end.
for i, m in enumerate(macs):
    if m.get("token") == entry["token"]:
        macs[i] = entry
        break
else:
    macs.append(entry)

os.makedirs(os.path.dirname(path), exist_ok=True)
with open(path, "w") as f:
    f.write("// Macs this dock can control. Managed by install.sh (one entry per Mac).\n")
    f.write("window.DOCK_MACS = " + json.dumps(macs, indent=2) + ";\n")
os.chmod(path, 0o600)
print("Macs on this dock: " + ", ".join(m["name"] for m in macs))
