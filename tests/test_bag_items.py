"""The Bags list's new parts, without a database: icons and help texts read from item records (itemart), when items came
into the bags (itemtimes), and the item type used for sorting (character.item_type).

    .venv\\Scripts\\python.exe -m unittest tests.test_bag_items -v

With XIF_CLIENT (or a client in the launcher's folder beside this repo) a few real items are read as well.
"""
import json
import os
import struct
import sys
import tempfile
import unittest
import zlib

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)

from xifedit import i18n, itemart, itemtimes  # noqa: E402
from xifedit.character import item_type  # noqa: E402
from xifedit.clientnames import ITEM_RECORD  # noqa: E402

_UNROTATE = bytes(((b << 5) | (b >> 3)) & 0xFF for b in range(256))     # the opposite of clientnames._ROTATE


def make_record(item_id=4096, texts=("Fire Crystal", "fire crystal", "fire crystals", "A crystal."), bits=8,
                height=32, palette_alpha=0x80, races=None):
    """An un-rotated item record with a string table at 0x10 and a 32 x 32 icon: left half colour 1, right half 0."""
    rec = bytearray(ITEM_RECORD)
    struct.pack_into("<I", rec, 0, item_id)
    if races is not None:
        struct.pack_into("<H", rec, itemart.RACES_AT, races)
    at = 0x10
    struct.pack_into("<I", rec, at, len(texts))
    pos = 0x60
    for k, t in enumerate(texts):
        struct.pack_into("<II", rec, at + 4 + k * 8, pos, 0)
        raw = t.encode("cp932") + b"\x00"
        rec[at + pos + 0x1C:at + pos + 0x1C + len(raw)] = raw
        pos += len(raw) + 4
    bmp = itemart.ICON_AT + 4 + 17
    struct.pack_into("<IiiHH", rec, bmp, 40, 32, height, 1, bits)
    px_at = bmp + 40
    if bits == 8:
        pal = bytearray(1024)
        pal[4:8] = bytes((0x10, 0x20, 0x30, palette_alpha))            # colour 1: B G R A
        rec[px_at:px_at + 1024] = pal
        pixels = bytearray(32 * 32)
        for y in range(32):
            for x in range(16):
                pixels[y * 32 + x] = 1
        pixels[0] = 0 if height > 0 else 1                              # (bottom-left when stored bottom up)
        rec[px_at + 1024:px_at + 2048] = pixels
        size = 17 + 40 + 1024 + 1024
    else:
        size = 17 + 40 + 4096
        for i in range(1024):
            rec[px_at + i * 4:px_at + i * 4 + 4] = bytes((1, 2, 3, 0x40))
    struct.pack_into("<I", rec, itemart.ICON_AT, size)
    return bytes(rec)


def read_png(data):
    """(width, height, RGBA rows) of a PNG written by itemart.png."""
    assert data.startswith(b"\x89PNG\r\n\x1a\n")
    w, h = struct.unpack(">II", data[16:24])
    at, idat = 8, b""
    while at < len(data):
        n = struct.unpack(">I", data[at:at + 4])[0]
        kind = data[at + 4:at + 8]
        if kind == b"IDAT":
            idat += data[at + 8:at + 8 + n]
        at += 12 + n
    raw = zlib.decompress(idat)
    rows = [raw[y * (w * 4 + 1) + 1:(y + 1) * (w * 4 + 1)] for y in range(h)]
    return w, h, rows


class IconTests(unittest.TestCase):
    def test_palette_icon(self):
        w, h, px = itemart.icon_rgba(make_record())
        self.assertEqual((w, h), (32, 32))
        self.assertEqual(px[4:8], bytes((0x30, 0x20, 0x10, 0xFF)), "colour 1 as R G B, alpha 0x80 = opaque")
        self.assertEqual(px[16 * 4 + 3], 0, "the right half is see-through")
        last_row = (h - 1) * w * 4
        self.assertEqual(px[last_row + 3], 0, "the first stored row is the bottom one")
        self.assertEqual(px[3], 0xFF)

    def test_top_down_and_half_alpha(self):
        _w, _h, px = itemart.icon_rgba(make_record(height=-32, palette_alpha=0x40))
        self.assertEqual(px[3], 0x80, "alpha 0x40 of 0x80 is half")

    def test_32_bit_icon(self):
        _w, _h, px = itemart.icon_rgba(make_record(bits=32))
        self.assertEqual(px[:4], bytes((3, 2, 1, 0x80)))

    def test_no_icon(self):
        rec = bytearray(make_record())
        struct.pack_into("<I", rec, itemart.ICON_AT, 0)
        self.assertIsNone(itemart.icon_rgba(bytes(rec)))
        empty = bytearray(make_record())
        bmp = itemart.ICON_AT + 4 + 17
        empty[bmp + 40:bmp + 40 + 1024] = bytes(1024)                       # every colour see-through
        self.assertIsNone(itemart.icon_rgba(bytes(empty)), "an icon with nothing to see")
        self.assertIsNone(itemart.icon_rgba(b"short"))

    def test_png(self):
        w, h, rows = read_png(itemart.png(*itemart.icon_rgba(make_record())))
        self.assertEqual((w, h, len(rows[0])), (32, 32, 128))
        self.assertEqual(rows[1][:4], bytes((0x30, 0x20, 0x10, 0xFF)))

    def test_help_text(self):
        self.assertEqual(itemart.help_text(make_record(), english=True), "A crystal.")
        self.assertEqual(itemart.help_text(make_record(texts=("炎のクリスタル", "炎のクリスタル。")), english=False), "炎のクリスタル。")
        self.assertIsNone(itemart.help_text(make_record(texts=(".", ".", ".", ".")), english=True), "unused ids")
        self.assertIsNone(itemart.help_text(make_record(texts=("Name",)), english=True))

    def test_no_table_pointing_into_itself(self):
        """(Japanese names of some gear were "\\x14": a run of numbers at 0x18 looked like a table whose texts start
        inside it.) A table's texts come after it."""
        from xifedit.clientnames import item_strings
        rec = bytearray(0x300)
        struct.pack_into("<III", rec, 0x08, 1, 0, 0)                     # count 1, text at offset 0: inside itself
        rec[0x08 + 0x1C] = 0x14
        struct.pack_into("<III", rec, 0x30, 1, 0x40, 0)
        rec[0x30 + 0x40 + 0x1C:0x30 + 0x40 + 0x1C + 5] = b"Name\x00"
        self.assertEqual(item_strings(bytes(rec)), ["Name"])

    def test_reads_from_dat_files(self):
        """ItemArt finds a record by its id in a client folder (VTABLE / FTABLE point at the files)."""
        game = tempfile.mkdtemp(prefix="xifedit-client-")
        fid = itemart.ITEM_FILES_EN[0]
        vt = bytearray(fid + 1)
        vt[fid] = 1
        ft = bytearray((fid + 1) * 2)
        struct.pack_into("<H", ft, fid * 2, (5 << 7) | 7)                   # ROM/5/7.DAT
        with open(os.path.join(game, "VTABLE.DAT"), "wb") as f:
            f.write(vt)
        with open(os.path.join(game, "FTABLE.DAT"), "wb") as f:
            f.write(ft)
        os.makedirs(os.path.join(game, "ROM", "5"))
        with open(os.path.join(game, "ROM", "5", "7.DAT"), "wb") as f:
            f.write(make_record(1).translate(_UNROTATE) + make_record(4096, races=0x60).translate(_UNROTATE))
        art = itemart.ItemArt(game)
        self.assertTrue(art.available())
        self.assertIsNotNone(art.icon(4096))
        self.assertIsNone(art.icon(9999))
        self.assertEqual(art.help(4096, "en"), "A crystal.")
        self.assertIsNone(art.help(4096, "ja"), "no Japanese files here")
        self.assertEqual(struct.unpack_from("<H", art._record(4096, "en"), itemart.RACES_AT)[0], 0x60)
        self.assertIsNone(itemart.ItemArt("").icon(4096), "no client: no icons")


class RealClientTests(unittest.TestCase):
    """A few real items, when a client is on this PC."""

    @classmethod
    def setUpClass(cls):
        game = os.environ.get("XIF_CLIENT")
        if not game:
            for kit in (os.environ.get("XIF_KIT"), os.path.join(ROOT, "..", "xifo-kit"), r"D:\XIForeverOffline"):
                try:
                    with open(os.path.join(kit or "", "config.json"), encoding="utf-8-sig") as f:
                        game = json.load(f).get("ffxi_client_dir")
                    break
                except (OSError, ValueError):
                    continue
        cls.art = itemart.ItemArt(game or "")
        if not cls.art.available():
            raise unittest.SkipTest("no FFXI client on this PC")

    def test_items(self):
        self.assertEqual(read_png(self.art.icon(4096))[:2], (32, 32), "Fire Crystal has its icon")
        self.assertEqual(self.art.help(4096, "en"), "A crystal infused with fire energy.")
        self.assertIn("DMG:11", self.art.help(17440, "en"), "Kraken Club: the stats are in the help text")
        self.assertIn("隔264", self.art.help(17440, "ja"))
        self.assertIsNotNone(self.art.icon(23040), "armour 2 (0xD974) is read")
        races = struct.unpack_from("<H", self.art._record(12886, "en"), itemart.RACES_AT)[0]
        self.assertEqual(races, 0x60, "Tarutaru Braccae: Tarutaru male and female")


class ItemTimesTests(unittest.TestCase):
    def test_carry(self):
        first = itemtimes.carry(None, {(0, 1): 4096, (0, 2): 17440}, 100)
        self.assertEqual(first, {"0:1": [4096, None], "0:2": [17440, None]}, "the first look: before tracking")
        nxt = itemtimes.carry(first, {(0, 1): 4096, (0, 2): 17440, (0, 3): 4112}, 200)
        self.assertEqual(nxt["0:3"], [4112, 200], "a new item: the time it was seen")
        self.assertIsNone(nxt["0:1"][1])
        moved = itemtimes.carry(nxt, {(1, 5): 4112, (0, 1): 4096, (0, 2): 17440}, 300)
        self.assertEqual(moved["1:5"], [4112, 200], "moved to the Mog Safe: keeps its time")
        swapped = itemtimes.carry(moved, {(0, 1): 17440, (0, 2): 4096, (1, 5): 4112}, 400)
        self.assertEqual((swapped["0:1"][1], swapped["0:2"][1]), (None, None), "swapped places: both keep theirs")
        another = itemtimes.carry(swapped, {(0, 1): 17440, (0, 2): 4096, (1, 5): 4112, (1, 6): 4112}, 500)
        self.assertEqual(another["1:6"], [4112, 500], "a second one of the same kind is new")
        replaced = itemtimes.carry(another, {(0, 1): 4509, (0, 2): 4096, (1, 5): 4112, (1, 6): 4112}, 600)
        self.assertEqual(replaced["0:1"], [4509, 600], "another item in a slot: new")

    def test_update_saves_and_reads_back(self):
        path = os.path.join(tempfile.mkdtemp(prefix="xifedit-times-"), "t.json")
        t = itemtimes.ItemTimes(path)
        got, since = t.update(7, {(0, 1): 4096}, now=100)
        self.assertEqual((got, since), ({(0, 1): None}, 100))
        got, since = t.update(7, {(0, 1): 4096, (0, 2): 4112}, now=200)
        self.assertEqual((got[(0, 2)], since), (200, 100))
        again = itemtimes.ItemTimes(path)
        got, _since = again.update(7, {(0, 1): 4096, (0, 2): 4112}, now=300)
        self.assertEqual(got[(0, 2)], 200, "kept across runs")
        self.assertNotEqual(itemtimes.path_for(r"C:\a"), itemtimes.path_for(r"C:\b"), "one file per world")


class LiveTests(unittest.TestCase):
    """live.py: the requests the editor hands the running world, and its answers (a fake server answers here)."""

    def setUp(self):
        from xifedit import live
        self.live_mod = live
        self.server = tempfile.mkdtemp(prefix="xifedit-live-")
        os.makedirs(os.path.join(self.server, "log"))
        self.now = [1000.0]
        self.live = live.Live(self.server, clock=lambda: self.now[0], sleep=self.serve)
        self.answer = lambda line: "ok|done " + line.split()[4]        # the fake server's answer to a request line
        self.served = []

    def serve(self, seconds):
        """Time passes; the fake server takes the request file, if there is one, and answers it."""
        self.now[0] += seconds
        req = os.path.join(self.server, "log", self.live_mod.REQUESTS)
        if os.path.exists(req):
            with open(req, encoding="utf-8") as f:
                lines = f.read().splitlines()
            os.remove(req)
            self.served.extend(lines)
            with open(os.path.join(self.server, "log", self.live_mod.ANSWERS), "a", encoding="utf-8") as f:
                for line in lines:
                    f.write(f"{line.split()[0]}|{self.answer(line)}\n")

    def test_alive(self):
        beat = os.path.join(self.server, "log", self.live_mod.ALIVE)
        self.assertIsNone(self.live.alive(), "no heartbeat file")
        with open(beat, "w") as f:
            f.write("2.3.0 995")
        self.assertEqual(self.live.alive(), "2.3.0")
        self.now[0] = 1100
        self.assertIsNone(self.live.alive(), "an old heartbeat: the world stopped")

    def test_send_and_answers(self):
        out = self.live.send(7, "ja", [("remove", [0, 4, 4112]), ("remove", [5, 1, 4096])])
        self.assertEqual(out, [("ok", "done 0"), ("ok", "done 5")])
        self.assertTrue(all(" 7 ja remove " in line for line in self.served))
        self.assertFalse(os.path.exists(os.path.join(self.server, "log", self.live_mod.ANSWERS)), "answers taken")

    def test_others_answers_are_kept(self):
        with open(os.path.join(self.server, "log", self.live_mod.ANSWERS), "w", encoding="utf-8") as f:
            f.write("someone-else|ok|theirs\n")
        self.live.send(7, "en", [("remove", [0, 4, 4112])])
        with open(os.path.join(self.server, "log", self.live_mod.ANSWERS), encoding="utf-8") as f:
            self.assertEqual(f.read(), "someone-else|ok|theirs\n")

    def test_no_answer_in_time(self):
        self.answer = None
        self.live.sleep = lambda s: self.now.__setitem__(0, self.now[0] + s)    # a world that never reads
        self.assertEqual(self.live.send(7, "en", [("remove", [0, 4, 4112])]), [("timeout", "")])

    def test_detokenize(self):
        text = "{it:4112|potion}×2をかばんから削除しました。{ki:3|map}"
        self.assertEqual(self.live_mod.detokenize(text, lambda i, en: "ポーション" if i == 4112 else en),
                         "ポーション×2をかばんから削除しました。map")


class RestartTests(unittest.TestCase):
    """restarts.py: the launcher's word that it takes requests, one request and its answer, the version on disk."""

    def setUp(self):
        from xifedit import restarts
        self.r = restarts
        self.kit = tempfile.mkdtemp(prefix="xifedit-kit-")
        os.makedirs(os.path.join(self.kit, "logs"))

    def write(self, name, data):
        with open(os.path.join(self.kit, "logs", name), "w", encoding="utf-8") as f:
            json.dump(data, f)

    def test_launcher_alive(self):
        self.assertIsNone(self.r.launcher_alive(self.kit, now=100), "no file: no launcher")
        self.write("launcher-alive.json", {"at": 95, "requests": 1, "state": "kept"})
        self.assertEqual(self.r.launcher_alive(self.kit, now=100), "kept")
        self.assertIsNone(self.r.launcher_alive(self.kit, now=200), "an old file: the launcher has gone")
        self.write("launcher-alive.json", {"at": 95, "state": "kept"})
        self.assertIsNone(self.r.launcher_alive(self.kit, now=100), "a launcher that takes no requests")

    def test_ask_launcher(self):
        now = [1000.0]

        def launcher(seconds):                  # time passes; the fake launcher answers the request it finds
            now[0] += seconds
            req = os.path.join(self.kit, "logs", "launcher-request.json")
            if os.path.exists(req):
                with open(req, encoding="utf-8") as f:
                    asked = json.load(f)
                os.remove(req)
                self.write("launcher-response.json", {"id": asked["id"], "ok": asked["action"] == "restart",
                                                      "message": "restarting"})
        self.assertEqual(self.r.ask_launcher(self.kit, "restart", clock=lambda: now[0], sleep=launcher), (True, "restarting"))
        self.write("launcher-response.json", {"id": "someone-else", "ok": True})
        self.assertEqual(self.r.ask_launcher(self.kit, "restart", wait=3, clock=lambda: now[0],
                                             sleep=lambda s: now.__setitem__(0, now[0] + s)), (None, ""),
                         "only its own answer counts; none in time")

    def test_version_on_disk(self):
        pkg = tempfile.mkdtemp(prefix="xifedit-pkg-")
        with open(os.path.join(pkg, "__init__.py"), "w", encoding="utf-8") as f:
            f.write('"""x"""\n__version__ = "9.8.7"\n')
        self.assertEqual(self.r.version_on_disk(pkg), "9.8.7")             # upstream's alone: no own.py
        with open(os.path.join(pkg, "own.py"), "w", encoding="utf-8") as f:
            f.write("VERSION = '0.4.2'\n")
        self.assertEqual(self.r.version_on_disk(pkg), "9.8.7+0.4.2")
        self.assertIsNone(self.r.version_on_disk(os.path.join(pkg, "gone")))
        from xifedit import own
        self.assertEqual(self.r.version_on_disk(os.path.join(ROOT, "xifedit")), own.FULL)


class ItemTypeTests(unittest.TestCase):
    def test_order_and_label(self):
        i18n.set_lang("en")
        wkey, wlabel = item_type("Weapons->Sword")
        akey, alabel = item_type("Armor->Head")
        okey, _ = item_type("Others->Not sold at auction")
        self.assertLess(wkey, akey)
        self.assertLess(akey, okey)
        self.assertEqual((wlabel, alabel), ("Weapons: Sword", "Armor: Head"))


if __name__ == "__main__":
    unittest.main()
