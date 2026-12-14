"""The editor's local web server: 127.0.0.1 only, one page, a small JSON API.

Requests that change anything must carry the page's own token (handed out only inside the page) and come as JSON,
so another website open in the browser can't drive the editor.
"""
import argparse
import json
import os
import re
import secrets
import sys
import threading
import time
import traceback
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

from . import __author__, __version__, appsettings, own
from .character import EditError
from .db import DEFAULT_KIT, EditorError
from .service import Service
from .update import Updater, UpdateError

STATIC = os.path.join(os.path.dirname(os.path.abspath(__file__)), "static")
FACE_FILE = re.compile(r"^(Hm|Hf|Em|Ef|Tm|Tf|M|G)[1-8][ab]\.jpg$")
ICON_FILE = re.compile(r"^([0-9]{1,5})\.png$")
RESTARTED_ENV = "XIFEDIT_RESTARTED"           # set for a copy started by "Restart editor"
RESTART_WAIT = 20                             # seconds the old and new copies wait for each other
TYPES = {".html": "text/html; charset=utf-8", ".js": "text/javascript; charset=utf-8", ".css": "text/css; charset=utf-8"}


def make_handler(service, token, port, updater=None):
    updater = updater or Updater()
    allowed_hosts = {f"127.0.0.1:{port}", f"localhost:{port}"}

    class Handler(BaseHTTPRequestHandler):
        server_version = "XIFCharEditor"

        def log_message(self, fmt, *args):      # quiet console
            pass

        def _send(self, code, body, ctype="application/json; charset=utf-8"):
            data = body if isinstance(body, bytes) else json.dumps(body).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("X-Frame-Options", "DENY")
            self.end_headers()
            self.wfile.write(data)

        def _host_ok(self):
            return self.headers.get("Host", "") in allowed_hosts

        def do_GET(self):
            if not self._host_ok():
                return self._send(403, {"error": "wrong host"})
            url = urlparse(self.path)
            q = {k: v[0] for k, v in parse_qs(url.query).items()}
            if url.path in ("/", "/index.html"):
                with open(os.path.join(STATIC, "index.html"), "r", encoding="utf-8") as handle:
                    page = handle.read().replace("__TOKEN__", token).replace("__VERSION_LABEL__", own.LABEL).replace("__FULL__", own.FULL).replace("__AUTHOR__", __author__).replace("__VERSION__", __version__)
                return self._send(200, page.encode("utf-8"), TYPES[".html"])
            if url.path.startswith("/faces/"):          # the kit's character creation portraits (assets\faces)
                name = url.path[len("/faces/"):]
                if FACE_FILE.match(name):
                    path = os.path.join(service.db.kit, "assets", "faces", name)
                    if os.path.isfile(path):
                        with open(path, "rb") as handle:
                            return self._send(200, handle.read(), "image/jpeg")
                return self._send(404, {"error": "not found"})
            if url.path.startswith("/icons/"):          # item icons from the player's client (itemart)
                m = ICON_FILE.match(url.path[len("/icons/"):])
                pic = service.icon(int(m.group(1))) if m else None
                if pic:
                    self.send_response(200)
                    self.send_header("Content-Type", "image/png")
                    self.send_header("Content-Length", str(len(pic)))
                    self.send_header("Cache-Control", "max-age=86400")
                    self.send_header("X-Content-Type-Options", "nosniff")
                    self.end_headers()
                    self.wfile.write(pic)
                    return None
                return self._send(404, {"error": "not found"})
            if url.path.startswith("/static/"):
                name = os.path.basename(url.path)
                path = os.path.join(STATIC, name)
                ext = os.path.splitext(name)[1]
                if ext in TYPES and os.path.isfile(path):
                    with open(path, "rb") as handle:
                        return self._send(200, handle.read(), TYPES[ext])
                return self._send(404, {"error": "not found"})
            if self.headers.get("X-Editor-Token") != token:
                return self._send(403, {"error": "missing token"})
            routes = {
                "/api/status": lambda: service.status(),
                "/api/characters": lambda: service.characters(),
                "/api/catalog": lambda: service.catalog(),
                "/api/state": lambda: service.state(int(q["charid"])),
                "/api/items": lambda: service.search_items(q.get("q", "")),
                "/api/items/browse": lambda: service.browse_items(q),
                "/api/items/names": lambda: service.item_names(q.get("ids", "")),
                "/api/item": lambda: service.item_info(int(q["id"])),
                "/api/restarts": lambda: service.restarts(),
                "/api/update": lambda: updater.check(force=q.get("force") == "1"),
                "/api/ingame": lambda: service.ingame(),
            }
            return self._run(routes.get(url.path), url.path)

        def do_POST(self):
            if not self._host_ok() or self.headers.get("X-Editor-Token") != token or \
                    not self.headers.get("Content-Type", "").startswith("application/json"):
                return self._send(403, {"error": "refused"})
            try:
                length = min(int(self.headers.get("Content-Length", "0")), 2_000_000)
                body = json.loads(self.rfile.read(length) or b"{}")
            except ValueError:
                return self._send(400, {"error": "bad JSON"})
            routes = {
                "/api/plan": lambda: service.plan(int(body["charid"]), body.get("requests") or [], body.get("options")),
                "/api/apply": lambda: service.apply(int(body["charid"]), body.get("requests") or [], body.get("options")),
                "/api/restore": lambda: service.restore(int(body["charid"]), str(body["file"])),
                "/api/live-remove": lambda: service.live_remove(int(body["charid"]), body.get("items") or []),
                "/api/move": lambda: service.move_items(int(body["charid"]), body.get("items") or [], body.get("to")),
                "/api/stack": lambda: service.stack_bags(int(body["charid"]), body.get("bags") or []),
                "/api/live-give": lambda: service.live_give(int(body["charid"]), body.get("item"), body.get("qty"), body.get("bag")),
                "/api/autodrop": lambda: service.change_autodrop(int(body["charid"]), body.get("add"), body.get("remove"), body.get("on")),
                "/api/restart-world": lambda: service.restart_world(),
                "/api/restart-editor": lambda: service.restart_editor(),
                "/api/start-db": lambda: service.start_db(),
                "/api/stop-db": lambda: service.stop_db(),
                "/api/lang": lambda: service.set_lang(str(body.get("lang"))),
                "/api/log": lambda: page_said(body.get("text")),
                "/api/ingame": lambda: service.ingame_action(str(body.get("action")), body.get("autoload", True) is not False),
                "/api/update": lambda: (updater.install() if body.get("action") == "install"
                                        else updater.set_enabled(bool(body.get("on")))),
            }
            return self._run(routes.get(urlparse(self.path).path), urlparse(self.path).path)

        def _run(self, fn, path=""):
            if fn is None:
                return self._send(404, {"error": "not found"})
            # each step the page asks for goes in the log with how long it took (not the status check the page
            # repeats every 15 seconds, and no character data): a step that never ends shows as one with no "done"
            quiet = path in QUIET
            if not quiet:
                log(f"{self.command} {path} ...")
            started = time.monotonic()
            try:
                result = fn()
                if not quiet:
                    log(f"{self.command} {path} done ({time.monotonic() - started:.1f} s)")
                return self._send(200, result)
            except (EditorError, EditError, UpdateError) as e:
                log(f"{self.command} {path} refused ({time.monotonic() - started:.1f} s): {e}")
                return self._send(409, {"error": str(e)})
            except Exception as e:                   # show it on the page, keep the server alive
                log(f"{self.command} {path} failed ({time.monotonic() - started:.1f} s): {type(e).__name__}: {e}")
                traceback.print_exc()
                return self._send(500, {"error": f"{type(e).__name__}: {e}"})

    return Handler


QUIET = ("/api/status", "/api/log")


def log(text):
    print(time.strftime("%Y-%m-%d %H:%M:%S ") + text, flush=True)


def page_said(text):
    """An error the page itself ran into (window.onerror): into the log beside the steps."""
    log("page: " + " ".join(str(text)[:500].split()))
    return {}


class EditorHTTPServer(ThreadingHTTPServer):
    # (Python's HTTP server asks for SO_REUSEADDR, which on Windows lets a second program take the same port beside the
    # first: a second editor started on 8770 then shared it with the one already there, and each request went to
    # either. Without it, a port in use is refused, as everywhere else.)
    allow_reuse_address = os.name != "nt"


def make_server(service, port=0, updater=None):
    """The editor's server on 127.0.0.1 (port 0 = any free one). Returns (server, page url); serve_forever() runs it."""
    token = secrets.token_urlsafe(24)
    httpd = EditorHTTPServer(("127.0.0.1", port), None)
    port = httpd.server_address[1]
    httpd.RequestHandlerClass = make_handler(service, token, port, updater)
    return httpd, f"http://127.0.0.1:{port}/"


def main(argv=None):
    ap = argparse.ArgumentParser(description="XI Forever Offline character editor (local web page)")
    ap.add_argument("--kit", default=os.environ.get("XIF_KIT", DEFAULT_KIT), help="XI Forever Offline folder")
    ap.add_argument("--port", type=int, default=8770, help="web page port (127.0.0.1 only)")
    ap.add_argument("--db-port", type=int, default=None, help="database port (default: the world's, from config.json)")
    ap.add_argument("--backup-dir", default=None, help="where backups go (default: <kit>\\backups)")
    ap.add_argument("--no-browser", action="store_true")
    given = list(sys.argv[1:] if argv is None else argv)
    args = ap.parse_args(given)
    try:
        service = Service(args.kit, port=args.db_port, backup_dir=args.backup_dir)
    except EditorError as e:
        print(e)
        return 2
    # a copy started by "Restart editor" waits for the old one to let go of the port
    end = time.time() + (RESTART_WAIT if os.environ.get(RESTARTED_ENV) else 0)
    while True:
        try:
            httpd, url = make_server(service, args.port, Updater(appsettings.get, appsettings.put))
            break
        except OSError as e:
            if time.time() < end:
                time.sleep(0.3)
                continue
            print(f"Port {args.port} is in use (is the editor already running?): {e}")
            return 3
    restart = threading.Event()

    def restart_now():
        restart.set()
        httpd.shutdown()                        # serve_forever returns in the main thread, which starts the new copy
    service.restart_hook = restart_now
    service.start_tracking()                    # when items come into the bags (itemtimes)
    service.start_watching()                    # the in-game halves put into the world while it is stopped
    print(f"XI Forever character editor: {url}  (database port {service.db.port}; Ctrl+C to quit)")
    if not args.no_browser:
        threading.Timer(0.6, lambda: webbrowser.open(url)).start()
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        httpd.server_close()
        if not restart.is_set() and service.db.stop_if_started():
            print("Stopped the database this editor started.")
    if restart.is_set():
        start_again(given, args.port)
        os._exit(0)                             # (the item-times thread and anything else stop with it)
    return 0


def start_again(given, port):
    """Starts a new copy of the editor on its files as they are on disk now, with the same options (and no new browser
    tab: the page reloads itself), and waits until it answers on the port, so whoever watches this process (the launcher)
    never sees the port empty. The old copy's database stays as it is."""
    import socket
    import subprocess
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    runner = os.path.join(root, "run_editor.py")
    head = [sys.executable, "-u"] + ([runner] if os.path.isfile(runner) else ["-m", "xifedit.server"])
    opts = given + ([] if "--no-browser" in given else ["--no-browser"])
    print("Restarting the editor on its files on disk.", flush=True)
    try:                                         # the new copy writes where this one did (the launcher's log file)
        sys.stdout.fileno()
        out = sys.stdout
    except (AttributeError, OSError, ValueError):
        out = None
    child = subprocess.Popen(head + opts, cwd=root, env=dict(os.environ, **{RESTARTED_ENV: "1"}),
                             stdin=subprocess.DEVNULL, stdout=out, stderr=subprocess.STDOUT if out else None,
                             creationflags=0x08000000 if os.name == "nt" else 0)
    end = time.time() + RESTART_WAIT
    while time.time() < end and child.poll() is None:
        try:
            with socket.create_connection(("127.0.0.1", port), timeout=0.3):
                return
        except OSError:
            time.sleep(0.3)


if __name__ == "__main__":
    sys.exit(main())
