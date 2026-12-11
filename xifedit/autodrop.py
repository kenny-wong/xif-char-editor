r"""The auto-drop list: items a character never wants to keep (own 0.12.0).

The Bags tab puts items on a character's list; the in-game add-on (ingame/addon/xifedit, "auto drop") reads it and throws
a listed item away as soon as it is in the Inventory, with the game's own request, so it goes to the Recycle Bin where
the world has one. The editor is the only writer. The file sits in the add-on's own settings folder, the one place both
know wherever the server folder is:

  <Ashita>\config\addons\xifedit\autodrop.txt     one line per character: <charid> <on|off> <item id> <item id> ...

Lines starting with # are comments. The add-on reads the file every 2 seconds, so no reload is needed after a change.
"""
import os
import threading
import time

from .db import EditorError

FILE = os.path.join("config", "addons", "xifedit", "autodrop.txt")
SINCE = (0, 12, 0)                       # the add-on's own version that drops
GIL = 65535
LINKSHELLS = (513, 514, 515)             # throwing a linkshell away breaks the shell
HEAD = "# XI Forever Character Editor: each character's auto-drop list (change it on the app's Bags tab)"


def parse(text):
    """{charid: (on, [item ids])} of the file's text; lines that make no sense are left out."""
    out = {}
    for line in (text or "").splitlines():
        words = line.split()
        if len(words) < 2 or not words[0].isdigit() or words[1] not in ("on", "off"):
            continue
        ids = [int(w) for w in words[2:] if w.isdigit()]
        out[int(words[0])] = (words[1] == "on", list(dict.fromkeys(i for i in ids if droppable(i))))
    return out


def droppable(item_id):
    return 0 < item_id < GIL and item_id not in LINKSHELLS


class AutoDrop:
    def __init__(self, ashita_dir):
        self.path = os.path.join(ashita_dir, FILE)
        self._lock = threading.Lock()

    def _load(self):
        try:
            with open(self.path, "r", encoding="utf-8") as handle:
                return parse(handle.read())
        except FileNotFoundError:
            return {}

    def get(self, charid):
        """(on, [item ids]) of a character: on and empty until something is listed."""
        try:
            return self._load().get(int(charid), (True, []))
        except (OSError, UnicodeDecodeError):
            return True, []

    def change(self, charid, add=(), remove=(), on=None):
        """Puts items on a character's list, takes items off it, or switches it on or off. Returns (on, [item ids])."""
        add = [int(i) for i in add]
        if any(not droppable(i) for i in add):
            raise EditorError("Gil and linkshells can't be dropped automatically.")
        gone = {int(i) for i in remove}
        with self._lock:
            try:
                lists = self._load()               # (a file that can't be read is not written over)
                was_on, ids = lists.get(int(charid), (True, []))
                ids = [i for i in dict.fromkeys(ids + add) if i not in gone]
                lists[int(charid)] = (was_on if on is None else bool(on), ids)
                self._save(lists)
            except (OSError, UnicodeDecodeError) as e:
                raise EditorError(f"The auto-drop list could not be saved ({self.path}): {e}")
            return lists[int(charid)]

    def _save(self, lists):
        os.makedirs(os.path.dirname(self.path), exist_ok=True)
        tmp = self.path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as handle:
            handle.write(HEAD + "\n")
            for cid, (on, ids) in sorted(lists.items()):
                handle.write(" ".join([str(cid), "on" if on else "off"] + [str(i) for i in ids]) + "\n")
        for attempt in range(10):                  # (Windows refuses while the add-on has the file open for a moment)
            try:
                os.replace(tmp, self.path)
                return
            except PermissionError:
                if attempt == 9:
                    raise
                time.sleep(0.05)
