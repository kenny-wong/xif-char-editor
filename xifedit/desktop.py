"""The editor as a desktop app: its own window (Edge WebView2, built into Windows 10/11), no browser.

The window shows the same page as the web version. Behind it the same small server runs on 127.0.0.1 at a free port
only this window knows the token of. Closing the window stops the server, and the database too if the app started it.

The world folder (XI Forever Offline, the one with config.json) is found by itself: the --kit option, the folder chosen
last time, the folder the app sits in (or one above it), or <drive>:\\XIForeverOffline. If none fits, the window asks.
"""
import argparse
import os
import string
import sys
import threading
import traceback

from . import appsettings, own
from .appsettings import APP_DIR
from .db import EditorError, load_config
from .server import make_server
from .service import Service
from .update import Updater

APP_NAME = "XI Forever Character Editor"
WEBVIEW2_URL = "https://developer.microsoft.com/microsoft-edge/webview2/"


# ----------------------------------------------------------------- the world folder
def kit_problem(path):
    """Why this is not an XI Forever Offline folder ("" = it is one): the launcher's config.json and backup code are
    in it, and the server's scripts are where config.json's server_dir says (the launcher's setup lets a player put the
    server in any folder, tekdelorean 2026-12-06), or in its own server folder when config.json names none."""
    if not path or not os.path.isdir(path):
        return "that folder isn't there"
    if not os.path.isfile(os.path.join(path, "config.json")):
        return "there is no config.json in it"
    if not os.path.isfile(os.path.join(path, "launcher_passport.py")):
        return "there is no launcher_passport.py in it (a launcher older than this editor?)"
    try:
        server = load_config(path).get("server_dir") or os.path.join(path, "server")
    except EditorError as e:
        return str(e)
    if not os.path.isdir(os.path.join(server, "scripts")):
        return f"its config.json puts the game server in {server}, and there is no scripts folder there"
    return ""


def is_kit(path):
    return not kit_problem(path)


def kit_in(path):
    """The world folder the player picked: that folder, or the one inside it (an unzipped "XI Forever Offline" folder
    sits inside a folder of the same name). None if neither is one."""
    if is_kit(path):
        return path
    try:
        inner = [os.path.join(path, d) for d in os.listdir(path) if os.path.isdir(os.path.join(path, d))]
    except OSError:
        return None
    return next((d for d in inner if is_kit(d)), None)


def remember_kit(path):
    appsettings.put("kit", path)


def find_kit(given=None):
    if given:
        return given if is_kit(given) else None
    here = os.path.dirname(os.path.abspath(sys.executable if getattr(sys, "frozen", False) else sys.argv[0]))
    candidates = [os.environ.get("XIF_KIT"), appsettings.get("kit")]
    for _ in range(3):                                   # the app's own folder and a few above it
        candidates.append(here)
        here = os.path.dirname(here)
    candidates += [f"{d}:\\XIForeverOffline" for d in string.ascii_uppercase[2:]]
    return next((c for c in candidates if is_kit(c)), None)


# ----------------------------------------------------------------- the app
CHOOSE_PAGE = """<!DOCTYPE html><html><head><meta charset="utf-8"><style>
body { margin: 0; height: 100vh; display: flex; align-items: center; justify-content: center; background: #12151c;
       color: #e6e8ee; font: 14px "Segoe UI", system-ui, sans-serif; }
.box { max-width: 520px; padding: 26px 30px; background: #1a1f29; border: 1px solid #2e3547; border-radius: 10px; }
.by { margin: -8px 0 12px; font-size: 12px; color: #8d95a8; }
h1 { margin: 0 0 12px; font-size: 19px; color: #d6b45c; } p { line-height: 1.5; color: #b8bfcf; }
button { font: inherit; padding: 7px 16px; border-radius: 6px; border: 1px solid #d6b45c; background: #5a4a1e;
         color: #fff3cf; font-weight: 600; cursor: pointer; } .err { color: #ffb3b3; }
</style></head><body><div class="box">
<h1>XI Forever Character Editor</h1>
<p class="by">by __AUTHOR__</p>
<p>Where is your <b>XI Forever Offline</b> folder? It is the one the launcher lives in, with
<code>config.json</code> and the <code>server</code> folder inside.</p>
<p id="err" class="err">__ERROR__</p>
<button onclick="pywebview.api.choose().then(e => { if (e) document.getElementById('err').textContent = e; })">Choose folder…</button>
</div></body></html>"""


class PageApi:
    """All the window's page may call (pywebview.api.*): just the folder picker. Names starting with _ stay hidden."""

    def __init__(self, app):
        self._app = app

    def choose(self):
        return self._app.choose()


class App:
    def __init__(self, kit=None, db_port=None, backup_dir=None):
        self.db_port, self.backup_dir = db_port, backup_dir
        self.service = self.httpd = self.window = None
        self.given = kit
        self.kit = find_kit(kit)
        self.updater = Updater(appsettings.get, appsettings.put, on_ready=self.quit_for_update, log_dir=APP_DIR)

    def quit_for_update(self):
        """The update helper waits for this process to end: close the window (the server and database follow)."""
        if self.window:
            self.window.destroy()

    def choose(self):
        """Folder picker. Returns an error to show, or "" once the editor is open."""
        import webview
        picked = self.window.create_file_dialog(webview.FOLDER_DIALOG)
        if not picked:
            return ""
        picked = picked[0] if isinstance(picked, (list, tuple)) else picked
        path = kit_in(picked)
        if not path:
            print(f"Chose {picked}: {kit_problem(picked)}", flush=True)
            return f"{picked} is not an XI Forever Offline folder: {kit_problem(picked)}."
        err = self.open(path)
        if err:
            return err
        remember_kit(path)
        self.window.load_url(self.url)
        return ""

    def open(self, kit):
        """Starts the editor's server for a world folder. Returns an error, or None."""
        try:
            service = Service(kit, port=self.db_port, backup_dir=self.backup_dir)
        except EditorError as e:
            return str(e)
        self.close_server()
        self.service, self.kit = service, kit
        self.httpd, self.url = make_server(service, 0, self.updater)
        service.start_tracking()                # when items come into the bags (itemtimes)
        service.start_watching()                # the in-game halves put into the world while it is stopped
        threading.Thread(target=self.httpd.serve_forever, name="editor-server", daemon=True).start()
        return None

    def close_server(self):
        if self.httpd:
            self.httpd.shutdown()
            self.httpd.server_close()
            self.httpd = None
        if self.service:
            self.service.stop_tracking()
            self.service.stop_watching()
            try:
                self.service.db.stop_if_started()
            except Exception:
                traceback.print_exc()
            self.service = None

    def run(self):
        import webview
        title = f"{APP_NAME} {own.LABEL}"
        error = self.open(self.kit) if self.kit else (
            f"{self.given} is not an XI Forever Offline folder: {kit_problem(self.given)}." if self.given
            else "I couldn't find it by myself.")
        if error is None:
            self.window = webview.create_window(title, self.url, width=1400, height=900, min_size=(900, 600),
                                                background_color="#12151c", js_api=PageApi(self))
        else:
            page = CHOOSE_PAGE.replace("__ERROR__", _html(error)).replace("__AUTHOR__", __author__)
            self.window = webview.create_window(title, html=page, width=760, height=520, background_color="#12151c",
                                                js_api=PageApi(self))
        try:
            webview.start(gui="edgechromium", private_mode=False,
                          storage_path=os.path.join(APP_DIR, "webview"))
        finally:
            self.close_server()


def _html(text):
    return str(text).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def _log_to_file():
    """A windowed app has no console: keep its messages in %LOCALAPPDATA%\\XIForeverCharEditor\\editor.log."""
    if sys.stdout is not None and sys.stderr is not None:
        return
    os.makedirs(APP_DIR, exist_ok=True)
    log = open(os.path.join(APP_DIR, "editor.log"), "a", encoding="utf-8", buffering=1)
    sys.stdout = sys.stderr = log


def _unblock_own_files():
    """Unzipped with Windows' own Extract All, every file of the app keeps the zip's "downloaded from the internet"
    mark (the Zone.Identifier stream), and .NET then refuses the DLL the window needs ("Failed to resolve
    Python.Runtime.Loader.Initialize"). Clears that mark from the app's own folder, as Properties > Unblock would."""
    if not getattr(sys, "frozen", False):
        return 0
    cleared = 0
    for root, _, files in os.walk(os.path.dirname(os.path.abspath(sys.executable))):
        for name in files:
            try:
                os.remove(os.path.join(root, name) + ":Zone.Identifier")
                cleared += 1
            except OSError:
                pass                                       # no mark (or not NTFS): nothing to clear
    if cleared:
        print(f"Cleared the downloaded-file mark from {cleared} of the editor's files.")
    return cleared


def _message(text):
    try:
        import ctypes
        ctypes.windll.user32.MessageBoxW(None, text, APP_NAME, 0x10)
    except Exception:
        print(text)


def main(argv=None):
    _log_to_file()
    ap = argparse.ArgumentParser(description=f"{APP_NAME} (desktop window)")
    ap.add_argument("--kit", default=None, help="XI Forever Offline folder (default: found by itself, or asked)")
    ap.add_argument("--db-port", type=int, default=None, help="database port (default: the world's, from config.json)")
    ap.add_argument("--backup-dir", default=None, help="where backups go (default: <kit>\\backups)")
    args = ap.parse_args(argv)
    _unblock_own_files()
    try:
        App(args.kit, args.db_port, args.backup_dir).run()
    except Exception as e:
        traceback.print_exc()
        text = f"The editor could not open its window:\n\n{type(e).__name__}: {e}"
        if "webview2" in str(e).lower() or "edgechromium" in str(e).lower() or "clr" in str(e).lower():
            text += f"\n\nIt needs Microsoft Edge WebView2 (part of Windows 10/11): {WEBVIEW2_URL}"
        if "python.runtime" in str(e).lower():
            text += ("\n\nWindows may be blocking the downloaded files: right-click the zip, choose Properties, tick "
                     "Unblock, then unzip it again.")
        _message(text)
        return 1
    return 0
