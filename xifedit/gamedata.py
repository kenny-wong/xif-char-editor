"""More of the world's rules, read from its server scripts and data files (all read-only).

Weapon skill quests, Home Points, Survival Guides, automaton attachments, missions and their rewards, merits and the
key item categories. Each reader returns plain data; rules.Rules calls them once.
"""
import ast
import os
import re


def _read(path):
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as handle:
            return handle.read()
    except OSError:
        return ""


def _lua_files(folder):
    for root, _dirs, files in os.walk(folder):
        for name in files:
            if name.endswith(".lua"):
                yield os.path.join(root, name)


def enum_block(text, name):
    """NAME = number pairs inside `<name> = { ... }` (first match)."""
    m = re.search(re.escape(name) + r"\s*=\s*\{(.*?)\n\}", text, re.S)
    return {k: int(v) for k, v in re.findall(r"^\s*([A-Z][A-Z0-9_]*)\s*=\s*(\d+)", m.group(1), re.M)} if m else {}


# ----------------------------------------------------------------- zones and their era
def zones(scripts):
    """{ZONE_NAME: id} from enum/zone.codegen.lua."""
    return enum_block(_read(os.path.join(scripts, "enum", "zone.codegen.lua")), "xi.zone")


def zone_era(name, zone_id):
    """The era switch a zone belongs to (enough for Home Points and Survival Guides)."""
    if name.endswith("_S"):
        return "WOTG"
    if name.startswith("ABYSSEA_"):
        return "ABYSSEA"
    if zone_id >= 256:
        return "SOA"
    return "BASE"


def pretty_zone(name):
    words = name.replace("_S", " [S]") if name.endswith("_S") else name
    out = []
    for w in words.split("_"):
        lw = w.lower()
        out.append(lw if lw in ("of", "the", "to") and out else lw[:1].upper() + lw[1:])
    return " ".join(out).replace("San Doria", "San d'Oria").replace("Delkfutts", "Delkfutt's").replace("Ifrits", "Ifrit's")


# ----------------------------------------------------------------- weapon skills
def weapon_skills(scripts):
    """{WS_NAME: weapon skill id} from enum/weaponskill.codegen.lua (the id the client's names go by)."""
    return enum_block(_read(os.path.join(scripts, "enum", "weaponskill.codegen.lua")), "xi.weaponskill")


def weapon_skill_quests(scripts, quest_ids):
    """[(ws unlock id, WS_NAME, (log, quest id))] for every quest whose script teaches a weapon skill by name
    (player:addLearnedWeaponskill(xi.wsUnlock.X)). The Mythic ones go through a shared helper: they came with
    Wings of the Goddess and are left out."""
    ws = enum_block(_read(os.path.join(scripts, "enum", "ws_unlock.codegen.lua")), "xi.wsUnlock")
    out = []
    for path in _lua_files(os.path.join(scripts, "quests")):
        text = _read(path)
        learned = re.findall(r"addLearnedWeaponskill\(xi\.wsUnlock\.([A-Z_]+)\)", text)
        quest = re.search(r"Quest:new\(xi\.questLog\.[A-Z_]+,\s*xi\.quest\.id\.(\w+)\.([A-Z0-9_]+)\)", text)
        if not learned or not quest or learned[0] not in ws:
            continue
        where = quest_ids.get((quest.group(1), quest.group(2)))
        if where:
            out.append((ws[learned[0]], learned[0], where))
    return sorted(out)


# ----------------------------------------------------------------- warps
def home_points(scripts, zone_ids):
    """[(index, name, zone era, zone id)] from globals/homepoint.lua."""
    out = []
    for m in re.finditer(r"^\s*\[\s*(\d+)\]\s*=\s*\{.*?xi\.zone\.([A-Z0-9_]+)\s*\}\s*\}\s*,\s*--\s*([^(\n]+)",
                         _read(os.path.join(scripts, "globals", "homepoint.lua")), re.M):
        zone = m.group(2)
        out.append((int(m.group(1)), m.group(3).strip(), zone_era(zone, zone_ids.get(zone, 0)), zone_ids.get(zone)))
    return sorted(out)


def survival_guides(scripts, zone_ids):
    """[(set, bit, name, zone era, zone id)] from globals/teleports/survival_guide_map.lua (hasTeleport(SURVIVAL, bit, set):
    bit = groupIndex - 1, set = group - 1)."""
    out = []
    text = _read(os.path.join(scripts, "globals", "teleports", "survival_guide_map.lua"))
    for block in re.findall(r"\[\d+\]\s*=\s*\{(.*?)\}", text, re.S):
        zone = re.search(r"zoneId\s*=\s*xi\.zone\.([A-Z0-9_]+)", block)
        group = re.search(r"\bgroup\s*=\s*(\d+)", block)
        index = re.search(r"\bgroupIndex\s*=\s*(\d+)", block)
        if zone and group and index:
            name = zone.group(1)
            out.append((int(group.group(1)) - 1, int(index.group(1)) - 1, pretty_zone(name),
                        zone_era(name, zone_ids.get(name, 0)), zone_ids.get(name)))
    return sorted(set(out))


# ----------------------------------------------------------------- assaults
def assaults(scripts, names=None, areas=()):
    """[(mission id, name, area)] from enum/assault.lua (xi.assault.mission). The id is its flag in chars.assault."""
    from .rules import pretty
    out = []
    for key, mid in enum_block(_read(os.path.join(scripts, "enum", "assault.lua")), "xi.assault.mission").items():
        if 0 < mid < 128:
            area = next((n for first, n in reversed(areas) if mid >= first), "")
            out.append((mid, (names or {}).get(key) or pretty(key), area))
    return sorted(out)


# ----------------------------------------------------------------- automaton attachments
def attachments(kit):
    """{item id: (name, came after the era)} from the launcher's own table (launcher_puppet.ATTACH). The bit an
    attachment takes in char_pet.unlocked_attachments is its id & 0xFF."""
    text = _read(os.path.join(kit, "launcher_puppet.py"))
    m = re.search(r"^ATTACH = (\{.*?^\})", text, re.S | re.M)
    if not m:
        return {}
    try:
        table = ast.literal_eval(m.group(1))
    except (ValueError, SyntaxError):
        return {}
    return {int(k): (str(v[0]), bool(v[3])) for k, v in table.items()}


# ----------------------------------------------------------------- missions
MISSION_LOGS = {0: ("sandoria", "San d'Oria", "BASE"), 1: ("bastok", "Bastok", "BASE"), 2: ("windurst", "Windurst", "BASE"),
                3: ("zilart", "Rise of the Zilart", "ROTZ"), 4: ("toau", "Treasures of Aht Urhgan", "TOAU"),
                6: ("cop", "Chains of Promathia", "COP")}
MISSION_FOLDERS = {"sandoria": 0, "bastok": 1, "windurst": 2, "rotz": 3, "toau": 4, "cop": 6}
COP_LOG = 6
# Chains of Promathia keeps no finished flag per mission: the server counts every mission below the current one as
# done (hasCompletedMission), so a jump only moves the current mission. 1-0 Ancient Flames Beckon has no script of its
# own (1-1's starts it); the story ends on The Last Verse.
COP_FIRST = ("ANCIENT_FLAMES_BECKON", "Ancient Flames Beckon", "1-0")
COP_END = "THE_LAST_VERSE"


_KI_NAME = re.compile(r"xi\.(?:keyItem|ki)\.([A-Za-z0-9_]+)")


def _braced(text, start):
    """The {...} block that starts at text[start] (Lua's %b{})."""
    depth = 0
    for i in range(start, len(text)):
        if text[i] == "{":
            depth += 1
        elif text[i] == "}":
            depth -= 1
            if depth == 0:
                return text[start:i + 1]
    return text[start:]


def mission_key_items(src):
    """(given, taken): the key item names a mission script hands out and takes back, read the way the world's own
    !skipmissions reads them (scripts/commands/skipmissions.lua, keyItemsIn)."""
    given, taken = [], []
    for m in re.finditer(r"giveKeyItem\(\s*[A-Za-z0-9_]+\s*,\s*(?=\{)", src):
        given += _KI_NAME.findall(_braced(src, m.end()))
    given += re.findall(r"giveKeyItem\(\s*[A-Za-z0-9_]+\s*,\s*xi\.(?:keyItem|ki)\.([A-Za-z0-9_]+)", src)
    for chunk in re.findall(r"addKeyItem\(([^)]*)\)", src):
        given += _KI_NAME.findall(chunk)
    for chunk in re.findall(r"keyItem\s*=\s*([^\n]*)", src):
        given += _KI_NAME.findall(chunk)
    for chunk in re.findall(r"delKeyItem\(([^)]*)\)", src):
        taken += _KI_NAME.findall(chunk)
    return list(dict.fromkeys(given)), list(dict.fromkeys(taken))


def missions(scripts):
    """{log: [{"id", "name", "number" (as the log shows it), "rank", "title", "gives", "takes"}]} in the order they
    are played, from scripts/missions/<area>/*.lua (Mission:new and its reward block; gives / takes: the key items the
    script hands out and takes back). Chains of Promathia: see COP_LOG."""
    ids = {}
    text = _read(os.path.join(scripts, "globals", "missions.lua"))
    for log, (area, _name, _era) in MISSION_LOGS.items():
        key = {0: "SANDORIA", 1: "BASTOK", 2: "WINDURST", 3: "ZILART", 4: "TOAU", 6: "COP"}[log]
        m = re.search(r"\[xi\.mission\.area\[xi\.mission\.log_id\." + key + r"\]\]\s*=\s*\{(.*?)\n    \}", text, re.S)
        ids[area] = {k: int(v) for k, v in re.findall(r"^\s*([A-Z][A-Z0-9_]*)\s*=\s*(\d+)", m.group(1), re.M)} if m else {}
    out = {log: [] for log in MISSION_LOGS}
    for folder, log in MISSION_FOLDERS.items():
        area = MISSION_LOGS[log][0]
        for name in sorted(os.listdir(os.path.join(scripts, "missions", folder)) if os.path.isdir(os.path.join(scripts, "missions", folder)) else []):
            if not name.endswith(".lua"):
                continue
            src = _read(os.path.join(scripts, "missions", folder, name))
            m = re.search(r"Mission:new\(xi\.mission\.log_id\.[A-Z]+,\s*xi\.mission\.id\.(\w+)\.([A-Z0-9_]+)\)", src)
            if not m or m.group(1) != area or m.group(2) not in ids[area]:
                continue
            reward = re.search(r"mission\.reward\s*=\s*\{(.*?)\n\}", src, re.S)
            body = reward.group(1) if reward else ""
            rank = re.search(r"\brank\s*=\s*(\d+)", body) or re.search(r"player:setRank\((\d+)\)", src)
            title = re.search(r"\btitle\s*=\s*xi\.title\.([A-Z0-9_]+)", body)
            gives, takes = mission_key_items(src)
            number = re.match(r"(\d+(?:_\d+)*)_", name)
            num = number.group(1).replace("_", "-") if number else ""
            if log in (3, 4):
                num = str(int(num.split("-")[0])) if num else ""
            pretty = re.sub(r"^\d+(_\d+)*_", "", name[:-4]).replace("_", " ")
            out[log].append({"id": ids[area][m.group(2)], "enum": m.group(2), "name": pretty, "number": num,
                             "rank": int(rank.group(1)) if rank else None, "title": title.group(1) if title else None,
                             "gives": gives, "takes": takes})
    first, name, number = COP_FIRST
    if out.get(COP_LOG) and first in ids["cop"]:
        out[COP_LOG].append({"id": ids["cop"][first], "enum": first, "name": name, "number": number, "rank": None,
                             "title": None, "gives": [], "takes": []})
    for log in out:
        out[log].sort(key=lambda x: (x["id"]))
    return out


def cop_end(scripts):
    """The id of The Last Verse, the current mission once the story is done (None if the world has no such id)."""
    text = _read(os.path.join(scripts, "globals", "missions.lua"))
    m = re.search(r"\[xi\.mission\.area\[xi\.mission\.log_id\.COP\]\]\s*=\s*\{(.*?)\n    \}", text, re.S)
    found = m and re.search(r"^\s*%s\s*=\s*(\d+)" % COP_END, m.group(1), re.M)
    return int(found.group(1)) if found else None


# ----------------------------------------------------------------- merits (a small YAML reader for merits.yaml)
def _flow_items(inner):
    """The comma-separated parts of a flow list or mapping, keeping nested [..] and {..} whole."""
    parts, depth, start = [], 0, 0
    for i, ch in enumerate(inner):
        if ch in "[{":
            depth += 1
        elif ch in "]}":
            depth -= 1
        elif ch == "," and depth == 0:
            parts.append(inner[start:i])
            start = i + 1
    parts.append(inner[start:])
    return [p for p in parts if p.strip()]


def _yaml_value(v):
    v = v.strip()
    if v.startswith("[") and v.endswith("]"):
        return [_yaml_value(x) for x in _flow_items(v[1:-1])]
    if v.startswith("{") and v.endswith("}"):          # {whm: 1, rdm: 3}, as spells.yaml writes a spell's jobs
        out = {}
        for item in _flow_items(v[1:-1]):
            key, _, val = item.partition(":")
            out[key.strip()] = _yaml_value(val)
        return out
    if v in ("null", "~"):
        return None
    if re.fullmatch(r"0x[0-9A-Fa-f]+", v):
        return int(v, 16)
    if re.fullmatch(r"-?\d+", v):
        return int(v)
    if v in ("true", "false"):
        return v == "true"
    return v.strip("'\"")


def yaml_tree(text):
    """Block mappings with scalar or [flow, list] values, as merits.yaml writes them ('- ' list items are skipped)."""
    root = {}
    stack = [(-1, root)]
    for raw in text.splitlines():
        line = raw.split(" #", 1)[0].rstrip() if not raw.lstrip().startswith("#") else ""
        if not line.strip() or line.lstrip().startswith("- "):
            continue
        indent = len(line) - len(line.lstrip())
        m = re.match(r"^\s*([\w.]+):\s*(.*)$", line)
        if not m:
            continue
        while stack and stack[-1][0] >= indent:
            stack.pop()
        parent = stack[-1][1]
        if m.group(2) == "":
            node = parent.setdefault(m.group(1), {})
            if isinstance(node, dict):
                stack.append((indent, node))
        else:
            parent[m.group(1)] = _yaml_value(m.group(2))
    return root


def deep_merge(base, patch):
    for k, v in patch.items():
        if v is None:                                    # a module's "pld: null" takes the key out
            base.pop(k, None)
        elif isinstance(v, dict) and isinstance(base.get(k), dict):
            deep_merge(base[k], v)
        else:
            base[k] = v
    return base


def merits(paths):
    """{"categories": [{"key", "id", "max", "jobs", "merits": [{"key", "id", "max", "jobs"}]}], "costs": {...}} from
    data/merits.yaml with the modules' patches merged over it. A merit's own limit is the length of its cost list
    unless it sets max_upgrades; 0 means the era doesn't have it."""
    tree = {}
    for path in paths:
        deep_merge(tree, yaml_tree(_read(path)))
    m = tree.get("merits", {})
    costs = m.get("upgrade_costs", {})
    cats = []
    for ckey, c in (m.get("categories") or {}).items():
        if not isinstance(c, dict) or "id" not in c:
            continue
        rows = []
        for mkey, info in (c.get("merits") or {}).items():
            if not isinstance(info, dict) or "id" not in info:
                continue
            cost = costs.get(info.get("upgrade_cost"), [])
            limit = info.get("max_upgrades", len(cost) if isinstance(cost, list) else 0)
            rows.append({"key": mkey, "id": int(info["id"]), "max": int(limit), "jobs": info.get("jobs") or c.get("jobs") or [],
                         "cost": cost if isinstance(cost, list) else []})
        cats.append({"key": ckey, "id": int(c["id"]), "max": int(c.get("max_upgrades", 0)), "jobs": c.get("jobs") or [],
                     "merits": rows})
    return cats


# ----------------------------------------------------------------- spells
SPELL_GROUPS = {"song": 1, "black": 2, "blue": 3, "ninjutsu": 4, "summoning": 5, "white": 6, "geomancy": 7, "trust": 8}


def spells(paths, jobs):
    """[(id, name, {job id: level}, content tag or None, group id)] from data/spells.yaml with the modules' patches merged
    over it (an era module puts back the levels from before an update). jobs: the job names in id order ("WAR", ...).
    A spell is "  name:" with a field a line below it, or "  name: {field: value, ...}" in a patch."""
    job_ids = {name.lower(): i + 1 for i, name in enumerate(jobs)}
    found = {}
    for path in paths:
        cur = inside = None
        for raw in _read(path).splitlines():
            line = "" if raw.lstrip().startswith("#") else raw.split(" #", 1)[0].rstrip()
            if not line:
                continue
            if not line.startswith(" "):
                inside, cur = line == "spells:", None
                continue
            m = re.match(r"^  (\w+):\s*(.*)$", line) if inside else None
            if m:
                cur = found.setdefault(m.group(1), {"id": None, "levels": {}, "tag": None, "group": 0})
                line = m.group(2)
            if cur is not None and re.match(r"^\s+id:\s*\d+\s*#\s*Capture needed", raw):
                cur["uncaptured"] = True     # (upstream 84ba1de) commented out of the old spell_list.sql
            if cur is None:
                continue
            block = re.search(r"\bjobs:\s*\{(.*?)\}", line)
            for job, level in re.findall(r"(\w+):\s*(\w+)", block.group(1)) if block else ():
                if job in job_ids and level.isdigit() and int(level):
                    cur["levels"][job_ids[job]] = int(level)
                elif job in job_ids:
                    cur["levels"].pop(job_ids[job], None)       # 0 or null: not learned
            for key, value in re.findall(r"(?:^\s*|[{,]\s*)(id|group|content):\s*(\w+)", line):
                if key == "id":
                    cur["id"] = int(value)
                elif key == "group":
                    cur["group"] = SPELL_GROUPS.get(value, 0)
                else:
                    cur["tag"] = None if value in ("null", "none") else value.upper()
    return [(s["id"], name, s["levels"], s["tag"], s["group"]) for name, s in found.items()
            if s["id"] is not None and not s.get("uncaptured")]


# ----------------------------------------------------------------- key item categories
KI_PATTERNS = (
    ("Maps", r"^MAP_OF_"),
    ("Claim slips", r"_CLAIM_SLIP$"),
    ("Job gestures", r"^JOB_GESTURE_"),
    ("Conquest and Expeditionary Force", r"(_EF_INSIGNIA|_SUPPLIES|_INSIGNIA)$"),
    ("Passes, permits and licenses", r"(_PASS|_PERMIT|_LICENSE|_CERTIFICATE|_CARD)$"),
    ("Abyssea", r"(ABYSSITE|_ATMA|^ATMA_|ABYSSEA)"),
)
FOLDER_CATEGORY = (
    ("missions/sandoria", "Missions: San d'Oria", "BASE"), ("missions/bastok", "Missions: Bastok", "BASE"),
    ("missions/windurst", "Missions: Windurst", "BASE"), ("missions/rotz", "Missions: Rise of the Zilart", "ROTZ"),
    ("missions/cop", "Missions: Chains of Promathia", "COP"), ("missions/toau", "Missions: Treasures of Aht Urhgan", "TOAU"),
    ("missions/wotg", "Missions: Wings of the Goddess", "WOTG"), ("missions/acp", "Missions: A Crystalline Prophecy", "ACP"),
    ("missions/amk", "Missions: A Moogle Kupo d'Etat", "AMK"), ("missions/asa", "Missions: A Shantotto Ascension", "ASA"),
    ("missions/soa", "Missions: Seekers of Adoulin", "SOA"), ("missions/rov", "Missions: Rhapsodies of Vana'diel", "ROV"),
    ("quests/sandoria", "Quests: San d'Oria", "BASE"), ("quests/bastok", "Quests: Bastok", "BASE"),
    ("quests/windurst", "Quests: Windurst", "BASE"), ("quests/jeuno", "Quests: Jeuno", "BASE"),
    ("quests/otherAreas", "Quests: Other areas", "BASE"), ("quests/outlands", "Quests: Outlands", "BASE"),
    ("quests/ahtUrhgan", "Quests: Aht Urhgan", "TOAU"), ("quests/crystalWar", "Quests: Crystal War", "WOTG"),
    ("quests/abyssea", "Quests: Abyssea", "ABYSSEA"), ("quests/adoulin", "Quests: Adoulin", "SOA"),
    ("quests/coalition", "Quests: Coalition", "SOA"),
)


def key_item_categories(scripts, names):
    """{key item id: (category, era switch or None)} for the Key Items tab. A name pattern first (maps, claim slips,
    gestures...), else the first mission or quest folder whose scripts use the key item, else 'Other'. The era is the
    expansion of the folders using it (None: not used by any script, or only by shared ones)."""
    used = {}
    pat = re.compile(r"xi\.keyItem\.([A-Z0-9_]+)")
    for prefix, label, era in FOLDER_CATEGORY:
        folder = os.path.join(scripts, *prefix.split("/"))
        if not os.path.isdir(folder):
            continue
        for path in _lua_files(folder):
            for name in set(pat.findall(_read(path))):
                used.setdefault(name, (label, era))
    # NPCs and events of a zone (zones/<Zone_Name>/...): the zone's era
    zone_ids = zones(scripts)
    by_key = {re.sub(r"[^a-z0-9]", "", z.lower()): z for z in zone_ids}
    zdir = os.path.join(scripts, "zones")
    for zname in sorted(os.listdir(zdir)) if os.path.isdir(zdir) else []:
        zone = by_key.get(re.sub(r"[^a-z0-9]", "", zname.lower()))
        era = zone_era(zone, zone_ids[zone]) if zone else None
        for path in _lua_files(os.path.join(zdir, zname)):
            for name in set(pat.findall(_read(path))):
                used.setdefault(name, ("Other quests and events", era))
    out = {}
    for name, kid in names.items():
        cat = next((label for label, rx in KI_PATTERNS if re.search(rx, name)), None)
        where = used.get(name)
        era = where[1] if where else None
        if cat == "Abyssea":
            era = "ABYSSEA"
        if era is None:
            # not tied to an expansion by the scripts: key item ids follow release order (Wings of the Goddess
            # starts near 910, Abyssea near 1284)
            era = "BASE" if kid < 910 else "WOTG" if kid < 1284 else "ABYSSEA"
        out[kid] = (cat or (where[0] if where else "Other"), era)
    return out


# The auction house's menus, by their number in item_basic.aH (used when the world's item list can't be read)
AH_FALLBACK = {
    1: "Weapons->H2H", 2: "Weapons->Dagger", 3: "Weapons->Sword", 4: "Weapons->Greatsword", 5: "Weapons->Axe",
    6: "Weapons->Greataxe", 7: "Weapons->Scythe", 8: "Weapons->Polearm", 9: "Weapons->Katana", 10: "Weapons->Greatkatana",
    11: "Weapons->Club", 12: "Weapons->Staff", 13: "Weapons->Bow", 14: "Weapons->Instruments",
    15: "Weapons->Ammo&Misc->Ammunition", 16: "Armor->Shield", 17: "Armor->Head", 18: "Armor->Body", 19: "Armor->Hands",
    20: "Armor->Legs", 21: "Armor->Feet", 22: "Armor->Neck", 23: "Armor->Waist", 24: "Armor->Earrings",
    25: "Armor->Rings", 26: "Armor->Back", 47: "Weapons->Ammo&Misc->Fishing Gear", 62: "Weapons->Ammo&Misc->Grips",
}


def ah_categories(server_dir):
    """The auction house menus {number: "Weapons->Sword"}, from the named SET lines heading sql/item_basic.sql."""
    out = {}
    for line in _read(os.path.join(server_dir, "sql", "item_basic.sql")).splitlines():
        m = re.match(r"SET @([A-Z0-9_]+)\s*=\s*(\d+);\s*(?:--\s*(.*?))?\s*$", line)
        if not m:
            continue
        if m.group(1) == "GENERAL_TYPE":           # the item types start here: the menus are done
            break
        value, label = int(m.group(2)), (m.group(3) or "").strip()
        if 0 < value < 255 and label and label != "(Unused)":
            out[value] = label
    return out
