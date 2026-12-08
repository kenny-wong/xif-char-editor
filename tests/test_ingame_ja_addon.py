"""The in-game add-on with Japanese game names: the language switch (command and header toggle), the saved choice
and the desktop app's choice on a first run, the Japanese font, game names from the game (items, quests and missions
from d_msg files, key items) and the game's Japanese terms (bags, jobs, nations, skills...), Japanese search, and
server answers for a Japanese player (%XX and name tokens). The window's own words stay English. The real add-on runs
in LuaJIT (lupa) with the game, its resource manager and Windows stood in for. English is tests/test_ingame.py's.

    .venv\\Scripts\\python.exe -m unittest tests.test_ingame_ja_addon
"""
import os
import re
import shutil
import tempfile
import unittest

from tests.test_i18n import dmsg
from tests.test_ingame import ADDON, ITEM_SQL, KEY_ITEMS_LUA, QUESTS_LUA, SPELL_SQL, TITLES_LUA, _read, lupa

HEADER = "SET @CRYSTALS = 35; -- Crystals\nSET @MEDICINES = 33; -- Medicines\nSET @GENERAL_TYPE = 1;\n"
MISSIONS_LUA = """xi.mission.id =
{
    [xi.mission.area[xi.mission.log_id.SANDORIA]] =
    {
        SMASH_THE_ORCISH_SCOUTS = 0,
        BAT_HUNT                = 1,
    },
}
"""
# Japanese names the stand-in game has: some kept as Shift JIS (as the game keeps them), some as UTF-8
FIRE_JA, POTION_JA, QUEST_JA, MISSION_JA, KI_JA = 'ファイアクリスタル', 'ポーション', 'ナイトの試練', 'オークの斥候を討て', 'ゼルハン鉱山の報告書'
QUEST_FILE, MISSION_FILE = 55586, 55595


def escape(text):
    """As the server writes Japanese chat lines: every byte >= 0x80 and every % as %XX."""
    return "".join(f"%{b:02X}" if b >= 0x80 or b == 0x25 else chr(b) for b in text.encode("utf-8"))


@unittest.skipIf(lupa is None, "lupa is not installed")
class JapaneseAddonTests(unittest.TestCase):

    def setUp(self):
        self.root = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.root, True)
        for folder in ("server/sql", "server/scripts/globals", "server/scripts/enum", "Ashita", "Windows/Fonts",
                       "LocalAppData/XIForeverCharEditor", "dats"):
            os.makedirs(os.path.join(self.root, folder))
        for rel, text in (("server/sql/item_basic.sql", HEADER + ITEM_SQL),
                          ("server/sql/spell_list.sql", SPELL_SQL),
                          ("server/scripts/globals/quests.lua", QUESTS_LUA),
                          ("server/scripts/globals/missions.lua", MISSIONS_LUA),
                          ("server/scripts/enum/key_item.codegen.lua", KEY_ITEMS_LUA),
                          ("server/scripts/enum/title.codegen.lua", TITLES_LUA)):
            with open(os.path.join(self.root, rel), "w", encoding="utf-8") as f:
                f.write(text)
        # the game's d_msg files: the San d'Oria quest log (each entry carries its quest id) and mission log
        self.write("dats/quests.dat", dmsg([[102, "古傷", "x"], [29, QUEST_JA, "説明"]]))
        self.write("dats/missions.dat", dmsg([[MISSION_JA], ["コウモリ狩り"]], table=False, encrypted=False, entry_size=64))

    def write(self, rel, data):
        with open(os.path.join(self.root, rel), "wb") as f:
            f.write(data)

    def path(self, rel):
        return os.path.join(self.root, rel)

    def font(self):
        self.write("Windows/Fonts/meiryo.ttc", b"font")

    def addon(self, settings=None, saved=None):
        """The add-on loaded in a game started for this PC, with the window open and a character on screen."""
        if settings is not None:
            with open(self.path("LocalAppData/XIForeverCharEditor/settings.json"), "w", encoding="utf-8") as f:
                f.write(settings)
        if saved is not None:
            os.makedirs(self.path("Ashita/config/addons/xifedit"), exist_ok=True)
            with open(self.path("Ashita/config/addons/xifedit/lang.txt"), "w") as f:
                f.write(saved)
        lua = lupa.LuaRuntime(unpack_returned_tuples=True)
        g = lua.globals()
        g.ASHITA_DIR = self.path("Ashita") + os.sep
        g.ENV = lua.table_from({"LOCALAPPDATA": self.path("LocalAppData"), "WINDIR": self.path("Windows")})
        g.FILES = lua.table_from({QUEST_FILE: self.path("dats/quests.dat"), MISSION_FILE: self.path("dats/missions.dat")})
        # Shift JIS -> UTF-8 (the add-on asks Windows; here, the names this test uses)
        names = (FIRE_JA, QUEST_JA, MISSION_JA, KI_JA, "古傷", "コウモリ狩り")
        g.SJIS = lua.table_from({n.encode("cp932"): n.encode("utf-8") for n in names})
        g.FIRE_SJIS = FIRE_JA.encode("cp932")
        g.MKDIR = lambda p: os.makedirs(p, exist_ok=True)
        lua.execute("""
            addon = {}
            sent, typed, handlers, printed, fonts, pushes, pops, titles = {}, {}, {}, {}, {}, 0, 0, {}
            print = function(s) printed[#printed + 1] = s end
            os.getenv = function(k) return ENV[k] end
            XIFEDIT_SJIS = function(s) return SJIS[s] end
            package.loaded['common'] = true
            package.loaded['ffi'] = {
                cdef = function() end,
                C = { GetCommandLineW = function() return 'w' end,
                      WideCharToMultiByte = function() return 40 end },
                new = function() return {} end,
                string = function() return 'xiloader.exe --server 127.0.0.1' end,
            }
            local items = {
                [4096] = { Name = { 'Fire Crystal', FIRE_SJIS, 'Fire Crystal' }, StackSize = 12, Flags = 0 },
                [4112] = { Name = { 'Potion', POTION_UTF8, 'Potion' }, StackSize = 12, Flags = 0 },
                [9091] = { Name = { 'Rare Rod' }, StackSize = 1, Flags = 0xC000 } }
            local strings = { ['keyitems.names'] = { [1] = KI_JA_UTF8 } }
            local rm = {
                GetItemById = function(self, id) return items[id] end,
                GetSpellById = function(self, id) return nil end,
                GetString = function(self, tbl, id, lang)
                    if lang == 1 and strings[tbl] then return strings[tbl][id] end
                    return nil
                end,
                GetFilePath = function(self, id) return FILES[id] end,
            }
            AshitaCore = {
                GetInstallPath = function() return ASHITA_DIR end,
                GetResourceManager = function() return rm end,
                GetPacketManager = function() return { AddOutgoingPacket = function(self, id, bytes)
                    local s = {}
                    for i = 9, #bytes do if bytes[i] == 0 then break end s[#s + 1] = string.char(bytes[i]) end
                    sent[#sent + 1] = table.concat(s)
                end } end,
                GetChatManager = function() return { QueueCommand = function() end } end,
                GetMemoryManager = function() return { GetInventory = function() return {
                    GetContainerCountMax = function(self, bag) return bag == 0 and 81 or 0 end,
                    GetContainerItem = function() return { Id = 0 } end,
                } end, GetPlayer = function() return { HasSpell = function() return false end } end } end,
            }
            ashita = { events = { register = function(event, name, fn) handlers[event] = fn end },
                       fs = { create_directory = function(p) MKDIR(p) return true end } }
            string.args = function(s) local t = {} for w in s:gmatch('%S+') do t[#t + 1] = w end return t end
            function fire(event, e) return handlers[event](e) end
            click, typed, drawn, selectables = {}, {}, {}, {}
            package.loaded['imgui'] = setmetatable({
                AddFontFromFileTTF = function(path, size) fonts[#fonts + 1] = path return { path = path, size = size } end,
                PushFont = function(font) pushes = pushes + 1 end,
                PopFont = function() pops = pops + 1 end,
            }, { __index = function(t, k)
                return function(a, b)
                    if k == 'Begin' then titles[#titles + 1] = a end
                    if k:sub(1, 5) == 'Begin' then return true end
                    if k == 'Text' or k == 'TextWrapped' then drawn[#drawn + 1] = a end
                    if k == 'TextColored' then drawn[#drawn + 1] = b end
                    if k == 'Selectable' then selectables[#selectables + 1] = a end
                    if (k == 'InputText' or k == 'InputInt') and typed[a] ~= nil then
                        if b[1] ~= typed[a] then b[1] = typed[a] return true end
                        return false
                    end
                    if k == 'Button' or k == 'SmallButton' or k == 'Selectable' then
                        for _, c in ipairs(click) do if a:find(c, 1, true) == 1 then return true end end
                    end
                    return false
                end
            end })
            function frame(buttons) click = buttons or {} drawn = {} selectables = {} fire('d3d_present') click = {} end
            function hear(lines) for _, m in ipairs(lines) do fire('text_in', { message = 'xifedit:' .. m }) end end
            function state() hear({ 'char|A|BLM|5|-|0|10|50', 'jobs|BLM=5', 'rules|75|50,55,60|999999999', 'end|state' }) end
        """.replace("POTION_UTF8", repr(POTION_JA)).replace("KI_JA_UTF8", repr(KI_JA)))
        lua.execute(_read(ADDON))
        lua.execute("fire('load')")
        lua.execute("fire('command', { command = '/xifedit' }); hear({ 'hello|0.5|private' }); state(); frame()")
        return lua

    def drawn(self, lua):
        return list(lua.globals().drawn.values())

    def sent(self, lua):
        return list(lua.globals().sent.values())

    def printed(self, lua):
        return list(lua.globals().printed.values())

    def saved(self):
        try:
            with open(self.path("Ashita/config/addons/xifedit/lang.txt")) as f:
                return f.read()
        except OSError:
            return None

    def japanese(self, settings='{"lang": "ja"}'):
        """Japanese game names from the start (the desktop app's choice), the server told and answering with them."""
        self.font()
        lua = self.addon(settings=settings)
        self.assertEqual(self.sent(lua)[-1], "!xifedit lang ja")
        lua.execute("hear({ 'lang|ja', 'end|lang' }); frame()")
        return lua

    # ---- the switch
    def test_command_switches_saves_and_tells_the_server(self):
        self.font()
        lua = self.addon()
        self.assertIn("Jobs", self.drawn(lua))                       # English to start with: nothing saved, no desktop choice
        self.assertEqual(self.sent(lua), ["!xifedit hello", "!xifedit state"])
        lua.execute("fire('command', { command = '/xifedit lang ja' })")
        self.assertEqual(self.saved(), "ja")
        self.assertEqual(self.printed(lua)[-1], "[xifedit] Game names are in Japanese (the window stays in English).")
        lua.execute("frame()")
        self.assertEqual(self.sent(lua)[-1], "!xifedit lang ja")
        lua.execute("hear({ 'lang|ja', 'end|lang' }); frame()")
        drawn = self.drawn(lua)
        self.assertIn("Jobs", drawn)                                   # the window's words stay English
        self.assertIn("Level cap", drawn)
        self.assertIn("Pending changes", drawn)
        self.assertIn("黒魔道士", drawn)                                # the game's names in Japanese
        self.assertTrue(lua.eval("pushes > 0 and pushes == pops"))   # the Japanese font, pushed and popped
        self.assertIn("XI Forever Character Editor###xifedit", list(lua.globals().titles.values()))
        # the header's toggle takes it back to English
        lua.execute("frame({ 'English##xifedit_langen' }); frame()")
        self.assertEqual(self.sent(lua)[-1], "!xifedit lang en")
        self.assertEqual(self.saved(), "en")
        self.assertIn("Jobs", self.drawn(lua))
        self.assertNotIn("黒魔道士", self.drawn(lua))
        lua.execute("hear({ 'lang|en', 'end|lang' }); frame({ '日本語##xifedit_langja' }); frame()")
        self.assertEqual(self.sent(lua)[-1], "!xifedit lang ja")

    def test_saved_choice_then_the_desktop_apps(self):
        self.font()
        lua = self.addon(settings='{"folder": "C:/x", "lang": "ja"}')     # first run: the desktop app's choice
        self.assertTrue(self.printed(lua)[0].startswith("[xifedit] Character Editor v"))
        self.assertIn("黒魔道士", self.drawn(lua))
        lua = self.addon(settings='{"lang": "ja"}', saved="en")            # the add-on's own choice comes first
        self.assertIn("Type /xifedit to open it.", self.printed(lua)[0])
        self.assertNotIn("黒魔道士", self.drawn(lua))
        self.assertNotIn("!xifedit lang ja", self.sent(lua))

    def test_without_a_japanese_font_japanese_cannot_be_picked(self):
        lua = self.addon(settings='{"lang": "ja"}')                        # no font in Windows\Fonts
        self.assertIn("Jobs", self.drawn(lua))
        self.assertTrue(any(str(d).startswith("Japanese game names need a Japanese font") for d in self.drawn(lua)))
        lua.execute("fire('command', { command = '/xifedit lang ja' }); frame({ 'Japanese##xifedit_langja' }); frame()")
        self.assertIn("Jobs", self.drawn(lua))
        self.assertTrue(any("Japanese game names need a Japanese font" in p for p in self.printed(lua)))
        self.assertIsNone(self.saved())
        self.assertNotIn("!xifedit lang ja", self.sent(lua))
        self.assertEqual(list(lua.globals().fonts.values()), [])

    # ---- names from the game
    def test_item_names_search_and_categories(self):
        lua = self.japanese()
        lua.execute("frame({ 'Items & Gil' }); typed['##xifedit_find'] = 'ふぁいあ'; for i = 1, 30 do frame() end")
        drawn = self.drawn(lua)
        self.assertIn(FIRE_JA, drawn)                                  # Shift JIS in the game, UTF-8 on screen
        self.assertNotIn(POTION_JA, drawn)
        self.assertIn("Fire Crystal  -  stack 12", drawn)              # (the English name under it)
        self.assertTrue(any(s.startswith("  クリスタル  (") for s in lua.globals().selectables.values()))
        lua.execute("typed['##xifedit_find'] = 'ＰＯＴ'; frame()")      # full-width finds the English name too
        self.assertIn(POTION_JA, self.drawn(lua))
        lua.execute("typed['##xifedit_find'] = 'ふぁいあ'; frame(); frame({ 'Add##xifedit_add4096' }); frame()")
        self.assertIn(f"1. Give 1 x {FIRE_JA} -> かばん", self.drawn(lua))

    def test_quest_and_mission_names_from_the_games_files(self):
        lua = self.japanese()
        lua.execute("hear({ 'eras|ROTZ,COP' }); state(); frame({ 'Quests' })")
        lua.execute("hear({ 'qs|log=0,29=2', 'end|query' }); typed['##xifedit_questfind'] = 'ないと'; frame()")
        drawn = self.drawn(lua)
        self.assertIn(QUEST_JA, drawn)                                 # quest 29, by the id in the entry
        self.assertNotIn("古傷", drawn)                                 # (not a match for ないと)
        lua.execute("frame({ 'Not started##xifedit_q0_29none' }); frame()")
        self.assertIn(f"1. Quest '{QUEST_JA}' -> not started", self.drawn(lua))
        lua.execute("hear({ 'nation|0|2,1,1|300|0|sandoria=325/5,bastok=0/1,windurst=0/1,norg=0/1' }); state()")
        lua.execute("frame({ 'Nation & missions' })")
        lua.execute("hear({ 'ms|log=0,1:1:1-1:Smash the Orcish Scouts,2:0:1-2:Bat Hunt', 'end|query' }); frame()")
        drawn = self.drawn(lua)
        self.assertIn(f"1-1  {MISSION_JA}", drawn)                     # by its id in the world's missions.lua
        self.assertIn("1-2  コウモリ狩り", drawn)
        self.assertIn("Ranks: サンドリア 2, バストゥーク 1, ウィンダス 1. Rank points 300.", drawn)

    def test_key_items_by_japanese_name(self):
        lua = self.japanese()
        lua.execute("frame({ 'Key items & titles' }); hear({ 'kis|1744', 'end|query' }); frame()")
        drawn = self.drawn(lua)
        self.assertIn(KI_JA, drawn)
        self.assertIn("Job Gesture Paladin", drawn)                      # no Japanese name: the English one
        lua.execute("typed['##xifedit_kifind'] = 'ぜるはん'; frame()")
        self.assertEqual([d for d in self.drawn(lua) if d in (KI_JA, "Job Gesture Paladin")], [KI_JA])

    def test_every_tab_draws_with_japanese_names(self):
        lua = self.japanese()
        lua.execute("""hear({ 'char|A|BLM|5|-|0|10|50', 'jobs|BLM=5', 'skills|12=10/15', 'crafts|60/40,48=0,50=12',
                              'ws|SAVAGE_BLADE=0', 'eras|TOAU', 'unlocked|WAR,BLM|0|WAR,BLM',
                              'nation|0|2,1,1|300|0|sandoria=325/5', 'rules|75|50,55,60|999999999', 'end|state' })""")
        expect = {"Bags": "かばん", "Spells": "黒26", "Skills": "両手棍", "Desktop app only": "Backups",
                  "Jobs": "黒魔道士", "Points & unlocks": "サンドリアのコンクェストポイント"}
        for tab, text in expect.items():
            lua.execute(f"frame({{ '{tab}##' }}); frame()")
            if tab == "Points & unlocks":
                lua.execute("hear({ 'pt|sandoria_cp=100', 'ft|merits=2,meritmax=30,inv=80,gobbie=0,start=30,outposts=32,"
                            "lexp=0,lnow=5,runic=0,pup=0', 'hp|0', 'sg|', 'at|', 'end|query' }); frame({ '> ホームポイント' }); frame()")
            drawn = [str(d) for d in self.drawn(lua)] + [str(t) for t in lua.globals().selectables.values()]
            self.assertFalse(any(d.startswith("Window error") for d in drawn), (tab, drawn[:3]))
            self.assertTrue(any(text in d for d in drawn), (tab, text))
        self.assertIn("   Southern San d'Oria #1", self.drawn(lua))     # (no zone names in this game: English)
        lua.execute("frame({ 'Key items & titles##' }); hear({ 'kis|', 'end|query' }); frame({ 'Titles##xifedit_kvtitles' })")
        lua.execute("frame(); hear({ 'ti|cur=209,209', 'end|query' }); frame()")
        self.assertIn("Shown title", self.drawn(lua))

    # ---- the server's answers for a Japanese player
    def test_answers_are_decoded_and_names_filled_in(self):
        lua = self.japanese()
        lua.execute("frame({ 'Items & Gil' }); typed['##xifedit_find'] = 'ふぁいあ'; for i = 1, 30 do frame() end")
        lua.execute("frame({ 'Add##xifedit_add4096' }); frame({ 'Apply' })")
        self.assertEqual(self.sent(lua)[-1], "!xifedit give 4096 1 0")
        answer = escape("1 x {it:4096|fire crystal} put in the inventory, on its way to the モグサッチェル (100%).")
        cut = answer.index("%E3%83%A2")                             # a cut mid-sentence, before the bag
        lua.globals().LINES = lua.table_from({1: "done|" + answer[:cut], 2: "more|" + answer[cut:]})
        lua.execute("hear(LINES); state(); frame()")
        self.assertIn(f"1 x {FIRE_JA} put in the inventory, on its way to the モグサッチェル (100%%).",
                      self.drawn(lua))                                 # (%% as Ashita's Text wants)

    def test_a_japanese_refusal_before_the_language_was_told(self):
        self.font()
        lua = self.addon()                                             # English window, the server still in Japanese
        lua.globals().LINE = "refused|coop|" + escape("No モグサック in {zone:244|Upper Jeuno}.")
        lua.execute("hear({ LINE }); frame()")
        self.assertIn("No モグサック in Upper Jeuno.", self.drawn(lua))  # decoded; the English window keeps the fallback


    # ---- the window's own words
    def test_no_japanese_sentences_in_the_addon(self):
        """Japanese only in game terms: no quoted Japanese text in the add-on reads as a sentence or a label."""
        texts = re.findall(r"'([^'\n]*[^\x00-\x7f][^'\n]*)'", _read(ADDON))
        self.assertTrue(texts)                                         # the game-term tables are there
        self.assertEqual([t for t in texts if re.search("[\u3001\u3002\u300c\u300d\uff08\uff09\u2192]", t)], [])


if __name__ == "__main__":
    unittest.main()
