"""The Japanese version: i18n's language switch and search folding, the client name reader (clientnames) on hand-made
files, the names in rules.py in both languages, the editor's English sentences carrying Japanese game names, and no
Japanese UI wording left in the code (only game terms are Japanese). With the real FFXI client (the kit's config.json
ffxi_client_dir, or XIF_CLIENT), also checks names read from it.

    .venv\\Scripts\\python.exe -m unittest tests.test_i18n -v
"""
import ast
import json
import os
import struct
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from xifedit import clientnames as CN  # noqa: E402
from xifedit import i18n  # noqa: E402
from xifedit import rules as R  # noqa: E402


def dmsg(entries, table=True, encrypted=True, entry_size=64):
    """A d_msg file: entries are lists of str (type 0) or int (type 1) fields."""
    recs = []
    for fields in entries:
        head = struct.pack("<i", len(fields))
        body = b""
        descs = []
        base = 4 + 8 * len(fields)
        for f in fields:
            if isinstance(f, int):
                descs.append((base + len(body), 1))
                body += struct.pack("<i", f)
            else:
                descs.append((base + len(body) - 0x1C, 0))
                body += f.encode("cp932") + b"\x00"
        rec = head + b"".join(struct.pack("<ii", o, t) for o, t in descs) + body
        recs.append(rec if table else rec.ljust(entry_size, b"\x00"))
    data = b"".join(recs)
    tab = b"".join(struct.pack("<II", sum(len(r) for r in recs[:i]), len(recs[i])) for i in range(len(recs))) if table else b""
    head = bytearray(0x40)
    head[0:8] = b"d_msg\x00\x00\x00"
    head[10] = 1 if encrypted else 0
    struct.pack_into("<IIIiI", head, 0x18, 0x40, len(tab), 0 if table else entry_size, len(data), len(recs))
    if encrypted:
        tab, data = bytes(b ^ 0xFF for b in tab), bytes(b ^ 0xFF for b in data)
    return bytes(head) + tab + data


class StubClient:
    """A ClientNames stand-in: {kind: {id: name}} plus quest tables per log."""
    def __init__(self, names, terms=None):
        self.names, self.terms = names, terms or {}

    def available(self):
        return True

    def data(self):
        return {"items": {1: "x"}}

    def get(self, kind, key, sub=None):
        table = self.names.get(kind, {})
        return (table.get(sub, {}) if sub is not None else table).get(key)

    def info(self, kind, key, sub=None):
        return None

    def term(self, en):
        return self.terms.get(en)


class TestLanguage(unittest.TestCase):
    def tearDown(self):
        i18n.set_lang("en")
        i18n.use_client(None)

    def test_switch_and_pick(self):
        self.assertEqual(i18n.set_lang("ja"), "ja")
        self.assertEqual(i18n.game("Gil", "ギル"), "ギル")
        self.assertEqual(i18n.set_lang("fr"), "en")          # unknown: English
        self.assertEqual(i18n.game("Gil", "ギル"), "Gil")

    def test_fold(self):
        self.assertEqual(i18n.fold("けある"), i18n.fold("ケアル"))
        self.assertEqual(i18n.fold("ＰＯＴＩＯＮ"), "potion")
        self.assertIn(i18n.fold("ﾎﾟｰｼｮﾝ"), i18n.fold("ハイポーション"))

    def test_names_fall_back_to_english(self):
        i18n.set_lang("ja")
        self.assertEqual(i18n.name("items", 1, "Potion"), "Potion")      # no client
        i18n.use_client(StubClient({"items": {1: "ポーション"}}))
        self.assertEqual(i18n.name("items", 1, "Potion"), "ポーション")
        self.assertEqual(i18n.name("items", 2, "Ether"), "Ether")        # not in the client
        i18n.set_lang("en")
        self.assertEqual(i18n.name("items", 1, "Potion"), "Potion")

    def test_rules_names_both_languages(self):
        i18n.use_client(StubClient({"jobs": {7: "ナイト"}}, terms={"Ronfaure": "ロンフォール"}))
        en = [R.job_name(7), R.job_short(13), R.container_name(0), R.nation_name(2), R.quest_log_name(7), R.craft_name(55),
              R.skill_name("great_katana"), R.point_name("zeni_point"), R.race_label(8), R.size_name(0),
              R.region_name(0), R.portal_name(1), R.craft_rank_label(9), R.fame_area_name("norg"), R.locker_access_name(1)]
        self.assertEqual(en, ["Paladin", "NIN", "Inventory", "Windurst", "Crystal War", "Alchemy", "Great Katana", "Zeni",
                              "Galka Male", "Small", "Ronfaure", "Azouph Isle", "Veteran", "Norg", "All areas"])
        i18n.set_lang("ja")
        ja = [R.job_name(7), R.job_short(13), R.container_name(0), R.nation_name(2), R.quest_log_name(7), R.craft_name(55),
              R.skill_name("great_katana"), R.point_name("zeni_point"), R.race_label(8), R.size_name(0),
              R.region_name(0), R.portal_name(1), R.craft_rank_label(9), R.fame_area_name("norg"), R.locker_access_name(1)]
        self.assertEqual(ja, ["ナイト", "忍", "かばん", "ウィンダス", "過去世界", "錬金術", "両手刀", "ゼニ", "ガルカ♂", "S",
                              "ロンフォール", "アズーフ島", "師範", "ノーグ", "全エリア"])
        self.assertEqual(R.craft_rank_label(10), "Expert")       # past what the editor sets: English
        self.assertEqual(i18n.ah_part("Greatkatana"), "両手刀")
        self.assertEqual(R.job_word(7), "ナイト")                 # a job inside a sentence: its full name
        i18n.set_lang("en")
        self.assertEqual(R.job_word(7), "PLD")                    # English: as before, the abbreviation

    def test_every_japanese_table_is_complete(self):
        self.assertEqual(len(i18n.JOB_SHORT_JA), len(R.JOBS))
        self.assertEqual(len(i18n.JOB_NAMES_JA), len(R.JOBS))
        self.assertEqual(len(i18n.QUEST_LOGS_JA), R.QUEST_LOGS)
        self.assertEqual(set(i18n.CONTAINERS_JA) >= set(R.CONTAINERS), True)
        self.assertEqual({k for _i, k, _n in R.SKILLS} - set(i18n.SKILLS_JA), set())
        self.assertEqual({p[0] for p in R.POINTS} - set(i18n.POINTS_JA), set())
        self.assertEqual({p[3] for p in R.POINTS} - set(i18n.POINT_GROUPS_JA), set())
        self.assertEqual({sid for sid, _n in R.CRAFTS} - set(i18n.CRAFTS_JA), set())
        from xifedit import gamedata as G
        cats = {c for c, _rx in G.KI_PATTERNS} | {c for _f, c, _e in G.FOLDER_CATEGORY} | {"Other", "Other quests and events"}
        self.assertEqual(cats - set(i18n.KI_CATEGORIES_JA), set())
        parts = {p for label in G.AH_FALLBACK.values() for p in label.split("->")}
        self.assertEqual(parts - set(i18n.AH_JA), set())


class TestClientReader(unittest.TestCase):
    def test_dmsg_table_and_fixed(self):
        for table in (True, False):
            for encrypted in (True, False):
                data = dmsg([["戦士"], ["モンク"], [7, "ナイト", "説明"]], table=table, encrypted=encrypted)
                self.assertEqual(CN.dmsg_entries(data), [["戦士"], ["モンク"], [7, "ナイト", "説明"]])
        self.assertEqual(CN.dmsg_entries(b"not a d_msg"), [])

    def test_table_ids_and_info(self):
        with tempfile.TemporaryDirectory() as d:
            names = CN.ClientNames(d)
            files = {1: dmsg([["None"], ["戦士"], ["メリポ名１１５"]]), 2: dmsg([[0, "none"], [5, "ララブのしっぽ亭", "依頼者：…"]])}
            names._read = lambda fid: files.get(fid, b"")
            self.assertEqual(names._table(1, "jobs"), {1: "戦士"})            # placeholders and "None" dropped
            info = {}
            self.assertEqual(names._table(2, "quests", info), {5: "ララブのしっぽ亭"})   # the entry's own id
            self.assertEqual(info, {5: "依頼者：…"})

    def test_item_record(self):
        rec = bytearray(0x300)
        struct.pack_into("<I", rec, 0, 4096)
        at = 0x30
        struct.pack_into("<I", rec, at, 2)
        struct.pack_into("<II", rec, at + 4, 0x40, 0)
        struct.pack_into("<II", rec, at + 12, 0x60, 0)
        name = "炎のクリスタル".encode("cp932")
        rec[at + 0x40 + 0x1C:at + 0x40 + 0x1C + len(name)] = name
        self.assertEqual(CN.item_strings(bytes(rec))[0], "炎のクリスタル")

    def test_no_client(self):
        names = CN.ClientNames("")
        self.assertFalse(names.available())
        self.assertEqual(names.data(), {})
        self.assertIsNone(names.get("items", 1))


def _client_dir():
    if os.environ.get("XIF_CLIENT"):
        return os.environ["XIF_CLIENT"]
    for kit in (os.environ.get("XIF_KIT"), os.path.join(ROOT, "..", "xifo-kit"), r"D:\XIForeverOffline"):
        try:
            with open(os.path.join(kit, "config.json"), encoding="utf-8") as f:
                return json.load(f).get("ffxi_client_dir")
        except (OSError, TypeError, ValueError):
            continue
    return None


@unittest.skipUnless(_client_dir() and CN.ClientNames(_client_dir()).available(), "no FFXI client (config.json ffxi_client_dir)")
class TestRealClient(unittest.TestCase):
    names = None

    @classmethod
    def setUpClass(cls):
        cls.names = CN.ClientNames(_client_dir())

    def test_known_names(self):
        n = self.names
        self.assertEqual(n.get("jobs", 7), "ナイト")
        self.assertEqual(n.get("spells", 1), "ケアル")
        self.assertEqual(n.get("items", 4096), "炎のクリスタル")
        self.assertEqual(n.get("key_items", 1), "鉱山労働報告書")
        self.assertEqual(n.get("merits", 0xC4), "片手剣スキル")
        self.assertEqual(n.get("missions", 0, sub=0), "オークの斥候を倒せ")
        self.assertEqual(n.get("quests", 0, sub=0), "警備兵は傷だらけ")
        self.assertEqual(n.get("quests", 5, sub=2), "ララブのしっぽ亭")      # In a Pickle: listed first, id 5
        self.assertTrue(n.info("quests", 0, sub=0).startswith("依頼者"))
        self.assertEqual(n.term("Mog Safe"), "モグ金庫")

    def test_quests_line_up_with_the_client_english(self):
        """The quest log lists quests in its own order: each entry's own id must be the server's quest id."""
        self.assertEqual(self.names.english("quests", 0).get(0), "A Sentry's Peril")
        windurst = self.names.english("quests", 2)
        self.assertEqual(windurst.get(5), "In a Pickle")


class FakeChar:
    """Just enough of a Character for the Editor's look and key item sentences."""
    def __init__(self):
        self.race, self.size, self.face, self.kis = 1, 0, 0, set()

    def copy(self):
        return self

    def has_key_item(self, ki):
        return ki in self.kis

    def set_key_item(self, ki, on):
        (self.kis.add if on else self.kis.discard)(ki)


class TestSentences(unittest.TestCase):
    """The editor's sentences are English on both pages; on the Japanese page the game names in them are Japanese."""

    def tearDown(self):
        i18n.set_lang("en")
        i18n.use_client(None)

    def editor(self):
        from xifedit.character import Editor
        rules = R.Rules.__new__(R.Rules)              # only the names the sentences use
        rules.key_items, rules.key_item_names = {"ZENI_POUCH": 5}, {5: "zeni_pouch"}
        rules.titles, rules.title_names = {"NEW_ADVENTURER": 3}, {3: "new_adventurer"}
        return Editor(None, rules, None, FakeChar())

    def sentences(self):
        from xifedit.character import EditError
        e = self.editor()
        e.c.has_title, e.c.set_title_bit = (lambda t: False), (lambda t: None)
        e.set_look(race=8, size=2)
        e._ki("ZENI_POUCH", True)
        e._title("NEW_ADVENTURER")
        with self.assertRaises(EditError) as refused:
            e.set_look(size=5)
        return [line["text"] for line in e.log] + [str(refused.exception)]

    def test_english_unchanged(self):
        self.assertEqual(self.sentences(), ["Race Hume Male -> Galka Male.", "Size Small -> Large.",
                                            "Key item 'Zeni Pouch' given.", "Title 'New Adventurer' earned.",
                                            "Size is Small, Medium or Large."])

    def test_japanese_game_names(self):
        i18n.set_lang("ja")
        i18n.use_client(StubClient({"key_items": {5: "ゼニポーチ"}, "titles": {3: "駆け出し冒険者"}}))
        self.assertEqual(self.sentences(), ["Race ヒューム♂ -> ガルカ♂.", "Size S -> L.", "Key item 'ゼニポーチ' given.",
                                            "Title '駆け出し冒険者' earned.", "Size is S, M or L."])


class TestNoJapaneseUiText(unittest.TestCase):
    """The page's own words are English in both languages: no L(en, ja) is left, and Japanese text in xifedit/*.py is
    only game terms: i18n.py and clientnames.py, *_JA tables (and GEAR_SLOTS), and i18n.game(en, ja). Docstrings and
    comments don't count."""

    def test_python_sources(self):
        bad, calls = [], []
        folder = os.path.join(ROOT, "xifedit")
        for name in sorted(os.listdir(folder)):
            if not name.endswith(".py") or name in ("i18n.py", "clientnames.py"):
                continue
            with open(os.path.join(folder, name), encoding="utf-8") as f:
                tree = ast.parse(f.read())
            allowed = set()
            for node in ast.walk(tree):
                if isinstance(node, ast.Call) and (getattr(node.func, "attr", None) == "L" or getattr(node.func, "id", None) == "L"):
                    calls.append(f"{name}:{node.lineno}")
                game = isinstance(node, ast.Call) and getattr(node.func, "attr", None) == "game"
                table = isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and (t.id.endswith("_JA") or t.id == "GEAR_SLOTS")
                                                               for t in node.targets)
                docstring = isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant)
                if game or table or docstring:
                    allowed.update(id(n) for n in ast.walk(node))
            for node in ast.walk(tree):
                if (isinstance(node, ast.Constant) and isinstance(node.value, str) and id(node) not in allowed
                        and any(0x3000 <= ord(ch) <= 0x9FFF or 0xFF00 <= ord(ch) <= 0xFFEF for ch in node.value)):
                    bad.append(f"{name}:{node.lineno} {node.value[:40]}")
        self.assertEqual(calls, [], "L(en, ja) calls left")
        self.assertEqual(bad, [], "Japanese text outside the game-term tables")


if __name__ == "__main__":
    unittest.main()
