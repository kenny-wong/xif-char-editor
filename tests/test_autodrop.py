"""The auto-drop list (own 0.12.0), without a database or the game: the list file (xifedit/autodrop.py), and the in-game
add-on's real Lua throwing listed items away, with the game stood in for.

    .venv\\Scripts\\python.exe -m unittest tests.test_autodrop -v
"""
import os
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from tests import test_ingame  # noqa: E402
from xifedit import autodrop  # noqa: E402
from xifedit.db import EditorError  # noqa: E402

ME = 21828


class ListTests(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix="xifedit-autodrop-")
        self.list = autodrop.AutoDrop(self.dir)

    def test_empty_until_something_is_listed(self):
        self.assertEqual(self.list.get(ME), (True, []))
        self.assertFalse(os.path.exists(self.list.path), "reading writes nothing")

    def test_add_remove_and_switch(self):
        self.assertEqual(self.list.change(ME, add=[4112, 640, 4112]), (True, [4112, 640]))
        self.assertEqual(self.list.change(7, add=[880]), (True, [880]))
        self.assertEqual(self.list.change(ME, remove=[4112]), (True, [640]))
        self.assertEqual(self.list.change(ME, on=False), (False, [640]), "switched off, the list is kept")
        again = autodrop.AutoDrop(self.dir)
        self.assertEqual((again.get(ME), again.get(7)), ((False, [640]), (True, [880])))

    def test_gil_and_linkshells_are_refused(self):
        for item in (65535, 513, 514, 515, 0):
            with self.assertRaises(EditorError):
                self.list.change(ME, add=[4112, item])
        self.assertEqual(self.list.get(ME), (True, []), "nothing of a refused change is kept")

    def test_a_damaged_file(self):
        self.assertEqual(autodrop.parse("# note\n\nx on 1\n5 maybe 3\n6 on\n7 on 12 twelve 12 513 99999\n"),
                         {6: (True, []), 7: (True, [12])})

    def test_a_file_that_cannot_be_read_is_not_written_over(self):
        self.list.change(ME, add=[640])
        with open(self.list.path, "wb") as handle:
            handle.write(b"\xff\xfe\xff")
        with self.assertRaises(EditorError):
            self.list.change(ME, add=[641])
        with open(self.list.path, "rb") as handle:
            self.assertEqual(handle.read(), b"\xff\xfe\xff")


@unittest.skipIf(test_ingame.lupa is None, "lupa is not installed")
class AddonTests(unittest.TestCase):
    """What the add-on sends (request 0x028) for what is in the inventory."""

    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix="xifedit-autodrop-")
        self.list = autodrop.AutoDrop(self.dir)

    def game(self, cmd="xiloader.exe --server 127.0.0.1"):
        lua = test_ingame.AddonTests.load_addon(self, cmd)
        lua.globals().ASHITA_DIR = self.dir
        lua.execute("""
            clock, me, zoning, status, inv, drops = 100, 21828, 0, 0, {}, {}
            os.clock = function() return clock end
            AshitaCore.GetInstallPath = function() return ASHITA_DIR end
            AshitaCore.GetMemoryManager = function() return {
                GetInventory = function() return {
                    GetContainerCountMax = function() return 80 end,
                    GetContainerItem = function(self, bag, slot) return bag == 0 and inv[slot] or { Id = 0 } end } end,
                GetPlayer = function() return { GetIsZoning = function() return zoning end } end,
                GetEntity = function() return { GetStatus = function() return status end } end,
                GetParty = function() return { GetMemberServerId = function() return me end,
                                               GetMemberTargetIndex = function() return 1024 end } end } end
            AshitaCore.GetPacketManager = function() return { AddOutgoingPacket = function(self, id, b)
                drops[#drops + 1] = string.format('%X:%d:%d:%d', id, b[5] + b[6] * 256, b[9], b[10])
                if not keep then inv[b[10]] = nil end
            end } end
            function put(slot, id, count, flags) inv[slot] = { Id = id, Count = count, Flags = flags or 0 } end
            function run(seconds) for _ = 1, seconds * 10 do clock = clock + 0.1 fire('d3d_present') end end
        """)
        return lua

    def drops(self, lua):
        return list(lua.globals().drops.values())

    def test_listed_items_go_and_the_rest_stays(self):
        self.list.change(ME, add=[640, 880])
        lua = self.game()
        lua.execute("put(1, 640, 12); put(2, 4112, 3); put(5, 880, 1); run(5)")
        self.assertEqual(self.drops(lua), ["28:12:0:1", "28:1:0:5"])
        lua.execute("put(9, 640, 2); run(0.8)")
        self.assertEqual(len(self.drops(lua)), 2, "not the moment it lands")
        lua.execute("run(2)")
        self.assertEqual(self.drops(lua)[2:], ["28:2:0:9"], "one that comes in later goes too")

    def test_changes_to_the_list_are_seen_while_playing(self):
        lua = self.game()
        lua.execute("put(1, 640, 1); run(5)")
        self.assertEqual(self.drops(lua), [])
        self.list.change(ME, add=[640])
        lua.execute("run(5)")
        self.assertEqual(self.drops(lua), ["28:1:0:1"])
        self.list.change(ME, remove=[640])
        lua.execute("run(3); put(1, 640, 1); run(10)")
        self.assertEqual(len(self.drops(lua)), 1, "taken off the list: kept")

    def test_off_or_another_characters_list(self):
        self.list.change(ME, add=[640], on=False)
        self.list.change(ME + 1, add=[880])
        lua = self.game()
        lua.execute("put(1, 640, 1); put(2, 880, 1); run(10)")
        self.assertEqual(self.drops(lua), [])

    def test_worn_or_in_the_bazaar_stays(self):
        self.list.change(ME, add=[640])
        lua = self.game()
        lua.execute("put(1, 640, 1, 5); put(2, 640, 1, 25); run(10)")
        self.assertEqual(self.drops(lua), [])

    def test_not_while_zoning_in_an_event_or_logged_out(self):
        self.list.change(ME, add=[640])
        for wait, back in (("zoning = 1", "zoning = 0"), ("status = 4", "status = 0"), ("me = 0", "me = 21828")):
            lua = self.game()
            lua.execute(f"{wait}; put(1, 640, 1); run(10)")
            self.assertEqual(self.drops(lua), [], wait)
            lua.execute(f"{back}; run(3)")
            self.assertEqual(self.drops(lua), ["28:1:0:1"], back)

    def test_one_the_server_keeps_is_asked_for_three_times(self):
        self.list.change(ME, add=[640])
        lua = self.game()
        lua.execute("keep = true; put(1, 640, 1); run(120)")
        self.assertEqual(len(self.drops(lua)), 3)
        lua.execute("put(1, 640, 2); run(3)")
        self.assertEqual(self.drops(lua)[3:], ["28:2:0:1"], "its stack changed: tried again")

    def test_gil_and_linkshells_never_go(self):
        os.makedirs(os.path.dirname(self.list.path))
        with open(self.list.path, "w", encoding="utf-8") as handle:
            handle.write(f"{ME} on 65535 513 514 515\n")
        lua = self.game()
        lua.execute("put(1, 65535, 9); put(2, 513, 1); put(3, 514, 1); put(4, 515, 1); run(10)")
        self.assertEqual(self.drops(lua), [])

    def test_nothing_on_another_computers_server(self):
        self.list.change(ME, add=[640])
        lua = self.game("xiloader.exe --server 192.168.1.20")
        lua.execute("put(1, 640, 1); run(10)")
        self.assertEqual(self.drops(lua), [])


if __name__ == "__main__":
    unittest.main()
