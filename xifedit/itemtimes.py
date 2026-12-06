r"""When each item came into a character's bags, as far as the editor has seen.

The world's database doesn't keep it: char_inventory has the bag, the slot, the item and the count, nothing more. So
the editor writes it down itself. While it runs it looks at the players' bags once a minute (and whenever a character
is opened), and an item it hasn't seen before gets the time it first saw it. Items that were already there when the
editor first looked at a character have no time ("before the editor kept track").

An item moved to another slot or bag keeps its time: a vanished item of the same kind passes its time on. A stack
that grows keeps the time it was first seen.

Kept per world folder in %LOCALAPPDATA%\XIForeverCharEditor\item-times-<world>.json:
  {"<charid>": {"since": <first look, unix time>, "slots": {"<bag>:<slot>": [<item id>, <unix time or null>]}}}
"""
import hashlib
import json
import os
import threading
import time

from .appsettings import APP_DIR


def path_for(kit):
    tag = hashlib.sha1(os.path.normcase(os.path.abspath(kit)).encode("utf-8")).hexdigest()[:10]
    return os.path.join(APP_DIR, f"item-times-{tag}.json")


def carry(old, items, now):
    """The new {"bag:slot": [item, time]} for items ({(bag, slot): item id}), given the old one (None: the first look,
    when every item is "before tracking")."""
    if old is None:
        return {f"{b}:{s}": [int(i), None] for (b, s), i in items.items()}
    out, fresh = {}, []
    for (b, s), item in sorted(items.items()):
        key = f"{b}:{s}"
        was = old.get(key)
        if was and was[0] == int(item):
            out[key] = [int(item), was[1]]
        else:
            fresh.append((key, int(item)))
    # items that left their slot, by kind, oldest first: a moved item takes one of these times
    gone = {}
    for key, (item, when) in old.items():
        if key not in out:
            gone.setdefault(item, []).append(when)
    for times in gone.values():
        times.sort(key=lambda t: (t is not None, t or 0))
    for key, item in fresh:
        left = gone.get(item)
        out[key] = [item, left.pop(0) if left else now]
    return out


class ItemTimes:
    def __init__(self, path):
        self.path = path
        self._lock = threading.Lock()
        self._data = None

    def _load(self):
        if self._data is None:
            try:
                with open(self.path, "r", encoding="utf-8") as handle:
                    data = json.load(handle)
                self._data = data if isinstance(data, dict) else {}
            except (OSError, ValueError):
                self._data = {}
        return self._data

    def _save(self):
        try:
            os.makedirs(os.path.dirname(self.path), exist_ok=True)
            tmp = self.path + ".tmp"
            with open(tmp, "w", encoding="utf-8") as handle:
                json.dump(self._data, handle, separators=(",", ":"))
            os.replace(tmp, self.path)
        except OSError:
            pass                                  # kept in memory for this run

    def update(self, charid, items, now=None):
        """Notes a character's bags ({(bag, slot): item id}); returns ({(bag, slot): unix time or None}, since)."""
        now = int(now if now is not None else time.time())
        with self._lock:
            data = self._load()
            key = str(int(charid))
            entry = data.get(key)
            slots = carry(entry["slots"] if entry else None, items, now)
            if entry is None or slots != entry["slots"]:
                data[key] = {"since": entry["since"] if entry else now, "slots": slots}
                self._save()
            got = {}
            for k, (_item, when) in data[key]["slots"].items():
                b, s = k.split(":")
                got[(int(b), int(s))] = when
            return got, data[key]["since"]
