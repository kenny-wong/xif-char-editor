"""One character: read it, change it through game rules, write back only what changed.

Every edit goes through Editor, which keeps the character game-valid and adds the steps an edit needs (unlock quest,
Limit Break quests, support job...) as "auto" lines, so the preview shows the whole chain before anything is written.
Stats (HP, MP, attributes) are never edited: the server works them out from jobs, levels and gear.
"""
import copy
import re
import time

from . import i18n
from . import rules as R

# a quest's status as the log lines say it
STATUS_WORDS = {"done": "complete", "none": "not started", "active": "in progress"}
# equipment slots (R.EQUIP_SLOTS) as the Japanese game's equipment menu names them
EQUIP_SLOTS_JA = ("メイン", "サブ", "レンジ", "矢弾", "頭", "胴", "両手", "両脚", "両足", "首", "腰", "左耳", "右耳", "左指",
                  "右指", "背")


class EditError(Exception):
    """An edit the game would not allow."""


class RequirementError(EditError):
    """A requirement the game checks before something can be done (a level, a fame level...).

    Unlike a hard limit, the server stores only the result and never checks it again, so the user may bypass it
    one by one: req is its id (what to send back in options.bypass), label says what is being bypassed."""

    def __init__(self, text, req, label):
        super().__init__(text)
        self.req, self.label = req, label


# ----------------------------------------------------------------- catalog (static game data from the database)
class Catalog:
    """Spells and item lookups from the world's database (read once per editor run)."""

    def __init__(self, conn, rules):
        self.rules = rules
        cur = conn.cursor()
        self.spells = {}
        for sid, name, levels, tag, group in rules.spell_rows() or self._spell_table(cur):
            levels = {j: level for j, level in levels.items() if rules.job_in_era(j)}
            # Trusts (spell group 8) carry no content tag but came with Seekers of Adoulin
            era_ok = rules.spell_in_era(tag) and (int(group or 0) != R.SPELL_GROUP_TRUST or rules.eras.get("SOA"))
            if levels and era_ok:
                self.spells[int(sid)] = {"id": int(sid), "name": str(name), "levels": levels}
        cur.execute("SELECT itemId, maxCharges FROM item_usable WHERE maxCharges > 0")
        self.charges = {int(i): int(c) for i, c in cur.fetchall()}
        conn.rollback()

    @staticmethod
    def _spell_table(cur):
        """The spell_list table, where servers kept the spells before data/spells.yaml, as Rules.spell_rows gives them."""
        cur.execute("SELECT spellid, name, jobs, content_tag, `group` FROM spell_list")
        return [(sid, name, {j + 1: level for j, level in enumerate(bytes(jobs or b"")[:len(R.JOBS)]) if level}, tag, group)
                for sid, name, jobs, tag, group in cur.fetchall()]

    def item(self, conn, itemid):
        cur = conn.cursor()
        cur.execute("SELECT b.itemid, b.name, b.stackSize, b.flags, b.type, e.level, e.jobs "
                    "FROM item_basic b LEFT JOIN item_equipment e ON e.itemId = b.itemid WHERE b.itemid = ?", (int(itemid),))
        row = cur.fetchone()
        if row is None:
            return None
        return {"id": int(row[0]), "name": str(row[1]), "stack": max(1, int(row[2] or 1)), "flags": int(row[3] or 0),
                "type": int(row[4] or 0), "level": None if row[5] is None else int(row[5]),
                "jobs": None if row[6] is None else int(row[6])}

    def search_items(self, conn, text, limit=60):
        if i18n.is_ja():
            return self._search_names(conn, text, limit)
        cur = conn.cursor()
        like = "%" + str(text).strip().lower().replace(" ", "_").replace("%", "").replace("'", "") + "%"
        cur.execute("SELECT b.itemid, b.name, b.stackSize, b.flags, b.type, e.level FROM item_basic b "
                    "LEFT JOIN item_equipment e ON e.itemId = b.itemid WHERE (b.name LIKE ? OR b.sortname LIKE ?) "
                    "AND b.itemid < 65535 ORDER BY CHAR_LENGTH(b.name), b.name LIMIT ?", (like, like, int(limit)))
        out = []
        for itemid, name, stack, flags, typ, level in cur.fetchall():
            info = {"id": int(itemid), "name": R.pretty(name), "stack": max(1, int(stack or 1)), "rare": bool(flags & R.ITEM_FLAG_RARE),
                    "ex": bool(flags & R.ITEM_FLAG_EX), "level": None if level is None else int(level)}
            info["blocked"] = item_refusal(self.rules, {"id": int(itemid), "flags": int(flags or 0), "type": int(typ or 0),
                                                         "level": info["level"]})
            out.append(info)
        conn.rollback()
        return out

    def _search_names(self, conn, text, limit):
        """search_items in Japanese: every item in memory, each word found in the English or the Japanese name (folded,
        so ひらがな finds カタカナ), shortest names first."""
        data = self.browser(conn)
        names = self._local_names(data)
        words = i18n.fold(text).split()
        found = [it for it in data["items"] if all(w in names[it["id"]][1] for w in words)]
        found.sort(key=lambda it: (len(names[it["id"]][0]), names[it["id"]][2]))
        return [{"id": it["id"], "name": names[it["id"]][0], "stack": it["stack"], "rare": it["rare"], "ex": it["ex"],
                 "level": it["level"] or None, "blocked": self._refusal(it)} for it in found[:int(limit)]]

    def _local_names(self, data):
        """{item id: (name shown, text a search looks in, sort key)} in the editor's language, made once per language
        (and per client): the Japanese name with the English one, both folded."""
        key = (i18n.lang(), id(i18n.client()))
        cache = data.setdefault("names", {})
        if key not in cache:
            out = {}
            for it in data["items"]:
                shown = R.item_name(it["id"], it["name"])
                folded = i18n.fold(shown)
                out[it["id"]] = (shown, f"{i18n.fold(it['name'])}\n{folded}", folded)
            cache[key] = out
        return cache[key]

    def _refusal(self, it):
        """item_refusal of a browser item, in the editor's language."""
        return item_refusal(self.rules, {"id": it["id"], "flags": it["flags"], "type": it["type"], "level": it["level"] or None})

    # -- the item browser: every item of the world, filed under the auction house's menus --
    def browser(self, conn):
        if getattr(self, "_browser", None) is None:
            cur = conn.cursor()
            cur.execute("SELECT b.itemid, b.name, b.stackSize, b.flags, b.type, b.aH, e.level, e.jobs, e.slot, e.shieldSize, "
                        "w.skill FROM item_basic b LEFT JOIN item_equipment e ON e.itemId = b.itemid "
                        "LEFT JOIN item_weapon w ON w.itemId = b.itemid WHERE b.itemid < 65535")
            names = self.rules.ah_names
            items = []
            for itemid, name, stack, flags, typ, ah, level, jobs, slots, shield, skill in cur.fetchall():
                flags, level = int(flags or 0), int(level or 0)
                pretty = R.pretty(name)
                items.append({
                    "id": int(itemid), "name": pretty, "lower": pretty.lower(), "stack": max(1, int(stack or 1)),
                    "rare": bool(flags & R.ITEM_FLAG_RARE), "ex": bool(flags & R.ITEM_FLAG_EX), "level": level,
                    "jobs": int(jobs or 0), "flags": flags, "type": int(typ or 0),
                    "cat": item_category(names, int(ah or 0), int(slots or 0), int(skill or 0), int(shield or 0)),
                    "blocked": item_refusal(self.rules, {"id": int(itemid), "flags": flags, "type": int(typ or 0),
                                                         "level": level or None})})
            conn.rollback()
            self._browser = {"items": items, "trees": {}, "by_id": {it["id"]: it for it in items}}
        return self._browser

    def _tree(self, data):
        """The menu tree with its labels in the editor's language (made once per language)."""
        key = (i18n.lang(), id(i18n.client()))
        if key not in data["trees"]:
            data["trees"][key] = item_tree(data["items"])
        return data["trees"][key]

    def browse_items(self, conn, f, limit=250):
        """The items a browser filter shows: f has cat, group, q, job (1-22), max_level, hide_rare, hide_ex, giveable
        and sort ("name" or "level"). Returns the first `limit`, the count and the category tree."""
        data = self.browser(conn)
        # in Japanese a word is looked for in the Japanese and the English name, both folded; English as before
        ja = i18n.is_ja()
        names = self._local_names(data) if ja else None
        words = (i18n.fold(f.get("q") or "") if ja else str(f.get("q") or "").lower()).split()
        cat, group = f.get("cat") or None, f.get("group") or None
        job = int(f.get("job") or 0)
        job_bit = 1 << (job - 1) if job > 0 else 0
        top = int(f.get("max_level") or 0)
        on = lambda k: str(f.get(k) or "").lower() in ("1", "true", "on")    # noqa: E731 (query strings)
        hide_rare, hide_ex, giveable = on("hide_rare"), on("hide_ex"), on("giveable")
        out = []
        for it in data["items"]:
            if cat and it["cat"] != cat:
                continue
            if group and not (it["cat"] == group or it["cat"].startswith(group + "->")):
                continue
            if job_bit and it["jobs"] and not it["jobs"] & job_bit:           # (gear only: other items fit any job)
                continue
            if top and it["level"] > top:
                continue
            if (hide_rare and it["rare"]) or (hide_ex and it["ex"]) or (giveable and it["blocked"]):
                continue
            if any(w not in (names[it["id"]][1] if ja else it["lower"]) for w in words):
                continue
            out.append(it)
        name_key = (lambda it: names[it["id"]][2]) if ja else (lambda it: it["lower"])    # the name shown
        if f.get("sort") == "level":
            out.sort(key=lambda it: (it["level"], name_key(it)))
        else:
            out.sort(key=name_key)
        era_jobs = [j for j in range(1, len(R.JOBS) + 1) if self.rules.job_in_era(j)]
        shown = [{k: it[k] for k in ("id", "name", "stack", "rare", "ex", "level", "blocked")} |
                 {"jobs": jobs_text(it["jobs"], era_jobs), "blocked": it["blocked"] and self._refusal(it)} |
                 ({"name": names[it["id"]][0], "en": it["name"]} if ja and names[it["id"]][0] != it["name"] else {})
                 for it in out[:limit]]
        return {"total": len(out), "all": len(data["items"]), "items": shown, "tree": self._tree(data)}


# where gear goes when the auction house doesn't sell it: by weapon skill, then by equipment slot
SKILL_CAT = {1: 1, 2: 2, 3: 3, 4: 4, 5: 5, 6: 6, 7: 7, 8: 8, 9: 9, 10: 10, 11: 11, 12: 12, 25: 13, 26: 13, 27: 15,
             41: 14, 42: 14, 45: 14, 48: 47}
SLOT_CAT = ((0x0010, 17), (0x0020, 18), (0x0040, 19), (0x0080, 20), (0x0100, 21), (0x0200, 22), (0x0400, 23),
            (0x1800, 24), (0x6000, 25), (0x8000, 26), (0x0008, 15))
OTHER_CAT = "Others->Not sold at auction"
GROUP_ORDER = ("Weapons", "Armor", "Scrolls", "Medicines", "Furnishing", "Materials", "Food", "Crystals", "Others")


def item_category(names, ah, slots, skill, shield):
    """The auction house menu an item is listed under ("Weapons->Sword"); gear it doesn't sell by skill or slot."""
    if ah in names:
        return names[ah]
    if slots:
        if slots & 0x0007:
            if slots & 0x0003 == 0x0002 and shield > 0:
                return names.get(16, "Armor->Shield")
            if slots & 0x0003 == 0x0002 and not skill:
                return names.get(62, "Weapons->Ammo&Misc->Grips")
            if SKILL_CAT.get(skill) in names:
                return names[SKILL_CAT[skill]]
        for bit, c in SLOT_CAT:
            if slots & bit and c in names:
                return names[c]
    return OTHER_CAT


def _menu_label(rest, en=False):
    """'Ammo&Misc->Grips' as the page shows it: 'Ammo & Misc: Grips' (or '矢弾・その他：グリップ' in Japanese)."""
    if en:
        return rest.replace("->", ": ").replace("&", " & ")
    return ": ".join(i18n.ah_part(p).replace("&", " & ") for p in rest.split("->"))


def item_type(cat):
    """(sort key, label) of an item's menu ("Weapons->Sword"): the auction house's order, then the English label;
    the label in the editor's language ("Weapons: Sword" / "武器：片手剣")."""
    top, _, rest = cat.partition("->")
    rank = GROUP_ORDER.index(top) if top in GROUP_ORDER else 99
    label = i18n.ah_part(top) + (": " + _menu_label(rest) if rest else "")
    return f"{rank:02d}|{top}|{_menu_label(rest, en=True)}", label


def item_tree(items):
    """The menus with their counts: [{name, label, count, cats: [{key, label, count}]}], in the auction house's order.
    A group's name and a category's key are the English menu names the browser's filters go by (group, cat); label is
    what the page shows, in the editor's language. Categories stay in the order of their English labels."""
    groups = {}
    for it in items:
        top, _, rest = it["cat"].partition("->")
        g = groups.setdefault(top, {"name": top, "label": i18n.ah_part(top), "count": 0, "cats": {}})
        g["count"] += 1
        if rest:
            c = g["cats"].setdefault(it["cat"], {"key": it["cat"], "label": _menu_label(rest), "count": 0})
            c["count"] += 1
    rank = {n: i for i, n in enumerate(GROUP_ORDER)}
    out = sorted(groups.values(), key=lambda g: (rank.get(g["name"], 99), g["name"]))
    return [{**g, "cats": sorted(g["cats"].values(), key=lambda c: _menu_label(c["key"].partition("->")[2], en=True))}
            for g in out]


def jobs_text(mask, era_jobs):
    """"All jobs", "12 jobs" or "WAR PLD DRK" for an equipment jobs mask (bit 0 = WAR); the jobs as 戦 ナ 暗 in Japanese."""
    if not mask:
        return ""
    held = [R.job_short(j) for j in era_jobs if mask & (1 << (j - 1))]
    if len(held) == len(era_jobs):
        return "All jobs"
    return f"{len(held)} jobs" if len(held) > 6 else " ".join(held)


def item_refusal(rules, item):
    """Why an item can't be given (None = it can)."""
    if item["id"] == R.GIL_ITEM or item["type"] == R.ITEM_TYPE_CURRENCY:
        return "currency: use the gil field"
    if item["id"] in R.LINKSHELL_ITEMS or item["flags"] & R.ITEM_FLAG_LINKSHELL:
        return "linkshells are made in the game"
    if item["level"] is not None and item["level"] > rules.max_level:
        return f"level {item['level']} gear is above this world's level cap ({rules.max_level})"
    return None


def _is_currency(item):
    """The first of item_refusal's reasons (gil or a currency), whatever the language."""
    return item["id"] == R.GIL_ITEM or item["type"] == R.ITEM_TYPE_CURRENCY


def move_item(c, container, slot, itemid, to):
    """Moves the whole stack in a bag slot to the first free slot of another bag (the Bags tab, by dragging), as the
    game's own item menu does: the same row, given a new place. Changes c.items and returns the new slot; raises
    EditError when the game wouldn't allow it. The caller writes it with move_sql()."""
    container, slot, itemid, to = int(container), int(slot), int(itemid), int(to)
    if container not in R.CONTAINERS or to not in R.CONTAINERS or container == to:
        raise EditError("Pick another bag to move it to.")
    if c.bag_sizes.get(to, 0) <= 0:
        raise EditError(f"{c.name} has no {R.container_name(to)} (it isn't open for this character).")
    row = c.items.get((container, slot))
    if row is None or row["item"] != itemid or (container == 0 and slot == 0):
        raise EditError("That item is no longer in that slot (it moved). Refresh and try again.")
    if (container, slot) in c.equip.values():
        raise EditError("It is equipped: take it off first.")
    used = {s for (loc, s) in c.items if loc == to} | ({0} if to == 0 else set())
    free = next((s for s in range(1, c.bag_sizes[to] + 1) if s not in used), None)
    if free is None:
        raise EditError(f"The {R.container_name(to)} is full.")
    c.items[(to, free)] = c.items.pop((container, slot))
    return free


def move_sql(charid, container, slot, to, new_slot):
    """The statement that writes move_item's move: the row keeps everything else (its signature, its extra data)."""
    return ("UPDATE char_inventory SET location = ?, slot = ? WHERE charid = ? AND location = ? AND slot = ?",
            (int(to), int(new_slot), int(charid), int(container), int(slot)))


# ----------------------------------------------------------------- the character
JOB_COLS = R.JOB_COLUMNS
SENDER_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9 '-]{0,14}$")
EDITED_VARS = (R.LOCKER_EXPIRY_VAR, R.LOCKER_ACCESS_VAR)
UNLOCK_COLS = R.OUTPOST_COLUMNS + ("runic_portal",)


class Character:
    """Everything the editor can change, as read from the database."""

    @classmethod
    def load(cls, conn, charid):
        c = cls()
        cur = conn.cursor()
        cur.execute("SELECT charid, accid, charname, nation, quests, keyitems, titles, gmlevel FROM chars WHERE charid = ?",
                    (int(charid),))
        row = cur.fetchone()
        if row is None:
            raise EditError(f"There is no character {charid}.")
        c.charid, c.accid, c.name, c.nation = int(row[0]), int(row[1]), str(row[2]), int(row[3])
        c.quests = bytearray(bytes(row[4] or b"").ljust(R.QUEST_LOGS * 64, b"\0"))
        c.keyitems = bytearray(bytes(row[5] or b"").ljust(R.KEY_TABLES * 128, b"\0"))
        c.titles = bytearray(bytes(row[6] or b"").ljust(144, b"\0"))
        c.gmlevel = int(row[7] or 0)

        cur.execute(f"SELECT unlocked, genkai, {', '.join(JOB_COLS)} FROM char_jobs WHERE charid = ?", (c.charid,))
        row = cur.fetchone()
        if row is None:
            raise EditError(f"{c.name} has no job record yet: log in with it once, then log out.")
        c.unlocked, c.genkai = int(row[0]), int(row[1])
        c.levels = {j: int(row[1 + j] or 0) for j in range(1, len(R.JOBS) + 1)}

        cur.execute(f"SELECT {', '.join(JOB_COLS)} FROM char_exp WHERE charid = ?", (c.charid,))
        row = cur.fetchone()
        c.exp = {j: int(row[j - 1] or 0) for j in range(1, len(R.JOBS) + 1)} if row else {j: 0 for j in range(1, 23)}

        cur.execute("SELECT mjob, sjob, mlvl, slvl, title, mhflag FROM char_stats WHERE charid = ?", (c.charid,))
        row = cur.fetchone()
        c.mjob, c.sjob, c.mlvl, c.slvl, c.title, c.mhflag = (int(v or 0) for v in row)

        cur.execute("SELECT race, face, size, head, body, hands, legs, feet, main, sub, ranged FROM char_look WHERE charid = ?",
                    (c.charid,))
        row = cur.fetchone()
        c.race, c.face, c.size = int(row[0]), int(row[1]), int(row[2])
        c.look = dict(zip(("head", "body", "hands", "legs", "feet", "main", "sub", "ranged"), (int(v) for v in row[3:])))

        cols = [a[2] for a in R.FAME_AREAS]
        cur.execute(f"SELECT {', '.join(cols)} FROM char_profile WHERE charid = ?", (c.charid,))
        row = cur.fetchone()
        c.fame = {col: int(v or 0) for col, v in zip(cols, row)} if row else {col: 0 for col in cols}
        c.has_profile = row is not None

        cur.execute("SELECT spellid FROM char_spells WHERE charid = ?", (c.charid,))
        c.spells = {int(r[0]) for r in cur.fetchall()}

        cur.execute("SELECT location, slot, itemId, quantity, extra FROM char_inventory WHERE charid = ?", (c.charid,))
        c.items = {}
        c.gil = 0
        for loc, slot, itemid, qty, extra in cur.fetchall():
            if int(loc) == 0 and int(slot) == 0:
                c.gil = int(qty) if int(itemid) == R.GIL_ITEM else 0
                continue
            c.items[(int(loc), int(slot))] = {"item": int(itemid), "qty": int(qty),
                                              "extra": None if extra is None else bytes(extra)}
        c.has_gil_row = _exists(cur, "SELECT 1 FROM char_inventory WHERE charid = ? AND location = 0 AND slot = 0", c.charid)

        cur.execute("SELECT equipslotid, containerid, slotid FROM char_equip WHERE charid = ?", (c.charid,))
        c.equip = {int(e): (int(loc), int(slot)) for e, loc, slot in cur.fetchall()}

        cur.execute("SELECT * FROM char_storage WHERE charid = ?", (c.charid,))
        row = cur.fetchone()
        names = [d[0] for d in cur.description] if row else []
        c.bag_sizes = {loc: (min(80, int(row[names.index(col)])) if row and col in names else 0)
                       for loc, (_label, col) in R.CONTAINERS.items()}
        c.has_storage = row is not None

        cur.execute("SELECT varname, value FROM char_vars WHERE charid = ? AND varname LIKE ?", (c.charid, "[HC]%"))
        hc = {str(k): int(v) for k, v in cur.fetchall()}
        c.hardcore = hc.get("[HC]Mode", 0) > 0
        # the few char_vars the editor sets itself (Mog Locker lease)
        c.vars = {name: 0 for name in EDITED_VARS}
        cur.execute(f"SELECT varname, value FROM char_vars WHERE charid = ? AND varname IN ({', '.join('?' * len(EDITED_VARS))})",
                    (c.charid, *EDITED_VARS))
        for name, value in cur.fetchall():
            c.vars[str(name)] = int(value)

        cur.execute(f"SELECT {', '.join(UNLOCK_COLS)} FROM char_unlocks WHERE charid = ?", (c.charid,))
        row = cur.fetchone()
        c.unlocks = {col: int(row[i] or 0) if row else 0 for i, col in enumerate(UNLOCK_COLS)}
        c.has_unlocks = row is not None

        cur.execute("SELECT skillid, value, `rank` FROM char_skills WHERE charid = ?", (c.charid,))
        c.skills = {int(s): (int(v or 0), int(r or 0)) for s, v, r in cur.fetchall()}   # id -> (skill x 10, rank)

        # 1.1: weapon skills, mission logs, where the character is, warps, attachments, points, rank, merits
        cur.execute("SELECT weaponskills, missions, pos_zone, pos_prevzone, pos_rot, pos_x, pos_y, pos_z, moghouse, "
                    "boundary, home_zone, home_rot, home_x, home_y, home_z, assault FROM chars WHERE charid = ?", (c.charid,))
        row = cur.fetchone()
        c.weaponskills = bytearray(bytes(row[0] or b"").ljust(R.WS_BLOB, b"\0")[:R.WS_BLOB])
        c.assault = bytearray(bytes(row[15] or b"").ljust(R.ASSAULT_BLOB, b"\0")[:R.ASSAULT_BLOB])
        size = R.MISSION_LOGS_TOTAL * R.MISSION_LOG_SIZE
        if row[1]:
            c.missions = bytearray(bytes(row[1]).ljust(size, b"\0")[:size])
        else:                                   # the server's start: no nation mission, the others at their first
            c.missions = bytearray(size)
            for log in range(3):
                c.missions[log * R.MISSION_LOG_SIZE:log * R.MISSION_LOG_SIZE + 2] = R.MISSION_NONE.to_bytes(2, "little")
        c.pos = tuple(row[2:10])
        c.home = tuple(row[10:15])

        cur.execute("SELECT homepoints, survivals FROM char_unlocks WHERE charid = ?", (c.charid,))
        row = cur.fetchone()
        c.homepoints = bytearray(bytes(row[0] or b"").ljust(R.TELEPOINT_BLOB, b"\0")) if row else bytearray(R.TELEPOINT_BLOB)
        c.survivals = bytearray(bytes(row[1] or b"").ljust(R.TELEPOINT_BLOB, b"\0")) if row else bytearray(R.TELEPOINT_BLOB)

        cur.execute("SELECT unlocked_attachments FROM char_pet WHERE charid = ?", (c.charid,))
        row = cur.fetchone()
        c.has_pet = row is not None
        c.attach = bytearray(bytes((row or [b""])[0] or b"").ljust(R.ATTACH_BLOB, b"\0"))

        cols = [p[0] for p in R.POINTS]
        cur.execute(f"SELECT {', '.join(cols)} FROM char_points WHERE charid = ?", (c.charid,))
        row = cur.fetchone()
        c.has_points = row is not None
        c.points = {col: int(v or 0) for col, v in zip(cols, row)} if row else {col: 0 for col in cols}

        cur.execute(f"SELECT rank_points, {', '.join(R.RANK_COLUMNS)} FROM char_profile WHERE charid = ?", (c.charid,))
        row = cur.fetchone()
        c.rank_points = int(row[0] or 0) if row else 0
        c.ranks = [max(1, int(v or 1)) for v in row[1:]] if row else [1, 1, 1]

        cur.execute("SELECT merits, limits FROM char_exp WHERE charid = ?", (c.charid,))
        row = cur.fetchone()
        c.merit_points = int(row[0] or 0) if row else 0
        cur.execute("SELECT meritid, upgrades FROM char_merit WHERE charid = ?", (c.charid,))
        c.merits = {int(m): int(u) for m, u in cur.fetchall() if int(u or 0) > 0}

        # 1.2: the delivery box, both boxes (a new row has slot None: the server's trigger numbers it)
        cur.execute("SELECT box, slot, itemid, quantity, senderid, sender, received, sent, extra FROM delivery_box "
                    "WHERE charid = ? ORDER BY box, slot", (c.charid,))
        c.delivery = [{"box": int(b), "slot": int(s), "orig": int(s), "item": int(i), "qty": int(q), "senderid": int(sid or 0),
                       "sender": str(snd or ""), "received": int(rcv or 0), "sent": int(st or 0),
                       "extra": None if ex is None else bytes(ex)}
                      for b, s, i, q, sid, snd, rcv, st, ex in cur.fetchall()]
        c.clear_var_prefixes = set()
        conn.rollback()
        return c

    def copy(self):
        return copy.deepcopy(self)

    # -- bits --
    def quest_status(self, log, qid):
        base = log * 64
        current = self.quests[base + qid // 8] >> (qid % 8) & 1
        done = self.quests[base + 32 + qid // 8] >> (qid % 8) & 1
        return "done" if done else "active" if current else "none"

    def set_quest_bits(self, log, qid, status):
        base, byte, bit = log * 64, qid // 8, 1 << (qid % 8)
        cur_at, done_at = base + byte, base + 32 + byte
        self.quests[cur_at] = (self.quests[cur_at] | bit) if status == "active" else (self.quests[cur_at] & ~bit)
        self.quests[done_at] = (self.quests[done_at] | bit) if status == "done" else (self.quests[done_at] & ~bit)
        self.clear_var_prefixes.add(f"Quest[{log}][{qid}]")

    def has_key_item(self, ki):
        at = (ki // R.KEY_TABLE_BITS) * 128 + (ki % R.KEY_TABLE_BITS) // 8
        return bool(self.keyitems[at] >> (ki % 8) & 1)

    def set_key_item(self, ki, on):
        at = (ki // R.KEY_TABLE_BITS) * 128 + (ki % R.KEY_TABLE_BITS) // 8
        bit = 1 << (ki % 8)
        for offset in (0, 64):                     # owned, then "seen" (not shown as new)
            self.keyitems[at + offset] = (self.keyitems[at + offset] | bit) if on else (self.keyitems[at + offset] & ~bit)

    def has_title(self, t):
        return t // 8 < len(self.titles) and bool(self.titles[t // 8] >> (t % 8) & 1)

    def set_title_bit(self, t, on=True):
        if t // 8 >= len(self.titles):
            self.titles.extend(b"\0" * (t // 8 + 1 - len(self.titles)))
        self.titles[t // 8] = (self.titles[t // 8] | (1 << t % 8)) if on else (self.titles[t // 8] & ~(1 << t % 8))

    # -- 1.1 blobs --
    def ws_learned(self, ws):
        return bool(self.weaponskills[ws // 8] >> (ws % 8) & 1)

    def set_ws(self, ws, on):
        bit = 1 << (ws % 8)
        self.weaponskills[ws // 8] = (self.weaponskills[ws // 8] | bit) if on else (self.weaponskills[ws // 8] & ~bit)

    def assault_done(self, mid):
        """hasCompletedAssault(id): complete[id], one bool byte after the uint16 current order."""
        return bool(self.assault[2 + mid])

    @staticmethod
    def tele_has(blob, bit, group):
        """hasTeleport(type, bit, set): access[set] (uint32, little-endian) bit."""
        return bool(int.from_bytes(blob[group * 4:group * 4 + 4], "little") >> bit & 1)

    @staticmethod
    def tele_set(blob, bit, group, on):
        word = int.from_bytes(blob[group * 4:group * 4 + 4], "little")
        word = (word | (1 << bit)) if on else (word & ~(1 << bit))
        blob[group * 4:group * 4 + 4] = word.to_bytes(4, "little")

    def attach_has(self, item):
        b = item & 0xFF
        return bool(self.attach[4 + b // 8] >> (b % 8) & 1)

    def attach_set(self, item, on):
        b = item & 0xFF
        bit = 1 << (b % 8)
        self.attach[4 + b // 8] = (self.attach[4 + b // 8] | bit) if on else (self.attach[4 + b // 8] & ~bit)

    def mission_current(self, log):
        at = log * R.MISSION_LOG_SIZE
        return int.from_bytes(self.missions[at:at + 2], "little")

    def mission_status(self, log):
        at = log * R.MISSION_LOG_SIZE
        return int.from_bytes(self.missions[at + 2:at + 6], "little")

    def set_mission_current(self, log, mission):
        at = log * R.MISSION_LOG_SIZE
        self.missions[at:at + 6] = mission.to_bytes(2, "little") + bytes(4)     # the status steps go back to 0

    def mission_done(self, log, mission):
        if log == R.COP_LOG:                # no flags: below the current mission is done, as the server counts it
            return 0 <= mission < self.mission_current(log)
        return 0 <= mission < 64 and bool(self.missions[log * R.MISSION_LOG_SIZE + 6 + mission])

    def set_mission_done(self, log, mission, on):
        self.missions[log * R.MISSION_LOG_SIZE + 6 + mission] = 1 if on else 0

    def skill(self, sid):
        """The skill level (whole points; the database keeps tenths)."""
        return self.skills.get(sid, (0, 0))[0] // 10

    def job_unlocked(self, job):
        return bool(self.unlocked >> job & 1)

    def subjob_unlocked(self):
        return bool(self.unlocked & 1)


def _exists(cur, sql, *params):
    cur.execute(sql, params)
    return cur.fetchone() is not None


# ----------------------------------------------------------------- the editor
class Editor:
    """Applies edit requests to a copy of the character, following game rules. log: what will change."""

    def __init__(self, conn, rules, catalog, char, bypass=()):
        self.conn, self.rules, self.cat = conn, rules, catalog
        self.before = char
        self.c = char.copy()
        self.log = []
        self.index = None                      # the request being applied (log lines carry it)
        # Requirements the user chose to bypass, one by one (RequirementError.req ids). The server stores only the
        # result (unlock bits, level cap, bag sizes) and never checks those requirements again, so the character
        # still loads and plays normally. Hard limits (era, level cap, bag room...) can't be bypassed.
        self.bypass = {str(b) for b in bypass or ()}

    def _require(self, req, ok, refusal, label):
        """A requirement the game checks first: met, bypassed (said so in the log), or refused."""
        if ok:
            return
        if req in self.bypass:
            self._say("bypass", f"Requirement bypassed: {label}", req=req)
            return
        raise RequirementError(refusal, req, label)

    def _need_level(self, req, need, refusal, label, exclude=()):
        """'A job at level <need> first' (another job: exclude the one being unlocked)."""
        self._require(req, not need or self._top_level(exclude=exclude) >= need, refusal, label)

    # -- log --
    def _say(self, kind, text, **extra):
        self.log.append({"kind": kind, "text": text, "index": self.index, **extra})

    def change(self, text):
        self._say("change", text)

    def auto(self, text):
        self._say("auto", text)

    def warn(self, text):
        self._say("warn", text)

    # -- helpers --
    def _job(self, job):
        try:
            job = int(job) if str(job).isdigit() else R.JOBS.index(str(job).upper()) + 1
        except ValueError:
            raise EditError(f"Unknown job {job}.")
        if not self.rules.job_in_era(job):
            valid = 1 <= job <= len(R.JOBS)
            raise EditError(f"{R.job_word(job) if valid else job} is not in this world's era.")
        return job

    def _quest_id(self, logkey, name):
        q = self.rules.quest(logkey, name)
        if q is None:
            raise EditError(f"This server has no quest {logkey}.{name}.")
        return q

    def _quest_name(self, log, qid):
        return self._quest_name_static(self.rules, log, qid)

    @staticmethod
    def _quest_name_static(rules, log, qid):
        """A quest's name in the editor's language ("quest <log>/<id>" if the server doesn't have it)."""
        return rules.quest_name(log, qid)

    def _flag(self, logkey, name, status, why=""):
        """Flags a quest the edit needs; why: the reason, already in the editor's language (" (...)")."""
        log, qid = self._quest_id(logkey, name)
        if self.c.quest_status(log, qid) != status:
            self.c.set_quest_bits(log, qid, status)
            self.auto(f"Quest '{self._quest_name(log, qid)}' flagged {STATUS_WORDS[status]}{why}.")
            self._mog_exit(log, qid)

    def _mog_exit(self, log, qid):
        for qlog, quest, bit in R.MOG_EXIT_QUESTS:
            if (qlog, quest) == (log, qid):
                done = self.c.quest_status(log, qid) == "done"
                new = (self.c.mhflag | bit) if done else (self.c.mhflag & ~bit)
                if new != self.c.mhflag:
                    self.c.mhflag = new
                    self.auto(f"Mog House exit {'opened' if done else 'closed'} (it comes with that quest).")

    def _ki(self, name, on, why=""):
        ki = self.rules.key_items.get(name)
        if ki is not None and self.c.has_key_item(ki) != on:
            self.c.set_key_item(ki, on)
            self.auto(f"Key item '{self.rules.key_item_name(ki)}' {'given' if on else 'taken away'}{why}.")

    def _title(self, name, why=""):
        t = self.rules.titles.get(name)
        if t is not None and not self.c.has_title(t):
            self.c.set_title_bit(t)
            self.auto(f"Title '{self.rules.title_name(t)}' earned{why}.")

    def _top_level(self, exclude=()):
        return max([lvl for j, lvl in self.c.levels.items() if j not in exclude and self.c.job_unlocked(j) or
                    (j in R.BASE_JOBS and j not in exclude)] + [0])

    def _refresh_main_sub(self):
        c = self.c
        c.mlvl = max(1, c.levels.get(c.mjob, 1))
        c.slvl = self.rules.sub_level(c.mlvl, c.levels.get(c.sjob, 0)) if c.sjob else 0

    # ------------------------------------------------------------- jobs
    def _unlock(self, job, why=""):
        c = self.c
        if job in R.BASE_JOBS or c.job_unlocked(job):
            if job in R.BASE_JOBS and not c.job_unlocked(job):
                c.unlocked |= 1 << job
            return
        need = self.rules.advanced_job_level
        self._need_level(f"adv_job:{R.JOBS[job - 1]}", need,
                         f"Unlocking {R.job_word(job)} needs another job at level {need} first (its quest can't be "
                         f"started before then). Raise a job to {need} in this batch, or bypass the requirement.",
                         f"{R.job_word(job)}'s unlock quest needs another job at level {need}.", exclude=(job,))
        c.unlocked |= 1 << job
        if c.levels[job] < 1:
            c.levels[job] = 1
        self.auto(f"{R.job_name(job)} unlocked{why}.")
        logkey, quest, ki, title, spell = R.JOB_UNLOCK[job]
        self._flag(logkey, quest, "done", " (it unlocks the job)")
        self._ki(ki, True, " (job unlock reward)")
        self._title(title, " (job unlock reward)")
        if spell:
            sid = next((s for s, info in self.cat.spells.items() if info["name"] == spell), None)
            if sid is not None and sid not in c.spells:
                c.spells.add(sid)
                self.auto(f"Spell '{R.spell_name(sid, R.pretty(spell))}' learned (job unlock reward).")

    def _lock(self, job):
        c = self.c
        if job in R.BASE_JOBS:
            raise EditError(f"{R.job_name(job)} is a starting job: every character has it.")
        if not c.job_unlocked(job):
            return
        if job == c.mjob:
            raise EditError(f"{R.job_word(job)} is the main job: change the main job first.")
        if job == c.sjob:
            c.sjob = 0
            self.auto(f"Support job cleared ({R.job_word(job)} is being locked).")
        c.unlocked &= ~(1 << job)
        c.levels[job], c.exp[job] = 0, 0
        self.change(f"{R.job_name(job)} locked (its level goes back to 0).")
        logkey, quest, ki, _title, _spell = R.JOB_UNLOCK[job]
        self._flag(logkey, quest, "none", " (it unlocks the job)")
        self._ki(ki, False, " (job unlock reward)")
        self._refresh_main_sub()

    def _limit_break_quest(self, step, job):
        if step == 75 and job in R.LIMIT_BREAK_75_JOB:
            return R.LIMIT_BREAK_75_JOB[job]
        return R.LIMIT_BREAK[step]

    def _raise_genkai(self, target, job):
        c = self.c
        for step in self.rules.genkai_steps():
            if c.genkai < step <= target:
                logkey, name = self._limit_break_quest(step, job)
                self._flag(logkey, name, "done", f" (Limit Break to {step})")
        if target > c.genkai:
            self.auto(f"Level cap raised {c.genkai} -> {target}.")
            c.genkai = target

    def _lower_genkai(self, target):
        c = self.c
        for step in self.rules.genkai_steps():
            if target < step <= c.genkai:
                for logkey, name in [R.LIMIT_BREAK[step]] + ([*R.LIMIT_BREAK_75_JOB.values()] if step == 75 else []):
                    q = self.rules.quest(logkey, name)
                    if q and self.c.quest_status(*q) == "done":
                        self._flag(logkey, name, "none", f" (level cap lowered below {step})")
        self.change(f"Level cap lowered {c.genkai} -> {target}.")
        c.genkai = target
        for job, lvl in c.levels.items():
            if lvl > target:
                c.levels[job], c.exp[job] = target, 0
                self.auto(f"{R.job_word(job)} lowered {lvl} -> {target} (above the new cap).")
        self._refresh_main_sub()

    def set_level(self, job, level):
        job, level = self._job(job), int(level)
        if not 1 <= level <= self.rules.max_level:
            raise EditError(f"Levels go from 1 to {self.rules.max_level} in this world.")
        c = self.c
        if not c.job_unlocked(job) and job not in R.BASE_JOBS:
            self._unlock(job, f" (needed for {R.job_word(job)} {level})")
        if level > c.genkai:
            self._raise_genkai(self.rules.genkai_for(level), job)
        old = c.levels[job]
        if old != level:
            c.levels[job], c.exp[job] = level, 0
            self.change(f"{R.job_name(job)} level {old} -> {level} (experience in the level reset to 0).")
        self._refresh_main_sub()

    def unlock_job(self, job):
        job = self._job(job)
        if self.c.job_unlocked(job) or job in R.BASE_JOBS:
            return
        self._unlock(job)

    def lock_job(self, job):
        self._lock(self._job(job))

    def set_genkai(self, cap):
        cap = int(cap)
        steps = self.rules.genkai_steps()
        if cap not in steps:
            raise EditError(f"The level cap can be {', '.join(map(str, steps))} in this world.")
        c = self.c
        if cap > c.genkai:
            prev = max([s for s in steps if s < cap] + [self.rules.initial_cap])
            self._need_level(f"limit_break:{cap}", prev,
                             f"Breaking the limit to {cap} needs a job at level {prev} first (each Limit Break quest is "
                             f"done at the old cap). Raise a job to {prev} in this batch, or bypass the requirement.",
                             f"the Limit Break to {cap} needs a job at level {prev}.")
            self._raise_genkai(cap, c.mjob)
        elif cap < c.genkai:
            self._lower_genkai(cap)

    def _need_subjob_level(self):
        need = self.rules.subjob_quest_level
        self._need_level("subjob_level", need,
                         f"The support job quest needs a job at level {need} first. Raise a job to {need} in this "
                         f"batch, or bypass the requirement.",
                         f"the support job quest needs a job at level {need}.")

    def set_subjob_unlocked(self, on):
        c = self.c
        if bool(on) == c.subjob_unlocked():
            return
        if on:
            self._need_subjob_level()
            c.unlocked |= 1
            self.change("Support jobs unlocked.")
            logkey, name = R.SUBJOB_QUESTS[1] if c.nation == 2 else R.SUBJOB_QUESTS[0]
            if not any(self.rules.quest(*q) and c.quest_status(*self.rules.quest(*q)) == "done" for q in R.SUBJOB_QUESTS):
                self._flag(logkey, name, "done", " (it unlocks support jobs)")
        else:
            if c.sjob:
                self.auto(f"Support job {R.job_word(c.sjob)} cleared.")
                c.sjob = 0
            c.unlocked &= ~1
            self.change("Support jobs locked.")
            for logkey, name in R.SUBJOB_QUESTS:
                if self.rules.quest(logkey, name):
                    self._flag(logkey, name, "none", " (it unlocks support jobs)")
            self._refresh_main_sub()

    def set_main(self, job):
        job = self._job(job)
        c = self.c
        if not c.job_unlocked(job) and job not in R.BASE_JOBS:
            self._unlock(job, " (to make it the main job)")
        if c.levels[job] < 1:
            c.levels[job] = 1
        if job == c.sjob:
            c.sjob = 0
            self.auto("Support job cleared (it was the new main job).")
        if job != c.mjob:
            self.change(f"Main job {R.job_word(c.mjob) if c.mjob else '-'} -> {R.job_word(job)}.")
            c.mjob = job
        self._refresh_main_sub()

    def set_sub(self, job):
        c = self.c
        if not job or str(job) in ("0", "-", "none"):
            if c.sjob:
                self.change(f"Support job {R.job_word(c.sjob)} removed.")
                c.sjob = 0
            self._refresh_main_sub()
            return
        job = self._job(job)
        if job == c.mjob:
            raise EditError("The support job can't be the main job.")
        if not c.subjob_unlocked():
            self.set_subjob_unlocked(True)
        if not c.job_unlocked(job) and job not in R.BASE_JOBS:
            self._unlock(job, " (to use it as support job)")
        if c.levels[job] < 1:
            c.levels[job] = 1
        if job != c.sjob:
            self.change(f"Support job {R.job_word(c.sjob) if c.sjob else '-'} -> {R.job_word(job)}.")
            c.sjob = job
        self._refresh_main_sub()

    # ------------------------------------------------------------- quests
    def set_quest(self, log, qid, status):
        log, qid = int(log), int(qid)
        if status not in ("none", "active", "done"):
            raise EditError("A quest is not started, in progress or complete.")
        if not self.rules.quest_log_in_era(log):
            raise EditError(f"The {R.quest_log_name(log)} log is not in this world's era.")
        if not any(i == qid for i, _n, _impl in self.rules.quests.get(log, [])):
            raise EditError(f"This server has no quest {qid} in the {R.quest_log_name(log)} log.")
        c = self.c
        if c.quest_status(log, qid) == status:
            return
        key = (R.QUEST_LOG_KEYS[log], next(n for i, n, _impl in self.rules.quests[log] if i == qid))
        # quests that carry a game state of their own: keep that state in step
        for job, (logkey, name, _ki, _t, _s) in R.JOB_UNLOCK.items():
            if key == (logkey, name) and self.rules.job_in_era(job):
                if status == "done":
                    self._unlock(job, " (its quest was flagged complete)")
                elif c.job_unlocked(job):
                    self._lock(job)
        if key in R.SUBJOB_QUESTS:
            other_done = any(q != key and self.rules.quest(*q) and c.quest_status(*self.rules.quest(*q)) == "done"
                             for q in R.SUBJOB_QUESTS)
            if status == "done" and not c.subjob_unlocked():
                self._need_subjob_level()
                c.unlocked |= 1
                self.auto("Support jobs unlocked (that quest unlocks them).")
            elif status != "done" and c.subjob_unlocked() and not other_done:
                if c.sjob:
                    self.auto(f"Support job {R.job_word(c.sjob)} cleared.")
                    c.sjob = 0
                c.unlocked &= ~1
                self.auto("Support jobs locked (that quest unlocks them).")
                self._refresh_main_sub()
        lb = {v: k for k, v in R.LIMIT_BREAK.items()}
        lb.update({v: 75 for v in R.LIMIT_BREAK_75_JOB.values()})
        if key in lb and lb[key] <= self.rules.max_level:
            step = lb[key]
            if status == "done" and c.genkai < step:
                prev = max([s for s in self.rules.genkai_steps() if s < step] + [self.rules.initial_cap])
                self._need_level(f"limit_break:{step}", prev,
                                 f"That Limit Break quest needs a job at level {prev} first. Raise a job to {prev} in "
                                 f"this batch, or bypass the requirement.",
                                 f"the Limit Break to {step} needs a job at level {prev}.")
                c.set_quest_bits(*self._quest_id(*key), "done")
                # the 75 quest flagged is the one asked for: BLU/COR/PUP's own, or Shattering Stars for the others
                lbjob = next((j for j, q in R.LIMIT_BREAK_75_JOB.items() if q == key), 1)
                self._raise_genkai(step, lbjob)
            elif status != "done" and c.genkai >= step:
                steps = self.rules.genkai_steps()
                self._lower_genkai(max([s for s in steps if s < step] + [self.rules.initial_cap]))
        c.set_quest_bits(log, qid, status)
        self._ws_follow_quest(log, qid, status == "done")
        self.change(f"Quest '{self._quest_name(log, qid)}' ({R.quest_log_name(log)}) flagged {STATUS_WORDS[status]}"
                    f"{' (its progress variables are cleared)' if status != 'active' else ''}.")
        self._mog_exit(log, qid)

    # ------------------------------------------------------------- spells
    def _learnable_by(self, sid):
        info = self.cat.spells.get(sid)
        if not info:
            return []
        c = self.c
        return [j for j, lvl in info["levels"].items()
                if (c.job_unlocked(j) or j in R.BASE_JOBS) and c.levels.get(j, 0) >= lvl]

    def learn_spell(self, sid):
        sid = int(sid)
        info = self.cat.spells.get(sid)
        if info is None:
            raise EditError(f"Spell {sid} doesn't exist in this world's era.")
        if sid in self.c.spells:
            return
        levels = sorted(info["levels"].items())
        need = ", ".join(f"{R.job_short(j)} {lvl}" for j, lvl in levels)
        name = R.spell_name(sid, R.pretty(info["name"]))
        self._require(f"spell_level:{sid}", self._learnable_by(sid),
                      f"No job of this character can learn {name} yet (needs {need}). Raise a job in "
                      f"this batch, or bypass the requirement.",
                      f"{name} needs {need}.")
        self.c.spells.add(sid)
        self.change(f"Spell '{name}' learned.")
        if info["name"] in R.QUEST_SPELLS:
            self.warn(f"{name} normally comes from a quest or fight, not from leveling.")

    def forget_spell(self, sid):
        sid = int(sid)
        if sid in self.c.spells:
            self.c.spells.discard(sid)
            name = R.spell_name(sid, R.pretty(self.cat.spells.get(sid, {}).get("name", str(sid))))
            self.change(f"Spell '{name}' forgotten.")

    def learn_all(self, scope="all", avatars=False):
        c = self.c
        if scope == "main":
            jobs = {c.mjob}
        elif scope == "main_sub":
            jobs = {c.mjob, c.sjob} - {0}
        elif scope in (None, "", "all"):
            jobs = {j for j in range(1, len(R.JOBS) + 1) if c.job_unlocked(j) or j in R.BASE_JOBS}
        else:                                       # one job, by abbreviation (its own current level)
            job = self._job(scope)
            if not (c.job_unlocked(job) or job in R.BASE_JOBS):
                raise EditError(f"{R.job_word(job)} is locked: unlock it (or set its level) first, in the same batch is fine.")
            jobs = {job}
            scope = "job"
        added = {}
        for sid, info in sorted(self.cat.spells.items()):
            if sid in c.spells or (info["name"] in R.QUEST_SPELLS and not avatars):
                continue
            by = [j for j in self._learnable_by(sid) if j in jobs]
            if by:
                c.spells.add(sid)
                added.setdefault(min(by, key=lambda j: info["levels"][j]), []).append(info["name"])
        total = sum(len(v) for v in added.values())
        what = {"main": "the main job", "main_sub": "main and support job",
                "job": f"{R.job_word(min(jobs))} (level {c.levels.get(min(jobs), 0)})"}.get(scope, "every unlocked job")
        if total:
            per = ", ".join(f"{R.job_short(j)} {len(v)}" for j, v in sorted(added.items()))
            self.change(f"Learned {total} spells available at the current levels of {what} ({per}).")
        else:
            one = scope in ("main", "job")
            self.change(f"No new spells: {what} already {'knows' if one else 'know'} everything "
                        f"{'its level allows' if one else 'their levels allow'}.")

    # ------------------------------------------------------------- skills
    def _skill(self, skill):
        """(id, key, name) of an era combat or magic skill, by id or key."""
        for s in self.rules.era_skills():
            if str(skill) in (str(s[0]), s[1]):
                return s
        raise EditError(f"Unknown skill {skill} (or no job of this world's era has it).")

    def _jobs_held(self):
        c = self.c
        return [j for j in self.rules.era_jobs() if (c.job_unlocked(j) or j in R.BASE_JOBS) and c.levels.get(j, 0) > 0]

    def skill_cap(self, key, jobs=None):
        """(cap, job) the character's jobs allow in a skill: the highest of each job's cap at its level, since skill
        gained on one job stays. (0, None) if none of them has the skill."""
        best = (0, None)
        for j in jobs if jobs is not None else self._jobs_held():
            cap = self.rules.skill_cap(key, j, self.c.levels.get(j, 0))
            if cap > best[0]:
                best = (cap, j)
        return best

    def _put_skill(self, sid, key, level):
        """Sets a combat or magic skill. Its rank column is the main job's rank in it, as the server saves it."""
        old_value, _old_rank = self.c.skills.get(sid, (0, 0))
        rank = R.SKILL_RANKS.index(self.rules.skill_rank(key, self.c.mjob) or "none")
        self.c.skills[sid] = (level * 10, rank)
        return old_value // 10

    def set_skill(self, skill, level):
        sid, key, _name = self._skill(skill)
        name = R.skill_name(key)
        level = int(level)
        if level < 0:
            raise EditError("A skill goes from 0 up.")
        if level == self.c.skill(sid):
            return
        cap, job = self.skill_cap(key)
        if level < self.c.skill(sid):
            pass                                    # lowering is always allowed
        elif job is None:
            have = [R.job_short(j) for j in sorted(self.rules.skill_ranks.get(key, {})) if self.rules.job_in_era(j)]
            raise EditError(f"No job of {self.c.name} has {name} skill ({', '.join(have)} "
                            f"{'has' if len(have) == 1 else 'have'} it): unlock one first, in this batch is fine.")
        elif level > cap:
            raise EditError(f"{name} goes up to {cap} for {self.c.name} ({R.job_word(job)} {self.c.levels[job]} is its "
                            f"best job for it). Raise a job's level in this batch for more.")
        old = self._put_skill(sid, key, level)
        self.change(f"{name} skill {old} -> {level}.")

    def skills_to_cap(self, scope="all"):
        """Raises every skill to what the jobs in scope allow at their current levels (never lowers one)."""
        c = self.c
        if scope == "main":
            jobs, what = [c.mjob], f"the main job ({R.job_word(c.mjob)} {c.levels.get(c.mjob, 0)})"
        elif scope in (None, "", "all"):
            jobs, what = self._jobs_held(), "every unlocked job"
        else:
            job = self._job(scope)
            if not (c.job_unlocked(job) or job in R.BASE_JOBS):
                raise EditError(f"{R.job_word(job)} is locked: unlock it (or set its level) first, in the same batch is fine.")
            jobs, what = [job], f"{R.job_word(job)} {c.levels.get(job, 0)}"
        raised = []
        for sid, key, _name in self.rules.era_skills():
            cap, _job = self.skill_cap(key, jobs)
            if cap > c.skill(sid):
                self._put_skill(sid, key, cap)
                raised.append(f"{R.skill_name(key)} {cap}")
        if raised:
            self.change(f"Raised {len(raised)} skill{'s' if len(raised) > 1 else ''} to the cap of {what}: {', '.join(raised)}.")
        else:
            self.change(f"No skill to raise: every skill is already at the cap of {what}.")

    @staticmethod
    def craft_rank_for(level):
        """The guild rank a craft level sits in: Amateur up to 10, Recruit 11-20 ... Veteran 91-100."""
        return max(0, -(-level // 10) - 1)

    def set_craft(self, craft, level):
        names = dict(R.CRAFTS)
        sid = int(craft) if str(craft).isdigit() else next((i for i, n in R.CRAFTS if n.lower() == str(craft).lower()), None)
        if sid not in names:
            raise EditError(f"Unknown craft {craft}.")
        level = int(level)
        if not 0 <= level <= R.CRAFT_MAX:
            raise EditError(f"A craft goes from 0 to {R.CRAFT_MAX} ({R.craft_rank_label(9)}) in this era.")
        c = self.c
        rank = self.craft_rank_for(level)
        old_value, old_rank = c.skills.get(sid, (0, 0))
        if (old_value // 10, old_rank) == (level, rank):
            return
        if sid in R.SPECIALIZED_CRAFTS:
            common = self.rules.craft_common_cap
            used = sum(max(0, (level * 10 if s == sid else c.skills.get(s, (0, 0))[0]) - common) for s in R.SPECIALIZED_CRAFTS)
            if used > self.rules.craft_specialization_points:
                raise EditError(f"Crafts above level {common // 10} share {self.rules.craft_specialization_points // 10} "
                                f"levels in this world (map.lua CRAFT_SPECIALIZATION_POINTS): {R.craft_name(sid)} {level} would "
                                f"need {used // 10}. Lower another craft first.")
        c.skills[sid] = (level * 10, rank)
        self.change(f"{R.craft_name(sid)} {old_value // 10} ({R.craft_rank_label(old_rank)}) -> {level} ({R.craft_rank_label(rank)}).")

    # ------------------------------------------------------------- weapon skills (quests that teach one)
    def _ws_row(self, ws):
        for row in self.rules.ws_quests:
            if str(ws) in (str(row[0]), row[1]):
                return row
        raise EditError(f"No quest of this world's era teaches weapon skill {ws}.")

    def _ws_follow_quest(self, log, qid, done):
        """A weapon skill quest flagged (un)done teaches (forgets) its weapon skill, as finishing it does."""
        for ws, name, where in self.rules.ws_quests:
            if where == (log, qid) and self.c.ws_learned(ws) != done:
                self.c.set_ws(ws, done)
                self.auto(f"Weapon skill {self.rules.ws_name(name)} {'learned' if done else 'forgotten'} (its quest teaches it).")

    def set_weaponskill(self, ws, on):
        ws, name, (log, qid) = self._ws_row(ws)
        on = bool(on)
        if self.c.ws_learned(ws) == on:
            return
        self.c.set_ws(ws, on)
        self.change(f"Weapon skill {self.rules.ws_name(name)} {'learned' if on else 'forgotten'}.")
        status = self.c.quest_status(log, qid)
        if (on and status != "done") or (not on and status == "done"):
            self.c.set_quest_bits(log, qid, "done" if on else "none")
            self.auto(f"Quest '{self._quest_name(log, qid)}' flagged {'complete' if on else 'not started'} "
                      f"(it teaches {self.rules.ws_name(name)}).")

    # ------------------------------------------------------------- Home Points and Survival Guides
    def set_home_point(self, point, on):
        names = dict(self.rules.home_points)
        points = list(names) if point == "all" else [int(point)]
        if any(p not in names for p in points):
            raise EditError(f"There is no Home Point {point} in this world's era.")
        changed = [p for p in points if self.c.tele_has(self.c.homepoints, p % 32, p // 32) != bool(on)]
        for p in changed:
            self.c.tele_set(self.c.homepoints, p % 32, p // 32, bool(on))
        if changed:
            every = point == "all" and len(changed) > 3
            what = "all era Home Points" if every else ", ".join(self.rules.home_point_name(p) for p in changed)
            self.change(f"Home Point warp{'s' if len(changed) > 1 else ''} {'registered' if on else 'unregistered'}: {what}.")

    def set_survival_guide(self, guide, on):
        names = {f"{s}:{b}": n for s, b, n in self.rules.survival_guides}
        keys = list(names) if guide == "all" else [str(guide)]
        if any(k not in names for k in keys):
            raise EditError(f"There is no Survival Guide {guide} in this world's era.")
        changed = []
        for k in keys:
            s, b = (int(x) for x in k.split(":"))
            if self.c.tele_has(self.c.survivals, b, s) != bool(on):
                self.c.tele_set(self.c.survivals, b, s, bool(on))
                changed.append(self.rules.survival_guide_name(s, b))
        if changed:
            every = guide == "all" and len(changed) > 3
            what = "all era Survival Guides" if every else ", ".join(changed)
            self.change(f"Survival Guide{'s' if len(changed) > 1 else ''} {'registered' if on else 'unregistered'}: {what}.")

    # ------------------------------------------------------------- automaton attachments
    def set_attachment(self, item, on):
        names = self.rules.attachments
        if not self.rules.eras.get("TOAU"):
            raise EditError("Automatons came with Treasures of Aht Urhgan, which is off in this world.")
        items = list(names) if item == "all" else [int(item)]
        if any(i not in names for i in items):
            raise EditError(f"There is no attachment {item} in this world's era.")
        if on:
            self._require("pup_unlocked", self.c.job_unlocked(18),
                          f"{self.c.name} isn't a {R.job_name(18)} yet: attachments are unlocked by trading them as one. "
                          f"Unlock {R.job_word(18)} in this batch, or bypass the requirement.",
                          f"attachments are unlocked by a {R.job_name(18)}.")
        changed = [i for i in items if self.c.attach_has(i) != bool(on)]
        for i in changed:
            self.c.attach_set(i, bool(on))
        if changed:
            every = item == "all" and len(changed) > 3
            what = f"all {len(changed)}" if every else ", ".join(self.rules.attachment_name(i) for i in changed)
            self.change(f"Automaton attachment{'s' if len(changed) > 1 else ''} {'unlocked' if on else 'locked'}: {what}.")

    # ------------------------------------------------------------- assaults
    def set_assault(self, mission, on):
        """Flags an assault cleared (or not), as completeAssault does. The order in hand (current) is left as it is."""
        if not self.rules.eras.get("TOAU"):
            raise EditError("Assaults came with Treasures of Aht Urhgan, which is off in this world.")
        names = {i: n for i, n, _a in self.rules.assaults}
        ids = list(names) if mission == "all" else [int(mission)]
        if any(i not in names for i in ids):
            raise EditError(f"There is no assault {mission}.")
        changed = [i for i in ids if self.c.assault_done(i) != bool(on)]
        for i in changed:
            self.c.assault[2 + i] = 1 if on else 0
        if changed:
            what = f"all {len(changed)}" if mission == "all" and len(changed) > 3 else ", ".join(names[i] for i in changed)
            self.change(f"Assault{'s' if len(changed) > 1 else ''} {'cleared' if on else 'not cleared'}: {what}.")

    # ------------------------------------------------------------- points
    def set_points(self, column, amount):
        info = {p[0]: p for p in R.POINTS if self.rules.eras.get(p[2], False)}
        if column not in info:
            raise EditError(f"{column} isn't a point balance of this world's era.")
        amount = int(amount)
        if not 0 <= amount <= R.POINTS_MAX:
            raise EditError(f"Points go from 0 to {R.POINTS_MAX:,}.")
        if amount != self.c.points[column]:
            self.change(f"{R.point_name(column)} {self.c.points[column]:,} -> {amount:,}.")
            self.c.points[column] = amount

    # ------------------------------------------------------------- where the character is, nation
    def send_home(self):
        c = self.c
        zone, rot, x, y, z = c.home
        if not zone:
            raise EditError(f"{c.name} has no home point set yet.")
        new = (zone, zone, rot, x, y, z, 0, 0)        # pos_zone, pos_prevzone, rot, x, y, z, moghouse, boundary
        if c.pos != new:
            c.pos = new
            self.change(f"{c.name} goes back to its home point (zone {zone}), as returning home after a KO would.")

    def set_nation(self, nation):
        nation = int(nation)
        c = self.c
        if not 0 <= nation <= 2:
            raise EditError(f"A nation is {R.nation_name(0)}, {R.nation_name(1)} or {R.nation_name(2)}.")
        if nation == c.nation:
            return
        old = c.nation
        busy = 0 <= old <= 2 and (c.mission_current(old) != R.MISSION_NONE or c.mission_status(old) != 0)
        self._require("nation_mission", not busy,
                      f"{c.name} has a {R.nation_name(old)} mission under way: the game changes allegiance only between "
                      f"missions. Finish or reset it in Missions, or bypass the requirement.",
                      "allegiance changes only between missions.")
        c.nation = nation
        cost = {1: 40000, 2: 12000, 3: 4000}.get(c.ranks[nation], 0)
        self.change(f"Allegiance {R.nation_name(old) if 0 <= old <= 2 else '?'} -> {R.nation_name(nation)}"
                    f"{f' (the game charges {cost:,} gil at that rank; not charged here)' if cost else ''}.")
        if c.rank_points:
            c.rank_points = 0
            self.auto("Rank points reset to 0, as a change of allegiance does.")
        for ki in self.rules.ef_insignias:
            if c.has_key_item(ki):
                c.set_key_item(ki, False)
                self.auto(f"Key item '{self.rules.key_item_name(ki)}' taken away (insignias end with the allegiance).")

    # ------------------------------------------------------------- missions
    def _mission_log(self, log):
        log = int(log)
        if log not in self.rules.missions:
            raise EditError(f"Mission log {log} is not in this world's era (or not editable here).")
        if log <= 2 and log != self.c.nation:
            raise EditError(f"{self.c.name} serves {R.nation_name(self.c.nation) if 0 <= self.c.nation <= 2 else 'no nation'}: "
                            f"only its own nation's missions can be done. Change allegiance first.")
        return log, mission_steps(self.rules, log)

    def mission_progress(self, log):
        """How many missions of the log are done in a row from the first."""
        steps = mission_steps(self.rules, log)
        return next((i for i, m in enumerate(steps) if not self.c.mission_done(log, m["id"])), len(steps))

    def set_missions(self, log, done):
        log, steps = self._mission_log(log)
        done = int(done)
        if not 0 <= done <= len(steps):
            raise EditError(f"That log has {len(steps)} missions.")
        c = self.c
        logname = self.rules.mission_log_name(log)
        changed = []
        for i, m in enumerate(steps):
            want = i < done
            if c.mission_done(log, m["id"]) != want:
                if log != R.COP_LOG:        # CoP's follow its current mission, set below
                    c.set_mission_done(log, m["id"], want)
                c.clear_var_prefixes.add(f"Mission[{log}][{m['id']}]")
                changed.append(m)
        if log <= 2:                       # the nation's sub-missions (2-3 journeys) follow their main mission
            for m in self.rules.missions[log]:
                if m not in steps and c.mission_done(log, m["id"]):
                    c.set_mission_done(log, m["id"], False)
        if log == R.COP_LOG:                # 0: not begun (Ancient Flames Beckon starts at Lower Delkfutt's Tower)
            nxt = 0 if done == 0 else self.rules.cop_end if done >= len(steps) else steps[done]["id"]
        else:
            nxt = R.MISSION_NONE if log <= 2 or done >= len(steps) else steps[done]["id"]
        if not changed and c.mission_current(log) == nxt:
            return
        last = f"{steps[done - 1]['number']} {self.rules.mission_name(log, steps[done - 1])}" if done else "none"
        self.change(f"{logname} missions: done through {last} ({done} of {len(steps)}; their progress variables are cleared).")
        if c.mission_current(log) != nxt:
            c.set_mission_current(log, nxt)
            self.auto("No nation mission under way: take the next one from a gate guard." if log <= 2 else
                      f"Current mission: {steps[done]['number']} {self.rules.mission_name(log, steps[done])}."
                      if done < len(steps) else "Current mission: none, the story is done.")
        for m in steps[:done]:
            if m["title"]:
                self._title(m["title"], f" ({self.rules.mission_name(log, m)})")
        if log <= 2:
            rank = max([m["rank"] for m in steps[:done] if m["rank"]] + [1])
            if c.ranks[log] != rank:
                self.auto(f"{R.nation_name(log)} rank {c.ranks[log]} -> {rank} (it comes with those missions).")
                c.ranks[log] = rank
                if c.rank_points:
                    c.rank_points = 0
                    self.auto("Rank points reset to 0.")
        # key items, as the world's own !skipmissions hands them out: what the missions marked done now give, less
        # what a done mission takes back (ToA's mercenary badge stays; its Supplies Package is used up at once)
        now_done = [m for m in changed if c.mission_done(log, m["id"])]
        taken = {n for m in steps[:done] for n in m["takes"]}
        badge = any(c.has_key_item(ki) for n, ki in self.rules.key_items.items() if n.endswith("_WILDCAT_BADGE"))
        for m in now_done:
            for name in m["gives"]:
                if name in taken or (badge and name.endswith("_WILDCAT_BADGE")):
                    continue                 # a later badge already stands for the mercenary rank
                self._ki(name, True, f" ({m['name']})")
        # and what they used up goes, as finishing them takes it (else ToA's Supplies Package past Immortal Sentries
        # keeps every staging point's portal shut, with no one left to hand it to)
        last = {}
        for m in steps[:done]:
            last.update({n: m for n in m["gives"]})
            last.update({n: m for n in m["takes"]})
        for m in now_done:
            for name in m["takes"]:
                if last.get(name) is m:
                    self._ki(name, False, f" ({m['name']} uses it up)")
        if any(m["gives"] for m in changed if m not in now_done):
            self.warn("Key items from the missions marked not done are not taken back: take the ones you don't want "
                      "in Key Items.")

    # ------------------------------------------------------------- merits
    def _merit(self, mid):
        for cat in self.rules.merit_categories:
            for m in cat["merits"]:
                if int(mid) == m["id"]:
                    return cat, m
        raise EditError(f"Merit {mid} is not in this world's era.")

    def _merit_level_text(self):
        """The refusal and label of the 'merit points come at the level cap' requirement."""
        top = self.rules.max_level
        return (f"Merit points are earned at level {top}: no job of {self.c.name} is there yet. "
                f"Raise one in this batch, or bypass the requirement.",
                f"merit points come at level {top}.")

    def set_merit(self, mid, upgrades):
        cat, m = self._merit(mid)
        n = int(upgrades)
        c = self.c
        name = self.rules.merit_label(m)
        if n == c.merits.get(m["id"], 0):
            return
        if not 0 <= n <= m["max"]:
            raise EditError(f"{name} goes from 0 to {m['max']} upgrades in this era.")
        used = sum(c.merits.get(x["id"], 0) for x in cat["merits"] if x["id"] != m["id"]) + n
        if used > cat["max"]:
            group = self.rules.merit_category_label(cat)
            raise EditError(f"The {group} merits share {cat['max']} upgrades in this era: {name} {n} "
                            f"would make {used}. Lower another one first.")
        if n > c.merits.get(m["id"], 0):
            self._need_level("merit_level", self.rules.max_level, *self._merit_level_text())
        self.change(f"Merit {name}: {c.merits.get(m['id'], 0)} -> {n} upgrade{'s' if n != 1 else ''}"
                    f"{' (the merit points it costs are not taken)' if n > c.merits.get(m['id'], 0) else ''}.")
        if n:
            c.merits[m["id"]] = n
        else:
            c.merits.pop(m["id"], None)

    def set_merit_points(self, points):
        points = int(points)
        cap = self.rules.max_merit_points
        if not 0 <= points <= cap:
            raise EditError(f"Unspent merit points go from 0 to {cap} in this world (map.lua MAX_MERIT_POINTS).")
        if points != self.c.merit_points:
            if points > self.c.merit_points:
                self._need_level("merit_level", self.rules.max_level, *self._merit_level_text())
            self.change(f"Unspent merit points {self.c.merit_points} -> {points}.")
            self.c.merit_points = points

    # ------------------------------------------------------------- items and gil
    def set_gil(self, amount):
        amount = int(amount)
        if not 0 <= amount <= R.GIL_MAX:
            raise EditError(f"Gil goes from 0 to {R.GIL_MAX:,}.")
        if amount != self.c.gil:
            self.change(f"Gil {self.c.gil:,} -> {amount:,}.")
            self.c.gil = amount

    def _holds(self, itemid):
        """In a bag, or waiting in the delivery box (where a Rare one couldn't be taken out)."""
        return (any(r["item"] == itemid for r in self.c.items.values())
                or any(d["box"] == R.DELIVERY_IN and d["item"] == itemid for d in self.c.delivery))

    # ------------------------------------------------------------- the delivery box
    def delivery_send(self, itemid, qty, sender=None):
        """Items (or gil) into the incoming delivery box, as mail from `sender`, the way the launcher sends them."""
        c = self.c
        sender = str(sender or "").strip() or R.DELIVERY_SENDER
        if not SENDER_NAME.match(sender):
            raise EditError("A sender's name is 1-15 letters, digits, spaces, ' or -.")
        qty = int(qty)
        self._delivery_tidy()
        shown_before = sum(1 for d in c.delivery if d["box"] == R.DELIVERY_IN)
        if str(itemid).lower() in ("gil", str(R.GIL_ITEM)):
            if not 1 <= qty <= R.GIL_MAX:
                raise EditError(f"Send 1 to {R.GIL_MAX:,} gil.")
            self._delivery_fits(1)
            c.delivery.append({"box": R.DELIVERY_IN, "slot": None, "item": R.GIL_ITEM, "qty": qty, "senderid": 0,
                               "sender": sender, "extra": None, "new": True})
            self.change(f"{qty:,} gil sent to the delivery box, from {sender}.")
            stacks = 1
        else:
            item = self.cat.item(self.conn, itemid)
            if item is None:
                raise EditError(f"There is no item {itemid}.")
            name = R.item_name(item["id"], R.pretty(item["name"]))
            why = item_refusal(self.rules, item)
            if why:
                currency = _is_currency(item)          # (item_refusal's first reason)
                raise EditError(f"{name} can't be sent: "
                                f"{'it is a currency (send gil instead)' if currency else why}.")
            if qty < 1:
                raise EditError("Send at least one.")
            if item["flags"] & R.ITEM_FLAG_RARE:
                have = self._holds(item["id"])
                self._require(f"rare:{item['id']}", qty == 1 and not have,
                              f"{name} is Rare: a character can hold only one"
                              f"{f' and {c.name} already has one (or one waits in the box)' if have else ''}. The game "
                              f"won't hand out a second from the box. Bypass the requirement to send it anyway.",
                              f"{name} is Rare (a character normally holds only one).")
            stack = item["stack"]
            stacks = -(-qty // stack)
            if stacks > R.DELIVERY_MAX_STACKS:
                raise EditError(f"That's {stacks} stacks of {name}: send at most {R.DELIVERY_MAX_STACKS} at a time.")
            self._delivery_fits(stacks)
            charges = self.cat.charges.get(item["id"])
            left = qty
            while left > 0:
                put = min(stack, left)
                extra = bytearray(24)
                if charges:
                    extra[1] = min(255, charges)
                c.delivery.append({"box": R.DELIVERY_IN, "slot": None, "item": item["id"], "qty": put, "senderid": 0,
                                   "sender": sender, "extra": bytes(extra), "new": True})
                left -= put
            self.change(f"{qty} x {name} sent to the delivery box, from {sender}"
                        f"{f' ({stacks} stacks)' if stacks > 1 else ''}.")
            if item["flags"] & R.ITEM_FLAG_EX:
                self.warn(f"{name} is Ex: it can't be traded away again.")
        if shown_before + stacks > R.DELIVERY_SHOWN and not getattr(self, "_box_noted", False):
            self._box_noted = True
            self.auto(f"The delivery box shows {R.DELIVERY_SHOWN} at a time: the rest wait and move up as the box empties.")

    def _sender_warning(self, row):
        """The warning for a delivery that came from a character of this world."""
        self.warn(f"{row['sender'] or 'The sender'} is a character of this world: their own outgoing box may still "
                  f"list it as sent.")

    def delivery_remove(self, slot):
        row = next((d for d in self.c.delivery if d["box"] == R.DELIVERY_IN and d.get("orig") == int(slot)), None)
        if row is None:
            return
        self.c.delivery.remove(row)
        self._delivery_tidy()
        if row["item"] == R.GIL_ITEM:
            what = f"{row['qty']:,} gil"
        else:
            item = self.cat.item(self.conn, row["item"])
            name = R.item_name(row["item"], R.pretty(item["name"])) if item else row["item"]
            what = f"{row['qty']} x {name}"
        self.change(f"{what} from {row['sender'] or 'someone'} taken out of the delivery box (gone, not put in a bag).")
        if row["senderid"]:
            self._sender_warning(row)

    def _delivery_what(self, row):
        if row["item"] == R.GIL_ITEM:
            return f"{row['qty']:,} gil"
        item = self.cat.item(self.conn, row["item"])
        name = R.item_name(row["item"], R.pretty(item["name"])) if item else row["item"]
        return f"{row['qty']} x {name}"

    def _delivery_incoming(self):
        """What waits in the incoming box (not what this batch sends), shown first, then in the order it waits."""
        return sorted((d for d in self.c.delivery if d["box"] == R.DELIVERY_IN and not d.get("new")), key=lambda d: d["slot"])

    def _delivery_bag(self, container):
        container = int(container)
        if container not in R.CONTAINERS:
            raise EditError("Pick one of the character's bags.")
        if self.c.bag_sizes.get(container, 0) <= 0:
            raise EditError(self._no_bag_text(container))
        return container

    def _no_bag_text(self, container):
        return f"{self.c.name} has no {R.container_name(container)} (it isn't open for this character)."

    def _delivery_rare_held(self, row):
        """The item's name, if it is Rare and the character holds one in a bag already."""
        if row["item"] == R.GIL_ITEM:
            return None
        item = self.cat.item(self.conn, row["item"])
        if item and item["flags"] & R.ITEM_FLAG_RARE and any(r["item"] == row["item"] for r in self.c.items.values()):
            return R.item_name(row["item"], R.pretty(item["name"]))
        return None

    def _delivery_put(self, row, container):
        """Puts a delivery in the bag (gil: in the character's gil), as the game does when it is taken out: with its
        charges and other extra data, topping up a plain stack first. Returns why it can't (None: done)."""
        c = self.c
        if row["item"] == R.GIL_ITEM:
            if c.gil + row["qty"] > R.GIL_MAX:
                return f"{c.name} would go past {R.GIL_MAX:,} gil"
            c.gil += row["qty"]
            return None
        item = self.cat.item(self.conn, row["item"])
        stack = item["stack"] if item else 1
        extra = bytes(row.get("extra") or b"").ljust(24, b"\0")[:24]
        tops, left = [], row["qty"]
        if stack > 1 and not any(extra):
            for (loc, _), r in sorted(c.items.items()):
                if loc == container and r["item"] == row["item"] and r["qty"] < stack and not any(r["extra"] or b""):
                    put = min(stack - r["qty"], left)
                    tops.append((r, put))
                    left -= put
                    if not left:
                        break
        slot = None
        if left:
            used = {s for (loc, s) in c.items if loc == container} | ({0} if container == 0 else set())
            slot = next((s for s in range(1, c.bag_sizes.get(container, 0) + 1) if s not in used), None)
            if slot is None:
                return f"the {R.container_name(container)} is full"
        for r, put in tops:
            r["qty"] += put
        if slot is not None:
            c.items[(container, slot)] = {"item": row["item"], "qty": left, "extra": extra}
        return None

    def delivery_collect(self, slot, container=0):
        """Takes one delivery out of the box into a bag (gil: into the character's gil), as the game would."""
        c = self.c
        row = next((d for d in c.delivery if d["box"] == R.DELIVERY_IN and d.get("orig") == int(slot) and not d.get("new")), None)
        if row is None:
            return
        container = self._delivery_bag(container)
        what = self._delivery_what(row)
        rare = self._delivery_rare_held(row)
        if rare:
            self._require(f"rare:{row['item']}", False,
                          f"{rare} is Rare and {c.name} already has one: the game won't hand out a second. Bypass the "
                          f"requirement to collect it anyway.",
                          f"{rare} is Rare (a character normally holds only one).")
        why = self._delivery_put(row, container)
        if why:
            raise EditError(f"{what} can't be collected: {why}.")
        c.delivery.remove(row)
        self._delivery_tidy()
        gil = row["item"] == R.GIL_ITEM
        self.change(f"{what} from {row['sender'] or 'someone'} collected from the delivery box into "
                    f"{f'the gil ({c.gil:,} now)' if gil else 'the ' + R.container_name(container)}.")
        if row["senderid"]:
            self._sender_warning(row)

    def delivery_collect_all(self, container=0, slots=None):
        """Takes every delivery (or those numbered in `slots`) out of the box, as far as there is room. What doesn't fit,
        or a second Rare one, stays in the box."""
        c = self.c
        container = self._delivery_bag(container)
        rows = self._delivery_incoming()
        if slots is not None:
            want = {int(s) for s in slots}
            rows = [d for d in rows if d["orig"] in want]
        got, gil, stays, rares, by_char = 0, 0, {}, [], False
        for row in rows:
            rare = self._delivery_rare_held(row)
            if rare:
                rares.append(rare)
                continue
            why = self._delivery_put(row, container)
            if why:
                stays[why] = stays.get(why, 0) + 1
                continue
            c.delivery.remove(row)
            got += 1
            gil += row["qty"] if row["item"] == R.GIL_ITEM else 0
            by_char = by_char or bool(row["senderid"])
        if got:
            self._delivery_tidy()
            self.change(f"{got} deliver{'ies' if got != 1 else 'y'} collected from the delivery box into the "
                        f"{R.container_name(container)}{f' ({gil:,} gil of it into the gil, {c.gil:,} now)' if gil else ''}.")
        for why, n in stays.items():
            self.warn(f"{n} deliver{'ies' if n != 1 else 'y'} stay in the delivery box: {why}.")
        if rares:
            self.warn(f"Stays in the delivery box (Rare, and {c.name} already has one): {', '.join(sorted(set(rares)))}.")
        if by_char:
            self.warn(self._from_chars_text())

    def delivery_remove_all(self, slots=None):
        """Deletes every delivery (or those numbered in `slots`) from the box, without putting them anywhere."""
        c = self.c
        rows = self._delivery_incoming()
        if slots is not None:
            want = {int(s) for s in slots}
            rows = [d for d in rows if d["orig"] in want]
        if not rows:
            return
        for d in rows:
            c.delivery.remove(d)
        self._delivery_tidy()
        gil = sum(d["qty"] for d in rows if d["item"] == R.GIL_ITEM)
        self.change(f"{len(rows)} deliver{'ies' if len(rows) != 1 else 'y'} taken out of the delivery box (gone, not put "
                    f"in a bag){f', {gil:,} gil among them' if gil else ''}.")
        if any(d["senderid"] for d in rows):
            self.warn(self._from_chars_text())

    @staticmethod
    def _from_chars_text():
        return "Some of it came from characters of this world: their own outgoing boxes may still list it as sent."

    def _delivery_tidy(self, quiet=False):
        """Numbers what waits behind the 8 shown from 8 up again, with no gaps. The server's trigger numbers each new
        delivery one past the highest, so while the box stays full the numbers only climb, and the server reads them as
        one byte: past 255 a waiting row can't be moved up or taken out. Returns (renumbered, waiting)."""
        waiting = sorted((d for d in self.c.delivery if d["box"] == R.DELIVERY_IN and not d.get("new")
                          and d["slot"] >= R.DELIVERY_SHOWN), key=lambda d: d["slot"])
        moved, unreadable = 0, False
        for n, d in enumerate(waiting):
            if d["slot"] != R.DELIVERY_SHOWN + n:
                unreadable = unreadable or d["slot"] > R.DELIVERY_SLOT_MAX
                d["slot"] = R.DELIVERY_SHOWN + n
                moved += 1
        if unreadable and not quiet and not getattr(self, "_tidy_noted", False):     # closing up after a take: said nothing
            self._tidy_noted = True
            self.auto(f"The {len(waiting)} item{'s' if len(waiting) != 1 else ''} waiting in the delivery box renumbered "
                      f"from {R.DELIVERY_SHOWN} up (the server can read only up to {R.DELIVERY_SLOT_MAX}).")
        return moved, len(waiting)

    def _delivery_fits(self, rows):
        """Refuses a send that would number a delivery past what the server reads. Its trigger puts each new row one
        past the highest (8 at the least), after the editor's renumbering and removals are written."""
        incoming = [d for d in self.c.delivery if d["box"] == R.DELIVERY_IN]
        top = max([R.DELIVERY_SHOWN - 1] + [d["slot"] for d in incoming if not d.get("new")])
        room = R.DELIVERY_SLOT_MAX - top - sum(1 for d in incoming if d.get("new"))
        if rows > room:
            if room <= 0:
                raise EditError(f"The delivery box has no room left: the server reads its numbers only up to "
                                f"{R.DELIVERY_SLOT_MAX}. Collect the auction gil or take items out first.")
            raise EditError(f"That's {rows} deliveries, and the box has room for {room} more (the server reads its "
                            f"numbers only up to {R.DELIVERY_SLOT_MAX}). Send less, or collect the auction gil or take "
                            f"items out first.")

    def _delivery_still_too_many(self):
        last = max((d["slot"] for d in self.c.delivery if d["box"] == R.DELIVERY_IN and not d.get("new")), default=0)
        if last > R.DELIVERY_SLOT_MAX:
            self.warn(f"Even renumbered, {last - R.DELIVERY_SLOT_MAX} waiting item(s) are numbered past "
                      f"{R.DELIVERY_SLOT_MAX}, where the server can't read them: collect the auction gil or take "
                      f"items out to make room.")

    def delivery_renumber(self):
        moved, waiting = self._delivery_tidy(quiet=True)
        if moved:
            self.change(f"Delivery box renumbered: the {waiting} waiting item{'s' if waiting != 1 else ''} now go from "
                        f"{R.DELIVERY_SHOWN} to {R.DELIVERY_SHOWN + waiting - 1}.")
            self._delivery_still_too_many()

    def delivery_collect_gil(self):
        """The gil waiting in the box (auction house sales, mostly) straight into the character's gil."""
        c = self.c
        rows = [d for d in c.delivery if d["box"] == R.DELIVERY_IN and d["item"] == R.GIL_ITEM and not d.get("new")]
        if not rows:
            return
        total = sum(d["qty"] for d in rows)
        if c.gil + total > R.GIL_MAX:
            raise EditError(f"That's {total:,} gil, and {c.name} would go past {R.GIL_MAX:,}. Spend or lower the gil first.")
        for d in rows:
            c.delivery.remove(d)
        old = c.gil
        c.gil += total
        self.change(f"{total:,} gil from {len(rows)} deliver{'ies' if len(rows) != 1 else 'y'} (auction sales) collected "
                    f"from the delivery box: gil {old:,} -> {c.gil:,}.")
        self._delivery_tidy()
        self._delivery_still_too_many()

    def add_item(self, itemid, qty, container):
        container, qty = int(container), int(qty)
        if container not in R.CONTAINERS:
            raise EditError("Pick one of the character's bags.")
        label = R.container_name(container)
        size = self.c.bag_sizes.get(container, 0)
        if size <= 0:
            raise EditError(self._no_bag_text(container))
        item = self.cat.item(self.conn, itemid)
        if item is None:
            raise EditError(f"There is no item {itemid}.")
        name = R.item_name(item["id"], R.pretty(item["name"]))
        why = item_refusal(self.rules, item)
        if why:
            raise EditError(f"{name} can't be given: {why}.")
        if qty < 1:
            raise EditError("Give at least one.")
        if item["flags"] & R.ITEM_FLAG_RARE:
            have = self._holds(item["id"])
            self._require(f"rare:{item['id']}", qty == 1 and not have,
                          f"{name} is Rare: a character can hold only one"
                          f"{f' and {self.c.name} already has one' if have else ''}. Bypass the requirement to hold more.",
                          f"{name} is Rare (a character normally holds only one).")
        stack = item["stack"]
        left = qty
        rows = self.c.items
        # top up stacks already in that bag
        if stack > 1:
            for (loc, slot), r in sorted(rows.items()):
                if loc == container and r["item"] == item["id"] and r["qty"] < stack and not any(r["extra"] or b""):
                    put = min(stack - r["qty"], left)
                    r["qty"] += put
                    left -= put
                    if not left:
                        break
        used = {slot for (loc, slot) in rows if loc == container} | ({0} if container == 0 else set())
        free = [s for s in range(1, size + 1) if s not in used]
        need = -(-left // stack)
        if need > len(free):
            raise EditError(f"Not enough room in the {label}: {need} free slot(s) needed, {len(free)} free.")
        charges = self.cat.charges.get(item["id"])
        for slot in free[:need]:
            put = min(stack, left)
            extra = bytearray(24)
            if charges:
                extra[1] = min(255, charges)          # a usable item starts with its charges (byte 1)
            rows[(container, slot)] = {"item": item["id"], "qty": put, "extra": bytes(extra)}
            left -= put
        self.change(f"{qty} x {name} put in the {label}.")
        if item["flags"] & R.ITEM_FLAG_EX:
            self.warn(f"{name} is Ex: it can't be traded away again.")

    def remove_item(self, container, slot):
        key = (int(container), int(slot))
        row = self.c.items.get(key)
        if row is None:
            return
        for eslot, where in list(self.c.equip.items()):
            if where == key:
                self._unequip(eslot, "it is being removed")
        del self.c.items[key]
        item = self.cat.item(self.conn, row["item"])
        name = R.item_name(row["item"], R.pretty(item["name"])) if item else row["item"]
        self.change(f"{row['qty']} x {name} removed from the {R.container_name(key[0])}.")

    def _unequip(self, eslot, why):
        """Takes off the gear in a slot; why: the reason, in the editor's language."""
        c = self.c
        if eslot in c.equip:
            del c.equip[eslot]
            if eslot in R.EQUIP_LOOK:
                col, empty = R.EQUIP_LOOK[eslot]
                c.look[col] = empty
            known = 0 <= eslot < len(R.EQUIP_SLOTS)
            slot = R.EQUIP_SLOTS[eslot] if known else f"slot {eslot}"
            slot = i18n.game(slot[:1].upper() + slot[1:], EQUIP_SLOTS_JA[eslot] if known else slot)
            self.auto(f"{slot} gear taken off ({why}).")

    def check_gear(self):
        """Takes off what the main job and level can no longer wear (as the server would at login)."""
        c = self.c
        for eslot, where in sorted(c.equip.items()):
            row = c.items.get(where)
            if row is None:
                self._unequip(eslot, "the item is gone")
                continue
            item = self.cat.item(self.conn, row["item"])
            if item is None or item["level"] is None:
                continue
            name = R.item_name(item["id"], R.pretty(item["name"]))
            if item["jobs"] is not None and not item["jobs"] >> (c.mjob - 1) & 1:
                self._unequip(eslot, f"{R.job_word(c.mjob)} can't wear {name}")
            elif item["level"] > c.mlvl:
                self._unequip(eslot, f"{name} needs level {item['level']}")

    # ------------------------------------------------------------- fame, key items, titles
    def set_fame(self, area, level=None, points=None):
        col = next((a[2] for a in R.FAME_AREAS if a[0] == area), None)
        if col is None:
            areas = [R.fame_area_name(a[0]) for a in R.FAME_AREAS]
            raise EditError(f"Fame can be set for {', '.join(areas[:-1])} and {areas[-1]} ({R.fame_area_name('Jeuno')} "
                            f"and {R.fame_area_name('Selbina/Rabao')} follow from the three nations).")
        if points is None:
            level = int(level)
            if not 1 <= level <= 9:
                raise EditError("Fame levels go from 1 to 9.")
            if self.rules.fame_level(self.c.fame[col]) == level:
                return
            points = self.rules.fame_points[level - 1]
        points = int(points)
        if not 0 <= points <= 1000:
            raise EditError("Fame points go from 0 to 1000 here.")
        if points != self.c.fame[col]:
            label = R.fame_area_name(next(a[0] for a in R.FAME_AREAS if a[2] == col))
            self.change(f"{label} fame {self.c.fame[col]} -> {points} points (level {self.rules.fame_level(points)}).")
            self.c.fame[col] = points

    def set_key_item(self, ki, on):
        ki = int(ki)
        if ki not in self.rules.key_item_names:
            raise EditError(f"Unknown key item {ki}.")
        if self.c.has_key_item(ki) != bool(on):
            self.c.set_key_item(ki, bool(on))
            self.change(f"Key item '{self.rules.key_item_name(ki)}' {'given' if on else 'taken away'}.")

    def set_title(self, t, current=False):
        t = int(t)
        if t and t not in self.rules.title_names:
            raise EditError(f"Unknown title {t}.")
        name = i18n.name("titles", t, R.pretty(self.rules.title_names.get(t, "none")))
        if t and not self.c.has_title(t):
            self.c.set_title_bit(t)
            self.change(f"Title '{name}' earned.")
        if current and self.c.title != t:
            self.c.title = t
            self.change(f"Shown title set to '{name}'.")

    # ------------------------------------------------------------- feature unlocks
    def _set_bag_size(self, loc, size, auto=False):
        """Resizes a bag; refuses to cut off slots that hold items (the server would lose them)."""
        c = self.c
        old = c.bag_sizes.get(loc, 0)
        if size == old:
            return
        label = R.container_name(loc)
        cut = sorted(slot for (l, slot) in c.items if l == loc and slot > size)
        if cut:
            raise EditError(f"The {label} has items in slot{'s' if len(cut) > 1 else ''} {', '.join(map(str, cut[:6]))}"
                            f"{'...' if len(cut) > 6 else ''}, past the new size {size}: move or remove them first.")
        c.bag_sizes[loc] = size
        text = f"{label} {'closed' if not size else f'{old} -> {size} slots'}."
        self.auto(text) if auto else self.change(text)

    def gobbiebag_parts(self, c=None):
        c = c or self.c
        done = 0
        for _start, name, _fame in R.GOBBIEBAG:
            q = self.rules.quest("jeuno", name)
            if q and c.quest_status(*q) == "done":
                done += 1
        return done

    def set_gobbiebag(self, parts):
        """Gobbiebag Parts I..<parts> complete and the rest not started; the inventory (and satchel) grow to match,
        as the quests and !setbag do. A world with a bigger START_INVENTORY never shrinks below it."""
        parts = int(parts)
        if not 0 <= parts <= len(R.GOBBIEBAG):
            raise EditError(f"The Gobbiebag has {len(R.GOBBIEBAG)} parts.")
        c = self.c
        newly = [(start, name, fame) for i, (start, name, fame) in enumerate(R.GOBBIEBAG)
                 if i < parts and self.rules.quest("jeuno", name) and c.quest_status(*self.rules.quest("jeuno", name)) != "done"]
        if newly:
            fame = max(f for _s, _n, f in newly)
            jeuno = self.rules.jeuno_fame_level(c.fame)
            part_enum = next(n for _s, n, f in newly if f == fame)
            part = self.rules.quest_name(*self.rules.quest("jeuno", part_enum))
            jeuno_name = R.fame_area_name("Jeuno")
            nations = [R.fame_area_name(a[0]) for a in R.FAME_AREAS[:3]]
            self._require(f"jeuno_fame:{fame}", jeuno >= fame,
                          f"{part} needs {jeuno_name} fame level {fame} ({c.name} is at {jeuno}; {jeuno_name} fame follows "
                          f"{nations[0]}, {nations[1]} and {nations[2]}). Raise those in this batch, or bypass the requirement.",
                          f"{part} needs {jeuno_name} fame level {fame}.")
        size = max(self.rules.start_inventory, R.BAG_MIN + 5 * parts)
        old_size = c.bag_sizes.get(0, 0)
        self._set_bag_size(0, size)
        if c.bag_sizes.get(5, 0) and c.bag_sizes[5] != size:
            self._set_bag_size(5, size, auto=True)
        changed = False
        for i, (_start, name, _fame) in enumerate(R.GOBBIEBAG):
            q = self.rules.quest("jeuno", name)
            if not q:
                continue
            want = "done" if i < parts else "none"
            if c.quest_status(*q) != want:
                c.set_quest_bits(*q, want)
                changed = True
        if changed:
            self.change(f"Gobbiebag: Parts I-{_roman(parts)} complete." if parts else "Gobbiebag: no part done.")
        if size == old_size and changed and size == self.rules.start_inventory:
            self.warn(f"This world starts every bag at {self.rules.start_inventory} slots, so the parts change only "
                      f"the quest log.")

    def set_mog_locker(self, state, days=None, access=None):
        """Mog Locker lease, as Fubruhn (opens it) and the moogle (bronze pieces extend it) set it."""
        if not self.rules.eras.get("TOAU"):
            raise EditError("The Mog Locker came with Treasures of Aht Urhgan, which is off in this world.")
        c = self.c
        old = c.vars[R.LOCKER_EXPIRY_VAR]
        if state == "closed":
            if c.bag_sizes.get(4, 0) and any(l == 4 for (l, _s) in c.items):
                raise EditError("The Mog Locker still holds items: move or remove them first.")
            new = 0
        elif state == "expired":
            new = -1
        elif state == "lease":
            if days in (None, "", "max"):
                new = R.INT_MAX
            else:
                days = int(days)
                if not 1 <= days <= 9999:
                    raise EditError("A lease runs 1 to 9999 days (or as long as the server can count).")
                new = min(R.INT_MAX, vana_now() + days * 86400)
        else:
            raise EditError("The Mog Locker is closed, expired or leased.")
        if new != old:
            c.vars[R.LOCKER_EXPIRY_VAR] = new
            self.change(f"Mog Locker {locker_text(old)} -> {locker_text(new)}.")
        if new == 0:
            self._set_bag_size(4, 0, auto=True)
            if c.vars[R.LOCKER_ACCESS_VAR]:
                c.vars[R.LOCKER_ACCESS_VAR] = 0
        elif not c.bag_sizes.get(4, 0):
            self._set_bag_size(4, R.LOCKER_START_SIZE, auto=True)
        if access is not None and new != 0:
            access = int(access)
            if access not in R.LOCKER_ACCESS:
                raise EditError(f"Locker access is {R.locker_access_name(0)} or {i18n.game('all areas', R.locker_access_name(1))}.")
            if access != c.vars[R.LOCKER_ACCESS_VAR]:
                self.change(f"Mog Locker access: {R.locker_access_name(c.vars[R.LOCKER_ACCESS_VAR])} -> {R.locker_access_name(access)}.")
                c.vars[R.LOCKER_ACCESS_VAR] = access

    def set_mog_sack(self, size):
        size = int(size)
        if size and (size % 5 or not R.SACK_START_SIZE <= size <= R.BAG_MAX):
            raise EditError(f"The Mog Sack is not bought (0) or {R.SACK_START_SIZE} to {R.BAG_MAX} slots, in steps of 5.")
        c = self.c
        if size == c.bag_sizes.get(6, 0):
            return
        inv = c.bag_sizes.get(0, 0)
        if size > R.SACK_START_SIZE:
            self._require("sack_size", size <= inv,
                          f"The Artisan Moogle grows the Mog Sack only up to the inventory's size ({inv}). Grow the "
                          f"Gobbiebag in this batch, or bypass the requirement.",
                          f"the Mog Sack grows only up to the inventory's size ({inv}).")
        if not c.bag_sizes.get(6, 0) and size:
            self.change(f"Mog Sack bought ({size} slots; it costs 9,980 gil in the game, not charged here).")
            c.bag_sizes[6] = 0
            self._set_bag_size(6, size, auto=True)
        else:
            self._set_bag_size(6, size)

    def _outpost_col(self):
        if not 0 <= self.c.nation < len(R.OUTPOST_COLUMNS):
            raise EditError(f"{self.c.name} has no nation, so no outpost warps.")
        return R.OUTPOST_COLUMNS[self.c.nation]

    def set_outpost(self, region, on):
        """An outpost warp of the character's nation (as talking to that outpost's guard unlocks it)."""
        col = self._outpost_col()
        names = dict(R.OUTPOST_REGIONS)
        regions = [r for r, _n in R.OUTPOST_REGIONS if self.rules.eras.get(R.OUTPOST_ERA.get(r, "BASE"), False)] \
            if region == "all" else [int(region)]
        for r in regions:
            if r not in names:
                raise EditError(f"There is no outpost in region {r}.")
            if not self.rules.eras.get(R.OUTPOST_ERA.get(r, "BASE"), False):
                raise EditError(f"{R.region_name(r)} is not in this world's era.")
        c = self.c
        bits = sum(1 << (r + R.OUTPOST_BIT_OFFSET) for r in regions)
        new = (c.unlocks[col] | bits) if on else (c.unlocks[col] & ~bits)
        if new != c.unlocks[col]:
            changed = [R.region_name(r) for r in regions if (new ^ c.unlocks[col]) >> (r + R.OUTPOST_BIT_OFFSET) & 1]
            c.unlocks[col] = new
            self.change(f"Outpost warp{'s' if len(changed) > 1 else ''} {'opened' if on else 'closed'}: {', '.join(changed)}.")
            if on and self.rules.unlock_outpost_warps:
                self.warn("This world's UNLOCK_OUTPOST_WARPS setting already opens some outposts for everyone.")

    def set_runic_portal(self, portal, on):
        if not self.rules.eras.get("TOAU"):
            raise EditError("Runic portals came with Treasures of Aht Urhgan, which is off in this world.")
        names = dict(R.RUNIC_PORTALS)
        portals = list(names) if portal == "all" else [int(portal)]
        if any(p not in names for p in portals):
            raise EditError(f"There is no runic portal {portal}.")
        c = self.c
        bits = sum(1 << p for p in portals)
        old = c.unlocks["runic_portal"]
        new = (old | bits) if on else (old & ~bits)
        if new != old:
            changed = [R.portal_name(p) for p in portals if (new ^ old) >> p & 1]
            c.unlocks["runic_portal"] = new
            self.change(f"Runic portal{'s' if len(changed) > 1 else ''} {'attuned' if on else 'unattuned'}: {', '.join(changed)}.")

    # ------------------------------------------------------------- identity
    def rename(self, name):
        name = str(name).strip()
        if name == self.c.name:
            return
        if not R.NAME_RE.match(name):
            raise EditError("A name is 3 to 15 letters, A-Z only, starting with a capital and the rest lower case.")
        cur = self.conn.cursor()
        cur.execute("SELECT charname FROM chars WHERE LOWER(charname) = LOWER(?) AND charid <> ?", (name, self.c.charid))
        if cur.fetchone():
            raise EditError(f"{name} is taken by another character in this world.")
        try:
            cur.execute("SELECT 1 FROM squad_mate WHERE LOWER(name) = LOWER(?) LIMIT 1", (name,))
            if cur.fetchone():
                raise EditError(f"{name} is the name of a squad mate in this world.")
        except EditError:
            raise
        except Exception:
            self.conn.rollback()
        self.change(f"Name {self.c.name} -> {name}.")
        self.c.name = name

    def set_look(self, race=None, face=None, size=None):
        c = self.c
        if race is not None:
            race = int(race)
            if race not in R.RACES:
                raise EditError("Unknown race.")
            if race != c.race:
                old = R.race_label(c.race) if c.race in R.RACES else "? ?"
                self.change(f"Race {old} -> {R.race_label(race)}.")
                c.race = race
        if face is not None:
            face = int(face)
            if not 0 <= face < R.FACES:
                raise EditError("Faces go from 1A to 8B.")
            if face != c.face:
                self.change(f"Face {face_label(c.face)} -> {face_label(face)}.")
                c.face = face
        if size is not None:
            size = int(size)
            if not 0 <= size <= 2:
                raise EditError(f"Size is {R.size_name(0)}, {R.size_name(1)} or {R.size_name(2)}.")
            if size != c.size:
                self.change(f"Size {R.size_name(c.size)} -> {R.size_name(size)}.")
                c.size = size

    # ------------------------------------------------------------- requests
    OPS = {
        "set_level": lambda e, a: e.set_level(a["job"], a["level"]),
        "unlock_job": lambda e, a: e.unlock_job(a["job"]),
        "lock_job": lambda e, a: e.lock_job(a["job"]),
        "set_genkai": lambda e, a: e.set_genkai(a["cap"]),
        "subjob": lambda e, a: e.set_subjob_unlocked(a["on"]),
        "set_main": lambda e, a: e.set_main(a["job"]),
        "set_sub": lambda e, a: e.set_sub(a.get("job")),
        "set_quest": lambda e, a: e.set_quest(a["log"], a["quest"], a["status"]),
        "learn_spell": lambda e, a: e.learn_spell(a["spell"]),
        "forget_spell": lambda e, a: e.forget_spell(a["spell"]),
        "learn_all": lambda e, a: e.learn_all(a.get("scope", "all"), bool(a.get("avatars"))),
        "set_skill": lambda e, a: e.set_skill(a["skill"], a["level"]),
        "skills_to_cap": lambda e, a: e.skills_to_cap(a.get("scope", "all")),
        "set_craft": lambda e, a: e.set_craft(a["craft"], a["level"]),
        "weaponskill": lambda e, a: e.set_weaponskill(a["ws"], a["on"]),
        "home_point": lambda e, a: e.set_home_point(a["point"], bool(a["on"])),
        "survival_guide": lambda e, a: e.set_survival_guide(a["guide"], bool(a["on"])),
        "attachment": lambda e, a: e.set_attachment(a["item"], bool(a["on"])),
        "assault": lambda e, a: e.set_assault(a["mission"], bool(a["on"])),
        "set_points": lambda e, a: e.set_points(a["column"], a["amount"]),
        "send_home": lambda e, a: e.send_home(),
        "set_nation": lambda e, a: e.set_nation(a["nation"]),
        "set_missions": lambda e, a: e.set_missions(a["log"], a["done"]),
        "set_merit": lambda e, a: e.set_merit(a["merit"], a["upgrades"]),
        "merit_points": lambda e, a: e.set_merit_points(a["points"]),
        "set_gil": lambda e, a: e.set_gil(a["amount"]),
        "add_item": lambda e, a: e.add_item(a["item"], a.get("qty", 1), a.get("container", 0)),
        "remove_item": lambda e, a: e.remove_item(a["container"], a["slot"]),
        "delivery_send": lambda e, a: e.delivery_send(a["item"], a.get("qty", 1), a.get("sender")),
        "delivery_remove": lambda e, a: e.delivery_remove(a["slot"]),
        "delivery_renumber": lambda e, a: e.delivery_renumber(),
        "delivery_collect_gil": lambda e, a: e.delivery_collect_gil(),
        "delivery_collect": lambda e, a: e.delivery_collect(a["slot"], a.get("container", 0)),
        "delivery_collect_all": lambda e, a: e.delivery_collect_all(a.get("container", 0), a.get("slots")),
        "delivery_remove_all": lambda e, a: e.delivery_remove_all(a.get("slots")),
        "set_fame": lambda e, a: e.set_fame(a["area"], a.get("level"), a.get("points")),
        "key_item": lambda e, a: e.set_key_item(a["ki"], a["on"]),
        "title": lambda e, a: e.set_title(a["title"], bool(a.get("current"))),
        "rename": lambda e, a: e.rename(a["name"]),
        "set_look": lambda e, a: e.set_look(a.get("race"), a.get("face"), a.get("size")),
        "gobbiebag": lambda e, a: e.set_gobbiebag(a["parts"]),
        "mog_locker": lambda e, a: e.set_mog_locker(a["state"], a.get("days"), a.get("access")),
        "mog_sack": lambda e, a: e.set_mog_sack(a["size"]),
        "outpost": lambda e, a: e.set_outpost(a["region"], bool(a["on"])),
        "runic_portal": lambda e, a: e.set_runic_portal(a["portal"], bool(a["on"])),
    }

    def _try(self, i, req):
        """Applies one request; on refusal leaves nothing half-done and returns the error."""
        op = self.OPS.get(str(req.get("op")))
        if op is None:
            return {"index": i, "text": f"Unknown edit {req.get('op')}."}
        mark = len(self.log)
        saved = self.c.copy()
        self.index = i
        try:
            op(self, req)
            return None
        except EditError as e:
            err = {"index": i, "text": str(e)}
            if isinstance(e, RequirementError):
                err.update(req=e.req, label=e.label)
        except (KeyError, ValueError, TypeError) as e:
            err = {"index": i, "text": f"Bad request ({e})."}
        finally:
            self.index = None
        self.c = saved
        del self.log[mark:]
        return err

    def run(self, requests):
        """Applies the requests, top to bottom. One the game refuses for now (its requirement isn't met yet) waits
        and is tried again after the others, so a prerequisite queued later still comes first: raising WAR to 30
        lets a PLD unlock above it through. Returns the errors left ([] = everything is allowed).

        self.order: the order the requests were applied in, the refused ones where they were queued;
        self.moved: {index: {"after": [indexes it waited for], "why": the refusal it waited on}}."""
        # "every skill to its cap" goes after the rest, so it uses the levels the batch sets
        last = [i for i, r in enumerate(requests) if isinstance(r, dict) and r.get("op") == "skills_to_cap"]
        waiting = [i for i in range(len(requests)) if i not in last] + last
        self.order, self.moved, errors = [], {}, {}
        first_refusal = {i: "Skills go to the caps of the levels this batch sets." for i in last}
        while waiting:
            still, progress = [], False
            for i in waiting:
                err = self._try(i, requests[i])
                if err is None:
                    progress = True
                    after = [j for j in self.order if j > i and (i not in last or requests[j].get("op") in LEVEL_OPS)]
                    if after:
                        self.moved[i] = {"after": after, "why": first_refusal[i]}
                    self.order.append(i)
                    errors.pop(i, None)
                else:
                    first_refusal.setdefault(i, err.get("label") or err["text"])
                    errors[i] = err
                    still.append(i)
            if not progress or still == waiting:
                break
            waiting = still
        # the ones still refused keep their place in the list (before the first applied one queued after them)
        for i in sorted(errors):
            at = next((k for k, j in enumerate(self.order) if j > i), len(self.order))
            self.order.insert(at, i)
        self.check_gear()
        if self.c.hardcore and self.log:
            self.warn("This is a hardcore character: editing it bends that mode's rules.")
        return [errors[i] for i in sorted(errors)]


# the requests that change a job's level (what "every skill to its cap" waits for)
LEVEL_OPS = frozenset(("set_level", "unlock_job", "lock_job", "set_genkai", "set_main", "set_sub"))


def mission_steps(rules, log):
    """The missions of a log in the order they are played (a nation's 2-3 journey steps are part of 2-3)."""
    return [m for m in rules.missions.get(log, []) if not re.fullmatch(r"\d+-\d+-[1-9]", m["number"])]


def face_label(face):
    return f"{face // 2 + 1}{'AB'[face % 2]}"


def _roman(n):
    return ("", "I", "II", "III", "IV", "V", "VI", "VII", "VIII", "IX", "X")[n]


def vana_now():
    """The server's clock for the Mog Locker: seconds since VANADIEL_EPOCH."""
    return int(time.time()) - R.VANADIEL_EPOCH


def locker_text(expiry):
    """The Mog Locker lease, in the editor's language."""
    if expiry == 0:
        return "never opened"
    if expiry == -1 or expiry < vana_now():
        return "opened, lease run out"
    if expiry >= R.INT_MAX:
        return "leased for good (until 2070)"
    days = (expiry - vana_now()) // 86400
    when = time.strftime("%Y-%m-%d", time.localtime(expiry + R.VANADIEL_EPOCH))
    return f"leased until {when} ({days} days)"


# ----------------------------------------------------------------- writing
def write(conn, before, after):
    """Writes the differences between two Character states. The caller commits (or rolls back)."""
    cur = conn.cursor()
    b, a = before, after
    cid = a.charid
    if (a.unlocked, a.genkai, a.levels) != (b.unlocked, b.genkai, b.levels):
        cur.execute(f"UPDATE char_jobs SET unlocked = ?, genkai = ?, {', '.join(f'{c} = ?' for c in JOB_COLS)} WHERE charid = ?",
                    [a.unlocked, a.genkai] + [a.levels[j] for j in range(1, len(R.JOBS) + 1)] + [cid])
    changed_exp = [j for j in a.exp if a.exp[j] != b.exp[j]]
    if changed_exp:
        cur.execute(f"UPDATE char_exp SET {', '.join(f'{JOB_COLS[j - 1]} = ?' for j in changed_exp)} WHERE charid = ?",
                    [a.exp[j] for j in changed_exp] + [cid])
    if (a.mjob, a.sjob, a.mlvl, a.slvl, a.title, a.mhflag) != (b.mjob, b.sjob, b.mlvl, b.slvl, b.title, b.mhflag):
        cur.execute("UPDATE char_stats SET mjob = ?, sjob = ?, mlvl = ?, slvl = ?, title = ?, mhflag = ? WHERE charid = ?",
                    (a.mjob, a.sjob, a.mlvl, a.slvl, a.title, a.mhflag, cid))
    if a.name != b.name:
        cur.execute("UPDATE chars SET charname = ? WHERE charid = ?", (a.name, cid))
    if a.quests != b.quests:
        cur.execute("UPDATE chars SET quests = ? WHERE charid = ?", (bytes(a.quests), cid))
    if a.keyitems != b.keyitems:
        cur.execute("UPDATE chars SET keyitems = ? WHERE charid = ?", (bytes(a.keyitems), cid))
    if a.titles != b.titles:
        cur.execute("UPDATE chars SET titles = ? WHERE charid = ?", (bytes(a.titles), cid))
    if (a.race, a.face, a.size, a.look) != (b.race, b.face, b.size, b.look):
        cols = list(a.look)
        cur.execute(f"UPDATE char_look SET race = ?, face = ?, size = ?, {', '.join(f'`{k}` = ?' for k in cols)} WHERE charid = ?",
                    [a.race, a.face, a.size] + [a.look[k] for k in cols] + [cid])
    if a.fame != b.fame:
        if not b.has_profile:
            cur.execute("INSERT INTO char_profile (charid) VALUES (?)", (cid,))
        cols = list(a.fame)
        cur.execute(f"UPDATE char_profile SET {', '.join(f'{k} = ?' for k in cols)} WHERE charid = ?",
                    [a.fame[k] for k in cols] + [cid])
    for sid in sorted(b.spells - a.spells):
        cur.execute("DELETE FROM char_spells WHERE charid = ? AND spellid = ?", (cid, sid))
    for sid in sorted(a.spells - b.spells):
        cur.execute("INSERT INTO char_spells (charid, spellid) VALUES (?, ?)", (cid, sid))
    if a.gil != b.gil:
        if b.has_gil_row:
            cur.execute("UPDATE char_inventory SET itemId = ?, quantity = ? WHERE charid = ? AND location = 0 AND slot = 0",
                        (R.GIL_ITEM, a.gil, cid))
        else:
            cur.execute("INSERT INTO char_inventory (charid, location, slot, itemId, quantity) VALUES (?, 0, 0, ?, ?)",
                        (cid, R.GIL_ITEM, a.gil))
    for eslot in sorted(set(b.equip) - set(a.equip)):
        cur.execute("DELETE FROM char_equip WHERE charid = ? AND equipslotid = ?", (cid, eslot))
    for key in sorted(set(b.items) - set(a.items)):
        cur.execute("DELETE FROM char_inventory WHERE charid = ? AND location = ? AND slot = ?", (cid, *key))
    for key, row in sorted(a.items.items()):
        old = b.items.get(key)
        if old is None:
            cur.execute("INSERT INTO char_inventory (charid, location, slot, itemId, quantity, extra) VALUES (?, ?, ?, ?, ?, ?)",
                        (cid, key[0], key[1], row["item"], row["qty"], row["extra"]))
        elif old["qty"] != row["qty"]:
            cur.execute("UPDATE char_inventory SET quantity = ? WHERE charid = ? AND location = ? AND slot = ?",
                        (row["qty"], cid, *key))
    # the delivery box: rows taken out, then the new ones (the server's trigger gives them their slots, in this order)
    kept = {(d["box"], d["orig"]) for d in a.delivery if not d.get("new")}
    for box, slot in sorted({(d["box"], d["orig"]) for d in b.delivery} - kept):
        cur.execute("DELETE FROM delivery_box WHERE charid = ? AND box = ? AND slot = ?", (cid, box, slot))
    moved = [d for d in a.delivery if not d.get("new") and d["slot"] != d["orig"]]
    for n, d in enumerate(moved):          # out of the way first: two rows may swap numbers
        cur.execute("UPDATE delivery_box SET slot = ? WHERE charid = ? AND box = ? AND slot = ?", (60000 + n, cid, d["box"], d["orig"]))
    for n, d in enumerate(moved):
        cur.execute("UPDATE delivery_box SET slot = ? WHERE charid = ? AND box = ? AND slot = ?", (d["slot"], cid, d["box"], 60000 + n))
    for d in a.delivery:
        if d.get("new"):
            cur.execute("INSERT INTO delivery_box (charid, charname, box, slot, itemid, itemsubid, quantity, extra, senderid, sender) "
                        "VALUES (?, ?, ?, 0, ?, 0, ?, ?, 0, ?)", (cid, a.name[:15], d["box"], d["item"], d["qty"], d["extra"],
                                                                d["sender"][:15]))
    if a.name != b.name:
        cur.execute("UPDATE delivery_box SET charname = ? WHERE charid = ? AND box = ?", (a.name[:15], cid, R.DELIVERY_IN))
    if a.bag_sizes != b.bag_sizes:
        if not b.has_storage:
            cur.execute("INSERT INTO char_storage (charid) VALUES (?)", (cid,))
        changed = [loc for loc in a.bag_sizes if a.bag_sizes[loc] != b.bag_sizes.get(loc)]
        cur.execute(f"UPDATE char_storage SET {', '.join(f'`{R.CONTAINERS[loc][1]}` = ?' for loc in changed)} WHERE charid = ?",
                    [a.bag_sizes[loc] for loc in changed] + [cid])
    for name in EDITED_VARS:
        if a.vars[name] != b.vars[name]:
            if a.vars[name] == 0:                  # 0 is what the server reads for a missing variable
                cur.execute("DELETE FROM char_vars WHERE charid = ? AND varname = ?", (cid, name))
            else:
                cur.execute("REPLACE INTO char_vars (charid, varname, value) VALUES (?, ?, ?)", (cid, name, a.vars[name]))
    if a.unlocks != b.unlocks:
        if not b.has_unlocks:
            cur.execute("INSERT INTO char_unlocks (charid) VALUES (?)", (cid,))
        cur.execute(f"UPDATE char_unlocks SET {', '.join(f'{k} = ?' for k in a.unlocks)} WHERE charid = ?",
                    [a.unlocks[k] for k in a.unlocks] + [cid])
    if (a.weaponskills, a.missions, a.nation, a.pos) != (b.weaponskills, b.missions, b.nation, b.pos):
        cur.execute("UPDATE chars SET weaponskills = ?, missions = ?, nation = ?, pos_zone = ?, pos_prevzone = ?, pos_rot = ?, "
                    "pos_x = ?, pos_y = ?, pos_z = ?, moghouse = ?, boundary = ? WHERE charid = ?",
                    (bytes(a.weaponskills), bytes(a.missions), a.nation, *a.pos, cid))
    if a.assault != b.assault:
        cur.execute("UPDATE chars SET assault = ? WHERE charid = ?", (bytes(a.assault), cid))
    if (a.homepoints, a.survivals) != (b.homepoints, b.survivals):
        if not b.has_unlocks and a.unlocks == b.unlocks:
            cur.execute("INSERT INTO char_unlocks (charid) VALUES (?)", (cid,))
        cur.execute("UPDATE char_unlocks SET homepoints = ?, survivals = ? WHERE charid = ?",
                    (bytes(a.homepoints), bytes(a.survivals), cid))
    if a.attach != b.attach:
        if not b.has_pet:
            cur.execute("INSERT INTO char_pet (charid) VALUES (?)", (cid,))
        cur.execute("UPDATE char_pet SET unlocked_attachments = ? WHERE charid = ?", (bytes(a.attach), cid))
    changed = [k for k in a.points if a.points[k] != b.points[k]]
    if changed:
        if not b.has_points:
            cur.execute("INSERT INTO char_points (charid) VALUES (?)", (cid,))
        cur.execute(f"UPDATE char_points SET {', '.join(f'{k} = ?' for k in changed)} WHERE charid = ?",
                    [a.points[k] for k in changed] + [cid])
    if (a.ranks, a.rank_points) != (b.ranks, b.rank_points):
        if not b.has_profile and a.fame == b.fame:
            cur.execute("INSERT INTO char_profile (charid) VALUES (?)", (cid,))
        cur.execute(f"UPDATE char_profile SET rank_points = ?, {', '.join(f'{k} = ?' for k in R.RANK_COLUMNS)} WHERE charid = ?",
                    [a.rank_points] + list(a.ranks) + [cid])
    if a.merit_points != b.merit_points:
        cur.execute("UPDATE char_exp SET merits = ? WHERE charid = ?", (a.merit_points, cid))
    for mid in sorted(set(a.merits) | set(b.merits)):
        if a.merits.get(mid, 0) != b.merits.get(mid, 0):
            if a.merits.get(mid, 0):
                cur.execute("REPLACE INTO char_merit (charid, meritid, upgrades) VALUES (?, ?, ?)", (cid, mid, a.merits[mid]))
            else:
                cur.execute("DELETE FROM char_merit WHERE charid = ? AND meritid = ?", (cid, mid))
    for sid, (value, rank) in sorted(a.skills.items()):
        if b.skills.get(sid) != (value, rank):
            cur.execute("INSERT INTO char_skills (charid, skillid, value, `rank`) VALUES (?, ?, ?, ?) "
                        "ON DUPLICATE KEY UPDATE value = VALUES(value), `rank` = VALUES(`rank`)", (cid, sid, value, rank))
    for prefix in sorted(a.clear_var_prefixes):
        cur.execute("DELETE FROM char_vars WHERE charid = ? AND varname LIKE ?",
                    (cid, prefix.replace("\\", "\\\\").replace("_", "\\_").replace("%", "\\%") + "%"))
