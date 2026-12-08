r"""Restarting what runs old code: the world's map server (to load a new server half of the in-game editor) and this
editor (when its own files on disk are newer than the copy running).

The map server belongs to the XI Forever launcher: it runs as administrator and holds the servers' pipes, so the editor
asks it, the way the World monitor's Server tab does, through files in the launcher's logs folder:
  logs\launcher-alive.json     written by the launcher every few seconds: {"pid", "at", "requests": 1, "state", ...};
                               state is "running" (a game session), "kept" (the map server kept after the game) or "idle"
  logs\launcher-request.json   one request: {"id", "action": "restart", "at"}; the launcher reads it and deletes it
  logs\launcher-response.json  its answer: {"id", "ok", "message", "at"}
The launcher restarts the map server between games only: during a game it answers to use STOP and PLAY (a restart would
throw the player out).
"""
import json
import os
import re
import time

from .own import full as own_full

ALIVE_FOR = 15                # seconds: an older launcher-alive.json means no launcher takes requests now
ANSWER_IN = 20                # seconds to wait for the launcher's answer (it looks every second or so)
VERSION_LINE = re.compile(r"""^__version__\s*=\s*["']([^"']+)["']""", re.M)
OWN_LINE = re.compile(r"""^VERSION\s*=\s*["']([^"']+)["']""", re.M)       # own.py


def launcher_alive(kit, now=None):
    """The launcher's state ("running", "kept", "idle") while it takes requests, else None."""
    now = time.time() if now is None else now
    try:
        with open(os.path.join(kit, "logs", "launcher-alive.json"), "r", encoding="utf-8") as handle:
            alive = json.load(handle)
        if alive.get("requests") and 0 <= now - float(alive.get("at") or 0) <= ALIVE_FOR:
            return str(alive.get("state") or "idle")
    except (OSError, ValueError, TypeError, AttributeError):
        pass
    return None


def ask_launcher(kit, action, wait=ANSWER_IN, clock=time.time, sleep=time.sleep):
    """Sends the launcher one request; returns (ok, message), or (None, "") when it didn't answer in time."""
    logs = os.path.join(kit, "logs")
    rid = f"xifedit-{int(clock() * 1000)}"
    tmp = os.path.join(logs, "launcher-request.json.tmp")
    with open(tmp, "w", encoding="utf-8") as handle:
        json.dump({"id": rid, "action": action, "at": clock(), "from": "character editor"}, handle)
    os.replace(tmp, os.path.join(logs, "launcher-request.json"))
    end = clock() + wait
    while clock() <= end:
        sleep(0.5)
        try:
            with open(os.path.join(logs, "launcher-response.json"), "r", encoding="utf-8") as handle:
                answer = json.load(handle)
        except (OSError, ValueError):
            continue
        if answer.get("id") == rid:
            return bool(answer.get("ok")), str(answer.get("message") or "")
    return None, ""


def version_on_disk(package_dir):
    """The version written in the editor's files on disk now (it may be newer than the one running), as own.FULL
    gives it: __init__.py's, plus own.py's when there is one ("2.0.6+0.11.0"). None when it can't be read."""
    def read(name, rx):
        try:
            with open(os.path.join(package_dir, name), "r", encoding="utf-8") as handle:
                m = rx.search(handle.read())
            return m.group(1) if m else None
        except OSError:
            return None
    upstream = read("__init__.py", VERSION_LINE)
    return upstream and own_full(upstream, read("own.py", OWN_LINE))