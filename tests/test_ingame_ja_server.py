"""The in-game editor's server half for a Japanese player (ingame/server/xifedit.lua): "!xifedit lang ja|en", answers
in English with the game's names as tokens ({it:4096|fire crystal}, filled in from the player's client) or the
game's Japanese terms (bags, jobs, nations, skills...), and the chat transport (ASCII only: %XX escapes, "more|" lines
never cut inside a token or a character). English stays exactly as it was. The world and the player are the stand-ins
of tests/test_ingame.py.

    .venv\\Scripts\\python.exe -m unittest tests.test_ingame_ja_server
"""
import os
import re
import sys
import unittest

try:
    from tests import test_ingame as base
except ImportError:                       # run from inside tests/
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import test_ingame as base

LINE_MAX = 140
PREFIX = "xifedit:"
TOKEN = re.compile(r"\{[a-z]+:[^{}|]*\|[^{}|]*\}")


def escape(text):
    """The server's transport for Japanese: bytes from 0x80 up, and '%', as %XX."""
    return "".join(chr(b) if b < 0x80 and b != 0x25 else f"%{b:02X}" for b in text.encode("utf-8"))


def unescape(wire):
    return re.sub(rb"%([0-9A-F]{2})", lambda m: bytes([int(m.group(1), 16)]), wire.encode("ascii")).decode("utf-8")


@unittest.skipIf(base.lupa is None, "lupa is not installed")
class JapaneseServerTests(unittest.TestCase):
    """The same stand-in world and player as ServerModuleTests, answered in Japanese."""

    setUp = base.ServerModuleTests.setUp
    tearDown = base.ServerModuleTests.tearDown
    run_cmd = base.ServerModuleTests.run_cmd
    player = base.ServerModuleTests.player
    PRIVATE = base.ServerModuleTests.PRIVATE
    HOSTING = "return { hosting = true, world = 'w' }"

    def ja(self, player=None):
        self.assertEqual(self.run_cmd("lang ja", player=player), ["xifedit:lang|ja", "xifedit:end|lang"])

    def answer(self, said):
        """The first answer line and its "more|" lines as the add-on reads them in Japanese: each line checked, joined
        as they are (nothing is dropped at a cut), then decoded."""
        first = said[0]
        self.check_wire(said)
        parts = [first[len(PREFIX):]]
        for more in said[1:]:
            if not more.startswith(PREFIX + "more|"):
                break
            parts.append(more[len(PREFIX + "more|"):])
        return unescape("".join(parts))

    def check_wire(self, said):
        for wire in said:
            self.assertTrue(wire.startswith(PREFIX), wire)
            self.assertTrue(all(ord(c) < 0x80 for c in wire), wire)            # chat lines stay ASCII
            self.assertLessEqual(len(wire), LINE_MAX, wire)
            self.assertIsNone(re.search(r"%(?![0-9A-F]{2})", wire), wire)      # no cut %XX, no bare '%'
            text = unescape(wire)                                               # no cut character (strict UTF-8)
            self.assertEqual(text.count("{"), text.count("}"), text)           # no cut token
            self.assertEqual(len(TOKEN.findall(text)), text.count("{"), text)

    # ---- the switch
    def test_lang_switch_answers(self):
        self.ja()
        self.assertEqual(self.run_cmd("lang en"), ["xifedit:lang|en", "xifedit:end|lang"])
        self.assertEqual(self.run_cmd("lang JA"), ["xifedit:lang|ja", "xifedit:end|lang"])
        for other in ("lang fr", "lang"):                                       # anything else: English
            self.assertEqual(self.run_cmd(other), ["xifedit:lang|en", "xifedit:end|lang"])
        self.assertEqual(self.run_cmd("main WHM")[0], "xifedit:done|Main job BLM -> WHM.")

    def test_lang_is_refused_like_every_command(self):
        said = self.run_cmd("lang ja", coop=self.HOSTING)
        self.assertTrue(said[0].startswith("xifedit:refused|hosting|This world is open"), said)
        self.assertNotIn("xifedit:lang|ja", said)
        self.assertTrue(self.run_cmd("lang ja", guest=True)[0].startswith("xifedit:refused|visitor|"))
        self.assertEqual(self.run_cmd("main WHM")[0], "xifedit:done|Main job BLM -> WHM.")   # still English names

    def test_the_language_is_per_player(self):
        self.ja()
        other = self.lua.eval("make_player(false)")
        self.lua.eval("function(p) function p:getID() return 99 end end")(other)      # another character
        self.assertEqual(self.run_cmd("main WHM", player=other)[0], "xifedit:done|Main job BLM -> WHM.")
        self.assertEqual(self.answer(self.run_cmd("main WHM")), "done|Main job 黒魔道士 -> 白魔道士.")

    # ---- English sentences, the game's names in Japanese
    def test_give_an_item(self):
        self.ja()
        p = self.player()
        said = self.run_cmd("give 4096 30", player=p)
        self.assertEqual(self.answer(said), "done|30 x {it:4096|fire crystal} put in the inventory.")
        self.assertEqual((p.bag[4096], p.free), (30, 27))
        said = self.run_cmd("give 4096 12 5", player=p)                       # to the Mog Satchel: the move first
        self.assertEqual(said[0], "xifedit:move|5|4096|54:12")
        self.assertEqual(self.answer(said[1:]),
                         "done|12 x {it:4096|fire crystal} put in the inventory, on its way to the モグサッチェル.")
        self.assertEqual(self.answer(self.run_cmd("give 9091 1", player=p)),
                         "done|1 x {it:9091|broken lu shangs fishing rod +1} put in the inventory. It is Ex: it can't be "
                         "traded away again.")
        self.assertEqual(self.answer(self.run_cmd("give 4096 1 6", player=p)),
                         "error|You have no モグサック (it is not open for this character).")

    def test_short_answers_go_escaped_byte_for_byte(self):
        self.ja()
        self.assertEqual(self.run_cmd("main WHM")[0], PREFIX + escape("done|Main job 黒魔道士 -> 白魔道士."))
        self.assertEqual(self.run_cmd("gil 5000")[0], "xifedit:done|Gil 12,345 -> 5,000.")
        said = self.run_cmd("unlock 100%")                                      # '%' itself goes as %25
        self.assertEqual(said[0], PREFIX + escape("error|Unknown job 100%."))
        self.assertIn("100%25", said[0])

    def test_flag_a_quest_with_its_weapon_skill(self):
        self.lua.execute("xi.weaponskill = { SAVAGE_BLADE = 42 }")
        self.ja()
        p = self.player()
        self.assertEqual(self.answer(self.run_cmd("quest 0 41 done", player=p)),
                         "done|Quest '{q:0:41|Old Wounds}' flagged complete (its progress variables are cleared). "
                         "Weapon skill {ws:42|Savage Blade} learned (its quest teaches it).")
        self.assertTrue(p.ws[5] and p.quests["0:41"])
        self.assertEqual(self.answer(self.run_cmd("quest 0 41 done", player=p)),
                         "done|Quest '{q:0:41|Old Wounds}' is already complete.")
        said = self.answer(self.run_cmd("quest 0 60 done", player=p))         # Paladin's quest unlocks the job
        self.assertEqual(said, "done|Quest '{q:0:60|A Knights Test}' flagged complete (its progress variables are "
                               "cleared). ナイト unlocked (its quest was flagged complete). Its quest flagged complete. "
                               "Its gesture key item given.")
        self.assertIn("ナイト is unlocked, and this quest is what unlocks it",
                      self.answer(self.run_cmd("quest 0 60 none", player=p)))
        self.assertEqual(self.run_cmd("query quests 0", player=p), ["xifedit:qs|log=0,41=2,60=2", "xifedit:end|query"])

    def test_limit_break_refusal_with_its_bypass(self):
        self.ja()
        p = self.player()
        said = self.run_cmd("cap 55", player=p)
        self.assertGreater(len(said), 2)                                        # split into "more|" lines
        self.assertEqual(self.answer(said), "need|Breaking the limit to 55 needs a job at level 50 first (each Limit "
                         "Break quest is done at the old cap). Raise this job's level instead: the cap follows it. "
                         "Bypass the requirement to do it anyway.")
        self.assertEqual(p.cap, 50)
        self.assertEqual(self.answer(self.run_cmd("cap 55 force", player=p)),
                         "done|Level cap 50 -> 55 (Limit Break quests done: 1).")
        self.assertEqual(p.cap, 55)

    def test_missions_titles_and_key_items(self):
        self.ja()
        p = self.player()
        self.assertEqual(self.answer(self.run_cmd("missions 0 3", player=p)),
                         "done|サンドリア missions: done through 1-3 {m:0:2|Save the Children} (3 of 3). "
                         "サンドリア rank 1 -> 2 (it comes with those missions; rank points reset to 0).")
        self.assertEqual(self.run_cmd("query missions 0", player=p),           # names as tokens: the client's name by id
                         ["xifedit:ms|log=0,1:1:1-1:{m:0:0|Smash the Orcish Scouts},2:1:1-2:{m:0:1|Bat Hunt},"
                          "3:1:1-3:{m:0:2|Save the Children}", "xifedit:end|query"])
        self.assertEqual(self.answer(self.run_cmd("title 209 show", player=p)),
                         "done|Title '{ti:209|Tried And Tested Knight}' earned. Shown title set to "
                         "'{ti:209|Tried And Tested Knight}'.")
        self.assertEqual(self.answer(self.run_cmd("ki 1744 off", player=p)),
                         "done|Key item '{ki:1744|Job Gesture Paladin}' is not held.")

    def test_spells_and_jobs(self):
        self.ja()
        p = self.player()
        self.assertEqual(self.answer(self.run_cmd("spell 160", player=p)), "done|Spell {sp:160|Stone II} learned.")
        p.levels[5] = 0
        self.assertEqual(self.answer(self.run_cmd("spell 1", player=p)),
                         "need|No job of yours can learn {sp:1|Cure} yet (needs 白 1, 赤 3, ナ 5). Bypass the "
                         "requirement to do it anyway.")
        self.assertEqual(self.answer(self.run_cmd("main WHM", player=p)), "done|Main job 黒魔道士 -> 白魔道士.")
        self.assertEqual(self.answer(self.run_cmd("skill 12 100", player=p)), "done|両手棍 skill 0 -> 100.")
        self.assertEqual(self.answer(self.run_cmd("skill 12 200", player=p)),
                         "error|両手棍 goes up to 111 for you (黒魔道士 37 is your best job for it). Raise a job for more.")
        self.assertEqual(self.answer(self.run_cmd("craft 50 65", player=p)), "done|鍛冶 0 (素人) -> 65 (印可).")
        self.assertEqual(self.answer(self.run_cmd("fame bastok 5", player=p)),
                         "done|バストゥーク fame 0 -> 325 points (level 5).")
        self.assertEqual(self.answer(self.run_cmd("points sandoria_cp 5000", player=p)),
                         "done|サンドリアのコンクェストポイント 0 -> 5,000.")

    def test_warps_name_their_zones(self):
        self.lua.execute("xi.settings.main.ENABLE_TOAU = 1; xi.zone = { UPPER_JEUNO = 244, RIVERNE_SITE_B01 = 29,"
                         " MAMOOL_JA_TRAINING_GROUNDS = 66, WEST_RONFAURE = 100 }")
        self.ja()
        p = self.player()
        self.assertEqual(self.answer(self.run_cmd("homepoint 33 on", player=p)),
                         "done|Home Point warp registered: {zone:244|Upper Jeuno} #2.")
        self.assertEqual(self.answer(self.run_cmd("homepoint 73 on", player=p)),
                         "done|Home Point warp registered: {zone:29|Riverne - Site #B01} #1.")
        self.assertEqual(self.answer(self.run_cmd("guide 0:0 on", player=p)),
                         "done|Survival Guide registered: {zone:100|West Ronfaure}.")
        self.assertEqual(self.answer(self.run_cmd("runic 1 on", player=p)), "done|Runic portal attuned: アズーフ島.")
        self.assertEqual(self.answer(self.run_cmd("runic 3 on", player=p)),
                         "done|Runic portal attuned: {zone:66|Mamool Ja Training Grounds}.")
        self.assertEqual(self.answer(self.run_cmd("outpost 0 on", player=p)), "done|Outpost warp opened: Ronfaure.")
        self.assertEqual(self.answer(self.run_cmd("attachment 8449 on force", player=p)),
                         "done|Automaton attachment unlocked: {it:8449|Strobe}.")
        self.assertIn("Use the desktop app with the world stopped", self.answer(self.run_cmd("homepoint 33 off", player=p)))

    # ---- refusals
    def test_refusals_in_english(self):
        self.ja()                                                                # chosen while the world was private
        said = self.run_cmd("state", coop=self.HOSTING)
        self.assertEqual(self.answer(said), "refused|hosting|This world is open to co-op visitors: the character editor "
                         "works only while it is private (turn hosting off on the launcher's CO-OP page, then PLAY again).")
        self.assertTrue(said[0].startswith("xifedit:refused|hosting|This world"))   # the code stays readable
        self.assertEqual(self.answer(self.run_cmd("gil 1", guest=True)),
                         "refused|visitor|Visitors from another world cannot use the character editor here.")
        self.assertTrue(self.answer(self.run_cmd("hello", coop="return { world = 'w' }")).startswith("refused|notxifo|The character editor"))

    # ---- the transport
    def test_long_japanese_is_split_cleanly(self):
        self.lua.execute("xi.weaponskill = { SAVAGE_BLADE = 42 }")
        self.ja()
        p = self.player()
        p.kis[900] = True
        said = self.run_cmd("nation 1", player=p)
        self.assertGreater(len(said), 2)
        self.assertEqual(self.answer(said), "done|Allegiance サンドリア -> バストゥーク (the game charges 40,000 gil at "
                         "that rank; not charged here). Rank points reset to 0, as a change of allegiance does. 1 "
                         "expeditionary force insignia taken away (they end with the allegiance).")
        for cmd in ("give 9091 2", "deliver 9091 2 from:Old_Mog", "quest 0 60 done", "unlock SMN", "spells all",
                    "skills all", "craft 50 65", "fame norg 9", "sack 30", "gobbiebag 2", "merits 10"):
            self.check_wire(self.run_cmd(cmd, player=p))

    def test_split_points_sweep(self):
        """Every offset of a token and of each character width against the cut: the lines join back to the text."""
        self.ja()
        p = self.player()
        for lead in range(0, 60):
            for filler in ("a", "あ", "é", "😀", " ", "%"):
                text = "done|" + filler * lead + "「{it:9091|broken lu shangs fishing rod +1}」と{q:3:128|In Defiant Challenge} " \
                       + "ナイト " * 12 + "{ki:1744|Job Gesture Paladin}。"
                self.module.line(p, text)
                said = list(p.said.values())
                p.said = self.lua.table()
                self.assertEqual(self.answer(said), text, (lead, filler))
                self.assertTrue(all(s.startswith(PREFIX + "more|") for s in said[1:]))

    def test_a_cut_at_a_space_keeps_the_space(self):
        self.ja()
        p = self.player()
        text = "done|" + "x" * 100 + " " + "y" * 60
        self.module.line(p, text)
        said = list(p.said.values())
        self.assertEqual(said[1], "xifedit:more|%20" + "y" * 60)                # nothing dropped at the cut
        self.assertEqual(self.answer(said), text)

    # ---- English as before
    def test_english_unchanged_after_switching_back(self):
        self.ja()
        self.run_cmd("lang en")
        p = self.player()
        self.assertEqual(self.run_cmd("give 4096 30", player=p)[0], "xifedit:done|30 x fire crystal put in the inventory.")
        said = self.run_cmd("cap 65", player=p)
        self.assertEqual(said[1], "xifedit:more|instead: the cap follows it. Bypass the requirement to do it anyway.")
        said = self.run_cmd("state", coop=self.HOSTING)
        self.assertEqual(said[0] + " " + said[1][len("xifedit:more|"):],
                         "xifedit:refused|hosting|This world is open to co-op visitors: the character editor works only while "
                         "it is private (turn hosting off on the launcher's CO-OP page, then PLAY again).")

    def test_only_game_terms_in_japanese(self):
        """Every answer of a run of edits, for a Japanese player: with the tokens taken out, each Japanese word is a
        game term from one of the module's tables (a bag, a job, a nation, a skill...), never a sentence."""
        self.lua.execute("""
            xi.settings.main.ENABLE_TOAU = 1
            xi.weaponskill = { SAVAGE_BLADE = 42 }
            xi.zone = { UPPER_JEUNO = 244 }
            SendItemToDeliveryBox = function() return 0 end
            DeliveryTakeAll = function() return 3, 2, 'full' end""")
        self.ja()
        p = self.player()
        p.kis[900] = True
        p.sizes[0], p.sizes[5] = 30, 30
        cmds = ["gil 5000", "gil 5000", "gil x", "level 45", "level 62", "level 0", "cap 70", "cap 52", "cap 55",
                "give 4096 30", "give 4112 99 5", "give 9091 2", "give 65535 1", "give 513 1", "give 12345 1",
                "give 999 1", "give 4096 0", "give x", "give 4096 1 1", "give 4096 1 8", "give 4096 1 3",
                "remove 5 3 4096", "unlock PLD", "unlock WAR", "unlock PLD", "unlock BLU", "unlock DRK", "subjob",
                "main RDM", "sub BLM", "sub RDM", "sub none", "sub none", "spell 160", "spell 160", "spell 1",
                "spell 513", "forget 160", "forget 160", "spells all", "spells main", "spells PLD", "spells XYZ",
                "skill 12 100", "skill 12 200", "skill 1 5", "skill 12 x", "skills all", "skills all",
                "craft 50 65", "craft 50 65", "craft 51 90", "craft 52 70", "craft 50 101", "craft knitting 1",
                "ws SAVAGE_BLADE on", "ws SAVAGE_BLADE on", "ws SAVAGE_BLADE off", "ws ASURAN_FISTS on",
                "quest 0 60 done", "quest 0 60 none", "quest 0 41 active", "quest 0 41 bad", "quest 7 1 done",
                "quest 0 999 done", "missions 0 3", "missions 0 3", "missions 1 1", "missions 0 9", "missions 9 1",
                "nation 1", "nation 1", "nation 7", "fame bastok 5", "fame bastok 5", "fame jeuno 2", "fame norg 10",
                "ki 1744 on", "ki 1744 on", "ki 4 on", "title 209 show", "title 209 show", "title 4",
                "points imperial_standing 5000", "points imperial_standing 5000", "points bayld 5",
                "points zeni_point -1", "merits 10", "merits 10 force", "merits 10", "merits 31",
                "gobbiebag 2", "gobbiebag 2", "gobbiebag 5", "gobbiebag 11", "sack 30", "sack 30", "sack 45", "sack 33",
                "locker lease max 1", "locker lease max 1", "locker lease 0", "locker open", "locker lease 5 7",
                "homepoint 33 on", "homepoint 33 on", "homepoint 33 off", "homepoint 999 on", "guide all on",
                "guide 9:9 on", "outpost 0 on", "outpost 99 on", "runic 1 on", "runic 9 on", "attachment 8449 on",
                "attachment 1 on", "deliver 4096 30 from:Old_Mog", "deliver gil 5 from:", "deliver 4112 1 from:Bad!",
                "deliver 4096 0 from:", "deliver 9091 2 from:", "deliver 4096 1201 from:", "collect"]
        with open(base.SERVER, encoding="utf-8") as f:
            src = f.read()
        terms = set(re.findall(r"'([^'\n]*[^\x00-\x7f][^'\n]*)'", src))
        self.assertFalse([t for t in terms if re.search("[\u3001\u3002\u300c\u300d\uff08\uff09\uff1a\u2192]", t)],
                         "Japanese punctuation: a sentence, not a game term")
        for cmd in cmds:
            said = self.run_cmd(cmd, player=p)
            self.check_wire(said)
            human = [i for i, s in enumerate(said) if re.match(r"xifedit:(done|error|need|refused)\|", s)]
            self.assertTrue(human, (cmd, said))
            text = TOKEN.sub("", self.answer(said[human[0]:]))
            for word in re.findall(r"[^\x00-\x7f]+", text):
                self.assertIn(word, terms, (cmd, text))


if __name__ == "__main__":
    unittest.main()
