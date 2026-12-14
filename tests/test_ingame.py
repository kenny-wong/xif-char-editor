"""Tests of the in-game editor (ingame/): the real Lua files run in LuaJIT (the lupa package), with the game and the
server stood in for. Above all: nothing works anywhere but on the player's own world on this PC.

    .venv\\Scripts\\python.exe -m pip install lupa
    .venv\\Scripts\\python.exe -m unittest tests.test_ingame
"""
import re
import os
import tempfile
import unittest

try:
    from lupa import luajit21 as lupa
except ImportError:                       # the tests need lupa; skip without it
    lupa = None

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SERVER = os.path.join(ROOT, "ingame", "server", "xifedit.lua")
ADDON = os.path.join(ROOT, "ingame", "addon", "xifedit", "xifedit.lua")
KIT_SCRIPTS = os.environ.get("XIF_KIT_SCRIPTS", r"D:\XIForeverOffline\server\scripts")
_SERVER_TEXT = open(SERVER, encoding="utf-8").read()
# what the server half says it is: upstream's VERSION plus this copy's OWN_VERSION (xifedit/own.py), "2.0.6+0.11.0"
SERVER_VERSION = (re.search(r"^local VERSION = '([^']+)'", _SERVER_TEXT, re.M).group(1) + "+"
                  + re.search(r"^local OWN_VERSION = '([^']+)'", _SERVER_TEXT, re.M).group(1))


def _read(path):
    with open(path, encoding="utf-8") as handle:
        return handle.read()


# a few rows of a world's sql/item_basic.sql, as the file writes them
ITEM_SQL = """INSERT INTO `item_basic` VALUES (513,0,'linkshell','linkshell','x',@LINKSHELL_TYPE,1,@FLAG_NOAUCTION | @FLAG_LINKSHELL | @FLAG_EX,@NONE,0);
INSERT INTO `item_basic` VALUES (4096,0,'fire_crystal','fire_crystal','x',@USABLE_TYPE,12,@FLAG_MYSTERY_BOX | @FLAG_CANUSE,@CRYSTALS,15);
INSERT INTO `item_basic` VALUES (4112,0,'potion','potion','x',@USABLE_TYPE,12,@FLAG_CANUSE,@MEDICINES,30);
INSERT INTO `item_basic` VALUES (9091,0,'broken_lu_shangs_fishing_rod_+1','b._lu._rod_+1','x',@GENERAL_TYPE,1,@FLAG_NOSALE | @FLAG_EX | @FLAG_RARE,@NONE,0);
INSERT INTO `item_basic` VALUES (4151,0,'flask_of_echo_drops','echo_drops','x',@USABLE_TYPE,12,@FLAG_MYSTERY_BOX | @FLAG_CANUSE | @FLAG_CANTRADENPC,@MEDICINES,200);
INSERT INTO `item_basic` VALUES (12345,0,'big_helm','big_helm','x',@EQUIPMENT_TYPE,1,@FLAG_CANEQUIP,@HEAD,1);
INSERT INTO `item_basic` VALUES (13000,0,'not_rare','not_rare','x',@GENERAL_TYPE,1,@FLAG_NO_RARE_CHECK,@NONE,1);
INSERT INTO `item_basic` VALUES (65535,0,'gil','gil','x',@CURRENCY_TYPE,0,0,@NONE,0);
"""


SPELL_SQL = (
    "INSERT INTO `spell_list` VALUES (1,'cure',0x00000100030005000000000000000000000000050000,6,1,@ELEMENT_LIGHT,0,95,@SKILL_HEALING,8,2000,5000,7,7,1,2000,4,0,1.00,0,0,0,200,0,NULL,NULL,0);\n"
    "INSERT INTO `spell_list` VALUES (160,'stone_ii',0x0000001A2300000000000000000000000000000000000,2,1,@ELEMENT_EARTH,0,4,@SKILL_ELEMENTAL,16,1500,6000,2,252,150,2000,0,155,1.00,0,0,0,200,0,NULL,NULL,0);\n"
    "INSERT INTO `spell_list` VALUES (513,'venom_shell',0x0000000000000000000000000000000400000000000000,4,0,0,0,1,@SKILL_BLUE_MAGIC,86,3000,45000,0,0,513,2000,0,0,1.00,0,0,0,200,0,'TOAU',NULL,0);\n"
    "INSERT INTO `spell_list` VALUES (144,'fire',0x0000000100000000000000000000000000000000000000,2,1,@ELEMENT_FIRE,0,4,@SKILL_ELEMENTAL,7,500,2000,2,252,144,2000,0,10,1.00,0,0,0,200,0,NULL,NULL,0);\n"
    "INSERT INTO `spell_list` VALUES (298,'titan',0x0000000000000000000000000000014C0000000000000,3,0,0,0,1,@SKILL_SUMMONING,15,5000,9000,0,0,298,2000,0,0,1.00,0,0,0,200,0,NULL,NULL,0);\n")

# the same spells as a server with data/spells.yaml writes them, and a module's patch over them
SPELL_YAML = """meta:
  enum:
    - cpp:
        none:       true

# Times are in seconds.

spells:
  cure:
    id:                  1
    group:               white
    jobs:                {whm: 1, rdm: 3, pld: 5, sch: 5}
    targets:             [self, player_party]

  stone_ii:
    id:                  160   # a comment
    group:               black
    jobs:                {blm: 26, rdm: 35}

  venom_shell:
    id:                  513
    group:               blue
    jobs:                {blu: 42}
    content:             toau

  fire:
    id:       144
    group:    black
    jobs:     {blm: 1}

  titan:
    id:       298
    group:    summoning
    jobs:     {smn: 1}

  inundation:
    id:       879                   # Capture needed
    group:    white
    jobs:     {rdm: 64}
"""
SPELL_PATCH = """# Spells as they were before an update.
spells:
  # Cure: WHM 2 again, not for PLD
  cure: {jobs: {whm: 2, pld: null}, mp_cost: 9}
  stone_ii: {cast_time: 3.25}
"""


def write_spell_yaml(server):
    """A server folder's data/spells.yaml, and a module modules/init.txt loads that patches it (and one it doesn't)."""
    for folder, text in (("data", SPELL_YAML), ("modules/era/data/old", SPELL_PATCH),
                         ("modules/era/data/off", SPELL_PATCH.replace("whm: 2", "whm: 70"))):
        os.makedirs(os.path.join(server, folder), exist_ok=True)
        with open(os.path.join(server, folder, "spells.yaml"), "w", encoding="utf-8") as f:
            f.write(text)
    with open(os.path.join(server, "modules", "init.txt"), "w", encoding="utf-8") as f:
        f.write("# modules\nera/lua\nera/data/old\n# era/data/off\ncustom/lua/thing.lua\n")


QUESTS_LUA = """xi.quest.area =
{
    [xi.quest.area[xi.questLog.SANDORIA]] =
    {
        A_KNIGHTS_TEST                  = 29, -- + Converted
        OLD_WOUNDS                      = 102, -- + Converted
    },
    [xi.quest.area[xi.questLog.AHT_URHGAN]] =
    {
        THE_BEAST_WITHIN                = 40,
    },
}
"""
KEY_ITEMS_LUA = "xi.keyItem =\n{\n    NONE                = 0,\n    ZERUHN_REPORT       = 1,\n    JOB_GESTURE_PALADIN = 1744,\n}\n"
TITLES_LUA = "xi.title =\n{\n    NONE                    = 0,\n    TRIED_AND_TESTED_KNIGHT = 209,\n    DARK_SIDER = 210,\n}\n"

# the head of item_basic.sql: the auction house categories, named in their comments, end at @GENERAL_TYPE
HEADER = """SET @NONE = 0; -- Zero means does not appear in AH at all
SET @SWORD = 3; -- Weapons->Sword
SET @HEAD = 17; -- Armor->Head
SET @MEDICINES = 33; -- Medicines
SET @CRYSTALS = 35; -- Crystals
SET @GENERAL_TYPE = 1;
SET @FLAG_EX = 16384; -- 0x04000
"""
# a sword the auction house has no category for: the browser files it by its weapon skill
SWORD_ROW = "INSERT INTO `item_basic` VALUES (16535,0,'bronze_sword','bronze_sword','x',@WEAPON_TYPE,1,0,@NONE,1);\n"
CAP_ROW = "INSERT INTO `item_basic` VALUES (12505,0,'bronze_cap','bronze_cap','x',@ARMOR_TYPE,1,0,@NONE,1);\n"


@unittest.skipIf(lupa is None, "lupa is not installed")
class ServerModuleTests(unittest.TestCase):
    """The server half: who gets an answer, and what it says."""

    def setUp(self):
        self.lua = lupa.LuaRuntime(unpack_returned_tuples=True)
        self.lua.execute("""
            package.loaded['modules/module_utils'] = true
            xi = { msg = { channel = { SYSTEM_3 = 3 } }, objType = { PC = 1 }, module = {},
                   settings = { main = { MAX_LEVEL = 75, INITIAL_LEVEL_CAP = 50 } },
                   effect = { LEVEL_RESTRICTION = 143, LEVEL_SYNC = 269 },
                   quest = { id = { jeuno = { IN_DEFIANT_CHALLENGE = 128, ATOP_THE_HIGHEST_MOUNTAINS = 129,
                       WHENCE_BLOWS_THE_WIND = 130, RIDING_ON_THE_CLOUDS = 131, SHATTERING_STARS = 132 },
                       ahtUrhgan = { THE_BEAST_WITHIN = 40, BREAKING_THE_BONDS_OF_FATE = 41 },
                       bastok = { ACHIEVING_TRUE_POWER = 85, BLADE_OF_DARKNESS = 73 },
                       sandoria = { A_KNIGHTS_TEST = 60, OLD_WOUNDS = 41 }, windurst = { I_CAN_HEAR_A_RAINBOW = 50 },
                       otherAreas = { ELDER_MEMORIES = 20, THE_OLD_LADY = 21 } } } }
            xi.quest.id.jeuno.THE_GOBBIEBAG_PART_I = 20
            xi.quest.id.jeuno.THE_GOBBIEBAG_PART_II = 21
            xi.quest.id.jeuno.THE_GOBBIEBAG_PART_V = 24
            xi.keyItem = { JOB_GESTURE_PALADIN = 1744, JOB_GESTURE_SUMMONER = 1752, JOB_GESTURE_DARK_KNIGHT = 1745 }
            xi.title = { TRIED_AND_TESTED_KNIGHT = 209, RAINBOW_WEAVER = 300, DARK_SIDER = 210 }
            xi.magic = { spell = { CARBUNCLE = 296 } }
            xi.wsUnlock = { SAVAGE_BLADE = 5 }
            xi.mission = { id = { sandoria = { SMASH_THE_ORCISH_SCOUTS = 0, BAT_HUNT = 1, SAVE_THE_CHILDREN = 2,
                                               JOURNEY_TO_BASTOK = 20 }, bastok = { THE_ZERUHN_REPORT = 0 } } }
            xi.keyItem.ARAGONEU_EF_INSIGNIA = 900
            xi.data = { fame = { rankPoints = { 0, 50, 125, 225, 325, 425, 488, 550, 613 } } }
            xi.settings.map = { CRAFT_COMMON_CAP = 600, CRAFT_SPECIALIZATION_POINTS = 400, MAX_MERIT_POINTS = 30 }
            commands = {}
            xi.module.registerCommand = function(name, cmd) commands[name] = cmd end
            coop_file = "return { hosting = false, world = 'w' }"   -- modules/custom/lua/coop_config.lua (nil: no file)
            xi.coop = { isGuest = function(p) return false end }     -- XI: Forever Offline's co-op script (coop.lua)
            loadfile = function(path)
                if path ~= 'modules/custom/lua/coop_config.lua' or coop_file == nil then
                    return nil, 'cannot open ' .. path    -- (LuaJIT's words for a file that isn't there)
                end
                if coop_file == false then return nil, path .. ':1: unexpected symbol' end  -- (a file that won't load)
                return load(coop_file)
            end
            function make_player(guest)  -- (a player as the module sees one)
                local p = { said = {}, guest = guest, gil = 12345, cap = 50, main = 4, levels = { [4] = 37, [5] = 18 },
                            quests = {}, effects = {}, engaged = false }
                function p:printToPlayer(text) self.said[#self.said + 1] = text end
                function p:getObjType() return 1 end
                function p:getCharVar(name) if name == 'COOP_GUEST' and self.guest then return 1 end return 0 end
                function p:getName() return 'Adventurer' end
                function p:getID() return 21828 end
                function p:getMainJob() return self.main end
                function p:getMainLvl() return self.levels[self.main] end
                function p:getSubJob() return 5 end
                function p:getSubLvl() return self.levels[5] end
                function p:getGil() return self.gil end
                function p:setGil(n) self.gil = n end
                function p:getLevelCap() return self.cap end
                function p:setLevelCap(n) self.cap = n end
                function p:setLevel(n) self.levels[self.main] = n end
                function p:getJobLevel(id) return self.levels[id] or 0 end
                function p:completeQuest(log, id) self.quests[log .. ':' .. id] = true end
                function p:delQuest(log, id) self.quests[log .. ':' .. id] = nil end
                function p:hasCompletedQuest(log, id) return self.quests[log .. ':' .. id] == true end
                function p:hasStatusEffect(id) return self.effects[id] == true end
                function p:isEngaged() return self.engaged end
                p.bag, p.free = {}, 30
                function p:hasItem(id) return (self.bag[id] or 0) > 0 end
                function p:getFreeSlotsCount() return self.free end
                function p:addItem(t)
                    if self.free < 1 then return false end
                    self.free = self.free - 1
                    self.bag[t.id] = (self.bag[t.id] or 0) + t.quantity
                    self.stacks = (self.stacks or 0) + 1
                    local slot = 80 - self.free
                    return { getSlotID = function() return slot end }
                end
                p.sizes, p.bagFree, p.mog = { [0] = 30, [1] = 80, [5] = 80, [8] = 80 }, { [1] = 80, [5] = 1, [8] = 80 }, false
                function p:getContainerSize(bag) return self.sizes[bag] or 0 end
                local plainFree = p.getFreeSlotsCount
                function p:getFreeSlotsCount(bag) if bag and bag ~= 0 then return self.bagFree[bag] end return self.free end
                function p:inMogHouse() return self.mog end
                p.stored = {}                                   -- [bag .. ':' .. slot] = { id, qty }
                p.unlocked, p.sub, p.kis, p.titles, p.spells = { [0] = true }, 5, {}, {}, {}
                function p:hasJob(j) return j <= 6 and j > 0 or self.unlocked[j] == true end
                function p:unlockJob(j) self.unlocked[j] = true end
                function p:getSubJob() return self.sub end
                function p:changeJob(j) self.main = j; self.levels[j] = self.levels[j] or 0 end
                function p:changesJob(j) self.sub = j end
                function p:getNation() return 0 end
                function p:hasKeyItem(k) return self.kis[k] == true end
                function p:addKeyItem(k) self.kis[k] = true end
                function p:addTitle(t) self.titles[t] = true end
                function p:hasSpell(sp) return self.spells[sp] == true end
                function p:addSpell(sp) self.spells[sp] = true end
                function p:getAutomatonName() return 'x' end
                function p:getPet() return nil end
                function p:delSpell(sp) self.spells[sp] = nil end
                p.nation, p.ranks3, p.rankPoints, p.title, p.fame = 0, { [0] = 1, [1] = 1, [2] = 1 }, 300, 0, {}
                p.questsActive, p.missionDone, p.current, p.mstatus, p.cleared = {}, {}, {}, {}, {}
                function p:getNation() return self.nation end
                function p:setNation(n) self.nation = n end
                function p:getRank(n) return self.ranks3[n] end
                function p:setRank(r) self.ranks3[self.nation] = r end
                function p:getRankPoints() return self.rankPoints end
                function p:setRankPoints(n) self.rankPoints = n end
                function p:getTitle() return self.title end
                function p:setTitle(t) self.title = t; self.titles[t] = true end
                function p:hasTitle(t) return self.titles[t] == true end
                function p:getFame(a) return self.fame[a] or 0 end
                function p:setFame(a, n) self.fame[a] = n end
                function p:delKeyItem(k) self.kis[k] = nil end
                function p:getQuestStatus(log, id)
                    if self.quests[log .. ':' .. id] then return 2 end
                    if self.questsActive[log .. ':' .. id] then return 1 end
                    return 0
                end
                function p:addQuest(log, id) self.questsActive[log .. ':' .. id] = true end
                local del = p.delQuest
                function p:delQuest(log, id) del(self, log, id); self.questsActive[log .. ':' .. id] = nil end
                function p:clearVarsWithPrefix(prefix) self.cleared[#self.cleared + 1] = prefix end
                function p:getCurrentMission(log) return self.current[log] or (log == 6 and 0 or 65535) end
                function p:hasCompletedMission(log, id)                -- as the game: CoP's are below the current one
                    if log == 6 then return id < (self.current[6] or 0) end
                    return self.missionDone[log .. ':' .. id] == true
                end
                function p:addMission(log, id) self.current[log] = id end
                function p:completeMission(log, id)
                    if self.current[log] ~= id then return end       -- as the game: only the current mission
                    self.missionDone[log .. ':' .. id] = true
                    if log <= 2 then self.current[log] = nil end
                end
                function p:delMission(log, id)
                    if self.current[log] == id then self.current[log] = nil end
                    self.missionDone[log .. ':' .. id] = nil
                end
                function p:setMissionStatus(log, v) self.mstatus[log] = v end
                function p:getMissionStatus(log) return self.mstatus[log] or 0 end
                p.currency, p.merits, p.fameLevel, p.tele, p.attach, p.vars = {}, 0, 1, {}, {}, {}
                function p:getCurrency(c) return self.currency[c] or 0 end
                function p:setCurrency(c, n) self.currency[c] = n end
                function p:getMeritCount() return self.merits end
                function p:setMerits(n) self.merits = n end
                function p:getFameLevel(a) return self.fameLevel end
                function p:changeContainerSize(bag, delta) self.sizes[bag] = (self.sizes[bag] or 0) + delta end
                function p:hasTeleport(t, b, set) return self.tele[t .. ':' .. b .. ':' .. (set or 0)] == true end
                function p:addTeleport(t, b, set) self.tele[t .. ':' .. b .. ':' .. (set or 0)] = true end
                function p:getTeleport(t) return 0 end
                function p:hasAttachment(i) return self.attach[i] == true end
                function p:unlockAttachment(i) self.attach[i] = true end
                p.assaultNow, p.assaultDone = 0, {}                  -- as the game: completing clears the order in hand
                function p:getCurrentAssault() return self.assaultNow end
                function p:addAssault(id) self.assaultNow = id end
                function p:hasCompletedAssault(id) return self.assaultDone[id] == true end
                function p:completeAssault(id) self.assaultNow = 0; self.assaultDone[id] = true end
                local plainVar = p.getCharVar
                function p:getCharVar(name) if self.vars[name] then return self.vars[name] end return plainVar(self, name) end
                function p:setCharVar(name, v) self.vars[name] = v end
                p.skills, p.ranks, p.ws, p.spellCalls = {}, {}, {}, 0
                local caps = { [4] = { [12] = 3, [36] = 3, [37] = 2 }, [5] = { [3] = 2, [36] = 2 } }   -- per level
                function p:getMaxSkillLevel(level, job, id) return math.floor((caps[job] and caps[job][id] or 0) * level) end
                function p:getCharSkillLevel(id) return self.skills[id] or 0 end
                function p:setSkillLevel(id, v) self.skills[id] = v end
                function p:getSkillRank(id) return self.ranks[id] or 0 end
                function p:setSkillRank(id, r) self.ranks[id] = r end
                function p:hasLearnedWeaponskill(w) return self.ws[w] == true end
                function p:addLearnedWeaponskill(w) self.ws[w] = true end
                function p:delLearnedWeaponskill(w) self.ws[w] = nil end
                local add = p.addSpell
                function p:addSpell(sp, opts) self.spellCalls = self.spellCalls + 1; self.lastOpts = opts; add(self, sp) end
                p.mainHand = { id = 17440, qty = 1 }               -- (what equipID 0 reads, as in the game)
                function p:getStorageItem(bag, slot, equipID)
                    -- as lua_base_entity.cpp: 255 reads the bag's slot, anything else an equipment slot (0 = main)
                    local s = equipID == 255 and self.stored[bag .. ':' .. slot] or (equipID == 0 and self.mainHand) or nil
                    if not s then return nil end
                    return { getID = function() return s.id end, getQuantity = function() return s.qty end }
                end
                function p:getEquippedItem(slot)
                    if self.equipped and slot == 4 then
                        local e = self.equipped
                        return { getLocationID = function() return e[1] end, getSlotID = function() return e[2] end }
                    end
                    return nil
                end
                -- as the server: delItem takes from the bag's first stack of the item, delItemAt from that slot
                function p:delItem(id, qty, bag)
                    for s = 0, 80 do
                        local st = self.stored[bag .. ':' .. s]
                        if st and st.id == id then
                            if st.qty < qty then return false end
                            st.qty = st.qty - qty
                            if st.qty == 0 then self.stored[bag .. ':' .. s] = nil end
                            self.deleted = { id, qty, bag, s }
                            return true
                        end
                    end
                    return false
                end
                function p:delItemAt(id, qty, bag, slot)
                    local st = self.stored[bag .. ':' .. slot]
                    if not st or st.id ~= id or st.qty < qty then return false end
                    st.qty = st.qty - qty
                    if st.qty == 0 then self.stored[bag .. ':' .. slot] = nil end
                    self.deleted = { id, qty, bag, slot }
                    return true
                end
                return p
            end
            GetItemByID = function(id) return { getReqLvl = function() return (id == 12345 or id == 4151) and 99 or 0 end } end
        """)
        self.module = self.lua.execute(_read(SERVER))
        self.spells = tempfile.NamedTemporaryFile("w", suffix=".sql", delete=False, encoding="utf-8")
        self.spells.write(SPELL_SQL)
        self.spells.close()
        self.module.paths["spells"] = self.spells.name + ".none"       # a server from before data/spells.yaml
        self.module.paths["spellTable"] = self.spells.name
        self.items = tempfile.NamedTemporaryFile("w", suffix=".sql", delete=False, encoding="utf-8")
        self.items.write(ITEM_SQL)
        self.items.close()
        self.module.paths["items"] = self.items.name

    def tearDown(self):
        os.remove(self.items.name)

    PRIVATE = "return { hosting = false, world = 'w' }"

    def run_cmd(self, action, guest=False, coop=PRIVATE, player=None):
        self.lua.globals().coop_file = coop
        player = player or self.lua.eval(f"make_player({'true' if guest else 'false'})")
        words = action.split()
        self.lua.globals().commands.xifedit.onTrigger(player, *(words + [None] * (3 - len(words))))
        said = list(player.said.values())
        player.said = self.lua.table()
        return said

    def test_owner_on_a_private_world(self):
        self.assertEqual(self.run_cmd("hello"), ["xifedit:hello|" + SERVER_VERSION + "|private"])
        said = self.run_cmd("state", coop="return { hosting = false, world = 'w' }")
        self.assertEqual(said, ["xifedit:char|Adventurer|BLM|37|RDM|18|12345|50", "xifedit:jobs|BLM=37,RDM=18",
                                "xifedit:unlocked|WAR,MNK,WHM,BLM,RDM,THF|1|WAR,MNK,WHM,BLM,RDM,THF,PLD,DRK,BST,BRD,RNG,SAM,NIN,DRG,SMN",
                                "xifedit:skills|3=0/36,12=0/111,36=0/111,37=0/74",
                                "xifedit:crafts|60/40,48=0,49=0,50=0,51=0,52=0,53=0,54=0,55=0,56=0",
                                "xifedit:ws|SAVAGE_BLADE=0", "xifedit:eras|",
                                "xifedit:nation|0|1,1,1|300|0|sandoria=0/1,bastok=0/1,windurst=0/1,norg=0/1",
                                "xifedit:rules|75|50,55,60,65,70,75|999999999", "xifedit:end|state"])

    # ---- the edits
    def player(self):
        return self.lua.eval("make_player(false)")

    @staticmethod
    def joined(said):
        """The first answer with the "more|" lines that carry it on, as the add-on joins them."""
        text = said[0]
        for more in said[1:]:
            if not more.startswith("xifedit:more|"):
                break
            text += " " + more[len("xifedit:more|"):]
        return text

    def test_gil(self):
        p = self.player()
        said = self.run_cmd("gil 5000", player=p)
        self.assertEqual(said[0], "xifedit:done|Gil 12,345 -> 5,000.")
        self.assertEqual(p.gil, 5000)
        self.assertTrue(said[1].startswith("xifedit:char|") and said[-1] == "xifedit:end|state")
        for bad in ("-1", "1000000000", "1.5", "lots", ""):
            said = self.run_cmd("gil " + bad, player=p)
            self.assertTrue(said[0].startswith("xifedit:error|Gil goes from 0 to 999,999,999"), bad)
        self.assertEqual(p.gil, 5000)

    def test_level_within_the_cap(self):
        p = self.player()
        said = self.run_cmd("level 45", player=p)
        self.assertEqual(said[0], "xifedit:done|BLM level 37 -> 45 (experience in the level reset to 0).")
        self.assertEqual((p.levels[4], p.cap), (45, 50))

    def test_level_above_the_cap_raises_it_with_its_quests(self):
        p = self.player()
        said = self.run_cmd("level 62", player=p)
        self.assertIn("Level cap 50 -> 65 (Limit Break quests done: 3).", said[0])
        self.assertEqual((p.levels[4], p.cap), (62, 65))
        self.assertEqual(sorted(p.quests.keys()), ["3:128", "3:129", "3:130"])

    def test_level_75_on_blue_mage_uses_its_own_quest(self):
        p = self.player()
        p.main, p.levels[16] = 16, 70
        p.cap = 70
        self.run_cmd("level 75", player=p)
        self.assertEqual(list(p.quests.keys()), ["6:40"])

    def test_level_limits_and_sync(self):
        p = self.player()
        for bad in ("0", "76", "x"):
            self.assertTrue(self.run_cmd("level " + bad, player=p)[0].startswith("xifedit:error|Levels go from 1 to 75"))
        p.effects[269] = True
        self.assertIn("synced", self.run_cmd("level 40", player=p)[0])
        p.effects[269], p.engaged = None, True
        self.assertIn("fight", self.run_cmd("level 40", player=p)[0])
        self.assertEqual(p.levels[4], 37)

    def test_cap_raise_needs_a_job_at_the_old_cap(self):
        p = self.player()
        self.assertTrue(self.run_cmd("cap 55", player=p)[0].startswith("xifedit:need|Breaking the limit to 55 needs a job at level 50"))
        p.levels[4] = 50
        self.assertEqual(self.run_cmd("cap 55", player=p)[0], "xifedit:done|Level cap 50 -> 55 (Limit Break quests done: 1).")
        said = self.run_cmd("cap 65", player=p)       # needs a job at 60; the highest is 50
        self.assertTrue(said[0].startswith("xifedit:need|Breaking the limit to 65 needs a job at level 60"))
        self.assertEqual(said[1], "xifedit:more|instead: the cap follows it. Bypass the requirement to do it anyway.")        # the game shows 150 characters of a line
        self.assertEqual(p.cap, 55)
        self.assertTrue(self.run_cmd("cap 52", player=p)[0].startswith("xifedit:error|The level cap can be 50, 55"))

    def test_cap_lower_takes_quests_back_and_the_current_job_down(self):
        p = self.player()
        self.run_cmd("level 70", player=p)
        said = self.run_cmd("cap 55", player=p)
        self.assertEqual(said[0], "xifedit:done|Level cap 70 -> 55. BLM lowered 70 -> 55.")
        self.assertEqual((p.cap, p.levels[4]), (55, 55))
        self.assertEqual(list(p.quests.keys()), ["3:128"])

    def test_cap_lower_refuses_when_another_job_is_above_it(self):
        p = self.player()
        p.cap, p.levels[5] = 60, 58
        said = self.run_cmd("cap 55", player=p)
        self.assertTrue(said[0].startswith("xifedit:error|RDM is level 58, above 55"))
        self.assertEqual(p.cap, 60)

    def test_give_tops_up_a_stack_at_a_time(self):
        p = self.player()
        said = self.run_cmd("give 4096 30", player=p)
        self.assertEqual(said[0], "xifedit:done|30 x fire crystal put in the inventory.")
        self.assertEqual((p.bag[4096], p.stacks, p.free), (30, 3, 27))

    def test_give_needs_room(self):
        p = self.player()
        p.free = 2
        said = self.run_cmd("give 4112 25", player=p)
        self.assertEqual(said[0], "xifedit:error|Not enough room in the inventory: 3 slots needed, 2 free.")
        self.assertIsNone(p.bag[4112])

    def test_give_rare_only_one(self):
        p = self.player()
        self.assertTrue(self.run_cmd("give 9091 2", player=p)[0].startswith("xifedit:need|broken lu shangs fishing rod +1 is Rare"))
        said = self.run_cmd("give 9091 1", player=p)
        self.assertEqual(said[0], "xifedit:done|1 x broken lu shangs fishing rod +1 put in the inventory. "
                                  "It is Ex: it can't be traded away again.")
        self.assertIn("you already have one", self.run_cmd("give 9091 1", player=p)[0])
        self.assertEqual(p.bag[9091], 1)
        self.run_cmd("give 13000 2", player=p)                    # NO_RARE_CHECK is not RARE
        self.assertEqual(p.bag[13000], 2)

    def test_give_refusals(self):
        p = self.player()
        for cmd, why in (("give 65535 5", "is currency"), ("give 513 1", "Linkshells are made in the game"),
                         ("give 12345 1", "level 99 gear, above this world's level cap (75)"),
                         ("give 999 1", "not in this world's item list"), ("give 4096 0", "Give at least one"),
                         ("give x 1", "Pick an item first"), ("give", "Pick an item first")):
            said = self.run_cmd(cmd, player=p)
            self.assertTrue(said[0].startswith("xifedit:error|") and why in said[0], (cmd, said[0]))
        self.assertEqual(p.free, 30)

    def test_give_echo_drops(self):
        """Echo Drops is a medicine: the server's getReqLvl() said 99 for it, but only gear has a level."""
        p = self.player()
        said = self.run_cmd("give 4151 3", player=p)
        self.assertEqual(said[0], "xifedit:done|3 x flask of echo drops put in the inventory.")
        self.assertEqual(p.bag[4151], 3)

    def test_give_to_another_bag(self):
        p = self.player()
        said = self.run_cmd("give 4096 12 5", player=p)                 # a stack for the Mog Satchel
        self.assertEqual(said[0], "xifedit:move|5|4096|51:12")            # the add-on moves inventory slot 51
        self.assertEqual(said[1], "xifedit:done|12 x fire crystal put in the inventory, on its way to the Mog Satchel.")
        said = self.run_cmd("give 4096 24 5", player=p)                 # two stacks, one free slot in the satchel
        self.assertEqual(said[0], "xifedit:error|Not enough room in the Mog Satchel: 2 slots needed, 1 free.")

    def test_bag_rules(self):
        p = self.player()
        for cmd, why in (("give 4096 1 6", "You have no Mog Sack"), ("give 4096 1 1", "only be reached in your Mog House"),
                         ("give 4096 1 8", "holds only equipment"), ("give 4096 1 3", "Pick one of your bags"),
                         ("give 4096 1 99", "Pick one of your bags")):
            said = self.run_cmd(cmd, player=p)
            self.assertTrue(said[0].startswith("xifedit:error|") and why in said[0], (cmd, said[0]))
        p.mog = True                                                     # in the Mog House: the safe is fine
        self.assertTrue(self.run_cmd("give 4096 1 1", player=p)[0].startswith("xifedit:move|1|4096|"))
        self.assertTrue(self.run_cmd("give 12345 1 8", player=p)[0].startswith("xifedit:error|big helm is level 99"))

    def test_remove_from_a_bag(self):
        p = self.player()
        p.stored["5:3"] = self.lua.table_from({"id": 4112, "qty": 7})
        self.assertTrue(self.run_cmd("remove 5 3 4096", player=p)[0].startswith("xifedit:error|That item is no longer"))
        said = self.run_cmd("remove 5 3 4112", player=p)
        self.assertEqual(said[0], "xifedit:done|7 x potion removed from the Mog Satchel.")
        self.assertEqual(list(p.deleted.values()), [4112, 7, 5, 3])
        p.deleted = None
        p.stored["5:3"] = self.lua.table_from({"id": 4112, "qty": 7})
        p.equipped = self.lua.table_from({1: 5, 2: 3})
        self.assertIn("equipped: take it off first", self.run_cmd("remove 5 3 4112", player=p)[0])
        self.assertIsNone(p.deleted)

    def test_remove_the_right_stack_of_several(self):
        """Three stacks of one item (12, 12, 2): removing the 2 takes that stack, not 2 from the first 12, so removing
        the 12s after it still works (2.5.2 and before: 15 of 17 removed, two refused)."""
        p = self.player()
        for slot, qty in ((40, 12), (63, 12), (70, 2)):
            p.stored[f"0:{slot}"] = self.lua.table_from({"id": 859, "qty": qty})
        for slot in (70, 40, 63):
            said = self.run_cmd(f"remove 0 {slot} 859", player=p)
            self.assertTrue(said[0].startswith("xifedit:done|"), f"slot {slot}: {said[0]}")
            self.assertEqual(list(p.deleted.values())[3], slot, "taken from that slot")
        self.assertEqual(len(list(p.stored.keys())), 0, "all three stacks gone")

    def test_remove_without_delItemAt(self):
        """A server without delItemAt: delItem only for the bag's first stack of the item (it takes from that one)."""
        p = self.player()
        p.delItemAt = None
        p.stored["0:40"] = self.lua.table_from({"id": 859, "qty": 12})
        p.stored["0:70"] = self.lua.table_from({"id": 859, "qty": 2})
        said = self.run_cmd("remove 0 70 859", player=p)
        self.assertIn("first stack", said[0])
        self.assertEqual(p.stored["0:40"].qty, 12, "nothing taken")
        self.assertTrue(self.run_cmd("remove 0 40 859", player=p)[0].startswith("xifedit:done|"))
        self.assertTrue(self.run_cmd("remove 0 70 859", player=p)[0].startswith("xifedit:done|"), "now it is the first")

    def test_move_between_bags(self):
        """2.9.0: "move <bag> <slot> <id> <to>" hands the move to the map server's XifoMoveItem (from any zone), after
        the same checks as a removal; a map server without it is told so."""
        p = self.player()
        p.stored["5:3"] = self.lua.table_from({"id": 4112, "qty": 7})
        g = self.lua.globals()
        self.assertIn("needs XifoMoveItem", self.run_cmd("move 5 3 4112 0", player=p)[0])
        self.lua.execute("""
            move_answer, move_calls = { ok = true, slot = 9 }, {}
            function XifoMoveItem(charId, from, slot, id, to)
                move_calls[#move_calls + 1] = { charId, from, slot, id, to }
                return move_answer
            end
        """)
        said = self.run_cmd("move 5 3 4112 0", player=p)
        self.assertEqual(said[0], "xifedit:done|7 x potion moved from the Mog Satchel to the inventory.")
        self.assertEqual(list(g.move_calls[1].values()), [21828, 5, 3, 4112, 0])
        self.assertTrue(self.run_cmd("move 5 3 4096 0", player=p)[0].startswith("xifedit:error|That item is no longer"))
        self.assertTrue(self.run_cmd("move 5 3 4112 5", player=p)[0].startswith("xifedit:error|Pick another bag"))
        self.assertTrue(self.run_cmd("move 5 3 4112 3", player=p)[0].startswith("xifedit:error|Pick another bag"))
        for why, text in (("worn", "equipped: take it off first"), ("full", "inventory is full"),
                          ("closed", "not open for this character"), ("odd", "would not move potion")):
            g.move_answer = self.lua.table_from({"ok": False, "why": why})
            self.assertIn(text, self.run_cmd("move 5 3 4112 0", player=p)[0], why)
        self.assertEqual(len(g.move_calls), 5, "the refused ones above never reached the map server")
        p.bagFree[1] = 0                                                     # a full Mog Safe: not even asked
        self.assertIn("Mog Safe is full", self.run_cmd("move 5 3 4112 1", player=p)[0])
        self.assertEqual(len(g.move_calls), 5)

    def test_live_requests_from_the_desktop_app(self):
        """While the world runs, the app's requests (log/xifedit-live-in.txt) go through the same remove, for a
        character who is logged in; the answers land in log/xifedit-live-out.txt and a heartbeat in xifedit-live.txt."""
        p = self.player()
        p.stored["0:4"] = self.lua.table_from({"id": 4112, "qty": 2})
        g = self.lua.globals()
        g.live_player = p
        self.lua.execute("""
            files = {}
            function fake_open(path, mode)
                if mode == 'r' then
                    if files[path] == nil then return nil end
                    local text = files[path]
                    return { read = function() return text end, close = function() end }
                end
                if mode == 'w' then files[path] = '' end
                return { write = function(_, s) files[path] = (files[path] or '') .. s end, close = function() end }
            end
            function fake_remove(path) files[path] = nil end
            function fake_find(id) if id == 21828 then return live_player end return nil end
        """)
        live = self.module.LIVE
        tick = lambda: self.module.liveTick(g.fake_open, g.fake_remove, g.fake_find)  # noqa: E731
        tick()
        self.assertTrue(str(g.files[live.alive]).startswith(SERVER_VERSION + " "), "the heartbeat")
        self.assertIsNone(g.files[live.output], "no requests: no answers")
        g.files[live.input] = ("7-1 21828 en remove 0 4 4112\n7-2 21828 en remove 0 9 4096\n"
                               "7-3 99 en remove 0 4 4112\n7-4 21828 en dance\n")
        tick()
        self.assertIsNone(g.files[live.input], "the request file is taken")
        answers = str(g.files[live.output]).splitlines()
        self.assertEqual(answers[0], "7-1|ok|2 x potion removed from the inventory.")
        self.assertTrue(answers[1].startswith("7-2|error|That item is no longer in that slot"))
        self.assertTrue(answers[2].startswith("7-3|offline|"), "a character who isn't logged in")
        self.assertTrue(answers[3].startswith("7-4|error|Unknown request"), "only removals and moves")
        self.assertEqual(list(p.deleted.values()), [4112, 2, 0, 4])
        p.stored["0:6"] = self.lua.table_from({"id": 4112, "qty": 3})            # a move (2.9.0)
        self.lua.execute("function XifoMoveItem() return { ok = true, slot = 1 } end")
        g.files[live.input] = "7-5 21828 en move 0 6 4112 5\n"
        tick()
        self.assertEqual(str(g.files[live.output]).splitlines()[-1], "7-5|ok|3 x potion moved from the inventory to the Mog Satchel.")
        g.files[live.input] = "8-1 21828 ja remove 0 4 4112\n"
        g.coop_file = "return { hosting = true, world = 'w' }"                 # hosting co-op: refused as in game
        p.deleted = None
        tick()
        self.assertTrue(str(g.files[live.output]).splitlines()[-1].startswith("8-1|error|"))
        self.assertIsNone(p.deleted)

    def test_live_give_from_the_desktop_app(self):
        """own 0.15.0: the app's "give" goes through the same give as "!xifedit give"; for a bag, the new stacks are then
        moved there (the add-on does that after a give in the game, and nothing does it for the app)."""
        p = self.player()
        g = self.lua.globals()
        g.live_player = p
        self.lua.execute("""
            files, move_calls = {}, {}
            function fake_open(path, mode)
                if mode == 'r' then
                    if files[path] == nil then return nil end
                    local text = files[path]
                    return { read = function() return text end, close = function() end }
                end
                if mode == 'w' then files[path] = '' end
                return { write = function(_, s) files[path] = (files[path] or '') .. s end, close = function() end }
            end
            function fake_remove(path) files[path] = nil end
            function fake_find(id) if id == 21828 then return live_player end return nil end
            local add = live_player.addItem
            function live_player:addItem(t)
                local added = add(self, t)
                if added then self.stored['0:' .. added:getSlotID()] = { id = t.id, qty = t.quantity } end
                return added
            end
            function XifoMoveItem(charId, from, slot, id, to)
                move_calls[#move_calls + 1] = string.format('%d:%d>%d', from, slot, to)
                return { ok = true, slot = 1 }
            end
        """)
        live = self.module.LIVE
        tick = lambda: self.module.liveTick(g.fake_open, g.fake_remove, g.fake_find)  # noqa: E731
        g.files[live.input] = "9-1 21828 en give 4112 5 0\n9-2 21828 en give 4112 15 1\n"
        tick()
        answers = str(g.files[live.output]).splitlines()
        self.assertEqual(answers[0], "9-1|ok|5 x potion put in the inventory.")
        self.assertEqual(answers[1], "9-2|ok|15 x potion put in the inventory, then moved to the Mog Safe.")
        self.assertEqual(list(g.move_calls.values()), ["0:52>1", "0:53>1"], "both new stacks, not the first give's")
        self.lua.execute("function XifoMoveItem() return { ok = false, why = 'full' } end")
        g.files[live.input] = "9-3 21828 en give 4112 2 1\n"
        tick()
        self.assertEqual(str(g.files[live.output]).splitlines()[-1],
                         "9-3|ok|2 x potion put in the inventory, on its way to the Mog Safe. 0 of the stacks moved; the "
                         "rest stayed in the inventory: The Mog Safe is full.")
        self.lua.execute("XifoMoveItem = nil")
        g.files[live.input] = "9-4 21828 en give 4112 2 1\n"
        tick()
        self.assertEqual(str(g.files[live.output]).splitlines()[-1],
                         "9-4|error|The Mog Safe can only be reached in your Mog House.", "no server moves: as in game")

    def test_unlock_a_job_as_its_quest_would(self):
        p = self.player()
        said = self.run_cmd("unlock PLD", player=p)                       # the highest job is 37: past 30
        self.assertEqual(said[0], "xifedit:done|PLD unlocked. Its quest flagged complete. Its gesture key item given.")
        self.assertTrue(p.unlocked[7] and p.kis[1744] and p.titles[209] and p.quests["0:60"])
        self.assertEqual(self.run_cmd("unlock WAR", player=p)[0], "xifedit:done|WAR is a starting job: every character has it.")
        self.assertTrue(self.run_cmd("unlock BLU", player=p)[0].startswith("xifedit:error|BLU is not in this world's era"))
        self.run_cmd("unlock SMN", player=p)
        self.assertTrue(p.spells[296])                                     # Carbuncle, as the quest gives it

    def test_advanced_job_needs_a_job_at_30_unless_bypassed(self):
        p = self.player()
        p.levels[4], p.levels[5] = 20, 18
        said = self.run_cmd("unlock DRK", player=p)
        self.assertTrue(said[0].startswith("xifedit:need|Unlocking DRK needs another job at level 30"), said[0])
        self.assertIsNone(p.unlocked[8])
        self.assertTrue(self.run_cmd("unlock DRK force", player=p)[0].startswith("xifedit:done|DRK unlocked."))
        self.assertTrue(p.unlocked[8])

    def test_main_and_support_job(self):
        p = self.player()
        said = self.run_cmd("main RDM", player=p)                       # RDM was the support job
        self.assertEqual(said[0], "xifedit:done|Main job BLM -> RDM. Support job cleared (it was the new main job).")
        self.assertEqual((p.main, p.sub), (5, 0))
        self.assertEqual(self.run_cmd("sub BLM", player=p)[0], "xifedit:done|Support job - -> BLM.")
        self.assertEqual(p.sub, 4)
        self.assertEqual(self.run_cmd("sub RDM", player=p)[0], "xifedit:error|The support job can't be the main job.")
        self.assertEqual(self.run_cmd("sub none", player=p)[0], "xifedit:done|Support job BLM removed.")
        p.engaged = True
        self.assertEqual(self.run_cmd("main WAR", player=p)[0], "xifedit:error|Not in the middle of a fight.")

    def test_bypass_the_rare_rule(self):
        p = self.player()
        self.run_cmd("give 9091 1", player=p)
        self.assertTrue(self.run_cmd("give 9091 1", player=p)[0].startswith("xifedit:need|"))
        self.assertTrue(self.run_cmd("give 9091 1 0 force", player=p)[0].startswith("xifedit:done|1 x broken"))
        self.assertEqual(p.bag[9091], 2)

    def test_learn_a_spell_at_a_jobs_level(self):
        p = self.player()                                                  # BLM 37, RDM 18
        self.assertEqual(self.run_cmd("spell 160", player=p)[0], "xifedit:done|Spell Stone II learned.")
        self.assertTrue(p.spells[160])
        said = self.run_cmd("spell 1", player=p)                          # cure: WHM 1, RDM 3 - RDM is 18
        self.assertEqual(said[0], "xifedit:done|Spell Cure learned.")
        p.levels[5] = 0
        p.spells[1] = None
        said = self.run_cmd("spell 1", player=p)
        self.assertTrue(said[0].startswith("xifedit:need|No job of yours can learn Cure yet (needs WHM 1, RDM 3, PLD 5)"), said[0])
        self.assertTrue(self.run_cmd("spell 1 force", player=p)[0].startswith("xifedit:done|Spell Cure learned."))
        self.assertTrue(self.run_cmd("spell 513", player=p)[0].startswith("xifedit:error|Spell 513 doesn't exist in this world's era"))
        self.assertEqual(self.run_cmd("forget 160", player=p)[0], "xifedit:done|Spell Stone II forgotten.")
        self.assertIsNone(p.spells[160])

    def test_spells_from_the_yaml_file_with_a_modules_patch(self):
        import shutil
        root = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, root, True)
        write_spell_yaml(root)
        self.module.paths["spells"] = os.path.join(root, "data", "spells.yaml")
        self.module.paths["modules"] = os.path.join(root, "modules") + os.sep
        self.module.paths["spellTable"] = self.spells.name + ".none"
        p = self.player()
        self.assertEqual(self.run_cmd("spell 160", player=p)[0], "xifedit:done|Spell Stone II learned.")
        said = self.run_cmd("spell 1 force", player=self.player())
        self.assertTrue(said[0].startswith("xifedit:done|Spell Cure learned."), said[0])
        said = self.run_cmd("spell 513", player=p)
        self.assertIn("doesn't exist in this world's era", said[0])
        self.assertTrue(self.run_cmd("spell 879", player=p)[0].startswith("xifedit:error|"))   # Capture needed

    def test_learn_every_spell_the_levels_allow(self):
        p = self.player()
        said = self.run_cmd("spells all", player=p)
        self.assertEqual(said[0], "xifedit:done|Learned 3 spells available at the current levels of every unlocked job (BLM 2, RDM 1).")
        self.assertEqual(p.spellCalls, 3)
        self.assertTrue(p.lastOpts.sendUpdate)                            # one spell list to the game, at the end
        self.assertIsNone(p.spells[298])                                  # Titan comes from a quest
        self.assertTrue(self.run_cmd("spells main", player=p)[0].startswith("xifedit:done|No new spells: the main job (BLM 37) already knows"))
        self.assertTrue(self.run_cmd("spells PLD", player=p)[0].startswith("xifedit:error|PLD is locked"))

    def test_no_spells_at_all(self):
        self.module.paths["spells"] = os.path.join(tempfile.gettempdir(), "no-such-world", "data", "spells.yaml")
        self.module.paths["spellTable"] = os.path.join(tempfile.gettempdir(), "no-such-world", "spell_list.sql")
        said = self.run_cmd("spells all", player=self.player())
        self.assertIn("data/spells.yaml", said[0])

    def test_skills_to_what_the_jobs_allow(self):
        p = self.player()                                                  # staff: BLM 37 x 3 = 111
        self.assertEqual(self.run_cmd("skill 12 100", player=p)[0], "xifedit:done|Staff skill 0 -> 100.")
        self.assertEqual(p.skills[12], 1000)
        said = self.run_cmd("skill 12 200", player=p)
        self.assertEqual(said[0], "xifedit:error|Staff goes up to 111 for you (BLM 37 is your best job for it). Raise a job for more.")
        self.assertTrue(self.run_cmd("skill 1 5", player=p)[0].startswith("xifedit:error|Unknown skill 1"))
        self.assertEqual(self.run_cmd("skill 12 3", player=p)[0], "xifedit:done|Staff skill 100 -> 3.")   # lowering is fine
        said = self.run_cmd("skills all", player=p)
        self.assertEqual(said[0], "xifedit:done|Raised 4 skills to the cap of every unlocked job: Sword 36, Staff 111, Elemental Magic 111, Dark Magic 74.")

    def test_automaton_skills_to_the_best_frame_and_head(self):
        """Puppetmaster's: the best frame's rank bettered by the best head's bonus, its cap taken from a job's skill of
        that rank (here rank 1 is 3 a level, rank 2 is 2 a level)."""
        self.lua.execute("""
            xi.settings.main.ENABLE_TOAU = 1
            xi.pets = { automaton = { skillCaps = {
                frames = { [1] = { [22] = 2, [23] = 4 }, [2] = { [23] = 3 } },
                heads = { [1] = { [23] = -2 } } } } }
        """)
        p = self.player()
        self.assertTrue(self.run_cmd("skill 22 10", player=p)[0].startswith("xifedit:error|No job of yours has Automaton Melee"))
        p.unlocked[18] = True
        p.levels[18] = 40
        said = self.run_cmd("skill 22 81", player=p)
        self.assertEqual(said[0], "xifedit:error|Automaton Melee goes up to 80 for you (PUP 40 is your best job for it). Raise a job for more.")
        said = self.run_cmd("skills PUP", player=p)
        self.assertIn("Automaton Melee 80", said[0])
        self.assertIn("Automaton Archery 120", said[0])                    # frame 3, head -2: rank 1
        self.assertNotIn("Automaton Magic", said[0])                       # no frame has it
        self.assertEqual((p.skills[22], p.skills[23]), (800, 1200))

    def test_crafts_with_their_rank_and_shared_levels(self):
        p = self.player()
        self.assertEqual(self.run_cmd("craft 50 65", player=p)[0], "xifedit:done|Smithing 0 (Amateur) -> 65 (Craftsman).")
        self.assertEqual((p.skills[50], p.ranks[50]), (650, 6))
        self.run_cmd("craft 51 90", player=p)                             # 5 + 30 levels above 60 of 40
        said = self.run_cmd("craft 52 70", player=p)
        self.assertEqual(said[0], "xifedit:error|Crafts above level 60 share 40 levels in this world: Clothcraft 70 would need 45. Lower another craft first.")
        self.assertEqual(self.run_cmd("craft fishing 100", player=p)[0], "xifedit:done|Fishing 0 (Amateur) -> 100 (Veteran).")
        self.assertTrue(self.run_cmd("craft 50 101", player=p)[0].startswith("xifedit:error|A craft goes from 0 to 100"))

    def test_weapon_skill_with_its_quest(self):
        p = self.player()
        said = self.run_cmd("ws SAVAGE_BLADE on", player=p)
        self.assertEqual(said[0], "xifedit:done|Weapon skill Savage Blade learned. The quest that teaches it flagged complete.")
        self.assertTrue(p.ws[5] and p.quests["0:41"])
        self.run_cmd("ws SAVAGE_BLADE off", player=p)
        self.assertIsNone(p.ws[5])
        self.assertIsNone(p.quests["0:41"])
        self.assertTrue(self.run_cmd("ws ASURAN_FISTS on", player=p)[0].startswith("xifedit:error|No quest of this world teaches"))

    def test_quests_keep_their_game_state_in_step(self):
        p = self.player()
        said = self.run_cmd("quest 0 60 done", player=p)                 # A Knight's Test: Paladin's quest
        self.assertTrue(said[0].startswith("xifedit:done|Quest 'A Knights Test' flagged complete (its progress variables are cleared). PLD unlocked (its quest was flagged complete)."), said[0])
        self.assertTrue(p.unlocked[7])
        self.assertIn("Quest[0][60]", list(p.cleared.values()))
        self.assertIn("locking a job again", self.run_cmd("quest 0 60 none", player=p)[0])
        self.assertTrue(self.run_cmd("quest 3 128 done", player=p)[0].startswith("xifedit:need|Breaking the limit to 55"))
        p.levels[4] = 50
        self.assertIn("Level cap 50 -> 55", self.run_cmd("quest 3 128 done", player=p)[0])
        self.assertEqual(p.cap, 55)
        self.assertIn("Weapon skill Savage Blade learned", self.run_cmd("quest 0 41 done", player=p)[0])
        self.assertTrue(p.ws[5])
        self.assertEqual(self.run_cmd("quest 0 41 active", player=p)[0],
                         "xifedit:done|Quest 'Old Wounds' flagged in progress. Weapon skill Savage Blade forgotten (its quest teaches it).")
        self.assertEqual(p.getQuestStatus(p, 0, 41), 1)
        self.assertTrue(self.run_cmd("quest 7 1 done", player=p)[0].startswith("xifedit:error|That quest log is not in this world's era"))
        said = self.run_cmd("query quests 0", player=p)
        self.assertEqual(said, ["xifedit:qs|log=0,41=1,60=2", "xifedit:end|query"])

    def test_missions_hand_out_their_lasting_key_items(self):
        """What a jump marks done hands out its key items, less what a done mission takes back; no second mercenary
        badge for one promoted already; un-done missions don't take theirs back (and say so)."""
        self.lua.execute("""
            xi.keyItem.SUPPLIES_PACKAGE, xi.keyItem.PSC_WILDCAT_BADGE = 1001, 780
            xi.keyItem.PFC_WILDCAT_BADGE, xi.keyItem.RAILLEFALS_LETTER = 781, 1002
        """)
        kis = self.module.missionKeyItems[0]
        kis.SMASH_THE_ORCISH_SCOUTS = self.lua.eval("{ { 'SUPPLIES_PACKAGE' }, {} }")
        kis.BAT_HUNT = self.lua.eval("{ { 'PSC_WILDCAT_BADGE', 'RAILLEFALS_LETTER' }, { 'SUPPLIES_PACKAGE' } }")
        p = self.player()
        said = self.joined(self.run_cmd("missions 0 1", player=p))
        self.assertIn("Key item 'Supplies Package' given (Smash the Orcish Scouts).", said)
        self.assertTrue(p.kis[1001] and p.kis[780] is None)
        said = self.joined(self.run_cmd("missions 0 2", player=p))         # held, then used up by the next one
        self.assertIn("Key item 'Supplies Package' taken away (Bat Hunt uses it up).", said)
        self.assertTrue(p.kis[1001] is None and p.kis[780])
        p = self.player()
        self.run_cmd("missions 0 2", player=p)
        self.assertEqual((p.kis[1001], p.kis[780], p.kis[1002]), (None, True, True))
        said = self.joined(self.run_cmd("missions 0 0", player=p))
        self.assertIn("not taken back", said)
        self.assertTrue(p.kis[780])
        p = self.player()
        p.kis[781] = True                                                   # promoted to Private First Class
        self.run_cmd("missions 0 2", player=p)
        self.assertEqual((p.kis[780], p.kis[1002]), (None, True))

    @unittest.skipUnless(os.path.isdir(KIT_SCRIPTS), "the world's mission scripts are not on this PC")
    def test_mission_key_items_match_the_desktop_reading(self):
        from xifedit import gamedata as G
        reading = G.missions(KIT_SCRIPTS)
        table = self.module.missionKeyItems
        for log in (0, 1, 2, 3, 4, 6):
            ours = {e: (list(v[1].values()), list(v[2].values())) for e, v in table[log].items()}
            want = {m["enum"]: (m["gives"], m["takes"]) for m in reading[log] if m["gives"] or m["takes"]}
            self.assertEqual({e: ours[e] for e in ours}, {e: want[e] for e in ours}, log)
            if log == 4:
                self.assertEqual(ours["IMMORTAL_SENTRIES"], (["PSC_WILDCAT_BADGE"], ["SUPPLIES_PACKAGE"]))

    def test_cop_moves_only_its_current_mission(self):
        """Chains of Promathia keeps no flags: a jump sets the current mission (0 none begun, The Last Verse when the
        story is done), and what the done missions give and use up goes with it."""
        self.lua.execute("""
            xi.settings.main.ENABLE_COP = 1
            xi.mission.id.cop = { ANCIENT_FLAMES_BECKON = 101, THE_RITES_OF_LIFE = 110, BELOW_THE_ARKS = 118,
                THE_MOTHERCRYSTALS = 128, AN_INVITATION_WEST = 138, THE_LAST_VERSE = 850 }
            xi.keyItem.MYSTERIOUS_AMULET = 1500
            xi.title.ANCIENT_FLAME_FOLLOWER = 301
        """)
        self.module.missionKeyItems[6].AN_INVITATION_WEST = self.lua.eval("{ {}, { 'MYSTERIOUS_AMULET' } }")
        p = self.player()
        said = self.joined(self.run_cmd("missions 6 2", player=p))         # through 1-1 The Rites of Life
        self.assertIn("Current mission: 1-2 Below the Arks.", said)
        self.assertIn("Key item 'Mysterious Amulet' given (The Rites of Life).", said)
        self.assertEqual((p.current[6], p.kis[1500]), (118, True))
        said = self.joined(self.run_cmd("missions 6 5", player=p))         # all five of this world: the story is done
        self.assertIn("Current mission: none, the story is done.", said)
        self.assertIn("Title 'Ancient Flame Follower' earned.", said)
        self.assertIn("Key item 'Mysterious Amulet' taken away (An Invitation West uses it up).", said)
        self.assertEqual((p.current[6], p.kis[1500]), (850, None))
        self.assertEqual("".join(self.run_cmd("query missions 6", player=p)).count(":1:"), 5)
        self.run_cmd("missions 6 0", player=p)
        self.assertIsNone(p.current[6])                                    # not begun
        self.assertEqual("".join(self.run_cmd("query missions 6", player=p)).count(":1:"), 0)

    def test_missions_done_through_with_rank(self):
        p = self.player()
        said = self.run_cmd("missions 0 3", player=p)
        self.assertEqual(self.joined(said), "xifedit:done|San d'Oria missions: done through 1-3 Save the Children (3 of 3). "
                                  "San d'Oria rank 1 -> 2 (it comes with those missions; rank points reset to 0).")
        self.assertTrue(p.missionDone["0:2"] and p.ranks3[0] == 2 and p.rankPoints == 0)
        p.missionDone["0:20"] = True                                       # a journey step: it follows 2-3
        self.run_cmd("missions 0 1", player=p)
        self.assertIsNone(p.missionDone["0:1"])
        self.assertIsNone(p.missionDone["0:20"])
        self.assertEqual(p.ranks3[0], 1)
        self.assertIn("only its own nation's missions", self.run_cmd("missions 1 1", player=p)[0])
        self.assertEqual(self.run_cmd("query missions 0", player=p),
                         ["xifedit:ms|log=0,1:1:1-1:Smash the Orcish Scouts,2:0:1-2:Bat Hunt,3:0:1-3:Save the Children",
                          "xifedit:end|query"])

    def test_nation_fame_key_items_titles(self):
        p = self.player()
        p.kis[900] = True
        said = self.run_cmd("nation 1", player=p)
        self.assertEqual(self.joined(said), "xifedit:done|Allegiance San d'Oria -> Bastok (the game charges 40,000 gil at that "
                                  "rank; not charged here). Rank points reset to 0, as a change of "
                                  "allegiance does. 1 expeditionary force insignia taken away (they end with the allegiance).")
        p.current[1] = 3
        self.assertTrue(self.run_cmd("nation 2", player=p)[0].startswith("xifedit:need|You have a Bastok mission under way"))
        self.assertTrue(self.run_cmd("nation 2 force", player=p)[0].startswith("xifedit:done|Allegiance Bastok -> Windurst"))
        self.assertEqual(self.run_cmd("fame bastok 5", player=p)[0], "xifedit:done|Bastok fame 0 -> 325 points (level 5).")
        self.assertEqual(p.fame[1], 325)
        self.assertEqual(self.run_cmd("fame norg 9", player=p)[0], "xifedit:done|Norg fame 0 -> 613 points (level 9).")
        self.assertEqual(self.run_cmd("ki 1744 on", player=p)[0], "xifedit:done|Key item 'Job Gesture Paladin' given.")
        self.assertEqual(self.run_cmd("ki 1744 off", player=p)[0], "xifedit:done|Key item 'Job Gesture Paladin' taken away.")
        self.assertTrue(self.run_cmd("ki 4 on", player=p)[0].startswith("xifedit:error|Unknown key item"))
        self.assertEqual(self.run_cmd("title 209 show", player=p)[0],
                         "xifedit:done|Title 'Tried And Tested Knight' earned. Shown title set to 'Tried And Tested Knight'.")
        self.assertEqual(self.run_cmd("query titles", player=p), ["xifedit:ti|cur=209,209", "xifedit:end|query"])
        self.assertEqual(self.run_cmd("query kis", player=p), ["xifedit:kis|", "xifedit:end|query"])

    def test_fame_query(self):
        p = self.player()
        p.fame[0], p.fame[1], p.fame[3], p.fame[5] = 613, 275, 340, 20
        said = self.run_cmd("query fame", player=p)
        self.assertEqual(said, ["xifedit:fame|0=613/9,1=275/4,2=0/1,3=340/5,4=0/1,5=20/1", "xifedit:end|query"])
        # Abyssea's nine and Adoulin only in an era that has them (a longer answer would go on in more "fame|" lines)
        self.lua.execute("xi.settings.main.ENABLE_ABYSSEA = 1; xi.settings.main.ENABLE_SOA = 1")
        p.fame[15] = 500
        said = self.run_cmd("query fame", player=p)
        self.assertEqual(said[-1], "xifedit:end|query")
        self.assertTrue(all(line.startswith("xifedit:fame|") for line in said[:-1]))
        areas = ",".join(line[len("xifedit:fame|"):] for line in said[:-1]).split(",")
        self.assertEqual([a.split("=")[0] for a in areas], [str(n) for n in range(16)])
        self.assertIn("15=500/7", areas)
        self.assertTrue(all(len(line) <= 150 for line in said))

    def test_points_and_merits(self):
        self.lua.execute("xi.settings.main.ENABLE_TOAU = 1")              # Aht Urhgan's points, locker, portals
        p = self.player()
        self.assertEqual(self.run_cmd("points imperial_standing 5000", player=p)[0], "xifedit:done|Imperial Standing 0 -> 5,000.")
        self.assertEqual(p.currency["imperial_standing"], 5000)
        self.assertEqual(self.run_cmd("points therion_ichor 1200", player=p)[0], "xifedit:done|Therion Ichor 0 -> 1,200.")
        self.assertEqual(p.currency["therion_ichor"], 1200)
        self.assertTrue(self.run_cmd("points bayld 5", player=p)[0].startswith("xifedit:error|bayld isn't a point balance"))
        self.assertTrue(self.run_cmd("points zeni_point 10000000", player=p)[0].startswith("xifedit:error|Points go from 0 to 9,999,999"))
        self.assertTrue(self.run_cmd("merits 10", player=p)[0].startswith("xifedit:need|Merit points are earned at level 75"))
        self.assertEqual(self.run_cmd("merits 10 force", player=p)[0], "xifedit:done|Unspent merit points 0 -> 10.")
        self.assertTrue(self.run_cmd("merits 31", player=p)[0].startswith("xifedit:error|Unspent merit points go from 0 to 30"))

    def test_gobbiebag_sack_and_locker(self):
        self.lua.execute("xi.settings.main.ENABLE_TOAU = 1")              # Aht Urhgan's points, locker, portals
        p = self.player()
        p.sizes[0], p.sizes[5] = 30, 30
        said = self.run_cmd("gobbiebag 2", player=p)
        self.assertEqual(said[0], "xifedit:done|Gobbiebag: Parts I-II complete. Inventory 30 -> 40 slots. Mog Satchel 30 -> 40 slots.")
        self.assertEqual((p.sizes[0], p.sizes[5]), (40, 40))
        self.assertTrue(p.quests["3:20"] and p.quests["3:21"])
        self.assertTrue(self.run_cmd("gobbiebag 5", player=p)[0].startswith("xifedit:need|Those Gobbiebag parts need Jeuno fame level 3"))
        p.stored["0:38"] = self.lua.table_from({"id": 4096, "qty": 1})
        self.assertIn("slot 38", self.run_cmd("gobbiebag 1", player=p)[0])
        self.assertEqual(self.run_cmd("sack 30", player=p)[0], "xifedit:done|Mog Sack bought (30 slots; it costs 9,980 gil in the game, not charged here).")
        self.assertTrue(self.run_cmd("sack 45", player=p)[0].startswith("xifedit:need|The Artisan Moogle grows"))
        self.assertTrue(self.run_cmd("sack 33", player=p)[0].startswith("xifedit:error|The Mog Sack is not bought"))
        said = self.run_cmd("locker lease max 1", player=p)
        self.assertEqual(said[0], "xifedit:done|Mog Locker never opened -> leased for good. Mog Locker opened (30 slots). Mog Locker access: all areas.")
        self.assertEqual((p.sizes[4], p.vars["mog-locker-access-type"]), (30, 1))

    def test_warps_and_attachments_open_but_never_close_live(self):
        self.lua.execute("xi.settings.main.ENABLE_TOAU = 1")              # Aht Urhgan's points, locker, portals
        p = self.player()
        said = self.run_cmd("homepoint 33 on", player=p)
        self.assertTrue(said[0].startswith("xifedit:done|Home Point warp registered: "), said[0])
        self.assertTrue(p.tele["9:1:1"])                                   # point 33: bit 1 of set 1
        self.assertIn("Use the desktop app", self.joined(self.run_cmd("homepoint 33 off", player=p)))
        self.assertTrue(self.run_cmd("guide all on", player=p)[0].startswith("xifedit:done|Survival Guides registered: all "))
        self.assertEqual(self.run_cmd("outpost 0 on", player=p)[0], "xifedit:done|Outpost warp opened: Ronfaure.")
        self.assertTrue(p.tele["0:5:0"])                                   # San d'Oria's outposts, region + 5
        self.assertEqual(self.run_cmd("runic 1 on", player=p)[0], "xifedit:done|Runic portal attuned: Azouph Isle.")
        self.assertTrue(self.run_cmd("attachment 8449 on", player=p)[0].startswith("xifedit:need|You aren't a Puppetmaster"))
        self.assertEqual(self.run_cmd("attachment 8449 on force", player=p)[0], "xifedit:done|Automaton attachment unlocked: Strobe.")
        said = self.run_cmd("query unlocks", player=p)
        self.assertIn("xifedit:at|8449", said)
        self.assertIn("xifedit:hp|33", said)
        self.assertEqual(said[-1], "xifedit:end|query")

    def test_assaults_clear_but_keep_the_order_in_hand(self):
        self.lua.execute("xi.settings.main.ENABLE_TOAU = 1")
        p = self.player()
        p.assaultNow = 12                                                  # holding Preemptive Strike's orders
        self.assertEqual(self.run_cmd("assault 1 on", player=p)[0], "xifedit:done|Assault cleared: Leujaoam Cleansing.")
        self.assertEqual(p.assaultNow, 12)
        said = self.run_cmd("assault area11 on", player=p)[0]
        self.assertEqual(said, "xifedit:done|Assaults cleared: all 10.")
        self.assertEqual([i for i in range(1, 53) if p.assaultDone[i]], [1] + list(range(11, 21)))
        self.assertEqual(p.assaultNow, 12)                                 # its own order cleared too, still held
        self.assertEqual(self.run_cmd("assault area51 on", player=p)[0],
                         "xifedit:done|Assaults cleared: Nyzul Isle Investigation, Nyzul Isle Uncharted Area Survey.")
        self.assertEqual(self.run_cmd("assault 1 on", player=p)[0], "xifedit:done|Already cleared: nothing to do.")
        self.assertIn("Use the desktop app", self.joined(self.run_cmd("assault 1 off", player=p)))
        self.assertTrue(self.run_cmd("assault 53 on", player=p)[0].startswith("xifedit:error|There is no assault 53"))
        self.assertIn("xifedit:as|1,11,12,13,14,15,16,17,18,19,20,51,52", self.run_cmd("query unlocks", player=p))

    def test_delivery_send_and_collect_all(self):
        self.lua.execute("""
            mailed = {}
            SendItemToDeliveryBox = function(who, id, qty, sender)
                mailed[#mailed + 1] = who .. ':' .. id .. ':' .. qty .. ':' .. sender
                return 0
            end
            DeliveryTakeAll = function(charId) return 3, 2, 'full' end""")
        p = self.player()
        said = self.run_cmd("deliver 4096 30 from:Old_Mog", player=p)
        self.assertEqual(said[0], "xifedit:done|30 x fire crystal sent to the delivery box, from Old Mog (3 stacks). "
                                  "Collect it at a moogle, or with Collect all.")
        self.assertEqual(list(self.lua.globals().mailed.values()),
                         ["Adventurer:4096:12:Old Mog", "Adventurer:4096:12:Old Mog", "Adventurer:4096:6:Old Mog"])
        self.assertIn("from Moogle.", self.run_cmd("deliver 4112 1 from:", player=p)[0])
        self.assertTrue(self.run_cmd("deliver 4112 1 from:Bad!name", player=p)[0].startswith("xifedit:error|A sender's name"))
        self.assertTrue(self.run_cmd("deliver gil 500 from:Moogle", player=p)[0].startswith("xifedit:error|Gil can't be mailed"))
        self.assertTrue(self.run_cmd("deliver 513 1 from:Moogle", player=p)[0].startswith("xifedit:error|linkshell can't be sent"))
        self.assertTrue(self.run_cmd("deliver 9091 2 from:Moogle", player=p)[0].startswith("xifedit:need|broken lu shangs fishing rod +1 is Rare"))
        self.assertIn("It is Ex", self.joined(self.run_cmd("deliver 9091 1 from:Moogle", player=p)))
        self.assertTrue(self.run_cmd("deliver 4096 1201 from:Moogle", player=p)[0].startswith("xifedit:error|That's 101 stacks"))
        self.assertEqual(self.run_cmd("collect", player=p)[0],
                         "xifedit:done|Took 3 items from the delivery box into the inventory. The inventory is full: 2 still waiting.")
        self.lua.execute("DeliveryTakeAll = function() return 0, 0, 'open' end")
        self.assertEqual(self.run_cmd("collect", player=p)[0], "xifedit:error|Close the delivery box window first.")
        self.lua.execute("SendItemToDeliveryBox = function() return 4 end")
        self.assertTrue(self.run_cmd("deliver 4112 1 from:Moogle", player=p)[0].startswith("xifedit:error|The server would not post"))

    def test_give_without_the_item_list(self):
        self.module.paths["items"] = self.items.name + ".missing"     # read at the first give: there is none
        said = self.run_cmd("give 4096 1")
        self.assertTrue(said[0].startswith("xifedit:error|The server could not read its item list"), said[0])

    def test_edits_refused_like_everything_else(self):
        for coop, guest in (("return { hosting = true, world = 'w' }", False), (self.PRIVATE, True), (False, False)):
            p = self.lua.eval(f"make_player({'true' if guest else 'false'})")
            said = self.run_cmd("gil 1", coop=coop, player=p)
            self.assertTrue(said[0].startswith("xifedit:refused|"))
            self.assertTrue(all(s.startswith("xifedit:more|") for s in said[1:]))
            self.assertEqual(p.gil, 12345)

    def test_long_answers_are_split_between_words(self):
        said = self.run_cmd("state", coop="return { hosting = true, world = 'w' }")
        self.assertTrue(all(len(s) <= 140 for s in said), said)
        self.assertTrue(said[1].startswith("xifedit:more|") and len(said) == 2)
        whole = said[0].split("|", 2)[2] + " " + said[1][len("xifedit:more|"):]
        self.assertEqual(whole, "This world is open to co-op visitors: the character editor works only while it is private "
                                "(turn hosting off on the launcher's CO-OP page, then PLAY again).")

    def test_hosting_world_refuses(self):
        said = self.run_cmd("state", coop="return { hosting = true, world = 'w' }")
        self.assertTrue(said[0].startswith("xifedit:refused|hosting|"))

    def test_not_an_xifo_world_refuses(self):
        """A co-op file the launcher didn't write (broken, or the wrong shape), or no co-op script: refused, for everyone."""
        for coop in (False, "error('broken')", "return 'x'", "return { world = 'w' }"):
            said = self.run_cmd("hello", coop=coop)
            self.assertEqual(len(said), 1, coop)
            self.assertTrue(said[0].startswith("xifedit:refused|notxifo|"), coop)
        self.lua.execute("xi.coop = nil")
        self.assertTrue(self.run_cmd("state")[0].startswith("xifedit:refused|notxifo|"))
        self.assertTrue(self.run_cmd("state", coop=None)[0].startswith("xifedit:refused|notxifo|"))

    def test_co_op_never_switched_on_is_private(self):
        """The launcher writes coop_config.lua only once co-op has been switched on: no file is a private world."""
        self.assertEqual(self.run_cmd("hello", coop=None), ["xifedit:hello|" + SERVER_VERSION + "|private"])
        self.assertTrue(self.run_cmd("state", coop=None)[0].startswith("xifedit:char|"))
        self.assertTrue(self.run_cmd("state", coop=None, guest=True)[0].startswith("xifedit:refused|visitor|"))

    def test_visitor_refused(self):
        said = self.run_cmd("state", guest=True)              # the character variable alone is enough
        self.assertEqual(len(said), 1)
        self.assertTrue(said[0].startswith("xifedit:refused|visitor|"))

    def test_visitor_refused_through_coop_lua_too(self):
        self.lua.execute("xi.coop = { isGuest = function(p) return true end }")
        self.assertTrue(self.run_cmd("hello")[0].startswith("xifedit:refused|visitor|"))


@unittest.skipIf(lupa is None, "lupa is not installed")
class AddonTests(unittest.TestCase):
    """The add-on: it sends nothing at all unless the game was started for a server on this PC."""

    def load_addon(self, command_line):
        lua = lupa.LuaRuntime(unpack_returned_tuples=True)
        lua.globals().CMDLINE = command_line
        lua.execute("""
            addon = {}
            sent, typed, handlers, printed = {}, {}, {}, {}
            print = function(s) printed[#printed + 1] = s end
            package.loaded['common'] = true
            package.loaded['imgui'] = setmetatable({}, { __index = function() return function() return false end end })
            package.loaded['ffi'] = {
                cdef = function() end,
                C = { GetCommandLineW = function() return 'w' end,
                      WideCharToMultiByte = function() return #(CMDLINE or '') + 1 end },
                new = function() return {} end,
                string = function() return CMDLINE end,
            }
            AshitaCore = {
                GetPacketManager = function() return { AddOutgoingPacket = function(self, id, bytes)
                    local s = {}
                    for i = 9, #bytes do if bytes[i] == 0 then break end s[#s + 1] = string.char(bytes[i]) end
                    sent[#sent + 1] = table.concat(s)
                end } end,
                GetChatManager = function() return { QueueCommand = function(self, mode, text) typed[#typed + 1] = text end } end,
            }
            ashita = { events = { register = function(event, name, fn) handlers[event] = fn end } }
            string.args = function(s) local t = {} for w in s:gmatch('%S+') do t[#t + 1] = w end return t end
            function fire(event, e) return handlers[event](e) end
        """)
        lua.execute(_read(ADDON))
        lua.execute("fire('load')")
        return lua

    def open_window(self, lua):
        lua.execute("e = { command = '/xifedit', blocked = false }; fire('command', e)")
        lua.execute("os.clock = function() return 1e9 end; fire('d3d_present')")   # long after: the typed fallback is due
        return list(lua.globals().sent.values()), list(lua.globals().typed.values())

    def test_loading_says_how_to_open_it(self):
        local = list(self.load_addon('xiloader.exe --server 127.0.0.1').globals().printed.values())
        self.assertEqual(len(local), 1)
        self.assertIn("Type /xifedit to open it.", local[0])
        remote = list(self.load_addon('xiloader.exe --server 10.0.0.5').globals().printed.values())
        self.assertIn("works only on your own XI: Forever Offline world on this PC", remote[0])

    def test_local_game_says_hello(self):
        for cmd in ('xiloader.exe --server 127.0.0.1 --user a --pass b', 'xiloader.exe --server=localhost',
                    'xiloader.exe --user a --server "127.0.0.2"'):
            sent, typed = self.open_window(self.load_addon(cmd))
            self.assertEqual(sent, ["!xifedit hello"], cmd)

    def test_remote_game_sends_nothing(self):
        for cmd in ('xiloader.exe --server 192.168.1.20 --user a --pass b', 'xiloader.exe --server play.example.com',
                    'xiloader.exe --server 127.0.0.1.example.com', 'xiloader.exe --user a --pass b', 'pol.exe', None):
            sent, typed = self.open_window(self.load_addon(cmd))
            self.assertEqual((sent, typed), ([], []), cmd)

    # ---- the window, clicked through with a stand-in ImGui
    def window(self, ashita_dir=None):
        """A local game with the window open and a character on screen; `click` lists the buttons to press next frame
        (label starts), `typed` what the boxes hold, `drawn` every text drawn in the last frame."""
        lua = self.load_addon('xiloader.exe --server 127.0.0.1')
        lua.globals().ASHITA_DIR = ashita_dir
        lua.execute("""
            local items = { [16535] = { Name = { 'Bronze Sword' }, StackSize = 1, Flags = 0, Level = 1, Slots = 3, Skill = 3,
                                        Jobs = 0x2 + 0x80 },
                            [12505] = { Name = { 'Bronze Cap' }, StackSize = 1, Flags = 0, Level = 20, Slots = 0x10, Jobs = 0x2 },
                            [4096] = { Name = { 'Fire Crystal' }, StackSize = 12, Flags = 0 },
                            [4112] = { Name = { 'Potion' }, StackSize = 12, Flags = 0 },
                            [9091] = { Name = { 'Rare Rod' }, StackSize = 1, Flags = 0xC000 } }
            AshitaCore.GetResourceManager = function() return { GetItemById = function(self, id) return items[id] end } end
            bags = { [0] = { max = 81, items = {} }, [5] = { max = 81, items = { [2] = { Id = 4112, Count = 3, Flags = 0 } } } }
            known = {}
            AshitaCore.GetMemoryManager = function() return { GetInventory = function() return {
                GetContainerCountMax = function(self, bag) return bags[bag] and bags[bag].max or 0 end,
                GetContainerItem = function(self, bag, slot) return bags[bag] and bags[bag].items[slot] or { Id = 0 } end,
            } end, GetPlayer = function() return { HasSpell = function(self, id) return known[id] == true end } end } end
            moved = {}
            local pm = AshitaCore.GetPacketManager()
            local add = pm.AddOutgoingPacket
            AshitaCore.GetPacketManager = function() return { AddOutgoingPacket = function(self, id, bytes)
                if id == 0x29 then moved[#moved + 1] = table.concat(bytes, ',') return end
                return add(self, id, bytes)
            end } end
            click, typed, drawn = {}, {}, {}
            if ASHITA_DIR then AshitaCore.GetInstallPath = function() return ASHITA_DIR end end
            setmetatable(package.loaded['imgui'], { __index = function(t, k)
                return function(a, b)
                    if k:sub(1, 5) == 'Begin' then return true end
                    if k == 'Text' or k == 'TextWrapped' then drawn[#drawn + 1] = a end
                    if k == 'TextColored' then drawn[#drawn + 1] = b end
                    if k == 'SmallButton' then chips[#chips + 1] = a end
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
            function frame(buttons) click = buttons or {} drawn = {} chips = {} fire('d3d_present') click = {} end
            function hear(lines) for _, m in ipairs(lines) do fire('text_in', { message = 'xifedit:' .. m }) end end
            function state(gil, lvl) hear({ 'char|A|BLM|' .. (lvl or 5) .. '|-|0|' .. (gil or 10) .. '|50', 'jobs|BLM=' .. (lvl or 5),
                                            'rules|75|50,55,60|999999999', 'end|state' }) end
            fire('command', { command = '/xifedit' })
            hear({ 'hello|0.5|private' })
            state()
        """)
        return lua

    def sent(self, lua):
        return list(lua.globals().sent.values())

    def test_an_older_world_half_is_pointed_out(self):
        lua = self.window()                                         # the world said hello with 0.5
        lua.execute("frame()")
        chips = lambda: [str(c).split("##")[0] for c in lua.globals().chips.values()]
        self.assertIn("World has v0.5, needs v" + SERVER_VERSION + ": restart the world", chips())
        lua.execute("hear({ 'hello|" + SERVER_VERSION + "|private' }); state(); frame()")
        self.assertIn("Your world on this PC", chips())
        self.assertFalse(any(c.startswith("World has v") for c in chips()))
        lua.execute("hear({ 'hello|99.0.0+0.1.0|private' }); state(); frame()")
        self.assertFalse(any(c.startswith("World has v") for c in chips()), "a newer world half is fine")

    def test_give_an_item_through_pending_changes(self):
        lua = self.window()
        lua.execute("frame({ 'Items & Gil' }); typed['##xifedit_find'] = 'fire'; typed['##xifedit_qty'] = 12")
        lua.execute("for i = 1, 20 do frame() end")                 # the item list is read over a few frames
        lua.execute("frame({ 'Add##xifedit_add4096' })")
        self.assertEqual(self.sent(lua)[-1], "!xifedit state")      # nothing sent yet: it waits in Pending changes
        lua.execute("frame()")
        self.assertIn("1. Give 12 x Fire Crystal -> Inventory", list(lua.globals().drawn.values()))
        lua.execute("frame({ 'Apply' })")
        self.assertEqual(self.sent(lua)[-1], "!xifedit give 4096 12 0")
        lua.execute("hear({ 'done|12 x fire crystal put in the inventory.' }); state(); frame()")
        drawn = list(lua.globals().drawn.values())
        self.assertIn("12 x fire crystal put in the inventory.", drawn)
        self.assertNotIn("1. Give 12 x Fire Crystal -> Inventory", drawn)

    def test_apply_sends_top_to_bottom_and_an_error_stops_the_rest(self):
        lua = self.window()
        lua.execute("frame({ 'Items & Gil' }); typed['##xifedit_gil'] = 5000; frame()")
        lua.execute("frame({ 'Jobs' }); typed['##xifedit_level'] = 9; frame()")
        lua.execute("frame({ 'Apply' })")
        self.assertEqual(self.sent(lua)[-1], "!xifedit gil 5000")
        lua.execute("hear({ 'done|Gil 10 -> 5,000.' }); state(5000)")
        self.assertEqual(self.sent(lua)[-1], "!xifedit level 9")      # the next one goes by itself
        lua.execute("typed['##xifedit_gil'] = nil; typed['##xifedit_level'] = nil")

        lua = self.window()                                           # and with an error on the first
        lua.execute("frame({ 'Items & Gil' }); typed['##xifedit_gil'] = 5000; frame()")
        lua.execute("frame({ 'Jobs' }); typed['##xifedit_level'] = 9; frame(); frame({ 'Apply' })")
        lua.execute("hear({ 'error|Gil goes from 0 to 999,999,999.', 'more|(really)' }); state()")
        self.assertEqual(self.sent(lua)[-1], "!xifedit gil 5000")      # the level change was not sent
        lua.execute("frame()")
        drawn = list(lua.globals().drawn.values())
        self.assertIn("Gil goes from 0 to 999,999,999. (really)", drawn)
        self.assertIn("2. BLM -> level 9", drawn)                     # still pending

    def test_item_browser_categories_and_filters(self):
        root = tempfile.mkdtemp()
        os.makedirs(os.path.join(root, "server", "sql"))
        os.makedirs(os.path.join(root, "Ashita"))
        with open(os.path.join(root, "server", "sql", "item_basic.sql"), "w", encoding="utf-8") as f:
            f.write(HEADER + ITEM_SQL.replace("@HEAD,1);", "@NONE,1);") + SWORD_ROW + CAP_ROW)
        try:
            lua = self.window(os.path.join(root, "Ashita") + os.sep)
            lua.execute("frame({ 'Items & Gil' }); for i = 1, 40 do frame() end")
            drawn = list(lua.globals().drawn.values())
            self.assertIn("Fire Crystal", drawn)                         # all items, by name
            lua.execute("frame({ 'v Weapons', '> Weapons' }); frame()")   # a group: the sword, though the AH has no category for it
            drawn = list(lua.globals().drawn.values())
            self.assertIn("Bronze Sword", drawn)
            self.assertNotIn("Fire Crystal", drawn)
            lua.execute("frame({ 'All items' }); frame({ '> Armor', 'v Armor' }); frame({ '      Head' }); frame()")
            drawn = list(lua.globals().drawn.values())
            self.assertEqual([d for d in drawn if d.startswith("Bronze")], ["Bronze Cap"])
            lua.execute("frame({ 'All items' }); frame({ 'My job & level' }); frame()")   # BLM 5: no WAR gear
            drawn = list(lua.globals().drawn.values())
            self.assertNotIn("Bronze Sword", drawn)
            self.assertNotIn("Bronze Cap", drawn)
            self.assertIn("Fire Crystal", drawn)                          # (no jobs on a crystal: not gear)
        finally:
            import shutil
            shutil.rmtree(root)

    def test_give_to_a_bag_then_move_it_there(self):
        lua = self.window()
        lua.execute("frame({ 'Items & Gil' }); typed['##xifedit_find'] = 'fire'; for i = 1, 20 do frame() end")
        lua.execute("frame({ 'Mog Satchel' }); frame({ 'Add##xifedit_add4096' }); frame({ 'Apply' })")
        self.assertEqual(self.sent(lua)[-1], "!xifedit give 4096 1 5")
        # the server put it in inventory slot 7: once the game shows it there, the add-on moves it
        lua.execute("hear({ 'move|5|4096|7:1', 'done|1 x fire crystal put in the inventory, on its way to the Mog Satchel.' }); state()")
        lua.execute("frame()")
        self.assertEqual(list(lua.globals().moved.values()), [])           # not there yet
        lua.execute("bags[0].items[7] = { Id = 4096, Count = 1, Flags = 0 }; frame()")
        self.assertEqual(list(lua.globals().moved.values()), ["41,6,0,0,1,0,0,0,0,5,7,82"])
        lua.execute("bags[0].items[7] = nil; frame(); frame()")
        self.assertIn("1 x Fire Crystal moved to the Mog Satchel.", list(lua.globals().drawn.values()))

    def test_bags_tab_lists_and_removes(self):
        lua = self.window()
        lua.execute("frame({ 'Bags' }); frame({ '> Mog Satchel' }); frame()")
        drawn = list(lua.globals().drawn.values())
        self.assertIn("   Potion x 3", drawn)
        lua.execute("frame({ 'Remove##xifedit_rm5_2' }); frame({ 'Apply' })")
        self.assertEqual(self.sent(lua)[-1], "!xifedit remove 5 2 4112")

    def test_jobs_tab_unlock_main_and_support(self):
        lua = self.window()
        lua.execute("hear({ 'unlocked|WAR,MNK,WHM,BLM,RDM,THF|0|WAR,MNK,WHM,BLM,RDM,THF,PLD,DRK' }); state(); frame({ 'Jobs' })")
        lua.execute("frame({ 'Unlock##xifedit_unlPLD', 'Main##xifedit_mainWHM', 'Support##xifedit_supRDM' }); frame()")
        drawn = list(lua.globals().drawn.values())
        self.assertIn("1. Main job BLM -> WHM", drawn)                  # top to bottom, as the rows are
        self.assertIn("2. Support job - -> RDM", drawn)
        self.assertIn("3. Unlock PLD (Paladin)", drawn)
        self.assertIn("Support jobs unlocked first.", drawn)
        self.assertIn("not in this era", drawn)                          # BLU and later
        lua.execute("frame({ 'Unlock##xifedit_subjob' }); frame({ 'Apply' })")
        self.assertEqual(self.sent(lua)[-1], "!xifedit main WHM")
        lua.execute("hear({ 'done|Main job BLM -> WHM.' }); state()")
        self.assertEqual(self.sent(lua)[-1], "!xifedit sub RDM")

    def test_bypass_a_requirement(self):
        lua = self.window()
        lua.execute("frame({ 'Jobs' }); frame({ 'Unlock##xifedit_unlDRK' }); frame({ 'Apply' })")
        lua.execute("hear({ 'need|Unlocking DRK needs another job at level 30 first.', 'more|Bypass the requirement to do it anyway.' }); state()")
        lua.execute("frame({ 'Bypass' }); frame({ 'Apply' })")
        self.assertEqual(self.sent(lua)[-1], "!xifedit unlock DRK force")
        lua.execute("hear({ 'done|DRK unlocked.' }); state(); frame()")
        self.assertIn("DRK unlocked.", list(lua.globals().drawn.values()))

    def test_spells_tab_lists_the_era_and_queues(self):
        root = tempfile.mkdtemp()
        os.makedirs(os.path.join(root, "server", "sql"))
        os.makedirs(os.path.join(root, "Ashita"))
        with open(os.path.join(root, "server", "sql", "item_basic.sql"), "w", encoding="utf-8") as f:
            f.write(ITEM_SQL)
        with open(os.path.join(root, "server", "sql", "spell_list.sql"), "w", encoding="utf-8") as f:
            f.write(SPELL_SQL)
        try:
            lua = self.window(os.path.join(root, "Ashita") + os.sep)
            lua.execute("known[1] = true; hear({ 'eras|ROTZ,COP' }); state(); frame({ 'Spells' }); frame()")
            drawn = list(lua.globals().drawn.values())
            self.assertIn("Cure", drawn)
            self.assertIn("Stone II", drawn)
            self.assertNotIn("Venom Shell", drawn)                        # a TOAU spell, and the era has no TOAU
            self.assertIn("WHM 1  RDM 3  PLD 5  SCH 5", drawn)             # every job: this window has no era line
            lua.execute("frame({ 'Learn##xifedit_sp160', 'Forget##xifedit_sp1' }); frame()")
            drawn = list(lua.globals().drawn.values())
            self.assertIn("1. Forget Cure", drawn)
            self.assertIn("2. Learn Stone II", drawn)
            self.assertIn("No job of yours is at its level yet (BLM 26  RDM 35).", drawn)   # BLM 5 in this window
            lua.execute("frame({ 'Every job##xifedit_spellsall' }); frame({ 'Apply' })")
            self.assertEqual(self.sent(lua)[-1], "!xifedit forget 1")
        finally:
            import shutil
            shutil.rmtree(root, ignore_errors=True)

    def test_spells_tab_reads_the_yaml_file_with_a_modules_patch(self):
        import shutil
        root = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, root, True)
        os.makedirs(os.path.join(root, "server", "sql"))
        os.makedirs(os.path.join(root, "Ashita"))
        with open(os.path.join(root, "server", "sql", "item_basic.sql"), "w", encoding="utf-8") as f:
            f.write(ITEM_SQL)
        write_spell_yaml(os.path.join(root, "server"))
        lua = self.window(os.path.join(root, "Ashita") + os.sep)
        lua.execute("known[1] = true; hear({ 'eras|ROTZ,COP' }); state(); frame({ 'Spells' }); frame()")
        drawn = list(lua.globals().drawn.values())
        self.assertIn("Stone II", drawn)
        self.assertNotIn("Venom Shell", drawn)
        self.assertNotIn("Inundation", drawn)                         # Capture needed
        self.assertIn("WHM 2  RDM 3  SCH 5", drawn)                    # the patch: WHM 2, and no PLD
        lua.execute("frame({ 'Learn##xifedit_sp160' }); frame()")
        self.assertIn("1. Learn Stone II", list(lua.globals().drawn.values()))

    def test_skills_tab_skills_crafts_and_weapon_skills(self):
        lua = self.window()
        lua.execute("hear({ 'char|A|BLM|5|-|0|10|50', 'jobs|BLM=5', 'skills|12=10/15,36=0/15', "
                    "'crafts|60/40,48=0,49=0,50=12,51=0,52=0,53=0,54=0,55=0,56=0', 'ws|SAVAGE_BLADE=0,ASURAN_FISTS=1', "
                    "'eras|', 'rules|75|50,55,60|999999999', 'end|state' }); frame({ 'Skills' }); frame()")
        drawn = list(lua.globals().drawn.values())
        for text in ("Staff", "Elemental Magic", "Smithing", "Recruit", "Savage Blade", "Asuran Fists"):
            self.assertIn(text, drawn)
        lua.execute("typed['##xifedit_sk12'] = 500; typed['##xifedit_cr50'] = 45; frame(); typed = {}")
        lua.execute("frame({ 'Learn##xifedit_wsSAVAGE_BLADE', 'Forget##xifedit_wsASURAN_FISTS' }); frame()")
        drawn = list(lua.globals().drawn.values())
        self.assertIn("1. Staff 10 -> 15", drawn)                        # no more than the cap
        self.assertIn("2. Smithing 12 -> 45", drawn)
        self.assertIn("Guild rank Apprentice.", drawn)
        self.assertIn("3. Learn Savage Blade", drawn)
        self.assertIn("4. Forget Asuran Fists", drawn)
        lua.execute("frame({ 'Apply' })")
        self.assertEqual(self.sent(lua)[-1], "!xifedit skill 12 15")
        lua.execute("hear({ 'done|Staff skill 10 -> 15.' }); state()")
        self.assertEqual(self.sent(lua)[-1], "!xifedit craft 50 45")

    def world(self):
        """An Ashita folder next to a world's server folder, with the files the window reads."""
        root = tempfile.mkdtemp()
        for folder in ("server/sql", "server/scripts/globals", "server/scripts/enum", "Ashita"):
            os.makedirs(os.path.join(root, folder))
        for rel, text in (("server/sql/item_basic.sql", ITEM_SQL), ("server/scripts/globals/quests.lua", QUESTS_LUA),
                          ("server/scripts/enum/key_item.codegen.lua", KEY_ITEMS_LUA),
                          ("server/scripts/enum/title.codegen.lua", TITLES_LUA)):
            with open(os.path.join(root, rel), "w", encoding="utf-8") as f:
                f.write(text)
        self.addCleanup(__import__("shutil").rmtree, root, True)
        return self.window(os.path.join(root, "Ashita") + os.sep)

    def test_quests_tab_asks_for_its_log_and_queues(self):
        lua = self.world()
        lua.execute("hear({ 'eras|ROTZ,COP' }); state(); frame({ 'Quests' })")
        self.assertEqual(self.sent(lua)[-1], "!xifedit query quests 0")
        lua.execute("hear({ 'qs|log=0,29=2', 'end|query' }); frame()")
        drawn = list(lua.globals().drawn.values())
        self.assertIn("A Knights Test", drawn)
        self.assertIn("Old Wounds", drawn)
        self.assertNotIn("Aht Urhgan", drawn)                            # not in this era
        lua.execute("frame({ 'Complete##xifedit_q0_102done' }); frame()")
        self.assertIn("1. Quest 'Old Wounds' -> complete", list(lua.globals().drawn.values()))
        lua.execute("frame({ 'Apply' })")
        self.assertEqual(self.sent(lua)[-1], "!xifedit quest 0 102 done")
        lua.execute("hear({ 'done|Quest flagged complete.' }); state(); frame()")
        self.assertEqual(self.sent(lua)[-1], "!xifedit query quests 0")  # asked again after the change

    def test_nation_and_missions_tab(self):
        lua = self.world()
        lua.execute("hear({ 'nation|0|2,1,1|300|0|sandoria=325/5,bastok=0/1,windurst=0/1,norg=0/1' }); state()")
        lua.execute("frame({ 'Nation & missions' })")
        self.assertEqual(self.sent(lua)[-1], "!xifedit query missions 0")
        lua.execute("hear({ 'ms|log=0,1:1:1-1:Smash the Orcish Scouts,2:0:1-2:Bat Hunt', 'end|query' }); frame()")
        drawn = list(lua.globals().drawn.values())
        self.assertIn("1-1  Smash the Orcish Scouts", drawn)
        self.assertIn("Ranks: San d'Oria 2, Bastok 1, Windurst 1. Rank points 300.", drawn)
        lua.execute("frame({ 'Done through here##xifedit_m0_2', 'Bastok##xifedit_nat1' }); typed['##xifedit_famenorg'] = 4; frame(); typed = {}; frame()")
        drawn = list(lua.globals().drawn.values())
        self.assertIn("1. Allegiance San d'Oria -> Bastok", drawn)
        self.assertIn("2. San d'Oria missions done through 1-2 Bat Hunt", drawn)
        self.assertIn("3. Norg fame level 1 -> 4", drawn)                  # typed a frame later

    def test_key_items_and_titles_tab(self):
        lua = self.world()
        lua.execute("frame({ 'Key items & titles' })")
        self.assertEqual(self.sent(lua)[-1], "!xifedit query kis")
        lua.execute("hear({ 'kis|1744', 'end|query' }); frame()")
        drawn = list(lua.globals().drawn.values())
        self.assertIn("Job Gesture Paladin", drawn)
        self.assertIn("Zeruhn Report", drawn)
        self.assertNotIn("None", drawn)
        lua.execute("frame({ 'Give##xifedit_ki1', 'Take away##xifedit_ki1744' }); frame({ 'Titles##xifedit_kvtitles' })")
        self.assertEqual(self.sent(lua)[-1], "!xifedit query titles")
        lua.execute("hear({ 'ti|cur=209,209', 'end|query' }); frame()")
        lua.execute("frame({ 'Show##xifedit_ts210' }); frame()")
        drawn = list(lua.globals().drawn.values())
        self.assertIn("Tried And Tested Knight", drawn)                  # the title shown
        self.assertIn("1. Take away Job Gesture Paladin", drawn)          # by name, as listed
        self.assertIn("2. Give Zeruhn Report", drawn)
        self.assertIn("3. Show the title Dark Sider", drawn)
        self.assertIn("Earned first.", drawn)

    def test_points_and_unlocks_tab(self):
        lua = self.window()
        lua.execute("frame({ 'Points & unlocks' })")
        self.assertEqual(self.sent(lua)[-1], "!xifedit query unlocks")
        lua.execute("hear({ 'pt|sandoria_cp=100,bastok_cp=0', 'ft|merits=2,meritmax=30,inv=80,sat=80,sack=0,locker=0,"
                    "lexp=0,lnow=500,lacc=0,gobbie=0,start=80,outposts=32,runic=0,pup=0', 'hp|0', 'sg|', 'at|', 'end|query' }); frame()")
        drawn = list(lua.globals().drawn.values())
        self.assertIn("San d'Oria conquest points", drawn)
        self.assertIn("This world starts every bag at 80 slots, so the parts change only the quest log.", drawn)
        lua.execute("typed['##xifedit_merits'] = 5; frame(); typed = {}")
        lua.execute("frame({ '> Home Points' }); frame()")
        drawn = list(lua.globals().drawn.values())
        self.assertIn("   Southern San d'Oria #1", drawn)
        lua.execute("frame({ 'Open##xifedit_ohomepoint99', 'Open all##xifedit_allguide' }); frame()")   # 99: no other id starts so
        drawn = list(lua.globals().drawn.values())
        self.assertIn("1. Unspent merit points -> 5", drawn)
        self.assertIn("2. Open Bastok Mines #3", drawn)
        self.assertIn("3. Open all survival guides", drawn)
        lua.execute("frame({ 'Apply' })")
        self.assertEqual(self.sent(lua)[-1], "!xifedit merits 5")

    def test_rare_item_is_queued_as_one(self):
        lua = self.window()
        lua.execute("frame({ 'Items & Gil' }); typed['##xifedit_find'] = 'rod'; typed['##xifedit_qty'] = 5")
        lua.execute("for i = 1, 20 do frame() end; frame({ 'Add##xifedit_add9091' }); frame({ 'Apply' })")
        self.assertEqual(self.sent(lua)[-1], "!xifedit give 9091 1 0")

    def test_mail_an_item_and_collect_all(self):
        lua = self.window()
        lua.execute("frame({ 'Items & Gil' }); typed['##xifedit_find'] = 'fire'; typed['##xifedit_qty'] = 30")
        lua.execute("for i = 1, 20 do frame() end; frame({ 'Delivery box (as mail)' }); typed['##xifedit_sender'] = 'Old Mog'; frame()")
        lua.execute("frame({ 'Add##xifedit_add4096' }); frame()")
        self.assertIn("1. Mail 30 x Fire Crystal to the delivery box, from Old Mog", list(lua.globals().drawn.values()))
        lua.execute("typed['##xifedit_sender'] = 'Bad!'; frame()")
        self.assertIn("1-15 letters, digits, spaces, ' or -", list(lua.globals().drawn.values()))
        lua.execute("frame({ 'Bags' }); frame({ 'Collect all##xifedit_collect' }); frame()")
        self.assertIn("2. Collect everything in the delivery box", list(lua.globals().drawn.values()))
        lua.execute("frame({ 'Apply' })")
        self.assertEqual(self.sent(lua)[-1], "!xifedit deliver 4096 30 from:Old_Mog")
        lua.execute("hear({ 'done|30 x fire crystal sent.' }); state()")
        self.assertEqual(self.sent(lua)[-1], "!xifedit collect")
        lua.execute("frame({ 'Desktop app only' }); frame()")
        self.assertIn("Name, race, face and size", list(lua.globals().drawn.values()))

    def test_a_window_error_does_not_unload_the_addon(self):
        lua = self.window()
        lua.execute("package.loaded['imgui'].TableSetupColumn = function() error('boom') end; frame()")
        lua.execute("package.loaded['imgui'].TableSetupColumn = nil; frame()")       # and it draws again after
        self.assertIn("Jobs", list(lua.globals().drawn.values()))

    def test_answers_from_a_remote_game_are_ignored_but_hidden(self):
        lua = self.load_addon('xiloader.exe --server 10.0.0.5')
        lua.execute("e = { message = 'xifedit:hello|0.1|private', blocked = false }; fire('text_in', e)")
        self.assertTrue(lua.eval("e.blocked"))
        sent, typed = self.open_window(lua)
        self.assertEqual((sent, typed), ([], []))


if __name__ == "__main__":
    unittest.main()
