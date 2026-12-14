"""Stacking a bag (own 0.14.0), without a database or the game: the merge plan the editor writes with the world stopped
(xifedit/stacking.py), the request file for the in-game add-on, and the add-on's real Lua sending the game's own Sort
request (0x03A), with the game stood in for.

    .venv\\Scripts\\python.exe -m unittest tests.test_stacking -v
"""
import os
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from tests import test_ingame  # noqa: E402
from xifedit import stacking  # noqa: E402

ME = 21828
SIZES = {4096: 12, 4112: 12, 880: 99, 16535: 1}
size_of = SIZES.get


def bag(*rows):
    """{slot: (item, qty, kind)} from (slot, item, qty[, kind])."""
    return {r[0]: (r[1], r[2], r[3] if len(r) > 3 else "") for r in rows}


class PlanTests(unittest.TestCase):
    def test_part_stacks_merge_into_the_first(self):
        self.assertEqual(stacking.plan(bag((1, 4096, 5), (4, 4096, 3)), size_of), {1: 8, 4: 0})

    def test_a_full_stack_is_filled_and_the_rest_stays(self):
        self.assertEqual(stacking.plan(bag((1, 4096, 10), (2, 4096, 5)), size_of), {1: 12, 2: 3})

    def test_three_stacks_as_the_server_does(self):
        # slot 1 takes from 3, then 5 (full at 12); slot 3 is empty; slot 5 keeps what is left
        self.assertEqual(stacking.plan(bag((1, 4096, 7), (3, 4096, 4), (5, 4096, 6)), size_of), {1: 12, 3: 0, 5: 5})

    def test_full_stacks_other_items_and_unstackables_are_left(self):
        rows = bag((1, 4096, 12), (2, 4096, 12), (3, 4112, 4), (4, 16535, 1), (5, 16535, 1), (6, 880, 40))
        self.assertEqual(stacking.plan(rows, size_of), {})

    def test_kept_slots_and_another_kind(self):
        rows = bag((1, 4096, 5), (2, 4096, 3), (3, 4096, 2, "Kenny"), (4, 4096, 1))
        self.assertEqual(stacking.plan(rows, size_of, keep={2}), {1: 6, 4: 0}, "slot 2 kept, slot 3 signed")

    def test_sql(self):
        self.assertEqual(stacking.plan_sql(ME, 1, {4: 0, 1: 8}), [
            ("UPDATE char_inventory SET quantity = ? WHERE charid = ? AND location = ? AND slot = ?", (8, ME, 1, 1)),
            ("DELETE FROM char_inventory WHERE charid = ? AND location = ? AND slot = ?", (ME, 1, 4))])


class RequestTests(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix="xifedit-stack-")
        self.now = [0.0]

    def requests(self, on_sleep=None):
        def sleep(s):
            self.now[0] += s
            if on_sleep:
                on_sleep()
        return stacking.Requests(self.dir, clock=lambda: self.now[0], sleep=sleep)

    def test_taken_by_the_addon(self):
        seen = []

        def addon():
            with open(req.path(ME), encoding="utf-8") as handle:
                seen.append(handle.read())
            os.remove(req.path(ME))
        req = self.requests(addon)
        self.assertTrue(req.ask(ME, [1, 9]))
        self.assertEqual(seen, ["1 9\n"])
        self.assertTrue(req.path(ME).endswith(os.path.join("config", "addons", "xifedit", f"stack-{ME}.txt")))

    def test_not_taken_is_taken_back(self):
        req = self.requests()
        self.assertFalse(req.ask(ME, [1]))
        self.assertFalse(os.path.exists(req.path(ME)), "no request left to fire at the next login")
        self.assertGreaterEqual(self.now[0], stacking.WAIT)


class StoppedWorldTests(unittest.TestCase):
    """Service._stack_stopped's statements on a stand-in table (SQLite takes the same ? statements)."""

    def setUp(self):
        import sqlite3
        from xifedit import service as svcmod
        self.conn = sqlite3.connect(":memory:")
        self.conn.executescript("""
            CREATE TABLE char_inventory (charid INT, location INT, slot INT, itemId INT, quantity INT,
                                         bazaar INT DEFAULT 0, signature TEXT DEFAULT '', extra BLOB);
            CREATE TABLE item_basic (itemid INT, stackSize INT);
            INSERT INTO item_basic VALUES (4096, 12), (17307, 99), (16535, 1);
        """)
        rows = [(1, 1, 4096, 5, 0, ""), (1, 2, 4096, 4, 0, ""), (1, 3, 4096, 6, 0, "Kenny"), (1, 4, 16535, 1, 0, ""),
                (1, 5, 16535, 1, 0, ""), (0, 1, 4096, 3, 500, ""), (0, 2, 4096, 3, 0, ""), (0, 3, 17307, 20, 0, ""),
                (0, 4, 17307, 30, 0, ""), (0, 5, 4096, 2, 0, "")]
        self.conn.executemany("INSERT INTO char_inventory VALUES (?, ?, ?, ?, ?, ?, ?, NULL)",
                              [(ME, *r) for r in rows] + [(ME + 1, 1, 9, 4096, 1, 0, "")])

        class Char:
            pass

        def load(conn, cid):                                      # (what Character.load reads of the bags)
            c = Char()
            c.charid = cid
            c.items = {(loc, s): {"item": i, "qty": q, "extra": None} for loc, s, i, q in conn.execute(
                "SELECT location, slot, itemId, quantity FROM char_inventory WHERE charid = ?", (cid,))}
            c.equip = {3: (0, 3)}                                 # 20 arrows worn in the ammo slot
            return c
        patches = [(svcmod, "write_blockers", lambda conn, cid: []), (svcmod.Character, "load", load)]
        for mod, name, fake in patches:
            self.addCleanup(setattr, mod, name, mod.__dict__[name])
            setattr(mod, name, staticmethod(fake) if mod is svcmod.Character else fake)
        self.svc = object.__new__(svcmod.Service)

    def bag(self, loc, charid=ME):
        cur = self.conn.execute("SELECT slot, itemId, quantity FROM char_inventory WHERE charid = ? AND location = ? "
                                "ORDER BY slot", (charid, loc))
        return cur.fetchall()

    def test_merges_and_leaves_what_the_game_would_keep(self):
        results = self.svc._stack_stopped(self.conn, ME, [1, 0])
        self.assertEqual(self.bag(1), [(1, 4096, 9), (3, 4096, 6), (4, 16535, 1), (5, 16535, 1)],
                         "the signed stack and unstackables stay")
        self.assertEqual(self.bag(0), [(1, 4096, 3), (2, 4096, 5), (3, 17307, 20), (4, 17307, 30)],
                         "the bazaar stack and the worn arrows stay")
        self.assertEqual(self.bag(1, ME + 1), [(9, 4096, 1)], "another character is untouched")
        self.assertEqual([(r["bag"], r["merged"]) for r in results], [(1, 1), (0, 1)])

    def test_nothing_to_stack(self):
        self.svc._stack_stopped(self.conn, ME, [1])
        again = self.svc._stack_stopped(self.conn, ME, [1])
        self.assertEqual(again[0]["merged"], 0)
        self.assertIn("nothing to stack", again[0]["text"])


class LiveGiveTests(unittest.TestCase):
    """Service.live_give (own 0.15.0) with the world and the add-on stood in for."""

    def service(self, version="2.0.10+0.15.0", addon="2.0.10+0.15.0", taken=True, answer=("ok", "5 x {it:4112|potion} put in the inventory.")):
        import sqlite3
        import threading
        from xifedit import service as svcmod
        conn = sqlite3.connect(":memory:", check_same_thread=False)
        conn.executescript("CREATE TABLE item_basic (itemid INT, stackSize INT); INSERT INTO item_basic VALUES (4112, 12), (16535, 1);")
        svc = object.__new__(svcmod.Service)
        svc.lock = threading.RLock()
        svc._conn = lambda: type("C", (), {"cursor": conn.cursor, "rollback": conn.rollback, "close": lambda self: None})()
        svc.live_state = lambda c, cid: {"mode": "live", "version": version}
        sent, asked = [], []
        svc.live = type("L", (), {"send": lambda self, cid, lang, reqs: sent.extend(reqs) or [answer for _ in reqs]})()
        svc.addon = type("A", (), {"status": lambda self: {"installed": {"addon": addon}}})()
        svc.stacking = type("S", (), {"ask": lambda self, cid, bags: asked.append(bags) or taken})()
        svc.sleep_for_world = lambda s: None
        return svc, sent, asked

    def test_gives_then_stacks_the_bag(self):
        svc, sent, asked = self.service()
        r = svc.live_give(ME, 4112, 5, 1)
        self.assertEqual(sent, [("give", [4112, 5, 1])])
        self.assertEqual(asked, [[1]])
        self.assertEqual((r["kind"], r["stacked"]), ("ok", True))
        self.assertTrue(r["text"].startswith("5 x "), r["text"])
        self.assertTrue(r["text"].endswith("Stacked the Mog Safe."), r["text"])

    def test_no_stacking_for_gear_or_an_older_addon(self):
        svc, _sent, asked = self.service()
        self.assertFalse(svc.live_give(ME, 16535, 1, 1)["stacked"])
        svc, _sent, asked2 = self.service(addon="2.0.10+0.13.2")
        self.assertFalse(svc.live_give(ME, 4112, 5, 1)["stacked"])
        self.assertEqual(asked + asked2, [])

    def test_an_older_world_half_is_refused(self):
        from xifedit.db import EditorError
        svc, sent, _asked = self.service(version="2.0.10+0.13.2")
        with self.assertRaises(EditorError) as e:
            svc.live_give(ME, 4112, 5, 1)
        self.assertIn("Restart map server", str(e.exception))
        self.assertEqual(sent, [])


@unittest.skipIf(test_ingame.lupa is None, "lupa is not installed")
class AddonTests(unittest.TestCase):
    """What the add-on sends (request 0x03A) for the desktop app's request file."""

    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix="xifedit-stack-")
        self.req = stacking.Requests(self.dir)

    def game(self, cmd="xiloader.exe --server 127.0.0.1"):
        lua = test_ingame.AddonTests.load_addon(self, cmd)
        lua.globals().ASHITA_DIR = self.dir
        lua.execute("""
            clock, me, zoning, status, sorts = 100, 21828, 0, 0, {}
            os.clock = function() return clock end
            AshitaCore.GetInstallPath = function() return ASHITA_DIR end
            AshitaCore.GetMemoryManager = function() return {
                GetInventory = function() return {
                    GetContainerCountMax = function() return 80 end,
                    GetContainerItem = function() return { Id = 0 } end } end,
                GetPlayer = function() return { GetIsZoning = function() return zoning end } end,
                GetEntity = function() return { GetStatus = function() return status end } end,
                GetParty = function() return { GetMemberServerId = function() return me end,
                                               GetMemberTargetIndex = function() return 1024 end } end } end
            AshitaCore.GetPacketManager = function() return { AddOutgoingPacket = function(self, id, b)
                sorts[#sorts + 1] = string.format('%X:%d:%d:%d', id, #b, b[2], b[5])
            end } end
            function run(seconds) for _ = 1, seconds * 10 do clock = clock + 0.1 fire('d3d_present') end end
        """)
        return lua

    def request(self, charid, *bags):
        os.makedirs(self.req.folder, exist_ok=True)
        with open(self.req.path(charid), "w", encoding="utf-8") as handle:
            handle.write(" ".join(map(str, bags)) + "\n")

    def sorts(self, lua):
        return list(lua.globals().sorts.values())

    def test_each_bag_once_and_the_file_is_taken(self):
        lua = self.game()
        self.request(ME, 1, 9, 1, 99, 3)                    # (99 and 3 are no bags of the character's)
        lua.execute("run(3)")
        self.assertEqual(self.sorts(lua), ["3A:8:4:1", "3A:8:4:9"])
        self.assertFalse(os.path.exists(self.req.path(ME)))

    def test_the_same_bag_again_waits_two_seconds(self):
        lua = self.game()
        self.request(ME, 1)
        lua.execute("run(1)")
        self.request(ME, 1)
        lua.execute("run(0.8)")
        self.assertEqual(len(self.sorts(lua)), 1, "the server would count a second Sort within a second")
        lua.execute("run(2)")
        self.assertEqual(self.sorts(lua), ["3A:8:4:1", "3A:8:4:1"])

    def test_another_character_zoning_or_another_computer(self):
        lua = self.game()
        self.request(ME + 1, 1)
        lua.execute("run(3)")
        self.assertEqual(self.sorts(lua), [])
        self.assertTrue(os.path.exists(self.req.path(ME + 1)), "left for that character")
        self.request(ME, 1)
        lua.execute("zoning = 1; run(3)")
        self.assertEqual(self.sorts(lua), [])
        lua.execute("zoning = 0; run(1)")
        self.assertEqual(self.sorts(lua), ["3A:8:4:1"])
        lua = self.game("xiloader.exe --server 192.168.1.20")
        self.request(ME, 1)
        lua.execute("run(3)")
        self.assertEqual(self.sorts(lua), [])


@unittest.skipIf(test_ingame.lupa is None, "lupa is not installed")
class WindowTests(unittest.TestCase):
    """The Stack button on the add-on's own Bags tab."""
    load_addon = test_ingame.AddonTests.load_addon

    def window(self):
        lua = test_ingame.AddonTests.window(self)
        lua.execute("""
            local mm = AshitaCore.GetMemoryManager
            AshitaCore.GetMemoryManager = function()
                local m = mm()
                m.GetPlayer = function() return { GetIsZoning = function() return 0 end, HasSpell = function() return false end } end
                m.GetEntity = function() return { GetStatus = function() return 0 end } end
                m.GetParty = function() return { GetMemberServerId = function() return 21828 end,
                                                 GetMemberTargetIndex = function() return 1024 end } end
                return m
            end
            sorts = {}
            local pm = AshitaCore.GetPacketManager
            AshitaCore.GetPacketManager = function() local p = pm() local add = p.AddOutgoingPacket
                return { AddOutgoingPacket = function(self, id, b)
                    if id == 0x3A then sorts[#sorts + 1] = b[5] return end
                    return add(self, id, b)
                end } end
            clock = 1000
            os.clock = function() return clock end
            function later(seconds) for _ = 1, seconds * 10 do clock = clock + 0.1 frame() end end
        """)
        return lua

    def test_stack_button_shows_what_it_frees_and_sends_the_sort(self):
        lua = self.window()
        lua.execute("bags[5].items[4] = { Id = 4112, Count = 5, Flags = 0 }; bags[5].items[6] = { Id = 4112, Count = 6, Flags = 0 }")
        lua.execute("frame({ 'Bags' }); frame({ '> Mog Satchel' }); frame()")
        drawn = list(lua.globals().drawn.values())
        self.assertIn("merges part stacks of the same item, as the game's Sort does", drawn)
        lua.execute("frame({ 'Stack (frees 1)##xifedit_stack5' }); later(1)")
        self.assertEqual(list(lua.globals().sorts.values()), [5])

    def test_no_button_without_part_stacks_to_merge(self):
        lua = self.window()
        lua.execute("bags[5].items[4] = { Id = 4112, Count = 12, Flags = 0 }; bags[5].items[6] = { Id = 4096, Count = 6, Flags = 0 }")
        lua.execute("frame({ 'Bags' }); frame({ '> Mog Satchel' }); frame()")
        self.assertNotIn("merges part stacks of the same item, as the game's Sort does", list(lua.globals().drawn.values()))


if __name__ == "__main__":
    unittest.main()
