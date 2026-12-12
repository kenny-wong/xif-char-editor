"""Game rules the editor follows, read from the XI Forever server's own scripts and settings where they live there.

Everything here is read-only: settings (level cap, era switches), enum names (quests, key items, titles) and the
fame table come from server/settings and server/scripts, so the editor follows the world it edits.
"""
import os
import re

from . import i18n

# ----- jobs -----
JOBS = ("WAR", "MNK", "WHM", "BLM", "RDM", "THF", "PLD", "DRK", "BST", "BRD", "RNG", "SAM", "NIN", "DRG", "SMN",
        "BLU", "COR", "PUP", "DNC", "SCH", "GEO", "RUN")
JOB_NAMES = ("Warrior", "Monk", "White Mage", "Black Mage", "Red Mage", "Thief", "Paladin", "Dark Knight", "Beastmaster",
             "Bard", "Ranger", "Samurai", "Ninja", "Dragoon", "Summoner", "Blue Mage", "Corsair", "Puppetmaster",
             "Dancer", "Scholar", "Geomancer", "Rune Fencer")
JOB_COLUMNS = tuple(j.lower() for j in JOBS)          # char_jobs / char_exp column per job
BASE_JOBS = range(1, 7)                               # WAR..THF: every character has them
# Which jobs exist in each era switch (jobs 1-15 are the original game and Rise of the Zilart)
JOB_ERA = {16: "TOAU", 17: "TOAU", 18: "TOAU", 19: "WOTG", 20: "WOTG", 21: "SOA", 22: "SOA"}

# The quest that unlocks each advanced job (scripts/quests: player:unlockJob), with the gesture key item and title
# its completion gives. (log name, quest enum name, key item enum name, title enum name, extra spell)
JOB_UNLOCK = {
    7:  ("sandoria", "A_KNIGHTS_TEST", "JOB_GESTURE_PALADIN", "TRIED_AND_TESTED_KNIGHT", None),
    8:  ("bastok", "BLADE_OF_DARKNESS", "JOB_GESTURE_DARK_KNIGHT", "DARK_SIDER", None),
    9:  ("jeuno", "PATH_OF_THE_BEASTMASTER", "JOB_GESTURE_BEASTMASTER", "ANIMAL_TRAINER", None),
    10: ("jeuno", "PATH_OF_THE_BARD", "JOB_GESTURE_BARD", "WANDERING_MINSTREL", None),
    11: ("windurst", "THE_FANGED_ONE", "JOB_GESTURE_RANGER", "THE_FANGED_ONE", None),
    12: ("outlands", "FORGE_YOUR_DESTINY", "JOB_GESTURE_SAMURAI", "BUSHIDO_BLADE", None),
    13: ("bastok", "AYAME_AND_KAEDE", "JOB_GESTURE_NINJA", "SHADOW_WALKER", None),
    14: ("sandoria", "THE_HOLY_CREST", "JOB_GESTURE_DRAGOON", "HEIR_TO_THE_HOLY_CREST", None),
    15: ("windurst", "I_CAN_HEAR_A_RAINBOW", "JOB_GESTURE_SUMMONER", "RAINBOW_WEAVER", "carbuncle"),
    16: ("ahtUrhgan", "AN_EMPTY_VESSEL", "JOB_GESTURE_BLUE_MAGE", "BEARER_OF_THE_MARK_OF_ZAHAK", None),
    17: ("ahtUrhgan", "LUCK_OF_THE_DRAW", "JOB_GESTURE_CORSAIR", "SEAGULL_PHRATRIE_CREW_MEMBER", None),
    18: ("ahtUrhgan", "NO_STRINGS_ATTACHED", "JOB_GESTURE_PUPPETMASTER", "PROUD_AUTOMATON_OWNER", None),
}
# Support job: either quest unlocks it (scripts/quests/otherAreas: player:unlockJob(0))
SUBJOB_QUESTS = (("otherAreas", "ELDER_MEMORIES"), ("otherAreas", "THE_OLD_LADY"))

# Limit Break: (new cap, quest) - scripts/quests/jeuno/LB0x_*.lua: player:setLevelCap(...)
GENKAI_STEPS = (50, 55, 60, 65, 70, 75, 80, 85, 90, 95, 99)
LIMIT_BREAK = {
    55: ("jeuno", "IN_DEFIANT_CHALLENGE"),
    60: ("jeuno", "ATOP_THE_HIGHEST_MOUNTAINS"),
    65: ("jeuno", "WHENCE_BLOWS_THE_WIND"),
    70: ("jeuno", "RIDING_ON_THE_CLOUDS"),
    75: ("jeuno", "SHATTERING_STARS"),
    80: ("jeuno", "NEW_WORLDS_AWAIT"),
    85: ("jeuno", "EXPANDING_HORIZONS"),
    90: ("jeuno", "BEYOND_THE_STARS"),
    95: ("jeuno", "DORMANT_POWERS_DISLODGED"),
    99: ("jeuno", "BEYOND_INFINITY"),
}
# Blue Mage, Corsair and Puppetmaster break the 70 cap with a quest of their own instead of Shattering Stars
LIMIT_BREAK_75_JOB = {16: ("ahtUrhgan", "THE_BEAST_WITHIN"), 17: ("ahtUrhgan", "BREAKING_THE_BONDS_OF_FATE"),
                      18: ("bastok", "ACHIEVING_TRUE_POWER")}

# Mog House exit quests: (quest log id, quest id, char_stats.mhflag bit) - as char_import.py
MOG_EXIT_QUESTS = ((0, 58, 0x01), (1, 50, 0x02), (2, 65, 0x04), (3, 43, 0x08), (6, 0, 0x10))

# ----- feature unlocks -----
# Gobbiebag (scripts/quests/jeuno/The_Gobbiebag_Part_*.lua, commands/setbag.lua): (inventory size the part starts
# from, quest enum name, Jeuno fame level it needs). Finishing a part adds 5 slots to the inventory and the satchel.
GOBBIEBAG = ((30, "THE_GOBBIEBAG_PART_I", 1), (35, "THE_GOBBIEBAG_PART_II", 1), (40, "THE_GOBBIEBAG_PART_III", 1),
             (45, "THE_GOBBIEBAG_PART_IV", 1), (50, "THE_GOBBIEBAG_PART_V", 3), (55, "THE_GOBBIEBAG_PART_VI", 3),
             (60, "THE_GOBBIEBAG_PART_VII", 4), (65, "THE_GOBBIEBAG_PART_VIII", 4), (70, "THE_GOBBIEBAG_PART_IX", 5),
             (75, "THE_GOBBIEBAG_PART_X", 5))
BAG_MIN, BAG_MAX = 30, 80
# Mog Locker (globals/moghouse.lua): char_vars. Expiry 0 = never opened, -1 = lease ran out, else seconds since
# VANADIEL_EPOCH, at most INT_MAX. Access type 0 = Al Zahbi only (7 days per bronze piece), 1 = all areas (5 days).
LOCKER_EXPIRY_VAR = "mog-locker-expiry-timestamp"
LOCKER_ACCESS_VAR = "mog-locker-access-type"
LOCKER_ACCESS = {0: "Al Zahbi only", 1: "All areas"}
LOCKER_START_SIZE = 30
VANADIEL_EPOCH = 1009810800
INT_MAX = 2147483647
# Mog Sack (globals/artisan.lua): bought at 30 slots, then grown to the inventory's size.
SACK_START_SIZE = 30
# Outpost warps (globals/conquest.lua): char_unlocks.outpost_<nation of the character> bit (region + 5)
OUTPOST_COLUMNS = ("outpost_sandy", "outpost_bastok", "outpost_windy")
OUTPOST_REGIONS = ((0, "Ronfaure"), (1, "Zulkheim"), (2, "Norvallen"), (3, "Gustaberg"), (4, "Derfland"),
                   (5, "Sarutabaruta"), (6, "Kolshushu"), (7, "Aragoneu"), (8, "Fauregandi"), (9, "Valdeaunia"),
                   (10, "Qufim Island"), (11, "Li'Telor"), (12, "Kuzotz"), (13, "Vollbow"), (14, "Elshimo Lowlands"),
                   (15, "Elshimo Uplands"), (16, "Tu'Lia"), (17, "Movalpolos"), (18, "Tavnazian Archipelago"))
OUTPOST_ERA = {17: "COP", 18: "COP"}
OUTPOST_BIT_OFFSET = 5
# Runic portals (globals/teleports.lua, besieged.lua): char_unlocks.runic_portal bit (portal number)
RUNIC_PORTALS = ((1, "Azouph Isle"), (2, "Dvucca Isle"), (3, "Mamool Ja Training Grounds"), (4, "Halvung"),
                 (5, "Ilrusi Atoll"), (6, "Nyzul Isle"))

# quests blob: 11 logs x (32 bytes "current" + 32 bytes "completed") (src/common/mmo.h)
QUEST_LOGS = 11
QUEST_LOG_NAMES = ("San d'Oria", "Bastok", "Windurst", "Jeuno", "Other Areas", "Outlands", "Aht Urhgan",
                   "Crystal War", "Abyssea", "Adoulin", "Coalition")
QUEST_LOG_KEYS = ("sandoria", "bastok", "windurst", "jeuno", "otherAreas", "outlands", "ahtUrhgan", "crystalWar",
                  "abyssea", "adoulin", "coalition")
QUEST_LOG_ERA = {6: "TOAU", 7: "WOTG", 8: "ABYSSEA", 9: "SOA", 10: "SOA"}
KEY_TABLES, KEY_TABLE_BITS = 8, 512       # key items: 8 tables x (64 bytes owned + 64 bytes seen)

# ----- races and looks (char_look) -----
RACES = {1: ("Hume", "Male"), 2: ("Hume", "Female"), 3: ("Elvaan", "Male"), 4: ("Elvaan", "Female"),
         5: ("Tarutaru", "Male"), 6: ("Tarutaru", "Female"), 7: ("Mithra", "Female"), 8: ("Galka", "Male")}
FACES = 16                                # 8 faces x 2 hair colours: 0..15
# portrait files in <kit>\assets\faces: <prefix><1-8><a|b>.jpg (as the launcher's launcher_charcards.FACE_FILES)
FACE_FILES = {1: "Hm", 2: "Hf", 3: "Em", 4: "Ef", 5: "Tm", 6: "Tf", 7: "M", 8: "G"}
SIZES = ("Small", "Medium", "Large")

# ----- fame (char_profile) -----
FAME_AREAS = (("sandoria", "San d'Oria", "fame_sandoria"), ("bastok", "Bastok", "fame_bastok"),
              ("windurst", "Windurst", "fame_windurst"), ("norg", "Norg", "fame_norg"))
DEFAULT_FAME_POINTS = (0, 50, 125, 225, 325, 425, 488, 550, 613)   # level 1..9 (scripts/data/fame.lua)

# ----- items and bags -----
GIL_ITEM = 65535
GIL_MAX = 999_999_999
# the delivery box (delivery_box): box 1 is what comes in, box 2 what the character sends. The box shows 8 at a time
# (slots 0-7); the server's own trigger (delivery_box_insert) numbers new incoming rows from 8 up, and they wait there.
DELIVERY_IN, DELIVERY_OUT, DELIVERY_SHOWN = 1, 2, 8
DELIVERY_SENDER = "Moogle"
DELIVERY_MAX_STACKS = 100
# the server reads a delivery box slot as one byte: a row numbered past this can't be moved up or taken out
DELIVERY_SLOT_MAX = 255
# container id -> (label, char_storage column). Only bags of the era; the Mog House "storage" (2) holds furniture only
CONTAINERS = {0: ("Inventory", "inventory"), 1: ("Mog Safe", "safe"), 4: ("Mog Locker", "locker"),
              5: ("Mog Satchel", "satchel"), 6: ("Mog Sack", "sack"), 7: ("Mog Case", "case")}
ITEM_FLAG_LINKSHELL = 0x0100
ITEM_FLAG_EX = 0x4000
ITEM_FLAG_RARE = 0x8000
ITEM_TYPE_CURRENCY = 8
LINKSHELL_ITEMS = frozenset((513, 514, 515))
# equipment slot (char_equip.equipslotid) -> char_look column it shows in, and its empty look
EQUIP_SLOTS = ("main hand", "off hand", "ranged", "ammo", "head", "body", "hands", "legs", "feet", "neck", "waist",
               "left ear", "right ear", "left ring", "right ring", "back")
EQUIP_LOOK = {0: ("main", 0), 1: ("sub", 0), 2: ("ranged", 0), 4: ("head", 0), 5: ("body", 8), 6: ("hands", 8),
              7: ("legs", 8), 8: ("feet", 8)}

# ----- spells -----
SPELL_GROUP_TRUST = 8
# Avatars come from quests and fights, not from levels: "learn all" leaves them out unless asked
QUEST_SPELLS = frozenset(("ifrit", "titan", "leviathan", "garuda", "shiva", "ramuh", "fenrir", "diabolos", "alexander",
                          "odin", "atomos", "cait_sith", "siren"))

# ----- skills (char_skills: value is the skill x 10, rank as below) -----
# Combat and magic skills: data/enums/skill_type.yaml id -> (skills.yaml key, name). The automaton's (22-24) are below;
# chocobo riding and digging are left out.
SKILLS = ((1, "hand_to_hand", "Hand-to-Hand"), (2, "dagger", "Dagger"), (3, "sword", "Sword"),
          (4, "great_sword", "Great Sword"), (5, "axe", "Axe"), (6, "great_axe", "Great Axe"), (7, "scythe", "Scythe"),
          (8, "polearm", "Polearm"), (9, "katana", "Katana"), (10, "great_katana", "Great Katana"), (11, "club", "Club"),
          (12, "staff", "Staff"), (25, "archery", "Archery"), (26, "marksmanship", "Marksmanship"),
          (27, "throwing", "Throwing"), (28, "guard", "Guard"), (29, "evasion", "Evasion"), (30, "shield", "Shield"),
          (31, "parry", "Parry"), (32, "divine_magic", "Divine Magic"), (33, "healing_magic", "Healing Magic"),
          (34, "enhancing_magic", "Enhancing Magic"), (35, "enfeebling_magic", "Enfeebling Magic"),
          (36, "elemental_magic", "Elemental Magic"), (37, "dark_magic", "Dark Magic"),
          (38, "summoning_magic", "Summoning Magic"), (39, "ninjutsu", "Ninjutsu"), (40, "singing", "Singing"),
          (41, "string_instrument", "String Instrument"), (42, "wind_instrument", "Wind Instrument"),
          (43, "blue_magic", "Blue Magic"), (44, "geomancy", "Geomancy"), (45, "handbell", "Handbell"))
# The automaton's skills, kept on its Puppetmaster (char_skills like the rest). In use they stop at the cap of the frame
# and head it wears at the Puppetmaster's level (puppetutils getSkillCap); a skill-up raises them to that cap, so the
# most one can hold is the best frame and head's (xi.pets.automaton.skillCaps in globals/pets/automaton.lua).
AUTOMATON_SKILLS = ((22, "automaton_melee", "Automaton Melee"), (23, "automaton_ranged", "Automaton Archery"),
                    (24, "automaton_magic", "Automaton Magic"))
PUP = 18
# data/enums/skill_rank.yaml: what char_skills.rank holds for a combat skill (the main job's rank in it)
SKILL_RANKS = ("none", "a_plus", "a", "b_plus", "b", "b_minus", "c_plus", "c", "c_minus", "d", "e", "f", "g")
# Crafts (skill id, name). Synergy (57) came after the level 75 era. A craft's guild rank caps it at (rank + 1) x 10
# (globals/hobbies/crafting/utils.lua); the ranks run Amateur (0) .. Veteran (9), skill 100. The Expert rank (110)
# is a later addition tied to a mini-quest, so the editor stops at Veteran.
CRAFTS = ((48, "Fishing"), (49, "Woodworking"), (50, "Smithing"), (51, "Goldsmithing"), (52, "Clothcraft"),
          (53, "Leathercraft"), (54, "Bonecraft"), (55, "Alchemy"), (56, "Cooking"))
CRAFT_RANKS = ("Amateur", "Recruit", "Initiate", "Novice", "Apprentice", "Journeyman", "Craftsman", "Artisan",
               "Adept", "Veteran", "Expert", "Authority", "Luminary", "Master")
CRAFT_MAX = 100
SPECIALIZED_CRAFTS = range(49, 57)        # the crafts that share specialization points (not fishing)

# ----- 1.1: weapon skills, warps, attachments, points, missions, merits -----
WS_BLOB = 16                              # chars.weaponskills: xi::bitset<128>, bit = wsUnlock id
TELEPOINT_BLOB = 56                       # char_unlocks.homepoints / survivals: uint32 access[4] + int32 menu[10]
ASSAULT_BLOB = 130                        # chars.assault: uint16 current order + bool complete[128] (mmo.h assaultlog_t)
# Assault missions by id (enum/assault.lua: ten an area, then Nyzul Isle) and the names the game shows that a plain
# title case of the enum gets wrong
ASSAULT_AREAS = ((1, "Leujaoam"), (11, "Mamool Ja"), (21, "Lebros"), (31, "Periqia"), (41, "Ilrusi"), (51, "Nyzul Isle"))
ASSAULT_NAMES = {"OPERATION_BLACK_PEARL": "Operation: Black Pearl", "OPERATION_SNAKE_EYES": "Operation: Snake Eyes",
                 "LAMIA_NO_13": "Lamia No. 13", "BELLEROPHONS_BLISS": "Bellerophon's Bliss", "THE_PRICE_IS_RIGHT": "The Price is Right",
                 "BETTER_THAN_ONE": "Better Than One"}
ATTACH_BLOB = 36                          # char_pet.unlocked_attachments: heads, frames, 2 unused, uint32 bits[8]
MISSION_LOGS_TOTAL, MISSION_LOG_SIZE = 15, 70   # chars.missions: per log uint16 current, upper, lower, bool done[64]
MISSION_NONE = 0xFFFF
COP_LOG = 6                                   # Chains of Promathia: done = below the current mission (gamedata.COP_LOG)
NATIONS = ("San d'Oria", "Bastok", "Windurst")
RANK_COLUMNS = ("rank_sandoria", "rank_bastok", "rank_windurst")
# char_points columns of the era: (column, label, era switch, group). 0 .. POINTS_MAX each.
POINTS = (("sandoria_cp", "San d'Oria conquest points", "BASE", "Conquest"),
          ("bastok_cp", "Bastok conquest points", "BASE", "Conquest"),
          ("windurst_cp", "Windurst conquest points", "BASE", "Conquest"),
          ("imperial_standing", "Imperial Standing", "TOAU", "Aht Urhgan"),
          ("leujaoam_assault_point", "Leujaoam assault points", "TOAU", "Aht Urhgan"),
          ("mamool_assault_point", "Mamool Ja assault points", "TOAU", "Aht Urhgan"),
          ("lebros_assault_point", "Lebros assault points", "TOAU", "Aht Urhgan"),
          ("periqia_assault_point", "Periqia assault points", "TOAU", "Aht Urhgan"),
          ("ilrusi_assault_point", "Ilrusi assault points", "TOAU", "Aht Urhgan"),
          ("nyzul_isle_assault_point", "Nyzul Isle assault points", "TOAU", "Aht Urhgan"),
          ("zeni_point", "Zeni", "TOAU", "Aht Urhgan"),
          ("therion_ichor", "Therion Ichor", "TOAU", "Einherjar"),
          ("guild_fishing", "Fishing guild points", "BASE", "Guild points"),
          ("guild_woodworking", "Woodworking guild points", "BASE", "Guild points"),
          ("guild_smithing", "Smithing guild points", "BASE", "Guild points"),
          ("guild_goldsmithing", "Goldsmithing guild points", "BASE", "Guild points"),
          ("guild_weaving", "Clothcraft guild points", "BASE", "Guild points"),
          ("guild_leathercraft", "Leathercraft guild points", "BASE", "Guild points"),
          ("guild_bonecraft", "Bonecraft guild points", "BASE", "Guild points"),
          ("guild_alchemy", "Alchemy guild points", "BASE", "Guild points"),
          ("guild_cooking", "Cooking guild points", "BASE", "Guild points"))
POINTS_MAX = 9_999_999

NAME_RE = re.compile(r"^[A-Z][a-z]{2,14}$")


# ----------------------------------------------------------------- names, in the editor's language (i18n)
# The English names stay as they are; in Japanese each helper gives the game's own name (from the player's client
# through i18n.name, or the fixed lists in i18n).
def job_name(job):
    return i18n.job_name(job, JOB_NAMES[job - 1]) if 1 <= job <= len(JOBS) else str(job)


def job_short(job):
    """WAR / 戦."""
    return i18n.job_short(job, JOBS[job - 1]) if 1 <= job <= len(JOBS) else "-"


def job_word(job):
    """A job named inside a sentence: WAR in English, the full name (戦士) in Japanese."""
    return job_name(job) if i18n.is_ja() else job_short(job)


def container_name(loc):
    en = CONTAINERS[loc][0] if loc in CONTAINERS else "bag"
    return i18n.game(en, i18n.CONTAINERS_JA.get(loc, en))


def nation_name(nation):
    if not 0 <= nation < len(NATIONS):
        return "no nation"
    return i18n.game(NATIONS[nation], i18n.NATIONS_JA[nation])


def quest_log_name(log):
    if not 0 <= log < QUEST_LOGS:
        return str(log)
    return i18n.game(QUEST_LOG_NAMES[log], i18n.QUEST_LOGS_JA[log])


def craft_name(sid):
    en = dict(CRAFTS).get(sid, str(sid))
    return i18n.game(en, i18n.CRAFTS_JA.get(sid, en))


def skill_name(key):
    en = next((n for _i, k, n in SKILLS if k == key), pretty(key))
    return i18n.game(en, i18n.SKILLS_JA.get(key, en))


def point_name(column):
    en = next((p[1] for p in POINTS if p[0] == column), column)
    return i18n.game(en, i18n.POINTS_JA.get(column, en))


def point_group(group):
    return i18n.game(group, i18n.POINT_GROUPS_JA.get(group, group))


def fame_area_name(key):
    en = next((n for k, n, _c in FAME_AREAS if k == key), key)
    return i18n.game(en, i18n.FAME_AREAS_JA.get(key, en))


def race_label(race):
    r = RACES.get(race)
    return i18n.race(*r) if r else str(race)


def size_name(size):
    return i18n.game(SIZES[size], i18n.SIZES_JA[size]) if 0 <= size < len(SIZES) else str(size)


def locker_access_name(access):
    en = LOCKER_ACCESS.get(access, str(access))
    return i18n.game(en, i18n.LOCKER_ACCESS_JA.get(access, en))


def region_name(region):
    """An outpost region by its number (OUTPOST_REGIONS)."""
    return i18n.place(dict(OUTPOST_REGIONS).get(region, str(region)))


def portal_name(portal):
    return i18n.place(dict(RUNIC_PORTALS).get(portal, str(portal)))


def craft_rank_label(rank):
    return i18n.craft_rank(rank, craft_rank_name(rank))


def item_name(item_id, en):
    """An item by its id: en (the world's own name, made readable) or the client's Japanese name."""
    return i18n.name("items", int(item_id), en)


def spell_name(spell_id, en):
    return i18n.name("spells", int(spell_id), en)


def merit_name(key):
    """A merit's name as the game shows it: Max HP, STR, ..."""
    upper = {"hp", "mp", "str", "dex", "vit", "agi", "int", "mnd", "chr", "tp"}
    return " ".join(w.upper() if w.lower() in upper else w for w in pretty(key).split())


def craft_rank_name(rank):
    return CRAFT_RANKS[rank] if 0 <= rank < len(CRAFT_RANKS) else f"rank {rank}"


def merit_category_name(c):
    if c["job"]:
        return f"{JOB_NAMES[c['job'] - 1]} {'I' if c['key'].endswith('_1') else 'II'}"
    return {"hp_mp": "HP and MP", "others": "Others"}.get(c["key"], pretty(c["key"]))


def pretty(name):
    """'scroll_of_cure_ii' -> 'Scroll of Cure II'."""
    words = str(name).replace("_", " ").split()
    small = {"of", "the", "a", "an", "and", "in", "on", "to", "for"}
    out = []
    for i, w in enumerate(words):
        lw = w.lower()
        if re.fullmatch(r"[ivx]+", lw) and len(lw) <= 4:
            out.append(lw.upper())
        elif i and lw in small:
            out.append(lw)
        else:
            out.append(lw[:1].upper() + lw[1:])
    return " ".join(out)


def _read(path):
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as handle:
            return handle.read()
    except OSError:
        return ""


def _setting(text, name, default):
    m = re.search(r"^\s*" + name + r"\s*=\s*(-?\d+)", text, re.M)
    return int(m.group(1)) if m else default


def _enum(text):
    return {m.group(1): int(m.group(2)) for m in re.finditer(r"^\s*([A-Z][A-Z0-9_]*)\s*=\s*(\d+)", text, re.M)}


class Rules:
    """The world's rules, read once from its server folder."""

    def __init__(self, server_dir):
        self.server_dir = server_dir
        main = _read(os.path.join(server_dir, "settings", "main.lua")) or \
            _read(os.path.join(server_dir, "settings", "default", "main.lua"))
        mapset = _read(os.path.join(server_dir, "settings", "map.lua")) or \
            _read(os.path.join(server_dir, "settings", "default", "map.lua"))

        def setting(text, name, default):
            m = re.search(r"^\s*" + name + r"\s*=\s*(-?\d+)", text, re.M)
            return int(m.group(1)) if m else default

        self.max_level = min(99, setting(main, "MAX_LEVEL", 75))
        self.initial_cap = setting(main, "INITIAL_LEVEL_CAP", 50)
        self.advanced_job_level = setting(main, "ADVANCED_JOB_LEVEL", 30)
        self.subjob_quest_level = setting(main, "SUBJOB_QUEST_LEVEL", 18)
        self.subjob_ratio = setting(mapset, "SUBJOB_RATIO", 1)
        self.start_inventory = max(BAG_MIN, min(BAG_MAX, setting(main, "START_INVENTORY", 30)))
        self.unlock_outpost_warps = setting(main, "UNLOCK_OUTPOST_WARPS", 0)
        self.eras = {"BASE": True}
        for era in ("ROTZ", "COP", "TOAU", "WOTG", "ACP", "AMK", "ASA", "ABYSSEA", "SOA", "ROV", "TVR"):
            self.eras[era] = setting(main, "ENABLE_" + era, 1) == 1

        enum_dir = os.path.join(server_dir, "scripts", "enum")
        self.key_items = _enum(_read(os.path.join(enum_dir, "key_item.codegen.lua")))
        self.titles = _enum(_read(os.path.join(enum_dir, "title.codegen.lua")))
        self.key_item_names = {v: k for k, v in self.key_items.items()}
        self.title_names = {v: k for k, v in self.titles.items()}
        self.quests, self.quest_ids = self._quests(os.path.join(server_dir, "scripts", "globals", "quests.lua"))
        self.fame_points = self._fame(os.path.join(server_dir, "scripts", "data", "fame.lua"))
        self.skill_ranks, self.skill_caps = self._skills(server_dir)
        self.automaton_ranks = self._automaton_ranks(os.path.join(server_dir, "scripts", "globals", "pets", "automaton.lua"))
        for key, rank in self.automaton_ranks.items():      # Puppetmaster's, at the best frame and head's rank
            self.skill_ranks[key] = {PUP: rank}
        self._more(server_dir, mapset)
        # map.lua: craft levels (x 10) above the common cap draw on points shared by all crafts
        self.craft_common_cap = setting(mapset, "CRAFT_COMMON_CAP", 700)
        self.craft_specialization_points = setting(mapset, "CRAFT_SPECIALIZATION_POINTS", 400)

    # -- readers --
    @staticmethod
    def _quests(path):
        """{log: [(id, ENUM_NAME, implemented)]} and {(logkey, ENUM_NAME): (log, id)} from globals/quests.lua."""
        text = _read(path)
        log_ids = {"SANDORIA": 0, "BASTOK": 1, "WINDURST": 2, "JEUNO": 3, "OTHER_AREAS": 4, "OUTLANDS": 5,
                   "AHT_URHGAN": 6, "CRYSTAL_WAR": 7, "ABYSSEA": 8, "ADOULIN": 9, "COALITION": 10}
        by_log, ids = {}, {}
        log = None
        for line in text.splitlines():
            head = re.match(r"\s*\[xi\.quest\.area\[xi\.questLog\.([A-Z_]+)\]\]\s*=", line)
            if head:
                log = log_ids.get(head.group(1))
                continue
            if log is None:
                continue
            m = re.match(r"\s*([A-Z][A-Z0-9_]*)\s*=\s*(\d+)\s*,?\s*(--.*)?$", line)
            if m:
                qid = int(m.group(2))
                note = m.group(3) or ""
                by_log.setdefault(log, []).append((qid, m.group(1), "+" in note))
                ids[(QUEST_LOG_KEYS[log], m.group(1))] = (log, qid)
        for log in by_log:
            by_log[log].sort()
        return by_log, ids

    def _more(self, server_dir, mapset):
        """Weapon skill quests, warps, attachments, missions, merits and key item categories (gamedata.py)."""
        from . import gamedata as G
        scripts = os.path.join(server_dir, "scripts")
        kit = os.path.dirname(os.path.normpath(server_dir))
        zone_ids = G.zones(scripts)
        self.ws_quests = [w for w in G.weapon_skill_quests(scripts, self.quest_ids) if self.quest_log_in_era(w[2][0])]
        self.ws_ids = G.weapon_skills(scripts)
        hps = [hp for hp in G.home_points(scripts, zone_ids) if self.eras.get(hp[2], False)]
        self.home_points = [(i, n) for i, n, _era, _zone in hps]
        self.home_point_zones = {i: zone for i, _n, _era, zone in hps}
        sgs = [sg for sg in G.survival_guides(scripts, zone_ids) if self.eras.get(sg[3], False)]
        self.survival_guides = [(s, b, n) for s, b, n, _era, _zone in sgs]
        self.survival_guide_zones = {(s, b): zone for s, b, _n, _era, zone in sgs}
        self.attachments = {i: n for i, (n, later) in G.attachments(kit).items() if not later or self.eras.get("SOA")}
        self.assaults = G.assaults(scripts, ASSAULT_NAMES, ASSAULT_AREAS) if self.eras.get("TOAU") else []
        self.missions = {log: rows for log, rows in G.missions(scripts).items() if self.eras.get(G.MISSION_LOGS[log][2], False)}
        self.mission_logs = {log: G.MISSION_LOGS[log][1] for log in self.missions}
        self.cop_end = G.cop_end(scripts)
        if self.cop_end is None:                 # no end to set: CoP stays out
            self.missions.pop(G.COP_LOG, None)
            self.mission_logs.pop(G.COP_LOG, None)
        cats = G.merits(self._module_files(server_dir, "merits.yaml"))
        self.merit_categories = []
        for c in cats:
            job = c["key"].split("_group_")[0].upper() if "_group_" in c["key"] else None
            if job and (job not in JOBS or not self.job_in_era(JOBS.index(job) + 1)):
                continue
            rows = [m for m in c["merits"] if m["max"] > 0 and (not m["jobs"] or any(
                j.upper() in JOBS and self.job_in_era(JOBS.index(j.upper()) + 1) for j in m["jobs"]))]
            if c["max"] > 0 and rows:
                self.merit_categories.append({**c, "merits": rows, "job": JOBS.index(job) + 1 if job else None})
        self.max_merit_points = min(255, _setting(mapset, "MAX_MERIT_POINTS", 30))   # char_exp.merits: read as one byte
        self.ki_categories = G.key_item_categories(scripts, self.key_items)
        self.ah_names = G.ah_categories(server_dir) or dict(G.AH_FALLBACK)
        text = _read(os.path.join(scripts, "globals", "expeditionary_force.lua"))
        block = re.search(r"local regionKITable\s*=\s*\{(.*?)\}", text, re.S)
        self.ef_insignias = [self.key_items[n] for n in re.findall(r"xi\.keyItem\.([A-Z0-9_]+)", block.group(1))
                             if n in self.key_items] if block else []

    @staticmethod
    def _module_files(server_dir, filename):
        """data/<filename> and the same file in each data folder modules/init.txt loads, in that order."""
        files = [os.path.join(server_dir, "data", filename)]
        modules = os.path.join(server_dir, "modules")
        for line in _read(os.path.join(modules, "init.txt")).splitlines():
            entry = line.split("#", 1)[0].strip().strip("/")
            if not entry:
                continue
            for folder in (entry, entry + "/data") if "/data" not in entry else (entry,):
                path = os.path.join(modules, *folder.split("/"), filename)
                if os.path.isfile(path) and path not in files:
                    files.append(path)
        return files

    @staticmethod
    def _skills(server_dir):
        """Skill ranks per job ({skill key: {job id: rank}}) and caps ({level: {rank: cap}}) from data/skills.yaml,
        with the patches of the modules modules/init.txt loads (the era module's skills.yaml puts back the ranks
        from before the 2014-2015 updates), as the server merges them."""
        ranks, caps = {}, {}
        for path in Rules._module_files(server_dir, "skills.yaml"):
            section = None
            for line in _read(path).splitlines():
                head = re.match(r"^  (ranks|caps):\s*$", line)
                if head:
                    section = head.group(1)
                    continue
                m = re.match(r"^    (\w+):\s*\{(.*)\}", line)
                if not m or section is None:
                    continue
                pairs = dict(re.findall(r"(\w+):\s*(\w+)", m.group(2)))
                if section == "ranks":
                    row = ranks.setdefault(m.group(1), {})
                    for job, rank in pairs.items():
                        if job.upper() in JOBS and rank in SKILL_RANKS:
                            row[JOBS.index(job.upper()) + 1] = rank
                elif m.group(1).isdigit():
                    caps.setdefault(int(m.group(1)), {}).update({r: int(v) for r, v in pairs.items() if v.isdigit()})
        return ranks, caps

    @staticmethod
    def _automaton_ranks(path):
        """{automaton skill key: best rank name}: the best frame's rank in it, bettered by the best head's bonus, from
        xi.pets.automaton.skillCaps (frames: {skill = xi.skillRank.X}, heads: {skill = -n})."""
        text = _read(path)
        m = re.search(r"xi\.pets\.automaton\.skillCaps\s*=\s*\{(.*?)\n\}", text, re.S)
        if not m:
            return {}
        body = m.group(1)
        heads_at = body.find("heads")
        frames, heads = (body[:heads_at], body[heads_at:]) if heads_at >= 0 else (body, "")
        best = {}
        for _sid, key, _name in AUTOMATON_SKILLS:
            ranks = [SKILL_RANKS.index(r.lower()) for r in
                     re.findall(r"xi\.skill\.%s\s*\]\s*=\s*xi\.skillRank\.([A-Z_]+)" % key.upper(), frames)
                     if r.lower() in SKILL_RANKS]
            if not ranks:
                continue
            bonus = min([int(b) for b in re.findall(r"xi\.skill\.%s\s*\]\s*=\s*(-?\d+)" % key.upper(), heads)] + [0])
            best[key] = SKILL_RANKS[max(1, min(ranks) + min(bonus, 0))]
        return best

    @staticmethod
    def _fame(path):
        text = _read(path)
        m = re.search(r"rankPoints\s*=\s*\{(.*?)\}", text, re.S)
        if m:
            pts = [int(v) for _k, v in re.findall(r"\[(\d+)\]\s*=\s*(\d+)", m.group(1))]
            if len(pts) >= 9:
                return tuple(pts[:9])
        return DEFAULT_FAME_POINTS

    # -- names, in the editor's language --
    def quest_name(self, log, qid):
        """A quest's name: the server's enum made readable, or the game's Japanese name."""
        en = next((pretty(n) for i, n, _impl in self.quests.get(log, []) if i == qid), f"quest {log}/{qid}")
        return i18n.name("quests", qid, en, sub=log)

    def key_item_name(self, kid):
        return i18n.name("key_items", kid, pretty(self.key_item_names.get(kid, str(kid))))

    def title_name(self, tid):
        return i18n.name("titles", tid, pretty(self.title_names.get(tid, str(tid))))

    def ws_name(self, enum_name):
        """A weapon skill by its enum name (STEEL_CYCLONE)."""
        return i18n.name("actions", self.ws_ids.get(enum_name, -1), pretty(enum_name))

    def home_point_name(self, index):
        """'Southern San d'Oria #1' / '南サンドリア #1'."""
        en = dict(self.home_points).get(index, str(index))
        zone = self.home_point_zones.get(index)
        if not i18n.is_ja() or zone is None:
            return en
        place = i18n.name("zones", zone, None)
        return f"{place} #{en.rsplit('#', 1)[1]}" if place and "#" in en else (place or en)

    def survival_guide_name(self, guide_set, bit):
        en = next((n for s, b, n in self.survival_guides if (s, b) == (guide_set, bit)), f"{guide_set}:{bit}")
        zone = self.survival_guide_zones.get((guide_set, bit))
        return i18n.name("zones", zone, en) if zone is not None else en

    def mission_log_name(self, log):
        en = self.mission_logs.get(log, str(log))
        return i18n.game(en, i18n.MISSION_LOGS_JA.get(log, en))

    def mission_name(self, log, mission):
        """mission: one of self.missions[log] (its English name comes from the script's file name)."""
        return i18n.name("missions", mission["id"], mission["name"], sub=log)

    def attachment_name(self, item_id):
        return item_name(item_id, pretty(self.attachments.get(item_id, str(item_id))))

    @staticmethod
    def merit_label(merit):
        """A merit (one of a category's "merits") by its id: Max HP / 最大HP."""
        return i18n.name("merits", merit["id"], merit_name(merit["key"]))

    @staticmethod
    def merit_category_label(category):
        """HP/MP, ステータス... from the client (entry id // 32); a job's groups as "戦士 I" / "戦士 II"."""
        if category["job"]:
            return f"{job_name(category['job'])} {'I' if category['key'].endswith('_1') else 'II'}"
        return i18n.name("merits", category["id"] // 32, merit_category_name(category))

    def ki_category_name(self, en):
        return i18n.game(en, i18n.KI_CATEGORIES_JA.get(en, en))

    # -- questions --
    def job_in_era(self, job):
        era = JOB_ERA.get(job)
        return 1 <= job <= len(JOBS) and (era is None or self.eras.get(era, False))

    def era_jobs(self):
        return [j for j in range(1, len(JOBS) + 1) if self.job_in_era(j)]

    def quest_log_in_era(self, log):
        era = QUEST_LOG_ERA.get(log)
        return 0 <= log < QUEST_LOGS and (era is None or self.eras.get(era, False))

    def quest(self, logkey, name):
        """(log, id) of a quest by its enum name, or None if this server doesn't have it."""
        return self.quest_ids.get((logkey, name))

    def genkai_steps(self):
        return [s for s in GENKAI_STEPS if self.initial_cap <= s <= self.max_level] or [self.max_level]

    def genkai_for(self, level):
        """The smallest level cap that allows a level."""
        return next((s for s in self.genkai_steps() if s >= level), self.max_level)

    def spell_rows(self):
        """The spells of the server's data files (gamedata.spells), or [] on a server that still keeps them in the
        database's spell_list table."""
        from . import gamedata as G
        return G.spells(self._module_files(self.server_dir, "spells.yaml"), JOBS)

    def spell_in_era(self, content_tag):
        return not content_tag or self.eras.get(str(content_tag).upper(), False)

    def jeuno_fame_level(self, fame):
        """Jeuno's fame level follows the three nations' (as state() shows it)."""
        return self.fame_level((fame["fame_sandoria"] + fame["fame_bastok"] + fame["fame_windurst"]) // 2)

    def fame_level(self, points):
        level = 1
        for i, threshold in enumerate(self.fame_points, start=1):
            if points >= threshold:
                level = i
        return level

    def era_skills(self):
        """(id, key, name) of the combat and magic skills some job of the era has."""
        return sorted(s for s in SKILLS + AUTOMATON_SKILLS if any(self.job_in_era(j) for j in self.skill_ranks.get(s[1], {})))

    def skill_rank(self, key, job):
        return self.skill_ranks.get(key, {}).get(job)

    def skill_cap(self, key, job, level):
        """The most a job at a level can have in a skill (0 if the job doesn't have it)."""
        rank = self.skill_rank(key, job)
        if not rank or level < 1 or not self.job_in_era(job):
            return 0
        return self.skill_caps.get(min(level, max(self.skill_caps) if self.skill_caps else level), {}).get(rank, 0)

    def sub_level(self, main_level, sub_job_level):
        """The level the support job works at (map.lua SUBJOB_RATIO)."""
        ratio = self.subjob_ratio
        if ratio == 0:
            cap = 0
        elif ratio == 2:
            cap = main_level * 2 // 3
        elif ratio == 3:
            cap = main_level
        else:
            cap = main_level // 2
        return max(1, min(sub_job_level, cap)) if sub_job_level else 0
