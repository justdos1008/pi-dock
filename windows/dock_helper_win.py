#!/usr/bin/env python3
"""Pi Dock helper for Windows (full mode: apps + browser tabs).

Serves the same small web API as the Mac full-mode helper (mac/dock_helper.py), so the
Pi's dock works with it unchanged:

  * Apps come from Windows itself (the visible top-level windows, grouped by program),
    using the Win32 API through ctypes. Open = restore + bring to front, Hide = minimize,
    Quit = ask the app's windows to close (it can still ask to save your work).
  * Browser tabs come from the Pi Dock extension in Opera/Chrome (windows/extension).
    The extension talks to this helper on 127.0.0.1 only, with its own token, and runs
    the tab actions (switch, reload, duplicate, new tab, close...) inside the browser.

Python standard library only.
"""
import ctypes
import json
import ntpath  # Windows paths, used explicitly so the code reads the same anywhere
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
APPDATA = os.environ.get("APPDATA") or os.path.expanduser("~")
CONFIG_DIR = os.path.join(APPDATA, "pi-dock")
CONFIG_PATH = os.path.join(CONFIG_DIR, "config.json")
ICON_DIR = os.path.join(os.environ.get("LOCALAPPDATA") or CONFIG_DIR, "pi-dock", "icons")
LOG_PATH = os.path.join(CONFIG_DIR, "pi-dock.log")
ID_RE = re.compile(r"^[A-Za-z0-9.\-_]+$")
TAB_ACTIONS = {"open", "reload", "close", "close-others", "close-right", "duplicate", "new-tab", "copy-url"}
BROWSER_EXE = {"opera": "opera.exe", "chrome": "chrome.exe", "edge": "msedge.exe"}
BROWSER_STALE = 70     # seconds without hearing from a browser's extension before its tabs are dropped
# Tidier names for programs whose own description is long or odd (lower-case keys)
NAME_FIXES = {
    "opera gx internet browser": "Opera GX", "opera internet browser": "Opera",
    "windows explorer": "File Explorer", "windows terminal host": "Terminal",
    "steam client webhelper": "Steam", "steam client bootstrapper": "Steam",
    "microsoft edge": "Edge",
}
NO_WINDOW = 0x08000000  # CREATE_NO_WINDOW: don't flash a console for helper subprocesses


def log(*args):
    line = time.strftime("%H:%M:%S ") + " ".join(str(a) for a in args)
    try:
        os.makedirs(CONFIG_DIR, exist_ok=True)
        with open(LOG_PATH, "a", encoding="utf-8") as f:
            f.write(line + "\n")
    except OSError:
        pass
    if sys.stdout:
        print(line, flush=True)


def load_config():
    os.makedirs(CONFIG_DIR, exist_ok=True)
    cfg = {}
    if os.path.exists(CONFIG_PATH):
        with open(CONFIG_PATH, encoding="utf-8-sig") as f:  # PowerShell may add a BOM
            cfg = json.load(f)
    changed = False
    defaults = {
        "token": secrets.token_urlsafe(18),       # the Pi must send this
        "ext_token": secrets.token_urlsafe(18),   # the browser extension must send this
        "port": 8765,
        "hidden_apps": [],
        "allowed_clients": [],                    # optional: only accept these IPs (e.g. the Pi's)
    }
    for key, value in defaults.items():
        if key not in cfg:
            cfg[key] = value
            changed = True
    if changed:
        with open(CONFIG_PATH, "w", encoding="utf-8") as f:
            json.dump(cfg, f, indent=2)
    return cfg


# =============================================================== Windows (Win32 via ctypes)

class Win:
    """Everything that talks to Windows. Kept in one place so it's easy to review."""

    def __init__(self):
        from ctypes import wintypes as w
        self.w = w
        self.user32 = ctypes.WinDLL("user32", use_last_error=True)
        self.kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        self.version = ctypes.WinDLL("version")
        try:
            self.dwmapi = ctypes.WinDLL("dwmapi")
        except OSError:
            self.dwmapi = None
        u, k = self.user32, self.kernel32
        self.EnumProc = ctypes.WINFUNCTYPE(w.BOOL, w.HWND, w.LPARAM)
        u.EnumWindows.argtypes = [self.EnumProc, w.LPARAM]
        u.EnumChildWindows.argtypes = [w.HWND, self.EnumProc, w.LPARAM]
        for name, args, res in [
            ("IsWindowVisible", [w.HWND], w.BOOL), ("IsIconic", [w.HWND], w.BOOL),
            ("GetWindow", [w.HWND, w.UINT], w.HWND), ("GetWindowLongW", [w.HWND, ctypes.c_int], ctypes.c_long),
            ("GetWindowTextLengthW", [w.HWND], ctypes.c_int),
            ("GetWindowTextW", [w.HWND, w.LPWSTR, ctypes.c_int], ctypes.c_int),
            ("GetClassNameW", [w.HWND, w.LPWSTR, ctypes.c_int], ctypes.c_int),
            ("GetWindowThreadProcessId", [w.HWND, ctypes.POINTER(w.DWORD)], w.DWORD),
            ("GetForegroundWindow", [], w.HWND), ("ShowWindow", [w.HWND, ctypes.c_int], w.BOOL),
            ("ShowWindowAsync", [w.HWND, ctypes.c_int], w.BOOL),
            ("SetForegroundWindow", [w.HWND], w.BOOL), ("BringWindowToTop", [w.HWND], w.BOOL),
            ("PostMessageW", [w.HWND, w.UINT, w.WPARAM, w.LPARAM], w.BOOL),
            ("keybd_event", [w.BYTE, w.BYTE, w.DWORD, ctypes.c_void_p], None),
            ("OpenClipboard", [w.HWND], w.BOOL), ("EmptyClipboard", [], w.BOOL),
            ("SetClipboardData", [w.UINT, w.HANDLE], w.HANDLE), ("CloseClipboard", [], w.BOOL),
        ]:
            fn = getattr(u, name)
            fn.argtypes, fn.restype = args, res
        for name, args, res in [
            ("OpenProcess", [w.DWORD, w.BOOL, w.DWORD], w.HANDLE), ("CloseHandle", [w.HANDLE], w.BOOL),
            ("QueryFullProcessImageNameW", [w.HANDLE, w.DWORD, w.LPWSTR, ctypes.POINTER(w.DWORD)], w.BOOL),
            ("GlobalAlloc", [w.UINT, ctypes.c_size_t], w.HGLOBAL), ("GlobalLock", [w.HGLOBAL], ctypes.c_void_p),
            ("GlobalUnlock", [w.HGLOBAL], w.BOOL),
        ]:
            fn = getattr(k, name)
            fn.argtypes, fn.restype = args, res
        self.version.GetFileVersionInfoSizeW.argtypes = [w.LPCWSTR, ctypes.POINTER(w.DWORD)]
        self.version.GetFileVersionInfoW.argtypes = [w.LPCWSTR, w.DWORD, w.DWORD, ctypes.c_void_p]
        self.version.VerQueryValueW.argtypes = [ctypes.c_void_p, w.LPCWSTR, ctypes.POINTER(ctypes.c_void_p),
                                                ctypes.POINTER(w.UINT)]
        self.names = {}  # exe path -> friendly name (cached)

    # ---------- reading windows
    def _text(self, fn, hwnd, size=512):
        buf = ctypes.create_unicode_buffer(size)
        fn(hwnd, buf, size)
        return buf.value

    def _cloaked(self, hwnd):
        if not self.dwmapi:
            return False
        val = ctypes.c_int(0)
        self.dwmapi.DwmGetWindowAttribute(hwnd, 14, ctypes.byref(val), ctypes.sizeof(val))  # DWMWA_CLOAKED
        return val.value != 0

    def _exe(self, pid):
        h = self.kernel32.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
        if not h:
            return None
        try:
            size = self.w.DWORD(1024)
            buf = ctypes.create_unicode_buffer(1024)
            if self.kernel32.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(size)):
                return buf.value
        finally:
            self.kernel32.CloseHandle(h)
        return None

    def window_pid(self, hwnd):
        pid = self.w.DWORD()
        self.user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        return pid.value

    def store_app_exe(self, frame):
        """A Microsoft Store app's window is hosted by ApplicationFrameHost.exe; the real app
        (e.g. SystemSettings.exe) owns a child window inside it. Returns that app's exe."""
        host_pid, found = self.window_pid(frame), []

        def cb(hwnd, _):
            pid = self.window_pid(hwnd)
            if pid != host_pid:
                exe = self._exe(pid)
                if exe:
                    found.append(exe)
                    return False
            return True

        self.user32.EnumChildWindows(frame, self.EnumProc(cb), 0)
        return found[0] if found else None

    def friendly_name(self, exe):
        """The program's own name (its FileDescription), e.g. "Google Chrome" for chrome.exe."""
        if exe in self.names:
            return self.names[exe]
        name = ntpath.splitext(ntpath.basename(exe))[0]
        try:
            size = self.version.GetFileVersionInfoSizeW(exe, None)
            if size:
                data = ctypes.create_string_buffer(size)
                if self.version.GetFileVersionInfoW(exe, 0, size, data):
                    ptr, length = ctypes.c_void_p(), self.w.UINT()
                    if self.version.VerQueryValueW(data, "\\VarFileInfo\\Translation",
                                                   ctypes.byref(ptr), ctypes.byref(length)) and length.value >= 4:
                        lang, cp = ctypes.cast(ptr, ctypes.POINTER(ctypes.c_uint16 * 2)).contents
                        key = "\\StringFileInfo\\%04x%04x\\FileDescription" % (lang, cp)
                        if self.version.VerQueryValueW(data, key, ctypes.byref(ptr), ctypes.byref(length)) \
                                and length.value > 1:
                            desc = ctypes.wstring_at(ptr, length.value - 1).strip()
                            if desc:
                                name = desc
        except Exception:
            pass
        name = NAME_FIXES.get(name.lower(), name)
        self.names[exe] = name
        return name

    def windows(self):
        """Top-level windows that show on the taskbar: [(hwnd, title, exe, minimized)]."""
        found = []

        def cb(hwnd, _):
            if not self.user32.IsWindowVisible(hwnd) or self.user32.GetWindow(hwnd, 4):  # GW_OWNER
                return True
            ex = self.user32.GetWindowLongW(hwnd, -20)  # GWL_EXSTYLE
            if ex & 0x80 and not ex & 0x40000:  # WS_EX_TOOLWINDOW without WS_EX_APPWINDOW
                return True
            if self.user32.GetWindowTextLengthW(hwnd) == 0 or self._cloaked(hwnd):
                return True
            if self._text(self.user32.GetClassNameW, hwnd, 256) in ("Progman", "Shell_TrayWnd", "WorkerW"):
                return True
            pid = self.w.DWORD()
            self.user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
            exe = self._exe(pid.value)
            if exe:
                found.append((hwnd, self._text(self.user32.GetWindowTextW, hwnd), exe,
                              bool(self.user32.IsIconic(hwnd))))
            return True

        self.user32.EnumWindows(self.EnumProc(cb), 0)
        return found

    def foreground(self):
        return self.user32.GetForegroundWindow()

    # ---------- doing things
    def bring_to_front(self, hwnd):
        if self.user32.IsIconic(hwnd):
            self.user32.ShowWindow(hwnd, 9)  # SW_RESTORE
        # Windows only lets the app the user last used take focus. A quick Alt key press
        # counts as "the user did something", which lets us switch to the window.
        self.user32.keybd_event(0x12, 0, 0, None)       # Alt down
        self.user32.keybd_event(0x12, 0, 0x0002, None)  # Alt up
        self.user32.SetForegroundWindow(hwnd)
        self.user32.BringWindowToTop(hwnd)

    def minimize(self, hwnd):
        # Same as clicking the window's own minimize button. Apps with custom title bars
        # (Chrome, Xbox, Store apps) handle this reliably; ShowWindow is the fallback.
        self.user32.PostMessageW(hwnd, 0x0112, 0xF020, 0)  # WM_SYSCOMMAND, SC_MINIMIZE
        for _ in range(6):
            time.sleep(0.05)
            if self.user32.IsIconic(hwnd):
                return True
        self.user32.ShowWindowAsync(hwnd, 6)  # SW_MINIMIZE
        time.sleep(0.15)
        if not self.user32.IsIconic(hwnd):
            self.user32.ShowWindowAsync(hwnd, 11)  # SW_FORCEMINIMIZE
            time.sleep(0.15)
        return bool(self.user32.IsIconic(hwnd))

    def close(self, hwnd):
        self.user32.PostMessageW(hwnd, 0x0010, 0, 0)  # WM_CLOSE: the normal "close window" request

    def set_clipboard(self, text):
        data = (text + "\0").encode("utf-16-le")
        h = self.kernel32.GlobalAlloc(0x0002, len(data))  # GMEM_MOVEABLE
        p = self.kernel32.GlobalLock(h)
        ctypes.memmove(p, data, len(data))
        self.kernel32.GlobalUnlock(h)
        for _ in range(10):
            if self.user32.OpenClipboard(None):
                break
            time.sleep(0.05)
        else:
            raise RuntimeError("clipboard busy")
        try:
            self.user32.EmptyClipboard()
            self.user32.SetClipboardData(13, h)  # CF_UNICODETEXT
        finally:
            self.user32.CloseClipboard()


def app_id_for(exe, title):
    base = ntpath.basename(exe).lower()
    if base == "applicationframehost.exe":  # Microsoft Store apps share this host; use the title
        return "uwp." + re.sub(r"[^A-Za-z0-9._-]", "_", title)[:60]
    return re.sub(r"[^A-Za-z0-9._-]", "_", base)


def package_logo(exe):
    """For a Microsoft Store / packaged app: the app's own logo PNG from its AppxManifest."""
    folder = ntpath.dirname(exe)
    for _ in range(4):
        manifest = ntpath.join(folder, "AppxManifest.xml")
        if os.path.exists(manifest):
            break
        folder = ntpath.dirname(folder)
    else:
        return None
    try:
        with open(manifest, encoding="utf-8-sig", errors="replace") as f:
            xml = f.read()
    except OSError:
        return None
    base = ntpath.basename(exe).lower()
    logo = None
    for m in re.finditer(r"<Application\b(.*?)</Application>", xml, re.S | re.I):
        if re.search(r'Executable="([^"]*)"', m.group(1)) and \
                ntpath.basename(re.search(r'Executable="([^"]*)"', m.group(1)).group(1)).lower() == base:
            logo = re.search(r'Square44x44Logo="([^"]+)"', m.group(1))
            break
    logo = logo or re.search(r'Square44x44Logo="([^"]+)"', xml) or re.search(r'Square150x150Logo="([^"]+)"', xml)
    if not logo:
        return None
    rel = logo.group(1).replace("/", ntpath.sep).replace("\\", ntpath.sep)
    d = ntpath.join(folder, ntpath.dirname(rel))
    stem, ext = ntpath.splitext(ntpath.basename(rel))
    try:
        names = [n for n in os.listdir(d) if n.lower().startswith(stem.lower()) and n.lower().endswith(ext.lower())]
    except OSError:
        return None

    def score(n):
        q = n[len(stem):].lower()
        size = re.search(r"targetsize-(\d+)", q)
        scale = re.search(r"scale-(\d+)", q)
        if "contrast" in q:
            return 99999
        if size:  # icon-sized art; unplated = no coloured tile behind it, looks best on the dock
            return abs(int(size.group(1)) - 64) - (50 if "unplated" in q else 0)
        if scale:
            return 1000 + abs(int(scale.group(1)) - 200)
        return 2000
    names.sort(key=score)
    return ntpath.join(d, names[0]) if names else None


def make_icon(app_id, exe):
    """The program's icon as a PNG, made once and cached."""
    os.makedirs(ICON_DIR, exist_ok=True)
    out = os.path.join(ICON_DIR, app_id + ".png")
    if not os.path.exists(out):
        logo = package_logo(exe)
        if logo:
            with open(logo, "rb") as src, open(out, "wb") as dst:
                dst.write(src.read())
    if not os.path.exists(out):
        script = ("Add-Type -AssemblyName System.Drawing;"
                  "$i=[System.Drawing.Icon]::ExtractAssociatedIcon($env:PD_EXE);"
                  "$i.ToBitmap().Save($env:PD_OUT,[System.Drawing.Imaging.ImageFormat]::Png)")
        subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", script],
                       env={**os.environ, "PD_EXE": exe, "PD_OUT": out},
                       capture_output=True, timeout=20, creationflags=NO_WINDOW)
    with open(out, "rb") as f:
        return f.read()


# =============================================================== state

class Dock:
    def __init__(self, cfg, win):
        self.cfg, self.win = cfg, win
        self.lock = threading.Lock()
        self.apps = {}       # app id -> {"name", "exe", "hwnds": [...], "minimized": bool}
        self.browsers = {}   # "opera"/"chrome" -> {"name", "tabs", "seen", "queue", "cond"}
        self.store_exes = {}  # Store app id -> its real exe (remembered, since a minimized
                              # Store app can drop out of its frame window)

    def scan_apps(self):
        hidden = {h.lower() for h in self.cfg.get("hidden_apps", [])}
        apps, front = {}, self.win.foreground()
        front_id = None
        for hwnd, title, exe, minimized in self.win.windows():
            aid = app_id_for(exe, title)
            if aid.startswith("uwp."):
                name = title
                real = self.win.store_app_exe(hwnd)
                if real:
                    self.store_exes[aid] = real
                exe = self.store_exes.get(aid, exe)
            else:
                name = self.win.friendly_name(exe)
            if name.lower() in hidden:
                continue
            a = apps.setdefault(aid, {"name": name, "exe": exe, "hwnds": [], "minimized": True})
            a["hwnds"].append(hwnd)
            a["minimized"] = a["minimized"] and minimized
            if hwnd == front:
                front_id = aid
        with self.lock:
            self.apps = apps
        return apps, front_id

    def browser(self, bid):
        with self.lock:
            if bid not in self.browsers:
                self.browsers[bid] = {"name": bid.title(), "tabs": [], "seen": 0.0, "queue": [],
                                      "cond": threading.Condition()}
            return self.browsers[bid]

    def state(self):
        apps, front_id = self.scan_apps()
        app_list = [{"name": a["name"], "bundleId": aid, "active": aid == front_id,
                     "hidden": a["minimized"]} for aid, a in apps.items()]
        app_list.sort(key=lambda a: a["name"].lower())

        tabs, live, now = [], [], time.time()
        for bid in ("opera", "chrome", "edge"):
            b = self.browsers.get(bid)
            if not b or now - b["seen"] > BROWSER_STALE:
                continue
            live.append(bid)
            for t in b["tabs"]:
                tabs.append({**t, "browser": bid, "browserName": b["name"]})
        running = {ntpath.basename(a["exe"]).lower() for a in apps.values()}
        missing = [n for bid, exe in BROWSER_EXE.items() if exe in running and bid not in live
                   for n in [{"opera": "Opera", "chrome": "Chrome", "edge": "Edge"}[bid]]]
        hint = None
        if missing:
            hint = ("To show %s tabs, add the Pi Dock extension to %s (see the README)."
                    % (" and ".join(missing), " and ".join(missing)))
        return {"apps": app_list, "tabs": tabs, "tabsEnabled": True, "platform": "windows",
                "chromeRunning": bool(live), "chromeId": live[0] if live else None, "chromeError": hint}

    def find_tab(self, bid, tab_id):
        b = self.browsers.get(bid)
        return next((t for t in (b["tabs"] if b else []) if t["tabId"] == str(tab_id)), None)

    def front_browser_later(self, bid, title):
        """After the extension switches tabs, make sure the browser window is in front."""
        def go():
            time.sleep(0.35)
            exe = BROWSER_EXE.get(bid)
            wins = [w for w in self.win.windows() if ntpath.basename(w[2]).lower() == exe]
            pick = next((w for w in wins if title and w[1].startswith(title[:40])), wins[0] if wins else None)
            if pick:
                self.win.bring_to_front(pick[0])
        threading.Thread(target=go, daemon=True).start()


# =============================================================== web API

def make_handler(cfg, dock):
    token, ext_token = cfg["token"], cfg["ext_token"]

    class Handler(BaseHTTPRequestHandler):
        server_version = "PiDock/1.0"

        def log_message(self, *args):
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

        def body(self, limit=200_000):
            length = int(self.headers.get("Content-Length") or 0)
            if length > limit:
                raise ValueError("too large")
            return json.loads(self.rfile.read(length) or b"{}")

        # The Pi: token in the URL, optional IP allowlist
        def pi_ok(self, q):
            allowed = cfg.get("allowed_clients") or []
            if allowed and self.client_address[0] not in allowed:
                return False
            return secrets.compare_digest((q.get("t") or [""])[0], token)

        # The browser extension: this PC only, with its own token
        def ext_ok(self):
            return self.client_address[0] == "127.0.0.1" and \
                secrets.compare_digest(self.headers.get("X-Ext-Token", ""), ext_token)

        def do_OPTIONS(self):
            self.send_response(204)
            self.cors()
            self.end_headers()

        def do_GET(self):
            url = urlparse(self.path)
            q = parse_qs(url.query)
            try:
                if url.path == "/ext/wait":
                    if not self.ext_ok():
                        return self.reply(401, {"error": "bad token"})
                    bid = (q.get("browser") or [""])[0]
                    if bid not in BROWSER_EXE:
                        return self.reply(400, {"error": "bad browser"})
                    b = dock.browser(bid)
                    b["seen"] = time.time()
                    with b["cond"]:
                        b["cond"].wait_for(lambda: b["queue"], timeout=20)
                        commands, b["queue"] = b["queue"], []
                    b["seen"] = time.time()
                    return self.reply(200, {"commands": commands})

                if not self.pi_ok(q):
                    return self.reply(401, {"error": "bad token"})
                if url.path == "/api/ping":
                    return self.reply(200, {"ok": True, "name": cfg.get("name") or socket.gethostname()})
                if url.path == "/api/state":
                    return self.reply(200, dock.state())
                if url.path == "/api/icon":
                    aid = (q.get("id") or [""])[0]
                    app = dock.apps.get(aid)
                    if not ID_RE.match(aid) or not app or \
                            ntpath.basename(app["exe"]).lower() == "applicationframehost.exe":
                        return self.reply(404, {"error": "no icon"})
                    return self.reply(200, make_icon(aid, app["exe"]), "image/png", "max-age=86400")
                return self.reply(404, {"error": "not found"})
            except Exception as e:
                log("GET", url.path, "failed:", e)
                return self.reply(500, {"error": str(e)})

        def do_POST(self):
            url = urlparse(self.path)
            q = parse_qs(url.query)
            try:
                if url.path == "/ext/tabs":
                    if not self.ext_ok():
                        return self.reply(401, {"error": "bad token"})
                    bid = (q.get("browser") or [""])[0]
                    if bid not in BROWSER_EXE:
                        return self.reply(400, {"error": "bad browser"})
                    data = self.body(2_000_000)
                    b = dock.browser(bid)
                    b["name"] = str(data.get("name") or bid.title())[:20]
                    b["tabs"] = [{"windowId": str(t.get("windowId")), "windowOrder": int(t.get("windowOrder", 0)),
                                  "tabId": str(t.get("tabId")), "title": str(t.get("title", ""))[:300],
                                  "url": str(t.get("url", ""))[:2000], "active": bool(t.get("active"))}
                                 for t in data.get("tabs", [])][:500]
                    b["seen"] = time.time()
                    return self.reply(200, {"ok": True})

                if not self.pi_ok(q):
                    return self.reply(401, {"error": "bad token"})
                if url.path not in ("/api/activate", "/api/app-action", "/api/tab-action"):
                    return self.reply(404, {"error": "not found"})
                body = self.body(10_000)

                if url.path == "/api/app-action" or body.get("type") == "app":
                    aid = str(body.get("bundleId") or "")
                    app = dock.apps.get(aid)
                    if not app:
                        dock.scan_apps()
                        app = dock.apps.get(aid)
                    if not app:
                        return self.reply(404, {"error": "app not running"})
                    action = body.get("action", "open") if url.path == "/api/app-action" else "open"
                    log("app", action, aid, len(app["hwnds"]), "window(s)")
                    for hwnd in (app["hwnds"] if action != "open" else app["hwnds"][:1]):
                        if action == "open":
                            dock.win.bring_to_front(hwnd)
                        elif action == "hide":
                            if not dock.win.minimize(hwnd):
                                log("minimize did not take:", aid, hwnd)
                        elif action == "quit":
                            dock.win.close(hwnd)
                        else:
                            return self.reply(400, {"error": "bad action"})
                    return self.reply(200, {"ok": True})

                # Tabs: hand the action to the browser's extension
                bid = str(body.get("browser") or "")
                if bid not in BROWSER_EXE:
                    return self.reply(400, {"error": "bad browser"})
                action = body.get("action", "open") if url.path == "/api/tab-action" else "open"
                if action not in TAB_ACTIONS:
                    return self.reply(400, {"error": "bad action"})
                tab = dock.find_tab(bid, body.get("tabId"))
                if not tab:
                    return self.reply(404, {"error": "tab not found"})
                if action == "copy-url":
                    dock.win.set_clipboard(tab["url"])
                    return self.reply(200, {"ok": True})
                b = dock.browser(bid)
                with b["cond"]:
                    b["queue"] = (b["queue"] + [{"action": action, "windowId": tab["windowId"],
                                                  "tabId": tab["tabId"]}])[-20:]
                    b["cond"].notify_all()
                if action in ("open", "duplicate", "new-tab"):
                    dock.front_browser_later(bid, tab["title"] if action == "open" else "")
                return self.reply(200, {"ok": True})
            except Exception as e:
                log("POST", url.path, "failed:", e)
                return self.reply(500, {"error": str(e)})

    return Handler


def main():
    cfg = load_config()
    if "--print-config" in sys.argv:
        print(json.dumps({k: cfg[k] for k in ("token", "ext_token", "port")}))
        return
    win = Win()
    dock = Dock(cfg, win)
    if "--check" in sys.argv:
        s = dock.state()
        print(json.dumps({"apps": s["apps"]}, indent=2))
        return
    server = ThreadingHTTPServer(("0.0.0.0", cfg["port"]), make_handler(cfg, dock))
    server.daemon_threads = True
    log(f"Pi Dock helper running on port {cfg['port']}")
    server.serve_forever()


if __name__ == "__main__":
    main()
