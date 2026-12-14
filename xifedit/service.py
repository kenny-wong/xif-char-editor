"""What the web page asks for: lists, a character's state, previews and writes."""
import ctypes
import os
import re
import struct
import threading
import time

from . import (appsettings, autodrop, clientnames, i18n, ingame, itemart, itemtimes, itemuses, live, own, restarts,
               stacking)
from . import gamedata as G
from . import rules as R
from .character import (Catalog, Character, Editor, EditError, EQUIP_SLOTS_JA, face_label, item_type, jobs_text,
                        locker_text, mission_steps, move_item, move_sql, vana_now, write)
from .db import BOT_ACCOUNT_BASE, Database, EditorError, map_server_running, write_blockers

# an item window's slot names, as the game writes them: (bits of item_equipment.slot, English, Japanese)
GEAR_SLOTS = ((0x0001, "Main", "メイン"), (0x0002, "Sub", "サブ"), (0x0004, "Ranged", "レンジ"), (0x0008, "Ammo", "矢弾"),
              (0x0010, "Head", "頭"), (0x0020, "Body", "胴"), (0x0040, "Hands", "両手"), (0x0080, "Legs", "両脚"),
              (0x0100, "Feet", "両足"), (0x0200, "Neck", "首"), (0x0400, "Waist", "腰"), (0x1800, "Ear", "耳"),
              (0x6000, "Ring", "指"), (0x8000, "Back", "背"))
CRAFT_COLUMNS = (("Wood", 49), ("Smith", 50), ("Gold", 51), ("Cloth", 52), ("Leather", 53), ("Bone", 54),
                 ("Alchemy", 55), ("Cook", 56))     # synth_recipes' craft levels and the craft (rules.CRAFTS) of each
INGREDIENTS = ", ".join(f"r.Ingredient{n}" for n in range(1, 9))
RACE_BITS = 0x01FE                         # bit n = race n (rules.RACES): every race
TRACK_EVERY = 60                           # seconds between looks at the players' bags (itemtimes)
WATCH_EVERY = 2                            # seconds between looks at whether the map server is stopped (start_watching)


def system_lang():
    """'ja' on a Windows set to Japanese (the first run's language), else 'en'."""
    try:
        return "ja" if ctypes.windll.kernel32.GetUserDefaultUILanguage() & 0x3FF == 0x11 else "en"
    except (AttributeError, OSError):
        return "en"


class Service:
    def __init__(self, kit, port=None, backup_dir=None, lang=None):
        self.db = Database(kit, port=port, backup_dir=backup_dir)
        self.rules = R.Rules(self.db.cfg.get("server_dir") or kit + r"\server")
        self._catalog = None
        cfg = self.db.cfg                     # the launcher's config.json: where it keeps the server and Ashita
        self.addon = ingame.Install(kit, cfg.get("server_dir"), cfg.get("ashita_dir"), cfg.get("ashita_boot"))
        self.lock = threading.Lock()          # one write at a time
        # Japanese game names come from the player's own FFXI client (read on first use)
        i18n.use_client(clientnames.ClientNames(cfg.get("ffxi_client_dir") or ""))
        i18n.set_lang(lang or appsettings.get("lang") or system_lang())
        self.live = live.Live(cfg.get("server_dir") or os.path.join(kit, "server"))   # changes in the running world
        self.art = itemart.ItemArt(cfg.get("ffxi_client_dir") or "")      # item icons and help texts, from the client
        self.uses = itemuses.ItemUses(self.rules.server_dir, self.rules)  # what each item is for (its scripts)
        self.times = itemtimes.ItemTimes(itemtimes.path_for(kit))         # when items came into the bags
        self.autodrop = autodrop.AutoDrop(self.addon.ashita)              # items the in-game add-on throws away
        self.stacking = stacking.Requests(self.addon.ashita)              # bags the in-game add-on stacks
        self._tracking = None
        self._watching = None
        self.restart_hook = None              # set by server.main: starts the editor again on its files on disk

    # -- when items came into the bags (itemtimes): a look once a minute while the editor runs --
    def start_tracking(self, every=TRACK_EVERY):
        if self._tracking is not None:
            return
        self.uses.warm()                      # (the item windows' "Used for", read from the scripts in the background)
        stop = self._tracking = threading.Event()

        def loop():
            while not stop.is_set():
                try:
                    self.track_all()
                except Exception as e:            # (the database went away...): the next look tries again
                    print("item times:", e)
                stop.wait(every)
        threading.Thread(target=loop, name="item-times", daemon=True).start()

    def stop_tracking(self):
        if self._tracking is not None:
            self._tracking.set()
            self._tracking = None

    def track_all(self):
        """Notes every player character's bags. Only while the database is up: it is never started for this."""
        if not self.db.reachable():
            return 0
        conn = self._conn()
        try:
            cur = conn.cursor()
            cur.execute("SELECT c.charid FROM chars c WHERE c.accid > 0 AND c.accid < ?", (BOT_ACCOUNT_BASE,))
            bags = {int(r[0]): {} for r in cur.fetchall()}
            cur.execute("SELECT i.charid, i.location, i.slot, i.itemId FROM char_inventory i JOIN chars c ON c.charid = i.charid "
                        "WHERE c.accid > 0 AND c.accid < ? AND NOT (i.location = 0 AND i.slot = 0)", (BOT_ACCOUNT_BASE,))
            for cid, loc, slot, item in cur.fetchall():
                bags.setdefault(int(cid), {})[(int(loc), int(slot))] = int(item)
            conn.rollback()
        finally:
            conn.close()
        for cid, items in bags.items():
            self.times.update(cid, items)
        return len(bags)

    # -- what runs old code, and restarting it (restarts.py) --
    def restarts(self):
        """{"editor": {running, on_disk, newer, can_restart}, "world": {...}}: the editor's own version against the one on
        disk, and the map server's server half against the one this editor needs."""
        on_disk = restarts.version_on_disk(os.path.dirname(os.path.abspath(__file__)))
        editor = {"running": own.FULL, "on_disk": on_disk, "newer": bool(on_disk) and on_disk != own.FULL,
                  "can_restart": self.restart_hook is not None}
        running_map = map_server_running()
        ig = self.addon.status(running_map)
        bundled, installed = ig["bundled"]["server"], ig["installed"]["server"]
        world = {"map_running": running_map, "bundled": bundled, "installed": installed, "loaded": None,
                 "outdated": False, "launcher": restarts.launcher_alive(self.db.kit)}
        if running_map and installed:                 # (a world without the in-game editor has nothing to restart for)
            world["loaded"] = self.live.alive()       # (None: a server half older than 2.4.0, which says nothing)
            world["outdated"] = own.older(world["loaded"], bundled)
        return {"editor": editor, "world": world}

    def restart_world(self):
        """Asks the launcher to restart the map server so it loads this editor's server half, putting that half into the
        world first when the one there is older. The file is copied only while the map server is stopped or just before
        the launcher restarts it: never when the answer is "not now" (it re-runs a module whose file changes).
        Returns {"ok", "message", "installed"}."""
        with self.lock:
            st = self.restarts()["world"]
            if not st["map_running"]:
                installed = self.addon.refresh(False)
                return {"ok": True, "installed": installed,
                        "message": "The world is stopped: it loads the new server half at the next PLAY."}
            state = st["launcher"]
            if state is None:
                return {"ok": False, "installed": False, "message": (
                    "No launcher takes requests right now (is it open?). STOP and PLAY the world in the launcher instead: "
                    "this editor puts the new server half in while the world is stopped.")}
            if state == "running":
                return {"ok": False, "installed": False, "message": (
                    "You're in the game: restarting the map server would throw you out. Quit the game (the map server "
                    "stays up) and press Restart again, or STOP and PLAY in the launcher (this editor puts the new "
                    "server half in while the world is stopped).")}
            installed = bool(st["installed"]) and own.older(st["installed"], st["bundled"])
            if installed:
                self.addon.install(autoload=bool(self.addon.status(True).get("autoload")))
            ok, message = restarts.ask_launcher(self.db.kit, "restart")
            if ok is None:
                message = "The launcher didn't answer. Look at its window, or STOP and PLAY there."
            elif ok:
                message = "The launcher is restarting the map server. It takes a minute or so."
            return {"ok": bool(ok), "installed": installed, "message": message}

    # -- the world's copy of the server half, brought up to date whenever the world is stopped --
    def start_watching(self, every=WATCH_EVERY):
        """Looks every few seconds whether the map server is stopped, and if so puts this editor's in-game halves into
        the world when the copy there is older (Install.refresh). So a STOP and PLAY in the launcher brings the new
        server half in, not only the Restart button. The launcher's own restart stops and starts the map server at
        once, too fast to see: for that one the Restart button copies the file just before asking."""
        if self._watching is not None:
            return
        stop = self._watching = threading.Event()

        def loop():
            while not stop.is_set():
                try:
                    self.refresh_world()
                except Exception as e:            # (a file in use...): the next look tries again
                    print("in-game files:", e)
                stop.wait(every)
        threading.Thread(target=loop, name="ingame-refresh", daemon=True).start()

    def stop_watching(self):
        if self._watching is not None:
            self._watching.set()
            self._watching = None

    def refresh_world(self, running=map_server_running):
        """One look (start_watching): True when it copied the in-game halves into the stopped world. Most looks end
        before the lock (the world runs, or its copy is current), so edits never wait on them; the map server is asked
        again under the lock, just before the copy."""
        if running() or self.addon.status()["current"]:
            return False
        with self.lock:
            if self.addon.refresh(running()):
                print("The map server is stopped: put this editor's in-game halves into the world.")
                return True
        return False

    def restart_editor(self):
        """Starts the editor again on its files as they are on disk (server.main does it, through restart_hook)."""
        if self.restart_hook is None:
            raise EditorError("This copy of the editor can't restart itself: close it and start it again.")
        threading.Timer(0.3, self.restart_hook).start()       # after this answer has gone out
        return {"ok": True}

    # -- changes made at once in the running world (live.py and the in-game editor's server half) --
    def live_state(self, conn, charid):
        """How a removal reaches this character now: {"mode": "stopped"} (the world is stopped: queue and Apply as
        usual), "live" (it is logged in and the world's server half takes it at once), or "offline" / "noaddon" with
        why it can't be done while the world runs."""
        if not map_server_running():
            return {"mode": "stopped"}
        cur = conn.cursor()
        try:
            cur.execute("SELECT 1 FROM accounts_sessions WHERE charid = ?", (int(charid),))
            online = cur.fetchone() is not None
        except Exception:
            online = False
        conn.rollback()
        version = self.live.alive()
        if version is None:
            return {"mode": "noaddon", "why": (
                "The world is running. To remove or move items while you play, the world needs the in-game editor's server half, "
                "own version 0.9.0 or later: install or update it on the In-game add-on tab, then STOP and PLAY the world. "
                "Or STOP the world and apply the changes as usual.")}
        if not online:
            return {"mode": "offline", "why": (
                "The world is running and this character isn't logged in. Log in with it to remove or move items at once, or STOP "
                "the world and apply the changes as usual.")}
        return {"mode": "live", "version": version}

    def live_remove(self, charid, items):
        """Removes items ([{bag, slot, item}]) from a logged-in character at once, through the world's server half.
        A backup comes first, as for Apply. Returns {"results": [{bag, slot, item, kind, text}], "backup"}."""
        picked = [(int(i["bag"]), int(i["slot"]), int(i["item"])) for i in (items or [])][:400]
        if not picked:
            raise EditorError("Pick the items to remove.")
        with self.lock:
            conn = self._conn()
            try:
                state = self.live_state(conn, charid)
                if state["mode"] != "live":
                    raise EditorError(state.get("why") or "The world is stopped: apply the changes as usual.")
                c = Character.load(conn, charid)
                backup = self.db.backup(conn, c.charid, c.name)
            finally:
                conn.close()
            answers = self.live.send(charid, i18n.lang(), [("remove", list(p)) for p in picked])
        late = "No answer from the world yet: it may still happen. Look again in a moment."
        return {"backup": backup, "results": [
            {"bag": b, "slot": s, "item": it, "kind": kind,
             "text": late if kind == "timeout" else live.detokenize(text, R.item_name)}
            for (b, s, it), (kind, text) in zip(picked, answers)]}

    def move_items(self, charid, items, to):
        """Moves items ([{bag, slot, item}]) to another bag at once (the Bags tab, by dragging): with the world stopped,
        straight into the database; while the character plays, through the world's server half (own 0.9.0 and the map
        server's XifoMoveItem). No backup and no question: a move takes nothing away and can be dragged back.
        Returns {"results": [{bag, slot, item, kind, text}], "live": bool}."""
        picked = [(int(i["bag"]), int(i["slot"]), int(i["item"])) for i in (items or [])][:400]
        to = int(to)
        if not picked:
            raise EditorError("Pick the items to move.")
        with self.lock:
            conn = self._conn()
            try:
                state = self.live_state(conn, charid)
                if state["mode"] == "stopped":
                    return {"live": False, "results": self._move_stopped(conn, int(charid), picked, to)}
                if state["mode"] != "live":
                    raise EditorError(state.get("why") or "")
                if own.own_part(state.get("version")) < (0, 9, 0):
                    raise EditorError(f"The world runs the in-game editor's server half {state.get('version')}, which can't "
                                      "move items: moving needs own version 0.9.0 or later. Press Restart map server on the bar at the top "
                                      "(between games), or STOP and PLAY.")
            finally:
                conn.close()
            answers = self.live.send(charid, i18n.lang(), [("move", [b, s, it, to]) for b, s, it in picked])
        late = "No answer from the world yet: it may still happen. Look again in a moment."
        return {"live": True, "results": [
            {"bag": b, "slot": s, "item": it, "kind": kind,
             "text": late if kind == "timeout" else live.detokenize(text, R.item_name)}
            for (b, s, it), (kind, text) in zip(picked, answers)]}

    def live_give(self, charid, item, qty, bag):
        """Gives a logged-in character more of an item at once (the Bags tab's + while playing), through the world's
        server half (own 0.15.0): the game's own checks, into the inventory, then moved to the bag. The new stack then
        merges with the ones there through the in-game add-on's Stack, when it is loaded. No backup: nothing is taken
        away. Returns {"kind", "text", "stacked"}."""
        item, qty, bag = int(item), int(qty), int(bag)
        if bag not in R.CONTAINERS:
            raise EditorError("Pick one of the character's bags.")
        if qty < 1:
            raise EditorError("Give at least one.")
        with self.lock:
            conn = self._conn()
            try:
                state = self.live_state(conn, charid)
                if state["mode"] == "stopped":
                    raise EditorError("The world is stopped: the item goes under Pending changes; press Apply.")
                if state["mode"] != "live":
                    raise EditorError(state.get("why") or "")
                if own.own_part(state.get("version")) < (0, 15, 0):
                    raise EditorError(f"The world runs the in-game editor's server half {state.get('version')}, which can't "
                                      "give items for the desktop app: that needs own version 0.15.0 or later. Press Restart "
                                      "map server on the bar at the top (between games), or STOP and PLAY.")
                cur = conn.cursor()
                cur.execute("SELECT stackSize FROM item_basic WHERE itemid = ?", (item,))
                row = cur.fetchone()
                conn.rollback()
            finally:
                conn.close()
            [(kind, text)] = self.live.send(charid, i18n.lang(), [("give", [item, qty, bag])])
        if kind == "timeout":
            return {"kind": kind, "stacked": False,
                    "text": "No answer from the world yet: it may still happen. Look again in a moment."}
        text = live.detokenize(text, R.item_name)
        stacked = False
        if kind == "ok" and row and int(row[0] or 1) > 1:
            st = self.addon.status()
            if own.own_part(st["installed"]["addon"]) >= stacking.SINCE and self.stacking.ask(charid, [bag]):
                self.sleep_for_world(stacking.SEND_EVERY + 1.0)
                stacked = True
                text += f" Stacked the {R.container_name(bag)}."
        return {"kind": kind, "text": text, "stacked": stacked}

    def stack_bags(self, charid, bags):
        """Merges the part stacks of the same item in these bags, as the game's own Sort does (stacking.py): with the
        world stopped, straight into the database; while the character plays, the in-game add-on sends the game's
        request and the world merges them. No backup and no question: nothing is taken away.
        Returns {"live": bool, "results": [{bag, kind, merged, text}]} (merged: stacks emptied; None while playing)."""
        bags = [b for b in dict.fromkeys(int(b) for b in bags or ()) if b in R.CONTAINERS]
        if not bags:
            raise EditorError("Pick a bag to stack.")
        with self.lock:
            conn = self._conn()
            try:
                if not map_server_running():
                    return {"live": False, "results": self._stack_stopped(conn, int(charid), bags)}
                cur = conn.cursor()
                cur.execute("SELECT 1 FROM accounts_sessions WHERE charid = ?", (int(charid),))
                online = cur.fetchone() is not None
                conn.rollback()
            finally:
                conn.close()
        if not online:
            raise EditorError("The world is running and this character isn't logged in. Log in with it to stack its bags "
                              "at once, or STOP the world.")
        if own.own_part(self.addon.status()["installed"]["addon"]) < stacking.SINCE:
            raise EditorError("While you play, the in-game add-on does the stacking, and the game has none or an older one: "
                              "install or update it on the In-game add-on tab, then type /addon reload xifedit in the game.")
        if not self.stacking.ask(charid, bags):
            raise EditorError("The in-game add-on didn't take the request: is it loaded (/addon load xifedit) and is this "
                              "character in the game? Or STOP the world and stack here.")
        self.sleep_for_world(stacking.SEND_EVERY * len(bags) + 1.0)        # (it sends one bag per look; then the world)
        return {"live": True, "results": [{"bag": b, "kind": "ok", "merged": None,
                                           "text": f"Stacked the {R.container_name(b)} in the game."} for b in bags]}

    @staticmethod
    def sleep_for_world(seconds):
        time.sleep(seconds)

    # -- the auto-drop list (autodrop.py): the in-game add-on throws its items away as they come into the Inventory --
    def _autodrop_state(self, conn, charid):
        """{"on", "items": [{item, name}], "why"}; why: what keeps the add-on from dropping anything, or None."""
        on, ids = self.autodrop.get(charid)
        names = {}
        if ids:
            cur = conn.cursor()
            cur.execute(f"SELECT itemid, name FROM item_basic WHERE itemid IN ({','.join('?' * len(ids))})", ids)
            names = {int(i): R.item_name(int(i), R.pretty(n)) for i, n in cur.fetchall()}
            conn.rollback()
        st, why = self.addon.status(), None
        if own.own_part(st["installed"]["addon"]) < autodrop.SINCE:
            why = ("The in-game add-on does the dropping, and the game has none, or an older one: install or update it on "
                   "the In-game add-on tab, then type /addon reload xifedit in the game.")
        elif st["autoload"] is False:
            why = ("The in-game add-on does the dropping, and it doesn't load with the game: turn that on on the In-game "
                   "add-on tab, or type /addon load xifedit in the game.")
        return {"on": on, "items": [{"item": i, "name": names.get(i, str(i))} for i in ids], "why": why}

    def change_autodrop(self, charid, add=(), remove=(), on=None):
        """Puts items on the character's auto-drop list, takes them off, or switches the list on or off. What the
        character wears is refused: it would be thrown away once taken off. Returns the list as state() has it."""
        add = [int(i) for i in add or ()][:400]
        with self.lock:
            conn = self._conn()
            try:
                c = Character.load(conn, charid)
                worn = {c.items[where]["item"] for where in c.equip.values() if where in c.items}
                if worn & set(add):
                    raise EditorError("An item you are wearing can't go on the auto-drop list: take it off in the game first.")
                self.autodrop.change(c.charid, add, [int(i) for i in remove or ()], on)
                return self._autodrop_state(conn, c.charid)
            finally:
                conn.close()

    def _move_stopped(self, conn, charid, picked, to):
        blockers = write_blockers(conn, charid)
        if blockers:
            raise EditorError(" ".join(blockers))
        c = Character.load(conn, charid)
        cur = conn.cursor()
        results = []
        try:
            for b, s, it in picked:
                try:
                    new_slot = move_item(c, b, s, it, to)
                except EditError as e:
                    results.append({"bag": b, "slot": s, "item": it, "kind": "error", "text": str(e)})
                    continue
                cur.execute(*move_sql(charid, b, s, to, new_slot))
                results.append({"bag": b, "slot": s, "item": it, "kind": "ok", "to_slot": new_slot,
                                "text": f"Moved to the {R.container_name(to)}."})
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        return results

    def _stack_stopped(self, conn, charid, bags):
        blockers = write_blockers(conn, charid)
        if blockers:
            raise EditorError(" ".join(blockers))
        c = Character.load(conn, charid)
        cur = conn.cursor()
        marks = ",".join("?" * len(bags))
        cur.execute(f"SELECT location, slot, signature, bazaar FROM char_inventory WHERE charid = ? AND location IN ({marks})",
                    (c.charid, *bags))
        sign = {(int(loc), int(slot)): (str(sig or ""), int(bz or 0)) for loc, slot, sig, bz in cur.fetchall()}
        ids = sorted({r["item"] for (loc, _s), r in c.items.items() if loc in bags})
        sizes = {}
        if ids:
            cur.execute(f"SELECT itemid, stackSize FROM item_basic WHERE itemid IN ({','.join('?' * len(ids))})", ids)
            sizes = {int(i): max(1, int(n or 1)) for i, n in cur.fetchall()}
        worn = set(c.equip.values())
        results = []
        try:
            for bag in bags:
                items = {s: (r["item"], r["qty"], (sign.get((loc, s), ("", 0))[0], r["extra"] or b""))
                         for (loc, s), r in c.items.items() if loc == bag}
                keep = {s for s in items if (bag, s) in worn or sign.get((bag, s), ("", 0))[1] > 0}
                changes = stacking.plan(items, lambda i: sizes.get(i, 1), keep)
                for sql in stacking.plan_sql(c.charid, bag, changes):
                    cur.execute(*sql)
                merged = sum(1 for q in changes.values() if q == 0)
                results.append({"bag": bag, "kind": "ok", "merged": merged,
                                "text": f"The {R.container_name(bag)}: " + (
                                    f"{merged} stack{'s' if merged != 1 else ''} merged into others." if merged
                                    else "stacks topped up." if changes else "nothing to stack.")})
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        return results

    # -- items as the game shows them --
    def icon(self, item_id):
        """The item's icon (PNG bytes) from the client, or None."""
        return self.art.icon(item_id)

    def item_info(self, item_id):
        """What an item's window shows in the game: name, slot, races, help text (stats for gear), level and jobs, plus
        Rare / Ex, stack and the auction house menu it is filed under."""
        item_id = int(item_id)
        conn = self._conn()
        try:
            cur = conn.cursor()
            cur.execute("SELECT b.name, b.stackSize, b.flags, e.level, e.jobs, e.slot, w.dmg, w.delay, w.skill "
                        "FROM item_basic b LEFT JOIN item_equipment e ON e.itemId = b.itemid "
                        "LEFT JOIN item_weapon w ON w.itemId = b.itemid WHERE b.itemid = ?", (item_id,))
            row = cur.fetchone()
            browser = self.catalog_data(conn).browser(conn)
            crafts = self._craft_uses(cur, item_id) if row is not None else []
            conn.rollback()
        finally:
            conn.close()
        if row is None:
            raise EditorError(f"There is no item {item_id}.")
        name, stack, flags, level, jobs, slots, dmg, delay, skill = row
        flags, slots, jobs = int(flags or 0), int(slots or 0), int(jobs or 0)
        en = R.pretty(name)
        shown = R.item_name(item_id, en)
        ja = i18n.is_ja()
        help_text = self.art.help(item_id, "ja" if ja else "en") or (self.art.help(item_id, "en") if ja else None)
        it = browser["by_id"].get(item_id)
        info = {"id": item_id, "name": shown, "en": en if shown != en else None, "help": help_text,
                "rare": bool(flags & R.ITEM_FLAG_RARE), "ex": bool(flags & R.ITEM_FLAG_EX),
                "stack": max(1, int(stack or 1)), "type": item_type(it["cat"])[1] if it else None,
                "icon": self.art.available(), "gear": None, "uses": self.item_uses(item_id) + crafts,
                "wiki": self.art.en_name(item_id) or en}       # (the English name its wiki pages go by)
        if slots:
            era_jobs = [j for j in range(1, len(R.JOBS) + 1) if self.rules.job_in_era(j)]
            held = [j for j in era_jobs if jobs & (1 << (j - 1))]
            races = self._races(item_id)
            info["gear"] = {
                "slots": [i18n.game(en_s, ja_s) for bits, en_s, ja_s in GEAR_SLOTS if slots & bits],
                "level": int(level or 0),
                "jobs": i18n.game("All Jobs", "全ジョブ") if len(held) == len(era_jobs) else " ".join(R.job_short(j) for j in held),
                "races": races,
                "skill": next((R.skill_name(k) for i, k, _n in R.SKILLS if i == int(skill or 0)), None),
                # the client's help text has DMG and Delay already; without a client they come from the world
                "dmg": int(dmg) if dmg and not help_text else None, "delay": int(delay) if delay and not help_text else None,
            }
        return info

    def item_uses(self, item_id):
        """What the world's scripts use an item for, named in the editor's language: [{"k": pop / battle / quest /
        mission / trade, "name", "area", and for a pop "npc"}] (itemuses.py)."""
        zone_ids = self._zone_names()

        def area(z):
            if isinstance(z, int):
                return i18n.name("zones", z, zone_ids.get(z, str(z)))
            return G.pretty_zone(str(z).replace("-", "_"))

        def npc(file_name):
            if re.match(r"qm(\d|_|$)", file_name, re.I) or file_name.startswith("???"):
                return "???"
            if file_name.startswith("_"):
                return i18n.game("a door", "扉")
            name = file_name.replace("_", " ").strip()
            return name[:1].upper() + name[1:]

        out = []
        for u in self.uses.of(item_id):
            kind = u[0]
            if kind == "pop":
                out.append({"k": "pop", "name": u[1], "area": area(u[2]), "npc": npc(u[3])})
            elif kind == "battle":
                out.append({"k": "battle", "name": u[1], "area": area(u[2])})
            elif kind == "quest":
                _k, log, qid, name, folder = u
                if log is not None:
                    if not self.rules.quest_log_in_era(log):
                        continue
                    en = next((R.pretty(n) for i, n, _impl in getattr(self.rules, "quests", {}).get(log, []) if i == qid), name)
                    out.append({"k": "quest", "name": self.rules.quest_name(log, qid), "area": R.quest_log_name(log),
                                "en": en})
                else:
                    out.append({"k": "quest", "name": name, "area": R.pretty(re.sub(r"([a-z])([A-Z])", r"\1 \2", folder))})
            elif kind == "mission":
                _k, log, mid, name, label = u
                row = next((m for m in self.rules.missions.get(log, []) if m["id"] == mid), None) if log is not None else None
                if row:
                    out.append({"k": "mission", "name": self.rules.mission_name(log, row), "area": self.rules.mission_log_name(log),
                                "en": row["name"]})
                else:
                    out.append({"k": "mission", "name": name, "area": label})
            elif kind == "trade":
                out.append({"k": "trade", "name": npc(u[1]), "area": area(u[2])})
        return out

    def _zone_names(self):
        """{zone id: English name} (Promyvion-Vahzl), read once."""
        if getattr(self, "_zones", None) is None:
            self._zones = {v: G.pretty_zone(k) for k, v in G.zones(os.path.join(self.rules.server_dir, "scripts")).items()}
        return self._zones

    def _craft_uses(self, cur, item_id):
        """The crafts an item is for, from the world's database: [{"k": "synth", "name" (craft), "n" (recipes), "lv"
        [lowest, highest], "eg" [a few of what it makes]}, {"k": "crystal", "n"}, {"k": "desynth", "name", "lv", "eg"},
        {"k": "guild", "name", "rank", "points"}]. Recipes outside the world's expansions are left out."""
        cols = ", ".join(f"r.{c}" for c, _s in CRAFT_COLUMNS)
        cur.execute(f"SELECT r.Desynth, {cols}, r.Crystal, r.Ingredient1, r.Result, b.name, r.content_tag "
                    f"FROM synth_recipes r JOIN item_basic b ON b.itemid = r.Result "
                    f"WHERE ? IN (r.Crystal, {INGREDIENTS})", (item_id,))
        synth, desynth, crystal = {}, {}, 0
        for row in cur.fetchall():
            desyn, levels, crys, first, result, rname, tag = row[0], row[1:9], row[9], row[10], row[11], row[12], row[13]
            if not self.rules.spell_in_era(tag):
                continue
            if int(crys) == item_id and not desyn:
                crystal += 1
                continue
            if desyn and int(first) != item_id:
                continue
            best = max(range(len(levels)), key=lambda k: int(levels[k] or 0))
            sid, lv = CRAFT_COLUMNS[best][1], int(levels[best] or 0)
            g = (desynth if desyn else synth).setdefault(sid, {"n": 0, "lv": [lv, lv], "eg": {}})
            g["n"] += 1
            g["lv"] = [min(g["lv"][0], lv), max(g["lv"][1], lv)]
            g["eg"].setdefault(int(result), (lv, R.item_name(int(result), R.pretty(rname))))
        out = []
        for kind, groups in (("synth", synth), ("desynth", desynth)):
            for sid, g in sorted(groups.items(), key=lambda kv: (-kv[1]["n"], kv[0])):
                eg = [n for _lv, n in sorted(g["eg"].values())][:3]
                out.append({"k": kind, "name": R.craft_name(sid), "n": g["n"], "lv": g["lv"], "eg": eg,
                            "more": max(0, len(g["eg"]) - len(eg))})
        if crystal:
            out.append({"k": "crystal", "n": crystal})
        try:
            cur.execute("SELECT guildid, MIN(`rank`), MAX(points) FROM guild_item_points WHERE itemid = ? GROUP BY guildid",
                        (item_id,))
            for gid, rank, points in cur.fetchall():
                out.append({"k": "guild", "name": R.craft_name(48 + int(gid)), "rank": R.craft_rank_label(int(rank)),
                            "points": int(points)})
        except Exception:          # (a world without the guild point table: no guild line)
            pass
        return out

    def _races(self, item_id):
        """The races that can wear a piece of gear, from the client's record (the world's database doesn't keep it):
        "All Races", "Hume Elvaan ♂"... None without a client."""
        rec = self.art._record(item_id, "en") or self.art._record(item_id, "ja")
        if not rec:
            return None
        bits = struct.unpack_from("<H", rec, itemart.RACES_AT)[0]
        if bits & RACE_BITS == RACE_BITS:
            return i18n.game("All Races", "全種族")
        out = []
        for race in dict.fromkeys(name for name, _g in R.RACES.values()):       # Hume, Elvaan, Tarutaru, Mithra, Galka
            ids = [r for r, (name, _g) in R.RACES.items() if name == race]
            held = [r for r in ids if bits & (1 << r)]
            if held == ids:                  # every gender of it (Mithra and Galka have one): just the race
                out.append(i18n.game(race, i18n.RACES_JA.get(race, race)))
            else:
                out.extend(R.race_label(r) for r in held)
        return " ".join(out) or None

    # -- the editor's language --
    def set_lang(self, code):
        if code not in i18n.LANGS:
            raise EditorError(f"Unknown language: {code}")
        i18n.set_lang(code)
        try:
            appsettings.put("lang", code)
        except OSError:
            pass                              # still switched for this run
        return self.status()

    # -- plumbing --
    def _conn(self):
        return self.db.connect()

    def catalog_data(self, conn):
        if self._catalog is None:
            self._catalog = Catalog(conn, self.rules)
        return self._catalog

    # -- status --
    def status(self):
        up = self.db.reachable()
        return {"db_up": up, "db_port": self.db.port, "map_running": map_server_running(), "kit": self.db.kit,
                "started_db": self.db.started_db, "backup_dir": self.db.backup_dir,
                "era": [e for e, on in self.rules.eras.items() if on and e != "BASE"],
                "max_level": self.rules.max_level, "lang": i18n.lang(),
                "names_ja": i18n.lang() == "ja" and i18n.has_names()}

    def start_db(self):
        self.db.start()
        return self.status()

    def stop_db(self):
        self.db.stop_if_started()
        return self.status()

    # -- the in-game add-on --
    def ingame(self):
        return self.addon.status(map_server_running())

    def ingame_action(self, action, autoload=True):
        if action == "install":
            self.addon.install(autoload=autoload)
        elif action == "uninstall":
            self.addon.uninstall()
        elif action == "autoload":
            self.addon.set_autoload(bool(autoload))
        else:
            raise EditorError(f"Unknown action: {action}")
        return self.ingame()

    # -- lists --
    def characters(self):
        conn = self._conn()
        try:
            cur = conn.cursor()
            cur.execute("SELECT c.charid, c.charname, s.mjob, s.mlvl, s.sjob, s.slvl, l.race, "
                        "(SELECT MAX(value) FROM char_vars v WHERE v.charid = c.charid AND v.varname = '[HC]Mode') "
                        "FROM chars c JOIN char_stats s ON s.charid = c.charid JOIN char_look l ON l.charid = c.charid "
                        "WHERE c.accid > 0 AND c.accid < ? ORDER BY c.charname", (BOT_ACCOUNT_BASE,))
            out = []
            for cid, name, mjob, mlvl, sjob, slvl, race, hc in cur.fetchall():
                job = f"{R.job_short(mjob)}{mlvl}" if mjob else "?"
                if sjob:
                    job += f"/{R.job_short(sjob)}{slvl}"
                out.append({"charid": int(cid), "name": str(name), "job": job, "race": R.RACES.get(int(race), ("?", "?")),
                            "hardcore": bool(hc and int(hc) > 0)})
            return out
        finally:
            conn.close()

    def catalog(self):
        conn = self._conn()
        try:
            cat = self.catalog_data(conn)
            rules = self.rules
            quests = {}
            for log in range(R.QUEST_LOGS):
                if rules.quest_log_in_era(log):
                    quests[log] = [{"id": i, "name": rules.quest_name(log, i), "implemented": impl,
                                    "info": i18n.info("quests", i, sub=log)} for i, _n, impl in rules.quests.get(log, [])]
            ki_cat = {v: rules.ki_categories.get(v, ("Other", None)) for v in rules.key_items.values()}
            return {
                "lang": i18n.lang(),
                "jobs": [{"id": j, "abbr": R.JOBS[j - 1], "short": R.job_short(j), "name": R.job_name(j),
                          "base": j in R.BASE_JOBS} for j in rules.era_jobs()],
                "max_level": rules.max_level, "genkai_steps": rules.genkai_steps(),
                "advanced_job_level": rules.advanced_job_level, "subjob_quest_level": rules.subjob_quest_level,
                "quest_logs": [{"id": log, "name": R.quest_log_name(log)} for log in quests], "quests": quests,
                "key_items": sorted(({"id": v, "name": rules.key_item_name(v), "cat": rules.ki_category_name(ki_cat[v][0]),
                                      "era": rules.eras.get(ki_cat[v][1] or "BASE", False), "info": i18n.info("key_items", v)}
                                     for v in rules.key_items.values()), key=lambda x: x["id"]),
                "titles": sorted(({"id": v, "name": rules.title_name(v)} for v in rules.titles.values() if v),
                                 key=lambda x: x["id"]),
                "spells": [{"id": s["id"], "name": R.spell_name(s["id"], R.pretty(s["name"])),
                            "levels": {R.JOBS[j - 1]: lvl for j, lvl in sorted(s["levels"].items())},
                            "quest": s["name"] in R.QUEST_SPELLS} for s in sorted(cat.spells.values(), key=lambda s: s["id"])],
                "races": [{"id": k, "race": v[0], "gender": v[1], "label": R.race_label(k), "face_prefix": R.FACE_FILES[k]}
                          for k, v in R.RACES.items()],
                "faces": [{"id": f, "label": face_label(f)} for f in range(R.FACES)],
                "sizes": [R.size_name(i) for i in range(len(R.SIZES))],
                "containers": [{"id": k, "name": R.container_name(k)} for k in R.CONTAINERS],
                "fame_areas": [{"key": k, "name": R.fame_area_name(k)} for k, _n, _c in R.FAME_AREAS],
                "fame_points": list(rules.fame_points),
                "features": {
                    "limit_breaks": [{"cap": s, "quest": self._quest_label(*R.LIMIT_BREAK[s]),
                                      "needs": max([p for p in rules.genkai_steps() if p < s] + [rules.initial_cap])}
                                     for s in rules.genkai_steps() if s in R.LIMIT_BREAK],
                    "initial_cap": rules.initial_cap,
                    "gobbiebag": [{"part": i + 1, "name": self._quest_label("jeuno", n), "fame": f,
                                   "size": max(rules.start_inventory, s + 5)}
                                  for i, (s, n, f) in enumerate(R.GOBBIEBAG)],
                    "start_inventory": rules.start_inventory,
                    "toau": bool(rules.eras.get("TOAU")),
                    "locker_access": [{"id": k, "name": R.locker_access_name(k)} for k in R.LOCKER_ACCESS],
                    "outposts": [{"id": r, "name": R.region_name(r)} for r, _n in R.OUTPOST_REGIONS
                                 if rules.eras.get(R.OUTPOST_ERA.get(r, "BASE"), False)],
                    "unlock_outpost_warps": rules.unlock_outpost_warps,
                    "runic_portals": [{"id": p, "name": R.portal_name(p)} for p, _n in R.RUNIC_PORTALS],
                },
                "skills": [{"id": sid, "key": key, "name": R.skill_name(key),
                            "jobs": {R.JOBS[j - 1]: rank.replace("_plus", "+").replace("_minus", "-").upper()
                                     for j, rank in sorted(rules.skill_ranks.get(key, {}).items()) if rules.job_in_era(j)}}
                           for sid, key, _name in rules.era_skills()],
                "crafts": [{"id": sid, "name": R.craft_name(sid)} for sid, _n in R.CRAFTS],
                "craft_ranks": [R.craft_rank_label(i) for i in range(R.CRAFT_MAX // 10)],
                "craft_max": R.CRAFT_MAX,
                "craft_common_cap": rules.craft_common_cap // 10,
                "craft_specialization": rules.craft_specialization_points // 10,
                "weaponskills": [{"id": ws, "name": rules.ws_name(n), "quest": {"log": log, "id": qid,
                                  "name": rules.quest_name(log, qid), "log_name": R.quest_log_name(log)}}
                                 for ws, n, (log, qid) in rules.ws_quests],
                "home_points": [{"id": i, "name": rules.home_point_name(i)} for i, _n in rules.home_points],
                "survival_guides": [{"id": f"{s_}:{b}", "name": rules.survival_guide_name(s_, b)}
                                    for s_, b, _n in rules.survival_guides],
                "attachments": sorted(({"id": i, "name": rules.attachment_name(i)} for i in rules.attachments),
                                      key=lambda a: a["id"]),
                "assaults": [{"id": i, "name": n, "area": a} for i, n, a in rules.assaults],
                "points": [{"column": col, "name": R.point_name(col), "group": R.point_group(group)}
                           for col, _label, era, group in R.POINTS if rules.eras.get(era, False)],
                "points_max": R.POINTS_MAX,
                "nations": [R.nation_name(i) for i in range(len(R.NATIONS))],
                "mission_logs": [{"id": log, "name": rules.mission_log_name(log), "nation": log <= 2,
                                  "missions": [{"id": m["id"], "number": m["number"], "name": rules.mission_name(log, m),
                                                "rank": m["rank"],
                                                "title": rules.title_name(rules.titles[m["title"]])
                                                if m["title"] in rules.titles else (R.pretty(m["title"]) if m["title"] else None)}
                                               for m in mission_steps(rules, log)]}
                                 for log in rules.mission_logs],
                "merit_categories": [{"key": c["key"], "name": rules.merit_category_label(c), "max": c["max"], "job": c["job"],
                                      "merits": [{"id": m["id"], "name": rules.merit_label(m), "max": m["max"]}
                                                 for m in c["merits"]]}
                                     for c in rules.merit_categories],
                "max_merit_points": rules.max_merit_points,
                "ki_categories": sorted({rules.ki_category_name(cat) for cat, _e in rules.ki_categories.values()}),
            }
        finally:
            conn.close()

    def _quest_label(self, logkey, name):
        """A quest by its log key and enum name, in the editor's language."""
        where = self.rules.quest(logkey, name)
        return self.rules.quest_name(*where) if where else R.pretty(name)

    def search_items(self, text):
        if len(str(text).strip()) < 2:
            return []
        conn = self._conn()
        try:
            return self.catalog_data(conn).search_items(conn, text)
        finally:
            conn.close()

    def item_names(self, ids):
        """{item id: name in the editor's language} for the page's queued items (after a language switch)."""
        ids = sorted({int(i) for i in str(ids or "").split(",") if i.strip().isdigit()})[:500]
        if not ids:
            return {}
        conn = self._conn()
        try:
            cur = conn.cursor()
            cur.execute(f"SELECT itemid, name FROM item_basic WHERE itemid IN ({','.join('?' * len(ids))})", ids)
            out = {str(int(i)): R.item_name(i, R.pretty(n)) for i, n in cur.fetchall()}
            conn.rollback()
            return out
        finally:
            conn.close()

    def browse_items(self, f):
        conn = self._conn()
        try:
            return self.catalog_data(conn).browse_items(conn, f)
        finally:
            conn.close()

    # -- one character --
    def state(self, charid):
        conn = self._conn()
        try:
            c = Character.load(conn, charid)
            cat = self.catalog_data(conn)
            names = {}
            ids = sorted({r["item"] for r in c.items.values()} | {d["item"] for d in c.delivery})
            if ids:
                cur = conn.cursor()
                cur.execute(f"SELECT itemid, name FROM item_basic WHERE itemid IN ({','.join('?' * len(ids))})", ids)
                names = {int(i): R.item_name(i, R.pretty(n)) for i, n in cur.fetchall()}
                conn.rollback()
            worn = {where: eslot for eslot, where in c.equip.items()}
            got, since = self.times.update(c.charid, {k: r["item"] for k, r in c.items.items()})
            by_id = cat.browser(conn)["by_id"]
            era_jobs = [j for j in range(1, len(R.JOBS) + 1) if self.rules.job_in_era(j)]

            def bag_item(loc, s, r):
                it = by_id.get(r["item"])
                type_key, type_label = item_type(it["cat"]) if it else ("99", "")
                eslot = worn.get((loc, s))
                return {"slot": s, "item": r["item"], "name": names.get(r["item"], str(r["item"])), "qty": r["qty"],
                        "stack": it["stack"] if it else 1,
                        "equipped": eslot is not None, "got": got.get((loc, s)),
                        "worn": None if eslot is None else (i18n.game(R.EQUIP_SLOTS[eslot], EQUIP_SLOTS_JA[eslot])
                                                            if 0 <= eslot < len(R.EQUIP_SLOTS) else str(eslot)),
                        "type": type_label, "type_key": type_key, "level": it["level"] if it else 0,
                        "jobs": jobs_text(it["jobs"], era_jobs) if it else "",
                        "rare": bool(it and it["rare"]), "ex": bool(it and it["ex"])}
            incoming = sorted(d["slot"] for d in c.delivery if d["box"] == R.DELIVERY_IN)   # the box shows the first 8
            quests = {}
            for log in range(R.QUEST_LOGS):
                if self.rules.quest_log_in_era(log):
                    quests[log] = {i: c.quest_status(log, i) for i, _n, _impl in self.rules.quests.get(log, [])
                                   if c.quest_status(log, i) != "none"}
            return {
                "charid": c.charid, "name": c.name, "nation": c.nation, "hardcore": c.hardcore, "gmlevel": c.gmlevel,
                "race": c.race, "face": c.face, "size": c.size,
                "unlocked": [j for j in range(1, len(R.JOBS) + 1) if c.job_unlocked(j) or j in R.BASE_JOBS],
                "subjob_unlocked": c.subjob_unlocked(), "genkai": c.genkai,
                "levels": {R.JOBS[j - 1]: lvl for j, lvl in c.levels.items()},
                "mjob": c.mjob, "sjob": c.sjob, "mlvl": c.mlvl, "slvl": c.slvl, "title": c.title,
                "fame": {k: {"points": c.fame[col], "level": self.rules.fame_level(c.fame[col])} for k, _n, col in R.FAME_AREAS},
                "fame_derived": {i18n.game("Jeuno", i18n.FAME_AREAS_JA["Jeuno"]): self.rules.jeuno_fame_level(c.fame),
                                 i18n.game("Selbina/Rabao", i18n.FAME_AREAS_JA["Selbina/Rabao"]):
                                     self.rules.fame_level((c.fame["fame_sandoria"] + c.fame["fame_bastok"]) * 2 // 3)},
                "spells": sorted(s for s in c.spells if s in cat.spells),
                "gil": c.gil,
                "bags": [{"id": loc, "name": R.container_name(loc), "size": c.bag_sizes.get(loc, 0),
                          "used": sum(1 for (l, s) in c.items if l == loc) + (1 if loc == 0 else 0),
                          "items": [bag_item(l, s, r) for (l, s), r in sorted(c.items.items()) if l == loc]}
                         for loc in R.CONTAINERS if c.bag_sizes.get(loc, 0) > 0],
                "items_since": since, "item_icons": self.art.available(), "live": self.live_state(conn, c.charid),
                "autodrop": self._autodrop_state(conn, c.charid),
                "delivery": [{"box": d["box"], "slot": d["slot"], "item": d["item"], "qty": d["qty"], "sender": d["sender"],
                              "name": i18n.game("Gil", "ギル") if d["item"] == R.GIL_ITEM else names.get(d["item"], str(d["item"])),
                              "waiting": d["box"] == R.DELIVERY_IN and incoming.index(d["slot"]) >= R.DELIVERY_SHOWN,
                              "player": bool(d["senderid"]), "sent": bool(d["sent"]), "received": bool(d["received"])}
                             for d in c.delivery],
                "delivery_unreadable": sum(1 for d in c.delivery if d["box"] == R.DELIVERY_IN and d["slot"] > R.DELIVERY_SLOT_MAX),
                "delivery_gil": [sum(1 for d in c.delivery if d["box"] == R.DELIVERY_IN and d["item"] == R.GIL_ITEM),
                                 sum(d["qty"] for d in c.delivery if d["box"] == R.DELIVERY_IN and d["item"] == R.GIL_ITEM)],
                "quests": quests,
                "features": self._features(c, Editor(conn, self.rules, cat, c)),
                "skills": self._skills(c, Editor(conn, self.rules, cat, c)),
                "weaponskills": [ws for ws, _n, _q in self.rules.ws_quests if c.ws_learned(ws)],
                "home_points": [i for i, _n in self.rules.home_points if c.tele_has(c.homepoints, i % 32, i // 32)],
                "survival_guides": [f"{s_}:{b}" for s_, b, _n in self.rules.survival_guides if c.tele_has(c.survivals, b, s_)],
                "attachments": [i for i in self.rules.attachments if c.attach_has(i)],
                "assaults": [i for i, _n, _a in self.rules.assaults if c.assault_done(i)],
                "points": {col: c.points[col] for col, _l, era, _g in R.POINTS if self.rules.eras.get(era, False)},
                "home": {"zone": c.home[0], "at_home": c.pos[0] == c.home[0], "zone_now": c.pos[0]},
                "ranks": c.ranks, "rank_points": c.rank_points,
                "missions": {log: self._mission_state(c, log) for log in self.rules.missions},
                "merits": {str(k): v for k, v in c.merits.items()}, "merit_points": c.merit_points,
                "crafts": [{"id": sid, "level": c.skill(sid), "rank": c.skills.get(sid, (0, 0))[1],
                            "rank_name": R.craft_rank_label(c.skills.get(sid, (0, 0))[1])} for sid, _n in R.CRAFTS],
                "key_items": [k for k in self.rules.key_item_names if c.has_key_item(k)],
                "titles": [t for t in self.rules.title_names if t and c.has_title(t)],
                "backups": self.db.backups(c.name),
            }
        finally:
            conn.close()

    def _features(self, c, editor):
        """The Feature Unlocks tab: bags, Mog Locker, warps, Mog House exits."""
        rules = self.rules
        expiry = c.vars[R.LOCKER_EXPIRY_VAR]
        now = vana_now()
        locker = {"state": "closed" if expiry == 0 else "expired" if expiry == -1 or expiry < now else "lease",
                  "text": locker_text(expiry), "access": c.vars[R.LOCKER_ACCESS_VAR],
                  "days_left": max(0, (expiry - now) // 86400) if expiry > 0 else 0, "forever": expiry >= R.INT_MAX}
        col = R.OUTPOST_COLUMNS[c.nation] if 0 <= c.nation < len(R.OUTPOST_COLUMNS) else None
        exits = []
        for log, qid, _bit in R.MOG_EXIT_QUESTS:
            if rules.quest_log_in_era(log):
                exits.append({"log": log, "quest": qid, "log_name": R.quest_log_name(log),
                              "name": editor._quest_name(log, qid), "status": c.quest_status(log, qid)})
        return {
            "gobbiebag": {"parts": editor.gobbiebag_parts(), "inventory": c.bag_sizes.get(0, 0),
                          "satchel": c.bag_sizes.get(5, 0), "jeuno_fame": rules.jeuno_fame_level(c.fame)},
            "locker": locker, "locker_size": c.bag_sizes.get(4, 0),
            "sack": c.bag_sizes.get(6, 0),
            "outposts": [r for r, _n in R.OUTPOST_REGIONS if col and c.unlocks[col] >> (r + R.OUTPOST_BIT_OFFSET) & 1],
            "runic_portals": [p for p, _n in R.RUNIC_PORTALS if c.unlocks["runic_portal"] >> p & 1],
            "mog_exits": exits,
        }

    def _mission_state(self, c, log):
        steps = mission_steps(self.rules, log)
        done = next((i for i, m in enumerate(steps) if not c.mission_done(log, m["id"])), len(steps))
        cur = c.mission_current(log)
        current = next((f"{m['number']} {self.rules.mission_name(log, m)}" for m in self.rules.missions[log]
                        if m["id"] == cur), None)
        return {"done": done, "current": current, "status": c.mission_status(log)}

    def _skills(self, c, editor):
        """The Skills tab: each era skill's level and the most the character's jobs allow."""
        out = []
        for sid, key, _name in self.rules.era_skills():
            cap, job = editor.skill_cap(key)
            main_cap = self.rules.skill_cap(key, c.mjob, c.levels.get(c.mjob, 0))
            out.append({"id": sid, "key": key, "name": R.skill_name(key), "level": c.skill(sid), "cap": cap,
                        "cap_job": f"{R.job_short(job)} {c.levels[job]}" if job else None, "main_cap": main_cap})
        return out

    def _edit(self, conn, charid, requests, options=None):
        char = Character.load(conn, charid)
        options = options or {}
        bypass = options.get("bypass") or []
        if not isinstance(bypass, list):
            raise EditorError("options.bypass must be a list of requirement ids.")
        editor = Editor(conn, self.rules, self.catalog_data(conn), char, bypass=[str(b) for b in bypass])
        errors = editor.run(list(requests or []))
        conn.rollback()
        return editor, errors

    def plan(self, charid, requests, options=None):
        conn = self._conn()
        try:
            editor, errors = self._edit(conn, charid, requests, options)
            return {"log": editor.log, "errors": errors, "order": editor.order,
                    "moved": {str(k): v for k, v in editor.moved.items()},
                    "bypassed": sorted({l["req"] for l in editor.log if l["kind"] == "bypass"}),
                    "blockers": write_blockers(conn, int(charid))}
        finally:
            conn.close()

    def apply(self, charid, requests, options=None):
        with self.lock:
            conn = self._conn()
            try:
                blockers = write_blockers(conn, int(charid))
                if blockers:
                    raise EditorError(" ".join(blockers))
                editor, errors = self._edit(conn, charid, requests, options)
                if errors:
                    raise EditorError("Nothing was written: "
                                      + " ".join(e["text"] for e in errors))
                if not [line for line in editor.log if line["kind"] != "warn"]:
                    return {"log": [], "backup": None, "written": False}
                backup = self.db.backup(conn, editor.before.charid, editor.before.name)
                if editor.c.delivery != editor.before.delivery:     # the launcher's backups leave the delivery box out
                    self.db.backup_delivery(conn, editor.before.charid, backup)
                try:
                    write(conn, editor.before, editor.c)
                    conn.commit()
                except Exception:
                    conn.rollback()
                    raise
                return {"log": editor.log, "backup": backup, "written": True}
            finally:
                conn.close()

    def restore(self, charid, filename):
        with self.lock:
            conn = self._conn()
            try:
                blockers = write_blockers(conn, int(charid))
                if blockers:
                    raise EditorError(" ".join(blockers))
                summary = self.db.restore(conn, filename)
                delivery = self.db.restore_delivery(conn, int(charid), filename)
                return {"restored": filename, "summary": summary, "delivery": delivery}
            finally:
                conn.close()


__all__ = ["Service", "EditorError", "EditError"]
