"""What an item is for, read from the world's server scripts (read-only): the ??? or NPC it is traded to to call an NM,
the quests and missions that take it, the battlefields it opens, and the other NPCs that take it in a trade.
service.item_info adds the crafts (synthesis, desynthesis, guild points) from the database.

An item counts only where a script's onTrade takes it (or a battlefield's requiredItems lists it), so quest rewards and
items a script only gives out are not counted. The scan is language-free; service.item_uses names things. Each use is
a tuple:
    ("pop", NM name, zone id, NPC file name)       traded there to call that NM
    ("battle", battlefield name, zone id)          it opens that battlefield (an orb, a seal, a chip...)
    ("quest", log, quest id, name, log folder)     a quest takes it (log / id None when the quest list lacks it)
    ("mission", log, mission id, name, label)      a mission takes it (log None outside the editor's mission logs)
    ("trade", NPC file name, zone id)              another NPC takes it in a trade (an old-style quest, an exchange)
A zone id is None when the zone folder has no id; the folder name then stands in (zone_folder).
"""
import os
import re
import threading

from . import gamedata as G

# Lua tokens that matter for finding where a block ends: comments and strings (skipped) and the block keywords
TOKEN = re.compile(r"--\[(=*)\[|--[^\n]*|\[(=*)\[|\"(?:\\.|[^\"\\\n])*\"|'(?:\\.|[^'\\\n])*'"
                   r"|\b(function|if|do|repeat|end|until)\b")
OPENERS = ("function", "if", "do", "repeat")
TRADE = re.compile(r"onTrade\s*=\s*function\b|function\s+[\w.:]*onTrade\s*\(")
ITEM_REF = re.compile(r"xi\.item\.(\w+)")
TRADE_CALL = re.compile(r"(?:tradeHas\w*\(\s*trade\s*,|hasItemQty\s*\()([^)]*)\)")
NUMBER = re.compile(r"(?<![\w.])(\d{3,5})(?![\w.])")
SPAWN = re.compile(r"(?:popFromQM\s*\([^)]*?|SpawnMob\s*\(\s*)ID\.mob\.(\w+)")
BRANCH = re.compile(r"\belseif\b|\belse\b")
KINDS = ("pop", "battle", "quest", "mission", "trade")
NOT_ITEMS = (0, 65535)                      # xi.item.NONE and GIL (a treasure chest's reward, not something it takes)
QUEST_LOG_FOLDERS = {"sandoria": 0, "bastok": 1, "windurst": 2, "jeuno": 3, "otherAreas": 4, "outlands": 5,
                     "ahtUrhgan": 6, "crystalWar": 7, "abyssea": 8, "adoulin": 9, "coalition": 10}


def _read(path):
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as handle:
            return handle.read()
    except OSError:
        return ""


def block_end(src, start):
    """The index just past the `end` that closes the block whose opening keyword (function, if, do, repeat) starts at
    `start`; len(src) when it never closes."""
    depth, i = 0, start
    while True:
        m = TOKEN.search(src, i)
        if not m:
            return len(src)
        i = m.end()
        if m.group(1) is not None or m.group(2) is not None:      # a long comment or string: skip to its close
            eq = m.group(1) if m.group(1) is not None else m.group(2)
            close = src.find("]%s]" % eq, i)
            i = len(src) if close < 0 else close + 2 + len(eq)
            continue
        word = m.group(3)
        if not word:
            continue
        depth += 1 if word in OPENERS else -1
        if depth == 0:
            return i


def trade_bodies(src):
    """The text of every onTrade function in a script (entity.onTrade = function ..., and a quest's per-NPC
    onTrade = function ...)."""
    out = []
    for m in TRADE.finditer(src):
        at = src.find("function", m.start())
        out.append(src[at:block_end(src, at)])
    return out


def items_in(text, enum_ids, known_ids=None):
    """The item ids a piece of script names: xi.item.NAME (through the enum) and plain numbers inside a trade check
    (npcUtil.tradeHas(trade, { 4373, { 1187, 3 } }), trade:hasItemQty(1126, 1)); numbers under 100 are counts."""
    ids = [enum_ids[n] for n in ITEM_REF.findall(text) if n in enum_ids]
    for args in TRADE_CALL.findall(text):
        ids += [int(n) for n in NUMBER.findall(args) if known_ids is None or int(n) in known_ids]
    return [i for i in dict.fromkeys(ids) if i not in NOT_ITEMS]


def header(src):
    """A script's title lines: the comment lines under its first ---- rule ("Charming Trio", "Zilart M2"). A
    "Name: x" line comes first as x; "Area: x" and "!pos" / "!additem" lines are left out."""
    lines, named = [], []
    for line in src.splitlines()[1:6]:
        text = line.strip()
        if not text.startswith("--") or text.strip("-") == "":
            break
        text = text.lstrip("-").strip()
        if text.startswith("Name:"):
            named.append(text[5:].strip())
        elif text and not text.startswith(("Area:", "!")):
            lines.append(text)
    return named + lines


def required_items(src):
    """The requiredItems of a battlefield script (the entry items), as xi.item names."""
    m = re.search(r"requiredItems\s*=\s*\{([^}]*)\}", src)
    return ITEM_REF.findall(m.group(1)) if m else []


def pop_pairs(bodies, enum_ids, known_ids=None):
    """{item id: [mob key]} for the items a ??? takes to call an NM: each if / elseif branch of the trade pairs its items
    with the NMs it spawns (blue pondweed -> Adamantoise, red -> Aspidochelone). Items in a branch that spawns nothing
    are left out (that branch is another kind of trade)."""
    out = {}
    for body in bodies:
        for branch in BRANCH.split(body):
            keys = list(dict.fromkeys(SPAWN.findall(branch)))
            if keys:
                for iid in items_in(branch, enum_ids, known_ids):
                    out.setdefault(iid, [])
                    out[iid] += [k for k in keys if k not in out[iid]]
    return out


def mob_keys(ids_src):
    """{ID.mob key: the monster's name} from a zone's IDs.lua (DEVIATOR = GetFirstID('Deviator'))."""
    return {k: v.replace("_", " ") for k, v in
            re.findall(r"(\w+)\s*=\s*Get(?:FirstID|TableOfIDs)\(\s*'([^']+)'", ids_src)}


def enum_ids(enum_src):
    """xi.item names -> ids, from scripts/enum/item.lua"""
    return {n: int(v) for n, v in re.findall(r"^\s*(\w+)\s*=\s*(\d+)\s*,", enum_src, re.M)}


def zone_lookup(scripts):
    """A function: a zone or battlefield script folder -> its zone id (Promyvion-Vahzl -> 22), None if the zone enum
    lacks it."""
    by_key = {re.sub(r"[^a-z0-9]", "", z.lower()): v for z, v in G.zones(scripts).items()}
    return lambda folder: by_key.get(re.sub(r"[^a-z0-9]", "", folder.lower()))


HELPER_DEF = re.compile(r"(?:^|\n)\s*(?:function\s+(xi\.[\w.]+)\.onTrade\s*\(|(xi\.[\w.]+)\.onTrade\s*=\s*function\b)")
HELPER_CALL = re.compile(r"\b(xi\.[\w.]+)\.onTrade\s*\(")
HELM_CALL = re.compile(r"\bxi\.helm\.onTrade\s*\([^)]*?xi\.helmType\.(\w+)")
HELM_TOOL = re.compile(r"\btool\s*=\s*xi\.item\.(\w+)")


def helper_items(scripts, items, known_ids=None):
    """{"xi.seals": [item id]} for the shared trade handlers in scripts/globals (xi.seals.onTrade, which Shami calls):
    the items the handler's own body checks for, the items the local functions it calls check for, and the items a
    table they look in is keyed by (xi.seals.sealItems: [xi.item.BEASTMENS_SEAL] = ...)."""
    out = {}
    for root, _dirs, files in os.walk(os.path.join(scripts, "globals")):
        for name in files:
            if not name.endswith(".lua"):
                continue
            src = _read(os.path.join(root, name))
            for m in HELPER_DEF.finditer(src):
                at = src.find("function", m.start())
                bodies = [src[at:block_end(src, at)]]
                for fn in set(re.findall(r"\b([A-Za-z_]\w*)\s*\(", bodies[0])):
                    d = re.search(r"\blocal\s+function\s+" + re.escape(fn) + r"\s*\(", src)
                    if d:
                        f_at = src.find("function", d.start())
                        bodies.append(src[f_at:block_end(src, f_at)])
                text = "\n".join(bodies)
                ids = items_in(text, items, known_ids)
                looked_in = re.findall(r"\b([A-Za-z_][\w.]*)\s*\[", text) + \
                    re.findall(r"\bi?pairs\s*\(\s*([A-Za-z_][\w.]*)\s*\)", text)
                for tname in set(looked_in):
                    t = re.search(r"(?:^|\n)\s*(?:local\s+)?" + re.escape(tname) + r"\s*=\s*\{", src)
                    if t:
                        brace = src.find("{", t.start())
                        depth, i = 0, brace
                        while i < len(src):
                            depth += {"{": 1, "}": -1}.get(src[i], 0)
                            if depth == 0:
                                break
                            i += 1
                        ids += [items[n] for n in re.findall(r"\[\s*xi\.item\.(\w+)\s*\]", src[brace:i]) if n in items]
                ids = [i for i in dict.fromkeys(ids) if i not in NOT_ITEMS]
                if ids and (m.group(1) or m.group(2)) != "xi.helm":     # (helm: its tools, by helm_tools)
                    out.setdefault(m.group(1) or m.group(2), []).extend(ids)
    return out


def helm_tools(scripts, items):
    """{helm type (MINING): its tool's item id (Pickaxe)} from globals/hobbies/helm/data.lua."""
    src = _read(os.path.join(scripts, "globals", "hobbies", "helm", "data.lua"))
    out = {}
    for m in re.finditer(r"\[xi\.helmType\.(\w+)\]\s*=\s*\{", src):
        tool = HELM_TOOL.search(src, m.end(), m.end() + 2000)
        if tool and tool.group(1) in items:
            out[m.group(1)] = items[tool.group(1)]
    return out


def _add(uses, item_id, use):
    rows = uses.setdefault(item_id, [])
    if use not in rows:
        rows.append(use)


def scan(server_dir, quest_ids=None, missions=None, known_ids=None):
    """{item id: [use, ...]} for every item the server's scripts take in a trade or as a battlefield's entry item.
    quest_ids: rules.quest_ids ({(log folder, ENUM): (log, id)}); missions: rules.missions ({log: [{id, enum...}]})."""
    scripts = os.path.join(server_dir, "scripts")
    items = enum_ids(_read(os.path.join(scripts, "enum", "item.lua")))
    zone_id = zone_lookup(scripts)
    quest_ids = quest_ids or {}
    mission_ids = {(G.MISSION_LOGS[log][0], m["enum"]): (log, m["id"]) for log, rows in (missions or {}).items()
                   for m in rows if log in G.MISSION_LOGS}
    helpers = helper_items(scripts, items, known_ids)
    tools = helm_tools(scripts, items)
    uses = {}
    zdir = os.path.join(scripts, "zones")
    for folder in sorted(os.listdir(zdir)) if os.path.isdir(zdir) else []:
        zid = zone_id(folder)
        if folder.lower() == "gm_home":       # (the GMs' own area: its Trader takes anything)
            continue
        ndir = os.path.join(zdir, folder, "npcs")
        if not os.path.isdir(ndir):
            continue
        keys = None
        for name in sorted(os.listdir(ndir)):
            if not name.endswith(".lua"):
                continue
            src = _read(os.path.join(ndir, name))
            bodies = trade_bodies(src)
            if not bodies:
                continue
            npc = name[:-4]
            pops = {}
            if SPAWN.search(src):
                if keys is None:
                    keys = mob_keys(_read(os.path.join(zdir, folder, "IDs.lua")))
                pops = pop_pairs(bodies, items, known_ids)
                if not pops:          # spawned from a helper: every item it takes calls every NM it names (as before)
                    named = [k for k in dict.fromkeys(re.findall(r"ID\.mob\.(\w+)", src)) if k in keys]
                    pops = {iid: named for iid in items_in("\n".join(bodies), items, known_ids)} if named else {}
            taken = items_in("\n".join(bodies), items, known_ids)
            for helper in HELPER_CALL.findall("\n".join(bodies)):
                taken += [i for i in helpers.get(helper, []) if i not in taken]
            for helm in HELM_CALL.findall("\n".join(bodies)):
                if helm in tools and tools[helm] not in taken:
                    taken.append(tools[helm])
            for iid in taken:
                called = [keys[k] for k in pops.get(iid, []) if keys and k in keys]
                for nm in called:
                    _add(uses, iid, ("pop", nm, zid if zid is not None else folder, npc))
                if not called:
                    _add(uses, iid, ("trade", npc, zid if zid is not None else folder))
    for kind in ("quests", "missions"):
        base = os.path.join(scripts, kind)
        for root, _dirs, files in os.walk(base):
            for name in sorted(files):
                if not name.endswith(".lua"):
                    continue
                src = _read(os.path.join(root, name))
                bodies = trade_bodies(src)
                if not bodies:
                    continue
                head = header(src)
                fallback = re.sub(r"^\d+(_\d+)*_", "", name[:-4]).replace("_", " ")
                folder = os.path.relpath(root, base).split(os.sep)[0]
                if kind == "quests":
                    m = re.search(r"Quest:new\(\s*xi\.questLog\.\w+\s*,\s*xi\.quest\.id\.(\w+)\.(\w+)", src)
                    log, qid = quest_ids.get((m.group(1), m.group(2)), (None, None)) if m else (None, None)
                    use = ("quest", log, qid, head[0] if head else fallback, folder)
                else:
                    m = re.search(r"Mission:new\(\s*xi\.mission\.log_id\.\w+\s*,\s*xi\.mission\.id\.(\w+)\.(\w+)", src)
                    log, mid = mission_ids.get((m.group(1), m.group(2)), (None, None)) if m else (None, None)
                    use = ("mission", log, mid, head[0] if head else fallback,
                           head[1] if len(head) > 1 else folder.upper())
                for iid in items_in("\n".join(bodies), items, known_ids):
                    _add(uses, iid, use)
    bdir = os.path.join(scripts, "battlefields")
    for folder in sorted(os.listdir(bdir)) if os.path.isdir(bdir) else []:
        sub = os.path.join(bdir, folder)
        for name in sorted(os.listdir(sub)) if os.path.isdir(sub) else []:
            if not name.endswith(".lua"):
                continue
            src = _read(os.path.join(sub, name))
            head = header(src)
            zid = zone_id(folder)
            for n in required_items(src):
                if n in items:
                    _add(uses, items[n], ("battle", head[0] if head else name[:-4].replace("_", " "),
                                          zid if zid is not None else folder))
    for rows in uses.values():     # pops first, then battlefields, quests, missions, other trades
        rows.sort(key=lambda u: KINDS.index(u[0]))
    return uses


class ItemUses:
    """The scan, made once on first use (a few seconds) and kept; warm() starts it in the background."""

    def __init__(self, server_dir, rules=None):
        self.server_dir = server_dir
        self.rules = rules
        self._uses = None
        self._lock = threading.Lock()

    def warm(self):
        threading.Thread(target=self.all, name="item-uses", daemon=True).start()

    def all(self):
        with self._lock:
            if self._uses is None:
                try:
                    r = self.rules
                    self._uses = scan(self.server_dir, getattr(r, "quest_ids", None), getattr(r, "missions", None))
                except OSError as e:          # an unreadable server folder: no uses rather than a broken window
                    print("item uses:", e)
                    self._uses = {}
            return self._uses

    def of(self, item_id):
        return self.all().get(int(item_id), [])
