"""The in-game editor's server half in Japanese (ingame/server/xifedit.lua): "!xifedit lang ja|en", answers written
in Japanese with name tokens ({it:4096|fire crystal}), and the chat transport (ASCII only: %XX escapes, "more|" lines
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
        self.assertEqual(self.run_cmd("gil 5000")[0], "xifedit:done|Gil 12,345 -> 5,000.")

    def test_lang_is_refused_like_every_command(self):
        said = self.run_cmd("lang ja", coop=self.HOSTING)
        self.assertTrue(said[0].startswith("xifedit:refused|hosting|This world is open"), said)
        self.assertNotIn("xifedit:lang|ja", said)
        self.assertTrue(self.run_cmd("lang ja", guest=True)[0].startswith("xifedit:refused|visitor|"))
        self.assertEqual(self.run_cmd("gil 5000")[0], "xifedit:done|Gil 12,345 -> 5,000.")   # still English

    def test_the_language_is_per_player(self):
        self.ja()
        other = self.lua.eval("make_player(false)")
        self.lua.eval("function(p) function p:getID() return 99 end end")(other)      # another character
        self.assertEqual(self.run_cmd("gil 5000", player=other)[0], "xifedit:done|Gil 12,345 -> 5,000.")
        self.assertEqual(self.answer(self.run_cmd("gil 5000")), "done|ギル 12,345 → 5,000")

    # ---- answers in Japanese, with tokens
    def test_give_an_item(self):
        self.ja()
        p = self.player()
        said = self.run_cmd("give 4096 30", player=p)
        self.assertEqual(self.answer(said), "done|「{it:4096|fire crystal}」×30をかばんに入れました。")
        self.assertEqual((p.bag[4096], p.free), (30, 27))
        said = self.run_cmd("give 4096 12 5", player=p)                       # to the Mog Satchel: the move first
        self.assertEqual(said[0], "xifedit:move|5|4096|54:12")
        self.assertEqual(self.answer(said[1:]), "done|「{it:4096|fire crystal}」×12をかばんに入れました（モグサッチェルへ移します）。")
        self.assertEqual(self.answer(self.run_cmd("give 9091 1", player=p)),
                         "done|「{it:9091|broken lu shangs fishing rod +1}」×1をかばんに入れました。Exアイテムなので、ほかの人には渡せません。")
        self.assertEqual(self.answer(self.run_cmd("give 4096 1 6", player=p)),
                         "error|モグサックがありません（このキャラクターではまだ使えません）。")

    def test_short_answers_go_escaped_byte_for_byte(self):
        self.ja()
        self.assertEqual(self.run_cmd("gil 5000")[0], PREFIX + escape("done|ギル 12,345 → 5,000"))
        self.assertEqual(self.run_cmd("gil 5000")[0], "xifedit:done|%E3%82%AE%E3%83%AB 12,345 %E2%86%92 5,000")
        said = self.run_cmd("unlock 100%")                                      # '%' itself goes as %25
        self.assertEqual(said[0], PREFIX + escape("error|不明なジョブです：100%"))
        self.assertIn("100%25", said[0])

    def test_flag_a_quest_with_its_weapon_skill(self):
        self.lua.execute("xi.weaponskill = { SAVAGE_BLADE = 42 }")
        self.ja()
        p = self.player()
        self.assertEqual(self.answer(self.run_cmd("quest 0 41 done", player=p)),
                         "done|クエスト「{q:0:41|Old Wounds}」を完了にしました（進行状況の変数はクリアしました）。"
                         "ウェポンスキル「{ws:42|Savage Blade}」を習得しました（このクエストで覚えるため）。")
        self.assertTrue(p.ws[5] and p.quests["0:41"])
        self.assertEqual(self.answer(self.run_cmd("quest 0 41 done", player=p)), "done|クエスト「{q:0:41|Old Wounds}」はすでに完了です。")
        said = self.answer(self.run_cmd("quest 0 60 done", player=p))         # Paladin's quest unlocks the job
        self.assertEqual(said, "done|クエスト「{q:0:60|A Knights Test}」を完了にしました（進行状況の変数はクリアしました）。"
                               "ナイトを取得（取得クエストを完了にしたため）。取得クエスト「{q:0:60|A Knights Test}」を完了にしました。"
                               "だいじなもの「{ki:1744|Job Gesture Paladin}」を入手しました。")
        self.assertIn("ログイン中にジョブを未取得に戻すことはできません", self.answer(self.run_cmd("quest 0 60 none", player=p)))
        self.assertEqual(self.run_cmd("query quests 0", player=p), ["xifedit:qs|log=0,41=2,60=2", "xifedit:end|query"])

    def test_limit_break_refusal_with_its_bypass(self):
        self.ja()
        p = self.player()
        said = self.run_cmd("cap 55", player=p)
        self.assertGreater(len(said), 2)                                        # split into "more|" lines
        self.assertEqual(self.answer(said), "need|レベル上限を55に上げるには、先にレベル50のジョブが必要です（限界突破クエストは"
                         "今の上限で受けるため）。代わりにこのジョブのレベルを上げれば、上限もそれに合わせて上がります。"
                         "「条件を無視」で実行することもできます。")
        self.assertEqual(p.cap, 50)
        self.assertEqual(self.answer(self.run_cmd("cap 55 force", player=p)),
                         "done|レベル上限 50 → 55（限界突破クエスト1件を完了）。")
        self.assertEqual(p.cap, 55)

    def test_missions_titles_and_key_items(self):
        self.ja()
        p = self.player()
        self.assertEqual(self.answer(self.run_cmd("missions 0 3", player=p)),
                         "done|サンドリアのミッション：1-3 「{m:0:2|Save the Children}」まで完了（3個中3個）。"
                         "サンドリアのランク 1 → 2（このミッションに伴うもの。ランクポイントは0に戻しました）。")
        self.assertEqual(self.run_cmd("query missions 0", player=p),           # names as tokens: the client's name by id
                         ["xifedit:ms|log=0,1:1:1-1:{m:0:0|Smash the Orcish Scouts},2:1:1-2:{m:0:1|Bat Hunt},"
                          "3:1:1-3:{m:0:2|Save the Children}", "xifedit:end|query"])
        self.assertEqual(self.answer(self.run_cmd("title 209 show", player=p)),
                         "done|称号「{ti:209|Tried And Tested Knight}」を獲得しました。表示する称号を「{ti:209|Tried And Tested Knight}」にしました。")
        self.assertEqual(self.answer(self.run_cmd("ki 1744 off", player=p)),
                         "done|だいじなもの「{ki:1744|Job Gesture Paladin}」は持っていません。")

    def test_spells_and_jobs(self):
        self.ja()
        p = self.player()
        self.assertEqual(self.answer(self.run_cmd("spell 160", player=p)), "done|魔法「{sp:160|Stone II}」を習得しました。")
        p.levels[5] = 0
        self.assertEqual(self.answer(self.run_cmd("spell 1", player=p)),
                         "need|まだ「{sp:1|Cure}」を習得できるジョブがありません（白1、赤3、ナ5が必要）。「条件を無視」で実行することもできます。")
        self.assertEqual(self.answer(self.run_cmd("main WHM", player=p)), "done|メインジョブ 黒魔道士 → 白魔道士。")
        self.assertEqual(self.answer(self.run_cmd("skill 12 100", player=p)), "done|両手棍スキル 0 → 100")
        self.assertEqual(self.answer(self.run_cmd("skill 12 200", player=p)), "error|両手棍は111まで上げられます（いちばん"
                         "高いのは黒魔道士レベル37）。もっと上げるにはジョブのレベルを上げてください。")
        self.assertEqual(self.answer(self.run_cmd("craft 50 65", player=p)), "done|鍛冶 0（素人）→ 65（印可）")

    def test_warps_name_their_zones(self):
        self.lua.execute("xi.settings.main.ENABLE_TOAU = 1; xi.zone = { UPPER_JEUNO = 244, RIVERNE_SITE_B01 = 29,"
                         " MAMOOL_JA_TRAINING_GROUNDS = 66, WEST_RONFAURE = 100 }")
        self.ja()
        p = self.player()
        self.assertEqual(self.answer(self.run_cmd("homepoint 33 on", player=p)), "done|ホームポイントを登録：{zone:244|Upper Jeuno} #2。")
        self.assertEqual(self.answer(self.run_cmd("homepoint 73 on", player=p)),
                         "done|ホームポイントを登録：{zone:29|Riverne - Site #B01} #1。")
        self.assertEqual(self.answer(self.run_cmd("guide 0:0 on", player=p)), "done|サバイバルガイドを登録：{zone:100|West Ronfaure}。")
        self.assertEqual(self.answer(self.run_cmd("runic 1 on", player=p)), "done|移送の幻灯を登録：アズーフ島。")
        self.assertEqual(self.answer(self.run_cmd("runic 3 on", player=p)), "done|移送の幻灯を登録：{zone:66|Mamool Ja Training Grounds}。")
        self.assertEqual(self.answer(self.run_cmd("outpost 0 on", player=p)), "done|アウトポストワープを開放：Ronfaure。")
        self.assertEqual(self.answer(self.run_cmd("attachment 8449 on force", player=p)),
                         "done|オートマトンのアタッチメントを解放：「{it:8449|Strobe}」。")
        self.assertIn("ワールドを止めてデスクトップアプリを使ってください", self.answer(self.run_cmd("homepoint 33 off", player=p)))

    # ---- refusals
    def test_refusals_in_japanese(self):
        self.ja()                                                                # chosen while the world was private
        said = self.run_cmd("state", coop=self.HOSTING)
        self.assertEqual(self.answer(said), "refused|hosting|このワールドは協力プレイの訪問者を受け入れています。キャラクター"
                         "エディターはワールドが非公開のときだけ使えます（ランチャーのCO-OPページでホストをオフにしてから、"
                         "もう一度PLAYしてください）。")
        self.assertTrue(said[0].startswith("xifedit:refused|hosting|%"))         # the code stays readable
        self.assertEqual(self.answer(self.run_cmd("gil 1", guest=True)),
                         "refused|visitor|ほかのワールドから来た訪問者は、ここではキャラクターエディターを使えません。")
        self.assertTrue(self.answer(self.run_cmd("hello", coop=None)).startswith("refused|notxifo|キャラクターエディターは"))

    # ---- the transport
    def test_long_japanese_is_split_cleanly(self):
        self.lua.execute("xi.weaponskill = { SAVAGE_BLADE = 42 }")
        self.ja()
        p = self.player()
        p.kis[900] = True
        said = self.run_cmd("nation 1", player=p)
        self.assertGreater(len(said), 3)
        self.assertEqual(self.answer(said), "done|所属国：サンドリア → バストゥーク（このランクではゲーム内で40,000ギルかかりますが、"
                         "ここでは差し引きません）。ランクポイントを0に戻しました（所属国を変えたときと同じ）。"
                         "遠征軍の徽章1個を削除しました（徽章は所属国を変えると失われます）。")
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

    def test_no_english_sentences_left(self):
        """Every answer of a run of edits, in Japanese: with the tokens taken out, only the words kept on purpose
        (Rare, Ex, the launcher's CO-OP / PLAY, file names) are in Latin letters."""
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
        allowed = {"Rare", "Ex", "CO-OP", "PLAY", "XI", "Forever", "Offline", "Lua", "map", "lua", "MAX_MERIT_POINTS",
                   "deliverybox", "sql", "spell_list", "item_basic", "Ronfaure", "Strobe", "bayld", "knitting",
                   "SAVAGE_BLADE", "ASURAN_FISTS", "xyz", "imperial_standing", "zeni_point", "Bad", "Old", "Mog"}
        for cmd in cmds:
            said = self.run_cmd(cmd, player=p)
            self.check_wire(said)
            human = [i for i, s in enumerate(said) if re.match(r"xifedit:(done|error|need|refused)\|", s)]
            self.assertTrue(human, (cmd, said))
            text = TOKEN.sub("", self.answer(said[human[0]:]))
            words = set(re.findall(r"[A-Za-z][A-Za-z_\-]+", text.split("|", 1)[1])) - allowed
            self.assertFalse(words, (cmd, text))


if __name__ == "__main__":
    unittest.main()
