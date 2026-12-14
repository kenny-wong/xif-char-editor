r"""Stacking a bag (own 0.14.0): the Bags tab's Stack button merges part stacks of the same item, as the game's own
Sort does (the client's request 0x03A, which the map server answers in packets/c2s/0x03a_item_stack.cpp).

With the world stopped the editor merges them in the database the same way (plan()). While the character plays, the
in-game add-on sends the game's own request for each bag, so the server does the merging. The editor asks for it
through a file in the add-on's settings folder, the one place both know wherever the server folder is:

  <Ashita>\config\addons\xifedit\stack-<charid>.txt     the bags to stack: "<bag> <bag> ..."

The add-on looks for that file twice a second while the character is in the game, deletes it and sends one request
per bag. The server ignores a second Sort of a bag within a second (and logs out whoever keeps trying), so the add-on
never sends the same bag twice within 2 seconds.
"""
import os
import time

from .db import EditorError

FOLDER = os.path.join("config", "addons", "xifedit")
SINCE = (0, 14, 0)                       # the add-on's own version that stacks
WAIT = 6                                 # seconds for the add-on to take the request (it looks twice a second)
SEND_EVERY = 0.5                         # the add-on sends one bag per look


def plan(items, stack_of, keep=()):
    """The new quantities after stacking one bag, as the server's Sort does it: each part stack, from the first slot on,
    takes from the part stacks of the same item after it until it is full.

    items: {slot: (item id, quantity, kind)}, where kind is whatever must also match for two stacks to merge (the
    signature, the extra data). stack_of(item id): the item's stack size. keep: slots left alone (worn, in the bazaar).
    Returns {slot: new quantity} for the slots that change, 0 for a slot that is emptied."""
    qty = {s: q for s, (_i, q, _k) in items.items()}
    slots = sorted(items)
    for n, s in enumerate(slots):
        item, _q, kind = items[s]
        size = stack_of(item)
        if s in keep or qty[s] <= 0 or qty[s] >= size:
            continue
        for s2 in slots[n + 1:]:
            item2, _q2, kind2 = items[s2]
            if s2 in keep or item2 != item or kind2 != kind or qty[s2] <= 0 or qty[s2] >= size:
                continue
            take = min(size - qty[s], qty[s2])
            qty[s] += take
            qty[s2] -= take
            if qty[s] >= size:
                break
    return {s: qty[s] for s in slots if qty[s] != items[s][1]}


def plan_sql(charid, bag, changes):
    """The statements that write plan()'s changes for one bag."""
    out = []
    for slot, q in sorted(changes.items()):
        if q > 0:
            out.append(("UPDATE char_inventory SET quantity = ? WHERE charid = ? AND location = ? AND slot = ?",
                        (int(q), int(charid), int(bag), int(slot))))
        else:
            out.append(("DELETE FROM char_inventory WHERE charid = ? AND location = ? AND slot = ?",
                        (int(charid), int(bag), int(slot))))
    return out


class Requests:
    """The request file the in-game add-on reads while the character plays."""

    def __init__(self, ashita_dir, clock=time.monotonic, sleep=time.sleep):
        self.folder = os.path.join(ashita_dir or "", FOLDER)
        self.clock, self.sleep = clock, sleep

    def path(self, charid):
        return os.path.join(self.folder, f"stack-{int(charid)}.txt")

    def ask(self, charid, bags, wait=WAIT):
        """Asks the add-on to stack these bags. True once it has taken the request; False (and the request taken
        back) when it doesn't within `wait` seconds: the add-on isn't loaded, or the character isn't in the game."""
        path = self.path(charid)
        try:
            os.makedirs(self.folder, exist_ok=True)
            tmp = path + ".tmp"
            with open(tmp, "w", encoding="utf-8") as handle:
                handle.write(" ".join(str(int(b)) for b in bags) + "\n")
            os.replace(tmp, path)
        except OSError as e:
            raise EditorError(f"The request for the in-game add-on could not be written ({path}): {e}")
        end = self.clock() + wait
        while self.clock() < end:
            if not os.path.exists(path):
                return True
            self.sleep(0.1)
        try:
            os.remove(path)
        except FileNotFoundError:
            return True                      # (taken in the last moment)
        except OSError:
            pass
        return False
