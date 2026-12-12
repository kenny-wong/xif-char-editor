"""Puts the in-game add-on into the XI Forever Offline folder, takes it out again, and says what is there.

Two files, both shipped with this app (in the repo: ingame\\):
  server\\xifedit.lua         -> <server>\\modules\\custom\\late\\xifedit.lua   (the world loads it when it starts)
  addon\\xifedit\\xifedit.lua -> <kit>\\Ashita\\addons\\xifedit\\xifedit.lua    (Ashita loads it with /addon load xifedit)
and, if asked, one line in the launcher's Ashita startup script so the add-on loads with the game:
  /addon load xifedit
That script is the launcher's own (its Addons tab adds and removes the same kind of line), so the line shows there as on.

Nothing else is touched. The boot .ini is read for its "script =" key only: the rest of it holds the login.
"""
import os
import re
import shutil
import sys

from .db import EditorError
from .own import full, older

NAME = "xifedit"
AUTOLOAD = f"/addon load {NAME}"
SERVER_VERSION = re.compile(r"^local VERSION\s*=\s*'([^']+)'", re.M)
ADDON_VERSION = re.compile(r"^addon\.version\s*=\s*'([^']+)'", re.M)
OWN_VERSION = re.compile(r"^local OWN_VERSION\s*=\s*'([^']+)'", re.M)       # each half's own number (own.py)
LOAD_LINE = re.compile(r"^\s*/addon\s+load\s+(\S+)\s*$", re.I)
BOOT_INIS = ("xiforever.ini", "phoenixsolo.ini")          # the launcher's boot file (older installs: phoenixsolo)
SCRIPTS = ("xiforever.txt", "phoenixsolo.txt")             # the script it owns


def bundled_dir():
    """The ingame folder that came with this app: next to the code, or inside the frozen build."""
    base = getattr(sys, "_MEIPASS", None) or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    return os.path.join(base, "ingame")


def _read(path):
    try:
        with open(path, "r", encoding="utf-8-sig") as handle:
            return handle.read()
    except (OSError, UnicodeDecodeError):
        return None


def _version(path, rx):
    text = _read(path)
    m = rx.search(text) if text else None
    if not m:
        return None
    o = OWN_VERSION.search(text)
    return full(m.group(1), o.group(1) if o else None)


class Install:
    def __init__(self, kit, server_dir=None, ashita_dir=None, boot_name=None, source=None):
        """server_dir, ashita_dir, boot_name: from the launcher's config.json (server_dir, ashita_dir, ashita_boot)."""
        self.kit = kit
        self.server_dir = server_dir or os.path.join(kit, "server")
        self.ashita = ashita_dir or os.path.join(kit, "Ashita")
        self.boot_inis = ((os.path.basename(boot_name),) if boot_name else ()) + BOOT_INIS
        src = source or bundled_dir()
        self.src_server = os.path.join(src, "server", f"{NAME}.lua")
        self.src_addon = os.path.join(src, "addon", NAME)
        self.dst_server = os.path.join(self.server_dir, "modules", "custom", "late", f"{NAME}.lua")
        self.dst_addon = os.path.join(self.ashita, "addons", NAME)

    # -- what is where --
    def script_path(self):
        """The Ashita script the game runs at start: the boot .ini's script key, else the launcher's script."""
        folder = os.path.join(self.ashita, "scripts")
        for ini in self.boot_inis:
            text = _read(os.path.join(self.ashita, "config", "boot", ini))
            if text is None:
                continue
            m = re.search(r"(?mi)^\s*script\s*=\s*(.*?)\s*$", text)     # this key only
            name = os.path.basename(m.group(1)) if m and m.group(1) else ""
            if name and os.path.isfile(os.path.join(folder, name)):
                return os.path.join(folder, name)
        for name in SCRIPTS:
            if os.path.isfile(os.path.join(folder, name)):
                return os.path.join(folder, name)
        return None

    def _autoloads(self, path):
        text = _read(path) if path else None
        if text is None:
            return None
        return any(not line.lstrip().startswith("#") and LOAD_LINE.match(line)
                   and LOAD_LINE.match(line).group(1).lower() == NAME for line in text.splitlines())

    def status(self, map_running=False):
        script = self.script_path()
        bundled = {"server": _version(self.src_server, SERVER_VERSION),
                   "addon": _version(os.path.join(self.src_addon, f"{NAME}.lua"), ADDON_VERSION)}
        installed = {"server": _version(self.dst_server, SERVER_VERSION),
                     "addon": _version(os.path.join(self.dst_addon, f"{NAME}.lua"), ADDON_VERSION)}
        return {
            "kit_ok": os.path.isdir(self.ashita) and os.path.isdir(self.server_dir),
            "bundled": bundled, "installed": installed,
            # what this editor needs is what it ships, or newer: each half has its own version (own.py)
            "needs": {half: older(installed[half], bundled[half]) for half in bundled},
            "current": not any(older(installed[half], bundled[half]) for half in bundled),
            "server_file": self.dst_server, "addon_folder": self.dst_addon,
            "script": os.path.basename(script) if script else None, "autoload": self._autoloads(script),
            "map_running": bool(map_running),
        }

    # -- changes --
    def _check(self):
        if not (os.path.isdir(self.ashita) and os.path.isdir(self.server_dir)):
            raise EditorError(f"No XI Forever Offline here ({self.kit}): it needs both Ashita and server folders.")
        if not (os.path.isfile(self.src_server) and os.path.isfile(os.path.join(self.src_addon, f"{NAME}.lua"))):
            raise EditorError("This copy of the editor doesn't carry the in-game files (ingame folder missing).")

    def install(self, autoload=True):
        self._check()
        os.makedirs(os.path.dirname(self.dst_server), exist_ok=True)
        shutil.copy2(self.src_server, self.dst_server)
        os.makedirs(self.dst_addon, exist_ok=True)
        for name in os.listdir(self.src_addon):
            path = os.path.join(self.src_addon, name)
            if os.path.isfile(path):
                shutil.copy2(path, os.path.join(self.dst_addon, name))
        if autoload:
            self.set_autoload(True)

    def refresh(self, map_running):
        """Puts this editor's halves into the world when they are installed there, one is older than the one it ships,
        and the map server is stopped. Never while it runs: it re-runs a module whose file changes, on top of the copy it
        loaded. The add-on's autoload line stays as it was. True when it copied them."""
        if map_running:
            return False
        st = self.status()
        if not st["kit_ok"] or not st["installed"]["server"] or st["current"]:
            return False
        self.install(autoload=bool(st["autoload"]))
        return True

    def uninstall(self):
        self._check()
        self.set_autoload(False)
        if os.path.isfile(self.dst_server):
            os.remove(self.dst_server)
        if os.path.isdir(self.dst_addon):                   # only the files this app puts there
            for name in os.listdir(self.src_addon):
                path = os.path.join(self.dst_addon, name)
                if os.path.isfile(path):
                    os.remove(path)
            if not os.listdir(self.dst_addon):
                os.rmdir(self.dst_addon)

    def set_autoload(self, on):
        """False if there is no startup script to change. Adds or takes out the '/addon load xifedit' line, as the launcher's Addons tab does for its add-ons."""
        path = self.script_path()
        if path is None:                                     # no script: the add-on is loaded by hand in the game
            return False
        lines = (_read(path) or "").splitlines()
        kept = [line for line in lines if line.lstrip().startswith("#") or not LOAD_LINE.match(line)
                or LOAD_LINE.match(line).group(1).lower() != NAME]
        if on:
            if not any(re.match(r"^\s*/load\s+addons\s*$", x, re.I) for x in kept):
                kept.append("/load addons")                 # an add-on needs Ashita's addons plugin first
            kept.append(AUTOLOAD)
        if kept != lines:
            with open(path, "w", encoding="utf-8", newline="\r\n") as handle:
                handle.write("\n".join(kept).rstrip("\n") + "\n")
        return True
