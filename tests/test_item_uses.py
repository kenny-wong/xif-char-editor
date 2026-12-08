"""What each item is for (2.7.0): the scan of the server's scripts (itemuses), the names and crafts the item window gets
(Service.item_uses / _craft_uses, with made-up rules and a made-up database cursor) and the window's "Used for" lines
(app.js usesLines, run in Node). No database needed.

    .venv\\Scripts\\python.exe -m unittest tests.test_item_uses -v

With a server folder (XIF_SERVER) a few real items are checked as well.
"""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)

from xifedit import i18n, itemuses as U  # noqa: E402
from xifedit.service import Service  # noqa: E402

FILES = {
    "scripts/enum/item.lua": """xi.item =
{
    NONE                    = 0,
    PICKAXE                 = 605,
    BEASTMENS_SEAL          = 1126,
    KINDREDS_SEAL           = 1127,
    CLUMP_OF_BLUE_PONDWEED  = 1400,
    CLUMP_OF_RED_PONDWEED   = 1401,
    MOON_ORB                = 1130,
    LIZARD_SKIN             = 852,
    BIRD_EGG                = 4570,
    REWARD_RING             = 13500,
    GIL                     = 65535,
}
""",
    "scripts/enum/zone.codegen.lua": """xi.zone =
{
    PORT_JEUNO        = 246,
    VALLEY_OF_SORROWS = 128,
    GM_HOME           = 210,
    BALGAS_DAIS       = 146,
    KONSCHTAT_HIGHLANDS = 108,
}
""",
    "scripts/zones/Valley_of_Sorrows/IDs.lua": """zones[xi.zone.VALLEY_OF_SORROWS] =
{
    mob =
    {
        ADAMANTOISE   = GetFirstID('Adamantoise'),
        ASPIDOCHELONE = GetFirstID('Aspidochelone'),
    },
}
""",
    "scripts/zones/Valley_of_Sorrows/npcs/qm_adamantoise.lua": """-----------------------------------
-- Area: Valley of Sorrows
--  NPC: ???
-----------------------------------
entity.onTrade = function(player, npc, trade)
    if not GetMobByID(ID.mob.ADAMANTOISE):isSpawned() then
        if
            npcUtil.tradeHasExactly(trade, xi.item.CLUMP_OF_BLUE_PONDWEED) and
            npcUtil.popFromQM(player, npc, ID.mob.ADAMANTOISE, { hide = 30 })
        then
            player:confirmTrade() -- "end" in a comment
        elseif
            npcUtil.tradeHasExactly(trade, xi.item.CLUMP_OF_RED_PONDWEED) and
            npcUtil.popFromQM(player, npc, ID.mob.ASPIDOCHELONE, { hide = 30 })
        then
            player:confirmTrade()
        elseif npcUtil.tradeHas(trade, 852) then
            player:startEvent(1)
        end
    end
end

entity.onTrigger = function(player, npc)
    npcUtil.giveItem(player, xi.item.REWARD_RING)
end
""",
    "scripts/zones/Port_Jeuno/npcs/Shami.lua": """entity.onTrade = function(player, npc, trade)
    if xi.seals.onTrade(player, npc, trade, {}) then
        return
    end
end
""",
    "scripts/zones/Konschtat_Highlands/npcs/Mining_Point.lua": """entity.onTrade = function(player, npc, trade)
    xi.helm.onTrade(player, npc, trade, xi.helmType.MINING, 10)
end
""",
    "scripts/zones/GM_Home/npcs/Trader.lua": """entity.onTrade = function(player, npc, trade)
    if trade:hasItemQty(xi.item.BIRD_EGG, 1) then end
end
""",
    "scripts/globals/seals.lua": """xi.seals.sealItems =
{
    [xi.item.BEASTMENS_SEAL] = { 0, 2 },
    [xi.item.KINDREDS_SEAL ] = { 1, 1 },
}

local function getSealTradeOption(trade)
    local out = {}
    for itemID, sealData in pairs(xi.seals.sealItems) do
        if npcUtil.tradeHas(trade, itemID) then table.insert(out, itemID) end
    end
    return out
end

function xi.seals.onTrade(player, npc, trade, eventParams)
    local sealOptions = getSealTradeOption(trade)
    npcUtil.giveItem(player, xi.item.GIL)
end
""",
    "scripts/globals/hobbies/helm/data.lua": """xi.helm.data =
{
    [xi.helmType.MINING] =
    {
        tool = xi.item.PICKAXE,
        drops = { { 100, xi.item.BIRD_EGG } },
    },
}
""",
    "scripts/quests/sandoria/Lizard_Skins.lua": """-----------------------------------
-- Lizard Skins
-----------------------------------
local quest = Quest:new(xi.questLog.SANDORIA, xi.quest.id.sandoria.LIZARD_SKINS)
quest.sections = {
    {
        [xi.zone.NORTHERN_SAN_DORIA] = {
            ['Hanaa_Punaa'] = {
                onTrade = function(player, npc, trade)
                    if npcUtil.tradeHasExactly(trade, { { xi.item.LIZARD_SKIN, 3 } }) then
                        return quest:progressEvent(560)
                    end
                end,
            },
        },
    },
}
quest.reward = { item = xi.item.REWARD_RING }
""",
    "scripts/battlefields/Balgas_Dais/charming_trio.lua": """-----------------------------------
-- Area: Balga's Dais
-- Name: Charming Trio
-- !additem 1130
-----------------------------------
local content = Battlefield:new({
    requiredItems = { xi.item.MOON_ORB, wearMessage = 1 },
})
""",
}


def make_server(tmp):
    for rel, text in FILES.items():
        path = os.path.join(tmp, *rel.split("/"))
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as handle:
            handle.write(text)


class ParseTests(unittest.TestCase):
    def test_trade_body_ends_at_its_own_end(self):
        src = FILES["scripts/zones/Valley_of_Sorrows/npcs/qm_adamantoise.lua"]
        bodies = U.trade_bodies(src)
        self.assertEqual(len(bodies), 1)
        self.assertIn("CLUMP_OF_RED_PONDWEED", bodies[0])
        self.assertNotIn("REWARD_RING", bodies[0])           # onTrigger's reward is not part of the trade

    def test_items_in_numbers_only_inside_trade_checks(self):
        ids = {"LIZARD_SKIN": 852}
        self.assertEqual(U.items_in("npcUtil.tradeHas(trade, { 4373, { 1187, 3 } }) x = 9999", ids), [4373, 1187])
        self.assertEqual(U.items_in("trade:hasItemQty(xi.item.LIZARD_SKIN, 1)", ids), [852])
        self.assertEqual(U.items_in("npcUtil.tradeHas(trade, 0)", ids), [])

    def test_header(self):
        self.assertEqual(U.header(FILES["scripts/battlefields/Balgas_Dais/charming_trio.lua"]), ["Charming Trio"])

    def test_mob_keys(self):
        self.assertEqual(U.mob_keys(FILES["scripts/zones/Valley_of_Sorrows/IDs.lua"]),
                         {"ADAMANTOISE": "Adamantoise", "ASPIDOCHELONE": "Aspidochelone"})


class ScanTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix="xifedit-uses-")
        make_server(cls.tmp)
        cls.uses = U.scan(cls.tmp, quest_ids={("sandoria", "LIZARD_SKINS"): (0, 15)})

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def test_each_pondweed_calls_its_own_nm(self):
        self.assertEqual(self.uses[1400], [("pop", "Adamantoise", 128, "qm_adamantoise")])
        self.assertEqual(self.uses[1401], [("pop", "Aspidochelone", 128, "qm_adamantoise")])

    def test_a_branch_that_spawns_nothing_is_a_trade_and_quests_come_first(self):
        self.assertEqual(self.uses[852], [("quest", 0, 15, "Lizard Skins", "sandoria"),
                                          ("trade", "qm_adamantoise", 128)])

    def test_rewards_are_not_uses(self):
        self.assertNotIn(13500, self.uses)
        self.assertNotIn(65535, self.uses)                   # the seal handler's GIL
        self.assertNotIn(0, self.uses)

    def test_shared_handler_items(self):
        self.assertEqual(self.uses[1126], [("trade", "Shami", 246)])
        self.assertEqual(self.uses[1127], [("trade", "Shami", 246)])

    def test_helm_tool(self):
        self.assertEqual(self.uses[605], [("trade", "Mining_Point", 108)])

    def test_gm_home_left_out(self):
        self.assertNotIn(4570, self.uses)

    def test_battlefield_entry_item(self):
        self.assertEqual(self.uses[1130], [("battle", "Charming Trio", 146)])

    def test_cached_scan(self):
        u = U.ItemUses(self.tmp)
        self.assertEqual(u.of(1400), [("pop", "Adamantoise", 128, "qm_adamantoise")])
        self.assertEqual(u.of(9), [])
        self.assertEqual(U.ItemUses(os.path.join(self.tmp, "missing")).of(1400), [])


class FakeRules:
    def __init__(self, server_dir):
        self.server_dir = server_dir
        self.missions = {3: [{"id": 4, "enum": "THE_TEMPLE_OF_UGGALEPIH", "name": "The Temple of Uggalepih"}]}

    def quest_log_in_era(self, log):
        return log != 6

    def quest_name(self, log, qid):
        return f"Quest {log}/{qid}"

    def mission_name(self, log, m):
        return m["name"]

    def mission_log_name(self, log):
        return "Rise of the Zilart"

    def spell_in_era(self, tag):
        return tag in (None, "COP")


class FakeCursor:
    def __init__(self, recipes, guild):
        self.recipes, self.guild, self.rows = recipes, guild, []

    def execute(self, sql, args):
        self.rows = self.recipes if "synth_recipes" in sql else self.guild

    def fetchall(self):
        return self.rows


def recipe(desynth=0, levels=(0,) * 8, crystal=4096, first=640, result=649, name="bronze_ingot", tag=None):
    return (desynth, *levels, crystal, first, result, name, tag)


class ServiceTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="xifedit-uses-")
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        make_server(self.tmp)
        self.svc = Service.__new__(Service)
        self.svc.rules = FakeRules(self.tmp)
        self.svc.uses = U.ItemUses(self.tmp, self.svc.rules)
        i18n.set_lang("en")

    def test_named_uses(self):
        self.svc.uses._uses = {
            1: [("pop", "Deviator", 22, "qm_deviator"), ("pop", "Gate Keeper", "Some_Place", "_4e2")],
            2: [("quest", 0, 15, "Lizard Skins", "sandoria"), ("quest", 6, 1, "Left Out", "ahtUrhgan"),
                ("quest", None, None, "Odd One", "otherAreas")],
            3: [("mission", 3, 4, "x", "y"), ("mission", None, None, "Three Paths", "COP"),
                ("trade", "Mining_Point", 108), ("battle", "Charming Trio", 146)]}
        self.svc._zones = {22: "Promyvion-Vahzl", 108: "Konschtat Highlands", 146: "Balga's Dais"}
        self.assertEqual(self.svc.item_uses(1), [
            {"k": "pop", "name": "Deviator", "area": "Promyvion-Vahzl", "npc": "???"},
            {"k": "pop", "name": "Gate Keeper", "area": "Some Place", "npc": "a door"}])
        self.assertEqual(self.svc.item_uses(2), [
            {"k": "quest", "name": "Quest 0/15", "area": "San d'Oria", "en": "Lizard Skins"},
            {"k": "quest", "name": "Odd One", "area": "Other Areas"}])
        self.assertEqual(self.svc.item_uses(3), [
            {"k": "mission", "name": "The Temple of Uggalepih", "area": "Rise of the Zilart", "en": "The Temple of Uggalepih"},
            {"k": "mission", "name": "Three Paths", "area": "COP"},
            {"k": "trade", "name": "Mining Point", "area": "Konschtat Highlands"},
            {"k": "battle", "name": "Charming Trio", "area": "Balga's Dais"}])

    def test_crafts(self):
        smith = (0, 2, 0, 0, 0, 0, 0, 0)
        recipes = [recipe(levels=smith), recipe(levels=(0, 40, 0, 0, 0, 0, 0, 0), result=650, name="iron_ingot"),
                   recipe(levels=(0, 0, 5, 0, 0, 0, 0, 0), result=744, name="copper_ingot"),
                   recipe(levels=(0, 0, 9, 0, 0, 0, 0, 0), result=745, name="toad", tag="SOA"),     # not in the era
                   recipe(desynth=1, levels=(0, 3, 0, 0, 0, 0, 0, 0), first=640, result=651, name="scrap"),
                   recipe(desynth=1, levels=smith, first=12345, result=640),                       # 640 is its result
                   recipe(crystal=640, levels=smith, first=1)]                                     # 640 as the crystal
        out = self.svc._craft_uses(FakeCursor(recipes, [(2, 0, 39)]), 640)
        self.assertEqual(out, [
            {"k": "synth", "name": "Smithing", "n": 2, "lv": [2, 40], "eg": ["Bronze Ingot", "Iron Ingot"], "more": 0},
            {"k": "synth", "name": "Goldsmithing", "n": 1, "lv": [5, 5], "eg": ["Copper Ingot"], "more": 0},
            {"k": "desynth", "name": "Smithing", "n": 1, "lv": [3, 3], "eg": ["Scrap"], "more": 0},
            {"k": "crystal", "n": 1},
            {"k": "guild", "name": "Smithing", "rank": "Amateur", "points": 39}])


def node():
    return shutil.which("node")


@unittest.skipUnless(node(), "needs Node")
class UsesLinesTests(unittest.TestCase):
    """app.js usesLines / usesHtml, cut out of the page and run in Node with the page's G and esc."""

    def run_js(self, uses, lang="en"):
        src = U._read(os.path.join(ROOT, "xifedit", "static", "app.js"))
        part = src[src.index("const USE_MAX"):src.index("function tipHtml(")]
        self.assertIn("function wikiLink(", part)
        esc = re.search(r"^const esc = .*$", src, re.M).group(0)
        js = (f"const S = {{ lang: {json.dumps(lang)} }};\nconst G = (en, ja) => (S.lang === 'ja' ? ja : en);\n{esc}\n"
              f"{part}\nprocess.stdout.write(JSON.stringify([usesLines({json.dumps(uses)}), usesHtml({json.dumps(uses)})]));")
        out = subprocess.run([node(), "-e", js], capture_output=True, text=True, encoding="utf-8", check=True).stdout
        return json.loads(out)

    def run_js_all(self, uses):
        """How many lines usesHtml shows with no limit (a window kept open by a click)."""
        src = U._read(os.path.join(ROOT, "xifedit", "static", "app.js"))
        part = src[src.index("const USE_MAX"):src.index("function tipHtml(")]
        esc = re.search(r"^const esc = .*$", src, re.M).group(0)
        js = (f"const S = {{ lang: 'en' }};\nconst G = (en, ja) => (S.lang === 'ja' ? ja : en);\n{esc}\n{part}\n"
              f"process.stdout.write(String((usesHtml({json.dumps(uses)}, Infinity).match(/class=\"iuse\"/g) || []).length));")
        return int(subprocess.run([node(), "-e", js], capture_output=True, text=True, encoding="utf-8", check=True).stdout)

    def test_lines(self):
        uses = [{"k": "pop", "name": "Deviator", "area": "Promyvion-Vahzl", "npc": "???"},
                {"k": "trade", "name": "Telepoint", "area": "A"}, {"k": "trade", "name": "Telepoint", "area": "B"},
                {"k": "trade", "name": "Telepoint", "area": "C"}, {"k": "trade", "name": "Shami", "area": "Port Jeuno"},
                {"k": "synth", "name": "Smithing", "n": 30, "lv": [2, 78], "eg": ["Bronze Ingot"], "more": 29},
                {"k": "guild", "name": "Smithing", "rank": "Amateur", "points": 39}]
        lines, html = self.run_js(uses)
        text = [re.sub(r"<[^>]+>", "", t) for t in lines]
        self.assertEqual(text, ["Pops Deviator at ??? (Promyvion-Vahzl)",
                                "Craft Smithing Lv2–78, 30 recipes: Bronze Ingot +29 more",
                                "Guild Smithing guild takes it for points (Amateur+, 39 each)",
                                "Trade to Telepoint (in 3 areas)", "Trade to Shami (Port Jeuno)"])
        self.assertIn("Used for", html)

    def test_cap_escape_and_empty(self):
        uses = [{"k": "quest", "name": f"Q<{n}>", "area": "X"} for n in range(11)]
        lines, html = self.run_js(uses)
        self.assertIn("Q&lt;0&gt;", lines[0])
        self.assertIn("+3 more", html)
        self.assertEqual(self.run_js_all(uses), 11)
        self.assertEqual(html.count('class="iuse"'), 8)
        self.assertEqual(self.run_js([]), [[], ""])

    def test_wiki_links(self):
        uses = [{"k": "pop", "name": "Deviator", "area": "Promyvion-Vahzl", "npc": "???"},
                {"k": "quest", "name": "Lizard Skins", "area": "San d'Oria", "en": "Lizard Skins"},
                {"k": "trade", "name": "Shami", "area": "Port Jeuno"}, {"k": "trade", "name": "a door", "area": "X"}]
        lines, _html = self.run_js(uses)
        self.assertIn('href="https://www.bg-wiki.com/index.php?search=Deviator&amp;title=Special%3ASearch&amp;go=Go"', lines[0])
        self.assertIn('target="_blank" rel="noopener"', lines[0])
        self.assertIn("search=Lizard%20Skins&amp;", lines[1])
        self.assertIn("search=Shami&amp;", lines[2])
        self.assertNotIn("<a", lines[3])                     # nothing to look up for "a door"
        self.assertNotIn(">???<", lines[0])                  # nor for a ???

    def test_japanese_names_go_to_the_japanese_wiki(self):
        uses = [{"k": "quest", "name": "カマドに火をつけて", "area": "バストゥーク", "en": "A Flash in the Pan"},
                {"k": "pop", "name": "Deviator", "area": "プロミヴォン・ヴァズ", "npc": "???"}]
        lines, _html = self.run_js(uses, "ja")
        self.assertIn("https://wiki.ffo.jp/search.cgi?", lines[0])
        self.assertIn("qf=%E3%82%AB%E3%83%9E%E3%83%89", lines[0])
        self.assertIn("bg-wiki.com", lines[1])               # NM names are English: BG Wiki

    def test_japanese(self):
        """The Japanese page: the words stay English, the game's names are the Japanese ones the server sent."""
        lines, html = self.run_js([{"k": "pop", "name": "Deviator", "area": "プロミヴォン・ヴァズ", "npc": "???"},
                                   {"k": "synth", "name": "鍛冶", "n": 2, "lv": [2, 40], "eg": ["ブロンズインゴット"],
                                    "more": 0}], "ja")
        text = [re.sub(r"<[^>]+>", "", t) for t in lines]
        self.assertIn("Used for", html)
        self.assertEqual(text, ["Pops Deviator at ??? (プロミヴォン・ヴァズ)", "Craft 鍛冶 Lv2–40, 2 recipes: ブロンズインゴット"])


SERVER = os.environ.get("XIF_SERVER") or os.path.join(ROOT, "no-server-given")


@unittest.skipUnless(os.path.isdir(os.path.join(SERVER, "scripts", "zones")), "needs a server folder")
class RealServerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.uses = U.scan(SERVER)
        cls.items = U.enum_ids(U._read(os.path.join(SERVER, "scripts", "enum", "item.lua")))

    def of(self, name):
        return self.uses.get(self.items[name], [])

    def test_known_items(self):
        self.assertIn(("pop", "Deviator", 22, "qm_deviator"), self.of("REMNANT_OF_A_CEREBRATOR"))
        self.assertEqual([u for u in self.of("CLUMP_OF_RED_PONDWEED") if u[0] == "pop"],
                         [("pop", "Aspidochelone", 128, "qm_adamantoise")])
        self.assertTrue(any(u[:2] == ("trade", "Shami") for u in self.of("BEASTMENS_SEAL")))
        self.assertTrue(any(u[:2] == ("trade", "Mining_Point") for u in self.of("PICKAXE")))
        self.assertTrue(any(u[0] == "battle" for u in self.of("CLOUD_EVOKER")))


if __name__ == "__main__":
    unittest.main()
